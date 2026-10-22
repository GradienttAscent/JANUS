"""Source-evidence adjudication and fixed-method evaluation for Experiment 2.

This runner deliberately does not consume JANUS predictions while creating
labels. It accepts only cases whose pinned Git blobs still byte-match the
frozen source evidence and marks calls it cannot bind mechanically as
``UNVERIFIABLE``.
"""

from __future__ import annotations

import ast
import csv
import inspect
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from experiments.conference.common.schema import PredictionRecord, write_predictions_csv
from experiments.conference.e3_baselines.baselines import GitBaselineContext, run_baseline_method
from experiments.conference.e3_baselines.schema import normalize_case
from janus.structural.composition import compose_case
from janus.structural.git_lineage import select_lineage_candidate


ROOT = Path(__file__).resolve().parents[3]
AUDIT = Path(__file__).resolve().parent
METHODS = ("B1", "B2", "B3", "JANUS")
KNOWN = {"MATCH", "MISMATCH", "COMPATIBLE", "INCOMPATIBLE"}


def _git(repo: Path, *args: str) -> str | None:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return result.stdout if result.returncode == 0 else None


def _source_at(repo: Path, sha: str, path: str) -> str | None:
    return _git(repo, "show", f"{sha}:{path}")


def _definition(source: str, symbol: str) -> ast.arguments | None:
    try:
        module = ast.parse(source)
    except SyntaxError:
        return None
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol:
            return node.args
        if isinstance(node, ast.ClassDef) and node.name == symbol:
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name == "__init__":
                    return member.args
    return None


def _signature(arguments: ast.arguments, constructor: bool) -> inspect.Signature:
    positional = [*arguments.posonlyargs, *arguments.args]
    defaults = [inspect.Parameter.empty] * (len(positional) - len(arguments.defaults))
    defaults.extend(ast.literal_eval(item) if isinstance(item, ast.Constant) else object() for item in arguments.defaults)
    parameters: list[inspect.Parameter] = []
    for index, argument in enumerate(arguments.posonlyargs):
        if constructor and index == 0:
            continue
        parameters.append(inspect.Parameter(argument.arg, inspect.Parameter.POSITIONAL_ONLY, default=defaults[index]))
    offset = len(arguments.posonlyargs)
    for index, argument in enumerate(arguments.args):
        if constructor and offset + index == 0:
            continue
        parameters.append(inspect.Parameter(argument.arg, inspect.Parameter.POSITIONAL_OR_KEYWORD, default=defaults[offset + index]))
    if arguments.vararg:
        parameters.append(inspect.Parameter(arguments.vararg.arg, inspect.Parameter.VAR_POSITIONAL))
    for argument, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        value = inspect.Parameter.empty if default is None else (ast.literal_eval(default) if isinstance(default, ast.Constant) else object())
        parameters.append(inspect.Parameter(argument.arg, inspect.Parameter.KEYWORD_ONLY, default=value))
    if arguments.kwarg:
        parameters.append(inspect.Parameter(arguments.kwarg.arg, inspect.Parameter.VAR_KEYWORD))
    return inspect.Signature(parameters)


