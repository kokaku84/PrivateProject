컨텍스트 로드 완료: `.claude/rules`, `DESIGN.md` 확인했습니다. 설계 문서는 아직 구체 결정이 비어 있어, 아래는 현재 제공된 Phase 5/6/7 맥락 기준의 구현 설계입니다.

**1. Triple-Barrier Label Design**

**Q1. 일봉 모호성 정책**

추천: **A) Worst-case, SL wins**.

이 시스템은 “진짜 PnL 재현기”가 아니라 **meta-labeler confidence calibration** 용도입니다. 즉, 라벨의 목적은 수익률을 정확히 복원하는 것이 아니라 “이 AI 신호를 통과시켜도 되는가”를 보수적으로 학습시키는 것입니다.

동일 일봉에서 `High >= TP`와 `Low <= SL`이 모두 발생한 경우:

```text
if high >= tp_price and low <= sl_price:
    label = 0
    barrier = "AMBIGUOUS_SL_ASSUMED"
```

이유:

- false positive가 live performance를 더 크게 훼손합니다.
- KR 개별주는 일봉 range가 5-10%도 흔하고, 상하한 ±30%라 daily OHLC ambiguity가 큽니다.
- Open-proximity는 그럴듯하지만 실제 intraday path 정보가 없어서 pseudo-precision입니다.
- TP wins는 production 기준으로 과도하게 낙관적입니다.
- drop은 고변동/급등락 샘플을 제거해 “어려운 샘플”을 학습에서 빼는 selection bias가 생깁니다.

다만 구현상 `ambiguous_flag=1`은 반드시 저장하세요. 이후 sensitivity check에서 `SL assumed` vs `drop ambiguous` 두 버전을 비교하면 좋습니다. 기본 학습 라벨은 SL-assumed가 맞습니다.

---

**Q2. AI별 barrier hyperparameter**

초기값은 “기존 rr_thresh와 ATR typical range가 크게 어긋나지 않게” 잡되, 너무 멀어서 timeout만 양산하지 않도록 해야 합니다.

| AI | k_tp | k_sl | max_hold_days | rationale |
|---|---:|---:|---:|---|
| StatisticalAI | 1.0 | 0.75 | 3 | 평균회귀, 1-2일 hold. ATR 1.5-2.5%면 TP 약 1.5-2.5%, 기존 2% threshold와 유사. SL은 더 타이트하게 잡아 실패 신호를 빨리 구분 |
| HunterAI | 0.75 | 0.75 | 1 | 실제 45분 trade가 1일로 기록됨. 일봉으로는 path 왜곡이 가장 큼. TP/SL을 작게 두고 “당일 유리하게 움직였는가” 중심으로 라벨링 |
| SwingAI | 1.5 | 1.0 | 10 | 추세추종, 5-10일 hold. 기존 3.5% threshold를 ATR 기반으로 자연스럽게 확장. SL은 1 ATR로 trend failure를 명확히 처리 |
| EmotionalAI | 1.25 | 1.0 | 5 | sentiment-driven, 3-5일 hold. impulsive entry라 SL은 넉넉히 두지 말고 1 ATR. TP는 기존 3% threshold에 맞춰 1.25 ATR 수준 |

주의할 점은 HunterAI입니다. 실제 45분 전략을 일봉으로 라벨링하면 같은 날 TP/SL 동시 터치가 많아질 수 있습니다. HunterAI는 `ambiguous_rate`가 15-20%를 넘으면 triple-barrier 라벨 품질 자체가 낮다고 보고 별도 취급해야 합니다.

---

**Q3. 작은 샘플에서 label semantics**

추천: **Option A, binary meta-label**.

```text
1 = TP hit first
0 = SL hit, timeout, ambiguous SL-assumed
```

현재 샘플 크기에서는 3-class가 대부분 과적합됩니다. 특히 XGBoost/LGBM에서 3-class는 각 class별 feature distribution을 배워야 하므로, 총 샘플 수보다 **minority class count**가 중요합니다.

실무 기준:

```text
3-class 최소 조건:
- 각 class 최소 300개 이상
- 가능하면 각 class 500개 이상
- fold별 validation class count 최소 50개 이상
```

AI별 권장:

- **StatisticalAI 1700개**: exploratory로 3-class 진단은 가능. production promotion은 binary부터.
- **SwingAI 800개**: 3-class 비추천. timeout class가 크거나 TP가 적으면 fold별 class가 너무 얇음.
- **HunterAI 600개 / EmotionalAI 500개**: binary만 권장.
- 3-class를 하더라도 최종 decision은 `P(TP)` 기준으로 binary thresholding해야 합니다.

