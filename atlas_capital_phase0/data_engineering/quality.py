"""
Data Quality Checks -- Project Atlas Capital, Phase 0
========================================================
A minimal implementation of the "Data Quality & Point-in-Time Integrity
Agent" described in Volume II Section 4.12 and the quality gate
described in Volume III Section 6.

Per Volume III Section 6: "A dataset that fails any check is
quarantined, never silently included with a caveat." This module never
mutates or "fixes" bad data -- it only classifies it. The caller (see
scripts/run_ingestion.py) decides what happens to quarantined data, but
the default behavior is: it does not reach the silver (validated) layer.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from config import settings


@dataclass
class QualityReport:
    passed: bool
    issues: list = field(default_factory=list)
    checked_records: int = 0

    def summary(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        return f"[{status}] {self.checked_records} records checked, {len(self.issues)} issue(s)"


class DataQualityChecker:
    """Runs the Volume III Section 6 quality gate against normalized records."""

    def __init__(
        self,
        required_fields=None,
        max_gap_multiple: float = None,
        outlier_z_threshold: float = None,
        outlier_window_bars: int = None,
    ):
        self.required_fields = required_fields if required_fields is not None else settings.REQUIRED_FIELDS
        self.max_gap_multiple = max_gap_multiple if max_gap_multiple is not None else settings.MAX_ALLOWED_GAP_MULTIPLE
        self.outlier_z_threshold = outlier_z_threshold if outlier_z_threshold is not None else settings.OUTLIER_Z_THRESHOLD
        self.outlier_window_bars = (
            outlier_window_bars if outlier_window_bars is not None else settings.OUTLIER_WINDOW_BARS
        )

    def run(self, records, expected_interval_seconds: int) -> QualityReport:
        issues = []

        issues += self._check_schema(records)
        issues += self._check_completeness(records, expected_interval_seconds)
        issues += self._check_outliers(records)
        issues += self._check_monotonic_time(records)

        return QualityReport(
            passed=(len(issues) == 0),
            issues=issues,
            checked_records=len(records),
        )

    # ------------------------------------------------------------------
    def _check_schema(self, records):
        """Every record must contain every required field, non-null."""
        issues = []
        for i, r in enumerate(records):
            missing = [f for f in self.required_fields if f not in r or r[f] is None]
            if missing:
                issues.append(f"record[{i}] missing required field(s): {missing}")
        return issues

    def _check_completeness(self, records, expected_interval_seconds: int):
        """Flag gaps in the time series larger than the allowed multiple
        of the expected bar interval (Volume III Section 6, 'Completeness')."""
        issues = []
        if len(records) < 2:
            return issues
        expected_ms = expected_interval_seconds * 1000
        max_gap_ms = expected_ms * self.max_gap_multiple
        for i in range(1, len(records)):
            gap = records[i]["timestamp"] - records[i - 1]["timestamp"]
            if gap <= 0:
                issues.append(f"non-increasing timestamp between record[{i-1}] and record[{i}]")
            elif gap > max_gap_ms:
                issues.append(
                    f"gap of {gap/1000:.0f}s between record[{i-1}] and record[{i}] "
                    f"exceeds allowed {max_gap_ms/1000:.0f}s"
                )
        return issues

    def _check_outliers(self, records):
        """Flag close prices with an implausible 'modified z-score' vs.
        a LOCAL neighborhood of nearby bars (Volume III Section 6,
        'Outlier / spike detection').

        Uses a rolling local window rather than one global median/MAD
        across the whole batch. This matters once a batch spans many
        days (e.g. a historical backfill): a genuine, gradual price
        trend will legitimately sit far from the *global* median near
        either end of the batch, which a global check would misflag as
        a wall of "bad prints". Comparing each bar to its own nearby
        neighborhood instead tracks the trend and only flags bars that
        are actually anomalous relative to what's happening around
        them -- a real spike/bad print still stands out locally.

        Uses median + median-absolute-deviation (MAD) rather than
        mean/standard-deviation on purpose: a single extreme outlier
        drags the mean and stdev along with it, which can mask exactly
        the bad print this check is meant to catch. Median and MAD are
        far more robust to a single dominant bad print.

        Records missing a 'close' field are skipped here -- that is
        already caught, separately, by the schema check above.
        """
        issues = []
        indexed_closes = [(i, r.get("close")) for i, r in enumerate(records) if r.get("close") is not None]
        if len(indexed_closes) < 5:
            return issues

        half_window = max(2, self.outlier_window_bars // 2)
        n = len(indexed_closes)

        for pos in range(n):
            i, close = indexed_closes[pos]
            lo = max(0, pos - half_window)
            hi = min(n, pos + half_window + 1)
            neighborhood = [c for _, c in indexed_closes[lo:hi]]

            median = statistics.median(neighborhood)
            abs_devs = [abs(c - median) for c in neighborhood]
            mad = statistics.median(abs_devs)

            if mad > 0:
                modified_z = 0.6745 * abs(close - median) / mad
                if modified_z > self.outlier_z_threshold:
                    issues.append(
                        f"record[{i}] close={close} has modified z-score {modified_z:.1f} "
                        f"vs. its local neighborhood (over {self.outlier_z_threshold}) -- possible bad print"
                    )
            if close <= 0:
                issues.append(f"record[{i}] has non-positive close price")

        for i, r in enumerate(records):
            open_ = r.get("open")
            if open_ is not None and open_ <= 0:
                issues.append(f"record[{i}] has non-positive open price")

        return issues

    def _check_monotonic_time(self, records):
        """Redundant, cheap sanity check independent of the gap check
        above -- catches out-of-order records even when gaps look fine."""
        issues = []
        timestamps = [r["timestamp"] for r in records if "timestamp" in r]
        if timestamps != sorted(timestamps):
            issues.append("records are not sorted in ascending time order")
        return issues
