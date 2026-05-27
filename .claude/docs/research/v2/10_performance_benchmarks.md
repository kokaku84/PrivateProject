# Swing Trading Performance Benchmarks

## Source: WebSearch research compilation (May 2026)

---

## 1. Industry Standard Performance Metrics

### Win Rate Benchmarks
| Win Rate | Assessment | Context |
|----------|-----------|---------|
| < 40% | Poor (requires 3:1+ RR to be profitable) | Below average |
| 40-45% | Acceptable with 2:1+ RR | Common range |
| 45-55% | Good — industry standard swing | Professional target |
| 55-65% | Very good | Above average |
| > 65% | Exceptional or overfit | Scrutinize carefully |

**Key insight**: A 45% win rate with 2:1 RR is mathematically stronger than a 60% win rate with 1:1 RR.

Studies show swing trading (3-10 day holds) typical profile:
- Win rate: **45-55%**
- Risk-reward ratio: **1:2 to 1:3**
- Realistic expectancy: **+0.3R to +0.6R per trade**

### Profit Factor Benchmarks
| Profit Factor | Assessment |
|--------------|-----------|
| < 1.0 | Losing strategy |
| 1.0–1.2 | Breakeven (after costs → losing) |
| 1.2–1.5 | Tradeable edge (minimum for live trading) |
| 1.5–2.0 | Good edge |
| 2.0–3.0 | Excellent edge |
| > 3.0 | Exceptional or overfit — verify carefully |

**Swing trading minimum**: Profit factor ≥ 1.3 after transaction costs.

### Maximum Drawdown (MDD)
| MDD | Assessment |
|-----|-----------|
| < 10% | Conservative — possibly underperforming |
| 10-20% | Good balance of risk/return |
| 20-25% | Acceptable for active strategies |
| 25-35% | High — requires strong returns to justify |
| > 35% | Dangerous — most traders cannot endure psychologically |

Industry standard for swing strategies: **MDD < 25%**

### Sharpe Ratio Targets
| Sharpe | Assessment |
|--------|-----------|
| < 0.5 | Poor |
| 0.5–1.0 | Acceptable |
| 1.0–1.5 | Good |
| 1.5–2.0 | Very good |
| > 2.0 | Excellent (rare in practice) |

From research:
- Regime-aware LightGBM (2025): Sharpe = **0.938**
- XGBoost comparison: Sharpe = 0.795
- Professional swing trading target: Sharpe > 1.0

---

## 2. Korean Equity Swing Benchmarks

### Korean Retail Trader Performance
From 2024-2025 data:
- "Seven in ten Korean retail investors profit in 2024" — but this was exceptional BULL year (+76% KOSPI in 2025)
- Normal year: Majority of retail traders underperform KOSPI index
- Systematic swing strategies with proper risk management: Should target 15-25% annual return

### Korean Quant Fund Performance (Public Data)
Limited public data, but:
- Korean pension fund (NPS): Target 7-9% annual return (conservative)
- Korean hedge funds: Typically target 10-15% with < 10% MDD
- Retail systematic swing (well-designed): 15-25% annual realistic target

### BOXPI vs Swing Returns
- During KOSPI SIDEWAYS periods (BOXPI): Buy-and-hold returns near 0%
- Well-designed swing strategy in SIDEWAYS: Should still generate 5-12% annually
- Swing alpha = returns above KOSPI benchmark

---

## 3. Expected Value (EV) Per Trade

### EV Formula
```
EV = (Win Rate × Avg Win) - (Loss Rate × Avg Loss)
EV% = (WR × Avg_Win%) - ((1-WR) × Avg_Loss%)
```

### Target EV by Regime
| Regime | Target EV per Trade | Notes |
|--------|--------------------|-|
| BULL | +0.5% to +1.5% | Strong momentum |
| SIDEWAYS | +0.3% to +0.8% | Smaller moves |
| BEAR | +0.0% to +0.5% | Defensive — preserve capital |

### Minimum EV for Worthwhile Strategy
- Transaction costs (Korea): 0.19% round-trip (tax + fees)
- Break-even EV: > 0.19% per trade (just covers costs)
- Target minimum EV: > 0.40% per trade (2× costs = meaningful edge)
- Optimal: > 0.60% per trade for robust strategy

### Example Calculation
```
SwingAI target: 55% WR, 2:1 RR
Avg win: +6% (target)
Avg loss: -3% (stop)

EV = 0.55 × 6% - 0.45 × 3%
   = 3.3% - 1.35%
   = 1.95% per trade (before costs)
   = 1.95% - 0.19% = 1.76% per trade (net of Korean transaction costs)
```

---

## 4. Frequency vs Quality Tradeoff

### Research Finding: Quality Over Quantity
"Backtests showed many complex exits don't consistently outperform simpler exits based on time constraints" — simplicity often improves robustness.

For swing trading specifically:
- 20 high-quality trades (EV > 1%) > 100 marginal trades (EV < 0.3%)
- Higher EV per trade → lower frequency required to achieve return target
- Fewer trades → less exposed to transaction costs

### Optimal Trade Frequency for Korean Swing
| AI Style | Target Frequency | Rationale |
|----------|-----------------|-----------|
| SwingAI | 4-8 trades/month | Patient, quality over quantity |
| EmotionalAI | 8-15 trades/month | More active, sentiment-driven |
| StatisticalAI | 4-6 trades/month | Statistical significance required |
| HunterAI | 15-25 trades/month | High-frequency momentum |

### Statistical Significance Requirements
- Minimum trades to validate strategy edge: **30 trades** (minimum, weak validation)
- Recommended: **100+ trades** for robust conclusion
- For regime-specific validation (e.g., BEAR-only performance): **20+ trades in that regime**
- Walk-forward minimum: **50 out-of-sample trades** before trusting

