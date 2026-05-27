"""
VKOSPI (VIX proxy) 스냅샷 로더.

저장 경로: data/snapshots/vix/{YYYY-MM-DD}/vix_{YYYY-MM-DD}.json
형식: {"vkospi": 20.5, "source": "yfinance|fallback_rv"}

수집 순서:
  1. 스냅샷 캐시 조회
  2. yfinance ^VKOSPI 다운로드 (실패 시 ^KS11 실현변동성 fallback)
  3. 모두 실패 시 VixDataError 발생 → 배치 중단

백테스트/라이브 동일 흐름 — 스냅샷이 있으면 네트워크 호출 없음.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Optional

from src.utils.logger import logger

_REPO    = Path(__file__).resolve().parent.parent.parent
_VIX_DIR = _REPO / "data" / "snapshots" / "vix"


class VixDataError(RuntimeError):
    """VIX 데이터 취득 실패 — 배치 중단 신호."""


def _snap_path(date_str: str) -> Path:
    return _VIX_DIR / date_str / f"vix_{date_str}.json"


def _save(date_str: str, vkospi: float, source: str) -> None:
    path = _snap_path(date_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"vkospi": round(vkospi, 4), "source": source}, ensure_ascii=False),
        encoding="utf-8",
    )


def _load(date_str: str) -> Optional[float]:
    path = _snap_path(date_str)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return float(data["vkospi"])
        except Exception:
            pass
    return None


def load_vix_for_date(date_str: str) -> float:
    """날짜 기준 VKOSPI 값 반환.

    스냅샷이 있으면 즉시 반환.
    없으면 yfinance 다운로드 후 저장.
    다운로드 실패 시 VixDataError 발생.

    Args:
        date_str: 'YYYY-MM-DD' 형식 날짜.

    Returns:
        VKOSPI 값 (양수 float).

    Raises:
        VixDataError: yfinance + fallback 모두 실패시.
    """
    cached = _load(date_str)
    if cached is not None:
        logger.debug(f"[VixLoader] {date_str}: 스냅샷 사용 VKOSPI={cached:.1f}")
        return cached

    logger.info(f"[VixLoader] {date_str}: 스냅샷 없음 — yfinance 다운로드 시작")

    try:
        import yfinance as yf
    except ImportError:
        raise VixDataError(f"[VixLoader] yfinance 미설치 — {date_str} VIX 취득 불가")

    # ^VKOSPI: 해당 날짜 포함 직전 10영업일 다운로드 → 가장 최근 값 사용
    import datetime as _dt
    end_dt   = _dt.date.fromisoformat(date_str) + _dt.timedelta(days=1)
    start_dt = _dt.date.fromisoformat(date_str) - _dt.timedelta(days=14)
    end_str   = end_dt.isoformat()
    start_str = start_dt.isoformat()

    vkospi_val: Optional[float] = None

    try:
        df = yf.download("^VKOSPI", start=start_str, end=end_str,
                         interval="1d", progress=False, auto_adjust=True)
        if df is not None and not df.empty:
            col = "Close" if "Close" in df.columns else df.columns[-1]
            series = df[col].dropna()
            # date_str 당일 또는 그 이전 값 중 가장 최근 값 사용
            target = _dt.date.fromisoformat(date_str)
            valid = series[series.index.date <= target]
            if not valid.empty:
                vkospi_val = float(valid.iloc[-1])
                logger.info(f"[VixLoader] {date_str}: ^VKOSPI={vkospi_val:.2f} (yfinance)")
    except Exception as exc:
        logger.warning(f"[VixLoader] {date_str}: ^VKOSPI 다운로드 실패 — {exc}")

    if vkospi_val is None:
        # Fallback: KOSPI 10일 실현변동성
        try:
            ks11 = yf.download("^KS11", start=start_str, end=end_str,
                               interval="1d", progress=False, auto_adjust=True)
            if ks11 is not None and not ks11.empty:
                col_k = "Close" if "Close" in ks11.columns else ks11.columns[-1]
                closes = ks11[col_k].dropna()
                target = _dt.date.fromisoformat(date_str)
                valid_k = closes[closes.index.date <= target]
                if len(valid_k) >= 5:
                    rv = float(valid_k.pct_change().dropna().iloc[-10:].std()
                               * math.sqrt(252) * 100)
                    vkospi_val = max(10.0, rv)
                    logger.info(f"[VixLoader] {date_str}: ^KS11 RV10d={vkospi_val:.1f} (fallback)")
        except Exception as exc2:
            logger.warning(f"[VixLoader] {date_str}: ^KS11 fallback 실패 — {exc2}")

    if vkospi_val is None or vkospi_val <= 0:
        raise VixDataError(
            f"[VixLoader] {date_str}: VIX 데이터 취득 완전 실패 "
            f"(^VKOSPI + ^KS11 모두 실패) — 배치 중단"
        )

    source = "yfinance_vkospi" if vkospi_val else "yfinance_ks11_rv"
    _save(date_str, vkospi_val, source)
    return vkospi_val
