"""
SentimentCrawler — Discovery → Drill-Down architecture.
- 🚨 레딧(Reddit) 403 완벽 우회: curl_cffi + 풀 브라우저 헤더 인젝션
- 🚨 로깅 아키텍처: DATA/Log 경로 분리 및 년월일시분초 단위 파일 생성, 100% 한글화
"""

from __future__ import annotations

import datetime
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Tuple

from src.utils.logger import logger

# ─────────────────────────────────────────────────────────────────────────────
# Optional network dependencies
# ─────────────────────────────────────────────────────────────────────────────

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False

try:
    import feedparser
    _HAS_FEEDPARSER = True
except ImportError:
    _HAS_FEEDPARSER = False

try:
    import yfinance as _yf_probe 
    _HAS_YFINANCE = True
except ImportError:
    _HAS_YFINANCE = False

try:
    import curl_cffi.requests as _curl_requests 
    _HAS_CURL_CFFI = True
except ImportError:
    _HAS_CURL_CFFI = False

try:
    import cloudscraper as _cloudscraper_probe 
    _HAS_CLOUDSCRAPER = True
except ImportError:
    _HAS_CLOUDSCRAPER = False


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

# 로그 저장 경로 — DailyOutputDir 사용 시 동적으로 결정됨
def _get_raw_dir() -> Path:
    try:
        from src.utils.output_dir import DailyOutputDir
        return DailyOutputDir.get("raw")
    except Exception:
        _fallback = Path(__file__).resolve().parents[2] / "log" / "raw"
        _fallback.mkdir(parents=True, exist_ok=True)
        return _fallback
_REQUEST_TIMEOUT  = 8   

# 풀 브라우저 위장 헤더 (이게 없으면 curl_cffi를 써도 막힙니다)
_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept":          "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9,ko-KR;q=0.8,ko;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection":      "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest":  "empty",
    "Sec-Fetch-Mode":  "cors",
    "Sec-Fetch-Site":  "same-origin",
}

def _stocktwits_url(endpoint: str) -> str:
    import os
    token = os.environ.get("STOCKTWITS_TOKEN", "").strip()
    if token:
        sep = "&" if "?" in endpoint else "?"
        return f"{endpoint}{sep}access_token={token}"
    return endpoint

def _stocktwits_get(url: str, timeout: int = 15):
    url = _stocktwits_url(url)

    if _HAS_CURL_CFFI:
        try:
            import curl_cffi.requests as _cr
            # Safari로 위장하여 우회 확률 극대화
            resp = _cr.get(url, impersonate="safari15_5", headers=_BROWSER_HEADERS, timeout=timeout)
            if resp.status_code != 403:
                resp.raise_for_status()
                return resp
            logger.debug("[스톡트위츠] curl_cffi 403 차단됨 — cloudscraper 우회 시도")
        except Exception as exc:
            logger.debug(f"[스톡트위츠] curl_cffi 통신 실패: {exc} — cloudscraper 우회 시도")

    if _HAS_CLOUDSCRAPER:
        try:
            import cloudscraper
            scraper = cloudscraper.create_scraper(browser={"browser": "chrome", "platform": "windows", "mobile": False})
            resp = scraper.get(url, headers=_BROWSER_HEADERS, timeout=timeout)
            if resp.status_code != 403:
                resp.raise_for_status()
                return resp
            logger.debug("[스톡트위츠] cloudscraper 403 차단됨 — 기본 requests 우회 시도")
        except Exception as exc:
            logger.debug(f"[스톡트위츠] cloudscraper 통신 실패: {exc} — 기본 requests 우회 시도")

    if _HAS_REQUESTS:
        resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=timeout)
        if resp.status_code == 403:
            logger.info("[감성분석크롤러] 스톡트위츠 403 방화벽 작동 중 — curl_cffi 정상 작동 필요")
        resp.raise_for_status()
        return resp

    raise RuntimeError("HTTP 통신 라이브러리가 존재하지 않습니다.")

def _reddit_get(url: str, timeout: int = 15):
    """레딧 403 차단 완벽 돌파: TLS 지문 복제 + 풀 브라우저 헤더 동시 투입"""
    if _HAS_CURL_CFFI:
        try:
            import curl_cffi.requests as _cr
            resp = _cr.get(url, impersonate="chrome120", headers=_BROWSER_HEADERS, timeout=timeout)
            if resp.status_code != 403:
                resp.raise_for_status()
                return resp
            logger.debug("[레딧] curl_cffi 403 차단됨 — 기본 requests 우회 시도")
        except Exception as exc:
            logger.debug(f"[레딧] curl_cffi 통신 실패: {exc} — 기본 requests 우회 시도")

    if _HAS_REQUESTS:
        resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=timeout)
        if resp.status_code == 403:
            logger.info("[감성분석크롤러] 레딧 403 방화벽 작동 중 — curl_cffi 설치 확인 필요 (pip install curl_cffi)")
        resp.raise_for_status()
        return resp

    raise RuntimeError("HTTP 통신 라이브러리가 존재하지 않습니다.")

