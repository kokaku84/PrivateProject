"""
main_trading_engine.py — AI Hedge Fund Engine entry point.

Run ONE full trading day (MORNING + AFTERNOON) through the strict 8-module pipeline:

    MarketDataEngine → AI Agents × 3 → Aggregator → PositionSizer
    → RiskEngine → PortfolioEngine → ExecutionSimulator → DramaNarrator

Usage:
    python main_trading_engine.py              # runs MORNING + AFTERNOON (Pipeline — default)
    python main_trading_engine.py MORNING      # single session only
    python main_trading_engine.py AFTERNOON
    python main_trading_engine.py --legacy     # legacy TradingEngine (backward compat only)

Required log output (produced by default Pipeline):
    ORDER CREATED:    <AI> BUY <qty> shares of <ticker> @ <price>
    EXECUTION FILLED: Order #<id> complete
    POSITION OPENED:  <AI> holds <qty> shares of <ticker>. Remaining Cash: <cash> KRW
    DramaNarrator:    <AI> says "<dialogue>"

This file must NOT import from tests/ and must NOT call test utilities.
"""

from __future__ import annotations

import sys

from src.engine.trading_engine import TradingEngine, CycleResult
from src.utils.logger import logger


def _inject_backtest_macro_if_needed() -> None:
    """
    BACKTEST_DATE 설정 시 MacroLoader로 과거 미국 감성 스냅샷을 자동 주입.

    동작:
      1. BACKTEST_DATE 없음 → 즉시 반환 (라이브 모드, 불필요)
      2. 해당 날짜 US 감성 스냅샷이 이미 존재 → 재사용 (재다운로드 skip)
      3. 스냅샷 없음 → MacroLoader로 다운로드 후 snapshot_store에 저장
         → USLiveCrawler가 자동으로 로드하므로 EmotionalAI가 실제 과거 감성 사용

    Look-ahead bias = 0:
      get_for_kr_date(BACKTEST_DATE)가 반드시 < BACKTEST_DATE 범위의
      마지막 US 영업일 종가만 사용하도록 구현되어 있음.
    """
    from src.config.settings import BACKTEST_DATE
    if BACKTEST_DATE is None:
        return

    from src.data import snapshot_store as _ss
    from src.data.macro_loader import MacroLoader

    date_str = BACKTEST_DATE.isoformat()

    # 이미 스냅샷 있으면 skip
    existing = _ss.load_us_sentiment(date_str)
    if existing and existing.get("_source") in (
        "macro_loader_historical", "live_crawler"
    ):
        logger.debug(
            f"[MacroLoader] {date_str} US 감성 스냅샷 존재 (source={existing['_source']})"
            " — 재다운로드 skip"
        )
        return

    # 다운로드 범위: BACKTEST_DATE 전후 5일 (US T-1 계산에 충분)
    import datetime
    start = (BACKTEST_DATE - datetime.timedelta(days=5)).isoformat()
    end   = BACKTEST_DATE.isoformat()

    try:
        loader = MacroLoader()
        loader.load(start, end)
        saved = loader.save_backtest_snapshots([BACKTEST_DATE])
        if saved:
            snap = loader.get_for_kr_date(BACKTEST_DATE)
            logger.info(
                f"[MacroLoader] {date_str} 백테스트 감성 주입 완료 "
                f"(US {snap.us_date}, NDX {snap.ndx_pct:+.2f}%, "
                f"sentiment={snap.us_sentiment:.2f}, vix_trend={snap.vix_trend})"
            )
    except Exception as exc:
        logger.warning(
            f"[MacroLoader] {date_str} 매크로 주입 실패 (중립값 사용): {exc}"
        )


def run_session(engine: TradingEngine, session: str) -> CycleResult:
    """Execute one session via TradingEngine and log the result."""
    logger.info(f"\n{'═' * 68}")
    logger.info(f"  SESSION: {session}")
    logger.info(f"{'═' * 68}")

    result = engine.run_cycle(session)

    logger.info(
        f"\n[Session Summary — {session}]\n"
        f"  Signals generated : {result.total_signals}\n"
        f"  Decisions built   : {len(result.decisions)}\n"
        f"  Orders filled     : {result.filled_count}\n"
        f"  Orders rejected   : {result.rejected_count}"
    )

    # Portfolio state after session
    for ai_name, snap in result.portfolio_snapshots.items():
        pnl = snap.get("pnl", {})
        logger.info(
            f"  [{ai_name:<14}]  "
            f"equity={snap.get('total_equity', 0):>12,.0f}  "
            f"pnl={pnl.get('total_pnl_pct', 0):+.2f}%  "
            f"positions={len(snap.get('positions', {}))}"
        )

    return result


