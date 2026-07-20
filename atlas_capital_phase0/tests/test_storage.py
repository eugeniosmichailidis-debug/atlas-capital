import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_engineering.storage import VersionedStore, StorageError


def make_records(n=5):
    records = []
    ts = 1_700_000_000_000
    for i in range(n):
        records.append(
            {
                "timestamp": ts,
                "open": 100.0 + i,
                "high": 101.0 + i,
                "low": 99.0 + i,
                "close": 100.5 + i,
                "volume": 10.0,
                "symbol": "BTCUSDT",
            }
        )
        ts += 3_600_000
    return records


class TestVersionedStore(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.store = VersionedStore(
            bronze_dir=os.path.join(self.tmp_dir, "bronze"),
            silver_dir=os.path.join(self.tmp_dir, "silver"),
        )

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_write_bronze_creates_file(self):
        result = self.store.write_bronze(
            symbol="BTCUSDT", interval="60", raw_payload={"result": {"list": []}}, fetched_at="2026-07-11T00:00:00+00:00"
        )
        self.assertTrue(os.path.exists(result.path))

    def test_bronze_write_is_idempotent_for_identical_content(self):
        payload = {"result": {"list": [["1", "2", "3", "4", "5", "6", "7"]]}}
        r1 = self.store.write_bronze("BTCUSDT", "60", payload, "2026-07-11T00:00:00+00:00")
        r2 = self.store.write_bronze("BTCUSDT", "60", payload, "2026-07-11T00:00:00+00:00")
        self.assertEqual(r1.version_id, r2.version_id)
        # Only one file should exist for identical content.
        files = os.listdir(self.store.bronze_dir)
        self.assertEqual(len(files), 1)

    def test_write_silver_refuses_failed_quality(self):
        records = make_records()
        with self.assertRaises(StorageError):
            self.store.write_silver(
                symbol="BTCUSDT", interval="60", records=records,
                source_bronze_path="dummy.json", quality_passed=False,
            )
        # Nothing should have been written.
        self.assertEqual(os.listdir(self.store.silver_dir), [])

    def test_write_silver_writes_csv_and_manifest(self):
        records = make_records()
        result = self.store.write_silver(
            symbol="BTCUSDT", interval="60", records=records,
            source_bronze_path="dummy.json", quality_passed=True,
        )
        self.assertTrue(os.path.exists(result.path))
        manifest_path = result.path.replace(".csv", ".manifest.json")
        self.assertTrue(os.path.exists(manifest_path))
        with open(manifest_path) as f:
            manifest = json.load(f)
        self.assertEqual(manifest["row_count"], len(records))
        self.assertEqual(manifest["source_bronze_path"], "dummy.json")

    def test_write_silver_refuses_empty_records(self):
        with self.assertRaises(StorageError):
            self.store.write_silver(
                symbol="BTCUSDT", interval="60", records=[],
                source_bronze_path="dummy.json", quality_passed=True,
            )


if __name__ == "__main__":
    unittest.main()
