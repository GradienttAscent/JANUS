"""Lineage baselines B0, B1, B2, and B3 for conference evidence sprint.

Sprint Requirements:
• baselines.py — Implement B0 exact path+symbol; B1 global same-symbol; B2 Git file rename;
  B3 Git rename plus symbol continuity. Deterministic tie handling and explicit ambiguity.
• Output contracts: case_id, method, mapped_target_path, mapped_target_symbol,
  identity_status, compatibility_status, evidence, error_code.
• Never use JANUS decisions or gold labels as oracles.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.conference.common.schema import PredictionRecord
from experiments.conference.e3_baselines.schema import NormalizedCase
from janus.analysis.calls import extract_call
from janus.analysis.compatibility import validate_call
from janus.evolution.signatures import signature_from_source


# --------------------------------------------------------------------------- #
# AST & Compatibility Helpers
# --------------------------------------------------------------------------- #


def source_defines_symbol(source: str, symbol: str) -> bool:
    """Return True if source defines symbol as a top-level function or class."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == symbol:
                return True
    return False


def evaluate_call_compatibility(
    target_source: str, target_symbol: str, usage: dict[str, Any]
) -> tuple[str, str, str]:
    """Evaluate static call compatibility against the target source definition.

    Returns (compatibility_status, reason, error_code).
    """
    snippet = str(usage.get("snippet", "")).strip()
    callee = str(usage.get("callee", "")).strip()
    if not snippet or not callee:
        return "abstain", "Historical usage snippet or callee is empty", "EMPTY_USAGE"

    try:
        target = signature_from_source(target_source, target_symbol)
    except (SyntaxError, ValueError) as exc:
        return "abstain", f"Mapped target definition was not found or unparseable: {exc}", "TARGET_SIGNATURE_ERROR"

    try:
        call = extract_call(snippet, callee)
    except (SyntaxError, ValueError) as exc:
        return "unsupported", f"Historical call could not be extracted: {exc}", "CALL_EXTRACTION_ERROR"

    if call.has_starred_args or call.has_keyword_expansion:
        return (
            "unsupported",
            "Variadic call expansion (*args, **kwargs) is unsupported by static analysis",
            "VARIADIC_CALL_UNSUPPORTED",
        )

    verdict = validate_call(call, target)
    status = "compatible" if verdict.compatible else "incompatible"
    reason = (
        verdict.reasons[0]
        if verdict.reasons
        else "Historical call binds to mapped target signature."
    )
    return status, reason, ""


# --------------------------------------------------------------------------- #
# Git Querying & In-Memory Caches
# --------------------------------------------------------------------------- #


