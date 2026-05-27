"""
Drama Layer (Layer 5) — standardized AI decision logs for content creation.

Every significant event produces an AIDecisionLog.
DramaBroadcaster routes them to console, JSONL, and content pipeline.

Public API:
    from src.core.drama import (
        AIDecisionLog, LogEventType,
        DramaBroadcaster,
        ReasoningGenerator, reasoning_generator,
        make_signal_log, make_conflict_log, make_trade_log, make_recovery_log,
    )
"""

from src.core.drama.ai_decision_log import (
    AIDecisionLog, LogEventType,
    make_signal_log, make_conflict_log, make_trade_log, make_recovery_log,
)
from src.core.drama.drama_broadcaster import DramaBroadcaster
from src.core.drama.reasoning_generator import ReasoningGenerator, reasoning_generator

__all__ = [
    "AIDecisionLog", "LogEventType",
    "DramaBroadcaster",
    "ReasoningGenerator", "reasoning_generator",
    "make_signal_log", "make_conflict_log", "make_trade_log", "make_recovery_log",
]
