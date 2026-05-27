import logging
from typing import Dict, Tuple

logger = logging.getLogger(__name__)

# US ETF ticker → KR sector label(s)
# KR sector labels MUST match KR_SECTOR_MAP keys in settings.py.
# One ETF may map to multiple KR sectors (same multiplier applied to all).
_US_ETF_TO_KR: Dict[str, list] = {
    # ── Original core ────────────────────────────────────────────────────────
    # ── Tier 1 (12개) ────────────────────────────────────────────────────────
    "SOXX": ["SEMICONDUCTOR"],      # Philadelphia Semiconductor ETF
    "XLK":  ["AI_PLATFORM"],        # Technology → 네이버/카카오 (PLATFORM 섹터 해체됨)
    "ARKK": ["BATTERY"],            # ARK Innovation → 삼성SDI/LG에너지/에코프로BM
    "XLE":  ["ENERGY"],             # Energy Select Sector → SK이노베이션/S-Oil
    "XLF":  ["FINANCE"],            # Financials → KB금융/신한/하나/우리
    "XLV":  ["BIO"],                # Health Care → 셀트리온/삼성바이오/한미약품
    "XLC":  ["ENTERTAINMENT"],      # Communication Services → K-pop/HYBE/SM (PLATFORM 해체)
    "XLY":  ["AUTOMOBILE"],         # Consumer Discretionary → 현대차/기아/HL만도
    "ITA":  ["DEFENSE"],            # iShares Aerospace & Defense → 한화/KAI/LIG넥스원
    "VNQ":  ["REIT"],               # Vanguard Real Estate → 맥쿼리인프라/ESR켄달스퀘어
    "XLU":  ["UTILITIES"],          # Utilities Select Sector → 한국전력/가스공사/KT/SKT
    "XLP":  ["CONSUMER_STAPLES"],   # Consumer Staples → CJ제일제당/KT&G/이마트
    # ── Tier 2 (3개, β 낮음) ─────────────────────────────────────────────────
    "IGV":  ["SOFTWARE"],           # iShares Expanded Tech-Software → 크래프톤/NCSoft/넷마블
    "ROBO": ["ROBOT_AI_HW"],        # ROBO Global Robotics → 레인보우로보틱스/두산로보틱스
    "BDRY": ["SHIPBUILDING"],       # Breakwave Dry Bulk Shipping → HD현대중공업/삼성중공업
}


class USKRBridge:
    """
    [Phase 2 - US to Korea Sector Bridge]

    Translates per-ETF multipliers from USSentimentScorer into per-KR-sector
    multipliers consumed by GlobalMarketContext.get_kr_multiplier().

    KR sector labels produced here MUST match KR_SECTOR_MAP in settings.py.
    Any mismatch causes strategies to fall back to kr_multiplier=1.0,
    effectively nullifying the US sentiment signal for those sectors.
    """

    def bridge(
        self, global_idx: float, us_mults: Dict[str, float]
    ) -> Tuple[float, Dict[str, float]]:
        """
        Map US ETF multipliers to KR sector multipliers.

        Args:
            global_idx: overall US sentiment index from USSentimentScorer
            us_mults:   {ETF_ticker: multiplier} e.g. {"SOXX": 1.05, "XLK": 1.02}

        Returns:
            (global_idx, kr_mults) where kr_mults keys match KR_SECTOR_MAP.
        """
        kr_mults: Dict[str, float] = {}
        for us_etf, kr_sectors in _US_ETF_TO_KR.items():
            mult = us_mults.get(us_etf)
            if mult is None:
                continue
            for kr_sector in kr_sectors:
                kr_mults[kr_sector] = mult
                logger.info(
                    f"[SentimentBridge] US {us_etf} -> KR_{kr_sector} "
                    f"multiplier={mult:.3f}"
                )

        mapped = len(kr_mults)
        unmapped_etfs = [e for e in us_mults if e not in _US_ETF_TO_KR]
        logger.info(
            f"[SentimentBridge] {mapped} KR sectors mapped.  "
            f"GlobalIndex={global_idx:.3f}.  "
            f"Unmapped ETFs (no KR equiv): {unmapped_etfs}"
        )
        return global_idx, kr_mults


bridge_engine = USKRBridge()
