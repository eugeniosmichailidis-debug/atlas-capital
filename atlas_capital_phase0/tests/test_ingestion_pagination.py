import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_engineering.ingestion import BybitKlineIngestor


def _make_payload(rows):
    """rows: list of [timestamp_ms, o, h, l, c, vol, turnover] as ints/strs."""
    return {
        "retCode": 0, "retMsg": "OK",
        "result": {"symbol": "BTCUSDT", "category": "linear", "list": rows},
        "retExtInfo": {}, "time": 0,
    }


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class FakeSession:
    """Returns one canned payload per call, in order. Records the params
    each call was made with so pagination behavior (decreasing `end`) can
    be asserted on."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append(dict(params))
        if not self.payloads:
            return FakeResponse(_make_payload([]))
        return FakeResponse(_make_payload(self.payloads.pop(0)))


class TestMergeNormalized(unittest.TestCase):
    def test_dedup_and_sort(self):
        page_a = [{"timestamp": 100, "close": 1.0}, {"timestamp": 200, "close": 2.0}]
        page_b = [{"timestamp": 200, "close": 2.0}, {"timestamp": 300, "close": 3.0}]  # 200 overlaps
        merged = BybitKlineIngestor.merge_normalized([page_a, page_b])
        self.assertEqual([r["timestamp"] for r in merged], [100, 200, 300])

    def test_empty_input(self):
        self.assertEqual(BybitKlineIngestor.merge_normalized([]), [])

    def test_out_of_order_pages_still_sorted(self):
        newer_page = [{"timestamp": 300, "close": 3.0}]
        older_page = [{"timestamp": 100, "close": 1.0}]
        merged = BybitKlineIngestor.merge_normalized([newer_page, older_page])
        self.assertEqual([r["timestamp"] for r in merged], [100, 300])


class TestFetchRawPaginated(unittest.TestCase):
    def test_stops_when_target_reached(self):
        # Two pages of 3 rows each = 6 total, target is 5 -> should stop after page 2.
        page1_rows = [[str(3000 - i * 60_000), "1", "1", "1", "1", "1", "1"] for i in range(3)]  # ts 3000000..2880000
        page2_rows = [[str(2700 - i * 60_000), "1", "1", "1", "1", "1", "1"] for i in range(3)]
        session = FakeSession([page1_rows, page2_rows])
        ingestor = BybitKlineIngestor(session=session, max_retries=1)

        pages = ingestor.fetch_raw_paginated(
            symbol="BTCUSDT", target_bars=5, page_limit=3, max_pages=10, inter_page_sleep_seconds=0,
        )
        self.assertEqual(len(pages), 2)
        self.assertEqual(len(session.calls), 2)

    def test_stops_on_empty_page(self):
        page1_rows = [["1000", "1", "1", "1", "1", "1", "1"]]
        session = FakeSession([page1_rows, []])  # second call returns no rows
        ingestor = BybitKlineIngestor(session=session, max_retries=1)

        pages = ingestor.fetch_raw_paginated(
            symbol="BTCUSDT", target_bars=100, page_limit=1, max_pages=10, inter_page_sleep_seconds=0,
        )
        self.assertEqual(len(pages), 1)  # the empty page is not appended

    def test_respects_max_pages_hard_ceiling(self):
        # Every page returns exactly 1 row, target is huge -- max_pages must cap it.
        payloads = [[[str(1000 - i), "1", "1", "1", "1", "1", "1"]] for i in range(50)]
        session = FakeSession(payloads)
        ingestor = BybitKlineIngestor(session=session, max_retries=1)

        pages = ingestor.fetch_raw_paginated(
            symbol="BTCUSDT", target_bars=10_000, page_limit=1, max_pages=4, inter_page_sleep_seconds=0,
        )
        self.assertEqual(len(pages), 4)

    def test_end_time_decreases_each_call(self):
        page1_rows = [["5000", "1", "1", "1", "1", "1", "1"], ["4000", "1", "1", "1", "1", "1", "1"]]
        page2_rows = [["3000", "1", "1", "1", "1", "1", "1"]]
        session = FakeSession([page1_rows, page2_rows, []])
        ingestor = BybitKlineIngestor(session=session, max_retries=1)

        ingestor.fetch_raw_paginated(
            symbol="BTCUSDT", target_bars=100, page_limit=2, max_pages=10, inter_page_sleep_seconds=0,
        )
        # First call has no 'end' param; second call's 'end' must be the
        # oldest timestamp from page 1 (4000) minus 1.
        self.assertNotIn("end", session.calls[0])
        self.assertEqual(session.calls[1]["end"], 3999)


if __name__ == "__main__":
    unittest.main()
