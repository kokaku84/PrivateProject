"""
Backfill market cap snapshots for all KRX trading days in a date range.

Output: data/snapshots/market_cap/{date}/market_cap_{date}.json
        {ticker: market_cap_krw_int, ...}

Data sources:
  - Shares outstanding: yfinance.Ticker.get_shares_full() (historical)
  - Close price:        yfinance.Ticker.history()          (historical)
  - Universe:           src.data.loaders.korea_universe.UNIVERSE
  - Business days:      pandas.bdate_range (approx; does not exclude KRX holidays)

Usage:
  py -X utf8 scripts/backfill_market_cap.py [--start YYYY-MM-DD] [--end YYYY-MM-DD]
                                             [--overwrite] [--workers N]
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from typing import Optional

import pandas as pd

# ---------------------------------------------------------------------------
# Project root must be on sys.path so src.* imports resolve.
# ---------------------------------------------------------------------------
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.data.snapshot_store import save_market_cap, load_market_cap
from src.data.loaders.korea_universe import UNIVERSE


# ---------------------------------------------------------------------------
# Ticker collection
# ---------------------------------------------------------------------------

def _collect_universe_tickers() -> list[str]:
    """Return deduplicated ordered list of all tickers from UNIVERSE."""
    tickers: list[str] = []
    for sector_tickers in UNIVERSE.values():
        tickers.extend(sector_tickers)
    return list(dict.fromkeys(tickers))


# ---------------------------------------------------------------------------
# Per-ticker data fetch
# ---------------------------------------------------------------------------

def fetch_ticker_data(
    ticker: str,
    start: str,
    end: str,
) -> Optional[tuple[pd.Series, pd.Series]]:
    """
    Fetch historical shares outstanding and close prices for a ticker.

    Tries {ticker}.KS first; falls back to {ticker}.KQ.

    Returns:
        (shares_series, close_series) aligned to daily index, or None on failure.
        shares_series index: DatetimeIndex (daily, forward-filled business days)
        close_series  index: DatetimeIndex (daily)
    """
    import yfinance as yf  # import inside to avoid import at module level for speed

    def _try_suffix(suffix: str) -> Optional[tuple[pd.Series, pd.Series]]:
        symbol = f"{ticker}.{suffix}"
        try:
            yf_ticker = yf.Ticker(symbol)

            # --- shares outstanding (historical) ---
            shares_raw = yf_ticker.get_shares_full(start=start, end=end)
            if shares_raw is None or len(shares_raw) == 0:
                return None

            # Coerce index to DatetimeIndex (tz-naive)
            shares_raw.index = pd.to_datetime(shares_raw.index).tz_localize(None)

            # Deduplicate same-date entries: keep last
            shares_daily = shares_raw.groupby(shares_raw.index.date).last()
            shares_daily.index = pd.to_datetime(shares_daily.index)

            # Reindex to business days and forward-fill
            bdays = pd.bdate_range(start=start, end=end)
            shares_ff = shares_daily.reindex(bdays).ffill()

            # --- close price (historical) ---
            hist = yf_ticker.history(start=start, end=end, interval="1d")
            if hist is None or hist.empty or "Close" not in hist.columns:
                return None
            close = hist["Close"]
            close.index = pd.to_datetime(close.index).tz_localize(None)

            return shares_ff, close
        except Exception:
            return None

    result = _try_suffix("KS")
    if result is None:
        result = _try_suffix("KQ")
    return result


# ---------------------------------------------------------------------------
# Aggregate per-date market cap dict
# ---------------------------------------------------------------------------

def build_per_date_mc(
    ticker_data: dict[str, tuple[pd.Series, pd.Series]],
    business_days: list[str],
) -> dict[str, dict[str, int]]:
    """
    Build {date_str: {ticker: market_cap_int}} mapping.

    For each business day:
      mc = shares.asof(date) * close.get(date)
    Only written when both shares and close are available and non-NaN.
    """
    per_date: dict[str, dict[str, int]] = {d: {} for d in business_days}

    for ticker, (shares_ff, close) in ticker_data.items():
        # Build close lookup keyed by date string
        close_by_date: dict[str, float] = {}
        for ts, val in close.items():
            ds = str(ts)[:10]
            close_by_date[ds] = float(val)

        for date_str in business_days:
            # shares: use asof (last known value on or before date)
            ts = pd.Timestamp(date_str)
            if ts not in shares_ff.index:
                # asof lookup
                valid = shares_ff.loc[:ts].dropna()
                if valid.empty:
                    continue
                shares_val = valid.iloc[-1]
            else:
                shares_val = shares_ff.loc[ts]

            if pd.isna(shares_val) or shares_val <= 0:
                continue

            close_val = close_by_date.get(date_str)
            if close_val is None or pd.isna(close_val) or close_val <= 0:
                continue

            mc_int = int(shares_val * close_val)
            if mc_int > 0:
                per_date[date_str][ticker] = mc_int

    return per_date


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill market cap snapshots for KRX tickers."
    )
    parser.add_argument(
        "--start",
        default="2023-01-01",
        help="Start date YYYY-MM-DD (default: 2023-01-01)",
    )
    parser.add_argument(
        "--end",
        default=date.today().isoformat(),
        help="End date YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing snapshots (default: skip)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="ThreadPoolExecutor max_workers (default: 10)",
    )
    args = parser.parse_args()

    start_str: str = args.start
    end_str: str = args.end
    overwrite: bool = args.overwrite
    max_workers: int = args.workers

    tickers = _collect_universe_tickers()
    total = len(tickers)

    print(
        f"[Backfill] 시작: {start_str} ~ {end_str}"
        f"  universe={total}개  workers={max_workers}"
    )
    print("[Backfill] yfinance 수집 진행 ...")

    # ---- parallel fetch ----
    ticker_data: dict[str, tuple] = {}
    failed_tickers: list[str] = []
    t0 = time.time()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_ticker = {
            executor.submit(fetch_ticker_data, t, start_str, end_str): t
            for t in tickers
        }
        done_count = 0
        for future in as_completed(future_to_ticker):
            ticker = future_to_ticker[future]
            done_count += 1
            try:
                result = future.result()
            except Exception:
                result = None

            if result is not None:
                ticker_data[ticker] = result
            else:
                failed_tickers.append(ticker)

            if done_count % 50 == 0 or done_count == total:
                elapsed = int(time.time() - t0)
                pct = int(done_count / total * 100)
                print(f"  [progress] {done_count}/{total} ({pct}%)  elapsed={elapsed}s")

    success_count = len(ticker_data)
    fail_count = len(failed_tickers)
    print(f"[Backfill] 수집 결과: 종목 성공={success_count}  실패={fail_count}")
    if failed_tickers:
        print(f"  실패 ticker ({fail_count}): {', '.join(failed_tickers)}")

    # ---- build per-date dict ----
    print("[Backfill] 거래일별 dict 누적 ...")
    business_days: list[str] = [
        str(d.date()) for d in pd.bdate_range(start=start_str, end=end_str)
    ]
    per_date = build_per_date_mc(ticker_data, business_days)

    # ---- save ----
    total_days = len(business_days)
    print(f"[Backfill] 저장 시작: 거래일 {total_days}일  (overwrite={overwrite})")

    saved_count = 0
    skipped_count = 0
    t1 = time.time()

    for idx, date_str in enumerate(sorted(per_date.keys()), start=1):
        mc_dict = per_date[date_str]
        if not mc_dict:
            # No data for this business day (weekend / holiday gap) — skip silently
            skipped_count += 1
            continue

        if not overwrite and load_market_cap(date_str) is not None:
            skipped_count += 1
        else:
            save_market_cap(date_str, mc_dict)
            saved_count += 1

        if idx % 100 == 0 or idx == total_days:
            print(f"  [save] {idx}/{total_days} ...")

    total_elapsed = int(time.time() - t0)
    print(
        f"[Backfill] 완료:"
        f"  새로 저장={saved_count}개"
        f"  스킵(기존)={skipped_count}개"
        f"  소요={total_elapsed}s"
    )


if __name__ == "__main__":
    main()
