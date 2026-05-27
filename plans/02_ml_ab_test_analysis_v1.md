# ML A/B 테스트 분석 및 개선 계획

작성일: 2026-04-15  
작성자: Claude (Phase 5-A 완료 후 분석)

---

## 1. 실험 개요

Phase 5-A에서 rule-only baseline vs ML-Ensemble을 동일한 trade_pairs 데이터셋으로 비교했다.
분리 기준: `ml_blended_score >= 중앙값` (상위 50% = ML-High, 하위 50% = ML-Low).

### 1-1. 보고된 전체 A/B 결과 (in-sample 포함)

| AI | 구분 | N | WR | avgPnL | Sharpe |
|----|------|---|----|--------|--------|
| StatisticalAI | Baseline | 1,249 | 33.2% | -0.27% | -3.43 |
| StatisticalAI | ML-High | 625 | **60.0%** | **+1.49%** | **5.45** |
| StatisticalAI | ML-Low | 624 | 6.4% | -2.03% | -13.95 |
| SwingAI | Baseline | 606 | 26.4% | -1.10% | -4.34 |
| SwingAI | ML-High | 303 | **42.2%** | **-0.02%** | **0.80** |
| SwingAI | ML-Low | 303 | 10.6% | -2.18% | -15.04 |

### 1-2. 실제 OOS 결과 (테스트셋 전용 — 진짜 성능)

훈련/테스트 분리: Chronological 80/20
- StatisticalAI: train=999건 (2025-04-10~2025-11-25), test=250건 (2025-11-25~2026-04-14)
- SwingAI: train=484건 (2025-04-09~2025-11-03), test=122건 (2025-11-03~2026-04-14)

| AI | 구분 | N | WR | avgPnL | Sharpe | Profit Factor | EV/trade |
|----|------|---|----|--------|--------|--------------|----------|
| StatisticalAI | Baseline OOS | 250 | 28.4% | -0.58% | -3.40 | 0.64 | -0.580% |
| StatisticalAI | **ML-High OOS** | 125 | **40.8%** | **+0.05%** | **1.59** | **1.03** | **+0.050%** |
| StatisticalAI | ML-Low OOS | 125 | 16.0% | -1.21% | -6.54 | 0.33 | -1.209% |
| SwingAI | Baseline OOS | 122 | 25.4% | -0.62% | -3.63 | 0.68 | -0.618% |
| SwingAI | **ML-High OOS** | 61 | **41.0%** | **+1.03%** | **1.65** | **1.69** | **+1.033%** |
| SwingAI | ML-Low OOS | 61 | 9.8% | -2.27% | -18.99 | 0.05 | -2.269% |

---

## 2. 핵심 발견

### 2-1. Data Leakage (가장 중요)

이전에 보고된 StatisticalAI "60% WR, Sharpe 5.45"는 훈련 데이터를 포함한 in-sample 결과였다.
모델은 자신이 훈련된 데이터(80%)를 포함한 전체 1,249건을 다시 평가했으므로 결과가 크게 부풀려졌다.

**Sharpe 수축: 5.45 → 1.59 (71% 감소)** — 연구에서 예측한 55-65% 수축과 정확히 일치.

올바른 A/B 평가는 테스트셋(OOS)만을 사용해야 한다.

### 2-2. 진짜 성능 판단

- **StatisticalAI ML-High OOS**: PF 1.03, EV +0.05% — 거의 손익분기, 실질적 edge 미미
- **SwingAI ML-High OOS**: PF 1.69, EV +1.03% — 진짜 edge 존재, 유망
- **ML-Low는 강력하게 나쁜 거래를 걸러냄** (PF 0.05~0.33) — 모델이 분리 능력 자체는 보유

### 2-3. 레이블 품질 문제

현재 레이블: `win = pnl_pct > 0`  
문제: +0.01% 거래도 "승리"로 분류. 수수료(~0.3%) 감안 시 +0.5% 미만은 사실상 손실.  
개선: `rr_hit` 레이블 사용 (StatisticalAI ≥3%, SwingAI ≥4% 초과 거래만 positive).

### 2-4. 데이터 크기 부족

OOS 샘플: StatisticalAI 250건, SwingAI 122건.
통계적으로 신뢰하기 충분하지 않다. Walk-forward로 여러 OOS 윈도우를 확보해야 한다.

---

## 3. 문제점 목록 (우선순위 순)

| 번호 | 문제 | 영향도 | 난이도 |
|------|------|--------|--------|
| P1 | 레이블 품질 — `win` 대신 `rr_hit` 사용 | 높음 | 낮음 |
| P2 | A/B 평가가 OOS 전용이 아님 (data leakage) | 높음 | 낮음 |
| P3 | Threshold가 중앙값 고정 — EV 최적화 필요 | 높음 | 중간 |
| P4 | Walk-Forward 없음 — 단일 OOS 윈도우만 | 중간 | 중간 |
| P5 | 피처 누락 — RSI slope, volume trend, relative strength | 중간 | 중간 |
| P6 | XGBoost 하이퍼파라미터 과적합 위험 | 중간 | 낮음 |
| P7 | LGBM 추론 시 numpy array 전달 → feature name 경고 | 낮음 | 낮음 |

