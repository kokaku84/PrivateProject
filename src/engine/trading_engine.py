"""
TradingEngine — the main orchestrator.

Enforces the strict 8-step pipeline. Every component has exactly one job
and communicates only through well-defined data contracts.

PIPELINE (one call to run_cycle() executes all 8 steps in order):

    Step 1  MarketDataEngine.refresh()
            → market_data: {ticker: DataFrame}
            → global_ctx:  GlobalMarketContext

    Step 2  AI Agents generate signals
            Each AITrader.generate_signals(session, global_ctx, market_data)
            → signals_by_ai: {ai_name: List[Signal]}
            → drama_events:  {ai_name: DramaEvent}
            RULE: Agents ONLY produce Signal objects. They never call
                  PortfolioEngine, OrderManager, or ExecutionEngine.

    Step 3  SignalAggregator combines signals
            Aggregator.process(all_signals, session, drama_events)
            → aggregated_df: DataFrame  [ticker, final_score, ...]
            RULE: Aggregator ONLY merges signals. It never executes orders.

    Step 4  Build AIDecisions from aggregated output
            Converts DataFrame rows to AIDecision objects with price + metadata.
            → decisions: List[AIDecision]

    Step 5  RiskManager pre-trade validation
            Called INSIDE ExecutionEngine.execute() per decision.
            Enforces: min_confidence, max_position, cash reserve, drawdown limits.
            RULE: RiskManager reads PortfolioEngine. Never writes to it.

    Step 6  PortfolioEngine checks exposure
            Read-only pass — inside RiskManager during step 5.
            RULE: PortfolioEngine is written to ONLY by ExecutionEngine.

    Step 7  ExecutionEngine creates + routes orders
            ExecutionEngine.execute_session(decisions, session)
            → results: List[ExecutionResult]
            Each result: order created → FakeBroker fills → portfolio updated.

    Step 8  DramaNarrator generates narrative output
            Reads results + portfolio snapshots. Writes to console + file.
            RULE: DramaNarrator never modifies any trading state.

BOUNDARY RULES (enforced by architecture, not runtime checks):
    ┌──────────────────┬────────────────────────────────────┐
    │ Component        │ Only allowed to...                 │
    ├──────────────────┼────────────────────────────────────┤
    │ AI Agents        │ Produce Signal objects              │
    │ Aggregator       │ Merge signals → aggregated_df       │
    │ RiskManager      │ Read PortfolioEngine state          │
    │ PortfolioEngine  │ Track positions (written by Exec)   │
    │ ExecutionEngine  │ Write to PortfolioEngine            │
    │ FakeBroker       │ Simulate fills                      │
    │ DramaNarrator    │ Read results and produce output     │
    └──────────────────┴────────────────────────────────────┘
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from src.config import settings
from src.core.ai_trader import AITrader, AI_DRAMA_CONFIG
from src.core.base_strategy import Signal
from src.core.execution.ai_decision import AIDecision
from src.core.execution.execution_engine import ExecutionEngine, ExecutionResult
from src.core.execution.order_manager import OrderManager
from src.core.execution.portfolio_engine import PortfolioEngine, Position
from src.data.database_manager import db_manager
from src.core.execution.risk_manager import RiskManager
from src.core.execution.brokers.paper_broker import PaperBroker
from src.data.live_radar import LiveRadar
from src.engine.market_data_engine import MarketDataEngine
from src.engine.drama_narrator import DramaNarrator
# TradeDecisionEngine removed — waterfall logic lives in _step4_build_decisions
from src.strategies.emotional import EmotionalAI
from src.strategies.statistical import StatisticalAI
from src.strategies.swing import SwingAI
from src.utils.logger import logger


# ---------------------------------------------------------------------------
# FakeBroker — named alias for the architecture diagram
# ---------------------------------------------------------------------------

class FakeBroker(PaperBroker):
    """
    FakeBroker = PaperBroker under a name that matches the architecture spec.

    In the pipeline: ExecutionEngine calls _paper_fill() → logged as FakeBroker fills.
    execute_order() is also available for the LiveTradingEngine's direct order path.
    In production: swap this class for KISBroker, KiwoomBroker, etc.
    """

    name    = "FakeBroker"
    is_live = False

    def execute_order(self, ticker: str, side: str, shares: float, price: float) -> dict:
        """Named entry point. Delegates to PaperBroker.submit_order()."""
        fill = self.submit_order(ticker=ticker, side=side, shares=shares, price=price)
        return {
            "ticker":       ticker,
            "side":         side,
            "shares":       fill.filled_shares,
            "price":        fill.filled_price,
            "value":        fill.filled_value,
            "status":       fill.status.value,
            "commission":   fill.commission,
            "order_id":     fill.broker_order_id,
        }


# ---------------------------------------------------------------------------
# CycleResult — what one run_cycle() returns
# ---------------------------------------------------------------------------

@dataclass
class CycleResult:
    """
    Complete record of one trading cycle.

    Returned by TradingEngine.run_cycle().  Read by DramaNarrator and
    any downstream reporting tools.  Never modifies trading state.
    """
    session:             str
    timestamp:           str
    signals_by_ai:       Dict[str, List[Signal]]
    aggregated_df:       pd.DataFrame
    decisions:           List[AIDecision]
    results:             List[ExecutionResult]
    portfolio_snapshots: Dict[str, dict]
    drama_narrative:     str = ""

    @property
    def filled_count(self) -> int:
        return sum(1 for r in self.results if r.success)

    @property
    def rejected_count(self) -> int:
        return sum(1 for r in self.results if not r.success)

    @property
    def total_signals(self) -> int:
        return sum(len(sigs) for sigs in self.signals_by_ai.values())

    def summary(self) -> str:
        return (
            f"CycleResult({self.session} | "
            f"signals={self.total_signals} | "
            f"decisions={len(self.decisions)} | "
            f"filled={self.filled_count} | "
            f"rejected={self.rejected_count})"
        )


# ---------------------------------------------------------------------------
# TradingEngine
# ---------------------------------------------------------------------------

class TradingEngine:
    """
    Main orchestrator for the AI Hedge Fund trading pipeline.

    Creates and owns all components. Enforces the 8-step pipeline.
    One instance per run.  Call run_cycle() for each session.

    Example:
        engine = TradingEngine()
        result = engine.run_cycle("MORNING")
        result = engine.run_cycle("AFTERNOON")
    """

    def __init__(self):
        logger.info("=" * 68)
        logger.info("  [TradingEngine] AI 헤지펀드 엔진 초기화 중...")
        logger.info("=" * 68)

        # ── Layer 1: Market Data ───────────────────────────────────────────
        self.market_data_engine = MarketDataEngine()

        # ── Layer 2: AI Agents ─────────────────────────────────────────────
        # Each AITrader wraps a strategy with its own capital slice + risk engine.
        # AI agents ONLY produce Signal objects — they never touch the portfolio.
        self.agents: List[AITrader] = [
            AITrader(EmotionalAI(),   settings.TOTAL_CAPITAL),
            AITrader(StatisticalAI(), settings.TOTAL_CAPITAL),
            AITrader(SwingAI(),       settings.TOTAL_CAPITAL),
        ]

        # ── Layer 3.5: Trade Decision Engine ───────────────────────────────
        # Fans aggregated tickers out to ALL AI accounts independently.
        # Each AI gets its own AIDecision per approved ticker (if score ≥ threshold).
        # Waterfall logic is in _step4_build_decisions — no separate engine needed

        # ── Layer 4: Risk Manager ──────────────────────────────────────────
        # Pre-trade validation gate. Reads PortfolioEngine; never writes to it.
        # MIN_TRADE_AMOUNT deleted — natural rejection when qty == 0.
        self.risk_manager = RiskManager()

        # ── Layer 5: Portfolio Engine (one per AI) ─────────────────────────
        # Single source of truth for positions. Written ONLY by ExecutionEngine.
        self._portfolio_engines: Dict[str, PortfolioEngine] = {}

        # ── 멱등성(Idempotency) 체크 — 당일 재실행 감지 ────────────────────
        _today = datetime.date.today().isoformat()
        _is_rerun = db_manager.has_trades_today(_today)

        # 오늘 이미 청산된 ticker를 AI별로 미리 수집 (delete 전에 읽어야 함)
        # trade_pairs 기반: 완료된 SELL만 카운트 (trade_history의 phantom sell 방지)
        _today_sells: dict = {}
        if _is_rerun:
            _today_sells = db_manager.get_today_confirmed_sells(_today)
            deleted = db_manager.delete_trades_today(_today)
            logger.info(
                f"[DB] ⚠️  오늘({_today}) 재실행 감지 — "
                f"오늘 매매 기록 {deleted}건 삭제 후 BOD 스냅샷으로 롤백합니다."
            )
        # ────────────────────────────────────────────────────────────────────

        for agent in self.agents:
            portfolio = PortfolioEngine(initial_capital=settings.CAPITAL_PER_AI, owner=agent.name)

            if _is_rerun:
                # ── 재실행: BOD 스냅샷(오늘 첫 거래 전 상태)으로 롤백 ────
                snapshot = db_manager.load_daily_snapshot(_today, agent.name)
                if snapshot is not None:
                    portfolio._cash         = snapshot["cash"]
                    portfolio._realized_pnl = snapshot["realized_pnl"]
                    portfolio._peak_equity  = snapshot["peak_equity"]
                    logger.info(
                        f"[DB] {agent.name} BOD 롤백: "
                        f"현금={snapshot['cash']:,.0f} KRW, "
                        f"누적손익={snapshot['realized_pnl']:,.0f} KRW"
                    )
                else:
                    logger.warning(
                        f"[DB] {agent.name} BOD 스냅샷 없음 — 초기 자본 {settings.CAPITAL_PER_AI:,.0f} KRW로 시작"
                    )
                # 포지션 롤백: 현재 positions 지우고 BOD 스냅샷 포지션으로 복원
                # 단, 오늘 이미 청산된 종목은 재복원하지 않음 (중복 청산 방지)
                already_sold = _today_sells.get(agent.name, set())
                db_manager.clear_positions_for(agent.name)
                for ticker, shares, avg_price in db_manager.load_daily_position_snapshots(_today, agent.name):
                    if ticker in already_sold:
                        logger.info(
                            f"[DB] {agent.name} {ticker} — 오늘 이미 청산됨, BOD 복원 스킵 (중복청산 방지)"
                        )
                        continue
                    portfolio._positions[ticker] = Position(
                        ticker=ticker, shares=shares,
                        avg_price=avg_price, market_price=avg_price,
                    )
                    db_manager.upsert_position(agent.name, ticker, shares, avg_price)
                if portfolio._positions:
                    logger.info(f"[DB] {agent.name} 포지션 롤백: {list(portfolio._positions.keys())}")

            else:
                # ── 첫 실행: DB에서 이전 EOD 상태 로드 ─────────────────────
                wallet = db_manager.load_wallet(agent.name)
                if wallet is not None:
                    portfolio._cash         = wallet["cash"]
                    portfolio._realized_pnl = wallet["realized_pnl"]
                    portfolio._peak_equity  = wallet["peak_equity"]
                    logger.info(
                        f"[DB] {agent.name} 잔고 복원: "
                        f"현금={wallet['cash']:,.0f} KRW, "
                        f"누적손익={wallet['realized_pnl']:,.0f} KRW"
                    )
                else:
                    logger.info(
                        f"[DB] {agent.name} 최초 실행 — 초기 자본 {settings.CAPITAL_PER_AI:,.0f} KRW 사용"
                    )
                for ticker, shares, avg_price in db_manager.load_positions(agent.name):
                    portfolio._positions[ticker] = Position(
                        ticker=ticker, shares=shares,
                        avg_price=avg_price, market_price=avg_price,
                    )
                if portfolio._positions:
                    logger.info(f"[DB] {agent.name} 포지션 복원: {list(portfolio._positions.keys())}")

                # 오늘 BOD 스냅샷 저장 (첫 거래 전 상태 보존)
                db_manager.save_daily_snapshot(
                    _today, agent.name,
                    portfolio._cash, portfolio._realized_pnl, portfolio._peak_equity,
                )
                for ticker, pos in portfolio._positions.items():
                    db_manager.save_daily_position_snapshot(
                        _today, agent.name, ticker, pos.shares, pos.avg_price,
                    )
                logger.info(f"[DB] {agent.name} BOD 스냅샷 저장 완료 ({_today})")

            portfolio.attach_db(db_manager)
            # ──────────────────────────────────────────────────────────────────

            self._portfolio_engines[agent.name] = portfolio
            agent.portfolio_engine = portfolio   # attach for P&L tracking

        # ── Layer 6: Order Manager ─────────────────────────────────────────
        self.order_manager = OrderManager()

        # ── Layer 7: Execution Engine + FakeBroker ─────────────────────────
        # ExecutionEngine routes decisions through RiskManager → OrderManager
        # → paper fill → PortfolioEngine.
        # FakeBroker is the explicit BrokerAdapter (real broker replaces this).
        self.fake_broker = FakeBroker(
            initial_capital = settings.TOTAL_CAPITAL,
            slippage_bps    = 5.0,
        )
        self.execution_engine = ExecutionEngine(
            order_manager = self.order_manager,
            risk_manager  = self.risk_manager,
        )
        for ai_name, portfolio in self._portfolio_engines.items():
            self.execution_engine.register_portfolio(ai_name, portfolio)

        # ── Layer 8: Drama Narrator ────────────────────────────────────────
        # Reads results and portfolio state. Never modifies trading state.
        self.drama_narrator = DramaNarrator()

        # ── LiveRadar (AFTERNOON 네이버 조건검색 스크래퍼) ─────────────────
        self._live_radar = LiveRadar(delay_sec=0.4)

        self._log_cast()

    # ── Primary interface ──────────────────────────────────────────────────────

    def run_cycle(self, session: str = "MORNING") -> CycleResult:
        """
        Execute one full trading cycle.

        Pipeline steps execute in strict order:
            1 → MarketDataEngine
            2 → AI Agents (signals only)
            3 → SignalAggregator (merge only)
            4 → Build AIDecisions
            5 → RiskManager (inside ExecutionEngine)
            6 → PortfolioEngine (read-only check inside RiskManager)
            7 → ExecutionEngine + FakeBroker (write to PortfolioEngine)
            8 → DramaNarrator (read only)
        """
        logger.info(f"\n{'─' * 68}")
        logger.info(f"  [TradingEngine] {session} 사이클 시작")
        logger.info(f"{'─' * 68}")

        timestamp = datetime.datetime.now().isoformat(timespec="seconds")

        # ── STEP 1: Fetch market data ──────────────────────────────────────
        market_data, global_ctx = self._step1_fetch_market_data(session)

        # ── STEP 1b: LiveRadar (AFTERNOON only) ───────────────────────────
        # 네이버 조건검색 9개 URL 스크래핑 → AI별 핫 티커 수집
        # → 유니버스 확장 + 각 AI 전략에 +20점 가산점 주입
        self._step1b_live_radar(session, market_data, global_ctx)

        # ── STEP 2: AI Agents generate signals ────────────────────────────
        signals_by_ai, drama_events = self._step2_generate_signals(
            market_data, global_ctx, session
        )

        # ── STEP 4: Build AIDecisions (each AI picks its own #1 signal) ───
        aggregated_df = pd.DataFrame()   # kept in CycleResult for compat only
        decisions = self._step4_build_decisions(
            signals_by_ai, market_data, session
        )

        # ── STEP 5-7: ExecutionEngine (Risk → Portfolio → FakeBroker fill) ─
        results = self._step5_7_execute(decisions, session, market_data=market_data)

        # Update market prices in all portfolios after execution
        self._update_portfolio_prices(market_data)

        # ── STEP 8: Drama narrative ────────────────────────────────────────
        portfolio_snapshots = self._get_portfolio_snapshots()
        narrative = self._step8_narrate(
            session, signals_by_ai, results, portfolio_snapshots
        )

        cycle_result = CycleResult(
            session             = session,
            timestamp           = timestamp,
            signals_by_ai       = signals_by_ai,
            aggregated_df       = aggregated_df,
            decisions           = decisions,
            results             = results,
            portfolio_snapshots = portfolio_snapshots,
            drama_narrative     = narrative,
        )

        logger.info(f"  [TradingEngine] {cycle_result.summary()}")
        return cycle_result

    # ── Pipeline steps ─────────────────────────────────────────────────────────

    def _step1_fetch_market_data(self, session: str):
        """
        Step 1 — MarketDataEngine.
        Fetches OHLCV data + builds GlobalMarketContext.
        No signals, no opinions — pure data.
        """
        logger.info(f"[Step 1] MarketDataEngine: {session} 시장 데이터 수집 중...")
        market_data, global_ctx = self.market_data_engine.refresh(session)
        logger.info(
            f"[Step 1] 완료 — {len(market_data)}개 종목 | "
            f"글로벌 지수={global_ctx.global_index:.3f}"
        )
        return market_data, global_ctx

    def _step1b_live_radar(
        self,
        session:     str,
        market_data: Dict[str, pd.DataFrame],
        global_ctx,
    ) -> None:
        """
        Step 1b — LiveRadar (AFTERNOON 전용).

        1. 네이버 금융 조건검색 9개 URL 스크래핑 → AI별 핫 티커 세트
        2. 신규 티커 OHLCV 추가 수집 → market_data 확장
        3. 하락장(global_index < 0.40) 감지 시 인버스 ETF를
           EmotionalAI·StatisticalAI 레이더에 강제 편입 (SwingAI 제외)
        4. 각 AI 전략에 set_radar_tickers() 주입 → 채점 시 +20점 가산
        """
        if session != "AFTERNOON":
            # MORNING은 레이더 없음 — 빈 set 초기화만
            for agent in self.agents:
                if hasattr(agent.strategy, "set_radar_tickers"):
                    agent.strategy.set_radar_tickers(set())
            return

        logger.info("[Step 1b] LiveRadar 캐시 로드 (AFTERNOON) — refresh()에서 선행 수집됨")
        # market_data_engine.refresh("AFTERNOON")에서 이미 LiveRadar를 수집·캐시했음.
        # 여기서 다시 HTTP 호출하지 않고 캐시된 결과를 재사용한다 (이중 호출 방지).
        radar_result: Dict[str, set] = dict(self.market_data_engine.last_radar_result)

        if not radar_result:
            # 캐시가 비어있을 때 (offline / refresh 실패) → 직접 시도
            try:
                logger.info("[Step 1b] 캐시 없음 — LiveRadar 직접 스크래핑 시도")
                radar_result = self._live_radar.fetch_all()
                _radar_all   = set().union(*radar_result.values())
                _new_tickers = [
                    t for t in _radar_all
                    if t not in market_data and re.match(r"^\d{6}$", t)
                ]
                if _new_tickers:
                    _extra = self.market_data_engine.fetch_additional(_new_tickers)
                    market_data.update(_extra)
            except Exception as exc:
                logger.warning(f"[Step 1b] LiveRadar 직접 스크래핑 실패: {exc} — 레이더 없이 진행")

        logger.info(f"[Step 1b] LiveRadar 완료 — 유니버스 {len(market_data)}종목")

        # 하락장: 인버스 ETF → EmotionalAI + StatisticalAI 레이더 편입 (SwingAI 제외)
        if global_ctx is not None and global_ctx.global_index < 0.90:
            from src.data.dynamic_universe import INVERSE_ETFS
            _inv = set(INVERSE_ETFS.keys())
            for _ai_name in ("EmotionalAI", "StatisticalAI"):
                radar_result[_ai_name] = radar_result.get(_ai_name, set()) | _inv
            logger.info(
                f"[Step 1b] 하락장 (global_index={global_ctx.global_index:.3f}) "
                f"— 인버스 ETF {len(_inv)}종목 → EmotionalAI·StatisticalAI 편입 (SwingAI 제외)"
            )

        # 각 AI 전략에 레이더 티커 주입
        for agent in self.agents:
            _r = radar_result.get(agent.name, set())
            if hasattr(agent.strategy, "set_radar_tickers"):
                agent.strategy.set_radar_tickers(_r)
            if _r:
                logger.info(f"[Step 1b] {agent.name} 레이더 {len(_r)}종목 주입")

    def _step2_generate_signals(
        self,
        market_data: Dict[str, pd.DataFrame],
        global_ctx,
        session: str,
    ) -> tuple:
        """
        Step 2 — AI Agents.
        Each agent scores every ticker independently and returns Signal objects.
        Agents NEVER call ExecutionEngine, PortfolioEngine, or OrderManager.

        체급(Tier) 필터: 각 AI의 total_equity에 맞는 주가/시총 기준으로
        market_data를 사전 필터링한 뒤 해당 AI에만 전달.
        """
        logger.info("[Step 2] AI 에이전트: 시그널 생성 중...")

        from src.core.universe_filter import (
            filter_by_tier, filter_emotional_hype, filter_min_liquidity,
            filter_restricted_products,
        )

        # KRX-only guard: strip any non-6-digit tickers before passing to agents
        krx_market_data = {
            t: df for t, df in market_data.items()
            if re.match(r"^\d{6}$", str(t))
        }
        blocked = set(market_data) - set(krx_market_data)
        if blocked:
            logger.info(f"[Step 2] KRX 가드: 비KRX 종목 {len(blocked)}개 차단 — {sorted(blocked)}")

        # 규제 제한 상품 차단: 레버리지/인버스 ETF (사전 교육 이수 + 기본예탁금 요건)
        krx_market_data = filter_restricted_products(krx_market_data)

        # 시총 데이터 — universe_filter에서 체급 필터링에 사용
        market_caps = self.market_data_engine.get_market_caps()

        signals_by_ai: Dict[str, List[Signal]] = {}
        drama_events:  dict = {}

        for agent in self.agents:
            agent.reset_cycle()

            # ── 체급 필터: AI 총자산 → 주가/시총 기준 universe 격상 ──────────────
            portfolio    = self._portfolio_engines.get(agent.name)
            total_equity = portfolio.calculate_total_equity() if portfolio else settings.CAPITAL_PER_AI

            ai_data = filter_by_tier(
                ai_name      = agent.name,
                market_data  = krx_market_data,
                market_caps  = market_caps,
                total_equity = total_equity,
            )

            # ── AI 성향별 추가 필터 ────────────────────────────────────────────────
            if agent.name == "EmotionalAI":
                # 야수의 심장: 체급 필터 통과 종목 중 거래대금 상위 10% (불기둥)만
                hot = filter_emotional_hype(ai_data, top_pct=0.10)
                if hot:
                    ai_data = {t: df for t, df in ai_data.items() if t in hot}
                    logger.info(
                        f"[Step 2] EmotionalAI 불기둥 필터: "
                        f"거래대금 상위 10% → {len(ai_data)}종목"
                    )
            else:
                # StatisticalAI / SwingAI: 최소 유동성(평균 거래대금 1억/일) → 관리/환기 종목 제거
                ai_data = filter_min_liquidity(ai_data, min_avg_turnover_krw=100_000_000)

            # 필터 후 universe가 비어있으면 전체(tier 필터 후)로 안전 폴백
            if not ai_data:
                logger.warning(
                    f"[Step 2] {agent.name} 필터 후 유니버스 0종목 "
                    f"— 체급 필터 통과 전체로 폴백"
                )
                ai_data = {
                    t: df for t, df in krx_market_data.items()
                    if re.match(r"^\d{6}$", str(t))
                }

            signals, drama_event = agent.generate_signals(
                session      = session,
                context      = global_ctx,
                market_data  = ai_data,
            )
            signals_by_ai[agent.name] = signals
            if drama_event is not None:
                drama_events[agent.name] = drama_event
            logger.info(
                f"[Step 2]   {agent.name}: {len(ai_data)}종목 사냥터 | "
                f"{len(signals)}개 시그널 | 최상위={self._top_ticker(signals)}"
            )

        total = sum(len(s) for s in signals_by_ai.values())
        logger.info(f"[Step 2] 완료 — {len(self.agents)}개 에이전트, 총 {total}개 시그널")
        return signals_by_ai, drama_events

    # KRX 6-digit ticker guard
    _KRX_RE = re.compile(r"^\d{6}$")

    def _step4_build_decisions(
        self,
        signals_by_ai:  Dict[str, List[Signal]],
        market_data:    Dict[str, pd.DataFrame],
        session:        str,
    ) -> List[AIDecision]:
        """
        HARD FIX 2: Each AI executes its OWN #1 signal independently.

        The aggregated_df (from Step 3) is kept for narrative/logging but is NOT
        used to route trades.  Each AI looks at its own raw signal list, picks the
        ticker it scored highest, and allocates 100% of its available cash to that
        single position.  All three AIs act completely independently — they may buy
        different tickers, same tickers, or nothing if cash is too low.
        """
        logger.info("[Step 4] 독립 매매 — 각 AI 자신의 최상위 시그널 실행 중...")

        prices      = self.market_data_engine.get_current_prices(market_data)
        # MORNING BUY: use today's actual open price instead of prev-close.
        # today_opens is populated by DataLoader before it drops the partial today-bar.
        # Falls back to prev-close if today's open isn't available (data delay or post-market run).
        today_opens = self.market_data_engine.get_today_opens() if session == "MORNING" else {}
        decisions: List[AIDecision] = []

        for ai_name, signals in signals_by_ai.items():
            # Filter to valid KRX 6-digit tickers only
            valid = [s for s in signals if self._KRX_RE.match(str(s.ticker))]
            if not valid:
                logger.debug(f"[Step 4] {ai_name}: 유효한 KRX 시그널 없음")
                continue

            # Sort by score descending — try each in order until one is affordable
            ranked = sorted(valid, key=lambda s: s.normalized_score, reverse=True)

            portfolio = self._portfolio_engines.get(ai_name)
            if portfolio is None:
                continue

            # 슬리피지 팩터: _paper_fill 티어와 동일 (포지션 사이즈 초과 방지)
            # price < 1,000 → 1.5%  /  < 5,000 → 0.5%  /  ≥ 5,000 → 0.1%
            def _slip(price: float) -> float:
                if price < 1_000:
                    return 1.015
                elif price < 5_000:
                    return 1.005
                return 1.001

            # ── SwingAI: 최대 3슬롯 멀티 진입 ────────────────────────────────
            # 현재 보유 포지션 수를 확인해 빈 슬롯만큼 추가 매수 시도.
            # 조건에 맞는 종목이 없으면 해당 슬롯은 pass.
            if ai_name == "SwingAI":
                _SWING_MAX_POSITIONS = 3
                current_positions  = len(portfolio.positions)
                empty_slots        = max(0, _SWING_MAX_POSITIONS - current_positions)
                total_equity       = portfolio.calculate_total_equity()
                slot_budget        = total_equity / float(_SWING_MAX_POSITIONS)
                remaining_cash     = portfolio.cash
                selected_tickers   = set(portfolio.positions.keys())  # 이미 보유 중

                if empty_slots == 0:
                    logger.debug(f"[Step 4] SwingAI: 3슬롯 모두 채워짐 — 신규 매수 패스")
                    continue

                filled_slots = 0
                for candidate in ranked:
                    if filled_slots >= empty_slots:
                        break
                    t = candidate.ticker
                    if t in selected_tickers:
                        continue  # 이미 보유 또는 이번 사이클에 이미 선택된 종목 스킵
                    prev_close = prices.get(t, 0.0)
                    if prev_close <= 0:
                        continue
                    p = today_opens.get(t, prev_close)
                    trade_budget = min(remaining_cash, slot_budget)
                    q = int(trade_budget // (p * _slip(p)))
                    if q < 1:
                        continue
                    score      = float(candidate.normalized_score)
                    confidence = float(getattr(candidate, "confidence", 0.5))
                    reason     = getattr(candidate, "reason", "") or f"Score {score:.0f}/100"
                    sector     = settings.KR_SECTOR_MAP.get(t, "UNKNOWN")
                    company    = settings.KR_COMPANY_NAMES.get(t, t)
                    drama_ev   = getattr(candidate, "drama_event_label", "NONE")
                    decisions.append(AIDecision(
                        ai_name=ai_name, action="BUY", ticker=t,
                        price=p, shares=float(q), allocated_amount=float(q) * p,
                        confidence=confidence, session=session, reason=reason,
                        dialogue="", score=score, drama_event=drama_ev,
                        sector=sector, company_name=company,
                    ))
                    logger.info(
                        f"[Step 4]   SwingAI → {company} ({t})  "
                        f"수량={q}주 @ {p:,.0f} KRW | 점수={score:.1f} "
                        f"| 슬롯 {current_positions + filled_slots + 1}/{_SWING_MAX_POSITIONS} "
                        f"| 예산 {trade_budget:,.0f} KRW"
                    )
                    selected_tickers.add(t)
                    remaining_cash -= float(q) * p
                    filled_slots   += 1

                if filled_slots == 0:
                    logger.info(f"[Step 4] SwingAI: 빈 슬롯 {empty_slots}개 있으나 조건 충족 종목 없음 — 패스")
                continue  # SwingAI 처리 완료 — 아래 단일 결정 로직 스킵

            # ── 기타 AI: 기존 단일 결정 로직 ─────────────────────────────────
            top_signal    = None
            ticker        = None
            price         = 0.0
            qty           = 0
            skipped_count = 0
            trade_budget  = portfolio.cash

            for candidate in ranked:
                t = candidate.ticker
                prev_close = prices.get(t, 0.0)
                if prev_close <= 0:
                    continue
                p = today_opens.get(t, prev_close)
                q = int(trade_budget // (p * _slip(p)))
                if q >= 1:
                    top_signal = candidate
                    ticker     = t
                    price      = p
                    qty        = q
                    break
                else:
                    skipped_count += 1

            if skipped_count:
                logger.debug(
                    f"[Step 4] {ai_name}: 잔고 부족({portfolio.cash:,.0f} KRW)으로 "
                    f"{skipped_count}개 종목 스킵"
                )

            if top_signal is None:
                logger.warning(f"[Step 4] {ai_name}: 매수 가능한 종목 없음 — 건너뜀")
                continue

            score      = float(top_signal.normalized_score)
            confidence = float(getattr(top_signal, "confidence", 0.5))
            reason     = getattr(top_signal, "reason",   "") or f"Score {score:.0f}/100"
            dialogue   = ""
            sector     = settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN")
            company    = settings.KR_COMPANY_NAMES.get(ticker, ticker)
            drama_ev   = getattr(top_signal, "drama_event_label", "NONE")

            decisions.append(AIDecision(
                ai_name          = ai_name,
                action           = "BUY",
                ticker           = ticker,
                price            = price,
                shares           = float(qty),
                allocated_amount = float(qty) * price,
                confidence       = confidence,
                session          = session,
                reason           = reason,
                dialogue         = dialogue,
                score            = score,
                drama_event      = drama_ev,
                sector           = sector,
                company_name     = company,
            ))
            logger.info(
                f"[Step 4]   {ai_name} → {company} ({ticker})  "
                f"수량={qty}주 @ {price:,.0f} KRW | 점수={score:.1f}"
            )

        logger.info(
            f"[Step 4] 완료 — {len(decisions)}건 독립 매매 결정 "
            f"(AI별 1건, 어그리게이터 미경유)"
        )
        return decisions

    def _step5_7_execute(
        self,
        decisions:   List[AIDecision],
        session:     str,
        market_data: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> List[ExecutionResult]:
        """
        Steps 5-7 — ExecutionEngine pipeline (RiskManager + PortfolioEngine + FakeBroker).

        Each decision flows through:
            RiskManager.validate()           (Step 5: pre-trade risk check)
            PortfolioEngine read-only check  (Step 6: inside RiskManager)
            OrderManager.create_order()      (order lifecycle)
            FakeBroker._paper_fill()         (Step 7: simulated fill + dynamic slippage)
            PortfolioEngine._apply_buy()     (Step 7: write position)

        market_data is passed for the liquidity cap check in execute_session().
        ExecutionEngine is the ONLY component that calls PortfolioEngine write methods.
        """
        logger.info(f"[Step 5-7] ExecutionEngine: {len(decisions)}건 결정 라우팅 중...")
        results = self.execution_engine.execute_session(decisions, session, market_data=market_data)
        filled  = sum(1 for r in results if r.success)
        logger.info(f"[Step 5-7] 완료 — {filled}/{len(results)}건 체결")
        return results

    def _step8_narrate(
        self,
        session:             str,
        signals_by_ai:       Dict[str, List[Signal]],
        results:             List[ExecutionResult],
        portfolio_snapshots: Dict[str, dict],
    ) -> str:
        """
        Step 8 — DramaNarrator.
        Reads results and portfolio state. Produces drama output.
        NEVER modifies any trading state.
        """
        logger.info("[Step 8] DramaNarrator: 내러티브 생성 중...")
        narrative = self.drama_narrator.narrate_session(
            session             = session,
            signals_by_ai       = signals_by_ai,
            results             = results,
            portfolio_snapshots = portfolio_snapshots,
        )
        return narrative

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _update_portfolio_prices(self, market_data: Dict[str, pd.DataFrame]) -> None:
        """Push latest prices into all PortfolioEngines for P&L accuracy."""
        prices = self.market_data_engine.get_current_prices(market_data)
        for portfolio in self._portfolio_engines.values():
            portfolio.update_market_prices(prices)

    def _get_portfolio_snapshots(self) -> Dict[str, dict]:
        """Collect read-only portfolio snapshots for reporting."""
        return {
            ai_name: portfolio.get_portfolio_snapshot()
            for ai_name, portfolio in self._portfolio_engines.items()
        }

    @staticmethod
    def _extract_primary_ai(contributors: str) -> str:
        """Parse 'EmotionalAI:82|StatisticalAI:71' → AI with highest score."""
        if not contributors or contributors in ("—", "AGGREGATED"):
            return ""
        best_ai, best_score = "", -1.0
        for part in contributors.split("|"):
            if ":" not in part:
                continue
            ai_name, score_str = part.rsplit(":", 1)
            try:
                score = float(score_str)
                if score > best_score:
                    best_score, best_ai = score, ai_name.strip()
            except ValueError:
                continue
        return best_ai

    @staticmethod
    def _top_ticker(signals: List[Signal]) -> str:
        if not signals:
            return "—"
        top = max(signals, key=lambda s: s.normalized_score)
        return f"{top.ticker}({top.normalized_score:.0f})"

    @staticmethod
    def _default_dialogue(ai_name: str, score: float) -> str:
        defaults = {
            "EmotionalAI":   "뉴스 흐름이 좋다. 오늘은 들어가보자.",
            "StatisticalAI": "모델 확률 양수. 기대값 확인. 진입.",
            "SwingAI":       "추세 유지. 스윙 포지션 진입.",
        }
        return defaults.get(ai_name, f"Signal score {score:.0f}. Entering.")

    def _log_cast(self) -> None:
        logger.info(
            f"\n[TradingEngine] Cast assembled:\n"
            + "\n".join(
                f"  {a.name:<18}  capital={settings.TOTAL_CAPITAL * AI_DRAMA_CONFIG[a.name]['capital_fraction']:>12,.0f}"
                f"  ({AI_DRAMA_CONFIG[a.name]['capital_fraction']:.0%})  "
                f"personality: {AI_DRAMA_CONFIG[a.name]['personality']}"
                for a in self.agents
            )
            + f"\n  FakeBroker:         slippage=5bps  mode=PAPER\n"
            + f"  MarketDataEngine:   {len(self.market_data_engine.universe)} tickers\n"
        )

    def __repr__(self) -> str:
        return (
            f"TradingEngine("
            f"agents={[a.name for a in self.agents]} | "
            f"broker={self.fake_broker.name} | "
            f"tickers={len(self.market_data_engine.universe)})"
        )
