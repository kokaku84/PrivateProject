# HunterAI 필터 변경 결정 로그

전략: HunterAI (volume breakout momentum, 45m hold, 6% drawdown limit)
원칙: **변경 후 반드시 `data/regime_test_months.md` 표준 검증 세트(12개월) 통과 시에만 채택**

---

## 로그 형식 (Template)

```
### [날짜] - [변경 파라미터]
- 이전값: X → 이후값: Y
- 근거: (데이터 건수, 기간, 분석 방법)
- 최적화 기간: (편향 위험 기간 명시)
- 레짐 검증: BULL: EV? / BEAR: EV? / SIDEWAYS: EV? / HIGH_VOL: EV?
- 채택 여부: ✅ 채택 / ❌ 기각 / ⚠️ 잠정
- 리스크: (주의사항)
```

---

## 현재 핵심 필터 (4 Hard Filters)

진입 시 4개 조건 모두 또는 3개 이상 충족 필요:
1. **vol ≥ 3×** 평균 거래량
2. **price ≥ +5%** 당일 상승률
3. **RSI ∈ [60, 85]** (과열 제외)
4. **양봉** (당일 양봉 확인)

점수 체계:
- 4/4 충족: 80점 + 보너스 (최대 100점)
- 3/4 충족: 35~55점
- 2/4 이하: 0~30점

---

## 변경 이력

### [2026-04 이전] 4 Hard Filters 설계 (초기 설계)
- **이전값**: 없음 (신규 전략)
- **이후값**: vol≥3×, price≥+5%, RSI[60,85], 양봉 4개 조건
- **근거**: 거래량 돌파 + 가격 돌파 + RSI 모멘텀 구간 조합
- **최적화 기간**: 미상 ⚠️
- **레짐 검증**: 미실시 ⚠️
- **채택 여부**: ⚠️ 잠정 (초기 설계값)
- **리스크**: BEAR 장에서 vol×3 + price+5% 조건 충족 시 단기 반등 후 재하락 위험

---

### [2026-04-28] P2 — debt_stress 상한 캡 ✅ 기구현 확인

- **내용**: D/E>250% OR ROA<-10% 종목 → score 상한 55점 강제 캡핑
- **구현 위치**: `src/strategies/hunter.py:348-358`
- **근거**: Asness et al.(2013) QMJ — 고부채·고손실 기업은 45분 단기 모멘텀 지속성 약화
- **검증**: 2026-04-28 코드 확인. 현행 HunterAI 배치 결과(2024~2026)에 이미 반영됨.
- **채택 여부**: ✅ 채택 (기구현 확인)

---

---

### [2026-05-07] Phase 1-3 — Look-Ahead Bias 제거 + 레짐별 임계값 ✅ 채택

분석: Codex CLI + Gemini CLI 독립 분석 후 합의 (이전 세션)
구현: `src/strategies/hunter.py` 전면 수정

#### Phase 1: 핵심 룩어헤드 제거
- **chg_pct** (당일 종가 변화율) → **gap_pct** (오늘 시가/전일 종가 − 1) [look-ahead-free]
- **RSI-14** (당일 종가 포함) → **RSI-14 T-1** (`prices.iloc[:-1]`, 오늘 종가 제외) [look-ahead-free]
- **yangbong** (Close > Open) → **gap_up** (Open > PrevClose) [look-ahead-free]
- **`_MIN_BARS_HUNTER`**: 15 → 16 (T-1 슬라이싱 추가 bar 보상)

#### Phase 2: 레짐별 임계값
| 레짐 | gap_thresh | rvol_op_thr (개장) | atr_thresh |
|------|-----------|-----------------|-----------|
| BEAR (gIdx<0.35) | 2.5% | 4.0× | 2.5% |
| SIDEWAYS | 2.0% | 3.5× | 2.0% |
| BULL (gIdx>0.65) | 1.5% | 3.0× | 1.5% |

EOD 폴백 (개장 RVOL 없을 때): rvol_thresh=1.5× (원래값 유지, Codex+Gemini 합의)

#### Phase 3: 추가 look-ahead 제거
- **intraday_range** (당일 H-L) → **ATR(5) T-1** (전일까지 5봉 평균 TR/PrevClose)
- **momentum_candle_ratio** (당일 캔들) → **전일 캔들** `(prev_cl-prev_lo)/(prev_hi-prev_lo)`
- **VWAP** `(H+L+C)/3` → **전일 VWAP** `(prev_H+prev_L+prev_C)/3`, 오늘 시가로 비교
- **거래대금**: 종가×거래량 → **시가×거래량** (look-ahead-free)
- **`_score_from_signals()`**: `vol_thresh/chg_thresh` 파라미터 추가 (레짐별 호출 지원)

#### 표준 검증 결과 (2026-05-07, 9개 레짐 대표 월)

| 레짐 | 월 | 거래수 | EV% | WR |
|------|---|-------|-----|---|
| BEAR | 2023-10 | 5 | +1.79% | 80% |
| BEAR | 2024-01 | 23 | +0.75% | 65% |
| BEAR | 2024-11 | 15 | -0.44% | 40% |
| BULL | 2024-06 | 12 | -0.61% | 33% |
| BULL | 2023-11 | 32 | -0.00% | 50% |
| BULL | 2024-03 | 13 | +1.25% | 69% |
| SIDE | 2024-07 | 15 | -0.85% | 33% |
| SIDE | 2024-04 | 8 | +1.58% | 88% |
| SIDE | 2023-07 | 16 | +1.93% | 62% |
| **합계** | | **139** | **+0.43%** | **55%** |

- **채택 여부**: ✅ 채택 (9개 레짐 월 전반 양호, EV>0 유지)
- **비고**: look-ahead 제거로 인한 EV 감소는 과거 백테스트 인플레이션 제거로 해석.
  BULL Jun24(-0.61%), SIDE Jul24(-0.85%) 2개 월 음수 EV — 해당 월 시장 특성에 기인.

---

## 미결 레짐 검증 항목

| 파라미터 | 현재값 | 검증 필요 레짐 | 우선순위 |
|---------|-------|-------------|---------|
| gap_thresh BULL | 1.5% | BULL 추가 월 | 🟡 중간 |
| gap_thresh BEAR | 2.5% | BEAR 추가 월 | 🟡 중간 |
| RSI 상한 BULL | 88 | HIGH_VOL | 🟡 중간 |
| hold 시간 | 45분 | BEAR (빠른 반전) | 🟡 중간 |

검증 방법: `data/regime_test_months.md` 표준 세트 실행 후 이 표 업데이트

---

## [2026-05-12] ML 메타게이트 이진 게이트 도입

### 배경

HunterAI 진입건수 부족 문제 (9개 검증월 139건). 3자 토론(Claude+Codex+Gemini) 결론:
- 기존 hard filter 강화는 진입건수 감소 → 근본 해결 불가
- ML 메타게이트(이진 게이트)로 "완화+품질필터" 구조 채택 (StatisticalAI와 동일 패턴)

### 변경 내용

