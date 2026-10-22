"""Integrity tests for the prediction-blinded Stage 1 annotation workflow."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from experiments.mining.validation import agreement, prepare, runtime_summary, validate_blind


def test_blinded_packages_have_unique_cases_empty_annotations_and_no_predictions(tmp_path: Path):
    prepare(tmp_path, prevalence_size=12, runtime_size=12)
    blinded = json.loads((tmp_path / "blinded_cases.json").read_text(encoding="utf-8"))
    assert len(blinded["items"]) == 100
    assert len({item["case_id"] for item in blinded["items"]}) == 100
    assert len({item["event_id"] for item in blinded["items"]}) == 100
    validate_blind(blinded)
    for name in ("annotator_A.json", "annotator_B.json"):
        package = json.loads((tmp_path / name).read_text(encoding="utf-8"))
        validate_blind(package)
        assert all(not item[field] for item in package["items"] for field in ("human_label", "human_reason", "confidence", "uncertain_reason"))
    assert (tmp_path / "prevalence" / "blinded_cases.json").exists()


def test_metrics_refuse_empty_labels_and_prediction_cannot_become_human_label(tmp_path: Path):
    prepare(tmp_path, prevalence_size=4, runtime_size=4)
    with pytest.raises(ValueError, match="HUMAN ANNOTATION REQUIRED"):
        agreement(tmp_path / "annotator_A.json", tmp_path / "annotator_B.json")
    package = json.loads((tmp_path / "annotator_A.json").read_text(encoding="utf-8"))
    package["items"][0]["janus_prediction"] = "compatible"
    with pytest.raises(ValueError, match="Prediction leakage"):
        validate_blind(package)
    with pytest.raises(ValueError, match="Runtime results are incomplete"):
        runtime_summary(tmp_path / "runtime_validation_plan.json")
