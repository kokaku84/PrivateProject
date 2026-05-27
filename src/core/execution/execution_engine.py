"""
ExecutionEngine — orchestrator of the full trade execution pipeline.

Execution flow for every AIDecision:
    AIDecision
        → RiskManager.validate()          (pre-trade checks)
        → OrderManager.create_order()     (register pending order)
        → _paper_fill() / broker.submit() (price simulation or real API)
        → OrderManager.fill_order()       (mark FILLED with actual price)
        → PortfolioEngine._apply_buy/sell (update capital + positions)
        → TradeLogger.log_trade()         (narrative output)
        → return ExecutionResult

CRITICAL RULES:
  1. AI agents never call this class directly. Scheduler calls execute_session().
  2. ExecutionEngine is the ONLY caller of PortfolioEngine write methods.
  3. RiskManager is called BEFORE OrderManager — no order is created for rejected trades.
  4. Paper fill includes configurable slippage for realism.
  5. Broker integration: swap _paper_fill() with a real BrokerClient call.
"""

from __future__ import annotations

import datetime
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, TYPE_CHECKING

import pandas as pd

from src.config import settings
from src.core.execution.ai_decision import AIDecision
from src.core.execution.order_manager import Order, OrderManager, OrderStatus
from src.core.execution.portfolio_engine import PortfolioEngine
from src.core.execution.risk_manager import RiskManager, RiskCheckResult
from src.utils.logger import logger

# 세션 내 1m 시가 in-memory 캐시 — 같은 날 같은 종목 재호출 시 yfinance 생략
_1M_OPEN_CACHE: Dict[str, float] = {}   # key: "YYYYMMDD:ticker"

if TYPE_CHECKING:
    from src.core.execution.trade_logger import TradeLogger


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

@dataclass
class ExecutionResult:
    """
    Result of one AIDecision execution attempt.

    success=True:  order was filled, portfolio updated.
    success=False: order was rejected (risk check or broker); no portfolio change.
    """
    decision:          AIDecision
    success:           bool
    order:             Optional[Order]    = None
    rejection_reason:  str               = ""
    filled_price:      float             = 0.0
    filled_shares:     float             = 0.0
    portfolio_snapshot: dict             = field(default_factory=dict)

    @property
    def fill_value(self) -> float:
        return self.filled_price * self.filled_shares

    def to_dict(self) -> dict:
        return {
            "success":          self.success,
            "decision":         self.decision.to_dict(),
            "order_id":         self.order.order_id if self.order else None,
            "filled_price":     round(self.filled_price, 2),
            "filled_shares":    round(self.filled_shares, 4),
            "fill_value":       round(self.fill_value, 2),
            "rejection_reason": self.rejection_reason,
        }


# ---------------------------------------------------------------------------
# ExecutionEngine
# ---------------------------------------------------------------------------

