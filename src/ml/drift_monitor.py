"""
Phase 5-C: 피처 드리프트 모니터링

훈련 분포 vs 현재 추론 분포 비교 (KS test).
드리프트 감지 시 로그 경고 + 재훈련 권장.

사용:
    # 세션 종료 후 자동 호출 (pipeline.py 연동)
    monitor = DriftMonitor("StatisticalAI", "202604")
    report = monitor.check(current_features_df)

    # 독립 실행 (DB에서 최근 30일 샘플링)
    py src/ml/drift_monitor.py --ai StatisticalAI --days 30
"""
from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

_MODEL_DIR   = Path("data/models")
_KS_P_THRESH = 0.05    # p < 0.05 → 드리프트 감지
_FILL_WARN   = 0.50    # 수급 피처 미수집 50% 초과 시 경고


@dataclass
class DriftReport:
    ai_name:       str
    model_date:    str
    checked_at:    str
    drifted_features: list[str] = field(default_factory=list)
    fill_warnings:    list[str] = field(default_factory=list)
    ks_results:       dict      = field(default_factory=dict)   # {feature: {"stat": float, "p": float}}
    retrain_recommended: bool   = False

    def summary(self) -> str:
        lines = [f"[DriftMonitor] {self.ai_name} ({self.model_date}) @ {self.checked_at}"]
        if self.drifted_features:
            lines.append(f"  ⚠️  드리프트 감지: {self.drifted_features}")
        if self.fill_warnings:
            lines.append(f"  ⚠️  미수집 경고: {self.fill_warnings}")
        if self.retrain_recommended:
            lines.append("  🔄 재훈련 권장")
        else:
            lines.append("  ✅ 분포 정상")
        return "\n".join(lines)


