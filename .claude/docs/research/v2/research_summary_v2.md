# SwingAI Deep Research Summary v2

## Research Date: 2026-05-13
## Scope: 12 topics, 40+ WebSearch queries, Korean swing trading comprehensive analysis

---

## PART 1: MOST ACTIONABLE INSIGHTS FOR SWINGAI RECONSTRUCTION

### 1. Regime-Conditional Strategy (HIGHEST PRIORITY)

Current SwingAI applies the same logic regardless of market regime. Research is unambiguous:
**different regimes require fundamentally different strategies.**

| Regime | Recommended Strategy | Signals to Emphasize |
|--------|---------------------|---------------------|
| BULL | MA pullback (눌림목) + breakout (돌파) | RS vs KOSPI, 수급, volume surge |
| SIDEWAYS | Mean reversion (박스권) + RS leaders | RSI extremes, Bollinger Band touches, relative strength |
| BEAR | Capital preservation only | Avoid new longs; if forced, 3-5 day max hold |
| HIGH_VOL | Reduce to 50% size | VKOSPI > 25 = warning |

Implementation: Add `regime` parameter to every scoring function. Score thresholds shift by regime:
- BULL: entry threshold 60 → 55 (easier entry)
- SIDEWAYS: entry threshold 60 → 65 (harder entry, smaller profits expected)
- BEAR: entry threshold 60 → 80 (very selective)

### 2. 수급 (Flow Data) Integration (HIGH PRIORITY)

Korean market's unique differentiator — not available in most global quant frameworks. Research confirms:
- Foreign net buy has **persistent positive impact** on Korean stock returns (2005-2024, 20-year study)
- **Asymmetric**: Foreign selling is a STRONGER warning than foreign buying is a positive signal
- 수급 삼박자: Foreign buy + Institutional buy + Retail sell = highest probability setup

**Specific feature to add to SwingAI scoring:**
```python
supply_demand_score = 0
if foreign_5d_sum > 0:        supply_demand_score += 15
if pension_3d_sum > 0:         supply_demand_score += 20  # strongest signal
if institutional_5d_sum > 0:   supply_demand_score += 10
if retail_5d_sum < 0:          supply_demand_score += 10  # contrarian positive
# Max: 55 points → normalize to 0-25 for final composite
```

### 3. Multi-Factor Composite Score Redesign (HIGH PRIORITY)

Current scoring likely lacks structured weighting. Research-backed framework:

```
SwingAI Composite Score (0-100):
├── Momentum (30 pts): MA alignment + RS vs KOSPI + recent return
├── Volume (25 pts): RVOL, OBV slope, MFI
├── Technical Setup (20 pts): RSI position, MACD histogram, pattern quality
├── 수급 (15 pts): Foreign + institutional flow (5-day rolling)
└── R/R Setup (10 pts): ATR-based stop workability, distance to support
```

Threshold: Score ≥ 60 = signal; Score ≥ 80 = high confidence (full position)

### 4. Exit Strategy Upgrade (MEDIUM-HIGH PRIORITY)

Current SwingAI likely lacks time-based exits. Research shows time stops are "often underrated and outperform complex trailing stops."

**7-day time stop rule**: Exit at next close if:
- Position held ≥ 7 trading days AND
- Unrealized P&L ≤ 0

This forces capital recycling and prevents "thesis drift" where the original momentum signal has expired.

**ATR-based stop by regime:**
- BULL: 2.0×ATR stop
- SIDEWAYS: 1.5×ATR stop
- HIGH_VOL: 2.5×ATR stop

### 5. SIDEWAYS-Specific Strategy Module (MEDIUM PRIORITY)

Current SwingAI applies momentum logic in all regimes. For SIDEWAYS (regime_test_months: 2024-07, 2024-04, 2023-07):

Add `sideways_mode` signal path:
- Universe filter: Stock must have individual ADX > 20 (own trend despite flat market)
- Stock must show RS vs KOSPI > 3% over 20 days (relative strength leader)
- Entry signal: Bollinger Band lower touch + RSI < 40 + volume declining
- Target: Upper Bollinger Band or previous resistance
- Hold period: Shorter (3-5 days, not 7-10)

---

## PART 2: SPECIFIC PARAMETER RECOMMENDATIONS

