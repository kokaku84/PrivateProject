"""
SnapshotStore — 날짜별 크롤링 데이터 스냅샷 저장/로드.

실운영 시: 크롤링·다운로드 직후 날짜별 JSON 파일에 자동 저장한다.
백테스트 시: BACKTEST_DATE가 설정된 경우 해당 날짜의 스냅샷을 로드해 크롤링을 건너뛴다.

저장 경로: data/snapshots/{kind}/{YYYY-MM-DD}/{kind}_{YYYY-MM-DD}.json
  us_sentiment/YYYY-MM-DD/us_sentiment_YYYY-MM-DD.json
  kr_sentiment/YYYY-MM-DD/kr_sentiment_YYYY-MM-DD.json
  naver_universe/YYYY-MM-DD/naver_universe_YYYY-MM-DD.json
  investor_flow/YYYY-MM-DD/investor_flow_YYYY-MM-DD.json
  fundamental/YYYY-MM-DD/fundamental_YYYY-MM-DD.json
  ohlcv/YYYY-MM-DD/{ticker}.json    — 종목별 일봉 OHLCV 시계열 데이터 (기존 유지)

백테스트 중립값 (스냅샷 없을 때):
  감성 데이터 → neutral_us_sentiment() / neutral_kr_sentiment()
  OHLCV → None 반환 (DataLoader가 yfinance로 재시도)
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

_SNAPSHOT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "snapshots"
_OHLCV_DIR    = _SNAPSHOT_DIR / "ohlcv"
_1M_DIR       = _SNAPSHOT_DIR / "1m"


def _path(kind: str, date_str: str) -> Path:
    """계층 경로: snapshots/{kind}/{date_str}/{kind}_{date_str}.json"""
    return _SNAPSHOT_DIR / kind / date_str / f"{kind}_{date_str}.json"


def _write(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        # 저장 실패는 운영에 영향 없으므로 조용히 무시
        from src.utils.logger import logger
        logger.warning(f"[SnapshotStore] 저장 실패 {path.name}: {exc}")


def _read(path: Path) -> Optional[dict]:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        # 레거시 폴백: 이전 플랫 경로 snapshots/{kind}_{date}.json
        # 새 경로: snapshots/kind/date/kind_date.json → 플랫: snapshots/kind_date.json
        legacy = path.parent.parent.parent / path.name
        if legacy.exists():
            return json.loads(legacy.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


# ── 중립값 팩토리 ─────────────────────────────────────────────────────────────

def neutral_us_sentiment() -> dict:
    """스냅샷 없을 때 반환하는 중립 US 감성값."""
    return {
        "global_index":         1.0,
        "sector_scores":        {},
        "etf_changes":          {},
        "vix":                  20.0,
        "vix_change_pct":       0.0,
        "nasdaq_change_pct":    0.0,
        "sp500_change_pct":     0.0,
        "dow_change_pct":       0.0,
        "nasdaq_futures_pct":   0.0,
        "sp500_futures_pct":    0.0,
        "gold_price":           0.0,
        "gold_change_pct":      0.0,
        "usdkrw":               1300.0,
        "usdkrw_change_pct":    0.0,
        "oil_price":            0.0,
        "oil_change_pct":       0.0,
        "copper_change_pct":    0.0,
        "yield_etf_changes":    {},
        "meme_assets":          {},
        "last_market_date":     "",
        "_source":              "neutral_fallback",
    }


def neutral_kr_sentiment() -> dict:
    """스냅샷 없을 때 반환하는 중립 KR 감성값."""
    from src.config.settings import KR_SECTOR_MAP  # type: ignore
    sectors = set(KR_SECTOR_MAP.values()) if hasattr(KR_SECTOR_MAP, "values") else set()
    return {
        "global_index":          1.0,
        "kr_sector_scores":      {s: 0.5 for s in sectors},
        "kr_sector_multipliers": {s: 1.0 for s in sectors},
        "community_sentiment":   0.5,
        "_source":               "neutral_fallback",
    }


# ── US 감성 스냅샷 ────────────────────────────────────────────────────────────

def save_us_sentiment(date_str: str, snapshot_dict: dict) -> None:
    """
    USLiveCrawler.fetch_snapshot() 결과를 날짜별로 저장한다.
    snapshot_dict는 USSentimentSnapshot의 __dict__ 또는 동등한 dict.
    """
    _write(_path("us_sentiment", date_str), snapshot_dict)


def load_us_sentiment(date_str: str) -> Optional[dict]:
    """
    저장된 US 감성 스냅샷 로드.
    없으면 None 반환 (호출측에서 neutral_us_sentiment()로 대체).
    """
    return _read(_path("us_sentiment", date_str))


# ── KR 감성 스냅샷 ────────────────────────────────────────────────────────────

def save_kr_sentiment(
    date_str: str,
    global_index: float,
    kr_sector_scores: dict,
    kr_sector_multipliers: dict,
    community_sentiment: float,
) -> None:
    """SentimentPipelineEngine 계산 결과를 날짜별로 저장한다."""
    _write(_path("kr_sentiment", date_str), {
        "global_index":          global_index,
        "kr_sector_scores":      kr_sector_scores,
        "kr_sector_multipliers": kr_sector_multipliers,
        "community_sentiment":   community_sentiment,
    })


def load_kr_sentiment(date_str: str) -> Optional[dict]:
    """
    저장된 KR 감성 스냅샷 로드.
    없으면 None 반환.
    """
    return _read(_path("kr_sentiment", date_str))


# ── 스냅샷 유무 확인 ──────────────────────────────────────────────────────────

def has_snapshot(date_str: str) -> bool:
    """해당 날짜의 KR 감성 스냅샷(핵심 파일)이 있으면 True."""
    p = _path("kr_sentiment", date_str)
    return p.exists() or (p.parent.parent.parent / p.name).exists()


def list_snapshot_dates() -> list[str]:
    """저장된 스냅샷 날짜 목록을 정렬해 반환한다."""
    if not _SNAPSHOT_DIR.exists():
        return []
    dates = set()
    # 새 계층 구조: kr_sentiment/{YYYY-MM-DD}/
    kr_dir = _SNAPSHOT_DIR / "kr_sentiment"
    if kr_dir.exists():
        for d in kr_dir.iterdir():
            if d.is_dir() and len(d.name) == 10:
                dates.add(d.name)
    # 레거시 플랫 파일 폴백
    for f in _SNAPSHOT_DIR.glob("kr_sentiment_*.json"):
        stem = f.stem.replace("kr_sentiment_", "")
        if len(stem) == 10:
            dates.add(stem)
    return sorted(dates)


# ── 네이버 유니버스 스냅샷 ────────────────────────────────────────────────────

def save_naver_universe(date_str: str, tickers: list, metadata: dict = None) -> None:
    """
    네이버 거래량 상위 스크래핑 결과를 날짜별로 저장한다.
    tickers: 종목코드 문자열 리스트
    metadata: 추가 정보 (종목 수, global_index 등)
    """
    payload = {
        "tickers":  tickers,
        "metadata": metadata or {},
        "_saved":   date_str,
    }
    _write(_path("naver_universe", date_str), payload)


def load_naver_universe(date_str: str) -> Optional[dict]:
    """
    저장된 네이버 유니버스 스냅샷 로드.
    반환: {"tickers": [...], "metadata": {...}} 또는 None
    """
    return _read(_path("naver_universe", date_str))


# ── 외국인·기관 수급 스냅샷 ──────────────────────────────────────────────────

def save_investor_flow(date_str: str, flow_dict: dict) -> None:
    """
    종목별 외국인·기관 순매수 스냅샷 저장.

    flow_dict 형식:
      {
        "005930": {
          "foreign_net":   1234567890,   # 외국인 순매수 (원)
          "inst_net":      -234567890,   # 기관 순매수 (원)
          "retail_net":    -1000000000,  # 개인 순매수 (원)
          "foreign_ratio": 0.35,         # 외국인 매수 비율 (0~1)
          "inst_ratio":    0.20,
        },
        ...
      }
    """
    _write(_path("investor_flow", date_str), flow_dict)


def load_investor_flow(date_str: str) -> Optional[dict]:
    """
    저장된 외국인·기관 수급 스냅샷 로드.
    market_cap snapshot 이 함께 있으면 각 ticker dict 에 `market_cap` 키 머지.
    없으면 None 반환.
    """
    flow = _read(_path("investor_flow", date_str))
    if flow is None:
        return None
    # market_cap snapshot 머지 (있는 경우만)
    mc = _read(_path("market_cap", date_str)) or {}
    if mc:
        for ticker, ticker_dict in flow.items():
            if isinstance(ticker_dict, dict) and ticker in mc:
                ticker_dict["market_cap"] = mc[ticker]
    return flow


def load_investor_flow_prev(date_str: str, max_lookback: int = 7) -> Optional[dict]:
    """
    Live-realistic loader: returns the most recent investor_flow snapshot
    STRICTLY BEFORE date_str. KRX publishes investor flow after market close,
    so during intraday on date_str, only D-1 (or earlier) data is available.

    Walks back up to max_lookback calendar days (default 7) to skip weekends/holidays.
    """
    import datetime as _dt
    try:
        d0 = _dt.date.fromisoformat(date_str)
    except Exception:
        return load_investor_flow(date_str)
    for back in range(1, max_lookback + 1):
        prev = d0 - _dt.timedelta(days=back)
        flow = load_investor_flow(prev.isoformat())
        if flow:
            return flow
    return None


# ── 시가총액 스냅샷 ──────────────────────────────────────────────────────────

def save_market_cap(date_str: str, mc_dict: dict) -> None:
    """
    종목별 시가총액 스냅샷 저장.
    mc_dict: {ticker_str: market_cap_krw_int}
    경로: data/snapshots/market_cap/{date_str}/market_cap_{date_str}.json
    """
    _write(_path("market_cap", date_str), mc_dict)


def load_market_cap(date_str: str) -> Optional[dict]:
    """
    저장된 시가총액 스냅샷 로드.
    Returns: {ticker: market_cap_int} 또는 None.
    """
    return _read(_path("market_cap", date_str))


# ── OHLCV 스냅샷 ─────────────────────────────────────────────────────────────

def _ohlcv_path(date_str: str, ticker: str) -> Path:
    return _OHLCV_DIR / date_str / f"{ticker}.json"


def save_ohlcv(date_str: str, ticker: str, df: "pd.DataFrame") -> None:
    """
    종목의 일봉 OHLCV DataFrame을 날짜별로 저장한다.
    df: index=날짜, columns=[open, high, low, close, volume, price, change_pct, ...]
    """
    try:
        import pandas as _pd
        path = _ohlcv_path(date_str, ticker)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 인덱스를 string으로 변환해 JSON 직렬화
        records = {}
        for idx, row in df.iterrows():
            key = str(idx.date()) if hasattr(idx, "date") else str(idx)[:10]
            records[key] = {col: (None if _pd.isna(v) else float(v))
                            for col, v in row.items()}
        path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        from src.utils.logger import logger
        logger.debug(f"[SnapshotStore] OHLCV 저장 실패 {ticker}@{date_str}: {exc}")


def load_ohlcv(date_str: str, ticker: str) -> "Optional[pd.DataFrame]":
    """
    저장된 OHLCV 스냅샷을 DataFrame으로 로드한다.
    없으면 None 반환 (호출측에서 yfinance로 재시도).
    """
    try:
        import pandas as _pd
        path = _ohlcv_path(date_str, ticker)
        if not path.exists():
            return None
        records = json.loads(path.read_text(encoding="utf-8"))
        if not records:
            return None
        df = _pd.DataFrame.from_dict(records, orient="index")
        df.index = _pd.to_datetime(df.index)
        df.index = _pd.to_datetime(df.index, utc=True).tz_convert(None)
        return df
    except Exception:
        return None


def has_ohlcv(date_str: str, ticker: str) -> bool:
    """해당 날짜·종목의 OHLCV 스냅샷이 있으면 True."""
    return _ohlcv_path(date_str, ticker).exists()


def ohlcv_ticker_count(date_str: str) -> int:
    """해당 날짜에 저장된 OHLCV 스냅샷 종목 수."""
    d = _OHLCV_DIR / date_str
    if not d.exists():
        return 0
    return sum(1 for f in d.glob("*.json"))


# ── 1분봉 스냅샷 ─────────────────────────────────────────────────────────────

def _1m_path(date_str: str, ticker: str) -> Path:
    return _1M_DIR / date_str / f"{ticker}.json"


def save_1m_open(date_str: str, ticker: str, first_open: float) -> None:
    """
    당일 09:00 첫 1분봉 시가를 저장한다.
    백테스트 2회차부터 yfinance 호출 없이 재사용.
    ticker: 순수 티커 코드 (예: '005930', suffix 없음)
    """
    try:
        path = _1m_path(date_str, ticker)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"first_open": first_open, "_saved": date_str}),
                        encoding="utf-8")
    except Exception as exc:
        from src.utils.logger import logger
        logger.debug(f"[SnapshotStore] 1m 저장 실패 {ticker}@{date_str}: {exc}")


def load_1m_open(date_str: str, ticker: str) -> Optional[float]:
    """
    저장된 1분봉 시가 로드.
    없으면 None 반환 (호출측에서 yfinance로 재시도).
    """
    try:
        path = _1m_path(date_str, ticker)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        v = data.get("first_open")
        return float(v) if v and float(v) > 0 else None
    except Exception:
        return None


def has_1m_open(date_str: str, ticker: str) -> bool:
    """해당 날짜·종목의 1분봉 시가 스냅샷이 있으면 True."""
    return _1m_path(date_str, ticker).exists()


def count_1m_snapshots(date_str: str) -> int:
    """해당 날짜에 저장된 1분봉 스냅샷 종목 수."""
    d = _1M_DIR / date_str
    if not d.exists():
        return 0
    return sum(1 for f in d.glob("*.json"))


# ── 펀더멘털 스냅샷 (pykrx PER/PBR/EPS/BPS) ──────────────────────────────────

def save_fundamental(date_str: str, fund_dict: dict) -> None:
    """
    pykrx get_market_fundamental() 결과를 날짜별 스냅샷으로 저장한다.

    fund_dict 형식:
      {
        "005930": {"per": 12.5, "pbr": 1.2, "eps": 5700.0, "bps": 47000.0},
        ...
      }
    저장 경로: data/snapshots/fundamental_YYYY-MM-DD.json
    """
    _write(_path("fundamental", date_str), fund_dict)


def load_fundamental(date_str: str) -> Optional[dict]:
    """
    저장된 펀더멘털 스냅샷 로드.
    없으면 None 반환 (호출측에서 fundamental_cache.load_fundamentals()로 재시도).
    """
    return _read(_path("fundamental", date_str))


def has_fundamental(date_str: str) -> bool:
    """해당 날짜의 펀더멘털 스냅샷이 있으면 True."""
    p = _path("fundamental", date_str)
    return p.exists() or (p.parent.parent.parent / p.name).exists()
