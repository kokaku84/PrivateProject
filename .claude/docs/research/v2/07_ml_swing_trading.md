# Machine Learning for Swing Trading — Academic & Practical Review

## Source: WebSearch research compilation (May 2026)

---

## 1. Feature Engineering for Swing Trading ML Models

### Price-Based Features (High Importance)
```python
# Returns over multiple periods
features['ret_1d'] = close.pct_change(1)
features['ret_3d'] = close.pct_change(3)
features['ret_5d'] = close.pct_change(5)
features['ret_10d'] = close.pct_change(10)
features['ret_20d'] = close.pct_change(20)

# MA distances (normalized)
features['dist_ma5'] = (close - ma5) / ma5
features['dist_ma20'] = (close - ma20) / ma20
features['dist_ma60'] = (close - ma60) / ma60

# MA alignment score
features['ma_align'] = (ma5 > ma20).astype(int) + (ma20 > ma60).astype(int)  # 0, 1, or 2

# ATR ratio (volatility normalized)
features['atr_ratio'] = atr14 / close  # normalized ATR
```

### Momentum Features (High Importance)
```python
# RSI variants
features['rsi_14'] = compute_rsi(close, 14)
features['rsi_9'] = compute_rsi(close, 9)
features['rsi_slope'] = features['rsi_14'].diff(3)  # RSI direction

# Stochastic
features['stoch_k'] = compute_stoch_k(high, low, close, 14)
features['stoch_d'] = features['stoch_k'].rolling(3).mean()

# MACD
macd_line, signal_line, histogram = compute_macd(close, 12, 26, 9)
features['macd_hist'] = histogram
features['macd_hist_slope'] = histogram.diff(2)  # histogram direction
features['macd_signal_cross'] = (macd_line > signal_line).astype(int)

# CCI and ROC
features['cci_14'] = compute_cci(high, low, close, 14)
features['roc_10'] = close.pct_change(10) * 100
```

### Volume Features (Medium-High Importance)
```python
# Relative volume
features['rvol_10'] = volume / volume.rolling(10).mean()
features['rvol_20'] = volume / volume.rolling(20).mean()

# OBV slope
obv = compute_obv(close, volume)
features['obv_slope'] = obv.diff(5) / obv.abs().rolling(20).mean()

# MFI
features['mfi_14'] = compute_mfi(high, low, close, volume, 14)

# Volume deviation from MA
features['vol_dev_20'] = (volume - volume.rolling(20).mean()) / volume.rolling(20).std()
```

### Volatility Features (Medium Importance)
```python
# ATR normalized
features['atr_14'] = compute_atr(high, low, close, 14)
features['atr_ratio'] = features['atr_14'] / close

# Historical volatility ratio
hist_vol_5 = close.pct_change().rolling(5).std() * np.sqrt(252)
hist_vol_20 = close.pct_change().rolling(20).std() * np.sqrt(252)
features['vol_ratio'] = hist_vol_5 / hist_vol_20  # short/long vol ratio

# Bollinger Band width
features['bb_width'] = (bb_upper - bb_lower) / bb_middle
features['bb_pct_b'] = (close - bb_lower) / (bb_upper - bb_lower)
```

### Cross-Asset Features (High Importance — from Research)
```python
# US market overnight return (critical for Korean market)
features['sp500_overnight'] = sp500_close.pct_change(1).shift(1)  # previous night
features['soxx_return_1d'] = soxx_close.pct_change(1).shift(1)    # semiconductor ETF

# KOSPI relative performance
features['rs_vs_kospi_20d'] = stock_ret_20d - kospi_ret_20d

# VKOSPI level (Korean VIX)
features['vkospi'] = vkospi_close
features['vkospi_change'] = vkospi_close.pct_change(5)
```

