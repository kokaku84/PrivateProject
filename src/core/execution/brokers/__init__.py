"""
Broker adapters — Layer 4 execution interface.

All brokers implement the BrokerClient protocol.
ExecutionEngine accepts any BrokerClient — swap without changing anything else.

Available brokers:
    PaperBroker   — in-memory simulation (default, no API needed)
    KISBroker     — Korea Investment & Securities OpenAPI
    KiwoomBroker  — Kiwoom OpenAPI+ (Python COM interface)
    AlpacaBroker  — Alpaca Markets (US stocks, paper + live)

Usage:
    from src.core.execution.brokers import PaperBroker, KISBroker

    # Default (simulation)
    broker = PaperBroker(initial_capital=35_000_000)

    # Real KIS API
    broker = KISBroker(app_key="...", app_secret="...", account_no="...")

    # Inject into ExecutionEngine
    engine = ExecutionEngine(order_manager, risk_manager, broker=broker)
"""

from src.core.execution.brokers.base_broker import BrokerClient, BrokerFill, BrokerOrderStatus
from src.core.execution.brokers.paper_broker import PaperBroker
from src.core.execution.brokers.kis_broker import KISBroker
from src.core.execution.brokers.kiwoom_broker import KiwoomBroker
from src.core.execution.brokers.alpaca_broker import AlpacaBroker

__all__ = [
    "BrokerClient", "BrokerFill", "BrokerOrderStatus",
    "PaperBroker",
    "KISBroker",
    "KiwoomBroker",
    "AlpacaBroker",
]
