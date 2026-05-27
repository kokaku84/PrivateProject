# ML Phase 6 Step 5 — Filter Integration Review
**Date**: 2026-05-18  
**Reviewed by**: Codex (via subagent)  
**Subject**: Z-score feature drift fix — `pipeline._inject_ml_features` → `ml_signal_filter._extract_features` parity

---

## Summary Verdict

5-step plan direction is correct, but Q1 and Steps 4/5 need modification.  
Critical bug: `feature_extractor.py` z-score sentinel handling creates an additional bug.

---

## Q1: NaN vs 0.0 fallback for z-features in live inference

**Recommendation: 0.0 fallback** (not NaN) for live `_extract_features()`.

Existing Phase 6 training data stored failure/insufficient-history cases as `0.0`.  
Using `NaN` in live inference causes XGB/LGBM to route via missing-value branches  
instead of the learned "near-zero" branches → distribution shift.  
For current model compatibility: use `0.0`.

**Do NOT add `0.0` to `_MISSING_SENTINELS`.** z-score `0.0` is a legitimate value  
(mean of the distribution). Marking it as sentinel would treat all mean-level observations as missing.

**Current additional bug**: `_MISSING_SENTINELS.get(col, -1.0)` default means  
z-feature values of exactly `-1.0` are treated as sentinel and imputed away.  
z-features should be excluded from sentinel validation/imputation in `feature_extractor.py`.

**Recommendations**:
- Current model/data: z-feature missing fallback = `0.0`
- No `0.0` sentinel in `_MISSING_SENTINELS`
- Exclude z-features from sentinel validation + imputation passes
- Long-term: add `*_available` flag OR use out-of-range sentinel like `999.0` starting from next retrain/schema version

**Root cause**: DB schema `NOT NULL DEFAULT 0.0` makes it impossible to distinguish  
"failed computation = 0.0" from "genuine mean z-score = 0.0" after the fact.

---

## Q2: Helper module placement

**Primary recommendation**: `src/features/zscore_helpers.py` (new package) — cleanest dependency graph.

**Among given options**: **Option A: `src/ml/zscore_helpers.py`** is most pragmatic.

Rationale:
- `src/data/snapshot_store.py` is I/O layer — mixing feature computation there violates single responsibility
- `src/utils` is too generic for ML-specific feature definitions
- `src/ml` is the natural home for "ML feature definitions"
- Constraint: the module must NOT import from `pipeline` or `ml_signal_filter` (no circular imports)

If `src/engine` importing from `src/ml` is architecturally undesirable in this codebase,  
create a new `src/features/` package as the long-term solution.

---

## Q3: Signature change for `_extract_features`

**Recommendation: Option C** — load `flow_history` once in `filter_ranked()`, pass explicitly.

Rationale:
- `filter_ranked()` is the batch entry point for the live filter
- History I/O should happen once per call, not per ticker
- `_extract_features()` stays a pure-input computation function (easier to test)
- Even with small ranked N (2-8 tickers), per-ticker 20-40 snapshot reads add unnecessary latency/I/O variability

**Signature change needed**:
```python
filter_ranked(..., flow_history: dict | None = None, entry_date_str: str | None = None)
```
`entry_date_str` must be passed because internal load is impossible without it.  
Both params are optional to preserve backward compatibility when caller already has history.

Also add `flow_history` param to `score_ticker()` so `_extract_features()` receives it explicitly.

---

## Q4: Drift detection unit test

**Approach**: Mock snapshot I/O, integration-style unit test in `tests/test_zscore_feature_parity.py`.

**Fixture structure**:
- `ticker = "005930"`
- Synthetic `daily_df`: 70+ days, columns `open/high/low/close/volume`
- `flow_history = {"005930": [(retail_net, foreign_net), ...]}` — 20+ days
- `today_flow = {"retail_net": ..., "foreign_net": ...}`
- Minimal fake `ctx` with `market_data`, `indicator_cache`, `weekly_data`, `fundamental_data`, `vix_proxy`, sector methods
- Fake `FillRecord` (or simple object with required attributes)
- Mock `db_manager.update_trade_pair_features` to capture stored payload

**Assertions**:
- Capture 4 z-features from `pipeline._inject_ml_features()` stored payload
- Compare with `MLSignalFilter._extract_features(..., flow_history=...)` result
- Use `pytest.approx(..., abs=1e-12)`

**I/O policy**: No real file reads in parity test. Mock `load_investor_flow` to return date-keyed dicts.  
Write separate pure-function tests for helpers (no I/O at all).

---

## 5-Step Plan Assessment

| Step | Verdict | Notes |
|------|---------|-------|
| Step 1 | **APPROVED with modification** | Separate "computation functions" from "snapshot loader". Computation functions must be pure (no I/O). |
| Step 2 | **APPROVED** | Verify history traversal order. Current code appends recent days first but comment says oldest-to-newest — confirm actual order before refactoring. |
| Step 3 | **APPROVED** | Fallback = `0.0`. Load flow_history once in `filter_ranked`, pass down. |
| Step 4 | **MODIFICATION NEEDED** | Don't rely only on fixed `FEATURE_COLS`. Build predict input per-model using `feature_names_in_`. For models without z-features in `feature_names_in_`, exclude those columns entirely (don't pass to model at all). |
| Step 5 | **APPROVED with note** | "Skip z-computation" = performance optimization only. More important: build per-model feature schema from `feature_names_in_`. Mixed-generation ensembles (xgb=new, lgbm=old) are a real risk. |

---

## New Risks Identified

1. **MLSignalFilter not connected to pipeline**: `rg` search found no call sites for `get_ml_filter()` / `filter_ranked()` in `src/`. If the live pipeline doesn't actually call the filter, this fix won't affect live behavior. Verify connection.

2. **Broader FEATURE_COLS schema drift**: `ml_signal_filter.FEATURE_COLS` and `feature_extractor` training feature list already diverge. Inference is missing `entry_vix_regime`, `entry_change_pct` family; training adds `_DERIVED_FEATURES`. Fixing z-scores alone won't eliminate overall schema drift.

3. **DB irreversibility**: `NOT NULL DEFAULT 0.0` schema means z-feature availability cannot be recovered post-hoc for existing rows.

4. **`entry_retail_chase_pressure` naming misleading**: Code computes `retail_z * (gap_up + prev5d_clipped)` — this is NOT a z-normalized value. The name implies a z-score but it's a raw product. Clarify naming/docstring.

---

## Estimated Effort

| Task | Hours |
|------|-------|
| Helper separation + pipeline refactor | 2-3h |
| Live extraction + flow_history passing | 2-3h |
| Schema handling / model compatibility | 2-4h |
| Sentinel/fill-rate fix in feature_extractor | 1-2h |
| Parity + unit tests | 3-5h |
| Validation / regression check | 1-2h |
| **Total** | **11-19h (~1.5-2 days)** |
