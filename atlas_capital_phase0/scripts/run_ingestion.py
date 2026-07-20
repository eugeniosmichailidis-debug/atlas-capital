#!/usr/bin/env python3
"""
Run one Phase 0 ingestion cycle: fetch -> quarantine-or-store -> log.

This is the first, smallest possible slice of the pipeline described in
Volume III (Data Platform) and Volume II §4.12 (Data Engineering),
wired together end to end. Every step is written to the decision log
(Volume IX §2) so the run is fully reconstructable afterward.

Usage
-----
    # Offline demo — uses the bundled sample fixture, no internet needed.
    # This is the mode this code has actually been run and tested in.
    python scripts/run_ingestion.py --offline-sample

    # Live mode — requires a machine with real internet access.
    # NOT yet run against the live API in this environment; smoke-test
    # it yourself before trusting the output (see README "Known
    # Limitations").
    python scripts/run_ingestion.py --symbol BTCUSDT --interval 60
"""
from __future__ import annotations

import argparse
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


def load_offline_sample(symbol: str, interval: str) -> RawIngestionResult:
    from datetime import datetime, timezone

    fixture_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "tests", "fixtures", "sample_klines.json",
    )
    with open(fixture_path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    return RawIngestionResult(
        symbol=symbol,
        category=settings.DEFAULT_CATEGORY,
        interval=interval,
        raw_payload=payload,
        fetched_at=datetime.now(timezone.utc).isoformat(),
        source="bybit-offline-sample",
    )


def main():
    parser = argparse.ArgumentParser(description="Project Atlas Capital — Phase 0 ingestion run")
    parser.add_argument("--symbol", default=settings.DEFAULT_SYMBOL)
    parser.add_argument("--interval", default=settings.DEFAULT_INTERVAL)
    parser.add_argument(
        "--offline-sample",
        action="store_true",
        help="Use the bundled sample fixture instead of calling the live Bybit API "
             "(required in network-restricted environments; this is the mode this "
             "codebase has actually been tested in).",
    )
    args = parser.parse_args()

    log = DecisionLog(settings.DECISION_LOG_PATH)
    store = VersionedStore()
    checker = DataQualityChecker()
    interval_seconds = INTERVAL_SECONDS.get(args.interval, 3600)

    print(f"=== Project Atlas Capital — Phase 0 ingestion run ===")
    print(f"symbol={args.symbol} interval={args.interval} offline_sample={args.offline_sample}\n")

    # ---- Step 1: fetch --------------------------------------------------
    try:
        if args.offline_sample:
            raw = load_offline_sample(args.symbol, args.interval)
        else:
            ingestor = BybitKlineIngestor()
            raw = ingestor.fetch_raw(symbol=args.symbol, interval=args.interval)
    except IngestionError as exc:
        log.append(
            actor="DataIngestionAgent",
            action="ingest_klines_failed",
            inputs={"symbol": args.symbol, "interval": args.interval},
            outputs={"error": str(exc)},
            rationale="Fetch failed after retries; failing toward inaction per Volume VI §8.",
        )
        print(f"INGESTION FAILED: {exc}")
        sys.exit(1)

    print(f"1. Fetched raw payload ({'offline sample' if args.offline_sample else 'live API'}).")

    # ---- Step 2: bronze (immutable raw store) ---------------------------
    bronze_result = store.write_bronze(
        symbol=raw.symbol, interval=raw.interval, raw_payload=raw.raw_payload, fetched_at=raw.fetched_at
    )
    log.append(
        actor="DataIngestionAgent",
        action="write_bronze",
        inputs={"symbol": raw.symbol, "interval": raw.interval, "source": raw.source},
        outputs={"bronze_path": bronze_result.path, "version_id": bronze_result.version_id},
        rationale="Raw payload stored immutably before any transformation, per Volume III §3.",
    )
    print(f"2. Wrote bronze (raw) file: {bronze_result.path}")

    # ---- Step 3: normalize ----------------------------------------------
    records = BybitKlineIngestor.normalize(raw)
    print(f"3. Normalized {len(records)} records to the canonical schema.")

    # ---- Step 4: quality gate --------------------------------------------
    report = checker.run(records, expected_interval_seconds=interval_seconds)
    log.append(
        actor="DataQualityAgent",
        action="quality_check",
        inputs={"bronze_path": bronze_result.path, "record_count": len(records)},
        outputs={"passed": report.passed, "issues": report.issues},
        rationale="Volume III §6 quality gate: completeness, schema, outlier, ordering checks.",
    )
    print(f"4. Quality check: {report.summary()}")
    for issue in report.issues[:10]:
        print(f"     - {issue}")

    # ---- Step 5: silver (validated store) --------------------------------
    if report.passed:
        try:
            silver_result = store.write_silver(
                symbol=raw.symbol,
                interval=raw.interval,
                records=records,
                source_bronze_path=bronze_result.path,
                quality_passed=report.passed,
            )
            log.append(
                actor="DataQualityAgent",
                action="write_silver",
                inputs={"bronze_path": bronze_result.path},
                outputs={
                    "silver_path": silver_result.path,
                    "version_id": silver_result.version_id,
                    "row_count": silver_result.row_count,
                },
                rationale="Quality check passed; dataset promoted to the validated (silver) layer.",
            )
            print(f"5. Wrote silver (validated) file: {silver_result.path}")
        except StorageError as exc:
            print(f"5. FAILED to write silver: {exc}")
            sys.exit(1)
    else:
        log.append(
            actor="DataQualityAgent",
            action="quarantine",
            inputs={"bronze_path": bronze_result.path},
            outputs={"issues": report.issues},
            rationale="Quality check failed; dataset quarantined, NOT promoted to silver layer "
                      "(Volume III §6: 'a dataset that fails any check is quarantined, never "
                      "silently included with a caveat').",
        )
        print("5. Quality check FAILED — dataset quarantined, not written to silver layer.")

    # ---- Integrity check on the way out -----------------------------------
    ok, bad_seq = log.verify_chain()
    print(f"\n6. Decision log integrity check: {'OK' if ok else f'BROKEN at seq={bad_seq}'} "
          f"({len(log)} total entries)")


if __name__ == "__main__":
    main()
