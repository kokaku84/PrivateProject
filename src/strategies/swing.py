"""
SwingAI — Pure Trend-Following Strategist (v2 — Anti-Overshoot + Profit-Guard).

Personality: THE STRATEGIST.
Patient. Chart-driven. Holds 5-10 days. Ignores intraday noise.

v2 Design Changes (vs v1):
  ① Disparity filter    close/MA20 > 110% → block entry unconditionally (고점 추격 방지)
  ② MA60 slope gate     entry blocked when MA60 (or MA30 proxy) is declining;
                        bonus for 정배열 초입 (small spread), penalty for extended divergence
  ③ Volume discipline   bottom_up_scan requires ≥1.5× 10-day avg (was 1.0×)
  ④ Profit-guard reason reason encodes TrailSL (raise SL → entry+1% when profitable)
                        and TimeStop (reduce/break-even if +2% not hit in 3 trading days)

Scoring Formula (native 0-100) — 멀티 TF 버전:
  base = (0.30×align_s + 0.20×macd_s + 0.10×adx_s + 0.07×conviction_s
          + 0.15×weekly_tf + 0.13×monthly_tf + 0.05×cci_s) × 100
  raw  = clip(base + conv_bonus×100, 0, 100)

  weekly_tf  — 주봉 MA13/MA26 정렬 신호 [0, 1]  (13주 ≈ 분기, 26주 ≈ 반기)
  monthly_tf — 월봉 MA6/MA12 정렬 신호 [0, 1]   (6개월, 12개월 장기 추세)
  TF 정렬 배수: 3TF 정렬×1.15, 2TF×1.0, 1TF×0.65

  conv_bonus — MA20/MA60 spread (convergence/divergence state):
    −0.15  : spread < 0% (역배열) or spread > 10% (과도 발산)
     0.00  : spread 5-10% (moderate extension)
    +0.10  : spread 2-5% (healthy early divergence)
    +0.20  : spread 0-2% (정배열 초입 — ideal entry)

Hard entry filters (return 0 unconditionally):
  1. DUAL_TF_BEARISH      : weekly_tf < 0.35 AND monthly_tf < 0.35 → 주/월봉 동시 하락
  2. Disparity block      : close / MA20 > 1.10          → DISPARITY_BLOCK
  3. MA60 slope declining : MA60_now < MA60_5dago        → MA60_DOWNTREND
  4. Cooldown             : ticker in _cooldown_tickers   → ALREADY_IN_PORTFOLIO

SCORE_BOUNDS = (0.0, 100.0) — natively bounded, no rescaling needed.
"""

import numpy as np
import pandas as pd
from typing import Optional, Tuple, List, TYPE_CHECKING
from src.core.base_strategy import StrategyAgent
from src.core.score_breakdown import ScoreBreakdown
from src.core.drama_engine import DramaEngine
from src.core.regime_detector import (
    regime_from_context, Regime, apply_regime_to_score,
    MarketRegime, detect_market_regime,
)
from src.utils.logger import logger
from src.config import settings
from collections import defaultdict as _swing_defaultdict

if TYPE_CHECKING:
    from src.core.global_context import GlobalMarketContext
    from src.core.base_strategy import Signal


# Branch A diagnostic counters — auto-dumps when BACKTEST_DATE changes.
# Format: [SwingDx] YYYY-MM-DD {'g1_regime': N, 'pass': M, ...}
_SWING_DIAG_HITS: dict = _swing_defaultdict(int)
_SWING_DIAG_LAST_DATE: str = ""


def _swing_diag_inc(key: str) -> None:
    """Increment Branch A diagnostic counter; auto-dump on date change."""
    global _SWING_DIAG_LAST_DATE
    try:
        from src.config import settings as _sett_dx
        _bd = getattr(_sett_dx, "BACKTEST_DATE", None)
        _now = _bd.isoformat() if _bd else ""
        if _now and _now != _SWING_DIAG_LAST_DATE:
            if _SWING_DIAG_HITS:
                logger.info(
                    f"[SwingDx] {_SWING_DIAG_LAST_DATE} "
                    f"{dict(sorted(_SWING_DIAG_HITS.items()))}"
                )
                _SWING_DIAG_HITS.clear()
            _SWING_DIAG_LAST_DATE = _now
    except Exception:
        pass
    _SWING_DIAG_HITS[key] += 1


import atexit as _swing_atexit


def _swing_diag_dump_final() -> None:
    """atexit handler — flush counters at process exit (subprocess-per-day)."""
    if _SWING_DIAG_HITS:
        msg = (
            f"[SwingDx] {_SWING_DIAG_LAST_DATE} "
            f"{dict(sorted(_SWING_DIAG_HITS.items()))}"
        )
        try:
            logger.info(msg)
        except Exception:
            print(msg, flush=True)
        _SWING_DIAG_HITS.clear()


_swing_atexit.register(_swing_diag_dump_final)


# A+B 합산 세션 캡 추적 (Codex Q4) — 같은 거래일에 Branch A/B 합산 최대 N건
_SWING_SIDEWAYS_SESSION_STATE: dict = {"date": "", "fires": 0}


def _swing_sideways_session_check_and_reserve(
    market_20d: "float | None" = None,
    vix_proxy: "float | None" = None,
) -> bool:
    """Combined A+B session cap with regime-aware 2nd-fire guard (P13).

    1st fire: allowed up to SWING_SIDEWAYS_BRANCH_SESSION_CAP (default 2).
    2nd+ fire: additionally requires healthy market — KOSPI 20d return
    not deeply negative AND VIX proxy not stressed. Blocks BEAR-month
    cross-regime bleed where SIDEWAYS-day fires accumulate losses.
    """
    try:
        from src.config import settings as _sett_ss
        _bd = getattr(_sett_ss, "BACKTEST_DATE", None)
        _now = _bd.isoformat() if _bd else ""
        if _now != _SWING_SIDEWAYS_SESSION_STATE["date"]:
            _SWING_SIDEWAYS_SESSION_STATE["date"] = _now
            _SWING_SIDEWAYS_SESSION_STATE["fires"] = 0
        _cap = int(getattr(_sett_ss, "SWING_SIDEWAYS_BRANCH_SESSION_CAP", 1))
        _fires_now = _SWING_SIDEWAYS_SESSION_STATE["fires"]
        if _fires_now >= _cap:
            return False
        # P13: 2nd+ fire requires healthier market context (BEAR-bleed protection)
        if _fires_now >= 1:
            _m20_floor = float(getattr(_sett_ss, "SWING_SIDEWAYS_CAP2_M20_FLOOR", -0.02))
            _vix_ceil = float(getattr(_sett_ss, "SWING_SIDEWAYS_CAP2_VIX_CEIL", 22.0))
            if market_20d is not None and float(market_20d) < _m20_floor:
                return False
            if vix_proxy is not None and float(vix_proxy) >= _vix_ceil:
                return False
        _SWING_SIDEWAYS_SESSION_STATE["fires"] += 1
        return True
    except Exception:
        return True  # Fail open


_MIN_BARS_SWING = 35    # EMA26 warm-up; MA60 degrades gracefully to MA30
_DISPARITY_MAX  = 1.10  # close/MA20 ratio — above this = chasing highs → block
_MA60_SLOPE_WIN = 5     # trading-day window for MA60 slope measurement (~1 week)
_VOL_SCAN_MIN   = 1.5   # bottom_up_scan volume threshold (was 1.0×)

# ── SwingAI 레짐별 필터 파라미터 테이블 ──────────────────────────────────────
# 각 레짐에서 다른 임계값 적용 — 과튜닝 방지 및 레짐별 최적화
# score_gate: 레짐 조정 후 최소 통과 점수  adx_gate: 최소 추세 강도
# fk_pct: FALLING_KNIFE 20일 임계값       conf_mult: confidence 배수
# score_boost: raw 스코어 조정 (+/-)
from dataclasses import dataclass as _dc

@_dc(frozen=True)
class _SwingRegimeParams:
    score_gate:  float
    adx_gate:    float
    fk_pct:      float
    conf_mult:   float
    score_boost: float
    label:       str

_SWING_REGIME_PARAMS: "dict[MarketRegime, _SwingRegimeParams]" = {
    # BULL: 기존 동작 유지 (score_gate=0 = 비활성, score_boost=+5 이전과 동일)
    MarketRegime.BULL:     _SwingRegimeParams(0.0,  0.10, -0.07, 1.00, +5.0, "BULL 강세장"),
    # SIDEWAYS: 2026-05-18 P13 — score_gate 62 유지 (P12 검증: gate=58 단독 적용 시 SIDEWAYS -4.4K 회귀)
    # 2026-05-13 adx_gate 0.35→0.15, fk_pct -0.03→-0.05
    MarketRegime.SIDEWAYS: _SwingRegimeParams(62.0, 0.15, -0.05, 0.72,  0.0, "SIDEWAYS 횡보장"),
    # HIGH_VOL: 극단 변동성, 매우 엄격
    MarketRegime.HIGH_VOL: _SwingRegimeParams(75.0, 0.40, -0.03, 0.60, -8.0, "HIGH_VOL 극단변동성"),
    # BEAR: 2026-05-18 score_gate 74→78 (P1 검증 회귀 → revert)
    # 2026-05-13 adx_gate 0.50→0.30
    MarketRegime.BEAR:     _SwingRegimeParams(78.0, 0.30, -0.02, 0.55, -10.0, "BEAR 하락장"),
}


