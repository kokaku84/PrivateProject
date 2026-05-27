# Korean Swing Trading Technical Signals — Deep Analysis

## Source: WebSearch research compilation (May 2026)

---

## 1. Moving Average Systems

### Korean Market Standard MAs
Korean retail and institutional traders predominantly use:
- **5일선 (5-day MA)**: Short-term momentum, intraday to 2-day swing reference
- **20일선 (20-day MA)**: THE primary swing trading MA — Korean institutional standard. "단기" (short-term) boundary
- **60일선 (60-day MA)**: Secondary swing MA — "중기" (medium-term) boundary. Golden/Dead cross with 20-day is the most-watched signal
- **120일선 (120-day MA)**: Long-term boundary, above/below determines macro regime
- **200일선 (200-day MA)**: Less used by Korean traders than US traders, but growing in institutional use

### Why 20/60 Specifically?
- Korean HTS platforms (영웅문, MTS, MPOP) default to 5/20/60/120 display
- 20일 = ~1 trading month → corresponds to earnings/disclosure cycle
- 60일 = ~1 trading quarter → fundamental review cycle
- 20/60 golden cross has historically signaled 30-60 day uptrend initiation in KOSPI

### Golden Cross Parameters
| Cross Pair | Significance | Typical Swing Hold |
|------------|-------------|-------------------|
| 5MA × 20MA | Short-term momentum entry | 2-5 days |
| 20MA × 60MA | Medium-term trend confirmation | 7-20 days |
| 60MA × 120MA | Long-term trend (not swing) | Macro signal |

### EMA vs SMA: Korean Market Preference
- Korean retail traders predominantly use SMA (단순이동평균)
- Institutional quants increasingly prefer EMA for faster response
- For swing trading: EMA(8), EMA(21) gaining popularity (aligned with 8/21 EMA stack methodology)
- Practical recommendation: SMA(20)/SMA(60) for KOSPI/KOSDAQ alignment with mainstream market participants

### Weekly MA Significance
- Weekly MA(10) = 50-day MA approximately → strong support/resistance
- Weekly MA(20) = 100-day MA → major trend boundary
- Stocks above weekly MA(20) = tradeable for swing; below = avoid long positions

---

## 2. RSI Configurations

### Standard Parameters
- **Default**: RSI(14) — most widely used
- **Korean market variant**: RSI(9) or RSI(6) used by aggressive swing/day traders
- **Swing trading**: RSI(14) on daily chart remains standard

### RSI Levels for Korean Market
| Signal | RSI Level | Action |
|--------|-----------|--------|
| Oversold (swing buy candidate) | < 30 | Look for bounce setup |
| Strong oversold (high probability) | < 20 | Higher conviction long |
| Neutral | 40-60 | No clear signal |
| Overbought (take profit) | > 70 | Reduce/exit long |
| Strong overbought | > 80 | Avoid new longs |

### RSI Divergence
- **Regular bullish divergence**: Price makes lower low, RSI makes higher low → reversal signal
- **Hidden bullish divergence** (more valuable for swing): Price makes higher low, RSI makes lower low → trend continuation signal on pullbacks
  - Entry: When RSI rebounds from lower low and crosses 50
  - Stop: Below recent swing low
  - Target: Previous swing high

### RSI Centerline (50) Crossover
- RSI crossing above 50 = momentum turning bullish → swing entry trigger
- RSI crossing below 50 = momentum turning bearish → exit/stop signal

### RSI-Based Regime Classification
- RSI sustained 50-70 range = bull momentum regime
- RSI repeatedly failing at 50 = bear regime
- RSI oscillating 30-70 = sideways regime (range trading opportunities)

---

## 3. MACD for Swing Entries

### Standard Parameters: 12/26/9
Used by most Korean retail platforms as default. Valid for daily swing trading.

### Korean Market Variants
- **Fast MACD**: 5/13/5 — used by active swing traders for earlier signals
- **Standard**: 12/26/9 — most reliable, less noise

