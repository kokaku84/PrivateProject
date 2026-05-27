"""
Universe Tier Filter — AI 체급(Total Equity)에 따라 사냥터(Universe)를 격상.

체급 등급 (PD 지시 기반):
  플랑크톤 (시드 < 1,000만 원):   제한 없음 — 초고유동성 동전주 허용
  피라미   (1,000만 ≤ 시드 < 1억): 주가 ≥ 1,000 원 & 시총 ≥ 500억
  돌고래   (1억 ≤ 시드 < 10억):    주가 ≥ 5,000 원 & 시총 ≥ 1,000억
  고래     (시드 ≥ 10억):           주가 ≥ 10,000 원 & 시총 ≥ 5,000억

AI 성향별 추가 필터:
  StatisticalAI / SwingAI : 최소 유동성 필터 적용 (평균 거래대금 ≥ 1억 KRW/일)
                            → 관리·환기 종목, 거래 정지 직전 종목 자동 제거
  EmotionalAI             : 재무 필터 무시, 당일 거래대금 상위 10% (초고유동성 불기둥) 필터 적용

규제 제한 상품 필터:
  레버리지/인버스 ETF       : 사전 교육 이수 + 기본예탁금(1,000만 원) 요건 → 전 AI 차단
  - 하드코드 차단 목록 (_RESTRICTED_TICKERS) + 종목명 키워드 차단 병행

시총 데이터 획득 우선순위:
  1. krx_loader가 fast_info로 수집한 실제 시총 (market_caps dict)
  2. Fallback: 최근 20일 평균 거래대금 × 200 (0.5% turnover ratio 가정)
"""
from __future__ import annotations

import logging
from typing import Dict, Set, Tuple

import pandas as pd

logger = logging.getLogger("TradingEngine")


# ── 규제 제한 상품 (레버리지/인버스 ETF) ─────────────────────────────────────────
# 사전 교육 이수 + 기본예탁금(1,000만 원) 요건으로 일반 투자자 거래 불가.
# 하드코드 목록 + 종목명 키워드("레버리지", "인버스", "2X", "곱버스") 이중 차단.
_RESTRICTED_TICKERS: Set[str] = {
    # ── KODEX 레버리지 ────────────────────────────────────────────────────────
    "122630",  # KODEX 레버리지 (KOSPI 200 2×)
    "233740",  # KODEX 코스닥150레버리지
    "252670",  # KODEX 200선물인버스2× (곱버스)
    "278530",  # KODEX 200선물레버리지
    "305720",  # KODEX 2차전지산업레버리지
    "364960",  # KODEX 반도체레버리지
    "332500",  # KODEX K-게임레버리지
    "385560",  # KODEX 미국나스닥100레버리지
    "304660",  # KODEX 미국S&P500레버리지
    # ── TIGER 레버리지 ────────────────────────────────────────────────────────
    "123320",  # TIGER 레버리지 (KOSPI 200 2×)
    "261220",  # TIGER 코스닥150레버리지
    "225130",  # TIGER 200선물인버스2× (곱버스)
    # ── KBSTAR ────────────────────────────────────────────────────────────────
    "290080",  # KBSTAR 200선물레버리지
    "291630",  # KBSTAR 200선물인버스2×
    # ── HANARO ────────────────────────────────────────────────────────────────
    "293180",  # HANARO 200선물인버스2×
    # ── ARIRANG ───────────────────────────────────────────────────────────────
    "219480",  # ARIRANG 200선물레버리지
    "219550",  # ARIRANG 200선물인버스2×
}
# NOTE: 1배수 인버스 ETF (114800 KODEX인버스, 219390 TIGER인버스 등)는
# 규제 대상 아님 — 목록에서 제외.

# 종목명에 아래 키워드가 포함되면 레버리지/2×인버스 ETF로 간주하여 차단.
# "인버스" 단독은 1배수 인버스(비규제)도 포함되므로 키워드에서 제외.
_RESTRICTED_NAME_KEYWORDS = ("레버리지", "2X", "2x", "곱버스", "LEVERAGE")


