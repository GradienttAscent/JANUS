# E5 Ablations & Robustness — Reproducibility Report

> **Scope correction:** These outputs are post-mining sensitivity analysis over frozen records, not source-level component ablations. `run_ablations.py` does not call `mine_structural_edges()` for each configuration; see `METHODOLOGY_LIMITATION.md`.

> **Generated:** 2026-10-17
> **Branch:** `research/e5-ablations`
> **Frozen ablation commit:** `939f75b` — `Complete E5 lineage ablations and robustness analysis`
> **Base commit:** `1327803` — `Merge PR #4 from research/e3-baselines`
> **Frozen baseline commit:** `de5c7c5` — `feat: freeze structural lineage coverage and runtime validation evidence`
> **Population:** N = 1,325 frozen structural cases from `benchmark/structural/real_cases.json`
> **Repositories:** 9 pinned open-source Python projects (click, dateutil, flask, itsdangerous, jinja, packaging, requests, urllib3, werkzeug)

---

## 1. Baseline Reproduction

The E5 pipeline reproduces the frozen E0 baseline from `results/structural/lineage_static_composition.json` exactly.

| Metric | Frozen Baseline | E5 Reproduced | Status |
|---|---|---|---|
| Direct STATIC resolved | 13 / 1,325 | 13 / 1,325 | ✅ MATCH |
| Full LINEAGE→STATIC resolved | 1,260 / 1,325 | 1,260 / 1,325 | ✅ MATCH |
| Resolution coverage | 95.0943% | 95.0943% | ✅ MATCH |
| Absolute coverage increase | 94.1132% | 94.1132% | ✅ MATCH |

**Evidence:** `run_ablations.py::run_baseline_reproduction()` asserts exact numeric match against the frozen JSON. Test `test_baseline_reproduction` passes.

---

## 2. Component Ablation Results

All 6 configurations evaluate on the **fixed N=1,325 population**. The mechanism disables preclassified event types via `enabled_event_types` in `compose_case()`, causing disabled-type records to receive `mapping_success=False` and fall through to abstain. This is post-mining sensitivity analysis, not a remine of the source repositories.

| Configuration | N | Direct Resolved | Lineage Resolved | Coverage | Δ from Full |
|---|---|---|---|---|---|
| Direct STATIC | 1,325 | 13 | 13 | 0.98% | −94.11 pp |
| **Full LINEAGE→STATIC** | **1,325** | **13** | **1,260** | **95.09%** | **—** |
| MOVE-only | 1,325 | 13 | 1,255 | 94.72% | −0.38 pp |
| Disable ALIAS | 1,325 | 13 | 1,260 | 95.09% | 0.00 pp |
| Disable RE_EXPORT | 1,325 | 13 | 1,259 | 95.02% | −0.08 pp |
| Disable WRAPPER | 1,325 | 13 | 1,256 | 94.79% | −0.30 pp |

> [!IMPORTANT]
> Denominator consistency: N=1,325 across all configurations. Verified by `test_denominator_consistency_across_all_configurations`.

### 2.1 Detailed Pipeline Metrics (Full LINEAGE→STATIC)

| Stage | Count |
|---|---|
| Lineage mappings succeeded | 1,325 |
| Target definitions recovered | 1,295 |
| Mapped static resolved (on direct abstentions) | 1,247 |
| Compatible verdicts | 1,259 |
| Incompatible verdicts | 1 |
| Abstained (no decision) | 19 |
| Unsupported (variadic/starred) | 46 |

---

## 3. Marginal Component Contributions

Computed as `Full_resolved − Ablated_resolved`:

| Disabled Component | Cases Lost | Marginal Contribution |
|---|---|---|
| ALIAS | 0 | 0.00% of 1,325 |
| RE_EXPORT | 1 | 0.08% of 1,325 |
| WRAPPER | 4 | 0.30% of 1,325 |
| All non-MOVE (MOVE-only vs Full) | 5 | 0.38% of 1,325 |
| MOVE (MOVE-only − Direct) | 1,242 | 93.74% of 1,325 |

> [!NOTE]
> **Sample-conditioned marginals:** MOVE dominates with 1,242/1,247 (99.6%) of the lineage-contributed resolutions. ALIAS, RE_EXPORT, and WRAPPER contribute 5 additional resolutions collectively. Crucially, these marginal contributions are conditional on the benchmark event-type distribution: ALIAS ($N=2$) and RE_EXPORT ($N=1$) contributions are constrained by sample representation in the benchmark, rather than algorithmic limitations. WRAPPER ($N=34$) contributes 4 lineage resolutions beyond the 12 already resolved directly by static analysis.

