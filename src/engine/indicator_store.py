"""
indicator_store — BarSimulator 봉 루프 전 1회 지표 사전계산.

분봉 기반 시리즈 (per-bar 배열):
    vol_ratio_5  — vol / 5봉 이동평균 (HunterAI 조기필터 기준)
    vwap         — 누적 VWAP (intraday 기준가)

일봉 기반 스칼라 (당일 고정):
    rsi14_daily  — RSI-14
    ma20_daily   — 20일 이동평균
    ma60_daily   — 60일 이동평균
    atr_pct      — ATR%
    bb_pct       — Bollinger %B
    macd_hist_d  — MACD 히스토그램 (일봉)

사용법:
    store = precompute(tickers, bars_by_ticker, daily_ohlcv)
    vol_r = store.vol_ratio_5["005930"][bar_idx]  # O(1)
    vwap_v = store.vwap["005930"][bar_idx]         # O(1)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd

from src.utils.indicators import (
    atr_pct      as _atr_pct,
    bollinger_pct as _bb_pct,
    macd_hist     as _macd_hist,
    rsi           as _rsi,
)


@dataclass
class IndicatorStore:
    """루프 전 1회 계산된 지표 저장소 — 모든 접근은 O(1) 인덱싱."""

    # 일봉 기반 스칼라 (당일 고정)
    rsi14_daily: Dict[str, float]
    ma20_daily:  Dict[str, float]
    ma60_daily:  Dict[str, float]
    atr_pct:     Dict[str, float]
    bb_pct:      Dict[str, float]
    macd_hist_d: Dict[str, float]

    # 분봉 기반 시리즈 — shape: (n_bars,)
    vol_ratio_5: Dict[str, np.ndarray]   # vol / 5봉 이동평균
    vwap:        Dict[str, np.ndarray]   # 누적 VWAP


def precompute(
    tickers: List[str],
    bars_by_ticker: Dict[str, pd.DataFrame],
    daily_ohlcv: Dict[str, pd.DataFrame],
) -> IndicatorStore:
    """루프 전 1회 호출 — 일봉 + 분봉 지표 벡터화 계산.

    Args:
        tickers        : 계산 대상 티커 목록
        bars_by_ticker : 티커별 1분봉 DataFrame
                         (index: Timestamp, cols: open/high/low/close/volume)
        daily_ohlcv    : 티커별 일봉 DataFrame (최소 20-60일치 권장)

    Returns:
        IndicatorStore — 전 필드 채워진 인스턴스
    """
    rsi14:  Dict[str, float]      = {}
    ma20:   Dict[str, float]      = {}
    ma60:   Dict[str, float]      = {}
    atr:    Dict[str, float]      = {}
    bb:     Dict[str, float]      = {}
    macd:   Dict[str, float]      = {}
    vol5:   Dict[str, np.ndarray] = {}
    vwap_d: Dict[str, np.ndarray] = {}

    _default_vol_arr = np.ones(360, dtype=float)
    _default_vwap    = np.zeros(360, dtype=float)

    for ticker in tickers:
        # ── 분봉 시리즈 (벡터화 — Python 루프 없음) ────────────────────────────
        df_1m = bars_by_ticker.get(ticker)
        if (
            df_1m is not None
            and not df_1m.empty
            and "volume" in df_1m.columns
            and "high"   in df_1m.columns
        ):
            vol_arr = df_1m["volume"].values.astype(float)
            vol_ma5 = (
                pd.Series(vol_arr).rolling(5, min_periods=1).mean().values
            )
            vol5[ticker] = vol_arr / np.maximum(vol_ma5, 1.0)

            hi  = df_1m["high"].values.astype(float)
            lo  = df_1m["low"].values.astype(float)
            cl  = df_1m["close"].values.astype(float)
            cv  = vol_arr
            tp  = (hi + lo + cl) / 3.0

            cum_tv   = np.cumsum(tp * cv)
            cum_vol  = np.cumsum(cv)
            vwap_d[ticker] = cum_tv / np.maximum(cum_vol, 1.0)
        else:
            vol5[ticker]   = _default_vol_arr
            vwap_d[ticker] = _default_vwap

        # ── 일봉 스칼라 ─────────────────────────────────────────────────────────
        df_d = daily_ohlcv.get(ticker)
        if df_d is None or df_d.empty or len(df_d) < 5:
            rsi14[ticker] = 50.0
            ma20[ticker]  = 0.0
            ma60[ticker]  = 0.0
            atr[ticker]   = 0.02
            bb[ticker]    = 0.5
            macd[ticker]  = 0.0
            continue

        close         = df_d["close"].astype(float)
        rsi14[ticker] = _rsi(close, 14)
        ma20[ticker]  = float(close.rolling(20, min_periods=1).mean().iloc[-1])
        ma60[ticker]  = float(close.rolling(60, min_periods=1).mean().iloc[-1])
        atr[ticker]   = _atr_pct(df_d, 14)
        bb[ticker]    = _bb_pct(close, 20)
        macd[ticker]  = _macd_hist(close, 12, 26, 9)

    return IndicatorStore(
        rsi14_daily=rsi14,
        ma20_daily=ma20,
        ma60_daily=ma60,
        atr_pct=atr,
        bb_pct=bb,
        macd_hist_d=macd,
        vol_ratio_5=vol5,
        vwap=vwap_d,
    )
