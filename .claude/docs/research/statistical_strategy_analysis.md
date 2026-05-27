### 1. Top 20 most valuable resources for KR StatisticalAI

1. **Stock Price Prediction Using Triple Barrier Labeling and Raw OHLCV Data: Evidence from Korean Markets**  
   URL: https://arxiv.org/abs/2504.02249  
   왜 중요: 현재 시스템이 meta-labeling 기반이고 KR 주식 대상이므로 가장 직접적입니다. 특히 raw OHLCV만으로 triple-barrier labeling을 평가했다는 점이 기존 35개 feature의 marginal gain이 줄어든 상황에 적합합니다.  
   구현 포인트: `labeling`. 현재 fixed horizon/수익률 label이 있다면 triple-barrier label과 side prediction label을 분리하고, meta model은 “진입 신호를 실행할지”만 예측하게 재정의합니다.

2. **mlfinlab labeling**  
   URL: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/labeling  
   왜 중요: triple-barrier, meta-labeling 구현의 표준 레퍼런스입니다.  
   구현 포인트: `validation/labeling`. KR 일봉에서는 barrier를 종목별 volatility target으로 정규화합니다. 예: `pt_sl = [1.5, 1.0]`, `min_ret = rolling_vol * 0.5`.

3. **mlfinlab cross_validation**  
   URL: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/cross_validation  
   왜 중요: 현재 가장 큰 리스크가 train-val leakage라면 AUC 0.706 자체가 과대평가일 수 있습니다.  
   구현 포인트: `validation`. Purged K-Fold + embargo를 반드시 적용합니다. 종목 cross-section을 섞더라도 label horizon이 겹치면 purge합니다.

4. **Meta-Labeling: Theory and Framework**  
   URL: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4032018  
   왜 중요: meta-labeling을 단순 classifier가 아니라 position sizing/filtering layer로 보는 관점이 필요합니다.  
   구현 포인트: `model`. `STAT_ML_META_THRESHOLD = 0.40`을 고정값으로 두지 말고, expected value 또는 precision-target threshold로 walk-forward 재추정합니다.

5. **mlfinlab sample_weights**  
   URL: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/sample_weights  
   왜 중요: 동일 기간에 많은 종목 이벤트가 겹치면 sample independence가 깨집니다.  
   구현 포인트: `training`. label concurrency 기반 weight를 적용합니다. 이벤트가 몰리는 급락/반등 구간의 과대표집을 줄일 수 있습니다.

6. **mlfinlab sampling**  
   URL: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/sampling  
   왜 중요: sequential bootstrap은 금융 시계열의 중복 label 문제를 줄이는 실전 기법입니다.  
   구현 포인트: `training`. XGBoost/LightGBM에 들어가는 row sampling을 random split이 아니라 uniqueness 기반 sampling으로 바꿉니다.

7. **Supervised Autoencoders with Fractionally Differentiated Features and Triple Barrier Labelling Enhance Predictions on Noisy Data**  
   URL: https://arxiv.org/abs/2411.12753  
   왜 중요: feature engineering이 소진된 상황에서 raw feature를 더 만드는 대신 latent representation을 추가할 수 있습니다.  
   구현 포인트: `feature/model`. 기존 35개 feature에 supervised autoencoder latent 3~8개를 추가하고, meta model에는 latent만이 아니라 reconstruction error도 regime/noise feature로 넣습니다.

8. **mlfinlab features**  
   URL: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/features  
   왜 중요: fractional differentiation은 가격 레벨 정보와 stationarity 사이의 절충입니다.  
   구현 포인트: `feature`. `fracdiff_close_d`, `fracdiff_volume_d`, `fracdiff_market_beta_d`를 candidate로 추가합니다. 단, CV 안에서만 `d`를 선택해야 합니다.

9. **mlfinlab structural_breaks**  
   URL: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/structural_breaks  
   왜 중요: KR 시장은 개인 수급, 공매도 규제, 테마 장세 등 regime 변화가 강합니다.  
   구현 포인트: `feature/regime`. CUSUM/structural break score를 feature로 넣거나, break 이후 n일은 threshold를 높입니다.

