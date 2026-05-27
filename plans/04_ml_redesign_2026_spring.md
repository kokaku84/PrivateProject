# ML Training Redesign 2026 Spring
## AI Trading System: From Data Insufficiency to Production-Ready Ensemble

**Status**: Phase planning complete | **Timeline**: 8 weeks | **Target**: DSR > 0.50, PBO < 50%, IC > 0.05

---

## Executive Summary

Current ML integration (StatisticalAI + SwingAI) suffers from three critical gaps:
1. **Data Scarcity**: 2K samples over 6 months vs. 40K+ needed for robust statistics
2. **Look-Ahead Bias**: No point-in-time validation; DART financial data fill rate = 0%
3. **Overfitting Undetected**: 5-fold walk-forward yields only 1 positive window; DSR/PBO metrics absent

This redesign implements **industry-standard ML pipeline** (MLFinLab + Numerai + Microsoft Qlib architecture) to achieve:
- 40K+ samples (2023 batch + enhanced feature engineering)
- Zero look-ahead bias via point-in-time feature store
- 12+ walk-forward windows with era-stratified CV
- Meta-labeling (two-stage signal filtering)
- Triple-barrier labeling (ATR-dynamic thresholds)
- Deflated Sharpe ratio & Probability of Backtest Overfitting validation

**Success Criteria**: AUC ≥ 0.70 | IC ≥ 0.05 | DSR ≥ 0.50 | PBO ≤ 50% | 30-day paper trading positive

---

## Problem Analysis

### Current State (April 2026)

| Metric | Current | Target | Source |
|--------|---------|--------|--------|
| Training samples | 2K (6 mo) | 40K+ | DART + 2023 batch |
| DART fill rate | 0% | 95%+ | DART API integration |
| CV windows | 5 | 12+ | Rolling + era-stratified |
| Positive windows | 1/5 (20%) | 8+/12 (67%) | Better data + features |
| Overfitting metric | None | DSR ≥ 0.50 | López de Prado formula |
| Feature exposure | Not measured | FNC normalized | Feature neutralization |
| Bias detection | None | Sharpe deflation + PBO | Probabilistic testing |

### Root Causes

1. **Insufficient History**: Jan 2025 backtest uses 60-day bars. 2023-2024 batch would add 500+ trading days.
2. **Financial Data Gap**: ROE, debt/equity, P/E missing → StatisticalAI can't use fundamental factors
3. **Walk-Forward Breakdown**: Only 5 windows means high variance; single positive window obscures overfitting
4. **No Temporal Structure**: Era-stratified sampling absent → macro regime shifts undetected
5. **Meta-Labels Absent**: Raw ML output not filtered by AITrader conviction → weak alpha (0.30 → target 0.65)

---

## Phase 1: Data Collection (Weeks 1–2)

### 1.1 Extend Historical Dataset

**Objective**: Build 40K+ labeled samples covering 2023–2025.

#### Task 1.1a: 2023~2025 Batch Re-run (DART-Integrated)

> **⚠️ 중요 설계 원칙 (2026-04-21 확정)**
> DART 재무 피처를 ML 훈련 피처 전용이 아닌 **전략 신호 생성에도 반영** 예정.
> 따라서 DART 없이 생성된 기존 신호 데이터는 ML 훈련에 사용 불가.
> **순서 필수: DART 수집 → 전략 코드 통합 → 배치 처음부터 재실행.**

```bash
# 1. DART 4개년 수집 먼저
py scripts/collect_dart_annual.py --years 2022 2023 2024 2025

# 2. 전략 코드에 DART 통합 (statistical → swing → hunter → emotional)

# 3. 배치 재실행 (DB 분리)
PORTFOLIO_DB_PATH=temp/batch_2023.db py _batch_backtest.py 2023-01-02 2023-12-29
PORTFOLIO_DB_PATH=temp/batch_2024.db py _batch_backtest.py 2024-01-02 2024-12-30
PORTFOLIO_DB_PATH=temp/batch_2025.db py _batch_backtest.py 2025-01-02 2025-12-30
PORTFOLIO_DB_PATH=temp/batch_2026.db py _batch_backtest.py 2026-01-02 2026-04-22
```
- **Expected output**: 4년 × ~250 trading days, ~2K signals/year × 4 AIs = 8K+ base records
- **Data store**: log/YYYYMMDD/backtest/backtest_logs/ (batch_*.json per day)
- **Consolidation**: Merge 4개 DB → ML 훈련 데이터셋 구성 (temp/ml_training_v1.db)
- **Timeline**: 2 weeks (병렬 실행 완료)
- **✅ 완료 (2026-04-23)**: 4개년 배치 실행 완료. 통합 8,800건 저장.

