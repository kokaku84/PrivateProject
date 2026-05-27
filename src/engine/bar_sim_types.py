"""
bar_sim_types — BarSimulator 전용 데이터 클래스 정의.

Pipeline 타입(FillRecord, SizedCandidate)과 독립적으로 설계.
Phase 1은 병렬 구현(Pipeline 미수정), Phase 3에서 통합 예정.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, List


# ---------------------------------------------------------------------------
# T+1 체결 대기 큐
# ---------------------------------------------------------------------------

@dataclass
class PendingOrder:
    """T+1 체결 대기 큐 항목.

    signal_bar.close 기준 신호 → fill_bar(=signal_bar+1).open 체결.
    fill_bar >= 360 이면 드롭 (마지막봉 신호 불가).
    """
    ai_name:      str
    ticker:       str
    action:       str           # "BUY"
    qty:          int
    signal_price: float         # 신호 시점 가격 (signal_bar.close)
    signal_bar:   int
    fill_bar:     int           # signal_bar + 1
    score:        float
    confidence:   float
    reason:       str
    dialogue:     str
    sector:       str
    company:      str
    session:      str           # "MORNING" | "AFTERNOON"
    order_id:     str


# ---------------------------------------------------------------------------
# 오픈 포지션 상태
# ---------------------------------------------------------------------------

@dataclass
class PositionState:
    """오픈 포지션 — SL / TP / Trailing / TimeCut / EOD 청산 관리.

    trail_pct        : trailing stop 발동 비율 (양수 저장, e.g. 0.05 → trail_high의 5% 하락)
    trail_activate_pct: trailing 활성화 임계 (양수, e.g. 0.10 → +10% 도달 시 활성화)
    tcut_bar         : 타임컷 봉 인덱스 (HunterAI = entry_bar+45, 나머지 = 350 or 999)
    eod_force_bar    : EOD 강제청산 봉 (SwingAI = 999 = 강제청산 없음)
    hard_tp_pct      : SwingAI 전용 긴급 익절 임계 (양수)
    hard_sl_pct      : SwingAI 전용 긴급 손절 임계 (음수, e.g. -0.10)
    """
    ai_name:             str
    ticker:              str
    entry_price:         float
    entry_bar:           int
    qty:                 int
    sl_pct:              float          # 손절 임계 (음수, e.g. -0.02)
    tp_pct:              float          # 익절 임계 (양수, e.g.  0.03)
    trail_activate_pct:  float = 0.0   # trailing 활성화 임계 (양수 fraction)
    trail_pct:           float = 0.0   # trailing stop 비율 (양수 fraction)
    trail_high:          float = 0.0   # trailing 고점 추적값 (entry_price로 초기화)
    trail_active:        bool  = False
    tcut_bar:            int   = 999   # 타임컷 봉
    eod_force_bar:       int   = 350   # EOD 강제청산 봉
    hard_tp_pct:         float = 0.0   # SwingAI 긴급 익절 (양수 fraction)
    hard_sl_pct:         float = 0.0   # SwingAI 긴급 손절 (음수 fraction)
    session:             str   = "MORNING"
    order_id:            str   = ""


# ---------------------------------------------------------------------------
# AI별 스캔 윈도우 명세
# ---------------------------------------------------------------------------

@dataclass
class AIWindowSpec:
    """AI별 봉 스캔 범위 + 청산 정책.

    scan_bars         : frozenset[int] — O(1) 봉 인덱스 조회
    eod_force_close   : True → _force_eod_fallback()에서 잔여 포지션 강제 청산
    eod_close_bar     : EOD 강제청산 봉 인덱스
                        (HunterAI per-position 계산 시 999 사용, 실제는 entry+45)
    max_new_positions : 하루 신규 진입 최대 수
    """
    ai_name:           str
    scan_bars:         FrozenSet[int]
    eod_force_close:   bool
    eod_close_bar:     int
    max_new_positions: int


# ---------------------------------------------------------------------------
# 체결 기록 (BUY + SELL 통합)
# ---------------------------------------------------------------------------

@dataclass
class BarFill:
    """봉 단위 체결 기록.

    exit_trigger : SELL 시 청산 원인.
        "STOP_LOSS" | "TAKE_PROFIT" | "HARD_TP" | "HARD_SL"
        | "TRAILING_STOP" | "TIME_CUT" | "EOD_FORCE" | "EOD_FALLBACK"
        | "" (BUY 체결은 빈 문자열)
    """
    ai_name:          str
    ticker:           str
    action:           str           # "BUY" | "SELL"
    qty:              int
    price:            float
    bar_idx:          int
    session:          str           # "MORNING" | "AFTERNOON"
    reason:           str
    dialogue:         str
    score:            float
    confidence:       float
    sector:           str
    company:          str
    order_id:         str
    realized_pnl_krw: float = 0.0
    exit_trigger:     str   = ""


# ---------------------------------------------------------------------------
# 하루 시뮬레이션 결과
# ---------------------------------------------------------------------------

@dataclass
class DayResult:
    """하루 시뮬레이션 전체 결과 컨테이너."""

    date:  str
    fills: List[BarFill] = field(default_factory=list)

    # ── 편의 조회 ──────────────────────────────────────────────────────────────

    def morning_fills(self) -> List[BarFill]:
        return [f for f in self.fills if f.session == "MORNING"]

    def afternoon_fills(self) -> List[BarFill]:
        return [f for f in self.fills if f.session == "AFTERNOON"]

    def fills_by_ai(self, ai_name: str) -> List[BarFill]:
        return [f for f in self.fills if f.ai_name == ai_name]

    def buy_fills(self) -> List[BarFill]:
        return [f for f in self.fills if f.action == "BUY"]

    def sell_fills(self) -> List[BarFill]:
        return [f for f in self.fills if f.action == "SELL"]

    def realized_pnl_krw(self) -> float:
        """전체 실현손익 합계 (KRW)."""
        return sum(f.realized_pnl_krw for f in self.fills if f.action == "SELL")

    def summary(self) -> dict:
        """간단한 요약 딕셔너리."""
        sells = self.sell_fills()
        wins  = [f for f in sells if f.realized_pnl_krw > 0]
        return {
            "date":          self.date,
            "total_fills":   len(self.fills),
            "buy_count":     len(self.buy_fills()),
            "sell_count":    len(sells),
            "win_count":     len(wins),
            "loss_count":    len(sells) - len(wins),
            "realized_pnl":  self.realized_pnl_krw(),
        }
