import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research.validation import StatisticalValidator


class TestBootstrapPValue(unittest.TestCase):
    def test_all_positive_returns_low_p_value(self):
        returns = [0.01] * 30
        p = StatisticalValidator.bootstrap_p_value(returns, n_bootstrap=500, seed=1)
        self.assertLess(p, 0.05)

    def test_all_negative_returns_high_p_value(self):
        returns = [-0.01] * 30
        p = StatisticalValidator.bootstrap_p_value(returns, n_bootstrap=500, seed=1)
        self.assertGreater(p, 0.95)

    def test_empty_returns_p_value_is_one(self):
        p = StatisticalValidator.bootstrap_p_value([], n_bootstrap=500, seed=1)
        self.assertEqual(p, 1.0)

    def test_deterministic_given_seed(self):
        returns = [0.01, -0.02, 0.015, -0.01, 0.03, -0.005, 0.02, -0.015, 0.01, 0.005]
        p1 = StatisticalValidator.bootstrap_p_value(returns, n_bootstrap=500, seed=42)
        p2 = StatisticalValidator.bootstrap_p_value(returns, n_bootstrap=500, seed=42)
        self.assertEqual(p1, p2)


class TestStatisticalValidatorEnd2End(unittest.TestCase):
    def _make_trades(self, entry_indices, ret):
        """Synthetic trades with a fixed per-trade return `ret`."""
        trades = []
        for i in entry_indices:
            trades.append({
                "entry_index": i, "exit_index": i + 2, "direction": "long",
                "entry_price": 100.0, "exit_price": 100.0 * (1 + ret), "z_at_entry": -2.0,
            })
        return trades

    def test_insufficient_data_when_too_few_oos_trades(self):
        validator = StatisticalValidator(min_oos_trades=10, n_bootstrap=200)
        closes = [100.0] * 100
        # Only 2 trades total, all in-sample-ish -- nowhere near enough OOS trades.
        trades_by_params = {
            (("lookback", 10),): self._make_trades([5, 8], 0.01),
        }
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)
        self.assertEqual(result.verdict, "INSUFFICIENT_DATA")

    def test_pass_when_oos_trades_are_consistently_profitable(self):
        validator = StatisticalValidator(min_oos_trades=10, n_bootstrap=500, alpha=0.05)
        closes = [100.0] * 200
        is_entries = [15, 20, 25, 30, 35]  # a few in-sample trades so selection has something to score
        oos_entries = list(range(60, 200, 5))  # plenty of out-of-sample trades
        trades_by_params = {
            (("lookback", 10),): self._make_trades(is_entries + oos_entries, 0.02),  # consistently +2% net
        }
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)
        self.assertEqual(result.verdict, "PASS")
        self.assertIsNotNone(result.p_value)
        self.assertLess(result.p_value, result.alpha_corrected)

    def test_fail_when_oos_trades_are_consistently_losing(self):
        validator = StatisticalValidator(min_oos_trades=10, n_bootstrap=500, alpha=0.05)
        closes = [100.0] * 200
        is_entries = [15, 20, 25, 30, 35]
        oos_entries = list(range(60, 200, 5))
        trades_by_params = {
            (("lookback", 10),): self._make_trades(is_entries + oos_entries, -0.02),
        }
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)
        self.assertEqual(result.verdict, "FAIL")

    def test_more_variants_tested_tightens_corrected_alpha(self):
        validator = StatisticalValidator(min_oos_trades=2, n_bootstrap=200, alpha=0.05)
        closes = [100.0] * 200
        entries = list(range(60, 200, 5))
        trades_by_params = {
            (("v", 1),): self._make_trades(entries, 0.01),
            (("v", 2),): self._make_trades(entries, 0.001),
            (("v", 3),): self._make_trades(entries, -0.001),
            (("v", 4),): self._make_trades(entries, -0.01),
        }
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)
        self.assertAlmostEqual(result.alpha_corrected, 0.05 / 4, places=6)

    def test_selection_uses_only_in_sample_data(self):
        # Two variants: one looks great in-sample but terrible out-of-sample,
        # the other is mediocre in-sample but great out-of-sample. The
        # selector must pick based on in-sample only, so it should pick the
        # first one even though that leads to a worse OOS outcome -- proving
        # OOS data was not peeked at during selection.
        validator = StatisticalValidator(min_oos_trades=2, n_bootstrap=200, alpha=0.05)
        closes = [100.0] * 200
        is_entries = [15, 20, 25, 30, 35]
        oos_entries = [60, 70, 80, 90, 100]

        trades_great_is_bad_oos = self._make_trades(is_entries, 0.05) + self._make_trades(oos_entries, -0.05)
        trades_ok_is_great_oos = self._make_trades(is_entries, 0.001) + self._make_trades(oos_entries, 0.05)

        trades_by_params = {
            (("variant", "A"),): trades_great_is_bad_oos,
            (("variant", "B"),): trades_ok_is_great_oos,
        }
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)
        self.assertEqual(dict(result.selected_params), {"variant": "A"})
        # Because it selected A (bad OOS), the OOS result should be losing.
        self.assertLess(result.out_of_sample_result.mean_trade_return, 0)

    def test_family_size_tightens_corrected_alpha_across_symbols(self):
        # Testing the same hypothesis on 3 "symbols" (family_size=3) in one
        # session must divide alpha by (variants x symbols), not just
        # variants -- otherwise multi-symbol runs quietly get an easier bar.
        validator = StatisticalValidator(min_oos_trades=2, n_bootstrap=200, alpha=0.05)
        closes = [100.0] * 200
        entries = list(range(60, 200, 5))
        trades_by_params = {
            (("v", 1),): self._make_trades(entries, 0.01),
            (("v", 2),): self._make_trades(entries, 0.001),
        }
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10, family_size=3)
        self.assertAlmostEqual(result.alpha_corrected, 0.05 / (2 * 3), places=6)

    def test_family_size_default_is_one(self):
        validator = StatisticalValidator(min_oos_trades=2, n_bootstrap=200, alpha=0.05)
        closes = [100.0] * 200
        entries = list(range(60, 200, 5))
        trades_by_params = {(("v", 1),): self._make_trades(entries, 0.01)}
        result = validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)
        self.assertAlmostEqual(result.alpha_corrected, 0.05 / 1, places=6)

    def test_family_size_zero_or_negative_rejected(self):
        validator = StatisticalValidator(min_oos_trades=2, n_bootstrap=200, alpha=0.05)
        closes = [100.0] * 200
        trades_by_params = {(("v", 1),): self._make_trades([60, 70], 0.01)}
        with self.assertRaises(ValueError):
            validator.validate(trades_by_params, closes, split_index=50, lookback_start=10, family_size=0)


if __name__ == "__main__":
    unittest.main()
