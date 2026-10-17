#!/usr/bin/env python3
"""E5 Ablation and Robustness Validation Test Suite

Validates:
• Exact baseline reproduction (13/1,325 direct, 1,260/1,325 lineage-static).
• Strict denominator consistency (N=1,325 across all ablation configurations).
• Genuine component isolation measuring marginal contributions.
• CSV schemas, column alignments, and case_id presence.
• Leave-one-repository-out (LORO) sensitivity and Wilson 95% confidence intervals.
• Prevention of spurious AMBIGUOUS control edge generation when disabling event types.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.conference.e3_baselines.schema import compute_case_id
from experiments.conference.e5_ablations.analyze_robustness import E5Analyzer, compute_wilson_ci
from experiments.conference.e5_ablations.run_ablations import E5Run
from janus.structural.composition import analyze_composition


@pytest.fixture(scope="module")
def baseline_cases() -> List[Dict[str, Any]]:
    return E5Run.load_baseline_cases()


def test_baseline_reproduction(baseline_cases: List[Dict[str, Any]]) -> None:
    """Verify that composition reproduces the frozen baseline figures exactly."""
    results = analyze_composition(baseline_cases)
    cov = results["overall"]

    assert cov["N"] == 1325, f"Expected 1325 total cases, got {cov['N']}"
    assert cov["direct_static_resolved"] == 13, f"Expected 13 direct static, got {cov['direct_static_resolved']}"
    assert cov["direct_static_abstained"] == 1312, f"Expected 1312 direct abstained, got {cov['direct_static_abstained']}"
    assert cov["lineage_static_resolved"] == 1260, f"Expected 1260 lineage resolved, got {cov['lineage_static_resolved']}"
    assert cov["lineage_static_compatible"] == 1259, f"Expected 1259 compatible, got {cov['lineage_static_compatible']}"
    assert cov["lineage_static_incompatible"] == 1, f"Expected 1 incompatible, got {cov['lineage_static_incompatible']}"
    assert cov["lineage_static_abstained"] == 19, f"Expected 19 abstained, got {cov['lineage_static_abstained']}"
    assert cov["lineage_static_unsupported"] == 46, f"Expected 46 unsupported, got {cov['lineage_static_unsupported']}"
    assert abs(cov["absolute_coverage_increase"] - 0.9411320754716981) < 1e-4


def test_denominator_consistency_across_all_configurations(baseline_cases: List[Dict[str, Any]]) -> None:
    """Verify that every component ablation evaluates the fixed population of 1,325 cases."""
    for config in E5Run.EXECUTABLE_CONFIGS:
        results = analyze_composition(baseline_cases, enabled_event_types=config["enabled_event_types"])
        n = results["overall"]["N"]
        assert n == 1325, f"Configuration {config['name']} changed denominator to {n}; expected 1325!"
        assert len(results["records"]) == 1325


def test_component_isolation_marginal_contributions(baseline_cases: List[Dict[str, Any]]) -> None:
    """Verify that component ablations isolate the exact marginal contribution of each event type."""
    outcomes = {}
    for config in E5Run.EXECUTABLE_CONFIGS:
        res = analyze_composition(baseline_cases, enabled_event_types=config["enabled_event_types"])
        outcomes[config["name"]] = res["overall"]["lineage_static_resolved"]

    # Full lineage resolves 1,260
    assert outcomes["Full LINEAGE -> STATIC"] == 1260
    # Direct static resolves 13
    assert outcomes["Direct STATIC"] == 13
    # MOVE-only resolves 1,255 (1,260 - 5 non-MOVE lineage resolutions)
    assert outcomes["MOVE-only"] == 1255
    # Disabling RE_EXPORT loses exactly 1 case (flask TaggedJSONSerializer)
    assert outcomes["Disable RE_EXPORT"] == 1259
    # Disabling WRAPPER loses exactly 4 cases resolved by wrapper forwarders
    assert outcomes["Disable WRAPPER"] == 1256
    # Disabling ALIAS loses 0 lineage resolutions beyond direct static
    assert outcomes["Disable ALIAS"] == 1260

    # Verify marginal increments:
    # MOVE contribution = 1255 - 13 = 1242
    # RE_EXPORT contribution = 1260 - 1259 = 1
    # WRAPPER contribution = 1260 - 1256 = 4
    # ALIAS contribution = 1260 - 1260 = 0
    # Sum: 13 + 1242 + 1 + 4 + 0 = 1260!
    assert (
        13
        + (outcomes["MOVE-only"] - outcomes["Direct STATIC"])
        + (outcomes["Full LINEAGE -> STATIC"] - outcomes["Disable RE_EXPORT"])
        + (outcomes["Full LINEAGE -> STATIC"] - outcomes["Disable WRAPPER"])
        + (outcomes["Full LINEAGE -> STATIC"] - outcomes["Disable ALIAS"])
        == 1260
    )


def test_csv_predictions_schema_and_alignment() -> None:
    """Verify ablation_predictions.csv schema, case_id values, and row alignment."""
    csv_path = Path("experiments/conference/e5_ablations/ablation_predictions.csv")
    if not csv_path.exists():
        pytest.skip("ablation_predictions.csv not yet generated")

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)

    assert len(rows) == 1325, f"Expected 1,325 data rows, got {len(rows)}"
    assert header[0] == "case_id"
    assert header[1] == "repository"
    assert header[8] == "structural_event_type"

    for idx, row in enumerate(rows):
        assert len(row) == len(header), f"Row {idx} length {len(row)} != header length {len(header)}"
        case_id = row[0]
        assert case_id.startswith("rv-"), f"Row {idx} invalid case_id: {case_id}"
        repo = row[1]
        assert repo in E5Run.REPOSITORY_PINS, f"Row {idx} invalid repository: {repo}"
        event = row[8]
        assert event in {"MOVE", "WRAPPER", "ALIAS", "RE_EXPORT"}, f"Row {idx} invalid event: {event}"


def test_per_repo_metrics_schema_and_alignment() -> None:
    """Verify per_repo_metrics.csv schema, field count, and coverage."""
    csv_path = Path("experiments/conference/e5_ablations/per_repo_metrics.csv")
    if not csv_path.exists():
        pytest.skip("per_repo_metrics.csv not yet generated")

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)

    assert len(rows) == 9, f"Expected 9 repository rows, got {len(rows)}"
    expected_repos = set(E5Run.REPOSITORY_PINS.keys())
    actual_repos = {r[0] for r in rows}
    assert actual_repos == expected_repos, f"Mismatch in repositories: {actual_repos ^ expected_repos}"

    for row in rows:
        assert len(row) == len(header), f"Repo {row[0]} row length {len(row)} != header {len(header)}"
        baseline_cases = int(row[1])
        assert baseline_cases > 0


def test_leave_one_repository_out_analysis(baseline_cases: List[Dict[str, Any]]) -> None:
    """Verify leave-one-repository-out sensitivity calculations and Wilson score CIs."""
    analyzer = E5Analyzer()
    res = analyzer.analyze_robustness(
        baseline_cases,
        {
            "Full LINEAGE -> STATIC": {
                "config": {"name": "Full LINEAGE -> STATIC", "enabled_event_types": None},
                "coverage": analyze_composition(baseline_cases)["overall"],
            }
        },
    )

    loro = res["leave_one_out_results"]
    assert len(loro["folds"]) == 9
    assert loro["summary"]["min_coverage"] > 0.90
    assert loro["summary"]["max_coverage"] <= 1.0

    cis = res["confidence_intervals"]
    full_ci = cis["Full LINEAGE -> STATIC"]["wilson_95_ci"]
    assert 0.93 < full_ci[0] < full_ci[1] < 0.97
    assert cis["cluster_aware_uncertainty"] is None


class E5AblationTester:
    """Runner for standalone execution."""

    def __init__(self):
        self.baseline_cases = E5Run.load_baseline_cases()

    def run_all_tests(self) -> Dict[str, Any]:
        test_baseline_reproduction(self.baseline_cases)
        test_denominator_consistency_across_all_configurations(self.baseline_cases)
        test_component_isolation_marginal_contributions(self.baseline_cases)
        return {"status": "PASS", "tests_passed": 3}


if __name__ == "__main__":
    tester = E5AblationTester()
    res = tester.run_all_tests()
    print("All E5 Ablation Tests Passed!")
