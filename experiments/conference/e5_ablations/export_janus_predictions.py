"""Export per-case decisions from the frozen JANUS LINEAGE->STATIC pipeline."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from janus.structural.composition import RESOLVED, analyze_composition


def source_case_id(case: dict) -> str:
    """Stable frozen-case identity: source usage plus structural edge, never row order."""
    usage = (case.get("historical_usages") or [{}])[0]
    value = "|".join(str(case.get(key, "")) for key in (
        "repository", "historical_sha", "target_sha", "old_path", "old_symbol",
        "target_path", "target_symbol", "structural_event_type",
    )) + f"|{usage.get('path', '')}|{usage.get('line', '')}|{usage.get('callee', '')}"
    return "sv-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


def export(cases: list[dict]) -> list[dict[str, str]]:
    records = analyze_composition(cases)["records"]
    if len(records) != len(cases):
        raise ValueError("composition record count does not match frozen input")
    output = []
    for case, record in zip(cases, records):
        direct = record["static_direct"]
        final = direct if direct in RESOLVED else record["static_after_lineage"]
        output.append({
            "source_case_id": source_case_id(case),
            "repository": str(record["repository"]), "historical_sha": str(record["historical_sha"]),
            "target_sha": str(record["target_sha"]), "historical_path": str(record["old_path"]),
            "historical_symbol": str(record["old_symbol"]), "usage_path": str(record["historical_usage"].get("path", "")),
            "usage_line": str(record["historical_usage"].get("line", "")), "usage_callee": str(record["historical_usage"].get("callee", "")),
            "recovered_target_path": str(record["target_path"]), "recovered_target_symbol": str(record["target_symbol"]),
            "identity_status": "mapped" if record["lineage_mapping"] == "success" else "unresolved",
            "compatibility_status": final, "decision_stage": "direct_static" if direct in RESOLVED else "lineage_static",
            "target_definition": str(record["target_definition"]),
            "evidence_source": str(record["git_provenance"].get("evidence_source", "")),
            "provenance": str(record["git_provenance"].get("provenance", "")),
            "reasoning": str(record["static_reason"]),
        })
    ids = [row["source_case_id"] for row in output]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate stable source identities in export")
    return output


def write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Path("benchmark/structural/real_cases.json"))
    parser.add_argument("--output", type=Path, default=Path("experiments/conference/e5_ablations/janus_lineage_static_predictions.csv"))
    args = parser.parse_args()
    data = json.loads(args.cases.read_text(encoding="utf-8"))
    cases = data["cases"] if isinstance(data, dict) else data
    rows = export(cases)
    resolved = sum(row["compatibility_status"] in RESOLVED for row in rows)
    if len(rows) != 1325 or resolved != 1260:
        raise SystemExit(f"frozen pipeline invariant failed: rows={len(rows)}, resolved={resolved}")
    write(args.output, rows)
    print(f"Wrote {len(rows)} JANUS predictions; resolved={resolved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
