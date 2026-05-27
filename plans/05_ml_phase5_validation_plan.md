# ML Phase 5 — 검증 및 배포 준비 계획

작성: 2026-04-23
기준 플랜: 01(ML통합v2), 02(A/B분석), 03(DART), 04(2026봄재설계)
전제: 4개 AI per-AI 모델 재훈련 완료 (2026-04-23), 4개년 배치 8,800건 구축 완료

---

## 1. 현재 상태 종합

### 1-1. 완료 항목 (Phase 0 ~ Phase 4)

| 단계 | 플랜 | 완료도 | 주요 산출물 |
|------|------|--------|-------------|
| Phase 0 (전처리) | 01 | ✅ 100% | 슬리피지 15/25 bps, DB 스키마 27개 entry 컬럼 |
| Phase 1 (데이터 수집) | 01, 03, 04 | ✅ 100% | 8,800건 (2023~2026), DART ROE/ROA/OPM 100%, D/E 89.9% |
| Phase 2 (피처) | 01, 02, 03 | ✅ 100% | 38개 피처, DART 6개 통합, Triple-barrier 레이블 |
| Phase 3 (모델 훈련) | 01, 02, 04 | ✅ 100% | per-AI 4모델 재훈련, 공유 앙상블 (XGB+LGBM+LR) |
| Phase 4 (전략 통합) | 01 | ✅ 100% | 4개 AI `ML_AI_ENABLED` 플래그로 on/off |
| Phase 5 (검증/모니터링) | 01, 02, 04 | 🟡 60% | **본 문서의 대상** |

### 1-2. 현재 모델 성능 스냅샷

#### per-AI 모델 (`data/models/`, 2026-04-23 재훈련)

| AI | 학습/검증 | XGB AUC | LGBM AUC | 앙상블 AUC | alpha |
|----|-----------|---------|----------|-----------|-------|
| StatisticalAI | 3493 / 874 | 0.7867 | 0.7933 | **0.7900** | 0.30 |
| SwingAI | 1501 / 376 | 0.7561 | 0.7557 | **0.7559** | 0.30 |
| HunterAI | 1752 / 439 | 0.6435 | 0.6456 | **0.6445** | 0.30 |
| EmotionalAI | 292 / 73 | 0.7013 | 0.7327 | **0.7170** | 0.35 |

#### 공유 앙상블 (`data/ml/model_*.pkl`, Phase 2 CPCV 결과)

- **OOF AUC**: 0.7161 · **IC**: 0.3739 · **DSR**: 50.5 · **PBO**: 0.0
- **Gate 1-4 전부 통과** ✅
- **OOS Paper Trading (2026-03-10~04-22, 31일)**: WR 54.7%→61.8%, 수익률 +72.9%→+88.5%

---

## 2. 누락 및 보완 필요 항목

### [P0] 🔴 새 per-AI 모델 A/B 테스트 미실행

- **현재 상태**: `data/models/ab_test_20260415.json`은 4월 15일자 **구버전 모델** 기반
- **문제점**:
  - 오늘 4년치 데이터로 전면 재훈련한 모델은 검증 없이 프로덕션 상태
  - HunterAI/EmotionalAI는 과거 A/B 테스트에 포함조차 안 됨
- **영향도**: **매우 높음** — 재훈련 모델이 이전보다 나쁠 가능성 배제 불가

### [P0] 🔴 Walk-Forward 12 Windows 미달

- **현재 상태**: `walk_forward_20260415.json`은 5 windows, 4월 15일자 구버전
- **플랜 04 목표**: 12+ windows (Numerai-style era-stratified CV)
- **문제점**: 5 windows는 시간적 변동성에 취약 → 단일 기간 편향 가능성

### [P0] 🔴 per-AI 모델 Gate 검증 누락

- **현재 상태**: `cpcv_results.json`은 **공유 앙상블(data/ml/model_*.pkl)** 기준 4/4 Gate 통과
- **누락**: per-AI 모델(data/models/)에 대한 Gate 1-6 검증 없음
- **누락 파일**: `src/ml/validation_gates.py` (Plan 04 Phase 3.1 정의)

