"""
주봉 OHLCV 로더.

yfinance interval='1wk' 로 2년치 주봉 데이터를 로드하고
data/snapshots/weekly/{YYYYMMDD}/ 폴더에 parquet 스냅샷 저장.

백테스트 환경: BACKTEST_DATE 기준 전주(완성봉)까지만 슬라이싱 → look-ahead bias 방지.
라이브 환경: 금주 미완성봉 포함, 당일 실행 날짜 기준.

스냅샷 구조:
  data/snapshots/weekly/_shared/{ticker}.parquet  — 종목별 공유 스냅샷 (2y 전체)
  data/snapshots/weekly/{YYYYMMDD}/{ticker}.parquet — 날짜별 스냅샷 (공유에서 복사)

공유 스냅샷(_shared)이 있으면 yfinance 다운로드 없이 즉시 슬라이싱 사용.
날짜별 스냅샷도 공유에서 복사해 저장 → 다음번부터 즉시 반환.

사용법:
    from src.data.weekly_loader import load_weekly_ohlcv
    weekly = load_weekly_ohlcv(['005930', '000660'], '2026-03-04')
    # weekly['005930'] → DataFrame[open, high, low, close, volume]
"""
from __future__ import annotations

import datetime
import json
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional, Set

import pandas as pd

logger = logging.getLogger("TradingEngine")

# 캐시 루트 디렉터리
_SNAPSHOT_ROOT = Path(__file__).parent.parent.parent / "data" / "snapshots" / "weekly"
_SHARED_CACHE  = _SNAPSHOT_ROOT / "_shared"   # 종목별 공유 스냅샷 — 날짜 무관하게 재사용
_WEEKLY_PERIOD = "2y"   # yfinance period 파라미터
_WEEKLY_INTERVAL = "1wk"
_CACHE_EXT = ".parquet"

_BAD_TICKERS_PATH = Path(__file__).parent.parent.parent / "data" / "bad_tickers_cache.json"
_weekly_bad_cache: Optional[Set[str]] = None   # 모듈 레벨 캐시 (lazy load)


def _get_weekly_bad_tickers() -> Set[str]:
    """bad_tickers_cache.json에서 permanent 실패 종목 로드 (모듈당 1회)."""
    global _weekly_bad_cache
    if _weekly_bad_cache is None:
        try:
            data = json.loads(_BAD_TICKERS_PATH.read_text(encoding="utf-8"))
            _weekly_bad_cache = {
                k for k, v in data.items()
                if not v.get("transient", True)
            }
        except Exception:
            _weekly_bad_cache = set()
    return _weekly_bad_cache


