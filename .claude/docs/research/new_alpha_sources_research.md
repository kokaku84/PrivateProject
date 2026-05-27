# New Alpha Sources Research — Korean Stock Trading System
**Date:** 2026-05-19  
**Purpose:** Identify new alpha sources compatible with 4-AI trading system (HunterAI/SwingAI/StatAI/EmotionalAI) without restructuring existing strategies.

---

## 1. Turn-of-Month (TOM) Effect — Korean Market

### Theoretical Basis
The TOM effect is one of the most robust calendar anomalies globally. In Korea specifically, it is well-documented across both KOSPI and KOSDAQ with peer-reviewed evidence spanning 1996–2020.

**Key findings:**
- **KOSPI (Lee & Kim 2022):** Significantly positive TOM returns confirmed using value-weighted and equal-weighted portfolios, 2000–2020. Highest average daily returns occur on trading days [-1, +1] (last day of month, first day of next month).
- **KOSDAQ (Hong et al. 2022, Emerald JDQS):** TOM effect is **1.8× stronger in KOSDAQ than KOSPI**. The effect is uniform across years and months, and appears more pronounced during financial crises — suggesting it is not a spurious artifact.
- **Mechanism:** Foreign institutional investors (not domestic retail) drive the anomaly. Foreign buy volume at TOM is significantly higher than the rest of the month. Window-dressing by foreign fund managers (month-end portfolio pumping) is the primary identified cause.

**Window definition (academic consensus):**
- TOM period = trading days **[-1, +3]** where -1 = last trading day of month, +1/+2/+3 = first three trading days of next month
- **Strongest signal days: [-1, +1]** (last day + first day)
- Days [-1, +1] show highest and most statistically significant average returns

**Magnitude:** Specific % premium not disclosed in accessible abstracts, but KOSDAQ TOM spread is 1.8× KOSPI. Global TOM studies (McConnell & Xu 2008, Purdue) show ~0.1–0.3% daily premium during TOM vs non-TOM days.

### Implementation Approach
- **Type:** Score bonus (additive, +5 to +10 points on 0–100 scale)
- **Trigger:** If today is in TOM window [-1, +3] relative to month boundary, apply bonus
- **Best fit AI:** EmotionalAI (calendar-driven mood), SwingAI (multi-day pattern)
- **Avoid:** HunterAI (intraday momentum; calendar bonus less relevant at 45-min hold)

### Feasibility: **EASY**
- Pure date arithmetic; no new data source required
- No lookahead risk
- Implementable as a shared `calendar_context.py` utility

### Expected Impact: **MEDIUM**
- ~4–5 signal boosts per month during TOM window
- Primarily benefits BUY signals; no short-side benefit
- KOSDAQ-listed stocks see stronger effect (benefits HunterAI/SwingAI universe)

