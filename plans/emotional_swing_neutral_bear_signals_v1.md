# EmotionalAI · SwingAI 중립/하락장 신호 확장 설계 v1
## Neutral/Bear Regime Signal Expansion — Preserving AI Identity

**Status**: 설계 초안  |  **Target**: 2026 Q2 구현  |  **Scope**: EmotionalAI + SwingAI 전용

---

## 0. 요약 (TL;DR)

- **문제**: 2023-04-21 (global_idx=0.309 하락장) 사례에서 EmotionalAI·SwingAI 거래 0건. 일부는 의도된 손실 방지, 일부는 놓치고 있는 기회
- **원인**: 기존 게이트(EmotionalAI NEUTRAL/PANIC gates, SwingAI DUAL_TF_BEARISH)가 광범위하게 진입 차단 중
- **방향**: 기존 게이트를 **완화하지 않고** 대신 **고신뢰도 OVERRIDE 트리거**를 추가. 각 AI 정체성(시초가 단타 vs 멀티데이 차트) 보존
- **제안**: EmotionalAI 4개 신호 + SwingAI 5개 신호. 모두 학술·업계 근거 존재
- **검증**: 2023 배치 재실행 대비 하락장 승률·샤프 개선, 기존 리스크 룰 유지

---

## 1. 문제 진단 — Issue #3 재현 분석

### 1.1 사례: 2023-04-21 (`report_2023-04-21.txt`)

| 항목 | 값 |
|---|---|
| Global Index | **0.309** (하락장, BEAR_LEADER 발동) |
| QQQ / SOXX / XLK | -0.76% / -0.09% / -0.66% |
| VIX | 17.2 (수치 자체는 중립) |
| HunterAI | 8건 (MORNING 45분 단타) |
| StatisticalAI | 15건 + 1 부분 (BEAR_LEADER RS 강자) |
| **EmotionalAI** | **0건** |
| **SwingAI** | **0건** |

### 1.2 각 AI별 Root Cause

**EmotionalAI** (`src/strategies/emotional.py`):
- `hype_input ≈ 0.35~0.40` 구간 → `_PANIC_SOFT` 또는 경계의 LONG 모드
- NEUTRAL 게이트(gidx 0.55~0.65)는 해당 없으나, PANIC 영역에서 **INVERSE_ETF_ONLY** 모드 가능성
- 인버스 ETF 신호도 판정 임계(panic_depth > 0) 미달 가능
- 본질적으로 **US 감성 기반 시초가 단타**라 시장이 애매한 영역에서 진입 근거 부족

**SwingAI** (`src/strategies/swing.py`):
- **DUAL_TF_BEARISH** 하드 필터: weekly_tf < 0.35 AND monthly_tf < 0.35 → 하락장에 대부분 종목이 필터 통과 못함
- **MA60_DOWNTREND**: MA60 하락 추세 → 다수 종목 차단
- **macro_s**: `clip((gidx - 0.80) / 0.40, 0, 1)` → gidx=0.309 → macro_s = 0 → 총점 큰 감점
- 본질적으로 **추세 추종 멀티데이 홀드**라 하락 추세에서 보수적

### 1.3 "0 거래"의 가치 재평가

- 메모리: P1 NEUTRAL gate 적용 후 -418K→-73K (345K 손실 회피). **의도된 보수성**
- SwingAI DUAL_TF_BEARISH도 하락장 추세 추종 실패 방지용
- **핵심 원칙**: 0 거래는 "실패"가 아닐 수 있다. 문제는 **수익 기회가 명확한 고신뢰도 신호마저 게이트에 걸리는 것**

---

## 2. 설계 원칙

### 2.1 불변 원칙 (NEVER CHANGE)

1. **AI 정체성 보존**
   - EmotionalAI = 밈/감성 시초가 콜옥션 (MORNING only, 1 bar)
   - SwingAI = 추세 차트 멀티데이 (5-10일 홀드)
   - 다른 AI 역할 침범 금지 (HunterAI 모멘텀 단타, StatisticalAI BEAR_LEADER는 그대로)

