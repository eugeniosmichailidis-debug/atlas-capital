#!/usr/bin/env python3
"""
Automation health check -- Project Atlas Capital, Phase 1
=============================================================
The daily research cycle (daily_research_run.bat + Windows Task
Scheduler) runs completely unattended (Volume VIII "Monitoring" --
an autonomous system that nobody is watching is only trustworthy if
something else is watching whether it is still alive). This script
answers one question a human can't easily answer by staring at a
folder: "is the automation actually still working?"

It checks, and never modifies anything:
  1. Is there a recent daily log (within the expected cadence)?
  2. Did the most recent run finish cleanly (no Python traceback, ends
     with "Run finished")?
  3. Is the decision log hash chain still intact?
  4. Is the silver-layer data for each configured symbol still fresh?

Exits non-zero if anything looks wrong, so this can also be used as a
gate in a script (e.g. only send yourself a notification on failure).

Usage:
    python scripts/check_health.py
    python scripts/check_health.py --symbols BTCUSDT,ETHUSDT --max-log-age-hours 30
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings
from decision_log import DecisionLog

TRACEBACK_MARKER = "Traceback (most recent call last)"
FINISHED_MARKER = "=== Run finished ==="


def check_latest_daily_log(log_dir: str, max_age_hours: float) -> tuple[bool, list]:
    issues = []
    logs = sorted(glob.glob(os.path.join(log_dir, "run_*.log")), key=os.path.getmtime)
    if not logs:
        issues.append(f"No daily run logs found in {log_dir} yet -- has the scheduled task ever run?")
        return False, issues

    latest = logs[-1]
    age_hours = (os_time_now() - os.path.getmtime(latest)) / 3600.0
    if age_hours > max_age_hours:
        issues.append(
            f"Most recent daily log is {age_hours:.1f}h old (expected within {max_age_hours}h) -- "
            f"{os.path.basename(latest)}. The scheduled task may have stopped running "
            f"(computer asleep/off at run time, task disabled, etc.)."
        )

    with open(latest, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    if TRACEBACK_MARKER in content:
        issues.append(f"Most recent daily log ({os.path.basename(latest)}) contains a Python traceback -- "
                       f"the run likely crashed partway through.")
    if FINISHED_MARKER not in content:
        issues.append(f"Most recent daily log ({os.path.basename(latest)}) never reached "
                       f"'Run finished' -- it may still be running, or it was interrupted.")

    return (len(issues) == 0), issues


def check_decision_log(log_path: str = None) -> tuple[bool, list]:
    log = DecisionLog(log_path or settings.DECISION_LOG_PATH)
    ok, bad_seq = log.verify_chain()
    if ok:
        return True, [f"Decision log OK ({len(log)} entries)."]
    return False, [f"Decision log hash chain BROKEN at seq={bad_seq}. Treat as a Tier 3 incident (Volume VII Section 10)."]


def check_silver_freshness(symbols: list, max_age_hours: float, silver_dir: str = None) -> tuple[bool, list]:
    silver_dir = silver_dir or settings.SILVER_DIR
    issues = []
    all_ok = True
    for symbol in symbols:
        pattern = os.path.join(silver_dir, f"{symbol}_*.csv")
        candidates = sorted(glob.glob(pattern), key=os.path.getmtime)
        if not candidates:
            issues.append(f"{symbol}: no silver-layer data found at all.")
            all_ok = False
            continue
        latest = candidates[-1]
        age_hours = (os_time_now() - os.path.getmtime(latest)) / 3600.0
        if age_hours > max_age_hours:
            issues.append(f"{symbol}: newest silver file is {age_hours:.1f}h old "
                           f"(expected within {max_age_hours}h) -- {os.path.basename(latest)}.")
            all_ok = False
        else:
            issues.append(f"{symbol}: silver data is fresh ({age_hours:.1f}h old).")
    return all_ok, issues


def os_time_now() -> float:
    """Thin wrapper so tests can monkeypatch "now" without touching the
    real clock or real files' mtimes."""
    import time
    return time.time()


def main():
    parser = argparse.ArgumentParser(description="Check whether the Phase 1 automation is actually running.")
    parser.add_argument("--symbols", default="BTCUSDT,ETHUSDT")
    parser.add_argument("--max-log-age-hours", type=float, default=30.0,
                         help="Daily task runs once per 24h -- 30h gives some slack before flagging a miss.")
    args = parser.parse_args()
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]

    print("=== Project Atlas Capital -- Automation Health Check ===\n")

    overall_ok = True

    log_dir = os.path.join(settings.BASE_DIR, "logs", "daily_runs")
    ok, issues = check_latest_daily_log(log_dir, args.max_log_age_hours)
    print("1. Daily automated run:")
    for i in issues:
        print(f"   - {i}")
    if ok:
        print("   -> OK")
    overall_ok = overall_ok and ok

    ok, issues = check_decision_log()
    print("\n2. Decision log integrity:")
    for i in issues:
        print(f"   - {i}")
    overall_ok = overall_ok and ok

    ok, issues = check_silver_freshness(symbols, args.max_log_age_hours)
    print("\n3. Data freshness:")
    for i in issues:
        print(f"   - {i}")
    overall_ok = overall_ok and ok

    print(f"\n=== Overall: {'OK -- automation is healthy' if overall_ok else 'ATTENTION NEEDED -- see issues above'} ===")
    sys.exit(0 if overall_ok else 1)


if __name__ == "__main__":
    main()
