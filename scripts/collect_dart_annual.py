"""
DART 연간 재무비율 수집 스크립트.

유니버스 191개 종목 × 지정 연도의 ROE/D/E/유동비율/순이익률/매출증가율을
DART OpenAPI에서 수집하여 data/cache/fundamental/annual_{YYYY}.json 에 저장.

사용:
    py scripts/collect_dart_annual.py --years 2022 2023 2024 2025
    py scripts/collect_dart_annual.py --years 2025          # 단일 연도
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

# 프로젝트 루트를 sys.path에 추가
sys.path.insert(0, str(Path(__file__).parent.parent))

# .env 로드 (OPENAPI_DART_API_KEY 등)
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


def collect_year(year: int, force: bool = False) -> dict:
    """단일 연도 DART 수집. 캐시 있으면 스킵(force=True 시 재수집)."""
    from src.config import settings
    if not getattr(settings, "DART_API_KEY", ""):
        logger.error("OPENAPI_DART_API_KEY 환경변수 없음 — 종료")
        sys.exit(1)

    from src.data.dart_client import DARTClient
    from src.data.loaders.korea_universe import UNIVERSE

    cache_path = _CACHE_ROOT / f"annual_{year}.json"

    if cache_path.exists() and not force:
        with open(cache_path, encoding="utf-8") as f:
            existing = json.load(f)
        logger.info(f"[{year}] 캐시 존재 — {len(existing)}종목 (--force 로 재수집 가능)")
        return existing

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    client = DARTClient()
    result: dict = {}
    fail_count = 0
    total = len(all_tickers)

    logger.info(f"[{year}] 수집 시작 — {total}개 종목")
    t0 = time.time()

    for i, ticker in enumerate(all_tickers, 1):
        try:
            r = client.fetch_all(ticker, year)
            if r:
                result[ticker] = r
                fail_count = 0
            else:
                fail_count += 1
        except Exception as e:
            logger.debug(f"  {ticker} 오류: {e}")
            fail_count += 1

        if fail_count >= 10:
            logger.warning(f"[{year}] 연속 10회 실패 — 수집 중단")
            break

        if i % 20 == 0 or i == total:
            elapsed = time.time() - t0
            rate = i / elapsed if elapsed > 0 else 0
            eta = (total - i) / rate if rate > 0 else 0
            logger.info(
                f"[{year}] {i}/{total} ({i/total:.0%}) — "
                f"성공 {len(result)}건 | ETA {eta:.0f}초"
            )

    elapsed = time.time() - t0
    logger.info(
        f"[{year}] 완료 — {len(result)}/{total}종목 성공 | {elapsed:.1f}초 소요"
    )

    if result:
        _CACHE_ROOT.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        logger.info(f"[{year}] 저장: {cache_path}")

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="DART 연간 재무비율 수집")
    parser.add_argument(
        "--years", type=int, nargs="+", required=True,
        help="수집할 연도 목록 (예: 2022 2023 2024 2025)"
    )
    parser.add_argument(
        "--force", action="store_true",
        help="캐시 존재해도 재수집"
    )
    args = parser.parse_args()

    total_ok = 0
    for year in sorted(args.years):
        result = collect_year(year, force=args.force)
        total_ok += len(result)
        print()

    print(f"=== 전체 완료: {len(args.years)}개년 / 총 {total_ok}건 수집 ===")


if __name__ == "__main__":
    main()
