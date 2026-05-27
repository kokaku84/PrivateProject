# ML Phase 6 Step 2 Plan Review — Codex Consultation

**Date:** 2026-05-17  
**Topic:** z-score feature ML retraining plan for 4 new features  
**Method:** Codex CLI (read-only, full-auto)  
**Tokens used:** 13,438

---

## Q1 — Data Source Choice (val_p6 only vs combined val_p5+val_p6)

**Verdict: PRIMARY = val_p6 (952 trades) only. Combined = sensitivity check only.**

val_p5의 z=0은 "feature가 없었음"을 뜻하는 sentinel이고, val_p6의 z=0은 정상 평균 신호다. 합치면 모델이 0을 시장 신호와 결측 표식으로 동시에 학습하는 phase/version artifact가 생긴다.

Combined를 쓸 경우 조건:
- val_p5의 4개 z-score 컬럼을 0이 아닌 NaN으로 변환
- 최종 배포 결정은 P6-only 결과 기준
- combined는 sensitivity check 전용

---

## Q2 — Feature Placement (_CORE vs _CONDITIONAL)

**Verdict: 4개 모두 _CONDITIONAL_FEATURES에 추가. Sentinel(-9) 사용 금지.**

80~81% fill인 KRX flow feature를 _CORE에 넣으면 데이터 품질 정책 위반.  
XGBoost/LightGBM은 NaN을 native missing으로 처리하고 missing direction을 학습한다.

- `entry_retail_flow_z20`, `entry_foreign_flow_z20`, `entry_retail_chase_pressure`: conditional, fill threshold 0.75~0.80
- `entry_gap_reversal_z60`: fill 100%이나 outlier 문제로 conditional 또는 별도 clip 후 처리
- missing은 NaN 유지, sentinel 0이나 -9 사용 금지

---

## Q3 — Sample Size & Overfitting Risk

**Verdict: 4개 feature 추가 자체는 큰 문제 아님. Valid window 수 부족이 더 큰 위험.**

StatAI(2 windows), SwingAI(1 window)는 AUC 판단력이 약하다.

권장 완화책:
- Feature ablation 필수: baseline / flow-z only / gap-z only / all 4
- fold별 AUC 개별 검토 (평균만 보지 말 것)
- +0.015 개선이 1개 fold의 우연한 점프인지 확인
- XGB: max_depth 낮춤, min_child_weight 높임, subsample/colsample/reg_lambda 강화
- LGBM: num_leaves 감소, min_data_in_leaf 증가, feature_fraction/bagging_fraction
- valid window 3개 미만 AI는 "deployable evidence 부족"으로 표시
- 80-sample minimum per fold 기준 유지

---

## Q4 — Outlier Handling (entry_gap_reversal_z60)

**Verdict: [-5, +5] 고정 clip 적용. 모든 z-score feature에 동일 적용.**

+96.84 같은 값은 denominator가 작거나 regime 불안정으로 인한 이상 계산 결과일 가능성 높음.  
Small dataset에서 rare split 유발 → 성능 저하 위험.

- 모든 z-score에 fixed clip [-5, +5] 또는 보수적으로 [-6, +6]
- quantile-based winsorization은 fold leakage 위험 — 고정 clip이 더 단순하고 재현성 좋음
- raw 값은 DB에 보존, ML 입력에는 clipped 값 사용

---

## Q5 — AI Scope for Retraining

**Verdict: Offline retrain 전부 가능. Deploy는 champion/challenger 방식으로 AI별 선택.**

| AI | 추천 | 이유 |
|----|------|------|
| StatisticalAI | retrain 우선 | baseline 0.5246, 개선 여지 최대 |
| HunterAI | retrain 하되 자동교체 금지 | 0.6002로 이미 양호, 기존 모델 유지가 default |
| SwingAI | exploratory만 | sample/window 부족, deploy 근거 약함 |
| EmotionalAI | 별도 처리 (Q6 참조) | — |

배포 기준: AUC≥0.56 + baseline+0.015 + fold degradation 없음 + P6-only 개선 확인.  
Combined에서만 개선되는 모델은 배포 금지.

---

## Q6 — EmotionalAI Special Case

**Verdict: Positive count 기준 충족 전까지 retraining/deploy skip. Option (a) 추천.**

- (a) skip retraining: 추천
- (b) 다른 AI trades augmentation: 비추천 (domain shift, label 관계 불일치)
- (c) single non-walk-forward model: 연구용 가능, 배포 근거 부족

최소 positive 기준:
- 절대 최소: 50개 이상
- 권장 최소: 100개 이상
- Purged K-Fold 기준: 각 fold에 positive 10~20개 이상
- 5-fold 기준: 전체 positive 75~100개 이상

---

## Codex Final Recommendation — Execution Order

1. 4개 feature를 `_CONDITIONAL_FEATURES`에 추가
2. missing은 NaN 유지, sentinel(-9/fake zero) 사용 금지
3. z-score 입력은 [-5, +5] clip
4. P6-only로 baseline vs all-features vs ablation walk-forward 비교
5. combined P5+P6는 val_p5 z를 NaN 처리한 보조 실험으로만 사용
6. AI별 champion/challenger 배포. HunterAI는 명확히 이길 때만 교체
7. EmotionalAI는 positive count 기준 충족 전까지 retrain 배포 제외

**핵심**: feature가 추가됐다는 이유만으로 전체 모델을 교체하지 않는다. 성공 기준은 marginal AUC 최대화가 아니라, z-score feature가 phase artifact나 leakage 없이 반복적으로 유효한지 확인하는 것.
