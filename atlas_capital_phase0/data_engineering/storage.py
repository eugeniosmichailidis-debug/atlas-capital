"""
Versioned Storage — Project Atlas Capital, Phase 0
=====================================================
A minimal implementation of the bronze/silver layering described in
Volume III §3 and §7 ("Storage & Versioning").

  - Bronze: the raw API response, stored exactly as received, named
    with a content hash so it can never be silently overwritten.
  - Silver: cleaned, quality-checked records, written only if the
    corresponding QualityReport passed, versioned with a manifest that
    links back to the exact bronze file it was derived from.

Nothing here is ever overwritten or deleted — this is Phase 0's
concrete implementation of Volume III §7's "the raw layer is never
deleted or overwritten" and "every dataset used in a validated
strategy is assigned an immutable version identifier."
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from config import settings


class StorageError(RuntimeError):
    pass


def _content_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass
class WriteResult:
    path: str
    version_id: str
    row_count: Optional[int] = None


class VersionedStore:
    def __init__(self, bronze_dir: str = settings.BRONZE_DIR, silver_dir: str = settings.SILVER_DIR):
        self.bronze_dir = bronze_dir
        self.silver_dir = silver_dir
        os.makedirs(self.bronze_dir, exist_ok=True)
        os.makedirs(self.silver_dir, exist_ok=True)

    # ------------------------------------------------------------------
    def write_bronze(self, symbol: str, interval: str, raw_payload: dict, fetched_at: str) -> WriteResult:
        """Write the untouched raw payload. Immutable: if the exact same
        content already exists (same hash), we do not write a duplicate
        file, but we never overwrite an existing file with different
        content under the same name — the hash makes that impossible by
        construction."""
        serialized = json.dumps(raw_payload, sort_keys=True)
        content_id = _content_hash(serialized)
        ts = fetched_at.replace(":", "").replace("-", "").split(".")[0]
        filename = f"{symbol}_{interval}_{ts}_{content_id}.json"
        path = os.path.join(self.bronze_dir, filename)

        if os.path.exists(path):
            return WriteResult(path=path, version_id=content_id)

        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {"fetched_at": fetched_at, "symbol": symbol, "interval": interval, "raw": raw_payload},
                f,
                indent=2,
                sort_keys=True,
            )
        return WriteResult(path=path, version_id=content_id)

    # ------------------------------------------------------------------
    def write_silver(
        self,
        symbol: str,
        interval: str,
        records: list[dict],
        source_bronze_path: str,
        quality_passed: bool,
    ) -> WriteResult:
        """Write validated records to the silver layer as CSV, plus a
        JSON manifest recording lineage (Volume III §10.1) — which
        bronze file this came from, when, and its quality status.

        Refuses to write if quality_passed is False: per Volume III §6,
        a dataset that fails quality is quarantined, not written to the
        layer that Research and Execution are allowed to read from.
        """
        if not quality_passed:
            raise StorageError(
                "Refusing to write to the silver layer: quality_passed=False. "
                "This dataset is quarantined, per Volume III §6."
            )
        if not records:
            raise StorageError("Refusing to write an empty dataset to the silver layer.")

        serialized = json.dumps(records, sort_keys=True)
        content_id = _content_hash(serialized)
        first_ts = records[0]["timestamp"]
        last_ts = records[-1]["timestamp"]
        base = f"{symbol}_{interval}_{first_ts}_{last_ts}_{content_id}"
        csv_path = os.path.join(self.silver_dir, base + ".csv")
        manifest_path = os.path.join(self.silver_dir, base + ".manifest.json")

        if os.path.exists(csv_path):
            return WriteResult(path=csv_path, version_id=content_id, row_count=len(records))

        fieldnames = list(records[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)

        manifest = {
            "version_id": content_id,
            "symbol": symbol,
            "interval": interval,
            "row_count": len(records),
            "time_range": {"first_timestamp": first_ts, "last_timestamp": last_ts},
            "source_bronze_path": source_bronze_path,
            "written_at": datetime.now(timezone.utc).isoformat(),
            "quality_passed": quality_passed,
        }
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)

        return WriteResult(path=csv_path, version_id=content_id, row_count=len(records))
