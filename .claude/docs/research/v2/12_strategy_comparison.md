# Competing Strategies Comparison

## Source: WebSearch research compilation (May 2026)

---

## 1. Trend Following vs Mean Reversion

### When Each Works
| Regime | Winner | Evidence |
|--------|--------|---------|
| BULL trending | Trend following | ADX > 25, momentum stocks outperform |
| BEAR declining | Trend following (short) | Momentum to downside |
| SIDEWAYS | Mean reversion | RSI extremes, Bollinger Band touches |
| HIGH_VOL transitions | Neither (reduce exposure) | Whipsaws kill both |

### Korean Market Historical Evidence (2015-2025)
- Korean market overall: **Reversal effects dominate** (academic study 1983-2023)
- Individual stock momentum exists only in certain sub-periods (post-1997 crisis)
- Industry-level momentum: No significant effect
- Conclusion: Korean market leans toward mean reversion at individual stock level
- BUT: Strong momentum exists in theme cycles (3-5 day bursts)

### Combining Both in One System
Current 4-AI architecture already implements this:
- SwingAI: Primarily trend/momentum (5-10 day holds)
- EmotionalAI: Sentiment momentum (shorter)
- StatisticalAI: Quantitative (both approaches)
- HunterAI: Pure momentum (volume breakout)

Missing: Explicit mean-reversion strategy (could be added to SwingAI for SIDEWAYS regime)

### Holding Period Differences
- Trend following: 7-20 days (wait for trend to develop and extend)
- Mean reversion: 2-5 days (quick snapback to equilibrium)
- Hybrid: 5-10 days (captures both within same framework)

---

## 2. Momentum vs Contrarian Approaches

### Cross-Sectional Momentum in Korean Market
Academic evidence (Investment Analysts Journal 2024, Tandfonline):
- Study period: Korean equity market 1983-2023
- Finding: **Reversal (contrarian) effects dominate over momentum**
- Momentum sub-periods exist: Some periods show momentum, but not consistently
- Industry momentum: No significant effects (unlike US market where industry momentum is strong)
- Post-1997 crisis: Momentum effects appear but are weaker than in US

### Time-Series Momentum (Trend Following at Index Level)
- KOSPI index itself: Some time-series momentum exists
- Individual stock level: Weaker than cross-sectional
- 52-week momentum: Weak evidence in Korea vs strong in US

### Regime Conditional
- **BULL regime**: Momentum strategies work (buy strength, stocks keep going up)
- **SIDEWAYS regime**: Contrarian (RSI extremes, Bollinger Band touches) works better
- **BEAR regime**: Short-term contrarian bounces but overall downtrend prevails
- Recommendation: Use momentum in BULL, contrarian in SIDEWAYS (regime-conditional)

---

## 3. Breakout Trading

### Types of Breakouts
**Price Breakout:**
- 52-week high breakout: Relatively strong evidence globally; Korean evidence mixed
- Range/pattern breakout: Cup-and-handle, triangle, rectangle
- MA breakout: Price crossing above MA60 or MA120

**Volume Breakout (Most Relevant for Korean Market):**
- Volume surge ≥ 1.5-2.0× average + price move = momentum signal
- HunterAI already uses: vol≥3×, price≥+5% (from CLAUDE.md)
- Research: Breakout trading with volume confirmation requires 50%+ volume increase above average

### Success Rates
| Pattern | Success Rate (Global) | Volume Required |
|---------|----------------------|----------------|
| Flag/Pennant breakout | 83% | 1.5× average |
| Triangle breakout | 72% | 2.0× average |
| Rectangle breakout | 68% | 1.5× average |
| Random breakout (no pattern) | ~50% | 2.0× (higher bar) |

### False Breakout Rate
- Without volume confirmation: False breakout rate 40-60%
- With RVOL ≥ 1.5×: False breakout rate drops to 20-30%
- With close above resistance (not just intraday breach): Further reduction to 15-25%
- Korean specific: Retail-driven breakouts in KOSDAQ often fail; institutional-driven are more reliable

### Confirmation Filters to Reduce False Breakouts
1. **Volume**: RVOL ≥ 1.5× on breakout candle
2. **Close above**: Must CLOSE above resistance (not just touch)
3. **Wait for retest**: Enter on pullback to former resistance (now support)
4. **수급**: Foreign or institutional net buying on breakout day
5. **Market context**: KOSPI not in BEAR regime (avoid breakouts in declining market)

---

