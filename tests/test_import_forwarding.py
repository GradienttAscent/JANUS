from __future__ import annotations

import subprocess
from pathlib import Path

from janus.evolution.git_miner import GitRepository
from janus.structural.git_lineage import _resolve_import_target


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def test_import_forwarding_resolves_alias_chain_and_rejects_cycle(tmp_path: Path):
    repo = tmp_path / "repo"; repo.mkdir(); _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com"); _git(repo, "config", "user.name", "Test")
    (repo / "impl.py").write_text("def implementation(value):\n    return value\n")
    (repo / "middle.py").write_text("from impl import implementation as forwarded\n")
    (repo / "api.py").write_text("from middle import forwarded as public\n")
    (repo / "cycle_a.py").write_text("from cycle_b import x\n")
    (repo / "cycle_b.py").write_text("from cycle_a import x\n")
    _git(repo, "add", "."); _git(repo, "commit", "-m", "fixture")
    git_repo = GitRepository(repo)
    assert _resolve_import_target(git_repo, "HEAD", "api", "public") == ("impl.py", "implementation")
    assert _resolve_import_target(git_repo, "HEAD", "cycle_a", "x") is None
