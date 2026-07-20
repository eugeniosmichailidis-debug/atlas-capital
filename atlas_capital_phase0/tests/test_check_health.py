import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.check_health import check_latest_daily_log, check_decision_log, check_silver_freshness
from decision_log import DecisionLog


def _touch_with_age(path: str, age_hours: float, content: str = "") -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    ts = time.time() - age_hours * 3600.0
    os.utime(path, (ts, ts))


class TestCheckLatestDailyLog(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_no_logs_at_all_is_unhealthy(self):
        ok, issues = check_latest_daily_log(self.tmp_dir, max_age_hours=30)
        self.assertFalse(ok)
        self.assertTrue(any("No daily run logs" in i for i in issues))

    def test_fresh_clean_log_is_healthy(self):
        path = os.path.join(self.tmp_dir, "run_20260711_090000.log")
        _touch_with_age(path, age_hours=2, content="=== Run started ===\nall good\n=== Run finished ===")
        ok, issues = check_latest_daily_log(self.tmp_dir, max_age_hours=30)
        self.assertTrue(ok, msg=issues)

    def test_stale_log_is_flagged(self):
        path = os.path.join(self.tmp_dir, "run_20260701_090000.log")
        _touch_with_age(path, age_hours=72, content="=== Run started ===\n=== Run finished ===")
        ok, issues = check_latest_daily_log(self.tmp_dir, max_age_hours=30)
        self.assertFalse(ok)
        self.assertTrue(any("old" in i for i in issues))

    def test_traceback_in_log_is_flagged(self):
        path = os.path.join(self.tmp_dir, "run_20260711_090000.log")
        _touch_with_age(path, age_hours=1, content="=== Run started ===\nTraceback (most recent call last):\nboom")
        ok, issues = check_latest_daily_log(self.tmp_dir, max_age_hours=30)
        self.assertFalse(ok)
        self.assertTrue(any("traceback" in i for i in issues))

    def test_missing_finished_marker_is_flagged(self):
        path = os.path.join(self.tmp_dir, "run_20260711_090000.log")
        _touch_with_age(path, age_hours=1, content="=== Run started ===\nstill going...")
        ok, issues = check_latest_daily_log(self.tmp_dir, max_age_hours=30)
        self.assertFalse(ok)
        self.assertTrue(any("Run finished" in i for i in issues))

    def test_uses_most_recent_log_when_several_exist(self):
        old_path = os.path.join(self.tmp_dir, "run_old.log")
        new_path = os.path.join(self.tmp_dir, "run_new.log")
        _touch_with_age(old_path, age_hours=72, content="=== Run started ===\nTraceback (most recent call last):")
        _touch_with_age(new_path, age_hours=1, content="=== Run started ===\n=== Run finished ===")
        ok, issues = check_latest_daily_log(self.tmp_dir, max_age_hours=30)
        self.assertTrue(ok, msg=issues)


class TestCheckDecisionLog(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.log_path = os.path.join(self.tmp_dir, "decision_log.jsonl")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_intact_log_is_healthy(self):
        log = DecisionLog(self.log_path)
        log.append(actor="Test", action="do_thing", inputs={}, outputs={}, rationale="testing")
        ok, issues = check_decision_log(self.log_path)
        self.assertTrue(ok, msg=issues)

    def test_tampered_log_is_flagged(self):
        log = DecisionLog(self.log_path)
        log.append(actor="Test", action="do_thing", inputs={}, outputs={}, rationale="testing")
        log.append(actor="Test", action="do_another", inputs={}, outputs={}, rationale="testing")
        with open(self.log_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        lines[0] = lines[0].replace("do_thing", "do_something_else")
        with open(self.log_path, "w", encoding="utf-8") as f:
            f.writelines(lines)
        ok, issues = check_decision_log(self.log_path)
        self.assertFalse(ok)
        self.assertTrue(any("BROKEN" in i for i in issues))


class TestCheckSilverFreshness(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_missing_symbol_is_flagged(self):
        ok, issues = check_silver_freshness(["BTCUSDT"], max_age_hours=30, silver_dir=self.tmp_dir)
        self.assertFalse(ok)
        self.assertTrue(any("no silver-layer data" in i for i in issues))

    def test_fresh_data_is_healthy(self):
        path = os.path.join(self.tmp_dir, "BTCUSDT_60_1_2_abcd.csv")
        _touch_with_age(path, age_hours=2, content="timestamp,close\n1,100\n")
        ok, issues = check_silver_freshness(["BTCUSDT"], max_age_hours=30, silver_dir=self.tmp_dir)
        self.assertTrue(ok, msg=issues)

    def test_stale_data_is_flagged(self):
        path = os.path.join(self.tmp_dir, "BTCUSDT_60_1_2_abcd.csv")
        _touch_with_age(path, age_hours=72, content="timestamp,close\n1,100\n")
        ok, issues = check_silver_freshness(["BTCUSDT"], max_age_hours=30, silver_dir=self.tmp_dir)
        self.assertFalse(ok)
        self.assertTrue(any("old" in i for i in issues))

    def test_multiple_symbols_checked_independently(self):
        fresh = os.path.join(self.tmp_dir, "BTCUSDT_60_1_2_abcd.csv")
        _touch_with_age(fresh, age_hours=2, content="x")
        ok, issues = check_silver_freshness(["BTCUSDT", "ETHUSDT"], max_age_hours=30, silver_dir=self.tmp_dir)
        self.assertFalse(ok)  # ETHUSDT missing entirely
        self.assertTrue(any("BTCUSDT" in i and "fresh" in i for i in issues))
        self.assertTrue(any("ETHUSDT" in i and "no silver-layer data" in i for i in issues))


if __name__ == "__main__":
    unittest.main()
