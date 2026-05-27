# ML Phase 5+ Plan — Codex Design Output
> Generated: 2026-05-15 | Codex model: gpt-5.5 | Session: 019e2bfa-1d34-7022-bae6-c2227038a5d0

## Prioritization Conclusion

**Ship Phase 5 first.** Reason: Current AUC=0.706 cannot be trusted without purged walk-forward validation.
All downstream improvements (threshold tuning, label redesign, feature expansion) are built on this baseline.
If leakage exists, every subsequent parameter chosen is overfit to the validation set, not production.
Macro features are low-cost to add in the same iteration — start capturing at BUY immediately so data accumulates.

---

## Phase 5 — Purged Walk-Forward + Macro Feature Capture

**Objective**
Verify that the ensemble AUC/threshold is not inflated by horizon leakage, and integrate the new macro
regime signals into ML-learnable entry snapshots.

**Deliverables**
- `src/data/database_manager.py`: add `trade_pairs` entry macro columns
- `src/engine/pipeline.py`: extend `_inject_ml_features()` to snapshot macro at BUY time
- `src/engine/ml_signal_filter.py`: extend `FEATURE_COLUMNS` and default fills
- `src/ml/walk_forward.py`: enforce `exit_date` purge + embargo in existing walk-forward
- `src/ml/validation_gates.py`: fixed 9-month standard validation report output

```python
# database_manager.py — append to _ENTRY_COLUMNS
_ENTRY_COLUMNS += [
    ("entry_vix_level",                "REAL NOT NULL DEFAULT -1.0"),
    ("entry_vix_delta_1d",             "REAL NOT NULL DEFAULT 0.0"),
    ("entry_usdkrw_level",             "REAL NOT NULL DEFAULT -1.0"),
    ("entry_usdkrw_delta_1d",          "REAL NOT NULL DEFAULT 0.0"),
    ("entry_us10y_level",              "REAL NOT NULL DEFAULT -1.0"),
    ("entry_us10y_delta_bp",           "REAL NOT NULL DEFAULT 0.0"),
    ("entry_nvda_overnight_ret",       "REAL NOT NULL DEFAULT 0.0"),
    ("entry_usdjpy_delta_1d_pct",      "REAL NOT NULL DEFAULT 0.0"),
    ("entry_market_retail_intensity",  "REAL NOT NULL DEFAULT 0.0"),
    ("entry_market_foreign_intensity", "REAL NOT NULL DEFAULT 0.0"),
    ("entry_fomc_impact_day",          "INTEGER NOT NULL DEFAULT 0"),
]
```

**Expected impact**
Core ROI of Phase 5 is *bias removal*, not direct PnL lift.
Expected validated AUC re-evaluation: -0.03 to +0.01 (revealing true baseline).
Macro features begin accumulating for Phase 6 use; no immediate PnL change expected.
Risk-off loss reduction possible from Phase 6 onwards.

**Effort**: 1–2 weeks

**Risks / Dependencies**
- Macro historical backfill required (2023–2026 daily macro table or deterministic backfill script)
- Without backfill, new macro columns default to -1.0 / 0.0 and are not usable for retraining immediately

**Verification Protocol**
- 9-month BEAR/BULL/SIDEWAYS fixed validation set
- Rolling train window, next-month test
- Purge rule: remove train samples where `exit_date >= test_entry_start`
- Report per-AI: AUC, precision@trade, selected trade count, CAGR proxy, max drawdown, BEAR month loss

---

## Phase 6 — Regime-Dependent Thresholds + EmotionalAI Filter Replacement

**Objective**
Replace single `thr=0.40` with regime-aware thresholds to cut tail losses in BEAR/risk-off regimes.
Remove EmotionalAI's 3 zero-fire hand-crafted filters and replace with ML-learnable z-score rolling features.

**Deliverables**
- `src/ml/threshold_optimizer.py`: regime-segmented threshold grid search
- `src/engine/ml_signal_filter.py`: `ctx.env_regime` or entry macro based threshold routing
- `src/strategies/emotional.py`: disable / remove 0-fire filters (Retail Chase Trap, Gap Reaction, Inst Bonus)
- New features to capture:
  - `entry_retail_flow_z20`
  - `entry_foreign_flow_z20`
  - `entry_gap_reversal_z60`
  - `entry_retail_chase_pressure`

```python
# ml_signal_filter.py
REGIME_THRESHOLDS = {
    "risk_off": 0.55,
    "neutral":  0.42,
    "risk_on":  0.36,
}

def resolve_ml_threshold(ai_name: str, regime: str) -> float:
    if ai_name == "StatisticalAI":
        return REGIME_THRESHOLDS.get(regime, 0.42)
    return AI_DEFAULT_THRESHOLDS[ai_name]
```

**Expected impact**
KR market is more responsive to regime gate than to label redesign (triple-barrier).
Rationale: 4 AIs already use entry rule + ML score, and the biggest loss source is regime mismatch at entry.
Expected: BEAR month max loss -10–25%, trade count -5–15%, overall PnL **+3–8%** net.
AUC delta likely neutral (thresholds are post-model; label unchanged).

