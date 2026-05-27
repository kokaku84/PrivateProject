"""
SectorResolutionRouter — micro/macro 섹터 분리 및 거래대금 게이팅.

역할:
    1. micro_sector_scores (15개 ETF 직접 매핑) → 거래대금·신뢰도 보정
    2. micro_sector_scores → macro_sector_scores (5개 그룹) 집계
    3. Tier 2 섹터(SOFTWARE/ROBOT_AI_HW/SHIPBUILDING) 신뢰도 축소

게이팅 기준 (절대치 금지):
    - 당일 섹터 거래대금 / 섹터 20일 평균 비율 사용
    - 비율 < 0.40 → 0.5 방향 선형 수렴 (hard clamp 아님)
    - 전체 시장 저거래량 시에도 섹터 간 상대 신호 유지

ML 연계:
    - micro_sector_scores에 없는 섹터 → pipeline이 entry_sector_s = -1.0 처리
    - 이 모듈에서는 직접 -1.0 주입 안 함
"""

from __future__ import annotations

from typing import Dict, Optional, TYPE_CHECKING

from src.utils.logger import logger

if TYPE_CHECKING:
    import pandas as pd

# ── 매크로 그룹 매핑 (5개) ────────────────────────────────────────────────────

MICRO_TO_MACRO: Dict[str, str] = {
    "SEMICONDUCTOR": "TECH",    "AI_PLATFORM":     "TECH",
    "SOFTWARE":      "TECH",    "ROBOT_AI_HW":     "TECH",
    "BATTERY":       "GROWTH",  "AUTOMOBILE":      "GROWTH",  "SHIPBUILDING": "GROWTH",
    "ENTERTAINMENT": "CONTENT",
    "BIO":           "DEFENSIVE", "FINANCE":        "DEFENSIVE", "REIT":        "DEFENSIVE",
    "UTILITIES":     "DEFENSIVE", "CONSUMER_STAPLES":"DEFENSIVE",
    "ENERGY":        "INDUSTRIAL", "DEFENSE":       "INDUSTRIAL",
}

# ── Tier 2 신뢰도 (1.0 미만 → 0.5 방향 당김) ──────────────────────────────────

_SECTOR_SIGNAL_CONFIDENCE: Dict[str, float] = {
    # Tier 1: 1.0 (기본값, 생략)
    "SOFTWARE":    0.60,   # IGV: 한국 게임주와 β≈0.6
    "ROBOT_AI_HW": 0.50,   # ROBO: 소형주 비중, β≈0.5
    "SHIPBUILDING": 0.30,  # BDRY: 건화물 proxy, β≈0.3
}

# ── 거래대금 게이팅 임계치 ────────────────────────────────────────────────────

_VOLUME_GATE_RATIO = 0.40  # 당일 < 20일평균의 40% → 신호 약화


