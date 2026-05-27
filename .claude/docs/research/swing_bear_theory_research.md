# SwingAI BEAR Market Strategy Research
**Date:** 2026-05-18  
**Purpose:** Theory-based improvements to increase SwingAI BEAR fire rate without overfitting  
**Current issue:** 3-MA alignment (MA20>MA60>MA120) rarely satisfied in BEAR regime → only 1-2 trades/month

---

## 1. MA Alignment: 2-MA vs 3-MA in BEAR Markets

### Theory Basis
- The 3-MA full-stack requirement (MA20>MA60>MA120) demands a mature, sustained uptrend spanning ~120 trading days. In a BEAR regime, this virtually never occurs because the market has dragged long-period MAs below price for most stocks.
- The 5/20/60 MA combination literature (aminext.blog) explicitly states "Bullish Alignment" requires all three simultaneously — this is appropriate for BULL/SIDEWAYS but creates near-zero fire rate in BEAR.
- Practitioner research (Kevin Davey, kjtradingsystems.medium.com) on regime-filtered trend following shows that the 200-bar lookback is optimal for **regime detection** (keeping you out of BEAR), but within a regime, shorter alignment periods are used for **entry confirmation**.
- The quantmonitor.net regime study distinguishes: during Down regimes, the recommended posture is **either** no trading (capital preservation) **or** relaxed entry with tighter stops. Full 3-MA is a bull-only posture.

### Recommendation: 2-MA relaxation for BEAR
**Theory-supported:** In BEAR regime, relax to MA20 > MA60 only (remove MA120 requirement).

**Rationale:**
- MA120 (~6 months of price history) reflects whether the stock has been in an uptrend for the past 6 months. In a BEAR month, this is almost always false.
- MA20 > MA60 (short-intermediate alignment) is sufficient to confirm a local sub-trend exists against the broader market downtrend — a standard 2-MA crossover signal used widely for intermediate-term swing entries (Britannica Money, TrendSpider).
- The 50-day MA (≈ MA60) is described as "the most respected filter by swing traders and institutions" — when price holds above it, temporary declines often become entries (Bulls on Wall Street, 2025).

**Caution:** 2-MA relaxation will produce more signals but also more false breakouts (BEAR = high noise). Must be gated with:
- ADX ≥ 25 on the entry candidate (confirmed local uptrend, not just noise)
- Sector filter: defensive/low-beta sectors only (see Section 4)

---

## 2. MACD in BEAR Markets

### Academic Evidence
- arxiv.org (2206.12282, Comparative MACD study, US indices 2015–2021): Standalone MACD (12,26,9) win rate < 50%. Performance improves significantly when combined with MFI or RSI.
- WSP Publishing (CSI 300, 2015–2025): MACD golden cross + RSI rebound from ≤30 outperforms standalone MACD across bull, bear, and sideways. The key insight: **MACD alone lags too much in bear; it needs an oversold-RSI gate.**
- ACM 2024 study: Machine learning + MACD reduces bear-market losses by dynamically adjusting parameters per regime.

### Recommendation: Histogram direction, not crossover
**Theory-supported:** In BEAR, use MACD **histogram slope** (rising for ≥2 bars) rather than signal-line crossover.

**Rationale:**
- MACD crossover in BEAR tends to lag by 3-5 days (price has already moved). Histogram direction is a leading signal of momentum shift.
- MACD "proves most effective in wide-swinging trading markets" (quantitative research consensus). BEAR months often have this characteristic.
- This is NOT parameter tuning — it is a regime-adaptive interpretation of the same 12,26,9 MACD already in use.

**Caution:** Histogram-slope is noisier than crossover. Requires ADX ≥ 25 gate to avoid false signals in choppy BEAR.

---

## 3. Hold Period in BEAR Markets

### Theory Basis
- ADX literature (Fidelity, Capital.com, Tradeciety): Standard ADX 14-period with 25-threshold is calibrated for **5-14 day swing holds**. Below 25 = no trend = mean reversion dominates = hold > 5 days is risky.
- Regime trading research (quantmonitor.net, pollinatetrading.com): In bear/down regimes, mean reversion speed is faster — sub-trends that appear in BEAR are typically shorter-lived (3-5 days vs 7-10 days in BULL).
- Practical finding from Bear Market Trading Strategies (trade-ideas.com, 2024): In BEAR, "tightening take-profit points captures profits before the potential market downturn resumes." This implies shorter holds with tighter targets, not extended 5-10 day holds.
- The KOSPI / Korean market characteristic: high-beta, cyclical-heavy market. Sub-trend reversions in BEAR tend to be abrupt (Matthews Asia, 2024).

### Recommendation: Shorten hold to 3-5 days in BEAR
**Theory-supported:** BEAR entry → target exit in 3-5 days, not 7-10 days.

**Specific parameter:**
- Max hold: 5 days (vs current 7-10 days for BULL/SIDEWAYS)
- Take-profit at +3% to +4% (tighter than BULL targets)
- Stop at -2.5% (tighter, since BEAR reversals are violent)

**Caution:** Tighter hold means more frequent rebalancing and higher transaction cost sensitivity. At 0.3% round-trip cost (Korean brokerage), a 3-day +3% trade is still profitable (~+2.4% net). Viable.

---

## 4. Defensive Sector Filter in BEAR