def _mark_weekly_bad(ticker: str) -> None:
    """yfinance 주봉 다운로드 실패 종목을 bad_tickers_cache.json에 permanent 등록."""
    global _weekly_bad_cache
    import time
    ks_key = f"{ticker}.KS"
    try:
        try:
            existing = json.loads(_BAD_TICKERS_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
        if ks_key not in existing:
            existing[ks_key] = {"ts": time.time(), "reason": "weekly_empty (NO_KRX_WEEKLY)", "transient": False}
            _BAD_TICKERS_PATH.write_text(json.dumps(existing, ensure_ascii=False), encoding="utf-8")
            if _weekly_bad_cache is not None:
                _weekly_bad_cache.add(ks_key)
            logger.debug(f"[WeeklyLoader] {ticker} → bad_tickers permanent 등록 (주봉 없음)")
    except Exception as e:
        logger.debug(f"[WeeklyLoader] bad_tickers 등록 실패 {ticker}: {e}")


def load_weekly_ohlcv(
    tickers: List[str],
    ref_date_str: str,
    force_refresh: bool = False,
) -> Dict[str, pd.DataFrame]:
    """주봉 OHLCV 로드.

    Args:
        tickers:       KRX 6자리 코드 리스트 (e.g. ['005930', '000660'])
        ref_date_str:  기준 날짜 'YYYY-MM-DD' (BACKTEST_DATE 또는 오늘)
        force_refresh: True이면 캐시 무시 후 재다운로드

    Returns:
        {ticker: DataFrame[open, high, low, close, volume]} — 주봉, 전주까지
        실패 종목은 결과 dict에서 제외.
    """
    try:
        ref_date = datetime.date.fromisoformat(ref_date_str)
    except Exception:
        ref_date = datetime.date.today()

    # 당주 시작(월요일) — 이 날짜 이전 봉만 완성봉
    days_since_monday = ref_date.weekday()  # Mon=0, Sun=6
    week_start = ref_date - datetime.timedelta(days=days_since_monday)
    cutoff = pd.Timestamp(week_start) - pd.Timedelta(days=1)  # 전주 금요일 이전

    cache_dir = _SNAPSHOT_ROOT / ref_date.strftime("%Y%m%d")
    cache_dir.mkdir(parents=True, exist_ok=True)
    _SHARED_CACHE.mkdir(parents=True, exist_ok=True)

    result: Dict[str, pd.DataFrame] = {}

    for ticker in tickers:
        df = _load_one(ticker, cache_dir, cutoff, force_refresh)
        if df is not None and not df.empty:
            result[ticker] = df

    loaded = len(result)
    logger.info(
        f"[WeeklyLoader] {ref_date_str} 기준 주봉 로드 완료 — "
        f"{loaded}/{len(tickers)}종목 (≤{cutoff.date()})"
    )
    return result


def _load_one(
    ticker: str,
    cache_dir: Path,
    cutoff: pd.Timestamp,
    force_refresh: bool,
) -> Optional[pd.DataFrame]:
    """단일 종목 주봉 로드.

    우선순위:
      1. 날짜별 캐시 ({YYYYMMDD}/{ticker}.parquet) — 히트 시 즉시 슬라이싱 반환
      2. 공유 캐시 (_shared/{ticker}.parquet) — 히트 시 날짜별 캐시에 복사 후 반환
      3. yfinance 다운로드 — 공유+날짜별 캐시 모두 저장 후 반환
    """
    cache_file  = cache_dir      / f"{ticker}{_CACHE_EXT}"
    shared_file = _SHARED_CACHE  / f"{ticker}{_CACHE_EXT}"

    # ── 1. 날짜별 캐시 히트 ────────────────────────────────────────────────
    if not force_refresh and cache_file.exists():
        try:
            return _slice(pd.read_parquet(cache_file), cutoff)
        except Exception:
            pass  # 손상 → 다음 단계

    # ── 2. 공유 캐시 히트 → 날짜별 캐시로 복사 후 슬라이싱 반환 ──────────
    if not force_refresh and shared_file.exists():
        try:
            df = pd.read_parquet(shared_file)
            if df is not None and not df.empty:
                try:
                    df.to_parquet(cache_file)   # 날짜별 캐시에도 저장
                except Exception:
                    pass
                return _slice(df, cutoff)
        except Exception:
            pass  # 공유 캐시 손상 → 재다운로드

    # ── 3. yfinance 다운로드 → 공유 + 날짜별 캐시 모두 저장 ───────────────
    # 알려진 permanent 실패 종목 스킵 (network round-trip 낭비 방지)
    if not force_refresh and f"{ticker}.KS" in _get_weekly_bad_tickers():
        return None

    df = _fetch_yfinance(ticker)
    if df is None or df.empty:
        _mark_weekly_bad(ticker)   # 실패 종목 → permanent bad 등록 (다음 실행 즉시 스킵)
        return None

    try:
        df.to_parquet(shared_file)   # 공유 캐시 저장 (다른 날짜에서 재사용)
    except Exception as e:
        logger.debug(f"[WeeklyLoader] 공유 캐시 저장 실패 {ticker}: {e}")
    try:
        df.to_parquet(cache_file)    # 날짜별 캐시 저장
    except Exception as e:
        logger.debug(f"[WeeklyLoader] 날짜별 캐시 저장 실패 {ticker}: {e}")

    return _slice(df, cutoff)


def _fetch_yfinance(ticker: str, start: Optional[str] = None) -> Optional[pd.DataFrame]:
    """yfinance 주봉 다운로드.

    Args:
        start: 'YYYY-MM-DD' 시작일 지정 시 해당일부터 오늘까지 다운로드.
               None이면 period="2y" (최근 2년).
    """
    try:
        import yfinance as yf
        ks_ticker = f"{ticker}.KS"
        if start:
            raw = yf.download(
                ks_ticker,
                start=start,
                interval=_WEEKLY_INTERVAL,
                auto_adjust=True,
                progress=False,
                timeout=30,
            )
        else:
            raw = yf.download(
                ks_ticker,
                period=_WEEKLY_PERIOD,
                interval=_WEEKLY_INTERVAL,
                auto_adjust=True,
                progress=False,
                timeout=15,
            )
        if raw is None or raw.empty:
            return None
        # yfinance 최신 버전: 단일 티커도 MultiIndex 반환 → 첫 번째 레벨만 추출
        if isinstance(raw.columns, pd.MultiIndex):
            raw = raw.xs(ks_ticker, axis=1, level=1, drop_level=True)
        # 컬럼 정규화
        raw.columns = [c.lower() for c in raw.columns]
        if "adj close" in raw.columns:
            raw.rename(columns={"adj close": "close"}, inplace=True)
        needed = ["open", "high", "low", "close", "volume"]
        for col in needed:
            if col not in raw.columns:
                raw[col] = float("nan")
        return raw[needed].dropna(subset=["close"])
    except Exception as e:
        logger.debug(f"[WeeklyLoader] yfinance 실패 {ticker}: {e}")
        return None


def _slice(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """cutoff 이전 봉만 반환 (look-ahead bias 방지)."""
    try:
        idx = pd.DatetimeIndex(df.index)
        # tz 제거 후 비교
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        if cutoff.tz is not None:
            cutoff = cutoff.tz_localize(None)
        mask = idx <= cutoff   # numpy bool array (DatetimeIndex 비교 결과)
        return df.loc[mask]    # mask가 numpy array이므로 .values 없이 직접 사용
    except Exception:
        return pd.DataFrame()  # 예외 시 빈 DataFrame (원본 반환은 look-ahead 위험)
