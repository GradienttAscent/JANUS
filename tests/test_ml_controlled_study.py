"""Pytest forwarder for controlled-study integrity tests."""

from experiments.conference.ml_extension.controlled_study.test_run import (
    test_controlled_dataset_has_disjoint_templates_and_ambiguous_cases,
    test_each_pairwise_query_contains_both_binary_classes,
)

__all__ = ["test_controlled_dataset_has_disjoint_templates_and_ambiguous_cases", "test_each_pairwise_query_contains_both_binary_classes"]
