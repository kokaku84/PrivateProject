# Automated Trading System Architecture for Swing Trading

## 1. Multi-Timeframe Analysis

### Timeframe Hierarchy
- **Bias timeframe** (trend direction): Weekly or Daily
- **Entry timeframe** (signal confirmation): 4H or Daily
- **Execution timeframe** (precise timing): 1H or 4H
- Rule: Only trade in direction confirmed by higher timeframe

### Signal Combination Framework
- Weekly: identifies major trend direction and key S/R levels
- Daily: generates primary swing entry signal
- 4H: filters false breakouts, refines entry timing
- 1H: for session-overlap entry precision

### Top-Down Methodology
1. Weekly chart → determine broader market direction
2. Daily chart → check if momentum supports higher-TF trend
3. 4H/1H → time precise entries and exits

## 2. Market Regime Detection Algorithms

### ADX-Based Regime Classification
- ADX < 20 → SIDEWAYS (ranging market, use mean reversion)
- ADX 20-25 → TRANSITIONAL (trend developing)
- ADX 25-40 → TREND (momentum following)
- ADX > 50 → EXHAUSTION (reduce size, watch for reversal)

### Volatility-Based Regime
- Short-term ATR / Long-term ATR ratio:
  - 10-period ATR / 50-period ATR > 1.25 → HIGH VOLATILITY
  - 10-period ATR / 50-period ATR < 0.75 → LOW VOLATILITY (compression)
  - Between 0.75-1.25 → NORMAL

### Combined 6-Regime Model
- 3 directions (Bull/Bear/Sideways) × 2 volatility states (High/Low) = 6 regimes
- Each regime warrants different strategy and position sizing

### Price-MA Based Regime
- BULL: Price > 60-day MA, MA sloping up, ADX > 25
- BEAR: Price < 60-day MA, MA sloping down, ADX > 25
- SIDEWAYS: Price oscillating around MA, ADX < 20

## 3. Score-Based Signal Ranking

### Composite Score Architecture
- Assign normalized score (0-100) to each indicator signal
- Weighted sum: momentum (30%) + volume (25%) + trend (25%) + volatility (20%)
- Rank all universe stocks by composite score
- Trade top N stocks by score (typically top 5-10%)

### Key Score Components
- Momentum: RSI position, MACD cross, price vs MA
- Volume: volume ratio vs 20-day avg, OBV slope, MFI
- Trend: ADX value, +DI vs -DI, slope of 20-day MA
- Volatility: BB width, ATR percentile, NR7/squeeze condition

## 4. Position Sizing Algorithms

### Kelly Criterion
- Formula: Kelly% = W - [(1-W) / R]
  - W = win rate
  - R = win/loss ratio
- Full Kelly is too volatile; use fractional Kelly in practice

### Fractional Kelly (Recommended)
- Half Kelly (50%): reduces volatility significantly
- Quarter Kelly (25%): for uncertain strategies or high-correlation portfolios
- Most professional systems use 25-50% of full Kelly

### Volatility-Adjusted Sizing
- VIX-Rank based scaling: increase size in low-vol, decrease in high-vol
- ATR-based: position size = risk_per_trade / (ATR × multiplier)
- Dynamic formula: position_size = (capital × risk_pct) / (entry - stop_loss)

### Fixed Fractional (Simple & Robust)
- Risk exactly X% of capital per trade (typically 1-2%)
- position_size = (capital × 0.01) / stop_loss_distance
- Most robust for live trading; avoids Kelly estimation errors

## 5. Stop-Loss and Take-Profit Optimization

### Stop-Loss Approaches
- ATR-based: stop = entry - (2.0 × ATR_14)
- Structure-based: stop below recent swing low / above swing high
- Volatility-percentile: wider stops in high-vol regimes

### Take-Profit Approaches
- Fixed R-multiple: TP = entry + (2R or 3R × stop_distance)
- Resistance-based: TP at next significant resistance level
- Trailing stop: trail at 1.5× ATR as trade moves in favor

### Risk-Reward Targets
- Minimum acceptable R:R = 1:1.5
- Target R:R for swing trades = 1:2 to 1:3
- Success rate with 1:2.1 R:R achievable at ~68% win rate

## 6. Mean Reversion vs Trend Following

### When to Use Mean Reversion
- ADX < 20 (sideways/ranging market)
- BB width compressed (low volatility)
- Price oscillating between clear support/resistance
- RSI reaching extremes without follow-through

### When to Use Trend Following
- ADX > 25 (strong trend confirmed)
- Price clearly above/below moving averages
- Volume confirming price direction
- Higher timeframe aligned

### Hybrid / Adaptive Approach
- Detect regime first (ADX + volatility)
- Apply mean reversion module when SIDEWAYS
- Apply momentum module when TRENDING
- Blend signals when TRANSITIONAL (reduce position size)

## 7. Backtesting Pitfalls

### Lookahead Bias
- Never use same-bar close to generate and execute signal
- Signal on close of bar N → execute at open of bar N+1
- Common error: using daily high/low in signal that executes at close

### Overfitting Prevention
- Test on multiple market regimes (BULL/BEAR/SIDEWAYS/HIGH_VOL)
- Out-of-sample validation mandatory before adoption
- Walk-forward optimization instead of single-period optimization
- Regime-specific overfitting: strategy tuned for one regime fails in others

### Regime-Specific Overfitting
- A strategy optimized for BULL months will fail in BEAR/SIDEWAYS
- Always validate against all 4 regimes before adopting parameter changes
- Korean market regime test months: see data/regime_test_months.md

## Sources
- [Market Regimes: Adaptation Is the Edge](https://medium.com/@ashimnandi07/market-regimes-adaptation-is-the-edge-b6c90504ca0f)
- [Hybrid AI-Driven Trading System (arXiv 2601.19504)](https://arxiv.org/html/2601.19504)
- [How to Identify Market Regimes - QuantMonitor](https://quantmonitor.net/how-to-identify-market-regimes-and-filter-strategies-by-trend-and-volatility/)
- [Kelly Criterion Wikipedia](https://en.wikipedia.org/wiki/Kelly_criterion)
- [18 Best Position Sizing Strategies](https://www.quantifiedstrategies.com/position-sizing-strategies/)
- [ADX Swing Trading - FasterCapital](https://fastercapital.com/content/Swing-Trading--Swing-Trading-Secrets-with-Wilder-s-DMI-and-ADX.html)
