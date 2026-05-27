# SwingAI SIDEWAYS 병렬 경로 — 5자회담 최종 설계
(날짜: 2026-05-13, 참가: Claude + Gemini + Codex + 퀀트전문가 + 스윙기법전문가)

---

## 배경 및 문제

SwingAI(추세추종, MA60+주봉MA 요건)는 9개 검증월 중 SIDEWAYS 3개월에서 0건 발생.
근본 원인: `score_with_breakdown()` 내 MA60_DOWNTREND + 주봉MA 체크가 레짐 게이트보다 먼저 실행.
Round 1-4 파라미터 완화 전부 무효 → 설계 원점 재검토.

---

## 핵심 결론: 병렬 경로 추가 (기존 추세추종 완전 유지)

```python
# 기존 경로 (변경 없음)
main_score = score_with_breakdown(...)   # MA60+주봉MA 요건 그대로

# 신규 병렬 경로 (SIDEWAYS 전용)
sideways_score = _score_sideways_parallel(...)

# 최종: 둘 중 하나라도 유효하면 진입
final_score = main_score if main_score > 0 else sideways_score
```

**핵심 원칙**: 기존 BULL/BEAR 월 거래 리스트 동일성 = 절대 통과 조건 (회귀 테스트)

---

## SIDEWAYS 병렬 경로 최종 설계

### 레짐 활성화 조건 (AND)

```python
# 1차: gidx 기반 SIDEWAYS
0.55 <= gidx <= 0.68

# 2차: KOSPI MA spread (완화: ±0.5% → ±0.8%)
-0.008 <= (kospi_ma20 - kospi_ma60) / kospi_ma60 <= 0.008

# 3차: KOSPI 위치 (완화: ±2.0% → ±3.0%)
-0.030 <= (kospi_close - kospi_ma60) / kospi_ma60 <= 0.030
```

퀀트전문가: ±0.5% → ±0.8% (true SIDEWAYS days 30-40% 회복)
스윙전문가: ±2.0% → ±3.5% 권장, 타협: ±3.0%

---

### Branch A — 모멘텀 (RS 선도주)

```python
# 개별 종목 조건 (AND)
individual_adx14 >= 22          # 스윙전문가: >25 → ≥22 (SIDEWAYS에서 >25 희귀)
adx_slope >= 0                  # ADX 상승 중 (방향 확인)
stock_ma20 > stock_ma60         # 정배열
stock_ma60_slope >= 0           # MA60 상승 중
plus_di14 > minus_di14          # 상승 추세 ADX 확인

# 상대강도
rs_20d_vs_kospi >= 0.03         # KOSPI 대비 +3% 이상 아웃퍼폼

# 수급 gate
institutional_net_buy_days_5d >= 3    # 5일 중 3일 이상 기관 순매수
OR pension_net_buy_days_5d >= 2       # 또는 연기금 5일 중 2일

# Hard Veto (Branch A: 엄격)
foreign_5d_cumulative_pct > -0.001    # 외인 5일 누적 -0.10% 시총 초과 매도 → 차단

# 진입 타이밍: 다음날 시가 (종가 진입 야간 갭 리스크 방지)
# 보유: time stop 7d, max hold 10d
```

---

### Branch B — 평균회귀 (눌림목/반등)

한국 역전효과 지배 연구(1983-2023) 기반 — SIDEWAYS에서 가장 강한 엣지

```python
# 개별 종목 조건 (AND)
rsi14 < 38                      # 1차 진입 (반 포지션) — 스윙전문가 제안
# rsi14 < 32                    # 2차 진입 (나머지 반 포지션)
close <= bb_lower_20_2 * 1.005  # BB 하단 근접
zscore_20d <= -1.5              # 통계적 과매도
close >= stock_ma60 * 0.97      # MA60 지지 (자유낙하 방지)

# 한국 시장 추가 (스윙전문가 제안)
retail_net_sell_days_2d >= 2    # 개인 연속 2일 순매도 = 확인 신호

# 수급 gate
institutional_net_buy_days_5d >= 3
OR pension_net_buy_days_5d >= 2

# Hard Veto (Branch B: 완화 — 평균회귀는 매도 압력 선행이 전제)
foreign_5d_cumulative_pct > -0.002    # 외인 5일 누적 -0.20% 시총 (Branch A보다 완화)

# 진입 타이밍: 다음날 시가
# 보유: time stop 5d, max hold 7d
# RSI 단계적 진입: RSI<38 시 50%, RSI<32 시 추가 50%
```

