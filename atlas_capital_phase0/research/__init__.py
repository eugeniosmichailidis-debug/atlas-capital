from .hypothesis import Hypothesis, MEAN_REVERSION_HYPOTHESIS, MOMENTUM_HYPOTHESIS
from .features import compute_zscore_signal, compute_momentum_signal
from .backtest import BacktestEngine, BacktestResult
from .validation import StatisticalValidator, ValidationResult
from .dossier import DossierBuilder

__all__ = [
    "Hypothesis",
    "MEAN_REVERSION_HYPOTHESIS",
    "MOMENTUM_HYPOTHESIS",
    "compute_zscore_signal",
    "compute_momentum_signal",
    "BacktestEngine",
    "BacktestResult",
    "StatisticalValidator",
    "ValidationResult",
    "DossierBuilder",
]
