"""
Unit tests for SwingAI Phase 3 override triggers.

Tests:
  - _check_bb_rebound   : BOLLINGER_LOWER_REBOUND
  - _check_52w_high     : FIFTY_TWO_WEEK_HIGH_BREAKOUT
  - _check_pead         : PEAD_EARNINGS_SURPRISE
  - _check_swing_overrides : priority order + toggle flags
"""
import datetime
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from src.strategies.swing import SwingAI


def _make_prices(n: int = 60, trend: str = "up", base: float = 10000.0) -> pd.Series:
    """Create a simple price series for testing."""
    rng = np.random.default_rng(42)
    if trend == "up":
        prices = base + np.cumsum(np.abs(rng.normal(100, 30, n)))
    elif trend == "down":
        prices = base + np.cumsum(-np.abs(rng.normal(100, 30, n)))
    else:
        prices = np.full(n, base) + rng.normal(0, 50, n)
    return pd.Series(prices.clip(1000), dtype=float)


def _make_data(prices: pd.Series, vol_ratio: float = 1.5) -> pd.DataFrame:
    """Wrap prices into a DataFrame with volume and open columns."""
    n = len(prices)
    base_vol = 1_000_000
    vols = np.full(n, base_vol, dtype=float)
    vols[-1] = base_vol * vol_ratio  # last day has elevated volume
    return pd.DataFrame({
        "close": prices.values,
        "price": prices.values,
        "open":  prices.values,
        "high":  prices.values * 1.01,
        "low":   prices.values * 0.99,
        "volume": vols,
    })


class TestBollingerRebound(unittest.TestCase):
    """BOLLINGER_LOWER_REBOUND trigger tests."""

    def setUp(self):
        self.ai = SwingAI()
        self.ai._market_ctx = None

    def _make_bb_scenario(self, rsi_val: float = 35.0, vol_ratio: float = 1.5):
        """Prices that put close well BELOW BB_lower (2σ below MA20)."""
        n = 60
        base = np.full(n, 10000.0)
        # Last close = MA20 - 3σ (definitely below BB_lower)
        prices = pd.Series(base, dtype=float)
        ma20 = float(prices.rolling(20).mean().iloc[-1])
        std20 = float(prices.rolling(20).std().iloc[-1]) + 1.0
        prices.iloc[-1] = ma20 - 3.0 * std20  # well below BB_lower
        return prices

    @patch("src.utils.indicators.rsi", return_value=35.0)
    def test_bb_rebound_fires_when_all_conditions_met(self, _mock_rsi):
        prices = self._make_bb_scenario()
        data   = _make_data(prices, vol_ratio=1.5)
        result = self.ai._check_bb_rebound("005930", data, prices, gidx=0.60, weekly_tf=0.50)
        self.assertIsNotNone(result)
        score, reason, conf = result
        self.assertEqual(score, 65.0)
        self.assertIn("BOLLINGER_LOWER_REBOUND", reason)
        self.assertAlmostEqual(conf, 0.70)

    @patch("src.utils.indicators.rsi", return_value=35.0)
    def test_bb_rebound_blocked_when_weekly_tf_too_low(self, _mock_rsi):
        prices = self._make_bb_scenario()
        data   = _make_data(prices)
        result = self.ai._check_bb_rebound("005930", data, prices, gidx=0.60, weekly_tf=0.30)
        self.assertIsNone(result)

    @patch("src.utils.indicators.rsi", return_value=55.0)
    def test_bb_rebound_blocked_when_rsi_too_high(self, _mock_rsi):
        prices = self._make_bb_scenario()
        data   = _make_data(prices)
        result = self.ai._check_bb_rebound("005930", data, prices, gidx=0.60, weekly_tf=0.50)
        self.assertIsNone(result)

    @patch("src.utils.indicators.rsi", return_value=35.0)
    def test_bb_rebound_blocked_when_close_above_bb_lower(self, _mock_rsi):
        # Flat prices → close == MA20, not below BB_lower
        prices = pd.Series(np.full(60, 10000.0), dtype=float)
        data   = _make_data(prices)
        result = self.ai._check_bb_rebound("005930", data, prices, gidx=0.60, weekly_tf=0.50)
        self.assertIsNone(result)

    @patch("src.utils.indicators.rsi", return_value=35.0)
    def test_bb_rebound_blocked_when_vol_too_low(self, _mock_rsi):
        prices = self._make_bb_scenario()
        data   = _make_data(prices, vol_ratio=1.0)  # below 1.2× threshold
        result = self.ai._check_bb_rebound("005930", data, prices, gidx=0.60, weekly_tf=0.50)
        self.assertIsNone(result)


