"""A small dependency-free BM25 implementation for the V1 retrieval proof."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from janus.retrieval.chunker import CodeChunk


TOKEN_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class RankedChunk:
    """A chunk with its BM25 relevance score and one-based rank."""

    chunk: CodeChunk
    relevance_score: float
    rank: int


def tokenize(text: str) -> list[str]:
    """Tokenize Python-oriented text without external NLP dependencies."""
    return [match.group(0).lower() for match in TOKEN_PATTERN.finditer(text)]


def rank_bm25(query: str, chunks: list[CodeChunk], k: int = 5) -> list[RankedChunk]:
    """Return the top ``k`` chunks ranked by BM25 relevance."""
    if k < 1:
        return []
    documents = [Counter(tokenize(chunk.text)) for chunk in chunks]
    lengths = [sum(document.values()) for document in documents]
    average_length = sum(lengths) / len(lengths) if lengths else 0.0
    query_terms = set(tokenize(query))
    document_frequency = {
        term: sum(term in document for document in documents) for term in query_terms
    }
    scores: list[tuple[CodeChunk, float]] = []
    for chunk, document, length in zip(chunks, documents, lengths):
        score = 0.0
        for term in query_terms:
            frequency = document[term]
            if not frequency:
                continue
            inverse_frequency = math.log(
                1 + (len(chunks) - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5)
            )
            normalization = frequency + 1.2 * (1 - 0.75 + 0.75 * length / average_length)
            score += inverse_frequency * frequency * 2.2 / normalization
        scores.append((chunk, score))
    scores.sort(key=lambda item: (-item[1], item[0].chunk_id))
    return [
        RankedChunk(chunk=chunk, relevance_score=score, rank=index)
        for index, (chunk, score) in enumerate(scores[:k], start=1)
    ]