def _run_with_trading_engine(sessions: list) -> None:
    """Legacy TradingEngine path — backward-compatible (--legacy flag)."""
    logger.info("  Engine       : TradingEngine (legacy — use without --legacy for Pipeline)")
    logger.info("  Mode         : REAL DATA (yfinance)")
    logger.info(f"  Sessions     : {', '.join(sessions)}")
    logger.info("─" * 68)

    engine = TradingEngine()
    results: list[CycleResult] = []

    try:
        for session in sessions:
            result = run_session(engine, session)
            results.append(result)

    except KeyboardInterrupt:
        logger.warning("\n[Engine] Interrupted by user.")

    except Exception as exc:
        logger.critical(f"\n[Engine] FATAL ERROR: {exc}", exc_info=True)
        sys.exit(1)

    # End-of-day summary
    logger.info("\n" + "═" * 68)
    logger.info("  END OF DAY — PORTFOLIO FINAL STATE")
    logger.info("═" * 68)

    if results:
        final_snaps = results[-1].portfolio_snapshots
        for ai_name, snap in final_snaps.items():
            pnl = snap.get("pnl", {})
            pos = snap.get("positions", {})
            logger.info(
                f"\n  {ai_name}\n"
                f"    Equity       : {snap.get('total_equity', 0):>15,.0f}\n"
                f"    Cash         : {snap.get('cash', 0):>15,.0f}\n"
                f"    Realized P&L : {pnl.get('realized_pnl', 0):>+15,.0f}\n"
                f"    Total P&L    : {pnl.get('total_pnl_pct', 0):>+14.2f}%\n"
                f"    Drawdown     : {pnl.get('drawdown_pct', 0):>14.2f}%\n"
                f"    Positions    : {len(pos)}"
            )

    logger.info("\n[Engine] All sessions complete. Show is over for today.")


def _run_with_pipeline(sessions: list) -> None:
    """New Pipeline path — clean 8-module architecture."""
    from src.engine.pipeline import Pipeline, SessionResult

    logger.info("  Engine       : Pipeline (clean 8-module architecture)")
    logger.info("  Mode         : REAL DATA (yfinance)")
    logger.info(f"  Sessions     : {', '.join(sessions)}")
    logger.info("─" * 68)

    pipeline = Pipeline()
    results: list[SessionResult] = []

    try:
        if set(sessions) == {"MORNING", "AFTERNOON"} or len(sessions) == 2:
            # Full trading day — use the day lifecycle manager
            results = pipeline.run_trading_day()
        else:
            # Single session — manual lifecycle
            # Reset session metrics on all portfolio engines (mirrors run_trading_day behaviour)
            for _pe in pipeline._portfolios.values():
                _pe.reset_session_metrics()
            pipeline._executed.clear()
            pipeline._session_state = {"MORNING": False, "AFTERNOON": False}
            for session in sessions:
                result = pipeline.run_session(session)
                results.append(result)
                logger.info(
                    f"\n[Session Summary — {session}]\n"
                    f"  Signals generated : {result.total_signals}\n"
                    f"  Orders filled     : {result.filled_count}\n"
                    f"  Orders rejected   : {result.rejected_count}"
                )
                for ai_name, snap in result.portfolio_snapshots.items():
                    pnl = snap.get("pnl", {})
                    logger.info(
                        f"  [{ai_name:<14}]  "
                        f"equity={snap.get('total_equity', 0):>12,.0f}  "
                        f"pnl={pnl.get('total_pnl_pct', 0):+.2f}%  "
                        f"positions={len(snap.get('positions', {}))}"
                    )

    except KeyboardInterrupt:
        logger.warning("\n[Pipeline] Interrupted by user.")

    except Exception as exc:
        logger.critical(f"\n[Pipeline] FATAL ERROR: {exc}", exc_info=True)
        sys.exit(1)


def main() -> None:
    args = sys.argv[1:]

    # Parse flags
    legacy_mode = "--legacy" in args
    args        = [a for a in args if not a.startswith("--")]

    # Determine sessions to run
    valid_sessions = {"MORNING", "AFTERNOON"}
    if args and args[0].upper() in valid_sessions:
        sessions = [args[0].upper()]
    else:
        sessions = ["MORNING", "AFTERNOON"]

    logger.info("\n" + "█" * 68)
    logger.info("  AI HEDGE FUND REALITY SHOW")
    logger.info("  Engine v2.0  —  Full Pipeline Architecture")
    logger.info("█" * 68)

    # BACKTEST_DATE 설정 시 과거 US 감성 데이터 자동 주입
    # EmotionalAI가 실제 T-1 미국 감성 점수를 사용하게 됨 (look-ahead bias 없음)
    _inject_backtest_macro_if_needed()

    if legacy_mode:
        _run_with_trading_engine(sessions)
    else:
        _run_with_pipeline(sessions)


if __name__ == "__main__":
    main()
