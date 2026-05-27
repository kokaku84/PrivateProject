# Sideways Market Swing Strategies — Deep Analysis

## Source: WebSearch research compilation (May 2026)

---

## 1. Mean Reversion Fundamentals

### Why Stocks Mean-Revert in Ranging Markets
- In trending markets: momentum dominates, new information continuously arrives
- In ranging/sideways markets: no new persistent information → price oscillates around equilibrium
- Korean academic evidence: "Portfolios based on individual stock momentum strategies exhibit a REVERSAL effect" — reversal effects are dominant overall in Korean market (1983-2023 study)
- The Korean BOXPI period (2012-2016): KOSPI stuck in narrow range → reversal (mean-reversion) strategies outperformed momentum

### Identifying Mean-Reversion Candidates vs Downtrend
**Mean-Reversion candidate characteristics:**
- Stock price within established range (min 3 tests of support + 3 tests of resistance)
- Volume declining at extremes (low conviction moves)
- RSI oscillating between 30-70 (not persistently low = downtrend signal)
- Stock above MA120 (long-term uptrend intact)
- KOSPI index itself in sideways (ADX < 20)

**Downtrend masquerading as range:**
- MA20 < MA60 (bearish alignment)
- Each "bounce" fails at lower high
- Foreign/institutional net selling consistently
- RSI unable to reach 60+ on bounces

---

## 2. Support and Resistance Identification

### Priority Order for Korean Market
1. **Previous significant high/low** (most reliable)
2. **Volume Profile POC (Point of Control)**: Price level where most volume traded historically
3. **Round number psychological levels**: 10,000 / 50,000 / 100,000 KRW levels are watched
4. **MA levels**: 20일선, 60일선 act as dynamic support/resistance
5. **Pivot points** (week/month): Less commonly used by Korean retail

### Volume Profile Application
- High Volume Node (HVN): Strong support — many traders bought here; will defend their positions
- Low Volume Node (LVN): Price passes through quickly — weak support/resistance
- POC (Point of Control): Strongest support/resistance level

### Practical Range Identification
```python
def identify_range(prices: pd.Series, lookback: int = 60) -> tuple:
    """Identify trading range over lookback period"""
    rolling_high = prices.rolling(20).max()
    rolling_low = prices.rolling(20).min()
    
    # Range if current high/low similar to 60-day high/low
    range_high = prices[-lookback:].max()
    range_low = prices[-lookback:].min()
    range_width = (range_high - range_low) / range_low
    
    # Valid range: width 5-20%, otherwise too narrow or too wide
    is_valid_range = 0.05 <= range_width <= 0.20
    return range_high, range_low, is_valid_range
```

---

## 3. Bollinger Band Trading in Sideways Markets

### Core Setup
- Standard parameters: MA(20), 2.0 standard deviations
- **Buy signal**: Price touches lower band + RSI < 40 + volume declining (no panic selling)
- **Sell signal**: Price touches upper band + RSI > 60 + volume declining
- **Stop**: 2% below lower band for longs; 2% above upper band for shorts

### %B Indicator
- %B = (Price - Lower Band) / (Upper Band - Lower Band)
- %B < 0.05: Extreme oversold → buy
- %B > 0.95: Extreme overbought → sell
- %B crossing 0.50 (from below): Midline cross → momentum building

### Bandwidth Requirements
- Bandwidth = (Upper - Lower) / Middle × 100
- **Minimum bandwidth for range trading**: 3-5% (bands must be wide enough for oscillation)
- **Too narrow** (< 2%): Squeeze condition → breakout imminent, avoid range trading
- **Too wide** (> 15%): Extreme volatility → system not in stable range

### Band Width Squeeze → Breakout Signal
- When bands contract to 6-month minimum width: Squeeze active
- Following squeeze: Expect directional breakout
- Cannot predict direction from squeeze alone — use momentum indicators for direction
- Korean stocks: Average squeeze duration 3-8 days before breakout

---

## 4. RSI Extremes in Sideways Markets

### RSI Calibration for Sideways vs Downtrend
Critical distinction:
```
RSI < 30 in SIDEWAYS RANGE:
- Price near established support
- Volume declining (not heavy selling)
- Stock above MA120 (long-term intact)
- Action: BUY with tight stop

RSI < 30 in DOWNTREND:
- No clear support level
- Volume elevated or stock below MA60
- MA20 < MA60 (bearish alignment)
- Action: AVOID — stocks can stay oversold for weeks
```

