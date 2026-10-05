"""Reproducible experiment script for V3 repository-scale retrieval evaluation.

Evaluates BM25 and Dense retrievers on 2,269 repository-history chunks across
100 independently human-audited unique-event queries, comparing RAW, RECENCY,
CHANGE-ONLY, and STATIC-ONLY filtering.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

# Ensure project root is importable
ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from janus.retrieval.corpus import RepositoryCorpus
from janus.retrieval.evaluate import (
    EvaluationQuery,
    QueryRetrievalResult,
    analyze_errors,
    build_evaluation_queries,
    compute_metrics_by_evolution_type,
    compute_metrics_by_repository,
    compute_retrieval_metrics,
    run_repository_retrieval,
)


RESULTS_DIR = ROOT_DIR / "results" / "retrieval"


def serialize_query_result(qr: QueryRetrievalResult) -> dict[str, Any]:
    """Serialize a QueryRetrievalResult into JSON-serializable dict."""
    return {
        "query_id": qr.query.query_id,
        "audit_id": qr.query.audit_id,
        "case_id": qr.query.case_id,
        "repo": qr.query.repo,
        "file_path": qr.query.file_path,
        "symbol": qr.query.symbol,
        "query_text": qr.query.query_text,
        "human_label": qr.query.human_label,
        "evolution_type": qr.query.evolution_type,
        "retriever": qr.retriever,
        "k": qr.k,
        "candidate_pool_size": qr.candidate_pool_size,
        "status": qr.status,
        "target_retrieved": qr.target_retrieved,
        "target_rank": qr.target_rank,
        "reciprocal_rank": qr.reciprocal_rank,
        "retrieved_slots": [
            {
                "chunk_id": s.chunk_id,
                "rank": s.rank,
                "relevance_score": s.relevance_score,
                "repo": s.repo,
                "file_path": s.file_path,
                "symbol": s.symbol,
                "source_commit": s.source_commit,
                "provenance": s.provenance,
                "is_target_case": s.is_target_case,
                "is_human_audited": s.is_human_audited,
                "ground_truth_compatible": s.ground_truth_compatible,
                "label_source": s.label_source,
                "compatibility_mode": s.compatibility_mode,
                "compatibility_status": s.compatibility_status,
                "compatibility_reason": s.compatibility_reason,
                "filter_verdicts": s.filter_verdicts,
                "filter_reasons": s.filter_reasons,
                "historical_source": s.historical_source,
                "historical_usage": s.historical_usage,
            }
            for s in qr.retrieved_slots
        ],
    }


def input_manifest() -> dict[str, str]:
    """Hash every frozen input so generated artifacts identify their provenance."""
    input_paths = sorted((ROOT_DIR / "benchmark" / "mined").glob("*_cases.json"))
    input_paths.extend([
        ROOT_DIR / "results" / "mining" / "human_audit_results.json",
        ROOT_DIR / "results" / "mining" / "v3_handoff.json",
    ])
    return {
        str(path.relative_to(ROOT_DIR)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in input_paths
    }


def run_experiment(
    k_values: list[int] | None = None,
    retrievers: list[str] | None = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute complete retrieval evaluation and serialize results."""
    if k_values is None:
        k_values = [1, 3, 5, 10]
    if retrievers is None:
        retrievers = ["bm25", "dense"]
    output_dir = Path(out_dir) if out_dir else RESULTS_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("JANUS V3: REPOSITORY-SCALE RETRIEVAL EXPERIMENT")
    print("=" * 70)

    # 1. Load Corpus
    print("[1/4] Loading mined repository corpora...")
    corpus = RepositoryCorpus.load_from_mined()
    summary = corpus.summary()
    print(f"      Total chunks: {summary['total_chunks']}")
    print(f"      Repositories: {summary['repositories']}")
    print(f"      Decidable candidates: {summary['decidable_chunks']}")
    print(f"      Unsupported variadic: {summary['unsupported_variadic_chunks']}")
    print(f"      Human-audited chunks: {summary['human_audited_chunks']}")

    # 2. Build Primary Evaluation Queries
    print("[2/4] Building frozen 100 human-audited evaluation queries...")
    queries = build_evaluation_queries(corpus=corpus)
    compat_q = sum(1 for q in queries if q.human_label == "compatible")
    incompat_q = sum(1 for q in queries if q.human_label == "incompatible")
    print(f"      Queries built: {len(queries)} ({compat_q} compatible, {incompat_q} incompatible)")

    # 3. Run Retrieval and Multi-Baseline Filtering
    print("[3/4] Running retrieval and multi-baseline filtering...")
    all_runs_results: dict[str, dict[int, list[QueryRetrievalResult]]] = {}
    metrics_by_retriever_and_k: dict[str, dict[str, Any]] = {}
    error_analysis_data: dict[str, Any] = {}

    for rtr in retrievers:
        all_runs_results[rtr] = {}
        metrics_by_retriever_and_k[rtr] = {"by_k": {}}
        for k in k_values:
            print(f"      -> Running retriever={rtr}, k={k}...")
            qr_list = run_repository_retrieval(corpus, queries, retriever_type=rtr, k=k)
            all_runs_results[rtr][k] = qr_list
            metrics = compute_retrieval_metrics(qr_list)
            metrics_by_retriever_and_k[rtr]["by_k"][str(k)] = metrics

            if k == 5:
                # Primary reference k for detailed breakdowns
                metrics_by_retriever_and_k[rtr]["primary_k5"] = metrics
                metrics_by_retriever_and_k[rtr]["by_repository_k5"] = compute_metrics_by_repository(qr_list)
                metrics_by_retriever_and_k[rtr]["by_evolution_type_k5"] = compute_metrics_by_evolution_type(qr_list)

            if k == 10:
                metrics_by_retriever_and_k[rtr]["by_repository_k10"] = compute_metrics_by_repository(qr_list)
                metrics_by_retriever_and_k[rtr]["by_evolution_type_k10"] = compute_metrics_by_evolution_type(qr_list)

        error_analysis_data[rtr] = {
            f"k{k}": analyze_errors(all_runs_results[rtr][k]) for k in k_values
        }

    # 4. Serialize Output Artifacts
    print("[4/4] Serializing experiment artifacts to results/retrieval/...")

    # A. retrieval_results.json (detailed query-level records for primary BM25 runs)
    serialized_results: dict[str, Any] = {
        "artifact_version": 2,
        "status": "v3_repository_retrieval_complete",
        "compatibility_mode": "v1_static_signature",
        "input_manifest_sha256": input_manifest(),
        "corpus_summary": summary,
        "query_count": len(queries),
        "queries": [asdict(q) for q in queries],
        "bm25_runs": {str(k): [serialize_query_result(qr) for qr in all_runs_results["bm25"][k]] for k in k_values} if "bm25" in retrievers else {},
    }
    if "dense" in retrievers:
        serialized_results["dense_runs"] = {
            str(k): [serialize_query_result(qr) for qr in all_runs_results["dense"][k]]
            for k in k_values
        }

    results_file = output_dir / "retrieval_results.json"
    results_file.write_text(json.dumps(serialized_results, indent=2), encoding="utf-8")
    print(f"      Saved: {results_file} ({results_file.stat().st_size / 1024:.1f} KB)")

    # B. metrics.json (all baseline comparisons, MRR, retention, removal, ablations)
    metrics_payload = {
        "artifact_version": 2,
        "status": "v3_metrics_computed",
        "compatibility_mode": "v1_static_signature",
        "input_manifest_sha256": input_manifest(),
        "evaluation_protocol": {
            "evaluation_set": "100 frozen human-audited unique evolution events",
            "retrieval_pool": "2,269 mined historical usages across 9 repositories",
            "corpus_partitioning": "Exact (repository, file path, symbol) target API retrieval",
            "retrievers_evaluated": retrievers,
            "k_values": k_values,
            "filtering_baselines": [
                "RAW (relevance only)",
                "RECENCY (prefer latest, discard history)",
                "CHANGE_ONLY (discard if API evolved)",
                "STATIC_ONLY (V1 current-state static compatibility validator)",
            ],
        },
        "retrieval_metrics": metrics_by_retriever_and_k,
    }
    metrics_file = output_dir / "metrics.json"
    metrics_file.write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    print(f"      Saved: {metrics_file} ({metrics_file.stat().st_size / 1024:.1f} KB)")

    # C. error_analysis.json (retrieval misses + filtering false positives/negatives)
    error_payload = {
        "artifact_version": 2,
        "status": "v3_error_analysis_complete",
        "compatibility_mode": "v1_static_signature",
        "input_manifest_sha256": input_manifest(),
        "analysis_notes": {"scope": "Only target slots have independent human labels; analysis failures are reported separately from incompatible calls."},
        "error_analysis_by_retriever": error_analysis_data,
    }
    error_file = output_dir / "error_analysis.json"
    error_file.write_text(json.dumps(error_payload, indent=2), encoding="utf-8")
    print(f"      Saved: {error_file} ({error_file.stat().st_size / 1024:.1f} KB)")

    # Print summary table
    print("\n" + "=" * 70)
    print("PRIMARY BM25 RESULTS SUMMARY TABLE")
    print("=" * 70)
    print(f"{'k':<4} | {'Recall':<7} | {'MRR':<6} | {'Harmful removal':<16} | {'Useful retention':<16}")
    print("-" * 72)
    for k in k_values if "bm25" in retrievers else []:
        m = metrics_by_retriever_and_k["bm25"]["by_k"][str(k)]
        rec = m["retrieval_performance"]["recall_at_k"]
        mrr = m["retrieval_performance"]["mrr"]
        target = m["target_filtering"]
        harm_rem = target["static_only_harmful_removal_rate"]
        use_ret = target["static_only_useful_retention_rate"]
        print(f"{k:<4} | {rec:<7.3f} | {mrr:<6.3f} | {harm_rem!s:<16} | {use_ret!s:<16}")

    print("=" * 70)
    print("EXPERIMENT COMPLETE")
    print("=" * 70 + "\n")

    return metrics_payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Run JANUS V3 repository-scale retrieval evaluation.")
    parser.add_argument("--k-values", nargs="+", type=int, default=[1, 3, 5, 10], help="Values of k to evaluate.")
    parser.add_argument("--retrievers", nargs="+", default=["bm25", "dense"], help="Retrievers to evaluate.")
    parser.add_argument("--out-dir", type=str, default=str(RESULTS_DIR), help="Output directory.")
    args = parser.parse_args()

    run_experiment(
        k_values=args.k_values,
        retrievers=args.retrievers,
        out_dir=Path(args.out_dir),
    )


if __name__ == "__main__":
    main()