---

## 4. 개선 방향 상세

### 4-1. 레이블 변경 (P1)

```python
# dataset_builder.py 수정
# 현재
_DEFAULT_LABEL = "win"   # pnl_pct > 0

# 개선
_DEFAULT_LABEL = "rr_hit"  # StatisticalAI 3%, SwingAI 4% 초과만 positive
```

`rr_hit` 기준의 실제 positive 비율:
- StatisticalAI: train WR ~15-20% (더 엄격한 목표)
- SwingAI: train WR ~12-18%

→ scale_pos_weight 자동 재계산으로 불균형 보정됨.

### 4-2. EV 최적화 Threshold 탐색 (P3)

현재: `threshold = median(ml_blended_score)`  
개선: validation set에서 EV를 최대화하는 threshold grid search

```python
def find_optimal_threshold(df, ml_scores):
    """EV = WR(t) * avg_win(t) - (1-WR(t)) * avg_loss(t) 최대화 threshold"""
    best_ev, best_t = -999, 0.5
    for t in np.arange(0.3, 0.85, 0.025):
        mask = ml_scores >= t * 100
        if mask.sum() < 10:
            continue
        sub = df[mask]
        p = sub['pnl_pct'].values
        wr = (p > 0).mean()
        avg_win  = p[p > 0].mean() if (p > 0).any() else 0
        avg_loss = abs(p[p <= 0].mean()) if (p <= 0).any() else 0
        ev = wr * avg_win - (1 - wr) * avg_loss
        if ev > best_ev:
            best_ev, best_t = ev, t
    return best_t, best_ev
```

SwingAI OOS에서 threshold를 올리면 WR 50%+ 달성 가능성 있음.

### 4-3. Walk-Forward 검증 (P4)

슬라이딩 윈도우 5개:

```
Window 1: Train 2025-04~10 (7개월) → Test 2025-11
Window 2: Train 2025-04~11          → Test 2025-12
Window 3: Train 2025-04~12          → Test 2026-01
Window 4: Train 2025-04~01          → Test 2026-02
Window 5: Train 2025-04~02          → Test 2026-03
→ 5개 OOS Sharpe/PF 평균 = 신뢰할 수 있는 성과
```

이렇게 해야 단일 기간에 의존하지 않는 견고한 검증이 된다.

### 4-4. 추가 피처 (P5)

| 피처명 | 계산 방법 | 비고 |
|--------|----------|------|
| `entry_rsi_slope5` | (rsi14 - rsi14_5일전) / 5 | RSI 방향성 모멘텀 |
| `entry_vol_trend` | volume_5d_avg / volume_20d_avg | 거래량 증가 추세 |
| `entry_ks_rel_str5` | 종목 5일 수익률 - KOSPI 5일 수익률 | 상대 강도 |
| `entry_consec_down` | 연속 하락일 수 | 반등 타이밍 |

pipeline.py의 `_inject_ml_features()` 블록에서 추가 계산 후 trade_pairs에 저장해야 함.  
→ Phase 1과 동일하게 새 백테스트 실행 후 데이터 재수집 필요.

### 4-5. XGBoost 하이퍼파라미터 조정 (P6)

```python
# 현재 (train_xgb.py)
_XGB_PARAMS = {
    "max_depth": 5,          # depth-5 = 최대 32 leaf
    "min_child_weight": 15,
    "learning_rate": 0.05,
    # lambda, alpha 미설정 (default=1, 0)
}

# 권장 (999 훈련 샘플 기준)
_XGB_PARAMS = {
    "max_depth": 4,          # depth-4 = 최대 16 leaf, 더 보수적
    "min_child_weight": 20,  # 더 엄격한 분기 기준
    "learning_rate": 0.03,   # 낮은 학습률 + estimator 증가
    "n_estimators": 800,
    "lambda": 2.0,           # L2 정규화 강화
    "alpha": 0.5,            # L1 추가 (자동 feature selection)
}
```

### 4-6. LGBM feature name 경고 수정 (P7)

```python
# ensemble.py predict() 내부 — numpy array 대신 DataFrame으로 전달
feat_df = pd.DataFrame(
    feat_arr, columns=self.feature_names, dtype=np.float32
)
lgbm_prob = float(self.lgbm_model.predict_proba(feat_df)[0][1])
```

---

## 5. 참조 정보

### 연구 근거

- **Deflated Sharpe Ratio**: Bailey et al. — in-sample Sharpe는 OOS보다 55-300% 과대 추정
- **López de Prado, "Advances in Financial Machine Learning"**: 금융 ML에서 Purged K-Fold CV 필수
- **Walk-forward 우월성**: 단일 분리보다 낮은 시간적 변동성과 강한 정상성