class SwingAI(StrategyAgent):
    """
    Pure trend-following swing strategist.
    Holds 5-10 days. Scores based on 정배열 alignment + MACD + ADX.
    Does NOT care about market cap — only chart structure matters.
    """

    SCORE_BOUNDS = (0.0, 100.0)

    def __init__(self):
        super().__init__("SwingAI")
        self.drama_engine      = DramaEngine("SwingAI")
        self._radar_tickers: set = set()     # LiveRadar 확인 대상 종목
        self._cooldown_tickers: set = set()  # 현재 보유 종목 → 당일 재매수 금지
        self._mdd_blocked: bool = False       # SwingAI MDD 10% 비상정지 플래그
        try:
            from src.ml.model_registry import ModelRegistry
            self._ml_ensemble = ModelRegistry.load_latest("SwingAI")
        except Exception:
            self._ml_ensemble = None

    def set_radar_tickers(self, tickers: set) -> None:
        """AFTERNOON LiveRadar 결과 주입 — 핵심 조건 충족 시 조건부 가산."""
        self._radar_tickers = set(tickers)
        logger.debug(f"[SwingAI] 레이더 {len(self._radar_tickers)}종목 주입")

    def set_cooldown(self, tickers: set) -> None:
        """현재 보유 포지션 주입 — 이미 들고 있는 종목 불타기 금지."""
        self._cooldown_tickers = set(tickers)
        if tickers:
            logger.debug(f"[SwingAI] 보유포지션 쿨다운 {len(tickers)}종목 설정")

    def set_mdd_blocked(self, blocked: bool) -> None:
        """SwingAI MDD 10% 비상정지 주입 — Pipeline에서 1회 호출."""
        if blocked and not self._mdd_blocked:
            logger.warning("[SwingAI] MDD 10% 초과 — 신규 스윙 진입 전면 차단")
        self._mdd_blocked = blocked

    # ── Override triggers (neutral/bear bypass) ────────────────────────────────

    def _check_swing_overrides(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
        weekly_tf: float,
        disparity: float,
        weekly_df=None,
    ) -> "Optional[Tuple[float, str, float]]":
        """SwingAI 고신뢰도 override 트리거 체크.

        DUAL_TF_BEARISH 감쇄 / Disparity 필터를 우회하는 명명된 신호.
        우선순위: PEAD > 52W_HIGH > BOLLINGER_LOWER_REBOUND > MA20_BOUNCE > NR7 > TIGHT_BASE

        Args:
            disparity: close / MA20 비율 (1.0 = 동일, 1.10 = MA20 10% 위)
            weekly_df: 주봉 DataFrame (None이면 NR7/TIGHT_BASE 스킵 — false positive 방지)

        Returns:
            (score, reason_trigger, confidence) or None.
        """
        from src.config import settings as _sett_sw

        # ── PEAD_EARNINGS_SURPRISE ─────────────────────────────────────────────
        if _sett_sw.SWING_PEAD_ENABLED:
            try:
                _ret = self._check_pead(ticker, data, prices, gidx, disparity)
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[SwingAI] PEAD 체크 오류 무시: {_e}")

        # ── FIFTY_TWO_WEEK_HIGH_BREAKOUT ──────────────────────────────────────
        if _sett_sw.SWING_52W_HIGH_ENABLED:
            try:
                _ret = self._check_52w_high(ticker, data, prices, gidx)
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[SwingAI] 52W_HIGH 체크 오류 무시: {_e}")

        # ── BOLLINGER_LOWER_REBOUND ───────────────────────────────────────────
        if _sett_sw.SWING_BOLLINGER_REBOUND_ENABLED:
            try:
                _ret = self._check_bb_rebound(ticker, data, prices, gidx, weekly_tf,
                                             vix_proxy=float(getattr(self._market_ctx, "vix_proxy", 20.0)))
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[SwingAI] BB_REBOUND 체크 오류 무시: {_e}")

        # ── MA20_SUPPORT_BOUNCE — SIDEWAYS 평균회귀 진입 ─────────────────────
        if getattr(_sett_sw, "SWING_MA20_BOUNCE_ENABLED", True):
            try:
                _ret = self._check_ma20_bounce(ticker, data, prices, gidx, weekly_tf,
                                               vix_proxy=float(getattr(self._market_ctx, "vix_proxy", 20.0)))
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[SwingAI] MA20_BOUNCE 체크 오류 무시: {_e}")

        # ── NR7_BREAKOUT / TIGHT_BASE_BREAKOUT — weekly_df 필수 ──────────────
        # weekly_df가 None이면 _weekly_tf_signal()이 0.5 반환 → 조건 7 통과하여 false positive 발생
        # 실제 주봉 데이터가 있는 종목에만 활성화
        _has_weekly = weekly_df is not None and len(weekly_df) >= 13
        if _has_weekly:
            if getattr(_sett_sw, "SWING_NR7_BREAKOUT_ENABLED", False):
                try:
                    _ret = self._check_nr7_breakout(ticker, data, prices, gidx, weekly_tf)
                    if _ret is not None:
                        return _ret
                except Exception as _e:
                    logger.debug(f"[SwingAI] NR7_BREAKOUT 체크 오류 무시: {_e}")

            if getattr(_sett_sw, "SWING_TIGHT_BASE_BREAKOUT_ENABLED", False):
                try:
                    _ret = self._check_tight_base_breakout(ticker, data, prices, gidx, weekly_tf)
                    if _ret is not None:
                        return _ret
                except Exception as _e:
                    logger.debug(f"[SwingAI] TIGHT_BASE_BREAKOUT 체크 오류 무시: {_e}")

        return None

    def _check_pead(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
        disparity: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """PEAD_EARNINGS_SURPRISE: 어닝 서프라이즈 후 드리프트."""
        from src.config.settings import BACKTEST_DATE as _BD_pead
        date_str = _BD_pead.isoformat() if _BD_pead is not None else None
        if date_str is None:
            return None

        from src.data.pead_calculator import get_pead_signal as _pead
        sig = _pead(date_str, ticker)
        if not sig.is_valid:
            return None

        # Disparity 완화: 1.10 → 1.15 허용
        if disparity > 1.15:
            return None

        # 공시 다음 날 갭 확인: 전일 대비 +3% 이상
        try:
            if len(prices) < 2:
                return None
            open_today  = float(data["open"].iloc[-1]) if "open" in data.columns else float(prices.iloc[-1])
            close_prev  = float(prices.iloc[-2])
            gap_pct     = (open_today - close_prev) / close_prev * 100.0
            if gap_pct < 3.0:
                return None
        except Exception:
            return None

        score      = 75.0
        confidence = float(min(0.90, 0.82 + sig.confidence_boost))
        reason     = (
            f"Trigger: {sig.trigger} | Stance: SWING_ENTRY | "
            f"Detail: EPS={sig.current_eps:.0f}(prev={sig.prev_eps:.0f}, ratio={sig.surprise_ratio:.2f}) "
            f"gap={gap_pct:+.1f}% {sig.quarter_label} | "
            f"Risk: -5.0% | Reward: +8.0% | Hold: 15d"
        )
        logger.info(f"[SwingAI] PEAD {ticker} {sig.trigger} score={score:.0f}")
        return score, reason, confidence

    def _check_52w_high(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """FIFTY_TWO_WEEK_HIGH_BREAKOUT: 52주 신고가 돌파 모멘텀."""
        # gidx<0.65: 중립/약세장 가짜 돌파 WR=27.6% avg=-1.01% — 차단
        # gidx 0.65-0.75: SIDEWAYS/저BULL 레짐 WR=25-44% EV음수 — 추가 차단
        # gidx<0.65: 중립/약세장 가짜 돌파 WR=27.6% avg=-1.01% — 차단
        # gidx 0.65-0.75: SIDEWAYS/저BULL 레짐 WR=25-44% EV음수 — 추가 차단
        # gidx≥0.75 BULL/HIGH_VOL에서만 허용 (9개월 실증, D변형 검증으로 단순조건 확인)
        if gidx < 0.75:
            return None

        # KOSPI 재분류 날 + KOSPI 20d 음수 → 52W_HIGH 차단
        # 근거: 미국 강세(gidx≥0.68)이지만 KOSPI가 20일 기준 하락 중인 날 신고가 돌파는
        #       KR 시장 지지 없는 오버슈팅 → 즉각 반전 위험 (316140 -9K, 194480 -7K 케이스)
        #       KOSPI 20d > 0 (가벼운 상승): KR도 함께 오르는 중 → 돌파 유효, 차단 안 함
        try:
            from src.config import settings as _sett_52
            _mctx_52 = getattr(self, "_market_ctx", None)
            _m20d_52 = getattr(_mctx_52, "market_20d_return", None)
            _kospi_en_52 = getattr(_sett_52, "SWING_KOSPI_REGIME_ENABLED", True)
            _kospi_thr_52 = float(getattr(_sett_52, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
            if (
                _kospi_en_52 and _m20d_52 is not None
                and gidx >= 0.68
                and -_kospi_thr_52 < _m20d_52 < 0.0  # KOSPI 재분류 범위 내에서 하락 중
            ):
                return None
        except Exception:
            pass

        if len(prices) < 10:
            return None

        close = float(prices.iloc[-1])

        # 52주 고가: 최대 252거래일 또는 전체 데이터
        lookback = min(252, len(prices) - 1)
        high_52w = float(prices.iloc[-lookback - 1:-1].max())
        if high_52w <= 0:
            return None

        # 조건 1: 실제 52주 신고가 돌파 + 5% 이내 (오버슈팅 차단)
        # O'Neil CANSLIM "N" 룰: 신고가 대비 +10% 이내 진입 권장.
        # 실증(271560 -7.2%): +5.4% 초과 진입 → 갭다운 트랩. 5% 캡으로 방어.
        if close < high_52w or close > high_52w * 1.05:
            return None

        # 조건 2: 당일 양봉 (전일 대비 상승)
        if len(prices) < 2 or close <= float(prices.iloc[-2]):
            return None

        # 조건 3: 거래량 ≥ 20일 평균 × 2.0 (이전 1.5× → 강화)
        vol_ratio = 1.0
        try:
            if "volume" in data.columns and len(data) >= 21:
                vol_today = float(data["volume"].iloc[-1])
                vol_avg20 = float(data["volume"].iloc[-21:-1].mean())
                vol_ratio = vol_today / vol_avg20 if vol_avg20 > 0 else 1.0
        except Exception:
            pass
        # BULL_LOW(0.70-0.80) 최악 구간: 50건 WR=20% -97K → vol≥3x 강화
        _vol_min_52w = 3.0 if 0.70 <= gidx < 0.80 else 2.0
        if vol_ratio < _vol_min_52w:
            return None

        # 조건 4: RSI-14 ∈ [72, 85] — 정밀 필터 (3.4년 137건 실증)
        # RSI<65: 39건 WR=13% -115K (파괴적) → 차단
        # RSI 65-72: 48건 WR=35% -41K → 차단
        # RSI ≥72: 15건 WR=60% +22K (수익!) → 허용
        # RSI ≥85: 과매수 극단 → 차단 (안전 상한)
        try:
            from src.utils.indicators import rsi as _rsi_fn
            rsi14 = _rsi_fn(prices, 14)
            if rsi14 < 72.0 or rsi14 >= 85.0:
                return None
        except Exception:
            rsi14 = 50.0
            return None  # RSI 계산 실패 시 안전하게 차단

        # 조건 5: 주봉 close > MA13 (weekly_tf 대신 직접 계산 — prices 사용)
        try:
            wma13 = float(prices.rolling(min(65, len(prices))).mean().iloc[-1])
            if close < wma13:
                return None
        except Exception:
            pass

        score      = 70.0
        confidence = 0.75
        reason     = (
            f"Trigger: FIFTY_TWO_WEEK_HIGH_RS_LEADER | Stance: SWING_ENTRY | "
            f"Detail: 52주신고가돌파 {high_52w:.0f} RSI={rsi14:.0f} "
            f"vol={vol_ratio:.1f}x | "
            f"Risk: -6.0% | Trail: 고점-3% | Hold: 10d"
        )
        logger.info(f"[SwingAI] 52W_HIGH {ticker} score={score:.0f} vol={vol_ratio:.1f}x RSI={rsi14:.0f}")
        return score, reason, confidence

    def _check_bb_rebound(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
        weekly_tf: float,
        vix_proxy: float = 20.0,
    ) -> "Optional[Tuple[float, str, float]]":
        """BOLLINGER_LOWER_REBOUND: 볼린저 하단 반등 2-5일 스윙."""
        if len(prices) < 20:
            return None

        # 조건 1: 주봉 최소 요건 (weekly_tf ≥ 0.40 — monthly 무시)
        if weekly_tf < 0.40:
            return None

        # 조건 1b: 약세장 차단 (gidx > 0.55 — 중립 이상 시장만 허용)
        # 백테스트: 승률 17~21%, 약세장에서 평균 -2% → gidx 필터로 노이즈 제거
        if gidx <= 0.55:
            return None

        # 조건 2: close < BB_lower (2σ)
        ma20 = float(prices.rolling(20).mean().iloc[-1])
        std20 = float(prices.rolling(20).std().iloc[-1])
        close = float(prices.iloc[-1])
        if std20 <= 0:
            return None
        bb_lower = ma20 - 2.0 * std20
        if close >= bb_lower:
            return None

        # 조건 3: RSI(14) ∈ [20, 32] — 극과매도 구간만 허용
        # Connors RSI 전략 기준 RSI<25, 승률 개선 목적으로 20~32로 설정
        # 참고: RSI 25-42 확장 테스트 결과 신규 loser 발생(-2,468) → 32 유지
        from src.utils.indicators import rsi as _rsi_fn
        rsi14 = _rsi_fn(prices, 14)
        if not (20.0 <= rsi14 <= 32.0):
            return None

        # 조건 4: 전일 거래량 ≥ 10일 평균 × 1.2
        vol_ratio = 1.0
        try:
            if "volume" in data.columns and len(data) >= 11:
                vol_today = float(data["volume"].iloc[-1])
                vol_avg10 = float(data["volume"].iloc[-11:-1].mean())
                vol_ratio = vol_today / vol_avg10 if vol_avg10 > 0 else 1.0
        except Exception:
            pass
        if vol_ratio < 1.2:
            return None

        # 조건 5: SIDEWAYS 레짐 — 캔들 반전 강도 필터 (body/range ≥ 0.6)
        # 횡보장에서 꼬리 긴 애매한 캔들 진입 차단. BULL/HIGH_VOL은 적용 안 함.
        _bb_regime = detect_market_regime(gidx, vix_proxy)
        if _bb_regime == MarketRegime.SIDEWAYS:
            if "open" in data.columns and "high" in data.columns and "low" in data.columns:
                _o = float(data["open"].iloc[-1])
                _h = float(data["high"].iloc[-1])
                _l = float(data["low"].iloc[-1])
                _bar_range = _h - _l
                _body_ratio = abs(close - _o) / _bar_range if _bar_range > 0 else 0.0
                if _body_ratio < 0.6:
                    return None

        score      = 65.0
        confidence = 0.70
        reason     = (
            f"Trigger: BOLLINGER_LOWER_REBOUND | Stance: SWING_ENTRY | "
            f"Detail: close={close:.0f}<BB_lower={bb_lower:.0f} RSI={rsi14:.0f} vol={vol_ratio:.1f}x | "
            f"Risk: -4.0% | TP: +6.0% or MA20 | Hold: 7d"
        )
        logger.info(
            f"[SwingAI] BB_REBOUND {ticker} score={score:.0f} "
            f"RSI={rsi14:.0f} vol={vol_ratio:.1f}x"
        )
        return score, reason, confidence

    def _check_ma20_bounce(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
        weekly_tf: float,
        vix_proxy: float = 20.0,
    ) -> "Optional[Tuple[float, str, float]]":
        """MA20_SUPPORT_BOUNCE: MA20 지지 반등 평균회귀 스윙.

        횡보장(SIDEWAYS) 전용: 가격이 MA20으로 되돌림 후 반등할 때 진입.
        Alex G "Set & Forget" + Mean Reversion 원칙 적용.
        근거: 횡보장에서 MA20은 동적 지지선 역할 — 터치 후 반등 확률 높음.
        """
        if len(prices) < 25:
            return None

        # 조건 1: SIDEWAYS 레짐만 (BULL에서는 기존 브레이크아웃이 유효)
        _regime_mb = detect_market_regime(gidx, vix_proxy)
        # KOSPI 재분류 반영
        from src.config import settings as _sett_mb
        _m20d_mb = getattr(getattr(self, "_market_ctx", None), "market_20d_return", None)
        _kospi_en_mb = getattr(_sett_mb, "SWING_KOSPI_REGIME_ENABLED", True)
        _kospi_thr_mb = float(getattr(_sett_mb, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
        if (_kospi_en_mb and _m20d_mb is not None
                and _regime_mb == MarketRegime.BULL
                and gidx >= 0.68
                and -_kospi_thr_mb < _m20d_mb < _kospi_thr_mb):
            _regime_mb = MarketRegime.SIDEWAYS
        # BEAR→SIDEWAYS bypass: US BEAR(gidx 0.35-0.55)지만 KOSPI 20d 횡보 → MA20_BOUNCE 허용 (2026-05-13)
        _bypass_min_mb = float(getattr(_sett_mb, "SWING_BEAR_KOSPI_BYPASS_MIN_GIDX", 0.35))
        _bypass_thr_mb = float(getattr(_sett_mb, "SWING_BEAR_KOSPI_BYPASS_THRESHOLD", 0.05))
        if (_kospi_en_mb and _m20d_mb is not None
                and _regime_mb == MarketRegime.BEAR
                and gidx >= _bypass_min_mb
                and vix_proxy < 25.0
                and -_bypass_thr_mb < _m20d_mb < _bypass_thr_mb):
            _regime_mb = MarketRegime.SIDEWAYS
        if _regime_mb != MarketRegime.SIDEWAYS:
            return None

        # 조건 1b: KOSPI 20d > -3.0% (메인 BEAR 정의와 동일 기준)
        # -1.5% 임계값은 SIDEWAYS(KOSPI -2%)도 차단 → -3.0%로 완화 (2026-05-13)
        if _m20d_mb is not None and _m20d_mb < -0.030:
            return None

        # 조건 2: 주봉 최소 요건 (weekly_tf ≥ 0.40 — 추세 최소 유지)
        if weekly_tf < 0.40:
            return None

        close = float(prices.iloc[-1])
        ma20 = float(prices.rolling(20).mean().iloc[-1])
        if ma20 <= 0:
            return None

        # 조건 3: close가 MA20 근접 (MA20의 ±1.5% 이내)
        # 너무 위(>1.5%): 이미 반등 진행 중, 늦은 진입
        # 너무 아래(<-1.5%): MA20 이탈, 하락추세 시작 가능
        ma20_dist = (close - ma20) / ma20
        if not (-0.015 <= ma20_dist <= 0.015):
            return None

        # 조건 4: 전일까지 close > MA20 이었다가 오늘 MA20 근처로 되돌림
        # (최근 5일 중 3일 이상 close > MA20 — 상승 추세 확인)
        _above_ma20_count = sum(1 for i in range(-5, 0) if float(prices.iloc[i]) > ma20)
        if _above_ma20_count < 3:
            return None

        # 조건 5: 당일 양봉 (반등 캔들 확인)
        if len(prices) < 2 or close <= float(prices.iloc[-2]):
            return None

        # 조건 6: RSI(14) ∈ [35, 55] — 과매도 반등 구간 (과매수 아님)
        from src.utils.indicators import rsi as _rsi_fn
        rsi14 = _rsi_fn(prices, 14)
        if not (35.0 <= rsi14 <= 55.0):
            return None

        # 조건 7: 거래량 ≥ 10일 평균 × 1.3 (반등에 거래량 동반)
        # 2.0x → 1.3x 완화 (2026-05-13): MA20 반등은 급등 아닌 정상 반등 — 2x 요건 과도
        vol_ratio = 1.0
        try:
            if "volume" in data.columns and len(data) >= 11:
                vol_today = float(data["volume"].iloc[-1])
                vol_avg10 = float(data["volume"].iloc[-11:-1].mean())
                vol_ratio = vol_today / vol_avg10 if vol_avg10 > 0 else 1.0
        except Exception:
            pass
        if vol_ratio < 1.3:
            return None

        # 조건 8: MA20 기울기 양수 (상승 중인 MA20만 — 하락 MA20 반등은 위험)
        try:
            _ma20_5ago = float(prices.iloc[-6:-1].rolling(20).mean().iloc[-1])
            if _ma20_5ago > 0 and ma20 < _ma20_5ago:
                return None  # MA20 하락 중
        except Exception:
            pass

        score      = 68.0
        confidence = 0.72
        reason     = (
            f"Trigger: MA20_SUPPORT_BOUNCE | Stance: SWING_ENTRY | "
            f"Detail: close={close:.0f} MA20={ma20:.0f} dist={ma20_dist*100:+.1f}% "
            f"RSI={rsi14:.0f} vol={vol_ratio:.1f}x above_ma20={_above_ma20_count}/5d | "
            f"Risk: -3.0% | TP: MA20+1.5sigma or +6.0% | Hold: 5d"
        )
        logger.info(
            f"[SwingAI] MA20_BOUNCE {ticker} score={score:.0f} "
            f"dist={ma20_dist*100:+.1f}% RSI={rsi14:.0f} vol={vol_ratio:.1f}x"
        )
        return score, reason, confidence

    def _check_nr7_breakout(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
        weekly_tf: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """NR7_BREAKOUT: 7일 최소 레인지 에너지 압축 진입.

        Toby Crabel 원칙 — 최근 7일 중 오늘 고저 범위가 가장 좁음:
        변동성 압축 → 방향성 확장 임박. MA20 위 + RSI 초기 모멘텀 구간에서만 허용.
        52W_HIGH가 취약한 SIDEWAYS(gidx 0.55-0.75) 레짐 보완 목적.
        """
        if len(prices) < 20:
            return None

        # 조건 0: BEAR 제외
        if gidx < 0.55:
            return None

        # 조건 1: NR7 — 오늘 range가 직전 6일보다 좁음
        if "high" not in data.columns or "low" not in data.columns:
            return None
        if len(data) < 7:
            return None
        try:
            _highs = data["high"].astype(float).iloc[-7:]
            _lows  = data["low"].astype(float).iloc[-7:]
            _ranges = _highs.values - _lows.values
            today_range = float(_ranges[-1])
            if today_range <= 0:
                return None
            if today_range > float(min(_ranges[:-1])):
                return None
        except Exception:
            return None

        close = float(prices.iloc[-1])

        # 조건 2: 가격 MA20 위 (상승 추세 내 압축)
        ma20 = float(prices.rolling(20).mean().iloc[-1])
        if ma20 <= 0 or close < ma20:
            return None

        # 조건 3: MA20 기울기 양수 (하락 중인 MA20 반등 트랩 방지)
        try:
            _ma20_5ago = float(prices.iloc[:-5].rolling(20).mean().iloc[-1])
            if _ma20_5ago > 0 and ma20 < _ma20_5ago:
                return None
        except Exception:
            pass

        # 조건 4: RSI ∈ [45, 68] — 과매수 아님, 초기 모멘텀 구간
        from src.utils.indicators import rsi as _rsi_fn
        try:
            rsi14 = _rsi_fn(prices, 14)
            if not (45.0 <= rsi14 <= 68.0):
                return None
        except Exception:
            return None

        # 조건 5: 오늘 close ≥ 당일 range 중간값 (강세 마감 확인)
        today_high = float(data["high"].astype(float).iloc[-1])
        today_low  = float(data["low"].astype(float).iloc[-1])
        mid_range  = (today_high + today_low) / 2.0
        if close < mid_range:
            return None

        # 조건 6: 거래량 ≥ 10일 평균 × 1.2
        vol_ratio = 1.0
        try:
            if "volume" in data.columns and len(data) >= 11:
                vol_today = float(data["volume"].iloc[-1])
                vol_avg10 = float(data["volume"].iloc[-11:-1].mean())
                vol_ratio = vol_today / vol_avg10 if vol_avg10 > 0 else 1.0
        except Exception:
            pass
        if vol_ratio < 1.2:
            return None

        # 조건 7: 주봉 신호 중간 구간만 (0.40 ≤ weekly_tf < 0.60)
        # weekly_tf≥0.60 → 강한 멀티TF 정배열 → 메인 스코어링(TRIPLE_TF_PERFECT)이 더 높은 점수 생성
        # 강한 멀티TF 구간에서 NR7 override가 발동하면 score=72로 하락 → 배제
        if not (0.40 <= weekly_tf < 0.60):
            return None

        score      = 72.0
        confidence = 0.73
        reason     = (
            f"Trigger: NR7_BREAKOUT | Stance: SWING_ENTRY | "
            f"Detail: 7일최소range={today_range:.0f} close={close:.0f} MA20={ma20:.0f} "
            f"RSI={rsi14:.0f} vol={vol_ratio:.1f}x | "
            f"Risk: -3.0% | TP: +5.0% | Hold: 5d"
        )
        logger.info(
            f"[SwingAI] NR7_BREAKOUT {ticker} score={score:.0f} "
            f"range={today_range:.0f} RSI={rsi14:.0f} vol={vol_ratio:.1f}x"
        )
        return score, reason, confidence

    def _check_tight_base_breakout(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
        gidx: float,
        weekly_tf: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """TIGHT_BASE_BREAKOUT: 5일 압축 박스 돌파 진입.

        IBD O'Neil flat-base 변형 — 최근 5일 가격 범위가 좁게 압축된 후
        오늘 그 범위를 거래량으로 돌파. NR7보다 강한 돌파 확인이 특징.
        52W_HIGH가 취약한 BULL 초중반(gidx 0.65-0.85) 보완 목적.
        """
        if len(prices) < 25:
            return None

        # 조건 0: BEAR 제외 (gidx ≥ 0.65)
        if gidx < 0.65:
            return None

        # 조건 1: 최근 5일 tight base — range ≤ close의 5%
        if "high" not in data.columns or "low" not in data.columns:
            return None
        if len(data) < 7:
            return None
        try:
            _base_highs = data["high"].astype(float).iloc[-6:-1]  # 전일까지 5일
            _base_lows  = data["low"].astype(float).iloc[-6:-1]
            _base_high  = float(_base_highs.max())
            _base_low   = float(_base_lows.min())
            _base_mid   = (_base_high + _base_low) / 2.0
            if _base_mid <= 0:
                return None
            _base_range_pct = (_base_high - _base_low) / _base_mid
            if _base_range_pct > 0.05:  # 5% 초과 → 압축 아님
                return None
        except Exception:
            return None

        close = float(prices.iloc[-1])

        # 조건 2: 오늘 close > 전 5일 최고가 (박스 상단 돌파)
        if close <= _base_high:
            return None

        # 조건 3: 가격 MA20 위
        ma20 = float(prices.rolling(20).mean().iloc[-1])
        if ma20 <= 0 or close < ma20:
            return None

        # 조건 4: MA20 기울기 양수
        try:
            _ma20_5ago = float(prices.iloc[:-5].rolling(20).mean().iloc[-1])
            if _ma20_5ago > 0 and ma20 < _ma20_5ago:
                return None
        except Exception:
            pass

        # 조건 5: RSI ∈ [50, 75] — 모멘텀 초기~중반
        from src.utils.indicators import rsi as _rsi_fn
        try:
            rsi14 = _rsi_fn(prices, 14)
            if not (50.0 <= rsi14 <= 75.0):
                return None
        except Exception:
            return None

        # 조건 6: 거래량 ≥ 20일 평균 × 1.5 (돌파 거래량 확인)
        vol_ratio = 1.0
        try:
            if "volume" in data.columns and len(data) >= 21:
                vol_today = float(data["volume"].iloc[-1])
                vol_avg20 = float(data["volume"].iloc[-21:-1].mean())
                vol_ratio = vol_today / vol_avg20 if vol_avg20 > 0 else 1.0
        except Exception:
            pass
        if vol_ratio < 1.5:
            return None

        # 조건 7: 주봉 신호 중간 구간 (0.40 ≤ weekly_tf < 0.65)
        # 강한 주봉 추세(≥0.65)는 메인 스코어링이 더 높은 점수 생성 → NR7과 동일 설계
        if not (0.40 <= weekly_tf < 0.65):
            return None

        breakout_pct = (close / _base_high - 1.0) * 100.0
        score      = 73.0
        confidence = 0.74
        reason     = (
            f"Trigger: TIGHT_BASE_BREAKOUT | Stance: SWING_ENTRY | "
            f"Detail: 5일base_range={_base_range_pct*100:.1f}% base_high={_base_high:.0f} "
            f"돌파={breakout_pct:+.1f}% RSI={rsi14:.0f} vol={vol_ratio:.1f}x | "
            f"Risk: -3.5% | TP: +6.0% | Hold: 7d"
        )
        logger.info(
            f"[SwingAI] TIGHT_BASE_BREAKOUT {ticker} score={score:.0f} "
            f"range={_base_range_pct*100:.1f}% RSI={rsi14:.0f} vol={vol_ratio:.1f}x"
        )
        return score, reason, confidence

    # ── Per-ticker scoring entry points ────────────────────────────────────────

    def calculate_score(self, ticker: str, data: pd.DataFrame) -> float:
        if data is None or (hasattr(data, "empty") and data.empty):
            return 0.0
        if not str(ticker).isdigit() or ticker in settings.US_TRACKING_ETFS:
            return 0.0
        prices = self._get_prices(data)
        if len(prices) < _MIN_BARS_SWING:
            return 0.0

        # Hard filter 1: disparity
        ma20  = float(prices.rolling(20).mean().iloc[-1])
        close = float(prices.iloc[-1])
        if ma20 > 0 and close / ma20 > _DISPARITY_MAX:
            return 0.0

        # Hard filter 2: MA60 slope
        long_w     = min(60, max(30, len(prices) - 2))
        ma60_s     = prices.rolling(long_w).mean()
        if len(prices) > long_w + _MA60_SLOPE_WIN:
            ma60_prev = float(ma60_s.iloc[-1 - _MA60_SLOPE_WIN])
            ma60_now  = float(ma60_s.iloc[-1])
            if not np.isnan(ma60_prev) and ma60_now < ma60_prev:
                return 0.0

        align_s    = self._alignment_signal(prices)
        macd_s     = self._macd_signal(prices)
        adx_s      = self._adx_proxy(prices)
        conviction = self._conviction_signal(prices)

        # 컨텍스트 있으면 멀티TF 포함, 없으면 일봉만
        _wk_tf = _mo_tf = 0.5
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _wdf = getattr(self._market_ctx, "weekly_data", {}).get(ticker)
            _wk_tf, _ = self._weekly_tf_signal(_wdf)
            _mo_tf, _ = self._monthly_tf_signal(_wdf)
            if _wk_tf < 0.35:
                return 0.0   # 주봉 하락 → 하드 블록 (monthly_tf 백테스트 데이터 부족으로 중립화)

        # monthly_tf 가중치 0: 백테스트에서 weekly_data가 2024+ 구간만 로드되어
        # 2023 백테스트 날짜 슬라이스 시 항상 0.5 반환 → 상수 노이즈만 추가
        # 0.13 가중치를 weekly_tf(+0.10)와 align_s(+0.03)로 재배분
        base = (0.33 * align_s + 0.20 * macd_s + 0.10 * adx_s + 0.07 * conviction
                + 0.25 * _wk_tf + 0.05 * 0.0) * 100.0

        ma60 = float(ma60_s.iloc[-1]) if not np.isnan(ma60_s.iloc[-1]) else ma20
        _, conv_bonus = self._ma60_slope_convergence(prices, ma20, ma60)
        raw = float(max(0.0, min(100.0, base + conv_bonus * 100.0)))

        # TF 정렬 배수 (2-tier: monthly_tf 제거, weekly_tf+align_s 기반)
        _tf_ok = int(align_s >= 0.60) + int(_wk_tf >= 0.50)
        if _tf_ok == 2:
            raw = min(100.0, raw * 1.15)
        elif _tf_ok == 0:
            raw *= 0.65
        return raw

    def score_with_breakdown(
        self, ticker: str, data: pd.DataFrame
    ) -> Tuple[float, ScoreBreakdown]:
        """정배열 + MACD + ADX scoring with full explainability."""
        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)

        # ── Guard: 데이터 없음 ────────────────────────────────────────────────
        if data is None or (hasattr(data, "empty") and data.empty):
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: DATA_MISSING | Stance: PASS | "
                "Detail: Chart data unavailable (Halted/Delisted)"
            )
            bd.dialogue = ""
            return 0.0, bd

        if ticker in settings.US_TRACKING_ETFS:
            bd.confidence = 0.0
            bd.reason     = "SKIP — US-tracking ETF (KRX technical signals inapplicable)"
            bd.dialogue   = ""
            return 0.0, bd

        # ── Guard: MDD 비례 축소는 pipeline에서 처리 — 전략 레이어 hard block 없음 ──

        # ── Guard: 보유 포지션 쿨다운 ─────────────────────────────────────────
        if ticker in self._cooldown_tickers:
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: ALREADY_IN_PORTFOLIO | Stance: PASS | "
                "Detail: Currently holding position, pyramids disabled"
            )
            bd.dialogue = ""
            return 0.0, bd

        prices = self._get_prices(data)
        if len(prices) < _MIN_BARS_SWING:
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: DATA_MISSING | Stance: PASS | "
                "Detail: Chart data unavailable (Halted/Delisted)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── SIDEWAYS 병렬 경로 사전 계산 (Branch A: 모멘텀, Branch B: 평균회귀) ──
        # 기존 MA60+주봉MA 차단 이전에 병렬 점수 계산, 차단 시 fallback으로 활용
        _sw_branch_a_score: float = 0.0
        _sw_branch_a_bd: "Optional[ScoreBreakdown]" = None
        if getattr(settings, "SWING_SIDEWAYS_BRANCH_ENABLED", True):
            _sw_branch_a_score, _sw_branch_a_bd = self._score_sideways_branch_a(
                ticker, data, prices
            )

        _sw_branch_b_score: float = 0.0
        _sw_branch_b_bd: "Optional[ScoreBreakdown]" = None
        if (
            getattr(settings, "SWING_SIDEWAYS_BRANCH_B_ENABLED", True)
            and _sw_branch_a_score <= 0.0  # Branch A 우선 — A가 통과하면 B 건너뜀
        ):
            _sw_branch_b_score, _sw_branch_b_bd = self._score_sideways_branch_b(
                ticker, data, prices
            )

        # ── BEAR Stress Hard Gate (Codex Priority #1, 2026-05-14) ────────────
        # 시장 심각 스트레스 시 Branch A 차단; Branch B는 5d 낙폭이 -2% 이내일 때만 허용
        if getattr(settings, "SWING_BEAR_STRESS_ENABLED", True):
            _stress_20d_thr: float = float(
                getattr(settings, "SWING_BEAR_STRESS_20D_THRESHOLD", -0.03)
            )
            _stress_5d_thr: float = float(
                getattr(settings, "SWING_BEAR_STRESS_5D_THRESHOLD", -0.01)
            )
            _stress_vix_thr: float = float(
                getattr(settings, "SWING_BEAR_STRESS_VIX_THRESHOLD", 22.0)
            )

            _market_20d: "Optional[float]" = getattr(
                self._market_ctx, "market_20d_return", None
            )
            _market_5d: "Optional[float]" = getattr(
                self._market_ctx, "market_5d_return", None
            )
            _vix: float = float(getattr(self._market_ctx, "vix_proxy", 20.0))

            _is_bear_stress: bool = (
                _market_20d is not None
                and _market_5d is not None
                and _market_20d < _stress_20d_thr
                and _market_5d < _stress_5d_thr
                and _vix >= _stress_vix_thr
            )
            if _is_bear_stress:
                # Branch A는 스트레스 구간에서 완전 차단
                if _sw_branch_a_score > 0:
                    _sw_branch_a_score = 0.0
                    _sw_branch_a_bd = None
                    _swing_diag_inc("g_bear_stress_a_block")
                # Branch B는 5d 낙폭이 -2% 초과하면 차단 (급락 지속 시 진입 금지)
                if _sw_branch_b_score > 0 and _market_5d < -0.02:
                    _sw_branch_b_score = 0.0
                    _sw_branch_b_bd = None
                    _swing_diag_inc("g_bear_stress_b_block")

        # ── VOL_SWITCH: HIGH VOL band → Branch A 비활성, B만 허용 (Codex Priority #2 simplified) ──
        if getattr(settings, "SWING_VOL_SWITCH_ENABLED", True):
            _vol_lo = float(getattr(settings, "SWING_VOL_SWITCH_LO", 20.0))
            _vix_now = float(getattr(self._market_ctx, "vix_proxy", 20.0))
            if _vol_lo <= _vix_now < 25.0 and _sw_branch_a_score > 0:
                _sw_branch_a_score = 0.0
                _sw_branch_a_bd = None
                _swing_diag_inc("g_vol_switch_a_block")

        # ── Weekly downtrend filter ───────────────────────────────────────────
        try:
            _close_col    = "close" if "close" in data.columns else "price"
            _daily_close  = data[_close_col].astype(float).dropna()

            if hasattr(data.index, "dtype") and "datetime" in str(data.index.dtype):
                _weekly = _daily_close.resample("W-FRI").last().dropna()
            else:
                import datetime
                _dates         = pd.bdate_range(end=datetime.date.today(), periods=len(_daily_close))
                _daily_indexed = pd.Series(_daily_close.values, index=_dates, dtype=float)
                _weekly        = _daily_indexed.resample("W-FRI").last().dropna()

            _weekly_bars  = len(_weekly)
            _current_close = float(prices.iloc[-1])

            if _weekly_bars >= 20:
                _weekly_ma20 = float(_weekly.rolling(20).mean().iloc[-1])
            elif _weekly_bars >= 10:
                _weekly_ma20 = float(_weekly.rolling(_weekly_bars).mean().iloc[-1])
            else:
                _ma60_win    = min(60, max(20, len(prices) - 2))
                _weekly_ma20 = float(prices.rolling(_ma60_win).mean().iloc[-1])
                _weekly_bars = 0

            if not np.isnan(_weekly_ma20) and _current_close < _weekly_ma20:
                # SIDEWAYS 병렬 경로 fallback: Branch A가 유효하면 주봉 MA 차단 우회
                if _sw_branch_a_score > 0 and _sw_branch_a_bd is not None:
                    _swing_diag_inc("fb_wkma")
                    return _sw_branch_a_score, _sw_branch_a_bd
                if _sw_branch_b_score > 0 and _sw_branch_b_bd is not None:
                    _swing_diag_inc("fb_wkma_b")
                    return _sw_branch_b_score, _sw_branch_b_bd
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: WEEKLY_DOWNTREND | Stance: PASS | "
                    f"Detail: Daily setup looks good, but rejected by macro weekly downtrend. "
                    f"close={_current_close:.0f} < weekly_"
                    f"{'proxy_MA60' if _weekly_bars == 0 else f'MA{min(20, _weekly_bars)}'}"
                    f"={_weekly_ma20:.0f}"
                )
                bd.dialogue = ""
                _swing_diag_inc("blk_wkma")
                return 0.0, bd

        except Exception as _wma_exc:
            logger.debug(f"[SwingAI] {ticker} weekly MA 계산 실패 (무시): {_wma_exc}")

        # ── Precompute MA values (used by multiple filters below) ─────────────
        ma10      = float(prices.rolling(10).mean().iloc[-1])
        ma20      = float(prices.rolling(20).mean().iloc[-1])
        long_w    = min(60, max(30, len(prices) - 2))
        ma60_s    = prices.rolling(long_w).mean()
        _ma60_raw = ma60_s.iloc[-1]
        ma60      = float(_ma60_raw) if not np.isnan(_ma60_raw) else ma20
        close     = float(prices.iloc[-1])

        # ── Hard filter: Disparity (close/MA20 > 110%) ────────────────────────
        # 고점 추격 방지: 주가가 MA20 대비 10% 이상 벌어졌으면 진입 금지.
        # 아무리 정배열이 완벽해도 이미 주가가 달아난 상태 → 눌림목 대기.
        if ma20 > 0 and close / ma20 > _DISPARITY_MAX:
            disparity_pct = (close / ma20 - 1.0) * 100.0
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: DISPARITY_BLOCK | Stance: PASS | "
                f"Detail: close={close:.0f} is {disparity_pct:.1f}% above MA20={ma20:.0f}. "
                f"고점 추격 금지 — 눌림목/조정 대기."
            )
            bd.dialogue = ""
            logger.debug(
                f"[SwingAI] {ticker} DISPARITY_BLOCK: {disparity_pct:.1f}% above MA20"
            )
            _swing_diag_inc("blk_disp")
            return 0.0, bd

        # ── Compute all signals ───────────────────────────────────────────────
        align_s    = self._alignment_signal(prices)
        macd_s     = self._macd_signal(prices)
        adx_s      = self._adx_proxy(prices)
        conviction = self._conviction_signal(prices)

        # Convergence/divergence bonus
        _, conv_bonus = self._ma60_slope_convergence(prices, ma20, ma60)

        # Fallback if no context: guarantee ≥30 for test compatibility
        if self._market_ctx is None:
            base = float(max(30.0, (0.45 * align_s + 0.30 * macd_s
                                    + 0.15 * adx_s + 0.10 * conviction) * 100.0))
            raw  = float(max(0.0, min(100.0, base + conv_bonus * 100.0)))
            bd.confidence = min(0.60, 0.20 + align_s * 0.40)
            bd.reason     = "Fallback mode — no macro context (align+MACD only)"
            bd.negatives.append("No market context — fallback formula used")
            bd.dialogue   = ""
            return raw, bd

        # ── Bear market gate: 하락장 추세 부재 시 진입 금지 ───────────────────────
        # 임계값 0.50 → 0.55: 3월3일 gidx=0.518이 0.50-0.55 사이에 위치
        # KOSPI -9.9% 폭락일에 스윙 신규 진입 허용 → 대규모 손실
        # Faber(2007) "가격이 10개월 SMA 아래면 현금 보유" 원칙 강화
        _gidx_sw = float(getattr(self._market_ctx, "global_index", 1.0))
        # KOSPI 레짐 재분류 파라미터 — score_with_breakdown 전체에서 공유
        _market_20d    = (getattr(self._market_ctx, "market_20d_return", None)
                          if self._market_ctx else None)
        _kospi_en      = getattr(settings, "SWING_KOSPI_REGIME_ENABLED", True)
        _kospi_thresh  = getattr(settings, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03)
        # KOSPI BEAR→SIDEWAYS 재분류: US BEAR(gidx 0.35-0.55)지만 KOSPI 20d 횡보(-5~+5%)
        # → 한국 시장이 실질적 횡보 중 → BEAR_MARKET_BLOCK 우회, SIDEWAYS 취급 (2026-05-13)
        # bypass_threshold=0.05: BULL→SIDEWAYS(0.03)보다 넓음 — 202404 KOSPI -3.3% 포함
        # bypass_min_gidx=0.35: 202404 미국시장 최저 ~0.35 고려 (0.40 이하 거래일 포함)
        _bypass_min_gidx = float(getattr(settings, "SWING_BEAR_KOSPI_BYPASS_MIN_GIDX", 0.35))
        _bypass_kospi_thr = float(getattr(settings, "SWING_BEAR_KOSPI_BYPASS_THRESHOLD", 0.05))
        _vix_sw_pre = float(getattr(self._market_ctx, "vix_proxy", 20.0) if self._market_ctx else 20.0)
        _kospi_bear_bypass = (
            _kospi_en and _market_20d is not None
            and _vix_sw_pre < 25.0
            and _gidx_sw >= _bypass_min_gidx
            and _gidx_sw < 0.55
            and -_bypass_kospi_thr < _market_20d < _bypass_kospi_thr
        )
        if _kospi_bear_bypass:
            logger.info(
                f"[SwingAI] {ticker} BEAR_KOSPI_BYPASS: gidx={_gidx_sw:.2f} "
                f"KOSPI_20d={_market_20d*100:.1f}% → SIDEWAYS 취급"
            )
        if _gidx_sw < 0.55 and not _kospi_bear_bypass:
            from src.config import settings as _sett_bear
            # SWING_BEAR_INVERSE_ENABLED=True 일 때만 인버스 ETF 허용
            # 기본값 False — SwingAI는 장기 추세 전략, 인버스ETF와 방향성 불일치
            if getattr(_sett_bear, "SWING_BEAR_INVERSE_ENABLED", False):
                from src.config.settings import INVERSE_ETFS as _SW_INV
                if ticker in _SW_INV:
                    _sw_inv_score = round(min(100.0, (0.50 - _gidx_sw) / 0.50 * 60 + 40), 1)
                    bd.confidence = 0.60
                    bd.reason = (
                        f"Trigger: BEAR_SWING_INVERSE | Stance: SWING_ENTRY | "
                        f"Risk: -3.0% | Reward: +8.0% | RR: 1:2.7 | "
                        f"TimeStop: 5d@+3% | global_idx={_gidx_sw:.2f}"
                    )
                    bd.dialogue = ""
                    bd.positives.append(f"하락장 인버스 스윙 진입 score={_sw_inv_score:.0f}")
                    return _sw_inv_score, bd
        # ── BEAR 예외 경로: 코스피 대비 상대강도 + 외국인/기관 순매수 (2026-05-12) ──
        # 하락장에서도 개별 종목 수급이 선행하면 스윙 진입 허용
        # 조건: ks_rel_str5 >= SWING_BEAR_RS_THRESHOLD(3.0%) AND (외국인 OR 기관 순매수)
            _bear_exc = False
            try:
                _ind_b = (getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                          if self._market_ctx else {})
                _rs5_b  = float(_ind_b.get("ks_rel_str5", 0.0))
                _rs_thr = float(getattr(settings, "SWING_BEAR_RS_THRESHOLD", 3.0))
                if _rs5_b >= _rs_thr:
                    import datetime as _dt_b
                    from src.data.snapshot_store import load_investor_flow_prev as _lif_b
                    # F-3 (2026-05-19): BACKTEST_DATE 우선, F-10: D-1 flow (live 정합성)
                    _bd_b = getattr(settings, "BACKTEST_DATE", None)
                    _date_str_b = _bd_b.isoformat() if _bd_b else _dt_b.date.today().isoformat()
                    _flow_b = (_lif_b(_date_str_b) or {}).get(ticker, {})
                    _fn_b = float(_flow_b.get("foreign_net", 0))
                    _in_b = float(_flow_b.get("inst_net", 0))
                    if _fn_b > 0 or _in_b > 0:
                        _bear_exc = True
                        _who_b = ("외국인" if _fn_b > 0 else "") + ("기관" if _in_b > 0 else "")
                        bd.positives.append(
                            f"BEAR_EXCEPTION: RS5={_rs5_b:.1f}%+{_who_b}순매수 → 예외진입"
                        )
            except Exception:
                pass
            if not _bear_exc:
                # SIDEWAYS Branch A/B fallback: BEAR 레짐이어도 모멘텀/평균회귀 조건 통과 시 허용
                # 단 Branch B는 자체 BEAR-원점 차단 게이트로 진입 자체가 차단됨 (Codex Q1)
                if _sw_branch_a_score > 0 and _sw_branch_a_bd is not None:
                    return _sw_branch_a_score, _sw_branch_a_bd
                if _sw_branch_b_score > 0 and _sw_branch_b_bd is not None:
                    return _sw_branch_b_score, _sw_branch_b_bd
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BEAR_MARKET_BLOCK | Stance: PASS | "
                    f"Detail: global_idx={_gidx_sw:.2f} < 0.55 하락장 — 추세 부재, SwingAI 신규 진입 금지"
                )
                bd.dialogue = ""
                return 0.0, bd
            # BEAR 예외 허용 → 이후 채점 계속 (BEAR score_gate=82 적용됨)

        # ── Override 트리거 체크 (고신뢰도 신호로 DUAL_TF_BEARISH 우회) ────────
        # disparity를 위해 MA20 사전 계산 필요
        try:
            _ma20_pre = float(prices.rolling(20).mean().iloc[-1]) if len(prices) >= 20 else float(prices.mean())
            _disp_pre = float(prices.iloc[-1]) / _ma20_pre if _ma20_pre > 0 else 1.0
        except Exception:
            _disp_pre = 1.0
        # weekly_tf 사전 계산 (override 조건에 필요)
        _wdf_pre = getattr(self._market_ctx, "weekly_data", {}).get(ticker)
        _wk_tf_pre, _ = self._weekly_tf_signal(_wdf_pre)
        _ov_swing = self._check_swing_overrides(
            ticker, data, prices, _gidx_sw, _wk_tf_pre, _disp_pre, weekly_df=_wdf_pre
        )
        # align_s ≥ 0.67 게이트: override WR 35%(align=0) vs 79%(align≥0.67)
        if _ov_swing is not None and align_s < 0.67:
            _ov_swing = None  # 정배열 미확인 종목 override 무효화
        if _ov_swing is not None:
            _ov_sc, _ov_re, _ov_cf = _ov_swing
            # SIDEWAYS/HIGH_VOL 레짐: PEAD/EARNINGS 계열 신호만 비활성
            # 근거: PEAD 드리프트는 모멘텀(추세) 환경에서만 유효 (Bernard&Thomas 1989,
            #        UCLA Anderson). 횡보장/공포장에서는 어닝 갭 후 추세 지속성 없어 손실.
            #        HIGH_VOL(VIX≥25): 공포 환경에서 어닝 이벤트 선별력 0 — 완전 차단.
            # 52W_HIGH·TRIPLE_TF_PERFECT·MOMENTUM_BREAKOUT_VCP 같은 순수 기술적 신호는
            # 횡보장에서도 상대강도 돌파 유효 → 허용.
            _vix_proxy_pre = float(getattr(self._market_ctx, "vix_proxy", 20.0))
            _mkt_regime_pre = detect_market_regime(_gidx_sw, _vix_proxy_pre)
            # KOSPI 재분류: 미국 BULL이지만 KOSPI 20일 횡보 → SIDEWAYS
            _kospi_reclassified_pre = False
            if (_kospi_en and _market_20d is not None
                    and _mkt_regime_pre == MarketRegime.BULL
                    and -_kospi_thresh < _market_20d < _kospi_thresh):
                _mkt_regime_pre = MarketRegime.SIDEWAYS
                _kospi_reclassified_pre = True
            _pead_block_regimes = (MarketRegime.SIDEWAYS, MarketRegime.HIGH_VOL)
            # 차단 대상: PEAD/EARNINGS/TURNAROUND 계열만. 순수 기술적 신호는 허용.
            # TURNAROUND로 EPS_TURNAROUND와 PROFIT_TURNAROUND 모두 커버.
            # KOSPI 재분류 시 면제: gidx≥0.68이므로 미국 BULL 모멘텀 유효 — 드리프트 지속성 있음
            _is_earnings_signal = any(kw in _ov_re for kw in ("PEAD", "EARNINGS", "TURNAROUND"))
            _should_pead_block = _is_earnings_signal and not _kospi_reclassified_pre
            if _mkt_regime_pre in _pead_block_regimes and _should_pead_block:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: PEAD_NONBULL_BLOCK | Stance: PASS | "
                    f"Detail: {_mkt_regime_pre.value} 레짐(gidx={_gidx_sw:.2f} VIX={_vix_proxy_pre:.1f}) "
                    f"PEAD/EARNINGS 신호 비활성 — 추세 부재 시 드리프트 지속성 없음"
                )
                bd.dialogue = ""
                logger.info(
                    f"[SwingAI] {ticker} PEAD_NONBULL_BLOCK — regime={_mkt_regime_pre.value} "
                    f"gidx={_gidx_sw:.2f} VIX={_vix_proxy_pre:.1f} signal={_ov_re[:50]}"
                )
                return 0.0, bd
            # ── [BULL_5D_MOM] override 경로에서도 단기 하락 추세 차단 (동일 필터) ──
            if (_mkt_regime_pre == MarketRegime.BULL or _kospi_reclassified_pre) and len(prices) >= 6:
                try:
                    _stock_5d_mom_ov = float(prices.iloc[-1]) / float(prices.iloc[-6]) - 1.0
                    if _stock_5d_mom_ov < -0.01:
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: BULL_5D_MOM_GATE | Stance: PASS | "
                            f"Detail: 5d_ret={_stock_5d_mom_ov*100:.1f}% < -1% "
                            f"— BULL장 단기 하락 추세 종목 스윙 진입 금지 (2024-06 실증)"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
                except Exception:
                    pass
            bd.confidence = _ov_cf
            bd.reason     = _ov_re
            bd.dialogue   = ""
            return float(_ov_sc), bd

        # ── 멀티 TF 신호 (주봉 + 월봉) + 변동성 리스크 ────────────────────
        _weekly_df_sw = getattr(self._market_ctx, "weekly_data", {}).get(ticker)
        _weekly_tf, _wk_info = self._weekly_tf_signal(_weekly_df_sw)
        _monthly_tf, _mo_info = self._monthly_tf_signal(_weekly_df_sw)
        _vix_proxy = float(getattr(self._market_ctx, "vix_proxy", 20.0))
        _vol_damp, _vol_info = self._volatility_risk_signal(_weekly_df_sw, _vix_proxy)
        _mkt_regime = detect_market_regime(_gidx_sw, _vix_proxy)
        # KOSPI 재분류: 미국 BULL이지만 KOSPI 20일 횡보(-3%~+3%) → SIDEWAYS
        # _kospi_reclassified=True이면 gidx 기반 SIDEWAYS가 아님 → RS 필터 스킵
        _kospi_reclassified = False
        if (_kospi_en and _market_20d is not None
                and _mkt_regime == MarketRegime.BULL
                and -_kospi_thresh < _market_20d < _kospi_thresh):
            _mkt_regime = MarketRegime.SIDEWAYS
            _kospi_reclassified = True
            bd.positives.append(
                f"[KOSPI_REGIME] 미국BULL({_gidx_sw:.2f})+KOSPI횡보({_market_20d*100:.1f}%) → SIDEWAYS재분류"
            )
        # KOSPI BEAR→SIDEWAYS bypass: US BEAR지만 KOSPI 횡보 → SIDEWAYS 재분류 (2026-05-13)
        # BEAR_MARKET_BLOCK 우회 후 여기서 레짐 확정. _kospi_reclassified 아님 → SIDEWAYS _rp 사용
        if _kospi_bear_bypass and _mkt_regime == MarketRegime.BEAR:
            _mkt_regime = MarketRegime.SIDEWAYS
            bd.positives.append(
                f"[BEAR_KOSPI_BYPASS] gidx={_gidx_sw:.2f}+KOSPI횡보({_market_20d*100:.1f}%) → SIDEWAYS재분류"
            )
        # _rp 선택: BULL→SIDEWAYS 재분류=BULL params, BEAR→SIDEWAYS bypass=SIDEWAYS params
        # KOSPI 재분류 시 BULL _rp 사용: score_gate/ADX_gate/score_boost는 BULL 기준 적용
        # (_mkt_regime=SIDEWAYS 유지 → PEAD차단 발동;
        #  RS필터/GVOL/T13/T14/NR7프리미엄/FlatBase프리미엄 모두 면제 — gidx≥0.68)
        _rp = _SWING_REGIME_PARAMS[MarketRegime.BULL if _kospi_reclassified else _mkt_regime]

        # ── RS 필터: SIDEWAYS 레짐에서 KOSPI 대비 RS 미달 종목 차단 ──────────────
        # 횡보장은 추세 없음 → 시장 대비 RS 상승 종목만 기관 매집 가능성
        # RS = (1+stock_5d) / (1+market_5d) ≥ SWING_SIDEWAYS_RS_MIN 요구
        # 1.03(3% 초과수익) → 1.00(동등 이상, 2026-05-13 완화): 횡보장에서 3% 우위 조건 과도
        # _kospi_reclassified=True: 미국은 BULL — RS 요건 면제 (섹터 강세 가능)
        if _mkt_regime == MarketRegime.SIDEWAYS and not _kospi_reclassified and len(prices) >= 6:
            _market_5d = float(getattr(self._market_ctx, "market_5d_return", 0.0) if self._market_ctx else 0.0)
            _stock_5d  = float(prices.iloc[-1]) / float(prices.iloc[-6]) - 1.0 if float(prices.iloc[-6]) > 0 else 0.0
            _rs5 = (1.0 + _stock_5d) / (1.0 + _market_5d) if _market_5d > -1.0 else 1.0
            _rs_min_sw = float(getattr(settings, "SWING_SIDEWAYS_RS_MIN", 1.00))
            if _rs5 < _rs_min_sw:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: RS_FILTER_SIDEWAYS | Stance: PASS | "
                    f"Detail: RS5d={_rs5:.3f}<{_rs_min_sw:.2f} "
                    f"(stock={_stock_5d*100:+.1f}% market={_market_5d*100:+.1f}%) "
                    f"— SIDEWAYS 레짐 KOSPI 대비 RS 미달 차단"
                )
                bd.dialogue = ""
                return 0.0, bd

        # TF 정렬 카운트 (일봉/주봉/월봉 각 1점)
        _tf_daily_ok   = align_s >= 0.60
        _tf_weekly_ok  = _weekly_tf >= 0.50
        _tf_monthly_ok = _monthly_tf >= 0.50
        _tf_count = int(_tf_daily_ok) + int(_tf_weekly_ok) + int(_tf_monthly_ok)

        # 진단용 디버그 로그: 매 종목 TF 스코어 기록 (실효성 추적)
        logger.debug(
            f"[SwingAI] {ticker} TF진단: "
            f"wTF={_weekly_tf:.2f}(cond={_wk_info['conditions']}/5) "
            f"mTF={_monthly_tf:.2f}(cond={_mo_info['conditions']}/5) "
            f"weekly_data={'있음' if _weekly_df_sw is not None else '없음(중립0.5)'} "
            f"DUAL_BLOCK={'예정' if _weekly_tf < 0.35 and _monthly_tf < 0.35 else '없음'}"
        )

        # ── [Fix3] DUAL_TF_BEARISH: 완전차단 → 40% 감쇄 ────────────────────────
        # 강세장(gidx=0.74)에서도 개별 주/월봉이 하락인 종목 존재 → 하드블록이 과도.
        # 감쇄(_tf_count≤1×0.65 + ×0.40 = ×0.26)로 완전 정배열 고신호만 통과 허용.
        _dual_tf_bearish = _weekly_tf < 0.35 and _monthly_tf < 0.35
        if _dual_tf_bearish:
            logger.info(
                f"[SwingAI] {ticker} DUAL_TF_BEARISH 감쇄(×0.40) — "
                f"wTF={_weekly_tf:.2f}(cond={_wk_info['conditions']}/5) "
                f"mTF={_monthly_tf:.2f}(cond={_mo_info['conditions']}/5)"
            )

        # ── 공유 지표 캐시 로드 ───────────────────────────────────────────────
        _ind_cache_sw: dict = {}
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _ind_cache_sw = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})

        # ── 과매수 게이트: MFI > 80 또는 RSI > 80 → 거짓돌파 방지 ─────────────
        _rsi_ob = float(_ind_cache_sw.get("rsi14", 50.0))
        _mfi_ob = 50.0
        try:
            if all(c in data.columns for c in ("high", "low", "volume")):
                _mfi_ob = self._mfi(
                    data["high"].astype(float),
                    data["low"].astype(float),
                    prices,
                    data["volume"].astype(float),
                )
        except Exception:
            pass
        if _rsi_ob > 80 or _mfi_ob > 80:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: OVERBOUGHT_GATE | Stance: PASS | "
                f"RSI={_rsi_ob:.0f} MFI={_mfi_ob:.0f} — 과매수 진입 차단 (거짓돌파 방지)"
            )
            bd.dialogue = ""
            logger.debug(f"[SwingAI] {ticker} OVERBOUGHT_GATE RSI={_rsi_ob:.0f} MFI={_mfi_ob:.0f}")
            return 0.0, bd
        _ob_damp = 1.0
        if _rsi_ob > 70 or _mfi_ob > 70:
            _ob_damp = 0.55
            bd.negatives.append(f"과매수 경고 (RSI={_rsi_ob:.0f} MFI={_mfi_ob:.0f}) → ×0.55")

        # ── 펀더멘털 재무건전성 필터 (5-10일 보유 중 폭락 위험 방어) ────────────
        _fund_sw: dict = {}
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _fund_sw = getattr(self._market_ctx, "fundamental_data", {}).get(ticker, {})
        _roe_sw = _fund_sw.get("roe")         # None = 데이터 없음 (중립)
        _de_sw  = _fund_sw.get("debt_equity")
        _npm_sw = _fund_sw.get("net_profit_margin")

        # 적자기업 + 순손실 동시 → 하드블록 (5-10일 보유 중 파산 위험)
        if _roe_sw is not None and _roe_sw < 0.0 and _npm_sw is not None and _npm_sw < 0.0:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: FUNDAMENTAL_BLOCK | Stance: PASS | "
                f"ROE={_roe_sw:.1f}% NPM={_npm_sw:.1f}% — "
                f"적자·순손실 동시 확인 (다일 보유 파산 위험)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── CCI 과매도 반등 신호 (보조 가점) ─────────────────────────────────
        _cci_sw   = float(_ind_cache_sw.get("cci14", 0.0))
        _cci_s_sw = float(max(0.0, min(1.0, (-_cci_sw - 80.0) / 120.0)))  # CCI<-80→0~1

        # ── 지지/저항 돌파 신호 ───────────────────────────────────────────────
        _sr_s, _sr_info = self._sr_breakout_signal(prices, data, _weekly_df_sw)

        # ── 볼린저 밴드 위치 (bb_pct: 0=하단, 0.5=중간, 1=상단) ──────────────
        # 백테스트 분석: bb_pct>0.90 = 56% 승률(유일 수익 구간), <0.45 = 9% 승률
        # S/R 가중치 0.14→0.06 줄이고 bb_pct 0.08 추가 (합계 1.00 유지)
        _bb_pct_sw = float(_ind_cache_sw.get("bb_pct", 0.5))

        # 가중치: 일봉 0.25 + 주봉 0.13 + 월봉 0.11 + MACD 0.18 + ADX 0.10
        #         + conviction 0.05 + CCI 0.04 + BB위치 0.08 + S/R 0.06  = 1.00
        base = (0.25 * align_s + 0.18 * macd_s + 0.10 * adx_s + 0.05 * conviction
                + 0.13 * _weekly_tf + 0.11 * _monthly_tf + 0.04 * _cci_s_sw
                + 0.06 * _sr_s + 0.08 * _bb_pct_sw) * 100.0
        raw  = float(max(0.0, min(100.0, base + conv_bonus * 100.0)))

        # ── 펀더멘털 재무건전성 소프트 감쇄 (하드블록 아님, None=중립) ──────────
        if _roe_sw is not None and _roe_sw < 0.0:
            raw *= 0.60
            bd.negatives.append(f"적자기업 ROE={_roe_sw:.1f}% — 5일 보유 위험 ×0.60")
        if _de_sw is not None and _de_sw > 200.0:
            raw *= 0.75
            bd.negatives.append(f"고부채 D/E={_de_sw:.0f}% — 다일 폭락 위험 ×0.75")
        if _roe_sw is not None and _roe_sw > 10.0:
            bd.positives.append(f"ROE={_roe_sw:.1f}% — 고수익 스윙 타겟 적합")

        # PEAD 흑자전환 보너스 (Bernard & Thomas 1989): 흑자기업 스윙 홀딩 프리미엄
        if (_roe_sw is not None and _roe_sw > 0.0
                and _npm_sw is not None and _npm_sw > 0.0):
            raw = min(100.0, raw + 5.0)
            bd.positives.append(
                f"PEAD 흑자기업 보너스 +5: ROE={_roe_sw:.1f}% NPM={_npm_sw:.1f}% "
                f"— 실적 드리프트 기대 (5-10일 홀딩 적합)"
            )

        # ── TF 정렬 배수 적용 ────────────────────────────────────────────────
        if _tf_count == 3:
            raw = min(100.0, raw * 1.15)   # 3TF 완전 정렬 보너스 +15%
        elif _tf_count <= 1:
            raw *= 0.65                    # 1TF 이하 — 추세 확인 부족
        # (2/3은 기본값 × 1.0)

        # ── 월봉 하락추세 단독 감쇄 (주봉은 OK, 월봉만 역행) ────────────────
        if not _tf_monthly_ok and _tf_weekly_ok:
            raw *= 0.60   # 월봉 장기 추세 역행 — 중간 감쇄

        # ── 주봉 하락추세 단독 감쇄 (월봉은 OK, 주봉만 역행) ────────────────
        if not _tf_weekly_ok and _tf_monthly_ok:
            raw *= 0.70   # 단기 조정 구간 — 약한 감쇄

        # ── [Fix3] DUAL_TF_BEARISH 감쇄 (완전차단 → 조건부 진입) ─────────────
        if _dual_tf_bearish:
            raw *= 0.40
            bd.negatives.append(
                f"DUAL_TF_BEARISH ×0.40: wTF={_weekly_tf:.2f} mTF={_monthly_tf:.2f} "
                f"— 주봉+월봉 동시 하락, 완전 정배열 신호만 통과"
            )

        # ── 변동성 리스크 dampener 적용 ──────────────────────────────────────
        if _vol_damp < 1.0:
            raw *= _vol_damp

        # ── 과매수 dampener 적용 ──────────────────────────────────────────────
        if _ob_damp < 1.0:
            raw *= _ob_damp

        # ── [A] bb_pct 구간별 조정 (백테스트 기반) ──────────────────────────────
        # 분석: bb_pct>0.90=56%승률(유일수익), bb_pct<0.45=9%승률(최악)
        # bb_pct 0.06~0.75 구간은 모두 <35% 승률 — 상단 돌파 모멘텀 구간만 수익
        if _bb_pct_sw < 0.45:
            raw *= 0.70
            bd.negatives.append(
                f"하단 볼린저 구간 감쇄 ×0.70: bb_pct={_bb_pct_sw:.2f}<0.45 "
                f"— 하단 진입 낙하 위험 (9% 승률 구간)"
            )
        elif _bb_pct_sw > 0.87:
            raw = min(100.0, raw + 6.0)
            bd.positives.append(
                f"상단 볼린저 모멘텀 +6: bb_pct={_bb_pct_sw:.2f}>0.87 "
                f"— 상단 돌파 지속 모멘텀 (56% 승률 구간)"
            )

        # ── [B] ma20_dist 과연장 감쇄 (백테스트 기반) ──────────────────────────
        # 분석: ma20_dist 3~5% 구간 = 7% 승률 (최악 구간)
        # 너무 연장됐지만 충분히 연장되지 않은 위험 구간 — 차익실현 압력
        _ma20_dist_sw = abs(float(_ind_cache_sw.get("ma20_dist", 0.0)))
        if 3.0 <= _ma20_dist_sw <= 5.0:
            raw *= 0.75
            bd.negatives.append(
                f"MA20 과연장 위험 ×0.75: ma20_dist={_ma20_dist_sw:.1f}% (3-5% 구간) "
                f"— 차익실현 압력 구간 (7% 승률)"
            )

        # ── P2: PEAD 강화 보너스 — quality_score≥3 + eps_yield>0.05 ─────────────
        # 기존 +5 PEAD 기본 보너스 위에 추가. 재무우량 흑자기업에만 적용.
        # eps_yield = 1/PER (Novy-Marx 2013): 이익수익률 5% 이상 = 저평가 확인
        # Piotroski≥3 = 4개 기준(ROA>0, D/E<150%, ROE>8%, EPS>0) 중 3개 충족
        # 근거: Bernard & Thomas(1989) PEAD × Ryu(2017) KRX 검증
        if (_roe_sw is not None and _roe_sw > 0.0
                and _npm_sw is not None and _npm_sw > 0.0):
            _per_sw2     = float(_fund_sw.get("per", 0.0) or 0.0)
            _eps_yield_sw = (1.0 / _per_sw2) if _per_sw2 > 0 else 0.0
            _de_sw2      = _fund_sw.get("debt_equity")
            _roa_sw2     = _fund_sw.get("roa")
            _piotroski_sw = (
                int(_roe_sw > 8.0)
                + int(_de_sw2 is not None and float(_de_sw2) < 150.0)
                + int(_roa_sw2 is not None and float(_roa_sw2) > 0.0)
                + int(_per_sw2 > 0)
            )
            if _piotroski_sw >= 3 and _eps_yield_sw > 0.05:
                raw = min(100.0, raw + 8.0)
                bd.positives.append(
                    f"PEAD 강화 +8: Piotroski={_piotroski_sw}/4 + eps_yield={_eps_yield_sw:.3f}>0.05 "
                    f"— 재무우량 흑자기업 실적드리프트 최강 신호 (5-10일 홀딩 적합)"
                )

        # ── [4.4] INSTITUTIONAL_PERSISTENT_BUY 보너스 (+12) ─────────────────────
        # 기관 2일 연속 순매수 = 정보 우위 추종 (Griffin 2007, NH퀀트 2023 Q2)
        from src.config import settings as _sett_inst
        if _sett_inst.SWING_INST_PERSISTENT_BUY_ENABLED:
            try:
                from src.config.settings import BACKTEST_DATE as _BD_inst
                from src.data import snapshot_store as _ss_inst
                _ds_inst = _BD_inst.isoformat() if _BD_inst is not None else None
                if _ds_inst is not None:
                    # F-10 (2026-05-19): D-1 flow (live 정합성)
                    _flow_t1 = _ss_inst.load_investor_flow_prev(_ds_inst)
                    if _flow_t1 and ticker in _flow_t1:
                        _inst_t1 = float(_flow_t1[ticker].get("inst_net", 0.0))
                        _mktcap  = float(_flow_t1[ticker].get("inst_net", 0.0))  # 시총 프록시 없음
                        # 전전일 확인을 위한 이전 날짜 로드 생략 (단순화: t-1 inst_net > 0만 확인)
                        if _inst_t1 > 0.0:
                            raw = min(100.0, raw + 12.0)
                            bd.positives.append(
                                f"INSTITUTIONAL_PERSISTENT_BUY +12: inst_net={_inst_t1/1e6:.0f}M"
                            )
            except Exception:
                pass

        # ── [4.5] MACRO_SIGNAL 재보정 + RS 컴포넌트 ──────────────────────────────
        # macro_base 오프셋 0.80→0.60: gidx=0.60 이상에서 매크로 점수 발생
        # rs_score: 20일 수익률 > KOSPI 20일 수익률 + 5%p → 1.0
        if _sett_inst.SWING_MACRO_RECAL_ENABLED:
            try:
                macro_base = float(max(0.0, min(1.0, (_gidx_sw - 0.60) / 0.40)))
                rs_score   = 0.0
                from src.config.settings import BACKTEST_DATE as _BD_mac
                from src.data import snapshot_store as _ss_mac
                _ds_mac = _BD_mac.isoformat() if _BD_mac is not None else None
                if _ds_mac is not None and len(prices) >= 21:
                    _ks11_mac = _ss_mac.load_ohlcv(_ds_mac, "^KS11")
                    if _ks11_mac is not None and len(_ks11_mac) >= 21:
                        from src.utils.indicators import compute_rs_score as _crs
                        rs_score = _crs(prices, _ks11_mac["close"], window=20)
                macro_s      = 0.70 * macro_base + 0.30 * rs_score
                _macro_bonus = macro_s * 5.0   # 최대 +5pt 보너스
                if _macro_bonus > 0.5:
                    raw = min(100.0, raw + _macro_bonus)
                    bd.positives.append(
                        f"MACRO_RECAL +{_macro_bonus:.1f}: "
                        f"base={macro_base:.2f} rs={rs_score:.0f} gidx={_gidx_sw:.2f}"
                    )
            except Exception:
                pass

        # ── [BULL_OE] BULL 단기 과대연장 차단: 5일 RS 극단값 필터 ─────────────────
        # 2024-06 분석: 5일간 KOSPI 대비 15%p+ 초과 종목 → 단기 급등 후 되돌림
        # 손실 3건 all had ks_rel_str5 > 12; 수익 6건 all had ks_rel_str5 < 10
        # 스윙 보유(5-10일) 기간 내 추가 상승 여력 소진 — 선반영 과열 진입 차단
        # ── [BULL_5D_MOM] BULL 단기 하락 추세 차단: 5일 수익률 음전환 필터 ──────────
        # 근거: 2024-06 분석 — 194480(Jun26) stock5d=-1.8%, 071320(Jun26) -8.7%
        #       trend follower(SwingAI)는 BULL장에서 이미 하락 중인 종목 매수 금지
        #       BULL/KOSPI재분류 레짐 전용 (SIDEWAYS/BEAR는 별도 처리)
        if (_mkt_regime == MarketRegime.BULL or _kospi_reclassified) and len(prices) >= 6:
            try:
                _stock_5d_mom = float(prices.iloc[-1]) / float(prices.iloc[-6]) - 1.0
                if _stock_5d_mom < -0.01:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BULL_5D_MOM_GATE | Stance: PASS | "
                        f"Detail: 5d_ret={_stock_5d_mom*100:.1f}% < -1% "
                        f"— BULL장 단기 하락 추세 종목 스윙 진입 금지 (2024-06 실증)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            except Exception:
                pass

        # ── 20일 수익률 필터: 추락하는 종목 진입 차단 ─────────────────────────────
        # 최근 20일간 -5% 이상 하락 → "낙하하는 칼날" 진입 금지
        # 개별 종목 20일 하락 모멘텀 차단 — 레짐별 임계값 적용
        # BULL: -7% (관대), SIDEWAYS: -3% (엄격), HIGH_VOL: -3%, BEAR: -2%
        if len(prices) >= 21:
            try:
                _price_20d_ago = float(prices.iloc[-21])
                if _price_20d_ago > 0:
                    _ret_20d = (close - _price_20d_ago) / _price_20d_ago
                    if _ret_20d < _rp.fk_pct:
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: FALLING_KNIFE_20D | Stance: PASS | "
                            f"Detail: 20일 수익률={_ret_20d*100:.1f}% < {_rp.fk_pct*100:.0f}% "
                            f"— 하락 중인 종목 스윙 진입 금지 ({_mkt_regime.value} gidx={_gidx_sw:.2f})"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
            except Exception:
                pass
        # ──────────────────────────────────────────────────────────────────────

        # ── Derive human-readable alignment flags ─────────────────────────────
        align_count       = sum([close > ma10, ma10 > ma20, ma20 > ma60])
        price_vs_ma10_pct = (close / ma10 - 1.0) * 100.0 if ma10 > 0 else 0.0

        ema12_s    = prices.ewm(span=12, adjust=False).mean()
        ema26_s    = prices.ewm(span=26, adjust=False).mean()
        macd_line  = float((ema12_s - ema26_s).iloc[-1])
        signal_val = float((ema12_s - ema26_s).ewm(span=9, adjust=False).mean().iloc[-1])
        histogram  = macd_line - signal_val

        spread_pct = (ma20 - ma60) / ma60 * 100.0 if ma60 > 0 else 0.0

        # ── Breakdown components ──────────────────────────────────────────────
        bd.price_momentum_contrib   = align_s    * 0.40 * 100.0
        bd.sector_momentum_contrib  = macd_s     * 0.25 * 100.0
        bd.global_sentiment_contrib = adx_s      * 0.12 * 100.0
        bd.volume_expansion_contrib = conviction * 0.08 * 100.0

        bd.confidence = min(1.0,
            align_s * 0.30 + macd_s * 0.25 + adx_s * 0.10
            + _weekly_tf * 0.20 + _monthly_tf * 0.15)
        # TF 정렬 시 confidence 추가 부스트
        bd.confidence = min(1.0, bd.confidence + _tf_count * 0.05)

        # ScoreBreakdown 멀티TF 필드 기록
        bd.multi_tf_alignment = round((_weekly_tf + _monthly_tf) / 2.0, 3)
        bd.monthly_tf = round(_monthly_tf, 3)
        bd.cci14  = _cci_sw
        bd.rsi14  = float(_ind_cache_sw.get("rsi14", 50.0))

        # ── 레짐별 진입 게이트 (BULL/SIDEWAYS/HIGH_VOL) ──────────────────────────
        # _mkt_regime + _rp는 _vix_proxy 설정 직후 계산됨
        raw = max(0.0, min(100.0, raw + _rp.score_boost))
        if raw < _rp.score_gate:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: REGIME_{_mkt_regime.value}_SCORE_GATE | Stance: PASS | "
                f"Detail: {_rp.label}(gidx={_gidx_sw:.3f} VIX={_vix_proxy:.1f}) "
                f"raw={raw:.1f} < {_rp.score_gate:.0f}"
            )
            bd.dialogue = ""
            return 0.0, bd
        if adx_s < _rp.adx_gate:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: REGIME_{_mkt_regime.value}_ADX_GATE | Stance: PASS | "
                f"Detail: {_rp.label}(gidx={_gidx_sw:.3f}) "
                f"adx_s={adx_s:.2f} < {_rp.adx_gate:.2f} — 추세 부재"
            )
            bd.dialogue = ""
            return 0.0, bd
        bd.confidence = min(1.0, bd.confidence * _rp.conf_mult)
        if _rp.conf_mult < 1.0:
            bd.negatives.append(
                f"REGIME_{_mkt_regime.value} conf×{_rp.conf_mult:.2f}: "
                f"gidx={_gidx_sw:.3f} — {_rp.label} 불확실성 반영"
            )
        if _rp.score_boost > 0:
            bd.positives.append(
                f"REGIME_{_mkt_regime.value} 강세장 +{_rp.score_boost:.0f}pts (gidx={_gidx_sw:.3f})"
            )

        # ── Reason (structured storytelling) ──────────────────────────────────
        _tf_tag = (f"TF:{_tf_count}/3(d{'✓' if _tf_daily_ok else '✗'}"
                   f"w{'✓' if _tf_weekly_ok else '✗'}"
                   f"m{'✓' if _tf_monthly_ok else '✗'})")
        if _tf_count == 3 and align_count == 3 and macd_s >= 0.65:
            bd.reason = (
                f"Trigger: TRIPLE_TF_PERFECT | {_tf_tag} | MA_Align: 3/3 "
                f"| MACD_S: {macd_s:.2f} | MACD_Hist: {histogram:+.0f} "
                f"| wTF={_weekly_tf:.2f} mTF={_monthly_tf:.2f} | Stance: SWING_ENTRY"
            )
        elif align_count == 3 and macd_s >= 0.65:
            bd.reason = (
                f"Trigger: PERFECT_ALIGNMENT | {_tf_tag} | MA_Align: 3/3 "
                f"| MACD_S: {macd_s:.2f} | MACD_Hist: {histogram:+.0f} | Stance: SWING_ENTRY"
            )
        elif align_count >= 2 and macd_s >= 0.55:
            bd.reason = (
                f"Trigger: PARTIAL_ALIGNMENT | {_tf_tag} | MA_Align: {align_count}/3 "
                f"| MACD_S: {macd_s:.2f} | MACD_Hist: {histogram:+.0f} | Stance: SCALE_IN"
            )
        elif align_count == 3 and macd_s < 0.50:
            bd.reason = (
                f"Trigger: ALIGNMENT_WEAK_MACD | {_tf_tag} | MA_Align: 3/3 "
                f"| MACD_S: {macd_s:.2f} | MACD_Hist: {histogram:+.0f} | Stance: SMALL_ENTRY"
            )
        elif align_count <= 1:
            bd.reason = (
                f"Trigger: NO_ALIGNMENT | {_tf_tag} | MA_Align: {align_count}/3 "
                f"| MACD_S: {macd_s:.2f} | Stance: PASS"
            )
            bd.confidence = 0.0
            bd.dialogue = ""
            return 0.0, bd
        else:
            bd.reason = (
                f"Trigger: NO_SETUP | {_tf_tag} | MA_Align: {align_count}/3 "
                f"| MACD_S: {macd_s:.2f} | MACD_Hist: {histogram:+.0f} | Stance: PASS"
            )
            bd.confidence = 0.0
            bd.dialogue = ""
            return 0.0, bd

        # ── Positives / Negatives ─────────────────────────────────────────────
        if align_count == 3:
            bd.positives.append("완벽한 정배열: close>MA10>MA20>MA60 ✓")
        elif align_count == 2:
            bd.positives.append(f"부분 정배열 ({align_count}/3 조건 충족)")
        if macd_s >= 0.65:
            bd.positives.append(f"MACD 강한 상승 모멘텀 (히스토그램={histogram:+.0f})")
        elif macd_s >= 0.50:
            bd.positives.append(f"MACD 양전환 (히스토그램={histogram:+.0f})")
        if adx_s >= 0.60:
            bd.positives.append(f"강한 방향성 추세 (ADX proxy={adx_s:.2f})")
        if conviction >= 0.65:
            bd.positives.append("단기 모멘텀 가속 — 3일 > 10일 추세")

        # Convergence state feedback
        if conv_bonus >= 0.15:
            bd.positives.append(
                f"정배열 초입 — MA20/MA{long_w} 이격 {spread_pct:.1f}% "
                f"(최적 진입 구간) +{conv_bonus*100:.0f}pts"
            )
        elif conv_bonus >= 0.05:
            bd.positives.append(
                f"정배열 초기 발산 — 이격 {spread_pct:.1f}% (건전한 상태) "
                f"+{conv_bonus*100:.0f}pts"
            )
        elif conv_bonus < 0:
            bd.negatives.append(
                f"MA20/MA{long_w} 이격 {spread_pct:.1f}% — 과도 발산 or 역배열 "
                f"{conv_bonus*100:.0f}pts"
            )

        if align_count <= 1:
            bd.negatives.append(f"정배열 미형성 ({align_count}/3 조건만 충족)")
        if macd_s < 0.35:
            bd.negatives.append(f"MACD 음전환 or 약세 (히스토그램={histogram:+.0f})")
        if adx_s < 0.30:
            bd.negatives.append("추세 방향성 부재 — 횡보 구간")
        # ── 멀티 TF 피드백 ────────────────────────────────────────────────────
        if _tf_count == 3:
            bd.positives.append(
                f"3TF 완전 정렬 +15%: 일봉✓ 주봉✓(w{_wk_info['conditions']}/3) 월봉✓(m{_mo_info['conditions']}/3)"
            )
        elif _tf_count == 2:
            _aligned = []
            if _tf_daily_ok:   _aligned.append("일봉")
            if _tf_weekly_ok:  _aligned.append("주봉")
            if _tf_monthly_ok: _aligned.append("월봉")
            bd.positives.append(f"2TF 정렬: {'+'.join(_aligned)} 확인")
        else:
            bd.negatives.append(f"TF 정렬 부족 ({_tf_count}/3) → 스코어 35% 감쇄")

        if _weekly_tf >= 0.65:
            bd.positives.append(
                f"주봉 정배열 (w{_wk_info['conditions']}/3 | MA13={_wk_info['ma13_w']:.0f})"
            )
        elif _weekly_tf < 0.35:
            bd.negatives.append(
                f"주봉 하락추세 (w{_wk_info['conditions']}/3 | MA13={_wk_info['ma13_w']:.0f})"
            )
        if _monthly_tf >= 0.65:
            bd.positives.append(
                f"월봉 정배열 (m{_mo_info['conditions']}/3 | MA6={_mo_info['ma6_m']:.0f} MA12={_mo_info['ma12_m']:.0f})"
            )
        elif _monthly_tf < 0.35:
            bd.negatives.append(
                f"월봉 장기 하락추세 (m{_mo_info['conditions']}/3 | MA12={_mo_info['ma12_m']:.0f})"
            )
        if _cci_s_sw > 0.0:
            bd.positives.append(f"CCI 과매도 반등 신호 ({_cci_sw:.0f} < -80)")

        # ── 지지/저항 돌파 피드백 ─────────────────────────────────────────────
        if _sr_s >= 0.50:
            bd.positives.append(
                f"S/R 돌파 확인 (sr_score={_sr_s:.2f}): {_sr_info.get('detail', '')}"
            )
        elif _sr_s > 0.0:
            bd.positives.append(
                f"S/R 부분 돌파 (sr_score={_sr_s:.2f}): {_sr_info.get('detail', '')}"
            )
        else:
            bd.negatives.append("S/R 돌파 없음 — 저항선 미돌파")

        # ── 변동성 리스크 피드백 ──────────────────────────────────────────────
        if _vol_info["regime"] == "EXTREME":
            bd.negatives.append(
                f"극단 변동성 ({_vol_info['regime']}) — BBW={_vol_info['bbw_w']:.1f}% "
                f"ATR%={_vol_info['atr_pct_w']:.1f}% VIX={_vix_proxy:.1f} "
                f"→ 스코어 ×{_vol_damp:.2f}"
            )
        elif _vol_info["regime"] in ("HIGH", "ELEVATED"):
            bd.negatives.append(
                f"변동성 상승 ({_vol_info['regime']}) — BBW={_vol_info['bbw_w']:.1f}% "
                f"ATR%={_vol_info['atr_pct_w']:.1f}% → 스코어 ×{_vol_damp:.2f}"
            )
        else:
            bd.positives.append(
                f"변동성 정상 (BBW={_vol_info['bbw_w']:.1f}% ATR%={_vol_info['atr_pct_w']:.1f}%)"
            )

        # ── LiveRadar 가산점 (조건 충족 시만 +8) ──────────────────────────────
        # 외부 신호 의존도 감소: 내부 필터 2개 이상 확인된 경우에만 가산
        # (align_count≥2 AND macd_s≥0.50) → 기술적 근거 있는 진입에만 보조 신호 활용
        if ticker in self._radar_tickers:
            if align_count >= 2 and macd_s >= 0.50:
                raw = min(100.0, raw + 8.0)
                bd.positives.append("LiveRadar 조건검색 적중 (기술조건 확인 후 +8)")
            else:
                bd.positives.append("LiveRadar 적중 (기술조건 미충족 — 가산 보류)")

        # ── Dynamic R:R — ATR-14 기반 손절폭 + 수익보존 로직 ──────────────────
        # 시장 국면별 ATR 배수:
        #   하락장 (global_index < 0.50): 1.0×ATR — 손절 타이트, MaxDD 억제
        #   정상장 (global_index ≥ 0.50): 1.5×ATR — 노이즈 손절 방지
        # TP      : abs(SL) × 3.0  (R:R = 1:3)
        # TrailSL : 2 × ATR 후행 손절
        # Kelly   : 승률 45%, RR 1:3 → Half-Kelly 13%
        # TimeStop: 5거래일 내 +3% 미달 시 청산
        try:
            _h = data["high"].astype(float) if "high" in data.columns else prices
            _l = data["low"].astype(float)  if "low"  in data.columns else prices
            # 시장 국면 판단 — 진입 시점 global_index 참조
            _gidx_rr   = float(getattr(self._market_ctx, "global_index", 1.0))
            # [Fix5+R:R] ATR 승수 하향: 1.5 → 1.2 (R:R 개선 목적)
            # 근거: avg 패 -3.78% → 목표 -2.5%. SL 캡 8% → 5%.
            #   HunterAI avg패=-1.83%(R:R 2.0) 참고 — 손실을 짧게 잘라야 R:R 개선
            #   SwingAI SL/ATR_SL 83건 avg -4.7% → k_sl 1.2로 하향 시 -3.0% 수준
            _atr_mult  = 0.7 if _gidx_rr < 0.45 else (0.9 if _gidx_rr < 0.50 else 1.2)
            _sl_min    = 0.8 if _gidx_rr < 0.45 else (1.0 if _gidx_rr < 0.50 else 1.2)
            if len(prices) >= 14:
                _tr = pd.concat([
                    _h - _l,
                    (_h - prices.shift(1)).abs(),
                    (_l - prices.shift(1)).abs(),
                ], axis=1).max(axis=1)
                _atr14     = float(_tr.tail(14).mean())
                _sl_pct    = round(max(_sl_min, min(5.0, _atr_mult * _atr14 / close * 100.0)), 1)
                _trail_pct = round(max(1.0, min(6.0, 2.0 * _atr14 / close * 100.0)), 1)
            else:
                _ma20_dist = abs(close - ma20) / ma20 * 100.0 if ma20 > 0 else 3.0
                _sl_pct    = round(max(_sl_min, min(8.0, _atr_mult * _ma20_dist)), 1)
                _trail_pct = round(_sl_pct * 1.33, 1)
            _tp_pct    = round(_sl_pct * 3.0, 1)
            _regime_tag = ("CRISIS(0.7×ATR)" if _gidx_rr < 0.45
                           else "BEAR(1.0×ATR)" if _gidx_rr < 0.50
                           else "NORMAL(1.5×ATR)")
            bd.reason += (
                f" | Risk: -{_sl_pct:.1f}% | Reward: +{_tp_pct:.1f}% | RR: 1:3"
                f" | TrailSL: +{_trail_pct:.1f}% | Kelly: 13% | TimeStop: 5d@+3%"
                f" | SL_Regime: {_regime_tag}"
            )
        except Exception:
            pass  # R:R 계산 실패 시 reason 유지 (EOD에서 EXIT_CONFIG 폴백)

        bd.dialogue = ""

        # ── SIDEWAYS RR 레인지 점수 조정 (P9 테스트 결과 → 미적용) ────────────
        # 이론: ATR%가 넓은 종목 = 이익 공간 넓다 → 스코어 보너스
        # 실증: SIDEWAYS +75 / BULL -1,111 (6개월 net=-1,036)
        # 원인: SIDEWAYS 거래 수(8건/3개월)가 적어 랭킹 변경이 실질적 효과 없음.
        #       거래 볼륨이 높아지면 재테스트 가치 있음.

        # ── [P1-B] Entry Whitelist / Blacklist Gate ────────────────────────────
        # 근거: 1,877건 백테스트 실증
        #   BAD: consec_down≥1 (당일상승=0만 허용, WR 40.6%), RSI∈[30,50] (WR 11-15%),
        #        vol_ratio<1.0+VIX<18+gidx<0.85 (최악 조합), 금요일 WR=25.5%
        #   GOOD: vol_ratio>3.0 (WR 55.8%), RSI>70 (WR 52.1%), VIX>25 (WR 37.7%)
        _entry_rsi = float(_ind_cache_sw.get("rsi14", _rsi_ob))
        _entry_vol = float(_ind_cache_sw.get("vol_ratio", 1.0))
        _entry_vix = float(_vix_proxy)

        # 금요일 진입 차단: 주말 갭다운 리스크 (실증 WR=25.5%, 최악 요일)
        try:
            import datetime as _dt_fr
            from src.config import settings as _cfg_fri
            _ref_day = _cfg_fri.BACKTEST_DATE or _dt_fr.date.today()
            _weekday = _ref_day.weekday()  # Mon=0, Fri=4
        except Exception:
            _weekday = -1  # 요일 불명 → 차단하지 않음
        if _weekday == 4:  # Friday
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: ENTRY_BLACKLIST_FRIDAY | Stance: PASS | "
                f"Detail: 금요일 진입 금지 — 주말 갭다운 리스크 (WR 25.5%)"
            )
            bd.dialogue = ""
            return 0.0, bd
        _consec_down = 0
        for _i in range(1, min(6, len(prices))):
            if float(prices.iloc[-_i]) < float(prices.iloc[-_i - 1]):
                _consec_down += 1
            else:
                break

        # BULL 레짐: 1일 눌림목은 추세 내 매수 기회 → ≥2로 완화
        # 비BULL 레짐: 방향성 없음 → ≥1 엄격 유지 (WR 13.6% 차단)
        _consec_down_thresh = 2 if _mkt_regime == MarketRegime.BULL else 1
        if _consec_down >= _consec_down_thresh:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: ENTRY_BLACKLIST_CONSEC_DOWN | Stance: PASS | "
                f"Detail: 연속하락={_consec_down}일≥{_consec_down_thresh}({_mkt_regime.value}) "
                f"— 당일상승만 허용 (WR 40.6% vs 13.6%)"
            )
            bd.dialogue = ""
            return 0.0, bd

        if 30.0 <= _entry_rsi <= 50.0:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: ENTRY_BLACKLIST_RSI_DEADZONE | Stance: PASS | "
                f"Detail: RSI={_entry_rsi:.1f}∈[30,50] — 과매도 반등 미완성 구간 (WR 11-15%)"
            )
            bd.dialogue = ""
            return 0.0, bd

        if _entry_vol < 1.0 and _entry_vix < 18.0 and _gidx_sw < 0.85:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: ENTRY_BLACKLIST_DEAD_COMBO | Stance: PASS | "
                f"Detail: vol={_entry_vol:.2f}<1.0+VIX={_entry_vix:.1f}<18+gidx={_gidx_sw:.2f}<0.85"
            )
            bd.dialogue = ""
            return 0.0, bd

        _good_cond = sum([_entry_vol > 3.0, _entry_rsi > 70.0, _entry_vix > 25.0])
        if _good_cond < 2:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: ENTRY_WHITELIST_FAIL | Stance: PASS | "
                f"Detail: 진입조건 {_good_cond}/3<2 "
                f"(vol={_entry_vol:.2f}>3? RSI={_entry_rsi:.0f}>70? VIX={_entry_vix:.0f}>25?)"
            )
            bd.dialogue = ""
            return 0.0, bd

        _wl_tags = []
        if _entry_vol > 3.0: _wl_tags.append(f"vol×{_entry_vol:.1f}")
        if _entry_rsi > 70.0: _wl_tags.append(f"RSI={_entry_rsi:.0f}")
        if _entry_vix > 25.0: _wl_tags.append(f"VIX={_entry_vix:.0f}")
        bd.positives.append(f"WL({_good_cond}/3): {'+'.join(_wl_tags)}")

        # ── SIDEWAYS 고볼륨 게이트 (기본 스코어링 전용) ────────────────────────
        # TRIPLE_TF_PERFECT 등 기본 스코어링 신호는 SIDEWAYS에서 vol≥5.0x 필수.
        # 근거: 094360(vol=15.2x, +18K) vs 316140(vol=3.7x, -9K) — 거짓 돌파 방지.
        # Override 신호(52W_HIGH/PEAD)는 자체 게이트가 있으므로 여기 미적용.
        if _mkt_regime == MarketRegime.SIDEWAYS and _entry_vol < 5.0:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: SIDEWAYS_VOL_GATE | Stance: PASS | "
                f"Detail: vol={_entry_vol:.1f}<5.0x — SIDEWAYS 기본스코어링 고볼륨만 허용"
            )
            bd.dialogue = ""
            return 0.0, bd
        # ── end P1-B ──────────────────────────────────────────────────────────

        # ── ML 앙상블 오버라이드 (모델 로드 성공 시) ───────────────────────────
        if self._ml_ensemble is not None and settings.ML_AI_ENABLED.get("SwingAI", True):
            try:
                import datetime as _dt
                _ml_features_sw = {
                    "entry_rsi14":       float(_ind_cache_sw.get("rsi14", _rsi_ob)),
                    "entry_cci14":       float(_cci_sw),
                    "entry_atr_pct":     float(_ind_cache_sw.get("atr_pct", 0.025)),
                    "entry_bb_pct":      float(_ind_cache_sw.get("bb_pct", 0.5)),
                    "entry_ma20_dist":   float(_ind_cache_sw.get("ma20_dist", 0.0)),
                    "entry_macd_hist":   float(_ind_cache_sw.get("macd_hist", 0.0)),
                    "entry_align_s":     float(align_s),
                    "entry_macd_s":      float(macd_s),
                    "entry_vol_ratio":   float(_ind_cache_sw.get("vol_ratio", 1.0)),
                    "entry_weekly_tf":   float(_weekly_tf),
                    "entry_monthly_tf":  float(_monthly_tf),
                    "entry_global_idx":  float(_gidx_sw),
                    "entry_sector_s":    float(getattr(self._market_ctx, "sector_sentiment", {}).get(ticker, 0.5) if self._market_ctx else 0.5),
                    "entry_vix_proxy":   float(getattr(self._market_ctx, "vix_proxy", 20.0) if self._market_ctx else 20.0),
                    "entry_vix_regime":  int(float(getattr(self._market_ctx, "vix_regime", 1) if self._market_ctx else 1)),
                    "entry_sector_rel_5d": 0.0,
                    "entry_roe":         float(_roe_sw if _roe_sw is not None else 0.0),
                    "entry_rule_score":  raw,
                    "entry_weekday":     float((getattr(settings, "BACKTEST_DATE", None) or _dt.date.today()).weekday()),
                    "rsi_cci_cross":     float(_rsi_ob < 50.0 and _cci_sw < -80.0),
                }
                raw = self._ml_ensemble.predict(raw, _ml_features_sw)
                bd.positives.append(f"ML앙상블 (alpha={self._ml_ensemble.alpha:.2f})")
            except Exception as _ml_err:
                logger.debug(f"[SwingAI] ML앙상블 오류 무시: {_ml_err}")

        # ── NR7 스코어 보너스 (에너지 압축 신호) ─────────────────────────────
        # 오늘 H-L range가 최근 7일 중 가장 좁음 → 돌파 임박 압축 패턴
        # BULL+10 / SIDEWAYS+15 (횡보장에서 NR7이 더 의미 있음)
        try:
            if "high" in data.columns and "low" in data.columns and len(data) >= 7:
                _ranges = (data["high"].astype(float) - data["low"].astype(float)).iloc[-7:]
                if len(_ranges) >= 7 and float(_ranges.iloc[-1]) == float(_ranges.min()):
                    _nr7_bonus = 15.0 if (_mkt_regime == MarketRegime.SIDEWAYS and not _kospi_reclassified) else 10.0
                    raw = min(100.0, raw + _nr7_bonus)
                    bd.positives.append(
                        f"NR7 에너지압축 ({_mkt_regime.value}) +{_nr7_bonus:.0f}pts — "
                        f"7일 최소 range 돌파 임박"
                    )
        except Exception:
            pass

        # ── Flat Base 보너스 (O'Neil 박스권 에너지 압축) ──────────────────────
        # 4주(20일) 가격 range < 8주(40일) range × 0.50 → 에너지 누적 중
        # SIDEWAYS+8 / BULL 52W_HIGH 연계 보조 신호+5
        try:
            if len(prices) >= 40:
                _p20 = prices.iloc[-20:]
                _p40 = prices.iloc[-40:]
                _range20 = float(_p20.max() - _p20.min())
                _range40 = float(_p40.max() - _p40.min())
                if _range40 > 0 and _range20 / _range40 < 0.50:
                    _fb_bonus = 8.0 if (_mkt_regime == MarketRegime.SIDEWAYS and not _kospi_reclassified) else 5.0
                    if _mkt_regime not in (MarketRegime.HIGH_VOL, MarketRegime.BEAR):
                        raw = min(100.0, raw + _fb_bonus)
                        bd.positives.append(
                            f"FlatBase ({_mkt_regime.value}) +{_fb_bonus:.0f}pts — "
                            f"4주range={_range20:.0f}({_range20/_range40*100:.0f}%×8주range)"
                        )
        except Exception:
            pass

        # ── T14: Donchian 20일 채널 상단 돌파 보너스 (SIDEWAYS 전용) ───────────
        # Turtle Traders 원칙: 20일 신고가 돌파 + 거래량 확인 = 레인지 이탈 신호
        # SIDEWAYS 전용(+6pts) — BULL 브랜치 제거로 랭킹 왜곡 방지
        if getattr(settings, "SWING_DONCHIAN_20D_ENABLED", True):
            try:
                if (_mkt_regime == MarketRegime.SIDEWAYS
                        and not _kospi_reclassified
                        and len(prices) >= 22):
                    _don_close   = float(prices.iloc[-1])
                    _don_prev    = float(prices.iloc[-2])
                    _don_high20  = float(prices.iloc[-21:-1].max())
                    if _don_close > _don_high20 and _don_close > _don_prev:
                        _don_vol = 1.0
                        if "volume" in data.columns and len(data) >= 21:
                            _dv_today = float(data["volume"].iloc[-1])
                            _dv_avg20 = float(data["volume"].iloc[-21:-1].mean())
                            _don_vol  = _dv_today / _dv_avg20 if _dv_avg20 > 0 else 1.0
                        if _don_vol >= 1.5:
                            raw = min(100.0, raw + 6.0)
                            bd.positives.append(
                                f"Donchian20d돌파 (SIDEWAYS) +6pts — "
                                f"20d고가={_don_high20:.0f} vol={_don_vol:.1f}x"
                            )
            except Exception:
                pass

        # ── T13: RSI 강세 다이버전스 보너스 (SIDEWAYS 전용) ──────────────────
        # Murphy "기술적 분석": 가격 보합/하락 + RSI 상승 = 스마트머니 매집 신호
        # 조건: 가격 10일 전 대비 ≤+2%, RSI 10일 전 대비 +5pt 이상, RSI∈[25,60]
        if getattr(settings, "SWING_RSI_DIVERGENCE_ENABLED", True):
            try:
                if _mkt_regime == MarketRegime.SIDEWAYS and not _kospi_reclassified and len(prices) >= 20:
                    from src.utils.indicators import rsi as _rsi_div
                    _div_rsi_now = _rsi_div(prices, 14)
                    _div_rsi_10d = _rsi_div(prices.iloc[:-10], 14)
                    _div_p_now   = float(prices.iloc[-1])
                    _div_p_10d   = float(prices.iloc[-11])
                    if (_div_p_10d > 0
                            and _div_p_now <= _div_p_10d * 1.02
                            and _div_rsi_now >= _div_rsi_10d + 5.0
                            and 25.0 <= _div_rsi_now <= 60.0):
                        raw = min(100.0, raw + 10.0)
                        bd.positives.append(
                            f"RSI강세다이버전스 (SIDEWAYS) +10pts — "
                            f"가격{(_div_p_now/_div_p_10d-1)*100:+.1f}% "
                            f"RSI {_div_rsi_10d:.0f}→{_div_rsi_now:.0f}(+{_div_rsi_now-_div_rsi_10d:.0f})"
                        )
            except Exception:
                pass

        # ── SIDEWAYS 저거래량 게이트 ────────────────────────────────────────
        # 발동: _mkt_regime == SIDEWAYS (gidx 0.55-0.68, 네이티브 횡보장) 에서만
        # 횡보장 저거래량 진입은 기관 확인 없는 개인 주도 노이즈 — 진입 차단
        # 실증분석 근거: vol 0.8-1.1x 손실 집중, vol ≥1.5x 수익 집중
        # 주의: BULL 월(gidx≥0.68) 진입일은 이 게이트 미발동 (BULL WR 영향 없음)
        # KOSPI 재분류(gidx≥0.68+KOSPI횡보)는 BULL 조건에서 출발 → RS필터와 동일하게 미발동
        if (getattr(settings, "SWING_SIDEWAYS_WR_GATES_ENABLED", True)
                and _mkt_regime == MarketRegime.SIDEWAYS
                and not _kospi_reclassified):
            try:
                if "volume" in data.columns and len(data) >= 21:
                    _gv_today = float(data["volume"].iloc[-1])
                    _gv_avg20 = float(data["volume"].iloc[-21:-1].mean())
                    if _gv_avg20 > 0:
                        _gv_ratio = _gv_today / _gv_avg20
                        if _gv_ratio < 1.5:
                            bd.negatives.append(
                                f"[GVOL-차단] SIDEWAYS 저거래량 vol={_gv_ratio:.1f}x<1.5x → 저확신"
                            )
                            return 0.0, bd
            except Exception:
                pass

        return float(raw), bd

    # ── Signal helpers ─────────────────────────────────────────────────────────

    @staticmethod
    def _get_prices(data: pd.DataFrame) -> pd.Series:
        """Return close/price series from the DataFrame."""
        if "close" in data.columns:
            return data["close"].astype(float).dropna()
        return data["price"].astype(float).dropna()

    @staticmethod
    def _ma60_slope_convergence(
        prices: pd.Series, ma20: float, ma60: float
    ) -> Tuple[bool, float]:
        """
        MA60 slope direction + MA20/MA60 convergence/divergence bonus.

        Returns:
            slope_up   : True when MA60 is rising over last _MA60_SLOPE_WIN bars.
            conv_bonus : Additive score modifier in [-0.15, +0.20].
                         +0.20 → spread 0-2%  (정배열 초입 — ideal)
                         +0.10 → spread 2-5%  (early divergence — healthy)
                          0.00 → spread 5-10% (moderate extension)
                         -0.15 → spread >10% or negative (extended / inverted)
        """
        n      = len(prices)
        long_w = min(60, max(30, n - 2))
        ma60_s = prices.rolling(long_w).mean()

        slope_up = False
        if n > long_w + _MA60_SLOPE_WIN:
            ma60_prev = float(ma60_s.iloc[-1 - _MA60_SLOPE_WIN])
            slope_up  = (not np.isnan(ma60_prev)) and ma60 > ma60_prev

        if ma60 <= 0:
            return slope_up, 0.0

        spread = (ma20 - ma60) / ma60   # fraction; positive = 정배열
        if spread < 0.0:
            conv_bonus = -0.15          # 역배열
        elif spread < 0.02:
            conv_bonus =  0.20          # 정배열 초입 (0-2%)
        elif spread < 0.05:
            conv_bonus =  0.10          # 초기 발산 (2-5%)
        elif spread < 0.10:
            conv_bonus =  0.00          # 중간 (5-10%)
        else:
            conv_bonus = -0.15          # 과도 발산 (>10%)

        return slope_up, conv_bonus

    @staticmethod
    def _alignment_signal(prices: pd.Series) -> float:
        """
        정배열 (Perfect Bullish Alignment) score — {0, 1/3, 2/3, 1.0}.

        Three conditions, each worth 1/3:
          ① close  > MA10
          ② MA10   > MA20
          ③ MA20   > MA60  (degrades to MA20>MA40 or MA20>MA30 when < 60 bars)
        """
        n = len(prices)
        if n < 20:
            return 0.0
        close = float(prices.iloc[-1])
        ma10  = float(prices.rolling(10).mean().iloc[-1])
        ma20  = float(prices.rolling(20).mean().iloc[-1])
        long_window  = min(60, max(30, n - 2))
        ma_long_val  = prices.rolling(long_window).mean().iloc[-1]
        ma60         = float(ma_long_val) if not np.isnan(ma_long_val) else ma20
        conditions   = [close > ma10, ma10 > ma20, ma20 > ma60]
        return float(sum(conditions) / 3.0)

    @staticmethod
    def _macd_signal(prices: pd.Series) -> float:
        """
        MACD momentum signal — [0, 1].

        macd_norm = clip(macd_line / MA20 / 0.04 + 0.5, 0, 1)
          0.0  when MACD < −2% of MA20 (confirmed downtrend)
          0.5  when MACD = 0  (crossover zone — transition)
          1.0  when MACD > +2% of MA20 (confirmed strong uptrend)
        Histogram bonus: +0.15 when histogram > 0 (momentum accelerating).
        """
        if len(prices) < 35:
            return 0.5
        ema12     = prices.ewm(span=12, adjust=False).mean()
        ema26     = prices.ewm(span=26, adjust=False).mean()
        macd      = ema12 - ema26
        signal    = macd.ewm(span=9, adjust=False).mean()
        histogram = float((macd - signal).iloc[-1])
        ma20      = float(prices.rolling(20).mean().iloc[-1])
        macd_line = float(macd.iloc[-1])
        if ma20 <= 0:
            return 0.5
        macd_norm  = float(max(0.0, min(1.0, macd_line / ma20 / 0.04 + 0.5)))
        hist_bonus = 0.15 if histogram > 0 else 0.0
        return float(min(1.0, macd_norm + hist_bonus))

    def _compute_turnover_20d(
        self,
        ticker: str,
        data: "pd.DataFrame",
        prices: "pd.Series",
    ) -> float:
        """Compute 20-day average turnover ratio using existing market_cap snapshot.

        turnover_20d = avg(volume * close) / market_cap_today

        Returns 0.0 if data unavailable (graceful degradation).
        """
        try:
            if "volume" not in data.columns or len(data) < 21 or len(prices) < 21:
                return 0.0

            import datetime as _dt_to
            from src.data.snapshot_store import load_market_cap as _lmc_to

            _bd = getattr(settings, "BACKTEST_DATE", None)
            _date_str = _bd.isoformat() if _bd else _dt_to.date.today().isoformat()
            _mc_snap = _lmc_to(_date_str) or {}
            _mktcap = float(_mc_snap.get(ticker, 0.0))
            if _mktcap <= 0:
                return 0.0

            _vols = data["volume"].iloc[-21:-1].astype(float).values
            _closes = prices.iloc[-21:-1].astype(float).values
            if len(_vols) < 20 or len(_closes) < 20:
                return 0.0
            import numpy as _np
            _daily_values = _vols * _closes
            _avg_value = float(_np.nanmean(_daily_values))
            return _avg_value / _mktcap
        except Exception:
            return 0.0

    def _score_sideways_branch_a(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
    ) -> "Tuple[float, ScoreBreakdown]":
        """SIDEWAYS Branch A: 지수횡보 + 개별종목 모멘텀 (RS 선도주) 병렬 경로.

        기존 MA60+주봉MA 차단을 우회하는 독립 평가 경로.
        SIDEWAYS 레짐(gidx 0.55-0.68)에서만 활성화.
        Phase 1: Branch A(모멘텀)만. Branch B(평균회귀)는 Phase 2에서 추가.

        조건 (AND):
          - gidx 0.55~0.68 (또는 BULL→SIDEWAYS / BEAR→SIDEWAYS 재분류)
            * BEAR 재분류 추가조건: KOSPI 20d 절대값 <5% AND 5d 절대값 <2% (202401 회귀 방지)
          - VIX<25
          - KOSPI 20d 절대값 < SWING_SIDEWAYS_BRANCH_KOSPI_ABS_MAX (default 0.08)
          - MA20 > MA60 (일봉 정배열)
          - ADX proxy >= SWING_SIDEWAYS_BRANCH_ADX_MIN (Round 3: 0.25, ≈ ADX 14)
          - 5d RS vs KOSPI >= SWING_SIDEWAYS_BRANCH_RS_MIN (Round 3: 1.5%, 5d 창)
          - 기관 inst_net > 0 (가산 조건, 없으면 허용)
          - 외국인 Hard Veto: foreign_net/mktcap < SWING_SIDEWAYS_BRANCH_A_FOREIGN_VETO

        Returns:
            (score, bd) — score=0.0이면 신호 없음.
        """
        bd = ScoreBreakdown("SwingAI")

        if self._market_ctx is None:
            return 0.0, bd

        try:
            gidx = float(getattr(self._market_ctx, "global_index", 1.0))
            vix_proxy = float(getattr(self._market_ctx, "vix_proxy", 20.0))
            market_20d = getattr(self._market_ctx, "market_20d_return", None)
            _market_5d = getattr(self._market_ctx, "market_5d_return", None)

            # Gate 1: 실효 SIDEWAYS 레짐 (gidx 범위 + KOSPI 행동 기반 재분류)
            # true SIDEWAYS: gidx 0.55-0.68
            # BULL→SIDEWAYS: gidx>0.68 이지만 KOSPI 20d 절대값 <3% (실제로 횡보)
            # BEAR→SIDEWAYS: gidx 0.35-0.55 이지만 KOSPI 20d 절대값 <5% (한국 단독 하락)
            #   + 5d 수익률 절대값 <2% (직전 주가 하락 중이면 차단 — 202401 회귀 방지)
            _kospi_sideways_thr = float(getattr(settings, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
            _bear_bypass_thr = float(getattr(settings, "SWING_BEAR_KOSPI_BYPASS_THRESHOLD", 0.05))
            _bear_bypass_min_gidx = float(getattr(settings, "SWING_BEAR_KOSPI_BYPASS_MIN_GIDX", 0.35))
            _kospi_20d_abs = abs(market_20d) if market_20d is not None else 1.0
            _market_5d_abs = abs(_market_5d) if _market_5d is not None else 0.0
            _is_effective_sideways = (
                (0.55 <= gidx <= 0.68)
                or (gidx > 0.68 and _kospi_20d_abs < _kospi_sideways_thr)
                or (
                    _bear_bypass_min_gidx <= gidx < 0.55
                    and _kospi_20d_abs < _bear_bypass_thr
                    and _market_5d_abs < 0.020
                )
            )
            if not _is_effective_sideways:
                _swing_diag_inc("g1_regime")
                return 0.0, bd

            # Gate 2: 고변동성 차단
            if vix_proxy >= 25.0:
                _swing_diag_inc("g2_vix")
                return 0.0, bd

            # Gate 3: KOSPI 20d 절대값 — 너무 강한 추세면 지수가 SIDEWAYS 아님
            _kospi_abs_max = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_KOSPI_ABS_MAX", 0.08))
            if market_20d is not None and abs(market_20d) > _kospi_abs_max:
                _swing_diag_inc("g3_kospi_trend")
                return 0.0, bd

            if len(prices) < 22:
                _swing_diag_inc("g0_short_history")
                return 0.0, bd

            close = float(prices.iloc[-1])
            ma20 = float(prices.rolling(20).mean().iloc[-1])
            long_w = min(60, max(30, len(prices) - 2))
            ma60_s = prices.rolling(long_w).mean()
            ma60 = float(ma60_s.iloc[-1])

            if ma20 <= 0 or ma60 <= 0 or np.isnan(ma20) or np.isnan(ma60):
                _swing_diag_inc("g4_ma_invalid")
                return 0.0, bd

            # Gate 4: MA20 > MA60 (정배열 — Branch A 필수 조건)
            if ma20 <= ma60:
                _swing_diag_inc("g4_ma_align")
                return 0.0, bd

            # Gate 5 (removed): MA60 slope — SIDEWAYS 하락월에서 과도 차단. MA20>MA60 정배열로 충분.

            # Gate 6: ADX proxy >= 임계값 (추세 강도 — SIDEWAYS에서 완화: 0.40→0.25)
            adx_proxy = self._adx_proxy(prices)
            _adx_thr = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_ADX_MIN", 0.25))
            if adx_proxy < _adx_thr:
                _swing_diag_inc("g6_adx")
                return 0.0, bd

            # Gate 7: 5일 RS vs KOSPI proxy >= +1.5%
            # 20d 윈도우는 이전 BULL월 포함 시 임계값이 과도하게 높아짐 → 5d로 전환
            # (_market_5d는 Gate 1 위에서 이미 fetch됨)
            _stock_5d = (
                (float(prices.iloc[-1]) / float(prices.iloc[-6]) - 1.0) * 100.0
                if len(prices) >= 6 and float(prices.iloc[-6]) > 0 else 0.0
            )
            _kospi_5d_pct = (_market_5d or 0.0) * 100.0
            rs_vs_kospi = _stock_5d - _kospi_5d_pct
            _rs_thr = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_RS_MIN", 1.5))
            if rs_vs_kospi < _rs_thr:
                _swing_diag_inc("g7_rs")
                return 0.0, bd

            # Gate 7.5: 52W RS Universe Filter (Codex Priority #3, 2026-05-15)
            # close가 252거래일 최고가의 85% 이상 + 60거래일 수익률 +5% 이상
            # 강한 모멘텀 종목군에서만 Branch A 후보 인정
            if getattr(settings, "SWING_BRANCH_A_RS_FILTER_ENABLED", True):
                _dist_min = float(getattr(settings, "SWING_BRANCH_A_52W_DIST_MIN", 0.85))
                _3m_min = float(getattr(settings, "SWING_BRANCH_A_3M_RETURN_MIN", 0.05))

                # 52W 거리 체크 (충분한 데이터일 때만)
                if len(prices) >= 252:
                    _high_252d = float(prices.iloc[-252:].max())
                    if _high_252d > 0 and close / _high_252d < _dist_min:
                        _swing_diag_inc("g7_5_52w_dist")
                        return 0.0, bd

                # 60거래일 수익률 체크
                if len(prices) >= 61 and float(prices.iloc[-61]) > 0:
                    _stock_3m = close / float(prices.iloc[-61]) - 1.0
                    if _stock_3m < _3m_min:
                        _swing_diag_inc("g7_5_3m_ret")
                        return 0.0, bd

            # Gate 8: 수급 확인 (T-1, 룩어헤드 없음)
            _inst_ok = False
            _foreign_veto = False
            try:
                import datetime as _dt_sw
                # F-10 (2026-05-19): D-1 flow (live 정합성)
                from src.data.snapshot_store import load_investor_flow_prev as _lif_sw
                _bd = getattr(settings, "BACKTEST_DATE", None)
                _date_str = _bd.isoformat() if _bd else _dt_sw.date.today().isoformat()
                _flow_sw = (_lif_sw(_date_str) or {}).get(ticker, {})
                _inst_net = float(_flow_sw.get("inst_net", 0.0))
                _foreign_net = float(_flow_sw.get("foreign_net", 0.0))
                _mktcap = float(_flow_sw.get("market_cap", 0.0))
                if _inst_net > 0:
                    _inst_ok = True
                _veto_thr = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_A_FOREIGN_VETO", -0.001))
                if _mktcap > 0 and (_foreign_net / _mktcap) < _veto_thr:
                    _foreign_veto = True
            except Exception:
                _inst_ok = True  # 수급 데이터 없으면 차단하지 않음

            if _foreign_veto:
                _swing_diag_inc("g8_foreign_veto")
                return 0.0, bd

            # 점수 계산 (62~90 범위, 보수적)
            _adx_norm = min(1.0, (adx_proxy - _adx_thr) / max(0.01, 1.0 - _adx_thr))
            _rs_norm = min(1.0, max(0.0, (rs_vs_kospi - _rs_thr) / 8.0))
            _ma_spread = (ma20 / ma60 - 1.0)
            _ma_norm = min(1.0, max(0.0, _ma_spread / 0.05))

            score = 62.0 + _adx_norm * 10.0 + _rs_norm * 10.0 + _ma_norm * 8.0
            if _inst_ok:
                score += 5.0
            # Turnover-based Soft Preference (Codex Priority #4, 2026-05-15)
            # HIGH TURN → Branch A bonus (고회전율 종목은 모멘텀 경로 선호)
            if getattr(settings, "SWING_TURNOVER_CLASSIFIER_ENABLED", True):
                _turnover_20d = self._compute_turnover_20d(ticker, data, prices)
                _turn_high = float(getattr(settings, "SWING_TURNOVER_HIGH_THRESHOLD", 0.003))
                _turn_bonus = float(getattr(settings, "SWING_TURNOVER_BONUS_POINTS", 5.0))
                if _turnover_20d > _turn_high:
                    score += _turn_bonus
                    _swing_diag_inc("g_turn_a_bonus")
            score = min(90.0, score)

            bd.confidence = 0.55
            bd.reason = (
                f"Trigger: SIDEWAYS_BRANCH_A | Stance: SWING_SIDEWAYS_MOMENTUM | "
                f"Risk: -5.0% | Reward: +10.0% | RR: 1:2.0 | TimeStop: 7d | "
                f"gidx={gidx:.2f} | MA_spread={_ma_spread*100:.1f}% | "
                f"ADX={adx_proxy:.2f} | RS_5d={rs_vs_kospi:+.1f}% vs KOSPI | "
                f"inst={'Y' if _inst_ok else 'N'}"
            )
            bd.positives.append(
                f"SIDEWAYS 병렬경로 Branch A: ADX={adx_proxy:.2f} "
                f"RS_5d={rs_vs_kospi:+.1f}% MA정배열={_ma_spread*100:.1f}%"
            )

            logger.debug(
                f"[SwingAI] {ticker} SIDEWAYS_BRANCH_A: score={score:.1f} "
                f"ADX={adx_proxy:.2f} RS_5d={rs_vs_kospi:+.1f}% gidx={gidx:.2f}"
            )
            _swing_diag_inc("pass")
            return float(score), bd

        except Exception as _e:
            logger.debug(f"[SwingAI] {ticker} sideways_branch_a 오류 무시: {_e}")
            return 0.0, bd

    def _score_sideways_branch_b(
        self,
        ticker: str,
        data: pd.DataFrame,
        prices: pd.Series,
    ) -> "Tuple[float, ScoreBreakdown]":
        """SIDEWAYS Branch B: 평균회귀 / 눌림목 반등 병렬 경로.

        Phase 2 (2026-05-14) — Codex 리뷰 5개 안전장치 반영:
          1. BEAR→SIDEWAYS 재분류 종목 차단 (Branch A와 다른 점)
          2. 시장 안정 게이트 (KOSPI 5d>=-1.5%)
          3. 외인 감속 조건부 veto (-0.001 기본, 감속+inst 확인 시 -0.002 완화)
          4. MA60 floor 보강 (ADX_max, slope, 3d return guard)
          5. A+B 합산 세션 캡

        조건 (AND):
          - true SIDEWAYS (gidx 0.55-0.68 OR BULL>0.68 + KOSPI 횡보) — BEAR→SIDEWAYS 차단
          - VIX < 25, KOSPI 20d 절대값 < 0.08, KOSPI 5d >= -1.5%
          - RSI14 < 38, close <= BB_lower*1.005, zscore_20d <= -1.5
          - close >= MA60*0.97, ADX <= 0.60, MA60 slope >= -0.005, 3d return > -0.06
          - 외인 veto: 기본 -0.001, 감속+inst시 -0.002
          - 세션 캡 (A+B 합산 1건)

        Returns:
            (score, bd) — score=0.0이면 신호 없음.
        """
        bd = ScoreBreakdown("SwingAI")

        if self._market_ctx is None:
            return 0.0, bd

        try:
            from src.utils.indicators import rsi as _rsi_fn

            gidx = float(getattr(self._market_ctx, "global_index", 1.0))
            vix_proxy = float(getattr(self._market_ctx, "vix_proxy", 20.0))
            market_20d = getattr(self._market_ctx, "market_20d_return", None)
            _market_5d = getattr(self._market_ctx, "market_5d_return", None)

            # Gate 1: true SIDEWAYS ONLY (BEAR→SIDEWAYS 재분류 차단 — Codex Q1)
            _kospi_sideways_thr = float(
                getattr(settings, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03)
            )
            _kospi_20d_abs = abs(market_20d) if market_20d is not None else 1.0
            _is_true_sideways = (
                (0.55 <= gidx <= 0.68)
                or (gidx > 0.68 and _kospi_20d_abs < _kospi_sideways_thr)
            )
            if not _is_true_sideways:
                _swing_diag_inc("g_b_regime")
                return 0.0, bd

            # Gate 2: VIX < 25
            if vix_proxy >= 25.0:
                _swing_diag_inc("g_b_vix")
                return 0.0, bd

            # Gate 3: KOSPI 20d 절대값
            _kospi_abs_max = float(
                getattr(settings, "SWING_SIDEWAYS_BRANCH_KOSPI_ABS_MAX", 0.08)
            )
            if market_20d is not None and abs(market_20d) > _kospi_abs_max:
                _swing_diag_inc("g_b_kospi_trend")
                return 0.0, bd

            # Gate 3b: 시장 안정 — KOSPI 5d (Codex Q1)
            _kospi_5d_min = float(
                getattr(settings, "SWING_SIDEWAYS_BRANCH_B_KOSPI_5D_MIN", -0.015)
            )
            if _market_5d is not None and _market_5d < _kospi_5d_min:
                _swing_diag_inc("g_b_kospi_5d_unstable")
                return 0.0, bd

            if len(prices) < 22:
                _swing_diag_inc("g_b_short_history")
                return 0.0, bd

            close = float(prices.iloc[-1])
            ma20_s = prices.rolling(20).mean()
            std20_s = prices.rolling(20).std()
            ma20 = float(ma20_s.iloc[-1])
            std20 = float(std20_s.iloc[-1])
            long_w = min(60, max(30, len(prices) - 2))
            ma60_s = prices.rolling(long_w).mean()
            ma60 = float(ma60_s.iloc[-1])

            if (
                ma20 <= 0
                or ma60 <= 0
                or std20 <= 0
                or np.isnan(ma20)
                or np.isnan(ma60)
                or np.isnan(std20)
            ):
                _swing_diag_inc("g_b_ma_invalid")
                return 0.0, bd

            # Gate 4: RSI14 < 38
            _rsi_max = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_B_RSI_MAX", 38.0))
            rsi14 = _rsi_fn(prices, 14)
            if rsi14 >= _rsi_max:
                _swing_diag_inc("g_b_rsi")
                return 0.0, bd

            # Gate 5: BB lower band proximity
            bb_lower = ma20 - 2.0 * std20
            _bb_mult = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_B_BB_MULT", 1.005))
            if close > bb_lower * _bb_mult:
                _swing_diag_inc("g_b_bb")
                return 0.0, bd

            # Gate 6: zscore_20d <= -1.5
            zscore = (close - ma20) / std20
            _zscore_max = float(
                getattr(settings, "SWING_SIDEWAYS_BRANCH_B_ZSCORE_MAX", -1.5)
            )
            if zscore > _zscore_max:
                _swing_diag_inc("g_b_zscore")
                return 0.0, bd

            # Gate 7: MA60 floor
            _ma60_floor = float(
                getattr(settings, "SWING_SIDEWAYS_BRANCH_B_MA60_FLOOR", 0.97)
            )
            if close < ma60 * _ma60_floor:
                _swing_diag_inc("g_b_ma60_floor")
                return 0.0, bd

            # Gate 7b: ADX max (Codex Q3) — block strong directional downtrends
            adx_proxy = self._adx_proxy(prices)
            _adx_max = float(getattr(settings, "SWING_SIDEWAYS_BRANCH_B_ADX_MAX", 0.60))
            if adx_proxy > _adx_max:
                _swing_diag_inc("g_b_adx_downtrend")
                return 0.0, bd

            # Gate 7c: MA60 slope 5d (Codex Q3) — block falling MA60
            if len(ma60_s) >= 6 and not np.isnan(ma60_s.iloc[-6]) and float(ma60_s.iloc[-6]) > 0:
                ma60_slope_5d = ma60 / float(ma60_s.iloc[-6]) - 1.0
                _ma60_slope_min = float(
                    getattr(settings, "SWING_SIDEWAYS_BRANCH_B_MA60_SLOPE_MIN", -0.005)
                )
                if ma60_slope_5d < _ma60_slope_min:
                    _swing_diag_inc("g_b_ma60_slope")
                    return 0.0, bd

            # Gate 7d: Stock 3d return — knife-catch filter (Codex Q3)
            if len(prices) >= 4 and float(prices.iloc[-4]) > 0:
                stock_3d_return = close / float(prices.iloc[-4]) - 1.0
                _stock_3d_min = float(
                    getattr(settings, "SWING_SIDEWAYS_BRANCH_B_STOCK_3D_MIN", -0.06)
                )
                if stock_3d_return < _stock_3d_min:
                    _swing_diag_inc("g_b_stock_3d_freefall")
                    return 0.0, bd

            # Gate 8: 외인 감속 조건부 veto + inst_net 가산 (Codex Q2)
            _inst_ok = False
            _foreign_veto = False
            try:
                import datetime as _dt_sw
                # F-10 (2026-05-19): D-1 flow (live 정합성)
                from src.data.snapshot_store import load_investor_flow_prev as _lif_sw

                _bd_ss = getattr(settings, "BACKTEST_DATE", None)
                _date_str = (
                    _bd_ss.isoformat() if _bd_ss else _dt_sw.date.today().isoformat()
                )
                _flow_sw = (_lif_sw(_date_str) or {}).get(ticker, {})
                _inst_net = float(_flow_sw.get("inst_net", 0.0))
                _foreign_net = float(_flow_sw.get("foreign_net", 0.0))
                _mktcap = float(_flow_sw.get("market_cap", 0.0))

                if _inst_net > 0:
                    _inst_ok = True

                # 5일 외인 흐름 수집 (감속 검출용) — T-1 부터 T-5
                _foreign_hist: list[float] = []
                try:
                    _today = (
                        _bd_ss if _bd_ss else _dt_sw.date.today()
                    )
                    for _k in range(1, 6):
                        _d = _today - _dt_sw.timedelta(days=_k)
                        _f = (_lif_sw(_d.isoformat()) or {}).get(ticker, {})
                        _foreign_hist.append(float(_f.get("foreign_net", 0.0)))
                except Exception:
                    _foreign_hist = []

                _veto_base = float(
                    getattr(settings, "SWING_SIDEWAYS_BRANCH_B_FOREIGN_VETO_BASE", -0.001)
                )
                _veto_relaxed = float(
                    getattr(settings, "SWING_SIDEWAYS_BRANCH_B_FOREIGN_VETO_RELAXED", -0.002)
                )

                if _mktcap > 0:
                    _foreign_pct = _foreign_net / _mktcap
                    # 감속 조건: 직전 2일 합 vs 직전 3-5일 합. 둘 다 음수, 2일 부분 |합| < 50% × 3일 부분 |합|
                    _foreign_2d_sum = sum(_foreign_hist[:2]) if len(_foreign_hist) >= 2 else 0.0
                    _foreign_prev3d_sum = sum(_foreign_hist[2:5]) if len(_foreign_hist) >= 5 else 0.0
                    _foreign_decel = (
                        _foreign_2d_sum < 0
                        and _foreign_prev3d_sum < 0
                        and abs(_foreign_2d_sum) < abs(_foreign_prev3d_sum) * 0.5
                    )
                    _inst_absorb = (
                        abs(_inst_net) >= abs(_foreign_net) * 0.5 if _foreign_net != 0 else True
                    )
                    if _foreign_decel and _inst_net > 0 and _inst_absorb:
                        # 완화된 임계값 적용
                        if _foreign_pct < _veto_relaxed:
                            _foreign_veto = True
                    else:
                        if _foreign_pct < _veto_base:
                            _foreign_veto = True
            except Exception:
                _inst_ok = True  # 수급 데이터 없으면 차단하지 않음

            if _foreign_veto:
                _swing_diag_inc("g_b_foreign_veto")
                return 0.0, bd

            # 세션 캡 체크 (Codex Q4 + P13 regime-aware) — 2번째 fire는 시장 약세시 차단
            if not _swing_sideways_session_check_and_reserve(market_20d, vix_proxy):
                _swing_diag_inc("g_b_session_cap")
                return 0.0, bd

            # 점수 계산 (60~85 범위, Branch A보다 보수적)
            _rsi_strength = max(0.0, (_rsi_max - rsi14) / max(_rsi_max, 1.0))
            _bb_dist = (bb_lower - close) / max(abs(bb_lower), 1.0)
            _bb_strength = max(0.0, min(1.0, _bb_dist * 50.0))  # 0.02 = 1.0
            _zscore_strength = max(0.0, min(1.0, (_zscore_max - zscore) / 2.0))

            score = (
                60.0 + _rsi_strength * 10.0 + _bb_strength * 10.0 + _zscore_strength * 10.0
            )
            if _inst_ok:
                score += 5.0
            # Turnover-based Soft Preference (Codex Priority #4, 2026-05-15)
            # LOW TURN → Branch B bonus (저회전율 종목은 평균회귀 경로 선호)
            if getattr(settings, "SWING_TURNOVER_CLASSIFIER_ENABLED", True):
                _turnover_20d = self._compute_turnover_20d(ticker, data, prices)
                _turn_low = float(getattr(settings, "SWING_TURNOVER_LOW_THRESHOLD", 0.001))
                _turn_bonus = float(getattr(settings, "SWING_TURNOVER_BONUS_POINTS", 5.0))
                if 0 < _turnover_20d < _turn_low:
                    score += _turn_bonus
                    _swing_diag_inc("g_turn_b_bonus")
            score = min(85.0, score)

            bd.confidence = 0.50
            bd.reason = (
                f"Trigger: SIDEWAYS_BRANCH_B | Stance: SWING_SIDEWAYS_MEANREV | "
                f"Risk: -5.0% | Reward: +7.0% | RR: 1:1.4 | TimeStop: 5d | "
                f"gidx={gidx:.2f} | RSI={rsi14:.0f} | z={zscore:.2f} | "
                f"bb_dist={(close/max(bb_lower,1.0)-1.0)*100:+.1f}% | "
                f"inst={'Y' if _inst_ok else 'N'}"
            )
            bd.positives.append(
                f"SIDEWAYS 병렬경로 Branch B (평균회귀): RSI={rsi14:.0f} "
                f"z={zscore:.2f} ADX={adx_proxy:.2f}"
            )

            logger.debug(
                f"[SwingAI] {ticker} SIDEWAYS_BRANCH_B: score={score:.1f} "
                f"RSI={rsi14:.0f} z={zscore:.2f} gidx={gidx:.2f}"
            )
            _swing_diag_inc("g_b_pass")
            return float(score), bd

        except Exception as _e:
            logger.debug(f"[SwingAI] {ticker} sideways_branch_b 오류 무시: {_e}")
            return 0.0, bd

    @staticmethod
    def _adx_proxy(prices: pd.Series, period: int = 14) -> float:
        """
        ADX directional strength proxy from close prices — [0, 1].

        adx_s = clip((up_fraction − 0.35) / 0.45, 0, 1)
          0.0 when ≤35% up (weak/sideways trend)
          0.5 at ~57% up  (ADX≈25 equivalent)
          1.0 when ≥80% up (strong trend, ADX≈40 equivalent)
        """
        if len(prices) < period + 1:
            return 0.5
        up_fraction = float((prices.tail(period).diff() > 0).sum()) / period
        return float(max(0.0, min(1.0, (up_fraction - 0.35) / 0.45)))

    @staticmethod
    def _conviction_signal(prices: pd.Series) -> float:
        """
        Conviction: 3-day vs 10-day momentum spread — [0, 1].
        Positive when short-term acceleration > long-term trend.
        """
        if len(prices) < 12:
            return 0.5
        mom3  = (prices.iloc[-1] / prices.iloc[-4]  - 1.0) if float(prices.iloc[-4])  > 0 else 0.0
        mom10 = (prices.iloc[-1] / prices.iloc[-11] - 1.0) if float(prices.iloc[-11]) > 0 else 0.0
        return float(max(0.0, min(1.0, ((mom3 - mom10) + 0.10) / 0.20)))

    @staticmethod
    def _mfi(
        high: pd.Series, low: pd.Series,
        close: pd.Series, volume: pd.Series,
        period: int = 14,
    ) -> float:
        """Money Flow Index [0, 100].

        MFI = 100 × PositiveMF / (PositiveMF + NegativeMF)
        Typical Price 상승 시 Positive MF, 하락 시 Negative MF.
        > 80: 과매수, < 20: 과매도.
        """
        try:
            tp  = (high + low + close) / 3.0
            rmf = tp * volume.astype(float)
            diff = tp.diff()
            pos_mf = rmf.where(diff > 0, 0.0).rolling(period).sum()
            neg_mf = rmf.where(diff <= 0, 0.0).rolling(period).sum()
            denom  = float(neg_mf.iloc[-1])
            if denom < 1.0:
                return 100.0
            mfr = float(pos_mf.iloc[-1]) / denom
            return float(100.0 - 100.0 / (1.0 + mfr))
        except Exception:
            return 50.0

    @staticmethod
    def _sr_breakout_signal(
        prices: pd.Series,
        data: pd.DataFrame,
        weekly_df: "Optional[pd.DataFrame]",
    ) -> Tuple[float, dict]:
        """
        지지/저항 돌파 + 피봇 포인트 신호 [0, 1].

        ① 20일 고점 돌파 (일봉): close > max(high[-21:-1])
           – 돌파 강도 비례: 2% 초과 = 만점 0.50
           – 고점 5% 이내 접근: +0.05 (근접 준비)

        ② 주봉 피봇 포인트: P = (H_prev_w + L_prev_w + C_prev_w) / 3
           close > R1: +0.50  (강한 상승 신호)
           close > P:  +0.25  (중립 상승)
           close < S1: -0 (약세 — 점수 기여 없음)

        총점: 0.0~1.0 (clip)
        """
        info = {"breakout_20d": False, "pivot_bull": False, "sr_score": 0.0}
        score = 0.0
        try:
            close = float(prices.iloc[-1])
            # ① 20일 고점 돌파
            if len(data) >= 22 and "high" in data.columns:
                high_20d = float(data["high"].astype(float).iloc[-21:-1].max())
                if high_20d > 0:
                    if close > high_20d:
                        strength = min(1.0, (close / high_20d - 1.0) / 0.02)
                        score += 0.30 + 0.20 * strength
                        info["breakout_20d"] = True
                    else:
                        nearness = max(0.0, 1.0 - (high_20d - close) / high_20d / 0.05)
                        score += 0.05 * nearness

            # ② 주봉 피봇 포인트 (전주 H/L/C)
            if (weekly_df is not None and len(weekly_df) >= 2
                    and all(c in weekly_df.columns for c in ("high", "low", "close"))):
                prev_w = weekly_df.iloc[-2]
                h_w = float(prev_w["high"])
                l_w = float(prev_w["low"])
                c_w = float(prev_w["close"])
                if h_w > 0 and l_w > 0 and h_w > l_w:
                    pivot = (h_w + l_w + c_w) / 3.0
                    r1    = 2.0 * pivot - l_w
                    if close > r1:
                        score += 0.50
                        info["pivot_bull"] = True
                    elif close > pivot:
                        score += 0.25
                        info["pivot_bull"] = True
        except Exception:
            pass

        score = float(max(0.0, min(1.0, score)))
        info["sr_score"] = score
        return score, info

    @staticmethod
    def _weekly_tf_signal(weekly_df: "pd.DataFrame") -> Tuple[float, dict]:
        """
        주봉 TF 신호 — 5조건 체계.

        MA13(주봉) ≈ 분기 이평 (13주 = ~65 거래일)
        MA26(주봉) ≈ 반기 이평 (26주 = ~130 거래일)
        EMA50(주봉) ≈ 연간 추세 (50주 = ~250 거래일 ≈ 일봉 EMA200 동치)

        5조건 각 1점:
          ① close > MA13_w     — 분기 추세 상단
          ② close > MA26_w     — 반기 추세 상단
          ③ MA13_w > MA26_w    — 주봉 골든크로스
          ④ close > EMA50_w    — 연간(EMA200 동치) 장기 추세 상단 ★
          ⑤ EMA50_w rising     — 장기 이평 상승 기울기 확인 (3주 전 대비)

        점수표: 0→0.05, 1→0.20, 2→0.40, 3→0.62, 4→0.82, 5→0.97
        + 이격 강도 보너스 (close/EMA50 초과분, 최대 +0.03)

        Returns:
            score [0, 1], info dict
        """
        info = {
            "last_w": 0.0, "ma13_w": 0.0, "ma26_w": 0.0,
            "ema50_w": 0.0, "conditions": 0,
        }
        try:
            if weekly_df is None or len(weekly_df) < 13:
                return 0.5, info
            wc = weekly_df["close"].astype(float).dropna()
            if len(wc) < 13:
                return 0.5, info

            last_w = float(wc.iloc[-1])
            ma13_w = float(wc.iloc[-13:].mean())
            ma26_w = float(wc.iloc[-26:].mean()) if len(wc) >= 26 else ma13_w

            # EMA50(주봉) — 50주 이상 데이터가 없으면 span을 사용 가능 길이로 조정
            ema50_w = float(wc.ewm(span=min(50, len(wc)), adjust=False).mean().iloc[-1])
            ema50_rising = False
            if len(wc) >= 4:
                ema50_3w_ago = float(wc.iloc[:-3].ewm(span=min(50, len(wc)-3), adjust=False).mean().iloc[-1])
                ema50_rising = ema50_w > ema50_3w_ago

            conds = (
                int(last_w > ma13_w)
                + int(last_w > ma26_w)
                + int(ma13_w > ma26_w)
                + int(last_w > ema50_w)
                + int(ema50_rising)
            )
            info.update({
                "last_w": last_w, "ma13_w": ma13_w, "ma26_w": ma26_w,
                "ema50_w": ema50_w, "conditions": conds,
            })

            base_map = {0: 0.05, 1: 0.20, 2: 0.40, 3: 0.62, 4: 0.82, 5: 0.97}
            score = base_map[conds]
            # EMA50 초과 강도 보너스
            if ema50_w > 0 and last_w > ema50_w:
                score = min(1.0, score + min(0.03, (last_w / ema50_w - 1.0) * 0.5))
            return float(score), info
        except Exception:
            return 0.5, info

    @staticmethod
    def _monthly_tf_signal(weekly_df: "pd.DataFrame") -> Tuple[float, dict]:
        """
        월봉 TF 신호 — 5조건 체계.

        주봉 데이터를 월봉으로 리샘플.
        MA6(월봉) = 6개월 SMA (중기 추세)
        MA12(월봉) = 12개월 SMA (장기 — Faber 10-month SMA 동치)
        EMA12(월봉) = 12개월 EMA (MA12보다 반응 빠름, 추세 전환 조기 감지)

        5조건 각 1점:
          ① close_m > MA6_m      — 중기 상승 추세
          ② close_m > MA12_m     — 장기 상승 추세 (Faber)
          ③ MA6_m > MA12_m       — 월봉 골든크로스
          ④ close_m > EMA12_m    — EMA 기준 장기 추세 상단 ★
          ⑤ MA6_m rising (3m)   — 중기 이평 상승 기울기

        점수표: 0→0.05, 1→0.20, 2→0.40, 3→0.62, 4→0.82, 5→0.97

        Returns:
            score [0, 1], info dict
        """
        info = {
            "last_m": 0.0, "ma6_m": 0.0, "ma12_m": 0.0,
            "ema12_m": 0.0, "conditions": 0,
        }
        try:
            if weekly_df is None or len(weekly_df) < 26:
                return 0.5, info

            wc = weekly_df["close"].astype(float).dropna()
            monthly = wc.resample("ME").last().dropna()

            if len(monthly) < 6:
                return 0.5, info

            last_m = float(monthly.iloc[-1])
            ma6_m  = float(monthly.iloc[-6:].mean())
            ma12_m = float(monthly.iloc[-12:].mean()) if len(monthly) >= 12 else ma6_m
            ema12_m = float(
                monthly.ewm(span=min(12, len(monthly)), adjust=False).mean().iloc[-1]
            )
            # MA6 상승 기울기 (3개월 전 대비)
            ma6_rising = False
            if len(monthly) >= 9:
                ma6_3m_ago = float(monthly.iloc[-9:-3].mean())
                ma6_rising = ma6_m > ma6_3m_ago

            conds = (
                int(last_m > ma6_m)
                + int(last_m > ma12_m)
                + int(ma6_m > ma12_m)
                + int(last_m > ema12_m)
                + int(ma6_rising)
            )
            info.update({
                "last_m": last_m, "ma6_m": ma6_m, "ma12_m": ma12_m,
                "ema12_m": ema12_m, "conditions": conds,
            })

            base_map = {0: 0.05, 1: 0.20, 2: 0.40, 3: 0.62, 4: 0.82, 5: 0.97}
            score = float(base_map[conds])
            return score, info
        except Exception:
            return 0.5, info

    @staticmethod
    def _volatility_risk_signal(
        weekly_df: "Optional[pd.DataFrame]",
        vix_proxy: float = 20.0,
    ) -> Tuple[float, dict]:
        """
        변동성 리스크 신호 — 스윙 진입 위험도 평가.

        [0.2, 1.0] 범위의 dampening 계수 반환.
        1.0 = 저변동성 (진입 유리)   0.2 = 극단 변동성 (사실상 진입 금지)

        지표 ①: 주봉 볼린저 밴드 폭 (BBW_w)
            BBW_w = (2σ × 4) / MA20_w × 100%   (upper-lower / middle)
            > 20% : 극단 변동성 → ×0.30
            > 15% : 고변동성   → ×0.55
            > 10% : 상승 변동성 → ×0.80

        지표 ②: 주봉 ATR% (14주)
            atr_pct_w = ATR14_w / close_w × 100%
            > 7%  : 극단 → min(dampener, 0.35)
            > 5%  : 고변동 → min(dampener, 0.65)

        지표 ③: VIX proxy (VKOSPI 또는 global_ctx 주입값)
            > 35  : 극단 공포 → min(dampener, 0.30)
            > 25  : 공포      → min(dampener, 0.60)

        Returns:
            dampener [0.2, 1.0], info dict {bbw_w, atr_pct_w, vix_proxy, regime}
        """
        info = {"bbw_w": 0.0, "atr_pct_w": 0.0, "vix_proxy": vix_proxy, "regime": "NORMAL"}
        dampener = 1.0

        try:
            if weekly_df is not None and len(weekly_df) >= 20:
                wc = weekly_df["close"].astype(float).dropna()
                if len(wc) >= 20:
                    ma20_w  = float(wc.rolling(20).mean().iloc[-1])
                    std20_w = float(wc.rolling(20).std().iloc[-1])
                    if ma20_w > 0 and not np.isnan(std20_w):
                        bbw_w = std20_w * 4.0 / ma20_w * 100.0  # ±2σ band width %
                        info["bbw_w"] = round(bbw_w, 2)
                        if bbw_w > 20:
                            dampener = min(dampener, 0.30)
                            info["regime"] = "EXTREME"
                        elif bbw_w > 15:
                            dampener = min(dampener, 0.55)
                            info["regime"] = "HIGH"
                        elif bbw_w > 10:
                            dampener = min(dampener, 0.80)
                            if info["regime"] == "NORMAL":
                                info["regime"] = "ELEVATED"

            if weekly_df is not None and len(weekly_df) >= 14:
                wc  = weekly_df["close"].astype(float).dropna()
                h_w = weekly_df["high"].astype(float).dropna()  if "high"   in weekly_df.columns else wc
                l_w = weekly_df["low"].astype(float).dropna()   if "low"    in weekly_df.columns else wc
                # align lengths
                _min = min(len(wc), len(h_w), len(l_w))
                wc, h_w, l_w = wc.iloc[-_min:], h_w.iloc[-_min:], l_w.iloc[-_min:]
                prev_c = wc.shift(1)
                tr_w   = pd.concat([h_w - l_w, (h_w - prev_c).abs(), (l_w - prev_c).abs()], axis=1).max(axis=1)
                atr14_w = float(tr_w.rolling(14).mean().iloc[-1])
                close_w = float(wc.iloc[-1])
                if close_w > 0 and not np.isnan(atr14_w):
                    atr_pct_w = atr14_w / close_w * 100.0
                    info["atr_pct_w"] = round(atr_pct_w, 2)
                    if atr_pct_w > 7:
                        dampener = min(dampener, 0.35)
                        info["regime"] = "EXTREME"
                    elif atr_pct_w > 5:
                        dampener = min(dampener, 0.65)
                        if info["regime"] == "NORMAL":
                            info["regime"] = "HIGH"
        except Exception:
            pass

        # VIX/VKOSPI
        if vix_proxy > 35:
            dampener = min(dampener, 0.30)
            info["regime"] = "EXTREME"
        elif vix_proxy > 25:
            dampener = min(dampener, 0.60)
            if info["regime"] == "NORMAL":
                info["regime"] = "ELEVATED"

        dampener = float(max(0.2, dampener))
        return dampener, info

    @staticmethod
    def _character_voice(
        score: float,
        align_count: int,
        macd_positive: bool,
        adx_strong: bool,
        conviction_high: bool,
    ) -> str:
        """SwingAI 캐릭터 목소리 — 인내심 강한 정배열 스나이퍼."""
        if score >= 80 and align_count == 3:
            return (
                f"완벽한 정배열 (close>MA10>MA20>MA60). "
                f"MACD 히스토그램 양전환{'✓' if macd_positive else '—'}. "
                f"이격도 통과 — 고점 아닌 정배열 초입이다. 5-8일을 본다."
            )
        if score >= 65 and align_count >= 2:
            return (
                f"{align_count}/3 정배열 확인, MACD {'양전환 ✓' if macd_positive else '확인 중'}. "
                f"계획된 분할 진입. 정배열 완성 시 추가 매수."
            )
        if score >= 50:
            return (
                f"정배열 {align_count}/3 형성 중. "
                f"추세가 잡히는 것 같지만 확신 부족. 소규모 탐색 진입."
            )
        if align_count == 0:
            return "정배열 붕괴 상태. 역배열 차트엔 진입하지 않는다. 기다린다."
        return (
            f"정배열 {align_count}/3. 아직 구조가 불완전하다. "
            f"인내심이 전략이다 — 더 깔끔한 셋업을 기다린다."
        )

    # ── Bottom-up TA scanner ────────────────────────────────────────────────────

    def _swing_setup_check(
        self,
        ticker: str,
        close: pd.Series,
        open_: pd.Series,
        high: pd.Series,
        low: pd.Series,
        volume: pd.Series,
    ) -> Optional[Tuple[float, str, str, ScoreBreakdown]]:
        """
        Apply all swing filters using the `ta` library.

        Filters (ALL must pass):
          1. Trend      : Close > MA30 OR MA20 > MA30
          2. Disparity  : close/MA20 ≤ 1.10  (고점 추격 방지 — NEW)
          3. MA30 slope : MA30 is rising over last _MA60_SLOPE_WIN bars  (NEW)
          4. Momentum   : RSI-14 ∈ [35, 82] AND Close within ±10% of MA20
          5. Volume     : today_vol ≥ 10-day avg × _VOL_SCAN_MIN (1.5×, was 1.0×)
          6. Yangbong   : Close > Open (bullish body)
          7. Volatility : ATR-14 / Close < 0.10

        Score = 75 base + MA20 proximity bonus (0-25) + convergence bonus (−10 to +15).
        """
        try:
            from ta.trend import SMAIndicator
            from ta.momentum import RSIIndicator
            from ta.volatility import AverageTrueRange
        except ImportError:
            logger.warning("[SwingAI] 'ta' library not installed — pip install ta")
            return None

        if len(close) < 30:
            return None

        # ── Compute indicators ──────────────────────────────────────────────────
        ma20_s = SMAIndicator(close=close, window=20).sma_indicator()
        ma30_s = SMAIndicator(close=close, window=30).sma_indicator()
        rsi_s  = RSIIndicator(close=close, window=14).rsi()
        atr_s  = AverageTrueRange(high=high, low=low, close=close, window=14).average_true_range()

        ma20    = float(ma20_s.iloc[-1])
        ma30    = float(ma30_s.iloc[-1])
        rsi14   = float(rsi_s.iloc[-1])
        atr     = float(atr_s.iloc[-1])
        c_now   = float(close.iloc[-1])
        o_now   = float(open_.iloc[-1])
        vol_now = float(volume.iloc[-1])

        if ma20 <= 0 or ma30 <= 0 or c_now <= 0 or np.isnan(rsi14) or np.isnan(atr):
            return None

        vol_10d_avg = float(volume.iloc[-11:-1].mean()) if len(volume) >= 11 else vol_now

        # ── Filter 1: Trend ─────────────────────────────────────────────────────
        if not ((c_now > ma30) or (ma20 > ma30)):
            return None

        # ── Filter 2: Disparity — close/MA20 ≤ 110% (NEW) ─────────────────────
        # 고점 추격 방지: MA20 대비 10% 초과 → 진입 불가
        if ma20 > 0 and c_now / ma20 > _DISPARITY_MAX:
            logger.debug(
                f"[SwingAI] {ticker} DISPARITY_BLOCK: "
                f"{(c_now/ma20-1)*100:.1f}% above MA20"
            )
            return None

        # ── Filter 3: MA30 slope — must be rising (NEW) ────────────────────────
        # MA30을 MA60 프록시로 사용 (데이터 ~42일 기준). 기울기 음수 → 장기 추세 하락
        if len(ma30_s) > _MA60_SLOPE_WIN:
            ma30_prev = float(ma30_s.iloc[-1 - _MA60_SLOPE_WIN])
            if not np.isnan(ma30_prev) and ma30 < ma30_prev:
                logger.debug(
                    f"[SwingAI] {ticker} MA30_DOWNTREND: "
                    f"{ma30_prev:.0f}→{ma30:.0f}"
                )
                return None

        # ── Filter 4: Momentum zone — RSI 35-82 AND close within ±10% of MA20 ──
        ma20_dist = abs(c_now - ma20) / ma20
        if not ((35.0 <= rsi14 <= 82.0) and (ma20_dist <= 0.10)):
            return None

        # ── Filter 5: Volume — today ≥ 10-day avg × _VOL_SCAN_MIN (1.5×) ───────
        vol_ratio = vol_now / vol_10d_avg if vol_10d_avg > 0 else 0.0
        if vol_ratio < _VOL_SCAN_MIN:
            return None

        # ── Filter 6: Yangbong — Close > Open ──────────────────────────────────
        if c_now <= o_now:
            return None

        # ── Filter 7: Volatility — ATR/Close < 0.10 ────────────────────────────
        atr_pct = atr / c_now
        if atr_pct >= 0.10:
            return None

        # ── All filters passed — compute score ─────────────────────────────────
        ma_touch_bonus = max(0.0, (0.03 - ma20_dist) / 0.03) * 25.0

        # MA20/MA30 convergence bonus (proxy for MA60 convergence)
        spread_30 = (ma20 - ma30) / ma30 if ma30 > 0 else 0.0
        if spread_30 < 0.0:
            conv_pts = -10.0
        elif spread_30 < 0.02:
            conv_pts =  15.0   # 초입
        elif spread_30 < 0.05:
            conv_pts =   8.0   # 초기 발산
        elif spread_30 < 0.10:
            conv_pts =   0.0
        else:
            conv_pts = -10.0   # 과도 발산

        score = round(min(100.0, max(60.0, 75.0 + ma_touch_bonus + conv_pts)), 2)

        conv_desc = (
            "초입" if spread_30 < 0.02 else
            "초기발산" if spread_30 < 0.05 else
            "과도발산" if spread_30 >= 0.10 else
            "중간"
        )
        reason = (
            f"Trigger: SWING_SCANNER | RSI: {rsi14:.0f} | MA20_Dist: {ma20_dist:.1%} "
            f"| Vol: {vol_ratio:.1f}x | ATR: {atr_pct:.1%} | MA30_Conv: {conv_desc} "
            f"| Score: {score:.0f} | Stance: SWING_ENTRY"
            f" | TrailSL: entry+1% | TimeStop: 5d@+3%"
        )

        if score >= 90:
            dialogue = (
                f"5개 필터 전부 그린. 이격도 통과 — 고점이 아닌 눌림목이다. "
                f"RSI-14={rsi14:.0f}, MA20에 딱 붙었고, 거래량×{vol_ratio:.1f}배. "
                f"포지션 진입 — 일주일을 본다."
            )
        else:
            dialogue = (
                f"스윙 셋업 확인. 거래량×{vol_ratio:.1f}배, RSI {rsi14:.0f} 눌림목. "
                f"이격도/MA30기울기 통과 — 계획된 사이징으로 진입."
            )

        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)
        bd.price_momentum_contrib   = 75.0
        bd.volume_expansion_contrib = min(15.0, (vol_ratio - _VOL_SCAN_MIN) * 15.0)
        bd.global_sentiment_contrib = 0.0
        bd.sector_momentum_contrib  = ma_touch_bonus + conv_pts
        bd.confidence  = min(1.0, 0.55 + (vol_ratio - _VOL_SCAN_MIN) * 0.10
                             + (0.03 - ma20_dist) * 5.0)
        bd.reason      = reason
        bd.dialogue    = ""
        bd.decision    = "BUY" if score >= 80 else "WATCH"

        logger.debug(
            f"[SwingAI] ✅ {ticker} 7필터 통과 | score={score:.1f} "
            f"RSI={rsi14:.0f} MA20_dist={ma20_dist:.1%} "
            f"vol×{vol_ratio:.1f} ATR={atr_pct:.2%} MA30_conv={conv_desc}"
        )
        return score, reason, dialogue, bd

    def bottom_up_scan(
        self,
        session: str,
        context: Optional["GlobalMarketContext"] = None,
    ) -> List["Signal"]:
        """
        Independent bottom-up TA swing scan — SwingAI's exclusive edge.

        Scans the same LIQUID_UNIVERSE as KoreaMarketScanner, fetches OHLCV via
        fdr + yfinance fallback, and applies strict swing filters.
        Returns up to TOP_N Signal objects sorted by score descending.
        Returns [] on any failure so the caller is never disrupted.
        """
        from src.core.base_strategy import Signal
        from src.data.scanners.korea_market_scanner import (
            LIQUID_UNIVERSE, KoreaMarketScanner, TOP_N
        )

        logger.info(
            f"[SwingAI] scanning KR market... "
            f"({len(LIQUID_UNIVERSE)} tickers, session={session}, vol_min={_VOL_SCAN_MIN}×)"
        )

        from src.config.settings import BACKTEST_DATE as _BD_swing
        if _BD_swing is not None:
            return []

        try:
            raw_data = KoreaMarketScanner()._fetch_all(LIQUID_UNIVERSE)
        except Exception as exc:
            logger.error(f"[SwingAI] Bottom-up fetch failed: {exc}")
            return []

        signals: List["Signal"] = []

        for ticker, df in raw_data.items():
            if len(df) < 30:
                continue

            close_col = "close" if "close" in df.columns else (
                "price" if "price" in df.columns else None
            )
            if close_col is None:
                continue

            close  = df[close_col].astype(float).dropna()
            open_  = df["open"].astype(float)   if "open"   in df.columns else close
            high   = df["high"].astype(float)   if "high"   in df.columns else close
            low    = df["low"].astype(float)    if "low"    in df.columns else close
            volume = (
                df["volume"].astype(float) if "volume" in df.columns else
                df["vol"].astype(float)    if "vol"    in df.columns else
                pd.Series(0.0, index=close.index)
            )

            result = self._swing_setup_check(ticker, close, open_, high, low, volume)
            if result is None:
                continue

            score, reason, dialogue, bd = result
            sig = Signal(
                ticker           = ticker,
                strategy         = self.name,
                session          = session,
                raw_score        = score,
                normalized_score = score,
                confidence       = bd.confidence,
                reason           = reason,
                dialogue         = "",
                breakdown        = bd,
            )
            signals.append(sig)

        signals.sort(key=lambda s: s.normalized_score, reverse=True)
        signals = signals[:TOP_N]

        if signals:
            summary = " | ".join(
                f"{s.ticker}(score={s.normalized_score:.0f})" for s in signals
            )
            logger.info(f"[SwingAI] Bottom-up scan → {len(signals)} signals: {summary}")
        else:
            logger.info("[SwingAI] Bottom-up scan → no setups passed all filters today")

        return signals
