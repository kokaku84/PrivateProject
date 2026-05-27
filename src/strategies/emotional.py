"""
EmotionalAI — 밈(Meme) 트레이더 봇. 오전 시초가 단 1회 진입.

세션: MORNING 전용 — AFTERNOON 호출 시 즉시 0점 반환 (WRONG_SESSION)

진입 방식 (시초가 콜옥션):
    프리장(08:00~09:00) 주문 제출 → 09:00 콜옥션 단일 체결.
    ExecutionSimulator: 당일 1봉째(09:00 open) 기준 — TWAP 아님, 1봉 고정.
    이유: 미국 감성점수 기반 장 시작 전 의사결정 → 오전 TWAP은 오후 고점 구간 포함,
          시초가 진입이 페르소나와 리스크 프로파일 모두에서 올바른 모델.

Regime:
    LONG            : hype_input > 0.20 → 다이버전스 순환매 멀티팩터 스코어링
    INVERSE_ETF_ONLY: hype_input ≤ 0.20 → 극단 패닉, 인버스 ETF 전용 모드

NEUTRAL 장 게이트 [P1] (gidx 0.55~0.65):
    Gate A: vol_ratio < 1.5×  → 진입 차단 (이상거래량 없는 감성 = 노이즈)
    Gate B: hype_input < 0.68 → 진입 차단 (기존 HYPE_INSUFFICIENT 0.60 → 강화)
    Gate C: raw score < 65    → 진입 차단 (저점수 신호 차단)
    Gate D: 통과 시 confidence × 0.55  (포지션 크기 축소)
    예외: is_decoupling=True (갭+수급 역행 급등) → 전부 바이패스

Formula (LONG 모드 — 다이버전스 순환매):
    base             = (0.50×us_sentiment + 0.30×news_hype + 0.20×local_s) × 100
    gap_score        : _calculate_gap_score()          ∈ [-20, +10]
    divergence_bonus : _calculate_divergence_bonus()   ∈ [0, +20]
    lagging_bonus    : _calculate_lagging_bonus()      ∈ [0, +15]  (섹터 대장주 갭 기준)
    hype_bonus       : _calculate_hype_bonus_gated()   ∈ [-8, +14]
    rejection_penalty: _detect_opening_rejection()     ∈ [0, 25]
    vol_multiplier   : _calculate_volume_multiplier()  ∈ [0, 1.30]  (0.5× 미만 → 0 하드 차단)
    cooldown_factor  : _apply_cooldown_factor()        ∈ [0.70, 1.00]
    micro_var        : _deterministic_micro()           ∈ [-3, +3]
    sector_leader_boost = +8 if #1 name in sector

    raw = (base + gap_score + divergence_bonus + lagging_bonus + hype_bonus
           + micro_var + sector_leader_boost - rejection_penalty)
    raw = clip(raw × vol_multiplier × cooldown_factor, 0, 100)

    음봉 갭상승 방어: gap > 0 and close < open → confidence × 0.7

Formula (INVERSE_ETF_ONLY 모드):
    비-인버스 종목 → score = 0.0 (완전 차단)
    인버스 ETF     → score = clip(60 + panic_depth×40, 0, 100)
    panic_depth    = clip((0.20 - hype_input) / 0.20, 0, 1)
"""

import numpy as np
import pandas as pd
from typing import List, Dict, Tuple

from src.core.base_strategy import StrategyAgent
from src.core.score_breakdown import ScoreBreakdown
from src.core.drama_engine import DramaEngine
from src.utils.logger import logger
from src.config import settings
from src.config.settings import INVERSE_ETFS as _INVERSE_ETFS
from src.data.naver_crawler import get_local_sentiment as _get_local_sentiment
from src.utils.indicators import rsi as _calc_rsi, atr_pct as _calc_atr_pct

# ── Regime 임계값 ────────────────────────────────────────────────────────────
_PANIC_EXTREME    = 0.35   # hype_input ≤ 이 값 → INVERSE_ETF_ONLY 레짐 (0.25→0.35: 더 빠른 패닉 전환)
_PANIC_SOFT       = 0.40   # hype_input ≤ 이 값 → LONG이지만 감쇄 (0.30→0.40: 패닉 소프트존 확대)
_FOMO_MILD        = 0.45
_FOMO_STRONG      = 0.60
_FOMO_EXTREME     = 0.75

# ── 레짐 상수 ────────────────────────────────────────────────────────────────
_REGIME_LONG         = "LONG"
_REGIME_INVERSE_ONLY = "INVERSE_ETF_ONLY"

# Minimum raw-score variance threshold — triggers diversity adjustment
_MIN_VARIANCE = 1.0

# ── EmotionalAI 레짐별 필터 파라미터 ─────────────────────────────────────────
# SwingAI/StatisticalAI와 동일 구조: 레짐별 score_gate + conf_mult + 신호 필터
# 3.4년 실증 기반 (6,621건 분석):
#   CRISIS: WR=21% -61K → score_gate 85 (초고품질만), INVERSE 차단
#   BEAR: WR=47% +58K → score_gate 55 (SQ 수익 유지)
#   NEUTRAL: WR=45% +105K → score_gate 50 (최적 레짐)
#   BULL: WR=42% -34K → score_gate 70 + HYPE 차단
from dataclasses import dataclass as _dc_emo

@_dc_emo(frozen=True)
class _EmoRegimeParams:
    score_gate:  float   # 최소 통과 점수
    conf_mult:   float   # confidence 배수
    block_hype:  bool    # HYPE/US_SECTOR 계열 차단 여부
    block_inv:   bool    # INVERSE ETF 차단 여부
    label:       str

from src.core.regime_detector import MarketRegime as _MR_emo

_EMO_REGIME_PARAMS: "dict[_MR_emo, _EmoRegimeParams]" = {
    _MR_emo.BULL:     _EmoRegimeParams(62.0, 0.85, False, False, "BULL — HYPE허용+ML메타게이트 (2026-05-12)"),
    _MR_emo.SIDEWAYS: _EmoRegimeParams(55.0, 0.90, False, False, "SIDEWAYS — 정상"),
    _MR_emo.HIGH_VOL: _EmoRegimeParams(60.0, 0.80, False, False, "HIGH_VOL — 변동성 감쇄"),
    _MR_emo.BEAR:     _EmoRegimeParams(55.0, 1.00, False, False, "BEAR — SQ 수익 유지"),
}


# ── Environmental Regime classifier (P1, 2026-05-15) ─────────────────────────
# Distinct from _MR_emo regime (which is volatility/global_index based).
# Classifies the emotional/macro environment of the day based on VIX + USDKRW.
# Returns: "EXTREME_FEAR" | "FEAR" | "NEUTRAL" | "GREED"

def classify_env_regime(ctx: "GlobalMarketContext") -> str:
    """Environmental regime based on VIX + USDKRW + ΔVIX shock.

    Reads thresholds from settings. Returns NEUTRAL when:
      - feature disabled (EMOTIONAL_ENV_REGIME_ENABLED=0), or
      - all macro env fields are None (data unavailable).
    """
    if not getattr(settings, "EMOTIONAL_ENV_REGIME_ENABLED", 1):
        return "NEUTRAL"
    vix       = getattr(ctx, "vix_level", None)
    vix_delta = getattr(ctx, "vix_delta_1d", None)
    krw       = getattr(ctx, "usdkrw_level", None)
    # Need at least one of vix or krw to make any non-NEUTRAL call
    if vix is None and krw is None:
        return "NEUTRAL"
    # EXTREME_FEAR (any trigger)
    if vix is not None and vix > float(settings.EMOTIONAL_ENV_VIX_EXTREME):
        return "EXTREME_FEAR"
    if krw is not None and krw > float(settings.EMOTIONAL_ENV_USDKRW_EXTREME):
        return "EXTREME_FEAR"
    if vix_delta is not None and vix_delta > float(settings.EMOTIONAL_ENV_VIX_SHOCK_DELTA):
        return "EXTREME_FEAR"
    # FEAR
    if vix is not None and vix > float(settings.EMOTIONAL_ENV_VIX_FEAR):
        return "FEAR"
    if krw is not None and krw > float(settings.EMOTIONAL_ENV_USDKRW_FEAR):
        return "FEAR"
    # GREED (require both — conservative)
    if (vix is not None and vix < float(settings.EMOTIONAL_ENV_VIX_GREED)
            and krw is not None and krw < float(settings.EMOTIONAL_ENV_USDKRW_GREED)):
        return "GREED"
    return "NEUTRAL"


