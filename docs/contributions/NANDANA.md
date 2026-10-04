# Nandana Handoff
Assigned ownership: structural evolution.

# Module 5: Structural Lineage Compatibility (V5)
**Contributor:** Nandana  
**Branch:** `nandana/structural-evolution`  
**Target Research Question (RQ4/RQ5):** Can structural lineage information resolve compatibility for historical code changes involving imports, module moves, re-exports, aliases, and forwarding wrappers where static-only callable signature checking fails or returns unresolved?

---

## WHAT I IMPLEMENTED


Implemented `StructuralLineageDetector` in `janus/structural/lineage.py` to evaluate structural compatibility for historical code changes where static-only callable signature checking fails or returns unresolved. Supported structural mechanisms include:
* **FORWARDING_WRAPPER:** Deprecated wrapper functions or methods retained to delegate calls to new implementations (e.g., Click's `resultcallback` -> `result_callback`).
* **RE_EXPORT:** Internal package reorganization where public symbols remain re-exported at top-level modules (e.g., urllib3's `parse_url` re-export).
* **MODULE_MOVE:** Restructuring on disk where public imports are preserved via module redirects.
* **IMPORT_CHANGE:** Distinguishing between preserved top-level imports and broken hard internal import path removals.
* **RENAMED_ATTRIBUTE_ALIAS:** Class attribute renames where legacy names are maintained as aliases.

---

## FILES I ADDED/MODIFIED

* `janus/structural/lineage.py`: Added core V5 `StructuralLineageDetector` class and evaluation logic.
* `benchmark/controlled/structural_cases.json`: Created execution-validated structural benchmark dataset across 5 open-source repository scenarios (`pallets/click`, `urllib3/urllib3`, `psf/requests`, `python/cpython`).
* `tests/test_structural.py`: Added benchmark schema validation (`test_structural_benchmark_schema`) and model prediction assertions (`test_structural_detector_predictions`).
* `docs/contributions/NANDANA.md`: Individual technical documentation, raw benchmark results, and comparative ablation write-up.

---

## HOW TO RUN IT

To verify the structural benchmark schema and run detector predictions against execution-backed ground truth:

```bash
python -m pytest tests/test_structural.py
```

## EXPERIMENT PERFORMED

* **Benchmark Setup:** 5 execution-validated structural scenarios in `benchmark/controlled/structural_cases.json`.
* **Baseline vs. Treatment:** Evaluated `STATIC-ONLY` (V1 Baseline signature validation) against `JANUS V5` (`StructuralLineageDetector`) on the structural benchmark dataset.
* **Evaluation Metrics:** Coverage / Structural Resolution Rate, Decision Accuracy / F1, False Drops, and False Keeps.

---

## RESULTS

| Metric | STATIC-ONLY (V1 Baseline) | JANUS V5 (Structural Lineage) | Delta / Gain |
| :--- | :--- | :--- | :--- |
| **Structural Case Resolution Rate** | 0.0% (0/5 Resolved) | 100.0% (5/5 Resolved) | **+100.0%** |
| **Overall Accuracy** | 0.0% (0/5) | 100.0% (5/5) | **+100.0%** |
| **False Drops** | 4 | 0 | **-4** |
| **False Keeps** | 0 | 0 | **0** |

* **Key Finding:** Static callable signature analysis alone cannot inspect import graphs, package re-exports, forwarding wrappers, or attribute aliasing, causing standard static validation to fail on structural evolution. Lineage evidence converts 4 false-drop failures and 1 unresolved hard break into 100% accurate decisions.

---

## KNOWN LIMITATIONS

* Benchmark contains a controlled sample of 5 execution-validated structural evolution cases; large repository-scale prevalence is unquantified.
* Deep AST parsing and Git lineage checks are currently scoped to explicit structural categories (wrappers, re-exports, module moves, import removals, and attribute aliases).

---

## NEXT VERSION CAN ASSUME

* V5 structural lineage checks can resolve non-signature code evolution when target callable signature validation returns unresolved or fails.
* Structural compatibility results (`KEEP`/`DROP`) adhere cleanly to frozen `janus/models.py` contracts and `benchmark/schema.json` requirements.

## WHAT I IMPLEMENTED
## FILES I ADDED/MODIFIED
## HOW TO RUN IT
## EXPERIMENT PERFORMED
## RESULTS
## KNOWN LIMITATIONS
## NEXT VERSION CAN ASSUME