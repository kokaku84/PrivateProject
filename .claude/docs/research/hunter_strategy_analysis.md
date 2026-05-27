### 1. Top 20 most valuable resources for KR HunterAI

| # | Resource | Why it matters | Implementation point |
|---:|---|---|---|
| 1 | I analyzed 2,877 breakouts and built a volume filter that grades them A through D — https://www.reddit.com/r/Daytrading/comments/1r19lax/i_analyzed_2877_breakouts_and_built_a_volume/ | 2,877 breakout 표본 기반이라 HunterAI의 `vol>=3x` 단일 컷을 “품질 등급”으로 바꾸는 데 가장 직접적이다. | ML / scoring |
| 2 | Volume on a breakout doesn’t predict whether the stock keeps going... 2,919 breakouts — https://www.reddit.com/r/pinescript/comments/1sfvn0y/volume_on_a_breakout_doesnt_predict_whether_the/ | 거래량은 승률보다 기대 이동폭을 키운다는 결론이 45분 보유 전략의 TP/트레일링 설계에 중요하다. | exit / sizing |
| 3 | You’re not imagining it most breakouts are fakeouts... 2,876 across 99 stocks — https://www.reddit.com/r/swingtrading/comments/1rfn3rf/youre_not_imagining_it_most_breakouts_are/ | raw breakout의 62%가 빠르게 실패했다는 경고는 HunterAI false breakout 방어의 핵심 근거다. | filter / ML |
| 4 | I built a volume breakout filter that grades signals A through D... 77% D-grade noise — https://www.reddit.com/r/Daytrading/comments/1r8foww/i_built_a_volume_breakout_filter_that_grades/ | 신호 대부분을 버리는 쪽이 성능 개선이라는 메시지가 25% 자본 투입 리스크와 맞닿아 있다. | scoring / sizing |
| 5 | I analyzed volume behavior around 500 Triangle breakouts — https://www.reddit.com/r/Daytrading/comments/1qxll95/i_analyzed_volume_behavior_around_500_triangle/ | 형성 구간 거래량보다 돌파봉 거래량 임계값이 더 중요하다는 점은 현재 하드 필터와 직접 연결된다. | filter |
| 6 | Market intraday momentum — https://ideas.repec.org/a/eee/jfinec/v129y2018i2p394-414.html | 고거래량일수록 intraday momentum이 강하다는 학술 근거가 45분 보유 논리를 뒷받침한다. | ML / regime |
| 7 | Enhancing Intraday Momentum Prediction... Volume-Based Information Uncertainty in China — https://ideas.repec.org/a/gam/jijfss/v14y2026i2p47-d1864820.html | 중국 주식시장 연구라 한국 소형주와 시장구조가 미국보다 유사하고, volume uncertainty feature를 제안한다. | ML feature |
| 8 | Relative Volume, StockCharts — https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-volume-rvol | RVOL 정의와 변형을 정리한 기본 자료로, 시간대별 RVOL 정규화 구현의 기준점이다. | filter |
| 9 | Time-based Relative Volume discussion — https://www.reddit.com/r/RealDayTrading/comments/ue4ujq | 장중 시간대별 누적 거래량 비교는 한국장 09:00 초반 쏠림을 보정하는 데 필수다. | filter / ML |
| 10 | ORB + Volume + VWAP Breakout — https://www.tradingview.com/script/7khuDtm8-ORB-Volume-VWAP-Breakout/ | 장초반 돌파, 거래량, VWAP 정렬을 결합해 HunterAI의 진입 타이밍을 좁힐 수 있다. | filter |
| 11 | Opening Range Breakout + VWAP + Volume — https://www.tradingview.com/script/hapKLoXr-Opening-Range-Breakout-VWAP-Volume-ORB-Strategy/ | ORB와 상대거래량, VWAP 필터를 함께 쓰는 구조가 한국 장초반 급등주에 적합하다. | filter / entry |
| 12 | Opening Range Breakout ORB Strategy — https://www.tradingview.com/script/AMsB94Rs-Opening-Range-Breakout-ORB/ | VWAP, volume, ORB size, gap-fill 필터가 있어 단순 장초반 추격을 줄이는 데 좋다. | filter |
| 13 | Gap & Go Day Trading Tool — https://www.tradingview.com/script/R9kXkEbN-Gap-Go-Day-Trading-Tool-Key-Levels-Alerts-Setup-Grading/ | gap, premarket/session levels, VWAP, RVOL, setup grading을 결합한 형태라 한국의 장전 예상체결/시초가 갭 대응 아이디어로 전환 가능하다. | scoring |
| 14 | VWAP & Breakout Volume Confirm — https://www.tradingview.com/script/1o2a05Kf-VWAP-Breakout-Volume-Confirm/ | 10-bar high/low와 1.5x volume spike, VWAP 조건은 HunterAI의 경량 보조 필터로 바로 백테스트 가능하다. | filter |
| 15 | Breakout + Retest + VWAP — https://www.finveroo.com/trading-academy/strategies/technical-confluence/breakout-retest-vwap/ | 즉시 추격 대신 retest 확인을 넣는 방법은 한국 테마주 가짜 돌파 감소에 유효하다. | entry / filter |
| 16 | Volume Profile Strategies, TrendSpider — https://trendspider.com/learning-center/volume-profile-strategies/ | POC, VAH, VAL, volume shelf 기반으로 “위에 매물대가 얇은 돌파”를 선별할 수 있다. | filter / exit |
| 17 | Value Area Breakouts + TP/SL — https://www.tradingview.com/script/enc5AEGf/ | value area 돌파와 TP/SL 구조가 명확해 45분 보유의 목표가/손절가 후보가 된다. | exit |
| 18 | Volume Climax Detector AGPro — https://www.tradingview.com/script/bV5x4Wxe-Volume-Climax-Detector-AGPro-Series/ | volume z-score, spread, close location으로 과열봉을 분리해 상투 진입 방지에 쓸 수 있다. | BEAR safety / exit |
| 19 | DGEN+ OBV + Divergences — https://www.tradingview.com/script/fAdkOKc8-DGEN-On-Balance-Volume-Divergences/ | 가격은 신고가인데 OBV가 못 따라오는 분산 신호는 돌파 실패 확률 feature로 좋다. | ML |
| 20 | Technical Indicator Networks — https://arxiv.org/abs/2507.20202 | 고전 TA 지표를 해석 가능한 신경망 feature로 넣는 접근은 현재 AUC 0.72-0.75 meta-labeling 고도화에 맞다. | ML |

