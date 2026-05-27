"""
주봉 스냅샷 모듈 — 전 종목 일괄 다운로드 + parquet 스냅샷.

weekly_loader.py 가 종목당 1회 yfinance 호출인 반면,
이 모듈은 20종목씩 배치로 yf.download() 를 호출해 네트워크 왕복을 최소화한다.

스냅샷 구조:
    data/snapshots/weekly/{YYYYMMDD}/{ticker}.parquet   ← weekly_loader 와 동일 포맷
    data/snapshots/weekly/{YYYYMMDD}/manifest.json      ← 완료 표시 (skip re-download)

사용법:
    from src.data.weekly_snapshot import build_snapshot, load_snapshot, snapshot_exists

    # 최초 빌드 (또는 force=True 로 재다운로드)
    weekly = build_snapshot(tickers, '2026-03-04')

    # 이후 로드 (캐시 히트 → 즉시 반환)
    weekly = load_snapshot(tickers, '2026-03-04')

    # 존재 여부 확인
    if snapshot_exists('2026-03-04'):
        ...
"""
from __future__ import annotations

import datetime
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

logger = logging.getLogger("TradingEngine")

# ---------------------------------------------------------------------------
# 스냅샷 경로 설정
# ---------------------------------------------------------------------------
_CACHE_ROOT = Path(__file__).parent.parent.parent / "data" / "snapshots" / "weekly"
_WEEKLY_PERIOD = "2y"
_WEEKLY_INTERVAL = "1wk"
_BATCH_SIZE = 20  # yfinance 타임아웃 방지용 배치 크기


# ---------------------------------------------------------------------------
# 공개 API
# ---------------------------------------------------------------------------

def build_snapshot(
    tickers: List[str],
    ref_date_str: str,
    force: bool = False,
) -> Dict[str, pd.DataFrame]:
    """전 종목 주봉 데이터 일괄 다운로드 → parquet 캐시 저장.

    이미 manifest.json 이 있으면 캐시에서 로드 (force=True 면 재다운로드).

    Args:
        tickers:      KRX 6자리 코드 리스트
        ref_date_str: 기준 날짜 'YYYY-MM-DD' (BACKTEST_DATE)
        force:        True 이면 manifest 존재 여부와 무관하게 재다운로드

    Returns:
        {ticker: DataFrame} — weekly_loader._slice() 적용된 결과
    """
    ref_date, cutoff, cache_dir = _setup(ref_date_str)
    cache_dir.mkdir(parents=True, exist_ok=True)

    if not force and _manifest_exists(cache_dir):
        logger.info(
            f"[WeeklySnapshot] manifest 존재 → 캐시 로드 ({ref_date_str})"
        )
        return _load_from_cache(tickers, cache_dir, cutoff)

    logger.info(
        f"[WeeklySnapshot] 배치 다운로드 시작: {len(tickers)}종목 "
        f"(배치크기={_BATCH_SIZE}, ref={ref_date_str})"
    )

    # ── 영구 불량 + IPO 유예 종목 사전 제외 ──────────────────────────────────
    import json as _wsjson, time as _wstime
    _ws_root = Path(__file__).parent.parent.parent
    _ws_bc = _ws_root / "data" / "bad_tickers_cache.json"
    _ws_perm: set = set()
    if _ws_bc.exists():
        try:
            _ws_d = _wsjson.loads(_ws_bc.read_text(encoding="utf-8"))
            _ws_perm = {k.replace(".KS", "") for k, v in _ws_d.items()
                        if not v.get("transient") and _wstime.time() - v.get("ts", 0) < 7 * 86400}
        except Exception:
            pass
    _ws_ipo = _ws_root / "data" / "new_ipo_cache.json"
    _ws_ipo_set: set = set()
    if _ws_ipo.exists():
        try:
            _ws_id = _wsjson.loads(_ws_ipo.read_text(encoding="utf-8"))
            _ws_ipo_set = {k.replace(".KS", "") for k, v in _ws_id.items()
                           if _wstime.time() - v.get("ts", 0) < 60 * 86400}
        except Exception:
            pass
    _ws_skip = _ws_perm | _ws_ipo_set
    if _ws_skip:
        _before = len(tickers)
        tickers = [t for t in tickers if t not in _ws_skip]
        logger.info(f"[WeeklySnapshot] 사전 제외 {_before - len(tickers)}종목 (영구불량+IPO유예)")

    saved: List[str] = []
    failed: List[str] = []

    batches = [tickers[i : i + _BATCH_SIZE] for i in range(0, len(tickers), _BATCH_SIZE)]
    for batch_idx, batch in enumerate(batches, 1):
        logger.info(
            f"[WeeklySnapshot] 배치 {batch_idx}/{len(batches)} "
            f"({len(batch)}종목) 다운로드 중..."
        )
        batch_saved, batch_failed = _download_batch(batch, cache_dir)
        saved.extend(batch_saved)
        failed.extend(batch_failed)

    _write_manifest(cache_dir, ref_date_str, len(tickers), saved, failed)

    logger.info(
        f"[WeeklySnapshot] 완료 — 저장 {len(saved)}/{len(tickers)}종목, "
        f"실패 {len(failed)}종목"
    )
    if failed:
        logger.debug(f"[WeeklySnapshot] 실패 종목: {failed}")

    return _load_from_cache(tickers, cache_dir, cutoff)


