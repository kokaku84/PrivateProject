"""
DART 재무비율 DB backfill 스크립트.

trade_pairs 테이블의 재무 피처 컬럼을 DART 캐시로 채운다:
  entry_roe, entry_debt_equity, entry_dividend_yield,
  entry_net_profit_margin, entry_revenue_growth_yoy,
  entry_roa, entry_operating_margin,
  entry_per (= entry_price / 연환산EPS),
  entry_pbr (= entry_price / BPS)

분기 캐시 우선 사용 (look-ahead bias 최소화):
    Jan–Mar      → quarterly_{year-1}_Q3   (11/15 제출 ~2.5개월)
    Apr–May 15   → annual_{year-1}         (3/31 제출)
    May 16–Aug   → quarterly_{year}_Q1     (5/15 제출 ~0-3개월)
    Sep–Nov 15   → quarterly_{year}_H1     (8/31 제출)
    Nov 16–Dec   → quarterly_{year}_Q3     (11/15 제출)
  각 단계에서 캐시 미존재 시 폴백 캐시로 자동 전환.

사용:
    py scripts/backfill_dart_features.py              # 전체 backfill
    py scripts/backfill_dart_features.py --dry-run    # 실제 UPDATE 없이 통계만
    py scripts/backfill_dart_features.py --year 2024  # 특정 거래연도만
    py scripts/backfill_dart_features.py --annual-only  # 연간 캐시만 사용 (구 동작)
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
except ImportError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

_DB_PATH    = Path("data/portfolio_persist.db")
_CACHE_ROOT = Path("data/snapshots/fundamental/annual")

# backfill 대상 컬럼 → DART fetch_all() 반환 키 매핑
_DART_COLS = {
    "entry_roe":                "roe",
    "entry_debt_equity":        "debt_equity",
    "entry_dividend_yield":     "dividend_yield",
    "entry_net_profit_margin":  "net_profit_margin",
    "entry_revenue_growth_yoy": "revenue_growth_yoy",
    "entry_roa":                "roa",
    "entry_operating_margin":   "operating_margin",
    "entry_cfo_margin":         "cfo_margin",   # P3③: 영업현금흐름률
}

# 미수집 sentinel (UPDATE 후에도 이 값이면 데이터 없음)
_SENTINELS = {
    "entry_roe":                -999.0,
    "entry_debt_equity":        -1.0,
    "entry_dividend_yield":     0.0,
    "entry_net_profit_margin":  -999.0,
    "entry_revenue_growth_yoy": -999.0,
    "entry_roa":                -999.0,
    "entry_operating_margin":   -999.0,
    "entry_cfo_margin":         -999.0,
    "entry_revenue_growth_qtr": -999.0,
}


def prev_year_key(cache_key: str) -> str:
    """캐시 키의 연도를 1년 전으로 변환.

    Examples:
        "quarterly_2024_Q1" → "quarterly_2023_Q1"
        "annual_2024"       → "annual_2023"
    """
    parts = cache_key.split("_")
    parts[1] = str(int(parts[1]) - 1)
    return "_".join(parts)


def dart_report_for(entry_date: str) -> tuple[str, str | None]:
    """거래일 → (주 캐시 키, 폴백 캐시 키). look-ahead bias 방지.

    캐시 키 형식:
        "annual_YYYY"           — 연간 (annual_YYYY.json)
        "quarterly_YYYY_QN"     — 분기 (quarterly_YYYY_Q1.json 등)
    """
    year  = int(entry_date[:4])
    month = int(entry_date[5:7])
    day   = int(entry_date[8:10])
    mmdd  = month * 100 + day   # e.g. 515 = May 15

    if mmdd <= 331:
        # Jan 1 – Mar 31: 전년 Q3 (11/15 제출 ~2.5개월 전)
        return f"quarterly_{year-1}_Q3", f"annual_{year-2}"
    if mmdd <= 515:
        # Apr 1 – May 15: 전년 연간 (3/31 제출)
        return f"annual_{year-1}", f"quarterly_{year-1}_Q3"
    if mmdd <= 831:
        # May 16 – Aug 31: 당해 Q1 (5/15 제출 ~0-3개월 전)
        return f"quarterly_{year}_Q1", f"annual_{year-1}"
    if mmdd <= 1115:
        # Sep 1 – Nov 15: 당해 H1 (8/31 제출)
        return f"quarterly_{year}_H1", f"quarterly_{year}_Q1"
    # Nov 16 – Dec 31: 당해 Q3 (11/15 제출)
    return f"quarterly_{year}_Q3", f"quarterly_{year}_H1"


def dart_year_for_annual(entry_date: str) -> int:
    """거래일 → 연간 사업보고서 연도 (--annual-only 모드용)."""
    year  = int(entry_date[:4])
    month = int(entry_date[5:7])
    return year - 2 if month <= 3 else year - 1


def load_cache(key: str) -> dict:
    """캐시 키 → {ticker: {roe, debt_equity, ...}}.

    key 형식: "annual_YYYY" 또는 "quarterly_YYYY_QN"
    """
    path = _CACHE_ROOT / f"{key}.json"
    if not path.exists():
        logger.debug(f"{key}.json 없음 (분기 캐시 미수집 또는 폴백 없음)")
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run(
    trade_year_filter: int | None = None,
    dry_run: bool = False,
    annual_only: bool = False,
    db_path: Path | None = None,
) -> None:
    con = sqlite3.connect(db_path or _DB_PATH)
    con.row_factory = sqlite3.Row

    # ── 전체 trade_pairs 읽기 ────────────────────────────────────────────────
    where = ""
    params: list = []
    if trade_year_filter:
        where = "WHERE substr(entry_date,1,4) = ?"
        params = [str(trade_year_filter)]

    rows = con.execute(
        f"SELECT rowid AS rid, ticker, entry_date, entry_price FROM trade_pairs {where}",
        params,
    ).fetchall()

    logger.info(
        f"대상 거래: {len(rows)}건"
        f"{f' (거래연도={trade_year_filter})' if trade_year_filter else ''}"
        f"{' [연간 캐시 전용]' if annual_only else ' [분기 캐시 우선]'}"
    )

    # ── 필요한 캐시 키 수집 ──────────────────────────────────────────────────
    needed_keys: set[str] = set()
    for r in rows:
        if annual_only:
            yr = dart_year_for_annual(r["entry_date"])
            needed_keys.add(f"annual_{yr}")
        else:
            primary, fallback = dart_report_for(r["entry_date"])
            needed_keys.add(primary)
            if fallback:
                needed_keys.add(fallback)
            # eps_turnaround: 전년도 동일 분기 비교용 캐시도 사전 로드
            needed_keys.add(prev_year_key(primary))

    caches: dict[str, dict] = {}
    for key in sorted(needed_keys):
        caches[key] = load_cache(key)
        n = len(caches[key])
        if n > 0:
            logger.info(f"  {key}.json: {n}종목")
        else:
            logger.warning(f"  {key}.json: 없음 (폴백으로 처리)")

    # ── UPDATE ────────────────────────────────────────────────────────────────
    stats: dict = defaultdict(int)   # cache_key → updated count
    missing_tickers: set = set()

    for row in rows:
        ticker      = row["ticker"]
        entry_date  = row["entry_date"]
        entry_price = row["entry_price"]

        if annual_only:
            yr          = dart_year_for_annual(entry_date)
            cache_key   = f"annual_{yr}"
            fund        = caches.get(cache_key, {}).get(ticker, {})
        else:
            primary, fallback = dart_report_for(entry_date)
            fund = caches.get(primary, {}).get(ticker, {})
            if not fund and fallback:
                fund      = caches.get(fallback, {}).get(ticker, {})
                cache_key = fallback if fund else primary
            else:
                cache_key = primary

        if not fund:
            missing_tickers.add(ticker)
            stats[f"{cache_key}_miss"] += 1
            continue

        vals: dict = {}

        # 직접 매핑 피처 (캐시 키 → DB 컬럼)
        for col, key in _DART_COLS.items():
            v = fund.get(key)
            if v is not None:
                vals[col] = float(v)

        # PER = 진입가 / 연환산EPS  (EPS > 0 조건; 적자기업 음수 EPS 시 PER 무의미)
        eps = fund.get("eps")
        if eps is not None and eps > 0 and entry_price and entry_price > 0:
            vals["entry_per"] = round(float(entry_price) / float(eps), 2)

        # PBR = 진입가 / BPS  (BPS > 0)
        bps = fund.get("bps")
        if bps is not None and bps > 0 and entry_price and entry_price > 0:
            vals["entry_pbr"] = round(float(entry_price) / float(bps), 2)

        # ── eps_turnaround + revenue_growth_qtr: 전년도 동일 분기 교차비교 ───────
        if not annual_only:
            prev_key  = prev_year_key(cache_key)
            prev_fund = caches.get(prev_key, {}).get(ticker, {})

            # eps_turnaround: -1.0=미수집, 0.0=해당없음, 1.0=흑자전환
            curr_eps = fund.get("eps")
            prev_eps = prev_fund.get("eps") if prev_fund else None
            if curr_eps is not None and prev_eps is not None:
                vals["entry_eps_turnaround"] = (
                    1.0 if prev_eps <= 0 and curr_eps > 0 else 0.0
                )

            # revenue_growth_qtr: 분기 교차캐시 매출증가율 (%)
            # fund["revenue"] = 억원 단위 누적 매출 (quarters: 3/6/9개월)
            # 전기동기 대비 YoY로 분기 성장세를 포착 (연간보다 최신)
            curr_rev = fund.get("revenue")
            prev_rev = prev_fund.get("revenue") if prev_fund else None
            if (curr_rev is not None and prev_rev is not None
                    and prev_rev != 0 and curr_rev > 0 and prev_rev > 0):
                vals["entry_revenue_growth_qtr"] = round(
                    (curr_rev - prev_rev) / prev_rev * 100, 2
                )
            # 데이터 없으면 DEFAULT -999.0 유지 (vals에 추가 안 함)

        if not vals:
            stats[f"{cache_key}_empty"] += 1
            continue

        set_clause = ", ".join(f"{c} = ?" for c in vals)
        stats[f"{cache_key}_ok"] += 1

        if not dry_run:
            con.execute(
                f"UPDATE trade_pairs SET {set_clause} WHERE rowid = ?",
                (*vals.values(), row["rid"]),
            )

    if not dry_run:
        con.commit()
    con.close()

    # ── 결과 요약 ──────────────────────────────────────────────────────────────
    total_ok   = sum(v for k, v in stats.items() if k.endswith("_ok"))
    total_miss = sum(v for k, v in stats.items() if k.endswith("_miss"))

    logger.info("=" * 55)
    logger.info(f"{'[DRY-RUN] ' if dry_run else ''}backfill 완료")
    logger.info(f"  업데이트: {total_ok}건 / 전체 {len(rows)}건")
    logger.info(f"  캐시 미수록: {total_miss}건 ({len(missing_tickers)}개 ticker)")
    if missing_tickers:
        logger.debug(f"  미수록 ticker: {sorted(missing_tickers)}")

    print()
    print("캐시별 결과:")
    for key in sorted(needed_keys):
        ok   = stats.get(f"{key}_ok",    0)
        miss = stats.get(f"{key}_miss",  0)
        emp  = stats.get(f"{key}_empty", 0)
        if ok + miss + emp == 0:
            continue
        print(f"  {key}: 업데이트 {ok}건 / 미수록 {miss}건 / 빈값 {emp}건")

    if dry_run:
        print("\n※ --dry-run: DB 변경 없음. 실제 반영하려면 --dry-run 없이 실행.")


def main() -> None:
    parser = argparse.ArgumentParser(description="DART 재무비율 DB backfill")
    parser.add_argument("--year", type=int, default=None,
                        help="특정 거래연도만 처리 (예: 2024)")
    parser.add_argument("--dry-run", action="store_true",
                        help="실제 UPDATE 없이 통계만 출력")
    parser.add_argument("--annual-only", action="store_true",
                        help="분기 캐시 무시하고 연간 캐시만 사용 (구 동작)")
    parser.add_argument("--db-path", type=Path, default=None,
                        help="대상 SQLite DB 경로 (기본: data/portfolio_persist.db)")
    args = parser.parse_args()
    run(
        trade_year_filter=args.year,
        dry_run=args.dry_run,
        annual_only=args.annual_only,
        db_path=args.db_path,
    )


if __name__ == "__main__":
    main()
