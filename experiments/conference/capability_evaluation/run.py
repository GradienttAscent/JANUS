"""Freeze and evaluate the separate capability-focused JANUS benchmark."""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from experiments.conference.e3_baselines.baselines import GitBaselineContext, evaluate_call_compatibility, run_baseline_method, source_defines_symbol
from experiments.conference.e3_baselines.schema import normalize_case
from experiments.conference.e5_ablations.export_janus_predictions import source_case_id
from janus.evolution.git_miner import GitRepository
from janus.structural.composition import compose_case
from janus.structural.git_lineage import mine_structural_edges, select_lineage_candidate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCENARIOS, ORACLE, SHA = HERE / "scenarios.json", HERE / "oracle.json", HERE / "oracle.sha256"
METHODS = ("B0", "B1", "B2", "B3", "JANUS")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _write(repo: Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build(root: Path, scenario: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    repo = root / scenario["id"]
    repo.mkdir(); _git(repo, "init", "--quiet"); _git(repo, "config", "user.email", "capability@example.invalid"); _git(repo, "config", "user.name", "JANUS capability evaluation")
    _write(repo, scenario["old_path"], scenario["old"])
    _write(repo, "client.py", f"from old import {scenario['old_symbol']}\n{scenario['call']}\n")
    _git(repo, "add", "."); _git(repo, "commit", "--quiet", "-m", "historical"); historical = _git(repo, "rev-parse", "HEAD")
    _git(repo, "mv", scenario["old_path"], scenario["target_path"])
    for name, text in scenario["target"].items(): _write(repo, name, text)
    _git(repo, "add", "-A"); _git(repo, "commit", "--quiet", "-m", "target"); target = _git(repo, "rev-parse", "HEAD")
    return repo, {"case_id": scenario["id"], "repository": scenario["id"], "historical_sha": historical, "target_sha": target, "old_path": scenario["old_path"], "old_symbol": scenario["old_symbol"], "target_path": scenario["target_path"], "target_symbol": scenario["target_symbol"], "structural_event_type": scenario["category"].upper(), "historical_usages": [{"path": "client.py", "line": 2, "snippet": scenario["call"], "callee": scenario["old_symbol"]}], "static_only_outcome": "abstain"}


def _janus(repo: Path, case: dict[str, Any]) -> tuple[str, str]:
    mined, _ = mine_structural_edges(GitRepository(repo), case["target_sha"], usage_limit=1, allow_source_fallback=True)
    candidates = [item for item in mined if all(item.get(key) == case[key] for key in ("historical_sha", "old_path", "old_symbol"))]
    selected, _ = select_lineage_candidate(candidates)
    if selected is None: return "unresolved", "abstain"
    result = compose_case(selected)
    return ("mapped" if result["lineage_mapping"] == "success" else "unresolved", result["static_after_lineage"])


def freeze() -> str:
    scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    oracle = {item["id"]: {"category": item["category"], **item["oracle"]} for item in scenarios}
    ORACLE.write_text(json.dumps(oracle, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    digest = hashlib.sha256(ORACLE.read_bytes()).hexdigest(); SHA.write_text(f"{digest}  oracle.json\n", encoding="ascii")
    return digest


def _metrics(rows: list[dict[str, str]], oracle: dict[str, dict[str, str]]) -> dict[str, dict[str, int]]:
    result = {}
    for method in METHODS:
        data = [row for row in rows if row["method"] == method]; labels = [oracle[row["case_id"]] for row in data]
        tp = sum(row["identity_status"] == "mapped" and label["identity"] == "MATCH" for row, label in zip(data, labels))
        fp = sum(row["identity_status"] == "mapped" and label["identity"] == "NO_MATCH" for row, label in zip(data, labels))
        fn = sum(row["identity_status"] != "mapped" and label["identity"] == "MATCH" for row, label in zip(data, labels))
        correct_abstain = sum(row["identity_status"] != "mapped" and label["identity"] == "NO_MATCH" for row, label in zip(data, labels))
        compatibility = [(row, label) for row, label in zip(data, labels) if label["compatibility"] != "INDETERMINATE"]
        correct = sum(row["compatibility_status"].upper() == label["compatibility"] for row, label in compatibility)
        incompatible = [(row, label) for row, label in compatibility if label["compatibility"] == "INCOMPATIBLE"]
        detected = sum(row["compatibility_status"] == "incompatible" for row, _ in incompatible)
        result[method] = {"tp": tp, "fp": fp, "fn": fn, "correct_abstain": correct_abstain, "precision": round(tp / (tp + fp), 6) if tp + fp else 0, "recall": round(tp / (tp + fn), 6) if tp + fn else 0, "compat_correct": correct, "compat_total": len(compatibility), "coverage": sum(row["compatibility_status"] in {"compatible", "incompatible"} for row in data), "incompatible_detected": detected, "incompatible_total": len(incompatible)}
    return result


def evaluate(output_dir: Path = HERE) -> dict[str, Any]:
    expected = SHA.read_text(encoding="ascii").split()[0]
    if hashlib.sha256(ORACLE.read_bytes()).hexdigest() != expected: raise ValueError("oracle.json is not frozen")
    oracle = json.loads(ORACLE.read_text(encoding="utf-8")); scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8")); rows = []
    with tempfile.TemporaryDirectory(prefix="janus-capability-") as temporary:
        root = Path(temporary); context = GitBaselineContext(root)
        for scenario in scenarios:
            repo, case = _build(root, scenario); normalized = normalize_case(case, require_existing_id=True)
            for method in METHODS[:-1]:
                prediction = run_baseline_method(method, normalized, context); rows.append({"case_id": case["case_id"], "category": scenario["category"], "method": method, "identity_status": prediction.identity_status, "compatibility_status": prediction.compatibility_status})
            identity, compatibility = _janus(repo, case); rows.append({"case_id": case["case_id"], "category": scenario["category"], "method": "JANUS", "identity_status": identity, "compatibility_status": compatibility})
    metrics = _metrics(rows, oracle)
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "predictions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    lines = ["# Capability-Focused Evaluation", "", f"Frozen oracle SHA-256: `{expected}`. This separate benchmark preserves earlier negative results.", "", "## Table 1. Identity and Compatibility", "", "| Method | Identity TP | FP | FN | Correct abstentions | Precision | Recall | Compatibility correct | Coverage | Incompatible detected |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for method, value in metrics.items(): lines.append(f"| {method} | {value['tp']} | {value['fp']} | {value['fn']} | {value['correct_abstain']} | {value['precision']:.2%} | {value['recall']:.2%} | {value['compat_correct']}/{value['compat_total']} | {value['coverage']}/10 | {value['incompatible_detected']}/{value['incompatible_total']} |")
    lines.extend(["", "## Table 2. Per-Category Failures", "", "| Category | Method | Identity status | Compatibility status |", "|---|---|---|---|"])
    for row in rows:
        label = oracle[row["case_id"]]
        if (row["identity_status"] == "mapped") != (label["identity"] == "MATCH") or (label["compatibility"] != "INDETERMINATE" and row["compatibility_status"].upper() != label["compatibility"]): lines.append(f"| {row['category']} | {row['method']} | {row['identity_status']} | {row['compatibility_status']} |")
    lines.extend(["", "## Limitations", "", "- The ten cases are source-authored synthetic fixtures. The separate raw-Git B2-versus-JANUS abstention audit is recorded in `b2_janus_abstention_audit.csv`.", "- Compatibility is static signature binding, not runtime behavior.", ""])
    (output_dir / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    return metrics


def audit_b2_janus_abstentions() -> dict[str, int]:
    """Independently check the frozen cases where exported JANUS abstained."""
    cases = json.loads((ROOT / "benchmark" / "structural" / "real_cases.json").read_text(encoding="utf-8"))["cases"]
    by_id = {source_case_id(case): case for case in cases}
    exported = list(csv.DictReader((ROOT / "experiments" / "conference" / "e5_ablations" / "janus_lineage_static_predictions.csv").open(encoding="utf-8")))
    context = GitBaselineContext(ROOT / ".janus_mine")
    rows = []
    for prediction in exported:
        if prediction["compatibility_status"] != "abstain":
            continue
        case = by_id[prediction["source_case_id"]]
        b2 = run_baseline_method("B2", normalize_case(case), context)
        if b2.compatibility_status not in {"compatible", "incompatible"}:
            continue
        repo = ROOT / ".janus_mine" / case["repository"]
        source = subprocess.run(["git", "-C", str(repo), "show", f"{case['target_sha']}:{case['target_path']}"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        identity = "MATCH" if source_defines_symbol(source, case["old_symbol"]) else "UNVERIFIABLE"
        independent, _, _ = evaluate_call_compatibility(source, case["old_symbol"], case["historical_usages"][0]) if identity == "MATCH" else ("abstain", "", "")
        rows.append({"source_case_id": prediction["source_case_id"], "repository": case["repository"], "category": case["structural_event_type"], "b2_decision": b2.compatibility_status, "independent_identity": identity, "independent_compatibility": independent.upper(), "b2_matches_independent": str(b2.compatibility_status == independent).lower()})
    path = HERE / "b2_janus_abstention_audit.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    verified = sum(row["b2_matches_independent"] == "true" for row in rows)
    with (HERE / "RESULTS.md").open("a", encoding="utf-8") as handle:
        handle.write("\n## Table 3. Raw-Git B2 Decision / JANUS Abstention Audit\n\n| JANUS abstentions with B2 decisions | B2 decisions independently reproduced | Compatible | Incompatible |\n|---:|---:|---:|---:|\n")
        handle.write(f"| {len(rows)} | {verified}/{len(rows)} | {sum(row['b2_decision'] == 'compatible' for row in rows)} | {sum(row['b2_decision'] == 'incompatible' for row in rows)} |\n")
    return {"cases": len(rows), "verified": verified}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(); parser.add_argument("command", choices=("freeze", "evaluate", "regression", "audit-b2-janus")); args = parser.parse_args()
    result = freeze() if args.command == "freeze" else audit_b2_janus_abstentions() if args.command == "audit-b2-janus" else evaluate(HERE / "DEVELOPMENT_REGRESSION") if args.command == "regression" else evaluate()
    print(result if isinstance(result, str) else json.dumps(result, indent=2))
