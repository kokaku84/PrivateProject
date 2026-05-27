"""
TradeLogger — narrative and structured logging for all trade execution events.

Every filled trade generates two outputs:
  1. Structured log entry (JSON-serializable dict → saved to data/trade_log.jsonl)
  2. Dramatic narrative block (logger.info) — designed for blog / video / social content

The narrative format is the same used in the content generation pipeline:
  AI character name + personality + dialogue + decision + reasoning

This is intentionally verbose — the output is for human consumption and
content creation, not just developer debugging.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from src.config import settings
from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.execution.ai_decision import AIDecision
    from src.core.execution.execution_engine import ExecutionResult
    from src.core.execution.portfolio_engine import PortfolioEngine
    from src.core.execution.risk_manager import RiskCheckResult


# ── AI Persona definitions ─────────────────────────────────────────────────────
AI_PERSONA: dict = {
    "EmotionalAI":   "감정적 투자자 — 시장 분위기와 감성을 따라 빠르게 반응한다",
    "StatisticalAI": "냉철한 수량 분석가 — 확률과 데이터만을 믿는다",
    "SwingAI":       "인내하는 스윙 전략가 — 5-10일의 추세를 본다",
}

AI_PERSONA_EN: dict = {
    "EmotionalAI":   "the impulsive sentiment trader",
    "StatisticalAI": "the cold quantitative analyst",
    "SwingAI":       "the patient multi-day strategist",
}

ACTION_VERB: dict = {
    "BUY":  {"ko": "매수", "en": "BOUGHT"},
    "SELL": {"ko": "매도", "en": "SOLD"},
    "HOLD": {"ko": "보유", "en": "HELD"},
}


class TradeLogger:
    """
    Narrative trade logger — outputs human-readable drama logs and structured JSON.

    One shared instance per run. Thread-safe (Python's logging is thread-safe;
    file writes use append mode which is atomic on most OS).

    Usage:
        trade_logger = TradeLogger()
        # Injected into ExecutionEngine:
        engine = ExecutionEngine(..., trade_logger=trade_logger)
        # Called automatically after each fill.
    """

    def __init__(self, log_dir: Optional[Path] = None):
        if log_dir is not None:
            self._log_dir = log_dir
        else:
            from src.utils.output_dir import DailyOutputDir
            self._log_dir = DailyOutputDir.get("trades")
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._log_file = self._log_dir / f"trades_{settings.RUN_TIMESTAMP}.jsonl"
        self._session_counts: dict = {}   # session → {"filled": int, "rejected": int}

    # ── Public interface ───────────────────────────────────────────────────────

    def log_trade(
        self,
        decision:  "AIDecision",
        result:    "ExecutionResult",
        portfolio: "PortfolioEngine",
    ) -> None:
        """
        Log a successfully filled trade.
        Writes both the narrative block (INFO log) and structured JSONL record.
        """
        self._write_jsonl(self._build_trade_record(decision, result))
        narrative = self._build_fill_narrative(decision, result, portfolio)
        logger.info(narrative)

        # Update session counter
        sess = decision.session
        self._session_counts.setdefault(sess, {"filled": 0, "rejected": 0})
        self._session_counts[sess]["filled"] += 1

    def log_rejection(
        self,
        decision:     "AIDecision",
        risk_result:  "RiskCheckResult",
    ) -> None:
        """
        Log a rejected trade (risk check failed).
        Writes a compact JSONL record; no narrative block (not interesting content).
        """
        record = {
            "type":         "REJECTION",
            "timestamp":    datetime.now().isoformat(timespec="seconds"),
            "ai_name":      decision.ai_name,
            "ticker":       decision.ticker,
            "action":       decision.action,
            "session":      decision.session,
            "reason":       risk_result.rejection_reason,
            "rule":         risk_result.rule_triggered,
            "confidence":   round(decision.confidence, 3),
            "score":        round(decision.score, 2),
        }
        self._write_jsonl(record)

        sess = decision.session
        self._session_counts.setdefault(sess, {"filled": 0, "rejected": 0})
        self._session_counts[sess]["rejected"] += 1

        logger.debug(
            f"[TradeLogger] REJECTED {decision.ai_name} {decision.ticker}: "
            f"{risk_result.rejection_reason}"
        )

    def log_session_summary(
        self,
        session:   str,
        results:   list,   # List[ExecutionResult]
        portfolios: dict,  # ai_name → PortfolioEngine
    ) -> None:
        """
        Print a formatted session summary after all trades are executed.
        Shows per-AI portfolio state, session fill rates, P&L.
        """
        filled   = [r for r in results if r.success]
        rejected = [r for r in results if not r.success]

        lines = [
            "",
            "─" * 68,
            f"  [TRADE EXECUTION SUMMARY]  {session}",
            "─" * 68,
            f"  Orders: {len(filled)} filled  |  {len(rejected)} rejected",
            "",
        ]

        # Per-AI portfolio snapshot
        for ai_name, portfolio in portfolios.items():
            snap   = portfolio.get_portfolio_snapshot()
            pnl    = snap["pnl"]
            eq     = snap["total_equity"]
            init   = snap["initial_capital"]
            pnl_pct = (eq - init) / init * 100 if init > 0 else 0.0

            lines.append(f"  ┌─ {ai_name} Portfolio ──────────────────────────────────────┐")
            lines.append(f"  │  Cash:         {snap['cash']:>14,.0f}")
            lines.append(f"  │  Equity:       {eq:>14,.0f}  ({pnl_pct:+.2f}%)")
            lines.append(f"  │  Realized P&L: {pnl['realized_pnl']:>14,.0f}")
            lines.append(f"  │  Unrealized:   {pnl['unrealized_pnl']:>14,.0f}")
            lines.append(f"  │  Drawdown:     {pnl['drawdown_pct']:>13.2f}%")
            lines.append(f"  │  Positions:    {len(snap['positions'])} open")

            if snap["positions"]:
                for ticker, pos_data in snap["positions"].items():
                    company = settings.KR_COMPANY_NAMES.get(ticker, ticker)
                    upnl    = pos_data["unrealized_pnl"]
                    upnl_pct = pos_data["unrealized_pnl_pct"]
                    sign    = "+" if upnl >= 0 else ""
                    lines.append(
                        f"  │    {company:<22}  "
                        f"×{pos_data['shares']:.0f} @ {pos_data['avg_price']:,.0f}  "
                        f"→ {sign}{upnl:,.0f} ({sign}{upnl_pct:.2f}%)"
                    )

            lines.append(f"  └{'─' * 64}┘")
            lines.append("")

        # Session fill breakdown
        if filled:
            lines.append(f"  Filled trades this session:")
            for r in filled:
                d = r.decision
                company = settings.KR_COMPANY_NAMES.get(d.ticker, d.ticker)
                lines.append(
                    f"    [{d.ai_name:<14}]  {d.action}  {company:<24}  "
                    f"×{r.filled_shares:.0f} @ {r.filled_price:,.0f}  "
                    f"→ {r.fill_value:,.0f}"
                )

        lines.append("─" * 68)
        logger.info("\n".join(lines))

    # ── Narrative builders ─────────────────────────────────────────────────────

    def _build_fill_narrative(
        self,
        decision:  "AIDecision",
        result:    "ExecutionResult",
        portfolio: "PortfolioEngine",
    ) -> str:
        """
        Build the dramatic trade narrative block.

        Format designed for blog posts, YouTube chapters, TikTok hooks.
        Output is in a mix of Korean + English matching the show format.
        """
        ai_name    = decision.ai_name
        persona_ko = AI_PERSONA.get(ai_name, ai_name)
        persona_en = AI_PERSONA_EN.get(ai_name, "")
        company    = settings.KR_COMPANY_NAMES.get(decision.ticker, decision.ticker)
        action_ko  = ACTION_VERB.get(decision.action, {}).get("ko", decision.action)
        action_en  = ACTION_VERB.get(decision.action, {}).get("en", decision.action)
        slippage   = result.filled_price - decision.price
        slip_str   = f"{'+' if slippage >= 0 else ''}{slippage:,.0f}"

        snap       = portfolio.get_portfolio_snapshot()
        pnl        = snap["pnl"]
        cash_left  = snap["cash"]
        pnl_pct    = pnl["total_pnl_pct"]

        lines = [
            "",
            "╔" + "═" * 66 + "╗",
            f"║  [{ai_name.upper()}]  {persona_ko}",
            f"║  {decision.session} SESSION  |  Drama: {decision.drama_event}  |  Mood: {decision.drama_mood}",
            "╠" + "═" * 66 + "╣",
            "",
        ]

        # AI dialogue (character voice)
        if decision.dialogue:
            lines.append(f'  "{decision.dialogue}"')
            lines.append("")

        # Decision block
        lines += [
            f"  Decision:",
            f"    {action_en}  {company}  ({decision.ticker})",
            f"    {result.filled_shares:.0f} shares @ {result.filled_price:,.0f}",
            f"    Total value: {result.fill_value:,.0f}",
            f"    Slippage:    {slip_str} ({slippage/decision.price*100:+.3f}%)",
            "",
            f"  Signal:",
            f"    Score:      {decision.score:.1f}/100",
            f"    Confidence: {decision.confidence:.0%}",
            f"    Sector:     {decision.sector}",
            "",
        ]

        # Reasoning block
        if decision.reason:
            lines.append(f"  Reason:")
            lines.append(f"    {decision.reason}")
            lines.append("")

        # Portfolio state after trade
        lines += [
            f"  Portfolio after trade:",
            f"    Cash remaining: {cash_left:>14,.0f}",
            f"    Total P&L:      {pnl['total_pnl']:>+14,.0f}  ({pnl_pct:+.2f}%)",
            f"    Realized P&L:   {pnl['realized_pnl']:>+14,.0f}",
            f"    Positions open: {len(snap['positions'])}",
            "",
            "╚" + "═" * 66 + "╝",
        ]

        return "\n".join(lines)

    def _build_trade_record(
        self,
        decision: "AIDecision",
        result:   "ExecutionResult",
    ) -> dict:
        """Build structured JSONL record for the trade log."""
        return {
            "type":           "FILL",
            "timestamp":      datetime.now().isoformat(timespec="seconds"),
            "run_id":         settings.RUN_TIMESTAMP,
            "session":        decision.session,
            "ai_name":        decision.ai_name,
            "ticker":         decision.ticker,
            "company":        settings.KR_COMPANY_NAMES.get(decision.ticker, decision.ticker),
            "action":         decision.action,
            "requested_price": round(decision.price, 2),
            "filled_price":   round(result.filled_price, 2),
            "filled_shares":  round(result.filled_shares, 4),
            "fill_value":     round(result.fill_value, 2),
            "slippage_pct":   round((result.filled_price - decision.price) / decision.price * 100, 4)
                              if decision.price > 0 else 0.0,
            "confidence":     round(decision.confidence, 3),
            "score":          round(decision.score, 2),
            "drama_event":    decision.drama_event,
            "drama_mood":     decision.drama_mood,
            "sector":         decision.sector,
            "reason":         decision.reason,
            "dialogue":       decision.dialogue,
            "order_id":       result.order.order_id if result.order else "",
        }

    # ── File output ────────────────────────────────────────────────────────────

    def _write_jsonl(self, record: dict) -> None:
        """Append one JSON record to the trade log file (one record per line)."""
        try:
            with open(self._log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as exc:
            logger.warning(f"[TradeLogger] Failed to write JSONL record: {exc}")

    @property
    def log_file(self) -> Path:
        return self._log_file

    def __repr__(self) -> str:
        return f"TradeLogger(log={self._log_file.name})"
