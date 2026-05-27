"""
[GLOBAL MARKET CONTEXT]

Immutable snapshot of all precomputed market data for ONE trading cycle.
Built ONCE during the pre-market phase (Steps 1-5).
All AI strategy agents consume this context without any recomputation.

Correct build order (logged once per cycle):
  Step 1 : USMarketCrawler         -> raw data  (global_us_market_snapshot.json)
  Step 2 : USSectorSentimentEngine -> US sector scores  (us_sector_sentiment.json)
  Step 3 : KoreaSectorMapper       -> KR sector scores  (korea_sector_sentiment.json)
  Step 4 : Sector ranking          -> sorted sectors     (top_korea_sectors.json)
  Step 5 : KoreaMarketUniverse     -> tradable universe  (korea_universe.json)
  Step 6 : DataLoader              -> 30-day OHLCV per ticker
"""

import datetime
import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from src.config import settings
from src.utils.logger import logger


# ── Dataclass ─────────────────────────────────────────────────────────────────

@dataclass
class GlobalMarketContext:
    """
    Precomputed global market snapshot for one trading cycle.

    All fields are populated ONCE by GlobalContextBuilder.
    snapshot_timestamp uniquely identifies when this context was built —
    all data belongs to a single market snapshot (no mixed-time values).
    """

    # Step 2 output: normalized US sector sentiment scores (0-1)
    us_sector_scores: Dict[str, float] = field(default_factory=dict)

    # Step 3 output: normalized Korean sector sentiment scores (0-1) — raw ETF-based
    kr_sector_scores: Dict[str, float] = field(default_factory=dict)

    # 거래대금·신뢰도 보정된 micro 점수 (15개 섹터, 게이팅 후)
    # 키 없음 = US 신호 부재 (domestic-only 섹터) → entry_sector_s = -1.0 ML sentinel
    micro_sector_scores: Dict[str, float] = field(default_factory=dict)

    # 5개 매크로 그룹 가중평균 (TECH/GROWTH/CONTENT/DEFENSIVE/INDUSTRIAL)
    macro_sector_scores: Dict[str, float] = field(default_factory=dict)

    # Step 4 output: Korean sectors ranked best->worst
    top_kr_sectors: List[str] = field(default_factory=list)

    # Step 5 output: tradable universe  {sector: [ticker, ...]}
    korea_universe: Dict[str, List[str]] = field(default_factory=dict)

    # Step 6 output: 30-day OHLCV per ticker  {ticker: DataFrame}
    market_data: Dict[str, pd.DataFrame] = field(default_factory=dict)

    # Global US sentiment index (0.8 - 1.2)
    global_index: float = 1.0

    # Per-sector KR multipliers (for score adjustment inside strategies)
    kr_sector_multipliers: Dict[str, float] = field(default_factory=dict)

    # Unique snapshot ID — millisecond-resolution timestamp of when context was built.
    # All fields in this object belong to one atomic market snapshot.
    snapshot_timestamp: str = field(
        default_factory=lambda: datetime.datetime.now().strftime("%Y%m%d_%H%M%S%f")[:-3]
    )

    # Real scraped headlines from SentimentCrawler (Reddit, StockTwits, RSS).
    # Each item: {"source": str, "title": str}.  Empty list if crawl failed.
    # Injected into LLM prompts as grounding evidence to prevent hallucinations.
    recent_headlines: List[dict] = field(default_factory=list)

    # Community sentiment score (0-1) derived from Reddit r/wallstreetbets,
    # r/stocks and StockTwits trending posts — VADER-lite keyword scoring.
    # 0.5 = neutral, >0.5 = bullish community, <0.5 = bearish community.
    # EmotionalAI uses this as `news_hype` factor (replaces global_index proxy).
    community_sentiment: float = 0.5

    # ── 보조지표 캐시 (indicators.compute_all 결과) ────────────────────────────
    # Pipeline Step 1 완료 직후 사전 계산 → 모든 전략이 공유 (중복 계산 방지).
    # {ticker: {"rsi14": float, "cci14": float, "atr_pct": float, ...}}
    indicator_cache: Dict[str, dict] = field(default_factory=dict)

    # ── 주봉 OHLCV (weekly_loader 결과) ───────────────────────────────────────
    # yfinance interval='1wk' 2년치, 전주까지 슬라이싱 (look-ahead bias 방지).
    # SwingAI 주봉 MA13 정렬 필터에 사용.
    # {ticker: DataFrame[open, high, low, close, volume]}
    weekly_data: Dict[str, pd.DataFrame] = field(default_factory=dict)

    # ── 펀더멘털 데이터 (fundamental_cache 결과) ─────────────────────────────
    # pykrx PER/PBR/EPS 일별 캐시.  StatisticalAI PER>40 게이트에 사용.
    # {ticker: {"per": float, "pbr": float, "eps": float}}
    fundamental_data: Dict[str, dict] = field(default_factory=dict)

    # ── VIX Proxy (VKOSPI or realized vol) ────────────────────────────────
    # VKOSPI(^VKOSPI) 또는 KOSPI 10일 실현변동성 × √252 (연환산).
    # SwingAI 변동성 리스크 게이트에 사용.
    # 정상 = 15-20, 상승 = 20-25, 공포 = 25-35, 극단 = 35+
    vix_proxy: float = 20.0

    # ── KOSPI proxy 수익률 (유니버스 평균) ────────────────────────────────────
    # pipeline Step 1 완료 후 주입. None = 데이터 부족(<21 거래일) or 미계산.
    # SwingAI KOSPI 레짐 재분류(BULL→SIDEWAYS)에만 사용.
    # iloc[-1]=전날종가 기준 → look-ahead 없음.
    market_20d_return: Optional[float] = None

    # ── Environmental signals (P1 emotional research, 2026-05-15) ─────────────
    # All fetched from yfinance once per cycle in pipeline.py.
    # None = data unavailable → EmotionalAI regime classifier returns NEUTRAL (safe fallback).
    vix_level:           Optional[float] = None  # CBOE VIX close (yfinance ^VIX)
    vix_delta_1d:        Optional[float] = None  # VIX change vs prior day
    usdkrw_level:        Optional[float] = None  # USD/KRW (yfinance KRW=X)
    usdkrw_delta_1d:     Optional[float] = None  # USDKRW change vs prior day
    us10y_level:         Optional[float] = None  # US 10Y yield (yfinance ^TNX)
    us10y_delta_bp:      Optional[float] = None  # ^TNX change × 100 (bp)
    nvda_overnight_ret:  Optional[float] = None  # NVDA overnight return (close-to-close)
    usdjpy_delta_1d_pct: Optional[float] = None  # USD/JPY 1-day % change (yen carry unwind signal)
    market_retail_intensity:  Optional[float] = None  # Sum(retail_net) / Sum(market_cap), signed
    market_foreign_intensity: Optional[float] = None  # Sum(foreign_net) / Sum(market_cap), signed

    # ── Convenience accessors ──────────────────────────────────────────────────

    @property
    def all_tickers(self) -> List[str]:
        """All tickers in the universe, ordered by sector rank."""
        tickers: List[str] = []
        seen: set = set()
        for sector in self.top_kr_sectors:
            for ticker in self.korea_universe.get(sector, []):
                if ticker not in seen:
                    tickers.append(ticker)
                    seen.add(ticker)
        return tickers

    def get_sector_for(self, ticker: str) -> str:
        """Ticker -> KR sector label."""
        return settings.KR_SECTOR_MAP.get(ticker, "UNKNOWN")

    def get_sector_sentiment(self, ticker: str) -> float:
        """KR sector sentiment score for a ticker (0-1). Defaults to 0.5."""
        return self.kr_sector_scores.get(self.get_sector_for(ticker), 0.5)

    def get_micro_sector_sentiment(self, ticker: str) -> float:
        """
        거래대금·신뢰도 보정된 micro 점수 (0-1). EmotionalAI용.
        US 신호 없는 섹터(domestic-only)는 0.5 반환 — pipeline에서 -1.0 ML sentinel 처리.
        """
        return self.micro_sector_scores.get(self.get_sector_for(ticker), 0.5)

    def get_macro_sector_sentiment(self, macro_group: str) -> float:
        """매크로 그룹 점수 (0-1). 그룹: TECH/GROWTH/CONTENT/DEFENSIVE/INDUSTRIAL."""
        return self.macro_sector_scores.get(macro_group, 0.5)

    def get_kr_multiplier(self, ticker: str) -> float:
        """KR sector score-adjustment multiplier for a ticker. Defaults to 1.0."""
        return float(self.kr_sector_multipliers.get(self.get_sector_for(ticker), 1.0))

    # ── 펀더멘털 헬퍼 ─────────────────────────────────────────────────────────

    def is_quality_stock(self, ticker: str) -> bool:
        """ROE/D/E/NPM 품질 게이트. 데이터 없으면 True(중립)."""
        from src.data.fundamental_cache import is_quality_stock as _qs
        return _qs(self.fundamental_data.get(ticker, {}))

    def get_roe(self, ticker: str) -> Optional[float]:
        """ROE(%) 반환. 미수집 시 None."""
        return self.fundamental_data.get(ticker, {}).get("roe")

    def get_debt_ratio(self, ticker: str) -> Optional[float]:
        """부채비율 D/E(%) 반환. 미수집 시 None."""
        return self.fundamental_data.get(ticker, {}).get("debt_equity")

    def get_profit_margin(self, ticker: str) -> Optional[float]:
        """순이익률(%) 반환. 미수집 시 None."""
        return self.fundamental_data.get(ticker, {}).get("net_profit_margin")

    def get_dividend_yield(self, ticker: str) -> float:
        """배당수익률(%) 반환. 미수집 시 0.0."""
        return float(self.fundamental_data.get(ticker, {}).get("dividend_yield", 0.0))

    def is_valid(self) -> bool:
        """True when context was successfully built (non-empty universe)."""
        return bool(self.kr_sector_scores and self.korea_universe)

    def format_headlines_for_prompt(self, max_items: int = 8) -> str:
        """
        Format recent_headlines as a compact string for LLM prompt injection.

        Example:
            [Reddit/wallstreetbets] NVDA looking heavily overbought...
            [Yahoo Finance RSS] Fed holds rates; market surges on relief rally

        Returns a placeholder when no headlines are available so the LLM
        knows evidence is missing rather than hallucinating real events.
        """
        if not self.recent_headlines:
            return "(No real-time market data available for this session)"
        lines = []
        for h in self.recent_headlines[:max_items]:
            source = h.get("source", "Unknown")
            title  = h.get("title", "")
            if title:
                lines.append(f"[{source}] {title}")
        return "\n".join(lines) if lines else "(No real-time market data available)"


