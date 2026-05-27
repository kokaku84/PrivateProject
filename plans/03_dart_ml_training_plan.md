# DART 기반 데이터 수집 + ML 재훈련 계획 (v2)

작성: 2026-04-17

---

## 1. 현황

### 거래 데이터 (portfolio_persist.db · trade_pairs)

| 기간 | 건수 | 소스 | DART 보고서 |
|------|------|------|-------------|
| 2024 Q1 (1-3월) | 897건 | 배치 백테스트 (진행 중) | **2022년** 보고서 |
| 2024 Q2-Q4 (4-12월) | ~1,800건 예상* | 배치 백테스트 (진행 중) | **2023년** 보고서 |
| 2025 Q2 (4-6월) | 919건 | 라이브 트레이딩 | **2024년** 보고서 |
| 2025 Q3 (7-9월) | 765건 | 라이브 트레이딩 | **2024년** 보고서 |
| 2025 Q4 (10-12월) | 554건 | 라이브 트레이딩 | **2024년** 보고서 |
| 2026 Q1 (1-3월) | 424건 | 라이브 트레이딩 | **2024년** 보고서 |
| 2026 Q2 (4월~) | 63건+ | 라이브 트레이딩 (진행 중) | **2025년** 보고서 |

*배치 완료 시 2024년 전체 ~2,700건 예상

**현재 총 4,154건 (배치 완료 후 ~5,900건 예상)**

### entry_roe fill rate (현재)
- 2024년: 1% (9건만 존재, KRX OpenAPI 잔재)
- 2025년: 0%
- 2026년: 0%
→ ML 모델이 재무 피처를 사실상 활용 못하는 상태

### DB 컬럼 상태
- entry_roe, entry_debt_equity, entry_dividend_yield: ✅ 컬럼 존재
- entry_net_profit_margin, entry_revenue_growth_yoy: ❌ 신규 추가 필요

---

## 2. DART 연도 매핑 원칙

**look-ahead bias 방지**: 사업보고서 제출 마감은 3월 31일.
해당 연도 보고서는 4월 1일부터 사용 가능.

```
거래일 기준          →  사용할 DART 보고서 연도
-------------------------------------------------
2024-01-01 ~ 03-31  →  2022년 사업보고서
2024-04-01 ~ 12-31  →  2023년 사업보고서
2025-01-01 ~ 03-31  →  2023년 사업보고서
2025-04-01 ~ 12-31  →  2024년 사업보고서
2026-01-01 ~ 03-31  →  2024년 사업보고서
2026-04-01 ~ 현재   →  2025년 사업보고서  ← 이번 달 발표, 가장 최신
```

**수집 필요 연도: 2021 / 2022 / 2023 / 2024 / 2025** (5개 연도, 2026은 미완료 FY)

| 거래 구간 | PIT 보고서 연도 | 캐시 파일 |
|-----------|---------------|-----------|
| 2023 Q1 (1~3월) | **2021년** | annual_2021.json |
| 2023 Q2~Q4 | 2022년 | annual_2022.json |
| 2024 Q1 | 2022년 | annual_2022.json |
| 2024 Q2~Q4 | 2023년 | annual_2023.json |
| 2025 Q1 | 2023년 | annual_2023.json |
| 2025 Q2~Q4 | 2024년 | annual_2024.json |
| 2026 Q1 | 2024년 | annual_2024.json |
| 2026 Q2~ | 2025년 | annual_2025.json |

> 2026 FY는 아직 미완료 → annual_2026.json 없음. 2026 거래는 2025 보고서(annual_2025.json) 사용.

**PIT 적용 코드 (`fundamental_cache.py`):**
```python
_y, _m = int(date_str[:4]), int(date_str[5:7])
year = (_y - 2) if _m <= 3 else (_y - 1)  # 4/1부터 전년도 보고서 사용 가능
```

---

## 3. Phase별 실행 계획

### ⚠️ 설계 변경 (2026-04-21)

**DART 피처를 전략 코드에 직접 통합 예정** (ML 훈련 피처 전용이 아님).
→ 신호 생성 시점에 DART 데이터가 없으면 잘못된 신호가 생성됨.
→ **기존 backfill 방식 폐기. 순서 변경: DART 수집 → 전략 통합 → 배치 전체 재실행.**

