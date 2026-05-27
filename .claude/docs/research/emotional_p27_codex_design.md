# EmotionalAI P27 — Codex Design Review
# 3 New Indicators Integration: Williams %R, VR, BB Lower Breach
# Date: 2026-05-19 | Codex model: gpt-5.5 | tokens: 48,455

---

## Q1 + Q4: Integration Method (Option C — Hybrid)

**결론: Option C 채택**

- `RETAIL_CAPITULATION_CONTRARIAN`은 기존 그대로 유지
- Williams/VR/BB/PSY는 **있으면 보강(optional reinforcement)**, retail flow 없을 때만 **독립 fallback**
- Option B (Required 조건화)는 검증된 retail-cap 신호를 손상시킬 위험 → 기각

---

## Q2: Signal Naming

| 역할 | 권장 이름 |
|------|-----------|
| 기존 retail 신호 (강화 버전) | `RETAIL_CAPITULATION_CONTRARIAN` (이름 유지) |
| reason detail 태그 | `CapitulationEvidence=WILLIAMS/VR/BB/PSY` |
| fallback 독립 신호 | `PSYCHOLOGICAL_CAPITULATION_FALLBACK` |
| 최고 confluence tag | `TRIPLE_CAPITULATION` (reason tag만, 별도 trigger 아님) |

**Override trigger는 2개만 유지** (검증/로그 분석 편의)

---

## Q2: Function Names

```python
_check_retail_capitulation(...)            # 기존 — 내부에서 evidence boost
_check_psychological_capitulation_fallback(...)  # 신규 — retail flow 없을 때만
_collect_capitulation_evidence(...)        # 공통 헬퍼 — 증거 수집
_check_williams_capitulation(...)          # Williams %R 계산
_check_vr_capitulation(...)               # VR 계산
_check_bb_lower_breach(...)               # BB lower breach 계산
_calculate_psy12(...)                      # PSY 계산 (rolling 12일 승률)
_get_market_specific_thresholds(...)       # KOSPI vs KOSDAQ 분기
```

**`_check_triple_capitulation` 비추천** — triple은 독립 함수보다
`_collect_capitulation_evidence()` 결과 조합 판정으로 처리

---

## Q2: Override 순서 (in _check_overrides)

```
1. RETAIL_CAPITULATION_CONTRARIAN
   - 내부에서 Williams/VR/BB/PSY evidence로 score/conf boost

2. PSYCHOLOGICAL_CAPITULATION_FALLBACK
   - retail_net_sell 데이터가 없을 때만 실행
   - Williams + VR 필수
   - BB 또는 PSY<=25 중 1개 추가 확인 권장
   - fallback을 news shock보다 위: 심리 투매 반전 신호가 hype 추종보다 우선

3. PREMARKET_NEWS_SHOCK_POSITIVE  (기존 위치 유지)

4. SHORT_SQUEEZE_SETUP             (기존 위치 유지)
```

---

## Q2: Score/Confidence Table

| 시나리오 | Score | Confidence | 비고 |
|---|---:|---:|---|
| Retail cap alone | 72 | 0.75 | 현재 유지 |
| Retail + Williams | 76 | 0.78 | P27a |
| Retail + Williams + VR | 78 | 0.80 | P27b |
| Retail + Williams + VR + BB | 80 | 0.82 | 가격/수급/통계 panic |
| Retail + Williams + VR + PSY<=25 | 80 | 0.83 | triple capitulation 핵심 |
| Retail + Williams + VR + BB + PSY<=25 | 82 (cap) | 0.85 (cap) | 최고 조합 |
| Fallback Williams + VR + PSY<=25 | 72 | 0.72 | retail 데이터 없을 때만 |
| Fallback Williams + VR + BB | 74 | 0.73 | BB 있으면 약간 상향 |
| Fallback all evidence | 76 | 0.75 | retail-cap보다 낮거나 같게 |

**TRIPLE_CAPITULATION score cap: 80 기본 / 82 cap** (85 이상은 검증 전 과함)

---

## Q3: Regime Split

| Regime | 허용 여부 | 조건 |
|--------|-----------|------|
| BEAR | 허용 | 가장 자연스러운 mean-reversion 심리 신호 |
| SIDEWAYS | 허용 | fallback은 `Williams + VR + (BB or PSY)` 필요 |
| BULL | **허용** (BULL +4K 약점 보완 후보) | confluence 필수 |
| HIGH_VOL/CRISIS | 독립 fallback 제한 | 보수적 |

