"""Evaluate provenance-backed lineage followed by existing static binding."""

from __future__ import annotations

import json
from pathlib import Path

from janus.structural.composition import analyze_composition

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmark" / "structural" / "real_cases.json"
RESULT = ROOT / "results" / "structural" / "lineage_static_composition.json"
REPORT = ROOT / "results" / "structural" / "lineage_static_report.md"


def render_report(analysis: dict) -> str:
    overall = analysis["overall"]
    lines = [
        "# Lineage Then Static Composition",
        "",
        analysis["claim_boundary"],
        "",
        "## Coverage",
        "",
        "| metric | value |",
        "| --- | ---: |",
    ]
    for key in (
        "N", "direct_static_resolved", "direct_static_abstained", "lineage_mappings",
        "mapped_target_definitions_recovered", "lineage_static_resolved",
        "mapped_static_resolved_on_direct_abstentions",
        "lineage_static_compatible", "lineage_static_incompatible", "lineage_static_abstained",
        "lineage_static_unsupported", "direct_resolution_coverage",
        "lineage_static_resolution_coverage", "absolute_coverage_increase",
    ):
        lines.append(f"| {key} | {overall[key]} |")
    lines.extend(["", "## Representatives", ""])
    if not analysis["representative_cases"]:
        lines.append("No direct-static abstention became a static decision after lineage.")
    for record in analysis["representative_cases"]:
        lines.extend([
            f"### {record['repository']} {record['old_path']}#{record['old_symbol']}",
            f"- Commits: `{record['historical_sha']}` -> `{record['target_sha']}`",
            f"- Historical usage: `{record['historical_usage'].get('snippet', '')}`",
            f"- Lineage: `{record['git_provenance']['evidence_source']}` / `{record['git_provenance']['provenance']}`",
            f"- Mapped target: `{record['target_path']}#{record['target_symbol']}` `{record.get('mapped_target_signature', '')}`",
            f"- STATIC after lineage: `{record['static_after_lineage']}`: {record['static_reason']}",
            "",
        ])
    return "\n".join(lines) + "\n"


def main() -> int:
    benchmark = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    analysis = analyze_composition(benchmark["cases"])
    RESULT.write_text(json.dumps(analysis, indent=2) + "\n", encoding="utf-8")
    REPORT.write_text(render_report(analysis), encoding="utf-8")
    print(json.dumps(analysis["overall"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
