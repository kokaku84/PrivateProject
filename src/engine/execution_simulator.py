"""
ExecutionSimulator — Simulates order fills with session-specific execution models.

The ONLY writer to PortfolioEngine in the Pipeline architecture.

BUY execution model:
    [일반 종목] 시초가 단일봉 진입 — 프리장 주문 → 09:00 콜옥션 체결 시뮬레이션.
    [인버스 ETF] 3분 지연 진입 — 09:00~09:02 관찰 후 09:03 체결.
      3분 동안 gap_pct 확인: ≥ 1.5% → _inverse_score에서 score=0 (INVERSE_GAP_TRAP 차단).
      라이브: _TWAP_WINDOW_MIN = 15봉 윈도우 (장중 실시간 모드 유지).

SELL execution model — TWAP 종가 청산:
    1. 당일 마지막 1/6 봉 구간 (EOD 근방) TWAP 평균가.
    2. Volume cap: order value ≤ 5 % of total traded value (market-impact guard).
    3. Apply dynamic slippage + KRX transaction costs:
         SELL → final_price = base × (1 - slippage_bps/10_000) × noise × (1 - sell_tax(0.18%) - commission(0.015%))
         BUY  → final_price = base × (1 + slippage_bps/10_000) × noise × (1 + commission(0.015%))

Fallback (spot price path):
    When 1-minute data is unavailable (out of hours, API failure, backtest),
    the simulator falls back to the pre-computed spot price in SizedCandidate,
    exactly replicating the original single-price fill.

Backtest intraday bar resolution (cascade):
    캐시 우선(1m→5m→30m→1h), 없으면 yfinance 다운로드(동일 순서, 제한 범위 내).
    전체 실패 시 BacktestDataError 발생 → 백테스트 중단 + 에러 로그 저장.
    전날 종가 기반 합성(iloc[-1]) 로직은 데이터 오염 원인으로 완전 제거됨.

SizedCandidate and CandidateValidation are defined here (moved from deleted
position_sizer.py and risk_engine.py — micro-capital mode needs no separate modules).
"""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src.config import settings
from src.core.execution.portfolio_engine import PortfolioEngine
from src.utils.logger import logger

# ── TWAP constants ─────────────────────────────────────────────────────────────
_TWAP_WINDOW_MIN: int   = 15    # target window size in 1-minute bars
_VOLUME_CAP_PCT:  float = 0.05  # max order value as fraction of 15-min traded value

# ── 백테스트 장중봉 cascade 설정 ────────────────────────────────────────────────
# 730일 초과 날짜: _snapshot_today.py Step 5 스킵 → ExecutionSimulator Option B 사용
# (Step 4 일봉 OHLCV → Brownian Bridge 합성 또는 (O+H+L+C)/4 프록시)
_INTRADAY_INTERVALS_ORDERED: list = ["1m", "5m", "30m", "1h"]
_INTRADAY_INTERVAL_MAX_DAYS: dict = {"1m": 7, "5m": 60, "30m": 60, "1h": 730}


class BacktestDataError(RuntimeError):
    """장중봉 데이터 누락으로 백테스트 신뢰성 보장 불가 — 강제 중단."""

# ── 슬리피지 기준값 (Phase 0-C: 5 bps → 15/25 bps 현실화) ────────────────────
# KRX 평균 편도 슬리피지: 대형주 15 bps, 소형주(일중 거래대금 < 10억원) 25 bps.
# ATR 기반 동적 슬리피지(_compute_atr_slippage_bps)가 이 값을 기준으로 조정한다.
_SLIPPAGE_DEFAULT_BPS:  int = 15   # 대형주·중형주 기본값
_SLIPPAGE_SMALLCAP_BPS: int = 25   # 소형주 (일중 거래대금 < 1,000,000,000 KRW)

# ── KRX 거래 비용 ──────────────────────────────────────────────────────────────
# 증권거래세: 매도 전용 0.18% (2023년 이후 KOSPI·KOSDAQ 동일 세율)
# 수수료: 편도 0.015% (온라인 증권사 기준; 매수·매도 각각 부과)
_KRX_SELL_TAX_RATE:   float = 0.0018   # 0.18%  — SELL 전용
_KRX_COMMISSION_RATE: float = 0.00015  # 0.015% — 매수·매도 공통

# ── ⑦ 유동성 슬리피지 — 참여율 기반 시장충격 모델 ────────────────────────────────
# 참여율 = 주문금액 / 일평균거래대금.
# 0.5% 미만: 시장충격 무시 (TEST_MODE 자본 규모에서는 대부분 이 구간)
# 0.5~5%: 소형주 프로덕션 구간 — 선형 0→20 bps 추가
# 5~20%: 유동성 부족 구간 — 선형 20→80 bps 추가
# >20%:   극도 비유동 — 100 bps 캡 + 경고
_LIQUIDITY_IMPACT_THRESHOLD:   float = 0.005   # 0.5% 미만: 충격 없음
_LIQUIDITY_IMPACT_MID_CAP:     float = 0.05    # 5%: 중간 참여율 경계
_LIQUIDITY_IMPACT_HIGH_CAP:    float = 0.20    # 20%: 고참여율 경계
_LIQUIDITY_IMPACT_EXTREME_BPS: float = 100.0   # 극단 충격 상한


def _calc_slippage_bps(volume: float, close: float) -> int:
    """일중 거래대금 기반 슬리피지 기준값 반환. TWAP bars 없을 때 fallback으로 사용."""
    daily_turnover = volume * close  # 원화 환산
    return _SLIPPAGE_SMALLCAP_BPS if daily_turnover < 1_000_000_000 else _SLIPPAGE_DEFAULT_BPS

# ── TWAP 파일 캐시 (배치 재실행 시 yfinance 재호출 방지) ──────────────────────────
_DAILY_BARS_CACHE_DIR = Path("data/snapshots/daily_bars")


# ---------------------------------------------------------------------------
# Trade candidate types
# ---------------------------------------------------------------------------

@dataclass
class SizedCandidate:
    """
    A trade candidate with a concrete integer share quantity.

    Produced inline by pipeline Step 4 after consulting each AI's cash balance.
    Consumed by ExecutionSimulator.execute_all().
    """
    ai_name:    str
    ticker:     str
    qty:        int       # integer shares (KRX rule: whole shares only)
    price:      float
    score:      float     # normalized_score from the signal
    confidence: float
    reason:     str
    dialogue:   str
    sector:     str
    company:    str
    session:    str
    action:     str  = "BUY"   # "BUY" | "SELL"
    force_spot: bool = False   # True → skip TWAP, use candidate.price directly (SL/TP/Trail exits)


# ---------------------------------------------------------------------------
# Fill record
# ---------------------------------------------------------------------------

@dataclass
class FillRecord:
    """
    Immutable record of one attempted order execution.

    success=True  → order filled; filled_price and fill_value are valid.
    success=False → order rejected; reject_reason explains why.

    TWAP fields (non-zero only when 1-minute data was available):
        twap_price     — TWAP base execution price before slippage
        twap_bars_used — number of 1-min bars used in the window
        partial_fill   — True when volume cap reduced qty below the request
        original_qty   — qty requested before the volume cap was applied
    """
    ai_name:         str
    ticker:          str
    action:          str          # "BUY" | "SELL"
    qty:             int
    requested_price: float
    filled_price:    float        # includes slippage + noise
    fill_value:      float        # qty × filled_price
    slippage_bps:    float
    order_id:        str
    session:         str
    dialogue:        str
    reason:          str
    company:         str
    success:         bool
    reject_reason:   str          # "" if success
    # TWAP fields — default 0/False so callers that don't use TWAP are unaffected
    twap_price:      float = 0.0
    twap_bars_used:  int   = 0
    partial_fill:    bool  = False
    original_qty:    int   = 0     # 0 means "same as qty" (no cap applied)
    sim_kst_time:    str   = ""    # 시뮬레이션 KST 거래시각 (HH:MM) — 설정 시 보고서에 표시
    realized_pnl_krw: float = 0.0  # SELL 시 실현손익 KRW (pipeline이 진입가 기반 계산 후 주입)
    intraday_synthetic: bool = False  # True = Brownian Bridge(Step2.5) 또는 일봉 프록시(OptionB) 사용
    participation_pct: float = 0.0   # ⑦ 참여율 = 주문금액 / 일평균거래대금 × 100


# ---------------------------------------------------------------------------
# ExecutionSimulator
# ---------------------------------------------------------------------------

