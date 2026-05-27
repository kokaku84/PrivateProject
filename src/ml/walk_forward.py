"""
Phase 5-A P4: Walk-Forward 검증

확장 윈도우(expanding window) 방식.
각 test 월마다 독립적으로 모델을 훈련해 진정한 OOS 성능을 측정.

구조:
  Window 1: Train 2025-04~09 → Test 2025-10
  Window 2: Train 2025-04~10 → Test 2025-11
  ...
  Window 6: Train 2025-04~02 → Test 2026-03

각 window:
  1. 훈련 데이터로 XGB + LGBM 재훈련 (rr_hit 레이블)
  2. 훈련셋 blended score 중앙값을 threshold로 사용
  3. 테스트셋에서 Baseline vs ML-High 성과 비교

집계: 6개 window의 WR·EV·PF·Sharpe 평균 ± 표준편차

사용:
    py src/ml/walk_forward.py --ai StatisticalAI
    py src/ml/walk_forward.py --ai all
    py src/ml/walk_forward.py --ai all --min-train 7
"""
from __future__ import annotations

import argparse
import json
import logging
import pickle
import sqlite3
import sys
import warnings
from dataclasses import dataclass, asdict, field
from datetime import date
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

_MODEL_DIR   = Path("data/models")
_TARGET_AIS  = ["StatisticalAI", "SwingAI", "HunterAI", "EmotionalAI"]
_MIN_TEST_N  = 8    # 테스트 월 최소 거래 수 (이 미만이면 window 건너뜀)
_MIN_TRAIN_N = 50   # 훈련셋 최소 포지티브 샘플 (rr_hit)


# ─────────────────────────────────────────────────────────────────────────────
# 데이터 구조
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class WindowResult:
    window_id:   int
    train_start: str
    train_end:   str
    test_month:  str
    train_n:     int
    train_pos_n: int       # rr_hit 포지티브 수
    # Baseline (no filter)
    base_n:      int
    base_wr:     float
    base_ev:     float
    base_pf:     float
    base_sharpe: float
    # ML-High (score >= threshold)
    ml_n:        int
    ml_wr:       float
    ml_ev:       float
    ml_pf:       float
    ml_sharpe:   float
    ml_rr_hit:   float
    threshold:   float
    # OOS AUC (rr_hit label) — Phase 5 검증 핵심 지표
    test_auc:    float = 0.0


@dataclass
class WalkForwardResult:
    ai_name:      str
    n_windows:    int
    windows:      list[WindowResult] = field(default_factory=list)
    # 집계 (유효 window 기준)
    mean_base_wr:    float = 0.0
    mean_ml_wr:      float = 0.0
    mean_base_ev:    float = 0.0
    mean_ml_ev:      float = 0.0
    mean_base_pf:    float = 0.0
    mean_ml_pf:      float = 0.0
    mean_base_sharpe: float = 0.0
    mean_ml_sharpe:   float = 0.0
    std_ml_wr:       float = 0.0
    std_ml_sharpe:   float = 0.0
    mean_ml_rr_hit:  float = 0.0
    mean_test_auc:   float = 0.0
    std_test_auc:    float = 0.0


# ─────────────────────────────────────────────────────────────────────────────
# 유틸
# ─────────────────────────────────────────────────────────────────────────────

def _sentinel_fill(df: pd.DataFrame, feature_names: list[str]) -> pd.DataFrame:
    df = df.copy()
    fill = {"entry_rsi14": 50.0, "entry_weekly_rsi": 50.0,
            "entry_cci14": 0.0, "entry_bb_pct": 0.5}
    for col in feature_names:
        if col not in df.columns:
            df[col] = 0.0
        else:
            df[col] = df[col].replace(-1.0, fill.get(col, 0.0)).fillna(fill.get(col, 0.0))
    return df


