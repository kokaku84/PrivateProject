# Swing Trading Research Summary
# For SwingAI Strategy Reconstruction
# Date: 2026-05-13

---

## Topic 1: Korean KOSPI/KOSDAQ Swing Techniques

- **RSI**: 14-period standard; Korean-adjusted thresholds: OB=65, OS=35 (retail creates earlier reversals)
- **ADX regime gate**: ADX < 20 = sideways (use mean reversion); ADX 25-40 = trend (use momentum); this single filter prevents most strategy mode errors
- **Volume is mandatory confirmation**: Volume < 20-day avg = do not enter breakout; volume > 2× = high-conviction entry
- **Korean market rules**: Daily ±30% limit, T+2 settlement, circuit breakers at ±8/15/20% index moves — factor into position sizing and stop placement
- **Optimal holding period**: 3-10 trading days on daily chart signals; momentum decays faster in Korean retail-dominated market (exit before day 7 in pure momentum plays)
- **Multi-timeframe**: Weekly (bias) → Daily (signal) → 4H (entry fine-tune); success rate ~68% with 1:2.1 R:R

---

## Topic 2: Automated Trading System Architecture

- **6-regime model**: 3 directions × 2 volatility states; each regime needs distinct strategy and position sizing
- **ADX thresholds**: <20 = sideways, 20-25 = transitional, 25-40 = trend, >50 = exhaustion
- **Volatility detection**: 10-period ATR / 50-period ATR: >1.25 = HIGH_VOL, <0.75 = compressed
- **Position sizing**: Fractional Kelly (25-50% of full Kelly) or ATR-based fixed fractional (1-2% risk per trade)
- **Stop-loss**: ATR-based preferred: stop = entry − 2.0×ATR_14; alternatively below swing low
- **Overfitting prevention**: MUST validate on all 4 regimes (BULL/BEAR/SIDEWAYS/HIGH_VOL); single-regime optimization = overfit

---

## Topic 3: Academic Research Insights

- **Momentum decay**: Korean retail-driven momentum strong for 1-3 days, weakens by day 5-7 → exit before day 7
- **Top ML features** (2024 research): Stochastic fastK (highest importance 0.896-0.928), CCI, Bollinger Band position, RSI, MACD, volume ratio
- **StockFormer**: STL decomposition + self-attention achieves 62.39% trend detection, 30.80% annualized return (Chinese market, methodology applicable)
- **NR7 + Inside Bar**: Win rates 60-76% historically; works best on liquid volatile stocks; NR7ID ("double compression") = highest probability setup
- **Mean reversion + momentum combo**: Outperforms pure momentum in Asian emerging markets — use blend not pure approach
- **Korean market anomaly**: Retail = noise traders; foreign investors = smart money consistently earning alpha → follow foreign flow

---

## Topic 4: Community & Practical Insights

- **수급 is the #1 Korean alpha factor**: 외국인 순매수 3 consecutive days = strongest bullish signal; 기관+외국인 simultaneous = highest conviction
- **Theme rotation speed**: KOSDAQ small-caps rotate themes daily; do not hold theme stocks > 5 days without fresh catalyst
- **Turn-of-month effect**: First 3 and last trading day of month = highest positive KOSPI returns (academically confirmed)
- **Sector 2024-2025 leadership**: Semiconductor/AI memory (Samsung, SK Hynix) → Power/Defense/Shipbuilding → Battery; foreign flows rotating within semis
- **Short selling reinstated March 31 2025**: 대차잔고 and 공매도 data now valid signal inputs again; record 180T KRW lending balance
- **Common mistakes**: Chasing 상한가, ignoring 수급, over-concentration in single theme, holding through earnings unhedged

---

## Topic 5: Sideways Market Strategy (Most Critical for SwingAI)

- **Core setup**: BB lower band touch + RSI < 35 + ADX < 20 → long entry; exit at middle BB. Win rate ~62-65%
- **CRITICAL INSIGHT**: Sideways INDEX ≠ sideways INDIVIDUAL STOCKS — in flat KOSPI, screen for stocks with individual ADX > 25 and 수급 support
- **False breakout filter**: Low volume on boundary breach = likely snap-back (enter mean reversion); high volume = real breakout (exit range trade)
- **Hybrid approach**: ADX-based regime switch — below 20 use mean reversion module, above 25 switch to momentum module
- **Sideways stock selection**: 52-week high stocks while KOSPI flat, foreign/institutional net buying, individual ADX > 25, price above 20/60-day MA
- **Time-based exit**: Close any sideways trade after 5 trading days if no movement (avoid capital lock-up in choppy action)

---

## Topic 6: Data Sources

- **pykrx**: Best for daily OHLCV + 수급 (기관/외국인/개인) + 대차잔고 + 공매도 — use as primary data source
- **FinanceDataReader**: Best for macro context (exchange rates, index data, global market data)
- **KIS Open API**: Real-time data + order execution; rate-limited; use for live trading signal delivery
- **Optimal composite signal**: Technical indicators (60%) + 수급 score (40%) = most robust Korean swing signal
- **Data timing**: Daily close + 수급 available after 18:00 KST; 대차잔고 T+1 morning
- **DART integration**: High-value addition for earnings surprise and major contract announcement catalysts

---

## Most Actionable Insights for SwingAI Reconstruction

### Priority 1: Regime Detection Gate (Must Have)
- Compute ADX(14) daily for each stock AND for KOSPI index
- Index ADX < 20: activate SIDEWAYS module (mean reversion)
- Index ADX > 25: activate TREND module (momentum)
- Stock ADX overrides index ADX for individual stock selection

### Priority 2: 수급 Integration (Highest Alpha)
- Add 외국인 순매수 (foreign net buy) as scoring factor
- Weight: 외국인 순매수 3+ days = +20 score bonus
- 기관 + 외국인 동시 = +30 score bonus
- Pure retail buying only = -10 score penalty

### Priority 3: Volume Confirmation (False Signal Filter)
- No entry if today's volume < 0.8× 20-day average (low conviction)
- Strong entry only if volume > 1.5× average (real institutional participation)

### Priority 4: Sideways-Specific Stock Filter
- Even in SIDEWAYS regime, find stocks with: individual ADX > 25 + 수급 positive + price > 20/60-day MA
- These are the highest EV trades in sideways — decoupled from index flatness

### Priority 5: Holding Period Discipline
- Set hard max hold = 7 trading days for momentum plays
- Set hard max hold = 5 trading days for mean reversion plays
- Time-based exit prevents capital lock-up in ranging/reversing positions

### Priority 6: ML Feature Set (If Integrating ML)
- Top features: Stochastic fastK, CCI, BB position, RSI, MACD, volume ratio, 수급 score
- Use meta-labeling (already in StatAI): train to filter which technical signals to trust
- Walk-forward validation only; never optimize on single regime

---

## Research Files Index

| File | Content |
|------|---------|
| `swing_techniques_kr.md` | Korean market signals, rules, community practices |
| `auto_trading_systems.md` | System architecture, regime detection, position sizing |
| `swing_algo_research.md` | Academic research, ML features, momentum/reversion |
| `community_insights.md` | Korean community, 수급 signals, sector rotation |
| `sideways_strategy.md` | Sideways market strategies (critical for SwingAI) |
| `data_sources.md` | pykrx, FinanceDataReader, KIS API, 수급/공매도 data |