### Optimal RSI Levels for Sideways Buy
- Korean market sideways: RSI(14) < 35 for buy candidates (not strictly 30)
- Higher conviction: RSI < 30 + bullish divergence (price lower low, RSI higher low)
- Best setup: RSI recovering from < 30, crossing 40 upward = momentum confirming

### RSI Mean Reversion Timing
- Average time from RSI < 30 to RSI > 50 in sideways Korean stocks: 5-12 trading days
- This aligns with optimal 5-10 day swing holding period
- Exit when RSI reaches 60-70 (upper range equilibrium)

---

## 5. Statistical Approaches for Range Trading

### VWAP Deviation Strategy
- Z-score from 20-day VWAP: (Price - VWAP_20) / VWAP_20_StdDev
- Z-score < -2.0: Strong oversold → mean reversion entry
- Z-score > +2.0: Strong overbought → exit/reverse

### Moving Average Z-Score
```python
def compute_ma_zscore(prices: pd.Series, window: int = 20) -> pd.Series:
    ma = prices.rolling(window).mean()
    std = prices.rolling(window).std()
    zscore = (prices - ma) / std
    return zscore

# Entry: zscore < -1.5 (oversold relative to recent MA)
# Exit: zscore > 0 (returned to mean) or > +1.5 (overbought)
```

### Reversion Timing (Korean Market)
- Z-score < -2.0: 70-75% probability of positive 5-day return in sideways regime
- Z-score < -1.5: 60-65% probability of positive 5-day return
- These probabilities drop significantly in bear regime (mean-reversion fails)

---

## 6. Volume Analysis for Range Trading

### Volume Pattern at Range Extremes
- **Buy setup**: Price at support + DECLINING volume = sellers exhausted
- **False support**: Price at support + RISING volume = distribution/breakdown risk
- **Sell setup**: Price at resistance + DECLINING volume = buyers exhausted
- **Breakout signal**: Price breaks resistance + SURGING volume (RVOL > 1.5×) = exit range strategy

### OBV in Sideways Markets
- OBV rising while price at support = accumulation → buy
- OBV falling while price at resistance = distribution → sell
- OBV flat/oscillating = true sideways → range strategies work

---

## 7. Finding Momentum Stocks Within Sideways Index

### Relative Strength Filtering (Critical Insight)
Even when KOSPI is flat/sideways, individual stocks can trend:
- **Relative Strength formula**: Stock_Return_20d - KOSPI_Return_20d
- RS > 5%: Stock significantly outperforming → individual momentum exists
- RS < -5%: Stock underperforming → avoid or short

### Sector Rotation Within Range Market
When KOSPI is sideways:
- Some sectors still trend: Identify leading sector with highest RS
- Within leading sector: Find stock with highest score (technical + 수급)
- This "best stock in best sector" approach works even in flat overall market

### Filtering Criteria for Sideways Environment
```
Universe filter for SIDEWAYS regime:
1. KOSPI ADX < 20 (confirm sideways index)
2. Individual stock ADX > 25 (stock has own trend despite flat index)
3. Stock RS vs KOSPI > 3% over 20 days (relative outperformer)
4. 외국인 or 기관 net buying (smart money accumulating)
5. Price above stock's own MA60 (individual uptrend)
```

---

## 8. Korean-Specific Sideways Strategies

### 눌림목 매매 (Pullback Trading Within Range)
Most popular Korean strategy for sideways markets:
1. Stock in short-term uptrend (above MA20) but overall market is flat
2. Stock pulls back to MA20 or previous breakout level
3. Entry: First day RSI stops falling + volume declining
4. Stop: 2% below MA20
5. Target: Previous high (range resistance)

### 박스권 매매 (Box Trading)
Pure range trading:
1. Identify box: 3+ touches each of support AND resistance
2. Box width must be ≥ 5% (minimum profit opportunity)
3. Buy: Price touches support ± 0.5% + RSI < 40
4. Sell: Price touches resistance ± 0.5% + RSI > 60
5. Stop: 2% breach of support (box breakdown)

