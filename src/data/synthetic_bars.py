"""
synthetic_bars.py — 저해상도 OHLCV 바에서 1분봉 합성.

목적:
  백테스트 날짜가 7일 초과일 때 yfinance 1m 바를 받을 수 없다.
  이 모듈은 5m / 30m / daily OHLCV 데이터를 Deterministic Brownian-Bridge
  알고리즘으로 1분봉으로 분해해 TWAP·TP/SL 검출 정확도를 보전한다.

핵심 보장:
  - Deterministic: ticker + bar_timestamp 기반 seed → 동일 입력 → 동일 결과 (재현 가능)
  - High/Low 제약: 합성 path 가 부모 바의 H 초과·L 미달 불가
  - 볼륨 보존: 부모 바 volume 합계 = 합성 1m 바 volume 합계
  - KRX 시장 시간 반영: 09:00~15:30 KST 범위 내 바만 생성

알고리즘 (Brownian-Bridge Disaggregation):
  1. price path: open→close를 Brownian Bridge로 보간
     - np.random.default_rng(seed) 로 표준정규 샘플 생성
     - Brownian Bridge: B(t) = start + (end-start)·t/T + σ·sqrt(t(T-t)/T)·Z(t)
     - σ = (high-low)/4  (±2σ 범위 ≈ high-low 근사)
  2. H/L 배치: 합성 경로 max/min 지점을 실제 H/L 위치로 스케일
  3. volume: KRX U자형 프로파일로 분배 (09:00·14:30 heavy)
  4. 각 1m 바의 open/high/low/close: 경로 슬라이스 first/max/min/last
"""
from __future__ import annotations

import hashlib
import math
from typing import Optional

import numpy as np
import pandas as pd


# ── KRX 거래 시간 (KST) ───────────────────────────────────────────────────────
_KRX_OPEN_H  = 9
_KRX_OPEN_M  = 0
_KRX_CLOSE_H = 15
_KRX_CLOSE_M = 30
_KRX_TOTAL_MINUTES = (_KRX_CLOSE_H * 60 + _KRX_CLOSE_M) - (_KRX_OPEN_H * 60 + _KRX_OPEN_M)  # 390

# ── U자형 인트라데이 볼륨 프로파일 (390분) ──────────────────────────────────────
# 실제 KRX 거래량 패턴: 장 초반(09:00-09:30)·장 마감(14:30-15:30) 집중
def _build_volume_profile(n: int) -> np.ndarray:
    """n개 1m 바에 대한 U자형 볼륨 가중치 (합계=1)."""
    t = np.linspace(0.0, 1.0, n)
    # 양 끝이 높고 가운데가 낮은 U 형: 1 + 2·(t-0.5)²·4
    weights = 1.0 + 4.0 * (t - 0.5) ** 2
    weights /= weights.sum()
    return weights


def _make_seed(ticker: str, ts: object) -> int:
    """ticker + bar timestamp → deterministic uint32 seed."""
    raw = f"{ticker}|{ts}".encode()
    digest = hashlib.md5(raw).digest()  # 16 bytes
    return int.from_bytes(digest[:4], "little") & 0xFFFFFFFF