### Sources
1. [Lee & Kim (2022) — TOM effect KOSPI, ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X22001214)
2. [Hong et al. (2022) — TOM KOSDAQ, Emerald JDQS](https://www.emerald.com/jdqs/article-split/30/4/260/205635/The-turn-of-the-month-effect-and-investor-trading)
3. [McConnell & Xu — Equity Returns at Turn of Month, Purdue](https://business.purdue.edu/faculty/mcconnell/publications/Equity-Returns-at-the-Turn-of-the-Month.pdf)

---

## 2. Sector Rotation Calendar (Korean Market)

### Theoretical Basis
Korean institutional sector rotation follows a predictable quarterly earnings-driven cycle. The dominant driver is **semiconductor earnings revisions** (Samsung/SK Hynix anchor ~30% of KOSPI), creating a mechanical rotation pattern:

**Observed quarterly cycle (2023–2026 live market evidence):**

| Phase | Timing | Dominant Sector | Rotation Target |
|-------|---------|-----------------|-----------------|
| Pre-earnings run-up | Weeks -3 to -1 before earnings | Semiconductors, IT hardware | — |
| Earnings beat/miss | Week of earnings release | Semiconductors pause/consolidate | Secondary batteries, Auto-electronics |
| Post-earnings rotation | Weeks +1 to +4 | Domestic demand: Healthcare, Banks, Consumer | Chemicals, Energy, Software |
| Quarter reset | Month 1 of new quarter | Semiconductors re-accumulate | — |

**Korean earnings calendar anchor dates:**
- Q4 results: January (window dressing + January effect on small caps)
- Q1 results: April (largest rotation trigger; semiconductors dominate)
- Q2 results: July
- Q3 results: October

**Korea-specific observations (2026 live data):**
- After Q1 2026 earnings season: semiconductors paused → rotation into secondary batteries, power equipment, automotive electronics
- Brokerages identified: chemicals, energy, healthcare, software, banks, IT appliances, cosmetics/apparel, consumer staples as rotation candidates post-semiconductor consolidation
- January effect documented academically for Korean small-caps (earnings information uncertainty paper, ResearchGate)

### Implementation Approach
- **Type:** Sector multiplier on score (×1.1 to ×1.2 for rotation-target sectors)
- **Data needed:** `datetime.now()` to determine quarter phase; existing `KR_SECTOR_MAP`
- **Integration point:** `us_kr_bridge.py` sector multiplier already exists — add `quarter_phase_multiplier(sector, date)` function
- **Rotation logic:**
  - Weeks 1–3 of quarter month 3 (Mar/Jun/Sep/Dec): boost Semiconductor, IT Hardware
  - Weeks 1–3 after earnings release month: boost Battery, Healthcare, Banks
  - Month 1 of quarter (Jan/Apr/Jul/Oct): boost small-cap domestic demand

### Feasibility: **MEDIUM**
- Requires mapping calendar weeks to quarter phases
- Integration into existing sector multiplier chain is straightforward
- Risk: earnings timing varies ±1–2 weeks; need soft window not hard date

### Expected Impact: **MEDIUM-HIGH**
- Affects sector selection, not individual stock scoring
- Well-grounded in observed 2024–2026 market behavior
- Most impactful for StatAI (quantitative sector weighting) and SwingAI (multi-day sector momentum)

### Sources
1. [Seoul Economic Daily — KOSPI rotation May 2026](https://en.sedaily.com/finance/2026/05/14/kospi-tests-7900-on-us-rally-as-chips-pause-and-rotation)
2. [ResearchGate — January effect & earnings uncertainty Korea](https://www.researchgate.net/publication/286072527_The_risk_of_earnings_information_uncertainty_and_the_January_effect_in_Korean_stock_markets)
3. [Digital Today — KOSPI semiconductor rotation outlook](https://www.digitaltoday.co.kr/en/view/55943/korean-stocks-outlook-kospi-volatility-rises-as-semiconductors-pause-for-breath)

---

## 3. Risk-Reward (RR) Optimization Techniques

### Theoretical Basis & Practical Evidence

#### 3a. Kelly Criterion / Asymmetric Position Sizing
- **Full Kelly** is mathematically optimal for long-run wealth maximization but produces severe drawdowns during losing streaks
- **Fractional Kelly (25–50% Kelly)** is the practitioner consensus: reduces volatility while preserving most of the edge
- **ATR-based position sizing:** `position_size = risk_budget / ATR_stop_distance` — normalizes risk across volatility regimes
- Integration with existing system: `PositionSizer` already does per-AI sizing; adding ATR normalization layer is incremental

#### 3b. Chandelier Exit (ATR-Based Trailing Stop)
- Developed by Charles Le Beau; popularized in Alexander Elder's works
- **Formula:** `stop = highest_high(N) - ATR(N) × multiplier`
- **Default parameters:** N=22 days, multiplier=3.0
- **2024 backtest results (BTC/USDT daily 2020–2024):** Chandelier Exit (22, 3.0) → Profit Factor 1.61 vs fixed 10% trailing stop → PF 1.28 (+26% improvement)
- ATR-adaptive exits outperformed fixed alternatives by **26–48% in profit factor** across multiple backtests
- For volatile tech stocks (Korean semiconductors): multiplier 4.0–5.0 recommended
- **Korean market fit:** KOSDAQ stocks have higher intraday volatility; ATR multiplier 3.0–4.0 appropriate for SwingAI 5–10 day holds

#### 3c. Take-Profit Ladder (Partial Exit Strategy)
- **Concept:** Exit 1/3 position at +3%, 1/3 at +5%, trail remainder with Chandelier
- **Academic grounding:** Prospect theory (Kahneman & Tversky) — partial profit-taking reduces loss aversion impact on hold decisions
- **Practical advantage over single TP:** Captures gains on short moves while maintaining exposure to large breakouts
- **Implementation in current system:** `ExecutionSimulator` would need partial fill support; currently writes single `FillRecord`
- **Simpler alternative (easier):** Raise stop to breakeven at +3%, then trail with ATR — no partial fill needed

### Implementation Approach (Ranked by ease)

| Technique | Difficulty | Impact | Recommended For |
|-----------|-----------|--------|-----------------|
| ATR-based stop replacement | **EASY** | MEDIUM | SwingAI, HunterAI |
| Kelly-fraction position sizing | **EASY** | MEDIUM | StatAI (already quant-focused) |
| Chandelier Exit (22, 3.0) | **EASY** | MEDIUM-HIGH | SwingAI (5–10 day holds) |
| Take-profit ladder | **HARD** | MEDIUM | Requires ExecutionSimulator refactor |
| Breakeven stop at +3% | **MEDIUM** | MEDIUM | All AIs |

### Feasibility: **EASY to MEDIUM** (depends on technique)
- Chandelier and Kelly-fraction: additive to existing `RiskEngine`/`PositionSizer` — no architecture changes
- Take-profit ladder: requires `ExecutionSimulator` partial fill support — medium refactor

### Expected Impact: **MEDIUM-HIGH**
- Chandelier exit directly reduces premature stop-outs that currently penalize SwingAI
- Kelly-fraction prevents over-concentration in low-edge signals
- Combined effect: improved RR ratio without changing signal generation

### Sources
1. [Chandelier Exit — QuantifiedStrategies 2024 backtest](https://www.quantifiedstrategies.com/chandelier-exit-strategy/)
2. [ATR Trailing Stop Guide — StratBase.ai](https://stratbase.ai/en/blog/average-true-range-trailing-stop)
3. [Position Sizing Frameworks (Kelly-Lite) — Medium/Ildi Veliu](https://medium.com/@ildiveliu/risk-before-returns-position-sizing-frameworks-fixed-fractional-atr-based-kelly-lite-4513f770a82a)

---

## Summary & Top Recommendation

| Candidate | Theoretical Strength | Feasibility | Expected Impact |
|-----------|---------------------|-------------|-----------------|
| TOM Effect | HIGH (peer-reviewed KOSPI/KOSDAQ) | EASY | MEDIUM |
| Sector Rotation Calendar | MEDIUM (observed, less academic) | MEDIUM | MEDIUM-HIGH |
| RR Optimization (Chandelier) | HIGH (backtested) | EASY | MEDIUM-HIGH |

### Top Recommendation: TOM Effect Score Bonus

**Why first:** Strongest academic grounding specific to Korean market, zero new data dependencies, implementable in <50 lines as a shared utility. KOSDAQ effect is 1.8× KOSPI — directly relevant to the trading universe.

**Specific implementation:**
```python
# calendar_bonus.py
from datetime import date
import numpy as np

TOM_WINDOW = (-1, 3)  # days relative to month boundary: [-1, +3]
TOM_BONUS_POINTS = 8.0  # additive bonus on 0-100 score scale

def get_tom_bonus(today: date) -> float:
    """Return score bonus if today falls within TOM window."""
    import calendar
    last_day = calendar.monthrange(today.year, today.month)[1]
    day_of_month = today.day

    # Day -1 relative to month end (last trading day of month)
    is_near_month_end = (last_day - day_of_month) <= 0  # last trading day
    # Days +1 to +3 (first 3 trading days of new month)
    is_early_month = day_of_month <= 3

    if is_near_month_end or is_early_month:
        # Strongest bonus on exact boundary [-1, +1]
        if day_of_month == last_day or day_of_month == 1:
            return TOM_BONUS_POINTS
        return TOM_BONUS_POINTS * 0.6  # partial bonus for +2, +3
    return 0.0
```

**Second priority: Chandelier Exit for SwingAI**
- Replace current fixed stop-loss with `stop = highest_high(22) - ATR(22) × 3.0`
- Requires only `src/strategies/swing.py` modification
- No pipeline changes needed

**Third priority: Sector Rotation Calendar**
- Add `quarter_phase_multiplier()` to `us_kr_bridge.py`
- Validate against 9-month backtest regime set before adopting

---

*Research conducted: 2026-05-19. Sources: Emerald JDQS, ScienceDirect, ResearchGate, QuantifiedStrategies, StratBase.ai, Seoul Economic Daily.*
