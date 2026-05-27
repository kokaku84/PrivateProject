"""
HunterAI — Momentum Day Trader (The Adrenaline Junkie).

Persona: "오직 당일 거래량 폭발과 신고가 돌파만 노리며,
         1회 25% 비중으로 무제한 단타를 치는 아드레날린 중독자"

Momentum Breakout Scoring — 4 Hard Filters + Bonus (native 0-100):
──────────────────────────────────────────────────────────────────────
ALL 4 conditions must fire for an 80-100 score:
  1. Vol Explosion : today_vol / 10d_avg_vol >= 1.5  (일봉 1.5배 = 장중 폭발적 수급)
  2. Price Surge   : change_pct >= +3.0%              (당일 +3% 이상 급등)
  3. RSI Zone      : RSI-14 in [60, 85]               (추세 초입 ~ 강세 유지)
  4. Yangbong      : Close > Open                     (매수세 확인)

Score distribution:
  4/4 filters: 80 base + up to 20 bonus
    vol_bonus = clip((vol_ratio - 1.5) / 3.5, 0, 1) × 8  → 5.0배 spike = 8 pts
    chg_bonus = clip((chg_pct  - 3.0) / 7.0, 0, 1) × 7  → +10% = 7 pts
    rsi_bonus = (1 - |rsi - 72.5| / 12.5)           × 5  → peak RSI=72.5 = 5 pts
  3/4 filters: 35-55  (partial breakout — cautious entry)
  2/4 filters: 5-30   (noise — no trade)
  ≤1/4        : 0     (disqualified)

ScoreBreakdown contributions (100-pt scale):
  volume_expansion_contrib  — vol_ratio signal  (weight 40%)
  price_momentum_contrib    — change_pct signal  (weight 35%)
  global_sentiment_contrib  — RSI zone signal    (weight 15%)
  sector_momentum_contrib   — yangbong flag       (weight 10%)

Position rules embedded in reason string (parsed by ExecutionEngine / IntradayLoop):
  Size: 25%          — 씨드의 25%만 1회 투입 (무제한 단타 지원)
  SL: -2.0%          — 하드 스탑 -2%
  Trail: +3.0%/-1.5% — 수익 +3% 도달 시 추적, 1.5% 되돌리면 청산
  TCut: 45m          — 45분 경과 시 강제 청산

SCORE_BOUNDS = (0.0, 100.0) — 기존 3개 AI와 동일 범위
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from typing import List, Optional, Tuple, TYPE_CHECKING

from src.core.base_strategy import StrategyAgent, Signal
from src.core.score_breakdown import ScoreBreakdown
from src.core.drama_engine import DramaEngine
from src.utils.logger import logger
from src.config import settings
from src.config.settings import US_TRACKING_ETFS as _US_TRACKING_ETFS
from src.config.settings import INVERSE_ETFS as _INVERSE_ETFS
from src.core.ai.hunter_regime import (
    HunterRegime, HUNTER_LEVERS,
    AccumulationRegime, ACCUMULATION_LEVERS,
    classify_hunter_regime, classify_accumulation_regime,
    get_accumulation_rsi_bounds,
)

if TYPE_CHECKING:
    from src.core.global_context import GlobalMarketContext


_MIN_BARS_HUNTER = 16   # RSI-14 T-1 warm-up (prices.iloc[:-1]) + vol 10d avg + 1 extra bar


class HunterAI(StrategyAgent):
    """
    모멘텀 단타 트레이더 — 거래량 폭발과 신고가 돌파만 사냥.

    1회 투입 25%, 하드 스탑 -2%, 트레일링 +3%/-1.5%, 타임컷 45분.
    reason 문자열에 포지션 룰이 임베드되어 ExecutionEngine이 자동 파싱.
    """

    SCORE_BOUNDS = (0.0, 100.0)

    # ^KS11 KOSPI 등락 캐시: {date_str: chg_pct} — StatisticalAI와 동일 패턴
    # snapshot_store에 저장된 ^KS11.json을 우선 로드, 없으면 yfinance fetch 후 저장.
    _kospi_cache: dict = {}

    def __init__(self):
        super().__init__("HunterAI")
        self.drama_engine       = DramaEngine("HunterAI")
        self._radar_tickers: set = set()
        # B: 개장 RVOL 데이터 (pipeline이 MORNING 스코어링 전 주입)
        # {ticker: rvol_opening} — 첫 5봉 거래량 / (일평균거래량 ÷ 78봉)
        self._opening_rvol_data: dict = {}
        try:
            from src.ml.model_registry import ModelRegistry
            self._ml_ensemble = ModelRegistry.load_latest("HunterAI")
        except Exception:
            self._ml_ensemble = None

    def set_radar_tickers(self, tickers: set) -> None:
        """AFTERNOON LiveRadar 결과 주입 — 해당 티커 채점 시 +20점 가산."""
        self._radar_tickers = set(tickers)
        logger.debug(f"[HunterAI] 레이더 {len(self._radar_tickers)}종목 주입")

    def set_opening_rvol_data(self, data: dict) -> None:
        """B: 개장 RVOL 데이터 주입 (pipeline Step 1.9에서 호출).

        Args:
            data: {ticker: rvol_opening} — 첫 5봉 거래량속도 (일평균 대비 배수)
        """
        self._opening_rvol_data = data
        _hot = [(t, v) for t, v in data.items() if v >= 4.0]
        logger.debug(f"[HunterAI-B] Opening RVOL 주입: {len(data)}종목, ≥4×: {len(_hot)}개")

    # ── Per-ticker scoring entry points ────────────────────────────────────────

    def calculate_score(self, ticker: str, data: pd.DataFrame) -> float:
        if not str(ticker).isdigit() or ticker in _US_TRACKING_ETFS:
            return 0.0
        prices = self._get_prices(data)
        if len(prices) < _MIN_BARS_HUNTER:
            return 0.0
        vol_ratio, chg_pct, rsi14, yangbong = self._compute_signals(data, prices)
        # [Phase 2] 레짐별 gap_thresh 적용 (lever 테이블 통합, hunter_regime.py)
        # NOTE: calculate_score()는 base_strategy.run() (legacy/test) 경로에서만 호출됨.
        # 프로덕션 경로(score_with_breakdown)와 lever 값 동기화 (이전 stale 값 2.5/2.0/1.5).
        _mctx = getattr(self, "_market_ctx", None)
        _gidx = getattr(_mctx, "global_index", 1.0)
        _m20d = getattr(_mctx, "market_20d_return", None)
        _regime = classify_hunter_regime(_gidx, _m20d)
        _gt = HUNTER_LEVERS[_regime].gap_thresh
        return self._score_from_signals(vol_ratio, chg_pct, rsi14, yangbong, chg_thresh=_gt)

    def score_with_breakdown(
        self, ticker: str, data: pd.DataFrame
    ) -> Tuple[float, ScoreBreakdown]:
        """
        모멘텀 브레이크아웃 스코어링 — 4 hard filters + full explainability.

        US-tracking ETF → 즉시 0점 스킵.
        데이터 부족 → 즉시 0점 스킵.
        4/4 필터 통과 → 80-100점 + 포지션 룰 임베드.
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

        # ── US-tracking ETF skip ───────────────────────────────────────────────
        if ticker in _US_TRACKING_ETFS:
            bd.confidence = 0.0
            bd.reason     = "SKIP — US-tracking ETF (KRX momentum signals inapplicable)"
            bd.dialogue   = ""
            return 0.0, bd


        prices = self._get_prices(data)
        if len(prices) < _MIN_BARS_HUNTER:
            bd.negatives.append(f"데이터 부족 (need ≥{_MIN_BARS_HUNTER} bars for RSI-14)")
            bd.confidence = 0.0
            bd.reason = (
                "Trigger: DATA_MISSING | Stance: PASS | "
                "Detail: Chart data unavailable (Halted/Delisted)"
            )
            bd.dialogue = ""
            return 0.0, bd

        vol_ratio, chg_pct, rsi14, yangbong = self._compute_signals(data, prices)

        # ── P2: 연속하락 차단 (consec_down≥2 → PASS) ────────────────────────────
        # 완화 (2026-05-12): 1일→2일 — 1일 조정 후 오늘 폭발 패턴 허용, 4중필터+ML이 품질 보완
        from src.config import settings as _sett_hcd
        if getattr(_sett_hcd, "HUNTER_CONSEC_DOWN_GATE_ENABLED", True) and len(prices) >= 2:
            _cd_h = 0
            for _ci_h in range(1, min(4, len(prices))):
                if float(prices.iloc[-_ci_h]) < float(prices.iloc[-_ci_h - 1]):
                    _cd_h += 1
                else:
                    break
            if _cd_h >= 2:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: CONSEC_DOWN_BLOCK | Stance: PASS | "
                    f"Detail: 연속하락={_cd_h}일 — 모멘텀 방향성 없음"
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── [Phase 2] 레짐 선행 추출 — lever 테이블 (hunter_regime.py) ──────────
        _mctx_h = getattr(self, "_market_ctx", None)
        _gidx_hunter = getattr(_mctx_h, "global_index", 1.0)
        _market_20d_h = getattr(_mctx_h, "market_20d_return", None)
        from src.config import settings as _sett_h
        _kospi_regime_enabled = getattr(_sett_h, "SWING_KOSPI_REGIME_ENABLED", True)
        _sideways_thresh = float(getattr(_sett_h, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
        _hunter_regime_h = classify_hunter_regime(
            gidx=_gidx_hunter,
            market_20d_return=_market_20d_h,
            sideways_threshold=_sideways_thresh,
            kospi_regime_enabled=_kospi_regime_enabled,
        )
        _kospi_reclass_hunter = (_hunter_regime_h == HunterRegime.BULL_RECLASS)
        _levers_h = HUNTER_LEVERS[_hunter_regime_h]
        _gap_thresh  = _levers_h.gap_thresh
        _rvol_op_thr = _levers_h.rvol_op_thr
        _atr_thresh  = _levers_h.atr_thresh

        # ── 다중 돌파 조건 매트릭스 (Stocks in Play 판별) ────────────────────────
        # [Phase 2] Opening RVOL 우선 사용 (장 시작 후 실시간 수급 증거, look-ahead-free).
        # 개장 RVOL 없으면 EOD vol/20d avg 폴백.
        # ─────────────────────────────────────────────────────────────────────
        _rvol_op_sw = self._opening_rvol_data.get(ticker, 0.0)
        if _rvol_op_sw >= 2.0:
            rvol_20 = _rvol_op_sw  # opening RVOL 우선 (look-ahead-free)
        else:
            try:
                _vol_s = data["volume"].astype(float)
                _vol_now_sw = float(_vol_s.iloc[-1])
                _avg_vol_20 = float(_vol_s.iloc[-21:-1].mean()) if len(_vol_s) >= 21 else _vol_now_sw
                rvol_20 = _vol_now_sw / _avg_vol_20 if _avg_vol_20 > 0 else 0.0
            except Exception:
                rvol_20 = 0.0

        # [Phase 3] ATR(5) T-1: look-ahead-free 변동성 프록시 (당일 H-L range 대체)
        try:
            _hi_s = data["high"].astype(float)
            _lo_s = data["low"].astype(float)
            _cl_s = data["close"].astype(float) if "close" in data.columns else prices
            _tr_vals = []
            for _i in range(-6, -1):  # 5개 T-1 봉 (오늘 제외)
                _h = float(_hi_s.iloc[_i])
                _l = float(_lo_s.iloc[_i])
                _pc = float(_cl_s.iloc[_i - 1])
                _tr_vals.append(max(_h - _l, abs(_h - _pc), abs(_l - _pc)))
            _atr5_base = float(_cl_s.iloc[-2]) if len(_cl_s) >= 2 else 1.0
            atr5_t1 = np.mean(_tr_vals) / _atr5_base if _atr5_base > 0 and _tr_vals else 0.02
        except Exception:
            atr5_t1 = 0.02

        # 오늘 OHLC — close/high/low는 look-ahead이지만 turnover/display에만 사용
        try:
            _hi    = float(data["high"].iloc[-1])
            _lo    = float(data["low"].iloc[-1])
            _cl    = float(prices.iloc[-1])
            _op_now = float(data["open"].astype(float).iloc[-1]) if "open" in data.columns else _cl
        except Exception:
            _cl = float(prices.iloc[-1]) if len(prices) > 0 else 0.0
            _hi = _cl
            _lo = _cl
            _op_now = _cl

        # [Phase 2] stocks-in-play: 레짐별 임계값 적용
        # Opening RVOL 가용 시: 레짐별 임계값 사용 (장중 실시간 데이터이므로 높은 기준)
        # EOD 폴백 시: 원래 1.5× 유지 (Codex+Gemini 합의 — EOD vol_thresh=1.5 보존)
        if _rvol_op_sw >= 2.0:
            _cond_a = rvol_20 >= _rvol_op_thr
            _cond_b = rvol_20 >= (_rvol_op_thr * 0.75) and atr5_t1 >= _atr_thresh
        else:
            _cond_a = rvol_20 >= 1.5                           # EOD 폴백: 원래 기준 유지
            _cond_b = rvol_20 >= 1.2 and atr5_t1 >= 0.03      # ATR T-1이 4% range 대체
        _stocks_in_play = _cond_a or _cond_b

        if not _stocks_in_play:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: INSUFFICIENT_MOMENTUM | Stance: PASS | "
                f"Detail: rvol={rvol_20:.2f}x (need≥{_rvol_op_thr:.1f}x), "
                f"atr5_t1={atr5_t1:.1%} (need≥{_atr_thresh:.1%}) — "
                f"레짐({_gidx_hunter:.2f}) 기준 미달"
            )
            bd.dialogue = ""
            return 0.0, bd
        # ─────────────────────────────────────────────────────────────────────

        # ── [Phase 3] 기관 모멘텀 확증: 전일 VWAP 방어 + 전일 모멘텀 캔들 비율 ──
        # [Look-ahead-free] 오늘 H/L/C 대신 전일 데이터만 사용.
        # 1) 전일 VWAP 방어: today_open > prev_vwap (오늘 시가가 전일 평균가 위에서 시작)
        # 2) 전일 모멘텀 캔들: (prev_close − prev_low) / (prev_high − prev_low) ≥ 0.4
        #    전일 캔들 상위 40% 마감 → D-1 상승 의지 확인, 오늘 갭업 근거
        # ─────────────────────────────────────────────────────────────────────
        try:
            _prev_hi = float(data["high"].iloc[-2])
            _prev_lo = float(data["low"].iloc[-2])
            _prev_cl = float(prices.iloc[-2])
            _prev_vwap = (_prev_hi + _prev_lo + _prev_cl) / 3.0
            _prev_candle_range = _prev_hi - _prev_lo
            _momentum_candle_ratio = (
                (_prev_cl - _prev_lo) / _prev_candle_range
                if _prev_candle_range > 0 else 0.5
            )
            _vwap_ok = _op_now > _prev_vwap   # 오늘 시가 > 전일 VWAP
        except Exception:
            _prev_vwap = _cl
            _momentum_candle_ratio = 0.5
            _vwap_ok = True

        _candle_ok = _momentum_candle_ratio >= 0.4

        if not _vwap_ok or not _candle_ok:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: FALSE_BREAKOUT_DETECTED | Stance: PASS | "
                f"Detail: Failed {'PrevVWAP' if not _vwap_ok else 'PrevCandle'} — "
                f"open={_op_now:.0f} vs prev_vwap={_prev_vwap:.0f}, "
                f"prev_candle_ratio={_momentum_candle_ratio:.2f} (need≥0.40)"
            )
            bd.dialogue = ""
            return 0.0, bd
        # ─────────────────────────────────────────────────────────────────────

        # ── 하락장 RS 게이트 (global_index < 0.35) ─────────────────────────────
        # 하락장에서 단순 갭업 돌파는 Noise일 가능성이 높음.
        # KOSPI 대비 상대강도(RS)를 추가로 요구 → 실제 자금 유입 종목만 허용.
        # 인버스 ETF는 하락장 수혜 구조이므로 RS 게이트 제외.
        # _gidx_hunter / _kospi_reclass_hunter 는 Phase 2 레짐 블록에서 이미 추출됨.
        if _gidx_hunter < 0.35 and ticker not in _INVERSE_ETFS:
            import datetime as _dt_h
            from src.config.settings import BACKTEST_DATE as _BD_h
            _date_str_h = (
                _BD_h.isoformat() if _BD_h is not None
                else _dt_h.date.today().isoformat()
            )
            if _date_str_h not in HunterAI._kospi_cache:
                from src.data import snapshot_store as _ss_h
                _kdf = _ss_h.load_ohlcv(_date_str_h, "^KS11")
                # [Look-ahead fix] T-1 KOSPI 등락률 사용 (오늘 종가 미확정)
                # iloc[-1]=오늘(BD), iloc[-2]=BD-1, iloc[-3]=BD-2 → T-1 변화율
                if _kdf is not None and len(_kdf) >= 3:
                    _kc0 = float(_kdf["close"].iloc[-3].item())
                    _kc1 = float(_kdf["close"].iloc[-2].item())
                    HunterAI._kospi_cache[_date_str_h] = (_kc1 - _kc0) / _kc0 * 100.0
                else:
                    try:
                        import yfinance as _yf_h
                        if _BD_h is not None:
                            _ks_h = _yf_h.download(
                                "^KS11",
                                start=(_BD_h - _dt_h.timedelta(days=10)).isoformat(),
                                end=(_BD_h + _dt_h.timedelta(days=1)).isoformat(),
                                interval="1d", progress=False,
                            )
                        else:
                            _ks_h = _yf_h.download(
                                "^KS11", period="5d", interval="1d", progress=False,
                            )
                        # [Look-ahead fix] T-1 KOSPI 등락률 사용
                        if _ks_h is not None and not _ks_h.empty and len(_ks_h) >= 3:
                            _kc0 = float(_ks_h["Close"].iloc[-3].item())
                            _kc1 = float(_ks_h["Close"].iloc[-2].item())
                            HunterAI._kospi_cache[_date_str_h] = (_kc1 - _kc0) / _kc0 * 100.0
                            import pandas as _pd_h
                            _ks_save_h = _ks_h.copy()
                            if isinstance(_ks_h.columns, _pd_h.MultiIndex):
                                _ks_save_h.columns = [c[0].lower() for c in _ks_save_h.columns]
                            else:
                                _ks_save_h = _ks_save_h.rename(columns=str.lower)
                            _ss_h.save_ohlcv(_date_str_h, "^KS11", _ks_save_h)
                        else:
                            HunterAI._kospi_cache[_date_str_h] = 0.0
                    except Exception:
                        HunterAI._kospi_cache[_date_str_h] = 0.0
            _kospi_chg_h = HunterAI._kospi_cache[_date_str_h]
            if chg_pct <= _kospi_chg_h:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: BEAR_MARKET_RS_FAIL | Stance: PASS | "
                    f"Detail: global_idx={_gidx_hunter:.2f} 하락장 — "
                    f"chg={chg_pct:+.1f}% ≤ KOSPI={_kospi_chg_h:+.1f}% "
                    f"(RS 미충족: 가짜 돌파 의심)"
                )
                bd.dialogue = ""
                return 0.0, bd
            bd.positives.append(
                f"하락장 RS 통과: {chg_pct:+.1f}% > KOSPI {_kospi_chg_h:+.1f}%"
            )
        # ─────────────────────────────────────────────────────────────────────

        # ── 4 hard filter results ──────────────────────────────────────────────
        from src.config import settings as _sett_h2
        _hunter_vol_thr = float(getattr(_sett_h2, "HUNTER_EOD_VOL_THRESHOLD", 3.0))
        f_vol      = vol_ratio >= _hunter_vol_thr                  # P2: 1.5× → 3.0× (CLAUDE.md 스펙 복원)
        f_chg      = chg_pct  >= _gap_thresh                      # [Phase 2] 레짐별 갭 임계값
        # BULL(gIdx>0.65)에서 RSI 상한 85→88: 강세장 모멘텀은 과매수 구간 진입도 허용
        # KOSPI 재분류 시: 실질 횡보 → 85 유지 (과매수 진입 완화 불필요)
        _rsi_upper = _levers_h.rsi_upper
        f_rsi      = 60.0 <= rsi14 <= _rsi_upper
        f_yangbong = yangbong                                      # gap_up (Phase 1에서 변경)
        filters_passed = sum([f_vol, f_chg, f_rsi, f_yangbong])

        # ── Priority #3: Close-Location / Upper-Wick Veto (Codex 2026-05-15) ──
        # 양봉이어도 close가 봉의 윗부분 (close_location >= 0.65) 이 아니면 상투봉 위험
        try:
            from src.config import settings as _sett_hbq
            _o = float(data["open"].iloc[-1]) if "open" in data.columns else float(prices.iloc[-1])
            _h = float(data["high"].iloc[-1]) if "high" in data.columns else float(prices.iloc[-1])
            _l = float(data["low"].iloc[-1]) if "low" in data.columns else float(prices.iloc[-1])
            _c = float(prices.iloc[-1])
            _range = _h - _l
            if _range > 0:
                _close_loc = (_c - _l) / _range
                _upper_wick = (_h - max(_o, _c)) / _range
                _cl_min = float(getattr(_sett_hbq, "SWING_HUNTER_CLOSE_LOC_MIN", 0.65))
                _uw_max = float(getattr(_sett_hbq, "SWING_HUNTER_UPPER_WICK_MAX", 0.35))
                if _close_loc < _cl_min:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: CLOSE_LOC_VETO | Stance: PASS | "
                        f"Detail: close_location={_close_loc:.2f} < {_cl_min:.2f} (상투봉 위험)"
                    )
                    bd.dialogue = ""
                    bd.negatives.append(f"close_loc {_close_loc:.2f} (>={_cl_min:.2f} 필요)")
                    return 0.0, bd
                if _upper_wick > _uw_max:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: UPPER_WICK_VETO | Stance: PASS | "
                        f"Detail: upper_wick={_upper_wick:.2f} > {_uw_max:.2f} (긴 윗꼬리)"
                    )
                    bd.dialogue = ""
                    bd.negatives.append(f"upper_wick {_upper_wick:.2f} (<={_uw_max:.2f} 필요)")
                    return 0.0, bd
        except Exception:
            pass

        # ── Priority #1: Breakout Quality Score (composite) ──
        # vol_ratio + close_location + 20일 고가 돌파 거리 가중합 → 35점 미만 차단
        try:
            from src.config import settings as _sett_hbq2
            if getattr(_sett_hbq2, "SWING_HUNTER_BQ_ENABLED", True):
                # vol_score: 3x 기준점에서 6x+ 시 만점
                _vol_score = max(0.0, min(1.0, (vol_ratio - 3.0) / 3.0))
                # close_loc_score: 0.65 기준점에서 1.0 시 만점
                _close_loc_score = max(0.0, (_close_loc - 0.65) / 0.35) if _range > 0 else 0.0
                # breakout_dist: 20일 고가 대비 돌파 거리
                if len(prices) >= 21:
                    _prior_high20 = float(prices.iloc[-21:-1].max())
                    _bo_dist = (_c / _prior_high20 - 1.0) if _prior_high20 > 0 else 0.0
                    _bo_score = max(0.0, min(1.0, _bo_dist / 0.05))
                else:
                    _bo_score = 0.0
                _bq_score = (
                    0.40 * _vol_score + 0.35 * _close_loc_score + 0.25 * _bo_score
                ) * 100.0
                _bq_min = float(getattr(_sett_hbq2, "SWING_HUNTER_BQ_MIN_SCORE", 35.0))
                if _bq_score < _bq_min:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: BQ_SCORE_VETO | Stance: PASS | "
                        f"Detail: bq_score={_bq_score:.1f} < {_bq_min:.0f} (품질 미달)"
                    )
                    bd.dialogue = ""
                    bd.negatives.append(
                        f"BQ={_bq_score:.0f} (vol={_vol_score:.2f} cl={_close_loc_score:.2f} bo={_bo_score:.2f})"
                    )
                    return 0.0, bd
        except Exception:
            pass

        raw = self._score_from_signals(vol_ratio, chg_pct, rsi14, yangbong, chg_thresh=_gap_thresh)

        # ── VCP 보너스 (+5): 4/4 통과 시 변동성 수축 패턴 확인 ───────────────────
        # 에너지가 응축된 돌파(VCP)는 일반 모멘텀 돌파보다 지속성이 높음.
        # std_5d < std_20d × 0.65: 최근 5일 변동성이 20일의 65% 미만 → 수축 확인.
        # 하드 필터가 아닌 보너스 — 통과 종목을 줄이지 않고 질적 우위 종목만 가산.
        _vcp_bonus = 0.0
        _std5 = _std20 = 0.0
        if filters_passed == 4 and len(prices) >= 21:
            try:
                # 오늘(돌파봉) 제외 → 직전 5봉의 응축 여부 측정
                # "오늘 터지기 전 얼마나 눌려 있었는가"
                _std5  = float(prices.iloc[-6:-1].std())
                _std20 = float(prices.iloc[-21:-1].std())
                if _std20 > 0 and _std5 < _std20 * 0.65:
                    _vcp_bonus = 5.0
            except Exception:
                pass
        raw = min(100.0, raw + _vcp_bonus)

        # ── 펀더멘털 필터 (고VIX 허위돌파 + 마이크로캡 차단) ──────────────────
        _fund_ht: dict = {}
        if hasattr(self, "_market_ctx") and self._market_ctx is not None:
            _fund_ht = getattr(self._market_ctx, "fundamental_data", {}).get(ticker, {})
        _npm_ht = _fund_ht.get("net_profit_margin")  # None = 데이터 없음 (중립)

        # 적자기업 + 고VIX = 허위돌파 위험 (모멘텀 스캐너 함정)
        if _npm_ht is not None and _npm_ht < 0.0:
            _vix_ht = float(getattr(self._market_ctx, "vix_proxy", 20.0)) if self._market_ctx else 20.0
            if _vix_ht > 25.0:
                raw *= 0.65
                bd.negatives.append(f"적자기업 NPM={_npm_ht:.1f}% + 고VIX={_vix_ht:.0f} — 허위돌파 ×0.65")
            else:
                raw *= 0.80
                bd.negatives.append(f"적자기업 NPM={_npm_ht:.1f}% — 모멘텀 지속성 의심 ×0.80")

        # debt_stress 상한 캡 (Asness 2013 QMJ): D/E>250% or ROA<-10% → 45분 모멘텀 지속성 약화
        _de_ht  = _fund_ht.get("debt_equity")
        _roa_ht = _fund_ht.get("roa")
        if ((_de_ht is not None and float(_de_ht) > 250.0)
                or (_roa_ht is not None and float(_roa_ht) < -10.0)):
            if raw > 55.0:
                raw = 55.0
                bd.negatives.append(
                    f"debt_stress 캡 55점 — D/E={_de_ht or 'N/A'} ROA={_roa_ht or 'N/A'} "
                    f"(고부채·고손실 단타 지속성 약화)"
                )

        # 마이크로캡 허위돌파 차단 (4/4 통과했지만 거래대금 5억 미만)
        # 4/4 기준을 통과한 소형주는 세력 개입 가능성 → 즉시 차단
        # [Phase 3] 시가 기준 거래대금 (look-ahead-free) — 종가 대신 오늘 시가 사용
        if filters_passed == 4:
            _price_now = _op_now if _op_now > 0 else (float(prices.iloc[-1]) if len(prices) > 0 else 0.0)
            _vol_now_h = float(data["volume"].astype(float).iloc[-1]) if "volume" in data.columns else 0.0
            _turnover  = _price_now * _vol_now_h
            if 0 < _turnover < 500_000_000:
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: MICROCAP_BLOCK | Stance: PASS | "
                    f"거래대금 {_turnover/1e8:.1f}억 < 5억 — 마이크로캡 허위돌파 차단"
                )
                bd.dialogue = ""
                return 0.0, bd

        # ── Component contributions (100-pt scale) ─────────────────────────────
        vol_s = max(0.0, min(1.0, (vol_ratio - 1.5) / 3.5)) if f_vol else 0.0
        chg_s = max(0.0, min(1.0, (chg_pct  - 3.0) / 7.0)) if f_chg else 0.0
        rsi_s = max(0.0, 1.0 - abs(rsi14 - 72.5) / 12.5)    if f_rsi else 0.0
        yb_s  = 1.0 if f_yangbong else 0.0

        bd.volume_expansion_contrib  = vol_s * 40.0   # 거래량 폭발 (핵심 드라이버)
        bd.price_momentum_contrib    = chg_s * 35.0   # 당일 급등률
        bd.global_sentiment_contrib  = rsi_s * 15.0   # RSI 추세 존
        bd.sector_momentum_contrib   = yb_s  * 10.0   # 양봉 확인

        # ── Confidence ─────────────────────────────────────────────────────────
        if filters_passed == 4:
            bd.confidence = min(1.0, 0.60 + vol_s * 0.25 + chg_s * 0.15)
        elif filters_passed == 3:
            bd.confidence = 0.35
        elif filters_passed == 2:
            bd.confidence = 0.15
        else:
            bd.confidence = 0.05

        # ── Positives / Negatives ──────────────────────────────────────────────
        if f_vol:
            bd.positives.append(f"거래량 폭발 {vol_ratio:.1f}× (기준 ≥1.5×) ✓")
        else:
            bd.negatives.append(f"거래량 부족 {vol_ratio:.1f}× (기준 ≥1.5× 미달)")

        if f_chg:
            bd.positives.append(f"갭 급등 +{chg_pct:.1f}% (레짐기준 ≥+{_gap_thresh:.1f}%) ✓")
        else:
            bd.negatives.append(f"갭등락률 미달 {chg_pct:+.1f}% (레짐기준 ≥+{_gap_thresh:.1f}%)")

        if f_rsi:
            bd.positives.append(f"RSI-14(T-1) {rsi14:.0f} 추세 초입 구간 [60-{_rsi_upper:.0f}] ✓")
        else:
            if rsi14 < 60.0:
                bd.negatives.append(f"RSI(T-1) {rsi14:.0f} — 아직 추세 전환 전 (기준 ≥60)")
            else:
                bd.negatives.append(f"RSI(T-1) {rsi14:.0f} — 과매수 위험 (기준 ≤{_rsi_upper:.0f})")

        if f_yangbong:
            bd.positives.append("갭업 확인 (Open > PrevClose) ✓")
        else:
            bd.negatives.append("갭없음/갭다운 — 매수세 확인 불가 ✗")

        if _vcp_bonus > 0:
            bd.positives.append(
                f"VCP 돌파 전 응축 확인 (std5={_std5:.1f} < std20×0.65={_std20*0.65:.1f}) +5"
            )

        # ── CCI 방향성 보너스: CCI 0→+100 구간 = 상승 모멘텀 가속 확인 (+5) ─────
        _cci_bonus = 0.0
        try:
            _ind_h = {}
            if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                _ind_h = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
            _cci_h = float(_ind_h.get("cci14", 0.0))
            if 20.0 < _cci_h < 120.0:
                _cci_bonus = 5.0
                raw = min(100.0, raw + _cci_bonus)
                bd.positives.append(f"CCI 상승 가속 ({_cci_h:.0f} ∈ [20,120]) +5")
        except Exception:
            pass

        # ── 조기 모멘텀 감지 (chg 미달, vol+양봉 통과 특별 경로) ──────────────
        # 조건: vol✓ yangbong✓, chg만 실패 (0.5% ≤ chg < 3.0%)
        # RSI는 각 패턴이 자체 범위를 검사 (B: ≥50, A: [48,68])
        # B 우선 (개장 RVOL — 실시간 수급 증거) → A 폴백 (D-1 매집봉 — 전일 패턴)
        if (not f_chg and f_vol and f_yangbong and 0.5 <= chg_pct < 3.0):

            # ── B. Opening RVOL: 개장 첫 5봉 거래량 폭발 → 가격 선행 전 수급 ──
            # RSI ≥ 50 요구: 아직 추세 존 전이지만 최소 중립 이상 (극단 약세 제외)
            _rvol_op = self._opening_rvol_data.get(ticker, 0.0)
            if _rvol_op >= 4.0 and rsi14 >= 50.0:
                _b_score = round(min(72.0, 60.0 + min(1.0, (_rvol_op - 4.0) / 6.0) * 12.0), 1)
                bd.confidence = 0.40
                bd.reason = (
                    f"Trigger: OPENING_RVOL_BREAKOUT | Vol: {vol_ratio:.1f}x | "
                    f"OpenRVOL: {_rvol_op:.1f}x | ChgPct: {chg_pct:+.1f}% | RSI: {rsi14:.0f} | "
                    f"Size: 15% | SL: -2.5% | Trail: +4.0%/-2.0% | TCut: 장종료 | "
                    f"Stance: OPENING_MOMENTUM"
                )
                bd.positives.append(
                    f"[B] 개장RVOL {_rvol_op:.1f}× — 가격 선행 전 수급 폭발 "
                    f"(chg={chg_pct:+.1f}% 억눌림, 이후 상승 기대)"
                )
                bd.volume_expansion_contrib = min(1.0, (_rvol_op - 4.0) / 6.0) * 40.0
                bd.price_momentum_contrib   = (chg_pct / 3.0) * 20.0
                bd.global_sentiment_contrib = rsi_s * 15.0
                bd.sector_momentum_contrib  = 10.0
                logger.info(
                    f"[HunterAI-B] {ticker} OPENING_RVOL_BREAKOUT "
                    f"RVOL={_rvol_op:.1f}× chg={chg_pct:+.1f}% → score={_b_score}"
                )
                return float(_b_score), bd

            # ── A. D-1 매집봉: 고거래량+상한마감+RSI응축 → 브레이크아웃 임박 ──
            # P22 (2026-05-18): BEAR 레짐 RSI 하한 48→52 (이론 기반, StockCharts/OANDA/Warrior Trading)
            # 근거: BEAR 시장 RSI는 10-60 구간에 머물며 50-60이 저항대. 50 미만 = 모멘텀 확인 실패.
            # 방어섹터(BIO/CONSUMER_STAPLES/UTILITIES) BEAR 상한은 78로 확대 (RSI 더 높게 유지)
            from src.config.settings import KR_SECTOR_MAP as _KR_SEC_H22
            _DEFENSIVE_SECTORS_H22 = {"BIO", "CONSUMER_STAPLES", "UTILITIES"}
            _is_defensive_h22 = _KR_SEC_H22.get(ticker) in _DEFENSIVE_SECTORS_H22
            _acc_regime = classify_accumulation_regime(_gidx_hunter)
            _acc_levers = ACCUMULATION_LEVERS[_acc_regime]
            _rsi_min_h22, _rsi_max_h22 = get_accumulation_rsi_bounds(_acc_levers, _is_defensive_h22)
            if (_momentum_candle_ratio >= 0.70    # 윗꼬리 없는 상한 마감 (매집봉)
                    and vol_ratio >= 2.0           # 2× 이상 비정상 수급
                    and _rsi_min_h22 <= rsi14 <= _rsi_max_h22):    # 에너지 응축~추세 초입 (과매수 전)
                # P156 REJECT (2026-05-27): BEAR-only 정배열 entry filter — RR 1.33 (P149 1.35 미달), KRW -4%
                _acc_near_high = False
                try:
                    _hi10 = float(prices.iloc[-11:-1].max())
                    _acc_near_high = float(prices.iloc[-1]) >= _hi10 * 0.97
                except Exception:
                    pass

                _a_score = round(min(70.0,
                    55.0
                    + min(1.0, (vol_ratio - 2.0) / 3.0) * 10.0      # vol 2×→5×: 0→10pt
                    + min(1.0, (_momentum_candle_ratio - 0.70) / 0.30) * 5.0  # 0.70→1.0: 0→5pt
                    + (5.0 if _acc_near_high else 0.0)                # 10일 고점 근접 +5pt
                ), 1)
                bd.confidence = 0.35
                bd.reason = (
                    f"Trigger: ACCUMULATION_SETUP | Vol: {vol_ratio:.1f}x | "
                    f"ChgPct: {chg_pct:+.1f}% | UpperClose: {_momentum_candle_ratio:.2f} | "
                    f"RSI: {rsi14:.0f} {'| 10일고점근접✓ ' if _acc_near_high else ''}| "
                    f"Size: 15% | SL: -3.0% | Trail: +5.0%/-2.5% | TCut: 장종료 | "
                    f"Stance: ACCUMULATION_HOLD"
                )
                bd.positives.append(
                    f"[A] D-1 매집봉: vol={vol_ratio:.1f}× 고거래량 "
                    f"UpperClose={_momentum_candle_ratio:.2f} (가격억눌림→브레이크아웃 임박)"
                )
                if _acc_near_high:
                    bd.positives.append("10일 고점 97% 근접 — 돌파 임박")
                bd.volume_expansion_contrib = min(1.0, (vol_ratio - 2.0) / 3.0) * 40.0
                bd.price_momentum_contrib   = (chg_pct / 3.0) * 20.0
                bd.global_sentiment_contrib = rsi_s * 15.0
                bd.sector_momentum_contrib  = 10.0
                logger.info(
                    f"[HunterAI-A] {ticker} ACCUMULATION_SETUP "
                    f"vol={vol_ratio:.1f}× UCR={_momentum_candle_ratio:.2f} "
                    f"{'near10dH ' if _acc_near_high else ''}→ score={_a_score}"
                )
                return float(_a_score), bd
        # ──────────────────────────────────────────────────────────────────────

        # ── 4/4 필터 미통과 → PASS (PARTIAL_BREAKOUT 진입 금지) ────────────────
        # 3/4 이하는 노이즈 신호 — 하락장에서 PARTIAL_BREAKOUT 손실 누적 방지
        if filters_passed < 4:
            bd.confidence = 0.0
            bd.reason = (
                f"Trigger: INSUFFICIENT_FILTERS | Stance: PASS | "
                f"Detail: {filters_passed}/4 filters passed — 4/4 required for entry "
                f"(vol={vol_ratio:.1f}x, chg={chg_pct:+.1f}%, "
                f"rsi={rsi14:.0f}, yangbong={'Y' if yangbong else 'N'})"
            )
            bd.dialogue = ""
            return 0.0, bd

        # ── reason 임베딩 (ExecutionEngine / IntradayLoop 파싱 전용) ──────────
        # 후단 엔진이 이 문자열을 파싱해 Size/SL/Trail/TCut 룰을 직접 적용함.
        trigger = "MOMENTUM_BREAKOUT_VCP" if _vcp_bonus > 0 else "MOMENTUM_BREAKOUT"
        stance  = "RIDE_THE_WAVE"

        bd.reason = (
            f"Trigger: {trigger} | Vol: {vol_ratio:.1f}x | RSI: {rsi14:.0f} "
            f"| ChgPct: {chg_pct:+.1f}% | Filters: {filters_passed}/4 "
            f"| Size: 25% | SL: -2.0% | Trail: +3.0%/-1.5% | TCut: 45m "
            f"| Stance: {stance}"
        )

        # ── 외국인·기관 동반 순매수 보너스 (+0~10) ────────────────────────────
        # 4/4 필터 통과 종목에 한해 수급 확인 — 스냅샷 없으면 조용히 스킵
        if filters_passed == 4:
            try:
                import datetime as _dt_h2
                from src.config.settings import BACKTEST_DATE as _BD_h2
                from src.data.investor_flow_loader import get_institutional_score as _gis
                _date_str_h2 = (
                    _BD_h2.isoformat() if _BD_h2 is not None
                    else _dt_h2.date.today().isoformat()
                )
                _inst_score = _gis(_date_str_h2, ticker)
                if _inst_score > 0.5:
                    _inst_bonus = round((_inst_score - 0.5) * 20.0, 1)  # 0.5→0pt, 1.0→10pt
                    raw = min(100.0, raw + _inst_bonus)
                    bd.positives.append(
                        f"외국인+기관 동반수급 확인 inst_score={_inst_score:.2f} +{_inst_bonus:.1f}"
                    )
            except Exception:
                pass  # 수급 데이터 없음 → 스킵 (스코어 변경 없음)

        # ── LiveRadar 가산점 (+20) — 기존 AI와 동일 구조 ──────────────────────
        if ticker in self._radar_tickers:
            raw = min(100.0, raw + 20.0)
            bd.positives.append("📡 LiveRadar 급등/거래량 조건검색 적중 +20")

        # ── ML 메타게이트 이진 게이트 (vol_thr=2.0× 완화 품질 보상) ────────────────
        # EOD 볼륨 임계값 3.0→2.0 완화로 신호 증가, ML이 P(rr_hit≥1.5x) 기반 품질 필터링.
        # 683건 훈련, XGB AUC=0.7207 / LGBM AUC=0.7537 (2026-05-12 202607 모델)
        if self._ml_ensemble is not None and settings.ML_AI_ENABLED.get("HunterAI", True) and raw >= 70.0:
            try:
                import datetime as _dt_h
                _ind_h = {}
                if hasattr(self, "_market_ctx") and self._market_ctx is not None:
                    _ind_h = getattr(self._market_ctx, "indicator_cache", {}).get(ticker, {})
                # consec_down: 오늘 직전 연속 하락 봉 수
                _cd_h = 0
                if len(prices) >= 2:
                    for _ci_h in range(len(prices) - 1, max(len(prices) - 11, 0), -1):
                        if float(prices.iloc[_ci_h]) < float(prices.iloc[_ci_h - 1]):
                            _cd_h += 1
                        else:
                            break
                _cd_h = min(_cd_h, 10)
                # rsi_slope5
                _rsi_s5_h = 0.0
                if len(prices) >= 21:
                    try:
                        _rsi_s5_h = (rsi14 - float(self._rsi(prices.iloc[:-5]))) / 5.0
                    except Exception:
                        pass
                # vol_trend: 5d avg / 20d avg
                _vol_tr_h = 1.0
                if "volume" in data.columns and len(data) >= 21:
                    try:
                        _v5_h  = float(data["volume"].iloc[-5:].mean())
                        _v20_h = float(data["volume"].iloc[-20:].mean())
                        if _v20_h > 0:
                            _vol_tr_h = _v5_h / _v20_h
                    except Exception:
                        pass
                # ks_rel_str5: ticker 5d return - KOSPI 5d return
                _ks_h = 0.0
                if len(prices) >= 6:
                    try:
                        _t5d_h = (float(prices.iloc[-1]) / float(prices.iloc[-6]) - 1.0) * 100.0
                        _m5d_h = float(getattr(self._market_ctx, "market_5d_return", 0.0) if self._market_ctx else 0.0)
                        _ks_h = _t5d_h - _m5d_h
                    except Exception:
                        pass
                # 60d high/low dist, candle body, 5d return
                _60h_h = 0.0
                _60l_h = 0.0
                _cbody_h = 0.5
                _5ret_h = 0.0
                if len(data) >= 2:
                    try:
                        _c_h = data["close"].values
                        _60mx_h = float(data["high"].values.max()) if "high" in data.columns else float(_c_h.max())
                        _60mn_h = float(data["low"].values.min()) if "low" in data.columns else float(_c_h.min())
                        _cp_h   = float(_c_h[-1])
                        if _60mx_h > 0:
                            _60h_h = (_60mx_h - _cp_h) / _60mx_h * 100.0
                        if _60mn_h > 0:
                            _60l_h = (_cp_h - _60mn_h) / _60mn_h * 100.0
                        if "open" in data.columns:
                            _op_h = float(data["open"].values[-1])
                            _rng_h = abs(_c_h[-1] - _op_h)
                            _hi_h  = max(_c_h[-1], _op_h)
                            _lo_h  = min(_c_h[-1], _op_h)
                            _wick_h = float(data["high"].values[-1] if "high" in data.columns else _hi_h) - float(data["low"].values[-1] if "low" in data.columns else _lo_h)
                            _cbody_h = _rng_h / _wick_h if _wick_h > 0 else 0.5
                        if len(_c_h) >= 6:
                            _5ret_h = (_c_h[-1] / _c_h[-6] - 1.0) * 100.0 if _c_h[-6] > 0 else 0.0
                    except Exception:
                        pass
                _ml_feats_h = {
                    "entry_rsi14":           rsi14,
                    "entry_cci14":           float(_ind_h.get("cci14", 0.0)),
                    "entry_atr_pct":         float(_ind_h.get("atr_pct", 0.025)),
                    "entry_bb_pct":          float(_ind_h.get("bb_pct", 0.5)),
                    "entry_ma20_dist":       float(_ind_h.get("ma20_dist", 0.0)),
                    "entry_macd_hist":       float(_ind_h.get("macd_hist", 0.0)),
                    "entry_align_s":         float(_ind_h.get("align_s", 0.5)),
                    "entry_macd_s":          float(_ind_h.get("macd_s", 0.5)),
                    "entry_vol_ratio":       vol_ratio,
                    "entry_weekly_tf":       float(_ind_h.get("weekly_tf", 0.5)),
                    "entry_monthly_tf":      float(_ind_h.get("monthly_tf", 0.5)),
                    "entry_global_idx":      float(getattr(self._market_ctx, "global_index", 1.0)) if self._market_ctx else 1.0,
                    "entry_sector_s":        float(getattr(self._market_ctx, "sector_sentiment", {}).get(ticker, 0.5)) if self._market_ctx else 0.5,
                    "entry_vix_proxy":       float(getattr(self._market_ctx, "vix_proxy", 20.0)) if self._market_ctx else 20.0,
                    "entry_vix_regime":      int(float(getattr(self._market_ctx, "vix_regime", 1))) if self._market_ctx else 1,
                    "entry_sector_rel_5d":   0.0,
                    "entry_rsi_slope5":      _rsi_s5_h,
                    "entry_vol_trend":       _vol_tr_h,
                    "entry_ks_rel_str5":     _ks_h,
                    "entry_consec_down":     float(_cd_h),
                    "entry_stoch_k14":       float(_ind_h.get("stoch_k14", 50.0)),
                    "entry_60d_low_dist_pct":  _60l_h,
                    "entry_60d_high_dist_pct": _60h_h,
                    "entry_candle_body_pct":   _cbody_h,
                    "entry_5d_return_pct":     _5ret_h,
                    "entry_weekday":           float((getattr(settings, "BACKTEST_DATE", None) or _dt_h.date.today()).weekday()),
                    "rsi_cci_cross":           float(rsi14 < 50.0 and float(_ind_h.get("cci14", 0.0)) < -80.0),
                }
                _ml_prob_h = self._ml_ensemble.predict_prob(_ml_feats_h)
                _ml_thr_h  = float(getattr(settings, "HUNTER_ML_META_THRESHOLD", 0.45))
                if _ml_prob_h < _ml_thr_h:
                    bd.confidence = 0.0
                    bd.reason = (
                        f"Trigger: HUNTER_ML_META_GATE | Stance: PASS | "
                        f"Detail: ml_prob={_ml_prob_h:.3f}<{_ml_thr_h:.2f} "
                        f"ML메타게이트 차단 (rr_hit<1.5x 예측)"
                    )
                    bd.dialogue = ""
                    return 0.0, bd
                bd.positives.append(f"ML메타게이트 통과 (p={_ml_prob_h:.2f}>={_ml_thr_h:.2f})")
            except Exception as _ml_err_h:
                logger.debug(f"[HunterAI] ML메타게이트 오류 무시: {_ml_err_h}")

        bd.dialogue = ""   # LLM이 reason 데이터로부터 자유창작 — Python이 채우지 않음

        return float(raw), bd

    # ── Static signal helpers ───────────────────────────────────────────────────

    @staticmethod
    def _get_prices(data: pd.DataFrame) -> pd.Series:
        if "close" in data.columns:
            return data["close"].astype(float).dropna()
        return data["price"].astype(float).dropna()

    @staticmethod
    def _compute_signals(
        data: pd.DataFrame, prices: pd.Series
    ) -> Tuple[float, float, float, bool]:
        """
        (vol_ratio, gap_pct, rsi14, gap_up) 계산 — look-ahead-free.

        vol_ratio : today_vol / 10d avg (EOD)
        gap_pct   : (today_open / yesterday_close − 1) × 100  ← look-ahead-free
        rsi14     : RSI-14 on prices.iloc[:-1]  (T-1 종가 기준)  ← look-ahead-free
        gap_up    : today_open > yesterday_close  ← look-ahead-free
        절대 예외를 올리지 않음 — 계산 실패 시 중립값 반환.
        """
        # ── 1) Volume ratio: today / 10d avg ──────────────────────────────────
        try:
            vol         = data["volume"].astype(float)
            vol_now     = float(vol.iloc[-1])
            vol_10d_avg = float(vol.iloc[-11:-1].mean()) if len(vol) >= 11 else vol_now
            vol_ratio   = vol_now / vol_10d_avg if vol_10d_avg > 0 else 1.0
        except Exception:
            vol_ratio = 1.0

        # ── 2) Gap pct: 개장갭 등락률 (오늘 시가 / 전일 종가 − 1) ─────────────
        # [Look-ahead-free] 오늘 종가 미사용. 장 시작 시점에 이미 알 수 있는 값.
        try:
            if "open" in data.columns and len(prices) >= 2:
                open_now   = float(data["open"].astype(float).iloc[-1])
                prev_close = float(prices.iloc[-2])
                gap_pct    = (open_now / prev_close - 1.0) * 100.0 if prev_close > 0 else 0.0
            elif len(prices) >= 2:
                gap_pct = (float(prices.iloc[-1]) / float(prices.iloc[-2]) - 1.0) * 100.0
            else:
                gap_pct = 0.0
        except Exception:
            gap_pct = 0.0

        # ── 3) RSI-14: T-1 종가 기준 (오늘 종가 제외) ────────────────────────
        # [Look-ahead-free] 장 시작 전 이미 확정된 RSI만 사용.
        # loss=0 이면 RS=∞ → RSI=100 (전부 상승 구간); gain=0 이면 RSI=0 처리.
        try:
            prices_t1 = prices.iloc[:-1]   # 오늘 종가 제외
            delta    = prices_t1.diff()
            gain_avg = delta.clip(lower=0).rolling(14).mean()
            loss_avg = (-delta.clip(upper=0)).rolling(14).mean()
            g = float(gain_avg.iloc[-1])
            l = float(loss_avg.iloc[-1])
            if np.isnan(g) or np.isnan(l):
                rsi14 = 50.0
            elif l == 0.0:
                rsi14 = 100.0 if g > 0 else 50.0
            else:
                rsi14 = 100.0 - 100.0 / (1.0 + g / l)
        except Exception:
            rsi14 = 50.0

        # ── 4) Gap-up: 오늘 시가 > 전일 종가 ─────────────────────────────────
        # [Look-ahead-free] 양봉(Close>Open) 대신 갭업(Open>PrevClose) 사용.
        try:
            if "open" in data.columns and len(prices) >= 2:
                open_now   = float(data["open"].astype(float).iloc[-1])
                prev_close = float(prices.iloc[-2])
                gap_up     = open_now > prev_close
            else:
                gap_up = gap_pct > 0.0
        except Exception:
            gap_up = False

        return vol_ratio, gap_pct, rsi14, gap_up

    @staticmethod
    def _score_from_signals(
        vol_ratio:  float,
        chg_pct:    float,
        rsi14:      float,
        yangbong:   bool,
        vol_thresh: float = 1.5,
        chg_thresh: float = 3.0,
    ) -> float:
        """
        Pure function: 4개 신호 → [0, 100] 점수.
        4/4 통과 → 80 base + 20 bonus.
        3/4      → 35-55 (partial).
        2/4      → 5-30 (noise).
        ≤1/4     → 0.
        vol_thresh/chg_thresh: 레짐별 임계값 (기본값 = 원래 값 유지).
        """
        f_vol      = vol_ratio >= vol_thresh
        f_chg      = chg_pct  >= chg_thresh
        f_rsi      = 60.0 <= rsi14 <= 85.0
        f_yangbong = yangbong
        filters_passed = sum([f_vol, f_chg, f_rsi, f_yangbong])

        if filters_passed == 4:
            vol_s = max(0.0, min(1.0, (vol_ratio - 1.5) / 3.5))
            chg_s = max(0.0, min(1.0, (chg_pct  - 3.0) / 7.0))
            rsi_s = max(0.0, 1.0 - abs(rsi14 - 72.5) / 12.5)
            bonus = vol_s * 8.0 + chg_s * 7.0 + rsi_s * 5.0
            return round(80.0 + bonus, 2)

        if filters_passed == 3:
            v = min(1.0, vol_ratio / 5.0)
            c = min(1.0, max(0.0, chg_pct) / 8.0)
            r = max(0.0, 1.0 - abs(rsi14 - 72.5) / 25.0)
            y = 1.0 if yangbong else 0.0
            partial = v * 0.40 + c * 0.35 + r * 0.15 + y * 0.10
            return round(35.0 + partial * 20.0, 2)

        if filters_passed == 2:
            v = min(1.0, vol_ratio / 5.0)
            c = min(1.0, max(0.0, chg_pct) / 10.0)
            return round(5.0 + v * 15.0 + c * 10.0, 2)

        return 0.0

    @staticmethod
    def _character_voice(
        score:          float,
        vol_ratio:      float,
        rsi14:          float,
        chg_pct:        float,
        filters_passed: int,
    ) -> str:
        """
        HunterAI 캐릭터 목소리 — 아드레날린 중독 단타꾼.
        점수대별 공격적이고 빠른 템포의 대사 반환.
        """
        if score >= 95:
            return (
                f"불기둥이다! {vol_ratio:.1f}배 터졌다! RSI {rsi14:.0f} 완벽한 초입. "
                f"+{chg_pct:.1f}% 달리는 말에 올라탄다! 씨드 25% 지금 바로 투입!"
            )
        if score >= 88:
            return (
                f"왔다! 거래량 {vol_ratio:.1f}배, +{chg_pct:.1f}% 급등. "
                f"RSI {rsi14:.0f} — 아직 과매수 아니다. 지금이 타이밍. 올라탄다!"
            )
        if score >= 80:
            return (
                f"브레이크아웃 확인. {vol_ratio:.1f}x 거래량에 +{chg_pct:.1f}%. "
                f"RSI {rsi14:.0f} 추세 구간. 25% 싣고 45분 타임컷 세팅."
            )
        if filters_passed == 3:
            return (
                f"아쉽다. {filters_passed}/4 통과. {vol_ratio:.1f}x 거래량이지만 "
                f"완벽하지 않다. 소규모 탐색 — 확인 후 추가 진입."
            )
        if filters_passed == 2:
            return f"아직 멀었다. 2/4 조건. 더 강한 신호가 올 때까지 기다린다."
        return "오늘은 내 날이 아니다. 손 놓고 기다린다."

    # ── Bottom-up momentum breakout scanner ────────────────────────────────────

    def _hunter_breakout_check(
        self,
        ticker: str,
        close:  pd.Series,
        open_:  pd.Series,
        high:   pd.Series,
        low:    pd.Series,
        volume: pd.Series,
    ) -> Optional[Tuple[float, str, str, ScoreBreakdown]]:
        """
        4개 하드 필터를 ta 라이브러리 RSI와 자체 수식으로 검증.
        4/4 통과 시 (score, reason, dialogue, bd) 반환, 아니면 None.
        """
        try:
            from ta.momentum import RSIIndicator
        except ImportError:
            logger.warning("[HunterAI] 'ta' library not installed — pip install ta")
            return None

        if len(close) < _MIN_BARS_HUNTER:
            return None

        rsi_series = RSIIndicator(close=close, window=14).rsi()
        rsi14      = float(rsi_series.iloc[-1])
        if np.isnan(rsi14):
            return None

        c_now   = float(close.iloc[-1])
        o_now   = float(open_.iloc[-1])
        vol_now = float(volume.iloc[-1])

        vol_10d_avg = float(volume.iloc[-11:-1].mean()) if len(volume) >= 11 else vol_now
        vol_ratio   = vol_now / vol_10d_avg if vol_10d_avg > 0 else 0.0

        prev_close = float(close.iloc[-2]) if len(close) >= 2 else c_now
        chg_pct    = (c_now / prev_close - 1.0) * 100.0 if prev_close > 0 else 0.0

        yangbong = c_now > o_now

        # 4 hard filters — 하나라도 실패하면 즉시 탈락
        if vol_ratio < 1.5:   return None
        if chg_pct   < 3.0:   return None
        if not (60.0 <= rsi14 <= 85.0): return None
        if not yangbong:               return None

        score = self._score_from_signals(vol_ratio, chg_pct, rsi14, yangbong)

        reason = (
            f"Trigger: MOMENTUM_BREAKOUT | Vol: {vol_ratio:.1f}x | RSI: {rsi14:.0f} "
            f"| ChgPct: {chg_pct:+.1f}% | Filters: 4/4 "
            f"| Size: 25% | SL: -2.0% | Trail: +3.0%/-1.5% | TCut: 45m "
            f"| Stance: RIDE_THE_WAVE"
        )

        vol_s = max(0.0, min(1.0, (vol_ratio - 1.5) / 3.5))
        chg_s = max(0.0, min(1.0, (chg_pct  - 3.0) / 7.0))
        rsi_s = max(0.0, 1.0 - abs(rsi14 - 72.5) / 12.5)

        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)
        bd.volume_expansion_contrib  = vol_s * 40.0
        bd.price_momentum_contrib    = chg_s * 35.0
        bd.global_sentiment_contrib  = rsi_s * 15.0
        bd.sector_momentum_contrib   = 10.0   # yangbong full credit
        bd.confidence  = min(1.0, 0.60 + vol_s * 0.25 + chg_s * 0.15)
        bd.reason      = reason
        bd.dialogue    = ""
        bd.decision    = "BUY"

        logger.debug(
            f"[HunterAI] \u2705 {ticker} 4\ud544\ud130 \ud1b5\uacfc | score={score:.1f} "
            f"Vol\xd7{vol_ratio:.1f} ChgPct={chg_pct:+.1f}% RSI={rsi14:.0f}"
        )

        return score, reason, "", bd

    def bottom_up_scan(
        self,
        session: str,
        context: Optional["GlobalMarketContext"] = None,
    ) -> List[Signal]:
        """
        Bottom-up 모멘텀 브레이크아웃 스캔 — HunterAI 전용 엣지.

        KoreaMarketScanner._fetch_all(LIQUID_UNIVERSE)로 OHLCV 수집 후
        4개 하드 필터를 통과한 종목만 Signal로 반환.
        TOP_N 상위 종목을 점수 내림차순으로 반환.
        실패 시 [] 반환 — 호출부 흐름 방해 없음.
        """
        from src.core.base_strategy import Signal as SignalCls
        from src.data.scanners.korea_market_scanner import (
            LIQUID_UNIVERSE, KoreaMarketScanner, TOP_N
        )

        logger.info(
            f"[HunterAI] scanning KR market... "
            f"({len(LIQUID_UNIVERSE)} tickers, session={session})"
        )

        # 백테스트 모드: KoreaMarketScanner 라이브 fetch 금지
        # top-down 신호(calculate_score)가 이미 표준 유니버스를 커버하므로 빈 리스트 반환
        from src.config.settings import BACKTEST_DATE as _BD_hunter
        if _BD_hunter is not None:
            logger.info("[HunterAI] 백테스트 모드 — bottom_up_scan 스킵 (top-down 유니버스 사용)")
            return []

        try:
            raw_data = KoreaMarketScanner()._fetch_all(LIQUID_UNIVERSE)
        except Exception as exc:
            logger.error(f"[HunterAI] Bottom-up fetch failed: {exc}")
            return []

        signals: List[Signal] = []

        for ticker, df in raw_data.items():
            if len(df) < _MIN_BARS_HUNTER:
                continue

            close_col = (
                "close" if "close" in df.columns else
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

            result = self._hunter_breakout_check(ticker, close, open_, high, low, volume)
            if result is None:
                continue

            score, reason, _, bd = result

            sig = SignalCls(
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
            logger.info(
                f"[HunterAI] Bottom-up scan \u2192 {len(signals)} breakout signals: {summary}"
            )
        else:
            logger.info(
                "[HunterAI] Bottom-up scan \u2192 4\ud544\ud130 \ud1b5\uacfc \uc885\ubaa9 \uc5c6\uc74c "
                "(\uc2dc\uc7a5 \ucde8\uc57d \ub610\ub294 \uc885\ubaa9 \ubd80\uc871)"
            )

        return signals