### 2. 5 surprising or rare techniques worth investigating

1. **Time-of-day RVOL / volume clock**
   단순 `현재봉 거래량 / 평균 거래량`보다 “같은 시각의 누적 평균 대비”가 훨씬 중요하다. 자료: Time-based RVol https://www.reddit.com/r/RealDayTrading/comments/ue4ujq, The Volume Clock https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2034858.  
   구현: `rvol_tod = cumulative_volume_since_open / avg_cumulative_volume_at_same_minute`. 한국장은 09:00-09:30 거래량 왜곡이 크므로 기존 `vol>=3x`를 `tod_rvol>=2.0` 또는 `bar_rvol_z>=2.5`로 대체/병행.

2. **Breakout candle close-location score**
   Reddit의 breakout grading 계열 자료들이 반복적으로 “거래량만으로는 부족하고 종가 위치가 중요”하다고 요약된다. 특히 https://www.reddit.com/r/swingtrading/comments/1shuloh/you_check_two_things_on_every_breakout_bar_volume/ 가 직접적이다.  
   구현: `close_location = (close-low)/(high-low)`. 돌파봉은 `>=0.70`, 다음 봉에서 `>=0.55` 유지. 윗꼬리 긴 급등봉은 감점.

3. **Volume climax as no-buy / forced-exit**
   HunterAI는 강한 양봉과 거래량을 좋아하지만, 지나친 volume climax는 진입 신호가 아니라 분산/상투일 수 있다. 자료: AGPro detector https://www.tradingview.com/script/bV5x4Wxe-Volume-Climax-Detector-AGPro-Series/, Zeiierman climax https://www.tradingview.com/script/kaKmPLza-Climax-Volume-Expo/.  
   구현: `volume_z >= 4`, `range_z >= 3`, `close_location < 0.65`이면 신규 매수 금지. 보유 중이면 45분을 기다리지 말고 절반 청산 또는 트레일링 강화.

4. **Liquidity sweep vs true breakout**
   단순 신고가 돌파가 아니라 직전 swing high 위를 찌른 뒤 되밀리는 sweep을 구분한다. 자료: Liquidity Zones & Sweeps https://www.tradingview.com/script/5QdzaN2x-Liquidity-Zones-Sweeps-Abusuhil/, Liquidity map + zones + FVG https://www.tradingview.com/script/O7JYoHVq-liquidity-map-zones-fvg/.  
   구현: 돌파 후 2-3개 1분봉 안에 돌파선 아래 종가가 나오면 immediate exit. 반대로 돌파선 위에서 저거래량 retest 성공 시 ML score 가산.

