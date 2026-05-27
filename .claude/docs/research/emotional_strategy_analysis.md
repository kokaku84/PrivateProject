프로젝트 컨텍스트 로드 완료: `.claude/rules`와 `DESIGN.md`를 확인했고, 이번 작업은 코드 변경 없이 리서치 분석으로 처리합니다.

## 1. Top 20 Most Valuable Resources For KR EmotionalAI

1. **Individual Investor Sentiment and Stock Returns: Evidence from the Korean Stock Market**  
   https://ideas.repec.org/a/mes/emfitr/v51y2015is5ps1-s20.html  
   한국 개인투자자 심리가 단기 유동성 공급과 수익률에 미치는 영향을 직접 다뤄 KR EmotionalAI의 핵심 근거다.  
   **Implementation:** 개인 순매수 과열을 `hype_trap_risk` 또는 단기 반전 필터로 사용.

2. **How do investors react to overnight returns? Evidence from Korea**  
   https://ideas.repec.org/a/eee/finlet/v54y2023ics1544612323001526.html  
   한국에서 개인은 overnight move를 역추세로, 기관은 추세추종으로 반응한다는 점이 1일 보유 전략에 매우 중요하다.  
   **Implementation:** 전일 야간/갭 상승 후 개인 순매수만 강하면 감점, 외인/기관 동반 매수면 가점.

3. **Investor Sentiment and Herding Behavior in the Korean Stock Market**  
   https://ideas.repec.org/a/gam/jijfss/v8y2020i2p34-d365887.html  
   KOSPI/KOSDAQ별 심리-군집행동 차이를 다뤄 hype/FOMO 과열 차단에 직접 연결된다.  
   **Implementation:** KOSDAQ 고심리 + 종목 분산도 축소 시 herding risk penalty.

4. **Market Stress and Herding**  
   https://papers.ssrn.com/sol3/papers.cfm?abstract_id=541084  
   미국과 한국 시장의 스트레스 국면 herding을 다루므로 BEAR/SIDE 방어 로직에 유용하다.  
   **Implementation:** 시장 변동성 확대 + 종목 간 동조화 상승 시 신규 진입 차단.

5. **투자자별 매매동향 - KRX**  
   https://data.krx.co.kr/contents/MDC/STAT/srt/MDCSTAT303.jsp  
   외국인, 기관, 개인 흐름을 직접 얻을 수 있는 실전 데이터 소스다.  
   **Implementation:** `foreign_net`, `inst_net`, `retail_net` rolling z-score 산출.

6. **투자자별 순매수상위종목 - KRX**  
   https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT024  
   당일 수급 쏠림 종목을 확인할 수 있어 단기 hype 후보와 trap 후보를 분리할 수 있다.  
   **Implementation:** 개인 순매수 상위 + 가격 급등은 감점, 외인/기관 상위 + sector heat는 가점.

7. **개별종목 공매도 종합정보 - KRX**  
   https://data.krx.co.kr/comm/srt/srtLoader/index.cmd?screenId=MDCSTAT300  
   한국 종목별 공매도/대차 관련 위험을 hype trap 필터로 쓸 수 있다.  
   **Implementation:** 공매도 잔고/거래대금 급증 종목은 sentiment score cap 적용.

8. **Investor Sentiment and Shorted-Stock Return**  
   https://ideas.repec.org/a/ris/jecdev/0073.html  
   한국 shorted stock에서 firm-specific sentiment가 수익률을 예측한다는 점이 직접적이다.  
   **Implementation:** 공매도 상위 종목에서 긍정 심리만으로 매수하지 말고 수급 확인 필수.

9. **Investor Sentiment and Price Discrepancies between Common and Preferred Stocks in Korea**  
   https://ideas.repec.org/a/gam/jsusta/v13y2021i10p5539-d555462.html  
   한국 시장에서 심리가 보통주-우선주 괴리를 키운다는 증거로 투기 과열 감지에 좋다.  
   **Implementation:** 우선주/테마주 괴리 확대를 FOMO 과열 proxy로 사용.

10. **한국 주식시장의 투자자 유형별 거래행태 분석**  
    https://www.kcmi.re.kr/kcmifile/oldreportdata/0000174_2.pdf  
    국내 투자자 유형별 추세추종/역추세 성향 분석에 유용한 기반 자료다.  
    **Implementation:** 외인/기관/개인 행동을 regime별로 다르게 해석.

