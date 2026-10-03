"""Reproducible CLI that mines real Python API evolutions from git history.

Usage::

    python -m experiments.mining.mine_github

The command clones the pinned repositories listed in
:data:`janus.evolution.git_miner.DEFAULT_REPOSITORIES` into ``.janus_mine/``,
mines API evolution events and their historical call sites, writes
schema-valid records to ``benchmark/mined/`` and a full report to
``results/mining/mining_report.json``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from janus.evolution.git_miner import (
    DEFAULT_REPOSITORIES,
    REPOSITORY_REVISIONS,
    mine,
    write_outputs,
)

ROOT = Path(__file__).resolve().parents[2]


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache",
        default=str(ROOT / ".janus_mine"),
        help="Directory that holds the mined git clones.",
    )
    parser.add_argument(
        "--repositories",
        default="",
        help="Comma-separated subset of repository labels to mine.",
    )
    parser.add_argument(
        "--max-commits",
        type=int,
        default=0,
        help="Limit examined commits per repository (0 means the full history).",
    )
    parser.add_argument(
        "--max-usages-per-event",
        type=int,
        default=8,
        help="Maximum historical call sites mined per evolution event.",
    )
    parser.add_argument(
        "--max-usage-files",
        type=int,
        default=600,
        help="Maximum Python files inspected per event when locating call sites.",
    )
    parser.add_argument(
        "--benchmark-dir",
        default=str(ROOT / "benchmark" / "mined"),
        help="Output directory for mined benchmark records.",
    )
    parser.add_argument(
        "--results-dir",
        default=str(ROOT / "results" / "mining"),
        help="Output directory for the mining report.",
    )
    return parser.parse_args(argv)


def print_summary(report: dict) -> None:
    """Print the counts and findings required by the V2 assignment."""
    usage = report["usage_level"]
    event = report["event_level"]
    lines = [
        "JANUS V2 real git mining",
        f"repositories scanned        : {report['repositories_scanned']}",
        f"repositories with records   : {report['repositories_mined']}",
        f"commits examined            : {report['commits_examined']}",
        f"candidate events            : {report['candidate_events']}",
        f"usable events               : {report['usable_events']}",
        f"independent events          : {report['independent_events']}",
        f"historical usages           : {report['historical_usages']}",
        (
            "usage-level compatible      : "
            f"{usage['compatible']} / incompatible: {usage['incompatible']} "
            f"(compatible fraction {usage['compatible_fraction']:.4f})"
        ),
        (
            "event-level compatible      : "
            f"{event['compatible']} / incompatible: {event['incompatible']} "
            f"(mixed-outcome events {event['mixed_outcome_events']})"
        ),
        "",
        "distribution by evolution type:",
    ]
    for name, bucket in report["by_evolution_type"].items():
        lines.append(
            f"  {name:<20} events={bucket['events']:<4} usages={bucket['usages']:<5} "
            f"compatible_usages={bucket['compatible_usages']:<5} "
            f"incompatible_usages={bucket['incompatible_usages']:<5} "
            f"repos={len(bucket.get('repositories', []))}"
        )
    lines.append("distribution by repository:")
    for name, bucket in report["by_repository"].items():
        lines.append(
            f"  {name:<20} events={bucket['events']:<4} usages={bucket['usages']:<5} "
            f"compatible_usages={bucket['compatible_usages']:<5} "
            f"incompatible_usages={bucket['incompatible_usages']:<5} "
            f"types={','.join(bucket.get('evolution_types', []))}"
        )
    lines.append("")
    lines.append("changed-but-compatible usage examples:")
    for example in report["examples_changed_but_compatible"]:
        lines.append(
            f"  {example['case_id']} {example['evolution_type']} "
            f"{example['call_site']} {example['commit_pair']} :: "
            f"{example['historical_snippet']}"
        )
    lines.append("changed-and-incompatible usage examples:")
    for example in report["examples_changed_and_incompatible"]:
        lines.append(
            f"  {example['case_id']} {example['evolution_type']} "
            f"{example['call_site']} {example['commit_pair']} :: "
            f"{example['historical_snippet']}"
        )
    lines.append("failure / exclusion reasons:")
    for name, count in report["exclusion_reasons"].items():
        lines.append(f"  {name:<44} {count}")
    lines.append("")
    lines.append(
        "verified CHANGE-ONLY disagreements: "
        f"false drops {report['change_only_vs_janus_core']['change_only_false_drops']}, "
        f"false keeps {report['change_only_vs_janus_core']['change_only_false_keeps']}"
    )
    lines.append(
        f"schema: {report['schema']} validated "
        f"{report['records_validated_against_schema']} records, "
        f"{report['records_failing_schema']} failures"
    )
    sys.stdout.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    """Run the mining pipeline and write records plus the report."""
    arguments = parse_arguments(argv)
    repositories = DEFAULT_REPOSITORIES
    revisions = REPOSITORY_REVISIONS
    if arguments.repositories:
        labels = [label.strip() for label in arguments.repositories.split(",") if label.strip()]
        unknown = [label for label in labels if label not in DEFAULT_REPOSITORIES]
        if unknown:
            raise SystemExit(f"Unknown repositories: {', '.join(unknown)}")
        repositories = {label: DEFAULT_REPOSITORIES[label] for label in labels}
        revisions = {label: REPOSITORY_REVISIONS[label] for label in labels}

    records, report = mine(
        repositories=repositories,
        revisions=revisions,
        cache=arguments.cache,
        max_commits=arguments.max_commits,
        max_usage_files=arguments.max_usage_files,
        max_usages_per_event=arguments.max_usages_per_event,
    )
    write_outputs(
        records,
        report,
        benchmark_dir=arguments.benchmark_dir,
        results_dir=arguments.results_dir,
    )
    print_summary(report)
    print("written records:")
    for label in records:
        print(f"  benchmark/mined/{label}_cases.json")
    print("  results/mining/mining_report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())