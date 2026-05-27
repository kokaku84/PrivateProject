"""
Order dataclass and BrokerAPI — the formal trade execution contract.

Order:   Immutable trade instruction passed from PortfolioManager to ExecutionEngine.
BrokerAPI: Stateless dummy broker that accepts an Order and returns a fill receipt.

In production, BrokerAPI.submit_order() would be replaced by a real brokerage
API call (KIS, Kiwoom, etc.).  The dummy implementation simulates an instant fill
at the given price with no slippage.
"""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from typing import Literal


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Order:
    """
    A formal trade instruction.

    Passed from PortfolioManager.calculate_delta() through ExecutionEngine
    to BrokerAPI.submit_order().  Immutable once created.

    Fields:
        ticker      — KRX 6-digit code (e.g. "005930")
        action      — "BUY" or "SELL"
        qty         — Number of shares (integer quantity)
        order_type  — "MARKET" (immediate fill) or "LIMIT" (price-gated)
        ai_owner    — Name of the AI trader placing the order
        price       — Reference price used for value estimation (not guaranteed)
        order_id    — Auto-generated unique identifier
        created_at  — Timestamp of order creation
    """
    ticker:     str
    action:     Literal["BUY", "SELL"]
    qty:        int
    order_type: Literal["MARKET", "LIMIT"] = "MARKET"
    ai_owner:   str = "SYSTEM"
    price:      float = 0.0
    order_id:   str   = field(default_factory=lambda: str(uuid.uuid4())[:8])
    created_at: str   = field(default_factory=lambda: datetime.datetime.now().isoformat(timespec="seconds"))

    @property
    def estimated_value(self) -> float:
        """Estimated trade value = qty × price."""
        return self.qty * self.price

    def __str__(self) -> str:
        return (
            f"Order({self.order_id} | {self.action} {self.ticker} "
            f"×{self.qty}sh @ {self.price:,.0f} | {self.order_type} | owner={self.ai_owner})"
        )


# ---------------------------------------------------------------------------
# FillReceipt
# ---------------------------------------------------------------------------

@dataclass
class FillReceipt:
    """
    Confirmation returned by BrokerAPI after order submission.

    status:         "FILLED" | "PARTIAL" | "REJECTED"
    filled_qty:     actual shares filled (may be < order.qty if PARTIAL)
    filled_price:   actual execution price (may differ from order.price for MARKET)
    filled_value:   filled_qty × filled_price
    reject_reason:  populated only when status == "REJECTED"
    """
    order:        Order
    status:       Literal["FILLED", "PARTIAL", "REJECTED"]
    filled_qty:   int   = 0
    filled_price: float = 0.0
    reject_reason: str  = ""

    @property
    def filled_value(self) -> float:
        return self.filled_qty * self.filled_price

    def __str__(self) -> str:
        if self.status == "REJECTED":
            return f"FillReceipt(REJECTED | {self.order.ticker} — {self.reject_reason})"
        return (
            f"FillReceipt({self.status} | {self.order.action} {self.order.ticker} "
            f"×{self.filled_qty}sh @ {self.filled_price:,.0f})"
        )


# ---------------------------------------------------------------------------
# BrokerAPI
# ---------------------------------------------------------------------------

class BrokerAPI:
    """
    Stateless dummy broker adapter.

    submit_order(order) accepts an Order and returns a FillReceipt.

    In live trading, override this class and implement submit_order() to call
    the real brokerage REST API.  The PortfolioManager and ExecutionEngine
    depend only on the FillReceipt interface, not on this implementation.
    """

    name    = "BrokerAPI (dummy)"
    is_live = False

    def submit_order(self, order: Order) -> FillReceipt:
        """
        Simulate an instant full fill at the order's reference price.

        Validation:
          - qty must be > 0
          - price must be > 0
          - ticker must be a 6-digit KRX code

        Returns REJECTED receipt for any invalid order.
        """
        import re
        if order.qty <= 0:
            return FillReceipt(order=order, status="REJECTED",
                               reject_reason=f"qty={order.qty} must be > 0")
        if order.price <= 0:
            return FillReceipt(order=order, status="REJECTED",
                               reject_reason=f"price={order.price} must be > 0")
        if not re.match(r"^\d{6}$", order.ticker):
            return FillReceipt(order=order, status="REJECTED",
                               reject_reason=f"[Universe Guard] {order.ticker!r} is not a KRX ticker")

        # Instant full fill at reference price
        return FillReceipt(
            order        = order,
            status       = "FILLED",
            filled_qty   = order.qty,
            filled_price = order.price,
        )

    def __repr__(self) -> str:
        return f"BrokerAPI(name={self.name!r}, is_live={self.is_live})"
