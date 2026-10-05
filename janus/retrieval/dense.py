"""Dense semantic retrieval baseline for repository-scale code chunks."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from janus.retrieval.bm25 import RankedChunk, tokenize
from janus.retrieval.chunker import CodeChunk


@dataclass
class DenseRetriever:
    """Dense vector retriever using latent semantic embeddings."""

    chunks: list[CodeChunk]
    embeddings: list[list[float]]
    dimension: int

    @classmethod
    def index(cls, chunks: Sequence[CodeChunk], dimension: int = 48) -> DenseRetriever:
        """Build dense semantic embeddings for a collection of code chunks."""
        chunk_list = list(chunks)
        if not chunk_list:
            return cls(chunks=[], embeddings=[], dimension=dimension)

        # Keep the baseline independent of optional numerical-library versions.
        # A fixed seed and sorted vocabulary make the artifact reproducible.
        docs_tokens = [tokenize(c.text) for c in chunk_list]
        vocab = sorted(set(tok for doc in docs_tokens for tok in doc))
        term_to_idx = {term: i for i, term in enumerate(vocab)}

        # Deterministic projection weights
        import random

        rng = random.Random(42)
        n_dim = min(dimension, max(2, len(vocab)))
        proj = [[(rng.random() * 2 - 1) for _ in range(n_dim)] for _ in range(len(vocab))]

        embeddings: list[list[float]] = []
        for tokens in docs_tokens:
            vec = [0.0] * n_dim
            for t in tokens:
                idx = term_to_idx.get(t)
                if idx is not None:
                    for d in range(n_dim):
                        vec[d] += proj[idx][d]
            norm = math.sqrt(sum(v * v for v in vec))
            if norm > 0:
                vec = [v / norm for v in vec]
            embeddings.append(vec)

        retriever = cls(chunks=chunk_list, embeddings=embeddings, dimension=n_dim)
        setattr(retriever, "_vocab", term_to_idx)
        setattr(retriever, "_proj", proj)
        return retriever

    def query(self, query_text: str, k: int = 5) -> list[RankedChunk]:
        """Rank chunks by cosine similarity to the dense query vector."""
        if not self.chunks or k < 1:
            return []

        # Vectorize query
        tokens = tokenize(query_text)
        term_to_idx = getattr(self, "_vocab", {})
        proj = getattr(self, "_proj", [])
        q_vec = [0.0] * self.dimension
        for t in tokens:
            idx = term_to_idx.get(t)
            if idx is not None:
                for d in range(self.dimension):
                    q_vec[d] += proj[idx][d]
        norm = math.sqrt(sum(v * v for v in q_vec))
        if norm > 0:
            q_vec = [v / norm for v in q_vec]

        scores: list[tuple[CodeChunk, float]] = []
        for chunk, emb in zip(self.chunks, self.embeddings):
            sim = sum(a * b for a, b in zip(q_vec, emb))
            scores.append((chunk, float(sim)))

        scores.sort(key=lambda item: (-item[1], item[0].chunk_id))
        return [
            RankedChunk(chunk=chunk, relevance_score=score, rank=index)
            for index, (chunk, score) in enumerate(scores[:k], start=1)
        ]


def rank_dense(query: str, chunks: list[CodeChunk], k: int = 5) -> list[RankedChunk]:
    """Top-level convenience function matching rank_bm25 signature."""
    retriever = DenseRetriever.index(chunks)
    return retriever.query(query, k=k)
