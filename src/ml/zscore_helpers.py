"""
Phase 6 z-score feature helpers (Codex 2026-05-15 design).

Pure calculation functions + snapshot loader, separated for re-use between
pipeline (BUY-time feature injection) and future ml_signal_filter inference.

No imports from pipeline.py or ml_signal_filter.py — avoid circular deps.
"""
from __future__ import annotations

import datetime as _dt
import statistics
from typing import Optional


# Hard clip range (Codex Phase 6 Q4): extreme outliers (gap_z up to ±97) hurt
# ML stability. ±5 covers ~99.9999% of normal-distribution samples.
Z_CLIP_MIN = -5.0
Z_CLIP_MAX = 5.0


def clip_z(v: float) -> float:
    """Hard clip a z-score to [Z_CLIP_MIN, Z_CLIP_MAX]."""
    return max(Z_CLIP_MIN, min(Z_CLIP_MAX, float(v)))


def load_flow_history(
    entry_date_str: str,
    target_loaded_days: int = 25,
    max_calendar_back: int = 40,
) -> dict[str, list[tuple[float, float]]]:
    """Load investor_flow snapshots for trading days before entry_date.

    Walks back day-by-day (calendar days) up to max_calendar_back. Stops once
    target_loaded_days snapshots are collected. Per ticker, accumulates list
    of (retail_net, foreign_net) tuples.

    Returns: {ticker: [(retail, foreign), ...]} — order is newest→oldest.
    """
    # Local import to avoid pulling src.data into pure-compute clients.
    from src.data.snapshot_store import load_investor_flow

    entry_dt = _dt.date.fromisoformat(entry_date_str)
    history: dict[str, list[tuple[float, float]]] = {}
    loaded = 0
    step_back = 1
    while loaded < target_loaded_days and step_back <= max_calendar_back:
        prev_dt = entry_dt - _dt.timedelta(days=step_back)
        step_back += 1
        prev_flow = load_investor_flow(prev_dt.isoformat())
        if not prev_flow:
            continue
        for ticker, d in prev_flow.items():
            if not isinstance(d, dict):
                continue
            history.setdefault(ticker, []).append((
                float(d.get("retail_net", 0.0)),
                float(d.get("foreign_net", 0.0)),
            ))
        loaded += 1
    return history


def compute_retail_foreign_z(
    today_retail: float,
    today_foreign: float,
    ticker_history: list[tuple[float, float]],
    days: int = 20,
    min_samples: int = 5,
) -> tuple[float, float]:
    """Compute 20-day rolling z-scores for retail and foreign net-buy.

    Args:
        today_retail: today's retail_net for the ticker
        today_foreign: today's foreign_net for the ticker
        ticker_history: list of (retail, foreign) from load_flow_history
        days: rolling window (use first `days` items from history)
        min_samples: minimum history length to compute z (else returns 0.0)

    Returns:
        (retail_z_clipped, foreign_z_clipped). Both 0.0 if insufficient
        history or zero std.
    """
    if len(ticker_history) < min_samples:
        return (0.0, 0.0)
    window = ticker_history[:days]
    retail_vals = [r for r, _ in window]
    foreign_vals = [f for _, f in window]

    retail_z = 0.0
    if len(retail_vals) > 1:
        m = statistics.mean(retail_vals)
        sd = statistics.pstdev(retail_vals)
        if sd > 0:
            retail_z = clip_z((today_retail - m) / sd)

    foreign_z = 0.0
    if len(foreign_vals) > 1:
        m = statistics.mean(foreign_vals)
        sd = statistics.pstdev(foreign_vals)
        if sd > 0:
            foreign_z = clip_z((today_foreign - m) / sd)

    return (retail_z, foreign_z)


def compute_gap_reversal_z(
    daily_df,
    window: int = 60,
    min_samples: int = 5,
) -> float:
    """Compute -gap × intraday_reversal 60-day rolling z-score.

    gap_pct[t]            = open[t] / close[t-1] - 1
    intraday_reversal[t]  = close[t] / open[t]   - 1
    gap_reversal[t]       = -gap_pct[t] * intraday_reversal[t]

    Returns clipped z-score of today's gap_reversal vs window. 0.0 if
    insufficient bars or zero std.
    """
    if daily_df is None or len(daily_df) < 15:
        return 0.0
    if not all(c in daily_df.columns for c in ("open", "close")):
        return 0.0
    closes = daily_df["close"].values
    opens = daily_df["open"].values
    series: list[float] = []
    for k in range(1, len(closes)):
        pc = closes[k - 1]
        if pc == 0:
            continue
        gp = opens[k] / pc - 1.0
        o = opens[k]
        if o == 0:
            continue
        ir = closes[k] / o - 1.0
        series.append(-gp * ir)
    if len(series) < min_samples:
        return 0.0
    today_gr = series[-1]
    hist = series[-(window + 1):-1] if len(series) > window else series[:-1]
    if len(hist) < 2:
        return 0.0
    m = sum(hist) / len(hist)
    var = sum((v - m) ** 2 for v in hist) / len(hist)
    sd = var ** 0.5
    if sd <= 0:
        return 0.0
    return clip_z((today_gr - m) / sd)


def compute_retail_chase_pressure(
    retail_z: float,
    change_pct: float,
    return_5d_pct: float,
    return_5d_clip: float = 0.10,
) -> float:
    """Combine retail z-score with momentum signals (clipped).

    chase = retail_z × (gap_up + clip(prev_5d_return / 100, ±10%))
    where gap_up = 1.0 if change_pct > 0 else 0.0.

    Note: this is NOT a re-normalized z-score; it's a product feature. Name
    "pressure" was inherited from initial design — kept for backward compat
    with DB column entry_retail_chase_pressure.

    Returns clipped value.
    """
    gap_up = 1.0 if change_pct > 0 else 0.0
    prev5 = max(-return_5d_clip, min(return_5d_clip, return_5d_pct / 100.0))
    return clip_z(retail_z * (gap_up + prev5))
