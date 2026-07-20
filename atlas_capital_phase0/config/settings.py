"""
Phase 0 configuration.

Kept as a plain Python module (not a secrets file) because Phase 0 has
no credentials of any kind -- no exchange API key, no withdrawal
permission, nothing. That is the point of Phase 0: it proves out the
data and logging plumbing with zero financial exposure.
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BRONZE_DIR = os.path.join(BASE_DIR, "data", "bronze")
SILVER_DIR = os.path.join(BASE_DIR, "data", "silver")
DECISION_LOG_PATH = os.path.join(BASE_DIR, "logs", "decision_log.jsonl")

# Public market data endpoint (Bybit v5, no authentication required for
# market data -- see Volume VI Section 3). Ingestion only ever reads
# public data in Phase 0; no API key is configured or used anywhere in
# this codebase.
BYBIT_KLINE_URL = "https://api.bybit.com/v5/market/kline"

DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_CATEGORY = "linear"   # USDT perpetual futures
DEFAULT_INTERVAL = "60"       # 60-minute candles

# Volume III Section 6 data quality gate thresholds (Phase 0 defaults --
# revisit during governance review per Volume IX Section 7 as real usage
# informs them).
MAX_ALLOWED_GAP_MULTIPLE = 1.5   # a gap > 1.5x the expected interval is flagged
OUTLIER_Z_THRESHOLD = 6.0        # modified (median/MAD-based) z-score threshold;
                                  # conservative on purpose -- Phase 0 favors false
                                  # negatives over accidentally quarantining good data

REQUIRED_FIELDS = ["timestamp", "open", "high", "low", "close", "volume", "symbol"]

# Local-neighborhood window (in bars) used by the outlier check
# (data_engineering/quality.py). Kept separate from the batch size so a
# long historical backfill doesn't compare every bar against one global
# median spanning many days of legitimate price trend.
OUTLIER_WINDOW_BARS = 100
