# E4 Hard-Case Review Preparation

`selected_cases.json` is a deterministic, prediction-blind 70-case review selection. It is not an annotated benchmark.

Reproduce from the repository root:

```powershell
py -m experiments.conference.e4_hardcases.select_cases --count 70 --seed 42
py -m experiments.conference.e4_hardcases.make_packets
py -m experiments.conference.e4_hardcases.make_second_review_packet
py -m pytest -q experiments/conference/e4_hardcases/test_case_selection.py
```

The selection retains every non-MOVE event and takes a SHA-256-ranked, repository-round-robin MOVE sample. `blinded_packets/` and `shivha_second_review_packet.json` contain source and Git evidence only; filenames are ordinal and opaque.

`gold_labels_first_pass.csv` and `annotation_packets/` are legacy, invalid artifacts retained for manual reconciliation only. They must not be used for metrics or second review. `hard_cases.json` contains unverified stubs, not evidence-backed cases.
