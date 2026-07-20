import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.summarize_dossiers import load_dossiers, format_row, write_pass_alert


def make_dossier(generated_at, symbol="BTCUSDT", verdict="FAIL", n_trades=5, p_value=0.5, path="dummy.json"):
    return {
        "generated_at": generated_at,
        "symbol": symbol,
        "hypothesis": {"name": "short_term_mean_reversion"},
        "verdict": verdict,
        "out_of_sample": {"n_trades": n_trades},
        "statistics": {"p_value": p_value},
        "_path": path,
    }


class TestLoadDossiers(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _write(self, name, dossier):
        with open(os.path.join(self.tmp_dir, name), "w", encoding="utf-8") as f:
            json.dump(dossier, f)

    def test_loads_all_json_files(self):
        self._write("a.json", make_dossier("2026-07-10T00:00:00+00:00"))
        self._write("b.json", make_dossier("2026-07-11T00:00:00+00:00"))
        records = load_dossiers(self.tmp_dir)
        self.assertEqual(len(records), 2)

    def test_sorted_chronologically_regardless_of_filename(self):
        self._write("z_first.json", make_dossier("2026-07-11T00:00:00+00:00"))
        self._write("a_second.json", make_dossier("2026-07-10T00:00:00+00:00"))
        records = load_dossiers(self.tmp_dir)
        self.assertEqual(records[0]["generated_at"], "2026-07-10T00:00:00+00:00")
        self.assertEqual(records[1]["generated_at"], "2026-07-11T00:00:00+00:00")

    def test_empty_directory_returns_empty_list(self):
        records = load_dossiers(self.tmp_dir)
        self.assertEqual(records, [])

    def test_format_row_includes_verdict_and_symbol(self):
        d = make_dossier("2026-07-11T00:00:00+00:00", symbol="ETHUSDT", verdict="PASS")
        row = format_row(d)
        self.assertIn("ETHUSDT", row)
        self.assertIn("PASS", row)


class TestPassAlert(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.alert_path = os.path.join(self.tmp_dir, "ALERT_PASS_FOUND.txt")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_writes_alert_file_when_pass_found(self):
        passing = [make_dossier("2026-07-11T00:00:00+00:00", verdict="PASS", path="/x/dossier.json")]
        write_pass_alert(self.alert_path, passing)
        self.assertTrue(os.path.exists(self.alert_path))
        with open(self.alert_path) as f:
            content = f.read()
        self.assertIn("PASS VERDICT FOUND", content)
        self.assertIn("/x/dossier.json", content)

    def test_no_alert_file_when_no_pass(self):
        write_pass_alert(self.alert_path, [])
        self.assertFalse(os.path.exists(self.alert_path))

    def test_stale_alert_removed_when_no_longer_passing(self):
        # Simulate: yesterday had a PASS, today doesn't (e.g. more data
        # came in and the verdict changed) -- the marker must not lie.
        with open(self.alert_path, "w") as f:
            f.write("stale alert from a previous run")
        write_pass_alert(self.alert_path, [])
        self.assertFalse(os.path.exists(self.alert_path))

    def test_alert_overwritten_not_appended(self):
        passing1 = [make_dossier("2026-07-10T00:00:00+00:00", verdict="PASS", path="/first.json")]
        write_pass_alert(self.alert_path, passing1)
        passing2 = [make_dossier("2026-07-11T00:00:00+00:00", verdict="PASS", path="/second.json")]
        write_pass_alert(self.alert_path, passing2)
        with open(self.alert_path) as f:
            content = f.read()
        self.assertNotIn("/first.json", content)
        self.assertIn("/second.json", content)


if __name__ == "__main__":
    unittest.main()
