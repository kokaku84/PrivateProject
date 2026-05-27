### 1. Top 20 most valuable resources for KR SwingAI

1. **한국주식시장에서의 위험관리 모멘텀 투자전략**  
   https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART002222130  
   한국 주식에서 “모멘텀 + 위험관리”를 직접 다루므로 BEAR-month false positive 차단에 가장 직접적이다.  
   **Branch:** main, A

2. **52주 고가와 주가 모멘텀 투자전략**  
   https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002750008  
   한국 시장에서 52주 고가 신호가 전통 모멘텀보다 우수하다는 요약이 있어 KOSPI/KOSDAQ RS 필터로 바로 테스트 가능하다.  
   **Branch:** A, main

3. **주성분분석을 이용한 한국주식시장의 모멘텀 효과 연구**  
   https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002695583  
   개별 종목 노이즈보다 공통 모멘텀 성분을 쓰는 접근이라 한국 중소형주 노이즈 완화에 유용하다.  
   **Branch:** A

4. **빅테이터 트렌드를 이용한 섹터 투자 전략**  
   https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002099011  
   한국 ETF/섹터 로테이션을 텍스트 트렌드로 보강하는 자료라 Branch A의 섹터 선별을 강화할 수 있다.  
   **Branch:** A, main

5. **투자 지표로써 거래량의 유의성에 관한 연구**  
   https://journal.kci.go.kr/capm/archive/articlePdf?artiId=ART003100238  
   한국 시장에서 거래량의 투자 신호성을 다루므로 돌파/반등 신호에 RVOL 필터를 붙이는 근거가 된다.  
   **Branch:** A, B

6. **ETF 보유지분이 기초자산 주식의 가격 모멘텀에 미치는 영향: 한국 시장을 중심으로**  
   https://kiss.kstudy.com/DetailOa/Ar?key=54607861  
   ETF 보유와 유동성이 한국 개별주 모멘텀을 강화한다는 요약은 “기관/ETF 수급이 붙은 종목만 거래” 필터로 구현 가능하다.  
   **Branch:** A

7. **Winners & Losers in Motion: A Market-State Momentum Signal that Reverses Roles for Robust Returns**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5130289  
   시장 상태에 따라 winner-following과 loser-reversal을 전환하고 drawdown 감소를 보고하므로 SIDEWAYS/Bear 분기 개선에 직접적이다.  
   **Branch:** A, B, main

8. **Momentum, Market Volatility, and Reversal**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4342008  
   과거 변동성이 높을 때 모멘텀 대신 반전을 쓰는 구조라 2024-01 같은 BEAR false positive 방어에 적합하다.  
   **Branch:** A, B

9. **Momentum Crashes**  
   https://www.nber.org/papers/w20439  
   모멘텀 crash가 예측 가능하고 동적 버전으로 완화 가능하다는 핵심 자료로, main trend-following의 kill-switch 설계에 중요하다.  
   **Branch:** main, A

10. **Short-term Momentum**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3150525  
   고회전 종목은 단기 모멘텀, 저회전 종목은 반전이라는 구분이 한국 소형주/테마주에 매우 실용적이다.  
   **Branch:** A, B

11. **Empirical investigation of state-of-the-art mean reversion strategies for equity markets**  
   https://arxiv.org/abs/1909.04327  
   PAMR/OLMAR/TCO를 실제 주식 데이터에 비교한 자료라 Branch B의 단순 RSI보다 포트폴리오형 반전 룰 후보를 준다.  
   **Branch:** B

12. **Mean Reversion Pays, but Costs**  
   https://arxiv.org/abs/1103.4934  
   평균회귀는 비용 버퍼 없이는 깨진다는 점을 수학적으로 보여주므로 한국 거래세/슬리피지 반영에 필수다.  
   **Branch:** B

13. **Mean Reversion Trading with Sequential Deadlines and Transaction Costs**  
   https://arxiv.org/abs/1707.03498  
   5-10일 보유라는 SwingAI의 유한 보유기간에 맞춰 진입/청산 임계값을 잡는 데 직접 연결된다.  
   **Branch:** B

14. **Short Term Trading Models – Mean Reversion Trading Strategies and the Black Swan Events**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3538891  
   블랙스완과 손절 규칙을 평균회귀 시스템에 직접 붙인 자료라 BEAR-month 필터 설계에 유용하다.  
   **Branch:** B, main

