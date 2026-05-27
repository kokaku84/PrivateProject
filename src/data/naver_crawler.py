"""
NaverFinanceSentiment — 초경량 키워드 렉시콘 기반 국내 종목 감성 스코어러.

설계 원칙:
  - 백테스트 모드(BACKTEST_DATE is not None): 과거 뉴스 조회 불가 → 0.0 반환 (중립)
  - 라이브 모드: 네이버 금융 뉴스 제목 크롤링 → 키워드 빈도 계산 → [-1, +1] 스코어
  - 실패 시 항상 0.0 반환 (시스템에 영향 없음)
  - 결과를 메모리 캐시에 저장 (동일 세션 내 반복 호출 방지)

Local Sentiment Score 해석:
  +1.0 : 강한 긍정 (돌파·흑자·수주·상한가 등 다수 등장)
   0.0 : 중립 또는 데이터 없음
  -1.0 : 강한 부정 (적자·배임·하한가·어닝쇼크 등 다수 등장)
"""

from __future__ import annotations

import re
import time
from functools import lru_cache
from typing import Dict, Optional
from urllib.parse import quote

from src.utils.logger import logger

# ---------------------------------------------------------------------------
# 초경량 감성 사전 (Lexicon) — 한국어 주식 뉴스 전용
# ---------------------------------------------------------------------------
_POSITIVE_KEYWORDS = [
    "돌파", "흑자", "수주", "상한가", "급등", "호실적", "MOU", "승인",
    "최대실적", "신고가", "계약", "호재", "수익", "성장",
]
_NEGATIVE_KEYWORDS = [
    "적자", "하한가", "배임", "횡령", "매각", "급락", "어닝쇼크", "퇴출",
    "손실", "소송", "하락", "경영악화", "파산", "불공정",
]

# 네이버 금융 뉴스 헤드라인 엔드포인트
_NAVER_NEWS_URL = (
    "https://finance.naver.com/item/news_news.nhn"
    "?code={ticker}&page=1&sm=title_entity_id.basic"
)
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
_REQUEST_TIMEOUT = 5   # 초
_MAX_TITLES      = 20  # 최대 수집 제목 수

# 세션 내 메모리 캐시 {ticker: score}
_score_cache: Dict[str, float] = {}


def _fetch_news_titles(ticker: str) -> list[str]:
    """
    네이버 금융 개별 종목 뉴스 페이지에서 제목 리스트 크롤링.
    실패 시 빈 리스트 반환.
    """
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError:
        logger.debug("[NaverCrawler] requests/bs4 미설치 — 감성 스코어 비활성화")
        return []

    url = _NAVER_NEWS_URL.format(ticker=ticker)
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": _USER_AGENT},
            timeout=_REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        # 네이버 금융 뉴스 테이블 구조: <td class="title"> 또는 <a class="tit">
        titles: list[str] = []
        for tag in soup.select("td.title a, .tit a, .articleSubject a"):
            text = tag.get_text(strip=True)
            if text and len(text) > 3:
                titles.append(text)
            if len(titles) >= _MAX_TITLES:
                break

        # 종토방 게시글 제목도 추가 시도 (네이버 종목 토론방)
        for tag in soup.select(".typeList .tit a, .cSt21 a"):
            text = tag.get_text(strip=True)
            if text and len(text) > 3:
                titles.append(text)
            if len(titles) >= _MAX_TITLES:
                break

        return titles[:_MAX_TITLES]

    except Exception as exc:
        logger.debug(f"[NaverCrawler] {ticker} 크롤링 실패: {exc}")
        return []


def _compute_lexicon_score(titles: list[str]) -> float:
    """
    제목 리스트에서 키워드 출현 빈도를 계산하여 감성 스코어 반환.

    Score = clip((pos_count - neg_count) / max(total_count, 1), -1, +1)
    """
    if not titles:
        return 0.0

    combined_text = " ".join(titles)
    pos_count = sum(
        len(re.findall(kw, combined_text)) for kw in _POSITIVE_KEYWORDS
    )
    neg_count = sum(
        len(re.findall(kw, combined_text)) for kw in _NEGATIVE_KEYWORDS
    )
    total_count = pos_count + neg_count
    if total_count == 0:
        return 0.0

    raw = (pos_count - neg_count) / total_count
    return float(max(-1.0, min(1.0, raw)))


def get_local_sentiment(ticker: str) -> float:
    """
    개별 종목의 네이버 금융 뉴스 기반 로컬 감성 스코어를 반환.

    Returns:
        float in [-1.0, +1.0]
         +1.0 : 강한 긍정 (돌파·흑자·수주 등)
          0.0 : 중립 또는 데이터 없음 (백테스트 모드 포함)
         -1.0 : 강한 부정 (적자·배임·어닝쇼크 등)
    """
    # ── 백테스트 모드: 과거 날짜 뉴스 조회 불가 → 중립 반환 ──────────────────
    try:
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is not None:
            return 0.0
    except Exception:
        pass

    # ── 캐시 히트 ──────────────────────────────────────────────────────────────
    if ticker in _score_cache:
        return _score_cache[ticker]

    # ── 라이브 모드: 크롤링 → 렉시콘 스코어링 ─────────────────────────────────
    titles = _fetch_news_titles(ticker)
    score  = _compute_lexicon_score(titles)

    _score_cache[ticker] = score

    if titles:
        logger.debug(
            f"[NaverCrawler] {ticker}: {len(titles)}건 뉴스 수집 | "
            f"local_sentiment={score:+.2f}"
        )
    else:
        logger.debug(f"[NaverCrawler] {ticker}: 뉴스 없음 → sentiment=0.0")

    return score


def clear_cache() -> None:
    """세션 종료 시 캐시 초기화 (옵션)."""
    _score_cache.clear()


# ---------------------------------------------------------------------------
# 뉴스 촉매 키워드 감지
# ---------------------------------------------------------------------------

_CATALYST_PATTERNS: list[str] = [
    r"자사주\s*(취득|매입|소각)",
    r"실적\s*(서프라이즈|호조|예상\s*상회|어닝)",
    r"(인수|합병|M&A|M＆A|피인수|피합병)",
    r"대규모\s*(수주|계약|공급)",
    r"(신약|임상|품목|의약품)\s*(승인|허가|통과)",
    r"(면허|라이선스)\s*(취득|획득)",
    r"흑자\s*전환",
    r"(배당|중간배당|특별배당)\s*(확대|증가|결정|공시)",
    r"(최대|사상\s*최대|역대\s*최대)\s*(실적|매출|영업이익)",
    r"(자회사|계열사)\s*(상장|IPO)",
    r"(정부|공공기관)\s*(수주|선정|채택)",
]

_compiled_catalyst: list = [re.compile(p) for p in _CATALYST_PATTERNS]


def detect_news_catalyst(headline: str) -> bool:
    """뉴스 헤드라인에서 긍정 촉매 키워드 감지.

    Args:
        headline: 뉴스 제목 문자열.

    Returns:
        True if any catalyst keyword pattern matches, else False.
    """
    for pattern in _compiled_catalyst:
        if pattern.search(headline):
            return True
    return False


def get_news_catalyst_for_ticker(ticker: str) -> bool:
    """특정 종목의 최근 뉴스에서 촉매 여부를 반환.

    백테스트 모드에서는 False 반환 (과거 뉴스 조회 불가).

    Returns:
        True if any recent news headline contains a positive catalyst.
    """
    try:
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is not None:
            return False
    except Exception:
        pass

    titles = _fetch_news_titles(ticker)
    return any(detect_news_catalyst(t) for t in titles)
