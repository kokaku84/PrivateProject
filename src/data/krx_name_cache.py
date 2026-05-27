"""
KRX Name Cache — dynamic Korean company name lookup.

Build priority:
  1. kind.krx.co.kr bulk download (2768+ listings, EUC-KR encoded HTML table)
  2. Disk cache from previous run   (data/krx_names.json)
  3. Per-ticker yfinance fallback    (English shortName)
  4. Graceful degradation           ("종목 {ticker}")

Usage:
    from src.data.krx_name_cache import krx_name_cache
    krx_name_cache.build()          # call once at startup
    name = krx_name_cache.get("000660")  # → "SK하이닉스"
"""

from __future__ import annotations

import datetime
import io
import json
import logging
import time as _time
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)

_DISK_CACHE_PATH = Path(__file__).resolve().parents[2] / "data" / "krx_names.json"
_DISK_CACHE_MAX_AGE_SECONDS = 86400  # 24시간 — 이 안에 재실행하면 네트워크 콜 없음

# Baseline seed — covers the universe tickers so the cache is useful even
# when both the network call and the disk cache are unavailable.
_SEED: Dict[str, str] = {
    "114800": "KODEX 인버스",
    "005930": "삼성전자",
    "000660": "SK하이닉스",
    "000990": "DB하이텍",
    "042700": "한미반도체",
    "373220": "LG에너지솔루션",
    "086520": "에코프로비엠",
    "247540": "에코프로",
    "003670": "POSCO퓨처엠",
    "035420": "NAVER",
    "035720": "카카오",
    "304100": "솔루스첨단소재",
    "328130": "루트로닉",
    "096770": "SK이노베이션",
    "010950": "S-Oil",
    "267250": "HD현대중공업",
    "078930": "GS홀딩스",
    "251270": "넷마블",
    "041510": "SM엔터테인먼트",
    "293490": "카카오게임즈",
    "067160": "한빛소프트",
    # BIO
    "068270": "셀트리온",
    "207940": "삼성바이오로직스",
    "326030": "SK바이오사이언스",
    "145020": "휴젤",
    # FINANCE
    "105560": "KB금융",
    "055550": "신한지주",
    "086790": "하나금융지주",
    "316140": "우리금융지주",
    # DEFENSE
    "012450": "한화에어로스페이스",
    "047810": "한국항공우주",
    "082740": "한화시스템",
    "000880": "한화",
    # ENTERTAINMENT
    "035900": "JYP엔터테인먼트",
    "352820": "하이브",
    "122870": "YG엔터테인먼트",
    # AUTOMOBILE
    "005380": "현대차",
    "000270": "기아",
    "012330": "현대모비스",
    "023810": "인지컨트롤스",
    # SHIPBUILDING
    "009540": "HD한국조선해양",
    "010140": "삼성중공업",
    "042660": "한화오션",
    "329180": "HD현대중공업",
    # SOFTWARE / GAME
    "259960": "크래프톤",
    "112040": "위메이드",
    "036570": "엔씨소프트",
    "263750": "펄어비스",
}

_KRX_CORP_URL = (
    "http://kind.krx.co.kr/corpgeneral/corpList.do"
    "?method=download&searchType=13"
)
_KRX_HEADERS = {"User-Agent": "Mozilla/5.0 (Chrome/78.0.3904.87)"}


