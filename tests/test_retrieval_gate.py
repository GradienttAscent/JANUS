"""End-to-end tests for the minimal V1 compatibility-aware retrieval gate."""

from janus.retrieval.chunker import chunk_python_source, usage_chunk
from janus.retrieval.gate import retrieve_and_gate


def test_python_source_chunking_returns_top_level_definitions():
    chunks = chunk_python_source("def first():\n    pass\n\nclass Second:\n    pass\n", "current")

    assert [chunk.chunk_id for chunk in chunks] == ["chunk-1", "chunk-2"]
    assert "def first" in chunks[0].text
    assert "class Second" in chunks[1].text


def test_gate_ranks_harmful_history_then_keeps_only_compatible_context():
    target = "def foo(a): ..."
    chunks = [
        usage_chunk(
            "harmful",
            "def foo(a, timeout=5): ...",
            "foo(x, timeout=10)",
            "historical",
        ),
        usage_chunk(
            "compatible-history",
            "def foo(a, timeout=5): ...",
            "foo(x)",
            "historical",
        ),
        usage_chunk("current", target, "foo(x)", "current", is_historical=False),
    ]

    result = retrieve_and_gate("foo timeout", chunks, target, "foo", k=3)

    assert result.raw_ranking[0].case_id == "harmful"
    assert result.raw_ranking[0].compatibility_result.compatible is False
    assert "Keyword 'timeout' is not accepted" in result.raw_ranking[0].compatibility_result.reasons[0]
    assert [entry.case_id for entry in result.janus_filtered_ranking] == [
        "compatible-history",
        "current",
    ]
    assert [entry.case_id for entry in result.static_only_ranking] == [
        entry.case_id for entry in result.janus_filtered_ranking
    ]
    assert [entry.case_id for entry in result.change_only_ranking] == ["current"]
