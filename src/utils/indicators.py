"""
공유 기술 지표 헬퍼 모듈.

모든 전략이 동일 로직으로 지표를 계산하도록 단일 소스 제공.
순수 pandas — 추가 의존성 없음.

사용법:
    from src.utils.indicators import compute_all, rsi, cci
    cache = compute_all(market_data[ticker])
    rsi_val = cache["rsi14"]
"""
from __future__ import annotations

import math
from typing import Optional

import pandas as pd


# ---------------------------------------------------------------------------
# 개별 지표 함수
# ---------------------------------------------------------------------------

def rsi(series: pd.Series, period: int = 14) -> float:
    """Wilder's RSI.

    Args:
        series: 종가 시계열 (최신값이 마지막).
        period: 기간 (기본 14).

    Returns:
        RSI 값 [0, 100]. 데이터 부족 시 50.0 반환.
    """
    try:
        s = series.dropna().astype(float)
        if len(s) < period + 1:
            return 50.0
        delta = s.diff().iloc[1:]
        gain  = delta.clip(lower=0)
        loss  = (-delta).clip(lower=0)
        avg_gain = gain.iloc[:period].mean()
        avg_loss = loss.iloc[:period].mean()
        for i in range(period, len(delta)):
            avg_gain = (avg_gain * (period - 1) + gain.iloc[i]) / period
            avg_loss = (avg_loss * (period - 1) + loss.iloc[i]) / period
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return float(100.0 - 100.0 / (1.0 + rs))
    except Exception:
        return 50.0


def cci(high: pd.Series, low: pd.Series, close: pd.Series,
        period: int = 14) -> float:
    """Commodity Channel Index (Lambert, 1980).

    CCI = (TP - SMA_TP) / (0.015 × MAD_TP)
    where TP (Typical Price) = (High + Low + Close) / 3

    Returns:
        CCI 값. 극단: |CCI| > 100. 데이터 부족 시 0.0 반환.
    """
    try:
        tp     = ((high + low + close) / 3.0).astype(float)
        if len(tp) < period:
            return 0.0
        sma_tp = tp.rolling(period).mean()
        mad_tp = tp.rolling(period).apply(
            lambda x: (x - x.mean()).abs().mean(), raw=True
        )
        last_tp  = float(tp.iloc[-1])
        last_sma = float(sma_tp.iloc[-1])
        last_mad = float(mad_tp.iloc[-1])
        if last_mad == 0 or math.isnan(last_mad):
            return 0.0
        return float((last_tp - last_sma) / (0.015 * last_mad))
    except Exception:
        return 0.0