5. **Volume uncertainty / dispersion feature**
   중국 intraday momentum 논문은 volume-based information uncertainty가 예측력을 높인다고 한다: https://ideas.repec.org/a/gam/jijfss/v14y2026i2p47-d1864820.html.  
   구현: 최근 20개 1분봉의 volume entropy, volume concentration ratio, top-3-bar volume share를 feature화. 한두 봉에만 거래량이 몰린 돌파는 감점하고, 거래량이 계단식으로 증가하는 돌파는 가산.

### 3. Common pitfalls across many sources

- **Volume threshold alone is not alpha.** 2,919 breakout 테스트는 거래량이 hold rate를 크게 바꾸기보다 move size를 키운다고 요약된다: https://www.reddit.com/r/pinescript/comments/1sfvn0y/volume_on_a_breakout_doesnt_predict_whether_the/. HunterAI의 `vol>=3x`는 “진입 허가”가 아니라 “후보군 생성”으로 봐야 한다.

- **Most raw breakouts fail quickly.** 2,876개 테스트에서 대부분의 실패가 몇 개 봉 안에 발생했다는 자료가 있다: https://www.reddit.com/r/swingtrading/comments/1rfn3rf/youre_not_imagining_it_most_breakouts_are/. 45분 고정 보유는 실패 신호가 나온 종목까지 끌고 갈 위험이 있다.

- **VWAP chasing is dangerous.** VWAP 위라고 무조건 매수하면 이미 확장된 자리에서 체결된다. 관련 경고: https://www.reddit.com/r/Daytrading/comments/1op0wdm. VWAP는 “위치 필터”로 쓰되, entry는 retest, consolidation, close quality와 결합해야 한다.

- **Opening spike is not opening drive.** 장초반 +5%와 거래량 급증만으로는 오후까지 유지되는 테마 강도와 다르다. “첫 30분 +5.6% 후 하락” 사례: https://www.reddit.com/r/Daytrading/comments/1t41zdm/stock_spiked_56_in_the_first_30_minutes_this/.

- **Overnight/gap 연구를 intraday 45분 전략에 그대로 쓰면 안 된다.** Volume Shocks and Overnight Returns https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5156605 같은 자료는 흥미롭지만 HunterAI의 장중 45분 보유와 타임프레임이 다르다.

- **해외 premarket 도구를 한국장에 직역하면 왜곡된다.** 미국 premarket high/low 개념은 한국의 시간외단일가, 장전 예상체결, NextTrade 도입 환경과 다르다. 규칙은 “시초가 갭, 09:00-09:05 range, 전일 고가/상한가 잔량” 기준으로 재정의해야 한다.

### 4. KR-specific resources

| Resource | URL | Usefulness | KR commentary |
|---|---|---:|---|
| TJR2세 매매법 | https://blog.naver.com/PostView.nhn?blogId=janggrae2014&logNo=223216040330 | High | 거래대금, 체결속도, 거래량 폭증을 강조해 HunterAI의 한국 단타 감각과 가장 가깝다. |
| 전일 고가 자리에서의 돌파 매매 | https://blog.naver.com/PostView.nhn?blogId=kim-ms-0941&logNo=221670047598 | High | 전일 고가 돌파 + 거래량은 KOSDAQ 테마주에서 매우 실전적인 레벨 필터다. |
| 주식 단타 매매 전략 5가지 | https://tgparkk.github.io/stock/2025/05/11/five-strategies.html | High | 돌파, 갭, 모멘텀, 볼륨, VWAP를 한국 단타 관점에서 묶어 정리해 룰 후보가 많다. |
| 단타매매 | https://blue-rock.tistory.com/849 | Med | 2-5배 거래량, 갭, 장초반 흐름을 다뤄 현재 `vol>=3x` 기준 검증에 유용하다. |
| 주식 고점 돌파 매매 방법 | https://robotisart.tistory.com/1393 | Med | 고점 돌파와 거래량 확인 원칙은 좋지만 정량 백테스트 근거는 약하다. |
| 주식 단타 하는 방법 | https://lunablossom.tistory.com/862 | Med | 장초반, 눌림, 거래량 확인을 다루지만 룰을 코드화하려면 추가 정제가 필요하다. |
| VWAP 기관 세력 평단가 단타 활용 | https://system-trading-bot.tistory.com/136 | Med | 한국어 VWAP 단타 설명으로 운영자 해석에는 좋지만 과최적화 주의. |
| 거래량 가중 평균값 VWAP — TradingView KR | https://kr.tradingview.com/support/solutions/43000502018/ | High | 공식 VWAP 계산/세션 리셋 설명이라 구현 기준으로 적합하다. |
| 동적 앵커링 VWAP + 거래량 분포 전략 | https://www.fmz.com/lang/ko/strategy/494322 | Med | anchored VWAP, volume distribution, RSI, anomaly를 섞은 코드형 아이디어가 있다. |
| DAISHIN RESEARCH 2026.02.10 | https://file.alphasquare.co.kr/media/pdfs/market-report/%EC%BD%94%EC%8A%A4%ED%94%BC%EB%8A%9420260211%EB%8C%80%EC%8B%A0%EC%A6%9D%EA%B6%8C. | Med | 시장 전체 거래대금/수급 regime 판단에는 좋지만 종목 진입 룰과는 거리가 있다. |
| 변동성구간 거래비용 분석 | https://www.samsungpop.com/common.do?cmd=down&contentType=application%2Fpdf&fileName=1040%2F2020052117394703K_01_09.pdf&inlineYn=Y&saveKey=research.pdf | High | VWAP 대비 체결비용과 변동성 구간을 다뤄 slippage 모델 개선에 유용하다. |
| 넥스트레이드 가이드 | https://blog.naver.com/PostView.naver?blogId=junyoung8902s&logNo=223751152615 | Med | 거래시간 변화와 장전/장후 반응 구조 변화 확인용. 전략 alpha 자료는 아니다. |

