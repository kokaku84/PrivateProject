"""
PEAD (Post-Earnings-Announcement Drift) 서프라이즈 감지 모듈.

목적:
  분기 실적공시 직후(≤5 영업일) 서프라이즈 종목을 탐지해
  SwingAI PEAD_EARNINGS_SURPRISE 트리거에 신호를 제공한다.

데이터 소스:
  - data/snapshots/fundamental/annual/quarterly_YYYY_Qn.json (분기 재무제표)
  - data/snapshots/fundamental/{date}/fundamental_{date}.json (일별 EPS/PER)

서프라이즈 정의 (컨센서스 미보유 → 전 분기 대비 프록시):
  EPS_surprise_ratio = current_eps / prev_quarter_eps
  ≥ 1.10  → 10%+ 서프라이즈
  흑자전환  → prev_quarter_eps ≤ 0 and current_eps > 0

표준 공시 캘린더 (한국 DART 기준):
  Q1  결과: 5월 15일 ± 10 영업일
  H1  결과: 8월 14일 ± 10 영업일
  Q3  결과: 11월 14일 ± 10 영업일
  FY  결과: 3월 31일 ± 10 영업일

PEAD 신호 유효 기간: 공시일로부터 5 영업일 이내 → `is_pead_window(date_str)`
"""
from __future__ import annotations

import datetime
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from src.utils.logger import logger

_REPO          = Path(__file__).resolve().parent.parent.parent
_FUND_SNAP_DIR = _REPO / "data" / "snapshots" / "fundamental"

# 표준 DART 공시 캘린더: (월, 일) — ± PEAD_WINDOW_DAYS 내 유효
_DISCLOSURE_ANCHORS: list[tuple[int, int]] = [
    (3, 31),   # 연간(FY)
    (5, 15),   # Q1
    (8, 14),   # H1
    (11, 14),  # Q3
]
_PEAD_WINDOW_DAYS = 10   # 공시 후 ±10 영업일 이내


@dataclass
class PEADSignal:
    ticker:          str
    trigger:         str      # "EARNINGS_SURPRISE" | "PROFIT_TURNAROUND" | "NONE"
    surprise_ratio:  float    # current_eps / prev_eps (또는 0.0)
    is_turnaround:   bool     # 흑자전환 여부
    current_eps:     float
    prev_eps:        float
    quarter_label:   str      # "Q1_2023" 등
    confidence_boost: float   # 점수 보너스용 (0.0 ~ 1.0)

    @property
    def is_valid(self) -> bool:
        return self.trigger != "NONE"


def is_pead_window(date_str: str) -> bool:
    """오늘이 표준 DART 공시 캘린더 ±10 영업일 이내인지 확인."""
    try:
        d = datetime.date.fromisoformat(date_str)
    except ValueError:
        return False

    for month, day in _DISCLOSURE_ANCHORS:
        anchor = datetime.date(d.year, month, day)
        delta  = abs((d - anchor).days)
        if delta <= _PEAD_WINDOW_DAYS * 1.5:   # 영업일 근사 (1.5× 여유)
            return True
    return False


def _load_quarterly(year: int, quarter_label: str) -> Optional[dict]:
    """quarterly_YYYY_Qn.json 또는 quarterly_YYYY_H1.json 로드."""
    for suffix in (quarter_label, quarter_label.replace("Q2", "H1")):
        path = _FUND_SNAP_DIR / "annual" / f"quarterly_{year}_{suffix}.json"
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
    return None


def _get_quarter_for_date(date_str: str) -> tuple[int, str, int, str]:
    """날짜 → (현재 연도, 현재 분기 레이블, 이전 연도, 이전 분기 레이블)."""
    d = datetime.date.fromisoformat(date_str)
    m = d.month

    if m <= 3:
        return d.year - 1, "Q3", d.year - 1, "H1"
    elif m <= 5:
        return d.year, "Q1", d.year - 1, "Q3"
    elif m <= 8:
        return d.year, "H1", d.year, "Q1"
    else:
        return d.year, "Q3", d.year, "H1"


def get_pead_signal(date_str: str, ticker: str) -> PEADSignal:
    """종목의 PEAD 신호를 계산해 반환.

    Args:
        date_str: 'YYYY-MM-DD' 형식 백테스트 날짜 (또는 오늘).
        ticker:   6자리 KRX 종목코드.

    Returns:
        PEADSignal — trigger="NONE"이면 신호 없음.
    """
    _null = PEADSignal(
        ticker=ticker, trigger="NONE", surprise_ratio=0.0,
        is_turnaround=False, current_eps=0.0, prev_eps=0.0,
        quarter_label="", confidence_boost=0.0,
    )

    if not is_pead_window(date_str):
        return _null

    cur_yr, cur_q, prev_yr, prev_q = _get_quarter_for_date(date_str)

    cur_data  = _load_quarterly(cur_yr, cur_q)
    prev_data = _load_quarterly(prev_yr, prev_q)

    if cur_data is None or prev_data is None:
        logger.debug(f"[PEAD] {ticker} @{date_str}: 분기 데이터 없음")
        return _null

    cur_ticker  = cur_data.get(ticker)
    prev_ticker = prev_data.get(ticker)

    if cur_ticker is None or prev_ticker is None:
        return _null

    cur_eps  = float(cur_ticker.get("eps",  0.0) or 0.0)
    prev_eps = float(prev_ticker.get("eps", 0.0) or 0.0)

    if cur_eps == 0.0:
        return _null

    is_turnaround = (prev_eps <= 0.0 and cur_eps > 0.0)

    if prev_eps <= 0.0:
        surprise_ratio = 2.0 if is_turnaround else 0.0
    else:
        surprise_ratio = cur_eps / prev_eps

    quarter_label = f"{cur_q}_{cur_yr}"

    if is_turnaround:
        trigger = "PROFIT_TURNAROUND"
        confidence_boost = 0.20
    elif surprise_ratio >= 1.10:
        trigger = "EARNINGS_SURPRISE"
        confidence_boost = min(0.25, (surprise_ratio - 1.0) * 0.5)
    else:
        return _null

    # 추가 품질 확인: 영업이익률 개선 여부
    cur_op  = float(cur_ticker.get("operating_margin", 0.0) or 0.0)
    prev_op = float(prev_ticker.get("operating_margin", 0.0) or 0.0)
    op_improved = cur_op > prev_op + 5.0   # 5%p 이상 개선

    if not op_improved and not is_turnaround and surprise_ratio < 1.15:
        return _null   # 약한 서프라이즈 + 영업이익 개선 없음 → 스킵

    logger.info(
        f"[PEAD] {ticker} {quarter_label}: {trigger} "
        f"EPS={cur_eps:.0f} (prev={prev_eps:.0f}, ratio={surprise_ratio:.2f}) "
        f"OP_margin={cur_op:.1f}% (prev={prev_op:.1f}%)"
    )

    return PEADSignal(
        ticker=ticker,
        trigger=trigger,
        surprise_ratio=surprise_ratio,
        is_turnaround=is_turnaround,
        current_eps=cur_eps,
        prev_eps=prev_eps,
        quarter_label=quarter_label,
        confidence_boost=confidence_boost,
    )