### 수급 Features (Korean-Specific, High Importance)
```python
# Foreign investor flow
features['foreign_5d_sum'] = foreign_net_buy.rolling(5).sum()
features['foreign_consecutive'] = (foreign_net_buy > 0).rolling(5).sum()

# Institutional flow
features['institutional_5d_sum'] = institutional_net_buy.rolling(5).sum()
features['pension_3d_sum'] = pension_net_buy.rolling(3).sum()

# Smart vs retail divergence
features['smart_retail_div'] = (foreign_net_buy + institutional_net_buy).rolling(5).sum() - retail_net_buy.rolling(5).sum()
```

### Academic Feature Importance Rankings
From regime-aware LightGBM research (2025):
1. Cross-asset features (Bitcoin correlation, gold/equity ratio, yield curve) — HIGHEST for tech stocks
2. Macroeconomic features (yield curve, credit spreads) — important for regime
3. Volume features (RVOL, OBV slope) — medium importance
4. Traditional momentum (RSI, MACD) — lower than expected; useful for timing
5. Raw price patterns — LSTM research shows raw OHLCV comparable to technical indicators

---

## 2. Target Variable Design

### Triple Barrier Method (Lopez de Prado)
Most appropriate labeling for swing trading ML:
```
Three barriers:
- Upper barrier: +profit_target% (e.g., +7%)
- Lower barrier: -stop_loss% (e.g., -4%)  
- Vertical barrier: time_limit days (e.g., 10 days)

Label:
- +1: Price hit upper barrier first (profitable)
- -1: Price hit lower barrier first (stopped out)
- 0: Neither hit within time_limit (time stop)
```

### Korean Market Optimal Triple Barrier Parameters
From arxiv paper (2025), Korean stocks 2006-2024:
- **Optimal window**: 29 days
- **Optimal barriers**: ±9%
- **Resulting label distribution**:
  - Time limit (0): 36.16% — most common
  - Take profit (+1): 34.89%
  - Stop loss (-1): 28.95%
- Relatively balanced → good for binary/ternary classification

### Simpler Target: Binary 5-day Forward Return
For swing trading (5-7 day hold):
```python
# Binary target: positive or negative 5-day return
threshold = 0.03  # 3% minimum to classify as positive
target = (close.shift(-5) / close - 1 > threshold).astype(int)
```

### Target Comparison
| Target Type | Pros | Cons |
|-------------|------|------|
| Triple barrier | Realistic, handles asymmetric returns | Complex, parameter-sensitive |
| Binary forward return | Simple, interpretable | Ignores path dependency |
| Sharpe-weighted return | Risk-adjusted | Complex to implement |
| RR ratio | Captures quality | Requires stop level definition |

**Recommendation**: Triple barrier for meta-labeling gate; binary forward return for initial feature importance analysis.

---

## 3. Model Selection

### Academic Evidence for Korean Market
From arxiv paper (2504.02249, Korean stocks 2006-2024):
- **LightGBM** and **XGBoost**: Best among traditional ML models
- **LSTM**: Achieves comparable performance using ONLY raw OHLCV (no indicators)
- Key finding: Raw OHLCV data ≈ feature-engineered technical indicators for prediction

From regime-aware LightGBM study (MDPI Electronics 2025):
- LightGBM Sharpe: **0.938** vs XGBoost: 0.795
- Regime conditioning significantly improves performance
- SHAP analysis shows different features matter in different regimes

From hybrid approach study (LightGBM + XGBoost + portfolio optimization):
- Ensemble outperforms single models
- LightGBM advantages: Leaf-wise tree growth → faster convergence, better for sparse financial data

### Model Comparison Summary
| Model | Sharpe (reported) | Korean Evidence | Best For |
|-------|------------------|----------------|---------|
| LightGBM | 0.938 | Strong | Primary model |
| XGBoost | 0.795 | Strong | Ensemble/backup |
| LSTM | Comparable to LightGBM | Strong (raw OHLCV) | Alternative |
| Random Forest | Lower | Moderate | Feature importance baseline |
| Neural Networks | Variable | Limited | Experimental |

### Why Ensemble Trees Outperform in Financial Data
- Financial data is noisy with fat tails → tree models handle outliers better than linear models
- Feature interactions matter (RSI + volume together > separately) → trees capture interactions natively
- Missing data handling: Trees handle NaN natively
- No need for feature scaling (unlike neural networks)