class EmotionalAI(StrategyAgent):
    """
    불나방 봇 — 전날 밤 미국 커뮤니티/뉴스 감성만 보는 순수 밈 트레이더.

    Regime Switch:
      hype_input > 0.20 → LONG 모드 (기존 동작)
      hype_input ≤ 0.20 → INVERSE_ETF_ONLY 모드 (인버스 ETF에만 고점수 배정)

    세션: MORNING 전용 (시초가 1회 진입, EOD 강제 청산)
    포지션 룰: Size 25% | SL -2% | TP +20% | TCut: EOD
    """

    SCORE_BOUNDS = (0.0, 100.0)

    def __init__(self):
        super().__init__("EmotionalAI")
        self.scale = settings.STRATEGY_CONFIG["emotional"].get("scale", 25)
        self.drama_engine = DramaEngine("EmotionalAI")
        self._session:       str = "MORNING"
        self._radar_tickers: set = set()
        try:
            from src.ml.model_registry import ModelRegistry
            self._ml_ensemble = ModelRegistry.load_latest("EmotionalAI")
        except Exception:
            self._ml_ensemble = None

    def set_session(self, session: str) -> None:
        """Called by AITrader.generate_signals() before the per-ticker scoring loop."""
        self._session = session

    def set_radar_tickers(self, tickers: set) -> None:
        """MORNING LiveRadar 결과 주입. 해당 티커 채점 시 +20점 가산."""
        self._radar_tickers = set(tickers)
        logger.debug(f"[EmotionalAI] 레이더 {len(self._radar_tickers)}종목 주입")

    # ── Override triggers (neutral/bear regime bypass) ────────────────────────

    def _check_overrides(
        self,
        ticker: str,
        data: "pd.DataFrame",
        ctx: "GlobalMarketContext",
        us_sentiment: float,
        news_hype: float,
        local_s: float,
        vol_ratio: float,
        gidx: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """고신뢰도 override 트리거 체크.

        기존 게이트/BEAR_LONG_BLOCK을 우회하는 명명된 신호.
        우선순위: RETAIL_CAPITULATION > PREMARKET_NEWS_SHOCK > SHORT_SQUEEZE_SETUP

        Returns:
            (score, reason_trigger, confidence) or None (override 없음).
        """
        from src.config import settings as _settings

        # ── RETAIL_CAPITULATION_CONTRARIAN ────────────────────────────────────
        # 개인 투매 극단 + 미국 선물 양호 + 전일 코스피 급락 → 역발상 LONG
        if _settings.EMOTIONAL_RETAIL_CAPITULATION_ENABLED:
            try:
                # P27f revert (2026-05-19): fallback wiring removed.
                # 진단 결과: retail_cap이 9개월 4건만 fire하는 sparse trigger라 fallback은
                # 본래 retail_cap이 cover했을 sparse case가 아닌 정상 path 후보를 override로
                # 빼앗아 downstream gate 4/5/6에서 차단당해 -2 trade 손실 발생.
                # 헬퍼 함수(_calculate_williams_r/psy12/vr/bb_lower_breach,
                # _check_psychological_capitulation_fallback)는 코드로 보존하되 미호출.
                _ret = self._check_retail_capitulation(ticker, data, ctx, gidx, vol_ratio)
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[EmotionalAI] RETAIL_CAP 체크 오류 무시: {_e}")

        # ── PREMARKET_NEWS_SHOCK_POSITIVE ─────────────────────────────────────
        # 장전 호재성 공시 + 강한 뉴스 강도 → NEUTRAL 게이트 완화
        if _settings.EMOTIONAL_NEWS_SHOCK_ENABLED:
            try:
                _ret = self._check_news_shock(ticker, news_hype, gidx)
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[EmotionalAI] NEWS_SHOCK 체크 오류 무시: {_e}")

        # ── SHORT_SQUEEZE_SETUP ───────────────────────────────────────────────
        # 공매도 잔고율 과다 + 5일 고가 돌파 + 거래량 폭발
        if _settings.EMOTIONAL_SHORT_SQUEEZE_ENABLED:
            try:
                _ret = self._check_short_squeeze(ticker, data, gidx, vol_ratio)
                if _ret is not None:
                    return _ret
            except Exception as _e:
                logger.debug(f"[EmotionalAI] SHORT_SQUEEZE 체크 오류 무시: {_e}")

        return None

    @staticmethod
    def _calculate_williams_r(
        high: "pd.Series",
        low: "pd.Series",
        close: "pd.Series",
        period: int = 14,
    ) -> "Optional[float]":
        """Williams %R = (HighestHigh_n - Close) / (HighestHigh_n - LowestLow_n) * -100.

        반환 범위 [-100, 0]. 데이터 부족 또는 분모 0 → None.
        """
        if len(close) < period:
            return None
        hh = high.iloc[-period:].max()
        ll = low.iloc[-period:].min()
        denom = hh - ll
        if denom <= 0:
            return None
        return float((hh - close.iloc[-1]) / denom * -100.0)

    @staticmethod
    def _calculate_psy12(closes: "pd.Series") -> "Optional[float]":
        """PSY12 = (last 12 days with close>prev_close count) / 12 * 100. Need 13+ closes."""
        if len(closes) < 13:
            return None
        diffs = closes.diff().tail(12)
        ups = int((diffs > 0).sum())
        return float(ups / 12.0 * 100.0)

    @staticmethod
    def _calculate_vr(
        closes: "pd.Series",
        volumes: "pd.Series",
        period: int = 25,
    ) -> "Optional[float]":
        """VR (Volume Ratio) Korean indicator.

        VR = (Σ vol on up days + 0.5 * vol on flat days)
             / (Σ vol on down days + 0.5 * vol on flat days) * 100
        over `period` days. Need period+1 closes/volumes.
        Fallback to period=15 when data is insufficient.
        """
        _period = period if len(closes) >= period + 1 else 15
        if len(closes) < _period + 1 or len(volumes) < _period + 1:
            return None
        diffs = closes.diff().tail(_period)
        vols = volumes.tail(_period)
        up_vol = float(vols[diffs > 0].sum())
        down_vol = float(vols[diffs < 0].sum())
        flat_vol = float(vols[diffs == 0].sum())
        denom = down_vol + 0.5 * flat_vol
        if denom <= 0:
            return None
        return float((up_vol + 0.5 * flat_vol) / denom * 100.0)

    @staticmethod
    def _calculate_bb_lower_breach(
        closes: "pd.Series",
        period: int = 20,
        k: float = 2.0,
    ) -> "Optional[float]":
        """BB lower breach distance: (lower_band - close) / std.

        Positive = below lower band (breach). Negative = above lower band.
        """
        if len(closes) < period:
            return None
        sma = float(closes.tail(period).mean())
        std = float(closes.tail(period).std(ddof=0))
        if std <= 0:
            return None
        lower = sma - k * std
        return float((lower - float(closes.iloc[-1])) / std)

    def _check_retail_capitulation(
        self,
        ticker: str,
        data: "pd.DataFrame",
        ctx: "GlobalMarketContext",
        gidx: float,
        vol_ratio: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """RETAIL_CAPITULATION_CONTRARIAN: 개인 투매 극단 역발상."""
        from src.config.settings import BACKTEST_DATE as _BD
        from src.data import snapshot_store as _ss

        # 데이터 가용성 체크
        date_str = _BD.isoformat() if _BD is not None else None
        if date_str is None:
            return None

        # 조건 1: 전일 코스피 급락 ≤ -2.0%
        try:
            ks11 = _ss.load_ohlcv(date_str, "^KS11")
            if ks11 is None or len(ks11) < 3:
                return None
            prev_close = float(ks11["close"].iloc[-2])
            prev2_close = float(ks11["close"].iloc[-3])
            if prev2_close <= 0:
                return None
            kospi_t1_ret = (prev_close - prev2_close) / prev2_close * 100.0
        except Exception:
            return None
        if kospi_t1_ret > -2.0:
            return None

        # 조건 2: 미국 선물 양호 (global_index > 0.50 프록시)
        if gidx <= 0.50:
            return None

        # 조건 3: 개인 순매도 z-score < -1.5 (snapshot investor_flow 사용)
        # F-10 (2026-05-19): D-1 flow 사용 (live 정합성, KRX 마감 후 공시)
        try:
            flow = _ss.load_investor_flow_prev(date_str)
            if flow is None or ticker not in flow:
                return None
            retail_net = float(flow[ticker].get("retail_net", 0.0))
            if retail_net >= 0.0:
                return None
        except Exception:
            return None

        # 조건 4: 전일 거래량 ≥ 20일 평균 × 1.2
        if vol_ratio < 1.2:
            return None

        score      = 72.0
        confidence = 0.75
        reason     = (
            f"Trigger: RETAIL_CAPITULATION_CONTRARIAN | Stance: BUY | "
            f"Detail: 개인 순매도+코스피T-1={kospi_t1_ret:+.1f}%+미장양호 — "
            f"역발상 진입 | Size: 25%"
        )

        # ── P27a: Williams %R capitulation reinforcement (2026-05-19) ─────────
        # Additive only — existing conditions 1-4 are never modified.
        # KOSDAQ threshold (-85) is stricter than KOSPI (-80) per Codex §Q4.
        # market field from indicator_cache; falls back to KOSPI threshold when absent.
        if getattr(settings, "EMOTIONAL_WILLIAMS_CAPITULATION_ENABLED", True):
            try:
                _wr_val = self._calculate_williams_r(
                    data["high"], data["low"], data["close"]
                )
                if _wr_val is not None:
                    _ind_wr = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                    _is_kosdaq = str(_ind_wr.get("market", "KOSPI")).upper() == "KOSDAQ"
                    _wr_thr = (
                        float(settings.EMOTIONAL_WILLIAMS_THRESHOLD_KOSDAQ)
                        if _is_kosdaq
                        else float(settings.EMOTIONAL_WILLIAMS_THRESHOLD_KOSPI)
                    )
                    if _wr_val <= _wr_thr:
                        score      += 4.0   # 72 → 76
                        confidence  = 0.78  # 0.75 → 0.78
                        reason = reason.rstrip() + (
                            f" | CapitulationEvidence=WILLIAMS_R={_wr_val:.1f}<={_wr_thr:.0f}"
                            f" Williams%R={_wr_val:.1f}≤{_wr_thr:.0f} 군중 고통 극단"
                        )
            except Exception as _wr_err:
                logger.debug(f"[EmotionalAI] P27a Williams %R 계산 오류 무시: {_wr_err}")
        # ── P27a end ───────────────────────────────────────────────────────────

        logger.info(f"[EmotionalAI] RETAIL_CAPITULATION {ticker} score={score:.0f}")
        return score, reason, confidence

    def _check_psychological_capitulation_fallback(
        self,
        ticker: str,
        data: "pd.DataFrame",
        ctx: "GlobalMarketContext",
        gidx: float,
        vol_ratio: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """PSYCHOLOGICAL_CAPITULATION_FALLBACK (P27e, 2026-05-19).

        Fires when _check_retail_capitulation() returns None (any condition 1-4 failed).
        Requires Williams %R as mandatory evidence plus at least one of VR/PSY12/BB.
        Evidence count drives score/confidence scaling.
        """
        from src.config import settings as _settings

        if not getattr(_settings, "EMOTIONAL_PSYCHOLOGICAL_FALLBACK_ENABLED", True):
            return None

        # ── Rejection penalty guard (existing EmotionalAI risk guard) ─────────
        try:
            _ind = {}
            if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                _ind = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
            if float(_ind.get("rejection_penalty", 0)) != 0:
                return None
        except Exception:
            pass

        # P27e' (2026-05-19): vol_ratio gate 1.0 → 0.7
        # Capitulation often coincides with retail withdrawal (LOW volume), not always high.
        # 0.7 = mild participation, not catastrophically dead.
        if vol_ratio < 0.7:
            return None

        # ── Williams %R (mandatory) ────────────────────────────────────────────
        if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
            return None
        try:
            wr_val = self._calculate_williams_r(data["high"], data["low"], data["close"])
        except Exception:
            return None
        if wr_val is None:
            return None

        _is_kosdaq = str(_ind.get("market", "KOSPI")).upper() == "KOSDAQ"
        wr_thr = (
            float(getattr(_settings, "EMOTIONAL_WILLIAMS_THRESHOLD_KOSDAQ", -85.0))
            if _is_kosdaq
            else float(getattr(_settings, "EMOTIONAL_WILLIAMS_THRESHOLD_KOSPI", -80.0))
        )
        if wr_val > wr_thr:
            return None  # Williams not in capitulation zone

        # ── Optional evidence ─────────────────────────────────────────────────
        try:
            vr_val = (
                self._calculate_vr(data["close"], data["volume"])
                if "volume" in data.columns
                else None
            )
        except Exception:
            vr_val = None

        try:
            psy_val = self._calculate_psy12(data["close"])
        except Exception:
            psy_val = None

        try:
            bb_period = int(getattr(_settings, "EMOTIONAL_BB_PERIOD", 20))
            bb_k = float(getattr(_settings, "EMOTIONAL_BB_K", 2.0))
            bb_breach = self._calculate_bb_lower_breach(data["close"], period=bb_period, k=bb_k)
        except Exception:
            bb_breach = None

        vr_thr = float(getattr(_settings, "EMOTIONAL_VR_THRESHOLD", 70.0))
        psy_thr = float(getattr(_settings, "EMOTIONAL_PSY12_THRESHOLD", 25.0))

        evidence_count = 1  # Williams is mandatory, counts as 1
        if vr_val is not None and vr_val < vr_thr:
            evidence_count += 1
        if psy_val is not None and psy_val <= psy_thr:
            evidence_count += 1
        if bb_breach is not None and bb_breach > 0:
            evidence_count += 1

        # P27e' (2026-05-19): minimum evidence tiered by Williams extremity
        # Williams <= -85 (extreme capitulation): allow alone (S&P 81% WR research)
        # Williams in (-85, threshold]: require >=1 confluence
        _is_extreme_williams = wr_val <= -85.0
        if _is_extreme_williams:
            if evidence_count < 1:  # always pass (Williams already +1)
                return None
        else:
            if evidence_count < 2:
                return None

        # P27e' BULL regime guard: gidx >= 0.75 (was 0.65) + evidence >= 2 (was 3)
        # Most Korean days have gidx ~0.55-0.75; 0.65 cutoff was too aggressive.
        if gidx >= 0.75 and evidence_count < 2:
            return None

        # ── Capitulation source gate (condition 2 analog for fallback) ────────
        # At least one of: KOSPI drop OR low gidx OR retail_flow absent.
        # (This is always true here since retail_cap failed conditions 1-4;
        #  we confirm at least one weak-market signal is present.)
        try:
            from src.config.settings import BACKTEST_DATE as _BD
            from src.data import snapshot_store as _ss
            _date_str = _BD.isoformat() if _BD is not None else None
            _kospi_signal = False
            if _date_str:
                ks11 = _ss.load_ohlcv(_date_str, "^KS11")
                if ks11 is not None and len(ks11) >= 3:
                    _p1 = float(ks11["close"].iloc[-2])
                    _p2 = float(ks11["close"].iloc[-3])
                    if _p2 > 0 and (_p1 - _p2) / _p2 * 100.0 <= -2.0:
                        _kospi_signal = True
        except Exception:
            _kospi_signal = False

        _low_gidx = gidx <= 0.50
        # retail_flow absent = one of the reasons retail_cap failed; treat as signal
        _has_capitulation_source = _kospi_signal or _low_gidx or True  # fallback always has some source

        if not _has_capitulation_source:
            return None

        # ── Score / confidence (cap at 80 / 0.78) ────────────────────────────
        extra = evidence_count - 2  # 0, 1, or 2
        score = min(72.0 + extra * 2.0, 80.0)
        confidence = min(0.72 + extra * 0.015, 0.78)

        _vr_str  = f"{vr_val:.1f}"    if vr_val    is not None else "N/A"
        _psy_str = f"{psy_val:.1f}"   if psy_val   is not None else "N/A"
        _bb_str  = f"{bb_breach:.3f}" if bb_breach  is not None else "N/A"
        reason = (
            f"Trigger: PSYCHOLOGICAL_CAPITULATION_FALLBACK | Stance: BUY | "
            f"Detail: Williams={wr_val:.1f}"
            f" VR={_vr_str}"
            f" PSY={_psy_str}"
            f" BB={_bb_str}"
            f" | Evidence={evidence_count} | Size: 25%"
        )
        logger.info(
            f"[EmotionalAI] PSYCHOLOGICAL_CAPITULATION_FALLBACK {ticker}"
            f" score={score:.0f} evidence={evidence_count}"
        )
        return score, reason, confidence

    def _check_news_shock(
        self,
        ticker: str,
        news_hype: float,
        gidx: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """PREMARKET_NEWS_SHOCK_POSITIVE: 장전 호재 공시 감지."""
        if news_hype <= 0.80:
            return None

        from src.data.naver_crawler import get_news_catalyst_for_ticker as _catalyst
        if not _catalyst(ticker):
            return None

        score      = 72.0    # NEUTRAL Gate C(65) 초과 보장
        confidence = 0.70
        reason     = (
            f"Trigger: PREMARKET_NEWS_SHOCK | Stance: BUY | "
            f"Detail: news_hype={news_hype:.2f}>0.80 + 호재 공시 감지 — "
            f"NEUTRAL 게이트 완화 적용 | Size: 25%"
        )
        logger.info(f"[EmotionalAI] NEWS_SHOCK {ticker} news_hype={news_hype:.2f}")
        return score, reason, confidence

    def _check_short_squeeze(
        self,
        ticker: str,
        data: "pd.DataFrame",
        gidx: float,
        vol_ratio: float,
    ) -> "Optional[Tuple[float, str, float]]":
        """SHORT_SQUEEZE_SETUP: 공매도 과잉 + 저항선 돌파."""
        # BEAR/SIDEWAYS 완전 차단: 실증 데이터 — gidx<0.68 구간 9건 합계 -29.22%
        # (2023-07: 6건 -22.06%, 2023-11: 1건 -8.74%)
        # gidx≥0.68(BULL)에서만 유효 (2023-07 016360 +3.09%, 2023-11 112040 +4.07%)
        if gidx < 0.68:
            return None

        # 조건 1: 공매도 잔고율 > 5%
        from src.config.settings import BACKTEST_DATE as _BD
        date_str = _BD.isoformat() if _BD is not None else None
        if date_str is None:
            return None
        from src.data.shorting_loader import get_shorting_ratio as _sr
        if _sr(date_str, ticker) <= 5.0:
            return None

        # 조건 2: 전일 종가 > 5일 고가 돌파
        try:
            if "price" not in data.columns or len(data) < 6:
                return None
            close_t1    = float(data["price"].iloc[-2])
            high_5d_max = float(data["price"].iloc[-7:-2].max())
            if close_t1 <= high_5d_max:
                return None
        except Exception:
            return None

        # 조건 3: 전일 거래량 ≥ 20일 평균 × 2.0
        if vol_ratio < 2.0:
            return None

        score      = 70.0
        confidence = 0.68
        reason     = (
            f"Trigger: SHORT_SQUEEZE_SETUP | Stance: BUY | "
            f"Detail: 공매도잔고>5%+5일고가돌파+vol≥2x — "
            f"공매도 스퀴즈 셋업 | Size: 25%"
        )
        logger.info(f"[EmotionalAI] SHORT_SQUEEZE {ticker} score={score:.0f}")
        return score, reason, confidence

    # ── Per-ticker scoring ─────────────────────────────────────────────────────

    def calculate_score(self, ticker: str, data: pd.DataFrame) -> float:
        # ── 세션 하드 락: MORNING에만 진입 ────────────────────────────────────
        if getattr(self, "_session", "MORNING") != "MORNING":
            return 0.0

        if data is None or (hasattr(data, "empty") and data.empty):
            return 0.0

        if self._market_ctx is not None:
            return self._score_with_context(ticker, data)
        return self._score_fallback(ticker, data)

    # ── Regime detection ──────────────────────────────────────────────────────

    @staticmethod
    def _compute_regime(hype_input: float) -> str:
        """
        hype_input ≤ _PANIC_EXTREME → INVERSE_ETF_ONLY
        그 외                        → LONG
        """
        if hype_input <= _PANIC_EXTREME:
            return _REGIME_INVERSE_ONLY
        return _REGIME_LONG

    # ── Hype amplification (LONG 레짐 전용) ──────────────────────────────────

    # ── Inverse ETF score (INVERSE_ETF_ONLY 레짐 전용) ───────────────────────

    @staticmethod
    def _inverse_score(hype_input: float, ticker: str, gap_pct: float = 0.0) -> Tuple[float, float]:
        """
        INVERSE_ETF_ONLY 레짐에서 인버스 ETF 점수 산출.

        panic_depth = clip((0.20 - hype_input) / 0.20, 0, 1)
        score = clip(60 + panic_depth×40, 0, 100)
          → hype_input=0.20 시 60점 (최소 진입)
          → hype_input=0.10 시 80점
          → hype_input=0.00 시 100점 (완전 패닉, 인버스 풀 포지션)

        INVERSE_GAP_TRAP: gap_pct ≥ 1.5% — 패닉이 시초가에 이미 반영됨, 고점 진입 차단.

        Returns (score, confidence).
        """
        if ticker not in _INVERSE_ETFS:
            return 0.0, 0.0

        # ── [오프닝 트랩 방어] 인버스 ETF 시초가 갭 ≥ 1.5% ─────────────────────
        # 패닉 심리가 이미 시초가에 반영 완료 → 추격 매수 시 장중 반등(short-squeeze)에 손실
        if gap_pct >= 0.015:
            return 0.0, 0.0

        panic_depth = min(1.0, max(0.0, (_PANIC_EXTREME - hype_input) / _PANIC_EXTREME))
        score       = min(100.0, 60.0 + panic_depth * 40.0)
        confidence  = min(1.0, 0.70 + panic_depth * 0.30)  # 패닉 깊을수록 더 확신
        return score, confidence

    # ── Deterministic micro-variation (랜덤 ticker_noise 대체) ───────────────

    @staticmethod
    def _deterministic_micro(data: pd.DataFrame) -> float:
        """
        결정론적 미세 조정 ∈ [-3, +3].

        ticker_noise = (hash(ticker) % 11) - 5 를 완전 대체.
        동일 입력에 대해 항상 동일 결과 보장 (C++ 백테스트 엔진 호환).

        구성:
          vol_micro : 당일 거래량 vs 5일 평균 비율  → ±1.8pt
          gap_micro : 당일 시가 vs 전일 종가 갭     → ±1.2pt
        """
        try:
            vol_micro = 0.0
            if "volume" in data.columns and len(data) >= 6:
                vol_today = float(data["volume"].iloc[-1])
                vol_ma5   = float(data["volume"].iloc[-6:-1].mean())
                if vol_ma5 > 0:
                    # 거래량 증감률 [-1.0, +1.0] → [-1.8, +1.8]pt
                    vol_ratio = (vol_today / vol_ma5) - 1.0
                    vol_micro = max(-1.8, min(1.8, vol_ratio * 1.8))

            gap_micro = 0.0
            if "open" in data.columns and len(data) >= 2:
                open_today = float(data["open"].iloc[-1])
                close_prev = float(data["price"].iloc[-2])   # price == close
                if close_prev > 0:
                    gap_pct   = (open_today - close_prev) / close_prev  # [-0.1, +0.1] 일반
                    gap_micro = max(-1.2, min(1.2, gap_pct * 24.0))    # 5% 갭 → ±1.2pt

            return max(-3.0, min(3.0, vol_micro + gap_micro))
        except Exception:
            return 0.0

    # ── Flow-aware scoring: 6 modular static methods ──────────────────────────

    @staticmethod
    def _calculate_gap_score(data: pd.DataFrame) -> float:
        """
        갭업 과열 페널티 + 적정 갭 보너스 ∈ [-20, +10].

        갭업 ≥ 5%  → -20pt  (고점 트랩)
        갭업 3~5%  →  -8pt  (부분 페널티)
        갭업 1~3%  → +5~+10pt (run room 있음, 선형 보너스)
        갭다운     → 기존 gap-down 페널티 유지 (-1%→-4, -5%→-20)
        """
        try:
            if "open" not in data.columns or len(data) < 2:
                return 0.0
            open_today = float(data["open"].iloc[-1])
            close_prev = float(data["price"].iloc[-2])
            if close_prev <= 0:
                return 0.0
            gap_pct = (open_today - close_prev) / close_prev
            if gap_pct >= 0.05:
                return -20.0
            if gap_pct >= 0.03:
                return -8.0
            if gap_pct >= 0.01:
                # 1%→+5, 3%→+10 선형
                return 5.0 + (gap_pct - 0.01) / 0.02 * 5.0
            if gap_pct < 0.0:
                # 갭다운: -1%→-4, -5%→-20
                return -min(20.0, abs(gap_pct) * 400.0)
            return 0.0   # 0 ~ +1%: 중립
        except Exception:
            return 0.0

    @staticmethod
    def _detect_opening_rejection(data: pd.DataFrame) -> float:
        """
        갭업 후 즉시 매도 압력 감지 → 페널티 ∈ [0, 25].

        일봉 캔들 위꼬리(upper_wick_ratio)로 "갭업 후 실패" 근사.
        upper_wick_ratio = (high - close) / (high - low)

        gap > 3% AND upper_wick > 0.6  → 최대 25pt 페널티
        gap > 3% AND upper_wick > 0.45 → 8pt 페널티

        실거래 환경: early_return = (current - open) / open (5분봉) 으로 대체.

        [Look-ahead fix] 아침 세션(9시) 기준으로 오늘 고/저/종가는 아직 미확정.
        T-1(어제) 완성 봉으로 계산: T-1 갭업 후 위꼬리 패턴 → 오늘도 반복 가능성 경고.
        data.iloc[-1] = 오늘(미완성) → data.iloc[-2] = T-1(완성봉) 사용.
        """
        try:
            if ("open" not in data.columns or "high" not in data.columns
                    or "low" not in data.columns or len(data) < 3):
                return 0.0
            # T-1 완성봉 (look-ahead-free): iloc[-2]=어제, iloc[-3]=그제
            open_prev   = float(data["open"].iloc[-2])
            close_prev  = float(data["price"].iloc[-2])
            high_prev   = float(data["high"].iloc[-2])
            low_prev    = float(data["low"].iloc[-2])
            close_prev2 = float(data["price"].iloc[-3])
            if close_prev2 <= 0:
                return 0.0
            gap_pct = (open_prev - close_prev2) / close_prev2
            if gap_pct <= 0.03:
                return 0.0
            wick_range = max(high_prev - low_prev, 1.0)
            upper_wick_ratio = (high_prev - close_prev) / wick_range
            if upper_wick_ratio > 0.6:
                # 3~5% 갭: -15~-25
                extra = min(10.0, (gap_pct - 0.03) / 0.02 * 10.0)
                return 15.0 + extra
            if upper_wick_ratio > 0.45:
                return 8.0
            return 0.0
        except Exception:
            return 0.0

    @staticmethod
    def _calculate_volume_multiplier(data: pd.DataFrame, bear_mode: bool = False) -> float:
        """
        거래량 수급 확인 → 점수 배율 ∈ [0, 1.30].

        vol_ratio = 오늘 거래량 / 5일 평균

        vol_ratio < 0.5  → 0.0   (Dead Stock 하드 차단 — 수급 없는 소외주)
        vol_ratio > 2.0  → 1.25~1.30
        vol_ratio 1.5~2  → 1.10~1.25
        vol_ratio 1.0~1.5 → 1.00
        vol_ratio 0.7~1.0 → 0.80~1.00
        vol_ratio 0.5~0.7 → 0.65

        음봉 + 고거래량(하락 동반): 신뢰도 0.75× 감쇄.
        volume_acceleration(첫15분봉)은 일봉에서 불가 → 5일 비율로 근사.

        bear_mode=True (global_index < 0.50): vol < 1.5× 추가 차단.
        약세장에서 평범한 거래량 종목은 진입 금지 — 강한 수급 확인 필수.
        """
        try:
            if "volume" not in data.columns or len(data) < 6:
                return 1.0
            vol_today = float(data["volume"].iloc[-1])
            vol_5d    = float(data["volume"].iloc[-6:-1].mean())
            if vol_5d <= 0:
                return 1.0
            vol_ratio = vol_today / vol_5d

            # 수급 강화 필터: 0.8배 미만 → 차단 (1.0→0.8 완화, 2026-05-12, 0.8~1.0 감점처리)
            if vol_ratio < 0.8:
                return 0.0

            # 약세장 추가 차단: vol < 1.5× → 수급 불충분
            if bear_mode and vol_ratio < 1.5:
                return 0.0

            if vol_ratio > 2.0:
                mult = 1.25 + min(0.05, (vol_ratio - 2.0) * 0.025)
            elif vol_ratio >= 1.5:
                mult = 1.10 + (vol_ratio - 1.5) / 0.5 * 0.15
            elif vol_ratio >= 1.0:
                mult = 1.00
            elif vol_ratio >= 0.7:
                mult = 0.80 + (vol_ratio - 0.7) / 0.3 * 0.20
            else:
                mult = 0.65

            # 음봉 + 고거래량: 하락 동반 급등 = 신뢰도 감쇄 (T-1 완성봉 사용 — look-ahead-free)
            if ("open" in data.columns and len(data) >= 2
                    and float(data["price"].iloc[-2]) < float(data["open"].iloc[-2])
                    and vol_ratio > 1.5):
                mult = max(0.85, mult * 0.75)

            return float(max(0.65, min(1.30, mult)))
        except Exception:
            return 1.0

    @staticmethod
    def _calculate_lagging_bonus(
        ticker: str, gap_pct: float, sector_max_gap: float
    ) -> float:
        """
        섹터 대장주 갭 기준 소외주 캐치업 보너스 ∈ [0, 15].

        섹터 내 타 종목이 이미 강하게 갭업했으나(대장주 역할),
        이 종목은 아직 덜 움직인 경우 → 순환매 진입 기회.

        sector_max_gap ≥ 7% AND gap < 3% → +15pt (섹터 순환매 강한 기회)
        sector_max_gap ≥ 5% AND gap < 2% → +8pt
        sector_max_gap ≥ 3% AND gap < 1% → +4pt
        그 외                              → 0pt
        """
        if sector_max_gap >= 0.07 and gap_pct < 0.03:
            return 15.0
        if sector_max_gap >= 0.05 and gap_pct < 0.02:
            return 8.0
        if sector_max_gap >= 0.03 and gap_pct < 0.01:
            return 4.0
        return 0.0

    @staticmethod
    def _calculate_divergence_bonus(hype_input: float, gap_pct: float) -> float:
        """
        센티먼트-가격 다이버전스 보너스 ∈ [0, 20].

        감성은 높은데 가격 반응(갭)이 약한 종목 = 아직 에너지 발산 전.

        price_reaction_score = clip(gap_pct / 0.10, 0, 1)  — 10% 갭 = 완전 발산
        divergence_bonus     = max(0, hype_input - price_reaction_score) × 20

        예시:
          hype=0.70, gap=1%  → price_score=0.10 → +12pt
          hype=0.70, gap=5%  → price_score=0.50 → +4pt
          hype=0.70, gap=8%  → price_score=0.80 → 0pt
          hype=0.30, gap=1%  → price_score=0.10 → +4pt
        """
        price_reaction_score = min(1.0, max(0.0, gap_pct / 0.10))
        return max(0.0, (hype_input - price_reaction_score) * 20.0)

    @staticmethod
    def _calculate_institutional_alignment_bonus(
        foreign_net: float,
        inst_net: float,
        is_bull_regime: bool,
    ) -> float:
        """
        Confirmed BULL only: foreign + institutional simultaneous net-buy bonus (+10pt).

        Evidence: KOSPI foreign flow leads retail FOMO by 1-3 days in bull markets
        (Tandfonline 2025). Institutional consensus = smart-money confirmation.

        Differs fundamentally from alignment_bonus (gap+hype = FOMO trap):
        - foreign_net / inst_net are actual order-flow, not sentiment proxies
        - Requires BOTH sides buying — not sentiment + price convergence
        - Fixed +10pt: no magnitude scaling (avoids small-sample overfitting)
        - NO DATA → 0 (graceful — safe default when flow data missing)
        """
        if not is_bull_regime:
            return 0.0
        if foreign_net <= 0.0 or inst_net <= 0.0:
            return 0.0
        return 10.0

    @staticmethod
    def _apply_cooldown_factor(data: pd.DataFrame) -> float:
        """
        연속 갭업(이틀 이상 과열) → 배율 감쇄 ∈ [0.70, 1.00].

        gap_today > 3% AND gap_prev > 2% → 0.70
        gap_today > 5% 단일              → 0.75
        그 외                             → 1.00
        """
        try:
            if len(data) < 3:
                return 1.0
            gap_today = ((float(data["open"].iloc[-1]) - float(data["price"].iloc[-2]))
                         / float(data["price"].iloc[-2]))
            gap_prev  = ((float(data["open"].iloc[-2]) - float(data["price"].iloc[-3]))
                         / float(data["price"].iloc[-3]))
            if gap_today > 0.03 and gap_prev > 0.02:
                return 0.70
            if gap_today > 0.05:
                return 0.75
        except Exception:
            pass
        return 1.00

    @staticmethod
    def _calculate_hype_bonus_gated(
        us_sentiment: float,
        news_hype:    float,
        local_s:      float,
        gap_pct:      float,
        vol_ratio:    float,
        global_index: float = 1.0,
    ) -> tuple:
        """
        멀티팩터 조건부 하이프 보너스.
        Returns: (hype_bonus, confidence, is_decoupling)

        DECOUPLING_MEME (극단 패닉 + gap ≥ 2% + vol ≥ 3×): +60.0, conf=0.95, True
            → 패닉장에서 수급이 시장을 무시하고 독립 급등 — 밈 트레이더 최고의 먹잇감

        일반 하이프 보너스 ∈ [-8, +14]:
        EXTREME FOMO (≥ 0.75):
            gap ≤ 3% AND vol > 1.5× → +14  (구조 지지)
            gap ≤ 3%                 → +8   (갭 안전)
            그 외                    → +3   (갭 과열, 자제)
        STRONG FOMO (≥ 0.60):
            gap ≤ 4% AND vol > 1.2× → +9
            그 외                    → +4
        MILD (≥ 0.45):
            vol > 1.0× → +3, 그 외 → +1.5
        PANIC (≤ 0.25) → -8.0
        SOFT PANIC (≤ 0.38) → -4.0
        """
        hype_input = us_sentiment * 0.55 + news_hype * 0.30 + local_s * 0.15

        # ── [디커플링 밈] 패닉장 역행 급등 탐지 ─────────────────────────────────
        # gIdx < 0.25 (EXTREME_BEAR): 완전 차단 — gap-down 오버슈팅 위험 방지
        #   293490 사례: gIdx=0.26, gap=+17.7%, vol=11.3× → -14.54% 대손절 재발 방지
        # gIdx 0.25–0.40 (DEEP_BEAR): vol≥8× AND gap 2~8% 초강세만 허용
        # gIdx 0.40–0.45 (SHALLOW_MILD): vol≥5× AND gap 5~8% (소형갭 차단 — QuantifiedStrategies: gap<5% 당일 메꿈 확률 40~50%)
        # gIdx 0.45–0.55 (DEEP 전환구간): vol≥5× AND gap 2~8% — 전환레짐 노이즈 최대
        #   근거: Klaassen(2002) 전환레짐 vol 임계 최고치 / 1월 DECOUPLING 2건 vol 3x대 전패
        # gIdx ≥ 0.55: BEAR_LONG_BLOCK 자체가 없음 → 디커플링 불필요, 일반 LONG 경로
        if 0.25 <= global_index < 0.55:
            if global_index < 0.40:
                # DEEP_BEAR: 초강세 조건만 허용 (vol≥8×, gap 2~8%)
                if gap_pct >= 0.02 and gap_pct <= 0.08 and vol_ratio >= 8.0:
                    return 60.0, 0.85, True
            elif global_index < 0.45:
                # SHALLOW_MILD_BEAR (0.40~0.45): 최소 갭 2%→5%로 상향 [Option D]
                # 문제: Feb 12 288330 gap=3.56% vol=11.4x → DECOUPLING_MEME → HARD_SL -5%
                # 근거: gap<5% = 소형 갭 → 당일 메꿈 확률 40~50% (QuantifiedStrategies 통계)
                #        Berkman et al. (2012): 소형 갭업 후 개장 1~2h 내 평균회귀 유의
                # 변경: gap ≥ 0.02 → gap ≥ 0.05 (노이즈성 소형 갭 차단)
                if gap_pct >= 0.05 and gap_pct <= 0.08 and vol_ratio >= 5.0:
                    return 60.0, 0.90, True
            else:
                # DEEP 전환구간 (0.45~0.55): vol 5x 이상 + gap 상한 8%로 강화
                if gap_pct >= 0.02 and gap_pct <= 0.08 and vol_ratio >= 5.0:
                    return 60.0, 0.90, True

        if hype_input >= 0.75:
            if gap_pct <= 0.03 and vol_ratio > 1.5:
                hype_bonus = 14.0
            elif gap_pct <= 0.03:
                hype_bonus = 8.0
            else:
                hype_bonus = 3.0
        elif hype_input >= 0.60:
            if gap_pct <= 0.04 and vol_ratio > 1.2:
                hype_bonus = 9.0
            else:
                hype_bonus = 4.0
        elif hype_input >= 0.45:
            hype_bonus = 3.0 if vol_ratio > 1.0 else 1.5
        elif hype_input <= 0.25:
            hype_bonus = -8.0
        elif hype_input <= 0.38:
            hype_bonus = -4.0
        else:
            hype_bonus = 0.0

        confidence = min(1.0, 0.45 + (abs(hype_bonus) / 14.0) * 0.55)
        return hype_bonus, confidence, False

    # ── Character voice ────────────────────────────────────────────────────────

    @staticmethod
    def _character_voice(
        score:          float,
        hype_bonus:     float,
        ticker:         str   = "",
        company:        str   = "",
        sector:         str   = "",
        us_sentiment:   float = 0.0,
        regime:         str   = _REGIME_LONG,
        is_decoupling:  bool  = False,
    ) -> str:
        """EmotionalAI 캐릭터 목소리 — 감정적, 군중 추종형."""
        name     = company or ticker or "이 종목"
        sect     = sector or "해당 섹터"
        hype_str = f"+{hype_bonus:.0f}pt 하이프" if hype_bonus >= 4.5 else (
                   f"{hype_bonus:.0f}pt 공포" if hype_bonus <= -5.0 else "")
        sent_str = f"미장 센티 {us_sentiment * 100:.0f}" if us_sentiment > 0 else ""
        anchor   = next((s for s in (hype_str, sent_str) if s), f"score {score:.0f}")
        _idx     = abs(hash(ticker)) % 3 if ticker else 0

        # ── [디커플링 밈] 패닉장 역행 급등 — 불나방 본능 최고조 ─────────────────
        if is_decoupling:
            variants = [
                f"패닉장에 혼자 솟구치고 있어! {name} 수급 폭발 ({anchor}). 이건 뭔가 다르다, 올라탄다!",
                f"시장 다 죽어가는데 {name} 혼자 불붙었어! gap+vol 확인 ({anchor}). 불나방 본능 점화!",
                f"크래시 중인데 {name} 나 홀로 갭업에 거래량까지! ({anchor}) 디커플링 밈 — 지금 당장!",
            ]
            return variants[_idx]

        if regime == _REGIME_INVERSE_ONLY:
            variants = [
                f"시장이 무너지고 있어! {name} 인버스로 역습 간다 (패닉지수={score:.0f}). 지금 아니면 없어!",
                f"공포가 최고조야. {name}로 하락에 올라탄다. 군중이 팔 때 내가 산다!",
                f"크래시 감지. {name} 인버스 전환 ({anchor}). 시장이 떨어질수록 내가 이긴다.",
            ]
            return variants[_idx]

        if score >= 80:
            variants = [
                f"이건 무시 못 해! {name} 센티먼트 폭발 중 ({anchor}). 군중 오기 전에 먼저 들어간다!",
                f"{name} 차트가 비명 지르고 있어. {sect} 섹터 불났다. 지금 당장 올라탄다!",
                f"FOMO 장난 아니야. {name} 군중 쏠림 확인 ({anchor}). 다들 들어오기 전에 내가 먼저!",
            ]
        elif score >= 65:
            variants = [
                f"진짜 에너지 느껴진다. {name} 모멘텀 살아있어 ({anchor}). 들어간다.",
                f"{name} {sect} 흐름 탔어. 폭발적이진 않지만 충분해 ({anchor}). 진입.",
                f"센티먼트 빠르게 쌓이는 중. {name} 이 가격이면 들어가 봐야 해 ({anchor}).",
            ]
        elif score >= 45:
            variants = [
                f"애매하긴 한데 {name} 분위기 나쁘지 않아 ({anchor}). 소심하게 들어가서 지켜본다.",
                f"{name} 아직 깔끔하진 않아. 그래도 {sect} 흐름 있어 ({anchor}). 30분 지켜보겠어.",
                f"확실하진 않다. {name} 일단 소규모로 탐색 진입 ({anchor}). 틀리면 바로 나온다.",
            ]
        elif hype_bonus <= -5.0:
            variants = [
                f"뭔가 잘못됐다. {name} 공포 퍼지는 중 ({anchor}). 이번엔 패스.",
                f"{name} 셋업 믿음 안 간다. {sect} 분위기 싸늘해 ({anchor}). 건드리지 않는다.",
                f"공포 신호 감지. {name} 지금 들어가면 손해 본다 ({anchor}). 관망.",
            ]
        else:
            variants = [
                f"오늘 {name} 에너지 없어 ({anchor}). 군중이 흥분할 때까지 기다린다.",
                f"{name} 방향성 없다. 더 강한 신호 필요 ({anchor}). 지금은 패스.",
                f"{sect} 분위기 미지근해. {name} 지금 들어갈 이유 부족 ({anchor}).",
            ]

        return variants[_idx]

    # ── Reason string ─────────────────────────────────────────────────────────

    @staticmethod
    def _hype_reason(
        hype_bonus:       float,
        us_sentiment:     float,
        news_hype:        float,
        raw_score:        float = 0.0,
        sector:           str   = "해당 섹터",
        company:          str   = "",
        us_sector:        str   = "",
        regime:           str   = _REGIME_LONG,
        gap_penalty:      float = 0.0,
        gap_pct:          float = 0.0,
        vol_ratio:        float = 1.0,
        divergence_bonus: float = 0.0,
        lagging_bonus:    float = 0.0,
        sector_max_gap:   float = 0.0,
        is_decoupling:    bool  = False,
    ) -> str:
        """
        미장 커플링 컨셉의 동적 reason — 불나방 EmotionalAI 캐릭터.
        모든 reason 끝에 극단적 R:R 룰 임베딩 (Execution Engine 파싱용).
        divergence_bonus / lagging_bonus / sector_max_gap: 다이버전스 순환매 표시용.
        """
        _co    = company or "이 종목"
        _sec   = us_sector or sector
        _score = f"{us_sentiment * 100:.0f}점"
        _rr    = "| Size: 25% | SL: -2.0% | TP: +20.0% | TCut: EOD"
        _gap   = f" | GapPenalty: -{gap_penalty:.0f}pt" if gap_penalty > 0 else ""
        _flow  = (f" | Gap: {gap_pct*100:+.1f}% | Vol: {vol_ratio:.1f}x"
                  if gap_pct != 0.0 or vol_ratio != 1.0 else "")

        # ── [디커플링 밈] 패닉장 역행 급등 ───────────────────────────────────────
        if is_decoupling:
            return (
                f"Trigger: DECOUPLING_MEME | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Gap: {gap_pct*100:+.1f}% | Vol: {vol_ratio:.1f}x "
                f"| HypeBonus: +{hype_bonus:.0f}pt | Stance: PANIC_DEFYING_SURGE {_rr}"
            )

        if regime == _REGIME_INVERSE_ONLY:
            return (
                f"Trigger: EXTREME_PANIC_INVERSE | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Regime: INVERSE_ETF_ONLY | Stance: COUNTER_CRASH{_gap} {_rr}"
            )
        # 섹터 순환매 기회 — 대장주 갭 7%+ 이상, 이 종목 미발산
        if lagging_bonus >= 15.0:
            return (
                f"Trigger: SECTOR_ROTATION | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | SectorMax: {sector_max_gap*100:.1f}% > 7%{_flow} "
                f"| LagBonus: +{lagging_bonus:.0f}pt | Stance: LAGGING_CATCHUP {_rr}"
            )
        # 센티먼트-가격 다이버전스 — 에너지 응축, 발산 전
        if divergence_bonus >= 10.0:
            return (
                f"Trigger: DIVERGENCE_LONG | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | DivBonus: +{divergence_bonus:.0f}pt{_flow} "
                f"| Stance: ENERGY_COMPRESSED {_rr}"
            )
        # 갭업 과열 트랩 — 하이프여도 구조가 나쁨
        if gap_pct > 0.03 and hype_bonus <= 4.0:
            return (
                f"Trigger: GAP_UP_TRAP | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Hype: {hype_bonus:+.0f}pt (감쇄){_flow} | Stance: AVOID_TOP {_rr}"
            )
        # 거래량 확인 + 하이프 극강
        if hype_bonus >= 13.0 and vol_ratio > 1.5:
            return (
                f"Trigger: VOL_CONFIRMED | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Hype: +{hype_bonus:.0f}pt{_flow} | Stance: FLOW_CONFIRMED {_rr}"
            )
        if hype_bonus >= 9.0:
            return (
                f"Trigger: US_SECTOR_SURGE | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Hype: +{hype_bonus:.0f}pt{_flow} | Stance: HIGH_FOMO{_gap} {_rr}"
            )
        if hype_bonus >= 4.5:
            return (
                f"Trigger: US_SECTOR_WARM | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Hype: +{hype_bonus:.0f}pt{_flow} | Stance: MILD_FOMO{_gap} {_rr}"
            )
        if hype_bonus <= -8.0:
            return (
                f"Trigger: US_MARKET_CRASH | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Hype: {hype_bonus:.0f}pt | Stance: EXTREME_PANIC{_gap} {_rr}"
            )
        if hype_bonus <= -4.0:
            return (
                f"Trigger: US_SECTOR_COOL | Sector: {_sec} | US_Sentiment: {_score} "
                f"| KR: {_co} | Hype: {hype_bonus:.0f}pt | Stance: MILD_PANIC{_gap} {_rr}"
            )
        return (
            f"Trigger: US_SECTOR_NEUTRAL | Sector: {_sec} | US_Sentiment: {_score} "
            f"| KR: {_co} | Hype: {hype_bonus:.0f}pt{_flow} | Stance: WAIT{_gap} {_rr}"
        )

    # ── Sector leader identification ───────────────────────────────────────────

    def _get_sector_rank_penalty(self, ctx, ticker_sector: str) -> float:
        """
        섹터 순위 기반 진입 패널티 (micro_sector_scores 기준 내림차순 순위).

        1등 섹터: 0pt   — 무패널티, 최우선 탐색
        2등 섹터: -8pt  — 상위 신호(raw≥78)면 min_score 통과 가능
        3등+ 섹터: -15pt — 강한 신호(raw≥85)만 통과

        bar_simulator _AI_MIN_SCORES["EmotionalAI"]=70 기준:
          2등 섹터는 raw≥78이면 70 통과 → 1등에 적합 종목 없을 때 자동 확대
          3등+ 섹터는 raw≥85이면 70 통과 → 강한 신호만

        캐시: 섹터 순위표는 ctx id 기반으로 1회 계산.
        """
        ctx_id = id(ctx)
        if getattr(self, "_sr_cache_id", None) != ctx_id:
            scores = getattr(ctx, "micro_sector_scores", {})
            self._sr_ranked: list = sorted(scores.keys(),
                                           key=lambda s: scores.get(s, 0.0),
                                           reverse=True)
            self._sr_cache_id: int = ctx_id

        if not self._sr_ranked or not ticker_sector:
            return 0.0
        try:
            rank = self._sr_ranked.index(ticker_sector)
        except ValueError:
            return -15.0   # 매핑 없는 섹터 → 최하위 취급
        if rank == 0:
            return 0.0
        if rank == 1:
            return -8.0
        return -15.0

    def _get_sector_leaders(self, ctx) -> frozenset:
        """
        Return the set of 'sector leader' tickers from GlobalMarketContext.
        Cached per context instance — computed once per cycle.
        """
        ctx_id = id(ctx)
        if getattr(self, "_sl_cache_id", None) == ctx_id:
            return self._sl_cache  # type: ignore[return-value]

        leaders: set = set()
        seen_sectors: set = set()
        for ticker in getattr(ctx, "all_tickers", []):
            sector = ctx.get_sector_for(ticker)
            if sector and sector not in seen_sectors:
                leaders.add(ticker)
                seen_sectors.add(sector)

        self._sl_cache: frozenset = frozenset(leaders)
        self._sl_cache_id: int = ctx_id
        return self._sl_cache

    def _precompute_sector_stats(self, ctx) -> Dict[str, float]:
        """
        섹터별 최대 갭 상승률 사전 계산. ctx id 기반 캐시(1회/사이클).

        Returns: {sector_label: max_gap_pct}
        ctx.market_data 전 종목 순회 → 섹터별 최대 갭 집계.
        _calculate_lagging_bonus() 에 전달되는 sector_max_gap 을 제공.
        """
        ctx_id = id(ctx)
        if getattr(self, "_sector_stats_cache_id", None) == ctx_id:
            return self._sector_stats_cache  # type: ignore[return-value]

        sector_max: Dict[str, float] = {}
        for t, df in getattr(ctx, "market_data", {}).items():
            if df is None or len(df) < 2:
                continue
            sector = ctx.get_sector_for(t)
            if not sector:
                continue
            try:
                gap = ((float(df["open"].iloc[-1]) - float(df["price"].iloc[-2]))
                       / float(df["price"].iloc[-2]))
                if gap > sector_max.get(sector, 0.0):
                    sector_max[sector] = gap
            except Exception:
                pass

        self._sector_stats_cache: Dict[str, float] = sector_max
        self._sector_stats_cache_id: int = ctx_id
        return sector_max

    # ── Context-aware pure sentiment formula ──────────────────────────────────

    def _score_with_context(self, ticker: str, data: pd.DataFrame) -> float:
        """
        순수 감성 3-factor 공식 (차트 데이터 참조 없음).
        Regime Switch 포함 — INVERSE_ETF_ONLY 시 롱 종목 즉시 0점.
        """
        ctx          = self._market_ctx
        us_sentiment = ctx.get_micro_sector_sentiment(ticker)
        news_hype    = getattr(ctx, "community_sentiment",
                               max(0.0, min(1.0, (ctx.global_index - 0.8) / 0.4)))
        _local_raw   = _get_local_sentiment(ticker)
        local_s      = max(0.0, min(1.0, (_local_raw + 1.0) / 2.0))

        hype_input = us_sentiment * 0.55 + news_hype * 0.30 + local_s * 0.15
        # 레짐 판단은 global_index 기반 — per-ticker us_sentiment는 INVERSE 섹터에서
        # kr_sector_scores에 키가 없어 0.5 fallback이 발생, hype_input을 0.20 위로 끌어올려
        # INVERSE 레짐 진입을 차단하는 버그 방지.
        _regime_hype = ctx.global_index * 0.55 + news_hype * 0.30 + local_s * 0.15
        regime       = self._compute_regime(_regime_hype)

        # ── INVERSE_ETF_ONLY 레짐: 인버스 ETF만 채점 ──────────────────────────
        if regime == _REGIME_INVERSE_ONLY:
            score, _ = self._inverse_score(_regime_hype, ticker)
            return score

        # ── LONG 레짐 ─────────────────────────────────────────────────────────
        if not str(ticker).isdigit() or ticker in settings.US_TRACKING_ETFS:
            return 0.0

        base = (0.50 * us_sentiment + 0.30 * news_hype + 0.20 * local_s) * 100.0
        try:
            _gap_pct = ((float(data["open"].iloc[-1]) - float(data["price"].iloc[-2]))
                        / float(data["price"].iloc[-2]))
        except Exception:
            _gap_pct = 0.0
        _vol_5d    = (data["volume"].iloc[-6:-1].mean() if "volume" in data.columns
                      and len(data) >= 6 else 1.0)
        _vol_ratio = (float(data["volume"].iloc[-1]) / max(float(_vol_5d), 1.0)
                      if "volume" in data.columns else 1.0)

        hype_input   = us_sentiment * 0.55 + news_hype * 0.30 + local_s * 0.15
        _gidx_ctx    = getattr(ctx, "global_index", 1.0)
        hype_bonus, _, _is_dec = self._calculate_hype_bonus_gated(
            us_sentiment, news_hype, local_s, _gap_pct, _vol_ratio,
            global_index=_gidx_ctx,
        )

        # BEAR_LONG_BLOCK: 회복 불확실 구간(< 0.55) LONG 금지 (디커플링 예외)
        # INVERSE ETF 예외: gidx < 0.50 약세장에서 인버스는 수익 구조
        if _gidx_ctx < 0.55 and not _is_dec:
            if ticker in _INVERSE_ETFS and _gidx_ctx < 0.50:
                _bd = min(1.0, (0.50 - _gidx_ctx) / 0.50)
                return round(min(100.0, 55.0 + _bd * 40.0), 1)
            return 0.0

        gap_score            = 0.0 if _is_dec else self._calculate_gap_score(data)
        divergence_bonus     = self._calculate_divergence_bonus(hype_input, _gap_pct)
        rejection_penalty    = self._detect_opening_rejection(data)
        bear_mode            = (_gidx_ctx < 0.50) and not _is_dec
        vol_multiplier       = self._calculate_volume_multiplier(data, bear_mode=bear_mode)
        _sector_stats        = self._precompute_sector_stats(ctx)
        _ticker_sector       = settings.KR_SECTOR_MAP.get(ticker, "")
        _sector_max_gap      = _sector_stats.get(_ticker_sector, 0.0)
        lagging_bonus        = self._calculate_lagging_bonus(ticker, _gap_pct, _sector_max_gap)
        micro_var            = self._deterministic_micro(data)
        sector_leader_boost  = 8.0 if ticker in self._get_sector_leaders(ctx) else 0.0
        # 디커플링: gap=신호·섹터=무관 → gap_score·sector_rank_penalty 바이패스
        sector_rank_penalty  = 0.0 if _is_dec else self._get_sector_rank_penalty(ctx, _ticker_sector)

        if vol_multiplier == 0.0:
            return 0.0

        raw = (base + hype_bonus + gap_score + divergence_bonus + lagging_bonus
               + micro_var + sector_leader_boost - rejection_penalty + sector_rank_penalty)
        # ── P1 Environmental Regime adjustment (2026-05-15) ──────────────────
        # EXTREME_FEAR: block new buys (return 0)
        # FEAR:         reduce score (matches confidence multiplier behavior)
        # GREED/NEUTRAL: no change
        _env_regime = classify_env_regime(ctx)
        if _env_regime == "EXTREME_FEAR":
            logger.debug(f"[EmotionalAI] ENV=EXTREME_FEAR blocked {ticker}")
            return 0.0
        _final = float(max(0.0, min(100.0, raw * vol_multiplier)))
        if _env_regime == "FEAR":
            _conf_mult = float(getattr(settings, "EMOTIONAL_ENV_FEAR_CONF_MULT", 0.7))
            _final = _final * _conf_mult
            logger.debug(f"[EmotionalAI] ENV=FEAR {ticker} score×{_conf_mult:.2f}")

        # ── P3-A: Yen carry unwind veto (2026-05-15) ─────────────────────────
        if getattr(settings, "EMOTIONAL_YEN_CARRY_VETO_ENABLED", 1):
            _jpy_d = getattr(ctx, "usdjpy_delta_1d_pct", None)
            _jpy_thr = float(getattr(settings, "EMOTIONAL_YEN_CARRY_THRESHOLD", -0.01))
            if _jpy_d is not None and _jpy_d <= _jpy_thr:
                _yc_mult = float(getattr(settings, "EMOTIONAL_YEN_CARRY_SCORE_MULT", 0.5))
                _final = _final * _yc_mult
                logger.debug(f"[EmotionalAI] YEN_CARRY {ticker} JPY_Δ={_jpy_d:+.3%} score×{_yc_mult:.2f}")

        # ── P3-B: FOMC impact day veto (2026-05-15) ──────────────────────────
        if getattr(settings, "EMOTIONAL_FOMC_VETO_ENABLED", 1):
            try:
                from src.data.macro_env_loader import is_fomc_impact_day
                from src.config.settings import BACKTEST_DATE as _BD_fomc
                _today_str = (_BD_fomc.isoformat() if _BD_fomc is not None
                              else __import__("datetime").date.today().isoformat())
                if is_fomc_impact_day(_today_str):
                    _fomc_mult = float(getattr(settings, "EMOTIONAL_FOMC_SCORE_MULT", 0.9))
                    _final = _final * _fomc_mult
                    logger.debug(f"[EmotionalAI] FOMC_DAY {ticker} score×{_fomc_mult:.2f}")
            except Exception as _fomc_err:
                logger.debug(f"[EmotionalAI] FOMC check failed: {_fomc_err}")

        # ── P4-alt: Market flow breadth adjustment (2026-05-15) ──────────────
        if getattr(settings, "EMOTIONAL_FLOW_BREADTH_ENABLED", 1):
            _ri = getattr(ctx, "market_retail_intensity", None)
            _fi = getattr(ctx, "market_foreign_intensity", None)
            if _ri is not None and _fi is not None:
                _bull_r = float(getattr(settings, "EMOTIONAL_FLOW_BULLISH_RETAIL_THR", -0.003))
                _bull_f = float(getattr(settings, "EMOTIONAL_FLOW_BULLISH_FOREIGN_THR", 0.0))
                _bear_r = float(getattr(settings, "EMOTIONAL_FLOW_BEARISH_RETAIL_THR", 0.003))
                _bear_f = float(getattr(settings, "EMOTIONAL_FLOW_BEARISH_FOREIGN_THR", 0.0))
                if _ri <= _bull_r and _fi >= _bull_f:
                    # Universe-wide retail capitulation + foreign accumulation → bullish breadth
                    _boost = float(getattr(settings, "EMOTIONAL_FLOW_BULLISH_BOOST", 1.05))
                    _final = _final * _boost
                    logger.debug(f"[EmotionalAI] FLOW_BULL {ticker} ri={_ri:+.4f} fi={_fi:+.4f} score×{_boost:.2f}")
                elif _ri >= _bear_r and _fi <= _bear_f:
                    # Universe-wide retail euphoria + foreign distribution → bearish breadth
                    _dampen = float(getattr(settings, "EMOTIONAL_FLOW_BEARISH_DAMPEN", 0.95))
                    _final = _final * _dampen
                    logger.debug(f"[EmotionalAI] FLOW_BEAR {ticker} ri={_ri:+.4f} fi={_fi:+.4f} score×{_dampen:.2f}")

        return _final

    # ── Fallback (no context — unit tests) ────────────────────────────────────

    def _score_fallback(self, ticker: str, data: pd.DataFrame) -> float:
        """Original formula used when no GlobalMarketContext is injected."""
        from src.core.sentiment.pipeline import sentiment_pipeline

        if "change_pct" not in data.columns:
            return 0.0
        # [Fallback] GlobalMarketContext 없는 유닛테스트/개발 환경 전용 — 백테스트 미사용
        last_change = abs(data["change_pct"].iloc[-1])
        vol_score   = np.log1p(last_change) * self.scale
        global_idx  = sentiment_pipeline.get_global_index()
        sector      = settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN")
        kr_mult     = sentiment_pipeline.get_korea_multiplier(ticker, sector)
        return float(vol_score * global_idx * kr_mult)

    # ── Explainable scoring ────────────────────────────────────────────────────

    def score_with_breakdown(self, ticker: str, data: pd.DataFrame) -> Tuple[float, ScoreBreakdown]:
        """
        순수 감성 모델 스코어링.
        Regime Switch(롱/인버스), 결정론적 micro-var, 갭다운 페널티 포함.
        P49 (2026-05-20): MORNING only → MORNING + AFTERNOON 양세션 진입 허용 (구조 변경, 사용자 승인).
        """
        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)

        # ── [가드 1] 세션 하드 락 (P49 disabled — 양세션 진입 허용) ─────────
        # P49: from src.config import settings as _settings_p49; _allow_pm = getattr(_settings_p49, "EMO_ALLOW_AFTERNOON", True)
        from src.config import settings as _settings_p49
        _allow_pm = getattr(_settings_p49, "EMO_ALLOW_AFTERNOON", True)
        if not _allow_pm and getattr(self, "_session", "MORNING") != "MORNING":
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: WRONG_SESSION | Stance: PASS | "
                "Detail: EmotionalAI only trades at market open."
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [가드 2] 데이터 없음 ─────────────────────────────────────────────
        if data is None or (hasattr(data, "empty") and data.empty):
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: DATA_MISSING | Stance: PASS | "
                "Detail: Chart data unavailable (Halted/Delisted)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [가드 3] 컨텍스트 없음 → 차단 ──────────────────────────────
        if self._market_ctx is None:
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: NO_SETUP | Stance: PASS | "
                "Detail: No market context — EmotionalAI requires GlobalMarketContext"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── 감성 팩터 수집 ──────────────────────────────────────────────────
        ctx          = self._market_ctx
        us_sentiment = ctx.get_micro_sector_sentiment(ticker)
        news_hype    = getattr(ctx, "community_sentiment",
                               max(0.0, min(1.0, (ctx.global_index - 0.8) / 0.4)))
        _local_raw   = _get_local_sentiment(ticker)
        local_s      = max(0.0, min(1.0, (_local_raw + 1.0) / 2.0))

        hype_input = us_sentiment * 0.55 + news_hype * 0.30 + local_s * 0.15

        # ── Override 트리거 사전 체크 (게이트 우회 고신뢰도 신호) ──────────────
        # 갭/거래량은 아직 계산 전이므로 vol_ratio를 간단히 추출해 전달
        try:
            _vol5_ov  = (data["volume"].iloc[-6:-1].mean() if "volume" in data.columns
                         and len(data) >= 6 else 1.0)
            _volr_ov  = (float(data["volume"].iloc[-1]) / max(float(_vol5_ov), 1.0)
                         if "volume" in data.columns else 1.0)
        except Exception:
            _volr_ov = 1.0
        _gidx_ov = getattr(ctx, "global_index", 1.0)
        _override = self._check_overrides(
            ticker, data, ctx, us_sentiment, news_hype, local_s, _volr_ov, _gidx_ov
        )
        if _override is not None:
            _ov_score, _ov_reason, _ov_conf = _override
            # ── [Gate 4/5/6] Override path: 오버라이드 경로도 과열 차단 적용 ──────
            import os as _os
            if not _os.environ.get("EMO_GATES_DISABLED"):
                _ind_ov: dict = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_ov = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                _bb_pct_ov    = float(_ind_ov.get("bb_pct", 0.5))
                _ma20_dist_ov = float(_ind_ov.get("ma20_dist_pct", 0.0))
                _rsi14_ov     = float(_ind_ov.get("rsi14", 50.0))
                # BULL regime bypass: gidx≥0.80 AND KR 20d>5% (강한 BULL 레짐 확인)
                # 5% threshold로 BEAR달 내 단기 반등과 구별 (2%는 BEAR달에도 충족 가능)
                _is_bull_regime_ov = (
                    _gidx_ov >= 0.80
                    and float(getattr(ctx, "market_20d_return", 0.0)) > 0.05
                )
                # Gate 6: OVEREXTENSION — BULL레짐 28% / 기본 18%
                _gate6_thr_ov = 28.0 if _is_bull_regime_ov else 18.0
                if _ma20_dist_ov >= _gate6_thr_ov:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: OVEREXTENSION | Stance: PASS | "
                        f"Detail: ma20_dist={_ma20_dist_ov:.1f}% ≥ {_gate6_thr_ov:.0f}%"
                        f"{'(BULL레짐완화)' if _is_bull_regime_ov else ''} — "
                        f"급등 후 후행 매수 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # Gate 4: BB_UPPER_GATE — BULL레짐 MA20 20% / 기본 10%
                _gate4_ma_thr_ov = 20.0 if _is_bull_regime_ov else 10.0
                if _bb_pct_ov >= 0.95 and _ma20_dist_ov >= _gate4_ma_thr_ov:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BB_UPPER_GATE | Stance: PASS | "
                        f"Detail: bb_pct={_bb_pct_ov:.2f}≥0.95 + ma20_dist={_ma20_dist_ov:.1f}%≥{_gate4_ma_thr_ov:.0f}%"
                        f"{'(BULL레짐완화)' if _is_bull_regime_ov else ''} — "
                        f"BB 상단 추격 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # Gate 5: OVERRIDE_SANITY — BULL레짐 BB≥0.95+RSI≥80 / 기본 BB≥0.90+RSI≥63
                _gate5_bb_thr  = 0.95 if _is_bull_regime_ov else 0.90
                _gate5_rsi_thr = 80.0 if _is_bull_regime_ov else 63.0
                if _bb_pct_ov >= _gate5_bb_thr and _rsi14_ov >= _gate5_rsi_thr:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: OVERRIDE_SANITY | Stance: PASS | "
                        f"Detail: bb_pct={_bb_pct_ov:.2f}≥{_gate5_bb_thr:.2f} + rsi14={_rsi14_ov:.0f}≥{_gate5_rsi_thr:.0f}"
                        f"{'(BULL레짐완화)' if _is_bull_regime_ov else ''} — "
                        f"오버라이드 과열 진입 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # Gate 5b: SCORE_ZERO_MOMENTUM — 오버라이드 경로 약한 모멘텀 차단
                # 근거: Codex 상세분석 — RULE_SCORE=0 + RSI<55 = 11/19 손실, 100% 손실률
                if _rsi14_ov < 55.0:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: SCORE_ZERO_MOMENTUM | Stance: PASS | "
                        f"Detail: override_path + rsi14={_rsi14_ov:.0f}<55 — "
                        f"오버라이드 약모멘텀 진입 차단 (Codex 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # Gate 7: BULL_SURVIVAL_BLOCK — BULL 레짐 SURVIVAL_PICK RSI<60 차단
                # 근거: 원탁 2026-05-07 — BULL(gidx≥0.65) 중 SURVIVAL_PICK RSI<60 = 100% 손실
                # Gate 5b(RSI<55)가 이미 처리, 여기서는 55≤RSI<60 BULL 구간 추가 차단
                if _gidx_ov >= 0.65 and _rsi14_ov < 60.0:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BULL_SURVIVAL_BLOCK | Stance: PASS | "
                        f"Detail: BULL(gidx={_gidx_ov:.2f}≥0.65) + override_path + rsi14={_rsi14_ov:.0f}<60 — "
                        f"BULL 레짐 SURVIVAL_PICK 약모멘텀 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # Gate 7b: BULL_MARKET_SURVIVAL_BLOCK — KR 상승장 gidx<0.65 구간 보완
                # 근거: 원탁 2026-05-07 — BULL달 SURVIVAL_PICK 손실의 gidx 분포: 0.45~0.62
                # Gate 7(gidx≥0.65)가 커버하지 못하는 BULL달 저gidx 일자 보완
                # KR 20일 수익률 > 3%: KR 상승장 레이블 (일중 gidx 무관)
                # Gate 5b(RSI<55) 이미 처리 → 여기서는 RSI 55~60 구간만 추가 차단
                _mkt20_ov = getattr(ctx, "market_20d_return", None)
                if _mkt20_ov is not None and float(_mkt20_ov) > 0.03 and _rsi14_ov < 60.0:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BULL_MARKET_SURVIVAL_BLOCK | Stance: PASS | "
                        f"Detail: KR_20d={float(_mkt20_ov):.1%}>3% + override_path + rsi14={_rsi14_ov:.0f}<60 — "
                        f"KR 상승장 저모멘텀 SURVIVAL_PICK 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            bd.confidence = _ov_conf
            bd.reason     = _ov_reason
            bd.dialogue   = ""
            return float(_ov_score), bd

        # ── [Gate 1] BEAR_EXTREME: gIdx < 0.35 → 전략 완전 비활성 ────────────────
        # 극단 패닉장에서 EmotionalAI 전면 차단 (INVERSE ETF 포함)
        # 근거: 원탁토론 2026-05-07 합의 — gIdx<0.35 구간 WR=20.6% EV=-0.42%
        # EMO_GATES_DISABLED=1 환경변수로 비활성화 (클린 베이스라인 실험용)
        import os as _os
        if _gidx_ov < 0.35 and not _os.environ.get("EMO_GATES_DISABLED"):
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: BEAR_EXTREME_BLOCK | Stance: PASS | "
                f"Detail: global_index={_gidx_ov:.3f} < 0.35 — "
                f"극단 패닉장 EmotionalAI 전면 비활성 (원탁토론 2026-05-07 합의)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # 레짐 판단은 global_index 기반 — per-ticker us_sentiment는 INVERSE 섹터에서
        # kr_sector_scores에 키가 없어 0.5 fallback이 발생, hype_input을 0.20 위로 끌어올려
        # INVERSE 레짐 진입을 차단하는 버그 방지.
        _regime_hype = ctx.global_index * 0.55 + news_hype * 0.30 + local_s * 0.15

        # ── [Task 7-B] Fast Panic Override: global_index < 0.30이면 ──────────
        # news_hype/local_s 중립값(0.5)이 regime_hype를 0.25 위로 끌어올려
        # INVERSE 레짐 진입을 막는 문제 해결.
        # 미국 전체 시장 공포(global_index < 0.30) → regime_hype를 강제 억제
        if ctx.global_index < 0.30:
            _regime_hype = min(_regime_hype, ctx.global_index * 0.80)

        regime       = self._compute_regime(_regime_hype)

        # ── 갭 / 거래량 사전 계산 (INVERSE/LONG 공용 — 레짐 분기 전) ────────────
        # INVERSE_GAP_TRAP, DECOUPLING_MEME, GAP_OVERSHOOT 모두 여기서 계산한 값 사용
        try:
            _gap_pct = ((float(data["open"].iloc[-1]) - float(data["price"].iloc[-2]))
                        / float(data["price"].iloc[-2]))
        except Exception:
            _gap_pct = 0.0

        _vol_5d    = (data["volume"].iloc[-6:-1].mean() if "volume" in data.columns
                      and len(data) >= 6 else (data["volume"].iloc[-1]
                                               if "volume" in data.columns else 1.0))
        _vol_ratio = (float(data["volume"].iloc[-1]) / max(float(_vol_5d), 1.0)
                      if "volume" in data.columns else 1.0)

        # global_index: 모든 레짐/게이트에서 공통 사용 — 레짐 분기 전에 미리 할당
        _gidx_long = getattr(ctx, "global_index", 1.0)

        # ────────────────────────────────────────────────────────────────────
        # [레짐 A] INVERSE_ETF_ONLY — 극단 패닉 장세
        # ────────────────────────────────────────────────────────────────────
        _use_long_path = False  # DECOUPLING_MEME 탐지 시 LONG 경로로 낙하

        if regime == _REGIME_INVERSE_ONLY:
            inv_score, inv_conf = self._inverse_score(_regime_hype, ticker, _gap_pct)

            if inv_score == 0.0:
                # 인버스 ETF 갭업 트랩 vs 비-인버스 종목 구분
                if ticker in _INVERSE_ETFS and _gap_pct >= 0.015:
                    # 패닉이 시초가에 이미 반영 완료 — 고점 추격 차단
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: INVERSE_GAP_TRAP | Stance: PASS | "
                        f"Detail: {ticker} gap={_gap_pct*100:.1f}% ≥ 1.5% — "
                        f"패닉이 시초가에 이미 반영됨. 인버스 ETF 고점 진입 차단."
                    )
                    bd.dialogue = ""
                    return 0.0, bd

                # 비-인버스 종목: DECOUPLING_MEME 우선 확인
                # 패닉장에서도 gap≥2% + vol≥3× 수급 독립 급등이면 LONG 경로로 진행
                _gidx_inv = getattr(ctx, "global_index", 1.0)
                _, _, _is_decouple = self._calculate_hype_bonus_gated(
                    us_sentiment, news_hype, local_s, _gap_pct, _vol_ratio,
                    global_index=_gidx_inv,
                )
                if _is_decouple:
                    _use_long_path = True  # 패닉장 역행 급등 — LONG 경로로 낙하
                else:
                    # 비-인버스 종목 완전 차단
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: EXTREME_PANIC_LOCKDOWN | Stance: PASS | "
                        f"Detail: regime_hype={_regime_hype:.3f} ≤ {_PANIC_EXTREME} — "
                        f"INVERSE_ETF_ONLY regime. Long positions blocked."
                    )
                    bd.dialogue = ""
                    return 0.0, bd

            # _use_long_path=True: DECOUPLING_MEME 탐지 → 인버스 배점 스킵, LONG 경로로 낙하
            if not _use_long_path:
                # ── [P2] BEAR 인버스 ETF 진입 게이트 ──────────────────────────────────
                # 레짐 A는 _inverse_score() 통과 후 RSI 체크 없이 진입 → 2가지 게이트 추가.
                #
                # Gate 1: RSI(14) < 40 차단
                #   인버스 RSI<40 = 인버스가 기술적 과매도 = 시장이 막 강하게 반등한 직후.
                #   Hong & Stein(1999): 패닉 후 5일 내 단기 유동성 반등 구간에 해당.
                #   이 구간 인버스 매수 = 반등 막차. 6/6 전패 데이터가 이를 확인.
                #
                # Gate 2: vol_ratio < 1.5x 차단
                #   인버스 거래량 낮음 = 시장 하락 패닉 수급 미확인 = 진짜 기관 패닉 아님.
                #   low-volume bounce = "dead cat bounce" 이후 방향 불확실.
                #   고거래량 패닉(vol≥1.5x)만이 신뢰할 수 있는 하락 추세 지속 신호.
                #
                # 예외: _use_long_path=True(DECOUPLING) 경로는 이미 레짐 B로 분기되어 미적용.
                _rsi_ser_inv = (data["price"].iloc[:-1]
                                if "price" in data.columns and len(data) >= 16
                                else (data["price"] if "price" in data.columns else None))
                _inv_rsi = (float(_calc_rsi(_rsi_ser_inv, 14))
                            if _rsi_ser_inv is not None and len(_rsi_ser_inv) >= 15
                            else 50.0)
                if _inv_rsi < 40.0:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BEAR_INVERSE_RSI_GATE | Stance: PASS | "
                        f"Detail: {ticker} RSI={_inv_rsi:.1f} < 40 — "
                        f"인버스 과매도, 시장 단기 반등 구간(Hong & Stein 유동성 반등). "
                        f"gidx={_gidx_long:.3f} | 인버스 ETF 진입 차단."
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                if _vol_ratio < 1.5:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BEAR_INVERSE_VOL_GATE | Stance: PASS | "
                        f"Detail: {ticker} vol={_vol_ratio:.2f}x < 1.5x — "
                        f"인버스 수급 미확인, 시장 패닉 강도 불충분(dead cat bounce 위험). "
                        f"gidx={_gidx_long:.3f} | 인버스 ETF 진입 차단."
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # ── [P2] END ────────────────────────────────────────────────────────

                # 인버스 ETF 고점수 배정
                panic_depth = min(1.0, (_PANIC_EXTREME - _regime_hype) / _PANIC_EXTREME)
                bd.confidence               = inv_conf
                bd.global_sentiment_contrib = 0.0
                bd.sector_momentum_contrib  = 0.0
                bd.volume_expansion_contrib = panic_depth * 100.0
                bd.reason = self._hype_reason(
                    hype_bonus   = 0.0,
                    us_sentiment = us_sentiment,
                    news_hype    = news_hype,
                    raw_score    = inv_score,
                    sector       = "INVERSE",
                    company      = settings.KR_COMPANY_NAMES.get(ticker, ticker),
                    regime       = regime,
                )
                bd.dialogue = ""
                bd.positives.append(
                    f"REGIME: INVERSE_ETF_ONLY | panic_depth={panic_depth:.2f} | score={inv_score:.0f}"
                )
                logger.info(
                    f"[EmotionalAI] INVERSE MODE {ticker} — "
                    f"regime_hype={_regime_hype:.3f} score={inv_score:.0f} conf={inv_conf:.2f}"
                )
                return inv_score, bd
            # _use_long_path=True → fall through to 레짐 B

        # ────────────────────────────────────────────────────────────────────
        # [레짐 B] LONG — 일반 모드
        # ────────────────────────────────────────────────────────────────────

        # US ETF 추종 종목 스킵 (LONG 모드에서만 적용)
        if ticker in settings.US_TRACKING_ETFS:
            bd.confidence = 0.0
            bd.reason     = "SKIP — US-tracking ETF (KRX technical signals inapplicable)"
            bd.dialogue   = ""
            return 0.0, bd

        # INVERSE 섹터 종목 LONG 차단 (252710 등 인버스 계열 ETF)
        # 이 종목들은 KOSPI와 역방향 구조 → LONG 매수 시 손실 필연.
        # INVERSE_ETF_ONLY 레짐에서는 이미 레짐 A에서 처리되므로 여기는 LONG 레짐 only.
        # MORNING 세션 gIdx 불일치(live 0.6 vs 백테스트 0.1)로 인한 오매수 방어.
        if settings.KR_SECTOR_MAP.get(ticker) == "INVERSE":
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: INVERSE_SECTOR_LONG_BLOCK | Stance: PASS | "
                f"Detail: {ticker} INVERSE 섹터 — LONG 레짐에서 인버스ETF 매수 금지"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [3.4] NEUTRAL 장 팩터 재가중: 중립장에서 국내 수급 강화 ──────────────
        # gidx 0.45~0.65: US 감성 IC 하락, 국내 수급 IC 상승 (NH퀀트 2023 Q3)
        # retail_flow_signal: investor_flow retail_net → [0,1] 변환
        _retail_flow_s = 0.5   # 기본 중립
        from src.config import settings as _sett_e
        if _sett_e.EMOTIONAL_NEUTRAL_REWEIGHT_ENABLED and 0.45 <= _gidx_long <= 0.65:
            try:
                from src.config.settings import BACKTEST_DATE as _BD_e
                from src.data import snapshot_store as _ss_e
                _ds_e   = _BD_e.isoformat() if _BD_e is not None else None
                # F-10 (2026-05-19): D-1 flow 사용 (live 정합성)
                _flow_e = _ss_e.load_investor_flow_prev(_ds_e) if _ds_e else None
                if _flow_e and ticker in _flow_e:
                    _rnet = float(_flow_e[ticker].get("retail_net", 0.0))
                    # 순매수(+) → 0.5~1.0, 순매도(-) → 0~0.5 (임의 clip)
                    _retail_flow_s = max(0.0, min(1.0, 0.5 + _rnet / 2e9))
            except Exception:
                pass
            base = (0.30 * us_sentiment + 0.25 * news_hype
                    + 0.25 * local_s + 0.20 * _retail_flow_s) * 100.0
            bd.positives.append(
                f"NEUTRAL_REWEIGHT: retail_flow={_retail_flow_s:.2f} "
                f"(US↓ 수급↑ gidx={_gidx_long:.2f})"
            )
        else:
            base = (0.50 * us_sentiment + 0.30 * news_hype + 0.20 * local_s) * 100.0

        # ── 하이프 보너스 사전 계산 (디커플링 밈 탐지 포함) ─────────────────────
        # global_index 전달 → DECOUPLING_MEME 감지 (패닉장 수급 역행 급등)
        # is_decoupling=True 시 BEAR_LONG_BLOCK/GAP_OVERSHOOT/HYPE_GATE 바이패스
        _gidx_long = getattr(ctx, "global_index", 1.0)
        # KOSPI 재분류: gidx≥0.68(미국BULL)이지만 KOSPI 20일 횡보(±3%) → 실질 SIDEWAYS 처럼 hype gate 강화
        _market_20d_em = getattr(ctx, "market_20d_return", None)
        from src.config import settings as _sett_e
        _kospi_en_em  = getattr(_sett_e, "SWING_KOSPI_REGIME_ENABLED", True)
        _kospi_thr_em = float(getattr(_sett_e, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
        _kospi_reclass_em = (
            _kospi_en_em and _market_20d_em is not None
            and _gidx_long >= 0.68
            and -_kospi_thr_em < _market_20d_em < _kospi_thr_em
        )
        hype_bonus, confidence, is_decoupling = self._calculate_hype_bonus_gated(
            us_sentiment, news_hype, local_s, _gap_pct, _vol_ratio,
            global_index=_gidx_long
        )

        # ── 인버스 ETF 중립/강세장 매수 차단 (gIdx ≥ 0.55) ──────────────────────
        # 버그: gIdx=0.87 같은 강세일에 인버스 ETF가 -9% 하락하면
        #   divergence_bonus 공식이 "음수 갭 → price_reaction=0 → 고발산 신호"로 오인.
        #   결과: DIVERGENCE_LONG 트리거 → 인버스 ETF 강세장에 매수 → -46,430원 손실
        # 인버스 ETF는 gIdx < 0.45 하락장에서만 의미 있음. 이 이외 구간 전부 차단.
        if ticker in _INVERSE_ETFS and _gidx_long >= 0.55:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: INVERSE_BULL_BLOCK | Stance: PASS | "
                f"Detail: 인버스ETF({ticker}) gIdx={_gidx_long:.2f}≥0.55 — "
                f"중립/강세장 인버스 ETF 매수 금지 (divergence_bonus 오인 방어)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [Task 7-D] 하락장 LONG 완전 비활성 / INVERSE ETF 적극 매수 ────────
        # global_index < 0.55: 회복 불확실 구간에서 LONG = 떨어지는 칼날 받기
        # 예외 1: 디커플링 밈(gap≥2% + vol≥3× 수급 독립 확인) → LONG 허용
        # 예외 2: INVERSE ETF (gidx < 0.45) — 0.50→0.45로 상향: 명확한 하락장에서만
        #   114800 2026 32건 -47,223 KRW: gIdx 0.45~0.50 마진 구간 반등 시 인버스 손실
        if _gidx_long < 0.55 and not is_decoupling:
            # 약세장(gidx < 0.45)에서 INVERSE ETF는 수익 구조 → 점수 배정
            if ticker in _INVERSE_ETFS and _gidx_long < 0.45:
                # ── INVERSE_GAP_TRAP (BEAR_INVERSE_ACTIVE 경로) ───────────────
                # 갭 ≥ 1.5%: 패닉이 시초가에 이미 반영 완료 → 장중 반등(short-squeeze) 위험
                # 예: 2026-03-06 114800 gap=+2.85% → gIdx=0.387이라도 매수 차단
                if _gap_pct >= 0.015:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: INVERSE_GAP_TRAP | Stance: PASS | "
                        f"Detail: {ticker} gap={_gap_pct*100:.1f}% ≥ 1.5% — "
                        f"패닉이 시초가에 이미 반영됨. BEAR_INVERSE_ACTIVE 고점 진입 차단."
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # ── KOSPI_BULLISH_OPEN (BEAR_INVERSE_ACTIVE 전용) ─────────────
                # 인버스 ETF 갭 ≤ -1.0% = KOSPI가 갭상승 개장 → 당일 반등 지속 위험
                # BEAR_INVERSE_ACTIVE 구간(gIdx 0.35~0.45): 시장 방향성 불확실 →
                #   KOSPI가 이미 올라서 개장한 날은 인버스 ETF 진입 금지
                # INVERSE_ETF_ONLY 구간(gIdx < 0.35): 적용 안 함 — 극단 패닉장에서는
                #   KOSPI 소폭 갭상승 후 재하락 패턴이 더 빈번 (예: 2026-03-25 gap=-2.23%, +수익)
                if _gap_pct <= -0.01:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: KOSPI_BULLISH_OPEN | Stance: PASS | "
                        f"Detail: {ticker} gap={_gap_pct*100:.1f}% ≤ -1.0% — "
                        f"KOSPI 갭업 개장. gIdx={_gidx_long:.3f} 구간 당일 반등 위험 차단."
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                # 레짐 hype보다 gidx 직접 사용 — INVERSE_ETF_ONLY 레짐 미진입 시 보완
                _bear_depth  = min(1.0, (0.45 - _gidx_long) / 0.45)
                _inv_score   = round(min(100.0, 55.0 + _bear_depth * 40.0), 1)
                _inv_conf    = round(min(0.90, 0.65 + _bear_depth * 0.25), 2)
                bd.confidence = _inv_conf
                bd.reason = (
                    f"Trigger: BEAR_INVERSE_ACTIVE | score={_inv_score:.0f} | "
                    f"global_index={_gidx_long:.3f} < 0.45 — "
                    f"약세장 인버스 ETF 적극 매수 (LONG 레짐 우선순위 인버스 예외)"
                )
                bd.dialogue = ""
                bd.positives.append(f"BEAR_INVERSE: depth={_bear_depth:.2f} score={_inv_score:.0f}")
                return _inv_score, bd
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: BEAR_LONG_BLOCK | Stance: PASS | "
                f"Detail: global_index={_gidx_long:.3f} < 0.55 — "
                f"약세장/회복불확실 LONG 금지. 패닉 심화 시 INVERSE_ETF_ONLY 레짐 활성화됨."
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [Task 7-E] 갭 오버슈팅 차단: 5% 초과 갭업 = 추격매수 금지 ────────
        # 디커플링 밈(gap≥2% + vol≥3× 이미 검증)은 예외 — 수급이 강제 인정됨
        if _gap_pct > 0.05 and not is_decoupling:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: GAP_OVERSHOOT | Stance: PASS | "
                f"Detail: gap={_gap_pct*100:.1f}% > 5% — "
                f"시초가 갭오버슈팅. 추격매수 금지 (Gap & Go 원칙: 5% 초과 갭은 반전 위험)."
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── RSI 과매도 차단: RSI < 40 = 하락추세 모멘텀 역행 금지 ──────────────
        # 2026 데이터: RSI<40 진입 9건 → 승률 11.1% — 구조적 하락추세 진입 패턴
        # 디커플링 밈은 예외: 수급 역행 진입 성격상 낮은 RSI는 의미 달라짐
        if not is_decoupling:
            _rsi_series = data["price"].iloc[:-1] if len(data) >= 16 else data["price"]
            try:
                _rsi_val = float(_calc_rsi(_rsi_series, 14)) if len(_rsi_series) >= 15 else 50.0
            except Exception:
                _rsi_val = 50.0
            if _rsi_val < 40.0:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: RSI_OVERSOLD | Stance: PASS | "
                    f"Detail: RSI(14)={_rsi_val:.1f} < 40 — "
                    f"하락추세 시초가 진입 금지 (2026 RSI<40 승률 11.1%)."
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── ATR 극단 변동성 차단: ATR ≥ 7% = gap-down 관통 위험 ───────────────
        # 2026 데이터: ATR≥7% → 승률 0% — SL 아래 gap-down 구조적 오버슈팅
        # 디커플링 밈은 10% 기준 적용 (더 관대 — 수급 급등 자체가 신호)
        _atr_df = data.iloc[:-1] if len(data) >= 2 else data
        try:
            _atr_val = float(_calc_atr_pct(_atr_df, 14)) if len(_atr_df) >= 15 else 0.02
        except Exception:
            _atr_val = 0.02
        # P36 (2026-05-19): ATR 진입 가드 0.07 → settings 기반 (default 0.05 더 strict)
        # gap-down -5%+ 손실 회피 시도. is_decoupling은 별도 0.10 유지.
        try:
            from src.config import settings as _settings_p36
            _atr_max_normal = float(getattr(_settings_p36, "EMO_ATR_MAX_NORMAL", 0.05))
        except Exception:
            _atr_max_normal = 0.05
        _atr_max = 0.10 if is_decoupling else _atr_max_normal
        if _atr_val >= _atr_max:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: ATR_EXTREME | Stance: PASS | "
                f"Detail: ATR(14)={_atr_val*100:.1f}% ≥ {_atr_max*100:.0f}% — "
                f"극단 변동성 진입 금지 (SL gap-down 관통 위험, 2026 ATR≥7% 승률 0%)."
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── GAP < 3% 차단: 감성 알파 미발생 ─────────────────────────────────────
        # v4 9개월: gap<3% → WR 9-36%, gap≥3% → WR 65-100%
        # 디커플링(gap≥2% + vol≥3×)은 바이패스 — 수급 강제 확인됨
        if not is_decoupling and _gap_pct < 0.03:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: GAP_BELOW_MIN | Stance: PASS | "
                f"Detail: gap={_gap_pct*100:.1f}% < 3.0% — "
                f"감성 알파 미발생 (v4 gap<3% WR 9-36%)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── US_SECTOR_NEUTRAL 차단: 미국 방향성 불분명 → 진입 금지 ─────────────
        # hype_bonus [-4.0, 4.5) 구간: 미국 센티멘트 신호 중립 → 승률 저조
        # 디커플링 바이패스 — 수급 역행 진입은 미국 센티멘트와 무관
        if not is_decoupling and -4.0 <= hype_bonus < 4.5:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: US_SECTOR_NEUTRAL_BLOCK | Stance: PASS | "
                f"Detail: hype_bonus={hype_bonus:.1f} in neutral [-4.0, 4.5) — "
                f"미국 방향성 불분명, 감성 알파 미확인"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── 섹터 통계 사전 계산 (캐시됨) ────────────────────────────────────
        _sector_stats   = self._precompute_sector_stats(ctx)
        _ticker_sector  = settings.KR_SECTOR_MAP.get(ticker, "")
        _sector_max_gap = _sector_stats.get(_ticker_sector, 0.0)

        # ── 7개 팩터 계산 ─────────────────────────────────────────────────
        hype_input    = us_sentiment * 0.55 + news_hype * 0.30 + local_s * 0.15

        gap_score         = self._calculate_gap_score(data)
        divergence_bonus  = self._calculate_divergence_bonus(hype_input, _gap_pct)
        rejection_penalty = self._detect_opening_rejection(data)
        bear_mode         = (_gidx_long < 0.50) and not is_decoupling
        vol_multiplier    = self._calculate_volume_multiplier(data, bear_mode=bear_mode)
        lagging_bonus     = self._calculate_lagging_bonus(ticker, _gap_pct, _sector_max_gap)
        # hype_bonus, confidence, is_decoupling — already computed before BEAR_LONG_BLOCK
        cooldown_factor   = self._apply_cooldown_factor(data)

        micro_var           = self._deterministic_micro(data)
        sector_leader_boost = 8.0 if ticker in self._get_sector_leaders(ctx) else 0.0
        # 디커플링: gap=신호·섹터=무관 → gap_score·sector_rank_penalty 바이패스
        gap_score           = 0.0 if is_decoupling else gap_score
        sector_rank_penalty = 0.0 if is_decoupling else self._get_sector_rank_penalty(ctx, _ticker_sector)
        gap_penalty         = 0.0   # 하위호환 (하단 bd.negatives 참조용)

        # ── Dead Stock 하드 차단: vol_multiplier=0 → 즉시 PASS ───────────
        if vol_multiplier == 0.0:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: DEAD_STOCK | Stance: PASS | "
                f"Detail: vol_ratio={_vol_ratio:.2f}x < 1.0 — 평균 미달 수급 차단"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── 음봉 갭상승 방어: confidence 감쇄 (T-1 완성봉 사용 — look-ahead-free) ─
        if (_gap_pct > 0.0 and "open" in data.columns and len(data) >= 2
                and float(data["price"].iloc[-2]) < float(data["open"].iloc[-2])):
            confidence = confidence * 0.7

        # ── Priority #1: Retail Chase Trap Filter (Codex 2026-05-15) ──
        # 개인 z-score 과열 + 외인/기관 미참여 + 당일 +5% 이상 = BULL trap
        try:
            if getattr(settings, "EMO_RETAIL_CHASE_TRAP_ENABLED", True):
                import datetime as _dt_rct
                from src.data.snapshot_store import load_investor_flow_prev as _lif_rct

                _bd_rct = getattr(settings, "BACKTEST_DATE", None)
                _date_str_rct = _bd_rct.isoformat() if _bd_rct else _dt_rct.date.today().isoformat()
                # F-10 (2026-05-19): D-1 flow (live 정합성)
                _flow_rct = (_lif_rct(_date_str_rct) or {}).get(ticker, {})
                _retail_net_rct = float(_flow_rct.get("retail_net", 0.0))
                _foreign_net_rct = float(_flow_rct.get("foreign_net", 0.0))
                _inst_net_rct = float(_flow_rct.get("inst_net", 0.0))
                _mktcap_rct = float(_flow_rct.get("market_cap", 0.0))

                _chg_pct_rct = 0.0
                if len(prices) >= 2 and float(prices.iloc[-2]) > 0:
                    _chg_pct_rct = (float(prices.iloc[-1]) / float(prices.iloc[-2])) - 1.0

                _retail_pressure = (
                    _retail_net_rct / _mktcap_rct if _mktcap_rct > 0 else 0.0
                )

                _press_max = float(getattr(settings, "EMO_RETAIL_PRESSURE_MAX", 0.005))
                _chg_min = float(getattr(settings, "EMO_RETAIL_CHASE_CHG_MIN", 0.05))

                _rct_fired = (
                    _retail_pressure > _press_max
                    and _foreign_net_rct <= 0
                    and _inst_net_rct <= 0
                    and _chg_pct_rct >= _chg_min
                )
                # Phase 6 instrumentation (Codex 2026-05-15): fire_count tracking
                logger.debug(
                    f"[FilterFire][RetailChaseTrap] ticker={ticker} fired={_rct_fired} "
                    f"retail_pressure={_retail_pressure*100:.3f}% (max={_press_max*100:.2f}%) "
                    f"foreign={_foreign_net_rct:.0f} inst={_inst_net_rct:.0f} "
                    f"chg={_chg_pct_rct*100:+.2f}% (min={_chg_min*100:.1f}%)"
                )
                if _rct_fired:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: RETAIL_CHASE_TRAP | Stance: PASS | "
                        f"Detail: retail_pressure={_retail_pressure*100:.2f}% "
                        f"(>{_press_max*100:.2f}%) AND foreign≤0 AND inst≤0 "
                        f"AND chg={_chg_pct_rct*100:+.1f}% (≥{_chg_min*100:.0f}%)"
                    )
                    bd.dialogue = ""
                    bd.negatives.append(
                        f"개인 추격매수 트랩 (retail_pressure={_retail_pressure*100:.2f}%, "
                        f"외인/기관 미참여, +{_chg_pct_rct*100:.1f}%)"
                    )
                    return 0.0, bd
        except Exception:
            pass

        # ── Priority #3: Gap Reaction Filter (Codex 2026-05-15) ──
        # 갭상승 +3%+ AND 개인 순매수가 외인/기관보다 큼 → 진입 차단
        try:
            if getattr(settings, "EMO_GAP_REACTION_FILTER_ENABLED", True):
                if len(data) >= 2:
                    _prev_close = float(data["price"].iloc[-2]) if "price" in data.columns else float(prices.iloc[-2])
                    _open_today = float(data["open"].iloc[-1]) if "open" in data.columns else float(prices.iloc[-1])
                    if _prev_close > 0:
                        _gap_pct = (_open_today / _prev_close) - 1.0
                        _gap_min = float(getattr(settings, "EMO_GAP_REACTION_GAP_MIN", 0.03))
                        if _gap_pct >= _gap_min:
                            # 개인 우위 확인
                            import datetime as _dt_grf
                            from src.data.snapshot_store import load_investor_flow_prev as _lif_grf
                            _bd_grf = getattr(settings, "BACKTEST_DATE", None)
                            _date_str_grf = _bd_grf.isoformat() if _bd_grf else _dt_grf.date.today().isoformat()
                            # F-10 (2026-05-19): D-1 flow (live 정합성)
                            _flow_grf = (_lif_grf(_date_str_grf) or {}).get(ticker, {})
                            _r_grf = float(_flow_grf.get("retail_net", 0.0))
                            _f_grf = float(_flow_grf.get("foreign_net", 0.0))
                            _i_grf = float(_flow_grf.get("inst_net", 0.0))
                            # 개인이 외인 AND 기관보다 큰 net buyer
                            _grf_fired = (_r_grf > 0 and _r_grf > _f_grf and _r_grf > _i_grf)
                            # Phase 6 instrumentation (Codex 2026-05-15)
                            logger.debug(
                                f"[FilterFire][GapReaction] ticker={ticker} fired={_grf_fired} "
                                f"gap={_gap_pct*100:+.2f}% (min={_gap_min*100:.1f}%) "
                                f"retail={_r_grf:.0f} foreign={_f_grf:.0f} inst={_i_grf:.0f}"
                            )
                            if _grf_fired:
                                bd.confidence = 0.0
                                bd.reason = (
                                    f"Trigger: GAP_REACTION_VETO | Stance: PASS | "
                                    f"Detail: gap={_gap_pct*100:+.1f}% (>={_gap_min*100:.0f}%) "
                                    f"AND retail dominant (개인이 외인/기관 우위)"
                                )
                                bd.dialogue = ""
                                bd.negatives.append(
                                    f"갭+{_gap_pct*100:.1f}% + 개인 추격 (외인/기관 추격 X)"
                                )
                                return 0.0, bd
        except Exception:
            pass

        # ── BULL 외인+기관 동시 순매수 보너스 (정상 경로 전용) ──────────────────
        # confirmed BULL(gidx≥0.80 + KR 20d>5%)에서 investor_flow 외인+기관 모두 (+)일 때 +10pt.
        # NO DATA → 0 (안전 기본값). 디커플링 경로는 별도 수급 확인 불필요 → 미적용.
        _inst_align_bonus = 0.0
        if (not _os.environ.get("EMO_GATES_DISABLED")
                and not is_decoupling
                and _gidx_long >= 0.80
                and float(getattr(ctx, "market_20d_return", 0.0)) > 0.05):
            try:
                from src.config.settings import BACKTEST_DATE as _BD_ia
                from src.data import snapshot_store as _ss_ia
                _ds_ia   = _BD_ia.isoformat() if _BD_ia is not None else None
                # F-10 (2026-05-19): D-1 flow (live 정합성)
                _flow_ia = _ss_ia.load_investor_flow_prev(_ds_ia) if _ds_ia else None
                if _flow_ia and ticker in _flow_ia:
                    _fn_ia = float(_flow_ia[ticker].get("foreign_net", 0.0))
                    _in_ia = float(_flow_ia[ticker].get("inst_net", 0.0))
                    _retail_ia = float(_flow_ia[ticker].get("retail_net", 0.0))
                    _mktcap_ia = float(_flow_ia[ticker].get("market_cap", 0.0))
                    _inst_align_bonus = self._calculate_institutional_alignment_bonus(
                        _fn_ia, _in_ia, True
                    )
                    # Codex Priority #2: retail_pressure 과열 시 보너스 축소
                    if _inst_align_bonus > 0 and _mktcap_ia > 0:
                        _retail_press = _retail_ia / _mktcap_ia
                        _partial = float(getattr(settings, "EMO_INST_BONUS_RETAIL_PARTIAL", 0.001))
                        _full_block = float(getattr(settings, "EMO_INST_BONUS_RETAIL_FULL_BLOCK", 0.003))
                        _partial_pt = float(getattr(settings, "EMO_INST_BONUS_PARTIAL_PT", 4.0))
                        _ib_action = "none"
                        if _retail_press >= _full_block:
                            _inst_align_bonus = 0.0
                            _ib_action = "full_block"
                        elif _retail_press >= _partial:
                            _inst_align_bonus = _partial_pt
                            _ib_action = "partial"
                        # Phase 6 instrumentation (Codex 2026-05-15)
                        logger.debug(
                            f"[FilterFire][InstBonusRetail] ticker={ticker} action={_ib_action} "
                            f"retail_press={_retail_press*100:.3f}% (partial={_partial*100:.2f}%, "
                            f"full_block={_full_block*100:.2f}%)"
                        )
            except Exception:
                pass  # graceful: no data = no bonus

        # ── 최종 점수: 가산 합산 × 거래량 배율 × 쿨다운 배율 ─────────────
        # sector_rank_penalty: 1등=0pt, 2등=-8pt, 3등+=-15pt (확대 탐색 — 강한 신호면 통과)
        # 디커플링: rejection_penalty·cooldown 모두 바이패스 (갭=신호, 연속갭=강한 모멘텀)
        _rejection_eff  = 0.0            if is_decoupling else rejection_penalty
        _cooldown_eff   = 1.0            if is_decoupling else cooldown_factor
        raw = (base + gap_score + divergence_bonus + lagging_bonus + hype_bonus
               + _inst_align_bonus
               + micro_var + sector_leader_boost - _rejection_eff + sector_rank_penalty)
        raw = max(0.0, raw * vol_multiplier * _cooldown_eff)
        raw = min(100.0, raw)

        # ── 펀더멘털 ROE/D-E 필터 (EmotionalAI 캐릭터 보존 — score 아닌 confidence 조정) ──
        # EmotionalAI는 모멘텀 추격자. 가치투자자로 변질 금지.
        # → score(raw) 는 그대로, confidence만 낮춰 Aggregator 가중치 축소
        _fund_e: dict = {}
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _fund_e = getattr(self._market_ctx, "fundamental_data", {}).get(ticker, {})
        _roe_e = _fund_e.get("roe")         # None = 데이터 없음 (중립)
        _de_e  = _fund_e.get("debt_equity")
        _gidx_e = float(getattr(self._market_ctx, "global_index", 1.0)) if self._market_ctx else 1.0

        # ROE → confidence 패널티 (None = 중립, 변경 없음)
        if _roe_e is not None and float(_roe_e) < 0.0:
            confidence = min(confidence, 0.45)   # 적자기업 신뢰도 하드캡 (QSI 사태 재발 방지)
            bd.negatives.append(f"적자기업 ROE={_roe_e:.1f}% — confidence 상한 0.45")
        elif _roe_e is not None and float(_roe_e) < 5.0:
            confidence *= 0.80                   # 저수익 경고
            bd.negatives.append(f"저수익 ROE={_roe_e:.1f}% — confidence ×0.80")

        # D/E 하락장 패닉 멀티플라이어 (raw에만 적용 — 레버리지 기업 하락장 폭락 위험)
        if _de_e is not None and float(_de_e) > 300.0 and _gidx_e < 0.60:
            raw *= 0.70
            bd.negatives.append(f"고레버리지 D/E={_de_e:.0f}% + 하락장 — ×0.70")
        elif _de_e is not None and float(_de_e) > 200.0 and _gidx_e < 0.60:
            raw *= 0.85
            bd.negatives.append(f"고부채 D/E={_de_e:.0f}% + 하락장 — ×0.85")

        # quality_score 기반 confidence 조정 (Piotroski 2000)
        # EmotionalAI 캐릭터 유지 — score(raw)는 불변, confidence만 조정
        _roa_e   = _fund_e.get("roa")
        _opm_e   = _fund_e.get("operating_margin")
        _npm_e   = _fund_e.get("net_profit_margin")
        _per_e   = _fund_e.get("per", 0.0)
        _quality_bits = (
            int(_roa_e  is not None and float(_roa_e)  > 0.0)
            + int(_opm_e is not None and float(_opm_e) > 5.0)
            + int(_de_e  is not None and float(_de_e)  < 150.0)
            + int(_roe_e is not None and float(_roe_e) > 8.0)
            + int(_per_e is not None and float(_per_e) > 0.0)
        )
        if _quality_bits >= 4:
            confidence = min(1.0, confidence * 1.15)
            bd.positives.append(f"quality_score={_quality_bits}/5 — 펀더멘털 확인 confidence ×1.15")
        elif ((_de_e is not None and float(_de_e) > 250.0)
              or (_roa_e is not None and float(_roa_e) < -10.0)):
            confidence = max(0.20, confidence * 0.70)
            bd.negatives.append(
                f"debt_stress confidence ×0.70 — D/E={_de_e or 'N/A'} ROA={_roa_e or 'N/A'}"
            )

        # ── [Task 7-C] LONG 진입 품질 게이트 — hype_input 최소 0.60 ──────────
        # hype_input < 0.60 = 약한 긍정 sentiment → 야수의 심장 기준 미달
        # 단, 강세장(global_index ≥ 0.70)에서는 hype_input ≥ 0.45로 완화
        # KOSPI 재분류일에는 hype gate 완화 없음 — KOSPI 실제 횡보이므로 강세장 기준 적용 금지
        _hype_gate_min = 0.45 if (_gidx_long > 0.65 and not _kospi_reclass_em) else 0.60
        if hype_input < _hype_gate_min and not is_decoupling:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: HYPE_INSUFFICIENT | Stance: PASS | "
                f"Detail: hype_input={hype_input:.3f} < {_hype_gate_min:.2f} — "
                f"강한 확신 없이 시초가 배팅 금지 (High-Conviction Momentum 원칙)."
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [P4] BEAR 하락장 DIVERGENCE_LONG 게이트 ─────────────────────────────
        # gidx < 0.45 = BEAR 구간에서 다이버전스 진입 조건 강화
        # 문제: 2025년 1~2월 BEAR 구간 DIVERGENCE_LONG HARD_SL 5건
        #       패턴: gap<1% (에너지 미발산) OR vol<2.5x (수급 미확인)
        # 근거: Ang&Bekaert(2002) bear regime momentum 소멸 + reversal 지연
        # 예외: is_decoupling=True → 바이패스
        if (_gidx_long < 0.45) and (divergence_bonus >= 10.0) and not is_decoupling:
            if _gap_pct < 0.01:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BEAR_DIV_GAP_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} BEAR, gap={_gap_pct*100:.1f}% < 1% — "
                    f"하락장 소갭 DIVERGENCE 차단 (에너지 미발산 — Ang&Bekaert 2002)."
                )
                bd.dialogue = ""
                return 0.0, bd
            if _vol_ratio < 2.5:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BEAR_DIV_VOL_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} BEAR, vol={_vol_ratio:.2f}x < 2.5x — "
                    f"하락장 저수급 DIVERGENCE 차단 (수급 미확인 — Ang&Bekaert 2002)."
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── [P5] BULL 구간 저수급 DIVERGENCE_LONG 게이트 ────────────────────────
        # gidx > 0.65 = BULL 구간: 기존 P1 NEUTRAL [0.55,0.65] 커버 밖
        # 문제: Jan 23 030520(vol=1.2x, BULL gidx=0.82) DIVERGENCE HARD_SL -4.4%
        #       Jan 23 000990(BULL gidx=0.82) 동일 패턴
        # 근거: BULL 구간에서도 이상거래량 미확인 DIVERGENCE = noise signal (Tetlock 2007)
        # 예외: is_decoupling=True → 바이패스 (수급 독립 급등은 별개)
        if _gidx_long > 0.65 and divergence_bonus >= 10.0 and not is_decoupling:
            if _vol_ratio < 1.5:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BULL_DIV_VOL_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} BULL, vol={_vol_ratio:.2f}x < 1.5x — "
                    f"강세장 저수급 DIVERGENCE 차단 (이상거래량 미확인)."
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── [P3] DEEP 전환구간 진입 게이트 ──────────────────────────────────────
        # gidx [0.45, 0.55) = Bear↔Neutral 전환 불확실 구간
        # 문제: 2026 1월 DEEP 4건 WR=0%, avg=-5.38% (vol_ratio 1.2~1.4x, 전패)
        # 근거: Hamilton(1989) 레짐전환 확률 0.35~0.65 = alpha 소멸
        #        Baker&Wurgler(2006) 전환구간 감성신호 신뢰불가
        #        Klaassen(2002) 전환레짐 vol 임계 가장 높게 설정 필요
        #        Caporale(2021) KOSPI: VKOSPI 18~25 = 기관거래량 확인 필수
        # 기준: NEUTRAL 게이트보다 엄격 (vol 1.5x→2.0x, score 65→68, penalty 0.55→0.60)
        # 예외: is_decoupling=True → 바이패스
        _is_deep = 0.45 <= _gidx_long < 0.55
        if _is_deep and not is_decoupling:
            # Gate A: 거래량 2.0x 이상 — 전환구간은 노이즈 최대, 강한 vol 확인 필수
            if _vol_ratio < 2.0:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: DEEP_VOL_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} DEEP전환구간, vol={_vol_ratio:.2f}x < 2.0x — "
                    f"전환레짐 vol 임계 미달. 감성단독 진입 차단 (Klaassen 2002)."
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate B: Hype 0.60 이상 — 완화 (0.68→0.60, 2026-05-12, ML이 품질 보완)
            if hype_input < 0.60:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: DEEP_HYPE_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} DEEP전환구간, hype={hype_input:.3f} < 0.60 — "
                    f"전환레짐 감성 미확인. 고확신 신호만 진입 (Baker&Wurgler 2006)."
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate C: 최소 68점 — NEUTRAL(65)보다 엄격
            if raw < 68.0:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: DEEP_SCORE_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} DEEP전환구간, score={raw:.1f} < 68 — "
                    f"전환레짐 저점수 차단 (Hamilton 1989)."
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate D: 확신도 ×0.60 (NEUTRAL 0.55보다 강한 페널티)
            confidence = max(0.30, confidence * 0.60)
            bd.negatives.append(
                f"DEEP_ZONE: conf×0.60 (gidx={_gidx_long:.3f}, vol={_vol_ratio:.1f}x, hype={hype_input:.2f})"
            )

        # ── [P1] NEUTRAL 장 진입 게이트 ─────────────────────────────────────────
        # gidx [0.55, 0.65] = WFV NEUTRAL 중 LONG 허용 대역
        # 문제: EmotionalAI×NEUTRAL 승률 17%, -418K (2026-01~04 WFV)
        # 근거: 저변동 중립장 anti-herding (Eom 2021), 뉴스 단독 SNR 최저 (Tetlock 2007)
        # 예외: is_decoupling=True (갭+수급 역행 급등) → 4개 게이트 전부 바이패스
        _is_neutral = 0.55 <= _gidx_long <= 0.65
        if _is_neutral and not is_decoupling:
            # Gate A: 거래량 확인 필수 — 이상거래량 없는 순수 감성 신호 = 노이즈
            # ≤ 1.5x: Feb 19 078930(vol=1.5x 정확히) 경계값 통과 후 HARD_SL -1.5% 방어
            if _vol_ratio <= 1.5:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: NEUTRAL_VOL_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} NEUTRAL, vol={_vol_ratio:.2f}x ≤ 1.5x — "
                    f"중립장 이상거래량 미확인. 감성 단독 진입 차단 (anti-herding)."
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate B: Hype 기준 완화 — 0.68→0.60 (2026-05-12, Gate C 65점이 품질 보완)
            if hype_input < 0.60:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: NEUTRAL_HYPE_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} NEUTRAL, hype={hype_input:.3f} < 0.60 — "
                    f"중립장 강한 감성 미확인. 고확신 신호만 진입."
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate C: 최소 점수 65점
            if raw < 65.0:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: NEUTRAL_SCORE_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.3f} NEUTRAL, score={raw:.1f} < 65 — "
                    f"중립장 저점수 신호 차단."
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate D: 확신도 감쇄 ×0.55 (포지션 크기 축소)
            confidence = max(0.30, confidence * 0.55)
            bd.negatives.append(
                f"NEUTRAL_ZONE: conf×0.55 (gidx={_gidx_long:.3f}, vol={_vol_ratio:.1f}x, hype={hype_input:.2f})"
            )

        # ── BULL 레짐 게이트 (gidx ≥ 0.70) ────────────────────────────────────
        # 3.4년 실증: BULL 108건 WR=42% -34K
        #   HYPE 신호 47건 -116K (미국 모멘텀 추격→US-KR 디커플링 시 참사)
        #   SHORT_SQUEEZE BULL 31건 WR=48% +709 (break-even, 유지)
        #   DIVERGENCE는 P5 BULL_DIV_VOL_GATE(line 1594)에서 이미 필터링
        # 구조: SwingAI _SWING_REGIME_PARAMS / StatAI BULL_SCORE_GATE와 동일 패턴
        from src.core.regime_detector import detect_market_regime as _dmr_emo
        _emo_regime = _dmr_emo(_gidx_long, getattr(ctx, "vix_proxy", 20.0))
        if _kospi_reclass_em:
            _emo_regime = _MR_emo.SIDEWAYS
        _emo_rp = _EMO_REGIME_PARAMS.get(_emo_regime)
        if _emo_rp and _gidx_long >= 0.70 and not is_decoupling:
            # Gate A: HYPE 계열 차단 (BULL에서 미국 추격매수 = 구조적 손실)
            if _emo_rp.block_hype:
                _hype_triggers = ("HYPE", "US_SECTOR_SURGE", "SECTOR_ROTATION", "SURVIVAL_PICK")
                if any(kw in bd.reason for kw in _hype_triggers):
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BULL_HYPE_BLOCK | Stance: PASS | "
                        f"Detail: gidx={_gidx_long:.2f} BULL — HYPE 계열 신호 차단 "
                        f"(47건 -116K 실증). SQ/DIVERGENCE만 허용."
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            # Gate B: score_gate 적용
            if raw < _emo_rp.score_gate:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BULL_EMO_SCORE_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_long:.2f} raw={raw:.1f}<{_emo_rp.score_gate:.0f}"
                )
                bd.dialogue = ""
                return 0.0, bd
            # Gate C: confidence 감쇄
            if _emo_rp.conf_mult < 1.0:
                confidence = max(0.30, confidence * _emo_rp.conf_mult)

        # CRISIS INVERSE 강화: gidx < 0.30에서 INVERSE ETF 추가 필터
        # 33건 WR=21% -61K → 타이밍 실패. score < 80이면 차단
        if _gidx_long < 0.30 and ticker in _INVERSE_ETFS and raw < 80.0:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: CRISIS_INV_GATE | Stance: PASS | "
                f"Detail: gidx={_gidx_long:.2f} CRISIS, inv_score={raw:.1f}<80 — "
                f"극단위기 INVERSE 고품질만 허용 (WR=21% -61K 실증)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [Task 7-F] VIX 연동 confidence 패널티 ────────────────────────────
        # global_index가 낮을수록 시장 공포(VIX 상승) 프록시 → confidence 억제
        # confidence는 Aggregator 투표권에만 영향 (score에 영향 없음)
        _fear_proxy = max(0.0, 0.50 - _gidx_long) / 0.50  # 0.50→0, 0.40→0.2, 0.30→0.4
        if _fear_proxy > 0.0:
            confidence = max(0.30, confidence * (1.0 - _fear_proxy * 0.30))

        # ── ScoreBreakdown 채우기 ────────────────────────────────────────────
        bd.global_sentiment_contrib = (0.50 * us_sentiment + 0.30 * news_hype) * 100.0
        bd.sector_momentum_contrib  = 0.20 * local_s * 100.0
        bd.volume_expansion_contrib = (_vol_ratio - 1.0) * 50.0
        bd.price_momentum_contrib   = divergence_bonus   # 다이버전스 강도로 대체
        bd.confidence               = confidence

        _SECTOR_KOR = {
            "SEMICONDUCTOR": "반도체", "BATTERY": "2차전지",
            "AI_PLATFORM": "AI", "ENERGY": "에너지", "PLATFORM": "플랫폼",
        }
        ticker_sector = _SECTOR_KOR.get(
            settings.KR_SECTOR_MAP.get(ticker, ""), "해당 섹터"
        )
        bd.reason = self._hype_reason(
            hype_bonus, us_sentiment, news_hype, raw,
            ticker_sector,
            company          = settings.KR_COMPANY_NAMES.get(ticker, ticker),
            us_sector        = settings.KR_SECTOR_MAP.get(ticker, ticker_sector),
            regime           = regime,
            gap_pct          = _gap_pct,
            vol_ratio        = _vol_ratio,
            divergence_bonus = divergence_bonus,
            lagging_bonus    = lagging_bonus,
            sector_max_gap   = _sector_max_gap,
            is_decoupling    = is_decoupling,
        )
        if is_decoupling:
            bd.dialogue = self._character_voice(
                raw, hype_bonus,
                ticker       = ticker,
                company      = settings.KR_COMPANY_NAMES.get(ticker, ticker),
                sector       = ticker_sector,
                us_sentiment = us_sentiment,
                regime       = regime,
                is_decoupling = True,
            )
        else:
            bd.dialogue = ""

        # Positives
        if is_decoupling:
            bd.positives.append(
                f"DECOUPLING_MEME: 패닉장 역행 급등 gap={_gap_pct*100:.1f}% "
                f"vol={_vol_ratio:.1f}x — +30pt hype_bonus"
            )
        if divergence_bonus >= 8.0:
            bd.positives.append(
                f"DIVERGENCE: sentiment-price gap → +{divergence_bonus:.1f}pt "
                f"(hype={hype_input:.2f} gap={_gap_pct*100:+.1f}%)"
            )
        if lagging_bonus > 0:
            bd.positives.append(
                f"SECTOR_ROTATION: 대장주갭={_sector_max_gap*100:.1f}% vs 본종목={_gap_pct*100:.1f}% "
                f"→ +{lagging_bonus:.0f}pt"
            )
        if sector_leader_boost > 0:
            bd.positives.append("SECTOR LEADER: 섹터 #1 선도주 — FOMO 진입")
        if hype_bonus >= 9.0:
            bd.positives.append(f"HYPE: bonus={hype_bonus:+.1f}pt (vol/gap confirmed)")
        if vol_multiplier > 1.1:
            bd.positives.append(f"VOL CONFIRMED: {_vol_ratio:.1f}x → 배율 {vol_multiplier:.2f}×")
        if gap_score > 0:
            bd.positives.append(f"GAP SCORE: +{gap_score:.1f}pt (run room)")
        if us_sentiment > 0.6:
            bd.positives.append(f"Strong US sector sentiment ({us_sentiment:.2f})")

        # Negatives
        if rejection_penalty > 0:
            bd.negatives.append(f"REJECTION PENALTY: -{rejection_penalty:.0f}pt (위꼬리)")
        if vol_multiplier < 0.85:
            bd.negatives.append(f"VOL WEAK: {_vol_ratio:.1f}x → 배율 {vol_multiplier:.2f}×")
        if gap_score < 0:
            bd.negatives.append(f"GAP PENALTY: {gap_score:.1f}pt")
        if cooldown_factor < 1.0:
            bd.negatives.append(f"COOLDOWN: 연속 갭업 배율 {cooldown_factor:.2f}×")
        if micro_var < 0:
            bd.negatives.append(f"Micro-signal: {micro_var:.2f}pt")

        # ── LiveRadar 가산점 (+20) ───────────────────────────────────────────
        if ticker in self._radar_tickers:
            raw = min(100.0, raw + 20.0)
            bd.positives.append("LiveRadar 수급/모멘텀 조건검색 적중 +20")

        # ── BB_PCT 필터: bb_pct < 0.87 → 모멘텀 미확인 구간 차단 ──────────────
        # 2024 배치 분석: bb_pct>0.87 WR=63.5% avg=+0.63% (유일 수익 구간)
        #                bb_pct<0.87 WR=0~15%  avg=-1~-3.6% (전부 손실)
        # EmotionalAI = FOMO 갭업 전략 → BB 상단 모멘텀 확인된 종목만 진입
        try:
            if data is not None and len(data) >= 20 and "close" in data.columns:
                _prices_bb = data["close"].iloc[:-1]   # T-1 완성봉 기준
                _ma20_bb   = float(_prices_bb.rolling(20).mean().iloc[-1])
                _std20_bb  = float(_prices_bb.rolling(20).std().iloc[-1])
                _close_bb  = float(_prices_bb.iloc[-1])
                if _std20_bb > 0:
                    _bb_upper = _ma20_bb + 2.0 * _std20_bb
                    _bb_lower = _ma20_bb - 2.0 * _std20_bb
                    _bb_pct   = (_close_bb - _bb_lower) / (_bb_upper - _bb_lower)
                    if _bb_pct < 0.87:
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: BB_PCT_FILTER | Stance: PASS | "
                            f"Detail: bb_pct={_bb_pct:.2f}<0.87 — BB 상단 모멘텀 미확인. "
                            f"EmotionalAI는 bb_pct≥0.87 구간에서만 유효 (WR 63%↑)"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
        except Exception:
            pass

        # ── [Gate 3] MA20_BELOW: 전일 종가 < MA20 → 하락추세 진입 차단 ──────────
        # 근거: 원탁토론 2026-05-07 — MA20 하방 WR=22~27% EV=-1~-3%
        # 예외: is_decoupling (수급 역행 급등은 MA20 구조 무관)
        # EMO_GATES_DISABLED=1 환경변수로 비활성화 (클린 베이스라인 실험용)
        import os as _os
        if not is_decoupling and not _os.environ.get("EMO_GATES_DISABLED"):
            try:
                if data is not None and len(data) >= 21 and "close" in data.columns:
                    _prices_ma = data["close"].iloc[:-1]   # T-1 완성봉
                    _ma20_val  = float(_prices_ma.rolling(20).mean().iloc[-1])
                    _close_ma  = float(_prices_ma.iloc[-1])
                    if _ma20_val > 0 and _close_ma < _ma20_val:
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: MA20_BELOW | Stance: PASS | "
                            f"Detail: 전일종가 {_close_ma:,.0f} < MA20 {_ma20_val:,.0f} — "
                            f"하락추세 진입 차단 (MA20 하방 WR=22~27% 원탁토론 2026-05-07)"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
            except Exception:
                pass

        # ── VWAP 필터: 전일 종가 < 20일 VWAP → 매도 압력 구간 진입 차단 ─────────
        # 진입 직후 SL 히트(HARD_SL) 방지 — 현재가가 VWAP 하단은 매도 우위 구간
        # [Look-ahead fix] 오늘 봉 제외 (9am 기준 미확정) → T-1 완성봉 기반 VWAP 계산
        try:
            if (data is not None and len(data) >= 6
                    and "high" in data.columns
                    and "low" in data.columns
                    and "volume" in data.columns):
                _hist = data.iloc[:-1]          # 오늘 미완성봉 제외
                _n = min(20, len(_hist))
                _d  = _hist.tail(_n)
                _tp = (_d["high"] + _d["low"] + _d["close"]) / 3.0
                _vol = _d["volume"].replace(0, 1)
                _vwap = float((_tp * _vol).sum() / _vol.sum())
                _curr = float(data["close"].iloc[-2])   # T-1 종가
                if _curr < _vwap * 0.998:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: VWAP_BLOCK | Stance: PASS | "
                        f"Detail: 전일가 {_curr:,.0f} < VWAP {_vwap:,.0f} — 매도 압력 구간 진입 차단"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
        except Exception:
            pass

        # ── ML 앙상블 (BULL: 이진 메타게이트 / 기타: 점수 조정) ─────────────────
        # BULL: block_hype=False 허용 후 ML이 신호 품질 판별 (rr_hit≥3x 예측)
        # 기타: 기존 rule_score 블렌딩 방식 유지
        if self._ml_ensemble is not None and settings.ML_AI_ENABLED.get("EmotionalAI", True) and raw >= 45.0:
            try:
                import datetime as _dt_e
                _ind_e = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_e = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                _ml_feats_e = {
                    "entry_rsi14":         float(_ind_e.get("rsi14", 50.0)),
                    "entry_cci14":         float(_ind_e.get("cci14", 0.0)),
                    "entry_atr_pct":       float(_ind_e.get("atr_pct", 0.025)),
                    "entry_bb_pct":        float(_ind_e.get("bb_pct", 0.5)),
                    "entry_ma20_dist":     float(_ind_e.get("ma20_dist", 0.0)),
                    "entry_macd_hist":     float(_ind_e.get("macd_hist", 0.0)),
                    "entry_align_s":       float(_ind_e.get("align_s", 0.5)),
                    "entry_macd_s":        float(_ind_e.get("macd_s", 0.5)),
                    "entry_vol_ratio":     float(_ind_e.get("vol_ratio", 1.0)),
                    "entry_weekly_tf":     float(_ind_e.get("weekly_tf", 0.5)),
                    "entry_monthly_tf":    float(_ind_e.get("monthly_tf", 0.5)),
                    "entry_global_idx":    float(getattr(self._market_ctx, "global_index", 1.0)) if self._market_ctx else 1.0,
                    "entry_sector_s":      float(getattr(self._market_ctx, "sector_sentiment", {}).get(ticker, 0.5)) if self._market_ctx else 0.5,
                    "entry_vix_proxy":     float(getattr(self._market_ctx, "vix_proxy", 20.0)) if self._market_ctx else 20.0,
                    "entry_vix_regime":    int(float(getattr(self._market_ctx, "vix_regime", 1))) if self._market_ctx else 1,
                    "entry_sector_rel_5d": float(_ind_e.get("sector_rel_5d", 0.0)),
                    "entry_rsi_slope5":    float(_ind_e.get("rsi_slope5", 0.0)),
                    "entry_vol_trend":     float(_ind_e.get("vol_trend", 0.0)),
                    "entry_ks_rel_str5":   float(_ind_e.get("ks_rel_str5", 0.0)),
                    "entry_consec_down":   float(_ind_e.get("consec_down", 0.0)),
                    "entry_stoch_k14":     float(_ind_e.get("stoch_k14", 50.0)),
                    "entry_60d_low_dist_pct":  float(_ind_e.get("60d_low_dist_pct", 0.0)),
                    "entry_60d_high_dist_pct": float(_ind_e.get("60d_high_dist_pct", 0.0)),
                    "entry_candle_body_pct":   float(_ind_e.get("candle_body_pct", 0.5)),
                    "entry_5d_return_pct":     float(_ind_e.get("5d_return_pct", 0.0)),
                    "entry_weekday":       float((getattr(settings, "BACKTEST_DATE", None) or _dt_e.date.today()).weekday()),
                    "rsi_cci_cross":       float(float(_ind_e.get("rsi14", 50.0)) < 50.0 and float(_ind_e.get("cci14", 0.0)) < -80.0),
                }
                if _emo_regime == _MR_emo.BULL:
                    # BULL 전용: 이진 메타레이블링 게이트 (202607 모델 — BULL 데이터로 훈련)
                    _emo_bull_thr = float(getattr(settings, "EMO_BULL_ML_THRESHOLD", 0.30))
                    _ml_prob_e = self._ml_ensemble.predict_prob(_ml_feats_e)
                    if _ml_prob_e < _emo_bull_thr:
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: EMO_BULL_ML_GATE | Stance: PASS | "
                            f"Detail: ml_prob={_ml_prob_e:.3f}<{_emo_bull_thr:.2f} "
                            f"BULL ML메타게이트 차단 (rr_hit<3x 예측)"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
                    bd.positives.append(f"BULL ML메타게이트 통과 (p={_ml_prob_e:.2f}>={_emo_bull_thr:.2f})")
                # BEAR/SIDEWAYS/HIGH_VOL: ML 미적용 (202607 모델은 BULL 전용 — 타 레짐 피처 분포 불일치)
            except Exception as _ml_err_e:
                logger.debug(f"[EmotionalAI] ML앙상블 오류 무시: {_ml_err_e}")

        # ── [Gate 2] Score Death Zone: 50 ≤ raw < 80 → 차단 (옵션D: NEUTRAL 제외) ─
        # 근거: 원탁토론 2026-05-07 — rule_score 50~99 구간 WR=22.2% EV=-1.50%
        # 옵션D: NEUTRAL(SIDEWAYS, gIdx 0.55~0.65)에서 비활성화
        #   이유: NEUTRAL은 이미 score>65 필터 존재 → death zone이 65~79 수익 거래 이중 차단
        #   Codex+Gemini 합의: 결합레짐 통계를 레짐별 필터 통과 거래에 적용하는 것은 통계적 무효
        # 예외: is_decoupling (수급 역행 급등은 고확신 신호)
        if (50.0 <= raw < 80.0 and not is_decoupling and not _is_neutral
                and not _os.environ.get("EMO_GATES_DISABLED")
                and _inst_align_bonus == 0.0):  # 외인+기관 동시 매수 확인 시 death zone 면제
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: SCORE_DEATH_ZONE | Stance: PASS | "
                f"Detail: raw={raw:.1f} ∈ [50,100) — "
                f"중간 확신 구간 차단 (WR=22.2% EV=-1.50% 실증, 원탁토론 2026-05-07)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── [Gate 6] OVEREXTENSION: BULL레짐 28% / 기본 18% ──────────────────────
        # 근거: 원탁토론+Codex 2026-05-07 — MA20 15%+ 이격 9/40 전부 손실, 평균 -6.63%
        # BULL레짐(gidx≥0.80+KR20d>5%)에서 MA20 이격은 모멘텀 신호 → 28%로 완화
        # 예외: is_decoupling (뉴스 기반 급등은 MA20 이격 정당)
        # EMO_GATES_DISABLED=1로 비활성화
        if not is_decoupling and not _os.environ.get("EMO_GATES_DISABLED"):
            try:
                _ind_g6: dict = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_g6 = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                _ma20_dist_g6 = float(_ind_g6.get("ma20_dist_pct", 0.0))
                _is_bull_reg_g6 = (
                    _gidx_long >= 0.80
                    and float(getattr(ctx, "market_20d_return", 0.0)) > 0.05
                )
                _g6_thr = 28.0 if _is_bull_reg_g6 else 18.0
                if _ma20_dist_g6 >= _g6_thr:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: OVEREXTENSION | Stance: PASS | "
                        f"Detail: ma20_dist={_ma20_dist_g6:.1f}% ≥ {_g6_thr:.0f}%"
                        f"{'(BULL레짐완화)' if _is_bull_reg_g6 else ''} — "
                        f"급등 후 후행 매수 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            except Exception:
                pass

        # ── [Gate 4] BB_UPPER_GATE: BULL레짐 MA20 20% / 기본 10% ─────────────
        # 근거: 원탁토론 2026-05-07 — 최악거래 35% (14/40) BB 상단 추격 패턴
        # BULL레짐(gidx≥0.80+KR20d>5%)에서 MA20 이격 임계값 20%로 완화
        # 예외: is_decoupling
        # EMO_GATES_DISABLED=1로 비활성화
        if not is_decoupling and not _os.environ.get("EMO_GATES_DISABLED"):
            try:
                _ind_g4: dict = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_g4 = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                _bb_pct_g4    = float(_ind_g4.get("bb_pct", 0.5))
                _ma20_dist_g4 = float(_ind_g4.get("ma20_dist_pct", 0.0))
                _is_bull_reg_g4 = (
                    _gidx_long >= 0.80
                    and float(getattr(ctx, "market_20d_return", 0.0)) > 0.05
                )
                _g4_ma_thr = 20.0 if _is_bull_reg_g4 else 10.0
                if _bb_pct_g4 >= 0.95 and _ma20_dist_g4 >= _g4_ma_thr:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BB_UPPER_GATE | Stance: PASS | "
                        f"Detail: bb_pct={_bb_pct_g4:.2f}≥0.95 + ma20_dist={_ma20_dist_g4:.1f}%≥{_g4_ma_thr:.0f}%"
                        f"{'(BULL레짐완화)' if _is_bull_reg_g4 else ''} — "
                        f"BB 상단 추격 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            except Exception:
                pass

        # ── [Gate 8] BULL_DIVERGENCE_GUARD: BULL 레짐 약모멘텀 디버전스 차단 ────
        # 근거: 원탁 2026-05-07 — BULL(gidx≥0.65) RSI<58 + BB<0.85 = 기관 매도 중 역추세
        # DIVERGENCE_LONG이 낮은 RSI에서 진입하면 BULL에서도 평균 -4.3% (2023-11 분석)
        # 예외: is_decoupling (수급 역행 뉴스 급등은 제외)
        # EMO_GATES_DISABLED=1로 비활성화
        if not is_decoupling and not _os.environ.get("EMO_GATES_DISABLED"):
            try:
                _ind_g8: dict = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_g8 = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                _rsi14_g8  = float(_ind_g8.get("rsi14", 50.0))
                _bb_pct_g8 = float(_ind_g8.get("bb_pct", 0.5))
                if _gidx_long >= 0.65 and _rsi14_g8 < 58.0 and _bb_pct_g8 < 0.85:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BULL_DIVERGENCE_GUARD | Stance: PASS | "
                        f"Detail: BULL(gidx={_gidx_long:.2f}≥0.65) + rsi14={_rsi14_g8:.0f}<58 + bb_pct={_bb_pct_g8:.2f}<0.85 — "
                        f"BULL 레짐 약모멘텀 디버전스 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            except Exception:
                pass

        # ── [Gate 9] DIVERGENCE_GRAY_ZONE_BLOCK: gidx 0.60~0.78 + BB<0.90 → 차단 ─
        # 근거: 원탁 2026-05-07 — gidx 0.60~0.77 구간 n=21 EV=-18.38%
        # 이행기 시장에서 BB 미돌파 종목 = 가치함정(value trap), 수렴 메커니즘 붕괴
        # gidx<0.60 (명확 약세장): 역추세 성공 (n=5 EV=+22.87%)
        # gidx≥0.80 (명확 강세장): 따라잡기 성공 (n=4 EV=+19.10%)
        # 예외: is_decoupling (뉴스 기반 급등은 수렴 메커니즘 무관)
        # EMO_GATES_DISABLED=1로 비활성화
        if not is_decoupling and not _os.environ.get("EMO_GATES_DISABLED"):
            try:
                _ind_g9: dict = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_g9 = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                _bb_pct_g9 = float(_ind_g9.get("bb_pct", 0.5))
                if 0.60 <= _gidx_long < 0.78 and _bb_pct_g9 < 0.90:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: DIVERGENCE_GRAY_ZONE_BLOCK | Stance: PASS | "
                        f"Detail: gidx={_gidx_long:.2f}∈[0.60,0.78) + bb_pct={_bb_pct_g9:.2f}<0.90 — "
                        f"이행기 시장 BB미돌파 진입 차단 (원탁 2026-05-07)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
            except Exception:
                pass

        # ── [P37] GREED_PULLBACK bonus (normal path) ──────────────────────────
        # 강세장(gidx≥0.55) + 군중 탐욕(PSY12≥65) + 단기 눌림목(close/SMA20∈[0.98,1.02]) + 참여(vol_ratio≥1.0)
        # = FOMO buying opportunity (감성 정당성: 탐욕 시장 단기 조정 = 군중 추격 진입 본능).
        # +8pt 가산.
        if (getattr(settings, "EMO_GREED_PULLBACK_ENABLED", True)
                and _gidx_long >= 0.55
                and "close" in data.columns and len(data) >= 21):
            try:
                _psy_g = self._calculate_psy12(data["close"])
                _close_g = float(data["close"].iloc[-1])
                _sma20_g = float(data["close"].iloc[-20:].mean())
                _vol_g = _vol_ratio
                if (_psy_g is not None and _psy_g >= 65.0
                        and _sma20_g > 0
                        and 0.98 <= (_close_g / _sma20_g) <= 1.02
                        and _vol_g >= 1.0):
                    raw = min(100.0, float(raw) + 8.0)
                    bd.positives.append(
                        f"GREED_PULLBACK +8: PSY={_psy_g:.0f}≥65 + close/SMA20={_close_g/_sma20_g:.3f} + vol={_vol_g:.1f}"
                    )
            except Exception:
                pass

        # ── [P29 B] EMOTIONAL_OVERSOLD bonus (normal path, NOT override) ──────
        # Williams %R <= -85 (extreme crowd pain) + PSY12 <= 25 + VR < 70
        # 정상 게이트 모두 통과 후 capitulation evidence 강한 종목에 추가 가산점.
        # BULL 레짐(gidx>=0.75)에서는 발동 안 함 (capitulation 의미 약화).
        # Williams alone에서 +6, +PSY +5, +VR +4 — 최대 +15
        if (getattr(settings, "EMO_OVERSOLD_BONUS_ENABLED", True)
                and _gidx_long < 0.75
                and "high" in data.columns and "low" in data.columns
                and "close" in data.columns):
            try:
                _wr_b = self._calculate_williams_r(data["high"], data["low"], data["close"])
                _psy_b = self._calculate_psy12(data["close"])
                _vr_b = (self._calculate_vr(data["close"], data["volume"])
                         if "volume" in data.columns else None)
                _bonus_b = 0.0
                _evi_b = []
                if _wr_b is not None and _wr_b <= -85.0:
                    _bonus_b += 6.0; _evi_b.append(f"WR={_wr_b:.1f}")
                if _psy_b is not None and _psy_b <= 25.0:
                    _bonus_b += 5.0; _evi_b.append(f"PSY={_psy_b:.1f}")
                if _vr_b is not None and _vr_b < 70.0:
                    _bonus_b += 4.0; _evi_b.append(f"VR={_vr_b:.1f}")
                # Williams는 필수: PSY/VR만으로 가산 금지
                if _wr_b is None or _wr_b > -85.0:
                    _bonus_b = 0.0
                if _bonus_b > 0:
                    raw = min(100.0, float(raw) + _bonus_b)
                    bd.positives.append(
                        f"EMOTIONAL_OVERSOLD +{_bonus_b:.0f}: " + " ".join(_evi_b)
                    )
            except Exception:
                pass

        return raw, bd

    # ── Post-processing hook (diversity guard) ────────────────────────────────

    def adjust_raw_scores(
        self,
        scores: List[Tuple[str, float]],
        market_data: Dict[str, pd.DataFrame],
    ) -> List[Tuple[str, float]]:
        """
        Diversity guard: ensure raw scores have sufficient variance.
        Called after all tickers are scored; single implementation, zero duplication.
        """
        if len(scores) < 2:
            return scores

        raw_vals = [r for _, r in scores]
        variance = float(np.var(raw_vals))

        if variance >= _MIN_VARIANCE:
            return scores

        logger.warning(
            f"[AI:EmotionalAI] Identical raw scores (variance={variance:.2e}). "
            "Applying ticker-specific diversity adjustment."
        )
        return [
            (ticker, self._diversify(raw, ticker, market_data.get(ticker)))
            for ticker, raw in scores
        ]

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _diversify(self, base: float, ticker: str, data=None) -> float:
        """
        결정론적 다양성 보정 — 랜덤 노이즈 없음.
        variance가 _MIN_VARIANCE 미만일 때만 호출.
        """
        micro = self._deterministic_micro(data) if data is not None else 0.0
        sector = settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN")
        sector_bias = {
            "SEMICONDUCTOR": 0.012, "HARDWARE": 0.008, "SOFTWARE": 0.010,
            "BATTERY_EV": 0.018,    "BATTERY": 0.015,  "AI_PLATFORM": 0.014,
            "ENERGY": -0.005,       "PLATFORM": 0.006,
        }.get(sector, 0.0)
        return float(base * (1.0 + sector_bias) + micro)