# ── 체급 등급 정의 ──────────────────────────────────────────────────────────────
# (등급명, 총자산 하한 KRW, 최소 주가 KRW, 최소 시가총액 KRW)
_TIERS: tuple = (
    ("고래",    1_000_000_000,  10_000,  500_000_000_000),  # ≥ 10억  → 주가 1만+, 시총 5,000억+
    ("돌고래",    100_000_000,   5_000,  100_000_000_000),  # ≥ 1억   → 주가 5천+, 시총 1,000억+
    ("피라미",     10_000_000,   1_000,   50_000_000_000),  # ≥ 1천만 → 주가 1천+, 시총 500억+
    ("플랑크톤",            0,       0,                0),  # <  1천만 → 제한 없음
)


def get_tier(total_equity: float) -> Tuple[str, float, float]:
    """총자산(원) → (등급명, 최소주가, 최소시총) 반환."""
    for name, threshold, min_price, min_cap in _TIERS:
        if total_equity >= threshold:
            return name, float(min_price), float(min_cap)
    return "플랑크톤", 0.0, 0.0


def filter_by_tier(
    ai_name:      str,
    market_data:  Dict[str, pd.DataFrame],
    market_caps:  Dict[str, float],   # {ticker: 시총_KRW} — krx_loader 제공
    total_equity: float,
) -> Dict[str, pd.DataFrame]:
    """
    AI의 총자산에 맞는 체급 필터를 market_data에 적용.

    체급 기준:
      주가    : df["price"].iloc[-1]  (최근 종가)
      시가총액 : market_caps[ticker]  (fast_info.market_cap KRW)
               없으면 → 평균거래대금 × 200 으로 추정

    Args:
        ai_name      : 로그용 AI 이름
        market_data  : {ticker: OHLCV DataFrame}
        market_caps  : {ticker: market_cap_krw}  — 0 이면 추정값 사용
        total_equity : 이 AI의 현재 총자산 (현금 + 보유포지션 시가)

    Returns:
        체급 기준을 통과한 {ticker: DataFrame} (원본 dict 변경 없음)
    """
    tier, min_price, min_cap = get_tier(total_equity)

    if min_price == 0 and min_cap == 0:
        logger.debug(
            f"[UniverseFilter] {ai_name} 체급=플랑크톤 "
            f"(총자산 {total_equity/1e4:.0f}만 원) — 필터 없음, {len(market_data)}종목 전체 통과"
        )
        return market_data

    kept:    Dict[str, pd.DataFrame] = {}
    dropped: list = []

    for ticker, df in market_data.items():
        if df.empty:
            continue

        # ── 주가 필터 ──────────────────────────────────────────────────────────
        price = float(df["price"].iloc[-1]) if "price" in df.columns else 0.0
        if price < min_price:
            dropped.append(f"{ticker}(주가{price:,.0f})")
            continue

        # ── 시총 필터 ──────────────────────────────────────────────────────────
        cap = market_caps.get(ticker, 0.0)
        if cap <= 0:
            # Fallback: 최근 20일 평균 거래대금 × 200 (turnover ratio ≈ 0.5% 가정)
            avg_vol = float(df["volume"].tail(20).mean()) if "volume" in df.columns else 0.0
            cap = avg_vol * price * 200.0

        if cap < min_cap:
            dropped.append(f"{ticker}(시총{cap/1e8:.0f}억)")
            continue

        kept[ticker] = df

    logger.info(
        f"[UniverseFilter] {ai_name} 체급={tier} "
        f"(총자산 {total_equity/1e4:.0f}만 원 | 주가≥{min_price:,.0f} | 시총≥{min_cap/1e8:.0f}억) "
        f"→ {len(kept)}/{len(market_data)}종목 통과, {len(dropped)}종목 DROP"
    )
    if dropped:
        logger.debug(
            f"[UniverseFilter] {ai_name} DROP(상위10): "
            f"{dropped[:10]}{'…' if len(dropped) > 10 else ''}"
        )

    return kept