15. **A Mean Reversion Strategy with 2.11 Sharpe**  
   https://www.reddit.com/r/algotrading/comments/1cwsco8/a_mean_reversion_strategy_with_211_sharpe/  
   IBS와 밴드 기반 SPY 평균회귀로 2.11 Sharpe를 주장한 실전형 자료라 Branch B 룰 프로토타입에 좋다.  
   **Branch:** B

16. **Found a simple mean reversion setup with 70% win rate but only invested 20% of the time**  
   https://www.reddit.com/r/algotrading/comments/1rjvxjy/found_a_simple_mean_reversion_setup_with_70_win/  
   낮은 노출, 높은 승률 구조는 SIDEWAYS coverage를 늘리되 BEAR 노출을 제한하는 데 적합하다.  
   **Branch:** B

17. **Sector Rotation Strategies in the TSX 60: Comprehensive Analysis**  
   https://www.mdpi.com/1911-8074/19/1/70  
   72개 섹터 로테이션 변형과 Sharpe/DD를 비교한 자료라 한국 WICS/업종 로테이션으로 이식 가능하다.  
   **Branch:** A, main

18. **Dynamic Sector Rotation**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4573209  
   모멘텀, 상대강도, 변동성 관리를 합친 섹터 로테이션이라 Branch A의 상위 섹터 선택에 바로 쓸 수 있다.  
   **Branch:** A

19. **Pairs Trading via Unsupervised Learning**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3835692  
   클러스터링과 기업 특성으로 pair selection을 개선하므로 한국 동종업종 내 시장중립 mean-reversion 후보가 된다.  
   **Branch:** B

20. **An Anatomy of Pairs Trading: The Role of Idiosyncratic News, Common Information and Liquidity**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1330689  
   pair divergence가 일시적 유동성 충격일 때 수익성이 높다는 점은 한국 소형주 mean-reversion에서 매우 중요하다.  
   **Branch:** B

### 2. 5 surprising or rare techniques worth investigating

1. **시장 상태별 모멘텀/반전 역할 전환**  
   핵심 자료: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5130289, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4342008  
   단순히 “상승장 모멘텀, 횡보장 반전”이 아니라 **고변동 후에는 winner가 아니라 loser 반등을 산다**는 구조가 중요하다. SwingAI에서는 `market_state = {bull_low_vol, sideways_low_vol, stress_high_vol, bear}`로 나누고, `stress_high_vol`에서는 Branch A를 끄고 Branch B만 허용하는 식이 가장 현실적이다.

2. **회전율/유동성에 따른 단기 모멘텀 vs 반전 분기**  
   핵심 자료: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3150525  
   고회전 종목은 단기 추세 지속, 저회전 종목은 반전이라는 아이디어는 한국 테마주에 특히 맞다. 룰은 `20d turnover percentile > 70`이면 Branch A, `< 35`이면 Branch B 후보로 보내는 방식.

3. **ETF 보유/수급 기반 한국 모멘텀 강화 필터**  
   핵심 자료: https://kiss.kstudy.com/DetailOa/Ar?key=54607861  
   한국에서는 ETF 편입/수급이 붙은 종목의 가격 모멘텀이 강화될 수 있다. KODEX/TIGER 주요 ETF 구성종목, ETF 순자산 증가, 업종 ETF 상대강도를 같이 쓰면 단순 가격 RS보다 생존성이 높을 가능성이 있다.

4. **평균회귀에 “거래비용 버퍼 + 유한 기한”을 강제**  
   핵심 자료: https://arxiv.org/abs/1103.4934, https://arxiv.org/abs/1707.03498  
   평균회귀를 RSI 임계값으로만 만들면 과매매 구간에서 계속 물린다. Branch B는 `expected_reversion_to_mid > 2 * cost + slippage + risk_buffer`일 때만 진입하고, 5-7일 안에 평균 복귀가 없으면 청산해야 한다.

5. **pair divergence 원인 분해: 뉴스/공통정보/유동성**  
   핵심 자료: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1330689  
   한국 동종업종 pair trade에서 한쪽이 급락했다고 무조건 long 하면 실적/공시 악재에 당한다. `idiosyncratic bad news`가 있는 괴리는 제외하고, 공통 업종은 정상인데 한 종목만 유동성 충격으로 밀린 경우만 산다.

### 3. Common pitfalls across many sources

- **BEAR regime에서 mean reversion을 무조건 켜는 것**  
  평균회귀 자료는 공통적으로 비용, 추세 붕괴, tail event를 경고한다. 특히 https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3538891 와 https://arxiv.org/abs/1103.4934 관점에서 Branch B는 “낙폭 과대”가 아니라 “복귀 가능성이 비용과 tail risk를 이기는 경우”만 진입해야 한다.