class ExecutionSimulator:
    """
    Layer 6: Simulates TWAP-based 15-minute order fills, then writes to PortfolioEngine.

    This is the ONLY component in the Pipeline that calls PortfolioEngine._apply_buy().
    Sizing and gate checks happen upstream in the pipeline; this module only executes
    pre-approved candidates.

    Usage:
        sim = ExecutionSimulator(slippage_bps=5.0, data_loader=loader)
        fills = sim.execute_all(candidates, portfolios, prices, session)

    When data_loader is None (tests / legacy path) the simulator degrades to the
    original single-price fill with deterministic slippage noise.
    """

    def __init__(
        self,
        slippage_bps: float = _SLIPPAGE_DEFAULT_BPS,
        data_loader=None,          # DataLoader instance; None → spot price fallback
    ) -> None:
        self._slippage_bps = slippage_bps
        self._data_loader  = data_loader
        # 백테스트 일봉 캐시: {ticker: DataFrame} — 같은 날 여러 주문 시 yfinance 재호출 방지
        self._backtest_bar_cache: Dict[str, Optional[pd.DataFrame]] = {}

    # ── Public interface ───────────────────────────────────────────────────────

    def execute_all(
        self,
        approved_candidates: List[SizedCandidate],
        portfolios:          Dict[str, PortfolioEngine],
        prices:              Dict[str, float],
        session:             str,
    ) -> List[FillRecord]:
        """
        Execute all approved candidates.

        For each candidate:
          - Fetches 15 × 1-min bars and computes TWAP base price (or falls back to spot).
          - Applies 5 % volume cap (partial fill if needed).
          - Applies slippage + deterministic noise to the final price.
          - Calls portfolio._apply_buy() / _apply_sell() to record the trade.
          - Returns a FillRecord for every attempt (success or failure).

        Args:
            approved_candidates: List of SizedCandidate objects (pre-validated).
            portfolios:          {ai_name: PortfolioEngine} — one per AI.
            prices:              Current market prices for reference (unused in TWAP path).
            session:             "MORNING" or "AFTERNOON".

        Returns:
            List of FillRecord, one per attempted execution.
        """
        fills: List[FillRecord] = []

        for candidate in approved_candidates:
            fill = self._execute_single(candidate, portfolios, session)
            fills.append(fill)

        filled   = sum(1 for f in fills if f.success)
        rejected = sum(1 for f in fills if not f.success)
        partial  = sum(1 for f in fills if f.success and f.partial_fill)
        logger.info(
            f"[ExecutionSimulator] Session {session} complete: "
            f"{filled} filled ({partial} partial), {rejected} rejected."
        )
        return fills

    # ── TWAP helpers ──────────────────────────────────────────────────────────

    def _fetch_twap_window(self, ticker: str, action: str = "BUY") -> Optional[pd.DataFrame]:
        """
        Fetch the intraday bar window for TWAP calculation.

        백테스트 모드:
          - 실행 날짜 경과 일수에 따라 최고 정밀도 인터벌 자동 선택
            · ≤  7일 전 → 1m봉 (327봉/일)
            · ≤ 60일 전 → 5m봉 ( 67봉/일)
            · ≤730일 전 → 1h봉 (  6봉/일)
          - BUY  → 1봉 고정 (09:00 단일봉) — 시초가 콜옥션 진입 시뮬레이션
          - SELL → 장 마감 구간 봉 (마지막 1/6, 최소 1봉) — EOD 종가 청산 시뮬레이션

        라이브 모드: 현재 KST 기준 최근 15분봉 윈도우.
        """
        if self._data_loader is None:
            return None

        # 백테스트 모드: 장중봉으로 BUY/SELL 구간 분리
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is not None:
            return self._fetch_backtest_intraday_bars(ticker, action)

        df_1m = self._data_loader.fetch_intraday_1m(ticker)
        if df_1m is None or df_1m.empty:
            return None

        # Normalise index to tz-naive KST timestamps for easy comparison
        try:
            if hasattr(df_1m.index, "tz") and df_1m.index.tz is not None:
                df_1m = df_1m.copy()
                df_1m.index = df_1m.index.tz_convert("Asia/Seoul").tz_localize(None)
        except Exception:
            pass  # keep whatever index we have; comparison may be imprecise but safe

        kst_now       = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
        market_close  = kst_now.replace(hour=15, minute=30, second=0, microsecond=0)
        kst_ts        = pd.Timestamp(kst_now)

        # Bars at or before order time
        try:
            df_trim = df_1m[df_1m.index <= kst_ts]
        except Exception:
            df_trim = df_1m  # index comparison failed; use all bars

        if df_trim.empty:
            df_trim = df_1m  # outside market hours — use whatever is available

        # Shrink window when near market close
        remaining_min = int((market_close - kst_now).total_seconds() / 60)
        if 0 < remaining_min < _TWAP_WINDOW_MIN:
            window_size = max(1, remaining_min)
        else:
            window_size = _TWAP_WINDOW_MIN

        return df_trim.iloc[-window_size:]

    @staticmethod
    def _compute_twap(bars: pd.DataFrame) -> Tuple[float, float]:
        """
        TWAP base price + total 15-min traded value.

        두 가지 모드:
          · 장중 다중봉 (1m/5m/1h, 라이브 포함): Typical Price = (H+L+C)/3  per bar, 산술 평균
          · 일봉 단일봉 프록시 (len==1 이고 open 컬럼 존재): TWAP = (O+H+L+C)/4  당일 평균가 근사치
            len==1 AND 'open' 컬럼 존재 여부로 모드 자동 판별.

        total_15m_value:
          라이브 — Σ(volume_i × typical_i)
          백테스트 — daily_vol × (15/390) × twap  (이미 volume이 환산된 상태)

        Returns:
            (twap_price, total_15m_traded_value_krw)
        """
        if len(bars) == 1 and "open" in bars.columns:
            # 일봉 단일봉 프록시: OHLC/4 (당일 평균가 근사)
            typical = (bars["open"] + bars["high"] + bars["low"] + bars["close"]) / 4.0
        else:
            # 장중 다중봉 (1m/5m/1h) 또는 라이브 1분봉: Typical Price (H+L+C)/3
            typical = (bars["high"] + bars["low"] + bars["close"]) / 3.0
        twap        = float(typical.mean())
        total_value = float((bars["volume"] * typical).sum())
        return twap, total_value

    @staticmethod
    def _apply_volume_cap(
        qty:             int,
        base_price:      float,
        total_15m_value: float,
    ) -> Tuple[int, bool]:
        """
        Volume cap: order value ≤ _VOLUME_CAP_PCT × total 15-min traded value.

        Prevents excessive market impact by simulating a real TWAP algo constraint.
        If the cap reduces qty below 1 the function still returns (1, True) so the
        order is not silently dropped here — the portfolio write may reject it later
        if cash is insufficient.

        Args:
            qty:             Requested integer share quantity.
            base_price:      TWAP base price (KRW per share).
            total_15m_value: Total KRW value traded in the 15-min window.

        Returns:
            (capped_qty, partial_fill_flag)
        """
        if total_15m_value <= 0.0:
            return qty, False

        order_value       = qty * base_price
        max_allowed_value = total_15m_value * _VOLUME_CAP_PCT

        if order_value <= max_allowed_value:
            return qty, False

        # Scale down: keep as many whole shares as the cap allows
        capped_qty = max(1, int(max_allowed_value / base_price))
        return capped_qty, True

    def _fetch_backtest_intraday_bars(
        self, ticker: str, action: str = "BUY"
    ) -> Optional[pd.DataFrame]:
        """
        백테스트용 장중봉 — cascade 방식으로 최고 정밀도 인터벌 자동 선택.

        Step 1 (캐시 우선, 정밀도 높은 순):
            1m.pkl → 5m.pkl → 30m.pkl → 1h.pkl 순서로 파일 존재 확인.
            첫 번째 유효한 파일을 사용.

        Step 2 (캐시 없음 → yfinance 다운로드, yfinance 제한 범위 내):
            days_ago ≤  7 → 1m 시도
            days_ago ≤ 60 → 5m 시도 (1m 실패 후)
            days_ago ≤ 60 → 30m 시도 (5m 실패 후)
            days_ago ≤730 → 1h 시도 (30m 실패 후)
            다운로드 성공 시 파일 캐시 저장.

        Step 2.5 (yfinance 전체 실패 → Brownian Bridge synthetic 1m):
            _try_synthetic_bars() — 낮은 해상도 pkl(5m/30m/1h) 또는 일봉 OHLCV 스냅샷에서
            Brownian Bridge 분해로 390개 1m봉 합성. 성공 시 {ticker}.1m.pkl 로 캐시 저장.
            동적 유니버스 신규 종목처럼 1m 수집 누락된 종목에 적용.

        전체 실패 시 None 반환 → _execute_one 이 BacktestDataError 발생.

        봉 구간 분리 (BUY vs SELL):
            BUY (일반)     → 1봉 고정 (09:00 시초가 단일봉) — 프리장 주문 → 09:00 콜옥션 체결
            BUY (인버스ETF)→ 3봉 (09:00~09:02) — 09:03 체결. 3분 관찰로 INVERSE_GAP_TRAP 확인.
                            gap_pct ≥ 1.5% 시 _inverse_score에서 이미 score=0 → 여기 미도달.
            SELL           → 전체 봉의 마지막 1/6 (최소 1봉) — 장 마감 구간 (EOD 청산)

        주의: 전날 종가 기반 합성(iloc[-1]) 로직 제거됨.
              데이터 없으면 None → BacktestDataError 로 명시적 중단.
        """
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is None:
            return None

        # datetime.datetime.now().date() — _run_date.py 패치 우회, 실제 오늘 날짜
        _days_ago = (datetime.datetime.now().date() - _BD).days

        _full_key = f"{ticker}__full"
        _int_key  = f"{ticker}__interval"

        if _full_key not in self._backtest_bar_cache:
            full_bars:     Optional[pd.DataFrame] = None
            used_interval: Optional[str]          = None
            _is_synthetic: bool                   = False  # ② Mock 추적 플래그

            # ── Step 1: 파일 캐시 순차 시도 (정밀도 높은 순) ──────────────────
            for interval in _INTRADAY_INTERVALS_ORDERED:
                _cache_file = (
                    _DAILY_BARS_CACHE_DIR / _BD.isoformat() / f"{ticker}.{interval}.pkl"
                )
                if not _cache_file.exists():
                    continue
                try:
                    df = pd.read_pickle(_cache_file)
                    if df is not None and not df.empty and len(df) > 2:
                        full_bars     = df
                        used_interval = interval
                        _is_synthetic = False   # 실제 장중봉 캐시 히트
                        logger.debug(
                            f"[ExecutionSimulator] {ticker} {interval}봉 캐시 히트 "
                            f"({len(df)}행)"
                        )
                        break
                    # 불량 캐시(≤2행) 삭제 후 다음 인터벌 시도
                    logger.debug(
                        f"[ExecutionSimulator] {ticker} {interval}봉 캐시 {len(df) if df is not None else 0}행 "
                        f"— 불량, 삭제 후 다음 인터벌"
                    )
                    try:
                        _cache_file.unlink()
                    except Exception:
                        pass
                except TypeError:
                    print("  [ERR] yfinance TypeError (relativedelta bug) - 장중봉 수집 중단")
                    raise
                except Exception as _e:
                    logger.debug(
                        f"[ExecutionSimulator] {ticker} {interval}봉 캐시 로드 실패: {_e}"
                    )

            # ── Step 1b: 실제 인터벌 없음 → synthetic.1m.pkl 최후 캐시 시도 ────
            if full_bars is None:
                _syn_cache = (
                    _DAILY_BARS_CACHE_DIR / _BD.isoformat()
                    / f"{ticker}.synthetic.1m.pkl"
                )
                if _syn_cache.exists():
                    try:
                        df = pd.read_pickle(_syn_cache)
                        if df is not None and not df.empty and len(df) > 2:
                            full_bars     = df
                            used_interval = "1m"
                            _is_synthetic = True   # Brownian Bridge 캐시 히트
                            logger.debug(
                                f"[ExecutionSimulator] {ticker} synthetic.1m 캐시 히트 "
                                f"({len(df)}행)"
                            )
                    except Exception:
                        pass

            # ── Step 2: 캐시 없음 → yfinance 다운로드 (제한 범위 내 정밀도 순) ─
            if full_bars is None:
                for interval in _INTRADAY_INTERVALS_ORDERED:
                    if _days_ago > _INTRADAY_INTERVAL_MAX_DAYS[interval]:
                        logger.debug(
                            f"[ExecutionSimulator] {ticker} {interval}봉 "
                            f"{_days_ago}일 전 — yfinance 제한 초과, 스킵"
                        )
                        continue
                    logger.debug(
                        f"[ExecutionSimulator] {ticker} {interval}봉 다운로드 시도 "
                        f"({_days_ago}일 전)"
                    )
                    df = self._download_intraday_bars(_BD, ticker, interval)
                    if df is not None and not df.empty and len(df) > 2:
                        _cache_file = (
                            _DAILY_BARS_CACHE_DIR / _BD.isoformat()
                            / f"{ticker}.{interval}.pkl"
                        )
                        try:
                            _cache_file.parent.mkdir(parents=True, exist_ok=True)
                            df.to_pickle(_cache_file)
                            # 진짜 데이터 저장 성공 → synthetic.1m.pkl 있으면 삭제
                            _syn_stale = _cache_file.parent / f"{ticker}.synthetic.1m.pkl"
                            if _syn_stale.exists():
                                _syn_stale.unlink()
                                logger.info(
                                    f"[ExecutionSimulator] {ticker} 진짜 {interval}봉 확보 "
                                    f"→ synthetic.1m.pkl 삭제"
                                )
                        except Exception:
                            pass
                        full_bars     = df
                        used_interval = interval
                        _is_synthetic = False   # 실제 yfinance 다운로드
                        logger.debug(
                            f"[ExecutionSimulator] {ticker} {interval}봉 "
                            f"다운로드 성공 ({len(df)}행) → 캐시 저장"
                        )
                        break
                    logger.debug(
                        f"[ExecutionSimulator] {ticker} {interval}봉 다운로드 실패 "
                        f"→ 다음 인터벌"
                    )

            # ── Step 2.5: yfinance 전체 실패 → Brownian Bridge synthetic 1m ──
            if full_bars is None:
                _synth = self._try_synthetic_bars(_BD, ticker)
                if _synth is not None:
                    full_bars     = _synth
                    used_interval = "1m"
                    _is_synthetic = True   # Brownian Bridge 합성봉 사용

            self._backtest_bar_cache[_full_key]              = full_bars
            self._backtest_bar_cache[_int_key]               = used_interval
            self._backtest_bar_cache[f"{ticker}__synthetic"] = _is_synthetic

        full_bars     = self._backtest_bar_cache[_full_key]
        used_interval = self._backtest_bar_cache.get(_int_key) or "5m"

        if full_bars is None or full_bars.empty:
            return None

        # ── BUY/SELL 구간 슬라이싱 ─────────────────────────────────────────────
        n = len(full_bars)
        if action == "SELL":
            cut    = max(1, n // 6)       # 마지막 1/6 — EOD 종가 근방
            sliced = full_bars.iloc[-cut:]
        elif ticker in settings.INVERSE_ETFS:
            sliced = full_bars.iloc[:3]   # 09:03 대기 진입 — INVERSE_GAP_TRAP 관찰 후 체결
        else:
            sliced = full_bars.iloc[:1]   # 시초가 1봉 — 09:00 개장 단일봉 진입

        # ── 볼륨 15분 등가 정규화 ──────────────────────────────────────────────
        _minutes_per_bar = {"1m": 1, "5m": 5, "30m": 30, "1h": 60}.get(
            used_interval, 5
        )
        _slice_minutes = len(sliced) * _minutes_per_bar
        if _slice_minutes > 15:
            _vol_scale = 15.0 / _slice_minutes
            sliced = sliced.copy()
            sliced["volume"] = sliced["volume"] * _vol_scale

        logger.debug(
            f"[ExecutionSimulator] {ticker} {action} {used_interval}봉 "
            f"{len(sliced)}/{n}봉 사용 "
            f"(open≈{float(sliced['open'].iloc[0]):,.0f} "
            f"close≈{float(sliced['close'].iloc[-1]):,.0f})"
        )
        return sliced

    def _fetch_full_day_intraday(self, ticker: str) -> Optional[pd.DataFrame]:
        """
        백테스트 당일 전체 장중봉 (슬라이싱 없음) — 포지션 관리 시뮬레이션용.

        BUY/SELL 슬라이싱 없이 09:00~15:30 전 구간 반환.
        `_fetch_backtest_intraday_bars` 와 동일한 메모리 캐시 공유.
        """
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is None:
            return None

        _full_key = f"{ticker}__full"
        if _full_key in self._backtest_bar_cache:
            return self._backtest_bar_cache[_full_key]

        # 캐시 미존재 → BUY 슬라이싱 호출로 전체 봉 캐시 채움 (슬라이스 자체는 버림)
        self._fetch_backtest_intraday_bars(ticker, action="BUY")
        return self._backtest_bar_cache.get(_full_key)

    @staticmethod
    def simulate_emotional_exit(
        entry_price:        float,
        full_bars:          Optional[pd.DataFrame],
        entry_bar_idx:      int   = 0,      # 이 인덱스부터 SL/TP/Trail 활성화 (pre-entry 봉 제외)
        sl_pct:             float = 2.0,    # 하드 손절 (진입가 대비 -2%)
        tp_pct:             float = 25.0,   # 하드 익절 (+25%)
        trail_activate_pct: float = 10.0,   # 트레일링 활성화 임계 (+10% 마다)
        trail_sl_pct:       float = 5.0,    # 고가 대비 트레일링 손절 (-5%)
        cutoff_time_str:    str   = "15:20",# 장 종료 10분 전 타임컷 (KST)
        sl_ref_price:       Optional[float] = None,  # [Option B] SL 기준가격 오버라이드 (DECOUPLING: 시가 기준)
    ) -> Tuple[float, str]:
        """
        EmotionalAI 포지션 장중 청산 규칙 바-by-바 시뮬레이션.

        entry_bar_idx: BUY TWAP이 완료되는 봉 인덱스 (= len(full_bars)//3).
          이 인덱스 이전 봉은 타임컷만 체크하고 SL/TP/Trail은 건너뜀.
          → 진입 전 pre-entry 봉에서 발생하는 false SL trigger 방지.

        규칙 (우선순위 순):
          0. TimeCut : 15:20 KST 이후 봉 — 진입 여부 무관 항상 적용
          1. Hard SL : bar_low  ≤ entry × (1 − sl_pct/100)  → 즉시 손절  [entry_bar_idx 이후]
          2. Hard TP : bar_high ≥ entry × (1 + tp_pct/100)  → 즉시 익절  [entry_bar_idx 이후]
          3. Trailing: +trail_activate_pct% 도달 시 활성화                [entry_bar_idx 이후]
             · +10% 마다 최근 3봉 추세 확인 → 하락 추세면 바 종가로 청산
             · 고가 대비 -trail_sl_pct% 이탈 시 청산

        Returns:
            (exit_price, reason_str)  — 청산가격, trigger 이유 문자열
        """
        if full_bars is None or full_bars.empty:
            return entry_price, (
                "Trigger: NO_BARS | Stance: SELL | "
                "Detail: No intraday data — exit at entry price"
            )

        # [Option B] DECOUPLING_MEME: SL 기준가격을 시가(open)로 앵커
        # Berkman et al.(2012): 갭업 후 장중 평균회귀 → TWAP 기준 SL = 허위 손절 유발
        # sl_ref_price 제공 시(시가) sl_price는 시가 기준, entry_price는 TP/Trail 기준 유지
        _sl_ref    = sl_ref_price if (sl_ref_price is not None and sl_ref_price > 0) else entry_price
        sl_price   = _sl_ref    * (1.0 - sl_pct  / 100.0)
        tp_price   = entry_price * (1.0 + tp_pct  / 100.0)
        trail_act  = entry_price * (1.0 + trail_activate_pct / 100.0)

        high_watermark   = entry_price
        trailing_active  = False
        next_check_level = trail_act   # 첫 트레일링 체크 (+10%)

        cutoff_h, cutoff_m = map(int, cutoff_time_str.split(":"))

        for i in range(len(full_bars)):
            bar      = full_bars.iloc[i]
            bar_high  = float(bar.get("high",  bar.get("close", entry_price)))
            bar_low   = float(bar.get("low",   bar.get("close", entry_price)))
            bar_close = float(bar.get("close", entry_price))
            bar_open  = float(bar.get("open",  bar_close))
            ts        = full_bars.index[i]

            # ─ 타임컷: 15:20 KST 이후 봉 — EMO_MAX_HOLD_DAYS<=1 일 때만 적용 ─
            try:
                from src.config import settings as _settings_p50_tc
                _tc_max_hold = int(getattr(_settings_p50_tc, "EMO_MAX_HOLD_DAYS", 1))
            except Exception:
                _tc_max_hold = 1
            try:
                if _tc_max_hold <= 1 and hasattr(ts, "hour"):
                    if ts.hour > cutoff_h or (ts.hour == cutoff_h and ts.minute >= cutoff_m):
                        return bar_close, (
                            f"Trigger: TIME_CUT | Stance: SELL | "
                            f"Detail: {cutoff_time_str} KST, "
                            f"P&L {(bar_close / entry_price - 1) * 100:+.1f}%"
                        )
            except Exception:
                pass

            # ─ P33 (2026-05-19) Pre-EOD Small Profit Lock ───────────────
            # 14:50 KST 이후 small profit (0 < pnl < +5%) → 즉시 익절
            # Goal: TIME_CUT으로 흘러가 드리프트 되는 소액 winners 캡처.
            try:
                from src.config import settings as _settings_p33
                _p33_enabled = getattr(_settings_p33, "EMO_PRE_EOD_LOCK_ENABLED", True)
                _p33_hour = int(getattr(_settings_p33, "EMO_PRE_EOD_LOCK_HOUR", 14))
                _p33_min = int(getattr(_settings_p33, "EMO_PRE_EOD_LOCK_MIN", 50))
                _p33_max_pct = float(getattr(_settings_p33, "EMO_PRE_EOD_LOCK_MAX_PCT", 5.0))
            except Exception:
                _p33_enabled = True; _p33_hour = 14; _p33_min = 50; _p33_max_pct = 5.0
            if (_p33_enabled and i >= entry_bar_idx
                    and hasattr(ts, "hour")
                    and (ts.hour > _p33_hour or (ts.hour == _p33_hour and ts.minute >= _p33_min))):
                _pnl_pct = (bar_close / entry_price - 1.0) * 100.0
                if 0.0 < _pnl_pct < _p33_max_pct:
                    return bar_close, (
                        f"Trigger: PRE_EOD_LOCK | Stance: SELL | "
                        f"Detail: {_p33_hour:02d}:{_p33_min:02d} KST, P&L=+{_pnl_pct:.1f}% lock"
                    )

            # ─ Pre-entry 봉: SL/TP/Trail 비활성 (BUY TWAP 진행 중) ───────
            if i < entry_bar_idx:
                continue

            # ─ 고가 워터마크 갱신 (진입 이후만) ──────────────────────────
            high_watermark = max(high_watermark, bar_high)

            # ─ Hard SL: -2% ────────────────────────────────────────────────
            if bar_low <= sl_price:
                # 갭다운 보호: 봉 시가와 SL 중 불리한 쪽 적용
                exit_px = min(bar_open, sl_price)
                return exit_px, (
                    f"Trigger: HARD_SL | Stance: SELL | "
                    f"Detail: -{sl_pct:.1f}% SL hit, "
                    f"entry={entry_price:,.0f} → exit={exit_px:,.0f}"
                )

            # ─ Hard TP: +25% ───────────────────────────────────────────────
            if bar_high >= tp_price:
                return tp_price, (
                    f"Trigger: HARD_TP | Stance: SELL | "
                    f"Detail: +{tp_pct:.1f}% TP hit, "
                    f"entry={entry_price:,.0f} → exit={tp_price:,.0f}"
                )

            # ─ P30 C Williams %R Early Profit Lock (2026-05-19) ───────────
            # P31a (2026-05-19): profit threshold settings 기반 (default +3%)
            # +X% 이상 이익 도달 후, 직전 30봉 intraday Williams %R >= -10
            # (극단 overbought=군중 정점)에서 익절. Goal: RR 1:2 향상.
            try:
                from src.config import settings as _settings_p30
                _p30_enabled = getattr(_settings_p30, "EMO_WILLIAMS_EXIT_ENABLED", True)
                _p30_profit_min = float(getattr(_settings_p30, "EMO_WILLIAMS_EXIT_PROFIT_MIN_PCT", 5.0))
            except Exception:
                _p30_enabled = True
                _p30_profit_min = 5.0
            if (_p30_enabled
                    and bar_close >= entry_price * (1.0 + _p30_profit_min / 100.0)
                    and i >= entry_bar_idx + 29):
                try:
                    _recent_30 = full_bars.iloc[i - 29:i + 1]
                    _hh = float(_recent_30["high"].max())
                    _ll = float(_recent_30["low"].min())
                    _denom = _hh - _ll
                    if _denom > 0:
                        _wr_intra = (_hh - bar_close) / _denom * -100.0
                        # P31b (2026-05-19): rejection confirmation 추가 옵션
                        # bar가 high 근접에서 닫혀서 아직 상승 중이면 exit 보류,
                        # bar_close < bar_high * 0.995 (≥0.5% pullback from high) OR
                        # bar_close < bar_open (음봉) 일 때만 exit.
                        try:
                            _rej_req = getattr(_settings_p30, "EMO_WILLIAMS_EXIT_REJECTION_REQUIRED", False)
                        except Exception:
                            _rej_req = False
                        _rejection_ok = True
                        if _rej_req:
                            _rejection_ok = (
                                bar_close < bar_high * 0.995
                                or bar_close < bar_open
                            )
                        if _wr_intra >= -10.0 and _rejection_ok:
                            return bar_close, (
                                f"Trigger: WILLIAMS_PEAK | Stance: SELL | "
                                f"Detail: Williams%R={_wr_intra:.0f}>=-10 at +"
                                f"{(bar_close / entry_price - 1) * 100:.1f}%, crowd peak lock"
                            )
                except Exception:
                    pass

            # ─ +10% 마다 추세 확인 + 트레일링 활성화 ──────────────────────
            while bar_high >= next_check_level:
                trailing_active = True
                # 최근 3봉 추세 확인 (종가 기울기 양수 여부)
                start_idx = max(entry_bar_idx, i - 2)
                recent    = full_bars.iloc[start_idx:i + 1]
                if len(recent) >= 2:
                    is_up = float(recent["close"].iloc[-1]) > float(recent["close"].iloc[0])
                else:
                    is_up = True
                if not is_up:
                    return bar_close, (
                        f"Trigger: TRAILING_TREND_BREAK | Stance: SELL | "
                        f"Detail: Uptrend broken at "
                        f"+{(next_check_level / entry_price - 1) * 100:.0f}% milestone, "
                        f"exit={bar_close:,.0f}"
                    )
                next_check_level *= (1.0 + trail_activate_pct / 100.0)

            # ─ 트레일링 SL: 고가 대비 -5% ──────────────────────────────────
            # P32 (2026-05-19): 큰 winner(high>=entry*1.07) 도달 후 trail 타이트닝 -5%→-3%
            # Goal: 7% 이상 도달 winners의 더 많은 profit 보존.
            if trailing_active:
                _profit_at_high = (high_watermark / entry_price - 1.0) * 100.0
                try:
                    from src.config import settings as _settings_p32
                    _p32_enabled = getattr(_settings_p32, "EMO_BIG_WINNER_TIGHTEN_ENABLED", True)
                    _p32_threshold = float(getattr(_settings_p32, "EMO_BIG_WINNER_TIGHTEN_THRESHOLD_PCT", 7.0))
                    _p32_tight_pct = float(getattr(_settings_p32, "EMO_BIG_WINNER_TIGHTEN_TRAIL_PCT", 3.0))
                except Exception:
                    _p32_enabled = True; _p32_threshold = 7.0; _p32_tight_pct = 3.0
                _effective_trail_pct = trail_sl_pct
                if _p32_enabled and _profit_at_high >= _p32_threshold:
                    # P32 TIGHTEN (5%→3%) at +7% — P47 LOOSEN 시도 REJECT.
                    _effective_trail_pct = min(trail_sl_pct, _p32_tight_pct)
                trail_level = high_watermark * (1.0 - _effective_trail_pct / 100.0)
                if bar_low <= trail_level:
                    exit_px = max(trail_level, bar_low)
                    return exit_px, (
                        f"Trigger: TRAILING_SL | Stance: SELL | "
                        f"Detail: -{_effective_trail_pct:.1f}% from high "
                        f"{high_watermark:,.0f}, exit={exit_px:,.0f}"
                    )

        # P54 (2026-05-20): EMO_MAX_HOLD_DAYS>1 일 때 EOD_CLOSE 비활성 → HOLD_OVER
        # Codex 진단: SELL이 의도치 않게 fire되어 3-day hold 무력화 + duplication bug
        try:
            from src.config import settings as _s_mhd_eod
            _mhd_eod = int(getattr(_s_mhd_eod, "EMO_MAX_HOLD_DAYS", 1))
        except Exception:
            _mhd_eod = 1
        if _mhd_eod > 1:
            # 진입가 반환 (가짜 가격) + HOLD_OVER trigger — 호출자가 SELL 안 함
            return entry_price, (
                "Trigger: HOLD_OVER | Stance: HOLD | "
                "Detail: EMO_MAX_HOLD_DAYS>1, carry to next day"
            )
        # 청산 조건 미발생 → 마지막 봉 종가 (EOD fallback, 1-day mode만)
        last_close = float(full_bars["close"].iloc[-1])
        return last_close, (
            f"Trigger: EOD_CLOSE | Stance: SELL | "
            f"Detail: No exit rule triggered, "
            f"EOD close={last_close:,.0f} "
            f"P&L {(last_close / entry_price - 1) * 100:+.1f}%"
        )

    def simulate_emotional_exit_plan(
        self,
        entry_price: float,
        full_bars: Optional[pd.DataFrame],
        entry_bar_idx: int = 0,
        sl_pct: float = 2.0,
        tp_pct: float = 25.0,
        trail_activate_pct: float = 10.0,
        trail_sl_pct: float = 5.0,
        cutoff_time_str: str = "15:20",
        sl_ref_price: Optional[float] = None,
        split_policy: Optional["SplitExitPolicy"] = None,
    ) -> list:
        """Multi-leg exit plan for EmotionalAI first-day intraday path.

        Returns list[ExitSignal].

        Backward compat: if split_policy is None, disabled, or HOLD_OVER is triggered,
        returns list with single ExitSignal (qty_pct=1.0, is_final=True) equivalent to
        calling simulate_emotional_exit directly.

        To enable split exits:
            from src.engine.split_exit_policy import SplitExitPolicy, SplitExitLeg
            policy = SplitExitPolicy(
                enabled=True,
                legs=(SplitExitLeg(3.0, 0.4, "TP1"), SplitExitLeg(6.0, 0.4, "TP2")),
            )
        """
        from src.engine.split_exit_policy import ExitSignal, SplitExitPolicy as _SEP

        _policy = split_policy if split_policy is not None else _SEP(enabled=False)

        # Backward-compat fast path: disabled policy or no legs
        if not _policy.enabled or not _policy.legs:
            single_price, single_reason = self.simulate_emotional_exit(
                entry_price=entry_price,
                full_bars=full_bars,
                entry_bar_idx=entry_bar_idx,
                sl_pct=sl_pct,
                tp_pct=tp_pct,
                trail_activate_pct=trail_activate_pct,
                trail_sl_pct=trail_sl_pct,
                cutoff_time_str=cutoff_time_str,
                sl_ref_price=sl_ref_price,
            )
            return [ExitSignal(
                price=single_price,
                reason=single_reason,
                qty_pct=1.0,
                is_final=True,
                leg_label="FULL",
            )]

        # HOLD_OVER fast path: multi-day hold — split exits do not apply cross-session
        # Call once to detect HOLD_OVER trigger; if so, return single HOLD_OVER signal.
        _probe_price, _probe_reason = self.simulate_emotional_exit(
            entry_price=entry_price,
            full_bars=full_bars,
            entry_bar_idx=entry_bar_idx,
            sl_pct=sl_pct,
            tp_pct=tp_pct,
            trail_activate_pct=trail_activate_pct,
            trail_sl_pct=trail_sl_pct,
            cutoff_time_str=cutoff_time_str,
            sl_ref_price=sl_ref_price,
        )
        _probe_trigger = _probe_reason.split("|")[0].replace("Trigger:", "").strip()
        if _probe_trigger == "HOLD_OVER":
            return [ExitSignal(
                price=_probe_price,
                reason=_probe_reason,
                qty_pct=1.0,
                is_final=True,
                leg_label="HOLD_OVER",
            )]

        # Multi-leg path: iterate bars checking partial leg thresholds
        if full_bars is None or full_bars.empty or entry_bar_idx >= len(full_bars):
            return [ExitSignal(
                price=entry_price, reason="NO_BARS_FALLBACK",
                qty_pct=1.0, is_final=True, leg_label="FULL",
            )]

        signals: list = []
        legs_remaining = list(_policy.legs)

        for i in range(entry_bar_idx, len(full_bars)):
            bar = full_bars.iloc[i]
            try:
                bar_high = float(bar.get("high", bar.get("close", entry_price)))
            except Exception:
                continue

            triggered_legs = [
                leg for leg in legs_remaining
                if bar_high >= entry_price * (1.0 + leg.threshold_pct / 100.0)
            ]
            for leg in triggered_legs:
                trigger_price = entry_price * (1.0 + leg.threshold_pct / 100.0)
                ts_str = ""
                try:
                    ts = full_bars.index[i]
                    ts_str = f"{ts.hour:02d}:{ts.minute:02d}" if hasattr(ts, "hour") else ""
                except Exception:
                    pass
                signals.append(ExitSignal(
                    price=trigger_price,
                    reason=f"SPLIT_LEG_{leg.leg_label}",
                    qty_pct=leg.qty_pct,
                    is_final=False,
                    sim_kst_time=ts_str,
                    leg_label=leg.leg_label,
                ))
                legs_remaining.remove(leg)

            if not legs_remaining:
                break

        # Final exit: delegate to simulate_emotional_exit for remainder
        final_price, final_reason = self.simulate_emotional_exit(
            entry_price=entry_price,
            full_bars=full_bars,
            entry_bar_idx=entry_bar_idx,
            sl_pct=sl_pct,
            tp_pct=tp_pct,
            trail_activate_pct=trail_activate_pct,
            trail_sl_pct=trail_sl_pct,
            cutoff_time_str=cutoff_time_str,
            sl_ref_price=sl_ref_price,
        )
        remainder_pct = _policy.remainder_qty_pct()
        if remainder_pct > 0.001:
            signals.append(ExitSignal(
                price=final_price,
                reason=f"FINAL_{final_reason}",
                qty_pct=remainder_pct,
                is_final=True,
                leg_label="FINAL",
            ))
        elif signals:
            # Mark last recorded signal as final
            last = signals[-1]
            signals[-1] = ExitSignal(
                price=last.price, reason=last.reason, qty_pct=last.qty_pct,
                is_final=True, sim_kst_time=last.sim_kst_time, leg_label=last.leg_label,
            )

        return signals if signals else [ExitSignal(
            price=final_price, reason=final_reason,
            qty_pct=1.0, is_final=True, leg_label="FULL",
        )]

    # P145 (2026-05-27): trade-state continuation check per Codex design (REPLACE EARLY_NO_FOLLOWTHROUGH).
    @staticmethod
    def _check_continuation_state(
        regime_name: str,
        bars_after_entry: pd.DataFrame,
        entry_price: float,
        entry_volume: float,
        current_rsi: Optional[float],
        current_macd_hist: Optional[float],
    ) -> Optional[str]:
        """
        Checks whether a HunterAI ACCUMULATION position has lost continuation evidence.

        Returns "EARLY_NO_FOLLOWTHROUGH_STATE" if failure thresholds are met, else None.
        RSI/MACD are optional secondary filters; when None, weak_momentum is treated as False.

        Regime params:
          BEAR/SIDEWAYS: vol_threshold=0.50, breakout_threshold=1.003, rsi_threshold=48,
                         fail_required=2-of-3, earliest_check_bars=3, window_size=3
          BULL:          vol_threshold=0.35, breakout_threshold=1.001, rsi_threshold=45,
                         fail_required=3-of-4, earliest_check_bars=4, window_size=4
        """
        _REGIME_PARAMS: dict = {
            "BEAR":     {"vol_thr": 0.50, "bk_thr": 1.003, "rsi_thr": 48, "earliest": 3, "window": 3},
            "SIDEWAYS": {"vol_thr": 0.50, "bk_thr": 1.003, "rsi_thr": 48, "earliest": 3, "window": 3},
            "BULL":     {"vol_thr": 0.35, "bk_thr": 1.001, "rsi_thr": 45, "earliest": 4, "window": 4},
        }
        params = _REGIME_PARAMS.get(regime_name, _REGIME_PARAMS["SIDEWAYS"])

        n_bars = len(bars_after_entry)
        if n_bars < params["earliest"]:
            return None

        window = bars_after_entry.iloc[-params["window"]:]
        if len(window) < params["window"]:
            return None

        if entry_volume <= 0:
            return None

        price_fails    = int((window["close"] < entry_price).sum())
        vol_fails      = int((window["volume"] < entry_volume * params["vol_thr"]).sum())
        breakout_fails = int((window["high"] < entry_price * params["bk_thr"]).sum())

        hard_fail = (price_fails >= 2) and (vol_fails >= 2) and (breakout_fails >= 2)
        if not hard_fail:
            return None

        if regime_name == "BULL":
            # BULL: hard_fail AND weak_momentum required
            if current_rsi is None or current_macd_hist is None:
                weak_momentum = False
            else:
                weak_momentum = (current_rsi < params["rsi_thr"]) and (current_macd_hist <= 0)
            if not weak_momentum:
                return None

        return "EARLY_NO_FOLLOWTHROUGH_STATE"

    @staticmethod
    def simulate_hunter_exit(
        entry_price:        float,
        full_bars:          Optional[pd.DataFrame],
        entry_bar_idx:      int   = 0,
        sl_pct:             float = 1.5,
        tp_pct:             float = 3.0,
        trail_activate_pct: float = 2.5,
        trail_sl_pct:       float = 1.5,
        cutoff_time_str:    str   = "09:45",
        early_exit_bars:    int   = 0,   # P118: 0=disabled, N=N봉 후 follow-through 검사
        early_exit_min_high_pct: float = 0.5,  # P118: N봉 내 high가 entry+0.5% 미달 시 청산
        continuation_regime: Optional[str] = None,   # P145: "BEAR"/"SIDEWAYS"/"BULL"; None=skip
        entry_volume:        Optional[float] = None,  # P145: volume at entry bar
        tp1_pct:             float = 0.0,             # P147: 0=disabled; >0 enables BE-move at +tp1_pct%
        be_offset_pct:       float = 0.3,             # P147: SL shifts to entry+be_offset_pct% on BE-move
        be_trail_sl_pct:     float = 1.5,             # P147: trail_sl_pct after BE-move (tighter trail)
        split_tp1_pct:       float = 0.0,             # P157: 0=disabled; >0 = % gain threshold for 1st virtual partial exit
        split_tp2_pct:       float = 0.0,             # P157: % gain threshold for 2nd virtual partial exit
        split_tp1_qty:       float = 0.4,             # P157: fraction of position virtually exited at TP1 (default 40%)
        split_tp2_qty:       float = 0.4,             # P157: fraction of position virtually exited at TP2 (default 40%)
    ) -> Tuple[float, str]:
        """
        HunterAI position intraday exit simulation (bar-by-bar).

        HunterAI-specific rules:
          - TIME_CUT is ALWAYS active (unconditional 45-minute scalp concept).
          - No EMO_MAX_HOLD_DAYS gate — TIME_CUT fires regardless of settings.
          - No EMO_WILLIAMS_EXIT, EMO_PRE_EOD_LOCK, EMO_BIG_WINNER_TIGHTEN logic.
          - Basic SL / TP / Trailing only.

        Rules (priority order):
          0. TimeCut : bar at or after cutoff_time_str — always fires
          1. Hard SL : bar_low  <= entry * (1 - sl_pct/100)
          2. Hard TP : bar_high >= entry * (1 + tp_pct/100)
          3. Trailing: activates at +trail_activate_pct%; trails high by trail_sl_pct%

        Returns:
            (exit_price, reason_str)
        """
        if full_bars is None or full_bars.empty:
            return entry_price, (
                "Trigger: NO_BARS | Stance: SELL | "
                "Detail: No intraday data — exit at entry price"
            )

        sl_price  = entry_price * (1.0 - sl_pct  / 100.0)
        tp_price  = entry_price * (1.0 + tp_pct  / 100.0)
        trail_act = entry_price * (1.0 + trail_activate_pct / 100.0)

        high_watermark      = entry_price
        trailing_active     = False
        next_check_level    = trail_act
        current_sl_price    = sl_price          # P147: mutable SL (BE-move updates this)
        be_moved            = False             # P147: True once TP1 level reached
        active_trail_sl_pct = trail_sl_pct     # P147: may switch to be_trail_sl_pct after BE-move

        # P157: split-exit virtual tracking (weighted-average exit price simulation)
        _split_active        = split_tp1_pct > 0.0
        _split_tp1_hit_price: Optional[float] = None
        _split_tp2_hit_price: Optional[float] = None

        def _apply_split(raw_px: float, raw_reason: str) -> Tuple[float, str]:
            """P157: compute weighted-average exit price from virtual partial exits.
            Called at every real exit point; no-op when split_tp1_pct==0.0."""
            if not _split_active:
                return raw_px, raw_reason
            tp1_hit = _split_tp1_hit_price is not None
            tp2_hit = _split_tp2_hit_price is not None
            if tp1_hit and tp2_hit:
                remainder_qty = 1.0 - split_tp1_qty - split_tp2_qty
                weighted_px = (
                    _split_tp1_hit_price * split_tp1_qty  # type: ignore[operator]
                    + _split_tp2_hit_price * split_tp2_qty  # type: ignore[operator]
                    + raw_px * remainder_qty
                )
                tag = "SPLIT_EXIT_TP1_TP2_FINAL"
            elif tp1_hit:
                remainder_qty = 1.0 - split_tp1_qty
                weighted_px = (
                    _split_tp1_hit_price * split_tp1_qty  # type: ignore[operator]
                    + raw_px * remainder_qty
                )
                tag = "SPLIT_EXIT_TP1_FINAL"
            else:
                return raw_px, raw_reason  # no partials hit — original behavior
            split_reason = (
                f"[P157:{tag} w={weighted_px:,.0f}] " + raw_reason
            )
            return weighted_px, split_reason

        cutoff_h, cutoff_m = map(int, cutoff_time_str.split(":"))

        for i in range(len(full_bars)):
            bar       = full_bars.iloc[i]
            bar_high  = float(bar.get("high",  bar.get("close", entry_price)))
            bar_low   = float(bar.get("low",   bar.get("close", entry_price)))
            bar_close = float(bar.get("close", entry_price))
            bar_open  = float(bar.get("open",  bar_close))
            ts        = full_bars.index[i]

            # TIME_CUT: always active — HunterAI 45-minute scalp concept
            try:
                if hasattr(ts, "hour"):
                    if ts.hour > cutoff_h or (ts.hour == cutoff_h and ts.minute >= cutoff_m):
                        return _apply_split(bar_close, (
                            f"Trigger: TIME_CUT | Stance: SELL | "
                            f"Detail: {cutoff_time_str} KST, "
                            f"P&L {(bar_close / entry_price - 1) * 100:+.1f}%"
                        ))
            except Exception:
                pass

            # Pre-entry bars: skip SL/TP/Trail
            if i < entry_bar_idx:
                continue

            # High watermark update (post-entry only)
            high_watermark = max(high_watermark, bar_high)

            # ── P118: 15분 follow-through 실패 조기 청산 (Codex 권고) ──
            # N봉 후에도 high_watermark가 entry+min_pct% 미달 시 즉시 청산
            # BEAR/SIDEWAYS noise trap 회피, avg_loss 압축으로 RR 개선
            if early_exit_bars > 0 and (i - entry_bar_idx) >= early_exit_bars:
                _ft_threshold = entry_price * (1.0 + early_exit_min_high_pct / 100.0)
                if high_watermark < _ft_threshold:
                    return _apply_split(bar_close, (
                        f"Trigger: EARLY_NO_FOLLOWTHROUGH | Stance: SELL | "
                        f"Detail: high_watermark={high_watermark:,.0f} < entry+{early_exit_min_high_pct:.1f}% "
                        f"after {early_exit_bars} bars, P&L {(bar_close / entry_price - 1) * 100:+.1f}%"
                    ))

            # ── P145: trade-state continuation check (layered on top of P118 fallback) ──
            if continuation_regime is not None and entry_volume is not None:
                _bars_since_entry = full_bars.iloc[entry_bar_idx: i + 1]
                _cont_result = ExecutionSimulator._check_continuation_state(
                    regime_name      = continuation_regime,
                    bars_after_entry = _bars_since_entry,
                    entry_price      = entry_price,
                    entry_volume     = entry_volume,
                    current_rsi      = None,
                    current_macd_hist= None,
                )
                if _cont_result is not None:
                    return _apply_split(bar_close, (
                        f"Trigger: {_cont_result} | Stance: SELL | "
                        f"Detail: regime={continuation_regime} hard_fail window, "
                        f"P&L {(bar_close / entry_price - 1) * 100:+.1f}%"
                    ))

            # P147: TP1 break-even shift — once +tp1_pct% reached, SL becomes entry+be_offset_pct%
            # tp1_pct=0.0 (default) disables this block entirely → behavior identical to pre-P147
            if tp1_pct > 0.0 and not be_moved and bar_high >= entry_price * (1.0 + tp1_pct / 100.0):
                new_sl_price = entry_price * (1.0 + be_offset_pct / 100.0)
                if new_sl_price > current_sl_price:
                    current_sl_price = new_sl_price
                be_moved = True
                active_trail_sl_pct = be_trail_sl_pct  # tighter trail kicks in after BE-move

            # P157: split-exit virtual partial recording (orthogonal to BE-move; both can trigger same bar)
            # Records the price at which each virtual tranche would have been exited.
            # Does NOT affect SL/TP/trail logic — purely for weighted-average exit price at final return.
            if _split_active:
                if _split_tp1_hit_price is None and bar_high >= entry_price * (1.0 + split_tp1_pct / 100.0):
                    _split_tp1_hit_price = entry_price * (1.0 + split_tp1_pct / 100.0)
                if (split_tp2_pct > 0.0 and _split_tp2_hit_price is None
                        and bar_high >= entry_price * (1.0 + split_tp2_pct / 100.0)):
                    _split_tp2_hit_price = entry_price * (1.0 + split_tp2_pct / 100.0)

            # Hard SL (uses current_sl_price, which may have been raised by BE-move)
            if bar_low <= current_sl_price:
                exit_px = min(bar_open, current_sl_price)
                return _apply_split(exit_px, (
                    f"Trigger: HARD_SL | Stance: SELL | "
                    f"Detail: -{sl_pct:.1f}% SL hit{'(BE)' if be_moved else ''}, "
                    f"entry={entry_price:,.0f} -> exit={exit_px:,.0f}"
                ))

            # Hard TP
            if bar_high >= tp_price:
                return _apply_split(tp_price, (
                    f"Trigger: HARD_TP | Stance: SELL | "
                    f"Detail: +{tp_pct:.1f}% TP hit, "
                    f"entry={entry_price:,.0f} -> exit={tp_price:,.0f}"
                ))

            # Trailing activation milestones
            while bar_high >= next_check_level:
                trailing_active = True
                start_idx = max(entry_bar_idx, i - 2)
                recent = full_bars.iloc[start_idx:i + 1]
                if len(recent) >= 2:
                    is_up = float(recent["close"].iloc[-1]) > float(recent["close"].iloc[0])
                else:
                    is_up = True
                if not is_up:
                    return _apply_split(bar_close, (
                        f"Trigger: TRAILING_TREND_BREAK | Stance: SELL | "
                        f"Detail: Uptrend broken at "
                        f"+{(next_check_level / entry_price - 1) * 100:.0f}% milestone, "
                        f"exit={bar_close:,.0f}"
                    ))
                next_check_level *= (1.0 + trail_activate_pct / 100.0)

            # Trailing SL: active_trail_sl_pct% from high watermark
            # (active_trail_sl_pct == trail_sl_pct initially; switches to be_trail_sl_pct after BE-move)
            if trailing_active:
                trail_level = high_watermark * (1.0 - active_trail_sl_pct / 100.0)
                if bar_low <= trail_level:
                    exit_px = max(trail_level, bar_low)
                    return _apply_split(exit_px, (
                        f"Trigger: TRAILING_SL | Stance: SELL | "
                        f"Detail: -{active_trail_sl_pct:.1f}% from high "
                        f"{high_watermark:,.0f}, exit={exit_px:,.0f}"
                    ))

        # No exit triggered -> EOD fallback
        last_close = float(full_bars["close"].iloc[-1])
        return _apply_split(last_close, (
            f"Trigger: EOD_CLOSE | Stance: SELL | "
            f"Detail: No exit rule triggered, "
            f"EOD close={last_close:,.0f} "
            f"P&L {(last_close / entry_price - 1) * 100:+.1f}%"
        ))

    def simulate_hunter_exit_plan(
        self,
        entry_price: float,
        full_bars: Optional[pd.DataFrame],
        entry_bar_idx: int,
        tp_pct: float,
        sl_pct: float,
        trail_activate_pct: float,
        trail_sl_pct: float,
        cutoff_time_str: str,
        split_policy: "SplitExitPolicy",
        early_exit_bars: int = 0,
        early_exit_min_high_pct: float = 0.5,
        continuation_regime: Optional[str] = None,
        entry_volume: Optional[float] = None,
        tp1_pct: float = 0.0,
        be_offset_pct: float = 0.3,
        be_trail_sl_pct: float = 1.5,
    ) -> list:
        """Multi-leg exit plan. Returns list[ExitSignal].

        For each bar after entry, check if any unfilled partial leg's threshold is hit.
        When triggered, record an ExitSignal with that leg's qty_pct.
        Final exit (TP/SL/trail/EOD) returns final ExitSignal with remainder qty_pct.

        Backward compat: if split_policy.enabled=False, returns list with single ExitSignal
        equivalent to calling simulate_hunter_exit (qty_pct=1.0, is_final=True).
        """
        from src.engine.split_exit_policy import ExitSignal, SplitExitPolicy

        # Backward-compat fast path
        if not split_policy.enabled or not split_policy.legs:
            single_price, single_reason = self.simulate_hunter_exit(
                entry_price=entry_price,
                full_bars=full_bars,
                entry_bar_idx=entry_bar_idx,
                tp_pct=tp_pct,
                sl_pct=sl_pct,
                trail_activate_pct=trail_activate_pct,
                trail_sl_pct=trail_sl_pct,
                cutoff_time_str=cutoff_time_str,
                early_exit_bars=early_exit_bars,
                early_exit_min_high_pct=early_exit_min_high_pct,
                continuation_regime=continuation_regime,
                entry_volume=entry_volume,
                tp1_pct=tp1_pct,
                be_offset_pct=be_offset_pct,
                be_trail_sl_pct=be_trail_sl_pct,
            )
            return [ExitSignal(
                price=single_price,
                reason=single_reason,
                qty_pct=1.0,
                is_final=True,
                leg_label="FULL",
            )]

        # Multi-leg path: iterate bars, check leg thresholds, record partial exits
        signals: list = []
        legs_remaining = list(split_policy.legs)  # mutable copy

        # Iterate bars after entry (similar to simulate_hunter_exit logic)
        if full_bars is None or full_bars.empty or entry_bar_idx >= len(full_bars):
            # Defensive fallback: single exit at entry price
            return [ExitSignal(
                price=entry_price, reason="NO_BARS_FALLBACK",
                qty_pct=1.0, is_final=True, leg_label="FULL",
            )]

        for i in range(entry_bar_idx + 1, len(full_bars)):
            bar = full_bars.iloc[i]
            try:
                bar_high = float(bar["high"])
            except Exception:
                continue

            # Check leg thresholds (in order, since policy validates ascending)
            triggered_legs = []
            for leg in legs_remaining:
                trigger_price = entry_price * (1.0 + leg.threshold_pct / 100.0)
                if bar_high >= trigger_price:
                    triggered_legs.append(leg)

            # Record signals for triggered legs at this bar
            for leg in triggered_legs:
                trigger_price = entry_price * (1.0 + leg.threshold_pct / 100.0)
                ts_str = ""
                try:
                    ts = full_bars.index[i]
                    ts_str = f"{ts.hour:02d}:{ts.minute:02d}" if hasattr(ts, "hour") else ""
                except Exception:
                    pass
                signals.append(ExitSignal(
                    price=trigger_price,
                    reason=f"SPLIT_LEG_{leg.leg_label}",
                    qty_pct=leg.qty_pct,
                    is_final=False,
                    sim_kst_time=ts_str,
                    leg_label=leg.leg_label,
                ))
                legs_remaining.remove(leg)

            # Once all partial legs filled, continue to final exit handling
            if not legs_remaining:
                break

        # Final exit for remainder: call legacy simulate_hunter_exit
        final_price, final_reason = self.simulate_hunter_exit(
            entry_price=entry_price,
            full_bars=full_bars,
            entry_bar_idx=entry_bar_idx,
            tp_pct=tp_pct,
            sl_pct=sl_pct,
            trail_activate_pct=trail_activate_pct,
            trail_sl_pct=trail_sl_pct,
            cutoff_time_str=cutoff_time_str,
            early_exit_bars=early_exit_bars,
            early_exit_min_high_pct=early_exit_min_high_pct,
            continuation_regime=continuation_regime,
            entry_volume=entry_volume,
            tp1_pct=tp1_pct,
            be_offset_pct=be_offset_pct,
            be_trail_sl_pct=be_trail_sl_pct,
        )
        remainder_pct = split_policy.remainder_qty_pct()
        if remainder_pct > 0.001:
            signals.append(ExitSignal(
                price=final_price,
                reason=f"FINAL_{final_reason}",
                qty_pct=remainder_pct,
                is_final=True,
                leg_label="FINAL",
            ))
        elif signals:
            # mark last signal as final
            last = signals[-1]
            signals[-1] = ExitSignal(
                price=last.price, reason=last.reason, qty_pct=last.qty_pct,
                is_final=True, sim_kst_time=last.sim_kst_time, leg_label=last.leg_label,
            )

        return signals

    def _try_synthetic_bars(
        self,
        bd: datetime.date,
        ticker: str,
    ) -> Optional[pd.DataFrame]:
        """
        Step 2.5 fallback: yfinance 실패 시 Brownian Bridge로 synthetic 1m 생성.

        우선순위:
          1. 낮은 해상도 pkl (5m > 30m > 1h) → disaggregate_to_1m
          2. 일봉 OHLCV 스냅샷 → disaggregate_to_1m (390바/일)

        성공 시 {ticker}.1m.pkl 로 캐시 저장 (다음 실행 시 Step 1에서 직접 사용).
        실패 시 None 반환 → 기존 Option B (일봉 프록시) 로 연속 폴백.
        """
        try:
            from src.data.synthetic_bars import get_synthetic_1m as _get_synth

            bd_str         = bd.isoformat()
            _coarser_df:   Optional[pd.DataFrame] = None
            _coarser_label: Optional[str]          = None

            # 낮은 해상도 pkl 탐색 (5m > 30m > 1h)
            for _iv in ["5m", "30m", "1h"]:
                _cf = _DAILY_BARS_CACHE_DIR / bd_str / f"{ticker}.{_iv}.pkl"
                if _cf.exists():
                    try:
                        _tmp = pd.read_pickle(_cf)
                        if _tmp is not None and not _tmp.empty:
                            _coarser_df    = _tmp
                            _coarser_label = _iv
                            break
                    except Exception:
                        pass

            # 일봉 OHLCV fallback
            _daily_df: Optional[pd.DataFrame] = None
            if _coarser_df is None:
                from src.data.snapshot_store import load_ohlcv as _lo
                _daily_df = _lo(bd_str, ticker)
                if _daily_df is None or _daily_df.empty:
                    return None

            result = _get_synth(
                ticker,
                target_date=bd_str,
                daily_ohlcv=_daily_df if _daily_df is not None else pd.DataFrame(),
                coarser_intraday=_coarser_df,
                source_label=_coarser_label or "daily",
            )

            if result is None or result.empty or len(result) <= 2:
                return None

            # tz-aware → tz-naive (KST 제거, TWAP 계산에는 인덱스 불필요)
            if getattr(result.index, "tz", None) is not None:
                result = result.copy()
                result.index = result.index.tz_localize(None)

            # {ticker}.synthetic.1m.pkl 로 캐시 저장 (진짜 .1m.pkl 슬롯 오염 방지)
            # 진짜 yfinance 데이터가 나중에 확보되면 자동 삭제됨 (Step 2 참조)
            _pkl = _DAILY_BARS_CACHE_DIR / bd_str / f"{ticker}.synthetic.1m.pkl"
            try:
                _pkl.parent.mkdir(parents=True, exist_ok=True)
                result.to_pickle(_pkl)
            except Exception:
                pass

            logger.info(
                f"[ExecutionSimulator] {ticker} synthetic 1m "
                f"({_coarser_label or 'daily'}→1m, {len(result)}봉) 사용 "
                f"→ {_pkl.name} 캐시 저장 (진짜 데이터 확보 시 자동 대체)"
            )
            return result

        except Exception as _e:
            logger.debug(f"[ExecutionSimulator] {ticker} synthetic bars 생성 실패: {_e}")
            return None

    def _download_intraday_bars(
        self,
        bd: datetime.date,
        ticker: str,
        interval: str,
    ) -> Optional[pd.DataFrame]:
        """
        yfinance에서 백테스트 날짜 당일 장중봉 다운로드.

        KRX 거래 시간 (09:00~15:30 KST) 봉만 필터링해 반환.
        컬럼: open, high, low, close, volume
        """
        try:
            import yfinance as yf
            yf_ticker = ticker if "." in ticker else f"{ticker}.KS"

            def _yf_fetch(sym: str) -> "Optional[pd.DataFrame]":
                r = yf.download(sym, start=bd.isoformat(),
                                end=(bd + datetime.timedelta(days=1)).isoformat(),
                                interval=interval, auto_adjust=True,
                                progress=False, repair=False, threads=False, timeout=20)
                if r is None or r.empty:
                    r = yf.download(sym, start=bd.isoformat(),
                                    end=(bd + datetime.timedelta(days=1)).isoformat(),
                                    interval=interval, auto_adjust=False,
                                    progress=False, repair=False, threads=False, timeout=20)
                return r if (r is not None and not r.empty) else None

            raw = _yf_fetch(yf_ticker)

            # .KS 실패 시 KOSDAQ 소형주 전용 .KQ 접미사로 재시도
            if (raw is None or raw.empty) and yf_ticker.endswith(".KS"):
                kq_ticker = yf_ticker[:-3] + ".KQ"
                raw = _yf_fetch(kq_ticker)
                if raw is not None and not raw.empty:
                    logger.debug(
                        f"[ExecutionSimulator] {ticker} .KS 실패 → .KQ 성공 ({interval}봉)"
                    )

            if raw is None or raw.empty:
                return None
            if isinstance(raw.columns, pd.MultiIndex):
                raw = raw.droplevel(1, axis=1)
            raw.columns = [c.lower() for c in raw.columns]

            # tz-aware → KST tz-naive
            raw.index = pd.to_datetime(raw.index)
            if hasattr(raw.index, "tz") and raw.index.tz is not None:
                raw.index = raw.index.tz_convert("Asia/Seoul").tz_localize(None)

            # KRX 거래 시간 필터 (09:00~15:30)
            try:
                raw = raw.between_time("09:00", "15:30")
            except Exception:
                pass

            if raw.empty:
                return None

            # 필수 컬럼 보정
            for col in ("open", "high", "low", "close", "volume"):
                if col not in raw.columns:
                    raw[col] = raw.get("close", raw.iloc[:, 0])

            return raw[["open", "high", "low", "close", "volume"]]

        except TypeError:
            return None
        except Exception as exc:
            logger.debug(
                f"[ExecutionSimulator] {ticker} {interval}봉 다운로드 실패: {exc}"
            )
            return None

    @staticmethod
    def _compute_atr_slippage_bps(
        bars:             pd.DataFrame,
        base_slippage_bps: float,
    ) -> float:
        """
        ATR 기반 동적 슬리피지 (bps 단위).

        원칙: 변동성이 클수록 호가 스프레드가 넓으므로 슬리피지 가중.

        수학:
            atr     = mean(high - low)  [15개 봉 기준]
            atr_pct = atr / mean(close)  [가격 대비 비율]

        KRX 경험적 임계값:
            atr_pct < 0.5%   → 대형주·우량주 (삼성전자·SK하이닉스) → 10 bps (0.1%)
            atr_pct < 1.5%   → 중형주                              → 50 bps (0.5%)
            atr_pct < 3.0%   → 소형주                              → 100 bps (1.0%)
            atr_pct >= 3.0%  → 소형잡주·급등주                     → 150 bps (1.5%)

        Args:
            bars:              OHLCV DataFrame (TWAP 창과 동일)
            base_slippage_bps: 인스턴스 기본값 (ETF·데이터 없는 경우 fallback)

        Returns:
            슬리피지 bps (float)
        """
        try:
            atr    = float((bars["high"] - bars["low"]).mean())
            avg_px = float(bars["close"].mean())
            if avg_px <= 0:
                return base_slippage_bps
            atr_pct = atr / avg_px

            if atr_pct < 0.005:
                dyn_bps = 10.0    # 대형주 — KOSPI200 편입 수준
            elif atr_pct < 0.015:
                dyn_bps = 50.0    # 중형주
            elif atr_pct < 0.030:
                dyn_bps = 100.0   # 소형주
            else:
                dyn_bps = 150.0   # 소형잡주·급등주

            logger.debug(
                f"[ExecutionSimulator] ATR슬리피지 atr_pct={atr_pct:.3%} "
                f"→ {dyn_bps:.0f} bps"
            )
            return dyn_bps
        except Exception:
            return base_slippage_bps

    @staticmethod
    def _compute_liquidity_impact_bps(
        order_value_krw:      float,
        avg_daily_turnover_krw: float,
        ticker:               str = "",
    ) -> tuple:
        """
        ⑦ 유동성 슬리피지 — 참여율 기반 시장충격 추가 bps 계산.

        참여율(participation_rate) = 주문금액 / 일평균거래대금

        KRX 구간별 충격 모델:
            ≤ 0.5%   : 충격 없음 (TEST_MODE 자본 규모 전형적 케이스)
            0.5~5%   : 선형 0 → 20 bps  (프로덕션 소형주 구간)
            5~20%    : 선형 20 → 80 bps (유동성 부족)
            > 20%    : 100 bps 캡 + 경고 (극도 비유동)

        Returns:
            (impact_bps: float, participation_pct: float)
        """
        import math as _math
        if avg_daily_turnover_krw <= 0 or order_value_krw <= 0:
            return 0.0, 0.0

        participation_rate = order_value_krw / avg_daily_turnover_krw
        participation_pct  = participation_rate * 100.0

        if participation_rate <= _LIQUIDITY_IMPACT_THRESHOLD:
            # 0.5% 이하 — 시장충격 무시
            impact_bps = 0.0
        elif participation_rate <= _LIQUIDITY_IMPACT_MID_CAP:
            # 0.5~5% — 선형 0→20 bps
            t = (participation_rate - _LIQUIDITY_IMPACT_THRESHOLD) / (
                _LIQUIDITY_IMPACT_MID_CAP - _LIQUIDITY_IMPACT_THRESHOLD
            )
            impact_bps = t * 20.0
        elif participation_rate <= _LIQUIDITY_IMPACT_HIGH_CAP:
            # 5~20% — 선형 20→80 bps
            t = (participation_rate - _LIQUIDITY_IMPACT_MID_CAP) / (
                _LIQUIDITY_IMPACT_HIGH_CAP - _LIQUIDITY_IMPACT_MID_CAP
            )
            impact_bps = 20.0 + t * 60.0
        else:
            # >20% — 극도 비유동
            impact_bps = _LIQUIDITY_IMPACT_EXTREME_BPS
            logger.warning(
                f"[ExecutionSimulator] 유동성 경고 {ticker}: "
                f"참여율 {participation_pct:.1f}% (주문 {order_value_krw:,.0f}원 / "
                f"일거래대금 {avg_daily_turnover_krw:,.0f}원) — 슬리피지 {impact_bps:.0f}bps 적용"
            )

        logger.debug(
            f"[ExecutionSimulator] 유동성충격 {ticker}: "
            f"참여율 {participation_pct:.2f}% → +{impact_bps:.1f} bps"
        )
        return impact_bps, participation_pct

    # ── Internal ──────────────────────────────────────────────────────────────

    def _execute_single(
        self,
        candidate:  SizedCandidate,
        portfolios: Dict[str, PortfolioEngine],
        session:    str,
    ) -> FillRecord:
        """Execute one approved candidate with TWAP pricing and volume cap."""
        order_id     = str(uuid.uuid4())[:12].upper()
        ticker       = candidate.ticker
        qty          = candidate.qty
        price        = candidate.price     # spot price (fallback reference)
        original_qty = qty
        company      = candidate.company
        action       = getattr(candidate, "action", "BUY")

        # ── Step 1+2: TWAP window → base execution price ───────────────────
        twap_price     = 0.0
        twap_bars_used = 0
        partial_fill   = False

        # force_spot=True: SL/TP/Trail 장중청산은 시뮬레이션된 가격을 그대로 사용
        force_spot = getattr(candidate, "force_spot", False)

        bars = None if force_spot else self._fetch_twap_window(ticker, action=action)

        # ── ② 합성봉 플래그 — _fetch_backtest_intraday_bars 가 기록한 캐시에서 읽기 ──
        _is_synthetic_intraday: bool = self._backtest_bar_cache.get(
            f"{ticker}__synthetic", False
        )

        # ── [옵션 B] 분봉 없을 때 일봉(OHLCV) 스냅샷으로 대체 ───────────────────
        # 오래된 날짜(분봉 미수집)는 일봉 프록시가 유일한 실데이터 — 목업 아님.
        if (bars is None or bars.empty) and not force_spot:
            from src.config.settings import BACKTEST_DATE as _BD_CHECK
            if _BD_CHECK is not None:
                from src.data.snapshot_store import load_ohlcv
                _daily_df = load_ohlcv(_BD_CHECK.isoformat(), ticker)
                if _daily_df is not None and not _daily_df.empty:
                    bars = _daily_df.tail(1).copy()
                    # 15분 TWAP 거래대금 비교를 위해 일거래량의 약 3.8%(15/390) 수준으로 스케일링
                    if "volume" in bars.columns:
                        bars["volume"] = bars["volume"] * (15.0 / 390.0)
                    _is_synthetic_intraday = True
                    from src.utils.output_dir import DailyOutputDir as _DOD_EX
                    _error_log = _DOD_EX.get("backtest/errors") / f"{_BD_CHECK.isoformat()}_missing_bars.log"
                    _msg = (
                        f"[WARNING] {_BD_CHECK} {ticker} {action} — "
                        f"분봉 없음 → 일봉 프록시(O+H+L+C/4) 적용"
                    )
                    logger.warning(_msg)
                    try:
                        with open(_error_log, "a", encoding="utf-8") as _ef:
                            _ef.write(_msg + "\n")
                    except Exception:
                        pass

        if bars is not None and not bars.empty:
            twap_price, total_15m_value = self._compute_twap(bars)
            twap_bars_used = len(bars)

            # ── Step 3: Volume cap ─────────────────────────────────────────
            qty, partial_fill = self._apply_volume_cap(qty, twap_price, total_15m_value)
            if partial_fill:
                logger.info(
                    f"[ExecutionSimulator] VOLUME CAP: {ticker} "
                    f"qty {original_qty}→{qty} "
                    f"(15m vol value {total_15m_value:,.0f} KRW, "
                    f"cap {total_15m_value * _VOLUME_CAP_PCT:,.0f} KRW)"
                )

            base_price = twap_price
        else:
            # 분봉 + 일봉 모두 없음 — 백테스트: 데이터 오류로 중단, 라이브: 종가 fallback
            from src.config.settings import BACKTEST_DATE as _BD_CHECK
            if _BD_CHECK is not None and not force_spot:
                # ── pykrx on-demand 먼저 시도 — 유니버스 탈락 종목 구제 ──────────
                # 스냅샷 수집 당시 Naver top-N 에서 탈락한 종목(예: 039200)은
                # 분봉·일봉 캐시가 없지만 pykrx 에는 실데이터가 존재할 수 있다.
                # pykrx 성공 시 CRITICAL 로그 없이 조용히 복구 (에러 로그 오탐 방지).
                _pykrx_price: float | None = None
                try:
                    from pykrx import stock as _pykrx_st
                    _date_str_8 = _BD_CHECK.strftime("%Y%m%d")
                    _df_pykrx = _pykrx_st.get_market_ohlcv(_date_str_8, _date_str_8, ticker)
                    if _df_pykrx is not None and not _df_pykrx.empty:
                        _row = _df_pykrx.iloc[0]
                        _o = float(_row.iloc[0])
                        _h = float(_row.iloc[1])
                        _l = float(_row.iloc[2])
                        _c = float(_row.iloc[3])
                        if _c > 0:
                            _pykrx_price = (_o + _h + _l + _c) / 4.0
                except Exception as _pykrx_err:
                    logger.debug(f"[ExecutionSimulator] pykrx on-demand 실패: {_pykrx_err}")

                if _pykrx_price is not None and _pykrx_price > 0:
                    base_price = _pykrx_price
                    logger.warning(
                        f"[ExecutionSimulator] {ticker} {action} — "
                        f"pykrx on-demand 복구 성공 "
                        f"(O+H+L+C)/4={_pykrx_price:,.0f} KRW (유니버스 탈락 종목 구제)"
                    )
                else:
                    # pykrx도 실패 → 진짜 CRITICAL. 에러 로그 기록 후 중단.
                    from src.utils.output_dir import DailyOutputDir as _DOD_CRIT
                    _error_log = _DOD_CRIT.get("backtest/errors") / f"{_BD_CHECK.isoformat()}_missing_bars.log"
                    _msg = (
                        f"[CRITICAL] {_BD_CHECK} {ticker} {action} — "
                        f"분봉·일봉 모두 없음. pykrx 재수집도 실패. "
                        f"재수집: py scripts/collect_backtest_data.py "
                        f"--stages daily_bars ohlcv --force --start {_BD_CHECK} --end {_BD_CHECK}"
                    )
                    logger.error(_msg)
                    try:
                        with open(_error_log, "a", encoding="utf-8") as _ef:
                            _ef.write(_msg + "\n")
                    except Exception:
                        pass
                    # 텔레그램 개별 발송 제거 — _batch_backtest.py에서 배치 완료 시 1회 집계 보고
                    raise BacktestDataError(_msg)
            else:
                # ── 라이브 모드: 시초가 → 종가 순으로 graceful fallback ──────────
                if action == "BUY":
                    from src.data.loaders.krx_loader import get_cached_daily_open as _get_open
                    _daily_open = _get_open(ticker)
                    if _daily_open and _daily_open > 0:
                        base_price = _daily_open
                        logger.debug(
                            f"[ExecutionSimulator] {ticker} BUY — 장중봉 없음, "
                            f"일봉 시초가 {_daily_open:,.0f} KRW fallback"
                        )
                    else:
                        base_price = price
                        logger.debug(
                            f"[ExecutionSimulator] {ticker} BUY — 장중봉·시초가 모두 없음, "
                            "종가 fallback"
                        )
                else:
                    base_price = price
                    logger.debug(
                        f"[ExecutionSimulator] {ticker} SELL — 장중봉 없음, "
                        "종가 fallback"
                    )

        # ── Step 4: Dynamic slippage on TWAP (or spot) ────────────────────
        # ① 거래대금 기반 기준 슬리피지 결정 → ATR 변동성으로 추가 조정
        # ② ⑦ 유동성 슬리피지: 참여율 기반 시장충격을 ① 위에 추가
        _participation_pct = 0.0
        if bars is not None and not bars.empty:
            # 15분봉 거래량 합산 → 하루 거래대금 근사 (390분 / 15분 = 26배)
            _bar_vol = float(bars["volume"].sum()) if "volume" in bars.columns else 0.0
            _approx_daily_vol = _bar_vol * (390.0 / 15.0)
            _base_slippage = _calc_slippage_bps(_approx_daily_vol, base_price)
            effective_slippage_bps = self._compute_atr_slippage_bps(bars, _base_slippage)
            # ⑦ 참여율 시장충격 추가
            _order_value_krw   = float(qty) * base_price
            _avg_daily_turnover = _approx_daily_vol * base_price
            _liquidity_impact, _participation_pct = self._compute_liquidity_impact_bps(
                _order_value_krw, _avg_daily_turnover, ticker
            )
            effective_slippage_bps += _liquidity_impact
        else:
            # 라이브 모드 fallback — 거래대금 정보 없으므로 대형주 기본값 사용
            effective_slippage_bps = self._slippage_bps
        if action == "SELL":
            slipped = base_price * (1.0 - effective_slippage_bps / 10_000.0)
        else:
            slipped = base_price * (1.0 + effective_slippage_bps / 10_000.0)

        # Deterministic noise ±0.02% derived from hash(ticker + order_id)
        noise_seed    = hash(ticker + order_id) % 100
        noise_delta   = (noise_seed - 50) / 50.0 * 0.0002
        slipped_noisy = slipped * (1.0 + noise_delta)

        # ── Step 5: KRX 거래 비용 (수수료 + 증권거래세) ───────────────────
        # 수수료: 매수·매도 양방 0.015%
        # 증권거래세: 매도 전용 0.18% (KOSPI·KOSDAQ 동일, 2023년 이후)
        if action == "SELL":
            filled_price = slipped_noisy * (1.0 - _KRX_SELL_TAX_RATE - _KRX_COMMISSION_RATE)
        else:
            filled_price = slipped_noisy * (1.0 + _KRX_COMMISSION_RATE)

        # [P7-C] Fill sanity check — 이상 체결가 거부 (arXiv:2504.00287)
        # 캐시 날짜 오류(예: 2025→2026 주간봉 폴백)로 TWAP이 전일 종가의 2배 초과 시 주문 거부
        # candidate.price = 신호 생성 시 최근 종가(전일 종가 근사값)
        if action == "BUY" and candidate.price > 0 and filled_price > candidate.price * 2.0:
            logger.warning(
                f"[FillSanity] ORDER_REJECT_SANITY: {candidate.ai_name} {ticker} "
                f"filled={filled_price:,.0f} > ref×2={candidate.price*2:,.0f} "
                f"(ref={candidate.price:,.0f}) — 캐시 날짜 오류 의심, 주문 거부"
            )
            return self._rejected_record(candidate, session, "ORDER_REJECT_SANITY")

        fill_value   = qty * filled_price

        portfolio = portfolios[candidate.ai_name]

        _cname = settings.KR_COMPANY_NAMES.get(ticker, ticker)
        _ctag  = f"{_cname}({ticker})"
        if partial_fill:
            logger.info(
                f"ORDER CREATED: {candidate.ai_name} {action} "
                f"{qty}/{original_qty} shares of {_ctag} @ {price:,.0f} "
                f"[TWAP={twap_price:,.0f}, PARTIAL FILL — volume cap]"
            )
        else:
            logger.info(
                f"ORDER CREATED: {candidate.ai_name} {action} {qty} shares of "
                f"{_ctag} @ {price:,.0f}"
                + (f" [TWAP={twap_price:,.0f}, bars={twap_bars_used}]"
                   if twap_bars_used > 0 else "")
            )

        try:
            if action == "SELL":
                portfolio._apply_sell(
                    ticker=ticker,
                    shares=float(qty),
                    price=filled_price,
                    order_id=order_id,
                    session=session,
                    reason=candidate.reason,
                    dialogue=candidate.dialogue,
                    confidence=candidate.confidence,
                    ai_name=candidate.ai_name,
                )
            else:
                portfolio._apply_buy(
                    ticker=ticker,
                    shares=float(qty),
                    price=filled_price,
                    order_id=order_id,
                    session=session,
                    reason=candidate.reason,
                    dialogue=candidate.dialogue,
                    confidence=candidate.confidence,
                    ai_name=candidate.ai_name,
                )

            logger.info(f"EXECUTION FILLED: Order #{order_id[:8]} complete")

            return FillRecord(
                ai_name=candidate.ai_name,
                ticker=ticker,
                action=action,
                qty=qty,
                requested_price=price,
                filled_price=filled_price,
                fill_value=fill_value,
                slippage_bps=effective_slippage_bps,
                order_id=order_id,
                session=session,
                dialogue=candidate.dialogue,
                reason=candidate.reason,
                company=company,
                success=True,
                reject_reason="",
                twap_price=twap_price,
                twap_bars_used=twap_bars_used,
                partial_fill=partial_fill,
                original_qty=original_qty,
                intraday_synthetic=_is_synthetic_intraday,
                participation_pct=_participation_pct,
            )

        except ValueError as exc:
            reject_msg = str(exc)
            logger.warning(
                f"[ExecutionSimulator] REJECTED: {candidate.ai_name} {action} "
                f"{qty} × {ticker} — {reject_msg}"
            )
            return FillRecord(
                ai_name=candidate.ai_name,
                ticker=ticker,
                action=action,
                qty=qty,
                requested_price=price,
                filled_price=0.0,
                fill_value=0.0,
                slippage_bps=effective_slippage_bps,
                order_id=order_id,
                session=session,
                dialogue=candidate.dialogue,
                reason=candidate.reason,
                company=company,
                success=False,
                reject_reason=reject_msg,
                twap_price=twap_price,
                twap_bars_used=twap_bars_used,
                partial_fill=partial_fill,
                original_qty=original_qty,
                intraday_synthetic=_is_synthetic_intraday,
                participation_pct=_participation_pct,
            )

    def _rejected_record(
        self,
        candidate: SizedCandidate,
        session:   str,
        reason:    str,
    ) -> FillRecord:
        """Build a FillRecord for a pre-filtered rejection (no portfolio write)."""
        return FillRecord(
            ai_name=candidate.ai_name,
            ticker=candidate.ticker,
            action=getattr(candidate, "action", "BUY"),
            qty=candidate.qty,
            requested_price=candidate.price,
            filled_price=0.0,
            fill_value=0.0,
            slippage_bps=self._slippage_bps,
            order_id="REJECTED",
            session=session,
            dialogue=candidate.dialogue,
            reason=candidate.reason,
            company=candidate.company,
            success=False,
            reject_reason=reason,
        )

    def __repr__(self) -> str:
        loader_tag = "with DataLoader" if self._data_loader else "spot-price fallback"
        return f"ExecutionSimulator(slippage_bps={self._slippage_bps}, {loader_tag})"
