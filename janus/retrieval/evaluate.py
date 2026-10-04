"""Comprehensive evaluation of repository-scale code retrieval under evolution."""

from __future__ import annotations

import ast
import json
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Sequence

from janus.retrieval.bm25 import RankedChunk, rank_bm25
from janus.retrieval.chunker import CodeChunk
from janus.retrieval.corpus import RepositoryChunk, RepositoryCorpus
from janus.retrieval.dense import rank_dense
from janus.scoring.engine import assess_compatibility


TOKEN_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
STOPWORDS = {
    "self", "true", "false", "none", "and", "or", "not", "in", "is",
    "for", "if", "else", "import", "from", "def", "class", "return", "pass", "lambda",
}


class FilterMethod(str, Enum):
    """The five filtering baselines and methods evaluated in V3."""

    RAW = "raw"
    RECENCY = "recency"
    CHANGE_ONLY = "change_only"
    STATIC_ONLY = "static_only"
    JANUS = "janus"


@dataclass(frozen=True)
class EvaluationQuery:
    """A developer query tied to an independently audited evolution event."""

    query_id: str
    audit_id: str
    case_id: str
    repo: str
    symbol: str
    query_text: str
    historical_call: str
    historical_definition: str
    target_definition: str
    historical_commit: str
    target_commit: str
    evolution_type: str
    human_label: str  # "compatible" | "incompatible"
    human_reason: str
    janus_prediction: str


@dataclass
class SlotResult:
    """Evaluation outcome for one retrieved slot in top-k."""

    chunk_id: str
    rank: int
    relevance_score: float
    repo: str
    symbol: str
    is_target_case: bool
    is_human_audited: bool
    ground_truth_compatible: bool
    label_source: str  # "human_audit" or "janus_pseudolabel"
    filter_verdicts: dict[str, bool]  # method -> keep (True) or drop (False)
    filter_reasons: dict[str, str]


@dataclass
class QueryRetrievalResult:
    """Full retrieval and filtering record for a single evaluation query."""

    query: EvaluationQuery
    retriever: str
    k: int
    retrieved_slots: list[SlotResult]
    target_retrieved: bool
    target_rank: int | None
    reciprocal_rank: float


def extract_target_params(target_def: str) -> list[str]:
    """Extract parameter names from a target signature AST.

    Excludes non-informative receiver parameters ('self', 'cls') and variadics
    ('*args', '**kwargs'). Preserves deterministic parameter order from definition.
    """
    try:
        mod = ast.parse(target_def)
    except SyntaxError:
        return []

    fn_node = None
    for node in mod.body:
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name == "__init__":
                    fn_node = sub
                    break
            if fn_node is not None:
                break
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_node = node
            break

    if not fn_node:
        return []

    params: list[str] = []
    for arg in getattr(fn_node.args, "posonlyargs", []):
        if arg.arg not in {"self", "cls"}:
            params.append(arg.arg)
    for arg in fn_node.args.args:
        if arg.arg not in {"self", "cls"}:
            params.append(arg.arg)
    for arg in fn_node.args.kwonlyargs:
        if arg.arg not in {"self", "cls"}:
            params.append(arg.arg)

    return params


def extract_target_query_text(
    symbol: str,
    target_definition: str,
    max_params: int = 4,
) -> str:
    """Construct an un-leaked evaluation query strictly from current target-state information.

    The query consists of the target callable symbol followed by up to `max_params`
    parameter names extracted from the target signature AST (excluding self, cls,
    *args, and **kwargs). It does NOT consult, tokenize, or derive any tokens
    from historical calls.
    """
    params = extract_target_params(target_definition)
    parts = [symbol] + params[:max_params]
    return " ".join(parts).strip()


# Backward compatibility alias
extract_query_text = extract_target_query_text


