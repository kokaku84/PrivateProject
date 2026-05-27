"""
AITrader — Independent AI trading entity for the AI Hedge Fund Reality Show.

Each AITrader owns:
  - a strategy agent  (personality + scoring)
  - its own capital slice
  - its own RiskEngine instance  (independent risk budget)
  - a portfolio state  (positions, P&L, drawdown, drama state)

Three AITraders compete independently inside TradingScheduler.
The Aggregator is intentionally NOT used here — each AI makes its own decisions.

Drama lifecycle per AI:
  Normal       → score → top-N → risk pipeline → allocate
  Recovery     → drawdown ≥ loss_threshold → risk_mult boosted → aggressive entry
  Recovered    → drawdown < threshold/2 → reset to Normal
  Bankrupt     → drawdown ≥ 100% → sponsor reset (conceptual)
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING

import numpy as np
import pandas as pd

from src.config import settings
from src.config.settings import INVERSE_ETFS as _INVERSE_ETFS
from src.core.risk.institutional.v2.engine_v2 import InstitutionalRiskEngineV2
from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.base_strategy import Signal, StrategyAgent
    from src.core.global_context import GlobalMarketContext
    from src.core.score_breakdown import ScoreBreakdown


# ---------------------------------------------------------------------------
# Per-AI Drama Configuration
#
# loss_threshold:    drawdown % that triggers recovery mode
# recovery_risk_mult: score multiplier applied in recovery (makes AI bolder)
# capital_fraction:  share of TOTAL_CAPITAL assigned to this AI
# personality:       one-line character description shown in logs
# ---------------------------------------------------------------------------
AI_DRAMA_CONFIG: Dict[str, dict] = {
    "EmotionalAI": {
        "loss_threshold":    0.05,    # panics early — 5% drawdown triggers mode
        "recovery_risk_mult": 1.30,   # goes 30% bigger trying to recover
        "capital_fraction":   1/4,    # equal 4-way split — 100,000 KRW of 400,000
        "personality":        "Fear and greed dominate. Reacts instantly to sentiment.",
    },
    "StatisticalAI": {
        "loss_threshold":    0.10,    # stays calm until 10% drawdown
        "recovery_risk_mult": 1.05,   # barely changes — trusts the model
        "capital_fraction":   1/4,    # equal 4-way split — 100,000 KRW of 400,000
        "personality":        "Cold logic. Probability-weighted. Slow to panic.",
    },
    "SwingAI": {
        "loss_threshold":    0.08,    # patient — tolerates minor drawdowns
        "recovery_risk_mult": 1.10,   # modest boost — doesn't panic-trade to recover
        "capital_fraction":   1/4,    # equal 4-way split — 100,000 KRW of 400,000
        "personality":        "Patient strategist. Holds 5-10 days. Never chases.",
    },
    "HunterAI": {
        "loss_threshold":    0.06,    # moderate tolerance — cuts losses at 6%
        "recovery_risk_mult": 1.40,   # bold momentum double-down in recovery
        "capital_fraction":   1/4,    # equal 4-way split — 100,000 KRW of 400,000
        "personality":        "Breakout hunter. Chases volume explosions. Exits in 45m.",
    },
}

_DEFAULT_DRAMA_CONFIG = {
    "loss_threshold": 0.07,
    "recovery_risk_mult": 1.10,
    "capital_fraction": 0.33,
    "personality": "Balanced approach.",
}


# ---------------------------------------------------------------------------
# Portfolio State
# ---------------------------------------------------------------------------

@dataclass
class AIPortfolioState:
    """
    Live portfolio state for one AI trader.
    Tracks capital, positions, P&L, and drama flags across sessions.
    """
    ai_name:          str
    initial_capital:  float

    # Runtime state
    pnl_pct:          float = 0.0    # cumulative P&L relative to initial_capital
    peak_capital:     float = 0.0    # high-water mark for drawdown calculation
    session_trades:   int   = 0      # trades placed in current session
    total_trades:     int   = 0      # lifetime trade count
    sessions_run:     int   = 0
    positions:        Dict[str, float] = field(default_factory=dict)  # ticker → weight

    # Drama state
    is_in_recovery:     bool = False
    recovery_attempt:   int  = 0     # how many sessions spent in recovery

    def __post_init__(self):
        self.peak_capital = self.initial_capital

    @property
    def current_capital(self) -> float:
        return self.initial_capital * (1.0 + self.pnl_pct)

    @property
    def drawdown_pct(self) -> float:
        if self.peak_capital <= 0:
            return 0.0
        return max(0.0, (self.peak_capital - self.current_capital) / self.peak_capital)

    def apply_session_pnl(self, session_pnl_pct: float) -> None:
        """Update P&L and high-water mark after a session."""
        self.pnl_pct += session_pnl_pct
        new_cap = self.current_capital
        if new_cap > self.peak_capital:
            self.peak_capital = new_cap
        self.sessions_run += 1


# ---------------------------------------------------------------------------
# AITrader
# ---------------------------------------------------------------------------

class AITrader:
    """
    Independent AI trading entity.

    Lifecycle per session:
      reset_cycle()           — called once per cycle by TradingScheduler
      run_session(session, ctx, market_data) → (portfolio_df, signals)
      log_decision(session, ctx, signals, portfolio_df)  — dramatic narrative log
    """

    def __init__(self, strategy: "StrategyAgent", total_system_capital: float):
        self.strategy    = strategy
        self.name        = strategy.name
        self._dcfg       = AI_DRAMA_CONFIG.get(self.name, _DEFAULT_DRAMA_CONFIG)

        # Own capital slice
        self.capital     = total_system_capital * self._dcfg["capital_fraction"]

        # Own portfolio state
        self.portfolio   = AIPortfolioState(
            ai_name=self.name,
            initial_capital=self.capital,
        )

        # Own risk engine — independent budget, independent session guards
        self.risk_engine = InstitutionalRiskEngineV2(self.capital)

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def reset_cycle(self) -> None:
        """Reset risk engine and per-session counters. Called once per trading cycle."""
        self.risk_engine.reset_session_state()
        self.portfolio.session_trades = 0
        logger.debug(f"[{self.name}] Cycle reset complete.")

    # ── Primary pipeline ───────────────────────────────────────────────────────

    def generate_signals(
        self,
        session: str,
        context: "GlobalMarketContext",
        market_data: Dict[str, pd.DataFrame],
    ) -> Tuple[List["Signal"], Optional["DramaEvent"]]:
        """
        Score all tickers, apply drama events, and return normalised signals.

        This is the AI's contribution to the shared pipeline.  It does NOT run
        the risk engine — that happens once on the Aggregator output.

        Steps:
          1. Inject GlobalMarketContext (read-only)
          2. Score all tickers with score_with_breakdown()
          3. Diversity guard (adjust_raw_scores)
          4. DramaEngine event — mood derived, multipliers applied
          5. Recovery mode boost applied to normalised scores
          6. Normalize → Signal objects (0–100 range, comparable across AIs)

        Returns:
          signals      — normalised Signal list for every ticker in market_data
          drama_event  — DramaEvent (includes mood + risk_budget_scale), or None
        """
        # 1. Inject context + session (session used by EmotionalAI MORNING/AFTERNOON split)
        self.strategy.set_market_context(context)
        if hasattr(self.strategy, "set_session"):
            self.strategy.set_session(session)

        # 2. Score all tickers
        from src.core.score_breakdown import ScoreBreakdown
        from src.core.base_strategy import Signal

        raw_scores: List[Tuple[str, float]] = []
        breakdowns: Dict[str, "ScoreBreakdown"] = {}

        for ticker, data in market_data.items():
            # STRICT KRX GUARD: Korean tickers are exactly 6 digits. US tickers are letters.
            if not str(ticker).isdigit():
                logger.debug(f"[{self.name}] Skipping non-KRX ticker: {ticker!r}")
                continue
            # ── 5,000원 미만 저가주 컷오프 (ATR 사이징 슬리피지 위험) ──────────
            # 예외: 인버스 ETF는 구조적으로 저가이나 유동성 높아 슬리피지 무관
            try:
                _close_price = float(
                    data["close"].iloc[-1] if "close" in data.columns
                    else data["price"].iloc[-1]
                )
            except Exception:
                _close_price = 9999.0
            if _close_price < 5000 and ticker not in _INVERSE_ETFS:
                bd = ScoreBreakdown(ticker=ticker, strategy=self.name)
                bd.confidence = 0.0
                bd.reason = (
                    f"Trigger: LOW_PRICE_FILTER | Stance: PASS | "
                    f"Detail: Price {_close_price:.0f} KRW under 5,000 KRW (High slippage risk)"
                )
                bd.dialogue = ""
                raw_scores.append((ticker, 0.0))
                breakdowns[ticker] = bd
                continue
            # ─────────────────────────────────────────────────────────────────
            try:
                raw, bd = self.strategy.score_with_breakdown(ticker, data)
            except Exception as exc:
                logger.error(f"[{self.name}] Scoring error {ticker}: {exc}")
                raw = 0.0
                bd  = ScoreBreakdown(ticker=ticker, strategy=self.name,
                                     negatives=[f"Scoring error: {exc}"])
            raw_scores.append((ticker, raw))
            breakdowns[ticker] = bd

        # 3. Diversity guard
        raw_scores = self.strategy.adjust_raw_scores(raw_scores, market_data)

        # 4. DramaEngine — mood + event
        drama_event = None
        drama_engine = getattr(self.strategy, "drama_engine", None)
        if drama_engine is not None:
            drama_event = drama_engine.evaluate(raw_scores, session)
            if drama_event.event != "NONE":
                raw_scores = drama_engine.apply(raw_scores, drama_event)
                affected   = [t for t, m in drama_event.multipliers.items()
                              if abs(m - 1.0) > 1e-4]
                logger.info(
                    f"[{self.name}] Drama event={drama_event.event}  "
                    f"mood={drama_event.mood}  "
                    f"risk_budget_scale={drama_event.risk_budget_scale:.2f}  "
                    f"affected={affected}"
                )
            else:
                logger.info(
                    f"[{self.name}] Drama mood={drama_event.mood}  "
                    f"risk_budget_scale={drama_event.risk_budget_scale:.2f}  event=NONE"
                )

        # 5. Recovery mode boost — inflates this AI's normalised scores so the
        #    Aggregator weights it more heavily when recovering from a drawdown.
        recovery_mult = 1.0
        if self.portfolio.is_in_recovery:
            recovery_mult = self._dcfg["recovery_risk_mult"]
            logger.warning(
                f"[{self.name}] RECOVERY MODE — "
                f"score_mult={recovery_mult:.2f}x  "
                f"drawdown={self.portfolio.drawdown_pct:.1%}  "
                f"attempt #{self.portfolio.recovery_attempt}"
            )

        # 6. Calibrated normalization → Signal objects (0–100, cross-AI comparable)
        #
        # Uses strategy.SCORE_BOUNDS (fixed theoretical range) instead of dynamic
        # min-max.  This preserves absolute conviction: a score of 75 means the
        # same across all three AIs.  normalize_min_max() is kept for tests/legacy.
        lo, hi = self.strategy.SCORE_BOUNDS
        norms: List[float] = self.strategy.normalize_calibrated(raw_scores)
        signals: List[Signal] = []

        top5_log: List[str] = []
        for i, (ticker, raw) in enumerate(raw_scores):
            ns = min(norms[i] * recovery_mult, 100.0)  # cap after recovery boost
            bd = breakdowns.get(ticker,
                                ScoreBreakdown(ticker=ticker, strategy=self.name))
            bd.decision = "BUY" if ns >= 70 else "WATCH" if ns >= 40 else "AVOID"
            signals.append(Signal(
                ticker=ticker, strategy=self.name, session=session,
                raw_score=raw, normalized_score=ns,
                confidence=getattr(bd, "confidence", 0.5),
                reason=getattr(bd, "reason", ""),
                dialogue=getattr(bd, "dialogue", ""),
                breakdown=bd,
            ))
            top5_log.append((ticker, raw, ns))

        # 6b. Tag every signal with the drama event that fired for this AI this session.
        # This label flows into the Aggregator debate log so viewers can see e.g. [PANIC_EXIT].
        drama_label = drama_event.event if drama_event else "NONE"
        for sig in signals:
            sig.drama_event_label = drama_label

        # 6c. Mood modifier — mood affects CONFIDENCE only (not signal score).
        # Score reflects the AI's market assessment; mood reflects its willingness to act.
        # FEARFUL: conf × 0.55 (self-doubt, defensive — smaller positions via Aggregator)
        # AGGRESSIVE: conf × 1.25 (overconfident, bold — wins more Aggregator debates)
        # CONFIDENT: conf × 1.10 (measured bullish)
        if drama_event is not None:
            mood = drama_event.mood
            if mood == "FEARFUL":
                conf_mult = 0.55
            elif mood == "AGGRESSIVE":
                conf_mult = 1.25
            elif mood == "CONFIDENT":
                conf_mult = 1.10
            else:
                conf_mult = 1.0
            if conf_mult != 1.0:
                for sig in signals:
                    sig.confidence = min(1.0, sig.confidence * conf_mult)
                logger.debug(
                    f"[{self.name}] Mood={mood} → "
                    f"conf_mult={conf_mult:.2f}x applied to {len(signals)} signals"
                )

        # 7. Bottom-up scan injection — StatisticalAI exclusive edge.
        #    If the strategy implements bottom_up_scan(), call it now and merge
        #    the scanner's candidates into the signal list.
        #    • New tickers (not in top-down universe) are appended directly.
        #    • Duplicate tickers: scanner wins if its score is higher.
        #    • Same drama label + mood modifier applied to scanner signals.
        if hasattr(self.strategy, "bottom_up_scan"):
            try:
                scan_sigs = self.strategy.bottom_up_scan(session, context)
            except Exception as _exc:
                scan_sigs = []
                logger.error(f"[{self.name}] bottom_up_scan() raised: {_exc}")

            if scan_sigs:
                # Apply the session's drama label and mood multiplier
                for _ssig in scan_sigs:
                    _ssig.drama_event_label = drama_label
                    if drama_event is not None:
                        _mood = drama_event.mood
                        _cmult = (0.55 if _mood == "FEARFUL" else
                                  1.25 if _mood == "AGGRESSIVE" else
                                  1.10 if _mood == "CONFIDENT" else 1.0)
                        _ssig.confidence = min(1.0, _ssig.confidence * _cmult)

                # Merge: new tickers append; duplicates keep higher score
                existing: Dict[str, int] = {s.ticker: i for i, s in enumerate(signals)}
                new_count = upgraded_count = 0
                for _ssig in scan_sigs:
                    if _ssig.ticker not in existing:
                        signals.append(_ssig)
                        existing[_ssig.ticker] = len(signals) - 1
                        new_count += 1
                    elif _ssig.normalized_score > signals[existing[_ssig.ticker]].normalized_score:
                        signals[existing[_ssig.ticker]] = _ssig
                        upgraded_count += 1

                logger.info(
                    f"[{self.name}] Bottom-up scan merged: "
                    f"{new_count} new tickers | {upgraded_count} score upgrades | "
                    f"total signals={len(signals)}"
                )

        # ── Survival Pick: BUY 시그널 0건 → Top 1 상대강도 구제 (SwingAI 제외) ──────
        # 5,000원 컷오프·쿨다운·락다운 등 필터는 통과했으나 실제 체결 가능한 BUY가
        # 없을 때, 감당 가능한 종목 중 raw_score 최고 1개를 70점으로 강제 보정.
        # "체결 가능" 기준: 종가 ≤ CAPITAL_PER_AI × 30% ÷ 1.05 (ATR 30% + 슬리피지)
        #
        # BEAR 레짐 비활성화: global_index < 0.45 (WFV BEAR 기준) 극단 약세장에서는
        # EmotionalAI가 모든 LONG을 차단(BEAR_LONG_BLOCK)하므로 SURVIVAL_PICK 강제 진입은
        # 설계 의도와 반대. adjust_raw_scores diversity 보정이 0점에 micro 추가 →
        # raw_score>0 → SURVIVAL_PICK 발동하는 경로 차단. (094360 BEAR 강제 매수 방어)
        _SURVIVAL_THRESHOLD = 20  # pipeline _MIN_SIGNAL_SCORE 기준
        _SURVIVAL_AIs = {"EmotionalAI", "StatisticalAI", "HunterAI"}
        _sp_gidx = getattr(context, "global_index", 1.0)
        if self.name in _SURVIVAL_AIs and _sp_gidx >= 0.45:
            # 현재 자본 대비 체결 가능한 최대 가격 계산
            _cap = float(getattr(settings, "CAPITAL_PER_AI", 100_000))
            _max_affordable = _cap * 0.30 / 1.05  # ATR 30% 한도 ÷ 슬리피지

            def _get_last_price(ticker: str) -> float:
                _md = market_data.get(ticker)
                if _md is None or _md.empty:
                    return 0.0
                try:
                    return float(
                        _md["close"].iloc[-1] if "close" in _md.columns
                        else _md["price"].iloc[-1]
                    )
                except Exception:
                    return 0.0

            # 체결 가능(가격 여유 있음) + 임계값 통과 시그널이 있으면 구제 불필요
            _has_executable_buy = any(
                s.normalized_score >= _SURVIVAL_THRESHOLD
                and 0 < _get_last_price(s.ticker) <= _max_affordable
                for s in signals
            )
            if not _has_executable_buy:
                # 체결 가능 + raw > 0 인 종목 중 최강자 선택
                # INVERSE 섹터 제외: 역방향 ETF를 LONG으로 강제 매수하면 손실 필연
                # (MORNING gIdx 불일치로 인한 SURVIVAL_PICK → 252710 오매수 방어)
                from src.config.settings import KR_SECTOR_MAP as _SP_SECTOR_MAP
                _genuine = [
                    s for s in signals
                    if s.raw_score > 0
                    and 0 < _get_last_price(s.ticker) <= _max_affordable
                    and _SP_SECTOR_MAP.get(s.ticker) != "INVERSE"
                ]
                if _genuine:
                    if self.name == "EmotionalAI":
                        # ── EmotionalAI: dedicated module call (P88/P89 2026-05-21) ──────
                        # SURVIVAL_PICK regime split into emotional_survival.py (Step 3 of 4).
                        from src.core.ai.emotional_survival import (
                            SurvivalContext,
                            select_emotional_survival_picks,
                        )
                        from src.data.snapshot_store import load_investor_flow_prev as _load_flow_prev
                        from src.config.settings import BACKTEST_DATE as _BD_sp3
                        import datetime as _dt_sp3
                        _bd_iso = (
                            _BD_sp3.isoformat() if _BD_sp3
                            else _dt_sp3.date.today().isoformat()
                        )
                        # Attach last_price dynamically — handler uses sig.last_price for P46 guard
                        for _sig in _genuine:
                            _sig.last_price = _get_last_price(_sig.ticker)
                        _emo_ctx = SurvivalContext(
                            ai_name=self.name,
                            global_index=_sp_gidx,
                            market_20d_return=getattr(context, "market_20d_return", None),
                            max_affordable=_max_affordable,
                            backtest_date=_bd_iso,
                            settings=settings,
                        )
                        _selected = select_emotional_survival_picks(
                            genuine=_genuine,
                            ctx=_emo_ctx,
                            market_data=market_data,
                            load_flow_prev=_load_flow_prev,
                        )
                        for _sel in _selected:
                            logger.info(
                                f"[{self.name}] SURVIVAL_PICK 발동 — {_sel.ticker} "
                                f"(raw={_sel.raw_score:.1f} → normalized=70.0, "
                                f"price={_get_last_price(_sel.ticker):.0f}≤{_max_affordable:.0f}) "
                                f"MICRO_ENTRY 구제"
                            )
                        # END EmotionalAI branch
                    else:
                        # ── Stat/HunterAI: generic max(raw_score) ────────────────────────
                        _best = max(_genuine, key=lambda s: s.raw_score)
                        _best.normalized_score = 70.0
                        _survival_reason = (
                            "Trigger: SURVIVAL_PICK | Stance: MICRO_ENTRY | "
                            "Detail: Best relative strength in bleeding market. Deploying scout."
                        )
                        _best.reason = _survival_reason
                        if _best.breakdown is not None:
                            _best.breakdown.reason = _survival_reason
                            _best.breakdown.confidence = 0.3
                        _best.confidence = 0.3
                        logger.info(
                            f"[{self.name}] SURVIVAL_PICK 발동 — {_best.ticker} "
                            f"(raw={_best.raw_score:.1f} → normalized=70.0, "
                            f"price={_get_last_price(_best.ticker):.0f}≤{_max_affordable:.0f}) "
                            f"MICRO_ENTRY 구제"
                        )
        # ─────────────────────────────────────────────────────────────────────────

        # [ScoreNormalization] log — viewer transparency
        top5_log.sort(key=lambda x: x[2], reverse=True)
        norm_lines = [
            f"[ScoreNormalization] strategy={self.name}  "
            f"bounds=[{lo:.0f}, {hi:.0f}]  "
            f"session={session}"
        ]
        for ticker, raw, ns in top5_log[:3]:
            company = settings.KR_COMPANY_NAMES.get(ticker, ticker)
            norm_lines.append(
                f"  {company:<26}  raw={raw:>9.2f}  normalized={ns:5.1f}"
            )
        logger.info("\n".join(norm_lines))

        return signals, drama_event

    def run_session(
        self,
        session: str,
        context: "GlobalMarketContext",
        market_data: Dict[str, pd.DataFrame],
    ) -> Tuple[pd.DataFrame, List["Signal"]]:
        """
        Backward-compatible wrapper used by tests.

        In the production pipeline, TradingScheduler calls generate_signals()
        directly on each trader and routes the combined signals through the
        shared Aggregator → RiskEngine path.  This wrapper calls generate_signals()
        and returns an empty portfolio DataFrame so existing tests still pass.
        """
        signals, _ = self.generate_signals(session, context, market_data)
        return pd.DataFrame(), signals

    def apply_session_result(
        self,
        session: str,
        context: "GlobalMarketContext",
        portfolio_df: pd.DataFrame,
    ) -> None:
        """
        Update per-AI drama state after the shared portfolio is built.

        Called by TradingScheduler after the single RiskEngine pass.  P&L is
        simulated with a seeded RNG so the drama state machine (recovery mode,
        drawdown threshold) keeps producing realistic competitive narratives.

        In production: replace the RNG simulation with real execution P&L.
        """
        self._update_portfolio(session, context, portfolio_df)

    # ── Narrative log ──────────────────────────────────────────────────────────

    def log_decision(
        self,
        session: str,
        context: "GlobalMarketContext",
        signals: List["Signal"],
        portfolio_df: pd.DataFrame,
    ) -> None:
        """
        Dramatic per-AI trading desk log.
        Shows AI personality, top scored tickers with reasons, and trade output.
        """
        pnl_sign   = "+" if self.portfolio.pnl_pct >= 0 else ""
        status_tag = ""
        if self.portfolio.is_in_recovery:
            status_tag = "  *** RECOVERY MODE ***"
        elif self.portfolio.drawdown_pct >= self._dcfg["loss_threshold"] * 0.7:
            status_tag = "  (approaching loss threshold)"

        lines = [
            "",
            "─" * 68,
            f"  [{self.name.upper()}]  {session} SESSION{status_tag}",
            f"  Capital : ${self.capital:>10,.0f}  "
            f"P&L: {pnl_sign}{self.portfolio.pnl_pct:.2%}  "
            f"Drawdown: {self.portfolio.drawdown_pct:.2%}",
            f"  Style   : {self._dcfg['personality']}",
            "─" * 68,
            "  ANALYSIS:",
        ]

        # Top-5 scored tickers with reasoning
        top5 = sorted(
            [s for s in signals if s.normalized_score > 0],
            key=lambda s: s.normalized_score,
            reverse=True,
        )[:5]

        for sig in top5:
            bd      = sig.breakdown
            label   = bd.decision if bd else (
                "BUY" if sig.normalized_score >= 70
                else "WATCH" if sig.normalized_score >= 40
                else "AVOID"
            )
            company = settings.KR_COMPANY_NAMES.get(sig.ticker, sig.ticker)
            sector  = settings.KR_SECTOR_MAP.get(sig.ticker, "UNKNOWN")

            # Pick best single-sentence reason
            reason = ""
            if bd and bd.positives:
                reason = bd.positives[0]
            elif bd and bd.negatives:
                reason = f"Risk: {bd.negatives[0]}"

            lines.append(
                f"  [{label:^5}] {company:<24} ({sector:<14})  "
                f"score={sig.normalized_score:5.1f}  {reason}"
            )

        # Trade output
        lines.append("")
        if portfolio_df.empty:
            lines.append("  TRADES  : BLOCKED by risk engine (zero allocations)")
        else:
            lines.append(f"  TRADES  : {len(portfolio_df)} position(s) allocated")
            for _, row in portfolio_df.iterrows():
                company = settings.KR_COMPANY_NAMES.get(row["ticker"], row["ticker"])
                alloc   = row.get("allocated_amount", 0.0)
                weight  = row.get("raw_weight", 0.0)
                lines.append(
                    f"    → {company:<26}  ${alloc:>9,.0f}  ({weight:.1%} of capital)"
                )

        lines.append("─" * 68)
        logger.info("\n".join(lines))

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _update_portfolio(
        self,
        session: str,
        context: "GlobalMarketContext",
        portfolio_df: pd.DataFrame,
    ) -> None:
        """
        Update portfolio state after a session.

        P&L is simulated with a seeded RNG for reproducibility within a run.
        In production: replace with real execution P&L from broker API.
        """
        if portfolio_df.empty:
            return

        self.portfolio.session_trades += len(portfolio_df)
        self.portfolio.total_trades   += len(portfolio_df)

        # Seeded mock P&L: small positive bias, different per AI + session
        seed_str = f"{self.name}{session}{context.snapshot_timestamp}"
        seed     = int(hashlib.md5(seed_str.encode()).hexdigest(), 16) % (2 ** 31)
        rng      = np.random.default_rng(seed)
        # Range: -3% to +4% per session (slight positive drift)
        session_pnl = float(rng.uniform(-0.03, 0.04))
        self.portfolio.apply_session_pnl(session_pnl)

        threshold = self._dcfg["loss_threshold"]

        if self.portfolio.drawdown_pct >= threshold and not self.portfolio.is_in_recovery:
            self.portfolio.is_in_recovery    = True
            self.portfolio.recovery_attempt  = 1
            logger.critical(
                f"\n{'!' * 60}\n"
                f"  [{self.name}] DRAMA TRIGGER ACTIVATED\n"
                f"  Drawdown {self.portfolio.drawdown_pct:.1%} exceeds "
                f"threshold {threshold:.0%}.\n"
                f"  Entering RECOVERY MODE — risk appetite boosted "
                f"x{self._dcfg['recovery_risk_mult']:.2f}\n"
                f"{'!' * 60}"
            )
        elif self.portfolio.is_in_recovery:
            if self.portfolio.drawdown_pct < threshold * 0.5:
                self.portfolio.is_in_recovery  = False
                logger.info(
                    f"[{self.name}] RECOVERY COMPLETE — "
                    f"drawdown back to {self.portfolio.drawdown_pct:.1%}. "
                    f"Returning to normal mode after "
                    f"{self.portfolio.recovery_attempt} attempt(s)."
                )
            else:
                self.portfolio.recovery_attempt += 1

    def _build_risk_data(
        self,
        signals: List["Signal"],
        context: "GlobalMarketContext",
    ) -> Dict[str, pd.DataFrame]:
        """Build market data dict for the risk engine (reuses context data)."""
        ctx_market = context.market_data
        risk_data: Dict[str, pd.DataFrame] = {}

        for sig in signals:
            t = sig.ticker
            if t in ctx_market:
                risk_data[t] = ctx_market[t]
            else:
                np.random.seed(abs(hash(t)) % (2 ** 31))
                dates       = pd.date_range(end="2026-03-06", periods=30)
                mock_price  = 150.0 + np.random.randn(30).cumsum()
                risk_data[t] = pd.DataFrame(
                    {"high": mock_price + 2, "low": mock_price - 2, "close": mock_price},
                    index=dates,
                )

        np.random.seed(42)
        risk_data["INDEX"] = pd.DataFrame(
            {"close": 3000 + np.random.randn(100).cumsum()},
            index=pd.date_range(end="2026-03-06", periods=100),
        )
        return risk_data
