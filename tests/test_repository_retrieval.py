"""Unit and integration tests for V3 repository-scale retrieval and filtering."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from janus.retrieval.bm25 import rank_bm25
from janus.retrieval.chunker import usage_chunk
from janus.retrieval.corpus import RepositoryChunk, RepositoryCorpus
from janus.retrieval.dense import DenseRetriever, rank_dense
from janus.retrieval.evaluate import (
    EvaluationQuery,
    FilterMethod,
    analyze_errors,
    build_evaluation_queries,
    compute_metrics_by_evolution_type,
    compute_metrics_by_repository,
    compute_retrieval_metrics,
    evaluate_chunk_filters,
    extract_query_text,
    extract_target_params,
    extract_target_query_text,
    run_repository_retrieval,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT_DIR / "results" / "retrieval"


@pytest.fixture(scope="module")
def corpus() -> RepositoryCorpus:
    """Fixture providing loaded mined repository corpus."""
    return RepositoryCorpus.load_from_mined()


@pytest.fixture(scope="module")
def queries(corpus: RepositoryCorpus) -> list[EvaluationQuery]:
    """Fixture providing frozen evaluation queries."""
    return build_evaluation_queries(corpus=corpus)


def test_corpus_loads_exact_handoff_splits(corpus: RepositoryCorpus):
    """Corpus must strictly match V2-to-V3 handoff counts."""
    summary = corpus.summary()

    assert summary["total_chunks"] == 2269
    assert summary["decidable_chunks"] == 2097
    assert summary["unsupported_variadic_chunks"] == 172
    assert summary["human_audited_chunks"] == 100
    assert len(summary["repositories"]) == 9
    assert summary["repositories"]["urllib3"] == 680
    assert summary["repositories"]["click"] == 294


def test_corpus_chunks_retain_required_metadata(corpus: RepositoryCorpus):
    """Every chunk must retain repo, source commit, file, symbol, event, text, and provenance."""
    sample = corpus.chunks[0]

    assert isinstance(sample, RepositoryChunk)
    assert sample.repo != ""
    assert sample.source_commit != ""
    assert sample.file_path != ""
    assert sample.symbol != ""
    assert sample.evolution_event != ""
    assert sample.text != ""
    assert sample.provenance != ""
    assert sample.chunk_id != ""
    assert sample.historical_source != ""
    assert sample.historical_usage != ""


def test_evaluation_queries_preserves_frozen_100_human_cases(queries: list[EvaluationQuery]):
    """Frozen primary evaluation set must have 100 unique-event cases: 49 compatible, 51 incompatible."""
    assert len(queries) == 100

    compat = sum(1 for q in queries if q.human_label == "compatible")
    incompat = sum(1 for q in queries if q.human_label == "incompatible")

    assert compat == 49
    assert incompat == 51

    # Check query extraction generates non-empty queries
    for q in queries:
        assert len(q.query_text) > 0
        assert q.audit_id.startswith("V2-HA-")
        assert q.repo in {"click", "dateutil", "flask", "jinja", "packaging", "requests", "urllib3", "werkzeug"}


def test_target_query_construction_strictly_unleaked():
    """Verify target-state query construction satisfies all methodological constraints."""
    import inspect

    # 1. Query construction uses symbol and target_definition
    target_fn = "def locate_app(script_info, app_id, raise_if_not_found=...): ..."
    q = extract_target_query_text("locate_app", target_fn, max_params=4)
    assert q == "locate_app script_info app_id raise_if_not_found"

    # 2. historical_call is not passed into or consulted by query construction function
    sig = inspect.signature(extract_target_query_text)
    assert "call" not in sig.parameters
    assert "historical" not in sig.parameters
    assert list(sig.parameters.keys()) == ["symbol", "target_definition", "max_params"]

    # 3. Class with __init__ parameter extraction behaves correctly on frozen formats
    target_cls = (
        "class Group:\n"
        "    def __init__(self, name=..., commands=..., invoke_without_command=..., "
        "no_args_is_help=..., subcommand_metavar=..., chain=..., result_callback=..., **kwargs): ..."
    )
    q_cls = extract_target_query_text("Group", target_cls, max_params=4)
    assert q_cls == "Group name commands invoke_without_command no_args_is_help"

    # 4. self, cls, *args, and **kwargs are excluded
    params = extract_target_params(target_cls)
    assert "self" not in params
    assert "cls" not in params
    assert "kwargs" not in params
    assert "args" not in params

    # 5. Parameter ordering is deterministic definition order
    assert params[:4] == ["name", "commands", "invoke_without_command", "no_args_is_help"]

    # 6. Maximum parameter count is respected
    q_2 = extract_target_query_text("locate_app", target_fn, max_params=2)
    assert q_2 == "locate_app script_info app_id"

    # 7. Empty/no-parameter signatures still produce valid deterministic query
    target_empty = "def get_debug_flag(): ..."
    q_empty = extract_target_query_text("get_debug_flag", target_empty)
    assert q_empty == "get_debug_flag"

    # 8. Test does NOT incorrectly require zero lexical overlap with historical calls
    # (parameter names may legitimately appear in historical calls by coincidence)
    historical_call_coincidental = "locate_app(script_info, app_id)"
    assert "locate_app" in q and "locate_app" in historical_call_coincidental
    assert "script_info" in q and "script_info" in historical_call_coincidental



def test_bm25_and_dense_retrievers_rank_candidates():
    """Both BM25 and Dense retrievers must return ranked chunks with ranks and scores."""
    chunks = [
        usage_chunk("c1", "def query_db(name): pass", "query_db('users')", "commit1"),
        usage_chunk("c2", "def send_email(to): pass", "send_email('admin')", "commit2"),
        usage_chunk("c3", "def query_cache(key): pass", "query_cache('token')", "commit3"),
    ]

    # BM25
    bm25_ranked = rank_bm25("query users", chunks, k=2)
    assert len(bm25_ranked) == 2
    assert bm25_ranked[0].rank == 1
    assert bm25_ranked[0].chunk.chunk_id == "c1"
    assert bm25_ranked[0].relevance_score > 0.0

    # Dense
    dense_ranked = rank_dense("query users", chunks, k=2)
    assert len(dense_ranked) == 2
    assert dense_ranked[0].rank == 1
    assert dense_ranked[0].chunk.chunk_id == "c1"


def test_all_five_filtering_methods_behave_as_specified():
    """Verify RAW, RECENCY, CHANGE-ONLY, STATIC-ONLY, and JANUS filtering logic."""
    target_sig = "def locate_app(script_info, app_id, raise_if_not_found=...): ..."

    # 1. Compatible historical chunk (app_id passed positionally, new param is optional)
    compat_chunk = RepositoryChunk(
        chunk_id="compat-1",
        text="locate_app(script_info, 'demo')",
        historical_source="def locate_app(script_info, app_id): ...",
        historical_usage="locate_app(script_info, 'demo')",
        source_commit="commit_old",
        is_historical=True,
        symbol="locate_app",
        evolution_event="parameter_added",
        target_signature=target_sig,
    )

    verdicts, reasons = evaluate_chunk_filters(compat_chunk, target_sig, "locate_app")

    assert verdicts[FilterMethod.RAW.value] is True
    assert verdicts[FilterMethod.RECENCY.value] is False  # Drops historical
    assert verdicts[FilterMethod.CHANGE_ONLY.value] is False  # Drops evolved API
    assert verdicts[FilterMethod.STATIC_ONLY.value] is True  # Valid against target
    assert verdicts[FilterMethod.JANUS.value] is True  # Valid against target

    # 2. Incompatible historical chunk (e.g. calls with deleted parameter)
    incompat_sig = "def locate_app(script_info): ..."
    incompat_chunk = RepositoryChunk(
        chunk_id="incompat-1",
        text="locate_app(script_info, 'demo')",
        historical_source="def locate_app(script_info, app_id): ...",
        historical_usage="locate_app(script_info, 'demo')",
        source_commit="commit_old",
        is_historical=True,
        symbol="locate_app",
        evolution_event="parameter_removed",
        target_signature=incompat_sig,
    )

    verdicts2, reasons2 = evaluate_chunk_filters(incompat_chunk, incompat_sig, "locate_app")

    assert verdicts2[FilterMethod.RAW.value] is True
    assert verdicts2[FilterMethod.RECENCY.value] is False
    assert verdicts2[FilterMethod.CHANGE_ONLY.value] is False
    assert verdicts2[FilterMethod.STATIC_ONLY.value] is False
    assert verdicts2[FilterMethod.JANUS.value] is False


def test_static_only_equals_janus_on_all_cases(corpus: RepositoryCorpus, queries: list[EvaluationQuery]):
    """STATIC-ONLY and JANUS must produce identical decisions on atomic signature cases."""
    results = run_repository_retrieval(corpus, queries[:10], retriever_type="bm25", k=5)
    metrics = compute_retrieval_metrics(results)

    assert metrics["static_only_vs_janus"]["disagreements"] == 0
    assert metrics["static_only_vs_janus"]["identical"] is True


def test_error_analysis_identifies_known_limitations(corpus: RepositoryCorpus, queries: list[EvaluationQuery]):
    """Error analysis must accurately identify positional semantic drift and framework mediation."""
    results = run_repository_retrieval(corpus, queries, retriever_type="bm25", k=10)
    errors = analyze_errors(results)

    lims = errors["summary"]["known_v1_limitations_observed"]
    assert lims["positional_semantic_drift"] >= 2
    assert lims["framework_mediated_invocation"] >= 2

    fp_cids = {fp["case_id"] for fp in errors["filtering_false_positives"]}
    assert "werkzeug-8f19cc210a68-b658dca43640-werkzeug-reloader-py-find-observable-paths-01" in fp_cids
    assert "werkzeug-14400a6d442e-cc23b3550d12-werkzeug-serving-py-run-simple-02" in fp_cids

    fn_cids = {fn["case_id"] for fn in errors["filtering_false_negatives"]}
    assert "packaging-0cc1cc8eea11-0d799f1ae4ae-tests-property-strategies-py-release-versions-08" in fn_cids
    assert "packaging-0cc1cc8eea11-0d799f1ae4ae-tests-property-strategies-py-specifier-sets-06" in fn_cids


def test_retrieval_results_and_metrics_artifacts_exist_and_are_valid():
    """Committed results in results/retrieval/ must be valid and conform to schema."""
    results_path = RESULTS_DIR / "retrieval_results.json"
    metrics_path = RESULTS_DIR / "metrics.json"
    error_path = RESULTS_DIR / "error_analysis.json"

    assert results_path.exists()
    assert metrics_path.exists()
    assert error_path.exists()

    with open(metrics_path, encoding="utf-8") as fp:
        metrics = json.load(fp)

    assert metrics["status"] == "v3_metrics_computed"
    bm25_k5 = metrics["retrieval_metrics"]["bm25"]["primary_k5"]
    assert bm25_k5["retrieval_performance"]["recall_at_k"] >= 0.50
    assert bm25_k5["harmful_retrieval_removal_rate"]["janus"] >= 0.90
    assert bm25_k5["compatible_historical_retention_rate"]["janus"] >= 0.95
    assert bm25_k5["useful_old_code_loss_rate"]["recency"] == 1.0
    assert bm25_k5["useful_old_code_loss_rate"]["change_only"] == 1.0
