"""Repository retrieval evaluated against one explicit target API contract."""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Sequence

from janus.retrieval.bm25 import rank_bm25
from janus.retrieval.chunker import CodeChunk
from janus.retrieval.corpus import RepositoryChunk, RepositoryCorpus
from janus.scoring.engine import assess_compatibility


class FilterMethod(str, Enum):
    """Supported V3 filtering methods."""

    RAW = "raw"
    RECENCY = "recency"
    CHANGE_ONLY = "change_only"
    STATIC_ONLY = "static_only"


class CompatibilityStatus(str, Enum):
    COMPATIBLE = "compatible"
    INCOMPATIBLE = "incompatible"
    ANALYSIS_ERROR = "analysis_error"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class EvaluationQuery:
    query_id: str
    audit_id: str
    case_id: str
    repo: str
    file_path: str
    symbol: str
    query_text: str
    historical_call: str
    historical_definition: str
    target_definition: str
    historical_commit: str
    target_commit: str
    evolution_type: str
    human_label: str
    human_reason: str
    janus_prediction: str


@dataclass(frozen=True)
class CompatibilityAssessment:
    status: CompatibilityStatus
    compatible: bool | None
    reason: str


@dataclass
class SlotResult:
    chunk_id: str
    rank: int
    relevance_score: float
    repo: str
    file_path: str
    symbol: str
    source_commit: str
    provenance: str
    is_target_case: bool
    is_human_audited: bool
    ground_truth_compatible: bool | None
    label_source: str
    compatibility_mode: str
    compatibility_status: str
    compatibility_reason: str
    filter_verdicts: dict[str, bool]
    filter_reasons: dict[str, str]
    historical_source: str
    historical_usage: str


@dataclass
class QueryRetrievalResult:
    query: EvaluationQuery
    retriever: str
    k: int
    candidate_pool_size: int
    status: str
    retrieved_slots: list[SlotResult]
    target_retrieved: bool
    target_rank: int | None
    reciprocal_rank: float


def extract_target_params(target_def: str) -> list[str]:
    """Extract deterministic, non-variadic parameter names from a target definition."""
    try:
        mod = ast.parse(target_def)
    except SyntaxError:
        return []
    fn_node = None
    for node in mod.body:
        if isinstance(node, ast.ClassDef):
            fn_node = next(
                (sub for sub in node.body if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name == "__init__"),
                None,
            )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_node = node
        if fn_node is not None:
            break
    if fn_node is None:
        return []
    return [
        arg.arg
        for group in (getattr(fn_node.args, "posonlyargs", []), fn_node.args.args, fn_node.args.kwonlyargs)
        for arg in group
        if arg.arg not in {"self", "cls"}
    ]


def extract_target_query_text(symbol: str, target_definition: str, max_params: int = 4) -> str:
    """Build a target-state-only query; historical usage is never an input."""
    return " ".join([symbol] + extract_target_params(target_definition)[:max_params]).strip()


extract_query_text = extract_target_query_text


def build_evaluation_queries(audit_path: Path | str | None = None, corpus: RepositoryCorpus | None = None) -> list[EvaluationQuery]:
    """Build frozen audit queries and require every target to identify one corpus API."""
    if corpus is None:
        corpus = RepositoryCorpus.load_from_mined(audit_path=audit_path)
    a_path = Path(audit_path) if audit_path else Path(__file__).resolve().parents[2] / "results" / "mining" / "human_audit_results.json"
    with open(a_path, encoding="utf-8") as fp:
        items = json.load(fp).get("frozen_evaluation_set", {}).get("items", [])

    queries: list[EvaluationQuery] = []
    seen_ids: set[str] = set()
    for item in items:
        case_id = item.get("upstream_provenance", {}).get("case_id")
        chunk = corpus.get_chunk(case_id) if case_id else None
        if chunk is None:
            raise ValueError(f"Frozen audit target is missing from corpus: {case_id}")
        if item.get("audit_id") in seen_ids:
            raise ValueError(f"Duplicate frozen audit_id: {item['audit_id']}")
        seen_ids.add(item["audit_id"])
        target_def = item.get("target_definition")
        if not isinstance(target_def, str) or not target_def.strip():
            raise ValueError(f"Frozen audit target has no target definition: {case_id}")
        queries.append(EvaluationQuery(
            query_id=f"query-{item['audit_id']}", audit_id=item["audit_id"], case_id=case_id,
            repo=chunk.repo, file_path=chunk.file_path, symbol=chunk.symbol,
            query_text=extract_target_query_text(chunk.symbol, target_def),
            historical_call=item["historical_call"], historical_definition=item["historical_definition"],
            target_definition=target_def, historical_commit=item["historical_commit"],
            target_commit=item["target_commit"], evolution_type=item["evolution_type"],
            human_label=item["human_label"], human_reason=item.get("human_reason", ""),
            janus_prediction=item.get("janus_prediction", ""),
        ))
    return queries


