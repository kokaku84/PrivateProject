# P5 AFTERNOON Macro Fix Review

**Date**: 2026-05-18  
**Codex session**: 019e383f-0360-7600-b529-35c28219ebd8  
**Tokens used**: 51,831

## Bug Summary

Phase 5 added 8 macro env fields to GlobalMarketContext (vix_level, vix_delta_1d,
usdkrw_level, usdkrw_delta_1d, us10y_level, us10y_delta_bp, nvda_overnight_ret,
usdjpy_delta_1d_pct). The macro_env loading block (lines 1071-1093) and P4-alt
flow_breadth block (lines 1095-1121) are inside `if session == "MORNING":` — so
AFTERNOON sessions always get default (None/-1.0) values. Root cause: refresh()
returns a fresh GlobalMarketContext each call, and the macro load only runs once.

## Codex Verdicts

### Q1. Performance (AFTERNOON re-fetch adds ~2 sec / 5 HTTP calls)
**ACCEPTABLE**. The cost of doubled daily HTTP calls is far outweighed by the data
quality damage: all AFTERNOON trades in the ML training DB have sentinel/default
macro features. When refresh() returns a fresh context per session, session-level
context completeness must take priority over HTTP savings.

### Q2. Alternative: persist MORNING values on SessionController instance
**NOT RECOMMENDED**. Reduces HTTP cost but weakens the fresh-context contract.
Risks stale or incorrect values at date/session/backtest-loop boundaries. If
caching is needed, prefer a date-based cache inside load_macro_env() or the
snapshot store — not instance state on the Pipeline/SessionController.

### Q3. Other Phase 5/6 fields missing from AFTERNOON ctx
**Confirmed missing** (same MORNING-only guard):
- `market_retail_intensity` / `market_foreign_intensity` (P4-alt flow_breadth block, lines 1095-1121) — must move outside too
- All 8 macro_env fields (lines 1071-1093)

**env_regime auto-fixes when macro_env is fixed**:
`classify_env_regime(ctx)` in src/strategies/emotional.py:106 reads vix_level,
vix_delta_1d, usdkrw_level at runtime from ctx — it is NOT a stored GlobalMarketContext
field. So once macro_env fields are populated in AFTERNOON ctx, env_regime
classification automatically works correctly.

**Correctly MORNING-only** (no change needed):
- weekly_data (weekly/quarterly cadence)
- fundamental_data (quarterly cadence)
- legacy vix_proxy via load_vix_for_date (separate field; has its own path through refresh())
- opening RVOL (MORNING-only by design; HunterAI intraday momentum)

## Approved Fix Approach

**Option A: Move macro_env + flow_breadth blocks OUTSIDE `if session == "MORNING":`**

This is the simplest fix, matches the fresh-context contract, and definitively
eliminates the data quality corruption.

**Critical implementation detail from Codex**: When moving the blocks outside,
`_env_date_str` must be defined as a common date variable BEFORE the macro_env try
block. Currently it is defined inside the MORNING block at line 1075. If left as-is
after the move, flow_breadth (which also uses `_env_date_str` at line 1098) would
silently fail whenever macro_env raises an exception, because `_env_date_str` would
be undefined. The fix:

```python
# Before the MORNING block (or just above macro_env try), define date string:
import datetime as _dt_macro
from src.config import settings as _cfg_macro
_bd_macro = getattr(_cfg_macro, "BACKTEST_DATE", None)
_env_date_str = (
    _bd_macro.isoformat() if _bd_macro else _dt_macro.date.today().isoformat()
)

# Then the macro_env try and flow_breadth try blocks can both reference _env_date_str
# regardless of whether the other block succeeded.
```

## Files to Modify

- `src/engine/pipeline.py` lines 1071-1121: move macro_env + flow_breadth blocks
  outside `if session == "MORNING":`, and hoist `_env_date_str` definition above them.
