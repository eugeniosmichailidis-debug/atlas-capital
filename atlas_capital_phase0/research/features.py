"""
Feature engineering -- Project Atlas Capital, Phase 1
========================================================
Rolling z-score of closing price, and the two signals derived from it
(Volume IV Section 2, Stage 2 "Feature engineering & modeling"):

  - compute_zscore_signal: mean-reversion. Bets that an extreme move
    partially reverts (see hypothesis.py MEAN_REVERSION_HYPOTHESIS).
  - compute_momentum_signal: continuation. Bets that an extreme move
    keeps going in the same direction for a few more bars before it
    reverts (see hypothesis.py MOMENTUM_HYPOTHESIS). This is the
    directional OPPOSITE of the mean-reversion signal applied to the
    exact same underlying z-score -- deliberately so, to keep the two
    hypotheses' param grids directly comparable under the shared
    multiple-testing correction (see run_research_cycle.py).

Kept dependency-light (no pandas/numpy requirement) so this runs
anywhere Phase 0 already runs.
"""
from __future__ import annotations

import statistics


def _rolling_zscore(closes, i: int, lookback: int) -> float | None:
    """z-score of closes[i] against the trailing `lookback` bars, using
    only data up to and including bar i -- no lookahead. Returns None
    if the trailing window has zero variance (flat prices)."""
    window = closes[i - lookback:i]
    mean = statistics.mean(window)
    stdev = statistics.pstdev(window)
    if stdev == 0:
        return None
    return (closes[i] - mean) / stdev


def compute_zscore_signal(closes, lookback: int, entry_threshold: float, hold_bars: int):
    """Mean-reversion signal: if |z| > entry_threshold and we are flat,
    opens a position betting on reversion (short if z > 0, long if
    z < 0). Held for exactly `hold_bars` bars, one position at a time
    (Phase 1 keeps this simple -- see README "known simplifications").

    Returns a list of trade dicts: {entry_index, exit_index, direction,
    entry_price, exit_price, z_at_entry}.
    """
    if lookback < 2:
        raise ValueError("lookback must be >= 2")
    if hold_bars < 1:
        raise ValueError("hold_bars must be >= 1")

    trades = []
    i = lookback
    n = len(closes)
    while i < n:
        z = _rolling_zscore(closes, i, lookback)
        if z is None:
            i += 1
            continue

        if abs(z) > entry_threshold:
            exit_index = i + hold_bars
            if exit_index >= n:
                break  # not enough bars left to complete the hold; stop
            direction = "short" if z > 0 else "long"  # betting on reversion
            trades.append(
                {
                    "entry_index": i,
                    "exit_index": exit_index,
                    "direction": direction,
                    "entry_price": closes[i],
                    "exit_price": closes[exit_index],
                    "z_at_entry": z,
                }
            )
            i = exit_index + 1  # no overlapping positions
        else:
            i += 1

    return trades


def compute_momentum_signal(closes, lookback: int, entry_threshold: float, hold_bars: int):
    """Momentum/continuation signal: same rolling z-score as
    compute_zscore_signal, but the OPPOSITE trade direction -- betting
    the move continues rather than reverts (long if z > 0, short if
    z < 0). See hypothesis.py MOMENTUM_HYPOTHESIS for the structural
    rationale, documented before this was ever run against real data.

    Returns a list of trade dicts in the same shape as
    compute_zscore_signal, so both feed the same backtest/validation
    pipeline unchanged.
    """
    if lookback < 2:
        raise ValueError("lookback must be >= 2")
    if hold_bars < 1:
        raise ValueError("hold_bars must be >= 1")

    trades = []
    i = lookback
    n = len(closes)
    while i < n:
        z = _rolling_zscore(closes, i, lookback)
        if z is None:
            i += 1
            continue

        if abs(z) > entry_threshold:
            exit_index = i + hold_bars
            if exit_index >= n:
                break
            direction = "long" if z > 0 else "short"  # betting on continuation
            trades.append(
                {
                    "entry_index": i,
                    "exit_index": exit_index,
                    "direction": direction,
                    "entry_price": closes[i],
                    "exit_price": closes[exit_index],
                    "z_at_entry": z,
                }
            )
            i = exit_index + 1
        else:
            i += 1

    return trades
