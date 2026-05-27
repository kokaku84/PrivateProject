# ML Phase 6 Design — Codex Output
> Generated: 2026-05-15 | Codex model: gpt-5.5 (v0.125.0) | Session: 019e2c0d-a45d-79c2-bb92-0eea9874fbfb

---

## 1. Regime Threshold Routing

`resolve_ml_threshold()` should be called inside `filter_ranked()`, **outside the ranked loop**, once per call
(before comparing ML scores). Live inference reads from `ctx` fields. `trade_pairs.entry_*` is for
historical training/backtest replay only — never use it inside the live filter path.

```python
REGIME_THRESHOLDS: dict[str, float] = {
    "risk_off": 0.55,
    "neutral": 0.42,
    "risk_on": 0.36,
}

def classify_market_regime(
    vix_level: float | None,
    usdkrw_level: float | None,
    vix_delta_1d: float | None,
) -> str:
    if vix_level is None or usdkrw_level is None or vix_delta_1d is None:
        return "neutral"

    if (
        vix_level >= 30.0
        or usdkrw_level >= 1400.0
        or vix_delta_1d >= 3.0
        or (vix_level >= 25.0 and usdkrw_level >= 1350.0)
    ):
        return "risk_off"

    if vix_level <= 18.0 and usdkrw_level <= 1320.0 and vix_delta_1d <= 1.0:
        return "risk_on"

    return "neutral"


def resolve_ml_threshold(ctx: GlobalMarketContext | None) -> float:
    if ctx is None:
        return REGIME_THRESHOLDS["neutral"]

    regime = classify_market_regime(
        vix_level=ctx.vix_level,
        usdkrw_level=ctx.usdkrw_level,
        vix_delta_1d=ctx.vix_delta_1d,
    )
    return REGIME_THRESHOLDS[regime]
```

`filter_ranked()` call site:

```python
def filter_ranked(
    self,
    ai_name: str,
    ranked: list[RankedCandidate],
    ctx: GlobalMarketContext | None,
    *,
    explain: bool = False,
) -> list[RankedCandidate]:
    threshold = resolve_ml_threshold(ctx)   # <-- once, before loop

    accepted: list[RankedCandidate] = []
    for item in ranked:
        ml_score = self.predict_score(ai_name, item, ctx)

        if ml_score < threshold:
            continue

        accepted.append(item)

    return accepted
```

`self.threshold = 0.65` should remain only as a global fallback or be removed entirely. Regime threshold
takes precedence in Phase 6.

---

## 2. Regime Classification Mapping

Recommended numeric thresholds for Korean market (VIX 0-80, USDKRW 1200-1500):

```python
def classify_market_regime(
    vix_level: float | None,
    usdkrw_level: float | None,
    vix_delta_1d: float | None,
) -> str:
    if vix_level is None or usdkrw_level is None or vix_delta_1d is None:
        return "neutral"

    risk_off = (
        vix_level >= 30.0
        or usdkrw_level >= 1400.0
        or vix_delta_1d >= 3.0
        or (vix_level >= 25.0 and usdkrw_level >= 1350.0)
        or (usdkrw_level >= 1375.0 and vix_delta_1d >= 1.5)
    )
    if risk_off:
        return "risk_off"

    risk_on = (
        vix_level <= 18.0
        and usdkrw_level <= 1320.0
        and vix_delta_1d <= 1.0
    )
    if risk_on:
        return "risk_on"

    return "neutral"
```

**Important**: Do NOT conflate this ML execution regime with EmotionalAI's `classify_env_regime(ctx)`
which returns EXTREME_FEAR/FEAR/NEUTRAL/GREED. These serve different roles:
- `classify_env_regime` = EmotionalAI strategy sentiment regime
- `classify_market_regime` = ML filter execution risk regime

**Historical training replay** using `trade_pairs.entry_*` columns:

```python
df["entry_regime"] = df.apply(
    lambda row: classify_market_regime(
        vix_level=row["entry_vix_level"],
        usdkrw_level=row["entry_usdkrw_level"],
        vix_delta_1d=row["entry_vix_delta_1d"],
    ),
    axis=1,
)
```

---

## 3. Per-Fold Threshold Optimization (No Leakage)

**Key insight**: Threshold does NOT affect AUC. AUC is a score-ranking metric, independent of the
threshold cut. Use the grid search to optimize selection objective (precision, expected return, profit
factor, drawdown-adjusted return) on the TRAIN fold only. Report AUC separately for model quality.

