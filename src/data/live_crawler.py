"""
LiveMarketCrawler — B안: 12개 전 섹터 확장 및 0.01% 정밀도 보정 통합본
개선: 티커별 독립 시계열 추출, 데이터 신선도 자동 검증, 원자재/환율 정밀 트래킹
신규: 미 선물 지수 + 배당/인컴 ETF 레이더 + 밈(Meme) 주식/코인 하이프 트래커
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import pandas as pd
import yfinance as yf
from src.utils.logger import logger
from typing import Dict, Optional

@dataclass
class USSentimentSnapshot:
    global_index:           float
    sector_scores:          Dict[str, float]
    etf_changes:            Dict[str, float]
    # 주요 지수
    vix:                    float = 0.0
    vix_change_pct:         float = 0.0
    nasdaq_change_pct:      float = 0.0
    sp500_change_pct:       float = 0.0
    dow_change_pct:         float = 0.0
    # 선물 지수
    nasdaq_futures_pct:     float = 0.0
    sp500_futures_pct:      float = 0.0
    # 원자재 / 환율
    gold_price:             float = 0.0
    gold_change_pct:        float = 0.0
    usdkrw:                 float = 0.0
    usdkrw_change_pct:      float = 0.0
    oil_price:              float = 0.0
    oil_change_pct:         float = 0.0
    copper_change_pct:      float = 0.0
    # 배당/인컴 ETF 레이더
    yield_etf_changes:      Dict[str, float] = field(default_factory=dict)
    # 🚀 밈(Meme) 자산 하이프 트래커 (신규)
    meme_assets:            Dict[str, float] = field(default_factory=dict)
    last_market_date:       str  = ""
    source:                 str  = "YFINANCE"


class USLiveCrawler:
    _SECTOR_MAP = {
        # Tier 1 (12개)
        "SEMICONDUCTOR":    "SOXX",  "AI_PLATFORM":     "XLK",
        "BATTERY":          "ARKK",  "ENERGY":           "XLE",
        "FINANCE":          "XLF",   "BIO":              "XLV",
        "ENTERTAINMENT":    "XLC",   "AUTOMOBILE":       "XLY",
        "DEFENSE":          "ITA",   "REIT":             "VNQ",
        "UTILITIES":        "XLU",   "CONSUMER_STAPLES": "XLP",
        # Tier 2 (3개, β 낮음 — SectorRouter에서 신뢰도 축소)
        "SOFTWARE":         "IGV",
        "ROBOT_AI_HW":      "ROBO",
        "SHIPBUILDING":     "BDRY",
    }
    _INDICES     = ["QQQ", "SPY", "^VIX", "^DJI"]
    _MACRO       = ["GC=F", "KRW=X", "CL=F", "HG=F", "NQ=F", "ES=F"]
    _YIELD_ETFS  = ["SCHD", "TSLY", "NVDY", "CONY", "MSFO", "AMZY"]
    _MEME_ASSETS = ["GME", "AMC", "DJT", "DOGE-USD", "PEPE-USD", "SHIB-USD"] # 밈 주식 및 코인
    
    _ALL_TICKERS = list(_SECTOR_MAP.values()) + _INDICES + _MACRO + _YIELD_ETFS + _MEME_ASSETS

    def fetch_snapshot(self) -> Optional[USSentimentSnapshot]:
        # ── 백테스트 모드: 스냅샷 로드 or 중립값 반환 ─────────────────────────
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is not None:
            from src.data import snapshot_store as _ss
            import datetime as _dt
            _date_str = _BD.isoformat()
            stored = _ss.load_us_sentiment(_date_str)
            if stored is not None:
                logger.info(f"[USLiveCrawler] 백테스트 {_date_str} US 스냅샷 로드")
                # dict → USSentimentSnapshot 재구성
                return USSentimentSnapshot(
                    global_index        = stored.get("global_index", 1.0),
                    sector_scores       = stored.get("sector_scores", {}),
                    etf_changes         = stored.get("etf_changes", {}),
                    vix                 = stored.get("vix", 20.0),
                    vix_change_pct      = stored.get("vix_change_pct", 0.0),
                    nasdaq_change_pct   = stored.get("nasdaq_change_pct", 0.0),
                    sp500_change_pct    = stored.get("sp500_change_pct", 0.0),
                    dow_change_pct      = stored.get("dow_change_pct", 0.0),
                    nasdaq_futures_pct  = stored.get("nasdaq_futures_pct", 0.0),
                    sp500_futures_pct   = stored.get("sp500_futures_pct", 0.0),
                    gold_price          = stored.get("gold_price", 0.0),
                    gold_change_pct     = stored.get("gold_change_pct", 0.0),
                    usdkrw              = stored.get("usdkrw", 1300.0),
                    usdkrw_change_pct   = stored.get("usdkrw_change_pct", 0.0),
                    oil_price           = stored.get("oil_price", 0.0),
                    oil_change_pct      = stored.get("oil_change_pct", 0.0),
                    copper_change_pct   = stored.get("copper_change_pct", 0.0),
                    yield_etf_changes   = stored.get("yield_etf_changes", {}),
                    meme_assets         = stored.get("meme_assets", {}),
                    last_market_date    = stored.get("last_market_date", _date_str),
                )
            else:
                logger.warning(f"[USLiveCrawler] 백테스트 {_date_str} US 스냅샷 없음 — 중립값 반환")
                neutral = _ss.neutral_us_sentiment()
                return USSentimentSnapshot(
                    global_index     = neutral["global_index"],
                    sector_scores    = neutral["sector_scores"],
                    etf_changes      = neutral["etf_changes"],
                    vix              = neutral["vix"],
                    last_market_date = _date_str,
                )

        # ── 라이브 모드: 핵심 지수 배치 분리 + 재시도 + 스냅샷 저장 ─────────────
        import time as _time
        _today_str = datetime.now().strftime("%Y-%m-%d")
        _CORE_LIVE   = ["QQQ", "SPY", "^VIX", "^DJI", "GC=F", "KRW=X", "CL=F", "HG=F", "NQ=F", "ES=F"]
        _SECTOR_LIVE = list(self._SECTOR_MAP.values())
        _OTHER_LIVE  = self._YIELD_ETFS + self._MEME_ASSETS

        try:
            # 1단계: 핵심 지수 다운로드 (최대 2회 재시도, 3초 간격)
            core_data = None
            for _attempt in range(3):
                try:
                    core_data = yf.download(
                        _CORE_LIVE, period="2d", interval="1d",
                        group_by="ticker", progress=False,
                        auto_adjust=False, repair=False, ignore_tz=True,
                    )
                    if not core_data.empty:
                        break
                    logger.warning(f"[USLiveCrawler] 핵심 지수 빈 데이터, 재시도 {_attempt+1}/2...")
                except Exception as _ce:
                    logger.warning(f"[USLiveCrawler] 재시도 {_attempt+1}/2... ({_ce})")
                if _attempt < 2:
                    _time.sleep(3)

            if core_data is None or core_data.empty:
                logger.warning(
                    "[USLiveCrawler] 핵심 지수 3회 시도 모두 실패 → stooq/CBOE 폴백 시도"
                )
                return self._fetch_fallback_snapshot(_today_str)

            last_date = core_data.index[-1]
            if hasattr(last_date, "tzinfo") and last_date.tzinfo is not None:
                last_date = last_date.tz_convert(None)

            # 2단계: 섹터 ETF + 기타 (실패해도 핵심 지수로 partial 스냅샷 허용)
            try:
                other_data = yf.download(
                    _SECTOR_LIVE + _OTHER_LIVE, period="2d", interval="1d",
                    group_by="ticker", progress=False,
                    auto_adjust=False, repair=False, ignore_tz=True,
                )
                if not other_data.empty:
                    data = pd.concat([core_data, other_data], axis=1)
                    logger.info("[USLiveCrawler] 핵심 지수 수집 완료, 섹터 ETF 부분 수집")
                else:
                    data = core_data
                    logger.warning("[USLiveCrawler] 섹터 ETF 빈 데이터 — 핵심 지수만 사용")
            except Exception as _se:
                logger.warning(f"[USLiveCrawler] 섹터 ETF 수집 실패 (핵심 지수만 사용): {_se}")
                data = core_data

            snapshot = self._parse_snapshot(data, last_date.strftime("%Y-%m-%d"))

            if snapshot is not None:
                try:
                    from src.data import snapshot_store as _ss
                    import dataclasses
                    _ss.save_us_sentiment(
                        last_date.strftime("%Y-%m-%d"),
                        dataclasses.asdict(snapshot),
                    )
                    logger.debug(f"[SnapshotStore] US 감성 스냅샷 저장 → {last_date.strftime('%Y-%m-%d')}")
                except Exception as _se:
                    logger.warning(f"[SnapshotStore] US 저장 실패(무시): {_se}")

            return snapshot
        except Exception as e:
            logger.warning(f"[USLiveCrawler] yfinance 예외: {e} → stooq/CBOE 폴백 시도")
            return self._fetch_fallback_snapshot(_today_str)

    def _fetch_fallback_snapshot(self, today_str: str) -> Optional[USSentimentSnapshot]:
        """
        yfinance 실패 시 3계층 폴백. API 키 불필요, 무료 무제한.

        계층 1: yahooquery — 다른 Yahoo 엔드포인트, ETF + 선물 전체 커버
        계층 2: akshare(ETF) + Yahoo v8 직접(선물) — Yahoo 완전 독립(ETF)
        계층 3: CBOE(VIX) + FRED(Oil/KRW) — 매크로만, 섹터ETF 중립처리
        """
        import time as _time

        # ── 계층 1: yahooquery ────────────────────────────────────────────────
        snap = self._try_yahooquery(today_str)
        if snap is not None:
            return snap

        logger.warning("[Fallback] yahooquery 실패 → akshare + Yahoo v8 직접 시도")
        _time.sleep(2)

        # ── 계층 2: akshare(ETF) + Yahoo v8 직접(선물) ───────────────────────
        snap = self._try_akshare_yahoo_direct(today_str)
        if snap is not None:
            return snap

        logger.warning("[Fallback] akshare/Yahoo직접 실패 → CBOE/FRED 최소 폴백")

        # ── 계층 3: CBOE + FRED (VIX + 매크로만) ─────────────────────────────
        return self._try_cboe_fred(today_str)

    def _try_yahooquery(self, today_str: str) -> Optional[USSentimentSnapshot]:
        """계층1: yahooquery — yfinance와 다른 Yahoo 엔드포인트, ETF+선물 전체."""
        try:
            from yahooquery import Ticker
            _all = list(self._SECTOR_MAP.values()) + ["QQQ", "SPY", "^DJI"] + \
                   ["NQ=F", "ES=F", "GC=F", "CL=F", "HG=F", "KRW=X"] + \
                   self._YIELD_ETFS + self._MEME_ASSETS
            t = Ticker(_all, asynchronous=False)
            hist = t.history(period="5d", interval="1d")
            if hist is None or (hasattr(hist, "empty") and hist.empty):
                return None
            # yahooquery 반환: MultiIndex (symbol, date)
            closes = hist["close"].unstack(level=0) if isinstance(hist.index, pd.MultiIndex) else None
            if closes is None or closes.empty:
                return None
            closes = closes.sort_index().tail(5)
            if len(closes) < 2:
                return None

            changes: Dict[str, float]    = {}
            raw_prices: Dict[str, float] = {}
            for ticker in _all:
                try:
                    s = closes[ticker].dropna()
                    if len(s) >= 2:
                        curr, prev = float(s.iloc[-1]), float(s.iloc[-2])
                        if prev > 0:
                            changes[ticker]    = (curr - prev) / prev
                            raw_prices[ticker] = curr
                except Exception:
                    pass

            if not raw_prices:
                return None

            market_date = closes.index[-1].strftime("%Y-%m-%d") \
                if hasattr(closes.index[-1], "strftime") else today_str
            snap = self._build_snapshot(changes, raw_prices, market_date, "YAHOOQUERY")
            covered = len(raw_prices)
            logger.warning(
                f"[Fallback-yahooquery] 완료 — {covered}/{len(_all)}개 티커 "
                f"| global_index={snap.global_index:.3f} | VIX={snap.vix:.1f}"
            )
            self._save_snapshot(snap, market_date)
            return snap
        except Exception as e:
            logger.warning(f"[Fallback-yahooquery] 예외: {e}")
            return None

    def _try_akshare_yahoo_direct(self, today_str: str) -> Optional[USSentimentSnapshot]:
        """계층2: akshare(ETF, Sina Finance) + Yahoo v8 직접(선물). Yahoo 독립 ETF."""
        import requests, io as _io, urllib.parse

        changes: Dict[str, float]    = {}
        raw_prices: Dict[str, float] = {}

        # 2a. akshare — ETF (Sina Finance 미러, Yahoo 완전 독립)
        try:
            import akshare as ak
            _etf_list = list(self._SECTOR_MAP.values()) + ["QQQ", "SPY"]
            _ok = 0
            for ticker in _etf_list:
                try:
                    df = ak.stock_us_daily(symbol=ticker, adjust="")
                    df["date"] = pd.to_datetime(df["date"])
                    df = df.sort_values("date").tail(5)
                    if len(df) >= 2:
                        curr = float(df["close"].iloc[-1])
                        prev = float(df["close"].iloc[-2])
                        if prev > 0:
                            changes[ticker]    = (curr - prev) / prev
                            raw_prices[ticker] = curr
                            _ok += 1
                except Exception:
                    pass
            logger.info(f"[Fallback-akshare] ETF {_ok}/{len(_etf_list)}개 로드")
        except ImportError:
            logger.warning("[Fallback-akshare] akshare 미설치")

        # 2b. Yahoo Finance v8 직접 — 선물 + 지수 (ETF와 독립 경로)
        _yahoo_direct = {
            "NQ=F": "NQ%3DF", "ES=F": "ES%3DF", "GC=F": "GC%3DF",
            "CL=F": "CL%3DF", "HG=F": "HG%3DF",
            "KRW=X": "KRW%3DX", "^DJI": "%5EDJI", "^VIX": "%5EVIX",
            "QQQ": "QQQ",  "SPY": "SPY",
        }
        _headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                                   "Chrome/124.0.0.0 Safari/537.36",
                    "Accept": "application/json"}
        _ok_direct = 0
        for yf_key, enc in _yahoo_direct.items():
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?interval=1d&range=5d"
                r = requests.get(url, headers=_headers, timeout=8)
                result = r.json()["chart"]["result"][0]
                closes_raw = result["indicators"]["quote"][0]["close"]
                closes_raw = [x for x in closes_raw if x is not None]
                if len(closes_raw) >= 2:
                    curr, prev = closes_raw[-1], closes_raw[-2]
                    if prev > 0:
                        changes[yf_key]    = (curr - prev) / prev
                        raw_prices[yf_key] = curr
                        _ok_direct += 1
            except Exception:
                pass
        logger.info(f"[Fallback-Yahoo직접] {_ok_direct}/{len(_yahoo_direct)}개 로드")

        if not raw_prices:
            return None

        market_date = today_str
        snap = self._build_snapshot(changes, raw_prices, market_date, "AKSHARE_YAHOO_DIRECT")
        covered = len(raw_prices)
        logger.warning(
            f"[Fallback-akshare+Yahoo직접] 완료 — {covered}개 티커 "
            f"| global_index={snap.global_index:.3f} | VIX={snap.vix:.1f}"
        )
        self._save_snapshot(snap, market_date)
        return snap

    def _try_cboe_fred(self, today_str: str) -> Optional[USSentimentSnapshot]:
        """계층3: CBOE(VIX) + FRED(Oil/KRW) 최소 폴백. 섹터ETF 중립처리."""
        import requests, io as _io

        changes: Dict[str, float]    = {}
        raw_prices: Dict[str, float] = {}
        market_date = today_str

        def _fred(series_id: str, yf_key: str) -> None:
            try:
                url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
                r = requests.get(url, timeout=10)
                df = pd.read_csv(_io.StringIO(r.text), header=0, names=["date", "value"])
                df = df[df["value"] != "."].copy()
                df["value"] = pd.to_numeric(df["value"], errors="coerce")
                df = df.dropna().tail(10)
                if len(df) >= 2:
                    curr, prev = float(df["value"].iloc[-1]), float(df["value"].iloc[-2])
                    if prev > 0:
                        changes[yf_key]    = (curr - prev) / prev
                        raw_prices[yf_key] = curr
            except Exception as e:
                logger.debug(f"[Fallback-FRED] {series_id}: {e}")

        # CBOE VIX
        try:
            resp = requests.get(
                "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
                timeout=10)
            resp.raise_for_status()
            vix_df = pd.read_csv(_io.StringIO(resp.text))
            vix_df.columns = [c.strip() for c in vix_df.columns]
            vix_df["DATE"] = pd.to_datetime(vix_df["DATE"])
            vix_df = vix_df.sort_values("DATE").tail(10)
            if len(vix_df) >= 2:
                curr_v = float(vix_df["CLOSE"].iloc[-1])
                prev_v = float(vix_df["CLOSE"].iloc[-2])
                changes["^VIX"]    = (curr_v - prev_v) / prev_v if prev_v > 0 else 0.0
                raw_prices["^VIX"] = curr_v
                market_date = vix_df["DATE"].iloc[-1].strftime("%Y-%m-%d")
        except Exception as e:
            logger.warning(f"[Fallback-CBOE] VIX 실패: {e}")

        _fred("DCOILWTICO", "CL=F")
        _fred("DEXKOUS",    "KRW=X")
        if "^VIX" not in raw_prices:
            _fred("VIXCLS", "^VIX")

        if "^VIX" not in raw_prices:
            logger.critical(
                "[Fallback] CBOE/FRED 전체 실패 — 네트워크 점검 필요. 라이브 실행 중단."
            )
            return None

        # 섹터 ETF 없음 → 중립(0.5), VIX fear_penalty만 반영
        actual_vix   = raw_prices.get("^VIX", 20.0)
        fear_penalty = max(0.0, (actual_vix - 20) / 100)
        sector_scores = {s: 0.5 for s in self._SECTOR_MAP}

        snap = USSentimentSnapshot(
            global_index       = max(0.1, min(0.95, 0.5 - fear_penalty)),
            sector_scores      = sector_scores,
            etf_changes        = {},
            vix                = actual_vix,
            vix_change_pct     = changes.get("^VIX", 0.0) * 100,
            nasdaq_change_pct  = 0.0,
            sp500_change_pct   = 0.0,
            dow_change_pct     = 0.0,
            nasdaq_futures_pct = 0.0,
            sp500_futures_pct  = 0.0,
            gold_price         = 0.0,
            gold_change_pct    = 0.0,
            usdkrw             = raw_prices.get("KRW=X", 0.0),
            usdkrw_change_pct  = changes.get("KRW=X",  0.0) * 100,
            oil_price          = raw_prices.get("CL=F", 0.0),
            oil_change_pct     = changes.get("CL=F",   0.0) * 100,
            copper_change_pct  = 0.0,
            yield_etf_changes  = {},
            meme_assets        = {},
            last_market_date   = market_date,
            source             = "CBOE_FRED_FALLBACK",
        )
        logger.warning(
            f"[Fallback-CBOE/FRED] VIX={snap.vix:.1f} | global={snap.global_index:.3f} "
            f"| Oil={snap.oil_price:.1f} | KRW={snap.usdkrw:.0f} | 섹터중립"
        )
        self._save_snapshot(snap, market_date)
        return snap

    def _build_snapshot(
        self,
        changes: Dict[str, float],
        raw_prices: Dict[str, float],
        market_date: str,
        source: str,
    ) -> USSentimentSnapshot:
        """changes/raw_prices dict → USSentimentSnapshot 조립 (_parse_snapshot과 동일 로직)."""
        sector_scores = {
            s: max(0.0, min(1.0, 0.5 + changes.get(t, 0.0) * 10))
            for s, t in self._SECTOR_MAP.items()
        }
        actual_vix   = raw_prices.get("^VIX", 20.0)
        raw_avg      = sum(sector_scores.values()) / len(sector_scores)
        fear_penalty = max(0.0, (actual_vix - 20) / 100)
        return USSentimentSnapshot(
            global_index       = max(0.1, min(0.95, raw_avg - fear_penalty)),
            sector_scores      = sector_scores,
            etf_changes        = {t: changes.get(t, 0.0) for t in self._SECTOR_MAP.values()},
            vix                = actual_vix,
            vix_change_pct     = changes.get("^VIX", 0.0) * 100,
            nasdaq_change_pct  = changes.get("QQQ",  0.0) * 100,
            sp500_change_pct   = changes.get("SPY",  0.0) * 100,
            dow_change_pct     = changes.get("^DJI", 0.0) * 100,
            nasdaq_futures_pct = (changes.get("NQ=F") or changes.get("QQQ", 0.0)) * 100,
            sp500_futures_pct  = (changes.get("ES=F") or changes.get("SPY",  0.0)) * 100,
            gold_price         = raw_prices.get("GC=F", 0.0),
            gold_change_pct    = changes.get("GC=F",   0.0) * 100,
            usdkrw             = raw_prices.get("KRW=X", 0.0),
            usdkrw_change_pct  = changes.get("KRW=X",  0.0) * 100,
            oil_price          = raw_prices.get("CL=F", 0.0),
            oil_change_pct     = changes.get("CL=F",   0.0) * 100,
            copper_change_pct  = changes.get("HG=F",   0.0) * 100,
            yield_etf_changes  = {t: round(changes.get(t, 0.0) * 100, 2) for t in self._YIELD_ETFS},
            meme_assets        = {t: round(changes.get(t, 0.0) * 100, 2) for t in self._MEME_ASSETS},
            last_market_date   = market_date,
            source             = source,
        )

    def _save_snapshot(self, snap: USSentimentSnapshot, market_date: str) -> None:
        try:
            from src.data import snapshot_store as _ss
            import dataclasses
            _ss.save_us_sentiment(market_date, dataclasses.asdict(snap))
        except Exception as _se:
            logger.warning(f"[SnapshotStore] fallback 저장 실패(무시): {_se}")

    def _parse_snapshot(self, data: pd.DataFrame, market_date: str) -> USSentimentSnapshot:
        changes: Dict[str, float] = {}
        raw_prices: Dict[str, float] = {}

        for ticker in self._ALL_TICKERS:
            try:
                ticker_data = data[ticker].dropna(subset=["Close"])
                if len(ticker_data) >= 2:
                    curr_close = float(ticker_data["Close"].iloc[-1])
                    prev_close = float(ticker_data["Close"].iloc[-2])
                    changes[ticker]    = (curr_close - prev_close) / prev_close
                    raw_prices[ticker] = curr_close
                else:
                    changes[ticker], raw_prices[ticker] = 0.0, 0.0
            except Exception:
                changes[ticker], raw_prices[ticker] = 0.0, 0.0

        sector_scores = {
            s: max(0.0, min(1.0, 0.5 + (changes.get(t, 0.0) * 10)))
            for s, t in self._SECTOR_MAP.items()
        }

        actual_vix   = raw_prices.get("^VIX", 20.0)
        raw_avg      = sum(sector_scores.values()) / len(sector_scores)
        fear_penalty = max(0, (actual_vix - 20) / 100)

        nasdaq_futures_pct = (changes.get("NQ=F") or changes.get("QQQ", 0.0)) * 100
        sp500_futures_pct  = (changes.get("ES=F") or changes.get("SPY", 0.0)) * 100

        yield_etf_changes = {t: round(changes.get(t, 0.0) * 100, 2) for t in self._YIELD_ETFS}
        meme_asset_changes = {t: round(changes.get(t, 0.0) * 100, 2) for t in self._MEME_ASSETS}

        return USSentimentSnapshot(
            global_index        = max(0.1, min(0.95, raw_avg - fear_penalty)),
            sector_scores       = sector_scores,
            etf_changes         = {t: changes.get(t, 0.0) for t in self._SECTOR_MAP.values()},
            vix                 = actual_vix,
            vix_change_pct      = changes.get("^VIX", 0.0) * 100,
            nasdaq_change_pct   = changes.get("QQQ",  0.0) * 100,
            sp500_change_pct    = changes.get("SPY",  0.0) * 100,
            dow_change_pct      = changes.get("^DJI", 0.0) * 100,
            nasdaq_futures_pct  = nasdaq_futures_pct,
            sp500_futures_pct   = sp500_futures_pct,
            gold_price          = raw_prices.get("GC=F", 0.0),
            gold_change_pct     = changes.get("GC=F",   0.0) * 100,
            usdkrw              = raw_prices.get("KRW=X", 0.0),
            usdkrw_change_pct   = changes.get("KRW=X",  0.0) * 100,
            oil_price           = raw_prices.get("CL=F", 0.0),
            oil_change_pct      = changes.get("CL=F",   0.0) * 100,
            copper_change_pct   = changes.get("HG=F",   0.0) * 100,
            yield_etf_changes   = yield_etf_changes,
            meme_assets         = meme_asset_changes,
            last_market_date    = market_date,
        )
