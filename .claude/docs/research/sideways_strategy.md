# Sideways Market Trading Strategies (CRITICAL for SwingAI Reconstruction)

## 1. Identifying Sideways Markets

### Four-Signal Confirmation (Use ALL for high confidence)
1. **Flat price action**: Index / stock oscillating around moving average, no new highs/lows
2. **RSI neutral**: RSI stuck in 40-60 band, no sustained excursions
3. **Compressed Bollinger Bands**: BB width at multi-month low
4. **ADX < 20**: No meaningful trend present

### ADX Thresholds
- ADX < 20: Confirmed sideways / ranging market
- ADX 20-25: Borderline — reduce position size
- ADX > 25: Exit sideways mode, switch to trend-following

### Quantitative Detection
- BB width = (Upper BB - Lower BB) / Middle BB
- Sideways condition: BB width < 0.05 (5% of price) AND ADX < 20
- Confirmation: price range over last 20 days < 8% (KOSPI stocks typical sideways range)

## 2. Mean Reversion Strategies in Sideways Markets

### Bollinger Band + RSI Bounce (Core Setup)
- **Long entry**: Price touches or breaks BELOW lower BB AND RSI < 35
  - Korean adjustment: use RSI 35 (not 30) because Korean retail creates earlier bounces
- **Short entry**: Price touches or breaks ABOVE upper BB AND RSI > 65
  - Korean adjustment: use RSI 65 (not 70) for earlier exit signal
- **Exit**: Price returns to middle BB (20-period MA)
- Win rate in confirmed sideways: estimated 60-65%
- CRITICAL: Filter must confirm ADX < 20 before taking any signal

### RSI Extreme Bounce
- RSI < 30 in sideways market = high-probability long entry (2-5 day hold)
- RSI > 70 in sideways market = high-probability short/exit signal
- Combine with: price at support level, bullish candle confirmation

### Support/Resistance Bounce
- Map horizontal support (prior lows, round numbers, 60-day MA)
- Map horizontal resistance (prior highs, round numbers, 120-day MA)
- Entry: price reaches support + volume spike + bullish candle
- Exit: price approaches resistance (do not wait for resistance touch)

## 3. Range Trading Framework

### Range Identification
1. Find highest high and lowest low of last 20-40 days
2. Verify ADX < 20 (no trend)
3. Range boundary = (high + low) / 2 ± (high - low) / 2
4. Valid range: at least 2 touches on each boundary

### Entry Rules
- Long: within 10% of range bottom + RSI < 40 + bullish candle
- Short: within 10% of range top + RSI > 60 + bearish candle (Korean market: avoid shorting without 공매도 access)
- Position size: 50-70% of normal (sideways = lower conviction)

### Exit Rules
- Primary exit: middle of range (50% of range width = typical profit target)
- Stop-loss: beyond range boundary (breakout = range invalid)
- Time-based exit: if no movement after 5 trading days, close at market

### Range Breakout Detection (Exit Sideways Mode)
- Price breaks above/below range boundary with volume > 2× 20-day avg = breakout signal
- ADX crosses above 20 from below = trend beginning, switch to momentum mode
- Switch from mean reversion to trend following immediately on confirmation

## 4. Hybrid Approaches (Trend + Mean Reversion)

### Volatility-Based Blending
- LOW volatility (ATR percentile < 30%): emphasize mean reversion
- MEDIUM volatility (ATR percentile 30-70%): blend both signals
- HIGH volatility (ATR percentile > 70%): emphasize trend following

### Korean-Specific Hybrid
- Even in SIDEWAYS KOSPI, individual stocks can be in strong uptrend (sector divergence)
- Key insight: SIDEWAYS INDEX ≠ SIDEWAYS INDIVIDUAL STOCKS
- Approach: use index ADX to filter overall regime, but evaluate each stock independently
- Stock-level momentum can exist when index is flat → pursue individual momentum plays

### Regime-Within-Regime
- Sideways index + individual stock with ADX > 25 = valid trend-following play
- Sideways index + individual stock with ADX < 20 = mean reversion play
- Sideways index + high-volume theme stock = momentum play (theme catalyst overrides regime)

## 5. Stock Selection for Sideways Markets

### Individual Momentum vs Index Flatness
- CRITICAL INSIGHT: Best sideways market plays are stocks with INDIVIDUAL momentum that is DECOUPLED from the index
- Screen for: stocks making new 52-week highs while KOSPI is flat
- Screen for: stocks with foreign/institutional net buying while index is neutral
- Screen for: stocks in sector with positive catalyst (earnings beat, government policy, etc.)