### Moving Averages
- **Keep**: MA20 and MA60 as primary (Korean institutional standard, HTS default)
- **Add**: MA5 for short-term trend confirmation (MA5 > MA20 > MA60 = bull stack)
- **Regime signal**: MA20/MA60 spread: > +2% = BULL; -0.5% to +0.5% = SIDEWAYS; < -2% = BEAR

### RSI Configuration
- **Period**: RSI(14) for entry signal; RSI(9) for faster confirmation
- **Levels**: Buy < 35 (not 30 — captures more opportunities); Sell > 65
- **Hidden divergence**: Add as high-confidence entry filter (price higher low + RSI lower low = trend continuation)
- **Centerline**: RSI crossing 50 upward = secondary entry confirmation

### Volume Requirements
- **Breakout entry**: RVOL ≥ 1.5× (minimum); 2.0× preferred
- **Pullback entry**: RVOL declining (< 0.8× = ideal — sellers exhausted)
- **False breakout filter**: Require 2-bar CLOSE above resistance (not just intraday)

### ADX/Regime Parameters
- **ADX < 15**: Avoid; choppy
- **ADX 15-25**: Caution; emerging trend
- **ADX > 25**: Full confidence for trend-following entries
- **Individual stock ADX > 25**: Required for breakout entries
- **Individual stock ADX < 20**: Range trading candidate

### Position Sizing
- **Method**: ATR-based (risk 2% of AI capital per trade, stop = 2×ATR)
- **Regime multiplier**: BULL 1.0×, SIDEWAYS 0.75×, BEAR 0.50×, HIGH_VOL 0.60×
- **Max concurrent**: 3-5 positions per AI (production mode)
- **Sector limit**: Max 40% of AI capital in one sector

### Stop Loss and Profit Target
- **Stop**: 2.0×ATR (regime-adjusted)
- **Profit target**: 2-3× stop distance (minimum 2:1 RR for positive EV)
- **Korean swing target**: 7-10% for 5-7 day holds (consistent with 2:1 RR)
- **Time stop**: Exit after 7 trading days if no profit

---

## PART 3: PRIORITY RANKING OF IMPROVEMENTS

### Priority 1 (Implement First — Structural Impact)
1. **Regime-conditional strategy switching**: Different signal logic for BULL/SIDEWAYS/BEAR
2. **7-day time stop**: Prevents dead capital in stagnant positions
3. **수급 integration**: Add foreign + institutional flow to composite score

### Priority 2 (Implement Second — Performance Boost)
4. **Redesigned composite score**: 5-factor structured scoring (vs ad hoc current)
5. **SIDEWAYS-specific entry**: RS leaders + mean reversion signals
6. **ATR-based position sizing**: Replace fixed sizing with volatility-adjusted

### Priority 3 (Implement Third — Refinement)
7. **Hidden RSI divergence**: Add as entry filter for higher-conviction trades
8. **Volume profile / VWAP**: Add institutional support level detection
9. **Multi-timeframe alignment**: Weekly + Daily minimum alignment requirement

### Priority 4 (Research/Validate — Before Implementing)
10. **ML meta-label gate enhancement**: AUC currently 0.6741 (good); validate on new regime data
11. **Sector rotation overlay**: Top-down sector → stock selection pipeline
12. **DART earnings calendar**: Avoid holding through earnings

---

## PART 4: KEY DIFFERENCES — CURRENT vs BEST PRACTICE

### Current Implementation Gaps (Inferred from Research)

| Area | Current (Inferred) | Best Practice |
|------|-------------------|---------------|
| Regime handling | Single strategy all regimes | Regime-conditional (BULL/SIDEWAYS/BEAR) |
| 수급 integration | Limited or none in scoring | 15-25% weight in composite score |
| Exit strategy | Fixed stops only | ATR stop + time stop + trailing |
| Position sizing | Likely fixed | ATR-based, regime-adjusted |
| Universe filtering | Basic price/volume | Multi-criteria including 관리종목 exclusion |
| Sideways strategy | Momentum (wrong for sideways) | Mean reversion + RS leaders |
| Signal scoring | Unclear structure | 5-factor 0-100 composite |

### What the System Does Well (Preserve)
- Independent AI capital separation (architectural strength)
- Pipeline modularity (8-stage)
- ML meta-labeling (AUC 0.6741 is strong)
- Regime test month validation framework (CLAUDE.md)
- No 2× leveraged ETF constraint (risk management)

