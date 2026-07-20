"""
Statistical validation -- Project Atlas Capital, Phase 1
============================================================
A minimal, honest implementation of Volume IV Section 5 ("Statistical
Validation Framework"): parameter selection happens ONLY on in-sample
data, the held-out out-of-sample segment is touched exactly once with
the already-selected parameters, and the significance threshold is
corrected for the number of parameter variants that were tried
(Bonferroni correction -- a simple, conservative stand-in for the
deflated-Sharpe-ratio approach Volume IV Section 5 describes; upgrading
to a proper deflated Sharpe / PBO estimate is flagged as future work,
not silently skipped -- see README).

This module also enforces a minimum out-of-sample trade count before
issuing any PASS/FAIL verdict at all. With Phase 1's small data volumes
(Volume IV Section 11.1: crypto's short history), "not enough evidence
yet" is a valid, honest, and expected outcome -- and is reported as
such rather than forced into a pass or fail.

`family_size` (added alongside multi-instrument research cycles):
testing the SAME hypothesis across several instruments in one research
session is itself a form of multiple testing -- if you try 6 parameter
variants on each of 2 symbols, that's 12 independent looks at the data,
not 6. `family_size` lets the caller fold the number of instruments (or
any other parallel "family" of tests run together) into the same
Bonferroni correction, so choosing which symbol "worked" isn't a hidden
free parameter (Volume IV Section 5).
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field

from .backtest import BacktestEngine, BacktestResult


@dataclass
class ValidationResult:
    verdict: str  # "PASS", "FAIL", or "INSUFFICIENT_DATA"
    selected_params: dict
    n_variants_tested: int
    alpha_requested: float
    alpha_corrected: float  # after Bonferroni correction for n_variants_tested * family_size
    p_value: float | None
    in_sample_result: BacktestResult
    out_of_sample_result: BacktestResult
    min_trades_required: int
    notes: list = field(default_factory=list)


class StatisticalValidator:
    def __init__(
        self,
        fee_bps: float = 5.0,
        slippage_bps: float = 5.0,
        alpha: float = 0.05,
        min_oos_trades: int = 10,
        n_bootstrap: int = 2000,
        random_seed: int | None = 1337,
    ):
        self.engine = BacktestEngine(fee_bps=fee_bps, slippage_bps=slippage_bps)
        self.alpha = alpha
        self.min_oos_trades = min_oos_trades
        self.n_bootstrap = n_bootstrap
        self.random_seed = random_seed

    @staticmethod
    def bootstrap_p_value(trade_returns: list, n_bootstrap: int, seed: int | None) -> float:
        """One-sided bootstrap p-value for H0: mean(trade_returns) <= 0.
        Returns the fraction of bootstrap resample means that are <= 0.
        A LOW p-value is evidence the true mean is > 0."""
        if len(trade_returns) == 0:
            return 1.0
        rng = random.Random(seed)
        n = len(trade_returns)
        count_le_zero = 0
        for _ in range(n_bootstrap):
            sample = [trade_returns[rng.randrange(n)] for _ in range(n)]
            if statistics.mean(sample) <= 0:
                count_le_zero += 1
        return count_le_zero / n_bootstrap

    def validate(
        self,
        trades_by_params: dict,
        closes: list,
        split_index: int,
        lookback_start: int,
        family_size: int = 1,
    ) -> ValidationResult:
        """`trades_by_params` maps a params-dict-as-tuple -> list of trade
        dicts (from features.compute_zscore_signal) for that parameter set,
        computed over the FULL series. This method does the in-sample
        selection and out-of-sample evaluation split itself, so signal
        generation only needs to happen once per parameter set.

        `family_size` is the number of other parallel tests (e.g. other
        instruments) run in the same research session alongside this one
        -- it multiplies into the Bonferroni divisor so the correction
        stays honest across the whole session, not just within one
        instrument's parameter sweep.
        """
        n_variants = len(trades_by_params)
        if n_variants == 0:
            raise ValueError("trades_by_params must contain at least one parameter set")
        if family_size < 1:
            raise ValueError("family_size must be >= 1")

        total_tests = n_variants * family_size
        notes = []

        # ---- Step 1: select best parameter set using IN-SAMPLE data only ----
        best_params = None
        best_is_result = None
        best_score = float("-inf")
        for params, trades in trades_by_params.items():
            is_result = self.engine.run(trades, closes, lookback_start, split_index)
            # Selection criterion: in-sample sharpe_like, but require at
            # least a couple of trades so a lucky single trade can't win.
            score = is_result.sharpe_like if is_result.n_trades >= 2 else float("-inf")
            if score > best_score:
                best_score = score
                best_params = params
                best_is_result = is_result

        if best_is_result is None or best_is_result.n_trades < 2:
            notes.append("No parameter variant produced enough in-sample trades to select from.")
            empty = BacktestResult(0, [], 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            return ValidationResult(
                verdict="INSUFFICIENT_DATA",
                selected_params=dict(best_params) if best_params else {},
                n_variants_tested=n_variants,
                alpha_requested=self.alpha,
                alpha_corrected=self.alpha / total_tests,
                p_value=None,
                in_sample_result=best_is_result or empty,
                out_of_sample_result=empty,
                min_trades_required=self.min_oos_trades,
                notes=notes,
            )

        # ---- Step 2: evaluate the SELECTED parameter set on out-of-sample data ----
        oos_trades = trades_by_params[best_params]
        oos_result = self.engine.run(oos_trades, closes, split_index, len(closes))

        alpha_corrected = self.alpha / total_tests
        if family_size > 1:
            notes.append(
                f"Bonferroni-corrected alpha = {self.alpha} / ({n_variants} variants x "
                f"{family_size} parallel tests (symbols x hypotheses) = {total_tests}) = {alpha_corrected:.5f}."
            )
        else:
            notes.append(
                f"Bonferroni-corrected alpha = {self.alpha} / {n_variants} variants tested "
                f"= {alpha_corrected:.5f}."
            )

        if oos_result.n_trades < self.min_oos_trades:
            notes.append(
                f"Only {oos_result.n_trades} out-of-sample trade(s) generated; "
                f"{self.min_oos_trades} required for a statistically meaningful verdict "
                f"(Volume IV Section 5, minimum track record length). Treat as inconclusive, "
                f"not as a pass or fail."
            )
            return ValidationResult(
                verdict="INSUFFICIENT_DATA",
                selected_params=dict(best_params),
                n_variants_tested=n_variants,
                alpha_requested=self.alpha,
                alpha_corrected=alpha_corrected,
                p_value=None,
                in_sample_result=best_is_result,
                out_of_sample_result=oos_result,
                min_trades_required=self.min_oos_trades,
                notes=notes,
            )

        p_value = self.bootstrap_p_value(oos_result.trade_returns, self.n_bootstrap, self.random_seed)
        passes_significance = p_value < alpha_corrected
        passes_cost_margin = oos_result.mean_trade_return > 0  # already net of costs (Volume IV Section 7)

        if passes_significance and passes_cost_margin:
            verdict = "PASS"
        else:
            verdict = "FAIL"
            if not passes_significance:
                notes.append(f"p-value {p_value:.4f} does not clear corrected alpha {alpha_corrected:.5f}.")
            if not passes_cost_margin:
                notes.append("Out-of-sample mean trade return is not positive net of costs.")

        return ValidationResult(
            verdict=verdict,
            selected_params=dict(best_params),
            n_variants_tested=n_variants,
            alpha_requested=self.alpha,
            alpha_corrected=alpha_corrected,
            p_value=p_value,
            in_sample_result=best_is_result,
            out_of_sample_result=oos_result,
            min_trades_required=self.min_oos_trades,
            notes=notes,
        )
