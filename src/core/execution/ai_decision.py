"""
AIDecision — the standard contract between AI agents and the Execution Layer.

Every AI agent produces AIDecision objects.
These are the ONLY interface that crosses the AI ↔ Execution boundary.

AI agents are NOT allowed to call PortfolioEngine or OrderManager directly.
They produce AIDecision objects; the ExecutionEngine handles everything else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AIDecision:
    """
    Standard AI trading decision — one per ticker per session.

    Produced by: TradingScheduler (converts portfolio_df rows + Signal metadata)
    Consumed by: ExecutionEngine → RiskManager → OrderManager → PortfolioEngine

    Example:
        AIDecision(
            ai_name="EmotionalAI",
            action="BUY",
            ticker="005930",
            price=71200.0,
            shares=50.0,
            allocated_amount=3_560_000.0,
            confidence=0.78,
            session="MORNING",
            reason="US semiconductor sentiment surge overnight",
            dialogue="미국 반도체 분위기가 폭발했다. 오늘 반드시 올라.",
        )
    """

    # ── Who + What ────────────────────────────────────────────────────────────
    ai_name:          str          # "EmotionalAI" | "StatisticalAI" | "SwingAI"
    action:           str          # "BUY" | "SELL" | "HOLD"
    ticker:           str          # KRX 6-digit or US ticker symbol
    price:            float        # reference price at decision time (KRW or USD)
    shares:           float        # number of shares / units to trade
    allocated_amount: float        # total capital to deploy (price × shares)
    confidence:       float        # AI conviction [0.0, 1.0]
    session:          str          # "MORNING" | "AFTERNOON"

    # ── Why (Explainability + Narrative) ─────────────────────────────────────
    reason:           str          # one-line analytical justification
    dialogue:         str          # character voice line (Korean / English)

    # ── Signal provenance ─────────────────────────────────────────────────────
    score:            float = 0.0  # aggregated score from signal pipeline (0–100)
    drama_event:      str = "NONE" # drama event that influenced this decision
    drama_mood:       str = "NEUTRAL"
    sector:           str = ""     # KR sector label (e.g. "SEMICONDUCTOR")
    company_name:     str = ""     # human-readable name (e.g. "Samsung Electronics")

    def to_dict(self) -> dict:
        return {
            "ai_name":          self.ai_name,
            "action":           self.action,
            "symbol":           self.ticker,
            "price":            round(self.price, 2),
            "size":             round(self.shares, 4),
            "allocated_amount": round(self.allocated_amount, 2),
            "confidence":       round(self.confidence, 3),
            "session":          self.session,
            "reason":           self.reason,
            "dialogue":         self.dialogue,
            "score":            round(self.score, 2),
            "drama_event":      self.drama_event,
            "drama_mood":       self.drama_mood,
            "sector":           self.sector,
            "company":          self.company_name,
        }

    def __repr__(self) -> str:
        return (
            f"AIDecision({self.ai_name} | {self.action} {self.ticker} "
            f"×{self.shares:.1f}sh @ {self.price:,.0f} "
            f"| conf={self.confidence:.2f} | score={self.score:.1f})"
        )