- **모멘텀 crash를 무시하는 것**  
  https://www.nber.org/papers/w20439 와 https://www.nber.org/papers/w20660 은 모멘텀 수익이 crash risk를 동반한다고 본다. 한국 테마/2차전지/AI/바이오 같은 crowded sector에서는 `RS high + vol spike + index breakdown` 조합을 강제 no-trade로 둬야 한다.

- **섹터 로테이션을 단일 업종명 기준으로 보는 것**  
  Reddit 자료 중 https://www.reddit.com/r/swingtrading/comments/1qvwe93/ 는 돈이 전통 섹터보다 비즈니스 모델로 이동할 수 있다고 지적한다. 한국도 “반도체/배터리/방산/화장품”처럼 테마와 수출 민감도가 섹터보다 강할 수 있으므로 WICS 업종만 쓰면 늦다.

- **Backtest metric만 보고 Reddit/Medium 룰을 그대로 이식하는 것**  
  2.11 Sharpe, 70% win rate 자료는 프로토타입 가치는 있지만 SPY/ES/NQ 기반이다. 한국 현물은 공매도 제한, 상하한가, 단일가, 거래정지, VI, 호가 공백이 있어 체결 가능성 검증이 별도 필요하다.

- **pair trading을 한국 현물 long-short로 과대평가하는 것**  
  pairs 자료는 많지만 한국 개별주 short가 제약된다. SwingAI가 long-only라면 pair signal은 “상대적으로 덜 오른 강한 종목을 피하고, 일시적으로 눌린 강한 종목을 long”하는 ranking feature로 먼저 써야 한다.

- **RSI/MACD/BB를 여러 개 쌓아놓고 독립 신호처럼 취급하는 것**  
  TradingView/Medium 자료 다수가 같은 가격정보를 중복 사용한다. `RSI<30 + BB lower + stochastic oversold`는 독립 확인이 아니라 같은 과매도 신호의 반복이다. 추가 필터는 가격이 아니라 `market regime`, `sector RS`, `turnover`, `gap/news`, `program flow`여야 한다.

### 4. KR-specific resources

- **한국주식시장에서의 위험관리 모멘텀 투자전략**  
  https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART002222130  
  **Usefulness: high**. 한국 시장 + 위험관리 모멘텀이라 SwingAI의 BEAR safety에 직접 연결된다.

- **52주 고가와 주가 모멘텀 투자전략**  
  https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002750008  
  **Usefulness: high**. 한국 시장에서 52주 고가 신호가 전통 모멘텀보다 좋다는 요약은 Branch A 후보군 선별에 바로 쓸 수 있다.

- **주성분분석을 이용한 한국주식시장의 모멘텀 효과 연구**  
  https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002695583  
  **Usefulness: high**. PCA로 공통 모멘텀 성분을 추출하면 한국 개별주 급등락 노이즈를 줄일 수 있다.

- **모멘텀 효과를 이용한 투자전략의 성과에 관한 연구**  
  https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART001536557  
  **Usefulness: med**. 한국 모멘텀 성과의 기본 근거지만, 현재 문제는 단순 모멘텀이 아니라 regime/false positive라 보조 자료다.

- **주식수익률의 모멘텀과 반전현상에 대한 검토**  
  https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART001804711  
  **Usefulness: high**. 모멘텀과 반전의 공존을 다루므로 Branch A/B 전환 로직에 중요하다.

- **빅테이터 트렌드를 이용한 섹터 투자 전략**  
  https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002099011  
  **Usefulness: high**. 한국 섹터 ETF 로테이션에 텍스트 트렌드를 접목하므로 sector breadth/테마 강도 필터로 전환 가능하다.

- **저위험 이례현상과 투자성과에 관한 연구**  
  https://journal.kci.go.kr/capm/archive/articlePdf?artiId=ART002163379  
  **Usefulness: med**. BEAR 방어용 low-vol 후보군 선별에는 좋지만 5-10일 스윙 신호로는 느릴 수 있다.

- **투자 지표로써 거래량의 유의성에 관한 연구**  
  https://journal.kci.go.kr/capm/archive/articlePdf?artiId=ART003100238  
  **Usefulness: high**. 한국 거래량 신호를 다루므로 RVOL, 거래대금, 회전율 필터의 근거로 가장 실용적이다.

- **KB [0651] 주식종목검색**  
  https://help2.kbsec.com/0651.html  
  **Usefulness: med**. 전략 아이디어보다 구현 가능한 조건검색 항목 확인용이다.