**Effort**: 1–2 weeks

**Risks / Dependencies**
- Regime classification must not be too noisy; restrict to 3 levels (risk_off / neutral / risk_on) only
- Threshold selection must be done per train fold; must not be selected on test fold
- EmotionalAI filter removal: verify trade count does not collapse; confirm feature importance of new z-score features

**Verification Protocol**
- Same purged walk-forward protocol from Phase 5
- Pass criteria: BEAR 3-month drawdown improved in ≥2 of 3 BEAR months; overall selected PnL not degraded
- EmotionalAI: confirm 0-fire rules removed; check feature importance of replacement features; verify trade count stable

---

## Phase 7 — Triple-Barrier Labels + Cross-Sectional Dependence Control

**Objective**
Replace simple binary PnL label with volatility-scaled triple-barrier outcomes (Lopez de Prado method).
Simultaneously address KR theme/sector clustering bias in random train/test splits.

**Deliverables**
- NEW `src/ml/labeling.py`: triple-barrier label generation
- `src/ml/dataset_builder.py`: `label_mode={pnl_binary, triple_barrier}` config support
- `src/ml/purged_cv.py`: sector/theme group embargo option
- `src/ml/train_xgb.py`, `src/ml/train_lgbm.py`: label mode CLI/config parameter

```python
# labeling.py — triple-barrier construction
def compute_triple_barrier_label(
    entry_price: float,
    entry_atr_pct: float,
    exit_prices: pd.Series,
    entry_date: pd.Timestamp,
    k_tp: float = 2.0,
    k_sl: float = 1.0,
    max_hold_days: int = 10,
) -> int:
    upper = entry_price * (1.0 + k_tp * entry_atr_pct)
    lower = entry_price * (1.0 - k_sl * entry_atr_pct)
    vertical_barrier = entry_date + pd.Timedelta(days=max_hold_days)
    # return 1 (TP hit), -1 (SL hit), 0 (vertical barrier)
    ...
```

**Expected impact**
AUC may not improve vs binary PnL label — calibration and sizing quality are the expected gains.
Expected: AUC -0.02 to +0.02, PnL **+2–6%**, MAE / tail risk improvement.
Cross-sectional control reduces overfitting risk; PnL improvement is risk-adjusted (capacity preservation), not alpha generation.

**Effort**: 2–3 weeks

**Risks / Dependencies**
- Daily bar data means exact intraday barrier hit order is ambiguous — need explicit TP/SL simultaneous-hit policy
- 5k–10k samples: 3-class label may be insufficient; start with binary meta-label (TP hit vs other)
- Sector/theme clustering requires a `ticker → sector/theme` mapping table

**Verification Protocol**
- A/B: existing PnL binary label vs triple-barrier label, same walk-forward folds
- 9-month OOS + next-month rolling
- Sector/theme leave-one-cluster-stressed validation
- Pass criteria: OOS PnL or BEAR drawdown clearly improved in ≥1 metric; trade count not collapsing >30%

---

## Key Questions — Codex Answers

**A. Should new macro features be added to trade_pairs and used as ML features?**
YES. Stop computing them only inside `ctx` and start capturing `entry_*` snapshots in `trade_pairs`.
The backfill script can be deferred; start capture immediately so data accumulates.
Model inclusion is deferred until enough post-capture rows exist.

**B. Is Purged Walk-Forward a Phase 5 priority or can it wait?**
Phase 5 priority — CANNOT wait.
Deferring means AUC=0.706 may have horizon leakage. Training threshold/label changes on a leaky
validation set risks choosing parameters optimized for the test set rather than production.

**C. Regime-dependent thresholds vs Triple-Barrier labels — which first?**
**Regime thresholds ship first (Phase 6), Triple-Barrier deferred to Phase 7.**
KR market is sensitive to USD/KRW, US supply, semiconductor proxy, FOMC shock.
Regime gating delivers faster PnL lift than label redesign.

**D. EmotionalAI 0-fire filters — remove or replace?**
**Remove and replace with ML features.**
0-fire rule = zero explainability + zero performance contribution. Replace with rolling z-score features
(`entry_retail_flow_z20`, `entry_foreign_flow_z20`, `entry_gap_reversal_z60`) so ML learns the signal.

**E. Cross-sectional dependence: how serious in KR market?**
Serious — KR theme momentum is strong, so same-theme same-date tickers are NOT independent samples.
Mitigation: (1) sector/theme group + entry_date cluster + embargo in purged_cv.py (Phase 7),
(2) sector exposure cap in capacity/sizing (addresses the risk at the trading level in parallel).
Cross-sectional fix is Phase 7, not blocking Phase 5/6.

---

## Shipment Order

| Phase | Ship order | Effort | Key win |
|-------|-----------|--------|---------|
| Phase 5 | FIRST | 1–2 weeks | Validate AUC, capture macro features |
| Phase 6 | SECOND | 1–2 weeks | BEAR loss reduction via regime thresholds |
| Phase 7 | THIRD | 2–3 weeks | Label quality + CV bias reduction |
