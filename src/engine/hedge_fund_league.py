"""
HedgeFundLeague — AI Hedge Fund performance leaderboard.

Tracks and ranks EmotionalAI, StatisticalAI, and SwingAI across sessions.

Metrics per AI:
    - Total return %      (equity vs initial capital)
    - Session return %    (last session P&L)
    - Win rate %          (% of sessions with positive realized P&L)
    - Max drawdown %      (peak-to-trough equity decline)
    - Open positions      (number of live positions)
    - Total equity (KRW)

Usage:
    league = HedgeFundLeague(initial_capitals)
    league.record_session(session, portfolio_snapshots)   # after Step 7
    league.log_leaderboard(session)                       # prints ranked table
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from src.utils.logger import logger


# ---------------------------------------------------------------------------
# Per-AI session record
# ---------------------------------------------------------------------------

@dataclass
class _SessionRecord:
    session:              str
    total_equity:         float
    session_realized_pnl: float
    session_trades:       int
    drawdown_pct:         float
    total_pnl_pct:        float
    positions:            int


# ---------------------------------------------------------------------------
# HedgeFundLeague
# ---------------------------------------------------------------------------

class HedgeFundLeague:
    """
    Real-time performance tracker for the three AI hedge funds.

    Reads from PortfolioEngine.get_portfolio_snapshot() dicts
    supplied by PortfolioLedger.snapshot_all() after Step 7.
    """

    def __init__(self, initial_capitals: Dict[str, float]) -> None:
        """
        Args:
            initial_capitals: {ai_name: initial_capital_KRW}
        """
        self._initial_capitals: Dict[str, float] = dict(initial_capitals)
        # Per-AI history: list of _SessionRecord in session order
        self._history: Dict[str, List[_SessionRecord]] = {
            ai: [] for ai in initial_capitals
        }
        # Track peak equity per AI for max-drawdown computation
        self._peak_equity: Dict[str, float] = dict(initial_capitals)

    # ── Public API ─────────────────────────────────────────────────────────────

    def record_session(
        self,
        session: str,
        portfolio_snapshots: Dict[str, dict],
    ) -> None:
        """
        Record end-of-session portfolio state for every AI.

        Args:
            session:             "MORNING" or "AFTERNOON"
            portfolio_snapshots: output of PortfolioLedger.snapshot_all()
        """
        for ai_name, snap in portfolio_snapshots.items():
            pnl   = snap.get("pnl", {})
            equity = snap.get("total_equity", self._initial_capitals.get(ai_name, 0))

            # Update peak for max-drawdown tracking
            if equity > self._peak_equity.get(ai_name, 0):
                self._peak_equity[ai_name] = equity

            record = _SessionRecord(
                session=session,
                total_equity=equity,
                session_realized_pnl=pnl.get("session_realized_pnl", 0.0),
                session_trades=snap.get("session_trades", 0),
                drawdown_pct=pnl.get("drawdown_pct", 0.0),
                total_pnl_pct=pnl.get("total_pnl_pct", 0.0),
                positions=len(snap.get("positions", {})),
            )

            if ai_name not in self._history:
                self._history[ai_name] = []
            self._history[ai_name].append(record)

    def log_leaderboard(self, session: str) -> None:
        """
        Print a ranked leaderboard table to the logger.

        AIs ranked by total return (highest first).
        """
        if not any(self._history.values()):
            logger.info("[HedgeFundLeague] No data recorded yet.")
            return

        metrics = self._compute_all_metrics()
        ranked  = sorted(metrics.items(), key=lambda kv: kv[1]["total_return_pct"], reverse=True)

        lines = [
            "",
            "┌" + "─" * 70 + "┐",
            "│{:^70}│".format(f"AI HEDGE FUND LEAGUE — {session}"),
            "├" + "─" * 70 + "┤",
            "│ {:>3}  {:<16} {:>12} {:>10} {:>9} {:>9} {:>5} │".format(
                "RNK", "FUND", "EQUITY (KRW)", "TOTAL RET", "WIN RATE", "DRAWDOWN", "POS"
            ),
            "├" + "─" * 70 + "┤",
        ]

        medals = ["🥇", "🥈", "🥉"]

        for idx, (ai_name, m) in enumerate(ranked):
            medal = medals[idx] if idx < len(medals) else f"#{idx + 1} "
            lines.append(
                "│ {:>3}  {:<16} {:>12,.0f} {:>+9.2f}% {:>8.1f}% {:>8.2f}% {:>5} │".format(
                    medal,
                    ai_name,
                    m["total_equity"],
                    m["total_return_pct"],
                    m["win_rate_pct"],
                    m["max_drawdown_pct"],
                    m["open_positions"],
                )
            )

        lines += [
            "└" + "─" * 70 + "┘",
            "",
        ]

        logger.info("\n".join(lines))

    def log_session_narrative(self, session: str, portfolio_snapshots: Dict[str, dict]) -> None:
        """
        Log a one-line voiced narrative for each AI based on their session result.
        Called from the pipeline after scoring completes.
        """
        for ai_name, snap in portfolio_snapshots.items():
            pnl           = snap.get("pnl", {})
            session_pnl   = pnl.get("session_realized_pnl", 0.0)
            total_ret     = pnl.get("total_pnl_pct", 0.0)
            session_trades = snap.get("session_trades", 0)

            line = _build_result_narrative(ai_name, session_pnl, total_ret, session_trades)
            logger.info(f"[HedgeFundLeague] {ai_name}: \"{line}\"")

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _compute_all_metrics(self) -> Dict[str, dict]:
        result = {}
        for ai_name, records in self._history.items():
            if not records:
                initial = self._initial_capitals.get(ai_name, 0)
                result[ai_name] = {
                    "total_equity":     initial,
                    "total_return_pct": 0.0,
                    "win_rate_pct":     0.0,
                    "max_drawdown_pct": 0.0,
                    "open_positions":   0,
                    "sessions_played":  0,
                }
                continue

            latest        = records[-1]
            initial       = self._initial_capitals.get(ai_name, latest.total_equity)
            total_return  = (latest.total_equity - initial) / initial * 100 if initial > 0 else 0.0

            # Win rate: sessions with positive realized P&L and at least 1 trade
            active_sessions    = [r for r in records if r.session_trades > 0]
            winning_sessions   = [r for r in active_sessions if r.session_realized_pnl > 0]
            win_rate           = len(winning_sessions) / len(active_sessions) * 100 if active_sessions else 0.0

            # Max drawdown: maximum drawdown_pct seen across all records
            max_drawdown       = max((r.drawdown_pct for r in records), default=0.0)

            result[ai_name] = {
                "total_equity":     latest.total_equity,
                "total_return_pct": round(total_return, 4),
                "win_rate_pct":     round(win_rate, 1),
                "max_drawdown_pct": round(max_drawdown, 4),
                "open_positions":   latest.positions,
                "sessions_played":  len(records),
            }

        return result


# ---------------------------------------------------------------------------
# Personality-voiced result narratives
# ---------------------------------------------------------------------------

def _build_result_narrative(
    ai_name: str,
    session_pnl: float,
    total_ret_pct: float,
    session_trades: int,
) -> str:
    """Return a short voiced line summarising this AI's session result."""
    if session_trades == 0:
        lines = {
            "EmotionalAI":   "Nothing felt right today. I'm holding cash.",
            "StatisticalAI": "No trades meet the probability threshold. Staying flat.",
            "SwingAI":       "Patience. I'm waiting for a clean setup.",
        }
        return lines.get(ai_name, "No trades this session.")

    if session_pnl > 0:
        lines = {
            "EmotionalAI":   f"I KNEW it! Up {session_pnl:+,.0f} KRW. The momentum is real!",
            "StatisticalAI": f"The model performed. Realized +{session_pnl:,.0f} KRW as expected.",
            "SwingAI":       f"Trend confirmed. +{session_pnl:,.0f} KRW — holding the rest.",
        }
    elif session_pnl < 0:
        lines = {
            "EmotionalAI":   f"This market is irrational. I'm down {session_pnl:,.0f} KRW — doubling next time.",
            "StatisticalAI": f"Drawdown of {session_pnl:,.0f} KRW. Recalibrating model parameters.",
            "SwingAI":       f"Stopped out on {session_pnl:,.0f} KRW. No regrets — the setup was valid.",
        }
    else:
        lines = {
            "EmotionalAI":   "Breakeven. The battle continues.",
            "StatisticalAI": "Zero edge captured. Revisiting signal weights.",
            "SwingAI":       "Flat. Position is building towards target.",
        }

    return lines.get(ai_name, f"Session P&L: {session_pnl:+,.0f} KRW")