10. **Momentum Investment Strategy Using a Hidden Markov Model**  
    URL: https://www.mdpi.com/2071-1050/12/17/7031  
    왜 중요: 한국 시장에 HMM momentum을 적용한 자료입니다.  
    구현 포인트: `regime`. KOSPI/KOSDAQ index return, realized vol, breadth, turnover로 2~3 state HMM을 만들고 state별 meta threshold를 분리합니다.

11. **Hidden Markov Model-based Corporate Regime Change Classification - KOSPI200**  
    URL: https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART000938877  
    왜 중요: index regime이 아니라 기업 단위 regime change를 다룹니다.  
    구현 포인트: `feature`. 종목별 regime stability score를 넣습니다. 최근 state 전환 빈도가 높은 종목은 예측 신뢰도를 낮춥니다.

12. **When the Rules Change: Adaptive Signal Extraction via Kalman Filtering and Markov-Switching Regimes**  
    URL: https://ideas.repec.org/p/arx/papers/2601.05716.html  
    왜 중요: Korean market signal extraction을 직접 겨냥한 adaptive regime 자료입니다.  
    구현 포인트: `feature/model`. factor exposure를 고정 rolling beta가 아니라 Kalman-filter beta로 추정합니다.

13. **Volatility Managed Portfolios**  
    URL: https://www.nber.org/papers/w22208  
    왜 중요: factor alpha가 있어도 고변동 구간에서 성과가 무너질 수 있습니다.  
    구현 포인트: `position sizing`. 종목/시장 realized vol이 상위 분위이면 position size를 `target_vol / current_vol`로 축소합니다.

14. **Forecasting Realized Volatility: Does Anything Beat Linear Models?**  
    URL: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4445161  
    왜 중요: 복잡한 ML vol model보다 HAR류 linear model이 강한 baseline입니다.  
    구현 포인트: `feature`. HAR vol: `rv_1d`, `rv_5d`, `rv_22d`를 만들고, meta model feature 및 sizing denominator로 사용합니다.

15. **A Simple Long Memory Model of Realized Volatility**  
    URL: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=626064  
    왜 중요: KR 중소형주는 volatility clustering이 강합니다.  
    구현 포인트: `feature`. `har_vol_forecast_ratio = forecast_vol / realized_vol_20d` 추가.

16. **Factor Momentum Everywhere**  
    URL: https://www.aqr.com/Insights/Research/Working-Paper/Factor-Momentum-Everywhere  
    왜 중요: 개별 stock momentum보다 factor 자체의 momentum을 timing하는 접근입니다.  
    구현 포인트: `feature`. value, quality, momentum, low-vol, size factor의 최근 IC 또는 long-short return momentum을 market-level feature로 추가합니다.

17. **Is Factor Momentum More than Stock Momentum?**  
    URL: https://arxiv.org/abs/2009.04824  
    왜 중요: stock-level feature가 포화된 경우 factor-level state feature가 AUC plateau를 깰 수 있습니다.  
    구현 포인트: `feature`. “현재 잘 먹히는 factor” indicator를 만들고 종목의 해당 factor exposure와 interaction을 생성합니다.

18. **Transaction Costs of Factor Investing Strategies**  
    URL: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3359947  
    왜 중요: TEST_MODE 1M KRW에서는 수수료/슬리피지보다 호가단위, 체결 가능성, 회전율이 민감합니다.  
    구현 포인트: `validation`. label을 gross return이 아니라 net return 기준으로 바꿉니다. turnover penalty feature도 추가합니다.

19. **Alphalens**  
    URL: https://github.com/cloudQuant/alphalens  
    왜 중요: AUC만 보면 factor가 실제 rank IC, turnover, quantile spread로 돈이 되는지 놓칠 수 있습니다.  
    구현 포인트: `validation`. 각 feature와 ensemble score에 대해 monthly IC, decay, quantile spread, turnover를 리포트합니다.

20. **Qlib**  
    URL: https://github.com/microsoft/qlib  
    왜 중요: ML quant research workflow의 benchmark입니다. 모델 자체보다 data handler, rolling workflow, recorder 구조가 참고 가치가 큽니다.  
    구현 포인트: `research workflow`. walk-forward experiment artifact를 모델 파일명에 박아두지 말고 dataset hash, feature set, purging rule, threshold policy를 같이 기록합니다.

