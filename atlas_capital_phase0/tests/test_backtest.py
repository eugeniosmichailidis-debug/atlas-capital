import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research.backtest import BacktestEngine


class TestBacktestEngine(unittest.TestCase):
    def setUp(self):
        self.engine = BacktestEngine(fee_bps=5.0, slippage_bps=5.0)  # 0.1% round-trip cost

    def test_no_trades_returns_zeroed_result(self):
        result = self.engine.run([], closes=[100.0] * 20, start_index=0, end_index=20)
        self.assertEqual(result.n_trades, 0)
        self.assertEqual(result.total_return, 0.0)

    def test_profitable_long_trade_net_of_costs(self):
        # entry 100 -> exit 110 = +10% raw, minus ~0.2% round-trip cost.
        trades = [{"entry_index": 5, "exit_index": 8, "direction": "long",
                   "entry_price": 100.0, "exit_price": 110.0, "z_at_entry": -2.5}]
        closes = [100.0] * 20
        result = self.engine.run(trades, closes, start_index=0, end_index=20)
        self.assertEqual(result.n_trades, 1)
        expected_cost = (5.0 + 5.0) / 10_000 * 2
        self.assertAlmostEqual(result.trade_returns[0], 0.10 - expected_cost, places=6)

    def test_short_trade_profits_when_price_falls(self):
        trades = [{"entry_index": 5, "exit_index": 8, "direction": "short",
                   "entry_price": 100.0, "exit_price": 90.0, "z_at_entry": 2.5}]
        closes = [100.0] * 20
        result = self.engine.run(trades, closes, start_index=0, end_index=20)
        self.assertGreater(result.trade_returns[0], 0)  # short profits when price drops

    def test_segment_filtering_by_entry_index(self):
        trades = [
            {"entry_index": 2, "exit_index": 4, "direction": "long", "entry_price": 100.0, "exit_price": 101.0, "z_at_entry": -2},
            {"entry_index": 12, "exit_index": 14, "direction": "long", "entry_price": 100.0, "exit_price": 101.0, "z_at_entry": -2},
        ]
        closes = [100.0] * 20
        in_sample = self.engine.run(trades, closes, start_index=0, end_index=10)
        out_sample = self.engine.run(trades, closes, start_index=10, end_index=20)
        self.assertEqual(in_sample.n_trades, 1)
        self.assertEqual(out_sample.n_trades, 1)

    def test_benchmark_is_buy_and_hold_over_segment(self):
        closes = [100.0, 110.0, 121.0]
        result = self.engine.run([], closes, start_index=0, end_index=2)
        self.assertAlmostEqual(result.benchmark_return, 0.10, places=6)

    def test_max_drawdown_is_non_positive(self):
        trades = [
            {"entry_index": 1, "exit_index": 2, "direction": "long", "entry_price": 100, "exit_price": 105, "z_at_entry": -2},
            {"entry_index": 3, "exit_index": 4, "direction": "long", "entry_price": 100, "exit_price": 90, "z_at_entry": -2},
        ]
        closes = [100.0] * 10
        result = self.engine.run(trades, closes, start_index=0, end_index=10)
        self.assertLessEqual(result.max_drawdown, 0.0)


if __name__ == "__main__":
    unittest.main()
