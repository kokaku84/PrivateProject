# SwingAI BEAR Regime Strategy Research
**Date:** 2026-05-18  
**Purpose:** Web research to improve SwingAI performance in BEAR regime (currently only +1.6% vs BULL +54.7%, SIDEWAYS +23%)  
**Method:** Web search — academic papers, practitioner literature, quantitative strategy guides (2023-2025)

---

## 1. Mean Reversion vs Momentum in Bear Markets

### Key Empirical Findings

- **Bear markets favor mean reversion over momentum.** Academic research (ScienceDirect 2023, regime-switching model) confirms: momentum returns following a bear market are **insignificant for all 10 stock markets studied**, and average return is **negative**.
- **Mean reversion thrives in bear markets** due to short-squeeze rallies and oversold bounces.
- Momentum works well in bull markets; the two effects have a strong **negative correlation (~-35%)**.
- A momentum-mean reversion regime-switching strategy fell 12.3% in 2022 but recovered +21.8% in 2023 — validating that **regime detection is the critical skill**.

### Implication for SwingAI BEAR
- Current SwingAI uses 정배열 (MA20>MA60>MA120) — this is a **momentum/trend-following** setup.
- In BEAR, trend-following alignment rarely forms on the long side → very few signals → +1.6% is explained.
- **Solution direction: Add a BEAR-specific mean-reversion overlay** (oversold bounce) alongside or instead of strict 정배열 requirement.

---

## 2. BEAR Market Swing Trading Setups (Validated)

### Setup A: Oversold Bounce (Mean Reversion)
**Most reliable in BEAR regime for long-side swings.**

- **Entry condition:**
  - RSI(14) < 30 (standard oversold); in deep BEAR, use RSI < 20 for more reliable bottoms
  - Price at or below lower Bollinger Band (2σ)
  - ADX < 25 (weak trend = sideways/exhausted downtrend, not accelerating)
  - Volume spike: last 1-3 candles volume > 1.8× 20-bar SMA (exhaustion/capitulation signal)
- **Confirmation:** RSI starts turning up (hook from oversold), bullish reversal candle (hammer, doji, engulfing)
- **Exit:** RSI crosses 50 (mean) or hits upper BB — typically 5-8 trading days
- **Source:** QuantifiedStrategies RSI strategy, FMZ RSI+BB quantitative strategy, Luxalgo

### Setup B: Relative Strength Leader (Bear Rally Leader)
**Already partially implemented as BEAR_LEADER in SwingAI — confirm and refine.**

- In BEAR, stocks that hold up while index falls = future outperformers in any relief rally
- **Entry filter:** Stock's 20-day return > index 20-day return by +3% or more while index is in downtrend
- **ADX:** 20-30 range acceptable (modest trend strength, not requiring strong uptrend)
- Avoid stocks with recent gap-downs > 5% — these are falling knives, not leaders
- **Source:** Swing trading relative strength strategy (multiple practitioner sources)

### Setup C: Dead Cat Bounce SHORT Filter (Failure Mode Avoidance)
**This is the most important BEAR trap to avoid — misidentifying DCB as genuine reversal.**

- **Dead Cat Bounce characteristics:**
  - Volume is WEAK during the bounce (below average)
  - RSI recovers to 45-55 then stalls (rejected at neutral, not reaching overbought)
  - Price fails to break through MA20 or key resistance
  - Bounce < 5% from recent low with no follow-through
- **How to distinguish genuine reversal:**
  - Volume on bounce day > 2× 20-day average (genuine buying interest)
  - RSI breaks above 50 and holds (momentum confirmation)
  - Price closes above MA20 (structural change)
- **Source:** Multiple dead-cat-bounce analysis sources (Britannica Money, TradeZero, Capital.com)

---

## 3. Korean Market Specific Factors

### Defensive Sectors in BEAR (Korea)
- Korean KOSPI is **highly concentrated in semiconductors and cyclicals** (Samsung, SK Hynix, POSCO, Hyundai)
- This concentration means BEAR regime hits the entire market, not just cyclicals
- **Historically defensive in Korean BEAR:**
  - **Healthcare/Pharmaceuticals:** Aging population demand inelastic; outperformed in prior bear markets
  - **Consumer Staples (음식료, 생활용품):** Inelastic demand (food, household)
  - **Utilities:** Rate-sensitive but defensive in recession
  - **Gold/金 related ETFs or stocks:** Safe-haven in Korean context
- **2025 outperformers (structural bear signal):** Defense stocks, nuclear power (Doosan Enerbility +320%), K-beauty — these are not traditional defensive but reflect Korea-specific geopolitics

### Inverse ETF Timing (114800 KODEX Inverse 1×)
- 114800 is the **1× inverse** (allowed per system rules; 2× inverse 252670 is prohibited)
- **Critical finding:** 99.9% of Korean retail inverse ETF investors are in the red (May 2026 data)
- **Negative compounding** effect: even when directional call is correct, extended holding destroys returns
- **Conclusion:** Inverse ETF (114800) suitable only as **short-duration hedge** (1-3 days), not 5-10 day swing hold
- **Timing signal:** Enter inverse only when KOSPI RSI(14) > 70 AND declining breadth (not for oversold bounces)

---

## 4. Key Indicator Parameters for BEAR vs BULL

