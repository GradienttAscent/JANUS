"""Minimal end-to-end V1 Compatibility-Aware Code-RAG gate demo."""

from __future__ import annotations

import json
from pathlib import Path

from janus.retrieval.chunker import CodeChunk, usage_chunk
from janus.retrieval.gate import retrieve_and_gate


ROOT = Path(__file__).resolve().parents[2]
CONTROLLED_PATH = ROOT / "benchmark" / "controlled" / "core_cases.json"
REAL_PATH = ROOT / "benchmark" / "curated_real" / "timeout_rename_cases.json"
RESULTS_PATH = ROOT / "results" / "core" / "retrieval_pilot.json"


def _case_chunk(case: dict[str, object]) -> CodeChunk:
    return usage_chunk(
        chunk_id=str(case["case_id"]),
        historical_source=str(case["historical_signature"]),
        historical_usage=str(case["historical_snippet"]),
        source_commit=str(case["historical_commit"]),
        metadata={"provenance": str(case["repository"]), "kind": "historical"},
    )


def _current_chunk(case: dict[str, object], usage: str) -> CodeChunk:
    return usage_chunk(
        chunk_id=f"current-{case['case_id']}",
        historical_source=str(case["target_signature"]),
        historical_usage=usage,
        source_commit=str(case["target_commit"]),
        is_historical=False,
        metadata={"provenance": str(case["repository"]), "kind": "current-alternative"},
    )


def _entry(result, chunk: CodeChunk) -> dict[str, object]:
    verdict = result.compatibility_result
    return {
        "chunk_id": result.case_id,
        "rank": result.rank,
        "relevance_score": result.relevance_score,
        "snippet": chunk.historical_usage,
        "compatible": verdict.compatible if verdict else None,
        "reason": verdict.reasons[0] if verdict else None,
        "is_historical": chunk.is_historical,
        "provenance": chunk.metadata["provenance"],
    }


def run() -> dict[str, object]:
    """Run five retrieval scenarios without altering benchmark labels."""
    controlled = {case["case_id"]: case for case in json.loads(CONTROLLED_PATH.read_text())}
    real = {case["case_id"]: case for case in json.loads(REAL_PATH.read_text())}
    scenarios = [
        (
            "controlled-removed-keyword",
            "foo timeout",
            controlled["controlled-001-removed-keyword"],
            [controlled["controlled-001-removed-keyword"], controlled["controlled-007-removed-optional-unused"]],
            "foo(x)",
        ),
        (
            "controlled-renamed-keyword",
            "foo mode",
            controlled["controlled-017-renamed-optional-keyword"],
            [controlled["controlled-017-renamed-optional-keyword"], controlled["controlled-018-renamed-positional-valid"]],
            "foo(x, strategy='safe')",
        ),
        (
            "urllib3-timeout-rename",
            "Timeout request",
            real["urllib3-e141-001-request-negative"],
            [real["urllib3-e141-001-request-negative"], real["urllib3-e141-006-connect-only"]],
            "Timeout(read=0.001)",
        ),
        (
            "urllib3-timeout-rename-with-connect",
            "Timeout request connect",
            real["urllib3-e141-002-request-with-connect"],
            [real["urllib3-e141-002-request-with-connect"], real["urllib3-e141-006-connect-only"]],
            "Timeout(read=0.001, connect=0.001)",
        ),
        (
            "urllib3-timeout-rename-string",
            "Timeout request foo",
            real["urllib3-e141-003-request-string"],
            [real["urllib3-e141-003-request-string"], real["urllib3-e141-006-connect-only"]],
            "Timeout(read='foo')",
        ),
    ]
    report_scenarios = []
    raw_incompatible = 0
    filtered_incompatible = 0
    historical_compatible = 0
    retained_historical_compatible = 0
    for name, query, target_case, historical_cases, current_usage in scenarios:
        chunks = [*(_case_chunk(case) for case in historical_cases), _current_chunk(target_case, current_usage)]
        gate = retrieve_and_gate(query, chunks, str(target_case["target_signature"]), str(target_case["symbol"]), k=3)
        chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        raw_entries = [_entry(result, chunk_by_id[result.case_id]) for result in gate.raw_ranking]
        janus_entries = [_entry(result, chunk_by_id[result.case_id]) for result in gate.janus_filtered_ranking]
        static_ids = [result.case_id for result in gate.static_only_ranking]
        janus_ids = [result.case_id for result in gate.janus_filtered_ranking]
        raw_incompatible += sum(not entry["compatible"] for entry in raw_entries)
        filtered_incompatible += sum(not entry["compatible"] for entry in janus_entries)
        historical_compatible_entries = [
            entry for entry in raw_entries if entry["is_historical"] and entry["compatible"]
        ]
        historical_compatible += len(historical_compatible_entries)
        retained_historical_compatible += sum(
            entry["chunk_id"] in janus_ids for entry in historical_compatible_entries
        )
        report_scenarios.append(
            {
                "name": name,
                "query": query,
                "target_case_id": target_case["case_id"],
                "raw_ranking": raw_entries,
                "janus_filtered_ranking": janus_entries,
                "change_only_filtered_ids": [result.case_id for result in gate.change_only_ranking],
                "static_only_equals_janus": static_ids == janus_ids,
            }
        )
    report = {
        "scenario_count": len(report_scenarios),
        "scenarios": report_scenarios,
        "metrics": {
            "retrieved_at_k": len(scenarios) * 3,
            "incompatible_retrieval_count_before_janus": raw_incompatible,
            "incompatible_retrieval_count_after_janus": filtered_incompatible,
            "incompatible_at_k_before_janus": raw_incompatible / (len(scenarios) * 3),
            "incompatible_at_k_after_janus": filtered_incompatible / (len(scenarios) * 3),
            "compatible_historical_retention_rate": retained_historical_compatible / historical_compatible,
            "harmful_retrieval_removal_rate": (raw_incompatible - filtered_incompatible) / raw_incompatible,
            "incompatible_retrievals": [
                entry
                for scenario in report_scenarios
                for entry in scenario["raw_ranking"]
                if not entry["compatible"]
            ],
        },
        "static_only_equals_janus_on_atomic_compatibility": all(
            scenario["static_only_equals_janus"] for scenario in report_scenarios
        ),
    }
    RESULTS_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
