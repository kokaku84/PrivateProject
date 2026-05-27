"""
[STEP 2] US Sector Sentiment Engine

Converts US market ETF movements into absolute sector sentiment scores (0-1).

Formula per sector:
    raw = 0.5 * ETF_change + 0.3 * NASDAQ_momentum - 0.2 * VIX_change
    score = clip((raw + 5.0) / 10.0, 0.0, 1.0)

Absolute mapping: -5% → 0.0,  0% → 0.5,  +5% → 1.0
No min-max normalization — preserves absolute market direction.
  → 전체 시장 하락 시 전 섹터가 낮은 점수를 받음 (0.5 미만)
  → 가장 덜 빠진 섹터가 1.0을 받는 왜곡 없음
"""

from typing import Dict
from src.utils.logger import logger

# Absolute score range: raw scores in [-5%, +5%] map to [0, 1]
# Outside this range is clipped — handles extreme days (circuit breaker, crash)
_SCORE_RANGE_PCT = 5.0   # ±5% maps to the full [0, 1] window

# ETF ticker -> US sector label
# Core 5 (original) + 4 expansion ETFs bridging new KR sectors
ETF_SECTOR_MAP: Dict[str, str] = {
    # ── Original 5 ───────────────────────────────────────────────────────────
    "SOXX": "SEMICONDUCTOR",    # Philadelphia Semiconductor ETF
    "XLK":  "AI_TECH",          # Technology Select Sector → KR AI_PLATFORM/PLATFORM
    "ARKK": "EV",               # ARK Innovation → KR BATTERY proxy
    "XLE":  "ENERGY",           # Energy Select Sector ETF
    "XLF":  "FINANCIALS",       # Financials Select Sector → KR FINANCE
    # ── Expansion ETFs ───────────────────────────────────────────────────────
    "XLV":  "HEALTHCARE",       # Health Care Select Sector → KR BIO
    "XLC":  "COMMUNICATION",    # Communication Services → KR ENTERTAINMENT
    "XLY":  "CONSUMER",         # Consumer Discretionary → KR AUTOMOBILE
    "ITA":  "DEFENSE_US",       # iShares US Aerospace & Defense → KR DEFENSE
    # ── New sectors ──────────────────────────────────────────────────────────
    "VNQ":  "REAL_ESTATE",      # Vanguard Real Estate ETF → KR REIT (금리 민감)
    "XLU":  "UTILITIES",        # Utilities Select Sector → KR UTILITIES (한전/가스공사)
    "XLP":  "CONSUMER_STAPLES", # Consumer Staples Select Sector → KR CONSUMER_STAPLES
    # ── Tier 2 (β 낮음, SectorRouter에서 신뢰도 축소) ────────────────────────
    "IGV":  "SOFTWARE",         # iShares Expanded Tech-Software → 크래프톤/NCSoft (β≈0.6)
    "ROBO": "ROBOTICS",         # ROBO Global Robotics & Automation → 레인보우로보틱스 (β≈0.5)
    "BDRY": "SHIPPING",         # Breakwave Dry Bulk Shipping ETF → 조선/해운 발주 proxy (β≈0.3)
}


class USSectorSentimentEngine:
    """
    Converts raw US market data (from USMarketCrawler) into
    per-sector sentiment scores in [0, 1] using absolute mapping.
    """

    def calculate(self, raw_data: dict) -> Dict[str, float]:
        """
        Args:
            raw_data: dict with keys "indices", "sectors", "headlines"
        Returns:
            {"SEMICONDUCTOR": 0.72, "AI_TECH": 0.61, "EV": 0.35, ...}
            0.5 = neutral (flat day), <0.5 = bearish, >0.5 = bullish
        """
        indices = raw_data.get("indices", {})
        sectors = raw_data.get("sectors", {})

        nq_change: float = indices.get("NQ_FUTURES", {}).get("change_pct", 0.0)
        vix_change: float = indices.get("VIX", {}).get("change_pct", 0.0)

        normalized: Dict[str, float] = {}
        raw_scores: Dict[str, float] = {}

        for etf_code, us_sector in ETF_SECTOR_MAP.items():
            etf_change = sectors.get(etf_code, {}).get("change_pct", 0.0)
            # Weighted composite: ETF most important, NQ gives macro direction, VIX is fear gauge
            raw = 0.5 * etf_change + 0.3 * nq_change - 0.2 * vix_change
            raw_scores[us_sector] = raw
            # Absolute mapping: -5% → 0.0,  0% → 0.5,  +5% → 1.0
            score = (raw + _SCORE_RANGE_PCT) / (2.0 * _SCORE_RANGE_PCT)
            normalized[us_sector] = max(0.0, min(1.0, score))

        for sector, score in sorted(normalized.items(), key=lambda x: -x[1]):
            logger.info(f"[USSentiment] {sector}: {score:.3f} (raw={raw_scores[sector]:+.5f})")

        return normalized
