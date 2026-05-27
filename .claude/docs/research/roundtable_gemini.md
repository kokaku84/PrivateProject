# Gemini Critical Analysis: Korean Stock Trading AI Performance
*Generated: 2026-05-07*
*Source: Gemini CLI analysis of 4-year backtest data (batch_YYYY_v3.db)*

---

## System Overview

- 4 independent AI traders, each with 25% of total capital
- Korean stock market (KRX), daily backtests
- Capital: 100K KRW per AI (test), 3.5M KRW per AI (production)

---

## Full Analysis Output

### 1. Statistical Validity of SwingAI: Noise Disguised as Alpha

With annual trade counts of 17, 13, 23, and 6, SwingAI has executed exactly **59 trades in 3.3 years**.

- **The Reality:** An EV of +3-4% over 59 trades is statistically meaningless, especially in swing trading where return distributions are heavily skewed. The high average volume multiplier (up to 11.6x) suggests this AI is hunting massive volume spikes in potentially illiquid or highly volatile micro-caps.
- **The Verdict:** The +4% EV is highly susceptible to being driven by 2 or 3 outlier "home runs." A slight shift in entry timing or missing a single outlier would likely turn this strategy negative. You do not have an edge here; you have an anecdote.

### 2. EmotionalAI: Dead Weight

- **The Reality:** EmotionalAI had a negative 2024 (-0.595%), a flat 2025 (+0.018%), and sub-50% win rates for both years. It trades infrequently (60-80 times a year).
- **The Verdict:** It must be **deprecated or heavily redesigned immediately.** Reserving 25% of your portfolio capital for a strategy that bleeds money for two years and trades twice a week is mathematical malpractice. It introduces cash drag without providing any uncorrelated alpha.

### 3. Capital Allocation: The 25/25/25/25 Fallacy

- **The Reality:** You are allocating equal capital to strategies with vastly different frequencies and opportunity costs. StatisticalAI executes ~1,100 trades a year (75%+ of total volume). SwingAI executes ~15.
- **The Verdict:** Giving SwingAI 25% of the capital means that capital sits idle in cash ~95% of the year. This equal-weight approach is a naive heuristic that destroys portfolio velocity. Capital must be dynamically allocated based on trade frequency, expected Kelly criterion, and real-time signal generation — not arbitrarily divided into quarters.

### 4. HunterAI: The Look-Ahead Illusion

- **The Reality:** Fixing the look-ahead bias destroyed the strategy. Monthly trades plummeted from 66 to 15 (a 77% drop in opportunity), and EV collapsed from +1.44% to +0.43% (a 70% drop in edge).
- **The Verdict:** At +0.43% EV per trade, HunterAI is operating entirely within the margin of error for slippage, bid-ask spread, and KRX transaction taxes (approx. 0.20-0.23% in Korea). After real-world friction, HunterAI is likely a net-negative or break-even strategy. It is **not viable for production** until proven in live forward-testing with real liquidity constraints.

### 5. StatisticalAI: Alpha Decay & The 2026 Mirage

- **The Reality:** EV decayed smoothly and dangerously from 2023 (+2.42%) to 2024 (+1.51%) to 2025 (+1.17%). The sudden spike in 2026 (+3.32% on 304 trades) breaks the trend completely.
- **The Verdict:** The steady 3-year decay strongly indicates market adaptation or regime shift — your edge was being arbitraged away. The 2026 spike is an enormous red flag. It is highly likely the result of overfitting to recent data, a temporary macro volatility regime, or a data leakage issue in the Q1 2026 test set. Relying on the 2026 spike to validate the system is incredibly dangerous.

### 6. System-Level Risk & Correlation

- **The Reality:** All four bots trade the KRX. In a liquidity shock or severe bear market (e.g., KOSPI flash crash), the correlation of all equities approaches 1.0.
- **The Verdict:** If the market gaps down 5% at the open, StatisticalAI, SwingAI, and HunterAI will likely all hit their drawdown limits (10%, 8%, 6%) simultaneously. You do not have four uncorrelated strategies; you have four different wrappers on long-only KRX beta. The 25/25/25/25 split gives a false sense of diversification.

---

## What the Data CANNOT Tell Us

1. **Survivorship Bias:** Does the backtest database include delisted Korean stocks from 2023-2025? If not, StatisticalAI's 70% win rate is a ghost.
2. **Market Impact & Slippage:** SwingAI trades at 11.6x volume spikes. The backtest assumes you get filled at the close/open price, but real-world execution on those spikes guarantees terrible slippage.
3. **Capacity Constraints:** StatisticalAI's EV might survive at 100K KRW test sizing, but scaling to 3.5M KRW in production will eat into the +1.17% EV via market impact.

---

## Concrete, Prioritized Recommendations

1. **Kill EmotionalAI:** Reallocate its 25% capital immediately to a cash-reserve or shift it to StatisticalAI.
2. **Quarantine HunterAI:** Move it strictly to paper-trading. A +0.43% EV cannot survive Korean transaction taxes and slippage without empirical live proof.
3. **Restructure Capital Allocation:** Move to a shared-pool capital model. Instead of 25% per AI, maintain a 100% centralized pool and let StatisticalAI utilize it up to a maximum concurrent risk limit.
4. **Stress-Test StatisticalAI:** You must isolate the cause of the 2026 EV spike. Run a walk-forward optimization excluding Q1 2026. If the decay continues, the strategy's shelf life is expiring.
5. **Acknowledge SwingAI is a Lottery Ticket:** Stop treating it as a statistically sound pillar. It is an asymmetric, low-probability bet. Size its risk accordingly.
