"""
BacktestReportWriter — 백테스트 상세 결과 리포트 생성기.

산출물:
  data/YYYYMMDD/backtest/report_YYYYMMDD_HHMMSS.json  — 완전한 JSON 데이터
  data/YYYYMMDD/backtest/report_YYYYMMDD_HHMMSS.txt   — 사람이 읽기 좋은 텍스트

포함 데이터:
  - AI별 일별 수익률, 체결 종목, 매수/매도 가격 및 이유
  - TWAP 체결가 vs 종가 차이, 슬리피지 실제 bps
  - 거래량 캡 발동 여부 (부분 체결)
  - ATR 기반 동적 슬리피지 기록
  - 주별 수익률 집계
  - 신뢰도 개선을 위한 데이터 품질 지표
"""
from __future__ import annotations

import datetime
import json
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.utils.logger import logger


# ── CJK-aware 정렬 헬퍼 ──────────────────────────────────────────────────────
def _disp_w(s: str) -> int:
    """Unicode East Asian Width 기준 표시 너비 (한글/한자=2, ASCII=1)."""
    return sum(2 if unicodedata.east_asian_width(c) in ('W', 'F', 'A') else 1 for c in s)

def _ljust_d(s: str, w: int) -> str:
    """CJK 너비 기준 좌측 정렬 패딩."""
    return s + ' ' * max(0, w - _disp_w(s))

def _rjust_d(s: str, w: int) -> str:
    """CJK 너비 기준 우측 정렬 패딩."""
    return ' ' * max(0, w - _disp_w(s)) + s

# ── KST 타임존 ────────────────────────────────────────────────────────────────
_KST = datetime.timezone(datetime.timedelta(hours=9))


# ── 데이터 클래스 ──────────────────────────────────────────────────────────────

@dataclass
class TradeRecord:
    """단일 체결 기록."""
    ai_name:           str
    ticker:            str
    company:           str
    sector:            str
    action:            str        # "BUY" | "SELL"
    session:           str        # "MORNING" | "AFTERNOON"
    qty:               int
    requested_price:   float
    filled_price:      float
    twap_price:        float      # 0 = spot fallback
    twap_bars_used:    int
    slippage_bps:      float      # 실제 적용 슬리피지
    fill_value:        float      # qty × filled_price
    partial_fill:      bool
    original_qty:      int        # 부분체결 전 원래 수량
    success:           bool
    reject_reason:     str
    reason:            str        # AI 매수/매도 근거
    dialogue:          str        # AI 대사
    execution_time:    str        # KST HH:MM:SS
    order_id:          str
    realized_pnl_krw:  float = 0.0   # SELL 시 실현손익 KRW (0 = BUY 또는 미설정)


@dataclass
class AISessionResult:
    """AI 1개 세션 결과."""
    ai_name:          str
    session:          str
    equity:           float
    cash:             float
    total_return_pct: float
    realized_pnl:     float
    drawdown_pct:     float
    positions_count:  int
    fills_count:      int
    partial_fills:    int
    rejected_count:   int
    avg_slippage_bps: float
    trades:           List[TradeRecord] = field(default_factory=list)


@dataclass
class DayReport:
    """하루 전체 리포트."""
    backtest_date:     str
    run_timestamp:     str         # 실제 실행 KST 시각
    data_coverage:     str         # "127/133"
    global_index:      float       # MacroLoader 제공 시 실제값, 아니면 1.0
    qqq_pct:           float       # QQQ 전일 등락률
    soxx_pct:          float       # SOXX 전일 등락률
    xlk_pct:           float       # XLK 전일 등락률
    vix_level:         float
    vix_trend:         str
    total_orders:      int
    total_fills:       int
    total_partial:     int
    fill_rate_pct:     float
    sessions:             List[AISessionResult] = field(default_factory=list)
    daily_ranking:        List[Dict[str, Any]] = field(default_factory=list)
    daily_ranking_today:  List[Dict[str, Any]] = field(default_factory=list)
    issues:               List[str] = field(default_factory=list)


# ── 메인 작성기 ────────────────────────────────────────────────────────────────

