"""
CompetitionTracker — AI Hedge Fund Reality Show Leaderboard.

Tracks per-AI performance across every session and cycle.
Emits dramatic ranked summaries that make the competition visible to viewers.

Called by TradingScheduler after every session and at cycle end.
"""

from __future__ import annotations

from typing import List, TYPE_CHECKING

from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.ai_trader import AITrader


class CompetitionTracker:
    """Tracks and displays per-AI performance across the full trading cycle."""

    def __init__(self):
        self._session_log: List[dict] = []

    def record_session(self, session: str, traders: List["AITrader"]) -> None:
        """Snapshot all traders' state after a session completes."""
        for t in traders:
            p = t.portfolio
            self._session_log.append({
                "session":      session,
                "ai":           t.name,
                "pnl_pct":      p.pnl_pct,
                "drawdown_pct": p.drawdown_pct,
                "trades":       p.session_trades,
                "in_recovery":  p.is_in_recovery,
            })

    def log_session_leaderboard(self, session: str, traders: List["AITrader"]) -> None:
        """Dramatic session-end ranking table."""
        ranked = sorted(traders, key=lambda t: t.portfolio.pnl_pct, reverse=True)
        medals = ["#1", "#2", "#3"]

        lines = [
            "",
            "=" * 68,
            f"  LEADERBOARD — {session} SESSION RESULTS",
            "=" * 68,
            f"  {'RANK':<5} {'AI TRADER':<18} {'P&L':>8}  "
            f"{'DRAWDOWN':>10}  {'TRADES':>7}  STATUS",
            "-" * 68,
        ]

        for i, trader in enumerate(ranked):
            p       = trader.portfolio
            pnl_str = f"{'+' if p.pnl_pct >= 0 else ''}{p.pnl_pct:.2%}"
            dd_str  = f"{p.drawdown_pct:.2%}"
            status  = "RECOVERY" if p.is_in_recovery else "normal"
            rank    = medals[i] if i < len(medals) else f"#{i+1}"
            lines.append(
                f"  {rank:<5} {trader.name:<18} {pnl_str:>8}  "
                f"{dd_str:>10}  {p.session_trades:>7}  {status}"
            )

        total_capital = sum(t.capital for t in traders)
        total_trades  = sum(t.portfolio.session_trades for t in traders)
        lines += [
            "-" * 68,
            f"  {'Total system capital:':<30} ${total_capital:>12,.0f}",
            f"  {'Total trades this session:':<30} {total_trades:>12}",
            "=" * 68,
            "",
        ]
        logger.info("\n".join(lines))

    def log_cycle_summary(self, traders: List["AITrader"]) -> None:
        """Cycle-end dramatic summary: winner, loser, narrative."""
        ranked = sorted(traders, key=lambda t: t.portfolio.pnl_pct, reverse=True)
        winner = ranked[0]
        loser  = ranked[-1]

        lines = [
            "",
            "╔" + "═" * 66 + "╗",
            "║" + "  AI HEDGE FUND REALITY SHOW — FINAL CYCLE STANDINGS".center(66) + "║",
            "╚" + "═" * 66 + "╝",
            "",
        ]

        for i, trader in enumerate(ranked):
            p       = trader.portfolio
            pnl_str = f"{'+' if p.pnl_pct >= 0 else ''}{p.pnl_pct:.2%}"
            # ASCII bar chart
            bar_pos = max(0, min(30, int(15 + p.pnl_pct * 200)))
            bar     = " " * bar_pos + "█" + " " * (30 - bar_pos)
            lines.append(f"  #{i+1} {trader.name:<16} {pnl_str:>7}  |{bar}|")
            lines.append(
                f"     Capital: ${p.current_capital:>10,.0f}  "
                f"Trades: {p.total_trades:>3}  "
                f"Sessions: {p.sessions_run}"
            )
            lines.append("")

        lines += [
            f"  WINNER  : {winner.name} "
            f"({'+' if winner.portfolio.pnl_pct >= 0 else ''}{winner.portfolio.pnl_pct:.2%})",
            f"  LAGGING : {loser.name} "
            f"(drawdown={loser.portfolio.drawdown_pct:.2%})",
        ]

        recovering = [t.name for t in traders if t.portfolio.is_in_recovery]
        if recovering:
            lines.append(f"  RECOVERY MODE ACTIVE: {', '.join(recovering)}")

        lines.append("")
        logger.info("\n".join(lines))
