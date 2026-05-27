# ML 분류기 통합 개발 계획 v2
# XGBoost / LightGBM 앙상블 — 규칙+ML 하이브리드 스코어링

> 최초 작성: 2026-04-08 (v1)
> v2 개정: 2026-04-09 — 전면 검토 반영 (버그 수정 3건, 피처 4종 추가, 설계 결정 2건, 하이퍼파라미터 재산정)

---

## 배경 및 목표

현재 4개 AI 전략(Statistical/Swing/Hunter/Emotional)은 모두 **수작업 가중합 공식**으로 점수를 계산한다.
피처 간 비선형 상호작용(예: RSI 낮을 때 + 거래량 급증 + CCI 과매도 동시 발생)을 공식이 포착하지 못한다.

**목표**: XGBoost/LightGBM으로 피처 비선형 상호작용을 학습하여 진입 정확도를 높인다.
방식은 **Option B — 앙상블(규칙 + ML)**: 기존 handcrafted 점수를 버리지 않고
`final_score = α × rule_score + (1-α) × ml_score` 형태로 결합한다.

---

## v2 주요 변경 사항 (v1 대비)

| 항목 | v1 | v2 |
|------|----|----|
| `entry_weekday` 버그 | `datetime.date.today().weekday()` | `fill_record.entry_date.weekday()` |
| Phase 0-C 타이밍 명시 | 미명시 | Phase 1 이전 반드시 완료 강제화 |
| 피처 수 | 16개 | 21개 (+5: foreign_ratio, inst_ratio, vix_regime, weekly_rsi, sector_rel_5d) |
| `rr_hit` 임계값 | 3.0% 고정 | AI별 차등 (Hunter 1.5% / Statistical 3.0% / Swing 4.0%) |
| HunterAI Phase 4 | 미정 | 제외 결정 (규칙만으로 충분, 45분 보유로 레이블 노이즈 높음) |
| EmotionalAI Phase 4 | "별도 판단 또는 제외" | Phase 3까지 제외, AUC 확인 후 재결정 |
| 샘플 수 기준 | ~650건/AI (6개월) | ~1,300건/AI (1년, 2025-04-09~2026-04-08) |
| XGBoost 단조성 제약 | 없음 | `entry_rule_score` 단조증가 제약 추가 |
| PER/PBR 피처 | 무조건 포함 | 채움률 70% 미만 시 제거 (Phase 2-A에서 판단) |
| `src/ml/` 인프라 | 없음 | Phase 0 착수 전 디렉터리 생성 명시 |

---

## 전체 구현 순서 (의존성 그래프)

```
Phase 0: 전처리 (필수, 먼저 완료 — 순서 엄수)
    Task 0-PRE  디렉터리 생성   — src/ml/, data/models/, notebooks/
    Task 0-A    DB 스키마 확장  — trade_pairs에 진입 시점 지표 컬럼 추가 (21개)
    Task 0-B    Pipeline 수정   — BUY 체결 시 indicator_cache → DB 저장
    Task 0-C    슬리피지 현실화 — 5 bps → 15 bps  ★ Phase 1 이전 반드시 완료

Phase 1: 데이터 수집
    Task 1    1년 백테스트    — 2025-04-09 ~ 2026-04-08 실행 (스냅샷 배치 완료 후)

Phase 2: 피처 엔지니어링
    Task 2-A  피처 추출기     — src/ml/feature_extractor.py (채움률 검증 포함)
    Task 2-B  데이터셋 빌더   — src/ml/dataset_builder.py
    Task 2-C  EDA 노트북      — notebooks/eda_trade_pairs.ipynb

Phase 3: 모델 훈련
    Task 3-A  XGBoost 훈련    — src/ml/train_xgb.py (단조성 제약 포함)
    Task 3-B  LightGBM 훈련   — src/ml/train_lgbm.py
    Task 3-C  앙상블 결합기   — src/ml/ensemble.py

Phase 4: 전략 통합 (StatisticalAI + SwingAI만)
    Task 4-A  StatisticalAI 앙상블 통합
    Task 4-B  SwingAI 앙상블 통합
    Task 4-C  모델 로더/관리  — src/ml/model_registry.py
    [보류]    HunterAI        — 규칙 기반 유지 (45분 보유, 레이블 노이즈 과다)
    [보류]    EmotionalAI     — AUC 확인 후 v3에서 결정

Phase 5: 검증 및 모니터링
    Task 5-A  A/B 백테스트 비교
    Task 5-B  월별 재훈련 스크립트
    Task 5-C  피처 드리프트 모니터링
```

