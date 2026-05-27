"""
[Korean Market Data Loader]

Two modes:
  1. build_for_tickers(tickers) — called ONCE by GlobalContextBuilder
  2. get_market_data(session)   — legacy fallback

Real data only (yfinance):
  KRX tickers use Yahoo Finance suffix: 005930 → 005930.KS
  Fetches 60 days of daily OHLCV.
  Tickers that fail are skipped (no mock fallback).

Bad-ticker cache (data/bad_tickers_cache.json):
  - Permanent failures (delisted, no timezone, no price data): TTL 7 days
  - Transient failures (rate limit 429, timeout, connection error): TTL 1 hour
  - Prevents hammering Yahoo Finance with known-failing tickers on every run.
"""

import datetime
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from typing import Dict, List, Optional

from src.utils.logger import logger

HISTORY_DAYS = 60   # days of OHLCV history to fetch / generate

_BAD_TICKER_CACHE_PATH  = Path("data/bad_tickers_cache.json")
_BAD_TICKER_TTL_DAYS    = 7     # permanent failures: retry after 7 days
_TRANSIENT_TTL_SECONDS  = 3600  # rate limit / timeout: retry after 1 hour
_REQUEST_DELAY_SECONDS  = 0.3   # inter-request delay to avoid 429

# Keywords that indicate a permanent (uncorrectable) failure
_PERMANENT_ERRORS = ("delisted", "no timezone", "no price data", "no data found")
# Keywords that indicate a transient (rate-limit / network) failure
_TRANSIENT_ERRORS = ("429", "too many requests", "timeout", "connection", "remote end closed")

# ── Fix4: 항상 재시도할 대형주 화이트리스트 ────────────────────────────────────
# relativedelta/캐시 오류에도 매 실행마다 강제 시도 (bad-cache 무시)
_PRIORITY_TICKERS = frozenset({
    "005930.KS",  # 삼성전자
    "000660.KS",  # SK하이닉스
    "035420.KS",  # NAVER
    "035720.KS",  # 카카오
    "051910.KS",  # LG화학
    "006400.KS",  # 삼성SDI
    "207940.KS",  # 삼성바이오로직스
    "068270.KS",  # 셀트리온
    "005380.KS",  # 현대차
    "000270.KS",  # 기아
    "373220.KS",  # LG에너지솔루션
    "086520.KS",  # 에코프로
    "247540.KS",  # 에코프로비엠
    "003670.KS",  # 포스코퓨처엠
    "066570.KS",  # LG전자
    "034730.KS",  # SK
    "017670.KS",  # SK텔레콤
    "030200.KS",  # KT
    "055550.KS",  # 신한지주
    "105560.KS",  # KB금융
})

# ── Fix1: 일봉 시가 모듈 캐시 (ExecutionEngine fallback용) ───────────────────
# DataLoader._postprocess 에서 채움, ExecutionEngine._fetch_first_1m_open 에서 읽음
_DAILY_OPENS_CACHE: dict = {}   # {ticker_6digit: open_price}

def get_cached_daily_open(ticker: str) -> Optional[float]:
    """백테스트 날짜 일봉 시가 조회 (1분봉 실패 시 fallback용)."""
    return _DAILY_OPENS_CACHE.get(ticker)


def _purge_expired(cache: dict) -> dict:
    """
    만료된 캐시 항목 제거.
    - transient=True: TTL 1시간 (일시적 오류)
    - transient=False: TTL 7일 (상장폐지 추정)
    반환값: 유효한 항목만 포함한 새 dict
    """
    now = time.time()
    cleaned: dict = {}
    for ticker, entry in cache.items():
        ttl = (
            _TRANSIENT_TTL_SECONDS
            if entry.get("transient")
            else _BAD_TICKER_TTL_DAYS * 86400
        )
        if (now - entry.get("ts", 0)) < ttl:
            cleaned[ticker] = entry
    return cleaned


def _load_bad_ticker_cache() -> dict:
    try:
        if _BAD_TICKER_CACHE_PATH.exists():
            raw = json.loads(_BAD_TICKER_CACHE_PATH.read_text(encoding="utf-8"))
            # 만료 항목 자동 제거 — 로드 시점에 정리
            cleaned = _purge_expired(raw)
            if len(cleaned) < len(raw):
                logger.debug(
                    f"[BadTickerCache] {len(raw) - len(cleaned)}개 만료 항목 제거 "
                    f"({len(cleaned)}개 유효)"
                )
                # 파일도 갱신
                try:
                    _BAD_TICKER_CACHE_PATH.write_text(
                        json.dumps(cleaned, indent=2), encoding="utf-8"
                    )
                except Exception:
                    pass
            return cleaned
    except Exception:
        pass
    return {}


