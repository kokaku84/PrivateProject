# 06. SwingAI 개선 개발 계획

**작성일**: 2026-04-23
**근거 문서**: `Research/SwingAI_Merged_Analysis_20260423.md`
**현재 상태**: SwingAI ML_AI_ENABLED=False (Gate 6 실패로 비활성). 베이스 전략만 가동 중, WR 29.4% / avg PnL -0.64%.
**목표**: WR ≥ 45%, avg PnL > +0.3%, Walk-Forward +EV 윈도우 ≥ 67% (8/12)
**기간**: 6~7주 (Phase 1~4)

---

## 0. 계획 개요

종합 분석에서 식별된 **4대 근본 원인**을 순차 해결한다:

1. 롱 진입 신호의 예측력 부재 (entry_rule_score ↔ pnl Spearman = -0.057)
2. Sweet Spot(6~10일 hold) 도달 전 강제 청산 (TIME_STOP/MA10_BREAKDOWN)
3. 한국장 평균회귀 특성 ↔ 추세추종 지연지표 불일치
4. ML 파이프라인 누수 의심 (IS AUC 0.945 vs OOS EV -1.49%)

**측정 인프라(MFE/MAE/exit_trigger)** 는 모든 개선의 전제이므로 P0로 선행.

---

## Phase 1: 측정 인프라 + 진입 신호 재설계 (Week 1~2, 약 45h)

### Step 1-A: 측정 인프라 구축 (15~20h)

**산출물**: `src/engine/mfe_mae_tracker.py` (신규), DB 스키마 확장

- [ ] **1-A-1** `exit_trigger` ENUM 표준화
  - 허용 값: `HARD_SL / TRAIL_SL / PROFIT_TARGET / TIME_STOP / MA10_BREAK / CRISIS_SL / INVERSE_EOD / MIN_HOLD_RELEASE / MANUAL`
  - `src/engine/execution_simulator.py`에 enum validation 추가
  - DB 스키마 migration: `trade_pairs.exit_trigger NOT NULL CHECK (exit_trigger IN (...))`

- [ ] **1-A-2** 일봉 기반 MFE/MAE 계산기
  - Function: `compute_mfe_mae(entry_price, entry_date, exit_date, ticker, cache) -> (mfe_pct, mae_pct)`
  - 보유 구간의 `high.max()` / `low.min()` 기반으로 계산 (틱 데이터 불요)
  - `execution_simulator.py._record_exit()`에서 즉시 호출

- [ ] **1-A-3** 과거 데이터 백필 배치
  - `temp/backfill_mfe_mae.py` 작성
  - `ml_merged_trade_pairs.db`의 1,877건에 대해 MFE/MAE 재계산
  - 완료 후 `temp/swing_trades.csv` 재생성

- [ ] **1-A-4** 검증
  - 백필 결과로 MFE ≥ 3% 중 최종 손실 거래 수 계산 → 트레일링 스탑 최적값 탐색 기반 확보

**완료 기준**: 신규 거래 전부 MFE/MAE/exit_trigger 채워짐, 과거 백필 완료.

### Step 1-B: 진입 신호 whitelist/blacklist 도입 (20~25h)

**산출물**: `src/strategies/swing.py` 개편

- [ ] **1-B-1** 검증된 GOOD segment 3종 추출 (AND 게이트)
  - `vol_ratio > 2.0` (WR 50%)
  - `rsi14 > 60` (WR 38.2%)
  - `vix_proxy > 25` (WR 37.7%)
  - **최소 2개 동시 만족** 시에만 진입 (3/3 만족 시 confidence +20%)

- [ ] **1-B-2** 확실한 BAD segment 하드 차단
  - `consec_down ≥ 3` → 진입 차단 (Claude 분석 WR 13.6%)
  - `rsi14 ∈ [30, 50]` → 진입 차단 (WR 11~15%)
  - `vol_ratio < 1.0` AND `vix_proxy < 18` AND `gidx < 0.85` → 진입 차단 (최악 조합)

- [ ] **1-B-3** entry_rule_score 사용 중단
  - 로깅용으로만 유지 (하위 호환), 의사결정에서 제외
  - 새 `entry_gate_decision` 필드 추가 (BLOCKED_RULE / ACCEPTED_WHITELIST / ACCEPTED_OVERRIDE 등)

- [ ] **1-B-4** 단위 테스트
  - `tests/test_swing_entry_gate.py` 신규
  - 각 GOOD/BAD segment 조합 테스트 케이스 10+

**완료 기준**: Whitelist만 통과한 신규 백테스트에서 WR ≥ 42% (목표 45%의 -3%p 허용)

---

## Phase 2: 청산 로직 개편 (Week 3, 약 15h)

### Step 2-A: MIN_HOLD_DAYS 도입 (10~15h)

**산출물**: `src/strategies/swing.py` + `src/engine/execution_simulator.py`

- [ ] **2-A-1** 설정값 추가
  - `settings.SWING_MIN_HOLD_DAYS = 4`
  - `settings.SWING_SWEET_SPOT_START = 6`