---

## Phase 0: 전처리 — 디렉터리·DB·Pipeline·슬리피지

### Task 0-PRE: 디렉터리 생성

```bash
mkdir -p src/ml
mkdir -p data/models
mkdir -p notebooks
touch src/ml/__init__.py
```

---

### Task 0-A: `trade_pairs` 테이블 스키마 확장

**파일**: `src/data/database_manager.py`
**위치**: `_init_schema()` 내 trade_pairs DDL

추가할 컬럼 (진입 시점 지표 스냅샷, 총 21개):

```sql
-- ── 기술 지표 (indicator_cache 기준) ─────────────────────────────
entry_rsi14      REAL NOT NULL DEFAULT -1.0,  -- RSI-14 [0,100]; -1=미기록
entry_cci14      REAL NOT NULL DEFAULT 0.0,   -- CCI-14 [±∞]
entry_atr_pct    REAL NOT NULL DEFAULT 0.0,   -- ATR% [0.01~0.08]
entry_bb_pct     REAL NOT NULL DEFAULT 0.5,   -- Bollinger %B [0,1]
entry_macd_hist  REAL NOT NULL DEFAULT 0.0,   -- MACD 히스토그램 (KRW)
entry_ma20_dist  REAL NOT NULL DEFAULT 0.0,   -- (close-MA20)/MA20 × 100

-- ── 전략 시그널 (score_with_breakdown 기준) ───────────────────────
entry_align_s    REAL NOT NULL DEFAULT 0.5,   -- MA 정배열 [0,1]
entry_macd_s     REAL NOT NULL DEFAULT 0.5,   -- MACD 시그널 [0,1]
entry_vol_ratio  REAL NOT NULL DEFAULT 1.0,   -- 거래량 배수 (today/avg10)
entry_weekly_tf  REAL NOT NULL DEFAULT 0.5,   -- 주봉 TF 정렬 [0,1]
entry_monthly_tf REAL NOT NULL DEFAULT 0.5,   -- 월봉 TF 정렬 [0,1]

-- ── 시장 컨텍스트 ─────────────────────────────────────────────────
entry_global_idx REAL NOT NULL DEFAULT 1.0,   -- US 시장 감성 [0.8~1.2]
entry_sector_s   REAL NOT NULL DEFAULT 0.5,   -- KR 섹터 감성 [0,1]
entry_vix_proxy  REAL NOT NULL DEFAULT 20.0,  -- VKOSPI [15~35]
entry_vix_regime INTEGER NOT NULL DEFAULT 1,  -- 0=저변동<15, 1=보통15~25, 2=고변동25~35, 3=극단>35

-- ── 수급 지표 (investor_flow 스냅샷 기준) ────────────────────────
entry_foreign_ratio REAL NOT NULL DEFAULT -1.0, -- 외국인 매수비율 [0,1]; -1=미수집
entry_inst_ratio    REAL NOT NULL DEFAULT -1.0, -- 기관 매수비율 [0,1]; -1=미수집

-- ── 주봉 기술 지표 (WeeklyLoader 기준) ───────────────────────────
entry_weekly_rsi    REAL NOT NULL DEFAULT -1.0, -- 주봉 RSI-14 [0,100]; -1=미기록
entry_sector_rel_5d REAL NOT NULL DEFAULT 0.0,  -- 종목 5d수익-섹터ETF 5d수익 (%)

-- ── 밸류에이션 (fundamental_cache 기준, 미수집=-1) ────────────────
entry_per        REAL NOT NULL DEFAULT -1.0,   -- PER (-1=미수집)
entry_pbr        REAL NOT NULL DEFAULT -1.0,   -- PBR (-1=미수집)

-- ── 원시 규칙 점수 ────────────────────────────────────────────────
entry_rule_score REAL NOT NULL DEFAULT 0.0,   -- handcrafted raw score [0,100]
```