class BacktestReportWriter:
    """
    Pipeline.run_trading_day() 결과를 받아 상세 리포트를 작성한다.

    사용:
        from src.engine.backtest_report_writer import BacktestReportWriter
        writer = BacktestReportWriter()
        writer.write(session_results, portfolios, global_ctx, market_data)
    """

    def write(
        self,
        session_results,          # List[SessionResult] from pipeline.run_trading_day()
        portfolios:     Dict,     # {ai_name: PortfolioEngine}
        global_ctx=None,          # GlobalMarketContext (optional)
        market_data:    Dict = None,
        backtest_date:  Optional[datetime.date] = None,
    ) -> Path:
        """
        리포트를 JSON + TXT 파일로 저장한다.

        Returns:
            JSON 파일 경로
        """
        from src.utils.output_dir import DailyOutputDir

        now_kst    = datetime.datetime.now(_KST)
        ts_str     = now_kst.strftime("%Y%m%d_%H%M%S")
        bt_date    = backtest_date or datetime.date.today()
        out_dir    = DailyOutputDir.get("backtest")

        # ── 매크로 컨텍스트 추출 ─────────────────────────────────────────────
        global_index = 1.0
        qqq_pct = soxx_pct = xlk_pct = vix_level = 0.0
        vix_trend = "unknown"
        if global_ctx is not None:
            global_index = getattr(global_ctx, "global_index", 1.0)

        # snapshot_store에서 ETF 데이터 읽기 시도
        try:
            from src.data import snapshot_store as _ss
            us_snap = _ss.load_us_sentiment(bt_date.isoformat())
            if us_snap:
                qqq_pct   = us_snap.get("qqq_change_pct",  0.0)
                soxx_pct  = us_snap.get("soxx_change_pct", 0.0)
                xlk_pct   = us_snap.get("xlk_change_pct",  0.0)
                vix_level = us_snap.get("vix", 0.0)
                vix_trend = us_snap.get("_macro_vix_trend", "unknown")
        except Exception:
            pass

        # ── 데이터 커버리지 계산 ─────────────────────────────────────────────
        data_loaded = len(market_data) if market_data else 0
        data_total  = 133   # 정적 유니버스 크기
        data_coverage = f"{data_loaded}/{data_total}"

        # ── 세션별 결과 구성 ─────────────────────────────────────────────────
        sessions_list: List[AISessionResult] = []
        all_fills_count = 0
        all_orders_count = 0
        all_partial_count = 0
        issues: List[str] = []

        for sr in session_results:
            session     = sr.session
            fill_recs   = sr.fill_records
            port_snaps  = sr.portfolio_snapshots

            all_orders_count += len(fill_recs)
            all_fills_count  += sum(1 for f in fill_recs if f.success)
            all_partial_count += sum(1 for f in fill_recs if f.partial_fill)

            # 체결 시각 기본값: session 기준 (개별 fill에서 sim_kst_time 오버라이드 가능)
            if session == "MORNING":
                _session_default_time = "09:30:00"
            else:
                _session_default_time = "14:00:00"

            for ai_name, snap in port_snaps.items():
                trades = []
                ai_fills = [f for f in fill_recs if f.ai_name == ai_name]

                for f in ai_fills:
                    # sim_kst_time이 있으면 그 시각, 없으면 session 기본값
                    _sim_t = getattr(f, "sim_kst_time", "")
                    exec_time = (_sim_t + ":00" if _sim_t and len(_sim_t) == 5
                                 else _sim_t if _sim_t
                                 else _session_default_time)
                    trades.append(TradeRecord(
                        ai_name         = f.ai_name,
                        ticker          = f.ticker,
                        company         = getattr(f, "company", f.ticker),
                        sector          = _get_sector(f.ticker),
                        action          = f.action,
                        session         = session,
                        qty             = f.qty,
                        requested_price = round(f.requested_price, 0),
                        filled_price    = round(f.filled_price, 2),
                        twap_price      = round(f.twap_price, 2),
                        twap_bars_used  = f.twap_bars_used,
                        slippage_bps    = round(f.slippage_bps, 1),
                        fill_value      = round(f.fill_value, 0),
                        partial_fill    = f.partial_fill,
                        original_qty    = f.original_qty if f.original_qty > 0 else f.qty,
                        success         = f.success,
                        reject_reason   = f.reject_reason,
                        reason          = getattr(f, "reason", ""),
                        dialogue        = getattr(f, "dialogue", ""),
                        execution_time    = exec_time,
                        order_id          = f.order_id[:8],
                        realized_pnl_krw  = getattr(f, "realized_pnl_krw", 0.0),
                    ))
                    if f.partial_fill:
                        issues.append(
                            f"[거래량캡] {ai_name} {f.ticker} "
                            f"원래{f.original_qty}주→체결{f.qty}주"
                        )

                equity   = snap.get("total_equity", snap.get("equity", snap.get("total_value", 0.0)))
                cash     = snap.get("cash", 0.0)
                init_cap = float(snap.get("initial_capital", 100_000.0) or 100_000.0)
                ret_pct  = (equity / init_cap - 1.0) * 100.0 if init_cap > 0 else 0.0

                slips = [t.slippage_bps for t in trades if t.success]
                avg_slip = sum(slips) / len(slips) if slips else 0.0

                sessions_list.append(AISessionResult(
                    ai_name          = ai_name,
                    session          = session,
                    equity           = round(equity, 0),
                    cash             = round(cash, 0),
                    total_return_pct = round(ret_pct, 4),
                    realized_pnl     = round(
                        (snap.get("pnl") or {}).get("realized_pnl", 0.0)
                        if isinstance(snap.get("pnl"), dict)
                        else snap.get("pnl", snap.get("realized_pnl", 0.0)), 0
                    ),
                    drawdown_pct     = round(
                        (snap.get("pnl") or {}).get("drawdown_pct", 0.0)
                        if isinstance(snap.get("pnl"), dict)
                        else snap.get("drawdown", 0.0), 4
                    ),
                    positions_count  = len(snap.get("positions", {})),
                    fills_count      = sum(1 for t in trades if t.success),
                    partial_fills    = sum(1 for t in trades if t.partial_fill),
                    rejected_count   = sum(1 for t in trades if not t.success),
                    avg_slippage_bps = round(avg_slip, 1),
                    trades           = trades,
                ))

        # ── 일별 순위 테이블 ─────────────────────────────────────────────────
        ai_equity: Dict[str, float] = {}
        ai_ret:    Dict[str, float] = {}
        for sr_item in sessions_list:
            # 마지막 세션(AFTERNOON)의 값을 최종 성과로 사용
            if sr_item.session == "AFTERNOON" or sr_item.ai_name not in ai_equity:
                ai_equity[sr_item.ai_name] = sr_item.equity
                ai_ret[sr_item.ai_name]    = sr_item.total_return_pct

        # portfolios에서 최종 AFTERNOON 이후 값 직접 취득 (더 정확)
        for ai_name, port in portfolios.items():
            try:
                snap = port.get_portfolio_snapshot()
                ai_equity[ai_name] = round(
                    snap.get("total_equity", snap.get("equity", snap.get("total_value", 0))), 0
                )
                init_c = float(snap.get("initial_capital", 100_000.0) or 100_000.0)
                ai_ret[ai_name]    = round((ai_equity[ai_name] / init_c - 1.0) * 100, 4) if init_c > 0 else 0.0
            except Exception:
                pass

        ranking = sorted(ai_equity.items(), key=lambda x: x[1], reverse=True)
        daily_ranking = [
            {
                "rank":       i + 1,
                "ai_name":    ai,
                "equity":     ai_equity[ai],
                "return_pct": ai_ret.get(ai, 0.0),
            }
            for i, (ai, _) in enumerate(ranking)
        ]

        # ── 일별 실현손익 (오늘 SELL 체결 기준) ─────────────────────────────
        _day_pnl:      Dict[str, float] = {ai: 0.0 for ai in ai_equity}
        _day_trades:   Dict[str, int]   = {ai: 0   for ai in ai_equity}
        _day_sell_cnt: Dict[str, int]   = {ai: 0   for ai in ai_equity}
        _day_sell_win: Dict[str, int]   = {ai: 0   for ai in ai_equity}
        for _sr in sessions_list:
            _ai = _sr.ai_name
            for _t in _sr.trades:
                if _t.success:
                    _day_trades[_ai] = _day_trades.get(_ai, 0) + 1
                    if _t.action == "SELL":
                        _day_pnl[_ai]      = _day_pnl.get(_ai, 0.0) + _t.realized_pnl_krw
                        _day_sell_cnt[_ai] = _day_sell_cnt.get(_ai, 0) + 1
                        if _t.realized_pnl_krw > 0:
                            _day_sell_win[_ai] = _day_sell_win.get(_ai, 0) + 1

        _today_sorted = sorted(ai_equity.keys(), key=lambda a: _day_pnl.get(a, 0.0), reverse=True)
        daily_ranking_today = [
            {
                "rank":         i + 1,
                "ai_name":      ai,
                "realized_pnl": round(_day_pnl.get(ai, 0.0), 0),
                "trade_count":  _day_trades.get(ai, 0),
                "sell_count":   _day_sell_cnt.get(ai, 0),
                "sell_win":     _day_sell_win.get(ai, 0),
            }
            for i, ai in enumerate(_today_sorted)
        ]

        fill_rate = (all_fills_count / all_orders_count * 100) if all_orders_count > 0 else 0.0

        # ── DayReport 조립 ───────────────────────────────────────────────────
        day_report = DayReport(
            backtest_date        = bt_date.isoformat(),
            run_timestamp        = now_kst.isoformat(),
            data_coverage        = data_coverage,
            global_index         = round(global_index, 4),
            qqq_pct              = round(qqq_pct, 4),
            soxx_pct             = round(soxx_pct, 4),
            xlk_pct              = round(xlk_pct, 4),
            vix_level            = round(vix_level, 2),
            vix_trend            = vix_trend,
            total_orders         = all_orders_count,
            total_fills          = all_fills_count,
            total_partial        = all_partial_count,
            fill_rate_pct        = round(fill_rate, 1),
            sessions             = sessions_list,
            daily_ranking        = daily_ranking,
            daily_ranking_today  = daily_ranking_today,
            issues               = issues,
        )

        # ── JSON 저장 ────────────────────────────────────────────────────────
        json_path = out_dir / f"report_{bt_date.isoformat()}.json"
        txt_path  = out_dir / f"report_{bt_date.isoformat()}.txt"

        def _default_serial(obj):
            if isinstance(obj, (datetime.date, datetime.datetime)):
                return obj.isoformat()
            raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(
                _report_to_dict(day_report),
                fh,
                ensure_ascii=False,
                indent=2,
                default=_default_serial,
            )

        # ── TXT 저장 ────────────────────────────────────────────────────────
        txt_content = _render_text_report(day_report)
        txt_path.write_text(txt_content, encoding="utf-8")

        logger.info(
            f"[BacktestReportWriter] 리포트 저장 완료 → "
            f"{json_path.name} | {txt_path.name}"
        )
        return json_path


