# Algorithmic Swing Trading System Design

## Source: WebSearch research compilation (May 2026)

---

## 1. Signal Generation Architecture

### Rule-Based vs ML-Based vs Hybrid

| Approach | Pros | Cons | Best For |
|----------|------|------|---------|
| Rule-Based | Interpretable, no overfitting risk, stable | Misses complex patterns, rigid | Core signal logic |
| ML-Based | Captures non-linear patterns, adapts | Overfitting risk, opaque, needs retraining | Secondary filter/gate |
| Hybrid | Best of both | Complexity, maintenance | Production systems |

### Recommended Architecture for Korean Swing
```
Primary Signal Layer (Rule-Based):
  → Technical conditions (MA, RSI, Volume, Pattern)
  → 수급 filter (foreign + institutional flow)
  → Regime gate (ADX, VKOSPI, MA spread)

Secondary Filter Layer (ML):
  → Meta-label binary classifier (approve/reject primary signal)
  → Trained on: features at signal time → outcome (triple barrier label)
  → Output: probability of profitable trade

Final Score = Primary_Signal_Score × ML_Gate_Probability
```

### Hybrid Without Overfitting
- Rule-based core = structural protection against overfitting
- ML layer = fitted on regime-stratified walk-forward splits
- Never optimize rule-based parameters using ML output (circular overfitting)

---

## 2. Universe Filtering: 2000+ → 20-50 Stocks

### Priority Filter Order
```
Step 1: Exchange filter
  → KOSPI + KOSDAQ combined
  → Exclude: KONEX (illiquid), ETFs, REITs (unless intentional)

Step 2: Liquidity filter (HARD cutoff)
  → Daily trading value (거래대금) ≥ 10억 KRW (minimum)
  → Recommended: ≥ 30억 KRW for reliable fills
  → Market cap ≥ 500억 KRW minimum

Step 3: Price filter
  → Price ≥ 3,000 KRW (avoids penny stock manipulation)
  → Price ≤ 300,000 KRW (avoids single-share constraint)
  → For test mode (100k KRW/AI): Price ≤ 100,000 KRW ideal

Step 4: Technical filter
  → Price above MA60 (avoid downtrend stocks)
  → ADX(14) ≥ 15 (some trending character)
  → Recent 20-day return > -15% (avoid crash stocks)

Step 5: 수급 filter (optional but powerful)
  → 외국인 or 기관 net buy in last 3 days
  → No consecutive 5+ days of net sell

Step 6: Score ranking
  → Composite signal score (see section 3)
  → Select top 10-20 by score
```

---

## 3. Signal Scoring Systems (0-100 Scale)

### SwingScan-Inspired Composite Score
Based on research finding that 5-factor composite scores (0-100) with 60+ threshold for signals and 80+ for high confidence are effective:

```python
def compute_swing_score(stock_data: dict) -> float:
    score = 0.0

    # Factor 1: Momentum (30 points max)
    # Price change vs MA and recent returns
    momentum_score = compute_momentum(stock_data)  # 0-30
    score += momentum_score

    # Factor 2: Volume surge (25 points max)
    # RVOL vs 20-day average
    volume_score = compute_volume_surge(stock_data)  # 0-25
    score += volume_score

    # Factor 3: Trend quality (20 points max)
    # ADX level, MA alignment (5/20/60 stack)
    trend_score = compute_trend_quality(stock_data)  # 0-20
    score += trend_score

    # Factor 4: Candle quality (15 points max)
    # Body/range ratio, candle pattern
    candle_score = compute_candle_quality(stock_data)  # 0-15
    score += candle_score

    # Factor 5: R/R setup (10 points max)
    # Distance to nearest support, ATR-based stop workability
    rr_score = compute_rr_setup(stock_data)  # 0-10
    score += rr_score

    return min(score, 100.0)
```

### Score Thresholds
| Score | Action | Confidence |
|-------|--------|-----------|
| 80–100 | Strong buy signal | High confidence — full position |
| 60–79 | Standard buy signal | Normal position |
| 40–59 | Marginal signal | Half position or skip |
| < 40 | No signal | Skip |

### Dynamic vs Fixed Thresholds
- **Fixed (simple)**: Always use 60 as minimum → consistent, predictable
- **Dynamic (regime-adaptive)**: BULL regime = lower threshold (50); BEAR regime = higher threshold (75)
- Recommendation: Start with fixed, add regime adaptation after validating base strategy

---

## 4. Rank-Based Selection

### Top-N vs Score Threshold
- **Top-N approach**: Always select N stocks regardless of score level → maintains position count
- **Score threshold**: Only trade when score > X → position count varies with market conditions
- **Hybrid**: Top-N from stocks scoring > minimum threshold

