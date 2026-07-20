import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_engineering.quality import DataQualityChecker


def make_records(n=10, start_ts=1_700_000_000_000, interval_ms=3_600_000, price=100.0):
    records = []
    ts = start_ts
    p = price
    for i in range(n):
        records.append(
            {
                "timestamp": ts,
                "open": p,
                "high": p * 1.01,
                "low": p * 0.99,
                "close": p * 1.001,
                "volume": 10.0,
                "symbol": "BTCUSDT",
            }
        )
        ts += interval_ms
        p *= 1.001
    return records


class TestDataQualityChecker(unittest.TestCase):
    def setUp(self):
        self.checker = DataQualityChecker()

    def test_clean_data_passes(self):
        records = make_records()
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertTrue(report.passed, msg=report.issues)
        self.assertEqual(report.checked_records, len(records))

    def test_missing_field_fails_schema_check(self):
        records = make_records()
        del records[3]["close"]
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertFalse(report.passed)
        self.assertTrue(any("missing required field" in i for i in report.issues))

    def test_gap_in_series_is_detected(self):
        records = make_records()
        # Blow a hole in the middle of the series.
        records[5]["timestamp"] += 10 * 3_600_000
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertFalse(report.passed)
        self.assertTrue(any("gap of" in i for i in report.issues))

    def test_extreme_outlier_is_detected(self):
        records = make_records(n=20)
        records[10]["close"] = records[10]["close"] * 1000  # absurd spike
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertFalse(report.passed)
        self.assertTrue(any("possible bad print" in i for i in report.issues))

    def test_non_positive_price_is_detected(self):
        records = make_records()
        records[2]["close"] = 0
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertFalse(report.passed)
        self.assertTrue(any("non-positive" in i for i in report.issues))

    def test_out_of_order_records_detected(self):
        records = make_records()
        records[3], records[4] = records[4], records[3]
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertFalse(report.passed)

    def test_gradual_trend_across_long_batch_is_not_flagged(self):
        # A long, steadily rising series (like a multi-day historical
        # backfill of a real bull move) should NOT be flagged as a wall
        # of outliers just because the start/end are far from the
        # *global* median -- the local-neighborhood check should track
        # the trend instead. Regression test for the false-positive
        # seen on a live 1000-bar backfill.
        records = make_records(n=1000, price=70000.0)
        for i, r in enumerate(records):
            drift = 1.0 + (i * 0.0005)  # smooth ~40% drift over 1000 bars
            r["close"] = r["close"] * drift
            r["open"] = r["open"] * drift
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertTrue(report.passed, msg=report.issues)

    def test_local_spike_within_a_trend_is_still_caught(self):
        # Even inside a long trending series, a single bar that jumps
        # far from its immediate neighbors should still be flagged.
        records = make_records(n=1000, price=70000.0)
        for i, r in enumerate(records):
            drift = 1.0 + (i * 0.0005)
            r["close"] = r["close"] * drift
            r["open"] = r["open"] * drift
        records[500]["close"] = records[500]["close"] * 5  # local spike
        report = self.checker.run(records, expected_interval_seconds=3600)
        self.assertFalse(report.passed)
        self.assertTrue(any("record[500]" in i for i in report.issues))


if __name__ == "__main__":
    unittest.main()