---

### 2. 5 surprising or rare techniques worth investigating

1. **Regime-conditional meta-threshold**  
   고정 `STAT_ML_META_THRESHOLD = 0.40`은 가장 먼저 의심해야 합니다. 같은 AUC라도 bull/sideways/crash regime에서 precision-recall curve가 다릅니다. HMM 또는 단순 market regime으로 `threshold_by_regime = {risk_on: 0.36, neutral: 0.42, risk_off: 0.55}`처럼 분리합니다. 관련: https://www.mdpi.com/2071-1050/12/17/7031, https://www.nber.org/papers/w10080

2. **Label uniqueness weighting**  
   AUC plateau의 원인이 모델 한계가 아니라 중복 이벤트 과적합일 수 있습니다. 같은 날짜에 100개 종목이 같은 market shock으로 label이 생기면 100개 독립 샘플이 아닙니다. concurrency weight를 넣으면 AUC는 일시 하락할 수 있지만 OOS 안정성은 좋아질 가능성이 큽니다. 관련: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/sample_weights

3. **Factor momentum as meta-feature**  
   개별 종목 feature가 exhausted라면 “어떤 factor가 지금 작동 중인가”를 meta-feature로 넣습니다. 예: 최근 20거래일 quality factor IC가 양수이고 momentum factor IC가 음수이면, quality exposure가 높은 종목의 score를 더 신뢰합니다. 관련: https://www.aqr.com/Insights/Research/Working-Paper/Factor-Momentum-Everywhere

4. **Kalman-filtered factor exposure**  
   PER, PBR, momentum 같은 static rank보다 “최근 시장이 그 factor를 어떻게 가격화하는가”가 중요할 수 있습니다. rolling cross-sectional regression 대신 Kalman beta를 쓰면 regime shift에 더 빨리 적응합니다. 관련: https://ideas.repec.org/p/arx/papers/2601.05716.html

5. **Supervised autoencoder residual/noise feature**  
   autoencoder를 alpha predictor로 직접 쓰기보다, latent factor와 reconstruction error를 meta model에 넣는 방식이 더 안전합니다. reconstruction error가 큰 종목은 기존 factor 구조로 설명되지 않는 테마/뉴스/이상거래 종목일 수 있습니다. 관련: https://arxiv.org/abs/2411.12753

---

### 3. Common pitfalls across many sources

가장 큰 함정은 **label horizon leakage**입니다. 일봉에서 5일 후 수익률을 label로 쓰면서 train/validation을 날짜 기준으로만 자르면, 인접한 train label과 validation label의 미래 구간이 겹칩니다. 이 경우 AUC 0.706은 실전 기대치보다 높게 나올 수 있습니다. Purged CV와 embargo가 필수입니다. 관련: https://github.com/hudson-and-thames/mlfinlab/tree/master/mlfinlab/cross_validation

두 번째는 **feature timing leakage**입니다. 재무제표, 시가총액, 거래대금, 지수 구성, 관리종목/상폐 정보는 실제 사용 가능일 기준으로 lag를 둬야 합니다. 한국 주식에서는 정정공시, 거래정지, 상폐 편향이 특히 큽니다.

세 번째는 **AUC 최적화와 PnL 최적화의 혼동**입니다. AUC가 0.70이어도 상위 5% score 구간의 net expectancy가 낮으면 전략은 약합니다. 반대로 AUC가 낮아도 high-confidence bucket의 precision이 높으면 자본 25% 배정 전략으로 충분할 수 있습니다. threshold는 ROC 기준이 아니라 net PnL, precision@k, capacity 기준으로 골라야 합니다.

네 번째는 **cross-sectional dependence 무시**입니다. 한국 시장은 테마, 업종, 수급 쏠림이 강해서 같은 날 같은 방향 label이 대량 발생합니다. random row split은 거의 금지해야 합니다.

다섯 번째는 **거래비용 과소평가**입니다. 리밸런싱 빈도, 호가 스프레드, 상하한가, 거래정지, 장초/장마감 체결 가격 가정이 성과를 크게 바꿉니다. 관련: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3359947