즉 Phase 7 MVP는 binary로 가고, 3-class는 “왜 실패했는가 분석용” artifact로만 두는 게 맞습니다.

---

**Q4. entry_atr_pct 기반 가격 계산**

네, 현재 보유한 `entry_atr_pct`는 triple-barrier의 올바른 기준입니다.

```python
tp_price = entry_price * (1 + k_tp * entry_atr_pct / 100)
sl_price = entry_price * (1 - k_sl * entry_atr_pct / 100)
```

fallback은 보수적으로 계층화하세요.

추천 순서:

1. `entry_atr_pct` 유효하면 사용
2. 없으면 entry date 이전 OHLCV로 ATR(14) 재계산
3. 재계산 불가하면 AI별 median `entry_atr_pct` 사용
4. 그래도 불가하면 sample 제외

반드시 저장할 컬럼:

```text
tb_atr_pct
tb_atr_source: "trade_pairs" | "recomputed_ohlcv" | "ai_median" | "missing_drop"
```

`entry_atr_pct <= 0`, NULL, 비정상적으로 큰 값은 그대로 쓰면 안 됩니다. 예:

```text
valid range: 0.3% <= entry_atr_pct <= 15%
```

KR 소형주/테마주는 ATR이 클 수 있으므로 상한은 너무 낮게 잡지 말고, 초기에는 15% 정도가 현실적입니다.

---

**Q5. Retroactive label computation 가능 여부**

가능합니다. full backtest rerun이 필수는 아닙니다.

필요 데이터:

```text
trade_pairs:
- ticker
- entry_date
- entry_price
- entry_atr_pct
- exit_date or hold_days

daily OHLCV:
- date
- open
- high
- low
- close
```

entry date부터 `min(entry_date + max_hold_days, exit_date)`까지 OHLCV path를 복원해서 최초 barrier hit을 찾으면 됩니다.

단, 다음 품질 이슈를 체크해야 합니다.

- entry_date의 OHLCV가 없거나 ticker code format이 안 맞는 경우
- suspension / 거래정지 / 상장폐지 / 신규상장으로 중간 bar 누락
- corporate action 반영 여부: split, rights issue, adjusted price mismatch
- entry_price와 OHLCV close/open 간 괴리
- trade_pairs의 실제 exit가 TP/SL logic과 다르게 기록된 경우
- HunterAI처럼 intraday 전략인데 daily OHLCV만 있는 경우

검증 rule:

```text
abs(entry_price / ohlcv_close_on_entry - 1) > 10%
```

이면 `price_mismatch_flag=1`로 두고, production training에서는 제외하거나 sensitivity set으로 분리하는 게 좋습니다.

---

**2. Cross-Sectional Dependence Control**

**Q6. KR sector/theme cluster 정의**

추천: **A를 기본으로 사용하고, 시간 window를 결합해 운영**.

즉 taxonomy는:

```text
sector = KR_SECTOR_MAP / UNIVERSE sector
fallback = "OTHER"
```

cross-sectional leakage control은 다음처럼 처리합니다.

```text
same sector + overlapping validation time window
```

Fine theme 15-20개는 현재 샘플 수에 비해 너무 조각납니다. 특히 EmotionalAI 500개에서는 theme별 positive count가 무너질 가능성이 큽니다.

Correlation clustering은 research로는 좋지만 MVP에는 부적합합니다.

- 상관관계 window 선택에 민감
- 신규/거래정지 ticker 처리 복잡
- regime마다 cluster가 바뀜
- 구현 복잡도 대비 Phase 7 signal 확인에는 과함

따라서 Phase 7에서는:

```text
MVP: coarse sector + OTHER
Full: sector + optional theme override + correlation diagnostics
```

이 적절합니다.

---

**Q7. purged_cv.py group_by 확장 설계**

기본은 **Leave-One-Group-Out이 아니라 modified purged K-fold**가 맞습니다.

Leave-one-sector-out은 진단용입니다. production CV로 쓰면 “SEMICONDUCTOR를 아예 안 보고 SEMICONDUCTOR를 예측”하는 문제가 되어 실제 운용과 다릅니다. 운용에서는 과거 반도체 trade를 보고 미래 반도체 trade를 예측할 수 있습니다. 막아야 하는 것은 **같은 시기 같은 섹터의 중복 정보 누수**입니다.