### [P1] 🟡 30일 Paper Trading 검증 (per-AI 모델)

- **현재 상태**: OOS 31일 검증은 **공유 모델** 기준만 완료
- **누락**: per-AI 모델 기반 paper trading 미실행
- **누락 파일**: `src/execution/paper_trader.py` (Plan 04 Phase 3.2 정의)

### [P1] 🟡 Production Deployment 자동화 미이행

- **누락 항목** (Plan 04 Phase 3.3):
  - **Feature drift 자동 모니터링**: `drift_monitor.py`는 구현됐으나 크론 미등록
  - **Kill Switch 자동 트리거**: Sharpe<0.30 5일 연속 → `ML_AI_ENABLED=False` 자동 전환 로직 없음
  - **월별 자동 재훈련**: `retrain_monthly.py` 구현됐으나 크론 미등록
  - **라이브 모니터링 대시보드**: 없음 (텔레그램 알림으로 대체 가능)

### [P2] 🟡 기존 레거시 파일 정리

- **잔존**: `src/engine/ml_signal_filter.py` — 오늘 pipeline.py에서 호출 제거했지만 파일은 남음
- **잔존**: `temp/batch_2023.db` (v1) — v2 완성본 있으므로 삭제 가능
- **권장**: 삭제 또는 `__deprecated__` 주석 추가

### [P2] 🟢 DART 연간 캐시 자동 갱신 미구현

- **누락 위치**: `fundamental_cache._load_annual_cache()`
- **플랜 03 Phase 5 요구사항**: 매년 4월 1일 이후 자동 갱신 (새 사업보고서 발표)
- **영향도**: 낮음 (1년에 1회, 수동 실행 가능)

---

## 3. 실행 로드맵 (Step by Step)

### Step 1: 모델 백업 및 새 A/B 테스트 (즉시 실행) 🔴 최우선

**목적**: 재훈련한 모델의 실제 성능 검증

```bash
# 1-1. 모델 백업 (롤백 대비)
cp -r data/models data/models_backup_20260423
git add data/models/ && git commit -m "feat(ml): per-AI 모델 재훈련 — 4개년 통합 데이터 기반"

# 1-2. A/B 테스트 (4개 AI 전부)
py src/ml/ab_test.py --all \
  --start 2023-01-01 --end 2026-04-22 \
  --db-path temp/ml_merged_trade_pairs.db
```

**결과물**: `data/models/ab_test_20260423.json`
**성공 기준**:
- 모든 AI에서 ML-High Sharpe > Baseline Sharpe
- ML-High OOS Profit Factor ≥ 1.2
- 개선 폭 ≥ +10%p (승률 기준)

**실패 시 롤백**:
```bash
rm -rf data/models && mv data/models_backup_20260423 data/models
# 또는 settings.ML_AI_ENABLED = {all: False}
```

---

### Step 2: Walk-Forward 12 Windows 재실행 (2시간) 🔴

**목적**: 플랜 04 Gate 1, Gate 6 검증

```bash
# 2-1. 기존 walk_forward.py 확장 (5 → 12 windows)
# 4개년 데이터 기간: 2023-01 ~ 2026-04 (약 40개월)
# 각 window = train 28개월 + test 1개월, 1개월씩 슬라이드 → 12 windows

py src/ml/walk_forward.py --ai StatisticalAI --windows 12 --db-path temp/ml_merged_trade_pairs.db
py src/ml/walk_forward.py --ai SwingAI      --windows 12 --db-path temp/ml_merged_trade_pairs.db
py src/ml/walk_forward.py --ai HunterAI     --windows 12 --db-path temp/ml_merged_trade_pairs.db
py src/ml/walk_forward.py --ai EmotionalAI  --windows 12 --db-path temp/ml_merged_trade_pairs.db
```

**결과물**: `data/models/walk_forward_20260423.json`
**Gate 1 성공 기준**: ≥8/12 windows에서 AUC ≥ 0.70
**Gate 6 성공 기준**: Sharpe std < 0.20, positive windows ≥ 11/12