## 4. Pullback/Retracement Trading (눌림목)

### Fibonacci Retracement in Korean Market
- 38.2% and 61.8% retracement levels: Watch but not uniquely important in Korean market
- More commonly used: MA levels as retracement targets (practical over Fibonacci)
- Korean community prefers: 20일선 pullback over Fibonacci

### MA Pullback Entries — Primary Korean Swing Method
The most commonly used and empirically supported approach in Korean swing trading:
```
Setup: Stock in uptrend (MA5 > MA20 > MA60)
Trigger: Price pulls back to touch MA20
Confirmation: RSI < 50 (pullback, not just consolidation) + volume declining
Entry: First bullish candle after touching MA20
Stop: 2% below MA20
Target: Previous high or MA20 + 1.5×ATR
```

### Distinguishing Healthy Pullback vs Trend Reversal
| Signal | Healthy Pullback | Trend Reversal |
|--------|-----------------|----------------|
| Volume | Declining on pullback | Rising on decline |
| RSI | 40-55 range | Breaking below 40 |
| MA structure | MA5 > MA20 > MA60 still | MA5 crossing below MA20 |
| 수급 | Smart money still buying | Smart money selling |
| Support | Holding at MA20 | Breaking MA20 and MA60 |
| Duration | 3-7 days pullback | > 10 days declining |

### 8-EMA Pullback Strategy (Global Best Practice)
- Stock breaks above MA50 cleanly
- Pulls back to MA8 (8-day EMA)
- First touch of MA8 = entry
- Stop: 2% below MA20
- Used by professional swing traders (Morpheus Trading Group methodology)
- Korean adaptation: Use MA5 (5일선) instead of 8-EMA (Korean convention)

---

## 5. Gap Trading

### Opening Gap Dynamics in Korean Market
Korean market opens at 9:00 KST after overnight US session:
- US market rises strongly → Korean market often gaps up
- US market falls → Korean market gaps down

### Gap Follow-Through vs Gap Fill
| Gap Type | Typical Behavior | Strategy |
|----------|-----------------|---------|
| Small gap up (< 1%) | Often fills intraday | Fade gap; buy pullback |
| Medium gap up (1-3%) | 50/50 fill vs follow-through | Wait and see |
| Large gap up (> 3%) with volume | Follow-through more common | Buy strength |
| Gap up in downtrend | Dead cat bounce — fade | Avoid or short |

### Gap Up Size Thresholds
- < 0.5%: Negligible gap; irrelevant signal
- 0.5-2%: Small gap; likely fills; cautious
- 2-5%: Medium gap; US market driven; follow SOXX signal
- > 5%: Large gap; usually catalyst-driven; stock-specific

---

## 6. Earnings-Based Swing

### Post-Earnings Drift (PEAD) in Korean Market
- Korean earnings announcements: Quarterly (3, 6, 9, 12 months)
- 잠정실적 (preliminary earnings): Often released 30 days before official
- Post-announcement drift: Less pronounced in Korea vs US
- EPS beat magnitude: > 10% EPS beat = meaningful positive signal

### Pre-Earnings Swing Positioning
- Enter 5-10 days before earnings if:
  1. Analyst consensus upgrades recent
  2. 수급: Institutional buying (insiders accumulating?)
  3. Technical: Above MA20 and MA60
- Exit BEFORE earnings (avoid binary risk)

### Caution: Korea-Specific Earnings Risk
- Korean companies sometimes pre-announce poor results ("영업이익 경고")
- Biotech/pharmaceutical clinical trial results = gap risk
- Do NOT hold through earnings for systematic swing strategies

---

## 7. Sector Rotation Strategy

### Top-Down Implementation for Korean Market
```
Level 1: Global macro (US VIX, SOXX, yield curve)
  → Determines overall risk appetite
  → SOXX up → Korean semiconductor attractive

Level 2: Korean market regime (KOSPI ADX, VKOSPI)
  → BULL: Full deployment; momentum sectors
  → SIDEWAYS: Select outperforming sectors only

Level 3: Sector selection
  → Compute 20-day relative strength: Sector return - KOSPI return
  → Select top 2-3 sectors by RS

Level 4: Stock selection within top sectors
  → Apply full swing scoring to stocks in selected sectors
  → Select top 3-5 stocks by composite score
```

