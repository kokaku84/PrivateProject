"""
collect_backtest_data.py -- 백테스트용 과거 데이터 대량 수집

목표:
  지정한 날짜 범위의 KR 영업일 전체에 대해 다음 4가지 데이터를 수집/저장한다.

  Stage sentiment : US 거시경제(MacroLoader) + 네이버 뉴스 -> US/KR 감성 스냅샷
  Stage ohlcv     : 전 유니버스 종목 60일 OHLCV 시계열 (yfinance 벌크)
  Stage flow      : 외국인·기관 수급 (Naver Finance frgn.naver)
  Stage universe  : 정적 유니버스 백필 (korea_universe.UNIVERSE)

  수집 실패 시 중립값을 저장하지 않고 실패 레코드에 단계·원인·트레이스백을 기록.
  data/snapshots/failures/YYYY-MM-DD_<stage>.json
  -> 나중에 --retry 옵션으로 실패 날짜만 재시도 가능.

사용법:
  py scripts/collect_backtest_data.py                           # 6개월 치 수집
  py scripts/collect_backtest_data.py --months 3               # 3개월
  py scripts/collect_backtest_data.py --start 2025-01-01 --end 2025-06-30
  py scripts/collect_backtest_data.py --stages sentiment ohlcv  # 특정 단계만
  py scripts/collect_backtest_data.py --retry                  # 실패 날짜만 재시도
  py scripts/collect_backtest_data.py --status                 # 현황 리포트만 출력
  py scripts/collect_backtest_data.py --force                  # 기존 스냅샷 덮어쓰기
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

# ── repo root 를 sys.path 에 추가 ─────────────────────────────────────────────
_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO))

# ── 실패 레코드 저장 경로 ────────────────────────────────────────────────────
_FAIL_DIR = _REPO / "data" / "snapshots" / "failures"
_FAIL_DIR.mkdir(parents=True, exist_ok=True)

ALL_STAGES = ["sentiment", "ohlcv", "daily_bars", "flow", "universe", "fundamental", "weekly"]

# ── KRX 영업일 판단: pykrx 공식 달력 사용 ──────────────────────────────────
# 수동 공휴일 관리 불필요 — 대체공휴일·임시공휴일 자동 처리.

def kr_trading_days(start: date, end: date) -> list[date]:
    """pykrx 공식 KRX 달력으로 start~end 범위의 영업일 목록 반환."""
    # pykrx 시도 (범위 전체를 한 번에 조회)
    try:
        from pykrx import stock as _pykrx
        biz = _pykrx.get_business_days_dates(
            start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
        )
        return sorted({
            d.date() if hasattr(d, "date") else d
            for d in biz
        })
    except Exception:
        pass

    # Fallback: 삼성전자 일별 데이터로 영업일 역산 (pykrx API 오류 시)
    try:
        from pykrx import stock as _pykrx
        df = _pykrx.get_market_ohlcv(
            start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "005930"
        )
        if df is not None and not df.empty:
            return [
                idx.date() if hasattr(idx, "date") else idx
                for idx in df.index
                if start <= (idx.date() if hasattr(idx, "date") else idx) <= end
            ]
    except Exception:
        pass

    # 최후 fallback: 주말만 제외 (공휴일 누락 가능, 보수적)
    days, cur = [], start
    while cur <= end:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _is_krx_trading_day(d: date) -> bool:
    """삼성전자(005930) OHLCV로 해당 날짜가 KRX 영업일인지 확인.
    데이터 있으면 영업일, 없으면 휴장일. 확인 불가 시 True(영업일 간주) 반환."""
    try:
        from pykrx import stock as _pykrx
        ds = d.strftime("%Y%m%d")
        df = _pykrx.get_market_ohlcv(ds, ds, "005930")
        return df is not None and not df.empty
    except Exception:
        return True  # 확인 불가 → 영업일로 간주 (실패 기록)


def _save_pykrx_ohlcv_fallback(
    d: date, tickers: list[str], d_dir: Path, force: bool
) -> tuple[int, int]:
    """yfinance cascade 실패 시 pykrx 일봉 OHLCV를 1h 파일로 저장 (폴백).

    pykrx 컬럼(한글) → open/high/low/close/volume 으로 변환.
    ExecutionSimulator cascade 호환을 위해 {ticker}.1h.pkl 로 저장.

    Returns: (saved_count, fail_count)
    """
    try:
        import pandas as pd
        from pykrx import stock as _pykrx
    except ImportError:
        return 0, len(tickers)

    # pykrx 한글 컬럼 → 영문 소문자 매핑
    _COL_MAP = {
        "시가": "open", "고가": "high", "저가": "low",
        "종가": "close", "거래량": "volume",
    }

    ds = d.strftime("%Y%m%d")
    d_dir.mkdir(parents=True, exist_ok=True)
    saved = fail = 0

    for ticker in tickers:
        pkl_path = d_dir / f"{ticker}.1h.pkl"
        if not force and pkl_path.exists():
            saved += 1
            continue
        try:
            df = _pykrx.get_market_ohlcv(ds, ds, ticker)
            if df is None or df.empty:
                fail += 1
                continue
            df = df.rename(columns={k: v for k, v in _COL_MAP.items() if k in df.columns})
            keep = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
            if not keep:
                fail += 1
                continue
            df[keep].to_pickle(pkl_path)
            saved += 1
        except Exception:
            fail += 1

    return saved, fail


# ── 실패 레코드 I/O ──────────────────────────────────────────────────────────

def _fail_path(d: date, stage: str) -> Path:
    return _FAIL_DIR / f"{d.isoformat()}_{stage}.json"


def save_failure(d: date, stage: str, error: Exception, partial: dict) -> None:
    """실패 레코드를 JSON 으로 저장. 기존 레코드가 있으면 retry_count 승계."""
    p = _fail_path(d, stage)
    existing: dict = {}
    if p.exists():
        try:
            existing = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass

    record = {
        "date":         d.isoformat(),
        "stage":        stage,
        "collected_at": datetime.now().isoformat(timespec="seconds"),
        "error_type":   type(error).__name__,
        "error_msg":    str(error),
        "traceback":    traceback.format_exc(),
        "retry_count":  existing.get("retry_count", 0) + (1 if existing else 0),
        "partial":      partial,
    }
    p.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


def load_failure(d: date, stage: str) -> Optional[dict]:
    p = _fail_path(d, stage)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None


def clear_failure(d: date, stage: str) -> None:
    p = _fail_path(d, stage)
    if p.exists():
        p.unlink()


def all_failures(stage: Optional[str] = None) -> list[dict]:
    pattern = f"20??-??-??_{stage}.json" if stage else "20??-??-??_*.json"
    records = []
    for p in sorted(_FAIL_DIR.glob(pattern)):
        try:
            records.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return records


def has_failure(d: date, stage: str) -> bool:
    return _fail_path(d, stage).exists()


# ── 상태 리포트 ──────────────────────────────────────────────────────────────

def print_status(start: date, end: date, stages: list[str]) -> None:
    from src.data import snapshot_store as ss

    trading_days = kr_trading_days(start, end)
    total = len(trading_days)

    print(f"\n{'='*68}")
    print(f" 백데이터 수집 현황  {start} ~ {end}  ({total}일)")
    print(f"{'='*68}")
    print(f"{'날짜':12s}", end="")
    for st in stages:
        print(f"  {st:12s}", end="")
    print()
    print("-" * (12 + 16 * len(stages)))

    stage_counters: Dict[str, Counter] = {st: Counter() for st in stages}

    for d in trading_days:
        ds = d.isoformat()
        row = f"{ds:12s}"
        for st in stages:
            cell = _stage_status_cell(d, ds, st, ss)
            stage_counters[st][cell] += 1
            row += f"  {cell:12s}"
        print(row)

    print("-" * (12 + 16 * len(stages)))
    print(f"{'합계':12s}", end="")
    for st in stages:
        c = stage_counters[st]
        print(f"  OK={c['OK']} W={c['WARN']} F={c['FAIL']} -={c['-']:d}", end="")
    print(f"\n{'='*68}\n")


def _stage_status_cell(d: date, ds: str, stage: str, ss) -> str:
    """날짜+스테이지 상태 셀 문자열 반환."""
    if stage == "sentiment":
        if ss.load_kr_sentiment(ds):
            return "OK" if not has_failure(d, stage) else "WARN"
        return "FAIL" if has_failure(d, stage) else "-"
    if stage == "ohlcv":
        cnt = ss.ohlcv_ticker_count(ds)
        if cnt > 0:
            return f"OK({cnt})" if not has_failure(d, stage) else f"WARN({cnt})"
        return "FAIL" if has_failure(d, stage) else "-"
    if stage == "daily_bars":
        _bars_dir = _REPO / "data" / "snapshots" / "daily_bars" / ds
        cnt = sum(1 for _ in _bars_dir.glob("*.pkl")) if _bars_dir.exists() else 0
        if cnt > 0:
            return f"OK({cnt})" if not has_failure(d, stage) else f"WARN({cnt})"
        return "FAIL" if has_failure(d, stage) else "-"
    if stage == "flow":
        if ss.load_investor_flow(ds):
            return "OK" if not has_failure(d, stage) else "WARN"
        return "FAIL" if has_failure(d, stage) else "-"
    if stage == "universe":
        if ss.load_naver_universe(ds):
            return "OK"
        return "FAIL" if has_failure(d, stage) else "-"
    if stage == "fundamental":
        if ss.has_fundamental(ds):
            return "OK" if not has_failure(d, stage) else "WARN"
        return "FAIL" if has_failure(d, stage) else "-"
    return "?"


# ============================================================================
# Stage 1: Sentiment (US macro + Naver news -> US/KR snapshots)
# ============================================================================

def run_sentiment(
    trading_days: list[date],
    force: bool,
    retry_only: bool,
) -> Counter:
    from src.data.macro_loader import MacroLoader
    from src.data.data_crawler import SentimentCrawler
    from src.core.sentiment.pipeline import SentimentPipelineEngine
    from src.data import snapshot_store as ss

    stage = "sentiment"
    days = _filter_days(trading_days, stage, force, retry_only, lambda d: bool(ss.load_kr_sentiment(d.isoformat())))
    if not days:
        return Counter()

    total = len(days)
    print(f"\n[sentiment] {total}일 처리")

    # MacroLoader 벌크 다운로드 (전체 범위 1 회)
    fetch_start = (days[0] - timedelta(days=70)).isoformat()
    fetch_end   = days[-1].isoformat()
    print(f"  MacroLoader 벌크 다운로드 {fetch_start} ~ {fetch_end} ...")
    ml = MacroLoader()
    try:
        ml.load(fetch_start, fetch_end)
        print("  -> 완료")
    except Exception as exc:
        print(f"  FAIL MacroLoader 벌크 실패: {exc}")
        for d in days:
            save_failure(d, stage, exc, {"macro_ok": False})
        return Counter(failed=total)

    crawler  = SentimentCrawler()
    score_fn = SentimentPipelineEngine.compute_composite_sentiment
    counters: Counter = Counter()

    for i, d in enumerate(days, 1):
        ds = d.isoformat()
        prefix = f"  [{i:3d}/{total}] {ds}"
        partial: dict = {"macro_ok": False, "naver_news_count": 0}

        # Stage A: MacroLoader 스냅샷 추출
        try:
            snap = ml.get_for_kr_date(d)
            if snap.vix_level == 0.0 and snap.qqq_pct == 0.0:
                raise ValueError("zero-filled snapshot -- US 장 없음 (공휴일/주말)")
            partial.update({
                "macro_ok":    True,
                "qqq_pct":     round(snap.qqq_pct, 4),
                "vix_level":   round(snap.vix_level, 2),
                "global_index":round(snap.global_index, 4),
                "etf_count":   len([v for v in snap.etf_changes.values() if v is not None]),
            })
        except Exception as exc:
            save_failure(d, stage, exc, partial)
            counters["failed"] += 1
            print(f"{prefix}  FAIL MACRO  {type(exc).__name__}: {exc}")
            continue

        # Stage B: 네이버 뉴스
        kr_texts: list[str] = []
        news_error: Optional[Exception] = None
        try:
            kr_texts = crawler.fetch_naver_news_by_date(ds, max_items=20)
            partial["naver_news_count"] = len(kr_texts)
        except Exception as exc:
            news_error = exc
            partial["naver_error"] = str(exc)

        # Stage C: 복합 감성 점수
        try:
            etf_pcts = {k: v for k, v in snap.etf_changes.items() if v is not None}
            community_sentiment = score_fn(
                qqq_pct   = snap.qqq_pct,
                vix_level = snap.vix_level,
                vix_pct   = snap.vix_pct,
                etf_pcts  = etf_pcts,
                kr_texts  = kr_texts or None,
            )
            partial["community_sentiment"] = round(community_sentiment, 4)
        except Exception as exc:
            save_failure(d, stage, exc, partial)
            counters["failed"] += 1
            print(f"{prefix}  FAIL SCORE  {type(exc).__name__}: {exc}")
            continue

        # Stage D: 저장
        try:
            us_dict = ml._to_us_sentiment_dict(snap)
            ss.save_us_sentiment(ds, us_dict)

            kr_multipliers = {s: round(0.8 + v * 0.4, 4) for s, v in snap.sector_scores.items()}
            ss.save_kr_sentiment(
                date_str              = ds,
                global_index          = snap.global_index,
                kr_sector_scores      = snap.sector_scores,
                kr_sector_multipliers = kr_multipliers,
                community_sentiment   = community_sentiment,
            )
        except Exception as exc:
            save_failure(d, stage, exc, partial)
            counters["failed"] += 1
            print(f"{prefix}  FAIL SAVE   {type(exc).__name__}: {exc}")
            continue

        clear_failure(d, stage)

        if news_error:
            # 뉴스 실패는 별도 레코드, 스냅샷은 저장됨
            save_failure(d, "sentiment_news", news_error, partial)
            counters["partial"] += 1
            print(f"{prefix}  WARN partial  global={snap.global_index:.3f} community={community_sentiment:.3f} (뉴스 실패)")
        else:
            counters["success"] += 1
            print(f"{prefix}  OK  global={snap.global_index:.3f} community={community_sentiment:.3f} news={len(kr_texts)}")

    return counters


# ============================================================================
# Stage 2: OHLCV (60-day window per ticker per date, yfinance bulk)
# ============================================================================

def run_ohlcv(
    trading_days: list[date],
    force: bool,
    retry_only: bool,
) -> Counter:
    try:
        import yfinance as yf
        import pandas as pd
    except ImportError:
        print("  FAIL yfinance/pandas 미설치")
        return Counter(failed=len(trading_days))

    from src.data import snapshot_store as ss
    from src.data.loaders.korea_universe import UNIVERSE

    stage = "ohlcv"
    days = _filter_days(
        trading_days, stage, force, retry_only,
        lambda d: ss.ohlcv_ticker_count(d.isoformat()) > 0
    )
    if not days:
        return Counter()

    # 전체 유니버스 티커 수집
    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))  # 중복 제거

    # ^KS11 (KOSPI 지수) — StatisticalAI·HunterAI RS 게이트에서 load_ohlcv(date, "^KS11") 사용
    # ohlcv/{date}/^KS11.json 으로 저장하므로 일반 종목 루프와 별도 처리
    KS11_TICKER = "^KS11"

    yf_tickers  = [f"{t}.KS" for t in all_tickers]

    print(f"\n[ohlcv] {len(days)}일 x {len(all_tickers)}종목 + ^KS11 처리")

    # 전체 범위 한 번에 다운로드 (효율)
    # 60-day window 를 위해 days[0] - 90일부터 다운로드
    dl_start = (days[0] - timedelta(days=90)).strftime("%Y-%m-%d")
    dl_end   = (days[-1] + timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"  yfinance 벌크 다운로드 {dl_start} ~ {dl_end} ({len(yf_tickers)}종목 + ^KS11) ...")

    try:
        raw = yf.download(
            yf_tickers,
            start=dl_start,
            end=dl_end,
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        print(f"  -> KRX 종목 다운로드 완료 ({len(raw)}행)")
    except Exception as exc:
        print(f"  FAIL yfinance 벌크 다운로드: {exc}")
        err = exc
        for d in days:
            save_failure(d, stage, err, {"ohlcv_ok": False})
        return Counter(failed=len(days))

    # ^KS11 별도 다운로드 (suffix 없음, yfinance 직접 지원)
    try:
        ks11_raw = yf.download(
            KS11_TICKER,
            start=dl_start,
            end=dl_end,
            auto_adjust=True,
            progress=False,
        )
        print(f"  -> ^KS11 다운로드 완료 ({len(ks11_raw)}행)")
    except Exception as exc:
        print(f"  WARN ^KS11 다운로드 실패: {exc}")
        ks11_raw = None

    # 컬럼 구조 정규화: MultiIndex (field, ticker) 또는 단일
    if isinstance(raw.columns, pd.MultiIndex):
        # (field, ticker.KS) -> ticker -> DataFrame
        close_df = raw["Close"] if "Close" in raw.columns.get_level_values(0) else None
    else:
        close_df = raw  # single ticker (shouldn't happen with list)

    total    = len(days)
    counters: Counter = Counter()

    for i, d in enumerate(days, 1):
        ds      = d.isoformat()
        prefix  = f"  [{i:3d}/{total}] {ds}"
        partial = {"ohlcv_ok": False, "tickers_saved": 0, "tickers_failed": 0}

        # 60-day window: [d-60, d]
        window_start = d - timedelta(days=90)  # 영업일 60일 확보용 여유
        saved_count  = 0
        fail_count   = 0

        for ticker, yf_ticker in zip(all_tickers, yf_tickers):
            if not force and ss.has_ohlcv(ds, ticker):
                saved_count += 1
                continue
            try:
                if isinstance(raw.columns, pd.MultiIndex):
                    # 단일 종목 슬라이스
                    ticker_cols = [c for c in raw.columns if c[1] == yf_ticker]
                    if not ticker_cols:
                        fail_count += 1
                        continue
                    df_full = raw[ticker_cols].copy()
                    df_full.columns = [c[0] for c in df_full.columns]
                else:
                    df_full = raw.copy()

                # 60-day window 슬라이스
                df_win = df_full.loc[
                    (df_full.index >= pd.Timestamp(window_start)) &
                    (df_full.index <= pd.Timestamp(d))
                ].dropna(how="all")

                if df_win.empty or len(df_win) < 5:
                    fail_count += 1
                    continue

                # 컬럼 소문자 정규화
                df_win.columns = [c.lower() for c in df_win.columns]

                # price(close 별칭), change_pct 추가
                if "close" in df_win.columns:
                    df_win["price"] = df_win["close"]
                    df_win["change_pct"] = df_win["close"].pct_change() * 100.0

                ss.save_ohlcv(ds, ticker, df_win)
                saved_count += 1

            except Exception as exc:
                fail_count += 1
                continue

        # ^KS11 저장 (StatisticalAI / HunterAI RS 게이트)
        ks11_saved = False
        if ks11_raw is not None and not ks11_raw.empty:
            try:
                if isinstance(ks11_raw.columns, pd.MultiIndex):
                    ks11_df = ks11_raw.xs(KS11_TICKER, axis=1, level=1, drop_level=True).copy()
                else:
                    ks11_df = ks11_raw.copy()
                ks11_win = ks11_df.loc[
                    (ks11_df.index >= pd.Timestamp(window_start)) &
                    (ks11_df.index <= pd.Timestamp(d))
                ].dropna(how="all")
                if len(ks11_win) >= 2:
                    ks11_win.columns = [c.lower() for c in ks11_win.columns]
                    if "close" in ks11_win.columns:
                        ks11_win["price"]      = ks11_win["close"]
                        ks11_win["change_pct"] = ks11_win["close"].pct_change() * 100.0
                    ss.save_ohlcv(ds, KS11_TICKER, ks11_win)
                    ks11_saved = True
            except Exception:
                pass

        partial["tickers_saved"] = saved_count
        partial["tickers_failed"] = fail_count
        partial["ks11_saved"]   = ks11_saved
        partial["ohlcv_ok"] = saved_count > 0

        if saved_count == 0:
            exc_obj = RuntimeError(f"전체 {len(all_tickers)}종목 OHLCV 없음 (데이터 없는 날?)")
            save_failure(d, stage, exc_obj, partial)
            counters["failed"] += 1
            print(f"{prefix}  FAIL  saved=0 fail={fail_count}")
        else:
            clear_failure(d, stage)
            if fail_count > 0:
                counters["partial"] += 1
                print(f"{prefix}  WARN  saved={saved_count} fail={fail_count}")
            else:
                counters["success"] += 1
                ks11_tag = " ^KS11=OK" if ks11_saved else " ^KS11=FAIL"
                print(f"{prefix}  OK    saved={saved_count}{ks11_tag}")

    return counters


# ============================================================================
# Stage 3: Daily Bars (intraday OHLCV for ExecutionSimulator TWAP)
# ============================================================================

# cascade 인터벌 설정 — ExecutionSimulator 와 동일하게 유지
_CASCADE_INTERVALS:    list = ["1m", "5m", "30m", "1h"]
_CASCADE_MAX_DAYS:     dict = {"1m": 7, "5m": 60, "30m": 60, "1h": 730}


def run_daily_bars(
    trading_days: list[date],
    force: bool,
    retry_only: bool,
) -> Counter:
    """
    ExecutionSimulator TWAP 용 장중봉 수집 (cascade 인터벌).

    각 날짜마다 1m→5m→30m→1h 순으로 다운로드를 시도하고,
    성공한 첫 번째 인터벌 파일만 저장한다.
    (ExecutionSimulator 도 동일 cascade 순서로 파일을 탐색하므로 호환됨.)

    data/snapshots/daily_bars/YYYY-MM-DD/{ticker}.{interval}.pkl
    """
    try:
        import yfinance as yf
        import pandas as pd
    except ImportError:
        print("  FAIL yfinance/pandas 미설치")
        return Counter(failed=len(trading_days))

    from src.data.loaders.korea_universe import UNIVERSE

    _BARS_DIR = _REPO / "data" / "snapshots" / "daily_bars"
    stage = "daily_bars"

    def _has_bars(d: date) -> bool:
        d_dir = _BARS_DIR / d.isoformat()
        return d_dir.exists() and any(d_dir.glob("*.pkl"))

    days = _filter_days(trading_days, stage, force, retry_only, _has_bars)
    if not days:
        return Counter()

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))
    yf_tickers  = [f"{t}.KS" for t in all_tickers]

    total    = len(days)
    counters: Counter = Counter()
    print(f"\n[daily_bars] {total}일 x {len(all_tickers)}종목 — cascade(1m→5m→30m→1h)")

    for i, d in enumerate(days, 1):
        ds       = d.isoformat()
        days_ago = (date.today() - d).days
        prefix   = f"  [{i:3d}/{total}] {ds}"
        d_dir    = _BARS_DIR / ds

        # yfinance 730일 절대 한계
        if days_ago > 730:
            exc_obj = RuntimeError(f"yfinance 1h 제공 한계 730일 초과 ({days_ago}일 전)")
            save_failure(d, stage, exc_obj, {"interval": "1h", "tickers_saved": 0, "tickers_failed": 0})
            counters["failed"] += 1
            print(f"{prefix}  FAIL  {days_ago}일 전 데이터 yfinance 미제공")
            continue

        # P1: 다운로드 전 휴장일 조기 체크 — 휴장일이면 yfinance 다운로드 낭비 방지
        if not _is_krx_trading_day(d):
            clear_failure(d, stage)
            counters["skipped"] += 1
            print(f"{prefix}  SKIP  KRX 휴장일 확인 — 스킵")
            continue

        dl_start_str = ds
        dl_end_str   = (d + timedelta(days=1)).strftime("%Y-%m-%d")

        # ── cascade: 1m → 5m → 30m → 1h ────────────────────────────────────
        saved_count   = 0
        fail_count    = 0
        used_interval = None

        for interval in _CASCADE_INTERVALS:
            if days_ago > _CASCADE_MAX_DAYS[interval]:
                continue  # 이 인터벌은 yfinance 제공 범위 초과 → 다음 인터벌

            try:
                raw = yf.download(
                    yf_tickers,
                    start=dl_start_str,
                    end=dl_end_str,
                    interval=interval,
                    auto_adjust=True,
                    progress=False,
                    threads=True,
                )
            except Exception as _exc:
                print(f"{prefix} ({interval})  download 실패: {_exc} → 다음 인터벌")
                continue

            if raw is None or raw.empty:
                print(f"{prefix} ({interval})  빈 응답 → 다음 인터벌")
                continue

            # 데이터 존재 — 종목별 저장
            d_dir.mkdir(parents=True, exist_ok=True)
            _saved = 0
            _fail  = 0

            for ticker, yf_ticker in zip(all_tickers, yf_tickers):
                pkl_path = d_dir / f"{ticker}.{interval}.pkl"
                if not force and pkl_path.exists():
                    _saved += 1
                    continue
                try:
                    if isinstance(raw.columns, pd.MultiIndex):
                        ticker_cols = [c for c in raw.columns if c[1] == yf_ticker]
                        if not ticker_cols:
                            _fail += 1
                            continue
                        df = raw[ticker_cols].copy()
                        df.columns = [c[0] for c in df.columns]
                    else:
                        df = raw.copy()

                    df = df.dropna(how="all")
                    if df.empty or len(df) <= 2:
                        _fail += 1
                        continue

                    # ExecutionSimulator 가 소문자 컬럼(volume, close 등)을 기대함
                    df.columns = [c.lower() for c in df.columns]
                    df.to_pickle(pkl_path)
                    _saved += 1
                except Exception:
                    _fail += 1

            if _saved > 0:
                saved_count   = _saved
                fail_count    = _fail
                used_interval = interval
                break  # cascade 성공 — 더 넓은 인터벌 불필요

            print(f"{prefix} ({interval})  saved=0 → 다음 인터벌")

        # ── 결과 기록 ─────────────────────────────────────────────────────────
        partial = {
            "interval":       used_interval or "none",
            "tickers_saved":  saved_count,
            "tickers_failed": fail_count,
        }

        if saved_count == 0:
            # P1: 휴장일이면 실패 레코드 대신 스킵
            if not _is_krx_trading_day(d):
                clear_failure(d, stage)
                counters["skipped"] += 1
                print(f"{prefix}  SKIP  KRX 휴장일 확인 — 스킵")
            else:
                # yfinance cascade 실패 + 거래일 확인 → pykrx 일봉 OHLCV 폴백
                pykrx_saved, pykrx_fail = _save_pykrx_ohlcv_fallback(
                    d, all_tickers, d_dir, force
                )
                if pykrx_saved > 0:
                    clear_failure(d, stage)
                    if pykrx_fail > 0:
                        counters["partial"] += 1
                        print(f"{prefix} (1d-pykrx)  WARN  saved={pykrx_saved} fail={pykrx_fail}")
                    else:
                        counters["success"] += 1
                        print(f"{prefix} (1d-pykrx)  OK    saved={pykrx_saved}")
                else:
                    exc_obj = RuntimeError("cascade+pykrx 전체 실패")
                    save_failure(d, stage, exc_obj, partial)
                    counters["failed"] += 1
                    print(f"{prefix}  FAIL  cascade+pykrx 전체 실패")
        else:
            clear_failure(d, stage)
            if fail_count > 0:
                counters["partial"] += 1
                print(f"{prefix} ({used_interval})  WARN  saved={saved_count} fail={fail_count}")
            else:
                counters["success"] += 1
                print(f"{prefix} ({used_interval})  OK    saved={saved_count}")

        time.sleep(0.5)  # yfinance 부하 방지

    return counters


# ============================================================================
# Stage 4: Investor Flow (Naver Finance frgn.naver, MAX_PAGES=날짜 적응형)
# ============================================================================

def run_flow(
    trading_days: list[date],
    force: bool,
    retry_only: bool,
) -> Counter:
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError:
        print("  FAIL requests/beautifulsoup4 미설치")
        return Counter(failed=len(trading_days))

    from src.data import snapshot_store as ss
    from src.data.loaders.korea_universe import UNIVERSE

    stage = "flow"
    days = _filter_days(
        trading_days, stage, force, retry_only,
        lambda d: bool(ss.load_investor_flow(d.isoformat()))
    )
    if not days:
        return Counter()

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    total    = len(days)
    counters: Counter = Counter()

    _headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer":    "https://finance.naver.com/",
    }
    # 페이지당 ~20일. 1년 이상 과거 데이터를 커버하려면 16+ 페이지 필요.
    # 날짜 기반 동적 계산: 오늘로부터 가장 먼 날까지의 거리 기준.
    if days:
        oldest = min(days)
        days_back = (date.today() - oldest).days
        MAX_PAGES = max(16, (days_back // 20) + 2)  # 20일/페이지, 여유 2페이지
    else:
        MAX_PAGES = 16
    print(f"\n[flow] {total}일 x {len(all_tickers)}종목 처리 (MAX_PAGES={MAX_PAGES})")

    import re

    def _parse_int(s: str) -> int:
        cleaned = re.sub(r"[^-\d]", "", s.replace(",", ""))
        return int(cleaned) if cleaned else 0

    for i, d in enumerate(days, 1):
        ds          = d.isoformat()
        date_naver  = ds.replace("-", ".")
        prefix      = f"  [{i:3d}/{total}] {ds}"
        partial     = {"flow_ok": False, "tickers_found": 0, "tickers_missing": 0}

        # P1: 스크랩 전 휴장일 조기 체크 — 휴장일이면 전 종목 스크랩 낭비 방지
        if not _is_krx_trading_day(d):
            clear_failure(d, stage)
            counters["skipped"] += 1
            print(f"{prefix}  SKIP  KRX 휴장일 확인 — 스킵")
            continue

        result: dict = {}
        err_obj: Optional[Exception] = None

        for ticker in all_tickers:
            found = False
            for page in range(1, MAX_PAGES + 1):
                try:
                    resp = requests.get(
                        f"https://finance.naver.com/item/frgn.naver?code={ticker}&page={page}",
                        headers=_headers,
                        timeout=10,
                    )
                    soup   = BeautifulSoup(resp.text, "html.parser")
                    tables = soup.find_all("table")
                    if len(tables) <= 3:
                        break

                    rows = tables[3].find_all("tr")
                    for row in rows:
                        cols = [td.get_text(strip=True) for td in row.find_all("td")]
                        if not cols or cols[0] != date_naver:
                            continue
                        close_price = _parse_int(cols[1]) if len(cols) > 1 else 0
                        inst_shares = _parse_int(cols[5]) if len(cols) > 5 else 0
                        frgn_shares = _parse_int(cols[6]) if len(cols) > 6 else 0
                        inst_krw    = inst_shares * close_price
                        frgn_krw    = frgn_shares * close_price
                        result[ticker] = {
                            "foreign_net":   frgn_krw,
                            "inst_net":      inst_krw,
                            "retail_net":    -(frgn_krw + inst_krw),
                            "foreign_ratio": 0.65 if frgn_shares > 0 else 0.35,
                            "inst_ratio":    0.65 if inst_shares > 0 else 0.35,
                        }
                        found = True
                        break

                    if found:
                        break

                    # 마지막 행 날짜가 조회일보다 이전 -> 더 이상 탐색 무의미
                    data_rows = [r for r in rows if r.find("td")]
                    if data_rows:
                        last_cols = [td.get_text(strip=True)
                                     for td in data_rows[-1].find_all("td")]
                        if last_cols and last_cols[0] and last_cols[0] < date_naver:
                            break

                    time.sleep(0.05)

                except Exception as exc:
                    err_obj = exc
                    break

            if not found:
                partial["tickers_missing"] += 1

        partial["tickers_found"] = len(result)
        partial["flow_ok"] = len(result) > 0

        if not result:
            # P1: 휴장일이면 실패 레코드 대신 스킵
            if not _is_krx_trading_day(d):
                clear_failure(d, stage)
                counters["skipped"] += 1
                print(f"{prefix}  SKIP  KRX 휴장일 확인 — 스킵")
            else:
                exc_obj = err_obj or RuntimeError(f"전체 종목 수급 데이터 없음")
                save_failure(d, stage, exc_obj, partial)
                counters["failed"] += 1
                print(f"{prefix}  FAIL  found=0 missing={partial['tickers_missing']}")
        else:
            ss.save_investor_flow(ds, result)
            clear_failure(d, stage)
            if partial["tickers_missing"] > 0:
                counters["partial"] += 1
                print(f"{prefix}  WARN  found={len(result)} missing={partial['tickers_missing']}")
            else:
                counters["success"] += 1
                print(f"{prefix}  OK    found={len(result)}")

        # Naver 부하 방지 (날짜별 간격)
        time.sleep(0.3)

    return counters


# ============================================================================
# Stage 4: Universe (static backfill from korea_universe.UNIVERSE)
# ============================================================================

def run_universe(
    trading_days: list[date],
    force: bool,
    retry_only: bool,
) -> Counter:
    from src.data import snapshot_store as ss
    from src.data.loaders.korea_universe import UNIVERSE

    stage    = "universe"
    days     = _filter_days(
        trading_days, stage, force, retry_only,
        lambda d: bool(ss.load_naver_universe(d.isoformat()))
    )
    if not days:
        return Counter()

    all_tickers: list[str] = []
    for sector_tickers in UNIVERSE.values():
        all_tickers.extend(sector_tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    total    = len(days)
    counters: Counter = Counter()
    print(f"\n[universe] {total}일 처리 (static backfill {len(all_tickers)}종목)")

    metadata = {
        "source":         "static_backfill",
        "sector_count":   len(UNIVERSE),
        "ticker_count":   len(all_tickers),
        "sectors":        list(UNIVERSE.keys()),
    }

    for i, d in enumerate(days, 1):
        ds     = d.isoformat()
        prefix = f"  [{i:3d}/{total}] {ds}"
        try:
            ss.save_naver_universe(ds, all_tickers, metadata)
            clear_failure(d, stage)
            counters["success"] += 1
            print(f"{prefix}  OK  {len(all_tickers)}종목")
        except Exception as exc:
            save_failure(d, stage, exc, {"universe_ok": False})
            counters["failed"] += 1
            print(f"{prefix}  FAIL  {type(exc).__name__}: {exc}")

    return counters


# ============================================================================
# Stage 5: Fundamental (pykrx PER/PBR/EPS/BPS → Naver Finance fallback)
# ============================================================================

# 네이버 파이낸스 수급 기반 펀더멘털 캐시 (1회 수집 후 전 날짜 재사용)
_naver_fund_cache: Optional[Dict[str, dict]] = None


def _fetch_naver_fundamentals(tickers: list[str]) -> Dict[str, dict]:
    """
    네이버 파이낸스 종목 요약 페이지에서 PER/PBR/EPS/BPS 수집.

    KRX data.krx.co.kr API는 로그인 세션 필요(pykrx 1.x 우회 불가).
    네이버는 무인증으로 종목당 PER/PBR/EPS/BPS 제공.

    URL: https://finance.naver.com/item/main.naver?code={ticker}
    파싱: <table> 내 "PER(배)", "PBR(배)", "EPS(원)", "BPS(원)" 행에서 첫 번째 수치 추출.

    Returns:
        {ticker: {"per": float, "pbr": float, "eps": float, "bps": float,
                  "dividend_yield": float, "_source": "naver_finance"}}
    """
    import re
    import requests
    from bs4 import BeautifulSoup

    _headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://finance.naver.com/",
    }

    def _parse_num(s: str) -> float:
        cleaned = re.sub(r"[^0-9.\-]", "", s.replace(",", ""))
        try:
            return float(cleaned)
        except ValueError:
            return -1.0

    result: Dict[str, dict] = {}
    total = len(tickers)
    print(f"  [naver_fund] {total}종목 PER/PBR 수집 시작...")

    for idx, ticker in enumerate(tickers, 1):
        try:
            resp = requests.get(
                f"https://finance.naver.com/item/main.naver?code={ticker}",
                headers=_headers, timeout=10,
            )
            soup = BeautifulSoup(resp.text, "html.parser")

            per = pbr = eps = bps = div_yield = -1.0

            for table in soup.find_all("table"):
                rows = table.find_all("tr")
                for row in rows:
                    cells = [td.get_text(strip=True) for td in row.find_all(["th", "td"])]
                    if not cells or len(cells) < 2:
                        continue
                    label = cells[0]
                    val   = cells[1]

                    if "EPS" in label and "원" in label and eps < 0:
                        eps = _parse_num(val)
                    elif "BPS" in label and "원" in label and bps < 0:
                        bps = _parse_num(val)
                    elif label.startswith("PER") and per < 0:
                        per = _parse_num(val)
                    elif label.startswith("PBR") and pbr < 0:
                        pbr = _parse_num(val)
                    elif "배당수익률" in label and div_yield < 0 and len(cells) >= 2:
                        # 배당수익률(%) 행 — 두 번째 셀에 수치 있음
                        div_yield = _parse_num(val)

            # 배당수익률 보조 파싱: "0.81%" 패턴 태그 탐색
            if div_yield < 0:
                for elem in soup.find_all(["em", "span", "p", "td", "dd"]):
                    txt = elem.get_text(strip=True)
                    if "배당수익률" in txt:
                        m = re.search(r"(\d+\.\d+)\s*%", txt)
                        if m:
                            div_yield = float(m.group(1))
                            break

            fund_entry: dict = {
                "per":            per  if per  > 0 else -1.0,
                "pbr":            pbr  if pbr  > 0 else -1.0,
                "eps":            eps  if eps  > 0 else  0.0,
                "bps":            bps  if bps  > 0 else  0.0,
                "dividend_yield": div_yield if div_yield > 0 else 0.0,
                "_source":        "naver_finance",
            }
            result[ticker] = fund_entry

            if idx % 30 == 0 or idx == total:
                ok_cnt = sum(1 for v in result.values() if v["per"] > 0)
                print(f"  [naver_fund] {idx}/{total} 진행 중... PER 수집 성공: {ok_cnt}종목")

            time.sleep(0.12)  # Naver 부하 방지

        except Exception as e:
            result[ticker] = {
                "per": -1.0, "pbr": -1.0, "eps": 0.0,
                "bps": 0.0, "dividend_yield": 0.0, "_source": "naver_finance",
            }

    ok_count = sum(1 for v in result.values() if v["per"] > 0)
    print(f"  [naver_fund] 수집 완료: {ok_count}/{total}종목 PER 확보")
    return result


def run_fundamental(
    trading_days: list[date],
    force: bool,
    retry_only: bool,
) -> Counter:
    global _naver_fund_cache

    from src.data import snapshot_store as ss
    from src.data.loaders.korea_universe import UNIVERSE

    stage = "fundamental"
    days = _filter_days(
        trading_days, stage, force, retry_only,
        lambda d: ss.has_fundamental(d.isoformat())
    )
    if not days:
        return Counter()

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    total    = len(days)
    counters: Counter = Counter()

    # ── data.krx.co.kr 는 인증 필요 (LOGOUT 400 반환) — 항상 Naver Finance 사용 ──
    pykrx_available = False  # pykrx fundamental 완전 비활성화
    print(f"\n[fundamental] {total}일 x {len(all_tickers)}종목 처리")
    print(f"  ※ data.krx.co.kr 인증 필요 → 네이버 파이낸스 사용")
    if _naver_fund_cache is None:
        _naver_fund_cache = _fetch_naver_fundamentals(all_tickers)
    if not _naver_fund_cache:
        print("  FAIL 네이버 파이낸스 수집 실패 — fundamental 스킵")
        return Counter(failed=total)

    for i, d in enumerate(days, 1):
        ds       = d.isoformat()
        date_key = ds.replace("-", "")
        prefix   = f"  [{i:3d}/{total}] {ds}"
        partial: dict = {"tickers_ok": 0, "tickers_missing": 0}
        fund_dict: dict = {}
        _used_naver = not pykrx_available  # 최종 소스 추적 (src_label 용)

        if pykrx_available:
            # ── pykrx 경로 (P2: 최대 3회 재시도, P0: KeyError → Naver 폴백) ──
            raw_df = None
            last_exc: Optional[Exception] = None
            use_naver_fallback = False

            for attempt in range(1, 4):
                try:
                    raw_df = pykrx_stock.get_market_fundamental(date_key, market="ALL")
                    last_exc = None
                    break  # 성공
                except KeyError as exc:
                    # P0: 구조적 컬럼 오류 — 재시도해도 의미 없으므로 Naver 폴백
                    print(f"{prefix}  WARN  pykrx KeyError (컬럼 변경?) → Naver 폴백: {exc}")
                    use_naver_fallback = True
                    last_exc = exc
                    break
                except Exception as exc:
                    last_exc = exc
                    if attempt < 3:
                        print(f"{prefix}  WARN  pykrx 오류 ({attempt}/3): {exc} → 재시도")
                        time.sleep(1.0 * attempt)
                    else:
                        print(f"{prefix}  FAIL  pykrx 호출 실패 (3회): {exc}")

            if use_naver_fallback:
                # P0: pykrx KeyError → Naver 캐시 폴백 (미로드 시 즉시 수집)
                _used_naver = True
                if _naver_fund_cache is None:
                    print("  [naver_fund] pykrx KeyError 폴백 — Naver 수집 시작...")
                    _naver_fund_cache = _fetch_naver_fundamentals(all_tickers)
                if _naver_fund_cache:
                    fund_dict = _naver_fund_cache  # type: ignore[assignment]
                    partial["tickers_ok"]      = sum(1 for v in fund_dict.values() if v.get("per", -1) > 0)
                    partial["tickers_missing"] = len(all_tickers) - len(fund_dict)
                else:
                    save_failure(d, stage, last_exc or RuntimeError("pykrx KeyError + Naver 실패"), partial)
                    counters["failed"] += 1
                    time.sleep(1.0)
                    continue
            elif last_exc is not None:
                # 재시도 3회 모두 실패
                save_failure(d, stage, last_exc, partial)
                counters["failed"] += 1
                time.sleep(1.0)
                continue
            elif raw_df is None or raw_df.empty:
                # P1: 빈 응답 → 휴장일 여부 확인 후 스킵 또는 실패 기록
                if not _is_krx_trading_day(d):
                    clear_failure(d, stage)
                    counters["skipped"] += 1
                    print(f"{prefix}  SKIP  KRX 휴장일 확인 — 스킵")
                else:
                    exc_obj = RuntimeError(f"{ds} pykrx fundamental 데이터 없음")
                    save_failure(d, stage, exc_obj, partial)
                    counters["failed"] += 1
                    print(f"{prefix}  FAIL  빈 응답")
                time.sleep(1.0)
                continue
            else:
                # 정상 pykrx 데이터 처리
                fund_dict = {}
                for ticker in all_tickers:
                    if ticker in raw_df.index:
                        row = raw_df.loc[ticker]
                        per = float(row.get("PER", -1.0) or -1.0)
                        pbr = float(row.get("PBR", -1.0) or -1.0)
                        eps = float(row.get("EPS",  0.0) or  0.0)
                        bps = float(row.get("BPS",  0.0) or  0.0)
                        div = float(row.get("DIV",  0.0) or  0.0)
                        fund_dict[ticker] = {
                            "per": per if per > 0 else -1.0,
                            "pbr": pbr if pbr > 0 else -1.0,
                            "eps": eps, "bps": bps, "div": div,
                        }
                        partial["tickers_ok"] += 1
                    else:
                        partial["tickers_missing"] += 1

        else:
            # ── 네이버 파이낸스 Fallback 경로 ──────────────────────────────────
            # 동일 스냅샷을 모든 날짜에 저장 (펀더멘털은 일별로 크게 변하지 않음)
            fund_dict = _naver_fund_cache  # type: ignore[assignment]
            partial["tickers_ok"]      = sum(1 for v in fund_dict.values() if v.get("per", -1) > 0)
            partial["tickers_missing"] = len(all_tickers) - len(fund_dict)

        if not fund_dict:
            exc_obj = RuntimeError("유니버스 종목 PER/PBR 데이터 전무")
            save_failure(d, stage, exc_obj, partial)
            counters["failed"] += 1
            print(f"{prefix}  FAIL  ok=0 missing={partial['tickers_missing']}")
        else:
            ss.save_fundamental(ds, fund_dict)
            clear_failure(d, stage)
            src_label = " [naver]" if _used_naver else ""
            if partial["tickers_missing"] > 0:
                counters["partial"] += 1
                print(f"{prefix}  WARN{src_label}  ok={partial['tickers_ok']} missing={partial['tickers_missing']}")
            else:
                counters["success"] += 1
                print(f"{prefix}  OK{src_label}    ok={partial['tickers_ok']}")

        if pykrx_available:
            time.sleep(0.5)  # pykrx 서버 부하 방지

    return counters


# ── Stage W: 주봉 OHLCV (WeeklySnapshot 사전 수집) ──────────────────────────
# 백테스트 실행 중 yfinance 실시간 다운로드를 방지하기 위해 사전 수집.
# 스냅샷: data/snapshots/weekly/{YYYYMMDD}/manifest.json 존재 시 스킵.
def run_weekly(trading_days: list[date], force: bool = False) -> Counter:
    """주봉 OHLCV 일괄 사전 수집 — 날짜당 manifest 없을 때만 build_snapshot 실행."""
    from src.data.weekly_snapshot import build_snapshot, snapshot_exists
    from src.data.loaders.korea_universe import UNIVERSE

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    days = trading_days if force else [d for d in trading_days if not snapshot_exists(d.isoformat())]
    if not days:
        return Counter()

    total    = len(days)
    counters: Counter = Counter()
    print(f"\n[weekly] {total}일 주봉 수집 ({len(all_tickers)}종목/일)")

    for i, d in enumerate(days, 1):
        ds     = d.isoformat()
        prefix = f"  [{i:3d}/{total}] {ds}"
        try:
            result = build_snapshot(all_tickers, ds, force=force)
            ok_cnt = len(result)
            miss   = len(all_tickers) - ok_cnt
            if miss > 0:
                counters["partial"] += 1
                print(f"{prefix}  WARN  ok={ok_cnt} missing={miss}")
            else:
                counters["success"] += 1
                print(f"{prefix}  OK    ok={ok_cnt}")
        except Exception as exc:
            counters["failed"] += 1
            print(f"{prefix}  FAIL  {exc}")
        time.sleep(0.3)

    return counters


# ── 공통 필터 헬퍼 ────────────────────────────────────────────────────────────

def _filter_days(
    trading_days: list[date],
    stage: str,
    force: bool,
    retry_only: bool,
    has_data_fn,
) -> list[date]:
    """단계별 처리 날짜 필터링."""
    if retry_only:
        # 실패 파일에서 직접 날짜 수집 — trading_days 범위에 제한되지 않음
        result: list[date] = []
        for p in sorted(_FAIL_DIR.glob(f"20??-??-??_{stage}.json")):
            # 파일명: YYYY-MM-DD_<stage>.json — 날짜는 항상 앞 10자
            date_part = p.stem[:10]
            try:
                result.append(date.fromisoformat(date_part))
            except ValueError:
                pass
        if not result:
            print(f"[{stage}] 재시도할 실패 날짜 없음.")
        return result

    if force:
        return trading_days

    # 기본: 데이터 없는 날짜만
    return [d for d in trading_days if not has_data_fn(d)]


# ── 요약 출력 ─────────────────────────────────────────────────────────────────

def _print_summary(stage: str, counters: Counter, total: int) -> None:
    if not counters:
        print(f"  [{stage}] 처리할 날짜 없음 (전체 이미 수집됨)")
        return
    ok   = counters.get("success", 0)
    warn = counters.get("partial", 0)
    fail = counters.get("failed",  0)
    skip = counters.get("skipped", 0)
    print(f"  [{stage}] OK={ok}  WARN={warn}  FAIL={fail}  SKIP={skip}  합계={total}")


# ── 메인 수집 루프 ────────────────────────────────────────────────────────────

def run_collect(
    start: date,
    end: date,
    stages: list[str],
    force: bool = False,
    retry_only: bool = False,
) -> None:
    trading_days = kr_trading_days(start, end)
    total        = len(trading_days)

    print(f"\n수집 대상: {total}일  ({start} ~ {end})")
    print(f"stages={stages}  force={force}  retry_only={retry_only}\n")

    all_counters: Dict[str, Counter] = {}

    if "sentiment" in stages:
        c = run_sentiment(trading_days, force, retry_only)
        all_counters["sentiment"] = c
        _print_summary("sentiment", c, total)

    if "ohlcv" in stages:
        c = run_ohlcv(trading_days, force, retry_only)
        all_counters["ohlcv"] = c
        _print_summary("ohlcv", c, total)

    if "daily_bars" in stages:
        c = run_daily_bars(trading_days, force, retry_only)
        all_counters["daily_bars"] = c
        _print_summary("daily_bars", c, total)

    if "flow" in stages:
        c = run_flow(trading_days, force, retry_only)
        all_counters["flow"] = c
        _print_summary("flow", c, total)

    if "universe" in stages:
        c = run_universe(trading_days, force, retry_only)
        all_counters["universe"] = c
        _print_summary("universe", c, total)

    if "fundamental" in stages:
        c = run_fundamental(trading_days, force, retry_only)
        all_counters["fundamental"] = c
        _print_summary("fundamental", c, total)

    if "weekly" in stages:
        c = run_weekly(trading_days, force)
        all_counters["weekly"] = c
        _print_summary("weekly", c, total)

    # 전체 실패 집계
    print(f"\n{'='*60}")
    print(" 전체 요약")
    print(f"{'='*60}")
    for st, c in all_counters.items():
        print(f"  {st:12s}: OK={c.get('success',0)} WARN={c.get('partial',0)} FAIL={c.get('failed',0)}")

    total_fails = len(all_failures())
    if total_fails:
        print(f"\n실패 레코드 {total_fails}건 -> py scripts/collect_backtest_data.py --retry")
        stage_count = Counter(f["stage"] for f in all_failures())
        for st, cnt in stage_count.most_common():
            print(f"  stage={st}: {cnt}건")
    print()


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="백테스트용 과거 데이터 대량 수집",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--months", type=int, default=6,
                        help="오늘 기준 몇 개월 전부터 수집 (기본: 6)")
    parser.add_argument("--start",  type=str, default=None,
                        help="시작 날짜 YYYY-MM-DD")
    parser.add_argument("--end",    type=str, default=None,
                        help="종료 날짜 YYYY-MM-DD (기본: 어제)")
    parser.add_argument("--stages", nargs="+", default=ALL_STAGES,
                        choices=ALL_STAGES, metavar="STAGE",
                        help=f"수집할 단계 선택 (기본: {' '.join(ALL_STAGES)})")
    parser.add_argument("--retry",  action="store_true",
                        help="실패 레코드가 있는 날짜만 재시도")
    parser.add_argument("--status", action="store_true",
                        help="수집 현황 리포트만 출력 (수집 안 함)")
    parser.add_argument("--force",  action="store_true",
                        help="기존 스냅샷을 덮어쓰고 재수집")
    args = parser.parse_args()

    today    = date.today()
    end_date = date.fromisoformat(args.end) if args.end else today - timedelta(days=1)

    if args.start:
        start_date = date.fromisoformat(args.start)
    else:
        y, m = today.year, today.month - args.months
        while m <= 0:
            m += 12
            y -= 1
        start_date = date(y, m, today.day)

    if args.status:
        print_status(start_date, end_date, args.stages)
        return

    run_collect(start_date, end_date, stages=args.stages, force=args.force, retry_only=args.retry)
    print_status(start_date, end_date, args.stages)


if __name__ == "__main__":
    main()
