# Real History Audit

The audit deterministically selects up to 40 source-backed candidates from `benchmark/structural/real_cases.json`. A candidate enters the evaluated subset only if a locally available raw Git repository contains both pinned objects and their bytes equal the embedded historical and target source evidence. The report always distinguishes selected candidates from the true verified subset. No embedded source is treated as a substitute for raw-Git validation.

The frozen cohort is the 36 raw-Git/source-verified cases in `verified_cases.json`; the four unverified requests cases remain excluded. Run `py -m experiments.conference.real_history_audit.run_audit` after obtaining the pinned `.janus_mine` cache. Outputs are `adjudications.csv`, `predictions.csv`, and `RESULTS.md`.
