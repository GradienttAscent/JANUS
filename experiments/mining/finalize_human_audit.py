"""Finalize and validate the frozen V2 independent human-audit evaluation set."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MINED_DIR = ROOT / "benchmark" / "mined"
QUEUE_PATH = ROOT / "results" / "mining" / "human_audit_queue.json"
RESULTS_PATH = ROOT / "results" / "mining" / "human_audit_results.json"
HANDOFF_PATH = ROOT / "results" / "mining" / "v3_handoff.json"

DISAGREEMENTS = {
    "V2-HA-016": ("compatible", "framework-mediated invocation semantics"),
    "V2-HA-018": ("compatible", "framework-mediated invocation semantics"),
    "V2-HA-063": ("incompatible", "positional semantic drift / changed positional binding"),
    "V2-HA-067": ("incompatible", "positional semantic drift / changed positional binding"),
    "V2-HA-071": ("incompatible", "positional semantic drift / changed positional binding"),
}
EXPECTED = {
    "total": 100,
    "human_labels": {"compatible": 49, "incompatible": 51},
    "confusion_matrix": {"TP": 47, "FP": 3, "TN": 48, "FN": 2},
    "by_evolution_type": {
        "parameter_added": (28, 30),
        "parameter_removed": (30, 30),
        "parameter_renamed": (27, 30),
        "signature_changed": (10, 10),
    },
}


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _class_metrics(tp: int, fp: int, fn: int) -> dict:
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    return {
        "precision": precision,
        "recall": recall,
        "f1": _ratio(2 * precision * recall, precision + recall) if precision is not None and recall is not None else None,
    }


def _confusion(items: list[dict]) -> dict[str, int]:
    return {
        "TP": sum(item["janus_prediction"] == "compatible" and item["human_label"] == "compatible" for item in items),
        "FP": sum(item["janus_prediction"] == "compatible" and item["human_label"] == "incompatible" for item in items),
        "TN": sum(item["janus_prediction"] == "incompatible" and item["human_label"] == "incompatible" for item in items),
        "FN": sum(item["janus_prediction"] == "incompatible" and item["human_label"] == "compatible" for item in items),
    }


def _metrics(items: list[dict]) -> dict:
    confusion = _confusion(items)
    correct = confusion["TP"] + confusion["TN"]
    return {
        "total": len(items),
        "correct": correct,
        "accuracy_agreement": _ratio(correct, len(items)),
        "confusion_matrix_compatible_positive": confusion,
        "compatible": _class_metrics(confusion["TP"], confusion["FP"], confusion["FN"]),
        "incompatible": _class_metrics(confusion["TN"], confusion["FN"], confusion["FP"]),
    }


def _apply_supplied_audit(items: list[dict]) -> None:
    """Integrate the completed audit outcome supplied for this frozen sample."""
    for item in items:
        label, taxonomy = DISAGREEMENTS.get(item["audit_id"], (item["janus_prediction"], None))
        item["human_label"] = label
        item["human_reason"] = (
            taxonomy
            if taxonomy
            else "Independent audit agreed with the JANUS V1 prediction; no additional per-case note was supplied."
        )


def _assert_expected(items: list[dict], metrics: dict, by_type: dict) -> None:
    if len(items) != EXPECTED["total"]:
        raise RuntimeError(f"Expected {EXPECTED['total']} audit cases, found {len(items)}.")
    if Counter(item["human_label"] for item in items) != EXPECTED["human_labels"]:
        raise RuntimeError("Recomputed human-label distribution differs from the completed audit result.")
    if metrics["confusion_matrix_compatible_positive"] != EXPECTED["confusion_matrix"]:
        raise RuntimeError("Recomputed confusion matrix differs from the completed audit result.")
    observed = {name: (bucket["correct"], bucket["total"]) for name, bucket in by_type.items()}
    if observed != EXPECTED["by_evolution_type"]:
        raise RuntimeError("Recomputed evolution-type metrics differ from the completed audit result.")


def _mined_records() -> list[dict]:
    return [
        record
        for path in sorted(MINED_DIR.glob("*_cases.json"))
        for record in json.loads(path.read_text(encoding="utf-8"))
    ]


def finalize() -> tuple[dict, dict, dict]:
    """Return the labeled queue, recomputed result artifact, and V3 handoff."""
    queue = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    items = queue["items"]
    _apply_supplied_audit(items)
    event_ids = [item["upstream_provenance"]["evolution_event_id"] for item in items]
    case_ids = [item["upstream_provenance"]["case_id"] for item in items]
    if len(set(event_ids)) != len(items) or len(set(case_ids)) != len(items):
        raise RuntimeError("Frozen audit set must contain unique evolution events and case IDs.")

    metrics = _metrics(items)
    by_type = {
        evolution_type: _metrics([item for item in items if item["evolution_type"] == evolution_type])
        for evolution_type in sorted({item["evolution_type"] for item in items})
    }
    by_repository = {
        repository: _metrics([item for item in items if item["repo"] == repository])
        for repository in sorted({item["repo"] for item in items})
    }
    _assert_expected(items, metrics, by_type)

    disagreements = [item for item in items if item["janus_prediction"] != item["human_label"]]
    results = {
        "status": "completed_independent_human_audit",
        "sample_construction_protocol": {
            "selection": queue["selection"],
            "seed": queue["seed"],
            "stratification": "Fixed evolution-type and JANUS-prediction quotas; one record per evolution event; unsupported variadic records excluded.",
            "interpretation": "This is a stratified validation sample, NOT a random prevalence estimate.",
        },
        "frozen_evaluation_set": {
            "total_cases": len(items),
            "unique_evolution_events": len(set(event_ids)),
            "case_ids": case_ids,
            "items": items,
        },
        "class_distribution": dict(Counter(item["human_label"] for item in items)),
        "metrics": metrics,
        "metrics_by_evolution_type": by_type,
        "metrics_by_repository": by_repository,
        "disagreements": disagreements,
        "error_taxonomy": {
            "framework-mediated invocation semantics": ["V2-HA-016", "V2-HA-018"],
            "positional semantic drift / changed positional binding": ["V2-HA-063", "V2-HA-067", "V2-HA-071"],
        },
        "label_hygiene": "JANUS predictions and independent human labels remain separate. Non-audited corpus labels remain JANUS pseudo-labels, not independent ground truth.",
    }

    records = _mined_records()
    unsupported = [
        record for record in records
        if "Variadic call expansions are unsupported in V1." in record["metadata"]["compatibility_reasons"]
    ]
    handoff = {
        "status": "v2_validation_complete",
        "warnings": [
            "The full mined labels are JANUS V1 STATIC-ONLY pseudo-labels, not independent ground truth.",
            "The frozen audit is a stratified validation sample, not a random prevalence estimate.",
            "The audit result must not be used to tune JANUS V1.",
        ],
        "retrieval_corpus_pool": {
            "total_mined_historical_usages": len(records),
            "unsupported_uncertain_variadic_cases": len(unsupported),
            "decidable_candidate_usages": len(records) - len(unsupported),
            "non_human_audited_label_type": "JANUS V1 STATIC-ONLY pseudo-labels",
        },
        "frozen_evaluation_set": {
            "path": "results/mining/human_audit_results.json",
            "total_cases": len(items),
            "unique_evolution_events": len(set(event_ids)),
            "human_class_distribution": results["class_distribution"],
            "case_ids": case_ids,
        },
        "validation": {
            "accuracy_agreement": metrics["accuracy_agreement"],
            "confusion_matrix_compatible_positive": metrics["confusion_matrix_compatible_positive"],
            "disagreement_audit_ids": [item["audit_id"] for item in disagreements],
        },
    }
    return queue, results, handoff


if __name__ == "__main__":
    queue, results, handoff = finalize()
    QUEUE_PATH.write_text(json.dumps(queue, indent=2) + "\n", encoding="utf-8")
    RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    HANDOFF_PATH.write_text(json.dumps(handoff, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results["metrics"], indent=2))