def assess_candidate(chunk: RepositoryChunk, query: EvaluationQuery) -> CompatibilityAssessment:
    """Assess a candidate only when it belongs to the query's exact API contract."""
    if (chunk.repo, chunk.file_path, chunk.symbol) != (query.repo, query.file_path, query.symbol):
        return CompatibilityAssessment(CompatibilityStatus.UNSUPPORTED, None, "Candidate does not match the query target API.")
    if chunk.is_variadic:
        return CompatibilityAssessment(CompatibilityStatus.UNSUPPORTED, None, "Variadic candidate is unsupported by the V1 validator.")
    try:
        result = assess_compatibility(chunk.historical_source, query.target_definition, chunk.historical_usage, query.symbol)
    except Exception as exc:
        return CompatibilityAssessment(CompatibilityStatus.ANALYSIS_ERROR, None, f"Compatibility analysis failed: {type(exc).__name__}: {exc}")
    if result.compatible:
        return CompatibilityAssessment(CompatibilityStatus.COMPATIBLE, True, result.reasons[0])
    return CompatibilityAssessment(CompatibilityStatus.INCOMPATIBLE, False, result.reasons[0])


def evaluate_chunk_filters(chunk: RepositoryChunk, query: EvaluationQuery) -> tuple[dict[str, bool], dict[str, str], CompatibilityAssessment]:
    """Evaluate supported filters without converting analysis failures into incompatibility."""
    assessment = assess_candidate(chunk, query)
    verdicts = {FilterMethod.RAW.value: True, FilterMethod.RECENCY.value: not chunk.is_historical, FilterMethod.CHANGE_ONLY.value: not bool(chunk.evolution_event)}
    reasons = {
        FilterMethod.RAW.value: "Retained by raw relevance retrieval.",
        FilterMethod.RECENCY.value: "Retained by recency heuristic: target-state context." if not chunk.is_historical else "Dropped by recency heuristic: historical context discarded.",
        FilterMethod.CHANGE_ONLY.value: "Retained by change-only heuristic: unchanged API." if not chunk.evolution_event else f"Dropped by change-only heuristic: API changed ({chunk.evolution_event}).",
    }
    verdicts[FilterMethod.STATIC_ONLY.value] = assessment.compatible is True
    reasons[FilterMethod.STATIC_ONLY.value] = assessment.reason
    return verdicts, reasons, assessment


def _query_candidates(corpus: RepositoryCorpus, query: EvaluationQuery) -> list[RepositoryChunk]:
    """Restrict retrieval to the exact repository API represented by the query."""
    return [chunk for chunk in corpus.get_repo_chunks(query.repo) if (chunk.file_path, chunk.symbol) == (query.file_path, query.symbol)]


def run_repository_retrieval(corpus: RepositoryCorpus, queries: Sequence[EvaluationQuery], retriever_type: str = "bm25", k: int = 5, scope: str = "repository") -> list[QueryRetrievalResult]:
    """Retrieve historical usages for each exact target API and assess them against it."""
    if scope != "repository":
        raise ValueError("Only exact repository API retrieval is supported")
    if retriever_type not in {"bm25", "dense"}:
        raise ValueError(f"Unknown retriever type: {retriever_type}")
    dense_retrievers: dict[tuple[str, str, str], Any] = {}
    if retriever_type == "dense":
        from janus.retrieval.dense import DenseRetriever
        for query in queries:
            key = (query.repo, query.file_path, query.symbol)
            if key not in dense_retrievers:
                dense_retrievers[key] = DenseRetriever.index(_query_candidates(corpus, query))

    results: list[QueryRetrievalResult] = []
    for query in queries:
        candidates = _query_candidates(corpus, query)
        if not candidates:
            results.append(QueryRetrievalResult(query, retriever_type, k, 0, "candidate_pool_empty", [], False, None, 0.0))
            continue
        ranked = rank_bm25(query.query_text, candidates, k) if retriever_type == "bm25" else dense_retrievers[(query.repo, query.file_path, query.symbol)].query(query.query_text, k)
        slots: list[SlotResult] = []
        target_rank = None
        for ranked_chunk in ranked:
            chunk = ranked_chunk.chunk
            verdicts, reasons, assessment = evaluate_chunk_filters(chunk, query)
            is_target = chunk.chunk_id == query.case_id
            if is_target:
                target_rank = ranked_chunk.rank
            slots.append(SlotResult(
                chunk_id=chunk.chunk_id, rank=ranked_chunk.rank, relevance_score=ranked_chunk.relevance_score,
                repo=chunk.repo, file_path=chunk.file_path, symbol=chunk.symbol, source_commit=chunk.source_commit,
                provenance=chunk.provenance, is_target_case=is_target, is_human_audited=chunk.is_human_audited,
                ground_truth_compatible=(query.human_label == "compatible") if is_target else None,
                label_source="human_audit" if is_target else "not_independently_labeled",
                compatibility_mode="v1_static_signature", compatibility_status=assessment.status.value,
                compatibility_reason=assessment.reason, filter_verdicts=verdicts, filter_reasons=reasons,
                historical_source=chunk.historical_source, historical_usage=chunk.historical_usage,
            ))
        results.append(QueryRetrievalResult(query, retriever_type, k, len(candidates), "ok", slots, target_rank is not None, target_rank, 1.0 / target_rank if target_rank else 0.0))
    return results