현재 완료된 배치 (2025-01-20~02-28, 2026-04-21 16:35) 포함,
이전 배치 결과물은 DART 미반영이므로 ML 훈련에 사용 불가.

---

### Phase 0 — 배치 중단 ✅ (2026-04-21 완료)

```
collect_backtest_data.py PID 41564, 48568 종료 완료
기존 배치 결과물: ML 훈련 데이터로 사용 불가 (DART 미반영)
```

---

### Phase 1 — DART 연간 데이터 수집 (최우선 실행, ~10분)

#### 1-1. collect_dart_annual.py (신규 스크립트)
```bash
py scripts/collect_dart_annual.py --years 2021 2022 2023 2024 2025
```

- 191개 유니버스 종목 × 5년 = 955건 API 호출
- 2022~2025: 이미 수집 완료 (168~184종목) → 캐시 스킵
- 2021: 신규 수집 필요 (2023 Q1 배치용)
- 2026 FY: 아직 미완료 → 수집 불가, 2025 보고서로 대체

**⚠️ PIT 버그 수정 (2026-04-21):**
`fundamental_cache.py`의 `load_fundamentals()`에서 `year = int(date_str[:4])` → look-ahead bias
→ PIT 매핑으로 수정: `year = (_y-2) if month<=3 else (_y-1)`
- 출력: `data/cache/fundamental/annual_2022.json` ~ `annual_2025.json`
- 소요: 약 5분 (rate limit 0.2s/call)

#### 1-2. DB 스키마 확장 (database_manager.py)
`_ENTRY_COLUMNS`에 2개 컬럼 추가:
```python
("entry_net_profit_margin",  "REAL NOT NULL DEFAULT -999.0"),
("entry_revenue_growth_yoy", "REAL NOT NULL DEFAULT -999.0"),
```
기존 `_migrate_trade_pairs()` ALTER TABLE 루프가 자동 처리.

#### 1-3. ~~backfill_dart_features.py~~ — **폐기**

> **설계 변경으로 backfill 방식 사용 안 함.**
> DART를 전략 코드에 통합 후 배치를 처음부터 재실행하므로
> 기존 trade_pairs DB를 소급 수정할 필요 없음.
> 배치 재실행 시 신호 생성 단계에서 DART 피처가 자동 반영됨.

---

### Phase 1.5 — 전략 코드에 DART 통합 ✅ (2026-04-21 완료 확인)

Phase 4에서 예정됐던 전략 통합을 **배치 재실행 전에 먼저 실행**.
DART 피처가 전략 신호 생성 단계에 반영돼야 배치 결과물이 유효함.

완료 확인:
1. `statistical.py` ✅ — Piotroski+debt_stress ×0.60+품질점수±15%+밸류업+8
2. `swing.py` ✅ — ROE<0+NPM<0 하드블록, ROE<0 ×0.60, D/E>200 ×0.75, PEAD+5
3. `hunter.py` ✅ — NPM<0+고VIX ×0.80, debt_stress 55점 캡
4. `emotional.py` ✅ — ROE<0 conf 하드캡 0.45, D/E+ROA 하락장 패닉 멀티, quality_score conf ×0.70

---

### Phase 2 — Feature Extractor 확장 ✅ (2026-04-21 완료 확인)

_CONDITIONAL_FEATURES에 entry_debt_equity, entry_dividend_yield, entry_net_profit_margin, entry_revenue_growth_yoy, entry_roa, entry_operating_margin 포함 확인.
_MISSING_SENTINELS, impute_defaults, debt_stress 파생 피처 모두 구현 완료.

`_CONDITIONAL_FEATURES`에 4개 추가:
```python
"entry_debt_equity",          # 부채비율 (%) — DART
"entry_dividend_yield",       # 배당수익률 (%) — DART
"entry_net_profit_margin",    # 순이익률 (%) — DART
"entry_revenue_growth_yoy",   # 매출증가율 (%) — DART
```

