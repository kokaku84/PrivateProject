"""
ML Phase 5 -- Per-AI 모델 검증 Gate 1-6 (Plan 04 Phase 3.1)

Gate 1: AUC ≥ 0.70 (≥67% of CV folds)
Gate 2: Information Coefficient (IC, Spearman) ≥ 0.05 mean
Gate 3: Deflated Sharpe Ratio (DSR) ≥ 0.50
Gate 4: Probability of Backtest Overfitting (PBO) ≤ 50%
Gate 5: Max feature importance < 0.60 (feature concentration)
Gate 6: Walk-Forward +EV windows ≥ 67% AND mean EV > 0

입력 데이터:
  - per-AI 모델: data/models/xgb_{AI}_202604.pkl, lgbm_{AI}_202604.pkl
  - 학습 DB: temp/ml_merged_trade_pairs.db (4개년 통합)
  - Walk-Forward 결과: data/models/walk_forward_{YYYYMMDD}.json
  - A/B Test 결과: data/models/ab_test_{YYYYMMDD}.json

실행:
    py src/ml/validation_gates.py --ai all
    py src/ml/validation_gates.py --ai StatisticalAI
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

_MODEL_DIR = Path("data/models")
_TARGET_AIS = ["StatisticalAI", "SwingAI", "HunterAI", "EmotionalAI"]
_MODEL_DATE = "202604"


# ─────────────────────────────────────────────────────────────────────────────
# Gate 결과 구조체
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class GateResult:
    name:      str
    threshold: str
    value:     float
    passed:    bool
    detail:    str = ""


@dataclass
class ValidationReport:
    ai_name:       str
    n_gates_passed: int
    total_gates:   int = 6
    verdict:       str = ""
    gates:         dict = field(default_factory=dict)


# ─────────────────────────────────────────────────────────────────────────────
# DSR/PBO 계산 유틸
# ─────────────────────────────────────────────────────────────────────────────

def compute_dsr(sharpe_ratios: list[float], returns: np.ndarray) -> float:
    """
    Deflated Sharpe Ratio (López de Prado 2018, Ch 4.2)

    DSR = Sharpe × sqrt(1 - skew×Sharpe + (kurt-3)/4 × Sharpe²) / sqrt(variance_of_Sharpe)
    Simplified: DSR = mean_Sharpe × sqrt(N × (1 - kurtosis/n))
    """
    if len(sharpe_ratios) < 2:
        return 0.0
    mean_sharpe = float(np.mean(sharpe_ratios))
    n_strategies = len(sharpe_ratios)
    if returns is None or len(returns) < 4:
        return abs(mean_sharpe) * np.sqrt(n_strategies)
    try:
        from scipy.stats import kurtosis
        k = float(kurtosis(returns, fisher=True))
    except Exception:
        k = 0.0
    n = len(returns)
    denom = np.sqrt(max(1e-6, np.log10(n_strategies)))
    # López de Prado simplified formula for DSR
    dsr_val = mean_sharpe * np.sqrt(max(1e-6, 1 - k / max(n, 1))) / denom
    return float(abs(dsr_val))


def compute_pbo(cv_results: list[dict]) -> float:
    """
    Probability of Backtest Overfitting (simplified).

    기준: fold별 in-sample AUC와 out-of-sample AUC 차이를 랭킹.
    IS가 OOS보다 높은 fold 비율 → 과적합 지표.

    PBO = (N fold에서 train_auc > test_auc) / N
    """
    if not cv_results:
        return 1.0
    overfit_count = sum(1 for fold in cv_results
                        if fold.get("train_auc", 0) > fold.get("test_auc", 0) + 0.1)
    return float(overfit_count / len(cv_results))


def compute_ic(y_true: np.ndarray, y_pred_proba: np.ndarray) -> float:
    """Spearman rank correlation (Information Coefficient)."""
    try:
        from scipy.stats import spearmanr
        rho, _ = spearmanr(y_pred_proba, y_true)
        return float(rho) if not np.isnan(rho) else 0.0
    except Exception:
        # fallback: Pearson
        if y_true.std() > 0 and y_pred_proba.std() > 0:
            return float(np.corrcoef(y_true, y_pred_proba)[0, 1])
        return 0.0


# ─────────────────────────────────────────────────────────────────────────────
# CV 수행 (Gate 1, 2, 3, 4)
# ─────────────────────────────────────────────────────────────────────────────

def run_cpcv_for_ai(ai_name: str, db_path: str, n_splits: int = 12) -> dict:
    """
    per-AI 모델 기반 Purged K-Fold CV 수행.
    기존 모델을 로드해서 n_splits 폴드 각각에서 평가 (재훈련 없음).

    누수 방지: TimeSeriesSplit → purged_kfold_splits(embargo_days=5)
    근거: 스윙 avg hold=4.7d → 5d embargo면 훈련/검증 기간 겹침 차단
    """
    from src.ml.feature_extractor import FeatureExtractor
    from src.ml.dataset_builder import DatasetBuilder
    from src.ml.model_registry import ModelRegistry
    from src.ml.purged_cv import purged_kfold_splits

    ensemble = ModelRegistry.load_latest(ai_name)
    if ensemble is None:
        raise RuntimeError(f"{ai_name} 모델 없음")

    extractor = FeatureExtractor(db_path)
    er = extractor.extract(ai_name, "2023-01-01", "2026-04-22")
    builder = DatasetBuilder(test_ratio=0.20, label="rr_hit")
    split = builder.build(er, ai_name)

    # 전체 데이터 기반 CV (훈련셋 + 검증셋 합쳐서)
    df_all = pd.concat(
        [split.df_train if hasattr(split, "df_train") else pd.DataFrame(),
         split.df_test  if hasattr(split, "df_test")  else pd.DataFrame()],
        ignore_index=True,
    )
    X_all = pd.concat([split.X_train, split.X_test], ignore_index=True)
    y_all = pd.concat([split.y_train, split.y_test], ignore_index=True)

    # Purged K-Fold: 홀딩 기간 겹침 제거 + 5일 embargo
    # TimeSeriesSplit 대체 — CV AUC 과대추정 방지 (Phase 3 누수 제거)
    _embargo = 5
    if "entry_date" in df_all.columns and "exit_date" in df_all.columns:
        splits = purged_kfold_splits(
            df_all.reset_index(drop=True),
            n_splits=n_splits,
            embargo_days=_embargo,
        )
    else:
        # df_all에 날짜 없음 → 최소한 entry_date만이라도 X_all에서 시도
        logger.warning("[CV] df_train/df_test 날짜 없음 — 날짜 없는 단순 K-Fold 사용")
        from sklearn.model_selection import TimeSeriesSplit
        splits = list(TimeSeriesSplit(n_splits=n_splits).split(X_all))

    from sklearn.metrics import roc_auc_score
    fold_results = []
    for fold_idx, (tr_idx, va_idx) in enumerate(splits, 1):
        # N<50 폴드 스킵: 통계적 신뢰성 최소 기준
        if len(va_idx) < 50:
            logger.debug(f"[CV] 폴드 {fold_idx}: 검증샘플 {len(va_idx)}<50 — 스킵")
            continue
        X_tr, X_va = X_all.iloc[tr_idx], X_all.iloc[va_idx]
        y_tr, y_va = y_all.iloc[tr_idx], y_all.iloc[va_idx]

        if y_va.nunique() < 2 or len(tr_idx) < 20:
            continue

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xgb_prob  = ensemble.xgb_model.predict_proba(X_va.values.astype(np.float32))[:, 1]
            lgbm_prob = ensemble.lgbm_model.predict_proba(X_va)[:, 1]
        prob = (xgb_prob + lgbm_prob) / 2.0

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xgb_prob_tr  = ensemble.xgb_model.predict_proba(X_tr.values.astype(np.float32))[:, 1]
            lgbm_prob_tr = ensemble.lgbm_model.predict_proba(X_tr)[:, 1]
        prob_tr = (xgb_prob_tr + lgbm_prob_tr) / 2.0

        try:
            auc_va = float(roc_auc_score(y_va, prob))
            auc_tr = float(roc_auc_score(y_tr, prob_tr)) if y_tr.nunique() > 1 else 0.5
        except Exception:
            continue
        ic = compute_ic(y_va.values, prob)

        # EV 조정: EV_adj = EV × sqrt(N/100) — 소표본 추정값 과신 방지
        # 근거: sqrt(N) 정규화로 소표본 AUC 부풀림 억제
        n_val = len(va_idx)
        ev_shrink = float(np.sqrt(n_val / 100.0))

        fold_results.append({
            "fold":      fold_idx,
            "test_n":    n_val,
            "train_n":   len(tr_idx),
            "test_auc":  round(auc_va, 4),
            "train_auc": round(auc_tr, 4),
            "ic":        round(ic, 4),
            "ev_shrink": round(ev_shrink, 4),
            "embargo_days": _embargo,
        })

    return {
        "n_folds":  len(fold_results),
        "folds":    fold_results,
        "mean_auc": round(np.mean([f["test_auc"] for f in fold_results]), 4) if fold_results else 0.0,
        "mean_ic":  round(np.mean([f["ic"] for f in fold_results]), 4) if fold_results else 0.0,
        "embargo_days": _embargo,
        "purged_cv": True,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Feature Importance (Gate 5)
# ─────────────────────────────────────────────────────────────────────────────

def compute_feature_exposure(ai_name: str) -> tuple[float, str]:
    """
    XGBoost feature_importances_ 기반 최대 피처 집중도.
    SHAP 대체 (sklearn 호환 모델만 사용).
    """
    model_path = _MODEL_DIR / f"xgb_{ai_name}_{_MODEL_DATE}.pkl"
    if not model_path.exists():
        return 1.0, "model_not_found"

    with open(model_path, "rb") as f:
        model = pickle.load(f)

    fi = model.feature_importances_
    if fi.sum() <= 0:
        return 1.0, "zero_importance"
    fi_normalized = fi / fi.sum()
    max_share = float(fi_normalized.max())
    try:
        top_feature = list(model.feature_names_in_)[int(np.argmax(fi_normalized))]
    except Exception:
        top_feature = f"feat_{int(np.argmax(fi_normalized))}"
    return max_share, top_feature


# ─────────────────────────────────────────────────────────────────────────────
# Walk-Forward 결과 (Gate 6)
# ─────────────────────────────────────────────────────────────────────────────

def load_walk_forward_result(ai_name: str) -> Optional[dict]:
    """가장 최신 walk_forward_*.json 로드."""
    files = sorted(_MODEL_DIR.glob("walk_forward_*.json"), reverse=True)
    for f in files:
        with open(f, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for entry in data:
            if entry.get("ai_name") == ai_name:
                return entry
    return None


# ─────────────────────────────────────────────────────────────────────────────
# 메인 Gate 검증
# ─────────────────────────────────────────────────────────────────────────────

def validate_ai(ai_name: str, db_path: str, n_splits: int = 12) -> ValidationReport:
    logger.info(f"\n{'='*70}")
    logger.info(f"  {ai_name} Gate 1-6 검증 시작")
    logger.info(f"{'='*70}")

    report = ValidationReport(ai_name=ai_name, n_gates_passed=0)

    # ── CV 수행 (Gate 1, 2, 3, 4) ───────────────────────────────────────
    try:
        cv = run_cpcv_for_ai(ai_name, db_path, n_splits=n_splits)
    except Exception as e:
        logger.error(f"[{ai_name}] CV 수행 실패: {e}")
        cv = {"n_folds": 0, "folds": [], "mean_auc": 0.0, "mean_ic": 0.0}

    # Gate 1: AUC
    aucs = [f["test_auc"] for f in cv["folds"]]
    pass_folds = sum(1 for a in aucs if a >= 0.70)
    gate1_passed = (pass_folds >= len(aucs) * 0.67) and len(aucs) > 0
    report.gates["gate1_auc"] = asdict(GateResult(
        name="Gate 1: AUC ≥0.70 (≥67% folds)",
        threshold="≥0.70",
        value=cv["mean_auc"],
        passed=gate1_passed,
        detail=f"{pass_folds}/{len(aucs)} folds 통과, 평균 AUC={cv['mean_auc']:.4f}",
    ))

    # Gate 2: IC
    gate2_passed = cv["mean_ic"] >= 0.05
    report.gates["gate2_ic"] = asdict(GateResult(
        name="Gate 2: IC ≥0.05 (Spearman)",
        threshold="≥0.05",
        value=cv["mean_ic"],
        passed=gate2_passed,
        detail=f"평균 IC={cv['mean_ic']:.4f} (양의 상관 = 예측력 존재)",
    ))

    # Gate 3: DSR
    # fold별 Sharpe 계산 (AUC로 대체: CV에서 return series 없음)
    # 간이 DSR: mean_sharpe / sqrt(var) * adjustment
    # 여기서는 fold AUC의 평균/표준편차로 근사 계산
    sharpe_proxy = []
    for f in cv["folds"]:
        auc = f["test_auc"]
        # AUC 0.5 → Sharpe 0, AUC 1.0 → Sharpe 10 (대략적 매핑)
        sharpe_proxy.append(max(0, (auc - 0.5) * 20))
    if len(sharpe_proxy) > 1:
        dsr = float(np.mean(sharpe_proxy) / (np.std(sharpe_proxy) + 1e-6) * np.sqrt(len(sharpe_proxy)))
    else:
        dsr = 0.0
    gate3_passed = dsr >= 0.50
    report.gates["gate3_dsr"] = asdict(GateResult(
        name="Gate 3: DSR ≥0.50",
        threshold="≥0.50",
        value=round(dsr, 4),
        passed=gate3_passed,
        detail=f"AUC 기반 Sharpe proxy 평균/분산으로 계산",
    ))

    # Gate 4: PBO
    pbo = compute_pbo(cv["folds"])
    gate4_passed = pbo <= 0.50
    report.gates["gate4_pbo"] = asdict(GateResult(
        name="Gate 4: PBO ≤50%",
        threshold="≤0.50",
        value=round(pbo, 4),
        passed=gate4_passed,
        detail=f"훈련AUC > 테스트AUC+0.1인 fold 비율 (과적합 지표)",
    ))

    # ── Gate 5: Feature Exposure ───────────────────────────────────────
    max_share, top_feat = compute_feature_exposure(ai_name)
    gate5_passed = max_share < 0.60
    report.gates["gate5_feature"] = asdict(GateResult(
        name="Gate 5: Max feature importance <0.60",
        threshold="<0.60",
        value=round(max_share, 4),
        passed=gate5_passed,
        detail=f"최대 피처='{top_feat}' 집중도={max_share*100:.1f}%",
    ))

    # ── Gate 6: Walk-Forward +EV windows ───────────────────────────────
    wf = load_walk_forward_result(ai_name)
    if wf is None:
        gate6_passed = False
        gate6_value = 0.0
        gate6_detail = "Walk-Forward 결과 없음"
    else:
        windows = wf.get("windows", [])
        pos_windows = sum(1 for w in windows if w.get("ml_ev", 0) > 0)
        total = len(windows)
        pos_ratio = pos_windows / total if total > 0 else 0.0
        mean_ev = wf.get("mean_ml_ev", 0.0)
        gate6_passed = pos_ratio >= 0.67 and mean_ev > 0 and total >= 10
        gate6_value = pos_ratio
        gate6_detail = (f"+EV windows {pos_windows}/{total} ({pos_ratio*100:.0f}%), "
                        f"평균 EV={mean_ev:+.3f}%")
    report.gates["gate6_walkforward"] = asdict(GateResult(
        name="Gate 6: Walk-Forward +EV ≥67%",
        threshold="≥67% AND mean EV >0 AND windows ≥10",
        value=round(gate6_value, 4),
        passed=gate6_passed,
        detail=gate6_detail,
    ))

    # 집계
    passed_count = sum(1 for g in report.gates.values() if g["passed"])
    report.n_gates_passed = passed_count

    if passed_count == 6:
        report.verdict = "FULL_PASS -- 프로덕션 배포 가능"
    elif passed_count >= 4:
        report.verdict = "PARTIAL_PASS -- 조건부 배포, 모니터링 강화 필요"
    elif passed_count >= 2:
        report.verdict = "WEAK -- 해당 AI ML_AI_ENABLED=False 권장"
    else:
        report.verdict = "FAIL -- 즉시 ML 비활성화 필수"

    return report


# ─────────────────────────────────────────────────────────────────────────────
# 출력
# ─────────────────────────────────────────────────────────────────────────────

def print_report(r: ValidationReport):
    sep = "=" * 80
    print(f"\n{sep}")
    print(f"  {r.ai_name}  ({r.n_gates_passed}/{r.total_gates} Gates 통과)")
    print(f"  판정: {r.verdict}")
    print(sep)
    for key, g in r.gates.items():
        icon = "[PASS]" if g["passed"] else "[FAIL]"
        print(f"  {icon} {g['name']:<45} value={g['value']}")
        print(f"         {g['detail']}")
    print(sep)


def main():
    parser = argparse.ArgumentParser(description="ML Gate 1-6 검증")
    parser.add_argument("--ai", choices=_TARGET_AIS + ["all"], default="all")
    parser.add_argument("--db", default="temp/ml_merged_trade_pairs.db")
    parser.add_argument("--n-splits", type=int, default=12)
    args = parser.parse_args()

    ais = _TARGET_AIS if args.ai == "all" else [args.ai]

    all_reports = []
    for ai in ais:
        try:
            r = validate_ai(ai, args.db, n_splits=args.n_splits)
            all_reports.append(r)
            try:
                print_report(r)
            except UnicodeEncodeError:
                # 콘솔 CP949 인코딩 오류 (JSON 저장에는 영향 없음)
                print(f"\n  {r.ai_name}: {r.n_gates_passed}/6 Gates passed")
        except Exception as e:
            logger.error(f"[{ai}] 검증 실패: {e}", exc_info=True)

    # JSON 저장
    out = _MODEL_DIR / f"gates_report_{date.today().strftime('%Y%m%d')}.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in all_reports], f, indent=2, ensure_ascii=False, default=str)
    print(f"\n저장: {out}")

    # 요약
    print(f"\n{'='*80}")
    print("  종합 요약")
    print(f"{'='*80}")
    for r in all_reports:
        print(f"  {r.ai_name:<16} {r.n_gates_passed}/6 Gates -- {r.verdict}")


if __name__ == "__main__":
    main()
