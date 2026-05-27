# Market Regime Detection Methods — Scientific Analysis

## Source: WebSearch research compilation (May 2026)

---

## 1. ADX-Based Regime Classification

### Exact Thresholds (Validated)
| ADX Range | Regime Label | Trading Approach |
|-----------|-------------|-----------------|
| 0–15 | CHOPPY / NO TREND | Mean reversion only; avoid directional bets |
| 15–20 | TRANSITION (weak) | Caution; signals unreliable |
| 20–25 | EMERGING TREND | Early entry with tight stops |
| 25–40 | STRONG TREND | Full trend-following |
| 40–50 | OVEREXTENDED TREND | Reduce size; trend late-stage |
| > 50 | EXTREME / EXHAUSTION | Exit trend positions; reversal risk |

### Transition Period Handling
- ADX rising from < 20 to > 25: Trend initiation → increase position size
- ADX falling from > 40 to < 30: Trend weakening → trail stops tighter
- ADX flat 15–25: Indeterminate → apply lower confidence weight (50% normal size)

### Index ADX vs Individual Stock ADX
- **KOSPI ADX** (index level): Market-wide regime indicator
  - KOSPI ADX > 25 = trending market → favor breakout/momentum strategies
  - KOSPI ADX < 15 = range-bound market → favor mean reversion
- **Individual stock ADX**: Entry filter
  - Stock ADX > 25 required for breakout entry (confirms individual trend)
  - Stock ADX < 20 = range-trading candidate

---

## 2. Volatility-Based Regime: VKOSPI

### VKOSPI Definition
- 30-day implied volatility index from KOSPI 200 options
- Calculated from OTM call/put options across strike range
- Interpolated between near-month and next-month expirations
- Korea's equivalent of VIX

### Key Research Findings
From regime-dependent threshold VAR models:
- **Negative contemporaneous correlation** between VKOSPI and KOSPI 200 (always)
- In **normal (lower) regime**: KOSPI 200 leads VKOSPI (price drives implied vol)
- In **high-volatility (upper) regime**: VKOSPI leads KOSPI 200 (fear drives price)
- Critical insight: During high-vol regimes, lagged VKOSPI positively predicts KOSPI 200 (mean reversion dynamic)

### Practical VKOSPI Thresholds (Derived from Historical Context)
| VKOSPI Level | Market Regime | Swing Strategy |
|-------------|--------------|----------------|
| < 15 | Low volatility / BULL | Normal position sizing; breakout entries |
| 15–20 | Normal | Standard swing operations |
| 20–25 | Elevated volatility | Reduce position size 25%; tighten stops |
| 25–30 | HIGH VOLATILITY | Reduce to 50% normal size; wider stops needed |
| > 30 | CRISIS / BEAR | Minimal exposure; capital preservation mode |

---

## 3. Moving Average Spread Regime

### MA20–MA60 Spread as Regime Indicator
- **Spread formula**: (MA20 - MA60) / MA60 × 100 = spread percentage
- Positive spread = short-term MA above long-term MA = bullish
- Negative spread = short-term MA below long-term MA = bearish

### Threshold Interpretation
| Spread | Regime | Action |
|--------|--------|--------|
| > +2% and rising | Strong BULL | Full long exposure |
| +0.5% to +2% | Moderate BULL | Normal swing |
| -0.5% to +0.5% | SIDEWAYS | Range strategies |
| -2% to -0.5% | Moderate BEAR | Reduced exposure |
| < -2% | Strong BEAR | Capital preservation |

### Rate of Change of Spread
- Spread accelerating upward = momentum building (increase size)
- Spread decelerating while positive = trend weakening (reduce size)
- Spread crossing zero = regime change signal (transition period — reduce all positions temporarily)

---

## 4. Trend Strength Metrics

### Linear Regression Slope (20-day)
- Calculate best-fit line through last 20 closing prices
- **Slope > 0 and steep**: Strong uptrend
- **Slope > 0 and shallow**: Weak uptrend
- **Slope < 0**: Downtrend
- Normalize by price level: slope / current_price × 100 = daily return rate estimate

### R-Squared of Price vs Time
- High R² (> 0.8): Price following linear trend well → trend-following strategies
- Low R² (< 0.4): Price not following linear trend → mean reversion strategies
- Mid R² (0.4–0.8): Mixed regime → use other indicators to confirm

### Hurst Exponent
- **H > 0.5**: Persistent (trending) — momentum strategies work
- **H = 0.5**: Random walk — no edge
- **H < 0.5**: Mean-reverting — contrarian strategies work
- Korean stocks: Hurst typically 0.45–0.55 (near random), meaning edges are small
- During BULL regime: Hurst shifts toward 0.55–0.65 for individual momentum stocks

---

## 5. Statistical Regime Detection

### Hidden Markov Models (HMM)
- Academic framework for Korean market regime classification
- Typically 2-state (bull/bear) or 3-state (bull/bear/sideways) models
- From 2025 research (Regime-Aware LightGBM paper):
  - Rolling HMM for regime detection eliminates look-ahead bias
  - Combined with LightGBM: model autonomously learns different strategies per regime
  - In bear regimes: Mean reversion logic dominates (distance from 200-day SMA)
  - In bull regimes: Momentum/risk appetite indicators dominate

### Bai-Perron Breakpoint Detection
- Detects structural breaks in time series
- Identifies when regime fundamentally changed (not just oscillation)
- Useful for detecting: Korean market's key structural shifts (2017 crypto, 2020 COVID, 2023 AI boom)