결측값 sentinel 정의 (`_MISSING_SENTINELS` dict 추가):
```python
_MISSING_SENTINELS = {
    "entry_roe":                -999.0,
    "entry_debt_equity":        -1.0,
    "entry_dividend_yield":     -999.0,   # 0은 실제 무배당이므로 -999 사용
    "entry_net_profit_margin":  -999.0,
    "entry_revenue_growth_yoy": -999.0,
    "entry_per":                -1.0,
    "entry_pbr":                -1.0,
}
```
DatasetBuilder에서 sentinel → NaN → median imputation 처리.

---

### Phase 2.5 — 배치 전체 재실행 (전략 통합 완료 후)

DART 피처가 전략에 반영된 상태로 2023년부터 전체 재실행.

```bash
# 2023 사전 데이터 수집 (스냅샷 없음 — 배치 전 필수)
py scripts/collect_backtest_data.py --start 2023-01-02 --end 2023-12-29

# 2023년 전체 (신규)
py _batch_backtest.py 2023-01-02 2023-12-29 --skip-weekends --db-path temp/batch_2023.db

# 2024년 전체 재실행
py _batch_backtest.py 2024-01-02 2024-12-30 --skip-weekends --db-path temp/batch_2024.db

# 2025년 전체 재실행
py _batch_backtest.py 2025-01-02 2025-12-30 --skip-weekends --db-path temp/batch_2025.db
```

**멀티데이 배치 이어받기** (중단 후 재시작):
```bash
# 첫 실행 날짜(예: 20260422)를 --run-date로 고정 + --resume으로 DB 기록 있는 날짜 스킵
py _batch_backtest.py 2023-01-02 2023-12-29 --skip-weekends --db-path temp/batch_2023.db --resume --run-date 20260422
```
- `--resume`: 로그 파일이 아닌 **DB의 trade_pairs 기록** 기준으로 스킵 (날짜 변경 무관)
- `--run-date`: 출력 로그 디렉토리를 첫 실행 날짜로 고정 (같은 폴더에 계속 누적)
- 전략 수정 후 클린 재실행: `--resume` 없이 실행 → DB 자동 초기화 후 전체 재실행

예상 소요: 2023 약 4일, 2024 약 4일, 2025 약 4일 (순차 또는 병렬)
완료 후 3개 DB 통합 → ML 훈련 데이터셋 구성.

---

### Phase 3 — ML 재훈련 (배치 재실행 완료 후, ~30분)

#### 3-1. 사전 fill rate 검증
```bash
py -c "
from src.ml.feature_extractor import FeatureExtractor
e = FeatureExtractor()
r = e.extract('StatisticalAI', '2024-01-01', '2026-04-17')
for f, fr in sorted(r.fill_rates.items()):
    print(f'{f}: {fr:.1%}')
"
```
목표: entry_roe, entry_debt_equity ≥ 70%
예상: ~96% (DART 유니버스 종목 기준)

#### 3-2. 전체 AI 재훈련 (3년치 데이터 — 2023+2024+2025 배치 재실행 결과)
```bash
# 2023-01 ~ 2026-04 전체 (3년+ 데이터 기반)
py src/ml/retrain_monthly.py --all --months 40
```

훈련 데이터 규모 (2023~2025 배치 + 2026 라이브 합산 예상):
| AI | 거래 건수 | 승리 레이블 비율 |
|----|-----------|----------------|
| StatisticalAI | ~6,000건 | 약 55% |
| SwingAI | ~6,000건 | 약 50% |
| HunterAI | ~2,000건 | 약 60% |
| EmotionalAI | ~5,000건 | 약 45% |

AUC 기준:
- ≥ 0.55 + 이전 대비 +0.01 이상: 신규 202605 모델로 교체
- 미달: 202604 유지

#### 3-3. Walk-Forward 검증
```bash
py src/ml/walk_forward.py --ai StatisticalAI --windows 4
py src/ml/walk_forward.py --ai SwingAI --windows 4
```

기대 feature importance 상위권 진입:
- `entry_debt_equity`: 2025 하락장에서 고부채 기업 낙폭 컸음 → 강한 예측력 예상
- `entry_net_profit_margin`: 적자기업 손절 패턴 명확
- `entry_roe`: 중기 수익성 지표