class TestFiftyTwoWeekHigh(unittest.TestCase):
    """FIFTY_TWO_WEEK_HIGH_BREAKOUT trigger tests."""

    def setUp(self):
        self.ai = SwingAI()
        self.ai._market_ctx = None

    def _make_52w_scenario(self, vol_ratio: float = 2.0, at_high: bool = True):
        """Prices near the 252-day high with an upward last close."""
        n = 60
        peak = 15000.0
        prices = np.linspace(12000, peak * 0.95, n)
        if at_high:
            prices[-1] = peak * 0.98  # within 3% of historical high
        else:
            prices[-1] = peak * 0.80  # far below historical high
        prices[-2] = prices[-1] - 100  # ensure yangbong (close > prev_close)
        return pd.Series(prices, dtype=float)

    def test_52w_high_fires_when_all_conditions_met(self):
        prices = self._make_52w_scenario(vol_ratio=2.0)
        data   = _make_data(prices, vol_ratio=2.0)
        result = self.ai._check_52w_high("005930", data, prices, gidx=0.60)
        self.assertIsNotNone(result)
        score, reason, conf = result
        self.assertEqual(score, 70.0)
        self.assertIn("FIFTY_TWO_WEEK_HIGH", reason)
        self.assertAlmostEqual(conf, 0.75)

    def test_52w_high_blocked_when_gidx_too_low(self):
        prices = self._make_52w_scenario()
        data   = _make_data(prices)
        result = self.ai._check_52w_high("005930", data, prices, gidx=0.20)
        self.assertIsNone(result)

    def test_52w_high_blocked_when_price_far_from_high(self):
        prices = self._make_52w_scenario(at_high=False)
        data   = _make_data(prices)
        result = self.ai._check_52w_high("005930", data, prices, gidx=0.60)
        self.assertIsNone(result)

    def test_52w_high_blocked_when_vol_too_low(self):
        prices = self._make_52w_scenario()
        data   = _make_data(prices, vol_ratio=1.0)  # below 1.5× threshold
        result = self.ai._check_52w_high("005930", data, prices, gidx=0.60)
        self.assertIsNone(result)

    def test_52w_high_blocked_when_eum_bong(self):
        """음봉 (close ≤ prev_close) → blocked."""
        prices = self._make_52w_scenario()
        prices.iloc[-1] = prices.iloc[-2] - 100  # 음봉
        data   = _make_data(prices, vol_ratio=2.0)
        result = self.ai._check_52w_high("005930", data, prices, gidx=0.60)
        self.assertIsNone(result)


class TestPEADOverride(unittest.TestCase):
    """PEAD_EARNINGS_SURPRISE trigger tests."""

    def setUp(self):
        self.ai = SwingAI()
        self.ai._market_ctx = None

    def _make_gap_data(self, gap_pct: float = 4.0, base: float = 10000.0) -> tuple:
        """Returns (prices, data) with an opening gap on the last bar."""
        n = 60
        prices = pd.Series(np.linspace(base, base * 1.05, n), dtype=float)
        prices.iloc[-1] = base * 1.05
        prices.iloc[-2] = base * 1.05 / (1 + gap_pct / 100.0)  # prev close before gap
        data = _make_data(prices)
        data.iloc[-1, data.columns.get_loc("open")] = prices.iloc[-1]
        return prices, data

    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 5, 10))
    @patch("src.data.pead_calculator.get_pead_signal")
    def test_pead_fires_when_signal_valid_and_gap_sufficient(self, mock_pead):
        from src.data.pead_calculator import PEADSignal
        mock_pead.return_value = PEADSignal(
            ticker="005930", trigger="EARNINGS_SURPRISE",
            surprise_ratio=1.20, is_turnaround=False,
            current_eps=500, prev_eps=417,
            quarter_label="Q1_2026", confidence_boost=0.10,
        )
        prices, data = self._make_gap_data(gap_pct=4.0)
        result = self.ai._check_pead("005930", data, prices, gidx=0.60, disparity=1.05)
        self.assertIsNotNone(result)
        score, reason, conf = result
        self.assertEqual(score, 75.0)
        self.assertIn("EARNINGS_SURPRISE", reason)
        self.assertAlmostEqual(conf, min(0.90, 0.82 + 0.10))

    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 5, 10))
    @patch("src.data.pead_calculator.get_pead_signal")
    def test_pead_blocked_when_disparity_too_high(self, mock_pead):
        from src.data.pead_calculator import PEADSignal
        mock_pead.return_value = PEADSignal(
            ticker="005930", trigger="EARNINGS_SURPRISE",
            surprise_ratio=1.20, is_turnaround=False,
            current_eps=500, prev_eps=417,
            quarter_label="Q1_2026", confidence_boost=0.10,
        )
        prices, data = self._make_gap_data(gap_pct=4.0)
        result = self.ai._check_pead("005930", data, prices, gidx=0.60, disparity=1.20)
        self.assertIsNone(result)

    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 5, 10))
    @patch("src.data.pead_calculator.get_pead_signal")
    def test_pead_blocked_when_gap_too_small(self, mock_pead):
        from src.data.pead_calculator import PEADSignal
        mock_pead.return_value = PEADSignal(
            ticker="005930", trigger="EARNINGS_SURPRISE",
            surprise_ratio=1.20, is_turnaround=False,
            current_eps=500, prev_eps=417,
            quarter_label="Q1_2026", confidence_boost=0.10,
        )
        prices, data = self._make_gap_data(gap_pct=1.0)  # gap < 3% threshold
        result = self.ai._check_pead("005930", data, prices, gidx=0.60, disparity=1.05)
        self.assertIsNone(result)

    @patch("src.config.settings.BACKTEST_DATE", None)
    @patch("src.data.pead_calculator.get_pead_signal")
    def test_pead_skipped_when_not_backtest_mode(self, mock_pead):
        prices, data = self._make_gap_data(gap_pct=4.0)
        result = self.ai._check_pead("005930", data, prices, gidx=0.60, disparity=1.05)
        self.assertIsNone(result)
        mock_pead.assert_not_called()