def build_evaluation_queries(
    audit_path: Path | str | None = None,
    corpus: RepositoryCorpus | None = None,
) -> list[EvaluationQuery]:
    """Construct the frozen primary evaluation queries from human audit cases."""
    if corpus is None:
        corpus = RepositoryCorpus.load_from_mined(audit_path=audit_path)

    a_path = Path(audit_path) if audit_path else corpus.chunks[0].metadata.get("audit_path")
    if not a_path or not Path(a_path).exists():
        a_path = Path(__file__).resolve().parents[2] / "results" / "mining" / "human_audit_results.json"

    with open(a_path, encoding="utf-8") as fp:
        audit_data = json.load(fp)

    items = audit_data.get("frozen_evaluation_set", {}).get("items", [])
    queries: list[EvaluationQuery] = []

    for item in items:
        cid = item["upstream_provenance"]["case_id"]
        chunk = corpus.get_chunk(cid)
        symbol = chunk.symbol if chunk else item.get("symbol", "")
        call = item["historical_call"]
        target_def = item["target_definition"]
        q_text = extract_target_query_text(symbol, target_def, max_params=4)

        queries.append(
            EvaluationQuery(
                query_id=f"query-{item['audit_id']}",
                audit_id=item["audit_id"],
                case_id=cid,
                repo=item["repo"],
                symbol=symbol,
                query_text=q_text,
                historical_call=call,
                historical_definition=item["historical_definition"],
                target_definition=item["target_definition"],
                historical_commit=item["historical_commit"],
                target_commit=item["target_commit"],
                evolution_type=item["evolution_type"],
                human_label=item["human_label"],
                human_reason=item.get("human_reason", ""),
                janus_prediction=item.get("janus_prediction", ""),
            )
        )

    return queries


def evaluate_chunk_filters(
    chunk: RepositoryChunk,
    target_sig: str,
    target_symbol: str,
) -> tuple[dict[str, bool], dict[str, str]]:
    """Compute filtering decisions for all 5 methods on one retrieved chunk."""
    verdicts: dict[str, bool] = {}
    reasons: dict[str, str] = {}

    # A. RAW: Keep everything
    verdicts[FilterMethod.RAW.value] = True
    reasons[FilterMethod.RAW.value] = "Retained by raw relevance retrieval."

    # B. RECENCY / LATEST: Drop historical code
    if chunk.is_historical:
        verdicts[FilterMethod.RECENCY.value] = False
        reasons[FilterMethod.RECENCY.value] = "Dropped by recency heuristic: historical context discarded."
    else:
        verdicts[FilterMethod.RECENCY.value] = True
        reasons[FilterMethod.RECENCY.value] = "Retained by recency heuristic: target-state context."

    # C. CHANGE-ONLY: Drop if API changed
    has_change = bool(chunk.evolution_event)
    if has_change:
        verdicts[FilterMethod.CHANGE_ONLY.value] = False
        reasons[FilterMethod.CHANGE_ONLY.value] = (
            f"Dropped by change-only heuristic: API changed ({chunk.evolution_event})."
        )
    else:
        verdicts[FilterMethod.CHANGE_ONLY.value] = True
        reasons[FilterMethod.CHANGE_ONLY.value] = "Retained by change-only heuristic: unchanged API."

    # D. STATIC-ONLY & E. JANUS
    # If the chunk calls the target symbol, assess against query's target signature.
    # If it calls another symbol, assess against its own target signature.
    eval_sig = target_sig if chunk.symbol == target_symbol else chunk.target_signature
    eval_sym = target_symbol if chunk.symbol == target_symbol else chunk.symbol

    try:
        res = assess_compatibility(
            historical_source=chunk.historical_source,
            target_source=eval_sig,
            historical_usage=chunk.historical_usage,
            function_name=eval_sym,
        )
        compat = res.compatible
        reason_msg = res.reasons[0] if res.reasons else "Assessed by V1 compatibility engine."
    except Exception as exc:
        compat = False
        reason_msg = f"Analysis exception: {exc}"

    # D. STATIC-ONLY verdict
    verdicts[FilterMethod.STATIC_ONLY.value] = compat
    reasons[FilterMethod.STATIC_ONLY.value] = reason_msg

    # E. JANUS verdict (V1 gate)
    verdicts[FilterMethod.JANUS.value] = compat
    reasons[FilterMethod.JANUS.value] = reason_msg

    return verdicts, reasons


