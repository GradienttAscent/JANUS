# JANUS Conference Reproducibility

## Environment

Baseline revision: `2b4b667`. Use Python 3.11+ and run commands from the repository root. No network access is required after pinned repository clones are available for E3.

## Focused Verification

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
py -m pytest -q -p no:cacheprovider experiments/conference/e4_hardcases/test_case_selection.py
py -m pytest -q -p no:cacheprovider experiments/conference/e3_baselines/test_baselines.py
py -m pytest -q -p no:cacheprovider experiments/conference/e1_correctness/test_evaluate.py
```

## E4 Preparation

```powershell
py -m experiments.conference.e4_hardcases.select_cases --input benchmark/structural/real_cases.json --output experiments/conference/e4_hardcases/selected_cases.json --seed 42 --count 70
py -m experiments.conference.e4_hardcases.make_packets
py -m experiments.conference.e4_hardcases.make_second_review_packet
py -m experiments.conference.e4_hardcases.prepare_review_subset
```

`selected_cases.json` records the input SHA-256, seed, method, and distributions. Only `blinded_packets/` and `shivha_second_review_packet.json` may be supplied for annotation. Human reviewers must return separately stored CSV records conforming to `annotation_schema.py`. Existing `gold_labels_first_pass.csv`, `legacy_unreconciled_labels.csv`, and `annotation_packets/` are legacy and excluded pending manual reconciliation.

For the 24-case submission-mode subset, provide Gowri and Shivha their separate blank templates from `e4_hardcases/review_24/` and the shared `review_packet.json`. Compare completed reviews and prepare adjudicated gold only after both files are supplied:

```powershell
py -m experiments.conference.e1_correctness.review compare --selection experiments/conference/e4_hardcases/selected_cases.json --first <gowri.csv> --second <shivha.csv> --output <comparison.csv>
py -m experiments.conference.e1_correctness.review adjudicate --selection experiments/conference/e4_hardcases/selected_cases.json --input <completed-adjudication.csv> --output <human-gold.csv>
py -m experiments.conference.e1_correctness.review adapt --selection experiments/conference/e4_hardcases/selected_cases.json --source <leakage-free-E3-rerun-predictions.csv> --method B0 --output <e1-baseline-labels.csv>
```

## E1 Correctness

```powershell
py -m experiments.conference.e1_correctness.evaluate --gold <adjudicated-human-gold.csv> --predictions <system-labels.csv> --output-csv results/e1_metrics.csv --output-markdown results/e1_metrics.md
```

The evaluator requires opaque `e4-*` IDs, reviewer provenance, valid labels, and exact joins. It rejects JANUS pseudo-label columns. Do not run correctness reporting until independent labels exist.

## Automated Reference (Not Human Correctness)

```powershell
py -m experiments.conference.e4_hardcases.automated_reference --repos-cache .janus_mine
py -m experiments.conference.e5_ablations.export_janus_predictions
py -m experiments.conference.e4_hardcases.automated_comparison --baselines <leakage-free-e3-predictions.csv> --janus experiments/conference/e5_ablations/janus_lineage_static_predictions.csv
py experiments/conference/generate_submission_assets.py
```

The reference reads raw Git/source revisions and uses two AST/Git passes. It ignores packet target identity and JANUS pseudo-labels. It produces automated-reference agreement only; unresolved, ambiguous, and unsupported cases are not scored.

## E3 and E5

E3 requires an independently cloned, pinned repository cache; its prior frozen outputs are invalidated and must be regenerated before publication. E5 outputs remain reproducible, but are explicitly post-mining sensitivity analysis and not source-level ablations.