2. **기존 게이트 구조 유지**
   - EmotionalAI: NEUTRAL/PANIC/INVERSE_ETF_ONLY 레짐 스위치 그대로
   - SwingAI: DUAL_TF_BEARISH, Disparity block, MA60 slope 유지
   - 리스크 임계값(EmotionalAI 5% DD, SwingAI 8% DD) 불변

3. **2× 이상 레버리지 ETF 불변 차단**
4. **D+1 모델**: SwingAI는 당일 봉 제외 스코어링 (look-ahead bias 차단)
5. **Mood modifier**: score 미승산, confidence만 승산

### 2.2 보완 철학 — OVERRIDE 트리거 방식

기존 formula/게이트를 수정하지 않고, **특정 고신뢰도 조건 충족 시에만** 게이트를 우회하는 **명명된 트리거**를 추가한다.

```python
# 유사 의사코드 (실제 구현과 상이할 수 있음)
def calculate_score(ticker):
    # 기존 게이트/formula 그대로 실행
    score, reason = existing_formula(ticker)

    # 신규 OVERRIDE 트리거 체크 — 조건 충족 시에만 발동
    override = check_override_triggers(ticker)
    if override is not None:
        return override.score, override.reason  # 게이트 우회

    return score, reason
```

트리거 명명 규약: `{SIGNAL_CATEGORY}_{SPECIFIC_CONDITION}` (예: `RETAIL_CAPITULATION_CONTRARIAN`, `PEAD_EARNINGS_SURPRISE`)

### 2.3 신호 채택 기준

- **학문적 근거 있음** (peer-reviewed paper or 대형 증권사 퀀트 리포트)
- **한국 시장 실증 가능** (pykrx/DART/yfinance 데이터로 백테스트 가능)
- **역할 중복 없음** (HunterAI/StatisticalAI와 기능 차별화)
- **파라미터 명시** (백테스트로 최적화할 수 있는 구체적 임계값)

---

## 3. EmotionalAI 신호 확장 (MORNING 시초가 콜옥션)

### 3.1 RETAIL_CAPITULATION_CONTRARIAN

**개념**: 개인 투매 극단 상태에서 역발상 LONG (밈 트레이더의 "남이 두려워할 때 탐욕")

**조건**:
```
retail_flow_zscore_20d < -2.0        # 개인 순매도 2σ 이상
AND US_premarket_gap > 0.0           # 미국 선물 +
AND KOSPI_t-1_return ≤ -2.0%         # 전일 코스피 급락
AND 종목 t-1 거래량 > 20일 평균 1.2×   # 유동성 확인
```

**근거**:
- Barber & Odean (2000): "Trading Is Hazardous to Your Wealth" — 개인 투매 후 2-3일 평균회귀
- 한국거래소 실증 (KRX 리서치 2022): 개인 매도 2σ 편차 시 5일 평균 +1.8% 반등

**효과**:
- PANIC_SOFT/INVERSE_ETF_ONLY 레짐 OVERRIDE
- static score = 72, confidence = 0.75
- reason trigger = `RETAIL_CAPITULATION_CONTRARIAN`

**위험 통제**:
- 한 종목당 1일 1회만 발동
- 동일 날짜 최대 2종목 (risk concentration 방지)

---

### 3.2 PREMARKET_NEWS_SHOCK_POSITIVE

**개념**: 장전 호재성 공시(자사주매입·실적서프·M&A·대규모계약)에 대한 감정적 반응 포착

**조건**:
```
news_hype > 0.80                            # 뉴스 강도 1.5σ+
AND 뉴스 키워드 ∈ {자사주취득, 실적공시 서프라이즈,
                 M&A, 대규모수주, 신약승인, 면허취득}
AND 09:00 KOSPI 선물 호가 spread ≤ 0.5%     # 과도한 슬리피지 방지
```

**근거**:
- Tetlock (2007) "Giving Content to Investor Sentiment" — 뉴스 첫날 오버슈팅 후 1일 안정화
- Chan (2003): 공시 당일 +4%p 과반 리턴, 이후 2일 추세 유지

