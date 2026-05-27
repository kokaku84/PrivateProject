"""
Unit tests for EmotionalAI Phase 2 override triggers.

Tests:
  - _check_retail_capitulation  : RETAIL_CAPITULATION_CONTRARIAN
  - _check_news_shock           : PREMARKET_NEWS_SHOCK
  - _check_short_squeeze        : SHORT_SQUEEZE_SETUP
  - _check_overrides            : priority order + toggle flags
"""
import datetime
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from src.strategies.emotional import EmotionalAI


def _make_data(n: int = 30, base: float = 10000.0, vol_ratio: float = 1.5) -> pd.DataFrame:
    prices = np.linspace(base * 0.95, base, n)
    base_vol = 1_000_000
    vols = np.full(n, base_vol, dtype=float)
    vols[-1] = base_vol * vol_ratio
    return pd.DataFrame({
        "price":  prices,
        "close":  prices,
        "open":   prices * 0.99,
        "high":   prices * 1.01,
        "low":    prices * 0.99,
        "volume": vols,
    })


def _mock_ctx(gidx: float = 0.60) -> MagicMock:
    ctx = MagicMock()
    ctx.global_index = gidx
    return ctx


class TestRetailCapitulation(unittest.TestCase):
    """RETAIL_CAPITULATION_CONTRARIAN trigger tests."""

    def setUp(self):
        self.ai = EmotionalAI()
        self.ai._market_ctx = None
        self.data = _make_data(vol_ratio=1.5)
        self.ctx  = _mock_ctx(gidx=0.60)

    def _patch_all(self, kospi_ret: float = -2.5, retail_net: float = -5e8,
                   vol_ratio: float = 1.5, gidx: float = 0.60):
        ks11 = pd.DataFrame({"close": [10000.0, 9800.0 * (1 + kospi_ret / 100), 9800.0]})
        flow = {"005930": {"retail_net": retail_net, "inst_net": 1e8}}
        bd = datetime.date(2026, 3, 5)
        return bd, ks11, flow

    @patch("src.data.snapshot_store.load_ohlcv")
    @patch("src.data.snapshot_store.load_investor_flow")
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_fires_when_all_conditions_met(self, mock_flow, mock_ohlcv):
        ks11 = pd.DataFrame({"close": [10200.0, 9800.0, 9600.0]})
        mock_ohlcv.return_value = ks11
        mock_flow.return_value = {"005930": {"retail_net": -5e8}}
        result = self.ai._check_retail_capitulation(
            "005930", self.data, self.ctx, gidx=0.60, vol_ratio=1.5
        )
        self.assertIsNotNone(result)
        score, reason, conf = result
        self.assertEqual(score, 72.0)
        self.assertIn("RETAIL_CAPITULATION_CONTRARIAN", reason)
        self.assertAlmostEqual(conf, 0.75)

    @patch("src.data.snapshot_store.load_ohlcv")
    @patch("src.data.snapshot_store.load_investor_flow")
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_kospi_not_down_enough(self, mock_flow, mock_ohlcv):
        ks11 = pd.DataFrame({"close": [10200.0, 10100.0, 10000.0]})  # only -1% drop
        mock_ohlcv.return_value = ks11
        mock_flow.return_value = {"005930": {"retail_net": -5e8}}
        result = self.ai._check_retail_capitulation(
            "005930", self.data, self.ctx, gidx=0.60, vol_ratio=1.5
        )
        self.assertIsNone(result)

    @patch("src.data.snapshot_store.load_ohlcv")
    @patch("src.data.snapshot_store.load_investor_flow")
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_gidx_too_low(self, mock_flow, mock_ohlcv):
        ks11 = pd.DataFrame({"close": [10200.0, 9800.0, 9600.0]})
        mock_ohlcv.return_value = ks11
        mock_flow.return_value = {"005930": {"retail_net": -5e8}}
        result = self.ai._check_retail_capitulation(
            "005930", self.data, self.ctx, gidx=0.40, vol_ratio=1.5
        )
        self.assertIsNone(result)

    @patch("src.data.snapshot_store.load_ohlcv")
    @patch("src.data.snapshot_store.load_investor_flow")
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_retail_is_buying(self, mock_flow, mock_ohlcv):
        ks11 = pd.DataFrame({"close": [10200.0, 9800.0, 9600.0]})
        mock_ohlcv.return_value = ks11
        mock_flow.return_value = {"005930": {"retail_net": 5e8}}  # positive = buying
        result = self.ai._check_retail_capitulation(
            "005930", self.data, self.ctx, gidx=0.60, vol_ratio=1.5
        )
        self.assertIsNone(result)

    @patch("src.data.snapshot_store.load_ohlcv")
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_vol_too_low(self, mock_ohlcv):
        ks11 = pd.DataFrame({"close": [10200.0, 9800.0, 9600.0]})
        mock_ohlcv.return_value = ks11
        result = self.ai._check_retail_capitulation(
            "005930", self.data, self.ctx, gidx=0.60, vol_ratio=1.0
        )
        self.assertIsNone(result)

    @patch("src.config.settings.BACKTEST_DATE", None)
    def test_blocked_when_not_backtest(self):
        result = self.ai._check_retail_capitulation(
            "005930", self.data, self.ctx, gidx=0.60, vol_ratio=1.5
        )
        self.assertIsNone(result)