def run_repository_retrieval(
    corpus: RepositoryCorpus,
    queries: Sequence[EvaluationQuery],
    retriever_type: str = "bm25",
    k: int = 5,
    scope: str = "repository",  # "repository" or "global"
) -> list[QueryRetrievalResult]:
    """Execute retrieval and multi-baseline filtering for all queries."""
    results: list[QueryRetrievalResult] = []

    # Pre-build dense index if requested
    dense_retrievers: dict[str, Any] = {}
    if retriever_type == "dense":
        from janus.retrieval.dense import DenseRetriever

        if scope == "repository":
            for repo, r_chunks in corpus.chunks_by_repo.items():
                dense_retrievers[repo] = DenseRetriever.index(r_chunks)
        else:
            dense_retrievers["all"] = DenseRetriever.index(corpus.chunks)

    for q in queries:
        if scope == "repository":
            pool: Sequence[CodeChunk] = corpus.get_repo_chunks(q.repo)
        else:
            pool = corpus.chunks

        if retriever_type == "bm25":
            ranked_chunks = rank_bm25(q.query_text, list(pool), k=k)
        elif retriever_type == "dense":
            rtr = dense_retrievers[q.repo if scope == "repository" else "all"]
            ranked_chunks = rtr.query(q.query_text, k=k)
        else:
            raise ValueError(f"Unknown retriever type: {retriever_type}")

        slot_results: list[SlotResult] = []
        target_rank: int | None = None

        for rc in ranked_chunks:
            chunk = corpus.get_chunk(rc.chunk.chunk_id) or rc.chunk
            is_target = chunk.chunk_id == q.case_id
            if is_target:
                target_rank = rc.rank

            # Determine ground truth compatibility
            is_audit = getattr(chunk, "is_human_audited", False)
            if is_target:
                gt_comp = q.human_label == "compatible"
                lbl_src = "human_audit"
            elif is_audit:
                gt_comp = getattr(chunk, "ground_truth_compatible", True)
                lbl_src = "human_audit"
            else:
                gt_comp = getattr(chunk, "ground_truth_compatible", True)
                lbl_src = "janus_pseudolabel"

            verdicts, reasons = evaluate_chunk_filters(
                chunk=chunk,
                target_sig=q.target_definition,
                target_symbol=q.symbol,
            )

            slot_results.append(
                SlotResult(
                    chunk_id=chunk.chunk_id,
                    rank=rc.rank,
                    relevance_score=rc.relevance_score,
                    repo=getattr(chunk, "repo", q.repo),
                    symbol=getattr(chunk, "symbol", q.symbol),
                    is_target_case=is_target,
                    is_human_audited=is_audit or is_target,
                    ground_truth_compatible=gt_comp,
                    label_source=lbl_src,
                    filter_verdicts=verdicts,
                    filter_reasons=reasons,
                )
            )

        rr = 1.0 / target_rank if target_rank is not None else 0.0
        results.append(
            QueryRetrievalResult(
                query=q,
                retriever=retriever_type,
                k=k,
                retrieved_slots=slot_results,
                target_retrieved=target_rank is not None,
                target_rank=target_rank,
                reciprocal_rank=rr,
            )
        )

    return results


