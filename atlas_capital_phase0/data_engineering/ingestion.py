"""
Bybit Kline Ingestion -- Project Atlas Capital, Phase 0 / Phase 1
====================================================================
A minimal implementation of the "Data Ingestion Agent" role described
in Volume II Section 4.12 and the ingestion layer described in Volume
III Section 4.

Scope, deliberately narrow (per Volume II Section 7.1 / Volume X Phase
0): pull public candlestick ("kline") data for one instrument from
Bybit's public market-data endpoint. No API key, no authentication, and
no order/account/withdrawal capability exists anywhere in this module
-- it only ever reads data that is public to anyone on the internet.

Phase 1 addition: pagination support (fetch_raw_paginated), so more
than one page of history can be accumulated for a more statistically
meaningful research cycle (Volume IV Section 11.1 flags crypto's short
history as a real constraint -- this is the direct response to that).

IMPORTANT -- read before relying on this in production:
This module was written and unit-tested in a sandboxed environment with
no outbound internet access, against bundled sample data (see
tests/fixtures/) rather than the live Bybit API. The request/response
shape matches Bybit's public v5 kline endpoint as documented, but you
should smoke-test it against the live endpoint on a machine with real
network access before trusting it further (Volume VI Section 9 -- every
adapter should pass a conformance check against the real venue before
anything downstream relies on it).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import requests

from config import settings


class IngestionError(RuntimeError):
    """Raised when data cannot be safely ingested.

    Per Volume VI Section 8 ("Failure Handling"), this module fails
    toward inaction: if the API errors, rate-limits, or returns a
    malformed payload, it raises rather than returning partial or
    guessed data.
    """


@dataclass
class RawIngestionResult:
    """The unmodified API response, plus the metadata needed to store it
    immutably in the bronze layer (Volume III Section 3)."""
    symbol: str
    category: str
    interval: str
    raw_payload: dict
    fetched_at: str
    source: str = "bybit"


class BybitKlineIngestor:
    """Fetches public kline (candlestick) data from Bybit's v5 API.

    Deliberately venue-specific here (see Volume VI Section 2/3): a
    second venue would get its own ingestor implementing the same
    public methods (`fetch_raw`, `normalize`), so nothing above this
    module needs to change to add a second data source later.
    """

    def __init__(
        self,
        base_url: str = settings.BYBIT_KLINE_URL,
        max_retries: int = 3,
        backoff_seconds: float = 1.5,
        timeout_seconds: float = 10.0,
        session: Optional[requests.Session] = None,
    ):
        self.base_url = base_url
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()

    # ------------------------------------------------------------------
    def fetch_raw(
        self,
        symbol: str = settings.DEFAULT_SYMBOL,
        category: str = settings.DEFAULT_CATEGORY,
        interval: str = settings.DEFAULT_INTERVAL,
        limit: int = 200,
        end_time_ms: Optional[int] = None,
    ) -> RawIngestionResult:
        """Fetch one page of klines from the live API.

        `end_time_ms`, if given, asks the venue for bars ending at or
        before that timestamp -- this is what makes pagination backward
        through history possible (see fetch_raw_paginated below). Left
        as None, the venue returns the most recent bars.

        Retries with exponential backoff on transient errors. Raises
        IngestionError (never returns a guessed/partial result) if the
        API cannot be reached or returns a non-success status.
        """
        params = {
            "category": category,
            "symbol": symbol,
            "interval": interval,
            "limit": limit,
        }
        if end_time_ms is not None:
            params["end"] = end_time_ms

        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.get(
                    self.base_url, params=params, timeout=self.timeout_seconds
                )
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("retCode") != 0:
                    raise IngestionError(
                        f"Bybit API returned retCode={payload.get('retCode')}: "
                        f"{payload.get('retMsg')}"
                    )
                return RawIngestionResult(
                    symbol=symbol,
                    category=category,
                    interval=interval,
                    raw_payload=payload,
                    fetched_at=datetime.now(timezone.utc).isoformat(),
                )
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * attempt)  # simple backoff
                continue

        # Every retry failed -- fail loudly rather than proceed on stale
        # or absent data (Volume VI Section 8).
        raise IngestionError(
            f"Failed to fetch klines for {symbol} after {self.max_retries} "
            f"attempts: {last_error}"
        )

    # ------------------------------------------------------------------
    def fetch_raw_paginated(
        self,
        symbol: str = settings.DEFAULT_SYMBOL,
        category: str = settings.DEFAULT_CATEGORY,
        interval: str = settings.DEFAULT_INTERVAL,
        target_bars: int = 1000,
        page_limit: int = 200,
        max_pages: int = 20,
        inter_page_sleep_seconds: float = 0.2,
    ) -> list[RawIngestionResult]:
        """Walk backward through history, one page at a time, until
        `target_bars` bars have been accumulated (approximately -- pages
        can overlap slightly at the boundary, which merge_normalized
        below resolves by de-duplicating on timestamp) or `max_pages` is
        reached, whichever comes first.

        `max_pages` exists as a hard ceiling so a bug (or an
        unexpectedly short history for a new instrument) can't spin this
        into an unbounded loop of API calls -- fails toward stopping,
        not toward looping forever (Volume VI Section 8).

        Returns a list of RawIngestionResult, one per page, newest page
        first -- each is stored to the bronze layer independently by the
        caller before any merging happens (Volume III Section 3:
        immutable raw storage happens before transformation).
        """
        pages: list[RawIngestionResult] = []
        end_time_ms: Optional[int] = None
        accumulated = 0

        for _ in range(max_pages):
            page = self.fetch_raw(
                symbol=symbol, category=category, interval=interval,
                limit=page_limit, end_time_ms=end_time_ms,
            )
            rows = page.raw_payload.get("result", {}).get("list", [])
            if not rows:
                break  # venue has no more history to give us

            pages.append(page)
            accumulated += len(rows)

            # Bybit returns newest-first; the OLDEST row in this page
            # becomes our next page's end boundary, walking further back.
            oldest_ts_this_page = min(int(r[0]) for r in rows)
            end_time_ms = oldest_ts_this_page - 1

            if accumulated >= target_bars:
                break
            if inter_page_sleep_seconds:
                time.sleep(inter_page_sleep_seconds)  # be polite to a public, free endpoint

        return pages

    # ------------------------------------------------------------------
    @staticmethod
    def normalize(raw: RawIngestionResult) -> list[dict]:
        """Translate Bybit's venue-specific response into the canonical
        schema every downstream component (quality checks, storage,
        research) relies on -- the adapter-boundary translation required
        by Volume III Section 1.1 ("exchange-agnostic by construction").

        Bybit's kline list format (per entry): [start_ms, open, high,
        low, close, volume, turnover], newest-first.
        """
        klines = raw.raw_payload.get("result", {}).get("list", [])
        records = []
        for row in klines:
            try:
                start_ms, o, h, l, c, vol = row[0], row[1], row[2], row[3], row[4], row[5]
            except (IndexError, TypeError) as exc:
                raise IngestionError(f"Malformed kline row: {row!r}") from exc
            records.append(
                {
                    "timestamp": int(start_ms),
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": float(vol),
                    "symbol": raw.symbol,
                    "interval": raw.interval,
                    "source": raw.source,
                }
            )
        # Bybit returns newest-first; store oldest-first so downstream
        # gap/completeness checks can assume ascending time order.
        records.sort(key=lambda r: r["timestamp"])
        return records

    @staticmethod
    def merge_normalized(pages_of_records: list[list[dict]]) -> list[dict]:
        """Flatten multiple pages' worth of normalized records into one
        de-duplicated, ascending-time-ordered series.

        Pages fetched via fetch_raw_paginated can legitimately overlap
        by one bar at their boundary (the "end_time_ms - 1" adjustment
        is deliberately conservative); de-duplicating on timestamp here
        is what makes that safe rather than silently double-counting a
        bar (which would corrupt the completeness/gap check in
        quality.py).
        """
        by_timestamp: dict = {}
        for page in pages_of_records:
            for record in page:
                by_timestamp[record["timestamp"]] = record  # last write wins; pages are identical at overlap anyway
        return [by_timestamp[ts] for ts in sorted(by_timestamp.keys())]
