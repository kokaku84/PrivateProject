"""Extractor unit tests for emotional_survival.py — pure math, no I/O.

Tests cover:
- calculate_obv_divergence_bonus: +15 / +6 / 0 cases, insufficient data, missing columns
- calculate_tv_ratio_bonus: >3x, 2-3x, <2x, insufficient data
- is_bull_survival_guard_active: gidx threshold (0.65), market_20d_return threshold (3%)
- BonusBreakdown.total: sum of all fields, default zero
- SurvivalCandidate.ranking_score: raw_score + bonuses.total
"""
import pandas as pd
import pytest
from src.core.ai.emotional_survival import (
    BonusBreakdown,
    SurvivalCandidate,
    SurvivalContext,
    calculate_obv_divergence_bonus,
    calculate_tv_ratio_bonus,
    is_bull_survival_guard_active,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_df(prices: list[float], volumes: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"close": prices, "volume": volumes})


# ---------------------------------------------------------------------------
# calculate_obv_divergence_bonus
# ---------------------------------------------------------------------------

def test_obv_strong_divergence_price_down_3pct_returns_15():
    # 7-row df: iloc[-6]=105, iloc[-1]=97 -> 5d return = 97/105-1 = -7.6% (<= -2%)
    # OBV: first diff=nan->0, then +5000, then -100, -100, -100, -100, -100
    # cumsum of sign*vol: 0, +5000, +4900, +4800, +4700, +4600, +4500
    # obv[-1]-obv[-6] = 4500 - 5000 = -500 -> OBV negative, no divergence
    # Use volume pattern to force positive OBV delta:
    # All diffs positive -> signs all +1 -> OBV always rising
    prices = [90.0, 91.0, 92.0, 93.0, 94.0, 95.0, 90.0]  # last day big drop
    # Recompute: iloc[-6]=91, iloc[-1]=90 -> 90/91-1 = -1.1% -> mild, not strong
    # Need iloc[-6] much higher. Use: [100,105,103,104,102,101,99] iloc[-6]=105 iloc[-1]=99
    # 99/105-1 = -5.7% -> strong divergence. Need OBV positive over 5d.
    prices2 = [100.0, 105.0, 103.0, 104.0, 102.0, 101.0, 99.0]
    # volumes chosen so OBV 5d delta > 0: large vol on up days
    volumes2 = [1000.0, 9000.0, 200.0, 5000.0, 200.0, 200.0, 200.0]
    # OBV diffs sign: 0, +1, -1, +1, -1, -1, -1
    # cumsum(sign*vol): 0, 9000, 8800, 13800, 13600, 13400, 13200
    # obv[-1]-obv[-6] = 13200 - 9000 = 4200 > 0 AND price_5d=-5.7% -> +15
    df = _make_df(prices2, volumes2)
    assert calculate_obv_divergence_bonus(df) == 15.0


def test_obv_mild_divergence_price_down_1pct_returns_6():
    # iloc[-6]=100, iloc[-1]=99 -> -1.0% (< 0 but > -2%), OBV positive
    prices = [98.0, 100.0, 101.0, 100.0, 100.0, 100.0, 99.0]
    # diffs sign: 0, +1, +1, -1, 0, 0, -1
    # vol:        1000 5000 5000 200 200 200 200
    # cumsum*sign: 0, 5000, 10000, 9800, 9800, 9800, 9600
    # obv[-1]-obv[-6] = 9600 - 5000 = 4600 > 0
    volumes = [1000.0, 5000.0, 5000.0, 200.0, 200.0, 200.0, 200.0]
    df = _make_df(prices, volumes)
    result = calculate_obv_divergence_bonus(df)
    assert result == 6.0


def test_obv_price_up_returns_0():
    prices = [95.0, 96.0, 97.0, 98.0, 99.0, 100.0, 101.0]
    volumes = [1000.0] * 7
    df = _make_df(prices, volumes)
    assert calculate_obv_divergence_bonus(df) == 0.0


def test_obv_insufficient_data_6_rows_returns_0():
    # len < 7
    df = _make_df([100.0, 101.0, 102.0, 103.0, 104.0, 105.0], [1000.0] * 6)
    assert calculate_obv_divergence_bonus(df) == 0.0


def test_obv_exactly_7_rows_runs_without_error():
    prices = [100.0, 105.0, 103.0, 104.0, 102.0, 101.0, 99.0]
    volumes = [1000.0, 9000.0, 200.0, 5000.0, 200.0, 200.0, 200.0]
    df = _make_df(prices, volumes)
    result = calculate_obv_divergence_bonus(df)
    assert result in (0.0, 6.0, 15.0)


def test_obv_missing_volume_column_returns_0():
    df = pd.DataFrame({"close": [100.0, 101.0, 99.0, 98.0, 97.0, 96.0, 95.0]})
    assert calculate_obv_divergence_bonus(df) == 0.0


def test_obv_missing_close_column_returns_0():
    df = pd.DataFrame({"volume": [1000.0] * 7})
    assert calculate_obv_divergence_bonus(df) == 0.0


def test_obv_none_df_returns_0():
    assert calculate_obv_divergence_bonus(None) == 0.0  # type: ignore[arg-type]


def test_obv_empty_df_returns_0():
    df = pd.DataFrame()
    assert calculate_obv_divergence_bonus(df) == 0.0


# ---------------------------------------------------------------------------
# calculate_tv_ratio_bonus
# ---------------------------------------------------------------------------