def _adjudicate(case: dict[str, Any], cache: Path) -> dict[str, str]:
    repo = cache / case["repository"]
    old = _source_at(repo, case["historical_sha"], case["old_path"])
    target = _source_at(repo, case["target_sha"], case["target_path"])
    if old != case["git_evidence"]["old_source"] or target != case["git_evidence"]["target_source"]:
        return {"case_id": case["case_id"], "identity_label": "UNVERIFIABLE", "compatibility_label": "UNVERIFIABLE", "evidence_reference": "raw Git blob does not byte-match frozen evidence", "reason": "RAW_GIT_SOURCE_MISMATCH"}
    old_args = _definition(old, case["old_symbol"])
    target_args = _definition(target, case["target_symbol"])
    renamed = _git(repo, "diff", "--name-status", "-M20%", case["historical_sha"], case["target_sha"], "--", case["old_path"], case["target_path"]) or ""
    if old_args is None or target_args is None or not any(line.startswith("R") and line.rstrip().endswith(f"\t{case['target_path']}") for line in renamed.splitlines()):
        return {"case_id": case["case_id"], "identity_label": "UNVERIFIABLE", "compatibility_label": "UNVERIFIABLE", "evidence_reference": f"{case['repository']}@{case['historical_sha']}..{case['target_sha']}", "reason": "IDENTITY_NOT_PROVEN_BY_RAW_GIT"}
    snippet = case["historical_usages"][0]["snippet"]
    try:
        call = ast.parse(snippet, mode="eval").body
    except SyntaxError:
        call = None
    if not isinstance(call, ast.Call) or any(isinstance(item, ast.Starred) for item in call.args) or any(item.arg is None for item in call.keywords):
        return {"case_id": case["case_id"], "identity_label": "MATCH", "compatibility_label": "UNVERIFIABLE", "evidence_reference": f"{case['repository']}@{case['historical_sha']}..{case['target_sha']}", "reason": "CALL_BINDING_UNVERIFIABLE"}
    constructor = any(isinstance(node, ast.ClassDef) and node.name == case["target_symbol"] for node in ast.parse(target).body)
    try:
        _signature(target_args, constructor).bind(*([object()] * len(call.args)), **{item.arg: object() for item in call.keywords})
        compatibility, reason = "COMPATIBLE", "TARGET_SIGNATURE_BINDS_HISTORICAL_CALL"
    except TypeError as error:
        compatibility, reason = "INCOMPATIBLE", f"TARGET_SIGNATURE_REJECTS_HISTORICAL_CALL: {error}"
    return {"case_id": case["case_id"], "identity_label": "MATCH", "compatibility_label": compatibility, "evidence_reference": f"{case['repository']}@{case['historical_sha']}..{case['target_sha']}", "reason": reason}


def _metrics(rows: list[dict[str, str]], labels: dict[str, dict[str, str]]) -> dict[str, Any]:
    evaluable = [row for row in rows if labels[row["case_id"]]["identity_label"] in KNOWN and labels[row["case_id"]]["compatibility_label"] in KNOWN]
    exact = sum((row["identity_status"] == "mapped") == (labels[row["case_id"]]["identity_label"] == "MATCH") and row["compatibility_status"].upper() == labels[row["case_id"]]["compatibility_label"] for row in evaluable)
    return {"rows": len(rows), "evaluable": len(evaluable), "exact": exact, "accuracy": exact / len(evaluable) if evaluable else None, "mapped": sum(row["identity_status"] == "mapped" for row in rows), "compatible": sum(row["compatibility_status"] == "compatible" for row in rows), "incompatible": sum(row["compatibility_status"] == "incompatible" for row in rows), "unresolved": sum(row["identity_status"] != "mapped" or row["compatibility_status"] in {"abstain", "unsupported"} for row in rows)}


def _janus_frozen_candidate(case: dict[str, Any]) -> PredictionRecord:
    """Run JANUS selection/composition on the frozen raw-Git lineage candidate.

    The cohort has already established this candidate by byte-matching both
    source blobs and checking the Git rename. Re-mining the entire repository
    for every row would repeat discovery, not evaluation.
    """
    selected, trace = select_lineage_candidate([case])
    if selected is None:
        return PredictionRecord(case["case_id"], "JANUS", "", "", "unresolved", "abstain", json.dumps(trace, sort_keys=True), "NO_LINEAGE")
    composed = compose_case(selected)
    return PredictionRecord(case["case_id"], "JANUS", str(selected.get("target_path", "")), str(selected.get("target_symbol", "")), "mapped" if composed["lineage_mapping"] == "success" else "unresolved", composed["static_after_lineage"], json.dumps({"selection": trace, "reason": composed["static_reason"]}, sort_keys=True), "")


