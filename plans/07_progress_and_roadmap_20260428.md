# AI Trading System — 진행 현황 및 개선 로드맵
**작성일**: 2026-04-28  
**기준 코드**: feature/AITradingShow 브랜치

---

## 1. 완료 작업 요약

### 1-A. SwingAI T1~T14 개선 시리즈 (2026-04-24~28) ✅

| Task | 내용 | 결과 |
|------|------|------|
| T1 | 포지션 사이징 (Kelly fraction) | ✅ 채택 |
| T2 | BB 캔들 필터 | ✅ 채택 |
| T3 | NR7 보너스 | ✅ 채택 |
| T4 | FlatBase 패턴 | ✅ 채택 |
| T5/T6 | PEAD (분기 실적 후 상승) | ✅ 채택 |
| T7 | RS 필터 (상대강도) | ✅ 채택 |
| T8 | 섹터 모멘텀 | ❌ 기각 |
| T9 | NR7_VCP 복합 | ❌ 기각 |
| T12 | Wyckoff 구조 | ❌ 기각 |
| T13 | RSI 다이버전스 (SIDEWAYS) | ✅ 채택 |
| T14S | Donchian SIDEWAYS | ✅ 채택 |
| GVOL | 거래량 변동성 게이트 | ✅ 채택 |
| KOSPI v10 | KOSPI 레짐 재분류 3개 버그 수정 | ✅ 채택 |
| CE+SMH | 추가 US ETF 연결 | ❌ 기각 (BULL -5.79%) |
| NR7/TIGHT_BASE 재활성화 | | ❌ 기각 (-3.29%) |

**SwingAI 최종 baseline (C-only 대비)**:
- BEAR: -0.04% / BULL: +1.69% / SIDEWAYS 누적 +1.08%

---

### 1-B. P2 AI 개선 (기구현 확인) ✅

| AI | 개선 내용 | 구현 위치 | 상태 |
|----|----------|----------|------|
| EmotionalAI | quality_score≥4 → confidence×1.15 / debt_stress → ×0.70 | `emotional.py:1527` | ✅ 기구현 |
| HunterAI | D/E>250% OR ROA<-10% → score 상한 55 캡 | `hunter.py:348` | ✅ 기구현 |
| SwingAI | PEAD Piotroski≥3+eps_yield>0.05 → +8 보너스 | `swing.py:1253` | ✅ 기구현 |

2026-04-27 베이스라인 실행 시 이미 포함되어 별도 검증 불필요.

---

### 1-C. P2-StatisticalAI 손실 신호 제거 (2026-04-23) ✅

- 손실 신호 3개 제거 + quality/밸류업 보너스 추가
- 재훈련 202604 모델 적용 완료

---

### 1-D. EmotionalAI Phase 3 (Cascade 방어) — 전부 기각 ✅

| 옵션 | 내용 | 결과 |
|------|------|------|
| Option A | HARD_SL 쿨다운 (기존 존재) | ✅ 유지 |
| Option B | 동시 포지션 한도 (max=2) | ❌ 기각: 2023-07 SIDEWAYS -15.81% 회귀 |
| Option C | N연패 쿨다운 (limit=3) | ❌ 기각: 2023-07 SIDEWAYS -8.54% 회귀 |

Phase 3 종료. EmotionalAI cascade는 전략 특성으로 수용.

---

### 1-E. EmotionalAI 추가 개선 시도 (2026-04-27~28) — 전부 기각 ✅

| 시도 | 내용 | 결과 |
|------|------|------|
| SHORT_SQUEEZE gidx<0.68 gate | SIDEWAYS 2023-07 +33.90% 개선 | ✅ 채택 |
| US_SECTOR_SURGE SIDEWAYS block | gidx 범위 5회 iteration | ❌ 기각: 2023-07 cascade |
| Option D | KOSPI 재분류+BULL gate 분리 | ❌ 기각: 2023-07 cascade (-16.73%), 2023-11 효과 없음 (+0.02%) |

**EmotionalAI 최종 베이스라인 (2026-04-27 기준)**:
| 레짐 | EV 평균 | WR | R:R |
|------|---------|----|----|
| BEAR | -1.28% | 48.9% | 1.01 |
| BULL | -5.65% | 36.9% | 1.48 |
| SIDEWAYS | +9.09% | 54.2% | 1.31 |
| **9개월 전체** | **+0.72%** | 46.8% | 1.27 |

**잔존 문제 (구조적 한계)**:
- BULL 2023-11: EV=-16.6% — `is_decoupling=True` 시 HYPE gate 우회. 수정 시 2023-07 cascade 유발
- SIDEWAYS 2024-04: EV=-2.7%, R:R=0.61 (소폭 손실)
- BULL 레짐 전반: EV=-5.65% 구조적 약점

---

### 1-F. Phase 2 배치 재실행 + ML 재훈련 ✅

#### 배치 재실행 (v3 — 최신 코드 기준)
| 연도 | DB | 건수 |
|------|----|------|
| 2023 | batch_2023_v3.db | 1,968건 |
| 2024 | batch_2024_v3.db | 1,869건 |
| 2025 | batch_2025_v3.db | 1,872건 |
| 2026 | batch_2026_v3.db | 606건 |
| **합계** | **ml_merged_v2.db** | **6,315건** |

