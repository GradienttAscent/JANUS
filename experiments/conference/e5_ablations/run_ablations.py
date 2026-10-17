#!/usr/bin/env python3
"""E5 Ablations and Robustness Research Task

This script runs executable lineage component ablations to measure
which components contribute to decision coverage and understand
gains concentration across repositories and structural event types.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.conference.common.schema import PREDICTION_COLUMNS
from experiments.conference.e3_baselines.schema import compute_case_id
from experiments.conference.e5_ablations.analyze_robustness import E5Analyzer
from janus.evolution.git_miner import GitRepository
from janus.structural.composition import analyze_composition


class E5Run:
    """Configuration and runner for E5 component ablations and robustness analysis."""

    BASELINE_CASE_COUNT = 1325

    # Genuine component ablations evaluated on the fixed 1,325 case population
    EXECUTABLE_CONFIGS = [
        {
            "name": "Direct STATIC",
            "enabled_event_types": set(),
            "description": "Direct static analysis only; all lineage resolution disabled",
            "expected_resolved": 13,
        },
        {
            "name": "Full LINEAGE -> STATIC",
            "enabled_event_types": None,
            "description": "Full lineage-enhanced static analysis (MOVE, ALIAS, RE_EXPORT, WRAPPER)",
            "expected_resolved": 1260,
        },
        {
            "name": "MOVE-only",
            "enabled_event_types": {"MOVE"},
            "description": "Git file rename lineage only; disables ALIAS, RE_EXPORT, and WRAPPER lineage",
            "expected_resolved": 1255,
        },
        {
            "name": "Disable ALIAS",
            "enabled_event_types": {"MOVE", "RE_EXPORT", "WRAPPER"},
            "description": "All lineage event types except direct aliases",
            "expected_resolved": 1260,
        },
        {
            "name": "Disable RE_EXPORT",
            "enabled_event_types": {"MOVE", "ALIAS", "WRAPPER"},
            "description": "All lineage event types except target-source re-exports",
            "expected_resolved": 1259,
        },
        {
            "name": "Disable WRAPPER",
            "enabled_event_types": {"MOVE", "ALIAS", "RE_EXPORT"},
            "description": "All lineage event types except forwarding wrappers",
            "expected_resolved": 1256,
        },
    ]

    REPOSITORY_PINS = {
        "click": "06b2a678741131fd577ce170e23e5ca0aeba0309",
        "dateutil": "2642afacc33fb839c404b75b230fff58b79793f2",
        "flask": "d73fa1cdcbd8b1465c151db8924ba58b1dd14e35",
        "itsdangerous": "672971d66a2ef9f85151e53283113f33d642dabd",
        "jinja": "5ef70112a1ff19c05324ff889dd30405b1002044",
        "packaging": "4a920d632a0e81ef2b06dc94d9048eee9e569c8d",
        "requests": "611c6162cbc4ac2020a2f91c7cfa4f3abf9bbb60",
        "urllib3": "3ce7096bf5c72e3081a9b176d49a064e9ef0cdcb",
        "werkzeug": "594452f6a4fe4de38a544962fbf04bfc9d37fbc2",
    }

    @classmethod
    def load_baseline_cases(cls) -> List[Dict[str, Any]]:
        """Load frozen E0 baseline cases from real_cases.json."""
        with open("benchmark/structural/real_cases.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        return data["cases"]

    def __init__(self, results_dir: Optional[Path] = None):
        self.config = self.__class__
        self.results_dir = results_dir or Path("experiments/conference/e5_ablations")
        self.results_dir.mkdir(parents=True, exist_ok=True)

    def run_baseline_reproduction(self) -> Dict[str, Any]:
        """Reproduce baseline E0 counts from lineage_static_composition.json."""
        cases = self.load_baseline_cases()
        results = analyze_composition(cases)

        with open("results/structural/lineage_static_composition.json", "r", encoding="utf-8") as f:
            existing_baseline = json.load(f)

        comparison = {
            "direct_static": {
                "reproduced": results["overall"]["direct_static_resolved"],
                "expected": existing_baseline["overall"]["direct_static_resolved"],
                "status": "MATCH"
                if results["overall"]["direct_static_resolved"] == existing_baseline["overall"]["direct_static_resolved"]
                else "MISMATCH",
            },
            "lineage_static": {
                "reproduced": results["overall"]["lineage_static_resolved"],
                "expected": existing_baseline["overall"]["lineage_static_resolved"],
                "status": "MATCH"
                if results["overall"]["lineage_static_resolved"] == existing_baseline["overall"]["lineage_static_resolved"]
                else "MISMATCH",
            },
            "coverage_increase": {
                "reproduced": results["overall"]["absolute_coverage_increase"],
                "expected": existing_baseline["overall"]["absolute_coverage_increase"],
                "status": "MATCH"
                if abs(results["overall"]["absolute_coverage_increase"] - existing_baseline["overall"]["absolute_coverage_increase"]) < 1e-4
                else "MISMATCH",
            },
        }

        print("Baseline reproduction results:")
        print(f"  Direct STATIC: {comparison['direct_static']['reproduced']}/1,325 (expected: {comparison['direct_static']['expected']}) - {comparison['direct_static']['status']}")
        print(f"  Full LINEAGE -> STATIC: {comparison['lineage_static']['reproduced']}/1,325 (expected: {comparison['lineage_static']['expected']}) - {comparison['lineage_static']['status']}")
        print(f"  Coverage increase: {comparison['coverage_increase']['reproduced']:.6f} (expected: {comparison['coverage_increase']['expected']:.6f}) - {comparison['coverage_increase']['status']}")

        return comparison

    def run_all_ablations(self) -> Dict[str, Any]:
        """Run all executable component ablations on the fixed 1,325 population."""
        print("E5 Ablations: Running all executable configurations on N=1,325...\n")
        baseline_cases = self.config.load_baseline_cases()
        ablation_results = {}

        for config in self.config.EXECUTABLE_CONFIGS:
            name = config["name"]
            enabled = config["enabled_event_types"]
            results = analyze_composition(baseline_cases, enabled_event_types=enabled)

            ablation_results[name] = {
                "config": config,
                "composition_results": results,
                "case_count": len(results["records"]),
                "coverage": results["overall"],
                "by_event_type": results.get("by_structural_event_type", {}),
                "by_repository": results.get("by_repository", {}),
            }

            resolved = results["overall"]["lineage_static_resolved"]
            total = results["overall"]["N"]
            print(f"  [{name}] {resolved}/{total} resolved ({results['overall']['lineage_static_resolution_coverage']:.4%})")

        self._generate_ablation_predictions_csv(baseline_cases, ablation_results)
        self._generate_ablation_results_csv(ablation_results)

        return ablation_results

    def _generate_ablation_predictions_csv(
        self, baseline_cases: List[Dict[str, Any]], ablation_results: Dict[str, Any]
    ) -> None:
        """Generate ablation_predictions.csv with strict schema and per-case tracking."""
        csv_path = self.results_dir / "ablation_predictions.csv"

        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            header = [
                "case_id",
                "repository",
                "historical_sha",
                "target_sha",
                "old_path",
                "old_symbol",
                "target_path",
                "target_symbol",
                "structural_event_type",
                "static_only_outcome",
                "janus_lineage_outcome",
                "reference_evidence",
            ]
            for config_name in ablation_results.keys():
                safe_name = config_name.replace(" ", "_").replace("->", "to")
                header.extend([
                    f"{safe_name}_static_direct",
                    f"{safe_name}_lineage_mapping",
                    f"{safe_name}_target_definition",
                    f"{safe_name}_static_after_lineage",
                ])

            writer.writerow(header)

            for idx, case in enumerate(baseline_cases):
                case_id = compute_case_id(case)
                row = [
                    case_id,
                    str(case.get("repository", "")),
                    case.get("historical_sha", ""),
                    case.get("target_sha", ""),
                    case.get("old_path", ""),
                    case.get("old_symbol", ""),
                    case.get("target_path", ""),
                    case.get("target_symbol", ""),
                    case.get("structural_event_type", ""),
                    case.get("static_only_outcome", ""),
                    case.get("janus_lineage_outcome", ""),
                    case.get("reference_evidence", ""),
                ]

                for config_data in ablation_results.values():
                    rec = config_data["composition_results"]["records"][idx]
                    row.extend([
                        rec.get("static_direct", ""),
                        rec.get("lineage_mapping", ""),
                        rec.get("target_definition", ""),
                        rec.get("static_after_lineage", ""),
                    ])

                writer.writerow(row)

        print(f"Generated predictions CSV: {csv_path}")

    def _generate_ablation_results_csv(self, ablation_results: Dict[str, Any]) -> None:
        """Generate ablation_results.csv with coverage metrics by configuration."""
        csv_path = self.results_dir / "ablation_results.csv"

        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            header = [
                "configuration",
                "total_cases",
                "direct_static_resolved",
                "direct_static_abstained",
                "lineage_mappings",
                "mapped_target_definitions",
                "mapped_static_resolved",
                "lineage_static_compatible",
                "lineage_static_incompatible",
                "lineage_static_abstained",
                "lineage_static_unsupported",
                "direct_resolution_coverage",
                "lineage_static_resolution_coverage",
                "absolute_coverage_increase",
            ]
            writer.writerow(header)

            for config_name, config_data in ablation_results.items():
                cov = config_data["coverage"]
                row = [
                    config_name,
                    cov["N"],
                    cov["direct_static_resolved"],
                    cov["direct_static_abstained"],
                    cov["lineage_mappings"],
                    cov["mapped_target_definitions_recovered"],
                    cov["mapped_static_resolved_on_direct_abstentions"],
                    cov["lineage_static_compatible"],
                    cov["lineage_static_incompatible"],
                    cov["lineage_static_abstained"],
                    cov["lineage_static_unsupported"],
                    f"{cov['direct_resolution_coverage']:.6f}",
                    f"{cov['lineage_static_resolution_coverage']:.6f}",
                    f"{cov['absolute_coverage_increase']:.6f}",
                ]
                writer.writerow(row)

        print(f"Generated ablation results CSV: {csv_path}")

    def run_comprehensive_analysis(self) -> Dict[str, Any]:
        """Run repository-level breakdowns across all configurations."""
        print("Running per-repository breakdowns across all pinned repositories...\n")
        baseline_cases = self.config.load_baseline_cases()
        per_repo_metrics = {}

        for repo in sorted(self.config.REPOSITORY_PINS.keys()):
            repo_cases = [c for c in baseline_cases if c.get("repository") == repo]
            repo_results = {}

            for config in self.config.EXECUTABLE_CONFIGS:
                res = analyze_composition(repo_cases, enabled_event_types=config["enabled_event_types"])
                repo_results[config["name"]] = {
                    "case_count": len(repo_cases),
                    "coverage": res["overall"],
                    "by_event_type": res.get("by_structural_event_type", {}),
                }

            per_repo_metrics[repo] = {
                "baseline_cases": len(repo_cases),
                "configurations": repo_results,
            }

        # Write per_repo_metrics.csv with exact header-row alignment
        metrics_path = self.results_dir / "per_repo_metrics.csv"
        with open(metrics_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            header = ["repository", "baseline_case_count"]
            for c in self.config.EXECUTABLE_CONFIGS:
                safe_name = c["name"].replace(" ", "_").replace("->", "to")
                header.extend([
                    f"{safe_name}_case_count",
                    f"{safe_name}_direct_resolved",
                    f"{safe_name}_lineage_resolved",
                ])
            writer.writerow(header)

            for repo, metrics in per_repo_metrics.items():
                row = [repo, metrics["baseline_cases"]]
                for config in self.config.EXECUTABLE_CONFIGS:
                    c_data = metrics["configurations"].get(config["name"])
                    if c_data:
                        row.extend([
                            c_data["case_count"],
                            c_data["coverage"]["direct_static_resolved"],
                            c_data["coverage"]["lineage_static_resolved"],
                        ])
                    else:
                        row.extend([0, 0, 0])
                writer.writerow(row)

        print(f"Generated per-repository metrics CSV: {metrics_path}")
        return per_repo_metrics

    def save_ablation_results(self, ablation_results: Dict[str, Any]) -> None:
        """Save complete ablation results to JSON."""
        output_path = self.results_dir / "ablation_results.json"

        def _json_default(obj: Any) -> Any:
            if isinstance(obj, set):
                return sorted(list(obj))
            raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "metadata": {
                        "baseline_case_count": self.config.BASELINE_CASE_COUNT,
                        "configurations_tested": len(ablation_results),
                        "git_branch": "research/e5-ablations",
                    },
                    "results": ablation_results,
                },
                f,
                indent=2,
                default=_json_default,
            )
        print(f"Saved ablation results JSON: {output_path}")


def _filter_cases_by_event_type(
    cases: List[Dict[str, Any]], enabled_event_types: Optional[Set[str]] = None
) -> List[Dict[str, Any]]:
    """Helper to filter cases by structural event type."""
    if enabled_event_types is None:
        return list(cases)
    return [case for case in cases if case.get("structural_event_type") in enabled_event_types]


if __name__ == "__main__":
    e5 = E5Run()
    print("=" * 60)
    print("E5 — Ablations and Robustness Research Pipeline")
    print("=" * 60)

    # Step 1: Baseline reproduction
    baseline_comp = e5.run_baseline_reproduction()
    assert (
        baseline_comp["direct_static"]["status"] == "MATCH"
        and baseline_comp["lineage_static"]["status"] == "MATCH"
    ), "Baseline reproduction failed to match frozen numbers!"

    # Step 2: Component ablations
    ablation_results = e5.run_all_ablations()

    # Step 3: Per-repository breakdowns
    per_repo_metrics = e5.run_comprehensive_analysis()

    # Step 4: Robustness and leave-one-repository-out analysis
    print("\nStep 4: Robustness Analysis (Leave-One-Repository-Out & Wilson CIs)...")
    analyzer = E5Analyzer(results_dir=e5.results_dir)
    robustness = analyzer.analyze_robustness(e5.load_baseline_cases(), ablation_results)

    # Step 5: Save JSON results
    e5.save_ablation_results(ablation_results)

    print("\n" + "=" * 60)
    print("E5 Pipeline Execution Complete")
    print("=" * 60)
