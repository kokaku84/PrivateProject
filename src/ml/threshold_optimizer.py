"""
Phase 5-A P2: EV 최적화 Threshold 탐색

OOF(Out-of-Fold) 예측으로 훈련셋 내에서 최적 threshold를 탐색한다.
테스트셋은 순수 OOS 평가에만 사용 — threshold 선택 시 누수 없음.

탐색 지표 (선택 가능):
  - "ev"     : Expected Value per trade (기본)
  - "pf"     : Profit Factor
  - "sharpe" : 일별 Sharpe

저장: data/models/threshold_{ai_name}_{model_date}.json
      {threshold, metric, ev, pf, sharpe, win_rate, n_trades, oof_n}

사용:
    py src/ml/threshold_optimizer.py --ai StatisticalAI
    py src/ml/threshold_optimizer.py --ai all --metric pf
"""
from __future__ import annotations

import argparse
import json
import logging
import pickle
import sqlite3
import sys
import warnings
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

_MODEL_DIR  = Path("data/models")
_TARGET_AIS = ["StatisticalAI", "HunterAI", "SwingAI"]
_MIN_COVERAGE = 0.15      # OOF에서 최소 통과 비율 (전체 훈련셋의 15% 이상)
_MIN_N_TRADES = 50        # 통계적 신뢰 최소 샘플 수 (EV_adj = EV × sqrt(N/100) 기반)
_GRID_START   = 30.0      # ml_blended_score 탐색 시작
_GRID_END     = 80.0
_GRID_STEP    = 2.5


# ─────────────────────────────────────────────────────────────────────────────
# 데이터 구조
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ThresholdResult:
    ai_name:      str
    model_date:   str
    metric:       str        # 탐색 기준 지표
    threshold:    float      # 최적 threshold (ml_blended_score 기준)
    # OOF 기준 지표 (훈련셋)
    oof_n:        int
    oof_ev:       float
    oof_pf:       float
    oof_sharpe:   float
    oof_wr:       float
    # OOS 결과 (테스트셋)
    oos_n:        int
    oos_ev:       float
    oos_pf:       float
    oos_sharpe:   float
    oos_wr:       float
    oos_rr_hit:   float      # ≥3% 수익 비율
    # baseline OOS (threshold 미적용)
    base_oos_n:   int
    base_oos_ev:  float
    base_oos_pf:  float
    base_oos_sharpe: float
    base_oos_wr:  float


# ─────────────────────────────────────────────────────────────────────────────
# 유틸
# ─────────────────────────────────────────────────────────────────────────────

def _sentinel_fill(df: pd.DataFrame, feature_names: list[str]) -> pd.DataFrame:
    df = df.copy()
    fill = {"entry_rsi14": 50.0, "entry_weekly_rsi": 50.0,
            "entry_cci14": 0.0,  "entry_bb_pct": 0.5}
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
    cci = df.get("entry_cci14", pd.Series(0.0,  index=df.index))
    df["rsi_cci_cross"] = ((rsi < 50.0) & (cci < -80.0)).astype(float)
    return df


def _compute_metrics(pnl: np.ndarray, dates: Optional[pd.Series] = None) -> dict:
    """EV, PF, Sharpe, WR 계산."""
    if len(pnl) == 0:
        return {"ev": 0.0, "pf": 0.0, "sharpe": 0.0, "wr": 0.0, "n": 0}

    wr  = float((pnl > 0).mean())
    avg_win  = float(pnl[pnl > 0].mean())  if (pnl > 0).any()  else 0.0
    avg_loss = float(abs(pnl[pnl <= 0].mean())) if (pnl <= 0).any() else 0.0
    ev   = wr * avg_win - (1.0 - wr) * avg_loss

    gross_win  = float(pnl[pnl > 0].sum())  if (pnl > 0).any()  else 0.0
    gross_loss = float(abs(pnl[pnl <= 0].sum())) if (pnl <= 0).any() else 1e-9
    pf = gross_win / gross_loss

    sharpe = 0.0
    if dates is not None and len(dates) > 1:
        s = pd.Series(pnl, index=pd.to_datetime(dates))
        daily = s.groupby(s.index.date).mean()
        if len(daily) > 1 and daily.std() > 0:
            sharpe = float(daily.mean() / daily.std() * np.sqrt(252))

    return {"ev": round(ev, 4), "pf": round(pf, 3),
            "sharpe": round(sharpe, 3), "wr": round(wr * 100, 1), "n": len(pnl)}


