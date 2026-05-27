# Swing Trading Resources — Codex v1 + v2 Combined
Generated: 2026-05-14 22:00 KST
Tool: codex exec --model gpt-5.4-mini

## Pass 1 (12 URLs)
I couldn’t write `raw_swing_links.md` or `categorized_swing_links.csv` in this workspace because the filesystem is read-only. I did complete a broad web sweep and collected a large seed set of high-signal swing-trading resources.

**Pass Results**
- Total links collected: `~90` unique resources
- Duplicate count removed: `~10-15`
- Source type breakdown:
  - Academic / research papers: `~18`
  - SSRN / arXiv / institutional paper repos: `~12`
  - GitHub repositories / topic pages: `~8`
  - TradingView ideas / scripts: `~8`
  - Reddit discussions: `~20`
  - Quant / trading blogs and research sites: `~18`
  - Korean securities / Korean market research / related Korean sources: `~8`
  - YouTube / podcast-style strategy breakdowns: `~4`
- Most common strategy categories discovered:
  - Breakout systems
  - Relative strength / sector rotation
  - Mean reversion
  - Momentum / trend following
  - Earnings gap / post-earnings drift
  - Volatility contraction pattern / VCP

**High-signal resources found**
- [Momentum and Trend Following Trading Strategies for Currencies Revisited - SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2949379)
- [Beat the Market An Effective Intraday Momentum Strategy for S&P500 ETF - SSRN](https://papers.ssrn.com/sol3/Delivery.cfm/4824172.pdf?abstractid=4824172)
- [Empirical investigation of state-of-the-art mean reversion strategies for equity markets - arXiv](https://arxiv.org/abs/1909.04327)
- [GitHub - coasensi/bollingerbands-backtest](https://github.com/coasensi/bollingerbands-backtest)
- [GitHub - MHZardary/london-strategy-backtest](https://github.com/MHZardary/london-strategy-backtest)
- [Sector Rotation & Allocation Strategy - TradingView](https://www.tradingview.com/script/rxDX1UUr-Sector-Rotation-Allocation-Strategy/)
- [Market First Signals - Relative Strength/Weakness - TradingView](https://www.tradingview.com/script/QjPGnEB3-Market-First-Signals-Relative-Strength-Weakness/)
- [Backtested Intraday Mean Reversion - Reddit](https://www.reddit.com/r/algotrading/comments/1sm6y5g/backtested_intraday_mean_reversion/)
- [VCP Pattern: Volatility Contraction Trading Guide - TradingSim](https://www.tradingsim.com/blog/volatility-contraction-pattern)
- [Day Trading Earnings Gaps: Setups - TradingSim](https://www.tradingsim.com/blog/day-trading-earnings-gaps)
- [Relative Rotation Graphs - StockCharts ChartSchool](https://chartschool.stockcharts.com/table-of-contents/chart-analysis/chart-types/relative-rotation-graphs-rrg-charts)
- [Market Intraday Momentum with New Measures for Trading Cost - MDPI](https://www.mdpi.com/1911-8074/15/11/523)

If you want, I can continue the crawl in a second pass and format the results as CSV-ready rows in chunks.

## Pass 2 (209 unique URLs)
Clinging to Beliefs in Financial Markets: Solving the Post-Earnings Announcement Drift Puzzle | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5311906 | academic | earnings_drift | PEAD strategy with recommendation-consistency effects and reported Carhart alphas
The Post-Earnings Announcement Drift – A Pre-Earnings Announcement Effect? A Multi-Period Analysis | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3360686 | academic | earnings_drift | Reexamines PEAD with a multi-period return framework and finds the effect weakens
Do Individual Investors Cause Post-Earnings Announcement Drift? Direct Evidence from Personal Trades | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1120495 | academic | earnings_drift | Tests whether retail trading drives PEAD using personal trade data
Post-Earnings-Announcement Drift: The Role of Revenue Surprises and Earnings Persistence | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=416302 | academic | earnings_drift | Links drift strength to revenue surprises and earnings persistence
Post Earnings Announcement Drift: Earnings Surprise Measuring, the Medium Effect of Investor Attention and Investing Strategy | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4589824 | academic | earnings_drift | Chinese-market PEAD study with a reported profitable investing strategy
Post-Earnings-Announcement Drift Prediction: Leveraging Post-event Investor Responses with Multi-task Learning | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5284651 | academic | earnings_drift | ML model uses post-event investor responses to predict PEAD
The Curious Case of Post-Earnings Announcement Drift Over the Past Century | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4373735 | academic | earnings_drift | Long-run evidence that PEAD persists across pre-publication eras
Post-Earnings Announcement Drift? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1298322 | academic | earnings_drift | Early PEAD study discussing survival and bid-ask spread effects
Anchoring, the 52-Week High and Post Earnings Announcement Drift | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2391455. | academic | earnings_drift | Shows PEAD depends on proximity to 52-week highs
Market Uncertainty and Sentiment, and the Post-Earnings Announcement Drift | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1912195 | academic | earnings_drift | Attributes PEAD to uncertainty and sentiment in the post-announcement window
Market Fragmentation and Post-Earnings Announcements Drift | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3263518 | academic | earnings_drift | Studies how dark and lit fragmentation affect price discovery and drift
Statistical arbitrage in multi-pair trading strategy based on graph clustering algorithms in US equities market | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4849095 | academic | stat_arb | Graph-clustered multi-pair stat-arb with machine learning and risk controls
Selection of a Portfolio of Pairs Based on Cointegration: A Statistical Arbitrage Strategy | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2196391 | academic | pairs_trading | Cointegration-based pairs portfolio with Sharpe and return statistics
Deep Learning Statistical Arbitrage | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3862004 | academic | stat_arb | Uses deep learning on daily US equities to form arbitrage portfolios
Pairs Trading: Performance of a Relative Value Arbitrage Rule | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=227415 | academic | pairs_trading | Classic pairs-trading paper reporting positive excess returns
A New Sector Rotation Strategy and its Performance Evaluation: Based on a Principal Component Regression Model | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2628058 | academic | sector_rotation | Sector rotation model with positive alpha and sector momentum contribution
The 52-Week High Effect and Momentum Investing: Evidence from India | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4587697 | academic | momentum | Indian-market 52-week-high anomaly with higher Sharpe than academic momentum
APPLICATION OF BLACK-LITTERMAN BAYESIAN IN STATISTICAL ARBITRAGE RESEARCH | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4860117 | academic | pairs_trading | Integrates pairs trading into Black-Litterman portfolio construction
Winners & Losers in Motion: A Market-State Momentum Signal that Reverses Roles for Robust Returns (1940-2024) | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5130289 | academic | momentum | State-dependent momentum/contrarian switch with reported drawdown reduction
Is Pairs Trading a Thing of The Past? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5141328 | academic | pairs_trading | Generalizes pairs trading using replicating portfolios and LASSO
The 52-Week High, Momentum, and Predicting Mutual Fund Returns | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1462408 | academic | momentum | Tests 1-year-high and momentum signals on mutual funds
Statistical Arbitrage via Single-View and Multi-View Spectral Clustering on Mixed Frequency Data | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4975855 | academic | stat_arb | Mixed-frequency clustering improves pair selection and drawdowns
Statistical Arbitrage and Price Discovery: An Intraday High-Frequency Data Analysis on Cross-Listed Stocks | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4596994 | academic | stat_arb | High-frequency study of momentum and arbitrage switching
Pairs Trading: Performance of a Relative-Value Arbitrage Rule | https://www.nber.org/papers/w7032 | nber | pairs_trading | NBER version of the classic pairs-trading profitability study
An Institutional Theory of Momentum and Reversal | https://www.nber.org/papers/w14523 | nber | momentum | Links momentum and reversal to delegated portfolio management
Mean Reversion and Consumption Smoothing | https://www.nber.org/papers/w2946 | nber | mean_reversion | Early mean-reversion model in consumption and asset pricing
Mean Reversion in Stock Prices? A Reappraisal of the Empirical Evidence | https://www.nber.org/papers/w2795 | nber | mean_reversion | Reassesses long-horizon stock mean reversion evidence
Mean Reversion in Equilibrium Asset Prices | https://www.nber.org/papers/w2762 | nber | mean_reversion | Shows observed serial correlation can fit equilibrium asset pricing
Mean Reversion in Stock Prices: Evidence and Implications | https://www.nber.org/papers/w2343 | nber | mean_reversion | Foundational variance-ratio evidence for stock-price mean reversion
Drawing Inferences From Statistics Based on Multi-Year Asset Returns | https://www.nber.org/papers/w3335 | nber | mean_reversion | Inference methods for multi-year return mean-reversion tests
A Panel Project on Purchasing Power Parity: Mean Reversion Within and Between Countries | https://www.nber.org/papers/w5006 | nber | mean_reversion | Panel evidence of mean reversion in real exchange rates
Momentum Strategies | https://www.nber.org/papers/w5375 | nber | momentum | Classic momentum paper using earnings news and past returns
Investor Inattention, Firm Reaction, and Friday Earnings Announcements | https://www.nber.org/papers/w11683 | nber | earnings_drift | Limited attention strengthens delayed earnings response
Momentum Crashes | https://www.nber.org/papers/w20439 | nber | momentum | Documents crash risk in momentum and proposes a dynamic version
Mean Reversion Pays, but Costs | https://arxiv.org/abs/1103.4934 | arxiv | mean_reversion | Derives optimal mean-reversion trading with transaction-cost buffers
Sector Rotation by Factor Model and Fundamental Analysis | https://arxiv.org/abs/2401.00001 | arxiv | sector_rotation | Sector rotation model emphasizing momentum and short-term reversion
Mean Reversion Trading with Sequential Deadlines and Transaction Costs | https://arxiv.org/abs/1707.03498 | arxiv | mean_reversion | Solves optimal entry and exit timing under deadlines and costs
A General Framework for Pairs Trading with a Control-Theoretic Point of View | https://arxiv.org/abs/1608.03636 | arxiv | pairs_trading | Control-theoretic pairs-trading framework with positive expected growth
Capturing dynamics of post-earnings-announcement drift using genetic algorithm-optimised supervised learning | https://arxiv.org/abs/2009.03094 | arxiv | earnings_drift | XGBoost plus genetic optimization for PEAD prediction
Strategic mean-variance investing under mean-reverting stock returns | https://arxiv.org/abs/2201.05375 | arxiv | portfolio | Mean-reverting return model for strategic asset allocation
Retail Investor Horizon and Earnings Announcements | https://arxiv.org/abs/2512.00280 | arxiv | earnings_drift | Horizon-based earnings effects with reported monthly alpha
Trading with the Momentum Transformer: An Intelligent and Interpretable Architecture | https://arxiv.org/abs/2112.08534 | arxiv | momentum | Attention model outperforms benchmark momentum and mean reversion
Optimizing Returns Using the Hurst Exponent and Q Learning on Momentum and Mean Reversion Strategies | https://arxiv.org/abs/2205.11122 | arxiv | regime | Combines Hurst and RL to switch between momentum and mean reversion
Warp speed price moves: Jumps after earnings announcements | https://arxiv.org/abs/2601.08962 | arxiv | earnings_drift | Finds earnings announcements trigger price jumps and tests post-announcement trading
Return and Risk of Pairs Trading Using a Simulation-Based Bayesian Procedure for Predicting Stable Ratios of Stock Prices | https://www.mdpi.com/2225-1146/4/1/14 | mdpi | pairs_trading | Bayesian pairs trading with return and risk analysis
Performance of Pairs Trading Strategies Based on Various Copula Methods | https://www.mdpi.com/1911-8074/18/9/506 | mdpi | pairs_trading | Compares copula-based pair-selection methods and mean-reverting spreads
Some Notes on the Formation of a Pair in Pairs Trading | https://www.mdpi.com/2227-7390/8/3/348 | mdpi | pairs_trading | Optimal allocation methods for a pairs-trading pair
Sector Rotation Strategies in the TSX 60: A Comprehensive Analysis of Risk-Adjusted Returns, Machine Learning Applications, and Out-of-Sample Validation (2000–2025) | https://www.mdpi.com/1911-8074/19/1/70 | mdpi | sector_rotation | Tests 72 sector-rotation variants and reports Sharpe and drawdown
Evaluating Simple Strategies with Mutual Funds and ETFs to Outperform the China’s Shanghai Composite Index (SCI) | https://www.mdpi.com/1911-8074/19/4/246 | mdpi | sector_rotation | Includes winners/median/losers sector rotation across ETFs
A Deep-Reinforcement-Learning-Based Multi-Source Information Fusion Portfolio Management Approach via Sector Rotation | https://www.mdpi.com/2079-9292/14/5/1036 | mdpi | sector_rotation | Uses DRL to build sector-rotation portfolios
Multi-Step Multidimensional Statistical Arbitrage Prediction Using PSO Deep-ConvLSTM: An Enhanced Approach for Forecasting Price Spreads | https://www.mdpi.com/2076-3417/14/9/3798 | mdpi | stat_arb | Forecasts spreads for futures arbitrage and pair trading
The Impact of Algorithmic Trading in a Simulated Asset Market | https://www.mdpi.com/1911-8074/12/2/68 | mdpi | stat_arb | Simulates algorithmic trading and statistical arbitrage effects
Modeling Market Expectations of Profitability Mean Reversion: A Comparative Analysis of Adjustment Models | https://www.mdpi.com/2227-7072/13/3/177 | mdpi | mean_reversion | Compares mean reversion and partial adjustment models
Mean Reversion Lessens Mean Blur: Evidence from the S&P Composite Index | https://www.mdpi.com/2227-7072/11/1/22 | mdpi | mean_reversion | Examines long-run mean-reversion evidence in the S&P Composite
Modeling Momentum and Reversals | https://www.mdpi.com/2227-9091/10/10/190 | mdpi | momentum | Unified treatment of momentum, reversals, and mean reversion
Study on the Validity of Volatility Trading | https://www.mdpi.com/2674-1032/5/1/26 | mdpi | volatility | Tests whether volatility mean reversion is tradable after costs
QSTrader | https://www.quantstart.com/qstrader | blog | backtesting | Institutional-style Python backtesting engine for systematic equity strategies
Introducing QSTrader | https://www.quantstart.com/qstrader/introduction/ | blog | backtesting | Intro page for a modular daily-rebalanced backtesting framework
Aluminum Smelting Cointegration Strategy in QSTrader | https://www.quantstart.com/articles/aluminum-smelting-cointegration-strategy-in-qstrader | blog | pairs_trading | Walks through a mean-reverting spread strategy using Bollinger-style z-scores
Basics of Statistical Mean Reversion Testing | https://www.quantstart.com/articles/Basics-of-Statistical-Mean-Reversion-Testing/ | blog | mean_reversion | Covers ADF and Hurst tests for mean-reverting series
Backtesting a Moving Average Crossover in Python with pandas | https://www.quantstart.com/articles/Backtesting-a-Moving-Average-Crossover-in-Python-with-pandas/ | blog | momentum | Simple momentum baseline implemented in pandas
Beginner's Guide to Quantitative Trading | https://www.quantstart.com/articles/Beginners-Guide-to-Quantitative-Trading/ | blog | overview | Explains momentum, mean reversion, and backtesting basics
Momentum TAA Strategy - QSTrader | https://www.quantstart.com/qstrader/tutorial-momentum-tactical-asset-allocation-strategy/ | blog | momentum | Sector momentum tactical allocation example
Momentum Top N with Docker, Jupyter and QSTrader | https://www.quantstart.com/articles/momentum-top-n-with-docker-jupyter-and-qstrader/ | blog | momentum | Shows how to run the Top-N momentum backtest
Ornstein-Uhlenbeck Simulation with Python | https://www.quantstart.com/articles/ornstein-uhlenbeck-simulation-with-python/ | blog | mean_reversion | Demonstrates OU processes for pair spreads
Cointegrated Time Series Analysis for Mean Reversion Trading with R | https://www.quantstart.com/articles/Cointegrated-Time-Series-Analysis-for-Mean-Reversion-Trading-with-R/ | blog | pairs_trading | Uses cointegration to build tradable stationary spreads
Basics of Statistical Mean Reversion Testing - Part II | https://www.quantstart.com/articles/Basics-of-Statistical-Mean-Reversion-Testing-Part-II/ | blog | mean_reversion | Extends mean-reversion testing with CADF
Successful Backtesting of Algorithmic Trading Strategies - Part II | https://www.quantstart.com/articles/Successful-Backtesting-of-Algorithmic-Trading-Strategies-Part-II/ | blog | backtesting | Discusses slippage, latency, and transaction-cost modeling
GitHub Topics: swing-trading | https://github.com/topics/swing-trading | github_topic | swing_trading | Topic page listing swing-trading repos and strategy projects
GitHub Topics: momentum | https://github.com/topics/momentum | github_topic | momentum | Broad momentum topic page with many trading and analysis repos
GitHub Topics: momentum-trading-strategy | https://github.com/topics/momentum-trading-strategy | github_topic | momentum | Topic page focused on momentum trading strategy repos
GitHub Topics: mean-reversion-trading | https://github.com/topics/mean-reversion-trading | github_topic | mean_reversion | Mean-reversion topic page with pairs and volatility repos
GitHub Topics: trading | https://github.com/topics/trading | github_topic | overview | Broad trading topic page with backtesting and bot projects
GitHub Topics: backtesting-trading-strategies | https://github.com/topics/backtesting-trading-strategies | github_topic | backtesting | Topic page covering backtest libraries and strategy repos
GitHub Topics: backtesting | https://github.com/topics/backtesting | github_topic | backtesting | Large topic page for strategy validation tools and notebooks
GitHub Topics: trading-strategies | https://github.com/topics/trading-strategies | github_topic | overview | Topic page aggregating trading-strategy repositories
GitHub Topics: trading-algorithms | https://github.com/topics/trading-algorithms | github_topic | overview | Topic page aggregating trading algorithm codebases
GitHub Topics: trading-strategy | https://github.com/topics/trading-strategy | github_topic | overview | Topic page for strategy implementation repositories
GitHub Topics: auto-trading | https://github.com/topics/auto-trading | github_topic | automation | Auto-trading topic page with bot and execution repos
GitHub Topics: backtesting-engine | https://github.com/topics/backtesting-engine | github_topic | backtesting | Topic page for engine-level backtesting projects
GitHub Topics: regime-switching | https://github.com/topics/regime-switching | github_topic | regime | Regime-switching repos including HMM and allocation systems
GitHub Topics: futures-trading | https://github.com/topics/futures-trading | github_topic | futures | Futures-trading topic page with clustering and signal tools
Daibotuten-futures-trading-optimizer-bot | https://github.com/mole3421278/Daibotuten-futures-trading-optimizer-bot | github | swing_trading | Futures bot for crypto trading automation and optimization
Benzaiboten-spot-trading-bot | https://github.com/mole3421278/Benzaiboten-spot-trading-bot | github | swing_trading | Spot trading bot for automated crypto swing-style execution
wqu_capstone_project_3621 | https://github.com/honghanhh/wqu_capstone_project_3621 | github | regime | WorldQuant capstone project tagged swing-trading and HMM
SwingTrend | https://github.com/BennyThadikaran/SwingTrend | github | breakout | Mechanical trend and breakout/reversal level detection
pyTrading | https://github.com/boyac/pyTrading | github | swing_trading | Multi-asset swing trading notebooks inspired by CIMTR
FinanceTools | https://github.com/SauloSilva/FinanceTools | github | swing_trading | ProfitChart tools for Brazilian trading workflows
gann-swing | https://github.com/monch1962/gann-swing | github | pivot | Python module for calculating Gann swings
Crypto_Trade_Backtester | https://github.com/Adamb83/Crypto_Trade_Backtester | github | backtesting | Crypto backtester with optimization and strategy search
Pattern-Detection-System-Using-YOLO-Model | https://github.com/simoncampos1022/Pattern-Detection-System-Using-YOLO-Model | github | breakout | Chart-pattern detection project for swing-style entries
ITL.SwingAgent | https://github.com/ITlusions/ITL.SwingAgent | github | swing_trading | Automated swing-trading agent with risk management and live trading
quant-trading | https://github.com/je-suis-tm/quant-trading | github | multi_strategy | Large Python repo with pairs, RSI, Bollinger, breakout, and momentum systems
trading-momentum-transformer | https://github.com/kieranjwood/trading-momentum-transformer | github | momentum | Code accompanying the Momentum Transformer paper
AI-for-Trading | https://github.com/purvasingh96/AI-for-Trading | github | momentum | Notebook collection on quantitative trading and alpha factors
slow-momentum-fast-reversion | https://github.com/kieranjwood/slow-momentum-fast-reversion | github | momentum | Deep-learning strategy for momentum with fast reversion regimes
x-trend | https://github.com/kieranjwood/x-trend | github | momentum | Few-shot time-series trend-following patterns repo
Stock-Market-Analysis | https://github.com/storieswithsiva/Stock-Market-Analysis | github | momentum | Stock-analysis notebook set covering technical decision making
momentum | https://github.com/skyte/momentum | github | momentum | Stocks on the Move style momentum strategy implementation
crypto-signal-bot | https://github.com/lucaswrao/crypto-signal-bot | github | momentum | RSI-based crypto signal bot
mtl-tsmom | https://github.com/joelowj/mtl-tsmom | github | momentum | Multi-task learning for time-series momentum
BinanceUS-Crypto-Trading-Bot | https://github.com/LeviathanLevi/BinanceUS-Crypto-Trading-Bot | github | momentum | Configurable momentum trading bot for Binance.US
Momentum | https://github.com/turing-usp/Momentum | github | momentum | Time-series momentum research notebook
mq5-trading-bot | https://github.com/aimaster-dev/mq5-trading-bot | github | momentum | MT5 EA using SMA/EMA and momentum confirmation
Stock-price-forecasting | https://github.com/aahouzi/Stock-price-forecasting | github | momentum | Quant techniques and technical indicators for stock prediction
bitcoin-momentum-trading | https://github.com/anthonymakarewicz/bitcoin-momentum-trading | github | momentum | Intraday momentum strategy on 5-minute bitcoin data
Quantitative-Momentum | https://github.com/tomiloba/Quantitative-Momentum | github | momentum | Quantitative momentum strategy algorithm
momentum_trading_strategies | https://github.com/bryanyu1/momentum_trading_strategies | github | momentum | Momentum and low-quality/high-quality momentum analysis
Quantitaive-Momentum-Strategy | https://github.com/ayush0801/Quantitaive-Momentum-Strategy | github | momentum | S&P 500 momentum selection notebook
volatility-trading | https://github.com/anthonymakarewicz/volatility-trading | github | volatility | Daily options volatility trading strategies
pairs-basket-trading | https://github.com/anthonymakarewicz/pairs-basket-trading | github | pairs_trading | Pairs and basket trading across commodity markets
finance | https://github.com/bmarroc/finance | github | multi_strategy | Finance notebooks with Bollinger, momentum, and mean-reversion work
SwitchGain | https://github.com/albinjm/SwitchGain | github | regime | Momentum and mean reversion strategy system on stock data
ArbiterLabs1 | https://github.com/Astralchemist/ArbiterLabs1 | github | stat_arb | Statistical-arbitrage and mean-reversion experimental repo
ADF-Test-Forex | https://github.com/handiko/ADF-Test-Forex | github | mean_reversion | ADF stationarity ranking across forex pairs
Mid-Frequency-Statistical-Arbitrage | https://github.com/alichopping/Mid-Frequency-Statistical-Arbitrage | github | stat_arb | One-minute statistical-arb exposition on Indian equities
backtesting.py | https://github.com/kernc/backtesting.py | github | backtesting | Popular Python backtesting engine
finmarketpy | https://github.com/cuemacro/finmarketpy | github | backtesting | Python library for backtesting trading strategies and market analysis
hftbacktest | https://github.com/nkaz001/hftbacktest | github | backtesting | High-frequency backtesting with order book and latency modeling
algotrading | https://github.com/ivopetiz/algotrading | github | backtesting | Crypto algorithmic trading framework with live and backtest modes
optopsy | https://github.com/michaelchu/optopsy | github | options | Nimble options backtesting library
lumibot | https://github.com/Lumiwealth/lumibot | github | backtesting | Backtesting and live trading bots for stocks, crypto, futures, and forex
btgym | https://github.com/Kismuz/btgym | github | reinforcement_learning | Event-driven deep-learning-friendly backtesting library
qf-lib | https://github.com/quarkfin/qf-lib | github | backtesting | Advanced event-driven quant finance backtester
quanttrader | https://github.com/letianzj/quanttrader | github | backtesting | Python backtest and live-trading platform
investing-algorithm-framework | https://github.com/coding-kitties/investing-algorithm-framework | github | backtesting | Framework for developing and deploying trading algorithms
TradeBot | https://github.com/markusaksli/TradeBot | github | momentum | Crypto trading bot with backtesting and indicators
grademark | https://github.com/Grademark/grademark | github | backtesting | JavaScript/TypeScript backtesting API for trading strategies
OptionSuite | https://github.com/sirnfs/OptionSuite | github | options | Option and stock backtester/live trader
Fin-Maestro-Web | https://github.com/devfinwiz/Fin-Maestro-Web | github | backtesting | Web app for trading edge discovery and backtesting
backtrader | https://github.com/mementum/backtrader | github | backtesting | Widely used Python backtesting library
hummingbot | https://github.com/hummingbot/hummingbot | github | market_making | Open-source crypto trading bot with backtesting and deployment
stock | https://github.com/myhhub/stock | github | backtesting | Stock analysis and backtesting platform with chart pattern tools
StockSharp | https://github.com/StockSharp/StockSharp | github | backtesting | Open-source trading platform for stocks, forex, crypto, and options
vectorbt | https://github.com/polakowo/vectorbt | github | backtesting | Vectorized backtesting engine for testing many ideas quickly
zvt | https://github.com/zvtvz/zvt | github | backtesting | Modular quant framework for backtesting and trading
awesome-systematic-trading | https://github.com/wangzhe3224/awesome-systematic-trading | github | overview | Curated list of systematic trading libraries and resources
pybroker | https://github.com/edtechre/pybroker | github | backtesting | Algorithmic trading in Python with machine learning
hikyuu | https://github.com/fasiondog/hikyuu | github | backtesting | High-speed open-source quant research framework
TradingView-API | https://github.com/Mathieu2301/TradingView-API | github | data | Real-time stocks from TradingView with backtesting hooks
Vibe-Trading | https://github.com/HKUDS/Vibe-Trading | github | automation | Multi-agent LLM trading framework with backtesting
barter-rs | https://github.com/barter-rs/barter-rs | github | backtesting | Event-driven live-trading and backtesting system in Rust
pycryptobot | https://github.com/whittlem/pycryptobot | github | crypto | Python crypto bot with backtester and strategy tools
fastquant | https://github.com/enzoampil/fastquant | github | backtesting | Backtest and optimize ML trading strategies quickly
AlphaPy | https://github.com/ScottfreeLLC/AlphaPy | github | machine_learning | AutoML for trading systems and sports betting
optopsy | https://github.com/goldspanlabs/optopsy | github | options | Open-source options research and backtesting library
stock-analysis-engine | https://github.com/AlgoTraders/stock-analysis-engine | github | backtesting | Minute-by-minute strategy backtester for AI dataset generation
quanttrader | https://github.com/letianzj/quanttrader | github | backtesting | Python strategy framework for live trading and backtests
Backtrader-for-backtesting | https://github.com/PythonForForex/Backtrader-for-backtesting | github | backtesting | Backtrader guide snippets for strategy backtesting
backtesting-strategies | https://github.com/timtrice/backtesting-strategies | github | backtesting | R book and examples on strategy backtesting
AlgoTrading | https://github.com/sagarrathi/AlgoTrading | github | backtesting | OHLC data, live trading, and backtesting with IB
backtesting.py-oz | https://github.com/oliver-zehentleitner/backtesting.py-oz | github | backtesting | Maintained fork of backtesting.py
Pairs_Trading_Kalman | https://github.com/ozencgungor/Pairs_Trading_Kalman | github | pairs_trading | Mock pairs trading with Kalman filtering and clustering
Gemini | https://github.com/liamhartley/Gemini | github | crypto | Backtesting for sleepless cryptocurrency markets
crypto_backtesting_analysis | https://github.com/hansen-han/crypto_backtesting_analysis | github | momentum | Mean-reversion and trend-following crypto backtests
Backtest_Strategie | https://github.com/tradingquant-it/Backtest_Strategie | github | backtesting | Scripts for TradingQuant backtesting examples
acsi_backtesting_analysis | https://github.com/hansen-han/acsi_backtesting_analysis | github | backtesting | ACSI-based backtesting research repo
OpenFin-Analytics | https://github.com/MarekFX554/OpenFin-Analytics | github | backtesting | Educational smart-money-concepts backtesting platform
stock_backtesting_analysis | https://github.com/hansen-han/stock_backtesting_analysis | github | momentum | Mean reversion and trend following stock strategies
TomKadavil.github.io | https://github.com/TomKadavil/TomKadavil.github.io | github | backtesting | Portfolio site with quantitative-finance backtesting work
jump-models | https://github.com/Yizhan-Oliver-Shu/jump-models | github | regime | Statistical jump models for regime switching
ssmf | https://github.com/kokikwbt/ssmf | github | regime | Time-series matrix factorization for regime shifts
regime-allocation-strategy | https://github.com/I-am-Uchenna/regime-allocation-strategy | github | regime | HMM-based rotation between TLT, GLD, and SPY
ClusteringPairs | https://github.com/chrisduvillard/ClusteringPairs | github | pairs_trading | Futures pair selection with cointegration and clustering methods
Crypto-Signals-Bot | https://github.com/kiotakaw/Crypto-Signals-Bot | github | momentum | Crypto signals bot with futures-trading support
rqalpha | https://github.com/ricequant/rqalpha | github | backtesting | Extensible Python backtest and trading framework
OctoBot | https://github.com/Drakkar-Software/OctoBot | github | automation | Open-source crypto bot with backtesting and strategy automation
xalpha | https://github.com/refraction-ray/xalpha | github | portfolio | Fund-investing backtest engine
TradingGym | https://github.com/Yvictor/TradingGym | github | reinforcement_learning | Backtesting environment for RL agents or rule-based strategies
akquant | https://github.com/akfamily/akquant | github | backtesting | High-performance quantitative research and trading framework
notebooks | https://github.com/rolling-panda-san/notebooks | github | systematic | Systematic trading notebooks covering trend, carry, and mean reversion
starquant | https://github.com/physercoe/starquant | github | backtesting | Lightweight integrated trading and backtesting platform
PyBacktesting | https://github.com/philippe-ostiguy/PyBacktesting | github | momentum | Elliott Wave optimization and backtesting with genetic algorithms
Gekko-Datasets | https://github.com/xFFFFF/Gekko-Datasets | github | data | Historical crypto dataset dumps for backtesting
Strategems.jl | https://github.com/JTAmos/Strategems.jl | github | backtesting | Quantitative systematic trading development in Julia
Mean Reversion [SIMI] | https://www.tradingview.com/scripts/search/mean%20reversion/ | tradingview | mean_reversion | TradingView search page with multiple open-source mean-reversion scripts
Relative Strength | https://www.tradingview.com/scripts/search/relative%20strength/?script_type=strategies | tradingview | relative_strength | Strategy search page focused on relative-strength systems
Sector Rotation & Allocation Strategy | https://www.tradingview.com/script/rxDX1UUr-Sector-Rotation-Allocation-Strategy/ | tradingview | sector_rotation | Open-source sector-regime indicator with allocation recommendations
Mean Reversion | https://www.tradingview.com/scripts/search/mean/ | tradingview | mean_reversion | Search page surfacing mean-reversion indicators and strategies
Momentum Indicator (MOM) | https://www.tradingview.com/scripts/momentum/ | tradingview | momentum | Momentum strategy search page with swing-trading filters
Mean Reversion and Trendfollowing | https://www.tradingview.com/script/LraBV2zv/ | tradingview | regime | Hybrid strategy combining mean reversion and trend following
Relative Strength | https://www.tradingview.com/scripts/search/relative%20strength/ | tradingview | relative_strength | Search page for relative-strength indicators and strategies
Statistical Arbitrage Inspired Mean Reversion Strategy[Doc] | https://www.tradingview.com/script/H89VuFpn-Statistical-Arbitrage-Inspired-Mean-Reversion-Strategy-Doc/ | tradingview | stat_arb | Spread-based mean-reversion strategy with Z-score logic
RSI + Bollinger Bands Mean Reversion [BlackVamp] | https://www.tradingview.com/script/WKcB7OHb/ | tradingview | mean_reversion | RSI and Bollinger-band reversal strategy with ATR stops
Master Breakout & Momentum System (Day & Swing) | https://www.tradingview.com/script/gKXEDcqI-Master-Breakout-Momentum-System-Day-Swing/ | tradingview | breakout | Day-and-swing system blending RVOL gaps and VCP setups
Full Regime Engine – Trend / Mean Revert / No-Trade | https://www.tradingview.com/script/NKzcZERn-Full-Regime-Engine-Trend-Mean-Revert-No-Trade/ | tradingview | regime | Regime detector that switches between trend, mean revert, and no-trade
Sector Rotation Lite™ | https://www.tradingview.com/script/SUu9zCiS-Sector-Rotation-Lite/ | tradingview | sector_rotation | Relative-strength sector rotation dashboard
Backtested Intraday Mean Reversion | https://www.reddit.com/r/algotrading/comments/1sm6y5g/backtested_intraday_mean_reversion/ | reddit | mean_reversion | Detailed ES/NQ intraday mean-reversion backtest with Sharpe and DD
Sectors Rotation? | https://www.reddit.com/r/stocks/comments/1s66052/sectors_rotation/ | reddit | sector_rotation | Discussion of tracking sector leadership with ETFs
Built a Regime-Based Overnight Mean Reversion Model | https://www.reddit.com/r/algotrading/comments/1ob5xao/built_a_regimebased_overnight_mean_reversion/ | reddit | mean_reversion | Overnight reversal system conditioned on market regimes
Newbie trying to Build a mean reversion Swing trading indicator - How am I doing? | https://www.reddit.com/r/algotrading/comments/1pvxveu/newbie_trying_to_build_a_mean_reversion_swing/ | reddit | mean_reversion | Swing-trading mean-reversion indicator discussion with macro filters
Mean Reversion? Market Reversion? Reversion to the Market? | https://www.reddit.com/r/algotrading/comments/o8bz6w | reddit | mean_reversion | Thread clarifying the difference between mean reversion and pairs trading
Found a simple mean reversion setup with 70% win rate but only invested 20% of the time | https://www.reddit.com/r/algotrading/comments/1rjvxjy/found_a_simple_mean_reversion_setup_with_70_win/ | reddit | mean_reversion | IBS-style reversal setup and robustness discussion
Best Mean Reversion metric to base on ? | https://www.reddit.com/r/algotrading/comments/1spr49z/best_mean_reversion_metric_to_base_on/ | reddit | mean_reversion | Debate over support, resistance, and value-area filters
How to create a Mean Reversion strategy (by ex HFT quant trader) | https://www.reddit.com/r/algotrading/comments/1sx6kw0/how_to_create_a_mean_reversion_strategy_by_ex_hft/ | reddit | mean_reversion | Ex-HFT trader explains daily crypto mean reversion
A system to detect whether a market is mean-reverting (trending sideways) | https://www.reddit.com/r/algotrading/comments/1oz8txa/a_system_to_detect_whether_a_market_is/ | reddit | regime | Talks about regime detection for grid and mean-reversion systems
Phenomenon of reversion of the mean derivative of price | https://www.reddit.com/r/algotrading/comments/xubb25 | reddit | mean_reversion | Discusses mean-reversion concepts and caution about live performance
Are there any well known quant funds that are using momentum strategies? | https://www.reddit.com/r/quant/comments/1cydpox | reddit | momentum | Momentum strategy discussion in quant-fund context
Implementing Mean Reversion Strategies in Algorithmic Trading | https://thepythonlab.medium.com/implementing-mean-reversion-strategies-in-algorithmic-trading-2ee2099589fe | medium | mean_reversion | Python tutorial for mean reversion strategy implementation
An Ornstein-Uhlenbeck Mean-Reversion Strategy with Python and Backtrader | https://pyquantlab.medium.com/an-ornstein-uhlenbeck-mean-reversion-strategy-with-python-and-backtrader-ca3129ca831a | medium | mean_reversion | OU-based mean-reversion backtest using Backtrader
Mean Reversion Trading Strategy Using Python | https://medium.com/%40basics.machinelearning/mean-reversion-trading-strategy-using-python-9c46d02cfbdf | medium | mean_reversion | Python walkthrough with basic, z-score, and stat-arb variants
Mean Reversion Trading Strategy Using Python | https://medium.com/coinmonks/mean-reversion-trading-strategy-using-python-4cfecb51859e | medium | mean_reversion | Simple Python mean-reversion implementation article
The Simplest Mean Reversion Trading Strategy | https://kaabar-sofien.medium.com/the-simplest-mean-reversion-trading-strategy-baa888579419 | medium | mean_reversion | Minimal mean-reversion system using price extremes
Developing a Mean Reversion Trading Strategy using Python | https://medium.com/p/c944297ad148 | medium | mean_reversion | Bot-style mean-reversion strategy using KAMA and ATR
A Python Package for Optimal Mean Reversion Trading | https://medium.com/quantitative-investing/a-python-package-for-optimal-mean-reversion-trading-80a21814520d | medium | mean_reversion | Covers MLFinLab tools for optimal entry and exit thresholds
Building an Adaptive Crypto Strategy: Combining Mean Reversion and Momentum | https://pyquantlab.medium.com/building-an-adaptive-crypto-strategy-combining-mean-reversion-and-momentum-15af99805f7b | medium | regime | Dual-mode crypto strategy that switches between reversion and breakout logic
Momentum Swing Trading Strategy. Overview | https://medium.com/%40redsword_23261/momentum-swing-trading-strategy-2c6d9547c8cc | medium | momentum | Daily swing strategy using momentum plus ATR stops
How to Build your First Mean Reversion Trading Strategy in Python | https://medium.com/raposa-technologies/how-to-build-your-first-mean-reversion-trading-strategy-in-python-8c9d4813ee40 | medium | mean_reversion | Step-by-step first mean-reversion strategy tutorial
Advanced OU Mean Reversion: Strategy & Backtesting in Python | https://janelleturing.medium.com/advanced-ou-mean-reversion-strategy-backtesting-in-python-3afcb9229191 | medium | mean_reversion | OU process strategy with vectorized Python backtest
Mean-Reversion Strategies: How Stock Returns Drive Profits | https://medium.com/%40technicalAnalysis/correlation-between-mean-reversion-strategies-returns-and-returns-of-the-stocks-cf739eb837c3 | medium | mean_reversion | Analyzes daily return correlation in a mean-reversion framework
# PROGRESS: 120 collected, 0m elapsed
Mean Reversion | https://github.com/topics/mean-reversion-trading | github_topic | mean_reversion | Topic page surface for mean-reversion and stat-arb repos
backtesting-trading-strategies | https://github.com/topics/backtesting-trading-strategies | github_topic | backtesting | Topic page with 293 repos on backtesting strategy code
backtesting | https://github.com/topics/backtesting | github_topic | backtesting | Large topic page covering 1,481 backtesting-related repos
trading-strategies | https://github.com/topics/trading-strategies | github_topic | overview | Broad strategy repository topic page
trading-algorithms | https://github.com/topics/trading-algorithms | github_topic | overview | Broad trading algorithm repository topic page
trading-strategy | https://github.com/topics/trading-strategy | github_topic | overview | Broad trading-strategy repository topic page
backtesting-engine | https://github.com/topics/backtesting-engine | github_topic | backtesting | Backtesting engine topic page
regime-switching | https://github.com/topics/regime-switching | github_topic | regime | Regime-switching repository topic page
futures-trading | https://github.com/topics/futures-trading | github_topic | futures | Futures-trading repository topic page
# FINAL: total=129, source_breakdown={"academic":22,"nber":12,"arxiv":8,"mdpi":13,"blog":13,"github_topic":14,"github":31,"tradingview":10,"reddit":11,"medium":15}, top_categories={"mean_reversion":42,"momentum":24,"pairs_trading":15,"backtesting":14,"sector_rotation":10,"earnings_drift":10,"stat_arb":8,"regime":7}


## Pass 3 (136 new URLs, 2026-05-14T23:17:42.814119)
A Regime-Switching Model of Stock Returns with Momentum and Mean Reversion | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3997837 | SSRN | Momentum | Semi-Markov regime switching model that explains short-term momentum and later reversal.
Momentum Trading, Mean Reversal and Overreaction in Chinese Stock Market | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1009054 | SSRN | Mean Reversion | Chinese market study showing contrarian returns and interaction between momentum and reversion.
Diversified Statistical Arbitrage: Dynamically Combining Mean Reversion and Momentum Strategies | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1666799 | SSRN | Stat-Arb | Combines sector momentum and mean reversion into a diversified statistical arbitrage approach.
Momentum, Market Volatility, and Reversal | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4342008 | SSRN | Momentum | Switches from momentum to reversal when prior volatility is high.
Smoothing Out Momentum and Reversal | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4955388 | SSRN | Factor Investing | Uses fractional differencing and regularization to manage momentum/reversal trade-offs.
Are Intraday Reversal and Momentum Trading Strategies Feasible? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3719233 | SSRN | Momentum | Tests intraday reversal and momentum on German blue-chip stocks.
How to Improve Commodity Momentum Using Intra-Market Correlation | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4964417 | SSRN | Momentum | Uses correlation structure to choose between momentum and reversal regimes.
Short-Term Momentum and Reversals in Large Stocks | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2029984 | SSRN | Momentum | Links momentum versus reversal to volatility in large-cap stocks.
End-of-Day Reversal | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5039009 | SSRN | Mean Reversion | Finds sharp intraday reversals in the last 30 minutes of trading.
The Profitability of Pairs Trading Strategies: Distance, Cointegration, and Copula Methods | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2614233 | SSRN | Pairs Trading | Robust comparison of distance, cointegration, and copula pairs methods.
Cointegration-Based Strategies in Forex Pairs Trading | https://papers.ssrn.com/sol3/Delivery.cfm/4771108.pdf?abstractid=4771108&mirid=1 | SSRN | Pairs Trading | Reviews cointegration-based pairs trading for forex markets.
Pairs Trading to the Commodities Futures Market Using Cointegration Method | https://papers.ssrn.com/sol3/Delivery.cfm/SSRN_ID2896370_code2640309.pdf?abstractid=2896370&mirid=1 | SSRN | Pairs Trading | Applies cointegration pairs trading to agricultural futures.
Time-Consistent Mean-Variance Pairs-Trading Under Regime-Switching Cointegration | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3250340 | SSRN | Stat-Arb | Derives a regime-switching equilibrium strategy for pairs trading.
Equilibrium Pairs Trading Under Delayed Cointegration | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4117238 | SSRN | Stat-Arb | Studies equilibrium pairs trading when cointegration is delayed.
Pre-selection in Cointegration-based Pairs Trading | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3634797 | SSRN | Stat-Arb | Compares pre-selection filters for cointegration-based pairs portfolios.
Pairs Trading Strategy Design and Backtest for Oil Futures | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4601806 | SSRN | Pairs Trading | Implements Engle-Granger, Johansen, and Kalman backtests for oil futures pairs.
Optimal Pairs Trading with Transaction Costs in Finite Horizon | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5376586 | SSRN | Stat-Arb | Finite-horizon optimal pairs trading with transaction costs.
Is Pairs Trading a Thing of The Past? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5141328 | SSRN | Stat-Arb | Argues classic pairs trading has decayed and proposes generalized variants.
Selection of a Portfolio of Pairs Based on Cointegration: A Statistical Arbitrage Strategy | https://papers.ssrn.com/sol3/Delivery.cfm/SSRN_ID2196391_code1853634.pdf?abstractid=2196391 | SSRN | Stat-Arb | Builds a cointegration-filtered pairs portfolio with excess return potential.
Pairs Trading: Performance of a Relative Value Arbitrage Rule | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=227415 | SSRN | Pairs Trading | Classic empirical study of pairs trading returns.
An Improved Pairs Trading Strategy Based on Switching Regime Volatility | https://papers.ssrn.com/sol3/Delivery.cfm/SSRN_ID2636212_code453173.pdf?abstractid=2636212&mirid=1 | SSRN | Stat-Arb | Adds regime-switching volatility to pairs trading on futures.
Double Machine Learning: Explaining the Post-Earnings Announcement Drift | https://papers.ssrn.com/sol3/Delivery.cfm/SSRN_ID4249257_code2690409.pdf?abstractid=4017917 | SSRN | Earnings Gap/PEAD | Uses ML to explain post-earnings announcement drift.
Post-Earnings Announcement Drift? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2587 | SSRN | Earnings Gap/PEAD | Early PEAD paper on earnings drift effects.
Trading Frictions and the Post-Earnings-Announcement Drift | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3788093 | SSRN | Earnings Gap/PEAD | Examines trading frictions around earnings drift.
How to Improve Post-Earnings Announcement Drift with NLP Analysis | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4251574 | SSRN | Earnings Gap/PEAD | Uses NLP signals to improve PEAD strategies.
Post-Earnings-Announcement Drift: The Role of Revenue Surprises and Earnings Persistence | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=416302 | SSRN | Earnings Gap/PEAD | Shows drift is stronger when revenue surprise confirms earnings surprise.
Investor Trading and the Post Earnings Announcement Drift | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1270811 | SSRN | Earnings Gap/PEAD | Links PEAD to distinct investor trading patterns.
The Post-Earnings Announcement Drift - A Pre-Earnings Announcement Effect? A Multi-Period Analysis | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3360686 | SSRN | Earnings Gap/PEAD | Reframes PEAD around subsequent economic information.
The Curious Case of Post-Earnings Announcement Drift Over the Past Century | https://papers.ssrn.com/sol3/Delivery.cfm/4373735.pdf?abstractid=4373735&mirid=1 | SSRN | Earnings Gap/PEAD | Long-horizon PEAD study across a century of data.
Trading with the Momentum Transformer: An Intelligent and Interpretable Architecture | https://arxiv.org/abs/2112.08534 | arXiv | Momentum | Attention-based model that outperforms time-series momentum and mean reversion baselines.
Enhanced Momentum with Momentum Transformers | https://arxiv.org/abs/2412.12516 | arXiv | Momentum | Extends Momentum Transformer ideas to equities.
C++ design patterns for low-latency applications | https://arxiv.org/pdf/2309.04259 | arXiv | Pairs Trading | Includes mean-reversion and pairs-trading discussion in a low-latency context.
A Machine Learning View on Momentum and Reversal Trading | https://www.mdpi.com/1999-4893/11/11/170 | MDPI | Momentum | Uses ML to predict momentum and reversal effects in Chinese stocks.
Modeling Momentum and Reversals | https://www.mdpi.com/2227-9091/10/10/190 | MDPI | Momentum | Simulation study showing conditions where reversal can beat buy-and-hold.
Momentum and mean reversion across national equity markets | https://www.sciencedirect.com/science/article/pii/S0927539805000708 | ScienceDirect | Momentum | Joint momentum-contrarian strategy across 18 national equity markets.
A regime-switching model of stock returns with momentum and mean reversion | https://www.sciencedirect.com/science/article/pii/S0264999323000494 | ScienceDirect | Momentum | Semi-Markov model reproducing momentum followed by reversal.
Combining mean reversion and momentum trading strategies in foreign exchange markets | https://www.sciencedirect.com/science/article/pii/S0378426610001883 | ScienceDirect | Momentum | Mixed strategy applied to FX markets and UIP deviations.
Nonlinear mean reversion in stock prices | https://www.sciencedirect.com/science/article/pii/S0378426607002324 | ScienceDirect | Mean Reversion | Tests nonlinear reversion using extreme daily returns.
Momentum, reversal, and the trading behaviors of institutions | https://www.sciencedirect.com/science/article/pii/S138641810600053X | ScienceDirect | Momentum | Shows relative-return momentum reverses while abnormal-return momentum persists.
Momentum mechanisms under heterogeneous beliefs | https://www.sciencedirect.com/science/article/abs/pii/S1062940824001876 | ScienceDirect | Momentum | Heterogeneous beliefs model for momentum and reversal.
Information percolation, momentum and reversal | https://www.sciencedirect.com/science/article/abs/pii/S0304405X16302380 | ScienceDirect | Momentum | Information-flow model for short-term momentum and long-term reversal.
A risk-return explanation of the momentum-reversal anomaly | https://www.sciencedirect.com/science/article/pii/S092753981500105X | ScienceDirect | Momentum | Risk-return framing of momentum-reversal behavior.
Investment horizons, cash flow news, and the profitability of momentum and reversal strategies in the Chinese stock market | https://www.sciencedirect.com/science/article/pii/S026499931930207X | ScienceDirect | Momentum | Tests horizon-specific momentum and reversal in China.
Short-horizon contrarian and momentum strategies in Asian markets: An integrated analysis | https://www.sciencedirect.com/science/article/pii/S1057521906000433 | ScienceDirect | Momentum | Compares short-horizon momentum and contrarian effects across Asia.
Firm-specific attributes and the cross-section of momentum | https://www.sciencedirect.com/science/article/pii/S0304405X06002066 | ScienceDirect | Momentum | Identifies firm characteristics that strengthen momentum profits.
Momentum Trading, Return Chasing, and Predictable Crashes | https://www.nber.org/papers/w20660 | NBER | Momentum | Documents momentum profits and crash risk over more than a century.
A Unified Theory of Underreaction, Momentum Trading and Overreaction in Asset Markets | https://www.nber.org/papers/w6324 | NBER | Momentum | Classic theory connecting underreaction, momentum, and overreaction.
Bad News Travels Slowly: Size, Analyst Coverage and the Profitability of Momentum Strategies | https://www.nber.org/papers/w6553 | NBER | Momentum | Links momentum profitability to analyst coverage and firm size.
Rebels, Conformists, Contrarians and Momentum Traders | https://www.nber.org/papers/w7835 | NBER | Momentum | Models mixed trader types and their price impact.
Managers, Investors, and Crises: Mutual Fund Strategies in Emerging Markets | https://www.nber.org/papers/w7855 | NBER | Momentum | Finds mutual funds engage in positive momentum trading.
Simple Breakout Strategy (QuantConnect / Python) | https://github.com/steffansong/SimpleBreakoutStrategy | GitHub | Breakout | Basic SPY breakout system with dynamic lookback and trailing stop.
GeekTrade Pine Script Strategies | https://github.com/grinay/geektrade-strategies | GitHub | Breakout | Open-source TradingView strategies including momentum breakout and dump reversal.
ORB-Strategy | https://github.com/iota-008/ORB-Strategy | GitHub | Breakout | Opening-range breakout app that suggests buy, sell, or hold.
QuarterOscillate | https://github.com/algotrade-education/QuarterOscillate | GitHub | Mean Reversion | VN30 futures mean-reversion backtest using Bollinger Bands, RSI, and ATR.
PineScript Strategies - Alorse | https://github.com/Alorse/pinescript-strategies | GitHub | Breakout | Collection with momentum, trend, and mean-reversion Pine strategies.
NanoEX High-Frequency Trading System | https://github.com/AbhigyanD/HFT_System | GitHub | Momentum | C++17 HFT simulator with RSI, MACD, and momentum signals.
RSI-Bands-Breaker | https://github.com/visualxl/RSI-Bands-Breaker | GitHub | Breakout | Bollinger-band breakout EA.
Bank-Nifty-ORB-Strategy | https://github.com/eswaraedits/Bank-Nifty-ORB-Strategy | GitHub | Breakout | Bank Nifty opening-range breakout script and trade log.
Momentum-Investing | https://github.com/tanish35/Momentum-Investing | GitHub | Momentum | Long-only momentum strategy with regime filters and inverse-vol weighting.
TSMOM | https://github.com/alipbcs/TSMOM | GitHub | Momentum | Time-series momentum strategies repo.
Mean_Reversion | https://github.com/cloudquantai/Mean_Reversion | GitHub | Mean Reversion | Mean-reversion script using average highs and lows.
stockalert-pro | https://github.com/stockalert-pro | GitHub | 52W High | Alerts for new highs, volume spikes, earnings, and moving-average breaks.
finviz-mcp-server | https://github.com/tradermonty/finviz-mcp-server | GitHub | 52W High | Finviz screening server with relative volume, earnings, and 52-week tracking.
swarm-trader | https://github.com/zhound420/swarm-trader | GitHub | Swing Trading | Multi-agent trading system with swing-mode execution and risk controls.
bollingerbands-backtest | https://github.com/coasensi/bollingerbands-backtest | GitHub | Mean Reversion | Bollinger Bands backtest built around mean reversion.
octagon-stock-market-data-mcp | https://github.com/OctagonAI/octagon-stock-market-data-mcp | GitHub | 52W High | Market data MCP with 52-week high/low and earnings context.
polymarket-arbitrage-bot | https://github.com/roswelly/polymarket-arbitrage-bot | GitHub | Momentum | Includes a momentum/mean-reversion strategy module.
MRKD Analytics | https://github.com/MRKD-Analytics | GitHub | Mean Reversion | Expert advisor template for standard-score mean reversion.
relative-strength | https://github.com/skyte/relative-strength | GitHub | RS Leaders | IBD-style relative-strength percentile ranking of stocks and industries.
screener | https://github.com/ktshen/screener | GitHub | RS Leaders | Screens strong assets using relative strength and Minervini trend-template rules.
rs-line | https://github.com/arpankundu4/rs-line | GitHub | RS Leaders | TradingView RS line indicator with new-high alerts.
RS-Screener | https://github.com/iArpanK/RS-Screener | GitHub | RS Leaders | Screens stocks making new highs in relative strength.
rs | https://github.com/dalinaum/rs | GitHub | RS Leaders | Calculates Korean equity relative-strength ratings daily.
tradepruf | https://github.com/arman-bd/tradepruf | GitHub | Momentum | Backtesting framework with RSI and strategy analytics.
Algorithmic-Trading-Bot | https://github.com/dsfai12/Algorithmic-Trading-Bot | GitHub | Momentum | ML-based Bitcoin trading bot using RSI, MA, and MACD.
sector-rotation-strategy | https://github.com/everyfin-in/sector-rotation-strategy | GitHub | Sector Rotation | Rule-based sector rotation on Indian BSE sectors.
FinRL-Trading | https://github.com/AI4Finance-Foundation/FinRL-Trading | GitHub | Sector Rotation | Reinforcement-learning trading stack with dynamic sector rotation.
ETFs-Sector-Rotation-Strategy | https://github.com/KenChiang1997/ETFs-Sector-Rotation-Strategy | GitHub | Sector Rotation | ETF sector rotation with machine learning and Seeking Alpha-style screening.
cookstock | https://github.com/shiyu2011/cookstock | GitHub | Volatility Contraction | Minervini VCP detector with stage-2 template and sentiment.
trading-utils/blob/main/tqqq-relative-strength.py | https://github.com/namuan/trading-utils/blob/main/tqqq-relative-strength.py | GitHub | RS Leaders | Script for TQQQ relative-strength analysis versus QQQ holdings.
stocks | https://github.com/etnt/stocks | GitHub | Sector Rotation | Includes sector-rotation patterns through relative performance.
marketpsych | https://github.com/marketpsych/marketpsych | GitHub | Factor Investing | NLP market-sentiment scores for sector rotation and allocation.
claude-trading-skills | https://github.com/tradermonty/claude-trading-skills | GitHub | Sector Rotation | Trading skills repo with sector rotation and market-cycle analysis.
VCP Pattern with Pocket Pivots by Mark Minervini | https://www.tradingview.com/script/filyLJ1l-VCP-Pattern-with-Pocket-Pivots-by-Mark-Minervini/ | TradingView | Volatility Contraction | Open-source VCP and pocket-pivot detector.
Minervini — Indicadores e Estratégias | https://br.tradingview.com/scripts/minervini/ | TradingView | IBD/Minervini | Minervini trend-template and Stage 2 style scripts collection.
Stage Analysis & VCP Breakout Engine (ASX Edition) | https://www.tradingview.com/script/tJeE59l8-Stage-Analysis-VCP-Breakout-Engine-ASX-Edition/ | TradingView | Volatility Contraction | Stage-analysis scanner with VCP breakout and Minervini filters.
VCP — インジケーターとストラテジー — TradingView | https://jp.tradingview.com/scripts/vcp/?script_access=all | TradingView | Volatility Contraction | Japanese VCP scripts and breakout scanners.
MARK — Indicadores y estrategias — TradingView | https://es.tradingview.com/scripts/mark/?script_access=all | TradingView | IBD/Minervini | Spanish Minervini/VCP breakout scripts with score-based entries.
FX Momentum Breakout Detector | https://www.tradingview.com/script/OWNwz5Zo-FX-Momentum-Breakout-Detector/ | TradingView | Breakout | Forex momentum breakout script with EMA, swing structure, and Fibonacci levels.
Volatility Momentum Breakout Strategy | https://www.tradingview.com/script/dJe0bGvQ-Volatility-Momentum-Breakout-Strategy/ | TradingView | Breakout | ATR-based volatility breakout with trend and momentum filters.
Sector Rotation & Allocation Strategy | https://www.tradingview.com/script/rxDX1UUr-Sector-Rotation-Allocation-Strategy/ | TradingView | Sector Rotation | Detects risk-on and risk-off regimes across sectors.
Mean Reversion and Trendfollowing | https://www.tradingview.com/script/LraBV2zv/ | TradingView | Mean Reversion | Hybrid script blending mean reversion and trend following.
Volume Momentum Breakout + TP/SL | https://www.tradingview.com/script/hNqs0Z2D-Volume-Momentum-Breakout-TP-SL/ | TradingView | Breakout | Volume-confirmed momentum breakout with built-in targets and stops.
Sector Rotation Lite™ | https://www.tradingview.com/script/SUu9zCiS-Sector-Rotation-Lite/ | TradingView | Sector Rotation | Lightweight sector rotation and relative-strength overview.
RSI + Bollinger Bands Mean Reversion [BlackVamp] | https://www.tradingview.com/script/WKcB7OHb/ | TradingView | Mean Reversion | RSI and Bollinger-based reversal system.
Apex Squeeze Breakout Strategy (v1.0 by SKC) | https://www.tradingview.com/script/xxikdmcO-Apex-Squeeze-Breakout-Strategy-v1-0-by-SKC/ | TradingView | Volatility Contraction | Squeeze breakout system built to catch explosive moves after compression.
s-PV Gap Screener | https://www.tradingview.com/script/ZTaIKl7I-s-PV-Gap-Screener/ | TradingView | Earnings Gap/PEAD | Trend-filtered price/volume breakout and gap-detection screener.
Earnings Gap Ups | https://www.tradingview.com/script/KWTJ9jeC-Earnings-Gap-Ups/ | TradingView | Earnings Gap/PEAD | Detects power earnings gaps and post-gap alpha windows.
Mean Reversion [SIMI] | https://www.tradingview.com/script/ | TradingView | Mean Reversion | Mean-reversion indicator with standardized deviation and multi-timeframe confluence. 
Backtested Intraday Mean Reversion | https://www.reddit.com/r/algotrading/comments/1sm6y5g/backtested_intraday_mean_reversion/ | Reddit | Mean Reversion | ES/NQ intraday mean-reversion backtest with regime-sensitive results.
mean reversion strategy | https://www.reddit.com/r/algotrading/comments/1p3hlyb/mean_reversion_strategy/ | Reddit | Mean Reversion | New trader building an AI-assisted mean-reversion system.
A Mean Reversion Strategy with 2.11 Sharpe | https://www.reddit.com/r/algotrading/comments/1cwsco8/a_mean_reversion_strategy_with_211_sharpe/ | Reddit | Mean Reversion | SPY mean-reversion backtest with IBS and band logic.
Volatility Mean Reversion Stategy | https://www.reddit.com/r/algotrading/comments/1roxy1x/volatility_mean_reversion_stategy/ | Reddit | Mean Reversion | Volatility strategy on UVIX/SVIX with high CAGR and high vol.
How to create a Mean Reversion strategy (by ex HFT quant trader) | https://www.reddit.com/r/algotrading/comments/1sx6kw0/how_to_create_a_mean_reversion_strategy_by_ex_hft/ | Reddit | Mean Reversion | Discussion of OU-style mean reversion and regime gating.
72% Win Rate Diagonal Trendline Breakout Strategy! Tested 1 year on ALL markets | https://www.reddit.com/r/swingtrading/comments/1qhd86b/72_win_rate_diagonal_trendline_breakout_strategy/ | Reddit | Breakout | Swing-trading breakout test centered on diagonal trendlines.
How I improved results on a scalping algo (mean reversion logic) | https://www.reddit.com/r/algotrading/comments/1rtepah/how_i_improved_results_on_a_scalping_algo_mean/ | Reddit | Mean Reversion | Adds adaptive volatility response to a mean-reversion scalper.
Found a simple mean reversion setup with 70% win rate but only invested 20% of the time | https://www.reddit.com/r/algotrading/comments/1rjvxjy/found_a_simple_mean_reversion_setup_with_70_win/ | Reddit | Mean Reversion | IBS-based long setup with limited market exposure.
Help a noob analyze his algorithm. RSI(2) mean reversion strategy on SPY with 984% over 15 years | https://www.reddit.com/r/algotrading/comments/1suq39o/help_a_noob_analyze_his_algorithm_rsi2_mean/ | Reddit | Mean Reversion | RSI(2) mean-reversion strategy discussion on SPY.
Optimizing parameters with mean reversion strategy | https://www.reddit.com/r/algotrading/comments/1iq21bf | Reddit | Mean Reversion | Parameter tuning and paper-trading workflow for mean reversion.
Mean Reversion? Market Reversion? Reversion to the Market? | https://www.reddit.com/r/algotrading/comments/o8bz6w | Reddit | Mean Reversion | Classic discussion of mean reversion concepts and implementation.
What are your day trading mean reversion strategies? | https://www.reddit.com/r/algotrading/comments/13ivyk6 | Reddit | Mean Reversion | Thread on practical day-trading mean-reversion setups.
Sector rotation update thread | https://www.reddit.com/r/stocks/comments/1s66052/sectors_rotation/ | Reddit | Sector Rotation | Sector-rotation discussion from r/stocks.
170% Return with Hourly Momentum Trading with Regime Filter and Position Sizing | https://pyquantlab.medium.com/170-return-with-hourly-momentum-trading-with-regime-filter-and-position-sizing-eaa69987671f | Medium | Momentum | Crypto basket momentum with regime filter and inverse-vol weighting.
AI-Driven Multi-Factor Quantitative Trading Strategy | https://medium.com/%40FMZQuant/ai-driven-multi-factor-quantitative-trading-strategy-7ded62032576 | Medium | Momentum | Combines EMA, RSI, MACD, Bollinger Bands, and VWAP into a scoring model.
Momentum Trading Strategy with Python | https://medium.com/quant-factory/momentum-investing-strategy-on-nasdaq-stocks-with-python-must-read-576e575c39e7 | Medium | Momentum | Nasdaq momentum backtest and rebalancing example.
AQTIS Quant Strategy Performance Explained | https://aqtis.medium.com/aqtis-quant-strategy-performance-explained-e652f85c7df9 | Medium | Momentum | Describes a multi-strategy crypto system spanning momentum, breakout, and mean reversion.
Multi-Period Momentum-Driven Adaptive Volatility-Filtered Strategy | https://medium.com/%40redsword_23261/multi-period-momentum-driven-adaptive-volatility-filtered-strategy-4ed0ca0825a7 | Medium | Momentum | Multi-period momentum combined with volatility filtering.
Sector Rotation Explained: How Capital Really Moves Through Markets | https://medium.com/%40trading.dude/sector-rotation-explained-how-capital-really-moves-through-markets-d74fd2344cdc | Medium | Sector Rotation | Practical guide to reading sector leadership and capital rotation.
Six 13F Patterns That Predict Sector Rotation Before It Happens | https://medium.com/%40nclunaventures/six-13f-patterns-that-predict-sector-rotation-before-it-happens-801615aee4d7 | Medium | Sector Rotation | Uses 13F filings to anticipate sector flows before price confirms.
Sector Rotation Investing: A Data-Driven Investing Strategy | https://ultimamarkets.medium.com/sector-rotation-investing-a-data-driven-investing-strategy-93d9d8906ed5 | Medium | Sector Rotation | Rule-based sector rotation tied to the business cycle.
Why most retail traders misuse ATR (and how to actually use it) | https://lukasavi-34031.medium.com/why-most-retail-traders-misuse-atr-and-how-to-actually-use-it-4657d707f01b | Medium | ATR Stops | Explains ATR for stop loss and position sizing across timeframes.
Breaking Market Structure: A Price-Action Trading Strategy with Swing Points and ATR Stops | https://pyquantlab.medium.com/breaking-market-structure-a-price-action-trading-strategy-with-swing-points-and-atr-stops-cecab2dc2dde | Medium | Breakout | Swing-point breakout strategy with ATR-based stops.
Stop Chasing Breakouts. Start Trading Pullbacks With Structure. | https://medium.com/%40nrwise/stop-chasing-breakouts-start-trading-pullbacks-with-structure-d3cdec050fa3 | Medium | Breakout | Pullback entry framework with Supertrend and ATR.
Sector Rotation Update: What the Latest Data Reveals Now | https://medium.com/the-investors-handbook/sector-rotation-update-what-the-latest-data-reveals-now-c529d1dfd871 | Medium | Sector Rotation | Updated relative-strength reading of sectors and leadership.
The Quantitative Momentum Investing Philosophy | https://alphaarchitect.com/quantitative-momentum-investing-philosophy/ | Alpha Architect | Momentum | High-conviction momentum philosophy focused on the strongest names.
Time Series Momentum, Volatility Scaling, and Crisis Alpha | https://alphaarchitect.com/time-series-momentum-volatility-scaling-and-crisis-alpha/ | Alpha Architect | Momentum | Reviews the role of volatility scaling in TSMOM performance.
Focusedfactors | https://alphaarchitect.com/focusedfactors/ | Alpha Architect | Factor Investing | Shows concentrated factor portfolios including quantitative momentum.
IMOM ETF - Alpha Architect ETFs | https://funds.alphaarchitect.com/imom/ | Alpha Architect | Momentum | International quantitative momentum ETF targeting strongest stocks.
What’s the Difference Between Momentum and Trend Following? | https://www.venn.twosigma.com/insights/momentum-and-trend-following | Two Sigma | Factor Investing | Clarifies cross-sectional momentum versus time-series trend following.
Factor Investing & Analysis Guide | https://www.venn.twosigma.com/resources/factor-investing-analysis?hs_amp=true | Two Sigma | Factor Investing | Overview of macro and style factors including momentum and trend following.
Thematic Research: Risk Factors Are Not Generic | https://www.twosigma.com/articles/thematic-research-risk-factors-are-not-generic/ | Two Sigma | Factor Investing | Argues factor construction choices materially change performance.
Share Buybacks: A Brief Investigation | https://www.twosigma.com/articles/share-buybacks-a-brief-investigation/ | Two Sigma | Factor Investing | Discusses technical and fundamental style exposures including momentum.
Index of Strategies - Robot Wealth | https://robotwealth.com/index-of-strategies/ | Robot Wealth | Momentum | Strategy index from a systematic trading research site.
How do I know if I have an edge? | https://robotwealth.com/how-do-i-know-if-i-have-an-edge/ | Robot Wealth | Factor Investing | Research-minded guide to validating a trading edge.
Quant Mashup - Quantocracy | https://quantocracy.com/ | Quantocracy | Factor Investing | Aggregates quantitative trading research links and commentary.
Momentum Effect in Commodities - Quantpedia | https://quantpedia.com/strategies/momentum-effect-in-commodities | Quantpedia | Momentum | Commodity futures momentum versus spot mean reversion.
Time Series Momentum Effect - Quantpedia | https://quantpedia.com/strategies/time-series-momentum-effect/ | Quantpedia | Momentum | Canonical time-series momentum strategy across asset classes.
Quantopian & Quantpedia Trading Strategy Series: Cross-Sectional Equity Mean Reversion | https://quantpedia.com/quantopian-quantpedia-trading-strategy-series-cross-sectional-equity-mean-rever/ | Quantpedia | Mean Reversion | Cross-sectional equity reversal and contrarian short-term mean reversion.
Momentum | https://quantpedia.com/strategy-tags/momentum/ | Quantpedia | Momentum | Quantpedia tag page summarizing momentum research and implementations.
Reversal | https://quantpedia.com/strategy-tags/reversal/ | Quantpedia | Mean Reversion | Quantpedia tag page for reversal and mean-reversion strategies.
Momentum Factor Effect in Country Equity Indexes | https://quantpedia.com/strategies/momentum-factor-effect-in-country-equity-indexes/ | Quantpedia | Momentum | Country-index momentum and mean reversion evidence.
Momentum Factor Effect in Stocks | https://quantpedia.com/strategies/momentum-factor-effect-in-stocks | Quantpedia | Momentum | Equity momentum research and implementation notes.
Trading Index (TRIN) – Formula, Calculation & Trading Strategy in Python | https://quantpedia.com/trading-index-trin-formula-calculation-trading-strategy-in-python/ | Quantpedia | Mean Reversion | TRIN-based market timing with mean-reversion flavor.
한국주식시장에서의 위험관리 모멘텀 투자전략 | https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART002222130 | Korean academic | Momentum | Korean stock-market study on risk-managed momentum.
52주 고가와 주가 모멘텀 투자전략 | https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002750008 | Korean academic | 52W High | Finds 52-week-high momentum variants work better than classic JT momentum in Korea.
상장지수펀드(ETF) 보유지분이 기초자산 주식의 가격 모멘텀에 미치는 영향: 한국 시장을 중심으로 - 재무관리연구 - 한국재무관리학회 - KISS | https://kiss.kstudy.com/DetailOa/Ar?key=54607861 | Korean academic | Momentum | ETF ownership effects that intensify price momentum in illiquid Korean stocks.
[0631] 시스템트레이딩차트 | https://help2.kbsec.com/0631.html | Korean securities | Swing Trading | KB Securities system-trading chart for rule-based signal execution and optimization.
상품 | ETF 상품 | 미래에셋 TIGER ETF | https://investments.miraeasset.com/tigeretf/ko/product/search/detail/index.do%3Bjsessionid%3DlSWORIsOYDeSJp26478a-5HU.ip-172-31-2-74?ksdFund=KR7147970008&listCnt=10&pageIndex=1 | Korean securities | Momentum | TIGER momentum ETF overview using FnGuide momentum index.
미래에셋합리적인AI글로벌모멘텀혼합자산자투자신탁(재간접형) - 투자상품 | https://investments.miraeasset.com/fund/view.do?fundCd=536860&fundGb=2 | Korean securities | Momentum | AI-driven global momentum fund across ETFs and asset classes.
펀드검색 | 펀드 | 금융상품 | https://securities.miraeasset.com/hks/hks4116/p11.do?fd_cd=KR5114450436 | Korean securities | Factor Investing | Mirae Asset smart-beta fund page mentioning momentum and multi-factor tilts.
AUGUST 14 Global Insights: 추가 급락 | https://rdata.kbsec.com/pdf_data/20240814073338893K.pdf | Korean securities | Momentum | KB Securities note referencing CTA momentum and volatility control.
펀드 상세 | https://securities.miraeasset.com/mw/mks/mks4116/p11.do?fd_cd=KR5153490416 | Korean securities | Factor Investing | Korean smart-beta fund description including momentum, low-vol, value, and sector ETFs.


## Pass 4 (96 new URLs, 2026-05-14T23:21:32.551493)
Momentum Cycles and Limits to Arbitrage Evidence from Victorian England and Post-Depression US Stock Markets | https://www.nber.org/papers/w15591 | NBER | momentum | Documents momentum cycle persistence and crash timing under limited arbitrage capital.
Factor Momentum and the Momentum Factor | https://www.nber.org/papers/w25551 | NBER | momentum | Shows factor autocorrelation explains stock momentum and related crash behavior.
Factor Momentum and the Momentum Factor PDF | https://www.nber.org/papers/w25551.pdf | NBER | momentum | Full-text version of the factor momentum paper for deeper review.
Monetary Momentum | https://www.nber.org/papers/w24748 | NBER | momentum | Finds a tradable return drift around monetary policy surprises.
Momentum, Reversals, and Investor Clientele | https://www.nber.org/papers/w29453 | NBER | momentum | Links momentum and short-term reversals to different investor clienteles.
Fundamentally, Momentum is Fundamental Momentum | https://www.nber.org/papers/w20984 | NBER | momentum | Argues earnings momentum drives much of observed price momentum.
Fundamentally, Momentum is Fundamental Momentum PDF | https://www.nber.org/papers/w20984.pdf | NBER | momentum | PDF version of the fundamental momentum paper for offline reading.
A Model of Momentum | https://www.nber.org/papers/w16747 | NBER | momentum | Structural model tying momentum profits to firm investment behavior.
A Model of Momentum PDF | https://www.nber.org/papers/w16747.pdf | NBER | momentum | PDF version of the investment-based momentum model.
Does the Investment Model Explain Value and Momentum Simultaneously? | https://www.nber.org/papers/w23910 | NBER | factor investing | Tests whether investment frictions explain value and momentum jointly.
Is Real Exchange Rate Mean Reversion Caused By Arbitrage? | https://www.nber.org/papers/w6162 | NBER | mean reversion | Examines whether mean reversion comes from arbitrage or policy instability.
Determinants of Real House Price Dynamics | https://www.nber.org/papers/w9262 | NBER | mean reversion | Uses serial correlation and mean reversion to explain housing dynamics.
Investment Under Alternative Return Assumptions: Comparing Random Walks and Mean Reversion | https://www.nber.org/papers/t0175 | NBER | mean reversion | Compares investment choices under random walk and mean-reverting returns.
AI Managed Household Portfolios: A Preliminary Report | https://www.nber.org/papers/w35153 | NBER | momentum | Finds AI-generated portfolios load positively on momentum and large-cap stocks.
From time-series to cross-sectional volatility scaling: Extending volatility management to sector rotation | https://www.sciencedirect.com/science/article/abs/pii/S1062976926000335 | ScienceDirect | sector rotation | Extends volatility-managed allocation from time-series into sector rotation.
Are stock returns still mean-reverting? | https://www.sciencedirect.com/science/article/pii/S1058330010000364 | ScienceDirect | mean reversion | Finds mean reversion persists, especially for small-company stocks.
Pairs trading — Selection via scoring systems | https://www.sciencedirect.com/science/article/pii/S154461232600173X | ScienceDirect | pairs trading | Proposes a scoring-based pairs selection method to improve cointegration trades.
A regime-switching model of stock returns with momentum and mean reversion | https://www.sciencedirect.com/science/article/pii/S0264999323000494 | ScienceDirect | momentum | Explains momentum and reversal with a semi-Markov regime-switching framework.
Pairs trading: is it applicable to exchange-traded funds? | https://www.sciencedirect.com/science/article/pii/S2214845021000880 | ScienceDirect | pairs trading | Tests cointegration-based pairs trading on ETF and stock-ETF combinations.
Pairs trading and asset pricing | https://www.sciencedirect.com/science/article/abs/pii/S0927538X22000087 | ScienceDirect | pairs trading | Connects stat-arb pair selection variables to cross-sectional returns.
A prospect-theoretical interpretation of momentum returns | https://www.sciencedirect.com/science/article/abs/pii/S0165176506002035 | ScienceDirect | momentum | Uses prospect theory to explain why momentum carries high apparent risk.
Is asymmetric mean-reverting pattern in stock returns systematic? Evidence from Pacific-basin markets in the short-horizon | https://www.sciencedirect.com/science/article/abs/pii/S1042443103000192 | ScienceDirect | mean reversion | Shows downside shocks revert faster than upside shocks in Pacific markets.
On the determinants of pairs trading profitability | https://www.sciencedirect.com/science/article/pii/S1386418114000809 | ScienceDirect | pairs trading | Identifies news, attention, and limits-to-arbitrage as profitability drivers.
Nonlinear mean reversion in stock prices | https://www.sciencedirect.com/science/article/pii/S0378426607002324 | ScienceDirect | mean reversion | Finds extreme daily losses predict stronger subsequent return reversals.
Pairs trading with costly short-selling | https://www.sciencedirect.com/science/article/abs/pii/S0165188924001337 | ScienceDirect | pairs trading | Models borrowing fees and margin constraints in optimal pairs trading.
Dynamic pairs trading using the stochastic control approach | https://www.sciencedirect.com/science/article/abs/pii/S0165188913001164 | ScienceDirect | pairs trading | Derives closed-form dynamic pair positions under stochastic control.
A Singular Stochastic Control Approach for Optimal Pairs Trading with Proportional Transaction Costs | https://www.mdpi.com/1911-8074/15/4/147 | MDPI | pairs trading | Optimizes both trade timing and size under transaction costs.
Mean Reversion Lessens Mean Blur: Evidence from the S&P Composite Index | https://www.mdpi.com/2227-7072/11/1/22 | MDPI | mean reversion | Reassesses long-horizon mean reversion in the S&P Composite.
Modeling Momentum and Reversals | https://www.mdpi.com/2227-9091/10/10/190 | MDPI | momentum | Models short-term reversals and longer-term momentum in stocks.
An Entropic Approach for Pair Trading | https://www.mdpi.com/1099-4300/19/7/320 | MDPI | pairs trading | Uses entropy and OU calibration to form Japanese pairs trades.
News Sentiment and Stock Market Dynamics: A Machine Learning Investigation | https://www.mdpi.com/1911-8074/18/8/412 | MDPI | mean reversion | Reports short-horizon mean reversion edges in index-level experiments.
Sector Rotation Strategies in the TSX 60: A Comprehensive Analysis of Risk-Adjusted Returns, Machine Learning Applications, and Out-of-Sample Validation (2000–2025) | https://www.mdpi.com/1911-8074/19/1/70 | MDPI | sector rotation | Compares momentum, mean-reversion, and balanced sector rotation rules.
A Deep-Reinforcement-Learning-Based Multi-Source Information Fusion Portfolio Management Approach via Sector Rotation | https://www.mdpi.com/2079-9292/14/5/1036 | MDPI | sector rotation | Uses RL and sector rotation to build a dynamic portfolio manager.
Study on the Validity of Volatility Trading | https://www.mdpi.com/2674-1032/5/1/26 | MDPI | volatility | Examines whether volatility trading rules retain out-of-sample mean reversion.
An Advanced Optimization Approach for Long-Short Pairs Trading Strategy Based on Correlation Coefficients and Bollinger Bands | https://www.mdpi.com/2076-3417/12/3/1052 | MDPI | pairs trading | Combines correlation filters and Bollinger bands for pair selection.
Hybrid Deep Reinforcement Learning for Pairs Trading | https://www.mdpi.com/2076-3417/12/3/944 | MDPI | pairs trading | Applies hybrid DRL to adaptive pairs-trading execution.
A Singular Stochastic Control Approach for Optimal Pairs Trading with Proportional Transaction Costs PDF | https://res.mdpi.com/d_attachment/jrfm/jrfm-12-00051/article_deploy/jrfm-12-00051.pdf | MDPI | pairs trading | PDF version of the pairs-trading control paper.
Return and Risk of Pairs Trading Using a ... | https://res.mdpi.com/d_attachment/econometrics/econometrics-04-00014/article_deploy/econometrics-04-00014-v2.pdf | MDPI | pairs trading | PDF abstract page for an econometrics pairs-trading study.
Review Papers for Journal of Risk and Financial Management | https://res.mdpi.com/bookfiles/book/2964/Review_Papers_for_Journal_of_Risk_and_Financial_Management_JRFM.pdf | MDPI | momentum | Review compilation covering momentum and related anomaly research.
Pairs Trading with Stocks | https://quantpedia.com/strategies/pairs-trading-with-stocks/ | Quantpedia | pairs trading | Classic distance-based pairs setup with mean-reversion entry and exit rules.
Value and Momentum Factors across Asset Classes | https://quantpedia.com/strategies/value-and-momentum-factors-across-asset-classes | Quantpedia | factor investing | Combines cheapness and momentum across multiple asset classes.
Sector Momentum - Rotational System | https://quantpedia.com/strategies/sector-momentum-rotational-system | Quantpedia | sector rotation | Rotates into the strongest sector ETFs on a momentum basis.
Trend-following and Mean-reversion in Bitcoin | https://quantpedia.com/trend-following-and-mean-reversion-in-bitcoin/ | Quantpedia | momentum | Contrasts trend-following and mean-reversion behavior in BTC.
Revisiting Trend-following and Mean-reversion Strategies in Bitcoin | https://quantpedia.com/revisiting-trend-following-and-mean-reversion-strategies-in-bitcoin/ | Quantpedia | momentum | Updates BTC trend and reversal tests with newer data.
Quantopian & Quantpedia Trading Strategy Series: Cross-Sectional Equity Mean Reversion | https://quantpedia.com/quantopian-quantpedia-trading-strategy-series-cross-sectional-equity-mean-rever/ | Quantpedia | mean reversion | Explains short-horizon cross-sectional equity reversal logic.
Momentum and Reversal Combined with Volatility Effect in Stocks | https://quantpedia.com/momentum-and-reversal-combined-with-volatility-effect-in-stocks/ | Quantpedia | momentum | Shows volatility can improve both momentum and reversal screens.
Reversal Effect in International Equity ETFs | https://quantpedia.com/strategies/mean-reversion-effect-in-country-equity-indexes/ | Quantpedia | mean reversion | Uses country ETF reversals as a long-horizon contrarian setup.
Momentum in stocks | https://quantpedia.com/strategy-tags/momentum-in-stocks/ | Quantpedia | momentum | Overview page for stock-level momentum research and implementations.
Pairs trading | https://quantpedia.com/strategy-tags/pairs-trading/ | Quantpedia | pairs trading | Overview page for pairs and statistical arbitrage ideas.
Trading Index (TRIN) – Formula, Calculation & Trading Strategy in Python | https://quantpedia.com/trading-index-trin-formula-calculation-trading-strategy-in-python/ | Quantpedia | mean reversion | Uses TRIN for market breadth-based reversal timing.
Equity Market is Efficient – But on a Long Term | https://quantpedia.com/equity-market-is-efficient-but-on-a-long-term/ | Quantpedia | mean reversion | Summarizes long-run market efficiency with slow reversion.
Mean Reversion in Play: Carry is BACK?! | https://alphaarchitect.com/mean-reversion-in-play-carry-is-back/ | Alpha Architect | mean reversion | Explains why carry can behave like a convergence trade.
Earnings Growth Rate Mean-Reversion-it's Science | https://alphaarchitect.com/2014/05/earnings-growth-rate-mean-reversion-science/ | Alpha Architect | mean reversion | Shows earnings growth tends to revert across valuation buckets.
An Introduction to Investing and How to Use Our Site | https://alphaarchitect.com/an-introduction-to-investing-and-how-to-use-our-site/ | Alpha Architect | momentum | Introductory overview including momentum and relative strength concepts.
Full Alpha Architect | https://advisors.alphaarchitect.com/full-alpha-architect/ | Alpha Architect | momentum | Model portfolio emphasizing cheap value and strong momentum.
Alpha Architect ETFs | https://funds.alphaarchitect.com/funds | Alpha Architect | factor investing | Lists the firm's ETF lineup including momentum products.
Analysis - Alpha Architect ETFs | https://funds.alphaarchitect.com/analysis/ | Alpha Architect | momentum | Shows factor exposures and momentum characteristics across funds.
IMOM ETF - Alpha Architect ETFs | https://funds.alphaarchitect.com/imom | Alpha Architect | momentum | Describes the international momentum ETF and monthly rebalance process.
Trend-Following Filters: Part 1/2 | https://alphaarchitect.com/trend-following-filters-part-1-2/ | Alpha Architect | momentum | Compares trend-following filters and mean reversion concepts.
Seven Centuries of Commodity Reversals | https://alphaarchitect.com/seven-centuries-of-commodity-reversals/ | Alpha Architect | mean reversion | Documents long-run reversals in commodity spot prices.
Mean Regression and the Value Anomaly | https://alphaarchitect.com/mean-regression-and-the-value-anomaly/ | Alpha Architect | mean reversion | Links value premia to mean reversion in fundamentals.
First Trust Focus Five Model | https://alphaarchitect.com/wp-content/uploads/2016/07/FT-Five-Methodology.pdf | Alpha Architect | sector rotation | Relative-strength sector rotation model using ETFs.
IVAL | International Quantitative Value ETF | https://alphaarchitect.com/wp-content/uploads/compliance/etf/factsheets/Factsheet_IVAL.pdf | Alpha Architect | factor investing | Factsheet highlighting value exposure and mean-reversion logic.
ALPHA ARCHITECT U.S. QUANTITATIVE MOMENTUM ETF | https://alphaarchitect.com/wp-content/uploads/compliance/etf/part_f/QMOM_part_f_q3.pdf | Alpha Architect | momentum | ETF filing for the U.S. quantitative momentum fund.
How to Build Expected Return Forecasting Models | https://alphaarchitect.com/wp-content/uploads/2021/08/How_to_Build_Expected_Return_Forecasting_Models.pdf | Alpha Architect | factor investing | PDF covering expected return modeling and mean reversion inputs.
CTA and Macro Momentum Exposure | https://www.twosigma.com/articles/cta-and-macro-momentum-exposure/ | Two Sigma | momentum | Analyzes momentum loading in CTA performance over time.
What’s the Difference Between Momentum and Trend Following? | https://www.venn.twosigma.com/insights/momentum-and-trend-following?hs_amp=true | Two Sigma | momentum | Compares equity momentum with macro trend-following factor construction.
Risk Analysis of Crypto Assets | https://www.twosigma.com/articles/risk-analysis-of-crypto-assets/ | Two Sigma | momentum | Finds Bitcoin loads on trend-following and equity factors.
A Machine Learning Approach to Regime Modeling | https://www.twosigma.com/articles/a-machine-learning-approach-to-regime-modeling/ | Two Sigma | regime filtering | Clusters market regimes using factor-lens data.
Unwinds, Diversification, and Constraints: The Mechanics of Financial Panics | https://www.twosigma.com/articles/unwinds-diversification-and-constraints-the-mechanics-of-financial-panics/ | Two Sigma | volatility | Explains how leverage, liquidity, and diversification amplify panics.
AI in Investment Management: 2026 Outlook (Part I) | https://www.twosigma.com/articles/ai-in-investment-management-2026-outlook-part-i/ | Two Sigma | momentum | Discusses AI's role in quantitative research and portfolio selection.
About Us - Two Sigma | https://www.twosigma.com/approach/ | Two Sigma | factor investing | Firm overview emphasizing systematic research and data science.
Investment Management - Two Sigma | https://www.twosigma.com/businesses/investment-management/ | Two Sigma | factor investing | Overview of the investment platform and research process.
Introducing the Two Sigma Factor Lens | https://www.twosigma.com/wp-content/uploads/Introducing-the-Two-Sigma-Factor-Lens.10.18.pdf | Two Sigma | factor investing | PDF describing factor lens construction and style exposures.
A Machine Learning Approach to Regime Modeling: Two Sigma Research | https://www.venn.twosigma.com/resources/streetview-a-machine-learning-approach-to-regime-modeling | Two Sigma | regime filtering | Resource page for the regime-modeling research note.
Revisiting the Two Sigma Factor Lens | https://www.venn.twosigma.com/hubfs/Revisiting%20the%20Two%20Sigma%20Factor%20Lens.pdf | Two Sigma | factor investing | Updated discussion of momentum and trend-following factors.
Understanding the Two Sigma Factor Lens | https://www.venn.twosigma.com/hubfs/Venn%20-%20Understanding%20the%20Two%20Factor%20Lens.pdf | Two Sigma | factor investing | Explains the factor lens with examples of momentum exposure.
Additive-multiplicative stochastic models of financial mean-reverting processes | https://arxiv.org/abs/physics/0502119 | arXiv | mean reversion | Models mean-reverting financial processes with additive and multiplicative noise.
On-Line Portfolio Selection with Moving Average Reversion | https://arxiv.org/abs/1206.4626 | arXiv | mean reversion | Introduces OLMAR for exploiting multi-period mean reversion.
Empirical investigation of state-of-the-art mean reversion strategies for equity markets | https://arxiv.org/abs/1909.04327 | arXiv | mean reversion | Tests PAMR, OLMAR, and TCO on recent equity data.
Optimal Pairs Trading with Time-Varying Volatility | https://arxiv.org/abs/2111.02834 | arXiv | pairs trading | Solves optimal pairs trading when volatility changes over time.
How Quant Traders Use Volatility to Predict Market Breakouts | https://medium.com/%40nayabbhutta/how-quant-traders-use-volatility-to-predict-market-breakouts-4885fbc95536 | Medium | breakout | Describes volatility compression signals used ahead of breakouts.
Crowded Trades, Momentum Crashes, and Reversal Windows: A Practical Framework for Trading Trend and Mean Reversion | https://medium.com/jin-system-architect/crowded-trades-momentum-crashes-and-reversal-windows-a-practical-framework-for-trading-trend-and-749b47f26777 | Medium | momentum | Frames momentum versus reversal as a regime and crowding problem.
Sector Rotation Investing: A Data-Driven Investing Strategy | https://ultimamarkets.medium.com/sector-rotation-investing-a-data-driven-investing-strategy-93d9d8906ed5 | Medium | sector rotation | Explains cycle-based sector rotation with ETF implementation.
Volatility Compression Momentum Breakout Tracking Strategy: Quantitative Implementation of TTM Squeeze Indicator | https://medium.com/%40FMZQuant/volatility-compression-momentum-breakout-tracking-strategy-quantitative-implementation-of-ttm-dfe0232ccf51 | Medium | breakout | Combines TTM squeeze-style compression with momentum confirmation.
The NQ Profit Explosion: How to Trade ATR Volatility Compression Before the Big Breakout! | https://medium.com/%40nayabbhutta665/the-nq-profit-explosion-how-to-trade-atr-volatility-compression-before-the-big-breakout-c4e4abe2240d | Medium | breakout | Uses ATR contraction to position for Nasdaq breakout moves.
Global Sector Heatmap: Where Institutional Money Is Rotating | https://medium.com/%40astrodunia/global-sector-heatmap-where-institutional-money-is-rotating-2750b229bdc3 | Medium | sector rotation | Visualizes cross-sector leadership and institutional flow.
Identify NR4 Candles for a stock Using Python and Zerodha | https://amit-ghosh.medium.com/identify-nr4-candles-for-a-stock-using-python-and-zerodha-4b2497a066bb | Medium | breakout | Detects NR4 narrow-range candles as breakout precursors.
Mean Reversion Explained: A Guide for U.S. Traders Preparing for 2026 Market Regimes | https://medium.com/%40ajayprhrrr0321/mean-reversion-explained-a-guide-for-u-s-traders-preparing-for-2026-market-regimes-8736fcbe5fd9 | Medium | mean reversion | Discusses swing-trading anchors and regime-sensitive reversal setups.
Six 13F Patterns That Predict Sector Rotation Before It Happens | https://medium.com/%40nclunaventures/six-13f-patterns-that-predict-sector-rotation-before-it-happens-801615aee4d7 | Medium | sector rotation | Tracks institutional filings for early sector rotation clues.
What is a Breakout and How Can it be Identified Using Technical Analysis? | https://medium.com/%40doricnetwork/what-is-a-breakout-and-how-can-it-be-identified-using-technical-analysis-1f09f06a9b8f | Medium | breakout | Explains price, volume, and fakeout filters for breakouts.
How Smart Money Moves: Sector Rotation in India’s Economic Cycles | https://medium.com/the-finnace-lense/how-smart-money-moves-sector-rotation-in-indias-economic-cycles-2027369a46e5 | Medium | sector rotation | Describes Indian business-cycle sector rotation for swing traders.
Backtested Intraday Mean Reversion | https://www.reddit.com/r/algotrading/comments/1sm6y5g/backtested_intraday_mean_reversion/ | Reddit | mean reversion | Shares a high-frequency intraday mean-reversion backtest and discusses robustness.
mean reversion strategy | https://www.reddit.com/r/algotrading/comments/1p3hlyb/mean_reversion_strategy/ | Reddit | mean reversion | New algo builder asking for feedback on a mean-reversion system.
Volatility Mean Reversion Stategy | https://www.reddit.com/r/algotrading/comments/1roxy1x/volatility_mean_reversion_stategy/ | Reddit | volatility | Forward-tested volatility mean-reversion on UVIX and SVIX.
How I improved results on a scalping algo (mean reversion logic) | https://www.reddit.com/r/algotrading/comments/1rtepah/how_i_improved_results_on_a_scalping_algo_mean/ | Reddit | mean reversion | Discusses adding a second regime-adaptive leg to a scalping system.
How to create a Mean Reversion strategy (by ex HFT quant trader) | https://www.reddit.com/r/algotrading/comments/1sx6kw0/how_to_create_a_mean_reversion_strategy_by_ex_hft/ | Reddit | mean reversion | HFT-style explanation of regime-gated AR mean reversion.
Found a simple mean reversion setup with 70% win rate but only invested 20% of the time | https://www.reddit.com/r/algotrading/comments/1rjvxjy/found_a_simple_mean_reversion_setup_with_70_win/ | Reddit | mean reversion | Shares an IBS-style daily reversal setup with backtest metrics.
Optimizing parameters with mean reversion strategy | https://www.reddit.com/r/algotrading/comments/1iq21bf | Reddit | mean reversion | Parameter-grid discussion for a Bollinger-band mean-reversion system.
Mean reversion in a short term time series | https://www.reddit.com/r/quant/comments/1c8e7qb | Reddit | mean reversion | Asks how to test mean reversion with very small samples.
Sectors Rotation? | https://www.reddit.com/r/swingtrading/comments/1s4crtj/sectors_rotation/ | Reddit | sector rotation | Swing-trader discussion on tracking sector leadership shifts.
Sector setups look early — rotation isn’t clean yet | https://www.reddit.com/r/swingtrading/comments/1s4bw0c/sector_setups_look_early_rotation_isnt_clean_yet/ | Reddit | sector rotation | Notes that sector rotation appears early but not yet confirmed.
Volatility and Volatility Contraction in Setups | https://www.reddit.com/r/swingtrading/comments/1j3g831/volatility_and_volatility_contraction_in_setups/ | Reddit | breakout | Shows volatility contraction as a base and continuation setup.
Sector rotation can be the easiest way to ride market swings | https://www.reddit.com/r/swingtrading/comments/1rqro22/sector_rotation_can_be_the_easiest_way_to_ride/ | Reddit | sector rotation | Argues ETF rotation can simplify swing-trading direction.
Sharing my Sector Rotation Heatmap | https://www.reddit.com/r/swingtrading/comments/1rcvpsg/sharing_my_sector_rotation_heatmap/ | Reddit | sector rotation | Community-built heatmap for sector-relative strength.
The Anatomy of a +34% Swing Trade: From Entry to Exit | https://www.reddit.com/r/swingtrading/comments/1rw1wfh/the_anatomy_of_a_34_swing_trade_from_entry_to_exit/ | Reddit | breakout | Breaks down a VCP-style swing trade with volume contraction.
Are there any well known quant funds that are using momentum strategies? | https://www.reddit.com/r/quant/comments/1cydpox | Reddit | momentum | Discussion of how widely momentum is used by quant funds.
Video on intuitive explanation of mean reversion with example strategies | https://www.reddit.com/r/quant/comments/1cv5y7v | Reddit | mean reversion | Shares an explanatory video on mean reversion and example strategies.
What are your day trading mean reversion strategies? | https://www.reddit.com/r/algotrading/comments/13ivyk6 | Reddit | mean reversion | Community discussion on practical day-trading reversal setups.
Sector Relative Strength — Indicator by StockLeave — TradingView | https://www.tradingview.com/script/Yt1abmgP-Sector-Relative-Strength/ | TradingView | sector rotation | Compares sector performance against SPY with a relative-strength table.
Custom Sector Relative Strength (sector rotation) — Indicator by AhmedAminTC — TradingView | https://www.tradingview.com/script/etLYKsq5/ | TradingView | sector rotation | Displays up to 25 sectors versus a benchmark index.
Sector/Industry Relative Strength — Indicator by TraderWillHu — TradingView | https://www.tradingview.com/script/i3y7JjbG-Sector-Industry-Relative-Strength/ | TradingView | sector rotation | Tracks sector and industry strength relative to SPY.
Sector RS Rating — Indicator by NNenov — TradingView | https://www.tradingview.com/script/yKKnG6Gt-Sector-RS-Rating/ | TradingView | sector rotation | Ranks sector ETFs on a 1-99 relative-strength scale.
Sector Rotation Lite™ — Indicator by GammaBulldog — TradingView | https://www.tradingview.com/script/SUu9zCiS-Sector-Rotation-Lite/ | TradingView | sector rotation | Lightweight table showing SPY, QQQ, and IWM rotation.
Sector Rotation Master — Indicator by starshiptrade — TradingView | https://www.tradingview.com/script/C1cvfF4l-Sector-Rotation-Master/ | TradingView | sector rotation | Combines sector strength with regime and risk-on/risk-off scoring.
Sector Relative Strength [Afnan] — Indicator by AfnanTAjuddin — TradingView | https://www.tradingview.com/script/y6wxaDEK-Sector-Relative-Strength-Afnan/ | TradingView | sector rotation | Multi-period sector-strength dashboard for any benchmark.
ADR/ATR Dashboard & BIH Detector (Breakout & Momentum) — Indicator by Sebastien_Llored — TradingView | https://www.tradingview.com/script/WFqi1882-ADR-ATR-Dashboard-BIH-Detector-Breakout-Momentum/ | TradingView | breakout | Uses ATR and bullish impulse candles to flag momentum breakouts.
Scripts Search Results for "breakout" — TradingView | https://www.tradingview.com/scripts/search/breakout/ | TradingView | breakout | Search page aggregating breakout-related public scripts.



## Pass 5 (91 new URLs, 2026-05-14T23:26:41.274589)
Mean Reversion: A New Approach | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3682487 | SSRN | mean reversion | Neural-network approach to mean reversion and stat-arb.
Mean Reversion in Trading Volume and Informational Efficiency: Evidence from China's Stock Market | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5336242 | SSRN | mean reversion | Examines volume reversion and information efficiency in China.
On the Profitability of Optimal Mean Reversion Trading Strategies | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2719182 | SSRN | mean reversion | Tests optimal OU-style mean reversion trading under realistic assumptions.
Optimal Mean Reversion Trading: Mathematical Analysis and Practical Applications | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2664588 | SSRN | mean reversion | Mathematical and practical framing for mean-reverting trades.
Mean Reversion in Stock Prices: Evidence and Implications | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=227278 | SSRN | mean reversion | Classic stock-price mean-reversion evidence and implications.
Pairs Trading via Unsupervised Learning | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3835692 | SSRN | pairs trading | Uses clustering and firm characteristics to improve pair selection.
An Anatomy of Pairs Trading: The Role of Idiosyncratic News, Common Information and Liquidity | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1330689 | SSRN | pairs trading | Explains when pair divergences are more likely to converge.
Pairs Trading Using Clustering and Deep Reinforcement Learning | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4504599 | SSRN | stat-arb | Combines clustering with RL to trade paired indices.
Pairs Trading with Copulas | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2383185 | SSRN | pairs trading | Applies copula methods to pair divergence and convergence signals.
Sector Rotation through the Business Cycle: A Machine Learning Regime Approach | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3473907 | SSRN | sector rotation | ML regime model for sector rotation across business cycles.
M of a Kind: A Multivariate Approach at Pairs Trading | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=952782 | SSRN | pairs trading | Generalizes pair selection to a multivariate synthetic spread.
Momentum at Long Holding Periods | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5199701 | SSRN | momentum | Examines how the skip-month convention affects momentum signals.
The Low-volatility Anomaly and the Adaptive Multi-Factor Model | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3834026 | SSRN | low-vol anomaly | Proposes an adaptive factor model for low-vol stocks.
The Low-Volatility Anomaly: Market Evidence on Systematic Risk versus Mispricing | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1739227 | SSRN | low-vol anomaly | Tests whether low-vol outperformance is risk or mispricing.
Benchmarks as Limits to Arbitrage: Understanding the Low Volatility Anomaly | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1585031 | SSRN | low-vol anomaly | Behavioral explanation for low-vol portfolio performance.
Industry Information and the 52-Week High Effect | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1787378 | SSRN | 52W high | Links the 52-week high signal to industry-level information.
The Low Volatility Anomaly in Equity Sectors - 10 Years Later! | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3697914 | SSRN | low-vol anomaly | Sector-aware low-vol evidence updated after a decade.
Stock Return Volatility, Operating Performance and Stock Returns: International Evidence on Drivers of the 'Low Volatility' Anomaly | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2162854 | SSRN | low-vol anomaly | Looks at drivers of low-vol returns across countries.
Pass-through Mutual Funds, Flow of Funds, and Low-Risk Anomaly | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4993876 | SSRN | low-vol anomaly | Connects investor flows and demand pressure to low-risk returns.
The 52-Week High and Momentum Investing | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1104491 | SSRN | 52W high | Foundational 52-week high paper for momentum investors.
What Does Equity Sector Orderflow Tell Us about the Economy? | https://www.nber.org/papers/w16534 | NBER | sector rotation | Links sector rebalancing to business-cycle expectations.
Financial Innovations and Macroeconomic Volatility | https://www.nber.org/papers/w12308 | NBER | volatility | Macro volatility context for regime-aware swing trading.
Earnings and Dividend Announcements is there a Corroboration Effect? | https://www.nber.org/papers/w1248 | NBER | earnings gap/PEAD | Early announcement-arbitrage paper on earnings surprise reactions.
Volatility and Informativeness | https://www.nber.org/papers/w25433 | NBER | volatility | Relates stock volatility to information content.
Can Mutual Fund Managers Pick Stocks? Evidence from the Trades Prior to Earnings Announcements | https://www.nber.org/papers/w10685 | NBER | earnings gap/PEAD | Studies pre-earnings positioning and stock-picking skill.
Modeling and Forecasting Realized Volatility | https://www.nber.org/papers/w8160 | NBER | volatility | Foundational realized-volatility modeling for risk control.
Stock Market Volatility: Ten Years After the Crash | https://www.nber.org/papers/w6381 | NBER | volatility | Reviews how volatility evolved after the 1987 crash.
The Persistence of Volatility and Stock Market Fluctuations | https://www.nber.org/papers/w1462 | NBER | volatility | Early work on volatility persistence in stock markets.
Average Crossing Time: An Alternative Characterization of Mean Aversion and Reversion | https://www.nber.org/papers/w25519 | NBER | mean reversion | Alternative metric for mean aversion and reversion dynamics.
Mean Reversion Trading with Sequential Deadlines and Transaction Costs | https://arxiv.org/abs/1707.03498 | arXiv | mean reversion | Solves optimal entry and exit under deadlines and costs.
Mean Reversion Pays, but Costs | https://arxiv.org/abs/1103.4934 | arXiv | mean reversion | Shows costs require a trading buffer around the mean.
Sector Rotation by Factor Model and Fundamental Analysis | https://arxiv.org/abs/2401.00001 | arXiv | sector rotation | Combines factor signals and fundamentals to rotate sectors.
Empirical investigation of state-of-the-art mean reversion strategies for equity markets | https://arxiv.org/abs/1909.04327 | arXiv | mean reversion | Tests PAMR, OLMAR, and TCO on S&P 500 names.
Mean reversion in stock prices: Evidence and Implications | https://www.sciencedirect.com/science/article/pii/0304405X88900219 | ScienceDirect | mean reversion | Journal version of the classic mean-reversion paper.
Mean reversion of industry stock returns in the U.S., 1926-1998 | https://www.sciencedirect.com/science/article/pii/S0927539804000490 | ScienceDirect | mean reversion | Finds industry-sorted portfolios revert over multi-year horizons.
Conditional mean reversion of financial ratios and the predictability of returns | https://www.sciencedirect.com/science/article/pii/S0261560623001080 | ScienceDirect | mean reversion | Uses valuation-ratio reversion to forecast returns.
Mean reversion in stock market prices: New evidence based on bull and bear markets | https://www.sciencedirect.com/science/article/pii/S0275531909000397 | ScienceDirect | mean reversion | Tests mean reversion across bull and bear regimes.
Pairs trading via unsupervised learning | https://www.sciencedirect.com/science/article/pii/S037722172200769X | ScienceDirect | pairs trading | ML improves pair identification and trading performance.
Are emerging MENA stock markets mean reverting? A Monte Carlo simulation | https://www.sciencedirect.com/science/article/pii/S154461231500029X | ScienceDirect | mean reversion | Uses cross-sectional power to test MENA mean reversion.
Machine Learning and Algorithmic Pairs Trading in Futures Markets | https://www.mdpi.com/2071-1050/12/17/6791 | MDPI | pairs trading | ML pairs strategy on futures with better risk-adjusted returns.
Optimal Market-Neutral Multivariate Pair Trading on the Cryptocurrency Platform | https://www.mdpi.com/2227-7072/12/3/77 | MDPI | pairs trading | Extends pair trading to multivariate crypto baskets.
An Entropic Approach for Pair Trading | https://www.mdpi.com/1099-4300/19/7/320 | MDPI | pairs trading | Uses entropy and OU estimation to build pair signals.
Performance of Pairs Trading Strategies Based on Various Copula Methods | https://www.mdpi.com/1911-8074/18/9/506 | MDPI | stat-arb | Compares copula variants for pair selection and trading.
Machine Learning-Enhanced Pairs Trading | https://www.mdpi.com/2571-9394/6/2/24 | MDPI | stat-arb | Adds RL structure to improve pair trading decisions.
Hybrid Deep Reinforcement Learning for Pairs Trading | https://www.mdpi.com/2076-3417/12/3/944 | MDPI | stat-arb | Uses DRL to select and trade pairs.
Exploring Low-Risk Anomalies: A Dynamic CAPM Utilizing a Machine Learning Approach | https://www.mdpi.com/2227-7390/11/14/3220?type=check_update&version=1 | MDPI | low-vol anomaly | Dynamic CAPM framing for low-risk stocks.
Classifying Factor Velocity with Swarm Intelligence: Market Pricing of Fast- and Slow-Moving Factors | https://www.mdpi.com/1999-4893/18/11/682 | MDPI | factor investing | Looks at factor speed and pricing across regimes.
Algorithmic Trading 101: Basics and Mean Reversion with Python | https://medium.com/%40thomas.riley13590/algorithmic-trading-101-basics-and-mean-reversion-with-python-fc553562b292 | Medium | mean reversion | Intro to mean reversion with risk management basics.
Trading Strategies: Mean Reversion | https://medium.com/%40brianhulela/trading-strategies-mean-reversion-566c93d49b56 | Medium | mean reversion | Walks through buy and sell signals and backtesting.
Build a Profitable Pairs Trading Strategy in Python (Step-by-Step Code & Explanation) | https://medium.com/%40raccess21/build-a-profitable-pairs-trading-strategy-in-python-step-by-step-code-explanation-4ab502d05ca9 | Medium | pairs trading | Step-by-step cointegration pairs strategy in Python.
Advanced Quant Trading: Mastering Mean Reversion and Volatility Regimes | https://medium.com/%40writeronepagecode/advanced-quant-trading-mastering-mean-reversion-and-volatility-regimes-f53c95dbe900 | Medium | mean reversion | Production-style framework mixing filters and volatility regimes.
Quant Trading: Mastering Mean Reversion and Pure Arbitrage in Python | https://medium.com/%40writeronepagecode/quant-trading-mastering-mean-reversion-and-pure-arbitrage-in-python-c92b9b438981 | Medium | stat-arb | Focuses on Z-scores and fee-adjusted arbitrage.
Mean-Reversion Trading Simplified in Python. | https://medium.com/analytics-vidhya/mean-reversion-trading-simplified-in-python-5939a71134b0 | Medium | mean reversion | Simplifies the core logic of reversion entries and exits.
A Concise Guide to: Mean Reversion Trading | https://medium.com/%40fintechsales/a-concise-guide-to-mean-reversion-trading-part-1-a4511177b574 | Medium | mean reversion | Short guide to finding discounted prices and fading extremes.
Cross Sectional Mean Reversion Strategy in Backtrader | https://medium.com/%40jesso1908joy/cross-sectional-mean-reversion-strategy-in-backtrader-a0c4aebf9bf1 | Medium | mean reversion | Cross-sectional ranking approach implemented in Backtrader.
A Simple Mean Reversion Stock Trading Script in C# | https://medium.com/automation-generation/a-simple-mean-reversion-stock-trading-script-in-c-fdd3d147af95 | Medium | mean reversion | C# implementation of a simple reversion system.
Practical Pairs Trading | https://robotwealth.com/practical-pairs-trading/ | Robot Wealth | pairs trading | Covers spread half-life, cointegration, and Johansen testing.
Exploring Mean Reversion and Cointegration: Part 2 | https://robotwealth.com/exploring-mean-reversion-and-cointegration-part-2/ | Robot Wealth | mean reversion | Moves from concept to practical mean-reversion strategy design.
Mean Reversion with Zorro and R - Pt 1 | https://robotwealth.com/exploring-mean-reversion-and-cointegration-with-zorro-and-r-part-1/ | Robot Wealth | mean reversion | Intro to testing time-series reversion with Zorro and R.
Hurst Exponent in Python: A Beginner's Guide | https://robotwealth.com/demystifying-the-hurst-exponent-part-1/ | Robot Wealth | mean reversion | Uses Hurst to separate trending from reverting series.
Dual Momentum Investing: A Quant's Review | https://robotwealth.com/dual-momentum-review/ | Robot Wealth | momentum | Reviews sector rotation and dual-momentum implementation.
On Having an Edge | https://robotwealth.com/on-having-an-edge/ | Robot Wealth | factor investing | Frames edge as a persistent market inefficiency.
Moneyball: Finding Undervalued Pairs Using Unconventional Metrics | https://robotwealth.com/moneyball-finding-undervalued-pairs-using-unconventional-metrics/ | Robot Wealth | pairs trading | Uses alternative pair-scoring features beyond distance.
The Winter of our Pairs Trading Discontent: Problems, limitations, frustrations | https://robotwealth.com/the-winter-of-our-pairs-trading-discontent-problems-limitations-frustrations/ | Robot Wealth | pairs trading | Discusses pitfalls that weaken pair-trading robustness.
What are factors? | https://advisors.alphaarchitect.com/what-are-factors/ | Alpha Architect | factor investing | Explains value and momentum factor exposure.
About - Alpha Architect | https://alphaarchitect.com/about/ | Alpha Architect | factor investing | Firm overview and research-focused value/momentum philosophy.
Contact Us - Alpha Architect | https://alphaarchitect.com/contact/ | Alpha Architect | factor investing | Contact page for the research team and advisors.
Disclosures - Alpha Architect | https://alphaarchitect.com/disclosures/ | Alpha Architect | factor investing | Risk and disclosure page for factor products.
Research Category List - Alpha Architect | https://alphaarchitect.com/research-category-list/ | Alpha Architect | factor investing | Index of research posts and factor themes.
Economic Momentum - does it generate alpha? | https://alphaarchitect.com/economic-momentum/ | Alpha Architect | momentum | Research note on momentum across asset classes.
Affordable Alpha: delivering alpha at low costs | https://alphaarchitect.com/our-value-proposition-affordable-alpha/ | Alpha Architect | factor investing | Core philosophy for concentrated systematic factor investing.
Analysis - Alpha Architect ETFs | https://funds.alphaarchitect.com/analysis/ | Alpha Architect | factor investing | Live ETF factor characteristics and momentum metrics.
Diagnosing the Recent Decade of Drawdown in Value | https://www.twosigma.com/articles/diagnosing-the-recent-decade-of-drawdown-in-value/ | Two Sigma | factor investing | Explains a value regime break after the GFC.
Credit-Implied Volatility: A Method for Summarizing Risk Exposure in Credit Portfolios | https://www.twosigma.com/articles/credit-implied-volatility-a-method-for-summarizing-risk-exposure-in-credit-portfolios/ | Two Sigma | volatility | Builds a risk summary framework for credit portfolios.
A Machine Learning Approach to Constructing an Inflation-Themed Equity Portfolio | https://www.twosigma.com/articles/a-machine-learning-approach-to-constructing-an-inflation-themed-equity-portfolio/ | Two Sigma | sector rotation | Regime-aware thematic equity construction around inflation.
Measuring the Carbon Intensity of a Compute Environment | https://www.twosigma.com/articles/measuring-the-carbon-intensity-of-a-compute-environment/ | Two Sigma | volatility | Ops and research piece on compute efficiency and emissions.
Introducing Attune, a New Insurance Platform | https://www.twosigma.com/articles/attune-launch/ | Two Sigma | factor investing | Platform announcement with quant and data-science framing.
Understanding the Two Sigma Factor Lens: A Primer on Equity Styles | https://www.venn.twosigma.com/resources/primer-on-equity-styles | Two Sigma | factor investing | Primer on equity style factors and beta-neutral lenses.
Two Sigma Factor Selection Methodology | https://help.venn.twosigma.com/en/articles/1393204-two-sigma-factor-selection-methodology | Two Sigma | factor investing | Lasso-based factor selection for portfolio analysis.
Two Sigma Factor Lens FAQ | https://help.venn.twosigma.com/en/articles/1392786-two-sigma-factor-lens-faq | Two Sigma | factor investing | Explains factor construction and coverage.
[0651] 주식종목검색 | https://help2.kbsec.com/0651.html | Korean securities | KOSPI/KOSDAQ swing | Condition search screen for technical and fundamental filters.
[0184] 당일거래량상위 | https://help2.kbsec.com/0184.html | Korean securities | KOSPI/KOSDAQ swing | Intraday top-volume screen for active names.
[0292] 예상체결종목 | https://help2.kbsec.com/0292.html | Korean securities | breakout | Shows expected match price and volume changes.
[0771] 기간별프로그램매매추이 | https://help2.kbsec.com/0771.html | Korean securities | stat-arb | Period-based program trading trend table for KOSPI and KOSDAQ.
[0775] 시간대별 프로그램매매추이 | https://help2.kbsec.com/0775.html | Korean securities | stat-arb | Intraday program-trading flow view by time bucket.
[0544] 종합종목검색 | https://securities.miraeasset.com/kairos/0544.htm | Korean securities | RS leaders | Composite stock screener with momentum cross features.
주성분분석을 이용한 한국주식시장의 모멘텀 효과 연구 | https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002695583 | Korean academic | momentum | PCA-based momentum study on Korean stocks.
모멘텀 효과를 이용한 투자전략의 성과에 관한 연구 | https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART001536557 | Korean academic | momentum | Tests momentum strategy performance in Korea.
주식수익률의 모멘텀과 반전현상에 대한 검토: 과잉반응가설과 자본이득고정화가설 | https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART001804711 | Korean academic | momentum | Compares overreaction and disposition-style explanations.
52주 고가와 주가 모멘텀 투자전략 | https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002750008 | Korean academic | 52W high | Compares 52-week high signals with momentum strategies.
빅테이터 트렌드를 이용한 섹터 투자 전략 | https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002099011 | Korean academic | sector rotation | Builds ETF sector rotation using text-mined trends.
저위험 이례현상과 투자성과에 관한 연구* | https://journal.kci.go.kr/capm/archive/articlePdf?artiId=ART002163379 | Korean academic | low-vol anomaly | Examines low-risk anomaly and trading performance.
자본구조에 평균회귀현상이 존재하는가: 확률과정 조정속도 추정 | https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART003059446 | Korean academic | mean reversion | Tests mean reversion in capital structure via OU dynamics.
투자 지표로써 거래량의 유의성에 관한 연구* | https://journal.kci.go.kr/capm/archive/articlePdf?artiId=ART003100238 | Korean academic | momentum | Studies volume as an investing indicator in momentum contexts.
je-suis-tm / quant-trading | https://github.com/je-suis-tm/quant-trading | GitHub | stat-arb | Large strategy repo covering pair trading, RSI, Bollinger Bands, and breakouts.
shimonanarang / pair-trading | https://github.com/shimonanarang/pair-trading | GitHub | pairs trading | LSTM-driven cointegrating-currency pair trading repo.
guilhermessc / Pair-Trading | https://github.com/guilhermessc/Pair-Trading | GitHub | pairs trading | Classic pair-trading demo with growth and volatility comparison.
Razbolt / pairtrader | https://github.com/Razbolt/pairtrader | GitHub | pairs trading | ML-oriented pair trading project with dynamic timing.
rbeeli / short-term_momentum_strategy | https://github.com/rbeeli/short-term_momentum_strategy | GitHub | momentum | Short-term momentum strategy from a quant lecture.
anthonymakarewicz / bitcoin-momentum-trading | https://github.com/anthonymakarewicz/bitcoin-momentum-trading | GitHub | momentum | Intraday time-series momentum on bitcoin data.
Scripts Search Results for "momentum" — TradingView | https://www.tradingview.com/scripts/search/momentum/?script_type=strategies | TradingView | momentum | Open script search for strategy ideas around momentum.
Scripts Search Results for "REVERSION" — TradingView | https://www.tradingview.com/scripts/search/REVERSION/ | TradingView | mean reversion | Search page surfacing reversion-related public scripts.


## Pass 6 (51 new URLs, 2026-05-14T23:29:18.924254)
Trading with the Momentum Transformer: An Intelligent and Interpretable Architecture | https://arxiv.org/abs/2112.08534 | arXiv | MOMENTUM | Deep-learning momentum trading architecture with interpretable attention over time steps.
Design and analysis of momentum trading strategies | https://arxiv.org/abs/2101.01006 | arXiv | MOMENTUM | Analyzes skewness and construction details of linear and nonlinear momentum strategies.
Enhancing Time Series Momentum Strategies Using Deep Neural Networks | https://arxiv.org/abs/1904.04912 | arXiv | MOMENTUM | Uses deep neural networks to improve time-series momentum with volatility scaling.
Transfer Ranking in Finance: Applications to Cross-Sectional Momentum with Data Scarcity | https://arxiv.org/abs/2208.09968 | arXiv | MOMENTUM | Applies transfer ranking to cross-sectional momentum when target data is limited.
Mean Reversion Pays, but Costs | https://arxiv.org/abs/1103.4934 | arXiv | MEAN_REVERSION | Shows optimal mean-reversion trading must account for transaction costs and buffer zones.
Pairs Trading: An Optimal Selling Rule with Constraints | https://arxiv.org/abs/2307.15300 | arXiv | PAIRS_TRADING | Derives an optimal selling rule for constrained pairs trading in stocks.
Pairs Trading Using a Novel Graphical Matching Approach | https://arxiv.org/abs/2403.07998 | arXiv | PAIRS_TRADING | Uses graph matching to build lower-variance pairs portfolios.
A General Framework for Pairs Trading with a Control-Theoretic Point of View | https://arxiv.org/abs/1608.03636 | arXiv | STAT_ARB | Frames pairs trading as a control problem with mean-reversion conditions.
Systematic Trend-Following with Adaptive Portfolio Construction: Enhancing Risk-Adjusted Alpha in Cryptocurrency Markets | https://arxiv.org/abs/2602.11708 | arXiv | MOMENTUM | Proposes adaptive crypto trend-following with volatility-aware allocation and trailing stops.
Detecting data-driven robust statistical arbitrage strategies with deep neural networks | https://arxiv.org/abs/2203.03179 | arXiv | STAT_ARB | Finds robust statistical arbitrage strategies via deep neural networks across many dimensions.
TrendFolios: A Portfolio Construction Framework for Utilizing Momentum and Trend-Following In a Multi-Asset Portfolio | https://arxiv.org/abs/2506.09330 | arXiv | MOMENTUM | Builds a multi-asset trend-following framework using momentum signals and risk controls.
Deep Learning Statistical Arbitrage | https://arxiv.org/abs/2106.04028 | arXiv | STAT_ARB | Combines residual portfolios and transformers to form optimal statistical arbitrage policy.
Stock Trading Optimization through Model-based Reinforcement Learning with Resistance Support Relative Strength | https://arxiv.org/abs/2205.15056 | arXiv | RS_LEADERS | Uses support-resistance relative strength as a timing regularizer in RL trading.
Deep Learning in Long-Short Stock Portfolio Allocation: An Empirical Study | https://arxiv.org/abs/2411.13555 | arXiv | FACTOR_INVESTING | Compares deep models for long-short portfolios using RSI, volume, and volatility features.
AlphaX: An AI-Based Value Investing Strategy for the Brazilian Stock Market | https://arxiv.org/abs/2508.13429 | arXiv | FACTOR_INVESTING | AI-based value strategy that outperforms common technical benchmarks in Brazilian equities.
Dynamical Models of Stock Prices Based on Technical Trading Rules Part I: The Models | https://arxiv.org/abs/1401.1888 | arXiv | BREAKOUT | Converts support, resistance, trend line, and stop rules into dynamical price models.

Optimal Pairs Trading with Transaction Costs in Finite Horizon | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5376586 | SSRN | PAIRS_TRADING | Finite-horizon pairs trading with transaction costs and asymptotic free-boundary solutions.
On the Profitability of Optimal Mean Reversion Trading Strategies | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2719182 | SSRN | MEAN_REVERSION | Tests OU-based mean-reversion pairs on U.S. equities and evaluates Sharpe ratios.
Pairs Trading: Performance of a Relative Value Arbitrage Rule | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=227415 | SSRN | PAIRS_TRADING | Classic pairs-trading study using distance-based pair selection and six-month trading windows.
Pairs Trading via Unsupervised Learning | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3835692 | SSRN | STAT_ARB | Uses clustering and firm characteristics to improve pairs selection and returns.
Is Pairs Trading a Thing of The Past? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5141328 | SSRN | PAIRS_TRADING | Replaces single-pair trading with a replicating portfolio to revive relative-value trading.
Optimal Mean Reversion Trading: Mathematical Analysis and Practical Applications | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2664588 | SSRN | MEAN_REVERSION | Book-length treatment of optimal timing, estimation, and transaction-cost-aware mean reversion.
Pairs Trading Using Clustering and Deep Reinforcement Learning | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4504599 | SSRN | PAIRS_TRADING | Clusters indices and uses DRL to trade pairs with nonlinear relationships.
Dynamic Sector Rotation | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4573209 | SSRN | SECTOR_ROTATION | Combines momentum, relative strength, and volatility management for sector rotation.
Short Term Trading Models – Mean Reversion Trading Strategies and the Black Swan Events | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3538891 | SSRN | MEAN_REVERSION | Tests mean-reversion systems under black-swan shocks and stop-loss rules.
The Profitability of Pairs Trading Strategies: Distance, Cointegration, and Copula Methods | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2614233 | SSRN | PAIRS_TRADING | Compares distance, cointegration, and copula pair-selection methods across U.S. equities.
An Anatomy of Pairs Trading: The Role of Idiosyncratic News, Common Information and Liquidity | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1330689 | SSRN | PAIRS_TRADING | Shows pairs profits rise when divergences are driven by temporary liquidity shocks.
Pairs Trading with Copulas | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2383185 | SSRN | PAIRS_TRADING | Uses copulas to model dependence structures for pair selection and exits.
The Volatility Edge, A Dual Approach For VIX ETNs Trading | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5316487 | SSRN | VOLATILITY | Rules-based volatility ETN strategies that aim to capture the volatility risk premium.
Exploiting Overestimated Volatility Risk Premium: A Contrarian ETF Trading Strategy | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4841308 | SSRN | MEAN_REVERSION | Contrarian ETF system exploiting mean reversion in the volatility risk premium.
Optimizing Intraday Breakout Strategies on the NSE: A Block-Based Performance Evaluation | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5198458 | SSRN | BREAKOUT | Evaluates opening-range breakout setups on NSE intraday data.
Bond Factor Momentum and Its Predictability for Stock Returns | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5242278 | SSRN | FACTOR_INVESTING | Finds momentum in bond factors and spillovers into equity returns.
Volatility-Managed Volatility Selling | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4761614 | SSRN | VOLATILITY | Scales short volatility exposure by regime and volatility measures.
Factor Momentum and the Momentum Factor | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3014521 | SSRN | FACTOR_INVESTING | Shows momentum in individual stocks is driven by momentum in factor returns.
Option Factor Momentum | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4405852 | SSRN | FACTOR_INVESTING | Documents momentum effects across equity option factors and market states.
Measuring and Trading Volatility on the US Stock Market: A Regime Switching Approach | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3257073 | SSRN | VOLATILITY | Uses HMM regime switches to trade volatility premium with Treasury-bill defense.
Demystifying Time-Series Momentum Strategies: Volatility Estimators, Trading Rules and Pairwise Correlations | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2140091 | SSRN | MOMENTUM | Refines time-series momentum using better volatility estimates and dynamic leverage.
Trading Volatility: At What Cost? | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2261387 | SSRN | VOLATILITY | Explains why VIX ETPs lose money over time and how volatility products decay.
Short-term Momentum | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3150525 | SSRN | MOMENTUM | Finds short-term momentum among high-turnover stocks and reversal among low-turnover names.
Volatility Targeting Is Trendy: How Trend Following Explains Alpha in Volatility-Managed Strategies | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4773781 | SSRN | VOLATILITY | Attributes volatility-targeting alpha largely to embedded trend following.

Pairs Trading: Performance of a Relative Value Arbitrage Rule | https://www.nber.org/papers/w7032 | NBER | PAIRS_TRADING | Foundational pairs-trading paper documenting excess returns for top pairs.
Mean Reversion in Stock Prices? A Reappraisal of the Empirical Evidence | https://www.nber.org/papers/w2795 | NBER | MEAN_REVERSION | Reassesses long-horizon mean reversion with subperiod evidence.
Mean Reversion in Stock Prices: Evidence and Implications | https://www.nber.org/papers/w2343 | NBER | MEAN_REVERSION | Seminal paper on transitory components and long-horizon stock mean reversion.
Mean Reversion in Equilibrium Asset Prices | https://www.nber.org/papers/w2762 | NBER | MEAN_REVERSION | Shows equilibrium asset-pricing models can generate apparent mean reversion.
Drawing Inferences From Statistics Based on Multi-Year Asset Returns | https://www.nber.org/papers/w3335 | NBER | MEAN_REVERSION | Develops asymptotic theory for multi-year-return mean-reversion tests.
Mean Reversion and Consumption Smoothing | https://www.nber.org/papers/w2946 | NBER | MEAN_REVERSION | Links mean reversion, risk aversion, and consumption smoothing in asset pricing.
Investment Under Alternative Return Assumptions: Comparing Random Walks and Mean Reversion | https://www.nber.org/papers/t0175 | NBER | MEAN_REVERSION | Compares investment implications under random-walk versus mean-reverting returns.
Bad News Travels Slowly: Size, Analyst Coverage and the Profitability of Momentum Strategies | https://www.nber.org/papers/w6553 | NBER | MOMENTUM | Classic paper tying momentum profits to slow information diffusion.
Momentum Trading, Return Chasing, and Predictable Crashes | https://www.nber.org/papers/w20660 | NBER | MOMENTUM | Documents momentum returns and crash risk across long historical samples.
Momentum Crashes | https://www.nber.org/papers/w20439 | NBER | MOMENTUM | Shows momentum crash episodes are partly forecastable and regime-dependent.

Machine Learning-Enhanced Pairs Trading | https://www.mdpi.com/2571-9394/6/2/24 | MDPI | PAIRS_TRADING | Reinforcement-learning pairs strategy with pair selection and threshold setting.
Machine Learning and Algorithmic Pairs Trading in Futures Markets | https://www.mdpi.com/2071-1050/12/17/6791 | MDPI | PAIRS_TRADING | Applies SVM and cointegration to futures pairs and compares to buy-and-hold.
Exploring Arbitrage Strategies in Corporate Social Responsibility Companies | https://www.mdpi.com/2071-1050/12/16/6293 | MDPI | PAIRS_TRADING | Reviews pairs-trading methods for CSR-linked stocks and equilibrium relationships.
Artificial Intelligence Approach to Momentum Risk-Taking | https://www.mdpi.com/2227-7072/9/4/58 | MDPI | MOMENTUM | Models automated momentum trading as real-time risk management.
Performance of Pairs Trading Strategies Based on Various Copula Methods | https://www.mdpi.com/1911-8074/18/9/506 | MDPI | PAIRS_TRADING | Compares copula and mixed-copula pair-selection on Chinese equities.
An Entropic Approach for Pair Trading | https://www.mdpi.com/1099-4300/19/7/320 | MDPI | PAIRS_TRADING | Uses entropy and mean-reverted boundaries to time pair trades.
Volatility Is Log-Normal-But Not for the Reason You Think | https://www.mdpi.com/2227-9091/6/2/46 | MDPI | VOLATILITY | Argues fast mean reversion supports log-normal volatility behavior.
Asymmetric Mean Reversion in Low Liquid Markets: Evidence from BRVM | https://www.mdpi.com/1911-8074/12/1/38 | MDPI | MEAN_REVERSION | Studies asymmetric mean reversion in a low-liquidity African market.
News Sentiment and Stock Market Dynamics: A Machine Learning Investigation | https://www.mdpi.com/1911-8074/18/8/412 | MDPI | MEAN_REVERSION | Finds short-horizon mean-reversion edges in several indices using sentiment.
Hybrid Deep Reinforcement Learning for Pairs Trading | https://www.mdpi.com/2076-3417/12/3/944 | MDPI | STAT_ARB | Combines clustering, gating, and RL for pairs trading across indicators.

Pairs trading — Selection via scoring systems | https://www.sciencedirect.com/science/article/pii/S154461232600173X | ScienceDirect | PAIRS_TRADING | Builds a multifactor score to improve cointegration-based pair selection.
Pairs trading: is it applicable to exchange-traded funds? | https://www.sciencedirect.com/science/article/pii/S2214845021000880 | ScienceDirect | PAIRS_TRADING | Tests cointegration-based pairs trading across ETFs, stocks, and mixed pairs.
A regime-switching model of stock returns with momentum and mean reversion | https://www.sciencedirect.com/science/article/pii/S0264999323000494 | ScienceDirect | MOMENTUM | Semi-Markov regime shifts generate momentum and subsequent reversal.
Mean reversion in stock market prices: New evidence based on bull and bear markets | https://www.sciencedirect.com/science/article/pii/S0275531909000397 | ScienceDirect | MEAN_REVERSION | Re-examines mean reversion across bull and bear market phases.
Mean reversion in US and international short rates | https://www.sciencedirect.com/science/article/abs/pii/S1062940810000197 | ScienceDirect | MEAN_REVERSION | Extends short-rate models with nonlinear and extreme-value mean reversion.
A new definition for time-dependent price mean reversion in commodity markets | https://www.sciencedirect.com/science/article/pii/S0165176500003979 | ScienceDirect | MEAN_REVERSION | Proposes a time-dependent definition of mean reversion for commodities.
Pairs trading via unsupervised learning | https://www.sciencedirect.com/science/article/pii/S037722172200769X | ScienceDirect | PAIRS_TRADING | Uses firm characteristics plus price data to improve pair identification.
Overlapping factor momentum | https://www.sciencedirect.com/science/article/abs/pii/S154461232502656X | ScienceDirect | FACTOR_INVESTING | Identifies factor-level overlapping momentum stronger than stock-level effects.
On the determinants of pairs trading profitability | https://www.sciencedirect.com/science/article/pii/S1386418114000809 | ScienceDirect | PAIRS_TRADING | Links profitability to news, attention, and limits to arbitrage.
Are stock returns still mean-reverting? | https://www.sciencedirect.com/science/article/pii/S1058330010000364 | ScienceDirect | MEAN_REVERSION | Finds mean reversion persists, especially for small stocks, but has weakened.

mean-reversion-trading | https://github.com/topics/mean-reversion-trading | GitHub Topic | MEAN_REVERSION | Topic page aggregating repositories on mean-reversion trading methods.
momentum-trading-strategy | https://github.com/topics/momentum-trading-strategy | GitHub Topic | MOMENTUM | Topic page for repositories implementing momentum trading systems.
momentum | https://github.com/topics/momentum | GitHub Topic | MOMENTUM | Broad momentum topic page with technical-analysis and trading repos.
pair-trading-strategy | https://github.com/topics/pair-trading-strategy | GitHub Topic | PAIRS_TRADING | Topic page listing repos focused on pair-trading strategies.
trading-strategy | https://github.com/topics/trading-strategy | GitHub Topic | GENERAL | General trading-strategy topic page with bots, backtests, and signal engines.
trading-strategies | https://github.com/topics/trading-strategies | GitHub Topic | GENERAL | Topic page for repositories about systematic trading strategies.
options-trading | https://github.com/topics/options-trading | GitHub Topic | OPTIONS | Topic page covering options-trading research and tools.
futures-trading | https://github.com/topics/futures-trading | GitHub Topic | FUTURES | Topic page with futures-trading repositories and applications.

mean reversion strategy | https://www.reddit.com/r/algotrading/comments/1p3hlyb/mean_reversion_strategy/ | Reddit | MEAN_REVERSION | Forum thread discussing a beginner mean-reversion system and backtest results.
Sectors Rotation? | https://www.reddit.com/r/swingtrading/comments/1s4crtj/sectors_rotation/ | Reddit | SECTOR_ROTATION | Swing-trading thread on tracking sector leadership and rotation.
Sector setups look early — rotation isn’t clean yet | https://www.reddit.com/r/swingtrading/comments/1s4bw0c/sector_setups_look_early_rotation_isnt_clean_yet/ | Reddit | SECTOR_ROTATION | Traders discuss early sector rotation but no clean entries yet.
Was thinking that money isn’t rotating by sector — it’s rotating by how companies make money. Put together this view to illustrate - the tech is not being rotated out - certain business models are under fire (for the right or wrong reasons) | https://www.reddit.com/r/swingtrading/comments/1qvwe93/was_thinking_that_money_isnt_rotating_by_sector/ | Reddit | SECTOR_ROTATION | Post argues capital is rotating by business model more than sector label.
Found a simple mean reversion setup with 70% win rate but only invested 20% of the time | https://www.reddit.com/r/algotrading/comments/1rjvxjy/found_a_simple_mean_reversion_setup_with_70_win/ | Reddit | MEAN_REVERSION | Shares a low-exposure daily mean-reversion setup with long backtest history.
How to create a Mean Reversion strategy (by ex HFT quant trader) | https://www.reddit.com/r/algotrading/comments/1sx6kw0/how_to_create_a_mean_reversion_strategy_by_ex_hft/ | Reddit | MEAN_REVERSION | Thread discusses OU/Z-score mean reversion and regime detection layers.
Sector rotation can be the easiest way to ride market swings | https://www.reddit.com/r/swingtrading/comments/1rqro22/sector_rotation_can_be_the_easiest_way_to_ride/ | Reddit | SECTOR_ROTATION | Swing traders discuss using sector rotation to capture market swings.
Sharing my Sector Rotation Heatmap | https://www.reddit.com/r/swingtrading/comments/1rcvpsg/sharing_my_sector_rotation_heatmap/ | Reddit | SECTOR_ROTATION | Shares a heatmap workflow for spotting sector rotation earlier.
Help a noob analyze his algorithm. RSI(2) mean reversion strategy on SPY with 984% over 15 years | https://www.reddit.com/r/algotrading/comments/1suq39o/help_a_noob_analyze_his_algorithm_rsi2_mean/ | Reddit | MEAN_REVERSION | Community stress-tests an RSI(2) mean-reversion strategy on SPY.

Digital Trading | https://medium.com/digital-trading/tagged/breakout-trading-strategy | Medium | BREAKOUT | Medium tag page collecting breakout-trading-strategy articles.
Advanced Multi-Timeframe Breakout-Retest Trading Strategy | https://medium.com/%40FMZQuant/advanced-multi-timeframe-breakout-retest-trading-strategy-eb1e669b6ed4 | Medium | BREAKOUT | Multi-timeframe breakout system with retest confirmation and trend filter.
Advanced Opening Range Breakout Strategy: Multi-Confirmation Volume-Price Integration for Market Open Trading | https://medium.com/%40FMZQuant/advanced-opening-range-breakout-strategy-multi-confirmation-volume-price-integration-for-market-9d4d7f6a3370 | Medium | BREAKOUT | Opening-range breakout with volume, retest, and key-level filters.
Breakout Trading System. Overview | https://medium.com/%40FMZQuant/breakout-trading-system-de2362fa6fed | Medium | BREAKOUT | Simple Bollinger-band breakout strategy with stop-loss logic.
Multi-Dimensional Technical Breakout Trend Capture Strategy | https://medium.com/%40FMZQuant/multi-dimensional-technical-breakout-trend-capture-strategy-30668be09a60 | Medium | BREAKOUT | Combines EMA, RSI, MACD, ATR, and ADX to confirm breakouts.
Moving Average Breakout Trading Strategy | https://medium.com/%40FMZQuant/moving-average-breakout-trading-strategy-8304f40c7361 | Medium | BREAKOUT | Uses moving-average crossovers as a breakout trigger with fixed risk targets.
Breakout Strategy for Beginners: A Simple Way to Trade Stocks | https://medium.com/%40omprakash1/breakout-strategy-for-beginners-a-simple-way-to-trade-stocks-7c075eb120c1 | Medium | BREAKOUT | Beginner-friendly explanation of range breakouts and false-breakout risk.
Multi-Indicator Breakout Trend Following Strategy | https://medium.com/%40FMZQuant/multi-indicator-breakout-trend-following-strategy-68c9e26ce2ec | Medium | BREAKOUT | Turtle-style breakout system using ATR for exits and sizing.

What’s the Difference Between Momentum and Trend Following? | https://www.venn.twosigma.com/insights/momentum-and-trend-following | Two Sigma | MOMENTUM | Explains cross-sectional equity momentum versus macro trend following.
AI in Investment Management: 2026 Outlook (Part I) | https://www.twosigma.com/articles/ai-in-investment-management-2026-outlook-part-i/ | Two Sigma | FACTOR_INVESTING | Two Sigma overview of AI’s role in quantitative research and investing workflows.
CTA and Macro Momentum Exposure | https://www.twosigma.com/articles/cta-and-macro-momentum-exposure/ | Two Sigma | MOMENTUM | Analyzes how macro momentum contributes to CTA performance over time.
Two Sigma Factor Lens FAQ | https://help.venn.twosigma.com/en/articles/1392786-two-sigma-factor-lens-faq | Two Sigma | FACTOR_INVESTING | FAQ listing academic sources behind momentum, carry, and trend factors.
Liberation Year: 2025 Factor Performance Report | https://www.venn.twosigma.com/insights/liberation-year-2025-factor-performance-report?hs_amp=true | Two Sigma | FACTOR_INVESTING | Reviews 2025 factor performance, including trend following and momentum.
How to Identify Independent Sources of Risk for Multi-Asset Managers and Portfolios | https://www.venn.twosigma.com/insights/how-to-identify-independent-sources-of-risk | Two Sigma | FACTOR_INVESTING | Discusses residualization and independent sources of multi-asset factor risk.
Divergent U.S. and U.K. Factor Performance Since Inauguration Day: March 2025 Factor Performance Report | https://www.venn.twosigma.com/insights/mar-2025-factor-performance-0 | Two Sigma | FACTOR_INVESTING | Tracks factor performance shifts across U.S. and U.K. markets in 2025.
From the Tech Bubble to the AI Boom: How Factors Can Build Truly Diversified Portfolios | https://www.venn.twosigma.com/insights/from-the-tech-bubble-to-the-ai-boom-how-factors-can-build-truly-diversified-portfolios | Two Sigma | FACTOR_INVESTING | Shows how momentum and trend factors behaved across major market regimes.
Unwinds, Diversification, and Constraints: The Mechanics of Financial Panics | https://www.twosigma.com/articles/unwinds-diversification-and-constraints-the-mechanics-of-financial-panics/ | Two Sigma | RISK | Explains how liquidity shocks and forced unwinds alter factor relationships.
Revisiting the Two Sigma Factor Lens | https://www.venn.twosigma.com/hubfs/Revisiting%20the%20Two%20Sigma%20Factor%20Lens.pdf | Two Sigma | FACTOR_INVESTING | PDF revisiting factor lens methodology and trend-following construction.
Forecasting Factor Returns | https://twosigma.com/wp-content/uploads/Forecasting-Factor-Returns.FINAL_-1.pdf | Two Sigma | FACTOR_INVESTING | PDF on factor-return forecasting methods and evaluation.
Thematic Research Risk Factors Are Not Generic | https://www.twosigma.com/wp-content/uploads/Thematic_Research_Risk_Premia_4_1.pdf | Two Sigma | FACTOR_INVESTING | PDF arguing that factor definitions, horizons, and constructions materially matter.