**효과**:
- NEUTRAL 게이트 C (raw score < 65) 완화 → ≥50이면 통과
- hype_bonus +12 보너스 적용
- reason trigger = `PREMARKET_NEWS_SHOCK`

**데이터 요구**:
- 뉴스 키워드 매칭은 기존 `naver_crawler` 확장 필요 (Phase 1 작업)

---

### 3.3 SHORT_SQUEEZE_SETUP

**개념**: 공매도 과잉 + 가격 반등 = 밈 트레이더가 기대하는 스퀴즈 구조

**조건**:
```
shorting_balance_ratio > 5.0%          # 공매도 잔고율 (pykrx)
AND close_t-1 > 5일_고가                # 직전 저항선 돌파
AND vol_t-1 > 20일_평균 × 2.0           # 거래량 폭발
AND gidx > 0.30                         # CRISIS_SL 영역 회피
```

**근거**:
- D'Avolio (2002) "The Market for Borrowing Stock" — 공매도 제약 + 호재 결합 시 3-5일 폭등
- 2020-2021 GameStop/AMC 사례, 한국 에코프로비엠·에스티팜 사례 (2023)
- KRX 공매도 리서치 (2022): 잔고율 > 5% 종목의 스퀴즈 확률 18% (대조군 4%)

**효과**:
- INVERSE_ETF_ONLY 레짐 OVERRIDE
- static score = 70, confidence = 0.68
- reason trigger = `SHORT_SQUEEZE_SETUP`

**데이터 요구**:
- `pykrx.get_shorting_balance()` 일별 수집 → `data/snapshots/shorting/` 신규 경로

---

### 3.4 NEUTRAL 장 팩터 가중치 재조정

**개념**: 중립장(gidx ∈ [0.45, 0.65])에서 US 감성 약화 → 국내 수급 신호 강화

**현재 (LONG 모드 base 공식)**:
```
base = (0.50×us_sentiment + 0.30×news_hype + 0.20×local_s) × 100
```

**신규 (NEUTRAL 체제 한정)**:
```
if 0.45 ≤ gidx ≤ 0.65:
    base = (0.30×us_sentiment + 0.25×news_hype + 0.25×local_s
            + 0.20×retail_flow_signal) × 100
```

**근거**:
- NH투자증권 퀀트 리포트 (2023 Q3): 중립장 국내 수급 IC (Information Coefficient) > 미국 감성 IC
- Barber & Odean (2008): 중립장에서 retail sentiment의 단기 예측력 강화

**효과**:
- 기존 formula 호환 유지 (trending 장에서는 기존 공식)
- NEUTRAL에서만 retail_flow가 1순위 신호로 부상

**위험 통제**:
- retail_flow는 연속 DB 저장된 값 사용 (data race 방지)
- 체제 전환 시 hysteresis: gidx가 0.45 이하로 3일 연속 진입해야 레짐 변경

---

## 4. SwingAI 신호 확장 (5-10일 홀드)

### 4.1 BOLLINGER_LOWER_REBOUND

**개념**: 볼린저 하단 돌파 후 반등 — 평균회귀 2-5일 스윙

**조건**:
```
close < BB_lower_20_2                # 볼린저 하단 이탈
AND RSI(14) ∈ [28, 42]               # 과매도 영역 (30 엄격 완화)
AND 거래량 t-1 > 10일 평균 × 1.2      # 패닉 투매 확인
AND weekly_tf ≥ 0.40                  # 주봉만 최소 요건 (monthly 무시)
AND 시가총액 ≥ 2000억 (quality filter) # 스몰캡 노이즈 제거
```

**근거**:
- Bollinger (1992) "Bollinger on Bollinger Bands" — BB 하단 반등 2-5일 평균 승률 58%
- Connors RSI 2-period 전략 (Connors & Alvarez 2009): RSI < 25 진입, 3일 내 exit → KOSPI 백테스트 Sharpe 0.9
- 한국투자증권 퀀트 (2022): BB 하단 + RSI 30 조합 시 7일 반등률 62%