### Sector Relative Strength Measurement
```python
def compute_sector_rs(sector_prices: pd.Series,
                      kospi_prices: pd.Series,
                      window: int = 20) -> float:
    """Sector relative strength vs KOSPI"""
    sector_ret = sector_prices.pct_change(window).iloc[-1]
    kospi_ret = kospi_prices.pct_change(window).iloc[-1]
    return sector_ret - kospi_ret
```

### 2024-2025 Korean Sector Rotation Evidence
- 2025: Semiconductor (AI demand), Defense, Nuclear, K-Beauty led
- KOSPI gained 76% in 2025; Samsung +125%, SK Hynix ~4×
- Sector rotation was fast: Defense and nuclear emerged mid-year
- KOSDAQ small-cap themes: Each theme lasted 3-5 sessions (very fast rotation)

---

## 8. Multi-Factor Combination (Academic Evidence)

### Korean Market Factor Evidence (2001-2023 study, Wiley 2024)
Parsimonious pricing model for Korean stocks:
- **Gross profitability**: Positive factor (quality premium)
- **Percent accruals**: Negative factor (accrual anomaly — high accruals = future underperformance)
- **Long-term momentum**: Positive factor (12-month momentum, skip 1 month)
These three factors together explain most cross-sectional variation in Korean returns.

### Factor Decay Rates
- Short-term momentum (1-month): Reverses quickly (1-3 months in Korea)
- Medium-term momentum (12-1 month): Some persistence (3-6 months)
- Value (PBR, PER): Slow factor; quarterly rebalancing sufficient
- Quality (profitability): Slow factor; semi-annual rebalancing

### Quality + Momentum + Low Volatility (Defensive Combo)
For Korean swing trading:
- Quality filter: ROE > 10%, debt/equity < 1.0 (avoid leveraged companies)
- Momentum filter: 20-day RS vs KOSPI > 0
- Low volatility filter: ATR/price < 4% (not overly volatile)
- Combined: Higher Sharpe than any single factor alone

### Practical Implementation for SwingAI
```python
def multi_factor_score(ticker_data: dict) -> float:
    """Multi-factor composite score for Korean swing"""
    score = 0.0
    
    # Quality factor (20 points)
    if ticker_data['roe'] > 0.10:
        score += 10
    if ticker_data['debt_equity'] < 1.0:
        score += 10
    
    # Momentum factor (40 points)
    rs_20d = ticker_data['rs_vs_kospi_20d']
    score += min(40, max(0, rs_20d * 200))  # 20% RS = 40 points
    
    # Technical factor (30 points)
    score += ticker_data['technical_score'] * 0.30
    
    # 수급 factor (10 points)
    if ticker_data['foreign_5d_sum'] > 0:
        score += 5
    if ticker_data['institutional_5d_sum'] > 0:
        score += 5
    
    return min(100.0, score)
```

---

## Strategy Recommendation Matrix for SwingAI

| Market Regime | Primary Strategy | Secondary Strategy | Hold Period |
|---------------|-----------------|-------------------|-------------|
| BULL | MA pullback (눌림목) | Breakout (돌파) | 7-15 days |
| SIDEWAYS | Mean reversion (박스권) | Relative strength leaders | 3-7 days |
| BEAR | Capital preservation | Defensive 수급 plays only | 3-5 days max |
| HIGH_VOL | Reduce all exposure | Crisis bounces only (small size) | 1-3 days |

---

## Sources Referenced
- [Momentum and Reversal Korean Market — Tandfonline 2024](https://www.tandfonline.com/doi/full/10.1080/10293523.2024.2448054)
- [Asset Pricing Korean Market — Wiley 2024](https://onlinelibrary.wiley.com/doi/10.1111/ajfs.12475)
- [Breakout Trading — Trade With the Pros](https://tradewiththepros.com/breakout-trading-setups/)
- [Volume Confirms Breakouts — LuxAlgo](https://www.luxalgo.com/blog/how-volume-confirms-breakouts-in-trading/)
- [8-EMA Pullback Strategy — Morpheus Trading](https://morpheustrading.com/blog/spy-200-ma-break-9-2-2-2-2-2-3-2-2-2-2/)
- [KOSPI Sector Leadership 2025 — Korea Herald](https://www.koreaherald.com/article/10646103)
- [Definitive Guide Pullbacks vs Breakouts — Rayner Teo](https://www.tradingwithrayner.com/guide-to-trading-pullbacks-and-breakouts/)
- [Factor Evidence Korean Market — ScienceDirect 2024](https://www.sciencedirect.com/science/article/abs/pii/S1544612324009760)
