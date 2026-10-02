# JANUS

JANUS studies compatibility-aware Code RAG under software evolution. It checks
whether code retrieved from a historical revision remains compatible with the
current repository; compatibility is not equivalent to recency or change.

## Cumulative Architecture

- V1: Core evolution signatures, analysis, scoring, and controlled benchmarks.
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