**마이그레이션**: `_init_schema()` 내 `_migrate_trade_pairs()` 헬퍼로 `ALTER TABLE ADD COLUMN` 실행. 기존 레코드는 DEFAULT 값으로 채워짐.

---

### Task 0-B: Pipeline — BUY 체결 시 지표 DB 저장

**파일**: `src/engine/pipeline.py`
**수정 위치**: `run_session()` 내 ExecutionSimulator 체결 처리 직후

현재 흐름:
```python
fill_records = execution_sim.execute(...)      # Step 6
portfolio_ledger.record(fill_records)          # Step 7
```

수정 후:
```python
fill_records = execution_sim.execute(...)      # Step 6
_inject_ml_features(fill_records, global_ctx, signal_map)  # ← 신규
portfolio_ledger.record(fill_records)          # Step 7
```

`_inject_ml_features()` 로직:
1. BUY 체결 레코드만 필터
2. `global_ctx.indicator_cache[ticker]` → entry_rsi14, cci14, atr_pct, bb_pct, macd_hist, ma20_dist
3. 해당 AI의 ScoreBreakdown → entry_rule_score, entry_align_s, entry_macd_s, entry_weekly_tf, entry_monthly_tf, entry_vol_ratio
4. `global_ctx` → entry_global_idx, entry_sector_s, entry_vix_proxy
5. `entry_vix_regime` 파생: `int(pd.cut([vix_proxy], [0,15,25,35,999], labels=[0,1,2,3])[0])`
6. `snapshot_store.load_investor_flow(entry_date_str)` → entry_foreign_ratio, entry_inst_ratio
7. WeeklyLoader 캐시 → entry_weekly_rsi, entry_sector_rel_5d (섹터 ETF 수익률과 차분)
8. `global_ctx.fundamental_data[ticker]` → entry_per, entry_pbr
9. `db_manager.update_trade_pair_features(ticker, ai_name, entry_date, features_dict)` 호출

`signal_map` 전달: `generate_signals()` 반환 ScoreBreakdown을 `{(ai_name, ticker): ScoreBreakdown}` dict로 pipeline에서 유지.

---

### Task 0-C: 슬리피지 현실화 ★ Phase 1 이전 반드시 완료

**파일**: `src/engine/execution_simulator.py`
**현재**: `SLIPPAGE_BPS = 5` (고정 5 bps)
**변경**: 조건부 슬리피지

```python
_SLIPPAGE_DEFAULT_BPS = 15   # KRX 평균
_SLIPPAGE_SMALLCAP_BPS = 25  # 당일 거래대금 < 10억원 소형주

def _calc_slippage_bps(ticker: str, volume: int, close: float) -> int:
    daily_turnover = volume * close  # 원
    return _SLIPPAGE_SMALLCAP_BPS if daily_turnover < 1_000_000_000 else _SLIPPAGE_DEFAULT_BPS
```

> ⚠️ **경고**: 이 변경 이전에 Phase 1 배치를 실행하면 5 bps 기준으로 레이블이 생성되어
> 훈련/추론 분포가 불일치한다. Phase 0 전체가 완료된 후에만 Phase 1을 실행할 것.

---

## Phase 1: 1년 백테스트 데이터 수집

### Task 1: 배치 백테스트 실행

> **전제 조건**: Task 0-A~C 완료 + 스냅샷 배치 2개 완료 (2025-04-09~2026-04-08)

```bash
# 스냅샷 배치 완료 확인
py -X utf8 -c "from src.data.snapshot_store import list_snapshot_dates; d=list_snapshot_dates(); print(f'스냅샷 {len(d)}일: {d[0]}~{d[-1]}')"

# 1년 백테스트 실행
py -X utf8 _batch_backtest.py 2025-04-09 2026-04-08 --skip-weekends
```

**예상 실행 시간**: ~252거래일 × 5~10분/일 = 21~42시간 (주말 이틀 분할 실행 권장)
**예상 산출물**: AI당 약 1,300건 completed trade_pairs (4 AI × 1,300 = 5,200건)
**저장 경로**: `data/{오늘날짜}/backtest/backtest_batch_report.json`