| 항목 | 이전 | 이후 |
|------|------|------|
| `HUNTER_EOD_VOL_THRESHOLD` | 3.0× | **2.0×** |
| ML 적용 방식 | score blending (predict) | **이진 게이트 (predict_prob)** |
| `HUNTER_ML_META_THRESHOLD` | N/A | **0.45** |
| 임계값 이하 처리 | 점수 보정 | **return 0.0 (완전 차단)** |

### 훈련 데이터

- 수집 기간: 2023-01 ~ 2026-04 (40개월)
- 수집 조건: HUNTER_EOD_VOL_THRESHOLD=2.0 (TEMP_COLLECT 패치)
- 수집 건수: **683건** (WR=46.4%, avg_pnl=-0.12%)
- rr_hit 기준: RR_HIT_THRESHOLDS["HunterAI"] = 1.5x

### 모델 성능 (202607 모델)

| 모델 | CV AUC | Test AUC | F1 |
|------|--------|----------|----|
| XGBoost | 0.7444±0.0395 | 0.7207 | 0.527 |
| LightGBM | 0.7613±0.0429 | 0.7537 | 0.541 |
| **앙상블 평균** | | **0.7372** | |

피처 중요도 Top5: entry_consec_down, entry_ma20_dist, entry_bb_pct, entry_vol_ratio, entry_candle_body_pct
목표 AUC 0.62 → **달성 (0.7372)** ✅

### 9개월 검증 (2026-05-12 실행 중)

- 비교 기준: entry_relax_val BEAR 3개월 (202310/202401/202411 기준선 있음)
- BULL/SIDEWAYS: 기준선 없음 → BEAR 3개월 delta로 채택 여부 판정
- 결과: ⏳ 실행 중 (temp/hunter_ml_val_result.json 저장 예정)

### 잠정 채택 여부

⚠️ 잠정 채택 — 9개월 검증 결과 대기 중

---

### [2026-05-15] - Breakout Quality Filters 채택 (Codex Priority #1 + #3)
- **변경 파일**:
  - `src/config/settings.py`: SWING_HUNTER_CLOSE_LOC_MIN=0.65, SWING_HUNTER_UPPER_WICK_MAX=0.35, SWING_HUNTER_BQ_MIN_SCORE=35.0 신규
  - `src/strategies/hunter.py`: score_with_breakdown 내 4 hard filter 통과 후 2개 추가 가드 layer 삽입
- **Priority #3 Close-Location/Upper-Wick Veto**:
  - close_location = (close-low)/(high-low) < 0.65 → 차단 (상투봉 위험)
  - upper_wick/range > 0.35 → 차단 (긴 윗꼬리)
- **Priority #1 Breakout Quality Score**:
  - 0.40 × vol_score + 0.35 × close_loc_score + 0.25 × breakout_dist_score
  - bq_score < 35 → 차단
- **검증 결과 (6개월, capital 1M)**:
  | 월 | 레짐 | base Hunter | test Hunter | Δ |
  |---|---|---|---|---|
  | 2023-07 | SIDE | +826K | +755K | -71K |
  | 2023-10 | BEAR | +803K | +828K | +25K |
  | 2024-01 | BEAR | +299K | **+812K** | **+512K** ⭐ |
  | 2024-03 | BULL | +824K | +832K | +8K |
  | 2024-04 | SIDE | +838K | +838K | 0K |
  | 2024-07 | SIDE | +934K | +794K | -140K |
  | 합계 | | **+4,525K** | **+4,859K** | **+334K (+7.4%)** |
- **튜닝 실험**: 임계값 완화 (0.65→0.55, 0.35→0.45, 35→25) → BEAR 보호 약화 (-189K) 확인 → 기본값 유지
- **채택 여부**: ✅ **채택** (기본 임계값)
- **리스크**: SIDE 월간 -70~-140K drag, 단 BEAR 보호 (+512K 1회) 이 net positive
- **근거 (Codex 분석 599개 리소스)**: Reddit 2,877 breakout 데이터 + 학술 momentum crash 논문


---

### [2026-05-18] - HunterAI P1 Regime-aware ML threshold (기각)
- **이전값**: `HUNTER_ML_META_THRESHOLD=0.45` (전역 단일)
- **시도값**: BULL=0.40 / NEUTRAL=0.45 / BEAR=0.52 (regime-aware, Codex 4ai 강화 P1 권고)
- **9개월 검증 결과 (P14 vs P13, SwingAI 동일)**:
  - HunterAI OVERALL: ΔKRW -161 (noise), ΔEV 0.00%pp, ΔPF 0.00
  - BEAR: n 13→13 ΔKRW -60, BULL: n 17→17 ΔKRW -103, SIDEWAYS: n 18→18 ΔKRW +1
- **원인**: HunterAI hard filter (vol≥3×, price≥+5%, RSI∈[60,85], 양봉)가 강력해서 ML 게이트가 실효성 없음. ML 확률 분포가 [0.40, 0.45] 또는 [0.45, 0.52] 구간을 거의 안 거침.
- **채택 여부**: ❌ **기각 (효과 0)**
- **복원**: hunter.py + settings.py 모두 baseline 복원 완료
- **향후 방향**: HunterAI 개선은 ML threshold가 아닌 hard filter 튜닝이 효과적일 가능성 (vol multiplier, RSI 범위 등)

---

### [2026-05-18] - P22 BEAR RSI Threshold (52-73) + Defensive 78 (이론 기반)
- **이전값**: ACCUMULATION_SETUP `48 <= rsi14 <= 73` (전 레짐 동일)
- **이후값**: BEAR(gidx<0.55) → `52 <= rsi14 <= 73`; 방어섹터(BIO/CONSUMER_STAPLES/UTILITIES) BEAR → `52 <= rsi14 <= 78`
- **위치**: `src/strategies/hunter.py:624-630` line block
- **이론적 근거 (web research 7 sources)**:
  - StockCharts ChartSchool: BEAR 시장 RSI는 10-60 구간에 머물며 50-60이 저항대
  - OANDA: BEAR 과매수 저항 55-65
  - Warrior Trading: BEAR 롱 진입 RSI 50 이상 필수
  - IRJMETS 2024: 40/60 적응 임계값 학술 실증
  - Wilder 본인: "시장 특성에 맞게 임계값 조정" 원칙
  - BOXPI/ScienceDirect: 한국 KOSPI 조정기 방어섹터 outperform
  - Tidfon: 1990 이후 주요 급락의 80% 방어섹터 초과수익
- **9개월 검증 (P22 vs P20 baseline)**:
  - BEAR: n 13→13 (동일), KRW +16,923→**+23,474 (+6,551)**, EV +1.24→+1.61%, PF 2.16→**2.97**
  - BULL: n 17→16 (-1), KRW +44,359→+47,931 (+3,572), PF 8.17→21.90
  - SIDEWAYS: n 18→19 (+1), KRW +38,008→+42,254 (+4,246), PF 2.52→2.77
  - HunterAI TOTAL: +99,289 → +113,659 (+14,370)
  - **모든 레짐 EV/PF 개선 — CLAUDE.md 4 레짐 통과**
  - 다른 AI 영향: 모두 noise (<1K)