class TestNewsShock(unittest.TestCase):
    """PREMARKET_NEWS_SHOCK trigger tests."""

    def setUp(self):
        self.ai = EmotionalAI()

    @patch("src.data.naver_crawler.get_news_catalyst_for_ticker", return_value=True)
    def test_fires_when_hype_high_and_catalyst(self, _mock_cat):
        result = self.ai._check_news_shock("005930", news_hype=0.85, gidx=0.60)
        self.assertIsNotNone(result)
        score, reason, conf = result
        self.assertEqual(score, 72.0)
        self.assertIn("PREMARKET_NEWS_SHOCK", reason)
        self.assertAlmostEqual(conf, 0.70)

    @patch("src.data.naver_crawler.get_news_catalyst_for_ticker", return_value=True)
    def test_blocked_when_hype_not_high_enough(self, _mock_cat):
        result = self.ai._check_news_shock("005930", news_hype=0.75, gidx=0.60)
        self.assertIsNone(result)

    @patch("src.data.naver_crawler.get_news_catalyst_for_ticker", return_value=False)
    def test_blocked_when_no_catalyst(self, _mock_cat):
        result = self.ai._check_news_shock("005930", news_hype=0.90, gidx=0.60)
        self.assertIsNone(result)


class TestShortSqueeze(unittest.TestCase):
    """SHORT_SQUEEZE_SETUP trigger tests."""

    def setUp(self):
        self.ai = EmotionalAI()

    def _make_breakout_data(self, n: int = 30, breakout: bool = True) -> pd.DataFrame:
        """Last close > 5-day high (breakout) or not."""
        base = 10000.0
        prices = np.linspace(base * 0.95, base, n)
        if breakout:
            prices[-2] = prices[-7:-2].max() + 100  # T-1 closes above 5d high
        else:
            prices[-2] = prices[-7:-2].max() - 100  # T-1 closes below 5d high
        vols = np.full(n, 1_000_000.0)
        vols[-1] = 2_100_000  # vol_ratio > 2.0
        return pd.DataFrame({
            "price": prices, "close": prices, "volume": vols,
            "open": prices * 0.99, "high": prices * 1.01, "low": prices * 0.99,
        })

    @patch("src.data.shorting_loader.get_shorting_ratio", return_value=6.0)
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_fires_when_all_conditions_met(self, mock_sr):
        data = self._make_breakout_data(breakout=True)
        result = self.ai._check_short_squeeze("005930", data, gidx=0.60, vol_ratio=2.5)
        self.assertIsNotNone(result)
        score, reason, conf = result
        self.assertEqual(score, 70.0)
        self.assertIn("SHORT_SQUEEZE_SETUP", reason)
        self.assertAlmostEqual(conf, 0.68)

    @patch("src.data.shorting_loader.get_shorting_ratio", return_value=6.0)
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_gidx_too_low(self, mock_sr):
        data = self._make_breakout_data(breakout=True)
        result = self.ai._check_short_squeeze("005930", data, gidx=0.20, vol_ratio=2.5)
        self.assertIsNone(result)

    @patch("src.data.shorting_loader.get_shorting_ratio", return_value=3.0)  # < 5%
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_shorting_ratio_low(self, mock_sr):
        data = self._make_breakout_data(breakout=True)
        result = self.ai._check_short_squeeze("005930", data, gidx=0.60, vol_ratio=2.5)
        self.assertIsNone(result)

    @patch("src.data.shorting_loader.get_shorting_ratio", return_value=6.0)
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_no_breakout(self, mock_sr):
        data = self._make_breakout_data(breakout=False)
        result = self.ai._check_short_squeeze("005930", data, gidx=0.60, vol_ratio=2.5)
        self.assertIsNone(result)

    @patch("src.data.shorting_loader.get_shorting_ratio", return_value=6.0)
    @patch("src.config.settings.BACKTEST_DATE", datetime.date(2026, 3, 5))
    def test_blocked_when_vol_too_low(self, mock_sr):
        data = self._make_breakout_data(breakout=True)
        result = self.ai._check_short_squeeze("005930", data, gidx=0.60, vol_ratio=1.5)
        self.assertIsNone(result)

    @patch("src.config.settings.BACKTEST_DATE", None)
    def test_blocked_when_not_backtest(self):
        data = self._make_breakout_data(breakout=True)
        result = self.ai._check_short_squeeze("005930", data, gidx=0.60, vol_ratio=2.5)
        self.assertIsNone(result)


