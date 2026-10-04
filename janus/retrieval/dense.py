"""Dense semantic retrieval baseline for repository-scale code chunks."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Sequence

from janus.retrieval.bm25 import RankedChunk, TOKEN_PATTERN, tokenize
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

        # Try using scikit-learn TruncatedSVD if installed
        try:
            import numpy as np
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.decomposition import TruncatedSVD

            docs = [c.text for c in chunk_list]
            vec = TfidfVectorizer(token_pattern=r"[A-Za-z_][A-Za-z0-9_]*", max_features=4000)
            tfidf = vec.fit_transform(docs)
            n_components = min(dimension, max(2, tfidf.shape[1] - 1), max(2, len(docs) - 1))
            svd = TruncatedSVD(n_components=n_components, random_state=42)
            dense_mat = svd.fit_transform(tfidf)
            norms = np.linalg.norm(dense_mat, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            normed = (dense_mat / norms).tolist()

            retriever = cls(chunks=chunk_list, embeddings=normed, dimension=n_components)
            setattr(retriever, "_vectorizer", vec)
            setattr(retriever, "_svd", svd)
            return retriever
        except ImportError:
            # Dependency-free random projection / LSA approximation
            pass

        # Fallback pure-python dense embedding via deterministic random projection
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
        if hasattr(self, "_vectorizer") and hasattr(self, "_svd"):
            import numpy as np

            vec = getattr(self, "_vectorizer")
            svd = getattr(self, "_svd")
            tfidf_q = vec.transform([query_text])
            dense_q = svd.transform(tfidf_q)
            norm = np.linalg.norm(dense_q)
            if norm > 0:
                dense_q = dense_q / norm
            q_vec = dense_q[0].tolist()
        else:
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