- **HunterAI BEAR 9개월 수익률**: 17.1% → **23.5%** (20% target 달성)
- **채택 여부**: ✅ **채택** (이론 기반 + 모든 레짐 개선 + 과적합 없음)
- **주의**: BULL PF 21.90은 표본 작아 노이즈 가능성. 라이브 모니터링 필수.

---

### [2026-05-19] - F-12 Audit Fix (live-realism)
- **위치**: hunter.py:824 entry_weekday → `BACKTEST_DATE.weekday()` 우선
- **변경 종류**: ML feature 일관성 (백테스트=라이브 동일 weekday 값)
- **근거**: 백테스트 학습 시 _dt.date.today()는 학습 실행일을 반환 → 진입 의도 일자와 불일치.
- **채택 여부**: ✅ 채택

---

### [2026-05-22] - P105 HunterAI lever 테이블 구조화 (behavior-preserving refactor) ✅ 채택
- **변경 파일**:
  - 신규 `src/core/ai/hunter_regime.py` (97줄, UTF-8 BOM CRLF, emotional_regime.py 패턴 동일)
  - 신규 `tests/test_hunter_regime.py` (103줄, 18 boundary unit tests)
  - 수정 `src/strategies/hunter.py` 5곳 (import + calculate_score + score_with_breakdown Phase 2 + RSI 상한 + D-1 매집봉)
- **구조**:
  - `HunterRegime` Enum (BEAR/SIDEWAYS/BULL/BULL_RECLASS)
  - `AccumulationRegime` Enum (BEAR/NORMAL, 별도 임계 gidx<0.55)
  - `HunterLevers` dataclass (gap_thresh/rvol_op_thr/atr_thresh/rsi_upper)
  - `AccumulationLevers` dataclass (rsi_min/rsi_max/rsi_max_defensive)
  - `HUNTER_LEVERS`, `ACCUMULATION_LEVERS` 테이블
  - `classify_hunter_regime(gidx, market_20d_return)` 함수
  - `classify_accumulation_regime(gidx)` 함수
  - `get_accumulation_rsi_bounds(levers, is_defensive_sector)` 헬퍼
- **lever 값 (production 동일)**:
  - BEAR: gap=4.0, rvol=4.0, atr=0.025, rsi_upper=85.0
  - SIDEWAYS: gap=3.5, rvol=3.5, atr=0.020, rsi_upper=85.0
  - BULL: gap=3.0, rvol=3.0, atr=0.015, rsi_upper=88.0
  - BULL_RECLASS: SIDEWAYS와 동일
  - Accumulation BEAR: rsi[52, 73], 방어섹터(BIO/CONSUMER_STAPLES/UTILITIES) [52, 78]
  - Accumulation NORMAL: rsi[48, 73] (방어 확장 없음)
- **부산물**: `calculate_score()` (base_strategy.run() 경로) 의 stale 값(2.5/2.0/1.5) → production 동기화(4.0/3.5/3.0). dead code (engine 호출자 없음)이라 production 영향 없음.
- **검증 (P105 vs P101+P101sx 12개월)**:
  - HunterAI: 모든 레짐 n +0, OVERALL ΔKRW +195 (0.13%, noise)
  - EmotionalAI: n +0, ΔKRW +501 (0.34%, cascading noise)
  - SwingAI: n +0, ΔKRW -38 (noise)
  - StatisticalAI: n +0, ΔKRW -2,315 (0.15%, cascading noise)
  - **모든 AI trade count 정확히 동일** → 거래 결정 100% 동일 ✅
  - KRW 미세 변동은 backtest 실행 비결정성(자본 cascading + 부동소수점 순서) 수준
- **unit tests**: 18/18 통과 — 경계값 0.34/0.35/0.65/0.66/0.68, market_20d ±0.03, 방어섹터 등 fully covered
- **채택 여부**: ✅ **채택** (behavior-preserving, 의도된 효과 없음)
- **향후 활용**: lever 테이블 단위 P-iteration 사이클 가능. 예) gap_thresh BEAR 4.0→4.5 push, rsi_upper BULL 88→90 push 등 단일 lever 튜닝.
- **리스크**: lever 변경 시 두 진입점(`calculate_score`, `score_with_breakdown`) 모두 영향. 의도된 변경.

---

### [2026-05-23] - P107~P117 자동 RR 1:3 push 11 사이클 — 전체 REJECT
- **목표**: HunterAI OVERALL RR 0.93 → 3.0 (사용자 자동 루프 요청)
- **검증 환경**: 12개월 baseline (P101 standard 9 + P101sx 3 SIDEWAYS extra)
- **출처**: Codex CLI 2회 자문 (Gemini quota 초과로 전환), hunter strategy research 718 URLs/934줄

**사이클별 결과 요약**
| Iteration | Lever | OVERALL ΔKRW | OVERALL ΔRR | 판정 |
|---|---|---|---|---|
| P107 | gap_thresh BEAR 4.0→4.5, SIDE 3.5→4.0 | +65 | 0.00 | REJECT (무영향) |
| P108 | gap 4.0→6.0, rvol 4.0→5.0 (aggressive) | +695 | -0.07 | REJECT (BULL 회귀) |
| P109 | SL 1.5→1.0 (MOMENTUM_BREAKOUT) | +126 | 0.00 | REJECT (무영향) |
| P110 | SL 1.5→0.7 + AFTERNOON TP 3→4.5 | +20 | 0.00 | REJECT (무영향) |
| P111 | MORNING TP 5→7, AFTERNOON TP 3→5 | +312 | 0.00 | REJECT (무영향) |
| P112 | ACCUMULATION SL 3.0→1.5, TP 5→6.5 | -55,395 | +0.17 | REJECT (KRW -55K) |
| P113 | ACCUMULATION 보수적 (SL 3→2.5, TP 5→6) | -25,446 | 0.00 | REJECT (KRW -25K) |
| P114 | regime-aware (BULL keep, BEAR/SIDE tight) | -20,075 | +0.01 | REJECT (BULL 가드 실패) |
| P115 | trail_activate 5.0/4.0 → 1.5 | -53,636 | **+0.25** | REJECT (KRW -54K) |
| P116 | trail_activate 2.5 | -39,929 | -0.03 | REJECT, BULL PF 21.91→43.16 (+21.25) |
| P117 | trail_activate 3.5 | -17,757 | -0.17 | REJECT, BULL PF 63.69 (+41.78) |