---

## PART 5: RISKS AND CAUTIONS

### Risk 1: Overfitting to 2025 BULL Market
KOSPI gained 76% in 2025 — this is historically exceptional. Strategies optimized on 2025 data will be overly aggressive. **Always validate on BEAR and SIDEWAYS regime months** as specified in CLAUDE.md.

### Risk 2: Short Selling Ban Distortion
November 2023 – March 2025 period: Short selling was banned. Backtests from this period may show inflated returns (no short sellers correcting overpriced stocks). Be cautious about signals developed purely from this period.

### Risk 3: 수급 Data Lookahead
Must confirm: 수급 data (T+0) used only for T+1 trades. KRX publishes T+0 investor data in the evening — this is safe for next-day entry. Never use T+0 intraday 수급 for T+0 same-day entries (this would be lookahead).

### Risk 4: Korean Market Mean-Reversion Dominance
Academic evidence shows Korean stocks exhibit **reversal more than momentum** at individual stock level. Pure momentum strategies may underperform expectations. SwingAI should incorporate mean-reversion elements, especially for SIDEWAYS regime.

### Risk 5: ML Model Regime Drift
Current meta-label model (AUC 0.6741) may have been trained in one regime. Monitor AUC on rolling 3-month windows. If AUC drops below 0.60, trigger retraining.

### Risk 6: Transaction Cost Erosion
Korean round-trip cost: 0.19% (0.18% sell tax + 0.004% KRX fee + broker commission). For a 5-day swing targeting 7%, this is manageable (~2.7% of profit). But for smaller targets (3-4%), costs eat 5-6% of profit. **Minimum target: 5% per trade to preserve meaningful after-cost EV.**

### Risk 7: Test Mode Constraints
Current test mode (100k KRW/AI) creates artificial constraints:
- Cannot buy stocks > 100k KRW in quantity > 1 share
- Position sizes too small to test realistic position sizing logic
- Production results will differ from test results

---

## PART 6: ACADEMIC FOUNDATIONS

### Strongest Academic Evidence Supporting Current System Direction

1. **Triple Barrier + LightGBM for Korean stocks** (arXiv 2025): Validated on Korean stocks 2006-2024. LightGBM competitive with LSTM. Triple barrier optimal: 29-day window, ±9% barriers.

2. **Regime-Aware LightGBM** (MDPI Electronics 2026): Rolling HMM regime detection + LightGBM = Sharpe 0.938. Mean reversion in bear; momentum in bull. SHAP confirms cross-asset features matter most.

3. **Korean Factor Pricing** (Wiley 2024): Gross profitability + low accruals + long-term momentum = parsimonious model for KOSPI+KOSDAQ 2001-2023.

4. **Foreign Flow Impact** (DBpia/KCI 2024): Foreign net buy persistently positively predicts Korean returns 2005-2024. Asymmetric: selling > buying in magnitude.

5. **Korean Momentum/Reversal** (Tandfonline 2024): Reversal dominates 1983-2023. Momentum only in certain sub-periods. Industry-level momentum: insignificant.

---

## FILE INDEX

| File | Topic | Size Estimate |
|------|-------|--------------|
| 01_korean_swing_signals_deep.md | Technical signals (MA, RSI, MACD, BB, Stoch, ADX, Volume) | Large |
| 02_regime_detection_methods.md | ADX, VKOSPI, HMM, composite regime score | Large |
| 03_korean_community_practices.md | Community practices, HTS, 수급, seasonal | Large |
| 04_algo_system_design.md | Architecture, universe, scoring, sizing, exit | Large |
| 05_sideways_strategies_deep.md | Mean reversion, range trading, 박스권 | Large |
| 06_supply_demand_analysis.md | 수급 analysis, pykrx API, flow signals | Large |
| 07_ml_swing_trading.md | ML features, models, meta-labeling, Korean papers | Large |
| 08_broker_data_infrastructure.md | KIS API, pykrx, DART, data quality | Large |
| 09_risk_management.md | Position sizing, stops, drawdown, Korean risks | Large |
| 10_performance_benchmarks.md | Win rate, PF, Sharpe, EV, attribution | Large |
| 11_stock_universe.md | Universe selection, tiers, exclusions | Large |
| 12_strategy_comparison.md | Trend vs mean reversion, momentum, breakout | Large |

