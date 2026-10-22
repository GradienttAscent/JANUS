"""Integrity tests for the controlled synthetic study."""

from experiments.conference.ml_extension.controlled_study.run import _static_abstentions, _static_score, build_dataset, validate_dataset


def test_controlled_dataset_has_disjoint_templates_and_ambiguous_cases() -> None:
    rows = build_dataset(queries_per_template=2)
    validate_dataset(rows)
    assert {row["label"] for row in rows} == {"compatible", "incompatible", "ambiguous"}
    assert not ({row["template"] for row in rows if row["split"] == "train"} & {row["template"] for row in rows if row["split"] == "test"})


def test_each_pairwise_query_contains_both_binary_classes() -> None:
    rows = build_dataset(queries_per_template=1)
    for query_id in {row["query_id"] for row in rows}:
        assert {row["label"] for row in rows if row["query_id"] == query_id} == {"compatible", "incompatible", "ambiguous"}


def test_static_baseline_uses_source_binding_and_abstains_on_dynamic_calls() -> None:
    rows = build_dataset(queries_per_template=1)
    binary = [row for row in rows if row["label"] != "ambiguous"]
    ambiguous = [row for row in rows if row["label"] == "ambiguous"]
    assert all(_static_score(row) == (row["label"] == "incompatible") for row in binary)
    assert all(_static_score(row) == 0.5 for row in ambiguous)
    assert _static_abstentions(rows)["abstained_N"] == len(ambiguous)
