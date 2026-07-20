"""
Decision Log — Project Atlas Capital, Phase 0
================================================
Implements the permanent, append-only decision log specified in
Volume I (Core Principle 7: "every action must be logged") and made
technically concrete in Volume IX Section 2 ("Audit Logging Architecture"):

  - Append-only and immutable: entries are never edited or deleted.
  - Cryptographically chained: each entry embeds a hash of the previous
    entry, so any tampering with history is detectable (tamper-EVIDENT,
    not just tamper-resistant).
  - Structured: every entry records the acting agent/role, the action,
    the inputs/evidence considered, the rationale, and a timestamp.

This is intentionally simple (a local JSONL file + SHA-256 chaining) for
Phase 0. It is designed so a later volume (e.g. moving to a managed
database or a write-once cloud store) can swap the storage backend
without changing the public API of DecisionLog.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


GENESIS_HASH = "0" * 64


def _canonical_json(obj: dict) -> str:
    """Deterministic JSON serialization so hashing is reproducible."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class LogEntry:
    seq: int
    timestamp: str
    actor: str
    action: str
    inputs: dict
    outputs: dict
    rationale: str
    prev_hash: str
    entry_hash: str = field(default="")

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "action": self.action,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "rationale": self.rationale,
            "prev_hash": self.prev_hash,
            "entry_hash": self.entry_hash,
        }


class DecisionLog:
    """An append-only, hash-chained decision log backed by a JSONL file.

    Example
    -------
    >>> log = DecisionLog("logs/decision_log.jsonl")
    >>> log.append(
    ...     actor="DataIngestionAgent",
    ...     action="ingest_klines",
    ...     inputs={"symbol": "BTCUSDT", "interval": "60"},
    ...     outputs={"rows": 500, "bronze_file": "bronze/BTCUSDT_60_xxx.json"},
    ...     rationale="Scheduled hourly ingestion run.",
    ... )
    >>> ok, bad_seq = log.verify_chain()
    >>> assert ok
    """

    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        if not os.path.exists(self.path):
            # Touch an empty file so reads never fail on a fresh log.
            open(self.path, "a", encoding="utf-8").close()

    # ------------------------------------------------------------------
    # Writing
    # ------------------------------------------------------------------
    def append(
        self,
        actor: str,
        action: str,
        inputs: Optional[dict] = None,
        outputs: Optional[dict] = None,
        rationale: str = "",
    ) -> str:
        """Append a new, hash-chained entry. Returns the new entry's hash.

        This is the ONLY way entries enter the log. There is deliberately
        no `update` or `delete` method — Volume IX §2 requires the log to
        be append-only; a correction must be a new, linked entry, never
        an overwrite.
        """
        last = self._last_entry()
        prev_hash = last["entry_hash"] if last else GENESIS_HASH
        seq = (last["seq"] + 1) if last else 1

        entry = LogEntry(
            seq=seq,
            timestamp=datetime.now(timezone.utc).isoformat(),
            actor=actor,
            action=action,
            inputs=inputs or {},
            outputs=outputs or {},
            rationale=rationale,
            prev_hash=prev_hash,
        )
        # Hash covers everything except the hash field itself.
        payload = entry.to_dict()
        payload.pop("entry_hash")
        entry.entry_hash = _sha256(prev_hash + _canonical_json(payload))

        with open(self.path, "a", encoding="utf-8") as f:
            f.write(_canonical_json(entry.to_dict()) + "\n")

        return entry.entry_hash

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------
    def _iter_raw(self):
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)

    def _last_entry(self) -> Optional[dict]:
        last = None
        for entry in self._iter_raw():
            last = entry
        return last

    def entries(self) -> list[dict]:
        """Return all entries in order (read-only)."""
        return list(self._iter_raw())

    def find(self, **filters: Any) -> list[dict]:
        """Simple equality-filter query, e.g. log.find(actor='RiskGate')."""
        results = []
        for entry in self._iter_raw():
            if all(entry.get(k) == v for k, v in filters.items()):
                results.append(entry)
        return results

    # ------------------------------------------------------------------
    # Integrity
    # ------------------------------------------------------------------
    def verify_chain(self) -> tuple[bool, Optional[int]]:
        """Recompute every hash and confirm the chain is unbroken.

        Returns (True, None) if the log is intact, or (False, seq) with
        the sequence number of the first entry whose hash does not match
        — i.e. the first point of detected tampering.
        """
        expected_prev = GENESIS_HASH
        for entry in self._iter_raw():
            payload = dict(entry)
            stored_hash = payload.pop("entry_hash")
            if payload["prev_hash"] != expected_prev:
                return False, entry["seq"]
            recomputed = _sha256(expected_prev + _canonical_json(payload))
            if recomputed != stored_hash:
                return False, entry["seq"]
            expected_prev = stored_hash
        return True, None

    def __len__(self) -> int:
        return sum(1 for _ in self._iter_raw())