---

## 5. Attribution Analysis

### Return Decomposition Framework
```
Total Return Attribution:
├── Market Beta Component: portfolio_beta × KOSPI_return
│   ├── If portfolio is 100% long → market beta ≈ 1.0
│   └── Market beta return = free (KOSPI benchmark provides this)
│
├── Regime Timing Alpha: excess return from being in/out of market at right time
│   └── Measured by: Returns during BULL regime entry vs BEAR regime avoidance
│
├── Stock Selection Alpha: excess return vs KOSPI from individual stock picks
│   └── Measured by: Avg (stock return - KOSPI return) for held positions
│
└── Residual (Luck/Noise): unexplained variation
```

### Benchmark Selection
- **Primary benchmark**: KOSPI Composite Index (^KS11)
- **For large-cap focus**: KOSPI 200
- **For growth stock focus**: KOSDAQ Composite
- **Risk-adjusted benchmark**: Cash rate + Sharpe-based hurdle

### Rolling Performance Evaluation
```python
def rolling_sharpe(returns: pd.Series, window: int = 63,  # 63 trading days = 3 months
                   risk_free: float = 0.03) -> pd.Series:
    """Rolling 3-month Sharpe ratio"""
    excess = returns - risk_free / 252
    return (excess.rolling(window).mean() / 
            returns.rolling(window).std() * np.sqrt(252))
```

---

## 6. Strategy Comparison Framework

### Fair Comparison Requirements
1. **Same time period** (avoid regime-specific bias)
2. **Same universe** (same stock selection pool)
3. **Same transaction costs** (Korean: 0.19% round-trip)
4. **Same initial capital** per AI
5. **Walk-forward OOS** (not in-sample)

### Out-of-Sample vs In-Sample Ratio
Research guidance:
- Reserve 30% of data as out-of-sample test
- In-sample/out-of-sample performance ratio: Acceptable if OOS ≥ 60% of IS
- Warning: If OOS performance < 50% of IS → likely overfit

### Walk-Forward Efficiency Metric
```
WFE = (OOS Sharpe / IS Sharpe)
WFE > 0.7: Strategy is robust
WFE 0.5-0.7: Marginal
WFE < 0.5: Overfit
```

---

## 7. Live Trading vs Backtest Performance Gap

### Typical Inflation Factors
From systematic trading research:
- Backtest Sharpe is typically 1.5-2× actual live Sharpe
- Backtest returns typically 20-40% higher than live trading
- Main causes:
  1. **Slippage underestimation**: Backtests assume unrealistically good fills
  2. **Lookahead bias**: Inadvertent use of future data in signals
  3. **Survivorship bias**: Testing only stocks that survived (no delisted stocks)
  4. **Optimization bias**: Parameters fit to historical data

### Implementation Shortfall Estimation for Korean Market
```
Expected backtest → live degradation:
- KOSPI large-cap: 10-20% performance reduction
- KOSDAQ mid-cap: 20-35% performance reduction
- Small-cap: 30-50% performance reduction

Adjustment rule:
If backtest Sharpe = 1.5, expect live Sharpe = 0.9-1.2 (KOSPI large-cap)
```

### Accounting for Market Impact
```
Realistic slippage by stock category (Korean market):
- Daily volume > 100억 KRW: 5-10 bps (0.05-0.10%)
- Daily volume 30-100억 KRW: 10-20 bps
- Daily volume < 30억 KRW: 20-50 bps

Current system: 5 bps = optimistic for many KOSDAQ stocks
Recommended adjustment: Use 10-15 bps as default slippage
```

---

## Current System Performance Context (from MEMORY.md)

### StatAI ML Meta-labeling Achievement
- AUC: **0.6741** (strong edge confirmed, above 0.65 threshold)
- ML threshold: **thr=0.40** adopted
- Total result: **+1,714,688 KRW** (as of 2026-05-11)
- Assessment: AUC > 0.65 → "Strong edge" category per research benchmarks

### SwingAI Current Status
- 8% drawdown threshold (from CLAUDE.md)
- P3 conditional relaxation: Rejected (from MEMORY.md P2/P3 results)
- Awaiting reconstruction based on this research

### EV Reporting Standard (from MEMORY.md)
- **EV basis**: realized_pnl based original capital / final amount / actual return rate
- **Not**: SUM of % returns per trade
- This is the correct approach — dollar-weighted, not trade-count-weighted

---

## Sources Referenced
- [Swing Trading Success Rate — VectorVest](https://www.vectorvest.com/blog/swing-trading/swing-trading-success-rate/)
- [Win Rate vs Profit Factor — BacktestBase](https://www.backtestbase.com/education/win-rate-vs-profit-factor)
- [Profit Factor Benchmarks — JournalPlus](https://journalplus.co/metrics/win-loss-ratio/)
- [Is Swing Trading Profitable — GoatFundedTrader](https://www.goatfundedtrader.com/blog/is-swing-trading-profitable)
- [Regime-Aware LightGBM Sharpe — MDPI](https://www.mdpi.com/2079-9292/15/6/1334)
- [Korean Retail 7/10 Profitable 2024 — Seoul Economic Daily](https://en.sedaily.com/article?id=02100311.20251219122027001)
- [Backtesting Slippage — LuxAlgo](https://www.luxalgo.com/blog/backtesting-limitations-slippage-and-liquidity-explained/)
- [Walk-Forward Analysis — Interactive Brokers](https://www.interactivebrokers.com/campus/ibkr-quant-news/the-future-of-backtesting-a-deep-dive-into-walk-forward-analysis/)