#### ML 재훈련 결과 (202605)
| AI | 모델 | 데이터 | AUC (test) | CV AUC | 결과 |
|----|------|--------|-----------|--------|------|
| StatisticalAI | xgb+lgbm 202605 | 3,666건 | 0.7896 | 0.7675 | ✅ 배포 |
| SwingAI | — | 59건 | CV=0.5000 | 0.5000 | ❌ 202604 유지 |

**현재 모델**:
- StatisticalAI: `*_202605.pkl` (신규)
- SwingAI / HunterAI / EmotionalAI: `*_202604.pkl` (유지)

---

## 2. 현재 코드 상태 (보존 필수)

### 각 AI별 최종 설정

**EmotionalAI** (`src/strategies/emotional.py`):
- SHORT_SQUEEZE gate: gidx<0.68 차단 (2023-07 +33.90% 기여)
- BULL gate (gidx≥0.70): HYPE/US_SECTOR_SURGE/SECTOR_ROTATION/SURVIVAL_PICK 차단
- BEAR gate: RSI<40 + vol<1.5x → 차단
- NEUTRAL gate: 진입 점수 강화
- INVERSE ETF: BEAR 국면 활성
- HARD_SL 쿨다운: Option A (유지)
- SL: high_vol=3.5%, normal=2.5% (타이트닝 완료)

**SwingAI** (`src/strategies/swing.py`):
- T1~T7 + T13 + T14S + GVOL + KOSPIv10 활성
- PEAD Piotroski≥3+eps_yield>0.05 → +8 보너스

**StatisticalAI** (`src/strategies/statistical.py`):
- 손실 신호 3개 제거
- quality/밸류업 보너스 추가
- ML 모델: 202605 (AUC 0.7896)

**HunterAI** (`src/strategies/hunter.py`):
- 4 hard filters: vol≥3×, price≥+5%, RSI[60,85], 양봉
- D/E>250% OR ROA<-10% → score 상한 55 캡

---

## 3. 개선 계획 (미결)

### 우선순위 HIGH

#### 3-A. EmotionalAI BULL 구조적 개선 (신규 접근 필요)
- **문제**: BULL EV=-5.65%, 특히 2023-11 EV=-16.6%
- **근본 원인**: `is_decoupling=True` 시 HYPE gate 완전 우회
- **시도 실패 이력**: Option B/C/D + US_SECTOR_SURGE block 모두 2023-07 cascade로 기각
- **미탐색 방향**:
  1. `is_decoupling` 정의 재검토 — 현재 정의가 의도한 것인지 확인
  2. BULL 레짐 전체 포지션 사이즈 50% 축소 (score 아닌 size 조정)
  3. Codex/Gemini 공동 분석 (사용자 요청)
- **주의**: 2023-07 SIDEWAYS(+19.73%)를 건드리지 않는 변경만 허용

#### 3-B. SwingAI 샘플 부족 해결
- **문제**: SwingAI trade_pairs 4개년 합 59건 → ML 학습 불가
- **방향**: 
  1. SwingAI 진입 조건 완화 검토 (현재 매우 보수적)
  2. 2027+ 추가 배치 데이터 누적 후 재훈련
  3. 또는 SwingAI ML 비활성화 후 rule-based 운영

### 우선순위 MEDIUM

#### 3-C. HunterAI 레짐 검증
- 현재 검증 미실시 항목:
  - vol 임계값 ≥3× (SIDEWAYS 낮은 거래량 환경)
  - price 임계값 ≥+5% (BEAR 과매도 반등)
  - RSI 상한 85 (HIGH_VOL 극단 모멘텀)
  - hold 시간 45분 (BEAR 빠른 반전)
- **방법**: `data/regime_test_months.md` 표준 세트 실행 후 `filter_log_hunter_ai.md` 업데이트

#### 3-D. SIDEWAYS 2024-04 개선
- EmotionalAI 2024-04: EV=-2.7%, R:R=0.61
- 원인 미분석 — 별도 trade 분석 필요

### 우선순위 LOW

#### 3-E. ML 모델 갱신 주기 정립
- 현재: 202604(대부분), 202605(StatAI)
- 제안: 분기 1회 재훈련 루틴 정립
- 다음 재훈련 예정: 202608 (2026년 8월)

#### 3-F. EmotionalAI ML 통합
- 현재: EmotionalAI ML 모델 202604 존재
- 실제 파이프라인 연동 여부 확인 필요

---

## 4. 데이터 보존 규칙

### 변경 금지 항목

| 항목 | 이유 |
|------|------|
| `temp/val_emo_cur_*.db` (9개) | EmotionalAI 베이스라인 검증 DB — 절대 변경 금지 |
| `data/models/*_202604.pkl` (SwingAI, HunterAI, Emotional) | 현행 모델 — 202605 미배포 AI는 이 모델 사용 |
| `data/models/*_202605.pkl` (StatisticalAI) | 신규 배포 모델 |
| settings.py SwingAI 플래그 현재값 | T1~T14 최종 상태 |

---

## 5. 시스템 현재 상태 체크리스트

- [x] 4개년 v3 배치 완료 (2023~2026)
- [x] ml_merged_v2.db 6,315건
- [x] StatisticalAI 202605 모델 배포
- [x] EmotionalAI 베이스라인 9개월 검증 완료
- [x] SwingAI T1~T14 최종화
- [x] filter_log 3개 AI 기록 최신화
- [ ] HunterAI 레짐 검증 (미완)
- [ ] EmotionalAI BULL 구조 개선 (진행 중 — 신규 접근 필요)
- [ ] SwingAI ML 샘플 부족 해결 (장기 과제)