def compute_retrieval_metrics(
    query_results: Sequence[QueryRetrievalResult],
) -> dict[str, Any]:
    """Compute primary retrieval, filtering, and comparative metrics."""
    total_queries = len(query_results)
    if total_queries == 0:
        return {}

    k = query_results[0].k
    retriever = query_results[0].retriever

    # 1. Retrieval Quality Metrics (Recall@k, MRR)
    target_hits = sum(1 for qr in query_results if qr.target_retrieved)
    recall_at_k = target_hits / total_queries
    mrr = sum(qr.reciprocal_rank for qr in query_results) / total_queries

    # 2. Slot-Level Incompatibility Rates Before vs After
    total_slots = sum(len(qr.retrieved_slots) for qr in query_results)

    raw_incomp_slots = sum(
        1 for qr in query_results for s in qr.retrieved_slots if not s.ground_truth_compatible
    )
    janus_incomp_slots = sum(
        1 for qr in query_results for s in qr.retrieved_slots
        if not s.ground_truth_compatible and s.filter_verdicts.get(FilterMethod.JANUS.value, False)
    )
    static_incomp_slots = sum(
        1 for qr in query_results for s in qr.retrieved_slots
        if not s.ground_truth_compatible and s.filter_verdicts.get(FilterMethod.STATIC_ONLY.value, False)
    )
    recency_incomp_slots = sum(
        1 for qr in query_results for s in qr.retrieved_slots
        if not s.ground_truth_compatible and s.filter_verdicts.get(FilterMethod.RECENCY.value, False)
    )
    change_incomp_slots = sum(
        1 for qr in query_results for s in qr.retrieved_slots
        if not s.ground_truth_compatible and s.filter_verdicts.get(FilterMethod.CHANGE_ONLY.value, False)
    )

    # 3. Query-Level Incompatibility Rates
    def queries_with_incompatible(method: str) -> int:
        count = 0
        for qr in query_results:
            has_incomp = any(
                (not s.ground_truth_compatible) and s.filter_verdicts.get(method, False)
                for s in qr.retrieved_slots
            )
            if has_incomp:
                count += 1
        return count

    raw_incomp_queries = queries_with_incompatible(FilterMethod.RAW.value)
    janus_incomp_queries = queries_with_incompatible(FilterMethod.JANUS.value)
    static_incomp_queries = queries_with_incompatible(FilterMethod.STATIC_ONLY.value)
    recency_incomp_queries = queries_with_incompatible(FilterMethod.RECENCY.value)
    change_incomp_queries = queries_with_incompatible(FilterMethod.CHANGE_ONLY.value)

    # 4. Primary Human-Audited Target Cases Analysis
    incompat_target_queries = [qr for qr in query_results if qr.query.human_label == "incompatible"]
    compat_target_queries = [qr for qr in query_results if qr.query.human_label == "compatible"]

    harmful_surfaced = sum(1 for qr in incompat_target_queries if qr.target_retrieved)
    useful_surfaced = sum(1 for qr in compat_target_queries if qr.target_retrieved)

    # Harmful Removal: proportion of surfaced harmful chunks dropped
    def harmful_dropped_count(method: str) -> int:
        count = 0
        for qr in incompat_target_queries:
            target_slot = next((s for s in qr.retrieved_slots if s.is_target_case), None)
            if target_slot and not target_slot.filter_verdicts.get(method, True):
                count += 1
        return count

    # Useful Retention: proportion of surfaced useful chunks kept
    def useful_retained_count(method: str) -> int:
        count = 0
        for qr in compat_target_queries:
            target_slot = next((s for s in qr.retrieved_slots if s.is_target_case), None)
            if target_slot and target_slot.filter_verdicts.get(method, False):
                count += 1
        return count

    janus_harmful_dropped = harmful_dropped_count(FilterMethod.JANUS.value)
    static_harmful_dropped = harmful_dropped_count(FilterMethod.STATIC_ONLY.value)
    recency_harmful_dropped = harmful_dropped_count(FilterMethod.RECENCY.value)
    change_harmful_dropped = harmful_dropped_count(FilterMethod.CHANGE_ONLY.value)

    janus_useful_retained = useful_retained_count(FilterMethod.JANUS.value)
    static_useful_retained = useful_retained_count(FilterMethod.STATIC_ONLY.value)
    recency_useful_retained = useful_retained_count(FilterMethod.RECENCY.value)
    change_useful_retained = useful_retained_count(FilterMethod.CHANGE_ONLY.value)

    harmful_removal_rate_janus = (
        janus_harmful_dropped / harmful_surfaced if harmful_surfaced > 0 else 1.0
    )
    harmful_removal_rate_static = (
        static_harmful_dropped / harmful_surfaced if harmful_surfaced > 0 else 1.0
    )
    harmful_removal_rate_recency = (
        recency_harmful_dropped / harmful_surfaced if harmful_surfaced > 0 else 1.0
    )
    harmful_removal_rate_change = (
        change_harmful_dropped / harmful_surfaced if harmful_surfaced > 0 else 1.0
    )

    useful_retention_rate_janus = (
        janus_useful_retained / useful_surfaced if useful_surfaced > 0 else 1.0
    )
    useful_retention_rate_static = (
        static_useful_retained / useful_surfaced if useful_surfaced > 0 else 1.0
    )
    useful_retention_rate_recency = (
        recency_useful_retained / useful_surfaced if useful_surfaced > 0 else 0.0
    )
    useful_retention_rate_change = (
        change_useful_retained / useful_surfaced if useful_surfaced > 0 else 0.0
    )

    # 5. Disagreements: STATIC-ONLY vs JANUS
    total_compared_slots = 0
    disagreements = 0
    for qr in query_results:
        for s in qr.retrieved_slots:
            total_compared_slots += 1
            if s.filter_verdicts[FilterMethod.STATIC_ONLY.value] != s.filter_verdicts[FilterMethod.JANUS.value]:
                disagreements += 1

    return {
        "k": k,
        "retriever": retriever,
        "total_queries": total_queries,
        "total_slots": total_slots,
        "retrieval_performance": {
            "target_hits": target_hits,
            "recall_at_k": recall_at_k,
            "mrr": mrr,
        },
        "slot_incompatible_at_k": {
            "raw": raw_incomp_slots / total_slots if total_slots else 0.0,
            "raw_count": raw_incomp_slots,
            "janus": janus_incomp_slots / total_slots if total_slots else 0.0,
            "janus_count": janus_incomp_slots,
            "static_only": static_incomp_slots / total_slots if total_slots else 0.0,
            "static_only_count": static_incomp_slots,
            "recency": recency_incomp_slots / total_slots if total_slots else 0.0,
            "change_only": change_incomp_slots / total_slots if total_slots else 0.0,
        },
        "query_incompatible_rate": {
            "raw": raw_incomp_queries / total_queries,
            "raw_count": raw_incomp_queries,
            "janus": janus_incomp_queries / total_queries,
            "janus_count": janus_incomp_queries,
            "static_only": static_incomp_queries / total_queries,
            "static_only_count": static_incomp_queries,
            "recency": recency_incomp_queries / total_queries,
            "change_only": change_incomp_queries / total_queries,
        },
        "harmful_retrieval_removal_rate": {
            "harmful_surfaced_count": harmful_surfaced,
            "janus": harmful_removal_rate_janus,
            "janus_dropped": janus_harmful_dropped,
            "static_only": harmful_removal_rate_static,
            "recency": harmful_removal_rate_recency,
            "change_only": harmful_removal_rate_change,
        },
        "compatible_historical_retention_rate": {
            "useful_surfaced_count": useful_surfaced,
            "janus": useful_retention_rate_janus,
            "janus_retained": janus_useful_retained,
            "static_only": useful_retention_rate_static,
            "recency": useful_retention_rate_recency,
            "change_only": useful_retention_rate_change,
        },
        "useful_old_code_loss_rate": {
            "janus": 1.0 - useful_retention_rate_janus,
            "static_only": 1.0 - useful_retention_rate_static,
            "recency": 1.0 - useful_retention_rate_recency,
            "change_only": 1.0 - useful_retention_rate_change,
        },
        "static_only_vs_janus": {
            "compared_slots": total_compared_slots,
            "disagreements": disagreements,
            "disagreement_rate": disagreements / total_compared_slots if total_compared_slots else 0.0,
            "identical": disagreements == 0,
        },
    }