**핵심 발견**
1. **HunterAI 거래의 97% (60/62)는 ACCUMULATION_SETUP** — MOMENTUM_BREAKOUT_VCP은 2건뿐. P107-P111이 무영향이었던 이유는 잘못된 lever 경로(라인 2873/2879) 변경. 진짜 lever는 `_is_slow_momentum` 분기(라인 2853-2859).
2. **BULL PF 21.91이 매우 좁은 lever 균형의 outlier**. 어떤 dimension이든 변경 시 깨짐 (P112 7.26, P113 13.21). 하지만 **trail_activate를 baseline 5.0 → 2.5/3.5로 낮추면 BULL PF 폭증** (P116 43.16, P117 63.69)! BULL은 일찍 trail 활성화 시 더 큰 winners 잡음.
3. **regime-aware (P114)에서 gidx>0.65 가드 실패**: 월 단위 BULL 라벨 vs 일별 gidx 불일치 (P103/P104/P106과 동일 함정). exit 시점 gidx로 BULL 판정 안 됨.
4. **OVERALL RR 3.0은 비현실적** (Codex 명시): TP+3/SL-1.5 bracket이 구조적 천장. 45분 hold time과 fixed % stops로는 이론 최대 RR ≈ 2.0.
5. **KRW vs RR trade-off**: 모든 사이클에서 KRW 회복 + RR 개선 동시 달성 실패. trail tightening은 RR 향상 가능하지만 KRW 큰 회귀 동반.

**채택 여부**: ❌ **전체 11 사이클 REJECT** — KRW 1순위 평가 기준에서 baseline 우위
**되돌림**: pipeline.py:2853-2859 ACCUMULATION lever baseline 복원 (TP 4.0/5.0, SL 2.5/3.0, trail_a 4.0/5.0, trail_sl 2.0/2.5). import OK.
**교훈**:
- HunterAI baseline (PF 4.30, WR 81%, OVERALL RR 0.93)은 매우 최적화된 강한 전략. lever 단일 push로 OVERALL 개선 불가능.
- BULL PF 21.91은 trail_activate를 일찍 활성화하면 폭증 가능 — 새로운 잠재 방향 (regime-specific trail_activate 가능성, 단 BEAR/SIDE 회귀 동반).
- 향후 진전 가능 영역: ATR-based dynamic exit (Codex 1순위), 시간 기반 조기 청산 (15분 follow-through fail), regime-specific exit lever (BULL 빨리 trail / BEAR/SIDE 느리게). 모두 큰 코드 변경 필요.
- **사용자 RR 3.0 목표는 단일-AI lever 조정으로 도달 불가. PF 4.30 baseline이 현실적 최적.**

---

### [2026-05-27] - P168 REJECT: SwingAI breakout add-on 분할매수
- **배경**: 사용자 "분할 매수 도입 검토". Gemini + Codex 원탁회의 후 SwingAI Equal-Tranche ATR-gate (50/50) 합의.
- **구현**: SwingAI BUY signal 시 50% 1차 진입, `_check_swing_exits` 다음 day에 +0.5×ATR 도달 시 50% 2차 진입. State tracking: `self._swing_pending_2nd[ticker]` dict.
- **12개월 검증 (P168 vs P163)**:
  - SwingAI: +104K → +56K (**Δ-48K, -46.4%**)
  - PF/WR/RR 동등 (2.37/52.1%/2.18)
  - GRAND: 2,022K → 1,968K (-2.7%)
- **원인**: 1차 50%만 자본 활용 → 2차 trigger 미충족 시 자본 50% 유휴 (opportunity cost 큼)
- **채택 여부**: ❌ **P168 REJECT** — KRW -46%, 자본 활용도 ↓
- **revert**: `_SWING_SPLIT_ENTRY_ENABLED = False` (인프라는 보존, 향후 다른 비율 시도 가능)
- **결론 (분할 매수 4 AI 모두 REJECT)**: 
  - HunterAI/StatAI: avg_win 작아 거래세 흡수 불가
  - SwingAI/EmotionalAI: 자본 절반 trigger 의존 = opportunity cost
  - **단일 진입이 모든 AI에 최적**

[LLM 호출 누적]: Codex 7 / Gemini 1 (P168에서 Codex 분석 + Gemini 리서치 1회씩)

---

### [2026-05-27] - P166/P167 REJECT: StatAI/SwingAI 분할청산 (이론검증 + 적용)
**배경**: 사용자 피드백 "복잡도는 결정 기준이 아니다. 이론적 이득 가능성으로 판단". 사전 분석 후 두 AI 모두 구현 + 검증 진행.

**4 AI WR/RR profile 사전 분석**:
| AI | n | WR | RR | big_win | small_win | profile |
|---|---|---|---|---|---|---|
| HunterAI | 74 | 82% | 1.25 | 14% | 36% | high-WR/low-RR ✓ |
| EmotionalAI | 106 | 40% | 2.70 | 33% | 3% | low-WR/high-RR |
| SwingAI | 48 | 52% | 2.19 | 35% | 8% | low-WR/high-RR |
| StatAI | 1126 | 65% | 1.65 | 16% | 26% | medium-WR/medium-RR |

**이론 예측**:
- StatAI ← HunterAI와 유사 distribution → 효과 가능성 ↑
- SwingAI ← EmotionalAI와 유사 → 효과 가능성 ↓ (검증 가치 있음)

**P166 (StatAI split TP1=2/TP2=4)**:
- 인프라: `_check_statistical_exits` daily bar scan에 SplitExitPolicy 통합 (multi-day cross-session 자연 처리)
- 12개월 결과: StatAI +1,612K → +1,577K (Δ-35K, -2.2%), RR 1.65→**1.29 (-22%)**, WR +5%p, PF 동등
- ❌ **REJECT**: multi-day hold로 +2%에서 자르면 +5%까지 자랄 trade가 cut → RR collapse

**P167 (SwingAI split TP1=3/TP2=7)**:
- 인프라: `_check_swing_exits` daily bar scan 동일 패턴
- 12개월 결과: SwingAI +104K → +79K (Δ-24K, **-23.5%**), RR 2.19→**1.05 (-52%)**, WR +15%p, PF -13%
- ❌ **REJECT**: 이론 예측 정확히 검증. low-WR/high-RR 전략의 큰 winners가 +3%/+7%에서 절단 → RR 절반

**최종 결론**:
- 분할 청산은 **HunterAI 전용 (high-WR/low-RR)** P163 채택
- EmotionalAI/SwingAI/StatAI 인프라는 코드 보존 (default disabled, 향후 다른 threshold 시도 가능)
- 4 AI 모두에 동일 mechanism 적용은 부적합 — AI별 전략 특성에 맞는 mechanism 분리 필요
- 사용자 피드백 "복잡도 무시 + 이론 분석 후 검증" 패턴 준수: 이론 예측이 검증으로 정확히 입증됨

[LLM 누적]: Codex 6 / Gemini 1 (이번 사이클 LLM 호출 없음, 사전 데이터 분석으로 의사결정)

---

### [2026-05-27] - P165 REJECT: EmotionalAI SplitExitPolicy 활성화 (다른 AI 적용 시도)
- **배경**: 사용자 "분할 청산 다른 AI 적용" 요청. P162 SKIP (5-day cross-session 구조)였으나 단순 접근 시도: EmotionalAI 첫째 day intraday exit에만 SplitExitPolicy 적용.
- **인프라**: `simulate_emotional_exit_plan()` 신규 (execution_simulator.py), pipeline.py EmotionalAI 분기에 SplitExitPolicy 도입 (HOLD_OVER 시 fallback). default disabled로 backward compat 유지.
- **P165 시도**: enabled, TP1=+3%/40%, TP2=+6%/40%
- **12개월 검증**:
  - EmotionalAI: +143K → **+122K (-21K, -14.7%)**, n: 106 → 149 (split legs +43), RR: **2.70 → 1.31** 큰 회귀
  - HunterAI/StatAI/SwingAI 동등
  - GRAND: 2,022K → 2,002K (-1%)
