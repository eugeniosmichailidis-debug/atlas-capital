"""
Dossier Summary -- Project Atlas Capital, Phase 1
====================================================
Scans every strategy dossier ever produced (research/dossiers/*.json)
and prints a chronological table of verdicts, so progress from the
daily automated research cycle (see daily_research_run.bat) can be
tracked at a glance instead of having to open each dossier file.

This is read-only with respect to dossiers: it never modifies a
dossier (Volume III's immutability rule applies to dossiers too, same
as bronze/silver data). The one file it DOES write/overwrite is a
small, non-authoritative PASS alert marker at the project root -- see
`write_pass_alert` below -- which exists purely so a human glancing at
the folder notices a PASS without having to read every log file. It is
never treated as a source of truth; the dossiers themselves are.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings

ALERT_FILENAME = "ALERT_PASS_FOUND.txt"


def load_dossiers(dossiers_dir: str) -> list:
    records = []
    for path in glob.glob(os.path.join(dossiers_dir, "*.json")):
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        d["_path"] = path
        records.append(d)
    records.sort(key=lambda d: d.get("generated_at", ""))
    return records


def format_row(d: dict) -> str:
    oos = d.get("out_of_sample", {}) or {}
    stats = d.get("statistics", {}) or {}
    return (
        f"{d.get('generated_at', '?'):<26} "
        f"{d.get('symbol', '?'):<10} "
        f"{d.get('hypothesis', {}).get('name', '?'):<28} "
        f"{d.get('verdict', '?'):<18} "
        f"oos_trades={oos.get('n_trades', 0):<4} "
        f"p={stats.get('p_value')}"
    )


def write_pass_alert(alert_path: str, passing: list) -> None:
    """Overwrites (never appends -- this file is a snapshot, not a log)
    a highly visible marker file at the project root. If there are no
    PASS verdicts, any stale alert file from a previous run is removed
    so the marker never lies about current status."""
    if passing:
        lines = [
            "*** PROJECT ATLAS CAPITAL -- PASS VERDICT FOUND ***",
            "",
            "This file exists only to catch your eye. The dossiers below are the",
            "actual evidence -- open them before acting on this. Per Volume X,",
            "a PASS here is NOT authorization to start live or paper trading by",
            "itself; that still requires a deliberate Phase 2 decision.",
            "",
        ]
        for d in passing:
            lines.append(f"  symbol={d.get('symbol')}  generated_at={d.get('generated_at')}")
            lines.append(f"  dossier: {d['_path']}")
            lines.append("")
        with open(alert_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    else:
        if os.path.exists(alert_path):
            os.remove(alert_path)


def main():
    parser = argparse.ArgumentParser(description="Summarize all research dossiers produced so far.")
    parser.add_argument("--dossiers-dir", default=os.path.join(settings.BASE_DIR, "research", "dossiers"))
    args = parser.parse_args()

    records = load_dossiers(args.dossiers_dir)

    print("=== Project Atlas Capital -- Dossier History ===")
    print(f"dossiers_dir={args.dossiers_dir}")
    print(f"total dossiers: {len(records)}\n")

    if not records:
        print("No dossiers found yet -- run scripts/run_research_cycle.py at least once.")
        return

    for d in records:
        print(format_row(d))

    verdict_counts = {}
    for d in records:
        v = d.get("verdict", "?")
        verdict_counts[v] = verdict_counts.get(v, 0) + 1

    print("\n--- Verdict counts ---")
    for v, count in sorted(verdict_counts.items()):
        print(f"  {v}: {count}")

    passing = [d for d in records if d.get("verdict") == "PASS"]
    alert_path = os.path.join(settings.BASE_DIR, ALERT_FILENAME)
    write_pass_alert(alert_path, passing)

    if passing:
        print(f"\n*** PASS verdicts found -- see {ALERT_FILENAME} in the project root, "
              f"and Volume X for the gate before any Phase 2 activity. ***")
        for d in passing:
            print(f"  {d['_path']}")
    else:
        print("\nNo PASS verdicts yet. This is expected with limited data -- the daily automated "
              "run keeps adding bars and re-testing honestly rather than relaxing the bar.")


if __name__ == "__main__":
    main()
