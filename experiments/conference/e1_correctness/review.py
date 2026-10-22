"""Blinded-review comparison, adjudication, and safe prediction adapters."""

from __future__ import annotations

import csv
import argparse
from pathlib import Path
from typing import Any

from experiments.conference.e1_correctness.evaluate import (
    COMPATIBILITY, IDENTITY, PSEUDO_COLUMNS, _rows, validate_predictions,
)
from experiments.conference.e3_baselines.schema import compute_case_id
from experiments.conference.e4_hardcases.annotation_schema import validate_annotation_record
from experiments.conference.e4_hardcases.workflow import load_selection


def _write(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def compare_annotations(first_path: Path, second_path: Path, selected_ids: set[str], output: Path) -> list[dict[str, str]]:
    """Write agreement/missingness explicitly; do not infer labels for missing rows."""
    first, second = _rows(first_path), _rows(second_path)
    for name, rows in (("first", first), ("second", second)):
        ids = [row.get("case_id", "") for row in rows]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{name} annotation file has duplicate case IDs")
        for row in rows:
            if row.get("case_id") not in selected_ids:
                raise ValueError(f"{name} annotation case ID is outside selection: {row.get('case_id')}")
            errors = validate_annotation_record(row, selected_ids)
            if errors:
                raise ValueError(f"invalid {name} annotation {row.get('case_id')}: {errors}")
    by_first = {row["case_id"]: row for row in first}
    by_second = {row["case_id"]: row for row in second}
    rows = []
    for case_id in sorted(selected_ids):
        a, b = by_first.get(case_id), by_second.get(case_id)
        status = "MISSING_BOTH" if not a and not b else "MISSING_FIRST" if not a else "MISSING_SECOND" if not b else "AGREE" if (a["identity_label"], a["compatibility_label"]) == (b["identity_label"], b["compatibility_label"]) else "DISAGREE"
        rows.append({
            "case_id": case_id, "comparison_status": status,
            "first_identity_label": a["identity_label"] if a else "", "first_compatibility_label": a["compatibility_label"] if a else "",
            "second_identity_label": b["identity_label"] if b else "", "second_compatibility_label": b["compatibility_label"] if b else "",
        })
    _write(output, list(rows[0]), rows)
    return rows


def adjudication_to_gold(adjudication_path: Path, selected_ids: set[str], output: Path) -> list[dict[str, str]]:
    rows = _rows(adjudication_path)
    ids = [row.get("case_id", "") for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("adjudication file has duplicate case IDs")
    gold = []
    for row in rows:
        if row.get("case_id") not in selected_ids:
            raise ValueError(f"adjudication case ID is outside selection: {row.get('case_id')}")
        if row.get("identity_label") not in IDENTITY or row.get("compatibility_label") not in COMPATIBILITY:
            raise ValueError(f"adjudication has blank or invalid labels: {row.get('case_id')}")
        if not row.get("adjudicator_id") or not row.get("evidence_reference"):
            raise ValueError(f"adjudication lacks provenance: {row.get('case_id')}")
        gold.append({
            "case_id": row["case_id"], "reviewer_id": row["adjudicator_id"],
            "identity_label": row["identity_label"], "compatibility_label": row["compatibility_label"],
        })
    _write(output, ["case_id", "reviewer_id", "identity_label", "compatibility_label"], gold)
    return gold


def adapt_predictions(selection_path: Path, source_path: Path, output: Path, method: str | None = None) -> list[dict[str, str]]:
    """Join E3 baseline rows or E4-native system labels without pseudo-label columns."""
    selected = load_selection(selection_path)
    selected_ids = {case["case_id"] for case in selected}
    raw = _rows(source_path)
    if raw and PSEUDO_COLUMNS & set(raw[0]):
        raise ValueError("prediction source contains forbidden pseudo-label columns")
    if raw and {"predicted_identity_label", "predicted_compatibility_label"} <= set(raw[0]):
        rows = [row for row in raw if row.get("case_id") in selected_ids]
        validate_predictions(rows)
        _write(output, list(rows[0]) if rows else ["case_id", "predicted_identity_label", "predicted_compatibility_label"], rows)
        return rows
    required = {"case_id", "method", "compatibility_status"}
    if not raw or not required <= set(raw[0]):
        raise ValueError("source must be E4-native labels or E3 baseline predictions")
    if not method:
        raise ValueError("E3 baseline source requires --method")
    source_ids = {}
    for case in selected:
        source_case = {
            **case,
            "historical_usages": [case["historical_usage"]],
        }
        source_ids[compute_case_id(source_case)] = case
    status_to_label = {
        "compatible": "COMPATIBLE", "incompatible": "INCOMPATIBLE",
        "abstain": "INDETERMINATE", "unsupported": "INDETERMINATE",
    }
    rows = []
    for row in raw:
        if row.get("method") != method or row.get("case_id") not in source_ids:
            continue
        case = source_ids[row["case_id"]]
        rows.append({
            "case_id": case["case_id"],
            "source": f"E3:{method}",
            # A baseline mapping is a proposed match; abstentions remain explicit.
            "predicted_identity_label": "MATCH" if row.get("identity_status") == "mapped" else "INDETERMINATE",
            "predicted_compatibility_label": status_to_label.get(row.get("compatibility_status"), "INDETERMINATE"),
            "repository": case["repository"],
            "structural_event_type": case["structural_event_type"],
        })
    validate_predictions(rows)
    _write(output, list(rows[0]) if rows else ["case_id", "predicted_identity_label", "predicted_compatibility_label"], rows)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("compare", "adjudicate", "adapt"):
        command = commands.add_parser(name)
        command.add_argument("--selection", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
    compare = commands.choices["compare"]
    compare.add_argument("--first", type=Path, required=True)
    compare.add_argument("--second", type=Path, required=True)
    adjudicate = commands.choices["adjudicate"]
    adjudicate.add_argument("--input", type=Path, required=True)
    adapt = commands.choices["adapt"]
    adapt.add_argument("--source", type=Path, required=True)
    adapt.add_argument("--method")
    args = parser.parse_args()
    selected_ids = {case["case_id"] for case in load_selection(args.selection)}
    if args.command == "compare":
        compare_annotations(args.first, args.second, selected_ids, args.output)
    elif args.command == "adjudicate":
        adjudication_to_gold(args.input, selected_ids, args.output)
    else:
        adapt_predictions(args.selection, args.source, args.output, args.method)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