---

### Step 3: validation_gates.py 신규 구현 (1시간) 🔴

**목적**: Plan 04 Phase 3.1의 Gate 1-6 자동 체크 시스템

**파일**: `src/ml/validation_gates.py` (신규)

```python
class ValidationGates:
    """
    Gate 1: AUC ≥ 0.70 (≥8/12 folds)
    Gate 2: IC ≥ 0.05 (mean across folds)
    Gate 3: DSR ≥ 0.50
    Gate 4: PBO ≤ 50%
    Gate 5: max feature importance < 0.60 (SHAP 기반)
    Gate 6: Walk-Forward Sharpe std < 0.20, positive windows ≥ 11/12
    """
    def check_all_gates(self, ai_name: str) -> dict:
        # per-AI 모델에 대해 각 Gate 검사
        # 입력: ab_test 결과, walk_forward 결과, 모델 pkl
        # 출력: {"gate1": True, "gate2": True, ..., "passed": 6}
```

**실행**:
```bash
py src/ml/validation_gates.py --all
# 출력: data/models/gates_report_20260423.json
```

**결정 로직**:
- 6/6 통과: 프로덕션 배포 가능
- 5/6 통과: 경고 리포트, 수동 결정
- ≤4/6 통과: 해당 AI `ML_AI_ENABLED=False` 권고

---

### Step 4: 30일 Paper Trading (per-AI 모델 기반) 🟡

**목적**: 실제 시뮬레이션 환경에서의 ML 효과 측정

```bash
# 4-1. ML_AI_ENABLED=True 상태로 30일 재실행
# 최근 30 거래일 (2026-03-12 ~ 2026-04-22)
py _batch_backtest.py 2026-03-12 2026-04-22 \
  --skip-weekends \
  --db-path temp/paper_trading_ml_on.db

# 4-2. ML_AI_ENABLED=False (baseline) 비교용
# settings.py 수정 후
py _batch_backtest.py 2026-03-12 2026-04-22 \
  --skip-weekends \
  --db-path temp/paper_trading_ml_off.db
```

**성공 기준** (Plan 04 Phase 3.2):
- 누적수익 > 1.5%
- Sharpe > 1.0
- MDD < 10%
- WR > 55%

**실패 시**:
- 해당 AI만 `ML_AI_ENABLED=False` (나머지는 유지)
- 실패 원인 분석 (예: 샘플 부족, 과적합, feature drift)

---

### Step 5: 레거시 파일 정리 (15분) 🟡

```bash
# 5-1. ml_signal_filter.py 제거 (pipeline에서 사용 안 함)
rm src/engine/ml_signal_filter.py

# 5-2. 구 배치 DB 정리
rm temp/batch_2023.db  # v2 완성됨
# temp/ml_training_v1.db는 유지 (ml_data 형식 참조용)

# 5-3. 구 A/B/Walk-Forward 결과 아카이브
mkdir -p data/models/archive_20260415
mv data/models/ab_test_20260415.json data/models/archive_20260415/
mv data/models/walk_forward_20260415.json data/models/archive_20260415/
mv data/models/retrain_log_20260415.json data/models/archive_20260415/
mv data/models/retrain_log_20260419.json data/models/archive_20260415/
```

---

### Step 6: 자동 모니터링 인프라 구축 (2-3시간) 🟡

#### 6-1. Kill Switch 자동 트리거 (신규)

**파일**: `src/ml/kill_switch.py` (신규)

```python
def check_and_trigger_kill_switch():
    """
    7일 rolling Sharpe 체크 → <0.30 시 해당 AI ML 자동 비활성화
    settings.py의 ML_AI_ENABLED dict를 수정 (권장: JSON 설정 파일로 분리)
    """
```

**크론 등록**:
```python
CronCreate(
    cron="0 16 * * 1-5",  # 평일 장 마감 후 (16:00 KST)
    recurring=True,
    prompt="Kill Switch 체크: py src/ml/kill_switch.py"
)
```

#### 6-2. Feature Drift 모니터링 크론

