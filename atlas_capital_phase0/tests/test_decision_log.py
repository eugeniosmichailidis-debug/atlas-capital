import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from decision_log import DecisionLog


class TestDecisionLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False)
        self.tmp.close()
        self.path = self.tmp.name

    def tearDown(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    def test_append_and_read_back(self):
        log = DecisionLog(self.path)
        log.append(actor="Tester", action="do_thing", inputs={"x": 1}, outputs={"y": 2}, rationale="testing")
        entries = log.entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["actor"], "Tester")
        self.assertEqual(entries[0]["seq"], 1)

    def test_chain_links_sequential_entries(self):
        log = DecisionLog(self.path)
        log.append(actor="A", action="step1", rationale="first")
        log.append(actor="B", action="step2", rationale="second")
        entries = log.entries()
        self.assertEqual(entries[1]["prev_hash"], entries[0]["entry_hash"])

    def test_verify_chain_passes_on_untouched_log(self):
        log = DecisionLog(self.path)
        for i in range(5):
            log.append(actor="A", action=f"step{i}", rationale="loop")
        ok, bad_seq = log.verify_chain()
        self.assertTrue(ok)
        self.assertIsNone(bad_seq)

    def test_verify_chain_detects_tampering(self):
        log = DecisionLog(self.path)
        log.append(actor="A", action="step1", rationale="first")
        log.append(actor="B", action="step2", rationale="second")
        log.append(actor="C", action="step3", rationale="third")

        # Simulate tampering: directly edit the middle entry's rationale
        # in the file on disk (something the public API deliberately has
        # no method for doing).
        with open(self.path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        entry = json.loads(lines[1])
        entry["rationale"] = "tampered!"
        lines[1] = json.dumps(entry) + "\n"
        with open(self.path, "w", encoding="utf-8") as f:
            f.writelines(lines)

        ok, bad_seq = log.verify_chain()
        self.assertFalse(ok)
        self.assertEqual(bad_seq, 2)

    def test_find_filters_by_field(self):
        log = DecisionLog(self.path)
        log.append(actor="RiskGate", action="clear", rationale="ok")
        log.append(actor="RiskGate", action="block", rationale="breach")
        log.append(actor="Execution", action="place_order", rationale="ok")
        blocks = log.find(actor="RiskGate", action="block")
        self.assertEqual(len(blocks), 1)

    def test_log_has_no_public_edit_or_delete_method(self):
        # Append-only is enforced structurally: there should be no way
        # to mutate history through the public API (Volume IX §2).
        public_methods = [m for m in dir(DecisionLog) if not m.startswith("_")]
        self.assertNotIn("update", public_methods)
        self.assertNotIn("delete", public_methods)
        self.assertNotIn("edit", public_methods)


if __name__ == "__main__":
    unittest.main()
