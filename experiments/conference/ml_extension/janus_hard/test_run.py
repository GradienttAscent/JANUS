"""Basic integrity checks for JANUS-Hard."""

from experiments.conference.ml_extension.janus_hard.run import _janus, build_dataset, validate_dataset


def test_janus_hard_has_group_disjoint_balanced_reference_labels() -> None:
    rows = build_dataset(variants=1)
    validate_dataset(rows)
    assert {row["label"] for row in rows} == {"compatible", "incompatible"}
    assert not ({row["template"] for row in rows if row["split"] == "train"} & {row["template"] for row in rows if row["split"] == "test"})


def test_janus_hard_exercises_abstention() -> None:
    rows = build_dataset(variants=1)
    assert "abstain" in {_janus(row) for row in rows}