#### 3-4. A/B 테스트 (14일)
```bash
py src/ml/ab_test.py --baseline 202604 --challenger 202605 --ai StatisticalAI
```

---

### Phase 4 — 전략 통합 ✅ → Phase 1.5로 선이동

> **Phase 1.5에서 배치 재실행 전에 완료.**
> 재훈련 후 전략 파라미터 미세조정 필요 시 이 단계에서 추가 수정.

---

### Phase 5 — 실시간 DART 데이터 자동 갱신

현재 `_fetch_dart(year)` 는 연간 캐시가 없을 때만 API 호출.
→ 매년 4월 1일 캐시 갱신 필요 (신규 사업보고서 발표 후)

**자동 갱신 로직 추가 위치**: `fundamental_cache._load_annual_cache()`
```python
# 캐시 파일이 존재하더라도 4월 이후이고 캐시가 작년 4월 이전에 만들어졌으면 갱신
if cache_exists and cache_year < current_year - 1:
    return _fetch_dart(year)   # 강제 갱신
```

---

## 4. 타임라인 (수정 — 2026-04-21)

```
[2026-04-21 현재] 배치 중단 완료

[04/21 ~ 04/22] Phase 1
  ▶ Phase 1-1: DART 4개년 수집 (~5분)
  ▶ Phase 1-2: DB 컬럼 추가 (~1분)
  ※ Phase 1-3 backfill 폐기

[04/22 ~ 04/24] Phase 1.5 — 전략 코드 DART 통합
  ▶ statistical.py → swing.py → hunter.py → emotional.py
  ▶ pytest 전체 통과 확인

[04/24 ~ 05/05] Phase 2 + 2.5
  ▶ feature_extractor.py DART 피처 4개 추가
  ▶ 2023 배치 재실행 (~4일)
  ▶ 2024 배치 재실행 (~4일, 병렬 가능)
  ▶ 2025 배치 재실행 (~4일, 병렬 가능)

[05/05 ~ 05/06] Phase 3
  ▶ fill rate 검증 (entry_roe ≥ 70%)
  ▶ ML 재훈련 --all --months 40 (~30분)
  ▶ Walk-forward 검증

[05/06 ~ 05/20] Phase 3-4
  ▶ A/B 테스트 14일 (202604 vs 202605)
```

---

## 5. 신규 파일 목록

| 파일 | 유형 | 내용 |
|------|------|------|
| `scripts/collect_dart_annual.py` | 신규 | 4개년 DART 연간 수집 CLI |
| `scripts/backfill_dart_features.py` | 신규 | trade_pairs DB backfill |
| `src/data/dart_client.py` | ✅ 완료 | DART REST 클라이언트 |
| `src/data/fundamental_cache.py` | ✅ 완료 | DART 전환 완료 |
| `src/config/settings.py` | ✅ 완료 | DART_API_KEY 추가 |
| `src/data/database_manager.py` | 수정 | 컬럼 2개 추가 |
| `src/ml/feature_extractor.py` | 수정 | DART 4개 피처 + sentinel 처리 |
| `src/strategies/statistical.py` | 수정 (Phase 4) | |
| `src/strategies/swing.py` | 수정 (Phase 4) | |
| `src/core/ai/hunter.py` | 수정 (Phase 4) | |
| `src/strategies/emotional.py` | 수정 (Phase 4) | |

---

## 6. 예상 성능 개선

### 데이터 품질 변화
| 피처 | 현재 | Phase 1 후 |
|------|------|-----------|
| entry_roe | ~0% fill | ~96% fill |
| entry_debt_equity | ~0% fill | ~96% fill |
| entry_net_profit_margin | 없음 | ~96% fill |
| entry_revenue_growth_yoy | 없음 | ~96% fill |

### ML AUC 예상
| AI | 현재(202604) | 예상(202605) |
|----|-------------|-------------|
| StatisticalAI | ~0.58 | ~0.61~0.63 |
| SwingAI | ~0.57 | ~0.60~0.62 |

근거: 2025년 시장 패턴(반도체 회복, 에너지 변동성) 학습 + ROE/D/E 피처가
중기 손익 예측력에 직접 기여.
