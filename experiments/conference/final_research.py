"""Final frozen heldout and real-history evaluation sprint."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from experiments.conference.common.schema import PredictionRecord, write_predictions_csv
from experiments.conference.e3_baselines.baselines import GitBaselineContext, run_baseline_method
from experiments.conference.e3_baselines.schema import normalize_case
from janus.evolution.git_miner import GitRepository
from janus.structural.composition import compose_case
from janus.structural.git_lineage import mine_structural_edges, select_lineage_candidate


ROOT = Path(__file__).resolve().parents[2]
HELDOUT = ROOT / "experiments" / "conference" / "heldout_evolution"
AUDIT = ROOT / "experiments" / "conference" / "real_history_audit"
METHODS = ("B0", "B1", "B2", "B3", "JANUS")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _write(repo: Path, relative: str, content: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _janus(repo: Path, raw_case: dict[str, Any]) -> PredictionRecord:
    mined, _ = mine_structural_edges(GitRepository(repo), raw_case["target_sha"], usage_limit=1)
    candidates = [item for item in mined if all(item.get(key) == raw_case[key] for key in ("historical_sha", "old_path", "old_symbol"))]
    selected, trace = select_lineage_candidate(candidates)
    if selected is None:
        return PredictionRecord(raw_case["case_id"], "JANUS", "", "", "unresolved", "abstain", json.dumps(trace, sort_keys=True), "NO_LINEAGE")
    composed = compose_case(selected)
    return PredictionRecord(raw_case["case_id"], "JANUS", str(selected.get("target_path", "")), str(selected.get("target_symbol", "")), "mapped" if composed["lineage_mapping"] == "success" else "unresolved", composed["static_after_lineage"], json.dumps({"selection": trace, "reason": composed["static_reason"]}, sort_keys=True), "")


def _raw_case(scenario: dict[str, Any], historical_sha: str, target_sha: str) -> dict[str, Any]:
    symbol = scenario["symbol"]
    return {"case_id": scenario["id"], "repository": scenario["id"], "historical_sha": historical_sha, "target_sha": target_sha, "old_path": scenario["old_path"], "old_symbol": symbol, "target_path": scenario["target_path"], "target_symbol": scenario.get("target_symbol", symbol), "structural_event_type": "MOVE", "historical_usages": [{"path": "client.py", "line": 2, "snippet": scenario["call"], "callee": symbol}], "static_only_outcome": "abstain"}


def _build_heldout(root: Path, scenario: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    repo = root / scenario["id"]
    repo.mkdir()
    _git(repo, "init", "--quiet")
    _git(repo, "config", "user.email", "heldout@example.invalid")
    _git(repo, "config", "user.name", "JANUS heldout evaluation")
    # The unchanged declarations keep the source-authored move above Git's
    # configured 20% rename threshold while the definition evolves.
    shared = "\n".join(f"_UNCHANGED_{index} = {index}" for index in range(24))
    old = f'"""Stable historical module for {scenario["id"]}."""\n{shared}\n\ndef {scenario["symbol"]}(value=None, *args, **kwargs):\n    return value\n'
    _write(repo, scenario["old_path"], old)
    module = scenario["old_path"].removesuffix(".py").replace("/", ".")
    _write(repo, "client.py", f"from {module} import {scenario['symbol']}\nitems = [1]\n{scenario['call']}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "--quiet", "-m", "historical")
    historical_sha = _git(repo, "rev-parse", "HEAD")
    (repo / scenario["target_path"]).parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "mv", scenario["old_path"], scenario["target_path"])
    target_symbol = scenario.get("target_symbol", scenario["symbol"])
    target = f'"""Stable historical module for {scenario["id"]}."""\n{shared}\n\ndef {target_symbol}({scenario["target_signature"]}):\n    return None\n'
    _write(repo, scenario["target_path"], target)
    _git(repo, "add", "-A")
    _git(repo, "commit", "--quiet", "-m", "evolved")
    return repo, _raw_case(scenario, historical_sha, _git(repo, "rev-parse", "HEAD"))


def _score(rows: list[dict[str, str]], oracle: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    result = []
    expected_identity = {"MATCH": "mapped", "NO_MATCH": "unresolved"}
    for method in METHODS:
        subset = [row for row in rows if row["method"] == method]
        scored = [row for row in subset if oracle[row["case_id"]]["identity"] != "INDETERMINATE" and oracle[row["case_id"]]["compatibility"] != "INDETERMINATE"]
        exact = sum(row["identity_status"] == expected_identity[oracle[row["case_id"]]["identity"]] and row["compatibility_status"].upper() == oracle[row["case_id"]]["compatibility"] for row in scored)
        result.append({"method": method, "rows": len(subset), "scored": len(scored), "exact": exact, "exact_rate": round(exact / len(scored), 6) if scored else None, "mapped": sum(row["identity_status"] == "mapped" for row in subset), "compatible": sum(row["compatibility_status"] == "compatible" for row in subset), "incompatible": sum(row["compatibility_status"] == "incompatible" for row in subset), "abstain_or_unsupported": sum(row["compatibility_status"] in {"abstain", "unsupported"} for row in subset)})
    return result


def _write_report(path: Path, title: str, command: str, stdout: str, summary: list[dict[str, Any]], boundary: str) -> None:
    lines = [f"# {title}", "", boundary, "", "## Command", "", f"`{command}`", "", "## Stdout", "", "```text", stdout, "```", "", "## Results", "", "| Method | Rows | Scored | Exact | Exact rate | Mapped | Compatible | Incompatible | Abstain/unsupported |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in summary:
        rate = "N/A" if row["exact_rate"] is None else f"{row['exact_rate']:.2%}"
        lines.append(f"| {row['method']} | {row['rows']} | {row['scored']} | {row['exact']} | {rate} | {row['mapped']} | {row['compatible']} | {row['incompatible']} | {row['abstain_or_unsupported']} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_heldout() -> str:
    source = HELDOUT / "scenarios.json"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    expected_path = HELDOUT / "scenarios.sha256"
    if expected_path.exists() and expected_path.read_text(encoding="ascii").split()[0] != digest:
        raise ValueError("heldout scenarios.json does not match its frozen SHA-256")
    scenarios = json.loads(source.read_text(encoding="utf-8"))
    if len(scenarios) != 24 or len({item["id"] for item in scenarios}) != 24:
        raise ValueError("heldout suite must contain exactly 24 unique scenarios")
    rows: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="janus-heldout-") as temporary:
        cache = Path(temporary)
        context = GitBaselineContext(cache)
        for scenario in scenarios:
            repo, raw = _build_heldout(cache, scenario)
            normalized = normalize_case(raw, require_existing_id=True)
            for method in METHODS[:-1]:
                rows.append(run_baseline_method(method, normalized, context).to_dict())
            rows.append(_janus(repo, raw).to_dict())
    write_predictions_csv([PredictionRecord(**row) for row in rows], HELDOUT / "predictions.csv")
    with (HELDOUT / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["case_id", "old_path", "target_path", "symbol", "oracle_identity", "oracle_compatibility"])
        writer.writeheader()
        writer.writerows({"case_id": item["id"], "old_path": item["old_path"], "target_path": item["target_path"], "symbol": item["symbol"], "oracle_identity": item["oracle"]["identity"], "oracle_compatibility": item["oracle"]["compatibility"]} for item in scenarios)
    summary = _score(rows, {item["id"]: item["oracle"] for item in scenarios})
    stdout = "\n".join([f"heldout_cases=24 predictions={len(rows)} oracle_sha256={digest}"] + [f"{row['method']}: exact={row['exact']}/{row['scored']} mapped={row['mapped']}" for row in summary])
    _write_report(HELDOUT / "RESULTS.md", "Heldout Evolution Results", "py -m experiments.conference.final_research heldout", stdout, summary, "Source-authored synthetic histories only. Exact scoring preserves raw unresolved, abstain, and unsupported statuses; indeterminate oracle controls are excluded from the exact denominator.")
    return stdout


def _source_at(repo: Path, sha: str, file_path: str) -> str | None:
    result = subprocess.run(["git", "-C", str(repo), "show", f"{sha}:{file_path}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return result.stdout if result.returncode == 0 else None


def run_audit(repos_cache: Path, limit: int) -> str:
    dataset = json.loads((ROOT / "benchmark" / "structural" / "real_cases.json").read_text(encoding="utf-8"))["cases"]
    eligible = sorted((case for case in dataset if case.get("git_evidence", {}).get("old_source") and case.get("git_evidence", {}).get("target_source") and case.get("historical_usages")), key=lambda case: (case["repository"], case["historical_sha"], case["old_path"], case["old_symbol"]))
    # Reserve an equal initial quota per repository before filling remaining
    # slots in global deterministic order.
    by_repository: dict[str, list[dict[str, Any]]] = {}
    for case in eligible:
        by_repository.setdefault(case["repository"], []).append(case)
    quota = max(1, limit // max(1, len(by_repository)))
    candidates = [case for repository in sorted(by_repository) for case in by_repository[repository][:quota]]
    selected_keys = {(case["repository"], case["historical_sha"], case["old_path"], case["old_symbol"]) for case in candidates}
    candidates.extend(case for case in eligible if (case["repository"], case["historical_sha"], case["old_path"], case["old_symbol"]) not in selected_keys and len(candidates) < limit)
    manifests, verified = [], []
    for index, case in enumerate(candidates, 1):
        repo = repos_cache / case["repository"]
        old = _source_at(repo, case["historical_sha"], case["old_path"]) if repo.exists() else None
        target = _source_at(repo, case["target_sha"], case["target_path"]) if repo.exists() else None
        is_verified = old == case["git_evidence"]["old_source"] and target == case["git_evidence"]["target_source"]
        manifests.append({"selection_rank": index, "case_id": f"rha-{index:03d}", "repository": case["repository"], "historical_sha": case["historical_sha"], "target_sha": case["target_sha"], "old_path": case["old_path"], "target_path": case["target_path"], "old_symbol": case["old_symbol"], "verified_raw_git_source": str(is_verified).lower()})
        if is_verified:
            verified.append({**case, "case_id": f"rha-{index:03d}"})
    with (AUDIT / "selection_manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(manifests[0]) if manifests else ["selection_rank"])
        writer.writeheader(); writer.writerows(manifests)
    (AUDIT / "verified_cases.json").write_text(json.dumps({"selected_candidates": len(candidates), "verified_cases": verified}, indent=2) + "\n", encoding="utf-8")
    rows: list[dict[str, str]] = []
    context = GitBaselineContext(repos_cache)
    for case in verified:
        normalized = normalize_case(case, require_existing_id=True)
        for method in METHODS[:-1]:
            rows.append(run_baseline_method(method, normalized, context).to_dict())
        rows.append(_janus(repos_cache / case["repository"], case).to_dict())
    write_predictions_csv([PredictionRecord(**row) for row in rows], AUDIT / "predictions.csv")
    summary = _score(rows, {case["case_id"]: {"identity": "INDETERMINATE", "compatibility": "INDETERMINATE"} for case in verified})
    stdout = "\n".join([f"audit_selected_candidates={len(candidates)} audit_verified_raw_git_source={len(verified)} predictions={len(rows)}"] + [f"{row['method']}: rows={row['rows']} mapped={row['mapped']} compatible={row['compatible']} incompatible={row['incompatible']}" for row in summary])
    _write_report(AUDIT / "RESULTS.md", "Real History Audit Results", f"py -m experiments.conference.final_research audit --repos-cache {repos_cache}", stdout, summary, "This is an evidence and coverage audit, not an accuracy evaluation: no compatibility gold labels are inferred. Only cases whose pinned Git blobs byte-match both embedded source records are evaluated.")
    return stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("heldout")
    audit = sub.add_parser("audit")
    audit.add_argument("--repos-cache", type=Path, default=ROOT / ".janus_mine")
    audit.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    print(run_heldout() if args.command == "heldout" else run_audit(args.repos_cache, args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