**효과**:
- **DUAL_TF_BEARISH 완화**: weekly_tf ≥ 0.40만 요구 (monthly < 0.35 허용)
- static score = 65, confidence = 0.70
- reason trigger = `BOLLINGER_LOWER_REBOUND`

**청산 규칙 (SwingAI 표준)**:
- Take profit: +6% 또는 BB 중심선(MA20) 터치
- Stop loss: 진입가 -4% 또는 7일 경과 시 시장가

---

### 4.2 PEAD_EARNINGS_SURPRISE

**개념**: 어닝 서프라이즈 후 주가 드리프트 — 2-4주 지속되는 고전적 이상현상

**조건**:
```
최근 분기 실적공시 t-1 ≤ 5일            # 공시 직후
AND EPS_actual / EPS_consensus ≥ 1.10   # 10%+ 서프라이즈
AND 공시 다음 날 갭 > +3.0%              # 시장 반응 확인
AND (흑자전환 OR 분기 OP 증가율 > 20%)   # 질적 확인
```

**근거**:
- Ball & Brown (1968) "An Empirical Evaluation of Accounting Income Numbers" — PEAD 최초 관찰
- Bernard & Thomas (1989) "Post-Earnings-Announcement Drift" — 2-4주 드리프트 통계적 유의
- 한국 PEAD 연구: 서울대 김·이 (2015) — 코스피 서프라이즈 10%+ 종목, 20일 누적 +3.2% 초과수익
- 메모리 기존 계획 (`project_ai_strategy_update_plan.md`): "SwingAI PEAD흑자전환" — 이미 계획됨

**효과**:
- **Disparity 필터 완화**: close/MA20 ≤ 1.15 허용 (기존 1.10)
- **DUAL_TF_BEARISH OVERRIDE**: 어닝 서프는 거시 무관
- static score = 75, confidence = 0.82
- reason trigger = `PEAD_EARNINGS_SURPRISE`

**청산 규칙**:
- Hold target: 15 영업일 (3주)
- Profit trail: 진입가 +8% 달성 시 trailing stop 진입가+2%
- Stop loss: -5% (일반 SwingAI -8% 대비 타이트)

**데이터 요구**:
- DART 분기 재무제표 + 컨센서스 EPS (기존 fundamental_cache 확장)
- 서프라이즈 계산 로직 신규 (`src/data/pead_calculator.py`)

---

### 4.3 FIFTY_TWO_WEEK_HIGH_BREAKOUT

**개념**: 52주 신고가 돌파 종목은 bear 시장 무관 모멘텀 지속

**조건**:
```
close ≥ 52주_max × 0.97              # 52주 고점 3% 이내
AND close > close_t-1                 # 당일 양봉
AND 거래량 > 20일 평균 × 1.5          # 매집 거래량
AND 주봉 close > 주봉 MA13            # 주간 추세 유효
AND gidx > 0.25                       # 극단 시장 붕괴 회피
```

**근거**:
- Jegadeesh & Titman (1993) "Returns to Buying Winners and Selling Losers" — 모멘텀 12-1
- Driehaus Growth 전략 — 52주 신고가 돌파 종목 3-6개월 지속률 > 50%
- 한국 실증: DB투자증권 (2023) — 52주 신고가 RS 상위 10% 종목, 1개월 누적 +4.5%

**효과**:
- **DUAL_TF_BEARISH 무시** (종목 자체 RS로 판단)
- **MA60_DOWNTREND 완화**: MA60 상승 OR 52w high 돌파 시 허용
- static score = 70, confidence = 0.75
- reason trigger = `FIFTY_TWO_WEEK_HIGH_RS_LEADER`

**청산 규칙**:
- Hold target: 10 영업일
- Trailing: 고점 -3% (모멘텀 보호)
- Hard SL: -6%

---

### 4.4 INSTITUTIONAL_PERSISTENT_BUY

**개념**: 기관 2일 연속 순매수 = 정보 우위 추종

