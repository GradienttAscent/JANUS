"""Tests for lineage-to-static coverage composition."""

from janus.structural.composition import analyze_composition, compose_case


def _case(target: str = "def replacement(value, *, mode): ...", usage: str = "old(1)"):
    return {
        "repository": "repo",
        "historical_sha": "old",
        "target_sha": "new",
        "old_path": "old.py",
        "old_symbol": "old",
        "target_path": "new.py",
        "target_symbol": "replacement",
        "structural_event_type": "MOVE",
        "historical_usages": [{"snippet": usage, "callee": "old"}],
        "static_only_outcome": "abstain",
        "git_evidence": {"target_source": target, "evidence_source": "git_rename", "provenance": "R100"},
    }


def test_lineage_mapping_then_static_reports_incompatible_binding():
    record = compose_case(_case())
    assert record["lineage_mapping"] == "success"
    assert record["target_definition"] == "found"
    assert record["static_after_lineage"] == "incompatible"
    assert "Missing required argument" in record["static_reason"]


def test_composition_reports_coverage_without_claiming_correctness():
    analysis = analyze_composition([_case(), _case(target="def replacement(value): ...")])
    assert analysis["overall"]["direct_static_resolved"] == 0
    assert analysis["overall"]["lineage_static_resolved"] == 2
    assert analysis["overall"]["absolute_coverage_increase"] == 1.0
    assert "not compatibility ground truth" in analysis["claim_boundary"]
