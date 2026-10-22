# Real History Audit Results

Raw-Git/source adjudication of the frozen 36-case verified cohort. Labels are generated from independently re-read Git blobs, Git rename evidence, and Python signature binding; JANUS and baseline predictions are not consulted during adjudication.

## Table 1. Cohort and Labels

| Selected | Frozen verified cohort | Re-verified raw Git | Evaluable | UNVERIFIABLE | MATCH/COMPATIBLE | MATCH/INCOMPATIBLE |
|---:|---:|---:|---:|---:|---:|---:|
| 40 | 36 | 36 | 33 | 3 | 33 | 0 |

## Table 2. Exact Source-Adjudicated Accuracy

| Method | Rows | Evaluable denominator | Exact | Accuracy | Mapped | Compatible | Incompatible | Unresolved/abstain |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B1 | 36 | 33 | 31 | 93.94% | 34 | 31 | 0 | 5 |
| B2 | 36 | 33 | 33 | 100.00% | 36 | 33 | 0 | 3 |
| B3 | 36 | 33 | 33 | 100.00% | 36 | 33 | 0 | 3 |
| JANUS | 36 | 33 | 33 | 100.00% | 36 | 33 | 0 | 3 |

## Table 3. JANUS vs B2 Disagreements

| Count | Case IDs |
|---:|---|
| 0 | None |

## Limitations

- The four originally unverified requests cases (`rha-025` through `rha-028`) remain excluded from the frozen cohort.
- This is deterministic source/Git adjudication, not blinded multi-reviewer human annotation or runtime behavioral testing.
- Variadic or otherwise non-bindable calls are explicitly `UNVERIFIABLE` and excluded from the accuracy denominator.
