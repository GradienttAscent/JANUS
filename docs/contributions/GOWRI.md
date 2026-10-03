# Gowri Handoff

## WHAT I IMPLEMENTED

V1 core evolution, AST call compatibility, compatibility scoring, controlled and curated-real benchmarks, and a minimal end-to-end BM25 compatibility gate.

## FILES I ADDED/MODIFIED

`janus/evolution/signatures.py`, `janus/evolution/events.py`, `janus/analysis/ast_parser.py`, `janus/analysis/calls.py`, `janus/analysis/compatibility.py`, `janus/scoring/engine.py`, `janus/retrieval/chunker.py`, `janus/retrieval/bm25.py`, `janus/retrieval/gate.py`, benchmark cases, core evaluators, result artifacts, and V1 tests.
## HOW TO RUN IT

Run `python -m pytest`, `python -m experiments.core.evaluate`, `python -m experiments.core.evaluate_real`, and `python -m experiments.core.retrieval_pilot`.
## EXPERIMENT PERFORMED

Compared CHANGE-ONLY, STATIC-ONLY, and JANUS CORE on 25 controlled and 10 curated-real atomic cases. The retrieval demo ranks top-k source snippets, validates their calls against the target API, and emits raw and filtered context.
## RESULTS

Controlled CHANGE-ONLY: accuracy 0.6400, precision 1.0000, recall 0.3077, F1 0.4706, false-drop rate 0.6923, false-keep rate 0.0000.

STATIC-ONLY and JANUS CORE were identical on all tested atomic cases: accuracy, precision, recall, and F1 1.0000; false-drop and false-keep rates 0.0000.

The five-scenario retrieval pilot had incompatible@3 of 5/15 before JANUS and 0/15 after, 100% compatible historical retention, and 100% harmful retrieval removal. CHANGE-ONLY retained only current alternatives, while STATIC-ONLY equaled JANUS.
## KNOWN LIMITATIONS

V1 supports direct or dotted calls with statically visible arguments and function signatures. It does not resolve aliases, overloads, decorators, runtime dispatch, or `*args`/`**kwargs` call expansions. The retrieval pilot uses five hand-curated three-chunk corpora; its real incompatible evidence comes from one independent urllib3 evolution event.
## NEXT VERSION CAN ASSUME

V1 emits `CompatibilityResult` with KEEP or DROP, evolution event names, signature/call evidence, BM25 rank, and filtered context. V2 can add repository-history mining without changing the frozen model contract.
