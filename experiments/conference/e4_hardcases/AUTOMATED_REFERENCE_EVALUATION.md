# Automated Source-Verified E4 Evaluation

## Scope

`automated_reference.py` analyzes the 24-case blinded review packet using raw Git blobs from `.janus_mine`. Candidate recovery reads only repository, historical SHA/path/symbol, target SHA, and historical call data. It deliberately ignores the packet's target path/symbol and does not import JANUS identity-recovery code, E3 outputs, or benchmark pseudo-labels.

## Results

| Outcome | Cases |
|---|---:|
| Review cases | 24 |
| Two-pass mapped identity | 22 |
| Strong/moderate verified function-binding reference | 15 |
| Ambiguous candidates | 2 |
| Unsupported static binding | 7 |
| Pass disagreements | 0 |

All 15 verified calls were AST-signature compatible. The seven mapped-but-unsupported cases target non-function definitions and are deliberately excluded from agreement metrics.

## Fair Comparison

| System | Verified-subset decision coverage | Abstentions | Join errors | Automated-reference agreement |
|---|---:|---:|---:|---:|
| B0 | 3/15 | 12 | 0 | 3/15 |
| B1 | 15/15 | 0 | 0 | 15/15 |
| B2 | 15/15 | 0 | 0 | 15/15 |
| B3 | 15/15 | 0 | 0 | 15/15 |
| JANUS | 12/15 | 3 | 0 | 12/15 |

The comparisons in `automated_comparison.csv` use verified repository/SHA/path/usage joins. JANUS's three disagreements are mapped identities with abstaining compatibility decisions. They are agreement with a conservative automated reference, not accuracy, human validation, or independent ground truth.

## Evidence and Case Studies

`automated_reference_labels.csv` records full source revisions, historical paths/symbols, independently recovered candidate path/symbol/line, strategy, and both-pass reasoning for every case. Representative strong Git-rename cases include:

| Case | Repository | Historical SHA | Target SHA | Recovered target |
|---|---|---|---|---|
| `e4-1b1bfeefbece4d721b6e` | packaging | `09026d3e...` | `df5f9dcb...` | `src/packaging/tags.py:_version_nodot:483` |
| `e4-340063f5db3d4ccdbe42` | werkzeug | `b6732ce8...` | `e14cce4e...` | `werkzeug/wrappers/base_response.py:_assert_not_shallow:74` |
| `e4-3a4c76a831691e11abf0` | urllib3 | `9e83eb9c...` | `3ed13276...` | `src/urllib3/filepost.py:iter_field_objects:25` |

## Limitations

The reference can only recover unique top-level function candidates and only checks static argument binding. It does not establish behavioral equivalence, runtime correctness, semantic compatibility, or human-labelled accuracy. Ambiguous and unsupported cases remain unresolved. JANUS export is a frozen-pipeline coverage decision, not an independent correctness oracle; pseudo-label fields are not used.

## Reproduction

```powershell
py -m experiments.conference.e4_hardcases.automated_reference --repos-cache .janus_mine
py -m experiments.conference.e5_ablations.export_janus_predictions
py -m experiments.conference.e4_hardcases.automated_comparison --baselines <leakage-free-e3-predictions.csv> --janus experiments/conference/e5_ablations/janus_lineage_static_predictions.csv
py experiments/conference/generate_submission_assets.py
```
