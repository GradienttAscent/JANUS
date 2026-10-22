import subprocess

from janus.evolution.git_miner import GitRepository
from janus.structural.git_lineage import mine_structural_edges, select_lineage_candidate


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def test_unique_symbol_fallback_recovers_materially_edited_move(tmp_path):
    repo = tmp_path / "repo"; repo.mkdir(); _git(repo, "init", "--quiet")
    _git(repo, "config", "user.email", "test@example.invalid"); _git(repo, "config", "user.name", "test")
    (repo / "old.py").write_text("def f(x, y):\n return x+y\n\nA=1\n")
    (repo / "client.py").write_text("from old import f\nf(1, 2)\n")
    _git(repo, "add", "."); _git(repo, "commit", "--quiet", "-m", "old"); old = _git(repo, "rev-parse", "HEAD")
    _git(repo, "rm", "--quiet", "old.py"); (repo / "new.py").write_text("def f(x):\n return x\n\nB=2\n")
    _git(repo, "add", "."); _git(repo, "commit", "--quiet", "-m", "edited move"); new = _git(repo, "rev-parse", "HEAD")
    records, _ = mine_structural_edges(GitRepository(repo), new, allow_source_fallback=True)
    assert any(record["historical_sha"] == old and record["structural_event_type"] == "SOURCE_UNIQUE_MOVE" for record in records)


def test_unique_symbol_fallback_rejects_conflicting_added_definitions(tmp_path):
    repo = tmp_path / "repo"; repo.mkdir(); _git(repo, "init", "--quiet")
    _git(repo, "config", "user.email", "test@example.invalid"); _git(repo, "config", "user.name", "test")
    (repo / "old.py").write_text("def f(x):\n return x\n")
    (repo / "client.py").write_text("from old import f\nf(1)\n")
    _git(repo, "add", "."); _git(repo, "commit", "--quiet", "-m", "old")
    _git(repo, "rm", "--quiet", "old.py"); (repo / "one.py").write_text("def f(x):\n return x\n"); (repo / "two.py").write_text("def f(x):\n return x\n")
    _git(repo, "add", "."); _git(repo, "commit", "--quiet", "-m", "ambiguous")
    records, _ = mine_structural_edges(GitRepository(repo), _git(repo, "rev-parse", "HEAD"), allow_source_fallback=True)
    assert not any(record["structural_event_type"] == "SOURCE_UNIQUE_MOVE" for record in records)


def test_public_wrapper_definition_beats_unbindable_forward_target():
    candidate = {"old_symbol": "f", "target_path": "new.py", "target_symbol": "len", "structural_event_type": "WRAPPER", "git_evidence": {"target_source": "def f(value):\n return len(value)\n"}}
    selected, _ = select_lineage_candidate([candidate])
    assert selected["target_symbol"] == "f"