```python
CronCreate(
    cron="0 17 * * 1-5",  # 평일 장 마감 후
    recurring=True,
    prompt="Drift 모니터: py src/ml/drift_monitor.py --alert"
)
```

#### 6-3. 월별 자동 재훈련

```python
CronCreate(
    cron="0 9 1 * *",  # 매월 1일 09:00
    recurring=True,
    prompt="월별 재훈련: py src/ml/retrain_monthly.py --all --months 12"
)
```

---

### Step 7: DART 연간 캐시 자동 갱신 (30분) 🟢

**파일 수정**: `src/data/fundamental_cache.py`

```python
def _load_annual_cache(year: int) -> dict:
    cache_path = Path(f"data/cache/fundamental/annual_{year}.json")
    current_year = datetime.date.today().year
    current_month = datetime.date.today().month

    # 4월 1일 이후 + 작년 보고서 연도 + 캐시 < 현재 년도-1
    # → 새 보고서 발표됐을 가능성 → 재수집
    if (current_month >= 4
            and year == current_year - 1
            and cache_path.exists()
            and _cache_year(cache_path) < current_year):
        return _fetch_dart(year)

    # 기존 로직
    if cache_path.exists():
        return json.load(open(cache_path))
    return _fetch_dart(year)
```

**효과**: 매년 4월 1일 이후 처음 실행 시 자동으로 최신 DART 보고서 수집

---

### Step 8: (선택) 모니터링 대시보드 🟢

**우선순위 낮음** — 현재 텔레그램 알림으로 충분

**옵션**:
- Streamlit 간단 대시보드 (하루 작업)
- Grafana + InfluxDB (인프라 구축 2-3일)
- 텔레그램 일일 리포트 강화 (기존 확장, 반일)

**권장**: 텔레그램 일일 리포트 강화 방식

---

## 4. 타임라인

```
[2026-04-23 오늘]
  ▶ Step 1: 모델 백업 + A/B 테스트 (1시간)
  ▶ Step 2: 12 Windows Walk-Forward (2시간)

[04-24]
  ▶ Step 3: validation_gates.py 구현 (1시간)
  ▶ 6/6 Gate 전부 통과 여부 확인

[04-24 ~ 04-25]
  ▶ Step 4: 30일 Paper Trading (per-AI 모델, 하루 소요)

[04-25]
  ▶ Step 5: 레거시 파일 정리 (15분)

[04-26 ~ 04-28]
  ▶ Step 6: 자동 모니터링 인프라 (2-3시간)
  ▶ Step 7: DART 자동 갱신 (30분)

[04-28 ~ 05-05] (선택)
  ▶ Step 8: 모니터링 대시보드 or 텔레그램 리포트 강화
```

---

## 5. 성공 기준 매트릭스

| 지표 | 현재 | 목표 | Gate |
|------|------|------|------|
| per-AI A/B 테스트 | ❌ | 4/4 AI 개선 확인 | Step 1 |
| Walk-Forward Windows | 5 (구버전) | 12+ (신버전) | Step 2 |
| per-AI AUC (OOS) | 미측정 | ≥0.60 | Gate 1 |
| per-AI IC | 미측정 | ≥0.05 | Gate 2 |
| per-AI DSR | 미측정 | ≥0.50 | Gate 3 |
| per-AI PBO | 미측정 | ≤50% | Gate 4 |
| Feature Exposure | 공유모델 31.3% 통과 | <60% | Gate 5 |
| Walk-Forward Stability | 공유모델 7/7 통과 | std<0.20 | Gate 6 |
| Paper Trading 30일 수익 | 공유모델 +88.5% | per-AI도 >+1.5% | Step 4 |
| Paper Trading Sharpe | 10.33 (공유) | per-AI도 >1.0 | Step 4 |
| 자동 Kill Switch | ❌ | 구현 완료 | Step 6 |
| 자동 재훈련 | 스크립트만 존재 | 크론 등록 | Step 6 |

---

## 6. 리스크 및 대응

