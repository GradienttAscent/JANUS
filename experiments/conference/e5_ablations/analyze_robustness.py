#!/usr/bin/env python3
"""E5 Robustness Analysis — Supporting Infrastructure

Implements leave-one-repository-out (LORO) sensitivity analysis and
statistically valid binomial confidence intervals (Wilson score interval).
Cluster-aware confidence intervals are omitted because valid commit/event
cluster identifiers do not exist in the benchmark schema.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from janus.structural.composition import analyze_composition


def compute_wilson_ci(k: int, n: int, confidence: float = 0.95) -> Tuple[float, float]:
    """Compute exact Wilson score confidence interval for a binomial proportion.

    Args:
        k: Number of successes (resolved cases)
        n: Total number of trials (total cases)
        confidence: Desired confidence level (default 0.95 for z=1.959964)

    Returns:
        Tuple of (lower_bound, upper_bound)
    """
    if n <= 0:
        return (0.0, 0.0)
    z = 1.959964  # standard normal quantile for 95% two-sided CI
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p)) / n + (z * z) / (4.0 * n * n))
    return (max(0.0, center - margin), min(1.0, center + margin))


class E5Analyzer:
    """Robustness and sensitivity analyzer for E5 lineage ablations."""

    def __init__(self, results_dir: Optional[Path] = None):
        self.results_dir = results_dir or Path("experiments/conference/e5_ablations")
        self.results_dir.mkdir(parents=True, exist_ok=True)

    def analyze_robustness(
        self,
        baseline_cases: List[Dict[str, Any]],
        ablation_results: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Perform comprehensive robustness analysis including LORO and Wilson CIs.

        Args:
            baseline_cases: All 1,325 frozen evaluation cases
            ablation_results: Results from E5Run.run_all_ablations()

        Returns:
            Dictionary containing repository breakdowns, event-type breakdowns,
            leave-one-repository-out results, and confidence intervals.
        """
        analysis: Dict[str, Any] = {
            "repository_metrics": {},
            "event_type_metrics": {},
            "leave_one_out_results": {},
            "confidence_intervals": {},
        }

        # 1. Repository-level breakdown
        repositories = sorted({case["repository"] for case in baseline_cases})
        for repo in repositories:
            repo_cases = [c for c in baseline_cases if c["repository"] == repo]
            repo_analysis: Dict[str, Any] = {
                "repository": repo,
                "baseline_cases": len(repo_cases),
                "configurations": {},
            }
            for config_name, config_data in ablation_results.items():
                enabled = config_data["config"]["enabled_event_types"]
                res = analyze_composition(repo_cases, enabled_event_types=enabled)
                repo_analysis["configurations"][config_name] = {
                    "case_count": len(repo_cases),
                    "direct_static_resolved": res["overall"]["direct_static_resolved"],
                    "lineage_static_resolved": res["overall"]["lineage_static_resolved"],
                    "coverage": res["overall"]["lineage_static_resolution_coverage"],
                }
            analysis["repository_metrics"][repo] = repo_analysis

        # 2. Event-type breakdown
        event_types = sorted({case["structural_event_type"] for case in baseline_cases})
        for event_type in event_types:
            event_cases = [c for c in baseline_cases if c["structural_event_type"] == event_type]
            event_analysis: Dict[str, Any] = {
                "event_type": event_type,
                "baseline_cases": len(event_cases),
                "configurations": {},
            }
            for config_name, config_data in ablation_results.items():
                enabled = config_data["config"]["enabled_event_types"]
                res = analyze_composition(event_cases, enabled_event_types=enabled)
                event_analysis["configurations"][config_name] = {
                    "case_count": len(event_cases),
                    "direct_static_resolved": res["overall"]["direct_static_resolved"],
                    "lineage_static_resolved": res["overall"]["lineage_static_resolved"],
                    "coverage": res["overall"]["lineage_static_resolution_coverage"],
                }
            analysis["event_type_metrics"][event_type] = event_analysis

        # 3. Leave-One-Repository-Out (LORO) Sensitivity Analysis
        full_res = analyze_composition(baseline_cases)
        overall_coverage = full_res["overall"]["lineage_static_resolution_coverage"]
        overall_direct = full_res["overall"]["direct_resolution_coverage"]

        loro_folds: Dict[str, Any] = {}
        for repo in repositories:
            remaining = [c for c in baseline_cases if c["repository"] != repo]
            res = analyze_composition(remaining)
            n_rem = len(remaining)
            resolved = res["overall"]["lineage_static_resolved"]
            direct_resolved = res["overall"]["direct_static_resolved"]
            cov = resolved / n_rem if n_rem else 0.0
            ci_low, ci_high = compute_wilson_ci(resolved, n_rem)

            loro_folds[repo] = {
                "held_out_repository": repo,
                "held_out_cases": len(baseline_cases) - n_rem,
                "remaining_cases": n_rem,
                "lineage_resolved": resolved,
                "direct_resolved": direct_resolved,
                "resolution_coverage": cov,
                "coverage_delta_from_overall": cov - overall_coverage,
                "wilson_95_ci": [ci_low, ci_high],
            }

        coverages = [f["resolution_coverage"] for f in loro_folds.values()]
        mean_cov = sum(coverages) / len(coverages) if coverages else 0.0
        variance = sum((c - mean_cov) ** 2 for c in coverages) / (len(coverages) - 1) if len(coverages) > 1 else 0.0
        analysis["leave_one_out_results"] = {
            "overall_lineage_coverage": overall_coverage,
            "overall_direct_coverage": overall_direct,
            "folds": loro_folds,
            "summary": {
                "num_folds": len(loro_folds),
                "min_coverage": min(coverages),
                "max_coverage": max(coverages),
                "mean_coverage": mean_cov,
                "std_coverage": math.sqrt(variance),
                "range": max(coverages) - min(coverages),
            },
        }

        # 4. Wilson 95% Confidence Intervals for Configurations
        ci_dict: Dict[str, Any] = {}
        for config_name, config_data in ablation_results.items():
            cov = config_data["coverage"]
            resolved = cov["lineage_static_resolved"]
            total = cov["N"]
            ci_low, ci_high = compute_wilson_ci(resolved, total)
            ci_dict[config_name] = {
                "total_cases": total,
                "resolved_cases": resolved,
                "resolution_coverage": cov["lineage_static_resolution_coverage"],
                "wilson_95_ci": [ci_low, ci_high],
            }

        ci_dict["cluster_aware_uncertainty"] = None
        ci_dict["methodology_note"] = (
            "Cluster-aware uncertainty is omitted because valid commit/event cluster "
            "identifiers do not exist in the benchmark schema. Binomial Wilson score "
            "intervals and leave-one-repository-out fold statistics are provided instead."
        )
        analysis["confidence_intervals"] = ci_dict

        # Save robustness_analysis.json
        output_file = self.results_dir / "robustness_analysis.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(analysis, f, indent=2)
        print(f"Generated robustness analysis JSON: {output_file}")

        return analysis

    def reproduce_tables(
        self,
        baseline_cases: List[Dict[str, Any]],
        ablation_results: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Regenerate and verify summary tables against immutable reference artifacts."""
        results = analyze_composition(baseline_cases)

        ref_path = Path("results/structural/lineage_static_composition.json")
        with open(ref_path, "r", encoding="utf-8") as f:
            ref_data = json.load(f)

        tables = {
            "baseline_reproduction": {
                "direct_static_resolved": results["overall"]["direct_static_resolved"],
                "lineage_static_resolved": results["overall"]["lineage_static_resolved"],
                "total_cases": results["overall"]["N"],
                "coverage_increase": results["overall"]["absolute_coverage_increase"],
                "matches_frozen_baseline": (
                    results["overall"]["direct_static_resolved"] == ref_data["overall"]["direct_static_resolved"]
                    and results["overall"]["lineage_static_resolved"] == ref_data["overall"]["lineage_static_resolved"]
                    and results["overall"]["N"] == ref_data["overall"]["N"]
                ),
            },
            "ablation_summary": {
                cfg: {
                    "total_cases": data["coverage"]["N"],
                    "lineage_resolved": data["coverage"]["lineage_static_resolved"],
                    "direct_resolved": data["coverage"]["direct_static_resolved"],
                    "coverage": data["coverage"]["lineage_static_resolution_coverage"],
                }
                for cfg, data in ablation_results.items()
            },
        }

        tables_path = self.results_dir / "reproduced_tables.json"
        with open(tables_path, "w", encoding="utf-8") as f:
            json.dump(tables, f, indent=2)
        print(f"Generated reproduced tables JSON: {tables_path}")

        return tables


if __name__ == "__main__":
    print("E5 Analyzer utility loaded. Run run_ablations.py for end-to-end execution.")