def load_snapshot(
    tickers: List[str],
    ref_date_str: str,
) -> Dict[str, pd.DataFrame]:
    """스냅샷 캐시에서 로드. 없으면 build_snapshot() 호출.

    Args:
        tickers:      KRX 6자리 코드 리스트
        ref_date_str: 기준 날짜 'YYYY-MM-DD'

    Returns:
        {ticker: DataFrame} — sliced to ref_date
    """
    if snapshot_exists(ref_date_str):
        _, cutoff, cache_dir = _setup(ref_date_str)
        return _load_from_cache(tickers, cache_dir, cutoff)
    return build_snapshot(tickers, ref_date_str)


def snapshot_exists(ref_date_str: str) -> bool:
    """manifest.json 이 존재하면 True."""
    try:
        ref_date = datetime.date.fromisoformat(ref_date_str)
    except Exception:
        return False
    cache_dir = _CACHE_ROOT / ref_date.strftime("%Y%m%d")
    return _manifest_exists(cache_dir)


def get_manifest(ref_date_str: str) -> Optional[dict]:
    """manifest.json 읽기. 없으면 None."""
    try:
        ref_date = datetime.date.fromisoformat(ref_date_str)
    except Exception:
        return None
    manifest_path = _CACHE_ROOT / ref_date.strftime("%Y%m%d") / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        with manifest_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.debug(f"[WeeklySnapshot] manifest 읽기 실패: {e}")
        return None


# ---------------------------------------------------------------------------
# 내부 헬퍼
# ---------------------------------------------------------------------------

def _setup(
    ref_date_str: str,
) -> tuple[datetime.date, pd.Timestamp, Path]:
    """ref_date, cutoff, cache_dir 계산."""
    try:
        ref_date = datetime.date.fromisoformat(ref_date_str)
    except Exception:
        ref_date = datetime.date.today()

    # 당주 월요일 기준, 전주 금요일까지만 완성봉
    days_since_monday = ref_date.weekday()  # Mon=0, Sun=6
    week_start = ref_date - datetime.timedelta(days=days_since_monday)
    cutoff = pd.Timestamp(week_start) - pd.Timedelta(days=1)  # 전주 금요일

    cache_dir = _CACHE_ROOT / ref_date.strftime("%Y%m%d")
    return ref_date, cutoff, cache_dir


def _manifest_exists(cache_dir: Path) -> bool:
    return (cache_dir / "manifest.json").exists()


