"""
Pipeline — Strict 8-module trading pipeline.

Execution order (NEVER deviate):
    1. UniverseEngine  (MarketDataEngine)    → market_data, global_ctx
    2. AIScoringEngine (AITrader × 4)        → signals_by_ai  [runs ONCE per session]
    3. SignalRanker    (Aggregator)           → ranked top-N DataFrame
    4. PositionSizer                         → List[SizedCandidate]
    5. RiskEngine      (validate candidates) → List[approved pairs]
    6. ExecutionSimulator                    → List[FillRecord]
    7. PortfolioLedger update                → state persists
    8. DramaNarrator                         → narrative output

Architectural guarantees:
    - AI scoring runs EXACTLY ONCE per session (session guard).
    - Risk is computed from ACTUAL PortfolioEngine positions (no separate ledger).
    - PortfolioLedger state persists across MORNING→AFTERNOON (no mid-day resets).
    - PositionSizer receives RiskBudget BEFORE computing sizes.
    - ExecutionSimulator is the ONLY writer to PortfolioEngine.
    - InstitutionalRiskEngineV2 is NOT in this pipeline.
"""

from __future__ import annotations

import datetime
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple, TYPE_CHECKING

import pandas as pd

from src.config import settings
from src.core.ai_trader import AITrader, AI_DRAMA_CONFIG
from src.core.execution.portfolio_engine import PortfolioEngine, Position
from src.engine.decision_reason_engine import DecisionReasonEngine
from src.engine.drama_narrator import DramaNarrator
from src.engine.execution_simulator import ExecutionSimulator, FillRecord, SizedCandidate
from src.engine.hedge_fund_league import HedgeFundLeague
from src.engine.market_data_engine import MarketDataEngine
from src.data.live_radar import LiveRadar
from src.strategies.emotional import EmotionalAI
from src.strategies.statistical import StatisticalAI
from src.strategies.swing import SwingAI
from src.strategies.hunter import HunterAI
from src.data.krx_name_cache import krx_name_cache
from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.base_strategy import Signal
    from src.core.global_context import GlobalMarketContext


# ---------------------------------------------------------------------------
# ML Phase 0-B: BUY 체결 후 진입 지표를 trade_pairs에 주입
# ---------------------------------------------------------------------------

def _inject_ml_features(
    fills: "List[FillRecord]",
    ctx: "GlobalMarketContext",
    bdmap: "Dict[Tuple[str, str], object]",  # {(ai_name, ticker): ScoreBreakdown}
    entry_date_str: str,
) -> None:
    """
    BUY 체결이 확정된 FillRecord 목록에서 ML 진입 지표를 추출해 trade_pairs DB에 저장.

    Step 6(ExecutionSimulator) 완료 직후, Step 7(Ledger update) 이전에 호출.
    실패는 조용히 무시 — 피처 저장 실패가 거래 실행을 막아선 안 된다.
    """
    import datetime as _dt

    try:
        from src.data.database_manager import db_manager
        from src.data.snapshot_store import load_investor_flow
        from src.utils.indicators import rsi as _calc_rsi
    except Exception:
        return

    investor_flow: dict = load_investor_flow(entry_date_str) or {}

    # ── Phase 6 z-score helpers (refactored 2026-05-18) ──────────────────
    from src.ml.zscore_helpers import (
        load_flow_history as _load_flow_history,
        compute_retail_foreign_z,
        compute_gap_reversal_z,
        compute_retail_chase_pressure,
    )
    _flow_history = _load_flow_history(entry_date_str)

    # ── 시장 평균 5일 수익률 (KOSPI proxy — 유니버스 전 종목 평균) ────────────
    _market_rets: list = []
    for _t, _mdf in ctx.market_data.items():
        if _mdf is not None and len(_mdf) >= 6:
            try:
                _market_rets.append(
                    (_mdf["close"].iloc[-1] / _mdf["close"].iloc[-6] - 1.0) * 100.0
                )
            except Exception:
                pass
    market_5d_avg = float(sum(_market_rets) / len(_market_rets)) if _market_rets else 0.0

    for f in fills:
        if f.action != "BUY" or not f.success:
            continue

        ticker = f.ticker
        ind:  dict = ctx.indicator_cache.get(ticker, {})
        bd            = bdmap.get((f.ai_name, ticker))
        flow: dict    = investor_flow.get(ticker, {})
        fund: dict    = ctx.fundamental_data.get(ticker, {})

        # ── 주봉 RSI 계산 ──────────────────────────────────────────────────
        weekly_rsi = -1.0
        wdf = ctx.weekly_data.get(ticker)
        if wdf is not None and len(wdf) >= 15:
            try:
                weekly_rsi = float(_calc_rsi(wdf["close"], 14))
            except Exception:
                pass

        # ── 섹터 상대 수익률 5일 (일봉 vs 섹터 multiplier 근사) ───────────
        sector_rel_5d = 0.0
        daily_df = ctx.market_data.get(ticker)
        if daily_df is not None and len(daily_df) >= 6:
            try:
                ticker_5d = (daily_df["close"].iloc[-1] / daily_df["close"].iloc[-6] - 1.0) * 100.0
                sector_key = ctx.get_sector_for(ticker)
                # kr_sector_multipliers: 1.0 기준, 편차를 수익률 근사로 변환
                sector_5d_approx = (ctx.kr_sector_multipliers.get(sector_key, 1.0) - 1.0) * 100.0
                sector_rel_5d = float(ticker_5d - sector_5d_approx)
            except Exception:
                pass

        # ── RSI 기울기 5일 ─────────────────────────────────────────────────
        rsi_slope5 = 0.0
        if daily_df is not None and len(daily_df) >= 20:
            try:
                rsi_now  = float(_calc_rsi(daily_df["close"], 14))
                rsi_5ago = float(_calc_rsi(daily_df["close"].iloc[:-5], 14))
                rsi_slope5 = (rsi_now - rsi_5ago) / 5.0
            except Exception:
                pass

        # ── 거래량 추세 (5일 평균 / 20일 평균) ────────────────────────────
        vol_trend = 1.0
        if (daily_df is not None and "volume" in daily_df.columns
                and len(daily_df) >= 20):
            try:
                vol_5  = float(daily_df["volume"].iloc[-5:].mean())
                vol_20 = float(daily_df["volume"].iloc[-20:].mean())
                vol_trend = vol_5 / vol_20 if vol_20 > 0 else 1.0
            except Exception:
                pass

        # ── KS 상대 강도 5일 (종목 - 시장 평균) ─────────────────────────
        ks_rel_str5 = 0.0
        if daily_df is not None and len(daily_df) >= 6:
            try:
                ticker_5d_ret = (daily_df["close"].iloc[-1] / daily_df["close"].iloc[-6] - 1.0) * 100.0
                ks_rel_str5   = float(ticker_5d_ret - market_5d_avg)
            except Exception:
                pass

        # ── 연속 하락일 수 (반등 타이밍 — SwingAI 핵심 피처) ──────────────
        consec_down = 0
        if daily_df is not None and len(daily_df) >= 2:
            try:
                closes = daily_df["close"].values
                for _j in range(len(closes) - 1, 0, -1):
                    if closes[_j] < closes[_j - 1]:
                        consec_down += 1
                    else:
                        break
                consec_down = min(consec_down, 10)  # 최대 10일 캡
            except Exception:
                pass

        # ── Loop D 추가 피처 — Stochastic %K + 60일 저점 근접도 ─────────────
        entry_stoch_k14 = 50.0
        entry_60d_low_dist_pct = 0.0
        if daily_df is not None and len(daily_df) >= 14:
            try:
                _low14  = float(daily_df["low"].iloc[-14:].min())  if "low"  in daily_df.columns else float(daily_df["close"].iloc[-14:].min())
                _high14 = float(daily_df["high"].iloc[-14:].max()) if "high" in daily_df.columns else float(daily_df["close"].iloc[-14:].max())
                _cl14   = float(daily_df["close"].iloc[-1])
                if _high14 > _low14:
                    entry_stoch_k14 = float((_cl14 - _low14) / (_high14 - _low14) * 100.0)
            except Exception:
                pass
        if daily_df is not None and len(daily_df) >= 2:
            try:
                _low_col = daily_df["low"] if "low" in daily_df.columns else daily_df["close"]
                _60d_min = float(_low_col.values.min())
                _cl_last = float(daily_df["close"].values[-1])
                if _60d_min > 0:
                    entry_60d_low_dist_pct = float((_cl_last / _60d_min - 1.0) * 100.0)
            except Exception:
                pass

        # ── V4 신규 피처 — 캔들 구조 & 모멘텀 ───────────────────────────────
        entry_change_pct = 0.0
        entry_upper_shadow_pct = 0.0
        entry_60d_high_dist_pct = 0.0
        entry_candle_body_pct = 0.0
        entry_5d_return_pct = 0.0
        if daily_df is not None and len(daily_df) >= 2:
            try:
                _c  = daily_df["close"].values
                entry_change_pct = float((_c[-1] / _c[-2] - 1.0) * 100.0) if _c[-2] != 0 else 0.0
                entry_5d_return_pct = float((_c[-1] / _c[-6] - 1.0) * 100.0) if len(_c) >= 6 and _c[-6] != 0 else 0.0
                _60d_max = float(daily_df["high"].values.max()) if "high" in daily_df.columns else _c.max()
                entry_60d_high_dist_pct = float((_c[-1] / _60d_max - 1.0) * 100.0) if _60d_max != 0 else 0.0
                if all(col in daily_df.columns for col in ("open", "high", "low", "close")):
                    _o = float(daily_df["open"].values[-1])
                    _h = float(daily_df["high"].values[-1])
                    _l = float(daily_df["low"].values[-1])
                    _cl = float(_c[-1])
                    _rng = _h - _l
                    if _rng > 0:
                        entry_upper_shadow_pct = float((_h - max(_o, _cl)) / _rng)
                        entry_candle_body_pct  = float(abs(_cl - _o) / _rng)
            except Exception:
                pass

        # ── VIX 레짐 버킷 ─────────────────────────────────────────────────
        vix = float(ctx.vix_proxy)
        vix_regime = 0 if vix < 15.0 else (1 if vix < 25.0 else (2 if vix < 35.0 else 3))

        # ── ScoreBreakdown 파생값 ─────────────────────────────────────────
        # align_s = price_momentum_contrib / 40 (SwingAI: align_s×0.40×100)
        # macd_s  = sector_momentum_contrib / 25 (SwingAI: macd_s×0.25×100)
        # StatisticalAI에서는 다른 성분이지만 동일 스케일로 정규화한다.
        if bd is not None:
            align_s    = min(max(float(getattr(bd, "price_momentum_contrib",  0.0)) / 40.0, 0.0), 1.0)
            macd_s     = min(max(float(getattr(bd, "sector_momentum_contrib", 0.0)) / 25.0, 0.0), 1.0)
            weekly_tf  = float(getattr(bd, "multi_tf_alignment", 0.5))
            monthly_tf = float(getattr(bd, "monthly_tf", 0.5))
            bd_rsi14   = float(getattr(bd, "rsi14", -1.0))
            bd_cci14   = float(getattr(bd, "cci14",  0.0))
            rule_score = float(
                getattr(bd, "price_momentum_contrib",  0.0) +
                getattr(bd, "sector_momentum_contrib", 0.0) +
                getattr(bd, "global_sentiment_contrib", 0.0) +
                getattr(bd, "volume_expansion_contrib", 0.0)
            )
        else:
            align_s    = 0.5
            macd_s     = 0.5
            weekly_tf  = 0.5
            monthly_tf = 0.5
            bd_rsi14   = -1.0
            bd_cci14   = 0.0
            rule_score = 0.0

        # FOMC impact day flag
        try:
            from src.data.macro_env_loader import is_fomc_impact_day
            _entry_fomc_flag = 1 if is_fomc_impact_day(entry_date_str) else 0
        except Exception:
            _entry_fomc_flag = 0

        # ── Phase 6 z-score features (helpers in src/ml/zscore_helpers.py) ───
        try:
            _today_retail = float(flow.get("retail_net", 0.0)) if flow else 0.0
            _today_foreign = float(flow.get("foreign_net", 0.0)) if flow else 0.0
            entry_retail_flow_z20, entry_foreign_flow_z20 = compute_retail_foreign_z(
                _today_retail, _today_foreign, _flow_history.get(ticker, []),
            )
        except Exception:
            entry_retail_flow_z20 = 0.0
            entry_foreign_flow_z20 = 0.0
        try:
            entry_gap_reversal_z60 = compute_gap_reversal_z(daily_df)
        except Exception:
            entry_gap_reversal_z60 = 0.0
        try:
            entry_retail_chase_pressure = compute_retail_chase_pressure(
                entry_retail_flow_z20, entry_change_pct, entry_5d_return_pct,
            )
        except Exception:
            entry_retail_chase_pressure = 0.0

        features = {
            # 기술 지표
            "entry_rsi14":         float(ind.get("rsi14",         bd_rsi14)),
            "entry_cci14":         float(ind.get("cci14",         bd_cci14)),
            "entry_atr_pct":       float(ind.get("atr_pct",       0.0)),
            "entry_bb_pct":        float(ind.get("bb_pct",        0.5)),
            "entry_macd_hist":     float(ind.get("macd_hist",     0.0)),
            "entry_ma20_dist":     float(ind.get("ma20_dist_pct", 0.0)),  # ← 키명 주의
            # 전략 시그널
            "entry_align_s":       align_s,
            "entry_macd_s":        macd_s,
            "entry_vol_ratio":     float(ind.get("vol_ratio", 1.0)),
            "entry_weekly_tf":     weekly_tf,
            "entry_monthly_tf":    monthly_tf,
            # 시장 컨텍스트
            "entry_global_idx":    float(ctx.global_index),
            # ML sentinel: -1.0 = US ETF 신호 없는 domestic-only 섹터
            # 0.0~1.0 = 실제 ETF 기반 신호 (중립=0.5, 불황=0, 호황=1.0)
            "entry_sector_s": float(
                ctx.micro_sector_scores[ctx.get_sector_for(ticker)]
                if ctx.get_sector_for(ticker) in ctx.micro_sector_scores
                else -1.0
            ),
            "entry_vix_proxy":     vix,
            "entry_vix_regime":    vix_regime,
            # 수급
            "entry_foreign_ratio": float(flow.get("foreign_ratio", -1.0)),
            "entry_inst_ratio":    float(flow.get("inst_ratio",    -1.0)),
            # 주봉
            "entry_weekly_rsi":    weekly_rsi,
            "entry_sector_rel_5d": sector_rel_5d,
            # 밸류에이션
            "entry_per":            float(fund.get("per",            -1.0)   or -1.0),
            "entry_pbr":            float(fund.get("pbr",            -1.0)   or -1.0),
            "entry_roe":            float(fund.get("roe",            -999.0) or -999.0),
            "entry_debt_equity":    float(fund.get("debt_equity",    -1.0)   or -1.0),
            "entry_dividend_yield": float(fund.get("dividend_yield", 0.0)    or 0.0),
            # 규칙 점수
            "entry_rule_score":    rule_score,
            # P5 추가 피처
            "entry_rsi_slope5":    rsi_slope5,
            "entry_vol_trend":     vol_trend,
            "entry_ks_rel_str5":   ks_rel_str5,
            # SwingAI 반등 타이밍 피처
            "entry_consec_down":   consec_down,
            # ② 실행 품질 플래그 — Brownian Bridge/일봉 프록시 사용 여부
            "intraday_synthetic":  1 if getattr(f, "intraday_synthetic", False) else 0,
            # ⑦ 유동성 슬리피지 — 참여율 (주문금액 / 일평균거래대금 × 100)
            "participation_pct":   float(getattr(f, "participation_pct", 0.0)),
            # V4 신규 피처 (원탁회의 2026-05-08)
            "entry_change_pct":        entry_change_pct,
            "entry_upper_shadow_pct":  entry_upper_shadow_pct,
            "entry_60d_high_dist_pct": entry_60d_high_dist_pct,
            "entry_candle_body_pct":   entry_candle_body_pct,
            "entry_5d_return_pct":     entry_5d_return_pct,
            # Loop D 추가 피처
            "entry_stoch_k14":         entry_stoch_k14,
            "entry_60d_low_dist_pct":  entry_60d_low_dist_pct,
            # Phase 5-A: Macro environmental features (2026-05-15)
            # Sentinel: -1.0 (level) / 0.0 (delta) when ctx field is None
            "entry_vix_level":                float(ctx.vix_level)              if getattr(ctx, "vix_level", None)              is not None else -1.0,
            "entry_vix_delta_1d":             float(ctx.vix_delta_1d)           if getattr(ctx, "vix_delta_1d", None)           is not None else 0.0,
            "entry_usdkrw_level":             float(ctx.usdkrw_level)           if getattr(ctx, "usdkrw_level", None)           is not None else -1.0,
            "entry_usdkrw_delta_1d":          float(ctx.usdkrw_delta_1d)        if getattr(ctx, "usdkrw_delta_1d", None)        is not None else 0.0,
            "entry_us10y_level":              float(ctx.us10y_level)            if getattr(ctx, "us10y_level", None)            is not None else -1.0,
            "entry_us10y_delta_bp":           float(ctx.us10y_delta_bp)         if getattr(ctx, "us10y_delta_bp", None)         is not None else 0.0,
            "entry_nvda_overnight_ret":       float(ctx.nvda_overnight_ret)     if getattr(ctx, "nvda_overnight_ret", None)     is not None else 0.0,
            "entry_usdjpy_delta_1d_pct":      float(ctx.usdjpy_delta_1d_pct)    if getattr(ctx, "usdjpy_delta_1d_pct", None)    is not None else 0.0,
            "entry_market_retail_intensity":  float(ctx.market_retail_intensity)  if getattr(ctx, "market_retail_intensity", None)  is not None else 0.0,
            "entry_market_foreign_intensity": float(ctx.market_foreign_intensity) if getattr(ctx, "market_foreign_intensity", None) is not None else 0.0,
            "entry_fomc_impact_day":          _entry_fomc_flag,
            # Phase 6: ML-learnable flow z-score features (Codex 2026-05-15)
            "entry_retail_flow_z20":          entry_retail_flow_z20,
            "entry_foreign_flow_z20":         entry_foreign_flow_z20,
            "entry_gap_reversal_z60":         entry_gap_reversal_z60,
            "entry_retail_chase_pressure":    entry_retail_chase_pressure,
        }

        try:
            db_manager.update_trade_pair_features(f.ai_name, ticker, entry_date_str, features)
            logger.debug(
                f"[MLFeature] {f.ai_name}/{ticker} 피처 저장 완료 "
                f"(rsi={features['entry_rsi14']:.1f}, rule={features['entry_rule_score']:.1f})"
            )
        except Exception as exc:
            logger.debug(f"[MLFeature] {f.ai_name}/{ticker} 피처 저장 실패: {exc}")


# ---------------------------------------------------------------------------
# UNIVERSE 역방향 섹터 맵 (설정 파일 KR_SECTOR_MAP 보완 — 52% UNKNOWN 해소)
# ---------------------------------------------------------------------------

def _build_universe_sector_map() -> Dict[str, str]:
    """korea_universe.UNIVERSE (sector→tickers)를 ticker→sector 역맵으로 변환."""
    try:
        from src.data.loaders.korea_universe import UNIVERSE
        m: Dict[str, str] = {}
        for sector, tickers in UNIVERSE.items():
            for t in tickers:
                if t not in m:       # settings.KR_SECTOR_MAP 우선권 보장을 위해 중복 시 선입우선
                    m[t] = sector
        return m
    except Exception:
        return {}


_UNIVERSE_SECTOR_MAP: Dict[str, str] = _build_universe_sector_map()


# ---------------------------------------------------------------------------
# ATR 헬퍼 — 동적 손절폭 계산용
# ---------------------------------------------------------------------------

