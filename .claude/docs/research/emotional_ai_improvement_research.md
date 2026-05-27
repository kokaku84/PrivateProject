# EmotionalAI Improvement Research
**Date:** 2026-05-18  
**Method:** Web search (Gemini CLI quota exhausted)  
**Sources:** Academic papers 2023-2025, practitioner literature

---

## 1. Improving RR (Risk-Reward) of Sentiment Signals

### Volume Confirmation — Critical Filter
- **Key finding:** Volume-confirmed breakouts consistently produce higher RR than sentiment-only signals.
  - Breakouts accompanied by volume surges signal genuine supply/demand imbalance vs. noise.
  - EmotionalAI already has `vol_multiplier` but only zeroes out at <0.5×. **Research suggests 1.5–2×
    minimum for positive RR edge.**
- **Threshold guidance:** Day traders use ATR periods 7–10 for noise filtering; longer periods (14+)
  reduce whipsaws but miss fast sentiment moves.
- **Gate idea:** Require `vol_ratio >= 1.5` for ALL HYPE/US_SECTOR_SURGE triggers (not just NEUTRAL
  regime). Currently Gate A in NEUTRAL only.

### LLM-Augmented Sentiment Accuracy
- GPT-based sentiment analysis predicts S&P 500 returns with **74.4% accuracy** vs ~55% for traditional
  sentiment (Gómez-Martínez et al., 2025 — SAGE Journals).
- Long-short strategies on LLM-sentiment yield Sharpe ratio of **3.05** (arxiv 2507.09739).
- FinBERT + LSTM combination showed ~184% net profit in backtesting (Imperial College, 2024).
- **Implication:** EmotionalAI's `news_hype` scoring quality matters more than gate tuning. Higher-
  quality hype signal source = direct RR improvement.

### Institutional Flow Divergence = Distribution Phase
- Rising price + deteriorating sentiment = institutional distribution (smart money selling).
- Improving sentiment + declining price = institutional accumulation (contrarian LONG opportunity).
- **Existing INST_ALIGN bonus is correctly directional** but may need strengthening: current bonus
  helps but doesn't block when institutions are absent. Consider requiring INST_ALIGN as a mandatory
  condition for HYPE signals (not just a bonus).

---

## 2. Combining Sentiment with Institutional/Foreign Flow

### Smart Money Confirmation (2024 research)
- Institutional buying intensity normalized by market cap shows **perfect monotonic relationship** with
  future returns (Korean market 2020–2024, arxiv 2512.14134).
- Retail investors show **inverted pattern** — confirming noise trader behavior.
- **Actionable gate:** For HYPE-type signals, require net foreign buy OR institutional net buy as a
  hard gate (not just bonus). Signals where both foreign and institutional are net sellers should be
  blocked entirely.

### Contrarian Retail Setups
- RETAIL_CAPITULATION_CONTRARIAN is theoretically sound: individual investor extreme selling +
  institutional accumulation = high-RR contrarian LONG.
- Research confirms this is one of the few sentiment-driven signals with persistent edge.

---

## 3. Korean Market Specifics

### Individual Investor Herding (KOSPI/KOSDAQ)
- **Individual investors drive 60–65% of daily volume** in Korean markets (14M+ active accounts, KSD 2024).
- KOSPI: retail underperformance linked to **poor timing** (chasing momentum tops).
- KOSDAQ: retail underperformance linked to **poor stock selection** (buying hype without quality filter).
  (Asia-Pacific Journal of Business, 2024 — KOSDAQ data 2018–2023)
- Herding behavior peaks during **down-market periods** and reverses during low-volume/low-volatility
  periods. (MDPI IJFS 8(2):34, 2020 — still valid per 2025 Applied Economics replication)
- **Gate idea:** In BEAR/HIGH_VOL regime, HYPE signals from sectors with high retail concentration
  (개미 쏠림) should be penalized or blocked — retail herding into falling markets = reversion risk.

### Short Squeeze Environment (2025)
- Short selling fully reinstated March 31, 2025 (first time in 5 years).
- New Naked Short Selling Detection System (NSDS) in place.
- SHORT_SQUEEZE_SETUP trigger is more viable now that legitimate short interest has returned to
  KOSPI/KOSDAQ. Pre-2025 short squeeze signals were low-validity due to near-zero short interest.
- **Recommendation:** SHORT_SQUEEZE_SETUP confidence can be increased now that real short data is
  available. Historical backtests on 2024 data underestimate this trigger's current viability.

### Turn-of-Month Effect
- Korean institutional rotation tends to cluster around month-end/start.
  (ScienceDirect, Quantitative Finance, 2022 — validated through 2024)
- SECTOR_ROTATION trigger may benefit from a **calendar filter**: higher weight on trading days 1–3
  and 28–31 of each month.

---

## 4. Avoiding Common Failure Modes

### FOMO Traps — Empirical Evidence
- July 2024 divergence: new KOSPI index highs + declining breadth → 10% correction within weeks.
- **Pattern:** Sentiment peaks AFTER price peaks in retail-driven markets. HYPE signals late in a rally
  are contrarian SHORT setups, not continuation setups.
- **Gate idea (time-in-rally filter):** If the sector or stock is already up >15% over past 10 days AND
  RSI > 70, treat HYPE signal as noise — this is likely peak FOMO, not entry.