def _brownian_bridge_path(
    start: float,
    end: float,
    high: float,
    low: float,
    n: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """
    start→end 로 가는 Brownian Bridge n-점 경로.
    high/low 범위를 초과하지 않도록 clip 후 선형 스케일 복원.

    Returns: shape (n,) float array, path[0]≈start, path[-1]≈end
    """
    if n <= 1:
        return np.array([start])
    if n == 2:
        return np.array([start, end])

    t = np.arange(n, dtype=float)
    T = float(n - 1)

    # 변동폭 (H-L)/4 → ±2σ ≈ H-L
    sigma = max((high - low) / 4.0, abs(end - start) * 0.01, 1.0)

    # 표준 BM 샘플 → Bridge
    dW = rng.standard_normal(n)
    dW[0] = 0.0
    W = np.cumsum(dW)
    bridge = start + (end - start) * t / T + sigma * (W - t / T * W[-1])

    # H/L clip
    bridge = np.clip(bridge, low, high)

    # 시작·끝 고정
    bridge[0]  = start
    bridge[-1] = end

    return bridge


def _disaggregate_one_bar(
    o: float, h: float, l: float, c: float, vol: float,
    ts: pd.Timestamp,
    ticker: str,
    n: int,
) -> pd.DataFrame:
    """
    단일 부모 바(OHLCV) → n개 1m 합성 바 DataFrame.

    index: ts, ts+1min, ..., ts+(n-1)min  (tz=Asia/Seoul)
    columns: open, high, low, close, volume
    """
    seed = _make_seed(ticker, ts)
    rng  = np.random.default_rng(seed)

    # ── 가격 경로 ──────────────────────────────────────────────────────────────
    path = _brownian_bridge_path(o, c, h, l, n, rng)

    # ── 각 1m 바 OHLCV 구성 ───────────────────────────────────────────────────
    opens  = path.copy()
    closes = np.roll(path, -1)
    closes[-1] = c  # 마지막 바 close = 부모 close

    highs = np.maximum(opens, closes)
    lows  = np.minimum(opens, closes)

    # 부모 H/L을 반드시 한 바에 배정 (look-alike 개선)
    h_idx = rng.integers(0, max(1, n // 3))           # 전반부에 고가
    l_idx = rng.integers(n // 3, max(n // 3 + 1, n))  # 중·후반부에 저가
    highs[h_idx] = h
    lows[l_idx]  = l

    # ── 볼륨 분배 ──────────────────────────────────────────────────────────────
    vol_weights = _build_volume_profile(n)
    volumes = (vol_weights * vol).round(0)
    # 반올림 오차 보정 (합계 = 원본 vol)
    diff = vol - volumes.sum()
    if diff != 0:
        volumes[n // 2] += diff

    # ── index (KST) ───────────────────────────────────────────────────────────
    kst = "Asia/Seoul"
    if ts.tzinfo is None:
        ts = ts.tz_localize(kst)
    else:
        ts = ts.tz_convert(kst)
    idx = pd.date_range(ts, periods=n, freq="1min", tz=kst)

    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes},
        index=idx,
    )


def disaggregate_to_1m(
    df: pd.DataFrame,
    ticker: str,
    seed_base: int = 42,
    target_date: Optional[str] = None,
) -> pd.DataFrame:
    """
    부모 바 DataFrame(5m/30m/daily) → 1m 합성 바 DataFrame.

    Parameters
    ----------
    df          : OHLCV DataFrame. 필수 컬럼: open/high/low/close/volume
                  (price/close 혼용 대응: 'price' 있으면 close로 사용)
                  index: DatetimeIndex (tz-aware 권장, naive면 KST 가정)
    ticker      : KRX 6자리 코드 (seed 결정에 사용)
    seed_base   : 추가 seed offset (기본 42)
    target_date : "YYYY-MM-DD" — 지정 시 해당 날짜 바만 필터링

    Returns
    -------
    pd.DataFrame  columns: open, high, low, close, volume
                  index: DatetimeIndex (Asia/Seoul, 1min freq)
                  KRX 시장 시간 (09:00~15:30) 바만 포함
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    # ── 컬럼 정규화 ───────────────────────────────────────────────────────────
    df = df.copy()
    if "close" not in df.columns and "price" in df.columns:
        df["close"] = df["price"]
    if "open" not in df.columns:
        df["open"] = df["close"]  # open 없으면 close로 대체
    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            df[col] = df["close"] if col != "volume" else 0.0

    # ── index tz 처리 ─────────────────────────────────────────────────────────
    kst = "Asia/Seoul"
    if df.index.tz is None:
        df.index = df.index.tz_localize(kst)
    else:
        df.index = df.index.tz_convert(kst)

    # ── 날짜 필터 ─────────────────────────────────────────────────────────────
    if target_date:
        mask = df.index.date == pd.Timestamp(target_date).date()
        df = df.loc[mask]
    if df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    # ── 부모 바 해상도 감지 ───────────────────────────────────────────────────
    if len(df) >= 2:
        delta = (df.index[1] - df.index[0]).total_seconds() / 60
    else:
        delta = 1440  # daily

    n_per_bar = max(1, int(round(delta)))  # 5m→5, 30m→30, daily→390(KRX)

    if n_per_bar == 1:
        # 이미 1m 바 → 그대로 반환
        return df[["open", "high", "low", "close", "volume"]]

    # ── 분해 ──────────────────────────────────────────────────────────────────
    pieces: list[pd.DataFrame] = []
    for ts, row in df.iterrows():
        o = float(row["open"])
        h = float(row["high"])
        l = float(row["low"])
        c = float(row["close"])
        v = float(row["volume"])

        # 가격 일관성 보정
        h = max(h, o, c)
        l = min(l, o, c)
        if h <= l:
            h = max(h, l + 1.0)

        # daily 바: KRX 시장 시간만 (390바)
        n = n_per_bar if n_per_bar < 1440 else _KRX_TOTAL_MINUTES

        # daily의 경우 ts를 09:00으로 조정
        if n_per_bar >= 1440:
            ts = ts.replace(hour=_KRX_OPEN_H, minute=_KRX_OPEN_M, second=0, microsecond=0)

        piece = _disaggregate_one_bar(o, h, l, c, v, ts, ticker + str(seed_base), n)
        pieces.append(piece)

    if not pieces:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    result = pd.concat(pieces).sort_index()

    # ── KRX 시장 시간 필터링 (09:00~15:30 KST) ───────────────────────────────
    hours = result.index.hour + result.index.minute / 60.0
    mask  = (hours >= _KRX_OPEN_H + _KRX_OPEN_M / 60.0) & \
            (hours < _KRX_CLOSE_H + _KRX_CLOSE_M / 60.0)
    result = result.loc[mask]

    return result[["open", "high", "low", "close", "volume"]]


def get_synthetic_1m(
    ticker: str,
    target_date: str,
    daily_ohlcv: pd.DataFrame,
    coarser_intraday: Optional[pd.DataFrame] = None,
    source_label: str = "daily",
) -> pd.DataFrame:
    """
    편의 함수: execution_simulator / pipeline 에서 직접 호출.

    coarser_intraday 가 있으면 그것 우선 (5m/30m), 없으면 daily_ohlcv 사용.
    로그: "[synthetic_bars] {ticker} {source_label}→1m 합성 {N}바 생성"

    Returns: 1m 합성 바 DataFrame (빈 DataFrame 가능)
    """
    from src.utils.logger import logger

    src_df    = coarser_intraday if (coarser_intraday is not None and not coarser_intraday.empty) \
                else daily_ohlcv
    label     = source_label if (coarser_intraday is not None and not coarser_intraday.empty) \
                else "daily"

    result = disaggregate_to_1m(src_df, ticker, target_date=target_date)
    if not result.empty:
        logger.debug(
            f"[synthetic_bars] {ticker} {label}→1m 합성 {len(result)}바 생성"
        )
    else:
        logger.warning(
            f"[synthetic_bars] {ticker} {label}→1m 합성 실패 (빈 결과)"
        )
    return result
