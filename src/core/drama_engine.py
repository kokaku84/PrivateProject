"""
DramaEngine — AI Personality Event System

Each AI strategy has a distinct personality that drives dramatic trading behaviour
for the "Reality Show" experience.  The engine derives a SESSION MOOD from the
current score distribution, then probabilistically generates a DRAMA EVENT that
applies score multipliers before normalization.

────────────────────────────────────────────────────────────────────────────────
MOOD DERIVATION  (pure function of raw score list)
────────────────────────────────────────────────────────────────────────────────
CONFIDENT   — mean > threshold AND variance > 30  (clear edge, high conviction)
AGGRESSIVE  — variance > 150                       (extreme divergence, big bets)
FEARFUL     — top score < 8.0 OR spread < 2.0     (no conviction, uncertain)
NEUTRAL     — default                              (balanced, no bias)

────────────────────────────────────────────────────────────────────────────────
DRAMA EVENTS  (affect raw scores before normalization — always logged openly)
────────────────────────────────────────────────────────────────────────────────
HIGH_RISK_ENTRY  — top ticker boosted ×1.15-1.25  (mood: AGGRESSIVE / CONFIDENT)
REVENGE_TRADE    — bottom-quartile boosted ×1.10-1.20  (mood: AGGRESSIVE)
PANIC_EXIT       — all scores suppressed ×0.65-0.80    (mood: FEARFUL)
CONVICTION_HOLD  — top-3 boosted ×1.04-1.08       (mood: CONFIDENT / NEUTRAL)
NONE             — no adjustment                    (baseline)

────────────────────────────────────────────────────────────────────────────────
PERSONALITY CONFIGURATION  (per-strategy tuning)
────────────────────────────────────────────────────────────────────────────────
Each strategy passes a PERSONALITY_PROFILE that biases the mood thresholds and
event probability table, making each AI behave distinctively.

EmotionalAI   — higher AGGRESSIVE probability, quick to PANIC_EXIT
StatisticalAI — higher NEUTRAL / CONVICTION_HOLD, almost never PANIC_EXIT
SwingAI       — higher CONVICTION_HOLD, patient multi-day entries
"""

import datetime
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import numpy as np

from src.utils.logger import logger


# ── Data types ─────────────────────────────────────────────────────────────────

@dataclass
class DramaEvent:
    event:       str                  # event name (see module docstring)
    mood:        str                  # derived mood label
    multipliers: Dict[str, float]     # {ticker: score_multiplier}
    reason:      str                  # human-readable cause
    decision:    str                  # what the AI "decided" to do
    # ── Risk budget scale ─────────────────────────────────────────────────────
    # Scales the optimizer's effective risk budget (0.0–1.2).
    # This is the ONLY channel by which mood affects TOTAL PORTFOLIO SIZE.
    # Score multipliers only affect RELATIVE ranking — normalization cancels
    # their absolute magnitude.  This field survives normalization.
    #
    # FEARFUL     → 0.35–0.45  (30-35k capital → deploy only 12-16k)
    # NEUTRAL     → 0.65–0.75  (standard partial conviction)
    # CONFIDENT   → 0.85–0.95  (strong signal → near-full deployment)
    # AGGRESSIVE  → 1.00–1.10  (overweight → slight leverage)
    risk_budget_scale: float = 0.70  # default: 70% of risk budget
    session:     str = ""
    strategy:    str = ""
    timestamp:   str = field(
        default_factory=lambda: datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    )


@dataclass
class PersonalityProfile:
    """
    Per-strategy tuning knobs for the DramaEngine.

    fear_threshold:   top-score value below which mood → FEARFUL
    aggr_variance:    variance above which mood → AGGRESSIVE
    conf_mean:        mean score above which mood can reach CONFIDENT
    event_table:      {mood: [(event, probability), ...]}  must sum to 1.0
    """
    fear_threshold:  float
    aggr_variance:   float
    conf_mean:       float
    event_table:     Dict[str, List[Tuple[str, float]]]


# ── Per-AI personality profiles ────────────────────────────────────────────────

EMOTIONAL_PROFILE = PersonalityProfile(
    fear_threshold=30.0,   # easily spooked — top score < 30 triggers fear
    aggr_variance=350.0,   # becomes aggressive at lower variance than others
    conf_mean=55.0,
    event_table={
        "CONFIDENT":  [("HIGH_RISK_ENTRY", 0.50), ("CONVICTION_HOLD", 0.35), ("NONE", 0.15)],
        "NEUTRAL":    [("HIGH_RISK_ENTRY", 0.35), ("CONVICTION_HOLD", 0.30), ("NONE", 0.35)],
        "AGGRESSIVE": [("HIGH_RISK_ENTRY", 0.50), ("REVENGE_TRADE", 0.40), ("NONE", 0.10)],
        "FEARFUL":    [("PANIC_EXIT", 0.55), ("CONVICTION_HOLD", 0.25), ("NONE", 0.20)],
    },
)

