# Project Atlas Capital -- Phase 0

This is Phase 0 of the ten-volume blueprint: the "foundations" phase.
Per Volume X (Testing, Deployment & Rollout Plan), Phase 0 has exactly
two things in scope, and nothing else:

1. **Reliable data** -- pull public market data, check it for quality
   problems, and store it immutably and with version tracking.
2. **A permanent record book** -- a tamper-evident log of every action
   this system takes, and why.

**There is no trading logic here. No exchange account is connected.
No API key with trading or withdrawal permission exists anywhere in
this codebase.** That is intentional -- see Volume I and Volume X for
why Phase 0 is scoped this narrowly.

## What's in here

```
atlas_capital_phase0/
  config/settings.py          -- all tunable settings in one place, no secrets
  decision_log/log.py         -- hash-chained, append-only audit log (Volume IX Sec 2)
  data_engineering/
    ingestion.py               -- pulls public kline data from Bybit (Volume III Sec 4)
    quality.py                 -- schema / completeness / outlier checks (Volume III Sec 6)
    storage.py                 -- immutable bronze + versioned silver layers (Volume III Sec 7)
  scripts/
    run_ingestion.py           -- runs one full ingestion cycle end-to-end
    verify_log.py               -- checks the decision log hasn't been tampered with
  tests/                        -- unit tests for all of the above
  data/bronze/, data/silver/    -- created at runtime, holds the actual data files
  logs/decision_log.jsonl       -- created at runtime, the permanent record
```

## Setup

```bash
pip install -r requirements.txt
```

## Run the demo (works right now, no internet required)

```bash
python scripts/run_ingestion.py --offline-sample
```

This runs the entire pipeline -- fetch, store raw, check quality, store
validated, log every step -- using a bundled sample dataset
(`tests/fixtures/sample_klines.json`) instead of a live API call.

Then check the log is intact:

```bash
python scripts/verify_log.py
```

## Run the tests

```bash
python -m unittest discover -s tests -v
```

All 21 tests should pass. They cover: the decision log's hash-chain
integrity (including a test that proves tampering IS detected), the
data quality checks (schema, gaps, outliers, ordering), and storage
immutability (nothing is ever silently overwritten).

## Known limitation -- please read before trusting this against live data

This code was written and tested in a sandboxed environment **with no
outbound internet access** (its network requests to `api.bybit.com`
were blocked by the sandbox's own firewall/allowlist). That means:

- `data_engineering/ingestion.py`'s live-fetch path (`fetch_raw`,
  hitting the real Bybit API) has **not** been exercised against the
  real endpoint -- only against the bundled sample fixture, via the
  `--offline-sample` flag.
- The request/response shape it expects matches Bybit's public v5
  kline endpoint as documented, but you should run it once for real,
  on a machine with normal internet access, before relying on it:

  ```bash
  python scripts/run_ingestion.py --symbol BTCUSDT --interval 60
  ```

  and check the output looks sane (60 records, quality check passes,
  a silver CSV file appears in `data/silver/`).

This matches Volume VI Section 9's requirement that every adapter pass
a conformance check against the real venue before anything downstream
relies on it -- consider this codebase "conformance-pending" until
you've run that live smoke test yourself.

## What happens next (per Volume X)

Phase 0 is done, in the sense of "ready for your review," once:

- [ ] You've run the live smoke test above and it looks correct.
- [ ] You're comfortable with what the decision log records (open
      `logs/decision_log.jsonl` after a run and read a few entries --
      they're plain JSON, one per line).

After that, Phase 1 begins: actual research and strategy validation
(Volume IV), still with **zero live or paper capital at risk**. Nothing
in Phase 1 requires anything from this Phase 0 codebase except that the
data it produces is trustworthy -- which is exactly what the tests
above are checking.

## A note on scope

This is a minimum, working slice -- not the full Volume III / Volume
IX architecture. It deliberately skips things like cloud deployment,
the full event bus, multi-source redundancy, and the complete
observability stack (Volume VII), because Volume II Section 7 and
Volume VII Section 11 both argue against building that infrastructure
before there's anything real for it to protect. Those come later, in
proportion to how much is actually at stake.

