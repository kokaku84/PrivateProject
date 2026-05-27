"""
Walk-Forward 검증 파이프라인 (Walk-Forward Validation Pipeline)

전략의 시간적 일관성을 검증한다.
비겹침(non-overlapping) 롤링 윈도우로 분할해 각 구간별 성과를 독립 측정,
과최적화(overfitting) 여부와 전략 안정성을 정량 평가한다.

────────────────────────────────────────────────────────────────
모드
────────────────────────────────────────────────────────────────
--analyze  기존 trade_pairs DB를 윈도우 단위로 분석 (수 초)
           포트폴리오 상태 연속성이 있는 배치 결과를 사후 분석하며,
           전략의 월별/구간별 수익 일관성을 빠르게 확인할 수 있다.

--run      윈도우별 격리 DB로 독립 백테스트 실행 (윈도우당 30~90분)
           각 윈도우가 전혀 별개의 포트폴리오 상태에서 시작하는
           진정한 Walk-Forward 검증이다.

────────────────────────────────────────────────────────────────
사용 예시
────────────────────────────────────────────────────────────────
  # 2026 배치 전체를 월별로 분석
  py scripts/walk_forward_validate.py --analyze --start 2026-01-02 --end 2026-04-16

  # 2024 배치(현재 진행 중)를 월별로 분석
  py scripts/walk_forward_validate.py --analyze --start 2024-01-02 --end 2024-09-30

  # 전체 DB 분석 (연도 구분 없음)
  py scripts/walk_forward_validate.py --analyze

  # 25거래일 윈도우로 분석
  py scripts/walk_forward_validate.py --analyze --start 2026-01-02 --end 2026-04-16 --window 25

  # 격리 백테스트 모드 (진정한 WFV, 느림)
  py scripts/walk_forward_validate.py --run --start 2026-01-02 --end 2026-04-16 --window 25

  # 텔레그램 결과 전송
  py scripts/walk_forward_validate.py --analyze --start 2026-01-02 --end 2026-04-16 --telegram

  # ⑤ 거래 단위 레짐별 분석 (BEAR/NEUTRAL/BULL × AI 크로스 매트릭스)
  py scripts/walk_forward_validate.py --regime
  py scripts/walk_forward_validate.py --regime --start 2024-01-02 --end 2024-09-30
  py scripts/walk_forward_validate.py --regime --start 2024-01-02 --end 2024-09-30 --telegram
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import sqlite3
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Windows CP949 콘솔에서 한글 출력 보장
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── 경로 설정 ─────────────────────────────────────────────────────────────────
_PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
except ImportError:
    pass

_DB_PATH_DEFAULT  = _PROJECT_ROOT / "data" / "portfolio_persist.db"
_TEMP_WF_DIR      = _PROJECT_ROOT / "temp" / "walk_forward"
_LOG_ROOT         = _PROJECT_ROOT / "log"
_TODAY_STR        = datetime.date.today().strftime("%Y%m%d")
_OUTPUT_DIR       = _LOG_ROOT / _TODAY_STR / "walk_forward"

_TRADING_DAYS_PER_YEAR = 252
_DEFAULT_CHAT_ID       = "8577533150"


# ══════════════════════════════════════════════════════════════════════════════
# 데이터 클래스
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class WindowMetrics:
    """단일 윈도우의 성과 지표."""
    window_id:        str          # "W01", "W02", …
    start_date:       str
    end_date:         str
    n_days:           int          # 실거래일 수 (entry_date 기준)
    n_trades:         int
    total_pnl_krw:    float
    win_rate_pct:     float        # 0–100
    avg_pnl_pct:      float        # trade 단위 평균 수익률 (%)
    profit_factor:    float        # Σ이익 / |Σ손실|
    sharpe_daily:     float        # 일별 PNL 기반 연환산 Sharpe
    calmar_ratio:     float        # ⑧ 연환산수익률 / 최대낙폭(%) — 자본 독립적
    max_drawdown_pct: float        # 누적 PNL 최대 낙폭 (KRW 절대값, 호환성 유지)
    avg_global_idx:   float        # 기간 평균 gIdx (시장 국면 지표)
    regime:           str          # "BEAR" / "NEUTRAL" / "BULL"
    per_ai:           Dict[str, dict] = field(default_factory=dict)
    synthetic_count:  int          = 0   # ② Brownian Bridge/일봉 프록시 체결 수


@dataclass
class WalkForwardReport:
    """전체 WFV 결과 종합 리포트."""
    mode:                 str
    source_db:            str
    date_range:           str
    window_size:          str
    windows:              List[WindowMetrics]
    n_positive:           int          # 양수 PNL 윈도우 수
    consistency_pct:      float        # n_positive / n_windows × 100
    wf_sharpe:            float        # 윈도우 평균 수익률 / 표준편차 × √n
    wf_calmar:            float        # ⑧ 윈도우별 Calmar 가중 평균
    regime_breakdown:     Dict[str, dict]
    total_pnl_krw:        float
    avg_trades_per_window: float
    generated_at:         str = field(default_factory=lambda: datetime.datetime.now().isoformat(timespec="seconds"))


# ══════════════════════════════════════════════════════════════════════════════
# 윈도우 생성
# ══════════════════════════════════════════════════════════════════════════════

def _monthly_windows(
    trading_dates: List[str],
) -> List[Tuple[str, str]]:
    """거래일 목록을 달력 월(calendar month) 단위로 분할.

    Returns:
        List of (start_date_str, end_date_str) — inclusive.
    """
    if not trading_dates:
        return []

    from collections import defaultdict
    by_month: dict[str, list] = defaultdict(list)
    for d in sorted(trading_dates):
        ym = d[:7]  # "2026-01"
        by_month[ym].append(d)

    return [(sorted(ds)[0], sorted(ds)[-1]) for _, ds in sorted(by_month.items())]


def _nday_windows(
    trading_dates: List[str],
    window_size: int,
) -> List[Tuple[str, str]]:
    """거래일 목록을 N거래일 단위 비겹침 윈도우로 분할.

    마지막 윈도우가 window_size보다 짧으면 별도 윈도우로 포함.
    """
    if not trading_dates:
        return []

    sorted_dates = sorted(trading_dates)
    windows: List[Tuple[str, str]] = []
    i = 0
    while i < len(sorted_dates):
        chunk = sorted_dates[i : i + window_size]
        windows.append((chunk[0], chunk[-1]))
        i += window_size
    return windows


# ══════════════════════════════════════════════════════════════════════════════
# 지표 계산
# ══════════════════════════════════════════════════════════════════════════════

def _compute_window_metrics(
    window_id: str,
    start_date: str,
    end_date:   str,
    trades:     List[dict],
) -> WindowMetrics:
    """거래 목록 → WindowMetrics."""

    if not trades:
        return WindowMetrics(
            window_id=window_id, start_date=start_date, end_date=end_date,
            n_days=0, n_trades=0, total_pnl_krw=0.0, win_rate_pct=0.0,
            avg_pnl_pct=0.0, profit_factor=0.0, sharpe_daily=0.0,
            calmar_ratio=0.0,
            max_drawdown_pct=0.0, avg_global_idx=0.5, regime="NEUTRAL",
            synthetic_count=0,
        )

    pnls      = [float(t.get("realized_pnl", 0) or 0) for t in trades]
    pnl_pcts  = [float(t.get("pnl_pct",      0) or 0) for t in trades]
    gidx_vals = [float(t["entry_global_idx"])
                 for t in trades
                 if t.get("entry_global_idx") not in (None, "", 0)]

    n_trades       = len(trades)
    n_days         = len({t["entry_date"] for t in trades})
    total_pnl_krw  = sum(pnls)
    win_count      = sum(1 for p in pnl_pcts if p > 0)
    win_rate_pct   = win_count / n_trades * 100
    avg_pnl_pct    = sum(pnl_pcts) / n_trades

    # ── Profit Factor ─────────────────────────────────────────────────────
    wins_sum   = sum(p for p in pnls if p > 0)
    losses_sum = abs(sum(p for p in pnls if p < 0))
    if losses_sum > 0:
        profit_factor = min(wins_sum / losses_sum, 99.99)
    elif wins_sum > 0:
        profit_factor = 99.99   # 손실 없음
    else:
        profit_factor = 0.0

    # ── 일별 PNL → 연환산 Sharpe ──────────────────────────────────────────
    daily_pnl: Dict[str, float] = {}
    for t in trades:
        d = t["entry_date"]
        daily_pnl[d] = daily_pnl.get(d, 0.0) + float(t.get("realized_pnl", 0) or 0)

    daily_vals = list(daily_pnl.values())
    if len(daily_vals) >= 5:
        mean_d = sum(daily_vals) / len(daily_vals)
        var_d  = sum((x - mean_d) ** 2 for x in daily_vals) / len(daily_vals)
        std_d  = math.sqrt(var_d)
        sharpe_daily = (mean_d / std_d * math.sqrt(_TRADING_DAYS_PER_YEAR)) if std_d > 1e-9 else 0.0
    else:
        sharpe_daily = 0.0

    # ── 최대 낙폭 (누적 PNL 절대값 기준, KRW) + ⑧ Calmar ratio ─────────────
    # max_drawdown: KRW 절대값 (원금 불명이므로 호환성 유지)
    # calmar_ratio: pnl_pct 기반 equity curve → % 낙폭 사용 (자본 독립적)
    sorted_trades = sorted(trades, key=lambda t: (t["entry_date"], t.get("entry_time", "")))
    cumulative = 0.0
    peak       = 0.0
    max_dd     = 0.0           # KRW 절대값
    for t in sorted_trades:
        cumulative += float(t.get("realized_pnl", 0) or 0)
        if cumulative > peak:
            peak = cumulative
        dd = peak - cumulative  # 고점 대비 현재 낙폭 (KRW, 음수 없음)
        if dd > max_dd:
            max_dd = dd

    # ⑧ Calmar = 연환산수익률(%) / 최대낙폭(%)  — 일별 pnl_pct 기반 equity curve
    # pnl_pct를 하루 단위로 평균 → 복리 환산 → 최대낙폭(%) 산출
    daily_rets: Dict[str, list] = {}
    for t in sorted_trades:
        daily_rets.setdefault(t["entry_date"], []).append(float(t.get("pnl_pct", 0) or 0))
    daily_avg_rets = [sum(v) / len(v) for v in [daily_rets[d] for d in sorted(daily_rets)]]

    if len(daily_avg_rets) >= 5:
        equity_curve = 1.0
        equity_peak  = 1.0
        max_dd_pct   = 0.0
        for r in daily_avg_rets:
            equity_curve *= (1.0 + r / 100.0)
            if equity_curve > equity_peak:
                equity_peak = equity_curve
            if equity_peak > 0:
                dd_pct = (equity_peak - equity_curve) / equity_peak * 100.0
                if dd_pct > max_dd_pct:
                    max_dd_pct = dd_pct
        annualized_ret = sum(daily_avg_rets) / len(daily_avg_rets) * _TRADING_DAYS_PER_YEAR
        if max_dd_pct > 0.01:
            calmar_ratio = round(annualized_ret / max_dd_pct, 2)
        elif annualized_ret > 0:
            calmar_ratio = 99.99   # 낙폭 없음, 양수 수익
        else:
            calmar_ratio = 0.0
    else:
        calmar_ratio = 0.0

    # ── 시장 국면 ─────────────────────────────────────────────────────────
    avg_gidx = sum(gidx_vals) / len(gidx_vals) if gidx_vals else 0.55
    if avg_gidx < 0.45:
        regime = "BEAR"
    elif avg_gidx > 0.65:
        regime = "BULL"
    else:
        regime = "NEUTRAL"

    # ── AI별 성과 분해 ────────────────────────────────────────────────────
    per_ai: Dict[str, dict] = {}
    for ai in sorted({t["ai_name"] for t in trades}):
        ai_trades = [t for t in trades if t["ai_name"] == ai]
        ai_pcts   = [float(t.get("pnl_pct", 0) or 0) for t in ai_trades]
        per_ai[ai] = {
            "n":         len(ai_trades),
            "win_rate":  round(sum(1 for p in ai_pcts if p > 0) / len(ai_trades) * 100, 1),
            "avg_pct":   round(sum(ai_pcts) / len(ai_trades), 3),
            "total_pnl": round(sum(float(t.get("realized_pnl", 0) or 0) for t in ai_trades), 0),
        }

    synthetic_count = sum(1 for t in trades if int(t.get("intraday_synthetic", 0) or 0) == 1)

    return WindowMetrics(
        window_id=window_id,
        start_date=start_date,
        end_date=end_date,
        n_days=n_days,
        n_trades=n_trades,
        total_pnl_krw=round(total_pnl_krw, 0),
        win_rate_pct=round(win_rate_pct, 1),
        avg_pnl_pct=round(avg_pnl_pct, 3),
        profit_factor=round(profit_factor, 2),
        sharpe_daily=round(sharpe_daily, 2),
        calmar_ratio=calmar_ratio,
        max_drawdown_pct=round(max_dd, 0),  # KRW 절대값 (필드명은 호환성 유지)
        avg_global_idx=round(avg_gidx, 3),
        regime=regime,
        per_ai=per_ai,
        synthetic_count=synthetic_count,
    )


def _build_report(
    mode:        str,
    source_db:   str,
    date_range:  str,
    window_size: str,
    windows:     List[WindowMetrics],
) -> WalkForwardReport:
    """윈도우 목록 → WalkForwardReport."""

    n_positive      = sum(1 for w in windows if w.total_pnl_krw > 0)
    consistency_pct = n_positive / len(windows) * 100 if windows else 0.0

    # Walk-Forward Sharpe: 윈도우 avg_pnl_pct 시계열의 mean/std × √n
    rois = [w.avg_pnl_pct for w in windows]
    if len(rois) >= 2:
        mean_r = sum(rois) / len(rois)
        var_r  = sum((r - mean_r) ** 2 for r in rois) / len(rois)
        std_r  = math.sqrt(var_r)
        wf_sharpe = (mean_r / std_r * math.sqrt(len(rois))) if std_r > 1e-9 else 0.0
    else:
        wf_sharpe = 0.0

    # ⑧ Walk-Forward Calmar: 거래 수 가중 평균 (거래가 많은 윈도우에 더 많은 가중치)
    valid_calmar = [(w.calmar_ratio, w.n_trades) for w in windows if w.n_trades > 0]
    if valid_calmar:
        total_trades = sum(n for _, n in valid_calmar)
        wf_calmar = round(
            sum(c * n for c, n in valid_calmar) / total_trades if total_trades > 0 else 0.0, 2
        )
    else:
        wf_calmar = 0.0

    # 국면별 통계
    regime_map: Dict[str, list] = {"BEAR": [], "NEUTRAL": [], "BULL": []}
    for w in windows:
        regime_map[w.regime].append(w)

    regime_breakdown: Dict[str, dict] = {}
    for regime, ws in regime_map.items():
        if not ws:
            continue
        # ⑧ 국면별 Calmar 가중 평균
        _rc_vals = [(w.calmar_ratio, w.n_trades) for w in ws if w.n_trades > 0]
        _rc_total = sum(n for _, n in _rc_vals)
        _regime_calmar = round(
            sum(c * n for c, n in _rc_vals) / _rc_total if _rc_total > 0 else 0.0, 2
        )
        regime_breakdown[regime] = {
            "n_windows":     len(ws),
            "n_positive":    sum(1 for w in ws if w.total_pnl_krw > 0),
            "avg_win_rate":  round(sum(w.win_rate_pct for w in ws) / len(ws), 1),
            "avg_pnl_pct":   round(sum(w.avg_pnl_pct for w in ws) / len(ws), 3),
            "avg_sharpe":    round(sum(w.sharpe_daily for w in ws) / len(ws), 2),
            "avg_calmar":    _regime_calmar,
            "total_pnl_krw": round(sum(w.total_pnl_krw for w in ws), 0),
        }

    return WalkForwardReport(
        mode=mode,
        source_db=source_db,
        date_range=date_range,
        window_size=window_size,
        windows=windows,
        n_positive=n_positive,
        consistency_pct=round(consistency_pct, 1),
        wf_sharpe=round(wf_sharpe, 2),
        wf_calmar=wf_calmar,
        regime_breakdown=regime_breakdown,
        total_pnl_krw=round(sum(w.total_pnl_krw for w in windows), 0),
        avg_trades_per_window=round(sum(w.n_trades for w in windows) / len(windows), 1) if windows else 0.0,
    )


# ══════════════════════════════════════════════════════════════════════════════
# 출력 / 보고
# ══════════════════════════════════════════════════════════════════════════════

_REGIME_LABEL = {"BEAR": "약세", "NEUTRAL": "중립", "BULL": "강세"}

def _print_report(report: WalkForwardReport) -> None:
    """콘솔에 테이블 형식으로 결과 출력."""

    mode_label  = "분석(기존 DB)" if report.mode == "analyze" else "격리 백테스트"
    title = (
        f"\nWalk-Forward 검증 [{mode_label}]  |  {report.date_range}"
        f"  |  윈도우: {report.window_size}"
    )
    print(title)
    print(f"데이터: {report.source_db}  |  총 {sum(w.n_trades for w in report.windows)}건")
    print()

    # ── 윈도우 테이블 ─────────────────────────────────────────────────────
    _hdr = (
        f"  {'#':<4}  {'기간':<23}  {'거래':>5}  {'승률':>6}  {'평균수익':>8}"
        f"  {'수익비':>6}  {'Sharpe':>7}  {'Calmar':>7}  {'최대낙폭(원)':>12}  {'국면':<5}"
    )
    print(_hdr)
    print("  " + "-" * (len(_hdr) - 2))

    _any_synthetic = any(w.synthetic_count > 0 for w in report.windows)
    for w in report.windows:
        regime_kor = _REGIME_LABEL.get(w.regime, w.regime)
        pnl_sign   = "+" if w.total_pnl_krw >= 0 else ""
        period_str = f"{w.start_date} ~ {w.end_date}"
        syn_tag    = f"  [합성:{w.synthetic_count}건]" if _any_synthetic and w.synthetic_count > 0 else ""
        calmar_str = f"{w.calmar_ratio:>+7.2f}" if w.calmar_ratio < 99.0 else "  +99.99"
        print(
            f"  {w.window_id:<4}  {period_str:<23}  {w.n_trades:>5}  "
            f"{w.win_rate_pct:>5.1f}%  {w.avg_pnl_pct:>+7.3f}%  "
            f"{w.profit_factor:>6.2f}  {w.sharpe_daily:>+7.2f}  {calmar_str}"
            f"  {w.max_drawdown_pct:>11,.0f}  {regime_kor:<5}"
            f"  ({pnl_sign}{w.total_pnl_krw:,.0f}원){syn_tag}"
        )

    print("  " + "-" * (len(_hdr) - 2))

    # ── 일관성 요약 ────────────────────────────────────────────────────────
    pos_mark    = "✔" if report.consistency_pct >= 70 else ("△" if report.consistency_pct >= 50 else "✘")
    calmar_mark = "🔵" if report.wf_calmar >= 1.0 else ("🟡" if report.wf_calmar >= 0 else "🔴")
    print(
        f"\n  [{pos_mark}] 일관성: {report.n_positive}/{len(report.windows)} 윈도우 양수"
        f"  ({report.consistency_pct:.1f}%)"
        f"  |  WF Sharpe: {report.wf_sharpe:+.2f}"
        f"  |  WF Calmar: {report.wf_calmar:+.2f}"
        f"  |  총 PNL: {report.total_pnl_krw:+,.0f}원"
    )

    # ── AI별 합산 ─────────────────────────────────────────────────────────
    all_ai: Dict[str, dict] = {}
    for w in report.windows:
        for ai, stats in w.per_ai.items():
            if ai not in all_ai:
                all_ai[ai] = {"n": 0, "wins": 0, "pct_sum": 0.0, "pnl": 0.0}
            all_ai[ai]["n"]       += stats["n"]
            all_ai[ai]["wins"]    += int(stats["win_rate"] / 100 * stats["n"] + 0.5)
            all_ai[ai]["pct_sum"] += stats["avg_pct"] * stats["n"]
            all_ai[ai]["pnl"]     += stats["total_pnl"]

    if all_ai:
        print("\n  AI별 성과 합산:")
        for ai, s in sorted(all_ai.items()):
            n = s["n"]
            if n == 0:
                continue
            wr  = s["wins"] / n * 100
            avg = s["pct_sum"] / n
            print(
                f"    {ai:<16} {n:>5}건  승률 {wr:>5.1f}%  "
                f"평균 {avg:>+6.3f}%  계 {s['pnl']:>+10,.0f}원"
            )

    # ── 국면별 분포 ────────────────────────────────────────────────────────
    if report.regime_breakdown:
        print("\n  시장 국면별 성과:")
        for regime, stats in [
            ("BEAR",    report.regime_breakdown.get("BEAR")),
            ("NEUTRAL", report.regime_breakdown.get("NEUTRAL")),
            ("BULL",    report.regime_breakdown.get("BULL")),
        ]:
            if stats is None:
                continue
            label = _REGIME_LABEL.get(regime, regime)
            n_pos = stats["n_positive"]
            n_all = stats["n_windows"]
            print(
                f"    {label}({regime})  {n_all}윈도우  양수 {n_pos}/{n_all}"
                f"  승률 {stats['avg_win_rate']:.1f}%"
                f"  avg {stats['avg_pnl_pct']:>+.3f}%"
                f"  PNL {stats['total_pnl_krw']:>+,.0f}원"
            )

    print()


def _format_telegram(report: WalkForwardReport) -> str:
    """텔레그램 메시지 포맷 (4000자 이내 요약)."""
    mode_label = "분석(기존DB)" if report.mode == "analyze" else "격리백테스트"
    pos_mark   = "✅" if report.consistency_pct >= 70 else ("⚠️" if report.consistency_pct >= 50 else "❌")
    sharpe_mark = "🔵" if report.wf_sharpe >= 1.0 else ("🟡" if report.wf_sharpe >= 0 else "🔴")

    lines = [
        f"📊 Walk-Forward 검증 완료 [{mode_label}]",
        f"기간: {report.date_range}  |  윈도우: {report.window_size}",
        f"총 거래: {sum(w.n_trades for w in report.windows)}건",
        "",
    ]

    lines.append("윈도우별 결과:")
    for w in report.windows:
        regime_kor = _REGIME_LABEL.get(w.regime, w.regime)
        sign = "+" if w.total_pnl_krw >= 0 else ""
        ok   = "✅" if w.total_pnl_krw > 0 else "❌"
        calmar_str = f"{w.calmar_ratio:+.2f}" if w.calmar_ratio < 99.0 else "+99.99"
        lines.append(
            f"  {ok} {w.window_id} {w.start_date}~{w.end_date}"
            f"  {w.n_trades}건 승률{w.win_rate_pct:.0f}%"
            f"  avg{w.avg_pnl_pct:+.2f}%  S{w.sharpe_daily:+.2f}  C{calmar_str}"
            f"  ({sign}{w.total_pnl_krw:,.0f}원)"
        )

    calmar_mark = "🔵" if report.wf_calmar >= 1.0 else ("🟡" if report.wf_calmar >= 0 else "🔴")
    lines += [
        "",
        f"{pos_mark} 일관성: {report.n_positive}/{len(report.windows)} ({report.consistency_pct:.0f}%)",
        f"{sharpe_mark} WF Sharpe: {report.wf_sharpe:+.2f}",
        f"{calmar_mark} WF Calmar: {report.wf_calmar:+.2f}",
        f"총 PNL: {report.total_pnl_krw:+,.0f}원",
    ]

    if report.regime_breakdown:
        lines.append("")
        lines.append("국면별:")
        for regime, stats in report.regime_breakdown.items():
            label = _REGIME_LABEL.get(regime, regime)
            lines.append(
                f"  {label}: {stats['n_windows']}윈도우"
                f"  양수{stats['n_positive']}/{stats['n_windows']}"
                f"  avg{stats['avg_pnl_pct']:+.3f}%"
                f"  S{stats.get('avg_sharpe', 0.0):+.2f}"
                f"  C{stats.get('avg_calmar', 0.0):+.2f}"
            )

    return "\n".join(lines)


def _save_report(report: WalkForwardReport, label: str) -> Path:
    """리포트 JSON 저장."""
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"wf_{report.mode}_{label}_{_TODAY_STR}.json"
    out_path = _OUTPUT_DIR / fname

    # WindowMetrics.per_ai 포함 직렬화
    def _serial(obj):
        if isinstance(obj, WindowMetrics):
            return asdict(obj)
        raise TypeError(f"not serializable: {type(obj)}")

    data = {
        "mode":               report.mode,
        "source_db":          report.source_db,
        "date_range":         report.date_range,
        "window_size":        report.window_size,
        "generated_at":       report.generated_at,
        "consistency_pct":    report.consistency_pct,
        "wf_sharpe":          report.wf_sharpe,
        "n_positive":         report.n_positive,
        "total_pnl_krw":      report.total_pnl_krw,
        "avg_trades_per_window": report.avg_trades_per_window,
        "regime_breakdown":   report.regime_breakdown,
        "windows":            [asdict(w) for w in report.windows],
    }
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


# ══════════════════════════════════════════════════════════════════════════════
# 모드 1: --analyze (기존 DB 분석)
# ══════════════════════════════════════════════════════════════════════════════

def run_analyze(
    db_path:          Path,
    start_date:       Optional[str],
    end_date:         Optional[str],
    window_spec:      str,
    do_telegram:      bool,
    exclude_synthetic: bool = False,
) -> WalkForwardReport:
    """기존 trade_pairs DB를 윈도우 단위로 분석."""

    print(f"[WFV] analyze 모드 | DB: {db_path}")

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row

    # ── 날짜 범위 조건 ────────────────────────────────────────────────────
    where_parts = []
    params: list = []
    if start_date:
        where_parts.append("entry_date >= ?")
        params.append(start_date)
    if end_date:
        where_parts.append("entry_date <= ?")
        params.append(end_date)
    where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

    rows = con.execute(
        f"""SELECT ai_name, ticker, entry_date, entry_time,
                   realized_pnl, pnl_pct, entry_global_idx, hold_days,
                   exit_trigger, mfe_pct, mae_pct,
                   COALESCE(intraday_synthetic, 0) AS intraday_synthetic
            FROM trade_pairs {where_clause}
            ORDER BY entry_date, entry_time""",
        params,
    ).fetchall()
    con.close()

    trades = [dict(r) for r in rows]

    # ── ② --exclude-synthetic: Brownian Bridge/일봉 프록시 체결 제외 ────────
    if exclude_synthetic:
        before = len(trades)
        trades = [t for t in trades if int(t.get("intraday_synthetic", 0) or 0) == 0]
        excluded = before - len(trades)
        if excluded:
            print(f"[WFV] --exclude-synthetic: {excluded}건 합성봉 체결 제외 ({before}→{len(trades)}건)")

    if not trades:
        print("[WFV] 해당 기간의 거래 없음.")
        return WalkForwardReport(
            mode="analyze", source_db=str(db_path),
            date_range=f"{start_date or '전체'} ~ {end_date or '전체'}",
            window_size=window_spec, windows=[], n_positive=0,
            consistency_pct=0.0, wf_sharpe=0.0, wf_calmar=0.0, regime_breakdown={},
            total_pnl_krw=0.0, avg_trades_per_window=0.0,
        )

    actual_start = min(t["entry_date"] for t in trades)
    actual_end   = max(t["entry_date"] for t in trades)
    all_dates    = sorted({t["entry_date"] for t in trades})

    print(f"[WFV] 로드된 거래: {len(trades)}건  ({actual_start} ~ {actual_end})")

    # ── 윈도우 생성 ────────────────────────────────────────────────────────
    if window_spec == "monthly":
        windows_bounds = _monthly_windows(all_dates)
    else:
        try:
            n = int(window_spec)
        except ValueError:
            print(f"[WFV] 알 수 없는 윈도우 크기: {window_spec!r}  → monthly 사용")
            windows_bounds = _monthly_windows(all_dates)
        else:
            windows_bounds = _nday_windows(all_dates, n)

    print(f"[WFV] 윈도우 {len(windows_bounds)}개 생성 (크기: {window_spec})")

    # ── 윈도우별 지표 계산 ─────────────────────────────────────────────────
    window_results: List[WindowMetrics] = []
    for i, (ws, we) in enumerate(windows_bounds, start=1):
        wid = f"W{i:02d}"
        w_trades = [t for t in trades if ws <= t["entry_date"] <= we]
        metrics  = _compute_window_metrics(wid, ws, we, w_trades)
        window_results.append(metrics)
        print(
            f"  {wid}  {ws} ~ {we}  {metrics.n_trades}건  "
            f"승률{metrics.win_rate_pct:.0f}%  avg{metrics.avg_pnl_pct:+.3f}%  "
            f"PNL {metrics.total_pnl_krw:+,.0f}원  [{metrics.regime}]"
        )

    date_range = f"{actual_start} ~ {actual_end}"
    report = _build_report("analyze", str(db_path), date_range, window_spec, window_results)

    _print_report(report)

    # ── 저장 ──────────────────────────────────────────────────────────────
    label    = f"{actual_start.replace('-','')}_{actual_end.replace('-','')}"
    out_path = _save_report(report, label)
    print(f"[WFV] 리포트 저장: {out_path}")

    # ── 텔레그램 ──────────────────────────────────────────────────────────
    if do_telegram:
        _send_telegram(report)

    return report


# ══════════════════════════════════════════════════════════════════════════════
# 모드 2: --run (윈도우별 격리 백테스트)
# ══════════════════════════════════════════════════════════════════════════════

def run_isolated(
    start_date:  str,
    end_date:    str,
    window_spec: str,
    do_telegram: bool,
) -> WalkForwardReport:
    """윈도우별 격리 DB로 독립 백테스트 실행 — 진정한 Walk-Forward 검증."""

    print(f"[WFV] run 모드 (격리 백테스트)  {start_date} ~ {end_date}  윈도우={window_spec}")

    # ── 거래일 목록 생성 (주말 제외) ──────────────────────────────────────
    sd = datetime.date.fromisoformat(start_date)
    ed = datetime.date.fromisoformat(end_date)
    all_trading_dates: List[str] = []
    cur = sd
    while cur <= ed:
        if cur.weekday() < 5:
            all_trading_dates.append(cur.isoformat())
        cur += datetime.timedelta(days=1)

    # ── 윈도우 경계 생성 ──────────────────────────────────────────────────
    if window_spec == "monthly":
        windows_bounds = _monthly_windows(all_trading_dates)
    else:
        try:
            n = int(window_spec)
        except ValueError:
            n = 25
        windows_bounds = _nday_windows(all_trading_dates, n)

    print(f"[WFV] {len(windows_bounds)}개 윈도우 × 격리 백테스트 예정")
    for i, (ws, we) in enumerate(windows_bounds, start=1):
        print(f"  W{i:02d}  {ws} ~ {we}")

    # ── 사용자 확인 ────────────────────────────────────────────────────────
    est_min = sum(
        max(1, len([d for d in all_trading_dates if ws <= d <= we])) * 0.5
        for ws, we in windows_bounds
    )
    print(f"\n예상 소요: 약 {est_min:.0f}분 이상 (윈도우당 장중봉 수집 포함)")
    ans = input("계속하시겠습니까? [y/N] ").strip().lower()
    if ans != "y":
        print("[WFV] 취소됨.")
        sys.exit(0)

    _TEMP_WF_DIR.mkdir(parents=True, exist_ok=True)

    window_results: List[WindowMetrics] = []

    for i, (ws, we) in enumerate(windows_bounds, start=1):
        wid    = f"W{i:02d}"
        db_tag = f"{ws.replace('-','')}_{we.replace('-','')}"
        temp_db = _TEMP_WF_DIR / f"wf_{db_tag}.db"

        print(f"\n{'='*60}")
        print(f"  [{wid}] 격리 백테스트 시작: {ws} ~ {we}")
        print(f"  DB: {temp_db}")
        print(f"{'='*60}")

        env = {**os.environ, "PORTFOLIO_DB_PATH": str(temp_db)}

        try:
            result = subprocess.run(
                [sys.executable, "-X", "utf8",
                 str(_PROJECT_ROOT / "_batch_backtest.py"),
                 ws, we, "--skip-weekends"],
                env=env,
                cwd=str(_PROJECT_ROOT),
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=None,
            )
            if result.returncode != 0:
                print(f"  [WFV] [{wid}] _batch_backtest.py 오류 (returncode={result.returncode})")
        except Exception as exc:
            print(f"  [WFV] [{wid}] 예외 발생: {exc}")

        # ── 결과 읽기 ──────────────────────────────────────────────────────
        if temp_db.exists():
            con = sqlite3.connect(temp_db)
            con.row_factory = sqlite3.Row
            rows = con.execute(
                """SELECT ai_name, ticker, entry_date, entry_time,
                          realized_pnl, pnl_pct, entry_global_idx, hold_days,
                          exit_trigger, mfe_pct, mae_pct,
                          COALESCE(intraday_synthetic, 0) AS intraday_synthetic
                   FROM trade_pairs
                   ORDER BY entry_date, entry_time"""
            ).fetchall()
            con.close()
            w_trades = [dict(r) for r in rows]
        else:
            print(f"  [WFV] [{wid}] DB 미생성 — 빈 결과")
            w_trades = []

        metrics = _compute_window_metrics(wid, ws, we, w_trades)
        window_results.append(metrics)
        print(
            f"  [{wid}] 완료: {metrics.n_trades}건  "
            f"승률{metrics.win_rate_pct:.0f}%  PNL {metrics.total_pnl_krw:+,.0f}원"
        )

    date_range = f"{start_date} ~ {end_date}"
    report = _build_report("run", f"격리DB×{len(windows_bounds)}", date_range, window_spec, window_results)

    _print_report(report)

    label    = f"{start_date.replace('-','')}_{end_date.replace('-','')}"
    out_path = _save_report(report, label)
    print(f"[WFV] 리포트 저장: {out_path}")

    if do_telegram:
        _send_telegram(report)

    return report


# ══════════════════════════════════════════════════════════════════════════════
# 텔레그램 전송
# ══════════════════════════════════════════════════════════════════════════════

def _send_telegram(report: WalkForwardReport, chat_id: str = _DEFAULT_CHAT_ID) -> None:
    """텔레그램으로 WFV 결과 전송."""
    try:
        from src.utils.telegram_notifier import send_message
        text = _format_telegram(report)
        ok   = send_message(text, chat_id=chat_id)
        print(f"[WFV] 텔레그램 {'전송 완료' if ok else '전송 실패'}")
    except Exception as exc:
        print(f"[WFV] 텔레그램 전송 오류: {exc}")


# ══════════════════════════════════════════════════════════════════════════════
# 비교 분석: 두 기간 비교
# ══════════════════════════════════════════════════════════════════════════════

def compare_periods(
    db_path:    Path,
    period_a:   Tuple[str, str],
    period_b:   Tuple[str, str],
    label_a:    str = "Before",
    label_b:    str = "After",
) -> None:
    """두 기간의 성과 차이를 비교 출력 (전략 변경 전/후 비교에 유용).

    예: 전략 튜닝 전(2026-01~02) vs 후(2026-03~04) 비교
    """

    def _load(start, end) -> List[dict]:
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        rows = con.execute(
            """SELECT ai_name, ticker, entry_date, entry_time,
                      realized_pnl, pnl_pct, entry_global_idx
               FROM trade_pairs
               WHERE entry_date >= ? AND entry_date <= ?
               ORDER BY entry_date""",
            (start, end),
        ).fetchall()
        con.close()
        return [dict(r) for r in rows]

    trades_a = _load(*period_a)
    trades_b = _load(*period_b)

    m_a = _compute_window_metrics("A", period_a[0], period_a[1], trades_a)
    m_b = _compute_window_metrics("B", period_b[0], period_b[1], trades_b)

    print(f"\n📊 기간 비교 분석")
    print(f"  {'항목':<20} {label_a:<20} {label_b:<20} {'변화':>10}")
    print("  " + "-" * 72)

    def _row(label, va, vb, fmt=".2f", sfx=""):
        delta = vb - va
        dsign = "+" if delta >= 0 else ""
        print(f"  {label:<20} {va:{fmt}}{sfx}  {vb:{fmt}}{sfx}  {dsign}{delta:{fmt}}{sfx}")

    _row("거래 수",         m_a.n_trades,         m_b.n_trades,         fmt="d")
    _row("승률",           m_a.win_rate_pct,      m_b.win_rate_pct,     fmt=".1f",   sfx="%")
    _row("평균 수익률",     m_a.avg_pnl_pct,       m_b.avg_pnl_pct,      fmt=".3f",   sfx="%")
    _row("수익 비율(PF)",   m_a.profit_factor,     m_b.profit_factor,    fmt=".2f")
    _row("Sharpe",        m_a.sharpe_daily,      m_b.sharpe_daily,     fmt=".2f")
    _row("최대 낙폭(원)",   m_a.max_drawdown_pct,  m_b.max_drawdown_pct, fmt=",.0f")
    _row("평균 gIdx",      m_a.avg_global_idx,    m_b.avg_global_idx,   fmt=".3f")
    print(
        f"  {'총 PNL':<20} {m_a.total_pnl_krw:>12,.0f}원  "
        f"{m_b.total_pnl_krw:>12,.0f}원  "
        f"{m_b.total_pnl_krw - m_a.total_pnl_krw:>+12,.0f}원"
    )
    print()


# ══════════════════════════════════════════════════════════════════════════════
# 모드 3: --regime (거래 단위 레짐별 상세 분석)
# ══════════════════════════════════════════════════════════════════════════════

def _trade_regime(gidx: float) -> str:
    """개별 거래의 entry_global_idx → 레짐 분류."""
    if gidx < 0.45:
        return "BEAR"
    elif gidx > 0.65:
        return "BULL"
    else:
        return "NEUTRAL"


def _regime_stats(trades: List[dict]) -> dict:
    """거래 목록 → 레짐 성과 요약 dict."""
    if not trades:
        return {"n": 0, "win_rate": 0.0, "avg_pnl_pct": 0.0,
                "profit_factor": 0.0, "sharpe": 0.0, "calmar": 0.0, "total_pnl": 0.0}

    pnls     = [float(t.get("realized_pnl", 0) or 0) for t in trades]
    pnl_pcts = [float(t.get("pnl_pct", 0) or 0) for t in trades]
    n        = len(trades)

    win_rate     = sum(1 for p in pnl_pcts if p > 0) / n * 100
    avg_pnl_pct  = sum(pnl_pcts) / n
    total_pnl    = sum(pnls)
    wins_sum     = sum(p for p in pnls if p > 0)
    losses_sum   = abs(sum(p for p in pnls if p < 0))
    profit_factor = (
        min(wins_sum / losses_sum, 99.99) if losses_sum > 0
        else (99.99 if wins_sum > 0 else 0.0)
    )

    # Sharpe (일별 PNL 기준)
    daily_pnl: Dict[str, float] = {}
    for t in trades:
        d = t["entry_date"]
        daily_pnl[d] = daily_pnl.get(d, 0.0) + float(t.get("realized_pnl", 0) or 0)
    daily_vals = list(daily_pnl.values())
    if len(daily_vals) >= 5:
        mean_d = sum(daily_vals) / len(daily_vals)
        var_d  = sum((x - mean_d) ** 2 for x in daily_vals) / len(daily_vals)
        std_d  = math.sqrt(var_d)
        sharpe = (mean_d / std_d * math.sqrt(_TRADING_DAYS_PER_YEAR)) if std_d > 1e-9 else 0.0
    else:
        sharpe = 0.0

    # ⑧ Calmar (pnl_pct equity curve 기반, 자본 독립적)
    sorted_trades = sorted(trades, key=lambda t: (t["entry_date"], t.get("entry_time", "")))
    daily_rets_map: Dict[str, list] = {}
    for t in sorted_trades:
        daily_rets_map.setdefault(t["entry_date"], []).append(float(t.get("pnl_pct", 0) or 0))
    daily_avg_rets = [sum(v) / len(v) for v in [daily_rets_map[d] for d in sorted(daily_rets_map)]]
    if len(daily_avg_rets) >= 5:
        eq = 1.0; peak = 1.0; max_dd_pct = 0.0
        for r in daily_avg_rets:
            eq *= (1.0 + r / 100.0)
            if eq > peak:
                peak = eq
            if peak > 0:
                dd = (peak - eq) / peak * 100.0
                if dd > max_dd_pct:
                    max_dd_pct = dd
        ann_ret = sum(daily_avg_rets) / len(daily_avg_rets) * _TRADING_DAYS_PER_YEAR
        if max_dd_pct > 0.01:
            calmar = round(ann_ret / max_dd_pct, 2)
        elif ann_ret > 0:
            calmar = 99.99
        else:
            calmar = 0.0
    else:
        calmar = 0.0

    return {
        "n": n,
        "win_rate":     round(win_rate, 1),
        "avg_pnl_pct":  round(avg_pnl_pct, 3),
        "profit_factor": round(profit_factor, 2),
        "sharpe":       round(sharpe, 2),
        "calmar":       calmar,
        "total_pnl":    round(total_pnl, 0),
    }


def run_regime_detail(
    db_path:          Path,
    start_date:       Optional[str],
    end_date:         Optional[str],
    exclude_synthetic: bool = False,
    do_telegram:      bool  = False,
) -> None:
    """⑤ 레짐별 분리 — 거래 단위(entry_global_idx)로 레짐 분류 후 상세 분석.

    현재 WFV의 윈도우 단위 레짐(월 평균 gIdx)과 달리, 개별 거래의
    entry_global_idx 로 각 거래를 직접 분류하여 정밀한 레짐 성과를 산출.

    출력:
    1. 레짐별 총괄 성과 (BEAR / NEUTRAL / BULL)
    2. AI × 레짐 크로스 매트릭스
    3. 월별 레짐 분포 추이 (gIdx 범위 시각화)
    """

    print(f"[WFV-Regime] DB: {db_path}")

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row

    where_parts, params = [], []
    if start_date:
        where_parts.append("entry_date >= ?"); params.append(start_date)
    if end_date:
        where_parts.append("entry_date <= ?"); params.append(end_date)
    where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

    rows = con.execute(
        f"""SELECT ai_name, ticker, entry_date, entry_time,
                   realized_pnl, pnl_pct, entry_global_idx,
                   COALESCE(intraday_synthetic, 0) AS intraday_synthetic
            FROM trade_pairs {where_clause}
            ORDER BY entry_date, entry_time""",
        params,
    ).fetchall()
    con.close()

    trades = [dict(r) for r in rows]

    if exclude_synthetic:
        before = len(trades)
        trades = [t for t in trades if int(t.get("intraday_synthetic", 0) or 0) == 0]
        excl   = before - len(trades)
        if excl:
            print(f"[WFV-Regime] --exclude-synthetic: {excl}건 제외 ({before}→{len(trades)}건)")

    if not trades:
        print("[WFV-Regime] 해당 기간의 거래 없음.")
        return

    actual_start = min(t["entry_date"] for t in trades)
    actual_end   = max(t["entry_date"] for t in trades)
    print(f"[WFV-Regime] {len(trades)}건  ({actual_start} ~ {actual_end})")

    # ── 거래별 레짐 태깅 ──────────────────────────────────────────────────────
    for t in trades:
        gidx = float(t.get("entry_global_idx") or 0.55)
        t["_regime"] = _trade_regime(gidx)

    by_regime: Dict[str, list] = {"BEAR": [], "NEUTRAL": [], "BULL": []}
    for t in trades:
        by_regime[t["_regime"]].append(t)

    regime_stats: Dict[str, dict] = {r: _regime_stats(ts) for r, ts in by_regime.items()}

    # ── 출력: 레짐별 총괄 ─────────────────────────────────────────────────────
    hdr_line = "─" * 78
    print(f"\n{'레짐별 상세 분석 (거래 단위)':^78}")
    print(f"기간: {actual_start} ~ {actual_end}  |  전체 {len(trades):,}건")
    print(hdr_line)
    print(f"  {'레짐':<12}  {'거래':>5}  {'승률':>6}  {'평균수익':>8}  {'수익비':>6}  {'Sharpe':>7}  {'Calmar':>7}  {'총PNL':>14}")
    print(hdr_line)

    regime_order = [("약세(BEAR)", "BEAR"), ("중립(NEUTRAL)", "NEUTRAL"), ("강세(BULL)", "BULL")]
    for label, key in regime_order:
        s = regime_stats[key]
        if s["n"] == 0:
            print(f"  {label:<12}  {'(없음)':>5}")
            continue
        sign       = "+" if s["total_pnl"] >= 0 else ""
        shr        = f"{s['sharpe']:+.2f}"
        calmar_str = f"{s['calmar']:+.2f}" if s["calmar"] < 99.0 else "+99.99"
        print(
            f"  {label:<12}  {s['n']:>5}  {s['win_rate']:>5.1f}%"
            f"  {s['avg_pnl_pct']:>+7.3f}%  {s['profit_factor']:>6.2f}"
            f"  {shr:>7}  {calmar_str:>7}  {sign}{s['total_pnl']:>13,.0f}원"
        )

    print(hdr_line)

    # ── AI × 레짐 크로스 매트릭스 ────────────────────────────────────────────
    all_ais = sorted({t["ai_name"] for t in trades})
    print(f"\n  AI × 레짐 매트릭스 (거래수 / 승률 / 평균수익 / 총PNL):")
    print(f"  {'':16}  {'BEAR':<28}  {'NEUTRAL':<28}  {'BULL':<28}")
    print(f"  {'':16}  {'─'*28}  {'─'*28}  {'─'*28}")

    for ai in all_ais:
        row_parts = [f"  {ai:<16}"]
        for _, key in regime_order:
            ai_trades = [t for t in by_regime[key] if t["ai_name"] == ai]
            if not ai_trades:
                row_parts.append(f"  {'─':^28}")
                continue
            n    = len(ai_trades)
            pcts = [float(t.get("pnl_pct", 0) or 0) for t in ai_trades]
            wr   = sum(1 for p in pcts if p > 0) / n * 100
            avg  = sum(pcts) / n
            pnl  = sum(float(t.get("realized_pnl", 0) or 0) for t in ai_trades)
            sign = "+" if pnl >= 0 else ""
            row_parts.append(f"  {n:>3}건 {wr:>4.0f}% {avg:>+6.3f}% {sign}{pnl:>9,.0f}원")
        print("".join(row_parts))

    # ── 월별 레짐 분포 추이 ───────────────────────────────────────────────────
    monthly: Dict[str, list] = {}
    for t in trades:
        ym = t["entry_date"][:7]
        if ym not in monthly:
            monthly[ym] = []
        monthly[ym].append(t)

    print(f"\n  월별 레짐 분포 (B=약세 N=중립 U=강세  gIdx 평균):")
    print(f"  {'월':<9}  {'거래':>5}  {'B':>4}  {'N':>4}  {'U':>4}  {'gIdx':>6}  {'PNL':>12}")
    for ym in sorted(monthly):
        m_trades = monthly[ym]
        n_b = sum(1 for t in m_trades if t["_regime"] == "BEAR")
        n_n = sum(1 for t in m_trades if t["_regime"] == "NEUTRAL")
        n_u = sum(1 for t in m_trades if t["_regime"] == "BULL")
        gidx_vals = [float(t.get("entry_global_idx") or 0) for t in m_trades
                     if t.get("entry_global_idx")]
        avg_gidx = sum(gidx_vals) / len(gidx_vals) if gidx_vals else 0.0
        m_pnl = sum(float(t.get("realized_pnl", 0) or 0) for t in m_trades)
        sign  = "+" if m_pnl >= 0 else ""
        # 비례 막대 (총 16칸): B=약세 N=중립 U=강세
        total_m = len(m_trades)
        w_b = round(n_b / total_m * 16) if total_m else 0
        w_n = round(n_n / total_m * 16) if total_m else 0
        w_u = max(0, 16 - w_b - w_n)
        bar = ("B" * w_b) + ("N" * w_n) + ("U" * w_u)
        print(
            f"  {ym}  {len(m_trades):>5}  {n_b:>4}  {n_n:>4}  {n_u:>4}"
            f"  {avg_gidx:>6.3f}  {sign}{m_pnl:>11,.0f}원"
            f"  [{bar}]"
        )

    print()

    # ── 텔레그램 요약 ─────────────────────────────────────────────────────────
    if do_telegram:
        lines = [
            "📊 레짐별 분석 (거래 단위)",
            f"기간: {actual_start} ~ {actual_end}  |  {len(trades):,}건",
            "",
        ]
        for label, key in regime_order:
            s = regime_stats[key]
            if s["n"] == 0:
                continue
            ok         = "✅" if s["total_pnl"] > 0 else "❌"
            calmar_str = f"{s['calmar']:+.2f}" if s["calmar"] < 99.0 else "+99.99"
            lines.append(
                f"{ok} {label}: {s['n']}건 승률{s['win_rate']:.0f}%"
                f" avg{s['avg_pnl_pct']:+.3f}% PF{s['profit_factor']:.2f}"
                f" S{s['sharpe']:+.2f} C{calmar_str}  PNL{s['total_pnl']:+,.0f}원"
            )
        lines += ["", "AI × 레짐 매트릭스:"]
        for ai in all_ais:
            ai_parts = [f"  {ai}"]
            for _, key in regime_order:
                ai_trades = [t for t in by_regime[key] if t["ai_name"] == ai]
                if not ai_trades:
                    ai_parts.append("-")
                    continue
                n   = len(ai_trades)
                pcts = [float(t.get("pnl_pct", 0) or 0) for t in ai_trades]
                wr  = sum(1 for p in pcts if p > 0) / n * 100
                avg = sum(pcts) / n
                ai_parts.append(f"{n}건 {wr:.0f}% {avg:+.3f}%")
            lines.append(" / ".join(ai_parts))

        try:
            from src.utils.telegram_notifier import send_message
            send_message("\n".join(lines), chat_id=_DEFAULT_CHAT_ID)
            print("[WFV-Regime] 텔레그램 전송 완료")
        except Exception as exc:
            print(f"[WFV-Regime] 텔레그램 전송 오류: {exc}")


# ══════════════════════════════════════════════════════════════════════════════
# CLI 진입점
# ══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Walk-Forward 검증 파이프라인",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument(
        "--analyze", action="store_true",
        help="기존 trade_pairs DB 분석 (빠름)",
    )
    mode_grp.add_argument(
        "--run", action="store_true",
        help="윈도우별 격리 백테스트 실행 (느림, 진정한 WFV)",
    )
    mode_grp.add_argument(
        "--compare", nargs=4, metavar=("A_START", "A_END", "B_START", "B_END"),
        help="두 기간 성과 비교 (전략 변경 전/후)",
    )
    mode_grp.add_argument(
        "--regime", action="store_true",
        help="⑤ 거래 단위 레짐별 분석 (entry_global_idx 기준 BEAR/NEUTRAL/BULL 분류)",
    )

    parser.add_argument("--start",   default=None, help="분석 시작일 YYYY-MM-DD")
    parser.add_argument("--end",     default=None, help="분석 종료일 YYYY-MM-DD")
    parser.add_argument(
        "--window", default="monthly",
        help="윈도우 크기: 'monthly' 또는 N거래일 정수 (기본: monthly)",
    )
    parser.add_argument(
        "--db", default=str(_DB_PATH_DEFAULT),
        help=f"분석 대상 DB 경로 (기본: {_DB_PATH_DEFAULT})",
    )
    parser.add_argument("--telegram", action="store_true", help="결과를 텔레그램으로 전송")
    parser.add_argument(
        "--exclude-synthetic", action="store_true",
        help="② Brownian Bridge/일봉 프록시 체결(intraday_synthetic=1) 제외 후 분석",
    )
    parser.add_argument(
        "--label-a", default="Before",
        help="--compare 모드: A 기간 레이블",
    )
    parser.add_argument(
        "--label-b", default="After",
        help="--compare 모드: B 기간 레이블",
    )

    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"[WFV] DB 없음: {db_path}")
        sys.exit(1)

    if args.analyze:
        run_analyze(
            db_path            = db_path,
            start_date         = args.start,
            end_date           = args.end,
            window_spec        = args.window,
            do_telegram        = args.telegram,
            exclude_synthetic  = args.exclude_synthetic,
        )

    elif args.run:
        if not args.start or not args.end:
            print("[WFV] --run 모드는 --start 와 --end 가 필수입니다.")
            sys.exit(1)
        run_isolated(
            start_date = args.start,
            end_date   = args.end,
            window_spec= args.window,
            do_telegram= args.telegram,
        )

    elif args.compare:
        a_start, a_end, b_start, b_end = args.compare
        compare_periods(
            db_path  = db_path,
            period_a = (a_start, a_end),
            period_b = (b_start, b_end),
            label_a  = args.label_a,
            label_b  = args.label_b,
        )

    elif args.regime:
        run_regime_detail(
            db_path            = db_path,
            start_date         = args.start,
            end_date           = args.end,
            exclude_synthetic  = args.exclude_synthetic,
            do_telegram        = args.telegram,
        )


if __name__ == "__main__":
    main()
