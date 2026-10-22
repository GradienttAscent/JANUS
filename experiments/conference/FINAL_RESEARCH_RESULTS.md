# Final Research Results

Run the frozen final sprint with:

```text
py -m experiments.conference.final_research heldout
py -m experiments.conference.real_history_audit.run_audit
```

The generated `heldout_evolution/RESULTS.md` and `real_history_audit/RESULTS.md` are the authoritative numerical reports. The heldout suite is synthetic and SHA-locked.

## Table 1. Real-History Audit Summary

| Selected | Frozen raw-Git cohort | Evaluable | B1 exact | B2 exact | B3 exact | JANUS exact | JANUS vs B2 differences |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 40 | 36 | 33 | 31/33 | 33/33 | 33/33 | 33/33 | 0 |

`real_history_audit/adjudications.csv` records raw-Git/source labels and evidence references. The three variadic cases are `UNVERIFIABLE` and excluded from the denominator; this is source-level adjudication, not blinded multi-reviewer review or runtime testing.

## Table 2. Separate Capability Evaluation

`capability_evaluation/` is a new, SHA-locked source-authored capability suite; it does not replace Tables 1 or any previous negative result. It separately scores identity and compatibility, including determinate identity labels with indeterminate compatibility.

| Method | Identity precision | Identity recall | Compatibility | Incompatible detected |
|---|---:|---:|---:|---:|
| B0 | 0.00% | 0.00% | 0/9 | 0/3 |
| B1 | 100.00% | 77.78% | 7/9 | 3/3 |
| B2 | 87.50% | 77.78% | 6/9 | 1/3 |
| B3 | 100.00% | 66.67% | 6/9 | 1/3 |
| JANUS | 100.00% | 77.78% | 7/9 | 1/3 |

The B2/JANUS abstention audit found 19 current cases, rather than the 18 inferred from aggregate coverage totals; all 19 B2 decisions were independently reproduced from raw target source. See `capability_evaluation/RESULTS.md` and `b2_janus_abstention_audit.csv`.
