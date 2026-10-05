"""Independent tests for structural source comparison and evaluation."""

from __future__ import annotations

import json
from pathlib import Path

from janus.evolution.git_miner import load_schema, validate_record
from janus.models import Decision
from janus.structural.evaluate import evaluate_cases, predict_case
from janus.structural.lineage import StructuralLineageDetector, StructuralStatus


ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_PATH = ROOT / "benchmark" / "controlled" / "structural_cases.json"


def analyze(old: str, target: str, usage: str, *, expected_return_type: str | None = None):
    return StructuralLineageDetector().analyze(old, target, usage, "process", expected_return_type=expected_return_type)


def test_structural_records_conform_to_the_frozen_schema():
    cases = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    schema = load_schema()
    assert len(cases) == 10
    assert all(validate_record(case, schema) == [] for case in cases)
    assert all(case["source"] == "controlled" for case in cases)


def test_unchanged_optional_required_removal_and_rename_cases():
    unchanged = analyze("def process(value: int) -> int: ...", "def process(value: int) -> int: ...", "process(1)")
    optional = analyze("def process(value: int): ...", "def process(value: int, retries: int = 0): ...", "process(1)")
    required = analyze("def process(value: int): ...", "def process(value: int, retries: int): ...", "process(1)")
    removed = analyze("def process(value: int, timeout: int = 5): ...", "def process(value: int): ...", "process(1, timeout=2)")
    renamed_positional = analyze("def process(value: int, timeout: int = 5): ...", "def process(value: int, wait: int = 5): ...", "process(1, 2)")
    renamed_keyword = analyze("def process(value: int, timeout: int = 5): ...", "def process(value: int, wait: int = 5): ...", "process(1, timeout=2)")

    assert [item.status for item in (unchanged, optional, renamed_positional)] == [StructuralStatus.COMPATIBLE] * 3
    assert [item.status for item in (required, removed, renamed_keyword)] == [StructuralStatus.INCOMPATIBLE] * 3
    assert renamed_positional.compatibility_result.decision is Decision.KEEP
    assert "PARAMETER_RENAMED" not in renamed_positional.compatibility_result.evolution_events
    assert renamed_keyword.compatibility_result.decision is Decision.DROP


def test_type_return_and_multiple_changes_are_derived_from_source_and_call():
    type_change = analyze("def process(value: int) -> int: ...", "def process(value: str) -> int: ...", "process(1)")
    return_change = analyze("def process(value: int) -> int: ...", "def process(value: int) -> str: ...", "process(1)", expected_return_type="int")
    multiple = analyze("def process(value: int, timeout: int = 5) -> int: ...", "def process(value: str, wait: int = 5, *, trace: bool = False) -> str: ...", "process(1, 2)", expected_return_type="int")

    assert type_change.status is StructuralStatus.INCOMPATIBLE
    assert "Literal type 'int'" in type_change.reasons[0]
    assert return_change.status is StructuralStatus.INCOMPATIBLE
    assert "RETURN_TYPE_CHANGED" in return_change.compatibility_result.evolution_events
    assert multiple.status is StructuralStatus.INCOMPATIBLE


def test_unknown_information_is_unresolved_not_guessed():
    unknown_argument = analyze("def process(value: int): ...", "def process(value: str): ...", "process(value)")
    unknown_return = analyze("def process(value: int) -> int: ...", "def process(value: int) -> str: ...", "process(1)")
    unsupported_annotation = analyze("def process(value: list[int]): ...", "def process(value: dict[str, int]): ...", "process(1)")

    assert unknown_argument.status is StructuralStatus.UNSUPPORTED
    assert unknown_argument.compatibility_result is None
    assert unknown_return.status is StructuralStatus.UNSUPPORTED
    assert unsupported_annotation.status is StructuralStatus.UNSUPPORTED


def test_variadic_calls_are_unsupported_and_excluded_from_metrics():
    starred = analyze("def process(value: int): ...", "def process(value: int): ...", "process(*(1,))")
    expanded_keywords = analyze(
        "def process(value: int): ...",
        "def process(value: int): ...",
        "process(**dict(value=1))",
    )

    for result in (starred, expanded_keywords):
        assert result.status is StructuralStatus.UNSUPPORTED
        assert result.compatibility_result is None
        assert "cannot be statically proven" in result.reasons[0]

    case = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))[0]
    metrics = evaluate_cases([
        {**case, "historical_snippet": "process(*(1,))"},
        {**case, "historical_snippet": "process(**dict(value=1))"},
    ])
    assert metrics["evaluated_cases"] == 0
    assert metrics["unsupported_cases"] == 2
    assert metrics["confusion_matrix"] == {
        "true_positive": 0,
        "false_positive": 0,
        "false_negative": 0,
        "true_negative": 0,
    }


def test_rename_evidence_is_conservative_without_lineage():
    analyses = [
        analyze("def process(value, old=1): ...", "def process(value, new=1): ...", "process(1)"),
        analyze("def process(first, second): ...", "def process(second, first): ...", "process(1, 2)"),
        analyze("def process(first, second): ...", "def process(one, two): ...", "process(1, 2)"),
        analyze("def process(value, timeout=1): ...", "def process(value, wait=1): ...", "process(1, 2)"),
    ]

    for result in analyses:
        assert result.compatibility_result is not None
        assert "PARAMETER_RENAMED" not in result.compatibility_result.evolution_events
        assert "SIGNATURE_CHANGED" in result.compatibility_result.evolution_events


def test_malformed_and_duplicate_parameters_are_analysis_errors():
    malformed = analyze("def process(value: int): ...", "not valid python", "process(1)")
    duplicate = analyze("def process(value: int): ...", "def process(value: int, value: int): ...", "process(1)")
    missing = analyze("", "def process(value: int): ...", "process(1)")

    assert malformed.status is StructuralStatus.ANALYSIS_ERROR
    assert duplicate.status is StructuralStatus.ANALYSIS_ERROR
    assert missing.status is StructuralStatus.ANALYSIS_ERROR
    assert predict_case({"metadata": {}}).status is StructuralStatus.ANALYSIS_ERROR


def test_prediction_cannot_observe_ground_truth_labels():
    case = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))[0]
    altered_label = {**case, "ground_truth_compatible": not case["ground_truth_compatible"], "ground_truth_reason": "opposite label"}

    assert predict_case(case) == predict_case(altered_label)


def test_repeated_execution_is_deterministic_and_evaluation_scores_labels_after_prediction():
    cases = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    first = evaluate_cases(cases)
    second = evaluate_cases(cases)

    assert first == second
    assert first["total_cases"] == 10
    assert first["evaluated_cases"] == 9
    assert first["unsupported_cases"] == 1
    assert first["analysis_error_cases"] == 0
    assert first["confusion_matrix"] == {"true_positive": 3, "false_positive": 0, "false_negative": 0, "true_negative": 6}
    assert first["accuracy"] == first["precision"] == first["recall"] == first["f1"] == 1.0
