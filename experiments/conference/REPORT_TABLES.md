# JANUS Submission Tables

## Inputs and Scope

E3 values: `e3_baselines/leakage_free_rerun_comparison.csv`, generated with independent Git clones after fallback removal. JANUS and repository values: `e5_ablations/{janus_lineage_static_predictions.csv,ablation_results.csv,per_repo_metrics.csv}`. Benchmark distribution: `benchmark/structural/real_cases.json`.

**Decision coverage** = compatible plus incompatible static decisions divided by all 1,325 frozen cases. It is not accuracy or independent correctness.

## Benchmark Distribution

| Event type | Cases | Share |
|---|---:|---:|
| ALIAS | 2 | 0.15% |
| MOVE | 1288 | 97.21% |
| RE_EXPORT | 1 | 0.08% |
| WRAPPER | 34 | 2.57% |

## Leakage-Free E3 Decision Coverage

| Method | Compatible | Incompatible | Abstained | Unsupported | Coverage |
|---|---:|---:|---:|---:|---:|
| B0 | 13 | 0 | 1312 | 0 | 0.98% |
| B1 | 1192 | 0 | 94 | 39 | 89.96% |
| B2 | 1277 | 1 | 1 | 46 | 96.45% |
| B3 | 1277 | 1 | 1 | 46 | 96.45% |
| JANUS LINEAGE->STATIC | 1259 | 1 | 19 | 46 | 95.09% |

B2 and B3 have identical identity and compatibility outcomes on this frozen benchmark; only strategy evidence JSON differs. This does not establish general equivalence.

## Per-Repository JANUS Coverage

| Repository | Cases | Resolved | Coverage |
|---|---:|---:|---:|
| click | 135 | 123 | 91.11% |
| dateutil | 67 | 65 | 97.01% |
| flask | 108 | 102 | 94.44% |
| itsdangerous | 18 | 16 | 88.89% |
| jinja | 314 | 306 | 97.45% |
| packaging | 80 | 78 | 97.50% |
| requests | 108 | 104 | 96.30% |
| urllib3 | 136 | 130 | 95.59% |
| werkzeug | 359 | 336 | 93.59% |

## Supported Post-Mining Sensitivity Analysis

| Configuration | Resolved | Coverage |
|---|---:|---:|
| Direct STATIC | 13 | 0.98% |
| Full LINEAGE -> STATIC | 1260 | 95.09% |
| MOVE-only | 1255 | 94.72% |
| Disable ALIAS | 1260 | 95.09% |
| Disable RE_EXPORT | 1259 | 95.02% |
| Disable WRAPPER | 1256 | 94.79% |

**Limitations:** E5 gates pre-mined event categories and does not remine source repositories, so it is not a source-level ablation. Non-MOVE events are rare (ALIAS 2, RE_EXPORT 1, WRAPPER 34). No table reports human-validated correctness because independent adjudicated labels are unavailable.


## Automated Source-Verified Reference Subset

Two raw-Git/AST passes analyzed 24 blinded cases; 15 unique function candidates had matching pass outcomes and static binding results. This is automated-reference agreement, **not human-validated accuracy or independent ground truth**.

| System | Decision coverage on verified subset | Abstentions | Join errors | Agreement with automated reference |
|---|---:|---:|---:|---:|
| B0 | 3 / 15 | 12 | 0 | 3 / 15 |
| B1 | 15 / 15 | 0 | 0 | 15 / 15 |
| B2 | 15 / 15 | 0 | 0 | 15 / 15 |
| B3 | 15 / 15 | 0 | 0 | 15 / 15 |
| JANUS | 12 / 15 | 3 | 0 | 12 / 15 |

JANUS predictions are exported directly from the frozen LINEAGE->STATIC composition pipeline. The three JANUS disagreements are abstentions; they are reported, not inferred or excluded.