# ── Ticker whitelist
_KNOWN_TICKERS: FrozenSet[str] = frozenset({
    "NVDA", "AMD", "TSM", "INTC", "QCOM", "AVGO", "MU", "AMAT", "LRCX", "KLAC",
    "MSFT", "GOOGL", "GOOG", "META", "AAPL", "AMZN", "CRM", "PLTR", "ORCL",
    "TSLA", "RIVN", "LCID", "NIO", "XPEV", "LI",
    "XOM", "CVX", "COP", "BP", "SLB", "OXY",
    "JPM", "GS", "MS", "BAC", "V", "MA", "PYPL", "SQ",
    "SOXX", "XLK", "ARKK", "XLE", "XLF",
})

TICKER_TO_US_SECTOR: Dict[str, str] = {
    "NVDA": "SEMICONDUCTOR", "AMD":  "SEMICONDUCTOR", "TSM":  "SEMICONDUCTOR",
    "INTC": "SEMICONDUCTOR", "QCOM": "SEMICONDUCTOR", "AVGO": "SEMICONDUCTOR",
    "MU":   "SEMICONDUCTOR", "AMAT": "SEMICONDUCTOR", "LRCX": "SEMICONDUCTOR",
    "KLAC": "SEMICONDUCTOR", "SOXX": "SEMICONDUCTOR",
    "MSFT": "AI_TECH", "GOOGL": "AI_TECH", "GOOG":  "AI_TECH",
    "META": "AI_TECH", "AAPL":  "AI_TECH", "AMZN":  "AI_TECH",
    "CRM":  "AI_TECH", "PLTR":  "AI_TECH", "ORCL":  "AI_TECH", "XLK":  "AI_TECH",
    "TSLA": "EV", "RIVN": "EV", "LCID": "EV", "NIO":  "EV", "XPEV": "EV", "LI":   "EV", "ARKK": "EV",
    "XOM": "ENERGY", "CVX": "ENERGY", "COP": "ENERGY", "BP":  "ENERGY", "SLB": "ENERGY", "OXY": "ENERGY", "XLE": "ENERGY",
    "JPM":  "PLATFORM", "GS":   "PLATFORM", "MS":   "PLATFORM", "BAC":  "PLATFORM", "V":    "PLATFORM", "MA":   "PLATFORM", "PYPL": "PLATFORM", "SQ":   "PLATFORM", "XLF":  "PLATFORM",
}

US_SECTOR_TO_KR: Dict[str, str] = {
    "SEMICONDUCTOR": "SEMICONDUCTOR", "AI_TECH": "AI_PLATFORM", "EV": "BATTERY", "ENERGY": "ENERGY", "PLATFORM": "PLATFORM",
}

_DOLLAR_PATTERN  = re.compile(r'\$([A-Z]{1,5})\b')
_KNOWN_PATTERN   = re.compile(r'\b(' + '|'.join(_KNOWN_TICKERS) + r')\b')

_SECTOR_KEYWORDS: Dict[str, List[str]] = {
    "SEMICONDUCTOR": ["semiconductor chips", "NVDA AMD SOXX"],
    "BATTERY":       ["EV battery", "electric vehicle lithium ARKK"],
    "AI_PLATFORM":   ["AI stocks XLK", "artificial intelligence tech"],
    "ENERGY":        ["oil energy XLE", "crude oil"],
    "PLATFORM":      ["fintech platform XLF"],
    "GENERAL":       ["stock market", "Wall Street S&P 500"],
}

def _extract_ticker_counts(texts: List[str]) -> Counter:
    counts: Counter = Counter()
    for text in texts:
        upper = text.upper()
        for m in _DOLLAR_PATTERN.finditer(upper):
            if (t := m.group(1)) in _KNOWN_TICKERS: counts[t] += 2
        for m in _KNOWN_PATTERN.finditer(upper):
            counts[m.group(1)] += 1
    return counts

def _format_mention_count(count: int) -> str:
    return f"{count / 1000:.1f}k" if count >= 1000 else str(count)

@dataclass
class Headline:
    source:     str
    sector:     str
    text:       str
    url:        str = ""
    fetched_at: str = field(default_factory=lambda: datetime.datetime.now().strftime("%H:%M:%S"))

    def log_line(self) -> str:
        return f"[{self.fetched_at}] [출처: {self.source} - 섹터: {self.sector}] 텍스트: \"{self.text}\""

