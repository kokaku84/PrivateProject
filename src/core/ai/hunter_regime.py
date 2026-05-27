"""HunterAI regime classification and lever container (Phase 1).

Behavior-preserving: replicates existing scattered if/elif branches in hunter.py
into a callable structure. No logic change.

Phase 1 goal: enable Phase 2+ per-lever P-iteration tuning cycles.
"""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum


class HunterRegime(str, Enum):
    BEAR = "BEAR"
    SIDEWAYS = "SIDEWAYS"
    BULL = "BULL"
    BULL_RECLASS = "BULL_RECLASS"  # gidx>=0.68 + |market_20d|<threshold


class AccumulationRegime(str, Enum):
    BEAR = "BEAR"      # gidx < 0.55 (different threshold from main regime)
    NORMAL = "NORMAL"  # gidx >= 0.55


@dataclass(frozen=True)
class HunterLevers:
    """Main hunter regime levers - used in score_with_breakdown() Phase 2 block."""
    gap_thresh:  float   # gap_up threshold (%)
    rvol_op_thr: float   # opening RVOL threshold (x)
    atr_thresh:  float   # ATR(5) T-1 threshold (decimal, e.g. 0.025=2.5%)
    rsi_upper:   float   # RSI-14 T-1 upper bound for f_rsi filter


@dataclass(frozen=True)
class AccumulationLevers:
    """D-1 accumulation candle (매집봉) RSI bounds - P22 채택 상태 보존."""
    rsi_min:           float
    rsi_max:           float
    rsi_max_defensive: float  # BIO/CONSUMER_STAPLES/UTILITIES 확장 상한


# Main hunter lever table -- values match hunter.py L199-210 score_with_breakdown()
HUNTER_LEVERS: dict[HunterRegime, HunterLevers] = {
    HunterRegime.BEAR:         HunterLevers(4.0, 4.0, 0.025, 85.0),
    HunterRegime.SIDEWAYS:     HunterLevers(3.5, 3.5, 0.020, 85.0),
    HunterRegime.BULL:         HunterLevers(3.0, 3.0, 0.015, 88.0),
    HunterRegime.BULL_RECLASS: HunterLevers(3.5, 3.5, 0.020, 85.0),  # same as SIDEWAYS
}

# D-1 accumulation candle levers -- values match hunter.py L628-635 (P22 채택)
ACCUMULATION_LEVERS: dict[AccumulationRegime, AccumulationLevers] = {
    AccumulationRegime.BEAR:   AccumulationLevers(52.0, 73.0, 78.0),
    AccumulationRegime.NORMAL: AccumulationLevers(48.0, 73.0, 73.0),
}



def classify_hunter_regime(
    gidx: float,
    market_20d_return: float | None,
    sideways_threshold: float = 0.03,
    kospi_regime_enabled: bool = True,
) -> HunterRegime:
    """Classify Hunter regime from gidx + KOSPI reclass condition.

    Replicates hunter.py L184-210 branching:
    - gidx < 0.35              -> BEAR
    - gidx >= 0.68 + market_20d in (-thr, +thr) -> BULL_RECLASS (when enabled)
    - gidx > 0.65              -> BULL
    - else                     -> SIDEWAYS

    Note: hunter.py uses strict inequalities (-thr < x < +thr) for KOSPI reclass.
    Boundary preservation is critical for behavior-preserving refactor.
    """
    if gidx < 0.35:
        return HunterRegime.BEAR
    if (
        kospi_regime_enabled
        and market_20d_return is not None
        and gidx >= 0.68
        and -sideways_threshold < market_20d_return < sideways_threshold
    ):
        return HunterRegime.BULL_RECLASS
    if gidx > 0.65:
        return HunterRegime.BULL
    return HunterRegime.SIDEWAYS


def classify_accumulation_regime(gidx: float) -> AccumulationRegime:
    """Classify accumulation regime - different threshold (0.55) from main.

    Replicates hunter.py L628 `_is_bear_h22 = (_gidx_hunter < 0.55)`.
    """
    if gidx < 0.55:
        return AccumulationRegime.BEAR
    return AccumulationRegime.NORMAL


def get_accumulation_rsi_bounds(
    levers: AccumulationLevers,
    is_defensive_sector: bool,
) -> tuple[float, float]:
    """Return (rsi_min, rsi_max) considering defensive sector RSI expansion.

    Encapsulates hunter.py L631-635 BIO/CONSUMER_STAPLES/UTILITIES branch.
    """
    rsi_max = levers.rsi_max_defensive if is_defensive_sector else levers.rsi_max
    return levers.rsi_min, rsi_max
