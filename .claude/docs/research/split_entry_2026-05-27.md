# Split Entry / Scaling-In / Pyramiding Research
**Date:** 2026-05-27  
**Source:** WebSearch (Gemini CLI unavailable — 429 quota exceeded)  
**Context:** 4-AI Korean stock trading system (EmotionalAI/StatisticalAI/SwingAI/HunterAI)

---

## 1. Main Scaling-In Methods

### A. Equal-Tranche Scaling-In
- Divide position into equal parts (e.g., 1/3 + 1/3 + 1/3) at predetermined price levels or time intervals
- Neutral method: not market-directional, reduces timing risk
- Higher average cost vs. single-entry in trending markets; lower max drawdown in reversals

### B. Pyramiding (Scale Up into Winners)
- Start with base position; add SMALLER tranches as price moves in favor
- Classic sizing: 1.0 / 0.5 / 0.25 (decreasing tranche size preserves original risk profile)
- Aligns with market momentum: academic evidence (1945–2008 data) shows long-winners/short-losers returned +16.5% annualized
- "Largest positions naturally end up in best trades, not worst"
- Best in trending/breakout conditions; poor in choppy/range-bound

### C. Inverse Pyramiding (Large First, Smaller Adds)
- Largest commitment earliest; each subsequent layer smaller
- Lower average cost benefit compared to standard pyramiding
- Risk: if initial entry is wrong, maximum exposure is immediately high

### D. Downward DCA (Cost Averaging Down)
- Add to losing positions as price falls to lower average cost
- Consensus: AVOID for trading (not investing). "Adding to a loser is a bet you are right and market is wrong — that bet has poor record"
- Only viable for fundamentally-sound, long-horizon positions (value investing, not momentum trading)
- Contradicts momentum evidence; KRX ±30% daily limit means losers can accelerate quickly

### E. Breakout Add-On
- Initial entry on signal; add when price + volume confirm breakout above resistance
- Volume confirmation critical: add only when volume ≥ 2-3× average on breakout candle
- Commonly used with intraday momentum strategies

---

## 2. KRX Market Suitability

### Transaction Cost Reality
- Securities Transaction Tax: **0.18%** on every SELL (since 2023 unified rate)
- KRX fee: 0.004%
- Round-trip friction: **~0.19%** before broker commission
- Break-even edge requirement for scalpers: **≥0.30% per trade**
- Split entry MULTIPLIES buy executions → MULTIPLIES sell executions → proportionally higher total tax burden
- **Critical implication:** Each additional tranche entry adds one more sell event (+0.184% tax). For 3-tranche entry, total sell taxes = 3 × 0.184% = 0.552% vs. 1 × 0.184% = 0.184% for single entry (Δ+0.368% drag per round-trip)

### Market Characteristics
- Retail investors dominate: 60–65% of daily volume (high sentiment-driven volatility)
- ±30% daily price limit: limits runaway losses BUT also caps breakout continuation
- High intraday volatility → equal-tranche or breakout add-on more suitable than DCA
- KRX 2025 fee reform: maker orders 0.00134%, taker orders 0.00182% (differentiated from Dec 2025)

---

## 3. AI-Specific Applicability

### HunterAI (Intraday volume breakout, 45m–EOD hold)
- **BEST FIT: Breakout Add-On** (2-tranche max)
  - Entry 1: Signal hit (volume ≥3×, price ≥+5%, RSI∈[60,85], 양봉) → 70% allocation
  - Entry 2: 15–30min later if price holds above breakout level + volume sustains → 30%
  - Rationale: Breakout momentum tends to persist intraday; confirmation reduces false entries
  - WARNING: 45min hold window is tight — adding too late risks entry at peak
  - Max 2-tranche; 3rd tranche not justified for 45min hold

### EmotionalAI (5-day sentiment-driven hold, Williams %R exit)
- **BEST FIT: Equal-Tranche (2-tranche)** or **Inverse Pyramiding**
  - Entry 1: Initial signal → 60–70% allocation
  - Entry 2: Day+1 or Day+2 if sentiment signal strengthens (e.g., positive flow score) → 30–40%
  - Rationale: 5-day hold gives time for second entry; sentiment can build over days
  - AVOID Downward DCA: emotional sentiment momentum stocks often continue falling
  - Williams %R exit already handles split exit — pairing with split entry adds complexity

### SwingAI (5–10 day swing, ATR-based, P13 regime-aware)
- **BEST FIT: Equal-Tranche (2-tranche with ATR gates)**
  - Entry 1: Signal hit → 50% allocation
  - Entry 2: +0.5×ATR favorable move confirmation → 50%
  - Rationale: ATR-based stops naturally accommodate multi-day entries; ATR gate prevents entering during volatile shakeouts
  - SIDEWAYS regime: be cautious — range-bound conditions punish pyramiding (confirmed by P106/P107 history)
  - BULL regime: pyramiding into confirmed breakouts viable

### StatisticalAI (1–5 day multi-factor, ML meta-labeling thr=0.40)
- **BEST FIT: Pyramiding (momentum confirmation)**
  - Entry 1: ML score ≥ 0.40 → 60% allocation
  - Entry 2: ML score ≥ 0.55 + price +1% confirm → 40%
  - Rationale: ML model provides continuous probability update; higher probability = add to position
  - Natural fit: if ML meta-label probability increases after entry, that IS a pyramid signal
  - Risk: ML model AUC=0.6741 — not high-confidence enough for aggressive pyramiding; keep 2-tranche max

