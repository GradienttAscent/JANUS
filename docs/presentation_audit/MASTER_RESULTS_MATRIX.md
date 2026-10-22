# Master Results Matrix

| Experiment | N / labels | Result | Validity |
|---|---|---|---|
| Core controlled | 25 source-authored | static/JANUS 25/25; change-only 16/25 | controlled only; `results/core/metrics.json` |
| Curated real core | 10 curated | static/JANUS 10/10 | small curated; `results/core/real_metrics.json` |
| Retrieval pilot | 5 scenarios/15 slots | harmful 5 -> 0 | controlled demo; `results/core/retrieval_pilot.json` |
| V2 mining | 9 repos; 2,269 usages | 1,779/490 pseudo labels | INVALID for independent accuracy; `results/mining/mining_report.json` |
| V3 retrieval | target slots only | BM25 R@5 .64/MRR .4215 | labels/audit invalid; `results/retrieval/metrics.json` |
| Structural composition | 1,325 | 13 direct -> 1,260 resolved | coverage, not correctness; `lineage_static_composition.json` |
| Capability | 10 synthetic | identity TP7 FP0 FN2; bind 7/9 | synthetic; `capability_evaluation/RESULTS.md` |
| Heldout history | 24 synthetic, 16 scored | 16/16 | synthetic; `heldout_evolution/RESULTS.md` |
| Source/Git audit | 33 evaluable all compatible | JANUS/B2/B3 33/33 | one-class deterministic adjudication; `real_history_audit/RESULTS.md` |
| Runtime | 50 sampled, 4 evaluable | 4 compatible pass, 0 incompatible | no two-class estimate; runtime report |
| ML smoke | 4/2 fixtures | 5 tests pass | implementation only |
| Controlled ML | 72 binary test | static=ML F1 1.0; no-structural .561 | saturated synthetic |
| JANUS-Hard | 110 synthetic test | MLP/logistic .918; JANUS .500 | repeated mechanisms across splits |
| Fusion retrieval | 10 synthetic queries | neural=logistic; both 0/30 harmful top-3 | saturated controlled, not external |

All denominators and claim boundaries are also recorded in `PRESENTATION_EVIDENCE.md`. Never use the invalid 100-case audit, pseudo-label prevalence, or pre-recovery E3 cache-fallback outputs as accuracy evidence.