# ── 내부 헬퍼 ──────────────────────────────────────────────────────────────────

def _get_sector(ticker: str) -> str:
    try:
        from src.config import settings
        sector = settings.KR_SECTOR_MAP.get(ticker)
        if sector:
            return sector
        # UNIVERSE 역맵 fallback (pipeline._UNIVERSE_SECTOR_MAP과 동일 로직)
        from src.data.loaders.korea_universe import UNIVERSE
        for sec, tickers in UNIVERSE.items():
            if ticker in tickers:
                return sec
        return "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def _report_to_dict(report: DayReport) -> dict:
    """DayReport → dict (JSON 직렬화 가능)."""
    d = {
        "backtest_date":  report.backtest_date,
        "run_timestamp":  report.run_timestamp,
        "data_coverage":  report.data_coverage,
        "macro": {
            "global_index": report.global_index,
            "qqq_pct":      report.qqq_pct,
            "soxx_pct":     report.soxx_pct,
            "xlk_pct":      report.xlk_pct,
            "vix_level":    report.vix_level,
            "vix_trend":    report.vix_trend,
        },
        "summary": {
            "total_orders":  report.total_orders,
            "total_fills":   report.total_fills,
            "total_partial": report.total_partial,
            "fill_rate_pct": report.fill_rate_pct,
        },
        "daily_ranking":       report.daily_ranking,
        "daily_ranking_today": report.daily_ranking_today,
        "issues":              report.issues,
        "sessions":      [],
    }
    for s in report.sessions:
        sd = {
            "ai_name":          s.ai_name,
            "session":          s.session,
            "equity":           s.equity,
            "cash":             s.cash,
            "total_return_pct": s.total_return_pct,
            "realized_pnl":     s.realized_pnl,
            "drawdown_pct":     s.drawdown_pct,
            "positions_count":  s.positions_count,
            "fills_count":      s.fills_count,
            "partial_fills":    s.partial_fills,
            "rejected_count":   s.rejected_count,
            "avg_slippage_bps": s.avg_slippage_bps,
            "trades":           [asdict(t) for t in s.trades],
        }
        d["sessions"].append(sd)
    return d


