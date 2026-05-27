"""
Phase 3-C: Rule + ML 앙상블 결합기
final_score = α × rule_score + (1-α) × ml_score
"""
from __future__ import annotations

import json
import logging
import pickle
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

_MODEL_DIR = Path("data/models")

# alpha 그리드 서치 범위
_ALPHA_GRID = [round(a, 2) for a in np.arange(0.30, 0.95, 0.05)]


class MLEnsemble:
    """
    XGBoost + LightGBM 앙상블 → rule_score와 결합.

    사용 예:
        ensemble = MLEnsemble.load("StatisticalAI", "202604")
        final = ensemble.predict(rule_score=62.0, features={...})
    """

    def __init__(
        self,
        xgb_model,
        lgbm_model,
        feature_names: list[str],
        alpha: float = 0.60,
    ) -> None:
        self.xgb_model    = xgb_model
        self.lgbm_model   = lgbm_model
        self.feature_names = feature_names
        self.alpha         = alpha        # rule 가중치 [0,1]

    # ──────────────────────────────────────────────────────────────────────
    # 추론
    # ──────────────────────────────────────────────────────────────────────

    def predict(self, rule_score: float, features: dict) -> float:
        """
        rule_score + ML 앙상블 → 최종 점수 [0, 100].

        Args:
            rule_score: handcrafted raw score [0, 100]
            features:   {feature_name: value, ...}

        Returns:
            final_score [0, 100]
        """
        # 피처 배열 생성 (순서 보장, 누락 피처는 0으로 대체)
        missing = set(self.feature_names) - set(features.keys())
        if missing:
            logger.warning(f"[MLEnsemble] 피처 누락: {missing} — 기본값 0으로 대체")

        feat_vals = [float(features.get(f, 0.0)) for f in self.feature_names]

        # XGB: numpy array (feature_names_in_ 있으면 DataFrame 사용)
        feat_arr = np.array(feat_vals, dtype=np.float32).reshape(1, -1)
        try:
            xgb_prob = float(self.xgb_model.predict_proba(feat_arr)[0][1])
        except Exception as e:
            logger.warning(f"[MLEnsemble] XGB 추론 실패: {e}")
            xgb_prob = 0.5

        # LGBM: DataFrame으로 전달해 feature name 경고 제거
        feat_df = pd.DataFrame([feat_vals], columns=self.feature_names)
        try:
            lgbm_prob = float(self.lgbm_model.predict_proba(feat_df)[0][1])
        except Exception as e:
            logger.warning(f"[MLEnsemble] LGBM 추론 실패: {e}")
            lgbm_prob = 0.5

        # 두 모델 평균 → ML 점수 [0, 100]
        ml_score = (xgb_prob * 0.5 + lgbm_prob * 0.5) * 100.0

        # 앙상블 결합
        final = float(np.clip(
            self.alpha * rule_score + (1.0 - self.alpha) * ml_score,
            0.0, 100.0
        ))
        return final

    def predict_prob(self, features: dict) -> float:
        """ML 앙상블의 P(win) 확률만 반환 [0, 1]. Meta-labeling 이진 게이트용."""
        feat_vals = [float(features.get(f, 0.0)) for f in self.feature_names]
        feat_arr = np.array(feat_vals, dtype=np.float32).reshape(1, -1)
        try:
            xgb_prob = float(self.xgb_model.predict_proba(feat_arr)[0][1])
        except Exception:
            xgb_prob = 0.5
        feat_df = pd.DataFrame([feat_vals], columns=self.feature_names)
        try:
            lgbm_prob = float(self.lgbm_model.predict_proba(feat_df)[0][1])
        except Exception:
            lgbm_prob = 0.5
        return float((xgb_prob + lgbm_prob) / 2.0)

    # ──────────────────────────────────────────────────────────────────────
    # 저장 / 로드
    # ──────────────────────────────────────────────────────────────────────

    @classmethod
    def load(cls, ai_name: str, model_date: str) -> "MLEnsemble":
        """
        data/models/{xgb,lgbm}_{ai_name}_{YYYYMM}.pkl + alpha json 로드.

        Raises:
            FileNotFoundError: 모델 파일 없을 때
        """
        xgb_path  = _MODEL_DIR / f"xgb_{ai_name}_{model_date}.pkl"
        lgbm_path = _MODEL_DIR / f"lgbm_{ai_name}_{model_date}.pkl"

        if not xgb_path.exists():
            raise FileNotFoundError(f"XGB 모델 없음: {xgb_path}")
        if not lgbm_path.exists():
            raise FileNotFoundError(f"LGBM 모델 없음: {lgbm_path}")

        with open(xgb_path, "rb") as f:
            xgb_model = pickle.load(f)
        with open(lgbm_path, "rb") as f:
            lgbm_model = pickle.load(f)

        # alpha 로드 (없으면 기본값 0.60)
        alpha_path = _MODEL_DIR / f"alpha_{ai_name}_{model_date}.json"
        alpha = 0.60
        if alpha_path.exists():
            with open(alpha_path) as f:
                alpha_data = json.load(f)
                alpha = float(alpha_data.get("alpha", 0.60))

        # 피처 이름 (XGB 모델에서 추출)
        try:
            feature_names = list(xgb_model.feature_names_in_)
        except AttributeError:
            feature_names = [f"f{i}" for i in range(xgb_model.n_features_in_)]

        logger.info(f"[MLEnsemble] 로드: {ai_name} {model_date}  α={alpha:.2f}")
        return cls(xgb_model, lgbm_model, feature_names, alpha)

    # ──────────────────────────────────────────────────────────────────────
    # Alpha 최적화
    # ──────────────────────────────────────────────────────────────────────

    @classmethod
    def optimize_alpha(
        cls,
        split,          # TrainTestSplit
        ai_name: str,
        model_date: str,
        save: bool = True,
    ) -> float:
        """
        검증셋 AUC 최대화하는 alpha 그리드 서치.
        최적 alpha를 data/models/alpha_{ai_name}_{YYYYMM}.json 에 저장.

        Args:
            split:      DatasetBuilder.build() 결과
            ai_name:    전략명
            model_date: "YYYYMM"
            save:       True면 JSON 파일 저장

        Returns:
            최적 alpha 값
        """
        try:
            from sklearn.metrics import roc_auc_score
        except ImportError as e:
            raise ImportError(f"sklearn 미설치: {e}") from e

        # 모델 로드
        xgb_path  = _MODEL_DIR / f"xgb_{ai_name}_{model_date}.pkl"
        lgbm_path = _MODEL_DIR / f"lgbm_{ai_name}_{model_date}.pkl"
        with open(xgb_path, "rb") as f:
            xgb_model = pickle.load(f)
        with open(lgbm_path, "rb") as f:
            lgbm_model = pickle.load(f)

        X_test, y_test = split.X_test, split.y_test
        feat_arr = X_test.values.astype(np.float32)

        xgb_prob  = xgb_model.predict_proba(feat_arr)[:, 1]
        lgbm_prob = lgbm_model.predict_proba(feat_arr)[:, 1]
        ml_prob   = (xgb_prob * 0.5 + lgbm_prob * 0.5) * 100.0

        # rule_score는 X_test에 있어야 함
        if "entry_rule_score" not in split.feature_names:
            logger.warning("[MLEnsemble.optimize_alpha] entry_rule_score 없음 → alpha=0.60 고정")
            return 0.60

        rule_idx = split.feature_names.index("entry_rule_score")
        rule_scores = X_test.iloc[:, rule_idx].values

        best_alpha, best_auc = 0.60, 0.0
        grid_results = {}

        for alpha in _ALPHA_GRID:
            blended = np.clip(alpha * rule_scores + (1.0 - alpha) * ml_prob, 0.0, 100.0)
            auc = roc_auc_score(y_test, blended) if y_test.nunique() > 1 else 0.5
            grid_results[alpha] = round(float(auc), 4)
            if auc > best_auc:
                best_auc = auc
                best_alpha = alpha

        logger.info(
            f"[MLEnsemble.optimize_alpha] {ai_name} best alpha={best_alpha:.2f} "
            f"AUC={best_auc:.4f}"
        )

        if save:
            alpha_path = _MODEL_DIR / f"alpha_{ai_name}_{model_date}.json"
            with open(alpha_path, "w") as f:
                json.dump({
                    "ai_name": ai_name,
                    "model_date": model_date,
                    "alpha": best_alpha,
                    "best_auc": best_auc,
                    "grid": grid_results,
                }, f, indent=2)
            logger.info(f"[MLEnsemble.optimize_alpha] 저장: {alpha_path}")

        return best_alpha
