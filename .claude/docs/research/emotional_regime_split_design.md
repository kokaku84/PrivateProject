# EmotionalAI Regime-Split Architecture Design
**Date:** 2026-05-21  
**Source:** Codex gpt-5.5 (16,021 tokens)  
**Task:** Design for splitting EmotionalAI single-function into BEAR/NEUTRAL/BULL handlers

---

## Premise

- EmotionalAI maintains **one capital pool** (inviolable).
- Split is **logic-only** (regime-specific decision functions), NOT capital allocation.
- Core goal: prevent BULL parameter changes from implicitly polluting BEAR/NEUTRAL logic.

---

## 1. Architecture Proposal

### Keep Common (shared across all regimes)
- Single EmotionalAI portfolio / cash / exposure accounting
- Order execution, fill, commission, slippage, position state management
- Sizing modulator: `KOSPI 5d + NDX overnight`
- Williams %R intraday peak exit: `profit >= 6%`
- `trail_a = 0.40`
- Common risk limits: max positions, max daily loss, liquidity filter

### Split Per-Regime

**Signal ranking**
- BEAR: OBV divergence ranking explicitly applied
- NEUTRAL: existing SIDEWAYS/mean-reversion or balanced ranking
- BULL: momentum/strength ranking + `RSI < 60` SURVIVAL_PICK guard

**SL/TP/trailing**
- BEAR: `SL=0.4*ATR`, `TP=3.5*ATR`, `trail=1.5%`
- NEUTRAL: `SL=0.6*ATR`, `TP=3.0*ATR`, `trail=2.0%`
- BULL: `SL=1.0*ATR`, `TP=4.0*ATR`, `trail=5.0%`

**Entry guards**
- BULL: `BULL + RSI < 60 => SURVIVAL_PICK`
- BEAR: liquidity/OBV divergence confirmation (enhancement possible)
- NEUTRAL: minimum split to avoid overfitting

**Exit policy extension**
- Williams %R 6% exit stays common
- Regime-specific additional exits added only as hooks when needed

### Recommended top-level structure:
```text
handle_emotional_ai()
  regime = classify_emotional_regime(_gidx_emo)
  context = build_common_context(...)
  if regime == BEAR:
      return handle_BEAR(context)
  if regime == NEUTRAL:
      return handle_NEUTRAL(context)
  return handle_BULL(context)
```

---

## 2. Function Signatures

```python
from dataclasses import dataclass
from enum import Enum
from typing import Sequence


class EmotionalRegime(Enum):
    BEAR = "BEAR"
    NEUTRAL = "NEUTRAL"
    BULL = "BULL"


@dataclass(frozen=True)
class EmotionalContext:
    trade_date: str
    gidx_emo: float
    market_snapshot: "MarketSnapshot"
    candidates: Sequence["StockCandidate"]
    positions: Sequence["Position"]
    portfolio: "PortfolioState"
    risk_state: "RiskState"


@dataclass(frozen=True)
class RegimeLevers:
    sl_atr_mult: float
    tp_atr_mult: float
    trail_pct: float
    trail_a: float = 0.40


@dataclass(frozen=True)
class EmotionalDecision:
    orders: Sequence["OrderIntent"]
    exits: Sequence["ExitIntent"]
    diagnostics: dict[str, float | str | int]


def classify_emotional_regime(gidx_emo: float) -> EmotionalRegime: ...
def handle_emotional_ai(context: EmotionalContext) -> EmotionalDecision: ...
def handle_BEAR(context: EmotionalContext) -> EmotionalDecision: ...
def handle_NEUTRAL(context: EmotionalContext) -> EmotionalDecision: ...
def handle_BULL(context: EmotionalContext) -> EmotionalDecision: ...

def rank_bear_candidates(
    candidates: Sequence["StockCandidate"],
    market_snapshot: "MarketSnapshot",
) -> Sequence["StockCandidate"]: ...

def rank_neutral_candidates(
    candidates: Sequence["StockCandidate"],
    market_snapshot: "MarketSnapshot",
) -> Sequence["StockCandidate"]: ...

def rank_bull_candidates(
    candidates: Sequence["StockCandidate"],
    market_snapshot: "MarketSnapshot",
) -> Sequence["StockCandidate"]: ...

def apply_common_sizing(
    ranked_candidates: Sequence["StockCandidate"],
    portfolio: "PortfolioState",
    market_snapshot: "MarketSnapshot",
) -> Sequence["SizedCandidate"]: ...

def build_regime_orders(
    sized_candidates: Sequence["SizedCandidate"],
    levers: RegimeLevers,
    context: EmotionalContext,
) -> Sequence["OrderIntent"]: ...

def build_common_exits(
    positions: Sequence["Position"],
    context: EmotionalContext,
) -> Sequence["ExitIntent"]: ...
```