---

### 공통 조건

```python
# 종목 제외
status != "관리종목" AND status != "투자위험종목"  # DART 특이 종목
daily_vol >= 5_000_000_000      # 거래대금 50억 이상 (유동성)
market_cap >= 100_000_000_000   # 시총 1000억 이상

# 동일 세션 제약 (퀀트전문가: 상관 클러스터 방지)
max 1 Branch A trade per session
max 1 Branch B trade per session
```

---

### 리스크 관리

```python
# 손절 (Branch A)
stop = min(entry * 0.95, stock_ma20 * 0.985, entry - atr14 * 2.0)

# 손절 (Branch B)
stop = min(entry * 0.95, stock_ma60 * 0.96)
# 스윙전문가: 가격대별 stop width 조정 (50K 미만: 7%, 100K 이상: 10%)

# 포지션 크기
# 퀀트전문가: 기존 SwingAI BULL 사이징의 60-70%로 제한 (신규 경로 track record 미확립)
# 계좌 위험: 0.4-0.6% per trade
# SIDEWAYS 경로 전체 노출 상한: 30%
```

---

## 검증 계획 (퀀트전문가 설계)

### Phase 1: Branch A 단독 (MVP)
- **In-sample**: 202407, 202404 (SIDEWAYS 2개월)
- 목표: ≥15건 Branch A 거래
- Go/No-Go: WR≥52%, PF≥1.20, BEAR월(202310/202401) 발동 0건

### Phase 2: Branch B 추가
- **Holdout**: 202307 (202307은 파라미터 튜닝에 절대 사용 금지)
- 202307에서 Branch A+B 합산 검증
- 회귀 테스트: BULL/BEAR월 기존 거래 리스트 동일성 확인

### Phase 3: ML 메타게이트 (defer)
- Branch A+B 합산 80건 이상 축적 후 검토
- AUC 목표: ≥0.65 (StatAI 0.70, HunterAI 0.74 대비 낮은 기준 — 샘플 제약)

### 성과 기준
- WR: 55-65% (퀀트: 현실적 하한 52%, 초기 CI 감안)
- net EV: ≥+0.40% per trade
- Profit Factor: ≥1.30 (초기: ≥1.20으로 완화)
- 최소 거래: Phase1 ≥15건, Phase2 합산 ≥9건(3개 SIDEWAYS월)

---

## 5자회담 핵심 쟁점 최종 결론

| 쟁점 | 결론 | 근거 |
|------|------|------|
| 2-branch 설계 채택 | ✅ 채택 | 전원 동의, 한국 역전효과 연구 지지 |
| gidx+spread 이중 조건 | ✅ 유지 (완화) | Type I 오류 감소 중요, 완화로 균형 |
| Branch B = 정체성 훼손? | ❌ 아님 | SIDEWAYS 전용 활성 → 기존 BULL/BEAR 미영향 |
| ML gate 즉시 구축 | ❌ defer | 80건 미만에서 ML = 과적합 확실 |
| MVP = Branch A 먼저 | ✅ 채택 | 귀인 분리, 디버깅 용이 |

---

## 구현 우선순위

1. `_score_sideways_parallel()` 신규 함수 구현 (swing.py)
2. Branch A 5개 조건 + 수급 gate 구현
3. Branch A 단독 백테스트 (202407, 202404)
4. 회귀 테스트: BULL/BEAR월 동일성 확인
5. (통과 후) Branch B 추가 구현
6. Phase 2 holdout 검증 (202307)

---

## 수정이력 비교 (기각된 접근들과의 차이)

| 이전 시도 | 왜 실패 | 이번 설계의 차이 |
|----------|---------|---------------|
| adx_gate 완화 | MA60 이전에 차단 | **병렬** 경로 → 기존 차단 우회 |
| KOSPI bypass | MA60_DOWNTREND 이전 차단 | **score_with_breakdown 외부**에서 실행 |
| NR7_BREAKOUT | score_with_breakdown 내부 → 기존 게이트 통과 후 평가 → -3K EV | 완전히 다른 진입 기준 |
| 52W_HIGH gidx 완화 | BULL 진입 확대 → 손실 증가 | SIDEWAYS 전용, BULL 미영향 |
| RS_FILTER 완화 | 기존 체인 내 → 효과 없음 | 독립 경로에서 RS를 핵심 조건으로 사용 |
