# P53 2x Duplication Bug Investigation

Date: 2026-05-20
Investigator: general-purpose subagent + Codex CLI

---

## Symptom Summary

- ALL 4 AIs (EmotionalAI/HunterAI/SwingAI/StatisticalAI) produce EXACTLY 2x trades
- Only when `EMO_MAX_HOLD_DAYS=3` (P50 active)
- Normal with `EMO_MAX_HOLD_DAYS=1`
- 30-minute wall-clock gap between first and second BUY batch (13:18 vs 13:48)
- Same tickers affected across all AIs on same day (e.g., BEAR1 2023-10-10, ticker 010950)

---

## Codex Diagnosis (primary)

Codex CLI confirmed: the in-process session guards (_session_state, _day_claimed, _executed)
are **instance-level** guards only. They do NOT survive across process boundaries.

If the same BACKTEST_DATE subprocess runs twice, all guards reset because:
- `run_trading_day()` line 1836: `self._day_claimed = {a: set() for a in self._traders}` resets on each call
- `run_session()` line 806: `_session_state` guard only prevents re-run within the same Pipeline instance
- `_apply_buy()` (portfolio_engine.py:192) does NOT reject duplicate BUY — it average-in merges positions

---

## Root Cause (Primary): Process-Level Duplication

**The most likely trigger**: `_restore_portfolio_from_db()` (pipeline.py:607) is called during
`Pipeline.__init__` and checks `has_trades_today(_today)`.

When `EMO_MAX_HOLD_DAYS=3`:
- EmotionalAI positions are NOT force-closed at EOD (get_mandatory_close_ais returns {"HunterAI"} only)
- However, `_run_intraday_position_management` calls `simulate_emotional_exit` with TIME_CUT disabled,
  which returns `EOD_CLOSE` (last bar close) — effectively closing the position intraday anyway
- This creates an inconsistency: _force_eod_close skips EmotionalAI, but intraday mgmt closes it

**Key code paths**:

### Cause 1: simulate_emotional_exit returns EOD_CLOSE when EMO_MAX_HOLD_DAYS=3

execution_simulator.py:629-643:
```python
# TIME_CUT is only applied when EMO_MAX_HOLD_DAYS <= 1
_tc_max_hold = int(getattr(_settings_p50_tc, "EMO_MAX_HOLD_DAYS", 1))
if _tc_max_hold <= 1 and hasattr(ts, "hour"):
    if ts.hour > cutoff_h or ...:
        return bar_close, "Trigger: TIME_CUT | ..."
```
When EMO_MAX_HOLD_DAYS=3, TIME_CUT is skipped but the function falls through to:
```python
# line 780-787
last_close = float(full_bars["close"].iloc[-1])
return last_close, "Trigger: EOD_CLOSE | ..."
```
This means _run_intraday_position_management SELLS EmotionalAI positions using EOD_CLOSE
even when multi-day hold is intended. The position is closed on day D (not carried over).

### Cause 2: Inconsistency between _force_eod_close and _run_intraday_position_management

- `_force_eod_close` (pipeline.py:3242): calls `get_mandatory_close_ais()` → returns `{"HunterAI"}` when EMO_MAX_HOLD_DAYS=3
  → EmotionalAI skipped from EOD force-close (CORRECT for multi-day hold)
- `_run_intraday_position_management` (pipeline.py:2731): calls `simulate_emotional_exit` which
  returns EOD_CLOSE unconditionally → EmotionalAI SOLD on same day (WRONG for multi-day hold)

### Cause 3: No DB-level BUY idempotency key

database_manager.py:565-580 (insert_trade):
- `trade_history` table has NO UNIQUE constraint on `(trade_date, ai_name, ticker, action)`
- Any process-level re-run produces duplicate DB entries without rejection

### Cause 4: _day_claimed does NOT survive process restart

- Resides in Pipeline instance memory only
- If `_run_date.py` subprocess is invoked twice for the same BACKTEST_DATE:
  - Second Pipeline() sees previous BUY records in DB → `_is_rerun=True`
  - `delete_trades_today(_today)` removes first run's BUY records
  - `_day_claimed` is empty → AFTERNOON BUY proceeds as if MORNING never happened

---

## Why Only EMO_MAX_HOLD_DAYS=3?

With `EMO_MAX_HOLD_DAYS=1`:
- EmotionalAI is in MANDATORY_CLOSE_AIs → `_force_eod_close` closes it
- `simulate_emotional_exit` fires TIME_CUT at 15:20 → clean daily close
- No residual state issues between days