STATISTICAL_PROFILE = PersonalityProfile(
    fear_threshold=20.0,   # hard to spook — needs very low scores
    aggr_variance=500.0,   # rarely aggressive — needs extreme divergence
    conf_mean=60.0,
    event_table={
        "CONFIDENT":  [("CONVICTION_HOLD", 0.55), ("HIGH_RISK_ENTRY", 0.25), ("NONE", 0.20)],
        "NEUTRAL":    [("CONVICTION_HOLD", 0.40), ("NONE", 0.35), ("HIGH_RISK_ENTRY", 0.25)],
        "AGGRESSIVE": [("CONVICTION_HOLD", 0.40), ("HIGH_RISK_ENTRY", 0.45), ("NONE", 0.15)],
        "FEARFUL":    [("CONVICTION_HOLD", 0.45), ("NONE", 0.40), ("PANIC_EXIT", 0.15)],
    },
)

SWING_PROFILE = PersonalityProfile(
    fear_threshold=20.0,   # patient — only enters FEARFUL at extreme drawdowns
    aggr_variance=300.0,   # methodical — lower variance threshold for AGGRESSIVE
    conf_mean=52.0,        # slightly below neutral mean (conservative entries)
    event_table={
        "CONFIDENT":  [("CONVICTION_HOLD", 0.50), ("HIGH_RISK_ENTRY", 0.30), ("NONE", 0.20)],
        "NEUTRAL":    [("CONVICTION_HOLD", 0.40), ("NONE", 0.40), ("HIGH_RISK_ENTRY", 0.20)],
        "AGGRESSIVE": [("HIGH_RISK_ENTRY", 0.45), ("CONVICTION_HOLD", 0.35), ("NONE", 0.20)],
        "FEARFUL":    [("CONVICTION_HOLD", 0.50), ("PANIC_EXIT", 0.20), ("NONE", 0.30)],
    },
)

PROFILES: Dict[str, PersonalityProfile] = {
    "EmotionalAI":   EMOTIONAL_PROFILE,
    "StatisticalAI": STATISTICAL_PROFILE,
    "SwingAI":       SWING_PROFILE,
}

# Mood → risk_budget_scale mapping
# Multiplies the optimizer's effective budget so mood affects TOTAL PORTFOLIO SIZE
# (score multipliers are cancelled by min-max normalization — this field is not)
_MOOD_RISK_SCALE: Dict[str, float] = {
    "FEARFUL":    0.40,   # deploy only 40% of budget — hunker down
    "NEUTRAL":    0.70,   # standard partial conviction
    "CONFIDENT":  0.90,   # strong signal — near-full deployment
    "AGGRESSIVE": 1.10,   # slight overweight (above-budget)
}


# ── Engine ─────────────────────────────────────────────────────────────────────

