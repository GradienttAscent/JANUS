"""Blinded, resumable LLM annotation for the V2 validation sample.

LLM labels are model outputs, never human labels or JANUS-derived labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from experiments.mining.validation import FORBIDDEN, LABELS, validate_blind

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / "results" / "validation"
PROMPT = """You are independently judging static API compatibility. Use ONLY the case evidence below. Do not infer any system prediction. Return strict JSON only: {{\"label\": \"compatible|incompatible|uncertain\", \"confidence\": \"high|medium|low\", \"reason\": \"...\", \"evidence\": \"...\"}}. COMPATIBLE means the supplied historical usage remains valid against the target API based on available evidence. INCOMPATIBLE means it conflicts with the target API. UNCERTAIN means evidence is insufficient.\n\nEvolution type: {evolution_type}\nHistorical definition:\n{historical_definition}\n\nTarget definition:\n{target_definition}\n\nHistorical usage:\n{historical_usage}\n\nSource/provenance: {repository} {source_path}:{source_line}; target {target_path}; commits {historical_commit}..{target_commit}\n"""


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _prompt(case: dict) -> str:
    return PROMPT.format(**{key: case[key] for key in ("evolution_type", "historical_definition", "target_definition", "historical_usage", "repository", "source_path", "source_line", "target_path", "historical_commit", "target_commit")})


def _request(endpoint: str, api_key: str, model: str, prompt: str) -> str:
    payload = json.dumps({"model": model, "temperature": 0, "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}}).encode("utf-8")
    request = Request(endpoint.rstrip("/") + "/chat/completions", data=payload, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=120) as response:
        body = json.loads(response.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"]


def _parse(raw: str, error: str = "") -> dict:
    try:
        parsed = json.loads(raw)
        if parsed.get("label") not in LABELS or parsed.get("confidence") not in {"high", "medium", "low"}:
            raise ValueError("invalid label or confidence")
        if not isinstance(parsed.get("reason"), str) or not isinstance(parsed.get("evidence"), str):
            raise ValueError("reason and evidence must be strings")
        return {"llm_label": parsed["label"], "confidence": parsed["confidence"], "reason": parsed["reason"], "evidence": parsed["evidence"], "status": "complete"}
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return {"llm_label": "uncertain", "confidence": "low", "reason": f"LLM response unusable: {error or exc}", "evidence": "", "status": "error"}


def annotate(input_path: Path, output_path: Path, annotator: str, model: str, endpoint: str, api_key: str, request_fn=_request) -> dict:
    """Run one independent pass, checkpointing after every case."""
    source = _read(input_path)
    validate_blind(source)
    existing = _read(output_path) if output_path.exists() else {"items": []}
    completed = {item["case_id"]: item for item in existing.get("items", []) if item.get("status") in {"complete", "error"}}
    config = {"annotator": annotator, "model": model, "endpoint": endpoint, "temperature": 0, "prompt_sha256": hashlib.sha256(PROMPT.encode("utf-8")).hexdigest(), "timestamp_utc": datetime.now(timezone.utc).isoformat(), "input": str(input_path)}
    for case in source["items"]:
        if case["case_id"] in completed:
            continue
        prompt = _prompt(case)
        try:
            raw, error = request_fn(endpoint, api_key, model, prompt), ""
        except (URLError, KeyError, OSError, TimeoutError, ValueError) as exc:
            raw, error = "", str(exc)
        result = _parse(raw, error)
        completed[case["case_id"]] = {"case_id": case["case_id"], "event_id": case["event_id"], "repository": case["repository"], "evolution_type": case["evolution_type"], **result, f"llm_label_{annotator}": result["llm_label"], "raw_response": raw}
        _write(output_path, {"study": "llm_blinded_annotation", "configuration": config, "items": [completed[c["case_id"]] for c in source["items"] if c["case_id"] in completed]})
    return _read(output_path)


def _pairs(a: dict, b: dict) -> list[tuple[dict, dict]]:
    validate_blind(a); validate_blind(b)
    by_a, by_b = ({item["case_id"]: item for item in package["items"]} for package in (a, b))
    if set(by_a) != set(by_b) or not by_a:
        raise ValueError("LLM annotation case IDs differ or are empty.")
    if any(item.get("llm_label") not in LABELS for item in [*by_a.values(), *by_b.values()]):
        raise ValueError("LLM annotations are incomplete.")
    return [(by_a[key], by_b[key]) for key in sorted(by_a)]


def summarize(a_path: Path, b_path: Path) -> dict:
    """Produce agreement metrics without using JANUS or human labels."""
    pairs = _pairs(_read(a_path), _read(b_path))
    labels = sorted(LABELS)
    raw_count = sum(a["llm_label"] == b["llm_label"] for a, b in pairs)
    dist_a, dist_b = Counter(a["llm_label"] for a, _ in pairs), Counter(b["llm_label"] for _, b in pairs)
    expected = sum(dist_a[label] * dist_b[label] for label in labels) / len(pairs) ** 2
    def evidence(a: dict, b: dict) -> dict:
        return {"case_id": a["case_id"], "event_id": a["event_id"], "repository": a["repository"], "evolution_type": a["evolution_type"], "llm_label_A": a["llm_label"], "llm_label_B": b["llm_label"], "reason_A": a["reason"], "reason_B": b["reason"]}
    disagreements = [evidence(a, b) for a, b in pairs if a["llm_label"] != b["llm_label"]]
    adjudication_cases = [evidence(a, b) for a, b in pairs if a["llm_label"] != b["llm_label"] or "uncertain" in {a["llm_label"], b["llm_label"]}]
    def grouped(field: str) -> dict:
        groups: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
        for pair in pairs: groups[pair[0][field]].append(pair)
        return {key: {"agreed": sum(x["llm_label"] == y["llm_label"] for x, y in value), "total": len(value)} for key, value in sorted(groups.items())}
    return {"N": len(pairs), "label_distribution_A": dict(dist_a), "label_distribution_B": dict(dist_b), "confidence_distribution_A": dict(Counter(a["confidence"] for a, _ in pairs)), "confidence_distribution_B": dict(Counter(b["confidence"] for _, b in pairs)), "raw_agreement": raw_count / len(pairs), "cohens_kappa": (raw_count / len(pairs) - expected) / (1 - expected) if expected != 1 else None, "confusion_matrix_A_rows_B_columns": {a: {b: sum(x["llm_label"] == a and y["llm_label"] == b for x, y in pairs) for b in labels} for a in labels}, "disagreements": disagreements, "adjudication_cases": adjudication_cases, "uncertain_counts": {"A": dist_a["uncertain"], "B": dist_b["uncertain"], "either": sum("uncertain" in {a["llm_label"], b["llm_label"]} for a, b in pairs)}, "by_evolution_type": grouped("evolution_type"), "by_repository": grouped("repository")}


def adjudication_queue(summary: dict) -> dict:
    """Create blank model-adjudication entries only for disagreement/uncertainty."""
    selected = {item["case_id"]: item for item in summary["adjudication_cases"]}
    return {"study": "llm_adjudication", "instruction": "A third model may judge only from blinded evidence and A/B outputs; no JANUS prediction is available.", "items": [{**item, "model_adjudicated_label": "", "model_adjudicated_reason": "", "model_adjudicated_evidence": ""} for item in selected.values()]}


def human_check_subset(blinded_path: Path, a_path: Path, b_path: Path, summary: dict, size: int = 30) -> dict:
    """Freeze a blinded human-check sample after LLM output, without LLM labels."""
    package = _read(blinded_path)
    validate_blind(package)
    by_id = {item["case_id"]: item for item in package["items"]}
    categories: dict[str, set[str]] = {
        "disagreement_or_uncertain": {item["case_id"] for item in summary["adjudication_cases"]},
        "compatible_consensus": set(), "incompatible_consensus": set(),
    }
    for left, right in _pairs(_read(a_path), _read(b_path)):
        if left["llm_label"] == right["llm_label"] == "compatible":
            categories["compatible_consensus"].add(left["case_id"])
        elif left["llm_label"] == right["llm_label"] == "incompatible":
            categories["incompatible_consensus"].add(left["case_id"])
    chosen: list[str] = []
    for evolution_type in sorted({case["evolution_type"] for case in by_id.values()}):
        candidate = next((case["case_id"] for case in sorted(by_id.values(), key=lambda x: hashlib.sha256(("type:" + x["case_id"]).encode()).hexdigest()) if case["evolution_type"] == evolution_type), None)
        if candidate: chosen.append(candidate)
    for category in sorted(categories):
        for case_id in sorted(categories[category], key=lambda x: hashlib.sha256((category + x).encode()).hexdigest()):
            if case_id not in chosen: chosen.append(case_id)
    for case in sorted(by_id.values(), key=lambda x: hashlib.sha256(("fill:" + x["case_id"]).encode()).hexdigest()):
        if len(chosen) >= size: break
        if case["case_id"] not in chosen: chosen.append(case["case_id"])
    items = [{**by_id[case_id], "human_label": "", "human_reason": "", "confidence": "", "uncertain_reason": ""} for case_id in chosen[:size]]
    return {"study": "llm_human_check_subset", "selection": "Blinded deterministic sample containing all evolution types, repositories, LLM disagreement/uncertainty, and compatible/incompatible consensus cases; no LLM labels are included.", "items": items}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=os.getenv("JANUS_LLM_MODEL", ""))
    parser.add_argument("--endpoint", default=os.getenv("OPENAI_BASE_URL", ""))
    parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY", ""))
    parser.add_argument("--summarize-only", action="store_true")
    args = parser.parse_args()
    a, b = VALIDATION / "llm_annotator_A.json", VALIDATION / "llm_annotator_B.json"
    if not args.summarize_only:
        if not (args.model and args.endpoint and args.api_key):
            raise SystemExit("Set --model, --endpoint, and --api-key (or their environment variables).")
        annotate(VALIDATION / "blinded_cases.json", a, "A", args.model, args.endpoint, args.api_key)
        annotate(VALIDATION / "blinded_cases.json", b, "B", args.model, args.endpoint, args.api_key)
    summary = summarize(a, b)
    _write(VALIDATION / "llm_annotation_report.json", summary)
    _write(VALIDATION / "llm_adjudication_queue.json", adjudication_queue(summary))
    _write(VALIDATION / "llm_human_check_subset.json", human_check_subset(VALIDATION / "blinded_cases.json", a, b, summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