### BOXPI Historical Context
The KOSPI was nicknamed "BOXPI" during 2012-2016 when it traded in a narrow range while global markets expanded. KOSPI 2022-2024 saw similar box behavior (2200-2900 range). Key lessons:
- Box trading works but requires patience
- Individual stock momentum within box market is more profitable than index-level box trading
- "박스권 돌파" (box breakout) when it finally occurs = strongest signal

---

## 9. Risk Management in Sideways Markets

### Why Position Sizing Differs from Trending Markets
- In ranging markets: Win rate is higher (60-70%) but profit per trade is smaller (3-7%)
- Smaller targets mean smaller RR ratios (1:1 to 1.5:1 vs 2:1-3:1 in trends)
- Higher frequency of trades to compensate for smaller per-trade profit
- Correlation between range-trade positions is lower (can hold more simultaneously)

### Optimal Position Sizing for Range Trading
- Reduce position size by 20-30% vs trending market (smaller profit targets = smaller sizing)
- Or: Keep same size but accept 1:1 RR (stop = target distance)
- Maximum positions in sideways: Can hold more (lower correlation) vs trending (high correlation)

### Position Correlation in Sideways
- During SIDEWAYS regime: Individual stock correlations are LOWER
- Stocks move more independently → diversification benefit is higher
- Hold 4-6 range-trade positions simultaneously for better portfolio-level Sharpe

---

## 10. When to Abandon Range Trading

### Breakout Detection
**Genuine breakout signals:**
- Price closes > resistance × 1.01 (1% above resistance, not just touching)
- Volume on breakout candle: RVOL ≥ 1.5× (must have volume)
- 수급: Foreign or institutional net buying on breakout day
- ADX starts rising from < 20 (new trend developing)

**False breakout signals:**
- Volume weak (RVOL < 1.2×) on breakout
- Price returns inside range within 2 days (close back below former resistance)
- RSI already > 70 at breakout (overbought, no room to run)

### Time-Based Exit for Stagnant Positions
- Range trade not moving after 7 days: Exit at market
- Rationale: If mean-reversion thesis is correct, should resolve in < 10 days
- Opportunity cost: Capital can be deployed elsewhere

### Stop Loss Placement for Range Trades
```
Long entry at support:
- Hard stop: 2% below support (below the range)
- If price closes below support: Exit next open (confirmation)

Short entry at resistance:
- Hard stop: 2% above resistance
- If price closes above resistance: Exit next open
```

---

## 11. Korean Market SIDEWAYS Periods (2020-2025)

### Notable Sideways Episodes
| Period | KOSPI Range | Duration | Notes |
|--------|------------|----------|-------|
| Sep-Nov 2020 | 2,350-2,550 | 3 months | Pre-vaccine range |
| Jul-Oct 2021 | 3,000-3,300 | 4 months | Post-bubble consolidation |
| Jan-Jun 2022 | 2,500-2,900 | 6 months | Rising rate uncertainty |
| 2022 Q3-Q4 | 2,150-2,450 | 6 months | Bear range (downward bias) |
| 2023 Q3-Q4 | 2,400-2,600 | 4 months | Pre-AI rally consolidation |
| Jul-Dec 2024 | 2,300-2,700 | 6 months | Pre-2025 bull run |

### What Worked in 2022-2024 SIDEWAYS Periods
- Individual stock relative strength momentum (ignore index, find RS leaders)
- 눌림목 on sector rotation leaders (battery, defense, nuclear)
- Bollinger band lower-touch with 수급 support
- RSI < 35 + 외국인 순매수 = high-probability bounce setups

---

## Sources Referenced
- [Korean Momentum/Reversal Study — Tandfonline 2024](https://www.tandfonline.com/doi/full/10.1080/10293523.2024.2448054)
- [BOXPI — ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1049007822000574)
- [Bollinger Band Range Strategy — QuantifiedStrategies](https://www.quantifiedstrategies.com/bollinger-band-squeeze-strategy/)
- [Korean Stock Trading Journal — JournalPlus](https://journalplus.co/markets/korean-stock-market-journal/)
- [KOSPI 200 Trading Strategy — QuantifiedStrategies](https://www.quantifiedstrategies.com/korean-kospi-200-trading-strategy/)
- [Bollinger Band Squeeze Strategy — MindMathMoney](https://www.mindmathmoney.com/articles/the-bollinger-band-squeeze-trading-strategy-a-comprehensive-guide)