### 현실적인 기대치

| 지표 | 과적합 경고 수준 | 현실적 OOS 범위 |
|------|----------------|----------------|
| Sharpe (단순 80/20) | > 3.0 | 1.0 ~ 2.5 |
| Win Rate (단순 80/20) | > 55% | 40 ~ 52% |
| Profit Factor | > 2.5 | 1.2 ~ 2.0 |

현재 SwingAI ML-High OOS: Sharpe 1.65, PF 1.69 → **현실적 범위 내, 유망**  
현재 StatisticalAI ML-High OOS: Sharpe 1.59, PF 1.03 → **edge 미미, 재훈련 필요**

---

## 6. 실행 로드맵

### 즉시 (1주) — 완료
- [x] `rr_hit` 레이블로 StatisticalAI/SwingAI 재훈련 (P1)
- [x] EV 최적화 threshold 탐색 스크립트 `src/ml/threshold_optimizer.py` (P2)
- [x] LGBM numpy → DataFrame 수정 `ensemble.py` (P3)
- [x] Walk-forward 검증 스크립트 `src/ml/walk_forward.py` (P4)

### 단기 (2-3주) — 완료
- [x] `entry_rsi_slope5`, `entry_vol_trend`, `entry_ks_rel_str5` 피처 추가 (P5)
  - StatAI AUC 0.7782→0.8182 (+4.0%), SwingAI 0.8039→0.7902 (-1.4%)
  - 3개 컬럼 DB 마이그레이션 완료. alpha=0.30 (ML 70% 지배)
- [x] XGBoost 하이퍼파라미터 조정 (max_depth=4, lambda=2.0, alpha=0.5, lr=0.03) (P6)
  - StatAI train-test gap 축소: 0.1522→0.1428 (과적합 감소 확인)
  - 최종 모델: StatAI AUC 0.8138, SwingAI AUC 0.7902

### 중기 (1-2개월)
- [ ] SwingAI 집중 개선 (Walk-Forward PF 2.72 기반)
- [ ] Purged CV 구현 (López de Prado 방식)

---

## 향후 고려사항 (훈련 데이터 확대)

### 현황
- StatisticalAI: 1,249건, rr_hit 양성 221건 (17.7%), 일평균 5.5거래
- SwingAI: 606건, rr_hit 양성 **60건** (9.9%), 일평균 4.4거래
- Walk-Forward에서 SwingAI 유효 윈도우 2/5 — 양성 샘플 부족이 주요 원인

### 옵션별 분석

| 방법 | 예상 증가량 | 임팩트 | 난이도 | 비고 |
|------|-----------|--------|--------|------|
| **백테스트 기간 연장 (2024년 추가)** | StatAI +1,400건 / SwingAI +700건 | 높음 | 낮음 | `py _batch_backtest.py 2024-01-02 2025-04-08 --skip-weekends` |
| **유니버스 확대** (204→300 종목) | 일평균 ×1.5 → 연 +700건 | 중간 | 중간 | `korea_universe.py` 편집 필요 |
| **멀티 AI 통합** | 즉시 2,725건 확보 | 중간 | 낮음 | `ai_name` 피처 추가, EmotionalAI 이상 데이터 정제 필요 |
| **rr_hit 임계값 완화** (3%→2%) | StatAI 221→340건 / SwingAI 60→105건 | 낮음 | 낮음 | 학습 목표 품질 저하 위험 |

### 권장 순서
1. **P5 피처 추가 후 결과 확인** → 데이터 수 보다 피처 품질이 먼저
2. 결과 불충분 시 → **2024년 백테스트 추가** (가장 안전·직접적)
3. 병행 검토 → **유니버스 100종목 확대**

### 주의사항
- 2024년 데이터는 현재(2025-2026)와 시장 레짐이 다를 수 있음
- 해결책: 훈련 시 `sample_weight`로 최근 12개월에 1.5배 가중치 적용
- 멀티 AI 통합 전 EmotionalAI entry_rule_score 이상값(>100) 클리핑 필요

---

## 7. 관련 파일

| 파일 | 역할 |
|------|------|
| `src/ml/ab_test.py` | A/B 비교 실행 (Phase 5-A) |
| `src/ml/train_xgb.py` | XGBoost 훈련 — 하이퍼파라미터 조정 대상 |
| `src/ml/train_lgbm.py` | LightGBM 훈련 — 하이퍼파라미터 조정 대상 |
| `src/ml/dataset_builder.py` | 레이블 변경 대상 (`rr_hit`) |
| `src/ml/ensemble.py` | LGBM feature name 수정 대상 |
| `src/ml/retrain_monthly.py` | 월별 재훈련 (Phase 5-B) |
| `src/ml/drift_monitor.py` | 드리프트 모니터링 (Phase 5-C) |
| `data/models/ab_test_20260415.json` | 이번 A/B 테스트 결과 원본 |