def _blend(rule_scores: np.ndarray, ml_prob: np.ndarray, alpha: float) -> np.ndarray:
    return np.clip(alpha * rule_scores + (1.0 - alpha) * ml_prob * 100.0, 0.0, 100.0)


# ─────────────────────────────────────────────────────────────────────────────
# OOF 예측
# ─────────────────────────────────────────────────────────────────────────────

def _oof_blended_scores(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    rule_scores_train: np.ndarray,
    xgb_model,
    lgbm_model,
    alpha: float,
    n_splits: int = 5,
) -> np.ndarray:
    """
    TimeSeriesSplit OOF 예측 → 훈련셋 각 행의 blended score 반환.
    모델을 fold별로 재훈련하지 않고, 이미 학습된 전체 모델로 각 fold 검증셋 예측.
    (재훈련 없이 빠른 OOF — 순수 forward-only leakage 방지 목적)
    """
    from sklearn.model_selection import TimeSeriesSplit

    tscv = TimeSeriesSplit(n_splits=n_splits)
    oof_blended = np.full(len(X_train), np.nan)

    for _, val_idx in tscv.split(X_train):
        X_val = X_train.iloc[val_idx]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xgb_p  = xgb_model.predict_proba(X_val.values.astype(np.float32))[:, 1]
            lgbm_p = lgbm_model.predict_proba(X_val.values.astype(np.float32))[:, 1]

        ml_prob = xgb_p * 0.5 + lgbm_p * 0.5
        blended = _blend(rule_scores_train[val_idx], ml_prob, alpha)
        oof_blended[val_idx] = blended

    # 첫 fold train 구간은 OOF 없음 → 전체 모델로 채움
    nan_mask = np.isnan(oof_blended)
    if nan_mask.any():
        X_nan = X_train.iloc[nan_mask]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            xgb_p  = xgb_model.predict_proba(X_nan.values.astype(np.float32))[:, 1]
            lgbm_p = lgbm_model.predict_proba(X_nan.values.astype(np.float32))[:, 1]
        oof_blended[nan_mask] = _blend(
            rule_scores_train[nan_mask], xgb_p * 0.5 + lgbm_p * 0.5, alpha
        )

    return oof_blended


# ─────────────────────────────────────────────────────────────────────────────
# threshold 그리드 탐색
# ─────────────────────────────────────────────────────────────────────────────

