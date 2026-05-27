"""
PaperBroker — in-memory paper trading simulation.

Default broker used when no real API credentials are configured.
Simulates immediate fills with configurable slippage.

Slippage model:
  BUY:  filled at requested_price × (1 + slippage_bps/10000)
  SELL: filled at requested_price × (1 - slippage_bps/10000)
  Plus random jitter of ±30% of the slippage amount for realism.

Thread-safe: fill log uses a lock.
"""

from __future__ import annotations

import random
import threading
import uuid
from datetime import datetime
from typing import Dict

from src.core.execution.brokers.base_broker import BrokerClient, BrokerFill, BrokerOrderStatus
from src.utils.logger import logger


class PaperBroker:
    """
    Paper trading broker — simulates fills with realistic slippage.
    No real money. No API calls. Safe for development and testing.

    Usage:
        broker = PaperBroker(initial_capital=100_000_000, slippage_bps=5.0)
        fill = broker.submit_order("005930", "BUY", shares=50, price=71200)
        print(fill.filled_price)   # 71235 (with slippage)
    """

    name    = "Paper"
    is_live = False

    def __init__(self, initial_capital: float = 100_000_000, slippage_bps: float = 5.0):
        self._cash          = initial_capital
        self._slippage_bps  = slippage_bps
        self._positions:    Dict[str, float] = {}
        self._fill_log:     list             = []
        self._lock          = threading.Lock()

        logger.info(
            f"[PaperBroker] Initialized — "
            f"capital={initial_capital:,.0f}  slippage={slippage_bps}bps"
        )

    def submit_order(
        self,
        ticker:     str,
        side:       str,
        shares:     float,
        price:      float,
        order_type: str = "MARKET",
    ) -> BrokerFill:
        if price <= 0 or shares <= 0:
            return BrokerFill(
                broker_order_id  = str(uuid.uuid4()),
                status           = BrokerOrderStatus.REJECTED,
                filled_price     = 0.0,
                filled_shares    = 0.0,
                filled_value     = 0.0,
                fill_time        = datetime.now().isoformat(timespec="milliseconds"),
                rejection_reason = f"Invalid price={price} or shares={shares}",
            )

        filled_price = self._simulate_fill_price(price, side)
        fill_value   = filled_price * shares
        now          = datetime.now().isoformat(timespec="milliseconds")
        order_id     = str(uuid.uuid4())

        with self._lock:
            if side == "BUY":
                if fill_value > self._cash:
                    return BrokerFill(
                        broker_order_id  = order_id,
                        status           = BrokerOrderStatus.REJECTED,
                        filled_price     = 0.0,
                        filled_shares    = 0.0,
                        filled_value     = 0.0,
                        fill_time        = now,
                        rejection_reason = (
                            f"Insufficient cash: need {fill_value:,.0f}, "
                            f"have {self._cash:,.0f}"
                        ),
                    )
                self._cash -= fill_value
                self._positions[ticker] = self._positions.get(ticker, 0.0) + shares

            else:  # SELL
                held = self._positions.get(ticker, 0.0)
                if shares > held + 1e-6:
                    return BrokerFill(
                        broker_order_id  = order_id,
                        status           = BrokerOrderStatus.REJECTED,
                        filled_price     = 0.0,
                        filled_shares    = 0.0,
                        filled_value     = 0.0,
                        fill_time        = now,
                        rejection_reason = f"Short sell not allowed. Held={held:.2f} < {shares:.2f}",
                    )
                self._cash += fill_value
                new_held = max(0.0, held - shares)
                if new_held < 1e-6:
                    del self._positions[ticker]
                else:
                    self._positions[ticker] = new_held

            fill = BrokerFill(
                broker_order_id = order_id,
                status          = BrokerOrderStatus.FILLED,
                filled_price    = filled_price,
                filled_shares   = shares,
                filled_value    = fill_value,
                fill_time       = now,
                commission      = fill_value * 0.00015,   # 0.015% commission (KIS-like)
            )
            self._fill_log.append(fill)

        logger.debug(
            f"[PaperBroker] {side} {ticker} ×{shares:.1f} @ {filled_price:,.0f} "
            f"(requested {price:,.0f})"
        )
        return fill

    def cancel_order(self, broker_order_id: str) -> bool:
        """Paper orders fill immediately — nothing to cancel."""
        return False

    def get_fill_status(self, broker_order_id: str) -> BrokerOrderStatus:
        with self._lock:
            for fill in self._fill_log:
                if fill.broker_order_id == broker_order_id:
                    return fill.status
        return BrokerOrderStatus.UNKNOWN

    def get_account_balance(self) -> float:
        return self._cash

    def get_positions(self) -> dict:
        with self._lock:
            return dict(self._positions)

    # ── Internal ───────────────────────────────────────────────────────────────

    def _simulate_fill_price(self, price: float, side: str) -> float:
        slippage = self._slippage_bps / 10_000.0
        jitter   = random.uniform(-slippage * 0.3, slippage * 0.3)
        if side == "BUY":
            return price * (1.0 + slippage + jitter)
        return price * (1.0 - slippage + jitter)

    def __repr__(self) -> str:
        return (
            f"PaperBroker(cash={self._cash:,.0f} | "
            f"positions={len(self._positions)} | "
            f"fills={len(self._fill_log)})"
        )
