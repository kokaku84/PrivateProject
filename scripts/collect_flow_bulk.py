"""
collect_flow_bulk.py — Naver Finance frgn.naver 벌크 수집 (최적화)

기존 collect_backtest_data.py --stages flow의 비효율적 방식 대체:
  기존: 191종목 × 244일 × ~28페이지 = 1.3M 요청 (약 40~80시간)
  최적화: 191종목 × 13~14페이지 = 2,500~2,700 요청 (약 10~15분)

원리: 종목당 2024 전체를 커버하는 페이지 범위(16~28)를 한 번에 내려받아
      모든 날짜의 수급 데이터를 추출, 날짜별 스냅샷으로 저장.

사용법:
    py scripts/collect_flow_bulk.py --year 2024
    py scripts/collect_flow_bulk.py --year 2023
    py scripts/collect_flow_bulk.py --year 2024 --year 2023
    py scripts/collect_flow_bulk.py --pages 16 28   # 직접 페이지 범위 지정
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

_REPO = Path(__file__).resolve().parent.parent
import sys; sys.path.insert(0, str(_REPO))

from src.data import snapshot_store as ss
from src.data.loaders.korea_universe import UNIVERSE

# 연도별 페이지 범위 (2026-04-21 기준)
# 각 페이지는 약 20~22 거래일 커버
_YEAR_PAGES: dict[int, tuple[int, int]] = {
    2024: (16, 28),   # 2024-01-02 ~ 2024-12-30
    2023: (29, 42),   # 2023-01-02 ~ 2023-12-29
    2025: (4, 15),    # 2025-01-02 ~ 2025-12-30
}

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer":    "https://finance.naver.com/",
}

_REQUEST_DELAY = 0.15   # seconds between requests (Naver rate limit)
_FAIL_DIR = _REPO / "data" / "snapshots" / "failures"
_FAIL_DIR.mkdir(parents=True, exist_ok=True)


def _parse_int(s: str) -> int:
    cleaned = re.sub(r"[^-\d]", "", s.replace(",", ""))
    return int(cleaned) if cleaned else 0


def _parse_date(s: str) -> Optional[str]:
    """'2024.01.02' → '2024-01-02'. Returns None if not a date."""
    s = s.strip()
    if not s or not s[0].isdigit():
        return None
    try:
        dt = datetime.strptime(s, "%Y.%m.%d")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def fetch_ticker_bulk(
    ticker: str,
    page_start: int,
    page_end: int,
) -> Dict[str, dict]:
    """
    frgn.naver 페이지 범위를 한 번에 스크랩해 날짜별 수급 데이터 반환.

    Returns: {date_str: {foreign_net, inst_net, frgn_shares, inst_shares,
                         retail_net, foreign_ratio}}
    """
    result: Dict[str, dict] = {}

    for page in range(page_start, page_end + 1):
        try:
            resp = requests.get(
                f"https://finance.naver.com/item/frgn.naver?code={ticker}&page={page}",
                headers=_HEADERS,
                timeout=12,
            )
            soup = BeautifulSoup(resp.text, "html.parser")
            tables = soup.find_all("table")
            if len(tables) <= 3:
                break  # 페이지 없음 — 종료

            rows = tables[3].find_all("tr")
            found_any = False
            for row in rows:
                cols = [td.get_text(strip=True) for td in row.find_all("td")]
                if len(cols) < 7:
                    continue
                date_str = _parse_date(cols[0])
                if date_str is None:
                    continue

                found_any = True
                close_price = _parse_int(cols[1]) if len(cols) > 1 else 0
                inst_shares = _parse_int(cols[5]) if len(cols) > 5 else 0
                frgn_shares = _parse_int(cols[6]) if len(cols) > 6 else 0
                inst_krw    = inst_shares * close_price
                frgn_krw    = frgn_shares * close_price

                result[date_str] = {
                    "foreign_net":   frgn_krw,
                    "inst_net":      inst_krw,
                    "frgn_shares":   frgn_shares,
                    "inst_shares":   inst_shares,
                    "retail_net":    -(frgn_krw + inst_krw),
                    "foreign_ratio": 0.65 if frgn_shares > 0 else 0.35,
                    "source":        "naver_bulk",
                }

            if not found_any:
                break  # 빈 페이지 — 더 이상 없음

        except Exception as exc:
            print(f"  [{ticker}] page {page} 오류: {exc}", flush=True)

        time.sleep(_REQUEST_DELAY)

    return result


def collect_bulk(
    years: List[int],
    page_start: Optional[int] = None,
    page_end: Optional[int] = None,
    force: bool = False,
) -> None:
    all_tickers: List[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    # 날짜별 누적 버퍼: {date_str: {ticker: flow_data}}
    date_buffer: Dict[str, Dict[str, dict]] = defaultdict(dict)

    for year in years:
        if page_start is not None and page_end is not None:
            p_start, p_end = page_start, page_end
        else:
            p_start, p_end = _YEAR_PAGES.get(year, (16, 28))

        print(f"\n[{year}] 벌크 수집 시작: {len(all_tickers)}종목 × page {p_start}~{p_end}", flush=True)
        str_year = str(year)

        for i, ticker in enumerate(all_tickers, 1):
            print(f"  [{i:3d}/{len(all_tickers)}] {ticker} ...", end=" ", flush=True)
            data = fetch_ticker_bulk(ticker, p_start, p_end)

            # 연도 필터링
            for date_str, flow in data.items():
                if date_str.startswith(str_year):
                    date_buffer[date_str][ticker] = flow

            print(f"→ {len([d for d in data if d.startswith(str_year)])}일 수집", flush=True)

        # 수집된 날짜를 스냅샷으로 저장
        year_dates = sorted(d for d in date_buffer if d.startswith(str_year))
        print(f"\n[{year}] 스냅샷 저장: {len(year_dates)}일", flush=True)

        saved = skipped = 0
        missing_log: List[Tuple[str, int]] = []  # (date_str, missing_count)

        for date_str in year_dates:
            existing = ss.load_investor_flow(date_str) if not force else None
            if existing:
                skipped += 1
                continue

            flow_for_date = date_buffer[date_str]
            missing = len(all_tickers) - len(flow_for_date)
            ss.save_investor_flow(date_str, flow_for_date)
            saved += 1

            if missing > 0:
                missing_log.append((date_str, missing))

        print(f"  저장: {saved}일, 스킵: {skipped}일", flush=True)

        if missing_log:
            print(f"\n  ⚠️ 부분 수집 날짜 ({len(missing_log)}건):", flush=True)
            for date_str, cnt in missing_log[:10]:
                print(f"    {date_str}: {cnt}종목 누락", flush=True)
            if len(missing_log) > 10:
                print(f"    ... 외 {len(missing_log) - 10}건", flush=True)

            # 누락 보고 파일 저장
            report_path = _REPO / "temp" / f"flow_missing_{year}.json"
            report_path.parent.mkdir(exist_ok=True)
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(missing_log, f, ensure_ascii=False, indent=2)
            print(f"  누락 보고 → {report_path}", flush=True)

    print("\n완료.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Naver Finance 수급 벌크 수집")
    parser.add_argument("--year", type=int, action="append", dest="years", default=[],
                        help="수집 연도 (반복 가능: --year 2023 --year 2024)")
    parser.add_argument("--pages", type=int, nargs=2, metavar=("START", "END"),
                        help="직접 페이지 범위 지정 (e.g. --pages 16 28)")
    parser.add_argument("--force", action="store_true",
                        help="기존 스냅샷 덮어쓰기")
    args = parser.parse_args()

    if not args.years and not args.pages:
        parser.error("--year 또는 --pages 중 하나는 필수")

    years = args.years if args.years else [2024]
    p_start = args.pages[0] if args.pages else None
    p_end   = args.pages[1] if args.pages else None

    collect_bulk(years, p_start, p_end, force=args.force)


if __name__ == "__main__":
    main()