---

## Phase 2: 피처 엔지니어링

### Task 2-A: 피처 추출기 (`src/ml/feature_extractor.py`)

trade_pairs DB → ML 피처 행렬 변환.

```python
class FeatureExtractor:
    # PER/PBR 채움률 임계값 — 미만이면 해당 피처 제거
    _FILL_RATE_THRESHOLD = 0.70

    def extract(self, ai_name: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        trade_pairs 테이블에서 완결된 거래 로드.
        진입 시점 지표 컬럼 + 레이블(pnl_pct, win, rr_hit) 반환.

        Returns: DataFrame with columns:
            기술 지표: entry_rsi14, entry_cci14, entry_atr_pct, entry_bb_pct,
                      entry_macd_hist, entry_ma20_dist
            전략 시그널: entry_align_s, entry_macd_s, entry_vol_ratio,
                        entry_weekly_tf, entry_monthly_tf
            시장 컨텍스트: entry_global_idx, entry_sector_s,
                          entry_vix_proxy, entry_vix_regime
            수급: entry_foreign_ratio, entry_inst_ratio
            주봉: entry_weekly_rsi, entry_sector_rel_5d
            밸류에이션: entry_per*, entry_pbr*  (* 채움률 검증 후 결정)
            규칙 점수: entry_rule_score
            파생 피처: entry_weekday (0=Mon~4=Fri), per_bucket, rsi_cci_cross
            레이블: pnl_pct (회귀), win (이진: pnl_pct>0)
                   rr_hit (이진: AI별 TP 임계값 초과 여부)
        """

    def _validate_fill_rates(self, df: pd.DataFrame) -> list[str]:
        """
        PER/PBR 등 결측 가능 피처의 채움률 확인.
        채움률 < 70%인 피처는 경고 후 제거 목록 반환.
        """
        sparse = []
        for col in ["entry_per", "entry_pbr", "entry_foreign_ratio",
                    "entry_inst_ratio", "entry_weekly_rsi"]:
            valid = (df[col] != -1.0).mean()
            if valid < self._FILL_RATE_THRESHOLD:
                logger.warning(f"[FeatureExtractor] {col} 채움률 {valid:.1%} < 70% → 제거")
                sparse.append(col)
        return sparse
```

**파생 피처**:
- `entry_weekday`: 요일 (0=월, 4=금) — **반드시 `fill_record.entry_date.weekday()` 기준으로 DB 저장**
- `per_bucket`: PER 구간 범주형 (0=가치<10, 1=보통10~20, 2=성장20~40, 3=고평가>40)
- `rsi_cci_cross`: RSI<50 AND CCI<-80 동시 조건 불리언 (평균회귀 복합 신호)

**`rr_hit` 레이블 AI별 임계값**:
| AI | 보유기간 | rr_hit 임계값 |
|----|---------|--------------|
| StatisticalAI | 1~3일 | pnl_pct > 3.0% |
| SwingAI | 5~10일 | pnl_pct > 4.0% |
| HunterAI | ~45분 | pnl_pct > 1.5% |
| EmotionalAI | 미정 | (Phase 3 이후 결정) |

---

### Task 2-B: 데이터셋 빌더 (`src/ml/dataset_builder.py`)

```python
class DatasetBuilder:
    def build(self, df: pd.DataFrame, ai_name: str) -> TrainTestSplit:
        """
        Chronological 80/20 split (look-ahead bias 방지 — random split 절대 금지).

        전략별 피처 강조:
          - StatisticalAI: 평균회귀 피처 (rsi, cci, bb_pct, rsi_cci_cross)
          - SwingAI: 추세 피처 (align_s, weekly_tf, monthly_tf, weekly_rsi, sector_rel_5d)
          - HunterAI: 모멘텀 피처 (vol_ratio, ma20_dist) — 훈련 데이터는 생성하되 통합 보류
          - EmotionalAI: Phase 3 이후 결정 — 현재 데이터셋만 분리 저장

        Returns: TrainTestSplit(X_train, X_test, y_train, y_test, feature_names, removed_features)
        """
```

---

### Task 2-C: EDA 노트북 (`notebooks/eda_trade_pairs.ipynb`)

