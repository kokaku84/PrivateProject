"""
StatisticalAI — Mean-Reversion Specialist (Redesigned).

Persona: THE QUANT. Cold, probability-driven. Never chases. Waits for
statistically valid pullback / oversold setups before entering.

Scoring Formula — Pure Mean-Reversion & Pullback (native 0-100):
──────────────────────────────────────────────────────────────────
Four bounded signals combined as a weighted sum × 100:

  pullback_s  — MA20 Pullback quality                    weight 0.30
      = clip(1 - |dist_MA20| / 0.05, 0, 1)
      Peak (1.0) when close is at MA20 (±0% gap).
      Zero when price is >5% away from MA20 in either direction.
      This rewards the "healthy pullback into rising 20-day average."

  bb_s        — Bollinger Band Lower touch/breach         weight 0.30
      bb_lower = MA20 - 2 × std20
      = clip((MA20 - close) / (2 × std20), 0, 1)
      Zero when close = MA20 (top of band range).
      1.0 when close ≤ bb_lower (extreme oversold — 2σ below MA20).
      This rewards SHORT-TERM OVERSOLD extremes.

  rsi_s       — RSI-14 oversold signal                    weight 0.20
      = clip((60 - RSI14) / 60, 0, 1)
      1.0 at RSI=0 (maximum oversold), 0 at RSI=60, negative for RSI>60.
      Peaks near RSI=30 band which is the StatisticalAI sweet spot.

  vol_s       — Volume z-score (liquidity confirmation)   weight 0.20
      = clip((z + 3) / 6, 0, 1)
      Volume surge confirms institutional accumulation.

  raw = (0.30×pullback + 0.30×bb + 0.20×rsi + 0.20×vol) × 100

Minimum data requirement: 25 bars (was 5) — needed for BB/RSI-14 computation.

Interpretation of raw scores:
  ≥75 : Strong pullback/oversold setup — high conviction entry
  55-74: Valid setup forming — moderate confidence entry
  <45 : No setup detected — StatisticalAI stands down

Fallback (unit tests, no context):
    Uses only pullback + bb signals (no volume z-score).
"""

import numpy as np
import pandas as pd
from typing import List, Optional, Tuple, TYPE_CHECKING
from src.core.base_strategy import StrategyAgent
from src.core.score_breakdown import ScoreBreakdown
from src.core.drama_engine import DramaEngine
from src.utils.logger import logger
from src.config import settings

if TYPE_CHECKING:
    from src.core.base_strategy import Signal
    from src.core.global_context import GlobalMarketContext

# ── Constants ─────────────────────────────────────────────────────────────────
_MIN_BARS       = 25    # need 25 bars for BB (MA20 + std20) + RSI-14 buffer
_MA_LONG        = 20    # MA20 — primary mean-reversion anchor
_BB_STD_MULT    = 2.0   # Bollinger Band = MA ± 2σ
_RSI_PERIOD     = 14    # RSI lookback (standard)
_PULLBACK_BAND  = 0.05  # ±5% around MA20 = "in the zone"

from src.config.settings import US_TRACKING_ETFS as _US_TRACKING_ETFS
from src.config.settings import INVERSE_ETFS as _INVERSE_ETFS


