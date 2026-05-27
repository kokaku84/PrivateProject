"""
SEO 트렌드 로더 — 실시간 증권 키워드 랭킹 수집.

키워드 수집 우선순위 (3단계 폴백):
  1단계: pytrends — Google 급상승 검색어 (한국, 금융 필터)
  2단계: 네이버 금융 인기검색 종목명 스크래핑
  3단계: 정적 키워드 리스트 (항상 성공)

헤드라인 수집:
  Google News BUSINESS RSS → 경제 핫이슈 문맥 주입용
"""

import logging
import random
import requests
import xml.etree.ElementTree as ET
from typing import List

logger = logging.getLogger("TradingEngine.SEOTrendLoader")

# ── 정적 폴백 키워드 (3단계) ────────────────────────────────────────────────
STATIC_SEO_KEYWORDS = [
    "AI 자동매매", "파이썬 주식", "알고리즘 트레이딩", "주식 봇",
    "퀀트 투자", "헤지펀드 수익", "데이 트레이딩", "주식 빅데이터",
    "수익률 인증", "주도주 분석", "자동매매 프로그램", "단타 기법",
    "코스피 전망", "코스닥 급등주", "반도체 주식", "배터리 ETF",
    "외국인 매수", "기관 순매수", "공매도 재개", "금리 인하 수혜주",
]

# 증권 관련 필터 단어 — pytrends 결과에서 금융 키워드를 골라낼 때 사용
_FINANCE_TOKENS = [
    '주식', '코스피', '코스닥', '증시', '삼성', 'SK', 'ETF', '펀드',
    '금리', '환율', '달러', '원화', '반도체', '배터리', '투자', '종목',
    '매수', '매도', '급등', '상장', '증권', '선물', '옵션', '배당',
    '하이닉스', '기아', '현대', '카카오', '네이버', 'LG', '포스코',
    '리튬', '이차전지', '바이오', 'AI', '로봇', '방산', '원전',
]


# ── 1단계: pytrends ─────────────────────────────────────────────────────────

def _patch_urllib3_for_pytrends() -> None:
    """
    urllib3 v2에서 제거된 method_whitelist 파라미터를 pytrends 4.9.x가
    여전히 사용해 발생하는 TypeError를 패치로 무력화.
    """
    try:
        import urllib3.util.retry as _r
        if getattr(_r.Retry, "_pytrends_patched", False):
            return
        _orig = _r.Retry.__init__
        def _patched(self, *args, **kwargs):
            if "method_whitelist" in kwargs:
                kwargs.setdefault("allowed_methods", kwargs.pop("method_whitelist"))
            _orig(self, *args, **kwargs)
        _r.Retry.__init__ = _patched
        _r.Retry._pytrends_patched = True
    except Exception:
        pass


def _fetch_pytrends(limit: int) -> List[str]:
    """
    Google Trends 한국 실시간 급상승 검색어 → 금융 관련어 우선 정렬.
    trending_searches 404 시 realtime_trending_searches 로 재시도.
    pytrends 미설치 또는 양쪽 모두 실패 시 빈 리스트 반환.
    """
    try:
        _patch_urllib3_for_pytrends()
        from pytrends.request import TrendReq  # type: ignore

        pt = TrendReq(hl='ko', tz=540, timeout=(5, 10), retries=1, backoff_factor=0.5)
        all_kw: List[str] = []

        # 1차 시도: daily trending searches
        try:
            df = pt.trending_searches(pn='south_korea')
            all_kw = df[0].tolist()
        except Exception:
            pass

        # 2차 시도: realtime trending searches (Google Trends 실시간)
        if not all_kw:
            try:
                df2 = pt.realtime_trending_searches(pn='KR')
                # 컬럼 구조: title 컬럼에 검색어
                title_col = next((c for c in df2.columns if 'title' in c.lower()), df2.columns[0])
                all_kw = df2[title_col].dropna().tolist()
            except Exception:
                pass

        if not all_kw:
            return []

        finance = [kw for kw in all_kw if any(t in kw for t in _FINANCE_TOKENS)]
        others  = [kw for kw in all_kw if kw not in finance]
        merged  = finance + others
        logger.info(f"[SEOTrendLoader] pytrends 급상승 {len(all_kw)}개 → 금융필터 {len(finance)}개")
        return merged[:limit]

    except ImportError:
        logger.debug("[SEOTrendLoader] pytrends 미설치 — 2단계로 진행")
    except Exception as e:
        logger.debug(f"[SEOTrendLoader] pytrends 실패 ({e}) — 2단계로 진행")
    return []