| Indicator | BULL setting | BEAR setting | Rationale |
|-----------|-------------|-------------|-----------|
| RSI overbought | 70 | 60 | BEAR rallies exhaust earlier |
| RSI oversold | 30 | 20 | Deeper capitulation needed for reliable bounce |
| ADX trend threshold | 25 (uptrend required) | 20-25 (modest OK) | Strong uptrend rarely forms in BEAR |
| Volume spike filter | 1.5× SMA20 | 1.8-2.0× SMA20 | Higher bar needed to confirm capitulation vs. continuation |
| MA alignment | MA20>MA60>MA120 (strict) | MA20>MA60 (relaxed) OR mean-reversion mode | 정배열 too rare in BEAR |
| Bollinger Band | Mid-band entry | Lower band entry | Mean reversion requires more extreme entry |
| Hold period | 5-10 days | 3-7 days | BEAR bounces are shorter; don't overstay |

---

## 5. Common BEAR Trading Failure Modes

1. **Catching the falling knife:** Entering on first oversold signal during accelerating downtrend (ADX > 30 and rising = trend still strong → skip)
2. **Momentum strategy in BEAR:** Using 정배열 + MACD trending setup — signals are rare and often false breakouts
3. **Holding too long:** BEAR bounces average 3-7 days; 10-day holds in BEAR often give back gains
4. **Low-volume bounce entry:** Volume confirms conviction; weak volume bounce = dead cat bounce trap
5. **Ignoring broader index direction:** Individual stock oversold bounce against a still-declining KOSPI often fails → require index stabilization check (KOSPI RSI > 35 before entering individual oversold bounces)

---

## 6. Proposed SwingAI BEAR Regime Parameter Adjustments (Research-Based Hypotheses)

> **Note: These are research-based hypotheses for backtesting only. No code changes should be made without validation across all BEAR regime test months (2023-10, 2024-01, 2024-11).**

### Hypothesis 1: Relax MA Alignment to 2-MA (MA20>MA60 only)
- Rationale: In BEAR, MA120 is almost always above price; requiring 3-MA alignment produces near-zero signals
- Backtest target: Signal frequency increase without EV reduction

### Hypothesis 2: Add RSI Oversold Bounce Branch
- Entry: RSI(14) < 30 AND price < lower BB AND ADX < 25 AND volume > 1.8× SMA20
- Exit: RSI > 50 OR 5 trading days (whichever first)
- Parallel to existing 정배열 branch (not replacing it)

### Hypothesis 3: Volume-Confirmed Capitulation Entry
- Require: Last 3-day volume average > 2.0× 20-day SMA (capitulation signal)
- Then enter on first green close
- Historical evidence: Capitulation + reversal candle = higher win rate in bear markets

### Hypothesis 4: Shorten BEAR Hold Target
- BEAR regime: Target 5-day exit (not 10-day swing)
- Use tighter trailing stop (5% instead of 8%)
- Rationale: Bear rallies are shorter; 8% drawdown threshold may be too loose

---

## 7. Sources

- [Regime-switching model: momentum and mean reversion (ScienceDirect 2023)](https://www.sciencedirect.com/science/article/pii/S0264999323000494)
- [Mean-Reversion and Momentum Regime Switching – Price Action Lab 2024](https://www.priceactionlab.com/Blog/2024/01/mean-reversion-and-momentum-regime-switching/)
- [RSI Trading Strategy backtest – QuantifiedStrategies](https://www.quantifiedstrategies.com/rsi-trading-strategy/)
- [RSI & ADX Trading Strategy backtest – QuantifiedStrategies](https://www.quantifiedstrategies.com/rsi-adx-trading-strategy/)
- [RSI and Bollinger Bands Oversold Bounce Quantitative Strategy – FMZ](https://www.fmz.com/lang/en/strategy/502332)
- [RSI Overbought Oversold Explained – Luxalgo](https://www.luxalgo.com/blog/rsi-overbought-and-oversold-signals-explained/)
- [ADX and Volume Dynamic Trend Tracking – Medium/Sword Red](https://medium.com/@redsword_23261/adx-average-directional-index-and-volume-dynamic-trend-tracking-strategy-9612d4acfd86)
- [Dead Cat Bounce: Short Seller's Guide – TradeZero](https://tradezero.com/en-us/blog/the-dead-cat-bounce-a-short-seller-s-guide-to-fading-strength)
- [Dead Cat Bounce – Britannica Money](https://www.britannica.com/money/dead-cat-bounce)
- [Bear Market Call, Inverse ETF underperformance – Seoul Economic Daily](https://en.sedaily.com/finance/2026/04/05/bear-market-call-was-right-but-inverse-etf-investors-saw)
- [99.9% of Korean Inverse ETF Investors in Red – Seoul Economic Daily](https://en.sedaily.com/finance/2026/03/20/999-percent-of-korean-retail-investors-in-leveraged-inverse)
- [Catching a Falling Knife with Technical Analysis – TradingCentral](https://www.tradingcentral.com/market-updates/catching-a-falling-knife-how-to-use-technical-analysis-to-time-a-bear-market-entry)
- [Best Stocks for Bear Market – Kiplinger](https://www.kiplinger.com/investing/stocks/stocks-to-buy/604692/best-stocks-for-bear-market)
- [Korean Stock Market Outlook 2025 – Bitget](https://www.bitget.com/wiki/korean-stock-market-outlook-2025)
- [KOSPI 2026 Outlook – Korea Times](https://www.koreatimes.co.kr/opinion/20251216/looking-ahead-at-2026-stock-market)
