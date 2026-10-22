# Heldout Evolution Evaluation

This suite contains 24 source-authored, frozen synthetic Git histories. The SHA-256 in `scenarios.sha256` is checked before any history or prediction is created. Each scenario is built in its own temporary repository and evaluated with the repository implementations of B0-B3 and JANUS; no scenario is used to tune either implementation.

Run `py -m experiments.conference.final_research heldout`. Outputs are `manifest.csv`, `predictions.csv`, and `RESULTS.md`. Synthetic results are not a real-history accuracy claim.