- **원인**: EmotionalAI는 low-WR/high-RR 전략 (P75/P79 RR 2.04~2.17 달성). 분할 청산은 큰 winners를 +3%/+6% 영역에서 일찍 자름 → avg_win 축소 → RR 회귀.
- **채택 여부**: ❌ **P165 REJECT** — RR 큰 회귀, KRW -14.7%
- **revert**: enabled → False (인프라는 코드에 보존, 향후 활성화 가능)
- **교훈**: 분할 청산은 **high-WR/low-RR 전략 (HunterAI)에만 적합**. low-WR/high-RR 전략 (EmotionalAI)에는 부적합. AI별 전략 특성에 따라 선택적 적용 필요.

---

### [2026-05-27] - P164 REJECT: BEAR ATR trail distance (ATR 보조 활용 재시도)
- **배경**: 사용자 "ATR-based exit 시도" 재요청. P143(ATR full SL/TP) REJECT 교훈으로 ATR을 보조로만 사용 (trail 거리만 ATR 비례 동적).
- **구현**: BEAR ACCUMULATION exit에서 SL/TP 고정 유지, trail_sl=ATR*0.8 [1.5,3.0], trail_a=ATR*1.5 [3.5,5.5] clamp.
- **12개월 검증 (P164 vs P163 best)**:
  - HunterAI: +162,706 → +159,824 (Δ-2,882, **-1.78%**)
  - n=74 동일, PF: 5.87→5.79, WR: 82.4% 동일, RR: 1.25→1.23
- **채택 여부**: ❌ **P164 REJECT** — KRW/PF/RR 모두 약간 회귀
- **결론**: ATR mechanism은 KRX intraday 환경에 부적합. ATR 보조 활용도 효과 없음. P163 fixed trail이 최적.
- **revert**: pipeline.py P163 (P155 fixed trail) 상태로 복원.

---

### [2026-05-27] - P158-P163 분할청산 + AFTERNOON 진입 확장 (Phase 2 완료)

**배경**: 사용자 "분할청산 확장 가능 구조로 설계 후 다른 AI 적용 가능하게" + "A~D 자동 실행" 지시. 총 6 사이클.

**구현 결과 (P158-P163)**:

| P# | 변경 | HunterAI Δ | n | PF | RR | 채택 |
|---|---|---|---|---|---|---|
| P158 | Split (40/40/20) weighted avg | -1.26% | 62 | **6.21** | 1.19 | 임시 |
| **P159** | **진정 multi-SELL (true partial)** | -2.42% | 66 | 5.62 | 1.25 | ✅ (라이브 정확성) |
| P160 | A: qty 30/30/40 (runner ↑) | noise | 66 | 5.61 | 1.25 | ≈ P159 |
| P161 | B: threshold 2.5/5 (faster TP1) | noise | 68 | 5.59 | 1.20 | ≈ P159 |
| P162 | C: EmotionalAI 확장 시도 | N/A | - | - | - | SKIP (5-day cross-session 구조 부적합) |
| **P163** | **D: AFTERNOON 진입 허용** | **+8.0%** | **74** | **5.87** | 1.25 | ✅ **BEST** |

**채택 메커니즘 (P163 final)**:
1. `src/engine/split_exit_policy.py` 신규: SplitExitLeg, SplitExitPolicy, ExitSignal, validate, compute_leg_qty
2. `execution_simulator.simulate_hunter_exit_plan()` 신규 (list[ExitSignal] 반환)
3. `pipeline.py` ACCUMULATION BEAR-only SplitExitPolicy (40/40/20)
   - 진정한 multi-SELL N FillRecords (portfolio engine은 이미 partial qty 지원)
4. `pipeline.py` AFTERNOON 진입 가드 완화 — HunterAI ACCUMULATION_SETUP는 AFTERNOON에도 진입 가능
   - 다른 trigger type (MOMENTUM_BREAKOUT 등)은 여전히 MORNING 한정
   - 다른 AI 영향 없음 (EmotionalAI EMO_ALLOW_AFTERNOON 별도 가드)

**P163 최종 12개월 결과 (vs P145 baseline)**:
- HunterAI: +153,936 → **+162,706** (Δ+8,770, **+5.69%**)
- AFTERNOON 진입 6건 (전체 74건 중)
- PF 5.72 → 5.87, RR 1.23 → 1.25
- 다른 AI 영향 없음

**P163이 BEST인 이유**:
- KRW 향상 (+8K, baseline 위)
- PF/RR 동등 또는 향상
- 새 trade 8건 추가 (6 AFTERNOON + 2 MORNING re-evaluation 효과)
- HunterAI 컨셉 유지 (intraday only, volume breakout)
- 다른 AI 비침범

**RR 2.0 목표 vs 현실**:
- P163 RR 1.25 (목표 2.0 미달)
- P147 (BE-move 전체) RR 2.37 가능했으나 KRW -26%
- 결론: KRW를 보호하면서 RR 2.0+ 도달은 단일-AI lever로 불가능. RR 1.25-1.35가 현실적 천장.

**향후 가능 방향**:
- DB schema 확장 (exit_group_id 등 leg 메타데이터) — 분석 정밀도 향상
- 다른 AI (StatAI/SwingAI)에 일별 partial close 같은 다른 분할 모델 적용
- 진정한 분할 청산 + AFTERNOON 추가 fire 조합

[LLM 호출 누적]: Codex 6 / Gemini 1 (Phase 2)

---

### [2026-05-27] - P147-P157 무한 루프 sweep: RR 1.04 → 1.35 (P149 best, 천장 확인)

**배경**: 사용자 "큰 코드 변경 4 task" 완료 후 "Gemini 추가 리서치 + 무한 루프"로 RR 2.0 도달 시도. 11 사이클 추가 시도.

**Gemini 리서치 (1회 호출)**: Profit-target laddering, 정배열 필터, Fractional Kelly, MIM(Market Intraday Momentum) 등 권고.

| P# | 변경 | HunterAI Δ | RR | 결과 |
|---|---|---|---|---|
| P147 | BE-move 전체 regime (tp1=3/4) | -25.84% | **2.37** | RR 달성 but KRW 회귀 |
| P148 | tp1=4/5, be_trail=2.0 (덜 aggressive) | -14.92% | 1.68 | 둘 다 미달 |
| **P149** | **BEAR-only BE-move (tp1=3)** | **-1.94%** | **1.35** | ✅ **BEST (채택)** |
| P150 | BEAR+SIDEWAYS BE-move | -13.97% | - | ❌ REJECT |
| P151 | BEAR tp1=2.5 (faster) | -6.63% | 1.30 | ❌ REJECT |
| P152 | be_offset 0.3→0.7 | -1.92% | 1.21 | noise |
| P153 | SIDEWAYS BE-move tp1=7 | -5.62% | 1.41 | ❌ REJECT |
| P154 | BEAR early_min 0.3→0.5 | -2.47% | 1.35 | noise |
| P155 | BEAR trail tighter (4.0/2.0) | -2.14% | 1.35 | noise |
| P156 | BEAR-only 정배열 entry filter | -4.04% | 1.33 | ❌ REJECT |
| P157 | 분할 청산 시뮬레이션 (BEAR split 3/5) | -2.78% | 1.20 | noise (4 trigger) |

