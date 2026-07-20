"""
Hypothesis specification -- Project Atlas Capital, Phase 1
==============================================================
Implements the hypothesis standard from Volume IV Section 3: every
hypothesis must state its mechanism, expected persistence, the
disconfirming evidence that would falsify it, and its intended scope
-- BEFORE the data is examined.

This module originally shipped with exactly one example hypothesis, on
purpose: Phase 1's first job was proving the research pipeline's
mechanics work end to end, not maximizing the number of ideas tested
(Volume I Core Principle 4; the "backtest theater" warning in Volume IV
Section 11.2 -- quality of process over quantity of ideas).

A second hypothesis (MOMENTUM_HYPOTHESIS) was added once that pipeline
was proven live, end to end, against real data, over multiple
automated daily cycles. Adding it is NOT the "keep trying things until
one works" pattern Volume IV warns against, because:
  1. Its mechanism is written here, in full, before it was ever run
     against real held-out data (this is that documentation).
  2. run_research_cycle.py folds it into the SAME Bonferroni correction
     as the multi-symbol case (family_size), so testing two hypotheses
     costs exactly as much significance budget as testing two symbols
     did -- nothing is tested for free.
  3. It is structurally distinct from mean-reversion, not a re-tuned
     variant of it -- it bets the opposite direction on the same
     underlying signal (see features.py), which is the cleanest
     possible test of "does this market continue or revert" rather
     than a search for whichever direction happened to work.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Hypothesis:
    name: str
    mechanism: str
    expected_persistence: str
    disconfirming_evidence: str
    universe_scope: str


MEAN_REVERSION_HYPOTHESIS = Hypothesis(
    name="short_term_mean_reversion",
    mechanism=(
        "After a sharp, short-window price move in a leveraged perpetual "
        "futures market, forced liquidations and momentum-chasing order "
        "flow can push price beyond a level supported by resting liquidity. "
        "Once the forcing flow is exhausted, price tends to partially revert "
        "toward the recent local mean as liquidity providers step back in."
    ),
    expected_persistence=(
        "Likely to decay as more capital specifically targets this pattern; "
        "treated as a candidate for ongoing decay monitoring (Volume VIII "
        "Section 3) rather than a permanent edge."
    ),
    disconfirming_evidence=(
        "If the strategy's out-of-sample return is not statistically "
        "distinguishable from zero after transaction costs and after "
        "multiple-testing correction, the hypothesis is rejected for this "
        "instrument/timeframe -- not patched with a different parameter "
        "and silently retested on the same held-out data."
    ),
    universe_scope=(
        "Intended for liquid perpetual futures on major instruments (e.g. "
        "BTCUSDT) at intraday timeframes. Not assumed to apply to illiquid "
        "instruments, spot markets, or multi-day holding periods."
    ),
)


MOMENTUM_HYPOTHESIS = Hypothesis(
    name="short_term_momentum_continuation",
    mechanism=(
        "A sharp, short-window price move in a leveraged perpetual futures "
        "market is often driven by informed order flow or a cascading "
        "liquidation chain that has not fully exhausted itself within a "
        "single bar. In the immediate following bars, the same forcing flow "
        "(further liquidations being triggered, or the informed flow "
        "continuing to work a larger order) can push price further in the "
        "SAME direction before any reversion begins -- the opposite bet to "
        "MEAN_REVERSION_HYPOTHESIS on the same underlying trigger."
    ),
    expected_persistence=(
        "Expected to be even more fragile than mean-reversion if it exists "
        "at all: continuation effects driven by liquidation cascades are "
        "exactly the kind of pattern that gets arbitraged away fastest once "
        "detected, and are highly sensitive to the exact hold period. "
        "Treated as a decay-monitoring candidate (Volume VIII Section 3), "
        "not a permanent edge, if it ever passes validation."
    ),
    disconfirming_evidence=(
        "If the strategy's out-of-sample return is not statistically "
        "distinguishable from zero after transaction costs and after "
        "multiple-testing correction (now covering both hypotheses and "
        "both instruments together), the hypothesis is rejected for this "
        "instrument/timeframe -- not patched and silently retested."
    ),
    universe_scope=(
        "Same scope as MEAN_REVERSION_HYPOTHESIS: liquid perpetual futures "
        "on major instruments at intraday timeframes. The two hypotheses "
        "are evaluated on the exact same data so their results are directly "
        "comparable."
    ),
)
