"""Automated tests for E3 competitive lineage baselines.

Sprint Requirements:
• test_baselines.py — Fixture repositories for move, same-name collision,
  no rename, symbol deletion, and ambiguous mapping.
• Assert output has 1,325 rows per method or explicit documented exclusions.
• Test same-name ambiguity yields ambiguous, not arbitrary first match.
• Check no prediction field depends on JANUS compatibility verdict.
• Recompute coverage from CSV independently and match summary.
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Generator

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.conference.common.schema import read_predictions_csv
from experiments.conference.e3_baselines.baselines import (
    GitBaselineContext,
    run_baseline_b0,
    run_baseline_b1,
    run_baseline_b2,
    run_baseline_b3,
)
from experiments.conference.e3_baselines.schema import (
    NormalizedCase,
    compute_case_id,
    normalize_case,
    normalize_cases_list,
)


def _init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "--quiet", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "TestUser"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "test@example.com"], check=True)


def _commit_all(path: Path, msg: str) -> str:
    subprocess.run(["git", "-C", str(path), "add", "."], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "--quiet", "-m", msg], check=True)
    res = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    return res.stdout.strip()


# --------------------------------------------------------------------------- #
# Fixture Repositories
# --------------------------------------------------------------------------- #


@pytest.fixture
def move_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """Fixture: file move a.py -> b.py, symbol test_func preserved."""
    repo_dir = tmp_path / "move_repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    a_py = repo_dir / "a.py"
    a_py.write_text("def test_func(x):\n    return x + 1\n", encoding="utf-8")
    h_sha = _commit_all(repo_dir, "Initial commit with a.py")

    subprocess.run(["git", "-C", str(repo_dir), "mv", "a.py", "b.py"], check=True)
    t_sha = _commit_all(repo_dir, "Rename a.py to b.py")

    return repo_dir, h_sha, t_sha


@pytest.fixture
def collision_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """Fixture: same-name collision where two files define collision_func."""
    repo_dir = tmp_path / "collision_repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    (repo_dir / "mod_a.py").write_text("def collision_func(a):\n    return a\n", encoding="utf-8")
    (repo_dir / "mod_b.py").write_text("def collision_func(a, b=1):\n    return a + b\n", encoding="utf-8")
    sha = _commit_all(repo_dir, "Two definitions of collision_func")

    return repo_dir, sha, sha


@pytest.fixture
def no_rename_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """Fixture: file edited in place without rename."""
    repo_dir = tmp_path / "no_rename_repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    target_py = repo_dir / "steady.py"
    target_py.write_text("def steady_fn(x):\n    return x\n", encoding="utf-8")
    h_sha = _commit_all(repo_dir, "Initial steady")

    target_py.write_text("def steady_fn(x, y=10):\n    return x + y\n", encoding="utf-8")
    t_sha = _commit_all(repo_dir, "Update steady in place")

    return repo_dir, h_sha, t_sha


@pytest.fixture
def deletion_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """Fixture: file a.py renamed to b.py, but symbol deleted_fn was removed."""
    repo_dir = tmp_path / "deletion_repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    a_py = repo_dir / "a.py"
    a_py.write_text("def deleted_fn(x):\n    return x\n", encoding="utf-8")
    h_sha = _commit_all(repo_dir, "Initial with deleted_fn")

    subprocess.run(["git", "-C", str(repo_dir), "mv", "a.py", "b.py"], check=True)
    (repo_dir / "b.py").write_text("def new_different_fn(x):\n    return x\n", encoding="utf-8")
    t_sha = _commit_all(repo_dir, "Rename and delete symbol")

    return repo_dir, h_sha, t_sha


# --------------------------------------------------------------------------- #
# Unit Tests on Fixtures
# --------------------------------------------------------------------------- #


def test_b0_exact_path_symbol(move_repo: tuple[Path, str, str], no_rename_repo: tuple[Path, str, str]) -> None:
    """Test B0 maps in-place definitions but abstains on moved files."""
    # Test on move_repo: a.py moved to b.py
    repo_dir, h_sha, t_sha = move_repo
    context = GitBaselineContext(repo_dir.parent)
    case_moved = NormalizedCase(
        case_id="case-move",
        repository=repo_dir.name,
        historical_sha=h_sha,
        target_sha=t_sha,
        old_path="a.py",
        old_symbol="test_func",
        target_path="b.py",
        target_symbol="test_func",
        structural_event_type="MOVE",
        historical_usage={"snippet": "test_func(1)", "callee": "test_func"},
    )
    b0_pred = run_baseline_b0(case_moved, context)
    assert b0_pred.identity_status == "unresolved"
    assert b0_pred.compatibility_status == "abstain"
    assert b0_pred.error_code == "PATH_OR_SYMBOL_ABSENT"

    # Test on no_rename_repo: steady.py modified in place
    repo_dir2, h_sha2, t_sha2 = no_rename_repo
    context2 = GitBaselineContext(repo_dir2.parent)
    case_steady = NormalizedCase(
        case_id="case-steady",
        repository=repo_dir2.name,
        historical_sha=h_sha2,
        target_sha=t_sha2,
        old_path="steady.py",
        old_symbol="steady_fn",
        target_path="steady.py",
        target_symbol="steady_fn",
        structural_event_type="NONE",
        historical_usage={"snippet": "steady_fn(5)", "callee": "steady_fn"},
    )
    b0_steady = run_baseline_b0(case_steady, context2)
    assert b0_steady.identity_status == "mapped"
    assert b0_steady.mapped_target_path == "steady.py"
    assert b0_steady.compatibility_status == "compatible"


def test_b1_same_name_collision_ambiguity(collision_repo: tuple[Path, str, str]) -> None:
    """Test that B1 produces explicit ambiguity on same-name collision, never arbitrary match."""
    repo_dir, h_sha, t_sha = collision_repo
    context = GitBaselineContext(repo_dir.parent)
    case = NormalizedCase(
        case_id="case-collision",
        repository=repo_dir.name,
        historical_sha=h_sha,
        target_sha=t_sha,
        old_path="old_mod.py",
        old_symbol="collision_func",
        target_path="mod_a.py",
        target_symbol="collision_func",
        structural_event_type="MOVE",
        historical_usage={"snippet": "collision_func(1)", "callee": "collision_func"},
    )
    b1_pred = run_baseline_b1(case, context)
    assert b1_pred.identity_status == "ambiguous"
    assert b1_pred.compatibility_status == "abstain"
    assert b1_pred.error_code == "AMBIGUOUS_NAME_COLLISION"

    # Verify deterministic tie handling recorded in evidence
    evidence = json.loads(b1_pred.evidence)
    assert evidence["candidates_count"] == 2
    assert evidence["candidate_paths"] == ["mod_a.py", "mod_b.py"]


def test_b2_vs_b3_symbol_deletion(deletion_repo: tuple[Path, str, str]) -> None:
    """Test that B2 maps file identity even if symbol is deleted, while B3 enforces symbol continuity."""
    repo_dir, h_sha, t_sha = deletion_repo
    context = GitBaselineContext(repo_dir.parent)
    case = NormalizedCase(
        case_id="case-deleted",
        repository=repo_dir.name,
        historical_sha=h_sha,
        target_sha=t_sha,
        old_path="a.py",
        old_symbol="deleted_fn",
        target_path="b.py",
        target_symbol="deleted_fn",
        structural_event_type="MOVE",
        historical_usage={"snippet": "deleted_fn(1)", "callee": "deleted_fn"},
    )

    # B2 maps file rename a.py -> b.py, but compatibility abstains because symbol is gone
    b2_pred = run_baseline_b2(case, context)
    assert b2_pred.identity_status == "mapped"
    assert b2_pred.mapped_target_path == "b.py"
    assert b2_pred.mapped_target_symbol == "deleted_fn"
    assert b2_pred.compatibility_status == "abstain"
    assert b2_pred.error_code == "SYMBOL_ABSENT_IN_RENAMED_FILE"

    # B3 requires symbol continuity: rejects mapping because symbol is gone
    b3_pred = run_baseline_b3(case, context)
    assert b3_pred.identity_status == "unresolved"
    assert b3_pred.mapped_target_path == ""
    assert b3_pred.compatibility_status == "abstain"
    assert b3_pred.error_code == "SYMBOL_CONTINUITY_BROKEN"


def test_b2_and_b3_successful_move(move_repo: tuple[Path, str, str]) -> None:
    """Test that B2 and B3 successfully map a genuine file move with symbol continuity."""
    repo_dir, h_sha, t_sha = move_repo
    context = GitBaselineContext(repo_dir.parent)
    case = NormalizedCase(
        case_id="case-move-success",
        repository=repo_dir.name,
        historical_sha=h_sha,
        target_sha=t_sha,
        old_path="a.py",
        old_symbol="test_func",
        target_path="b.py",
        target_symbol="test_func",
        structural_event_type="MOVE",
        historical_usage={"snippet": "test_func(1)", "callee": "test_func"},
    )

    b2_pred = run_baseline_b2(case, context)
    assert b2_pred.identity_status == "mapped"
    assert b2_pred.mapped_target_path == "b.py"
    assert b2_pred.compatibility_status == "compatible"

    b3_pred = run_baseline_b3(case, context)
    assert b3_pred.identity_status == "mapped"
    assert b3_pred.mapped_target_path == "b.py"
    assert b3_pred.compatibility_status == "compatible"


def test_schema_missing_case_id_fails_loudly() -> None:
    """Test that normalize_case fails loudly on missing required fields or missing case_id."""
    with pytest.raises(ValueError, match="missing required field 'repository'"):
        normalize_case({"historical_sha": "a", "target_sha": "b", "old_path": "c", "old_symbol": "d"})

    with pytest.raises(ValueError, match="missing required 'case_id' under require_existing_id=True"):
        normalize_case(
            {"repository": "r", "historical_sha": "a", "target_sha": "b", "old_path": "c", "old_symbol": "d"},
            require_existing_id=True,
        )


def test_independent_of_janus_verdict() -> None:
    """Test that baseline predictions do not copy or depend on JANUS verdicts."""
    case_with_janus_outcome = NormalizedCase(
        case_id="case-oracle-check",
        repository="dummy",
        historical_sha="0000",
        target_sha="1111",
        old_path="old.py",
        old_symbol="fn",
        target_path="new.py",
        target_symbol="fn",
        structural_event_type="MOVE",
        historical_usage={"snippet": "fn()", "callee": "fn"},
        static_only_outcome="compatible_fake_oracle",
        janus_lineage_outcome="mapped_compatible_fake_oracle",
    )
    context = GitBaselineContext()
    # Without repos_cache, B0 checks exact path; old != new so unresolved
    b0 = run_baseline_b0(case_with_janus_outcome, context)
    assert b0.identity_status == "unresolved"
    assert "fake_oracle" not in b0.compatibility_status
    assert "fake_oracle" not in b0.evidence


def test_cache_miss_never_uses_embedded_target_or_git_evidence() -> None:
    """All baselines fail closed without an independently cloned repository."""
    case = NormalizedCase(
        case_id="case-cache-miss",
        repository="missing",
        historical_sha="0000",
        target_sha="1111",
        old_path="old.py",
        old_symbol="fn",
        target_path="oracle_target.py",
        target_symbol="oracle_fn",
        structural_event_type="MOVE",
        historical_usage={"snippet": "fn()", "callee": "fn"},
        git_evidence={
            "evidence_source": "git_rename",
            "target_path": "oracle_target.py",
            "target_source": "def fn():\n    return True\n",
        },
    )
    context = GitBaselineContext()
    for baseline in (run_baseline_b0, run_baseline_b1, run_baseline_b2, run_baseline_b3):
        prediction = baseline(case, context)
        assert prediction.identity_status == "unresolved"
        assert prediction.mapped_target_path == ""
        assert "oracle_target.py" not in prediction.evidence


# --------------------------------------------------------------------------- #
# End-to-End Dataset Invariant Tests
# --------------------------------------------------------------------------- #


def test_frozen_predictions_dataset_row_counts() -> None:
    """Assert output has 1,325 rows per method (5,300 total) matching contract."""
    pred_path = Path(__file__).resolve().parent / "baseline_predictions.csv"
    assert pred_path.exists(), "baseline_predictions.csv must exist"

    records = read_predictions_csv(pred_path)
    assert len(records) == 5300, f"Expected 5,300 records (1,325 * 4), found {len(records)}"

    methods_count: dict[str, int] = {}
    case_ids_per_method: dict[str, set[str]] = {}
    for r in records:
        methods_count[r.method] = methods_count.get(r.method, 0) + 1
        case_ids_per_method.setdefault(r.method, set()).add(r.case_id)

    assert set(methods_count.keys()) == {"B0", "B1", "B2", "B3"}
    for method, count in methods_count.items():
        assert count == 1325, f"Method {method} has {count} rows; expected 1325"
        assert len(case_ids_per_method[method]) == 1325, f"Method {method} has duplicate case IDs"


def test_recompute_coverage_independently_matches_summary() -> None:
    """Recompute coverage and metric counts independently from predictions CSV and verify match."""
    pred_path = Path(__file__).resolve().parent / "baseline_predictions.csv"
    comp_path = Path(__file__).resolve().parent / "baseline_comparison.csv"
    assert pred_path.exists() and comp_path.exists()

    records = read_predictions_csv(pred_path)
    with open(comp_path, "r", encoding="utf-8") as f:
        summary_rows = list(csv.DictReader(f))

    summary_by_method = {row["method"]: row for row in summary_rows}

    for method in ["B0", "B1", "B2", "B3"]:
        method_records = [r for r in records if r.method == method]
        assert len(method_records) == 1325

        mapped = sum(1 for r in method_records if r.identity_status == "mapped")
        ambiguous = sum(1 for r in method_records if r.identity_status == "ambiguous")
        unresolved = sum(1 for r in method_records if r.identity_status == "unresolved")
        compatible = sum(1 for r in method_records if r.compatibility_status == "compatible")
        incompatible = sum(1 for r in method_records if r.compatibility_status == "incompatible")
        abstained = sum(1 for r in method_records if r.compatibility_status == "abstain")
        unsupported = sum(1 for r in method_records if r.compatibility_status == "unsupported")

        expected = summary_by_method[method]
        assert mapped == int(expected["mapped_identities"]), f"Mismatch mapped for {method}"
        assert ambiguous == int(expected["ambiguous_cases"]), f"Mismatch ambiguous for {method}"
        assert unresolved == int(expected["unresolved_cases"]), f"Mismatch unresolved for {method}"
        assert compatible == int(expected["compatible_count"]), f"Mismatch compatible for {method}"
        assert incompatible == int(expected["incompatible_count"]), f"Mismatch incompatible for {method}"
        assert abstained == int(expected["abstained_count"]), f"Mismatch abstained for {method}"
        assert unsupported == int(expected["unsupported_count"]), f"Mismatch unsupported for {method}"

        recomputed_coverage = (compatible + incompatible) / 1325.0
        expected_coverage = float(expected["decision_coverage"])
        assert abs(recomputed_coverage - expected_coverage) < 1e-4