class GitBaselineContext:
    """Provides cached read-only Git operations across repositories and commits."""

    def __init__(self, repos_cache: Path | None = None) -> None:
        self.repos_cache = Path(repos_cache) if repos_cache else None
        self._diff_tree_cache: dict[tuple[str, str, str], list[tuple[str, str, str]]] = {}
        self._source_cache: dict[tuple[str, str, str], str | None] = {}
        self._symbol_search_cache: dict[tuple[str, str, str], list[str]] = {}
        self._file_exists_cache: dict[tuple[str, str, str], bool] = {}

    def repo_path(self, repo_name: str) -> Path | None:
        if not self.repos_cache:
            return None
        candidate = self.repos_cache / repo_name
        if (candidate / ".git").exists() or candidate.exists():
            return candidate
        return None

    def get_source(self, repo_name: str, revision: str, file_path: str) -> str | None:
        cache_key = (repo_name, revision, file_path)
        if cache_key in self._source_cache:
            return self._source_cache[cache_key]

        repo = self.repo_path(repo_name)
        if not repo:
            self._source_cache[cache_key] = None
            return None

        cmd = ["git", "-C", str(repo), "show", f"{revision}:{file_path}"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            content = proc.stdout
            self._source_cache[cache_key] = content
            return content

        self._source_cache[cache_key] = None
        return None

    def file_exists(self, repo_name: str, revision: str, file_path: str) -> bool:
        cache_key = (repo_name, revision, file_path)
        if cache_key in self._file_exists_cache:
            return self._file_exists_cache[cache_key]

        repo = self.repo_path(repo_name)
        if not repo:
            return False

        cmd = ["git", "-C", str(repo), "cat-file", "-e", f"{revision}:{file_path}"]
        proc = subprocess.run(cmd, capture_output=True, check=False)
        exists = proc.returncode == 0
        self._file_exists_cache[cache_key] = exists
        return exists

    def get_renames(
        self, repo_name: str, historical_sha: str, target_sha: str
    ) -> list[tuple[str, str, str]]:
        """Return all Python renames (status, old_path, new_path) between commits."""
        cache_key = (repo_name, historical_sha, target_sha)
        if cache_key in self._diff_tree_cache:
            return self._diff_tree_cache[cache_key]

        repo = self.repo_path(repo_name)
        if not repo:
            return []

        # Use 20% similarity threshold matching JANUS miner standards
        cmd = [
            "git",
            "-C",
            str(repo),
            "diff-tree",
            "--no-commit-id",
            "-r",
            "-M20%",
            "--name-status",
            historical_sha,
            target_sha,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            self._diff_tree_cache[cache_key] = []
            return []

        renames: list[tuple[str, str, str]] = []
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[0].startswith("R") and parts[1].endswith(".py") and parts[2].endswith(".py"):
                renames.append((parts[0], parts[1], parts[2]))

        self._diff_tree_cache[cache_key] = renames
        return renames

    def find_symbol_definitions(
        self, repo_name: str, target_sha: str, symbol: str
    ) -> list[str]:
        """Find all Python file paths in target_sha that define symbol."""
        cache_key = (repo_name, target_sha, symbol)
        if cache_key in self._symbol_search_cache:
            return self._symbol_search_cache[cache_key]

        repo = self.repo_path(repo_name)
        if not repo:
            return []

        # Exact definition pattern: def symbol( or class symbol(
        pattern = rf"^[ \t]*(def|class|async def)[ \t]+{re.escape(symbol)}\b"
        cmd = [
            "git",
            "-C",
            str(repo),
            "grep",
            "-l",
            "-E",
            pattern,
            target_sha,
            "--",
            "*.py",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            self._symbol_search_cache[cache_key] = []
            return []

        files: list[str] = []
        for line in proc.stdout.splitlines():
            # git grep output is '<tree_or_commit>:<path>'
            if ":" in line:
                _, path = line.split(":", 1)
                files.append(path)
            else:
                files.append(line)

        # Ensure deterministic, unique alphabetical order
        sorted_unique = sorted(set(files))
        self._symbol_search_cache[cache_key] = sorted_unique
        return sorted_unique


# --------------------------------------------------------------------------- #
# Baseline 0: Exact Path + Symbol (Zero Lineage / Direct Static)
# --------------------------------------------------------------------------- #


def run_baseline_b0(case: NormalizedCase, context: GitBaselineContext) -> PredictionRecord:
    """B0: Exact path + symbol. Assumes no rename or relocation occurred.

    Checks if old_path exists at target_sha and still defines old_symbol.
    """
    repo = context.repo_path(case.repository)
    target_source: str | None = None

    if repo and context.file_exists(case.repository, case.target_sha, case.old_path):
        target_source = context.get_source(case.repository, case.target_sha, case.old_path)
    elif not repo and case.old_path == case.target_path:
        # Fallback if cache absent and case records path did not change
        target_source = case.git_evidence.get("target_source")

    if target_source and source_defines_symbol(target_source, case.old_symbol):
        comp_status, reason, err = evaluate_call_compatibility(
            target_source, case.old_symbol, case.historical_usage
        )
        evidence = json.dumps({
            "strategy": "exact_path_symbol",
            "path": case.old_path,
            "symbol": case.old_symbol,
            "present_in_target": True,
            "compatibility_reason": reason,
        })
        return PredictionRecord(
            case_id=case.case_id,
            method="B0",
            mapped_target_path=case.old_path,
            mapped_target_symbol=case.old_symbol,
            identity_status="mapped",
            compatibility_status=comp_status,
            evidence=evidence,
            error_code=err,
        )

    evidence = json.dumps({
        "strategy": "exact_path_symbol",
        "path": case.old_path,
        "symbol": case.old_symbol,
        "present_in_target": False,
    })
    return PredictionRecord(
        case_id=case.case_id,
        method="B0",
        mapped_target_path="",
        mapped_target_symbol="",
        identity_status="unresolved",
        compatibility_status="abstain",
        evidence=evidence,
        error_code="PATH_OR_SYMBOL_ABSENT",
    )


# --------------------------------------------------------------------------- #
# Baseline 1: Global Same-Symbol (Naive Name-Based Baseline)
# --------------------------------------------------------------------------- #


def run_baseline_b1(case: NormalizedCase, context: GitBaselineContext) -> PredictionRecord:
    """B1: Global same-symbol search across the target repository commit.

    If exactly one file defines old_symbol: maps to (matched_path, old_symbol).
    If >1 files define old_symbol: explicit ambiguity (AMBIGUOUS_NAME_COLLISION).
    If 0 files define old_symbol: unresolved (SYMBOL_NOT_FOUND).
    """
    candidates = context.find_symbol_definitions(case.repository, case.target_sha, case.old_symbol)

    if not context.repo_path(case.repository) and not candidates:
        # Fallback if repo cache is absent: check embedded target_source
        target_src = case.git_evidence.get("target_source", "")
        if source_defines_symbol(target_src, case.old_symbol):
            candidates = [case.target_path]

    if len(candidates) == 1:
        matched_path = candidates[0]
        target_source = context.get_source(case.repository, case.target_sha, matched_path)
        if target_source is None and matched_path == case.target_path:
            target_source = case.git_evidence.get("target_source", "")

        if target_source:
            comp_status, reason, err = evaluate_call_compatibility(
                target_source, case.old_symbol, case.historical_usage
            )
            evidence = json.dumps({
                "strategy": "global_same_symbol",
                "matched_path": matched_path,
                "candidates_count": 1,
                "compatibility_reason": reason,
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B1",
                mapped_target_path=matched_path,
                mapped_target_symbol=case.old_symbol,
                identity_status="mapped",
                compatibility_status=comp_status,
                evidence=evidence,
                error_code=err,
            )

    if len(candidates) > 1:
        # Explicit ambiguity under same-name collision
        evidence = json.dumps({
            "strategy": "global_same_symbol",
            "candidate_paths": sorted(candidates),
            "candidates_count": len(candidates),
            "note": "Deterministic tie handling: abstaining due to multiple candidate files",
        })
        return PredictionRecord(
            case_id=case.case_id,
            method="B1",
            mapped_target_path="",
            mapped_target_symbol="",
            identity_status="ambiguous",
            compatibility_status="abstain",
            evidence=evidence,
            error_code="AMBIGUOUS_NAME_COLLISION",
        )

    evidence = json.dumps({
        "strategy": "global_same_symbol",
        "candidates_count": 0,
        "symbol": case.old_symbol,
    })
    return PredictionRecord(
        case_id=case.case_id,
        method="B1",
        mapped_target_path="",
        mapped_target_symbol="",
        identity_status="unresolved",
        compatibility_status="abstain",
        evidence=evidence,
        error_code="SYMBOL_NOT_FOUND",
    )


# --------------------------------------------------------------------------- #
# Baseline 2: Git File Rename (File Lineage Only)
# --------------------------------------------------------------------------- #


def run_baseline_b2(case: NormalizedCase, context: GitBaselineContext) -> PredictionRecord:
    """B2: Git file rename. Maps target path via Git diff-tree renames.

    Posits mapped_target_symbol = old_symbol without requiring symbol continuity.
    If the file was renamed, maps identity. If symbol is missing in renamed file,
    compatibility evaluation subsequently abstains.
    """
    repo = context.repo_path(case.repository)
    renames = []
    if repo:
        all_renames = context.get_renames(case.repository, case.historical_sha, case.target_sha)
        renames = [new_p for status, old_p, new_p in all_renames if old_p == case.old_path]
    elif case.git_evidence.get("evidence_source") == "git_rename":
        # Fallback to recorded git rename evidence if cache missing
        renames = [case.git_evidence.get("target_path", case.target_path)]

    if len(renames) == 1:
        new_path = renames[0]
        target_source = context.get_source(case.repository, case.target_sha, new_path)
        if target_source is None and new_path == case.target_path:
            target_source = case.git_evidence.get("target_source", "")

        # Check if old_symbol exists in the renamed file for compatibility evaluation
        if target_source and source_defines_symbol(target_source, case.old_symbol):
            comp_status, reason, err = evaluate_call_compatibility(
                target_source, case.old_symbol, case.historical_usage
            )
            evidence = json.dumps({
                "strategy": "git_file_rename",
                "old_path": case.old_path,
                "new_path": new_path,
                "symbol_defined_in_target": True,
                "compatibility_reason": reason,
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B2",
                mapped_target_path=new_path,
                mapped_target_symbol=case.old_symbol,
                identity_status="mapped",
                compatibility_status=comp_status,
                evidence=evidence,
                error_code=err,
            )
        else:
            # Identity is mapped to renamed file, but symbol absent inside it
            evidence = json.dumps({
                "strategy": "git_file_rename",
                "old_path": case.old_path,
                "new_path": new_path,
                "symbol_defined_in_target": False,
                "note": "File rename succeeded but symbol not defined in renamed target file",
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B2",
                mapped_target_path=new_path,
                mapped_target_symbol=case.old_symbol,
                identity_status="mapped",
                compatibility_status="abstain",
                evidence=evidence,
                error_code="SYMBOL_ABSENT_IN_RENAMED_FILE",
            )

    if len(renames) > 1:
        evidence = json.dumps({
            "strategy": "git_file_rename",
            "old_path": case.old_path,
            "candidate_new_paths": sorted(renames),
            "count": len(renames),
        })
        return PredictionRecord(
            case_id=case.case_id,
            method="B2",
            mapped_target_path="",
            mapped_target_symbol="",
            identity_status="ambiguous",
            compatibility_status="abstain",
            evidence=evidence,
            error_code="AMBIGUOUS_RENAME",
        )

    # No rename found; check if old_path exists unchanged
    if repo and context.file_exists(case.repository, case.target_sha, case.old_path):
        target_source = context.get_source(case.repository, case.target_sha, case.old_path)
        if target_source and source_defines_symbol(target_source, case.old_symbol):
            comp_status, reason, err = evaluate_call_compatibility(
                target_source, case.old_symbol, case.historical_usage
            )
            evidence = json.dumps({
                "strategy": "git_file_rename",
                "note": "No rename; retained unchanged in place",
                "path": case.old_path,
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B2",
                mapped_target_path=case.old_path,
                mapped_target_symbol=case.old_symbol,
                identity_status="mapped",
                compatibility_status=comp_status,
                evidence=evidence,
                error_code=err,
            )

    evidence = json.dumps({
        "strategy": "git_file_rename",
        "old_path": case.old_path,
        "rename_found": False,
    })
    return PredictionRecord(
        case_id=case.case_id,
        method="B2",
        mapped_target_path="",
        mapped_target_symbol="",
        identity_status="unresolved",
        compatibility_status="abstain",
        evidence=evidence,
        error_code="NO_GIT_RENAME",
    )


# --------------------------------------------------------------------------- #
# Baseline 3: Git Rename PLUS Symbol Continuity
# --------------------------------------------------------------------------- #


def run_baseline_b3(case: NormalizedCase, context: GitBaselineContext) -> PredictionRecord:
    """B3: Git file rename plus symbol continuity.

    Requires both that Git reports a rename old_path -> new_path AND that
    new_path contains a definition of old_symbol at target_sha.
    If the file was renamed but old_symbol was deleted/renamed, identity fails (unresolved).
    """
    repo = context.repo_path(case.repository)
    renames = []
    if repo:
        all_renames = context.get_renames(case.repository, case.historical_sha, case.target_sha)
        renames = [new_p for status, old_p, new_p in all_renames if old_p == case.old_path]
    elif case.git_evidence.get("evidence_source") == "git_rename":
        renames = [case.git_evidence.get("target_path", case.target_path)]

    if len(renames) == 1:
        new_path = renames[0]
        target_source = context.get_source(case.repository, case.target_sha, new_path)
        if target_source is None and new_path == case.target_path:
            target_source = case.git_evidence.get("target_source", "")

        # Symbol continuity requirement
        if target_source and source_defines_symbol(target_source, case.old_symbol):
            comp_status, reason, err = evaluate_call_compatibility(
                target_source, case.old_symbol, case.historical_usage
            )
            evidence = json.dumps({
                "strategy": "git_rename_plus_symbol_continuity",
                "old_path": case.old_path,
                "new_path": new_path,
                "symbol_continuity": True,
                "compatibility_reason": reason,
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B3",
                mapped_target_path=new_path,
                mapped_target_symbol=case.old_symbol,
                identity_status="mapped",
                compatibility_status=comp_status,
                evidence=evidence,
                error_code=err,
            )
        else:
            # File renamed, but symbol continuity failed
            evidence = json.dumps({
                "strategy": "git_rename_plus_symbol_continuity",
                "old_path": case.old_path,
                "new_path": new_path,
                "symbol_continuity": False,
                "reason": "Symbol not defined in renamed target file; continuity broken",
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B3",
                mapped_target_path="",
                mapped_target_symbol="",
                identity_status="unresolved",
                compatibility_status="abstain",
                evidence=evidence,
                error_code="SYMBOL_CONTINUITY_BROKEN",
            )

    if len(renames) > 1:
        evidence = json.dumps({
            "strategy": "git_rename_plus_symbol_continuity",
            "old_path": case.old_path,
            "candidate_new_paths": sorted(renames),
            "count": len(renames),
        })
        return PredictionRecord(
            case_id=case.case_id,
            method="B3",
            mapped_target_path="",
            mapped_target_symbol="",
            identity_status="ambiguous",
            compatibility_status="abstain",
            evidence=evidence,
            error_code="AMBIGUOUS_RENAME",
        )

    # No rename found; check unchanged in place
    if repo and context.file_exists(case.repository, case.target_sha, case.old_path):
        target_source = context.get_source(case.repository, case.target_sha, case.old_path)
        if target_source and source_defines_symbol(target_source, case.old_symbol):
            comp_status, reason, err = evaluate_call_compatibility(
                target_source, case.old_symbol, case.historical_usage
            )
            evidence = json.dumps({
                "strategy": "git_rename_plus_symbol_continuity",
                "note": "No rename; retained unchanged in place",
                "path": case.old_path,
                "symbol_continuity": True,
            })
            return PredictionRecord(
                case_id=case.case_id,
                method="B3",
                mapped_target_path=case.old_path,
                mapped_target_symbol=case.old_symbol,
                identity_status="mapped",
                compatibility_status=comp_status,
                evidence=evidence,
                error_code=err,
            )

    evidence = json.dumps({
        "strategy": "git_rename_plus_symbol_continuity",
        "old_path": case.old_path,
        "rename_found": False,
    })
    return PredictionRecord(
        case_id=case.case_id,
        method="B3",
        mapped_target_path="",
        mapped_target_symbol="",
        identity_status="unresolved",
        compatibility_status="abstain",
        evidence=evidence,
        error_code="NO_GIT_RENAME",
    )


# --------------------------------------------------------------------------- #
# Method Dispatcher
# --------------------------------------------------------------------------- #


BASELINE_REGISTRY = {
    "B0": run_baseline_b0,
    "B1": run_baseline_b1,
    "B2": run_baseline_b2,
    "B3": run_baseline_b3,
}


def run_baseline_method(
    method: str, case: NormalizedCase, context: GitBaselineContext
) -> PredictionRecord:
    """Run a specific baseline method on a normalized case."""
    if method not in BASELINE_REGISTRY:
        raise ValueError(
            f"Unknown baseline method {method!r}; supported: {sorted(BASELINE_REGISTRY)}"
        )
    return BASELINE_REGISTRY[method](case, context)
