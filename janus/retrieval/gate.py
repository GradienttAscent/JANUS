"""Compatibility-aware filtering for the intentionally small V1 retriever."""

from __future__ import annotations

from dataclasses import dataclass

from janus.models import CompatibilityResult, RetrievalResult
from janus.retrieval.bm25 import RankedChunk, rank_bm25
from janus.retrieval.chunker import CodeChunk
from janus.scoring.engine import assess_compatibility


@dataclass(frozen=True)
class GatedRetrieval:
    """Raw, static, change-only, and JANUS rankings for one retrieval query."""

    raw_ranking: list[RetrievalResult]
    static_only_ranking: list[RetrievalResult]
    change_only_ranking: list[RetrievalResult]
    janus_filtered_ranking: list[RetrievalResult]


def _result(
    ranked: RankedChunk,
    compatibility_result: CompatibilityResult,
) -> RetrievalResult:
    return RetrievalResult(
        case_id=ranked.chunk.chunk_id,
        rank=ranked.rank,
        relevance_score=ranked.relevance_score,
        chunk=ranked.chunk.text,
        source_commit=ranked.chunk.source_commit,
        compatibility_result=compatibility_result,
    )


def retrieve_and_gate(
    query: str,
    chunks: list[CodeChunk],
    target_source: str,
    function_name: str,
    k: int = 5,
) -> GatedRetrieval:
    """Rank chunks, assess each call, and retain only compatible contexts."""
    ranked_chunks = rank_bm25(query, chunks, k)
    raw_ranking: list[RetrievalResult] = []
    static_only_ranking: list[RetrievalResult] = []
    change_only_ranking: list[RetrievalResult] = []
    janus_filtered_ranking: list[RetrievalResult] = []
    for ranked in ranked_chunks:
        verdict = assess_compatibility(
            ranked.chunk.historical_source,
            target_source,
            ranked.chunk.historical_usage,
            function_name,
        )
        result = _result(ranked, verdict)
        raw_ranking.append(result)
        if not verdict.evolution_events:
            change_only_ranking.append(result)
        if verdict.compatible:
            static_only_ranking.append(result)
            janus_filtered_ranking.append(result)
    return GatedRetrieval(
        raw_ranking=raw_ranking,
        static_only_ranking=static_only_ranking,
        change_only_ranking=change_only_ranking,
        janus_filtered_ranking=janus_filtered_ranking,
    )