| 리스크 | 가능성 | 대응 |
|--------|--------|------|
| **재훈련 모델이 이전보다 나쁨** | 중 | Step 1 A/B 테스트 → 실패 시 `data/models_backup_20260423`에서 복원 |
| **HunterAI AUC 0.64 낮음** | 높음 | rule-based 이미 강함 → 4/4 필터 통과 신호에만 ML 적용 (현재 raw≥70 조건). Gate 미달 시 `ML_AI_ENABLED["HunterAI"]=False` |
| **EmotionalAI 292건 과적합** | 높음 | CV 0.84 vs test 0.72 괴리 → Step 2 Walk-Forward에서 windows 성능 불안정 확인 필요 |
| **Paper Trading Sharpe 낮음** | 중 | 기간 연장 (30→60일) 또는 alpha 조정 (0.30→0.40) |
| **12 Windows 중 positive 부족** | 중 | 시장 레짐 영향 (2023 큰 손실 구간) — era-stratified 가중치 추가 검토 |
| **월별 재훈련 AUC 악화** | 중 | `retrain_monthly.py`에 기존 로직 이미 존재 (AUC 개선 시에만 교체) |

---

## 7. 파일 변경 요약

| 우선순위 | 파일 | 상태 | 작업 |
|---------|------|------|------|
| P0 | `data/models/` | 재훈련 완료 | 백업 필요 (git commit) |
| P0 | `src/ml/ab_test.py` | 구현됨 | 4개 AI 전부 재실행 |
| P0 | `src/ml/walk_forward.py` | 구현됨 | 5 → 12 windows 확장 필요 |
| P0 | `src/ml/validation_gates.py` | **없음** | 신규 구현 필요 |
| P1 | `src/execution/paper_trader.py` | **없음** | 신규 구현 (또는 기존 `_batch_backtest.py` 재사용) |
| P1 | `src/ml/kill_switch.py` | **없음** | 신규 구현 필요 |
| P2 | `src/engine/ml_signal_filter.py` | 레거시 | 제거 권장 |
| P2 | `src/data/fundamental_cache.py` | 부분 | 자동 갱신 로직 추가 |
| P2 | `temp/batch_2023.db` | 레거시 v1 | 삭제 권장 |

---

## 8. 성공 시 최종 상태 (Week 4 후)

```
[per-AI 모델 프로덕션 가동 중]
  StatisticalAI AUC=0.79  ML_ENABLED=True   6/6 Gate 통과
  SwingAI       AUC=0.76  ML_ENABLED=True   6/6 Gate 통과
  HunterAI      AUC=0.64  ML_ENABLED=?      Gate 결과에 따라 결정
  EmotionalAI   AUC=0.72  ML_ENABLED=?      Gate 결과에 따라 결정

[자동 인프라 가동 중]
  매일 16:00 Kill Switch 체크 (Sharpe <0.30 5일 연속 → 자동 비활성)
  매일 17:00 Feature Drift 모니터 (KS test 이탈 시 텔레그램 알림)
  매월 1일 09:00 자동 재훈련 (AUC 개선 시에만 모델 교체)
  매년 4월 1일 DART 연간 캐시 자동 갱신

[검증 완료]
  A/B 테스트: 4개 AI 전부 개선 확인 ✅
  12 Windows Walk-Forward: ≥11/12 positive ✅
  30일 Paper Trading: 수익 +N%, Sharpe >1.0 ✅
  6/6 Gate 통과 ✅
```

---

## 참고: 이전 플랜과의 관계

- **Plan 01 (v2)**: Phase 5-A/B/C 기본 스펙 → 본 문서가 실행 계획으로 구체화
- **Plan 02**: A/B 분석 완료 → 본 문서는 **새 모델 기반 재실행**
- **Plan 03**: DART 통합 완료 → Phase 5 (DART 자동 갱신) 본 문서 Step 7에 포함
- **Plan 04**: 2026 Spring Redesign Phase 3 (Validation) → 본 문서가 구체적 실행 방법

**Version**: 1.0 | **Created**: 2026-04-23 | **Author**: Claude + DK
