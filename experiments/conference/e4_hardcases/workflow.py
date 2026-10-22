"""Deterministic, prediction-blind E4 case preparation helpers."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

OUTCOME_KEYS = {"janus_lineage_outcome", "static_only_outcome", "ground_truth_compatible"}
FORBIDDEN_PACKET_KEYS = OUTCOME_KEYS | {"decision", "verdict", "prediction", "label"}


def _identity(case: dict[str, Any]) -> str:
    return "|".join(str(case.get(key, "")) for key in (
        "repository", "historical_sha", "target_sha", "old_path", "old_symbol",
        "target_path", "target_symbol", "structural_event_type",
    ))


def opaque_case_id(case: dict[str, Any]) -> str:
    return "e4-" + hashlib.sha256(_identity(case).encode("utf-8")).hexdigest()[:20]


def _rank(case: dict[str, Any], seed: int) -> str:
    return hashlib.sha256(f"{seed}|{_identity(case)}".encode("utf-8")).hexdigest()


def _review_case(case: dict[str, Any]) -> dict[str, Any]:
    usage = (case.get("historical_usages") or [{}])[0]
    evidence = case.get("git_evidence") or {}
    return {
        "case_id": opaque_case_id(case),
        "repository": case["repository"],
        "historical_sha": case["historical_sha"],
        "target_sha": case["target_sha"],
        "old_path": case["old_path"],
        "old_symbol": case["old_symbol"],
        "target_path": case["target_path"],
        "target_symbol": case["target_symbol"],
        "structural_event_type": case["structural_event_type"],
        "historical_usage": {key: usage.get(key, "") for key in ("path", "line", "snippet", "callee")},
        "git_evidence": {
            key: evidence.get(key, "")
            for key in ("evidence_source", "provenance", "historical_commit", "target_commit", "old_path", "target_path")
        },
    }


def select_stratified(cases: Iterable[dict[str, Any]], seed: int = 42, count: int = 70) -> list[dict[str, Any]]:
    """Select all rare non-MOVE events and a balanced deterministic MOVE sample."""
    cases = list(cases)
    if count < 1:
        raise ValueError("count must be positive")
    rare = [case for case in cases if case.get("structural_event_type") != "MOVE"]
    if len(rare) > count:
        raise ValueError(f"count={count} cannot retain all {len(rare)} non-MOVE cases")
    by_repository: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        if case.get("structural_event_type") == "MOVE":
            by_repository[str(case["repository"])].append(case)
    repositories = sorted(by_repository)
    remaining = count - len(rare)
    selected_moves: list[dict[str, Any]] = []
    # Round-robin allocation keeps the MOVE subset repository-stratified.
    ranked = {repo: sorted(group, key=lambda item: _rank(item, seed)) for repo, group in by_repository.items()}
    index = 0
    while len(selected_moves) < remaining:
        progressed = False
        for repo in repositories:
            if len(selected_moves) == remaining:
                break
            if index < len(ranked[repo]):
                selected_moves.append(ranked[repo][index])
                progressed = True
        if not progressed:
            raise ValueError("not enough MOVE cases for requested sample")
        index += 1
    selected = rare + selected_moves
    selected.sort(key=lambda item: opaque_case_id(item))
    return [_review_case(case) for case in selected]


def build_selection_document(cases: Iterable[dict[str, Any]], source_path: Path, seed: int = 42, count: int = 70) -> dict[str, Any]:
    selected = select_stratified(cases, seed=seed, count=count)
    source_bytes = source_path.read_bytes()
    return {
        "metadata": {
            "selection_method": "all non-MOVE cases plus repository-round-robin MOVE sample, ranked by SHA-256(seed|identity)",
            "seed": seed,
            "requested_count": count,
            "selected_count": len(selected),
            "source": str(source_path).replace("\\", "/"),
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
            "event_type_distribution": dict(sorted(Counter(case["structural_event_type"] for case in selected).items())),
            "repository_distribution": dict(sorted(Counter(case["repository"] for case in selected).items())),
            "label_status": "unannotated; selection is not independent annotation",
        },
        "cases": selected,
    }


def load_selection(path: Path) -> list[dict[str, Any]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("cases"), list):
        raise ValueError("selection document must contain a cases list")
    return document["cases"]


def blinded_record(case: dict[str, Any]) -> dict[str, Any]:
    """Return source/Git review evidence while excluding all outcome-bearing fields."""
    return {
        "case_id": case["case_id"],
        "repository": case["repository"],
        "historical": {"sha": case["historical_sha"], "path": case["old_path"], "symbol": case["old_symbol"]},
        "target": {"sha": case["target_sha"], "path": case["target_path"], "symbol": case["target_symbol"]},
        "event_type": case["structural_event_type"],
        "historical_usage": case["historical_usage"],
        "git_evidence": case["git_evidence"],
    }


def packet_has_forbidden_keys(value: Any) -> bool:
    if isinstance(value, dict):
        return any(key.lower() in FORBIDDEN_PACKET_KEYS or packet_has_forbidden_keys(item) for key, item in value.items())
    if isinstance(value, list):
        return any(packet_has_forbidden_keys(item) for item in value)
    return False
