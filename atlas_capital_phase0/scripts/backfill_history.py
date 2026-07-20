#!/usr/bin/env python3
"""
Backfill a larger window of historical data than a single ingestion run
provides -- built to address Volume IV Section 11.1's flagged risk that
a few days of hourly bars is not enough for a statistically meaningful
research verdict.

Walks backward through history one page at a time (data_engineering
.ingestion.BybitKlineIngestor.fetch_raw_paginated), stores every raw
page immutably in the bronze layer, merges and de-duplicates all pages
into a single ordered series, ACCUMULATES that series on top of
whatever silver-layer history already exists for this symbol (see
"Accumulation" below), quality-checks the WHOLE accumulated series (not
page by page -- a gap could span a page boundary), and writes one
larger silver dataset if it passes.

Accumulation (why this matters)
--------------------------------
Earlier versions of this script always fetched exactly the most recent
`--target-bars` bars and wrote that as the silver dataset -- a sliding
window that does NOT grow over time. Running it daily just re-fetched
mostly the same recent history each time, so out-of-sample trade counts
in the research cycle stayed flat run after run instead of climbing
toward statistical significance (Volume IV Section 11.1's whole point).

This version fixes that: before writing, it loads the symbol's
previous latest silver file (if any) and merges the newly fetched pages
into it (de-duplicating on timestamp, same as page-merging above). The
result is a series that only ever grows -- exactly what daily automated
runs need to actually accumulate statistical power over time, not just
refresh a fixed-size window.

Usage
-----
    # Offline demo -- simulates 3 pages from the bundled sample fixture,
    # no internet needed.
    python scripts/backfill_history.py --offline-sample

    # Live mode -- requires a machine with real internet access.
    python scripts/backfill_history.py --symbol BTCUSDT --interval 60 --target-bars 1000

    # Disable accumulation and go back to the old sliding-window
    # behavior (rarely useful -- kept as an escape hatch).
    python scripts/backfill_history.py --symbol BTCUSDT --no-accumulate
"""
from __future__ import annotations

import argparse
import copy
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings
from decision_log import DecisionLog
from data_engineering import BybitKlineIngestor, DataQualityChecker, VersionedStore
from data_engineering.ingestion import RawIngestionResult, IngestionError
from data_engineering.storage import StorageError

INTERVAL_SECONDS = {
    "1": 60, "3": 180, "5": 300, "15": 900, "30": 1800,
    "60": 3600, "120": 7200, "240": 14400, "360": 21600,
    "720": 43200, "D": 86400,
}


def build_offline_sample_pages(symbol: str, interval: str, n_pages: int = 3) -> list[RawIngestionResult]:
    """Simulate `n_pages` of history by taking the bundled sample fixture
    and shifting copies of it further into the past, non-overlapping.
    This exercises the exact same merge/dedup/quality-check code path
    that live pagination will use, without needing network access."""
    from datetime import datetime, timezone

    fixture_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "tests", "fixtures", "sample_klines.json",
    )
    with open(fixture_path, "r", encoding="utf-8") as f:
        base_payload = json.load(f)
    base_rows = base_payload["result"]["list"]
    interval_ms = INTERVAL_SECONDS.get(interval, 3600) * 1000
    span_ms = len(base_rows) * interval_ms

    pages = []
    for page_i in range(n_pages):
        shift = page_i * span_ms
        shifted_rows = [
            [str(int(r[0]) - shift), r[1], r[2], r[3], r[4], r[5], r[6]]
            for r in base_rows
        ]
        payload = copy.deepcopy(base_payload)
        payload["result"]["list"] = shifted_rows
        pages.append(
            RawIngestionResult(
                symbol=symbol, category=settings.DEFAULT_CATEGORY, interval=interval,
                raw_payload=payload, fetched_at=datetime.now(timezone.utc).isoformat(),
                source="bybit-offline-sample-paginated",
            )
        )
    return pages


