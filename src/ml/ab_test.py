"""
Phase 5-A: Rule-Only vs ML-Ensemble A/B 비교 분석

동일한 trade_pairs 데이터셋에 두 가지 채점 방식을 적용해 성과 비교.

  Baseline  : 기존 entry_rule_score 기준으로 선택된 거래 전체
  ML-High   : ML 앙상블 점수 >= 중앙값 (상위 절반 — ML이 선호한 거래)
  ML-Low    : ML 앙상블 점수 <  중앙값 (하위 절반 — ML이 기피한 거래)

비교 지표: 승률, 평균 pnl_pct, 누적 pnl_pct, MDD, Sharpe, 평균 보유일

사용:
    py src/ml/ab_test.py --ai StatisticalAI --start 2025-04-09 --end 2026-04-14
    py src/ml/ab_test.py --all --start 2025-04-09 --end 2026-04-14
    py src/ml/ab_test.py --all   # 기본: 전체 Phase 1 기간
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
import os
from dataclasses import dataclass, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

_MODEL_DIR  = Path("data/models")
_TARGET_AIS = ["StatisticalAI", "SwingAI", "HunterAI", "EmotionalAI"]

# 파생 피처 컬럼명
_DERIVED_FEATURES = ["entry_weekday", "rsi_cci_cross"]


# ─────────────────────────────────────────────────────────────────────────────
# 결과 구조체
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class GroupMetrics:
    label:         str
    n_trades:      int
    win_rate:      float   # %
    avg_pnl_pct:   float
    median_pnl_pct: float
    total_pnl_pct: float
    mdd_pct:       float   # 누적 pnl 기준 최대 낙폭 (음수)
    sharpe:        float   # 연율화
    avg_hold_days: float


@dataclass
class ABTestResult:
    ai_name:    str
    start_date: str
    end_date:   str
    model_date: str
    baseline:   GroupMetrics
    ml_high:    GroupMetrics
    ml_low:     GroupMetrics
    ml_median_score: float   # 분리 기준값
    improvement_wr:  float   # ML-High WR - Baseline WR  (포인트)
    improvement_pnl: float   # ML-High avg_pnl - Baseline avg_pnl


# ─────────────────────────────────────────────────────────────────────────────
# 핵심 계산 함수
# ─────────────────────────────────────────────────────────────────────────────

def _compute_metrics(df: pd.DataFrame, label: str) -> GroupMetrics:
    """DataFrame → GroupMetrics 변환."""
    if df.empty:
        return GroupMetrics(label=label, n_trades=0, win_rate=0.0,
                            avg_pnl_pct=0.0, median_pnl_pct=0.0,
                            total_pnl_pct=0.0, mdd_pct=0.0,
                            sharpe=0.0, avg_hold_days=0.0)

    pnl = df["pnl_pct"].values
    win_rate      = float((pnl > 0).mean() * 100)
    avg_pnl_pct   = float(np.mean(pnl))
    median_pnl_pct = float(np.median(pnl))
    total_pnl_pct = float(np.sum(pnl))

    # 누적 수익 기준 MDD
    cum = np.cumsum(pnl)
    peak = np.maximum.accumulate(cum)
    drawdown = cum - peak
    mdd_pct = float(np.min(drawdown)) if len(drawdown) > 0 else 0.0

    # Sharpe: 일별 수익 집계 → 연율화
    if "entry_date" in df.columns:
        daily = df.groupby("entry_date")["pnl_pct"].mean()
        if len(daily) > 1 and daily.std() > 0:
            sharpe = float(daily.mean() / daily.std() * np.sqrt(252))
        else:
            sharpe = 0.0
    else:
        sharpe = 0.0

    avg_hold_days = float(df["hold_days"].mean()) if "hold_days" in df.columns else 0.0

    return GroupMetrics(
        label=label,
        n_trades=len(df),
        win_rate=round(win_rate, 1),
        avg_pnl_pct=round(avg_pnl_pct, 4),
        median_pnl_pct=round(median_pnl_pct, 4),
        total_pnl_pct=round(total_pnl_pct, 2),
        mdd_pct=round(mdd_pct, 2),
        sharpe=round(sharpe, 3),
        avg_hold_days=round(avg_hold_days, 1),
    )


def _add_derived(df: pd.DataFrame) -> pd.DataFrame:
    """entry_weekday, rsi_cci_cross 파생 피처 추가."""
    df = df.copy()
    if "entry_date" in df.columns:
        df["entry_weekday"] = pd.to_datetime(df["entry_date"]).dt.dayofweek.astype(float)
    else:
        df["entry_weekday"] = 2.0  # 수요일 기본값

    rsi = df.get("entry_rsi14", pd.Series(50.0, index=df.index))
    cci = df.get("entry_cci14", pd.Series(0.0, index=df.index))
    df["rsi_cci_cross"] = ((rsi < 50.0) & (cci < -80.0)).astype(float)
    return df


def _impute_sentinels(df: pd.DataFrame, feature_cols: list[str]) -> pd.DataFrame:
    """sentinel -1 → 적절한 중립값으로 대체."""
    df = df.copy()
    sentinel_fills = {
        "entry_rsi14": 50.0, "entry_weekly_rsi": 50.0,
        "entry_cci14": 0.0,  "entry_bb_pct": 0.5,
    }
    for col in feature_cols:
        if col not in df.columns:
            df[col] = 0.0
            continue
        fill_val = sentinel_fills.get(col, 0.0)
        df[col] = df[col].replace(-1.0, fill_val).fillna(fill_val)
    return df


# ─────────────────────────────────────────────────────────────────────────────
# 메인 A/B 테스트
# ─────────────────────────────────────────────────────────────────────────────

def run_ab_test(
    ai_name: str,
    start_date: str,
    end_date: str,
    db_path: str = "data/portfolio_persist.db",
) -> Optional[ABTestResult]:
    """
    단일 AI에 대한 A/B 비교 실행.

    Returns:
        ABTestResult, 또는 모델/데이터 없을 시 None
    """
    from src.ml.feature_extractor import _CORE_FEATURES, _CONDITIONAL_FEATURES
    from src.ml.model_registry import ModelRegistry

    # 1) ML 모델 로드
    ensemble = ModelRegistry.load_latest(ai_name)
    if ensemble is None:
        logger.warning(f"[A/B] {ai_name}: ML 모델 없음 — 스킵")
        return None

    model_date = ModelRegistry._find_latest_date(ai_name)
    logger.info(f"[A/B] {ai_name}: 모델 {model_date}  α={ensemble.alpha:.2f}")

    # 2) DB에서 trade_pairs 로드
    cols = (
        ["id", "ai_name", "ticker", "entry_date", "exit_date",
         "pnl_pct", "hold_days", "realized_pnl"]
        + _CORE_FEATURES
        + _CONDITIONAL_FEATURES
    )
    # DB에 없는 컬럼 방어: 실제 컬럼 확인
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute("PRAGMA table_info(trade_pairs)")
        db_cols = {row[1] for row in cursor.fetchall()}
    cols = [c for c in cols if c in db_cols]

    query = f"""
        SELECT {", ".join(cols)}
        FROM trade_pairs
        WHERE ai_name = ?
          AND entry_date BETWEEN ? AND ?
          AND exit_date IS NOT NULL
          AND pnl_pct IS NOT NULL
        ORDER BY entry_date, id
    """
    with sqlite3.connect(db_path) as conn:
        df = pd.read_sql_query(query, conn, params=(ai_name, start_date, end_date))

    if df.empty:
        logger.warning(f"[A/B] {ai_name}: {start_date}~{end_date} 데이터 없음")
        return None

    logger.info(f"[A/B] {ai_name}: {len(df)}건 로드")

    # 3) 파생 피처 추가 + sentinel 처리
    df = _add_derived(df)
    feature_cols = ensemble.feature_names
    df = _impute_sentinels(df, feature_cols)

    # 4) ML 앙상블 점수 계산 (행별)
    ml_scores = []
    for _, row in df.iterrows():
        features = {f: float(row[f]) if f in row.index else 0.0 for f in feature_cols}
        rule_score = float(row.get("entry_rule_score", 50.0))
        ml_score = ensemble.predict(rule_score, features)
        ml_scores.append(ml_score)

    df["ml_blended_score"] = ml_scores

    # 5) 중앙값 기준으로 High / Low 분리
    ml_median = float(np.median(df["ml_blended_score"]))
    mask_high = df["ml_blended_score"] >= ml_median
    mask_low  = ~mask_high

    logger.info(
        f"[A/B] {ai_name}: ML중앙값={ml_median:.1f}  "
        f"High={mask_high.sum()}건  Low={mask_low.sum()}건"
    )

    # 6) 그룹별 지표 계산
    baseline = _compute_metrics(df, "Baseline (Rule-Only)")
    ml_high  = _compute_metrics(df[mask_high].copy(), "ML-High (ML 선호)")
    ml_low   = _compute_metrics(df[mask_low].copy(),  "ML-Low  (ML 기피)")

    result = ABTestResult(
        ai_name=ai_name,
        start_date=start_date,
        end_date=end_date,
        model_date=model_date or "unknown",
        baseline=baseline,
        ml_high=ml_high,
        ml_low=ml_low,
        ml_median_score=round(ml_median, 2),
        improvement_wr=round(ml_high.win_rate - baseline.win_rate, 1),
        improvement_pnl=round(ml_high.avg_pnl_pct - baseline.avg_pnl_pct, 4),
    )
    return result


# ─────────────────────────────────────────────────────────────────────────────
# 출력 포맷터
# ─────────────────────────────────────────────────────────────────────────────

def _fmt_group(g: GroupMetrics) -> str:
    sign_wr  = "+" if g.win_rate  >= 50 else ""
    sign_pnl = "+" if g.avg_pnl_pct >= 0 else ""
    return (
        f"  {g.label:<28} | "
        f"N={g.n_trades:>4}  "
        f"WR={sign_wr}{g.win_rate:.1f}%  "
        f"avgPnL={sign_pnl}{g.avg_pnl_pct:.3f}%  "
        f"MDD={g.mdd_pct:.1f}%  "
        f"Sharpe={g.sharpe:.2f}  "
        f"Hold={g.avg_hold_days:.1f}d"
    )


def print_result(r: ABTestResult) -> None:
    sep = "=" * 80
    print(f"\n{sep}")
    print(f"  A/B TEST: {r.ai_name}   ({r.start_date} ~ {r.end_date})   model={r.model_date}")
    print(f"  ML split: ml_blended_score >= {r.ml_median_score:.1f} (median)")
    print(sep)
    print(_fmt_group(r.baseline))
    print(_fmt_group(r.ml_high))
    print(_fmt_group(r.ml_low))
    print(f"{'-'*80}")
    wr_tag  = "[UP]" if r.improvement_wr  > 0 else ("[DN]" if r.improvement_wr  < -1 else "[--]")
    pnl_tag = "[UP]" if r.improvement_pnl > 0 else "[DN]"
    print(
        f"  ML-High vs Baseline: "
        f"WR {wr_tag}{r.improvement_wr:+.1f}pt  "
        f"avgPnL {pnl_tag}{r.improvement_pnl:+.4f}%"
    )
    print(sep)


def format_telegram(results: list[ABTestResult]) -> str:
    """Telegram 요약 메시지 생성."""
    msg = "📊 Phase 5-A: ML A/B 테스트 결과\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"

    for r in results:
        wr_icon  = "✅" if r.improvement_wr  > 0 else ("❌" if r.improvement_wr  < -1 else "➡️")
        pnl_icon = "✅" if r.improvement_pnl > 0 else "❌"

        msg += f"\n🤖 {r.ai_name}  [{r.start_date[:7]} ~ {r.end_date[:7]}]\n"
        msg += f"  Baseline  | N={r.baseline.n_trades} WR={r.baseline.win_rate:.1f}% avgPnL={r.baseline.avg_pnl_pct:+.3f}%\n"
        msg += f"  ML-High   | N={r.ml_high.n_trades} WR={r.ml_high.win_rate:.1f}% avgPnL={r.ml_high.avg_pnl_pct:+.3f}%\n"
        msg += f"  ML-Low    | N={r.ml_low.n_trades} WR={r.ml_low.win_rate:.1f}% avgPnL={r.ml_low.avg_pnl_pct:+.3f}%\n"
        msg += f"  {wr_icon} WR {r.improvement_wr:+.1f}pt  {pnl_icon} PnL {r.improvement_pnl:+.4f}%\n"
        msg += f"  Sharpe: Baseline={r.baseline.sharpe:.2f} | ML-High={r.ml_high.sharpe:.2f}\n"

    msg += "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"

    # 종합 결론
    pos_wr  = sum(1 for r in results if r.improvement_wr  > 0)
    pos_pnl = sum(1 for r in results if r.improvement_pnl > 0)
    if pos_wr == len(results) and pos_pnl == len(results):
        msg += "✅ ML 앙상블이 전략 선택 품질을 일관되게 향상시킵니다.\n"
    elif pos_wr > 0 or pos_pnl > 0:
        msg += "🔄 ML 앙상블이 일부 AI에서 성과를 개선합니다.\n"
    else:
        msg += "⚠️ ML 앙상블 효과 미미 — 추가 피처 엔지니어링 또는 재훈련 권장.\n"

    msg += f"💾 상세 결과: data/models/ab_test_{date.today().strftime('%Y%m%d')}.json"
    return msg


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Phase 5-A: Rule-Only vs ML A/B 비교")
    parser.add_argument("--ai",    choices=_TARGET_AIS + ["all"], default="all",
                        dest="ai")
    parser.add_argument("--start", default="2025-04-09", help="시작일 (YYYY-MM-DD)")
    parser.add_argument("--end",   default="2026-04-14", help="종료일 (YYYY-MM-DD)")
    parser.add_argument("--db",    default="data/portfolio_persist.db")
    parser.add_argument("--no-telegram", action="store_true", help="Telegram 알림 스킵")
    args = parser.parse_args()

    ais = _TARGET_AIS if args.ai == "all" else [args.ai]

    results: list[ABTestResult] = []
    for ai in ais:
        try:
            r = run_ab_test(ai, args.start, args.end, args.db)
            if r:
                print_result(r)
                results.append(r)
        except Exception as e:
            logger.error(f"[A/B] {ai} 오류: {e}", exc_info=True)

    if not results:
        print("\n[A/B] 분석 가능한 결과 없음.")
        return

    # 결과 저장
    out_path = _MODEL_DIR / f"ab_test_{date.today().strftime('%Y%m%d')}.json"
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, indent=2, ensure_ascii=False)
    print(f"\n결과 저장: {out_path}")

    # Telegram 보고
    if not args.no_telegram:
        try:
            from src.utils.telegram_notifier import send_message
            msg = format_telegram(results)
            send_message(msg)
            print("[A/B] Telegram 보고 완료")
        except Exception as e:
            logger.warning(f"[A/B] Telegram 전송 실패: {e}")


if __name__ == "__main__":
    main()
