"""EmotionalAI regime classification and lever container (Phase 1).

Behavior-preserving: replicates the existing _gidx_emo threshold branching
into a callable structure. No logic change.

Phase 1 goal: enable Phase 2/3 lever isolation without changing behavior.
"""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum


class EmotionalRegime(str, Enum):
    CRISIS = "CRISIS"
    BEAR = "BEAR"
    NEUTRAL = "NEUTRAL"
    BULL = "BULL"


@dataclass(frozen=True)
class RegimeLevers:
    """SL/TP/trail parameters per regime. Replicates pipeline.py state."""
    sl_mult: float
    tp_mult: float
    rrr_min: float
    trail_sl: float           # trail when not high_vol
    trail_sl_high_vol: float  # trail when ATR>=3.0
    tp_cap: float


# Intraday lever table -- values match pipeline.py L2973-3000 (P75/P87 state).
# CRISIS:  sl_mult=0.6 tp_mult=4.0 rrr_min=4.0 trail_sl=1.5 trail_sl_high_vol=1.5 tp_cap=12.0
# BEAR:    sl_mult=0.4 tp_mult=3.5 rrr_min=3.5 trail_sl=1.5 trail_sl_high_vol=1.5 tp_cap=15.0
# NEUTRAL: sl_mult=0.6 tp_mult=3.0 rrr_min=3.0 trail_sl=2.0 trail_sl_high_vol=1.5 tp_cap=20.0
# BULL:    sl_mult=1.0 tp_mult=4.0 rrr_min=3.0 trail_sl=5.0 trail_sl_high_vol=3.0 tp_cap=25.0
LEVERS_INTRADAY: dict[EmotionalRegime, RegimeLevers] = {
    EmotionalRegime.CRISIS:  RegimeLevers(0.6, 4.0, 4.0, 1.5, 1.5, 12.0),
    EmotionalRegime.BEAR:    RegimeLevers(0.4, 3.5, 3.5, 1.5, 1.5, 15.0),
    EmotionalRegime.NEUTRAL: RegimeLevers(0.6, 3.0, 3.0, 2.0, 1.5, 20.0),
    EmotionalRegime.BULL:    RegimeLevers(1.0, 4.0, 3.0, 5.0, 3.0, 25.0),
}

# Multi-day exit lever table -- values match _check_emotional_exits L2596-2603.
# CRISIS:  sl_mult=0.6 tp_mult=4.0 rrr_min=4.0
# BEAR:    sl_mult=0.7 tp_mult=3.5 rrr_min=3.5
# NEUTRAL: sl_mult=0.8 tp_mult=3.0 rrr_min=3.0
# BULL:    sl_mult=1.0 tp_mult=4.0 rrr_min=3.0
# trail_sl/tp_cap fields unused in multi-day path; set to sentinel 0.0/25.0.
LEVERS_MULTIDAY: dict[EmotionalRegime, RegimeLevers] = {
    EmotionalRegime.CRISIS:  RegimeLevers(0.6, 4.0, 4.0, 0.0, 0.0, 25.0),
    EmotionalRegime.BEAR:    RegimeLevers(0.4, 4.0, 3.5, 0.0, 0.0, 25.0),  # P98: multi-day tp_mult 4.0 (P99 4.5 SIDEWAYS -15K REJECT)
    EmotionalRegime.NEUTRAL: RegimeLevers(0.5, 3.0, 3.0, 0.0, 0.0, 25.0),  # P101: multi-day sl 0.6->0.5 (P102 0.4 push SIDEWAYS -14.6K REJECT)
    EmotionalRegime.BULL:    RegimeLevers(0.7, 4.0, 3.0, 0.0, 0.0, 25.0),  # P97: multi-day sl 1.0->0.7
}


def classify_emotional_regime(gidx: float) -> EmotionalRegime:
    """Convert global_index to regime label. Thresholds replicate pipeline.py."""
    if gidx < 0.30:
        return EmotionalRegime.CRISIS
    elif gidx < 0.55:
        return EmotionalRegime.BEAR
    elif gidx < 0.70:
        return EmotionalRegime.NEUTRAL
    else:
        return EmotionalRegime.BULL
