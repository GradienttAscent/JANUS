"""Provenance-first mining of real Python structural evolution.

This module deliberately recognizes only evidence that Git or the target source
states explicitly.  It never links symbols merely because their names look
similar.  The resulting records are evidence candidates, not compatibility
ground truth: runtime or blinded human review is required for that.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Optional

from janus.evolution.git_miner import (
    GitError,
    GitRepository,
    call_reaches_symbol,
    extract_call_sites,
    extract_definitions,
    module_matches,
    run_git,
)
from janus.scoring.engine import assess_compatibility


@dataclass(frozen=True)
class LineageEdge:
    """One explicit structural-continuity claim with source provenance."""

    event_type: str
    historical_commit: str
    target_commit: str
    old_path: str
    old_symbol: str
    target_path: str
    target_symbol: str
    provenance: str
    evidence_source: str


def _source_at(repository: GitRepository, revision: str, path: str) -> str | None:
    try:
        return str(run_git(repository.path, "show", f"{revision}:{path}"))
    except GitError:
        return None


def _changed_paths(repository: GitRepository, parent: str, commit: str) -> list[tuple[str, str, str]]:
    """Return Python path changes, preserving Git's rename score as provenance."""
    # A low threshold retains materially edited file moves as ambiguous controls.
    # It is never itself treated as proof of symbol continuity.
    output = str(run_git(repository.path, "diff-tree", "--no-commit-id", "-r", "-M20%", "--name-status", parent, commit, "--", "*.py"))
    changes = []
    for line in output.splitlines():
        fields = line.split("\t")
        if not fields:
            continue
        status = fields[0]
        if status.startswith("R") and len(fields) == 3 and fields[1].endswith(".py") and fields[2].endswith(".py"):
            changes.append((status, fields[1], fields[2]))
        elif len(fields) == 2 and fields[1].endswith(".py"):
            changes.append((status, fields[1], fields[1]))
    return changes


def _commits(repository: GitRepository, revision: str) -> Iterable[tuple[str, str]]:
    # A MOVE requires Git rename evidence.  Asking Git for only commits that
    # contain a rename avoids a subprocess per ordinary source edit while still
    # retaining every candidate under this miner's eligibility definition.
    output = str(run_git(repository.path, "log", "--format=%H %P", "--diff-filter=R", "-M20%", revision, "--", "*.py"))
    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 2:
            yield parts[0], parts[1]


