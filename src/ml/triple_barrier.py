"""
Phase 7: Triple-Barrier Labeling (Lopez de Prado).

Given a trade's entry, compute label by walking forward up to max_hold days
and checking if upper barrier (TP) or lower barrier (SL) was hit first.

Daily-bar ambiguity policy (Codex Phase 7 Q1, 2026-05-17):
  When High >= TP AND Low <= SL on the same bar, we cannot know which was
  hit first. We classify as SL-first (label=0) — false positive is more
  costly than false negative for the meta-labeler.

Hyperparameters per AI (Codex recommendation):
  StatisticalAI: k_tp=2.0, k_sl=1.5, max_hold=3
  HunterAI:      k_tp=1.5, k_sl=1.2, max_hold=2
  SwingAI:       k_tp=3.0, k_sl=2.0, max_hold=12
  EmotionalAI:   k_tp=2.5, k_sl=1.8, max_hold=6
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

# Per-AI hyperparameters (Codex Phase 7 design)
AI_TB_PARAMS: dict[str, dict] = {
    "StatisticalAI": {"k_tp": 2.0, "k_sl": 1.5, "max_hold_days": 3},
    "HunterAI":      {"k_tp": 1.5, "k_sl": 1.2, "max_hold_days": 2},
    "SwingAI":       {"k_tp": 3.0, "k_sl": 2.0, "max_hold_days": 12},
    "EmotionalAI":   {"k_tp": 2.5, "k_sl": 1.8, "max_hold_days": 6},
}

# ATR fallback (decimal: 0.025 = 2.5%). entry_atr_pct in DB is stored as decimal,
# not raw percent (mean ~0.04 = 4%, max ~0.13 = 13% across actual data).
ATR_FALLBACK_PCT = 0.025

_SNAP_DIR = Path("data/snapshots/ohlcv")
_OHLCV_CACHE: dict = {}


@dataclass
class TripleBarrierLabel:
    label: int           # 1 = TP hit (clean), 0 = SL/vertical/ambiguous
    event: str           # tp_first | sl_first | ambiguous_sl_first | vertical | missing
    day_hit: int         # day offset where barrier hit (0 = entry day, never)
    missing_days: int    # number of days within max_hold with no OHLCV data
    atr_used: float      # atr_pct used (may be fallback)
    atr_fallback: bool   # whether fallback was applied


def _load_ticker_history(ticker: str, entry_date: str, max_hold_days: int) -> dict:
    """Load a ticker's history covering post-entry days.

    Snapshots are per-ticker JSON files inside per-date folders. Each file
    contains ~60 days of past bars from the snapshot date. To get bars for
    days AFTER entry_date, we need a snapshot taken AT or AFTER (entry_date +
    max_hold_days). Searches forward up to 30 days from that target.
    """
    target_dt = pd.to_datetime(entry_date) + pd.Timedelta(days=max_hold_days)
    cache_key = (ticker, target_dt.strftime("%Y-%m-%d"))
    if cache_key in _OHLCV_CACHE:
        return _OHLCV_CACHE[cache_key]
    for offset in range(30):
        check = (target_dt + pd.Timedelta(days=offset)).strftime("%Y-%m-%d")
        fp = _SNAP_DIR / check / f"{ticker}.json"
        if fp.exists():
            try:
                with open(fp, encoding="utf-8") as f:
                    _OHLCV_CACHE[cache_key] = json.load(f)
                return _OHLCV_CACHE[cache_key]
            except Exception:
                pass
    _OHLCV_CACHE[cache_key] = {}
    return {}


def compute_triple_barrier_label(
    ticker: str,
    entry_date: str,
    entry_price: float,
    entry_atr_pct: Optional[float],
    k_tp: float,
    k_sl: float,
    max_hold_days: int,
) -> TripleBarrierLabel:
    """Compute triple-barrier label for a single trade.

    Walks forward up to max_hold_days. Returns label=1 only when TP is hit
    without ambiguity (no same-day SL touch).

    Missing-day handling: if all max_hold days are missing OHLCV, returns
    event="missing", label=0.
    """
    atr_used = float(entry_atr_pct) if entry_atr_pct and entry_atr_pct > 0 else ATR_FALLBACK_PCT
    atr_fallback = atr_used != entry_atr_pct
    if entry_price is None or entry_price <= 0:
        return TripleBarrierLabel(0, "missing_entry_price", 0, max_hold_days,
                                  atr_used, atr_fallback)

    # atr_used is decimal (0.04 = 4%); no /100 division.
    tp = entry_price * (1.0 + k_tp * atr_used)
    sl = entry_price * (1.0 - k_sl * atr_used)
    edt = pd.to_datetime(entry_date)
    hist = _load_ticker_history(ticker, entry_date, max_hold_days)

    missing_days = 0
    for d in range(1, max_hold_days + 1):
        check = (edt + pd.Timedelta(days=d)).strftime("%Y-%m-%d")
        bar = hist.get(check)
        if not bar:
            missing_days += 1
            continue
        try:
            hi = float(bar.get("high") or bar.get("High") or 0)
            lo = float(bar.get("low") or bar.get("Low") or 0)
        except (TypeError, ValueError):
            missing_days += 1
            continue
        if hi <= 0 or lo <= 0:
            missing_days += 1
            continue
        tp_hit = hi >= tp
        sl_hit = lo <= sl
        # Codex Q1: SL-first policy for ambiguous daily bars
        if tp_hit and sl_hit:
            return TripleBarrierLabel(0, "ambiguous_sl_first", d, missing_days,
                                      atr_used, atr_fallback)
        if tp_hit:
            return TripleBarrierLabel(1, "tp_first", d, missing_days, atr_used, atr_fallback)
        if sl_hit:
            return TripleBarrierLabel(0, "sl_first", d, missing_days, atr_used, atr_fallback)
    # Vertical barrier hit
    if missing_days == max_hold_days:
        return TripleBarrierLabel(0, "missing", 0, missing_days, atr_used, atr_fallback)
    return TripleBarrierLabel(0, "vertical", max_hold_days, missing_days, atr_used, atr_fallback)


def label_trade_pairs(
    df: pd.DataFrame,
    ai_name: str,
    overrides: Optional[dict] = None,
) -> pd.DataFrame:
    """Add tb_label, tb_event, tb_day, tb_missing_days, tb_atr_used columns to df.

    df must have: ticker, entry_date, entry_price, entry_atr_pct.
    """
    params = dict(AI_TB_PARAMS.get(ai_name, {"k_tp": 2.0, "k_sl": 1.5, "max_hold_days": 3}))
    if overrides:
        params.update(overrides)
    k_tp = params["k_tp"]
    k_sl = params["k_sl"]
    max_hold = params["max_hold_days"]

    labels = []
    events = []
    days = []
    missings = []
    atrs = []
    for _, row in df.iterrows():
        r = compute_triple_barrier_label(
            row["ticker"], row["entry_date"], row.get("entry_price"),
            row.get("entry_atr_pct"), k_tp, k_sl, max_hold,
        )
        labels.append(r.label)
        events.append(r.event)
        days.append(r.day_hit)
        missings.append(r.missing_days)
        atrs.append(r.atr_used)
    result = df.copy()
    result["tb_label"] = labels
    result["tb_event"] = events
    result["tb_day"] = days
    result["tb_missing_days"] = missings
    result["tb_atr_used"] = atrs
    return result