---

## 4. Pros and Cons Summary

### Pros of Split Entry
- Reduces timing risk (price at exact entry matters less)
- Winners-add (pyramiding) allocates more capital to best-performing trades
- Enables confirmation before full commitment
- Reduces average cost (for equal-tranche in volatile markets)

### Cons of Split Entry (KRX-specific)
- **Transaction cost multiplication**: each tranche = separate sell event → +0.184% tax per tranche
- Execution complexity: requires tracking entry stages per position per AI
- For 45min holds (HunterAI), limited time window for second entry
- Can reduce total return in strong-trend entries (full position from start > partial)
- Regime cascading risk: split entries span multiple days → regime can change mid-position

### Academic Evidence
- Momentum effect (Jegadeesh & Titman, 1993 + updates): past winners continue winning
- 1945–2008 study: long top-10% winners / short bottom-10% losers → +16.5% annualized
- Consensus: Pyramiding (add to winners) > Averaging down (add to losers) for trading timeframes
- DCA beneficial only in long-horizon passive investing (Brennan, Li & Torous, UCLA Anderson)

---

## 5. Specific Entry Thresholds (Recommended)

| AI | 1st Entry | 2nd Entry Condition | 2nd Entry Size | Max Tranches |
|----|-----------|---------------------|----------------|-------------|
| HunterAI | Signal hit | 15–30min hold + volume sustain | 30% | 2 |
| EmotionalAI | Signal hit | Day+1 sentiment confirms | 30–40% | 2 |
| SwingAI | Signal hit | +0.5×ATR move + no regime change | 50% | 2 |
| StatisticalAI | ML ≥ 0.40 | ML ≥ 0.55 + price +1% | 40% | 2 |

**General Rules:**
- Never exceed 2 tranches for short-hold strategies (HunterAI)
- Never add to a position in loss territory (no downward DCA)
- 2nd entry must be triggered by POSITIVE confirmation, not time alone
- Tax cost of 2nd tranche must be weighed: +0.184% drag per additional tranche sell

---

## 6. Split Entry vs. Split Exit Comparison

| Dimension | Split Entry | Split Exit |
|-----------|-------------|------------|
| Purpose | Optimize average entry price / reduce timing risk | Lock in partial profits / let winners run |
| Tax impact | Each entry = future sell event (+0.184% per tranche) | Each exit = direct sell tax (+0.184% per tranche) |
| Complexity | Medium (entry gate conditions needed) | Lower (price/time rules simpler) |
| Momentum alignment | Pyramiding aligns with momentum | Split exit (scale out) also aligns — partial profit takes pressure off |
| Together? | YES — can be combined | Recommended: split exit already implemented (Williams %R for EmotionalAI) |
| Interaction risk | Split entry + split exit = 2× executions = 2× tax events | Must verify combined cost doesn't erode edge |

**Key Insight:** Split exit is generally easier to implement and has lower cost risk than split entry. If choosing one to implement first, **split exit (partial profit-taking)** is lower-complexity and lower-cost. Split entry adds value mainly for strategies with clear confirmation signals (HunterAI breakout, StatAI ML score upgrade).

---

## Implementation Difficulty Assessment

| Method | Complexity | Code Change Scope | Backtest Requirement |
|--------|-----------|-------------------|---------------------|
| Breakout add-on (HunterAI) | Medium | position_sizer.py + hunter.py | All 9 regime months |
| Equal-tranche (SwingAI/EmotionalAI) | Medium-High | pipeline.py stage tracking | All 9 regime months |
| ML-gated pyramid (StatAI) | High | ml_model integration + sizer | All 9 regime months |
| Downward DCA (any AI) | Low | NOT RECOMMENDED | — |

**Critical note:** Any split entry implementation requires:
1. Position state tracking across sessions (currently PortfolioLedger handles this — needs "stage" field)
2. Separate fill events in ExecutionSimulator
3. Full 9-month regime backtest (BEAR/BULL/SIDEWAYS) before adoption
4. Per-tranche cost accounting in realized_pnl

---

## Sources
- [Pyramiding in Trading — JustMarkets](https://justmarkets.com/trading-articles/forex/what-is-pyramiding-in-trading)
- [Pyramiding Strategies: Scaling Into Trades — LuxAlgo](https://www.luxalgo.com/blog/pyramiding-strategies-scaling-into-trades-to-boost-returns/)
- [Average Up, Never Down — TurtleTrader](https://www.turtletrader.com/average-up/)
- [Pyramiding: Should Investors Average Up? — Stockopedia](https://www.stockopedia.com/content/pyramidingshould-investors-average-up-rather-than-average-down-87530/)
- [Backtesting Pyramiding Strategies — FasterCapital](https://www.fastercapital.com/content/Backtesting--Learning-from-the-Past--Backtesting-Pyramiding-Strategies.html)
- [Scaling In and Out Guide — ForexTester](https://forextester.com/blog/scale-out-and-scale-in-trading/)
- [KRX Fee Reform 2025 — KED Global](https://www.kedglobal.com/korean-stock-market/newsView/ked202510020003)
- [Dollar Cost Averaging Academic Paper — UCLA Anderson (Brennan, Li, Torous)](https://www.anderson.ucla.edu/documents/areas/fac/finance/dollarcostave.pdf)