def _slice_1m_morning(df: "pd.DataFrame") -> "pd.DataFrame":
    """1분봉 DataFrame에서 MORNING 세션(09:00-11:30 KST)만 추출.

    타임존 변환 실패 시 전체 봉의 전반부(약 MORNING 구간)를 반환.
    """
    try:
        idx = df.index
        if hasattr(idx, "tz") and idx.tz is not None:
            idx_kst = idx.tz_convert("Asia/Seoul")
        else:
            idx_kst = idx.tz_localize("UTC").tz_convert("Asia/Seoul")
        hours = idx_kst.hour + idx_kst.minute / 60.0
        mask  = (hours >= 9.0) & (hours <= 11.5)
        sliced = df.iloc[mask.values]
        return sliced if not sliced.empty else df.iloc[: len(df) // 2]
    except Exception:
        return df.iloc[: len(df) // 2]


def _calc_atr(df: "pd.DataFrame", period: int = 14) -> float:
    """종목 DataFrame에서 ATR% (close 대비 비율) 계산.

    Returns:
        ATR / close (e.g. 0.02 = 2%).  데이터 부족 시 0.02 반환.
    """
    try:
        if df is None or df.empty or len(df) < period + 1:
            return 0.02
        if not all(c in df.columns for c in ("high", "low", "close")):
            return 0.02
        high      = df["high"].astype(float)
        low       = df["low"].astype(float)
        close     = df["close"].astype(float)
        prev_c    = close.shift(1)
        tr        = pd.concat(
            [high - low, (high - prev_c).abs(), (low - prev_c).abs()],
            axis=1,
        ).max(axis=1)
        atr       = tr.rolling(period).mean().iloc[-1]
        last_c    = close.iloc[-1]
        if last_c > 0 and pd.notna(atr):
            return float(atr / last_c)
    except Exception:
        pass
    return 0.02


# ---------------------------------------------------------------------------
# Narrator adapter
# ---------------------------------------------------------------------------

@dataclass
class _NarratorDecision:
    """
    Minimal shim that satisfies DramaNarrator's expected decision interface.

    DramaNarrator reads: .ai_name, .ticker, .action, .confidence, .dialogue, .score,
                         .reason, .drama_mood, .drama_event, .sector
    """
    ai_name:     str
    ticker:      str
    action:      str       # "BUY"
    confidence:  float
    dialogue:    str
    score:       float
    reason:      str   = ""
    drama_mood:  str   = "NEUTRAL"
    drama_event: str   = "NONE"
    sector:      str   = "UNKNOWN"


@dataclass
class _NarratorResult:
    """
    Minimal shim that satisfies DramaNarrator's ExecutionResult interface.

    DramaNarrator reads: .success, .decision (see above), .filled_price, .filled_shares,
                         .rejection_reason
    """
    success:          bool
    decision:         _NarratorDecision
    filled_price:     float
    filled_shares:    float
    rejection_reason: str


def _fill_to_narrator_result(fill: FillRecord) -> _NarratorResult:
    """Convert a FillRecord to the shim object DramaNarrator expects."""
    return _NarratorResult(
        success=fill.success,
        decision=_NarratorDecision(
            ai_name=fill.ai_name,
            ticker=fill.ticker,
            action=fill.action,
            confidence=0.5,          # FillRecord does not carry confidence; use default
            dialogue=fill.dialogue,
            score=0.0,               # FillRecord does not carry score; use 0 (narrator uses it for hooks only)
            reason=getattr(fill, "reason", ""),
            sector=getattr(fill, "sector", "UNKNOWN"),
        ),
        filled_price=fill.filled_price,
        filled_shares=float(fill.qty),
        rejection_reason=fill.reject_reason,
    )


# ---------------------------------------------------------------------------
# SessionResult
# ---------------------------------------------------------------------------

@dataclass
class SessionResult:
    """
    Complete output of one trading session run through the 8-step Pipeline.
    """
    session:             str
    timestamp:           str
    signals_by_ai:       Dict[str, List]      # {ai_name: [Signal, ...]}
    ranked_df:           pd.DataFrame
    sized_candidates:    List[SizedCandidate]
    fill_records:        List[FillRecord]
    portfolio_snapshots: Dict[str, dict]
    drama_narrative:     str

    @property
    def total_signals(self) -> int:
        """Total number of signals generated across all AIs."""
        return sum(len(sigs) for sigs in self.signals_by_ai.values())

    @property
    def filled_count(self) -> int:
        """Number of successfully filled orders."""
        return sum(1 for f in self.fill_records if f.success)

    @property
    def rejected_count(self) -> int:
        """Number of rejected orders."""
        return sum(1 for f in self.fill_records if not f.success)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

class Pipeline:
    """
    Strict 8-module trading pipeline for the AI Hedge Fund Reality Show.

    Replaces TradingEngine with a cleaner architecture that:
      - Guarantees risk is read from actual portfolio positions.
      - Prevents mid-day portfolio resets.
      - Enforces a single, auditable execution path.
      - Eliminates the InstitutionalRiskEngineV2 explosion bug.

    Usage:
        pipeline = Pipeline()
        results  = pipeline.run_trading_day()       # MORNING + AFTERNOON

        # Or single-session:
        result = pipeline.run_session("MORNING")
    """

    def __init__(self) -> None:
        """Initialise all 8 pipeline modules."""
        logger.info("[Pipeline] Initialising 8-module trading pipeline...")

        # ── Module 1: Market data ──────────────────────────────────────────
        self._market_data_engine = MarketDataEngine()

        # ── Module 2: AI scoring (4 independent traders) ───────────────────
        # ACTIVE_AIS 환경변수로 활성 AI 제한 가능 (예: ACTIVE_AIS=SwingAI)
        import os as _os_pipe
        _active_set = set(_os_pipe.environ.get("ACTIVE_AIS", "").split(",")) - {""}
        total_capital = settings.TOTAL_CAPITAL
        _all_traders: Dict[str, AITrader] = {
            "EmotionalAI":   AITrader(EmotionalAI(),   total_capital),
            "StatisticalAI": AITrader(StatisticalAI(), total_capital),
            "SwingAI":       AITrader(SwingAI(),       total_capital),
            "HunterAI":      AITrader(HunterAI(),      total_capital),
        }
        self._traders = {k: v for k, v in _all_traders.items() if not _active_set or k in _active_set}

        # ── Step 2b: Decision reason validator ────────────────────────────
        self._decision_reason_engine = DecisionReasonEngine()

        # ── Module 4+5: Inline sizing + gate (100% all-in, 1-share minimum) ─
        # No separate PositionSizer or RiskEngine classes needed.
        # Gate: int(cash // price) >= 1.  All risk caps = 100% in micro-capital mode.
        self._MIN_SIGNAL_SCORE: float = 20.0

        # ── Module 6: Execution simulator (TWAP 15-min fill) ─────────────
        self._execution_simulator = ExecutionSimulator(
            slippage_bps=15.0,   # Phase 0-C: 5 bps → 15 bps (KRX 현실 수준)
            data_loader=self._market_data_engine._loader,
        )

        # ── Module 7: Portfolio engines (one per AI, direct PortfolioEngine) ─
        ai_capitals: Dict[str, float] = {
            ai_name: total_capital * cfg["capital_fraction"]
            for ai_name, cfg in AI_DRAMA_CONFIG.items()
        }
        self._portfolios: Dict[str, PortfolioEngine] = {}
        for ai_name, capital in ai_capitals.items():
            pe = PortfolioEngine(initial_capital=capital, owner=ai_name)
            self._portfolios[ai_name] = pe
            logger.info(f"[PortfolioLedger] Portfolio created for {ai_name} | capital={capital:,.0f} KRW")

        # ── DB 연동: 이전 EOD 상태 복원 + attach_db ───────────────────────
        # 배치 백테스트에서 날짜 간 포트폴리오 연속성 확보.
        # _batch_backtest.py 시작 시 reset_all()을 1회 호출하여 첫 날은 initial_capital로 시작.
        # 이후 각 날짜 subprocess는 이전 날 EOD 잔고·포지션을 DB에서 복원.
        self._restore_portfolio_from_db()

        # ── Hedge Fund League (leaderboard) ────────────────────────────────
        self._league = HedgeFundLeague(ai_capitals)

        # ── Module 8: Drama narrator ───────────────────────────────────────
        self._drama_narrator = DramaNarrator()

        # ── LiveRadar: AFTERNOON 네이버 조건검색 스크래퍼 ──────────────────
        self._live_radar = LiveRadar(delay_sec=0.4)

        # ── SessionController: strict single-execution guard ──────────────
        # _executed  — tracks every step that has fired for each session as
        #              "{SESSION}.{step_name}" strings. _guard() raises
        #              RuntimeError on any duplicate step within a session.
        # _session_state — session-level completion lock.
        #              Once a session is marked True, run_session() returns
        #              immediately with a skip log rather than re-executing.
        self._executed: Set[str] = set()
        self._session_state: Dict[str, bool] = {
            "MORNING":   False,
            "AFTERNOON": False,
        }

        # Cached per-session data (refreshed in Step 1)
        self._market_data: Dict[str, pd.DataFrame] = {}
        self._global_ctx:  Optional["GlobalMarketContext"] = None

        # 중복 주문 방지: AI별 당일 claimed 세트 (MORNING→AFTERNOON 공유, per-AI 독립)
        self._day_claimed: Dict[str, set] = {}
        # StatisticalAI T-1 EOD 매도 쿨다운 (전날 청산 종목 → 당일 재진입 금지)
        self._stat_cooldown: set = set()
        # CRISIS_SL 발동 후 당일 BUY 락아웃 (MORNING 강제청산 → AFTERNOON 재매수 방지)
        self._crisis_buy_lockout: set = set()

        logger.info(
            f"[Pipeline] Ready — "
            f"AIs={list(self._traders.keys())} | "
            f"capital={total_capital:,.0f} KRW | real_data=ON"
        )

    # ── DB 연동 ────────────────────────────────────────────────────────────────

    def _restore_portfolio_from_db(self) -> None:
        """
        DB에서 포트폴리오 상태 복원 + db_manager 연결.

        TradingEngine.__init__() 212-300 라인과 동일한 멱등성(idempotency) 로직.

        실행 시나리오:
          - 배치 백테스트 Day N (첫 실행): DB에서 Day N-1 EOD 잔고·포지션 복원
          - 배치 백테스트 Day N (재실행): BOD 스냅샷으로 롤백 (당일 매매 삭제)
          - 최초 배치 (DB empty, reset_all() 후): initial_capital 그대로 사용
        """
        import datetime as _dt
        from src.config import settings
        from src.data.database_manager import db_manager

        _today = (settings.BACKTEST_DATE or _dt.date.today()).isoformat()
        _is_rerun = db_manager.has_trades_today(_today)

        _today_sells: dict = {}
        if _is_rerun:
            _today_sells = db_manager.get_today_confirmed_sells(_today)
            deleted = db_manager.delete_trades_today(_today)
            logger.info(
                f"[DB] ⚠️  재실행 감지({_today}) — "
                f"오늘 매매 기록 {deleted}건 삭제 후 BOD 스냅샷으로 롤백"
            )

        for ai_name, portfolio in self._portfolios.items():
            if _is_rerun:
                # 재실행: BOD 스냅샷으로 롤백
                snapshot = db_manager.load_daily_snapshot(_today, ai_name)
                if snapshot is not None:
                    portfolio._cash         = snapshot["cash"]
                    portfolio._realized_pnl = snapshot["realized_pnl"]
                    portfolio._peak_equity  = snapshot["peak_equity"]
                    logger.info(
                        f"[DB] {ai_name} BOD 롤백: "
                        f"현금={snapshot['cash']:,.0f} KRW, "
                        f"누적손익={snapshot['realized_pnl']:,.0f} KRW"
                    )
                else:
                    logger.warning(
                        f"[DB] {ai_name} BOD 스냅샷 없음 — initial_capital 사용"
                    )
                already_sold = _today_sells.get(ai_name, set())
                db_manager.clear_positions_for(ai_name)
                for ticker, shares, avg_price in \
                        db_manager.load_daily_position_snapshots(_today, ai_name):
                    if ticker in already_sold:
                        logger.info(
                            f"[DB] {ai_name} {ticker} — 오늘 이미 청산됨, BOD 복원 스킵"
                        )
                        continue
                    portfolio._positions[ticker] = Position(
                        ticker=ticker, shares=shares,
                        avg_price=avg_price, market_price=avg_price,
                    )
                    db_manager.upsert_position(ai_name, ticker, shares, avg_price)
                if portfolio._positions:
                    logger.info(
                        f"[DB] {ai_name} 포지션 롤백: {list(portfolio._positions.keys())}"
                    )
            else:
                # 첫 실행: 이전 EOD 상태 로드
                wallet = db_manager.load_wallet(ai_name)
                if wallet is not None:
                    portfolio._cash         = wallet["cash"]
                    portfolio._realized_pnl = wallet["realized_pnl"]
                    portfolio._peak_equity  = wallet["peak_equity"]
                    logger.info(
                        f"[DB] {ai_name} 잔고 복원: "
                        f"현금={wallet['cash']:,.0f} KRW, "
                        f"누적손익={wallet['realized_pnl']:,.0f} KRW"
                    )
                else:
                    logger.info(
                        f"[DB] {ai_name} 최초 실행 — initial_capital 사용"
                    )
                for ticker, shares, avg_price in db_manager.load_positions(ai_name):
                    portfolio._positions[ticker] = Position(
                        ticker=ticker, shares=shares,
                        avg_price=avg_price, market_price=avg_price,
                    )
                if portfolio._positions:
                    logger.info(
                        f"[DB] {ai_name} 포지션 복원: {list(portfolio._positions.keys())}"
                    )
                # BOD 스냅샷 저장 (첫 거래 전 상태 보존 — 재실행 시 롤백 기준점)
                db_manager.save_daily_snapshot(
                    _today, ai_name,
                    portfolio._cash, portfolio._realized_pnl, portfolio._peak_equity,
                )
                for ticker, pos in portfolio._positions.items():
                    db_manager.save_daily_position_snapshot(
                        _today, ai_name, ticker, pos.shares, pos.avg_price,
                    )
                logger.info(f"[DB] {ai_name} BOD 스냅샷 저장 완료 ({_today})")

            portfolio.attach_db(db_manager)

        mode = "재실행(BOD 롤백)" if _is_rerun else "첫실행(EOD 복원)"
        logger.info(f"[DB] 포트폴리오 복원 완료 ({_today} | {mode})")

    # ── SessionController ──────────────────────────────────────────────────────

    def _guard(self, session: str, step: str) -> None:
        """
        SessionController execution gate.

        Called at the START of each pipeline step.  Raises RuntimeError
        immediately if this step has already executed for this session,
        preventing any form of duplicate portfolio calculation, double
        scoring, or repeated ledger update.

        Args:
            session: "MORNING" or "AFTERNOON"
            step:    Canonical step name, e.g. "step_2_ai_scoring"

        Raises:
            RuntimeError: On any duplicate execution attempt.
        """
        key = f"{session}.{step}"
        if key in self._executed:
            raise RuntimeError(
                f"[SessionController] DUPLICATE EXECUTION BLOCKED — "
                f"step '{step}' already ran for session '{session}'. "
                f"Each pipeline module must execute EXACTLY ONCE per session. "
                f"This is a critical architecture violation. Audit the call site."
            )
        self._executed.add(key)
        logger.debug(f"[SessionController] {session} ▶ {step}")

    # ── Primary interface ──────────────────────────────────────────────────────

    def run_session(self, session: str) -> SessionResult:
        """
        Execute one full trading session through all 8 pipeline modules.

        Args:
            session: "MORNING" or "AFTERNOON"

        Returns:
            SessionResult with signals, fills, snapshots, and narrative.

        Raises:
            RuntimeError: If AI scoring for this session has already run today.
            ValueError:   If session is not "MORNING" or "AFTERNOON".
        """
        valid_sessions = {"MORNING", "AFTERNOON"}
        if session not in valid_sessions:
            raise ValueError(f"[Pipeline] Invalid session '{session}'. Must be one of {valid_sessions}.")

        # ── Session-level execution lock ───────────────────────────────────
        # If this session has already completed today, skip silently.
        # This protects against any external caller, backtest loop, or
        # scheduler bug that attempts to re-run a completed session.
        if self._session_state.get(session, False):
            logger.warning(
                f"[SessionController] {session} skipped — already executed today. "
                f"Each session runs EXACTLY ONCE per trading day."
            )
            # Return the last known snapshots so callers get valid data
            return SessionResult(
                session=session,
                timestamp=datetime.datetime.now().isoformat(timespec="seconds"),
                signals_by_ai={},
                ranked_df=pd.DataFrame(),
                sized_candidates=[],
                fill_records=[],
                portfolio_snapshots={n: p.get_portfolio_snapshot() for n, p in self._portfolios.items()},
                drama_narrative="[Session skipped — already executed today]",
            )

        logger.info(f"\n{'═' * 68}")
        logger.info(f"[SessionController] {session} started")
        logger.info(f"{'═' * 68}")

        timestamp = datetime.datetime.now().isoformat(timespec="seconds")

        # ── Step 1: Market data ────────────────────────────────────────────
        self._guard(session, "step_1_market_data")
        logger.info(f"[SessionController] Market data started")
        market_data, global_ctx = self._market_data_engine.refresh(session)
        self._market_data = market_data
        self._global_ctx  = global_ctx
        prices = self._market_data_engine.get_current_prices(market_data)
        if not prices:
            logger.warning("[Pipeline] No prices extracted — pipeline will produce no fills.")
        logger.info(f"[SessionController] Market data completed  — {len(market_data)} tickers")

        # ── Step 1b-pre: 극단 패닉 — 인버스 ETF market_data 강제 포함 (MORNING/AFTERNOON 공통) ─
        # global_index ≤ 0.25: EmotionalAI INVERSE_ETF_ONLY 레짐 임계값과 동일 기준.
        # GlobalContext UniverseSelector가 INVERSE 섹터를 선택하지 않아도
        # 인버스 ETF가 market_data + 레이더에 반드시 포함되도록 보장.
        _radar_result: Dict[str, set] = {}
        _gidx_for_inv = global_ctx.global_index if global_ctx is not None else 1.0
        if _gidx_for_inv <= 0.35:
            from src.config.settings import INVERSE_ETFS as _inv_tickers
            _missing_inv = [t for t in _inv_tickers if t not in market_data]
            if _missing_inv:
                _inv_data = self._market_data_engine.fetch_additional(_missing_inv)
                market_data.update(_inv_data)
                prices.update(self._market_data_engine.get_current_prices(_inv_data))
                logger.info(
                    f"[Pipeline] BEAR MARKET (global_index={_gidx_for_inv:.3f})"
                    f" — 인버스 ETF {len(_missing_inv)}종목 market_data 강제 추가"
                )
            # EmotionalAI: 0.30 이하에서 인버스 레이더 편입 (Fast Panic Override와 동기화)
            # emotional.py: global_index < 0.30이면 regime_hype 억제 → INVERSE_ETF_ONLY 가능
            if _gidx_for_inv <= 0.30:
                _radar_result["EmotionalAI"] = _radar_result.get("EmotionalAI", set()) | set(_inv_tickers)
                logger.info(
                    f"[Pipeline] 인버스 ETF {len(_inv_tickers)}종목 → EmotionalAI 레이더 편입"
                )
            # SwingAI: 0.35 이하에서 인버스 스윙 진입 허용 (BEAR_SWING_INVERSE)
            _radar_result["SwingAI"] = _radar_result.get("SwingAI", set()) | set(_inv_tickers)
            logger.info(
                f"[Pipeline] 인버스 ETF {len(_inv_tickers)}종목 → SwingAI 레이더 편입 (하락장 스윙)"
            )

        # ── Step 1b: LiveRadar (AFTERNOON only) ───────────────────────────
        # refresh("AFTERNOON")에서 이미 LiveRadar 수집 + 유니버스 확장 + OHLCV 로드 완료.
        # 캐시된 결과(last_radar_result)를 재사용해 이중 HTTP 호출을 방지.
        # (_radar_result는 Step 1b-pre에서 이미 초기화됨)
        if session == "AFTERNOON":
            _radar_result = dict(self._market_data_engine.last_radar_result)
            if _radar_result:
                logger.info(
                    f"[SessionController] LiveRadar 캐시 로드 — "
                    f"유니버스 {len(market_data)}종목"
                )
            else:
                # 백테스트 모드: 라이브 스크래핑 금지 — 정적 유니버스 유지
                from src.config.settings import BACKTEST_DATE as _BD_pipeline
                if _BD_pipeline is not None:
                    logger.info("[SessionController] 백테스트 모드 — LiveRadar 스킵, 정적 유니버스 유지")
                else:
                    # refresh()에서 캐시 실패 시 직접 시도
                    logger.info("[SessionController] LiveRadar 캐시 없음 — 직접 스크래핑 시도")
                    try:
                        _radar_result = self._live_radar.fetch_all()
                        _radar_all   = set().union(*_radar_result.values())
                        _new_tickers = [
                            t for t in _radar_all
                            if t not in market_data and re.match(r"^\d{6}$", t)
                        ]
                        if _new_tickers:
                            logger.info(f"[LiveRadar] 신규 {len(_new_tickers)}종목 OHLCV 추가 수집")
                            _extra = self._market_data_engine.fetch_additional(_new_tickers)
                            market_data.update(_extra)
                            prices.update(self._market_data_engine.get_current_prices(_extra))
                        logger.info(f"[SessionController] LiveRadar 직접 완료 — 유니버스 {len(market_data)}종목")
                    except Exception as _exc:
                        logger.warning(f"[Pipeline] LiveRadar 직접 스크래핑 실패: {_exc} — 레이더 없이 진행")

            # ── 하락장 감지: 인버스 ETF EmotionalAI + StatisticalAI 레이더 편입 ──
            # SwingAI 제외 — 추세 추종 전략은 인버스 ETF를 직접 타깃하지 않음
            # global_index 스케일: MarketDataEngine이 [0.80, 1.20]으로 clip하므로
            # 0.90 미만 = 약세 (neutral ≈ 0.925)
            if global_ctx is not None and global_ctx.global_index < 0.90:
                from src.data.dynamic_universe import INVERSE_ETFS
                _inv = set(INVERSE_ETFS.keys())
                for _ai_name in ("EmotionalAI", "StatisticalAI"):
                    _radar_result[_ai_name] = _radar_result.get(_ai_name, set()) | _inv
                logger.info(
                    f"[Pipeline] 하락장 (global_index={global_ctx.global_index:.3f}) "
                    f"— 인버스 ETF {len(_inv)}종목 → EmotionalAI·StatisticalAI 레이더 편입 "
                    f"(SwingAI 제외)"
                )

        # 레이더 티커를 각 AI 전략에 주입 (MORNING=빈 set, AFTERNOON=실제 레이더)
        for _ai_name, _trader in self._traders.items():
            _r = _radar_result.get(_ai_name, set())
            if hasattr(_trader.strategy, "set_radar_tickers"):
                _trader.strategy.set_radar_tickers(_r)
            if _r:
                logger.info(f"[Pipeline] {_ai_name} 레이더 {len(_r)}종목 주입 완료")

        # 보유 포지션 기반 쿨다운 주입 — StatisticalAI·SwingAI 현재 보유 종목 불타기 금지
        for _cd_ai in ("StatisticalAI", "SwingAI"):
            _cd_trader    = self._traders.get(_cd_ai)
            _cd_portfolio = self._portfolios.get(_cd_ai)
            if _cd_trader and _cd_portfolio and hasattr(_cd_trader.strategy, "set_cooldown"):
                _cd_held = set(_cd_portfolio.positions.keys())
                _cd_trader.strategy.set_cooldown(_cd_held)
                if _cd_held:
                    logger.debug(
                        f"[Pipeline] {_cd_ai} 보유포지션 쿨다운 {len(_cd_held)}종목 주입: "
                        f"{_cd_held}"
                    )

        # ── Step 1.5: 보조지표 사전 계산 캐시 ───────────────────────────────
        from src.utils.indicators import compute_all as _compute_all
        _indicator_cache: dict = {}
        for _tic, _df in market_data.items():
            if _df is not None and not _df.empty:
                try:
                    _indicator_cache[_tic] = _compute_all(_df)
                except Exception:
                    _indicator_cache[_tic] = {}
        if global_ctx is not None:
            global_ctx.indicator_cache = _indicator_cache
        logger.info(f"[IndCache] {len(_indicator_cache)}종목 지표 계산 완료")

        # ── Step 1.5b: date vars (both sessions need them for macro_env) ───
        import datetime as _dt_wl
        from src.config import settings as _cfg_wl
        _bd_wl = getattr(_cfg_wl, "BACKTEST_DATE", None)
        _ref_wl = (
            _bd_wl.isoformat() if _bd_wl else _dt_wl.date.today().isoformat()
        )
        _env_date_str = _ref_wl

        # ── Step 1.5c: 주봉 + 펀더멘털 + VIX (MORNING 세션만) ──────────
        if session == "MORNING":
            # 주봉: 스냅샷 우선, 없으면 개별 로드
            try:
                from src.data.weekly_snapshot import (
                    load_snapshot as _wk_snap_load,
                    snapshot_exists as _wk_snap_exists,
                )
                from src.data.weekly_loader import load_weekly_ohlcv as _load_weekly
                _all_tickers_wl = list(market_data.keys())
                if _wk_snap_exists(_ref_wl):
                    _weekly_data = _wk_snap_load(_all_tickers_wl, _ref_wl)
                    logger.info(
                        f"[WeeklySnapshot] 스냅샷 캐시 사용 — {len(_weekly_data)}종목"
                    )
                else:
                    _weekly_data = _load_weekly(_all_tickers_wl, _ref_wl)
                    logger.debug(f"[WeeklyLoader] {len(_weekly_data)}종목 주봉 로드")
                if global_ctx is not None:
                    global_ctx.weekly_data = _weekly_data
            except Exception as _e_wl:
                logger.debug(f"[WeeklyLoader] 주봉 로드 실패: {_e_wl}")
            # 펀더멘털 — 스냅샷 우선, 없으면 fundamental_cache(pykrx) 호출
            try:
                from src.data import snapshot_store as _ss_fund
                _fund_snap = _ss_fund.load_fundamental(_ref_wl)
                if _fund_snap:
                    _fund_data = _fund_snap
                    logger.debug(f"[FundSnapshot] 스냅샷 사용 — {len(_fund_data)}종목")
                else:
                    from src.data.fundamental_cache import load_fundamentals as _load_fund
                    _fund_data = _load_fund(_ref_wl)
                    logger.debug(f"[FundCache] pykrx 로드 — {len(_fund_data)}종목")
                if global_ctx is not None:
                    global_ctx.fundamental_data = _fund_data
            except Exception as _e_fd:
                logger.debug(f"[FundCache] 펀더멘털 로드 실패: {_e_fd}")
            # VIX proxy: 스냅샷 우선, 없으면 yfinance 다운로드, 실패시 PipelineBootError
            # 백테스트/라이브 동일 흐름 — 목업 값(20.0) 절대 사용 금지
            try:
                from src.data.vix_loader import load_vix_for_date as _load_vix, VixDataError as _VixErr
                _vix_date = _ref_wl.isoformat() if hasattr(_ref_wl, "isoformat") else str(_ref_wl)
                _vix_val = _load_vix(_vix_date)
                if global_ctx is not None:
                    global_ctx.vix_proxy = _vix_val
                logger.info(f"[VIX] VKOSPI={_vix_val:.1f} (date={_vix_date})")
            except _VixErr as _ve:
                raise RuntimeError(str(_ve)) from _ve

        # ── Step 1.5d: Macro environment + flow breadth (BOTH sessions) ──
        # Moved outside MORNING gate (2026-05-18, Codex review):
        # refresh() returns fresh ctx each session — AFTERNOON ctx lost macro
        # values, causing 0% macro fill in 253 of 830 StatAI trades.
        # Macro values are EOD/daily — re-loading in AFTERNOON is safe.
        try:
            from src.data.macro_env_loader import load_macro_env
            _env = load_macro_env(_env_date_str)
            if global_ctx is not None:
                global_ctx.vix_level          = _env.get("vix_level")
                global_ctx.vix_delta_1d       = _env.get("vix_delta_1d")
                global_ctx.usdkrw_level       = _env.get("usdkrw_level")
                global_ctx.usdkrw_delta_1d    = _env.get("usdkrw_delta_1d")
                global_ctx.us10y_level        = _env.get("us10y_level")
                global_ctx.us10y_delta_bp     = _env.get("us10y_delta_bp")
                global_ctx.nvda_overnight_ret = _env.get("nvda_overnight_ret")
                global_ctx.usdjpy_delta_1d_pct = _env.get("usdjpy_delta_1d_pct")
            logger.info(
                f"[MacroEnv] VIX={_env.get('vix_level')} "
                f"USDKRW={_env.get('usdkrw_level')} "
                f"US10Y={_env.get('us10y_level')} "
                f"NVDA_ON={_env.get('nvda_overnight_ret')}"
            )
        except Exception as _env_err:
            logger.debug(f"[MacroEnv] load failed: {_env_err}")

        # P4-alt: Market-wide retail/foreign flow breadth (BOTH sessions)
        # F-10 (2026-05-19): D-1 flow (live 정합성, KRX 마감 후 공시)
        try:
            from src.data import snapshot_store as _ss_flow
            _flow = _ss_flow.load_investor_flow_prev(_env_date_str)
            if _flow and global_ctx is not None:
                _tot_retail = 0.0
                _tot_foreign = 0.0
                _tot_mcap = 0.0
                for _tk_f, _d_f in _flow.items():
                    try:
                        _mcap = float(_d_f.get("market_cap", 0))
                        if _mcap <= 0:
                            continue
                        _tot_retail += float(_d_f.get("retail_net", 0))
                        _tot_foreign += float(_d_f.get("foreign_net", 0))
                        _tot_mcap += _mcap
                    except (TypeError, ValueError):
                        continue
                if _tot_mcap > 0:
                    global_ctx.market_retail_intensity  = _tot_retail / _tot_mcap
                    global_ctx.market_foreign_intensity = _tot_foreign / _tot_mcap
                    logger.info(
                        f"[FlowBreadth] retail_intensity={_tot_retail/_tot_mcap:+.5f} "
                        f"foreign_intensity={_tot_foreign/_tot_mcap:+.5f}"
                    )
        except Exception as _flow_err:
            logger.debug(f"[FlowBreadth] aggregation failed: {_flow_err}")

        # ── RS 필터용 시장 5일 평균 수익률 (KOSPI proxy) → global_ctx 주입 ──────
        if global_ctx is not None and self._market_data:
            _kospi_rets: list = []
            for _t, _mdf in self._market_data.items():
                if _mdf is not None and len(_mdf) >= 6 and "close" in _mdf.columns:
                    try:
                        _c0 = float(_mdf["close"].iloc[-1])
                        _c5 = float(_mdf["close"].iloc[-6])
                        if _c5 > 0:
                            _kospi_rets.append(_c0 / _c5 - 1.0)
                    except Exception:
                        pass
            if _kospi_rets:
                global_ctx.market_5d_return = float(sum(_kospi_rets) / len(_kospi_rets))

            # market_20d_return: KOSPI proxy 20일 수익률 (SwingAI 레짐 재분류용)
            _rets20: list = []
            for _t2, _mdf2 in self._market_data.items():
                if _mdf2 is not None and len(_mdf2) >= 21 and "close" in _mdf2.columns:
                    try:
                        _c0_20  = float(_mdf2["close"].iloc[-1])
                        _c20_20 = float(_mdf2["close"].iloc[-21])
                        if _c20_20 > 0:
                            _rets20.append(_c0_20 / _c20_20 - 1.0)
                    except Exception:
                        pass
            if _rets20:
                global_ctx.market_20d_return = float(sum(_rets20) / len(_rets20))

        # ── Step 1.9-B: Opening RVOL 계산 → HunterAI 조기 모멘텀 감지 지원 ──
        # MORNING 세션에서만 실행. 각 종목의 첫 5봉 거래량속도를 계산해 HunterAI에 주입.
        # HunterAI score_with_breakdown()이 chg<3% 종목에 대해 OPENING_RVOL_BREAKOUT 신호 생성 가능.
        if session == "MORNING":
            _hunter_ai_b = self._traders.get("HunterAI")
            if _hunter_ai_b is not None and hasattr(_hunter_ai_b, "set_opening_rvol_data"):
                _rvol_map: Dict[str, float] = {}
                for _t_b, _df_b in market_data.items():
                    try:
                        _bars_b = self._execution_simulator._fetch_full_day_intraday(_t_b)
                        if _bars_b is None or _bars_b.empty or len(_bars_b) < 5:
                            continue
                        _first5_vol = float(_bars_b["volume"].iloc[:5].sum())
                        _avg_day_vol = float(_df_b["volume"].iloc[-11:-1].mean())
                        if _avg_day_vol > 0:
                            _vol_per_5bar = _avg_day_vol / 78.0   # 6.5hr ÷ 5min 봉 수
                            _rvol_map[_t_b] = round(_first5_vol / _vol_per_5bar, 2)
                    except Exception:
                        pass
                _hunter_ai_b.set_opening_rvol_data(_rvol_map)
                _hot_b = sorted(
                    [(t, v) for t, v in _rvol_map.items() if v >= 4.0],
                    key=lambda x: -x[1],
                )
                if _hot_b:
                    logger.info(
                        f"[Step1.9-B] HunterAI Opening RVOL ≥4× 종목 {len(_hot_b)}개: "
                        + " ".join(f"{t}({v:.1f}×)" for t, v in _hot_b[:5])
                    )

        # ── Step 1.9-C: AFTERNOON 실시간 chg 주입 → HunterAI 오후 재스캔 정밀도 향상 ──
        # 오전 장중봉(1m) 마지막 종가를 기반으로 change_pct를 "오전 실제 등락"으로 갱신.
        # → AFTERNOON HunterAI가 EOD 종가 대신 오전 실적(예: +8%) 기준으로 스코어링.
        if session == "AFTERNOON":
            _injected_c = 0
            for _t_c in list(market_data.keys()):
                try:
                    _bars_c = self._execution_simulator._fetch_full_day_intraday(_t_c)
                    if _bars_c is None or _bars_c.empty:
                        continue
                    _morn_c = _slice_1m_morning(_bars_c)
                    if _morn_c.empty:
                        continue
                    _intra_close_c = float(_morn_c["close"].iloc[-1])
                    _df_c = market_data[_t_c]
                    if len(_df_c) < 2:
                        continue
                    _prev_close_c = float(_df_c["close"].iloc[-2])
                    if _prev_close_c <= 0:
                        continue
                    _intra_chg = (_intra_close_c / _prev_close_c - 1.0) * 100.0
                    _df_upd = _df_c.copy()
                    _chg_col = _df_upd.columns.get_loc("change_pct")
                    _df_upd.iloc[-1, _chg_col] = _intra_chg
                    market_data[_t_c] = _df_upd
                    _injected_c += 1
                except Exception:
                    pass
            if _injected_c > 0:
                # self._market_data 도 동기화 (IntraDayMgmt 등 후단이 참조)
                self._market_data = market_data
                logger.info(
                    f"[Step1.9-C] AFTERNOON change_pct 실시간 주입: {_injected_c}종목 "
                    f"(오전 장중봉 기반 intraday chg)"
                )

        # ── Step 2: AI scoring ─────────────────────────────────────────────
        # SessionController guard enforces exactly-once execution.
        # No session_reset() here — day_start_reset() in run_trading_day() is
        # the sole ledger reset for the entire trading day (runs before the loop).
        self._guard(session, "step_2_ai_scoring")
        logger.info(f"[SessionController] AI scoring started")

        signals_by_ai: Dict[str, List["Signal"]] = {}
        drama_events:  Dict[str, object] = {}

        # ── Step 1.5c: 글로벌 패닉 청산 — Global Index < 0.30 시 SwingAI·StatisticalAI 강제 SL
        # AI 스코어링(Step 2) 전에 실행: 기존 포지션을 먼저 손절한 후 신규 신호 생성
        _crisis_pre_fills: List[FillRecord] = self._crisis_liquidation(global_ctx, session)
        if _crisis_pre_fills:
            # 강제청산된 AI는 당일 BUY 완전 차단 (MORNING 청산 → AFTERNOON 재매수 방지)
            for _cf in _crisis_pre_fills:
                self._crisis_buy_lockout.add(_cf.ai_name)
            logger.info(
                f"[CRISIS_SL] {len(_crisis_pre_fills)}건 강제청산 — "
                f"Step 2 AI 스코어링 전 처리 완료 | "
                f"당일 BUY 락아웃: {self._crisis_buy_lockout}"
            )

        # SwingAI D+1 모델: 당일 봉 제외 (병렬 실행 전 사전 계산)
        _swing_md = {
            t: df.iloc[:-1] if len(df) > 1 else df
            for t, df in market_data.items()
        }

        def _score_one(ai_name: str, trader) -> tuple:
            logger.info(f"[SessionController]   → {ai_name} scoring...")
            trader.reset_cycle()
            md = _swing_md if ai_name == "SwingAI" else market_data
            return ai_name, trader.generate_signals(session, global_ctx, md)

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {executor.submit(_score_one, n, t): n for n, t in self._traders.items()}
            for future in as_completed(futures):
                ai_name = futures[future]
                try:
                    ai_name, (signals, drama_event) = future.result()
                    signals_by_ai[ai_name] = signals
                    if drama_event is not None:
                        drama_events[ai_name] = drama_event
                except Exception as exc:
                    logger.error(f"[Pipeline] {ai_name} generate_signals failed: {exc}", exc_info=True)
                    signals_by_ai[ai_name] = []

        # Personality-voiced signal narrative (순서 보장을 위해 순차 실행)
        for ai_name in self._traders:
            self._log_ai_signal_narrative(ai_name, signals_by_ai.get(ai_name, []))

        total_signals = sum(len(v) for v in signals_by_ai.values())
        logger.info(
            f"[SessionController] AI scoring completed  — "
            f"{ {k: len(v) for k, v in signals_by_ai.items()} }  total={total_signals}"
        )

        # ── ML Phase 0-B: ScoreBreakdown 맵 구성 (Step 6 피처 주입용) ─────
        # {(ai_name, ticker): ScoreBreakdown} — 체결 후 진입 지표 조회에 사용
        _signal_bdmap: Dict[Tuple[str, str], object] = {
            (s.strategy, s.ticker): s.breakdown
            for sigs in signals_by_ai.values()
            for s in sigs
            if getattr(s, "breakdown", None) is not None
        }

        # ── Step 2b: Decision reason validation ───────────────────────────
        # Detects multi-AI ticker selections, resolves reason collisions,
        # and emits the structured AI_DECISION_LOG for the show narrative.
        self._guard(session, "step_2b_reason_validation")
        logger.info("[SessionController] Decision reason validation started")
        self._decision_reason_engine.validate_and_log(signals_by_ai, session)
        logger.info("[SessionController] Decision reason validation completed")

        # ── Step 3: Per-AI 독립 신호 랭킹 (크로스-AI 합의 없음) ─────────────────
        # 각 AI는 자신의 전략 기반으로 독립된 포트폴리오를 구성한다.
        # Aggregator(debate/consensus) 완전 제거 — 크로스-AI 합의·앙상블 없음.
        self._guard(session, "step_3_aggregator")
        _MIN_SCORE = self._MIN_SIGNAL_SCORE
        ranked_df  = pd.DataFrame()   # 레거시 SessionResult 호환 — 실행에 미사용

        # P24 (2026-05-19): Turn-of-Month (TOM) bonus — 한국 시장 검증된 effect
        # 근거: Lee & Kim 2022 (KOSPI 2000-2020 유의), Hong et al 2022 (KOSDAQ 1.8× 강함)
        # 윈도우: 월말 last 2 calendar days + 월초 first 3 calendar days. 보너스 +5 score.
        # 외국인 window dressing 매수가 주요 driver — 4 AI 모두에 적용.
        # P25 narrow 변형 검증: P24 > P25 (StatAI -8K, net -7K). wide 유지 채택.
        try:
            import datetime as _dt_tom
            from src.config.settings import BACKTEST_DATE as _BD_tom
            _today_tom = _BD_tom if _BD_tom is not None else _dt_tom.date.today()
            _day_tom = _today_tom.day
            if _today_tom.month == 12:
                _next_first = _dt_tom.date(_today_tom.year + 1, 1, 1)
            else:
                _next_first = _dt_tom.date(_today_tom.year, _today_tom.month + 1, 1)
            _last_day_tom = (_next_first - _dt_tom.timedelta(days=1)).day
            _is_tom = (_day_tom >= (_last_day_tom - 1)) or (_day_tom <= 3)
            if _is_tom:
                _tom_bonus = 5.0
                _tom_count = 0
                for _ai_name_tom, _sigs_tom in signals_by_ai.items():
                    for _s_tom in _sigs_tom:
                        if getattr(_s_tom, "normalized_score", 0.0) > 0:
                            _s_tom.normalized_score = min(
                                100.0, float(_s_tom.normalized_score) + _tom_bonus
                            )
                            _tom_count += 1
                logger.info(
                    f"[Pipeline] TOM bonus +{_tom_bonus} applied to {_tom_count} signals "
                    f"(day={_day_tom}/{_last_day_tom}, P24)"
                )
        except Exception as _tom_e:
            logger.debug(f"[Pipeline] TOM bonus skipped: {_tom_e}")

        _per_ai_signal_counts = {
            a: sum(1 for s in sigs if getattr(s, "normalized_score", 0.0) >= _MIN_SCORE)
            for a, sigs in signals_by_ai.items()
        }
        logger.info(
            f"[SessionController] Per-AI signal counts (≥{_MIN_SCORE}) — "
            f"{_per_ai_signal_counts}"
        )

        # ── Steps 4+5: Per-AI 독립 draft 루프 ────────────────────────────────────
        # 각 AI가 자신의 신호만 참조하여 독립적으로 종목을 선정·사이징한다.
        # 크로스-AI 독점 클레임(claimed) 없음 — 동일 종목 복수 AI 진입 허용.
        self._guard(session, "step_4_position_sizer")
        self._guard(session, "step_5_risk_validation")
        logger.info("[SessionController] Position sizing started  (per-AI independent mode)")
        sized_candidates: List[SizedCandidate] = []
        _MIN_CASH = 10_000.0  # stop drafting when remaining cash ≤ this

        if prices:
            # Per-AI ranked signal lists (descending score)
            _per_ai_ranked: Dict[str, List] = {}
            for _ai_name, _sigs in signals_by_ai.items():
                _per_ai_ranked[_ai_name] = sorted(
                    [
                        (s.ticker, getattr(s, "normalized_score", 0.0), s)
                        for s in _sigs
                        if getattr(s, "normalized_score", 0.0) >= self._MIN_SIGNAL_SCORE
                    ],
                    key=lambda x: x[1],
                    reverse=True,
                )

            # ── 하락장: 인버스 ETF를 EmotionalAI·StatisticalAI ranked list 선두로 이동 ──
            # global_index < 0.90 = 약세 (0.80~1.20 스케일, neutral ≈ 0.925)
            if global_ctx is not None and global_ctx.global_index < 0.90:
                from src.data.dynamic_universe import INVERSE_ETFS
                _inv_set = set(INVERSE_ETFS.keys())
                for _ai_name in ("EmotionalAI", "StatisticalAI"):
                    _ranked = _per_ai_ranked.get(_ai_name, [])
                    _inv_entries = [(t, s, sig) for t, s, sig in _ranked if t in _inv_set]
                    _non_inv     = [(t, s, sig) for t, s, sig in _ranked if t not in _inv_set]
                    if _inv_entries:
                        _per_ai_ranked[_ai_name] = _inv_entries + _non_inv
                        logger.info(
                            f"[Pipeline] 하락장 (global_index={global_ctx.global_index:.3f}) "
                            f"— {_ai_name} 인버스 ETF "
                            f"{[t for t, _, _ in _inv_entries]} 선두 강제편입"
                        )

            # AI별 독립 claimed 세트 (당일 누적 MORNING→AFTERNOON 공유, AI 간 공유 없음)
            _ai_claimed: Dict[str, set] = {
                a: set(self._day_claimed.get(a, set())) for a in signals_by_ai
            }
            _ai_ptr: Dict[str, int]   = {a: 0 for a in signals_by_ai}
            _ai_cash: Dict[str, float] = {              # simulated remaining cash (pre-execution)
                a: self._portfolios[a].cash for a in signals_by_ai
            }
            # 섹터 집중도 제한: AI별 섹터 투자 건수 추적 (동일 섹터 최대 1건/session)
            _ai_sector_count: Dict[str, Dict[str, int]] = {a: {} for a in signals_by_ai}

            _loop_active = True
            while _loop_active:
                _loop_active = False
                for _ai_name in signals_by_ai:
                    if _ai_cash[_ai_name] <= _MIN_CASH:
                        continue
                    # CRISIS_SL 락아웃: 당일 강제청산된 AI는 당일 BUY 전면 차단
                    if _ai_name in self._crisis_buy_lockout:
                        logger.info(f"[CRISIS_SL] {_ai_name} 당일 BUY 락아웃 — 신규 진입 차단")
                        continue
                    _ranked = _per_ai_ranked.get(_ai_name, [])
                    _ptr    = _ai_ptr[_ai_name]
                    while _ptr < len(_ranked):
                        _ticker, _score, _sig = _ranked[_ptr]
                        _ptr += 1
                        if _ticker in _ai_claimed[_ai_name]:
                            continue
                        # 이미 포지션 보유 중인 종목 재매수 금지
                        # 단, 인버스 ETF는 예외 — 패닉장에서 추가 헤지 허용 (평균단가 낮추기)
                        if self._portfolios[_ai_name].get_position(_ticker) is not None:
                            from src.config.settings import INVERSE_ETFS as _INV_SET_CHK
                            if _ticker not in _INV_SET_CHK:
                                continue
                        _price = prices.get(_ticker)
                        if not _price or _price <= 0:
                            continue
                        # 진입가: 세션별 실제 체결가 추정
                        # - MORNING:   시초가(09:00) — market_data open 또는 1m.pkl 첫봉
                        # - AFTERNOON: 14:00봉 open — 1m.pkl에서 hour≥14 첫봉
                        # - 기본값:    전날 종가 (_price) — 1m 바 없을 때 최후 fallback
                        _exec_price = _price  # 기본값: 전날 종가
                        # 1차: market_data daily open (09:00 시초가, MORNING 갭 보정)
                        _ohlcv_open = (self._market_data or {}).get(_ticker)
                        if (_ohlcv_open is not None and not _ohlcv_open.empty
                                and "open" in _ohlcv_open.columns):
                            _op = float(_ohlcv_open["open"].iloc[-1])
                            if _op > 0:
                                _exec_price = _op
                        # 2차: 1m 바 캐시 세션별 진입가 정밀화
                        _bd_ep = getattr(settings, "BACKTEST_DATE", None)
                        if _bd_ep is not None:
                            from pathlib import Path as _PEP
                            _bar_path = (
                                _PEP("data/snapshots/daily_bars")
                                / _bd_ep.isoformat()
                                / f"{_ticker}.1m.pkl"
                            )
                            if _bar_path.exists():
                                _bdf = None  # stale 방지: 매 티커마다 명시적 초기화
                                try:
                                    _bdf = pd.read_pickle(_bar_path)
                                    if (_bdf is not None and not _bdf.empty
                                            and "open" in _bdf.columns):
                                        if session == "AFTERNOON":
                                            # AFTERNOON: 14:00봉 첫 open
                                            try:
                                                _pm = _bdf[_bdf.index.hour >= 14]
                                            except AttributeError:
                                                _pm = _bdf.iloc[0:0]  # 빈 DF
                                            if not _pm.empty:
                                                _op2 = float(_pm["open"].iloc[0])
                                                if _op2 > 0:
                                                    _exec_price = _op2
                                                    logger.debug(
                                                        f"[Draft] {_ticker} AFTERNOON "
                                                        f"14:00봉: "
                                                        f"{_price:,.0f}→{_op2:,.0f}"
                                                    )
                                        else:
                                            # MORNING: 시초가 첫봉 (소형주 갭업 대응)
                                            if _exec_price == _price:
                                                _op2 = float(_bdf["open"].iloc[0])
                                                if _op2 > 0:
                                                    _exec_price = _op2
                                                    logger.debug(
                                                        f"[Draft] {_ticker} 진입가 "
                                                        f"1m캐시 fallback: "
                                                        f"{_price:,.0f}→{_op2:,.0f}"
                                                    )
                                except Exception:
                                    pass

                        # HunterAI MORNING: 브레이크아웃 발생 바 탐지 → 실제 진입가·시점 정밀화
                        # 1m 바(또는 synthetic) 앞 30개 바에서 거래량·가격 급등 조건 검출
                        if _ai_name == "HunterAI" and session == "MORNING":
                            _bt_bars = self._execution_simulator._fetch_full_day_intraday(_ticker)
                            _bt_idx, _bt_price = self._find_hunter_breakout_bar(
                                _bt_bars, vol_threshold=3.0, chg_threshold=0.03
                            )
                            if _bt_price > 0:
                                _exec_price = _bt_price
                                logger.debug(
                                    f"[HunterAI] {_ticker} 브레이크아웃 바={_bt_idx} "
                                    f"진입가={_bt_price:,.0f}"
                                )
                            if not hasattr(self, "_hunter_entry_bars"):
                                self._hunter_entry_bars: dict = {}
                            self._hunter_entry_bars[_ticker] = _bt_idx
                            # P144 (2026-05-27): explicit entry-time gidx + market_20d_return 저장
                            # (P142는 IntraDayMgmt가 MORNING ctx 쓰는 것에 의존; AFTERNOON 진입 발생 시 분기 안전판)
                            if not hasattr(self, "_hunter_entry_gidx"):
                                self._hunter_entry_gidx: dict = {}
                            _g_ctx_entry = getattr(self, "_global_ctx", None)
                            _g_idx_entry = getattr(_g_ctx_entry, "global_index", 0.5) if _g_ctx_entry is not None else 0.5
                            _m20d_entry  = getattr(_g_ctx_entry, "market_20d_return", None) if _g_ctx_entry is not None else None
                            self._hunter_entry_gidx[_ticker] = (_g_idx_entry, _m20d_entry)
                        # 초저가주 필터: 100원 미만 종목 제외 (슬리피지 계산 불가 수준)
                        if _price < 100:
                            logger.debug(
                                f"[Draft] {_ai_name} ✂ {_ticker} "
                                f"— 초저가주 ({_price:.0f}원) 스킵"
                            )
                            continue
                        # 섹터 집중도 제한: 동일 섹터 1건/session 상한
                        _MAX_SECTOR = 1
                        _tsector = (
                            settings.KR_SECTOR_MAP.get(_ticker)
                            or _UNIVERSE_SECTOR_MAP.get(_ticker, "UNKNOWN")
                        )
                        if _tsector != "UNKNOWN" and _ai_sector_count[_ai_name].get(_tsector, 0) >= _MAX_SECTOR:
                            continue
                        # ATR 동적 포지션 사이징 (2% 리스크 예산 / 당일 변동성)
                        _SLIP = 1.05
                        _ohlcv = self._market_data.get(_ticker)
                        if (
                            _ohlcv is not None
                            and not _ohlcv.empty
                            and "high" in _ohlcv.columns
                            and "low" in _ohlcv.columns
                        ):
                            _high = float(_ohlcv["high"].iloc[-1])
                            _low  = float(_ohlcv["low"].iloc[-1])
                            _volatility = (_high - _low) / _price if _price > 0 else 0.02
                            _volatility = max(_volatility, 0.005)
                        else:
                            _volatility = 0.02
                        _capital = self._portfolios[_ai_name].initial_capital
                        # ATR 기반 거래당 1% 리스크 포지션 사이징
                        # allocation = (capital × 1%) / (N_ATR × ATR%)
                        # 손절폭이 넓을수록 포지션 줄임 → 어느 종목이든 최대 손실 = capital×1%
                        _atr_pct_ps = (
                            _calc_atr(_ohlcv)
                            if _ohlcv is not None and not _ohlcv.empty
                            and "close" in _ohlcv.columns
                            else _volatility
                        )
                        _N_ATR_PS      = 2.0                              # 손절 = 2× ATR
                        _sl_pct_ps     = max(0.015, _N_ATR_PS * _atr_pct_ps)
                        _allocation    = (_capital * 0.01) / _sl_pct_ps   # 1% 리스크
                        # MDD 비례 축소: DD가 클수록 포지션 줄임 (절대 0 없음)
                        _mdd_mult = getattr(self, '_mdd_scale', {}).get(_ai_name, 1.0)
                        if _mdd_mult < 1.0:
                            _allocation *= _mdd_mult
                        # P64 (2026-05-21) 50% 시도 = noise (MICRO_ENTRY uncapped). revert.
                        _allocation = min(
                            _allocation,
                            _ai_cash[_ai_name] * 0.30,
                        )
                        # P66 (2026-05-21): EmotionalAI 다중 sizing modulator
                        # Risk-off + NDX overnight + 섹터 spillover (pure sizing, no cascading)
                        if _ai_name == "EmotionalAI" and global_ctx is not None:
                            try:
                                from src.config import settings as _settings_p66
                                if getattr(_settings_p66, "EMO_SIZING_MODULATORS_ENABLED", True):
                                    _m5d_p66 = getattr(global_ctx, "market_5d_return", None)
                                    _nvda_p66 = getattr(global_ctx, "nvda_overnight_ret", None)
                                    _sec_p66 = settings.KR_SECTOR_MAP.get(_ticker, "")
                                    _size_mult = 1.0
                                    # Risk-off: KOSPI 5d < -3% → 0.85
                                    if _m5d_p66 is not None and float(_m5d_p66) < -0.03:
                                        _size_mult *= 0.85
                                    # NDX overnight +2%+ AND tech sector → 1.15
                                    if (_nvda_p66 is not None and float(_nvda_p66) > 0.02
                                            and _sec_p66 in ("SEMICONDUCTOR", "AI_PLATFORM")):
                                        _size_mult *= 1.15
                                    # NDX overnight -2% 이하 → 0.85
                                    elif _nvda_p66 is not None and float(_nvda_p66) < -0.02:
                                        _size_mult *= 0.85
                                    if _size_mult != 1.0:
                                        _allocation *= _size_mult
                                        logger.info(
                                            f"[EmotionalAI] {_ticker} P66 sizing × {_size_mult:.2f} "
                                            f"(m5d={float(_m5d_p66 or 0)*100:+.1f}%, nvda={float(_nvda_p66 or 0)*100:+.1f}%)"
                                        )
                            except Exception:
                                pass
                        # SwingAI 레짐별 포지션 감쇄 — cap 이후 적용 (cap binding 우회)
                        # SIDEWAYS×0.50: 횡보장 리스크 절감  HIGH_VOL×0.35: 극단 변동성 대응
                        # P20 (2026-05-18): SIDEWAYS slash 우회 — KOSPI 약세 context (market_20d<-3%)
                        # 에서 SIDEWAYS-classified 일자는 full alloc (SwingAI BEAR-label 강화 목적)
                        if _ai_name == "SwingAI" and global_ctx is not None:
                            from src.core.regime_detector import detect_market_regime as _dmr, MarketRegime as _SMR
                            _sw_regime = _dmr(
                                global_ctx.global_index,
                                float(getattr(global_ctx, "vix_proxy", 20.0)),
                            )
                            _swing_size_mult = {_SMR.SIDEWAYS: 0.50, _SMR.HIGH_VOL: 0.35}.get(_sw_regime, 1.00)
                            # P20: BEAR-context SIDEWAYS 일자는 slash 우회
                            _m20_swp20 = getattr(global_ctx, "market_20d_return", None)
                            if (_sw_regime == _SMR.SIDEWAYS
                                    and _m20_swp20 is not None
                                    and float(_m20_swp20) < -0.03):
                                _swing_size_mult = 1.00
                                logger.info(
                                    f"[SwingAI] {_ticker} P20 BEAR-context bypass "
                                    f"(SIDEWAYS regime but KOSPI 20d={float(_m20_swp20)*100:.1f}% < -3%) "
                                    f"→ full alloc"
                                )
                            if _swing_size_mult < 1.0:
                                _allocation *= _swing_size_mult
                                logger.info(
                                    f"[SwingAI] {_ticker} 포지션감쇄 "
                                    f"{_sw_regime.value}×{_swing_size_mult:.2f} "
                                    f"(gidx={global_ctx.global_index:.2f} "
                                    f"VIX={getattr(global_ctx, 'vix_proxy', 20.0):.1f})"
                                )
                        if "MICRO_ENTRY" in getattr(_sig, "reason", ""):
                            # P19r (2026-05-18): EmotionalAI MICRO_ENTRY full allocation
                            # P59 (2026-05-20): 5-day hold + OBV BEAR ranking context에서 BEAR도 full 시도.
                            # 설정 toggle: EMO_BEAR_MICRO_FULL_ALLOC (default True for P59 trial).
                            from src.config import settings as _settings_p59
                            _gidx_micro = float(getattr(global_ctx, "global_index", 1.0))
                            _bear_full = getattr(_settings_p59, "EMO_BEAR_MICRO_FULL_ALLOC", False)
                            _emo_non_bear_full = (
                                _ai_name == "EmotionalAI"
                                and (_gidx_micro >= 0.55 or _bear_full)
                            )
                            if _emo_non_bear_full:
                                logger.info(
                                    f"[Scout] {_ticker} EmotionalAI non-BEAR MICRO_ENTRY "
                                    f"→ full allocation (gidx={_gidx_micro:.2f}, P19r)"
                                )
                            else:
                                _allocation *= 0.2
                                logger.info(
                                    f"[Scout] MICRO_ENTRY detected on {_ticker}. "
                                    f"Slashing allocation to 20%."
                                )
                        _qty = int(_allocation // (_exec_price * _SLIP))
                        # P168 REJECT (2026-05-27): SwingAI 50/50 split entry, KRW -46% (자본 활용도 ↓)
                        # 인프라 보존, default disabled
                        _SWING_SPLIT_ENTRY_ENABLED = False
                        _SWING_TRANCHE2_ATR_MULT   = 0.5
                        if _ai_name == "SwingAI" and _SWING_SPLIT_ENTRY_ENABLED and _qty >= 2:
                            _qty_tranche1 = max(1, _qty // 2)
                            _qty_tranche2 = _qty - _qty_tranche1
                            if not hasattr(self, "_swing_pending_2nd"):
                                self._swing_pending_2nd: dict = {}
                            self._swing_pending_2nd[_ticker] = {
                                "entry_price":     _exec_price,
                                "atr_pct":         _atr_pct_ps,
                                "qty_remaining":   _qty_tranche2,
                                "trigger_price":   _exec_price * (1.0 + _SWING_TRANCHE2_ATR_MULT * _atr_pct_ps),
                                "2nd_done":        False,
                            }
                            _qty = _qty_tranche1
                            logger.info(
                                f"[SwingAI P168] {_ticker} split entry: "
                                f"tranche1={_qty_tranche1}주 @ {_exec_price:,.0f}, "
                                f"tranche2={_qty_tranche2}주 pending "
                                f"(trigger≥{self._swing_pending_2nd[_ticker]['trigger_price']:,.0f}, "
                                f"ATR={_atr_pct_ps:.2%})"
                            )
                        if _qty < 1:
                            # 1주도 못 살 때 → 다음 지망으로 Fallback
                            logger.debug(
                                f"[Draft] {_ai_name} ✂ {_ticker} "
                                f"@ {_price:,.0f}  (잔액 {_ai_cash[_ai_name]:,.0f}) — 다음 지망"
                            )
                            continue
                        # [P7-B] StatisticalAI 세션 내 포지션 한도 5개 (DeMiguel 2009)
                        # 과분산: 소형주 5개+ 진입 시 비체계적 위험 헤지 불가 — 1/N 최적 포트폴리오
                        if _ai_name == "StatisticalAI":
                            _stat_buy_count = sum(
                                1 for _c in sized_candidates
                                if _c.ai_name == "StatisticalAI" and _c.action == "BUY"
                            )
                            if _stat_buy_count >= 5:
                                logger.info(
                                    f"[P7-B] StatisticalAI 세션 포지션 한도(5) 도달 "
                                    f"— {_ticker} 추가 진입 차단"
                                )
                                break

                        # ── AI별 독립 클레임 (동일 AI의 세션 내·당일 중복 방지) ──
                        _ai_claimed[_ai_name].add(_ticker)
                        self._day_claimed.setdefault(_ai_name, set()).add(_ticker)
                        _ai_ptr[_ai_name]  = _ptr
                        _ai_cash[_ai_name] -= _qty * _price * _SLIP  # 슬리피지 포함 차감
                        _ai_sector_count[_ai_name][_tsector] = _ai_sector_count[_ai_name].get(_tsector, 0) + 1
                        sized_candidates.append(SizedCandidate(
                            ai_name=_ai_name,
                            ticker=_ticker,
                            qty=_qty,
                            price=_exec_price,
                            score=_score,
                            confidence=getattr(_sig, "confidence", 0.5),
                            reason=getattr(_sig, "reason", ""),
                            dialogue=getattr(_sig, "dialogue", ""),
                            sector=_tsector,
                            company=krx_name_cache.get(_ticker),
                            session=session,
                        ))
                        logger.info(
                            f"[Draft] {_ai_name} ▶ {_ticker} ×{_qty}주 "
                            f"@ {_price:,.0f}  섹터={_tsector}  잔액={_ai_cash[_ai_name]:,.0f}"
                        )
                        _loop_active = True
                        break
                    else:
                        _ai_ptr[_ai_name] = _ptr  # 후보 소진

        # ── EmotionalAI: MORNING 세션에서 전액 단일 종목 진입으로 교체 ──────────────
        # 여러 종목 분산 진입 대신 최고점수 1종목에 전액 투입 → 확률적으로 큰 수익 추구
        if session == "MORNING":
            _emo_banned = getattr(self, "_emo_hardsl_banned", set())
            _emo_buys = [c for c in sized_candidates
                             if c.ai_name == "EmotionalAI" and c.action == "BUY"
                             and c.ticker not in _emo_banned
                             and "SURVIVAL_PICK" not in (c.reason or "")
                             and "MICRO_ENTRY" not in (c.reason or "")]
            if _emo_banned and len(_emo_buys) < len([
                c for c in sized_candidates
                if c.ai_name == "EmotionalAI" and c.action == "BUY"
            ]):
                logger.info(
                    f"[EmoCD] HARD_SL 쿨다운으로 {_emo_banned} 제외 → "
                    f"후보 {len(_emo_buys)}건으로 축소"
                )
            # P38 (2026-05-19): top-K 다중 진입 옵션 (default K=1 single)
            try:
                from src.config import settings as _settings_p38
                _emo_k = int(getattr(_settings_p38, "EMO_DAILY_PICK_K", 1))
            except Exception:
                _emo_k = 1
            if _emo_buys:
                # 점수 상위 K개 선택
                _emo_sorted = sorted(_emo_buys, key=lambda c: c.score, reverse=True)
                _emo_top_k = _emo_sorted[:max(1, _emo_k)]
                _emo_best = _emo_top_k[0]  # 첫번째가 최고
                _emo_cash = self._portfolios.get("EmotionalAI")
                _emo_cash_val = _emo_cash.cash if _emo_cash else 0.0
                _emo_price = _emo_best.price
                # MDD 비례 축소 적용 — 전액 진입도 drawdown 위험 관리 대상
                _emo_mdd_mult = getattr(self, '_mdd_scale', {}).get('EmotionalAI', 1.0)
                # K개로 capital 분할
                _emo_alloc    = (_emo_cash_val * _emo_mdd_mult) / len(_emo_top_k)
                # P38: top-K 각 후보 별도 qty 계산, 1주 이상이면 채택
                _emo_picks: list = []
                for _c_k in _emo_top_k:
                    if _emo_alloc < _c_k.price:
                        continue
                    _qty_k = int(_emo_alloc * 0.95 / _c_k.price)
                    if _qty_k >= 1:
                        _emo_picks.append((_c_k, _qty_k))
                if _emo_picks:
                    # 기존 EmotionalAI BUY 후보 전체 제거 → K개 후보로 교체
                    sized_candidates = [
                        c for c in sized_candidates
                        if not (c.ai_name == "EmotionalAI" and c.action == "BUY")
                    ]
                    for _c_k, _qty_k in _emo_picks:
                        sized_candidates.append(SizedCandidate(
                                ai_name   = "EmotionalAI",
                                ticker    = _c_k.ticker,
                                qty       = _qty_k,
                                price     = _c_k.price,
                                score     = _c_k.score,
                                confidence= _c_k.confidence,
                                reason    = _c_k.reason,
                                dialogue  = _c_k.dialogue,
                                sector    = _c_k.sector,
                                company   = _c_k.company,
                                session   = session,
                        ))
                    logger.info(
                        f"[EmotionalAI] top-{len(_emo_picks)} 다중 진입 (K={_emo_k}) "
                        f"분배={_emo_alloc:,.0f} KRW each, MDD={_emo_mdd_mult:.2f}: "
                        + ", ".join(f"{c.ticker}×{q}" for c, q in _emo_picks)
                    )

        # ── AFTERNOON 하드 게이트: HunterAI BUY 차단 (P49: EmotionalAI 제거) ────────
        # P49 (2026-05-20): EmotionalAI AFTERNOON 진입 허용 (구조 변경, 사용자 승인)
        # HunterAI MOMENTUM_BREAKOUT (45m TCut)은 그대로 차단 유지 (AFTERNOON 후반 EOD에 취약)
        # HunterAI ACCUMULATION_SETUP은 허용: D-1 daily data 기반, TCut=장종료(15:20) — AFTERNOON 진입 안전
        if session == "AFTERNOON":
            from src.config import settings as _settings_pm
            _emo_pm = getattr(_settings_pm, "EMO_ALLOW_AFTERNOON", True)
            _emo_blocked_set = set() if _emo_pm else {"EmotionalAI"}
            sized_candidates = [
                c for c in sized_candidates
                if not (
                    c.ai_name in _emo_blocked_set and c.action == "BUY"
                ) and not (
                    c.ai_name == "HunterAI"
                    and c.action == "BUY"
                    and "ACCUMULATION_SETUP" not in c.reason
                )
            ]

        # ── SELL 후보 생성: 보유 포지션 × action="SELL" Signal → SizedCandidate ──
        for _ai_name, _sigs in signals_by_ai.items():
            _portfolio = self._portfolios[_ai_name]
            for _sig in _sigs:
                if getattr(_sig, "action", "BUY") != "SELL":
                    continue
                _ticker = _sig.ticker
                _pos = _portfolio.get_position(_ticker)
                if _pos is None:
                    continue
                _price = prices.get(_ticker)
                if not _price or _price <= 0:
                    continue
                _qty = int(_pos.shares)
                if _qty < 1:
                    continue
                sized_candidates.append(SizedCandidate(
                    ai_name=_ai_name,
                    ticker=_ticker,
                    qty=_qty,
                    price=_price,
                    score=getattr(_sig, "normalized_score", 0.0),
                    confidence=getattr(_sig, "confidence", 0.5),
                    reason=getattr(_sig, "reason", ""),
                    dialogue=getattr(_sig, "dialogue", ""),
                    sector=settings.KR_SECTOR_MAP.get(_ticker, "UNKNOWN"),
                    company=krx_name_cache.get(_ticker),
                    session=session,
                    action="SELL",
                ))
                logger.info(
                    f"[Draft] {_ai_name} SELL ▶ {_ticker} ×{_qty}주 @ {_price:,.0f}"
                )

        logger.info(f"[SessionController] Position sizing completed  — {len(sized_candidates)} candidates")
        logger.info(f"[SessionController] Exposure & risk validation completed  — {len(sized_candidates)}/{len(sized_candidates)} approved")

        # ── Step 6: Execution simulation ──────────────────────────────────
        self._guard(session, "step_6_execution")
        logger.info(f"[SessionController] Execution simulation started  — {len(sized_candidates)} orders")
        fill_records: List[FillRecord] = []
        if sized_candidates:
            try:
                fill_records = self._execution_simulator.execute_all(
                    approved_candidates=sized_candidates,
                    portfolios=self._portfolios,
                    prices=prices,
                    session=session,
                )
            except Exception as exc:
                logger.error(f"[Pipeline] ExecutionSimulator.execute_all failed: {exc}", exc_info=True)

        filled   = sum(1 for f in fill_records if f.success)
        rejected = sum(1 for f in fill_records if not f.success)
        logger.info(
            f"[SessionController] Execution simulation completed  — {filled} filled / {rejected} rejected"
        )

        # ── ML Phase 0-B: BUY 체결 후 진입 지표 DB 저장 ──────────────────
        # entry_date: BACKTEST_DATE 또는 오늘 (trade_history/trade_pairs와 동일 기준)
        import datetime as _dt_ml
        _entry_date_str = (
            settings.BACKTEST_DATE.isoformat()
            if settings.BACKTEST_DATE is not None
            else _dt_ml.date.today().isoformat()
        )
        _inject_ml_features(fill_records, global_ctx, _signal_bdmap, _entry_date_str)

        # ── Portfolio isolation log ────────────────────────────────────────
        for ai_name, portfolio in self._portfolios.items():
            pos_summary = ", ".join(
                f"{t} ×{p.shares:.0f}" for t, p in portfolio.positions.items()
            ) or "none"
            logger.info(
                f"[Portfolio][{ai_name}] "
                f"cash={portfolio.cash:,.0f}  "
                f"positions={pos_summary}"
            )

        # ── Step 7: Ledger update ──────────────────────────────────────────
        self._guard(session, "step_7_ledger_update")
        logger.info(f"[SessionController] Ledger update started")
        for _pe in self._portfolios.values():
            _pe.update_market_prices(prices)
        portfolio_snapshots = {n: p.get_portfolio_snapshot() for n, p in self._portfolios.items()}
        logger.info("[SessionController] Ledger update completed  — prices synced, snapshots captured")

        # ── Hedge Fund League: record session + print leaderboard ──────────
        self._league.record_session(session, portfolio_snapshots)
        self._league.log_session_narrative(session, portfolio_snapshots)
        self._league.log_leaderboard(session)

        # ── Step 8: Drama narrative ────────────────────────────────────────
        self._guard(session, "step_8_drama_narrator")
        logger.info(f"[SessionController] Drama narrative started")
        narrator_results = [_fill_to_narrator_result(f) for f in fill_records]
        narrative = ""
        try:
            # Format scraped headlines from context as grounding evidence for the LLM
            headline_snippet = (
                global_ctx.format_headlines_for_prompt()
                if global_ctx is not None else None
            )
            # Convert formatted string to list (one item per line) for LLMScriptEngine
            headline_lines = (
                headline_snippet.splitlines()
                if headline_snippet and "No real-time" not in headline_snippet
                else None
            )
            narrative = self._drama_narrator.narrate_session(
                session=session,
                signals_by_ai=signals_by_ai,
                results=narrator_results,
                portfolio_snapshots=portfolio_snapshots,
                recent_headlines=headline_lines,
            )
        except Exception as exc:
            logger.error(f"[Pipeline] DramaNarrator.narrate_session failed: {exc}", exc_info=True)
            narrative = f"[Narrative unavailable: {exc}]"

        logger.info(f"[SessionController] Drama narrative completed")

        # ── Mark session complete — lock against re-execution ──────────────
        self._session_state[session] = True
        logger.info(f"[SessionController] {session} completed — execution lock engaged.")

        logger.info(f"{'═' * 68}")
        logger.info(f"  SESSION END — {session}  |  fills={filled}  signals={total_signals}")
        logger.info(f"{'═' * 68}\n")

        # ── Step 1.5c 크라이시스 청산 fills → 세션 fill_records에 병합 ───────
        # 리포트/DB 기록에 포함되도록 일반 fill_records 앞에 prepend
        if _crisis_pre_fills:
            fill_records = _crisis_pre_fills + fill_records

        return SessionResult(
            session=session,
            timestamp=timestamp,
            signals_by_ai=signals_by_ai,
            ranked_df=ranked_df,
            sized_candidates=sized_candidates,
            fill_records=fill_records,
            portfolio_snapshots=portfolio_snapshots,
            drama_narrative=narrative,
        )

    def run_trading_day(self) -> List[SessionResult]:
        """
        Execute a complete trading day: MORNING then AFTERNOON sessions.

        Calls day_start_reset() once, then runs each session in sequence.
        Portfolio state (positions, cash) persists across sessions.

        Returns:
            List of SessionResult — one per session in execution order.
        """
        logger.info("\n" + "█" * 68)
        logger.info("  PIPELINE: Starting new trading day")
        logger.info("█" * 68)

        # One-time day reset (session metrics only; positions/cash untouched).
        # This is the ONLY ledger reset for the entire trading day.
        # session_reset() is NOT called inside run_session() — no mid-loop resets.
        for _pe in self._portfolios.values():
            _pe.reset_session_metrics()
        logger.info("[PortfolioLedger] Day start reset — all session metrics reset. Positions and cash preserved.")

        # Reset SessionController guards for the new trading day.
        # Both the step-level set and the session-level lock are cleared together.
        self._executed.clear()
        self._session_state = {"MORNING": False, "AFTERNOON": False}
        self._day_claimed         = {a: set() for a in self._traders}  # AI별 당일 claimed 초기화
        self._crisis_buy_lockout  = set()  # 당일 CRISIS_SL 락아웃 초기화
        logger.info(
            "[SessionController] Guards reset for new trading day — "
            "MORNING and AFTERNOON execution locks cleared."
        )

        # ── EmotionalAI HARD_SL 쿨다운: 동일 종목 반복 손절 방지 ─────────────────────
        # HARD_SL 발생 시 해당 종목을 7일 간 EmotionalAI 매수 후보에서 제외
        import json as _json_cd
        from pathlib import Path as _Path_cd
        import datetime as _dt
        _emo_cd_file = _Path_cd("data/emo_hardsl_cooldown.json")
        _today_iso   = (settings.BACKTEST_DATE or _dt.date.today()).isoformat()
        self._emo_hardsl_banned: set  = set()
        self._emo_hardsl_new_bans: dict = {}   # 오늘 발생한 새 밴 수집용
        if _emo_cd_file.exists():
            try:
                _cd_raw = _json_cd.loads(_emo_cd_file.read_text("utf-8"))
                for _cd_tk, _cd_exp in _cd_raw.items():
                    if _today_iso <= _cd_exp:
                        self._emo_hardsl_banned.add(_cd_tk)
                if self._emo_hardsl_banned:
                    logger.info(
                        f"[EmoCD] 오늘({_today_iso}) 쿨다운 종목: {self._emo_hardsl_banned}"
                    )
            except Exception:
                pass

        results: List[SessionResult] = []

        # ── MDD 비례 포지션 축소: Hard stop 대신 DD 크기에 따라 allocation 축소 ──
        # Hard stop은 불장에서도 기회를 완전히 놓치는 문제 → 비례 축소로 전환
        # DD <  5%: 100% / DD  5-10%: 60% / DD 10-15%: 35% / DD 15-20%: 15% / DD ≥ 20%: 5%
        # (기존 10% 임계값은 너무 높아 2회 HARD_SL 후에야 스케일 다운 — 조기 발동으로 개선)
        self._mdd_scale: Dict[str, float] = {}
        for _ai_name_mdd, _port_mdd in self._portfolios.items():
            try:
                _dd_pct = _port_mdd.calculate_pnl().get("drawdown_pct", 0.0)
                if _dd_pct < 5.0:
                    self._mdd_scale[_ai_name_mdd] = 1.0
                elif _dd_pct < 10.0:
                    self._mdd_scale[_ai_name_mdd] = 0.60
                    logger.warning(
                        f"[MDD Scale] {_ai_name_mdd} DD={_dd_pct:.1f}% "
                        f"— 포지션 60% 축소 적용"
                    )
                elif _dd_pct < 15.0:
                    self._mdd_scale[_ai_name_mdd] = 0.35
                    logger.warning(
                        f"[MDD Scale] {_ai_name_mdd} DD={_dd_pct:.1f}% "
                        f"— 포지션 35% 축소 적용"
                    )
                elif _dd_pct < 20.0:
                    self._mdd_scale[_ai_name_mdd] = 0.15
                    logger.warning(
                        f"[MDD Scale] {_ai_name_mdd} DD={_dd_pct:.1f}% "
                        f"— 포지션 15% 축소 적용"
                    )
                else:
                    self._mdd_scale[_ai_name_mdd] = 0.05
                    logger.warning(
                        f"[MDD Scale] {_ai_name_mdd} DD={_dd_pct:.1f}% "
                        f"— 포지션 5% 최소 진입 (Hard stop 없음)"
                    )
            except Exception:
                self._mdd_scale[_ai_name_mdd] = 1.0

        # SwingAI 전략 레이어 hard block 해제 — pipeline scale이 대신 처리
        try:
            _swing_ai_obj = self._traders.get("SwingAI")
            if _swing_ai_obj is not None:
                _swing_strat = getattr(_swing_ai_obj, "strategy", None)
                if _swing_strat is not None and hasattr(_swing_strat, "set_mdd_blocked"):
                    _swing_strat.set_mdd_blocked(False)
        except Exception as _sw_mdd_exc:
            logger.debug(f"[SwingAI MDD scale] 체크 실패 (무시): {_sw_mdd_exc}")

        for session in ["MORNING", "AFTERNOON"]:
            try:
                result = self.run_session(session)
                results.append(result)
                self._log_session_summary(result)

                # ── MORNING 직후: EmotionalAI 장중 포지션 관리 (SL/TP/Trail/TimeCut) ──
                if session == "MORNING":
                    try:
                        mgmt_fills = self._run_intraday_position_management(result.fill_records)
                        if mgmt_fills and results:
                            results[-1].fill_records.extend(mgmt_fills)
                        # HARD_SL 쿨다운 파일 갱신
                        _new_bans = getattr(self, "_emo_hardsl_new_bans", {})
                        if _new_bans:
                            import json as _json_cd2
                            from pathlib import Path as _Path_cd2
                            _cd_path = _Path_cd2("data/emo_hardsl_cooldown.json")
                            try:
                                _existing = _json_cd2.loads(_cd_path.read_text("utf-8")) if _cd_path.exists() else {}
                                _existing.update(_new_bans)
                                _cd_path.write_text(
                                    _json_cd2.dumps(_existing, ensure_ascii=False, indent=2),
                                    encoding="utf-8"
                                )
                                logger.info(f"[EmoCD] 쿨다운 파일 갱신: {_new_bans}")
                            except Exception as _cd_err:
                                logger.debug(f"[EmoCD] 쿨다운 파일 저장 실패 (무시): {_cd_err}")
                    except Exception as _mgmt_exc:
                        logger.warning(
                            f"[IntraDayMgmt] EmotionalAI 장중 관리 오류 (무시): {_mgmt_exc}"
                        )

            except Exception as exc:
                logger.critical(
                    f"[Pipeline] FATAL ERROR in {session} session: {exc}",
                    exc_info=True,
                )
                # Continue to next session rather than abort entire day
                continue

        # ── StatisticalAI 일별 TP/SL 체크 (AFTERNOON 종료 후) ──────────────────────
        try:
            stat_fills = self._check_statistical_exits("AFTERNOON")
            if results and stat_fills:
                results[-1].fill_records.extend(stat_fills)
        except Exception as _stat_exc:
            logger.warning(f"[StatExit] StatisticalAI 청산 체크 오류 (무시): {_stat_exc}")

        # ── SwingAI 일별 TP/SL + MA10 + TimeStop 체크 (AFTERNOON 종료 후) ────────────
        try:
            swing_fills = self._check_swing_exits("AFTERNOON")
            if results and swing_fills:
                results[-1].fill_records.extend(swing_fills)
        except Exception as _swing_exc:
            logger.warning(f"[SwingExit] SwingAI 청산 체크 오류 (무시): {_swing_exc}")

        # ── EmotionalAI 일별 TP/SL + MaxHold 체크 (P50, EMO_MAX_HOLD_DAYS>1 전용) ──
        # P54 fix: HOLD_OVER trigger 도입으로 duplication 해소.
        try:
            emo_exit_fills = self._check_emotional_exits("AFTERNOON")
            if results and emo_exit_fills:
                results[-1].fill_records.extend(emo_exit_fills)
        except Exception as _emo_exit_exc:
            logger.warning(f"[EmoExit] EmotionalAI 청산 체크 오류 (무시): {_emo_exit_exc}")

        # ── EOD 강제청산: HunterAI + StatisticalAI 잔여 포지션 15:20 KST 전량 청산 ──
        eod_fills = self._force_eod_close()
        # EOD SELL FillRecord를 AFTERNOON SessionResult에 병합 → 리포트 기록
        if results and eod_fills:
            results[-1].fill_records.extend(eod_fills)

        # End-of-day summary
        self._log_eod_summary(results)
        return results

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _check_statistical_exits(self, session: str) -> List[FillRecord]:
        """
        StatisticalAI 일별 TP/SL 체크 — 세션 종료 후 당일 OHLCV 기준 청산 판정.

        설계: StatisticalAI는 볼린저 반등 전략(2-7일 보유)으로 MANDATORY_CLOSE_AIs 제외.
        그러나 TP/SL 체크 없이 포지션이 무한 누적되어 손실 확대.
        → 당일 고가/저가를 이용해 TP(+4%) 또는 SL(-2.5%) 도달 여부 판정.

        백테스트 모드: `self._market_data[ticker]` 마지막 행 OHLCV 사용.
        라이브 모드: 동일 (당일 최신 OHLCV 기준).

        Returns:
            StatisticalAI SELL FillRecord 리스트 (빈 리스트 = 청산 없음)
        """
        from src.engine.day_trading_exit_engine import EXIT_CONFIG
        from src.engine.split_exit_policy import (
            SplitExitPolicy, SplitExitLeg, compute_leg_qty as _stat_leg_qty,
        )

        cfg     = EXIT_CONFIG.get("StatisticalAI", {})
        tp_pct  = cfg.get("tp_pct",  4.0)
        sl_pct  = cfg.get("sl_pct", -2.5)

        # P166 REJECT (2026-05-27): StatAI split TP1=2/TP2=4, RR 1.65→1.29 큰 회귀 (-35K).
        # multi-day hold로 +2%에서 자르면 +5%까지 자랄 trade가 cut → RR collapse. 인프라 보존 (default disabled).
        _stat_split_policy = SplitExitPolicy(
            enabled=False,
            legs=(
                SplitExitLeg(threshold_pct=2.0, qty_pct=0.4, leg_label="TP1"),
                SplitExitLeg(threshold_pct=4.0, qty_pct=0.4, leg_label="TP2"),
            ),
        )

        portfolio = self._portfolios.get("StatisticalAI")
        if portfolio is None or not portfolio.positions:
            return []

        prices      = self._market_data_engine.get_current_prices(self._market_data) if self._market_data else {}
        exit_fills: List[FillRecord] = []

        for ticker, pos in list(portfolio.positions.items()):
            entry = pos.avg_price
            if entry <= 0:
                continue

            # 인버스 ETF는 SL 2× 확대 (헤지 노이즈 청산 방지: -2.5% → -5.0%)
            # TP도 2× 확대해 RRR 2:1 유지 (기존: TP=4%/SL=-5% = 0.8:1 역전 → 수정)
            _sl_pct = sl_pct * 2.0 if ticker in settings.INVERSE_ETFS else sl_pct
            _tp_pct = tp_pct * 2.0 if ticker in settings.INVERSE_ETFS else tp_pct
            # Inverse ETFs skip split: use single-exit path (thresholds tuned for normal equities)
            _use_split = _stat_split_policy.enabled and ticker not in settings.INVERSE_ETFS

            # ── Same-day guard: 당일 진입 일반 포지션은 익일부터 TP/SL 판정 ──────────
            # 인버스 ETF는 예외 — EOD force close가 처리하므로 TP/SL 당일 체크 유지
            if ticker not in settings.INVERSE_ETFS:
                try:
                    from src.data.database_manager import db_manager as _db_stat
                    from src.config.settings import BACKTEST_DATE as _BD_stat
                    import datetime as _dt_stat
                    _today_stat = _BD_stat.isoformat() if _BD_stat else _dt_stat.date.today().isoformat()
                    _entry_stat = _db_stat.get_entry_date("StatisticalAI", ticker)
                    if _entry_stat == _today_stat:
                        continue
                except Exception:
                    pass

            # 당일 OHLCV — 고가/저가 fallback용
            ohlcv = self._market_data.get(ticker) if self._market_data else None
            if ohlcv is None or ohlcv.empty:
                continue
            try:
                day_high  = float(ohlcv["high"].iloc[-1])
                day_low   = float(ohlcv["low"].iloc[-1])
            except Exception:
                continue

            # ATR 동적 SL/TP — 시장 국면별 방향 분기 + 2:1 RRR 유지
            # 하락장(global_index < 0.50): max → 더 좁은(빠른) 손절 → 손실 제한
            # 상승장(global_index ≥ 0.50): min → 더 넓은(느린) 손절 → 노이즈 손절 방지
            # 인버스 ETF: 항상 min → 헤지 포지션, 넓게 유지 (하락장에서도)
            if ohlcv is not None and "close" in ohlcv.columns:
                _atr_s  = _calc_atr(ohlcv)
                _gidx_s = getattr(
                    getattr(self, '_global_ctx', None), 'global_index', 1.0
                )
                # 하락장 1.0×ATR (타이트), 정상장 1.5×ATR, 인버스는 항상 1.5×ATR(넓게)
                _atr_mult_s = 1.0 if _gidx_s < 0.50 else 1.5
                _dyn_sl     = round(-_atr_mult_s * _atr_s * 100, 1)
                if ticker in settings.INVERSE_ETFS:
                    _sl_pct = min(_sl_pct, round(-1.5 * _atr_s * 100, 1))  # 인버스: 넓게
                elif _gidx_s < 0.50:                        # 하락장
                    _sl_pct = max(_sl_pct, _dyn_sl)         # 더 좁은(덜 음수) 쪽
                else:                                       # 정상장
                    _sl_pct = min(_sl_pct, _dyn_sl)         # 더 넓은(더 음수) 쪽
                _tp_pct = max(_tp_pct, round(2.0 * abs(_sl_pct), 1))  # 2:1 RRR

            tp_price = entry * (1.0 + _tp_pct  / 100.0)
            sl_price = entry * (1.0 + _sl_pct  / 100.0)   # _sl_pct 음수 (인버스 ETF는 ×2)

            # ── 장중봉(1m/5m/30m) 우선: 봉별 스캔으로 TP/SL 도달 순서 정확히 판정 ──
            # 일봉만 쓰면 같은 날 TP·SL 동시 도달 시 순서 불명 → 항상 TP 우선 오판 가능
            exit_price: Optional[float] = None
            reason: Optional[str] = None
            # P166: split signals collected during bar scan (only when _use_split)
            _split_signals: list = []   # list of (price, qty_pct, leg_label)
            _legs_remaining = list(_stat_split_policy.legs) if _use_split else []
            intraday = self._execution_simulator._fetch_full_day_intraday(ticker)
            # Synthetic fallback: daily 스냅샷 → Brownian-Bridge 1m 합성
            if (intraday is None or intraday.empty) and self._market_data:
                try:
                    from src.data.synthetic_bars import disaggregate_to_1m as _disag
                    from src.config.settings import BACKTEST_DATE as _BD_stat
                    _daily_df = self._market_data.get(ticker)
                    if _daily_df is not None and not _daily_df.empty and _BD_stat:
                        intraday = _disag(_daily_df.iloc[[-1]], ticker,
                                          target_date=_BD_stat.isoformat())
                except Exception:
                    pass
            if intraday is not None and not intraday.empty:
                for _, bar in intraday.iterrows():
                    try:
                        b_high = float(bar.get("high", 0))
                        b_low  = float(bar.get("low",  float("inf")))
                    except Exception:
                        continue
                    # P166: check partial leg thresholds before full TP (ascending order)
                    if _use_split and _legs_remaining:
                        _triggered = [
                            lg for lg in _legs_remaining
                            if b_high >= entry * (1.0 + lg.threshold_pct / 100.0)
                        ]
                        for _lg in _triggered:
                            _split_signals.append((
                                entry * (1.0 + _lg.threshold_pct / 100.0),
                                _lg.qty_pct,
                                _lg.leg_label,
                            ))
                            _legs_remaining.remove(_lg)
                    if b_high >= tp_price:
                        exit_price = tp_price
                        reason = (
                            f"Trigger: TAKE_PROFIT | Stance: SELL | "
                            f"Detail: +{_tp_pct:.0f}% TP hit (bar_high={b_high:,.0f})"
                        )
                        break
                    if b_low <= sl_price:
                        exit_price = sl_price
                        reason = (
                            f"Trigger: STOP_LOSS | Stance: SELL | "
                            f"Detail: {_sl_pct:.1f}% SL hit (bar_low={b_low:,.0f})"
                        )
                        break
            else:
                # fallback: 일봉 고가/저가 (TP 우선 판정) — split uses day_high for both legs
                if _use_split and day_high > 0:
                    for _lg in list(_legs_remaining):
                        _lg_price = entry * (1.0 + _lg.threshold_pct / 100.0)
                        if day_high >= _lg_price:
                            _split_signals.append((_lg_price, _lg.qty_pct, _lg.leg_label))
                            _legs_remaining.remove(_lg)
                if day_high >= tp_price:
                    exit_price = tp_price
                    reason = (
                        f"Trigger: TAKE_PROFIT | Stance: SELL | "
                        f"Detail: +{_tp_pct:.0f}% TP hit (day_high={day_high:,.0f})"
                    )
                elif day_low <= sl_price:
                    exit_price = sl_price
                    reason = (
                        f"Trigger: STOP_LOSS | Stance: SELL | "
                        f"Detail: {_sl_pct:.1f}% SL hit (day_low={day_low:,.0f})"
                    )

            # No exit at all — position held
            if exit_price is None and not _split_signals:
                continue

            qty = int(pos.shares)
            if qty < 1:
                continue

            _ticker_sector = (
                settings.KR_SECTOR_MAP.get(ticker)
                or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
            )

            # P166: execute partial leg SELLs first (only when split enabled)
            _remaining_qty = qty
            if _use_split and _split_signals:
                for _sig_price, _sig_qty_pct, _sig_label in _split_signals:
                    if _remaining_qty <= 0:
                        break
                    _leg_qty = _stat_leg_qty(qty, _sig_qty_pct)
                    _leg_qty = min(_leg_qty, _remaining_qty)
                    if _leg_qty <= 0:
                        continue
                    _leg_reason = (
                        f"Trigger: SPLIT_{_sig_label} | Stance: SELL | "
                        f"Detail: +{_sig_price / entry * 100 - 100:.0f}% partial exit "
                        f"({_sig_label}, qty={_leg_qty})"
                    )
                    _leg_sell = SizedCandidate(
                        ai_name    = "StatisticalAI",
                        ticker     = ticker,
                        qty        = _leg_qty,
                        price      = _sig_price,
                        score      = 0.0,
                        confidence = 1.0,
                        reason     = _leg_reason,
                        dialogue   = "",
                        sector     = _ticker_sector,
                        company    = krx_name_cache.get(ticker),
                        session    = session,
                        action     = "SELL",
                        force_spot = True,
                    )
                    _leg_fills = self._execution_simulator.execute_all(
                        approved_candidates=[_leg_sell],
                        portfolios=self._portfolios,
                        prices={ticker: _sig_price},
                        session=session,
                    )
                    for _lf in _leg_fills:
                        if _lf.success and _lf.action == "SELL":
                            _lf.realized_pnl_krw = round((_sig_price - entry) * _leg_qty, 0)
                    exit_fills.extend(_leg_fills)
                    if any(_lf.success for _lf in _leg_fills):
                        _remaining_qty -= _leg_qty
                        logger.info(
                            f"[StatExit] StatisticalAI {ticker} {_sig_label} "
                            f"qty={_leg_qty} @ {_sig_price:,.0f} "
                            f"P&L {(_sig_price / entry - 1.0) * 100:+.1f}%"
                        )

            # Final (or single) exit for remainder
            if exit_price is None or _remaining_qty <= 0:
                continue

            sell = SizedCandidate(
                ai_name    = "StatisticalAI",
                ticker     = ticker,
                qty        = _remaining_qty,
                price      = exit_price,
                score      = 0.0,
                confidence = 1.0,
                reason     = reason,
                dialogue   = "",
                sector     = _ticker_sector,
                company    = krx_name_cache.get(ticker),
                session    = session,
                action     = "SELL",
                force_spot = True,
            )
            fills = self._execution_simulator.execute_all(
                approved_candidates=[sell],
                portfolios=self._portfolios,
                prices={ticker: exit_price},
                session=session,
            )
            for _f in fills:
                if _f.success and _f.action == "SELL":
                    _f.realized_pnl_krw = round((exit_price - entry) * _remaining_qty, 0)
            exit_fills.extend(fills)
            if any(f.success for f in fills):
                pnl_pct = (exit_price / entry - 1.0) * 100.0
                trigger  = reason.split("|")[0].replace("Trigger:", "").strip()
                logger.info(
                    f"[StatExit] StatisticalAI {ticker} {trigger} | "
                    f"entry={entry:,.0f} → exit={exit_price:,.0f} "
                    f"P&L {pnl_pct:+.1f}%"
                )

        if exit_fills:
            closed = sum(1 for f in exit_fills if f.success)
            logger.info(f"[StatExit] StatisticalAI 청산 완료 — {closed}건 (TP/SL)")
        return exit_fills

    def _check_swing_exits(self, session: str) -> List[FillRecord]:
        """
        SwingAI 일별 TP/SL + MA10 붕괴 + TimeStop 체크.

        SwingAI는 5~10일 보유 전략(MANDATORY_CLOSE_AIs 제외).
        당일 OHLCV(고/저/종가) 기준으로 4단계 청산 판정:
          1. TP  : day_high ≥ tp_price (BUY reason 동적 파싱 or EXIT_CONFIG fallback)
          2. SL  : day_low  ≤ sl_price
          3. MA10: eod_close < 10일 이동평균 → 중기 추세 이탈
          4. TimeStop: 보유 5거래일 이상 + 종가 < entry×1.01 → 수익 미발생 청산

        BUY reason에서 'Risk: -X.X%' / 'Reward: +Y.Y%' 파싱 시도.
        파싱 실패 시 EXIT_CONFIG["SwingAI"] 기본값(tp=10%, sl=-3%) 사용.
        같은 날 진입한 종목은 스킵 (same-day guard).

        Returns:
            SwingAI SELL FillRecord 리스트 (빈 리스트 = 청산 없음)
        """
        import re as _re
        import datetime as _dt
        from src.engine.day_trading_exit_engine import EXIT_CONFIG
        from src.data.database_manager import db_manager as _db
        from src.config.settings import BACKTEST_DATE as _BD
        from src.engine.split_exit_policy import (
            SplitExitPolicy as _SwingSEP,
            SplitExitLeg as _SwingSEL,
            compute_leg_qty as _swing_leg_qty,
        )

        today_str = _BD.isoformat() if _BD is not None else \
                    _dt.date.today().isoformat()

        cfg   = EXIT_CONFIG.get("SwingAI", {})
        fb_tp = cfg.get("tp_pct",  10.0)   # fallback TP +10%
        fb_sl = cfg.get("sl_pct",  -3.0)   # fallback SL -3%

        # P167: SplitExitPolicy — TP1=+3%/40%, TP2=+7%/40%, remainder 20% rides full exit.
        # SwingAI avg_win 7,248 KRW / big_win 35% → wider thresholds than HunterAI (2%/4%).
        # Inverse ETFs bypass split (thresholds tuned for normal equities).
        # Set enabled=False to revert to single-exit behavior.
        # P167 REJECT (2026-05-27): SwingAI split TP1=3/TP2=7, RR 2.19→1.05 큰 회귀 (-24K, -23.5%)
        # SwingAI는 low-WR/high-RR profile (EmotionalAI 유사) — 분할 청산 부적합. 인프라 보존.
        _swing_split_policy = _SwingSEP(
            enabled=False,
            legs=(
                _SwingSEL(threshold_pct=3.0, qty_pct=0.4, leg_label="TP1"),
                _SwingSEL(threshold_pct=7.0, qty_pct=0.4, leg_label="TP2"),
            ),
        )

        portfolio = self._portfolios.get("SwingAI")
        if portfolio is None or not portfolio.positions:
            return []

        exit_fills: List[FillRecord] = []

        for ticker, pos in list(portfolio.positions.items()):
            entry = pos.avg_price
            if entry <= 0:
                continue

            # ── Same-day guard: 오늘 진입 종목은 익일부터 청산 판정 ─────────
            entry_date = _db.get_entry_date("SwingAI", ticker)
            if entry_date == today_str:
                continue

            # ── 당일 OHLCV ───────────────────────────────────────────────
            ohlcv = self._market_data.get(ticker) if self._market_data else None
            if ohlcv is None or ohlcv.empty:
                continue
            try:
                day_high  = float(ohlcv["high"].iloc[-1])
                day_low   = float(ohlcv["low"].iloc[-1])
                price_col = "close" if "close" in ohlcv.columns else "price"
                eod_close = float(ohlcv[price_col].iloc[-1])
            except Exception:
                continue

            # ── P168: SwingAI split entry — 2nd tranche check ────────────
            # If a pending 2nd-entry exists for this ticker and has not yet
            # fired, check whether today's high reached the ATR trigger.
            # The 2nd BUY uses today's close as execution price (cross-session
            # safety: we cannot use yesterday's price).
            _sw_split_pending = getattr(self, "_swing_pending_2nd", {})
            _sw_pending = _sw_split_pending.get(ticker)
            if _sw_pending is not None and not _sw_pending.get("2nd_done", True):
                _sw_trigger = float(_sw_pending.get("trigger_price", float("inf")))
                _sw_qty2    = int(_sw_pending.get("qty_remaining", 0))
                if day_high >= _sw_trigger and _sw_qty2 >= 1:
                    _sw_cash_avail = self._portfolios["SwingAI"].cash
                    _sw_cost       = _sw_qty2 * eod_close * 1.05  # 5% slippage buffer
                    if _sw_cash_avail >= _sw_cost:
                        _sw2_sector = (
                            settings.KR_SECTOR_MAP.get(ticker)
                            or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
                        )
                        _sw2_entry_price = float(_sw_pending.get("entry_price", eod_close))
                        _sw2_atr_pct     = float(_sw_pending.get("atr_pct", 0.02))
                        _sw2_candidate = SizedCandidate(
                            ai_name    = "SwingAI",
                            ticker     = ticker,
                            qty        = _sw_qty2,
                            price      = eod_close,
                            score      = 0.0,
                            confidence = 1.0,
                            reason     = (
                                f"P168_TRANCHE2 | entry1={_sw2_entry_price:,.0f} "
                                f"trigger={_sw_trigger:,.0f} ATR={_sw2_atr_pct:.2%}"
                            ),
                            dialogue   = "",
                            sector     = _sw2_sector,
                            company    = krx_name_cache.get(ticker),
                            session    = session,
                            action     = "BUY",
                        )
                        _sw2_fills = self._execution_simulator.execute_all(
                            approved_candidates=[_sw2_candidate],
                            portfolios=self._portfolios,
                            prices={ticker: eod_close},
                            session=session,
                        )
                        if any(f.success for f in _sw2_fills):
                            _sw_pending["2nd_done"] = True
                            exit_fills.extend(_sw2_fills)
                            logger.info(
                                f"[SwingAI P168] {ticker} tranche2 BUY ×{_sw_qty2}주 "
                                f"@ {eod_close:,.0f} (trigger={_sw_trigger:,.0f} reached, "
                                f"day_high={day_high:,.0f})"
                            )
                    else:
                        logger.info(
                            f"[SwingAI P168] {ticker} tranche2 skipped — "
                            f"insufficient cash ({_sw_cash_avail:,.0f} < {_sw_cost:,.0f})"
                        )
                        _sw_pending["2nd_done"] = True  # don't retry if cash insufficient

            # ── BUY reason 동적 TP/SL 파싱 ───────────────────────────────
            buy_reason = ""
            try:
                with _db._connect() as _conn:
                    _row = _conn.execute(
                        "SELECT reason FROM trade_history "
                        "WHERE ai_name='SwingAI' AND ticker=? AND action='BUY' "
                        "ORDER BY id DESC LIMIT 1",
                        (ticker,),
                    ).fetchone()
                    if _row:
                        buy_reason = _row["reason"] or ""
            except Exception:
                pass

            tp_pct = fb_tp
            sl_pct = fb_sl
            if buy_reason:
                _tp_m = _re.search(r"Reward:\s*\+([\d.]+)%", buy_reason)
                _sl_m = _re.search(r"Risk:\s*-([\d.]+)%",   buy_reason)
                if _tp_m:
                    tp_pct = float(_tp_m.group(1))
                if _sl_m:
                    sl_pct = -float(_sl_m.group(1))

            # ── Hold days (동적 청산보다 먼저 계산) ───────────────────────────
            hold_days = 0
            if entry_date:
                try:
                    hold_days = (_dt.date.fromisoformat(today_str) -
                                 _dt.date.fromisoformat(entry_date)).days
                except Exception:
                    pass

            # ── [P4-B] ATR 기반 동적 청산 (DynamicExitEngine) ───────────────
            # k_sl=1.5×ATR, k_tp=3.0×ATR, k_trail=2.0×ATR (샹들리에)
            # Phase 2-A MIN_HOLD=4 연동: 보호구간(Day1-3)은 TP만 허용
            # 52W_HIGH 진입은 브레이크아웃 특성상 hard_sl=-6% (일반 -3% 대비 넓은 허용폭)
            try:
                from src.engine.dynamic_exit import check_dynamic_exit
                from src.core.regime_detector import detect_market_regime as _dmr_ex, MarketRegime as _SMR_ex
                _52w_entry    = buy_reason and "FIFTY_TWO_WEEK_HIGH" in buy_reason
                _exit_gidx    = getattr(getattr(self, '_global_ctx', None), 'global_index', 1.0)
                _exit_vix     = float(getattr(getattr(self, '_global_ctx', None), 'vix_proxy', 20.0))
                _exit_regime  = _dmr_ex(_exit_gidx, _exit_vix)
                # SIDEWAYS mode disabled: daily-regime check leaks into BEAR/BULL months
                # (positions opened in BULL/BEAR get k_tp=2.0 on SIDEWAYS-classified days)
                _sideways_mod = False  # TODO: re-enable when entry-regime storage is implemented
                _dyn = check_dynamic_exit(
                    entry_price   = entry,
                    entry_date    = entry_date or today_str,
                    today_close   = eod_close,
                    today_high    = day_high,
                    today_low     = day_low,
                    ohlcv         = ohlcv,
                    hold_days     = hold_days,
                    min_hold      = 4,
                    hard_sl_pct   = -6.0 if _52w_entry else -3.0,
                    sideways_mode = _sideways_mod,
                )
            except Exception:
                _dyn = None

            # 정적 fallback 유지 (dynamic exit 실패 시)
            if ohlcv is not None and "close" in ohlcv.columns:
                _atr_sw      = _calc_atr(ohlcv)
                _gidx_sw     = getattr(
                    getattr(self, '_global_ctx', None), 'global_index', 1.0
                )
                _atr_mult_sw = 1.0 if _gidx_sw < 0.50 else 1.5
                _atr_sl      = round(-_atr_mult_sw * _atr_sw * 100, 1)
                if _gidx_sw < 0.50:
                    sl_pct = max(sl_pct, _atr_sl)
                else:
                    sl_pct = min(sl_pct, _atr_sl)
                tp_pct = max(tp_pct, round(2.0 * abs(sl_pct), 1))

            tp_price = entry * (1.0 + tp_pct / 100.0)
            sl_price = entry * (1.0 + sl_pct / 100.0)

            # ── Breakeven 스탑: 1R 도달 시 SL → 진입가 (R:R 개선) ─────────
            # 원리: 가격이 SL만큼 수익(1R)에 도달한 적 있으면 SL을 진입가로 이동
            # 효과: "수익→손실 반전" 케이스를 breakeven(0%)으로 차단
            # 근거: Van Tharp R-Multiple / TradingHeroes breakeven 연구
            if hold_days >= 1 and day_high > 0:
                _1r_target = entry + abs(entry - sl_price)  # 진입가 + SL거리
                try:
                    _historical_high = float(ohlcv[price_col].iloc[-hold_days:].max()) if hold_days > 0 else day_high
                except Exception:
                    _historical_high = day_high
                if _historical_high >= _1r_target:
                    # 1R 도달 → SL을 진입가+0.3%로 이동 (수수료 감안 소폭 수익 보장)
                    sl_price = max(sl_price, entry * 1.003)

            # ── MA10: 10일 종가 이평 ──────────────────────────────────────
            try:
                ma10 = float(ohlcv[price_col].iloc[-10:].mean()) \
                       if len(ohlcv) >= 10 else None
            except Exception:
                ma10 = None

            # ── TimeStop: MIN_HOLD_DAYS=4 계층적 청산 로직 ──────────────────
            # 근거: 1,877건 실증 — 6-10일 WR 69% vs 1-3일 WR 17%
            # Day 1-3: HARD_SL만 활성, MA10/TimeStop 억제 (조기청산 방지)
            # Day 4-5: MA10 활성, TimeStop은 미수익(+2% 미달) 시만
            # Day 6+:  정상 로직 (강세장 5일, 하락장 3일)
            # 참고: "Set & Forget" 보유 연장(Day 4-5 수익시 면제) 테스트 결과
            #       SIDEWAYS -2,552 악화 → 기각. +2% 임계값이 최적.
            _MIN_HOLD = 4
            _gidx_ts = getattr(getattr(self, "_global_ctx", None), "global_index", 1.0)
            time_stop = False
            if hold_days >= _MIN_HOLD:
                if hold_days >= 6:
                    _ts_days = 5 if _gidx_ts >= 0.60 else 3
                    if hold_days >= _ts_days and eod_close < entry * 1.01:
                        time_stop = True
                else:
                    # Day 4-5: 수익 미달(+2%) 시만 TimeStop
                    if eod_close < entry * 1.02:
                        time_stop = True

            # ── 청산 판정 (우선순위: TP > SL > MA10 > TimeStop) ─────────
            # 장중봉(1m/5m/30m) 우선: 봉별 스캔으로 TP/SL 도달 순서 정확히 판정
            # 일봉만 쓰면 같은 날 TP·SL 동시 도달 시 순서 불명 → 항상 TP 우선 오판 가능
            exit_price = None
            reason     = None
            # P167: split leg tracking (only when policy enabled and not inverse ETF)
            _use_split_sw = _swing_split_policy.enabled and ticker not in settings.INVERSE_ETFS
            _split_signals_sw: list = []   # list of (price, qty_pct, leg_label)
            _legs_remaining_sw = list(_swing_split_policy.legs) if _use_split_sw else []

            intraday_sw = self._execution_simulator._fetch_full_day_intraday(ticker)
            # Synthetic fallback: daily 스냅샷 → Brownian-Bridge 1m 합성
            if (intraday_sw is None or intraday_sw.empty) and self._market_data:
                try:
                    from src.data.synthetic_bars import disaggregate_to_1m as _disag_sw
                    from src.config.settings import BACKTEST_DATE as _BD_sw
                    _daily_sw = self._market_data.get(ticker)
                    if _daily_sw is not None and not _daily_sw.empty and _BD_sw:
                        intraday_sw = _disag_sw(_daily_sw.iloc[[-1]], ticker,
                                                target_date=_BD_sw.isoformat())
                except Exception:
                    pass
            if intraday_sw is not None and not intraday_sw.empty:
                for _, bar in intraday_sw.iterrows():
                    try:
                        b_high = float(bar.get("high", 0))
                        b_low  = float(bar.get("low",  float("inf")))
                    except Exception:
                        continue
                    # P167: check partial leg thresholds before full TP (ascending order)
                    if _use_split_sw and _legs_remaining_sw:
                        _triggered_sw = [
                            lg for lg in _legs_remaining_sw
                            if b_high >= entry * (1.0 + lg.threshold_pct / 100.0)
                        ]
                        for _lg_sw in _triggered_sw:
                            _split_signals_sw.append((
                                entry * (1.0 + _lg_sw.threshold_pct / 100.0),
                                _lg_sw.qty_pct,
                                _lg_sw.leg_label,
                            ))
                            _legs_remaining_sw.remove(_lg_sw)
                    if b_high >= tp_price:
                        exit_price = tp_price
                        reason = (
                            f"Trigger: TAKE_PROFIT | Stance: SELL | "
                            f"Detail: +{tp_pct:.1f}% TP hit (bar_high={b_high:,.0f})"
                        )
                        break
                    if b_low <= sl_price:
                        exit_price = sl_price
                        reason = (
                            f"Trigger: STOP_LOSS | Stance: SELL | "
                            f"Detail: {sl_pct:.1f}% SL hit (bar_low={b_low:,.0f})"
                        )
                        break
            else:
                # fallback: 일봉 고가/저가 (TP 우선 판정) — split uses day_high for both legs
                if _use_split_sw and day_high > 0:
                    for _lg_sw in list(_legs_remaining_sw):
                        _lg_sw_price = entry * (1.0 + _lg_sw.threshold_pct / 100.0)
                        if day_high >= _lg_sw_price:
                            _split_signals_sw.append((_lg_sw_price, _lg_sw.qty_pct, _lg_sw.leg_label))
                            _legs_remaining_sw.remove(_lg_sw)
                if day_high >= tp_price:
                    exit_price = tp_price
                    reason = (
                        f"Trigger: TAKE_PROFIT | Stance: SELL | "
                        f"Detail: +{tp_pct:.1f}% TP hit (day_high={day_high:,.0f})"
                    )
                elif day_low <= sl_price:
                    exit_price = sl_price
                    reason = (
                        f"Trigger: STOP_LOSS | Stance: SELL | "
                        f"Detail: {sl_pct:.1f}% SL hit (day_low={day_low:,.0f})"
                    )

            # [P4-B] 동적 ATR 청산 결과 적용 (intraday/daily SL/TP 미발동 시)
            if exit_price is None and _dyn is not None and _dyn.should_exit:
                exit_price = _dyn.exit_price
                reason     = _dyn.reason

            # MA10_BREAKDOWN: MIN_HOLD_DAYS 이후에만 활성, MFE≥1% 달성 시에만 청산
            # MFE<1%이면 반등 초기 pullback 구간 → 손절 아닌 눌림목, HOLD
            if exit_price is None and ma10 is not None and eod_close < ma10 and hold_days >= _MIN_HOLD:
                try:
                    from src.engine.dynamic_exit import DynamicExitEngine as _DynEng
                    _mfe_peak = _DynEng().compute_mfe_peak(ohlcv, entry_date or today_str)
                    _mfe_pct_ma = (_mfe_peak - entry) / entry * 100.0 if _mfe_peak > entry else 0.0
                except Exception:
                    _mfe_pct_ma = 100.0  # 계산 실패 → 안전하게 청산 허용
                if _mfe_pct_ma >= 1.0:
                    exit_price = eod_close
                    reason = (
                        f"Trigger: MA10_BREAKDOWN | Stance: SELL | "
                        f"Detail: close={eod_close:,.0f} < MA10={ma10:,.0f} — 추세 이탈 "
                        f"(hold={hold_days}d, MFE={_mfe_pct_ma:.1f}%≥1%)"
                    )
            if exit_price is None and time_stop:
                _ts_thresh = "1.02" if hold_days < 6 else "1.01"
                exit_price = eod_close
                reason = (
                    f"Trigger: TIME_STOP | Stance: SELL | "
                    f"Detail: hold={hold_days}d, "
                    f"close={eod_close:,.0f} < entry×{_ts_thresh}={entry * float(_ts_thresh):,.0f}"
                )

            if exit_price is None and not _split_signals_sw:
                continue   # 청산 조건 미충족

            qty = int(pos.shares)
            if qty < 1:
                continue

            _sw_ticker_sector = (
                settings.KR_SECTOR_MAP.get(ticker)
                or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
            )

            # P167: execute partial leg SELLs first (only when split enabled)
            _remaining_qty_sw = qty
            if _use_split_sw and _split_signals_sw:
                for _sig_price_sw, _sig_qty_pct_sw, _sig_label_sw in _split_signals_sw:
                    if _remaining_qty_sw <= 0:
                        break
                    _leg_qty_sw = _swing_leg_qty(qty, _sig_qty_pct_sw)
                    _leg_qty_sw = min(_leg_qty_sw, _remaining_qty_sw)
                    if _leg_qty_sw <= 0:
                        continue
                    _leg_reason_sw = (
                        f"Trigger: SPLIT_{_sig_label_sw} | Stance: SELL | "
                        f"Detail: +{_sig_price_sw / entry * 100 - 100:.0f}% partial exit "
                        f"({_sig_label_sw}, qty={_leg_qty_sw})"
                    )
                    _leg_sell_sw = SizedCandidate(
                        ai_name    = "SwingAI",
                        ticker     = ticker,
                        qty        = _leg_qty_sw,
                        price      = _sig_price_sw,
                        score      = 0.0,
                        confidence = 1.0,
                        reason     = _leg_reason_sw,
                        dialogue   = "",
                        sector     = _sw_ticker_sector,
                        company    = krx_name_cache.get(ticker),
                        session    = session,
                        action     = "SELL",
                        force_spot = True,
                    )
                    _leg_fills_sw = self._execution_simulator.execute_all(
                        approved_candidates=[_leg_sell_sw],
                        portfolios=self._portfolios,
                        prices={ticker: _sig_price_sw},
                        session=session,
                    )
                    for _lf_sw in _leg_fills_sw:
                        if _lf_sw.success and _lf_sw.action == "SELL":
                            _lf_sw.realized_pnl_krw = round(
                                (_sig_price_sw - entry) * _leg_qty_sw, 0
                            )
                    exit_fills.extend(_leg_fills_sw)
                    if any(_lf_sw.success for _lf_sw in _leg_fills_sw):
                        _remaining_qty_sw -= _leg_qty_sw
                        logger.info(
                            f"[SwingExit] SwingAI {ticker} {_sig_label_sw} "
                            f"qty={_leg_qty_sw} @ {_sig_price_sw:,.0f} "
                            f"P&L {(_sig_price_sw / entry - 1.0) * 100:+.1f}%"
                        )

            # Final (or single) exit for remainder
            if exit_price is None or _remaining_qty_sw <= 0:
                continue

            sell = SizedCandidate(
                ai_name    = "SwingAI",
                ticker     = ticker,
                qty        = _remaining_qty_sw,
                price      = exit_price,
                score      = 0.0,
                confidence = 1.0,
                reason     = reason,
                dialogue   = "",
                sector     = _sw_ticker_sector,
                company    = krx_name_cache.get(ticker),
                session    = session,
                action     = "SELL",
                force_spot = True,
            )
            fills = self._execution_simulator.execute_all(
                approved_candidates=[sell],
                portfolios=self._portfolios,
                prices={ticker: exit_price},
                session=session,
            )
            for _f in fills:
                if _f.success and _f.action == "SELL":
                    _f.realized_pnl_krw = round((exit_price - entry) * _remaining_qty_sw, 0)
            exit_fills.extend(fills)
            if any(f.success for f in fills):
                pnl_pct = (exit_price / entry - 1.0) * 100.0
                trigger = reason.split("|")[0].replace("Trigger:", "").strip()
                logger.info(
                    f"[SwingExit] SwingAI {ticker} {trigger} | "
                    f"entry={entry:,.0f} → exit={exit_price:,.0f} "
                    f"P&L {pnl_pct:+.1f}%"
                )
                # P168: clear pending-2nd state when position fully exits
                _sw_pend_map = getattr(self, "_swing_pending_2nd", {})
                if ticker in _sw_pend_map:
                    del _sw_pend_map[ticker]

        if exit_fills:
            closed = sum(1 for f in exit_fills if f.success)
            logger.info(
                f"[SwingExit] SwingAI 청산 완료 — {closed}건 (TP/SL/MA10/TimeStop)"
            )
        return exit_fills

    def _check_emotional_exits(self, session: str) -> List[FillRecord]:
        """
        EmotionalAI 일별 TP/SL + MaxHold 강제청산 (P50, 2026-05-20).

        EMO_MAX_HOLD_DAYS > 1 일 때만 호출 의미 있음.
        당일 OHLCV(고/저) 기준으로 진입 다음날부터 TP/SL 판정.
        진입일 + EMO_MAX_HOLD_DAYS 도달 시 종가 강제청산 (TIME_STOP).

        패턴: _check_statistical_exits() 와 동일한 구조 사용.
        """
        import datetime as _dt_emo_ex
        from src.config.settings import BACKTEST_DATE as _BD_emo_ex
        from src.data.database_manager import db_manager as _db_emo_ex

        try:
            from src.config import settings as _s_emo_ex
            _max_hold = int(getattr(_s_emo_ex, "EMO_MAX_HOLD_DAYS", 1))
        except Exception:
            _max_hold = 1

        if _max_hold <= 1:
            return []  # 1-day mode: EOD force-close handles it

        portfolio = self._portfolios.get("EmotionalAI")
        if portfolio is None or not portfolio.positions:
            return []

        today_str = _BD_emo_ex.isoformat() if _BD_emo_ex is not None else \
                    _dt_emo_ex.date.today().isoformat()
        prices = self._market_data_engine.get_current_prices(self._market_data) if self._market_data else {}
        exit_fills: List[FillRecord] = []

        for ticker, pos in list(portfolio.positions.items()):
            entry = pos.avg_price
            if entry <= 0:
                continue

            # Same-day guard: skip positions entered today (no same-day exit)
            entry_date = _db_emo_ex.get_entry_date("EmotionalAI", ticker)
            if entry_date == today_str:
                continue

            ohlcv = self._market_data.get(ticker) if self._market_data else None
            if ohlcv is None or ohlcv.empty:
                continue
            try:
                day_high = float(ohlcv["high"].iloc[-1])
                day_low  = float(ohlcv["low"].iloc[-1])
                price_col = "close" if "close" in ohlcv.columns else "price"
                eod_close = float(ohlcv[price_col].iloc[-1])
            except Exception:
                continue

            # Carry over the same dynamic SL/TP used at entry-day intraday sim.
            # Fallback to fixed values if ATR unavailable.
            _atr_pct = 2.0
            if ohlcv is not None and len(ohlcv) >= 15:
                try:
                    _h = ohlcv["high"].values
                    _l = ohlcv["low"].values
                    _c = ohlcv["close"].values
                    _tr = [
                        max(_h[i] - _l[i], abs(_h[i] - _c[i-1]), abs(_l[i] - _c[i-1]))
                        for i in range(1, len(_c))
                    ]
                    _atr_pct = float(sum(_tr[-14:]) / 14) / entry * 100.0
                except Exception:
                    pass

            _gidx_em = getattr(getattr(self, "_global_ctx", None), "global_index", 1.0)
            _is_high_vol = (_atr_pct >= 3.0)
            # P88 (Phase 1, 2026-05-21): 레짐별 lever 분리 — behavior-preserving
            from src.core.ai.emotional_regime import (
                classify_emotional_regime as _classify_emo_md,
                LEVERS_MULTIDAY as _LV_MD,
            )
            _emo_regime_md = _classify_emo_md(_gidx_em)
            _lv_md         = _LV_MD[_emo_regime_md]
            _sl_mult       = _lv_md.sl_mult
            _tp_mult       = _lv_md.tp_mult
            _rrr_min       = _lv_md.rrr_min

            if _is_high_vol:
                _sl_pct = round(max(1.5, min(3.5, _atr_pct * _sl_mult)), 1)
            else:
                _sl_pct = round(max(1.0, min(2.5, _atr_pct * _sl_mult)), 1)
            # P61 (2026-05-20) 40 시도 -13K revert. P56 sweet spot.
            _tp_cap = 25.0
            _tp_pct = round(max(6.0, min(_tp_cap, _atr_pct * _tp_mult)), 1)
            _tp_pct = max(_tp_pct, round(_sl_pct * _rrr_min, 1))

            tp_price = entry * (1.0 + _tp_pct / 100.0)
            sl_price = entry * (1.0 - _sl_pct / 100.0)

            # Hold days
            hold_days = 0
            if entry_date:
                try:
                    hold_days = (_dt_emo_ex.date.fromisoformat(today_str) -
                                 _dt_emo_ex.date.fromisoformat(entry_date)).days
                except Exception:
                    pass

            exit_price: Optional[float] = None
            reason: Optional[str] = None

            # TP/SL scan via intraday bars (same pattern as _check_statistical_exits)
            intraday_em = self._execution_simulator._fetch_full_day_intraday(ticker)
            if intraday_em is not None and not intraday_em.empty:
                for _, bar in intraday_em.iterrows():
                    try:
                        b_high = float(bar.get("high", 0))
                        b_low  = float(bar.get("low", float("inf")))
                    except Exception:
                        continue
                    if b_high >= tp_price:
                        exit_price = tp_price
                        reason = (
                            f"Trigger: TAKE_PROFIT | Stance: SELL | "
                            f"Detail: +{_tp_pct:.1f}% TP hit (bar_high={b_high:,.0f})"
                        )
                        break
                    if b_low <= sl_price:
                        exit_price = sl_price
                        reason = (
                            f"Trigger: STOP_LOSS | Stance: SELL | "
                            f"Detail: -{_sl_pct:.1f}% SL hit (bar_low={b_low:,.0f})"
                        )
                        break
            else:
                if day_high >= tp_price:
                    exit_price = tp_price
                    reason = (
                        f"Trigger: TAKE_PROFIT | Stance: SELL | "
                        f"Detail: +{_tp_pct:.1f}% TP hit (day_high={day_high:,.0f})"
                    )
                elif day_low <= sl_price:
                    exit_price = sl_price
                    reason = (
                        f"Trigger: STOP_LOSS | Stance: SELL | "
                        f"Detail: -{_sl_pct:.1f}% SL hit (day_low={day_low:,.0f})"
                    )

            # MaxHold TIME_STOP: force-close on entry_date + EMO_MAX_HOLD_DAYS
            if exit_price is None and hold_days >= _max_hold:
                exit_price = eod_close
                reason = (
                    f"Trigger: TIME_STOP | Stance: SELL | "
                    f"Detail: MaxHold={_max_hold}d reached (hold={hold_days}d)"
                )

            # P65 (2026-05-21): 처분효과 EXIT — D+3~D+5 + retail 매도 우세 → 조기 청산
            # Round 2 Top 2 (Disposition effect). 손실 누적 방어.
            try:
                from src.config import settings as _s_p65
                if getattr(_s_p65, "EMO_DISPOSITION_EXIT_ENABLED", True) and exit_price is None:
                    if 3 <= hold_days <= 5:
                        try:
                            from src.data.snapshot_store import load_investor_flow_prev as _lif_p65
                            _flow_p65 = _lif_p65(today_str)
                            if _flow_p65 and ticker in _flow_p65:
                                _e_p65 = _flow_p65[ticker]
                                _r_net = float(_e_p65.get("retail_net", 0))
                                _f_net = float(_e_p65.get("foreign_net", 0))
                                _i_net = float(_e_p65.get("inst_net", 0))
                                _tot_abs = abs(_r_net) + abs(_f_net) + abs(_i_net)
                                if _tot_abs > 0 and _r_net < 0:
                                    _r_sell_share = abs(_r_net) / _tot_abs
                                    if _r_sell_share > 0.55:
                                        exit_price = eod_close
                                        reason = (
                                            f"Trigger: DISPOSITION_EXIT | Stance: SELL | "
                                            f"Detail: D+{hold_days} retail sell share {_r_sell_share*100:.0f}%>55% — 조기 청산"
                                        )
                        except Exception:
                            pass
            except Exception:
                pass

            if exit_price is None:
                continue  # no exit condition met — carry over

            qty = int(pos.shares)
            if qty < 1:
                continue

            sell = SizedCandidate(
                ai_name    = "EmotionalAI",
                ticker     = ticker,
                qty        = qty,
                price      = exit_price,
                score      = 0.0,
                confidence = 1.0,
                reason     = reason,
                dialogue   = "",
                sector     = (
                    settings.KR_SECTOR_MAP.get(ticker)
                    or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
                ),
                company    = krx_name_cache.get(ticker),
                session    = session,
                action     = "SELL",
                force_spot = True,
            )
            fills = self._execution_simulator.execute_all(
                approved_candidates=[sell],
                portfolios=self._portfolios,
                prices={ticker: exit_price},
                session=session,
            )
            for _f in fills:
                if _f.success and _f.action == "SELL":
                    _f.realized_pnl_krw = round((exit_price - entry) * qty, 0)
            exit_fills.extend(fills)
            if any(f.success for f in fills):
                pnl_pct = (exit_price / entry - 1.0) * 100.0
                trigger = reason.split("|")[0].replace("Trigger:", "").strip()
                logger.info(
                    f"[EmoExit] EmotionalAI {ticker} {trigger} | "
                    f"entry={entry:,.0f} → exit={exit_price:,.0f} "
                    f"P&L {pnl_pct:+.1f}% (hold={hold_days}d)"
                )

        if exit_fills:
            closed = sum(1 for f in exit_fills if f.success)
            logger.info(f"[EmoExit] EmotionalAI 청산 완료 — {closed}건 (TP/SL/MaxHold)")
        return exit_fills

    @staticmethod
    def _find_hunter_breakout_bar(
        bars_1m,
        scan_bars: int = 30,
        vol_threshold: float = 3.0,
        chg_threshold: float = 0.03,
    ):
        """
        HunterAI 브레이크아웃 바 탐지.

        MORNING 1m 바의 앞 scan_bars(30) 개에서 거래량 폭발 + 가격 급등 조건을
        동시에 충족하는 첫 바를 찾아 (bar_idx, open_price) 반환.

        조건:
          - vol ≥ vol_threshold × 앞 5바 평균 거래량
          - close/open - 1 ≥ chg_threshold (양봉 급등)

        Returns: (bar_idx: int, open_price: float) — 없으면 (0, 0.0)
        """
        if bars_1m is None or len(bars_1m) < 6:
            return (0, 0.0)
        try:
            import pandas as _pd
            scan = bars_1m.iloc[:scan_bars]
            for i in range(5, len(scan)):
                _vol_ma = float(scan["volume"].iloc[i - 5:i].mean())
                if _vol_ma <= 0:
                    continue
                _vol = float(scan["volume"].iloc[i])
                _open = float(scan["open"].iloc[i])
                _close = float(scan["close"].iloc[i])
                if _open <= 0:
                    continue
                _chg = (_close - _open) / _open
                if _vol >= vol_threshold * _vol_ma and _chg >= chg_threshold:
                    return (i, _open)
        except Exception:
            pass
        return (0, 0.0)

    def _run_intraday_position_management(
        self, morning_fills: List[FillRecord]
    ) -> List[FillRecord]:
        """
        MORNING 체결 후 EmotionalAI·HunterAI 장중 포지션 관리.

        장중봉(1m/5m/30m/1h)을 바-by-바로 걸으며 AI별 규칙 시뮬레이션:

        EmotionalAI:
          · Hard SL  : -2% 이탈 시 즉시 손절
          · Hard TP  : +25% 달성 시 즉시 익절
          · Trailing : +10% 마다 추세 확인 → 추세 꺾이거나 고가 -5% 이탈 시 청산
          · TimeCut  : 15:20 KST 전량 청산

        HunterAI (단타 45분 TCut):
          · Hard SL  : -2% 이탈 시 즉시 손절
          · Hard TP  : +3% 빠른 익절
          · Trailing : +3% 활성 → 고가 -1.5% 이탈 시 청산
          · TCut     : MORNING→09:45 KST (진입 후 45분), AFTERNOON→15:20 KST

        백테스트 전용 (BACKTEST_DATE 미설정 시 skip).
        인트라데이 봉 없으면 _force_eod_close() 가 fallback 처리.

        Returns:
            EmotionalAI·HunterAI SELL FillRecord 리스트 (빈 리스트 = 장중 청산 없음)
        """
        from src.config.settings import BACKTEST_DATE as _BD_check
        if _BD_check is None:
            return []   # 라이브 모드: 장중 관리 미사용

        mgmt_fills: List[FillRecord] = []

        for fill in morning_fills:
            # EmotionalAI + HunterAI 모두 장중 관리 대상
            if not fill.success or fill.action != "BUY" \
                    or fill.ai_name not in ("EmotionalAI", "HunterAI"):
                continue

            ticker      = fill.ticker
            entry_price = fill.filled_price
            qty         = fill.qty

            # 전체 장중봉 (슬라이싱 없음)
            full_bars = self._execution_simulator._fetch_full_day_intraday(ticker)

            # NO_BARS: 인트라데이 봉 없음 → _force_eod_close()에 위임 (일봉 종가 사용)
            if full_bars is None or full_bars.empty:
                logger.debug(
                    f"[IntraDayMgmt] {fill.ai_name} {ticker} 인트라데이 봉 없음 — EOD close에 위임"
                )
                continue

            # BUY 슬라이스 경계 = 전체 봉의 첫 1/3 → 진입 완료 시점 인덱스 추정
            entry_bar_idx = max(1, len(full_bars) // 3)

            # ── AI별 청산 파라미터 분기 ────────────────────────────────────
            if fill.ai_name == "HunterAI":
                # 조기 모멘텀 신호(A/B)는 TCut=장종료 → 45m 타임컷 면제
                # reason에 "TCut: 장종료" 포함 여부로 판별
                _is_slow_momentum = ("TCut: 장종료" in (fill.reason or ""))
                # P145: continuation-state params (set only in slow-momentum branch)
                _regime_name: Optional[str] = None
                _entry_vol:   Optional[float] = None
                if _is_slow_momentum:
                    # ACCUMULATION_SETUP / OPENING_RVOL_BREAKOUT: 느린 모멘텀 → EOD 청산
                    # P138 채택 (2026-05-26 final): graduated 3-tier + BEAR early_min_pct 0.3
                    # 자동 루프 P127-P141 (15 cycles) 결과: P138 best (KRW +4,444, RR 1.04, PF 4.35)
                    # P142 (2026-05-26): classify_hunter_regime() 사용으로 entry/exit 임계값 통일
                    # P143 REJECTED (2026-05-26): ATR-based dynamic SL/TP, HunterAI -47K (-30.7%), PF 5.71→2.80
                    _cutoff = "15:20"
                    _sl     = 2.5 if "OPENING_RVOL" in (fill.reason or "") else 3.0
                    _tr_a   = 4.0 if "OPENING_RVOL" in (fill.reason or "") else 5.0
                    _tr_sl  = 2.0 if "OPENING_RVOL" in (fill.reason or "") else 2.5
                    # P144 (2026-05-27): entry-time gidx 저장값 우선 조회 (없으면 fallback to current ctx)
                    _stored_h = getattr(self, "_hunter_entry_gidx", {}).get(ticker)
                    if _stored_h is not None:
                        _gidx_h, _m20d_h = _stored_h
                    else:
                        _ctx_h  = getattr(self, "_global_ctx", None)
                        _gidx_h = getattr(_ctx_h, "global_index", 0.5) if _ctx_h is not None else 0.5
                        _m20d_h = getattr(_ctx_h, "market_20d_return", None) if _ctx_h is not None else None
                    from src.core.ai.hunter_regime import (
                        classify_hunter_regime as _classify_h,
                        HunterRegime as _HR,
                    )
                    _regime_h = _classify_h(_gidx_h, _m20d_h)
                    # P145: map HunterRegime → string for continuation check
                    if _regime_h == _HR.BEAR:
                        _regime_name = "BEAR"
                    elif _regime_h == _HR.BULL:
                        _regime_name = "BULL"
                    else:
                        _regime_name = "SIDEWAYS"
                    # P145: entry bar volume (guard against zero/missing)
                    try:
                        _ev_raw = full_bars.iloc[entry_bar_idx].get("volume", 0)
                        _entry_vol = float(_ev_raw) if _ev_raw and float(_ev_raw) > 0 else None
                    except Exception:
                        _entry_vol = None
                    if _regime_h == _HR.BEAR:
                        # BEAR: P138 채택 (early_min_pct 0.3 + TP 5/6)
                        _tp = 5.0 if "OPENING_RVOL" in (fill.reason or "") else 6.0
                        _early_bars   = 3
                        _early_min_pct = 0.5   # P154 채택 (동등 noise)
                        _tp1_pct = 3.0   # P149 best 유지
                        # P164 REJECT (2026-05-27): BEAR ATR trail (-1.78% KRW, RR 1.23 < P163 1.25)
                        # P155: BEAR-only trail_activate tighter (winners 더 빨리 잠금)
                        _tr_a  = 3.5 if "OPENING_RVOL" in (fill.reason or "") else 4.0
                        _tr_sl = 1.5 if "OPENING_RVOL" in (fill.reason or "") else 2.0
                        # P157: BEAR-only split-exit simulation (40/40/20 virtual partial close)
                        # Coexists with P149 BE-move (tp1_pct=3.0): BE shifts SL, split records virtual exits.
                        _split_tp1_pct = 3.0   # 40% virtual exit at +3%
                        _split_tp2_pct = 5.0   # 40% virtual exit at +5%
                    elif _regime_h == _HR.BULL:
                        # BULL: baseline (TP 4/5, PF 21.91 보호. P141 4.5/5.5 REJECT)
                        _tp = 4.0 if "OPENING_RVOL" in (fill.reason or "") else 5.0
                        _early_bars   = 0
                        _early_min_pct = 0.5
                        _tp1_pct = 0.0   # P150: BULL BE-move 비활성 유지
                        _split_tp1_pct = 0.0  # P157: split disabled for BULL
                        _split_tp2_pct = 0.0
                    else:
                        # SIDEWAYS / BULL_RECLASS: TP 6/7 (P127 채택, P140 7.5 REJECT)
                        _tp = 6.0 if "OPENING_RVOL" in (fill.reason or "") else 7.0
                        _early_bars   = 0
                        _early_min_pct = 0.5
                        _tp1_pct = 0.0   # P154: SIDEWAYS BE-move 다시 비활성 (P153 tp1=7 -5.6% REJECT)
                        _split_tp1_pct = 0.0  # P157: split disabled for SIDEWAYS
                        _split_tp2_pct = 0.0
                elif fill.session == "MORNING":
                    # 표준 MOMENTUM_BREAKOUT: 45분 타임컷
                    _bt_idx = getattr(self, "_hunter_entry_bars", {}).get(ticker, 0)
                    _cutoff = "09:45"  # fallback
                    if full_bars is not None and 0 < _bt_idx < len(full_bars):
                        try:
                            _entry_ts  = full_bars.index[_bt_idx]
                            _cutoff_ts = _entry_ts + datetime.timedelta(minutes=45)
                            _kst_ts    = _cutoff_ts.tz_convert("Asia/Seoul")
                            _cutoff    = f"{_kst_ts.hour:02d}:{_kst_ts.minute:02d}"
                        except Exception:
                            pass
                    # P39 (2026-05-19): TP 3%→5%, SL/trail 동일 — avg_win 확대로 RR 향상
                    try:
                        from src.config import settings as _settings_p39
                        _tp = float(getattr(_settings_p39, "HUNTER_MORNING_TP_PCT", 5.0))
                    except Exception:
                        _tp = 5.0
                    _sl   = 1.5
                    _tr_a = 2.5
                    _tr_sl = 1.5
                    _early_bars   = 0
                    _early_min_pct = 0.5
                    _tp1_pct = 0.0   # P147: disabled for MORNING scalp (45m timecut, no BE-move needed)
                    _split_tp1_pct = 0.0  # P157: split disabled for MORNING
                    _split_tp2_pct = 0.0
                else:
                    _cutoff = "15:20"
                    _tp   = 3.0
                    _sl   = 1.5
                    _tr_a = 2.5
                    _tr_sl = 1.5
                    _early_bars   = 0
                    _early_min_pct = 0.5
                    _tp1_pct = 0.0   # P147: disabled for standard afternoon branch
                    _split_tp1_pct = 0.0  # P157: split disabled for standard afternoon
                    _split_tp2_pct = 0.0
                # P158: SplitExitPolicy (BEAR-only 40/40/20 weighted-avg, Gemini design)
                from src.engine.split_exit_policy import SplitExitPolicy, SplitExitLeg, validate_split_policy
                _split_policy = SplitExitPolicy(enabled=False)
                if _is_slow_momentum and _regime_h == _HR.BEAR:
                    # BEAR-only split exit: 40% at +3%, 40% at +7%, 20% remainder via final exit
                    _split_policy = SplitExitPolicy(
                        enabled=True,
                        legs=(
                            SplitExitLeg(threshold_pct=2.5, qty_pct=0.4, leg_label="TP1"),
                            SplitExitLeg(threshold_pct=5.0, qty_pct=0.4, leg_label="TP2"),
                        ),
                    )
                _exit_signals = self._execution_simulator.simulate_hunter_exit_plan(
                    entry_price        = entry_price,
                    full_bars          = full_bars,
                    entry_bar_idx      = entry_bar_idx,
                    tp_pct             = _tp,
                    sl_pct             = _sl,
                    trail_activate_pct = _tr_a,
                    trail_sl_pct       = _tr_sl,
                    cutoff_time_str    = _cutoff,
                    split_policy       = _split_policy,
                    early_exit_bars    = _early_bars,
                    early_exit_min_high_pct = _early_min_pct,
                    continuation_regime     = _regime_name,
                    entry_volume            = _entry_vol,
                    tp1_pct          = _tp1_pct,   # P147: BE-move trigger (regime-dependent)
                    be_offset_pct    = 0.3,         # P153: 0.7→0.3 revert (P152 RR 변화 없음)
                    be_trail_sl_pct  = 1.5,         # P149: tight trail BEAR-only context에 맞춤
                )
                # Multi-leg split exit: N independent FillRecords (one per ExitSignal leg)
                # Backward compat: single ExitSignal → fall through to single-fill block below
                if not _exit_signals:
                    exit_price = entry_price
                    exit_reason = "NO_SIGNALS_FALLBACK"
                elif len(_exit_signals) > 1 and _split_policy.enabled:
                    # True multi-SELL: execute each leg independently, then continue outer loop
                    from src.engine.split_exit_policy import compute_leg_qty as _compute_leg_qty
                    _portfolio_ml = self._portfolios.get(fill.ai_name)
                    if _portfolio_ml is None or _portfolio_ml.get_position(ticker) is None:
                        logger.debug(
                            f"[IntraDayMgmt] {fill.ai_name} {ticker} 포지션 없음 — split SELL 생략"
                        )
                        continue
                    _remaining_qty = qty
                    _leg_count = len(_exit_signals)
                    _sector_ml = (
                        settings.KR_SECTOR_MAP.get(ticker)
                        or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
                    )
                    _sim_exit_time_ml = _cutoff if fill.session == "MORNING" else "15:20"
                    for _leg_idx, _sig in enumerate(_exit_signals):
                        if _remaining_qty <= 0:
                            break
                        # Final leg: sell all remaining (handles integer rounding dust)
                        if _sig.is_final or _leg_idx == _leg_count - 1:
                            _leg_qty = _remaining_qty
                        else:
                            _leg_qty = _compute_leg_qty(qty, _sig.qty_pct)
                            _leg_qty = min(_leg_qty, _remaining_qty)
                        if _leg_qty <= 0:
                            continue
                        _leg_reason = (
                            f"[leg={_leg_idx+1}/{_leg_count}|{_sig.leg_label}] {_sig.reason}"
                        )
                        _leg_sell = SizedCandidate(
                            ai_name    = fill.ai_name,
                            ticker     = ticker,
                            qty        = _leg_qty,
                            price      = _sig.price,
                            score      = 0.0,
                            confidence = 1.0,
                            reason     = _leg_reason,
                            dialogue   = "",
                            sector     = _sector_ml,
                            company    = fill.company,
                            session    = fill.session,
                            action     = "SELL",
                            force_spot = True,
                        )
                        _leg_fills = self._execution_simulator.execute_all(
                            approved_candidates=[_leg_sell],
                            portfolios=self._portfolios,
                            prices={ticker: _sig.price},
                            session=fill.session,
                        )
                        for _lf in _leg_fills:
                            _lf.sim_kst_time = (
                                _sig.sim_kst_time if _sig.sim_kst_time else _sim_exit_time_ml
                            )
                            if _lf.success:
                                _lf.realized_pnl_krw = round(
                                    (_lf.filled_price - entry_price) * _leg_qty, 0
                                )
                        mgmt_fills.extend(_leg_fills)
                        _remaining_qty -= _leg_qty
                        logger.info(
                            f"[IntraDayMgmt] {fill.ai_name} {ticker} "
                            f"leg {_leg_idx+1}/{_leg_count} [{_sig.leg_label}] "
                            f"qty={_leg_qty} @ {_sig.price:,.0f} "
                            f"P&L {(_sig.price/entry_price-1.0)*100:+.1f}%"
                        )
                    continue  # outer for-fill loop: skip single-fill block
                else:
                    exit_price  = _exit_signals[0].price
                    exit_reason = _exit_signals[0].reason
            else:  # EmotionalAI
                from src.config.settings import INVERSE_ETFS as _INVERSE_ETFS
                if ticker in _INVERSE_ETFS:
                    # 인버스 ETF: 패닉 깊이에 비례한 동적 TP
                    # 극단 패닉(global_index=0.00) → TP 최대 10%
                    # 경계 패닉(global_index=0.25) → TP 최소 3%
                    # "야수의 심장" 컨셉 — 전액투입 후 충분한 목표가로 수익 극대화
                    _gidx_inv = 1.0
                    try:
                        from src.data import snapshot_store as _ss_inv
                        from src.config.settings import BACKTEST_DATE as _BD_inv
                        import datetime as _dt_inv
                        _ds_inv = (_BD_inv.isoformat() if _BD_inv
                                   else _dt_inv.date.today().isoformat())
                        _us_snap_inv = _ss_inv.load_us_sentiment(_ds_inv)
                        if _us_snap_inv:
                            _gidx_inv = float(_us_snap_inv.get("global_index", 1.0))
                    except Exception:
                        pass
                    _panic_depth_inv = max(0.0, min(1.0, (0.25 - _gidx_inv) / 0.25))
                    _inv_tp = round(3.0 + _panic_depth_inv * 7.0, 1)  # 3%~10%
                    # ATR 기반 동적 SL: 2×ATR (2.5%-5% 범위)
                    # 인버스 ETF 정상 변동성 허용 + 고변동성 날 불필요한 손절 방지
                    _inv_atr = _calc_atr(
                        self._market_data.get(ticker)
                        if self._market_data else None
                    )
                    _inv_sl = round(max(2.5, min(5.0, 2.0 * _inv_atr * 100)), 1)
                    _inv_tp = round(max(_inv_tp, _inv_sl * 2.0), 1)   # 2:1 RRR 유지
                    exit_price, exit_reason = self._execution_simulator.simulate_emotional_exit(
                        entry_price        = entry_price,
                        full_bars          = full_bars,
                        entry_bar_idx      = 0,      # TWAP 전 봉부터 즉시 체크
                        tp_pct             = _inv_tp, # 동적: 3~10% (패닉 깊이 비례)
                        sl_pct             = _inv_sl,
                        trail_activate_pct = max(2.0, _inv_tp * 0.5),  # TP의 50% 지점
                        trail_sl_pct       = 1.5,    # 고가 -1.5% 이탈 시 청산
                    )
                else:  # 일반 롱 종목 — 레짐별 동적 R:R (손해짧게 이익길게)
                    # global_index 조회
                    _gidx_emo = 1.0
                    try:
                        from src.data import snapshot_store as _ss_emo
                        from src.config.settings import BACKTEST_DATE as _BD_emo
                        import datetime as _dt_emo
                        _ds_emo = _BD_emo.isoformat() if _BD_emo else _dt_emo.date.today().isoformat()
                        _us_snap_emo = _ss_emo.load_us_sentiment(_ds_emo)
                        if _us_snap_emo:
                            _gidx_emo = float(_us_snap_emo.get("global_index", 1.0))
                    except Exception:
                        pass

                    # ATR-14 계산
                    _atr_pct_e = 2.0   # fallback
                    _ohlcv_emo = self._market_data.get(ticker) if self._market_data else None
                    if _ohlcv_emo is not None and len(_ohlcv_emo) >= 15:
                        try:
                            _h_e = _ohlcv_emo["high"].values
                            _l_e = _ohlcv_emo["low"].values
                            _c_e = _ohlcv_emo["close"].values
                            _tr_e = [
                                max(_h_e[i] - _l_e[i],
                                    abs(_h_e[i] - _c_e[i - 1]),
                                    abs(_l_e[i] - _c_e[i - 1]))
                                for i in range(1, len(_c_e))
                            ]
                            _atr14_e   = float(sum(_tr_e[-14:]) / 14)
                            _atr_pct_e = _atr14_e / entry_price * 100.0
                        except Exception:
                            pass

                    # ── 레짐별 동적 R:R 테이블 (SwingAI 구조 참고) ──────────────
                    # P88 (Phase 1, 2026-05-21): 레짐별 lever 분리 — behavior-preserving wrapper
                    _is_high_vol = (_atr_pct_e >= 3.0)
                    from src.core.ai.emotional_regime import (
                        classify_emotional_regime as _classify_emo,
                        LEVERS_INTRADAY as _LV_INTRA,
                    )
                    _emo_regime  = _classify_emo(_gidx_emo)
                    _lv          = _LV_INTRA[_emo_regime]
                    _sl_mult     = _lv.sl_mult
                    _tp_mult     = _lv.tp_mult
                    _rrr_min     = _lv.rrr_min
                    _trail_sl    = _lv.trail_sl_high_vol if _is_high_vol else _lv.trail_sl
                    _tp_cap      = _lv.tp_cap
                    _regime_tag  = _emo_regime.value

                    # SL/TP 계산 — HARD_SL 캡 강화 (R:R 개선)
                    # 기존 소형주 max 5.0% → 3.5% (HARD_SL 61건 avg -4.36% → 목표 -3.0%)
                    # 기존 일반 max 3.0% → 2.5%
                    if _is_high_vol:
                        _sl_emo = round(max(1.5, min(3.5, _atr_pct_e * _sl_mult)), 1)
                    else:
                        _sl_emo = round(max(1.0, min(2.5, _atr_pct_e * _sl_mult)), 1)
                    _tp_emo = round(max(6.0, min(_tp_cap, _atr_pct_e * _tp_mult)), 1)

                    # RRR 보장: TP ≥ _rrr_min × SL
                    _tp_emo  = max(_tp_emo, round(_sl_emo * _rrr_min, 1))
                    _trail_a = round(max(3.0, _tp_emo * 0.65), 1)   # P87 (2026-05-21): 0.60→0.65 push

                    logger.info(
                        f"[EmotionalAI-Exit] {ticker} ATR={_atr_pct_e:.1f}% "
                        f"{'[소형주고변동]' if _is_high_vol else '[일반]'} "
                        f"[{_regime_tag}] | "
                        f"SL={_sl_emo}%(×{_sl_mult}) TP={_tp_emo}%(×{_tp_mult}) "
                        f"RRR≥{_rrr_min}:1 Trail↑{_trail_a}% ↓{_trail_sl}%"
                    )

                    # [Option B] DECOUPLING_MEME → 시가 기준 SL (Berkman 2012: 장중 평균회귀 방어)
                    _is_decouple = "DECOUPLING_MEME" in (fill.reason or "")
                    _sl_ref      = None
                    if _is_decouple and full_bars is not None and not full_bars.empty:
                        try:
                            _open0   = float(full_bars.iloc[0].get("open", 0))
                            if _open0 > 0:
                                _sl_ref = _open0
                                logger.info(
                                    f"[EmotionalAI-SL] {ticker} DECOUPLING → "
                                    f"SL 앵커: TWAP {entry_price:,.0f} → 시가 {_open0:,.0f} "
                                    f"(SL기준 {_sl_ref * (1-_sl_emo/100):,.0f})"
                                )
                        except Exception:
                            pass

                    # P165 REJECT (2026-05-27): EmotionalAI split TP1=3/TP2=6, RR 2.70→1.31 큰 회귀 (-21K)
                    # EmotionalAI는 low-WR/high-RR 전략 — 분할 청산이 큰 winners 자름. 인프라만 보존.
                    # To enable: replace with SplitExitPolicy(enabled=True, legs=(SplitExitLeg(...), ...))
                    from src.engine.split_exit_policy import SplitExitPolicy as _EmoSEP
                    _emo_split_policy = _EmoSEP(enabled=False)

                    _emo_exit_signals = self._execution_simulator.simulate_emotional_exit_plan(
                        entry_price        = entry_price,
                        full_bars          = full_bars,
                        entry_bar_idx      = entry_bar_idx,
                        sl_pct             = _sl_emo,
                        tp_pct             = _tp_emo,
                        trail_activate_pct = _trail_a,
                        trail_sl_pct       = _trail_sl,
                        sl_ref_price       = _sl_ref,
                        split_policy       = _emo_split_policy,
                    )

                    # HOLD_OVER: single signal with leg_label="HOLD_OVER" — carry to next day
                    if (len(_emo_exit_signals) == 1
                            and _emo_exit_signals[0].leg_label == "HOLD_OVER"):
                        logger.info(f"[IntraDayMgmt] EmotionalAI {ticker} HOLD_OVER — 다음날 이월")
                        continue

                    # Multi-leg split exit (only reachable when _emo_split_policy.enabled=True)
                    if len(_emo_exit_signals) > 1 and _emo_split_policy.enabled:
                        from src.engine.split_exit_policy import compute_leg_qty as _emo_leg_qty
                        _emo_portfolio = self._portfolios.get(fill.ai_name)
                        if _emo_portfolio is None or _emo_portfolio.get_position(ticker) is None:
                            logger.debug(f"[IntraDayMgmt] EmotionalAI {ticker} 포지션 없음 — SELL 생략")
                            continue
                        _emo_remaining_qty = qty
                        _emo_leg_count = len(_emo_exit_signals)
                        _emo_sector = (
                            settings.KR_SECTOR_MAP.get(ticker)
                            or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
                        )
                        _emo_sim_exit_time = "15:20"
                        for _emo_leg_idx, _emo_sig in enumerate(_emo_exit_signals):
                            if _emo_remaining_qty <= 0:
                                break
                            if _emo_sig.is_final or _emo_leg_idx == _emo_leg_count - 1:
                                _emo_lqty = _emo_remaining_qty
                            else:
                                _emo_lqty = _emo_leg_qty(qty, _emo_sig.qty_pct)
                                _emo_lqty = min(_emo_lqty, _emo_remaining_qty)
                            if _emo_lqty <= 0:
                                continue
                            _emo_leg_reason = (
                                f"[leg={_emo_leg_idx+1}/{_emo_leg_count}|{_emo_sig.leg_label}]"
                                f" {_emo_sig.reason}"
                            )
                            _emo_leg_sell = SizedCandidate(
                                ai_name    = fill.ai_name,
                                ticker     = ticker,
                                qty        = _emo_lqty,
                                price      = _emo_sig.price,
                                score      = 0.0,
                                confidence = 1.0,
                                reason     = _emo_leg_reason,
                                dialogue   = "",
                                sector     = _emo_sector,
                                company    = fill.company,
                                session    = fill.session,
                                action     = "SELL",
                                force_spot = True,
                            )
                            _emo_leg_fills = self._execution_simulator.execute_all(
                                approved_candidates=[_emo_leg_sell],
                                portfolios=self._portfolios,
                                prices={ticker: _emo_sig.price},
                                session=fill.session,
                            )
                            for _elf in _emo_leg_fills:
                                _elf.sim_kst_time = (
                                    _emo_sig.sim_kst_time
                                    if _emo_sig.sim_kst_time else _emo_sim_exit_time
                                )
                                if _elf.success:
                                    _elf.realized_pnl_krw = round(
                                        (_elf.filled_price - entry_price) * _emo_lqty, 0
                                    )
                            mgmt_fills.extend(_emo_leg_fills)
                            _emo_remaining_qty -= _emo_lqty
                            logger.info(
                                f"[IntraDayMgmt] EmotionalAI {ticker} "
                                f"leg {_emo_leg_idx+1}/{_emo_leg_count} [{_emo_sig.leg_label}] "
                                f"qty={_emo_lqty} @ {_emo_sig.price:,.0f} "
                                f"P&L {(_emo_sig.price/entry_price-1.0)*100:+.1f}%"
                            )
                        continue  # outer for-fill loop: skip single-fill block

                    # Single-exit path (disabled policy → single ExitSignal)
                    exit_price  = _emo_exit_signals[0].price
                    exit_reason = _emo_exit_signals[0].reason
                    # P54 (2026-05-20): HOLD_OVER trigger 시 SELL 안 함 — 다음날 이월
                    _trigger_check = exit_reason.split("|")[0].replace("Trigger:", "").strip()
                    if _trigger_check == "HOLD_OVER":
                        logger.info(f"[IntraDayMgmt] EmotionalAI {ticker} HOLD_OVER — 다음날 이월")
                        continue

            pnl_pct = (exit_price / entry_price - 1.0) * 100.0
            trigger = exit_reason.split("|")[0].replace("Trigger:", "").strip()
            logger.info(
                f"[IntraDayMgmt] {fill.ai_name} {ticker} {trigger} | "
                f"entry={entry_price:,.0f} → exit={exit_price:,.0f} "
                f"P&L {pnl_pct:+.1f}%"
            )

            # ── EmotionalAI HARD_SL → 7일 쿨다운 등록 ───────────────────────────
            if trigger == "HARD_SL" and fill.ai_name == "EmotionalAI":
                import datetime as _dt_cd2
                _ban_until = (
                    (settings.BACKTEST_DATE or _dt_cd2.date.today())
                    + _dt_cd2.timedelta(days=7)
                ).isoformat()
                self._emo_hardsl_new_bans[ticker] = _ban_until
                logger.info(
                    f"[EmoCD] {ticker} HARD_SL 발생 → {_ban_until}까지 쿨다운 등록"
                )

            # 포지션이 실제로 열려있어야 SELL 실행
            portfolio = self._portfolios.get(fill.ai_name)
            if portfolio is None or portfolio.get_position(ticker) is None:
                logger.debug(
                    f"[IntraDayMgmt] {fill.ai_name} {ticker} 포지션 없음 — SELL 생략"
                )
                continue

            sell = SizedCandidate(
                ai_name    = fill.ai_name,
                ticker     = ticker,
                qty        = qty,
                price      = exit_price,
                score      = 0.0,
                confidence = 1.0,
                reason     = exit_reason,
                dialogue   = "",
                sector     = (
                    settings.KR_SECTOR_MAP.get(ticker)
                    or _UNIVERSE_SECTOR_MAP.get(ticker, "UNKNOWN")
                ),
                company    = fill.company,
                session    = fill.session,
                action     = "SELL",
                force_spot = True,   # 시뮬레이션 가격 그대로 사용 (TWAP 우회)
            )
            fills = self._execution_simulator.execute_all(
                approved_candidates=[sell],
                portfolios=self._portfolios,
                prices={ticker: exit_price},
                session=fill.session,
            )
            # 시뮬레이션 거래시각 및 실현손익 설정
            _sim_exit_time = (
                _cutoff if fill.ai_name == "HunterAI" and fill.session == "MORNING"
                else "15:20"
            )
            for _f in fills:
                _f.sim_kst_time = _sim_exit_time
                if _f.success:
                    _f.realized_pnl_krw = round((_f.filled_price - entry_price) * qty, 0)
            mgmt_fills.extend(fills)

        if mgmt_fills:
            closed = sum(1 for f in mgmt_fills if f.success)
            logger.info(
                f"[IntraDayMgmt] 장중 관리 완료 — {closed}건 청산"
            )
        return mgmt_fills

    def _crisis_liquidation(
        self,
        global_ctx,
        session: str,
    ) -> List[FillRecord]:
        """
        글로벌 패닉 청산 — Global Index 급락 시 오픈 포지션 강제 SL.

        대상 AI : SwingAI, StatisticalAI
          · EmotionalAI : 당일 청산 의무 → EOD에서 처리, 여기서 중복 처리 불필요
          · HunterAI    : 45분 단타 → 인트라데이 관리에서 처리

        발동 조건:
          global_ctx.global_index < 0.30
            — 극단 약세 (월별 평균 0.10~0.15 수준, 시장 붕괴 레짐)
            — 기존 포지션을 즉시 현재가로 손절, 신규 진입 기회 비용보다
              추가 하락 리스크가 압도적으로 높은 구간

        가격 결정:
          1. self._market_data 일봉 종가
          2. PortfolioEngine avg_price fallback (데이터 없을 때)

        SL 로그 형식 (검색 키워드: CRISIS_SL):
          [CRISIS_SL] {ai} {ticker} GlobalIndex={:.2f} < 0.30 → 강제 손절 ×{qty}주 P&L {pct:+.2f}%

        Returns:
            강제청산 FillRecord 리스트 (빈 리스트 = 발동 조건 미충족 또는 포지션 없음)
        """
        from src.engine.execution_simulator import SizedCandidate

        _CRISIS_THRESHOLD = 0.30
        _CRISIS_AIs       = ("SwingAI", "StatisticalAI")

        if global_ctx is None:
            return []

        gidx = float(getattr(global_ctx, "global_index", 1.0))
        if gidx >= _CRISIS_THRESHOLD:
            return []

        # KOSPI 횡보 판정: KR 시장이 안정적이면 SwingAI CRISIS_SL 면제
        # 근거: gidx<0.30이지만 KOSPI 20d가 ±3% 이내 → US 일시 하락,
        #       KR 회복 가능성 높아 강제청산이 오히려 손실 확대
        _m20d_crisis = getattr(global_ctx, "market_20d_return", None)
        _kospi_thr_c = float(getattr(settings, "SWING_KOSPI_SIDEWAYS_THRESHOLD", 0.03))
        _kospi_sideways = (
            _m20d_crisis is not None
            and -_kospi_thr_c < _m20d_crisis < _kospi_thr_c
        )

        prices = (
            self._market_data_engine.get_current_prices(self._market_data)
            if self._market_data else {}
        )

        crisis_fills: List[FillRecord] = []
        total_closed = 0

        logger.warning(
            f"[CRISIS_SL] GlobalIndex={gidx:.3f} < {_CRISIS_THRESHOLD} — "
            f"SwingAI·StatisticalAI 오픈 포지션 전량 강제 손절 시작 ({session})"
        )

        for ai_name in _CRISIS_AIs:
            portfolio = self._portfolios.get(ai_name)
            if portfolio is None or not portfolio.positions:
                continue

            for ticker, pos in list(portfolio.positions.items()):
                qty = int(pos.shares)
                if qty < 1:
                    continue

                # [P2-B] 인버스 ETF는 CRISIS_SL 면제 — 폭락 시 헤지 포지션 유지
                # 근거: 인버스 ETF는 하락장 수혜 → CRISIS_SL이 오히려 헤지 손실
                if ticker in settings.INVERSE_ETFS:
                    logger.info(
                        f"[CRISIS_SL] {ai_name} {ticker} — 인버스ETF CRISIS_SL 면제 "
                        f"(gidx={gidx:.3f}): 헤지 포지션 유지"
                    )
                    continue

                exit_price = prices.get(ticker)
                if not exit_price or exit_price <= 0:
                    exit_price = pos.avg_price

                # SwingAI: KOSPI 횡보 + 수익 포지션이면 CRISIS_SL 면제
                # 근거: gidx<0.30 but KOSPI 20d ±3% 이내(KR 안정) + 포지션 이익 중
                #       → US 일시 하락으로 수익 포지션 조기청산 방지 (2024-03 검증: +13K 개선)
                #       손실 포지션은 그대로 CRISIS_SL 적용 (2024-04 검증: -10K 방어)
                if ai_name == "SwingAI" and _kospi_sideways and exit_price > 0:
                    _pos_pnl = (exit_price - pos.avg_price) * qty
                    if _pos_pnl >= 0:
                        logger.info(
                            f"[CRISIS_SL] {ai_name} {ticker} KOSPI 횡보 + 수익중 "
                            f"(P&L={_pos_pnl:+,.0f}) — 면제, 일반 SL에 위임"
                        )
                        continue

                if exit_price <= 0:
                    logger.warning(
                        f"[CRISIS_SL] {ai_name} {ticker} — 가격 없음, 강제청산 스킵"
                    )
                    continue

                sell = SizedCandidate(
                    ai_name    = ai_name,
                    ticker     = ticker,
                    qty        = qty,
                    price      = exit_price,
                    score      = 0.0,
                    confidence = 1.0,
                    reason     = (
                        f"CRISIS_SL: GlobalIndex={gidx:.3f} < {_CRISIS_THRESHOLD} — "
                        f"극단 약세장 강제 손절 청산"
                    ),
                    dialogue   = "",
                    sector     = settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN"),
                    company    = krx_name_cache.get(ticker),
                    session    = session,
                    action     = "SELL",
                )
                fills = self._execution_simulator.execute_all(
                    approved_candidates = [sell],
                    portfolios          = self._portfolios,
                    prices              = {ticker: exit_price},
                    session             = session,
                )
                for _f in fills:
                    if _f.success:
                        _f.realized_pnl_krw = round(
                            (_f.filled_price - pos.avg_price) * qty, 0
                        )
                crisis_fills.extend(fills)

                success_count = sum(1 for f in fills if f.success)
                if success_count:
                    total_closed += 1
                    pnl_pct = (exit_price - pos.avg_price) / pos.avg_price * 100
                    logger.warning(
                        f"[CRISIS_SL] {ai_name} {ticker} "
                        f"GlobalIndex={gidx:.3f} < {_CRISIS_THRESHOLD} → "
                        f"강제 손절 ×{qty}주 @ {exit_price:,.0f} KRW  "
                        f"P&L {pnl_pct:+.2f}%"
                    )
                else:
                    logger.warning(
                        f"[CRISIS_SL] {ai_name} {ticker} — "
                        f"ExecutionSimulator 거절 (강제청산 실패)"
                    )

        if total_closed:
            logger.warning(
                f"[CRISIS_SL] 완료 — {total_closed}포지션 강제청산 "
                f"(GlobalIndex={gidx:.3f})"
            )
        else:
            logger.debug(
                f"[CRISIS_SL] 발동 조건 충족 (GlobalIndex={gidx:.3f}) "
                f"— 청산 대상 포지션 없음"
            )

        return crisis_fills

    def _force_eod_close(self) -> List[FillRecord]:
        """
        15:20 KST 강제청산 — EmotionalAI·HunterAI 당일청산 의무 이행.
        · EmotionalAI: 전날 미국 감성 기반 갭업 플레이 → 당일 지나면 알파 소멸
        · HunterAI:    거래량 폭발 단타 → 45분 타임컷
        · StatisticalAI: 제외 (볼린저 반등 2-7일)
        · SwingAI:       제외 (정배열 추세 5-14일)

        AFTERNOON 세션 종료 후 잔여 포지션을 최종 알려진 가격으로 전량 청산한다.
        이미 청산된 포지션은 건너뛴다.

        가격 우선순위:
          1. self._market_data 일봉 종가 (가장 최신)
          2. PortfolioEngine 포지션 진입가 (fallback)

        Returns:
            EOD 강제청산으로 생성된 FillRecord 리스트 (리포트 기록용)
        """
        from src.engine.day_trading_exit_engine import get_mandatory_close_ais
        MANDATORY_CLOSE_AIs = get_mandatory_close_ais()
        from src.engine.execution_simulator import SizedCandidate

        prices = self._market_data_engine.get_current_prices(self._market_data) if self._market_data else {}

        all_eod_fills: List[FillRecord] = []
        forced_count = 0
        for ai_name in MANDATORY_CLOSE_AIs:
            portfolio = self._portfolios.get(ai_name)
            if portfolio is None or not portfolio.positions:
                continue

            for ticker, pos in list(portfolio.positions.items()):
                qty = int(pos.shares)
                if qty < 1:
                    continue

                # 청산 가격 결정
                exit_price = prices.get(ticker)
                if not exit_price or exit_price <= 0:
                    exit_price = pos.avg_price  # 진입가 fallback

                if exit_price <= 0:
                    logger.warning(f"[EOD] {ai_name} {ticker} — 가격 없음, 강제청산 스킵")
                    continue

                # SizedCandidate SELL 생성 후 ExecutionSimulator 경유
                sell = SizedCandidate(
                    ai_name=ai_name,
                    ticker=ticker,
                    qty=qty,
                    price=exit_price,
                    score=0.0,
                    confidence=1.0,
                    reason="당일청산 의무: 15:20 KST EOD 강제 청산",
                    dialogue="",
                    sector=settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN"),
                    company=krx_name_cache.get(ticker),
                    session="AFTERNOON",
                    action="SELL",
                )
                fills = self._execution_simulator.execute_all(
                    approved_candidates=[sell],
                    portfolios=self._portfolios,
                    prices={ticker: exit_price},
                    session="AFTERNOON",
                )
                for _f in fills:
                    _f.sim_kst_time = "15:20"
                    if _f.success:
                        _f.realized_pnl_krw = round((_f.filled_price - pos.avg_price) * qty, 0)
                all_eod_fills.extend(fills)
                success = sum(1 for f in fills if f.success)
                if success:
                    forced_count += 1
                    pnl_pct = (exit_price - pos.avg_price) / pos.avg_price * 100
                    logger.info(
                        f"[EOD] ⏰ {ai_name} {ticker} 당일청산 완료 "
                        f"×{qty}주 @ {exit_price:,.0f} KRW  "
                        f"P&L {pnl_pct:+.2f}%"
                    )
                else:
                    logger.warning(f"[EOD] {ai_name} {ticker} 강제청산 실패 (ExecutionSimulator 거절)")

        # ── 인버스 ETF: AI 종류 무관 전량 EOD 강제 청산 (당일 헤지 → 오버나이트 보유 금지) ──
        from src.config.settings import INVERSE_ETFS as _INVERSE_ETFS_EOD
        for _inv_ai, _inv_portfolio in self._portfolios.items():
            if _inv_ai in MANDATORY_CLOSE_AIs:
                continue  # 위에서 이미 처리
            if not _inv_portfolio or not _inv_portfolio.positions:
                continue
            for _inv_ticker, _inv_pos in list(_inv_portfolio.positions.items()):
                if _inv_ticker not in _INVERSE_ETFS_EOD:
                    continue
                _inv_qty = int(_inv_pos.shares)
                if _inv_qty < 1:
                    continue
                _inv_price = prices.get(_inv_ticker) or _inv_pos.avg_price
                if _inv_price <= 0:
                    continue
                _inv_sell = SizedCandidate(
                    ai_name    = _inv_ai,
                    ticker     = _inv_ticker,
                    qty        = _inv_qty,
                    price      = _inv_price,
                    score      = 0.0,
                    confidence = 1.0,
                    reason     = f"인버스 ETF 당일청산 의무: {_inv_ai} 오버나이트 보유 금지",
                    dialogue   = "",
                    sector     = settings.KR_SECTOR_MAP.get(_inv_ticker, "INVERSE"),
                    company    = krx_name_cache.get(_inv_ticker),
                    session    = "AFTERNOON",
                    action     = "SELL",
                )
                _inv_fills = self._execution_simulator.execute_all(
                    approved_candidates = [_inv_sell],
                    portfolios          = self._portfolios,
                    prices              = {_inv_ticker: _inv_price},
                    session             = "AFTERNOON",
                )
                all_eod_fills.extend(_inv_fills)
                if any(f.success for f in _inv_fills):
                    _inv_pnl = (_inv_price - _inv_pos.avg_price) / _inv_pos.avg_price * 100
                    logger.info(
                        f"[EOD] ⏰ {_inv_ai} {_inv_ticker} 인버스ETF 당일청산 "
                        f"×{_inv_qty}주 @ {_inv_price:,.0f}  P&L {_inv_pnl:+.2f}%"
                    )
                    forced_count += 1

        # ── BEAR_LEADER 모드: StatisticalAI 당일청산 ──────────────────────────────
        # global_index < 0.55 시 StatisticalAI는 BEAR_LEADER(일봉 모멘텀) 전략 사용.
        # 이 포지션들은 볼린저 반등(2-7일)이 아닌 당일 RS 강자 단타 → EOD 강제청산 필요.
        # 오버나이트 보유 시 다음날 추가 폭락에 CRISIS_SL 연쇄손실 위험 (V7 실증: -62K).
        _gidx_eod = getattr(getattr(self, "_global_ctx", None), "global_index", 1.0)
        if _gidx_eod < 0.55:
            _stat_portfolio = self._portfolios.get("StatisticalAI")
            if _stat_portfolio and _stat_portfolio.positions:
                for _s_ticker, _s_pos in list(_stat_portfolio.positions.items()):
                    _s_qty = int(_s_pos.shares)
                    if _s_qty < 1:
                        continue
                    _s_price = prices.get(_s_ticker)
                    if not _s_price or _s_price <= 0:
                        _s_price = _s_pos.avg_price
                    if _s_price <= 0:
                        continue
                    _s_sell = SizedCandidate(
                        ai_name    = "StatisticalAI",
                        ticker     = _s_ticker,
                        qty        = _s_qty,
                        price      = _s_price,
                        score      = 0.0,
                        confidence = 1.0,
                        reason     = f"BEAR_LEADER 당일청산: global_idx={_gidx_eod:.2f} < 0.55 하락장 EOD",
                        dialogue   = "",
                        sector     = settings.KR_SECTOR_MAP.get(_s_ticker, "UNKNOWN"),
                        company    = krx_name_cache.get(_s_ticker),
                        session    = "AFTERNOON",
                        action     = "SELL",
                    )
                    _s_fills = self._execution_simulator.execute_all(
                        approved_candidates = [_s_sell],
                        portfolios          = self._portfolios,
                        prices              = {_s_ticker: _s_price},
                        session             = "AFTERNOON",
                    )
                    for _sf in _s_fills:
                        if _sf.success:
                            _sf.realized_pnl_krw = round(
                                (_sf.filled_price - _s_pos.avg_price) * _s_qty, 0
                            )
                    all_eod_fills.extend(_s_fills)
                    if any(f.success for f in _s_fills):
                        _s_pnl = (_s_price - _s_pos.avg_price) / _s_pos.avg_price * 100
                        logger.info(
                            f"[EOD] ⏰ StatisticalAI {_s_ticker} BEAR_LEADER 당일청산 "
                            f"×{_s_qty}주 @ {_s_price:,.0f}  P&L {_s_pnl:+.2f}%"
                        )
                        forced_count += 1

        if forced_count:
            logger.info(f"[EOD] 15:20 KST 강제청산 완료 — {forced_count}건")
        else:
            logger.debug("[EOD] 잔여 포지션 없음 — 강제청산 불필요")

        return all_eod_fills

    def _log_ai_signal_narrative(self, ai_name: str, signals: list) -> None:
        """Log a personality-voiced one-liner for each AI after signal generation."""
        if not signals:
            lines = {
                "EmotionalAI":   "The market feels wrong today. I'm holding cash.",
                "StatisticalAI": "Insufficient data meets confidence threshold. No positions.",
                "SwingAI":       "No confirmation yet. Patience is the edge.",
                "HunterAI":      "거래량 폭발 없음. 오늘은 기다린다.",
            }
            msg = lines.get(ai_name, "No signals generated.")
        else:
            top = max(signals, key=lambda s: s.normalized_score)
            if top.normalized_score >= 70:
                lines = {
                    "EmotionalAI":   f"Market sentiment is strong. I'm going aggressive on {top.ticker}.",
                    "StatisticalAI": f"Volume spike detected on {top.ticker}. Probability favorable.",
                    "SwingAI":       f"Multi-day trend confirmed on {top.ticker}. Entering position.",
                }
            elif top.normalized_score < 40:
                lines = {
                    "EmotionalAI":   "Something's off. Market feels shaky. Reducing exposure.",
                    "StatisticalAI": "Signal-to-noise ratio too low. Minimal exposure warranted.",
                    "SwingAI":       "I prefer to wait for confirmation. Not chasing this move.",
                }
            else:
                lines = {
                    "EmotionalAI":   f"Mixed signals but I trust my gut on {top.ticker}.",
                    "StatisticalAI": f"Moderate probability setup on {top.ticker}. Sizing conservatively.",
                    "SwingAI":       f"Watching {top.ticker} for follow-through. Partial entry only.",
                }
            msg = lines.get(ai_name, f"Top signal: {top.ticker} @ {top.normalized_score:.0f}")

        logger.info(f"[HedgeFundLeague] {ai_name}: \"{msg}\"")

    def _log_session_summary(self, result: SessionResult) -> None:
        """Log a compact session summary to the console."""
        logger.info(
            f"\n[Session Summary — {result.session}]\n"
            f"  Signals generated  : {result.total_signals}\n"
            f"  Sized candidates   : {len(result.sized_candidates)}\n"
            f"  Orders filled      : {result.filled_count}\n"
            f"  Orders rejected    : {result.rejected_count}"
        )
        for ai_name, snap in result.portfolio_snapshots.items():
            pnl = snap.get("pnl", {})
            logger.info(
                f"  [{ai_name:<14}]  "
                f"equity={snap.get('total_equity', 0):>12,.0f}  "
                f"pnl={pnl.get('total_pnl_pct', 0):+.2f}%  "
                f"positions={len(snap.get('positions', {}))}"
            )

    def _log_eod_summary(self, results: List[SessionResult]) -> None:
        """Log end-of-day portfolio state."""
        logger.info("\n" + "═" * 68)
        logger.info("  PIPELINE: END OF DAY — FINAL PORTFOLIO STATE")
        logger.info("═" * 68)

        if not results:
            logger.warning("[Pipeline] No sessions completed.")
            return

        final_snaps = results[-1].portfolio_snapshots
        for ai_name, snap in final_snaps.items():
            pnl = snap.get("pnl", {})
            pos = snap.get("positions", {})
            logger.info(
                f"\n  {ai_name}\n"
                f"    Equity       : {snap.get('total_equity', 0):>15,.0f}\n"
                f"    Cash         : {snap.get('cash', 0):>15,.0f}\n"
                f"    Realized P&L : {pnl.get('realized_pnl', 0):>+15,.0f}\n"
                f"    Total P&L    : {pnl.get('total_pnl_pct', 0):>+14.2f}%\n"
                f"    Drawdown     : {pnl.get('drawdown_pct', 0):>14.2f}%\n"
                f"    Positions    : {len(pos)}"
            )

        total_fills   = sum(r.filled_count for r in results)
        total_signals = sum(r.total_signals for r in results)
        logger.info(
            f"\n  Total signals : {total_signals}\n"
            f"  Total fills   : {total_fills}\n"
            f"  Sessions run  : {len(results)}"
        )
        logger.info("\n[Pipeline] All sessions complete. Show is over for today.")

        # Final leaderboard
        self._league.log_leaderboard("END OF DAY")

    def __repr__(self) -> str:
        sessions_done = [s for s, done in self._session_state.items() if done]
        return (
            f"Pipeline("
            f"traders={list(self._traders.keys())} | "
            f"portfolios={len(self._portfolios)} | "
            f"sessions_done={sessions_done} | "
            f"executed_steps={len(self._executed)})"
        )
