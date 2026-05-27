# ML Phase 7: Triple-Barrier Labels + Cross-Sectional Dependence Control
## Codex Design Consultation — 2026-05-17

---

## Q1: Daily Bar Ambiguity Policy (TP & SL Same Day)

**Verdict: Option A — SL wins (worst-case)**

Rationale: we are training a meta-labeler, not computing realized PnL.
False positives in training are more damaging (model learns "high confidence" for trades that actually failed).
KR market has wide daily swings (5-10%), making same-day ambiguity common especially for HunterAI.
Worst-case preserves conservative calibration of confidence threshold.

Implementation: `if day_high >= tp_price AND day_low <= sl_price → label AMBIGUOUS_SL_FIRST`

---

## Q2: Per-AI Hyperparameters

| AI | k_tp | k_sl | max_hold_days | Notes |
|----|------|------|----------------|-------|
| StatisticalAI | 2.0× | 1.5× | 3 | Mean-reversion: tight TP, tight SL |
| HunterAI | 1.5× | 1.2× | 2 | Breakout: fast exit, tight barrier |
| SwingAI | 3.0× | 2.0× | 12 | Trend: wide room, longer timeout |
| EmotionalAI | 2.5× | 1.8× | 6 | Moderate; sentiment-driven |

Formula: `tp_price = entry_price * (1 + k_tp * entry_atr_pct / 100)`

---

## Q3: Label Semantics for Small Samples

**Verdict: Binary only for MVP. 3-class diagnostic only for StatisticalAI.**

Minimum viable class sizes for 3-class XGBoost: absolute min 200/class, recommended 300-500/class.

- **StatisticalAI ~1700**: 3-class experimentally feasible but start with binary for production. Use 3-class as diagnostic model only.
- **SwingAI ~800**: Binary recommended. timeout class likely imbalanced.
- **HunterAI ~600**: Binary only. Daily bar noise makes 3-class labels unreliable for 45-min real hold.
- **EmotionalAI ~500**: Binary only. ~100-150 per class → model will memorize regime/sector noise.

---

## Q4: Volatility Scaling with entry_atr_pct

Formula is correct: `tp = entry_price * (1 + k_tp * entry_atr_pct / 100)`

Fallback chain for NULL/zero/out-of-range ATR (valid range: 0.3% – 20.0%):
1. entry_atr_pct valid → use directly
2. Invalid → recompute from daily OHLCV (14-day ATR% before entry_date)
3. OHLCV unavailable → use AI-specific median fallback (StatAI: 2.0%, HunterAI: 3.0%, SwingAI: 2.2%, EmoAI: 2.5%)
4. Still unavailable → exclude sample, mark `tb_quality="missing_atr"`

**Do NOT add `atr_fallback_used` as a model feature** — store as metadata only to avoid learning data-collection quality.

---

## Q5: Retroactive Label Computation

**Verdict: Retroactive computation is feasible. No full backtest rerun needed.**

Requirements: ticker, entry_date, entry_price, entry_atr_pct in trade_pairs + daily OHLCV for each ticker.

New columns to add to trade_pairs (or a separate label cache table):
```
tb_label            -- 0/1 binary (or 0/1/-1 for 3-class)
tb_event            -- TP_HIT / SL_HIT / TIME_EXIT / AMBIGUOUS_SL_FIRST / MISSING_PATH
tb_touch_date
tb_days_to_event
tb_tp_price
tb_sl_price
tb_atr_pct_used
tb_quality          -- ok / missing_atr / missing_ohlcv / ambiguous
```

Path starts from entry_date (include entry day H/L if entry_price confirmed same day, else start next trading day).

Watch for:
- OHLCV gaps (trading suspension, delisting)
- Split/dividend adjustments affecting entry_price vs OHLCV alignment
- HunterAI: 45-min real hold mapped to 1-day bar → ambiguous_rate expected high (>20% → do NOT promote for HunterAI)

---

## Q6: KR Sector/Theme Cluster Definition

**Verdict: Use all ~18 sectors from korea_universe.py UNIVERSE (not just 5 KR_SECTOR_MAP keys)**

The 5 KR_SECTOR_MAP keys (SEMICONDUCTOR, BATTERY, AI_PLATFORM, ENERGY, PLATFORM) are too coarse — most tickers fall into catch-all.

Recommended order:
1. MVP: build `ticker → sector` reverse map from UNIVERSE, use sector column for group_by
2. Tickers not in UNIVERSE → UNKNOWN group (excluded from group purge)
3. Later: sub-theme expansion for SEMICONDUCTOR, BATTERY only
4. Correlation clustering → research/future phase only (unstable for current sample size and regime shifts)

---

## Q7: purged_cv.py Extension with group_by

**Verdict: Modified purged K-fold + group-overlap purge. NOT Leave-One-Group-Out.**

LOGO is too aggressive for small per-AI samples — training distribution collapses.
Goal: remove training samples from the SAME sector that were entered within `group_window_days` of the validation fold boundaries.