---

## Phase 1 -- Research & Validation (added after Phase 0 was confirmed working)

Per Volume X Section 3.2, Phase 1 is research and statistical validation
only -- still **zero live or paper capital at risk**. It runs entirely
on the silver-layer data Phase 0 already produces.

```
research/
  hypothesis.py   -- the one example hypothesis this ships with (mean reversion)
  features.py     -- turns price data into a signal (no lookahead, see tests)
  backtest.py     -- cost-inclusive backtest engine, benchmark comparison
  validation.py   -- in-sample parameter selection, out-of-sample test,
                      Bonferroni-corrected bootstrap significance test
  dossier.py      -- writes the evidence package (JSON + Markdown)
  dossiers/        -- created at runtime, one dossier per research cycle
scripts/
  run_research_cycle.py  -- runs one full cycle end to end
```

### Run it

```bash
python scripts/run_research_cycle.py --symbol BTCUSDT
```

This sweeps 6 parameter variants of a short-term mean-reversion signal,
selects the best one using **only** the first ~70% of the data
(in-sample), tests it **once** against the remaining ~30% (out-of-sample),
and writes a dossier under `research/dossiers/` with a plain PASS / FAIL
/ INSUFFICIENT_DATA verdict and the full reasoning behind it.

### Read the verdict honestly

With only the small amount of data Phase 0 has pulled so far, you will
most likely see **INSUFFICIENT_DATA** rather than PASS or FAIL -- and
that is the correct, honest output, not a bug. Volume IV Section 11.1
flags exactly this: crypto markets have a short history, and a real
verdict needs more independent trades than a few days of hourly bars
can produce. To get a more meaningful read:

1. Let `run_ingestion.py` accumulate more history over time (each run
   fetches the latest ~200 bars), or extend it to backfill further back.
2. Re-run `run_research_cycle.py` once there is materially more data.
3. Treat PASS as "worth a capped live pilot eventually, after Volumes
   IV/V/IX are ratified" (Volume X Section 3.4) -- never as "ready to
   trade now." Nothing in this codebase places a real trade.

### Known simplifications (intentional, see comments in the code)

- One position at a time, fixed holding period -- real position sizing
  and portfolio-level risk belong to Volume V, later.
- Bonferroni correction for multiple testing, not the full deflated
  Sharpe ratio / probability-of-backtest-overfitting math Volume IV
  Section 5 describes -- this is a conservative, honest approximation,
  not a shortcut that overstates confidence.
- Flat basis-point transaction costs, not a liquidity-depth-aware cost
  model -- upgrade this once real order size is at stake (Volume III).

### Tests

```bash
python -m unittest discover -s tests -v
```

43 tests should pass, covering: no-lookahead guarantees in the feature
calculation, cost-adjusted backtest math, the bootstrap significance
test's behavior on known-positive/known-negative synthetic data, proof
that parameter selection never peeks at out-of-sample data, and dossier
generation/idempotency.

---

## Historical backfill (added to address "not enough data" verdicts)

`run_ingestion.py` only pulls the most recent ~200 bars. To get enough
history for a real research verdict, use the backfill script instead:

```bash
# Offline demo (no internet needed) -- simulates 3 pages from the sample fixture:
python scripts/backfill_history.py --offline-sample

# Live -- walks backward through real history until it has ~1000 bars:
python scripts/backfill_history.py --symbol BTCUSDT --interval 60 --target-bars 1000
```

This fetches multiple pages (walking backward in time), stores every
page immutably in the bronze layer, merges and de-duplicates them into
one ordered series, quality-checks the **whole merged series** (so a
gap spanning a page boundary is still caught), and writes one larger
silver dataset. Re-run `scripts/run_research_cycle.py` afterward -- it
automatically picks up the newest (largest) silver file.

Even 1000 hourly bars is only about six weeks of history. Volume IV
Section 11.1's point stands: treat any verdict as provisional relative
to how much genuine regime diversity the backfilled window actually
covers, not just its bar count.

Tests for the pagination and merge logic (mocked, no network required)
are in `tests/test_ingestion_pagination.py` -- 7 additional tests,
50 total across the whole project.
