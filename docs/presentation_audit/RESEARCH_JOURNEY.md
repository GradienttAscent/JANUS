# Research Journey

1. **V1, 2026-10-03.** Motivation: lexical historical relevance can return broken calls. Implemented AST call extraction/signature binding and BM25 gate (`63777af`). Controlled evidence showed binding behavior; limitation: no semantics or symbol resolution.
2. **V2.** Git mining was added to find API changes and historical usages across nine pinned repositories (`006118f`--`5a53a7c`). It produced scale/provenance, but its labels are JANUS pseudo-labels; the later audit protocol invalidated independent-accuracy use.
3. **V3.** Repository retrieval added BM25/dense ranking and static candidate gating (`39d6bb6`, `bbd620a`). Exact-target correction made evaluation narrower. Retrieval target-slot metrics exist, but their audit labels are invalid and non-target labels are absent.
4. **V4.** Prompting/evaluation plumbing and a Gemini/mock pilot were introduced (`ce1320e`). No committed execution outcomes establish generation benefit.
5. **V5.** Structural lineage handled explicit moves, wrappers, aliases, and re-exports (`0256900`, `de5c7c5`). It improved decision coverage to 1,260/1,325, not correctness. Runtime yield exposed environment/dynamic limits.
6. **Conference audits.** Baselines, source/Git audit, heldout/capability fixtures, and blinded-review preparation made evidence limits explicit (`f02ffca`, `939f75b`, `bfc7b0c`).
7. **ML extension (uncommitted).** CPU PyTorch features/classifiers and controlled studies were added. They demonstrate implementation/mechanisms, but no real independently labelled ML study exists. New retrieval fusion is also controlled and saturated.

The defensible thesis is therefore: JANUS implements provenance-aware static compatibility filtering for historical code; it has controlled and coverage evidence, but not independent broad behavioral or ML-generalization validation.