**BULL fallback 조건 (단독 Williams 절대 금지):**
```
gidx >= 0.62
Williams extreme
VR < 70
PSY12 <= 25 or BB lower breach
opening rejection penalty == 0
vol_ratio >= 1.0
```

즉 "상승장 내 crowd pain + 매도 쏠림 + 과도한 통계 이탈"일 때만 진입

---

## Q4: KOSPI vs KOSDAQ Thresholds

```
KOSPI:
  Williams %R <= -80
  VR < 70
  BB lower breach: close <= SMA20 - 2.0 * std20
  PSY12 <= 25

KOSDAQ:
  Williams %R <= -85  (더 엄격)
  VR < 70 공통 유지 (1차는 공통 권장 — 표본 확보)
  BB lower breach: close <= SMA20 - 2.1 * std20 권장
  PSY12 <= 25
```

KOSDAQ은 노이즈/급락 빈도가 높으므로 Williams만 -85로 엄격하게 유지

---

## Q5: Phased Rollout (Codex 권장 순서)

```
P27a: Williams only as retail-cap reinforcement
      Retail 72 → 76 (점수 +4)

P27b: Add VR as second reinforcement
      Retail + Williams + VR → 78 / 80

P27c: Add PSY12 synergy
      PSY<=25 + Williams + VR → TRIPLE_CAPITULATION 80

P27d: Add BB lower breach
      BB는 volatility regime 영향을 많이 받으므로 마지막 보강 evidence

P27e: Add fallback when retail flow missing
      Williams + VR + (PSY or BB) required
```

**VR이 한국형 지표라 중요하지만, rollout은 Williams 먼저가 낫습니다.**
이유: 구현/검증 단순, OHLCV만으로 안정적으로 재현 가능.
VR은 데이터 정의와 공급 안정성 먼저 확인 필요.

---

## Q6: ML Features

**추가 권장** — EmotionalAI 전용 심리 feature로 명확히 분류

| Feature | Type | Range | Missing sentinel |
|---------|------|-------|-----------------|
| `entry_williams_r` | float | -100..0 | -999.0 |
| `entry_vr` | float | 0..300+ | -1.0 |
| `entry_bb_pct_below_lower` | float | 0..n | -1.0 |
| `entry_psy12` | float | 0..100 | -1.0 |
| `entry_capitulation_evidence_n` | int | 0..4 | 0 |

**`entry_capitulation_evidence_n`이 강력함** — 개별 feature bloat보다
"몇 개의 심리 투매 증거가 겹쳤는가"를 모델이 더 쉽게 학습

---

## PSY12 Calculation

```python
# closes: pd.Series of daily closing prices (최소 13개 필요)
psy12 = closes.diff().gt(0).tail(12).sum() / 12 * 100
# 보합은 win으로 세지 않음 (gt(0) = strictly positive)
```

---

## Missing Data Strategy

| Indicator | 최소 데이터 | Missing 처리 |
|-----------|------------|-------------|
| Williams %R | 14기간 (실무 len >= 15) | None → false evidence |
| VR | VR 공급 여부 | None → false evidence |
| BB Lower Breach | 20개 close | None → false evidence |
| PSY12 | 13개 close | None → false evidence |

**룰에서 None = false evidence (신호 생성 안 함)**
**0.0으로 대체 절대 금지** — "극단 공포"로 오인됨

DB 저장 시:
- ML feature cache/json: None 유지
- trade_pairs 컬럼: sentinel 사용 (위 표 참조)
- 학습 전처리에서 sentinel → missing 복원

---

## Summary: Final Recommendations

1. `RETAIL_CAPITULATION_CONTRARIAN` 이름 유지
2. Williams/VR/BB/PSY는 optional reinforcement (보강)
3. retail flow missing일 때만 `PSYCHOLOGICAL_CAPITULATION_FALLBACK`
4. TRIPLE_CAPITULATION = reason tag + score boost (별도 trigger 아님)
5. BULL에서도 enable, 단 gidx+Williams+VR+PSY/BB+vol confluence 필수
6. score cap 82, confidence cap 0.85
7. ML feature 5개 추가 (entry_williams_r, entry_vr, entry_bb_pct_below_lower, entry_psy12, entry_capitulation_evidence_n)
8. P27a부터 9개월 표준 validation (BEAR x3, BULL x3, SIDEWAYS x3) 단계별 검증