def _explicit_forwarders(source: str) -> dict[str, tuple[str, str]]:
    """Find direct aliases and one-expression forwarding wrappers.

    Returned values are ``(event_type, replacement_expression)``.  These are
    syntactic facts in the target source, not behavioral equivalence claims.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    edges: dict[str, tuple[str, str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            replacement = ast.unparse(node.value)
            if replacement and replacement != node.targets[0].id:
                edges[node.targets[0].id] = ("ALIAS", replacement)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and len(node.body) == 1:
            statement = node.body[0]
            call = statement.value if isinstance(statement, ast.Return) else None
            if isinstance(call, ast.Call):
                replacement = ast.unparse(call.func)
                if replacement and replacement != node.name:
                    edges[node.name] = ("WRAPPER", replacement)
    return edges


def _reexports(source: str) -> dict[str, str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    edges: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or not node.module or any(alias.name == "*" for alias in node.names):
            continue
        for alias in node.names:
            edges[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return edges


def _find_module_path(repository: GitRepository, commit: str, module: str) -> str | None:
    for path in sorted(repository.python_files(commit)):
        if module_matches(module, path):
            return path
    return None


def _usages(repository: GitRepository, edge: LineageEdge, limit: int) -> list[dict[str, object]]:
    try:
        # Search the historical tree in Git rather than loading every Python
        # blob for each structural candidate.
        matched = str(run_git(repository.path, "grep", "-l", "-w", edge.old_symbol, edge.historical_commit, "--", "*.py"))
    except GitError:
        return []
    usages: list[dict[str, object]] = []
    paths = []
    for line in matched.splitlines():
        # With a tree-ish argument Git prefixes paths as ``<tree>:<path>``.
        _, separator, candidate = line.partition(":")
        path = candidate if separator else line
        if path.endswith(".py"):
            paths.append(path)
    for path in sorted(paths):
        source = _source_at(repository, edge.historical_commit, path)
        if source is None:
            continue
        bound, aliases = call_reaches_symbol(source, path, edge.old_symbol, edge.old_path)
        if not bound and not aliases:
            continue
        for site in extract_call_sites(source, path, edge.old_symbol, edge.old_path, limit - len(usages)):
            usages.append({"path": site.path, "line": site.line, "snippet": site.snippet, "callee": site.callee})
            if len(usages) >= limit:
                return usages
    return usages


def mine_structural_edges(
    repository: GitRepository,
    revision: str,
    usage_limit: int = 1,
    *,
    enabled_event_types: Optional[set[str]] = None
) -> tuple[list[dict], dict[str, int]]:
    """Mine all usage-backed, real structural candidates reachable from a pin.

    A Git file rename yields MOVE edges only for symbols present in both old and
    new files.  Target-source re-exports, aliases, and wrappers add a second
    explicit edge type.  Candidates lacking such proof are retained as
    ``AMBIGUOUS`` controls rather than promoted to lineage.

    Args:
        repository: Git repository to mine from
        revision: Commit hash to mine from
        usage_limit: Maximum number of usage sites per edge
        enabled_event_types: Set of event types to include (ALIAS, MOVE, RE_EXPORT,
                            WRAPPER, AMBIGUOUS). If None, all types are included.
    """
    records: list[dict] = []
    exclusions: Counter = Counter()
    seen: set[tuple[str, str, str, str, str]] = set()

    # Default to all event types if not specified
    if enabled_event_types is None:
        enabled_event_types = {"ALIAS", "MOVE", "RE_EXPORT", "WRAPPER", "AMBIGUOUS"}

    for commit, parent in _commits(repository, revision):
        for status, old_path, new_path in _changed_paths(repository, parent, commit):
            old_source = _source_at(repository, parent, old_path)
            new_source = _source_at(repository, commit, new_path)
            if old_source is None or new_source is None:
                exclusions["missing_blob"] += 1
                continue
            old_defs = extract_definitions(old_source)
            new_defs = extract_definitions(new_source)
            forwarders = _explicit_forwarders(new_source)
            reexports = _reexports(new_source)
            candidates: list[LineageEdge] = []
            if status.startswith("R"):
                for symbol in sorted(set(old_defs) & set(new_defs)):
                    candidates.append(LineageEdge("MOVE", parent, commit, old_path, symbol, new_path, symbol, status, "git_rename"))
            for symbol in sorted(old_defs):
                if symbol in reexports:
                    module, _, target_symbol = reexports[symbol].rpartition(".")
                    target_path = _find_module_path(repository, commit, module)
                    if target_path:
                        candidates.append(LineageEdge("RE_EXPORT", parent, commit, old_path, symbol, target_path, target_symbol, reexports[symbol], "target_import"))
                if symbol in forwarders:
                    kind, target_symbol = forwarders[symbol]
                    candidates.append(LineageEdge(kind, parent, commit, old_path, symbol, new_path, target_symbol, target_symbol, "target_forwarder"))
            if not candidates and status.startswith("R"):
                for symbol in sorted(old_defs):
                    candidates.append(LineageEdge("AMBIGUOUS", parent, commit, old_path, symbol, new_path, "", status, "git_rename_without_symbol_continuity"))

            # Filter candidates based on enabled event types
            if enabled_event_types is not None:
                candidates = [edge for edge in candidates if edge.event_type in enabled_event_types]

            for edge in candidates:
                key = (edge.historical_commit, edge.target_commit, edge.old_path, edge.old_symbol, edge.event_type)
                if key in seen:
                    continue
                seen.add(key)
                usages = _usages(repository, edge, usage_limit)
                if not usages:
                    exclusions["no_historical_usage"] += 1
                    continue
                target_source = _source_at(repository, commit, edge.target_path) or ""
                old_path_at_target = _source_at(repository, commit, edge.old_path)
                # STATIC-ONLY has no cross-path identity resolution.  A move can
                # be mapped by lineage, but that alone does not prove that an
                # old import or call still works at the target revision.
                static_outcome = "abstain"
                if edge.old_path == edge.target_path and edge.old_symbol in extract_definitions(target_source):
                    try:
                        static = assess_compatibility(old_source, target_source, str(usages[0]["snippet"]), str(usages[0]["callee"]))
                        static_outcome = "compatible" if static.compatible else "incompatible"
                    except (SyntaxError, ValueError):
                        static_outcome = "unsupported"
                if edge.event_type == "RE_EXPORT" and old_path_at_target is not None:
                    lineage_outcome = "compatible_by_explicit_reexport"
                elif edge.event_type == "AMBIGUOUS":
                    lineage_outcome = "abstain"
                else:
                    lineage_outcome = static_outcome if static_outcome != "abstain" else "mapped_abstain"
                records.append({
                    "repository": repository.path.name,
                    "historical_sha": edge.historical_commit,
                    "target_sha": edge.target_commit,
                    "old_path": edge.old_path,
                    "old_symbol": edge.old_symbol,
                    "target_path": edge.target_path,
                    "target_symbol": edge.target_symbol,
                    "structural_event_type": edge.event_type,
                    "git_evidence": {**asdict(edge), "target_source": target_source, "old_source": old_source},
                    "historical_usages": usages,
                    "static_only_outcome": static_outcome,
                    "janus_lineage_outcome": lineage_outcome,
                    "reference_evidence": "explicit_git_or_target_source_lineage" if edge.event_type != "AMBIGUOUS" else "ambiguous_negative_control",
                    "runtime": {"status": "not_run"},
                })
    return records, dict(sorted(exclusions.items()))
