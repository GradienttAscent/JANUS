from experiments.conference.ml_extension.compatibility_retrieval.run import build_groups


def test_groups_are_candidate_disjoint_and_template_disjoint() -> None:
    groups = build_groups()
    ids = [candidate["id"] for group in groups for candidate in group["candidates"]]
    assert len(ids) == len(set(ids))
    train = {group["template"] for group in groups if group["split"] == "train"}
    test = {group["template"] for group in groups if group["split"] == "test"}
    assert not train & test
