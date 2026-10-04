"""Build the deterministic V2 human-audit queue before human adjudication."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MINED_DIR = ROOT / "benchmark" / "mined"
REPORT_PATH = ROOT / "results" / "mining" / "mining_report.json"
QUEUE_PATH = ROOT / "results" / "mining" / "human_audit_queue.json"
HANDOFF_PATH = ROOT / "results" / "mining" / "v3_handoff.json"
SEED = "janus-v2-human-audit-100-v1"
QUOTAS = {
    ("parameter_added", True): 15,
    ("parameter_added", False): 15,
    ("parameter_removed", True): 14,
    ("parameter_removed", False): 16,
    ("parameter_renamed", True): 14,
    ("parameter_renamed", False): 16,
    ("signature_changed", True): 7,
    ("signature_changed", False): 3,
}


def _records() -> list[dict]:
    return [
        record
        for path in sorted(MINED_DIR.glob("*_cases.json"))
        for record in json.loads(path.read_text(encoding="utf-8"))
    ]


def _unsupported(record: dict) -> bool:
    return any(
        "Variadic call expansions are unsupported in V1." in reason
        for reason in record["metadata"]["compatibility_reasons"]
    )


def _rank(record: dict) -> str:
    return hashlib.sha256(f"{SEED}\0{record['case_id']}".encode()).hexdigest()


def _queue_item(record: dict, audit_id: str) -> dict:
    metadata = record["metadata"]
    return {
        "audit_id": audit_id,
        "repo": record["repository"],
        "evolution_type": record["evolution_type"],
        "historical_commit": record["historical_commit"],
        "target_commit": record["target_commit"],
        "historical_definition": record["historical_signature"],
        "target_definition": record["target_signature"],
        "historical_call": record["historical_snippet"],
        "historical_call_file": metadata["call_site_path"],
        "historical_call_line": metadata["call_site_line"],
        "upstream_provenance": {
            "repository_url": metadata["repository_url"],
            "evolution_event_id": metadata["evolution_event_id"],
            "provenance": metadata["provenance"],
            "case_id": record["case_id"],
        },
        "janus_prediction": "compatible" if record["ground_truth_compatible"] else "incompatible",
        "human_label": "",
        "human_reason": "",
    }


def build() -> tuple[dict, dict]:
    """Select 100 unique events without assigning human annotations."""
    records = _records()
    identifiers = Counter(record["case_id"] for record in records)
    decidable = [record for record in records if not _unsupported(record)]
    eligible = [record for record in decidable if identifiers[record["case_id"]] == 1]
    selected: list[dict] = []
    selected_events: set[str] = set()
    for (evolution_type, compatible), quota in QUOTAS.items():
        candidates = sorted(
            (
                record
                for record in eligible
                if record["evolution_type"] == evolution_type
                and record["ground_truth_compatible"] is compatible
            ),
            key=lambda record: (_rank(record), record["case_id"]),
        )
        taken = 0
        for record in candidates:
            event_id = record["metadata"]["evolution_event_id"]
            if event_id in selected_events:
                continue
            selected.append(record)
            selected_events.add(event_id)
            taken += 1
            if taken == quota:
                break
        if taken != quota:
            raise RuntimeError(f"Could not fill audit quota {(evolution_type, compatible)}.")
    items = [_queue_item(record, f"V2-HA-{index:03d}") for index, record in enumerate(selected, start=1)]
    composition = {
        "total": len(items),
        "unique_events": len(selected_events),
        "repositories": sorted({item["repo"] for item in items}),
        "by_evolution_type": dict(Counter(item["evolution_type"] for item in items)),
        "by_janus_prediction": dict(Counter(item["janus_prediction"] for item in items)),
        "by_repository": dict(Counter(item["repo"] for item in items)),
    }
    queue = {
        "seed": SEED,
        "selection": "SHA-256 rank within fixed evolution-type and JANUS-prediction quotas; one item per evolution event",
        "composition": composition,
        "items": items,
    }
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    handoff = {
        "status": "pending_independent_human_annotation",
        "warning": "JANUS predictions are pseudo-labels from janus.scoring.engine.assess_compatibility and are not independent ground truth.",
        "candidate_dataset": {
            "repositories": report["repositories_scanned"],
            "events": report["independent_events"],
            "usages": len(records),
        },
        "label_hygiene": {
            "decidable_records": len(decidable),
            "uncertain_unsupported_records": len(records) - len(decidable),
            "pseudo_compatible": sum(record["ground_truth_compatible"] for record in decidable),
            "pseudo_incompatible": sum(not record["ground_truth_compatible"] for record in decidable),
            "duplicate_case_ids": [case_id for case_id, count in identifiers.items() if count > 1],
        },
        "human_audit_queue": {
            "path": "results/mining/human_audit_queue.json",
            "composition": composition,
            "human_labels_assigned": 0,
        },
        "v3_dataset_recommendation": {
            "status": "do_not_use_for_evaluation_until_human_labels_are_complete",
            "provisional_exploratory_corpus": "2097 decidable pseudo-labelled records only",
            "excluded_uncertain_records": len(records) - len(decidable),
        },
    }
    return queue, handoff


if __name__ == "__main__":
    queue, handoff = build()
    QUEUE_PATH.write_text(json.dumps(queue, indent=2) + "\n", encoding="utf-8")
    HANDOFF_PATH.write_text(json.dumps(handoff, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(queue["composition"], indent=2))
