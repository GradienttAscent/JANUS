# JANUS

JANUS studies compatibility-aware Code RAG under software evolution. It checks
whether code retrieved from a historical revision remains compatible with the
current repository; compatibility is not equivalent to recency or change.

## Cumulative Architecture

- V1: Core evolution signatures, static call compatibility, controlled/real benchmarks, and a minimal BM25 retrieval gate.
- V2: Git-history mining and mined compatibility cases.
- V3: Sparse and deterministic dense retrieval evaluated with V1 static-signature filtering.
- V4: Generation evaluation using compatible retrieval evidence.
- V5: Structural evolution analysis for imports, moves, and compound changes.

## Development Rule

`main` is always submission-ready. Work is integrated only when it is runnable,
documented, and verified.

## Quick Start

```powershell
python -m pytest
```

## V2 Mining And Preliminary Audit

V2 mines real Python API evolution and historical call sites across nine mature
repositories. The committed run covers 15,387 commits, 700 usable evolution
events, and 2,269 mined historical usages. Of these, 172 are unsupported
variadic cases; the remaining mined labels are JANUS V1 STATIC-ONLY
pseudo-labels, not independent ground truth.

The historical 100-case audit is preliminary, not independent human ground
truth: its finalization code derived most labels from JANUS predictions and
asserted expected totals. It cannot support accuracy or prevalence claims. A
new prediction-blinded package is in `results/validation/`; see
`docs/ANNOTATION_PROTOCOL.md` and `docs/PUBLICATION_VALIDATION_PROTOCOL.md`.

## Known Limitations

Only module-level functions and classes with a direct `__init__` are mined, and
only statically resolvable in-repo Python call sites. `**kwargs`/`*args` call
expansions are scored conservatively, event prevalence is capped at 8 usages per
event, and harness files such as `noxfile.py` and `conftest.py` are included as
call sites.

## V3 Retrieval Evaluation

V3 evaluates retrieval only within the exact `(repository, file path, symbol)`
target API identified by each frozen audit case. It uses the existing V1 static
signature validator; it does not provide a distinct full compatibility decision
mode. Target-only human-label metrics, candidate provenance, compatibility
status, and SHA-256 hashes of frozen inputs are recorded in
`results/retrieval/`. Regenerate them with:

```powershell
python experiments/retrieval/evaluate_repository_retrieval.py
```

See `docs/contributions/JYOTHIKA.md` for the evaluation and artifact contract.

## Validated V1

V1 assesses a historical Python call against a target signature, returning a
KEEP or DROP decision with static evidence and signature-evolution events. The
reproducible retrieval demo is:

```powershell
python -m experiments.core.retrieval_pilot
```

It prints and writes the end-to-end path: query, BM25 top-k historical/current
snippets, compatibility verdict and reason, then the filtered context. The
five-scenario pilot reports 5 incompatible results in 15 retrieved slots before
filtering and 0 after filtering. It retains all 5 compatible historical chunks
and removes all 5 harmful chunks.

CHANGE-ONLY drops compatible historical code whenever its API changed. On the
tested atomic signature cases, STATIC-ONLY and JANUS produce identical KEEP/DROP
decisions; evolution events currently provide evidence, not a measured decision
advantage. Real retrieval evidence includes only one independent incompatible
evolution event, so it is not repository-scale evidence.
