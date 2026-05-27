"""
DramaBroadcaster — routes AIDecisionLogs to all output channels.

Every significant event generates an AIDecisionLog.
The DramaBroadcaster decides where each log goes:
  - Console (logger.info — visible in terminal)
  - JSONL file (data/drama_logs/ — for content pipeline)
  - In-memory queue (for WebSocket / live streaming)

This is the single output point for all drama content.
ContentEngine, YouTube scripts, TikTok hooks all read from this broadcaster.

Usage:
    broadcaster = DramaBroadcaster()
    broadcaster.emit(make_signal_log(...))
    broadcaster.emit(make_conflict_log(...))

    # After session:
    all_logs = broadcaster.get_session_logs("MORNING")
    conflicts = broadcaster.get_conflicts("MORNING")
    hooks = broadcaster.get_hooks("MORNING")  # TikTok/YouTube hooks
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from src.config import settings
from src.core.drama.ai_decision_log import AIDecisionLog, LogEventType
from src.utils.logger import logger


class DramaBroadcaster:
    """
    Central drama event router.

    One shared instance per run. Thread-safe for read access.
    Writes (emit) should happen from the scheduler thread only.
    """

    def __init__(self, log_dir: Optional[Path] = None):
        if log_dir is not None:
            self._log_dir = log_dir
        else:
            from src.utils.output_dir import DailyOutputDir
            # path() returns the path without creating the directory.
            # The drama folder is only created on actual write (lazy).
            self._log_dir = DailyOutputDir.path("drama")
        self._log_file = self._log_dir / f"drama_{settings.RUN_TIMESTAMP}.jsonl"

        # In-memory log store: session → list of AIDecisionLog
        self._logs: Dict[str, List[AIDecisionLog]] = defaultdict(list)

    # ── Primary interface ──────────────────────────────────────────────────────

    def emit(self, log: AIDecisionLog) -> None:
        """Neutered — no JSONL output, no ASCII art console clutter."""
        pass

    def emit_all(self, logs: List[AIDecisionLog]) -> None:
        """Emit multiple logs in sequence."""
        for log in logs:
            self.emit(log)

    # ── Query interface ────────────────────────────────────────────────────────

    def get_session_logs(self, session: str) -> List[AIDecisionLog]:
        """All logs for a session."""
        return list(self._logs.get(session, []))

    def get_signal_logs(self, session: str, ai_name: Optional[str] = None) -> List[AIDecisionLog]:
        """Signal-type logs only."""
        logs = [l for l in self._logs.get(session, []) if l.event_type == LogEventType.SIGNAL]
        if ai_name:
            logs = [l for l in logs if l.ai_name == ai_name]
        return logs

    def get_trade_logs(self, session: str) -> List[AIDecisionLog]:
        """Trade execution logs only."""
        return [l for l in self._logs.get(session, []) if l.event_type == LogEventType.TRADE]

    def get_conflicts(self, session: str) -> List[AIDecisionLog]:
        """Conflict logs only — the drama moments."""
        return [l for l in self._logs.get(session, []) if l.event_type == LogEventType.CONFLICT]

    def get_recovery_logs(self, session: str) -> List[AIDecisionLog]:
        """Recovery mode change logs."""
        return [l for l in self._logs.get(session, []) if l.event_type == LogEventType.RECOVERY]

    def get_hooks(self, session: str) -> List[str]:
        """TikTok/YouTube hook lines from all logs in session."""
        return [l.hook_line for l in self._logs.get(session, []) if l.hook_line]

    def get_blog_paragraphs(self, session: str, ai_name: Optional[str] = None) -> List[str]:
        """Blog paragraphs from signal logs."""
        logs = self.get_signal_logs(session, ai_name)
        return [l.blog_para for l in logs if l.blog_para]

    def export_session_json(self, session: str) -> dict:
        """
        Export all session logs as a structured dict.
        Used by ContentEngine and downstream content tools.
        """
        logs = self.get_session_logs(session)
        return {
            "session":   session,
            "run_id":    settings.RUN_TIMESTAMP,
            "log_count": len(logs),
            "signals":   [l.to_dict() for l in logs if l.event_type == LogEventType.SIGNAL],
            "trades":    [l.to_dict() for l in logs if l.event_type == LogEventType.TRADE],
            "conflicts": [l.to_dict() for l in logs if l.event_type == LogEventType.CONFLICT],
            "recovery":  [l.to_dict() for l in logs if l.event_type == LogEventType.RECOVERY],
            "hooks":     self.get_hooks(session),
        }

    def print_session_drama(self, session: str) -> None:
        """
        Print the full drama summary for a session.
        Formatted for terminal viewing / show recap.
        """
        conflicts  = self.get_conflicts(session)
        trades     = self.get_trade_logs(session)
        recoveries = self.get_recovery_logs(session)

        lines = [
            "",
            "╔" + "═" * 66 + "╗",
            f"║  DRAMA RECAP — {session} SESSION",
            "╠" + "═" * 66 + "╣",
            "",
        ]

        if conflicts:
            lines.append(f"  CONFLICTS ({len(conflicts)}):")
            for c in conflicts:
                lines.append(f"  ⚡ {c.ticker:<10} {c.conflict_type:<12}  {c.drama_line[:50]}")
            lines.append("")

        if trades:
            lines.append(f"  EXECUTIONS ({len(trades)}):")
            for t in trades:
                sign = "🟢" if t.decision == "BUY" else "🔴"
                lines.append(
                    f"  {sign} [{t.ai_name:<14}]  "
                    f"{t.decision} {t.company:<20}  "
                    f"×{t.filled_shares:.0f} @ {t.filled_price:,.0f}"
                )
            lines.append("")

        if recoveries:
            lines.append(f"  RECOVERY EVENTS ({len(recoveries)}):")
            for r in recoveries:
                lines.append(f"  🚨 [{r.ai_name}] {r.reasoning}")
            lines.append("")

        if not (conflicts or trades or recoveries):
            lines.append("  (no notable drama events this session)")

        lines.append("╚" + "═" * 66 + "╝")
        logger.info("\n".join(lines))

    # ── Internal ───────────────────────────────────────────────────────────────

    def _console_emit(self, log: AIDecisionLog) -> None:
        """Selective console output — only key events, not every signal."""
        if log.event_type == LogEventType.CONFLICT:
            logger.info(
                f"[DRAMA] ⚡ CONFLICT  {log.ticker:<10}  "
                f"{log.conflict_type}  {log.drama_line[:60]}"
            )
        elif log.event_type == LogEventType.RECOVERY:
            logger.warning(
                f"[DRAMA] 🚨 RECOVERY  {log.ai_name}  "
                f"drawdown={log.portfolio_drawdown:.1f}%  "
                f"{log.reasoning}"
            )
        elif log.event_type == LogEventType.TRADE:
            sign = "+" if log.decision == "BUY" else "-"
            logger.info(
                f"[DRAMA] {sign}  TRADE  {log.ai_name:<14}  "
                f"{log.decision} {log.ticker}  "
                f"×{log.filled_shares:.0f} @ {log.filled_price:,.0f}"
            )
        # SIGNAL events: debug only (too many to show at INFO level)
        elif log.event_type == LogEventType.SIGNAL and log.decision == "BUY":
            logger.debug(
                f"[DRAMA]    SIGNAL  {log.ai_name:<14}  "
                f"BUY {log.ticker}  {log.scores.get('composite', 0):.0f}pt"
            )

    def _write_jsonl(self, log: AIDecisionLog) -> None:
        """Append to drama log file (one JSON per line). Creates directory lazily."""
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            with open(self._log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log.to_dict(), ensure_ascii=False) + "\n")
        except Exception as exc:
            logger.warning(f"[DramaBroadcaster] Failed to write log: {exc}")

    @property
    def log_file(self) -> Path:
        return self._log_file

    def __repr__(self) -> str:
        total = sum(len(v) for v in self._logs.values())
        return f"DramaBroadcaster(events={total} | file={self._log_file.name})"
