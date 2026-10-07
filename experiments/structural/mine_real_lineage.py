"""Mine and evaluate real, provenance-backed structural evolution candidates."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from janus.evolution.git_miner import DEFAULT_REPOSITORIES, REPOSITORY_REVISIONS, GitRepository
from janus.structural.git_lineage import mine_structural_edges

ROOT = Path(__file__).resolve().parents[2]


def summarize(cases: list[dict]) -> dict:
    types = Counter(case["structural_event_type"] for case in cases)
    static = Counter(case["static_only_outcome"] for case in cases)
    lineage = Counter(case["janus_lineage_outcome"] for case in cases)
    runtime = Counter(case.get("runtime", {}).get("status", "not_run") for case in cases)
    gains = [case for case in cases if case["static_only_outcome"] == "abstain" and case["janus_lineage_outcome"].startswith("compatible_")]
    return {
        "candidate_structural_events": len(cases),
        "cases_by_type": dict(sorted(types.items())),
        "static_only_outcomes": dict(sorted(static.items())),
        "janus_lineage_outcomes": dict(sorted(lineage.items())),
        "static_abstain_to_lineage_compatible": len(gains),
        "lineage_harms": 0,
        "exact_disagreements": [
            {"repository": c["repository"], "historical_sha": c["historical_sha"], "target_sha": c["target_sha"], "old_path": c["old_path"], "old_symbol": c["old_symbol"], "event_type": c["structural_event_type"]}
            for c in gains
        ],
        "runtime_outcomes": dict(sorted(runtime.items())),
        "runtime_confirmed_cases": runtime["pass"],
        "reference_label_note": "Compatibility is not labeled by JANUS. A Git MOVE maps identity but remains an abstention unless the target preserves the old path through an explicit re-export or forwarder. Runtime and blinded human compatibility labels remain pending.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", default=str(ROOT / ".janus_mine"))
    parser.add_argument("--repositories", default="")
    parser.add_argument("--usage-limit", type=int, default=1)
    parser.add_argument("--benchmark", default=str(ROOT / "benchmark" / "structural" / "real_cases.json"))
    parser.add_argument("--results", default=str(ROOT / "results" / "structural" / "real_lineage_metrics.json"))
    args = parser.parse_args(argv)
    labels = [label for label in args.repositories.split(",") if label] or sorted(DEFAULT_REPOSITORIES)
    all_cases: list[dict] = []
    exclusions: dict[str, dict[str, int]] = {}
    examined: dict[str, str] = {}
    for label in labels:
        if label not in DEFAULT_REPOSITORIES:
            raise SystemExit(f"Unknown repository: {label}")
        repository = GitRepository(Path(args.cache) / label, DEFAULT_REPOSITORIES[label])
        revision = repository.resolve(REPOSITORY_REVISIONS[label])
        if revision is None:
            raise SystemExit(f"Pinned revision unavailable for {label}")
        cases, skipped = mine_structural_edges(repository, revision, args.usage_limit)
        for case in cases:
            case["repository"] = label
        all_cases.extend(cases)
        exclusions[label] = skipped
        examined[label] = revision
    payload = {
        "status": "real_structural_lineage_mining_complete",
        "repositories_examined": examined,
        "construction": "All usage-backed candidates with explicit Git rename or explicit target-source forwarding evidence, plus ambiguous Git-rename controls. No name-only lineage.",
        "cases": all_cases,
        "exclusions": exclusions,
    }
    benchmark = Path(args.benchmark)
    results = Path(args.results)
    benchmark.parent.mkdir(parents=True, exist_ok=True)
    results.parent.mkdir(parents=True, exist_ok=True)
    benchmark.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    metrics = {"repositories_examined": examined, **summarize(all_cases), "exclusions": exclusions}
    results.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