### Theory Basis
- Empirical: Consumer staples, healthcare, utilities are "largely insensitive to economic cycles" (Investing.com Academy, GQG Partners 2025). In Korean market equivalents: 음식료 (food & beverage), 의약품 (pharma/biotech), 전기가스 (utilities).
- J.P. Morgan 2025 defensive playbook: Defensive sectors outperformed cyclicals by 8-15% during 2022-2023 BEAR. Some defensive names maintained local uptrends (MA20 > MA60) even when broad index was in BEAR.
- Korean market note (Matthews Asia): KOSPI is dominated by high-beta cyclicals (semiconductors, autos, chemicals). This makes defensive sub-sectors (pharma, food) relatively more stable in BEAR — they are the candidates for 2-MA local uptrend entries.
- StockCharts 2025: "Defensive sectors surge as Hindenburg Omen flashes" — confirms defensive stocks often continue local uptrends even when broad market signals BEAR.
- Low-beta definition operationally: Beta < 0.8 vs KOSPI (Nasdaq, Investing.com). Korean defensive equivalents: 의약품 (KRX sector code), 음식료, 전기가스, 보험.

### Recommendation: Sector gate for 2-MA relaxation
**Theory-supported:** Apply the relaxed 2-MA condition ONLY to defensive/low-beta sectors in BEAR.

**Specific filter:**
- In BEAR regime: allow entry only if stock sector is in [의약품, 음식료, 전기가스, 화장품, 보험] (Korean defensive equivalents)
- OR: require stock beta < 0.8 vs KOSPI 60-day rolling
- Do NOT apply 2-MA relaxation to semiconductors, autos, chemicals, steel in BEAR (these are high-beta and will produce false breakouts)

**Caution:** Korean pharma/biotech (의약품) has high idiosyncratic volatility despite low market beta. Clinical trial news = sudden reversal. Need stock-level volatility check: daily ATR < 3% of price for entry eligibility.

---

## 5. Summary: Moderate Theory-Grounded Modifications

| Modification | Theory Basis | Parameter | Risk |
|---|---|---|---|
| 2-MA alignment in BEAR | MA120 requirement is bull-only; MA20>MA60 is standard intermediate-term entry filter | Remove MA120 gate when regime=BEAR | More false signals → must pair with ADX≥25 |
| MACD histogram slope vs crossover in BEAR | MACD crossover lags 3-5 days in bear; histogram is leading | Require MACD histogram rising ≥2 bars | Noisier → pair with RSI not oversold (<70) |
| Shorten hold to 3-5 days in BEAR | Bear sub-trends are short-lived; mean reversion faster | Max hold = 5 days; TP = +3-4%; SL = -2.5% | Higher turnover, must check transaction cost |
| Defensive sector gate | Defensive stocks maintain local uptrends in BEAR | Allow 2-MA relaxation only for [의약품, 음식료, 전기가스, 보험] | Pharma idiosyncratic risk → add ATR < 3% gate |

### Expected Impact on Fire Rate
- Current BEAR: ~1-2 trades/month (3-MA required, almost never met)
- With 2-MA + sector gate: estimated 4-8 trades/month in BEAR months (based on proportion of defensive-sector stocks that maintain MA20>MA60 even in BEAR)
- This is NOT a guarantee of profitability — must validate on 3 BEAR regime months per CLAUDE.md backtest rules (2023-10, 2024-01, 2024-11)

### What is NOT Recommended
- Removing ADX requirement in BEAR (would produce pure noise trades)
- Applying 2-MA relaxation to all sectors (cyclicals in BEAR = high risk of fast reversals)
- Extending MACD parameters (12,26,9 → larger periods) in BEAR (insufficient data support, overfitting risk)
- Targeting same 7-10 day hold as BULL/SIDEWAYS in BEAR (BEAR sub-trends don't sustain that long in KOSPI)

---

## Sources
- [MACD Comparative Study - arxiv.org (2206.12282)](https://arxiv.org/abs/2206.12282)
- [MACD + RSI Trend-Momentum Synergy - WSP Publishing 2025](https://www.wsp-publishing.com/en/article/doi/10.47297/wspdecWSP2515-797318.20250909/)
- [Bear Market Trading Strategy 2025 - Bulls on Wall Street](https://www.bullsonwallstreet.com/post/bear-market-trading-strategy---how-im-navigating-the-2025-sell-off)
- [Market Regime Trading Strategies - Pollinate Trading](https://www.pollinatetrading.com/blog/market-regime-trading-strategies)
- [Regime Filtered Trend Strategy - QuantMonitor](https://quantmonitor.net/how-to-identify-market-regimes-and-filter-strategies-by-trend-and-volatility/)
- [Bull and Bear Regime Trading - Kevin Davey / KJ Trading](https://kjtradingsystems.medium.com/bull-and-bear-regime-trading-how-to-algo-trade-with-trends-and-not-get-run-over-by-them-b1c39bf2dec)
- [5/20/60 MA Combination Analysis - AmiNext](https://www.aminext.blog/en/post/moving-average-combinations-5-20-60-analysis)
- [ADX Trend Strength - Fidelity](https://www.fidelity.com/viewpoints/active-investor/average-directional-index-ADX)
- [ADX for Swing Trading - Capital.com](https://capital.com/en-int/learn/technical-analysis/average-directional-index)
- [Defensive Playbook - J.P. Morgan 2025](https://www.jpmorgan.com/insights/markets-and-economy/top-market-takeaways/tmt-the-defensive-playbook-isnt-your-average-inflation-roadmap)
- [5 Bear Market Day Trading Strategies - Trade Ideas 2024](https://www.trade-ideas.com/2024/05/16/5-day-trading-strategies-for-bear-markets/)
- [Low-Beta Defensive Stocks - Nasdaq 2025](https://www.nasdaq.com/articles/4-low-beta-defensive-stocks-buy-consumer-confidence-plummets)
- [Defensive Sectors Signal - StockCharts](https://articles.stockcharts.com/article/utilities-staples-health-care-are-defensive-sectors-signaling-market-trouble/)
- [Korea Market Analysis - Matthews Asia](https://www.matthewsasia.com/insights/all-insights/whats-driving-south-korea/)
