"""Evaluate V1 core compatibility methods on the controlled benchmark."""

from __future__ import annotations

import json
from pathlib import Path

from janus.analysis.calls import extract_call
from janus.analysis.compatibility import validate_call
from janus.evolution.events import detect_signature_events
from janus.evolution.signatures import signature_from_source
from janus.scoring.engine import assess_compatibility


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_PATH = ROOT / "benchmark" / "controlled" / "core_cases.json"
RESULTS_PATH = ROOT / "results" / "core" / "metrics.json"


def metrics(predictions: list[bool], labels: list[bool]) -> dict[str, float | dict[str, int]]:
    """Calculate compatibility classification metrics with safe zero denominators."""
    true_positive = sum(prediction and label for prediction, label in zip(predictions, labels))
    false_positive = sum(prediction and not label for prediction, label in zip(predictions, labels))
    false_negative = sum(not prediction and label for prediction, label in zip(predictions, labels))
    true_negative = sum(not prediction and not label for prediction, label in zip(predictions, labels))
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.0
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0.0
    return {
        "confusion_matrix": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "true_negative": true_negative,
            "false_negative": false_negative,
        },
        "accuracy": (true_positive + true_negative) / len(labels) if labels else 0.0,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "false_drop_rate": false_negative / (true_positive + false_negative)
        if true_positive + false_negative
        else 0.0,
        "false_keep_rate": false_positive / (true_negative + false_positive)
        if true_negative + false_positive
        else 0.0,
    }


def evaluate_case(case: dict[str, object]) -> dict[str, bool]:
    """Evaluate the three V1 methods for one controlled benchmark case."""
    symbol = str(case["symbol"])
    historical = signature_from_source(str(case["historical_signature"]), symbol)
    target = signature_from_source(str(case["target_signature"]), symbol)
    call = extract_call(str(case["historical_snippet"]), symbol)
    changed = bool(detect_signature_events(historical, target))
    janus_result = assess_compatibility(
        str(case["historical_signature"]),
        str(case["target_signature"]),
        str(case["historical_snippet"]),
        symbol,
    )
    return {
        "CHANGE-ONLY": not changed,
        "STATIC-ONLY": validate_call(call, target).compatible,
        "JANUS CORE": janus_result.compatible,
    }


def evaluate(
    benchmark_path: Path = BENCHMARK_PATH, results_path: Path = RESULTS_PATH
) -> dict[str, object]:
    """Run the controlled benchmark and persist metrics derived from its cases."""
    cases = json.loads(benchmark_path.read_text(encoding="utf-8"))
    labels = [bool(case["ground_truth_compatible"]) for case in cases]
    predictions = {"CHANGE-ONLY": [], "STATIC-ONLY": [], "JANUS CORE": []}
    cases_by_evolution_type: dict[str, list[dict[str, object]]] = {}
    for case in cases:
        cases_by_evolution_type.setdefault(str(case["evolution_type"]), []).append(case)
        for method, prediction in evaluate_case(case).items():
            predictions[method].append(prediction)
    metrics_by_evolution_type = {}
    for evolution_type, grouped_cases in cases_by_evolution_type.items():
        grouped_labels = [bool(case["ground_truth_compatible"]) for case in grouped_cases]
        grouped_predictions = {
            method: [evaluate_case(case)[method] for case in grouped_cases]
            for method in predictions
        }
        metrics_by_evolution_type[evolution_type] = {
            "case_count": len(grouped_cases),
            "methods": {
                method: metrics(values, grouped_labels)
                for method, values in grouped_predictions.items()
            },
        }
    disagreements = [
        case["case_id"]
        for case in cases
        if evaluate_case(case)["STATIC-ONLY"] != evaluate_case(case)["JANUS CORE"]
    ]
    report = {
        "benchmark": benchmark_path.relative_to(ROOT).as_posix(),
        "case_count": len(cases),
        "methods": {method: metrics(values, labels) for method, values in predictions.items()},
        "metrics_by_evolution_type": metrics_by_evolution_type,
        "static_only_janus_core_disagreements": disagreements,
    }
    results_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