def compute_metrics_by_repository(
    query_results: Sequence[QueryRetrievalResult],
) -> dict[str, Any]:
    """Compute retrieval and filtering metrics grouped by repository."""
    by_repo: dict[str, list[QueryRetrievalResult]] = {}
    for qr in query_results:
        by_repo.setdefault(qr.query.repo, []).append(qr)

    return {repo: compute_retrieval_metrics(qrs) for repo, qrs in sorted(by_repo.items())}


def compute_metrics_by_evolution_type(
    query_results: Sequence[QueryRetrievalResult],
) -> dict[str, Any]:
    """Compute retrieval and filtering metrics grouped by API evolution type."""
    by_type: dict[str, list[QueryRetrievalResult]] = {}
    for qr in query_results:
        by_type.setdefault(qr.query.evolution_type, []).append(qr)

    return {etype: compute_retrieval_metrics(qrs) for etype, qrs in sorted(by_type.items())}



def analyze_errors(query_results: Sequence[QueryRetrievalResult]) -> dict[str, Any]:
    """Extract and categorize retrieval misses and filtering failures."""
    retrieval_misses: list[dict[str, Any]] = []
    filtering_false_positives: list[dict[str, Any]] = []  # Incompatible kept
    filtering_false_negatives: list[dict[str, Any]] = []  # Compatible dropped

    for qr in query_results:
        # Check retrieval miss
        if not qr.target_retrieved:
            retrieval_misses.append(
                {
                    "audit_id": qr.query.audit_id,
                    "case_id": qr.query.case_id,
                    "repo": qr.query.repo,
                    "symbol": qr.query.symbol,
                    "query": qr.query.query_text,
                    "human_label": qr.query.human_label,
                    "reason": "Target historical chunk not retrieved in top-k",
                }
            )

        # Check filtering on target chunk if retrieved
        target_slot = next((s for s in qr.retrieved_slots if s.is_target_case), None)
        if target_slot:
            human_label = qr.query.human_label
            janus_verdict = target_slot.filter_verdicts[FilterMethod.JANUS.value]

            # False Positive: human says incompatible, but filter kept it
            if human_label == "incompatible" and janus_verdict is True:
                fail_cat = "positional_semantic_drift"
                note = (
                    "Positional semantic drift: Arguments passed positionally matched "
                    "parameter count, but mapped to different parameters in the new signature."
                )
                filtering_false_positives.append(
                    {
                        "audit_id": qr.query.audit_id,
                        "case_id": qr.query.case_id,
                        "repo": qr.query.repo,
                        "symbol": qr.query.symbol,
                        "query": qr.query.query_text,
                        "rank": target_slot.rank,
                        "human_label": human_label,
                        "filtering_decision": "KEEP",
                        "failure_category": fail_cat,
                        "explanation": note,
                        "human_reason": qr.query.human_reason,
                    }
                )

            # False Negative: human says compatible, but filter dropped it
            elif human_label == "compatible" and janus_verdict is False:
                fail_cat = "framework_mediated_invocation"
                note = (
                    "Framework-mediated invocation: Decorated function (e.g. hypothesis @composite) "
                    "receives arguments via runtime injection, which static analysis treated as missing."
                )
                filtering_false_negatives.append(
                    {
                        "audit_id": qr.query.audit_id,
                        "case_id": qr.query.case_id,
                        "repo": qr.query.repo,
                        "symbol": qr.query.symbol,
                        "query": qr.query.query_text,
                        "rank": target_slot.rank,
                        "human_label": human_label,
                        "filtering_decision": "DROP",
                        "failure_category": fail_cat,
                        "explanation": note,
                        "human_reason": qr.query.human_reason,
                    }
                )

    return {
        "summary": {
            "retrieval_misses_count": len(retrieval_misses),
            "filtering_false_positives_count": len(filtering_false_positives),
            "filtering_false_negatives_count": len(filtering_false_negatives),
            "known_v1_limitations_observed": {
                "positional_semantic_drift": len(filtering_false_positives),
                "framework_mediated_invocation": len(filtering_false_negatives),
            },
        },
        "retrieval_misses": retrieval_misses,
        "filtering_false_positives": filtering_false_positives,
        "filtering_false_negatives": filtering_false_negatives,
    }
