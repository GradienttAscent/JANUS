# Capability-Focused Evaluation

Frozen oracle SHA-256: `769c16fc4875b9d6d8a6f8a9e4b2e439c61aa56238f8bce1076811220418f41d`. This separate benchmark preserves earlier negative results.

## Table 1. Identity and Compatibility

| Method | Identity TP | FP | FN | Correct abstentions | Precision | Recall | Compatibility correct | Coverage | Incompatible detected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B0 | 0 | 0 | 9 | 1 | 0.00% | 0.00% | 0/9 | 0/10 | 0/3 |
| B1 | 7 | 0 | 2 | 1 | 100.00% | 77.78% | 7/9 | 7/10 | 3/3 |
| B2 | 7 | 1 | 2 | 0 | 87.50% | 77.78% | 6/9 | 6/10 | 1/3 |
| B3 | 6 | 0 | 3 | 1 | 100.00% | 66.67% | 6/9 | 6/10 | 1/3 |
| JANUS | 7 | 0 | 2 | 1 | 100.00% | 77.78% | 7/9 | 7/10 | 1/3 |

## Table 2. Per-Category Failures

| Category | Method | Identity status | Compatibility status |
|---|---|---|---|
| move | B0 | unresolved | abstain |
| incompatible_signature | B0 | unresolved | abstain |
| incompatible_signature | B2 | unresolved | abstain |
| incompatible_signature | B3 | unresolved | abstain |
| incompatible_signature | JANUS | unresolved | abstain |
| incompatible_signature | B0 | unresolved | abstain |
| incompatible_signature | B0 | unresolved | abstain |
| incompatible_signature | B2 | unresolved | abstain |
| incompatible_signature | B3 | unresolved | abstain |
| incompatible_signature | JANUS | unresolved | abstain |
| alias | B0 | unresolved | abstain |
| alias | B1 | unresolved | abstain |
| alias | B2 | mapped | abstain |
| alias | B3 | unresolved | abstain |
| wrapper | B0 | unresolved | abstain |
| reexport | B0 | unresolved | abstain |
| multi_hop_import | B0 | unresolved | abstain |
| same_name_collision | B0 | unresolved | abstain |
| same_name_collision | B1 | ambiguous | abstain |
| deleted_symbol | B2 | mapped | abstain |

## Limitations

- The ten cases are source-authored synthetic fixtures. The separate raw-Git B2-versus-JANUS abstention audit is recorded in `b2_janus_abstention_audit.csv`.
- Compatibility is static signature binding, not runtime behavior.

## Table 3. Raw-Git B2 Decision / JANUS Abstention Audit

| JANUS abstentions with B2 decisions | B2 decisions independently reproduced | Compatible | Incompatible |
|---:|---:|---:|---:|
| 19 | 19/19 | 19 | 0 |