class DramaEngine:
    """
    Derives AI mood and generates dramatic trading events.

    One instance per strategy.  Called once per session (after adjust_raw_scores).
    RNG is seeded per (strategy_name, session) so MORNING and AFTERNOON always
    produce independent, potentially different drama events.
    """

    def __init__(self, strategy_name: str):
        self.strategy_name = strategy_name
        self.profile = PROFILES.get(strategy_name, STATISTICAL_PROFILE)
        self._base_seed = abs(hash(strategy_name)) % (2 ** 32)
        # _rng is replaced per evaluate() call with a session-specific seed
        self._rng = np.random.default_rng(self._base_seed)

    # ── Public API ─────────────────────────────────────────────────────────────

    def evaluate(
        self,
        scores: List[Tuple[str, float]],
        session: str,
    ) -> DramaEvent:
        """
        Neutered for Micro-Capital test mode.
        Returns a neutral NONE event — no score multipliers, no risk budget scaling.
        """
        return DramaEvent(
            event="NONE",
            mood="NEUTRAL",
            multipliers={},
            reason="Neutered — Micro-Capital test mode",
            decision="No action",
            risk_budget_scale=1.0,
            session=session,
            strategy=self.strategy_name,
        )

    def apply(
        self,
        scores: List[Tuple[str, float]],
        event: DramaEvent,
    ) -> List[Tuple[str, float]]:
        """
        Apply event multipliers to raw scores.

        Multipliers != 1.0 are logged as [DiversityEngine] entries (one per ticker).
        Returns the adjusted (ticker, raw_score) list.
        """
        if event.event == "NONE":
            return scores

        adjusted: List[Tuple[str, float]] = []
        for ticker, raw in scores:
            mult = event.multipliers.get(ticker, 1.0)
            adj  = raw * mult
            if abs(mult - 1.0) > 1e-4:
                logger.debug(
                    f"[DiversityEngine]  "
                    f"ticker={ticker:<12}  "
                    f"base_score={raw:8.4f}  "
                    f"diversity_adjusted_score={adj:8.4f}  "
                    f"multiplier={mult:.4f}  "
                    f"event={event.event}  "
                    f"strategy={self.strategy_name}"
                )
            adjusted.append((ticker, adj))
        return adjusted

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _derive_mood(
        self, mean_r: float, var_r: float, top_r: float, spread: float
    ) -> str:
        p = self.profile
        if top_r < p.fear_threshold or spread < 8.0:
            return "FEARFUL"
        if var_r > p.aggr_variance:
            return "AGGRESSIVE"
        if mean_r > p.conf_mean and var_r > 25.0:
            return "CONFIDENT"
        return "NEUTRAL"

    def _sample_event(self, mood: str) -> str:
        table = self.profile.event_table.get(mood, [("NONE", 1.0)])
        events, probs = zip(*table)
        idx = int(self._rng.choice(len(events), p=list(probs)))
        return events[idx]

    def _build_multipliers(
        self, event: str, scores: List[Tuple[str, float]]
    ) -> Dict[str, float]:
        sorted_scores = sorted(scores, key=lambda x: x[1], reverse=True)
        n = len(sorted_scores)
        mults: Dict[str, float] = {t: 1.0 for t, _ in scores}

        if event == "HIGH_RISK_ENTRY":
            top_ticker = sorted_scores[0][0]
            mults[top_ticker] = float(self._rng.uniform(1.15, 1.25))

        elif event == "REVENGE_TRADE":
            cutoff = max(1, n // 4)
            for ticker, _ in sorted_scores[-cutoff:]:
                mults[ticker] = float(self._rng.uniform(1.10, 1.20))

        elif event == "PANIC_EXIT":
            panic = float(self._rng.uniform(0.65, 0.80))
            mults = {t: panic for t, _ in scores}

        elif event == "CONVICTION_HOLD":
            for ticker, _ in sorted_scores[:min(3, n)]:
                mults[ticker] = float(self._rng.uniform(1.04, 1.08))

        return mults

    def _narrative(
        self, event: str, mood: str, mean_r: float, var_r: float, session: str
    ) -> Tuple[str, str]:
        table: Dict[Tuple[str, str], Tuple[str, str]] = {
            ("CONFIDENT",  "HIGH_RISK_ENTRY"): (
                f"Clear score edge (mean={mean_r:.2f}, var={var_r:.1f})",
                "Concentrated entry — going all-in on top signal",
            ),
            ("CONFIDENT",  "CONVICTION_HOLD"): (
                f"Consistent alpha (mean={mean_r:.2f})",
                "Hold top positions — no reason to deviate",
            ),
            ("AGGRESSIVE", "HIGH_RISK_ENTRY"): (
                f"Extreme score divergence (var={var_r:.1f}) — top pick dominates",
                "Aggressive entry — doubling down on strongest momentum",
            ),
            ("AGGRESSIVE", "REVENGE_TRADE"): (
                "Underdog tickers show contrarian opportunity",
                "Contrarian play — boosting bottom-quartile positions",
            ),
            ("FEARFUL",    "PANIC_EXIT"): (
                f"Low score confidence ({session} session — uncertain market)",
                "Defensive mode — scaling back all exposure",
            ),
            ("FEARFUL",    "CONVICTION_HOLD"): (
                "Fearful market but top signal holds structural edge",
                "Stay defensive except top conviction pick",
            ),
            ("NEUTRAL",    "CONVICTION_HOLD"): (
                "Balanced market — no extremes detected",
                "Steady-state allocation, mild top-3 boost",
            ),
            ("NEUTRAL",    "HIGH_RISK_ENTRY"): (
                f"Moderate edge in {session}",
                "Mild top-pick amplification",
            ),
        }
        return table.get(
            (mood, event),
            (f"session={session} mood={mood}", f"{event} applied"),
        )