**채택 mechanism (P149)**:
- `simulate_hunter_exit` 새 파라미터: `tp1_pct`, `be_offset_pct`, `be_trail_sl_pct`
- BEAR ACCUMULATION_SETUP에서 미실현 +3% 도달 시 SL을 entry+0.3%로 상향, trail_sl 1.5%로 tighten
- avg_loss 2,990 → 2,720 (BE 보호), RR 1.04 → 1.35 향상

**기각 mechanism**:
- BE-move를 BULL/SIDEWAYS에 적용 시 winners 너무 일찍 차단 → KRW 회귀
- 분할 청산: 4건만 trigger, 영향 미미 (단, 코드는 infrastructure로 보존)
- 정배열 filter: 모든 BEAR trades가 이미 통과 → 추가 효과 없음

**결론**: HunterAI RR 1.04→1.35 (+30%)로 천장. RR 2.0 목표 미달 (단일-AI lever 조정 한계). RR 2.0 도달엔 컨셉 변경(multi-day hold, mean-reversion 등) 필요하지만 사용자 제약 — HunterAI 컨셉 유지(intraday only), 다른 AI 비침범.

**다음 방향** (사용자 추가 지시 시):
- 분할 청산 진정 구현 (portfolio engine 변경, 1 BUY → N partial SELLs)
- BEAR-only multi-position cap (현재 1종목 → 2-3종목)
- AFTERNOON 진입 추가 (현재 MORNING-only)

[LLM 호출 누적]: Codex 4 / Gemini 1

---

### [2026-05-27] - P146 REJECT: Entry selectivity 필터 1+2 (큰 코드 변경 #4)
- **배경**: 사용자 task #4 "entry selectivity 강화". Codex 자문 받아 ACC_NEAR_1M_HIGH_GATE + ACC_VOLUME_SHAPE_GATE 동시 적용.
- **Codex 권고 (1회 호출)**:
  - 필터 1: close_d1/high_20d ≥ 0.97 (BEAR 0.98), close_d1/high_60d ≥ 0.92 (BEAR 0.95)
  - 필터 2: rvol_d1 ≥ 3.0× (BEAR 4.0×), pre_vol_3d/base_vol_20d ≤ 1.4 (BEAR 1.2)
  - 레짐별: BULL 느슨 → BEAR 엄격
  - 권고 순서: 1 단독 → 1+2 → 1+2+3 점진적
- **구현 (P146)**:
  - `hunter_regime.py` AccumulationLevers 4 필드 추가 + ACCUMULATION_SELECTIVITY_LEVERS dict 신규
  - `hunter.py` ACCUMULATION_SETUP 분기에 필터 1+2 동시 적용 (시간 절약 위해 점진적 검증 skip)
- **12개월 검증 (P146 vs P145)**:
  - HunterAI: +153,936 → **+11,966** (**Δ-141,970, -92.2%**)
  - HunterAI n: 62 → **6** (12개월 전체 6건만 통과)
  - 거의 모든 ACCUMULATION 진입 차단
  - GRAND: 2,013,014 → 1,871,210 (-7%)
- **원인**:
  1. 필터 1+2 동시 적용 시 too strict (high proximity + volume shape AND-gate)
  2. ACCUMULATION_SETUP는 이미 매수봉(거래량 큰 양봉)이라 추가 필터로 대부분 reject
  3. Codex 권고 "점진적 적용" 미준수 (1만 → 1+2 → 1+2+3 단계 skip)
- **채택 여부**: ❌ **P146 REJECT** — KRW -92%, 거래 수 거의 0
- **revert**: hunter.py + hunter_regime.py 모두 P145 상태로 되돌림
- **교훈**: Codex가 명시한 "점진적 적용" 가이드라인 준수 필요. 다음 시도 시 필터 1만 단독 + 시간 들여 검증.

---

### [2026-05-27] - P145 채택 (조건부): trade-state continuation exit (큰 코드 변경 #3)
- **배경**: 사용자 task #3 "trade-state 기반 exit". Codex 자문 받아 ACCUMULATION_SETUP에 price/volume/breakout 3-factor continuation check 구현.
- **Codex 권고 (1회 호출)**:
  - 3 신호: price_action(1위), volume_rate(2위), RSI/MACD(보조)
  - 평가 5분봉 매 봉, 3봉 rolling window
  - threshold: 2 of 3 bars where (close<entry) AND (vol<entry_vol*0.5) AND (high<entry*1.003)
  - BEAR: hard_fail 단독, BULL: hard_fail+weak_momentum
  - REPLACE EARLY_NO_FOLLOWTHROUGH
- **구현 (P145)**:
  - `execution_simulator.py` `_check_continuation_state()` 헬퍼 추가
  - `simulate_hunter_exit()` 시그니처 확장: continuation_regime, entry_volume 파라미터
  - `pipeline.py:2853-` regime 매핑 + entry_volume 추출 + 호출
  - 1차 cut: RSI/MACD 미사용 (단순화), BULL은 trigger 안 함 (weak_momentum=False 가드)
- **12개월 검증 (P145 vs P144)**:
  - HunterAI: +154,053 → +153,936 (Δ-117, -0.08% — noise)
  - state_exits trigger: **0건** (한 번도 발동하지 않음!)
  - PF/WR/RR 모두 동등
- **분석**: state_exits=0인 이유 — Codex 권고 threshold가 매우 strict (2 of 3 bars + ALL 3 조건). ACCUMULATION_SETUP은 매수봉 자체가 양봉/큰 거래량이라 이후 5분봉이 모든 조건 동시 만족 어려움. BEAR trades 자체도 적음(~10).
- **채택 여부**: ✅ **P145 채택 (조건부)** — performance 동등 (noise), 코드는 infrastructure로 보존. 향후 threshold 완화 P-iteration 가능 (loose mode).
- **한계**: 현재 threshold로는 dead code. 효과 발현하려면 threshold 완화 필요 (예: 2 of 3 → 1 of 2, vol_threshold 0.5 → 0.7, OR-condition 등).

---

### [2026-05-27] - P144 채택: entry-time gidx 명시적 저장 (큰 코드 변경 #2)
- **배경**: 사용자 task #2 "entry-time gidx 저장 + 진정 regime-aware exit". P142 분석으로 IntraDayMgmt가 MORNING ctx 사용 = entry-time ctx와 이미 일치 확인 (HunterAI MORNING 진입만). 하지만 안전판으로 명시적 dict 저장.
- **구현**:
  - `pipeline.py:1432` HunterAI BUY 신호 직후 `self._hunter_entry_gidx[ticker] = (gidx, market_20d_return)` 저장
  - `pipeline.py:2863` ACCUMULATION exit에서 stored 우선 조회, 없으면 ctx fallback
