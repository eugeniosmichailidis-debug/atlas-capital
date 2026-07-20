"""
Strategy dossier -- Project Atlas Capital, Phase 1
=====================================================
Implements the dossier requirement from Volume IV Section 10: every
strategy carries one document, assembled through the pipeline, that
records the hypothesis, the full search history (every variant tried --
required for the multiple-testing correction to be checkable by a
reviewer), the backtest and out-of-sample results, and the pass/fail
verdict with its rationale.

The dossier is written as both JSON (machine-readable, versioned by
content hash like the Volume III storage layer) and Markdown (for a
human to actually read). Nothing here is ever overwritten -- consistent
with the immutability rule in storage.py.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict
from datetime import datetime, timezone

from .hypothesis import Hypothesis
from .validation import ValidationResult


class DossierBuilder:
    def __init__(self, dossiers_dir: str):
        self.dossiers_dir = dossiers_dir
        os.makedirs(self.dossiers_dir, exist_ok=True)

    def build(
        self,
        hypothesis: Hypothesis,
        symbol: str,
        params_swept: list,
        validation_result: ValidationResult,
        source_silver_path: str,
    ) -> dict:
        record = {
            "hypothesis": {
                "name": hypothesis.name,
                "mechanism": hypothesis.mechanism,
                "expected_persistence": hypothesis.expected_persistence,
                "disconfirming_evidence": hypothesis.disconfirming_evidence,
                "universe_scope": hypothesis.universe_scope,
            },
            "symbol": symbol,
            "source_silver_path": source_silver_path,
            "search_history": {
                "n_variants_tested": len(params_swept),
                "variants": params_swept,
            },
            "selected_params": validation_result.selected_params,
            "in_sample": _result_to_dict(validation_result.in_sample_result),
            "out_of_sample": _result_to_dict(validation_result.out_of_sample_result),
            "statistics": {
                "alpha_requested": validation_result.alpha_requested,
                "alpha_corrected_bonferroni": validation_result.alpha_corrected,
                "p_value": validation_result.p_value,
                "min_oos_trades_required": validation_result.min_trades_required,
            },
            "verdict": validation_result.verdict,
            "notes": validation_result.notes,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

        # Hash only the substantive content, not the "generated_at"
        # timestamp -- otherwise two runs with identical evidence would get
        # different dossier IDs purely because of when they were run,
        # defeating the point of content-based immutability (Volume III
        # Section 7's pattern, applied here to research artifacts).
        hashable = {k: v for k, v in record.items() if k != "generated_at"}
        serialized = json.dumps(hashable, sort_keys=True, default=str)
        content_id = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
        record["dossier_id"] = content_id

        base = f"{symbol}_{hypothesis.name}_{content_id}"
        json_path = os.path.join(self.dossiers_dir, base + ".json")
        md_path = os.path.join(self.dossiers_dir, base + ".md")

        if not os.path.exists(json_path):
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(record, f, indent=2, sort_keys=True, default=str)
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(_render_markdown(record))

        record["_json_path"] = json_path
        record["_md_path"] = md_path
        return record


def _result_to_dict(result) -> dict:
    d = asdict(result) if hasattr(result, "__dataclass_fields__") else dict(result)
    # trade_returns can be long; keep it, but round for readability.
    if "trade_returns" in d and d["trade_returns"]:
        d["trade_returns"] = [round(r, 6) for r in d["trade_returns"]]
    return d


def _render_markdown(record: dict) -> str:
    h = record["hypothesis"]
    is_r = record["in_sample"]
    oos_r = record["out_of_sample"]
    stats = record["statistics"]

    lines = []
    lines.append(f"# Strategy Dossier -- {record['symbol']} / {h['name']}")
    lines.append("")
    lines.append(f"**Dossier ID:** {record['dossier_id']}  ")
    lines.append(f"**Generated:** {record['generated_at']}  ")
    lines.append(f"**Verdict:** **{record['verdict']}**")
    lines.append("")
    lines.append("## Hypothesis")
    lines.append(f"- **Mechanism:** {h['mechanism']}")
    lines.append(f"- **Expected persistence:** {h['expected_persistence']}")
    lines.append(f"- **Disconfirming evidence:** {h['disconfirming_evidence']}")
    lines.append(f"- **Universe scope:** {h['universe_scope']}")
    lines.append("")
    lines.append("## Search History (Volume IV Section 5 -- required for multiple-testing correction)")
    lines.append(f"- Variants tested: {record['search_history']['n_variants_tested']}")
    for v in record["search_history"]["variants"]:
        lines.append(f"  - {v}")
    lines.append(f"- Selected parameters (chosen using in-sample data only): {record['selected_params']}")
    lines.append("")
    lines.append("## In-Sample Result")
    lines.append(f"- Trades: {is_r['n_trades']}, win rate: {is_r['win_rate']:.2%}, "
                  f"mean trade return: {is_r['mean_trade_return']:.4%}, "
                  f"total return: {is_r['total_return']:.4%}, "
                  f"benchmark (buy & hold): {is_r['benchmark_return']:.4%}")
    lines.append("")
    lines.append("## Out-of-Sample Result (touched once, after parameter selection)")
    lines.append(f"- Trades: {oos_r['n_trades']}, win rate: {oos_r['win_rate']:.2%}, "
                  f"mean trade return: {oos_r['mean_trade_return']:.4%}, "
                  f"total return: {oos_r['total_return']:.4%}, "
                  f"benchmark (buy & hold): {oos_r['benchmark_return']:.4%}")
    lines.append("")
    lines.append("## Statistical Verdict")
    lines.append(f"- Requested alpha: {stats['alpha_requested']}")
    lines.append(f"- Bonferroni-corrected alpha ({record['search_history']['n_variants_tested']} variants): "
                  f"{stats['alpha_corrected_bonferroni']:.5f}")
    lines.append(f"- Bootstrap p-value (H0: mean out-of-sample return <= 0): {stats['p_value']}")
    lines.append(f"- Minimum out-of-sample trades required: {stats['min_oos_trades_required']}")
    lines.append("")
    if record["notes"]:
        lines.append("## Notes")
        for n in record["notes"]:
            lines.append(f"- {n}")
        lines.append("")
    lines.append("---")
    lines.append(f"Source data: `{record['source_silver_path']}`")
    return "\n".join(lines) + "\n"
