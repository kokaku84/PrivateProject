"""
DART 분기별 재무비율 수집 스크립트.

유니버스 191개 종목의 Q1/H1/Q3 재무데이터를
DART OpenAPI에서 수집하여 quarterly_{YYYY}_{Q1|H1|Q3}.json 에 저장.

보고서 코드:
    11013 — 1분기보고서 (Q1, ~5월 15일 제출)
    11012 — 반기보고서   (H1, ~8월 31일 제출)
    11014 — 3분기보고서  (Q3, ~11월 15일 제출)

사용:
    py scripts/collect_dart_quarterly.py --year 2024 --periods Q1 H1 Q3
    py scripts/collect_dart_quarterly.py --year 2023 --periods Q3
    py scripts/collect_dart_quarterly.py --year 2024 2025 --periods Q1 H1 Q3
    py scripts/collect_dart_quarterly.py --year 2024 --periods Q1 H1 Q3 --force
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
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

_CACHE_ROOT = Path("data/cache/fundamental")

# 분기 레이블 → DART 보고서 코드
_PERIOD_CODES: dict[str, str] = {
    "Q1": "11013",   # 1분기 (3월 말, ~5월 15일 제출)
    "H1": "11012",   # 반기   (6월 말, ~8월 31일 제출)
    "Q3": "11014",   # 3분기  (9월 말, ~11월 15일 제출)
}


def collect_quarter(year: int, period: str, force: bool = False) -> dict:
    """단일 연도·분기 DART 수집.

    Args:
        year:    사업연도
        period:  "Q1" | "H1" | "Q3"
        force:   캐시가 있어도 재수집

    Returns:
        {ticker: {roe, debt_equity, ...}} dict
    """
    if period not in _PERIOD_CODES:
        raise ValueError(f"지원하지 않는 period: {period}. Q1/H1/Q3 중 하나를 사용하세요.")

    from src.config import settings
    if not getattr(settings, "DART_API_KEY", ""):
        logger.error("OPENAPI_DART_API_KEY 환경변수 없음 — 종료")
        sys.exit(1)

    from src.data.dart_client import DARTClient
    from src.data.loaders.korea_universe import UNIVERSE

    reprt_code = _PERIOD_CODES[period]
    cache_path = _CACHE_ROOT / f"quarterly_{year}_{period}.json"
    tag = f"{year}_{period}"

    if cache_path.exists() and not force:
        with open(cache_path, encoding="utf-8") as f:
            existing = json.load(f)
        logger.info(f"[{tag}] 캐시 존재 — {len(existing)}종목 (--force 로 재수집 가능)")
        return existing

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    client = DARTClient()
    result: dict = {}
    fail_count = 0
    total = len(all_tickers)

    logger.info(f"[{tag}] 수집 시작 — {total}개 종목 (reprt_code={reprt_code})")
    t0 = time.time()

    for i, ticker in enumerate(all_tickers, 1):
        try:
            r = client.fetch_all(ticker, year, reprt_code=reprt_code)
            if r:
                result[ticker] = r
                fail_count = 0
            else:
                fail_count += 1
        except Exception as e:
            logger.debug(f"  [{tag}] {ticker} 오류: {e}")
            fail_count += 1

        if fail_count >= 10:
            logger.warning(f"[{tag}] 연속 10회 실패 — 수집 중단")
            break

        if i % 20 == 0 or i == total:
            elapsed = time.time() - t0
            rate = i / elapsed if elapsed > 0 else 0
            eta = (total - i) / rate if rate > 0 else 0
            logger.info(
                f"[{tag}] {i}/{total} ({i/total:.0%}) — "
                f"성공 {len(result)}건 | ETA {eta:.0f}초"
            )

    elapsed = time.time() - t0
    logger.info(
        f"[{tag}] 완료 — {len(result)}/{total}종목 성공 | {elapsed:.1f}초 소요"
    )

    if result:
        _CACHE_ROOT.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        logger.info(f"[{tag}] 저장: {cache_path}")

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="DART 분기별 재무비율 수집")
    parser.add_argument(
        "--year", type=int, nargs="+", required=True,
        help="수집할 연도 목록 (예: 2023 2024 2025)"
    )
    parser.add_argument(
        "--periods", nargs="+", choices=["Q1", "H1", "Q3"],
        default=["Q1", "H1", "Q3"],
        help="수집할 분기 (기본: Q1 H1 Q3 전체)"
    )
    parser.add_argument(
        "--force", action="store_true",
        help="캐시 존재해도 재수집"
    )
    args = parser.parse_args()

    total_ok = 0
    combos = [(y, p) for y in sorted(args.year) for p in args.periods]
    logger.info(f"수집 대상: {len(combos)}건 ({combos})")

    for year, period in combos:
        result = collect_quarter(year, period, force=args.force)
        total_ok += len(result)
        print()

    print(f"=== 전체 완료: {len(combos)}개 파일 / 총 {total_ok}건 수집 ===")


if __name__ == "__main__":
    main()
