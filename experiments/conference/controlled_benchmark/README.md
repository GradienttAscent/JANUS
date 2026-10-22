# Controlled Structural-Evolution Benchmark

`scenarios.json` is the frozen, source-authored oracle for ten synthetic scenarios. The runner reads it before creating separate temporary Git histories, runs the repository's actual B1/B2 implementations plus the JANUS miner/composition pipeline, and retains raw statuses.

Run: `py -m experiments.conference.controlled_benchmark.run`

Outputs: `predictions.csv` and `RESULTS.md`. Temporary Git histories are removed after the run. This benchmark is not evidence of real-world accuracy.