def load_latest_silver_records(symbol: str, silver_dir: str = None) -> tuple[str | None, list[dict]]:
    """Load the most recent existing silver-layer file for `symbol`, as a
    list of normalized-schema record dicts (same shape BybitKlineIngestor
    .normalize produces). Returns (path, []) if none exists yet -- an
    empty prior history is a normal, expected state (first run ever).

    This is what makes accumulation possible: today's newly fetched
    pages get merged on TOP of this, not instead of it.
    """
    silver_dir = silver_dir or settings.SILVER_DIR
    pattern = os.path.join(silver_dir, f"{symbol}_*.csv")
    candidates = sorted(glob.glob(pattern), key=os.path.getmtime)
    if not candidates:
        return None, []

    path = candidates[-1]
    records = []
    with open(path, "r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            records.append(
                {
                    "timestamp": int(row["timestamp"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                    "symbol": row["symbol"],
                    "interval": row.get("interval", ""),
                    "source": row.get("source", ""),
                }
            )
    return path, records


def main():
    parser = argparse.ArgumentParser(description="Project Atlas Capital -- historical backfill")
    parser.add_argument("--symbol", default=settings.DEFAULT_SYMBOL)
    parser.add_argument("--interval", default=settings.DEFAULT_INTERVAL)
    parser.add_argument("--target-bars", type=int, default=1000)
    parser.add_argument("--offline-sample", action="store_true",
                         help="Simulate 3 pages from the bundled fixture instead of calling the live API.")
    parser.add_argument("--no-accumulate", action="store_true",
                         help="Escape hatch: go back to the old behavior of writing only the newly "
                              "fetched window, ignoring any prior silver history for this symbol.")
    args = parser.parse_args()

    log = DecisionLog(settings.DECISION_LOG_PATH)
    store = VersionedStore()
    checker = DataQualityChecker()
    interval_seconds = INTERVAL_SECONDS.get(args.interval, 3600)

    print("=== Project Atlas Capital -- historical backfill ===")
    print(f"symbol={args.symbol} interval={args.interval} target_bars={args.target_bars} "
          f"offline_sample={args.offline_sample} accumulate={not args.no_accumulate}\n")

    # ---- Step 1: fetch all pages ----
    try:
        if args.offline_sample:
            pages = build_offline_sample_pages(args.symbol, args.interval, n_pages=3)
        else:
            ingestor = BybitKlineIngestor()
            pages = ingestor.fetch_raw_paginated(
                symbol=args.symbol, interval=args.interval, target_bars=args.target_bars,
            )
    except IngestionError as exc:
        log.append(
            actor="DataIngestionAgent", action="backfill_failed",
            inputs={"symbol": args.symbol, "interval": args.interval},
            outputs={"error": str(exc)},
            rationale="Pagination fetch failed after retries; failing toward inaction per Volume VI Section 8.",
        )
        print(f"BACKFILL FAILED: {exc}")
        sys.exit(1)

    print(f"1. Fetched {len(pages)} page(s) "
          f"({'offline sample' if args.offline_sample else 'live API'}).")

    # ---- Step 2: store every page to bronze immutably, BEFORE merging ----
    bronze_paths = []
    for page in pages:
        result = store.write_bronze(
            symbol=page.symbol, interval=page.interval, raw_payload=page.raw_payload,
            fetched_at=page.fetched_at,
        )
        bronze_paths.append(result.path)
    log.append(
        actor="DataIngestionAgent", action="write_bronze_pages",
        inputs={"symbol": args.symbol, "n_pages": len(pages)},
        outputs={"bronze_paths": bronze_paths},
        rationale="Every page stored immutably before any merging/transformation (Volume III Section 3).",
    )
    print(f"2. Wrote {len(bronze_paths)} bronze (raw) page file(s).")

    # ---- Step 3: normalize each page, then merge + de-duplicate ----
    normalized_pages = [BybitKlineIngestor.normalize(p) for p in pages]
    newly_fetched = BybitKlineIngestor.merge_normalized(normalized_pages)
    print(f"3. Normalized and merged into {len(newly_fetched)} de-duplicated, ordered bars "
          f"(from {sum(len(p) for p in normalized_pages)} raw rows across all pages).")

    # ---- Step 3b: accumulate on top of any prior silver history ----
    prior_path, prior_records = (None, [])
    if not args.no_accumulate:
        prior_path, prior_records = load_latest_silver_records(args.symbol)

    if prior_records:
        merged = BybitKlineIngestor.merge_normalized([prior_records, newly_fetched])
        log.append(
            actor="DataIngestionAgent", action="accumulate_with_prior_history",
            inputs={"symbol": args.symbol, "prior_bar_count": len(prior_records),
                    "newly_fetched_bar_count": len(newly_fetched), "prior_silver_path": prior_path},
            outputs={"accumulated_bar_count": len(merged)},
            rationale="Daily runs must grow the dataset over time, not just refresh a fixed window, "
                      "so out-of-sample trade counts can actually climb toward statistical significance "
                      "(Volume IV Section 11.1).",
        )
        print(f"3b. Accumulated with {len(prior_records)} bars of prior silver history "
              f"({prior_path}) -> {len(merged)} total bars.")
    else:
        merged = newly_fetched
        if args.no_accumulate:
            print("3b. Accumulation disabled (--no-accumulate); using only the newly fetched window.")
        else:
            print("3b. No prior silver history found for this symbol yet -- this is the first accumulation run.")

    # ---- Step 4: quality gate on the WHOLE accumulated series ----
    report = checker.run(merged, expected_interval_seconds=interval_seconds)
    log.append(
        actor="DataQualityAgent", action="quality_check_backfill",
        inputs={"n_bronze_pages": len(bronze_paths), "merged_record_count": len(merged)},
        outputs={"passed": report.passed, "issues": report.issues},
        rationale="Volume III Section 6 quality gate run against the FULL accumulated series, "
                  "so a gap spanning a page or accumulation boundary is still caught.",
    )
    print(f"4. Quality check: {report.summary()}")
    for issue in report.issues[:10]:
        print(f"     - {issue}")

    # ---- Step 5: write the accumulated, validated silver dataset ----
    if report.passed:
        try:
            silver_result = store.write_silver(
                symbol=args.symbol, interval=args.interval, records=merged,
                source_bronze_path=";".join(bronze_paths), quality_passed=report.passed,
            )
            log.append(
                actor="DataQualityAgent", action="write_silver_backfill",
                inputs={"n_bronze_pages": len(bronze_paths)},
                outputs={"silver_path": silver_result.path, "row_count": silver_result.row_count},
                rationale="Quality check passed on the full accumulated series; promoted to silver layer.",
            )
            print(f"5. Wrote accumulated silver (validated) file: {silver_result.path} "
                  f"({silver_result.row_count} bars)")
        except StorageError as exc:
            print(f"5. FAILED to write silver: {exc}")
            sys.exit(1)
    else:
        log.append(
            actor="DataQualityAgent", action="quarantine_backfill",
            inputs={"n_bronze_pages": len(bronze_paths)},
            outputs={"issues": report.issues},
            rationale="Quality check failed on the accumulated series; quarantined, not promoted "
                      "(Volume III Section 6). Note: prior silver history is untouched and still usable "
                      "by the research cycle -- quarantine only blocks TODAY's update, not the whole dataset.",
        )
        print("5. Quality check FAILED -- accumulated dataset quarantined, not written to silver layer.")

    ok, bad_seq = log.verify_chain()
    print(f"\n6. Decision log integrity check: {'OK' if ok else f'BROKEN at seq={bad_seq}'} "
          f"({len(log)} total entries)")


if __name__ == "__main__":
    main()