---

## 4. Overfitting Prevention

### Walk-Forward Validation (Mandatory)
From research: Walk-forward is "gold standard" for financial ML
```
Setup:
- Training window: 12 months (expanding)
- Test window: 3 months (rolling)
- Purge window: 10 days (gap between train and test)
- Embargo: 5 days after test period before including in next train

Repeat: Train on months 1-12, test month 13-15 → 
         Train on months 1-15, test month 16-18 → etc.
```

### Purging and Embargo (Lopez de Prado Framework)
- **Purging**: Remove train samples that overlap with test period (prevents label leakage)
- **Embargo**: Buffer period after test before it enters training (prevents information leakage from test)
- For 5-day forward return targets: Purge = 5 days; Embargo = 2 days minimum

### Combinatorial Purged Cross-Validation (CPCV)
- More robust than standard purged CV
- Tests multiple non-overlapping test splits
- Provides distribution of performance metrics (not just single point estimate)

### Feature Importance Stability
- Run model on 5 different time periods
- Features consistently in top 10 = stable features
- Features that appear/disappear = noisy features to exclude

### Minimum Training Sample Size
From academic guidance for Korean stock ML:
- **Minimum**: 500 training samples per model
- **Recommended**: 1000+ samples for stable generalization
- Korean stock universe: 500+ stocks × 252 trading days/year = ample data for cross-sectional models
- Single-stock models: Need 5+ years of daily data (1260+ samples)

---

## 5. Meta-Labeling (Lopez de Prado)

### Concept
- Primary model: Rule-based system generates directional signal (long/short)
- Secondary model (meta-label): Binary classifier decides whether to ACT on primary signal
- Output: predict_proba → probability signal is profitable → apply threshold

### Benefits Over Score Blending
| Approach | Advantage | Disadvantage |
|----------|-----------|-------------|
| Meta-labeling | Keeps primary model interpretable; gate is separate | Requires labeled historical trades |
| Score blending | Simple, unified | Hard to isolate what's working |
| Meta-labeling | Can achieve high precision at cost of recall | Fewer trades |

### Implementation
```python
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import roc_auc_score

# Step 1: Primary model generates signals
primary_signals = rule_based_signals(data)  # +1 or 0

# Step 2: Label outcomes (triple barrier)
labels = triple_barrier_labels(data, primary_signals,
                               profit_target=0.07,
                               stop_loss=0.04,
                               time_limit=10)

# Step 3: Train meta-label model on features at signal time
X_train = features[primary_signals == 1]  # only signal days
y_train = labels[primary_signals == 1]    # 1=profitable, 0=unprofitable

meta_model = GradientBoostingClassifier(n_estimators=100)
meta_model.fit(X_train, y_train)

# Step 4: In production, gate primary signals
def should_trade(features_today: dict) -> bool:
    proba = meta_model.predict_proba([features_today])[0][1]
    return proba >= 0.55  # threshold (tune via CV)
```

### AUC Requirements
- AUC < 0.52: Meta-label model has no edge → revert to primary signal only
- AUC 0.52–0.58: Marginal edge → use with high threshold (> 0.60 probability)
- AUC 0.58–0.65: Good edge → reliable gate
- AUC > 0.65: Strong edge → full implementation
- Current SwingAI ML implementation: AUC = 0.6741 (from MEMORY.md) → strong edge confirmed

### Threshold Optimization
- Higher threshold → fewer trades, higher precision, lower recall
- Optimal threshold: Maximize F1 or Sharpe on validation set
- Korean market SwingAI: Current threshold = 0.40 (from MEMORY.md, thr=0.40 채택)

---

## 6. Online Learning for Regime Adaptation

### Rolling Retraining Frequency
| Frequency | Pros | Cons |
|-----------|------|------|
| Daily | Most current | Overfitting to recent noise |
| Weekly | Balance | Moderate |
| Monthly | Stable | May lag regime changes |
| Quarterly | Very stable | May miss regime transitions |

**Recommendation**: Monthly retraining for meta-label model; regime detection updated daily.