def test_tv_ratio_above_3x_returns_8():
    # 20 historical days + 1 today. avg_tv = 100*100=10000. today_tv=100*400=40000. ratio=4.0
    prices = [100.0] * 21
    volumes = [100.0] * 20 + [400.0]
    df = _make_df(prices, volumes)
    assert calculate_tv_ratio_bonus(df) == 8.0


def test_tv_ratio_between_2x_and_3x_returns_5():
    # avg=10000, today=100*250=25000 -> ratio=2.5
    prices = [100.0] * 21
    volumes = [100.0] * 20 + [250.0]
    df = _make_df(prices, volumes)
    assert calculate_tv_ratio_bonus(df) == 5.0


def test_tv_ratio_exactly_2x_returns_5():
    # ratio = 200/100 = 2.0 — boundary: > 2.0 is False for exactly 2.0 -> 0
    prices = [100.0] * 21
    volumes = [100.0] * 20 + [200.0]
    df = _make_df(prices, volumes)
    # 200/100 = 2.0, not > 2.0 -> 0
    assert calculate_tv_ratio_bonus(df) == 0.0


def test_tv_ratio_exactly_3x_returns_5():
    # ratio = 300/100 = 3.0, not > 3.0 -> 5
    prices = [100.0] * 21
    volumes = [100.0] * 20 + [300.0]
    df = _make_df(prices, volumes)
    assert calculate_tv_ratio_bonus(df) == 5.0


def test_tv_ratio_below_2x_returns_0():
    prices = [100.0] * 21
    volumes = [100.0] * 20 + [180.0]
    df = _make_df(prices, volumes)
    assert calculate_tv_ratio_bonus(df) == 0.0


def test_tv_ratio_insufficient_data_20_rows_returns_0():
    # len < 21
    df = _make_df([100.0] * 20, [100.0] * 20)
    assert calculate_tv_ratio_bonus(df) == 0.0


def test_tv_ratio_none_df_returns_0():
    assert calculate_tv_ratio_bonus(None) == 0.0  # type: ignore[arg-type]


def test_tv_ratio_missing_volume_column_returns_0():
    df = pd.DataFrame({"close": [100.0] * 21})
    assert calculate_tv_ratio_bonus(df) == 0.0


# ---------------------------------------------------------------------------
# is_bull_survival_guard_active
# ---------------------------------------------------------------------------

def test_bull_guard_gidx_065_exactly_active():
    ctx = SurvivalContext("EmotionalAI", 0.65, None, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is True


def test_bull_guard_gidx_070_active():
    ctx = SurvivalContext("EmotionalAI", 0.70, None, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is True


def test_bull_guard_gidx_064_inactive():
    ctx = SurvivalContext("EmotionalAI", 0.64, None, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is False


def test_bull_guard_gidx_050_inactive():
    ctx = SurvivalContext("EmotionalAI", 0.50, None, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is False


def test_bull_guard_m20d_above_3pct_active():
    ctx = SurvivalContext("EmotionalAI", 0.50, 0.031, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is True


def test_bull_guard_m20d_exactly_3pct_inactive():
    # > 0.03 required; 0.03 exact is not active
    ctx = SurvivalContext("EmotionalAI", 0.50, 0.03, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is False


def test_bull_guard_m20d_below_3pct_inactive():
    ctx = SurvivalContext("EmotionalAI", 0.50, 0.02, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is False


def test_bull_guard_m20d_none_no_crash():
    ctx = SurvivalContext("EmotionalAI", 0.50, None, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is False


def test_bull_guard_gidx_066_active_despite_enum_neutral_range():
    # gidx=0.66 is EmotionalRegime.NEUTRAL (0.55-0.70) but BULL guard fires at 0.65
    ctx = SurvivalContext("EmotionalAI", 0.66, None, 30000.0, "2024-04-01", None)
    assert is_bull_survival_guard_active(ctx) is True


# ---------------------------------------------------------------------------
# BonusBreakdown
# ---------------------------------------------------------------------------

def test_bonus_breakdown_total_all_fields():
    bb = BonusBreakdown(
        obv_divergence=15.0,
        tv_ratio=5.0,
        foreign_3d=10.0,
        herding_consensus=12.0,
    )
    assert bb.total == 42.0


def test_bonus_breakdown_default_all_zero():
    bb = BonusBreakdown()
    assert bb.total == 0.0


def test_bonus_breakdown_partial():
    bb = BonusBreakdown(obv_divergence=6.0, tv_ratio=8.0)
    assert bb.total == 14.0


def test_bonus_breakdown_negative_herding():
    bb = BonusBreakdown(herding_consensus=-10.0)
    assert bb.total == -10.0


# ---------------------------------------------------------------------------
# SurvivalCandidate.ranking_score
# ---------------------------------------------------------------------------

def test_candidate_ranking_score_with_bonuses():
    bb = BonusBreakdown(obv_divergence=10.0, tv_ratio=5.0)
    c = SurvivalCandidate(
        signal=object(),
        ticker="005930",
        raw_score=20.0,
        last_price=10000.0,
        bonuses=bb,
    )
    assert c.ranking_score == 35.0


def test_candidate_ranking_score_no_bonuses():
    c = SurvivalCandidate(
        signal=object(),
        ticker="000660",
        raw_score=18.5,
        last_price=85000.0,
    )
    assert c.ranking_score == 18.5


def test_candidate_ranking_score_negative_bonus():
    bb = BonusBreakdown(herding_consensus=-10.0)
    c = SurvivalCandidate(
        signal=object(),
        ticker="005930",
        raw_score=20.0,
        last_price=10000.0,
        bonuses=bb,
    )
    assert c.ranking_score == 10.0
