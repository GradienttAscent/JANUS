"""Tests for provenance-only structural lineage mining."""

from __future__ import annotations

import subprocess
from pathlib import Path

from janus.evolution.git_miner import GitRepository
from janus.structural.git_lineage import mine_structural_edges, select_lineage_candidate


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def _commit(path: Path, message: str) -> None:
    _git(path, "add", ".")
    _git(path, "commit", "-m", message)


def test_git_rename_is_required_for_move_evidence(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "old.py").write_text("def run(value):\n    return value\n", encoding="utf-8")
    (repo / "caller.py").write_text("from old import run\nrun(1)\n", encoding="utf-8")
    _commit(repo, "add old api")
    _git(repo, "mv", "old.py", "new.py")
    _commit(repo, "move api")

    cases, excluded = mine_structural_edges(GitRepository(repo), "HEAD")

    assert excluded.get("no_historical_usage", 0) == 0
    move = next(case for case in cases if case["structural_event_type"] == "MOVE")
    assert move["old_path"] == "old.py"
    assert move["target_path"] == "new.py"
    assert move["git_evidence"]["provenance"].startswith("R")
    assert move["static_only_outcome"] == "abstain"
    assert move["janus_lineage_outcome"] == "mapped_abstain"


def test_ambiguous_rename_control_is_not_promoted_to_lineage(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "old.py").write_text("def old_name(value):\n    return value\n", encoding="utf-8")
    (repo / "caller.py").write_text("from old import old_name\nold_name(1)\n", encoding="utf-8")
    _commit(repo, "add old api")
    _git(repo, "mv", "old.py", "new.py")
    (repo / "new.py").write_text("def new_name(value):\n    return value\n", encoding="utf-8")
    _commit(repo, "rename without proof")

    cases, _ = mine_structural_edges(GitRepository(repo), "HEAD")

    ambiguous = next(case for case in cases if case["structural_event_type"] == "AMBIGUOUS")
    assert ambiguous["janus_lineage_outcome"] == "abstain"
    assert ambiguous["reference_evidence"] == "ambiguous_negative_control"


def test_same_path_wrapper_is_resolved_by_static_before_lineage(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "api.py").write_text("def run(value):\n    return value\n", encoding="utf-8")
    (repo / "old.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "caller.py").write_text("from api import run\nrun(1)\n", encoding="utf-8")
    _commit(repo, "add api")
    _git(repo, "mv", "old.py", "new.py")
    (repo / "moved.py").write_text("def replacement(value):\n    return value\n", encoding="utf-8")
    (repo / "api.py").write_text("from moved import replacement\ndef run(value):\n    return replacement(value)\n", encoding="utf-8")
    _commit(repo, "add explicit wrapper beside a move")

    cases, _ = mine_structural_edges(GitRepository(repo), "HEAD")

    wrapper = next(case for case in cases if case["structural_event_type"] == "WRAPPER")
    assert wrapper["static_only_outcome"] == "compatible"
    assert wrapper["janus_lineage_outcome"] == "compatible"


def _candidate(event_type: str, target_symbol: str, target_source: str) -> dict:
    return {
        "structural_event_type": event_type,
        "old_path": "old.py",
        "old_symbol": "f",
        "target_path": "new.py",
        "target_symbol": target_symbol,
        "git_evidence": {"target_source": target_source},
    }


def test_candidate_selection_prefers_the_source_defined_public_wrapper_identity():
    public = _candidate("MOVE", "f", "def g(x):\n    return x\n\ndef f(x):\n    return g(x)\n")
    delegated = _candidate("WRAPPER", "g", public["git_evidence"]["target_source"])

    selected, trace = select_lineage_candidate([public, delegated])

    assert selected is public
    assert trace == {
        "candidate_count": 2,
        "candidates": ["MOVE:new.py#f", "WRAPPER:new.py#g"],
        "selection": "source_defined_public_identity",
    }


def test_candidate_selection_abstains_for_competing_delegated_targets():
    first = _candidate("WRAPPER", "g", "def g(x):\n    return x\n")
    second = _candidate("WRAPPER", "h", "def h(x):\n    return x\n")

    selected, trace = select_lineage_candidate([first, second])

    assert selected is None
    assert trace["selection"] == "unresolved"


def test_candidate_selection_accepts_a_sole_alias_target():
    alias = _candidate("ALIAS", "g", "def g(x):\n    return x\n\nf = g\n")

    selected, trace = select_lineage_candidate([alias])

    assert selected is alias
    assert trace["selection"] == "sole_source_backed_candidate"


def test_candidate_selection_accepts_a_sole_reexport_target():
    reexport = _candidate("RE_EXPORT", "f", "def f(x):\n    return x\n")

    selected, trace = select_lineage_candidate([reexport])

    assert selected is reexport
    assert trace["selection"] == "source_defined_public_identity"


def test_candidate_selection_rejects_a_deleted_symbol():
    deleted = _candidate("AMBIGUOUS", "", "def g(x):\n    return x\n")

    selected, trace = select_lineage_candidate([deleted])

    assert selected is None
    assert trace["selection"] == "unresolved"