- [ ] **2-A-2** 청산 규칙 3단계
  - **Day 1~3 (보호 구간)**: HARD_SL(-5%) 및 CRISIS_SL만 발동. MA10_BREAKDOWN, TIME_STOP 비활성
  - **Day 4~5 (전이 구간)**: MA10_BREAKDOWN 활성. TIME_STOP은 **수익 ≥ +2%일 때만** 익절로 사용
  - **Day 6~10 (Sweet Spot)**: 정상 로직 (MA10_BREAK, 트레일링 스탑, PROFIT_TARGET 모두 활성)
  - **Day >10**: 트레일링 스탑만

- [ ] **2-A-3** 테스트
  - `tests/test_swing_min_hold.py` — Day 1~3에 MA10_BREAKDOWN 발동되지 않는지 검증

**완료 기준**: 평균 hold_days 2.93일 → 4.5일 이상으로 증가, 1~3일 거래 비중 61% → 30% 이하

### Step 2-B: CRISIS_SL 방향성 분기 (5h, Phase 2와 병행)

- [ ] **2-B-1** `Position.stance` 확인 분기
  - `LONG`: 기존 CRISIS_SL 유지 (현재 avg +0.58%로 이익 기여)
  - `INVERSE / SHORT`: CRISIS_SL 무시, 트레일링 스탑만 (하락장 이익 극대화)

---

## Phase 3: ML 파이프라인 누수 제거 및 재학습 (Week 4~5, 약 30h)

### Step 3-A: 피처 감사 및 PiT 아키텍처 강제 (10~15h)

**산출물**: `src/ml/feature_extractor.py` + audit report

- [ ] **3-A-1** 32개 피처 시점 감사
  - 각 피처에 대해 "의사결정 시점에 알 수 있는 값인가?" 확인
  - 당일 확정치 의존 피처(`vol_ratio`, `atr_pct` 등) 식별 → 전일 기준(`shift(1)`) 변환

- [ ] **3-A-2** 피처 생성 파이프라인 재작성
  - 백테스트: EOD close 사용 (현재 안전)
  - 라이브: `_snapshot_today.py`가 EOD 스냅샷을 사용함을 재확인
  - 라이브 경로(`main_trading_engine.py`)에서 장중 실행 시나리오 검증

- [ ] **3-A-3** Audit report
  - `docs/ml_feature_pit_audit_20260423.md` 작성
  - 각 피처별 (이름 / 시점 / PiT 안전 여부 / 수정 사항) 표

### Step 3-B: Purged K-Fold + Embargo (8~12h)

**산출물**: `src/ml/validation_gates.py` 개편

- [ ] **3-B-1** Purged K-Fold 구현
  - 기존 CPCV 위에 **embargo = 5 trading days** 추가
  - `sklearn.model_selection`의 `TimeSeriesSplit` 기반 커스텀 클래스

- [ ] **3-B-2** Threshold shrinkage 페널티
  - `threshold_optimization`에서 N < 50 샘플 threshold는 제외
  - Bayesian shrinkage: `EV_adj = EV * sqrt(N / 100)` clip to [0,1]

- [ ] **3-B-3** SMOTE / 오버샘플링 감사
  - 현재 `ml_trainer.py`에서 SMOTE 사용 여부 확인
  - 사용 중이면 Train split 이후로 이동 (`Pipeline`의 `ImbPipeline`로 변환)

### Step 3-C: 재학습 + Gate 1~6 재평가 (8~10h)

- [ ] **3-C-1** 전 4개 AI 재학습
  - `temp/retrain_per_ai_phase2.py` 실행 (새 PiT 피처 + Purged CV)
  - 모델 파일: `data/models/xgb_*_202605.pkl`

- [ ] **3-C-2** **핵심 검증**: AUC가 0.60~0.70 밴드로 떨어지는지 확인
  - 이전 0.945 → 예상 0.60~0.70 (정상 범위)
  - **떨어지지 않으면 누수 추가 존재** → 재감사

- [ ] **3-C-3** Walk-Forward 12 윈도우 + Gate 1~6
  - `py -m src.ml.walk_forward --ai all`
  - `py -m src.ml.validation_gates`
  - 목표: SwingAI Gate 6 +EV 윈도우 ≥ 8/12

- [ ] **3-C-4** ML_AI_ENABLED 재활성화 여부 결정
  - Gate 6 통과 시 `settings.ML_AI_ENABLED["SwingAI"] = True`
  - 통과 못하면 Phase 4로

---

## Phase 4: 레짐 필터 + 동적 청산 (Week 6, 약 25h)

### Step 4-A: Regime-Switch Gate (15~20h)

**산출물**: `src/core/regime_detector.py` (신규)

- [ ] **4-A-1** 3-regime 분류기
  - Inputs: `(vix_proxy, global_index, kospi200_atr_14)`
  - 클래스: `CALM_BEAR (vix<18 AND gidx<0.85)`, `VOLATILE_BEAR (vix>=22 AND gidx<0.85)`, `NEUTRAL_BULL (gidx>=0.85)`

