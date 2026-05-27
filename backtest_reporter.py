"""
백테스트 종합 성과 리포터.

batch_backtest_report.json + 로그 파일에서 거래 데이터를 파싱해
AI별·일별·주별·월별 수익률, 승률, MDD, Sharpe 등 전략 개선 지표를 출력한다.

사용법:
    py backtest_reporter.py                         # 최신 data/backtest_batch_report.json
    py backtest_reporter.py data/my_report.json     # 지정 파일
    py backtest_reporter.py --log data/Log/*.log    # 로그 파일 직접 파싱
"""

from __future__ import annotations

import sys
import re
import json
import math
import datetime
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# ─────────────────────────────────────────────────────────────────────────────
# Data models
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Trade:
    date:      str      # YYYY-MM-DD
    ai_name:   str
    ticker:    str
    action:    str      # BUY / SELL
    qty:       int
    price:     float
    cash_after: Optional[float] = None

    @property
    def value(self) -> float:
        return self.qty * self.price


@dataclass
class DailyResult:
    date:           str
    weekday:        str
    ai_capitals:    Dict[str, float]   # ai_name → remaining cash
    positions:      Dict[str, int]     # ticker → shares held (net across all AIs? per AI?)
    orders:         int
    fills:          int
    errors:         int
    completed:      bool

    # computed
    total_invested: float = 0.0   # cash deployed (not remaining)


# ─────────────────────────────────────────────────────────────────────────────
# Parser — batch_report JSON
# ─────────────────────────────────────────────────────────────────────────────

_POSITION_RE  = re.compile(
    r"POSITION OPENED:\s*(\w+)\s+holds\s+(\d+)\s+shares of\s+(\S+)\.\s*Remaining Cash:\s*([\d,]+)"
)
_FILL_RE      = re.compile(r"EXECUTION FILLED.*")
_ORDER_RE     = re.compile(r"ORDER CREATED:\s+(\w+)\s+(BUY|SELL)\s+(\d+)\s+shares of\s+(\S+)\s+@\s+([\d,.]+)")

# Initial capital per AI (matches TEST_MODE CAPITAL_PER_AI)
_INITIAL_CAPITAL_PER_AI = 100_000.0


def _parse_cash(s: str) -> float:
    return float(s.replace(",", ""))