### Warm-Start vs Cold-Start
- **Warm-start**: Keep existing model, add new data, continue training
- **Cold-start**: Retrain from scratch on expanding window
- For LightGBM: Cold-start on expanding window (more reliable)

### Concept Drift Detection
- Monitor: Model AUC on recent 3-month window
- Alert if AUC drops below baseline by > 0.05
- Trigger: Early retraining or weight decay on old data

---

## 7. Korean Market ML Academic Papers

### Key Papers Found
1. **Triple Barrier Labeling Korean Stocks (arXiv 2504.02249, 2024-2025)**
   - Dataset: Korean stocks 2006-2024
   - Finding: LSTM ≈ LightGBM ≈ XGBoost using raw OHLCV
   - Optimal parameters: 29-day window, ±9% barriers
   - Models: 15 traditional + 4 deep learning architectures compared

2. **Forecasting Returns ML Korean and US Markets (Springer 2024)**
   - Used 137 financial + economic variables
   - LightGBM and XGBoost among best performers
   - Handles multicollinearity in high-dimensional data

3. **Regime-Aware LightGBM (MDPI Electronics, March 2026)**
   - Rolling HMM regime detection (no lookahead)
   - 100 expanding-window walk-forward folds
   - 10-day purge, per-fold scaler fitting
   - Sharpe 0.938 vs XGBoost 0.795
   - SHAP: Cross-asset features > traditional TA for high-beta tech stocks

4. **IPO Return Prediction KOSPI/KOSDAQ (2021)**
   - Random Forest, XGBoost, DNN superior to conventional methods
   - Applied to 1,165 IPO cases 2004-2021

5. **Asset Pricing Tests Korean Market (Wiley 2024)**
   - Gross profitability, percent accruals, long-term momentum = parsimonious pricing model
   - KOSPI + KOSDAQ 2001-2023

---

## 8. Practical ML Pipeline for Daily Trading

### EOD Pipeline Architecture
```
18:00 KST (T+0 after close):
├── Fetch T+0 OHLCV data (pykrx)
├── Fetch T+0 수급 data (pykrx or KIS API)
├── Compute all technical features (T+0 close values)
├── Compute cross-asset features (US market T+0 close)
│
19:00 KST (T+0 evening):
├── Run primary signal scoring (rule-based, 0-100 score)
├── Filter universe to candidates (score > 40)
├── Run meta-label model inference (predict_proba)
├── Final candidate list = score > 60 AND proba > threshold
│
Next morning pre-market:
└── Execute top-N candidates at market open
```

### Model Versioning
- Store model with: version, training_date, AUC_validation, feature_list
- A/B testing: Run new model alongside current; compare for 20 trades before switching
- Rollback: Keep previous 3 model versions for comparison

### Inference Latency
- EOD inference: Latency not critical (batch computation at close)
- Feature computation for 500+ stocks: < 30 seconds with vectorized pandas/numpy
- Model inference for 50 candidates: < 1 second (LightGBM is fast)

---

## Sources Referenced
- [Triple Barrier Korean Markets — arXiv 2504.02249](https://arxiv.org/abs/2504.02249)
- [Regime-Aware LightGBM — MDPI 2025](https://www.mdpi.com/2079-9292/15/6/1334)
- [Forecasting Korean + US Returns — Springer 2024](https://link.springer.com/article/10.1186/s40854-024-00648-w)
- [Hybrid LightGBM + XGBoost — Atlantis Press](https://www.atlantis-press.com/proceedings/icdeba-24/126008552)
- [Meta-Labeling — Wikipedia](https://en.wikipedia.org/wiki/Meta-Labeling)
- [Hudson Thames Meta-Labeling Research](https://hudsonthames.org/does-meta-labeling-add-to-signal-efficacy-triple-barrier-method/)
- [Korean Asset Pricing Tests — Wiley 2024](https://onlinelibrary.wiley.com/doi/10.1111/ajfs.12475)
- [Machine Learning for Trading — Stefan Jansen GitHub](https://github.com/stefan-jansen/machine-learning-for-trading)