개념 코드:

```python
from __future__ import annotations

import numpy as np
import pandas as pd


def purged_kfold_splits(
    df: pd.DataFrame,
    n_splits: int = 5,
    embargo_days: int = 10,
    group_by: str | None = None,
) -> list[tuple[np.ndarray, np.ndarray]]:
    data = df.copy()
    data["entry_date"] = pd.to_datetime(data["entry_date"])
    data["exit_date"] = pd.to_datetime(data["exit_date"])

    data = data.sort_values("entry_date").reset_index(drop=False)
    original_index = data["index"].to_numpy()

    fold_bounds = np.array_split(np.arange(len(data)), n_splits)
    splits: list[tuple[np.ndarray, np.ndarray]] = []

    for val_pos in fold_bounds:
        val = data.iloc[val_pos]

        val_start = val["entry_date"].min()
        val_end = val["exit_date"].max()
        embargo_end = val_end + pd.Timedelta(days=embargo_days)

        train_mask = np.ones(len(data), dtype=bool)
        train_mask[val_pos] = False

        # Standard temporal purge:
        # remove train samples whose event window overlaps validation window.
        overlaps_val = (
            (data["entry_date"] <= val_end)
            & (data["exit_date"] >= val_start)
        )
        train_mask &= ~overlaps_val

        # Embargo:
        in_embargo = (
            (data["entry_date"] > val_end)
            & (data["entry_date"] <= embargo_end)
        )
        train_mask &= ~in_embargo

        if group_by is not None:
            val_groups = set(val[group_by].fillna("OTHER").astype(str))

            same_group = data[group_by].fillna("OTHER").astype(str).isin(val_groups)

            # Sector-specific purge only around validation event window.
            # This avoids removing all historical samples from the same sector.
            same_group_overlap = same_group & (
                (data["entry_date"] <= embargo_end)
                & (data["exit_date"] >= val_start)
            )

            train_mask &= ~same_group_overlap

        train_pos = np.flatnonzero(train_mask)

        splits.append((
            original_index[train_pos],
            original_index[val_pos],
        ))

    return splits
```

더 엄격한 버전은 sector별 embargo를 `val_start - embargo_days`까지 앞쪽으로 확장합니다.

```python
sector_window_start = val_start - pd.Timedelta(days=embargo_days)
sector_window_end = val_end + pd.Timedelta(days=embargo_days)
```

KR theme momentum이 강하면 이 버전을 추천합니다.

---

**Q8. 검증 접근**

추천: **D) All of above in sequence**, 단 promotion 판단의 우선순위는 다릅니다.

순서:

1. 기존 purged CV vs sector-aware purged CV 비교
2. leave-one-sector-out diagnostic
3. walk-forward backtest에서 ML threshold 적용 후 PnL 비교

성공 신호는 “CV AUC 상승”이 아닙니다. 오히려 sector-aware CV를 적용하면 AUC가 내려가는 게 정상일 수 있습니다. 기존 CV가 cross-sectional leakage로 과대평가되었을 가능성이 있기 때문입니다.

성공 기준:

```text
Primary:
- walk-forward matched-n PnL 개선
- max drawdown 또는 downside trade 감소
- live-like threshold에서 precision 개선

Secondary:
- sector-aware CV AUC가 기존 CV보다 크게 붕괴하지 않음
- leave-one-sector-out에서 특정 sector만 극단적으로 약하지 않음
```

복잡도 정당화 기준:

```text
AUC만 기준:
- sector-aware CV에서 AUC -0.01 이내면 acceptable
- AUC +0.01 이상이면 strong signal
- AUC -0.02 이하인데 PnL 개선도 없으면 reject

PnL 기준:
- matched-n PnL +3%p 이상 또는
- same n에서 win-rate +2%p 이상 또는
- drawdown -10% 이상 개선
```

Phase 6에서 AUC +0.0133인데 PnL -7.40%였으므로, Phase 7 promotion은 AUC보다 **matched-n PnL / precision / drawdown**을 우선해야 합니다.

---

**3. Implementation Roadmap**

**MVP: 1-2일**

목표: triple-barrier label이 기존 binary label보다 measurable signal을 주는지 확인.

구현 범위:

1. `dataset_builder.py`에 `label_mode="triple_barrier"` 추가
2. retroactive label computation 함수 추가
3. AI별 기본 `k_tp`, `k_sl`, `max_hold_days` config 추가
4. daily OHLCV path 조회 후 최초 barrier 판정
5. ambiguous는 SL-assumed로 처리하고 flag 저장
6. 기존 purged CV 그대로 사용
7. 기존 label vs triple-barrier label로 XGB/LGBM 비교