11. **How Retail vs. Institutional Investor Sentiment Differ in Affecting Chinese Stock Returns?**  
    https://ideas.repec.org/a/gam/jjrfmx/v18y2025i2p95-d1589176.html  
    한국과 유사한 개인 비중 높은 시장에서 개인 bullishness는 부정적, 기관 bullishness는 긍정적이라는 구조가 유용하다.  
    **Implementation:** 개인 bullish signal과 기관 bullish signal의 부호를 분리.

12. **Internet sentiment exacerbates intraday overtrading, evidence from A-Share market**  
    https://ideas.repec.org/p/arx/papers/2404.12001.html  
    인터넷 심리가 장중 과매매를 키운다는 점은 한국 테마주 단타에 매우 적용 가능하다.  
    **Implementation:** 커뮤니티/검색량 급등 + 회전율 급등 시 포지션 사이즈 축소.

13. **Intraday Online Investor Sentiment and Return Patterns in the U.S. Stock Market**  
    https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3010856  
    반시간 단위 sentiment가 intraday return을 예측한다는 자료로 1일/초단기 전략에 맞다.  
    **Implementation:** 뉴스/커뮤니티 sentiment를 장중 decay feature로 ML 입력.

14. **Stock Return Predictability and Investor Sentiment: A High-Frequency Perspective**  
    https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2692328  
    고빈도 sentiment의 짧은 반감기를 강조한다.  
    **Implementation:** sentiment signal TTL을 1일 이하로 제한.

15. **Social-Media Sentiment, Portfolio Complexity, and Stock Returns**  
    https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3492722  
    소셜 sentiment 효과가 단순하고 이해 쉬운 종목에서 강하다는 점이 중요하다.  
    **Implementation:** 복잡한 지주사/금융/바이오 파이프라인 종목은 sentiment weight 축소.

16. **Investor Sentiment Dynamics, the Cross-section of Stock Returns and the MAX Effect**  
    https://ideas.repec.org/p/cbt/econwp/17-13.html  
    sentiment가 지속 중인지 반전 중인지에 따라 momentum/contrarian 효과가 바뀐다.  
    **Implementation:** sentiment level보다 `sentiment_slope`와 `sentiment_reversal`을 별도 feature화.

17. **Institutional herding and investor sentiment**  
    https://ideas.repec.org/a/eee/finmar/v68y2024ics1386418124000090.html  
    고심리 국면에서 기관 herding이 가격 왜곡을 키운다는 점은 현재 Institutional Alignment Bonus 개선에 직접 연결된다.  
    **Implementation:** 외인+기관 매수는 가점하되, 동시 과밀 진입이면 cap 적용.

18. **Short Interest and Aggregate Stock Returns: International Evidence**  
    https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3923111  
    여러 국가에서 short interest가 부정적 정보를 담는다는 근거다.  
    **Implementation:** 공매도 급증은 BULL에서도 risk override.

19. **News versus Sentiment: Predicting Stock Returns from News Stories**  
    https://ideas.repec.org/p/fip/fedgfe/2016-48.html  
    뉴스 예측력은 짧고 부정 뉴스 반응은 지연된다는 점이 1일 전략에 중요하다.  
    **Implementation:** positive news는 빠르게 decay, negative news는 2-3일 penalty 유지.

20. **StockEmotions: Discover Investor Emotions for Financial Sentiment Analysis and Multivariate Time Series**  
    https://arxiv.org/abs/2301.09279  
    단순 positive/negative보다 excitement, anxiety, confusion 같은 세분 감정이 hype trap에 더 적합하다.  
    **Implementation:** 한국어 커뮤니티 문장을 `excitement/FOMO/fear/disgust/confusion`으로 분류.

## 2. 5 Surprising Or Rare Techniques Worth Investigating

1. **개인 vs 기관 sentiment 부호 분리**  
   자료: https://ideas.repec.org/a/gam/jjrfmx/v18y2025i2p95-d1589176.html  
   대부분 sentiment 전략은 bullish를 일괄 긍정으로 보지만, 개인 bullish는 단기 과열/반전, 기관 bullish는 추세 지속일 수 있다. KR에서는 `retail_bullish_score`와 `smart_bullish_score`를 분리해야 한다.

2. **Overnight return reaction split**  
   자료: https://ideas.repec.org/a/eee/finlet/v54y2023ics1544612323001526.html  
   한국에서 overnight/gap 이후 투자자 유형별 행동 차이가 크다. 갭상승 후 개인 매수는 chase risk, 기관/외인 매수는 continuation risk-on으로 해석한다.