def _humanize_reason(reason: str, pnl_krw: float = 0.0) -> str:
    """구조화된 reason 문자열을 가독성 있는 한국어 문장으로 변환."""
    if not reason or "|" not in reason:
        return reason
    parts: dict = {}
    for kv in reason.split("|"):
        if ":" in kv:
            k, _, v = kv.partition(":")
            parts[k.strip()] = v.strip()
    trigger = parts.get("Trigger", "")
    sector  = parts.get("Sector", parts.get("Sector_KR", ""))
    company = parts.get("KR", parts.get("Company", ""))
    hype    = parts.get("Hype", "")
    detail  = parts.get("Detail", "")
    tp      = parts.get("TP", "")
    sl      = parts.get("SL", "")
    gidx    = parts.get("global_idx", parts.get("Detail", ""))
    stance  = parts.get("Stance", "")
    _MAP = {
        "BEAR_MARKET_BLOCK":      f"하락장 추세 부재로 진입 차단 (global_idx {gidx})",
        "WEAK_BEAR_BLOCK":        f"약한 하락장, 점수 감쇄 후 진입 기준 미달 (global_idx {gidx})",
        "US_MARKET_COUPLING":     f"미국 시장 급등 커플링 — {sector} 강세, {company} FOMO 매수 (하이프 {hype})",
        "US_SECTOR_SURGE":        f"미국 {sector} 섹터 급등 — {company} 상승 편승 (하이프 {hype})",
        "US_SECTOR_WARM":         f"미국 {sector} 섹터 온기 — {company} 완만한 상승 기대 (하이프 {hype})",
        "US_MARKET_CRASH":        f"미국 시장 급락 공황 — {company} 패닉 회피 (하이프 {hype})",
        "US_SECTOR_COOL":         f"미국 {sector} 섹터 냉각 — {company} 매수 회피 (하이프 {hype})",
        "US_SECTOR_NEUTRAL":      f"미국 {sector} 섹터 중립 — {company} 관망",
        "EXTREME_PANIC_INVERSE":  f"극단적 공황 — 인버스 ETF 헤지 진입 ({company})",
        "PERFECT_ALIGNMENT":      f"MA 3단 정배열 + MACD 강세 — {company} 추세 진입",
        "MA10_BREAKDOWN":         f"MA10 이탈 하락 — {company} 진입 신호",
        "BOLLINGER_REBOUND":      f"볼린저 하단 반등 포착 — {company} 평균회귀 진입",
        "VOLUME_BREAKOUT":        f"거래량 폭발 + 가격 돌파 — {company} 모멘텀 진입",
        "TAKE_PROFIT":            f"목표가({tp}) 도달 — {company} 익절 청산",
        "STOP_LOSS":              f"손절가({sl}) 이탈 — {company} 손절 ({detail[:40] if detail else ''})",
        "HARD_SL":                f"하드 손절({sl}) 발동 — {company} 즉시 청산",
        "EOD_CLOSE":              f"장 종료 조건 — {company} 당일 청산 (목표가 미도달)",
        "TIME_CUT":               f"보유 시간 초과 — {company} {'시간 익절' if pnl_krw > 0 else '시간 손절'}",
        "TRAILING_STOP":          f"트레일링 스탑 발동 — {company} 고점 대비 하락 청산",
        "MANDATORY_CLOSE":        f"당일청산 의무 (EOD 강제) — {company}",
        "INVERSE_ETF_EOD":        f"인버스 ETF 오버나이트 보유 금지 — {company} 당일 청산",
        "VWAP":                   detail[:80] if detail else reason[:80],
    }
    for key, sentence in _MAP.items():
        if key in trigger:
            return sentence.strip()
    return detail[:80] if detail else reason[:80]


