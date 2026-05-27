"""
MFE/MAE Tracker — 거래별 최대 수익/손실 궤적 추적기.

MFE (Max Favorable Excursion): 보유 기간 중 최대 수익률 (%)
MAE (Max Adverse Excursion):   보유 기간 중 최대 손실률 (%) — 음수

데이터 소스: data/snapshots/ohlcv/{date}/{ticker}.json 일봉 기반.
틱 데이터 없이 일봉 high/low만으로 계산 (충분한 근사치).

exit_trigger 표준화:
  HARD_SL        : 하드 손절 (HARD_SL)
  TRAIL_SL       : 트레일링 손절
  PROFIT_TARGET  : 익절 목표 도달
  TIME_STOP      : 시간 제한 강제 청산
  MA10_BREAK     : MA10 이탈 청산
  CRISIS_SL      : 글로벌 위기 강제 청산
  INVERSE_EOD    : 인버스 ETF 당일청산 의무
  MIN_HOLD_RELEASE: MIN_HOLD_DAYS 도달 후 조건부 청산
  MANUAL         : 수동/기타
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

_OHLCV_DIR = Path("data/snapshots/ohlcv")

# ── exit_trigger 분류 패턴 ─────────────────────────────────────────────────────
_TRIGGER_PATTERNS = [
    ("CRISIS_SL",        r"CRISIS_SL"),
    ("INVERSE_EOD",      r"인버스 ETF 당일청산|INVERSE_EOD|BEAR_SWING_INVERSE.*EOD"),
    ("HARD_SL",          r"HARD_SL|hard.?sl|손절.*HARD|STOP_LOSS|ATR_SL"),
    ("TRAIL_SL",         r"TRAIL(ING)?_SL|TRAILING.*SL|트레일|CHANDELIER_TRAIL"),
    ("PROFIT_TARGET",    r"PROFIT_TARGET|TAKE_PROFIT|익절|ATR_TP"),
    ("TIME_STOP",        r"TIME_STOP|TimeStop|시간.*정지|hold.*>="),
    ("MA10_BREAK",       r"MA10_BREAKDOWN|MA10_BREAK"),
    ("MIN_HOLD_RELEASE", r"MIN_HOLD"),
    ("MANUAL",           r".+"),   # 최후 fallback
]


def parse_exit_trigger(exit_reason: Optional[str]) -> str:
    """
    exit_reason 텍스트에서 exit_trigger ENUM 추출.

    Args:
        exit_reason: 자유 텍스트 형태의 청산 이유

    Returns:
        표준화된 exit_trigger 문자열
    """
    if not exit_reason:
        return "MANUAL"
    for trigger, pattern in _TRIGGER_PATTERNS:
        if re.search(pattern, exit_reason, re.IGNORECASE):
            return trigger
    return "MANUAL"


def _load_ohlcv_for_ticker(ticker: str, date_str: str) -> Optional[Dict]:
    """
    특정 날짜의 OHLCV 스냅샷 로드.

    Args:
        ticker:   6자리 KRX 코드
        date_str: 'YYYY-MM-DD' 형식

    Returns:
        {'open': float, 'high': float, 'low': float, 'close': float, 'volume': float}
        또는 None (데이터 없음)
    """
    json_path = _OHLCV_DIR / date_str / f"{ticker}.json"
    if not json_path.exists():
        return None
    try:
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
        # OHLCV snapshot은 {date: {close, high, low, open, volume, ...}} dict
        if isinstance(data, dict):
            # 해당 date_str 키가 있으면 우선, 없으면 마지막 키
            if date_str in data:
                return data[date_str]
            # 가장 최근 날짜
            last_key = sorted(data.keys())[-1]
            return data[last_key]
    except Exception:
        pass
    return None


def compute_mfe_mae(
    ticker:       str,
    entry_price:  float,
    entry_date:   str,
    exit_date:    str,
) -> Tuple[float, float]:
    """
    보유 기간 일봉 high/low 기반 MFE/MAE 계산.

    MFE = max((high_i - entry_price) / entry_price * 100)  [양수, %]
    MAE = min((low_i  - entry_price) / entry_price * 100)  [음수, %]

    Args:
        ticker:       KRX 6자리 코드 (ex. '005930')
        entry_price:  진입가 (KRW)
        entry_date:   'YYYY-MM-DD'
        exit_date:    'YYYY-MM-DD'

    Returns:
        (mfe_pct, mae_pct) — 데이터 없으면 (0.0, 0.0)
    """
    if entry_price <= 0:
        return 0.0, 0.0

    # 보유 기간의 모든 거래일 열거
    from datetime import date, timedelta
    try:
        d_start = date.fromisoformat(entry_date)
        d_end   = date.fromisoformat(exit_date)
    except ValueError:
        return 0.0, 0.0

    mfe = 0.0
    mae = 0.0
    found_any = False

    d = d_start
    while d <= d_end:
        date_str = d.isoformat()
        bar = _load_ohlcv_for_ticker(ticker, date_str)
        if bar:
            high = float(bar.get("high", entry_price))
            low  = float(bar.get("low",  entry_price))
            if high > 0 and low > 0:
                found_any = True
                mfe = max(mfe, (high - entry_price) / entry_price * 100.0)
                mae = min(mae, (low  - entry_price) / entry_price * 100.0)
        d += timedelta(days=1)

    if not found_any:
        return 0.0, 0.0
    return round(mfe, 4), round(mae, 4)


def backfill_mfe_mae(
    db_path:  str,
    ai_name:  Optional[str] = None,
    dry_run:  bool = False,
) -> Dict[str, int]:
    """
    DB의 mfe_pct=0, mae_pct=0인 거래에 대해 MFE/MAE + exit_trigger 백필.

    Args:
        db_path:  SQLite DB 경로 (trade_pairs 테이블)
        ai_name:  특정 AI만 처리 (None이면 전체)
        dry_run:  True면 DB 업데이트 생략, 통계만 반환

    Returns:
        {'updated': int, 'skipped': int, 'no_data': int}
    """
    import sqlite3

    conn   = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # mfe/mae가 0.0인 레코드 (= 아직 채워지지 않은 것)
    if ai_name:
        cursor.execute(
            "SELECT id, ticker, entry_price, entry_date, exit_date, exit_reason "
            "FROM trade_pairs WHERE mfe_pct = 0.0 AND mae_pct = 0.0 AND ai_name = ?",
            (ai_name,),
        )
    else:
        cursor.execute(
            "SELECT id, ticker, entry_price, entry_date, exit_date, exit_reason "
            "FROM trade_pairs WHERE mfe_pct = 0.0 AND mae_pct = 0.0"
        )

    rows = cursor.fetchall()
    stats = {"updated": 0, "skipped": 0, "no_data": 0}

    for row_id, ticker, entry_price, entry_date, exit_date, exit_reason in rows:
        ticker_str = str(ticker).zfill(6)
        mfe, mae   = compute_mfe_mae(ticker_str, float(entry_price), entry_date, exit_date)
        trigger    = parse_exit_trigger(exit_reason)

        if mfe == 0.0 and mae == 0.0:
            stats["no_data"] += 1
            if not dry_run:
                cursor.execute(
                    "UPDATE trade_pairs SET exit_trigger=? WHERE id=?",
                    (trigger, row_id),
                )
            continue

        stats["updated"] += 1
        if not dry_run:
            cursor.execute(
                "UPDATE trade_pairs SET mfe_pct=?, mae_pct=?, exit_trigger=? WHERE id=?",
                (mfe, mae, trigger, row_id),
            )

    if not dry_run:
        conn.commit()
    conn.close()
    return stats