# ── 2단계: 네이버 금융 인기검색 종목 스크래핑 ────────────────────────────────

def _fetch_naver_finance_hot(limit: int) -> List[str]:
    """
    네이버 증권 모바일 JSON API — 코스피/코스닥 급등 종목명 수집.

    m.stock.naver.com/api/stocks/up?market=KOSPI|KOSDAQ&count=N
    → {"stocks": [{"stockName": "삼성전자", ...}, ...]}
    """
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Referer": "https://m.stock.naver.com/",
        }
        keywords: List[str] = []

        for market in ("KOSPI", "KOSDAQ"):
            url = f"https://m.stock.naver.com/api/stocks/up?market={market}&count={limit}"
            try:
                res = requests.get(url, headers=headers, timeout=5)
                res.raise_for_status()
                stocks = res.json().get("stocks", [])
                for s in stocks:
                    name = s.get("stockName", "").strip()
                    # ETN/레버리지 등 이름이 너무 긴 상품 제외 (해시태그 부적합)
                    if name and len(name) <= 12 and name not in keywords:
                        keywords.append(name)
            except Exception:
                continue

        if keywords:
            logger.info(f"[SEOTrendLoader] 네이버 증권 급등 종목 {len(keywords)}개 수집")
            return keywords[:limit]

    except Exception as e:
        logger.debug(f"[SEOTrendLoader] 네이버 증권 API 실패 ({e}) — 3단계로 진행")
    return []


# ── 3단계: 정적 리스트 (항상 성공) ───────────────────────────────────────────

def _fetch_static(limit: int) -> List[str]:
    return random.sample(STATIC_SEO_KEYWORDS, min(limit, len(STATIC_SEO_KEYWORDS)))


# ── 헤드라인 수집 (Google News RSS) ─────────────────────────────────────────

def fetch_daily_news_headlines(limit: int = 5) -> List[str]:
    """
    Google News BUSINESS RSS → 최신 경제 헤드라인 전문 반환 (문맥 주입용).
    """
    url = "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=ko&gl=KR&ceid=KR:ko"
    try:
        res = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=5,
        )
        res.raise_for_status()
        root = ET.fromstring(res.content)
        headlines: List[str] = []
        for item in root.findall(".//item"):
            title = item.find("title")
            if title is not None and title.text:
                clean = title.text.split(" - ")[0].strip()
                if clean and clean not in headlines:
                    headlines.append(clean)
        if headlines:
            logger.info(f"[SEOTrendLoader] 구글 뉴스 헤드라인 {len(headlines)}개 파싱")
            return headlines[:limit]
    except Exception as e:
        logger.warning(f"[SEOTrendLoader] 구글 뉴스 RSS 실패 ({e})")
    return ["글로벌 증시 혼조세", "AI 산업 지속 성장 전망", "반도체 업황 회복 기대"]


# ── 공개 API ─────────────────────────────────────────────────────────────────

def fetch_trending_keywords(limit: int = 8) -> List[str]:
    """
    3단계 폴백으로 증권/주식 관련 트렌딩 키워드 반환.
      1단계: pytrends Google 급상승 (금융 필터)
      2단계: 네이버 금융 인기 종목
      3단계: 정적 키워드 랜덤 샘플
    """
    for fetcher in (_fetch_pytrends, _fetch_naver_finance_hot, _fetch_static):
        result = fetcher(limit)
        if result:
            return result
    return _fetch_static(limit)  # 절대 실패 안 함


def get_seo_data(num_trends: int = 3, num_statics: int = 5) -> dict:
    """
    llm_script_engine.py 호출 인터페이스 (기존 시그니처 유지).

    Returns:
        {
          "headlines": [...],   # 경제 핫이슈 문맥용 (Google News)
          "keywords":  [...],   # 해시태그용 트렌딩 키워드
        }
    """
    return {
        "headlines": fetch_daily_news_headlines(limit=num_trends),
        "keywords":  fetch_trending_keywords(limit=num_statics),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    data = get_seo_data(num_trends=3, num_statics=8)
    print("\n[헤드라인]")
    for h in data["headlines"]:
        print(f"  {h}")
    print("\n[트렌딩 키워드]")
    for k in data["keywords"]:
        print(f"  {k}")