3. **보통주-우선주 괴리 sentiment proxy**  
   자료: https://ideas.repec.org/a/gam/jsusta/v13y2021i10p5539-d555462.html  
   우선주 급등과 괴리 확대는 한국형 투기 심리의 좋은 조기 경보가 될 수 있다. 직접 매매 대상이 아니어도 시장 FOMO 온도계로 쓸 수 있다.

4. **Sentiment duration / decay modeling**  
   자료: https://arxiv.org/abs/2504.02429  
   sentiment를 순간 점수로만 보지 말고 지속시간, 재점화, 소멸 속도를 본다. 같은 +0.8 sentiment라도 1시간 급등 후 식은 신호와 3일 누적 신호는 다르다.

5. **Social-network contagion, not just mention count**  
   자료: https://ideas.repec.org/p/nbr/nberwo/30860.html  
   단순 게시글 수보다 “누가 누구에게 전파했는지”가 중요하다. 한국 커뮤니티에서는 특정 방/채널/인플루언서에서 여러 종목으로 퍼지는 구조를 contagion score로 만들 수 있다.

## 3. Common Pitfalls Across Many Sources

- **Sentiment 단독 매수는 위험하다.** 여러 연구가 sentiment 예측력이 짧고 regime dependent라고 본다. 특히 SIDE/BEAR에서는 긍정 뉴스가 유동성 출구로 쓰일 수 있다.

- **Positive sentiment와 future return은 자주 음의 관계다.** 글로벌 evidence와 consumer confidence 계열 자료는 높은 낙관이 장기적으로 낮은 수익률과 연결된다고 경고한다. EmotionalAI는 BULL momentum에는 쓰되, 과열 구간에서는 contrarian cap이 필요하다.

- **개인투자자 activity는 alpha이면서 trap이다.** 개인 순매수, 검색량, 커뮤니티 언급량은 초반에는 가격을 밀지만 후반에는 exit liquidity가 된다. 핵심은 “초기 확산”과 “포화 확산” 구분이다.

- **VIX, put/call, Fear & Greed는 그대로 가져오면 오작동한다.** 미국 지표는 KR sector bridge에는 유용하지만 개별 한국 종목 매수 신호로 쓰기에는 너무 거칠다.

- **뉴스 sentiment는 반감기가 짧다.** 특히 긍정 뉴스는 당일 또는 다음날 오전에 소멸할 가능성이 높다. 부정 뉴스는 지연 반응이 있어 penalty 기간을 더 길게 둬야 한다.

- **공매도/short interest를 무시하면 hype trap에 취약하다.** short interest 상승은 단순 bearish가 아니라 정보거래 가능성을 담는다. 한국에서는 공매도 제한/재개 이슈까지 같이 봐야 한다.

- **LLM sentiment는 설명력은 좋지만 overfitting이 쉽다.** 모델별 라벨 편향, 한국어 금융 은어, 종목 게시판 sarcasm 때문에 meta-labeling 없이는 실거래 안정성이 낮다.

- **중복 데이터 소스를 독립 신호처럼 쓰면 안 된다.** 뉴스, 커뮤니티, 검색량, 거래량은 같은 attention shock의 다른 표현일 수 있다. feature correlation penalty가 필요하다.

## 4. KR-Specific Resources

- **KRX 투자자별 매매동향**  
  https://data.krx.co.kr/contents/MDC/STAT/srt/MDCSTAT303.jsp  
  **Usefulness: High**  
  외인/기관/개인 수급의 원천 데이터. 현재 Institutional Alignment Bonus를 정교화할 핵심 입력이다.

- **KRX 투자자별 순매수상위종목**  
  https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT024  
  **Usefulness: High**  
  당일 수급 쏠림과 테마 확산을 직접 관찰 가능하다.

- **KRX 개별종목 공매도 종합정보**  
  https://data.krx.co.kr/comm/srt/srtLoader/index.cmd?screenId=MDCSTAT300  
  **Usefulness: High**  
  hype trap, short squeeze, 정보거래 리스크를 분리하는 데 필요하다.

- **최종최우선매도/매수호가 상승/하락 비율 - KRX**  
  https://data.krx.co.kr/contents/MDC/HARD/hardController/MDCHARD022.cmd  
  **Usefulness: Medium**  
  미시적인 호가 방향성 proxy로 쓸 수 있지만 데이터 접근성과 안정성 확인이 필요하다.