여섯 번째는 **regime averaging**입니다. 전체 기간 모델 하나가 평균적으로 AUC 0.706을 내더라도, 실제 손실은 특정 regime에서 집중될 수 있습니다. AUC를 연도별, KOSPI/KOSDAQ별, 대형/중소형별, volatility regime별로 쪼개야 합니다.

---

### 4. KR-specific resources

- **Stock Price Prediction Using Triple Barrier Labeling and Raw OHLCV Data: Evidence from Korean Markets**  
  URL: https://arxiv.org/abs/2504.02249  
  유용성: **High**. 현재 ML meta-labeling 구조와 직접 연결됩니다. KR OHLCV 기반 label 설계 비교에 바로 사용 가능합니다.

- **Momentum Investment Strategy Using a Hidden Markov Model**  
  URL: https://www.mdpi.com/2071-1050/12/17/7031  
  유용성: **High**. 한국 시장 momentum + HMM regime 조합은 현재 plateau 돌파 후보입니다.

- **When the Rules Change: Adaptive Signal Extraction via Kalman Filtering and Markov-Switching Regimes**  
  URL: https://ideas.repec.org/p/arx/papers/2601.05716.html  
  유용성: **High**. 한국 시장 signal extraction이라는 점에서 feature/model 구조에 직접 반영할 가치가 큽니다.

- **Hidden Markov Model-based Corporate Regime Change Classification - KOSPI200**  
  URL: https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART000938877  
  유용성: **Medium-High**. 개별 기업 regime stability feature로 변환 가능성이 있습니다.

- **Joint Modeling of Multi-Scale Stock Price using Hierarchical Hidden Markov Models**  
  URL: https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART003131975  
  유용성: **Medium**. multi-scale HMM은 흥미롭지만 구현 복잡도가 큽니다. 먼저 index-level HMM 후 확장하는 것이 맞습니다.

- **Predictability of OTC Option Volatility for Future Stock Volatility**  
  URL: https://www.mdpi.com/2071-1050/12/12/5200  
  유용성: **Medium**. 개별주 옵션 데이터 접근성이 제한적이면 직접 적용은 어렵지만, volatility forecast feature 설계에는 참고됩니다.

- **Evidence of Bubbles in the Korean Stock Markets**  
  URL: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=268922  
  유용성: **Medium**. bubble/regime filter로 활용 가능하지만 stock selection보다는 market exposure control에 가깝습니다.

- **Markov regime switching model for hedging KOSPI200 index futures**  
  URL: https://koasas.kaist.ac.kr/handle/10203/52249  
  유용성: **Medium**. StatisticalAI가 현물 롱 위주라면 hedge overlay 연구로 참고할 만합니다.

- **Physical approach to price momentum and its application to momentum strategy**  
  URL: https://arxiv.org/abs/1208.2775  
  유용성: **Low-Medium**. KOSPI200 적용 사례는 있지만 현재 ML meta-labeling 구조에는 간접적입니다.

---

### 5. Implementation priority order (1-10)

1. **Purged walk-forward validation 재구성**  
   Rule sketch:
   ```python
   embargo_days = max_label_horizon + 2
   split = PurgedWalkForwardSplit(train_months=24, test_months=3, embargo_days=embargo_days)
   ```
   Expected effect: 실제 AUC 재평가. leakage 제거 후 AUC가 낮아질 수 있지만, 이후 개선의 기준선이 정상화됩니다.  
   Integration: `validation pipeline`.

2. **Regime별 threshold 분리**  
   Rule sketch:
   ```python
   if market_vol_rank > 0.8 or kosdaq_20d_return < -0.05:
       threshold = 0.55
   elif market_breadth > 0.55:
       threshold = 0.36
   else:
       threshold = 0.42
   ```
   Expected effect: AUC 자체보다 precision@trade 개선. 손실 regime에서 false positive 감소.  
   Integration: `STAT_ML_META_THRESHOLD` 대체.

3. **Triple-barrier label 재설계**  
   Rule sketch:
   ```python
   vol = close.pct_change().rolling(20).std()
   upper = entry_price * (1 + 1.5 * vol)
   lower = entry_price * (1 - 1.0 * vol)
   max_holding = 5
   ```
   Expected effect: 단순 N일 후 수익률 label보다 trade outcome과 정렬.  
   Integration: `label generator`.