### Quality Filters for Sideways Stock Selection
1. 거래대금 (trading value) > 50억 KRW/day (sufficient liquidity)
2. 수급: 외국인 or 기관 net buy in last 3-5 days
3. ADX at stock level > 25 (individual trend even in flat market)
4. Price above 20-day and 60-day MA (uptrend structure)
5. No major resistance within 5% of current price

### Sectors That Outperform in Sideways KOSPI
- Biotech (바이오): counter-cyclical, own catalyst-driven moves
- Defense (방산): geopolitical news driven, less correlated to KOSPI
- Consumer staples: defensive, stable in flat markets
- Dividend-rich stocks: support buying from yield-seeking investors

## 6. Entry Timing in Sideways Markets

### Avoiding False Breakouts
- Require 2 consecutive closes beyond BB boundary before entering mean reversion
- Volume confirmation: volume on breakout day > 1.5× 20-day avg = more likely real breakout (exit range trade)
- Volume on "false breakout": low volume = likely snap back (enter mean reversion)

### Optimal Entry Timing
- End-of-day entry (close-based signal) outperforms intraday entry in sideways
- Avoid entering on Monday open (weekly gap effects)
- Best entry window: Tuesday-Thursday, morning session (09:30-10:30 KST)

### Confirmation Candles
- Wait for first bullish candle after RSI/BB signal (do not anticipate)
- 양봉 (bullish candle) with close > open required for long entry
- Volume on confirmation candle > 20-day average = stronger signal

## 7. Specific Technical Setups with Highest Win Rates in Ranging Markets

### Setup 1: Bollinger Band Rebound (Win Rate ~62-65%)
- Conditions: ADX < 20, BB width compressed, price at lower BB, RSI < 35
- Entry: Close below lower BB day → buy next open
- Exit: Middle BB or RSI > 55
- Stop: 2% below entry (tight, because false breakdown = exit immediately)

### Setup 2: RSI Extreme in Support Zone (Win Rate ~60-65%)
- Conditions: ADX < 20, price at known support level, RSI < 30
- Entry: Bullish candle at support with volume confirmation
- Exit: RSI > 55 or price reaches mid-range
- Stop: Below support level

### Setup 3: Inside Bar at Support (Win Rate ~58-62%)
- Conditions: ADX < 20, price at support, inside bar (low > prior low, high < prior high)
- Entry: Break above inside bar high
- Exit: 3-5% gain target (range trade profit)
- Stop: Below inside bar low

### Setup 4: Volume Divergence Reversal (Win Rate ~60-68%)
- Conditions: ADX < 20, price making new low but volume declining (sellers exhausted)
- Entry: Next bullish candle after divergence
- Exit: Prior resistance or RSI > 60
- Stop: Below recent swing low

## 8. Korean Market Sideways Periods: What Works

### Historical KOSPI Sideways Periods
- 2024-07, 2024-04, 2023-07 (from project's regime_test_months.md)
- Characteristics: ADX typically 12-18, KOSPI range ~5-8% over 4-6 weeks

### What Works During KOSPI Sideways
1. Individual stock momentum plays (decoupled from index)
2. 눌림목 매수 (pullback buy) on stocks with 수급 support
3. Bollinger Band bounce + RSI with tight stops
4. Theme stocks with fresh catalysts (government policy, earnings)

### What FAILS During KOSPI Sideways
1. Pure KOSPI index momentum plays
2. Large position sizes (market can reverse quickly)
3. Holding more than 7-10 days without catalyst
4. High-correlation portfolio (sector concentration)

## Sources
- [Bollinger Bands Mean Reversion + RSI (TradingView)](https://www.tradingview.com/script/XRPeqEdA-Bollinger-Bands-Mean-Reversion-using-RSI-Krishna-Peri/)
- [Sideways Market Guide 2026](https://zipmex.com/blog/sideways-market/)
- [Sideways Market Trap: Chop vs True Trends](https://indicatorvault.com/sideways-market-trap/)
- [Bollinger Bands + RSI Strategy (Blackwell Global)](https://www.blackwellglobal.com/the-bollinger-bands-rsi-trading-strategy/)
- [Mean Reversion Trading Strategy (MetroTrade)](https://www.metrotrade.com/mean-reversion-trading-strategy/)
- [ADX Indicator Guide (Capital.com)](https://capital.com/en-int/learn/technical-analysis/average-directional-index)