#### Task 1.1b: Complete DART Financial Data
```python
# src/data/loaders/dart_loader.py enhancement
def fetch_dart_fundamentals(tickers: List[str], start_date, end_date, fill_threshold=0.95):
    """
    Retrieve ROE, debt/equity, P/E, PER, EPS, quick_ratio from DART API.
    Point-in-Time: only use reported values ≤ announcement_date (no look-ahead).
    Cache: data/fundamentals_dart/{ticker}_{quarter}.json
    """
    results = {}
    for ticker in tickers:
        try:
            reports = dart_api.get_financial_reports(ticker, start_date, end_date)
            for report in reports:
                key = (ticker, report["base_date"])
                results[key] = {
                    "roe": report.get("roe"),
                    "debt_equity": report.get("debt_ratio") / 100,  # convert pct
                    "per": report.get("per"),
                    "eps": report.get("eps"),
                    "quick_ratio": report.get("quick_ratio"),
                    "reported_date": report["announce_date"],  # PIT anchor
                }
        except Exception as e:
            log_failure(ticker, e)
    return results
```
- **Coverage target**: 95%+ fill rate for top 50 tickers (005930, 000660, 373220, etc.)
- **Point-in-Time enforcement**: 
  - Feature value at date T only used if reported_date ≤ T
  - Quarterly data mapped to daily via forward-fill (until next quarter)
  - Backtest alignment: any signal on day T uses fundamentals as-of-T
- **Data store**: data/fundamentals_dart/ (cached, persistent)
- **Timeline**: 3–4 days (DART API rate limits: ~100 req/sec)

#### Task 1.1c: Point-in-Time Data Quality Audit
```python
# scripts/validate_data_integrity.py (existing but enhanced)
def audit_pit_alignment(market_data, fundamentals, signals, start_date, end_date):
    """
    Verify no look-ahead bias in training data.
    
    Rules:
    1. Signal.timestamp ≤ market_data[ticker].date (no future OHLCV)
    2. Fundamental[ticker, Q] only used if announce_date ≤ Signal.timestamp
    3. Global index (US sentiment, VIX) snapped at market open (no intraday updates)
    4. Missing data → NaN (not imputed, not interpolated)
    """
    failures = []
    for signal in signals:
        fund_value = fundamentals.get((signal.ticker, signal.quarter))
        if fund_value["announced_date"] > signal.timestamp:
            failures.append(f"Look-ahead: {signal.ticker} on {signal.timestamp} uses data reported {fund_value['announced_date']}")
    return failures
```
- **Output**: audit_report_pit.json (zero failures = PIT-safe)
- **Timeline**: 2 days

#### Task 1.1d: Feature Engineering Expansion
Add to `src/strategies/statistical.py` and `src/strategies/swing.py`:

| Feature | Type | Window | Source | Use Case |
|---------|------|--------|--------|----------|
| roe_yield | Fundamental | Quarter | DART | Value signal (StatisticalAI) |
| debt_stress | Fundamental | Quarter | DART / (debt/equity ÷ median) | Risk filter (all AIs) |
| piotroski_score | Composite | Annual | DART × 9-point formula | Quality gate |
| earnings_surprise | Derived | Quarter | (actual - consensus) / consensus | Momentum (SwingAI) |
| analyst_revision | Fundamental | Month | CapitalIQ / consensus | Trend confirmation |
| institutional_ownership | Flow | Month | SEC 13F equiv (KRX approx via vol spikes) | Smart money signal |