class KRXNameCache:
    """
    Hybrid KRX Korean company name resolver.

    Priority at `get()`:
        in-memory cache → per-ticker yfinance lookup → seed fallback
    """

    def __init__(self) -> None:
        self._cache: Dict[str, str] = dict(_SEED)
        self._built = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(self) -> None:
        """
        Populate the in-memory cache.  Safe to call at startup; never raises.

        Priority chain (first success wins):
          0. Fresh disk cache (< 24h) — 네트워크 없이 즉시 로드 (재실행 시 0ms)
          1. FinanceDataReader fdr.StockListing('KRX')  — full dynamic list
          2. kind.krx.co.kr bulk download (EUC-KR HTML) — fallback HTTP scrape
          3. Stale disk cache — last resort
          4. Static seed (68 curated entries) — always applied last as override
        """
        # 0단계: 디스크 캐시가 24시간 이내면 네트워크 건너뜀
        if self._is_disk_cache_fresh():
            loaded = self._try_disk_cache()
            self._cache.update(_SEED)
            self._built = True
            logger.info(f"[KRXNameCache] Ready — {len(self._cache)} Korean names loaded.")
            return

        loaded = self._try_fdr_listing()
        if not loaded:
            loaded = self._try_krx_bulk()
        if not loaded:
            loaded = self._try_disk_cache()
        # Seed entries always override downloaded data — KRX can have stale/wrong names
        self._cache.update(_SEED)
        if loaded:
            self._save_disk_cache()
        self._built = True
        logger.info(f"[KRXNameCache] Ready — {len(self._cache)} Korean names loaded.")

    def get(self, ticker: str, fallback_yfinance: bool = True) -> str:
        """
        Return the Korean company name for a KRX 6-digit ticker.
        If not in cache and fallback_yfinance=True, attempts a live yfinance lookup.
        """
        name = self._cache.get(ticker)
        if name:
            return name

        if fallback_yfinance:
            name = self._yfinance_lookup(ticker)
            if name:
                self._cache[ticker] = name
                return name

        return f"종목 {ticker}"

    # ------------------------------------------------------------------
    # Loaders
    # ------------------------------------------------------------------

    def _try_fdr_listing(self) -> bool:
        """
        Try FinanceDataReader fdr.StockListing('KRX') for full Korean name list.

        Returns True and populates cache if successful; False on ImportError or API failure.
        Typical columns: Symbol, Name, Market, Sector — may vary by fdr version.
        """
        try:
            import FinanceDataReader as fdr
            df = fdr.StockListing("KRX")
            if df is None or df.empty:
                logger.warning("[KRXNameCache] fdr.StockListing('KRX') returned empty.")
                return False

            code_col = next(
                (c for c in df.columns if c in ("Symbol", "Code", "종목코드")), None
            )
            name_col = next(
                (c for c in df.columns if c in ("Name", "회사명", "종목명")), None
            )
            if not code_col or not name_col:
                logger.warning(
                    f"[KRXNameCache] fdr: unexpected columns {list(df.columns)[:6]}"
                )
                return False

            count = 0
            for _, row in df.iterrows():
                ticker = str(row[code_col]).strip().zfill(6)
                name   = str(row[name_col]).strip()
                if ticker and name and name not in ("nan", ""):
                    self._cache[ticker] = name
                    count += 1

            logger.info(f"[KRXNameCache] FinanceDataReader OK — {count} KRX names loaded.")
            return count > 0

        except ImportError:
            logger.debug("[KRXNameCache] FinanceDataReader not installed — skipping.")
            return False
        except Exception as exc:
            logger.warning(f"[KRXNameCache] FinanceDataReader FAILED: {exc}")
            return False

    def _try_krx_bulk(self) -> bool:
        """Download the full KRX listing from kind.krx.co.kr (EUC-KR HTML table)."""
        try:
            import requests
            import pandas as pd

            resp = requests.get(_KRX_CORP_URL, headers=_KRX_HEADERS, timeout=15)
            resp.raise_for_status()
            html_text = resp.content.decode("euc-kr", errors="replace")
            dfs = pd.read_html(io.StringIO(html_text), header=0)
            if not dfs:
                logger.warning("[KRXNameCache] KRX bulk download: empty table.")
                return False

            df = dfs[0]
            # Identify name and code columns by searching for expected Korean headers
            col_names = list(df.columns)
            name_col = next((c for c in col_names if "회사명" in str(c)), None)
            code_col = next((c for c in col_names if "종목코드" in str(c)), None)

            if not name_col or not code_col:
                logger.warning(
                    f"[KRXNameCache] KRX bulk download: unexpected columns {col_names[:5]}"
                )
                return False

            count = 0
            for _, row in df.iterrows():
                ticker = str(row[code_col]).strip().zfill(6)
                name   = str(row[name_col]).strip()
                if ticker and name and name != "nan":
                    self._cache[ticker] = name
                    count += 1

            logger.info(f"[KRXNameCache] KRX bulk download OK — {count} entries loaded.")
            return count > 0

        except Exception as exc:
            logger.warning(f"[KRXNameCache] KRX bulk download FAILED: {exc}")
            return False

    def _is_disk_cache_fresh(self) -> bool:
        """디스크 캐시가 _DISK_CACHE_MAX_AGE_SECONDS 이내면 True."""
        try:
            if not _DISK_CACHE_PATH.exists():
                return False
            age = _time.time() - _DISK_CACHE_PATH.stat().st_mtime
            return age < _DISK_CACHE_MAX_AGE_SECONDS
        except Exception:
            return False

    def _try_disk_cache(self) -> bool:
        """Load the previously saved JSON disk cache."""
        try:
            if not _DISK_CACHE_PATH.exists():
                return False
            with open(_DISK_CACHE_PATH, "r", encoding="utf-8") as f:
                data: Dict[str, str] = json.load(f)
            self._cache.update(data)
            logger.info(
                f"[KRXNameCache] Disk cache loaded — {len(data)} entries "
                f"from {_DISK_CACHE_PATH.name}"
            )
            return True
        except Exception as exc:
            logger.warning(f"[KRXNameCache] Disk cache load FAILED: {exc}")
            return False

    def _save_disk_cache(self) -> None:
        """Persist current in-memory cache to disk for future runs."""
        try:
            _DISK_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(_DISK_CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(self._cache, f, ensure_ascii=False, indent=2)
            logger.debug(
                f"[KRXNameCache] Disk cache saved — {len(self._cache)} entries."
            )
        except Exception as exc:
            logger.warning(f"[KRXNameCache] Disk cache save FAILED: {exc}")

    def _yfinance_lookup(self, ticker: str) -> Optional[str]:
        """Per-ticker yfinance fallback — returns shortName (usually English)."""
        try:
            import yfinance as yf
            info = yf.Ticker(f"{ticker}.KS").info
            name = info.get("shortName") or info.get("longName")
            if name:
                logger.debug(f"[KRXNameCache] yfinance fallback: {ticker} → {name}")
                return name
        except Exception as exc:
            logger.debug(f"[KRXNameCache] yfinance fallback FAILED for {ticker}: {exc}")
        return None


# Module-level singleton
krx_name_cache = KRXNameCache()
