"""
Phase 4-B: ATR 기반 동적 청산 엔진 (R:R 최적화 버전)

청산 우선순위:
  1. ATR_TP       : entry + k_tp × ATR 도달 (익절)
  2. STAIR_TRAIL  : 3단계 계단식 이익보존 (MFE 2/3/5/8% 구간별 보존율)
  3. CHANDELIER   : MFE_peak - k_trail × ATR (ATR 기반 트레일)
  4. ATR_SL       : entry - k_sl × ATR (손절), 최대 -3% 캡
  5. HARD_SL      : MIN_HOLD 보호 구간 -3% 하드 손절

R:R 연구 결과 (1,877건):
  현재: R:R=1.529, EV=-0.639%, Kelly=-16.85%
  목표: R:R=1.736, EV=+0.348%, Kelly=+8.49%

계단식 보존율 (실증 최적값):
  MFE ≥ 2%: 25% 보존  MFE ≥ 3%: 40% 보존
  MFE ≥ 5%: 55% 보존  MFE ≥ 8%: 65% 보존
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ExitDecision:
    should_exit: bool
    trigger:     str    # "ATR_SL"|"ATR_TP"|"CHANDELIER_TRAIL"|"STAIR_TRAIL"|"HOLD"
    exit_price:  float
    reason:      str


# 3단계 계단식 이익보존 테이블: (MFE_임계% , 보존율)
# MFE가 임계값에 도달하면 해당 보존율 × MFE를 최소 이익으로 보장
_STAIR_STEPS = [
    (8.0, 0.65),
    (5.0, 0.55),
    (3.0, 0.40),
    (2.0, 0.25),
]


class DynamicExitEngine:
    """
    ATR-14 기반 동적 손절/익절 + 계단식 이익보존 + 샹들리에 트레일.

    Args:
        k_sl:       손절 ATR 배수 (기본 1.5)
        k_tp:       익절 ATR 배수 (기본 3.0)
        k_trail:    샹들리에 트레일 ATR 배수 (기본 2.0)
        hard_sl_pct: HARD_SL 캡 % (기본 -3.0, 연구 기반 최적값)
    """

    def __init__(
        self,
        k_sl:        float = 1.5,
        k_tp:        float = 3.0,
        k_trail:     float = 2.0,
        hard_sl_pct: float = -3.0,
    ) -> None:
        self.k_sl        = k_sl
        self.k_tp        = k_tp
        self.k_trail     = k_trail
        self.hard_sl_pct = hard_sl_pct  # 음수 (e.g. -3.0 = -3%)

    def compute_atr14(self, ohlcv: pd.DataFrame) -> float:
        """ATR-14 계산. 데이터 부족 시 close 기준 1.5% 반환."""
        if ohlcv is None or len(ohlcv) < 2:
            return 0.0
        try:
            price_col = "close" if "close" in ohlcv.columns else "price"
            h = ohlcv["high"].astype(float)  if "high" in ohlcv.columns else ohlcv[price_col].astype(float)
            l = ohlcv["low"].astype(float)   if "low"  in ohlcv.columns else ohlcv[price_col].astype(float)
            c = ohlcv[price_col].astype(float)
            tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
            atr = float(tr.tail(14).mean())
            return atr if atr > 0 else float(c.iloc[-1]) * 0.015
        except Exception:
            return 0.0

    def compute_mfe_peak(self, ohlcv: pd.DataFrame, entry_date: str) -> float:
        """
        진입일 이후 고가 최대치 (MFE peak price).
        계단식 트레일 + 샹들리에 공통 기준점.
        """
        if ohlcv is None or ohlcv.empty:
            return 0.0
        try:
            col = "date" if "date" in ohlcv.columns else ohlcv.index.name or None
            if col and col in ohlcv.columns:
                mask = pd.to_datetime(ohlcv[col]) >= pd.to_datetime(entry_date)
                sub = ohlcv[mask]
            else:
                sub = ohlcv
            h_col = "high" if "high" in sub.columns else ("close" if "close" in sub.columns else "price")
            return float(sub[h_col].astype(float).max()) if not sub.empty else 0.0
        except Exception:
            return 0.0

    def _stair_floor(self, entry_price: float, mfe_peak: float) -> float:
        """
        계단식 이익보존 플로어 가격 계산.

        MFE 달성 구간에 따라 최소 보존 수익률을 적용해
        이익을 반납하지 않도록 floor 가격 반환.
        mfe_peak <= entry 이면 0.0 반환 (미활성).
        """
        if mfe_peak <= entry_price:
            return 0.0
        mfe_pct = (mfe_peak - entry_price) / entry_price * 100.0
        for threshold, retention in _STAIR_STEPS:
            if mfe_pct >= threshold:
                floor_pct = mfe_pct * retention
                return entry_price * (1.0 + floor_pct / 100.0)
        return 0.0

    def check(
        self,
        entry_price:  float,
        entry_date:   str,
        today_close:  float,
        today_high:   float,
        today_low:    float,
        ohlcv:        pd.DataFrame,
        hold_days:    int = 0,
        min_hold:     int = 4,
    ) -> ExitDecision:
        """
        당일 OHLCV 기반 청산 판단.

        청산 우선순위:
          MIN_HOLD 보호(Day 1~3): ATR_TP → HARD_SL(-3%) → HOLD
          정상 구간(Day 4+):      ATR_TP → STAIR_TRAIL → CHANDELIER → ATR_SL(-3%캡) → HOLD
        """
        if entry_price <= 0:
            return ExitDecision(False, "HOLD", today_close, "entry_price=0")

        atr = self.compute_atr14(ohlcv)
        if atr <= 0:
            return ExitDecision(False, "HOLD", today_close, "ATR=0, no data")

        tp_price = entry_price + self.k_tp * atr
        tp_pct   = (tp_price - entry_price) / entry_price * 100

        # ── MIN_HOLD 보호 구간 (Day 1 ~ min_hold-1) ──────────────────────────
        # TP만 허용. 손절은 HARD_SL(-3%) 캡으로만.
        hard_sl  = entry_price * (1.0 + self.hard_sl_pct / 100.0)
        if hold_days < min_hold:
            if today_high >= tp_price:
                return ExitDecision(
                    True, "ATR_TP", tp_price,
                    f"Trigger: ATR_TP | Stance: SELL | "
                    f"Detail: +{tp_pct:.1f}% TP(k={self.k_tp}×ATR={atr:.0f}) hit (hold={hold_days}d<{min_hold}d)"
                )
            if today_low <= hard_sl:
                return ExitDecision(
                    True, "ATR_SL", hard_sl,
                    f"Trigger: ATR_SL | Stance: SELL | "
                    f"Detail: HARD_SL {self.hard_sl_pct:.0f}% hit (hold={hold_days}d, protected)"
                )
            return ExitDecision(False, "HOLD", today_close,
                                f"MIN_HOLD 보호 구간 (hold={hold_days}d/{min_hold}d)")

        # ── 정상 구간 (Day min_hold+) ─────────────────────────────────────────

        # 1. TP 우선
        if today_high >= tp_price:
            return ExitDecision(
                True, "ATR_TP", tp_price,
                f"Trigger: ATR_TP | Stance: SELL | "
                f"Detail: +{tp_pct:.1f}% TP(k={self.k_tp}×ATR={atr:.0f}) hit"
            )

        mfe_peak = self.compute_mfe_peak(ohlcv, entry_date)
        mfe_pct  = (mfe_peak - entry_price) / entry_price * 100.0 if mfe_peak > entry_price else 0.0

        # 2. 계단식 이익보존 트레일 (STAIR_TRAIL)
        # MFE ≥ 2% 달성 시 보존율(25~65%)만큼 이익 floor 설정
        stair_price = self._stair_floor(entry_price, mfe_peak)
        if stair_price > 0 and today_close <= stair_price:
            floor_pct = (stair_price - entry_price) / entry_price * 100.0
            # 청산가 = 플로어 가격 (stop order 체결 기준, today_close가 더 낮더라도 floor에서 청산)
            exit_px = max(stair_price, today_low)
            return ExitDecision(
                True, "STAIR_TRAIL", exit_px,
                f"Trigger: STAIR_TRAIL | Stance: SELL | "
                f"Detail: MFE={mfe_pct:.1f}% floor={floor_pct:.1f}% "
                f"(stair={stair_price:,.0f} hold={hold_days}d)"
            )

        # 3. 샹들리에 트레일링: MFE ≥ 2×ATR 달성 시 peak - k_trail×ATR
        if mfe_peak > 0 and (mfe_peak - entry_price) >= 2.0 * atr:
            trail_price = mfe_peak - self.k_trail * atr
            if today_close <= trail_price:
                exit_px = max(trail_price, today_low)
                return ExitDecision(
                    True, "CHANDELIER_TRAIL", exit_px,
                    f"Trigger: CHANDELIER_TRAIL | Stance: SELL | "
                    f"Detail: MFE_peak={mfe_peak:,.0f}(+{mfe_pct:.1f}%) "
                    f"trail={trail_price:,.0f} (k={self.k_trail}×ATR={atr:.0f})"
                )

        # 4. ATR SL: -3% 캡 적용 (max(ATR_SL, HARD_SL))
        sl_atr   = entry_price - self.k_sl * atr
        sl_price = max(sl_atr, hard_sl)  # ATR SL이 -3%보다 좁으면 -3%로 캡
        sl_pct   = (sl_price - entry_price) / entry_price * 100
        if today_low <= sl_price:
            return ExitDecision(
                True, "ATR_SL", sl_price,
                f"Trigger: ATR_SL | Stance: SELL | "
                f"Detail: {sl_pct:.1f}% SL hit (ATR={atr:.0f} cap={self.hard_sl_pct:.0f}%)"
            )

        # HOLD
        stair_info = f" Stair={stair_price:,.0f}" if stair_price > 0 else ""
        trail_info = f" ChandelierTrail={mfe_peak - self.k_trail * atr:,.0f}" if mfe_peak > 0 else ""
        return ExitDecision(False, "HOLD", today_close,
                            f"HOLD: SL={sl_price:,.0f}{stair_info}{trail_info} TP={tp_price:,.0f}")


# 싱글턴 (파이프라인에서 공유) — hard_sl_pct=-3% (R:R 연구 최적값)
_default_engine  = DynamicExitEngine(k_sl=1.5, k_tp=3.0, k_trail=2.0, hard_sl_pct=-3.0)
# 52W_HIGH 전용 — 브레이크아웃은 변동성이 크므로 -6% 캡 허용
_52w_engine      = DynamicExitEngine(k_sl=1.5, k_tp=3.0, k_trail=2.0, hard_sl_pct=-6.0)
# SIDEWAYS 전용 — 횡보장 단기 익절: k_tp=2.0×ATR (기본 3.0 대비 좁은 TP)
_sideways_engine = DynamicExitEngine(k_sl=1.5, k_tp=2.0, k_trail=2.0, hard_sl_pct=-3.0)


def check_dynamic_exit(
    entry_price:  float,
    entry_date:   str,
    today_close:  float,
    today_high:   float,
    today_low:    float,
    ohlcv:        pd.DataFrame,
    hold_days:    int = 0,
    min_hold:     int = 4,
    hard_sl_pct:  float = -3.0,
    sideways_mode: bool = False,
) -> ExitDecision:
    """편의 함수.

    hard_sl_pct:   -3.0 (기본) 또는 신호별 오버라이드 (e.g. 52W_HIGH=-6.0).
    sideways_mode: True → k_tp=2.0×ATR (SIDEWAYS 레짐 단기 익절).
    """
    if sideways_mode:
        engine = _sideways_engine
    elif hard_sl_pct == -6.0:
        engine = _52w_engine
    elif hard_sl_pct == -3.0:
        engine = _default_engine
    else:
        engine = DynamicExitEngine(k_sl=1.5, k_tp=3.0, k_trail=2.0, hard_sl_pct=hard_sl_pct)
    return engine.check(
        entry_price, entry_date, today_close, today_high, today_low,
        ohlcv, hold_days, min_hold,
    )