With `EMO_MAX_HOLD_DAYS=3`:
- EmotionalAI excluded from `_force_eod_close` but `simulate_emotional_exit` still fires `EOD_CLOSE`
- Position IS closed but via the intraday path, not the EOD path
- This may create a state where DB records from _run_intraday_management and the
  subsequent `has_trades_today` check interact unexpectedly in certain batch retry scenarios
- The 30-minute wall-clock gap strongly suggests the entire pipeline ran TWICE for the same date

---

## Files and Lines to Fix

### Fix 1 (Critical): simulate_emotional_exit — skip EOD_CLOSE when EMO_MAX_HOLD_DAYS > 1

`src/engine/execution_simulator.py` line 780-787:

CURRENT (wrong for multi-day hold):
```python
# Falls through to EOD_CLOSE regardless of EMO_MAX_HOLD_DAYS
last_close = float(full_bars["close"].iloc[-1])
return last_close, "Trigger: EOD_CLOSE | ..."
```

PROPOSED FIX:
```python
# If multi-day hold is active, do NOT force close via intraday simulation
try:
    from src.config import settings as _s_eod
    _mhd = int(getattr(_s_eod, "EMO_MAX_HOLD_DAYS", 1))
except Exception:
    _mhd = 1
if _mhd > 1:
    # Return sentinel: no intraday exit — let _check_emotional_exits handle it
    return entry_price, (
        "Trigger: HOLD_OVER | Stance: HOLD | "
        "Detail: EMO_MAX_HOLD_DAYS>1, carry position to next day"
    )
last_close = float(full_bars["close"].iloc[-1])
return last_close, "Trigger: EOD_CLOSE | ..."
```

### Fix 2 (Critical): _run_intraday_position_management — skip SELL for HOLD_OVER trigger

`src/engine/pipeline.py` around line 2990-3016:

After `exit_price, exit_reason = self._execution_simulator.simulate_emotional_exit(...)`:
```python
# Skip SELL execution if trigger is HOLD_OVER (multi-day carry)
trigger = exit_reason.split("|")[0].replace("Trigger:", "").strip()
if trigger == "HOLD_OVER":
    logger.info(f"[IntraDayMgmt] EmotionalAI {ticker} HOLD_OVER — carrying to next day")
    continue
```

### Fix 3 (Defense): DB-level idempotency for BUY trades

`src/data/database_manager.py` — add UNIQUE constraint or INSERT OR IGNORE:

```sql
-- Add to table schema (migration required)
CREATE UNIQUE INDEX IF NOT EXISTS ux_trade_day_ai_ticker_action
    ON trade_history(trade_date, ai_name, ticker, action, session);
```
Or use `INSERT OR IGNORE` in `insert_trade` method.

### Fix 4 (Secondary): _run_intraday_position_management guard for EmotionalAI multi-day

`src/engine/pipeline.py` line 2763-2767:
Currently processes all EmotionalAI+HunterAI BUY fills.
Add guard: if `EMO_MAX_HOLD_DAYS > 1`, skip EmotionalAI from intraday SELL simulation entirely:

```python
for fill in morning_fills:
    if not fill.success or fill.action != "BUY":
        continue
    if fill.ai_name == "HunterAI":
        pass  # always process HunterAI
    elif fill.ai_name == "EmotionalAI":
        try:
            from src.config import settings as _s_imo
            if int(getattr(_s_imo, "EMO_MAX_HOLD_DAYS", 1)) > 1:
                continue  # multi-day hold: skip intraday exit, use _check_emotional_exits
        except Exception:
            pass
    else:
        continue  # other AIs not processed here
```

---

## Regression Prevention

1. Add assertion in `_run_intraday_position_management`: if `trigger == "HOLD_OVER"`, ensure
   no SELL candidate is created for EmotionalAI.
2. Add DB test: after backtest, verify `SELECT COUNT(*) FROM trade_history WHERE action='BUY'
   GROUP BY trade_date, ai_name, ticker HAVING COUNT(*) > 1` returns 0 rows.
3. Add integration test: run same date twice in succession and verify trade count is NOT doubled.

---

## Codex Notes

Codex was consulted (read-only mode). Key Codex insights:
- "정확한 중복 메커니즘은 Pipeline() 재생성 또는 run_trading_day() 재호출 → day_claimed 가드
  초기화 → 같은 BUY 후보 재claim → _apply_buy() 실행 → average-in"
- "가장 좋은 방어선은 DB에 BUY idempotency key를 두는 것"
- Codex confirmed Q1-Q3 are NOT direct causes (MANDATORY_CLOSE_AIs, _check_emotional_exits,
  simulate_hunter_exit signature — none of these directly produce BUY duplication)