- 전략별 승률·평균수익 분포
- 피처별 상관관계 히트맵
- 시간 추세 (월별 승률 변화)
- 채움률 대시보드 (21개 피처 × 4 AI)
- 피처 중요도 사전 확인 (t-test, mutual information)
- 수급 피처(foreign_ratio, inst_ratio) 승률 구간별 분석

---

## Phase 3: 모델 훈련

### Task 3-A: XGBoost 훈련 (`src/ml/train_xgb.py`)

샘플 수 ~1,300건/AI 기준으로 하이퍼파라미터 조정.

```python
xgb_params = {
    "objective":           "binary:logistic",
    "eval_metric":         "auc",
    "max_depth":           5,
    "learning_rate":       0.05,
    "n_estimators":        500,          # v1의 300 → 500 (샘플 2배)
    "subsample":           0.8,
    "colsample_bytree":    0.8,
    "min_child_weight":    15,           # v1의 10 → 15 (샘플 2배)
    "early_stopping_rounds": 40,
    # ── 단조성 제약 ─────────────────────────────────────────────────
    # entry_rule_score: 높을수록 승률이 높아야 한다는 사전 지식 주입.
    # 소규모 데이터에서 모델이 rule_score를 역방향 학습하는 사고 방지.
    "monotone_constraints": {"entry_rule_score": 1},
}

# 검증: TimeSeriesSplit (k=5) — 미래 데이터 누수 방지
tscv = TimeSeriesSplit(n_splits=5)

# 저장 경로: data/models/xgb_{ai_name}_{YYYYMM}.pkl
```

**출력**:
- 모델 pickle 파일
- SHAP feature importance 차트 (`data/models/shap_{ai_name}.png`)
- 검증 AUC, Precision, Recall, F1 로그
- 최적 α 값 (`data/models/alpha_{ai_name}_{YYYYMM}.json`) — 그리드 서치 결과 저장

---

### Task 3-B: LightGBM 훈련 (`src/ml/train_lgbm.py`)

```python
lgbm_params = {
    "objective":         "binary",
    "metric":            "auc",
    "num_leaves":        31,
    "learning_rate":     0.05,
    "n_estimators":      500,            # v1의 300 → 500
    "feature_fraction":  0.8,
    "bagging_fraction":  0.8,
    "bagging_freq":      5,
    "min_data_in_leaf":  20,             # v1의 15 → 20 (샘플 2배)
    "early_stopping_round": 40,
    "monotone_constraints": [1 if f == "entry_rule_score" else 0
                             for f in feature_names],  # 단조성 제약
    "verbose": -1,
}

# 저장 경로: data/models/lgbm_{ai_name}_{YYYYMM}.pkl
```

---

### Task 3-C: 앙상블 결합기 (`src/ml/ensemble.py`)

```python
class MLEnsemble:
    """
    Rule-based score + ML probability → 최종 앙상블 점수.

    alpha: rule 가중치 (초기값 0.60, 검증셋 AUC 최대화 그리드 서치로 최적화)
    ML 점수: predict_proba()[:, 1] × 100 (승률 → 0~100)
    최종:   clip(α × rule_score + (1-α) × ml_score, 0, 100)
    """
    feature_names: list[str]   # 훈련 시 피처 목록 저장 — 추론 시 호환성 검증용

    def predict(self, rule_score: float, features: dict) -> float:
        # features 키 검증 (훈련/추론 피처 불일치 방어)
        missing = set(self.feature_names) - set(features.keys())
        if missing:
            logger.warning(f"[MLEnsemble] 피처 누락: {missing} — 기본값 대체")

        xgb_prob  = self.xgb_model.predict_proba([features_arr])[0][1]
        lgbm_prob = self.lgbm_model.predict_proba([features_arr])[0][1]
        ml_score  = (xgb_prob * 0.5 + lgbm_prob * 0.5) * 100.0
        return float(np.clip(self.alpha * rule_score + (1 - self.alpha) * ml_score, 0.0, 100.0))

    def load(self, ai_name: str, model_date: str) -> None:
        """data/models/{xgb,lgbm}_{ai_name}_{YYYYMM}.pkl 로드."""
        ...
```

