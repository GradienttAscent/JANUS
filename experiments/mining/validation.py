"""Prediction-blinded annotation, prevalence, and runtime-study preparation.

This module intentionally never derives a human label from a JANUS decision.
It prepares frozen packages and computes agreement only after people annotate.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / "results" / "validation"
LEGACY_QUEUE = ROOT / "results" / "mining" / "human_audit_queue.json"
MINED = ROOT / "benchmark" / "mined"
LABELS = {"compatible", "incompatible", "uncertain"}
RUNTIME_OUTCOMES = {"PASS", "FAIL_COMPATIBILITY", "SETUP_FAILURE", "DEPENDENCY_FAILURE", "TIMEOUT", "UNSUPPORTED", "INCONCLUSIVE"}
FORBIDDEN = {"janus_prediction", "pseudo_label", "ground_truth_compatible", "ground_truth_reason", "agreement"}
BLANK = {"human_label": "", "human_reason": "", "confidence": "", "uncertain_reason": ""}


def _json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def mined_records() -> list[dict]:
    return [record for path in sorted(MINED.glob("*_cases.json")) for record in _json(path)]


def _case(item: dict) -> dict:
    provenance = item["upstream_provenance"]
    return {
        "case_id": provenance["case_id"],
        "event_id": provenance["evolution_event_id"],
        "repository": item["repo"],
        "repository_url": provenance["repository_url"],
        "evolution_type": item["evolution_type"],
        "historical_commit": item["historical_commit"],
        "target_commit": item["target_commit"],
        "historical_definition": item["historical_definition"],
        "target_definition": item["target_definition"],
        "historical_usage": item["historical_call"],
        "source_path": item["historical_call_file"],
        "source_line": item["historical_call_line"],
        "target_path": provenance["evolution_event_id"].split(":", 2)[-1].split("#", 1)[0],
        "provenance": provenance["provenance"],
    }


def _annotation_package(cases: list[dict], study: str, seed: str, selection: str) -> dict:
    return {"study": study, "seed": seed, "selection": selection, "label_definition": "static_syntactic_compatibility", "items": cases}


def _annotator(package: dict, annotator: str) -> dict:
    return {**package, "annotator": annotator, "items": [{**case, **BLANK} for case in package["items"]]}


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _rank(seed: str, value: str) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode("utf-8")).hexdigest()


def _one_per_event(records: list[dict]) -> list[dict]:
    selected: dict[str, dict] = {}
    for record in sorted(records, key=lambda r: r["case_id"]):
        selected.setdefault(record["metadata"]["evolution_event_id"], record)
    return list(selected.values())


def _record_case(record: dict) -> dict:
    metadata = record["metadata"]
    return {
        "case_id": record["case_id"], "event_id": metadata["evolution_event_id"],
        "repository": record["repository"], "repository_url": metadata["repository_url"],
        "evolution_type": record["evolution_type"], "historical_commit": record["historical_commit"],
        "target_commit": record["target_commit"], "historical_definition": record["historical_signature"],
        "target_definition": record["target_signature"], "historical_usage": record["historical_snippet"],
        "source_path": metadata["call_site_path"], "source_line": metadata["call_site_line"],
        "target_path": record["file"], "provenance": metadata["provenance"],
    }


def prepare(output: Path = VALIDATION, prevalence_size: int = 40, runtime_size: int = 40) -> dict:
    """Freeze packages from committed inputs without reading their pseudo-labels."""
    legacy = _json(LEGACY_QUEUE)
    cases = [_case(item) for item in legacy["items"]]
    if len(cases) != 100 or len({c["case_id"] for c in cases}) != 100 or len({c["event_id"] for c in cases}) != 100:
        raise ValueError("The frozen validation starting sample must contain 100 unique cases/events.")
    validation = _annotation_package(cases, "validation_benchmark", "janus-v2-validation-blinded-v1", "Preserved 100 unique-event historical sample; system decisions removed before annotation.")
    _write(output / "blinded_cases.json", validation)
    _write(output / "annotator_A.json", _annotator(validation, "A"))
    _write(output / "annotator_B.json", _annotator(validation, "B"))

    eligible = _one_per_event(mined_records())
    seed = "janus-v2-prevalence-random-v1"
    prevalence = sorted(eligible, key=lambda r: _rank(seed, r["metadata"]["evolution_event_id"]))[:prevalence_size]
    prevalence_cases = [_record_case(record) for record in prevalence]
    package = _annotation_package(prevalence_cases, "prevalence_sample", seed, "One usage chosen per event, then SHA-256 seeded simple random sample; no JANUS-label balancing.")
    base = output / "prevalence"
    _write(base / "blinded_cases.json", package)
    _write(base / "annotator_A.json", _annotator(package, "A"))
    _write(base / "annotator_B.json", _annotator(package, "B"))

    # Deterministically stratify only by repository and evolution type before runtime results exist.
    ordered = sorted(eligible, key=lambda r: (_rank("janus-v2-runtime-v1", r["metadata"]["evolution_event_id"]), r["case_id"]))
    buckets: dict[str, list[dict]] = defaultdict(list)
    for record in ordered:
        buckets[record["evolution_type"]].append(record)
    chosen = [record for kind in sorted(buckets) for record in buckets[kind][:max(1, runtime_size // max(1, len(buckets)))]]
    chosen = sorted(chosen, key=lambda r: _rank("janus-v2-runtime-v1", r["metadata"]["evolution_event_id"]))[:runtime_size]
    runtime = {"study": "runtime_validation_preparation", "status": "NOT_EXECUTED", "selection": "Deterministic type-stratified sample before runtime execution; setup failures are not compatibility failures.", "outcomes": ["PASS", "FAIL_COMPATIBILITY", "SETUP_FAILURE", "DEPENDENCY_FAILURE", "TIMEOUT", "UNSUPPORTED", "INCONCLUSIVE"], "items": [{**_record_case(r), "environment": "", "command": "", "stdout": "", "stderr": "", "exception": "", "exit_code": None, "runtime_label": "", "evidence": ""} for r in chosen]}
    _write(output / "runtime_validation_plan.json", runtime)
    return {"validation": validation, "prevalence": package, "runtime": runtime}


def validate_blind(package: dict) -> None:
    def walk(value: object) -> None:
        if isinstance(value, dict):
            forbidden = FORBIDDEN & set(value)
            if forbidden:
                raise ValueError(f"Prediction leakage: {sorted(forbidden)}")
            for child in value.values(): walk(child)
        elif isinstance(value, list):
            for child in value: walk(child)
    walk(package)


def agreement(annotator_a: Path, annotator_b: Path) -> dict:
    """Compute agreement from submitted files; refuses blank or malformed labels."""
    a, b = _json(annotator_a), _json(annotator_b)
    validate_blind(a); validate_blind(b)
    by_a, by_b = ({x["case_id"]: x for x in package["items"]} for package in (a, b))
    if set(by_a) != set(by_b): raise ValueError("Annotator case IDs differ.")
    pairs = [(by_a[key], by_b[key]) for key in sorted(by_a)]
    if not pairs or any(x["human_label"] not in LABELS or y["human_label"] not in LABELS for x, y in pairs):
        raise ValueError("HUMAN ANNOTATION REQUIRED: both files need valid labels.")
    raw = sum(x["human_label"] == y["human_label"] for x, y in pairs) / len(pairs)
    pa = Counter(x["human_label"] for x, _ in pairs); pb = Counter(y["human_label"] for _, y in pairs)
    expected = sum(pa[label] * pb[label] for label in LABELS) / len(pairs) ** 2
    kappa = (raw - expected) / (1 - expected) if expected != 1 else None
    disagreements = [{"case_id": x["case_id"], "A": x["human_label"], "B": y["human_label"]} for x, y in pairs if x["human_label"] != y["human_label"]]
    def rate(selected: list[tuple[dict, dict]]) -> dict:
        return {"agreed": sum(x["human_label"] == y["human_label"] for x, y in selected), "total": len(selected)}
    return {"total": len(pairs), "raw_agreement": raw, "cohens_kappa": kappa, "disagreements": disagreements,
            "per_class_agreement": {label: rate([(x, y) for x, y in pairs if x["human_label"] == label or y["human_label"] == label]) for label in sorted(LABELS)},
            "per_evolution_type_agreement": {kind: rate([(x, y) for x, y in pairs if x["evolution_type"] == kind]) for kind in sorted({x["evolution_type"] for x, _ in pairs})}}


def import_adjudication(annotations: Path, adjudication: Path) -> list[dict]:
    """Import explicit human adjudications keyed by case ID; no predictions accepted."""
    package, decisions = _json(annotations), _json(adjudication)
    validate_blind(package); validate_blind(decisions)
    by_id = {item["case_id"]: item for item in decisions["items"]}
    merged = []
    for item in package["items"]:
        decision = by_id.get(item["case_id"])
        if not decision or decision.get("human_label") not in LABELS:
            raise ValueError("Adjudication is missing a valid human label for a case.")
        merged.append({**item, "human_label": decision["human_label"], "human_reason": decision.get("human_reason", ""), "confidence": decision.get("confidence", ""), "uncertain_reason": decision.get("uncertain_reason", "")})
    return merged


def freeze_benchmark(annotations: Path, adjudication: Path, output: Path) -> dict:
    """Freeze only explicit adjudicated human labels, retaining their provenance."""
    items = import_adjudication(annotations, adjudication)
    frozen = {"status": "human_adjudicated", "label_provenance": "blinded_human_adjudication", "items": items}
    _write(output, frozen)
    return frozen


def runtime_summary(raw_results: Path) -> dict:
    """Regenerate runtime aggregate counts from executed raw records only."""
    study = _json(raw_results)
    outcomes = [item.get("runtime_label", "") for item in study["items"]]
    if any(outcome not in RUNTIME_OUTCOMES for outcome in outcomes):
        raise ValueError("Runtime results are incomplete or contain an invalid outcome.")
    counts = Counter(outcomes)
    executed = len(outcomes)
    return {"total": executed, "outcomes": {name: counts[name] for name in sorted(RUNTIME_OUTCOMES)},
            "compatibility_pass_rate": counts["PASS"] / (counts["PASS"] + counts["FAIL_COMPATIBILITY"]) if counts["PASS"] + counts["FAIL_COMPATIBILITY"] else None,
            "note": "Setup, dependency, timeout, unsupported, and inconclusive outcomes are excluded from compatibility rates."}


if __name__ == "__main__":
    prepare()