def atr_pct(df: pd.DataFrame, period: int = 14) -> float:
    """ATR% (close 대비 비율).

    Returns:
        ATR / close (예: 0.02 = 2%). 데이터 부족/오류 시 0.02 반환.
    """
    try:
        if df is None or df.empty or len(df) < period + 1:
            return 0.02
        if not all(c in df.columns for c in ("high", "low", "close")):
            return 0.02
        h      = df["high"].astype(float)
        l      = df["low"].astype(float)
        c      = df["close"].astype(float)
        prev_c = c.shift(1)
        tr     = pd.concat(
            [h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1
        ).max(axis=1)
        atr_val   = tr.rolling(period).mean().iloc[-1]
        last_close = c.iloc[-1]
        if last_close > 0 and pd.notna(atr_val):
            return float(atr_val / last_close)
    except Exception:
        pass
    return 0.02


def bollinger_pct(close: pd.Series, period: int = 20) -> float:
    """Bollinger Band %B.

    %B = (close - lower) / (upper - lower)
    0 = 하단 터치, 1 = 상단 터치, 0.5 = 중간선.

    Returns:
        %B [0, 1] 클립. 데이터 부족 시 0.5 반환.
    """
    try:
        c = close.dropna().astype(float)
        if len(c) < period:
            return 0.5
        sma   = c.rolling(period).mean()
        std   = c.rolling(period).std()
        upper = sma + 2 * std
        lower = sma - 2 * std
        last_c     = float(c.iloc[-1])
        last_upper = float(upper.iloc[-1])
        last_lower = float(lower.iloc[-1])
        band_width = last_upper - last_lower
        if band_width <= 0:
            return 0.5
        return float(max(0.0, min(1.0, (last_c - last_lower) / band_width)))
    except Exception:
        return 0.5


def macd_hist(close: pd.Series,
              fast: int = 12, slow: int = 26, signal: int = 9) -> float:
    """MACD Histogram (close 단위).

    histogram = MACD - Signal
    양수 = 상승 모멘텀, 음수 = 하락 모멘텀.

    Returns:
        MACD histogram (KRW 단위). 데이터 부족 시 0.0 반환.
    """
    try:
        c = close.dropna().astype(float)
        if len(c) < slow + signal:
            return 0.0
        ema_fast   = c.ewm(span=fast,   adjust=False).mean()
        ema_slow   = c.ewm(span=slow,   adjust=False).mean()
        macd_line  = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        return float(macd_line.iloc[-1] - signal_line.iloc[-1])
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# 통합 캐시 계산
# ---------------------------------------------------------------------------

def compute_all(df: pd.DataFrame) -> dict:
    """한 번에 모든 지표를 계산해 dict 반환.

    전략에서 global_ctx.indicator_cache[ticker] 로 읽음.

    Args:
        df: market_data[ticker] DataFrame
            필수 컬럼: close (또는 price), high, low

    Returns:
        {
            "rsi14":       float,   # [0, 100]
            "cci14":       float,   # ±200 이상 극단
            "atr_pct":     float,   # ATR / close (0.01~0.08)
            "bb_pct":      float,   # Bollinger %B [0, 1]
            "macd_hist":   float,   # MACD histogram (KRW)
            "ma20_dist_pct": float, # (close - MA20) / MA20 × 100
        }
    """
    if df is None or df.empty:
        return _empty_cache()

    # close 컬럼 통일 (price alias 지원)
    d = df.copy()
    if "close" not in d.columns and "price" in d.columns:
        d["close"] = d["price"]
    if "close" not in d.columns:
        return _empty_cache()

    close = d["close"].astype(float)
    high  = d["high"].astype(float)  if "high" in d.columns else close
    low   = d["low"].astype(float)   if "low"  in d.columns else close

    # MA20 거리
    ma20_dist = 0.0
    try:
        if len(close) >= 20:
            ma20      = float(close.rolling(20).mean().iloc[-1])
            last_c    = float(close.iloc[-1])
            if ma20 > 0:
                ma20_dist = (last_c - ma20) / ma20 * 100.0
    except Exception:
        pass

    # 거래량 배수 (오늘 거래량 / 직전 10봉 평균)
    vol_ratio = 1.0
    try:
        if "volume" in d.columns:
            vol = d["volume"].astype(float)
            if len(vol) >= 11:
                avg10 = float(vol.iloc[-11:-1].mean())  # 직전 10봉 평균
                today_vol = float(vol.iloc[-1])
                if avg10 > 0:
                    vol_ratio = round(today_vol / avg10, 3)
    except Exception:
        pass

    return {
        "rsi14":         rsi(close, 14),
        "cci14":         cci(high, low, close, 14),
        "atr_pct":       atr_pct(d, 14),
        "bb_pct":        bollinger_pct(close, 20),
        "macd_hist":     macd_hist(close),
        "ma20_dist_pct": round(ma20_dist, 2),
        "vol_ratio":     vol_ratio,
    }


def compute_rs_score(
    close: pd.Series,
    market_close: pd.Series,
    window: int = 20,
    threshold_pp: float = 5.0,
) -> float:
    """Relative Strength score vs market index.

    Returns 1.0 if ticker's `window`-day return exceeds market's by `threshold_pp`
    percentage points, else 0.0. Binary to avoid boundary oscillation.

    Args:
        close:        Ticker closing prices (latest last).
        market_close: Market index closing prices (e.g. ^KS11).
        window:       Lookback in trading days (default 20).
        threshold_pp: Outperformance threshold in pp (default 5.0).

    Returns:
        1.0 (RS leader) or 0.0.
    """
    try:
        c = close.dropna().astype(float)
        m = market_close.dropna().astype(float)
        if len(c) < window + 1 or len(m) < window + 1:
            return 0.0
        ticker_ret = (float(c.iloc[-1]) / float(c.iloc[-window - 1]) - 1.0) * 100.0
        market_ret = (float(m.iloc[-1]) / float(m.iloc[-window - 1]) - 1.0) * 100.0
        return 1.0 if ticker_ret > market_ret + threshold_pp else 0.0
    except Exception:
        return 0.0


def bb_lower_signal(close: pd.Series, period: int = 20, std_mult: float = 2.0) -> float:
    """Bollinger Band lower-touch signal [0, 1].

    0.0 when close = MA (top of range).
    1.0 when close <= BB_lower (2σ below MA — extreme oversold).

    Returns:
        clip((MA - close) / (std_mult × std), 0, 1). Data-insufficient → 0.0.
    """
    try:
        c = close.dropna().astype(float)
        if len(c) < period:
            return 0.0
        ma  = float(c.rolling(period).mean().iloc[-1])
        std = float(c.rolling(period).std().iloc[-1])
        if std < 1e-6 or ma <= 0:
            return 0.0
        return float(max(0.0, min(1.0, (ma - float(c.iloc[-1])) / (std_mult * std))))
    except Exception:
        return 0.0


def _empty_cache() -> dict:
    return {
        "rsi14": 50.0, "cci14": 0.0, "atr_pct": 0.02,
        "bb_pct": 0.5, "macd_hist": 0.0, "ma20_dist_pct": 0.0,
        "vol_ratio": 1.0,
    }