def _render_text_report(r: DayReport) -> str:
    """DayReport → 읽기 좋은 텍스트 문자열."""
    lines = []
    sep   = "=" * 72

    lines += [
        sep,
        f"  AI 헤지펀드 백테스트 상세 리포트",
        f"  백테스트 날짜: {r.backtest_date}   실행시각: {r.run_timestamp}",
        sep,
        "",
        f"  [데이터 품질]",
        f"  종목 로드: {r.data_coverage}",
        f"  미국 매크로 (T-1 기준)",
        f"    QQQ  {r.qqq_pct:+.2f}%   SOXX {r.soxx_pct:+.2f}%   XLK {r.xlk_pct:+.2f}%",
        f"    VIX  {r.vix_level:.1f} ({r.vix_trend})   Global Index {r.global_index:.3f}",
        "",
        f"  [일별 체결 요약]",
        f"  총 주문: {r.total_orders}   체결: {r.total_fills}   "
        f"부분체결: {r.total_partial}   체결률: {r.fill_rate_pct:.1f}%",
        "",
        f"  [일별 성과 순위]  당일 SELL 체결 기준 실현손익",
        "",
        f"  {'Rank':<4}  {'AI':<14}  {'PnL (KRW)':>9}  {'Trades':>6}  {'Win Rate':>12}",
        f"  {'-'*53}",
    ]
    for row in r.daily_ranking_today:
        _rk      = row["rank"]
        medal    = {1: "🥇", 2: "🥈", 3: "🥉"}.get(_rk, f"#{_rk}")
        pnl      = row["realized_pnl"]
        sc       = row["sell_count"]
        sw       = row["sell_win"]
        tc       = row["trade_count"]
        pnl_str  = f"{pnl:+,.0f}" if tc > 0 else "—"
        if sc > 0:
            _wpct   = int(round(sw / sc * 100))
            win_str = f"{sw}/{sc} ({_wpct}%)"
        else:
            win_str = "—"
        lines.append(
            f"  {_ljust_d(medal, 4)}  {row['ai_name']:<14}  {pnl_str:>9}  {tc:>6}  {win_str:>12}"
        )

    lines += [
        "",
        f"  [누적 성과 순위]  초기 자본 대비 현재 자산",
        "",
        f"  {'Rank':<4}  {'AI':<14}  {'Initial':>11}  {'Final':>11}  {'P&L (KRW)':>12}  {'Return':>9}",
        f"  {'-'*71}",
    ]
    for row in r.daily_ranking:
        _rk      = row["rank"]
        medal    = {1: "🥇", 2: "🥈", 3: "🥉"}.get(_rk, f"#{_rk}")
        eq       = row["equity"]
        ret      = row["return_pct"]
        _denom   = 1.0 + ret / 100.0
        pnl_krw  = eq - eq / _denom if _denom != 0 else 0.0
        init_eq  = eq / _denom      if _denom != 0 else eq
        lines.append(
            f"  {_ljust_d(medal, 4)}  {row['ai_name']:<14}  {init_eq:>11,.0f}  {eq:>11,.0f}  {pnl_krw:>+12,.0f}  {ret:>+8.2f}%"
        )

    lines += ["", sep, "  [AI별 세션 상세]", sep]

    # AI 순서 정렬 (ranking 순)
    ai_order    = [row["ai_name"] for row in r.daily_ranking]
    _ai_cum_ret = {row["ai_name"]: row["return_pct"] for row in r.daily_ranking}

    for ai_name in ai_order:
        ai_sessions = sorted(
            [s for s in r.sessions if s.ai_name == ai_name],
            key=lambda x: 0 if x.session == "MORNING" else 1,
        )
        if not ai_sessions:
            continue

        _cum = _ai_cum_ret.get(ai_name, 0.0)
        lines += [
            "",
            f"  ▶ {ai_name}   [ 누적 {_cum:+.2f}% ]",
            f"  {'-'*70}",
        ]

        # 세션별 실제 시작→종료 추적 (첫 세션은 초기자본, 이후는 직전 세션 종료 자산)
        _prev_eq = None
        for s in ai_sessions:
            if _prev_eq is None:
                _s_denom = 1.0 + s.total_return_pct / 100.0
                _s_start = s.equity / _s_denom if _s_denom != 0 else s.equity
            else:
                _s_start = _prev_eq
            _s_end   = s.equity
            _s_delta = (_s_end / _s_start - 1.0) * 100.0 if _s_start > 0 else 0.0
            _prev_eq = _s_end

            lines += [
                "",
                f"    {s.session:<10} {_s_start:>11,.0f} → {_s_end:>11,.0f}  "
                f"({_s_delta:+.2f}%, MDD {s.drawdown_pct:.2f}%)",
                f"               체결 {s.fills_count}건  부분 {s.partial_fills}건  "
                f"거부 {s.rejected_count}건  평균슬립 {s.avg_slippage_bps:.1f}bps",
            ]

            if s.trades:
                lines.append("")
                lines.append(
                    f"    "
                    f"{'Time':<10}  {'Stock':<34}  {'Action':<6}  "
                    f"{'Qty':>7}  {'Price':>12}  {'Slip':>11}  "
                    f"{'Amount':>14}  {'PnL':>13}"
                )
                lines.append(f"    {'-'*121}")
                for t in s.trades:
                    partial_tag = " [부분]" if t.partial_fill else ""
                    _cname      = t.company if t.company and t.company != t.ticker else t.ticker
                    _ctag       = f"{_cname}({t.ticker})"
                    _slip_str   = f"{t.slippage_bps:.1f}bps"
                    _pnl_str    = (f"{t.realized_pnl_krw:+,.0f}"
                                   if t.action == "SELL" and t.realized_pnl_krw != 0
                                   else "—")
                    lines.append(
                        f"    "
                        f"{t.execution_time:<10}  {_ljust_d(_ctag, 34)}  {t.action:<6}  "
                        f"{t.qty:>7}  {t.filled_price:>12,.2f}  {_slip_str:>11}  "
                        f"{t.fill_value:>14,.0f}  {_pnl_str:>13}{partial_tag}"
                    )
                    if t.reason:
                        lines.append(f"      └ {_humanize_reason(t.reason, t.realized_pnl_krw)}")
                    if t.dialogue:
                        lines.append(f"      └ AI: {t.dialogue[:80]}")

    if r.issues:
        lines += ["", sep, "  [주의사항 / 이슈]"]
        for issue in r.issues:
            lines.append(f"  ⚠ {issue}")

    lines += ["", sep]
    return "\n".join(lines) + "\n"


# ── 주별/월별 종합 리포트 작성기 ───────────────────────────────────────────────