```python
GRID = {
    "risk_off": [0.45, 0.50, 0.55, 0.60, 0.65],
    "neutral": [0.34, 0.38, 0.42, 0.46, 0.50],
    "risk_on": [0.28, 0.32, 0.36, 0.40, 0.44],
}

MIN_TRAIN_SAMPLES = 80
MIN_POSITIVES = 10
FALLBACK_THRESHOLDS = {
    "risk_off": 0.55,
    "neutral": 0.42,
    "risk_on": 0.36,
}

for fold in walk_forward_folds:
    train = data.loc[fold.train_idx].copy()
    test  = data.loc[fold.test_idx].copy()

    train["regime"] = make_entry_regime(train)
    test["regime"]  = make_entry_regime(test)

    selected: dict[str, float] = {}

    for regime, grid in GRID.items():
        train_r = train[train["regime"] == regime]

        if len(train_r) < MIN_TRAIN_SAMPLES or train_r["label"].sum() < MIN_POSITIVES:
            selected[regime] = FALLBACK_THRESHOLDS[regime]
            continue

        best_threshold = FALLBACK_THRESHOLDS[regime]
        best_objective = float("-inf")

        for threshold in grid:
            passed = train_r[train_r["ml_score"] >= threshold]

            if len(passed) < 20:
                continue

            objective = compute_train_objective(
                y_true=passed["label"],
                returns=passed["realized_return"],
                scores=passed["ml_score"],
            )

            if objective > best_objective:
                best_objective = objective
                best_threshold = threshold

        selected[regime] = best_threshold

    test["threshold"] = test["regime"].map(selected)
    test["ml_pass"]   = test["ml_score"] >= test["threshold"]

    fold_metrics = evaluate_fold(test[test["ml_pass"]])
    fold_auc     = roc_auc_score(test["label"], test["ml_score"])
```

**Sparse regime fallback** (shrinkage approach):

```python
def fallback_threshold(regime: str, sample_count: int) -> float:
    if sample_count < 40:
        return FALLBACK_THRESHOLDS["neutral"]      # full shrinkage to neutral
    if sample_count < 80:
        # 50/50 blend toward neutral
        return 0.5 * FALLBACK_THRESHOLDS[regime] + 0.5 * FALLBACK_THRESHOLDS["neutral"]
    return FALLBACK_THRESHOLDS[regime]
```

---

## 4. EmotionalAI 0-Fire Filter Removal

**Recommended approach**: 2-step (disable then delete), not immediate deletion. Immediate deletion removes
rollback ability and makes attribution harder.

**Step 1**: Set settings flags to `False` (already exist via `EMO_RETAIL_CHASE_TRAP_ENABLED`,
`EMO_GAP_REACTION_FILTER_ENABLED`). For `inst_align_bonus`, add a similar flag.

**Step 2**: Instrument fire counters:

```python
filter_counters = {
    "retail_chase_trap": 0,
    "gap_reaction": 0,
    "inst_align_bonus": 0,
}

if settings.EMO_RETAIL_CHASE_TRAP_ENABLED:
    if is_retail_chase_trap(candidate, ctx):
        filter_counters["retail_chase_trap"] += 1
        return None
```

**Verification** before deletion:

```python
assert counters["retail_chase_trap"] == 0
assert counters["gap_reaction"] == 0
assert counters["inst_align_bonus"] == 0
```

Run on full 9-month historical + at least one recent out-of-sample window.

**Important caveat**: "0-fire" must mean the branch was **evaluated and the condition was False**, not that
the try/except swallowed an error or data was missing. Log whether the branch reached the condition check
vs failed silently before it.

**Step 3**: Delete dead code in the next PR/phase once fire counts are confirmed 0 in both historical and OOS.

---

## 5. New Z-Score Features

### Common utility

```python
def rolling_zscore(series: pd.Series, window: int) -> pd.Series:
    mean = series.rolling(window, min_periods=window // 2).mean()
    std  = series.rolling(window, min_periods=window // 2).std(ddof=0)
    return ((series - mean) / std.replace(0.0, np.nan)).fillna(0.0)
```

**Default fill for all features: `0.0`** — z-score neutral (no abnormal signal).

### entry_retail_flow_z20

- Source: KRX daily net retail investor flow per symbol (`retail_buy_value - retail_sell_value`)
- Window: 20 trading days

```python
retail_flow = investor_flow["retail_net_buy_value"]
entry_retail_flow_z20 = rolling_zscore(retail_flow, 20)
```

### entry_foreign_flow_z20

- Source: KRX daily net foreign investor flow per symbol (`foreign_buy_value - foreign_sell_value`)
- Window: 20 trading days

```python
foreign_flow = investor_flow["foreign_net_buy_value"]
entry_foreign_flow_z20 = rolling_zscore(foreign_flow, 20)
```

### entry_gap_reversal_z60

- Source: OHLCV daily — gap-up size multiplied by intraday reversal magnitude
- Window: 60 trading days (longer for stability on rarer gap events)

```python
gap_pct         = (ohlcv["open"] / ohlcv["close"].shift(1) - 1.0)
intraday_reversal = (ohlcv["close"] / ohlcv["open"] - 1.0)
gap_reversal    = -gap_pct * intraday_reversal    # positive = gap reversed down
entry_gap_reversal_z60 = rolling_zscore(gap_reversal, 60)
```

### entry_retail_chase_pressure

- Source: combination of retail flow z-score × (gap-up + 5-day prior momentum)
- Measures retail chasing behavior after price already moved up