- **KB [0184] 당일거래량상위**  
  https://help2.kbsec.com/0184.html  
  **Usefulness: med**. Branch A 돌파 후보 universe를 intraday liquidity로 제한하는 데 도움된다.

- **KB [0292] 예상체결종목**  
  https://help2.kbsec.com/0292.html  
  **Usefulness: high**. 한국 장전 예상체결/갭 필터는 false breakout과 BEAR 갭다운 회피에 직접적이다.

- **KB [0771]/[0775] 프로그램매매추이**  
  https://help2.kbsec.com/0771.html  
  https://help2.kbsec.com/0775.html  
  **Usefulness: med**. KOSPI 대형주 regime 필터로는 좋지만 KOSDAQ 개별주에는 약할 수 있다.

- **Mirae [0544] 종합종목검색**  
  https://securities.miraeasset.com/kairos/0544.htm  
  **Usefulness: med**. RS/추세/거래량 조건식 구현 항목 확인에 유용하다.

- **dalinaum/rs Korean equity relative-strength ratings**  
  https://github.com/dalinaum/rs  
  **Usefulness: high**. 한국 종목 RS rating 코드가 직접 존재하므로 Branch A 후보 ranking에 즉시 참고 가능하다.

### 5. Implementation priority order

1. **Market-state gate: BEAR hard no-trade except defensive B**  
   Rule sketch: `KOSPI close < MA120` and `KOSPI 20d return < -3%` or `index ATR20 percentile > 80`이면 Branch A/main 신규 진입 금지, Branch B도 `index closes above 3d low`일 때만 허용.  
   Expected effect: 2024-01 같은 BEAR false positives 감소.  
   Integration: **main regime filter**, Branch A/B pre-gate.  
   Sources: https://www.nber.org/papers/w20439, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3538891

2. **Volatility switch: high-vol = reversal, low-vol = momentum**  
   Rule sketch: `market realized_vol_20 > 70th percentile`이면 winner momentum 비활성화, `5d loser but sector RS positive`만 Branch B 후보.  
   Expected effect: SIDEWAYS/Bear에서 추격매수 손실 감소, Branch B coverage 증가.  
   Integration: **Branch router A/B**.  
   Sources: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4342008, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5130289

3. **Korean 52-week-high RS filter**  
   Rule sketch: `close / 252d_high > 0.85`, `RS_3m percentile > 80`, `sector RS_1m > 60`, `price > MA60`; buy pullback or breakout only inside this universe.  
   Expected effect: Branch A BULL EV 개선, low-quality breakouts 감소.  
   Integration: **Branch A universe filter**, main trend-following.  
   Sources: https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART002750008, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1104491

4. **Turnover-based A/B split**  
   Rule sketch: `turnover_20d percentile > 70` and `RVOL_5d > 1.3`이면 Branch A; `turnover_20d percentile < 35` and `gap/news clean`이면 Branch B.  
   Expected effect: SIDEWAYS coverage 증가 without mixing incompatible stocks.  
   Integration: **candidate classifier before branches**.  
   Sources: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3150525, https://journal.kci.go.kr/capm/archive/articlePdf?artiId=ART003100238

5. **IBS-style Branch B with market filter**  
   Rule sketch: long when `IBS = (close-low)/(high-low) < 0.2`, `stock 3d return < -4%`, `KOSPI 20d return > -3%`, `no lower-limit/VI risk`, exit at `IBS > 0.7` or after 3-5 sessions.  
   Expected effect: low-exposure mean-reversion trades increase SIDEWAYS coverage.  
   Integration: **Branch B entry module**.  
   Sources: https://www.reddit.com/r/algotrading/comments/1rjvxjy/found_a_simple_mean_reversion_setup_with_70_win/, https://www.reddit.com/r/algotrading/comments/1cwsco8/a_mean_reversion_strategy_with_211_sharpe/

6. **Cost-buffered z-score reversion**  
   Rule sketch: enter only if `z_20 < -2.0` and `expected move to MA10 > 2.5 * estimated_cost`; exit at `z > -0.3`, stop at `z < -3.2` or `market gate turns bear`.  
   Expected effect: filters weak Branch B setups where theoretical edge is eaten by fees/slippage.  
   Integration: **Branch B scoring and sizing**.  
   Sources: https://arxiv.org/abs/1103.4934, https://arxiv.org/abs/1707.03498

