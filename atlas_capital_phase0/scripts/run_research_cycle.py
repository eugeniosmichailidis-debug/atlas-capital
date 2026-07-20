#!/usr/bin/env python3
"""
Run one Phase 1 research cycle end to end.

Loads the most recent silver-layer dataset for one or more symbols
(produced by Phase 0's run_ingestion.py / backfill_history.py), and for
EACH symbol tests EACH registered hypothesis: sweeps a small grid of
parameters, selects the best on in-sample data only, evaluates the
selection once on held-out out-of-sample data, writes a strategy
dossier, and logs every stage to the same permanent decision log Phase
0 uses.

Multi-symbol / multi-hypothesis note (Volume IV Section 5): testing the
same or different hypotheses across several instruments in one session
is itself a form of multiple testing. The significance threshold is
corrected across ALL (symbol, hypothesis) combinations tested together
in the run -- variants x symbols x hypotheses -- so neither a lucky
symbol nor a lucky hypothesis can sneak through on an uncorrected,
narrower alpha. See research/hypothesis.py for why a second hypothesis
was added without this becoming "backtest theater".

Usage
-----
    python scripts/run_research_cycle.py --symbol BTCUSDT
    python scripts/run_research_cycle.py --symbols BTCUSDT,ETHUSDT

Requires at least one silver CSV for each requested symbol to already
exist -- run scripts/run_ingestion.py or scripts/backfill_history.py
first (offline or live).
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings
from decision_log import DecisionLog
from research import (
    MEAN_REVERSION_HYPOTHESIS,
    MOMENTUM_HYPOTHESIS,
    compute_zscore_signal,
    compute_momentum_signal,
    StatisticalValidator,
    DossierBuilder,
)

# The parameter grid every hypothesis sweeps. Keep this list itself as
# the single source of truth for "how many variants were tried" -- the
# dossier's multiple-testing correction is only honest if this list is
# not quietly changed after the fact once results are seen.
PARAM_GRID = [
    {"lookback": 10, "entry_threshold": 1.5, "hold_bars": 3},
    {"lookback": 10, "entry_threshold": 2.0, "hold_bars": 3},
    {"lookback": 20, "entry_threshold": 1.5, "hold_bars": 5},
    {"lookback": 20, "entry_threshold": 2.0, "hold_bars": 5},
    {"lookback": 30, "entry_threshold": 2.0, "hold_bars": 8},
    {"lookback": 30, "entry_threshold": 2.5, "hold_bars": 8},
]

# Every hypothesis this research cycle tests, paired with the signal
# function that implements it. Adding an entry here automatically folds
# it into the shared multiple-testing correction below (family_size) --
# there is no way to add a hypothesis "for free".
HYPOTHESES = [
    (MEAN_REVERSION_HYPOTHESIS, compute_zscore_signal),
    (MOMENTUM_HYPOTHESIS, compute_momentum_signal),
]


def load_latest_silver(symbol: str) -> tuple[str, list]:
    pattern = os.path.join(settings.SILVER_DIR, f"{symbol}_*.csv")
    candidates = sorted(glob.glob(pattern), key=os.path.getmtime)
    if not candidates:
        raise SystemExit(
            f"No silver-layer data found for {symbol} in {settings.SILVER_DIR}. "
            f"Run scripts/run_ingestion.py or scripts/backfill_history.py first."
        )
    path = candidates[-1]
    closes = []
    with open(path, "r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            closes.append(float(row["close"]))
    return path, closes


def run_one(symbol: str, hypothesis, signal_fn, family_size: int, log: DecisionLog, args) -> str:
    """Runs the full research cycle for one (symbol, hypothesis) pair. Returns the verdict string."""
    print(f"--- symbol={symbol}  hypothesis={hypothesis.name} ---")

    log.append(
        actor="ResearchAgent",
        action="propose_hypothesis",
        inputs={"symbol": symbol},
        outputs={"hypothesis": hypothesis.name, "mechanism": hypothesis.mechanism},
        rationale="Structural/behavioral rationale documented per Volume IV Section 3 "
                  "before any data is examined.",
    )

    silver_path, closes = load_latest_silver(symbol)
    print(f"1. Loaded {len(closes)} bars from {silver_path}")
    if len(closes) < 60:
        print(f"   WARNING: only {len(closes)} bars available. Volume IV Section 11.1 flags "
              f"crypto's short history as a real constraint -- treat any verdict below as "
              f"provisional, not a real green light, until more history has accumulated.")

    trades_by_params = {}
    for params in PARAM_GRID:
        trades = signal_fn(
            closes,
            lookback=params["lookback"],
            entry_threshold=params["entry_threshold"],
            hold_bars=params["hold_bars"],
        )
        trades_by_params[tuple(sorted(params.items()))] = trades
    lookback_start = max(p["lookback"] for p in PARAM_GRID)
    split_index = lookback_start + (len(closes) - lookback_start) * 7 // 10  # ~70/30 split

    log.append(
        actor="QuantitativeResearchAgent",
        action="parameter_sweep",
        inputs={"symbol": symbol, "hypothesis": hypothesis.name, "n_bars": len(closes)},
        outputs={"n_variants": len(PARAM_GRID), "params_grid": PARAM_GRID, "split_index": split_index,
                 "family_size": family_size},
        rationale="Volume IV Section 5: every variant explored (and every symbol/hypothesis "
                  "combination tested alongside it) must be counted for the multiple-testing "
                  "correction applied later.",
    )
    print(f"2. Swept {len(PARAM_GRID)} parameter variants; in-sample/out-of-sample split at bar {split_index}.")

    validator = StatisticalValidator(alpha=args.alpha, min_oos_trades=args.min_oos_trades)
    result = validator.validate(trades_by_params, closes, split_index, lookback_start, family_size=family_size)

    log.append(
        actor="ValidationSimulationAgent",
        action="out_of_sample_validation",
        inputs={"selected_params": result.selected_params, "n_variants_tested": result.n_variants_tested,
                "family_size": family_size},
        outputs={
            "verdict": result.verdict,
            "p_value": result.p_value,
            "alpha_corrected": result.alpha_corrected,
            "oos_trades": result.out_of_sample_result.n_trades,
        },
        rationale="Held-out data touched exactly once, after parameter selection, per "
                  "Volume IV Section 5.1.",
    )
    print(f"3. Selected params: {result.selected_params}")
    print(f"4. In-sample: {result.in_sample_result.n_trades} trades, "
          f"mean return {result.in_sample_result.mean_trade_return:.4%}")
    print(f"5. Out-of-sample: {result.out_of_sample_result.n_trades} trades, "
          f"mean return {result.out_of_sample_result.mean_trade_return:.4%}, "
          f"p-value={result.p_value}")
    print(f"\n   >>> VERDICT: {result.verdict} <<<")
    for note in result.notes:
        print(f"       - {note}")

    builder = DossierBuilder(os.path.join(settings.BASE_DIR, "research", "dossiers"))
    record = builder.build(
        hypothesis=hypothesis,
        symbol=symbol,
        params_swept=PARAM_GRID,
        validation_result=result,
        source_silver_path=silver_path,
    )
    log.append(
        actor="ValidationSimulationAgent",
        action="write_dossier",
        inputs={"dossier_id": record["dossier_id"]},
        outputs={"json_path": record["_json_path"], "md_path": record["_md_path"], "verdict": result.verdict},
        rationale="Volume IV Section 10: full evidence package retained regardless of verdict.",
    )
    print(f"\n6. Wrote dossier: {record['_md_path']}\n")
    return result.verdict


def main():
    parser = argparse.ArgumentParser(description="Project Atlas Capital -- Phase 1 research cycle")
    parser.add_argument("--symbol", default=None, help="Single symbol (shorthand for --symbols SYMBOL).")
    parser.add_argument("--symbols", default=None,
                         help="Comma-separated symbols to test together, e.g. BTCUSDT,ETHUSDT. "
                              "The Bonferroni correction is applied jointly across all of them "
                              "AND across all registered hypotheses.")
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--min-oos-trades", type=int, default=10)
    args = parser.parse_args()

    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    elif args.symbol:
        symbols = [args.symbol]
    else:
        symbols = [settings.DEFAULT_SYMBOL]

    family_size = len(symbols) * len(HYPOTHESES)
    log = DecisionLog(settings.DECISION_LOG_PATH)

    print("=== Project Atlas Capital -- Phase 1 research cycle ===")
    print(f"symbols={symbols}  hypotheses={[h.name for h, _ in HYPOTHESES]}  family_size={family_size}\n")

    verdicts = {}
    for symbol in symbols:
        for hypothesis, signal_fn in HYPOTHESES:
            verdicts[(symbol, hypothesis.name)] = run_one(symbol, hypothesis, signal_fn, family_size, log, args)

    ok, bad_seq = log.verify_chain()
    print(f"Decision log integrity check: {'OK' if ok else f'BROKEN at seq={bad_seq}'} ({len(log)} total entries)")
    print("\n--- Summary ---")
    for (symbol, hyp_name), verdict in verdicts.items():
        print(f"  {symbol} / {hyp_name}: {verdict}")


if __name__ == "__main__":
    main()
