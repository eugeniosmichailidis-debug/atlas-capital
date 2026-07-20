import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_engineering.ingestion import BybitKlineIngestor, RawIngestionResult, IngestionError

FIXTURE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "sample_klines.json")


class TestNormalize(unittest.TestCase):
    def setUp(self):
        with open(FIXTURE_PATH, "r", encoding="utf-8") as f:
            self.payload = json.load(f)

    def _raw(self):
        return RawIngestionResult(
            symbol="BTCUSDT",
            category="linear",
            interval="60",
            raw_payload=self.payload,
            fetched_at="2026-07-11T00:00:00+00:00",
            source="bybit-offline-sample",
        )

    def test_normalize_produces_expected_row_count(self):
        records = BybitKlineIngestor.normalize(self._raw())
        expected = len(self.payload["result"]["list"])
        self.assertEqual(len(records), expected)

    def test_normalize_sorts_ascending_by_time(self):
        records = BybitKlineIngestor.normalize(self._raw())
        timestamps = [r["timestamp"] for r in records]
        self.assertEqual(timestamps, sorted(timestamps))

    def test_normalize_produces_canonical_fields(self):
        records = BybitKlineIngestor.normalize(self._raw())
        expected_fields = {"timestamp", "open", "high", "low", "close", "volume", "symbol", "interval", "source"}
        self.assertTrue(expected_fields.issubset(records[0].keys()))

    def test_normalize_raises_on_malformed_row(self):
        bad = self._raw()
        bad.raw_payload["result"]["list"] = [["only_one_field"]]
        with self.assertRaises(IngestionError):
            BybitKlineIngestor.normalize(bad)


if __name__ == "__main__":
    unittest.main()
