"""
LiveTradingEngine — scheduled session runner for the AI Hedge Fund.

Wraps TradingEngine and adds:
  - Named session methods: run_morning_session() / run_afternoon_session()
  - Per-AI PortfolioManager instances (KRW cash tracking + positions)
  - Order → BrokerAPI pipeline for each session's decisions
  - End-of-day summary via run_trading_day()

Usage:
    engine = LiveTradingEngine()
    engine.run_trading_day()               # MORNING + AFTERNOON

    # Or individual sessions:
    engine.run_morning_session()
    engine.run_afternoon_session()

The PortfolioManagers hold the authoritative KRW cash balance and positions.
They receive Order objects produced from each CycleResult's decisions and
submit them through BrokerAPI, then apply the fill receipts.

BOUNDARY RULES:
  - LiveTradingEngine only reads CycleResult — it does not modify TradingEngine internals.
  - PortfolioManagers are updated AFTER each session completes (not during).
  - BrokerAPI is stateless — it does not track portfolio state.
"""

from __future__ import annotations

import pandas as pd
from typing import Dict, List, Optional

from src.config import settings
from src.core.ai_trader import AI_DRAMA_CONFIG
from src.engine.order import Order, BrokerAPI, FillReceipt
from src.engine.trading_engine import TradingEngine, CycleResult
from src.utils.logger import logger

# HARD FIX: 100,000 KRW per AI — matches settings.CAPITAL_PER_AI
_AI_INITIAL_CASH: float = 100_000.0