def _load_batch_report(path: Path) -> list:
    if not path.exists():
        raise FileNotFoundError(f"리포트 파일 없음: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _extract_ai_cash(position_details: List[str]) -> Dict[str, float]:
    """
    POSITION OPENED 로그에서 AI별 마지막 Remaining Cash를 추출한다.
    """
    ai_cash: Dict[str, float] = {}
    for line in position_details:
        m = _POSITION_RE.search(line)
        if m:
            ai_name    = m.group(1)
            cash_str   = m.group(4)
            ai_cash[ai_name] = _parse_cash(cash_str)
    return ai_cash


def _extract_positions(position_details: List[str]) -> List[Tuple[str, str, int]]:
    """Returns list of (ai_name, ticker, qty)."""
    result = []
    for line in position_details:
        m = _POSITION_RE.search(line)
        if m:
            ai_name = m.group(1)
            qty     = int(m.group(2))
            ticker  = m.group(3)
            result.append((ai_name, ticker, qty))
    return result


def _extract_orders(order_details: List[str]) -> List[Tuple[str, str, int, str, float]]:
    """Returns list of (ai_name, action, qty, ticker, price)."""
    result = []
    for line in order_details:
        m = _ORDER_RE.search(line)
        if m:
            ai_name = m.group(1)
            action  = m.group(2)
            qty     = int(m.group(3))
            ticker  = m.group(4)
            price   = float(m.group(5).replace(",", ""))
            result.append((ai_name, action, qty, ticker, price))
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Performance metrics
# ─────────────────────────────────────────────────────────────────────────────

def _calc_mdd(equity_series: List[float]) -> float:
    """최대낙폭 (MDD) — 피크 대비 최대 낙폭 %"""
    if not equity_series:
        return 0.0
    peak = equity_series[0]
    mdd  = 0.0
    for v in equity_series:
        if v > peak:
            peak = v
        dd = (peak - v) / peak if peak > 0 else 0.0
        mdd = max(mdd, dd)
    return mdd * 100.0


def _calc_sharpe(daily_returns: List[float], rf: float = 0.0) -> float:
    """일간 수익률 시계열에서 연환산 Sharpe Ratio 계산."""
    if len(daily_returns) < 2:
        return 0.0
    n     = len(daily_returns)
    mean  = sum(daily_returns) / n
    var   = sum((r - mean) ** 2 for r in daily_returns) / (n - 1)
    std   = math.sqrt(var) if var > 0 else 0.0
    if std < 1e-10:
        return 0.0
    return (mean - rf) / std * math.sqrt(252)


def _win_rate(pnl_list: List[float]) -> float:
    """양수 P&L 비율 (승률 %)"""
    if not pnl_list:
        return 0.0
    wins = sum(1 for p in pnl_list if p > 0)
    return wins / len(pnl_list) * 100.0


# ─────────────────────────────────────────────────────────────────────────────
# Report builder
# ─────────────────────────────────────────────────────────────────────────────

def build_report(records: list) -> None:
    """batch_report JSON에서 종합 성과 리포트를 출력한다."""

    if not records:
        print("  [리포터] 데이터 없음")
        return

    # ── 1. AI별 일간 잔고 추적 ──────────────────────────────────────────────
    # known AI names: auto-detect from position_details
    all_ai_names: set = set()
    for rec in records:
        for pos in rec.get("position_details", []):
            m = _POSITION_RE.search(pos)
            if m:
                all_ai_names.add(m.group(1))

    if not all_ai_names:
        all_ai_names = {"EmotionalAI", "StatisticalAI", "SwingAI", "MomentumAI"}

    ai_names = sorted(all_ai_names)

    # AI별 잔고 시계열 (일별)
    ai_cash_series:  Dict[str, List[float]] = {n: [_INITIAL_CAPITAL_PER_AI] for n in ai_names}
    ai_daily_pnl:    Dict[str, List[float]] = {n: [] for n in ai_names}
    daily_total_cash: List[float]           = []
    daily_dates:     List[str]             = []
    daily_orders:    List[int]             = []
    daily_fills:     List[int]             = []
    daily_positions: List[int]             = []
    daily_completed: List[bool]            = []

    for rec in records:
        date_str   = rec["date"]
        positions  = rec.get("position_details", [])
        ai_cash    = _extract_ai_cash(positions)

        daily_dates.append(date_str)
        daily_orders.append(rec.get("orders", 0))
        daily_fills.append(rec.get("fills", 0))
        daily_positions.append(rec.get("positions", 0))
        daily_completed.append(rec.get("completed", False))

        # 잔고 업데이트 & 일간 P&L
        total_today = 0.0
        for ai in ai_names:
            if ai in ai_cash:
                new_cash = ai_cash[ai]
                # positions이 있으면 투자된 금액(포지션 가치)은 집계 불가 — cash만 추적
                prev_cash = ai_cash_series[ai][-1]
                pnl = new_cash - prev_cash   # 음수 = 매수로 현금 감소, 양수 = 매도/수익
                ai_daily_pnl[ai].append(pnl)
                ai_cash_series[ai].append(new_cash)
                total_today += new_cash
            else:
                prev_cash = ai_cash_series[ai][-1]
                ai_daily_pnl[ai].append(0.0)
                ai_cash_series[ai].append(prev_cash)
                total_today += prev_cash
        daily_total_cash.append(total_today)

    # ── 2. 전체 수익률 계산 ────────────────────────────────────────────────
    initial_total = _INITIAL_CAPITAL_PER_AI * len(ai_names)
    final_total   = daily_total_cash[-1] if daily_total_cash else initial_total
    total_return_pct = (final_total - initial_total) / initial_total * 100.0

    # 전체 일간 수익률 (현금 기준)
    total_equity_series = [initial_total] + daily_total_cash
    daily_returns_total = [
        (total_equity_series[i+1] - total_equity_series[i]) / total_equity_series[i]
        for i in range(len(total_equity_series) - 1)
    ]

    mdd_total   = _calc_mdd(total_equity_series)
    sharpe_total = _calc_sharpe(daily_returns_total)

    # ── 3. AI별 성과 ──────────────────────────────────────────────────────
    ai_metrics: Dict[str, dict] = {}
    for ai in ai_names:
        series  = [_INITIAL_CAPITAL_PER_AI] + ai_cash_series[ai][1:]
        init    = series[0]
        final   = series[-1]
        ret_pct = (final - init) / init * 100.0 if init > 0 else 0.0

        day_rets = [(series[i+1] - series[i]) / series[i] for i in range(len(series)-1)
                    if series[i] > 0]
        pnl_list = ai_daily_pnl[ai]
        wins     = sum(1 for p in pnl_list if p > 0)
        losses   = sum(1 for p in pnl_list if p < 0)
        flat     = sum(1 for p in pnl_list if p == 0)
        win_rate = wins / len(pnl_list) * 100 if pnl_list else 0.0
        mdd      = _calc_mdd(series)
        sharpe   = _calc_sharpe(day_rets)
        avg_win  = sum(p for p in pnl_list if p > 0) / max(wins, 1)
        avg_loss = sum(p for p in pnl_list if p < 0) / max(losses, 1)

        # consecutive wins/losses
        max_consec_win  = _max_consecutive(pnl_list, positive=True)
        max_consec_loss = _max_consecutive(pnl_list, positive=False)

        ai_metrics[ai] = {
            "initial":          init,
            "final":            final,
            "return_pct":       ret_pct,
            "win_rate":         win_rate,
            "wins":             wins,
            "losses":           losses,
            "flat":             flat,
            "avg_win_krw":      avg_win,
            "avg_loss_krw":     avg_loss,
            "mdd_pct":          mdd,
            "sharpe":           sharpe,
            "max_consec_win":   max_consec_win,
            "max_consec_loss":  max_consec_loss,
            "equity_series":    series,
            "daily_pnl":        pnl_list,
        }

    # ── 4. 주별 집계 ──────────────────────────────────────────────────────
    weekly: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for i, date_str in enumerate(daily_dates):
        d   = datetime.date.fromisoformat(date_str)
        wk  = f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"
        for ai in ai_names:
            if i < len(ai_daily_pnl[ai]):
                weekly[wk][ai] += ai_daily_pnl[ai][i]

    # ── 5. 월별 집계 ──────────────────────────────────────────────────────
    monthly: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for i, date_str in enumerate(daily_dates):
        mo  = date_str[:7]   # YYYY-MM
        for ai in ai_names:
            if i < len(ai_daily_pnl[ai]):
                monthly[mo][ai] += ai_daily_pnl[ai][i]

    # ────────────────────────────────────────────────────────────────────
    # OUTPUT
    # ────────────────────────────────────────────────────────────────────

    line = "=" * 72
    sep  = "-" * 72

    print(f"\n{line}")
    print(f"  백테스트 종합 성과 리포트")
    print(f"  기간: {daily_dates[0] if daily_dates else 'N/A'} ~ {daily_dates[-1] if daily_dates else 'N/A'}")
    print(f"  총 거래일수: {len(daily_dates)}일  |  완료: {sum(daily_completed)}일  |  미완료: {len(daily_completed)-sum(daily_completed)}일")
    print(line)

    # ── 전체 포트폴리오 요약 ──────────────────────────────────────────────
    print(f"\n  ▶ 전체 포트폴리오 요약")
    print(sep)
    print(f"  초기 총 시드   : {initial_total:>12,.0f} KRW")
    print(f"  최종 잔고(현금): {final_total:>12,.0f} KRW")
    print(f"  총 수익률       : {total_return_pct:>+10.2f} %")
    print(f"  MDD             : {mdd_total:>10.2f} %")
    print(f"  Sharpe Ratio    : {sharpe_total:>10.2f}")
    print(f"  총 주문 수       : {sum(daily_orders):>10}")
    print(f"  총 체결 수       : {sum(daily_fills):>10}")
    print(f"  총 포지션 오픈   : {sum(daily_positions):>10}")

    # ── AI별 성과 비교 ───────────────────────────────────────────────────
    print(f"\n  ▶ AI별 성과 비교")
    print(sep)
    hdr = f"  {'AI':<16} {'초기':>8} {'최종':>8} {'수익률':>7} {'승률':>6} {'MDD':>6} {'Sharpe':>7} {'연속승':>5} {'연속패':>5}"
    print(hdr)
    print(f"  {'-'*66}")
    for ai, m in sorted(ai_metrics.items(), key=lambda x: -x[1]["return_pct"]):
        print(
            f"  {ai:<16} "
            f"{m['initial']:>8,.0f} "
            f"{m['final']:>8,.0f} "
            f"{m['return_pct']:>+7.2f}% "
            f"{m['win_rate']:>5.1f}% "
            f"{m['mdd_pct']:>5.1f}% "
            f"{m['sharpe']:>7.2f} "
            f"{m['max_consec_win']:>5} "
            f"{m['max_consec_loss']:>5}"
        )

    print(f"\n  ▶ AI별 평균 수익/손실 (현금 변화 기준)")
    print(sep)
    hdr2 = f"  {'AI':<16} {'승':>4} {'패':>4} {'보합':>4} {'평균수익':>10} {'평균손실':>10} {'손익비':>7}"
    print(hdr2)
    print(f"  {'-'*55}")
    for ai, m in ai_metrics.items():
        rr = abs(m["avg_win_krw"] / m["avg_loss_krw"]) if m["avg_loss_krw"] != 0 else 0.0
        print(
            f"  {ai:<16} "
            f"{m['wins']:>4} "
            f"{m['losses']:>4} "
            f"{m['flat']:>4} "
            f"{m['avg_win_krw']:>+10,.0f} "
            f"{m['avg_loss_krw']:>+10,.0f} "
            f"{rr:>7.2f}"
        )

    # ── 일별 성과 ────────────────────────────────────────────────────────
    print(f"\n  ▶ 일별 성과")
    print(sep)
    ai_col_width = 10
    hdr3 = f"  {'날짜':<12} {'요일':<5} {'완료':>4} {'주문':>4} {'체결':>4} {'포지션':>5}"
    for ai in ai_names:
        hdr3 += f"  {ai[:8]:>8}"
    hdr3 += f"  {'합계':>8}"
    print(hdr3)
    print(f"  {'-'*68}")

    prev_total = initial_total
    for i, date_str in enumerate(daily_dates):
        d        = datetime.date.fromisoformat(date_str)
        weekday  = d.strftime("%a")
        done     = "O" if daily_completed[i] else "X"
        orders_  = daily_orders[i]
        fills_   = daily_fills[i]
        pos_     = daily_positions[i]

        row = f"  {date_str:<12} {weekday:<5} {done:>4} {orders_:>4} {fills_:>4} {pos_:>5}"
        total_today = 0.0
        for ai in ai_names:
            cash_today = ai_cash_series[ai][i + 1] if (i + 1) < len(ai_cash_series[ai]) else ai_cash_series[ai][-1]
            pnl_ = ai_daily_pnl[ai][i] if i < len(ai_daily_pnl[ai]) else 0.0
            row += f"  {pnl_:>+8,.0f}"
            total_today += cash_today
        row += f"  {total_today:>8,.0f}"
        print(row)

    # ── 주별 성과 ────────────────────────────────────────────────────────
    if len(weekly) > 1 or len(daily_dates) >= 5:
        print(f"\n  ▶ 주별 성과 (현금 P&L)")
        print(sep)
        hdr_w = f"  {'주차':<12}"
        for ai in ai_names:
            hdr_w += f"  {ai[:8]:>10}"
        hdr_w += f"  {'합계':>10}"
        print(hdr_w)
        print(f"  {'-'*60}")
        for wk in sorted(weekly.keys()):
            row = f"  {wk:<12}"
            total_wk = 0.0
            for ai in ai_names:
                v = weekly[wk].get(ai, 0.0)
                row += f"  {v:>+10,.0f}"
                total_wk += v
            row += f"  {total_wk:>+10,.0f}"
            print(row)

    # ── 월별 성과 ────────────────────────────────────────────────────────
    if monthly:
        print(f"\n  ▶ 월별 성과 (현금 P&L)")
        print(sep)
        hdr_m = f"  {'월':<10}"
        for ai in ai_names:
            hdr_m += f"  {ai[:8]:>10}"
        hdr_m += f"  {'합계':>10}"
        print(hdr_m)
        print(f"  {'-'*56}")
        for mo in sorted(monthly.keys()):
            row = f"  {mo:<10}"
            total_mo = 0.0
            for ai in ai_names:
                v = monthly[mo].get(ai, 0.0)
                row += f"  {v:>+10,.0f}"
                total_mo += v
            row += f"  {total_mo:>+10,.0f}"
            print(row)

    # ── 보조 지표 ────────────────────────────────────────────────────────
    print(f"\n  ▶ 전략 개선 지표")
    print(sep)
    print(f"  총 주문 성공률   : {sum(daily_fills)/max(sum(daily_orders),1)*100:.1f}%  ({sum(daily_fills)}/{sum(daily_orders)})")
    best_ai  = max(ai_metrics.items(), key=lambda x: x[1]["return_pct"])
    worst_ai = min(ai_metrics.items(), key=lambda x: x[1]["return_pct"])
    print(f"  최고 수익 AI     : {best_ai[0]}  ({best_ai[1]['return_pct']:+.2f}%)")
    print(f"  최저 수익 AI     : {worst_ai[0]}  ({worst_ai[1]['return_pct']:+.2f}%)")
    safest_ai = min(ai_metrics.items(), key=lambda x: x[1]["mdd_pct"])
    print(f"  최소 MDD AI      : {safest_ai[0]}  (MDD {safest_ai[1]['mdd_pct']:.2f}%)")

    print(f"\n{line}\n")


def _max_consecutive(pnl_list: List[float], positive: bool) -> int:
    """연속 승/패 최대 횟수."""
    max_c = cur_c = 0
    for p in pnl_list:
        is_match = (p > 0) if positive else (p < 0)
        if is_match:
            cur_c += 1
            max_c = max(max_c, cur_c)
        else:
            cur_c = 0
    return max_c


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def _find_latest_report() -> Path:
    """data/YYYYMMDD/backtest/backtest_batch_report.json 중 가장 최신 파일 반환."""
    candidates = sorted(
        Path("data").glob("*/backtest/backtest_batch_report.json"),
        reverse=True,
    )
    if candidates:
        return candidates[0]
    # 하위호환: 루트의 레거시 파일
    legacy = Path("data/backtest_batch_report.json")
    if legacy.exists():
        return legacy
    raise FileNotFoundError("백테스트 리포트를 찾을 수 없습니다. py _batch_backtest.py 를 먼저 실행하세요.")


if __name__ == "__main__":
    report_path: Path | None = None

    # --date YYYYMMDD → data/YYYYMMDD/backtest/backtest_batch_report.json
    if "--date" in sys.argv:
        idx = sys.argv.index("--date")
        if idx + 1 < len(sys.argv):
            date_tag  = sys.argv[idx + 1].replace("-", "")
            report_path = Path("data") / date_tag / "backtest" / "backtest_batch_report.json"
    # 직접 경로 지정
    elif len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
        report_path = Path(sys.argv[1])

    try:
        if report_path is None:
            report_path = _find_latest_report()
        records = _load_batch_report(report_path)
        print(f"\n  리포트 파일: {report_path}  ({len(records)}개 날짜)")
        build_report(records)
    except FileNotFoundError as e:
        print(f"\n  오류: {e}")
        print("  사용법:")
        print("    py backtest_reporter.py                      # 최신 리포트 자동 탐색")
        print("    py backtest_reporter.py --date 20260402      # 특정 날짜 리포트")
        print("    py backtest_reporter.py data/path/report.json  # 직접 경로")
        sys.exit(1)
