# JANUS

JANUS studies compatibility-aware Code RAG under software evolution. It checks
whether code retrieved from a historical revision remains compatible with the
current repository; compatibility is not equivalent to recency or change.

## Cumulative Architecture

- V1: Core evolution signatures, static call compatibility, controlled/real benchmarks, and a minimal BM25 retrieval gate.
- V2: Git-history mining and mined compatibility cases.
- V3: Sparse and dense retrieval with compatibility-aware ranking.
- V4: Generation evaluation using compatible retrieval evidence.
- V5: Structural evolution analysis for imports, moves, and compound changes.

## Development Rule

`main` is always submission-ready. Work is integrated only when it is runnable,
documented, and verified.

## Quick Start

```powershell
python -m pytest
```

## Validated V2 Real Prevalence

V2 mines real Python API evolution and the real historical call sites of the
changed APIs across nine mature repositories, then scores each mined call with
the V1 static engine. The committed run covers 15,387 commits, 700 usable
evolution events, and 2,269 mined historical usages: 1,779 (78.4%) of those
usages remain statically compatible with the new signature and 490 (21.6%) do
not, and 72 events have mixed outcomes across their usages.

CHANGE-ONLY drops compatible historical code whenever its API changed; on the
mined dataset that is 1,779 disagreements in one direction and 0 in the other.
These are counted disagreements on mined records, not a measured accuracy
advantage: mined labels are JANUS STATIC-ONLY verdicts, not independent ground
truth. See `docs/contributions/SHIVHA.md` for the protocol, verification, and
limitations.

## Known Limitations

Only module-level functions and classes with a direct `__init__` are mined, and
only statically resolvable in-repo Python call sites. `**kwargs`/`*args` call
expansions are scored conservatively, event prevalence is capped at 8 usages per
event, and harness files such as `noxfile.py` and `conftest.py` are included as
call sites.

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
