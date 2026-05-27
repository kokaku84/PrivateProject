"""
LiveRadar — AI 성향별 네이버 금융 조건검색 실시간 스크래퍼.

AFTERNOON 세션 시작 시 BeautifulSoup으로 9개 URL을 긁어
AI별 핫 티커 세트를 추출한다.

Mapping:
  EmotionalAI   → 투심과열 + 거래량급증 + 상한가
  StatisticalAI → 이격도과대 + 상대강도과열 + 거래량급감
  SwingAI       → 골든크로스 + 갭상승 + 신고가

Usage:
    radar = LiveRadar()
    result = radar.fetch_all()          # {"EmotionalAI": {..}, ...}
    universe = radar.all_universe_tickers()  # 합집합
"""

import re
import time
from typing import Dict, Set

from src.utils.logger import logger

_KRX_RE   = re.compile(r"^\d{6}$")
_BASE_URL  = "https://finance.naver.com"

# AI 성향별 네이버 금융 URL 매핑
# 검증일: 2026-03-30 (HTTP 200 + 종목 추출 확인)
_RADAR_URLS: Dict[str, list] = {
    "EmotionalAI": [
        "/sise/item_overheating_1.naver", # 과열종목1 — 수급 군중 과열 (구 item_tusim)
        "/sise/sise_quant_high.naver",    # 거래량급증 — 광기 폭발
        "/sise/sise_upper.naver",         # 상한가     — 최강 군중 추종
    ],
    "StatisticalAI": [
        "/sise/item_igyuk.naver",         # 이격도과대 — 평균 이탈 → 회귀 기회 (구 item_igyek 오타수정)
        "/sise/sise_low_up.naver",        # 저가대비상승 — 과낙폭 역발상 (구 item_rside)
        "/sise/sise_quant_low.naver",     # 거래량급감 — 눌림목 전형 패턴
    ],
    "SwingAI": [
        "/sise/item_gold.naver",          # 골든크로스 — 추세 시작 신호
        "/sise/item_gap.naver",           # 갭상승     — 갭 돌파 = 추세 가속
        "/sise/sise_steady.naver",        # 강세지속   — 추세 지속 신호 (구 sise_high_up)
    ],
}

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Referer":         "https://finance.naver.com/",
}


def _extract_tickers(html: str) -> Set[str]:
    """
    Naver Finance HTML에서 KRX 6자리 종목코드 추출.
    href="...code=XXXXXX..." 패턴을 탐색한다.
    """
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return set()

    soup    = BeautifulSoup(html, "html.parser")
    tickers: Set[str] = set()
    for a in soup.find_all("a", href=True):
        m = re.search(r"code=(\d{6})", a["href"])
        if m:
            code = m.group(1)
            if _KRX_RE.match(code):
                tickers.add(code)
    return tickers


class LiveRadar:
    """
    네이버 금융 조건검색 멀티 스크래퍼.

    - AFTERNOON 세션 시작 직후 한 번 실행
    - requests / bs4 미설치 시 빈 set으로 graceful degradation (엔진 중단 없음)
    - 각 AI의 strategy.set_radar_tickers(tickers) 에 전달 → +20점 가산
    """

    def __init__(self, delay_sec: float = 0.4) -> None:
        self._delay = delay_sec
        try:
            import requests
            self._sess = requests.Session()
            self._sess.headers.update(_HEADERS)
            self._ok   = True
            logger.info("[LiveRadar] 초기화 완료 (requests + bs4 모드)")
        except ImportError:
            logger.warning("[LiveRadar] requests 미설치 — 레이더 비활성화 (pip install requests)")
            self._sess = None
            self._ok   = False

    # ── Public API ──────────────────────────────────────────────────────────────

    def fetch_all(self) -> Dict[str, Set[str]]:
        """
        모든 AI의 레이더 티커를 동시 수집.
        Returns {ai_name: set[6digit_ticker]}.
        """
        result: Dict[str, Set[str]] = {}
        for ai_name in _RADAR_URLS:
            result[ai_name] = self.fetch_for_ai(ai_name)
        total = len(set().union(*result.values()))
        logger.info(f"[LiveRadar] 수집 완료 — 3개 AI 합계 {total}개 유니크 종목")
        return result

    def fetch_for_ai(self, ai_name: str) -> Set[str]:
        """한 AI의 레이더 URL 전체 수집 → 합집합 반환."""
        tickers: Set[str] = set()
        for path in _RADAR_URLS.get(ai_name, []):
            found = self._fetch_url(path)
            tickers.update(found)
            logger.debug(f"[LiveRadar][{ai_name}] {path} → {len(found)}종목")
        logger.info(f"[LiveRadar][{ai_name}] 레이더 {len(tickers)}종목 수집 완료")
        return tickers

    def all_universe_tickers(self) -> Set[str]:
        """유니버스 확장용 합집합 — fetch_all()의 편의 래퍼."""
        return set().union(*self.fetch_all().values())

    # ── Internal ────────────────────────────────────────────────────────────────

    def _fetch_url(self, path: str) -> Set[str]:
        if not self._ok or self._sess is None:
            return set()
        url = _BASE_URL + path
        try:
            resp = self._sess.get(url, timeout=6)
            resp.encoding = "euc-kr"
            time.sleep(self._delay)
            return _extract_tickers(resp.text)
        except Exception as exc:
            logger.debug(f"[LiveRadar] {url} 요청 실패: {exc}")
            return set()
