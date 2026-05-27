"""
Macro environmental signals loader for EmotionalAI Priority #1.

Fetches VIX, USDKRW, US10Y, NVDA overnight return.
Pattern: snapshot store first -> yfinance fallback -> None on failure.
Does NOT raise -- returns None for any individual signal that fails.
"""
from __future__ import annotations
import logging
from typing import Optional, Dict
from datetime import date, timedelta

logger = logging.getLogger(__name__)


def _fetch_close_and_delta(ticker: str, target_date: str) -> tuple[Optional[float], Optional[float]]:
    """Fetch close on target_date and delta vs prior trading day. Returns (close, delta) or (None, None)."""
    try:
        import yfinance as yf
        end = date.fromisoformat(target_date) + timedelta(days=2)
        start = date.fromisoformat(target_date) - timedelta(days=10)
        df = yf.Ticker(ticker).history(start=start.isoformat(), end=end.isoformat(), auto_adjust=False)
        if df is None or df.empty or len(df) < 2:
            return None, None
        # last row on or before target_date
        df.index = df.index.tz_localize(None) if df.index.tz is not None else df.index
        target_ts = date.fromisoformat(target_date)
        df = df[df.index.date <= target_ts]
        if len(df) < 2:
            return None, None
        close = float(df["Close"].iloc[-1])
        prev = float(df["Close"].iloc[-2])
        return close, (close - prev)
    except Exception as e:
        logger.debug(f"[macro_env] fetch {ticker} failed: {e}")
        return None, None


def load_macro_env(target_date: str) -> Dict[str, Optional[float]]:
    """
    Returns dict with keys:
        vix_level, vix_delta_1d,
        usdkrw_level, usdkrw_delta_1d,
        us10y_level, us10y_delta_bp,
        nvda_overnight_ret
    Any individual value can be None if fetch failed.
    """
    out: Dict[str, Optional[float]] = {
        "vix_level": None, "vix_delta_1d": None,
        "usdkrw_level": None, "usdkrw_delta_1d": None,
        "us10y_level": None, "us10y_delta_bp": None,
        "nvda_overnight_ret": None,
        "usdjpy_delta_1d_pct": None,
    }

    vix_c, vix_d = _fetch_close_and_delta("^VIX", target_date)
    out["vix_level"], out["vix_delta_1d"] = vix_c, vix_d

    krw_c, krw_d = _fetch_close_and_delta("KRW=X", target_date)
    out["usdkrw_level"], out["usdkrw_delta_1d"] = krw_c, krw_d

    tnx_c, tnx_d = _fetch_close_and_delta("^TNX", target_date)
    out["us10y_level"] = tnx_c
    out["us10y_delta_bp"] = (tnx_d * 100.0) if tnx_d is not None else None

    nvda_c, nvda_d = _fetch_close_and_delta("NVDA", target_date)
    if nvda_c is not None and nvda_d is not None:
        prev_close = nvda_c - nvda_d
        if prev_close > 0:
            out["nvda_overnight_ret"] = nvda_d / prev_close

    # USDJPY for yen carry unwind detection (P3-A)
    jpy_c, jpy_d = _fetch_close_and_delta("JPY=X", target_date)
    if jpy_c is not None and jpy_d is not None and jpy_c > 0:
        prev_close = jpy_c - jpy_d
        if prev_close > 0:
            out["usdjpy_delta_1d_pct"] = jpy_d / prev_close

    return out

_CALENDAR_CACHE: Optional[set[str]] = None


def is_fomc_impact_day(target_date: str) -> bool:
    """True if target_date is the Korean trading day immediately after a US FOMC announcement.
    Reads data/macro_calendar.json once; missing file = False (graceful)."""
    global _CALENDAR_CACHE
    if _CALENDAR_CACHE is None:
        try:
            import json
            from pathlib import Path
            cal_path = Path(__file__).parent.parent.parent / "data" / "macro_calendar.json"
            if not cal_path.exists():
                _CALENDAR_CACHE = set()
            else:
                with open(cal_path, encoding="utf-8") as f:
                    data = json.load(f)
                _CALENDAR_CACHE = set(data.get("fomc_impact_dates", []))
        except Exception as e:
            logger.debug(f"[macro_env] calendar load failed: {e}")
            _CALENDAR_CACHE = set()
    return target_date in _CALENDAR_CACHE
