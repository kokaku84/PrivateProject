"""
validate_data_integrity.py — 데이터 수집만 독립적으로 실행 + 검증

백테스트 전에 다음을 확인:
  1. US 감성 데이터 (yfinance ETF)
  2. KR 감성 데이터 (macro indices)
  3. 개별 주가 데이터 (KRX tickers)
  4. Bad-ticker 캐시 상태
  5. 데이터 품질 리포트

Usage:
    python scripts/validate_data_integrity.py                    # 전체 검증
    python scripts/validate_data_integrity.py --date 2026-03-20  # 특정 날짜만
    python scripts/validate_data_integrity.py --regenerate       # 스냅샷 재생성
    python scripts/validate_data_integrity.py --clean-cache      # bad-ticker 캐시 정리
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

# Add repo to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config.settings import BACKTEST_DATE, HISTORY_DAYS, KR_SECTOR_MAP
from src.data import snapshot_store as _ss
from src.data.loaders.krx_loader import DataLoader
from src.data.loaders.korea_universe import KoreaMarketUniverse
from src.data.live_crawler import USLiveCrawler
from src.data.macro_loader import MacroLoader
from src.data.investor_flow_loader import InvestorFlowLoader
from src.core.sentiment.pipeline import SentimentPipelineEngine
from src.core.sentiment.us_sector_engine import USSectorSentimentEngine
from src.utils.logger import logger


class DataIntegrityValidator:
    """데이터 수집 및 검증 엔진"""

    def __init__(self, target_date: str | None = None, regenerate: bool = False):
        """
        target_date: None → today, else YYYY-MM-DD
        regenerate: 스냅샷 재생성 강제 여부
        """
        self.target_date = target_date or datetime.now().strftime("%Y-%m-%d")
        self.regenerate = regenerate
        self.report = {
            "date": self.target_date,
            "timestamp": datetime.now().isoformat(),
            "us_sentiment": {},
            "kr_sentiment": {},
            "market_data": {},
            "bad_ticker_cache": {},
            "data_quality": {},
            "errors": [],
            "warnings": [],
        }

    def log_error(self, msg: str):
        logger.error(msg)
        self.report["errors"].append(msg)

    def log_warning(self, msg: str):
        logger.warning(msg)
        self.report["warnings"].append(msg)

    def validate_us_sentiment(self) -> bool:
        """US 감성 데이터 검증 (yfinance ETF)"""
        logger.info("=" * 60)
        logger.info("[US Sentiment] Validating yfinance ETF data...")
        logger.info("=" * 60)

        try:
            crawler = USLiveCrawler()
            snapshot = crawler.fetch_snapshot()

            if snapshot is None:
                self.log_warning("[US Sentiment] fetch_snapshot() returned None (network error?)")
                self.report["us_sentiment"]["status"] = "FAILED"
                self.report["us_sentiment"]["snapshot"] = None
                return False

            # 스냅샷 내용 점검
            required_fields = [
                "global_index",
                "sector_scores",
                "vix",
                "vix_change_pct",
            ]
            missing = [f for f in required_fields if not hasattr(snapshot, f)]

            if missing:
                self.log_error(f"[US Sentiment] Missing fields: {missing}")
                self.report["us_sentiment"]["status"] = "INCOMPLETE"
                self.report["us_sentiment"]["missing_fields"] = missing
                return False

            # ETF 섹터 점수 확인
            num_sectors = len(snapshot.sector_scores)
            logger.info(f"[US Sentiment] ✓ ETF sectors loaded: {num_sectors}")
            logger.info(f"[US Sentiment] ✓ Global index: {snapshot.global_index}")
            logger.info(f"[US Sentiment] ✓ VIX: {snapshot.vix} (change: {snapshot.vix_change_pct:+.2f}%)")

            # 중립값 확인
            is_neutral = (
                snapshot.global_index == 1.0
                and not snapshot.sector_scores
                and snapshot.vix == 20.0
            )

            self.report["us_sentiment"] = {
                "status": "OK" if num_sectors > 0 else "NEUTRAL_FALLBACK",
                "global_index": snapshot.global_index,
                "num_sectors": num_sectors,
                "vix": snapshot.vix,
                "is_neutral": is_neutral,
                "source": getattr(snapshot, "_source", "unknown"),
            }

            if is_neutral:
                self.log_warning(
                    "[US Sentiment] Using neutral fallback (no real ETF data)"
                )
                return False

            logger.info("[US Sentiment] ✓ PASSED\n")
            return True

        except Exception as e:
            self.log_error(f"[US Sentiment] Exception: {e}")
            self.report["us_sentiment"]["status"] = "ERROR"
            self.report["us_sentiment"]["error"] = str(e)
            return False

    def validate_kr_sentiment(self) -> bool:
        """KR 감성 데이터 검증 (macro indices)"""
        logger.info("=" * 60)
        logger.info("[KR Sentiment] Validating macro indices...")
        logger.info("=" * 60)

        try:
            # 백테스트 모드: 스냅샷 또는 MacroLoader
            kr_snap = _ss.load_kr_sentiment(self.target_date)

            if kr_snap is None:
                logger.info(f"[KR Sentiment] Snapshot not found for {self.target_date}")
                logger.info("[KR Sentiment] Attempting MacroLoader on-demand...")

                try:
                    loader = MacroLoader()
                    _start = (
                        pd.Timestamp(self.target_date)
                        - pd.Timedelta(days=HISTORY_DAYS)
                    ).strftime("%Y-%m-%d")
                    loader.load(_start, self.target_date)
                    loader.save_backtest_snapshots([self.target_date])
                    kr_snap = _ss.load_kr_sentiment(self.target_date)

                    if kr_snap:
                        logger.info(
                            f"[KR Sentiment] ✓ MacroLoader generated snapshot"
                        )
                    else:
                        self.log_warning("[KR Sentiment] MacroLoader failed")
                        kr_snap = _ss.neutral_kr_sentiment()
                except Exception as e:
                    self.log_warning(
                        f"[KR Sentiment] MacroLoader exception: {e}"
                    )
                    kr_snap = _ss.neutral_kr_sentiment()

            # 검증
            if kr_snap is None:
                self.log_error("[KR Sentiment] Could not load or generate snapshot")
                self.report["kr_sentiment"]["status"] = "FAILED"
                return False

            global_idx = kr_snap.get("global_index", 1.0)
            kr_scores = kr_snap.get("kr_sector_scores", {})
            source = kr_snap.get("_source", "unknown")

            is_neutral = (
                global_idx == 1.0
                and all(v == 0.5 for v in kr_scores.values())
                and source == "neutral_fallback"
            )

            logger.info(f"[KR Sentiment] Global index: {global_idx}")
            logger.info(f"[KR Sentiment] Sectors: {len(kr_scores)}")
            logger.info(f"[KR Sentiment] Source: {source}")

            self.report["kr_sentiment"] = {
                "status": "OK" if not is_neutral else "NEUTRAL_FALLBACK",
                "global_index": global_idx,
                "num_sectors": len(kr_scores),
                "sector_scores": kr_scores,
                "is_neutral": is_neutral,
                "source": source,
            }

            if is_neutral:
                self.log_warning(
                    "[KR Sentiment] Using neutral fallback (no real macro data)"
                )
                return False

            logger.info("[KR Sentiment] ✓ PASSED\n")
            return True

        except Exception as e:
            self.log_error(f"[KR Sentiment] Exception: {e}")
            self.report["kr_sentiment"]["status"] = "ERROR"
            self.report["kr_sentiment"]["error"] = str(e)
            return False

    def validate_market_data(self) -> bool:
        """개별 주가 데이터 검증 (KRX tickers)"""
        logger.info("=" * 60)
        logger.info("[Market Data] Validating KRX ticker data...")
        logger.info("=" * 60)

        try:
            # 유니버스 로드
            universe_obj = KoreaMarketUniverse()
            all_tickers = set()
            for sector in universe_obj.UNIVERSE:
                all_tickers.update(universe_obj.UNIVERSE[sector])

            logger.info(f"[Market Data] Total tickers in universe: {len(all_tickers)}")

            # DataLoader (KRX 백테스트 모드)
            loader = DataLoader()
            market_data = loader.build_for_tickers(
                list(all_tickers), mode="backtest"
            )

            loaded_count = len(market_data)
            skipped_count = len(all_tickers) - loaded_count
            success_rate = (loaded_count / len(all_tickers)) * 100

            logger.info(
                f"[Market Data] Loaded: {loaded_count}/{len(all_tickers)} "
                f"({success_rate:.1f}%)"
            )
            logger.info(f"[Market Data] Skipped (bad-ticker cache): {skipped_count}")

            # 데이터 품질 점검
            min_rows = 30  # 최소 30일 데이터
            quality_issues = []

            for ticker, df in market_data.items():
                if len(df) < min_rows:
                    quality_issues.append(f"{ticker}: only {len(df)} rows")

            if quality_issues:
                self.log_warning(
                    f"[Market Data] {len(quality_issues)} tickers have <{min_rows} rows"
                )
                for issue in quality_issues[:5]:  # 처음 5개만 출력
                    logger.warning(f"  - {issue}")

            self.report["market_data"] = {
                "status": "OK" if success_rate >= 80 else "INCOMPLETE",
                "total_tickers": len(all_tickers),
                "loaded_count": loaded_count,
                "skipped_count": skipped_count,
                "success_rate_pct": round(success_rate, 1),
                "quality_issues": len(quality_issues),
            }

            if success_rate < 70:
                self.log_error(
                    "[Market Data] Success rate below 70% — data quality compromised"
                )
                return False

            logger.info("[Market Data] ✓ PASSED\n")
            return True

        except Exception as e:
            self.log_error(f"[Market Data] Exception: {e}")
            self.report["market_data"]["status"] = "ERROR"
            self.report["market_data"]["error"] = str(e)
            return False

    def validate_bad_ticker_cache(self) -> None:
        """Bad-ticker 캐시 상태 검증"""
        logger.info("=" * 60)
        logger.info("[Bad-Ticker Cache] Status check...")
        logger.info("=" * 60)

        cache_path = Path("data/bad_tickers_cache.json")
        if not cache_path.exists():
            logger.info("[Bad-Ticker Cache] No cache found (fresh start)")
            self.report["bad_ticker_cache"] = {"status": "EMPTY", "count": 0}
            return

        with open(cache_path) as f:
            cache = json.load(f)

        now = time.time()
        permanent = []
        transient = []
        expired = []

        for ticker, entry in cache.items():
            ts = entry.get("ts", 0)
            is_transient = entry.get("transient", True)
            ttl_days = 1 / 24 if is_transient else 7  # hours→days
            age_days = (now - ts) / 86400
            is_expired = age_days > ttl_days

            if is_expired:
                expired.append(ticker)
            elif is_transient:
                transient.append(ticker)
            else:
                permanent.append(ticker)

        logger.info(f"[Bad-Ticker Cache] Total: {len(cache)}")
        logger.info(f"  - Permanent (7-day): {len(permanent)}")
        logger.info(f"  - Transient (1-hour): {len(transient)}")
        logger.info(f"  - Expired (can retry): {len(expired)}")

        if expired:
            logger.info(f"[Bad-Ticker Cache] Clearing {len(expired)} expired entries...")
            for ticker in expired:
                del cache[ticker]
            with open(cache_path, "w") as f:
                json.dump(cache, f)

        self.report["bad_ticker_cache"] = {
            "status": "OK",
            "total": len(cache),
            "permanent": len(permanent),
            "transient": len(transient),
            "expired_cleared": len(expired),
        }

        logger.info("[Bad-Ticker Cache] ✓ PASSED\n")

    def validate_investor_flow(self) -> bool:
        """외국인/기관 수급 데이터 검증"""
        logger.info("=" * 60)
        logger.info("[Investor Flow] Validating supply-demand data...")
        logger.info("=" * 60)

        try:
            loader = InvestorFlowLoader()
            universe_obj = KoreaMarketUniverse()
            all_tickers = set()
            for sector in universe_obj.UNIVERSE:
                all_tickers.update(universe_obj.UNIVERSE[sector])

            flow_data = loader.load_for_date(self.target_date, list(all_tickers))

            if not flow_data:
                self.log_warning("[Investor Flow] No data returned (holiday?)")
                self.report["investor_flow"] = {
                    "status": "EMPTY",
                    "count": 0,
                }
                return False

            logger.info(f"[Investor Flow] Loaded: {len(flow_data)} tickers")
            self.report["investor_flow"] = {
                "status": "OK",
                "count": len(flow_data),
            }

            logger.info("[Investor Flow] ✓ PASSED\n")
            return True

        except Exception as e:
            self.log_warning(f"[Investor Flow] Exception (non-critical): {e}")
            self.report["investor_flow"] = {
                "status": "ERROR",
                "error": str(e),
            }
            return False

    def generate_data_quality_score(self) -> int:
        """종합 데이터 품질 점수 (0-100)"""
        score = 100
        weights = {
            "us_sentiment": 20,
            "kr_sentiment": 20,
            "market_data": 40,
            "investor_flow": 20,
        }

        us_ok = self.report["us_sentiment"].get("status") == "OK"
        kr_ok = self.report["kr_sentiment"].get("status") == "OK"
        market_ok = self.report["market_data"].get("status") == "OK"
        flow_ok = self.report["investor_flow"].get("status") == "OK"

        if not us_ok:
            score -= weights["us_sentiment"]
        if not kr_ok:
            score -= weights["kr_sentiment"]
        if not market_ok:
            score -= weights["market_data"]
        if not flow_ok:
            score -= weights["investor_flow"] * 0.5  # Non-critical

        return max(0, score)

    def run_validation(self) -> None:
        """모든 검증 실행"""
        logger.info("\n")
        logger.info("╔" + "=" * 58 + "╗")
        logger.info("║" + " DATA INTEGRITY VALIDATION ".center(58) + "║")
        logger.info("║" + f" Target Date: {self.target_date} ".ljust(58) + "║")
        logger.info("╚" + "=" * 58 + "╝")
        logger.info("")

        # Step 1: US Sentiment
        us_ok = self.validate_us_sentiment()

        # Step 2: KR Sentiment
        kr_ok = self.validate_kr_sentiment()

        # Step 3: Market Data
        market_ok = self.validate_market_data()

        # Step 4: Bad-ticker Cache
        self.validate_bad_ticker_cache()

        # Step 5: Investor Flow
        flow_ok = self.validate_investor_flow()

        # Step 6: Quality Score
        quality_score = self.generate_data_quality_score()

        # 최종 리포트
        self.report["data_quality"]["score"] = quality_score
        self.report["data_quality"]["ready_for_backtest"] = quality_score >= 70
        self.report["summary"] = {
            "us_sentiment_ok": us_ok,
            "kr_sentiment_ok": kr_ok,
            "market_data_ok": market_ok,
            "investor_flow_ok": flow_ok,
            "total_errors": len(self.report["errors"]),
            "total_warnings": len(self.report["warnings"]),
        }

        # 출력
        logger.info("\n")
        logger.info("=" * 60)
        logger.info("VALIDATION SUMMARY")
        logger.info("=" * 60)
        logger.info(f"US Sentiment:     {'✓ PASS' if us_ok else '✗ FAIL'}")
        logger.info(f"KR Sentiment:     {'✓ PASS' if kr_ok else '✗ FAIL'}")
        logger.info(f"Market Data:      {'✓ PASS' if market_ok else '✗ FAIL'}")
        logger.info(f"Investor Flow:    {'✓ PASS' if flow_ok else '✗ FAIL'}")
        logger.info("")
        logger.info(f"Data Quality Score: {quality_score}/100")
        logger.info(
            f"Ready for Backtest: "
            f"{'✓ YES' if quality_score >= 70 else '✗ NO (needs data fix)'}"
        )
        logger.info(f"Errors:   {len(self.report['errors'])}")
        logger.info(f"Warnings: {len(self.report['warnings'])}")
        logger.info("=" * 60)

        if self.report["errors"]:
            logger.info("\n[ERRORS]")
            for err in self.report["errors"]:
                logger.error(f"  - {err}")

        if self.report["warnings"]:
            logger.info("\n[WARNINGS]")
            for warn in self.report["warnings"]:
                logger.warning(f"  - {warn}")

        # JSON 리포트 저장
        report_path = Path(
            f"data/reports/data_validation_{self.target_date.replace('-', '')}.json"
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w") as f:
            json.dump(self.report, f, indent=2)
        logger.info(f"\n📊 Report saved: {report_path}")


def main():
    parser = argparse.ArgumentParser(description="데이터 수집 및 검증")
    parser.add_argument(
        "--date",
        default=None,
        help="검증 대상 날짜 (YYYY-MM-DD), 기본값=오늘",
    )
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="스냅샷 강제 재생성",
    )
    parser.add_argument(
        "--clean-cache",
        action="store_true",
        help="Bad-ticker 캐시 모두 삭제 및 초기화",
    )

    args = parser.parse_args()

    # --clean-cache 옵션 처리
    if args.clean_cache:
        cache_path = Path("data/bad_tickers_cache.json")
        if cache_path.exists():
            cache_path.unlink()
            logger.info("[Clean-Cache] Deleted bad_tickers_cache.json")
        backtest_cache = Path("data/bad_tickers_backtest_perm.json")
        if backtest_cache.exists():
            backtest_cache.unlink()
            logger.info("[Clean-Cache] Deleted bad_tickers_backtest_perm.json")
        logger.info("[Clean-Cache] Cache reset complete\n")

    # 검증 실행
    validator = DataIntegrityValidator(
        target_date=args.date,
        regenerate=args.regenerate,
    )
    validator.run_validation()

    # 결과에 따른 종료 코드
    if validator.report["data_quality"]["ready_for_backtest"]:
        logger.info("\n✓ 데이터 검증 완료 — 백테스트 실행 가능")
        sys.exit(0)
    else:
        logger.error("\n✗ 데이터 검증 실패 — 백테스트 실행 불가")
        sys.exit(1)


if __name__ == "__main__":
    main()