class BacktestSummaryWriter:
    """
    일별 report_*.json 파일들을 집계하여 주별/월별 종합 리포트를 생성한다.

    사용:
        from src.engine.backtest_report_writer import BacktestSummaryWriter
        writer = BacktestSummaryWriter()
        writer.write_summaries(out_dir)   # out_dir = data/YYYYMMDD/backtest/
    """

    def write_summaries(
        self,
        out_dir: Path,
        daily_dir: Optional[Path] = None,
    ) -> List[Path]:
        """
        daily_dir (없으면 out_dir/daily_reports → out_dir 순 탐색)의
        report_*.json 파일을 수집 → 주별/월별 요약을 out_dir에 생성.

        Returns:
            생성된 파일 경로 목록 (JSON + TXT 쌍)
        """
        # daily_reports 하위 폴더 우선 탐색 (batch_backtest 이동 구조 대응)
        if daily_dir is None:
            candidate = out_dir / "daily_reports"
            daily_dir = candidate if candidate.is_dir() else out_dir
        daily = self._load_daily_reports(daily_dir)
        if not daily:
            logger.warning("[SummaryWriter] 집계할 일별 리포트 없음")
            return []

        created: List[Path] = []

        for label, reports in self._group_by_week(daily).items():
            created.extend(self._write_period(out_dir, "weekly",  label, reports))

        for label, reports in self._group_by_month(daily).items():
            created.extend(self._write_period(out_dir, "monthly", label, reports))

        logger.info(f"[SummaryWriter] 종합 리포트 {len(created)}개 파일 생성 완료")
        return created

    # ── 내부 ──────────────────────────────────────────────────────────────────

    @staticmethod
    def _load_daily_reports(out_dir: Path) -> List[dict]:
        """
        out_dir의 report_*.json 파일 로드.
        같은 backtest_date가 여러 번 실행된 경우 run_timestamp 기준 최신 1개만 사용.
        """
        # {backtest_date: (run_timestamp, data)}
        latest: Dict[str, tuple] = {}
        for f in sorted(out_dir.glob("report_*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                bt_date = data.get("backtest_date", "")
                ts      = data.get("run_timestamp", "")
                if not bt_date:
                    continue
                prev_ts, _ = latest.get(bt_date, ("", None))
                if ts >= prev_ts:            # 더 최근 실행이면 덮어쓰기
                    latest[bt_date] = (ts, data)
            except Exception as exc:
                logger.debug(f"[SummaryWriter] {f.name} 로드 실패: {exc}")
        return sorted(
            (data for _, data in latest.values()),
            key=lambda r: r["backtest_date"],
        )

    @staticmethod
    def _group_by_week(reports: List[dict]) -> Dict[str, List[dict]]:
        from collections import defaultdict
        groups: Dict[str, List[dict]] = defaultdict(list)
        for r in reports:
            dt = datetime.date.fromisoformat(r["backtest_date"])
            yr, wk, _ = dt.isocalendar()
            groups[f"{yr}-W{wk:02d}"].append(r)
        return dict(sorted(groups.items()))

    @staticmethod
    def _group_by_month(reports: List[dict]) -> Dict[str, List[dict]]:
        from collections import defaultdict
        groups: Dict[str, List[dict]] = defaultdict(list)
        for r in reports:
            dt = datetime.date.fromisoformat(r["backtest_date"])
            groups[dt.strftime("%Y-%m")].append(r)
        return dict(sorted(groups.items()))

    def _write_period(
        self,
        out_dir:     Path,
        period_type: str,
        label:       str,
        reports:     List[dict],
    ) -> List[Path]:
        """주별/월별 요약 JSON + TXT 저장. 파일이 이미 있으면 덮어쓴다."""
        summary = self._build_summary(period_type, label, reports)

        prefix   = (f"weekly_{label.replace('-', '_')}"
                    if period_type == "weekly"
                    else f"monthly_{label.replace('-', '_')}")
        json_path = out_dir / f"{prefix}.json"
        txt_path  = out_dir / f"{prefix}.txt"

        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
        txt_path.write_text(self._render_text(summary), encoding="utf-8")

        logger.info(
            f"[SummaryWriter] {period_type} '{label}' "
            f"({len(reports)}일) → {json_path.name}"
        )
        return [json_path, txt_path]

    # ── 집계 계산 ─────────────────────────────────────────────────────────────

    @staticmethod
    def _build_summary(
        period_type: str,
        label:       str,
        reports:     List[dict],
    ) -> dict:
        """
        일별 리포트 목록 → 주별/월별 집계 dict.

        각 날짜는 독립 자본(100k KRW)에서 시작하므로
        누적 수익률 = 일별 수익률 단순 합산 (기간 내 총 알파).
        """
        # ── AI별 일별 데이터 수집 ──────────────────────────────────────────────
        ai_days: Dict[str, List[dict]] = {}

        for r in reports:
            date_str = r["backtest_date"]

            # daily_ranking → return_pct / equity
            rank_map = {row["ai_name"]: row for row in r.get("daily_ranking", [])}

            # sessions → drawdown, fills, slippage (MORNING + AFTERNOON 합산)
            sess_data: Dict[str, dict] = {}
            for s in r.get("sessions", []):
                ai = s["ai_name"]
                if ai not in sess_data:
                    sess_data[ai] = {
                        "drawdown":      0.0,
                        "fills":         0,
                        "partial":       0,
                        "slips":         [],
                        "realized_pnl":  0.0,
                    }
                # AFTERNOON의 drawdown / realized_pnl이 최종값 (누적값이므로 덮어씌움)
                if s["session"] == "AFTERNOON":
                    sess_data[ai]["drawdown"]     = s.get("drawdown_pct", 0.0)
                    sess_data[ai]["realized_pnl"] = s.get("realized_pnl", 0.0)
                sess_data[ai]["fills"]        += s.get("fills_count",   0)
                sess_data[ai]["partial"]       += s.get("partial_fills", 0)
                avg_s = s.get("avg_slippage_bps", 0.0)
                if avg_s > 0:
                    sess_data[ai]["slips"].append(avg_s)

            for ai, row in rank_map.items():
                if ai not in ai_days:
                    ai_days[ai] = []
                sd = sess_data.get(ai, {})
                slips = sd.get("slips", [])
                _eq  = row["equity"]
                _ret = row["return_pct"]
                _den = 1.0 + _ret / 100.0
                _pnl = _eq - _eq / _den if _den != 0 else 0.0
                ai_days[ai].append({
                    "date":             date_str,
                    "return_pct":       _ret,
                    "pnl_krw":          round(_pnl, 0),
                    "equity":           _eq,
                    "drawdown":         sd.get("drawdown", 0.0),
                    "fills":            sd.get("fills",    0),
                    "partial":          sd.get("partial",  0),
                    "avg_slip":         sum(slips) / len(slips) if slips else 0.0,
                    "realized_pnl_krw": round(sd.get("realized_pnl", 0.0), 0),
                })

        # ── AI 통계 계산 ─────────────────────────────────────────────────────
        ai_stats: Dict[str, dict] = {}
        for ai, days in ai_days.items():
            rets  = [d["return_pct"] for d in days]
            draws = [d["drawdown"]   for d in days]
            slips = [d["avg_slip"]   for d in days if d["avg_slip"] > 0]

            best_i  = rets.index(max(rets))
            worst_i = rets.index(min(rets))
            # 승/패 기준: 당일 실현손익(일별 증분 = AFTERNOON누적[i] - AFTERNOON누적[i-1]) > 0이면 승
            # realized_pnl_krw는 포트폴리오 시작 이래 누적값이므로 delta 계산 필요
            # delta=0인 날(거래 없음 또는 미실현만 보유)은 승/패 어느 쪽도 아님
            _daily_deltas = [
                d.get("realized_pnl_krw", 0.0)
                - (days[i - 1].get("realized_pnl_krw", 0.0) if i > 0 else 0.0)
                for i, d in enumerate(days)
            ]
            win_n  = sum(1 for x in _daily_deltas if x > 0)
            loss_n = sum(1 for x in _daily_deltas if x < 0)

            # total_return_pct: 마지막 날의 누적수익률 = 기간 총수익률
            # avg_daily_return: 총수익률 / 거래일수 = 일평균 수익률
            # total_pnl_krw: 마지막 날의 누적손익 KRW (= 최종자산 - 초기자본)
            total_return_pct = rets[-1] if rets else 0.0
            total_pnl_krw    = days[-1]["pnl_krw"] if days else 0.0
            final_equity     = days[-1]["equity"] if days else 0.0
            _first_denom     = 1.0 + (rets[0] / 100.0) if rets else 1.0
            init_cap_est     = days[0]["equity"] / _first_denom if days and _first_denom != 0 else 1_000_000.0
            ai_stats[ai] = {
                "ai_name":          ai,
                "trading_days":     len(days),
                "total_return_pct": round(total_return_pct, 4),
                "total_pnl_krw":    round(total_pnl_krw, 0),
                "avg_daily_return": round(total_return_pct / len(rets) if rets else 0.0, 4),
                "final_equity":     round(final_equity, 0),
                "initial_capital":  round(init_cap_est, 0),
                "win_days":         win_n,
                "loss_days":        loss_n,
                "win_rate_pct":     round(win_n / (win_n + loss_n) * 100 if (win_n + loss_n) > 0 else 0.0, 1),
                "max_drawdown":     round(max(draws) if draws else 0.0, 4),
                "total_fills":      sum(d["fills"]   for d in days),
                "total_partial":    sum(d["partial"] for d in days),
                "avg_slippage_bps": round(sum(slips) / len(slips) if slips else 0.0, 1),
                "best_day":         days[best_i]["date"],
                "best_day_return":  round(max(rets), 4),
                "worst_day":        days[worst_i]["date"],
                "worst_day_return": round(min(rets), 4),
                "daily_returns":    [{"date": d["date"], "return_pct": d["return_pct"],
                                      "pnl_krw": d["pnl_krw"]}
                                     for d in days],
            }

        # ── 기간 평균 매크로 ─────────────────────────────────────────────────
        macro_list = [r.get("macro", {}) for r in reports]
        macro_avg: Dict[str, float] = {}
        for key in ("global_index", "qqq_pct", "soxx_pct", "xlk_pct", "vix_level"):
            vals = [m[key] for m in macro_list if key in m and m[key] is not None]
            macro_avg[key] = round(sum(vals) / len(vals) if vals else 0.0, 4)

        # 전체 체결/거부 집계
        total_orders  = sum(r.get("summary", {}).get("total_orders",  0) for r in reports)
        total_fills   = sum(r.get("summary", {}).get("total_fills",   0) for r in reports)
        total_partial = sum(r.get("summary", {}).get("total_partial", 0) for r in reports)
        fill_rate     = round(total_fills / total_orders * 100 if total_orders else 0.0, 1)

        dates = sorted(r["backtest_date"] for r in reports)
        return {
            "period_type":    period_type,
            "period_label":   label,
            "start_date":     dates[0]  if dates else "",
            "end_date":       dates[-1] if dates else "",
            "trading_days":   len(reports),
            "total_orders":   total_orders,
            "total_fills":    total_fills,
            "total_partial":  total_partial,
            "fill_rate_pct":  fill_rate,
            "macro_avg":      macro_avg,
            "ai_stats":       ai_stats,
            "daily_detail":   [
                {
                    "date":    r["backtest_date"],
                    "ranking": r.get("daily_ranking", []),
                    "macro":   r.get("macro", {}),
                }
                for r in reports
            ],
        }

    # ── 텍스트 렌더링 ─────────────────────────────────────────────────────────

    @staticmethod
    def _render_text(s: dict) -> str:
        lines: List[str] = []
        sep   = "=" * 72
        kind  = "주별" if s["period_type"] == "weekly" else "월별"

        lines += [
            sep,
            f"  AI 헤지펀드 백테스트 {kind} 종합 리포트  ({s['period_label']})",
            f"  기간: {s['start_date']} ~ {s['end_date']}   "
            f"거래일수: {s['trading_days']}일",
            sep,
            "",
            f"  [기간 평균 매크로]",
            (f"  QQQ {s['macro_avg'].get('qqq_pct',0.0):+.2f}%   "
             f"SOXX {s['macro_avg'].get('soxx_pct',0.0):+.2f}%   "
             f"XLK {s['macro_avg'].get('xlk_pct',0.0):+.2f}%"),
            (f"  VIX 평균 {s['macro_avg'].get('vix_level',0.0):.1f}   "
             f"Global Index 평균 {s['macro_avg'].get('global_index',0.0):.3f}"),
            (f"  총 주문: {s['total_orders']}   체결: {s['total_fills']}   "
             f"부분: {s['total_partial']}   체결률: {s['fill_rate_pct']:.1f}%"),
            "",
        ]

        # ── AI 성과 테이블 (수익률 내림차순) ─────────────────────────────────
        ai_sorted = sorted(
            s["ai_stats"].values(),
            key=lambda x: x["total_return_pct"],
            reverse=True,
        )
        medals = {0: "🥇", 1: "🥈", 2: "🥉"}

        lines += [
            f"  [AI 종합 성과]",
            (f"  {'순위':<4} {'AI':<16} {'초기자본':>11} {'최종평가액':>11} "
             f"{'기간손익(KRW)':>14} {'기간수익률':>10} {'일평균':>8} "
             f"{'승/패':>6} {'승률':>6} {'최대DD':>8} "
             f"{'체결':>5} {'부분':>5} {'슬리피지':>8}"),
            f"  {'-' * 112}",
        ]
        for i, stat in enumerate(ai_sorted):
            medal = medals.get(i, f"#{i+1}")
            lines.append(
                f"  {medal:<4} {stat['ai_name']:<16} "
                f"{stat.get('initial_capital', 0.0):>11,.0f} "
                f"{stat.get('final_equity', 0.0):>11,.0f} "
                f"{stat.get('total_pnl_krw', 0.0):>+14,.0f}  "
                f"{stat['total_return_pct']:>+9.2f}%  "
                f"{stat['avg_daily_return']:>+7.4f}%  "
                f"{stat['win_days']}승{stat['loss_days']}패  "
                f"{stat['win_rate_pct']:>5.1f}%  "
                f"{stat['max_drawdown']:>7.4f}%  "
                f"{stat['total_fills']:>4}건  "
                f"{stat['total_partial']:>4}건  "
                f"{stat['avg_slippage_bps']:>6.1f}bps"
            )

        lines += [""]

        # ── 최고/최악 거래일 ─────────────────────────────────────────────────
        lines += [f"  [AI별 최고/최악 거래일]"]
        for stat in ai_sorted:
            lines.append(
                f"  {stat['ai_name']:<16} "
                f"최고: {stat['best_day']} ({stat['best_day_return']:>+7.4f}%)   "
                f"최악: {stat['worst_day']} ({stat['worst_day_return']:>+7.4f}%)"
            )

        lines += [""]

        # ── 일별 수익률 추이 테이블 ──────────────────────────────────────────
        # 헤더: 날짜 + AI 이름들 (ranking 순)
        first_day = s["daily_detail"][0] if s["daily_detail"] else None
        if first_day:
            ai_order = [row["ai_name"] for row in first_day["ranking"]]
            # 헤더: AI마다 "수익률/손익(KRW)" 두 컬럼
            header_ai = "".join(f"  {a[:10]:>10}{'':>10}" for a in ai_order)
            lines += [
                f"  [일별 수익률 추이]",
                f"  {'날짜':<12}  {'GlobalIdx':>9}" + header_ai,
                f"  {'-' * (12 + 11 + 21 * len(ai_order))}",
            ]
            for day in s["daily_detail"]:
                g_idx   = day["macro"].get("global_index", 0.0)
                row_str = f"  {day['date']:<12}  {g_idx:>9.3f}"
                rank_map = {r["ai_name"]: r for r in day["ranking"]}
                for ai in ai_order:
                    row_r = rank_map.get(ai, {})
                    pct   = row_r.get("return_pct", 0.0)
                    eq    = row_r.get("equity", 0.0)
                    _den  = 1.0 + pct / 100.0
                    _pnl  = round(eq - eq / _den if _den != 0 else 0.0)
                    row_str += f"  {pct:>+7.2f}% {_pnl:>+10,.0f}"
                lines.append(row_str)

        lines += ["", sep]
        return "\n".join(lines) + "\n"


# ── 모듈 레벨 싱글톤 ────────────────────────────────────────────────────────────

backtest_report_writer  = BacktestReportWriter()
backtest_summary_writer = BacktestSummaryWriter()