class TestEmotionalOverridePriority(unittest.TestCase):
    """_check_overrides priority order and toggle flag tests."""

    def setUp(self):
        self.ai  = EmotionalAI()
        self.ai._market_ctx = None
        self.data = _make_data()
        self.ctx  = _mock_ctx()

    @patch("src.strategies.emotional.EmotionalAI._check_retail_capitulation",
           return_value=(72.0, "RETAIL_CAP", 0.75))
    @patch("src.strategies.emotional.EmotionalAI._check_news_shock",
           return_value=(72.0, "NEWS_SHOCK", 0.70))
    def test_retail_cap_wins_priority(self, mock_news, mock_retail):
        result = self.ai._check_overrides(
            "005930", self.data, self.ctx,
            us_sentiment=0.60, news_hype=0.85, local_s=0.50,
            vol_ratio=1.5, gidx=0.60
        )
        self.assertIsNotNone(result)
        self.assertIn("RETAIL_CAP", result[1])

    @patch("src.strategies.emotional.EmotionalAI._check_retail_capitulation",
           return_value=None)
    @patch("src.strategies.emotional.EmotionalAI._check_news_shock",
           return_value=(72.0, "NEWS_SHOCK", 0.70))
    def test_news_shock_fires_when_retail_cap_misses(self, mock_news, mock_retail):
        result = self.ai._check_overrides(
            "005930", self.data, self.ctx,
            us_sentiment=0.60, news_hype=0.85, local_s=0.50,
            vol_ratio=1.5, gidx=0.60
        )
        self.assertIsNotNone(result)
        self.assertIn("NEWS_SHOCK", result[1])

    @patch("src.strategies.emotional.EmotionalAI._check_retail_capitulation",
           return_value=(72.0, "RETAIL_CAP", 0.75))
    def test_retail_cap_skipped_when_toggle_off(self, mock_retail):
        import src.config.settings as _s
        original = _s.EMOTIONAL_RETAIL_CAPITULATION_ENABLED
        try:
            _s.EMOTIONAL_RETAIL_CAPITULATION_ENABLED = False
            result = self.ai._check_overrides(
                "005930", self.data, self.ctx,
                us_sentiment=0.60, news_hype=0.85, local_s=0.50,
                vol_ratio=1.5, gidx=0.60
            )
        finally:
            _s.EMOTIONAL_RETAIL_CAPITULATION_ENABLED = original
        mock_retail.assert_not_called()

    @patch("src.strategies.emotional.EmotionalAI._check_retail_capitulation",
           return_value=None)
    @patch("src.strategies.emotional.EmotionalAI._check_news_shock",
           return_value=None)
    @patch("src.strategies.emotional.EmotionalAI._check_short_squeeze",
           return_value=None)
    def test_returns_none_when_all_miss(self, _m1, _m2, _m3):
        result = self.ai._check_overrides(
            "005930", self.data, self.ctx,
            us_sentiment=0.60, news_hype=0.85, local_s=0.50,
            vol_ratio=1.5, gidx=0.60
        )
        self.assertIsNone(result)

    def test_exception_in_sub_check_is_swallowed(self):
        with patch("src.strategies.emotional.EmotionalAI._check_retail_capitulation",
                   side_effect=RuntimeError("boom")):
            result = self.ai._check_overrides(
                "005930", self.data, self.ctx,
                us_sentiment=0.60, news_hype=0.85, local_s=0.50,
                vol_ratio=1.5, gidx=0.60
            )
        self.assertTrue(result is None or isinstance(result, tuple))


if __name__ == "__main__":
    unittest.main()
