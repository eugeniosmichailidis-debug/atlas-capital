#!/usr/bin/env python3
"""
Human-readable decision log viewer -- Project Atlas Capital, Phase 0/1
==========================================================================
verify_log.py answers "has the log been tampered with". This script
answers the more everyday question: "what has the system actually been
doing?" -- without making you read raw JSONL lines by hand.

Read-only: never modifies the log (see decision_log/log.py -- there is
deliberately no update/delete method on DecisionLog itself either).

Usage:
    python scripts/view_log.py                       # last 20 entries
    python scripts/view_log.py --tail 50
    python scripts/view_log.py --actor ValidationSimulationAgent
    python scripts/view_log.py --action out_of_sample_validation
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings
from decision_log import DecisionLog


def format_entry(entry: dict) -> str:
    lines = [
        f"[{entry['seq']:>5}] {entry['timestamp']}  {entry['actor']} -> {entry['action']}",
    ]
    if entry.get("inputs"):
        lines.append(f"          inputs:  {_short(entry['inputs'])}")
    if entry.get("outputs"):
        lines.append(f"          outputs: {_short(entry['outputs'])}")
    if entry.get("rationale"):
        lines.append(f"          why:     {entry['rationale']}")
    return "\n".join(lines)


def _short(d: dict, max_len: int = 160) -> str:
    text = str(d)
    if len(text) > max_len:
        text = text[:max_len] + "...(truncated for display -- raw JSONL has the full value)"
    return text


def main():
    parser = argparse.ArgumentParser(description="View the Project Atlas Capital decision log in readable form.")
    parser.add_argument("--tail", type=int, default=20, help="Show the last N entries (ignored if --actor/--action given).")
    parser.add_argument("--actor", default=None, help="Only show entries from this actor, e.g. ValidationSimulationAgent.")
    parser.add_argument("--action", default=None, help="Only show entries with this action, e.g. out_of_sample_validation.")
    args = parser.parse_args()

    log = DecisionLog(settings.DECISION_LOG_PATH)
    n_total = len(log)

    filters = {}
    if args.actor:
        filters["actor"] = args.actor
    if args.action:
        filters["action"] = args.action

    if filters:
        entries = log.find(**filters)
        print(f"=== Decision Log -- {len(entries)} of {n_total} entries match {filters} ===\n")
    else:
        entries = log.entries()[-args.tail:]
        print(f"=== Decision Log -- last {len(entries)} of {n_total} total entries ===\n")

    if not entries:
        print("No matching entries.")
        return

    for entry in entries:
        print(format_entry(entry))
        print()

    ok, bad_seq = log.verify_chain()
    print(f"Integrity: {'OK' if ok else f'BROKEN at seq={bad_seq} -- run scripts/verify_log.py for details'}")


if __name__ == "__main__":
    main()