Pseudo-code added to `purged_kfold_splits`:
```python
def purged_kfold_splits(
    df, n_splits=5, embargo_days=10,
    group_by=None, group_window_days=None
):
    ...
    if group_by is not None:
        val_groups = set(df.iloc[val_idx][group_by].dropna().astype(str))
        group_start = val_t0 - np.timedelta64(group_window_days, "D")
        group_end   = val_t1 + np.timedelta64(group_window_days, "D")
        same_group  = df[group_by].astype(str).isin(val_groups).to_numpy()
        near_window = (entry_dt >= group_start) & (entry_dt <= group_end)
        keep &= ~(same_group & near_window)
```

This does NOT remove all historical data from same sector — only the temporally near window.
Intent: eliminate "same-theme, same-week correlated entry" leakage, not sector generalization.

---

## Q8: Validation Approach

**Verdict: All four, in sequence (A → B → C → D)**

1. Grouped CV AUC vs standard purged CV AUC — quantify optimism from cross-sectional leakage
2. Leave-one-sector-out diagnostic — detect if model is sector-specific (not for training, diagnostic only)
3. Chronological holdout + walk-forward PnL — production reality check
4. Per-metric attribution (TP/SL/timeout breakdown by sector)

Success signals:
- Grouped CV AUC slightly lower than standard CV = leakage removed (GOOD, not bad)
- Chronological holdout PnL improved OR same + fewer trades required
- Sector-specific collapse reduced

**Complexity is NOT justified by AUC alone** (Phase 6 showed +0.0133 AUC → -7.40% PnL).

Promotion threshold:
```
Minimum: matched-n PnL +3%p OR trade count +10% at same PnL OR max drawdown -10%
Strong: 2+ of 4 AIs show matched-n PnL improvement; StatisticalAI must be one of them
AUC alone: NEVER sufficient for promotion
```

---

## Implementation Roadmap

### MVP (1–2 days)
1. Add `src/ml/triple_barrier.py`: `compute_triple_barrier_label(trade, ohlcv_df, config) → TripleBarrierResult`
2. Extend `dataset_builder.py`: `label="triple_barrier"` mode (keep `win`, `rr_hit` unchanged)
3. Add per-AI barrier config dataclass (k_tp, k_sl, max_hold_days, ambiguity_policy)
4. Ambiguity policy: `SL_FIRST` (default), no `DROP` in MVP
5. Extend `purged_cv.py`: add `group_by`, `group_window_days` parameters
6. Add CLI flags: `--label-mode triple_barrier --cv-group-by sector`
7. Validation report additions: pos_rate, ambiguous_rate, missing_path_rate, timeout_rate, matched-n PnL

### Full Scope (1–2 weeks)
- Label cache table / materialized columns in SQLite
- OHLCV quality report per AI
- ATR fallback recomputation from raw OHLCV
- `drop_ambiguous` sensitivity mode
- StatisticalAI 3-class research flag
- Sector reverse map cleanup + UNKNOWN handling
- Leave-one-sector-out diagnostic report
- Walk-forward threshold recalibration
- Per-AI threshold re-search with new labels
- PnL attribution: TP_HIT / SL_HIT / TIME_EXIT / AMBIGUOUS per sector

---

## Top 3 Critical Risks

### Risk 1: Daily-bar label noise for HunterAI (HIGHEST)
HunterAI holds 45 minutes in reality but daily OHLCV spans full market hours.
TP/SL barrier ordering is maximally ambiguous.
**Mitigation**: track ambiguous_rate per AI during MVP. If HunterAI ambiguous_rate > 20%, do NOT promote triple-barrier for HunterAI — keep as diagnostic only.

### Risk 2: Small samples + per-AI training amplify class imbalance
EmotionalAI (500) and HunterAI (600): more precise labels can create severe class imbalance (e.g. 15% TP rate).
**Mitigation**: no 3-class for small AIs; use fold-median threshold or simple quantile threshold, not grid-searched threshold. Monitor per-fold class distribution in CV report.

### Risk 3: Group purge removes excessive training samples
KR theme momentum causes same-sector entries to cluster on same dates.
Strong group_by purge can eliminate 30%+ of training samples in small AIs.
**Mitigation**: start with `group_window_days=embargo_days`. Log `train_n` and `group_purged_pct` per fold. If group purge removes >30% of train, use sector control for diagnostic/validation only and retrain on full data for production.

---

## Recommended Start Step

1. **Audit OHLCV coverage first** — build `ticker × date` coverage matrix for all trade_pairs entries. This determines retroactive feasibility before writing any labeling code.
2. **Compute ambiguous_rate per AI** using simple daily H/L check (no full labeling needed) — this tells you immediately if HunterAI is viable for triple-barrier.
3. **Then write `triple_barrier.py`** with binary SL-first policy and per-AI config.

Phase 7 MVP architecture decision: **binary triple-barrier + worst-case ambiguity + modified purged K-fold sector overlap purge**. 3-class and correlation clustering are deferred to full scope / research.