### Survival Picks — Structural Weakness
- SURVIVAL_PICK trigger has the weakest theoretical foundation: buying cheap/beaten-down stocks on
  sentiment surge is value-trap territory in Korean markets (KOSDAQ delisting risk is real).
- **Recommendation:** Add minimum market cap gate (e.g., exclude stocks below 50B KRW market cap
  from SURVIVAL_PICK trigger). Small-cap survival picks = lottery tickets.

### News-Driven Impulse Reversion
- News-driven price spikes typically revert 60–70% within 2–3 sessions (standard market microstructure).
- Gómez-Martínez et al. (2025): sentiment-augmented strategies improve RR only when combined with
  **confirmation filters** — raw sentiment without price confirmation is net-negative edge.
- **EmotionalAI's opening rejection penalty** (`_detect_opening_rejection`) is the correct defense.
  Consider making it stronger: >3% opening rejection → hard block (currently just penalty).

---

## 5. Exit Strategies for Sentiment Trades

### ATR-Based Stops — Recommended for Sentiment
- ATR × 1.5–2.0 for initial stop loss (adapts to volatility; tighter in calm, wider in volatile).
- Day traders: ATR period 7–10 for fast-moving sentiment plays.
- **vs. Fixed %:** Fixed -2% SL (current EmotionalAI default) is too tight in HIGH_VOL regime
  and too loose in SIDEWAYS. ATR-based would improve RR profile.

### Time-Based Exit — Critical for EmotionalAI
- EmotionalAI already uses EOD forced exit (correct for 1-session model).
- Research validates: time exits reduce large drawdowns from overnight gap risk.
- **Enhancement:** Add intra-day partial exit at +5–8% gain (half position) to lock in profits
  from FOMO/HYPE spikes — these often peak mid-morning and revert by EOD.

### Triple-Barrier Method
- Academic standard (Lopez de Prado, 2018): TP barrier + SL barrier + time barrier.
- For sentiment trades: TP=+8%, SL=-2%, time=EOD.
- EmotionalAI's current model is implicitly single-barrier (SL only + time). Adding explicit TP
  at +8–10% would lock in gains on strong HYPE moves before reversion.

---

## Top 3 Actionable Gate/Filter Ideas

### Gate Idea A: Vol Confirmation Hardening (HIGH PRIORITY)
- **Current:** vol_ratio >= 1.5 only in NEUTRAL regime (Gate A).
- **Proposed:** Require vol_ratio >= 1.5 for HYPE and US_SECTOR_SURGE in ALL regimes.
- **Rationale:** Low-volume sentiment = retail noise (confirmed by Korean market herding research).
- **Expected impact:** Reduces trade count but improves win rate and RR.

### Gate Idea B: Mandatory INST_ALIGN Gate for HYPE (MEDIUM PRIORITY)
- **Current:** INST_ALIGN is a bonus (+points), not a hard gate.
- **Proposed:** If both foreign_flow AND institutional_flow are net negative (selling), block HYPE
  signal entirely (smart money distributing while retail hypes = distribution trap).
- **Rationale:** Institutional buying intensity = strongest predictor in Korean 2020–2024 data.
- **Expected impact:** Filters out retail-only hype pumps with smart money selling.

### Gate Idea C: FOMO Peak Filter (MEDIUM PRIORITY)
- **Current:** No gate for stocks already in extended rally.
- **Proposed:** If `price_chg_10d > 15% AND rsi_14 > 70`, block HYPE/US_SECTOR_SURGE.
- **Rationale:** Late-rally sentiment peaks = contrarian short signals in Korean retail-dominated market.
- **Expected impact:** Eliminates chasing-top entries that drive reversion losses.

---

## Key Academic Citations

| Finding | Source |
|---------|--------|
| LLM sentiment 74.4% accuracy, Sharpe 3.05 | Gómez-Martínez et al., 2025 (SAGE Journals) |
| Institutional buy monotonic vs. future returns (KR 2020-2024) | arxiv 2512.14134, 2024 |
| KOSDAQ retail stock selection failure | Asia-Pacific Journal of Business, 2024 |
| KOSPI retail timing failure | Applied Economics, 2025 (Tandfonline) |
| Korean herding in down markets | MDPI IJFS 8(2):34, 2020 + 2025 replication |
| ATR stop 1.5–2× optimal | Luxalgo, TradeThatSwing practitioner literature 2024 |
| Sentiment confirmation filters required | Gómez-Martínez et al., 2025 |

---

## Warnings / Caveats

1. **Backtest data 2023–2024 underestimates short squeeze viability** — short selling was banned in
   Korea through March 2025. Re-run SHORT_SQUEEZE_SETUP validation on post-March 2025 data when
   available.
2. **LLM sentiment improvement** is most impactful but requires infrastructure change (NLP pipeline).
   Gate improvements (A/B/C above) are code-level changes with faster iteration.
3. **Fixed -2% stop vs. ATR:** Changing to ATR-based SL requires execution engine changes (not just
   strategy). Flag for future sprint.
4. **Partial intra-day exit (+5–8%):** EmotionalAI is designed as EOD-exit only (morning session
   persona). Adding mid-day exits changes the persona and may conflict with other architectural
   rules. Validate with architecture owners before implementing.
5. **SURVIVAL_PICK market cap gate:** Requires ticker market cap data in context. Check if
   available in GlobalMarketContext before implementing.
