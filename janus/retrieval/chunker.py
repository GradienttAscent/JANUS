"""Small dependency-free Python source chunks for the V1 retrieval proof."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CodeChunk:
    """A retrievable code unit with the inputs needed for compatibility gating."""

    chunk_id: str
    text: str
    historical_source: str
    historical_usage: str
    source_commit: str
    is_historical: bool
    metadata: dict[str, str] = field(default_factory=dict)


def chunk_python_source(source: str, source_commit: str, prefix: str = "chunk") -> list[CodeChunk]:
    """Split Python source into top-level function and class chunks."""
    module = ast.parse(source)
    chunks: list[CodeChunk] = []
    for index, node in enumerate(module.body, start=1):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        text = ast.get_source_segment(source, node) or ""
        chunks.append(
            CodeChunk(
                chunk_id=f"{prefix}-{index}",
                text=text,
                historical_source=text,
                historical_usage="",
                source_commit=source_commit,
                is_historical=True,
            )
        )
    return chunks


def usage_chunk(
    chunk_id: str,
    historical_source: str,
    historical_usage: str,
    source_commit: str,
    is_historical: bool = True,
    metadata: dict[str, str] | None = None,
) -> CodeChunk:
    """Create a retrievable source-and-usage chunk for the V1 compatibility gate."""
    return CodeChunk(
        chunk_id=chunk_id,
        text=f"{historical_source}\n{historical_usage}",
        historical_source=historical_source,
        historical_usage=historical_usage,
        source_commit=source_commit,
        is_historical=is_historical,
        metadata=metadata or {},
    )
