"""
Phase 4-A: 시장 레짐 분류기

3-Regime 분류:
  CALM_BEAR    : vix_proxy < 18  AND global_index < 0.85  → 방향 없는 하락, 최악
  VOLATILE_BEAR: vix_proxy >= 22 AND global_index < 0.85  → 공포 구간, 인버스 유리
  NEUTRAL_BULL : global_index >= 0.85                     → 강세 or 중립, 정상 운영

SwingAI 적용 효과:
  CALM_BEAR    → quota 50% 감소, min_score +10 (조용한 하락장 진입 최소화)
  VOLATILE_BEAR→ 정상 quota (공포 spike = 인버스/역추세 기회)
  NEUTRAL_BULL → quota +20%, threshold -5 (강세장 공격적 참여)
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Regime(str, Enum):
    CALM_BEAR     = "CALM_BEAR"
    VOLATILE_BEAR = "VOLATILE_BEAR"
    NEUTRAL_BULL  = "NEUTRAL_BULL"


class MarketRegime(str, Enum):
    """4-레짐 분류 — AI별 필터 파라미터 테이블 키로 사용."""
    BULL     = "BULL"
    SIDEWAYS = "SIDEWAYS"
    BEAR     = "BEAR"
    HIGH_VOL = "HIGH_VOL"


def detect_market_regime(gidx: float, vix: float) -> MarketRegime:
    """
    4-레짐 실시간 분류.

    Args:
        gidx: GlobalMarketContext.global_index (0~1)
        vix:  GlobalMarketContext.vix_proxy

    Returns:
        MarketRegime — 각 AI의 regime param table 키로 사용
    """
    if vix >= 25.0:
        return MarketRegime.HIGH_VOL
    if gidx >= 0.68:
        return MarketRegime.BULL
    if gidx < 0.55:
        return MarketRegime.BEAR
    return MarketRegime.SIDEWAYS


@dataclass(frozen=True)
class RegimeConfig:
    regime:           Regime
    quota_multiplier: float   # 진입 허용 건수 배수 (1.0 = 정상)
    score_boost:      float   # min_score 조정 (+10 = 더 까다롭게)
    label:            str


_REGIME_CONFIGS: dict[Regime, RegimeConfig] = {
    Regime.CALM_BEAR: RegimeConfig(
        regime           = Regime.CALM_BEAR,
        quota_multiplier = 0.50,
        score_boost      = +10.0,
        label            = "CALM_BEAR: quota×0.5 threshold+10",
    ),
    Regime.VOLATILE_BEAR: RegimeConfig(
        regime           = Regime.VOLATILE_BEAR,
        quota_multiplier = 1.00,
        score_boost      = 0.0,
        label            = "VOLATILE_BEAR: normal quota",
    ),
    Regime.NEUTRAL_BULL: RegimeConfig(
        regime           = Regime.NEUTRAL_BULL,
        quota_multiplier = 1.20,
        score_boost      = -5.0,
        label            = "NEUTRAL_BULL: quota×1.2 threshold-5",
    ),
}


def detect_regime(
    vix_proxy:    float,
    global_index: float,
    atr_pct:      float = 0.0,   # 예비 파라미터 (KOSPI200 ATR, 현재 미사용)
) -> Regime:
    """
    3-regime 분류.

    Args:
        vix_proxy:    VIX 프록시 (GlobalMarketContext.vix_proxy)
        global_index: 글로벌 시장 강도 0~1 (GlobalMarketContext.global_index)
        atr_pct:      KOSPI200 ATR% (추후 정밀화용, 현재 unused)

    Returns:
        Regime enum
    """
    if global_index >= 0.85:
        return Regime.NEUTRAL_BULL
    if vix_proxy >= 22.0:
        return Regime.VOLATILE_BEAR
    return Regime.CALM_BEAR


def get_regime_config(regime: Regime) -> RegimeConfig:
    return _REGIME_CONFIGS[regime]


def apply_regime_to_score(raw_score: float, regime: Regime) -> float:
    """
    레짐 기반 스코어 조정.

    CALM_BEAR:     score - 10 (더 높은 기준 요구)
    NEUTRAL_BULL:  score + 5  (낮은 기준 허용)
    VOLATILE_BEAR: 변화 없음
    """
    cfg = _REGIME_CONFIGS[regime]
    return float(raw_score - cfg.score_boost)


def regime_from_context(ctx) -> Regime:
    """
    GlobalMarketContext 객체에서 직접 레짐 추출.
    ctx가 None이면 NEUTRAL_BULL 기본값 반환.
    """
    if ctx is None:
        return Regime.NEUTRAL_BULL
    vix   = float(getattr(ctx, "vix_proxy",    20.0))
    gidx  = float(getattr(ctx, "global_index",  1.0))
    return detect_regime(vix, gidx)