- **Individual Investor Sentiment and Stock Returns: Evidence from the Korean Stock Market**  
  https://ideas.repec.org/a/mes/emfitr/v51y2015is5ps1-s20.html  
  **Usefulness: High**  
  한국 개인투자자 심리의 단기 수익률 효과를 직접 다룬다.

- **Do Overnight Returns Truly Measure Firm-Specific Investor Sentiment in the KOSPI Market?**  
  https://ideas.repec.org/a/gam/jsusta/v11y2019i13p3718-d246434.html  
  **Usefulness: Medium**  
  overnight return을 sentiment proxy로 쓸 때의 한계를 점검할 수 있다.

- **Investor Sentiment and Herding Behavior in the Korean Stock Market**  
  https://ideas.repec.org/a/gam/jijfss/v8y2020i2p34-d365887.html  
  **Usefulness: High**  
  KOSPI/KOSDAQ regime별 herding 필터 설계에 직접적이다.

- **한국 주식시장의 투자자 유형별 거래행태 분석**  
  https://www.kcmi.re.kr/kcmifile/oldreportdata/0000174_2.pdf  
  **Usefulness: High**  
  외국인, 기관, 개인의 구조적 거래행태를 전략 룰로 옮기기 좋다.

- **한국 주식 시장에서의 투자자간 정보의 비대칭**  
  https://smallake.kr/wp-content/uploads/2020/07/%ED%95%9C%EA%B5%AD%EC%A3%BC%EC%8B%9D%EC%8B%9C%EC%9E%A5%EC%97%90%EC%84%9C%EC%9D%98-%ED%88%AC%EC%9E%90%EC%9E%90%EA%B0%84%EC%A0%95%EB%B3%B4%EC%9D%98-%EB%B9%84%EB%8C%80%EC%B9%AD.pdf  
  **Usefulness: Medium**  
  외인/기관 수급을 “정보 우위” proxy로 해석할 근거를 제공한다.

- **네이버 금융 사이트 활용 방법 소개**  
  https://sprezzaturaid.tistory.com/71  
  **Usefulness: Medium**  
  한국 개인투자자가 실제로 보는 화면과 정보 흐름을 파악하는 데 유용하다.

## 5. Implementation Priority Order

1. **Retail Chase Trap Filter**  
   **Rule:** `retail_net_z > +1.5`, `foreign_net <= 0`, `inst_net <= 0`, 당일 상승률 `> +5%`이면 신규 진입 차단 또는 score -20.  
   **Backtest data:** KRX 투자자별 순매수, OHLCV, sector heat.  
   **Expected effect:** hype trap 회피, BEAR/SIDE 손실 감소.  
   **Integration:** HYPE filter 후단, SCORE_DEATH_ZONE보다 우선.

2. **Institutional Alignment Upgrade**  
   **Rule:** 기존 `foreign_net>0 AND inst_net>0`에 `retail_net_z < +1.0` 조건 추가. 개인 과열이 동반되면 +10pt를 +4pt로 축소.  
   **Backtest data:** 외인/기관/개인 순매수 rolling z-score.  
   **Expected effect:** BULL EV 유지하면서 crowded late-entry 감소.  
   **Integration:** `Institutional Alignment Bonus`.

3. **Gap Reaction Filter For Korea**  
   **Rule:** 전일 대비 갭상승 `> +3%`이고 장초반 개인 순매수 우위면 chase 차단. 갭상승 + 외인/기관 순매수 우위면 1일 momentum 허용.  
   **Backtest data:** 시가/전일종가, 장초반 수급 가능 시 intraday, 없으면 일별 proxy.  
   **Expected effect:** 1-day hold의 고점 매수 감소.  
   **Integration:** entry timing filter.

4. **Sentiment Decay Timer**  
   **Rule:** 긍정 뉴스/커뮤니티 sentiment는 생성 후 1거래일 지나면 weight 50% 감쇠, 2거래일 후 0 처리. 부정 sentiment는 3거래일까지 penalty 유지.  
   **Backtest data:** 뉴스 timestamp, 게시글 timestamp, 종가 기준 forward return.  
   **Expected effect:** 낡은 hype 신호 추종 방지.  
   **Integration:** ML feature preprocessing.

5. **Short-Sale Risk Override**  
   **Rule:** 공매도 거래대금 z-score `> +2` 또는 공매도 잔고 증가율 상위 10%면 sentiment score cap 75, BULL에서도 position size 50% 축소.  
   **Backtest data:** KRX 공매도, OHLCV, sentiment score.  
   **Expected effect:** 정보성 매도 압력 회피.  
   **Integration:** risk gate, sizing.

