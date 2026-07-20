import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research.features import compute_zscore_signal, compute_momentum_signal


class TestComputeZscoreSignal(unittest.TestCase):
    def test_flat_series_produces_no_trades(self):
        closes = [100.0] * 50
        trades = compute_zscore_signal(closes, lookback=10, entry_threshold=2.0, hold_bars=3)
        self.assertEqual(trades, [])

    def test_spike_triggers_a_short_trade(self):
        # Flat, then one huge upward spike -- should trigger a "short"
        # (betting the spike reverts), since z will be positive once the
        # spike enters the rolling window. Threshold kept modest (1.0)
        # because the spike's influence on the window's own stdev dilutes
        # the z-score quickly -- this is a deliberate property of a
        # population-stdev z-score, not a bug (see also test_backtest.py).
        closes = [100.0] * 15 + [200.0] + [150.0] * 20
        trades = compute_zscore_signal(closes, lookback=10, entry_threshold=1.0, hold_bars=3)
        self.assertGreaterEqual(len(trades), 1)
        self.assertEqual(trades[0]["direction"], "short")

    def test_no_overlapping_trades(self):
        closes = [100.0 + (5 if i % 20 == 0 else 0) for i in range(200)]
        trades = compute_zscore_signal(closes, lookback=10, entry_threshold=1.0, hold_bars=3)
        for a, b in zip(trades, trades[1:]):
            self.assertGreater(b["entry_index"], a["exit_index"])

    def test_no_lookahead_low_lookback_window_only_uses_prior_bars(self):
        # If we change a bar AFTER the entry point, the signal at the
        # entry point itself must not change (no lookahead).
        base = [100.0] * 15 + [200.0] + [150.0] * 20
        trades_a = compute_zscore_signal(base, lookback=10, entry_threshold=1.0, hold_bars=3)
        modified = list(base)
        modified[-1] = 9999.0  # change something far in the future
        trades_b = compute_zscore_signal(modified, lookback=10, entry_threshold=1.0, hold_bars=3)
        self.assertEqual(trades_a[0]["entry_index"], trades_b[0]["entry_index"])
        self.assertEqual(trades_a[0]["z_at_entry"], trades_b[0]["z_at_entry"])

    def test_invalid_params_raise(self):
        with self.assertRaises(ValueError):
            compute_zscore_signal([1, 2, 3], lookback=1, entry_threshold=2.0, hold_bars=3)
        with self.assertRaises(ValueError):
            compute_zscore_signal([1, 2, 3], lookback=2, entry_threshold=2.0, hold_bars=0)


class TestComputeMomentumSignal(unittest.TestCase):
    def test_flat_series_produces_no_trades(self):
        closes = [100.0] * 50
        trades = compute_momentum_signal(closes, lookback=10, entry_threshold=2.0, hold_bars=3)
        self.assertEqual(trades, [])

    def test_spike_triggers_a_long_trade(self):
        # Same spike as the mean-reversion test, but momentum must bet
        # the OPPOSITE direction: "long" (continuation), not "short".
        closes = [100.0] * 15 + [200.0] + [150.0] * 20
        trades = compute_momentum_signal(closes, lookback=10, entry_threshold=1.0, hold_bars=3)
        self.assertGreaterEqual(len(trades), 1)
        self.assertEqual(trades[0]["direction"], "long")

    def test_opposite_direction_from_mean_reversion_on_same_data(self):
        closes = [100.0] * 15 + [200.0] + [150.0] * 20
        mr_trades = compute_zscore_signal(closes, lookback=10, entry_threshold=1.0, hold_bars=3)
        mom_trades = compute_momentum_signal(closes, lookback=10, entry_threshold=1.0, hold_bars=3)
        self.assertEqual(mr_trades[0]["entry_index"], mom_trades[0]["entry_index"])
        self.assertNotEqual(mr_trades[0]["direction"], mom_trades[0]["direction"])

    def test_no_overlapping_trades(self):
        closes = [100.0 + (5 if i % 20 == 0 else 0) for i in range(200)]
        trades = compute_momentum_signal(closes, lookback=10, entry_threshold=1.0, hold_bars=3)
        for a, b in zip(trades, trades[1:]):
            self.assertGreater(b["entry_index"], a["exit_index"])

    def test_no_lookahead(self):
        base = [100.0] * 15 + [200.0] + [150.0] * 20
        trades_a = compute_momentum_signal(base, lookback=10, entry_threshold=1.0, hold_bars=3)
        modified = list(base)
        modified[-1] = 9999.0
        trades_b = compute_momentum_signal(modified, lookback=10, entry_threshold=1.0, hold_bars=3)
        self.assertEqual(trades_a[0]["entry_index"], trades_b[0]["entry_index"])
        self.assertEqual(trades_a[0]["z_at_entry"], trades_b[0]["z_at_entry"])

    def test_invalid_params_raise(self):
        with self.assertRaises(ValueError):
            compute_momentum_signal([1, 2, 3], lookback=1, entry_threshold=2.0, hold_bars=3)
        with self.assertRaises(ValueError):
            compute_momentum_signal([1, 2, 3], lookback=2, entry_threshold=2.0, hold_bars=0)


if __name__ == "__main__":
    unittest.main()