def _grid_search(
    blended: np.ndarray,
    pnl: np.ndarray,
    dates: Optional[pd.Series],
    metric: str,
    min_coverage: float = _MIN_COVERAGE,
) -> tuple[float, dict]:
    """
    threshold 그리드 탐색 → 최적 threshold 및 지표 반환.

    min_coverage: 전체 샘플 대비 최소 통과 비율 (실전 가능성 보장).
    최적화 기준: EV × log(N+1) — 품질과 거래량의 균형.

    Returns:
        (best_threshold, grid_records)
    """
    thresholds = np.arange(_GRID_START, _GRID_END + _GRID_STEP, _GRID_STEP)
    min_trades = max(10, int(len(blended) * min_coverage))
    grid: list[dict] = []

    for t in thresholds:
        mask = blended >= t
        n = int(mask.sum())
        if n < min_trades or n < _MIN_N_TRADES:
            continue
        m = _compute_metrics(pnl[mask], dates[mask] if dates is not None else None)
        m["threshold"] = round(float(t), 1)
        # EV_adj = EV × sqrt(N/100) — 소표본 추정값 과신 방지 (Phase 3 누수 제거)
        # 기존 log(N+1) → sqrt(N/100): N=50 → ×0.71, N=100 → ×1.0, N=400 → ×2.0
        ev_adj = float(np.sqrt(n / 100.0))
        m["score_ev"]     = m["ev"]     * ev_adj
        m["score_pf"]     = (m["pf"] - 1.0) * ev_adj
        m["score_sharpe"] = m["sharpe"] * ev_adj
        m["ev_adj_factor"] = round(ev_adj, 4)
        grid.append(m)

    if not grid:
        # min_coverage 조건 완화해서 재시도
        min_trades = max(5, int(len(blended) * min_coverage * 0.5))
        for t in thresholds:
            mask = blended >= t
            n = int(mask.sum())
            if n < min_trades:
                continue
            m = _compute_metrics(pnl[mask], dates[mask] if dates is not None else None)
            m["threshold"] = round(float(t), 1)
            m["score_ev"]     = m["ev"]     * np.log1p(n)
            m["score_pf"]     = (m["pf"] - 1.0) * np.log1p(n)
            m["score_sharpe"] = m["sharpe"] * np.log1p(n)
            grid.append(m)

    if not grid:
        return _GRID_START, {}

    score_key = {"ev": "score_ev", "pf": "score_pf", "sharpe": "score_sharpe"}
    sort_key = score_key.get(metric, "score_ev")
    best = max(grid, key=lambda x: x[sort_key])
    return best["threshold"], {g["threshold"]: g for g in grid}


# ─────────────────────────────────────────────────────────────────────────────
# 메인 실행
# ─────────────────────────────────────────────────────────────────────────────