class DriftMonitor:
    """
    훈련 데이터 분포 vs 현재 추론 샘플 분포 비교.

    사용 예:
        monitor = DriftMonitor("StatisticalAI", "202604")
        report  = monitor.check(current_features_df)
        print(report.summary())
    """

    def __init__(self, ai_name: str, model_date: str,
                 db_path: str = "data/portfolio_persist.db") -> None:
        self.ai_name    = ai_name
        self.model_date = model_date
        self._db_path   = db_path
        self._train_stats = self._load_train_stats()

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def check(self, current_df: pd.DataFrame) -> DriftReport:
        """
        현재 피처 DataFrame vs 훈련 분포 비교.

        Args:
            current_df: 최근 세션의 피처 행렬 (feature_extractor 출력과 동일 컬럼)

        Returns:
            DriftReport
        """
        from scipy import stats

        report = DriftReport(
            ai_name    = self.ai_name,
            model_date = self.model_date,
            checked_at = date.today().isoformat(),
        )

        if self._train_stats is None:
            logger.warning(f"[DriftMonitor] {self.ai_name}: 훈련 통계 없음 — 스킵")
            return report

        for feature, train_vals in self._train_stats.items():
            if feature not in current_df.columns:
                continue

            curr_vals = current_df[feature].dropna().values
            if len(curr_vals) < 10:
                continue

            # KS test
            ks_stat, p_val = stats.ks_2samp(train_vals, curr_vals)
            report.ks_results[feature] = {"stat": round(float(ks_stat), 4),
                                          "p": round(float(p_val), 4)}

            if p_val < _KS_P_THRESH:
                report.drifted_features.append(feature)
                logger.warning(
                    f"[MLDrift] {feature} 분포 이탈 감지 — "
                    f"KS={ks_stat:.3f} p={p_val:.4f} — 재훈련 권장"
                )

        # 수급 피처 미수집 비율 체크
        for col in ("entry_foreign_ratio", "entry_inst_ratio"):
            if col in current_df.columns:
                miss_rate = (current_df[col] == -1.0).mean()
                if miss_rate > _FILL_WARN:
                    report.fill_warnings.append(f"{col} 미수집 {miss_rate:.0%}")
                    logger.warning(f"[MLDrift] {col} 미수집 {miss_rate:.0%} > {_FILL_WARN:.0%}")

        # 재훈련 권장 조건: 드리프트 피처 3개 이상 OR 핵심 피처 드리프트
        core = {"entry_rsi14", "entry_global_idx", "entry_rule_score", "entry_vol_ratio"}
        core_drifted = core & set(report.drifted_features)
        report.retrain_recommended = len(report.drifted_features) >= 3 or bool(core_drifted)

        return report

    def check_from_db(self, days: int = 30) -> DriftReport:
        """
        DB에서 최근 N일 trade_pairs를 샘플링해서 드리프트 체크.

        Args:
            days: 최근 며칠 데이터를 현재 분포로 사용할지

        Returns:
            DriftReport
        """
        import sqlite3

        cutoff = (date.today() - timedelta(days=days)).isoformat()
        query  = f"""
            SELECT * FROM trade_pairs
            WHERE ai_name = ? AND entry_date >= ? AND exit_date IS NOT NULL
        """
        with sqlite3.connect(self._db_path) as conn:
            df = pd.read_sql_query(query, conn, params=(self.ai_name, cutoff))

        if df.empty:
            logger.warning(f"[DriftMonitor] {self.ai_name}: 최근 {days}일 데이터 없음")
            return DriftReport(
                ai_name=self.ai_name, model_date=self.model_date,
                checked_at=date.today().isoformat()
            )

        logger.info(f"[DriftMonitor] {self.ai_name}: 최근 {days}일 {len(df)}건 로드")
        return self.check(df)

    # ──────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────

    def _load_train_stats(self) -> Optional[dict]:
        """
        훈련 시 저장한 분포 통계 로드.
        없으면 DB에서 전체 훈련 데이터를 직접 읽어 계산.
        """
        stats_path = _MODEL_DIR / f"drift_stats_{self.ai_name}_{self.model_date}.json"
        if stats_path.exists():
            with open(stats_path) as f:
                data = json.load(f)
            return {k: np.array(v) for k, v in data.items()}

        # stats 파일 없으면 DB에서 직접 계산 후 저장
        return self._compute_and_save_train_stats()

    def _compute_and_save_train_stats(self) -> Optional[dict]:
        """DB 전체 데이터에서 피처 분포 계산 후 JSON 저장."""
        import sqlite3

        try:
            import sys, os
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from src.ml.feature_extractor import FeatureExtractor, _CORE_FEATURES

            extractor = FeatureExtractor(self._db_path)
            er = extractor.extract(self.ai_name, "2025-01-01", date.today().isoformat(),
                                   min_samples=1)
            df = er.df

            stats_dict: dict[str, list] = {}
            for col in _CORE_FEATURES:
                if col in df.columns:
                    vals = df[col].replace(-1.0, np.nan).dropna().values.tolist()
                    if len(vals) >= 10:
                        stats_dict[col] = vals

            stats_path = _MODEL_DIR / f"drift_stats_{self.ai_name}_{self.model_date}.json"
            _MODEL_DIR.mkdir(parents=True, exist_ok=True)
            with open(stats_path, "w") as f:
                json.dump(stats_dict, f)

            logger.info(f"[DriftMonitor] {self.ai_name}: 훈련 통계 저장 → {stats_path}")
            return {k: np.array(v) for k, v in stats_dict.items()}

        except Exception as e:
            logger.warning(f"[DriftMonitor] {self.ai_name}: 훈련 통계 계산 실패: {e}")
            return None


def main():
    parser = argparse.ArgumentParser(description="피처 드리프트 모니터링")
    parser.add_argument("--ai",   choices=["StatisticalAI", "SwingAI", "all"], default="all")
    parser.add_argument("--days", type=int, default=30, help="현재 분포 샘플링 기간 (일)")
    parser.add_argument("--date", default="202604", dest="model_date",
                        help="모델 버전 (기본: 202604)")
    args = parser.parse_args()

    ais = ["StatisticalAI", "SwingAI"] if args.ai == "all" else [args.ai]

    for ai in ais:
        monitor = DriftMonitor(ai, args.model_date)
        report  = monitor.check_from_db(args.days)
        print(report.summary())

        # 결과 저장
        out_path = _MODEL_DIR / f"drift_report_{ai}_{date.today().strftime('%Y%m%d')}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            import dataclasses
            json.dump(dataclasses.asdict(report), f, indent=2, ensure_ascii=False)
        print(f"  저장: {out_path}")


if __name__ == "__main__":
    main()
