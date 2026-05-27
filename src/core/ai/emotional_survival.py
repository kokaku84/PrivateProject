"""EmotionalAI SURVIVAL_PICK regime handlers.

Extracted from ai_trader.py SURVIVAL_PICK block (L421-603) without behavior change.
Step 1 of 4-step refactor. ai_trader.py is NOT modified in this step.

Side-effect note: apply_survival_pick_mutation mutates Signal objects in-place,
preserving current semantics. Do NOT convert to immutable return until all
downstream consumers are updated (Step 3+).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.core.ai.emotional_regime import EmotionalRegime  # noqa: F401 — kept for callers

PriceGetter = Callable[[str], float]
FlowLoader = Callable[[str], "dict[str, dict[str, Any]] | None"]


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SurvivalContext:
    ai_name: str
    global_index: float
    market_20d_return: float | None
    max_affordable: float
    backtest_date: str
    settings: Any


@dataclass
class BonusBreakdown:
    obv_divergence: float = 0.0
    tv_ratio: float = 0.0
    foreign_3d: float = 0.0
    herding_consensus: float = 0.0

    @property
    def total(self) -> float:
        return (
            self.obv_divergence
            + self.tv_ratio
            + self.foreign_3d
            + self.herding_consensus
        )


@dataclass
class SurvivalCandidate:
    signal: Any
    ticker: str
    raw_score: float
    last_price: float
    bonuses: BonusBreakdown = field(default_factory=BonusBreakdown)

    @property
    def ranking_score(self) -> float:
        return self.raw_score + self.bonuses.total


# ---------------------------------------------------------------------------
# Utility extractors
# ---------------------------------------------------------------------------

def get_rsi_14(ticker: str, market_data: Mapping[str, pd.DataFrame]) -> float:
    """Return RSI-14 for ticker; fallback 50.0.

    Replicates ai_trader.py L433-441 _rsi_for_sp inline function exactly.
    """
    _md = market_data.get(ticker)
    if _md is None or _md.empty:
        return 50.0
    try:
        from src.utils.indicators import rsi as _rsi_fn
        _col = "close" if "close" in _md.columns else "price"
        return float(_rsi_fn(_md[_col].astype(float).dropna(), 14))
    except Exception:
        return 50.0


def calculate_obv_divergence_bonus(df: pd.DataFrame) -> float:
    """P42 OBV divergence bonus.

    5-day price vs OBV direction comparison:
    - price <= -2% AND OBV > 0 (bullish divergence) -> +15
    - price < 0   AND OBV > 0 (mild divergence)    -> +6
    - otherwise                                     ->  0

    Replicates ai_trader.py L460-485 inline code exactly.
    """
    import numpy as _np
    if (
        df is None
        or len(df) < 7
        or "close" not in df.columns
        or "volume" not in df.columns
    ):
        return 0.0
    try:
        _c = df["close"].astype(float)
        _v = df["volume"].astype(float)
        _diffs = _c.diff().fillna(0).to_numpy()
        _vols = _v.to_numpy()
        _signs = _np.sign(_diffs)
        _obv = _np.cumsum(_signs * _vols)
        if len(_obv) >= 6:
            _price_5d = float(_c.iloc[-1] / _c.iloc[-6] - 1.0)
            _obv_5d = float(_obv[-1] - _obv[-6])
            if _price_5d <= -0.02 and _obv_5d > 0:
                return 15.0
            elif _price_5d < 0 and _obv_5d > 0:
                return 6.0
    except Exception:
        return 0.0
    return 0.0


def calculate_tv_ratio_bonus(df: pd.DataFrame) -> float:
    """P51 trading-value ratio bonus.

    today_tv / 20d_avg_tv:
    - > 3.0 -> +8
    - > 2.0 -> +5
    - else  ->  0

    Replicates ai_trader.py L487-498 inline code exactly.
    """
    if (
        df is None
        or len(df) < 21
        or "close" not in df.columns
        or "volume" not in df.columns
    ):
        return 0.0
    try:
        _c = df["close"].astype(float)
        _v = df["volume"].astype(float)
        _today_tv = float(_v.iloc[-1]) * float(_c.iloc[-1])
        _avg_tv = float((_v.iloc[-21:-1] * _c.iloc[-21:-1]).mean())
        if _avg_tv > 0:
            _tv_ratio = _today_tv / _avg_tv
            if _tv_ratio > 3.0:
                return 8.0
            elif _tv_ratio > 2.0:
                return 5.0
    except Exception:
        return 0.0
    return 0.0


def calculate_foreign_3d_bonus(
    ticker: str,
    backtest_date: str,
    load_flow_prev: FlowLoader,
) -> float:
    """P55 foreign+institutional 3-day cumulative flow / market-cap bonus.

    Iterates D-1 to D-7 calendar days, accumulates foreign_net + inst_net,
    stops after 3 business-day hits. Threshold: >0.5% mcap -> +10, >0.2% -> +5.

    Replicates ai_trader.py L504-533 inline code exactly.
    """
    try:
        from datetime import date as _date, timedelta as _td
        _3d_net = 0.0
        _mcap = 0.0
        _d_iter = _date.fromisoformat(backtest_date)
        for _back in range(1, 8):
            _d_chk = _d_iter - _td(days=_back)
            _flow_d = load_flow_prev(_d_chk.isoformat())
            if _flow_d and ticker in _flow_d:
                _entry = _flow_d[ticker]
                _f_d = float(_entry.get("foreign_net", 0))
                _i_d = float(_entry.get("inst_net", 0))
                _3d_net += _f_d + _i_d
                _mcap = max(_mcap, float(_entry.get("market_cap", 0)))
            if abs(_3d_net) > 0 and _back >= 3:
                break
        if _mcap > 0:
            _3d_ratio = _3d_net / _mcap
            if _3d_ratio > 0.005:
                return 10.0
            elif _3d_ratio > 0.002:
                return 5.0
    except Exception:
        return 0.0
    return 0.0


def calculate_herding_consensus_bonus(
    ticker: str,
    backtest_date: str,
    load_flow_prev: FlowLoader,
) -> float:
    """P62 3-party herding consensus bonus.

    All three (foreign, institutional, retail) net-buy -> +12.
    All three net-sell                                 -> -10.
    Otherwise                                          ->  0.

    Replicates ai_trader.py L537-554 inline code exactly.
    """
    try:
        _flow = load_flow_prev(backtest_date)
        if _flow and ticker in _flow:
            _e = _flow[ticker]
            _f = float(_e.get("foreign_net", 0))
            _i = float(_e.get("inst_net", 0))
            _r = float(_e.get("retail_net", 0))
            if _f > 0 and _i > 0 and _r > 0:
                return 12.0
            elif _f < 0 and _i < 0 and _r < 0:
                return -10.0
    except Exception:
        return 0.0
    return 0.0


def is_bull_survival_guard_active(ctx: SurvivalContext) -> bool:
    """Return True when P15 BULL guard should block low-RSI entries.

    Trigger: gidx >= 0.65 OR market_20d_return > 3%.
    Note: this threshold (0.65) is INDEPENDENT of EmotionalRegime.BULL (0.70).
    """
    if ctx.global_index >= 0.65:
        return True
    if ctx.market_20d_return is not None and float(ctx.market_20d_return) > 0.03:
        return True
    return False


def apply_survival_pick_mutation(candidate: Any, reason: str) -> None:
    """Mutate Signal object in-place: normalized_score=70.0, reason, confidence=0.3.

    Intentional mutation — preserves current Signal object semantics.
    """
    candidate.normalized_score = 70.0
    candidate.reason = reason
    if getattr(candidate, "breakdown", None) is not None:
        candidate.breakdown.reason = reason
        candidate.breakdown.confidence = 0.3
    candidate.confidence = 0.3


def write_survival_decision_log(event_data: dict) -> None:
    """Append one SURVIVAL_PICK event to log/YYYYMMDD/survival/emotional_survival_log.jsonl.

    Schema per Codex design §6. capital_scope is always 'AI_SHARED' to flag
    future regime-level isolation attempts. Non-critical — exceptions are swallowed.
    """
    try:
        import json
        from src.utils.output_dir import DailyOutputDir
        log_dir = DailyOutputDir.get("survival")
        log_path = log_dir / "emotional_survival_log.jsonl"
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event_data, ensure_ascii=False) + "\n")
    except Exception:
        # Logging is non-critical — swallow errors to avoid breaking trading logic
        pass


# ---------------------------------------------------------------------------
# Regime handlers
# ---------------------------------------------------------------------------

_SURVIVAL_REASON = (
    "Trigger: SURVIVAL_PICK | Stance: MICRO_ENTRY | "
    "Detail: Best relative strength in bleeding market. Deploying scout."
)


def handle_emotional_bear_survival(
    genuine: list,
    ctx: SurvivalContext,
    market_data: Mapping[str, pd.DataFrame],
    load_flow_prev: FlowLoader,
) -> list:
    """BEAR regime: apply OBV/tv_ratio/foreign_3d/herding bonuses, then select best.

    OBV_RANKING_ENABLED=False disables all four bonus types (nested structure,
    same as ai_trader.py L458-459). Do NOT independently gate tv_ratio/foreign/herding.

    P46: if BEAR_MULTI_ENABLED and len(genuine) >= 2, also pick 2nd-best.
    Returns list of mutated Signal objects (1 or 2). Empty list if genuine is empty.
    """
    s = ctx.settings
    obv_enabled = getattr(s, "EMO_SURVIVAL_OBV_RANKING_ENABLED", True)

    if obv_enabled:
        for sig in genuine:
            _md = market_data.get(sig.ticker)
            _bonus = 0.0
            if _md is not None and not _md.empty:
                if len(_md) >= 7 and "close" in _md.columns and "volume" in _md.columns:
                    _bonus += calculate_obv_divergence_bonus(_md)
                    if getattr(s, "EMO_SURVIVAL_TV_RATIO_ENABLED", True):
                        _bonus += calculate_tv_ratio_bonus(_md)
                if getattr(s, "EMO_SURVIVAL_FOREIGN_3D_ENABLED", True):
                    _bonus += calculate_foreign_3d_bonus(
                        sig.ticker, ctx.backtest_date, load_flow_prev
                    )
                if getattr(s, "EMO_SURVIVAL_HERDING_CONSENSUS_ENABLED", True):
                    _bonus += calculate_herding_consensus_bonus(
                        sig.ticker, ctx.backtest_date, load_flow_prev
                    )
            sig._p40_obv_bonus = _bonus
        best = max(
            genuine,
            key=lambda sg: sg.raw_score + getattr(sg, "_p40_obv_bonus", 0.0),
        )
    else:
        for sig in genuine:
            sig._p40_obv_bonus = 0.0
        best = max(genuine, key=lambda sg: sg.raw_score)

    apply_survival_pick_mutation(best, _SURVIVAL_REASON)
    selected = [best]

    # P46 second pick
    if (
        getattr(s, "EMO_SURVIVAL_BEAR_MULTI_ENABLED", True)
        and len(genuine) >= 2
    ):
        _sorted_p46 = sorted(
            genuine,
            key=lambda sg: sg.raw_score + getattr(sg, "_p40_obv_bonus", 0.0),
            reverse=True,
        )
        second = _sorted_p46[1]
        if (
            second.ticker != best.ticker
            and 0 < second.last_price <= ctx.max_affordable
        ):
            second_reason = _SURVIVAL_REASON + " [P46 2nd-pick BEAR]"
            apply_survival_pick_mutation(second, second_reason)
            selected.append(second)

    # Step 4: Decision log JSONL
    from datetime import datetime
    _bonus_per_ticker: dict = {}
    for sig in genuine:
        _b = getattr(sig, "_p40_obv_bonus", 0.0)
        if _b != 0.0:
            _bonus_per_ticker[sig.ticker] = {"total": float(_b)}
    _event: dict = {
        "ts": datetime.now().isoformat(),
        "event": "SURVIVAL_PICK",
        "ai": ctx.ai_name,
        "regime": "BEAR",
        "global_index": float(ctx.global_index),
        "market_20d_return": (float(ctx.market_20d_return) if ctx.market_20d_return is not None else None),
        "capital_scope": "AI_SHARED",
        "max_affordable": float(ctx.max_affordable),
        "candidate_count": len(genuine),
        "chosen_ticker": selected[0].ticker if selected else None,
        "chosen_raw_score": float(selected[0].raw_score) if selected else None,
        "chosen_ranking_score": float(selected[0].raw_score + getattr(selected[0], "_p40_obv_bonus", 0.0)) if selected else None,
        "second_ticker": selected[1].ticker if len(selected) > 1 else None,
        "bonuses": _bonus_per_ticker,
        "settings": {
            "EMO_SURVIVAL_OBV_RANKING_ENABLED": getattr(ctx.settings, "EMO_SURVIVAL_OBV_RANKING_ENABLED", True),
            "EMO_SURVIVAL_TV_RATIO_ENABLED": getattr(ctx.settings, "EMO_SURVIVAL_TV_RATIO_ENABLED", True),
            "EMO_SURVIVAL_FOREIGN_3D_ENABLED": getattr(ctx.settings, "EMO_SURVIVAL_FOREIGN_3D_ENABLED", True),
            "EMO_SURVIVAL_HERDING_CONSENSUS_ENABLED": getattr(ctx.settings, "EMO_SURVIVAL_HERDING_CONSENSUS_ENABLED", True),
            "EMO_SURVIVAL_BEAR_MULTI_ENABLED": getattr(ctx.settings, "EMO_SURVIVAL_BEAR_MULTI_ENABLED", True),
        },
        "reason": "SURVIVAL_PICK MICRO_ENTRY [BEAR]",
        "backtest_date": ctx.backtest_date,
    }
    write_survival_decision_log(_event)
    return selected


def handle_emotional_neutral_survival(
    genuine: list,
    ctx: SurvivalContext,
) -> list:
    """NEUTRAL regime: select max raw_score only. No bonus applied."""
    best = max(genuine, key=lambda sg: sg.raw_score)
    apply_survival_pick_mutation(best, _SURVIVAL_REASON)
    selected = [best]
    # Step 4: Decision log JSONL
    from datetime import datetime
    _event: dict = {
        "ts": datetime.now().isoformat(),
        "event": "SURVIVAL_PICK",
        "ai": ctx.ai_name,
        "regime": "NEUTRAL",
        "global_index": float(ctx.global_index),
        "market_20d_return": (float(ctx.market_20d_return) if ctx.market_20d_return is not None else None),
        "capital_scope": "AI_SHARED",
        "max_affordable": float(ctx.max_affordable),
        "candidate_count": len(genuine),
        "chosen_ticker": selected[0].ticker if selected else None,
        "chosen_raw_score": float(selected[0].raw_score) if selected else None,
        "chosen_ranking_score": float(selected[0].raw_score) if selected else None,
        "second_ticker": None,
        "bonuses": {},
        "settings": {
            "EMO_SURVIVAL_OBV_RANKING_ENABLED": getattr(ctx.settings, "EMO_SURVIVAL_OBV_RANKING_ENABLED", True),
        },
        "reason": "SURVIVAL_PICK MICRO_ENTRY [NEUTRAL]",
        "backtest_date": ctx.backtest_date,
    }
    write_survival_decision_log(_event)
    return selected


def handle_emotional_bull_survival(
    genuine: list,
    ctx: SurvivalContext,
    market_data: Mapping[str, pd.DataFrame],
) -> list:
    """BULL regime: filter RSI < 60, then select max raw_score.

    Returns empty list if all candidates are filtered out.
    """
    from datetime import datetime
    filtered = [sg for sg in genuine if get_rsi_14(sg.ticker, market_data) >= 60.0]
    if not filtered:
        write_survival_decision_log({
            "ts": datetime.now().isoformat(),
            "event": "SURVIVAL_PICK_BLOCKED",
            "ai": ctx.ai_name,
            "regime": "BULL",
            "global_index": float(ctx.global_index),
            "market_20d_return": (float(ctx.market_20d_return) if ctx.market_20d_return is not None else None),
            "capital_scope": "AI_SHARED",
            "max_affordable": float(ctx.max_affordable),
            "candidate_count": len(genuine),
            "filtered_count": 0,
            "reason": "BULL_SURVIVAL_RSI_GUARD all candidates blocked",
            "backtest_date": ctx.backtest_date,
        })
        return []
    best = max(filtered, key=lambda sg: sg.raw_score)
    apply_survival_pick_mutation(best, _SURVIVAL_REASON)
    write_survival_decision_log({
        "ts": datetime.now().isoformat(),
        "event": "SURVIVAL_PICK",
        "ai": ctx.ai_name,
        "regime": "BULL",
        "global_index": float(ctx.global_index),
        "market_20d_return": (float(ctx.market_20d_return) if ctx.market_20d_return is not None else None),
        "capital_scope": "AI_SHARED",
        "max_affordable": float(ctx.max_affordable),
        "candidate_count": len(genuine),
        "filtered_count": len(filtered),
        "chosen_ticker": best.ticker,
        "chosen_raw_score": float(best.raw_score),
        "chosen_ranking_score": float(best.raw_score),
        "second_ticker": None,
        "bonuses": {},
        "reason": "SURVIVAL_PICK MICRO_ENTRY [BULL] (RSI>=60 filter applied)",
        "backtest_date": ctx.backtest_date,
    })
    return [best]


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

def select_emotional_survival_picks(
    genuine: list,
    ctx: SurvivalContext,
    market_data: Mapping[str, pd.DataFrame],
    load_flow_prev: FlowLoader,
) -> list:
    """Route to the correct regime handler and return selected Signal objects.

    Dispatch order:
    1. BULL guard (gidx >= 0.65 OR m20d > 3%) — checked BEFORE enum-based BEAR.
       Reason: enum NEUTRAL spans 0.55-0.70; gidx=0.66 is enum NEUTRAL but BULL guard
       must fire. Using enum dispatch here would silently miss 0.65-0.69 range.
    2. BEAR (gidx < 0.55) — OBV/bonus path.
    3. NEUTRAL — raw_score only.

    Returns empty list if genuine is empty.
    """
    if not genuine:
        return []
    if is_bull_survival_guard_active(ctx):
        return handle_emotional_bull_survival(genuine, ctx, market_data)
    if ctx.global_index < 0.55:
        return handle_emotional_bear_survival(genuine, ctx, market_data, load_flow_prev)
    return handle_emotional_neutral_survival(genuine, ctx)
