# Korean KOSPI/KOSDAQ Swing Trading Techniques

## 1. Classic Entry Signals

### RSI Parameters
- Standard: 14-period RSI, overbought=70, oversold=30
- Korean swing context: overbought=60, oversold=40 (tighter bands due to high retail momentum)
- Aggressive 2025 setting: RSI 7-period for faster signals
- Divergence signals: RSI 7-period divergence is effective for short-term swing entries

### MACD Parameters
- Standard: 12-26-9
- Aggressive variant: 3-10-16 (faster for 3-5 day swings)
- Use zero-line crossover + signal line crossover confirmation

### Bollinger Bands
- Standard: 20-period, 2.0 SD
- Squeeze detection: BB width narrowing precedes breakout — critical for Korean theme stocks
- Upper/Lower band touch + RSI confirmation = high-probability swing entry

### ADX Usage
- ADX < 20: No meaningful trend, use mean reversion (BB/RSI bounce)
- ADX 20-25: Trend developing, watch for breakout
- ADX 25-40: Strong tradeable trend, use momentum entries
- ADX > 50: Trend exhaustion approaching, reduce size

### Multi-Indicator Confluence
- RSI + MACD + BB trio: 75-80%+ accuracy on confluence signals
- Single indicator accuracy: RSI alone 68-72%

## 2. Volume-Based Signals

### Volume Surge Patterns
- Volume spike: Key confirmation for Korean swing entries (validates momentum)
- OBV (On-Balance Volume): Track cumulative volume direction
- MFI (Money Flow Index): Combines price + volume; oversold <20, overbought >80
- Korean retail theme stocks: 20-30% single session moves driven by volume surges

### Korean Market Microstructure
- Individual investors: 55.7-70% of total KOSPI volume
- Foreign investors: Act as skilled arbitrageurs — their net buying is alpha signal
- Institutional investors: Less reliable signal than foreign flow in Korean market
- 14+ million active trading accounts — highest retail penetration globally

## 3. Trend / Regime Identification

### KOSPI Index Regime Detection
- Bull: KOSPI above 60-day MA, ADX > 25, upward slope
- Bear: KOSPI below 60-day MA, ADX > 25, downward slope
- Sideways: ADX < 20, KOSPI range-bound, BB width compressed
- High Volatility: 10-period ATR / 50-period ATR > 1.25

### Sector Indices for Context
- Use KOSPI sector indices (semiconductor, battery, finance) for sector regime
- Theme rotation (반도체→배터리→바이오→방산) creates sector-level bull/sideways/bear

## 4. Korean Market Characteristics (CRITICAL for Algo)

### Price Limits and Circuit Breakers
- **Daily price limit: ±30% from prior close** — once locked at limit, cannot exit until next session
- Circuit breakers: halt trading at ±8%, ±15%, ±20% KOSPI moves
- Sidecar: pauses program trading 5 minutes when KOSPI 200 futures move ±5% for 1 minute
- Volatility Interruption (VI): pauses single stock when it moves ±10% static or ±3% dynamic

### Settlement
- **T+2 settlement** — factor into position sizing and capital availability

### Market Hours
- Monday-Friday, no lunch break since 2000
- Regulated by FSC (Financial Services Commission) and FSS

## 5. Optimal Holding Periods

### Evidence-Based Holding Times
- Optimal swing: **3-10 trading days** for daily chart signals
- Daily timeframe: confirms momentum plays out over several days to two weeks
- Weekly chart: use for trend context, not entry timing
- 4-hour: fine-tune entry on daily-identified setups

### Multi-Timeframe Framework
- Weekly (bias) → Daily (entry signal) → 4H (precise entry timing)
- Success rate with Daily/4H/1H combination: ~68%, risk-reward ~1:2.1

## 6. Korean Quant Community Practices

### Key Signals Korean Quant Traders Use
- 수급 (Supply/Demand): Institutional + Foreign net buying = strongest signal
- 외국인 순매수 (Foreign net buy): High alpha signal, treated as "smart money"
- 기관 순매수 (Institutional net buy): Less reliable but used as confirmation
- 대차잔고 (Stock lending balance for short): High 대차잔고 = potential squeeze setup
- 공매도 잔고 (Short interest): Record 180T KRW short interest = contrarian opportunity

### KIS (Korea Investment Securities) Open API
- Provides BUY/SELL/HOLD signal pipeline via YAML strategy configs
- Supports backtesting integration
- Rate-limited to prevent market overload

## Sources
- [Best Indicators For Swing Trading 2025](https://cloudzy.com/blog/best-indicators-for-swing-trading/)
- [KOSPI Wikipedia](https://en.wikipedia.org/wiki/KOSPI)
- [Korean Stock Market Circuit Breakers](https://moneyweek.com/investments/emerging-markets/korean-shares-circuit-breaker)
- [KRX Data Marketplace](https://data.krx.co.kr)
- [Korean Stock Market Trading Journal](https://journalplus.co/markets/korean-stock-market-journal/)
- [Multi-Timeframe Analysis Guide](https://www.mindmathmoney.com/articles/multi-timeframe-analysis-trading-strategy-the-complete-guide-to-trading-multiple-timeframes)