def _save_bad_ticker_cache(cache: dict) -> None:
    """Fix2: 백테스트 모드에서는 permanent 실패만 별도 파일 저장 (배치 간 공유)."""
    try:
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is not None:
            # 백테스트: permanent 실패(상장폐지 등)만 별도 파일에 저장 → 날짜 간 재시도 방지
            perm_cache = {k: v for k, v in cache.items() if not v.get("transient")}
            if perm_cache:
                _bt_perm = Path("data/bad_tickers_backtest_perm.json")
                _bt_perm.parent.mkdir(parents=True, exist_ok=True)
                _bt_perm.write_text(json.dumps(perm_cache, indent=2), encoding="utf-8")
            return
        # 라이브 모드: 만료 항목 제거 후 저장
        active = _purge_expired(cache)
        _BAD_TICKER_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _BAD_TICKER_CACHE_PATH.write_text(
            json.dumps(active, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def _is_cached_bad(cache: dict, yf_ticker: str) -> bool:
    """Return True if the ticker should be skipped (within its TTL window).
    Fix4: 대형주 우선순위 티커는 캐시 무시 — 항상 재시도.
    """
    if yf_ticker in _PRIORITY_TICKERS:
        return False   # 대형주는 bad-cache 바이패스
    entry = cache.get(yf_ticker)
    if not entry:
        return False
    ttl_seconds = (
        _TRANSIENT_TTL_SECONDS
        if entry.get("transient")
        else _BAD_TICKER_TTL_DAYS * 86400
    )
    age_seconds = time.time() - entry.get("ts", 0)
    return age_seconds < ttl_seconds


class DataLoader:
    """Korean market data provider. pykrx primary (backtest) + yfinance live — no mock fallback."""

    def __init__(self):
        from src.config.settings import BACKTEST_DATE as _BD
        # Fix2: 백테스트 모드에서는 bad-ticker 캐시 파일 미사용
        # 날짜 간 캐시 오염 방지 (3/2 실패 종목이 3/3 실행에 영향 주는 문제 차단)
        if _BD is not None:
            # 백테스트: 빈 캐시로 시작하되, permanent 실패 캐시 파일이 있으면 로드
            self._bad_cache: dict = {}
            _bt_perm = Path("data/bad_tickers_backtest_perm.json")
            if _bt_perm.exists():
                try:
                    import json as _json
                    _saved = _json.loads(_bt_perm.read_text(encoding="utf-8"))
                    self._bad_cache.update(_saved)
                except Exception:
                    pass
        else:
            self._bad_cache: dict = _load_bad_ticker_cache()
        self._today_opens: dict = {}   # {ticker: today_open_price} — populated per fetch
        self._market_caps: dict = {}   # {ticker: market_cap_krw}  — populated per fetch (fast_info)

    # ── Primary interface ──────────────────────────────────────────────────────

    def build_for_tickers(self, tickers: List[str]) -> Dict[str, pd.DataFrame]:
        """
        KRX 종목 OHLCV 배치 다운로드.

        전략:
          0. 백테스트 모드 → pykrx 우선 (스냅샷 없는 종목): 실제 KRX DB, ~100% 수집률
          1. pykrx/스냅샷 캐시 히트 → 바로 사용 (네트워크 없음)
          2. 스냅샷 미보유 종목 → yf.download(list, ...) 배치 1회 호출
             - actions=False, repair=False: 배당 조회 경로 차단
             - threads=True: yfinance 내부 멀티스레드 (안전)
          3. 라이브 모드 → 다운로드 결과 스냅샷 저장 (백테스트 재사용)
        """
        import yfinance as yf
        from src.config.settings import BACKTEST_DATE as _BD
        from src.data import snapshot_store as _ss

        result:        Dict[str, pd.DataFrame] = {}
        skipped:       List[str] = []
        cache_skipped: int = 0
        snapshot_hits: int = 0
        _snap_date = _BD.isoformat() if _BD is not None else None

        # Fix1: 매 실행마다 일봉 시가 캐시 초기화 (이전 날짜 데이터 잔류 방지)
        _DAILY_OPENS_CACHE.clear()

        # ── Step 0: 백테스트 모드 — pykrx 우선 (스냅샷 없는 종목) ──────────────
        # pykrx는 실제 KRX DB → yfinance 대비 100% 수집률
        pykrx_result: Dict[str, pd.DataFrame] = {}
        if _BD is not None:
            _snap_tickers_have = set()
            for ticker in tickers:
                if _snap_date and _ss.load_ohlcv(_snap_date, ticker) is not None:
                    _snap_tickers_have.add(ticker)
            # bad-ticker 캐시에 있는 상장폐지 종목은 pykrx 시도 자체를 건너뜀
            _pykrx_needed = [
                t for t in tickers
                if t not in _snap_tickers_have
                and not _is_cached_bad(self._bad_cache, f"{t}.KS")
            ]
            if _pykrx_needed:
                pykrx_result = self._fetch_pykrx_batch(_pykrx_needed, _BD)
                # pykrx 성공 종목은 스냅샷으로 저장 (다음 실행 재사용)
                for t, df in pykrx_result.items():
                    try:
                        _ss.save_ohlcv(_snap_date, t, df)
                    except Exception:
                        pass

        # ── Step 1: 스냅샷 우선 로드 → 없을 때만 bad-ticker 캐시·yfinance 판단 ──
        need_fetch: List[str] = []   # 실제 다운로드가 필요한 종목
        for ticker in tickers:
            yf_ticker = ticker if "." in ticker else f"{ticker}.KS"
            # pykrx 성공 종목 — 스냅샷 저장 완료됐으므로 스냅샷 경로로 로드됨
            if ticker in pykrx_result:
                result[ticker] = pykrx_result[ticker]
                snapshot_hits += 1
                continue
            # 스냅샷 우선 확인 — bad-ticker 캐시보다 먼저 시도
            # (이전 라이브 실패로 bad-ticker에 등록됐어도 스냅샷이 있으면 사용)
            if _snap_date is not None:
                snap_df = _ss.load_ohlcv(_snap_date, ticker)
                if snap_df is not None and not snap_df.empty:
                    result[ticker] = snap_df
                    snapshot_hits += 1
                    continue
            # 스냅샷 없음 → bad-ticker 캐시 확인 후 yfinance 다운로드 여부 결정
            if _is_cached_bad(self._bad_cache, yf_ticker):
                cache_skipped += 1
                continue
            need_fetch.append(ticker)

        # ── Step 2: 배치 다운로드 ────────────────────────────────────────────
        if need_fetch:
            yf_tickers = [t if "." in t else f"{t}.KS" for t in need_fetch]

            if _BD is not None:
                _start = (_BD - datetime.timedelta(days=HISTORY_DAYS + 10)).isoformat()
                _end   = (_BD + datetime.timedelta(days=1)).isoformat()
                dl_kwargs = dict(start=_start, end=_end)
            else:
                _end = None
                dl_kwargs = dict(period="60d")

            def _do_batch(auto_adj: bool):
                try:
                    return yf.download(
                        tickers=yf_tickers,
                        **dl_kwargs,
                        auto_adjust=auto_adj,
                        actions=False,    # 배당/분할 조회 경로 차단
                        repair=False,     # relativedelta 버그 경로 차단
                        ignore_tz=True,   # 타임존 불일치 인덱스 파싱 에러 완화
                        threads=True,
                        group_by="ticker",
                        progress=False,
                        timeout=45,       # 30 → 45: 짧은 timeout으로 인한 불필요 재시도 방지
                    )
                except Exception as exc:
                    logger.warning(f"[DataLoader] 배치 다운로드 실패 (auto_adjust={auto_adj}): {exc}")
                    return None

            raw_all = _do_batch(auto_adj=True)

            # ── Step 3: 배치 결과 분리 + 후처리 ─────────────────────────────
            retry_tickers:    List[str] = []   # auto_adjust=True 실패 → False 재시도
            retry_yf_tickers: List[str] = []

            for ticker, yf_ticker in zip(need_fetch, yf_tickers):
                try:
                    raw = self._extract_from_batch(raw_all, yf_ticker)

                    if raw is None or raw.empty:
                        retry_tickers.append(ticker)
                        retry_yf_tickers.append(yf_ticker)
                        continue

                    # tz-aware 트림 (백테스트 look-ahead bias 차단)
                    if _BD is not None and _end is not None:
                        _trim_idx = pd.to_datetime(raw.index, utc=True).tz_convert(None)
                        raw = raw[_trim_idx <= pd.Timestamp(_end)]

                    df = self._postprocess(raw, ticker, yf_ticker, _BD)
                    if df is not None:
                        result[ticker] = df
                        if _BD is None:
                            try:
                                _today_str = datetime.date.today().isoformat()
                                _ss.save_ohlcv(_today_str, ticker, df)
                            except Exception:
                                pass
                    else:
                        retry_tickers.append(ticker)
                        retry_yf_tickers.append(yf_ticker)

                except Exception as exc:
                    # 스택 트레이스 없이 조용히 Drop — 상장폐지/데이터 없음 추정
                    logger.warning(
                        f"[DataLoader] {ticker} 데이터 로드 실패 "
                        f"(상장폐지 추정) → 유니버스에서 조용히 Drop 처리"
                    )
                    skipped.append(ticker)
                    self._classify_and_cache(yf_ticker, str(exc).lower(), exc)

            # ── Step 3b: auto_adjust=True 실패 종목 → auto_adjust=False 재시도 ──
            # relativedelta TypeError는 auto_adjust=True의 split/dividend 조정 경로에서 발생
            if retry_tickers:
                logger.debug(f"[DataLoader] auto_adjust=False 재시도: {len(retry_tickers)}종목")
                yf_tickers = retry_yf_tickers
                raw_all2 = _do_batch(auto_adj=False)

                for ticker, yf_ticker in zip(retry_tickers, retry_yf_tickers):
                    try:
                        raw = self._extract_from_batch(raw_all2, yf_ticker)

                        if raw is None or raw.empty:
                            skipped.append(ticker)
                            # Phase 5: pykrx로 실제 상태 판별 후 적절한 캐시에 분류
                            _status = self._classify_new_ipo_or_delisted(yf_ticker)
                            if _status == "NEW_IPO":
                                self._cache_new_ipo(yf_ticker)
                                # bad_cache에는 넣지 않음 (60일 후 재시도 허용)
                            else:
                                self._bad_cache[yf_ticker] = {
                                    "ts": time.time(),
                                    "reason": f"empty_after_retry ({_status})",
                                    "transient": _status == "SUSPENDED",
                                }
                                logger.warning(
                                    f"[DataLoader] {yf_ticker} {_status} "
                                    f"→ 유니버스에서 제거"
                                )
                            continue

                        if _BD is not None and _end is not None:
                            _trim_idx = pd.to_datetime(raw.index, utc=True).tz_convert(None)
                            raw = raw[_trim_idx <= pd.Timestamp(_end)]

                        df = self._postprocess(raw, ticker, yf_ticker, _BD)
                        if df is not None:
                            result[ticker] = df
                            if _BD is None:
                                try:
                                    _today_str = datetime.date.today().isoformat()
                                    _ss.save_ohlcv(_today_str, ticker, df)
                                except Exception:
                                    pass
                        else:
                            skipped.append(ticker)
                            # Phase 5: 후처리 실패도 신규상장 vs 상폐 분리
                            _status2 = self._classify_new_ipo_or_delisted(yf_ticker)
                            if _status2 == "NEW_IPO":
                                self._cache_new_ipo(yf_ticker)
                            else:
                                self._bad_cache[yf_ticker] = {
                                    "ts": time.time(),
                                    "reason": f"empty_postprocess ({_status2})",
                                    "transient": _status2 == "SUSPENDED",
                                }
                                logger.warning(
                                    f"[DataLoader] {yf_ticker} 후처리 후 데이터 없음 "
                                    f"({_status2}) → 유니버스에서 제거"
                                )
                    except Exception as exc:
                        # 스택 트레이스 없이 조용히 Drop — 상장폐지/데이터 없음 추정
                        logger.warning(
                            f"[DataLoader] {ticker} 데이터 로드 실패 "
                            f"(상장폐지 추정) → 유니버스에서 조용히 Drop 처리"
                        )
                        skipped.append(ticker)
                        self._classify_and_cache(yf_ticker, str(exc).lower(), exc)

            # ── Step 3c: yfinance 완전 실패 종목 → pykrx 최종 우회 (신규상장 방어) ──
            # pykrx는 실제 KRX DB를 조회하므로 야후에 미등록된 신규상장 종목도 확보 가능.
            if skipped:
                _pykrx_candidates = [t for t in skipped if t not in result]
                if _pykrx_candidates:
                    _ref_date = _BD if _BD is not None else datetime.date.today()
                    _pykrx_rescued = self._fetch_pykrx_batch(_pykrx_candidates, _ref_date)
                    _rescued_cnt = 0
                    for _t, _df in _pykrx_rescued.items():
                        if _df is not None and not _df.empty:
                            result[_t] = _df
                            _rescued_cnt += 1
                            # bad_cache에서 제거 (신규상장이므로 상장폐지 판정 철회)
                            _yf_t = f"{_t}.KS"
                            self._bad_cache.pop(_yf_t, None)
                            # 스냅샷 저장
                            try:
                                _save_date = _snap_date or datetime.date.today().isoformat()
                                _ss.save_ohlcv(_save_date, _t, _df)
                            except Exception:
                                pass
                    if _rescued_cnt:
                        # skipped 리스트에서 구출된 종목 제거
                        skipped = [s for s in skipped if s not in _pykrx_rescued or _pykrx_rescued.get(s) is None]
                        logger.info(
                            f"[DataLoader/pykrx] yfinance 실패 종목 {_rescued_cnt}개 pykrx 우회 성공 "
                            f"(신규상장 추정)"
                        )

            if skipped:
                _save_bad_ticker_cache(self._bad_cache)

        # ── 요약 로그 ────────────────────────────────────────────────────────
        _mode = "백테스트 스냅샷" if _snap_date else "라이브 배치"
        parts = [f"{len(result)}/{len(tickers)} 종목 로드 ({_mode})"]
        if snapshot_hits:
            parts.append(f"스냅샷 {snapshot_hits}건")
        if cache_skipped:
            parts.append(f"bad-ticker 스킵 {cache_skipped}건")
        if skipped:
            parts.append(f"실패 {len(skipped)}건: {skipped[:5]}{'…' if len(skipped) > 5 else ''}")
        logger.info(f"[DataLoader] {' | '.join(parts)}")
        return result

    # ── 다운로드 후처리 (배치 분리 후 공통 처리) ──────────────────────────────

    @staticmethod
    def _extract_from_batch(raw_all, yf_ticker: str):
        """배치 결과 DataFrame에서 단일 종목 DataFrame 추출. 없으면 None 반환."""
        if raw_all is None or raw_all.empty:
            return None
        if isinstance(raw_all.columns, pd.MultiIndex):
            if yf_ticker not in raw_all.columns.get_level_values(0):
                return None
            raw = raw_all[yf_ticker].copy()
        else:
            raw = raw_all.copy()
        raw.columns = [c.lower() for c in raw.columns]
        return raw if not raw.dropna(how="all").empty else None

    def _postprocess(
        self,
        raw: pd.DataFrame,
        ticker: str,
        yf_ticker: str,
        backtest_date,          # datetime.date | None
    ) -> Optional[pd.DataFrame]:
        """
        배치 다운로드로 받은 단일 종목 DataFrame을 후처리.
          - 컬럼 정규화 (close → price)
          - look-ahead bias 차단 (백테스트)
          - 미완성 당일 바 제거 (라이브)
          - today_opens / market_caps 기록
        """
        import yfinance as yf

        if raw is None or raw.empty or len(raw) < 10:
            return None

        # Phase 6 방어막: 60봉(60 영업일) 미만 = 신규상장 추정 → 스코어링 제외
        # 지표 계산(RSI, MA 등)에 필요한 최소 데이터 미달 종목을 early-return으로 걸러냄.
        # new_ipo_cache.json 등록은 DataLoader 외부(_snapshot_today, krx_loader 실패 핸들러)에서 처리.
        _MIN_BARS = 55  # 60→55: period="60d"가 휴장일 포함 시 59봉 반환하는 경우 허용
        if len(raw) < _MIN_BARS:
            logger.warning(
                f"[DataLoader] {yf_ticker} 데이터 부족 ({len(raw)}봉 < {_MIN_BARS}봉, "
                f"신규상장 추정) → 스코어링 제외"
            )
            return None

        try:
            if "close" not in raw.columns:
                logger.debug(f"[DataLoader] {yf_ticker} 'close' 컬럼 없음 — 스킵")
                return None

            df = raw.copy()
            df = df.rename(columns={"close": "price"})

            for col, fallback in (("volume", 0.0), ("high", None), ("low", None)):
                if col not in df.columns:
                    df[col] = df["price"] if fallback is None else fallback
            if "close" not in df.columns:
                df["close"] = df["price"]

            df["change_pct"] = df["price"].pct_change(fill_method=None).fillna(0.0) * 100.0
            df = df.dropna(subset=["price"])

            def _to_date(idx_val):
                if hasattr(idx_val, "date"):
                    return idx_val.date()
                if hasattr(idx_val, "to_pydatetime"):
                    return idx_val.to_pydatetime().date()
                return idx_val

            if backtest_date is not None:
                # _FakeDate(datetime.date 서브클래스)를 순수 datetime.date로 변환
                # pandas datetime64 비교 시 _FakeDate 타입 불일치 오류 방지
                _bd = datetime.date(backtest_date.year, backtest_date.month, backtest_date.day)
                df.index = pd.to_datetime(df.index, utc=True).tz_convert(None)
                df = df[df.index.map(_to_date) <= _bd]
                if not df.empty:
                    last_bar_date = _to_date(df.index[-1])
                    if last_bar_date == _bd and "open" in df.columns:
                        raw_open = float(df["open"].iloc[-1])
                        if raw_open > 0:
                            _clean = yf_ticker.split(".")[0]
                            self._today_opens[_clean] = raw_open
                            # Fix1: ExecutionEngine 1분봉 fallback용 모듈 캐시에도 저장
                            _DAILY_OPENS_CACHE[_clean] = raw_open
            else:
                kst_now   = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
                kst_today = kst_now.date()
                last_date = _to_date(df.index[-1])
                market_closed = kst_now.hour > 15 or (kst_now.hour == 15 and kst_now.minute >= 30)
                if last_date == kst_today and not market_closed:
                    if "open" in df.columns:
                        raw_open = float(df["open"].iloc[-1])
                        if raw_open > 0:
                            self._today_opens[yf_ticker.split(".")[0]] = raw_open
                    df = df.iloc[:-1]

            if df.empty or len(df) < 10:
                return None

            # 시총 (fast_info — non-critical, 라이브 모드에서만, 백테스트 시 skip)
            if backtest_date is None:
                try:
                    fast = yf.Ticker(yf_ticker).fast_info
                    cap  = getattr(fast, "market_cap", None)
                    if cap and cap > 0:
                        self._market_caps[yf_ticker.split(".")[0]] = float(cap)
                except Exception:
                    pass

            # open 컬럼이 있으면 포함 (yfinance 원본 DataFrame에는 항상 있음)
            _cols = ["price", "high", "low", "close", "volume", "change_pct"]
            if "open" in df.columns:
                _cols = ["open"] + _cols
            return df[_cols]

        except Exception as exc:
            logger.debug(f"[DataLoader] {yf_ticker} 후처리 실패: {exc}")
            return None

    # ── pykrx 배치 다운로드 (백테스트 전용) ────────────────────────────────────

    @staticmethod
    def _fetch_pykrx_batch(
        tickers: List[str],
        backtest_date: "datetime.date",
    ) -> Dict[str, pd.DataFrame]:
        """
        pykrx로 백테스트 날짜 기준 OHLCV를 병렬 조회.

        pykrx stock.get_market_ohlcv(fromdate, todate, ticker):
          - 실제 KRX DB 데이터 — yfinance 대비 ~100% 수집률
          - 병렬 8스레드 + 종목당 10초 타임아웃 적용
          - 컬럼: 시가, 고가, 저가, 종가, 거래량, 등락률

        Returns: {ticker: DataFrame(price,high,low,close,volume,change_pct)}
        """
        import concurrent.futures as _cf

        try:
            from pykrx import stock as _pykrx_stock
        except ImportError:
            logger.warning("[DataLoader/pykrx] pykrx 미설치 — yfinance로 폴백")
            return {}

        _end_str   = backtest_date.strftime("%Y%m%d")
        _start     = backtest_date - datetime.timedelta(days=HISTORY_DAYS + 20)
        _start_str = _start.strftime("%Y%m%d")

        def _fetch_one(ticker: str) -> tuple:
            """단일 종목 fetch — 성공: (ticker, df), 실패: (ticker, None)"""
            try:
                raw = _pykrx_stock.get_market_ohlcv(_start_str, _end_str, ticker)
                if raw is None or raw.empty:
                    return ticker, None

                raw.index = pd.to_datetime(raw.index)
                df = pd.DataFrame({
                    "open":       raw.iloc[:, 0],   # 시가 — 백테스트 MORNING BUY 진입가
                    "price":      raw.iloc[:, 3],   # 종가
                    "high":       raw.iloc[:, 1],   # 고가
                    "low":        raw.iloc[:, 2],   # 저가
                    "close":      raw.iloc[:, 3],   # 종가
                    "volume":     raw.iloc[:, 4].astype(float),
                    "change_pct": raw.iloc[:, 5],   # 등락률
                }, index=raw.index)

                df = df.dropna(subset=["price"])
                if len(df) < 5:
                    return ticker, None

                # 시가 캐시 (ExecutionSimulator 추가 fallback용 — open 컬럼이 있으므로 2차 보조)
                _last_open = float(raw.iloc[-1, 0])   # 시가
                if _last_open > 0:
                    _DAILY_OPENS_CACHE[ticker] = _last_open

                return ticker, df
            except Exception as exc:
                logger.debug(f"[DataLoader/pykrx] {ticker} 실패: {exc}")
                return ticker, None

        result: Dict[str, pd.DataFrame] = {}

        # 순차 실행 (max_workers=1) — pykrx 내부 Session이 멀티스레드 비안전
        # 전체 배치 90초 상한 — KRX API 느릴 때 54분 행 방지 (20s/ticker × 163 = 3260s)
        # 90초 초과 시 수집된 종목만 사용, 나머지 yfinance로 폴백 (45s 배치 다운로드)
        # ※ as_completed(timeout) 초과 후 with블록 __exit__(wait=True)가 미처리
        #   future 전부를 기다리는 문제 방지 → pool 직접 관리 + cancel_futures=True
        _BATCH_TIMEOUT   = 90   # 600 → 90: KRX API 느릴 때 행 방지 (yfinance로 빠른 폴백)

        # 소켓 레벨 타임아웃 설정 — pykrx HTTP hang 방지
        import socket as _socket
        _prev_socket_timeout = _socket.getdefaulttimeout()
        _socket.setdefaulttimeout(8)  # 10 → 8s: 더 빠른 per-socket 타임아웃

        pool = _cf.ThreadPoolExecutor(max_workers=1)
        try:
            future_map = {pool.submit(_fetch_one, t): t for t in tickers}
            for fut in _cf.as_completed(future_map, timeout=_BATCH_TIMEOUT):
                try:
                    ticker, df = fut.result(timeout=10)
                    if df is not None:
                        result[ticker] = df
                except _cf.TimeoutError:
                    logger.debug(f"[DataLoader/pykrx] {future_map[fut]} 타임아웃")
                except Exception as exc:
                    logger.debug(f"[DataLoader/pykrx] 처리 오류: {exc}")
        except _cf.TimeoutError:
            logger.warning(
                f"[DataLoader/pykrx] 배치 타임아웃 {_BATCH_TIMEOUT}s — "
                f"{len(result)}/{len(tickers)} 종목만 로드, 나머지 yfinance로 폴백"
            )
        finally:
            # cancel_futures=True: 아직 시작 안 된 대기열 future 즉시 취소
            # wait=False: 현재 실행 중인 1개 future는 소켓 타임아웃(10s) 후 자동 종료
            pool.shutdown(wait=False, cancel_futures=True)
            _socket.setdefaulttimeout(_prev_socket_timeout)

        logger.info(
            f"[DataLoader/pykrx] {len(result)}/{len(tickers)} 종목 로드 "
            f"(백테스트 {backtest_date})"
        )
        return result

    def get_today_opens(self) -> dict:
        """Return {ticker: today_open_price} captured during the latest build_for_tickers() run."""
        return dict(self._today_opens)

    def get_market_caps(self) -> dict:
        """Return {ticker: market_cap_krw} captured via fast_info during the latest fetch run."""
        return dict(self._market_caps)

    # ── Phase 5: 신규상장 / 상장폐지 분리 (pykrx 검증) ─────────────────────────

    @staticmethod
    def _classify_new_ipo_or_delisted(ticker: str) -> str:
        """
        yfinance 완전 실패 종목의 실제 상태를 pykrx로 판별.

        Returns:
            "DELISTED"  — KRX 상장 목록에 없음 → bad_tickers_cache.json 7일
            "NEW_IPO"   — KRX 상장 목록에 있으나 데이터 60봉 미만 → new_ipo_cache.json 60일
            "SUSPENDED" — 상장 중이나 당일 거래 없음 → bad_tickers_cache.json transient 1h
            "UNKNOWN"   — pykrx 조회 자체 실패 → 기존 처리 유지
        """
        try:
            from pykrx import stock as _pykrx_stock
            _today = datetime.date.today().strftime("%Y%m%d")
            _code = ticker.replace(".KS", "")
            _start = (datetime.date.today() - datetime.timedelta(days=90)).strftime("%Y%m%d")
            listed = _pykrx_stock.get_market_ticker_list(_today, market="ALL")
            if not listed:
                # get_market_ticker_list API 비정상 (휴장일 or pykrx 이슈) — 목록으로 판단 불가.
                # OHLCV로 실재 여부 직접 확인: 데이터 있으면 SUSPENDED(일시적), 없으면 UNKNOWN.
                _df_chk = _pykrx_stock.get_market_ohlcv(_start, _today, _code)
                if _df_chk is not None and not _df_chk.empty:
                    return "SUSPENDED"  # 상장 중 — 일시적 수집 실패
                return "UNKNOWN"        # 판단 불가 — 기존 처리 유지
            if _code not in listed:
                return "DELISTED"
            # 상장되어 있으면 최근 데이터 길이로 신규상장 판별
            _df = _pykrx_stock.get_market_ohlcv(_start, _today, _code)
            if _df is None or _df.empty:
                return "SUSPENDED"
            if len(_df) < 60:
                return "NEW_IPO"
            return "SUSPENDED"
        except Exception as _e:
            logger.debug(f"[DataLoader/pykrx] {ticker} 상태 판별 실패: {_e}")
            return "UNKNOWN"

    @staticmethod
    def _cache_new_ipo(yf_ticker: str) -> None:
        """신규상장 종목을 new_ipo_cache.json에 60일 유예 등록."""
        try:
            _ipo_path = Path("data/new_ipo_cache.json")
            _ipo_path.parent.mkdir(parents=True, exist_ok=True)
            _ipo: dict = {}
            if _ipo_path.exists():
                try:
                    _ipo = json.loads(_ipo_path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            _ipo[yf_ticker] = {"ts": time.time(), "reason": "new_ipo_60d_quarantine"}
            _ipo_path.write_text(json.dumps(_ipo, indent=2), encoding="utf-8")
            logger.info(
                f"[DataLoader] {yf_ticker} 신규상장 추정 → new_ipo_cache.json 60일 유예 등록"
            )
        except Exception as _e:
            logger.debug(f"[DataLoader] new_ipo_cache 저장 실패: {_e}")

    def _classify_and_cache(self, yf_ticker: str, err_str: str, exc: Exception) -> None:
        """Cache a failed ticker as permanent or transient based on error type."""
        if any(kw in err_str for kw in _PERMANENT_ERRORS):
            self._bad_cache[yf_ticker] = {
                "ts": time.time(), "reason": err_str[:80], "transient": False,
            }
            _save_bad_ticker_cache(self._bad_cache)
            logger.warning(
                f"[DataLoader] {yf_ticker} 상장폐지 추정 → 유니버스에서 제거 "
                f"(7일 캐시)"
            )
        elif any(kw in err_str for kw in _TRANSIENT_ERRORS):
            self._bad_cache[yf_ticker] = {
                "ts": time.time(), "reason": err_str[:80], "transient": True,
            }
            _save_bad_ticker_cache(self._bad_cache)
            logger.warning(f"[DataLoader] {yf_ticker} transient failure cached (1h): {exc}")
        elif isinstance(exc, TypeError):
            # yfinance relativedelta 버전 호환 버그 — start/end 파라미터 특정 종목에서 발생.
            # period fallback으로 재시도 가능하므로 transient(1시간) 캐시.
            self._bad_cache[yf_ticker] = {
                "ts": time.time(), "reason": "relativedelta_typeerror", "transient": True,
            }
            _save_bad_ticker_cache(self._bad_cache)
            logger.debug(f"[DataLoader] {yf_ticker} relativedelta bug → transient cached (1h)")
        else:
            logger.debug(f"[DataLoader] {yf_ticker} fetch error (not cached): {exc}")

    # ── Mock data (tests only — NOT used in production) ───────────────────────

    def _generate_mock(self, ticker: str) -> pd.DataFrame:
        """
        Deterministic OHLCV mock for one KRX ticker.
        Ticker-derived seed → reproducible within a run.
        For test fixtures only. Never called by production code.
        """
        seed = abs(hash(ticker)) % (2 ** 31)
        rng  = np.random.default_rng(seed)

        dates      = pd.date_range(end="2026-03-06", periods=HISTORY_DAYS)
        base_price = rng.uniform(5_000, 80_000)
        price      = base_price + (rng.standard_normal(HISTORY_DAYS).cumsum()
                                   * base_price * 0.01)
        price      = np.maximum(price, 100.0)
        change_pct = pd.Series(price).pct_change().fillna(0.0).values * 100
        volume     = rng.integers(50_000, 2_000_000, size=HISTORY_DAYS).astype(float)

        return pd.DataFrame(
            {
                "price":      price,
                "high":       price * (1 + rng.uniform(0, 0.02, HISTORY_DAYS)),
                "low":        price * (1 - rng.uniform(0, 0.02, HISTORY_DAYS)),
                "close":      price,
                "volume":     volume,
                "change_pct": change_pct,
            },
            index=dates,
        )

    # ── Intraday 1-minute data ────────────────────────────────────────────────

    def fetch_intraday_1m(self, ticker: str) -> Optional[pd.DataFrame]:
        """
        Fetch today's 1-minute OHLCV bars for a single KRX ticker.

        Used by DayTradingExitEngine for accurate intraday TP/SL evaluation.
        Returns None on any error (caller falls back to daily bar).
        yfinance limitation: 1m data only available for the last 7 days.
        """
        try:
            import yfinance as yf
            yf_ticker = ticker if "." in ticker else f"{ticker}.KS"
            raw = yf.download(
                yf_ticker,
                period="1d",
                interval="1m",
                auto_adjust=False,
                progress=False,
                actions=False,
                repair=False,
                ignore_tz=True,
                timeout=15,
            )
            if raw is None or raw.empty:
                return None

            if isinstance(raw.columns, pd.MultiIndex):
                raw.columns = [col[0] for col in raw.columns]

            raw.columns = [c.lower() for c in raw.columns]
            df = raw.rename(columns={"close": "price"}).copy()
            if "price" not in df.columns:
                return None
            for col, src in (("volume", None), ("high", "price"), ("low", "price"), ("close", "price")):
                if col not in df.columns:
                    df[col] = df[src] if src else 0.0

            return df[["price", "high", "low", "close", "volume"]]

        except Exception as exc:
            logger.debug(f"[DataLoader] {ticker} 1m fetch failed: {exc}")
            return None

    def build_intraday_for_tickers(self, tickers: List[str]) -> Dict[str, pd.DataFrame]:
        """
        Fetch 1-minute intraday bars for a list of active KRX tickers.

        Called by DayTradingExitEngine before evaluating TP/SL thresholds.
        Tickers without 1m data are omitted — caller falls back to daily bar.

        Optimized: single batch yf.download() instead of N sequential calls.
        Individual fallback only for failed tickers (typically <5%).
        """
        try:
            import yfinance as yf

            result: Dict[str, pd.DataFrame] = {}
            if not tickers:
                return result

            yf_tickers = [t if "." in t else f"{t}.KS" for t in tickers]

            # ── Single batch download (N 개별 호출 → 1회 배치로 90% 시간 절약) ─
            def _do_batch_1m(auto_adj: bool):
                try:
                    return yf.download(
                        yf_tickers,
                        period="1d",
                        interval="1m",
                        auto_adjust=auto_adj,
                        progress=False,
                        actions=False,
                        group_by="ticker",
                        threads=False,  # 스레드 충돌로 인한 TypeError 방지
                        repair=False,   # relativedelta 버그 방지
                        ignore_tz=True, # 타임존 불일치 인덱스 파싱 에러 완화
                        timeout=30,
                    )
                except TypeError as te:
                    # relativedelta bug - stop trying to avoid massive hang
                    logger.warning(f"[DataLoader] 1m 배치 다운로드 치명적 오류 (TypeError): {te} - 폴백 모드 전환")
                    return {}
                except Exception as exc:
                    logger.debug(f"[DataLoader] 1m 배치 다운로드 실패 (auto_adjust={auto_adj}): {exc}")
                    return None

            raw_all = _do_batch_1m(auto_adj=True)
            
            # auto_adjust=True 가 전체 실패하거나 빈 경우 False로 재시도
            if raw_all is None or raw_all.empty:
                logger.debug("[DataLoader] 1m 배치 auto_adjust=False 재시도")
                raw_all = _do_batch_1m(auto_adj=False)

            failed: List[tuple] = []
            for ticker, yf_ticker in zip(tickers, yf_tickers):
                try:
                    raw = (
                        self._extract_from_batch(raw_all, yf_ticker)
                        if (raw_all is not None and not raw_all.empty)
                        else None
                    )
                    
                    # 배치 실패 종목 → 개별 재시도 (auto_adjust=False)
                    if raw is None or raw.empty:
                        # logger.debug(f"[DataLoader] {ticker} 1m 배치 누락 → 개별 수집 시도")
                        raw = yf.download(
                            yf_ticker,
                            period="1d",
                            interval="1m",
                            auto_adjust=False,
                            progress=False,
                            actions=False,
                            repair=False,
                            ignore_tz=True,
                            timeout=15,
                        )
                        if raw is not None and isinstance(raw.columns, pd.MultiIndex):
                            raw.columns = [col[0] for col in raw.columns]

                    if raw is None or raw.empty:
                        failed.append((ticker, yf_ticker))
                        continue
                    df = self._postprocess_1m(raw, ticker)
                    if df is not None:
                        result[ticker] = df
                    else:
                        failed.append((ticker, yf_ticker))
                except Exception:
                    failed.append((ticker, yf_ticker))

            # ── 실패 종목만 개별 재시도 (소수) ──────────────────────────────────
            if failed:
                logger.debug(f"[DataLoader] 1m 개별 재시도: {len(failed)}종목")
                for ticker, _ in failed:
                    try:
                        df = self.fetch_intraday_1m(ticker)
                        if df is not None and not df.empty:
                            result[ticker] = df
                    except Exception:
                        pass

            if not result:
                logger.warning(
                    "[DataLoader] 1m intraday: 0 tickers fetched "
                    "(out of market hours or API unavailable) — "
                    "DayTradingExitEngine will fallback to daily bars."
                )
            else:
                logger.info(
                    f"[DataLoader] 1m intraday: {len(result)}/{len(tickers)} tickers fetched"
                )
            return result
        except Exception as exc:
            logger.error(
                f"[DataLoader] 1m intraday fetch FAILED: {exc} — "
                f"falling back to daily bars for all {len(tickers)} tickers."
            )
            return {}

    @staticmethod
    def _postprocess_1m(raw: pd.DataFrame, ticker: str) -> Optional[pd.DataFrame]:
        """배치 1m 결과에서 단일 종목 후처리 (컬럼 정규화만, daily 로직 불필요)."""
        try:
            df = raw.rename(columns={"close": "price"}).copy()
            if "price" not in df.columns:
                return None
            for col, src in (
                ("volume", None),
                ("high",   "price"),
                ("low",    "price"),
                ("close",  "price"),
            ):
                if col not in df.columns:
                    df[col] = df[src] if src else 0.0
            df = df.dropna(subset=["price"])
            return df[["price", "high", "low", "close", "volume"]] if not df.empty else None
        except Exception:
            return None

    # ── Legacy interface ───────────────────────────────────────────────────────

    def get_market_data(self, session_type: str) -> Dict[str, pd.DataFrame]:
        """Legacy fallback when GlobalMarketContext is not available."""
        from src.core.sentiment.pipeline import sentiment_pipeline
        from src.data.loaders.korea_universe import KoreaMarketUniverse

        logger.warning(
            "[DataLoader] get_market_data() called without GlobalMarketContext — "
            "using fallback universe selection."
        )
        kr_sector_scores = sentiment_pipeline.get_korea_sector_scores()
        universe = KoreaMarketUniverse()
        if kr_sector_scores:
            tickers = universe.get_tickers_for_top_sectors(kr_sector_scores, n_sectors=3)
        else:
            tickers = universe.get_tickers_for_top_sectors({}, n_sectors=3)
        return self.build_for_tickers(tickers) if tickers else {}

    def get_portfolio_state(self) -> pd.DataFrame:
        """Placeholder for live account state."""
        return pd.DataFrame(columns=["ticker", "amount", "avg_price"])


data_loader = DataLoader()
