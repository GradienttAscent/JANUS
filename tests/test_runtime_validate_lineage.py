"""Tests for deterministic RQ3 sample selection and confidence intervals."""

from experiments.structural.runtime_validate_lineage import select_sample, wilson


def _item(identifier, repository="repo", structural_type="MOVE", decision="compatible"):
    return {"case_id": identifier, "repository": repository, "structural_type": structural_type, "lineage_static_decision": decision}


def test_selection_keeps_rare_type_and_incompatible_strata():
    population = [_item("incompatible", decision="incompatible"), _item("reexport", structural_type="RE_EXPORT")]
    population.extend(_item(f"move-{index}", repository=f"repo-{index % 3}") for index in range(20))
    sample = select_sample(population, size=8, seed=7)
    assert {item["case_id"] for item in sample} >= {"incompatible", "reexport"}
    assert len(sample) == 8
    assert select_sample(population, size=8, seed=7) == sample


def test_wilson_interval_contains_observed_rate():
    lower, upper = wilson(8, 10)
    assert lower < 0.8 < upper
