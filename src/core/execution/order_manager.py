"""
OrderManager — lifecycle management for all trade orders.

Responsibilities:
  - Create orders from AIDecision objects
  - Track order state transitions: PENDING → FILLED | REJECTED | CANCELLED
  - Maintain an immutable audit registry (orders are never deleted)
  - Provide session-level and lifetime order queries

Order lifecycle:
    create_order(decision)  →  Order(status=PENDING, order_id=uuid)
    fill_order(order_id, filled_price)  →  Order(status=FILLED)
    reject_order(order_id, reason)      →  Order(status=REJECTED)
    cancel_order(order_id)              →  Order(status=CANCELLED)

Thread-safe: all mutations use a threading.Lock.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional

from src.core.execution.ai_decision import AIDecision


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class OrderSide(str, Enum):
    BUY  = "BUY"
    SELL = "SELL"


class OrderStatus(str, Enum):
    PENDING   = "PENDING"
    FILLED    = "FILLED"
    PARTIAL   = "PARTIAL"
    REJECTED  = "REJECTED"
    CANCELLED = "CANCELLED"


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------

@dataclass
class Order:
    """
    Canonical order record — broker-agnostic.

    Immutable fields are set at creation.
    Mutable fields (filled_price, filled_at, status, rejection_reason)
    are updated by OrderManager lifecycle methods.
    """

    # ── Immutable (set at creation) ───────────────────────────────────────────
    order_id:         str
    ai_name:          str
    ticker:           str
    side:             OrderSide
    requested_price:  float          # price from AIDecision
    requested_shares: float
    requested_amount: float          # price × shares
    confidence:       float
    session:          str
    reason:           str
    dialogue:         str
    score:            float
    drama_event:      str
    submitted_at:     str            # ISO timestamp

    # ── Mutable (updated by lifecycle) ───────────────────────────────────────
    status:            OrderStatus = OrderStatus.PENDING
    filled_price:      float       = 0.0
    filled_shares:     float       = 0.0
    filled_at:         str         = ""
    rejection_reason:  str         = ""

    @property
    def is_filled(self) -> bool:
        return self.status == OrderStatus.FILLED

    @property
    def is_rejected(self) -> bool:
        return self.status == OrderStatus.REJECTED

    @property
    def fill_value(self) -> float:
        """Actual value of the executed trade."""
        return self.filled_shares * self.filled_price

    @property
    def slippage(self) -> float:
        """Difference between requested and filled price."""
        if self.filled_price <= 0 or self.requested_price <= 0:
            return 0.0
        return (self.filled_price - self.requested_price) / self.requested_price

    def to_dict(self) -> dict:
        return {
            "order_id":         self.order_id,
            "ai_name":          self.ai_name,
            "symbol":           self.ticker,
            "side":             self.side.value,
            "requested_price":  round(self.requested_price, 2),
            "requested_shares": round(self.requested_shares, 4),
            "requested_amount": round(self.requested_amount, 2),
            "filled_price":     round(self.filled_price, 2),
            "filled_shares":    round(self.filled_shares, 4),
            "fill_value":       round(self.fill_value, 2),
            "slippage_pct":     round(self.slippage * 100, 4),
            "confidence":       round(self.confidence, 3),
            "session":          self.session,
            "status":           self.status.value,
            "reason":           self.reason,
            "dialogue":         self.dialogue,
            "score":            round(self.score, 2),
            "drama_event":      self.drama_event,
            "submitted_at":     self.submitted_at,
            "filled_at":        self.filled_at,
            "rejection_reason": self.rejection_reason,
        }

    def __repr__(self) -> str:
        return (
            f"Order({self.order_id[:8]} | {self.ai_name} | "
            f"{self.side.value} {self.ticker} "
            f"×{self.requested_shares:.1f} @ {self.requested_price:,.0f} | "
            f"{self.status.value})"
        )


# ---------------------------------------------------------------------------
# OrderManager
# ---------------------------------------------------------------------------

class OrderManager:
    """
    Central order registry — tracks every order from creation to final state.

    One shared instance per system run. Multiple PortfolioEngines route through
    the same OrderManager, which gives a system-wide audit trail.

    All methods are thread-safe.
    """

    def __init__(self):
        self._lock:   threading.Lock        = threading.Lock()
        self._orders: Dict[str, Order]      = {}     # order_id → Order
        self._total_created:  int           = 0
        self._total_filled:   int           = 0
        self._total_rejected: int           = 0

    # ── Lifecycle methods ──────────────────────────────────────────────────────

    def create_order(self, decision: AIDecision) -> Order:
        """
        Create a new Order from an AIDecision.
        Returns Order with status=PENDING and a fresh UUID.

        Called by ExecutionEngine before routing to broker.
        """
        side = OrderSide.BUY if decision.action == "BUY" else OrderSide.SELL

        order = Order(
            order_id         = str(uuid.uuid4()),
            ai_name          = decision.ai_name,
            ticker           = decision.ticker,
            side             = side,
            requested_price  = decision.price,
            requested_shares = decision.shares,
            requested_amount = decision.allocated_amount,
            confidence       = decision.confidence,
            session          = decision.session,
            reason           = decision.reason,
            dialogue         = decision.dialogue,
            score            = decision.score,
            drama_event      = decision.drama_event,
            submitted_at     = datetime.now().isoformat(timespec="milliseconds"),
        )

        with self._lock:
            self._orders[order.order_id] = order
            self._total_created += 1

        return order

    def fill_order(self, order_id: str, filled_price: float, filled_shares: Optional[float] = None) -> Order:
        """
        Mark an order as FILLED with actual execution price and share count.
        filled_shares defaults to requested_shares (full fill).

        Called by ExecutionEngine after broker confirmation (or paper simulation).
        """
        with self._lock:
            order = self._get_or_raise(order_id)
            if order.status != OrderStatus.PENDING:
                raise ValueError(
                    f"Cannot fill order {order_id[:8]}: status is {order.status.value}"
                )
            order.status        = OrderStatus.FILLED
            order.filled_price  = filled_price
            order.filled_shares = filled_shares if filled_shares is not None else order.requested_shares
            order.filled_at     = datetime.now().isoformat(timespec="milliseconds")
            self._total_filled += 1

        return order

    def reject_order(self, order_id: str, reason: str) -> Order:
        """
        Mark an order as REJECTED with a human-readable reason.
        Called by RiskManager (pre-trade validation failure) or broker.
        """
        with self._lock:
            order = self._get_or_raise(order_id)
            if order.status != OrderStatus.PENDING:
                raise ValueError(
                    f"Cannot reject order {order_id[:8]}: status is {order.status.value}"
                )
            order.status           = OrderStatus.REJECTED
            order.rejection_reason = reason
            order.filled_at        = datetime.now().isoformat(timespec="milliseconds")
            self._total_rejected += 1

        return order

    def cancel_order(self, order_id: str) -> Order:
        """
        Cancel a PENDING order.
        Used when AI changes decision before execution, or kill switch fires.
        """
        with self._lock:
            order = self._get_or_raise(order_id)
            if order.status != OrderStatus.PENDING:
                raise ValueError(
                    f"Cannot cancel order {order_id[:8]}: status is {order.status.value}"
                )
            order.status   = OrderStatus.CANCELLED
            order.filled_at = datetime.now().isoformat(timespec="milliseconds")

        return order

    # ── Query interface ────────────────────────────────────────────────────────

    def get_order(self, order_id: str) -> Optional[Order]:
        """Return the Order for a given ID, or None."""
        return self._orders.get(order_id)

    def get_session_orders(
        self,
        session:  str,
        ai_name:  Optional[str] = None,
        status:   Optional[OrderStatus] = None,
    ) -> List[Order]:
        """
        Return all orders for a session, optionally filtered by AI and/or status.

        Example:
            # All filled orders from EmotionalAI in the morning session
            orders = mgr.get_session_orders("MORNING", ai_name="EmotionalAI",
                                            status=OrderStatus.FILLED)
        """
        with self._lock:
            result = [o for o in self._orders.values() if o.session == session]
            if ai_name:
                result = [o for o in result if o.ai_name == ai_name]
            if status:
                result = [o for o in result if o.status == status]
            return result

    def get_filled_orders(self, ai_name: Optional[str] = None) -> List[Order]:
        """Return all FILLED orders across all sessions."""
        with self._lock:
            orders = [o for o in self._orders.values() if o.is_filled]
            if ai_name:
                orders = [o for o in orders if o.ai_name == ai_name]
            return orders

    def get_pending_orders(self) -> List[Order]:
        """Return all currently PENDING orders."""
        with self._lock:
            return [o for o in self._orders.values() if o.status == OrderStatus.PENDING]

    def get_stats(self) -> dict:
        """Lifetime order statistics."""
        return {
            "total_created":  self._total_created,
            "total_filled":   self._total_filled,
            "total_rejected": self._total_rejected,
            "total_pending":  len(self.get_pending_orders()),
            "fill_rate":      (
                round(self._total_filled / self._total_created, 4)
                if self._total_created > 0 else 0.0
            ),
        }

    # ── Internal ───────────────────────────────────────────────────────────────

    def _get_or_raise(self, order_id: str) -> Order:
        """Get order by ID or raise KeyError — caller holds the lock."""
        order = self._orders.get(order_id)
        if order is None:
            raise KeyError(f"Order not found: {order_id}")
        return order

    def __repr__(self) -> str:
        return (
            f"OrderManager(created={self._total_created} | "
            f"filled={self._total_filled} | "
            f"rejected={self._total_rejected})"
        )