**alpha 최적화**: 검증셋에서 AUC 최대화하는 α 그리드 서치 (0.3~0.9, step 0.05).
최적 α는 `data/models/alpha_{ai_name}_{YYYYMM}.json`에 저장, ModelRegistry가 자동 로드.

---

## Phase 4: 전략 통합 (StatisticalAI + SwingAI)

> HunterAI는 45분 보유 특성상 레이블 노이즈가 과다하고 규칙 기반으로도 충분한 성능을 내므로 **통합 보류**.
> EmotionalAI는 Phase 3 완료 후 StatisticalAI/SwingAI AUC 결과를 보고 v3에서 결정.

### Task 4-A: StatisticalAI 앙상블 통합

**파일**: `src/strategies/statistical.py`
**위치**: `score_with_breakdown()` 공식 계산 직후

```python
# 기존 handcrafted raw score
raw = (0.45 * price_action_s + 0.15 * rsi_s + 0.15 * vol_s + 0.25 * _cci_s) * 100.0

# ML 앙상블 오버라이드 (모델 로드 성공 시)
if self._ml_ensemble is not None:
    _entry_date = _today  # 진입 날짜 기준 (오늘이 아닌 시뮬레이션 날짜)
    _ml_features = {
        "entry_rsi14":         bd.rsi14,
        "entry_cci14":         bd.cci14,
        "entry_atr_pct":       _ind_cache_s.get("atr_pct", 0.025),
        "entry_bb_pct":        _ind_cache_s.get("bb_pct", 0.5),
        "entry_rule_score":    raw,
        "entry_global_idx":    getattr(self._market_ctx, "global_index", 1.0),
        "entry_vix_proxy":     getattr(self._market_ctx, "vix_proxy", 20.0),
        "entry_per":           _per_s,
        # ★ v1 버그 수정: datetime.date.today() → 시뮬레이션 진입 날짜 기준
        "entry_weekday":       _entry_date.weekday(),
    }
    raw = self._ml_ensemble.predict(raw, _ml_features)
    bd.positives.append(f"ML앙상블 적용 (rule+XGB+LGBM, α={self._ml_ensemble.alpha:.2f})")
```

`__init__()` 에서:
```python
from src.ml.model_registry import ModelRegistry
self._ml_ensemble = ModelRegistry.load_latest("StatisticalAI")  # None if not found
```

---

### Task 4-B: SwingAI 앙상블 통합

**파일**: `src/strategies/swing.py`
동일 패턴. 추가 피처: `entry_align_s`, `entry_weekly_tf`, `entry_monthly_tf`, `entry_macd_s`, `entry_weekly_rsi`, `entry_sector_rel_5d`

```python
if self._ml_ensemble is not None:
    _ml_features = {
        "entry_rsi14":          bd.rsi14,
        "entry_align_s":        bd.align_s,
        "entry_weekly_tf":      bd.weekly_tf,
        "entry_monthly_tf":     bd.monthly_tf,
        "entry_macd_s":         bd.macd_s,
        "entry_weekly_rsi":     _weekly_rsi,         # WeeklyLoader에서 계산
        "entry_sector_rel_5d":  _sector_rel_5d,      # 섹터 ETF 상대 수익률
        "entry_rule_score":     raw,
        "entry_global_idx":     getattr(self._market_ctx, "global_index", 1.0),
        "entry_vix_proxy":      getattr(self._market_ctx, "vix_proxy", 20.0),
        "entry_weekday":        _entry_date.weekday(),  # ★ 진입 날짜 기준
    }
    raw = self._ml_ensemble.predict(raw, _ml_features)
```

---

### Task 4-C: 모델 레지스트리 (`src/ml/model_registry.py`)

```python
class ModelRegistry:
    MODEL_DIR = Path("data/models")

    @classmethod
    def load_latest(cls, ai_name: str) -> Optional[MLEnsemble]:
        """가장 최신 월별 모델 로드. 없으면 None (rule-only 폴백)."""
        ...

    @classmethod
    def save(cls, ensemble: MLEnsemble, ai_name: str) -> Path:
        """data/models/{ai_name}_{YYYYMM}/ 디렉터리에 저장."""
        ...
```