### Optimal Concurrent Positions Per AI
Based on diversification research and Korean market characteristics:
- **Minimum diversification**: 3-5 concurrent positions
- **Maximum (capital constraint)**: Limited by capital per position (100k KRW test mode → 1-3 positions practical)
- **Correlation management**: No more than 2 positions in same sector simultaneously
- **For 4-AI system**: Each AI holds 2-4 positions → total portfolio 8-16 concurrent positions

### Same-Stock Multiple AI Problem
From CLAUDE.md architecture: Multiple AIs can hold same stock simultaneously — this is allowed by design. Risk: Concentration in single stock across 4 AIs. Recommendation: Track cross-AI position overlap; flag if > 2 AIs hold same stock simultaneously.

---

## 5. Entry Timing Within Trading Day

### Korean Market Options
| Timing | Method | Pros | Cons |
|--------|--------|------|------|
| Open (시가) | Market-on-open order | Captures overnight gap | High spread, unpredictable |
| 10:00–11:00 | Post-open stabilization | More stable price | May miss morning momentum |
| Close (종가) | Market-on-close | Best liquidity, low spread | Signal already 1 day old |
| T+1 Open | Next day open | Conservative, no urgency | Larger slippage from signal |

### Best Practice for EOD Swing System
- **Signal computed**: T+0 after market close (using EOD data)
- **Entry**: T+1 open or T+1 first 30 minutes
- **Rationale**: T+1 entry allows for overnight information absorption, reduces gap risk
- **Slippage estimate**: 0.1-0.3% for KOSPI large-cap; 0.3-0.8% for KOSDAQ mid-cap

---

## 6. Position Sizing

### ATR-Based (Recommended for Korean Swing)
```python
def compute_position_size(capital: float, atr: float, price: float,
                           risk_pct: float = 0.02) -> int:
    # Risk 2% of capital per trade
    risk_amount = capital * risk_pct
    # Stop distance = 2× ATR
    stop_distance = 2.0 * atr
    # Shares = risk_amount / stop_distance
    shares = risk_amount / stop_distance
    # Adjust to whole shares
    return max(1, int(shares))
```

### Kelly Criterion (Theoretical Ceiling)
- Full Kelly = W - (1-W)/R where W=win rate, R=reward/risk ratio
- Practical: Use 25-50% of full Kelly (Half-Kelly or Quarter-Kelly)
- For swing trading with 55% win rate and 2:1 RR: Full Kelly ≈ 27.5% → Half Kelly ≈ 13.75% per trade

### Korean Market Special Considerations
- **30% price limit**: Stocks cannot move more than 30% in either direction per day
- **Implication for stops**: ATR-based stops rarely hit the 30% limit; but be aware of gap risk at open
- **Low-price stocks**: For stocks < 5,000 KRW, tick size is 5 KRW → stop precision limited

---

## 7. Exit Strategy Design

### Multi-Layer Exit Framework
```
Exit Priority Order:
1. Hard stop loss (ATR-based) — ALWAYS active from entry
2. Profit target (optional, fixed RR) — set at 2× or 3× risk
3. Trailing stop — activated after price moves 1× risk in profit
4. Time stop — exit if price < entry after N days (typically 5-7 days)
5. Signal reversal — exit if entry signal reverses (MA cross, RSI extreme)
```

### ATR-Based Stop Distances
| Market Condition | Stop Distance | Rationale |
|-----------------|--------------|-----------|
| BULL trending | 2.0× ATR | Normal volatility buffer |
| SIDEWAYS | 1.5× ATR | Tighter — less room for error |
| HIGH_VOL | 2.5-3.0× ATR | Wider — avoid noise stops |
| BEAR | 1.5× ATR + extra vigilance | Quick exit if wrong |

### Time Stop (Underrated Tool)
- Research shows: Time-based exits often outperform complex trailing stops
- Korean swing optimal: **7-day time stop** (exit if no profit after 7 trading days)
- Rationale: Swing trade thesis (momentum, pullback) should resolve in 5-10 days
- Implementation: Track entry_date; on day 7, exit at next close if unrealized P&L < 0

### Profit Target Evidence
- 2:1 RR minimum for positive EV at 40% win rate
- 3:1 RR needed for sustained profitability at 35% win rate
- Korean community consensus: 5-10% profit target for 5-7 day swing

---

## 8. Multi-Position Management