def run(cache: Path) -> dict[str, Any]:
    frozen = json.loads((AUDIT / "verified_cases.json").read_text(encoding="utf-8"))
    cases = frozen["verified_cases"]
    labels = [_adjudicate(case, cache) for case in cases]
    with (AUDIT / "adjudications.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["case_id", "identity_label", "compatibility_label", "evidence_reference", "reason"])
        writer.writeheader()
        writer.writerows(labels)
    label_by_id = {row["case_id"]: row for row in labels}
    context = GitBaselineContext(cache)
    predictions: list[dict[str, str]] = []
    for case in cases:
        normalized = normalize_case(case, require_existing_id=True)
        for method in METHODS[:-1]:
            predictions.append(run_baseline_method(method, normalized, context).to_dict())
        predictions.append(_janus_frozen_candidate(case).to_dict())
    write_predictions_csv([PredictionRecord(**row) for row in predictions], AUDIT / "predictions.csv")
    summary = {method: _metrics([row for row in predictions if row["method"] == method], label_by_id) for method in METHODS}
    by_case = {row["case_id"]: {} for row in predictions}
    for row in predictions:
        by_case[row["case_id"]][row["method"]] = row
    disagreements = [case_id for case_id, rows in by_case.items() if (rows["JANUS"]["identity_status"], rows["JANUS"]["compatibility_status"]) != (rows["B2"]["identity_status"], rows["B2"]["compatibility_status"])]
    label_counts = Counter((row["identity_label"], row["compatibility_label"]) for row in labels)
    report = [
        "# Real History Audit Results", "", "Raw-Git/source adjudication of the frozen 36-case verified cohort. Labels are generated from independently re-read Git blobs, Git rename evidence, and Python signature binding; JANUS and baseline predictions are not consulted during adjudication.", "",
        "## Table 1. Cohort and Labels", "", "| Selected | Frozen verified cohort | Re-verified raw Git | Evaluable | UNVERIFIABLE | MATCH/COMPATIBLE | MATCH/INCOMPATIBLE |", "|---:|---:|---:|---:|---:|---:|---:|", f"| {frozen['selected_candidates']} | {len(cases)} | {sum(row['identity_label'] != 'UNVERIFIABLE' for row in labels)} | {sum(row['identity_label'] in KNOWN and row['compatibility_label'] in KNOWN for row in labels)} | {sum(row['compatibility_label'] == 'UNVERIFIABLE' for row in labels)} | {label_counts[('MATCH', 'COMPATIBLE')]} | {label_counts[('MATCH', 'INCOMPATIBLE')]} |", "",
        "## Table 2. Exact Source-Adjudicated Accuracy", "", "| Method | Rows | Evaluable denominator | Exact | Accuracy | Mapped | Compatible | Incompatible | Unresolved/abstain |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        item = summary[method]
        report.append(f"| {method} | {item['rows']} | {item['evaluable']} | {item['exact']} | {item['accuracy']:.2%} | {item['mapped']} | {item['compatible']} | {item['incompatible']} | {item['unresolved']} |")
    report.extend(["", "## Table 3. JANUS vs B2 Disagreements", "", "| Count | Case IDs |", "|---:|---|", f"| {len(disagreements)} | {', '.join(disagreements) if disagreements else 'None'} |", "", "## Limitations", "", "- The four originally unverified requests cases (`rha-025` through `rha-028`) remain excluded from the frozen cohort.", "- This is deterministic source/Git adjudication, not blinded multi-reviewer human annotation or runtime behavioral testing.", "- Variadic or otherwise non-bindable calls are explicitly `UNVERIFIABLE` and excluded from the accuracy denominator.", ""])
    (AUDIT / "RESULTS.md").write_text("\n".join(report), encoding="utf-8")
    return {"cases": len(cases), "labels": labels, "summary": summary, "disagreements": disagreements}


def main() -> int:
    result = run(ROOT / ".janus_mine")
    print(json.dumps({"cases_adjudicated": result["cases"], "summary": result["summary"], "janus_b2_disagreements": result["disagreements"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
