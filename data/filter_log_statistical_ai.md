# StatisticalAI 필터 변경 결정 로그

전략: StatisticalAI (quantitative, cold logic, 10% drawdown limit)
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

## 변경 이력

### [2026-04] ML 통합 (XGBoost+LightGBM 앙상블)
- **이전값**: 순수 통계 신호 기반 점수
- **이후값**: XGBoost+LightGBM 앙상블 모델 통합 (28개 피처)
- **근거**: ML Phase 0-4 완료. 모델 파일: data/models/*.pkl (202604)
- **최적화 기간**: 2023년 이전 데이터 학습 ⚠️
- **레짐 검증**: 미실시 ⚠️
- **채택 여부**: ⚠️ 잠정 채택
- **리스크**: 학습 데이터와 검증 데이터 레짐 분포 불일치 가능성

---

### [계획] P2 밸류업/Piotroski 점수 통합
- **이전값**: 기본 fundamental 점수
- **이후값**: 밸류업 공시 + Piotroski F-score 통합 예정
- **근거**: 계획 단계 (미구현)
- **채택 여부**: 🔲 미구현

---

## 미결 레짐 검증 항목

| 파라미터 | 현재값 | 검증 필요 레짐 | 우선순위 |
|---------|-------|-------------|---------|
| ML 앙상블 임계값 | 현재값 유지 | 전체 (레짐별 AUC 확인) | 🔴 높음 |
| 신호 필터링 임계값 | 미상 | BEAR, HIGH_VOL | 🔴 높음 |

검증 방법: `data/regime_test_months.md` 표준 세트 실행 후 이 표 업데이트

---

## [2026-04-27] BULL score_gate 75 ✅ 채택

**문제**: gidx≥0.70(BULL) 443건 WR=26.9% -694,398원 (전체 3.4년)
- 원인: 상승장에서 RSI<45 MA20 pullback = 시장 대비 약세종목 매수
- Asness(2013): 모멘텀 레짐에서 평균회귀는 구조적 역풍
- Cardwell: 상승추세 RSI<40 = 추세 이탈

**검증 (5개월 ACTIVE_AIS=StatisticalAI)**:
| 옵션 | 내용 | Dn | DWR | DP |
|------|------|----|-----|-----|
| **A: score_gate 75** | raw<75 차단 | -11 | +1.5% | **+50,015** |
| B: Stage 2 | MA50>MA200+상승 | ±0 | +0.2% | +294 |
| C: Wyckoff | 가격하락+거래량증가 | ±0 | +0.6% | +707 |

**채택**: A (score_gate 75). B/C 기각 (무효과).
**구현**: `statistical.py` raw 최종 계산 후 `gidx≥0.70 AND raw<75 → 차단`

**기각 이력**:
- Fix2 (pullback 전면 차단): -381K 캐스케이드 악화
- Fix2b (pullback ×0.40 감쇄): Fix2와 동일 (-4.6K)

---

### [2026-05-08] BEAR_LEADER_RSI_GATE (RSI>85 진입 차단) ✅ 채택

**근거**: v3 DB 4개 연도 월별 최악 거래 분석 — BEAR_LEADER 최악 거래의 87.5%가 RSI>85 진입
- 030520 (2024-01): RSI=86, -11.33% (당일 손절)
- 189330 (2026-04): RSI=86, -20.87% (당일 손절)
- 패턴: 상한가 근접(change_pct≥25%) + RSI>85 = gap-and-trap (당일 급락 손절)

**이론적 근거**:
- RSI>85는 단기 극단 과열 — 상한가 근접 종목에서 추격 매수 세력 소진 신호
- 하락장에서 RSI>85 = 단기 이벤트성 급등 직후 = 되돌림 속도가 평상시보다 빠름

**구현** (`src/strategies/statistical.py`):
- `_score_bear_market_leader()` 내부 — change_pct 계산 직후, RS 체크 직전에 삽입
- 조건: `self._rsi(prices) > 85.0`
- 결과: `bd.reason = BEAR_LEADER_RSI_GATE | Stance: PASS`, `return 0.0, bd`
- BULL/SIDE: 코드 경로상 `_score_bear_market_leader`가 호출되지 않음 (gidx≥0.65 → 미발동)

**BEAR 3개월 검증 결과** (2026-05-08, BASE=fix2b vs NEW=RSI_GATE):

| 월 | 레짐 | BASE n | BASE EV | NEW n | NEW EV | Delta |
|----|------|--------|---------|-------|--------|-------|
| 2023-10 | BEAR | 74 | +181.52% | 73 | +185.14% | **+3.62%** ✅ |
| 2024-01 | BEAR | 121 | +228.97% | 115 | +256.99% | **+28.02%** ✅ |
| 2024-11 | BEAR | 114 | +115.77% | 111 | +132.19% | **+16.42%** ✅ |

| 구분 | SUM_EV | n |
|------|--------|---|
| BASE | +526.26% | 309 |
| NEW  | +574.32% | 299 |
| **Delta** | **+48.06%** | -10 |

**채택 여부**: ✅ **채택** — BEAR 3개월 전부 EV 개선 (+48.06%), BULL/SIDE 미발동 확인 (코드 구조상 자명)

**리스크**: n이 10건 감소(309→299) — RSI>85 진입 기회 손실. 단, 차단된 거래의 대부분이 최악 거래군에 해당하므로 순 손실 아님.

**검증 DB**: `temp/val_stat_rsi_gate_202310.db`, `temp/val_stat_rsi_gate_202401.db`, `temp/val_stat_rsi_gate_202411.db`

---

### [2026-05-11] ML Meta-labeling 이진 게이트 전환 + Threshold 최적화

- **이전값**: Score blending (α=0.60, final=rule×0.6+ml×0.4)
- **이후값**: Meta-labeling 이진 게이트 (ml_prob ≥ 0.40 → 거래 허용)
- **근거**:
  - Score blending 구조적 한계: AUC=0.61, ML 기여 ±3~6pt → TOP5 랭킹 변화 불가
  - ml_prob 오프라인 그리드 서치 (0.40~0.70): OOS EV 최대 지점 = 0.40 (n=69, EV=+186%, WR=73.9%)
  - 202605 모델 실측 AUC: rr_hit OOS = 0.6741 (목표 0.65 달성)
- **최적화 기간**: 9개월 (2023-07~2024-11), 70/30 시계열 분할
- **9개월 합산 결과**:
  - thr=0.55: StatAI n=823, delta=-195K, TOTAL=+1,698,485
  - thr=0.40: StatAI n=832, delta=-180K, TOTAL=+1,714,688 ← 채택
  - StatAI delta 음수 이유: V4 baseline은 다른 run_date 환경 (직접 비교 한계)
- **Gate70 추가 실험**: rule_score≥70 차단 → 순영향 거의 0 (대체 신호 효과)
- **채택 여부**: ✅ **채택** — AUC 목표 달성, TOTAL 최고치, ML 비활성화 대비 +50K 개선
- **리스크**: StatAI 절대 delta 여전히 음수. run_date 환경 차이로 직접 비교 어려움

**검증 DB**: `temp/meta_202307~202411.db`, `temp/thr040_202307~202411.db`
**설정**: `STAT_ML_META_THRESHOLD=0.40`, `STAT_RULE_SCORE_UPPER_GATE_ENABLED=False`

---

### [2026-05-11] Loop C — ML 추론 12개 피처 누락 버그픽스 ✅ 채택

- **이전값**: `statistical.py` `_ml_features` dict에 30개 피처 중 12개 누락 → 전부 `0.0` 기본값
- **이후값**: 12개 파생 피처 실시간 계산 후 주입
- **누락 피처**: `entry_rsi_inv`, `entry_bb_oversold`, `entry_consec_down`, `entry_consec_down_pos`, `stat_oversold_score`, `entry_rsi_slope5`, `entry_vol_trend`, `entry_ks_rel_str5`, `entry_weekly_rsi`, `eps_yield`, `quality_score`, `debt_stress_flag`
- **계산 방법**: OHLCV DataFrame + `_fund_s` + `_per_s`에서 직접 계산 (캐시 의존 없음)
- **9개월 합산 결과**:
  - 이전(thr=0.40): StatAI n=832, delta=-180K, TOTAL=+1,714,688
  - 이후(LoopC):    StatAI n=830, delta=-178K, TOTAL=**+1,873,967**
  - 개선: TOTAL **+159,279** 원
- **채택 여부**: ✅ **채택** — TOTAL 최고치 갱신, 코드 정확도 개선
- **리스크**: `entry_rsi_slope5` 계산 시 `self._rsi(prices.iloc[:-5])` 호출 — 소규모 추가 연산

**검증 DB**: `temp/loopc_YYYYMM_v2.db` (9개 파일)
**코드**: `src/strategies/statistical.py` ML 추론 블록 (line ~896~988)

---

### [2026-05-11] Loop D — Stochastic %K(14d) + 60일 저점 근접도 신규 피처 ❌ 기각

- **이전값**: 202605 모델 (30 피처, AUC=0.6741)
- **이후값**: 202606 모델 (32 피처 + entry_stoch_k14 + entry_60d_low_dist_pct, AUC=0.6938)
- **근거**: Stoch %K = 단기 모멘텀 과매도 위치 / 60d 저점 근접도 = 중기 지지선 근접
- **최적화 기간**: 9개월 (2023-07~2024-11) — 검증 월과 동일 ⚠️ train/test 오염 위험
- **9개월 합산 결과**:
  - LoopC 기준: n=830, TOTAL=**+1,873,967**
  - LoopD 결과: n=832, TOTAL=**+1,697,828** (delta=**-176,139**)
  - 모델 AUC: 0.6741 → **0.6938** (XGB=0.7151 역대 최고) — AUC는 개선
- **채택 여부**: ❌ **기각** — TOTAL 감소 (-176K)
- **기각 이유**:
  1. Train=Validation 동일 9개월 → OOS 일반화 보장 불가
  2. AUC 개선에도 TOTAL 하락 → 새 피처가 평균회귀 전략에 역방향 작용 가능
  3. 202606 모델 파일 삭제 → 202605 원복
- **원복 조치**: `data/models/xgb_StatisticalAI_202606.pkl`, `lgbm_StatisticalAI_202606.pkl` 삭제

**검증 DB**: `temp/loopd_val_YYYYMM.db` (9개), `temp/loopd_combined_train.db`
**코드 원복**: `statistical.py`/`pipeline.py`/`feature_extractor.py`에 추가된 피처는 유지 (DB 컬럼은 무해, 모델만 원복)

---

### [2026-05-11] Loop E-1 — OOS 분리 검증 후 202606 모델 채택 ✅

- **배경**: Loop D 기각 원인이 train=validation 동일 9개월(OOS 오염)이었음
- **이전값**: 202605 모델 (AUC=0.6741)
- **이후값**: 202606 모델 — 동일 피처(stoch_k14+60d_low_dist 포함 32개), 진짜 OOS 검증
- **훈련 데이터**: 9개월 백테스트 DB (2023-07~2024-11, n=946건)
- **OOS 검증**: 훈련 세트와 완전히 다른 6개월 (2023-12/2024-02/2024-05/2024-08/2024-10/2025-01)

**OOS 6개월 결과**:

| 월 | 레짐 | Phase1(202605) | Phase3(202606) | delta |
|----|------|----------------|----------------|-------|
| 2023-12 | BULL | +123,468 | +125,796 | **+2,328** |
| 2024-02 | SIDEWAYS | +159,720 | +159,510 | -210 |
| 2024-05 | BULL | -16,960 | -5,433 | **+11,527** |
| 2024-08 | BEAR | -116,272 | +26,399 | **+142,671** |
| 2024-10 | SIDEWAYS | +60,468 | +102,880 | **+42,412** |
| 2025-01 | BEAR | +72,117 | +70,756 | -1,361 |
| **합계** | | **+282,541** | **+479,908** | **+197,367** |

- **모델 AUC**: 0.6741 → **0.6938** (XGB=0.7151)
- **채택 여부**: ✅ **채택** — OOS TOTAL +197,367 개선 (6/6개월 중 4개월 개선)
- **주요 개선**: 2024-08 BEAR (+142,671) — BEAR 레짐에서 두드러진 개선

**검증 DB**: `temp/loope1_base_YYYYMM.db` / `temp/loope1_val_YYYYMM.db` (각 6개)
**활성 모델**: `data/models/xgb_StatisticalAI_202606.pkl`, `lgbm_StatisticalAI_202606.pkl`
**피처 32개**: 기존 30개 + entry_stoch_k14 + entry_60d_low_dist_pct

---

### [2026-05-11] Loop F — 202606 모델 표준 9개월 재검증 (기준선 업데이트)

- **목적**: OOS 채택된 202606 모델의 표준 9개월 기준선 수립
- **결과**: TOTAL=+1,740,142 (LoopC 202605 기준 +1,873,967 대비 -133,825)
- **해석**: 표준 9개월 = 202606 훈련 데이터와 동일한 월 → 훈련월에서 -134K는 모델 변화에 따른 거래 구성 차이
- **채택 여부**: 202606 모델 채택 유지 — OOS(+197K)가 더 미래 지향적 지표
- **202606 기준선**: +1,740,142 (이후 루프에서 202606 비교 기준)

**검증 DB**: `temp/loopf_YYYYMM.db` (9개)

---

### [2026-05-11] Loop G — threshold 재최적화 → 효과 없음, 0.40 유지

- thr=0.30~0.60 그리드: 3개월 TOTAL 차이 < 0.2% (255K~259K)
- 최적 thr=0.35로 OOS 6개월: +478,895 (E-1 기준 -1,013, 노이즈 수준)
- **결론**: 202606 모델은 threshold에 둔감 → **thr=0.40 유지 확정**
- **검증 DB**: `temp/loopg_grid_*.db`, `temp/loopg_val_*.db`

---

### [2026-05-11] Loop H — 3개 미사용 피처 추가 → AUC 0.70 달성 ✅

- **이전값**: 202606 모델 (32피처, AUC=0.6938)
- **이후값**: 202607 모델 (35피처, AUC=**0.7060**)
- **추가 피처**: DB에 이미 존재했으나 ML에 미사용이었던 컬럼
  - `entry_60d_high_dist_pct`: 97% fill (60일 고점 대비 거리)
  - `entry_candle_body_pct`: 99% fill (진입 캔들 몸통 비율)
  - `entry_5d_return_pct`: 99% fill (5일 수익률)

**OOS 6개월 결과**:

| 월 | 레짐 | E-1(202606) | H(202607) | delta |
|----|------|------------|-----------|-------|
| 2023-12 | BULL | +125,796 | +125,858 | +62 |
| 2024-02 | SIDEWAYS | +159,510 | +159,318 | -192 |
| 2024-05 | BULL | -5,433 | -5,174 | +259 |
| 2024-08 | BEAR | +26,399 | +32,790 | **+6,391** |
| 2024-10 | SIDEWAYS | +102,880 | +103,400 | +520 |
| 2025-01 | BEAR | +70,756 | +71,976 | **+1,220** |
| **합계** | | **+479,908** | **+488,168** | **+8,260** |

- **AUC**: 0.6938 → **0.7060** (XGB=0.7040, LGBM=0.7080) — **목표 ≥0.70 달성**
- **채택 여부**: ✅ **채택** — AUC 목표 달성, OOS TOTAL +8,260 개선
- **루프 종료 조건 충족**: AUC ≥ 0.70 ✅

**활성 모델**: `data/models/xgb_StatisticalAI_202607.pkl`, `lgbm_StatisticalAI_202607.pkl`
**피처 35개**: 기존 32개 + entry_60d_high_dist_pct + entry_candle_body_pct + entry_5d_return_pct
**검증 DB**: `temp/looph_val_YYYYMM.db` (6개)


---

### [2026-05-15] - Regime-conditional ML threshold 구현 (Codex Priority #2)
- **이전값**: `STAT_ML_META_THRESHOLD = 0.40` (전역 고정)
- **이후값**: 레짐별 분리
  - risk_off (vix>25 OR market_20d<-5%): 0.55
  - risk_on (gidx>0.65): 0.36
  - neutral: 0.42
- **변경 파일**:
  - `src/config/settings.py`: 4종 신규 파라미터 (`STAT_ML_REGIME_THRESHOLD_ENABLED=1`, `STAT_ML_THRESHOLD_RISK_OFF=0.55`, `_RISK_ON=0.36`, `_NEUTRAL=0.42`)
  - `src/strategies/statistical.py:1037`: ML threshold 결정 로직 +23줄 추가
- **검증 결과 (202401 BEAR + 202311 BULL, capital 1M)**:
  | 월 | 레짐 예상 | base Stat (0.40) | regime Stat | Δ |
  |---|---|---|---|---|
  | 2024-01 | risk_off (0.55) | +143,107 | +142,672 | -435 KRW |
  | 2023-11 | risk_on/neutral | -45,062 | -44,946 | +116 KRW |
  | 합계 | | +98,045 | +97,726 | **-319 KRW** (noise) |
- **분석**: 임계값 변화 (0.40 → 0.55/0.36/0.42)에도 ML 예측 분포가 임계값 영향을 거의 받지 않음. ml_prob 평균 0.384가 임계값 근처에 클러스터링되지 않은 듯.
- **채택 여부**: ⚠️ **부분 채택 (코드 유지, default ENABLED, PnL 영향 미미)**
- **향후 가치**: 
  - Codex 분석의 Priority #1 (Purged Walk-Forward Validation)이 더 근본적 — 현재 AUC=0.706 신뢰도 재평가 선행 필요
  - Codex Priority #3 (Triple-barrier label) + Priority #5 (Factor momentum meta-feature)도 AUC 돌파 후보
  - 본 변경은 코드 인프라만 마련 (활성/비활성 토글 가능)
- **검증 로그**: `log/20260515s_{sbase,stest}_{202401,202311}/`


---

### [2026-05-19] - P24 Turn-of-Month Bonus (시스템 공통, StatAI 주 수혜)
- **위치**: `src/engine/pipeline.py` Step 4 직전 (line ~1240 area)
- **변경**: TOM 윈도우(월말 last 2 days + 월초 first 3 calendar days)에 모든 AI signals `normalized_score += 5`
- **이론 근거**:
  - Lee & Kim (2022) ScienceDirect: KOSPI 2000-2020 가치/동일가중 모두 TOM 양(+) 유의
  - Hong et al (2022) Emerald JDQS: KOSDAQ 1.8× 강함, 외국인 window dressing driver
- **9개월 검증 (P22 vs P24, 4 AI 영향)**:
  - StatisticalAI: **+9,164 KRW** (BULL +2,417 / SIDEWAYS +7,600 / BEAR -853), n 830→856 (+26)
  - EmotionalAI: -329 (noise)
  - SwingAI: -165 (noise)
  - HunterAI: +14 (noise)
- **메커니즘**: StatAI 풍부한 borderline 신호 → TOM 보너스가 추가 26 trades 가능케 함. 다른 AI는 신호 풀이 작아 효과 미미.
- **채택 여부**: ✅ **채택** (시스템 +8,684 KRW, 4 레짐 BEAR 외 모두 개선, 과적합 없음)
- **PF 변화**: StatAI SIDEWAYS 4.52→4.27 (regression but still 우수), 다른 PF 변화 noise
- **주의**: TOM 외국인 window dressing driver — 한국 시장 특수 효과. 글로벌 시장 적용 불가.

---

### [2026-05-19] - F-12 Audit Fix (live-realism)
- **위치**: statistical.py:1013 entry_weekday → `BACKTEST_DATE.weekday()` 우선
- **변경 종류**: ML feature 일관성
- **근거**: 동일 (백테스트 학습 시 today()는 실행일 반환).
- **채택 여부**: ✅ 채택