6. **Herding Crowding Index**  
   **Rule:** sector heat 상위 10%, 종목 간 상관 상승, 동일 테마 내 5개 이상 급등이면 신규 매수 score -10; 단 외인/기관 동반 순매수면 감점 절반.  
   **Backtest data:** sector returns, correlation, breadth, investor flow.  
   **Expected effect:** 테마 말기 진입 감소.  
   **Integration:** HYPE filter.

7. **Emotion Classifier Beyond Polarity**  
   **Rule:** positive sentiment 중 `excitement/FOMO` 비중이 높고 `confidence/fundamental` 비중이 낮으면 가점 대신 위험 점수 부여.  
   **Backtest data:** 한국어 뉴스/게시판 labels, forward 1D/3D returns.  
   **Expected effect:** “좋은 뉴스”와 “광기” 분리.  
   **Integration:** ML meta-labeling feature.

8. **US-KR Bridge Regime Guard**  
   **Rule:** US BULL이더라도 KR market breadth 하락, 외인 KOSPI 순매도, USD/KRW 상승이면 sector multiplier를 0.5배로 축소.  
   **Backtest data:** US sentiment, KOSPI breadth, FX, foreign flow.  
   **Expected effect:** 미국 risk-on 착시로 한국 개별주를 사는 오류 감소.  
   **Integration:** `us_kr_bridge.py`.

9. **Death Zone Dynamic Exemption**  
   **Rule:** SCORE 50-80 구간 exemption은 외인+기관 동반 순매수뿐 아니라 `short_sale_risk 낮음`, `retail_chase 낮음`, `sentiment_age <= 1D`를 모두 만족할 때만 허용.  
   **Backtest data:** 기존 score logs, trade outcome, 수급/공매도.  
   **Expected effect:** 애매한 신호 구간의 손실 감소.  
   **Integration:** SCORE_DEATH_ZONE block.

10. **Position Sizing By Signal Freshness And Crowding**  
    **Rule:** 기본 TEST_MODE capital 25% 내에서 `fresh institutional signal`은 1.0x, `retail crowded`는 0.3x, `short-risk`는 0.5x, `BEAR/SIDE`는 max 0.25x.  
    **Backtest data:** trade log, signal age, flow z-scores, regime.  
    **Expected effect:** BULL upside는 유지하고 SIDE/BEAR drawdown 축소.  
    **Integration:** order sizing module.

## 6. Hard Pass — Resources To Ignore Or Deprioritize

- **반복 AAII weekly survey pages**  
  예: https://insights.aaii.com/archive  
  미국 개인 장기 설문은 KR 개별주 1일 전략에 너무 느리다. US macro regime 보조지표로만 제한.

- **일반 VIX/Fear & Greed 단독 전략 자료**  
  예: https://www.cboe.com/products/vix-index-volatility/vix-options-and-futures/vix-options  
  한국 종목 단타에는 신호가 너무 coarse하다. bridge regime guard 외에는 직접 매수 신호로 쓰지 않는 편이 낫다.

- **일반 Reddit/WSB clone GitHub repos**  
  예: https://github.com/Adith-Rai/Reddit-Stock-Sentiment-Analyzer  
  데이터 구조는 참고 가능하지만 한국어 금융 은어, 네이버/토스/종토방 문화와 맞지 않아 그대로 이식하면 노이즈가 크다.

- **IPO/first-day-pop sentiment 자료**  
  예: https://ideas.repec.org/p/arx/papers/2306.12602.html  
  별도 IPO 전략이면 가치가 있지만 현재 EmotionalAI 1일/단기 한국 상장주 전략의 pain point와는 거리가 있다.

- **장기 consumer confidence 기반 contrarian 자료**  
  예: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=317304  
  장기 asset allocation에는 유용하지만 1일 보유 종목 선택에는 시간축이 맞지 않는다.

- **Earnings call tone 자료 전반**  
  예: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5575711  
  한국 실적발표 텍스트를 안정적으로 수집·정규화할 수 있을 때까지는 우선순위 낮음. 단기적으로는 뉴스/수급/공매도가 더 shovel-ready다.

- **복잡한 deep learning sentiment framework**  
  예: https://ideas.repec.org/p/arx/papers/2202.03158.html  
  현재 AUC 0.81 meta-labeling이 이미 작동한다면, 모델 복잡도 추가보다 feature hygiene와 regime guard가 기대효과가 크다.
