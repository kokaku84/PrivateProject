"""
Phase 4-C: 모델 레지스트리
data/models/ 에서 최신 월별 모델 자동 로드. 없으면 None (rule-only fallback).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_MODEL_DIR = Path("data/models")


class ModelRegistry:
    """
    data/models/xgb_{ai_name}_{YYYYMM}.pkl + lgbm_{ai_name}_{YYYYMM}.pkl 을 스캔,
    가장 최신 월 모델 MLEnsemble 반환.

    사용 예:
        ensemble = ModelRegistry.load_latest("StatisticalAI")
        if ensemble is not None:
            score = ensemble.predict(rule_score, features)
    """

    # 이미 로드한 모델 캐싱 (프로세스 재시작 전까지 유효)
    _cache: dict[str, object] = {}

    @classmethod
    def load_latest(cls, ai_name: str) -> Optional[object]:  # MLEnsemble | None
        """
        가장 최신 월별 모델 로드. 파일 없으면 None 반환 (rule-only fallback).

        Args:
            ai_name: "StatisticalAI" | "SwingAI" | "HunterAI" | "EmotionalAI"

        Returns:
            MLEnsemble 또는 None
        """
        if ai_name in cls._cache:
            return cls._cache[ai_name]

        latest_date = cls._find_latest_date(ai_name)
        if latest_date is None:
            logger.debug(f"[ModelRegistry] {ai_name}: 학습된 모델 없음 → rule-only")
            return None

        try:
            from src.ml.ensemble import MLEnsemble
            ensemble = MLEnsemble.load(ai_name, latest_date)
            cls._cache[ai_name] = ensemble
            logger.info(f"[ModelRegistry] {ai_name}: {latest_date} 모델 로드 완료")
            return ensemble
        except Exception as e:
            logger.warning(f"[ModelRegistry] {ai_name} 모델 로드 실패: {e} → rule-only")
            return None

    @classmethod
    def invalidate(cls, ai_name: Optional[str] = None) -> None:
        """캐시 무효화 (월별 재훈련 후 호출)."""
        if ai_name is None:
            cls._cache.clear()
        else:
            cls._cache.pop(ai_name, None)

    @classmethod
    def list_available(cls) -> dict[str, list[str]]:
        """
        사용 가능한 모델 목록 반환.
        Returns: {"StatisticalAI": ["202603", "202604"], ...}
        """
        result: dict[str, list[str]] = {}
        if not _MODEL_DIR.exists():
            return result

        pattern = re.compile(r"xgb_(.+)_(\d{6})\.pkl$")
        for path in sorted(_MODEL_DIR.glob("xgb_*.pkl")):
            m = pattern.match(path.name)
            if m:
                ai, date = m.group(1), m.group(2)
                result.setdefault(ai, []).append(date)

        return result

    @classmethod
    def _find_latest_date(cls, ai_name: str) -> Optional[str]:
        """ai_name에 대한 최신 YYYYMM 문자열 반환."""
        if not _MODEL_DIR.exists():
            return None

        xgb_paths = sorted(_MODEL_DIR.glob(f"xgb_{ai_name}_*.pkl"))
        lgbm_paths = sorted(_MODEL_DIR.glob(f"lgbm_{ai_name}_*.pkl"))

        if not xgb_paths or not lgbm_paths:
            return None

        pattern = re.compile(rf"xgb_{re.escape(ai_name)}_(\d{{6}})\.pkl$")
        dates = []
        for path in xgb_paths:
            m = pattern.match(path.name)
            if m:
                date_str = m.group(1)
                # 대응하는 lgbm 파일도 있어야 유효
                lgbm_path = _MODEL_DIR / f"lgbm_{ai_name}_{date_str}.pkl"
                if lgbm_path.exists():
                    dates.append(date_str)

        return dates[-1] if dates else None