@dataclass
class TickerDiscovery:
    ticker:          str
    mention_count:   int
    us_sector:       str
    kr_sector:       str
    discovery_posts: List[str] = field(default_factory=list)

@dataclass
class TickerData:
    ticker:          str
    community_posts: List[str]   
    news_headlines:  List[str]   

@dataclass
class PriceVerification:
    ticker:           str
    is_green:         bool
    daily_return_pct: float          
    close_price:      float = 0.0
    open_price:       float = 0.0
    error:            str   = ""

class RawDataLogger:
    def __init__(self, log_dir: Path | None = None) -> None:
        self._log_dir = log_dir or _get_raw_dir()
        self._log_dir.mkdir(parents=True, exist_ok=True)

    def _log_path(self) -> Path:
        return self._log_dir / "crawled.log"

    def _write(self, text: str) -> None:
        try:
            with open(self._log_path(), "a", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            logger.warning(f"[데이터로거] 파일 쓰기 실패: {exc}")

    def log(self, headlines: List[Headline]) -> None:
        if not headlines: return
        self._write("\n".join(h.log_line() for h in headlines) + "\n")
        logger.debug(f"[데이터로거] {len(headlines)}개 헤드라인 기록 완료 → {self._log_path().name}")

    def log_session_header(self, session: str) -> None:
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._write(f"\n{'─' * 60}\n[{ts}] 세션: {session}\n{'─' * 60}\n")

class SentimentCrawler:
    def __init__(self, log_dir: Path | None = None) -> None:
        self._raw_logger = RawDataLogger(log_dir)
        if not _HAS_REQUESTS: logger.warning("[감성분석크롤러] 'requests' 미설치 — 네트워크 기능 비활성화")
        if not _HAS_FEEDPARSER: logger.warning("[감성분석크롤러] 'feedparser' 미설치 — RSS 기능 비활성화")

    def discover_trending_ticker(self, max_candidates: int = 5) -> Optional[TickerDiscovery]:
        logger.info("[감성분석크롤러] 1단계 탐색 및 검증: 커뮤니티 피드 스캔 시작...")

        reddit_texts     = self._fetch_reddit_hot_raw("wallstreetbets", limit=25)
        reddit_texts    += self._fetch_reddit_hot_raw("stocks", limit=20)
        stocktwits_texts = self._fetch_stocktwits_trending_raw(limit=30)

        raw_texts = reddit_texts + stocktwits_texts
        if not raw_texts:
            logger.warning("[감성분석크롤러] 1단계 — 소셜 데이터를 수집하지 못해 탐색을 건너뜁니다.")
            return None

        counts = _extract_ticker_counts(raw_texts)
        if not counts:
            logger.info("[감성분석크롤러] 1단계 — 발견된 유효 티커가 없습니다.")
            return None

        candidates = [(ticker, count) for ticker, count in counts.most_common(max_candidates * 3) if TICKER_TO_US_SECTOR.get(ticker)][:max_candidates]
        if not candidates: return None

        for rank, (ticker, mention_count) in enumerate(candidates, start=1):
            pv = self.verify_price_action(ticker)
            if pv.is_green:
                logger.info(f"[감성분석크롤러] 1단계 검증 통과 — {ticker} ({TICKER_TO_US_SECTOR[ticker]}) 선택됨")
                return TickerDiscovery(
                    ticker=ticker, mention_count=mention_count, us_sector=TICKER_TO_US_SECTOR[ticker],
                    kr_sector=US_SECTOR_TO_KR.get(TICKER_TO_US_SECTOR[ticker], TICKER_TO_US_SECTOR[ticker]),
                    discovery_posts=[t for t in raw_texts if ticker.upper() in t.upper() or f"${ticker.upper()}" in t.upper()][:5]
                )

        logger.info("[감성분석크롤러] 1단계 — 모든 후보 티커가 하락/보합장이어서 타겟을 지정하지 않습니다.")
        return None

    def verify_price_action(self, ticker: str) -> PriceVerification:
        if not _HAS_YFINANCE: return PriceVerification(ticker=ticker, is_green=False, daily_return_pct=0.0, error="yfinance 미설치")
        try:
            import yfinance as yf
            hist = yf.Ticker(ticker).history(period="2d", auto_adjust=True)
            if hist.empty or len(hist) < 1: return PriceVerification(ticker=ticker, is_green=False, daily_return_pct=0.0, error="데이터 없음")
            close, open_ = float(hist.iloc[-1]["Close"]), float(hist.iloc[-1]["Open"])
            ret = round((close - open_) / open_ * 100, 2) if open_ > 0 else 0.0
            logger.debug(f"[가격검증] {ticker}: 시가={open_:.2f} 종가={close:.2f} 변동={ret:+.2f}% {'✓ 상승' if close > open_ else '✗ 하락'}")
            return PriceVerification(ticker=ticker, is_green=(close > open_), daily_return_pct=ret, close_price=round(close, 2), open_price=round(open_, 2))
        except Exception as exc: return PriceVerification(ticker=ticker, is_green=False, daily_return_pct=0.0, error=str(exc)[:120])

    def fetch_ticker_specific_data(self, ticker: str) -> TickerData:
        logger.info(f"[감성분석크롤러] 2단계 딥다이브: {ticker}")
        cp = self._search_reddit_for_ticker("wallstreetbets", ticker, limit=15) + self._search_reddit_for_ticker("stocks", ticker, limit=10) + self._fetch_stocktwits_symbol(ticker, limit=15)
        nh = self._fetch_yahoo_finance_ticker_rss(ticker, limit=10)
        logger.info(f"[감성분석크롤러] 2단계 완료 — {ticker}: 커뮤니티 {len(cp)}건, 뉴스 {len(nh)}건 수집됨")
        return TickerData(ticker=ticker, community_posts=cp, news_headlines=nh)

    def fetch_all_headlines(self, session: str = "MARKET") -> List[Headline]:
        self._raw_logger.log_session_header(session)
        raw = self._fetch_reddit_hot("wallstreetbets", "GENERAL", limit=10) + self._fetch_reddit_hot("stocks", "GENERAL", limit=8) + self._fetch_stocktwits_trending("GENERAL") + self._fetch_yahoo_finance_rss("market", "GENERAL") + self._fetch_google_news_rss("stock market US", "GENERAL") + self._fetch_cnbc_rss("GENERAL") + self._fetch_marketwatch_rss("GENERAL") + self._fetch_reuters_rss("GENERAL")
        deduped = self._dedup(raw)
        self._raw_logger.log(deduped)
        logger.info(f"[감성분석크롤러] 통합 수집 완료 — 총 {len(deduped)}건의 유니크 헤드라인")
        return deduped

    def fetch_sector_news(self, sector: str) -> List[Headline]:
        kw = _SECTOR_KEYWORDS.get(sector, _SECTOR_KEYWORDS["GENERAL"])
        raw = self._fetch_google_news_rss(kw[0], sector) + self._fetch_yahoo_finance_rss(kw[0], sector)
        if sector in ("SEMICONDUCTOR", "AI_PLATFORM", "BATTERY"):
            raw += self._fetch_reddit_hot("wallstreetbets", sector, limit=8, keyword=kw[0].split()[0]) + self._fetch_stocktwits_trending(sector)
        deduped = self._dedup(raw)
        self._raw_logger.log(deduped)
        logger.info(f"[감성분석크롤러] {sector} 섹터 수집 완료: {len(deduped)}건")
        return deduped

    def format_for_prompt(self, headlines: List[Headline], max_items: int = 8) -> str:
        return "\n".join(f"[{h.source.replace('/r/', '/')}] {h.text}" for h in headlines[:max_items]) if headlines else "(해당 세션의 실시간 데이터가 없습니다)"

    def _search_reddit_for_ticker(self, subreddit: str, ticker: str, limit: int = 20) -> List[str]:
        try:
            resp = _reddit_get(f"https://www.reddit.com/r/{subreddit}/search.json?q={ticker}&sort=hot&limit={limit}&restrict_sr=1", timeout=_REQUEST_TIMEOUT)
            texts = [title for post in resp.json().get("data", {}).get("children", []) if (title := post.get("data", {}).get("title", "").strip())]
            logger.debug(f"[크롤링] 레딧 r/{subreddit} 검색 ({ticker}): {len(texts)}건")
            return texts
        except Exception as exc:
            logger.debug(f"[크롤링] 레딧 r/{subreddit} 검색 에러: {exc}")
            return []

    def _fetch_stocktwits_symbol(self, ticker: str, limit: int = 20) -> List[str]:
        try:
            resp = _stocktwits_get(f"https://api.stocktwits.com/api/2/streams/symbol/{ticker}.json")
            texts = [body[:200] for msg in resp.json().get("messages", [])[:limit] if len(body := " ".join(w for w in msg.get("body", "").strip().split() if not w.startswith("http"))) >= 10]
            logger.debug(f"[크롤링] 스톡트위츠 종목 ({ticker}): {len(texts)}건")
            return texts
        except Exception as exc:
            logger.debug(f"[크롤링] 스톡트위츠 종목 에러 ({ticker}): {exc}")
            return []

    def _fetch_yahoo_finance_ticker_rss(self, ticker: str, limit: int = 10) -> List[str]:
        if not _HAS_FEEDPARSER: return []
        try:
            titles = [t for e in feedparser.parse(f"https://finance.yahoo.com/rss/headline?s={ticker}").entries[:limit] if (t := e.get("title", "").strip())]
            logger.debug(f"[크롤링] 야후 파이낸스 RSS ({ticker}): {len(titles)}건")
            return titles
        except Exception as exc:
            logger.debug(f"[크롤링] 야후 파이낸스 RSS 에러 ({ticker}): {exc}")
            return []

    def _fetch_reddit_hot_raw(self, subreddit: str, limit: int = 25) -> List[str]:
        try:
            resp = _reddit_get(f"https://www.reddit.com/r/{subreddit}/hot.json?limit={limit}", timeout=_REQUEST_TIMEOUT)
            return [p["data"].get("title", "") for p in resp.json().get("data", {}).get("children", []) if p.get("data", {}).get("title")]
        except Exception as exc:
            logger.debug(f"[크롤링] 레딧 원시 데이터 r/{subreddit} 에러: {exc}")
            return []

    def _fetch_stocktwits_trending_raw(self, limit: int = 30) -> List[str]:
        try:
            resp = _stocktwits_get("https://api.stocktwits.com/api/2/streams/trending.json")
            return [body for msg in resp.json().get("messages", [])[:limit] if (body := " ".join(w for w in msg.get("body", "").strip().split() if not w.startswith("http")))]
        except Exception as exc:
            logger.debug(f"[크롤링] 스톡트위츠 트렌딩 원시 데이터 에러: {exc}")
            return []

    def _fetch_reddit_hot(self, subreddit: str, sector: str, limit: int = 10, keyword: str = "") -> List[Headline]:
        try:
            resp = _reddit_get(f"https://www.reddit.com/r/{subreddit}/hot.json?limit={limit}", timeout=_REQUEST_TIMEOUT)
            results = []
            for post in resp.json().get("data", {}).get("children", []):
                d = post.get("data", {})
                title = d.get("title", "").strip()
                if not title or (keyword and keyword.lower() not in title.lower()): continue
                results.append(Headline(source=f"Reddit/r/{subreddit}", sector=sector, text=title, url=f"https://reddit.com{d.get('permalink', '')}"))
            return results
        except Exception as exc:
            logger.debug(f"[크롤링] 레딧 r/{subreddit} 헤드라인 에러: {exc}")
            return []

    def _fetch_stocktwits_trending(self, sector: str) -> List[Headline]:
        try:
            resp = _stocktwits_get("https://api.stocktwits.com/api/2/streams/trending.json")
            results = []
            for msg in resp.json().get("messages", [])[:12]:
                body = " ".join(w for w in msg.get("body", "").strip().split() if not w.startswith("http"))
                msg_id, username = msg.get("id"), msg.get("user", {}).get("username", "")
                if len(body) >= 10: results.append(Headline(source="StockTwits/trending", sector=sector, text=body[:200], url=f"https://stocktwits.com/{username}/message/{msg_id}" if msg_id and username else ""))
            return results
        except Exception as exc:
            logger.debug(f"[크롤링] 스톡트위츠 트렌딩 헤드라인 에러: {exc}")
            return []

    def _fetch_yahoo_finance_rss(self, query: str, sector: str) -> List[Headline]:
        if not _HAS_FEEDPARSER: return []
        try:
            feed = feedparser.parse(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={query.replace(' ', '+')}&region=US&lang=en-US")
            return [Headline(source="Yahoo Finance RSS", sector=sector, text=t, url=e.get("link", "")) for e in feed.entries[:8] if (t := e.get("title", "").strip())]
        except Exception as exc:
            logger.debug(f"[크롤링] 야후 파이낸스 RSS 에러: {exc}")
            return []

    def _fetch_google_news_rss(self, query: str, sector: str) -> List[Headline]:
        if not _HAS_FEEDPARSER: return []
        try:
            feed = feedparser.parse(f"https://news.google.com/rss/search?q={query.replace(' ', '+')}+stocks&hl=en-US&gl=US&ceid=US:en")
            return [Headline(source="Google News RSS", sector=sector, text=t, url=e.get("link", "")) for e in feed.entries[:8] if (t := e.get("title", "").strip())]
        except Exception as exc:
            logger.debug(f"[크롤링] 구글 뉴스 RSS 에러: {exc}")
            return []

    def _fetch_cnbc_rss(self, sector: str) -> List[Headline]:
        if not _HAS_FEEDPARSER: return []
        try:
            feed = feedparser.parse("https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114")
            return [Headline(source="CNBC", sector=sector, text=t, url=e.get("link", "")) for e in feed.entries[:6] if (t := e.get("title", "").strip())]
        except Exception as exc:
            logger.debug(f"[크롤링] CNBC RSS 에러: {exc}")
            return []

    def _fetch_marketwatch_rss(self, sector: str) -> List[Headline]:
        if not _HAS_FEEDPARSER: return []
        try:
            feed = feedparser.parse("https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines")
            return [Headline(source="MarketWatch", sector=sector, text=t, url=e.get("link", "")) for e in feed.entries[:6] if (t := e.get("title", "").strip())]
        except Exception as exc:
            logger.debug(f"[크롤링] 마켓워치 RSS 에러: {exc}")
            return []

    def _fetch_reuters_rss(self, sector: str) -> List[Headline]:
        if not _HAS_FEEDPARSER: return []
        try:
            feed = feedparser.parse("https://feeds.reuters.com/reuters/businessNews")
            return [Headline(source="Reuters", sector=sector, text=t, url=e.get("link", "")) for e in feed.entries[:6] if (t := e.get("title", "").strip())]
        except Exception as exc:
            logger.debug(f"[크롤링] 로이터 RSS 에러: {exc}")
            return []

    def _fetch_kr_news_rss(self, sector: str = "GENERAL") -> List[Headline]:
        """
        국내 주요 금융 뉴스 RSS 수집 (한국경제, 매일경제, 이데일리, 뉴스핌).
        한국어 헤드라인이므로 VADER-lite 영어 키워드 스코어링과 분리해서 사용.
        """
        if not _HAS_FEEDPARSER:
            return []
        _KR_FEEDS = [
            ("https://www.hankyung.com/feed/all-news",                       "한국경제"),
            ("https://www.mk.co.kr/rss/30100041/",                           "매일경제"),
            ("https://rss.edaily.co.kr/edaily/section/economy_rss.xml",      "이데일리"),
            ("https://www.newspim.com/rss/finance.xml",                      "뉴스핌"),
        ]
        results = []
        for url, name in _KR_FEEDS:
            try:
                feed = feedparser.parse(url)
                for e in feed.entries[:6]:
                    t = e.get("title", "").strip()
                    if t:
                        results.append(Headline(
                            source=f"KR/{name}", sector=sector,
                            text=t, url=e.get("link", ""),
                        ))
            except Exception as exc:
                logger.debug(f"[크롤링] {name} RSS 에러: {exc}")
        logger.debug(f"[크롤링] 국내 뉴스 RSS 수집: {len(results)}건")
        return results

    def _fetch_kr_reddit_today(self, limit: int = 20) -> List[str]:
        """
        r/korea, r/StockMarket 오늘 상위 포스트 (영어 커뮤니티, 한국 관련 논의).
        실패 시 빈 리스트 반환.
        """
        texts: List[str] = []
        for sub in ("korea", "StockMarket", "investing"):
            try:
                resp = _reddit_get(
                    f"https://www.reddit.com/r/{sub}/top.json?t=day&limit={limit}",
                    timeout=_REQUEST_TIMEOUT,
                )
                texts += [
                    p["data"].get("title", "")
                    for p in resp.json().get("data", {}).get("children", [])
                    if p.get("data", {}).get("title")
                ]
            except Exception as exc:
                logger.debug(f"[크롤링] Reddit r/{sub} 에러: {exc}")
        return texts

    def fetch_naver_news_by_date(self, date_str: str, max_items: int = 20) -> List[str]:
        """
        특정 날짜의 네이버 뉴스 3개 소스 동시 수집.

        소스별 역할 (모두 과거 날짜 지원):
          A. finance.naver.com/news/mainnews.naver?date=YYYY-MM-DD  → 증시 메인 20건
          B. news.naver.com/breakingnews/section/101/259?date=YYYYMMDD → 금융 섹션 20건
          C. news.naver.com/breakingnews/section/101/258?date=YYYYMMDD → 증권 섹션 20건
          D. news.naver.com/breakingnews/section/101/262?date=YYYYMMDD → 글로벌 경제 20건
          E. 네이버 공식 API (NAVER_CLIENT_ID/SECRET 환경변수 설정 시 추가)

        Args:
            date_str:  "YYYY-MM-DD" 형식
            max_items: 소스당 최대 수집 건수 (기본 20건)

        Returns:
            중복 제거된 뉴스 제목 리스트 (한국어)
        """
        import os

        client_id     = os.environ.get("NAVER_CLIENT_ID", "")
        client_secret = os.environ.get("NAVER_CLIENT_SECRET", "")
        date_compact  = date_str.replace("-", "")  # "20260407"

        results: List[str] = []
        seen: set = set()

        def _add(texts: List[str]) -> None:
            for t in texts:
                if t not in seen:
                    seen.add(t)
                    results.append(t)

        # Source A: 증시 메인 뉴스 — 날짜별 (과거 지원)
        try:
            _add(self._fetch_naver_finance_mainnews(date_str, max_items))
        except Exception as _e:
            logger.debug(f"[Naver] mainnews 수집 실패: {_e}")

        # Source B: 금융 섹션 (sid2=259) — 날짜별 (과거 지원)
        try:
            _add(self._fetch_naver_breakingnews("259", date_compact, max_items))
        except Exception as _e:
            logger.debug(f"[Naver] breakingnews/259 수집 실패: {_e}")

        # Source C: 증권 섹션 (sid2=258) — 날짜별 (과거 지원)
        try:
            _add(self._fetch_naver_breakingnews("258", date_compact, max_items))
        except Exception as _e:
            logger.debug(f"[Naver] breakingnews/258 수집 실패: {_e}")

        # Source D: 글로벌 경제 섹션 (sid2=262) — 날짜별 (과거 지원)
        try:
            _add(self._fetch_naver_breakingnews("262", date_compact, max_items))
        except Exception as _e:
            logger.debug(f"[Naver] breakingnews/262 수집 실패: {_e}")

        # Source E: 공식 API (NAVER_CLIENT_ID/SECRET 설정 시 추가)
        if client_id and client_secret:
            try:
                _add(self._fetch_naver_api_by_date(date_str, client_id, client_secret, max_items))
            except Exception as _e:
                logger.debug(f"[Naver] 공식 API 수집 실패: {_e}")

        logger.debug(
            f"[Naver] {date_str} 총 {len(results)}건 "
            f"(mainnews+금융+증권+글로벌{'+ API' if client_id else ''})"
        )
        return results

    @staticmethod
    def _clean_naver_title(t: str) -> str:
        """HTML 엔티티 디코딩 + 끝 점/공백 제거."""
        t = re.sub(r"&#x[0-9a-fA-F]+;", lambda m: chr(int(m.group()[3:-1], 16)), t)
        t = re.sub(r"&#(\d+);", lambda m: chr(int(m.group(1))), t)
        t = (t.replace("&#039;", "'").replace("&quot;", '"')
              .replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
              .replace("&hellip;", "…").replace("&lsquo;", "\u2018")
              .replace("&rsquo;", "\u2019").replace("&ldquo;", "\u201c")
              .replace("&rdquo;", "\u201d").replace("&middot;", "·")
              .replace("&nbsp;", " ").replace("&bull;", "•"))
        return re.sub(r"[\s.]+$", "", t).strip()

    def _fetch_naver_finance_mainnews(self, date_str: str, max_items: int) -> List[str]:
        """
        finance.naver.com/news/mainnews.naver — 증시 메인 뉴스.

        URL: https://finance.naver.com/news/mainnews.naver?date=YYYY-MM-DD
        과거 날짜 지원 (date 파라미터).  응답 인코딩: EUC-KR.
        링크 패턴: /news/news_read.naver?...
        """
        import urllib.request

        url = f"https://finance.naver.com/news/mainnews.naver?date={date_str}"
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120",
                    "Referer":    "https://finance.naver.com/",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                html = r.read().decode("euc-kr", errors="replace")

            raw = re.findall(
                r'<a[^>]+href="[^"]*news_read\.naver[^"]*"[^>]*>([^<]{5,100})</a>',
                html,
            )
            result = [c for t in raw if len((c := self._clean_naver_title(t))) > 5][:max_items]
            logger.debug(f"[Naver] mainnews {date_str}: {len(result)}건")
            return result
        except Exception as exc:
            logger.debug(f"[Naver Finance Mainnews] {date_str} 에러: {exc}")
            return []

    def _fetch_naver_breakingnews(self, sid2: str, date_compact: str, max_items: int) -> List[str]:
        """
        news.naver.com/breakingnews/section/101/{sid2}?date=YYYYMMDD — 날짜별 경제 뉴스.

        sid2별 섹션:
          259: 금융
          258: 증권
          262: 글로벌 경제
        과거 날짜 지원 (date 파라미터).  응답 인코딩: UTF-8.
        제목 패턴: <strong class="sa_text_strong">...</strong>
        """
        import urllib.request

        url = f"https://news.naver.com/breakingnews/section/101/{sid2}?date={date_compact}"
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120"},
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                html = r.read().decode("utf-8", errors="replace")

            raw = re.findall(
                r'<strong[^>]*class="sa_text_strong"[^>]*>([^<]{5,120})</strong>',
                html,
            )
            result = [c for t in raw if len((c := self._clean_naver_title(t))) > 5][:max_items]
            logger.debug(f"[Naver] breakingnews/101/{sid2} {date_compact}: {len(result)}건")
            return result
        except Exception as exc:
            logger.debug(f"[Naver Breakingnews] 101/{sid2} {date_compact} 에러: {exc}")
            return []

    def _fetch_naver_api_by_date(
        self, date_str: str, client_id: str, client_secret: str, max_items: int
    ) -> List[str]:
        """
        네이버 공식 뉴스 검색 API — 경제·주식 키워드 검색 후 pubDate 날짜 필터.

        API 명세: https://developers.naver.com/docs/serviceapi/search/news/news.md
        날짜 파라미터 없음 → sort=date 정렬 후 pubDate로 필터링.
        """
        import urllib.request, urllib.parse, json

        _MONTH_MAP = {
            "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
            "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
            "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
        }

        results: List[str] = []
        for query in ("코스피 코스닥", "주식시장", "증시"):
            try:
                qs  = urllib.parse.urlencode({"query": query, "display": 30, "sort": "date"})
                req = urllib.request.Request(
                    f"https://openapi.naver.com/v1/search/news.json?{qs}",
                    headers={
                        "X-Naver-Client-Id":     client_id,
                        "X-Naver-Client-Secret": client_secret,
                    },
                )
                with urllib.request.urlopen(req, timeout=8) as r:
                    items = json.loads(r.read().decode("utf-8")).get("items", [])

                for item in items:
                    pub = item.get("pubDate", "")
                    # RFC 2822: "Mon, 07 Apr 2026 09:00:00 +0900"
                    m = re.search(r"(\d{2}) (\w{3}) (\d{4})", pub)
                    if m:
                        art_date = f"{m.group(3)}-{_MONTH_MAP.get(m.group(2), '00')}-{m.group(1)}"
                        if art_date == date_str:
                            title = re.sub(r"<[^>]+>", "", item.get("title", "")).strip()
                            if title:
                                results.append(title)
            except Exception as exc:
                logger.debug(f"[Naver API] query={query!r} 에러: {exc}")

            if len(results) >= max_items:
                break

        return results[:max_items]

    def _fetch_naver_html_by_date(self, date_compact: str, max_items: int) -> List[str]:
        """
        news.naver.com 경제 섹션 — ?date=YYYYMMDD 파라미터로 과거 날짜 지원.

        URL: https://news.naver.com/main/list.naver?mode=LSD&mid=sec&sid1=101&date=YYYYMMDD
          sid1=101: 경제 섹션
        응답 인코딩: EUC-KR (Content-Type 헤더 기준)
        """
        import urllib.request

        url = (
            "https://news.naver.com/main/list.naver"
            f"?mode=LSD&mid=sec&sid1=101&date={date_compact}"
        )
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120"},
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                html = r.read().decode("euc-kr", errors="replace")

            # dl > dt > a 구조에서 제목 추출
            titles = re.findall(
                r'<dt[^>]*>\s*(?:<span[^>]*>[^<]*</span>\s*)?'
                r'<a[^>]*href="[^"]*article[^"]*"[^>]*>([^<]+)</a>',
                html,
            )
            cleaned = [
                re.sub(r"&#0*34;", '"', t)
                  .replace("&#039;", "'").replace("&amp;", "&")
                  .replace("&lt;", "<").replace("&gt;", ">")
                  .replace("&hellip;", "…").strip()
                for t in titles
                if t.strip()
            ]
            return [c for c in cleaned if len(c) > 3][:max_items]
        except Exception as exc:
            logger.debug(f"[Naver HTML] {date_compact} 에러: {exc}")
            return []

    def _fetch_naver_finance_html(self, date_compact: str, max_items: int) -> List[str]:
        """
        finance.naver.com 뉴스 — 날짜별 페이지 (2차 fallback).

        URL: https://finance.naver.com/news/news_list.naver?mode=LSS2D&section_id=101&section_id2=258&date=YYYYMMDD
        응답 인코딩: EUC-KR
        실제 링크 패턴: /news/news_read.naver?...
        """
        import urllib.request

        url = (
            "https://finance.naver.com/news/news_list.naver"
            f"?mode=LSS2D&section_id=101&section_id2=258&date={date_compact}"
        )
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120",
                    "Referer":    "https://finance.naver.com/",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                html = r.read().decode("euc-kr", errors="replace")

            # finance.naver.com: /news/news_read.naver 패턴
            titles = re.findall(
                r'<a[^>]+href="[^"]*news_read\.naver[^"]*"[^>]*>([^<]{5,100})</a>',
                html,
            )
            cleaned = [
                re.sub(r"[\s.]+$", "",        # 끝 '. .' 제거
                re.sub(r"&#0*34;", '"', t)
                  .replace("&#039;", "'").replace("&amp;", "&")
                  .replace("&hellip;", "…").strip())
                for t in titles
                if len(t.strip()) > 5
            ]
            return [c for c in cleaned if len(c) > 5][:max_items]
        except Exception as exc:
            logger.debug(f"[Naver Finance HTML] {date_compact} 에러: {exc}")
            return []

    @staticmethod
    def _dedup(headlines: List[Headline]) -> List[Headline]:
        seen = set()
        return [h for h in headlines if not (key := h.text.lower()[:80]) in seen and not seen.add(key)]