def filter_emotional_hype(
    market_data: Dict[str, pd.DataFrame],
    top_pct: float = 0.10,
) -> set:
    """
    EmotionalAI 전용: 당일 거래대금 상위 top_pct(기본 10%) 종목 집합 반환.

    거래대금 = last_volume × last_price  (당일 KRW 추정)
    시드가 클수록 tier 필터로 이미 대형주만 남아 있으므로,
    거기서 가장 뜨거운 종목(불기둥)만 골라 EmotionalAI가 올라탄다.

    Returns:
        상위 10% 거래대금 종목의 set[ticker]
    """
    if not market_data:
        return set()

    turnovers: Dict[str, float] = {}
    for ticker, df in market_data.items():
        if df.empty:
            continue
        vol   = float(df["volume"].iloc[-1]) if "volume" in df.columns else 0.0
        price = float(df["price"].iloc[-1])  if "price"  in df.columns else 0.0
        turnovers[ticker] = vol * price

    if not turnovers:
        return set()

    sorted_tickers = sorted(turnovers, key=lambda t: turnovers[t], reverse=True)
    cutoff_idx     = max(1, int(len(sorted_tickers) * top_pct))
    hot_set        = set(sorted_tickers[:cutoff_idx])

    min_turnover = turnovers.get(sorted_tickers[cutoff_idx - 1], 0)
    logger.debug(
        f"[UniverseFilter] 불기둥 상위 {top_pct*100:.0f}%: "
        f"{cutoff_idx}/{len(sorted_tickers)}종목 "
        f"(컷오프 거래대금 {min_turnover/1e8:.1f}억 KRW)"
    )
    return hot_set


def filter_min_liquidity(
    market_data:            Dict[str, pd.DataFrame],
    min_avg_turnover_krw:   float = 100_000_000,   # 1억 KRW/일 (기본값)
) -> Dict[str, pd.DataFrame]:
    """
    StatisticalAI / SwingAI 전용: 최소 거래대금 필터.

    최근 20일 평균 거래대금 < min_avg_turnover_krw 이면 제거.
    관리종목·환기종목·거래 정지 직전 종목은 거래대금이 급감하므로 자연 탈락.

    Args:
        market_data          : {ticker: OHLCV DataFrame}
        min_avg_turnover_krw : 최소 평균 일거래대금 (KRW)

    Returns:
        유동성 기준 통과 종목만 포함한 dict
    """
    kept:    Dict[str, pd.DataFrame] = {}
    dropped: list = []

    for ticker, df in market_data.items():
        if df.empty:
            continue
        vol   = df["volume"].tail(20) if "volume" in df.columns else pd.Series([0.0])
        price = df["price"].tail(20)  if "price"  in df.columns else pd.Series([0.0])
        avg_turnover = float((vol * price).mean())

        if avg_turnover < min_avg_turnover_krw:
            dropped.append(f"{ticker}({avg_turnover/1e8:.2f}억)")
            continue

        kept[ticker] = df

    if dropped:
        logger.debug(
            f"[UniverseFilter] 최소유동성({min_avg_turnover_krw/1e8:.0f}억) DROP: "
            f"{len(dropped)}종목 — {dropped[:5]}{'…' if len(dropped) > 5 else ''}"
        )
    return kept


def filter_restricted_products(
    market_data: Dict[str, pd.DataFrame],
) -> Dict[str, pd.DataFrame]:
    """
    레버리지/인버스 ETF 차단 필터 (전 AI 공통 적용).

    한국 금융투자업 규정상 레버리지·인버스 ETF는 사전 교육 이수 +
    기본예탁금(1,000만 원) 요건이 필요하므로 유니버스에서 제거.

    차단 방식:
      1. _RESTRICTED_TICKERS 하드코드 목록
      2. KRX 종목명에 레버리지/인버스 키워드 포함 여부 (krx_name_cache)

    Returns:
        규제 제한 상품이 제거된 {ticker: DataFrame}
    """
    try:
        from src.data.krx_name_cache import krx_name_cache
        name_lookup = krx_name_cache
    except Exception:
        name_lookup = None

    kept:    Dict[str, pd.DataFrame] = {}
    blocked: list = []

    for ticker, df in market_data.items():
        # 1) 하드코드 목록 차단
        if ticker in _RESTRICTED_TICKERS:
            blocked.append(ticker)
            continue

        # 2) 종목명 키워드 차단
        if name_lookup is not None:
            name = name_lookup.get(ticker) or ""
            if any(kw in name for kw in _RESTRICTED_NAME_KEYWORDS):
                blocked.append(f"{ticker}({name})")
                continue

        kept[ticker] = df

    if blocked:
        logger.info(
            f"[UniverseFilter] 규제상품 차단 {len(blocked)}종목 "
            f"(레버리지/인버스 ETF — 사전교육 미이수): "
            f"{blocked[:10]}{'…' if len(blocked) > 10 else ''}"
        )

    return kept