# ── Builder ───────────────────────────────────────────────────────────────────

class GlobalContextBuilder:
    """
    Orchestrates Steps 2-6 of the Global Market Context build.

    Step 1 (raw data crawl) is handled by the caller before invoking build().
    Saves intermediate JSON files to DATA_DIR for audit / caching.

    Pass pre-computed us_sector_scores to skip Step 2 (avoids double computation
    when SentimentPipelineEngine has already run USSectorSentimentEngine).

    Log policy (TASK 5):
      - One summary line per phase, never one line per ticker/sector.
      - Detailed rankings collapsed into a single ranked list string.
    """

    TOP_N_SECTORS = 3   # how many top KR sectors to include in universe

    def __init__(self):
        pass

    def build(
        self,
        raw_data: dict,
        global_index: float,
        kr_sector_multipliers: Dict[str, float],
        recent_headlines: Optional[List[dict]] = None,
        community_sentiment: float = 0.5,
    ) -> "GlobalMarketContext":
        """
        Args:
            raw_data: dict from USMarketCrawler (already saved to disk).
                      Must include drill_down_result when a trending ticker
                      was discovered — Step 2b enforces its priority.
            global_index: overall US sentiment index from USSentimentScorer
            kr_sector_multipliers: per-sector KR multipliers from USKRBridge
            recent_headlines: scraped headlines from SentimentCrawler for LLM grounding

        Returns:
            Fully populated GlobalMarketContext
        """
        # ── Step 2: US Sector Sentiment — always computed live ─────────────────
        # Cache-free: us_sector_scores are never pre-passed so that Step 2b can
        # apply the drill_down_result to the FRESH ETF scores every session.
        from src.core.sentiment.us_sector_engine import USSectorSentimentEngine
        us_sector_scores = USSectorSentimentEngine().calculate(raw_data)
        logger.info(
            f"[GlobalContext] Step 2 — USSentiment: live ({len(us_sector_scores)} sectors)"
        )

        # ── Step 2b: Drill-down override — ALPHA SIGNAL takes priority ─────────
        # If USMarketCrawler discovered a trending ticker, its drill_down_result
        # is the highest-conviction signal available.  ETF-based normalization
        # can produce misleading extremes (XLE=1.0 simply because it outperformed
        # the other 4 ETFs that day).  The drill-down uses real community + news
        # data for the SPECIFIC trending ticker; it must dominate sector ranking.
        #
        # Guarantee: injected score > current maximum → drill-down sector is #1.
        drill_down = raw_data.get("drill_down_result")
        if drill_down and drill_down.get("final_score") is not None:
            dd_us_sector  = drill_down.get("us_sector", "")
            dd_final_score = float(drill_down["final_score"])
            dd_ticker      = drill_down.get("ticker", "?")
            if dd_us_sector:
                current_top = max(us_sector_scores.values(), default=0.0)
                injected    = round(max(dd_final_score, current_top + 0.01), 4)
                old_score   = us_sector_scores.get(dd_us_sector, "absent")
                # Shallow copy — never mutate the cached dict passed by pipeline
                us_sector_scores = dict(us_sector_scores)
                us_sector_scores[dd_us_sector] = injected
                logger.info(
                    f"[GlobalContext] Step 2b — DrillDown OVERRIDE: "
                    f"{dd_ticker} → {dd_us_sector}  "
                    f"ETF_cached={old_score}  DrillDown={dd_final_score:.3f}  "
                    f"injected={injected:.3f}  ← sector is now #1"
                )
            else:
                logger.warning(
                    f"[GlobalContext] Step 2b — drill_down_result present "
                    f"(ticker={dd_ticker}) but us_sector is empty — skipping override."
                )
        self._save("us_sector_sentiment.json", us_sector_scores)

        # ── Step 3: Korea Sector Mapping ───────────────────────────────────────
        from src.core.sentiment.korea_sector_mapper import KoreaSectorMapper
        kr_sector_scores = KoreaSectorMapper().map(us_sector_scores)
        self._save("korea_sector_sentiment.json", kr_sector_scores)
        logger.info(
            f"[GlobalContext] Step 3 — SectorMapper: {len(kr_sector_scores)} KR sectors mapped"
        )

        # ── Step 4: Korea Sector Ranking ───────────────────────────────────────
        sorted_sectors = sorted(kr_sector_scores.items(), key=lambda x: x[1], reverse=True)
        top_kr_sectors = [s for s, _ in sorted_sectors]
        self._save("top_korea_sectors.json", {s: v for s, v in sorted_sectors})

        rank_summary = " | ".join(
            f"#{i} {s}({v:.2f})" for i, (s, v) in enumerate(sorted_sectors, 1)
        )
        logger.info(f"[GlobalContext] Step 4 — SectorRank: {rank_summary}")

        # ── Step 5: Korea Universe Builder ────────────────────────────────────
        from src.data.loaders.korea_universe import KoreaMarketUniverse
        universe_obj = KoreaMarketUniverse()
        korea_universe: Dict[str, List[str]] = {}
        for sector in top_kr_sectors[: self.TOP_N_SECTORS]:
            tickers = universe_obj.get_tickers_for_sector(sector)
            if tickers:
                korea_universe[sector] = tickers
        self._save("korea_universe.json", korea_universe)

        total_tickers = sum(len(v) for v in korea_universe.values())
        universe_summary = " | ".join(
            f"{s}({len(ts)})" for s, ts in korea_universe.items()
        )
        logger.info(
            f"[GlobalContext] Step 5 — UniverseSelector: "
            f"{total_tickers} tickers across {len(korea_universe)} sectors "
            f"[ {universe_summary} ]"
        )

        # ── Step 6: Market data (OHLCV) for all universe tickers ──────────────
        from src.data.loaders.krx_loader import data_loader
        all_tickers = [t for ts in korea_universe.values() for t in ts]
        market_data = data_loader.build_for_tickers(all_tickers)
        logger.info(
            f"[GlobalContext] Step 6 — DataLoader: "
            f"{len(market_data)} ticker OHLCV series loaded"
        )

        # ── Step 6b: SectorRouter — 거래대금 게이팅 + Tier2 신뢰도 + macro 집계 ──
        from src.core.sentiment.sector_router import sector_router
        ticker_to_sector: Dict[str, str] = dict(settings.KR_SECTOR_MAP)
        micro_sector_scores, macro_sector_scores = sector_router.resolve(
            sector_scores    = kr_sector_scores,
            market_data      = market_data,
            ticker_to_sector = ticker_to_sector,
        )
        logger.info(
            f"[GlobalContext] Step 6b — SectorRouter: "
            f"micro={len(micro_sector_scores)} sectors, "
            f"macro={list(macro_sector_scores.keys())}"
        )

        ctx = GlobalMarketContext(
            us_sector_scores     = us_sector_scores,
            kr_sector_scores     = kr_sector_scores,
            micro_sector_scores  = micro_sector_scores,
            macro_sector_scores  = macro_sector_scores,
            top_kr_sectors       = top_kr_sectors,
            korea_universe       = korea_universe,
            market_data          = market_data,
            global_index         = global_index,
            kr_sector_multipliers= kr_sector_multipliers,
            recent_headlines     = recent_headlines or [],
            community_sentiment  = community_sentiment,
        )
        logger.debug(
            f"[GlobalContext] built — "
            f"snapshot={ctx.snapshot_timestamp} | "
            f"GlobalIndex={global_index:.3f} | "
            f"Sectors={len(kr_sector_scores)} | "
            f"Tickers={len(market_data)}"
        )
        return ctx

    @staticmethod
    def _save(filename: str, data: dict) -> None:
        from src.utils.output_dir import DailyOutputDir
        path = DailyOutputDir.get("context") / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