**모델 파일 경로 규칙**:
```
data/models/
  StatisticalAI_202603/
    xgb.pkl
    lgbm.pkl
    ensemble.pkl      ← MLEnsemble 객체 (α + 피처목록 + 두 모델 포함)
    alpha.json        ← {"alpha": 0.65, "val_auc": 0.612, "trained_at": "..."}
  SwingAI_202603/
    xgb.pkl
    ...
```

---

## Phase 5: 검증 및 모니터링

### Task 5-A: A/B 백테스트 비교

동일 기간(2026-03)을 두 버전으로 재실행:
- **Baseline**: rule-only (현재)
- **ML-Ensemble**: Phase 4 통합 후

비교 지표:
| 지표 | Baseline | ML-Ensemble |
|------|----------|-------------|
| 전체 승률 | ? | ? |
| 평균 pnl_pct | ? | ? |
| 최대 MDD | ? | ? |
| Sharpe Ratio | ? | ? |
| StatisticalAI 단독 승률 | ? | ? |
| SwingAI 단독 승률 | ? | ? |

---

### Task 5-B: 월별 재훈련 스크립트 (`src/ml/retrain_monthly.py`)

```bash
# 매월 첫 거래일 실행 권장
py -X utf8 src/ml/retrain_monthly.py --ai StatisticalAI --months 6
py -X utf8 src/ml/retrain_monthly.py --ai SwingAI --months 6
```

- 최근 6개월 trade_pairs 재조회
- 모델 재훈련 + 검증 AUC 출력
- AUC < 0.55이면 경고 (랜덤 수준) → rule-only 폴백 유지
- 재훈련 결과를 이전 모델과 비교 후 AUC 개선 시에만 교체

---

### Task 5-C: 피처 드리프트 모니터링 (`src/ml/drift_monitor.py`)

- 매 세션 후 현재 `indicator_cache` 분포를 훈련 분포와 비교 (KS test)
- 드리프트 감지 시 로그: `[MLDrift] {feature} 분포 이탈 감지 — 재훈련 권장`
- 수급 피처(foreign_ratio, inst_ratio) 미수집 비율도 모니터링

---

## 수정 파일 요약

| 우선순위 | 파일 | 내용 | Phase |
|---------|------|------|-------|
| P0 | 디렉터리 생성 | src/ml/, data/models/, notebooks/ | 0-PRE |
| P0 | `src/data/database_manager.py` | trade_pairs 컬럼 21개 + 마이그레이션 | 0-A |
| P0 | `src/engine/pipeline.py` | BUY 체결 시 지표 DB 저장 (_inject_ml_features) | 0-B |
| P0 | `src/engine/execution_simulator.py` | 슬리피지 5→15/25 bps (소형주 분리) | 0-C |
| P1 | `_batch_backtest.py` 실행 | 1년 백테스트 (Phase 0 완료 후) | 1 |
| P2 | `src/ml/feature_extractor.py` (신규) | DB → 피처 행렬 + 채움률 검증 | 2-A |
| P2 | `src/ml/dataset_builder.py` (신규) | Chronological split, AI별 분리 | 2-B |
| P2 | `notebooks/eda_trade_pairs.ipynb` (신규) | EDA + 채움률 대시보드 | 2-C |
| P3 | `src/ml/train_xgb.py` (신규) | XGBoost + 단조성 제약 | 3-A |
| P3 | `src/ml/train_lgbm.py` (신규) | LightGBM + 단조성 제약 | 3-B |
| P3 | `src/ml/ensemble.py` (신규) | Rule+ML 앙상블 + 피처 호환성 검증 | 3-C |
| P4 | `src/strategies/statistical.py` | 앙상블 점수 적용 (entry_date 버그 수정) | 4-A |
| P4 | `src/strategies/swing.py` | 앙상블 점수 적용 + 주봉 피처 추가 | 4-B |
| P4 | `src/ml/model_registry.py` (신규) | 월별 모델 로드/저장 관리 | 4-C |
| P5 | `src/ml/retrain_monthly.py` (신규) | 월별 재훈련 + AUC 개선 시에만 교체 | 5-B |
| P5 | `src/ml/drift_monitor.py` (신규) | 피처 드리프트 + 수급 미수집 모니터링 | 5-C |

