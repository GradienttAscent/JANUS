"""Conservative, source-verified reference analysis for blinded E4 cases.

This module intentionally uses only the historical identity and target SHA from
the review packet. It never reads packet target paths/symbols, JANUS outcomes,
or E3 predictions to recover a reference candidate.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Candidate:
    path: str
    symbol: str
    source: str
    strategy: str
    line: int


class RawGit:
    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.sources: dict[tuple[str, str, str], str | None] = {}

    def _run(self, repository: str, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(self.cache / repository), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)

    def source(self, repository: str, sha: str, path: str) -> str | None:
        key = (repository, sha, path)
        if key not in self.sources:
            result = self._run(repository, ["show", f"{sha}:{path}"])
            self.sources[key] = result.stdout if result.returncode == 0 else None
        return self.sources[key]

    def python_paths(self, repository: str, sha: str) -> list[str]:
        result = self._run(repository, ["ls-tree", "-r", "--name-only", sha])
        return [path for path in result.stdout.splitlines() if path.endswith(".py")]

    def renames(self, repository: str, historical_sha: str, target_sha: str, old_path: str) -> list[str]:
        result = self._run(repository, ["diff-tree", "--no-commit-id", "-r", "-M20%", "--name-status", historical_sha, target_sha])
        return [parts[2] for line in result.stdout.splitlines() if len(parts := line.split("\t")) == 3 and parts[0].startswith("R") and parts[1] == old_path and parts[2].endswith(".py")]


def definitions(source: str, symbol: str) -> list[tuple[str, int]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    return [("function" if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else "class", node.lineno) for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol]


def _call_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return None


def compatibility(snippet: str, callee: str, target_source: str, symbol: str) -> tuple[str, str]:
    """AST-only binding check; conservatively reports unsupported constructs."""
    try:
        tree = ast.parse(snippet)
    except SyntaxError as exc:
        return "UNSUPPORTED", f"historical snippet does not parse: {exc.msg}"
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and _call_name(node.func) == callee]
    if len(calls) != 1:
        return "UNSUPPORTED", "historical callee is absent or ambiguous"
    call = calls[0]
    if any(isinstance(argument, ast.Starred) for argument in call.args) or any(keyword.arg is None for keyword in call.keywords):
        return "UNSUPPORTED", "starred arguments or keyword expansion require runtime binding"
    try:
        target_tree = ast.parse(target_source)
    except SyntaxError:
        return "UNVERIFIABLE", "candidate target source does not parse"
    nodes = [node for node in target_tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol]
    if len(nodes) != 1:
        return "UNSUPPORTED", "candidate is not one top-level function"
    args = nodes[0].args
    positional = [*args.posonlyargs, *args.args]
    required = len(positional) - len(args.defaults)
    supplied = len(call.args)
    keyword_names = {keyword.arg for keyword in call.keywords}
    positional_names = {argument.arg for argument in positional[:supplied]}
    if positional_names & keyword_names:
        return "INCOMPATIBLE", "argument supplied both positionally and by keyword"
    known = {argument.arg for argument in positional} | {argument.arg for argument in args.kwonlyargs}
    if any(name not in known for name in keyword_names) and not args.kwarg:
        return "INCOMPATIBLE", "unknown keyword argument"
    if supplied > len(positional) and not args.vararg:
        return "INCOMPATIBLE", "too many positional arguments"
    bound = supplied + len(keyword_names & known)
    if bound < required:
        return "INCOMPATIBLE", "missing required positional argument"
    missing_kwonly = [argument.arg for argument, default in zip(args.kwonlyargs, args.kw_defaults) if default is None and argument.arg not in keyword_names]
    if missing_kwonly:
        return "INCOMPATIBLE", "missing required keyword-only argument"
    return "COMPATIBLE", "AST signature binding succeeded"


def pass_one(case: dict[str, Any], git: RawGit) -> tuple[str, Candidate | None, str]:
    historical = case["historical"]
    repository, old_path, symbol = case["repository"], historical["path"], historical["symbol"]
    target_sha = case["target"]["sha"]  # SHA is permitted; target path/symbol are intentionally ignored.
    old_source = git.source(repository, historical["sha"], old_path)
    if not old_source or not definitions(old_source, symbol):
        return "UNVERIFIABLE", None, "historical callable definition is unavailable"
    candidates: dict[tuple[str, str], Candidate] = {}
    exact = git.source(repository, target_sha, old_path)
    if exact and definitions(exact, symbol):
        candidates[(old_path, symbol)] = Candidate(old_path, symbol, exact, "exact_path_symbol", definitions(exact, symbol)[0][1])
    for path in git.renames(repository, historical["sha"], target_sha, old_path):
        source = git.source(repository, target_sha, path)
        if source and definitions(source, symbol):
            candidates[(path, symbol)] = Candidate(path, symbol, source, "git_rename_symbol", definitions(source, symbol)[0][1])
    for path in git.python_paths(repository, target_sha):
        source = git.source(repository, target_sha, path)
        if source and definitions(source, symbol):
            candidates.setdefault((path, symbol), Candidate(path, symbol, source, "global_symbol", definitions(source, symbol)[0][1]))
    if not candidates:
        return "UNRESOLVED", None, "no independently recoverable target definition"
    if len(candidates) != 1:
        return "AMBIGUOUS", None, f"{len(candidates)} independently found candidate definitions"
    return "MAPPED", next(iter(candidates.values())), "unique candidate recovered from raw Git/source"


def pass_two(case: dict[str, Any], candidate: Candidate | None, first_status: str, git: RawGit) -> tuple[str, str, str]:
    """Distinct verification: reread raw blobs and require source-location evidence."""
    if first_status != "MAPPED" or candidate is None:
        return first_status, "INDETERMINATE", "no mapped candidate to verify"
    historical = case["historical"]
    old_source = git.source(case["repository"], historical["sha"], historical["path"])
    target_source = git.source(case["repository"], case["target"]["sha"], candidate.path)
    if not old_source or not target_source or not definitions(old_source, historical["symbol"]):
        return "UNVERIFIABLE", "INDETERMINATE", "raw blob verification failed"
    target_defs = definitions(target_source, candidate.symbol)
    if len(target_defs) != 1 or target_defs[0][1] != candidate.line:
        return "UNVERIFIABLE", "INDETERMINATE", "target source location changed between passes"
    status, reasoning = compatibility(case["historical_usage"]["snippet"], case["historical_usage"]["callee"], target_source, candidate.symbol)
    return "MAPPED", status, reasoning


def analyze(cases: list[dict[str, Any]], cache: Path) -> list[dict[str, str]]:
    git = RawGit(cache)
    records = []
    for case in cases:
        first_status, candidate, first_reason = pass_one(case, git)
        second_status, compatibility_status, second_reason = pass_two(case, candidate, first_status, git)
        disagreement = first_status != second_status
        verified = first_status == second_status == "MAPPED" and compatibility_status in {"COMPATIBLE", "INCOMPATIBLE"}
        records.append({
            "case_id": case["case_id"], "repository": case["repository"], "historical_sha": case["historical"]["sha"],
            "target_sha": case["target"]["sha"], "historical_path": case["historical"]["path"], "historical_symbol": case["historical"]["symbol"],
            "event_type": case["event_type"], "pass_one_identity": first_status, "pass_two_identity": second_status,
            "candidate_path": candidate.path if candidate else "", "candidate_symbol": candidate.symbol if candidate else "",
            "candidate_line": str(candidate.line) if candidate else "", "candidate_strategy": candidate.strategy if candidate else "",
            "compatibility_label": compatibility_status, "verified": str(verified).lower(),
            "evidence_strength": "strong" if verified and candidate and candidate.strategy != "global_symbol" else "moderate" if verified else "unresolved",
            "disagreement": str(disagreement).lower(), "evidence": first_reason, "reasoning": second_reason,
        })
    return records


def write_csv(path: Path, records: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, default=Path("experiments/conference/e4_hardcases/review_24/review_packet.json"))
    parser.add_argument("--repos-cache", type=Path, default=Path(".janus_mine"))
    parser.add_argument("--output", type=Path, default=Path("experiments/conference/e4_hardcases/automated_reference_labels.csv"))
    args = parser.parse_args()
    if not args.repos_cache.exists():
        raise SystemExit(f"repository cache is required: {args.repos_cache}")
    records = analyze(json.loads(args.packet.read_text(encoding="utf-8")), args.repos_cache)
    write_csv(args.output, records)
    print(f"Wrote {len(records)} automated reference records; verified={sum(row['verified'] == 'true' for row in records)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