class SectorResolutionRouter:
    """
    Tier 1/2 섹터 신뢰도 + 거래대금 게이팅 → 보정된 micro/macro 점수 반환.

    사용 방법:
        router = SectorResolutionRouter()
        micro, macro = router.resolve(
            sector_scores   = ctx.kr_sector_scores,  # 15개 raw ETF-based scores
            market_data     = market_data,            # {ticker: OHLCV DataFrame}
            ticker_to_sector= ticker_sector_map,      # {ticker: sector}
        )
    """

    def resolve(
        self,
        sector_scores:    Dict[str, float],
        market_data:      Optional[Dict[str, "pd.DataFrame"]] = None,
        ticker_to_sector: Optional[Dict[str, str]] = None,
    ) -> tuple[Dict[str, float], Dict[str, float]]:
        """
        Args:
            sector_scores:    {sector: score [0,1]} — raw ETF 매핑 결과 (부재 = 키 없음)
            market_data:      {ticker: OHLCV DataFrame} — 거래대금 게이팅용 (선택)
            ticker_to_sector: {ticker: sector} — 섹터별 거래대금 집계용 (선택)

        Returns:
            (micro_scores, macro_scores)
            micro_scores: 거래대금·신뢰도 보정된 15개 섹터 점수
            macro_scores: 5개 매크로 그룹 가중평균
        """
        # 1단계: 거래대금 게이팅 + Tier2 신뢰도
        if market_data and ticker_to_sector:
            gated = self._apply_volume_gate(sector_scores, market_data, ticker_to_sector)
        else:
            gated = self._apply_confidence_only(sector_scores)

        # 2단계: macro 집계
        macro = self._aggregate_macro(gated)

        return gated, macro

    # ── 거래대금 게이팅 ────────────────────────────────────────────────────────

    def _apply_volume_gate(
        self,
        scores:           Dict[str, float],
        market_data:      Dict[str, "pd.DataFrame"],
        ticker_to_sector: Dict[str, str],
    ) -> Dict[str, float]:
        """
        섹터별 당일 거래대금 / 섹터 20일 평균 비율로 신호 강도 조정.

        절대 임계치(시장 전체 대비 %) 대신 섹터 자체 20일 평균 사용 이유:
        - 거래 절벽 시기에 전 섹터가 임계치 미달로 일괄 수렴되는 오작동 방지
        - 소외 섹터의 초기 급등 신호도 포착 가능
        """
        sector_today, sector_avg20 = self._calc_sector_volume_stats(market_data, ticker_to_sector)
        gated: Dict[str, float] = {}

        for sector, score in scores.items():
            conf = _SECTOR_SIGNAL_CONFIDENCE.get(sector, 1.0)

            today = sector_today.get(sector, 0.0)
            avg20 = sector_avg20.get(sector, 1.0)
            ratio = today / avg20 if avg20 > 0 else 1.0

            if ratio < _VOLUME_GATE_RATIO:
                # 비율 기반 선형 수렴: ratio=0 → 0.5, ratio=threshold → 원점수
                blend = ratio / _VOLUME_GATE_RATIO
                new_score = 0.5 + (score - 0.5) * blend * conf
                logger.info(
                    f"[SectorRouter] {sector} 거래대금 비율={ratio:.2f} "
                    f"(당일/20일avg) < {_VOLUME_GATE_RATIO} → 수렴 "
                    f"{score:.3f}→{new_score:.3f} conf={conf}"
                )
                gated[sector] = round(new_score, 4)
            elif conf < 1.0:
                # 거래대금 충분하나 Tier2 → 신뢰도만큼 0.5 방향 당김
                new_score = 0.5 + (score - 0.5) * conf
                logger.debug(
                    f"[SectorRouter] {sector} Tier2 신뢰도 축소 "
                    f"{score:.3f}→{new_score:.3f} (conf={conf})"
                )
                gated[sector] = round(new_score, 4)
            else:
                gated[sector] = score

        return gated

    def _apply_confidence_only(self, scores: Dict[str, float]) -> Dict[str, float]:
        """거래대금 데이터 없을 때 Tier2 신뢰도만 적용."""
        result: Dict[str, float] = {}
        for sector, score in scores.items():
            conf = _SECTOR_SIGNAL_CONFIDENCE.get(sector, 1.0)
            if conf < 1.0:
                result[sector] = round(0.5 + (score - 0.5) * conf, 4)
            else:
                result[sector] = score
        return result

    def _calc_sector_volume_stats(
        self,
        market_data:      Dict[str, "pd.DataFrame"],
        ticker_to_sector: Dict[str, str],
    ) -> tuple[Dict[str, float], Dict[str, float]]:
        """
        섹터별 당일 거래대금(volume × close) 합계 및 20일 평균 계산.
        """
        from collections import defaultdict
        sector_today: Dict[str, float] = defaultdict(float)
        sector_sum20: Dict[str, float] = defaultdict(float)
        sector_cnt:   Dict[str, int]   = defaultdict(int)

        for ticker, df in market_data.items():
            sector = ticker_to_sector.get(ticker)
            if sector is None or df is None or df.empty:
                continue

            # 당일 (마지막 행)
            try:
                last = df.iloc[-1]
                today_vol = float(last.get("volume", 0) or 0) * float(last.get("close", 0) or 0)
                sector_today[sector] += today_vol
            except Exception:
                pass

            # 20일 평균
            try:
                window = df.tail(20)
                if "volume" in window.columns and "close" in window.columns:
                    val = (window["volume"] * window["close"]).mean()
                    if val > 0:
                        sector_sum20[sector] += float(val)
                        sector_cnt[sector] += 1
            except Exception:
                pass

        sector_avg20 = {
            s: sector_sum20[s] / sector_cnt[s]
            for s in sector_sum20
            if sector_cnt[s] > 0
        }

        return dict(sector_today), sector_avg20

    # ── Macro 집계 ─────────────────────────────────────────────────────────────

    def _aggregate_macro(self, micro_scores: Dict[str, float]) -> Dict[str, float]:
        """
        micro_scores → 5개 매크로 그룹 단순 평균.
        해당 그룹에 속한 micro 섹터 중 점수가 있는 것만 평균.
        """
        from collections import defaultdict
        macro_sum: Dict[str, float] = defaultdict(float)
        macro_cnt: Dict[str, int]   = defaultdict(int)

        for sector, score in micro_scores.items():
            macro = MICRO_TO_MACRO.get(sector)
            if macro:
                macro_sum[macro] += score
                macro_cnt[macro] += 1

        return {
            macro: round(macro_sum[macro] / macro_cnt[macro], 4)
            for macro in macro_sum
            if macro_cnt[macro] > 0
        }


# 모듈 싱글톤
sector_router = SectorResolutionRouter()
