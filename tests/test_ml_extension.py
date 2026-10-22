"""Pytest forwarder for the ML extension safeguards."""

from experiments.conference.ml_extension.test_ml_extension import (
    test_features_reject_labels_and_janus_predictions,
    test_load_rejects_unprovenanced_or_pseudo_labelled_records,
    test_preprocessing_is_fit_on_training_only,
    test_split_groups_must_not_overlap,
    test_synthetic_smoke_training_and_inference_execute,
)

__all__ = [
    "test_features_reject_labels_and_janus_predictions",
    "test_load_rejects_unprovenanced_or_pseudo_labelled_records",
    "test_preprocessing_is_fit_on_training_only",
    "test_split_groups_must_not_overlap",
    "test_synthetic_smoke_training_and_inference_execute",
]
