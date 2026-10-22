"""Run the controlled, source-authored structural-evolution benchmark.

``scenarios.json`` is the frozen oracle.  This runner reads it before creating
any temporary Git history and never derives labels from JANUS or a baseline.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from experiments.conference.e3_baselines.baselines import GitBaselineContext, run_baseline_method
from experiments.conference.e3_baselines.schema import normalize_case
from janus.evolution.git_miner import GitRepository
from janus.structural.composition import compose_case
from janus.structural.git_lineage import mine_structural_edges, select_lineage_candidate


HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "scenarios.json"
SCENARIOS_SHA = HERE / "scenarios.sha256"
PREDICTIONS = HERE / "predictions.csv"
RESULTS = HERE / "RESULTS.md"
METHODS = ("B1", "B2", "JANUS")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _write(repo: Path, path: str, source: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def _build_history(root: Path, scenario: dict[str, Any]) -> tuple[Path, str, str]:
    """Create one isolated two-commit repository for a scenario."""
    repo = root / scenario["id"]
    repo.mkdir()
    _git(repo, "init", "--quiet")
    _git(repo, "config", "user.email", "controlled@example.invalid")
    _git(repo, "config", "user.name", "JANUS controlled benchmark")
    for path, source in scenario["historical_files"].items():
        _write(repo, path, source)
    _write(repo, "client.py", scenario["client"])
    _git(repo, "add", ".")
    _git(repo, "commit", "--quiet", "-m", "historical")
    historical_sha = _git(repo, "rev-parse", "HEAD")

    for old_path, new_path in scenario.get("renames", []):
        _git(repo, "mv", old_path, new_path)
    for path in scenario.get("remove", []):
        (repo / path).unlink()
    for path, source in scenario["target_files"].items():
        _write(repo, path, source)
    _git(repo, "add", "-A")
    _git(repo, "commit", "--quiet", "-m", "evolved")
    return repo, historical_sha, _git(repo, "rev-parse", "HEAD")


def _case(scenario: dict[str, Any], historical_sha: str, target_sha: str) -> dict[str, Any]:
    return {
        "case_id": scenario["id"],
        "repository": scenario["id"],
        "historical_sha": historical_sha,
        "target_sha": target_sha,
        "old_path": scenario["old_path"],
        "old_symbol": scenario["old_symbol"],
        "target_path": scenario["expected_target_path"],
        "target_symbol": scenario["expected_target_symbol"],
        "structural_event_type": scenario["event_type"],
        "historical_usages": [{"path": "client.py", "line": 2, "snippet": scenario["call"], "callee": scenario["old_symbol"]}],
        "static_only_outcome": "abstain",
    }


def _janus_prediction(repo: Path, case: dict[str, Any]) -> tuple[str, str, str]:
    mined, _ = mine_structural_edges(GitRepository(repo), case["target_sha"], usage_limit=1)
    matches = [
        item for item in mined
        if item["historical_sha"] == case["historical_sha"]
        and item["old_path"] == case["old_path"]
        and item["old_symbol"] == case["old_symbol"]
    ]
    selected, trace = select_lineage_candidate(matches)
    trace_text = (
        f"candidate_selection={trace['selection']}; candidates={trace['candidates']}"
    )
    if selected is None:
        return "unresolved", "abstain", trace_text
    composed = compose_case(selected)
    identity = "mapped" if composed["lineage_mapping"] == "success" else "unresolved"
    return identity, composed["static_after_lineage"], f"{trace_text}; {composed['static_reason']}"


def _score(rows: list[dict[str, str]], scenarios: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    oracle = {scenario["id"]: scenario["oracle"] for scenario in scenarios}
    oracle_identity = {"MATCH": "mapped", "NO_MATCH": "unresolved"}
    scores: dict[str, dict[str, int]] = {}
    for method in METHODS:
        method_rows = [row for row in rows if row["method"] == method]
        scored = [
            row for row in method_rows
            if oracle[row["case_id"]]["identity"] != "INDETERMINATE"
            and oracle[row["case_id"]]["compatibility"] != "INDETERMINATE"
        ]
        exact = sum(
            row["identity_status"] == oracle_identity[oracle[row["case_id"]]["identity"]]
            and row["compatibility_status"].upper() == oracle[row["case_id"]]["compatibility"]
            for row in scored
        )
        scores[method] = {
            "rows": len(method_rows),
            "scored": len(scored),
            "exact": exact,
            "abstentions": sum(row["compatibility_status"] == "abstain" for row in method_rows),
        }
    return scores


def _write_results(command: str, stdout: str, scenarios: list[dict[str, Any]], rows: list[dict[str, str]]) -> None:
    scores = _score(rows, scenarios)
    lines = [
        "# Controlled Benchmark Results",
        "",
        "This is a controlled synthetic benchmark, not a real-history accuracy claim.",
        "",
        "## Command",
        "",
        f"```text\n{command}\n```",
        "",
        "## Stdout",
        "",
        f"```text\n{stdout}\n```",
        "",
        "## Raw Policy",
        "",
        "Predictions retain the status returned by each implementation. `abstain`, `unsupported`, and `unresolved` are not converted into correct decisions. Exact scoring requires both identity and compatibility to equal the frozen oracle (`MATCH`/`NO_MATCH` are compared to raw `mapped`/`unresolved`); oracle-indeterminate controls are reported but excluded from the denominator.",
        "",
        "## Results",
        "",
        "| Method | Rows | Scored | Exact | Abstentions |",
        "|---|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        score = scores[method]
        lines.append(f"| {method} | {score['rows']} | {score['scored']} | {score['exact']} | {score['abstentions']} |")
    RESULTS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    scenarios_bytes = SCENARIOS.read_bytes()  # Freeze oracle bytes before any prediction work.
    digest = hashlib.sha256(scenarios_bytes).hexdigest()
    expected_digest = SCENARIOS_SHA.read_text(encoding="ascii").split()[0]
    if digest != expected_digest:
        raise ValueError("scenarios.json does not match its frozen SHA-256 digest")
    scenarios = json.loads(scenarios_bytes)
    if len(scenarios) != 10 or len({item["id"] for item in scenarios}) != 10:
        raise ValueError("scenarios.json must contain exactly ten uniquely named scenarios")
    if any("oracle" not in item for item in scenarios):
        raise ValueError("every scenario must carry a frozen oracle")

    rows: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="janus-controlled-") as temporary:
        cache = Path(temporary)
        context = GitBaselineContext(cache)
        for scenario in scenarios:
            repo, historical_sha, target_sha = _build_history(cache, scenario)
            raw_case = _case(scenario, historical_sha, target_sha)
            normalized = normalize_case(raw_case, require_existing_id=True)
            for method in ("B1", "B2"):
                prediction = run_baseline_method(method, normalized, context)
                rows.append({
                    "case_id": scenario["id"], "scenario": scenario["name"], "method": method,
                    "identity_status": prediction.identity_status, "compatibility_status": prediction.compatibility_status,
                    "oracle_identity": scenario["oracle"]["identity"], "oracle_compatibility": scenario["oracle"]["compatibility"],
                    "evidence": prediction.evidence, "error_code": prediction.error_code,
                })
            identity, compatibility, evidence = _janus_prediction(repo, raw_case)
            rows.append({
                "case_id": scenario["id"], "scenario": scenario["name"], "method": "JANUS",
                "identity_status": identity, "compatibility_status": compatibility,
                "oracle_identity": scenario["oracle"]["identity"], "oracle_compatibility": scenario["oracle"]["compatibility"],
                "evidence": evidence, "error_code": "",
            })
    with PREDICTIONS.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    scores = _score(rows, scenarios)
    stdout = "\n".join([
        f"scenarios=10 predictions={len(rows)} scenarios_sha256={digest}",
        *[f"{method}: exact={scores[method]['exact']}/{scores[method]['scored']} abstentions={scores[method]['abstentions']}" for method in METHODS],
    ])
    print(stdout)
    _write_results("py -m experiments.conference.controlled_benchmark.run", stdout, scenarios, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
