# Algorithmic Swing Trading: Academic Research & Quantitative Finance

## 1. Momentum Strategies

### Cross-Sectional Momentum (Asian/Emerging Markets)
- Daily momentum in emerging markets: stocks performing well today often continue tomorrow, then REVERSE within a week
- This short-term reversal pattern is critical for Korean swing timing (hold 3-5 days max in high-momentum regime)
- Cross-sectional momentum: rank stocks by recent returns, long top quintile
- Combined momentum + mean reversion outperforms pure momentum in Chinese/Asian markets (directly applicable to KOSPI)

### Time-Series Momentum
- Look-back periods of 1-3 months most effective for Asian markets
- Korean market: weaker cross-sectional momentum vs US (higher retail noise)
- KOSDAQ small-caps: stronger short-term momentum due to theme rotation retail flows

### Momentum Decay
- Emerging market momentum decays faster than developed markets
- Korean retail-driven momentum: strong 1-3 days, weakens by day 5-7
- Implication: exit before 7 trading days in pure momentum plays

## 2. Mean Reversion Strategies

### Statistical Foundations
- Mean reversion confirmed in both developed and emerging markets (GARCH + half-life models)
- Half-life of volatility shocks measurable; Korean stocks tend to revert in 3-10 days
- OBV + RSI divergence = early mean reversion signal

### Pairs Trading / Statistical Arbitrage
- Works best in SIDEWAYS regime (ADX < 20)
- Korean pairs: Samsung Electronics / SK Hynix; POSCO / Hyundai Steel; LG Chem / Samsung SDI
- Cointegration test required; spreads revert when Z-score > 2.0

### Bollinger Band Mean Reversion
- Entry: price touches lower BB + RSI < 35 (Korean-adjusted threshold)
- Exit: price returns to middle BB (20-MA)
- Win rate in sideways: estimated 60-65%
- FAILS in trending markets — must filter with ADX < 20

## 3. Breakout Strategies

### NR7 (Narrow Range 7) Pattern
- Definition: candle with smallest range among last 7 bars
- NR7ID: NR7 that is also an Inside Day ("double compression" — highest probability)
- Historical win rates: 60-76% in Crabel's original futures backtests (pre-1990)
- Recent SPY test: CAGR 7.8%, avg gain 0.27% per trade (marginal for swing)
- Works best on liquid, volatile stocks (KOSDAQ large-cap themes)
- Korean application: NR7 + volume compression + sector momentum alignment

### Volatility Compression Breakouts
- Bollinger Band squeeze (BB width at 6-month low) → anticipate expansion
- Entry: BB squeeze + NR7 + volume < 50% of 20-day avg → explosive move likely
- Direction: confirm with +DI vs -DI, or broader market trend

### Inside Bar Breakout
- Inside bar on daily chart → place orders above high / below low
- Filter: only trade in direction of weekly trend
- Korean note: Inside bars before major earnings / theme announcements unreliable

## 4. Multi-Factor Models for Stock Selection

### Most Important Factors (Academic Consensus)
1. **Price Momentum** (1-3 month return) — strongest factor for swing selection
2. **Volume** (relative volume vs 20-day avg) — confirms momentum validity
3. **Volatility** (ATR percentile) — avoid extremely high or low volatility
4. **Trend Strength** (ADX, slope of 20-MA) — regime filter

### Factor Combinations
- Momentum × Volume = "Smart Momentum" (removes noise-driven moves)
- Trend × Volatility compression = Breakout readiness score
- Korean 수급 factor: Foreign net buy days in last 5 days (high-alpha addition)

## 5. Machine Learning in Swing Trading

### Most Predictive Features (2024 Academic Research)
1. **Stochastic Oscillator (fastK)** — highest importance (0.896-0.928 avg score)
2. **CCI (Commodity Channel Index)** — strong predictor
3. **Bollinger Band position** — consistent across stocks
4. **RSI** — standard but lower standalone importance than stochastic
5. **MACD** — effective for directional bias
6. **Volume ratio** (vs 20-day avg) — validates price signals
7. **Rolling volatility** (7, 14, 21-day windows) — regime feature

### Model Performance Benchmarks
- StockFormer (STL + Self-Attention): 62.39% trend detection accuracy, 30.80% annualized return
- Ensemble (XGBoost + LightGBM + CatBoost + LSTM): best multi-model approach
- Short-term prediction (1 week): technical indicators > fundamental data
- Momentum + RSI: most important features for 1-week horizon stock classification

### Practical ML Integration
- Meta-labeling: train ML to filter which technical signals to trust (already in use: StatAI thr=0.40, AUC=0.6741)
- Feature engineering: compute indicators at multiple windows (7/14/21 days)
- Avoid overfitting: walk-forward validation, regime-stratified testing

## 6. Risk Management

### Drawdown Handling
- Define max drawdown threshold per strategy before live deployment
- Scale down position size after consecutive losses (anti-martingale)
- Regime-based: reduce all positions when market enters HIGH_VOL regime

### Correlation Between Trades
- Korean sector concentration risk: theme stocks (semis, batteries) highly correlated
- Limit exposure to single sector: max 40-50% of portfolio in same theme
- Diversify across: momentum play + mean reversion play + breakout play simultaneously

### Regime-Adjusted Sizing
- BULL + LOW_VOL: full position size
- BULL + HIGH_VOL: 50-70% of normal size
- SIDEWAYS: 30-50% of normal size (smaller, faster exits)
- BEAR: minimal long exposure, protect capital

## 7. Korean Market-Specific Research

### Key Academic Findings on KOSPI/KOSDAQ
- Turn-of-month effect: statistically significant first and last trading days of month have highest positive returns
- Individual investors = noise traders; foreign investors = smart money in Korean market
- Foreign investors consistently exploit anomalies; institutional investors lack return predictive power
- Retail trading 55.7-70% of total volume → creates exploitable behavioral patterns
- KOSDAQ small-caps: 20-30% single-session moves driven by retail theme rotation

### Stochastic + William%R for Korean Indices
- Academic study: stochastic oscillator + William%R applied to US and Korean indices
- Fixed-parameter low-frequency trading system shows consistent alpha in Korean index context
- DQN (Deep Q-Network) agents successfully deployed for high-volume Korean stock trading

## Sources
- [Daily Momentum in Emerging Markets (Princeton)](https://wxiong.mycpanel.princeton.edu/papers/DailyMomentum.pdf)
- [Momentum and Mean Reversion in Chinese Stock Markets](https://www.aof.org.hk/docs/default-source/hkimr/seminars/sem_paper_0_5_wu-paper031231.pdf)
- [Assessing Technical Indicators for ML Stock Prediction (arXiv 2412.15448)](https://arxiv.org/html/2412.15448v1)
- [StockFormer: Swing Trading via STL + Self-Attention (arXiv 2401.06139)](https://arxiv.org/html/2401.06139v1)
- [NR7 Trading Strategy - QuantifiedStrategies](https://www.quantifiedstrategies.com/nr7-trading-strategy/)
- [Algorithmic Trading Stochastic + William%R Korean Index (MDPI)](https://www.mdpi.com/1911-8074/17/3/92)
- [Institutional Investors Trading in Korean Market (MDPI)](https://www.mdpi.com/2071-1050/12/4/1420)
- [Market Participants Behavior Korean Market (ScienceDirect)](https://www.sciencedirect.com/science/article/abs/pii/S0927538X24003743)