### Signal Priority
1. **Histogram turning positive** (from negative) = earliest signal
2. **Signal line cross** (MACD line crosses signal line) = confirmed entry
3. **Zero line cross** = strongest but late confirmation

### MACD + Price Pattern Rules
- Buy: MACD histogram turns from negative to positive while price is above 20MA
- Avoid: Zero line cross when price is below 60MA (late signal in declining trend)
- Best setup: MACD divergence (price makes lower low, MACD makes higher low) + price at support

---

## 4. Bollinger Bands

### Standard Parameters for Korean Market
- **Period**: 20 (same as 20일 MA)
- **Standard Deviation**: 2.0
- This is the universal Korean HTS platform default

### Trading Rules
| Signal | Setup |
|--------|-------|
| Lower band touch + bullish candle | Oversold bounce entry |
| Upper band touch + volume decline | Overbought exit signal |
| %B < 0.05 | Strong oversold — high probability bounce |
| %B > 0.95 | Strong overbought — take profit |

### Bandwidth Squeeze (변동성 수축)
- Bandwidth = (Upper - Lower) / Middle
- **Squeeze definition**: Current bandwidth < 6-month minimum bandwidth
- Squeeze followed by breakout = high momentum directional move
- Direction of breakout determined by: price action, volume, RSI direction
- Average squeeze duration in Korean stocks: 3-8 trading days before breakout

### Keltner Channel Combination (TTM Squeeze)
- BB inside KC = squeeze active (low volatility)
- BB outside KC = expansion (enter in breakout direction)
- Most reliable for KOSPI large-caps; less reliable for speculative KOSDAQ stocks

---

## 5. Stochastic Oscillator

### Parameters for Swing Trading
- **Standard**: %K(14), %D(3), smoothing(3) → "slow stochastic"
- **Aggressive swing**: %K(5), %D(3) for faster signals
- **Conservative**: %K(21), %D(7) for lower noise

### Entry Signals
- %K crosses above %D while both < 20 → buy signal
- %K crosses below %D while both > 80 → sell/exit signal
- Korean market: 80/20 thresholds are standard (not 70/30)

### Stochastic + Swing Regime
- In SIDEWAYS markets: Stochastic crossovers at extreme levels are highly reliable
- In BULL markets: Oversold < 20 provides excellent pullback entries
- In BEAR markets: Avoid buying stochastic oversold signals (stocks stay oversold)

---

## 6. ADX/DMI Regime Classification

### ADX Thresholds (Standard)
| ADX Value | Market Condition | Swing Strategy |
|-----------|-----------------|----------------|
| 0-15 | No trend / choppy | Avoid trending strategies |
| 15-25 | Weak/emerging trend | Use with caution |
| 25-40 | Strong trend | Trend-following entries |
| 40-50 | Very strong trend | Reduce position size (late) |
| >50 | Extreme trend | Exit/take profits |

### DMI Interpretation
- +DI > -DI: Bulls control → long bias
- -DI > +DI: Bears control → short/cash bias
- DMI crossover (with ADX rising) = trend initiation signal

### Korean Market Application
- Use KOSPI ADX as market-wide regime indicator
- Individual stock ADX > 25 required for breakout entry
- Stock ADX < 15 = range trading candidate (Bollinger/Stochastic strategies)

---

## 7. Volume Indicators

### OBV (On Balance Volume)
- Rising OBV with rising price = healthy uptrend
- Rising OBV with falling price = **bullish divergence** → accumulation signal
- Best for: Identifying institutional accumulation before breakout
- Parameter: None (cumulative)

### MFI (Money Flow Index)
- Combines volume + price (RSI with volume weighting)
- Overbought: > 80, Oversold: < 20
- Period: Default 14, Korean traders often use 9
- More reliable than RSI for Korean stocks with high retail volume participation

### Chaikin Money Flow (CMF)
- Default period: 20-21 days
- Positive CMF (> 0) = net buying pressure
- CMF > +0.25 = strong institutional accumulation
- CMF < -0.25 = strong distribution → exit long positions

