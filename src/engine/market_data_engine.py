"""
MarketDataEngine — Layer 1 of the trading pipeline.

Responsible for ONE thing: providing market data to the rest of the system.
No signals. No decisions. No opinions.

Provides:
    refresh(session)            → (market_data, global_ctx)
    get_current_prices(data)    → {ticker: float}
    universe                    → List[str]

Data source: yfinance (live KRX data via DataLoader, ticker + ".KS" suffix).
Tickers that fail to fetch are skipped — no mock fallback.

GlobalMarketContext is built here from the loaded data.
Strategies receive it via AITrader.generate_signals(context=...).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from src.config import settings
from src.core.global_context import GlobalMarketContext
from src.utils.logger import logger


# ---------------------------------------------------------------------------
# Universe definition (the stocks the engine trades)
# ---------------------------------------------------------------------------

# Strict KRX guard — only 6-digit numeric tickers are valid
_KRX_RE = re.compile(r"^\d{6}$")

# Default universe: all KRX tickers in KR_SECTOR_MAP
_DEFAULT_UNIVERSE: List[str] = [
    t for t in settings.KR_SECTOR_MAP
    if _KRX_RE.match(t)   # blocks US tickers (NVDA, AAPL, etc.) at universe level
]


class MarketDataEngine:
    """
    Layer 1: Market data provider.

    Fetches OHLCV data for all universe tickers and builds a GlobalMarketContext
    that strategies can read without touching the network themselves.

    The engine is stateful — call refresh() at the start of each session to
    update the internal data snapshot.  All other components read from this
    snapshot; they never call the network directly.

    Usage:
        mde = MarketDataEngine()
        market_data, ctx = mde.refresh("MORNING")
        prices = mde.get_current_prices(market_data)
    """

    def __init__(
        self,
        universe: Optional[List[str]] = None,
    ):
        from src.data.loaders.krx_loader import DataLoader
        self._loader = DataLoader()

        # ── Dynamic universe builder ───────────────────────────────────────────
        # universe 직접 주입 시(테스트 등) 그대로 사용
        # 기본값: 네이버 거래량 상위 150개 동적 다운로드
        if universe is not None:
            self._universe = list(universe)
            self._universe_builder = None
        else:
            try:
                from src.data.dynamic_universe import DynamicUniverseBuilder
                self._universe_builder = DynamicUniverseBuilder()
                self._universe = list(_DEFAULT_UNIVERSE)  # placeholder — rebuilt on first refresh()
                logger.info("[MarketDataEngine] DynamicUniverseBuilder wired (naver mode)")
            except Exception as exc:
                logger.warning(f"[MarketDataEngine] DynamicUniverseBuilder unavailable: {exc}")
                self._universe = list(_DEFAULT_UNIVERSE)
                self._universe_builder = None

        # Sentiment pipeline
        self._sentiment_engine = None
        try:
            from src.core.sentiment.pipeline import SentimentPipelineEngine
            self._sentiment_engine = SentimentPipelineEngine()
            logger.info("[MarketDataEngine] SentimentPipelineEngine wired (real mode)")
        except Exception as exc:
            logger.warning(
                f"[MarketDataEngine] SentimentPipelineEngine unavailable: {exc} "
                f"— falling back to price-momentum context"
            )

        # Latest snapshot (populated by refresh())
        self._market_data: Dict[str, pd.DataFrame] = {}
        self._global_ctx:  Optional[GlobalMarketContext] = None

        # LiveRadar 결과 캐시 — refresh("AFTERNOON")에서 채워짐
        self._last_radar_result: Dict[str, Set[str]] = {}

        logger.info(
            f"[MarketDataEngine] Ready — {len(self._universe)} tickers | real_data=ON"
        )

    # ── Primary interface ──────────────────────────────────────────────────────

    def refresh(self, session: str = "MORNING") -> Tuple[Dict[str, pd.DataFrame], GlobalMarketContext]:
        """
        Fetch/update market data for the current session.

        Returns:
            market_data  — {ticker: OHLCV DataFrame}
            global_ctx   — GlobalMarketContext for AI strategy injection

        The full sentiment pipeline runs first:
            USMarketCrawler → SentimentCrawler → DualTrackSentimentEngine
            → GlobalContextBuilder → GlobalMarketContext (with real sentiment scores)
        The OHLCV DataFrames are then injected into that context so strategies
        have both sentiment data AND price history.

        """
        logger.info(f"[MarketDataEngine] Refreshing data for {session} session...")

        # ── Step 0a: MORNING — 동적 유니버스 재구성 (Naver → static) ──
        _prev_gidx = self._global_ctx.global_index if self._global_ctx is not None else 0.60
        if self._universe_builder is not None:
            try:
                _built = self._universe_builder.build(
                    top_n=150, global_index=_prev_gidx
                )
                if _built:
                    self._universe = _built
                    logger.info(
                        f"[MarketDataEngine] 동적 유니버스 재구성 완료 — "
                        f"{len(self._universe)}종목 (global_index={_prev_gidx:.3f})"
                    )
                else:
                    # build()가 빈 리스트를 반환한 경우 — 직접 Naver 스크래핑
                    logger.warning("[MarketDataEngine] DynamicUniverseBuilder 결과 없음 — 직접 Naver 스크래핑")
                    _scraped = self._scrape_naver_top_volume(150)
                    if _scraped:
                        self._universe = _scraped
                        logger.info(f"[MarketDataEngine] 직접 Naver 스크래핑 완료 — {len(self._universe)}종목")
            except Exception as exc:
                logger.warning(f"[MarketDataEngine] 동적 유니버스 실패: {exc} — 직접 Naver 스크래핑 시도")
                _scraped = self._scrape_naver_top_volume(150)
                if _scraped:
                    self._universe = _scraped
                    logger.info(f"[MarketDataEngine] 직접 Naver 스크래핑 완료 — {len(self._universe)}종목")
        elif len(self._universe) <= 48:
            # universe_builder 없이 48개 기본값에 갇혀있을 때 직접 스크래핑
            logger.warning("[MarketDataEngine] universe_builder 없음 — 직접 Naver 스크래핑 시도")
            _scraped = self._scrape_naver_top_volume(150)
            if _scraped:
                self._universe = _scraped
                logger.info(f"[MarketDataEngine] 직접 Naver 스크래핑 완료 — {len(self._universe)}종목")

        # ── Step 0b: AFTERNOON — LiveRadar로 유니버스 확장 (라이브 전용) ──────────
        # 백테스트 모드에서는 라이브 스크래핑 금지 — 정적 유니버스 유지
        from src.config.settings import BACKTEST_DATE as _BD_step0b
        if session == "AFTERNOON" and _BD_step0b is None:
            self._last_radar_result = self._fetch_and_expand_radar()

        # ── Step 1: OHLCV 수집 (yfinance — live only) ────────────────────────────
        self._market_data = self._loader.build_for_tickers(self._universe)

        # Step 2: Build GlobalMarketContext
        if self._sentiment_engine is not None:
            # Real mode — run the full US→KR sentiment pipeline
            # fetch_and_calculate_prep_session() is TTL-guarded (10 min) so
            # calling it on MORNING and AFTERNOON is safe — second call is a no-op.
            logger.info(
                "[MarketDataEngine] Running sentiment pipeline "
                "(USMarketCrawler → DualTrack → GlobalContext)..."
            )
            try:
                self._sentiment_engine.fetch_and_calculate_prep_session()
                ctx = self._sentiment_engine.build_global_context()
                if ctx is not None:
                    # Inject OHLCV DataFrames — context was built without price data
                    ctx.market_data = self._market_data
                    self._global_ctx = ctx
                    logger.info(
                        f"[MarketDataEngine] Sentiment context ready — "
                        f"global_index={ctx.global_index:.3f} | "
                        f"top_sectors={ctx.top_kr_sectors[:3]} | "
                        f"headlines={len(ctx.recent_headlines)}"
                    )
                else:
                    logger.warning(
                        "[MarketDataEngine] Sentiment pipeline returned None "
                        "— falling back to price-momentum context"
                    )
                    self._global_ctx = self._build_context(self._market_data)
            except Exception as exc:
                logger.error(
                    f"[MarketDataEngine] Sentiment pipeline failed: {exc} "
                    f"— falling back to price-momentum context"
                )
                self._global_ctx = self._build_context(self._market_data)
        else:
            # Mock / offline mode — derive sentiment proxy from price momentum
            self._global_ctx = self._build_context(self._market_data)

        logger.info(
            f"[MarketDataEngine] Snapshot ready — "
            f"{len(self._market_data)} tickers | "
            f"global_index={self._global_ctx.global_index:.3f}"
        )
        return self._market_data, self._global_ctx

    def get_current_prices(
        self,
        market_data: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> Dict[str, float]:
        """
        Extract the latest close price for every ticker in market_data.
        Uses the internal snapshot if market_data is not provided.
        """
        data = market_data or self._market_data
        prices: Dict[str, float] = {}
        for ticker, df in data.items():
            if df is None or df.empty:
                continue
            for col in ("price", "close", "Close"):
                if col in df.columns:
                    val = float(df[col].iloc[-1])
                    if val > 0:
                        prices[ticker] = val
                        break
        return prices

    def get_today_opens(self) -> Dict[str, float]:
        """
        Return {ticker: today_open_price} captured by DataLoader during the last refresh().
        Only populated for tickers whose today-bar was present but not yet closed (장중).
        Used by the execution layer to fill MORNING BUY orders at today's open, not prev-close.
        """
        return self._loader.get_today_opens()

    def get_market_caps(self) -> Dict[str, float]:
        """
        Return {ticker: market_cap_krw} fetched via yfinance fast_info during last refresh().
        Used by universe_filter.filter_by_tier() for tier-based universe filtering.
        Falls back to empty dict if fast_info was unavailable (volume-based estimate kicks in).
        """
        return self._loader.get_market_caps()

    def fetch_additional(self, tickers: List[str]) -> Dict[str, pd.DataFrame]:
        """
        추가 종목 OHLCV 수집 — AFTERNOON LiveRadar 확장 시 사용.

        이미 로드된 market_data에 없는 신규 티커만 yfinance/mock으로 가져와 반환.
        내부 _market_data 스냅샷은 업데이트하지 않음 — 호출자가 직접 merge 한다.

        Args:
            tickers: 추가 조회할 KRX 6자리 코드 리스트

        Returns:
            {ticker: OHLCV DataFrame} — 실패한 티커는 포함되지 않음
        """
        if not tickers:
            return {}
        logger.info(f"[MarketDataEngine] 추가 종목 OHLCV 수집 — {len(tickers)}종목")
        extra = self._loader.build_for_tickers(tickers)
        self._market_data.update(extra)
        logger.info(f"[MarketDataEngine] 추가 수집 완료 — {len(extra)}종목 로드")
        return extra

    @property
    def universe(self) -> List[str]:
        return list(self._universe)

    @property
    def last_market_data(self) -> Dict[str, pd.DataFrame]:
        return self._market_data

    @property
    def last_context(self) -> Optional[GlobalMarketContext]:
        return self._global_ctx

    @property
    def last_radar_result(self) -> Dict[str, Set[str]]:
        """AFTERNOON LiveRadar 결과 캐시 — _step1b_live_radar()에서 재사용."""
        return self._last_radar_result

    # ── Universe helpers ───────────────────────────────────────────────────────

    def _scrape_naver_top_volume(self, top_n: int = 150) -> List[str]:
        """
        네이버 금융 거래대금 상위 종목 직접 스크래핑.

        MORNING 세션 유니버스 빌딩의 최후 fallback.
        DynamicUniverseBuilder 실패 시 이 메서드로 real HTTP 데이터를 확보.
          sosok=0 → KOSPI 거래대금 상위
          sosok=1 → KOSDAQ 거래대금 상위
        """
        try:
            import requests
        except ImportError:
            logger.warning("[MarketDataEngine] requests 미설치 — Naver 스크래핑 불가")
            return []

        _HDR = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": "https://finance.naver.com/",
            "Accept-Language": "ko-KR,ko;q=0.9",
        }
        result: List[str] = []
        seen: set = set()

        for sosok, market in ((0, "KOSPI"), (1, "KOSDAQ")):
            url = f"https://finance.naver.com/sise/sise_quant.naver?sosok={sosok}&page=1"
            try:
                resp = requests.get(url, headers=_HDR, timeout=10)
                resp.encoding = "euc-kr"
                codes = re.findall(r"code=(\d{6})", resp.text)
                added = 0
                for code in codes:
                    if _KRX_RE.match(code) and code not in seen:
                        result.append(code)
                        seen.add(code)
                        added += 1
                logger.info(f"[MarketDataEngine] Naver 거래대금 {market} → {added}종목")
                time.sleep(0.3)
            except Exception as exc:
                logger.warning(f"[MarketDataEngine] Naver 거래대금 {market} 실패: {exc}")

        logger.info(f"[MarketDataEngine] Naver 직접 스크래핑 합계 — {len(result)}종목")
        return result[:top_n]

    def _fetch_and_expand_radar(self) -> Dict[str, Set[str]]:
        """
        AFTERNOON 전용: LiveRadar 9개 URL 스크래핑 → 유니버스 확장.

        - fetch_all() 결과를 self._universe에 병합 (중복 제외)
        - 반환값을 self._last_radar_result에 저장 → _step1b_live_radar()에서 재사용
          (이중 HTTP 호출 방지)
        """
        try:
            from src.data.live_radar import LiveRadar
            _radar = LiveRadar(delay_sec=0.3)
            radar_result = _radar.fetch_all()

            _all_radar: Set[str] = set().union(*radar_result.values())
            _seen = set(self._universe)
            _new = [t for t in _all_radar if _KRX_RE.match(t) and t not in _seen]
            if _new:
                self._universe.extend(_new)
                logger.info(
                    f"[MarketDataEngine] AFTERNOON LiveRadar 유니버스 확장 "
                    f"+{len(_new)}종목 → 총 {len(self._universe)}종목"
                )
            else:
                logger.info("[MarketDataEngine] AFTERNOON LiveRadar — 신규 종목 없음 (기존 유니버스 유지)")
            return radar_result
        except Exception as exc:
            logger.warning(f"[MarketDataEngine] AFTERNOON LiveRadar 확장 실패: {exc}")
            return {}

    # ── Context builder ───────────────────────────────────────────────────────

    def _build_context(self, market_data: Dict[str, pd.DataFrame]) -> GlobalMarketContext:
        """
        Build a GlobalMarketContext from loaded market data.

        Fallback path when sentiment pipeline fails.
        Derives sector scores from price momentum within each sector.
        """
        # Group tickers by sector and compute average 5-day momentum as proxy
        sector_scores: Dict[str, float] = {}
        sector_tickers: Dict[str, List[str]] = {}

        for ticker, df in market_data.items():
            sector = settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN")
            sector_tickers.setdefault(sector, []).append(ticker)

        for sector, tickers in sector_tickers.items():
            momentums = []
            for t in tickers:
                df = market_data.get(t)
                if df is not None and len(df) >= 6:
                    prices = df.get("close", df.get("price", pd.Series()))
                    if len(prices) >= 6:
                        mom = float(prices.iloc[-1] / prices.iloc[-6] - 1.0)
                        momentums.append(mom)
            if momentums:
                raw_score = np.clip(np.mean(momentums) * 10.0 + 0.6, 0.3, 0.9)
                sector_scores[sector] = float(raw_score)
            else:
                sector_scores[sector] = 0.55  # neutral default

        # Rank sectors best → worst
        top_sectors = sorted(sector_scores, key=sector_scores.get, reverse=True)

        # Global index: average of all sector scores → scaled to 0.8–1.2
        avg_score = np.mean(list(sector_scores.values())) if sector_scores else 0.6
        global_index = float(np.clip(avg_score * 1.5 + 0.1, 0.80, 1.20))

        # KR multipliers: sector_score / 0.6 (neutral = 1.0)
        kr_multipliers = {
            sector: float(np.clip(score / 0.6, 0.5, 1.5))
            for sector, score in sector_scores.items()
        }

        return GlobalMarketContext(
            us_sector_scores       = sector_scores,   # proxy from price data
            kr_sector_scores       = sector_scores,
            top_kr_sectors         = top_sectors,
            korea_universe         = sector_tickers,
            market_data            = market_data,
            global_index           = global_index,
            kr_sector_multipliers  = kr_multipliers,
            snapshot_timestamp     = settings.get_snapshot_timestamp(),
        )

    def __repr__(self) -> str:
        n = len(self._market_data)
        return f"MarketDataEngine(tickers={len(self._universe)} | loaded={n})"
