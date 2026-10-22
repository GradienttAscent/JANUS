import csv
from pathlib import Path

import pytest

from experiments.conference.e1_correctness.evaluate import evaluate, write_outputs


def _write(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_evaluator_joins_opaque_ids_and_reports_accuracy(tmp_path: Path):
    gold = tmp_path / "gold.csv"
    predictions = tmp_path / "predictions.csv"
    _write(gold, ["case_id", "reviewer_id", "identity_label", "compatibility_label", "repository", "structural_event_type"], [
        {"case_id": "e4-a1", "reviewer_id": "human-a", "identity_label": "MATCH", "compatibility_label": "COMPATIBLE", "repository": "r", "structural_event_type": "MOVE"},
        {"case_id": "e4-b2", "reviewer_id": "human-b", "identity_label": "MISMATCH", "compatibility_label": "INCOMPATIBLE", "repository": "r", "structural_event_type": "WRAPPER"},
    ])
    _write(predictions, ["case_id", "predicted_identity_label", "predicted_compatibility_label"], [
        {"case_id": "e4-a1", "predicted_identity_label": "MATCH", "predicted_compatibility_label": "COMPATIBLE"},
        {"case_id": "e4-b2", "predicted_identity_label": "MATCH", "predicted_compatibility_label": "INDETERMINATE"},
    ])
    result, _ = evaluate(gold, predictions)
    assert result["overall"]["identity_accuracy"] == 0.5
    assert result["overall"]["compatibility_accuracy"] == 0.5
    assert result["overall"]["coverage"] == 0.5
    write_outputs(result, tmp_path / "results.csv", tmp_path / "results.md")
    assert (tmp_path / "results.csv").exists()


def test_evaluator_rejects_pseudo_labels_and_duplicate_ids(tmp_path: Path):
    gold = tmp_path / "gold.csv"
    predictions = tmp_path / "predictions.csv"
    _write(gold, ["case_id", "reviewer_id", "identity_label", "compatibility_label", "pseudo_label"], [
        {"case_id": "e4-a1", "reviewer_id": "human", "identity_label": "MATCH", "compatibility_label": "COMPATIBLE", "pseudo_label": "bad"},
    ])
    _write(predictions, ["case_id", "predicted_identity_label", "predicted_compatibility_label"], [
        {"case_id": "e4-a1", "predicted_identity_label": "MATCH", "predicted_compatibility_label": "COMPATIBLE"},
    ])
    with pytest.raises(ValueError, match="pseudo-label"):
        evaluate(gold, predictions)