MVP 산출물:

```text
- tp_rate
- sl_rate
- timeout_rate
- ambiguous_rate
- missing_ohlcv_rate
- price_mismatch_rate
- CV AUC
- walk-forward matched-n PnL
```

MVP에서 sector grouping까지 넣지 않아도 됩니다. 먼저 label 품질을 확인해야 합니다.

---

**Full scope: 1-2주**

구현 범위:

1. triple-barrier labels materialized table 생성  
   예: `ml_trade_labels`
2. label audit report 생성
3. sector-aware purged CV 추가
4. leave-one-sector-out diagnostic 추가
5. AI별 hyperparameter grid search  
   단, 작은 grid만:

```text
StatisticalAI:
k_tp: [0.75, 1.0, 1.25]
k_sl: [0.75, 1.0]
max_hold: [2, 3]

HunterAI:
k_tp: [0.5, 0.75, 1.0]
k_sl: [0.5, 0.75, 1.0]
max_hold: [1]

SwingAI:
k_tp: [1.25, 1.5, 2.0]
k_sl: [1.0, 1.25]
max_hold: [7, 10, 12]

EmotionalAI:
k_tp: [1.0, 1.25, 1.5]
k_sl: [0.75, 1.0]
max_hold: [3, 5]
```

6. ambiguity sensitivity:
   - ambiguous = SL
   - ambiguous = drop
7. sector-aware vs normal purged CV comparison
8. final walk-forward matched-n backtest

---

**Production Promotion Gate**

Phase 6 결과를 보면 AUC 개선만으로 promote하면 안 됩니다.

추천 gate:

```text
Hard reject:
- matched-n PnL < baseline
- ambiguous_rate > 20% for that AI
- missing_ohlcv_rate > 5%
- positive label count < 100

Promote candidate:
- matched-n PnL +3%p 이상
- 또는 same-n precision +2%p 이상
- drawdown 악화 없음
- sector-aware CV AUC가 baseline 대비 -0.01 이상 붕괴하지 않음

Strong promote:
- matched-n PnL +5%p 이상
- precision +3%p 이상
- 최소 3개 walk-forward fold에서 일관 개선
```

AI별로 따로 promote해야 합니다. StatisticalAI가 통과했다고 EmotionalAI까지 같은 label mode를 쓰면 안 됩니다.

---

**Top 3 Critical Risks**

**1. HunterAI daily-bar label distortion**

HunterAI는 실제 45분 보유인데 일봉으로 라벨링합니다. 같은 날 TP/SL 동시 hit가 많으면 라벨이 “실제 전략 결과”가 아니라 “그날 변동성이 컸는가”를 학습할 위험이 큽니다.

Action:

```text
- HunterAI ambiguous_rate 별도 측정
- 15% 초과면 triple-barrier production 제외 검토
- max_hold_days=1 고정
- ambiguous=SL 기본, drop sensitivity 필수
```

**2. 작은 샘플에서 barrier 설정이 label imbalance를 만든다**

EmotionalAI 500개에서 TP label이 80개 이하로 떨어지면 모델은 사실상 confidence ranking을 못 배웁니다.

Action:

```text
- AI별 positive count 최소 100개 요구
- fold별 positive validation count 최소 20개 확인
- TP rate가 15% 미만 또는 70% 초과면 k_tp/k_sl 재조정
- 3-class 금지, binary만 사용
```

**3. sector/theme momentum leakage로 CV가 과대평가될 수 있다**

KR 시장은 같은 날짜의 반도체, 배터리 테마가 같이 움직입니다. 같은 주/월의 동일 sector trade가 train과 validation에 동시에 있으면 모델이 개별 신호 품질이 아니라 sector regime을 학습할 수 있습니다.

Action:

```text
- MVP 후 sector-aware purged CV 추가
- same sector + overlapping event window 제거
- leave-one-sector-out은 promotion 기준이 아니라 fragility diagnostic으로 사용
- 최종 판단은 walk-forward matched-n PnL
```

최종 권장 순서는 명확합니다: **먼저 binary triple-barrier 라벨을 retroactive로 만들고 label audit을 통과시킨 뒤, sector-aware purge를 추가**하세요. Phase 7에서 가장 큰 signal은 cross-sectional control보다 라벨 정의 개선에서 먼저 나올 가능성이 큽니다.