def compute_retrieval_metrics(query_results: Sequence[QueryRetrievalResult]) -> dict[str, Any]:
    """Compute metrics only where a frozen human label exists: the target slot."""
    if not query_results:
        return {}
    targets = [next((slot for slot in result.retrieved_slots if slot.is_target_case), None) for result in query_results]
    audited = [(result, slot) for result, slot in zip(query_results, targets) if slot is not None]
    assessed = [(result, slot) for result, slot in audited if slot.compatibility_status in {CompatibilityStatus.COMPATIBLE.value, CompatibilityStatus.INCOMPATIBLE.value}]
    harmful = [(result, slot) for result, slot in assessed if result.query.human_label == "incompatible"]
    useful = [(result, slot) for result, slot in assessed if result.query.human_label == "compatible"]
    kept_harmful = sum(slot.filter_verdicts[FilterMethod.STATIC_ONLY.value] for _, slot in harmful)
    kept_useful = sum(slot.filter_verdicts[FilterMethod.STATIC_ONLY.value] for _, slot in useful)
    status_counts = {status.value: sum(slot.compatibility_status == status.value for result in query_results for slot in result.retrieved_slots) for status in CompatibilityStatus}
    total = len(query_results)
    hits = sum(result.target_retrieved for result in query_results)
    return {
        "k": query_results[0].k, "retriever": query_results[0].retriever, "total_queries": total,
        "candidate_pool_empty_count": sum(result.status != "ok" for result in query_results),
        "retrieval_performance": {"target_hits": hits, "recall_at_k": hits / total if total else 0.0, "mrr": sum(result.reciprocal_rank for result in query_results) / total if total else 0.0},
        "target_filtering": {
            "human_labeled_target_slots": len(audited), "assessed_human_labeled_target_slots": len(assessed), "harmful_target_slots": len(harmful), "useful_target_slots": len(useful),
            "static_only_harmful_kept": kept_harmful, "static_only_harmful_removal_rate": 1 - kept_harmful / len(harmful) if harmful else None,
            "static_only_useful_kept": kept_useful, "static_only_useful_retention_rate": kept_useful / len(useful) if useful else None,
        },
        "candidate_assessment_status_counts": status_counts,
        "metric_scope": "Target filtering metrics use only retrieved frozen human-audited target cases; non-target candidates have no independent compatibility label.",
    }


def compute_metrics_by_repository(query_results: Sequence[QueryRetrievalResult]) -> dict[str, Any]:
    return {repo: compute_retrieval_metrics([result for result in query_results if result.query.repo == repo]) for repo in sorted({result.query.repo for result in query_results})}


def compute_metrics_by_evolution_type(query_results: Sequence[QueryRetrievalResult]) -> dict[str, Any]:
    return {event: compute_retrieval_metrics([result for result in query_results if result.query.evolution_type == event]) for event in sorted({result.query.evolution_type for result in query_results})}


def analyze_errors(query_results: Sequence[QueryRetrievalResult]) -> dict[str, Any]:
    """Report misses, target-label disagreements, and operational analysis failures separately."""
    misses = []
    false_positives = []
    false_negatives = []
    analysis_failures = []
    for result in query_results:
        target = next((slot for slot in result.retrieved_slots if slot.is_target_case), None)
        if target is None:
            misses.append({"audit_id": result.query.audit_id, "case_id": result.query.case_id, "reason": "Target historical chunk not retrieved in top-k"})
        elif target.compatibility_status == CompatibilityStatus.ANALYSIS_ERROR.value:
            analysis_failures.append({"audit_id": result.query.audit_id, "case_id": result.query.case_id, "reason": target.compatibility_reason})
        elif result.query.human_label == "incompatible" and target.filter_verdicts[FilterMethod.STATIC_ONLY.value]:
            false_positives.append({"audit_id": result.query.audit_id, "case_id": result.query.case_id, "reason": result.query.human_reason})
        elif result.query.human_label == "compatible" and not target.filter_verdicts[FilterMethod.STATIC_ONLY.value]:
            false_negatives.append({"audit_id": result.query.audit_id, "case_id": result.query.case_id, "reason": result.query.human_reason})
    return {"summary": {"retrieval_misses_count": len(misses), "filtering_false_positives_count": len(false_positives), "filtering_false_negatives_count": len(false_negatives), "analysis_failures_count": len(analysis_failures)}, "retrieval_misses": misses, "filtering_false_positives": false_positives, "filtering_false_negatives": false_negatives, "analysis_failures": analysis_failures}
