from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Dict, List, Tuple, Any, Optional
import pandas as pd
from dataclasses import dataclass, field, asdict
from src.utils.logger import logger
from src.config import settings

if TYPE_CHECKING:
    from src.core.global_context import GlobalMarketContext
    from src.core.score_breakdown import ScoreBreakdown


@dataclass
class Signal:
    ticker: str
    strategy: str
    session: str
    raw_score: float
    normalized_score: float
    action: str = "BUY"            # "BUY" | "SELL" — default BUY for all existing signals
    weighted_score: float = 0.0
    allocated_amount: float = 0.0
    confidence: float = 0.5   # AI's conviction level [0, 1] — used in debate resolution
    reason: str = ""           # Primary narrative for debate log
    dialogue: str = ""         # Character voice line shown in debate log / content output
    drama_event_label: str = ""  # Drama event that fired for this AI this session
    # Explainability record — excluded from aggregation serialisation
    breakdown: Optional["ScoreBreakdown"] = field(default=None, repr=False)

    def to_dict(self) -> Dict[str, Any]:
        """Serialise for aggregator / risk engine — debate and breakdown fields excluded."""
        d = asdict(self)
        d.pop("breakdown", None)
        d.pop("confidence", None)
        d.pop("reason", None)
        d.pop("dialogue", None)
        d.pop("drama_event_label", None)
        return d


class StrategyAgent(ABC):
    """
    Abstract base for all AI strategy agents.

    Production path (TradingScheduler controls the ticker loop):
        1. scheduler calls set_market_context(ctx)          — once, before loop
        2. for ticker in universe:
               raw, bd = strategy.score_with_breakdown(ticker, data)
        3. scores = strategy.adjust_raw_scores(scores, market_data)
        4. normalise + wrap in Signal objects (breakdown attached)

    Test / legacy path:
        strategy.run(session, market_data)
        Calls calculate_score() and adjust_raw_scores() — identical behaviour,
        minimal breakdown (base class default score_with_breakdown).

    Subclasses implement:
        calculate_score()      — per-ticker score (required)
        score_with_breakdown() — score + explanation (override for rich output)
        adjust_raw_scores()    — post-processing hook (optional)

    Calibrated normalization (cross-AI comparability):
        SCORE_BOUNDS = (lo, hi)  — subclass sets these based on theoretical range
        normalize_calibrated()   — maps raw to 0-100 using fixed bounds
        This preserves ABSOLUTE conviction: a score of 75 means the same
        across all three AIs, not just "ranked 3rd in this session".
    """

    # Subclasses override this with their theoretical output range.
    # Used by normalize_calibrated() to produce cross-AI comparable 0-100 scores.
    SCORE_BOUNDS: Tuple[float, float] = (0.0, 100.0)

    def __init__(self, name: str):
        self.name = name
        self._market_ctx: Optional["GlobalMarketContext"] = None

    def set_market_context(self, ctx: "GlobalMarketContext") -> None:
        """Inject the precomputed GlobalMarketContext. Called ONCE per session."""
        self._market_ctx = ctx

    # ── Legacy / test entry point ──────────────────────────────────────────────

    def run(self, session: str, market_data: Dict[str, pd.DataFrame]) -> List[Signal]:
        """Execute strategy across all tickers. Used directly by unit tests."""
        logger.info(f"[AI:{self.name}] Starting {session} session scoring...")

        scores: List[Tuple[str, float]] = []
        for ticker, data in market_data.items():
            if not str(ticker).isdigit():
                continue
            raw = self.calculate_score(ticker, data)
            scores.append((ticker, raw))

        scores = self.adjust_raw_scores(scores, market_data)
        norm = self.normalize_min_max(scores)

        signals = [
            Signal(
                ticker=t,
                strategy=self.name,
                session=session,
                raw_score=r,
                normalized_score=norm[i],
            )
            for i, (t, r) in enumerate(scores)
        ]

        non_zero = sum(1 for s in signals if s.raw_score != 0.0)
        logger.info(
            f"[AI:{self.name}] {session} complete — "
            f"{len(signals)} signals, {non_zero} non-zero scores"
        )
        return signals

    # ── Subclass interface ─────────────────────────────────────────────────────

    @abstractmethod
    def calculate_score(self, ticker: str, data: pd.DataFrame) -> float:
        """Per-ticker score. Must NOT rebuild context."""
        raise NotImplementedError

    def score_with_breakdown(
        self,
        ticker: str,
        data: pd.DataFrame,
    ) -> Tuple[float, "ScoreBreakdown"]:
        """
        Per-ticker score + explainability record.

        Default implementation: delegates to calculate_score() and returns
        a minimal breakdown.  Override in concrete strategies for rich output.
        """
        from src.core.score_breakdown import ScoreBreakdown
        raw = self.calculate_score(ticker, data)
        bd = ScoreBreakdown(ticker=ticker, strategy=self.name)
        return raw, bd

    def adjust_raw_scores(
        self,
        scores: List[Tuple[str, float]],
        market_data: Dict[str, pd.DataFrame],
    ) -> List[Tuple[str, float]]:
        """
        Post-processing hook called after ALL tickers are scored.
        Override to apply strategy-specific adjustments (e.g. diversity guard).
        Default: pass-through.
        """
        return scores

    # ── Utility ───────────────────────────────────────────────────────────────

    def normalize_min_max(self, scores: List[Tuple[str, float]]) -> List[float]:
        """
        Relative min-max normalization within this session's score set.
        Used by the legacy run() path and unit tests.
        Production pipeline uses normalize_calibrated() for cross-AI comparability.
        """
        if not scores:
            return []
        raw_vals = [s[1] for s in scores]
        min_r, max_r = min(raw_vals), max(raw_vals)
        if max_r == min_r:
            return [50.0] * len(scores)
        return [(r - min_r) / (max_r - min_r) * 100 for _, r in scores]

    def normalize_calibrated(self, scores: List[Tuple[str, float]]) -> List[float]:
        """
        Calibrated fixed-bound normalization: maps raw scores to [0, 100] using
        the strategy's SCORE_BOUNDS rather than the session's dynamic min/max.

        WHY THIS EXISTS:
            normalize_min_max() produces relative rankings within one AI's session.
            If EmotionalAI has a boring session (all scores ~12/25), min-max still
            outputs a full 0-100 spread — making mediocre signals look equally
            confident as genuinely strong ones.  This destroys cross-AI comparability.

            normalize_calibrated() maps each raw score to 0-100 using fixed
            theoretical bounds (set per strategy in SCORE_BOUNDS).  A score of 75
            means the same conviction level regardless of which AI produced it.

        Clamps values outside [lo, hi] to the boundary before scaling.
        """
        lo, hi = self.SCORE_BOUNDS
        if hi <= lo:
            return [50.0] * len(scores)
        result = []
        for _, raw in scores:
            clamped = max(lo, min(hi, raw))
            result.append((clamped - lo) / (hi - lo) * 100.0)
        return result
