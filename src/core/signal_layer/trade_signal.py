"""
TradeSignal — the standardized output of every AI agent.

This is Layer 2 output. It is NOT an order. It is NOT an execution.
It is a scored recommendation that flows into the Portfolio Engine (Layer 3).

Required by the architecture:
    {
        ai_name          — who made this signal
        ticker           — what stock
        action           — BUY / SELL / HOLD
        confidence       — overall conviction [0, 1]
        reasoning        — why (analytical)
        sentiment_score  — sentiment component [0, 100]
        technical_score  — technical component [0, 100]
        risk_score       — risk assessment [0, 100] (LOWER = riskier)
    }

The three scores enable the Portfolio Engine's conflict resolver to compare
AIs on a common basis even when they disagree.

Design rules:
  - AI agents produce TradeSignal, not execution orders.
  - TradeSignal never calls broker APIs.
  - TradeSignal never modifies portfolio state.
  - TradeSignal is immutable after creation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class SignalAction(str, Enum):
    BUY  = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class SignalStrength(str, Enum):
    STRONG  = "STRONG"   # confidence ≥ 0.75
    MEDIUM  = "MEDIUM"   # confidence ≥ 0.50
    WEAK    = "WEAK"     # confidence < 0.50


@dataclass(frozen=True)
class TradeSignal:
    """
    Standardized AI trading signal — immutable after creation.

    Produced by: EmotionalAI, StatisticalAI, SwingAI
    Consumed by: Portfolio Engine (Layer 3) → conflict resolution → capital allocation

    The three scores (sentiment, technical, risk) are normalized to [0, 100]:
      sentiment_score:  how strong the sentiment/macro case is (0=weak, 100=strong)
      technical_score:  how strong the technical setup is (0=no signal, 100=clear signal)
      risk_score:       how SAFE this trade is (0=very risky, 100=very safe)
                        → HIGH risk_score means LOW risk (safer trade)

    Example:
        EmotionalAI produces:
            TradeSignal(
                ai_name="EmotionalAI", ticker="005930", action=BUY,
                sentiment_score=87.0, technical_score=42.0, risk_score=55.0,
                confidence=0.78,
                reasoning="US semiconductor sentiment surge overnight",
                dialogue="미국 반도체 분위기가 폭발했다. 오늘 반드시 올라.",
            )
    """

    # ── Core fields (REQUIRED) ────────────────────────────────────────────────
    ai_name:         str
    ticker:          str
    action:          SignalAction
    confidence:      float              # overall conviction [0.0, 1.0]

    # ── Score breakdown (REQUIRED) ───────────────────────────────────────────
    sentiment_score:  float             # sentiment/macro component [0, 100]
    technical_score:  float             # technical/price component [0, 100]
    risk_score:       float             # safety score [0=risky, 100=safe]

    # ── Narrative (REQUIRED for Drama Layer) ─────────────────────────────────
    reasoning:        str               # analytical one-liner (English)
    dialogue:         str               # character voice line (Korean/English)

    # ── Optional context ──────────────────────────────────────────────────────
    session:          str  = "MORNING"
    sector:           str  = ""
    company_name:     str  = ""
    drama_event:      str  = "NONE"
    drama_mood:       str  = "NEUTRAL"
    data_source:      str  = "MOCK"     # "REAL" | "MOCK" | "DELAYED"
    data_quality:     str  = "FULL"     # "FULL" | "PARTIAL" | "MINIMAL"

    # ── Derived (computed post-init) ──────────────────────────────────────────
    composite_score:  float = field(default=0.0)
    strength:         SignalStrength = field(default=SignalStrength.MEDIUM)

    def __post_init__(self) -> None:
        # Validate ranges
        object.__setattr__(self, "confidence",
                           float(max(0.0, min(1.0, self.confidence))))
        object.__setattr__(self, "sentiment_score",
                           float(max(0.0, min(100.0, self.sentiment_score))))
        object.__setattr__(self, "technical_score",
                           float(max(0.0, min(100.0, self.technical_score))))
        object.__setattr__(self, "risk_score",
                           float(max(0.0, min(100.0, self.risk_score))))

        # Compute composite score (weighted avg of three dimensions)
        composite = (
            self.sentiment_score  * 0.35 +
            self.technical_score  * 0.40 +
            self.risk_score       * 0.25
        )
        object.__setattr__(self, "composite_score", round(composite, 3))

        # Classify strength
        if self.confidence >= 0.75:
            strength = SignalStrength.STRONG
        elif self.confidence >= 0.50:
            strength = SignalStrength.MEDIUM
        else:
            strength = SignalStrength.WEAK
        object.__setattr__(self, "strength", strength)

    # ── Comparison helpers (for conflict resolution) ──────────────────────────

    def agrees_with(self, other: "TradeSignal") -> bool:
        """True if both signals have the same action direction."""
        return self.action == other.action

    def conflicts_with(self, other: "TradeSignal") -> bool:
        """
        True if signals point in opposite directions on the same ticker.
        e.g. one BUY and one SELL on 005930.
        """
        if self.ticker != other.ticker:
            return False
        opposing = {(SignalAction.BUY, SignalAction.SELL),
                    (SignalAction.SELL, SignalAction.BUY)}
        return (self.action, other.action) in opposing

    def spread_vs(self, other: "TradeSignal") -> float:
        """Composite score difference vs another signal on the same ticker."""
        return abs(self.composite_score - other.composite_score)

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "ai_name":          self.ai_name,
            "ticker":           self.ticker,
            "company":          self.company_name,
            "action":           self.action.value,
            "confidence":       round(self.confidence, 3),
            "strength":         self.strength.value,
            "sentiment_score":  round(self.sentiment_score, 2),
            "technical_score":  round(self.technical_score, 2),
            "risk_score":       round(self.risk_score, 2),
            "composite_score":  round(self.composite_score, 2),
            "reasoning":        self.reasoning,
            "dialogue":         self.dialogue,
            "session":          self.session,
            "sector":           self.sector,
            "drama_event":      self.drama_event,
            "drama_mood":       self.drama_mood,
            "data_source":      self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"TradeSignal({self.ai_name} | {self.action.value} {self.ticker} "
            f"| sent={self.sentiment_score:.0f} tech={self.technical_score:.0f} "
            f"risk={self.risk_score:.0f} | conf={self.confidence:.2f} "
            f"[{self.strength.value}])"
        )