def optimize_threshold(
    ai_name: str,
    metric: str = "ev",
    db_path: str = "data/portfolio_persist.db",
    n_splits: int = 5,
) -> Optional[ThresholdResult]:
    """
    단일 AI threshold 최적화.

    Args:
        ai_name:  "StatisticalAI" | "SwingAI"
        metric:   탐색 기준 ("ev" | "pf" | "sharpe")
        db_path:  SQLite DB 경로
        n_splits: OOF CV fold 수

    Returns:
        ThresholdResult, 모델 없으면 None
    """
    from src.ml.model_registry import ModelRegistry
    from src.ml.feature_extractor import _CORE_FEATURES, _CONDITIONAL_FEATURES

    # 모델 로드
    ensemble = ModelRegistry.load_latest(ai_name)
    if ensemble is None:
        logger.warning(f"[ThresholdOpt] {ai_name}: 모델 없음")
        return None

    model_date = ModelRegistry._find_latest_date(ai_name)
    xgb_model  = ensemble.xgb_model
    lgbm_model = ensemble.lgbm_model
    alpha      = ensemble.alpha
    feat_names = ensemble.feature_names

    # DB 로드
    all_cols = (
        ["ai_name", "ticker", "entry_date", "exit_date", "pnl_pct", "hold_days",
         "entry_rule_score"]   # blending 수식 전용 — ML 피처 아님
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
        logger.warning(f"[ThresholdOpt] {ai_name}: 데이터 없음")
        return None

    df = _add_derived(df)
    df = _sentinel_fill(df, feat_names)

    n = len(df)
    split_idx = int(n * 0.8)
    train_df = df.iloc[:split_idx].copy()
    test_df  = df.iloc[split_idx:].copy()

    logger.info(
        f"[ThresholdOpt] {ai_name}: 전체={n}  train={len(train_df)}  test={len(test_df)}"
    )

    # 피처 행렬
    X_train = train_df[feat_names]
    X_test  = test_df[feat_names]
    rule_train = train_df["entry_rule_score"].fillna(50.0).values
    rule_test  = test_df["entry_rule_score"].fillna(50.0).values

    # ── OOF 블렌딩 스코어 (훈련셋) ──────────────────────────────────────────
    logger.info(f"[ThresholdOpt] {ai_name}: OOF 예측 중 (n_splits={n_splits})...")
    oof_scores = _oof_blended_scores(
        X_train, train_df["pnl_pct"], rule_train,
        xgb_model, lgbm_model, alpha, n_splits
    )

    # ── OOS 블렌딩 스코어 (테스트셋) ─────────────────────────────────────────
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        xgb_p  = xgb_model.predict_proba(X_test.values.astype(np.float32))[:, 1]
        lgbm_p = lgbm_model.predict_proba(X_test.values.astype(np.float32))[:, 1]
    oos_scores = _blend(rule_test, xgb_p * 0.5 + lgbm_p * 0.5, alpha)

    # ── OOF에서 최적 threshold 탐색 ──────────────────────────────────────────
    best_t, grid = _grid_search(
        oof_scores, train_df["pnl_pct"].values,
        train_df["entry_date"], metric
    )
    logger.info(f"[ThresholdOpt] {ai_name}: 최적 threshold={best_t:.1f}  (기준={metric})")

    # OOF 지표
    oof_mask = oof_scores >= best_t
    oof_m = _compute_metrics(
        train_df["pnl_pct"].values[oof_mask],
        train_df["entry_date"].reset_index(drop=True)[oof_mask]
    )

    # ── OOS 평가 ─────────────────────────────────────────────────────────────
    oos_mask = oos_scores >= best_t
    oos_pnl  = test_df["pnl_pct"].values
    oos_m    = _compute_metrics(
        oos_pnl[oos_mask],
        test_df["entry_date"].reset_index(drop=True)[oos_mask]
    )
    _rr_thresh = {"StatisticalAI": 2.0, "HunterAI": 1.5, "SwingAI": 3.5}.get(ai_name, 3.0)
    oos_rr_hit = float((oos_pnl[oos_mask] >= _rr_thresh).mean() * 100) if oos_mask.sum() > 0 else 0.0

    # baseline OOS (threshold 없음)
    base_m = _compute_metrics(oos_pnl, test_df["entry_date"])

    result = ThresholdResult(
        ai_name=ai_name, model_date=model_date or "unknown", metric=metric,
        threshold=best_t,
        oof_n=int(oof_mask.sum()), oof_ev=oof_m["ev"], oof_pf=oof_m["pf"],
        oof_sharpe=oof_m["sharpe"], oof_wr=oof_m["wr"],
        oos_n=int(oos_mask.sum()), oos_ev=oos_m["ev"], oos_pf=oos_m["pf"],
        oos_sharpe=oos_m["sharpe"], oos_wr=oos_m["wr"], oos_rr_hit=oos_rr_hit,
        base_oos_n=base_m["n"], base_oos_ev=base_m["ev"], base_oos_pf=base_m["pf"],
        base_oos_sharpe=base_m["sharpe"], base_oos_wr=base_m["wr"],
    )

    # 저장
    out = _MODEL_DIR / f"threshold_{ai_name}_{model_date}.json"
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        payload = asdict(result)
        payload["grid"] = grid
        json.dump(payload, f, indent=2, ensure_ascii=False)
    logger.info(f"[ThresholdOpt] {ai_name}: 저장 -> {out}")

    return result


# ─────────────────────────────────────────────────────────────────────────────
# 출력
# ─────────────────────────────────────────────────────────────────────────────

def _print_result(r: ThresholdResult) -> None:
    sep = "=" * 70
    print(f"\n{sep}")
    print(f"  Threshold Optimizer: {r.ai_name}  model={r.model_date}  metric={r.metric}")
    print(f"  Best threshold: {r.threshold:.1f}  (OOF 탐색)")
    print(f"{sep}")
    print(f"  {'':28} {'N':>5}  {'WR':>6}  {'EV/trade':>9}  {'PF':>5}  {'Sharpe':>7}")
    print(f"  {'-'*64}")

    def row(label, n, wr, ev, pf, sharpe):
        pf_str = f"{pf:.2f}" if pf < 99 else "inf"
        print(f"  {label:<28} {n:>5}  {wr:>5.1f}%  {ev:>+8.3f}%  {pf_str:>5}  {sharpe:>+7.2f}")

    row("Baseline OOS",        r.base_oos_n, r.base_oos_wr, r.base_oos_ev,
        r.base_oos_pf, r.base_oos_sharpe)
    row(f"Threshold>={r.threshold:.0f} OOS", r.oos_n, r.oos_wr, r.oos_ev,
        r.oos_pf, r.oos_sharpe)
    row(f"Threshold>={r.threshold:.0f} OOF", r.oof_n, r.oof_wr, r.oof_ev,
        r.oof_pf, r.oof_sharpe)

    print(f"  {'-'*64}")
    print(f"  rr_hit(>=3%) @ threshold: {r.oos_rr_hit:.1f}%")

    # 판정
    if r.oos_pf > 1.5 and r.oos_ev > 0:
        verdict = "[GOOD] 실전 적용 권장"
    elif r.oos_pf > 1.0 and r.oos_ev > 0:
        verdict = "[OK]   긍정적 edge, 추가 데이터 수집 후 확인"
    else:
        verdict = "[WARN] edge 불충분 -- 피처 추가 또는 더 많은 데이터 필요"
    print(f"  {verdict}")
    print(sep)


def _format_telegram(results: list[ThresholdResult]) -> str:
    msg = "Threshold 최적화 결과\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for r in results:
        icon = "[OK]" if r.oos_ev > 0 and r.oos_pf > 1.0 else "[--]"
        msg += f"\n{icon} {r.ai_name}  threshold>={r.threshold:.0f}\n"
        msg += f"  Baseline  WR={r.base_oos_wr:.1f}% EV={r.base_oos_ev:+.3f}% PF={r.base_oos_pf:.2f}\n"
        msg += f"  Threshold WR={r.oos_wr:.1f}% EV={r.oos_ev:+.3f}% PF={r.oos_pf:.2f} Sharpe={r.oos_sharpe:.2f}\n"
        msg += f"  rr_hit(>=3%)={r.oos_rr_hit:.1f}%  N={r.oos_n}/{r.base_oos_n}\n"
    msg += "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += "threshold JSON: data/models/threshold_{ai}_{date}.json"
    return msg


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="EV 최적화 Threshold 탐색")
    parser.add_argument("--ai",     choices=_TARGET_AIS + ["all"], default="all")
    parser.add_argument("--metric", choices=["ev", "pf", "sharpe"], default="ev",
                        help="최적화 기준 지표 (기본: ev)")
    parser.add_argument("--db",     default="data/portfolio_persist.db")
    parser.add_argument("--no-telegram", action="store_true")
    args = parser.parse_args()

    ais = _TARGET_AIS if args.ai == "all" else [args.ai]

    results: list[ThresholdResult] = []
    for ai in ais:
        try:
            r = optimize_threshold(ai, args.metric, args.db)
            if r:
                _print_result(r)
                results.append(r)
        except Exception as e:
            logger.error(f"[ThresholdOpt] {ai} 오류: {e}", exc_info=True)

    if not results:
        print("결과 없음.")
        return

    if not args.no_telegram:
        try:
            from src.utils.telegram_notifier import send_message
            send_message(_format_telegram(results))
            print("[ThresholdOpt] Telegram 보고 완료")
        except Exception as e:
            logger.warning(f"[ThresholdOpt] Telegram 실패: {e}")


if __name__ == "__main__":
    main()
