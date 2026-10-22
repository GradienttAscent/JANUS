"""Tests for the synthetic-only ML extension smoke path and leakage controls."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from experiments.conference.ml_extension.features import FEATURE_NAMES, FeaturePreprocessor, extract_features
from experiments.conference.ml_extension.train import (
    assert_disjoint_groups,
    load_labelled_records,
    predict_incompatible_probability,
    train,
)

HERE = Path(__file__).resolve().parent


def _feature_only(row: dict) -> dict:
    return {key: value for key, value in row.items() if key != "compatibility_label"}


def test_synthetic_smoke_training_and_inference_execute() -> None:
    train_rows = load_labelled_records(HERE / "fixtures" / "synthetic_train.json")
    validation_rows = load_labelled_records(HERE / "fixtures" / "synthetic_validation.json")
    model, preprocessor, summary = train(train_rows, validation_rows, epochs=8, patience=3)
    probabilities = predict_incompatible_probability(model, preprocessor, [_feature_only(row) for row in validation_rows])
    assert probabilities.shape == (len(validation_rows),)
    assert summary["epochs_ran"] <= 8
    assert probabilities.ge(0).all() and probabilities.le(1).all()


def test_features_reject_labels_and_janus_predictions() -> None:
    row = load_labelled_records(HERE / "fixtures" / "synthetic_train.json")[0]
    with pytest.raises(ValueError, match="forbidden"):
        extract_features(row)
    row = _feature_only(row)
    row["janus_prediction"] = "compatible"
    with pytest.raises(ValueError, match="forbidden"):
        extract_features(row)


def test_preprocessing_is_fit_on_training_only() -> None:
    train_rows = load_labelled_records(HERE / "fixtures" / "synthetic_train.json")
    validation_rows = load_labelled_records(HERE / "fixtures" / "synthetic_validation.json")
    preprocessor = FeaturePreprocessor().fit([_feature_only(row) for row in train_rows])
    assert preprocessor.transform([_feature_only(row) for row in validation_rows]).shape == (2, len(FEATURE_NAMES))


def test_load_rejects_unprovenanced_or_pseudo_labelled_records(tmp_path: Path) -> None:
    row = load_labelled_records(HERE / "fixtures" / "synthetic_train.json")[0]
    row["synthetic"] = False
    path = tmp_path / "unprovenanced.json"
    path.write_text(json.dumps([row]), encoding="utf-8")
    with pytest.raises(ValueError, match="independent_label_provenance"):
        load_labelled_records(path)
    row["synthetic"] = True
    row["janus_prediction"] = "compatible"
    path.write_text(json.dumps([row]), encoding="utf-8")
    with pytest.raises(ValueError, match="forbidden pseudo-label"):
        load_labelled_records(path)


def test_split_groups_must_not_overlap() -> None:
    train_rows = load_labelled_records(HERE / "fixtures" / "synthetic_train.json")
    validation_rows = load_labelled_records(HERE / "fixtures" / "synthetic_validation.json")
    validation_rows[0]["split_group"] = train_rows[0]["split_group"]
    with pytest.raises(ValueError, match="split_group leakage"):
        assert_disjoint_groups(train_rows, validation_rows)