def _add_derived(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["entry_weekday"] = pd.to_datetime(df["entry_date"]).dt.dayofweek.astype(float)
    rsi = df.get("entry_rsi14", pd.Series(50.0, index=df.index))
    cci = df.get("entry_cci14", pd.Series(0.0, index=df.index))
    df["rsi_cci_cross"] = ((rsi < 50.0) & (cci < -80.0)).astype(float)
    return df


def _metrics(pnl: np.ndarray, dates: Optional[pd.Series] = None) -> dict:
    if len(pnl) == 0:
        return {"wr": 0.0, "ev": 0.0, "pf": 0.0, "sharpe": 0.0, "n": 0}
    wr       = float((pnl > 0).mean() * 100)
    wins     = pnl[pnl > 0];  losses = pnl[pnl <= 0]
    avg_win  = float(wins.mean())  if len(wins)  > 0 else 0.0
    avg_loss = float(abs(losses.mean())) if len(losses) > 0 else 0.0
    ev       = wr / 100 * avg_win - (1 - wr / 100) * avg_loss
    pf       = float(abs(wins.sum()) / abs(losses.sum())) if losses.sum() != 0 else 999.0
    sharpe   = 0.0
    if dates is not None and len(dates) > 1:
        s = pd.Series(pnl, index=pd.to_datetime(dates.values))
        daily = s.groupby(s.index.date).mean()
        if len(daily) > 1 and daily.std() > 0:
            sharpe = float(daily.mean() / daily.std() * np.sqrt(252))
    return {"wr": round(wr, 1), "ev": round(ev, 4), "pf": round(min(pf, 99.0), 2),
            "sharpe": round(sharpe, 2), "n": len(pnl)}


def _blend_scores(xgb_model, lgbm_model, X: pd.DataFrame,
                  rule_scores: np.ndarray, alpha: float) -> np.ndarray:
    feat_arr = X.values.astype(np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        xgb_p  = xgb_model.predict_proba(feat_arr)[:, 1]
        lgbm_p = lgbm_model.predict_proba(X)[:, 1]
    return np.clip(alpha * rule_scores + (1.0 - alpha) * (xgb_p * 0.5 + lgbm_p * 0.5) * 100.0,
                   0.0, 100.0)


# ─────────────────────────────────────────────────────────────────────────────
# 단일 window 훈련 + 평가
# ─────────────────────────────────────────────────────────────────────────────

def _run_window(
    window_id: int,
    train_df: pd.DataFrame,
    test_df:  pd.DataFrame,
    ai_name:  str,
    feature_names: list[str],
    alpha: float,
    rr_thresh: float,
) -> Optional[WindowResult]:
    """단일 walk-forward window 훈련 및 평가."""
    from src.ml.feature_extractor import _RR_HIT_THRESHOLDS

    rr_thresh = _RR_HIT_THRESHOLDS.get(ai_name, 3.0)

    # rr_hit 레이블
    train_df = train_df.copy()
    test_df  = test_df.copy()
    train_df["rr_hit"] = (train_df["pnl_pct"] > rr_thresh).astype(int)

    y_train = train_df["rr_hit"]
    pos_n   = int(y_train.sum())

    if pos_n < _MIN_TRAIN_N:
        logger.warning(
            f"[WalkFwd] Window {window_id}: "
            f"훈련 포지티브 {pos_n}건 < {_MIN_TRAIN_N} -- 건너뜀"
        )
        return None

    if len(test_df) < _MIN_TEST_N:
        logger.warning(
            f"[WalkFwd] Window {window_id}: "
            f"테스트 {len(test_df)}건 < {_MIN_TEST_N} -- 건너뜀"
        )
        return None

    X_train = train_df[feature_names]
    X_test  = test_df[feature_names]
    rule_train = train_df["entry_rule_score"].fillna(50.0).values
    rule_test  = test_df["entry_rule_score"].fillna(50.0).values

    # scale_pos_weight
    neg_n = len(y_train) - pos_n
    spw   = neg_n / pos_n if pos_n > 0 else 1.0

    # 단조성 제약
    mono_xgb  = {"entry_rule_score": 1} if "entry_rule_score" in feature_names else {}
    mono_lgbm = [1 if f == "entry_rule_score" else 0 for f in feature_names]

    # XGB 훈련 (fast: n_estimators=200)
    try:
        from xgboost import XGBClassifier
        xgb = XGBClassifier(
            objective="binary:logistic", eval_metric="auc",
            max_depth=4, learning_rate=0.05, n_estimators=200,
            subsample=0.8, colsample_bytree=0.8, min_child_weight=10,
            scale_pos_weight=spw, random_state=42, n_jobs=-1,
            monotone_constraints=mono_xgb,
        )
        xgb.fit(X_train, y_train,
                eval_set=[(X_test, (test_df["pnl_pct"] > rr_thresh).astype(int))],
                verbose=False)
    except Exception as e:
        logger.error(f"[WalkFwd] Window {window_id} XGB 실패: {e}")
        return None

    # LGBM 훈련 (fast)
    try:
        from lightgbm import LGBMClassifier
        lgbm = LGBMClassifier(
            objective="binary", metric="auc",
            num_leaves=20, learning_rate=0.05, n_estimators=200,
            feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=5,
            min_data_in_leaf=10, scale_pos_weight=spw,
            monotone_constraints=mono_lgbm, verbose=-1, random_state=42,
        )
        lgbm.fit(X_train, y_train,
                 eval_set=[(X_test, (test_df["pnl_pct"] > rr_thresh).astype(int))])
    except Exception as e:
        logger.error(f"[WalkFwd] Window {window_id} LGBM 실패: {e}")
        return None

    # blended score 계산
    train_scores = _blend_scores(xgb, lgbm, X_train, rule_train, alpha)
    test_scores  = _blend_scores(xgb, lgbm, X_test,  rule_test,  alpha)

    # threshold = 훈련셋 중앙값 (테스트셋 누수 없음)
    threshold = float(np.median(train_scores))

    # OOS AUC (rr_hit 레이블 기준) — Phase 5 검증용
    y_test_rr = (test_df["pnl_pct"] > rr_thresh).astype(int).values
    test_auc = 0.0
    if len(np.unique(y_test_rr)) == 2:
        try:
            from sklearn.metrics import roc_auc_score
            test_auc = float(roc_auc_score(y_test_rr, test_scores))
        except Exception as e:
            logger.warning(f"[WalkFwd] Window {window_id} AUC 계산 실패: {e}")

    # 지표 계산
    pnl_test   = test_df["pnl_pct"].values
    dates_test = test_df["entry_date"].reset_index(drop=True)

    base_m = _metrics(pnl_test, dates_test)
    ml_mask = test_scores >= threshold
    ml_m    = _metrics(pnl_test[ml_mask],
                       dates_test[ml_mask] if ml_mask.sum() > 0 else None)
    ml_rr   = float((pnl_test[ml_mask] >= rr_thresh).mean() * 100) if ml_mask.sum() > 0 else 0.0

    test_month  = pd.to_datetime(test_df["entry_date"].iloc[0]).strftime("%Y-%m")
    train_start = pd.to_datetime(train_df["entry_date"].iloc[0]).strftime("%Y-%m")
    train_end   = pd.to_datetime(train_df["entry_date"].iloc[-1]).strftime("%Y-%m")

    logger.info(
        f"[WalkFwd] {ai_name} W{window_id} test={test_month}  "
        f"train={len(train_df)}({pos_n}+)  "
        f"base WR={base_m['wr']:.0f}%  "
        f"ML-High WR={ml_m['wr']:.0f}% n={ml_m['n']}"
    )

    return WindowResult(
        window_id=window_id,
        train_start=train_start, train_end=train_end, test_month=test_month,
        train_n=len(train_df), train_pos_n=pos_n,
        base_n=base_m["n"], base_wr=base_m["wr"], base_ev=base_m["ev"],
        base_pf=base_m["pf"], base_sharpe=base_m["sharpe"],
        ml_n=ml_m["n"], ml_wr=ml_m["wr"], ml_ev=ml_m["ev"],
        ml_pf=ml_m["pf"], ml_sharpe=ml_m["sharpe"],
        ml_rr_hit=ml_rr, threshold=round(threshold, 1),
        test_auc=round(test_auc, 4),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 전체 walk-forward 실행
# ─────────────────────────────────────────────────────────────────────────────

def run_walk_forward(
    ai_name:    str,
    min_train_months: int = 6,
    db_path:    str = "data/portfolio_persist.db",
    embargo_days: int = 5,
) -> Optional[WalkForwardResult]:
    from src.ml.feature_extractor import _CORE_FEATURES, _CONDITIONAL_FEATURES
    from src.ml.model_registry import ModelRegistry

    # alpha 로드 (최신 모델에서)
    ensemble = ModelRegistry.load_latest(ai_name)
    if ensemble is None:
        logger.warning(f"[WalkFwd] {ai_name}: 모델 없음 — alpha=0.30 기본값 사용")
        alpha = 0.30
        feature_names = None
    else:
        alpha = ensemble.alpha
        feature_names = ensemble.feature_names

    # DB 전체 로드
    all_cols = (
        ["ai_name", "ticker", "entry_date", "exit_date", "pnl_pct", "hold_days",
         "entry_rule_score"]   # blending 전용 — ML 피처 아님 (threshold_optimizer.py와 동일)
        + _CORE_FEATURES + _CONDITIONAL_FEATURES
    )
    with sqlite3.connect(db_path) as conn:
        db_schema = {r[1] for r in conn.execute("PRAGMA table_info(trade_pairs)").fetchall()}
        cols = [c for c in all_cols if c in db_schema]
        df = pd.read_sql_query(
            f"SELECT {', '.join(cols)} FROM trade_pairs "
            f"WHERE ai_name=? AND exit_date IS NOT NULL AND pnl_pct IS NOT NULL "
            f"ORDER BY entry_date",
            conn, params=(ai_name,)
        )

    if df.empty:
        logger.warning(f"[WalkFwd] {ai_name}: 데이터 없음")
        return None

    df = _add_derived(df)
    df["entry_date"] = pd.to_datetime(df["entry_date"])
    df["ym"] = df["entry_date"].dt.to_period("M")

    # feature_names 결정 (모델이 없으면 fill-rate 70% 기준 컬럼 추정)
    if feature_names is None:
        from src.ml.feature_extractor import _CORE_FEATURES, _DERIVED_FEATURES
        feature_names = [c for c in _CORE_FEATURES + _DERIVED_FEATURES if c in df.columns]

    df = _sentinel_fill(df, feature_names)

    # 월별 고유 기간 목록
    months = sorted(df["ym"].unique())
    logger.info(
        f"[WalkFwd] {ai_name}: {len(df)}건  {months[0]}~{months[-1]}  "
        f"alpha={alpha:.2f}"
    )

    # 테스트 윈도우 생성 (최소 min_train_months 이후부터 테스트)
    # 마지막 2개월은 데이터가 적어 제외
    test_months = months[min_train_months:-2] if len(months) > min_train_months + 2 else []
    if not test_months:
        logger.warning(f"[WalkFwd] {ai_name}: 윈도우 생성 불가 (데이터 기간 부족)")
        return None

    logger.info(
        f"[WalkFwd] {ai_name}: {len(test_months)}개 윈도우 "
        f"(테스트 {test_months[0]}~{test_months[-1]})"
    )

    result = WalkForwardResult(ai_name=ai_name, n_windows=len(test_months))

    from src.ml.feature_extractor import _RR_HIT_THRESHOLDS
    rr_thresh = _RR_HIT_THRESHOLDS.get(ai_name, 3.0)

    total_purged = 0
    for i, test_ym in enumerate(test_months, 1):
        # Phase 5-B: Purged walk-forward (2026-05-15)
        # Remove training samples whose exit_date overlaps the test month.
        # Also apply embargo: exclude train trades exiting within `embargo_days`
        # before test month start (residual look-ahead from price autocorrelation).
        _test_start = pd.Timestamp(test_ym.start_time)
        _embargo_cutoff = _test_start - pd.Timedelta(days=embargo_days)

        _train_mask = df["ym"] < test_ym
        _train_candidates = df[_train_mask].copy()

        # Purge + embargo: ensure exit_date < (test_start - embargo)
        _exit_dates = pd.to_datetime(_train_candidates["exit_date"], errors="coerce")
        _purge_mask = _exit_dates < _embargo_cutoff
        _purged_count = int((~_purge_mask).sum())
        train_df = _train_candidates[_purge_mask].copy()

        test_df = df[df["ym"] == test_ym].copy()

        if _purged_count > 0:
            total_purged += _purged_count
            logger.info(
                f"[WalkFwd] window {i} test={test_ym}: "
                f"purged {_purged_count} train samples "
                f"(exit_date >= {_embargo_cutoff.date()})"
            )

        w = _run_window(i, train_df, test_df, ai_name, feature_names, alpha, rr_thresh)
        if w:
            result.windows.append(w)

    if not result.windows:
        logger.warning(f"[WalkFwd] {ai_name}: 유효 윈도우 없음")
        return None

    # 집계
    result.n_windows    = len(result.windows)
    result.mean_base_wr = round(np.mean([w.base_wr  for w in result.windows]), 1)
    result.mean_ml_wr   = round(np.mean([w.ml_wr    for w in result.windows]), 1)
    result.mean_base_ev = round(np.mean([w.base_ev  for w in result.windows]), 4)
    result.mean_ml_ev   = round(np.mean([w.ml_ev    for w in result.windows]), 4)
    result.mean_base_pf = round(np.mean([w.base_pf  for w in result.windows]), 2)
    result.mean_ml_pf   = round(np.mean([w.ml_pf    for w in result.windows]), 2)
    result.mean_base_sharpe = round(np.mean([w.base_sharpe for w in result.windows]), 2)
    result.mean_ml_sharpe   = round(np.mean([w.ml_sharpe   for w in result.windows]), 2)
    result.std_ml_wr        = round(np.std( [w.ml_wr       for w in result.windows]), 1)
    result.std_ml_sharpe    = round(np.std( [w.ml_sharpe   for w in result.windows]), 2)
    result.mean_ml_rr_hit   = round(np.mean([w.ml_rr_hit   for w in result.windows]), 1)
    _aucs = [w.test_auc for w in result.windows if w.test_auc > 0]
    result.mean_test_auc    = round(float(np.mean(_aucs)), 4) if _aucs else 0.0
    result.std_test_auc     = round(float(np.std(_aucs)), 4) if _aucs else 0.0

    logger.info(
        f"[WalkFwd] {ai_name}: purge+embargo summary — "
        f"total_purged={total_purged} across {len(result.windows)} windows "
        f"(embargo_days={embargo_days})"
    )

    return result


# ─────────────────────────────────────────────────────────────────────────────
# 출력 / 저장
# ─────────────────────────────────────────────────────────────────────────────

def _print_result(r: WalkForwardResult) -> None:
    sep = "=" * 78
    print(f"\n{sep}")
    print(f"  Walk-Forward: {r.ai_name}  ({r.n_windows} windows)")
    print(f"{sep}")
    print(f"  {'Window':<8} {'Test':>7}  {'Train':>5}  "
          f"{'Base WR':>7} {'Base EV':>8}  "
          f"{'ML WR':>6} {'ML EV':>8} {'ML PF':>5} {'ML Sharpe':>9} {'N':>4}")
    print(f"  {'-'*72}")
    for w in r.windows:
        print(
            f"  W{w.window_id:<7} {w.test_month:>7}  {w.train_n:>5}  "
            f"{w.base_wr:>6.1f}% {w.base_ev:>+7.3f}%  "
            f"{w.ml_wr:>5.1f}% {w.ml_ev:>+7.3f}% {w.ml_pf:>5.2f} "
            f"{w.ml_sharpe:>+8.2f}  {w.ml_n:>4}"
        )
    print(f"  {'-'*72}")
    print(
        f"  {'MEAN':<8} {'':>7}  {'':>5}  "
        f"{r.mean_base_wr:>6.1f}% {r.mean_base_ev:>+7.3f}%  "
        f"{r.mean_ml_wr:>5.1f}% {r.mean_ml_ev:>+7.3f}% {r.mean_ml_pf:>5.2f} "
        f"{r.mean_ml_sharpe:>+8.2f}"
    )
    print(
        f"  {'STD':<8} {'':>7}  {'':>5}  "
        f"{'':>7} {'':>8}  "
        f"{r.std_ml_wr:>5.1f}% {'':>8} {'':>5} "
        f"{r.std_ml_sharpe:>+8.2f}"
    )
    print(f"  {'':8} mean rr_hit(>=3%): {r.mean_ml_rr_hit:.1f}%")
    print(f"  {'':8} mean OOS AUC:      {r.mean_test_auc:.4f} +/- {r.std_test_auc:.4f}")
    print(f"{sep}")
    # 판정
    consistent = sum(1 for w in r.windows if w.ml_ev > 0)
    if r.mean_ml_pf > 1.3 and r.mean_ml_ev > 0 and consistent >= r.n_windows * 0.6:
        verdict = "[GOOD] 다수 윈도우에서 일관된 양(+) EV -- 실전 고려 가능"
    elif r.mean_ml_ev > 0:
        verdict = "[OK]   평균 EV 양수지만 일관성 부족 -- 더 많은 데이터 필요"
    else:
        verdict = "[WARN] ML 필터 효과 불충분 -- 피처 추가 또는 레이블 재검토"
    print(f"  {verdict}")
    print(f"  (+EV windows: {consistent}/{r.n_windows})")
    print(sep)


def _format_telegram(results: list[WalkForwardResult]) -> str:
    msg = "Walk-Forward 검증 결과\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for r in results:
        consistent = sum(1 for w in r.windows if w.ml_ev > 0)
        icon = "[GOOD]" if r.mean_ml_pf > 1.3 and r.mean_ml_ev > 0 else "[OK]" if r.mean_ml_ev > 0 else "[WARN]"
        msg += f"\n{icon} {r.ai_name}  ({r.n_windows} windows)\n"
        msg += f"  Baseline  WR={r.mean_base_wr:.1f}% EV={r.mean_base_ev:+.3f}% PF={r.mean_base_pf:.2f}\n"
        msg += f"  ML-High   WR={r.mean_ml_wr:.1f}%+/-{r.std_ml_wr:.1f}  EV={r.mean_ml_ev:+.3f}%  PF={r.mean_ml_pf:.2f}\n"
        msg += f"  Sharpe    {r.mean_ml_sharpe:+.2f}+/-{r.std_ml_sharpe:.2f}  rr_hit={r.mean_ml_rr_hit:.1f}%\n"
        msg += f"  +EV windows: {consistent}/{r.n_windows}\n"
    msg += "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"저장: data/models/walk_forward_YYYYMMDD.json"
    return msg


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Walk-Forward 검증")
    parser.add_argument("--ai",        choices=_TARGET_AIS + ["all"], default="all")
    parser.add_argument("--min-train", type=int, default=6,
                        help="최소 훈련 기간 (월, 기본: 6)")
    parser.add_argument("--db",        default="data/portfolio_persist.db")
    parser.add_argument("--no-telegram", action="store_true")
    parser.add_argument("--embargo-days", type=int, default=5,
                        help="Embargo days before test month start (default 5)")
    args = parser.parse_args()

    ais = _TARGET_AIS if args.ai == "all" else [args.ai]

    all_results: list[WalkForwardResult] = []
    for ai in ais:
        try:
            r = run_walk_forward(ai, args.min_train, args.db, args.embargo_days)
            if r:
                _print_result(r)
                all_results.append(r)
        except Exception as e:
            logger.error(f"[WalkFwd] {ai} 오류: {e}", exc_info=True)

    if not all_results:
        print("결과 없음.")
        return

    # 저장
    out = _MODEL_DIR / f"walk_forward_{date.today().strftime('%Y%m%d')}.json"
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in all_results], f, indent=2, ensure_ascii=False)
    print(f"\nSaved: {out}")

    if not args.no_telegram:
        try:
            from src.utils.telegram_notifier import send_message
            send_message(_format_telegram(all_results))
            print("[WalkFwd] Telegram 보고 완료")
        except Exception as e:
            logger.warning(f"[WalkFwd] Telegram 실패: {e}")


if __name__ == "__main__":
    main()