### 5. Implementation priority order

1. **Breakout quality grade A-D**
   Rule: 기존 4 hard filters 통과 후 `volume_rvol`, `close_location`, `breakout_distance`, `retest_success`, `vwap_position`으로 0-100점 산출. 70점 이상만 진입, 55-70은 ML threshold 상향.  
   Expected effect: false breakout 감소, 25% capital allocation의 tail loss 축소.  
   Integration: ML / sizing.  
   Data basis: 2,877 breakout grading https://www.reddit.com/r/Daytrading/comments/1r19lax/i_analyzed_2877_breakouts_and_built_a_volume/.

2. **Time-of-day RVOL replace raw 3x**
   Rule: `bar_volume / avg_same_minute_bar_volume >= 2.5` 또는 `cumulative_volume / avg_same_time_cum_volume >= 2.0`. 장초반 09:00-09:05는 별도 threshold.  
   Expected effect: 장초반 자연 거래량 증가를 “이상 거래량”으로 오인하는 문제 완화.  
   Integration: 4 hard filters.  
   Basis: RVOL StockCharts https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-volume-rvol, time-based RVOL https://www.reddit.com/r/RealDayTrading/comments/ue4ujq.

3. **Close-location / upper-wick veto**
   Rule: 양봉이더라도 `close_location < 0.65` 또는 `upper_wick/range > 0.35`이면 진입 금지.  
   Expected effect: 급등 후 매도 맞은 상투봉 회피.  
   Integration: hard filter after 양봉.  
   Basis: breakout bar quality resources https://www.reddit.com/r/swingtrading/comments/1shuloh/you_check_two_things_on_every_breakout_bar_volume/.

4. **Opening range context**
   Rule: 09:00-09:05 또는 09:00-09:15 range high 돌파, 돌파봉 종가가 range high 위, VWAP 위, volume threshold 충족 시 가산. 이미 range high에서 2% 이상 이격되면 추격 감점.  
   Expected effect: intraday timing 개선.  
   Integration: scoring / ML.  
   Basis: ORB + Volume + VWAP https://www.tradingview.com/script/7khuDtm8-ORB-Volume-VWAP-Breakout/.

5. **VWAP reclaim/retest gate**
   Rule: price >= VWAP는 필요조건이 아니라, VWAP 위 돌파 후 저거래량 눌림에서 VWAP 또는 breakout line을 지키면 진입 가산. VWAP 이탈 종가 시 조기 청산.  
   Expected effect: VWAP chase 손실 감소.  
   Integration: filter / exit.  
   Basis: Breakout + Retest + VWAP https://www.finveroo.com/trading-academy/strategies/technical-confluence/breakout-retest-vwap/.

6. **Volume climax no-buy**
   Rule: `volume_z >= 4` and `range_z >= 3` and `close_location < 0.70`이면 신규 진입 금지. 보유 중이면 1분봉 저가 이탈 시 청산.  
   Expected effect: BEAR safety와 급등 상투 회피.  
   Integration: hard veto / exit.  
   Basis: AGPro climax https://www.tradingview.com/script/bV5x4Wxe-Volume-Climax-Detector-AGPro-Series/.