def _write_manifest(
    cache_dir: Path,
    ref_date_str: str,
    tickers_requested: int,
    saved: List[str],
    failed: List[str],
) -> None:
    manifest = {
        "ref_date": ref_date_str,
        "built_at": datetime.datetime.utcnow().isoformat(),
        "tickers_requested": tickers_requested,
        "tickers_saved": len(saved),
        "failed": failed,
        "period": _WEEKLY_PERIOD,
        "interval": _WEEKLY_INTERVAL,
    }
    manifest_path = cache_dir / "manifest.json"
    try:
        with manifest_path.open("w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=4)
        logger.debug(f"[WeeklySnapshot] manifest 저장: {manifest_path}")
    except Exception as e:
        logger.debug(f"[WeeklySnapshot] manifest 저장 실패: {e}")


def _download_batch(
    batch: List[str],
    cache_dir: Path,
) -> tuple[List[str], List[str]]:
    """배치 단위 yfinance 다운로드 → parquet 저장.

    Returns:
        (saved_tickers, failed_tickers)
    """
    try:
        import yfinance as yf
    except ImportError:
        logger.warning("[WeeklySnapshot] yfinance 미설치 — 배치 건너뜀")
        return [], list(batch)

    ks_tickers = [f"{t}.KS" for t in batch]

    try:
        raw = yf.download(
            ks_tickers,
            period=_WEEKLY_PERIOD,
            interval=_WEEKLY_INTERVAL,
            auto_adjust=False,
            group_by="ticker",
            progress=False,
            repair=False,
            ignore_tz=True,
            timeout=30,
        )
    except Exception as e:
        logger.warning(f"[WeeklySnapshot] yf.download 실패 (배치): {e}")
        return [], list(batch)

    if raw is None or raw.empty:
        logger.debug("[WeeklySnapshot] yf.download 반환값 비어있음")
        return [], list(batch)

    saved: List[str] = []
    failed: List[str] = []

    for ticker, ks in zip(batch, ks_tickers):
        try:
            df = _extract_ticker_df(raw, ks, len(batch))
            if df is None or df.empty:
                logger.debug(f"[WeeklySnapshot] {ticker} 데이터 없음")
                failed.append(ticker)
                continue

            cache_file = cache_dir / f"{ticker}.parquet"
            df.to_parquet(cache_file)
            saved.append(ticker)

        except Exception as e:
            logger.debug(f"[WeeklySnapshot] {ticker} 파싱 실패: {e}")
            failed.append(ticker)

    return saved, failed


def _extract_ticker_df(
    raw: pd.DataFrame,
    ks: str,
    batch_len: int,
) -> Optional[pd.DataFrame]:
    """MultiIndex 또는 단순 컬럼에서 단일 종목 DataFrame 추출 + 정규화."""
    needed = ["open", "high", "low", "close", "volume"]

    if isinstance(raw.columns, pd.MultiIndex):
        # yfinance group_by="ticker" 결과: (field, ticker) 또는 (ticker, field)
        level0 = raw.columns.get_level_values(0)
        level1 = raw.columns.get_level_values(1)

        if ks in level0:
            df = raw[ks].copy()
        elif ks in level1:
            df = raw.xs(ks, axis=1, level=1).copy()
        else:
            return None
    else:
        # 단일 종목 배치(batch_len==1) 또는 단순 컬럼 fallback
        df = raw.copy()

    # 컬럼 정규화
    df.columns = [c.lower() if isinstance(c, str) else str(c).lower() for c in df.columns]
    if "adj close" in df.columns:
        # Close와 Adj Close 모두 있으면 unadjusted close를 먼저 제거 후 rename
        # (yfinance auto_adjust=False 반환 시 중복 방지)
        df = df.drop(columns=["close"], errors="ignore")
        df.rename(columns={"adj close": "close"}, inplace=True)

    for col in needed:
        if col not in df.columns:
            df[col] = float("nan")

    df = df[needed].dropna(subset=["close"])
    return df if not df.empty else None


def _load_from_cache(
    tickers: List[str],
    cache_dir: Path,
    cutoff: pd.Timestamp,
) -> Dict[str, pd.DataFrame]:
    """캐시 parquet → sliced DataFrame dict."""
    result: Dict[str, pd.DataFrame] = {}
    for ticker in tickers:
        cache_file = cache_dir / f"{ticker}.parquet"
        if not cache_file.exists():
            continue
        try:
            df = pd.read_parquet(cache_file)
            sliced = _slice(df, cutoff)
            if sliced is not None and not sliced.empty:
                result[ticker] = sliced
        except Exception as e:
            logger.debug(f"[WeeklySnapshot] {ticker} parquet 읽기 실패: {e}")

    logger.info(
        f"[WeeklySnapshot] 캐시 로드 완료 — "
        f"{len(result)}/{len(tickers)}종목 (≤{cutoff.date()})"
    )
    return result


def _slice(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """cutoff 이전 봉만 반환 (look-ahead bias 방지).

    weekly_loader._slice() 와 동일한 로직.
    """
    try:
        idx = pd.DatetimeIndex(df.index)
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        if cutoff.tz is not None:
            cutoff = cutoff.tz_localize(None)
        mask = idx <= cutoff
        # mask is already a numpy bool array — do NOT call .values on it
        return df.loc[mask]
    except Exception:
        return df