---

## 4. By-Event-Type Breakdown (Full LINEAGE→STATIC)

| Event Type | N | Direct Resolved | Lineage Resolved | Coverage |
|---|---|---|---|---|
| MOVE | 1,288 | 0 | 1,242 | 96.43% |
| WRAPPER | 34 | 12 | 16 | 47.06% |
| ALIAS | 2 | 1 | 1 | 50.00% |
| RE_EXPORT | 1 | 0 | 1 | 100.00% |

> [!NOTE]
> MOVE cases have zero direct static resolution (all abstain without lineage), confirming that lineage is essential for file-rename tracking. WRAPPER cases already have 35% direct resolution (12/34), with lineage adding 4 more.

---

## 5. Per-Repository Breakdown (Full LINEAGE→STATIC)

| Repository | Cases | Direct | Lineage | Coverage |
|---|---|---|---|---|
| click | 135 | 2 | 123 | 91.11% |
| dateutil | 67 | 1 | 65 | 97.01% |
| flask | 108 | 4 | 102 | 94.44% |
| itsdangerous | 18 | 0 | 16 | 88.89% |
| jinja | 314 | 1 | 306 | 97.45% |
| packaging | 80 | 0 | 78 | 97.50% |
| requests | 108 | 0 | 104 | 96.30% |
| urllib3 | 136 | 4 | 130 | 95.59% |
| werkzeug | 359 | 1 | 336 | 93.59% |
| **Total** | **1,325** | **13** | **1,260** | **95.09%** |

**Coverage range:** 88.89% (itsdangerous, N=18) to 97.50% (packaging, N=80).
**Case counts verified:** Sum = 135+67+108+18+314+80+108+136+359 = 1,325 ✅

---

## 6. Leave-One-Repository-Out (LORO) Analysis

Each fold holds out one repository and evaluates on the remaining cases.

| Held-Out Repo | Held Out | Remaining | Lineage Resolved | Direct | Coverage | Δ from Overall | Wilson 95% CI |
|---|---|---|---|---|---|---|---|
| click | 135 | 1,190 | 1,137 | 11 | 95.55% | +0.45 pp | [94.22%, 96.58%] |
| dateutil | 67 | 1,258 | 1,195 | 12 | 94.99% | −0.10 pp | [93.68%, 96.05%] |
| flask | 108 | 1,217 | 1,158 | 9 | 95.15% | +0.06 pp | [93.85%, 96.18%] |
| itsdangerous | 18 | 1,307 | 1,244 | 13 | 95.18% | +0.09 pp | [93.90%, 96.20%] |
| jinja | 314 | 1,011 | 954 | 12 | 94.36% | −0.73 pp | [92.82%, 95.61%] |
| packaging | 80 | 1,245 | 1,182 | 13 | 94.94% | −0.16 pp | [93.61%, 96.01%] |
| requests | 108 | 1,217 | 1,156 | 13 | 94.99% | −0.10 pp | [93.69%, 96.03%] |
| urllib3 | 136 | 1,189 | 1,130 | 9 | 95.04% | −0.05 pp | [93.72%, 96.09%] |
| werkzeug | 359 | 966 | 924 | 12 | 95.65% | +0.56 pp | [94.22%, 96.76%] |

**Overall lineage coverage:** 95.0943%
**Overall direct coverage:** 0.9811%
**Max |Δ| from overall:** 0.73 pp (jinja held out)
**All fold coverages within:** [94.36%, 95.65%] — a 1.29 pp spread

> [!TIP]
> The narrow LORO spread (1.29 pp) demonstrates that no single repository disproportionately drives the aggregate coverage metric. The result is robust to repository composition.

---

## 7. Confidence Intervals

### 7.1 Full LINEAGE→STATIC (Wilson Score)

| Metric | Value |
|---|---|
| Total cases | 1,325 |
| Resolved cases | 1,260 |
| Point estimate | 95.09% |
| **Wilson 95% CI** | **[93.80%, 96.13%]** |

### 7.2 Cluster-Aware Uncertainty

> [!NOTE]
> Cluster-aware confidence intervals are **omitted** because valid commit/event cluster identifiers do not exist in the benchmark schema. The Wilson score interval assumes independent Bernoulli trials. The LORO fold analysis provides empirical sensitivity bounds as a complementary robustness check.

---

## 8. Deliverables Checklist