7. **Sector RS confirmation for all long entries**  
   Rule sketch: require stock’s WICS/theme group `RS_20d > KOSPI RS_20d` and group breadth `above MA20 ratio rising 3d`; waive only for pure oversold Branch B.  
   Expected effect: fewer isolated weak-stock buys, better BULL continuation.  
   Integration: **common pre-trade filter**, Branch A stronger.  
   Sources: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4573209, https://www.mdpi.com/1911-8074/19/1/70

8. **VCP / volatility contraction breakout only in BULL or SIDEWAYS-positive**  
   Rule sketch: `ATR20 / ATR60 < 0.75`, `range_10d < range_40d percentile 30`, `volume contraction`, then buy only on `close > 10d high` with `RVOL > 1.5` and market gate not BEAR.  
   Expected effect: improves main/Branch A entries by avoiding noisy breakouts.  
   Integration: **Branch A breakout sub-strategy**.  
   Sources: https://www.tradingsim.com/blog/volatility-contraction-pattern, https://www.tradingview.com/script/filyLJ1l-VCP-Pattern-with-Pocket-Pivots-by-Mark-Minervini/

9. **Pair-relative rebound signal for long-only Korea**  
   Rule sketch: within industry cluster, pick stocks where `spread_z vs peer basket < -2`, but exclude if negative disclosure/earnings shock; long only if peer basket trend is flat/up.  
   Expected effect: Branch B gets more trades while avoiding falling sectors.  
   Integration: **Branch B candidate generator**, not full long-short initially.  
   Sources: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3835692, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1330689

10. **Gap/expected-open filter for Korean open risk**  
   Rule sketch: reject new longs if expected open gap `< -2.5%` on index or stock; for positive gap breakouts require `expected volume percentile > 80` and no immediate fade below open range.  
   Expected effect: reduces open-driven false positives and thin liquidity traps.  
   Integration: **execution/day-entry filter**, Branch A and B.  
   Sources: https://help2.kbsec.com/0292.html, https://help2.kbsec.com/0184.html

### 6. Hard pass — resources to ignore

- **Generic GitHub topic pages**  
  Examples: https://github.com/topics/trading-strategy, https://github.com/topics/backtesting, https://github.com/topics/momentum  
  These are discovery pages, not evidence. Ignore for strategy design except finding code snippets.

- **Crypto bot repositories and Binance/MT5 bots**  
  Examples: https://github.com/LeviathanLevi/BinanceUS-Crypto-Trading-Bot, https://github.com/lucaswrao/crypto-signal-bot, https://github.com/whittlem/pycryptobot  
  Crypto 24/7 microstructure, funding, and volatility are too different from Korean cash equities.

- **VIX/UVIX/SVIX volatility ETN strategies**  
  Examples: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5316487, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4841308, https://www.reddit.com/r/algotrading/comments/1roxy1x/volatility_mean_reversion_stategy/  
  Useful conceptually for regime and vol premium, but not shovel-ready for KOSPI/KOSDAQ individual equities.

- **Pure intraday ES/NQ mean-reversion systems**  
  Example: https://www.reddit.com/r/algotrading/comments/1sm6y5g/backtested_intraday_mean_reversion/  
  Reported Sharpe/DD may be strong, but futures intraday liquidity and 5-10 day Korean stock holds are different. Extract only regime-gating ideas.

- **Medium multi-indicator “AI” scoring systems**  
  Examples: https://medium.com/%40FMZQuant/ai-driven-multi-factor-quantitative-trading-strategy-7ded62032576, https://medium.com/%40FMZQuant/multi-dimensional-technical-breakout-trend-capture-strategy-30668be09a60  
  Mostly correlated indicators stacked together. High overfit risk, low incremental information.

- **Deep reinforcement learning sector/pairs systems as first implementation**  
  Examples: https://www.mdpi.com/2079-9292/14/5/1036, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4504599, https://www.mdpi.com/2076-3417/12/3/944  
  Interesting research, but too much model risk and data hunger for fixing immediate SIDEWAYS coverage and BEAR leakage.

- **Chart-pattern YOLO / visual pattern detection**  
  Example: https://github.com/simoncampos1022/Pattern-Detection-System-Using-YOLO-Model  
  Pattern detection adds complexity without proving edge. Use structured OHLCV VCP/range rules instead.

- **Long-horizon macro/commodity/country-index momentum**  
  Examples: https://quantpedia.com/strategies/time-series-momentum-effect/, https://quantpedia.com/strategies/momentum-effect-in-commodities  
  Good conceptual background, but the holding horizon and asset class mismatch SwingAI’s 5-10 day Korean equity objective.
