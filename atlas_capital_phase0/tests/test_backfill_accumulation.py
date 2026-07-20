import csv
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.backfill_history import load_latest_silver_records


def _write_silver_csv(path, records):
    fieldnames = ["timestamp", "open", "high", "low", "close", "volume", "symbol", "interval", "source"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)


def _make_records(symbol, start_ts, n):
    records = []
    ts = start_ts
    for i in range(n):
        records.append({
            "timestamp": ts, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
            "volume": 10.0, "symbol": symbol, "interval": "60", "source": "test",
        })
        ts += 3_600_000
    return records


class TestLoadLatestSilverRecords(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_no_prior_data_returns_empty(self):
        path, records = load_latest_silver_records("BTCUSDT", silver_dir=self.tmp_dir)
        self.assertIsNone(path)
        self.assertEqual(records, [])

    def test_loads_existing_records_with_correct_types(self):
        csv_path = os.path.join(self.tmp_dir, "BTCUSDT_60_1_2_abcd.csv")
        _write_silver_csv(csv_path, _make_records("BTCUSDT", 1_700_000_000_000, 5))
        path, records = load_latest_silver_records("BTCUSDT", silver_dir=self.tmp_dir)
        self.assertEqual(path, csv_path)
        self.assertEqual(len(records), 5)
        self.assertIsInstance(records[0]["timestamp"], int)
        self.assertIsInstance(records[0]["close"], float)

    def test_only_matches_requested_symbol(self):
        _write_silver_csv(os.path.join(self.tmp_dir, "ETHUSDT_60_1_2_x.csv"), _make_records("ETHUSDT", 1_700_000_000_000, 3))
        path, records = load_latest_silver_records("BTCUSDT", silver_dir=self.tmp_dir)
        self.assertIsNone(path)
        self.assertEqual(records, [])

    def test_picks_most_recently_written_file(self):
        older = os.path.join(self.tmp_dir, "BTCUSDT_60_1_2_older.csv")
        newer = os.path.join(self.tmp_dir, "BTCUSDT_60_3_4_newer.csv")
        _write_silver_csv(older, _make_records("BTCUSDT", 1_700_000_000_000, 3))
        time.sleep(0.02)
        _write_silver_csv(newer, _make_records("BTCUSDT", 1_800_000_000_000, 7))
        path, records = load_latest_silver_records("BTCUSDT", silver_dir=self.tmp_dir)
        self.assertEqual(path, newer)
        self.assertEqual(len(records), 7)


if __name__ == "__main__":
    unittest.main()
