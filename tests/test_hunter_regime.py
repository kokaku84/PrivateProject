"""HunterAI regime classifier boundary tests.

Verifies behavior-preserving refactor: every gidx/market_20d boundary
matches hunter.py original if/elif branches.
"""
import pytest
from src.core.ai.hunter_regime import (
    HunterRegime, AccumulationRegime,
    HUNTER_LEVERS, ACCUMULATION_LEVERS,
    classify_hunter_regime, classify_accumulation_regime,
    get_accumulation_rsi_bounds,
)


# ===== classify_hunter_regime boundary tests =====

class TestHunterRegimeBoundaries:
    # gidx < 0.35 -> BEAR
    def test_gidx_below_bear_threshold(self):
        assert classify_hunter_regime(0.34, market_20d_return=0.0) == HunterRegime.BEAR
        assert classify_hunter_regime(0.00, market_20d_return=0.0) == HunterRegime.BEAR

    def test_gidx_at_bear_boundary_is_sideways(self):
        # gidx == 0.35 NOT < 0.35 -> falls through to SIDEWAYS
        assert classify_hunter_regime(0.35, market_20d_return=0.0) == HunterRegime.SIDEWAYS

    # 0.35 <= gidx <= 0.65 -> SIDEWAYS
    def test_gidx_sideways_range(self):
        assert classify_hunter_regime(0.50, market_20d_return=0.0) == HunterRegime.SIDEWAYS
        assert classify_hunter_regime(0.65, market_20d_return=0.0) == HunterRegime.SIDEWAYS  # not >

    # 0.65 < gidx < 0.68 -> BULL
    def test_gidx_just_above_bull_threshold(self):
        assert classify_hunter_regime(0.66, market_20d_return=0.0) == HunterRegime.BULL
        assert classify_hunter_regime(0.67, market_20d_return=0.0) == HunterRegime.BULL

    # gidx >= 0.68 + market_20d in (-0.03, 0.03) -> BULL_RECLASS
    def test_bull_reclass_with_small_market_20d(self):
        assert classify_hunter_regime(0.68, market_20d_return=0.0) == HunterRegime.BULL_RECLASS
        assert classify_hunter_regime(0.80, market_20d_return=0.029) == HunterRegime.BULL_RECLASS
        assert classify_hunter_regime(0.80, market_20d_return=-0.029) == HunterRegime.BULL_RECLASS

    # gidx >= 0.68 + market_20d at threshold -> BULL (strict <)
    def test_bull_reclass_excludes_threshold_boundary(self):
        # -0.03 is NOT < -0.03 (strict)
        assert classify_hunter_regime(0.80, market_20d_return=0.03) == HunterRegime.BULL
        assert classify_hunter_regime(0.80, market_20d_return=-0.03) == HunterRegime.BULL

    # gidx >= 0.68 + market_20d None -> BULL (no reclass)
    def test_bull_reclass_none_market_20d(self):
        assert classify_hunter_regime(0.80, market_20d_return=None) == HunterRegime.BULL

    # KOSPI regime disabled -> never BULL_RECLASS
    def test_kospi_regime_disabled(self):
        assert classify_hunter_regime(
            0.80, market_20d_return=0.0, kospi_regime_enabled=False
        ) == HunterRegime.BULL

    # gidx == 0.68 boundary (>=)
    def test_gidx_at_reclass_threshold(self):
        assert classify_hunter_regime(0.68, market_20d_return=0.0) == HunterRegime.BULL_RECLASS
        # at 0.67 just below -> BULL
        assert classify_hunter_regime(0.67, market_20d_return=0.0) == HunterRegime.BULL


# ===== classify_accumulation_regime boundary tests =====

class TestAccumulationRegime:
    def test_below_bear(self):
        assert classify_accumulation_regime(0.54) == AccumulationRegime.BEAR
        assert classify_accumulation_regime(0.30) == AccumulationRegime.BEAR

    def test_at_bear_boundary_is_normal(self):
        # 0.55 NOT < 0.55 -> NORMAL
        assert classify_accumulation_regime(0.55) == AccumulationRegime.NORMAL

    def test_above_bear(self):
        assert classify_accumulation_regime(0.70) == AccumulationRegime.NORMAL


# ===== get_accumulation_rsi_bounds defensive expansion =====

class TestAccumulationRsiBounds:
    def test_bear_normal_sector(self):
        bounds = get_accumulation_rsi_bounds(ACCUMULATION_LEVERS[AccumulationRegime.BEAR], False)
        assert bounds == (52.0, 73.0)

    def test_bear_defensive_sector(self):
        bounds = get_accumulation_rsi_bounds(ACCUMULATION_LEVERS[AccumulationRegime.BEAR], True)
        assert bounds == (52.0, 78.0)

    def test_normal_normal_sector(self):
        bounds = get_accumulation_rsi_bounds(ACCUMULATION_LEVERS[AccumulationRegime.NORMAL], False)
        assert bounds == (48.0, 73.0)

    def test_normal_defensive_sector_no_expansion(self):
        # In NORMAL regime, defensive sector should NOT get expansion (max == max_defensive)
        bounds = get_accumulation_rsi_bounds(ACCUMULATION_LEVERS[AccumulationRegime.NORMAL], True)
        assert bounds == (48.0, 73.0)


# ===== Lever value sanity =====

class TestLeverValues:
    def test_hunter_levers_match_production(self):
        # BEAR (most strict)
        bear = HUNTER_LEVERS[HunterRegime.BEAR]
        assert bear.gap_thresh == 4.0
        assert bear.rvol_op_thr == 4.0
        assert bear.atr_thresh == 0.025
        assert bear.rsi_upper == 85.0

        # BULL (most relaxed)
        bull = HUNTER_LEVERS[HunterRegime.BULL]
        assert bull.gap_thresh == 3.0
        assert bull.rvol_op_thr == 3.0
        assert bull.atr_thresh == 0.015
        assert bull.rsi_upper == 88.0

        # SIDEWAYS and BULL_RECLASS same values
        side = HUNTER_LEVERS[HunterRegime.SIDEWAYS]
        reclass = HUNTER_LEVERS[HunterRegime.BULL_RECLASS]
        assert side == reclass

    def test_accumulation_levers_p22_values(self):
        bear = ACCUMULATION_LEVERS[AccumulationRegime.BEAR]
        assert bear.rsi_min == 52.0
        assert bear.rsi_max == 73.0
        assert bear.rsi_max_defensive == 78.0

        normal = ACCUMULATION_LEVERS[AccumulationRegime.NORMAL]
        assert normal.rsi_min == 48.0
        assert normal.rsi_max == 73.0
        assert normal.rsi_max_defensive == 73.0  # no expansion in NORMAL
