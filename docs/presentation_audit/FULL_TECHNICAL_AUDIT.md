# JANUS Forensic Technical Audit

Audit date: 2026-10-22. Scope: source, committed artifacts, Git history, tests, and uncommitted ML worktree additions. Source and executable artifacts take precedence over claims.

## Status

| Area | Status | Evidence boundary |
|---|---|---|
| V1 AST call binding | IMPLEMENTED, TESTED | `janus/analysis/compatibility.py:19-58` |
| V2 Git mining | IMPLEMENTED, TESTED | `janus/evolution/git_miner.py` |
| V3 exact-target retrieval | IMPLEMENTED; independent correctness INVALIDATED | `janus/retrieval/evaluate.py:132-268` |
| V4 generation | PARTIAL / mock pilot | `experiments/generation/run_generation.py:65-86` |
| V5 lineage composition | IMPLEMENTED; coverage VALIDATED | `janus/structural/composition.py:21-85` |
| PyTorch ML | IMPLEMENTED in uncommitted worktree; controlled-only | `experiments/conference/ml_extension/` |

## Module map and dependencies

`analysis -> evolution.signatures -> scoring.engine`; `evolution.git_miner -> scoring.engine`; `retrieval.{corpus,bm25,dense,gate,evaluate} -> scoring.engine`; `structural.{lineage,git_lineage,composition} -> analysis/evolution`; `generation -> retrieval contexts`. ML imports feature extraction and PyTorch but is not committed at `HEAD`.

Entrypoints: `python -m experiments.core.evaluate`, `python -m experiments.core.evaluate_real`, `python -m experiments.core.retrieval_pilot`, `python experiments/retrieval/evaluate_repository_retrieval.py`; conference commands are in `experiments/conference/REPORT_REPRODUCIBILITY.md`. `pyproject.toml` collects `tests/`; it does not include experiment-local tests. Committed dependencies are only pytest; uncommitted dependency changes add PyTorch.

## Implemented technical core

`extract_call()` requires one syntactically matching call and resolves only `Name`/`Attribute` callees (`janus/analysis/calls.py:21-42`, `ast_parser.py:13-20`). `validate_call()` checks arity, positional-only, duplicate positional/keyword binding, accepted keywords, defaults, and required parameters. Call-site starred arguments and keyword expansions are unsupported, not semantically bound (`compatibility.py:19-58`). This is syntactic binding, not behavior, types, values, decorators, reflection, aliasing, control flow, or runtime dispatch.

The miner pins nine repositories/revisions (`git_miner.py:37-59`), traverses non-merge non-add/remove Python transitions, extracts module-level functions/classes with direct `__init__`, and heuristically scans at most 600 files and eight usages/event (`:338-429`, `:522-573`, `:824-892`). Its legacy `ground_truth_compatible` field is JANUS output (`:946-1024`), hence pseudo-label data, never independent training/evaluation labels.

BM25 is deterministic lexical retrieval (`k1=1.2`, `b=.75`) with ID tie-break (`janus/retrieval/bm25.py:25-58`). The dense option is seeded random lexical projection, not a pretrained code model (`dense.py:22-93`). V3 limits each candidate pool to an exact repository/file/symbol target (`evaluate.py:195-220`); non-target labels are unavailable.

V5 maps Git-renamed/source-forwarded identities then reuses V1 binding. It recognizes explicit aliases, single-return-call wrappers, and explicit re-exports; name similarity, dynamic forwarding, wildcard imports, cycles, and ambiguous mappings abstain (`git_lineage.py:81-162`, `composition.py:21-85`). `symbols.py`, `structural/moves.py`, `imports.py`, and `compound.py` are stubs.

## Invalidated and incomplete evidence

The 100-case historical audit was populated from JANUS predictions; `docs/PUBLICATION_VALIDATION_PROTOCOL.md:3-8` prohibits using it for accuracy/prevalence. V3 retrieval metrics therefore are operational target-slot outputs, not independent compatibility validation. V4 has prompt/evaluator plumbing, but its default model interface is a stub, the pilot uses mock output, and there is no committed execution-metric artifact. Runtime structural validation has only 4 evaluable compatible calls out of 50 and no incompatible execution.

## Git timeline

`23ba3c3`/`ea3a714` scaffold; `63777af` V1; `006118f`--`5a53a7c` V2; `0256900` V5; `39d6bb6`/`bbd620a` V3 and exact-target correction; `ce1320e` V4; `de5c7c5` frozen structural/runtime evidence; `f02ffca` E3 baselines; `939f75b` E5; `bfc7b0c` conference finalization. Branches include E3/E4/E5 and V4 history; `main` is `bfc7b0c`.

See the companion files for math, results, ML, literature, and presentation content.
