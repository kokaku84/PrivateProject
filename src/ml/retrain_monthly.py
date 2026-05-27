"""
Phase 5-B: 월별 재훈련 스크립트

사용:
    py src/ml/retrain_monthly.py --ai StatisticalAI --months 6
    py src/ml/retrain_monthly.py --ai SwingAI --months 6
    py src/ml/retrain_monthly.py --all --months 6

매월 첫 거래일 실행 권장.
AUC < 0.55이면 경고 + 기존 모델 유지 (rule-only fallback 안전).
AUC 개선 시에만 새 모델로 교체.
"""
from __future__ import annotations

import argparse
import json
import logging
import pickle
import shutil
from datetime import date, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

_MODEL_DIR = Path("data/models")
_AUC_MIN_THRESHOLD = 0.55   # 이 미만이면 랜덤 수준 — 기존 모델 유지
_TARGET_AIS = ["StatisticalAI", "HunterAI", "SwingAI"]   # Phase 4 통합 대상


def _get_date_range(months: int) -> tuple[str, str]:
    """오늘 기준 최근 N개월 범위 반환 (months > 12도 정확히 처리)."""
    end = date.today()
    # 0-indexed month 계산: year*12 + (month-1) - months
    m0 = end.year * 12 + (end.month - 1) - months
    start = date(m0 // 12, m0 % 12 + 1, 1)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def retrain_one(ai_name: str, months: int, db_path: str = "data/portfolio_persist.db") -> dict:
    """
    단일 AI 재훈련.

    Returns:
        dict — ai_name, model_date, new_auc, prev_auc, replaced (bool), reason
    """
    import sys, os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

    from src.ml.feature_extractor import FeatureExtractor
    from src.ml.dataset_builder import DatasetBuilder
    from src.ml.train_xgb import train_xgb
    from src.ml.train_lgbm import train_lgbm
    from src.ml.ensemble import MLEnsemble
    from src.ml.model_registry import ModelRegistry

    start_date, end_date = _get_date_range(months)
    model_date = date.today().strftime("%Y%m")

    logger.info(f"[retrain] {ai_name}: {start_date} ~ {end_date} (최근 {months}개월)")

    # 1) 피처 추출 + 데이터셋 빌드
    extractor = FeatureExtractor(db_path)
    try:
        er = extractor.extract(ai_name, start_date, end_date)
    except ValueError as e:
        return {"ai_name": ai_name, "replaced": False, "reason": str(e)}

    builder = DatasetBuilder()
    split = builder.build(er, ai_name)

    # 2) 임시 경로에 신규 모델 훈련
    tmp_dir = _MODEL_DIR / f"_tmp_{ai_name}_{model_date}"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        xgb_result  = train_xgb(split, ai_name, f"tmp_{model_date}")
        lgbm_result = train_lgbm(split, ai_name, f"tmp_{model_date}")
        new_auc = round((xgb_result["auc_test"] + lgbm_result["auc_test"]) / 2, 4)

        # 3) 기존 모델 AUC 확인
        prev_auc = _load_prev_auc(ai_name)

        logger.info(f"[retrain] {ai_name}: 신규 AUC={new_auc:.4f}  기존 AUC={prev_auc:.4f}")

        # 4) 교체 판단
        if new_auc < _AUC_MIN_THRESHOLD:
            reason = f"AUC {new_auc:.4f} < {_AUC_MIN_THRESHOLD} (random) -- keep existing"
            logger.warning(f"[retrain] {ai_name}: {reason}")
            replaced = False
        elif new_auc <= prev_auc:
            reason = f"AUC {new_auc:.4f} <= prev {prev_auc:.4f} -- no improvement, keep existing"
            logger.info(f"[retrain] {ai_name}: {reason}")
            replaced = False
        else:
            # 교체: 임시 파일 → 정식 경로로 이동
            _swap_models(ai_name, model_date)
            best_alpha = MLEnsemble.optimize_alpha(split, ai_name, model_date)
            ModelRegistry.invalidate(ai_name)
            reason = f"AUC {new_auc:.4f} > prev {prev_auc:.4f} -- replaced"
            logger.info(f"[retrain] {ai_name}: {reason}  alpha={best_alpha:.2f}")
            replaced = True

        return {
            "ai_name":    ai_name,
            "model_date": model_date,
            "new_auc":    new_auc,
            "prev_auc":   prev_auc,
            "replaced":   replaced,
            "reason":     reason,
            "xgb_auc":    xgb_result["auc_test"],
            "lgbm_auc":   lgbm_result["auc_test"],
        }

    finally:
        # 임시 디렉터리 정리
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        # 임시 모델 파일 정리
        for f in _MODEL_DIR.glob(f"*_tmp_{model_date}*"):
            f.unlink(missing_ok=True)


def _load_prev_auc(ai_name: str) -> float:
    """기존 최신 모델의 alpha.json에서 best_auc 로드. 없으면 0.50."""
    from src.ml.model_registry import ModelRegistry
    latest_date = ModelRegistry._find_latest_date(ai_name)
    if not latest_date:
        return 0.50
    alpha_path = _MODEL_DIR / f"alpha_{ai_name}_{latest_date}.json"
    if alpha_path.exists():
        with open(alpha_path) as f:
            data = json.load(f)
            return float(data.get("best_auc", 0.50))
    return 0.50


def _swap_models(ai_name: str, model_date: str) -> None:
    """임시 훈련 파일을 정식 경로로 이동."""
    for prefix in ("xgb", "lgbm"):
        tmp_path = _MODEL_DIR / f"{prefix}_{ai_name}_tmp_{model_date}.pkl"
        new_path = _MODEL_DIR / f"{prefix}_{ai_name}_{model_date}.pkl"
        if tmp_path.exists():
            shutil.move(str(tmp_path), str(new_path))


def main():
    parser = argparse.ArgumentParser(description="월별 ML 모델 재훈련")
    parser.add_argument("--ai",     choices=_TARGET_AIS + ["all"], default="all",
                        help="재훈련 대상 AI (기본: all)")
    parser.add_argument("--months", type=int, default=6,
                        help="학습 기간 (개월, 기본: 6)")
    parser.add_argument("--db",     default="data/portfolio_persist.db",
                        help="trade_pairs DB 경로")
    args = parser.parse_args()

    ais = _TARGET_AIS if args.ai == "all" else [args.ai]

    print(f"\n{'='*60}")
    print(f"Monthly retrain -- last {args.months} months")
    print(f"{'='*60}")

    results = []
    for ai in ais:
        result = retrain_one(ai, args.months, args.db)
        results.append(result)

    print(f"\n{'='*60}")
    print("Retrain summary")
    print(f"{'='*60}")
    for r in results:
        icon = "[OK]" if r.get("replaced") else "[--]"
        print(f"  {icon} {r['ai_name']}: {r.get('reason', 'N/A')}")

    # 결과 저장
    out_path = _MODEL_DIR / f"retrain_log_{date.today().strftime('%Y%m%d')}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nSaved: {out_path}")


if __name__ == "__main__":
    main()