class TestSwingOverridePriority(unittest.TestCase):
    """_check_swing_overrides priority and toggle flag tests."""

    def setUp(self):
        self.ai = SwingAI()
        self.ai._market_ctx = None

    @patch("src.strategies.swing.SwingAI._check_pead", return_value=(75.0, "PEAD", 0.85))
    @patch("src.strategies.swing.SwingAI._check_52w_high", return_value=(70.0, "52W", 0.75))
    def test_pead_wins_over_52w_high(self, mock_52w, mock_pead):
        prices = _make_prices()
        data   = _make_data(prices)
        with patch.object(__import__("src.config.settings", fromlist=["settings"]),
                          "SWING_PEAD_ENABLED", True), \
             patch.object(__import__("src.config.settings", fromlist=["settings"]),
                          "SWING_52W_HIGH_ENABLED", True):
            result = self.ai._check_swing_overrides("005930", data, prices, 0.60, 0.50, 1.05)
        self.assertIsNotNone(result)
        self.assertEqual(result[0], 75.0)

    @patch("src.strategies.swing.SwingAI._check_pead", return_value=None)
    @patch("src.strategies.swing.SwingAI._check_52w_high", return_value=(70.0, "52W", 0.75))
    def test_52w_fires_when_pead_returns_none(self, mock_52w, mock_pead):
        prices = _make_prices()
        data   = _make_data(prices)
        with patch.object(__import__("src.config.settings", fromlist=["settings"]),
                          "SWING_PEAD_ENABLED", True), \
             patch.object(__import__("src.config.settings", fromlist=["settings"]),
                          "SWING_52W_HIGH_ENABLED", True), \
             patch.object(__import__("src.config.settings", fromlist=["settings"]),
                          "SWING_BOLLINGER_REBOUND_ENABLED", True):
            result = self.ai._check_swing_overrides("005930", data, prices, 0.60, 0.50, 1.05)
        self.assertIsNotNone(result)
        self.assertEqual(result[0], 70.0)

    @patch("src.strategies.swing.SwingAI._check_pead", return_value=(75.0, "PEAD", 0.85))
    def test_pead_skipped_when_toggle_off(self, mock_pead):
        prices = _make_prices()
        data   = _make_data(prices)
        import src.config.settings as _s
        original = _s.SWING_PEAD_ENABLED
        try:
            _s.SWING_PEAD_ENABLED = False
            result = self.ai._check_swing_overrides("005930", data, prices, 0.60, 0.50, 1.05)
        finally:
            _s.SWING_PEAD_ENABLED = original
        mock_pead.assert_not_called()

    @patch("src.strategies.swing.SwingAI._check_pead", return_value=None)
    @patch("src.strategies.swing.SwingAI._check_52w_high", return_value=None)
    @patch("src.strategies.swing.SwingAI._check_bb_rebound", return_value=None)
    def test_returns_none_when_all_miss(self, _m1, _m2, _m3):
        prices = _make_prices()
        data   = _make_data(prices)
        result = self.ai._check_swing_overrides("005930", data, prices, 0.60, 0.50, 1.05)
        self.assertIsNone(result)

    def test_exception_in_sub_check_is_swallowed(self):
        prices = _make_prices()
        data   = _make_data(prices)
        with patch("src.strategies.swing.SwingAI._check_pead", side_effect=RuntimeError("boom")):
            # Should not raise, just return None or proceed to next check
            result = self.ai._check_swing_overrides("005930", data, prices, 0.60, 0.50, 1.05)
        # result may be None or a value from subsequent checks — just must not raise
        self.assertTrue(result is None or isinstance(result, tuple))


if __name__ == "__main__":
    unittest.main()
