"""Tests for V3 exact-target repository retrieval and artifact contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from experiments.retrieval.evaluate_repository_retrieval import run_experiment
from janus.retrieval.chunker import usage_chunk
from janus.retrieval.corpus import RepositoryChunk, RepositoryCorpus
from janus.retrieval.dense import rank_dense
from janus.retrieval.evaluate import (
    CompatibilityStatus,
    EvaluationQuery,
    FilterMethod,
    assess_candidate,
    build_evaluation_queries,
    compute_retrieval_metrics,
    extract_target_query_text,
    run_repository_retrieval,
)


ROOT_DIR = Path(__file__).resolve().parents[1]


def make_query(case_id: str = "target") -> EvaluationQuery:
    return EvaluationQuery(
        query_id="query-audit", audit_id="audit", case_id=case_id, repo="repo",
        file_path="pkg/api.py", symbol="target", query_text="target value",
        historical_call="target(value)", historical_definition="def target(value): ...",
        target_definition="def target(value): ...", historical_commit="old", target_commit="new",
        evolution_type="parameter_added", human_label="compatible", human_reason="", janus_prediction="",
    )


def make_chunk(chunk_id: str, *, symbol: str = "target", file_path: str = "pkg/api.py", usage: str = "target(value)") -> RepositoryChunk:
    return RepositoryChunk(
        chunk_id=chunk_id, text=f"def {symbol}(value): ...\n{usage}",
        historical_source=f"def {symbol}(value): ...", historical_usage=usage,
        source_commit="old", is_historical=True, repo="repo", file_path=file_path,
        symbol=symbol, evolution_event="parameter_added", provenance="repo@old..new",
    )


def make_corpus(*chunks: RepositoryChunk) -> RepositoryCorpus:
    return RepositoryCorpus(
        chunks=list(chunks), chunks_by_repo={"repo": list(chunks)},
        chunks_by_id={chunk.chunk_id: chunk for chunk in chunks},
    )


def test_corpus_loads_exact_handoff_splits():
    corpus = RepositoryCorpus.load_from_mined()
    assert corpus.summary()["total_chunks"] == 2269
    assert corpus.summary()["decidable_chunks"] == 2097
    assert corpus.summary()["unsupported_variadic_chunks"] == 172


def test_frozen_queries_have_exact_target_identity():
    corpus = RepositoryCorpus.load_from_mined()
    queries = build_evaluation_queries(corpus=corpus)
    assert len(queries) == 100
    assert all(corpus.get_chunk(query.case_id) is not None for query in queries)
    assert all(query.file_path and query.symbol and query.query_text for query in queries)
    assert extract_target_query_text("target", "def target(value=...): ...") == "target value"


def test_duplicate_corpus_target_is_rejected(tmp_path: Path):
    benchmark_dir = tmp_path / "mined"
    benchmark_dir.mkdir()
    case = {"case_id": "duplicate", "repository": "repo"}
    (benchmark_dir / "repo_cases.json").write_text(json.dumps([case, case]), encoding="utf-8")
    handoff = tmp_path / "handoff.json"
    handoff.write_text(json.dumps({"retrieval_corpus_pool": {"total_mined_historical_usages": 2, "decidable_candidate_usages": 2, "unsupported_uncertain_variadic_cases": 0}}), encoding="utf-8")
    audit = tmp_path / "audit.json"
    audit.write_text(json.dumps({"frozen_evaluation_set": {"items": []}}), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate mined case_id"):
        RepositoryCorpus.load_from_mined(benchmark_dir, handoff, audit)


def test_wrong_symbol_cannot_receive_compatible_result():
    query = make_query()
    wrong = make_chunk("wrong", symbol="other", usage="other(value)")
    assessment = assess_candidate(wrong, query)
    assert assessment.status is CompatibilityStatus.UNSUPPORTED
    assert assessment.compatible is None
    result = run_repository_retrieval(make_corpus(make_chunk("target"), wrong), [query], k=5)[0]
    assert [slot.chunk_id for slot in result.retrieved_slots] == ["target"]
    assert result.retrieved_slots[0].compatibility_status == "compatible"


def test_wrong_file_cannot_receive_compatible_result():
    query = make_query()
    wrong = make_chunk("wrong", file_path="pkg/other.py")
    assert assess_candidate(wrong, query).status is CompatibilityStatus.UNSUPPORTED


def test_missing_target_is_reported_as_retrieval_miss():
    query = make_query(case_id="missing")
    result = run_repository_retrieval(make_corpus(make_chunk("candidate")), [query], k=1)[0]
    assert result.status == "ok"
    assert result.target_retrieved is False
    assert result.target_rank is None


def test_empty_exact_api_pool_is_explicit():
    query = make_query()
    result = run_repository_retrieval(make_corpus(make_chunk("wrong", symbol="other")), [query], k=1)[0]
    assert result.status == "candidate_pool_empty"
    assert result.retrieved_slots == []


def test_analysis_failure_is_not_reported_as_incompatible(monkeypatch: pytest.MonkeyPatch):
    query = make_query()
    chunk = make_chunk("target")
    monkeypatch.setattr("janus.retrieval.evaluate.assess_compatibility", lambda *args: (_ for _ in ()).throw(RuntimeError("broken parser")))
    result = run_repository_retrieval(make_corpus(chunk), [query], k=1)[0]
    slot = result.retrieved_slots[0]
    assert slot.compatibility_status == "analysis_error"
    assert slot.filter_verdicts[FilterMethod.STATIC_ONLY.value] is False
    metrics = compute_retrieval_metrics([result])
    assert metrics["candidate_assessment_status_counts"]["analysis_error"] == 1
    assert metrics["target_filtering"]["assessed_human_labeled_target_slots"] == 0


def test_static_only_is_the_only_supported_compatibility_mode():
    assert {method.value for method in FilterMethod} == {"raw", "recency", "change_only", "static_only"}
    result = run_repository_retrieval(make_corpus(make_chunk("target")), [make_query()], k=1)[0]
    assert result.retrieved_slots[0].compatibility_mode == "v1_static_signature"


def test_dense_ranking_is_deterministic_for_ties():
    chunks = [
        usage_chunk("b", "def target(value): pass", "target(value)", "old"),
        usage_chunk("a", "def target(value): pass", "target(value)", "old"),
    ]
    assert [item.chunk.chunk_id for item in rank_dense("target value", chunks, 2)] == ["a", "b"]
    assert [item.chunk.chunk_id for item in rank_dense("target value", chunks, 2)] == ["a", "b"]


def test_metrics_are_deterministic_and_use_only_target_labels():
    query = make_query()
    corpus = make_corpus(make_chunk("target"), make_chunk("other"))
    first = compute_retrieval_metrics(run_repository_retrieval(corpus, [query], k=2))
    second = compute_retrieval_metrics(run_repository_retrieval(corpus, [query], k=2))
    assert first == second
    assert first["target_filtering"]["human_labeled_target_slots"] == 1
    assert first["metric_scope"].startswith("Target filtering metrics")


def test_artifacts_are_self_describing_and_reproducible(tmp_path: Path):
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    run_experiment(k_values=[1], retrievers=["bm25", "dense"], out_dir=first_dir)
    run_experiment(k_values=[1], retrievers=["bm25", "dense"], out_dir=second_dir)
    first = json.loads((first_dir / "retrieval_results.json").read_text(encoding="utf-8"))
    second = json.loads((second_dir / "retrieval_results.json").read_text(encoding="utf-8"))
    assert first == second
    assert first["artifact_version"] == 2
    assert first["compatibility_mode"] == "v1_static_signature"
    assert len(first["input_manifest_sha256"]) == 11
    slot = first["bm25_runs"]["1"][0]["retrieved_slots"][0]
    assert {"chunk_id", "source_commit", "provenance", "compatibility_status", "historical_source", "historical_usage"} <= slot.keys()
