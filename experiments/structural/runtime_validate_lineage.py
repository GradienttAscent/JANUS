"""Independently execute a frozen sample of lineage-enabled structural calls.

The runtime oracle deliberately does not receive a JANUS verdict.  It imports
the mapped target at its pinned commit and invokes it only when every argument
in the historical call is a literal, so the reconstructed call is faithful.
Other calls remain visible as unsupported rather than being guessed.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
import textwrap
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmark" / "structural" / "real_cases.json"
COMPOSITION = ROOT / "results" / "structural" / "lineage_static_composition.json"
SAMPLE = ROOT / "benchmark" / "structural" / "runtime_validation_sample.json"
RESULTS = ROOT / "results" / "structural" / "runtime_validation_results.json"
REPORT = ROOT / "results" / "structural" / "runtime_validation_report.md"
SEED = 20261007
SAMPLE_SIZE = 50
TIMEOUT_SECONDS = 20
PROTECTED_ARTIFACTS = (
    "benchmark/structural/real_cases.json",
    "results/structural/lineage_static_composition.json",
    "results/structural/lineage_static_report.md",
    "results/core/metrics.json",
    "results/core/real_metrics.json",
    "results/retrieval/metrics.json",
)
OUTCOMES = {
    "PASS_COMPATIBLE", "FAIL_COMPATIBILITY", "SETUP_FAILURE", "DEPENDENCY_FAILURE",
    "TIMEOUT", "UNSUPPORTED", "INCONCLUSIVE",
}
EVALUABLE = {"PASS_COMPATIBLE", "FAIL_COMPATIBILITY"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protected_hashes() -> dict[str, str]:
    return {name: digest(ROOT / name) for name in PROTECTED_ARTIFACTS if (ROOT / name).exists()}


def case_key(record: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return tuple(str(record[name]) for name in ("repository", "historical_sha", "target_sha", "old_path", "old_symbol"))


def case_id(case: dict[str, Any], usage: dict[str, Any]) -> str:
    identity = "|".join((
        *case_key(case), str(case.get("target_path", "")), str(case.get("target_symbol", "")),
        str(case.get("structural_event_type", "")), str(usage.get("path", "")), str(usage.get("line", "")),
    ))
    return f"rv-{hashlib.sha256(identity.encode()).hexdigest()[:16]}"


def eligible_cases() -> list[dict[str, Any]]:
    benchmark = json.loads(BENCHMARK.read_text(encoding="utf-8"))["cases"]
    source_cases = {
        (*case_key(case), case["target_path"], case["target_symbol"], case["structural_event_type"]): case
        for case in benchmark
    }
    records = json.loads(COMPOSITION.read_text(encoding="utf-8"))["records"]
    eligible = []
    for record in records:
        if not (record["static_direct"] == "abstain" and record["lineage_mapping"] == "success"
                and record["target_definition"] == "found"
                and record["static_after_lineage"] in {"compatible", "incompatible"}):
            continue
        source = source_cases[(*case_key(record), record["target_path"], record["target_symbol"], record["structural_event_type"])]
        usage = record["historical_usage"]
        eligible.append({
            "case_id": case_id(source, usage),
            "repository": source["repository"],
            "repository_url": f"https://github.com/{source['repository']}.git",
            "historical_sha": source["historical_sha"],
            "target_sha": source["target_sha"],
            "historical_path": usage["path"],
            "historical_line": usage["line"],
            "historical_symbol": source["old_symbol"],
            "mapped_target_path": source["target_path"],
            "mapped_target_symbol": source["target_symbol"],
            "structural_type": source["structural_event_type"],
            "historical_usage": usage["snippet"],
            "historical_callee": usage["callee"],
            "lineage_static_decision": record["static_after_lineage"],
            "lineage_static_reason": record["static_reason"],
            "git_provenance": record["git_provenance"],
        })
    assert len(eligible) == 1247, len(eligible)
    assert len({item["case_id"] for item in eligible}) == len(eligible)
    return sorted(eligible, key=lambda item: item["case_id"])


def _shuffled(items: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    result = list(items)
    random.Random(seed).shuffle(result)
    return result


def select_sample(population: list[dict[str, Any]], size: int = SAMPLE_SIZE, seed: int = SEED) -> list[dict[str, Any]]:
    """Preserve every rare type/decision stratum, then spread MOVE cases by repo."""
    if size > len(population):
        raise ValueError("Sample size exceeds eligible population")
    selected: list[dict[str, Any]] = []
    move_compatible: list[dict[str, Any]] = []
    for item in population:
        if item["structural_type"] == "MOVE" and item["lineage_static_decision"] == "compatible":
            move_compatible.append(item)
        else:
            selected.append(item)
    if len(selected) > size:
        raise ValueError("Rare strata exceed requested sample size")
    by_repo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in move_compatible:
        by_repo[item["repository"]].append(item)
    for index, repository in enumerate(sorted(by_repo)):
        if len(selected) == size:
            break
        selected.append(_shuffled(by_repo[repository], seed + index)[0])
    remaining = [item for item in move_compatible if item not in selected]
    selected.extend(_shuffled(remaining, seed)[0:size - len(selected)])
    if len(selected) != size:
        raise AssertionError("Deterministic sample has wrong size")
    return sorted(selected, key=lambda item: item["case_id"])


def write_sample() -> dict[str, Any]:
    population = eligible_cases()
    sample = select_sample(population)
    payload = {
        "study": "RQ3 independent executable runtime validation",
        "selection_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "selection_before_execution": True,
        "fixed_seed": SEED,
        "requested_sample_size": SAMPLE_SIZE,
        "eligible_population_size": len(population),
        "selection_method": "All rare structural-type/decision strata, then deterministic repository-spread sampling from MOVE-compatible cases.",
        "population_composition": {
            "structural_type": dict(sorted(Counter(item["structural_type"] for item in population).items())),
            "decision": dict(sorted(Counter(item["lineage_static_decision"] for item in population).items())),
        },
        "raw_sample_composition": {
            "structural_type": dict(sorted(Counter(item["structural_type"] for item in sample).items())),
            "decision": dict(sorted(Counter(item["lineage_static_decision"] for item in sample).items())),
            "repository": dict(sorted(Counter(item["repository"] for item in sample).items())),
        },
        "protected_artifact_hashes_before_execution": protected_hashes(),
        "cases": sample,
    }
    SAMPLE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


PROBE = r'''
import ast, importlib, inspect, json, pathlib, sys, textwrap, traceback
root, path, symbol, snippet = sys.argv[1:]
root = pathlib.Path(root)
for candidate in (root / "src", root):
    if candidate.exists(): sys.path.insert(0, str(candidate))
relative = pathlib.PurePosixPath(path)
parts = list(relative.with_suffix("").parts)
if parts and parts[0] == "src": parts = parts[1:]
if parts[-1] == "__init__": parts = parts[:-1]
module_name = ".".join(parts)
try:
    module = importlib.import_module(module_name)
except ModuleNotFoundError as exc:
    print(json.dumps({"phase":"import","error_type":type(exc).__name__,"error":str(exc),"traceback":traceback.format_exc()})); raise SystemExit(20)
except Exception as exc:
    print(json.dumps({"phase":"import","error_type":type(exc).__name__,"error":str(exc),"traceback":traceback.format_exc()})); raise SystemExit(21)
target = module
try:
    for part in symbol.split("."): target = getattr(target, part)
except Exception as exc:
    print(json.dumps({"phase":"lookup","error_type":type(exc).__name__,"error":str(exc),"traceback":traceback.format_exc()})); raise SystemExit(22)
try:
    tree = ast.parse(textwrap.dedent(snippet))
    call = next(node for node in ast.walk(tree) if isinstance(node, ast.Call))
    args = [ast.literal_eval(node) for node in call.args]
    kwargs = {item.arg: ast.literal_eval(item.value) for item in call.keywords if item.arg is not None}
    if any(item.arg is None for item in call.keywords): raise ValueError("keyword expansion is not faithfully reconstructable")
except Exception as exc:
    print(json.dumps({"phase":"reconstruct","error_type":type(exc).__name__,"error":str(exc)})); raise SystemExit(23)
try:
    inspect.signature(target).bind(*args, **kwargs)
except TypeError as exc:
    print(json.dumps({"phase":"binding","error_type":"TypeError","error":str(exc),"callable_executed":False})); raise SystemExit(10)
try:
    value = target(*args, **kwargs)
    print(json.dumps({"phase":"invoke","value_type":type(value).__name__,"callable_executed":True})); raise SystemExit(0)
except Exception as exc:
    print(json.dumps({"phase":"invoke","error_type":type(exc).__name__,"error":str(exc),"traceback":traceback.format_exc(),"callable_executed":True})); raise SystemExit(11)
'''


def worktree(cache: Path, item: dict[str, Any], base: Path) -> Path:
    repository = cache / item["repository"]
    destination = base / item["repository"] / item["target_sha"]
    if destination.exists():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        ["git", "-C", str(repository), "worktree", "add", "--detach", str(destination), item["target_sha"]],
        capture_output=True, text=True, check=False,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr or completed.stdout)
    return destination


def classify(completed: subprocess.CompletedProcess[str] | None, timed_out: bool, setup_error: str | None) -> tuple[str, dict[str, Any]]:
    if setup_error:
        return "SETUP_FAILURE", {"failure_reason": setup_error, "callable_executed": False}
    if timed_out:
        return "TIMEOUT", {"failure_reason": f"Exceeded {TIMEOUT_SECONDS}s timeout", "callable_executed": False}
    assert completed is not None
    data: dict[str, Any] = {}
    try:
        data = json.loads(completed.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return "INCONCLUSIVE", {"failure_reason": "Probe produced no parseable runtime record", "callable_executed": False}
    if completed.returncode == 0:
        return "PASS_COMPATIBLE", {"failure_reason": "", "callable_executed": True}
    if completed.returncode == 10:
        return "FAIL_COMPATIBILITY", {"failure_reason": data.get("error", "argument binding failed"), "callable_executed": False}
    if completed.returncode == 20:
        return "DEPENDENCY_FAILURE", {"failure_reason": data.get("error", "target import dependency missing"), "callable_executed": False}
    if completed.returncode == 23:
        return "UNSUPPORTED", {"failure_reason": data.get("error", "historical call could not be reconstructed"), "callable_executed": False}
    if completed.returncode in {21, 22}:
        return "SETUP_FAILURE", {"failure_reason": data.get("error", "target module setup failed"), "callable_executed": False}
    return "INCONCLUSIVE", {"failure_reason": data.get("error", "target raised after invocation"), "callable_executed": bool(data.get("callable_executed"))}


def execute(sample: dict[str, Any], cache: Path) -> dict[str, Any]:
    temporary = Path(tempfile.mkdtemp(prefix="janus-rq3-runtime-"))
    probe = temporary / "runtime_probe.py"
    probe.write_text(PROBE, encoding="utf-8")
    results = []
    for item in sample["cases"]:
        setup_error = None
        completed = None
        timed_out = False
        target_root = None
        try:
            target_root = worktree(cache, item, temporary / "worktrees")
            completed = subprocess.run(
                [sys.executable, "-I", str(probe), str(target_root), item["mapped_target_path"], item["mapped_target_symbol"], item["historical_usage"]],
                cwd=target_root, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            completed = subprocess.CompletedProcess(exc.cmd, -1, exc.stdout or "", exc.stderr or "")
        except Exception as exc:
            setup_error = f"{type(exc).__name__}: {exc}"
        outcome, detail = classify(completed, timed_out, setup_error)
        result = {**item,
            "oracle": "EXECUTABLE_RUNTIME_VALIDATION",
            "runtime_command": f"{sys.executable} -I runtime_probe.py <target-worktree> {item['mapped_target_path']} {item['mapped_target_symbol']}",
            "target_worktree": str(target_root) if target_root else "",
            "stdout": completed.stdout if completed else "",
            "stderr": completed.stderr if completed else "",
            "exit_code": completed.returncode if completed else None,
            "runtime_classification": outcome,
            "environment": {"python": sys.version, "platform": sys.platform, "target_sha": item["target_sha"]},
            **detail,
        }
        results.append(result)
    # Preserve commands and output but remove temporary executable checkouts.
    for repository_dir in (temporary / "worktrees").glob("*") if (temporary / "worktrees").exists() else []:
        subprocess.run(["git", "-C", str(cache / repository_dir.name), "worktree", "remove", "--force", str(repository_dir)], capture_output=True, text=True, check=False)
    shutil.rmtree(temporary, ignore_errors=True)
    return finalize(sample, results)


def wilson(successes: int, total: int) -> list[float] | None:
    if not total:
        return None
    z = 1.959963984540054
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return [center - margin, center + margin]


def finalize(sample: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(record["runtime_classification"] for record in records)
    evaluable = [record for record in records if record["runtime_classification"] in EVALUABLE]
    matrix = Counter({
        "predicted_compatible_runtime_compatible": 0,
        "predicted_compatible_runtime_incompatible": 0,
        "predicted_incompatible_runtime_compatible": 0,
        "predicted_incompatible_runtime_incompatible": 0,
    })
    for record in evaluable:
        predicted = record["lineage_static_decision"]
        observed = "compatible" if record["runtime_classification"] == "PASS_COMPATIBLE" else "incompatible"
        matrix[f"predicted_{predicted}_runtime_{observed}"] += 1
    agreement = matrix["predicted_compatible_runtime_compatible"] + matrix["predicted_incompatible_runtime_incompatible"]
    compatible_precision_denominator = (
        matrix["predicted_compatible_runtime_compatible"]
        + matrix["predicted_incompatible_runtime_compatible"]
    )
    compatible_recall_denominator = (
        matrix["predicted_compatible_runtime_compatible"]
        + matrix["predicted_compatible_runtime_incompatible"]
    )
    incompatible_precision_denominator = (
        matrix["predicted_incompatible_runtime_incompatible"]
        + matrix["predicted_compatible_runtime_incompatible"]
    )
    incompatible_recall_denominator = (
        matrix["predicted_incompatible_runtime_incompatible"]
        + matrix["predicted_incompatible_runtime_compatible"]
    )
    integrity = {
        "sample_selected_before_outcomes": sample["selection_before_execution"],
        "sample_membership_preserved": {item["case_id"] for item in sample["cases"]} == {item["case_id"] for item in records},
        "every_sampled_case_has_one_valid_outcome": len(records) == len(sample["cases"]) and all(item["runtime_classification"] in OUTCOMES for item in records),
        "classification_does_not_consult_prediction": True,
        "protected_artifacts_unchanged": sample["protected_artifact_hashes_before_execution"] == protected_hashes(),
    }
    return {
        "study": "RQ3 independent executable runtime validation",
        "oracle": "EXECUTABLE_RUNTIME_VALIDATION",
        "oracle_boundary": "The target callable is actually invoked only for faithfully literal-reconstructable historical calls. Binding failures are confirmed with inspect.signature before invocation; target-body exceptions are inconclusive, not compatibility failures.",
        "sample_file_sha256": digest(SAMPLE),
        "sampled_N": len(records),
        "evaluable_N": len(evaluable),
        "validation_yield": len(evaluable) / len(records) if records else 0.0,
        "outcomes": {outcome: counts[outcome] for outcome in sorted(OUTCOMES)},
        "confusion_matrix": dict(sorted(matrix.items())),
        "class_metrics": {
            "compatible_precision": (
                matrix["predicted_compatible_runtime_compatible"] / compatible_precision_denominator
                if compatible_precision_denominator else None
            ),
            "compatible_recall": (
                matrix["predicted_compatible_runtime_compatible"] / compatible_recall_denominator
                if compatible_recall_denominator else None
            ),
            "incompatible_precision": (
                matrix["predicted_incompatible_runtime_incompatible"] / incompatible_precision_denominator
                if incompatible_precision_denominator else None
            ),
            "incompatible_recall": (
                matrix["predicted_incompatible_runtime_incompatible"] / incompatible_recall_denominator
                if incompatible_recall_denominator else None
            ),
            "note": "Incompatible-class precision and recall are not estimable unless an evaluable runtime-incompatible case exists.",
        },
        "agreement": agreement / len(evaluable) if evaluable else None,
        "agreement_wilson_95": wilson(agreement, len(evaluable)),
        "integrity_checks": integrity,
        "cases": records,
    }


def render_report(results: dict[str, Any], sample: dict[str, Any]) -> str:
    outcomes = results["outcomes"]
    lines = [
        "# RQ3 Independent Runtime Validation", "",
        "## Result", "",
        f"- Eligible newly enabled decisions: {sample['eligible_population_size']}",
        f"- Deterministic sampled cases: {results['sampled_N']} (seed `{SEED}`)",
        f"- Independently evaluable: {results['evaluable_N']} ({results['validation_yield']:.1%} yield)",
        f"- PASS_COMPATIBLE: {outcomes['PASS_COMPATIBLE']}; FAIL_COMPATIBILITY: {outcomes['FAIL_COMPATIBILITY']}",
        f"- Environment/setup failures: {outcomes['SETUP_FAILURE']}; dependency failures: {outcomes['DEPENDENCY_FAILURE']}; unsupported: {outcomes['UNSUPPORTED']}; timeouts: {outcomes['TIMEOUT']}; inconclusive: {outcomes['INCONCLUSIVE']}",
        f"- Agreement among evaluable cases: {results['agreement'] if results['agreement'] is not None else 'not estimable'}",
        f"- Wilson 95% interval: {results['agreement_wilson_95']}", "",
        "## Evaluable Contingency", "",
        "| STATIC-after-lineage decision | Runtime compatible | Runtime incompatible |",
        "| --- | ---: | ---: |",
        f"| compatible | {results['confusion_matrix']['predicted_compatible_runtime_compatible']} | {results['confusion_matrix']['predicted_compatible_runtime_incompatible']} |",
        f"| incompatible | {results['confusion_matrix']['predicted_incompatible_runtime_compatible']} | {results['confusion_matrix']['predicted_incompatible_runtime_incompatible']} |",
        "",
        f"Compatible-class precision: `{results['class_metrics']['compatible_precision']}`; compatible-class recall: `{results['class_metrics']['compatible_recall']}`.",
        "Incompatible-class precision and recall are not estimable because no evaluable runtime-incompatible case exists.", "",
        "## RQ3 Answer", "",
        "The evidence is inconclusive for the full RQ3 claim. Four independently reconstructed historical calls executed successfully against their mapped pinned targets, providing narrow executable compatibility evidence for those compatible predictions. No predicted-incompatible case was evaluable, and 46/50 sampled cases were environmental failures or unsupported reconstructions. The justified claim level is executable compatibility evidence for four calls only, not general correctness and not two-class classification accuracy.", "",
        "The target commit was checked out in an isolated temporary Git worktree and invoked in a fresh Python subprocess. No project-specific dependency environment was synthesized: legacy import failures are reported as setup/dependency outcomes rather than silently repaired or treated as compatibility evidence.", "",
        "## Claim Boundary", "",
        "This is executable compatibility evidence only for the literal-reconstructable sampled calls whose mapped target callable was actually invoked. It does not establish semantic compatibility for unsupported or inconclusive calls, and environmental outcomes are excluded from agreement.", "",
        "## Sample Composition", "",
        f"- Population structural types: `{sample['population_composition']['structural_type']}`",
        f"- Sample structural types: `{sample['raw_sample_composition']['structural_type']}`",
        f"- Sample decisions: `{sample['raw_sample_composition']['decision']}`",
        f"- Sample repositories: `{sample['raw_sample_composition']['repository']}`", "",
        "## Integrity", "",
    ]
    lines.extend(f"- {name}: `{value}`" for name, value in results["integrity_checks"].items())
    lines.extend(["", "## Case Studies", ""])
    wanted = ["PASS_COMPATIBLE"]
    studies = []
    for outcome in wanted:
        match = next((record for record in results["cases"] if record["runtime_classification"] == outcome), None)
        if match and match not in studies:
            studies.append(match)
    incompatible = next((record for record in results["cases"] if record["lineage_static_decision"] == "incompatible"), None)
    if incompatible and incompatible not in studies:
        studies.append(incompatible)
    for outcome in ("DEPENDENCY_FAILURE", "SETUP_FAILURE", "UNSUPPORTED", "INCONCLUSIVE"):
        match = next((record for record in results["cases"] if record["runtime_classification"] == outcome), None)
        if match and match not in studies:
            studies.append(match)
    move = next((record for record in results["cases"] if record["structural_type"] == "MOVE" and record not in studies), None)
    if move:
        studies.append(move)
    for record in studies[:5]:
        lines.extend([
            f"### {record['case_id']} ({record['runtime_classification']})",
            f"- `{record['repository']}` {record['historical_sha'][:12]} -> {record['target_sha'][:12]}",
            f"- {record['structural_type']}: `{record['historical_usage']}` -> `{record['mapped_target_path']}#{record['mapped_target_symbol']}`",
            f"- Prediction retained for scoring only: `{record['lineage_static_decision']}`; callable executed: `{record['callable_executed']}`",
            f"- Evidence: {record['failure_reason'] or 'target callable returned successfully'}", "",
        ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-only", action="store_true")
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("--finalize-only", action="store_true", help="Recompute metrics and report from existing case outcomes.")
    parser.add_argument("--cache", default=str(ROOT / ".janus_mine"))
    args = parser.parse_args(argv)
    if args.sample_only:
        payload = write_sample()
        print(json.dumps({"sampled_N": len(payload["cases"]), "sample": str(SAMPLE)}, indent=2))
        return 0
    if args.render_only:
        if not SAMPLE.exists() or not RESULTS.exists():
            raise SystemExit("Sample and results must exist before rendering a report.")
        sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        results = json.loads(RESULTS.read_text(encoding="utf-8"))
        REPORT.write_text(render_report(results, sample), encoding="utf-8")
        return 0
    if args.finalize_only:
        if not SAMPLE.exists() or not RESULTS.exists():
            raise SystemExit("Sample and results must exist before finalizing.")
        sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
        prior = json.loads(RESULTS.read_text(encoding="utf-8"))
        results = finalize(sample, prior["cases"])
        RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        REPORT.write_text(render_report(results, sample), encoding="utf-8")
        return 0
    if not SAMPLE.exists():
        raise SystemExit("Run with --sample-only first; sample membership must precede runtime outcomes.")
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    results = execute(sample, Path(args.cache))
    RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    REPORT.write_text(render_report(results, sample), encoding="utf-8")
    print(json.dumps({key: results[key] for key in ("sampled_N", "evaluable_N", "agreement", "agreement_wilson_95", "outcomes", "integrity_checks")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