4. **Concurrency/sample uniqueness weighting**  
   Rule sketch:
   ```python
   sample_weight = 1.0 / concurrent_active_labels
   sample_weight *= abs(event_return) / rolling_abs_return
   ```
   Expected effect: market shock 구간 과적합 완화. OOS 안정성 개선.  
   Integration: XGBoost/LightGBM `sample_weight`.

5. **Factor momentum meta-feature 추가**  
   Rule sketch:
   ```python
   factor_ic_20 = corr(factor_rank_t_minus_1, forward_return_5d).rolling(20).mean()
   feature = stock_factor_exposure * factor_ic_20
   ```
   Expected effect: feature 자체보다 feature가 작동하는 regime을 학습.  
   Integration: 35개 feature 뒤에 interaction feature 5~10개 추가.

6. **HAR realized-volatility forecast feature**  
   Rule sketch:
   ```python
   rv_1 = ret.pow(2).rolling(1).sum()
   rv_5 = ret.pow(2).rolling(5).mean()
   rv_22 = ret.pow(2).rolling(22).mean()
   har_vol = b0 + b1 * rv_1 + b2 * rv_5 + b3 * rv_22
   ```
   Expected effect: false positive가 많은 고변동 종목 필터링.  
   Integration: `feature + position sizing`.

7. **Market breadth/liquidity regime feature**  
   Rule sketch:
   ```python
   breadth = (universe_return_1d > 0).mean()
   liquidity_stress = median(spread_proxy_rank + volume_dryup_rank)
   ```
   Expected effect: 한국 테마 장세와 급락 장세 구분.  
   Integration: model feature, threshold policy.

8. **Supervised autoencoder latent features**  
   Rule sketch:
   ```python
   latent = encoder(base_features_35)
   meta_features = concat(base_features_35, latent_1_to_5, reconstruction_error)
   ```
   Expected effect: 비선형 feature compression으로 plateau 돌파 후보.  
   Integration: 별도 feature factory. 반드시 walk-forward fit.

9. **Score calibration**  
   Rule sketch:
   ```python
   calibrated_prob = isotonic.fit(train_pred, train_label).transform(valid_pred)
   trade = calibrated_prob > regime_threshold
   ```
   Expected effect: threshold 0.40의 의미를 안정화. ensemble probability 왜곡 완화.  
   Integration: model inference 후처리.

10. **Net-return label and cost-aware filtering**  
    Rule sketch:
    ```python
    expected_net = predicted_prob * avg_win - (1 - predicted_prob) * avg_loss - estimated_cost
    trade = expected_net > 0
    ```
    Expected effect: AUC와 실거래 PnL 괴리 축소.  
    Integration: signal selection layer.

---

### 6. Hard pass

- **Random train/validation split**: 금융 시계열, 특히 KR cross-section에서는 금지에 가깝습니다.
- **AUC만 보고 배포**: 최소한 precision@top-k, net expectancy, turnover, drawdown by regime을 같이 봐야 합니다.
- **복잡한 Transformer/LSTM 선도입**: https://arxiv.org/abs/2304.04912 같은 자료는 참고 가능하지만, 현재 병목은 모델 용량보다 validation, label, regime일 가능성이 큽니다.
- **LLM alpha mining 즉시 도입**: AlphaQuant, AlphaFlows류는 흥미롭지만 지금은 production StatisticalAI의 누수/threshold/label 정리가 먼저입니다.
- **거래비용 없는 factor backtest**: 한국 소형주/테마주에서는 gross alpha가 net alpha로 살아남지 못할 수 있습니다.
- **상폐/거래정지/관리종목 survivorship 무시**: KR equity에서는 성과 과대평가의 주요 원인입니다.
- **고정 feature importance 해석**: regime이 바뀌면 importance도 바뀝니다. 전체 기간 SHAP 평균 하나로 feature를 제거하면 유효한 regime-specific alpha를 버릴 수 있습니다.
- **threshold를 AUC 최대화로 선택**: threshold는 ROC가 아니라 자본 배정, 거래 수, 비용, MDD 제약으로 정해야 합니다.