### Signal Priority Rules
When multiple signals appear simultaneously:
1. Higher composite score wins (rank by score)
2. Subject to: sector concentration limit (max 2 stocks/sector)
3. Subject to: total portfolio exposure limit (max 80% capital deployed)
4. Time of signal matters: Earlier signal gets priority if capital constraint

### Same-Sector Risk
- Semiconductor stocks (삼성전자, SK하이닉스, 한미반도체): Highly correlated
- If 2+ stocks in same sector already held: Require score > 80 for new addition (vs normal 60)

---

## 9. Drawdown Control

### Individual Trade Level
- Hard stop: As computed by ATR method (exit immediately, no exceptions)
- Rule: Never move stop loss further away from entry (only closer)

### Portfolio Level
Current system thresholds (from CLAUDE.md):
- EmotionalAI: 5% drawdown → halt
- StatisticalAI: 10% drawdown → halt
- SwingAI: 8% drawdown → halt
- HunterAI: 6% drawdown → halt

### Research-Backed Adjustments
- Maximum acceptable portfolio drawdown: < 25% (industry standard)
- 1-2% risk per trade → 10 consecutive losses = 10-20% drawdown
- Recommendation: Reduce position size by 50% after 3 consecutive losses (swing recovery mode)

---

## 10. Slippage and Market Impact

### Korean Market Slippage Estimates
| Market Cap Category | Daily Volume | Estimated Slippage |
|--------------------|-------------|-------------------|
| KOSPI Large (> 5조 시총) | > 500억/day | 0.05–0.15% |
| KOSPI Mid (1조-5조) | 50억-500억/day | 0.15–0.35% |
| KOSPI Small (< 1조) | < 50억/day | 0.35–0.80% |
| KOSDAQ Mid-cap | 10억-100억/day | 0.30–0.70% |

### Current System: 5 bps Slippage
The current pipeline uses 5 bps (0.05%) slippage in ExecutionSimulator. This is appropriate for KOSPI large-caps but may be optimistic for:
- KOSDAQ stocks with < 30억/day volume
- Small-cap stocks with tight bid-ask spreads
- Fast-moving markets (VKOSPI > 25)

### Recommendation
Use tiered slippage by market cap / liquidity:
- > 100억/day volume: 5 bps
- 30-100억/day: 10-15 bps
- < 30억/day: 20-30 bps

---

## 11. Backtesting Methodology

### Walk-Forward Testing (Standard)
From research:
- Develop on period 1 → validate on period 2
- Develop on periods 1+2 → validate on period 3
- Continue until all data consumed
- **Window size**: 12 months in-sample / 3 months out-of-sample
- **Expanding vs rolling window**: Expanding preferred for regime diversity

### Korean Market Specific Periods
Use the 9 validation months from project standards:
- BEAR: 2023-10, 2024-01, 2024-11
- BULL: 2024-06, 2023-11, 2024-03
- SIDEWAYS: 2024-07, 2024-04, 2023-07

### Minimum Sample Size
- Per regime: Minimum 30 trades for statistical significance
- Overall strategy: 100+ trades before drawing conclusions
- Korean market full backtest: 3-5 years of data minimum (avoid 10+ year due to structural changes)

---

## 12. Performance Attribution

### Return Decomposition
```
Total Return = Market Beta Return + Regime Alpha + Signal Alpha + Luck

Market Beta Return = KOSPI return × portfolio beta
Regime Alpha = excess return from regime timing
Signal Alpha = excess return from individual stock selection
Luck = residual (noise)
```

### Benchmark Selection
- Primary: KOSPI (market return benchmark)
- Secondary: KOSPI 200 (for large-cap swing)
- Rolling Sharpe evaluation periods: 3-month rolling windows

---

## Sources Referenced
- [SwingScan Pro Composite Score — TradingView](https://www.tradingview.com/script/sqGA4nl0-SwingScan-Pro/)
- [ATR-Based Position Sizing — Medium](https://medium.com/@ildiveliu/risk-before-returns-position-sizing-frameworks-fixed-fractional-atr-based-kelly-lite-4513f770a82a)
- [Walk-Forward Analysis — Interactive Brokers](https://www.interactivebrokers.com/campus/ibkr-quant-news/the-future-of-backtesting-a-deep-dive-into-walk-forward-analysis/)
- [Kelly Criterion — Enlightened Stock Trading](https://enlightenedstocktrading.com/kelly-criterion/)
- [Swing Trading Exit Strategies — QuantifiedStrategies](https://www.quantifiedstrategies.com/trading-exit-strategies/)
- [Backtesting Slippage — LuxAlgo](https://www.luxalgo.com/blog/backtesting-limitations-slippage-and-liquidity-explained/)
