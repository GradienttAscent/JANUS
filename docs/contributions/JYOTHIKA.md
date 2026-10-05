# Jyothika Handoff: V3 Repository Retrieval

## Scope

V3 provides a repository-history retrieval evaluation over the V2 mined corpus.
Each query is built from the frozen audit target state only: its repository,
file path, callable symbol, and up to four target-signature parameter names.
Historical calls are never used to construct query text.

The retriever searches only historical candidates with the same `(repository,
file path, symbol)` identity as the query. Every returned candidate is assessed
against that query's target definition using the existing V1 static signature
validator. A candidate from another API is not eligible for retrieval or
compatibility assessment.

## Implemented Components

- `janus/retrieval/corpus.py` loads and validates the V2 corpus against
  `results/mining/v3_handoff.json`, retaining source and target provenance.
- `janus/retrieval/dense.py` supplies a deterministic, dependency-free dense
  baseline with fixed projection and deterministic tie-breaking.
- `janus/retrieval/evaluate.py` builds audit queries, enforces exact target API
  retrieval, records compatibility outcomes, and computes target-only metrics.
- `experiments/retrieval/evaluate_repository_retrieval.py` regenerates
  self-describing JSON artifacts with SHA-256 hashes for every frozen input.

## Compatibility Contract

V3 supports one compatibility mode: `v1_static_signature`. It reports one of
`compatible`, `incompatible`, `unsupported`, or `analysis_error` for each
candidate. `analysis_error` is operational evidence, not an incompatibility
label, and is counted separately from filtering results.

V3 does not implement a distinct full compatibility or evolution-aware decision
path. Evolution metadata is preserved as provenance only. The existing V1
STATIC-ONLY behavior and contracts are unchanged.

## Evaluation Contract

The frozen 100-case human audit labels only the target historical case for each
query. Consequently, filtering metrics are computed only when that target was
retrieved; unlabelled non-target candidates are never treated as independent
ground truth. Metrics exclude unsupported and analysis-error outcomes from
compatibility-quality denominators and state their scope in `metrics.json`.

The generated artifacts include query and candidate identities, target and
source provenance, rank, score, compatibility mode/status/reason, historical
source and usage, and an input manifest. They are machine-readable evaluation
records, not a direct V4 context-consumption API.

## Run

```powershell
python -m pytest
python experiments/retrieval/evaluate_repository_retrieval.py
```

Use `--out-dir` to write regenerated artifacts elsewhere. The committed
artifacts in `results/retrieval/` were generated from the frozen V2 inputs and
can be reproduced by the command above.

## Limitations

- V1 static validation does not resolve runtime dispatch, decorators, aliases,
  semantic positional-parameter drift, or variadic call expansion.
- The benchmark measures retrieval of a known audited historical target under
  an exact API identity. It does not establish general Code RAG effectiveness.
- Non-target retrieved candidates have no independent compatibility labels.
