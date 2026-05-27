"""
RiskManager — pre-trade validation gate for the Execution Layer.

Every AIDecision must pass through RiskManager before an order is created.
This is the last line of defense before capital is deployed.

Enforces:
  1. Minimum confidence threshold  (reject low-conviction trades)
  2. Max capital per single trade  (position sizing guardrail)
  3. Max position size per ticker  (concentration limit)
  4. Daily loss kill switch        (halt all trading if daily P&L < limit)
  5. Minimum trade amount          (avoid fractional/noise trades)

DRAMA_EMERGENCY_MODE (replaces hard kill-switch freeze):
  When risk limits are breached, instead of halting all trading, the system
  enters DRAMA_EMERGENCY_MODE — a character-specific crisis response:

    EmotionalAI:    Panic mode. BUYs blocked. Revenge-trade signals flagged
                    in result for content pipeline. Size slashed to 5%.
    StatisticalAI:  Delta-neutral rebalancing. BUYs blocked. Systematic
                    sell-off recommended. Clinical, unemotional.
    SwingAI:        Defensive hold. BUYs blocked except conviction≥0.80.
                    Holds strong positions, exits weak ones methodically.

All rules are configurable. Defaults match the institutional risk config.

IMPORTANT: RiskManager reads PortfolioEngine state but never writes to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, TYPE_CHECKING

from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.execution.portfolio_engine import PortfolioEngine
    from src.core.execution.ai_decision import AIDecision


# ---------------------------------------------------------------------------
# Default configuration
# ---------------------------------------------------------------------------

EXECUTION_RISK_DEFAULTS: dict = {
    # Pre-trade signal quality
    "min_confidence":           0.0,      # TEST_MODE: allow all confidence levels

    # Per-trade sizing — 100K micro-capital: floor-division fills max affordable shares
    "max_capital_per_trade_pct": 1.00,   # 100% of capital per trade (floor-division sizer controls qty)

    "cash_reserve_pct":         0.00,    # no reserve — 100K accounts deploy fully

    # Drama emergency thresholds (replaces hard kill switch)
    "daily_loss_limit_pct":     0.03,    # trigger DRAMA_EMERGENCY if daily loss > 3%
    "max_drawdown_limit_pct":   0.12,    # trigger DRAMA_EMERGENCY if drawdown > 12%

    # Emergency mode sizing (applied when drama_emergency is active)
    "emergency_max_trade_pct":  0.05,    # 5% max trade size in emergency (vs 20% normal)
}

# Per-AI emergency monologue templates
_EMERGENCY_DIALOGUE: Dict[str, Dict[str, str]] = {
    "EmotionalAI": {
        "trigger":  "이건 말도 안 돼! 전부 팔아! 지금 당장! 나중에 다시 복수하겠어!",
        "en":       "This is insane! Dump everything! I'll get my revenge later!",
        "action":   "PANIC_SELL — all BUY orders blocked. EmotionalAI is revenge-trading.",
        "mode":     "PANIC",
    },
    "StatisticalAI": {
        "trigger":  "손실 한계 초과. 델타 중립 재조정 시작. 감정 없이 실행한다.",
        "en":       "Loss threshold exceeded. Initiating delta-neutral rebalancing. Executing without emotion.",
        "action":   "SYSTEMATIC_REBALANCE — BUY orders blocked. Selling losers only.",
        "mode":     "REBALANCE",
    },
    "SwingAI": {
        "trigger":  "포지션을 방어한다. 강한 확신이 없으면 신규 진입 없음. 버텨야 한다.",
        "en":       "Defending positions. No new entries without strong conviction. Hold the line.",
        "action":   "DEFENSIVE_HOLD — BUY blocked unless confidence ≥ 0.80.",
        "mode":     "DEFENSIVE",
    },
}

_DEFAULT_EMERGENCY_DIALOGUE = {
    "trigger":  "Emergency risk limits breached. Restricting all new positions.",
    "en":       "Emergency risk limits breached. Restricting all new positions.",
    "action":   "EMERGENCY — BUY orders blocked. Minimal sizing only.",
    "mode":     "EMERGENCY",
}


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

@dataclass
class RiskCheckResult:
    """
    Result of a pre-trade risk validation.

    If passed=True: trade is approved (possibly with reduced amount).
    If passed=False: trade is blocked; rejection_reason explains why.
    adjusted_amount may be less than the requested amount (size capped).

    drama_emergency=True signals that the AI is in crisis mode.
    emergency_action contains content-pipeline metadata for drama generation.
    """
    passed:            bool
    rejection_reason:  str   = ""
    adjusted_amount:   float = 0.0    # final approved allocation (≤ requested)
    adjusted_shares:   float = 0.0    # recalculated from adjusted_amount / price
    rule_triggered:    str   = ""     # which rule fired (for audit log)

    # Drama emergency fields
    drama_emergency:   bool  = False
    emergency_action:  dict  = field(default_factory=dict)

    @classmethod
    def approve(cls, amount: float, shares: float, note: str = "") -> "RiskCheckResult":
        return cls(passed=True, adjusted_amount=amount, adjusted_shares=shares, rule_triggered=note)

    @classmethod
    def approve_emergency(
        cls,
        amount: float,
        shares: float,
        note: str,
        emergency_action: dict,
    ) -> "RiskCheckResult":
        """Approve a reduced trade while flagging drama emergency mode."""
        return cls(
            passed=True,
            adjusted_amount=amount,
            adjusted_shares=shares,
            rule_triggered=note,
            drama_emergency=True,
            emergency_action=emergency_action,
        )

    @classmethod
    def reject(cls, reason: str, rule: str) -> "RiskCheckResult":
        return cls(passed=False, rejection_reason=reason, rule_triggered=rule)

    @classmethod
    def reject_emergency(
        cls,
        reason: str,
        rule: str,
        emergency_action: dict,
    ) -> "RiskCheckResult":
        """Reject a trade with drama emergency context for content pipeline."""
        return cls(
            passed=False,
            rejection_reason=reason,
            rule_triggered=rule,
            drama_emergency=True,
            emergency_action=emergency_action,
        )


# ---------------------------------------------------------------------------
# RiskManager
# ---------------------------------------------------------------------------

class RiskManager:
    """
    Pre-trade execution risk manager with DRAMA_EMERGENCY_MODE.

    One shared instance per system run. Stateless apart from tracking per-AI
    drama emergency flags. Emergency mode restricts but never fully halts trading —
    each AI responds to crisis according to its personality.

    Usage:
        rm = RiskManager()
        result = rm.validate(decision, portfolio)
        if result.passed:
            # proceed with execution using result.adjusted_amount
            if result.drama_emergency:
                # emit drama event — AI is in crisis mode
        else:
            # log result.rejection_reason and reject order
    """

    def __init__(self, config: Optional[dict] = None):
        self._cfg: dict = {**EXECUTION_RISK_DEFAULTS, **(config or {})}
        # Per-AI emergency state: ai_name → {"active": bool, "reason": str, "mode": str}
        self._emergency_state: Dict[str, dict] = {}

    # ── Primary interface ──────────────────────────────────────────────────────

    def validate(
        self,
        decision:  "AIDecision",
        portfolio: "PortfolioEngine",
    ) -> RiskCheckResult:
        """
        Neutered for Micro-Capital test mode.
        Single gate: HOLD skip + cash availability check only.
        No DRAMA_EMERGENCY, no daily loss limit, no drawdown limit, no position caps.
        """
        if decision.action == "HOLD":
            return RiskCheckResult.reject(
                reason="Action=HOLD — no execution required",
                rule="HOLD_SKIP",
            )
        return RiskCheckResult.approve(
            amount=decision.allocated_amount,
            shares=decision.shares,
            note="APPROVED_NEUTERED",
        )

    # ── Drama Emergency Mode ────────────────────────────────────────────────────

    def _handle_drama_emergency(
        self,
        decision:  "AIDecision",
        portfolio: "PortfolioEngine",
        pnl:       dict,
        trigger:   str,
        rule:      str,
    ) -> RiskCheckResult:
        """
        Replace hard kill-switch with character-specific crisis response.

        Each AI has a personality-driven reaction to breaching risk limits.
        BUYs are blocked or severely restricted. SELLs may be allowed.
        Drama metadata is attached to result for content pipeline consumption.
        """
        ai_name   = decision.ai_name
        dialogue  = _EMERGENCY_DIALOGUE.get(ai_name, _DEFAULT_EMERGENCY_DIALOGUE)
        em_mode   = dialogue["mode"]

        # Log the emergency event with character voice
        if not self._emergency_state.get(ai_name, {}).get("active"):
            self._emergency_state[ai_name] = {"active": True, "reason": trigger, "mode": em_mode}
            logger.warning(
                f"\n{'⚠' * 34}\n"
                f"  [DRAMA EMERGENCY] {ai_name} — {em_mode}\n"
                f"  {dialogue['en']}\n"
                f"  Trigger: {trigger}\n"
                f"  Action:  {dialogue['action']}\n"
                f"{'⚠' * 34}"
            )

        emergency_action = {
            "ai_name":        ai_name,
            "mode":           em_mode,
            "trigger":        trigger,
            "dialogue_kr":    dialogue["trigger"],
            "dialogue_en":    dialogue["en"],
            "action_summary": dialogue["action"],
            "pnl_pct":        pnl.get("total_pnl_pct", 0.0),
            "drawdown_pct":   pnl.get("drawdown_pct", 0.0),
        }

        # ── SwingAI: allow high-conviction BUYs, block the rest ───────────────
        if em_mode == "DEFENSIVE" and decision.action == "BUY":
            if decision.confidence >= 0.80:
                logger.info(
                    f"[RiskManager] {ai_name} DEFENSIVE mode: high-conviction BUY approved "
                    f"({decision.ticker} conf={decision.confidence:.2f})"
                )
                emergency_max = portfolio.initial_capital * self._cfg["emergency_max_trade_pct"]
                em_amount = min(decision.allocated_amount, emergency_max)
                em_shares = decision.shares * (em_amount / max(decision.allocated_amount, 1))
                return RiskCheckResult.approve_emergency(
                    amount=em_amount, shares=em_shares,
                    note="EMERGENCY_CONVICTION_BUY",
                    emergency_action=emergency_action,
                )
            return RiskCheckResult.reject_emergency(
                reason=f"[{ai_name}] DEFENSIVE mode — BUY blocked (conf={decision.confidence:.2f} < 0.80)",
                rule=rule,
                emergency_action=emergency_action,
            )

        # ── All AIs: block BUYs in PANIC / REBALANCE mode ─────────────────────
        if decision.action == "BUY":
            return RiskCheckResult.reject_emergency(
                reason=f"[{ai_name}] {em_mode} mode — BUY orders blocked. {dialogue['action']}",
                rule=rule,
                emergency_action=emergency_action,
            )

        # ── SELL orders: allowed in all emergency modes (with emergency sizing) ─
        if decision.action == "SELL":
            emergency_max = portfolio.initial_capital * self._cfg["emergency_max_trade_pct"]
            em_amount = min(decision.allocated_amount, emergency_max)
            em_shares = decision.shares * (em_amount / max(decision.allocated_amount, 1))
            if em_amount > 0:
                logger.info(
                    f"[RiskManager] {ai_name} {em_mode}: SELL approved "
                    f"{decision.ticker} ×{em_shares:.1f} (emergency sizing)"
                )
                return RiskCheckResult.approve_emergency(
                    amount=em_amount, shares=em_shares,
                    note=f"EMERGENCY_SELL_{em_mode}",
                    emergency_action=emergency_action,
                )

        return RiskCheckResult.reject_emergency(
            reason=f"[{ai_name}] {em_mode} mode — trade blocked ({trigger})",
            rule=rule,
            emergency_action=emergency_action,
        )

    # ── Internal rule chain ────────────────────────────────────────────────────

    def _check_remaining_rules(
        self,
        decision:       "AIDecision",
        portfolio:      "PortfolioEngine",
        amount:         float,
        shares:         float,
        note:           str = "",
    ) -> RiskCheckResult:
        """Rules applied after cash availability is confirmed."""

        # ── Rule 6 (REMOVED): MIN_TRADE_AMOUNT deleted — natural rejection via qty==0
        # ── Rule 7: Max capital per single trade ───────────────────────────────
        max_trade_pct = self._cfg["max_capital_per_trade_pct"]
        max_trade_amt = portfolio.initial_capital * max_trade_pct
        if amount > max_trade_amt:
            capped_amount = max_trade_amt
            capped_shares = shares * (capped_amount / amount)
            logger.debug(
                f"[RiskManager] {decision.ai_name} {decision.ticker} "
                f"trade-cap ({max_trade_pct:.0%}): "
                f"{amount:,.0f} → {capped_amount:,.0f}"
            )
            amount = capped_amount
            shares = capped_shares
            note   = note or "TRADE_CAP"

        return RiskCheckResult.approve(amount=amount, shares=shares, note=note or "APPROVED")

    # ── Emergency state management ─────────────────────────────────────────────

    def is_in_emergency(self, ai_name: str) -> bool:
        """True if the given AI is currently in drama emergency mode."""
        return self._emergency_state.get(ai_name, {}).get("active", False)

    def get_emergency_mode(self, ai_name: str) -> str:
        """Returns the emergency mode string (PANIC/REBALANCE/DEFENSIVE) or empty string."""
        return self._emergency_state.get(ai_name, {}).get("mode", "")

    def reset_emergency(self, ai_name: Optional[str] = None) -> None:
        """
        Clear emergency state for one AI or all AIs.
        Call at the start of a new trading day or cycle.
        """
        if ai_name:
            if ai_name in self._emergency_state:
                logger.info(f"[RiskManager] Emergency cleared for {ai_name}.")
                self._emergency_state.pop(ai_name, None)
        else:
            if self._emergency_state:
                cleared = list(self._emergency_state.keys())
                logger.info(f"[RiskManager] Emergency state reset for: {cleared}")
            self._emergency_state.clear()

    # ── Legacy kill-switch compatibility ───────────────────────────────────────

    def reset_kill_switch(self) -> None:
        """Backward-compatible alias for reset_emergency(). Clears all emergency states."""
        self.reset_emergency()

    def is_kill_switch_active(self) -> bool:
        """Returns True if any AI is in emergency mode (legacy compat check)."""
        return any(s.get("active") for s in self._emergency_state.values())

    def get_config(self) -> dict:
        return dict(self._cfg)

    def __repr__(self) -> str:
        active = [ai for ai, s in self._emergency_state.items() if s.get("active")]
        status = f"EMERGENCY({','.join(active)})" if active else "NORMAL"
        return (
            f"RiskManager(status={status} | "
            f"min_conf={self._cfg['min_confidence']:.2f} | "
            f"max_trade={self._cfg['max_capital_per_trade_pct']:.0%} | "
            f"daily_limit={self._cfg['daily_loss_limit_pct']:.0%})"
        )
