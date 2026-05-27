"""
KiwoomBroker — Kiwoom Securities OpenAPI+ adapter stub.

Kiwoom OpenAPI+ uses a Windows COM interface (pywin32).
This stub defines the interface without requiring pywin32 to be installed.

Requirements for production use:
  - Windows OS (COM interface is Windows-only)
  - pip install pywin32
  - Kiwoom OpenAPI+ installed and logged in
  - KhOpenAPI.ocx registered

COM interaction pattern:
  from PyQt5.QAxContainer import QAxWidget
  kiwoom = QAxWidget("KHOPENAPI.KHOpenAPICtrl.1")
  kiwoom.dynamicCall("CommConnect()")
  # ... event loop ...

This stub is safe to import on any OS — it just logs warnings.
"""

from __future__ import annotations

from datetime import datetime

from src.core.execution.brokers.base_broker import BrokerFill, BrokerOrderStatus
from src.utils.logger import logger


class KiwoomBroker:
    """
    Kiwoom OpenAPI+ broker adapter.

    Kiwoom uses a Windows COM / Qt event loop — orders are asynchronous.
    This stub shows the interface; production implementation requires pywin32 + Qt.

    KiwoomBroker flow:
      1. CommConnect() — login via Kiwoom app
      2. SendOrder() — submit order, get screen no
      3. OnReceiveTrData event → parse fill result
      4. Return BrokerFill

    Key Kiwoom functions:
      CommConnect()
      SendOrder(rqname, screen_no, acc_no, order_type, code, quantity, price, hoga_type, org_order_no)
      GetCommData(tr_code, rqname, index, field_name)
    """

    name    = "Kiwoom"
    is_live = True

    def __init__(self, account_no: str, is_paper: bool = True):
        self._account_no = account_no
        self._is_paper   = is_paper
        self._connected  = False
        logger.info(
            f"[KiwoomBroker] Initialized (stub) — "
            f"account={account_no} mode={'PAPER' if is_paper else 'LIVE'}"
        )

    def submit_order(
        self,
        ticker: str,
        side: str,
        shares: float,
        price: float,
        order_type: str = "MARKET",
    ) -> BrokerFill:
        """
        Kiwoom order via SendOrder().

        order_type_code: 1=BUY, 2=SELL, 3=BUY_CANCEL, 4=SELL_CANCEL
        hoga_type: "00"=LIMIT, "03"=MARKET

        TODO: implement with pywin32 COM interface
        """
        logger.warning(
            f"[KiwoomBroker] submit_order NOT IMPLEMENTED — "
            f"{side} {ticker} ×{shares:.0f}. Requires pywin32 + Windows."
        )
        return BrokerFill(
            broker_order_id  = f"KW-{datetime.now().strftime('%H%M%S%f')}",
            status           = BrokerOrderStatus.REJECTED,
            filled_price     = 0.0,
            filled_shares    = 0.0,
            filled_value     = 0.0,
            fill_time        = datetime.now().isoformat(timespec="milliseconds"),
            rejection_reason = "KiwoomBroker not implemented — requires pywin32 + Windows",
        )

    def cancel_order(self, broker_order_id: str) -> bool:
        logger.warning("[KiwoomBroker] cancel_order not implemented")
        return False

    def get_fill_status(self, broker_order_id: str) -> BrokerOrderStatus:
        return BrokerOrderStatus.UNKNOWN

    def get_account_balance(self) -> float:
        logger.warning("[KiwoomBroker] get_account_balance not implemented")
        return 0.0

    def get_positions(self) -> dict:
        logger.warning("[KiwoomBroker] get_positions not implemented")
        return {}

    def __repr__(self) -> str:
        return f"KiwoomBroker(account={self._account_no} | STUB)"