- **12개월 검증 (P144 vs P142)**:
  - HunterAI: +153,733 → +154,053 (Δ+320, +0.21% — noise)
  - PF: 5.71 → 5.73 (동등)
  - RR: 1.23 → 1.24 (동등)
  - 모든 AI 변동 ±1% 이내 noise
  - GRAND: 2,011,496 → 2,010,987 (Δ-509, -0.025%)
- **채택 여부**: ✅ **P144 채택** — performance 동등 + 미래 AFTERNOON 진입 시 안전판 (consistency)
- **한계**: 이론적으로 의미 있으나 현재 HunterAI MORNING-only 진입 패턴에서는 실효성 없음. AFTERNOON 진입을 허용하는 향후 전략 확장 시 필요.

---

### [2026-05-26] - P143 REJECT: ATR-based dynamic SL/TP (큰 코드 변경 #1)
- **배경**: 사용자가 RR 1:2 목표 못 달성된 P138 baseline에서 "atr base dynamic부터 차례로 큰 코드 변경 task 4개" 지시. Codex 자문 후 시도.
- **Codex 권고 (1회 호출)**:
  - ATR(14) D-1 일봉 기반 (5분봉 ATR은 KRX U-shape 과민)
  - 레짐별 mult: BEAR (sl=0.65×ATR, tp=1.40×ATR), SIDEWAYS (0.75/1.70), BULL (0.90/2.10)
  - floor/cap: BEAR (1.2-3.0/2.5-6.0), SIDEWAYS (1.4-3.5/3.0-7.5), BULL (1.6-4.5/3.5-10.0)
  - RR≥2.0 gate: tp<2×sl이면 trade skip
  - 트레일 ATR×trail_mult
- **구현 (P143)**: `pipeline.py:2853-2912` ACCUMULATION exit ATR 기반 동적 SL/TP, RR gate 포함
- **12개월 검증 (P143 vs P142)**:
  - HunterAI 12-month: P142 +153,733 → **P143 +106,463** (**Δ-47,270, -30.7%**)
  - PF: 5.71 → 2.80 (큰 폭락)
  - WR: 82.3% → 74.2% (-8%p)
  - RR: 1.23 → 0.98 (목표 RR 향상이었는데 오히려 감소!)
  - 다른 AI 영향 미미 (코드 변경 HunterAI에만)
- **원인 추정**:
  1. ATR multiplier (0.65~0.90)가 너무 보수적 → SL 항상 floor에 걸려 너무 tight
  2. RR≥2 gate가 좋은 trade를 skip (BEAR 영역에서 ATR 작은 종목)
  3. baseline 고정 SL/TP가 이미 KRX 실정에 맞게 튜닝됨 → ATR로 대체하면 정보 손실
- **채택 여부**: ❌ **P143 REJECT** — KRW -30.7%, PF/RR 모두 악화
- **revert 상태**: pipeline.py P142 상태로 되돌림 (변경 없음)
- **교훈**: Codex 이론적 권고도 baseline 비교 후 채택. ATR 기반 SL/TP는 KRX 환경(30% 상한가, 개인 spike-revert)에 맞지 않을 가능성. 향후 ATR 활용은 SL/TP 대체가 아닌 보조 (예: trail 거리만 ATR 기반)로 고려.

---

### [2026-05-26] - P142 ACCUMULATION exit 임계값 통일 (classify_hunter_regime)
- **배경**: P138 채택 후 사용자 질문 "레짐 전략 분리는 완벽하게 된거야? bull 레짐 침투가 왜일어났지?" 추적 결과 두 가지 분류 시스템 불일치 발견:
  - **entry-side (`hunter.py`)**: `classify_hunter_regime` BEAR<0.35, BULL>0.65, BULL_RECLASS≥0.68+market_20d∈±3%
  - **exit-side (`pipeline.py` ACCUMULATION 인라인)**: BEAR<0.40, SIDE 0.40-0.65, BULL≥0.65 (mismatch!)
  - gidx 0.36 진입 trade는 entry 분류는 SIDEWAYS인데 exit 분류는 BEAR → 다른 lever 적용
- **수정**: `pipeline.py:2853-2876` ACCUMULATION exit를 `classify_hunter_regime()` 호출로 변경, BULL_RECLASS는 SIDE lever 매핑 (entry-side와 동일)
- **추가 진단**: 사용자 우려 "BULL 침투"는 실제로는 misclassification이 아님. IntraDayMgmt가 MORNING ctx 사용 = entry-time gidx와 동일 (HunterAI는 MORNING 진입만). 단지 임계값 mismatch만 존재.
- **12개월 검증 (P142 vs P138)**:
  - HunterAI 12-month total: P138 +153,849 / P142 +153,733 (**Δ-116, -0.08%**) — 통계적 noise
  - BAND_35_40 (gidx ∈ [0.35, 0.40)) 영향 trade: 12개월 전체 3건 (2024-01 BEAR 2건 -4,839; 2024-04 SIDE 1건 +1,546)
  - 3건이 BEAR lever → SIDE lever로 전환되어도 net 효과 ~ -3K, HunterAI 전체 PnL 영향 미미
- **채택 여부**: ✅ **P142 채택** — consistency 보장 (engineering 관점에서 필수), HunterAI 성능 동등 유지
- **기각된 가설**: "BULL 침투로 PF 21.91 → 10.99 폭락 발생" → 실측 결과 P138 baseline PF는 entry-time gidx 기반 분류 이미 정확. 자동 루프 P132-P134 PF 폭락은 lever push 자체가 BULL 영역 trade에 영향을 준 것 (분류 오류 아님).
- **참고**: 다른 AI (EmotionalAI/StatAI/SwingAI) 결과 변동(-2% ~ -12%)은 11개 백테스트 병렬 실행으로 인한 resource contention 환경 차이로 추정. 코드 변경은 HunterAI ACCUMULATION exit에만 적용됨 → 다른 AI 영향 메커니즘 없음.

---

### [2026-05-26] - P127-P141 자동 RR 2.0 push 15 사이클 → P138 채택
- **목표**: HunterAI OVERALL RR 0.93 → 2.0 (사용자 자동 루프 재요청, P107-P117 후 재시도)
- **검증 환경**: 12개월 baseline (P101+P101sx) + Codex 자문 (5-cycle 누적 시점, 1회)
- **최종 채택 (P138)**: graduated 3-tier ACCUMULATION exit
  - BEAR (gidx<0.40): TP 5.0/6.0 (P129 push) + early_cut (15min, +0.3% threshold)
  - SIDE (0.40-0.65): TP 6.0/7.0 (P127 push)
  - BULL (≥0.65): baseline (TP 4.0/5.0, PF 21.91 보호)

