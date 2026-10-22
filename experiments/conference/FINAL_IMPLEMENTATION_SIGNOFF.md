# JANUS Final Implementation Sign-Off

## State

- Baseline commit: `2b4b667eabb0f13ef72d2c384383d4b19edb0199`
- Branch: `recovery/48h-research-sprint`
- Environment used: Python 3.13.6; Git 2.50.1.windows.1
- Frozen input: `benchmark/structural/real_cases.json` (1,325 cases)
- Repository cache: `.janus_mine/`, containing click `06b2a678741131fd577ce170e23e5ca0aeba0309`, dateutil `2642afacc33fb839c404b75b230fff58b79793f2`, flask `d73fa1cdcbd8b1465c151db8924ba58b1dd14e35`, itsdangerous `672971d66a2ef9f85151e53283113f33d642dabd`, jinja `5ef70112a1ff19c05324ff889dd30405b1002044`, packaging `4a920d632a0e81ef2b06dc94d9048eee9e569c8d`, requests `611c6162cbc4ac2020a2f91c7cfa4f3abf9bbb60`, urllib3 `3ce7096bf5c72e3081a9b176d49a064e9ef0cdcb`, and werkzeug `594452f6a4fe4de38a544962fbf04bfc9d37fbc2`.

## Reproduced Artifacts

| Artifact | Path | Verified result |
|---|---|---|
| JANUS frozen per-case export | `e5_ablations/janus_lineage_static_predictions.csv` | 1,325 unique identities; 1,259 compatible, 1 incompatible, 19 abstentions, 46 unsupported; 1,260/1,325 decisions |
| Leakage-free E3 | temporary `e3_final_{predictions,comparison}.csv` | B0 13, B1 1,192, B2 1,278, B3 1,278 decisions out of 1,325 |
| Automated reference | `e4_hardcases/automated_reference_labels.csv` | 24 cases; 15 verified static-binding references; 2 ambiguous; 7 unsupported; 0 pass disagreements |
| Comparison | `e4_hardcases/automated_comparison.csv` | 120 rows: 75 verified joins and 45 explicitly reference-unverified rows; zero join errors |
| Tables/figures | `REPORT_TABLES.md`, `REPORT_FIGURES/*.svg` | Event, E3, JANUS, repository, sensitivity, and automated-reference denominators checked |

## Automated-Reference Subset

The 15 verified cases are an automated raw-Git/AST reference subset, not human ground truth or accuracy evaluation.

| System | Decisions / 15 | Abstentions | Join errors | Automated-reference agreement |
|---|---:|---:|---:|---:|
| B0 | 3 | 12 | 0 | 3/15 |
| B1 | 15 | 0 | 0 | 15/15 |
| B2 | 15 | 0 | 0 | 15/15 |
| B3 | 15 | 0 | 0 | 15/15 |
| JANUS | 12 | 3 | 0 | 12/15 |

The nine automated-reference cases that are ambiguous or unsupported are retained in outputs and excluded from agreement denominators.

## JANUS Abstentions

All three abstentions have mapped identities but target definitions that the frozen signature extractor cannot resolve as top-level functions:

| Case | Source evidence | Recovered target | Recorded reason |
|---|---|---|---|
| `e4-fa033d912936b7fcbb05` | click `3d1dcc28` -> `079f91a2`, `click/_compat.py:strip_ansi` | `src/click/_compat.py:_ansi_re.sub` | `sub` is not a top-level function |
| `e4-1b1bfeefbece4d721b6e` | packaging `09026d3e` -> `df5f9dcb`, `packaging/tags.py:_version_nodot` | `src/packaging/tags.py:''.join` | `join` is not a top-level function |
| `e4-91c498e43b3dea7a4c1d` | werkzeug `0f341ea8` -> `adb0edd6`, `werkzeug/datastructures.py:_options_header_vkw` | `src/werkzeug/datastructures.py:dump_options_header` | target definition not found in recorded target source |

These abstentions are preserved. No totals or decisions were adjusted.

## Oracle Checks

- E3 `baselines.py` contains no reads of `git_evidence` or embedded `target_source`; cache absence fails closed.
- The automated reference reads only target SHA, historical identity, and historical usage from the blinded packet. It does not read packet target path/symbol, JANUS outcomes, E3 predictions, or pseudo-label fields while recovering candidates.

## Reproduction Commands

```powershell
py -m experiments.conference.e5_ablations.export_janus_predictions
py experiments/conference/e3_baselines/run_baselines.py --repos-cache .janus_mine --output <temporary-predictions.csv> --comparison-output <temporary-comparison.csv>
py -m experiments.conference.e4_hardcases.automated_reference --repos-cache .janus_mine
py -m experiments.conference.e4_hardcases.automated_comparison --baselines <temporary-predictions.csv> --janus experiments/conference/e5_ablations/janus_lineage_static_predictions.csv
py experiments/conference/generate_submission_assets.py
```

## Test Record

- `e5_ablations/test_export_janus_predictions.py`, E4 automated-reference/selection tests, and E1 tests: 12 passed; 19 upstream `SyntaxWarning` warnings.
- `e3_baselines/test_baselines.py`: 9 passed; no warnings reported by pytest.

## Unresolved Checklist

- [ ] No human annotations or adjudicated correctness labels exist.
- [ ] Automated-reference agreement must not be described as accuracy or ground truth.
- [ ] E5 is post-mining sensitivity analysis, not source-level ablation.
- [ ] B2/B3 equality is limited to this frozen benchmark.
- [ ] The three JANUS abstentions and nine unverified reference cases remain unresolved.
- [ ] Review/commit changes explicitly; no commit or push was made by this sign-off.