---

## 의존성 추가 (requirements.txt)

```
xgboost>=1.7.0
lightgbm>=4.0.0
scikit-learn>=1.3.0
shap>=0.43.0          # SHAP feature importance (선택)
```

설치 크기: 약 80 MB

```bash
pip install xgboost>=1.7.0 lightgbm>=4.0.0 scikit-learn>=1.3.0 shap>=0.43.0
```

---

## 리스크 및 대응책

| 리스크 | 대응 |
|--------|------|
| 샘플 부족 (~1,300건/AI) | XGBoost `min_child_weight=15`, LightGBM `min_data_in_leaf=20`, 5-fold TimeSeriesSplit |
| 시뮬레이션 편향 레이블 | 슬리피지 15/25 bps 반영 후 Phase 1 실행, 실거래 검증 병행 |
| 피처 재계산 불일치 | Task 0-B로 진입 시점 지표를 즉시 DB 저장 → 재계산 불필요 |
| `entry_weekday` 데이터 리크 | `fill_record.entry_date.weekday()` 강제 (오늘 날짜 절대 금지) |
| PER/PBR 결측 과다 | Phase 2-A 채움률 검증으로 70% 미만 피처 자동 제거 |
| 수급 데이터 미수집일 | `entry_foreign_ratio=-1.0` → XGBoost가 결측 특수값으로 처리 |
| 모델 드리프트 | Task 5-C 드리프트 모니터 + 월별 재훈련 |
| HunterAI 레이블 노이즈 | 45분 보유 → Phase 4 통합 보류 (규칙 기반 유지) |
| EmotionalAI 레이블 오염 | Phase 3까지 제외, AUC 확인 후 v3에서 결정 |
| rule_score 역방향 학습 | XGBoost/LightGBM `monotone_constraints` 단조증가 제약 |
| Look-ahead bias | Chronological split 강제, random_state shuffle 금지 |
| 훈련/추론 피처 불일치 | MLEnsemble.feature_names 저장 + predict() 진입 시 검증 |

---

## 검증 커맨드 (Phase별)

```bash
# Phase 0-PRE — 디렉터리 확인
ls src/ml/__init__.py data/models/ notebooks/

# Phase 0-A — DB 스키마 확인 (21개 컬럼)
py -X utf8 -c "
from src.data.database_manager import db_manager
import sqlite3
conn = sqlite3.connect(db_manager._db_path)
cols = [r[1] for r in conn.execute('PRAGMA table_info(trade_pairs)').fetchall()]
new_cols = [c for c in cols if c.startswith('entry_')]
print(f'entry_ 컬럼 수: {len(new_cols)}')  # 기대: 21
print('entry_foreign_ratio' in cols, 'entry_weekly_rsi' in cols, 'entry_vix_regime' in cols)
"

# Phase 0-C — 슬리피지 확인
py -X utf8 -c "
from src.engine.execution_simulator import _SLIPPAGE_DEFAULT_BPS, _SLIPPAGE_SMALLCAP_BPS
print(f'default={_SLIPPAGE_DEFAULT_BPS}bps, smallcap={_SLIPPAGE_SMALLCAP_BPS}bps')
# 기대: default=15bps, smallcap=25bps
"

# Phase 2-A — 피처 추출 + 채움률
py -X utf8 -c "
from src.ml.feature_extractor import FeatureExtractor
df = FeatureExtractor().extract('StatisticalAI', '2025-04-09', '2026-04-08')
print(f'샘플수: {len(df)}, 피처: {len(df.columns)}')  # 기대: ~1300, 21+
print(df['win'].value_counts())
"

# Phase 3-A — XGBoost 훈련 결과
py -X utf8 src/ml/train_xgb.py --ai StatisticalAI
# 기대: AUC > 0.58 (0.55 미만이면 신호 부족)

# Phase 4-A — 통합 후 동작 확인
py -X utf8 main_trading_engine.py MORNING
# 로그에서 'ML앙상블 적용' 확인

# Phase 5-A — A/B 비교
py -X utf8 _batch_backtest.py 2026-03-01 2026-03-31 --skip-weekends
# 이전 결과와 승률·MDD 비교
```
