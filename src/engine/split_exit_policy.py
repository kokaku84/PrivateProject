"""Extensible split-exit (partial close) policy framework.

All AIs can opt-in to partial exits via SplitExitPolicy. Backward compatible:
AIs without policy = single-exit behavior unchanged.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class SplitExitLeg:
    """One partial-exit leg of a multi-leg exit plan."""
    threshold_pct: float   # +% from entry to trigger (e.g., 3.0 = +3%)
    qty_pct: float         # 0.0~1.0 fraction of original position
    leg_label: str = ""    # human-readable, e.g., "TP1", "TP2", "Runner"


@dataclass(frozen=True)
class SplitExitPolicy:
    """AI-configurable split exit policy.

    Example (40/40/20 Gemini split):
        SplitExitPolicy(
            enabled=True,
            legs=[
                SplitExitLeg(3.0, 0.4, "TP1"),
                SplitExitLeg(7.0, 0.4, "TP2"),
            ],
            # remainder (20%) automatically handled as final leg by simulator
        )
    """
    enabled: bool = False
    legs: tuple[SplitExitLeg, ...] = field(default_factory=tuple)

    def total_partial_qty_pct(self) -> float:
        return sum(leg.qty_pct for leg in self.legs)

    def remainder_qty_pct(self) -> float:
        return max(0.0, 1.0 - self.total_partial_qty_pct())


@dataclass(frozen=True)
class ExitSignal:
    """One exit event in a multi-leg exit plan.

    Returned from *_exit_plan() simulator methods as a list.
    Pipeline converts each to a SizedCandidate(action="SELL") FillRecord.
    """
    price: float
    reason: str
    qty_pct: float        # 0.0~1.0 fraction of ORIGINAL position
    is_final: bool        # True for the last leg (remainder)
    sim_kst_time: str = ""  # KST timestamp string for logging
    leg_label: str = ""


def validate_split_policy(policy: SplitExitPolicy) -> Optional[str]:
    """Return error message if invalid, None if OK."""
    if not policy.enabled:
        return None
    if not policy.legs:
        return "enabled policy must have at least one leg"
    if any(leg.qty_pct <= 0.0 or leg.qty_pct >= 1.0 for leg in policy.legs):
        return "each leg qty_pct must be in (0.0, 1.0)"
    if policy.total_partial_qty_pct() >= 1.0:
        return "sum of partial qty_pct must be < 1.0 (leave room for remainder)"
    thresholds = [leg.threshold_pct for leg in policy.legs]
    if thresholds != sorted(thresholds):
        return "legs must be in ascending threshold_pct order"
    if any(t <= 0.0 for t in thresholds):
        return "all thresholds must be positive"
    return None


def compute_leg_qty(total_qty: int, qty_pct: float) -> int:
    """Compute integer share count for a leg, rounded down to avoid over-sell.

    KRX is integer-share. Returns at least 1 if qty_pct > 0 and total_qty > 0,
    unless rounding would oversell.
    """
    if total_qty <= 0 or qty_pct <= 0.0:
        return 0
    raw = int(total_qty * qty_pct)
    return max(0, min(raw, total_qty))
