# Developer Tool Demonstration

## Implemented backend walkthrough

1. A developer asks for historical context around an API. `rank_bm25(query,chunks,k)` ranks lexical chunks.
2. `assess_candidate()` / `assess_compatibility()` parse the historical call and current target signature.
3. If an explicit move/alias/wrapper/re-export identity is available, `compose_case()` maps target source then rebinds.
4. Output is compatible, incompatible, unsupported, or abstain evidence. Compatible historical context can be retained; unknown cases remain visible.

Example executable evaluation: `python experiments/retrieval/evaluate_repository_retrieval.py`. Input/output schemas are `EvaluationQuery`, `CodeChunk`, and `QueryRetrievalResult` in `janus/retrieval/evaluate.py`; this is an evaluation workflow, not an IDE service.

## Proposed IDE architecture

`VS Code extension -> local JANUS service -> revision/cache resolver -> BM25 index -> static/lineage gate -> coding-assistant context panel`. Cache parsed ASTs/signatures by `(repo, SHA, path)`; cache Git lineage edges by commit pair. Display DROP only for a resolvable incompatible call; display “uncertain” for abstain/unsupported. Do not silently suppress uncertainty.

Constraints: Git history and target source must be available; static analysis is Python-focused; large repositories need incremental indexes. The generation evaluator is not a security sandbox; production must isolate untrusted repositories, restrict subprocess/network access, and avoid sending proprietary code to external models without consent.
