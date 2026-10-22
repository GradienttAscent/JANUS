"""CLI runner for conference baseline evaluation (E3).

Contract Requirements:
• run_baselines.py — CLI: --cases, --repos-cache, --output, --methods, --seed;
  write one record per case per method.
• Assert output has 1,325 rows per method or explicit documented exclusions.
• Recompute coverage from CSV independently and match summary.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.conference.common.schema import PredictionRecord, write_predictions_csv
from experiments.conference.e3_baselines.baselines import (
    BASELINE_REGISTRY,
    GitBaselineContext,
    run_baseline_method,
)
from experiments.conference.e3_baselines.schema import (
    NormalizedCase,
    normalize_cases_list,
)
DEFAULT_CASES = ROOT / "benchmark" / "structural" / "real_cases.json"
DEFAULT_CACHE = ROOT / ".janus_mine"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "baseline_predictions.csv"
DEFAULT_COMPARISON = Path(__file__).resolve().parent / "baseline_comparison.csv"


COMPARISON_COLUMNS = [
    "method",
    "total_cases",
    "mapped_identities",
    "ambiguous_cases",
    "unresolved_cases",
    "error_cases",
    "compatible_count",
    "incompatible_count",
    "abstained_count",
    "unsupported_count",
    "decision_coverage",
    "runtime_seconds",
]


def compute_baseline_summary(
    method: str, records: list[PredictionRecord], runtime_seconds: float
) -> dict[str, Any]:
    """Compute summary statistics for a method's predictions."""
    total = len(records)
    mapped = sum(1 for r in records if r.identity_status == "mapped")
    ambiguous = sum(1 for r in records if r.identity_status == "ambiguous")
    unresolved = sum(1 for r in records if r.identity_status == "unresolved")
    error = sum(1 for r in records if r.identity_status == "error")

    compatible = sum(1 for r in records if r.compatibility_status == "compatible")
    incompatible = sum(1 for r in records if r.compatibility_status == "incompatible")
    abstained = sum(1 for r in records if r.compatibility_status == "abstain")
    unsupported = sum(1 for r in records if r.compatibility_status == "unsupported")

    resolved = compatible + incompatible
    coverage = resolved / total if total > 0 else 0.0

    return {
        "method": method,
        "total_cases": total,
        "mapped_identities": mapped,
        "ambiguous_cases": ambiguous,
        "unresolved_cases": unresolved,
        "error_cases": error,
        "compatible_count": compatible,
        "incompatible_count": incompatible,
        "abstained_count": abstained,
        "unsupported_count": unsupported,
        "decision_coverage": round(coverage, 6),
        "runtime_seconds": round(runtime_seconds, 4),
    }


def write_comparison_csv(summaries: list[dict[str, Any]], path: Path) -> None:
    """Write method comparison summaries to CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COMPARISON_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for summary in summaries:
            writer.writerow(summary)


def run_experiment(
    cases_path: Path,
    repos_cache: Path | None,
    output_path: Path,
    comparison_path: Path,
    methods: list[str],
    seed: int = 42,
) -> tuple[list[PredictionRecord], list[dict[str, Any]]]:
    """Execute baseline evaluation and write artifacts."""
    with open(cases_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    raw_cases = data["cases"] if isinstance(data, dict) and "cases" in data else data
    if not isinstance(raw_cases, list):
        raise ValueError(f"Cases file {cases_path} does not contain a list of cases")

    normalized_cases = normalize_cases_list(raw_cases)
    context = GitBaselineContext(repos_cache)

    all_predictions: list[PredictionRecord] = []
    summaries: list[dict[str, Any]] = []

    for method in methods:
        t0 = time.time()
        method_predictions: list[PredictionRecord] = []
        for case in normalized_cases:
            pred = run_baseline_method(method, case, context)
            method_predictions.append(pred)
        elapsed = time.time() - t0

        summary = compute_baseline_summary(method, method_predictions, elapsed)
        summaries.append(summary)
        all_predictions.extend(method_predictions)

    # Write predictions CSV
    write_predictions_csv(all_predictions, output_path)

    # Write comparison CSV
    write_comparison_csv(summaries, comparison_path)

    return all_predictions, summaries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        type=Path,
        default=DEFAULT_CASES,
        help="Path to structural cases JSON",
    )
    parser.add_argument(
        "--repos-cache",
        type=Path,
        default=DEFAULT_CACHE,
        help="Path to cloned repository cache directory",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Target path for baseline_predictions.csv",
    )
    parser.add_argument(
        "--comparison-output",
        type=Path,
        default=DEFAULT_COMPARISON,
        help="Target path for baseline_comparison.csv",
    )
    parser.add_argument(
        "--methods",
        default="B0,B1,B2,B3",
        help="Comma-separated list of methods to evaluate",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed (for consistency)",
    )

    args = parser.parse_args(argv)
    method_list = [m.strip() for m in args.methods.split(",") if m.strip()]
    for m in method_list:
        if m not in BASELINE_REGISTRY:
            raise SystemExit(f"Unknown baseline method: {m}; expected subset of {sorted(BASELINE_REGISTRY)}")

    if not args.repos_cache.exists():
        raise SystemExit(
            f"Repository cache is required for leakage-free baselines: {args.repos_cache}. "
            "Clone the pinned repositories first; embedded benchmark target evidence is never used."
        )
    predictions, summaries = run_experiment(
        cases_path=args.cases,
        repos_cache=args.repos_cache,
        output_path=args.output,
        comparison_path=args.comparison_output,
        methods=method_list,
        seed=args.seed,
    )

    print(f"\nSuccessfully evaluated {len(method_list)} methods across {len(predictions)//len(method_list)} cases.")
    print(f"Predictions written to: {args.output}")
    print(f"Comparison written to:  {args.comparison_output}\n")

    print("| Method | Total | Mapped | Ambiguous | Unresolved | Compatible | Incompatible | Abstained | Coverage | Runtime |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for s in summaries:
        print(
            f"| **{s['method']}** | {s['total_cases']} | {s['mapped_identities']} | "
            f"{s['ambiguous_cases']} | {s['unresolved_cases']} | {s['compatible_count']} | "
            f"{s['incompatible_count']} | {s['abstained_count']} | {s['decision_coverage']*100:.2f}% | "
            f"{s['runtime_seconds']:.2f}s |"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
