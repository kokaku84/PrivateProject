"""
공매도 잔고 데이터 로더.

저장 경로: data/snapshots/shorting/{YYYY-MM-DD}/shorting_{YYYY-MM-DD}.json
형식:
  {
    "005930": {"shorting_ratio": 0.82, "shorting_balance": 0, "listed_shares": 0},
    ...
  }
  shorting_ratio: ssts_vol_rlim (공매도 거래량 비중 %, KIS API FHPST04830000)
  shorting_balance / listed_shares: KIS API 미제공으로 0 고정

수집 방식:
  - KIS OpenAPI (한국투자증권) TR_ID FHPST04830000 — 종목별 일별 공매도 거래량 비중
  - 배치 수집: temp/prefetch_shorting_kis_*.py 스크립트로 과거 구간 일괄 수집
  - 일별 추가: _snapshot_today.py Step 5.7 에서 당일 신규 수집
  - data.krx.co.kr (pykrx) 방식은 2026-04 이후 서버 IP 차단으로 폐기

Look-ahead 차단:
  - 백테스트 모드(BACKTEST_DATE is not None): 해당 날짜 스냅샷 직접 사용 (KIS 수집 시 당일치 포함)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from src.utils.logger import logger

_REPO         = Path(__file__).resolve().parent.parent.parent
_SHORTING_DIR = _REPO / "data" / "snapshots" / "shorting"

# In-memory cache: date_str → full shorting dict (avoids repeated JSON reads per ticker)
_mem_cache: dict[str, dict] = {}


def _snap_path(date_str: str) -> Path:
    return _SHORTING_DIR / date_str / f"shorting_{date_str}.json"


def _save(date_str: str, data: dict) -> None:
    path = _snap_path(date_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _load(date_str: str) -> Optional[dict]:
    path = _snap_path(date_str)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_shorting_data(date_str: str, tickers: Optional[list] = None) -> dict:
    """날짜별 공매도 잔고 데이터 반환.

    Args:
        date_str: 'YYYY-MM-DD' 형식 날짜.
        tickers:  조회할 종목 리스트 (None이면 전체).

    Returns:
        {ticker: {"shorting_ratio": float, "shorting_balance": int, "listed_shares": int}}
        shorting_ratio: 공매도 거래량 비중 (%, KIS ssts_vol_rlim).
        스냅샷 없으면 빈 dict.
    """
    if date_str in _mem_cache:
        full = _mem_cache[date_str]
        if tickers:
            return {t: full[t] for t in tickers if t in full}
        return full

    cached = _load(date_str)
    if cached is not None:
        _mem_cache[date_str] = cached
        if tickers:
            return {t: cached[t] for t in tickers if t in cached}
        return cached

    logger.debug(f"[ShortingLoader] {date_str}: 스냅샷 없음 (KIS 미수집 날짜)")
    _mem_cache[date_str] = {}
    return {}


def get_shorting_ratio(date_str: str, ticker: str) -> float:
    """단일 종목 공매도비중(%) 반환. 없으면 0.0."""
    data = get_shorting_data(date_str, tickers=[ticker])
    return float(data.get(ticker, {}).get("shorting_ratio", 0.0))
