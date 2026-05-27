"""
BarSimulator — 봉 단위 워크포워드 시뮬레이션 엔진.

Pipeline.run_session()을 대체 — 장중봉을 시간 순으로 재생하며
신호 생성·체결·청산을 수행한다.

해결하는 3가지 편향:
  스코어링 편향 : 전체 데이터 일괄 스코어링 → 봉 스캔 윈도우 단위 스코어링
  청산 편향    : 세션 후처리 SL/TP        → 매봉 SL/TP 체크
  진입가 편향  : 세션 시작 단일 가격       → T+1 체결 (signal_bar+1 open)

[AI별 스캔 윈도우]  (KST 기준 — bar 0 = 09:00 KST)
  EmotionalAI  : 09:00 (단 1회)          | max  1 포지션 | EOD 14:50
  HunterAI     : 09:00–10:30             | max 4 포지션 | TCut entry+45분
  StatisticalAI: 09:30, 13:00–14:00      | max 4 포지션 | EOD 14:50
  SwingAI      : 14:00–14:30             | max 10 포지션 | EOD 없음 (멀티데이)

[봉 간격 자동 감지 — cascade]
  1m → 5m → 30m → 1h 순으로 가장 세밀한 available 파일 선택.
  스캔 윈도우 / TCut 기준 봉 인덱스는 감지된 간격에 맞게 자동 계산.

[메인 루프 순서 — 매봉]
  A. _fill_pending_orders()   T+1 체결 (next-bar open)
  B. _update_trail_highs()    trailing 고점 갱신
  C. _check_exits()           SL > TP > Hard > Trail > TCut > EOD
  D. _run_ai_scan()           해당봉 AI만 스캔 → 주문 큐잉

사용법:
    sim = BarSimulator(
        date="2025-08-27",
        strategies={"EmotionalAI": emotional, "HunterAI": hunter, ...},
        market_data=daily_ohlcv_dict,
        context=global_ctx,
    )
    result = sim.run_day()
    print(result.summary())
    print(result.realized_pnl_krw())
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.config import settings
from src.engine.bar_sim_types import (
    AIWindowSpec,
    BarFill,
    DayResult,
    PendingOrder,
    PositionState,
)
from src.engine.day_trading_exit_engine import EXIT_CONFIG
from src.engine.indicator_store import IndicatorStore, precompute
from src.utils.logger import logger


# ── 엔진 상수 ──────────────────────────────────────────────────────────────────
_MIN_SIGNAL_SCORE: float = 20.0       # 글로벌 하한 (Pipeline 호환)
_MAX_TRADE_PCT:    float = 0.20       # 자본 대비 최대 1거래 비중
_MAX_PRICE_KRW:    int   = 300_000    # 이 이상 주가는 매수 거부

# 가격 티어별 SL/TP 배수 — 전 AI 공통 적용 (R/R 비율 유지)
# 저가주일수록 호가 노이즈가 SL/TP 거리보다 커지므로 구간을 비례 확대.
# sl_pct / tp_pct 에만 적용 (hard_tp/hard_sl/trail 등 특수 파라미터는 유지).
# 배수: < 2,000원 → ×2.0,  2,000~4,999원 → ×1.33,  ≥ 5,000원 → ×1.0
_PRICE_TIER_MULT: List[Tuple[int, float]] = [
    (2_000, 2.00),   # < 2,000원: 2배  (1,600원 기준 SL 22원 → 32원 이상 확보)
    (5_000, 1.33),   # 2,000~4,999원: 1.33배
]   # ≥ 5,000원: 배수 없음 (기본값 유지)


def _apply_price_tier(cfg: dict, fill_price: float) -> dict:
    """진입가 기준으로 SL/TP를 비례 조정.

    - trailing_pct > 0 인 AI (EmotionalAI 등): SL만 확대, TP 유지
      → TP가 이미 거대 (e.g. +25%)하고 trailing stop이 실제 청산 담당
    - trailing 없는 AI (HunterAI, StatisticalAI, SwingAI): SL+TP 함께 확대
      → R/R 비율 유지

    hard_tp_pct / hard_sl_pct / trailing 파라미터는 건드리지 않음.
    """
    mult = 1.0
    for price_ceil, m in _PRICE_TIER_MULT:
        if fill_price < price_ceil:
            mult = m
            break
    if mult == 1.0:
        return cfg

    sl = cfg.get("sl_pct", -2.0)
    tp = cfg.get("tp_pct",  3.0)

    has_trailing = cfg.get("trailing_pct", 0.0) > 0
    if has_trailing:
        # 트레일링 스탑 보유 AI: SL만 확대 (TP는 trailing이 먼저 발동)
        return {**cfg, "sl_pct": round(sl * mult, 2)}
    else:
        # trailing 없는 AI: SL+TP 함께 확대 (R/R 비율 유지)
        return {**cfg,
                "sl_pct": round(sl * mult, 2),
                "tp_pct": round(tp * mult, 2)}

# AI별 최소 진입 스코어 (글로벌 하한보다 엄격한 AI는 여기서 설정)
_AI_MIN_SCORES: Dict[str, float] = {
    "EmotionalAI":    70.0,   # 야수의 심장 — 확신 없으면 패스 (39.8에서 손절 방지)
    "HunterAI":       80.0,   # 4필터 통과 시 자연히 80+ — 명시적 가드
    "StatisticalAI":  65.0,   # 50→65: 강한 BB 하단 셋업만 진입 (방향성 미약 구간 제거)
    "SwingAI":        20.0,   # 추세 판단 특성상 관대하게 유지
}

# BarSimulator 전용 EXIT 파라미터 오버라이드
# (Pipeline EXIT_CONFIG를 수정하지 않고 BarSimulator에만 적용)
_BAR_SIM_EXIT_OVERRIDES: Dict[str, dict] = {
    "StatisticalAI": {
        "tp_pct":  2.0,   # 5.0% → 2.0%: 일중 볼린저 반등 실현 범위 현실화
        "sl_pct": -1.5,   # -2.5% → -1.5%: 빠른 손절 (TP 2.0% 대비 R/R 4:3)
    },
}

# 봉 간격 cascade: 가장 세밀한 것부터 시도
_INTERVAL_CASCADE: List[Tuple[str, int]] = [
    ("1m",  360),   # 09:00–14:59 = 360분봉
    ("5m",   72),   # 09:00–14:55 = 72 × 5분봉
    ("30m",  12),   # 09:00–14:30 = 12 × 30분봉
    ("1h",    6),   # 09:00–14:00 = 6 × 60분봉
]

# KST 기준 MORNING/AFTERNOON 구분 시각 = 12:00 (09:00 + 3h = 180분 오프셋)
_AFTERNOON_OFFSET_MIN: int = 180  # 09:00 KST 기준 3시간 후


# ── 동적 스캔 윈도우 계산 ─────────────────────────────────────────────────────

def _build_window_specs(interval_min: int, bar_count: int) -> Dict[str, AIWindowSpec]:
    """KST 시각 기반 스캔 윈도우를 봉 간격에 맞게 동적 계산.

    Args:
        interval_min : 봉 간격 (분), e.g. 1/5/30/60
        bar_count    : 하루 전체 봉 수

    Returns:
        AI별 AIWindowSpec 딕셔너리 (frozenset 기반 O(1) 조회)
    """
    def _kst_to_bar(h: int, m: int) -> int:
        """KST 시:분 → bar 인덱스 (bar 0 = 09:00 KST)."""
        offset = h * 60 + m - 9 * 60   # 09:00 KST 기준
        bar    = max(0, offset // interval_min)
        return min(bar, bar_count - 1)

    def _kst_range(h1: int, m1: int, h2: int, m2: int) -> frozenset:
        """[KST h1:m1, KST h2:m2] 범위 봉 인덱스 frozenset."""
        return frozenset(range(_kst_to_bar(h1, m1), _kst_to_bar(h2, m2) + 1))

    eod_bar         = _kst_to_bar(14, 50)   # 14:50 KST ≈ 350 for 1m
    # HunterAI TCut = entry + 45분 (봉 간격으로 환산, 최소 1봉)
    hunter_tcut_off = max(1, 45 // interval_min)

    return {
        "EmotionalAI": AIWindowSpec(
            ai_name="EmotionalAI",
            scan_bars=frozenset([0]),
            eod_force_close=True,
            eod_close_bar=eod_bar,
            max_new_positions=1,
        ),
        "HunterAI": AIWindowSpec(
            ai_name="HunterAI",
            scan_bars=_kst_range(9, 0, 10, 30),
            eod_force_close=True,
            eod_close_bar=hunter_tcut_off,  # PositionState 생성 시 entry_bar + 이 값
            max_new_positions=999,          # 무제한
        ),
        "StatisticalAI": AIWindowSpec(
            ai_name="StatisticalAI",
            # 09:30 → 10:00: 개장 변동성 안정 후 진입 (09:30은 갭/급등 오진 다수)
            scan_bars=frozenset([_kst_to_bar(10, 0)]) | _kst_range(13, 0, 14, 0),
            eod_force_close=True,
            eod_close_bar=eod_bar,
            max_new_positions=4,
        ),
        "SwingAI": AIWindowSpec(
            ai_name="SwingAI",
            scan_bars=_kst_range(14, 0, 14, 30),
            eod_force_close=False,
            eod_close_bar=999,          # 멀티데이 — 강제청산 없음
            max_new_positions=2,        # 10 → 2
        ),
    }


# ===========================================================================
# BarSimulator
# ===========================================================================

class BarSimulator:
    """
    봉 단위 워크포워드 시뮬레이션 엔진.

    Args:
        date                 : 시뮬레이션 날짜 ("YYYY-MM-DD")
        strategies           : AI 전략 딕셔너리 {"EmotionalAI": strategy, ...}
                               (src.core.base_strategy.StrategyAgent 구현체)
        market_data          : 티커별 일봉 OHLCV DataFrame
        context              : GlobalMarketContext (전략에 주입)
        initial_capital_per_ai: AI당 초기 자본 (기본: settings.CAPITAL_PER_AI)
    """

    def __init__(
        self,
        date: str,
        strategies: Dict,
        market_data: Dict[str, pd.DataFrame],
        context,
        initial_capital_per_ai: Optional[float] = None,
        initial_cash_per_ai: Optional[Dict[str, float]] = None,
        inherited_positions: Optional[Dict[str, List[PositionState]]] = None,
    ) -> None:
        """
        Args:
            initial_capital_per_ai : 포지션 사이징 기준 자본 (변하지 않는 원금 기준)
            initial_cash_per_ai    : 당일 시작 가용 현금 (전날 수익/손실 반영한 실제 잔고).
                                     None이면 initial_capital_per_ai 값 사용.
            inherited_positions    : 전날 EOD에 남은 오픈 포지션 (SwingAI 멀티데이 등).
                                     None이면 빈 포지션으로 시작.
        """
        self._date        = date
        self._strategies  = strategies     # {ai_name: StrategyAgent}
        self._market_data = market_data    # {ticker: daily_ohlcv_df}
        self._context     = context

        cap = (
            initial_capital_per_ai
            if initial_capital_per_ai is not None
            else float(settings.CAPITAL_PER_AI)
        )
        self._initial_capital: float = cap

        # 시작 현금: 전날 잔고 이월이 있으면 그것을 우선 사용
        if initial_cash_per_ai:
            self._cash = {ai: initial_cash_per_ai.get(ai, cap) for ai in strategies}
        else:
            self._cash = {ai: cap for ai in strategies}

        # bar 저장소 + 간격 정보 (run_day() 시 채워짐)
        self._bars:              Dict[str, pd.DataFrame] = {}
        self._interval_min:      int = 1     # 감지된 봉 간격 (분)
        self._bar_count:         int = 360   # 하루 전체 봉 수
        self._afternoon_start:   int = 180   # AFTERNOON 시작 bar 인덱스 (interval 반영)

        # AI 스캔 윈도우 (run_day()에서 _build_window_specs()로 채워짐)
        self._ai_windows: Dict[str, AIWindowSpec] = {}

        # 지표 (루프 전 1회 계산)
        self._indicators: Optional[IndicatorStore] = None

        # 엔진 상태
        self._pending_orders: List[PendingOrder]            = []
        # 이월 포지션 주입: 전날 미청산 포지션(SwingAI 등)을 오늘 SL/TP 체크에 포함
        if inherited_positions:
            self._positions: Dict[str, List[PositionState]] = {
                ai: list(inherited_positions.get(ai, [])) for ai in strategies
            }
        else:
            self._positions: Dict[str, List[PositionState]] = {ai: [] for ai in strategies}
        self._new_pos_count: Dict[str, int]                 = {ai: 0  for ai in strategies}
        self._fills: List[BarFill]                          = []

        # 당일 SL 쿨다운 — STOP_LOSS 청산 종목 재진입 차단
        # {ai_name: set(ticker)} — 당일 STOP_LOSS 발생 시 추가, 인스턴스 수명 동안 유지
        self._sl_cooldown: Dict[str, set] = {ai: set() for ai in strategies}

        # HunterAI TP 쿨다운 — TP 수익이 극소(< _TINY_TP_KRW)인 경우 재진입 차단
        # tiny TP = 주가가 TP선을 겨우 건드리고 즉시 반전한 신호 → 재진입 시 높은 SL 위험
        self._tp_tiny_cooldown: Dict[str, set] = {ai: set() for ai in strategies}

    # ── 진입점 ──────────────────────────────────────────────────────────────────

    def run_day(self) -> DayResult:
        """하루 시뮬레이션 실행.

        순서: 장중봉 로드(cascade) → 윈도우 계산 → 지표 사전계산
              → 컨텍스트 주입 → 메인 루프 → EOD fallback
        """
        # 1. 장중봉 병렬 로드 (1m → 5m → 30m → 1h cascade)
        self._load_bars()

        if not self._bars:
            logger.warning(f"[BarSimulator] {self._date}: 장중봉 없음 — 빈 결과")
            return DayResult(date=self._date)

        # 2. AI 스캔 윈도우 + AFTERNOON 구분점 동적 계산
        self._ai_windows       = _build_window_specs(self._interval_min, self._bar_count)
        self._afternoon_start  = max(1, _AFTERNOON_OFFSET_MIN // self._interval_min)
        logger.info(
            f"[BarSimulator] {self._date} interval={self._interval_min}m "
            f"bar_count={self._bar_count} afternoon_start=bar{self._afternoon_start}"
        )

        # 3. 지표 사전계산
        tickers = list(self._bars.keys())
        self._indicators = precompute(tickers, self._bars, self._market_data)

        # 4. 전략에 GlobalMarketContext 주입
        for ai_name, strategy in self._strategies.items():
            try:
                strategy.set_market_context(self._context)
            except Exception as exc:
                logger.warning(f"[BarSimulator] {ai_name} set_market_context 실패: {exc}")

        # 5. 메인 루프
        self._main_loop()

        # 6. EOD fallback — 루프 후 잔여 포지션 강제청산
        self._force_eod_fallback()

        buys  = sum(1 for f in self._fills if f.action == "BUY")
        sells = sum(1 for f in self._fills if f.action == "SELL")
        pnl   = sum(f.realized_pnl_krw for f in self._fills if f.action == "SELL")
        logger.info(
            f"[BarSimulator] {self._date} 완료 — "
            f"BUY {buys}건 / SELL {sells}건 / 실현손익 {pnl:+,.0f} KRW"
        )
        return DayResult(date=self._date, fills=list(self._fills))

    # ── 1m Bar 병렬 로드 ────────────────────────────────────────────────────────

    def _load_bars(self) -> None:
        """장중봉 pkl 병렬 로드 — 1m → 5m → 30m → 1h cascade.

        가장 세밀한 interval의 pkl이 존재하면 그것을 사용한다.
        self._interval_min, self._bar_count를 감지된 간격으로 설정.
        """
        bar_dir = Path("data/snapshots/daily_bars") / self._date
        if not bar_dir.exists():
            logger.warning(f"[BarSimulator] bar_dir 없음: {bar_dir}")
            return

        # cascade: 가장 세밀한 interval 먼저 탐색
        # synthetic 파일(*.synthetic.<interval>.pkl)은 진짜 봉이 없는 날 fallback 생성분이므로
        # cascade 선택 기준에서 제외: 진짜 파일이 있을 때만 해당 interval 채택.
        # 단, 채택 후 로드는 synthetic 포함 전체를 사용 (추가 데이터로 활용).
        chosen_interval: Optional[str] = None
        chosen_bar_count: int = 360
        pkl_files: List[Path] = []

        for interval, expected_bars in _INTERVAL_CASCADE:
            all_candidates  = list(bar_dir.glob(f"*.{interval}.pkl"))
            real_candidates = [f for f in all_candidates if ".synthetic." not in f.name]
            if real_candidates:
                chosen_interval  = interval
                chosen_bar_count = expected_bars
                pkl_files        = all_candidates   # real + synthetic 모두 로드
                break

        if not pkl_files:
            logger.warning(f"[BarSimulator] 장중봉 pkl 없음: {bar_dir}")
            return

        suffix = f".{chosen_interval}"

        def _load_one(f: Path) -> Tuple[str, Optional[pd.DataFrame]]:
            try:
                df = pd.read_pickle(f)
                if df is None or df.empty:
                    return "", None
                ticker = f.stem  # e.g. "035900.synthetic.1m" or "000100.1m"
                if ticker.endswith(suffix):
                    ticker = ticker[: -len(suffix)]
                # synthetic 마커 제거: "035900.synthetic" → "035900"
                if ticker.endswith(".synthetic"):
                    ticker = ticker[: -len(".synthetic")]
                return ticker, df
            except Exception as exc:
                logger.debug(f"[BarSimulator] pkl 로드 오류 {f.name}: {exc}")
                return "", None

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_load_one, pkl_files))

        self._bars         = {t: df for t, df in results if t and df is not None}
        # interval 파싱 ("1m" → 1, "5m" → 5, "30m" → 30, "1h" → 60)
        raw = chosen_interval.rstrip("mh")
        unit = chosen_interval[-1]
        self._interval_min = int(raw) * (60 if unit == "h" else 1)
        self._bar_count    = chosen_bar_count

        logger.info(
            f"[BarSimulator] {len(self._bars)}개 티커 로드 완료 "
            f"(interval={chosen_interval}, bars={chosen_bar_count})"
        )

    # ── 메인 루프 ───────────────────────────────────────────────────────────────

    def _main_loop(self) -> None:
        """bar 0(09:00) → bar 359(14:59) 360봉 순환."""
        tickers = list(self._bars.keys())

        for bar_idx in range(self._bar_count):
            # A. T+1 체결 — 이전봉 신호를 현재봉 open으로 체결
            self._fill_pending_orders(bar_idx)

            # B. Trailing 고점 갱신 (청산 전 갱신 — 설계 명세 준수)
            self._update_trail_highs(bar_idx)

            # C. 청산 평가 (SL > TP > Hard > Trail > TCut > EOD)
            self._check_exits(bar_idx)

            # D. 해당봉 스캔 윈도우에 있는 AI만 실행
            for ai_name, spec in self._ai_windows.items():
                if ai_name not in self._strategies:
                    continue
                if bar_idx not in spec.scan_bars:
                    continue
                self._run_ai_scan(ai_name, bar_idx, tickers)

    # ── T+1 체결 ────────────────────────────────────────────────────────────────

    def _fill_pending_orders(self, bar_idx: int) -> None:
        """대기 주문을 현재봉 open 가격에서 체결."""
        remaining: List[PendingOrder] = []

        for order in self._pending_orders:
            if order.fill_bar != bar_idx:
                remaining.append(order)
                continue

            df = self._bars.get(order.ticker)
            if df is None or bar_idx >= len(df):
                logger.debug(f"[BarSimulator] {order.ai_name} {order.ticker} fill: bar 없음 → 드롭")
                continue

            fill_price = float(df.iloc[bar_idx]["open"])
            if fill_price <= 0:
                continue

            # 현금 부족 시 수량 재계산
            qty = order.qty
            if fill_price * qty > self._cash[order.ai_name]:
                qty = int(self._cash[order.ai_name] * 0.95 / fill_price)
            if qty <= 0:
                logger.debug(f"[BarSimulator] {order.ai_name} {order.ticker}: 현금 부족 → 드롭")
                continue

            total_cost = fill_price * qty
            self._cash[order.ai_name] -= total_cost

            # PositionState 생성
            spec = self._ai_windows[order.ai_name]
            cfg  = {**EXIT_CONFIG.get(order.ai_name, {}),
                    **_BAR_SIM_EXIT_OVERRIDES.get(order.ai_name, {})}

            # 전 AI 공통: 가격 티어별 SL/TP 비례 확대 (저가주 호가 노이즈 대응)
            cfg = _apply_price_tier(cfg, fill_price)

            # HunterAI: TCut = entry_bar + 45분 (봉 간격 환산), EOD = 동일
            # spec.eod_close_bar에 hunter_tcut_offset이 저장됨 (_build_window_specs)
            if order.ai_name == "HunterAI":
                eod_bar_global = self._ai_windows["EmotionalAI"].eod_close_bar
                tcut_bar      = min(bar_idx + spec.eod_close_bar, eod_bar_global)
                eod_force_bar = tcut_bar
            else:
                tcut_bar      = spec.eod_close_bar
                eod_force_bar = spec.eod_close_bar

            trail_activate = cfg.get("trailing_activate_pct", 0.0) / 100.0
            trail_stop_pct = cfg.get("trailing_pct",           0.0) / 100.0  # 양수 저장
            hard_tp        = cfg.get("hard_tp_pct",            0.0) / 100.0
            hard_sl        = cfg.get("hard_sl_pct",            0.0) / 100.0  # 음수

            pos = PositionState(
                ai_name=order.ai_name,
                ticker=order.ticker,
                entry_price=fill_price,
                entry_bar=bar_idx,
                qty=qty,
                sl_pct=cfg.get("sl_pct", -2.0) / 100.0,
                tp_pct=cfg.get("tp_pct",  5.0) / 100.0,
                trail_activate_pct=trail_activate,
                trail_pct=trail_stop_pct,
                trail_high=fill_price,
                trail_active=False,
                tcut_bar=tcut_bar,
                eod_force_bar=eod_force_bar,
                hard_tp_pct=hard_tp,
                hard_sl_pct=hard_sl,
                session=order.session,
                order_id=order.order_id,
            )
            self._positions[order.ai_name].append(pos)
            self._new_pos_count[order.ai_name] += 1

            # 체결 기록
            self._fills.append(BarFill(
                ai_name=order.ai_name,
                ticker=order.ticker,
                action="BUY",
                qty=qty,
                price=fill_price,
                bar_idx=bar_idx,
                session=order.session,
                reason=order.reason,
                dialogue=order.dialogue,
                score=order.score,
                confidence=order.confidence,
                sector=order.sector,
                company=order.company,
                order_id=order.order_id,
            ))
            logger.debug(
                f"[BarSimulator] BUY {order.ai_name} {order.ticker} "
                f"× {qty} @ {fill_price:,.0f} (bar {bar_idx})"
            )

        self._pending_orders = remaining

    # ── Trailing 고점 갱신 ──────────────────────────────────────────────────────

    def _update_trail_highs(self, bar_idx: int) -> None:
        """현재봉 고가로 trailing 고점 갱신 + trailing 활성화 체크."""
        for positions in self._positions.values():
            for pos in positions:
                if pos.trail_pct <= 0:
                    continue  # trailing 미사용 AI
                df = self._bars.get(pos.ticker)
                if df is None or bar_idx >= len(df):
                    continue
                bar_high = float(df.iloc[bar_idx]["high"])

                if not pos.trail_active:
                    # trailing 활성화 조건: 고가 >= entry × (1 + activate_pct)
                    if bar_high >= pos.entry_price * (1.0 + pos.trail_activate_pct):
                        pos.trail_active = True
                        pos.trail_high   = bar_high
                else:
                    # 활성화 후: 갱신 고점 추적
                    if bar_high > pos.trail_high:
                        pos.trail_high = bar_high

    # ── 청산 체크 ───────────────────────────────────────────────────────────────

    def _check_exits(self, bar_idx: int) -> None:
        """매봉 전체 포지션 청산 평가 (SL > TP > Hard > Trail > TCut > EOD)."""
        for ai_name in list(self._positions.keys()):
            remaining: List[PositionState] = []
            for pos in self._positions[ai_name]:
                fill = self._evaluate_exit(pos, bar_idx)
                if fill is not None:
                    self._cash[ai_name] += fill.price * pos.qty  # 현금 복원
                    self._fills.append(fill)
                    # STOP_LOSS → 당일 동일 종목 재진입 차단 (HunterAI 반복손절 방지)
                    if fill.exit_trigger == "STOP_LOSS":
                        self._sl_cooldown[ai_name].add(pos.ticker)
                    # Tiny TP → 재진입 차단 (TP선 살짝 터치 후 즉시 반전 패턴)
                    # 기준: TP 실현손익 < 진입금액의 1% (= 500~1,000원 수준)
                    elif fill.exit_trigger == "TAKE_PROFIT":
                        entry_value = pos.entry_price * pos.qty
                        if fill.realized_pnl_krw < entry_value * 0.01:
                            self._tp_tiny_cooldown[ai_name].add(pos.ticker)
                else:
                    remaining.append(pos)
            self._positions[ai_name] = remaining

    def _evaluate_exit(
        self, pos: PositionState, bar_idx: int
    ) -> Optional[BarFill]:
        """단일 포지션 청산 조건 평가.

        Returns:
            BarFill — 청산 체결 기록, 청산 없으면 None
        """
        df = self._bars.get(pos.ticker)
        if df is None or bar_idx >= len(df):
            return None

        bar       = df.iloc[bar_idx]
        bar_open  = float(bar["open"])
        bar_high  = float(bar["high"])
        bar_low   = float(bar["low"])

        sl_price  = pos.entry_price * (1.0 + pos.sl_pct)   # e.g. entry × 0.98
        tp_price  = pos.entry_price * (1.0 + pos.tp_pct)   # e.g. entry × 1.03

        trigger:    Optional[str] = None
        exit_price: float         = bar_open

        # ── 우선순위 1: Hard SL ────────────────────────────────────────────────
        if trigger is None and bar_low <= sl_price:
            trigger    = "STOP_LOSS"
            exit_price = sl_price

        # ── 우선순위 2: Hard TP ────────────────────────────────────────────────
        if trigger is None and bar_high >= tp_price:
            trigger    = "TAKE_PROFIT"
            exit_price = tp_price

        # ── 우선순위 3: SwingAI 긴급 Hard TP ──────────────────────────────────
        if trigger is None and pos.hard_tp_pct > 0:
            hard_tp_price = pos.entry_price * (1.0 + pos.hard_tp_pct)
            if bar_high >= hard_tp_price:
                trigger    = "HARD_TP"
                exit_price = hard_tp_price

        # ── 우선순위 4: SwingAI 긴급 Hard SL ──────────────────────────────────
        if trigger is None and pos.hard_sl_pct < 0:
            hard_sl_price = pos.entry_price * (1.0 + pos.hard_sl_pct)
            if bar_low <= hard_sl_price:
                trigger    = "HARD_SL"
                exit_price = hard_sl_price

        # ── 우선순위 5: Trailing Stop ──────────────────────────────────────────
        if trigger is None and pos.trail_active and pos.trail_pct > 0:
            trail_stop = pos.trail_high * (1.0 - pos.trail_pct)
            if bar_low <= trail_stop:
                trigger    = "TRAILING_STOP"
                exit_price = max(bar_low, trail_stop)  # 최소 bar_low로 cap

        # ── 우선순위 6: Time Cut (HunterAI 45봉, or general EOD) ───────────────
        if trigger is None and bar_idx >= pos.tcut_bar:
            trigger    = "TIME_CUT"
            exit_price = bar_open

        # ── 우선순위 7: EOD 강제청산 ───────────────────────────────────────────
        if trigger is None and bar_idx >= pos.eod_force_bar:
            trigger    = "EOD_FORCE"
            exit_price = bar_open

        if trigger is None:
            return None

        realized_pnl = (exit_price - pos.entry_price) * pos.qty
        session      = "MORNING" if bar_idx < self._afternoon_start else "AFTERNOON"

        logger.debug(
            f"[BarSimulator] SELL {pos.ai_name} {pos.ticker} "
            f"× {pos.qty} @ {exit_price:,.0f} [{trigger}] "
            f"PnL {realized_pnl:+,.0f} KRW (bar {bar_idx})"
        )

        return BarFill(
            ai_name=pos.ai_name,
            ticker=pos.ticker,
            action="SELL",
            qty=pos.qty,
            price=exit_price,
            bar_idx=bar_idx,
            session=session,
            reason=f"Exit:{trigger}",
            dialogue="",
            score=0.0,
            confidence=0.0,
            sector="",
            company="",
            order_id=pos.order_id,
            realized_pnl_krw=realized_pnl,
            exit_trigger=trigger,
        )

    # ── AI 스캔 ─────────────────────────────────────────────────────────────────

    def _run_ai_scan(
        self, ai_name: str, bar_idx: int, tickers: List[str]
    ) -> None:
        """해당봉에서 AI 스캔 실행.

        순서: 최대 포지션 체크 → 조기필터 → 스코어링 → 주문 큐잉
        HunterAI는 vol_ratio_5 < 1.5 인 티커를 스킵 (~85% 감소).
        """
        spec = self._ai_windows[ai_name]

        strategy = self._strategies.get(ai_name)
        if strategy is None:
            return

        # 체결 완료 수 + 대기 주문 수 합산 → 실제 포지션 점유 수
        def _occupied() -> int:
            pending_cnt = sum(1 for o in self._pending_orders if o.ai_name == ai_name)
            return self._new_pos_count[ai_name] + pending_cnt

        # 이미 최대 포지션 점유 시 스캔 생략
        if _occupied() >= spec.max_new_positions:
            return

        session = "MORNING" if bar_idx < self._afternoon_start else "AFTERNOON"

        # AI별 최소 진입 스코어 (글로벌 하한과 AI별 설정 중 더 엄격한 것 적용)
        min_score = max(_MIN_SIGNAL_SCORE, _AI_MIN_SCORES.get(ai_name, _MIN_SIGNAL_SCORE))

        # 약세장 진입 품질 강화: gidx < 0.50 → 저품질 신호 차단
        # EmotionalAI 제외: emotional.py에 자체 BEAR_LONG_BLOCK + INVERSE 로직 보유
        # gidx < 0.50: 약세장 — HunterAI/StatisticalAI/SwingAI에만 상향 적용
        _gidx_scan = getattr(self._context, "global_index", 1.0) if self._context else 1.0
        if _gidx_scan < 0.50:
            _bear_floors = {
                "HunterAI":       85.0,  # 80→85: 완벽한 4필터 필수
                "StatisticalAI":  72.0,  # 65→72: BB 하단 강한 반등만
                "SwingAI":        55.0,  # 20→55: 약세장 스윙 필터 강화
            }
            min_score = max(min_score, _bear_floors.get(ai_name, min_score))
        elif _gidx_scan < 0.65:
            _soft_floors = {
                "HunterAI":       82.0,  # 80→82: 소폭 강화
                "StatisticalAI":  68.0,  # 65→68: 소폭 강화
            }
            min_score = max(min_score, _soft_floors.get(ai_name, min_score))

        # ── Phase 1: 전 티커 조기필터 + 스코어링 ─────────────────────────────────
        # 스코어 높은 순으로 정렬 후 상위 max_new_positions 개 선택
        # (첫 번째 통과자가 아니라 최고 신호를 진입)
        candidates: List[Tuple[float, str, object, float]] = []  # (score, ticker, bd, price)

        held_tickers = {p.ticker for p in self._positions.get(ai_name, [])}
        pend_tickers = {o.ticker for o in self._pending_orders if o.ai_name == ai_name}

        for ticker in tickers:
            # ── 조기필터: HunterAI vol_ratio_5 < 1.5 → 스킵 ───────────────────
            if ai_name == "HunterAI" and self._indicators is not None:
                vol_arr = self._indicators.vol_ratio_5.get(ticker)
                if vol_arr is not None and bar_idx < len(vol_arr):
                    if vol_arr[bar_idx] < 1.5:
                        continue

            # 이미 보유/대기 중인 종목 → 스킵
            if ticker in held_tickers or ticker in pend_tickers:
                continue

            # 당일 STOP_LOSS 발생 종목 → 재진입 차단 (SL 쿨다운)
            if ticker in self._sl_cooldown.get(ai_name, set()):
                continue

            # Tiny TP 후 재진입 차단 (TP선 겨우 터치 후 즉시 반전 패턴)
            if ticker in self._tp_tiny_cooldown.get(ai_name, set()):
                continue

            # 1m bar 없거나 가격 이상 → 스킵
            df_1m = self._bars.get(ticker)
            if df_1m is None or bar_idx >= len(df_1m):
                continue
            signal_price = float(df_1m.iloc[bar_idx]["close"])
            if signal_price <= 0 or signal_price > _MAX_PRICE_KRW:
                continue


            # 마지막봉 → 드롭
            if bar_idx + 1 >= self._bar_count:
                continue

            # 일봉 데이터 없으면 스킵
            market_df = self._market_data.get(ticker)
            if market_df is None or market_df.empty:
                continue

            # 스코어링
            try:
                raw, bd = strategy.score_with_breakdown(ticker, market_df)
            except Exception as exc:
                logger.debug(f"[BarSimulator] {ai_name} {ticker} 스코어링 오류: {exc}")
                continue

            if float(raw) < min_score:
                continue

            candidates.append((float(raw), ticker, bd, signal_price))

        # ── Phase 2: 스코어 내림차순 정렬 → 상위 max_new 개 주문 큐잉 ──────────
        candidates.sort(key=lambda x: x[0], reverse=True)

        slots = spec.max_new_positions - _occupied()
        for raw, ticker, bd, signal_price in candidates[:slots]:
            fill_bar = bar_idx + 1
            qty      = self._size_position(ai_name, signal_price)
            if qty <= 0:
                continue

            sector = ""
            if self._context is not None:
                try:
                    sector = self._context.get_sector_for(ticker) or ""
                except Exception:
                    pass

            order_id = uuid.uuid4().hex[:10]
            self._pending_orders.append(PendingOrder(
                ai_name=ai_name,
                ticker=ticker,
                action="BUY",
                qty=qty,
                signal_price=signal_price,
                signal_bar=bar_idx,
                fill_bar=fill_bar,
                score=raw,
                confidence=getattr(bd, "confidence", 0.5),
                reason=getattr(bd, "reason", ""),
                dialogue=getattr(bd, "dialogue", ""),
                sector=sector,
                company="",
                session=session,
                order_id=order_id,
            ))
            logger.debug(
                f"[BarSimulator] QUEUE {ai_name} {ticker} "
                f"× {qty} @ {signal_price:,.0f} "
                f"score={raw:.1f} (bar {bar_idx} → fill {fill_bar})"
            )

    # ── 포지션 사이징 ────────────────────────────────────────────────────────────

    def _size_position(self, ai_name: str, price: float) -> int:
        """최대 거래금액 = 초기 자본 × _MAX_TRADE_PCT, 가용 현금 초과 불가.

        100k 초과 종목에서 계산된 qty=0 이더라도 현금이 충분하면 1주 최소 보장
        (Pipeline ExecutionSimulator와 동일한 소형 자본 정책).
        """
        max_value   = self._initial_capital * _MAX_TRADE_PCT
        available   = self._cash[ai_name]
        trade_value = min(max_value, available * 0.95)
        if trade_value < price:
            # 최소 1주 보장 (100k~300k 구간 종목)
            if available >= price:
                return 1
            return 0
        return max(1, int(trade_value / price))

    # ── EOD Fallback 강제청산 ────────────────────────────────────────────────────

    def _force_eod_fallback(self) -> None:
        """루프 종료 후 잔여 포지션 강제청산.

        eod_force_close=True AI만 대상 (SwingAI 제외 — 익일 지속).
        마지막봉(bar 359) close 가격으로 청산.
        """
        last_bar = self._bar_count - 1  # 마지막 봉 인덱스

        for ai_name, spec in self._ai_windows.items():
            if not spec.eod_force_close:
                continue  # SwingAI — 멀티데이, 건드리지 않음

            remaining: List[PositionState] = []
            for pos in self._positions.get(ai_name, []):
                df = self._bars.get(pos.ticker)
                if df is None or last_bar >= len(df):
                    remaining.append(pos)
                    continue

                exit_price   = float(df.iloc[last_bar]["close"])
                realized_pnl = (exit_price - pos.entry_price) * pos.qty
                self._cash[ai_name] += exit_price * pos.qty

                self._fills.append(BarFill(
                    ai_name=ai_name,
                    ticker=pos.ticker,
                    action="SELL",
                    qty=pos.qty,
                    price=exit_price,
                    bar_idx=last_bar,
                    session="AFTERNOON",
                    reason="Exit:EOD_FALLBACK",
                    dialogue="",
                    score=0.0,
                    confidence=0.0,
                    sector="",
                    company="",
                    order_id=pos.order_id,
                    realized_pnl_krw=realized_pnl,
                    exit_trigger="EOD_FALLBACK",
                ))
                logger.debug(
                    f"[BarSimulator] EOD_FALLBACK {ai_name} {pos.ticker} "
                    f"× {pos.qty} @ {exit_price:,.0f} PnL {realized_pnl:+,.0f}"
                )

            self._positions[ai_name] = remaining

    # ── 공개 조회 ────────────────────────────────────────────────────────────────

    def get_cash_summary(self) -> Dict[str, float]:
        """AI별 현재 가용 현금 반환."""
        return dict(self._cash)

    def get_open_positions(self) -> Dict[str, List[PositionState]]:
        """AI별 잔여 오픈 포지션 반환 (SwingAI 멀티데이 포지션 포함)."""
        return {ai: list(pos) for ai, pos in self._positions.items()}
