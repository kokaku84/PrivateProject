"""
Phase 2-B: ML 데이터셋 빌더
FeatureExtractor 결과 → 시간순 train/test 분리 + 전략별 피처 강조.

규칙: look-ahead bias 방지를 위해 chronological 80/20 split 고정.
      random split 절대 금지.

레이블 선택:
  - "win"    : pnl_pct > 0  (단순 수익 여부, 노이즈 많음)
  - "rr_hit" : AI별 목표 수익률 달성 여부 (StatisticalAI≥3%, SwingAI≥3%)
               기본값. 수수료·슬리피지 감안 시 더 의미 있는 목표.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional
from typing import Optional

import numpy as np
import pandas as pd

from src.ml.feature_extractor import ExtractResult, FeatureExtractor

logger = logging.getLogger(__name__)

# ── 전략별 강조 피처 (훈련 시 우선 보고 / SHAP 해석 참고용) ─────────────────
_STRATEGY_FOCUS_FEATURES: dict[str, list[str]] = {
    "StatisticalAI": [
        "entry_rsi14", "entry_cci14", "entry_bb_pct",
        "rsi_cci_cross", "entry_ma20_dist",
    ],
    "SwingAI": [
        "entry_align_s", "entry_weekly_tf", "entry_monthly_tf",
        "entry_weekly_rsi", "entry_sector_rel_5d",
    ],
    "HunterAI": [
        "entry_vol_ratio", "entry_ma20_dist", "entry_rsi14",
    ],
    "EmotionalAI": [
        "entry_global_idx", "entry_sector_s", "entry_rsi14",
        "entry_vol_ratio",
    ],
}

# ── 레이블 선택 ───────────────────────────────────────────────────────────
_DEFAULT_LABEL    = "rr_hit"     # 기본: AI별 목표 수익률 달성 여부
_REGRESSION_LABEL = "pnl_pct"   # 연속: 회귀용


@dataclass
class TrainTestSplit:
    ai_name: str
    X_train: pd.DataFrame
    X_test:  pd.DataFrame
    y_train: pd.Series          # 주 레이블 (label 파라미터로 선택)
    y_test:  pd.Series
    y_train_rr: pd.Series       # rr_hit 보조 레이블 (참조용)
    y_test_rr:  pd.Series
    y_train_win: pd.Series      # win(pnl>0) 보조 레이블 (참조용)
    y_test_win:  pd.Series
    y_train_pnl: pd.Series
    y_test_pnl:  pd.Series

    feature_names: list[str]
    focus_features: list[str]
    removed_features: list[str]
    fill_rates: dict[str, float]
    label_name: str = "rr_hit"  # 실제 사용된 주 레이블

    # Purged CV용 날짜 메타 (entry_date, exit_date, hold_days)
    train_meta: pd.DataFrame = field(default_factory=pd.DataFrame)
    test_meta:  pd.DataFrame = field(default_factory=pd.DataFrame)

    # 메타
    n_train: int = 0
    n_test:  int = 0
    train_wr: float = 0.0
    test_wr:  float = 0.0

    def __post_init__(self) -> None:
        self.n_train  = len(self.X_train)
        self.n_test   = len(self.X_test)
        self.train_wr = float(self.y_train.mean() * 100)
        self.test_wr  = float(self.y_test.mean() * 100)

    def summary(self) -> str:
        return (
            f"[DatasetBuilder] {self.ai_name}  label={self.label_name}\n"
            f"  train: {self.n_train}건  pos_rate={self.train_wr:.1f}%\n"
            f"  test : {self.n_test}건   pos_rate={self.test_wr:.1f}%\n"
            f"  features: {len(self.feature_names)}개"
            f"  removed: {self.removed_features or '-'}\n"
            f"  focus: {self.focus_features}"
        )


class DatasetBuilder:
    """
    FeatureExtractor 결과 → 시간순 train/test split.

    사용 예:
        builder = DatasetBuilder(label="rr_hit")  # 기본값
        split   = builder.build(extractor.extract("StatisticalAI", ...), "StatisticalAI")
        # split.y_train → rr_hit 레이블 (AI별 목표 수익률 달성 여부)
        # split.y_train_win → win 보조 레이블 (pnl_pct > 0)
    """

    def __init__(self, test_ratio: float = 0.20, label: str = _DEFAULT_LABEL) -> None:
        if not (0.10 <= test_ratio <= 0.40):
            raise ValueError(f"test_ratio {test_ratio} 는 [0.10, 0.40] 범위여야 합니다")
        if label not in ("win", "rr_hit"):
            raise ValueError(f"label은 'win' 또는 'rr_hit' 이어야 합니다. 입력: {label}")
        self._test_ratio = test_ratio
        self._label = label

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def build(self, extract_result: ExtractResult, ai_name: str) -> TrainTestSplit:
        """
        Chronological 80/20 분리 (look-ahead bias 방지).
        시간순 정렬 → 앞 80% train, 뒤 20% test.

        Args:
            extract_result: FeatureExtractor.extract() 반환값
            ai_name:        전략명 (focus_features 선택에 사용)

        Returns:
            TrainTestSplit — X_train, X_test, y_train, y_test + 메타
        """
        df = extract_result.df.copy()
        feature_cols = extract_result.feature_cols

        # 시간순 정렬 보장
        df = df.sort_values("entry_date").reset_index(drop=True)

        # train/test 분리 (chronological)
        n = len(df)
        split_idx = int(n * (1.0 - self._test_ratio))

        train_df = df.iloc[:split_idx]
        test_df  = df.iloc[split_idx:]

        # 실제 피처 컬럼 (DB에 있는 것만)
        avail_features = [c for c in feature_cols if c in df.columns]

        X_train = train_df[avail_features].copy()
        X_test  = test_df[avail_features].copy()

        # 주 레이블: self._label 로 선택 (기본 rr_hit)
        y_train = train_df[self._label].copy()
        y_test  = test_df[self._label].copy()

        # 보조 레이블 (항상 보존)
        y_train_rr  = train_df["rr_hit"].copy()
        y_test_rr   = test_df["rr_hit"].copy()
        y_train_win = train_df["win"].copy()
        y_test_win  = test_df["win"].copy()
        y_train_pnl = train_df[_REGRESSION_LABEL].copy()
        y_test_pnl  = test_df[_REGRESSION_LABEL].copy()

        focus = [f for f in _STRATEGY_FOCUS_FEATURES.get(ai_name, []) if f in avail_features]

        # Purged CV용 날짜 메타 추출
        meta_cols = [c for c in ["entry_date", "exit_date", "hold_days"] if c in df.columns]
        train_meta = train_df[meta_cols].reset_index(drop=True)
        test_meta  = test_df[meta_cols].reset_index(drop=True)

        split = TrainTestSplit(
            ai_name=ai_name,
            X_train=X_train, X_test=X_test,
            y_train=y_train, y_test=y_test,
            y_train_rr=y_train_rr, y_test_rr=y_test_rr,
            y_train_win=y_train_win, y_test_win=y_test_win,
            y_train_pnl=y_train_pnl, y_test_pnl=y_test_pnl,
            feature_names=avail_features,
            focus_features=focus,
            removed_features=extract_result.removed_features,
            fill_rates=extract_result.fill_rates,
            label_name=self._label,
            train_meta=train_meta,
            test_meta=test_meta,
        )

        logger.info(split.summary())
        self._warn_class_imbalance(y_train, ai_name)

        return split

    # ──────────────────────────────────────────────────────────────────────
    # Convenience: 4개 AI 전체 빌드
    # ──────────────────────────────────────────────────────────────────────

    def build_all(
        self,
        db_path: str = "data/portfolio_persist.db",
        start_date: str = "2025-04-09",
        end_date: str   = "2026-04-14",
    ) -> dict[str, TrainTestSplit]:
        """
        4개 AI 전체 데이터셋 빌드. 실패한 AI는 결과 dict에서 제외.

        Returns:
            {"StatisticalAI": TrainTestSplit, "SwingAI": TrainTestSplit, ...}
        """
        extractor = FeatureExtractor(db_path)
        results: dict[str, TrainTestSplit] = {}

        for ai in ["EmotionalAI", "StatisticalAI", "SwingAI", "HunterAI"]:
            try:
                er = extractor.extract(ai, start_date, end_date)
                results[ai] = self.build(er, ai)
            except Exception as e:
                logger.error(f"[DatasetBuilder] {ai} 빌드 실패: {e}")

        return results

    # ──────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────

    def _warn_class_imbalance(self, y: pd.Series, ai_name: str) -> None:
        """포지티브 비율이 극단적이면 경고 (클래스 불균형 → 모델 편향 위험)."""
        pos_rate = y.mean()
        spw = (1 - pos_rate) / pos_rate if pos_rate > 0 else 999
        if pos_rate < 0.05:
            logger.warning(
                f"[DatasetBuilder] {ai_name} 포지티브 비율 {pos_rate:.1%} < 5% "
                f"(scale_pos_weight≈{spw:.1f}) — 샘플 부족, 레이블 완화 고려"
            )
        elif pos_rate < 0.20:
            logger.info(
                f"[DatasetBuilder] {ai_name} 포지티브 비율 {pos_rate:.1%} "
                f"(scale_pos_weight≈{spw:.1f}) — scale_pos_weight 자동 적용"
            )
        elif pos_rate > 0.70:
            logger.warning(
                f"[DatasetBuilder] {ai_name} 포지티브 비율 {pos_rate:.1%} > 70% "
                "— 레이블 품질 확인 권장"
            )