class LiveTradingEngine:
    """
    Scheduled live trading engine.

    Owns:
        TradingEngine       — 8-step signal-to-execution pipeline
        PortfolioManagers   — one per AI, tracks KRW cash + positions
        BrokerAPI           — stateless dummy broker (replace for live trading)

    Provides:
        run_morning_session()    → CycleResult
        run_afternoon_session()  → CycleResult
        run_trading_day()        → List[CycleResult]  (MORNING + AFTERNOON)
    """

    def __init__(self):
        logger.info("=" * 68)
        logger.info("  [LiveTradingEngine] 라이브 트레이딩 엔진 초기화 중...")
        logger.info("=" * 68)

        # Core 8-step pipeline
        self._engine = TradingEngine()

        # Stateless broker adapter
        self._broker = BrokerAPI()

        # Session result history
        self._results: List[CycleResult] = []

        # 세션별 청산(Exit) 결과 캐시 — evaluate_exits()에서 채워짐
        # DramaNarrator.narrate_intraday_exits()로 전달 후 초기화
        self._session_exits: list = []  # List[ExitResult]

        logger.info(
            f"[LiveTradingEngine] 준비 완료 | "
            f"AI={list(self._engine._portfolio_engines)} | "
            f"AI당 초기자본={_AI_INITIAL_CASH:,.0f} KRW | "
            f"브로커={self._broker.name}"
        )

    # ── Primary session methods ─────────────────────────────────────────────────

    def run_morning_session(self) -> CycleResult:
        """
        Execute the MORNING trading session.

        Runs the full 8-step pipeline, then converts decisions into Orders,
        submits them to BrokerAPI, and applies fills to PortfolioManagers.
        """
        return self._run_session("MORNING")

    def run_afternoon_session(self) -> CycleResult:
        """
        Execute the AFTERNOON trading session.

        Same pipeline as morning. Session weights shift: StatisticalAI gets
        higher influence in the afternoon (see SESSION_WEIGHTS in settings).
        """
        return self._run_session("AFTERNOON")

    def run_trading_day(self) -> List[CycleResult]:
        """
        Run a full trading day: MORNING + AFTERNOON.

        Returns both CycleResults. Logs end-of-day summary.
        """
        logger.info("\n" + "█" * 68)
        logger.info("  [LiveTradingEngine] 트레이딩 데이 시작")
        logger.info("█" * 68)

        results = []
        for session in ("MORNING", "AFTERNOON"):
            if session == "AFTERNOON":
                # HARD FIX 4: 오후장 시간 체크 — 13시 이전이면 테스트 모드 로그 후 강제 진행
                try:
                    from datetime import datetime as _dt_check
                    try:
                        import pytz as _pytz
                        _now_kst = _dt_check.now(_pytz.timezone("Asia/Seoul"))
                    except ImportError:
                        import datetime as _dt_mod
                        _now_kst = _dt_mod.datetime.utcnow()  # UTC fallback
                    if _now_kst.hour < 13:
                        logger.info(
                            f"[TEST MODE] 현재 {_now_kst.strftime('%H:%M')} KST — "
                            f"13시 이전이나, 테스트를 위해 오후장 세션을 강제 진행합니다."
                        )
                except Exception:
                    pass
            result = self._run_session(session)
            results.append(result)

        self._log_eod_summary(results)
        return results

    # ── Internal session runner ─────────────────────────────────────────────────

    def _run_session(self, session: str) -> CycleResult:
        """
        Execute one session end-to-end:
            1. Run TradingEngine.run_cycle()
            2. Convert decisions → Orders
            3. Submit Orders to BrokerAPI
            4. Apply FillReceipts to PortfolioManagers
        """
        logger.info(f"\n{'─' * 68}")
        logger.info(f"  [LiveTradingEngine] {session} 세션 시작")
        logger.info(f"{'─' * 68}")

        # Step 1: Run the 8-step pipeline (signals → decisions → execution → narrative)
        # run_cycle() internally calls _step5_7_execute() which routes every AIDecision
        # through ExecutionEngine → PortfolioEngine._apply_buy/sell().
        # _execute_orders_from_result() MUST NOT be called again — that would re-buy
        # from the same signals_by_ai using leftover cash, creating cross-AI state leakage
        # (e.g. SwingAI buying a ticker that was StatisticalAI's top signal).
        result = self._engine.run_cycle(session)
        self._results.append(result)

        # 세션 청산 결과 초기화
        self._session_exits = []

        # Step 5a: Intraday exits — EmotionalAI & StatisticalAI 1m TP/SL/TIME_CUT
        #          SwingAI intraday HARD STOP only (no MA, no time-cut)
        self.evaluate_exits(session)

        # Step 5b: SwingAI daily-bar EOD exit — runs ONLY at AFTERNOON (end of day).
        #          Uses daily close vs MA10 + regular TP/SL thresholds.
        #          MUST NOT run at MORNING to avoid exiting on historical bar highs
        #          from before today's entry (same-day exit bug).
        if session == "AFTERNOON":
            self._evaluate_swing_exits_eod(session)

        # Sync market prices into PortfolioEngines
        prices = self._engine.market_data_engine.get_current_prices()
        for pe in self._engine._portfolio_engines.values():
            pe.update_market_prices(prices)

        # Log portfolio state
        self._log_portfolio_state(session)

        # Step 8b: Exit Drama — 체결 내역 + 청산 결과 합쳐 LLM 대본 재생성
        # narrate_session(Step 8)은 BUY만 알고 있음. 청산(SELL/P&L)은 이 시점에 완성됨.
        if self._session_exits:
            try:
                snapshots = self._engine._get_portfolio_snapshots()
                self._engine.drama_narrator.narrate_intraday_exits(
                    session             = session,
                    exit_results        = self._session_exits,
                    portfolio_snapshots = snapshots,
                    buy_results         = result.results,
                )
            except Exception as _exc:
                logger.warning(f"[LiveTradingEngine] narrate_intraday_exits 실패: {_exc}")

        return result

    def _execute_orders_from_result(self, result: CycleResult, session: str = "MORNING") -> None:
        """
        TRUE WATERFALL: For each AI, iterate ranked_signals from highest score
        to lowest. Try pm.calculate_delta({ticker: 1.0}) for each. Execute the
        first one that produces a BUY order with qty >= 1. Stop immediately.

        This fixes the cash-state divergence bug where _step4_build_decisions
        checked TradingEngine._portfolio_engines (PortfolioEngine cash) but
        execution used LiveTradingEngine._portfolios (PortfolioManager cash).
        The two trackers can diverge after AFTERNOON sells — the waterfall must
        re-evaluate affordability against the ACTUAL PortfolioManager state.
        """
        prices = self._engine.market_data_engine.get_current_prices()
        total_filled = 0
        total_rejected = 0

        for ai_name, pe in self._engine._portfolio_engines.items():
            # Sync prices so position mark-to-market is current
            pe.update_market_prices(prices)

            # Ranked signals for this AI — KRX-only, highest score first
            ai_signals = result.signals_by_ai.get(ai_name, [])
            ranked = sorted(
                [s for s in ai_signals if str(s.ticker).isdigit()],
                key=lambda s: s.normalized_score,
                reverse=True,
            )

            filled_this_ai = False
            for signal in ranked:
                price = prices.get(signal.ticker, 0.0)
                if price <= 0:
                    continue
                qty = int(pe.cash // price)
                if qty < 1:
                    logger.info(
                        f"[Waterfall] {ai_name} 건너뜀 — {signal.ticker} "
                        f"(주가 {price:,.0f} > 잔고 {pe.cash:,.0f} KRW) — 다음 종목 시도"
                    )
                    continue

                # Executable — submit order via BrokerAPI, then apply fill to PortfolioEngine
                order = Order(
                    ticker=signal.ticker,
                    action="BUY",
                    qty=qty,
                    order_type="MARKET",
                    ai_owner=ai_name,
                    price=price,
                )
                receipt = self._broker.submit_order(order)
                if receipt.status == "FILLED":
                    pe._apply_buy(
                        ticker=signal.ticker,
                        shares=float(receipt.filled_qty),
                        price=receipt.filled_price,
                        order_id=order.order_id,
                        session=session,
                        reason=getattr(signal, "reason", ""),
                        dialogue=getattr(signal, "dialogue", ""),
                        confidence=getattr(signal, "confidence", 1.0),
                        ai_name=ai_name,
                    )
                    total_filled += 1
                    logger.info(f"  ✓  [{ai_name:<14}]  {receipt}")
                else:
                    total_rejected += 1
                    logger.warning(f"  ✗  [{ai_name:<14}]  {receipt}")
                filled_this_ai = True
                break  # Top affordable stock bought — waterfall complete for this AI

            if not filled_this_ai:
                logger.warning(f"[Waterfall] {ai_name}: 매수 가능한 시그널 없음 — 건너뜀")

        logger.info(
            f"[LiveTradingEngine] 주문 결과 — 체결 {total_filled}건 | 거부 {total_rejected}건"
        )

    # ── Dynamic exits ─────────────────────────────────────────────────────────

    def evaluate_exits(self, session: str) -> None:
        """
        Intraday exit logic — called after every session (MORNING + AFTERNOON).

        EmotionalAI / StatisticalAI — full intraday 1m bar walk:
          EmotionalAI:   +4% TP | -2% SL | TIME_CUT at session end
          StatisticalAI: +3% TP | -1.5% SL | TIME_CUT at session end

        SwingAI — HARD STOP only (NO MA, NO time-cut, NO regular TP/SL):
          +15% hard TP | -10% hard SL checked against current price only.
          All other SwingAI exit logic (MA10, regular TP/SL) lives in
          _evaluate_swing_exits_eod() which runs at AFTERNOON end only.
        """
        from src.engine.day_trading_exit_engine import EXIT_CONFIG
        from src.data.krx_name_cache import krx_name_cache
        from src.core.execution.ai_decision import AIDecision

        market_data = self._engine.market_data_engine.last_market_data

        # ── Day traders: intraday 1m bar-by-bar ─────────────────────────────
        # EmotionalAI and StatisticalAI ONLY — SwingAI is excluded from this loop.
        for ai_name in ("EmotionalAI", "StatisticalAI"):
            cfg = EXIT_CONFIG.get(ai_name)
            if cfg is None:
                continue

            portfolio_engine = self._engine._portfolio_engines.get(ai_name)
            if portfolio_engine is None:
                continue

            open_positions = portfolio_engine.positions
            if not open_positions:
                continue

            for ticker, pos in list(open_positions.items()):
                company     = krx_name_cache.get(ticker, fallback_yfinance=False) or ticker
                entry_price = pos.avg_price
                shares      = pos.shares

                # HARD FIX 1 (v56): real 1m bar-by-bar exit evaluation
                exits = self._run_intraday_exit_loop(
                    ai_name     = ai_name,
                    ticker      = ticker,
                    entry_price = entry_price,
                    shares      = shares,
                    company     = company,
                    session     = session,
                    market_data = market_data,
                    cfg         = cfg,
                )

                # [] = no real 1m data available — position held open, no forced exit
                if not exits:
                    continue

                for ex in exits:
                    # ← ExitResult 수집 (DramaNarrator 전달용)
                    self._session_exits.append(ex)

                    _sell_ts = __import__("datetime").datetime.now().strftime("%H:%M:%S")
                    logger.info(
                        f"\n{'─' * 60}\n"
                        f"[DayTrading] SELL ORDER EXECUTED @ {_sell_ts}: {ex.trigger}\n"
                        f"  AI: {ai_name}  |  종목: {ex.company} ({ex.ticker})\n"
                        f"  진입가: {ex.entry_price:,.0f} KRW → 청산가: {ex.exit_price:,.0f} KRW\n"
                        f"  수량: {int(ex.shares)}주  P&L: {ex.pnl_pct:+.2f}%  ({ex.pnl_krw:+,.0f} KRW)  "
                        f"MFE={ex.max_pnl:+.2f}%  MAE={ex.min_pnl:+.2f}%\n"
                        f"  사유: {ex.trigger_label_kor}\n"
                        f"{'─' * 60}"
                    )

                    # Inject MFE/MAE into reason so the LLM briefing gets intraday drama data
                    exit_reason = (
                        f"{ex.trigger_label_kor} "
                        f"[장중최고 MFE={ex.max_pnl:+.2f}% / 장중최저 MAE={ex.min_pnl:+.2f}%]"
                    )
                    sell_decision = AIDecision(
                        ai_name          = ai_name,
                        action           = "SELL",
                        ticker           = ex.ticker,
                        price            = ex.exit_price,
                        shares           = float(int(ex.shares)),
                        allocated_amount = ex.exit_price * float(int(ex.shares)),
                        confidence       = 1.0,
                        session          = session,
                        reason           = exit_reason,
                        dialogue         = ex.trigger_label_kor,
                        score            = 0.0,
                        drama_event      = ex.trigger,
                        drama_mood       = "FEARFUL" if ex.trigger == "STOP_LOSS" else "CONFIDENT",
                        sector           = "",
                        company_name     = ex.company,
                    )
                    self._engine.execution_engine.execute(sell_decision)

        # ── SwingAI: intraday HARD STOP only ─────────────────────────────────
        # SwingAI is intentionally EXCLUDED from the 1m bar loop above.
        # Only emergency hard thresholds (+15% / -10%) fire here, using the
        # current price from market_data — NO MA calculation, NO time-cut.
        # Regular TP/SL/MA10 evaluation happens in _evaluate_swing_exits_eod()
        # at AFTERNOON session end only.
        swing_cfg = EXIT_CONFIG.get("SwingAI", {})
        hard_tp_pct = swing_cfg.get("hard_tp_pct",  15.0)
        hard_sl_pct = swing_cfg.get("hard_sl_pct", -10.0)
        swing_pe = self._engine._portfolio_engines.get("SwingAI")
        if swing_pe and swing_cfg:
            current_prices = self._engine.market_data_engine.get_current_prices()
            for ticker, _snap_pos in list(swing_pe.positions.items()):
                live_pos = swing_pe.get_position(ticker)
                if live_pos is None:
                    continue
                current_price = current_prices.get(ticker, 0.0)
                if current_price <= 0:
                    continue
                entry_price = live_pos.avg_price
                shares      = live_pos.shares
                company     = krx_name_cache.get(ticker, fallback_yfinance=False) or ticker

                hard_tp_price = entry_price * (1.0 + hard_tp_pct / 100.0)
                hard_sl_price = entry_price * (1.0 + hard_sl_pct / 100.0)

                if current_price >= hard_tp_price:
                    trigger = "TAKE_PROFIT"
                    label   = swing_cfg.get("hard_tp_label", "하드 익절: 장중 긴급 청산")
                    exit_px = hard_tp_price
                elif current_price <= hard_sl_price:
                    trigger = "STOP_LOSS"
                    label   = swing_cfg.get("hard_sl_label", "하드 손절: 장중 긴급 청산")
                    exit_px = hard_sl_price
                else:
                    logger.debug(
                        f"[SwingHardStop] {company} ({ticker}) — 하드 스탑 미도달: "
                        f"현재가={current_price:,.0f} "
                        f"HARD_TP={hard_tp_price:,.0f} HARD_SL={hard_sl_price:,.0f}"
                    )
                    continue

                pnl_pct = round((exit_px - entry_price) / (entry_price or 1) * 100, 2)
                pnl_krw = round((exit_px - entry_price) * shares, 0)
                icon    = "✅" if trigger == "TAKE_PROFIT" else "❌"

                # ExitResult 생성 + 수집 (DramaNarrator 전달용)
                from src.engine.day_trading_exit_engine import ExitResult as _ExitResult
                self._session_exits.append(_ExitResult(
                    ai_name="SwingAI", ticker=ticker, company=company,
                    entry_price=entry_price, exit_price=exit_px, shares=shares,
                    pnl_pct=pnl_pct, pnl_krw=pnl_krw,
                    trigger=trigger, trigger_label_kor=label,
                    session=session, entry_time_label="N/A", cut_time_label="N/A",
                ))

                logger.info(
                    f"\n{'─' * 60}\n"
                    f"[SwingHardStop] {icon} 장중 긴급 청산: {trigger}\n"
                    f"  AI: SwingAI  |  종목: {company} ({ticker})\n"
                    f"  진입가: {entry_price:,.0f} → 청산가: {exit_px:,.0f} KRW\n"
                    f"  P&L: {pnl_pct:+.2f}%  ({pnl_krw:+,.0f} KRW)\n"
                    f"  사유: {label}\n"
                    f"{'─' * 60}"
                )
                hard_sell = AIDecision(
                    ai_name          = "SwingAI",
                    action           = "SELL",
                    ticker           = ticker,
                    price            = exit_px,
                    shares           = float(int(shares)),
                    allocated_amount = exit_px * float(int(shares)),
                    confidence       = 1.0,
                    session          = session,
                    reason           = label,
                    dialogue         = label,
                    score            = 0.0,
                    drama_event      = trigger,
                    drama_mood       = "FEARFUL" if trigger == "STOP_LOSS" else "CONFIDENT",
                    sector           = "",
                    company_name     = company,
                )
                self._engine.execution_engine.execute(hard_sell)

    # ── SwingAI End-of-Day exit ────────────────────────────────────────────────

    def _evaluate_swing_exits_eod(self, session: str) -> None:
        """
        SwingAI daily-bar exit evaluation — called ONCE at AFTERNOON session end.

        Uses the daily OHLCV from MarketDataEngine (60-bar history loaded at cycle
        start).  The last bar (iloc[-1]) is the most recent completed trading day.
        Because this runs at AFTERNOON end, 'today' is effectively the current
        trading day's close — this is the correct Daily MA10 signal.

        Timeframe contract:
          · Data source : daily OHLCV (NOT 1m bars, NOT market_data from today's open)
          · MA10        : mean of Close[-10:] = 10-day moving average
          · TP/SL check : Close[-1] (daily close) vs entry_price thresholds
          · High/Low    : daily bar extremes — used for MFE/MAE reporting only,
                          NOT for triggering TP (prevents historical-high false exit)

        Same-day exit protection:
          TP and SL thresholds are evaluated against daily CLOSE only (not daily High).
          A position opened today can only exit at EOD if the closing price itself
          breaches TP or SL — the daily high from yesterday cannot trigger a TAKE_PROFIT
          on a position opened today.
        """
        from src.engine.day_trading_exit_engine import EXIT_CONFIG
        from src.data.krx_name_cache import krx_name_cache
        from src.core.execution.ai_decision import AIDecision

        swing_cfg = EXIT_CONFIG.get("SwingAI")
        if not swing_cfg:
            return

        portfolio_engine = self._engine._portfolio_engines.get("SwingAI")
        if not portfolio_engine or not portfolio_engine.positions:
            return

        # Daily OHLCV loaded at cycle start — this is the canonical source for MA10
        market_data = self._engine.market_data_engine.last_market_data

        import re as _re

        today_str = datetime.date.today().isoformat()

        for ticker, _snap in list(portfolio_engine.positions.items()):
            # Ownership guard — re-verify against live PE state
            live_pos = portfolio_engine.get_position(ticker)
            if live_pos is None:
                logger.warning(
                    f"[SwingExit-EOD] {ticker}: 포지션 없음 — 건너뜀 (ownership guard)"
                )
                continue

            # Same-day entry guard — do NOT evaluate exits on positions opened today.
            # MA10 and trailing-stop logic uses pre-entry daily bar data; applying it on
            # day-of-entry produces phantom triggers based on yesterday's price history.
            from src.data.database_manager import db_manager as _db
            _buy_row = None
            try:
                import sqlite3 as _sqlite3
                with _sqlite3.connect(str(_db._path), check_same_thread=False) as _c:
                    _c.row_factory = _sqlite3.Row
                    _buy_row = _c.execute(
                        "SELECT trade_date FROM trade_history "
                        "WHERE ai_name='SwingAI' AND ticker=? AND action='BUY' "
                        "ORDER BY id DESC LIMIT 1",
                        (ticker,),
                    ).fetchone()
            except Exception:
                pass
            if _buy_row and _buy_row["trade_date"] == today_str:
                logger.info(
                    f"[SwingExit-EOD] {ticker}: 오늘 매수 포지션 — 당일 청산 평가 건너뜀 (same-day guard)"
                )
                continue

            company     = krx_name_cache.get(ticker, fallback_yfinance=False) or ticker
            entry_price = live_pos.avg_price
            shares      = live_pos.shares
            df_daily    = market_data.get(ticker)

            # Need at least 10 bars for MA10
            if df_daily is None or len(df_daily) < 10:
                logger.debug(f"[SwingExit-EOD] {ticker}: 일봉 {len(df_daily) if df_daily is not None else 0}개 — MA10 계산 불가, 포지션 유지")
                continue

            try:
                close_col = next(c for c in ("Close", "close") if c in df_daily.columns)
                high_col  = next(c for c in ("High",  "high")  if c in df_daily.columns)
                low_col   = next(c for c in ("Low",   "low")   if c in df_daily.columns)

                # Use the last completed daily bar (EOD close)
                eod_close = float(df_daily[close_col].iloc[-1])
                eod_high  = float(df_daily[high_col].iloc[-1])   # for MFE reporting only
                eod_low   = float(df_daily[low_col].iloc[-1])    # for MAE reporting only

                # Daily 10-MA from the last 10 closing prices (NOT 1m bars)
                daily_ma10 = float(df_daily[close_col].iloc[-10:].mean())
            except Exception as exc:
                logger.debug(f"[SwingExit-EOD] {ticker}: 컬럼 오류 ({exc}) — 포지션 유지")
                continue

            # ── Dynamic TP/SL 파싱 ─────────────────────────────────────────────
            # score_with_breakdown()이 reason에 임베드한 R:R 값 추출.
            # "Risk: -X.X% | Reward: +Y.Y% | RR_Ratio: 1:2" 포맷
            # 없으면 EXIT_CONFIG 폴백 사용.
            dyn_tp_pct = swing_cfg["tp_pct"]
            dyn_sl_pct = swing_cfg["sl_pct"]
            try:
                _buy_records = [
                    r for r in portfolio_engine._trade_history
                    if r.ticker == ticker and r.side == "BUY"
                ]
                if _buy_records:
                    _buy_reason = _buy_records[-1].reason or ""
                    _sl_m = _re.search(r"Risk:\s*-([\d.]+)%", _buy_reason)
                    _tp_m = _re.search(r"Reward:\s*\+([\d.]+)%", _buy_reason)
                    if _sl_m and _tp_m:
                        dyn_sl_pct = -float(_sl_m.group(1))
                        dyn_tp_pct =  float(_tp_m.group(1))
                        logger.debug(
                            f"[SwingExit-EOD] {ticker} 동적 R:R 적용 — "
                            f"TP={dyn_tp_pct:+.1f}%  SL={dyn_sl_pct:+.1f}%"
                        )
            except Exception:
                pass  # 파싱 실패 시 폴백 유지

            tp_price = entry_price * (1.0 + dyn_tp_pct / 100.0)
            sl_price = entry_price * (1.0 + dyn_sl_pct / 100.0)

            # ── Trigger 결정: 트레일링 스탑 우선 ──────────────────────────────
            # [신규] TP 도달 후 트레일링 스탑 모드:
            #   최근 10봉(스윙 최대 보유기간) 중 고점이 TP를 넘었는지 확인.
            #   넘었다면 → 고점 대비 -3% 이탈 시 트레일링 스탑 청산.
            #   아직 -3% 이탈 전이면 → 포지션 유지 (추세 계속 탑승).
            # [기존] TP 미도달: SL / MA10 이탈 확인.
            _lookback = min(10, len(df_daily))
            _recent_closes = df_daily[close_col].astype(float).iloc[-_lookback:]
            _peak_close    = float(_recent_closes.max())
            _tp_ever_hit   = _peak_close >= tp_price

            if _tp_ever_hit:
                # TP 도달 이후 — 트레일링 스탑 적용
                _trail_stop = _peak_close * (1.0 - 0.03)   # 고점 -3%
                if eod_close <= _trail_stop:
                    trigger  = "TRAILING_STOP"
                    label    = swing_cfg["trailing_label"]
                    exit_px  = eod_close
                    logger.info(
                        f"[SwingExit-EOD] 🔔 트레일링 스탑 발동 ({ticker}) — "
                        f"peak={_peak_close:,.0f} trail={_trail_stop:,.0f} "
                        f"eod_close={eod_close:,.0f}"
                    )
                else:
                    # TP 도달 후 트레일링 유지 중 → 포지션 유지
                    logger.info(
                        f"[SwingExit-EOD] 🚀 {company} ({ticker}) — "
                        f"TP 도달 후 트레일링 중 (고점={_peak_close:,.0f} "
                        f"trail={_trail_stop:,.0f} 현재={eod_close:,.0f}) — 포지션 유지"
                    )
                    continue
            elif eod_close <= sl_price:
                trigger, label, exit_px = "STOP_LOSS", swing_cfg["sl_label"], sl_price
            elif eod_close < daily_ma10:
                trigger, label, exit_px = "MA10_BREAKDOWN", swing_cfg["ma10_label"], eod_close
            else:
                logger.debug(
                    f"[SwingExit-EOD] {company} ({ticker}) — 포지션 유지: "
                    f"종가={eod_close:,.0f}  MA10(일봉)={daily_ma10:,.0f}  "
                    f"TP={tp_price:,.0f}  SL={sl_price:,.0f}"
                )
                continue

            pnl_pct = round((exit_px - entry_price) / (entry_price or 1) * 100, 2)
            pnl_krw = round((exit_px - entry_price) * shares, 0)
            mfe     = round((eod_high - entry_price) / (entry_price or 1) * 100, 2)
            mae     = round((eod_low  - entry_price) / (entry_price or 1) * 100, 2)
            icon    = {"TAKE_PROFIT": "✅", "STOP_LOSS": "❌", "MA10_BREAKDOWN": "📉"}.get(trigger, "→")

            # ExitResult 수집 (DramaNarrator 전달용)
            from src.engine.day_trading_exit_engine import ExitResult as _ExitResult
            self._session_exits.append(_ExitResult(
                ai_name="SwingAI", ticker=ticker, company=company,
                entry_price=entry_price, exit_price=exit_px, shares=shares,
                pnl_pct=pnl_pct, pnl_krw=pnl_krw,
                trigger=trigger, trigger_label_kor=label,
                session=session, entry_time_label="14:00 KST", cut_time_label="N/A (swing)",
                max_pnl=mfe, min_pnl=mae,
            ))

            _swing_ts = __import__("datetime").datetime.now().strftime("%H:%M:%S")
            logger.info(
                f"\n{'─' * 60}\n"
                f"[SwingExit-EOD] {icon} 일봉 EOD 청산 @ {_swing_ts}: {trigger}\n"
                f"  AI: SwingAI  |  종목: {company} ({ticker})\n"
                f"  진입가: {entry_price:,.0f} → 청산가: {exit_px:,.0f} KRW\n"
                f"  일봉종가: {eod_close:,.0f}  Daily MA10: {daily_ma10:,.0f}\n"
                f"  P&L: {pnl_pct:+.2f}%  ({pnl_krw:+,.0f} KRW)  "
                f"MFE={mfe:+.2f}%  MAE={mae:+.2f}%\n"
                f"  사유: {label}\n"
                f"{'─' * 60}"
            )
            swing_reason = (
                f"{label} [일봉종가={eod_close:,.0f} MA10={daily_ma10:,.0f} "
                f"MFE={mfe:+.2f}% MAE={mae:+.2f}%]"
            )
            swing_sell = AIDecision(
                ai_name          = "SwingAI",
                action           = "SELL",
                ticker           = ticker,
                price            = exit_px,
                shares           = float(int(shares)),
                allocated_amount = exit_px * float(int(shares)),
                confidence       = 1.0,
                session          = session,
                reason           = swing_reason,
                dialogue         = label,
                score            = 0.0,
                drama_event      = trigger,
                drama_mood       = "FEARFUL" if trigger in ("STOP_LOSS", "MA10_BREAKDOWN") else "CONFIDENT",
                sector           = "",
                company_name     = company,
            )
            self._engine.execution_engine.execute(swing_sell)

    # ── Real 1m data helpers ───────────────────────────────────────────────────

    def _fetch_1m_data(self, ticker: str):
        """
        Fetch today's 1-minute OHLCV via yf.download().

        Tries .KS (KOSPI) first, then .KQ (KOSDAQ).
        Returns a DataFrame with columns High/Low/Close, or None on failure.
        No random fallback — if real data is unavailable, returns None.
        """
        try:
            import yfinance as yf
        except ImportError:
            logger.warning("[IntradayLoop] yfinance 미설치 — 1분봉 데이터 조회 불가")
            return None

        for suffix in (".KS", ".KQ"):
            ticker_yf = f"{ticker}{suffix}"
            try:
                df = yf.download(
                    ticker_yf,
                    period="1d",
                    interval="1m",
                    progress=False,
                    auto_adjust=True,
                )
                if df is not None and not df.empty:
                    # Flatten MultiIndex columns from yf.download() → ('Close','078930.KS') → 'Close'
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    logger.debug(
                        f"[IntradayLoop] {ticker_yf} → 1분봉 {len(df)}개 수신"
                    )
                    return df
                # 서픽스 1개 실패는 DEBUG — 다음 서픽스(.KS→.KQ) 재시도함
                logger.debug(f"[IntradayLoop] {ticker_yf} 1분봉 빈 응답 — 다음 서픽스 시도")
            except Exception as exc:
                logger.debug(f"[IntradayLoop] {ticker_yf} yfinance 오류: {exc} — 다음 서픽스 시도")
        # 양쪽 서픽스 모두 실패했을 때만 WARNING
        logger.warning(
            f"[IntradayLoop] {ticker} 1분봉 없음 (.KS/.KQ 모두 빈 응답) "
            f"— 장외 시간이거나 yfinance 지연. 포지션 유지."
        )
        return None

    @staticmethod
    def _slice_1m_to_session(df, session: str):
        """
        Slice a 1m OHLCV DataFrame to the KST session window.

        MORNING   : 09:00–11:30 KST
        AFTERNOON : 13:00–15:30 KST

        Returns a DataFrame whose index is KST-localised so that timestamps
        printed via str(ts) show Korean Standard Time, not UTC.
        Falls back to KST-converted full DataFrame only if slicing yields 0 rows.
        """
        try:
            idx = df.index
            if hasattr(idx, "tz") and idx.tz is not None:
                idx_kst = idx.tz_convert("Asia/Seoul")
            else:
                idx_kst = idx.tz_localize("UTC").tz_convert("Asia/Seoul")

            hours = idx_kst.hour + idx_kst.minute / 60.0  # numpy ndarray
            if session == "MORNING":
                mask = (hours >= 9.0) & (hours <= 11.5)
            else:
                mask = (hours >= 13.0) & (hours <= 15.5)

            # Rebuild df with KST index so all downstream str(ts) show KST, not UTC
            df_kst = df.copy()
            df_kst.index = idx_kst
            sliced = df_kst.iloc[mask]
            return sliced
        except Exception as exc:
            logger.debug(f"[IntradayLoop] 세션 슬라이싱 실패 ({exc}) — 전체 데이터 사용")
            return df

    def _run_intraday_exit_loop(
        self,
        ai_name:     str,
        ticker:      str,
        entry_price: float,
        shares:      float,
        company:     str,
        session:     str,
        market_data: dict,
        cfg:         dict,
    ):
        """
        HARD FIX 1 (v56): Real yfinance 1m bar-by-bar walk. No random simulation.

        Fetches today's actual 1-minute OHLCV for the ticker via yfinance (.KS/.KQ).
        Iterates each bar in the session window (KST) and checks:
            bar_high >= tp_price → TAKE_PROFIT exit at tp_price
            bar_low  <= sl_price → STOP_LOSS   exit at sl_price
        First threshold hit at the real bar timestamp fires the SELL immediately.
        If no threshold hit by session end → TIME_CUT at final bar's Close price.

        Falls back to daily OHLCV Close if 1m data is unavailable.
        Returns an ExitResult dataclass.
        """
        from src.engine.day_trading_exit_engine import ExitResult

        # ── SwingAI 예외 처리 (방어적 가드) ────────────────────────────────────
        # SwingAI는 5~10일 보유 추세추종 전략이므로, 장중 TIME_CUT/횡보손절 로직
        # 적용을 명시적으로 금지한다. 상위 루프(evaluate_exits)에서 이미 SwingAI를
        # 제외하지만, 이 함수 자체에도 가드를 추가해 어떤 호출 경로에서도 안전하다.
        # SwingAI 청산은 _evaluate_swing_exits_eod() (AFTERNOON EOD 전용)에서만 처리.
        if ai_name == "SwingAI":
            logger.debug(
                f"[IntradayLoop] SwingAI EXEMPT — {ticker} ({company}) "
                f"인트라데이 TIME_CUT 면제. EOD 전용 청산 로직만 적용됨."
            )
            return []

        tp_price      = entry_price * (1.0 + cfg["tp_pct"] / 100.0)
        sl_price      = entry_price * (1.0 + cfg["sl_pct"] / 100.0)
        trailing_pct  = cfg.get("trailing_pct")          # None for non-EmotionalAI
        entry_time    = cfg["entry_time"].get(session, "N/A KST")
        cut_time      = cfg["cut_time"].get(session,  "N/A KST")

        # ── ATR-based dynamic trailing distance ────────────────────────────────
        # Fixed 5% trail is too tight for volatile KRX stocks (e.g. 8% day = premature exit).
        # ATR-14: clip(ATR/entry × 100 × 1.5, 5%, 15%)
        #   → Volatile day (ATR≈5%): trail widens to 7.5%, lets position breathe
        #   → Calm day   (ATR≈1%): trail stays at 5% minimum for discipline
        if trailing_pct is not None:
            try:
                import pandas as _pd
                _daily_df = market_data.get(ticker)
                if _daily_df is not None and not _daily_df.empty and len(_daily_df) >= 14:
                    _highs  = _daily_df["high"].astype(float)
                    _lows   = _daily_df["low"].astype(float)
                    _closes = _daily_df["price"].astype(float)
                    _tr = _pd.concat([
                        _highs - _lows,
                        (_highs - _closes.shift(1)).abs(),
                        (_lows  - _closes.shift(1)).abs(),
                    ], axis=1).max(axis=1)
                    _atr14   = float(_tr.tail(14).mean())
                    _atr_pct = _atr14 / entry_price * 100.0
                    _dyn     = float(max(5.0, min(15.0, _atr_pct * 1.5)))
                    logger.debug(
                        f"[IntradayLoop] {ticker} ATR-14={_atr14:,.0f} "
                        f"({_atr_pct:.2f}%) × 1.5 → trail={_dyn:.1f}% "
                        f"(config={trailing_pct}%)"
                    )
                    trailing_pct = _dyn
            except Exception:
                pass  # keep config value on any error

        logger.debug(
            f"[IntradayLoop] {ai_name} {company} ({ticker}) | "
            f"진입가={entry_price:,.0f}  TP={tp_price:,.0f}  SL={sl_price:,.0f}"
            + (f"  Trail={trailing_pct:.1f}%" if trailing_pct else "")
        )

        # ── Try real 1-minute data ─────────────────────────────────────────────
        df_1m = self._fetch_1m_data(ticker)
        if df_1m is not None and not df_1m.empty:
            # Sanity check: if median 1m close is >60% away from entry price,
            # the data source is mismatched (e.g. newly-listed ETF with wrong adjusted prices).
            # Skip intraday exit to avoid phantom stop-losses.
            _median_close = float(df_1m["Close"].median())
            if _median_close > 0 and not (entry_price * 0.4 <= _median_close <= entry_price * 2.5):
                logger.warning(
                    f"[IntradayLoop] {ticker} 1분봉 가격 이상 — "
                    f"진입가={entry_price:,.0f} vs 1m중앙값={_median_close:,.0f} — 인트라데이 청산 스킵"
                )
                df_1m = None  # fall through to daily-bar fallback

        if df_1m is not None and not df_1m.empty:
            session_df = self._slice_1m_to_session(df_1m, session)
            if session_df.empty:
                logger.info(
                    f"[IntradayLoop] {ticker} ({company}) — "
                    f"현재 시각 기준 {session} 세션 1분봉 데이터가 존재하지 않아 "
                    f"장중 동적 청산 평가를 건너뜁니다. (포지션 유지)"
                )
                return []
            if not session_df.empty:
                # MFE/MAE accumulators (track best/worst bar-level P&L % seen)
                max_pnl_pct = 0.0   # Maximum Favorable Excursion (MFE)
                min_pnl_pct = 0.0   # Maximum Adverse Excursion (MAE)

                # Trailing stop state — tracks session peak for EmotionalAI
                peak_high = entry_price  # highest bar_high seen this session

                # Partial exit state (50% exit on first trail activation)
                partial_exit_done = False
                remaining_shares  = shares
                exit_results_list: list = []  # collects partial exit(s)

                for ts, row in session_df.iterrows():
                    try:
                        bar_high  = float(row["High"])
                        bar_low   = float(row["Low"])
                        bar_close = float(row["Close"])
                        ts_label  = str(ts)[:16]
                    except (KeyError, TypeError, ValueError):
                        continue

                    # Update session peak FIRST (used by trailing stop below)
                    if bar_high > peak_high:
                        peak_high = bar_high

                    # Update MFE/MAE accumulators
                    bar_mfe = (bar_high  - entry_price) / (entry_price or 1) * 100
                    bar_mae = (bar_low   - entry_price) / (entry_price or 1) * 100
                    if bar_mfe > max_pnl_pct:
                        max_pnl_pct = bar_mfe
                    if bar_mae < min_pnl_pct:
                        min_pnl_pct = bar_mae

                    # ── Priority 1: Hard TP ceiling ──────────────────────────
                    if bar_high >= tp_price:
                        logger.info(
                            f"[IntradayLoop] ✅ 익절 @ {ts_label} | "
                            f"{ai_name} {company}  고가={bar_high:,.0f} >= TP={tp_price:,.0f} | "
                            f"MFE={max_pnl_pct:+.2f}% MAE={min_pnl_pct:+.2f}%"
                        )
                        pnl_pct = round((tp_price - entry_price) / entry_price * 100, 2)
                        pnl_krw = round((tp_price - entry_price) * remaining_shares, 0)
                        return exit_results_list + [ExitResult(
                            ai_name=ai_name, ticker=ticker, company=company,
                            entry_price=entry_price, exit_price=tp_price, shares=remaining_shares,
                            pnl_pct=pnl_pct, pnl_krw=pnl_krw,
                            trigger="TAKE_PROFIT", trigger_label_kor=cfg["tp_label"],
                            session=session, entry_time_label=entry_time,
                            cut_time_label=cut_time,
                            max_pnl=round(max_pnl_pct, 2), min_pnl=round(min_pnl_pct, 2),
                        )]

                    # ── Priority 2: Trailing Stop (EmotionalAI only) ─────────
                    # Activation threshold: peak must reach entry × (1 + trailing_pct%)
                    # first. This ensures the position is actually in profit before
                    # the trailing fires — prevents stop-out during opening volatility
                    # spikes that briefly exceed entry then immediately fall back.
                    # e.g. trailing_pct=5%: position must be +5% in profit before
                    # the -5% trail activates → guaranteed minimum profit = 0%.
                    #
                    # Partial exit (분할 청산): on FIRST trail activation, sell 50% shares
                    # at trail_price, widen trail by ×1.5, continue holding remainder.
                    # This locks in partial profit while letting the other 50% ride.
                    _trail_activation = entry_price * (1.0 + (trailing_pct or 0) / 100.0)
                    if trailing_pct is not None and peak_high >= _trail_activation:
                        trail_price = peak_high * (1.0 - trailing_pct / 100.0)
                        if bar_low <= trail_price:
                            if not partial_exit_done and remaining_shares >= 2:
                                # 50% partial exit — lock in profit, widen trail for rest
                                half = int(remaining_shares // 2)
                                p_pnl_pct = round((trail_price - entry_price) / entry_price * 100, 2)
                                p_pnl_krw = round((trail_price - entry_price) * half, 0)
                                exit_results_list.append(ExitResult(
                                    ai_name=ai_name, ticker=ticker, company=company,
                                    entry_price=entry_price, exit_price=trail_price, shares=half,
                                    pnl_pct=p_pnl_pct, pnl_krw=p_pnl_krw,
                                    trigger="TRAILING_STOP",
                                    trigger_label_kor="트레일링 스탑: 50% 분할 청산 (나머지 수익 극대화)",
                                    session=session, entry_time_label=entry_time,
                                    cut_time_label=cut_time,
                                    max_pnl=round(max_pnl_pct, 2), min_pnl=round(min_pnl_pct, 2),
                                ))
                                remaining_shares -= half
                                partial_exit_done = True
                                trailing_pct = round(trailing_pct * 1.5, 1)  # widen trail for remainder
                                peak_high = max(trail_price, bar_high)         # reset peak from current bar
                                logger.info(
                                    f"[IntradayLoop] 🔔 분할청산 (50%) @ {ts_label} | "
                                    f"{ai_name} {company}  {half}주 @ {trail_price:,.0f} "
                                    f"P&L={p_pnl_pct:+.2f}% | 나머지 {remaining_shares}주 "
                                    f"trail 확대 → {trailing_pct:.1f}% "
                                    f"MFE={max_pnl_pct:+.2f}%"
                                )
                                continue  # keep riding with remaining shares
                            else:
                                # Second (final) trail or shares < 2 → full exit
                                exit_price = trail_price
                                pnl_pct = round((exit_price - entry_price) / entry_price * 100, 2)
                                pnl_krw = round((exit_price - entry_price) * remaining_shares, 0)
                                logger.info(
                                    f"[IntradayLoop] 🔔 트레일링스탑 최종청산 @ {ts_label} | "
                                    f"{ai_name} {company}  "
                                    f"고점={peak_high:,.0f} → -{trailing_pct:.1f}% → trail={trail_price:,.0f} "
                                    f"| 저가={bar_low:,.0f} | P&L={pnl_pct:+.2f}% "
                                    f"MFE={max_pnl_pct:+.2f}% MAE={min_pnl_pct:+.2f}%"
                                )
                                final_result = ExitResult(
                                    ai_name=ai_name, ticker=ticker, company=company,
                                    entry_price=entry_price, exit_price=exit_price,
                                    shares=remaining_shares,
                                    pnl_pct=pnl_pct, pnl_krw=pnl_krw,
                                    trigger="TRAILING_STOP",
                                    trigger_label_kor=cfg.get("trailing_label", "트레일링 스탑 발동"),
                                    session=session, entry_time_label=entry_time,
                                    cut_time_label=cut_time,
                                    max_pnl=round(max_pnl_pct, 2), min_pnl=round(min_pnl_pct, 2),
                                )
                                return exit_results_list + [final_result]

                    # ── Priority 3: Hard SL floor ────────────────────────────
                    if bar_low <= sl_price:
                        logger.info(
                            f"[IntradayLoop] ❌ 손절 @ {ts_label} | "
                            f"{ai_name} {company}  저가={bar_low:,.0f} <= SL={sl_price:,.0f} | "
                            f"MFE={max_pnl_pct:+.2f}% MAE={min_pnl_pct:+.2f}%"
                        )
                        pnl_pct = round((sl_price - entry_price) / entry_price * 100, 2)
                        pnl_krw = round((sl_price - entry_price) * remaining_shares, 0)
                        return exit_results_list + [ExitResult(
                            ai_name=ai_name, ticker=ticker, company=company,
                            entry_price=entry_price, exit_price=sl_price, shares=remaining_shares,
                            pnl_pct=pnl_pct, pnl_krw=pnl_krw,
                            trigger="STOP_LOSS", trigger_label_kor=cfg["sl_label"],
                            session=session, entry_time_label=entry_time,
                            cut_time_label=cut_time,
                            max_pnl=round(max_pnl_pct, 2), min_pnl=round(min_pnl_pct, 2),
                        )]

                # No TP/SL hit — time-cut at final bar's Close
                final_close = float(session_df["Close"].iloc[-1])
                ts_last     = str(session_df.index[-1])[:16]
                logger.info(
                    f"[IntradayLoop] ⏰ 강제청산 @ {ts_last} | "
                    f"{ai_name} {company}  종가={final_close:,.0f} | "
                    f"MFE={max_pnl_pct:+.2f}% MAE={min_pnl_pct:+.2f}%"
                )
                pnl_pct = round((final_close - entry_price) / entry_price * 100, 2)
                pnl_krw = round((final_close - entry_price) * remaining_shares, 0)
                return exit_results_list + [ExitResult(
                    ai_name=ai_name, ticker=ticker, company=company,
                    entry_price=entry_price, exit_price=final_close, shares=remaining_shares,
                    pnl_pct=pnl_pct, pnl_krw=pnl_krw,
                    trigger="TIME_CUT", trigger_label_kor=cfg["tc_label"],
                    session=session, entry_time_label=entry_time, cut_time_label=cut_time,
                    max_pnl=round(max_pnl_pct, 2), min_pnl=round(min_pnl_pct, 2),
                )]

        # ── No real 1m data — position held open ─────────────────────────────
        logger.info(
            f"[IntradayLoop] {ticker} ({company}) — "
            f"현재 시각 기준 1분봉 데이터가 존재하지 않아 "
            f"장중 동적 청산 평가를 건너뜁니다. (포지션 유지)"
        )
        return []

    # ── Reporting ──────────────────────────────────────────────────────────────

    def _log_portfolio_state(self, session: str) -> None:
        """Log current portfolio state after session — reads from TradingEngine portfolios."""
        logger.info(f"\n  ── [LiveTradingEngine] {session} 세션 후 포트폴리오 현황 ──")
        for ai_name, portfolio in self._engine._portfolio_engines.items():
            pnl  = portfolio.calculate_pnl()
            logger.info(
                f"  [{ai_name:<14}]  "
                f"equity={portfolio.calculate_total_equity():>12,.0f} KRW  "
                f"cash={portfolio.cash:>12,.0f}  "
                f"pnl={pnl['total_pnl_pct']:>+6.2f}%  "
                f"positions={len(portfolio.positions)}"
            )

    def _log_eod_summary(self, results: List[CycleResult]) -> None:
        """End-of-day summary — reads from TradingEngine portfolios for accurate P&L."""
        logger.info("\n" + "═" * 68)
        logger.info("  [LiveTradingEngine] 일일 마감 결산")
        logger.info("═" * 68)

        total_signals   = sum(r.total_signals for r in results)
        total_filled    = sum(r.filled_count   for r in results)
        total_rejected  = sum(r.rejected_count for r in results)

        logger.info(
            f"  세션 수        : {len(results)}\n"
            f"  총 시그널      : {total_signals}\n"
            f"  체결 주문      : {total_filled}\n"
            f"  거부 주문      : {total_rejected}"
        )

        for ai_name, portfolio in self._engine._portfolio_engines.items():
            pnl      = portfolio.calculate_pnl()
            equity   = portfolio.calculate_total_equity()
            holdings = equity - portfolio.cash
            logger.info(
                f"\n  {ai_name}\n"
                f"    총자산     : {equity:>15,.0f} KRW\n"
                f"    현금       : {portfolio.cash:>15,.0f} KRW\n"
                f"    보유주식   : {holdings:>15,.0f} KRW\n"
                f"    총 수익률  : {pnl['total_pnl_pct']:>+14.2f}%\n"
                f"    실현손익   : {pnl['realized_pnl']:>+15,.0f} KRW\n"
                f"    포지션     : {len(portfolio.positions)}건"
            )

        logger.info("\n[LiveTradingEngine] 트레이딩 데이 완료.")

    # ── State accessors ────────────────────────────────────────────────────────

    def portfolio(self, ai_name: str):
        """Return the PortfolioEngine for a specific AI."""
        return self._engine._portfolio_engines.get(ai_name)

    @property
    def all_portfolios(self):
        return dict(self._engine._portfolio_engines)

    @property
    def session_results(self) -> List[CycleResult]:
        return list(self._results)

    def __repr__(self) -> str:
        return (
            f"LiveTradingEngine("
            f"sessions={len(self._results)} | "
            f"broker={self._broker.name} | "
            f"AIs={list(self._engine._portfolio_engines)})"
        )
