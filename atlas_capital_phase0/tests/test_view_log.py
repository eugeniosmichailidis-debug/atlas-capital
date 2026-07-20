import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.view_log import format_entry, _short


class TestShort(unittest.TestCase):
    def test_short_dict_unchanged(self):
        d = {"a": 1}
        self.assertEqual(_short(d), str(d))

    def test_long_dict_truncated(self):
        d = {"x": "y" * 500}
        out = _short(d, max_len=50)
        self.assertLessEqual(len(out), 50 + len("...(truncated for display -- raw JSONL has the full value)"))
        self.assertIn("truncated", out)


class TestFormatEntry(unittest.TestCase):
    def test_includes_seq_actor_action(self):
        entry = {
            "seq": 7, "timestamp": "2026-07-11T00:00:00+00:00",
            "actor": "ResearchAgent", "action": "propose_hypothesis",
            "inputs": {"symbol": "BTCUSDT"}, "outputs": {"hypothesis": "x"},
            "rationale": "because reasons",
        }
        out = format_entry(entry)
        self.assertIn("7", out)
        self.assertIn("ResearchAgent", out)
        self.assertIn("propose_hypothesis", out)
        self.assertIn("because reasons", out)

    def test_empty_inputs_outputs_rationale_omitted(self):
        entry = {
            "seq": 1, "timestamp": "2026-07-11T00:00:00+00:00",
            "actor": "X", "action": "y",
            "inputs": {}, "outputs": {}, "rationale": "",
        }
        out = format_entry(entry)
        self.assertNotIn("inputs:", out)
        self.assertNotIn("outputs:", out)
        self.assertNotIn("why:", out)


if __name__ == "__main__":
    unittest.main()