```python
retail_z20     = rolling_zscore(investor_flow["retail_net_buy_value"], 20)
gap_up         = (ohlcv["open"] / ohlcv["close"].shift(1) - 1.0).clip(lower=0.0)
prev_return_5d = (ohlcv["close"].shift(1) / ohlcv["close"].shift(6) - 1.0).clip(lower=0.0)

retail_chase_raw  = retail_z20 * (gap_up + prev_return_5d)
entry_retail_chase_pressure = rolling_zscore(retail_chase_raw, 20)
```

### Injection in pipeline._inject_ml_features at BUY time

```python
def _inject_ml_features(self, row: dict[str, Any], symbol: str, trade_date: date) -> dict[str, Any]:
    features = self.feature_store.get_entry_features(symbol=symbol, trade_date=trade_date)

    row["entry_retail_flow_z20"]      = features.get("retail_flow_z20", 0.0)
    row["entry_foreign_flow_z20"]     = features.get("foreign_flow_z20", 0.0)
    row["entry_gap_reversal_z60"]     = features.get("gap_reversal_z60", 0.0)
    row["entry_retail_chase_pressure"] = features.get("retail_chase_pressure", 0.0)

    return row
```

---

## 6. Risk: Regime Threshold Collapsing Trade Count

Track per regime, per month, in walk-forward:

```python
monthly = (
    test.assign(month=test["entry_date"].dt.to_period("M"))
    .groupby(["month", "regime"])
    .agg(
        candidates=("symbol", "count"),
        trades=("ml_pass", "sum"),
        pass_rate=("ml_pass", "mean"),
    )
    .reset_index()
)
```

**Minimum trade count guards**:

```python
MIN_TRADES_PER_REGIME_MONTH = {
    "risk_off": 8,
    "neutral": 15,
    "risk_on": 12,
}

MAX_CUT_VS_PHASE5 = 0.45  # more than 45% reduction vs Phase 5 triggers relaxation
```

**Guarded threshold function**:

```python
def guarded_threshold(
    regime: str,
    proposed: float,
    phase5_monthly_trades: int,
    projected_monthly_trades: int,
) -> float:
    min_trades  = MIN_TRADES_PER_REGIME_MONTH[regime]
    too_few     = projected_monthly_trades < min_trades
    too_much_cut = projected_monthly_trades < phase5_monthly_trades * (1.0 - MAX_CUT_VS_PHASE5)

    if regime == "risk_off" and (too_few or too_much_cut):
        return max(0.48, proposed - 0.05)

    return proposed
```

This guard should be applied AFTER threshold selection and logged clearly. It is a production safety floor,
not a model optimization step.

---

## 7. Verification Protocol — Pass/Fail Criteria

```python
PASS_CRITERIA = {
    "auc_delta_min": 0.015,              # >= +0.015 vs Phase 5 walk-forward AUC
    "auc_absolute_min": 0.56,            # absolute AUC floor
    "bear_3m_dd_improvement_min": 0.10,  # BEAR 3-month MDD improved >= 10%
    "trade_count_lower": 0.75,           # >= 75% of Phase 5 total trades
    "trade_count_upper": 1.15,           # <= 115% of Phase 5 total trades
    "emotional_trade_count_min_ratio": 0.98,  # EmotionalAI trades after filter removal
}
```

**Evaluation**:

```python
auc_pass  = phase6_auc >= phase5_auc + 0.015 and phase6_auc >= 0.56

bear_dd_pass = (
    abs(phase5_bear_3m_mdd) - abs(phase6_bear_3m_mdd)
) / abs(phase5_bear_3m_mdd) >= 0.10

trade_count_ratio = phase6_trade_count / phase5_trade_count
trade_count_pass  = 0.75 <= trade_count_ratio <= 1.15

emotional_ratio = phase6_emotional_trades / phase5_emotional_trades
emotional_pass  = emotional_ratio >= 0.98

phase6_pass = auc_pass and bear_dd_pass and trade_count_pass and emotional_pass
```

**Final gate**: ALL four conditions must be true. AUC improvement alone without BEAR drawdown improvement
is not sufficient to declare Phase 6 a success.

---

## Codex Concerns / Additional Notes

1. **AUC vs threshold independence**: AUC is a threshold-independent metric. The grid search objective
   should be a selection metric (precision@threshold, expected PnL, profit factor) — not AUC itself.
   Record AUC separately for model quality monitoring.

2. **0-fire check must be audit-grade**: Verify the try/except blocks in EmotionalAI do not silently
   swallow errors before reaching the condition. A fire_count of 0 from a branch that always exceptions
   out early is NOT the same as a 0-fire from a branch that evaluates the condition and returns false.
   Add explicit logging inside the try block: `logger.debug(f"[RetailChaseTrap] evaluated, fired={fired}")`

3. **Regime isolation concern**: If the ML filter applies regime thresholds uniformly across all 4 AIs,
   EmotionalAI (which has its own env_regime gate) may experience double-gating. Verify whether the
   ML filter should apply to all AIs or only StatisticalAI in Phase 6 (as per the current Phase 5 design
   which was StatisticalAI-only).