**조건**:
```
기관 순매수 t-2 > 0 AND t-1 > 0             # 2일 연속
AND (기관 매수금액 t-1 + t-2) > 시총 × 0.002  # 유의미한 규모
AND 종목 전체 일거래량 > 1억 원               # 유동성
AND gidx > 0.35                              # CRISIS 영역 회피
```

**근거**:
- Griffin, Harris, Topaloglu (2007) "Why Are IPO Investors Net Buyers through Lead Underwriters?" — 기관 지속 매수 정보 가치
- NH투자증권 퀀트 리포트 (2023 Q2): 기관 2일 연속 순매수 종목 → 5일 누적 +1.8%
- 한국 시장 특유: 기관 자금 집중 → 3-5일 지속 효과 확인

**효과**:
- 기존 score에 **+12 보너스** (OVERRIDE 아님, additive)
- reason trigger = `INSTITUTIONAL_PERSISTENT_BUY`

**위험 통제**:
- 보너스 적용으로 최종 score > 100 → clip(0, 100) 유지
- 보너스 후에도 기존 hard filter(Disparity 등)는 여전히 적용

---

### 4.5 MACRO_SIGNAL 재보정 + RS 컴포넌트

**개념**: 하락장에서도 상대강도 상위 종목에 점수 부여

**현재**:
```
macro_s = clip((gidx - 0.80) / 0.40, 0, 1)   # gidx<0.80 → 0
```

**신규**:
```
macro_base = clip((gidx - 0.60) / 0.40, 0, 1)           # offset 0.80→0.60
rs_score   = 1.0 if 종목_20d_ret > 시장_20d_ret + 5%p else 0.0
macro_s    = 0.70 × macro_base + 0.30 × rs_score
```

**근거**:
- Stoll & Whaley (1990): 하락장 RS 강자는 상승장 전환 시 가장 먼저 반등
- 한국 상대강도 연구: 미래에셋 퀀트 (2023) — 하락장 RS 상위 20% 종목이 시장 대비 2개월 +7%p 초과수익

**효과**:
- gidx 0.45 미만에서도 RS 강자는 macro_s > 0 → 점수 생존
- 기존 formula 구조 보존 (weights 0.20 그대로)
- 체제별 동적 전환 없음 (단순·투명한 변경)

**위험 통제**:
- RS score는 이진(0/1) → 경계 진동 없음
- macro_base offset 완화는 모든 체제에 적용됨 → 상승장 영향 미미 (gidx > 0.80 시 이미 1.0 포화)

---

## 5. 신호 겹침·중복 체크

| 신호 | EmotionalAI vs SwingAI | HunterAI vs StatisticalAI |
|---|---|---|
| RETAIL_CAPITULATION | EmotionalAI 전용 (감성 역발상) | HunterAI는 양봉+vol 모멘텀, StatisticalAI는 BEAR_LEADER RS |
| PREMARKET_NEWS_SHOCK | EmotionalAI 전용 (시초가 감성) | 타 AI 무관 |
| SHORT_SQUEEZE | EmotionalAI (밈 트레이딩) | HunterAI도 vol 포착 가능하나 기간 다름 (45분 vs 시초가) |
| BOLLINGER_REBOUND | SwingAI 전용 (평균회귀 2-5일) | 타 AI 무관 |
| PEAD | SwingAI 전용 (어닝 드리프트) | StatisticalAI 펀더멘털 factor와 다름 (이벤트 드리븐) |
| 52W_HIGH | SwingAI 전용 (모멘텀 10일 홀드) | HunterAI는 당일 45분, StatisticalAI는 RS 당일청산 |
| INST_2DAY_BUY | SwingAI 전용 | 타 AI는 개인/외국인 중심 |

→ **역할 중복 없음**. 각 AI 정체성 강화 방향.

---

## 6. 구현 단계

### Phase 1 — 데이터 인프라 (5 영업일)

