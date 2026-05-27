"""
Execution Layer — Trade Execution Engine, Portfolio Engine, Order Manager, Risk Manager.

CRITICAL ARCHITECTURE RULES:
  1. AI agents are NOT allowed to directly modify PortfolioEngine state.
  2. ALL trades must pass through ExecutionEngine.
  3. PortfolioEngine is the single source of truth per AI trader.
  4. Every order flows: AIDecision → RiskManager → OrderManager → ExecutionEngine → PortfolioEngine.

Public API:
  from src.core.execution import (
      AIDecision,
      PortfolioEngine, Position, TradeRecord,
      Order, OrderStatus, OrderSide, OrderManager,
      RiskManager, RiskCheckResult,
      ExecutionEngine, ExecutionResult,
      TradeLogger,
  )
"""

from src.core.execution.ai_decision import AIDecision
from src.core.execution.portfolio_engine import PortfolioEngine, Position, TradeRecord
from src.core.execution.order_manager import Order, OrderStatus, OrderSide, OrderManager
from src.core.execution.risk_manager import RiskManager, RiskCheckResult
from src.core.execution.execution_engine import ExecutionEngine, ExecutionResult
from src.core.execution.trade_logger import TradeLogger

__all__ = [
    "AIDecision",
    "PortfolioEngine", "Position", "TradeRecord",
    "Order", "OrderStatus", "OrderSide", "OrderManager",
    "RiskManager", "RiskCheckResult",
    "ExecutionEngine", "ExecutionResult",
    "TradeLogger",
]