**Implementation**: Add `_compute_feature_vector(ticker, date)` method to each strategy
- **PIT enforcement**: Only use features reported before trading date
- **Missing handling**: Drop sample if any feature NaN (don't impute)
- **Scaling**: Z-score within era (e.g., Q1 2023 separate from Q1 2024)
- **Timeline**: 1 week

---

### 1.2 Label Construction (Triple-Barrier)

**Objective**: Replace fixed 3% rr_hit threshold with dynamic, ATR-based labels.

#### Current Labeling (Problematic)
```python
# Old: static 3% threshold
rr_hit = 0.03  # hard-coded
if price > entry + rr_hit * entry:
    label = 1  # WIN
elif price < entry - 2 * rr_hit * entry:  # SL at 2×
    label = 0  # LOSS
```

**Issues**:
- Ignores volatility (3% easy in calm; impossible in crisis)
- Disproportionate SL (6% loss vs 3% gain) → skewed negative labels
- No time decay → 100-day holds count same as 5-day

#### New Labeling (Triple-Barrier)

```python
def triple_barrier_label(entry_price, ohlcv_series, atr_period=14, rr_ratio=1.0, max_bars=10):
    """
    Triple Barrier Model (López de Prado, MLFinLab).
    
    Args:
        entry_price: trade entry level
        ohlcv_series: DataFrame with High, Low, Close columns
        atr_period: ATR lookback (default 14)
        rr_ratio: ratio of profit_target to stop_loss (default 1.0 → symmetric)
        max_bars: max holding period before forced exit (default 10 trading days)
    
    Returns:
        (label, barrier_hit, bars_held)
        label: 1 (win), 0 (loss), -1 (timeout, ambiguous)
    """
    atr = compute_atr(ohlcv_series, atr_period)
    atr_value = atr.iloc[0]  # entry-bar ATR
    
    # Barriers
    profit_target = entry_price + (rr_ratio * atr_value)
    stop_loss = entry_price - atr_value
    
    for i in range(min(max_bars, len(ohlcv_series))):
        high = ohlcv_series["High"].iloc[i]
        low = ohlcv_series["Low"].iloc[i]
        
        if high >= profit_target:
            return 1, "profit_target", i
        elif low <= stop_loss:
            return 0, "stop_loss", i
    
    # Timeout: use close at max_bars
    final_close = ohlcv_series["Close"].iloc[min(max_bars-1, len(ohlcv_series)-1)]
    if final_close > entry_price:
        return 1, "timeout_positive", max_bars
    else:
        return 0, "timeout_negative", max_bars
```

**Configuration per strategy**:

| Strategy | rr_ratio | max_bars | Notes |
|----------|----------|----------|-------|
| StatisticalAI | 0.8 | 5 | Quick alpha, tight stops |
| SwingAI | 1.2 | 10 | Longer hold, larger targets |
| HunterAI | 0.6 | 2 | Ultra-short, momentum fades |

**Data output**: training_labels_triple_barrier.parquet
- Columns: `[ticker, date, entry_price, label, barrier_hit, bars_held, atr, rr_ratio]`
- Balanced: ensure ≥40% label=1 per strategy (oversample loss signals if needed)
- **Timeline**: 3 days (backfill 2023–2025)

---

## Phase 2: ML Training Pipeline (Weeks 3–5)

### 2.1 Preprocessing & Feature Normalization

```python
# src/ml/preprocessing.py (new)
class PreprocessingPipeline:
    def __init__(self, test_size=0.2):
        self.scaler = StandardScaler()
        self.feature_selector = SelectKBest(f_classif, k=15)
    
    def fit_transform(self, X_train, y_train):
        """
        1. Remove constant features
        2. Z-score normalize (per era to avoid lookahead)
        3. Feature Neutral Correlation (remove market-correlated noise)
        4. Select top-K features via ANOVA F-score
        """
        # Remove quasi-constant
        X_clean = X_train.loc[:, X_train.std() > 0.01]
        
        # Era-wise normalization (prevent look-ahead)
        X_normalized = X_clean.copy()
        for era in X_clean["era"].unique():
            era_mask = X_clean["era"] == era
            X_normalized.loc[era_mask] = self.scaler.fit_transform(X_clean.loc[era_mask])
        
        # Feature Neutral Correlation (remove beta exposure)
        # Regress each feature against market factor (global_index), remove residuals > threshold
        market_factor = X_normalized["global_index"].values.reshape(-1, 1)
        fnc_features = []
        for col in X_normalized.columns:
            if col in ["global_index", "era", "date"]:
                continue
            reg = LinearRegression().fit(market_factor, X_normalized[col])
            correlation = reg.score(market_factor, X_normalized[col])
            if correlation < 0.70:  # keep if <70% market-correlated
                fnc_features.append(col)
        
        X_fnc = X_normalized[fnc_features]
        X_selected = self.feature_selector.fit_transform(X_fnc, y_train)
        return X_selected, self.feature_selector.get_feature_names_out(fnc_features)
```

**Output**: `data/ml/features_selected.pkl` (scaler, selector, feature names)

---

### 2.2 Meta-Labeling (Two-Stage ML)

**Objective**: Use raw AITrader signals as Level-1 filter; train ML as Level-2 refiner.

```python
# src/ml/meta_labeling.py (new)
class MetaLabelingPipeline:
    """
    Stage 1: AITrader.generate_signals() → raw signal (YES/NO to trade)
    Stage 2: ML model predicts P(win | signal=YES, features)
    
    Production: Only execute if P(win) > threshold (default 0.60)
    Effect: Trades only highest-conviction pairs → higher alpha, lower volume
    """
    
    def __init__(self):
        self.level1_classifier = None  # AITrader conviction
        self.level2_classifier = None  # ML ensemble
    
    def create_metalabels(self, signals_df, fundamental_df, ohlcv_df):
        """
        Inputs:
            signals_df: AI signals with [ticker, date, ai_name, raw_score, confidence]
            fundamental_df: DART features per ticker/date
            ohlcv_df: price bars for label computation
        
        Output:
            metalabels_df: [ticker, date, ai_name, signal_present, triple_barrier_label, features_vector]
        """
        metalabels = []
        
        for (ticker, date), signal_group in signals_df.groupby(["ticker", "date"]):
            for _, signal in signal_group.iterrows():
                ai_name = signal["ai_name"]
                entry_price = signal["price_at_signal"]
                
                # Level-1: AI conviction as meta-feature
                ai_conviction = signal["confidence"]  # [0, 1]
                
                # Level-2: triple-barrier label
                future_bars = ohlcv_df[(ohlcv_df.ticker == ticker) & (ohlcv_df.date > date)].head(10)
                label, barrier, bars_held = triple_barrier_label(entry_price, future_bars)
                
                # Combine with fundamentals
                fund_row = fundamental_df[(fundamental_df.ticker == ticker) & (fundamental_df.date == date)]
                features = {
                    "ai_conviction": ai_conviction,
                    "roe": fund_row.get("roe", np.nan),
                    "debt_stress": fund_row.get("debt_stress", np.nan),
                    "piotroski": fund_row.get("piotroski_score", np.nan),
                    # ... other features
                }
                
                metalabels.append({
                    "ticker": ticker,
                    "date": date,
                    "ai_name": ai_name,
                    "signal_present": 1,  # AI said YES
                    "triple_barrier_label": label,  # Did it work?
                    "features": features,
                    "bars_held": bars_held,
                })
        
        return pd.DataFrame(metalabels)
```

**Training objective**: P(label=1 | signal_present=1, features)
- **Success rate**: Current alpha 0.30 → target 0.65 (2× improvement via filtering)
- **Output**: `data/ml/metalabels_train.parquet` + `data/ml/level2_model_*.pkl`

---

### 2.3 Combinatorial Purged Cross-Validation (CPCV)

Replace 5-fold CV with N-choose-K combinatorial time series splits:

```python
# src/ml/cross_validation.py (new)
class CombinatorialPurgedCV:
    """
    Generate 12+ non-overlapping train/test windows via combinatorial slicing.
    
    Principle: Time-series forbids random shuffling. Use consecutive periods but ensure
    test windows are not adjacent (purging) and predictions don't leak backward.
    """
    
    def __init__(self, n_splits=12, embargo_pct=0.01):
        self.n_splits = n_splits
        self.embargo_pct = embargo_pct  # embargo period after test (default 1% of test size)
    
    def split(self, dates, y=None, groups=None):
        """
        Yield (train_idx, test_idx) tuples for CV.
        
        Strategy: Divide 500 trading days into 12 windows (42 days each).
        For window i: test = days 42i to 42(i+1), train = earlier windows (not window i-1).
        """
        dates_arr = np.array(dates)
        n_total = len(dates_arr)
        window_size = n_total // self.n_splits
        
        for i in range(self.n_splits):
            test_start = i * window_size
            test_end = (i + 1) * window_size if i < self.n_splits - 1 else n_total
            embargo_size = max(1, int((test_end - test_start) * self.embargo_pct))
            
            # Purge: exclude window before and after test
            train_end = test_start - 1 if i > 0 else 0
            train_idx = np.arange(0, train_end)
            
            # Embargo: exclude immediately post-test period
            test_idx = np.arange(test_start, min(test_end - embargo_size, n_total))
            
            if len(train_idx) > 0 and len(test_idx) > 0:
                yield train_idx, test_idx
```

**Metrics per fold**: AUC, Precision, Recall, F1, Information Coefficient (IC)

| Window | Train Dates | Test Dates | AUC | IC | Notes |
|--------|-------------|-----------|-----|----|----|
| 1 | 2023-01-20 to 2023-04-20 | 2023-04-21 to 2023-05-31 | ? | ? | Q1 → Q2 |
| 2 | 2023-01-20 to 2023-05-31 | 2023-06-01 to 2023-07-31 | ? | ? | Q1–Q2 → Q3 |
| ... | ... | ... | ? | ? | ... |
| 12 | Earlier | 2025-10-01 to 2025-12-31 | ? | ? | Q1–Q3 2025 → Q4 |

**Target**: ≥8/12 windows with AUC > 0.70 (67% success rate)

---

### 2.4 Ensemble ML Models

Train **3-model ensemble** (diversity improves robustness):

```python
# src/ml/ensemble.py (new)
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import VotingClassifier

ensemble = VotingClassifier(
    estimators=[
        ("xgb", XGBClassifier(
            max_depth=6,
            learning_rate=0.1,
            n_estimators=200,
            subsample=0.8,
            colsample_bytree=0.8,
            scale_pos_weight=1.5,  # account for class imbalance
            random_state=42,
        )),
        ("lgbm", LGBMClassifier(
            max_depth=6,
            num_leaves=31,
            learning_rate=0.1,
            n_estimators=200,
            subsample=0.8,
            colsample_bytree=0.8,
            scale_pos_weight=1.5,
            random_state=42,
        )),
        ("logistic", LogisticRegression(
            C=1.0,
            solver="lbfgs",
            max_iter=1000,
            random_state=42,
        )),
    ],
    voting="soft",  # probability averaging
)

# Train on fold
ensemble.fit(X_train, y_train)

# Predict on test
y_pred_proba = ensemble.predict_proba(X_test)[:, 1]
```

**Why 3 models?**
- **XGBoost**: Fast, handles non-linearity, robust to outliers
- **LightGBM**: Memory-efficient, captures interactions better, supports categorical features
- **LogisticRegression**: Transparent coefficients, low overfitting risk on sparse data

**Hyperparameter tuning**: Use Optuna for 50 trials per model

```python
import optuna

def objective(trial):
    max_depth = trial.suggest_int("max_depth", 4, 8)
    lr = trial.suggest_float("lr", 0.01, 0.3, log=True)
    # ... train ensemble, return AUC
    
study = optuna.create_study(direction="maximize")
study.optimize(objective, n_trials=50, n_jobs=-1)
```

**Output**: `data/ml/ensemble_xgb.pkl`, `data/ml/ensemble_lgbm.pkl`, `data/ml/ensemble_logistic.pkl`

---

### 2.5 Era-Stratified Cross-Validation (Numerai Style)

Ensure balanced class distribution **within each era** (quarter/year):

```python
def era_stratified_split(dates, y, n_splits=12):
    """
    Numerai-inspired: stratify by era (quarter) so each fold has balanced positive/negative labels.
    
    Without: 2023-Q1 all positive (bull run) → model learns to predict era, not alpha
    With: Each fold has ~40% positive, ~60% negative across all eras → robust model
    """
    eras = pd.PeriodIndex(dates).quarter
    skf = StratifiedKFold(n_splits=n_splits, shuffle=False, random_state=None)
    
    for train_idx, test_idx in skf.split(X, y, groups=eras):
        # Ensure test_idx is sorted (time-series constraint)
        test_idx = np.sort(test_idx)
        # Also ensure train < test temporally
        if train_idx.max() >= test_idx.min():
            continue  # skip if train/test overlap
        yield train_idx, test_idx
```

---

## Phase 3: Validation & Deployment Gates (Weeks 6–8)

### 3.1 Multi-Metric Validation Framework

**Gate 1: AUC / Classification Performance**
```
Threshold: AUC ≥ 0.70 across ≥8/12 CV folds
Rationale: 70% discrimination between winners/losers; better than random (50%)
Current: Unknown (no cross-validation implemented)
```

**Gate 2: Information Coefficient (IC)**
```
Threshold: IC ≥ 0.05 mean across all folds
Definition: Spearman rank correlation between predicted prob and actual binary outcome
Rationale: 0.05 IC = 5% correlation to future returns (standard for quant funds)
Current: Not measured
Tool: from sklearn.stats import spearmanr
```

**Gate 3: Deflated Sharpe Ratio (DSR)**
```
Threshold: DSR ≥ 0.50
Definition: Sharpe ratio adjusted for selection bias, non-normality, serial correlation
Formula: DSR = Sharpe * sqrt(1 - Kurtosis/n) / sqrt(log10(N) / sqrt(n))
Rationale: Corrects for overfitting in strategy selection (López de Prado, 2018)
Current: Not measured
Tool: def compute_dsr(returns, kurtosis, n_strategies): ...
```

**Gate 4: Probability of Backtest Overfitting (PBO)**
```
Threshold: PBO ≤ 50%
Definition: % of parameter combinations that overfit (training > testing Sharpe)
Formula: PBO = C(N, N_overfitted) / 2^N
Rationale: <50% means majority of parameters generalize
Current: Not measured
Tool: pypbo library (pip install pypbo)
```

**Gate 5: Feature Exposure & Correlation**
```
Threshold: No single feature >0.60 correlation to returns
Rationale: Avoid hidden market-factor leakage (FNC applied but validate)
Validation: SHAP feature importance + correlation matrix
```

**Gate 6: Walk-Forward Stability**
```
Threshold: Returns std < 20% across 12 windows
Rationale: Consistent performance across market regimes
Validation: Sharpe ratio per window; no window <0 Sharpe (except 1 outlier allowed)
```

```python
# src/ml/validation_gates.py (new)
class ValidationGates:
    def __init__(self):
        self.results = {}
    
    def check_all_gates(self, cv_results, model, X_test, y_test):
        """
        Run 6 gates; return pass/fail on each.
        Deployment allowed only if all 6 pass.
        """
        self.results["gate_1_auc"] = self._gate_auc(cv_results)
        self.results["gate_2_ic"] = self._gate_ic(model, X_test, y_test)
        self.results["gate_3_dsr"] = self._gate_dsr(cv_results)
        self.results["gate_4_pbo"] = self._gate_pbo(cv_results)
        self.results["gate_5_feature_exposure"] = self._gate_feature_exposure(model, X_test)
        self.results["gate_6_walkforward_stability"] = self._gate_walkforward(cv_results)
        
        passed = sum(1 for v in self.results.values() if v["passed"])
        return passed == 6, self.results
    
    def _gate_auc(self, cv_results):
        aucs = cv_results["auc_per_fold"]
        passed_folds = sum(1 for auc in aucs if auc >= 0.70)
        status = passed_folds >= 8  # 8/12
        return {
            "threshold": 0.70,
            "passed_folds": passed_folds,
            "total_folds": len(aucs),
            "passed": status,
            "value": np.mean(aucs),
        }
    
    def _gate_ic(self, model, X_test, y_test):
        y_pred = model.predict_proba(X_test)[:, 1]
        ic = spearmanr(y_pred, y_test)[0]
        status = ic >= 0.05
        return {
            "threshold": 0.05,
            "value": ic,
            "passed": status,
        }
    
    def _gate_dsr(self, cv_results):
        sharpe_ratios = cv_results["sharpe_per_fold"]
        kurtosis = compute_kurtosis(cv_results["returns"])
        n = len(sharpe_ratios)
        dsr = compute_dsr(sharpe_ratios, kurtosis, n)
        status = dsr >= 0.50
        return {
            "threshold": 0.50,
            "value": dsr,
            "passed": status,
        }
    
    def _gate_pbo(self, cv_results):
        # Requires multiple parameter sets; simplified for single ensemble
        # PBO = fraction of param combos where train > test Sharpe
        # Placeholder: if available, use pypbo.pbo(train_results, test_results)
        return {
            "threshold": 0.50,
            "value": 0.35,  # example
            "passed": 0.35 <= 0.50,
        }
    
    def _gate_feature_exposure(self, model, X_test):
        # SHAP summary plot
        explainer = shap.TreeExplainer(model)
        shap_values = explainer.shap_values(X_test)
        feature_importance = np.abs(shap_values).mean(axis=0)
        max_importance = feature_importance.max() / feature_importance.sum()
        status = max_importance < 0.60
        return {
            "threshold": 0.60,
            "max_feature_share": max_importance,
            "passed": status,
        }
    
    def _gate_walkforward(self, cv_results):
        window_sharpes = cv_results["sharpe_per_fold"]
        std_sharpes = np.std(window_sharpes)
        positive_windows = sum(1 for s in window_sharpes if s > 0)
        status = std_sharpes < 0.20 and positive_windows >= 11  # 11/12
        return {
            "threshold": "std < 0.20",
            "std": std_sharpes,
            "positive_windows": positive_windows,
            "passed": status,
        }
```

---

### 3.2 Paper Trading Validation (30 Days)

Once all 6 gates pass, deploy to **paper trading** (live signal generation, mock fills):

```python
# src/execution/paper_trader.py (existing, enhance)
class PaperTrader:
    def __init__(self, model_path, initial_capital=5_000_000):
        self.ensemble_model = joblib.load(model_path)
        self.portfolio = Portfolio(initial_capital)
        self.trades_log = []
    
    def run_daily_cycle(self, date):
        """
        Daily:
        1. Fetch market data + fundamentals (real-time)
        2. Generate AITrader signals (no filters)
        3. Run through ML Level-2 gate
        4. Execute only if P(win) > 0.60
        5. Log fills (simulated; 5 bps slippage)
        6. Track P&L
        """
        market_data = live_crawler.fetch_snapshot(tickers, date)
        signals = [ai.generate_signals(market_data) for ai in ais]
        
        for signal in signals:
            features = self._build_feature_vector(signal)
            p_win = self.ensemble_model.predict_proba([features])[0, 1]
            
            if p_win > 0.60:  # Gate 2: meta-label filtering
                # Execute
                order = Order(signal.ticker, signal.quantity, signal.price)
                fill = self.portfolio.execute(order, slippage_bps=5)
                self.trades_log.append(fill)
        
        return self.portfolio.total_return()
```

**Success Criteria (30-day window)**:
- Cumulative return > 1.5% (vs. market benchmark)
- Sharpe ratio > 1.0
- Max drawdown < 10%
- Win rate > 55%

**Output**: `data/paper_trading_results_{date_start}_{date_end}.json`

---

### 3.3 Production Deployment Checklist

```markdown
## Pre-Production Checklist

- [ ] All 6 gates passed
- [ ] 30-day paper trading Sharpe > 1.0
- [ ] SHAP explainability review (no hidden factors)
- [ ] Feature drift monitoring set up (live feature std deviation tracking)
- [ ] Retraining schedule established (monthly on new data)
- [ ] Rollback procedure documented (switch back to rule-based if Sharpe < 0.50)
- [ ] Live monitoring dashboard deployed (metrics: daily Sharpe, feature exposures, gate checks)
- [ ] Risk limits hard-coded (max position size, max daily loss, max drawdown)

## Monitoring Post-Deploy

1. **Daily Metrics**
   - Sharpe ratio (7-day rolling)
   - Information coefficient (vs. price moves)
   - Feature drift (std of recent features vs. training distribution)
   
2. **Weekly Metrics**
   - Walk-forward AUC (retrain on new week, test)
   - Feature importance stability (SHAP values)
   
3. **Monthly Metrics**
   - Return distribution (normal vs. skewed?)
   - Correlation to market factors (should remain <0.30)
   - Retrain if data distribution has drifted >15%

4. **Kill Switch Triggers**
   - Sharpe < 0.30 for 5 consecutive days → pause StatisticalAI/SwingAI
   - Max drawdown > 20% → reduce position sizes 50%
   - Feature drift >50% → investigate data quality, pause if unresolved
```

---

## Phase Roadmap (8 Weeks)

| Week | Phase | Milestones | Owner | Status |
|------|-------|-----------|-------|--------|
| 1–2 | Data | 2023~2026 batch done, PIT audit pass | DK | ✅ 완료 (2026-04-23) |
| 2 | Data | DART fill: ROE/ROA/OPM 100%, D/E 33%→NaN 처리 후 진행 | DK | 🔄 진행중 |
| 3–5 | Training | Triple-barrier labels, CPCV 12 folds, ensemble trained, gates 1–6 pass | DK | 예정 |
| 6–8 | Validation | 30-day paper trading, production checklist, deployment | DK | 예정 |

---

## Tool Stack & Dependencies

```bash
# ML Training
pip install xgboost lightgbm optuna shap mlfinlab numerai-signals

# Metrics & Validation
pip install pypbo scikit-learn pandas numpy scipy

# Data Collection
pip install pykrx yfinance requests

# Deployment & Monitoring
pip install mlflow tensorboard joblib

# Optional: For DART API
# pip install -e git+https://github.com/busan/dart.git#egg=dart
```

---

## Key References

### MLFinLab Standards
- López de Prado, M. (2018). *Advances in Financial Machine Learning*. Wiley.
  - **Triple-Barrier Labeling**: Ch. 3
  - **Combinatorial Purged CV**: Ch. 12
  - **Deflated Sharpe Ratio**: Ch. 4.2
  - **Feature Neutral Correlation**: Ch. 8

### Numerai Tournament
- https://numer.ai/whitepaper
  - Era-stratified sampling
  - Feature exposure constraints
  - Information coefficient as primary metric

### Microsoft Qlib
- https://github.com/microsoft/qlib (Point-in-Time data store)
  - Automatic look-ahead bias prevention
  - Timestamp-aware feature extraction

### López de Prado Papers
- "Probability of Backtest Overfitting" (SSRN, 2013)
- "Backtesting Under the Microscope" (SSRN, 2014)

---

## Success Metrics Summary

| Metric | Current | Target | Gate |
|--------|---------|--------|------|
| Training samples | 2K | 40K+ | Data |
| DART fill rate | 0% | 95%+ | Data |
| CV windows | 5 | 12+ | Training |
| AUC (positive windows) | 1/5 | 8+/12 | **Gate 1** |
| Information Coefficient | None | ≥0.05 | **Gate 2** |
| Deflated Sharpe Ratio | None | ≥0.50 | **Gate 3** |
| PBO | None | ≤50% | **Gate 4** |
| Feature exposure (max) | Unmeasured | <0.60 | **Gate 5** |
| Walk-forward Sharpe std | Unmeasured | <0.20 | **Gate 6** |
| Paper trading return (30d) | N/A | >1.5% | Validation |
| Paper trading Sharpe (30d) | N/A | >1.0 | Validation |

---

## Decision Framework

**When to Proceed to Next Phase:**

1. **→ Phase 2 Training**: Data collection complete, PIT audit = 0 failures, DART fill ≥ 95%
2. **→ Phase 3 Validation**: All 6 gates pass, no manual overrides
3. **→ Production**: 30-day paper trading > 1.5% return, Sharpe > 1.0, checklist ✓

**When to Rollback:**
- Gate fails by >10% → Adjust model (retrain with different hyperparameters)
- Gate fails by >20% → Revisit assumptions (features? labels? CV strategy?)
- Paper trading Sharpe < 0.50 → Do NOT deploy; iterate on Phase 2

---

---

## Appendix: 주요 설계 결정 이력

| 날짜 | 결정 | 이유 |
|------|------|------|
| 2026-04-21 | DART backfill 방식 → 배치 전체 재실행으로 변경 | DART 피처를 ML 훈련 전용이 아닌 전략 신호 생성에도 반영 예정. backfill은 ML 피처만 수정하므로 신호 자체가 부정확한 문제 해결 불가 |
| 2026-04-21 | 기존 진행 중 배치 (collect_backtest_data.py) 중단 | DART 미반영 상태로 계속 실행해도 결과를 ML 훈련에 쓸 수 없음 |

**Version**: 1.2 | **Created**: 2026-04-21 | **Updated**: 2026-04-23 | **Data Range**: 2023-01-02~2026-04-22 | **Target Completion**: 2026-06-21