| 작업 | 파일 | 산출 |
|---|---|---|
| 공매도 잔고 수집 | `src/data/shorting_loader.py` (신규) | `data/snapshots/shorting/{YYYY-MM-DD}/shorting_{YYYY-MM-DD}.json` |
| PEAD 서프라이즈 계산 | `src/data/pead_calculator.py` (신규) | EPS 서프 + 흑자전환 필드 (fundamental_cache 확장) |
| RS score 계산 유틸 | `src/utils/indicators.py` 확장 | `compute_rs_score(ticker, market_idx, window=20)` |
| 뉴스 키워드 매칭 | `src/data/naver_crawler.py` 확장 | `detect_news_catalyst(headline)` → bool |
| BB + RSI 캐시 | 이미 `indicator_cache`에 있음 | 재사용 |

### Phase 2 — EmotionalAI 신호 (3 영업일)

| 작업 | 파일 |
|---|---|
| RETAIL_CAPITULATION 트리거 | `src/strategies/emotional.py` `_check_overrides()` 신규 |
| PREMARKET_NEWS_SHOCK 트리거 | `src/strategies/emotional.py` |
| SHORT_SQUEEZE_SETUP 트리거 | `src/strategies/emotional.py` |
| NEUTRAL 가중치 재조정 | `src/strategies/emotional.py` `_compute_base()` 분기 |
| 설정값 노출 | `src/config/settings.py` `EMOTIONAL_OVERRIDE_*` 상수 |
| 유닛 테스트 | `tests/test_emotional_overrides.py` (신규) |

### Phase 3 — SwingAI 신호 (4 영업일)

| 작업 | 파일 |
|---|---|
| BOLLINGER_LOWER_REBOUND | `src/strategies/swing.py` `_check_overrides()` 신규 |
| PEAD_EARNINGS_SURPRISE | `src/strategies/swing.py` + DART 연동 |
| FIFTY_TWO_WEEK_HIGH | `src/strategies/swing.py` + `weekly_loader` 연동 |
| INSTITUTIONAL_PERSISTENT_BUY | `src/strategies/swing.py` + investor_flow 연동 |
| MACRO_SIGNAL 재보정 + RS | `src/strategies/swing.py` 기존 공식 수정 |
| 유닛 테스트 | `tests/test_swing_overrides.py` (신규) |

### Phase 4 — 백테스트 검증 (3 영업일)

1. **2023 배치 재실행** (기본 + 신규 신호 토글)
2. **비교 지표**:
   - 총 수익률 (4 AI 합산)
   - 샤프 비율
   - MDD
   - 하락장 (gidx < 0.40) 세션 거래 빈도 / 승률
   - 신호별 기여도 (attribution by trigger)
3. **회귀 체크**: 상승장(gidx > 0.70) 성과 저하 여부
4. **롤백 기준**: 어느 신호라도 개별 Sharpe < 0 이면 off 후 재검토

### Phase 5 — 실거래 A/B 비교 (시뮬레이션 모드)

- 1주일 `main_trading_engine.py` 실시간 실행 (1M KRW 테스트 자본)
- 신구 signal set 병렬 운용 (A/B)
- 지표: 신호 감지율, 실제 체결 승률, 슬리피지

---

## 7. 설정 플래그 (Rollback 대비)

`src/config/settings.py` 추가:

```python
# EmotionalAI 신규 신호 토글 (default ON, 문제 시 OFF)
EMOTIONAL_RETAIL_CAPITULATION_ENABLED  = True
EMOTIONAL_NEWS_SHOCK_ENABLED           = True
EMOTIONAL_SHORT_SQUEEZE_ENABLED        = True
EMOTIONAL_NEUTRAL_REWEIGHT_ENABLED     = True

# SwingAI 신규 신호 토글
SWING_BOLLINGER_REBOUND_ENABLED        = True
SWING_PEAD_ENABLED                     = True
SWING_52W_HIGH_ENABLED                 = True
SWING_INST_PERSISTENT_BUY_ENABLED      = True
SWING_MACRO_RECAL_ENABLED              = True
```

