"""
KISBroker — Korea Investment & Securities (한국투자증권) OpenAPI adapter.

API docs: https://apiportal.koreainvestment.com

Authentication:
  - OAuth2 access token (expires every 24h, auto-refreshed here)
  - App Key + App Secret from KIS developer portal
  - Account number: "XXXXXXXXXX-01" format

Market coverage:
  - KRX stocks (KOSPI, KOSDAQ) — KRX 6-digit ticker codes
  - US stocks via KIS International (optional)

Order types supported:
  - 00: LIMIT order
  - 01: MARKET order (used as default here)

IMPORTANT:
  This is a PRODUCTION STUB.
  All methods raise NotImplementedError or return safe defaults.
  Implement by installing:
    pip install requests
  And filling in the API call bodies below.

  The interface matches BrokerClient exactly — no changes to ExecutionEngine needed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from src.core.execution.brokers.base_broker import BrokerClient, BrokerFill, BrokerOrderStatus
from src.utils.logger import logger


class KISBroker:
    """
    Korea Investment & Securities OpenAPI broker adapter.

    Usage (when API credentials are available):
        broker = KISBroker(
            app_key    = "PSxxxxxxxxxxxxxxxx",
            app_secret = "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
            account_no = "50078725-01",
            is_paper   = True,    # True = KIS virtual trading environment
        )
        fill = broker.submit_order("005930", "BUY", shares=10, price=71200)

    KIS OpenAPI endpoints:
      Auth:   POST /oauth2/tokenP
      Order:  POST /uapi/domestic-stock/v1/trading/order-cash
      Status: GET  /uapi/domestic-stock/v1/trading/inquire-order
      Balance: GET /uapi/domestic-stock/v1/trading/inquire-psbl-order
    """

    is_live = True

    # ── KIS API base URLs ────────────────────────────────────────────────────
    _BASE_URL_REAL  = "https://openapi.koreainvestment.com:9443"
    _BASE_URL_PAPER = "https://openapivts.koreainvestment.com:29443"

    # ── KIS TR IDs ────────────────────────────────────────────────────────────
    _TR_BUY_KRX   = "TTTC0802U"   # 국내주식 현금 매수 주문
    _TR_SELL_KRX  = "TTTC0801U"   # 국내주식 현금 매도 주문
    _TR_BALANCE   = "TTTC8434R"   # 주식잔고조회

    def __init__(
        self,
        app_key:    str,
        app_secret: str,
        account_no: str,
        is_paper:   bool = True,    # True = use virtual trading environment
    ):
        self._app_key    = app_key
        self._app_secret = app_secret
        self._account_no = account_no
        self._is_paper   = is_paper
        self._base_url   = self._BASE_URL_PAPER if is_paper else self._BASE_URL_REAL
        self._access_token: Optional[str] = None
        self._token_expires: Optional[str] = None

        logger.info(
            f"[KISBroker] Initialized — "
            f"account={account_no} | "
            f"mode={'PAPER' if is_paper else 'LIVE'}"
        )

    @property
    def name(self) -> str:
        mode = "Paper" if self._is_paper else "Live"
        return f"KIS-{mode}"

    def submit_order(
        self,
        ticker:     str,
        side:       str,
        shares:     float,
        price:      float,
        order_type: str = "MARKET",
    ) -> BrokerFill:
        """
        Submit a domestic stock order via KIS OpenAPI.

        KIS order flow:
          1. Ensure valid access token
          2. Build order body (PDNO=ticker, ORD_QTY=shares, ORD_UNPR=price)
          3. POST to /uapi/domestic-stock/v1/trading/order-cash
          4. Parse response: KRX_FWDG_ORD_ORGNO + ODNO = broker order ID
          5. Return BrokerFill

        TODO: implement with `import requests`
        """
        self._ensure_token()
        order_id = f"KIS-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"

        logger.warning(
            f"[KISBroker] submit_order NOT YET IMPLEMENTED — "
            f"{side} {ticker} ×{shares:.0f} @ {price:,.0f}. "
            f"Returning REJECTED stub. Install API credentials to enable."
        )

        return BrokerFill(
            broker_order_id  = order_id,
            status           = BrokerOrderStatus.REJECTED,
            filled_price     = 0.0,
            filled_shares    = 0.0,
            filled_value     = 0.0,
            fill_time        = datetime.now().isoformat(timespec="milliseconds"),
            rejection_reason = "KISBroker.submit_order not implemented — add API credentials",
        )

    def cancel_order(self, broker_order_id: str) -> bool:
        """
        Cancel via KIS: POST /uapi/domestic-stock/v1/trading/order-rvsecncl
        TODO: implement
        """
        logger.warning(f"[KISBroker] cancel_order not implemented: {broker_order_id}")
        return False

    def get_fill_status(self, broker_order_id: str) -> BrokerOrderStatus:
        """
        Poll via KIS: GET /uapi/domestic-stock/v1/trading/inquire-order
        TODO: implement
        """
        return BrokerOrderStatus.UNKNOWN

    def get_account_balance(self) -> float:
        """
        Query via KIS: GET /uapi/domestic-stock/v1/trading/inquire-psbl-order
        TODO: implement — returns available cash (ord_psbl_cash)
        """
        logger.warning("[KISBroker] get_account_balance not implemented")
        return 0.0

    def get_positions(self) -> dict:
        """
        Query via KIS: GET /uapi/domestic-stock/v1/trading/inquire-balance
        TODO: implement — returns {ticker: shares} for all held stocks
        """
        logger.warning("[KISBroker] get_positions not implemented")
        return {}

    # ── Auth helpers ──────────────────────────────────────────────────────────

    def _ensure_token(self) -> None:
        """
        Obtain or refresh OAuth2 access token.

        KIS token endpoint:
          POST {base_url}/oauth2/tokenP
          Body: {"grant_type": "client_credentials",
                 "appkey": self._app_key,
                 "appsecret": self._app_secret}
          Response: {"access_token": "...", "access_token_token_expired": "..."}

        TODO: implement token refresh logic
        """
        if self._access_token:
            return
        logger.warning("[KISBroker] _ensure_token not implemented — no auth token")

    def _build_headers(self, tr_id: str) -> dict:
        """KIS requires specific headers on every request."""
        return {
            "Content-Type":  "application/json; charset=utf-8",
            "authorization": f"Bearer {self._access_token or ''}",
            "appkey":        self._app_key,
            "appsecret":     self._app_secret,
            "tr_id":         tr_id,
            "custtype":      "P",   # P = individual, B = corporate
        }

    def __repr__(self) -> str:
        return (
            f"KISBroker(account={self._account_no} | "
            f"mode={'PAPER' if self._is_paper else 'LIVE'} | "
            f"auth={'OK' if self._access_token else 'NOT_AUTH'})"
        )