### RVOL (Relative Volume)
- Formula: Today's volume / Average volume (10-20 day)
- Threshold for breakout confirmation: RVOL ≥ 1.5× (150% of average)
- Threshold for strong momentum: RVOL ≥ 2.0×
- Korean HTS: 영웅문 shows volume ratio indicator built-in

---

## 8. Korean-Specific Price Patterns

### 눌림목 (Pullback) Trading
- Stock breaks out, pulls back to MA (typically 5MA or 20MA)
- Entry: First touch of 20MA after breakout, with holding volume declining
- Stop: Below the pullback low
- Target: Previous high × 1.3-2.0

### 돌파 (Breakout) Trading
- Price breaks above well-defined resistance with high volume
- Volume requirement: ≥ 1.5× 20-day average volume on breakout candle
- False breakout filter: Price must CLOSE above resistance (not just intraday)
- Retest entry: Wait for 1-2 day pullback to former resistance (now support)

### 박스권 (Range Trading)
- Identified: Min 3 touches of support AND 3 touches of resistance
- Buy at support + RSI < 40 + volume declining
- Sell at resistance + RSI > 60 + volume declining
- Stop: 2% below support level

### Pattern Success Rates (General Equity Research)
| Pattern | Success Rate | Notes |
|---------|-------------|-------|
| Flag/Pennant | 83% | Highest reliability |
| Triangle | 72% | Volume confirmation critical |
| Rectangle (박스권) | 68% | Best in SIDEWAYS regime |
| Cup and Handle | 65% | Requires high RVOL on breakout |

---

## 9. Candlestick Patterns (Korean Market)

### High-Value Patterns
- **Bullish engulfing** at MA support + volume surge = strong buy signal
- **Hammer** with long lower wick at support = reversal candidate
- **Morning star** (3-candle) at oversold RSI = high conviction entry
- **Harami** (inside bar) after sharp decline = consolidation/reversal warning

### Low-Value / False Signal Patterns
- Single doji without volume context = low reliability
- Evening star in strong bull trend = often false reversal
- Piercing pattern without RVOL ≥ 1.5× = weak signal

---

## 10. Multi-Timeframe Analysis

### Recommended Framework for Korean Swing Trading
| Timeframe | Purpose | Decision Level |
|-----------|---------|---------------|
| Weekly | Market regime, major trend | Go/No-Go |
| Daily | Entry signal, pattern | Primary entry |
| 60-minute | Entry timing refinement | Exact entry price |

### Alignment Rules
- **Minimum**: Weekly trend direction + Daily pattern alignment
- **Preferred**: Weekly + Daily + 60-min all aligned
- **Best trades**: All 3 timeframes pointing same direction + 수급 (institutional flow) support

### Weight Assignment
- Weekly: 40% weight (macro direction)
- Daily: 40% weight (pattern quality)
- 60-min: 20% weight (entry precision)

---

## Sources Referenced
- [KOSDAQ Technical Analysis — Investing.com](https://www.investing.com/indices/kosdaq-technical)
- [Swing Trading Strategies — LiteFinance](https://www.litefinance.org/blog/for-beginners/trading-strategies/swing-trading-strategies/)
- [Bollinger Band Guide — XS.com](https://www.xs.com/ko/blog/%EB%B3%BC%EB%A6%B0%EC%A0%80%EB%B0%B4%EB%93%9C/)
- [Korean Stock Trading Journal — JournalPlus](https://journalplus.co/markets/korean-stock-market-journal/)
- [ADX Indicator — StockCharts ChartSchool](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-directional-index-adx)
- [Hidden RSI Divergence — eLearnMarkets](https://blog.elearnmarkets.com/hidden-rsi-divergence-for-swing-trading/)
- [Bollinger Band Squeeze — StockCharts](https://chartschool.stockcharts.com/table-of-contents/trading-strategies-and-models/trading-strategies/bollinger-band-squeeze)