- [ ] **4-A-2** SwingAI에 적용
  - `CALM_BEAR`: quota 50% 감소, min_score +10 boost
  - `VOLATILE_BEAR`: 정상 quota
  - `NEUTRAL_BULL`: quota +20%, threshold -5

- [ ] **4-A-3** 테스트 및 백테스트
  - 과거 regime 분포 확인 (2025년 CALM_BEAR 비중 높을 것)
  - 재백테스트로 regime 필터 전후 비교

### Step 4-B: ATR 기반 동적 청산 (10~15h)

**산출물**: `src/engine/dynamic_exit.py` (신규)

- [ ] **4-B-1** 동적 스탑 계산
  - `stop_loss = entry - 1.5 * ATR_14`
  - `take_profit = entry + 3.0 * ATR_14`
  - MFE/MAE 인프라(Phase 1) 활용해 k값 grid search

- [ ] **4-B-2** 트레일링 스탑
  - MFE >= 2*ATR 도달 시 손절선 break-even으로 이동 (샹들리에 엑시트)

- [ ] **4-B-3** 백테스트 및 파라미터 튜닝
  - 재백테스트 후 MFE/MAE 분포 기반으로 k 조정

---

## Phase 5: 최종 검증 및 배포 판정 (Week 7, 약 10h)

- [ ] **5-1** 전구간 Walk-Forward 12 윈도우 재실행
- [ ] **5-2** Gate 1~6 재평가
- [ ] **5-3** 30일 Paper Trading (Phase 5 Step 4 연계)
- [ ] **5-4** 배포 판정
  - **PASS** (WR ≥ 45%, Gate 6 ≥ 8/12): 프로덕션 배포 + SwingAI ML_AI_ENABLED=True
  - **FAIL**: 전략 폐기 결정. 대안 프레임워크(평균회귀 주축 or 외부 숏 모듈) 실험 착수

---

## 진행 추적 체크포인트

| Week | Milestone | 성공 지표 |
|---|---|---|
| 1 | MFE/MAE 인프라 완료 | 신규 거래 전부 필드 채워짐 |
| 2 | 진입 Whitelist 적용 | 재백테스트 WR ≥ 42% |
| 3 | MIN_HOLD 4일 적용 | 평균 hold 4.5일+, 1~3일 비중 < 30% |
| 5 | ML 누수 제거 + 재학습 | AUC 0.60~0.70 밴드, Gate 6 ≥ 6/12 |
| 6 | Regime + ATR 적용 | 재백테스트 WR ≥ 45%, avg PnL > 0 |
| 7 | 최종 검증 | Gate 6 ≥ 8/12 OR 폐기 판정 |

---

## 리스크 및 우발 계획

### R1: Phase 1 Whitelist 적용 후에도 WR < 40%
- **원인**: 검증된 GOOD segment(vol_ratio>2, RSI>60 등) 조건이 너무 드물어 거래 수 급감, 통계적 유의성 상실
- **대응**: AND 게이트 완화 → OR 게이트 + 점수 합산 방식으로 전환

### R2: Phase 3 재학습 후 AUC가 여전히 0.9+
- **원인**: 누수가 더 깊은 층에 존재 (label generation 자체, 또는 과거 데이터에 의존한 sector aggregation 등)
- **대응**: 피처 하나씩 제거하며 bisection 방식으로 누수 피처 식별

### R3: Phase 4 Regime 필터 적용 시 거래 수 과도 감소
- **원인**: 2025년 CALM_BEAR regime이 압도적 → 대부분 거래 차단
- **대응**: regime별 quota 조정을 grid search로 최적화

### R4: 전체 Phase 완료 후에도 목표 미달
- **결정 기준**: WR < 40% AND Gate 6 < 6/12 지속 시 **SwingAI 전략 폐기**
- **대안**:
  1. 평균회귀 기반 완전 신규 전략으로 교체 (RSI/BB 과매도 반등)
  2. SwingAI 슬롯을 다른 AI에 재분배 (HunterAI or StatisticalAI)

---

## 의존성 및 전제

- **선행 조건**: Phase 5 Step 4(30일 Paper Trading) 완료 또는 병행 (plans/05 참조)
- **관련 파일**:
  - `src/strategies/swing.py`
  - `src/engine/execution_simulator.py`
  - `src/ml/feature_extractor.py`
  - `src/ml/validation_gates.py`
  - `src/ml/walk_forward.py`
  - `src/config/settings.py`
- **데이터 소스**: `ml_merged_trade_pairs.db`, `data/cache/weekly/*`, pykrx
- **테스트**: `tests/test_swing_*.py` (신규 예상 4~6개 파일)

---

## 참고 문서

- `Research/SwingAI_Merged_Analysis_20260423.md` — 종합 분석 (본 계획의 근거)
- `Research/GPT-deep-research-report.md` — GPT 외부 분석
- `Research/GEMINI-deep-research-report.md` — Gemini 외부 분석
- `plans/05_ml_phase5_validation_plan.md` — 상위 ML Phase 5 계획
- `plans/04_ml_redesign_2026_spring.md` — 상위 ML 재설계 계획
- `temp/swing_analysis_output.txt` — Claude 자체 8축 진단 출력
