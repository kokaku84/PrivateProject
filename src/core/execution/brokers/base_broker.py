"""
BrokerClient — the abstract interface every broker adapter must implement.

ExecutionEngine depends ONLY on this interface.
This is the Layer 4 boundary: everything above is broker-agnostic.

To add a new broker:
  1. Create src/core/execution/brokers/my_broker.py
  2. Implement the BrokerClient protocol (all 5 methods)
  3. Inject into ExecutionEngine: ExecutionEngine(..., broker=MyBroker(...))

No other code changes are needed.

BrokerFill is the canonical record of what actually happened at the broker.
It is returned by submit_order() and stored in OrderManager.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol, runtime_checkable


class BrokerOrderStatus(str, Enum):
    PENDING   = "PENDING"      # submitted, awaiting fill
    FILLED    = "FILLED"       # fully executed
    PARTIAL   = "PARTIAL"      # partially filled
    REJECTED  = "REJECTED"     # broker rejected
    CANCELLED = "CANCELLED"    # cancelled before fill
    UNKNOWN   = "UNKNOWN"      # status not available


@dataclass
class BrokerFill:
    """
    Record of a broker execution — what actually happened.

    Returned by BrokerClient.submit_order() after execution.
    Used by OrderManager.fill_order() to record the actual fill.
    """
    broker_order_id:  str                    # broker's own order reference
    status:           BrokerOrderStatus
    filled_price:     float                  # actual execution price (0.0 if not filled)
    filled_shares:    float                  # actual shares executed (0.0 if not filled)
    filled_value:     float                  # filled_price × filled_shares
    fill_time:        str                    # ISO timestamp of fill
    rejection_reason: str = ""              # non-empty if REJECTED
    commission:       float = 0.0           # brokerage commission/fee
    raw_response:     dict  = None           # raw API response (for debugging)

    @property
    def is_filled(self) -> bool:
        return self.status in (BrokerOrderStatus.FILLED, BrokerOrderStatus.PARTIAL)

    @property
    def slippage_pct(self) -> float:
        """Computed externally when request_price is known."""
        return 0.0


@runtime_checkable
class BrokerClient(Protocol):
    """
    Broker adapter interface — all implementations must satisfy this protocol.

    Methods:
        submit_order(ticker, side, shares, price, order_type) → BrokerFill
        cancel_order(broker_order_id) → bool
        get_fill_status(broker_order_id) → BrokerOrderStatus
        get_account_balance() → float
        get_positions() → dict[str, float]

    side: "BUY" or "SELL"
    order_type: "MARKET" or "LIMIT"
    price: used only for LIMIT orders; ignored for MARKET orders
    """

    @property
    def name(self) -> str:
        """Human-readable broker name (e.g. 'KIS', 'Kiwoom', 'Paper')."""
        ...

    @property
    def is_live(self) -> bool:
        """True = real money broker. False = paper/simulation."""
        ...

    def submit_order(
        self,
        ticker:     str,
        side:       str,           # "BUY" | "SELL"
        shares:     float,
        price:      float,         # reference price (for LIMIT or slippage calc)
        order_type: str = "MARKET",
    ) -> BrokerFill:
        """
        Submit an order to the broker and return the fill result.

        For paper brokers: returns an immediate simulated fill.
        For real brokers: submits and polls until filled (or timeout).
        """
        ...

    def cancel_order(self, broker_order_id: str) -> bool:
        """
        Cancel a pending order. Returns True if successfully cancelled.
        Returns False if order is already filled or not found.
        """
        ...

    def get_fill_status(self, broker_order_id: str) -> BrokerOrderStatus:
        """Poll the broker for the current status of a submitted order."""
        ...

    def get_account_balance(self) -> float:
        """Return available cash balance in the account."""
        ...

    def get_positions(self) -> dict:
        """
        Return all current open positions.
        Format: {ticker: shares_held}
        """
        ...
