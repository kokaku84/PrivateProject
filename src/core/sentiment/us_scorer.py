import json
import logging
from typing import Dict, Any, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)

class USSentimentScorer:
    """
    [Phase 1 - Sentiment Scoring Engine]
    미국장 데이터를 기반으로 Global Sentiment Index와 Sector Multiplier를 산출합니다.
    (Futures 30%, Volatility 20%, Sector Momentum 30%, News 20%)
    """
    def __init__(self):
        self.weights = {
            "futures": 0.30,
            "volatility": 0.20,
            "sector_momentum": 0.30,
            "news": 0.20
        }

    def _calc_futures_score(self, indices: Dict[str, Any]) -> float:
        """
        선물 지표(SPY_FUTURES, NQ_FUTURES)의 평균 수익률 기반 점수.
        Base 1.0 + (평균수익률 * Scale)
        """
        spy_pct = indices.get("SPY_FUTURES", {}).get("change_pct", 0.0)
        nq_pct = indices.get("NQ_FUTURES", {}).get("change_pct", 0.0)
        avg_pct = (spy_pct + nq_pct) / 2.0
        # Scale factor (e.g. 1% move roughly equals +0.05 score)
        return 1.0 + (avg_pct * 5.0)

    def _calc_volatility_score(self, indices: Dict[str, Any]) -> float:
        """
        VIX의 수익률의 역산 기반 점수.
        VIX 상승(변동성 확대) -> 점수 하락
        """
        vix_pct = indices.get("VIX", {}).get("change_pct", 0.0)
        # Base 1.0 - (VIX상승률 * Scale). VIX moves up ~3x SPY goes down usually.
        return 1.0 - (vix_pct * 1.5)

    def _calc_sector_mom_score(self, sectors: Dict[str, Any], spy_pct: float) -> float:
        """
        주요 5개 ETF의 상승률이 SPY 대비 얼마나 강한가(상대 모멘텀)
        """
        total_relative = 0.0
        count = 0
        for data in sectors.values():
            pct = data.get("change_pct", 0.0)
            total_relative += (pct - spy_pct)
            count += 1
            
        avg_relative = total_relative / count if count > 0 else 0.0
        return 1.0 + (avg_relative * 5.0)

    def _calc_news_score(self, headlines: list) -> float:
        """
        단순 Mock NLP: 'rally', 'positive', 'beat' 등 긍정 단어와
        'cooling', 'hold' 등 중립/긍정, 'worry', 'drop', 'crash' 부정 단어 검색
        """
        score = 1.0
        positive_words = ['rally', 'positive', 'beat', 'growth', 'up', 'surge']
        negative_words = ['drop', 'crash', 'worry', 'fear', 'down', 'selloff', 'inflation']
        
        for h in headlines:
            text = h.get("title", "").lower()
            if any(w in text for w in positive_words):
                score += 0.02
            if any(w in text for w in negative_words):
                score -= 0.02
        return score

    def calculate(self, *args, **kwargs) -> Tuple[float, Dict[str, float]]:
        """
        Neutered — returns neutral global index with no ETF multipliers.
        Individual US ticker scoring is disabled for KRX-only day trading.
        The KR universe is built exclusively from 6-digit KRX codes.
        """
        logger.debug("[US_Scorer] Neutered — returning neutral (1.0, {})")
        return 1.0, {}

if __name__ == "__main__":
    from src.config.settings import DATA_DIR
    import glob
    # Test with most recent file
    files = sorted(glob.glob(str(DATA_DIR / "us_sentiment_raw_*.json")))
    if files:
        scorer = USSentimentScorer()
        g_idx, s_mults = scorer.calculate(Path(files[-1]))
        print(f"Global: {g_idx}")
        print(f"Sectors: {s_mults}")