| Deliverable | File | Status |
|---|---|---|
| Ablation results (JSON) | `ablation_results.json` (9.0 MB) | ✅ 6 configs, full records |
| Ablation results (CSV) | `ablation_results.csv` (834 B) | ✅ 14 cols × 6 rows, aligned |
| Per-case predictions (CSV) | `ablation_predictions.csv` (605 KB) | ✅ 36 cols × 1,325 rows, aligned |
| Per-repository metrics (CSV) | `per_repo_metrics.csv` (1.2 KB) | ✅ 20 cols × 9 rows, aligned |
| Robustness analysis (JSON) | `robustness_analysis.json` (9.0 KB) | ✅ LORO + Wilson CIs |
| Reproduced tables (JSON) | `reproduced_tables.json` (203 KB) | ✅ 6 table sections |
| Test suite | `test_ablations.py` | ✅ 6/6 tests pass |
| Architecture verification | `verify_architecture.py` | ✅ Present |
| Implementation summary | `E5_IMPLEMENTATION_SUMMARY.md` | ✅ Present |
| Reproducibility report | `reproducibility_report.md` | ✅ This document |

---

## 9. Test Suite Results

```
test_baseline_reproduction                              PASSED
test_denominator_consistency_across_all_configurations  PASSED
test_component_isolation_marginal_contributions         PASSED
test_csv_predictions_schema_and_alignment               PASSED
test_per_repo_metrics_schema_and_alignment              PASSED
test_leave_one_repository_out_analysis                  PASSED
--------------------------------------------------------------
6 passed in 94.96s
```

Composition regression tests (separate):
```
test_lineage_mapping_then_static_reports_incompatible_binding    PASSED
test_composition_reports_coverage_without_claiming_correctness   PASSED
--------------------------------------------------------------
2 passed in 0.05s
```

---

## 10. Provenance

| Item | Value |
|---|---|
| Git branch | `research/e5-ablations` |
| HEAD commit | `939f75b` — Complete E5 lineage ablations and robustness analysis |
| Base commit | `1327803` — Merge PR #4 from research/e3-baselines |
| Baseline frozen at | `de5c7c5` — feat: freeze structural lineage coverage and runtime validation evidence |
| Benchmark input | `benchmark/structural/real_cases.json` (1,325 cases, **unmodified**) |
| Frozen baseline output | `results/structural/lineage_static_composition.json` (**unmodified**) |
| Committed E5 artifacts | Committed at `939f75b` (code, JSON/CSV deliverables, figures, tests) |
| Python version | 3.12.10 |
| Platform | Windows (win32) |

---

## 11. Limitations & Caveats

1. **Coverage ≠ correctness.** The pipeline measures whether a static compatibility decision becomes *possible* after lineage mapping, not whether that decision is *correct*. The claim boundary is explicitly stated in all outputs.

2. **MOVE dominance.** 97.2% of benchmark cases (1,288/1,325) are MOVE events. The marginal contributions of ALIAS (2 cases), RE_EXPORT (1 case), and WRAPPER (34 cases) are measured on very small populations. Statistical power for non-MOVE event types is limited.

3. **No cluster-aware CIs.** The Wilson interval assumes independent trials. Cases from the same commit or the same file rename chain may be correlated. The LORO analysis partially addresses this but at the repository granularity only.

4. **Single incompatible verdict.** Only 1 of 1,260 resolved cases is classified "incompatible." This extreme class imbalance means the pipeline primarily measures coverage (can a decision be made?) rather than discriminative accuracy.

5. **itsdangerous sample size.** With only 18 cases, per-repository metrics for itsdangerous have wide confidence intervals and limited statistical reliability.

6. **Committed state.** The E5 implementation and outputs are committed at `939f75b`. They establish reproducible provenance for frozen-record sensitivity analysis, not publication-ready source-level ablations.

7. **SyntaxWarnings.** 433 `SyntaxWarning` messages about invalid escape sequences appear during test execution. These originate from upstream dependency code, not E5 files, and do not affect results.

---

## 12. Verdict

> [!IMPORTANT]
> **E5 is PARTIAL:** suitable for review as frozen-record sensitivity analysis only.

### Evidence summary
- Baseline reproduction: exact numeric match ✅
- All 6 ablation configs: N=1,325 denominator consistency ✅
- Event-category sensitivity: frozen-record gating, not source-level component isolation PARTIAL
- Marginal contributions: verified and consistent ✅
- Per-repository metrics: all 9 repos present, non-empty, sums to 1,325 ✅
- LORO: 9 folds, max |Δ| = 0.73 pp, narrow spread ✅
- Wilson CIs: correctly computed, [93.80%, 96.13%] ✅
- All CSV schemas: header-row alignment verified ✅
- Test suite: 8/8 tests pass (6 E5 + 2 composition) ✅

### Action status
- [x] **Commit E5 work** to `research/e5-ablations` branch (completed at `939f75b`).
