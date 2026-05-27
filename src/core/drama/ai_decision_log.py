"""
AIDecisionLog — the standardized drama output format for every AI decision.

LAYER 5: Every AI decision, conflict, and trade execution generates an
AIDecisionLog. These logs are the raw material for all content creation:
  - YouTube scripts
  - TikTok hooks
  - Blog posts
  - Live show narration

Every significant event in the system produces one AIDecisionLog:
  1. AI signal generated (what each AI decided and why)
  2. Conflict detected (AIs disagree — drama!)
  3. Trade executed (what actually happened + fill details)
  4. Recovery mode triggered (AI is losing — comeback narrative)
  5. Winner announced (cycle end — leaderboard drama)

Structure follows the required format exactly:
    {
        ai_name:      "EmotionalAI",
        event_type:   "SIGNAL" | "CONFLICT" | "TRADE" | "RECOVERY" | "SUMMARY",
        ticker:       "005930",
        company:      "Samsung Electronics",
        decision:     "BUY",
        reasoning:    "US semiconductor sentiment surge overnight",
        drama_line:   "오늘 반드시 올라. 이 기회를 놓칠 수 없다.",
        scores:       {sentiment: 87, technical: 42, risk: 55},
        session:      "MORNING",
        ...
    }
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional

from src.config import settings
from src.utils.logger import logger


# ---------------------------------------------------------------------------
# Event types
# ---------------------------------------------------------------------------

class LogEventType(str, Enum):
    SIGNAL    = "SIGNAL"     # AI produced a trading signal
    CONFLICT  = "CONFLICT"   # Two AIs disagree on same ticker
    TRADE     = "TRADE"      # Trade executed at broker
    RECOVERY  = "RECOVERY"   # AI entered/exited recovery mode
    SUMMARY   = "SUMMARY"    # Session or cycle end summary
    DRAMA     = "DRAMA"      # Drama engine event fired


# ---------------------------------------------------------------------------
# AIDecisionLog
# ---------------------------------------------------------------------------

@dataclass
class AIDecisionLog:
    """
    Standardized drama event record — one per significant system event.

    Immutable after creation. Designed for JSON serialization and
    direct use by content generation tools.

    This is the canonical format for ALL narrative output from the system.
    ContentEngine, TradeLogger, and all downstream consumers read AIDecisionLog.
    """

    # ── Identity ──────────────────────────────────────────────────────────────
    ai_name:     str                    # "EmotionalAI" | "StatisticalAI" | "SwingAI" | "SYSTEM"
    event_type:  LogEventType
    session:     str                    # "MORNING" | "AFTERNOON"
    timestamp:   str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    # ── What was decided ──────────────────────────────────────────────────────
    ticker:      str  = ""
    company:     str  = ""
    sector:      str  = ""
    decision:    str  = ""             # "BUY" | "SELL" | "HOLD" | "SKIP" | "BLOCKED"

    # ── Why (explainability) ──────────────────────────────────────────────────
    reasoning:   str  = ""             # analytical one-liner
    drama_line:  str  = ""             # character voice (Korean/English)

    # ── Scores (three-dimension breakdown) ────────────────────────────────────
    scores: Dict[str, float] = field(default_factory=dict)
    # e.g. {"sentiment": 87.0, "technical": 42.0, "risk": 55.0, "composite": 68.5}

    # ── Execution details (TRADE events only) ─────────────────────────────────
    filled_price:  float = 0.0
    filled_shares: float = 0.0
    fill_value:    float = 0.0
    slippage_pct:  float = 0.0

    # ── Conflict details (CONFLICT events only) ───────────────────────────────
    conflicting_ais: List[str]  = field(default_factory=list)
    conflict_type:   str        = ""   # "CONTESTED" | "MAJORITY" | "DOMINATED"

    # ── Portfolio state at event time ─────────────────────────────────────────
    portfolio_pnl_pct:    float = 0.0
    portfolio_drawdown:   float = 0.0
    portfolio_cash:       float = 0.0

    # ── Drama flags ───────────────────────────────────────────────────────────
    drama_event:   str  = "NONE"
    drama_mood:    str  = "NEUTRAL"
    is_recovery:   bool = False
    is_conflict:   bool = False

    # ── Content hooks (generated post-init) ───────────────────────────────────
    hook_line:     str  = ""     # TikTok/YouTube 1-line opener
    blog_para:     str  = ""     # blog paragraph (2-3 sentences)

    def __post_init__(self) -> None:
        if not self.hook_line:
            object.__setattr__(self, "hook_line", self._generate_hook())
        if not self.blog_para:
            object.__setattr__(self, "blog_para", self._generate_blog())

    # ── Content generation ────────────────────────────────────────────────────

    def _generate_hook(self) -> str:
        """1-line TikTok/YouTube hook."""
        company = self.company or self.ticker
        if self.event_type == LogEventType.CONFLICT:
            ais = " vs ".join(self.conflicting_ais[:2])
            return f"⚡ DEADLOCK! {ais} are fighting over {company}. Who wins?"
        if self.event_type == LogEventType.TRADE:
            action_emoji = "🟢" if self.decision == "BUY" else "🔴"
            return (
                f"{action_emoji} [{self.ai_name}] {self.decision} {company} "
                f"×{self.filled_shares:.0f}주 @ {self.filled_price:,.0f}원"
            )
        if self.event_type == LogEventType.RECOVERY:
            return (
                f"🚨 [{self.ai_name}] 손실이 너무 크다. 회복 모드 시작! "
                f"드로다운: {self.portfolio_drawdown:.1f}%"
            )
        if self.event_type == LogEventType.SIGNAL:
            conf_pct = round(self.scores.get("composite", 0) / 100 * 100)
            return (
                f"[{self.ai_name}] {self.decision} {company} — "
                f"확신도 {conf_pct:.0f}pt"
            )
        return f"[{self.ai_name}] {self.event_type.value}"

    def _generate_blog(self) -> str:
        """2-3 sentence blog paragraph."""
        company = self.company or self.ticker

        if self.event_type == LogEventType.SIGNAL:
            sent  = self.scores.get("sentiment", 0)
            tech  = self.scores.get("technical", 0)
            comp  = self.scores.get("composite", 0)
            return (
                f"{self.ai_name}은(는) {company}({self.ticker})에 대해 "
                f"{self.decision} 신호를 발생시켰다. "
                f"감성 점수 {sent:.0f}pt, 기술적 점수 {tech:.0f}pt, "
                f"종합 점수 {comp:.0f}pt. "
                f'{self.drama_line or self.reasoning}'
            )

        if self.event_type == LogEventType.CONFLICT:
            ais = " vs ".join(self.conflicting_ais)
            return (
                f"{company}을(를) 두고 {ais} 사이에 충돌이 발생했다. "
                f"충돌 유형: {self.conflict_type}. "
                f"포트폴리오 엔진이 중재에 나섰다: {self.reasoning}"
            )

        if self.event_type == LogEventType.TRADE:
            slippage_str = f"{self.slippage_pct:+.3f}%" if self.slippage_pct else ""
            return (
                f"{self.ai_name}이(가) {company} {self.filled_shares:.0f}주를 "
                f"{self.filled_price:,.0f}원에 {self.decision}했다. "
                f"체결가: {self.filled_price:,.0f}원{' (슬리피지 ' + slippage_str + ')' if slippage_str else ''}. "
                f"이유: {self.reasoning}"
            )

        if self.event_type == LogEventType.RECOVERY:
            return (
                f"{self.ai_name}이(가) 회복 모드에 돌입했다. "
                f"현재 드로다운 {self.portfolio_drawdown:.1f}%, "
                f"손익률 {self.portfolio_pnl_pct:+.2f}%. "
                f"이제부터 더 공격적으로 포지션을 취할 것이다."
            )

        return self.reasoning or self.drama_line

    def to_dict(self) -> dict:
        return {
            "ai_name":          self.ai_name,
            "event_type":       self.event_type.value,
            "session":          self.session,
            "timestamp":        self.timestamp,
            "ticker":           self.ticker,
            "company":          self.company,
            "sector":           self.sector,
            "decision":         self.decision,
            "reasoning":        self.reasoning,
            "drama_line":       self.drama_line,
            "scores":           {k: round(v, 2) for k, v in self.scores.items()},
            "filled_price":     round(self.filled_price, 2),
            "filled_shares":    round(self.filled_shares, 4),
            "fill_value":       round(self.fill_value, 2),
            "conflicting_ais":  self.conflicting_ais,
            "conflict_type":    self.conflict_type,
            "portfolio_pnl_pct":  round(self.portfolio_pnl_pct, 4),
            "portfolio_drawdown": round(self.portfolio_drawdown, 4),
            "drama_event":      self.drama_event,
            "drama_mood":       self.drama_mood,
            "is_recovery":      self.is_recovery,
            "is_conflict":      self.is_conflict,
            "hook_line":        self.hook_line,
            "blog_para":        self.blog_para,
        }

    def __repr__(self) -> str:
        return (
            f"AIDecisionLog({self.ai_name} | {self.event_type.value} | "
            f"{self.decision} {self.ticker})"
        )


# ---------------------------------------------------------------------------
# Factory functions
# ---------------------------------------------------------------------------

def make_signal_log(
    ai_name:   str,
    session:   str,
    ticker:    str,
    action:    str,
    scores:    Dict[str, float],
    reasoning: str,
    dialogue:  str,
    drama_event: str = "NONE",
    drama_mood:  str = "NEUTRAL",
) -> AIDecisionLog:
    """
    Create an AIDecisionLog for a signal generation event.

    If reasoning or dialogue are empty/placeholder, auto-generates
    persona-driven text via ReasoningGenerator.
    """
    # Auto-generate reasoning if missing or placeholder (dialogue is always LLM-generated — never auto-filled here)
    _placeholder = {"No explanation provided", "N/A"}
    if reasoning in _placeholder:
        from src.core.drama.reasoning_generator import reasoning_generator
        company = settings.KR_COMPANY_NAMES.get(ticker, ticker)
        gen_reason, _ = reasoning_generator.generate(
            ai_name=ai_name,
            ticker=ticker,
            action=action,
            scores=scores,
            session=session,
            mood=drama_mood,
            drama_event=drama_event,
            company=company,
        )
        reasoning = gen_reason
    # dialogue intentionally left as-is ("") — LLM creates all dialogue/scripts

    return AIDecisionLog(
        ai_name    = ai_name,
        event_type = LogEventType.SIGNAL,
        session    = session,
        ticker     = ticker,
        company    = settings.KR_COMPANY_NAMES.get(ticker, ticker),
        sector     = settings.KR_SECTOR_MAP.get(ticker, ""),
        decision   = action,
        reasoning  = reasoning,
        drama_line = dialogue,
        scores     = scores,
        drama_event = drama_event,
        drama_mood  = drama_mood,
    )


def make_conflict_log(
    session:         str,
    ticker:          str,
    conflicting_ais: List[str],
    conflict_type:   str,
    resolution:      str,
    drama_note:      str,
) -> AIDecisionLog:
    """Create an AIDecisionLog for a conflict resolution event."""
    return AIDecisionLog(
        ai_name         = "PORTFOLIO_ENGINE",
        event_type      = LogEventType.CONFLICT,
        session         = session,
        ticker          = ticker,
        company         = settings.KR_COMPANY_NAMES.get(ticker, ticker),
        decision        = "BLOCKED" if conflict_type == "CONTESTED" else resolution,
        reasoning       = drama_note,
        drama_line      = drama_note,
        conflicting_ais = conflicting_ais,
        conflict_type   = conflict_type,
        is_conflict     = True,
    )


def make_trade_log(
    ai_name:       str,
    session:       str,
    ticker:        str,
    action:        str,
    filled_price:  float,
    filled_shares: float,
    reasoning:     str,
    dialogue:      str,
    scores:        Dict[str, float] = None,
    slippage_pct:  float = 0.0,
    pnl_pct:       float = 0.0,
    drawdown:      float = 0.0,
) -> AIDecisionLog:
    """Create an AIDecisionLog for a trade execution event."""
    fill_value = filled_price * filled_shares
    return AIDecisionLog(
        ai_name        = ai_name,
        event_type     = LogEventType.TRADE,
        session        = session,
        ticker         = ticker,
        company        = settings.KR_COMPANY_NAMES.get(ticker, ticker),
        sector         = settings.KR_SECTOR_MAP.get(ticker, ""),
        decision       = action,
        reasoning      = reasoning,
        drama_line     = dialogue,
        scores         = scores or {},
        filled_price   = filled_price,
        filled_shares  = filled_shares,
        fill_value     = fill_value,
        slippage_pct   = slippage_pct,
        portfolio_pnl_pct  = pnl_pct,
        portfolio_drawdown = drawdown,
    )


def make_recovery_log(
    ai_name:   str,
    session:   str,
    pnl_pct:   float,
    drawdown:  float,
    cash:      float,
    entering:  bool = True,
) -> AIDecisionLog:
    """Create an AIDecisionLog for a recovery mode state change."""
    drama_line = (
        f"{'위기다! 지금 당장 만회해야 해!' if entering else '회복 완료! 다시 정상 모드로.'}"
    )
    return AIDecisionLog(
        ai_name            = ai_name,
        event_type         = LogEventType.RECOVERY,
        session            = session,
        decision           = "RECOVERY_START" if entering else "RECOVERY_END",
        reasoning          = f"Drawdown {drawdown:.1f}% triggered recovery mode" if entering
                             else f"Drawdown {drawdown:.1f}% cleared — normal mode restored",
        drama_line         = drama_line,
        portfolio_pnl_pct  = pnl_pct,
        portfolio_drawdown = drawdown,
        portfolio_cash     = cash,
        is_recovery        = entering,
    )
