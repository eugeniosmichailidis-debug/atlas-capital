import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research.dossier import DossierBuilder
from research.hypothesis import MEAN_REVERSION_HYPOTHESIS
from research.validation import StatisticalValidator


class TestDossierBuilder(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _make_validation_result(self):
        validator = StatisticalValidator(min_oos_trades=2, n_bootstrap=100, alpha=0.05)
        closes = [100.0] * 200
        entries = list(range(60, 200, 5))
        trades = [
            {"entry_index": i, "exit_index": i + 2, "direction": "long",
             "entry_price": 100.0, "exit_price": 102.0, "z_at_entry": -2.0}
            for i in entries
        ]
        trades_by_params = {(("lookback", 10),): trades}
        return validator.validate(trades_by_params, closes, split_index=50, lookback_start=10)

    def test_build_writes_json_and_markdown(self):
        builder = DossierBuilder(self.tmp_dir)
        result = self._make_validation_result()
        record = builder.build(
            hypothesis=MEAN_REVERSION_HYPOTHESIS,
            symbol="BTCUSDT",
            params_swept=[{"lookback": 10}],
            validation_result=result,
            source_silver_path="dummy.csv",
        )
        self.assertTrue(os.path.exists(record["_json_path"]))
        self.assertTrue(os.path.exists(record["_md_path"]))

        with open(record["_json_path"]) as f:
            loaded = json.load(f)
        self.assertEqual(loaded["symbol"], "BTCUSDT")
        self.assertEqual(loaded["hypothesis"]["name"], "short_term_mean_reversion")
        self.assertIn(loaded["verdict"], ("PASS", "FAIL", "INSUFFICIENT_DATA"))
        self.assertEqual(loaded["search_history"]["n_variants_tested"], 1)

    def test_dossier_id_is_stable_for_identical_inputs(self):
        builder = DossierBuilder(self.tmp_dir)
        result = self._make_validation_result()
        r1 = builder.build(MEAN_REVERSION_HYPOTHESIS, "BTCUSDT", [{"lookback": 10}], result, "dummy.csv")
        r2 = builder.build(MEAN_REVERSION_HYPOTHESIS, "BTCUSDT", [{"lookback": 10}], result, "dummy.csv")
        self.assertEqual(r1["dossier_id"], r2["dossier_id"])
        # And it should not have written a second copy.
        files = os.listdir(self.tmp_dir)
        json_files = [f for f in files if f.endswith(".json")]
        self.assertEqual(len(json_files), 1)


if __name__ == "__main__":
    unittest.main()
