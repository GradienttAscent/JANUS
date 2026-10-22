"""Evaluate prediction labels only against independently supplied gold CSVs."""

from __future__ import annotations

import argparse
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

IDENTITY = {"MATCH", "MISMATCH", "INDETERMINATE"}
COMPATIBILITY = {"COMPATIBLE", "INCOMPATIBLE", "INDETERMINATE"}
REQUIRED_GOLD = {"case_id", "identity_label", "compatibility_label"}
REQUIRED_PREDICTIONS = {"case_id", "predicted_identity_label", "predicted_compatibility_label"}
PSEUDO_COLUMNS = {"janus_lineage_outcome", "static_only_outcome", "ground_truth_compatible", "pseudo_label"}


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _validate_rows(rows: list[dict[str, str]], required: set[str], kind: str) -> None:
    if not rows:
        raise ValueError(f"{kind} CSV is empty")
    columns = set(rows[0])
    missing = required - columns
    if missing:
        raise ValueError(f"{kind} CSV missing columns: {sorted(missing)}")
    pseudo = PSEUDO_COLUMNS & columns
    if pseudo:
        raise ValueError(f"{kind} CSV contains forbidden pseudo-label columns: {sorted(pseudo)}")
    ids = [row["case_id"] for row in rows]
    if any(not case_id.startswith("e4-") for case_id in ids):
        raise ValueError(f"{kind} CSV must use opaque e4-* case IDs")
    if len(ids) != len(set(ids)):
        raise ValueError(f"{kind} CSV has duplicate case_id values")


def validate_gold(rows: list[dict[str, str]]) -> None:
    _validate_rows(rows, REQUIRED_GOLD, "gold")
    for row in rows:
        if row["identity_label"] not in IDENTITY:
            raise ValueError(f"invalid gold identity label for {row['case_id']}")
        if row["compatibility_label"] not in COMPATIBILITY:
            raise ValueError(f"invalid gold compatibility label for {row['case_id']}")
        if not row.get("reviewer_id"):
            raise ValueError(f"gold row {row['case_id']} lacks reviewer provenance")


def validate_predictions(rows: list[dict[str, str]]) -> None:
    _validate_rows(rows, REQUIRED_PREDICTIONS, "prediction")
    for row in rows:
        if row["predicted_identity_label"] not in IDENTITY:
            raise ValueError(f"invalid prediction identity label for {row['case_id']}")
        if row["predicted_compatibility_label"] not in COMPATIBILITY:
            raise ValueError(f"invalid prediction compatibility label for {row['case_id']}")


def wilson_interval(successes: int, total: int) -> tuple[float | None, float | None]:
    if not total:
        return None, None
    z = 1.959964
    proportion = successes / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def _metric(rows: list[dict[str, str]]) -> dict[str, Any]:
    labeled = [row for row in rows if row["identity_label"] != "INDETERMINATE" and row["compatibility_label"] != "INDETERMINATE"]
    identity_correct = sum(row["predicted_identity_label"] == row["identity_label"] for row in labeled)
    compatibility_correct = sum(row["predicted_compatibility_label"] == row["compatibility_label"] for row in labeled)
    resolved = sum(row["predicted_compatibility_label"] != "INDETERMINATE" for row in rows)
    identity_ci = wilson_interval(identity_correct, len(labeled))
    compatibility_ci = wilson_interval(compatibility_correct, len(labeled))
    coverage_ci = wilson_interval(resolved, len(rows))
    return {
        "joined_cases": len(rows),
        "evaluable_cases": len(labeled),
        "missing_or_indeterminate_labels": len(rows) - len(labeled),
        "identity_correct": identity_correct,
        "identity_accuracy": identity_correct / len(labeled) if labeled else None,
        "identity_ci_low": identity_ci[0],
        "identity_ci_high": identity_ci[1],
        "compatibility_correct": compatibility_correct,
        "compatibility_accuracy": compatibility_correct / len(labeled) if labeled else None,
        "compatibility_ci_low": compatibility_ci[0],
        "compatibility_ci_high": compatibility_ci[1],
        "resolved_predictions": resolved,
        "coverage": resolved / len(rows) if rows else None,
        "coverage_ci_low": coverage_ci[0],
        "coverage_ci_high": coverage_ci[1],
        "abstentions": len(rows) - resolved,
    }


def evaluate(gold_path: Path, predictions_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    gold, predictions = _rows(gold_path), _rows(predictions_path)
    validate_gold(gold)
    validate_predictions(predictions)
    gold_by_id = {row["case_id"]: row for row in gold}
    joined: list[dict[str, str]] = []
    for prediction in predictions:
        gold_row = gold_by_id.get(prediction["case_id"])
        if gold_row:
            joined.append({**gold_row, **prediction})
    missing_predictions = sorted(set(gold_by_id) - {row["case_id"] for row in predictions})
    result: dict[str, Any] = {
        "claim_boundary": "Correctness is measured only on supplied independently labelled gold rows; coverage is not accuracy.",
        "gold_rows": len(gold),
        "prediction_rows": len(predictions),
        "joined_rows": len(joined),
        "gold_without_prediction": len(missing_predictions),
        "overall": _metric(joined),
        "by_event_type": {},
        "by_repository": {},
    }
    for field, destination in (("structural_event_type", "by_event_type"), ("repository", "by_repository")):
        groups: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in joined:
            groups[row.get(field) or "UNSPECIFIED"].append(row)
        result[destination] = {key: _metric(value) for key, value in sorted(groups.items())}
    return result, joined


def write_outputs(result: dict[str, Any], output_csv: Path, output_markdown: Path) -> None:
    rows = []
    for scope, metrics in [("overall", result["overall"])] + [(f"event:{key}", value) for key, value in result["by_event_type"].items()] + [(f"repository:{key}", value) for key, value in result["by_repository"].items()]:
        rows.append({"scope": scope, **metrics})
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    overall = result["overall"]
    def rate(value: float | None) -> str:
        return "N/A" if value is None else f"{value:.4%}"
    output_markdown.write_text(
        "# E1 Independent Correctness Evaluation\n\n"
        f"{result['claim_boundary']}\n\n"
        f"Gold rows: {result['gold_rows']}; prediction rows: {result['prediction_rows']}; joined rows: {result['joined_rows']}.\n\n"
        "| Metric | Value |\n|---|---:|\n"
        f"| Identity accuracy | {rate(overall['identity_accuracy'])} |\n"
        f"| Compatibility accuracy | {rate(overall['compatibility_accuracy'])} |\n"
        f"| Coverage | {rate(overall['coverage'])} |\n"
        f"| Abstentions | {overall['abstentions']} |\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True, help="Independent human/adjudicated gold CSV")
    parser.add_argument("--predictions", type=Path, required=True, help="Prediction CSV using E1 label columns")
    parser.add_argument("--output-csv", type=Path, required=True)
    parser.add_argument("--output-markdown", type=Path, required=True)
    args = parser.parse_args()
    result, _ = evaluate(args.gold, args.predictions)
    write_outputs(result, args.output_csv, args.output_markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
