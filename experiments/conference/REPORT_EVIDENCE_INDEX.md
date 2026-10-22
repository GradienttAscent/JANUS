# JANUS Conference Evidence Index

**Recovery baseline:** `2b4b667`. This index records evidence boundaries, not claims of unperformed human review.

| RQ / artifact | Inputs and command | Output / metric | Status and limitation | Report suitability |
|---|---|---|---|---|
| E1 correctness | Independently reviewed CSV plus system prediction CSV: `py -m experiments.conference.e1_correctness.evaluate --gold <gold.csv> --predictions <predictions.csv> --output-csv <metrics.csv> --output-markdown <metrics.md>` | Identity correctness, compatibility correctness, coverage, abstentions, Wilson 95% intervals, per-event/repository rows | Evaluator rejects pseudo-label columns. No independent E4 labels currently exist. | BLOCKED pending adjudicated human labels |
| E3 competitive baselines | `py experiments/conference/e3_baselines/run_baselines.py --repos-cache <pinned-clone-cache>` | Decision coverage only: B0 13/1325 (0.9811%), B1 1192/1325 (89.9623%), B2/B3 1278/1325 (96.4528%) | Pre-recovery CSVs remain invalidated. A leakage-free rerun completed on this recovery branch into a temporary directory; commit reviewed outputs before reporting. | PARTIAL |
| E4 hard-case review | `py -m experiments.conference.e4_hardcases.select_cases --count 70 --seed 42`; packet commands in reproducibility guide | 70-case deterministic selection: ALIAS 2, MOVE 33, RE_EXPORT 1, WRAPPER 34 | Selection is not annotation. Packets contain no outcome fields; human labels remain blank. Legacy labels and hard-case stubs are excluded. | PARTIAL: ready for blinded review, not correctness reporting |
| E4 automated reference | `py -m experiments.conference.e4_hardcases.automated_reference --repos-cache .janus_mine`; `e5_ablations/export_janus_predictions.py` | 15/24 two-pass references; JANUS 12/15 agreement and 3 abstentions on verified subset | Raw Git/AST reference only; JANUS export is frozen-pipeline coverage output. Agreement is not human accuracy. | PARTIAL: automated evidence only |
| E5 sensitivity | `py experiments/conference/e5_ablations/run_ablations.py` | Frozen-record resolution coverage: Direct STATIC 13/1325; LINEAGE to STATIC 1260/1325 | Coverage, not accuracy. Runner does not remine sources; output is post-mining sensitivity analysis. | PARTIAL: diagnostic only |

Metric definitions: **correctness** is agreement with independent human/adjudicated labels on joined opaque IDs. **Coverage** is the fraction with a non-abstaining static decision; it is not accuracy. **Abstentions** are explicit unresolved/indeterminate predictions.
