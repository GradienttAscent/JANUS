"""Compare verified automated references with exported baseline predictions only."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from experiments.conference.e5_ablations.export_janus_predictions import source_case_id


def _e3_id(case: dict) -> str:
    usage = case["historical_usage"]
    identity = "|".join(str(case.get(key, "")) for key in (
        "repository", "historical_sha", "target_sha", "old_path", "old_symbol",
        "target_path", "target_symbol", "structural_event_type",
    )) + f"|{usage.get('path', '')}|{usage.get('line', '')}"
    return "rv-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def compare(reference_path: Path, selection_path: Path, baseline_path: Path, janus_path: Path, output: Path) -> list[dict[str, str]]:
    references = _read(reference_path)
    selected = json.loads(selection_path.read_text(encoding="utf-8"))["cases"]
    selected_by_e3_id = {_e3_id(case): case["case_id"] for case in selected}
    if len(selected_by_e3_id) != len(selected):
        raise ValueError("duplicate E3 join identity in frozen E4 selection")
    baselines = _read(baseline_path)
    by_method: dict[str, dict[str, dict[str, str]]] = {}
    for row in baselines:
        method_rows = by_method.setdefault(row["method"], {})
        if row["case_id"] in method_rows:
            raise ValueError(f"duplicate prediction join ID for {row['method']}: {row['case_id']}")
        method_rows[row["case_id"]] = row
    janus_rows = _read(janus_path)
    janus_by_id: dict[str, dict[str, str]] = {}
    for row in janus_rows:
        key = row.get("source_case_id", "")
        if not key or key in janus_by_id:
            raise ValueError(f"missing or duplicate JANUS source identity: {key}")
        janus_by_id[key] = row
    selected_by_opaque = {case["case_id"]: case for case in selected}
    rows = []
    compatibility = {"compatible": "COMPATIBLE", "incompatible": "INCOMPATIBLE"}
    for reference in references:
        verified = reference["verified"] == "true"
        for method in ("B0", "B1", "B2", "B3"):
            raw_id = next((raw for raw, opaque in selected_by_e3_id.items() if opaque == reference["case_id"]), None)
            prediction = by_method.get(method, {}).get(raw_id or "")
            if not prediction:
                join, identity, comp, agreement = "MISSING_PREDICTION", "", "", "NOT_EVALUABLE"
            elif not verified:
                join, identity, comp, agreement = "REFERENCE_UNVERIFIED", prediction["identity_status"], prediction["compatibility_status"], "NOT_EVALUABLE"
            else:
                identity, comp = prediction["identity_status"], prediction["compatibility_status"]
                agreement = "AGREE" if identity == "mapped" and compatibility.get(comp) == reference["compatibility_label"] else "DISAGREE"
                join = "JOINED"
            rows.append({"case_id": reference["case_id"], "system": method, "join_status": join, "reference_verified": reference["verified"], "reference_compatibility": reference["compatibility_label"], "prediction_identity": identity, "prediction_compatibility": comp, "agreement": agreement})
        selection_case = selected_by_opaque.get(reference["case_id"])
        source_case = {**selection_case, "historical_usages": [selection_case["historical_usage"]]} if selection_case else None
        janus = janus_by_id.get(source_case_id(source_case)) if source_case else None
        expected = {
            "repository": reference["repository"], "historical_sha": reference["historical_sha"],
            "target_sha": reference["target_sha"], "historical_path": reference["historical_path"],
            "historical_symbol": reference["historical_symbol"],
            "usage_path": str(selection_case["historical_usage"].get("path", "")) if selection_case else "",
            "usage_line": str(selection_case["historical_usage"].get("line", "")) if selection_case else "",
        }
        if not janus:
            join, identity, comp, agreement = "MISSING_PREDICTION", "", "", "NOT_EVALUABLE"
        elif any(janus.get(key) != value for key, value in expected.items()):
            join, identity, comp, agreement = "IDENTITY_MISMATCH", "", "", "NOT_EVALUABLE"
        elif not verified:
            join, identity, comp, agreement = "REFERENCE_UNVERIFIED", janus["identity_status"], janus["compatibility_status"], "NOT_EVALUABLE"
        else:
            join, identity, comp = "JOINED", janus["identity_status"], janus["compatibility_status"]
            agreement = "AGREE" if identity == "mapped" and compatibility.get(comp) == reference["compatibility_label"] else "DISAGREE"
        rows.append({"case_id": reference["case_id"], "system": "JANUS", "join_status": join, "reference_verified": reference["verified"], "reference_compatibility": reference["compatibility_label"], "prediction_identity": identity, "prediction_compatibility": comp, "agreement": agreement})
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=Path("experiments/conference/e4_hardcases/automated_reference_labels.csv"))
    parser.add_argument("--selection", type=Path, default=Path("experiments/conference/e4_hardcases/selected_cases.json"))
    parser.add_argument("--baselines", type=Path, required=True, help="Leakage-free E3 prediction export")
    parser.add_argument("--janus", type=Path, default=Path("experiments/conference/e5_ablations/janus_lineage_static_predictions.csv"))
    parser.add_argument("--output", type=Path, default=Path("experiments/conference/e4_hardcases/automated_comparison.csv"))
    args = parser.parse_args()
    rows = compare(args.reference, args.selection, args.baselines, args.janus, args.output)
    print(f"Wrote {len(rows)} comparison rows; " + ", ".join(f"{key}={value}" for key, value in sorted(Counter(row['join_status'] for row in rows).items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