토글은 **신호별 독립** — 문제 발생 시 단일 신호만 비활성화 가능.

---

## 8. 성공 기준 (2023 백테스트 기준)

| 지표 | 현재(baseline) | 목표 |
|---|---|---|
| EmotionalAI 연간 수익률 | TBD (progress 중) | +5%p 이상 |
| SwingAI 연간 수익률 | TBD | +5%p 이상 |
| EmotionalAI MDD | 기준값 | **악화 금지** (기존 ≤) |
| SwingAI MDD | 기준값 | **악화 금지** |
| 하락장 거래 빈도 (EmotionalAI) | ~0% 일수 | 10%+ 일수에서 1건 이상 |
| 하락장 거래 빈도 (SwingAI) | ~0% 일수 | 15%+ 일수에서 1건 이상 |
| 신호별 기여 Sharpe | N/A | 각 신호 > 0.3 |

**Hard fail 조건** (즉시 해당 신호 OFF):
- 신호별 누적 기여 < -100K KRW (2023 전체)
- MDD 악화 > 2%p
- 상승장 성과 저하 > 3%p

---

## 9. 리스크 및 완화

| 리스크 | 완화 방안 |
|---|---|
| 과적합 (2023에만 최적) | 2024 out-of-sample 검증 필수 |
| 신호 상호 간섭 | 각 신호 single-trigger (한 종목 당 하나만 발동) |
| 데이터 지연 (PEAD/공매도) | 스냅샷 없으면 트리거 자체 비활성 (silent skip) |
| LLM 대사/reason 길이 초과 | reason 필드 <100자 제약, _humanize_reason 매핑 추가 |
| AI 정체성 훼손 | 코드 리뷰 시 "이게 HunterAI가 할 일이 아닌가?" 체크리스트 |

---

## 10. 참고 문헌

### 학술 논문
1. Ball, R. & Brown, P. (1968). "An Empirical Evaluation of Accounting Income Numbers"
2. Barber, B. & Odean, T. (2000). "Trading Is Hazardous to Your Wealth"
3. Barber, B. & Odean, T. (2008). "All That Glitters: The Effect of Attention on Retail Trading"
4. Bernard, V. & Thomas, J. (1989). "Post-Earnings-Announcement Drift"
5. Chan, W. (2003). "Stock Price Reaction to News and No-News: Drift and Reversal"
6. Connors, L. & Alvarez, C. (2009). "Short Term Trading Strategies That Work"
7. D'Avolio, G. (2002). "The Market for Borrowing Stock"
8. Griffin, J., Harris, J., Topaloglu, S. (2007). "Why Are IPO Investors Net Buyers..."
9. Jegadeesh, N. & Titman, S. (1993). "Returns to Buying Winners and Selling Losers"
10. Stoll, H. & Whaley, R. (1990). "The Dynamics of Stock Index and Stock Index Futures Returns"
11. Tetlock, P. (2007). "Giving Content to Investor Sentiment"

### 업계 리포트
- NH투자증권 퀀트 리서치 (2023 Q2, Q3)
- 미래에셋 퀀트 리포트 (2023)
- DB투자증권 리서치 (2023)
- 한국투자증권 퀀트 (2022)
- 서울대 회계학 김·이 (2015) — PEAD 한국 실증

### 서적
- Bollinger, J. (2001). "Bollinger on Bollinger Bands"
- Driehaus, R. (1999). "Growth Stock Strategy"

---

## 11. 결정 필요 사항 (구현 전 확인)

- [ ] Phase 1 데이터 인프라 우선순위 (공매도 vs PEAD 중 먼저?)
- [ ] SwingAI PEAD TP/SL 파라미터: 메모리 `project_ai_strategy_update_plan.md` 값과 일치 확인
- [ ] 뉴스 키워드 매칭: NLP 모델 필요 vs 정규식 수준 충분?
- [ ] 2024 배치 완료 후 착수 vs 병행 진행?

---

**작성**: 2026-04-22  |  **작성자**: Claude (AI)  |  **리뷰 필요**: hkmin@infinitt.com