All files saved to: `C:\0.Devel\12.Calude\new_py_trading_system\.claude\docs\research\v2\`

---

## EXECUTIVE SUMMARY (600 Words)

### Critical Findings for SwingAI Reconstruction

**The single most important finding**: Korean academic research (1983-2023, 40+ year study) shows that **individual stock reversal (mean reversion) dominates momentum** in Korean markets. Current SwingAI, if primarily momentum-based, is working against this structural reality. The fix is not to abandon momentum, but to make it **regime-conditional**: use momentum in BULL, mean reversion in SIDEWAYS.

**Regime detection must come first** in the signal pipeline. The ADX-based framework (< 15 = choppy, 15-25 = weak, 25-40 = strong) combined with VKOSPI level (< 15 = calm, > 25 = high-vol) and MA20/MA60 spread gives a robust 3-factor composite regime score. This should gate ALL subsequent signal logic.

**수급 (institutional/foreign flow) is SwingAI's biggest untapped advantage.** Foreign net purchasing has shown persistent, statistically significant positive return predictability in Korean markets throughout 2005-2024. The "수급 삼박자" — foreign buy + institutional buy + retail sell simultaneously — is the highest-probability setup Korean traders know. If the composite scoring system doesn't explicitly weight 수급, it's leaving the market's most Korea-specific signal on the table. Recommended weight: 15-25% of total composite score.

**The 7-day time stop is non-negotiable.** Research consistently shows time-based exits are underrated and often outperform complex trailing stops. Any swing trade that hasn't shown positive P&L after 7 trading days should be exited. The momentum or pullback thesis has expired. Capital should be recycled into fresh setups. This single rule would have prevented many of the "stuck position" scenarios where capital is tied up in non-performing trades.

**SIDEWAYS regime needs its own playbook.** The 2022-2024 period (KOSPI in 2200-2900 range, "BOXPI" conditions repeated) showed that momentum strategies fail in flat markets. For SwingAI in SIDEWAYS regime: filter for stocks with individual ADX > 20 (own trend despite flat index), focus on relative strength leaders (RS vs KOSPI > 3% over 20 days), and use Bollinger Band lower-touch + RSI < 40 for entries. Hold period shortens to 3-5 days. Profit target shrinks to range width (5-8%). Position size reduces to 75% of normal.

**ML meta-labeling (AUC 0.6741) is confirmed strong by research standards.** AUC > 0.65 is the "strong edge" threshold per meta-labeling literature. The current thr=0.40 threshold adopted per MEMORY.md should be maintained. However, the model needs regime-stratified validation — ensure AUC holds in BEAR and SIDEWAYS months specifically (not just pooled across all regimes). The 2025 BULL market (KOSPI +76%) may have inflated recent AUC figures.

**Transaction costs demand minimum 5% profit targets.** Korean round-trip cost of 0.19% means a 3% target trade yields only ~2.8% net. For a 2:1 RR strategy, stop must be 1.5% — uncomfortably tight for daily swing trading noise. Better to target 7-10% on 5-7 day swings with 3.5-5% stops (2:1 RR maintained, sufficient margin over costs).

**Universe construction matters more than commonly assumed.** Excluding 관리종목, IPOs < 60 days old, stocks with daily volume < 10억 KRW, and price < 3,000 KRW removes the most problematic stocks. Mid-cap (1조-10조 KRW market cap) is the sweet spot for swing trading — sufficient liquidity, meaningful percentage moves, and mix of institutional and retail participation that makes 수급 signals reliable.

**The KOSPI short selling ban (Nov 2023 – Mar 2025) distorted the period**. Any parameters or features trained primarily on this period may be overfit to a market without short seller correction mechanisms. Post-March 2025 data (normal market function restored) is cleaner for strategy development.

In summary: SwingAI should be rebuilt as a regime-conditional system with explicit 수급 weighting, time-based exits, and a SIDEWAYS-specific mean reversion module. The ML gate (AUC 0.6741) is a genuine edge and should be preserved and extended with regime-stratified validation.

---

*Research compiled by Claude Sonnet 4.6 subagent | 2026-05-13*
*Sources: 40+ WebSearch queries across academic papers, Korean financial community, official APIs*