class ExecutionEngine:
    """
    Central execution orchestrator — routes AIDecisions through the full pipeline.

    Holds a registry of PortfolioEngines (one per AI trader).
    Shared OrderManager and RiskManager are injected at construction.

    Usage:
        engine = ExecutionEngine(order_manager, risk_manager)
        engine.register_portfolio("EmotionalAI", portfolio_engine)

        # Scheduler calls this after RiskEngineV2 produces portfolio_df:
        results = engine.execute_session(decisions, session)

    Paper trading (default):
        _paper_fill() simulates fills with configurable slippage.

    Real broker integration:
        Subclass and override _submit_to_broker(), or inject a BrokerClient.
        The rest of the pipeline (risk check, order lifecycle, portfolio update) is unchanged.
    """

    # Slippage model (basis points): BUY pays slightly more, SELL gets slightly less
    SLIPPAGE_BPS_BUY  = 5.0    # 0.05% added to buy price
    SLIPPAGE_BPS_SELL = 3.0    # 0.03% subtracted from sell price

    def __init__(
        self,
        order_manager:  OrderManager,
        risk_manager:   RiskManager,
        slippage_bps:   float = 5.0,
        trade_logger:   Optional["TradeLogger"] = None,
    ):
        self._order_manager = order_manager
        self._risk_manager  = risk_manager
        self._slippage_bps  = slippage_bps
        self._trade_logger  = trade_logger

        # Registry: ai_name → PortfolioEngine
        self._portfolios: Dict[str, PortfolioEngine] = {}

        # Session stats (reset each session)
        self._session_stats: Dict[str, dict] = {}

        # Current session market_data — populated by execute_session() for liquidity cap
        self._current_market_data: Dict[str, pd.DataFrame] = {}

    # ── Portfolio registry ─────────────────────────────────────────────────────

    def register_portfolio(self, ai_name: str, portfolio: PortfolioEngine) -> None:
        """Register a PortfolioEngine for one AI trader."""
        self._portfolios[ai_name] = portfolio
        logger.debug(f"[ExecutionEngine] 포트폴리오 등록 완료: {ai_name}")

    def get_portfolio(self, ai_name: str) -> Optional[PortfolioEngine]:
        """Read-only access to any registered portfolio."""
        return self._portfolios.get(ai_name)

    # ── Primary interface ──────────────────────────────────────────────────────

    def execute(self, decision: AIDecision) -> ExecutionResult:
        """
        Execute one AIDecision through the full pipeline.

        Pipeline:
            1. Validate: RiskManager.validate()
            2. Register: OrderManager.create_order()
            3. Fill:     _paper_fill() or broker
            4. Confirm:  OrderManager.fill_order()
            5. Update:   PortfolioEngine._apply_buy/sell()
            6. Log:      TradeLogger.log_trade()

        Returns ExecutionResult (success or rejection).
        """
        portfolio = self._portfolios.get(decision.ai_name)
        if portfolio is None:
            logger.error(
                f"[ExecutionEngine] 포트폴리오 미등록 오류: {decision.ai_name} — "
                f"engine.register_portfolio() 호출 필요"
            )
            return ExecutionResult(
                decision=decision,
                success=False,
                rejection_reason=f"No portfolio registered for {decision.ai_name}",
            )

        # ── Step 1: Risk validation ────────────────────────────────────────────
        risk_result: RiskCheckResult = self._risk_manager.validate(decision, portfolio)

        if not risk_result.passed:
            logger.debug(
                f"[ExecutionEngine] {decision.ai_name} 주문 거부 — {decision.ticker}: "
                f"{risk_result.rejection_reason} [{risk_result.rule_triggered}]"
            )
            result = ExecutionResult(
                decision=decision,
                success=False,
                rejection_reason=risk_result.rejection_reason,
            )
            if self._trade_logger:
                self._trade_logger.log_rejection(decision, risk_result)
            return result

        # Apply risk-adjusted amounts (may be capped)
        approved_amount = risk_result.adjusted_amount
        approved_shares = risk_result.adjusted_shares

        # ── 지시사항 3: 유동성 한계 캡 — 주문 금액 ≤ 당일 거래대금의 1% ──────────
        # 호가창 독식 방지: 당일 거래대금 1% 초과 주문은 강제 축소 (BUY 한정)
        if decision.action == "BUY":
            ticker_df = getattr(self, "_current_market_data", {}).get(decision.ticker)
            if ticker_df is not None and not ticker_df.empty:
                _last = ticker_df.iloc[-1]

                # ── 유동성 완전 부재 거부 — H==L 또는 거래량=0 ─────────────────
                # H==L: 당일 호가가 완전히 고정 (거래 불성립 / 관리종목 서킷브레이커)
                # vol==0: 실제 거래 0주 — 체결 불가능 종목에 진입하면 안 됨.
                _h = float(_last.get("High",  _last.get("high",  0.0)))
                _l = float(_last.get("Low",   _last.get("low",   0.0)))
                _v = float(_last.get("Volume", _last.get("volume", 0.0)))
                if _v == 0 or (_h > 0 and _l > 0 and _h == _l):
                    _reason = "거래량=0" if _v == 0 else f"H=L={_h:,.0f} (완전유동성부족)"
                    logger.info(
                        f"[LiquidityGuard] {decision.ai_name} {decision.ticker} "
                        f"BUY 거부 — {_reason}"
                    )
                    return ExecutionResult(
                        decision=decision,
                        success=False,
                        rejection_reason=f"유동성부족: {_reason}",
                    )

                last_vol   = float(_last.get("volume", _last.get("Volume", 0.0)))
                last_price = float(_last.get("price",  _last.get("Close",  0.0)))
                daily_turnover = last_vol * last_price
                if daily_turnover > 0:
                    max_krw       = daily_turnover * 0.01   # 1% cap
                    cap_shares    = int(max_krw / max(decision.price, 1.0))
                    if cap_shares < approved_shares:
                        logger.info(
                            f"[LiquidityCap] {decision.ai_name} {decision.ticker} "
                            f"주문 {approved_shares:.0f}주 → {cap_shares}주 축소 "
                            f"(당일거래대금 {daily_turnover/1e8:.1f}억 × 1% = "
                            f"{max_krw/1e6:.0f}만 KRW 한도)"
                        )
                        approved_shares = float(cap_shares)
                        approved_amount = approved_shares * decision.price

        # Enforce integer shares — Korean stocks are not fractional.
        # BUY: qty < 1 = natural rejection (insufficient cash or liquidity cap).
        # SELL: floor to whole shares — can never sell fractional KRX lots.
        if decision.action == "BUY":
            int_shares = int(approved_shares)
            if int_shares < 1:
                logger.info(
                    f"[ExecutionEngine] {decision.ai_name} 매수 건너뜀 — {decision.ticker}: "
                    f"수량 0주 (잔고 {portfolio.cash:,.0f} KRW < 주가 {decision.price:,.0f} KRW)"
                )
                return ExecutionResult(
                    decision=decision,
                    success=False,
                    rejection_reason=(
                        f"잔고 부족 — 매수 불가 "
                        f"(보유현금 {portfolio.cash:,.0f} KRW < 주가 {decision.price:,.0f} KRW)"
                    ),
                )
            approved_shares = float(int_shares)
            approved_amount = approved_shares * decision.price
        else:  # SELL — floor to whole shares, must have at least 1
            approved_shares = float(int(approved_shares))
            if approved_shares < 1:
                return ExecutionResult(
                    decision=decision, success=False,
                    rejection_reason="SELL qty=0 — no whole shares to sell",
                )
            approved_amount = approved_shares * decision.price

        # Required log format — visible in production output
        company     = getattr(decision, "company_name", decision.ticker)
        kst_now     = datetime.datetime.now().strftime("%H:%M:%S")
        reason_code = decision.reason or "N/A"
        logger.info(
            f"[{kst_now} KST] [ExecutionEngine] 주문 생성: "
            f"{decision.ai_name} {decision.action} "
            f"{approved_shares:.0f}주 {decision.ticker} ({company}) "
            f"@ {decision.price:,.0f} KRW  | 근거: {reason_code}"
        )

        # ── Step 2: Create pending order ──────────────────────────────────────
        # Build a decision copy with approved (possibly capped) amounts
        approved_decision = AIDecision(
            ai_name=decision.ai_name,
            action=decision.action,
            ticker=decision.ticker,
            price=decision.price,
            shares=approved_shares,
            allocated_amount=approved_amount,
            confidence=decision.confidence,
            session=decision.session,
            reason=decision.reason,
            dialogue=decision.dialogue,
            score=decision.score,
            drama_event=decision.drama_event,
            drama_mood=decision.drama_mood,
            sector=decision.sector,
            company_name=decision.company_name,
        )
        order: Order = self._order_manager.create_order(approved_decision)

        # ── Step 3: Simulate fill (paper) or submit to real broker ─────────────
        # MORNING BUY: replace prev-close price with today's actual first 1m candle Open.
        # This prevents the "time travel" bug where MORNING orders fill at yesterday's close.
        fill_base = decision.price
        if decision.action == "BUY" and getattr(decision, "session", "") == "MORNING":
            first_open = self._fetch_first_1m_open(decision.ticker)
            if first_open is not None and first_open != decision.price:
                logger.info(
                    f"[ExecutionEngine] {decision.ticker} MORNING BUY — "
                    f"1분봉 첫 시가 {first_open:,.0f} KRW 사용 "
                    f"(전달가={decision.price:,.0f} KRW 교체)"
                )
                fill_base = first_open

        # SL/TP/TIME_CUT triggered sells fill at exactly the requested price —
        # no downward slippage. The trigger price already represents the
        # worst-case execution (stop-limit semantics on KRX).
        _exit_triggers = {"STOP_LOSS", "TAKE_PROFIT", "TIME_CUT", "MA10_BREAKDOWN"}
        _trigger = getattr(decision, "drama_event", "") or ""
        _is_exit_fill = decision.action == "SELL" and _trigger in _exit_triggers

        try:
            filled_price = self._paper_fill(fill_base, decision.action,
                                            no_slippage=_is_exit_fill)
        except Exception as exc:
            self._order_manager.reject_order(order.order_id, f"Fill simulation failed: {exc}")
            return ExecutionResult(
                decision=decision,
                success=False,
                order=order,
                rejection_reason=str(exc),
            )

        # ── Step 4: Confirm fill in OrderManager ──────────────────────────────
        self._order_manager.fill_order(order.order_id, filled_price, approved_shares)

        # FakeBroker fill confirmation log
        kst_fill = datetime.datetime.now().strftime("%H:%M:%S")
        logger.info(
            f"[{kst_fill} KST] [FakeBroker] 체결 완료: "
            f"주문 #{order.order_id[:8]} — "
            f"{decision.action} {decision.ticker} ×{approved_shares:.0f}주 "
            f"@ {filled_price:,.0f} KRW  (요청가 {decision.price:,.0f})"
        )
        if decision.action == "BUY":
            company = getattr(decision, "company_name", decision.ticker)
            logger.info(
                f"\n{'─' * 60}\n"
                f"[DayTrading] BUY ORDER EXECUTED @ {kst_fill}\n"
                f"  AI: {decision.ai_name}  |  종목: {company} ({decision.ticker})\n"
                f"  체결가: {filled_price:,.0f} KRW  수량: {approved_shares:.0f}주  세션: {getattr(decision, 'session', 'N/A')}\n"
                f"{'─' * 60}"
            )

        # ── Step 5: Update PortfolioEngine ────────────────────────────────────
        try:
            if decision.action == "BUY":
                portfolio._apply_buy(
                    ticker     = decision.ticker,
                    shares     = approved_shares,
                    price      = filled_price,
                    order_id   = order.order_id,
                    session    = decision.session,
                    reason     = decision.reason,
                    dialogue   = decision.dialogue,
                    confidence = decision.confidence,
                    ai_name    = decision.ai_name,
                )
            else:  # SELL
                portfolio._apply_sell(
                    ticker        = decision.ticker,
                    shares        = approved_shares,
                    price         = filled_price,
                    order_id      = order.order_id,
                    session       = decision.session,
                    reason        = decision.reason,
                    dialogue      = decision.dialogue,
                    confidence    = decision.confidence,
                    ai_name       = decision.ai_name,
                    exit_trigger  = _trigger,
                )
        except ValueError as exc:
            # Portfolio update failed — try to revert order state (may already be FILLED)
            try:
                self._order_manager.reject_order(order.order_id, f"Portfolio update failed: {exc}")
            except Exception:
                pass  # Order already FILLED — just log and return failure
            logger.error(
                f"[ExecutionEngine] 포트폴리오 업데이트 실패 — {decision.ai_name} "
                f"{decision.ticker}: {exc}"
            )
            return ExecutionResult(
                decision=decision,
                success=False,
                order=order,
                rejection_reason=str(exc),
            )

        # ── Step 6: Narrative log ─────────────────────────────────────────────
        result = ExecutionResult(
            decision          = decision,
            success           = True,
            order             = order,
            filled_price      = filled_price,
            filled_shares     = approved_shares,
            portfolio_snapshot = portfolio.get_portfolio_snapshot(),
        )

        if self._trade_logger:
            self._trade_logger.log_trade(decision, result, portfolio)

        return result

    def execute_session(
        self,
        decisions:   List[AIDecision],
        session:     str,
        market_data: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> List[ExecutionResult]:
        """
        Execute all decisions for one session.
        Continues on individual failures — one bad order does not halt the rest.

        market_data is stored for the duration of this session so execute()
        can apply the liquidity cap (주문 ≤ 당일 거래대금의 1%).

        Returns list of ExecutionResult (one per decision, in order).
        """
        if not decisions:
            logger.debug(f"[ExecutionEngine] {session} 실행할 결정 없음")
            return []

        # Store market_data for liquidity cap lookup in execute()
        self._current_market_data: Dict[str, pd.DataFrame] = market_data or {}

        results: List[ExecutionResult] = []
        filled_count   = 0
        rejected_count = 0

        logger.info(
            f"[ExecutionEngine] {session}: {len(decisions)}건 매매 결정 실행 중 "
            f"({len(set(d.ai_name for d in decisions))}개 AI 트레이더)"
        )

        for decision in decisions:
            result = self.execute(decision)
            results.append(result)
            if result.success:
                filled_count += 1
            else:
                rejected_count += 1

        self._current_market_data = {}   # 세션 종료 후 초기화
        logger.info(
            f"[ExecutionEngine] {session} 완료: "
            f"체결 {filled_count}건 | 거부 {rejected_count}건"
        )
        return results

    def execute_from_portfolio_df(
        self,
        portfolio_df:   pd.DataFrame,
        session:        str,
        trader_signals: Dict[str, list],   # ai_name → List[Signal]
        market_data:    Dict[str, pd.DataFrame],
    ) -> List[ExecutionResult]:
        """
        Convert the RiskEngine portfolio_df into AIDecisions and execute.

        INDEPENDENT PORTFOLIO ARCHITECTURE (Task 2):
            Each AI that signalled a ticker executes independently from its
            own isolated 3,500,000 KRW portfolio.  No more "primary AI only".

        Fan-out logic per ticker:
          1. Parse ALL contributors from the contributors string.
          2. Additionally scan trader_signals for any AI with score ≥ MIN_SCORE
             that wasn't in contributors (StatisticalAI scanner picks, etc.).
          3. Every qualifying AI gets its own AIDecision with allocated_amount
             scaled to its individual portfolio's cash fraction.
          4. The existing per-AI RiskManager cap (20% of their cash) applies
             independently, so capital isolation is strictly preserved.
        """
        if portfolio_df is None or portfolio_df.empty:
            logger.debug(f"[ExecutionEngine] {session} portfolio_df 비어 있음 — 실행 없음")
            return []

        MIN_SIGNAL_SCORE = 20.0   # minimum per-AI score to join execution fan-out

        # Build fast lookup: ticker → {ai_name: Signal}
        signal_lookup: Dict[str, Dict[str, object]] = {}
        for ai_name, signals in trader_signals.items():
            for sig in signals:
                signal_lookup.setdefault(sig.ticker, {})[ai_name] = sig

        # Pre-compute each portfolio's cash for proportional allocation
        total_cash = sum(p.cash for p in self._portfolios.values()) or 1.0

        decisions: List[AIDecision] = []

        for _, row in portfolio_df.iterrows():
            ticker       = row.get("ticker", "")
            allocated    = float(row.get("allocated_amount", 0.0))
            final_score  = float(row.get("final_score", 0.0))
            sector       = str(row.get("sector", settings.KR_SECTOR_MAP.get(ticker, "")))
            contributors = str(row.get("contributors", ""))

            if allocated <= 0 or not ticker:
                continue

            price = self._get_current_price(ticker, market_data)
            if price <= 0:
                logger.warning(f"[ExecutionEngine] {ticker} 가격 없음 — 실행 건너뜀")
                continue

            # ── Collect all AIs that should independently trade this ticker ──
            ai_scores: Dict[str, float] = {}

            # Pass 1: contributors from aggregator (always included)
            for ai_name, score in self._parse_all_contributors(contributors).items():
                if ai_name in self._portfolios:
                    ai_scores[ai_name] = score

            # Pass 2: any registered AI with a direct signal ≥ MIN_SIGNAL_SCORE
            for ai_name, sig in signal_lookup.get(ticker, {}).items():
                if ai_name in self._portfolios and ai_name not in ai_scores:
                    sig_score = float(getattr(sig, "normalized_score", 0) or 0)
                    if sig_score >= MIN_SIGNAL_SCORE:
                        ai_scores[ai_name] = sig_score

            # Fallback: if no AI resolved, attribute to the highest-scoring one
            if not ai_scores:
                primary = self._extract_primary_ai(contributors)
                if primary and primary in self._portfolios:
                    ai_scores[primary] = final_score

            # ── Create one independent AIDecision per qualifying AI ──────────
            for ai_name, ai_score in ai_scores.items():
                ai_portfolio = self._portfolios[ai_name]

                # Scale allocated_amount to this AI's share of total capital
                ai_fraction  = ai_portfolio.cash / total_cash
                ai_allocated = allocated * ai_fraction
                ai_shares    = ai_allocated / price

                # TEST_MODE micro-capital: guarantee at least 1 share when cash covers it
                if ai_shares < 1.0 and ai_portfolio.cash >= price:
                    ai_shares    = 1.0
                    ai_allocated = price   # actual cost of 1 share

                # Pull this AI's signal metadata
                ai_sig     = signal_lookup.get(ticker, {}).get(ai_name)
                reason     = getattr(ai_sig, "reason",           "") if ai_sig else ""
                dialogue   = getattr(ai_sig, "dialogue",         "") if ai_sig else ""
                confidence = getattr(ai_sig, "confidence",      0.5) if ai_sig else 0.5
                drama_ev   = getattr(ai_sig, "drama_event_label", "NONE") if ai_sig else "NONE"

                decisions.append(AIDecision(
                    ai_name          = ai_name,
                    action           = "BUY" if final_score >= 40 else "HOLD",
                    ticker           = ticker,
                    price            = price,
                    shares           = ai_shares,
                    allocated_amount = ai_allocated,
                    confidence       = confidence,
                    session          = session,
                    reason           = reason,
                    dialogue         = dialogue,
                    score            = ai_score,
                    drama_event      = drama_ev,
                    sector           = sector,
                    company_name     = settings.KR_COMPANY_NAMES.get(ticker, ticker),
                ))

        return self.execute_session(decisions, session)

    # ── Portfolio updates ──────────────────────────────────────────────────────

    def update_all_market_prices(self, market_data: Dict[str, pd.DataFrame]) -> None:
        """
        Push latest market prices into all registered PortfolioEngines.
        Call after each data refresh to keep unrealized P&L current.
        """
        prices = self._extract_current_prices(market_data)
        for portfolio in self._portfolios.values():
            portfolio.update_market_prices(prices)

    def reset_session_state(self, session: str) -> None:
        """Reset per-session counters in all portfolios. Call at session start."""
        for portfolio in self._portfolios.values():
            portfolio.reset_session_metrics()
        self._risk_manager.reset_kill_switch()
        logger.debug(f"[ExecutionEngine] {session} 세션 상태 초기화 완료")

    # ── Paper fill simulation ──────────────────────────────────────────────────

    def _fetch_first_1m_open(self, ticker: str) -> Optional[float]:
        """
        MORNING BUY 체결가 = 당일 09:00 첫 1분봉 시가.

        우선순위:
          1. 스냅샷 캐시 (백테스트 2회차 이후 — yfinance 호출 skip)
          2. yfinance 1분봉 (라이브: 최근 30일 이내만 유효)
             → 성공 시 스냅샷에 저장 (다음 실행 가속)
          3. Fix1: DataLoader 일봉 시가 캐시 (백테스트 fallback — 30일 초과 날짜)
             yfinance 1m은 30일치만 보존하므로 백테스트에서는 일봉 open으로 대체.

        Fix3: 1분봉 실패는 항상 조용히 처리 (bad-ticker cache 기록 없음).
        Returns None → caller uses decision.price (prev-close) as last resort.
        """
        import datetime as _dt
        from src.config.settings import BACKTEST_DATE as _BD

        # ── Step 0: in-memory 캐시 (같은 날 같은 종목 재호출 시 즉시 반환) ──
        _date_key = (_BD.isoformat() if _BD else _dt.date.today().isoformat())
        _cache_key = f"{_date_key}:{ticker}"
        if _cache_key in _1M_OPEN_CACHE:
            logger.debug(f"[ExecutionEngine] {ticker} 1분봉 메모리 캐시 HIT")
            return _1M_OPEN_CACHE[_cache_key]

        # ── Step 1: 스냅샷 캐시 확인 (백테스트 2회차 가속) ───────────────────
        if _BD is not None:
            try:
                from src.data.snapshot_store import load_1m_open, has_1m_open
                _snap_date = _dt.date(_BD.year, _BD.month, _BD.day).isoformat()
                if has_1m_open(_snap_date, ticker):
                    cached = load_1m_open(_snap_date, ticker)
                    if cached and cached > 0:
                        _1M_OPEN_CACHE[_cache_key] = cached
                        logger.debug(f"[ExecutionEngine] {ticker} 1분봉 캐시 HIT: {cached:,.0f} KRW")
                        return cached
            except Exception:
                pass

        # ── Step 2: yfinance 1분봉 다운로드 ─────────────────────────────────
        first_open: Optional[float] = None
        try:
            import yfinance as yf
            import pandas as _pd

            if _BD is not None:
                _start = _BD.isoformat()
                _end   = (_BD + _dt.timedelta(days=1)).isoformat()
                download_kwargs = dict(start=_start, end=_end, interval="1m",
                                       progress=False, auto_adjust=True)
            else:
                download_kwargs = dict(period="1d", interval="1m",
                                       progress=False, auto_adjust=True)

            for suffix in (".KS", ".KQ"):
                try:
                    df = yf.download(f"{ticker}{suffix}", **download_kwargs)
                except TypeError:
                    _kw2 = {k: v for k, v in download_kwargs.items() if k != "auto_adjust"}
                    _kw2["auto_adjust"] = False
                    df = yf.download(f"{ticker}{suffix}", **_kw2)
                if df is None or df.empty:
                    continue
                if isinstance(df.columns, _pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                idx = df.index
                if hasattr(idx, "tz") and idx.tz is not None:
                    idx_kst = idx.tz_convert("Asia/Seoul")
                else:
                    idx_kst = idx.tz_localize("UTC").tz_convert("Asia/Seoul")
                if _BD is not None:
                    _bd = _dt.date(_BD.year, _BD.month, _BD.day)
                    date_mask = _pd.Series(idx_kst.date, index=df.index) == _bd
                    df = df[date_mask.values]
                    if df.empty:
                        continue
                    idx_kst = idx_kst[date_mask.values]
                hours = idx_kst.hour + idx_kst.minute / 60.0
                market_mask = hours >= 9.0
                market_bars = df.iloc[market_mask]
                if market_bars.empty:
                    continue
                open_col = "Open" if "Open" in market_bars.columns else "open"
                if open_col not in market_bars.columns:
                    continue
                val = float(market_bars[open_col].iloc[0])
                if val > 0:
                    first_open = val
                    break
        except Exception:
            pass

        # 성공 시 메모리 캐시 + 스냅샷 저장 (다음 실행 가속)
        if first_open is not None and first_open > 0:
            _1M_OPEN_CACHE[_cache_key] = first_open
            try:
                from src.data.snapshot_store import save_1m_open
                _snap_date = _dt.date(_BD.year, _BD.month, _BD.day).isoformat() if _BD else None
                if _snap_date:
                    save_1m_open(_snap_date, ticker, first_open)
                    logger.debug(f"[ExecutionEngine] {ticker} 1분봉 스냅샷 저장: {first_open:,.0f} KRW")
            except Exception:
                pass
            return first_open

        # ── Step 3: 일봉 시가 fallback (백테스트 30일 초과 날짜 대응) ──────────
        try:
            from src.data.loaders.krx_loader import get_cached_daily_open
            daily_open = get_cached_daily_open(ticker)
            if daily_open and daily_open > 0:
                if _BD is not None:
                    logger.debug(
                        f"[ExecutionEngine] {ticker} 1분봉 없음 → 일봉 시가 {daily_open:,.0f} KRW 사용 "
                        f"(백테스트 {_BD} 30일 초과)"
                    )
                return daily_open
        except Exception:
            pass

        return None

    def _paper_fill(self, requested_price: float, action: str,
                    no_slippage: bool = False) -> float:
        """
        Simulate an immediate market fill with price-level-based dynamic slippage.

        주가별 슬리피지 차등 적용 (시장 충격 현실화):
          주가 < 1,000원:   1.5% — 동전주/초소형주 (호가스프레드 극대, 유동성 최저)
          주가 < 5,000원:   0.5% — 소형주 (스프레드 중간)
          주가 ≥ 5,000원:   0.1% — 중대형주 (호가 촘촘, 시장충격 최소)

        BUY:  filled above requested (market impact)
        SELL: filled below requested (bid-ask spread)

        no_slippage=True: SL/TP/TIME_CUT 트리거 청산 — 요청가 그대로 체결.
          KRX 조건부 지정가 주문(stop-limit) 특성상 트리거 가격이 최악 체결가이므로
          추가 슬리피지를 붙이면 백테스트 결과가 실제보다 나쁘게 산출된다.

        For real broker integration: replace this with BrokerClient.submit_order()
        and wait for the fill confirmation callback.
        """
        if requested_price <= 0:
            raise ValueError(f"Cannot fill at price={requested_price}")

        if no_slippage:
            return requested_price

        # 주가 구간별 슬리피지
        if requested_price < 1_000:
            slippage = 0.015    # 1.5%
        elif requested_price < 5_000:
            slippage = 0.005    # 0.5%
        else:
            slippage = 0.001    # 0.1%

        noise = random.uniform(-slippage * 0.3, slippage * 0.3)  # ±30% jitter

        if action == "BUY":
            return requested_price * (1.0 + slippage + noise)
        else:
            return requested_price * (1.0 - slippage + noise)

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _extract_primary_ai(self, contributors: str) -> str:
        """
        Parse contributors string "EmotionalAI:82|StatisticalAI:71"
        and return the AI with the highest score.
        """
        if not contributors or contributors == "AGGREGATED":
            return ""

        best_ai    = ""
        best_score = -1.0

        for part in contributors.split("|"):
            part = part.strip()
            if ":" not in part:
                continue
            ai_name, score_str = part.rsplit(":", 1)
            try:
                score = float(score_str)
                if score > best_score:
                    best_score = score
                    best_ai    = ai_name.strip()
            except ValueError:
                continue

        return best_ai

    def _parse_all_contributors(self, contributors: str) -> Dict[str, float]:
        """
        Parse contributors string → {ai_name: score} for ALL contributors.

        Example:
            "EmotionalAI:90|StatisticalAI:35|SwingAI:66"
            → {"EmotionalAI": 90.0, "StatisticalAI": 35.0, "SwingAI": 66.0}
        """
        if not contributors or contributors in ("AGGREGATED", ""):
            return {}
        result: Dict[str, float] = {}
        for part in contributors.split("|"):
            part = part.strip()
            if ":" not in part:
                continue
            ai_name, score_str = part.rsplit(":", 1)
            try:
                result[ai_name.strip()] = float(score_str)
            except ValueError:
                continue
        return result

    def _get_current_price(self, ticker: str, market_data: Dict[str, pd.DataFrame]) -> float:
        """Extract latest close/price from market_data DataFrame."""
        df = market_data.get(ticker)
        if df is None or df.empty:
            return 0.0
        for col in ("price", "close", "Close"):
            if col in df.columns:
                val = df[col].iloc[-1]
                if val > 0:
                    return float(val)
        return 0.0

    def _extract_current_prices(self, market_data: Dict[str, pd.DataFrame]) -> Dict[str, float]:
        """Build {ticker: price} map for all tickers in market_data."""
        return {
            ticker: self._get_current_price(ticker, market_data)
            for ticker in market_data
        }

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def portfolios(self) -> Dict[str, PortfolioEngine]:
        return dict(self._portfolios)

    def get_system_snapshot(self) -> dict:
        """All portfolios combined — for system-level reporting."""
        return {
            ai_name: portfolio.get_portfolio_snapshot()
            for ai_name, portfolio in self._portfolios.items()
        }

    def __repr__(self) -> str:
        return (
            f"ExecutionEngine("
            f"portfolios={list(self._portfolios.keys())} | "
            f"orders={self._order_manager})"
        )
