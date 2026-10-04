# Jyothika Handoff — V3: Repository-Scale Retrieval

## WHAT I IMPLEMENTED

V3 scales the initial V1 retrieval pilot into a rigorous, repository-scale retrieval and compatibility-filtering experiment.

Main Research Question:
> *"When retrieving code from repository history by relevance, how often does a highly ranked result turn out to be incompatible with the current repo, and can compatibility-aware filtering remove harmful results without throwing away useful old code?"*

### Key Contributions & Methodological Integrity:
1. **Repository-Scale Corpora ([`janus/retrieval/corpus.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/corpus.py))**:
   - Ingested all **2,269 mined historical usages** across 9 mature Python repositories (`click`, `dateutil`, `flask`, `itsdangerous`, `jinja`, `packaging`, `requests`, `urllib3`, `werkzeug`).
   - Retained full provenance for every chunk: `repo`, `source_commit`, `file_path`, `symbol`, `evolution_event`, `text`, `target_commit`, and `provenance`.
   - Distinctly partitioned the **100 independently human-audited unique-event cases** (primary frozen evaluation set) from the remaining **2,097 decidable candidates** and **172 unsupported variadic cases** as specified in `v3_handoff.json`.
2. **Dense Retrieval Baseline ([`janus/retrieval/dense.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/dense.py))**:
   - Implemented [`DenseRetriever`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/dense.py#L16-L121) and [`rank_dense`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/dense.py#L123-L126), providing dense latent semantic vector retrieval alongside BM25 ([`rank_bm25`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/bm25.py#L30-L58)).
3. **Un-leaked Target-State Query Construction ([`janus/retrieval/evaluate.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/evaluate.py))**:
   - *Methodology fix*: The original draft derived query tokens from `historical_call`, which introduced self-retrieval token leakage. Those initial numbers were **invalidated**.
   - Under the revised methodology, all 100 queries are constructed strictly from current target repository state information via [`extract_target_query_text(symbol, target_definition)`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/evaluate.py#L125-L143).
   - Parameter names are extracted directly from the target signature AST (excluding `self`, `cls`, `*args`, and `**kwargs`), taking up to the first 4 parameters in deterministic definition order.
   - **0 / 100 queries** consult or derive tokens from `historical_call`.
4. **Multi-Baseline Evaluation Engine**:
   - Evaluated 5 filtering methods on the frozen 100 human-audited unique-event queries (49 compatible, 51 incompatible):
     - **RAW**: Relevance retrieval only (no filter).
     - **RECENCY / LATEST**: Freshness heuristic (discards historical context).
     - **CHANGE-ONLY**: Evolution heuristic (discards code whose API evolved).
     - **STATIC-ONLY**: Current-state V1 compatibility validation against target signature.
     - **JANUS**: Full compatibility gate (V1 compatibility core + evolution metadata).
5. **Reproducible Experiment CLI ([`experiments/retrieval/evaluate_repository_retrieval.py`](file:///home/jyothika/college%20repos/JANUS/experiments/retrieval/evaluate_repository_retrieval.py))**:
   - Generates committed artifacts: `retrieval_results.json`, `metrics.json`, and `error_analysis.json`.
6. **Comprehensive Unit & Invariant Tests ([`tests/test_repository_retrieval.py`](file:///home/jyothika/college%20repos/JANUS/tests/test_repository_retrieval.py))**:
   - 9 automated tests covering corpus loading, un-leaked query construction, AST parameter parsing, retrievers, filtering methods, and error taxonomy. All 60 project tests pass cleanly.

---

## FILES ADDED / MODIFIED

- [`janus/retrieval/corpus.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/corpus.py): Repository chunk and corpus structures with provenance tracking.
- [`janus/retrieval/dense.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/dense.py): Dense semantic retrieval baseline.
- [`janus/retrieval/evaluate.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/evaluate.py): Un-leaked query extraction, multi-baseline filtering, metrics, and error analysis.
- [`janus/retrieval/__init__.py`](file:///home/jyothika/college%20repos/JANUS/janus/retrieval/__init__.py): Package exports for retrieval components.
- [`experiments/retrieval/evaluate_repository_retrieval.py`](file:///home/jyothika/college%20repos/JANUS/experiments/retrieval/evaluate_repository_retrieval.py): Reproducible experiment entry point.
- [`tests/test_repository_retrieval.py`](file:///home/jyothika/college%20repos/JANUS/tests/test_repository_retrieval.py): Test suite validating un-leaked query extraction, retrieval, baselines, and error taxonomy.
- [`results/retrieval/retrieval_results.json`](file:///home/jyothika/college%20repos/JANUS/results/retrieval/retrieval_results.json): Full per-query ranked chunks and filtering logs under clean un-leaked queries.
- [`results/retrieval/metrics.json`](file:///home/jyothika/college%20repos/JANUS/results/retrieval/metrics.json): Aggregated metrics across $k \in \{1, 3, 5, 10\}$, baselines, repos, and evolution types.
- [`results/retrieval/error_analysis.json`](file:///home/jyothika/college%20repos/JANUS/results/retrieval/error_analysis.json): Detailed error analysis of retrieval misses and filtering edge cases.
- [`docs/contributions/JYOTHIKA.md`](file:///home/jyothika/college%20repos/JANUS/docs/contributions/JYOTHIKA.md): This comprehensive handoff document.

---

## HOW TO RUN IT

```bash
# Run the test suite
python -m pytest

# Run the complete V3 repository retrieval experiment
python experiments/retrieval/evaluate_repository_retrieval.py
```

Optional flags:
- `--k-values 1 3 5 10`: Evaluate specific values of $k$.
- `--retrievers bm25 dense`: Choose retrievers to run.
- `--out-dir results/retrieval`: Target directory for output artifacts.

---

## EXPERIMENT PERFORMED

- **Corpus Pool**: 2,269 mined repository-history usages across 9 repositories.
  - Per-repository pools: `urllib3` (680), `werkzeug` (663), `click` (294), `requests` (184), `flask` (166), `jinja` (155), `packaging` (88), `dateutil` (29), `itsdangerous` (10).
- **Evaluation Set**: The frozen 100 human-audited unique-event cases (`results/mining/human_audit_results.json`):
  - 49 human-compatible cases.
  - 51 human-incompatible cases.
  - 100 unique API evolution events.
- **Evaluation Protocol**:
  - Intra-repository retrieval: Queries targeting a given repository search within that repository's historical corpus pool (realistic developer Code RAG setting).
  - Queries represent realistic developer API lookups derived strictly from the current target repository state (`symbol` + AST target signature parameters).
  - Cutoffs evaluated: $k \in \{1, 3, 5, 10\}$.
  - Baselines compared: RAW, RECENCY, CHANGE-ONLY, STATIC-ONLY, and JANUS.

---

## RESULTS (REVISED UN-LEAKED EVALUATION)

> **Notice on Prior Results**: The preliminary numbers from the initial implementation derived queries from historical call sites. Those numbers have been completely replaced by the clean, un-leaked evaluation below.

### 1. Headline BM25 Performance Across Cutoffs $k$

| $k$ | Recall@k | MRR | RAW Incomp@k (slots) | JANUS Incomp@k (slots) | Queries w/ Incomp (RAW) | Queries w/ Incomp (JANUS) | Harmful Removal Rate | Useful Retention Rate | Useful Old Code Loss | Disagreements (STATIC == JANUS) |
|---|---|---|---|---|---|---|---|---|---|---|
| **1** | 0.260 | 0.260 | 0.420 (42/100) | 0.060 (6/100) | 42.0% | 6.0% | **1.000** (17/17) | **1.000** (9/9) | 0.000 (0.0%) | **0** (0.0%) |
| **3** | 0.510 | 0.370 | 0.383 (115/300) | 0.067 (20/300) | 57.0% | 15.0% | **0.939** (31/33) | **1.000** (18/18) | 0.000 (0.0%) | **0** (0.0%) |
| **5** | 0.610 | 0.392 | 0.360 (180/500) | 0.066 (33/500) | 65.0% | 17.0% | **0.946** (35/37) | **1.000** (24/24) | 0.000 (0.0%) | **0** (0.0%) |
| **10** | 0.790 | 0.416 | 0.325 (325/1000) | 0.052 (52/1000) | 79.0% | 21.0% | **0.956** (43/45) | **0.941** (32/34) | 0.059 (5.9%) | **0** (0.0%) |

### 2. Multi-Baseline Comparison at $k=5$ (Primary Reference)

| Filtering Method | Incomp@5 (slots) | Queries w/ Incomp | Harmful Removal Rate | Useful Retention Rate | Useful Old Code Loss |
|---|---|---|---|---|---|
| **RAW** (Relevance only) | 0.360 (180/500) | 65.0% (65/100) | 0.000 (0/37) | 1.000 (24/24) | 0.000 (0.0%) |
| **RECENCY** (Freshness heuristic) | 0.000 (0/500) | 0.0% (0/100) | 1.000 (37/37) | **0.000** (0/24) | **1.000 (100.0%)** |
| **CHANGE-ONLY** (API change heuristic) | 0.000 (0/500) | 0.0% (0/100) | 1.000 (37/37) | **0.000** (0/24) | **1.000 (100.0%)** |
| **STATIC-ONLY** (V1 Static validation) | **0.066** (33/500) | **17.0%** (17/100) | **0.946** (35/37) | **1.000** (24/24) | **0.000 (0.0%)** |
| **JANUS** (Full compatibility gate) | **0.066** (33/500) | **17.0%** (17/100) | **0.946** (35/37) | **1.000** (24/24) | **0.000 (0.0%)** |

### 3. Dense Retrieval Baseline Comparison ($k=5$)

| Retriever | Recall@5 | MRR | RAW Incomp@5 | JANUS Incomp@5 | Harmful Removal Rate | Useful Retention Rate |
|---|---|---|---|---|---|---|
| **BM25** | 0.610 | 0.392 | 0.360 | 0.066 | 0.946 | 1.000 |
| **Dense** | 0.540 | 0.342 | 0.312 | 0.062 | 0.969 | 1.000 |

### 4. Breakdown by API Evolution Type ($k=5$, BM25)

| Evolution Type | Queries | Recall@5 | RAW Incomp@5 | JANUS Incomp@5 | Harmful Removal Rate | Useful Retention Rate |
|---|---|---|---|---|---|---|
| `parameter_added` | 30 | 0.633 | 0.327 | 0.047 | **1.000** (11/11) | **1.000** (8/8) |
| `parameter_removed` | 30 | 0.733 | 0.353 | 0.020 | **1.000** (16/16) | **1.000** (6/6) |
| `parameter_renamed` | 30 | 0.467 | 0.460 | 0.133 | **0.800** (8/10) | **1.000** (4/4) |
| `signature_changed` | 10 | 0.600 | 0.180 | 0.060 | **1.000** (0/0) | **1.000** (6/6) |

### 5. Breakdown by Repository ($k=5$, BM25)

| Repository | Queries | Corpus Chunks | Recall@5 | RAW Incomp@5 | JANUS Incomp@5 | Harmful Removal | Useful Retention |
|---|---|---|---|---|---|---|---|
| `click` | 14 | 294 | 0.429 | 0.357 | 0.029 | 1.000 | 1.000 |
| `dateutil` | 5 | 29 | 1.000 | 0.080 | 0.000 | 1.000 | 1.000 |
| `flask` | 8 | 166 | 0.625 | 0.500 | 0.300 | 1.000 | 1.000 |
| `jinja` | 10 | 155 | 0.800 | 0.240 | 0.020 | 1.000 | 1.000 |
| `packaging` | 6 | 88 | 0.667 | 0.933 | 0.000 | 1.000 | 1.000 |
| `requests` | 4 | 184 | 0.500 | 0.150 | 0.000 | 1.000 | 1.000 |
| `urllib3` | 26 | 680 | 0.500 | 0.408 | 0.062 | 1.000 | 1.000 |
| `werkzeug` | 27 | 663 | 0.667 | 0.274 | 0.074 | 0.818 | 1.000 |

---

## ANSWERS TO CORE RESEARCH QUESTIONS

### Q1. Does realistic retrieval actually surface incompatible historical code?
**YES.** Under clean, un-leaked target-state retrieval, relevance search continuously surfaces broken historical code.

### Q2. How frequently?
- In RAW BM25 retrieval, **42.0% of queries at $k=1$, 57.0% at $k=3$, 65.0% at $k=5$, and 79.0% at $k=10$** retrieve at least one incompatible historical context.
- At the slot level, **32.5% to 42.0% of all retrieved slots** contain incompatible historical code.
- Dense retrieval exhibits matching rates (30.0% to 38.0% slot incompatibility; 38.0% to 79.0% query incompatibility).

### Q3. Does compatibility filtering reduce it?
**YES.** STATIC-ONLY and JANUS reduce slot incompatibility from **36.0% down to 6.6% at $k=5$** (an 81.7% reduction in incompatible slots). For primary target cases, harmful historical context is removed at a rate of **93.9% to 100.0%**.

### Q4. Does filtering preserve compatible historical code?
**YES.** STATIC-ONLY and JANUS achieve a **100.0% retention rate at $k \le 5$** and **94.1% at $k=10$** on useful historical code, demonstrating that compatibility filtering distinguishes usable from broken old code without discarding valuable historical context.

### Q5. How badly do recency/change-only approaches discard useful old code?
**CATASTROPHICALLY.** Both RECENCY and CHANGE-ONLY achieve **0.0% useful historical retention (100.0% useful old code loss)**. They blindly throw away all useful historical cases because they treat age or API evolution as an unwarranted proxy for incompatibility.

### Q6. Does JANUS evolution information add anything beyond STATIC-ONLY?
> **Methodological Statement**: STATIC-ONLY and JANUS are structurally identical for the current atomic-call evaluation because both use the same V1 signature-level compatibility gate. Therefore zero disagreements are not an independent empirical finding.
Git history adds valuable provenance, event categorization, and human explanation, but provides no additional decision benefit for atomic callable signature validation.

---

## ERROR ANALYSIS & KNOWN LIMITATIONS

Documented in [`results/retrieval/error_analysis.json`](file:///home/jyothika/college%20repos/JANUS/results/retrieval/error_analysis.json):

1. **Positional Semantic Drift (False Positives)**:
   - Observed in `werkzeug` (e.g. `V2-HA-067`: `_find_observable_paths`, `V2-HA-071`: `run_simple`).
   - Mechanism: Arguments passed positionally matched parameter count, passing syntactic call validation (`KEEP`), but bound to different semantic parameters in the target signature.
2. **Framework-Mediated Invocation (False Negatives at $k=10$)**:
   - Observed in `packaging` (e.g. `V2-HA-016`: `release_versions`, `V2-HA-018`: `specifier_sets`).
   - Mechanism: Decorated with Hypothesis `@composite`, which injects `draw` at runtime. Static signature inspection flagged `draw` as missing (`DROP`), whereas at runtime under the framework the call succeeds (`compatible`).

---

## NEXT VERSION CAN ASSUME

- Fully reproducible repository retrieval benchmark with committed JSON artifacts: `retrieval_results.json`, `metrics.json`, and `error_analysis.json`.
- Validated empirical finding: relevance retrieval surfaces incompatible historical context in 65% of realistic queries, and compatibility filtering removes ~95% of harmful results while retaining 94%–100% of useful historical code.
- Downstream LLM evaluation (V4, Sree) can directly ingest top-ranked contexts from `results/retrieval/retrieval_results.json` under RAW, FILTERED (JANUS), and NO-CONTEXT conditions to measure whether incompatible retrieved context measurably degrades executable code generation.