class StatisticalAI(StrategyAgent):
    """
    Probability-driven mean-reversion specialist.
    Scores highest when a stock has pulled back to its MA20 or is oversold
    at the Bollinger Band lower bound, confirmed by RSI-14 near 30.
    """

    SCORE_BOUNDS = (0.0, 100.0)

    def __init__(self):
        super().__init__("StatisticalAI")
        self.drama_engine    = DramaEngine("StatisticalAI")
        self._radar_tickers: set = set()    # LiveRadar 가산점 대상 종목
        self._cooldown_tickers: set = set() # T-1 EOD 매도 종목 → 당일 재진입 금지
        try:
            from src.ml.model_registry import ModelRegistry
            self._ml_ensemble = ModelRegistry.load_latest("StatisticalAI")
        except Exception:
            self._ml_ensemble = None

    def set_radar_tickers(self, tickers: set) -> None:
        """AFTERNOON LiveRadar 결과 주입 — 해당 티커 채점 시 +20점 가산."""
        self._radar_tickers = set(tickers)
        logger.debug(f"[StatisticalAI] 레이더 {len(self._radar_tickers)}종목 주입")

    def set_cooldown(self, tickers: set) -> None:
        """T-1 EOD 매도 종목 주입 — 당일 재진입 금지."""
        self._cooldown_tickers = set(tickers)
        if tickers:
            logger.debug(f"[StatisticalAI] 쿨다운 {len(tickers)}종목 설정: {tickers}")

    # ── Core signal computations ───────────────────────────────────────────────

    @staticmethod
    def _rsi(prices: pd.Series, period: int = _RSI_PERIOD) -> float:
        """Wilder RSI — returns [0, 100]. Falls back to 50 if data is insufficient."""
        delta = prices.diff().dropna()
        if len(delta) < period:
            return 50.0
        gains  = delta.clip(lower=0).tail(period)
        losses = (-delta.clip(upper=0)).tail(period)
        avg_gain = float(gains.mean())
        avg_loss = float(losses.mean())
        if avg_loss < 1e-10:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def _pullback_signal(close: float, ma20: float) -> float:
        """
        MA20 Pullback quality — [0, 1].

        Formula: clip(1 - |dist_MA20| / 0.05, 0, 1)
          dist_MA20 = (close - MA20) / MA20

        Peak (1.0) when close is exactly at MA20.
        Decays linearly to 0 when price is ±5% away from MA20.
        Works for both upside pullback (healthy) and slight breach (potential entry).
        """
        if ma20 <= 0:
            return 0.0
        dist = abs(close - ma20) / ma20
        return float(max(0.0, min(1.0, 1.0 - dist / _PULLBACK_BAND)))

    @staticmethod
    def _bb_signal(close: float, ma20: float, std20: float) -> float:
        """
        Bollinger Band lower touch/breach — [0, 1].

        Formula: clip((MA20 - close) / (2 × std20), 0, 1)
          bb_lower = MA20 - 2 × std20

        0.0 when close = MA20 (at band midline).
        0.5 when close = MA20 - std20 (halfway to lower band).
        1.0 when close ≤ bb_lower = MA20 - 2×std20 (at/below lower band → extreme oversold).
        """
        if std20 < 1e-6 or ma20 <= 0:
            return 0.0
        return float(max(0.0, min(1.0, (ma20 - close) / (2.0 * std20))))

    @staticmethod
    def _rsi_oversold_signal(rsi14: float) -> float:
        """
        RSI-14 oversold signal — [0, 1].

        Formula: clip((60 - RSI14) / 60, 0, 1)
          1.0 at RSI=0 (maximum panic)
          0.5 at RSI=30 (classic oversold threshold)
          0.0 at RSI=60 (neutral/overbought boundary)
        """
        return float(max(0.0, min(1.0, (60.0 - rsi14) / 60.0)))

    @staticmethod
    def _vol_signal(vols: pd.Series) -> float:
        """Volume z-score clipped to [0, 1]. Measures abnormal trading activity."""
        v_mean = vols.mean()
        v_std  = vols.std() + 1e-6
        z      = (float(vols.iloc[-1]) - v_mean) / v_std
        return float(max(0.0, min(1.0, (z + 3.0) / 6.0)))

    # ── Bear Market Leader Mode ────────────────────────────────────────────────

    # Module-level KOSPI cache: {date_str: kospi_chg_pct}
    # Shared across instances to avoid repeated yfinance calls per ticker.
    _kospi_cache: dict = {}

    def _score_bear_market_leader(
        self,
        ticker: str,
        data: pd.DataFrame,
        global_index: float,
    ) -> Tuple[float, "ScoreBreakdown"]:
        """
        Bear Market Leader Mode — activated when global_index < 0.35.

        평균회귀 신호가 무의미한 폭락장에서 오히려 강한 종목(상대강도 상위)을 추적.
        StatisticalAI 캐릭터: "폭락장에서도 살아남는 통계적 이상값을 포착한다."

        Score formula:
          rs_base  (0-60): change_pct × 2, capped 60   — 하락장 상대강도
          VCP      (+15): std_5d < std_20d × 0.65       — 변동성 수축 패턴
          vol_surge(+15): volume z-score > 1.5σ         — 기관 매집 신호
          near_limit(+10): change_pct ≥ 25%             — 상한가 근접 관성
          at_limit  (+20): change_pct ≥ 29%             — 상한가 돌파 관성 (replaces near)

        Backtest (BACKTEST_DATE is not None):
          RS proxy = change_pct > 0  (^KS11 데이터 불필요)
        Live (BACKTEST_DATE is None):
          RS = stock change_pct > KOSPI ^KS11 당일 등락률

        Confidence = 0.50 (기본 신뢰도 절반) → position sizer 반사이즈 배분.
        """
        from src.config.settings import BACKTEST_DATE as _BD
        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)

        price_col = "close" if "close" in data.columns else "price"
        if price_col not in data.columns or len(data) < 2:
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: BEAR_LEADER_SKIP | Stance: PASS | "
                "Detail: Insufficient data for bear market leader scoring"
            )
            bd.dialogue = ""
            return 0.0, bd

        prices = data[price_col].astype(float).dropna()
        if len(prices) < 2:
            bd.confidence = 0.0
            bd.reason = "Trigger: BEAR_LEADER_SKIP | Stance: PASS | Detail: No prev_close"
            bd.dialogue = ""
            return 0.0, bd

        close      = float(prices.iloc[-1])
        prev_close = float(prices.iloc[-2])
        if prev_close <= 0:
            bd.confidence = 0.0
            bd.reason = "Trigger: BEAR_LEADER_SKIP | Stance: PASS | Detail: Invalid prev_close"
            bd.dialogue = ""
            return 0.0, bd

        change_pct = (close - prev_close) / prev_close * 100.0

        # ── RSI 과열 차단: RSI>85 진입 금지 ──────────────────────────────────────
        # v3 DB 분석: BEAR_LEADER 최악 거래 87.5%가 RSI>85 진입 (030520 -11.33%, 189330 -20.87%)
        # 상한가 근접(change_pct≥25%)에서 RSI>85 = gap-and-trap 위험 극대화
        try:
            _rsi_bl = self._rsi(prices)
            if _rsi_bl > 85.0:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BEAR_LEADER_RSI_GATE | Stance: PASS | "
                    f"Detail: RSI={_rsi_bl:.0f} > 85 — gap-and-trap 차단"
                )
                bd.dialogue = ""
                return 0.0, bd
        except Exception:
            pass

        # ── Relative Strength check — ^KS11 yfinance (백테스트·라이브 공통) ────
        # yfinance는 과거 특정 날짜 ^KS11 일봉을 지원 → 프록시 불필요.
        # 백테스트: end=BACKTEST_DATE+1d 로 해당 날짜까지만 조회 (look-ahead 차단).
        # 라이브:   period="5d" 최근 데이터 조회.
        # 공통 캐시: {date_str: kospi_chg_pct} — 티커 루프 내 1회만 fetch.
        import datetime as _dt
        date_str = _BD.isoformat() if _BD is not None else _dt.date.today().isoformat()

        if date_str not in StatisticalAI._kospi_cache:
            from src.data import snapshot_store as _ss_stat
            # ① 스냅샷 우선 로드 (배치 백테스트 2회차부터 yfinance 생략)
            # [Look-ahead fix] T-1 KOSPI 등락률 사용 (오늘 종가 미확정)
            # iloc[-1]=오늘(BD), iloc[-2]=BD-1, iloc[-3]=BD-2 → T-1 변화율
            _cached_df = _ss_stat.load_ohlcv(date_str, "^KS11")
            if _cached_df is not None and len(_cached_df) >= 3:
                _c0 = float(_cached_df["close"].iloc[-3].item())
                _c1 = float(_cached_df["close"].iloc[-2].item())
                StatisticalAI._kospi_cache[date_str] = (_c1 - _c0) / _c0 * 100.0
            else:
                # ② 미저장 시 yfinance fetch → 스냅샷 저장 (다음 실행부터 재사용)
                try:
                    import yfinance as _yf
                    if _BD is not None:
                        _start = (_BD - _dt.timedelta(days=10)).isoformat()
                        _end   = (_BD + _dt.timedelta(days=1)).isoformat()
                        _ks = _yf.download(
                            "^KS11", start=_start, end=_end,
                            interval="1d", progress=False,
                        )
                    else:
                        _ks = _yf.download(
                            "^KS11", period="5d",
                            interval="1d", progress=False,
                        )
                    # [Look-ahead fix] T-1 KOSPI 등락률 사용
                    if _ks is not None and not _ks.empty and len(_ks) >= 3:
                        _c0 = float(_ks["Close"].iloc[-3].item())
                        _c1 = float(_ks["Close"].iloc[-2].item())
                        StatisticalAI._kospi_cache[date_str] = (_c1 - _c0) / _c0 * 100.0
                        # MultiIndex 컬럼 flatten 후 저장
                        import pandas as _pd_ks
                        if isinstance(_ks.columns, _pd_ks.MultiIndex):
                            _ks_save = _ks.copy()
                            _ks_save.columns = [c[0].lower() for c in _ks_save.columns]
                        else:
                            _ks_save = _ks.rename(columns=str.lower)
                        _ss_stat.save_ohlcv(date_str, "^KS11", _ks_save)
                    else:
                        StatisticalAI._kospi_cache[date_str] = 0.0
                except Exception:
                    StatisticalAI._kospi_cache[date_str] = 0.0

        kospi_chg = StatisticalAI._kospi_cache[date_str]
        is_rs     = change_pct > kospi_chg

        if not is_rs:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: BEAR_LEADER_WEAK_RS | Stance: PASS | "
                f"Detail: No RS (chg={change_pct:+.1f}% ≤ KOSPI={kospi_chg:+.1f}%)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── RS base score (0-60) ─────────────────────────────────────────────
        rs_base = float(min(60.0, max(0.0, change_pct * 2.0)))
        score   = rs_base

        # ── VCP: Volatility Contraction Pattern ──────────────────────────────
        vcp_bonus = 0.0
        std_5d = std_20d = None
        try:
            if len(prices) >= 20:
                std_5d  = float(prices.iloc[-5:].std())
                std_20d = float(prices.iloc[-20:].std())
                if std_20d > 0 and std_5d < std_20d * 0.65:
                    vcp_bonus = 15.0
        except Exception:
            pass
        score += vcp_bonus

        # ── Volume surge (+15) ───────────────────────────────────────────────
        # DEEP 구간(gidx 0.45-0.55): z > 2.0σ 요건 강화
        # 근거: Frazzini, Israel & Moskowitz (2018) — 단기 반전은 TC에 가장 민감.
        #       DEEP 구간 51% WR → 거래비용 감안 시 마진 부족. 고확신 진입만 허용.
        #       Chakraborty & Kearns (2011) — 충분한 유동성(거래량) 없으면 평균회귀 불보장.
        _vol_z_threshold = 2.0 if 0.45 <= global_index < 0.55 else 1.5
        vol_bonus = 0.0
        vol_z     = 0.0
        if "volume" in data.columns:
            try:
                vol_s  = data["volume"].astype(float)
                v_mean = float(vol_s.mean())
                v_std  = float(vol_s.std()) + 1e-6
                vol_z  = (float(vol_s.iloc[-1]) - v_mean) / v_std
                if vol_z > _vol_z_threshold:
                    vol_bonus = 15.0
            except Exception:
                pass
        score += vol_bonus

        # ── 상한가 proximity ─────────────────────────────────────────────────
        limit_bonus = 0.0
        if change_pct >= 29.0:
            limit_bonus = 20.0   # 상한가 진입 (replaces near bonus)
        elif change_pct >= 25.0:
            limit_bonus = 10.0   # 상한가 근접
        score += limit_bonus
        score  = float(min(100.0, score))

        # ── Confidence: 절반 적용 → position sizer 반사이즈 배분 ─────────────
        conf_boost = min(0.15, (vcp_bonus / 15.0) * 0.08 + (vol_bonus / 15.0) * 0.07)
        bd.confidence = 0.50 + conf_boost

        # ── Trigger label ────────────────────────────────────────────────────
        if change_pct >= 29.0:
            trigger = "AT_LIMIT"
        elif change_pct >= 25.0:
            trigger = "NEAR_LIMIT"
        else:
            trigger = "RS_LEADER"

        bonus_parts = []
        if vcp_bonus:   bonus_parts.append("VCP+15")
        if vol_bonus:   bonus_parts.append("VolSurge+15")
        if limit_bonus: bonus_parts.append(f"Limit+{int(limit_bonus)}")
        bonus_str = (" " + " ".join(bonus_parts)) if bonus_parts else ""

        bd.reason = (
            f"Trigger: BEAR_LEADER_{trigger} | Stance: BUY | "
            f"Detail: global_idx={global_index:.2f} 하락장 RS 강자 | "
            f"chg={change_pct:+.1f}% rs_base={rs_base:.0f}{bonus_str} | Size: 50%"
        )
        bd.dialogue = ""

        # ── ScoreBreakdown component mapping ─────────────────────────────────
        bd.price_momentum_contrib   = rs_base        # RS 기반 모멘텀
        bd.global_sentiment_contrib = limit_bonus    # 상한가 관성
        bd.volume_expansion_contrib = vol_bonus      # 거래량 급증
        bd.sector_momentum_contrib  = vcp_bonus      # VCP 변동성 수축

        # ── Positives / Negatives ─────────────────────────────────────────────
        bd.positives.append(f"하락장 RS 강자: {change_pct:+.1f}% (KOSPI 대비 우세)")
        if vcp_bonus and std_5d is not None and std_20d is not None:
            bd.positives.append(
                f"VCP 변동성 수축 (std5={std_5d:.1f} < std20×0.65={std_20d*0.65:.1f})"
            )
        if vol_bonus:
            bd.positives.append(f"거래량 급증 (z={vol_z:+.1f}σ) — 기관 매집 추정")
        if limit_bonus >= 20:
            bd.positives.append(f"상한가 진입 ({change_pct:+.1f}%) — 상한가 관성 추적")
        elif limit_bonus:
            bd.positives.append(f"상한가 근접 ({change_pct:+.1f}%) — 관성 기대")
        bd.negatives.append(
            f"하락장 전략 — 리스크 절반 적용 (conf={bd.confidence:.2f}, Size: 50%)"
        )

        logger.info(
            f"[StatisticalAI] BEAR_LEADER {ticker} — "
            f"global_idx={global_index:.2f} chg={change_pct:+.1f}% "
            f"score={score:.0f} "
            f"(rs={rs_base:.0f}+vcp={vcp_bonus:.0f}+vol={vol_bonus:.0f}+lim={limit_bonus:.0f})"
        )
        return score, bd

    # ── Scoring entry points ───────────────────────────────────────────────────

    def calculate_score(self, ticker: str, data: pd.DataFrame) -> float:
        """Fast path — returns raw score [0, 100] without breakdown record."""
        if data is None or (hasattr(data, "empty") and data.empty):
            return 0.0
        if not str(ticker).isdigit() or ticker in _US_TRACKING_ETFS:
            return 0.0
        prices = data["close"] if "close" in data.columns else data.get("price", pd.Series())
        if isinstance(prices, pd.DataFrame):
            prices = prices.iloc[:, 0]
        if len(prices) < _MIN_BARS:
            return 0.0

        ma20  = float(prices.rolling(_MA_LONG).mean().iloc[-1])
        std20 = float(prices.rolling(_MA_LONG).std().iloc[-1])
        close = float(prices.iloc[-1])

        p_s   = self._pullback_signal(close, ma20)
        bb_s  = self._bb_signal(close, ma20, std20)
        rsi14 = self._rsi(prices)
        rsi_s = self._rsi_oversold_signal(rsi14)
        vol_s = self._vol_signal(data["volume"]) if "volume" in data.columns else 0.5

        price_action_s = max(p_s, bb_s)
        return float((0.60 * price_action_s + 0.20 * rsi_s + 0.20 * vol_s) * 100.0)

    def score_with_breakdown(self, ticker: str, data: pd.DataFrame) -> Tuple[float, ScoreBreakdown]:
        """
        Full scoring with explainability record.

        Returns (raw_score [0-100], ScoreBreakdown) with signals:
          pullback_s  — MA20 proximity score
          bb_s        — Bollinger Band lower breach score
          rsi_s       — RSI-14 oversold score
          vol_s       — Volume confirmation score
        """
        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)

        # ── Guard Clause: 데이터 없음 → 즉시 0점 (상장폐지/데이터 누락) ─────────
        if data is None or (hasattr(data, "empty") and data.empty):
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: DATA_MISSING | Stance: PASS | "
                "Detail: Chart data unavailable (Halted/Delisted)"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── 보유 포지션 쿨다운: 이미 들고 있는 종목 재매수 금지 ─────────────────
        if ticker in self._cooldown_tickers:
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: ALREADY_IN_PORTFOLIO | Stance: PASS | "
                "Detail: Currently holding position, pyramids disabled"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── 떨어지는 칼날 서킷 브레이커 → Bear Market Leader Mode ────────────────
        # [P7-A] BEAR_LEADER 임계값 0.55→0.65: Faber(2010) MA200 추세필터
        # gidx 0.55~0.65 전환구간에서 MA20 평균회귀 알파 소멸 (Giner&Zakamulin 2023)
        # 해당 구간 MA20_NEARBY는 하락추세 내 반등 노이즈를 손절로 수렴시킴
        # 인버스 ETF는 EmotionalAI 전담 → 여기서 제외
        _gidx_stat = getattr(getattr(self, "_market_ctx", None), "global_index", 1.0)
        # KOSPI 재분류: 미국 BULL(gidx≥0.68)이지만 KOSPI 20일 횡보(±3%) → SIDEWAYS처럼 강화
        _mctx_s = getattr(self, "_market_ctx", None)
        _market_20d_stat = getattr(_mctx_s, "market_20d_return", None)
        from src.config import settings as _sett_st
        _kospi_en_st  = getattr(_sett_st, "SWING_KOSPI_REGIME_ENABLED", True)
        _kospi_thr_st = float(getattr(_sett_st, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
        _kospi_reclass_stat = (
            _kospi_en_st and _market_20d_stat is not None
            and _gidx_stat >= 0.68
            and -_kospi_thr_st < _market_20d_stat < _kospi_thr_st
        )
        if _gidx_stat < 0.65 and ticker not in _INVERSE_ETFS:
            return self._score_bear_market_leader(ticker, data, _gidx_stat)
        # ─────────────────────────────────────────────────────────────────────────────

        # ── 인버스ETF 완전 차단 (StatisticalAI 평균회귀 ≠ 인버스ETF) ─────────────
        # 백테스트 검증: 2026 26건 WR=31%, 합산 -15.47%p — 구조적 손실
        # 근거 1: Cheng & Madhavan (2009) — 인버스ETF는 경로의존 옵션 내포.
        #          하락추세에서 평균회귀 불가 (volatility decay 가속)
        # 근거 2: Compounding Effects (arXiv:2504.20116, 2025) — 추세 구간에서
        #          인버스ETF는 모멘텀 구조. 볼린저/MA 평균회귀는 방향이 틀림.
        # 근거 3: CLAUDE.md 설계 원칙 — 인버스ETF는 EmotionalAI 전담.
        if ticker in _INVERSE_ETFS:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: STAT_INVERSE_BLOCKED | Stance: PASS | "
                f"Detail: {ticker} 인버스ETF — StatisticalAI 평균회귀 부적합 "
                f"(추세구조·경로의존. WR=31% backtest. EmotionalAI 전담)"
            )
            bd.dialogue = ""
            return 0.0, bd
        # ─────────────────────────────────────────────────────────────────────────────

        # ── Data preparation ─────────────────────────────────────────────────
        if ticker in _US_TRACKING_ETFS:
            bd.confidence = 0.0
            bd.reason     = "SKIP — US-tracking ETF (KRX technical signals inapplicable)"
            bd.dialogue   = ""
            return 0.0, bd

        price_col = "close" if "close" in data.columns else "price"
        if price_col not in data.columns or len(data) < _MIN_BARS:
            bd.negatives.append(f"Insufficient data (need ≥{_MIN_BARS} bars for BB/RSI-14)")
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: DATA_MISSING | Stance: PASS | "
                f"Detail: Chart data unavailable (Halted/Delisted)"
            )
            bd.dialogue   = ""
            return 0.0, bd

        prices = data[price_col].astype(float).dropna()
        close  = float(prices.iloc[-1])
        ma20   = float(prices.rolling(_MA_LONG).mean().iloc[-1])
        std20  = float(prices.rolling(_MA_LONG).std().iloc[-1])
        bb_lower = ma20 - _BB_STD_MULT * std20
        bb_upper = ma20 + _BB_STD_MULT * std20

        from src.config import settings as _sett_st2

        # ── P2: 연속하락 차단 — consec_down≥1 WR=5-20% (vs =0 WR 65-71%) ─────
        if getattr(_sett_st2, "STAT_CONSEC_DOWN_GATE_ENABLED", True) and len(prices) >= 2:
            _consec_st = 0
            for _ci in range(1, min(4, len(prices))):
                if float(prices.iloc[-_ci]) < float(prices.iloc[-_ci - 1]):
                    _consec_st += 1
                else:
                    break
            if _consec_st >= 1:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: CONSEC_DOWN_BLOCK | Stance: PASS | "
                    f"Detail: 연속하락={_consec_st}일 — 평균회귀 신뢰도 없음 "
                    f"(v4 4개년 consec≥1 WR 5-20%)"
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── P2: change_pct < 4% 차단 — 모멘텀 미확인 진입 WR=20-47% ──────────
        if getattr(_sett_st2, "STAT_CHANGE_PCT_GATE_ENABLED", True) and len(prices) >= 2:
            _chg_st = (float(prices.iloc[-1]) - float(prices.iloc[-2])) / max(float(prices.iloc[-2]), 1.0) * 100.0
            _min_chg = float(getattr(_sett_st2, "STAT_CHANGE_PCT_MIN", 4.0))
            if _chg_st < _min_chg:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: CHANGE_PCT_GATE | Stance: PASS | "
                    f"Detail: change_pct={_chg_st:.1f}% < {_min_chg:.0f}% — "
                    f"모멘텀 미확인 (v4 4개년 WR 20-47%)"
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── MA20 기울기 필터 (평균회귀 전제 조건) ────────────────────────────────
        # MA20이 5일간 -0.2% 이상 하락 중 = 볼린저 밴드 자체가 아래로 이동
        # → 하단 터치는 "반등 기회"가 아닌 "하락 연속" 신호 (Bollinger 2001)
        # 0.55 < global_index < 0.80 구간에서만 적용 (강세장/완전붕괴는 제외)
        if 0.55 < _gidx_stat < 0.80 and len(prices) >= 25:
            try:
                _ma20_now  = float(prices.rolling(_MA_LONG).mean().iloc[-1])
                _ma20_5ago = float(prices.rolling(_MA_LONG).mean().iloc[-6])
                if _ma20_5ago > 0:
                    _ma20_slope = (_ma20_now - _ma20_5ago) / _ma20_5ago  # 5일 변화율
                    if _ma20_slope < -0.002:   # -0.2% 이상 하락 기울기
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: MA20_DECLINING | Stance: PASS | "
                            f"Detail: MA20 기울기={_ma20_slope*100:.2f}%/5d < -0.2% "
                            f"— 하락하는 MA20에서 평균회귀 금지"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
            except Exception:
                pass
        # ─────────────────────────────────────────────────────────────────────

        # ── Four signals ─────────────────────────────────────────────────────
        p_s   = self._pullback_signal(close, ma20)
        bb_s  = self._bb_signal(close, ma20, std20)
        # 공유 캐시 RSI (중복 계산 방지), 없으면 독립 계산 fallback
        _ind_cache_s: dict = {}
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _ind_cache_s = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
        rsi14 = float(_ind_cache_s["rsi14"]) if "rsi14" in _ind_cache_s else self._rsi(prices)
        rsi_s = self._rsi_oversold_signal(rsi14)
        vol_s = self._vol_signal(data["volume"]) if "volume" in data.columns else 0.5

        # CCI 과매도 신호: CCI < -100 = 과매도 매수 신호 (0~1)
        _cci_val = float(_ind_cache_s.get("cci14", 0.0))
        _cci_s   = float(max(0.0, min(1.0, (-_cci_val - 100.0) / 100.0)))

        # [Fix1] 강세장(gidx≥0.65)+RSI>55: 상승 중인 종목의 MA20 pullback은 추세 노이즈.
        # BB 하단 신호(bb_s)만 유효한 평균회귀 기회. RSI≤55 또는 약세장은 기존 로직 유지.
        # KOSPI 재분류 시: 실질 횡보 → pullback 유효 (BB 전용화 불필요)
        if _gidx_stat >= 0.65 and rsi14 > 55.0 and not _kospi_reclass_stat:
            price_action_s = bb_s          # pullback_s 무효화 — 극단 과낙폭만 진입
        else:
            price_action_s = max(p_s, bb_s)

        # ── BULL 가드 — 옵션 B(Stage2)/C(Wyckoff) 기각, 환경변수 제거 ───
        raw = (0.45 * price_action_s + 0.15 * rsi_s + 0.15 * vol_s + 0.25 * _cci_s) * 100.0

        # ── 하락 추세 차단 필터 (0.45 ≤ global_index ≤ 0.60) ─────────────────
        # MA5 < MA20 × 0.995 → 단기 역배열 = 하락 추세 확정
        # 이때 볼린저 하단 매수는 "반등"이 아닌 "추가 하락 진입" 위험 높음
        # 거래량 급증(vol_z > 1.5) 동반 시 공황 매도 가능성 → 감쇄 완화
        # 임계값 0.35~0.55 → 0.45~0.60: BearLeader가 <0.45 처리하므로 중복 제거
        # MA gap 0.98 → 0.995: 0.5% 역배열만으로도 약세 추세 충분 (기존 2%는 너무 관대)
        if 0.45 <= _gidx_stat <= 0.60 and len(prices) >= 20:
            try:
                _ma5_stat  = float(prices.iloc[-5:].mean())
                _ma20_stat = float(prices.iloc[-20:].mean())
                if _ma5_stat < _ma20_stat * 0.995:   # 0.5% 이상 역배열
                    _vol_surge = False
                    if "volume" in data.columns and len(data) >= 6:
                        _v_now  = float(data["volume"].iloc[-1])
                        _v_avg5 = float(data["volume"].iloc[-6:-1].mean())
                        _vol_surge = _v_avg5 > 0 and _v_now / _v_avg5 >= 1.5
                    _dampen = 0.6 if _vol_surge else 0.4  # 공황 매도 시 덜 감쇄
                    raw = raw * _dampen
                    if raw < 30.0:
                        bd.confidence = 0.0
                        bd.reason = (
                            f"Trigger: DOWNTREND_BLOCKED | Stance: PASS | "
                            f"Detail: MA5({_ma5_stat:.0f}) < MA20({_ma20_stat:.0f})×0.98 "
                            f"— 하락 추세 중 평균회귀 차단 "
                            f"(global_idx={_gidx_stat:.2f}, vol_surge={_vol_surge})"
                        )
                        bd.dialogue = ""
                        return 0.0, bd
                    bd.negatives.append(
                        f"하락 추세 감쇄 {int(_dampen*100)}%: MA5({_ma5_stat:.0f}) < MA20({_ma20_stat:.0f})"
                    )
            except Exception:
                pass

        # ── 펀더멘털 게이트: PER / 품질 복합 점수 / 배당 앵커 ──────────────────
        _fund_s: dict = {}
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _fund_s = getattr(self._market_ctx, "fundamental_data", {}).get(ticker, {})
        _per_s  = float(_fund_s.get("per", 0.0))
        _div_s  = float(_fund_s.get("dividend_yield", 0.0))

        # Step 1: PER 게이트 (기존 동작 유지)
        if _per_s > 40.0:
            raw *= 0.5

        # Step 2: 품질 복합 점수 — ROE 데이터 있을 때만 적용 (None=중립)
        if _fund_s.get("roe") is not None:
            from src.data.fundamental_cache import extended_fundamental_score as _qscore
            _q = _qscore(_fund_s)
            if _q < 0.30:
                raw = min(100.0, raw * 0.70)   # 저품질 ×0.70
            elif _q < 0.45:
                raw = min(100.0, raw * 0.85)   # 보통 ×0.85
            elif _q >= 0.60:
                raw = min(100.0, raw * 1.15)   # 고품질 ×1.15

            # 밸류업 보너스 (한국 Value-up 프로그램 2024~): 저PBR + 품질 → 제도적 프리미엄
            # Piotroski(2000) + 밸류업 정책 테일윈드 조합
            _pbr_s = float(_fund_s.get("pbr", 0.0))
            if _pbr_s > 0.0 and _pbr_s < 1.0 and _q >= 0.45:
                raw = min(100.0, raw + 8.0)
                bd.positives.append(
                    f"밸류업 보너스 +8: PBR={_pbr_s:.2f}<1.0 + quality={_q:.2f}≥0.45 "
                    f"— Value-up 정책 수혜 후보"
                )

            # P2: Piotroski quality_score ≥ 4/4 → 최고품질 평균회귀 +12점 보너스
            # 4개 재무 기준: ROA>0, D/E<150%, ROE>8%, EPS>0(PER>0)
            # 근거: Piotroski(2000) F-Score — 재무 우량 기업의 저가 매수 후 수익 지속성 증명
            _de_s  = _fund_s.get("debt_equity")
            _roa_s = _fund_s.get("roa")
            _piotroski_s = (
                int(_roa_s is not None and float(_roa_s) > 0.0)
                + int(_de_s  is not None and float(_de_s) < 150.0)
                + int(float(_fund_s.get("roe") or 0) > 8.0)
                + int(float(_fund_s.get("per") or 0) > 0)
            )
            if _piotroski_s >= 4:
                raw = min(100.0, raw + 12.0)
                bd.positives.append(
                    f"Piotroski 최고품질 +12: {_piotroski_s}/4 기준 충족 "
                    f"(ROA>0+D/E<150%+ROE>8%+EPS>0) — 평균회귀 지속성 최상위"
                )
            elif _piotroski_s >= 3:
                bd.positives.append(f"Piotroski 우량 {_piotroski_s}/4 — 재무 건전")

            # debt_stress 패널티 (Asness 2013 QMJ): 고부채·고손실 → 평균회귀 실패 위험
            if ((_de_s is not None and float(_de_s) > 250.0)
                    or (_roa_s is not None and float(_roa_s) < -10.0)):
                raw = min(100.0, raw * 0.60)
                bd.negatives.append(
                    f"debt_stress ×0.60 — D/E={_de_s or 'N/A'} ROA={_roa_s or 'N/A'} "
                    f"(평균회귀 실패 위험)"
                )

        # Step 3: 배당 앵커 — 하락장 바닥 지지 (pykrx DIV 즉시 활용)
        # 배당수익률 3% 이상 종목은 하락장에서 가격 하방 지지 → 평균회귀 타겟 적합
        _global_idx = float(getattr(self._market_ctx, "global_index", 1.0)) if self._market_ctx else 1.0
        if _div_s > 3.0 and _global_idx < 0.60:
            _div_bonus = min(8.0, (_div_s - 3.0) * 2.0)  # 3%→+0, 5%→+4, 7%→+8
            raw = min(100.0, raw + _div_bonus)

        # ── Derive human-readable metrics ─────────────────────────────────────
        dist_ma20_pct = (close - ma20) / (ma20 + 1e-6) * 100.0   # % away from MA20
        bb_pct_from_lower = (close - bb_lower) / (bb_lower + 1e-6) * 100.0  # % above BB lower
        vol_z = float(
            (data["volume"].iloc[-1] - data["volume"].mean()) / (data["volume"].std() + 1e-6)
        ) if "volume" in data.columns else 0.0

        # ── BULL score_gate + 시장 급락 브레스 오버라이드 ─────────────────
        # 근거: 3.4년 ���증 — BULL(gidx≥0.70) 443건 WR=26.9% -694K
        # 그러나 수익 119건(+348K)은 "시장 전체 급락 후 V반등" 이벤트에 집중
        # 구분법: market_5d_return(KOSPI 5일 수익률)
        #   - 시장 급락(-2% 이하): 다수 종목 동시 과매도 → gate 완화(60)
        #   - 시장 정상/상승: 개별 종목 약세 → gate 강화(75)
        if _gidx_stat >= 0.70 and not _kospi_reclass_stat:
            _mkt_5d_bg = float(
                getattr(self._market_ctx, "market_5d_return", 0.0)
                if self._market_ctx else 0.0
            )
            _bull_gate = 60.0 if _mkt_5d_bg < -0.02 else 75.0
            if raw < _bull_gate:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BULL_SCORE_GATE | Stance: PASS | "
                    f"Detail: gidx={_gidx_stat:.2f} raw={raw:.1f}<{_bull_gate:.0f} "
                    f"mkt5d={_mkt_5d_bg*100:+.1f}% — "
                    f"{'시장급락→완화' if _mkt_5d_bg < -0.02 else '개별약세→차단'}"
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── Confidence ────────────────────────────────────────────────────────
        # max(p_s, bb_s): 배타적 패턴 중 강한 쪽 반영
        bd.confidence = min(1.0,
            price_action_s * 0.60 + rsi_s * 0.20 + vol_s * 0.10 + 0.10
        )

        # ── ScoreBreakdown components ─────────────────────────────────────────
        bd.price_momentum_contrib   = p_s             * 0.60 * 100.0   # MA20 pullback (dominant)
        bd.global_sentiment_contrib = bb_s            * 0.60 * 100.0   # BB lower signal (dominant)
        bd.volume_expansion_contrib = vol_s           * 0.20 * 100.0   # volume
        bd.sector_momentum_contrib  = rsi_s           * 0.20 * 100.0   # RSI oversold

        # ── Reason (broadcast storytelling) ───────────────────────────────────
        _cci_tag = f" | CCI: {_cci_val:.0f}" if _cci_val != 0.0 else ""
        _per_tag = f" | PER: {_per_s:.1f}(고평가50%)" if _per_s > 40.0 else (f" | DIV: {_div_s:.1f}%(앵커)" if _div_s > 3.0 else "")
        if _cci_s >= 0.5 and _cci_val < -150:
            bd.reason = (
                f"Trigger: CCI_EXTREME_OVERSOLD | CCI: {_cci_val:.0f} | RSI: {rsi14:.0f} "
                f"| MA20_Dist: {dist_ma20_pct:+.1f}%{_per_tag} | Stance: MEAN_REVERSION"
            )
        elif bb_s >= 0.80 and rsi14 < 35:
            # [REMOVED] BOLLINGER_LOWER_BREAK — 3개년 실증으로 삭제 (2026-04-23)
            # 근거: 2023 -182K(86건 WR16%), 2024 -147K(93건 WR17%), 2025 -43K(53건 WR24%)
            #       3년 합계 -372,903원. WR 16~24%는 랜덤(50%)보다 훨씬 열악.
            # 구조적 결함: gidx≥0.65(강세장)에서 BB 하단 이탈 = 추세 약세 확정 신호.
            #   한국 시장에서 BB 하단 이탈은 "반등 기회"가 아닌 "하락 추세 가속" 신호.
            #   평균회귀 전제(range-bound) 자체가 추세장에서 성립하지 않음.
            # 보완 가능성: vol_surge≥3x + sector_rel_str > 0 조합으로 이론상 개선 가능하나
            #   표본 수 부족(최대 93건 중 조건 충족 5건 미만) → ML 학습 후 재평가 필요.
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: BB_LOWER_BREAK_BLOCKED | BB_S: {bb_s:.2f} | RSI: {rsi14:.0f} "
                f"| Stance: PASS | Detail: 3yr WR=16~24% -373K — 추세장 하락 확정 신호"
            )
            bd.dialogue = ""
            return 0.0, bd
        elif p_s >= 0.70 and rsi14 < 45:
            bd.reason = (
                f"Trigger: MA20_PULLBACK | P_S: {p_s:.2f} | RSI: {rsi14:.0f} "
                f"| MA20_Dist: {dist_ma20_pct:+.1f}%{_cci_tag}{_per_tag} | Stance: REENTRY"
            )
        elif bb_s >= 0.50:
            # [REMOVED] BOLLINGER_LOWER_APPROACH — 3개년 실증으로 삭제 (2026-04-23)
            # 근거: 2023 -169K(165건 WR24%), 2024 -233K(151건 WR18%), 2025 -174K(122건 WR18%)
            #       3년 합계 -575,657원. 3개년 최대 손실 신호.
            # 구조적 결함: BB 하단 "접근" 시점은 이미 매수 신호 없음. BB 상단~하단 사이의
            #   무신호 구간에서 진입하는 것 — 방향성 없는 가격에 베팅.
            # 보완 가능성: 조건 자체가 너무 약함(bb_s≥0.50). BB 하단 "이탈"(bb_s≥0.80)도
            #   손실인데 "접근"이 수익일 수 없음. 논리적 개선 불가 → 완전 제거.
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: BB_LOWER_APPROACH_BLOCKED | BB_S: {bb_s:.2f} | RSI: {rsi14:.0f} "
                f"| Stance: PASS | Detail: 3yr WR=18~24% -576K — 방향성 없는 구간 진입"
            )
            bd.dialogue = ""
            return 0.0, bd
        elif p_s >= 0.50:
            # [REMOVED] MA20_NEARBY — 3개년 실증으로 삭제 (2026-04-23)
            # 근거: 2023 -54K(389건 WR38%), 2024 -305K(349건 WR26%), 2025 -215K(337건 WR30%)
            #       3년 합계 -574,358원. 거래량 최다(1,075건) + 손실 최대 조합.
            # 구조적 결함: p_s≥0.50 = MA20 대비 2~8% 하단이면 무조건 진입. 조건이 너무 약해
            #   강세장에서 약세 종목(MA20 하향 이탈 = 추세 전환 초기)을 무차별 매수.
            # 보완 가능성: inst_ratio>0.55 + vol_ratio 감소(공황 아님) + RSI>40 추가 시
            #   개념적으로 유효. 그러나 이는 이미 MA20_PULLBACK(p_s≥0.70+RSI<45)과
            #   중복되며, 더 약한 버전. ML 학습 후 inst_ratio 연동으로 재설계 예정.
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: MA20_NEARBY_BLOCKED | P_S: {p_s:.2f} | RSI: {rsi14:.0f} "
                f"| Stance: PASS | Detail: 3yr WR=26~38% -574K — 조건 미달 진입 차단"
            )
            bd.dialogue = ""
            return 0.0, bd
        else:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: NO_SETUP | P_S: {p_s:.2f} | BB_S: {bb_s:.2f} | RSI: {rsi14:.0f} "
                f"| MA20_Dist: {dist_ma20_pct:+.1f}%{_cci_tag}{_per_tag} | Stance: PASS"
            )
            bd.dialogue = ""
            return 0.0, bd   # 진입 셋업 없음 — StatisticalAI 자체 차단

        bd.dialogue = ""

        # ── Positives / Negatives ─────────────────────────────────────────────
        if p_s >= 0.70:
            bd.positives.append(f"MA20 pullback zone (이격 {dist_ma20_pct:+.1f}%)")
        if bb_s >= 0.80:
            bd.positives.append(f"볼린저 하단 이탈 — 극단적 과낙폭 (BB lower breach)")
        elif bb_s >= 0.50:
            bd.positives.append(f"볼린저 하단 접근 중 ({bb_pct_from_lower:+.1f}% above lower)")
        if rsi14 < 35:
            bd.positives.append(f"RSI-14 극도 과매도 ({rsi14:.0f})")
        elif rsi14 < 45:
            bd.positives.append(f"RSI-14 과매도 구간 ({rsi14:.0f})")
        if vol_s >= 0.65:
            bd.positives.append(f"비정상 거래량 포착 (z={vol_z:+.1f}σ)")

        if p_s < 0.20:
            bd.negatives.append(f"MA20 이격 과대 ({dist_ma20_pct:+.1f}%) — 진입 불량")
        if bb_s < 0.10:
            bd.negatives.append("볼린저 밴드 상단 근처 — 과매수 구간")
        if rsi14 > 65:
            bd.negatives.append(f"RSI-14 과매수 ({rsi14:.0f}) — 평균회귀 불리")
        if vol_s < 0.30:
            bd.negatives.append("거래량 소멸 — 유동성 부재")
        if _cci_s >= 0.5:
            bd.positives.append(f"CCI 극단 과매도 ({_cci_val:.0f} < -150) — 반등 기대")
        elif _cci_s > 0.0:
            bd.positives.append(f"CCI 과매도 ({_cci_val:.0f} < -100) — 평균회귀 신호")
        elif _cci_val > 100.0:
            bd.negatives.append(f"CCI 과매수 ({_cci_val:.0f}) — 평균회귀 불리")
        if _per_s > 40.0:
            bd.negatives.append(f"고평가 PER={_per_s:.1f}>40 — 진입 억제 50%")
        if _div_s > 3.0 and _global_idx < 0.60:
            bd.positives.append(f"배당수익률 {_div_s:.1f}% — 하락장 하방 지지 앵커")

        # ── LiveRadar 가산점 (+20) ─────────────────────────────────────────────
        if ticker in self._radar_tickers:
            raw = min(100.0, raw + 20.0)
            bd.positives.append("📊 LiveRadar 눌림목/과낙폭 조건검색 적중 +20")

        # ── P2: rule_score 상한선 — 60+ 역선택 트랩 차단 (ML 블렌딩 전에 적용) ─────
        # 근거: golden zone=40~60(WR 77-84%), 60+=WR 21.2%(2024) — 고스코어일수록 역방향 압력
        # ML 블렌딩 후에 적용하면 ML이 올린 blended_score가 게이트에 걸려 우량 신호 소실.
        from src.config import settings as _sett_st3
        if getattr(_sett_st3, "STAT_RULE_SCORE_UPPER_GATE_ENABLED", True):
            _score_max = float(getattr(_sett_st3, "STAT_RULE_SCORE_MAX", 60.0))
            if raw >= _score_max:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: RULE_SCORE_UPPER_TRAP | Stance: PASS | "
                    f"Detail: rule_score={raw:.1f} >= {_score_max:.0f} — "
                    f"역선택 트랩 (v4 4개년 60+ WR=21.2%)"
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── ML Meta-labeling 이진 게이트 ─────────────────────────────────────
        # Score blending(±6점)은 TOP5 경쟁(5~8점 차)을 뒤집지 못함 → 효과 제로.
        # Meta-labeling: ML이 "할지/말지"만 결정, rule_score는 수정 안 함.
        # 근거: Lopez de Prado (2018) Advances in Financial ML, AUC=0.61 분석.
        if self._ml_ensemble is not None and settings.ML_AI_ENABLED.get("StatisticalAI", True) and raw >= 45.0:
            try:
                import datetime as _dt
                # ── Derived features (previously missing → defaulted to 0.0) ──────
                _bb_pct_ml   = float(_ind_cache_s.get("bb_pct", 0.5))
                _rsi_inv_ml  = 100.0 - rsi14
                _bb_over_ml  = max(0.0, 1.0 - _bb_pct_ml)
                # consec_down: consecutive down closes immediately before today
                _cd_ml = 0
                if len(prices) >= 2:
                    for _ci in range(len(prices) - 1, max(len(prices) - 11, 0), -1):
                        if float(prices.iloc[_ci]) < float(prices.iloc[_ci - 1]):
                            _cd_ml += 1
                        else:
                            break
                _cd_ml     = min(_cd_ml, 10)
                _cd_pos_ml = float(max(0, _cd_ml))
                _stat_ovs_ml = (
                    0.4 * (_rsi_inv_ml / 100.0)
                    + 0.3 * _bb_over_ml
                    + 0.3 * min(_cd_pos_ml, 5.0) / 5.0
                )
                # rsi_slope5: (RSI today - RSI 5d ago) / 5
                _rsi_s5_ml = 0.0
                if len(prices) >= 21:
                    try:
                        _rsi_s5_ml = (rsi14 - float(self._rsi(prices.iloc[:-5]))) / 5.0
                    except Exception:
                        pass
                # vol_trend: 5d avg / 20d avg volume
                _vol_tr_ml = 1.0
                if "volume" in data.columns and len(data) >= 21:
                    try:
                        _v5  = float(data["volume"].iloc[-5:].mean())
                        _v20 = float(data["volume"].iloc[-20:].mean())
                        if _v20 > 0:
                            _vol_tr_ml = _v5 / _v20
                    except Exception:
                        pass
                # ks_rel_str5: ticker 5d return - KOSPI 5d return
                _ks_ml = 0.0
                if len(prices) >= 6:
                    try:
                        _t5d = (float(prices.iloc[-1]) / float(prices.iloc[-6]) - 1.0) * 100.0
                        _m5d = float(getattr(self._market_ctx, "market_5d_return", 0.0) if self._market_ctx else 0.0)
                        _ks_ml = _t5d - _m5d
                    except Exception:
                        pass
                _wk_rsi_ml = float(_ind_cache_s.get("weekly_rsi", 50.0))
                # Fundamental-derived (safe when fundamental data absent)
                _eps_y_ml  = (1.0 / _per_s) if _per_s > 0.0 else 0.0
                _de_ml     = _fund_s.get("debt_equity")
                _roa_ml    = _fund_s.get("roa")
                _qual_ml   = float(
                    int(_roa_ml is not None and float(_roa_ml) > 0.0)
                    + int(_de_ml is not None and float(_de_ml) < 150.0)
                    + int(float(_fund_s.get("roe") or 0) > 8.0)
                    + int(_per_s > 0.0)
                )
                _dstress_ml = float(
                    (_de_ml is not None and float(_de_ml) > 250.0)
                    or (_roa_ml is not None and float(_roa_ml) < -10.0)
                )
                # Loop H: 60d high dist, candle body, 5d return
                _60d_high_dist_ml = 0.0
                _candle_body_ml   = 0.5
                _5d_ret_ml        = 0.0
                if len(data) >= 2:
                    try:
                        _c = data["close"].values
                        _60d_mx = float(data["high"].values.max()) if "high" in data.columns else float(data["close"].values.max())
                        if _60d_mx != 0:
                            _60d_high_dist_ml = float((_c[-1] / _60d_mx - 1.0) * 100.0)
                        if len(_c) >= 6 and _c[-6] != 0:
                            _5d_ret_ml = float((_c[-1] / _c[-6] - 1.0) * 100.0)
                        if all(col in data.columns for col in ("open", "high", "low", "close")):
                            _o = float(data["open"].values[-1])
                            _h = float(data["high"].values[-1])
                            _l = float(data["low"].values[-1])
                            _cl = float(_c[-1])
                            _rng = _h - _l
                            if _rng > 0:
                                _candle_body_ml = float(abs(_cl - _o) / _rng)
                    except Exception: pass
                # Loop D: Stochastic %K (14d) and 60-day low distance
                _stoch_k14_ml = 50.0
                _60d_low_dist_ml = 0.0
                if len(data) >= 14:
                    try:
                        _l14 = float(data["low"].iloc[-14:].min()) if "low" in data.columns else float(prices.iloc[-14:].min())
                        _h14 = float(data["high"].iloc[-14:].max()) if "high" in data.columns else float(prices.iloc[-14:].max())
                        _cl = float(prices.iloc[-1])
                        if _h14 > _l14:
                            _stoch_k14_ml = float((_cl - _l14) / (_h14 - _l14) * 100.0)
                    except Exception: pass
                if len(data) >= 2:
                    try:
                        _low_col = data["low"] if "low" in data.columns else data["close"]
                        _min60 = float(_low_col.values.min())
                        _cl = float(prices.iloc[-1])
                        if _min60 > 0:
                            _60d_low_dist_ml = float((_cl / _min60 - 1.0) * 100.0)
                    except Exception: pass
                _ml_features = {
                    "entry_rsi14":         rsi14,
                    "entry_cci14":         _cci_val,
                    "entry_atr_pct":       float(_ind_cache_s.get("atr_pct", 0.025)),
                    "entry_bb_pct":        _bb_pct_ml,
                    "entry_ma20_dist":     float(_ind_cache_s.get("ma20_dist", 0.0)),
                    "entry_macd_hist":     float(_ind_cache_s.get("macd_hist", 0.0)),
                    "entry_align_s":       float(_ind_cache_s.get("align_s", 0.5)),
                    "entry_macd_s":        float(_ind_cache_s.get("macd_s", 0.5)),
                    "entry_vol_ratio":     float(_ind_cache_s.get("vol_ratio", 1.0)),
                    "entry_weekly_tf":     float(_ind_cache_s.get("weekly_tf", 0.5)),
                    "entry_monthly_tf":    float(_ind_cache_s.get("monthly_tf", 0.5)),
                    "entry_global_idx":    _gidx_stat,
                    "entry_sector_s":      float(getattr(self._market_ctx, "sector_sentiment", {}).get(ticker, 0.5) if self._market_ctx else 0.5),
                    "entry_vix_proxy":     float(getattr(self._market_ctx, "vix_proxy", 20.0) if self._market_ctx else 20.0),
                    "entry_vix_regime":    int(float(getattr(self._market_ctx, "vix_regime", 1) if self._market_ctx else 1)),
                    "entry_sector_rel_5d": 0.0,
                    "entry_weekday":       float((getattr(settings, "BACKTEST_DATE", None) or _dt.date.today()).weekday()),
                    "rsi_cci_cross":       float(rsi14 < 50.0 and _cci_val < -80.0),
                    # Previously missing — were defaulting to 0.0 in predict_prob
                    "entry_rsi_slope5":    _rsi_s5_ml,
                    "entry_vol_trend":     _vol_tr_ml,
                    "entry_ks_rel_str5":   _ks_ml,
                    "entry_consec_down":   float(_cd_ml),
                    "entry_weekly_rsi":    _wk_rsi_ml,
                    "eps_yield":           _eps_y_ml,
                    "quality_score":       _qual_ml,
                    "debt_stress_flag":    _dstress_ml,
                    "entry_rsi_inv":       _rsi_inv_ml,
                    "entry_bb_oversold":   _bb_over_ml,
                    "entry_consec_down_pos": _cd_pos_ml,
                    "stat_oversold_score": _stat_ovs_ml,
                    # Loop D 추가 피처 (2026-05-11)
                    "entry_stoch_k14":        _stoch_k14_ml,
                    "entry_60d_low_dist_pct": _60d_low_dist_ml,
                    # Loop H 추가 피처 (2026-05-11)
                    "entry_60d_high_dist_pct": _60d_high_dist_ml,
                    "entry_candle_body_pct":   _candle_body_ml,
                    "entry_5d_return_pct":     _5d_ret_ml,
                }
                _ml_prob = self._ml_ensemble.predict_prob(_ml_features)
                # 레짐별 ML 임계값 분기 (Codex Priority #2, 2026-05-15)
                _regime_enabled = getattr(settings, "STAT_ML_REGIME_THRESHOLD_ENABLED", True)
                if _regime_enabled and self._market_ctx is not None:
                    _vix = float(getattr(self._market_ctx, "vix_proxy", 20.0))
                    _market_20d_st = getattr(self._market_ctx, "market_20d_return", None)
                    _gidx_st = float(getattr(self._market_ctx, "global_index", 0.5))
                    _is_risk_off = (
                        _vix > 25.0
                        or (_market_20d_st is not None and _market_20d_st < -0.05)
                    )
                    if _is_risk_off:
                        _ml_threshold = float(
                            getattr(settings, "STAT_ML_THRESHOLD_RISK_OFF", 0.55)
                        )
                    elif _gidx_st > 0.65:
                        _ml_threshold = float(
                            getattr(settings, "STAT_ML_THRESHOLD_RISK_ON", 0.36)
                        )
                    else:
                        _ml_threshold = float(
                            getattr(settings, "STAT_ML_THRESHOLD_NEUTRAL", 0.42)
                        )
                else:
                    _ml_threshold = float(getattr(settings, "STAT_ML_META_THRESHOLD", 0.55))
                if _ml_prob < _ml_threshold:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: ML_META_GATE | Stance: PASS | "
                        f"Detail: ml_prob={_ml_prob:.3f} < threshold={_ml_threshold:.2f}"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                bd.positives.append(f"ML메타게이트 통과 (p={_ml_prob:.2f}≥{_ml_threshold:.2f})")
            except Exception as _ml_err:
                logger.debug(f"[StatisticalAI] ML메타게이트 오류 무시: {_ml_err}")

        return float(raw), bd

    # ── Character voice ────────────────────────────────────────────────────────

    @staticmethod
    def _character_voice(score: float, rsi14: float, p_s: float, bb_s: float) -> str:
        """StatisticalAI 캐릭터 목소리 — 냉정한 확률 기반 분석."""
        if score >= 75 and (bb_s >= 0.70 or rsi14 < 35):
            return (
                f"볼린저 하단 이탈 + RSI-14={rsi14:.0f}. "
                f"통계적으로 완벽한 바닥권 줍기 찬스. "
                f"기대값 강한 양수 — 기계적 역발상 풀 사이징 진입."
            )
        if score >= 60 and p_s >= 0.60:
            return (
                f"MA20 눌림목 진입 (RSI-14={rsi14:.0f}). "
                f"확률 우위 존재 — 계산된 분할 매수 시작."
            )
        if score >= 45 and bb_s >= 0.40:
            return (
                f"볼린저 하단 접근 중 (RSI={rsi14:.0f}). "
                f"신호 형성 중 — 확인 대기 후 소규모 진입."
            )
        if rsi14 > 65:
            return (
                f"RSI-14={rsi14:.0f} 과매수 구간. "
                f"평균회귀 관점에서 진입 불가. 숏 대기 또는 관망."
            )
        return (
            f"MA20 이격 / RSI ({rsi14:.0f}) 조건 미충족. "
            f"기대값 음수 또는 중립 — 통계적 우위 없음. 관망."
        )

    # ── Bottom-up scanner (unchanged logic, reuses KoreaMarketScanner) ────────

    def bottom_up_scan(
        self,
        session: str,
        context: Optional["GlobalMarketContext"] = None,
    ) -> List["Signal"]:
        """
        Independent bottom-up quant scan — StatisticalAI's exclusive edge.

        Runs KoreaMarketScanner to discover MA-pullback / BB-oversold candidates
        from raw price action + volume, completely bypassing top-down sentiment.
        Returns ready-to-merge Signal objects.
        """
        from src.core.base_strategy import Signal
        from src.data.scanners.korea_market_scanner import KoreaMarketScanner

        # 백테스트 모드: 라이브 스캔 금지
        from src.config.settings import BACKTEST_DATE as _BD_stat
        if _BD_stat is not None:
            return []

        try:
            candidates = KoreaMarketScanner().scan(session)
        except Exception as exc:
            logger.error(f"[StatisticalAI] Bottom-up scan failed: {exc}")
            return []

        if not candidates:
            return []

        signals: List[Signal] = []
        for cand in candidates:
            vol_conf = min(1.0, (cand.volume_ratio - 1.0) / 3.0)
            ma_conf  = max(0.0, 1.0 - cand.ma_touch_pct / 0.02)
            rsi_conf = max(0.0, (40.0 - cand.rsi_5) / 40.0) if cand.rsi_5 < 40 else 0.2
            confidence = min(1.0, 0.40 * vol_conf + 0.35 * ma_conf + 0.25 * rsi_conf + 0.20)
            if cand.above_ma20:
                confidence = min(1.0, confidence * 1.15)

            if cand.pullback_score >= 70:
                dialogue = (
                    f"거래량 이상 신호 확인: 거래량×{cand.volume_ratio:.1f}배, "
                    f"RSI-5={cand.rsi_5:.0f}, MA 지지선 접근 중. "
                    f"기대값 양수 — 진입."
                )
            elif cand.pullback_score >= 45:
                dialogue = (
                    f"퀀트 우위 감지: 거래량 기준 대비 {cand.volume_ratio:.1f}배 과열. "
                    f"MA 눌림목 진행 중 — 분할 매수 진입."
                )
            else:
                dialogue = (
                    f"약한 신호 감지 — 거래량×{cand.volume_ratio:.1f}, "
                    f"RSI={cand.rsi_5:.0f}. "
                    f"모니터링 중 — 소규모 탐색 진입."
                )

            bd = ScoreBreakdown(ticker=cand.ticker, strategy=self.name)
            bd.volume_expansion_contrib = min(50.0, (cand.volume_ratio - 1.0) * 15.0)
            bd.price_momentum_contrib   = cand.pullback_score * 0.50
            bd.global_sentiment_contrib = 0.0
            bd.sector_momentum_contrib  = cand.daily_return * 100.0
            bd.confidence  = confidence
            bd.reason      = (
                f"Trigger: SCANNER_HIT | Vol: {cand.volume_ratio:.0f}x "
                f"| RSI5: {cand.rsi_5:.0f} | Pullback: {cand.pullback_score:.0f} "
                f"| Stance: MEAN_REVERSION"
            )
            bd.dialogue    = ""
            bd.decision    = (
                "BUY"   if cand.pullback_score >= 70 else
                "WATCH" if cand.pullback_score >= 40 else
                "AVOID"
            )
            sector = settings.KR_SECTOR_MAP.get(cand.ticker, "UNKNOWN")

            sig = Signal(
                ticker           = cand.ticker,
                strategy         = self.name,
                session          = session,
                raw_score        = cand.pullback_score,
                normalized_score = cand.pullback_score,
                confidence       = confidence,
                reason           = bd.reason,
                dialogue         = "",
                breakdown        = bd,
            )
            signals.append(sig)


        logger.info(
            f"[StatisticalAI] Bottom-up scan → {len(signals)} signals "
            f"(tickers: {[s.ticker for s in signals]})"
        )
        return signals
