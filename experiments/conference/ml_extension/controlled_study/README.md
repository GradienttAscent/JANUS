# Controlled Synthetic Reranking Study

This is a **CONTROLLED SYNTHETIC EXPERIMENT**, not real-world validation.

`run.py` constructs disjoint source-generation templates for train (`process`, `dispatch`, `normalize`), validation (`assemble`), and test (`resolve`). Each query has compatible, incompatible, and ambiguous API-evolution candidates. The explicit `compatibility_specification` labels candidates before any JANUS, baseline, or model evaluation. Ambiguous candidates are excluded from BCE and pairwise losses but remain in ranking/abstention reporting.

The two-branch reranker has an AST/signature/lineage branch (16 features) and a BM25/query-candidate relevance branch (3 features). It jointly optimizes `BCEWithLogitsLoss` and a within-query compatible-over-incompatible hinge ranking loss using AdamW. Logistic regression, raw BM25, and a conservative source-only static signature-binding baseline are evaluated on the same test candidates. The static baseline abstains on starred/dynamic calls; it does not access the controlled label specification.

Run from the repository root:

```powershell
python -m experiments.conference.ml_extension.controlled_study.run
python -m pytest -q tests/test_ml_controlled_study.py
```

Generated artifacts: `controlled_dataset.json`, `metrics.json`, `results_table.csv`, `loss_curves.csv`, `loss_curves.svg`, and `two_branch_joint.pt`.
