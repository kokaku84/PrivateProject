"""
Dynamic exit evaluation for Day Traders (EmotionalAI, StatisticalAI, HunterAI) and SwingAI.

Day traders (1m OHLCV bars, session-sliced to KST window):
  · MORNING 09:00–11:30 / AFTERNOON 13:00–15:30
  · TP hit  → session High   ≥ entry × (1 + tp_pct / 100)
  · SL hit  → session Low    ≤ entry × (1 + sl_pct / 100)  [sl_pct is negative]
  · Neither → Time Cut at last 1m close  (EmotionalAI MORNING 제외 — AFTERNOON까지 홀딩)
  · No 1m data + MANDATORY_CLOSE_AIs → force close at daily bar close (15:20 KST)
  · No 1m data + other AIs           → return None (position held open)

SwingAI (daily bars only — holds 5–10 days, NO intraday time-cut):
  · Exit ONLY on TP=+10% / SL=-3% / daily MA10 breakdown
  · MA10 breakdown = today's Close < 10-day moving average
  · No TIME_CUT trigger

EmotionalAI  — 하루 1회 배팅 (야수의 심장):
  · 진입: MORNING (전날 미국감성 알파)
  · 장중 바-by-바 관리 (simulate_emotional_exit):
    - Hard SL: 동적 ATR 기반 (소형주 고변동 ATR≥3%: 1×ATR 3~5%, 일반: 0.8×ATR 1.5~2.5%)
    - Hard TP: ATR×2.5 (8~25%), 2.5:1 RRR 보장
    - Trailing: TP의 40% 지점 활성, 고가 대비 SL×0.8% 이탈 시 청산
    - TimeCut: 15:20 KST 장 종료 10분 전
    - 하락장(gidx<0.40): SL 0.5% 타이트, TP cap 15%
  · 신규 AFTERNOON 진입 없음 (SESSION_WEIGHTS=0.0)

StatisticalAI — Quant/Risk: +4% TP  | -2.5% SL | mandatory close 15:20 KST
HunterAI      — Breakout:   +3% TP  | -2.0% SL | mandatory close 15:20 KST (45m time-cut)
SwingAI       — Patient:   +10% TP  | -3% SL   | daily MA10 breakdown

MANDATORY_CLOSE_AIs = {EmotionalAI, HunterAI}:
  · No exception allowed — all positions MUST be closed by AFTERNOON session end (15:20 KST)
  · When 1m data unavailable: use daily bar close as exit price (not None)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional
import pandas as pd
import logging

logger = logging.getLogger("TradingEngine")

# ── Per-AI exit thresholds and KST timing labels ──────────────────────────────
EXIT_CONFIG: Dict[str, dict] = {
    "EmotionalAI": {
        # 하루 1회 배팅 — 전날 미국감성 알파, 프리장 진입, 당일 장중 관리 후 EOD 청산
        #
        # 전략:
        #   · MORNING 진입 — 전날 나스닥/섹터 감성 기반 갭업 플레이
        #   · 장중 바-by-바 포지션 관리 (ExecutionSimulator.simulate_emotional_exit)
        #     - Hard SL: -2% → 즉시 손절 (단기 역전 확인)
        #     - Hard TP: +25% → 즉시 익절 (충분히 먹었다)
        #     - Trailing: +10% 마다 추세 확인, 고가 -5% 이탈 시 청산
        #     - TimeCut: 15:20 KST — 장 종료 10분 전 전량 청산
        #   · 당일 15:20 KST 강제청산 (MANDATORY_CLOSE_AIs, 포지션 잔여 시 fallback)
        #
        # 아래 tp_pct/sl_pct는 DayTradingExitEngine 경로(라이브)용 fallback.
        # 백테스트 인트라데이 시뮬레이션은 _run_intraday_position_management()가 기준:
        #   SL 동적: 소형주 고변동(ATR≥3%) → 1×ATR 3~5%, 일반 → 0.8×ATR 1.5~2.5%
        #   TP 동적: ATR×2.5 (8~25%), 2.5:1 RRR 보장
        "tp_pct":        25.0,   # fallback TP (+25%)
        "sl_pct":        -2.0,   # fallback SL (-2%, 라이브 경로 전용)
        "trailing_pct":   5.0,   # 고가 대비 -5% 트레일링 스탑 (fallback)
        "trailing_activate_pct": 10.0,  # +10% 도달 시 트레일링 활성화 (fallback)
        "morning_hold":  True,   # MORNING 타임컷 없음 — 장중 관리로 대체
        "tp_label":      "하드 익절: +25% 달성! 야수의 심장이 옳았다!",
        "sl_label":      "하드 손절: -2% 이탈, 빠르게 손실 차단!",
        "trailing_label":"트레일링 스탑: 고가 -5% 이탈, 이익 보존 청산!",
        "tc_label":      "당일청산 의무: 15:20 KST EOD 강제 청산",
        "entry_time": {"MORNING": "09:00 KST", "AFTERNOON": "N/A (신규진입없음)"},
        "cut_time":   {"MORNING": "N/A (장중관리)", "AFTERNOON": "15:20 KST"},
    },
    "StatisticalAI": {
        # 볼린저 하단 반등 역추세 매매 — 높은 승률, 타이트한 고정 R/R
        # TP +5%: 볼린저 밴드 중간선(MA20) 복귀 예상 수익 (RRR 2:1 확보)
        # SL -2.5%: 지지선 이탈 즉시 기계적 손절 (이탈 확정 구간)
        # 당일청산 필수: AFTERNOON 15:20 KST 이전 전량 청산 (무제한 진입/청산)
        "tp_pct":    5.0,   # 4.0% → 5.0%: SL -2.5% 대비 RRR 2:1 확보
        "sl_pct":   -2.5,
        "tp_label":  "볼린저 반등 완료: +4% 기계적 익절 (통계적 목표가 도달)",
        "sl_label":  "지지선 이탈 확정: -2.5% 시스템 손절 (기계처럼 자른다)",
        "tc_label":  "당일청산 의무: 15:20 KST 강제 청산 (통계적 알파 소멸)",
        "entry_time": {"MORNING": "09:05 KST", "AFTERNOON": "14:00 KST"},
        "cut_time":   {"MORNING": "09:45 KST", "AFTERNOON": "15:20 KST"},
    },
    "SwingAI": {
        # ── End-of-Day exit thresholds (daily bar, AFTERNOON only) ────────────
        # tp_pct / sl_pct are FALLBACK defaults only.
        # Score_with_breakdown() embeds dynamic values in signal reason:
        #   "Risk: -X.X% | Reward: +Y.Y% | RR_Ratio: 1:2"
        # _evaluate_swing_exits_eod() parses these to get per-ticker TP/SL.
        "tp_pct":        10.0,   # fallback TP (+10%)
        "sl_pct":        -3.0,   # fallback SL (-3%)
        "tp_label":      "스윙 목표 달성: TP 도달, 트레일링 스탑 모드 전환",
        "sl_label":      "스윙 손절: SL 이탈, 추세 반전 확인",
        "ma10_label":    "MA10 붕괴: 중기 추세 이탈, 다중일 스윙 청산",
        "trailing_label":"트레일링 스탑: TP 도달 후 고점 -3% 이탈, 추세 종료 청산",
        # ── Intraday HARD STOP thresholds (current price, both sessions) ──────
        # Emergency-only: fires during intraday if current_price hits extreme.
        # Wider than daily TP/SL so that normal daily fluctuation doesn't trigger.
        # Uses current price (last close in market_data) — NO MA, NO time-cut.
        "hard_tp_pct":   15.0,
        "hard_sl_pct":  -10.0,
        "hard_tp_label": "하드 익절: 장중 +15% 긴급 청산 (스윙 이탈 방지)",
        "hard_sl_label": "하드 손절: 장중 -10% 긴급 청산 (대형 손실 방지)",
        "entry_time": {"MORNING": "09:30 KST", "AFTERNOON": "14:00 KST"},
        "cut_time":   {"MORNING": "N/A (swing)", "AFTERNOON": "N/A (swing)"},
    },
    "HunterAI": {
        # 거래량 폭발 단타 — 최단 보유, 당일 무조건 청산
        # TP +3%: 브레이크아웃 단타 목표 (빠르게 먹고 나온다)
        # SL -1.5%: 하드 스탑 축소 → TP 3% / SL 1.5% = RRR 2:1 확보
        # 당일청산 필수: AFTERNOON 15:20 KST 이전 전량 청산 (무제한 진입/청산)
        "tp_pct":    3.0,
        "sl_pct":   -1.5,   # -2.0% → -1.5%: RRR 2:1 확보 (TP 3% / SL 1.5%)
        "tp_label":  "단타 목표 달성: +3% 빠른 익절! 다음 먹이를 찾는다.",
        "sl_label":  "하드 스탑: -2% 이탈, 즉시 컷. 감정 없이 나온다.",
        "tc_label":  "당일청산 의무: 15:20 KST 강제 청산 (45분 타임컷 초과)",
        "entry_time": {"MORNING": "09:00 KST", "AFTERNOON": "13:00 KST"},
        "cut_time":   {"MORNING": "09:45 KST", "AFTERNOON": "15:20 KST"},
    },
}

# AIs that use intraday (1m bar) time-cut logic — SwingAI uses daily EOD path only
DAY_TRADER_AIs: frozenset = frozenset({"EmotionalAI", "StatisticalAI", "HunterAI"})

# AIs that MUST close ALL positions before AFTERNOON session ends (15:20 KST)
# No overnight holds allowed. When 1m data unavailable, use daily close as exit price.
#
# EmotionalAI: P50 (2026-05-20) EMO_MAX_HOLD_DAYS > 1 이면 EOD 강제청산 제외.
#              EOD_HOLD_DAYS <= 1: 당일 강제청산 (기존 동작 보존).
# HunterAI:    거래량 폭발 단타 → 45분 타임컷, 당일 무조건 청산
# StatisticalAI 제외 — 볼린저 반등은 2-7 거래일 소요; 당일 강제청산 시 전략 효과 없음.
# SwingAI 제외       — 정배열 추세 지속 5-14 거래일; 당일 강제청산 불가.
def get_mandatory_close_ais() -> frozenset:
    """Runtime evaluation — reflects EMO_MAX_HOLD_DAYS changes without module reload."""
    try:
        from src.config import settings as _s
        _emo_max_hold = int(getattr(_s, "EMO_MAX_HOLD_DAYS", 1))
    except Exception:
        _emo_max_hold = 1
    if _emo_max_hold <= 1:
        return frozenset({"EmotionalAI", "HunterAI"})
    return frozenset({"HunterAI"})  # P50: EmotionalAI excluded (multi-day hold)


# Legacy module-level name — computed once at import; callers that need
# runtime re-evaluation should call get_mandatory_close_ais() directly.
MANDATORY_CLOSE_AIs: frozenset = get_mandatory_close_ais()


@dataclass
class ExitResult:
    """Outcome of one dynamic exit evaluation for a single position."""
    ai_name:           str
    ticker:            str
    company:           str           # Korean company name for briefing
    entry_price:       float
    exit_price:        float
    shares:            float
    pnl_pct:           float         # (exit − entry) / entry × 100
    pnl_krw:           float         # realized KRW gain/loss
    trigger:           str           # "TAKE_PROFIT" | "STOP_LOSS" | "TIME_CUT" | "TRAILING_STOP" | "MA10_BREAKDOWN"
    trigger_label_kor: str           # Korean drama label
    session:           str
    entry_time_label:  str           # e.g. "08:45 KST"
    cut_time_label:    str           # e.g. "09:45 KST"
    max_pnl:           float = 0.0  # MFE — Maximum Favorable Excursion (best bar %)
    min_pnl:           float = 0.0  # MAE — Maximum Adverse Excursion (worst bar %)


class DayTradingExitEngine:
    """
    Evaluates dynamic exit conditions for day-trading AIs using daily OHLCV bars.

    Called after entry execution in each session.  Returns ExitResult objects
    so the scheduler can apply the sells and update the briefing.
    """

    def evaluate_session(
        self,
        session:           str,
        ai_name:           str,
        positions:         Dict[str, tuple],   # ticker → (entry_price, shares, company)
        market_data:       Dict[str, "pd.DataFrame"],
        intraday_data_1m:  Optional[Dict[str, "pd.DataFrame"]] = None,
    ) -> List[ExitResult]:
        """
        Evaluate exit conditions for all open positions of one AI.

        Args:
            session:          "MORNING" | "AFTERNOON"
            ai_name:          "EmotionalAI" | "StatisticalAI"
            positions:        {ticker: (entry_price, shares, company_name)}
            market_data:      daily OHLCV DataFrames (fallback when 1m unavailable)
            intraday_data_1m: 1-minute OHLCV DataFrames (preferred — session-sliced TP/SL)

        Returns:
            List[ExitResult] — one per position evaluated.
        """
        if ai_name not in EXIT_CONFIG:
            return []
        cfg = EXIT_CONFIG[ai_name]
        results: List[ExitResult] = []
        for ticker, (entry_price, shares, company) in positions.items():
            intraday_1m = intraday_data_1m.get(ticker) if intraday_data_1m else None
            r = self._evaluate_one(
                ai_name, ticker, company, entry_price, shares,
                session, market_data, cfg,
                intraday_1m=intraday_1m,
            )
            if r is not None:
                results.append(r)
                self._log_exit(r)
        return results

    # ── Internal helpers ─────────────────────────────────────────────────────

    def _evaluate_one(
        self,
        ai_name:     str,
        ticker:      str,
        company:     str,
        entry_price: float,
        shares:      float,
        session:     str,
        market_data: Dict[str, "pd.DataFrame"],
        cfg:         dict,
        intraday_1m: Optional["pd.DataFrame"] = None,
    ) -> Optional[ExitResult]:
        if entry_price <= 0 or shares <= 0:
            return None

        entry_time = cfg["entry_time"].get(session, "N/A KST")
        cut_time   = cfg["cut_time"].get(session, "N/A KST")
        tp_price   = entry_price * (1.0 + cfg["tp_pct"] / 100.0)
        sl_price   = entry_price * (1.0 + cfg["sl_pct"] / 100.0)

        # ── Primary: 1-minute bars (session-sliced for accurate TP/SL) ─────────
        morning_hold = cfg.get("morning_hold", False)
        trailing_pct = cfg.get("trailing_pct")

        if intraday_1m is not None and not intraday_1m.empty:
            session_df = self._slice_session_1m(intraday_1m, session)
            if not session_df.empty:
                bar_high  = float(session_df["high"].max())
                bar_low   = float(session_df["low"].min())
                bar_close = float(session_df["price"].iloc[-1]
                                  if "price" in session_df.columns
                                  else session_df["close"].iloc[-1])
                logger.debug(
                    f"[DayTrading] 1m bars: {ticker} {session} "
                    f"H={bar_high:,.0f} L={bar_low:,.0f} C={bar_close:,.0f}"
                )
                # MFE/MAE from session extremes
                mfe = round((bar_high - entry_price) / (entry_price or 1) * 100, 2)
                mae = round((bar_low  - entry_price) / (entry_price or 1) * 100, 2)

                # Hard TP — 어떤 세션에서도 즉시 청산
                if bar_high >= tp_price:
                    return self._make_exit(
                        ai_name, ticker, company, entry_price, tp_price, shares,
                        "TAKE_PROFIT", cfg["tp_label"], session, entry_time, cut_time,
                        max_pnl=mfe, min_pnl=mae,
                    )
                # Hard SL — 어떤 세션에서도 즉시 청산
                if bar_low <= sl_price:
                    return self._make_exit(
                        ai_name, ticker, company, entry_price, sl_price, shares,
                        "STOP_LOSS", cfg["sl_label"], session, entry_time, cut_time,
                        max_pnl=mfe, min_pnl=mae,
                    )

                # Trailing stop — AFTERNOON 세션에서만 적용 (이익 보존)
                # 세션 고점 대비 -trailing_pct% 이탈 시 청산
                if trailing_pct and session == "AFTERNOON":
                    trail_price = bar_high * (1.0 - trailing_pct / 100.0)
                    if bar_low <= trail_price:
                        trail_exit = max(trail_price, bar_low)
                        return self._make_exit(
                            ai_name, ticker, company, entry_price, trail_exit, shares,
                            "TRAILING_STOP",
                            cfg.get("trailing_label", "트레일링 스탑 발동"),
                            session, entry_time, cut_time,
                            max_pnl=mfe, min_pnl=mae,
                        )

                # morning_hold=True: MORNING 타임컷 생략 → AFTERNOON까지 포지션 유지
                if morning_hold and session == "MORNING":
                    logger.debug(
                        f"[DayTrading] {ai_name} {ticker} — MORNING 타임컷 없음, "
                        f"AFTERNOON까지 홀딩"
                    )
                    return None

                # Standard TIME_CUT (다른 AI 또는 AFTERNOON 세션 종료)
                return self._make_exit(
                    ai_name, ticker, company, entry_price, bar_close, shares,
                    "TIME_CUT", cfg["tc_label"], session, entry_time, cut_time,
                    max_pnl=mfe, min_pnl=mae,
                )

        # No real 1m data available.
        # MANDATORY_CLOSE_AIs (HunterAI, StatisticalAI) MUST close using daily close.
        # Other AIs (EmotionalAI) hold the position open.
        if ai_name in MANDATORY_CLOSE_AIs:
            daily_close = self._get_daily_close(ticker, market_data)
            if daily_close is not None and daily_close > 0:
                logger.warning(
                    f"[DayTrading] {ai_name} {ticker} — 1m 데이터 없음 → "
                    f"당일청산 의무 (일봉 종가 {daily_close:,.0f} KRW 사용)"
                )
                return self._make_exit(
                    ai_name, ticker, company, entry_price, daily_close, shares,
                    "TIME_CUT", cfg["tc_label"], session,
                    cfg["entry_time"].get(session, "N/A KST"),
                    cfg["cut_time"].get(session, "15:20 KST"),
                )
            # No daily close either — still force a best-effort exit at entry price (0% P&L)
            logger.error(
                f"[DayTrading] {ai_name} {ticker} — 1m·일봉 모두 없음 → "
                f"진입가 그대로 강제청산 (0% P&L)"
            )
            return self._make_exit(
                ai_name, ticker, company, entry_price, entry_price, shares,
                "TIME_CUT", cfg["tc_label"] + " [가격 없음: 진입가 청산]", session,
                cfg["entry_time"].get(session, "N/A KST"),
                cfg["cut_time"].get(session, "15:20 KST"),
            )

        logger.warning(
            f"[DayTrading] No 1m data for {company} ({ticker}) — "
            f"exit evaluation skipped. Position held open."
        )
        return None

    @staticmethod
    def _slice_session_1m(
        df: "pd.DataFrame", session: str
    ) -> "pd.DataFrame":
        """
        Slice a 1-minute OHLCV DataFrame to the active KST trading window.

        MORNING:   09:00–11:30 KST
        AFTERNOON: 13:00–15:30 KST

        Handles both UTC-aware and tz-naive indexes gracefully.
        """
        try:
            idx = df.index
            if hasattr(idx, "tz") and idx.tz is not None:
                idx_kst = idx.tz_convert("Asia/Seoul")
            else:
                # Assume UTC if tz-naive (yfinance default on some platforms)
                idx_kst = idx.tz_localize("UTC").tz_convert("Asia/Seoul")

            hours = idx_kst.hour + idx_kst.minute / 60.0
            if session == "MORNING":
                mask = (hours >= 9.0) & (hours <= 11.5)
            else:
                mask = (hours >= 13.0) & (hours <= 15.5)
            return df.iloc[mask.values]
        except Exception:
            # If timezone conversion fails, return the full frame unchanged
            return df

    @staticmethod
    def _make_exit(
        ai_name, ticker, company, entry, exit_px, shares,
        trigger, label, session, entry_time, cut_time,
        max_pnl: float = 0.0, min_pnl: float = 0.0,
    ) -> ExitResult:
        pnl_pct = round((exit_px - entry) / (entry or 1) * 100, 2)
        pnl_krw = round((exit_px - entry) * shares, 0)
        return ExitResult(
            ai_name=ai_name, ticker=ticker, company=company,
            entry_price=entry, exit_price=exit_px, shares=shares,
            pnl_pct=pnl_pct, pnl_krw=pnl_krw,
            trigger=trigger, trigger_label_kor=label,
            session=session, entry_time_label=entry_time, cut_time_label=cut_time,
            max_pnl=max_pnl, min_pnl=min_pnl,
        )

    @staticmethod
    def _get_daily_close(ticker: str, market_data: Dict[str, "pd.DataFrame"]) -> Optional[float]:
        """일봉 데이터의 마지막 종가를 반환한다. 없으면 None."""
        df = market_data.get(ticker)
        if df is None or df.empty:
            return None
        for col in ("close", "price"):
            if col in df.columns:
                val = df[col].dropna()
                if not val.empty:
                    return float(val.iloc[-1])
        return None

    @staticmethod
    def _col(row: "pd.Series", names: tuple, default: float) -> float:
        for n in names:
            if n in row.index and pd.notna(row[n]):
                return float(row[n])
        return default

    @staticmethod
    def _log_exit(r: ExitResult) -> None:
        icon = {"TAKE_PROFIT": "✅", "STOP_LOSS": "❌", "TIME_CUT": "⏰", "MA10_BREAKDOWN": "📉"}.get(r.trigger, "→")
        logger.info(
            f"[DayTrading] {icon} {r.ai_name} {r.trigger} | "
            f"{r.company} ({r.ticker}) | "
            f"entry={r.entry_price:,.0f} → exit={r.exit_price:,.0f} KRW | "
            f"P&L {r.pnl_pct:+.2f}% ({r.pnl_krw:+,.0f} KRW) | "
            f"MFE={r.max_pnl:+.2f}% MAE={r.min_pnl:+.2f}% | {r.trigger_label_kor}"
        )