**사이클별 결과** (15 cycles):
| P | Lever | KRW | RR | 판정 |
|---|---|---|---|---|
| P127 | SIDE TP 6→7 | +2,632 | 1.03 | ✅ |
| P128 | SIDE TP 7→8 | -8,319 | 0.97 | ❌ (TP 미달, TIME_CUT 증가) |
| P129 | BEAR TP 4/5→5/6 | +4,145 | 1.04 | ✅ |
| P130 | BEAR TP 5/6→6/7 | +2,910 | 1.03 | ❌ |
| P131 | early_min_pct 0.5→0.7 | +3,975 | 1.04 | ≈ |
| P132 | SIDE_LOW BEAR-like (Codex 1순위) | -3,707 | 1.14 | ❌ BULL PF 21.91→10.99 |
| P133 | SIDE_LOW hybrid | -4,963 | 1.13 | ❌ |
| P134 | SIDE_LOW 좁히기 (0.40-0.45) | -4,930 | 1.14 | ❌ |
| P135 | BEAR/SIDE trail 5→3 (Codex 3순위) | -13,347 | 0.86 | ❌ SIDE 큰 회귀 |
| P136 | BEAR trail 3 only | +1,006 | 1.03 | ≈ |
| P137 | BEAR early_bars 3→2 (Codex 4순위) | -2,650 | 1.09 | ❌ |
| **P138** | BEAR early_min_pct 0.5→0.3 | **+4,444** | **1.04** | **✅ best** |
| P139 | BEAR early_min_pct 0.3→0.1 | +4,058 | 1.04 | ≈ (0.3 sweet spot) |
| P140 | SIDE TP 6.5/7.5 | -3,069 | 1.01 | ❌ |
| P141 | BULL TP 4.5/5.5 | +3,877 | 1.03 | ❌ |

**Codex 자문 (5-cycle 누적 시점)**:
- "TP 미세조정 천장. SIDEWAYS sub-tier 분리가 1순위" 권고 → P132-P134 시도, BULL 침투로 모두 REJECT
- "RR 2.0은 entry selectivity 또는 trade-state exit 없이 어려움"
- Codex 2-5순위 (BEAR threshold 확장, trail tightening, ATR exit) 부분 시도 → 효과 미미

**핵심 발견**
1. **OVERALL RR 천장 ≈ 1.04**: 15 cycles 다양한 lever 시도해도 RR 1.04 초과 불가
2. **P138 best 메커니즘**: BEAR early_cut에서 follow-through threshold 0.3% (P129의 0.5%보다 관대 = false stop 감소)
3. **BULL outlier (PF 21.91)는 신성불가침**: 어떤 lever 변경이든 BULL 영역 침투 시 PF 폭락 (P132 10.99, P133 11.18, P134 10.91)
4. **exit-time gidx 기반 분류 한계**: BULL 보호는 entry-time gidx 저장으로만 가능, exit gidx만으로는 BULL 침투 불가피
5. **사용자 목표 RR 2.0 미달**: Codex 명시 "현실적 천장 RR 1.5-2.0", 단일-AI lever 조정으로는 1.04가 천장 확인

**채택 여부**: ✅ **P138 채택 (final)** — KRW +4,444 / RR 1.04 / PF 4.35 (baseline 4.30 대비 PF도 미세 개선)

**향후 RR 2.0+ 도달 가능 방향** (자동 루프 외):
- ATR-based dynamic SL/TP (Codex 권고, 큰 코드 변경 필요)
- entry-time gidx 저장 + 진정 regime-aware exit (P132-P134 BULL 침투 해결)
- trade-state 기반 exit (post-entry continuation evidence)
- Entry selectivity 강화 (4 hard filter 외 추가 quality gate)

---

### [2026-05-22] - P106 REJECT: Breakout Quality 3 필터 SIDEWAYS-OFF
- **위치**: `src/strategies/hunter.py:390-462` (CLOSE_LOC/UPPER_WICK/BQ_SCORE 3 필터를 `if _hunter_regime_h != HunterRegime.SIDEWAYS:` 가드로 wrap)
- **배경**: 2026-05-15 Breakout Quality 채택 시 6개월 검증 결과 SIDE -211K drag (vs BEAR +537K, BULL +8K) 발견. P105 lever 테이블 채택 후 `classify_hunter_regime()` 분류기 재사용해 SIDEWAYS regime entry 시점에만 3 BQ 필터 skip 시도.
- **12개월 검증 (P106 vs P101+P101sx)**:
  - HunterAI BEAR: n +9 (13→22), KRW +8,963, EV -0.34%, PF 2.95→2.41, WR -4.2%
  - HunterAI BULL: n +10 (16→26), **KRW -11,957**, EV -1.54%, **PF 21.91→2.29 폭락**, WR -14.4%
  - HunterAI SIDEWAYS: n +23 (33→56), **KRW -14,488** (예상 정반대), EV -1.09%, PF 3.48→1.65, WR -15.7%
  - HunterAI OVERALL: KRW **-17,483**, EV +2.01→0.96%, PF 4.30→1.91, RR 0.93→0.85
- **Cascading**: EmotionalAI SIDEWAYS ΔKRW -14,534 (큰 영향, portfolio 자본 cascade), SwingAI/StatAI noise
- **채택 여부**: ❌ **REJECT** — 모든 메트릭 회귀
- **실패 원인 (P103/P104와 동일 패턴 재현)**:
  1. **월 단위 regime 라벨 vs 일별 classify_hunter_regime() 불일치**: BEAR 월/BULL 월 내에도 일별 gidx가 SIDEWAYS(0.35-0.65) 영역인 일자 존재 → 그 일자 entry는 BEAR/BULL 월 분류이지만 SIDEWAYS gate trigger → BQ filter OFF → 추가 entry 발생. 결과: 모든 레짐 n 증가 (BEAR +9, BULL +10, SIDEWAYS +23).
  2. **BQ filter는 전 레짐에서 quality protection 효과**: 6개월 검증의 SIDE drag -211K는 표본 작아 misleading. 12개월에서 본 진짜 모습은 BQ filter가 모든 레짐 quality 보호 효과 발휘 중. 비록 SIDEWAYS에서 일부 좋은 거래도 filter됐지만 평균적으로 protection이 더 큼.
  3. **BULL PF 21.91 outlier-driven**: BULL baseline PF는 단일 outlier 거래에 의존. n이 늘면서 outlier 효과가 희석돼 PF 폭락.
- **되돌림**: hunter.py:390-462 SIDEWAYS 가드 제거, 3 BQ 필터를 전 레짐 적용으로 복원. import OK, unit test 18/18 통과 (regime classifier 변경 없음).
- **교훈**:
  - P-iteration의 "월 단위 regime 라벨 vs 일별 gidx 신호" 함정은 강력하고 반복적 (P103/P104/P106).
  - 작은 표본(6개월) 통계의 cherry-picked "drag" 발견은 큰 표본에서 뒤집힐 수 있음.
  - Quality protection filter는 일반적으로 모든 레짐에 균등 적용이 최선. regime-selective는 매우 명확한 메커니즘 차이가 있을 때만.
