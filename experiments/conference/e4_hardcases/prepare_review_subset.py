"""Prepare a small, balanced, prediction-blind review package for two annotators."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from experiments.conference.e4_hardcases.workflow import blinded_record, load_selection, packet_has_forbidden_keys

REVIEW_FIELDS = [
    "case_id", "reviewer_id", "identity_label", "compatibility_label",
    "evidence_reference", "rationale", "confidence", "indeterminate_reason",
]
ADJUDICATION_FIELDS = [
    "case_id", "adjudicator_id", "identity_label", "compatibility_label",
    "evidence_reference", "rationale", "confidence", "adjudication_note",
]


def _rank(case: dict[str, Any]) -> str:
    return hashlib.sha256(f"review-24-v1|{case['case_id']}".encode("utf-8")).hexdigest()


def choose_subset(cases: list[dict[str, Any]], count: int = 24) -> list[dict[str, Any]]:
    """Allocate 14 MOVE, 8 WRAPPER, 1 ALIAS, and 1 RE_EXPORT review cases."""
    quotas = {"MOVE": 14, "WRAPPER": 8, "ALIAS": 1, "RE_EXPORT": 1}
    if count != sum(quotas.values()):
        raise ValueError("the fixed 24-case protocol uses event quotas totaling 24")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        grouped[case["structural_event_type"]].append(case)
    selected: list[dict[str, Any]] = []
    for event_type, quota in quotas.items():
        ranked = sorted(grouped[event_type], key=_rank)
        if len(ranked) < quota:
            raise ValueError(f"selection has only {len(ranked)} {event_type} cases; need {quota}")
        selected.extend(ranked[:quota])
    return sorted(selected, key=lambda case: case["case_id"])


def _write_template(path: Path, cases: list[dict[str, Any]], reviewer_id: str) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        for case in cases:
            writer.writerow({"case_id": case["case_id"], "reviewer_id": reviewer_id})


def prepare(input_path: Path, output_dir: Path) -> list[dict[str, Any]]:
    cases = choose_subset(load_selection(input_path))
    packets = [blinded_record(case) for case in cases]
    if packet_has_forbidden_keys(packets):
        raise ValueError("outcome-bearing field found in review packet")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "review_packet.json").write_text(json.dumps(packets, indent=2) + "\n", encoding="utf-8")
    _write_template(output_dir / "gowri_annotation_template.csv", cases, "Gowri")
    _write_template(output_dir / "shivha_annotation_template.csv", cases, "Shivha")
    with (output_dir / "adjudication_template.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ADJUDICATION_FIELDS)
        writer.writeheader()
        for case in cases:
            writer.writerow({"case_id": case["case_id"]})
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("experiments/conference/e4_hardcases/selected_cases.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("experiments/conference/e4_hardcases/review_24"))
    args = parser.parse_args()
    cases = prepare(args.input, args.output_dir)
    print(f"Prepared {len(cases)} blank-label review cases in {args.output_dir}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
