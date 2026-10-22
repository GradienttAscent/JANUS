import csv
from pathlib import Path

import pytest

from experiments.conference.e1_correctness.review import adapt_predictions, compare_annotations
from experiments.conference.e3_baselines.schema import compute_case_id


FIELDS = ["case_id", "reviewer_id", "identity_label", "compatibility_label", "evidence_reference", "rationale", "confidence", "indeterminate_reason"]


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_comparison_marks_agreement_disagreement_and_missingness(tmp_path: Path):
    common = {"reviewer_id": "human", "evidence_reference": "abcdef1:path.py", "rationale": "source review", "confidence": "0.8", "indeterminate_reason": ""}
    _write(tmp_path / "a.csv", [{**common, "case_id": "e4-a", "identity_label": "MATCH", "compatibility_label": "COMPATIBLE"}])
    _write(tmp_path / "b.csv", [{**common, "case_id": "e4-a", "identity_label": "MATCH", "compatibility_label": "INCOMPATIBLE"}, {**common, "case_id": "e4-b", "identity_label": "MATCH", "compatibility_label": "COMPATIBLE"}])
    result = compare_annotations(tmp_path / "a.csv", tmp_path / "b.csv", {"e4-a", "e4-b", "e4-c"}, tmp_path / "out.csv")
    assert [row["comparison_status"] for row in result] == ["DISAGREE", "MISSING_FIRST", "MISSING_BOTH"]


def test_comparison_rejects_unselected_id(tmp_path: Path):
    row = {"case_id": "e4-other", "reviewer_id": "human", "identity_label": "MATCH", "compatibility_label": "COMPATIBLE", "evidence_reference": "abcdef1:path.py", "rationale": "source", "confidence": "0.5", "indeterminate_reason": ""}
    _write(tmp_path / "a.csv", [row])
    _write(tmp_path / "b.csv", [row])
    with pytest.raises(ValueError, match="outside selection"):
        compare_annotations(tmp_path / "a.csv", tmp_path / "b.csv", {"e4-a"}, tmp_path / "out.csv")


def test_e3_adapter_joins_only_opaque_selected_cases(tmp_path: Path):
    selected = {
        "metadata": {},
        "cases": [{
            "case_id": "e4-a", "repository": "repo", "historical_sha": "a", "target_sha": "b",
            "old_path": "old.py", "old_symbol": "f", "target_path": "new.py", "target_symbol": "f",
            "structural_event_type": "MOVE", "historical_usage": {"path": "u.py", "line": 1, "snippet": "f()", "callee": "f"}, "git_evidence": {},
        }],
    }
    (tmp_path / "selection.json").write_text(__import__("json").dumps(selected), encoding="utf-8")
    raw_id = compute_case_id({**selected["cases"][0], "historical_usages": [selected["cases"][0]["historical_usage"]]})
    with (tmp_path / "raw.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["case_id", "method", "identity_status", "compatibility_status"])
        writer.writeheader()
        writer.writerow({"case_id": raw_id, "method": "B2", "identity_status": "mapped", "compatibility_status": "compatible"})
    rows = adapt_predictions(tmp_path / "selection.json", tmp_path / "raw.csv", tmp_path / "out.csv", "B2")
    assert rows[0]["case_id"] == "e4-a"
    assert rows[0]["predicted_compatibility_label"] == "COMPATIBLE"