Key: `handle_BEAR/NEUTRAL/BULL` does NOT split capital — it reads from the common `portfolio` state and generates order candidates from the same pool.

---

## 3. Migration Plan

**Phase 1: Wrapper split only**
- Keep existing monolithic function intact.
- Add `classify_emotional_regime()`.
- `handle_BEAR/NEUTRAL/BULL()` start as thin wrappers that just pass levers to existing function.
- Goal: results nearly identical to current. This phase validates structural change only.

**Phase 2: SL/TP/trail separation**
- Constant-ize regime-specific `RegimeLevers`.
- Remove existing `_gidx_emo` threshold branch; move into each handler.
- Add exit parameter regression tests per BEAR/NEUTRAL/BULL.

**Phase 3: ranking/guard separation**
- BEAR: OBV divergence ranking becomes independent.
- BULL: `RSI < 60 SURVIVAL_PICK` guard becomes independent.
- NEUTRAL: minimum changes. Most conservative (SIDEWAYS PF regression is frequent).

---

## 4. Cascading Mitigation

**Single capital invariant test**
- Fixed test: EmotionalAI cash + holdings + pending orders use the same accounting model before and after regime split.

**Decision log fixation**
- Daily log fields:
  - regime, ranked symbols, selected entries, rejected reason
  - cash before/after, exit reason
- Enables immediate tracing of which SIDEWAYS-month date had cash timing change when BULL sl_mult was modified.

**Entry budget: throttle only, never split**
- Forbidden: "BEAR capital 30%" type allocation
- Instead: use execution constraints from common pool:
  - `max_new_positions_per_day`, `max_emotional_exposure`, `cooldown_after_exit`

**NEUTRAL protection**
- When tuning BULL levers, NEUTRAL/SIDEWAYS months must be mandatory gate.
- Even if BULL PF improves, reject if SIDEWAYS PF degrades beyond threshold.

**Exit timing sensitivity report**
- Cascading almost always: exit timing -> cash availability -> next entry change
- Track alongside monthly PF: `cash_availability_delta`, `entry_date_drift`, `symbol_replacement_count`

---

## 5. 9-Month Validation Protocol

Each phase uses identical 9-month validation:

**Dataset**
- BEAR: 3 months (2023-10, 2024-01, 2024-11)
- BULL: 3 months (2024-06, 2023-11, 2024-03)
- SIDEWAYS/NEUTRAL: 3 months (2024-07, 2024-04, 2023-07)

**Phase 1 acceptance**
- vs. existing monolithic function:
  - total return diff: nearly 0
  - trade count diff: nearly 0
  - entry/exit date drift: explainable
- Goal: behavior preservation, NOT performance improvement

**Phase 2 acceptance**
- Verify regime-specific SL/TP/trail is applied
- Changing BEAR levers only should NOT directly change BULL handler results
- Pre-define SIDEWAYS PF regression thresholds:
  - PF degradation > 5%: reject
  - MDD worsening > 10%: reject

**Phase 3 acceptance**
- BEAR months: OBV divergence selected ratio increases; PF/MDD improves or losses bounded
- BULL months: BULL+RSI<60 guard activation logged; upside capture not excessively impacted
- SIDEWAYS months: most important guardrail — PF, trade count, cash timing drift, replacement count within tolerance

**Common report fields:**
```text
month, regime_bucket, return, pf, mdd, win_rate,
trade_count, avg_holding_days,
entry_drift_count, exit_reason_counts,
cash_unavailable_days, symbol_replacement_count
```

---

## 6. Complexity vs Benefit — When to Stop Splitting

**Worth splitting:**
- Regime-specific levers (SL/TP/trail)
- Signal ranking
- Entry guards
- Regime-specific diagnostics

**Do NOT split yet:**
- Portfolio accounting
- Sizing modulator
- Common exits
- Execution model
- Cash reservation

**Stop criteria:**
- Stop if handlers start copy-pasting the same code
- Stop if regime-specific performance differences cannot be stably reproduced in validation
- If SIDEWAYS PF keeps being sacrificed: analyze common cash timing constraints FIRST, don't expand BULL tuning
- If a new regime hook adds only drift (no explainable gain) across 9-month validation: remove it

**Final recommendation:** Split only `SL/TP/trail + ranking + BULL guard`. Keep capital/sizing/execution common. This enables regime-specific lever tuning while keeping cascading traceable.
