#!/usr/bin/env python3
"""
Verify the integrity of the permanent decision log.

Run this any time you want to confirm the log has not been tampered
with — e.g. before trusting it for an audit or a governance review
(Volume IX §7). Exits non-zero if the chain is broken.

Usage:
    python scripts/verify_log.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings
from decision_log import DecisionLog


def main():
    log = DecisionLog(settings.DECISION_LOG_PATH)
    n = len(log)
    ok, bad_seq = log.verify_chain()

    print(f"Decision log: {settings.DECISION_LOG_PATH}")
    print(f"Entries: {n}")
    if ok:
        print("Integrity: OK — hash chain is unbroken.")
        sys.exit(0)
    else:
        print(f"Integrity: BROKEN — first bad entry at seq={bad_seq}.")
        print("This means the log has been edited, reordered, or corrupted")
        print("since it was written. Treat this as a Tier 3 incident (Volume VII §10).")
        sys.exit(1)


if __name__ == "__main__":
    main()
