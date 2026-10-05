"""Independent evaluation for controlled structural compatibility cases."""

from __future__ import annotations

from typing import Any, Iterable

from janus.structural.lineage import StructuralAnalysis, StructuralLineageDetector, StructuralStatus


def predict_case(case: dict[str, Any], detector: StructuralLineageDetector | None = None):
    """Predict from API inputs only; labels are intentionally not passed downstream."""
    metadata = case.get("metadata", {})
    structural_input = metadata.get("structural_input", {}) if isinstance(metadata, dict) else {}
    if not isinstance(structural_input, dict):
        return StructuralAnalysis(StructuralStatus.ANALYSIS_ERROR, None, ["structural_input must be an object."])
    required = ("historical_signature", "target_signature", "historical_snippet", "symbol")
    missing = [name for name in required if not isinstance(case.get(name), str) or not case[name]]
    if missing:
        return StructuralAnalysis(StructuralStatus.ANALYSIS_ERROR, None, [f"Missing or invalid structural fields: {', '.join(missing)}."])
    return (detector or StructuralLineageDetector()).analyze(
        case["historical_signature"],
        case["target_signature"],
        case["historical_snippet"],
        case["symbol"],
        expected_return_type=structural_input.get("expected_return_type"),
    )


def evaluate_cases(cases: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Score determinate predictions only; unsupported/errors remain visible."""
    detector = StructuralLineageDetector()
    results = [(case, predict_case(case, detector)) for case in cases]
    scored = [item for item in results if item[1].compatibility_result is not None]
    true_positive = sum(result.compatibility_result.compatible and case["ground_truth_compatible"] for case, result in scored)
    false_positive = sum(result.compatibility_result.compatible and not case["ground_truth_compatible"] for case, result in scored)
    false_negative = sum(not result.compatibility_result.compatible and case["ground_truth_compatible"] for case, result in scored)
    true_negative = sum(not result.compatibility_result.compatible and not case["ground_truth_compatible"] for case, result in scored)
    correct = true_positive + true_negative
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else None
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None
    return {
        "total_cases": len(results),
        "evaluated_cases": len(scored),
        "unsupported_cases": sum(result.status is StructuralStatus.UNSUPPORTED for _, result in results),
        "analysis_error_cases": sum(result.status is StructuralStatus.ANALYSIS_ERROR for _, result in results),
        "correct": correct,
        "incorrect": len(scored) - correct,
        "accuracy": correct / len(scored) if scored else None,
        "confusion_matrix": {"true_positive": true_positive, "false_positive": false_positive, "false_negative": false_negative, "true_negative": true_negative},
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "denominator_policy": "Accuracy, precision, recall, and F1 include only compatible/incompatible predictions; unsupported and analysis_error cases are counted separately.",
    }