7. **Prior-day high / liquidity level breakout**
   Rule: 전일 고가, 당일 OR high, 최근 20봉 고가 중 하나를 명시적 level로 저장. level 돌파가 아닌 “공중 +5%”는 감점.  
   Expected effect: 의미 없는 급등봉 추격 감소.  
   Integration: filter / ML.  
   Basis: KR 전일 고가 돌파 https://blog.naver.com/PostView.nhn?blogId=kim-ms-0941&logNo=221670047598.

8. **Failed-breakout fast exit**
   Rule: 진입 후 3개 1분봉 내 breakout level 아래 종가 또는 VWAP 아래 종가 발생 시 45분 대기 없이 청산.  
   Expected effect: 대부분의 fakeout이 초기에 발생하는 문제 대응.  
   Integration: exit.  
   Basis: 2,876 fakeout study https://www.reddit.com/r/swingtrading/comments/1rfn3rf/youre_not_imagining_it_most_breakouts_are/.

9. **Volume profile overhead supply**
   Rule: 최근 N일 intraday volume-by-price에서 현재가 위 1-3% 구간의 volume density가 높으면 감점, low-volume node 돌파면 가산.  
   Expected effect: 매물대 저항으로 인한 45분 내 정체 감소.  
   Integration: ML feature / exit target.  
   Basis: TrendSpider volume profile https://trendspider.com/learning-center/volume-profile-strategies/.

10. **Dynamic ML threshold by market regime**
   Rule: KOSDAQ index below VWAP/MA, market breadth weak, or intraday volatility high이면 `HUNTER_ML_META_THRESHOLD` 0.45에서 0.55-0.60으로 상향. 강세장/테마 확산일만 0.45 유지.  
   Expected effect: BEAR safety, drawdown 완화.  
   Integration: ML threshold / sizing.  
   Basis: Market intraday momentum high-volume days https://ideas.repec.org/a/eee/jfinec/v129y2018i2p394-414.html, KR brokerage turnover regime 자료.

### 6. Hard pass — resources to ignore

- **ETF arbitrage / creation-redemption 자료**  
  예: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2872414, https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3322400.  
  이유: ETF AP flow, creation volume은 KOSDAQ 개별주 45분 모멘텀 진입과 거의 다른 문제다.

- **Crypto-only VWAP/BTC backtest**
  예: https://www.reddit.com/r/algotrading/comments/1lmrjl6, https://dyor.net/academy/en/indicators/vwap-crypto.  
  이유: 24시간 시장, funding, 거래소 fragmented liquidity 때문에 한국 정규장 종목과 regime이 다르다.

- **Options / 0DTE ORB**
  예: https://www.reddit.com/r/options/comments/1rkx5vr/0dte_opening_range_breakout_strategy_on_spy/.  
  이유: 옵션 감마, 만기, IV 구조가 핵심이라 현물 KOSPI/KOSDAQ 전략에 직접 이식하면 위험하다.

- **Generic beginner technical-analysis references**
  예: Wikipedia breakout https://en.wikipedia.org/wiki/Breakout_%28technical_analysis%29, oscillator https://en.wikipedia.org/wiki/Oscillator_%28technical_analysis%29.  
  이유: 개념 확인용일 뿐 HunterAI 성능 개선에 필요한 룰/검증 데이터가 부족하다.

- **Paid/marketing-heavy indicator pages with no test detail**
  예: generic “holy grail VWAP” 류 https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4631351 또는 상업성 강한 guide.  
  이유: “기관처럼 매매” 표현은 많지만 실행 가능한 sample, 비용, 실패 조건이 약하다.

- **Overnight return / closing strength 자료**
  예: Volume Shocks and Overnight Returns https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5156605, 종가매매법 https://yesstock.tistory.com/entry/%EC%A2%85%EA%B0%80%EB%A7%A4%EB%A7%A4%EB%B2%95.  
  이유: HunterAI는 intraday 45분 보유라 overnight premium과 리스크 구조가 다르다.

- **NSE/Bank Nifty/Gold ORB code as-is**
  예: https://github.com/eswaraedits/Bank-Nifty-ORB-Strategy, https://github.com/yulz008/GOLD_ORB.  
  이유: 코드는 참고 가능하지만 시장 시간, 호가단위, 변동성, 수수료, 체결 구조가 달라 룰 성능을 그대로 기대하면 안 된다.
