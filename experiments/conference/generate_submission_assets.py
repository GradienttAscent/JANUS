"""Generate report tables and dependency-free SVG figures from verified artifacts."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CONFERENCE = ROOT / "experiments" / "conference"
FIGURES = CONFERENCE / "REPORT_FIGURES"


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _resolved(row: dict[str, str]) -> int:
    return int(row["lineage_static_compatible"]) + int(row["lineage_static_incompatible"])


def _svg_bars(path: Path, title: str, labels: list[str], values: list[float], suffix: str = "%") -> None:
    width, height, left, bottom = 760, 80 + len(labels) * 42, 220, 35
    maximum = max(values) or 1
    bars = []
    for index, (label, value) in enumerate(zip(labels, values)):
        y = 50 + index * 42
        bar_width = 480 * value / maximum
        bars.append(f'<text x="12" y="{y + 18}" font-size="14">{label}</text><rect x="{left}" y="{y}" width="{bar_width:.1f}" height="24" fill="#2457a5"/><text x="{left + bar_width + 8:.1f}" y="{y + 18}" font-size="13">{value:.2f}{suffix}</text>')
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"><rect width="100%" height="100%" fill="white"/><text x="12" y="25" font-size="18" font-weight="bold">{title}</text>{"".join(bars)}</svg>\n',
        encoding="utf-8",
    )


def main() -> int:
    e3 = _csv(CONFERENCE / "e3_baselines" / "leakage_free_rerun_comparison.csv")
    e5 = _csv(CONFERENCE / "e5_ablations" / "ablation_results.csv")
    repos = _csv(CONFERENCE / "e5_ablations" / "per_repo_metrics.csv")
    benchmark = json.loads((ROOT / "benchmark" / "structural" / "real_cases.json").read_text(encoding="utf-8"))["cases"]
    distribution = Counter(case["structural_event_type"] for case in benchmark)
    janus = next(row for row in e5 if row["configuration"] == "Full LINEAGE -> STATIC")
    FIGURES.mkdir(exist_ok=True)
    _svg_bars(FIGURES / "coverage_comparison.svg", "Decision Coverage on 1,325 Frozen Cases", [row["method"] for row in e3] + ["JANUS LINEAGE->STATIC"], [100 * float(row["decision_coverage"]) for row in e3] + [100 * float(janus["lineage_static_resolution_coverage"])])
    _svg_bars(FIGURES / "benchmark_distribution.svg", "Frozen Benchmark Event Distribution", list(sorted(distribution)), [100 * distribution[key] / len(benchmark) for key in sorted(distribution)])
    _svg_bars(FIGURES / "per_repository_coverage.svg", "JANUS Frozen-Record Coverage by Repository", [row["repository"] for row in repos], [100 * int(row["Full_LINEAGE_to_STATIC_lineage_resolved"]) / int(row["baseline_case_count"]) for row in repos])
    _svg_bars(FIGURES / "post_mining_sensitivity.svg", "Post-Mining Sensitivity Coverage", [row["configuration"] for row in e5], [100 * float(row["lineage_static_resolution_coverage"]) for row in e5])
    reference_path = CONFERENCE / "e4_hardcases" / "automated_reference_labels.csv"
    comparison_path = CONFERENCE / "e4_hardcases" / "automated_comparison.csv"
    automated_section = ""
    if reference_path.exists() and comparison_path.exists():
        references, comparisons = _csv(reference_path), _csv(comparison_path)
        verified = [row for row in references if row["verified"] == "true"]
        joined = [row for row in comparisons if row["join_status"] == "JOINED"]
        methods = ["B0", "B1", "B2", "B3", "JANUS"]
        auto_rows = "\n".join(f"| {method} | {sum(row['system'] == method and row['prediction_compatibility'] in {'compatible', 'incompatible'} for row in joined)} / {len(verified)} | {sum(row['system'] == method and row['prediction_compatibility'] not in {'compatible', 'incompatible'} for row in joined)} | {sum(row['system'] == method and row['join_status'] not in {'JOINED', 'REFERENCE_UNVERIFIED'} for row in comparisons)} | {sum(row['system'] == method and row['agreement'] == 'AGREE' for row in joined)} / {len(verified)} |" for method in methods)
        _svg_bars(FIGURES / "automated_reference_agreement.svg", "Automated-Reference Agreement on Verified Cases", methods, [100 * sum(row["system"] == method and row["agreement"] == "AGREE" for row in joined) / len(verified) for method in methods])
        automated_section = f"\n\n## Automated Source-Verified Reference Subset\n\nTwo raw-Git/AST passes analyzed 24 blinded cases; {len(verified)} unique function candidates had matching pass outcomes and static binding results. This is automated-reference agreement, **not human-validated accuracy or independent ground truth**.\n\n| System | Decision coverage on verified subset | Abstentions | Join errors | Agreement with automated reference |\n|---|---:|---:|---:|---:|\n{auto_rows}\n\nJANUS predictions are exported directly from the frozen LINEAGE->STATIC composition pipeline. The three JANUS disagreements are abstentions; they are reported, not inferred or excluded.\n"
    e3_rows = "\n".join(f"| {row['method']} | {row['compatible_count']} | {row['incompatible_count']} | {row['abstained_count']} | {row['unsupported_count']} | {100 * float(row['decision_coverage']):.2f}% |" for row in e3)
    repo_rows = "\n".join(f"| {row['repository']} | {row['baseline_case_count']} | {row['Full_LINEAGE_to_STATIC_lineage_resolved']} | {100 * int(row['Full_LINEAGE_to_STATIC_lineage_resolved']) / int(row['baseline_case_count']):.2f}% |" for row in repos)
    sensitivity_rows = "\n".join(f"| {row['configuration']} | {_resolved(row)} | {100 * float(row['lineage_static_resolution_coverage']):.2f}% |" for row in e5)
    (CONFERENCE / "REPORT_TABLES.md").write_text(
        "# JANUS Submission Tables\n\n"
        "## Inputs and Scope\n\n"
        "E3 values: `e3_baselines/leakage_free_rerun_comparison.csv`, generated with independent Git clones after fallback removal. JANUS and repository values: `e5_ablations/{janus_lineage_static_predictions.csv,ablation_results.csv,per_repo_metrics.csv}`. Benchmark distribution: `benchmark/structural/real_cases.json`.\n\n"
        "**Decision coverage** = compatible plus incompatible static decisions divided by all 1,325 frozen cases. It is not accuracy or independent correctness.\n\n"
        "## Benchmark Distribution\n\n| Event type | Cases | Share |\n|---|---:|---:|\n" + "\n".join(f"| {key} | {distribution[key]} | {100 * distribution[key] / len(benchmark):.2f}% |" for key in sorted(distribution)) +
        "\n\n## Leakage-Free E3 Decision Coverage\n\n| Method | Compatible | Incompatible | Abstained | Unsupported | Coverage |\n|---|---:|---:|---:|---:|---:|\n" + e3_rows +
        f"\n| JANUS LINEAGE->STATIC | {janus['lineage_static_compatible']} | {janus['lineage_static_incompatible']} | {janus['lineage_static_abstained']} | {janus['lineage_static_unsupported']} | {100 * float(janus['lineage_static_resolution_coverage']):.2f}% |\n" +
        "\nB2 and B3 have identical identity and compatibility outcomes on this frozen benchmark; only strategy evidence JSON differs. This does not establish general equivalence.\n\n"
        "## Per-Repository JANUS Coverage\n\n| Repository | Cases | Resolved | Coverage |\n|---|---:|---:|---:|\n" + repo_rows +
        "\n\n## Supported Post-Mining Sensitivity Analysis\n\n| Configuration | Resolved | Coverage |\n|---|---:|---:|\n" + sensitivity_rows +
        "\n\n**Limitations:** E5 gates pre-mined event categories and does not remine source repositories, so it is not a source-level ablation. Non-MOVE events are rare (ALIAS 2, RE_EXPORT 1, WRAPPER 34). No table reports human-validated correctness because independent adjudicated labels are unavailable.\n" + automated_section,
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
