"""
Backtest engine -- Project Atlas Capital, Phase 1
====================================================
Implements the cost-inclusive backtesting standard from Volume IV
Section 4, scoped to what Phase 1 needs: per-trade cost modeling,
a benchmark comparison, and basic performance metrics. Walk-forward
in-sample/out-of-sample splitting lives in validation.py, one layer up,
so this engine can be reused for both segments.

Known simplification (see README): fees and slippage are modeled as a
flat basis-point cost per side, not a liquidity-depth-aware function of
order size (that upgrade belongs to Volume III's market-data-driven
cost model once there's real capital and order size to justify it --
Volume IV Section 11.3 and Volume II Section 7 both argue against
building that before it's needed).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field


@dataclass
class BacktestResult:
    n_trades: int
    trade_returns: list  # per-trade net return, as a fraction (0.01 = 1%)
    total_return: float
    mean_trade_return: float
    win_rate: float
    sharpe_like: float  # mean/stdev of trade returns; NOT annualized (Phase 1 scope)
    max_drawdown: float
    benchmark_return: float  # buy-and-hold over the same bar range


class BacktestEngine:
    def __init__(self, fee_bps: float = 5.0, slippage_bps: float = 5.0):
        """fee_bps / slippage_bps are PER SIDE, in basis points (1 bps = 0.0001).
        A round-trip trade therefore pays roughly 2 * (fee_bps + slippage_bps)."""
        self.fee_bps = fee_bps
        self.slippage_bps = slippage_bps

    def _round_trip_cost(self) -> float:
        per_side = (self.fee_bps + self.slippage_bps) / 10_000.0
        return per_side * 2  # entry + exit

    def run(self, trades: list, closes: list, start_index: int, end_index: int) -> BacktestResult:
        """`trades` are dicts as produced by features.compute_zscore_signal.
        Only trades whose entry falls within [start_index, end_index) are
        included, so the same trade list can be sliced into in-sample /
        out-of-sample segments without recomputing signals separately."""
        cost = self._round_trip_cost()
        segment_trades = [t for t in trades if start_index <= t["entry_index"] < end_index]

        trade_returns = []
        for t in segment_trades:
            raw_return = (t["exit_price"] - t["entry_price"]) / t["entry_price"]
            if t["direction"] == "short":
                raw_return = -raw_return
            net_return = raw_return - cost
            trade_returns.append(net_return)

        n_trades = len(trade_returns)
        if n_trades == 0:
            return BacktestResult(
                n_trades=0, trade_returns=[], total_return=0.0, mean_trade_return=0.0,
                win_rate=0.0, sharpe_like=0.0, max_drawdown=0.0,
                benchmark_return=self._benchmark(closes, start_index, end_index),
            )

        total_return = sum(trade_returns)  # simple sum, not compounded (Phase 1 scope)
        mean_return = statistics.mean(trade_returns)
        win_rate = sum(1 for r in trade_returns if r > 0) / n_trades
        stdev = statistics.pstdev(trade_returns) if n_trades > 1 else 0.0
        sharpe_like = (mean_return / stdev) if stdev > 0 else 0.0

        # Max drawdown of the cumulative trade-return curve.
        cum = 0.0
        peak = 0.0
        max_dd = 0.0
        for r in trade_returns:
            cum += r
            peak = max(peak, cum)
            max_dd = min(max_dd, cum - peak)

        return BacktestResult(
            n_trades=n_trades,
            trade_returns=trade_returns,
            total_return=total_return,
            mean_trade_return=mean_return,
            win_rate=win_rate,
            sharpe_like=sharpe_like,
            max_drawdown=max_dd,
            benchmark_return=self._benchmark(closes, start_index, end_index),
        )

    @staticmethod
    def _benchmark(closes: list, start_index: int, end_index: int) -> float:
        """Buy-and-hold return from start_index to the last bar INSIDE the
        half-open segment [start_index, end_index) -- i.e. bar end_index-1,
        matching the same convention used for filtering trades by
        entry_index elsewhere in this class."""
        start_index = max(0, min(start_index, len(closes) - 1))
        last_index = max(0, min(end_index - 1, len(closes) - 1))
        if last_index <= start_index:
            return 0.0
        return (closes[last_index] - closes[start_index]) / closes[start_index]