### Kalman Filter Applications
- Dynamic estimation of hidden state (regime probability)
- Smooth regime transitions vs hard thresholds
- More sophisticated but computationally expensive for EOD use

---

## 6. Composite Regime Score

### Multi-Indicator Scoring Framework
```
regime_score = (
    adx_score × 0.30 +        # ADX level and direction
    ma_spread_score × 0.25 +   # MA20/MA60 spread
    vkospi_score × 0.20 +      # Volatility level
    rsi_regime_score × 0.15 +  # RSI centerline position
    volume_trend_score × 0.10  # Volume trend direction
)
```

### Score → Regime Mapping
| Score Range | Regime | Strategy Weight |
|-------------|--------|----------------|
| 70–100 | BULL | Momentum/Breakout 100% |
| 50–70 | WEAK BULL | Momentum 60% / Range 40% |
| 30–50 | SIDEWAYS | Range/Mean-Reversion 100% |
| 10–30 | WEAK BEAR | Reduced size; defensive |
| 0–10 | BEAR | Capital preservation |

---

## 7. Global Market Regime: US→Korea Lead

### Key Findings
- US market regime is a LEADING indicator for Korean market regime
- Correlation increases during bear/crisis regimes (Korean stocks become more correlated with US)
- KOSPI beta to S&P500 ≈ 1.2–1.5 in normal periods; rises to 1.8–2.2 in crisis

### Practical Implementation
- VIX > 30: Assume Korean market entering high-vol regime; reduce exposure
- VIX < 15 + S&P500 ADX > 25: Favorable for Korean BULL strategies
- US overnight return: Strong US session → Korean market opens higher (lead indicator for gap)

### Semiconductor Specific
- SOXX (semiconductor ETF) is critical for Samsung/SK Hynix → KOSPI
- SOXX daily return has 0.7–0.85 correlation with Korean semiconductor sector the following day

---

## 8. Korean-Specific Regime Indicators

### KOSPI 200 vs KOSDAQ Divergence
- KOSDAQ outperforming KOSPI: Risk-on, growth sentiment → favor growth/small-cap swing
- KOSDAQ underperforming KOSPI: Risk-off, defensive → favor large-cap KOSPI plays
- Divergence > 5% over 20 days: Regime signal

### Foreign Investor Flow Regime
- Cumulative 20-day foreign net buy > 1 trillion KRW: Bull regime support
- Foreign net sell for 5+ consecutive days: Regime deteriorating
- From research: Foreign net buy → positive impact on KOSPI more pronounced than KOSDAQ

### Sector Rotation as Regime Indicator
- Defensive sectors (utilities, food) leading: Late BULL or early BEAR
- Cyclicals (semiconductor, battery) leading: BULL regime
- Financial sector leading: Early BULL (banks front-run recovery)

---

## 9. Regime Persistence (Korean Market Historical)

### Duration Statistics (2015–2025 approximate)
| Regime | Typical Duration | Range |
|--------|-----------------|-------|
| BULL | 6–18 months | 3–30 months |
| BEAR | 3–12 months | 1–18 months |
| SIDEWAYS | 3–9 months | 1–24 months |
| HIGH_VOL | 1–3 months | 2 weeks – 6 months |

### Notable Korean Regime Periods
- **COVID BEAR**: Feb–Mar 2020 (very short, ~2 months)
- **COVID BULL**: Apr 2020 – Jun 2021 (14 months)
- **BEAR/SIDEWAYS**: Jul 2021 – Dec 2022 (18 months, KOSPI 2200–2900 range)
- **Recovery BULL**: Jan 2023 – Jul 2024 (partial)
- **SIDEWAYS/WEAK**: Jul 2024 – Feb 2025 (KOSPI stuck 2300–2800)
- **Strong BULL 2025**: Mar 2025 – Dec 2025 (+76% annual)

### Transition Probabilities (Rough Estimates)
- BULL → SIDEWAYS: Most common transition (40%)
- SIDEWAYS → BULL: 35%
- SIDEWAYS → BEAR: 25%
- BULL → BEAR (direct): 20% (usually through SIDEWAYS)

---

## 10. Real-Time vs End-of-Day Regime Detection

### Daily Resolution (Sufficient for Swing Trading)
- Regime detection at EOD is adequate for 3-10 day swing positions
- No need for intraday regime detection for SwingAI
- Daily regime signal should be computed after market close (T+0 EOD)
- Applied to next day's trading decisions (T+1 entries)

### Key Challenge
- Regime is backward-looking by definition
- Use regime probabilities (0–100%) rather than hard state labels
- Blend between regimes during transition periods

---

## Sources Referenced
- [VKOSPI Regime Research — Tandfonline](https://www.tandfonline.com/doi/abs/10.2753/REE1540-496X500501)
- [Regime-Aware LightGBM — MDPI Electronics 2026](https://www.mdpi.com/2079-9292/15/6/1334)
- [ADX Indicator — StockCharts](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-directional-index-adx)
- [Hybrid AI Trading System — arXiv 2601.19504](https://arxiv.org/html/2601.19504)
- [Market Regime Classifier — GitHub](https://github.com/glitchymagic/market-regime-classifier)
- [KOSPI Volatility Index — Investing.com](https://www.investing.com/indices/kospi-volatility)
