"""
[STEP 3] Korea Sector Mapper

Translates normalized US sector sentiment scores into Korean sector scores
using a fixed sector equivalence table.

Original mapping (5 sectors):
    US_SEMICONDUCTOR  -> KOREA_SEMICONDUCTOR
    US_AI_TECH        -> KOREA_AI_PLATFORM
    US_EV             -> KOREA_BATTERY
    US_ENERGY         -> KOREA_ENERGY
    US_PLATFORM       -> KOREA_PLATFORM  (XLF "FINANCIALS" was mislabeled PLATFORM)

Expansion mapping (8 sectors):
    US_FINANCIALS     -> KOREA_FINANCE      (XLF → value-up banking plays)
    US_HEALTHCARE     -> KOREA_BIO          (XLV → pharma/biologics)
    US_COMMUNICATION  -> KOREA_ENTERTAINMENT (XLC → K-pop/media/drama)
    US_CONSUMER       -> KOREA_AUTOMOBILE   (XLY → Hyundai/Kia demand proxy)
    US_DEFENSE_US     -> KOREA_DEFENSE      (ITA → Hanwha/KAI on US orders)
    US_SOFTWARE       -> KOREA_SOFTWARE     (pass-through for game/SW sentiment)
    US_SHIPBUILDING   -> KOREA_SHIPBUILDING (pass-through; no direct US ETF)

New mapping (3 sectors):
    US_REAL_ESTATE    -> KOREA_REIT         (VNQ → 맥쿼리인프라/ESR켄달스퀘어, 금리역상관)
    US_UTILITIES      -> KOREA_UTILITIES    (XLU → 한국전력/가스공사, 금리 민감)
    US_CONSUMER_STAPLES -> KOREA_CONSUMER_STAPLES (XLP → CJ제일제당/KT&G/이마트, 방어적)

Fallback: unmapped US sector labels are passed through unchanged.
This prevents crashes when new ETFs are added to us_sector_engine.py before
a corresponding Korea mapping is defined.
"""

from typing import Dict
from src.utils.logger import logger


# US sector label -> Korean sector label
# Keys must match ETF_SECTOR_MAP values in us_sector_engine.py.
# Values must match KR_SECTOR_MAP sector keys in settings.py.
US_TO_KOREA: Dict[str, str] = {
    # ── Tier 1 (12개) ────────────────────────────────────────────────────────
    "SEMICONDUCTOR":   "SEMICONDUCTOR",   # SOXX → 삼성전자/SK하이닉스
    "AI_TECH":         "AI_PLATFORM",     # XLK (구 레이블 호환)
    "EV":              "BATTERY",         # ARKK (구 레이블 호환)
    "ENERGY":          "ENERGY",          # XLE → S-Oil/SK이노베이션
    "FINANCIALS":      "FINANCE",         # XLF → KB금융/신한/하나/우리
    "HEALTHCARE":      "BIO",             # XLV → 셀트리온/삼성바이오
    "COMMUNICATION":   "ENTERTAINMENT",   # XLC → HYBE/JYP/YG
    "CONSUMER":        "AUTOMOBILE",      # XLY → 현대차/기아
    "DEFENSE_US":      "DEFENSE",         # ITA → 한화에어로스페이스/KAI
    "REAL_ESTATE":     "REIT",            # VNQ → 맥쿼리인프라/ESR켄달스퀘어
    "UTILITIES":       "UTILITIES",       # XLU → 한국전력/가스공사/KT/SKT
    "CONSUMER_STAPLES":"CONSUMER_STAPLES",# XLP → CJ제일제당/KT&G/이마트
    # ── Tier 2 (3개) ─────────────────────────────────────────────────────────
    "SOFTWARE":        "SOFTWARE",        # IGV → 크래프톤/NCSoft/넷마블
    "ROBOTICS":        "ROBOT_AI_HW",     # ROBO → 레인보우로보틱스/두산로보틱스
    "SHIPPING":        "SHIPBUILDING",    # BDRY → HD현대중공업/삼성중공업
    # PLATFORM, K_BEAUTY: 매핑 없음 — map() 결과에 포함되지 않음
}


class KoreaSectorMapper:
    """
    Maps US sector sentiment scores (0-1) to Korean sector sentiment scores.
    Unmapped US sectors are passed through with their original label.
    """

    def map(self, us_sector_scores: Dict[str, float]) -> Dict[str, float]:
        """
        Args:
            us_sector_scores: {"SEMICONDUCTOR": 0.72, "AI_TECH": 0.61, ...}
        Returns:
            {"SEMICONDUCTOR": 0.72, "AI_PLATFORM": 0.61, "BATTERY": 0.55, ...}
        """
        kr_scores: Dict[str, float] = {}

        for us_sector, score in us_sector_scores.items():
            kr_sector = US_TO_KOREA.get(us_sector, us_sector)
            kr_scores[kr_sector] = score
            logger.info(
                f"[SectorMapper] US_{us_sector} -> KOREA_{kr_sector} ({score:.3f})"
            )

        return kr_scores
