"""
AlpacaBroker — Alpaca Markets adapter (US stocks).

Alpaca provides commission-free trading with a REST + WebSocket API.
Supports both paper trading and live trading with the same code.

Requirements:
  pip install alpaca-trade-api
  (or: pip install alpaca-py)

Paper trading base URL: https://paper-api.alpaca.markets
Live trading base URL:  https://api.alpaca.markets

Use case in this system:
  - US stock trading (NVDA, AAPL, etc.)
  - Testing execution layer with free paper account
  - Live US market exposure alongside KR market

Alpaca market hours: 9:30am - 4:00pm ET (Mon-Fri)
Extended hours: 4:00am - 8:00pm ET
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from src.core.execution.brokers.base_broker import BrokerFill, BrokerOrderStatus
from src.utils.logger import logger


class AlpacaBroker:
    """
    Alpaca Markets broker adapter.

    Usage (when alpaca-trade-api is installed):
        broker = AlpacaBroker(
            api_key    = "PKXXXXXXXXXXXXXXXX",
            api_secret = "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
            is_paper   = True,   # True = paper trading (free)
        )
        fill = broker.submit_order("NVDA", "BUY", shares=10, price=850.0)

    Alpaca REST endpoints:
      Orders:  POST /v2/orders
      Account: GET  /v2/account
      Positions: GET /v2/positions

    Alpaca order schema:
      {
        "symbol": "NVDA",
        "qty": "10",
        "side": "buy",
        "type": "market",
        "time_in_force": "day"
      }
    """

    is_live = True

    _BASE_URL_PAPER = "https://paper-api.alpaca.markets"
    _BASE_URL_LIVE  = "https://api.alpaca.markets"
    _DATA_URL       = "https://data.alpaca.markets"

    def __init__(
        self,
        api_key:    str,
        api_secret: str,
        is_paper:   bool = True,
    ):
        self._api_key    = api_key
        self._api_secret = api_secret
        self._is_paper   = is_paper
        self._base_url   = self._BASE_URL_PAPER if is_paper else self._BASE_URL_LIVE

        logger.info(
            f"[AlpacaBroker] Initialized (stub) — "
            f"mode={'PAPER' if is_paper else 'LIVE'}"
        )

    @property
    def name(self) -> str:
        return f"Alpaca-{'Paper' if self._is_paper else 'Live'}"

    def submit_order(
        self,
        ticker:     str,
        side:       str,
        shares:     float,
        price:      float,
        order_type: str = "MARKET",
    ) -> BrokerFill:
        """
        Submit via POST /v2/orders.

        TODO: implement with alpaca-trade-api or requests:
            import alpaca_trade_api as tradeapi
            api = tradeapi.REST(self._api_key, self._api_secret, self._base_url)
            order = api.submit_order(
                symbol=ticker,
                qty=int(shares),
                side=side.lower(),
                type="market",
                time_in_force="day"
            )
        """
        logger.warning(
            f"[AlpacaBroker] submit_order NOT IMPLEMENTED — "
            f"{side} {ticker} ×{shares:.1f}. "
            f"pip install alpaca-trade-api to enable."
        )
        return BrokerFill(
            broker_order_id  = f"ALPACA-{datetime.now().strftime('%H%M%S%f')}",
            status           = BrokerOrderStatus.REJECTED,
            filled_price     = 0.0,
            filled_shares    = 0.0,
            filled_value     = 0.0,
            fill_time        = datetime.now().isoformat(timespec="milliseconds"),
            rejection_reason = "AlpacaBroker not implemented — pip install alpaca-trade-api",
        )

    def cancel_order(self, broker_order_id: str) -> bool:
        """DELETE /v2/orders/{order_id}  — TODO: implement"""
        logger.warning(f"[AlpacaBroker] cancel_order not implemented: {broker_order_id}")
        return False

    def get_fill_status(self, broker_order_id: str) -> BrokerOrderStatus:
        """GET /v2/orders/{order_id}  — TODO: implement"""
        return BrokerOrderStatus.UNKNOWN

    def get_account_balance(self) -> float:
        """GET /v2/account → buying_power — TODO: implement"""
        logger.warning("[AlpacaBroker] get_account_balance not implemented")
        return 0.0

    def get_positions(self) -> dict:
        """GET /v2/positions → {symbol: qty} — TODO: implement"""
        logger.warning("[AlpacaBroker] get_positions not implemented")
        return {}

    def __repr__(self) -> str:
        return f"AlpacaBroker(mode={'PAPER' if self._is_paper else 'LIVE'} | STUB)"
