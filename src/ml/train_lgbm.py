"""
Phase 3-B: LightGBM 모델 훈련
entry_rule_score 단조성 제약 포함. Purged K-Fold 교차검증 (López de Prado).
멀티데이 홀딩 거래의 train/val overlap을 exit_date 기준으로 purge한다.
"""
from __future__ import annotations

import logging
import pickle
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

_MODEL_DIR = Path("data/models")

# ── LightGBM 하이퍼파라미터 ───────────────────────────────────────────────
_LGBM_PARAMS = {
    "objective":          "binary",
    "metric":             "auc",
    "num_leaves":         31,
    "learning_rate":      0.05,
    "n_estimators":       500,
    "feature_fraction":   0.8,
    "bagging_fraction":   0.8,
    "bagging_freq":       5,
    "min_data_in_leaf":   20,
    "early_stopping_round": 40,
    "verbose":            -1,
    "random_state":       42,
    "n_jobs":             -1,
}


def train_lgbm(
    split,          # TrainTestSplit
    ai_name: str,
    model_date: str,
    scale_pos_weight: Optional[float] = None,
) -> dict:
    """
    LightGBM 이진 분류 모델 훈련.

    Args:
        split:            DatasetBuilder.build() 반환 TrainTestSplit
        ai_name:          "StatisticalAI" | "SwingAI" | "HunterAI" | "EmotionalAI"
        model_date:       "202604" (저장 경로용 월 식별자)
        scale_pos_weight: 클래스 불균형 보정 (None이면 자동 계산)

    Returns:
        결과 dict: auc_train, auc_test, precision, recall, f1, feature_importance
    """
    try:
        from lightgbm import LGBMClassifier
        from sklearn.model_selection import TimeSeriesSplit
        from sklearn.metrics import (
            roc_auc_score, precision_score, recall_score, f1_score
        )
    except ImportError as e:
        raise ImportError(f"lightgbm 또는 sklearn 미설치: {e}") from e

    X_train, y_train = split.X_train, split.y_train
    X_test,  y_test  = split.X_test,  split.y_test
    feature_names = split.feature_names

    # 클래스 불균형 보정
    if scale_pos_weight is None:
        neg = (y_train == 0).sum()
        pos = (y_train == 1).sum()
        scale_pos_weight = neg / pos if pos > 0 else 1.0
        if scale_pos_weight > 1.5:
            logger.warning(
                f"[train_lgbm] {ai_name} scale_pos_weight={scale_pos_weight:.2f} "
                f"(neg={neg}, pos={pos})"
            )

    # entry_rule_score 단조성 제약
    mono = [1 if f == "entry_rule_score" else 0 for f in feature_names]

    params = dict(_LGBM_PARAMS)
    params["scale_pos_weight"] = scale_pos_weight

    model = LGBMClassifier(**params, monotone_constraints=mono)

    # Purged K-Fold 교차검증 (멀티데이 홀딩 overlap 제거)
    try:
        from src.ml.purged_cv import purged_kfold_splits
        _meta = getattr(split, "train_meta", None)
        if _meta is not None and not _meta.empty and "exit_date" in _meta.columns:
            _cv_splits = purged_kfold_splits(_meta, n_splits=5, embargo_days=10)
            _cv_label  = "PurgedKFold"
        else:
            raise AttributeError("train_meta 없음")
    except Exception:
        from sklearn.model_selection import TimeSeriesSplit
        _cv_splits = list(TimeSeriesSplit(n_splits=5).split(X_train))
        _cv_label  = "TimeSeriesSplit"

    logger.info(f"[train_lgbm] {ai_name} CV 방식: {_cv_label} ({len(_cv_splits)} folds)")

    cv_aucs = []
    for fold, (tr_idx, val_idx) in enumerate(_cv_splits):
        X_tr, X_val = X_train.iloc[tr_idx], X_train.iloc[val_idx]
        y_tr, y_val = y_train.iloc[tr_idx], y_train.iloc[val_idx]
        model.fit(
            X_tr, y_tr,
            eval_set=[(X_val, y_val)],
        )
        prob = model.predict_proba(X_val)[:, 1]
        auc = roc_auc_score(y_val, prob) if y_val.nunique() > 1 else 0.5
        cv_aucs.append(auc)

    logger.info(f"[train_lgbm] {ai_name} CV AUC: {np.mean(cv_aucs):.4f} ± {np.std(cv_aucs):.4f}")

    # 전체 훈련셋으로 최종 모델 훈련
    model.fit(
        X_train, y_train,
        eval_set=[(X_test, y_test)],
    )

    # 평가 지표
    prob_train = model.predict_proba(X_train)[:, 1]
    prob_test  = model.predict_proba(X_test)[:, 1]

    auc_train = roc_auc_score(y_train, prob_train) if y_train.nunique() > 1 else 0.5
    auc_test  = roc_auc_score(y_test,  prob_test)  if y_test.nunique() > 1 else 0.5

    pred_test = (prob_test >= 0.5).astype(int)
    prec = precision_score(y_test, pred_test, zero_division=0)
    rec  = recall_score(y_test, pred_test, zero_division=0)
    f1   = f1_score(y_test, pred_test, zero_division=0)

    logger.info(
        f"[train_lgbm] {ai_name}  AUC train={auc_train:.4f} test={auc_test:.4f}  "
        f"Prec={prec:.3f} Rec={rec:.3f} F1={f1:.3f}"
    )

    # 피처 중요도
    fi = pd.Series(model.feature_importances_, index=feature_names).sort_values(ascending=False)

    # 모델 저장
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    model_path = _MODEL_DIR / f"lgbm_{ai_name}_{model_date}.pkl"
    with open(model_path, "wb") as f:
        pickle.dump(model, f)
    logger.info(f"[train_lgbm] 저장: {model_path}")

    result = {
        "ai_name":            ai_name,
        "model_date":         model_date,
        "model_path":         str(model_path),
        "cv_auc_mean":        round(float(np.mean(cv_aucs)), 4),
        "cv_auc_std":         round(float(np.std(cv_aucs)), 4),
        "auc_train":          round(float(auc_train), 4),
        "auc_test":           round(float(auc_test), 4),
        "precision":          round(float(prec), 4),
        "recall":             round(float(rec), 4),
        "f1":                 round(float(f1), 4),
        "feature_importance": fi.head(10).to_dict(),
        "n_train":            len(X_train),
        "n_test":             len(X_test),
        "scale_pos_weight":   round(float(scale_pos_weight), 4),
    }

    return result
