# E3: Competitive Lineage Baselines — Methodology & Empirical Results

> **Status: invalidated pending rerun.** The committed frozen outputs predate removal of cache-miss fallbacks that could read embedded benchmark target evidence. Do not report their numbers until a cache-backed rerun is committed.

**Author:** Jyothika Pratheep
**Sprint Track:** E3 Competitive Lineage Baselines
**Branch:** `research/e3-baselines`
**Sprint Period:** 14–18 October 2026
**Source Baseline Commit:** `de5c7c5586ae54894bcc88191ee19b84ee00a3f0`
**Evaluation Dataset:** `benchmark/structural/real_cases.json` ($N = 1,325$ cases across 9 mature Python ecosystems)

---

## 1. Research Objective & Scope

JANUS introduces identity-first lineage recovery to reconstruct unbroken callability for historical code subjected to structural repository evolution (file moves, renames, wrappers, aliases, and re-exports).

The goal of the **E3 Competitive Lineage Baselines** sprint track is to address the core methodological question:
> *"Does recovering historical code analyzability require JANUS's multi-layered lineage engine, or can simple, transparent baseline mapping strategies reproduce JANUS's decision-coverage gains?"*

To test this rigorously without gold-label or prediction leakage, we constructed four transparent, fully executable baselines that recover target identity without consulting JANUS outputs or downstream compatibility verdicts:
- **B0 (Exact Path + Symbol)**: Zero-lineage direct static baseline.
- **B1 (Global Same-Symbol)**: Naive name-only matching across the target repository.
- **B2 (Git File Rename)**: File-level Git lineage without symbol continuity verification.
- **B3 (Git Rename Plus Symbol Continuity)**: File-level Git lineage verified by syntactic symbol continuity.

---

## 2. Baseline Definitions & Algorithmic Specifications

```
                              CANDIDATE HISTORICAL USAGE
                                          │
                    ┌─────────────────────┼─────────────────────┐
                    ▼                     ▼                     ▼
             [ B0: Exact Path ]   [ B1: Same-Symbol ]   [ B2/B3: Git Rename ]
                    │                     │                     │
             old_path exists       Search target repo    git diff-tree -M20%
             at target_sha?        for def/class name    old_path -> new_path?
              ├── Yes: Map          ├── 1 file: Map       ├── B2: Map file
              └── No: Unresolved    ├── >1: Ambiguous     └── B3: Verify symbol
                                    └── 0: Unresolved         ├── Yes: Map
                                                              └── No: Unresolved
```

### Baseline 0 (B0: Exact Path + Symbol — Direct Static Baseline)
- **Concept**: Represents naive static analysis operating without repository evolution awareness. It assumes that interfaces remain at their historical repository locations.
- **Algorithm**:
  1. Inspect the target commit `target_sha` for the existence of `old_path`.
  2. If `old_path` exists, parse its AST and verify whether `old_symbol` is defined as a top-level function or class.
  3. If found:
     - `mapped_target_path = old_path`, `mapped_target_symbol = old_symbol`, `identity_status = "mapped"`.
     - Static call compatibility is evaluated against `old_path`'s target definition.
  4. If `old_path` does not exist or does not define `old_symbol`:
     - `identity_status = "unresolved"`, `compatibility_status = "abstain"`, `error_code = "PATH_OR_SYMBOL_ABSENT"`.

### Baseline 1 (B1: Global Same-Symbol — Naive Name-Based Baseline)
- **Concept**: Represents name-only code search that scans the target repository for any occurrence of the target function or class name, ignoring file paths and Git history.
- **Algorithm**:
  1. At `target_sha`, query the target repository for all Python files defining `old_symbol` (`def old_symbol` or `class old_symbol`).
  2. Let $C = \{p_1, p_2, \dots, p_m\}$ be the set of unique file paths defining the symbol.
  3. Decision Rules:
     - **Unique Match ($|C| = 1$)**:
       - `mapped_target_path = p_1`, `mapped_target_symbol = old_symbol`, `identity_status = "mapped"`.
       - Static call compatibility is evaluated against $p_1$'s definition.
     - **Same-Name Collision ($|C| > 1$)**:
       - **Deterministic Tie Handling & Explicit Ambiguity**: The candidate paths are sorted in deterministic alphabetical order: $C_{\text{sorted}} = \text{sorted}(C)$.
       - Rather than making an arbitrary guess (which risks false attributions), B1 marks the case as explicitly ambiguous:
       - `identity_status = "ambiguous"`, `mapped_target_path = ""`, `mapped_target_symbol = ""`, `compatibility_status = "abstain"`, `error_code = "AMBIGUOUS_NAME_COLLISION"`.
       - Evidence JSON records $C_{\text{sorted}}$ and collision count $|C|$.
     - **Symbol Absent ($|C| = 0$)**:
       - `identity_status = "unresolved"`, `compatibility_status = "abstain"`, `error_code = "SYMBOL_NOT_FOUND"`.

### Baseline 2 (B2: Git File Rename — Pure File-Level Lineage)
- **Concept**: Leverages Git's built-in file rename heuristics (`git diff-tree -M`), but assumes that symbols inside renamed files remain unchanged (`mapped_target_symbol = old_symbol`).
- **Algorithm**:
  1. Run Git rename detection between `historical_sha` and `target_sha` using standard similarity thresholding (`-M20%`).
  2. Let $R = \{p_{\text{new}} \mid \text{old\_path} \to p_{\text{new}}\}$ be the detected rename targets for `old_path`.
  3. Decision Rules:
     - **Single Rename ($|R| = 1$)**:
       - B2 maps the file identity directly: `mapped_target_path = p_{\text{new}}`, `mapped_target_symbol = old_symbol`, `identity_status = "mapped"`.
       - **Notice**: B2 does *not* verify if `old_symbol` is defined in $p_{\text{new}}$.
       - Next, compatibility evaluation inspects $p_{\text{new}}$:
         - If $p_{\text{new}}$ defines `old_symbol`, evaluates static compatibility (`compatible` / `incompatible` / `unsupported`).
         - If $p_{\text{new}}$ does *not* define `old_symbol` (e.g. symbol was deleted or renamed in the moved file), compatibility abstains: `compatibility_status = "abstain"`, `error_code = "SYMBOL_ABSENT_IN_RENAMED_FILE"`.
     - **Conflicting Renames ($|R| > 1$)**:
       - `identity_status = "ambiguous"`, `compatibility_status = "abstain"`, `error_code = "AMBIGUOUS_RENAME"`.
     - **No Rename ($|R| = 0$)**:
       - Checks if `old_path` was retained unchanged in place. If so and defines `old_symbol`, maps to `old_path`.
       - Otherwise: `identity_status = "unresolved"`, `compatibility_status = "abstain"`, `error_code = "NO_GIT_RENAME"`.

### Baseline 3 (B3: Git Rename Plus Symbol Continuity)
- **Concept**: Combines Git file rename detection with syntactic symbol continuity verification.
- **Algorithm**:
  1. Identify Git file renames $\text{old\_path} \to p_{\text{new}}$ as in B2.
  2. If $|R| = 1$:
     - Verify **syntactic symbol continuity**: Does $p_{\text{new}}$ at `target_sha` contain a top-level definition of `old_symbol`?
     - **If continuity holds**:
       - `mapped_target_path = p_{\text{new}}`, `mapped_target_symbol = old_symbol`, `identity_status = "mapped"`.
       - Evaluates static call compatibility.
     - **If continuity is broken** (the file moved, but the symbol was renamed, deleted, or wrapped into a new name):
       - B3 refuses to map: `mapped_target_path = ""`, `mapped_target_symbol = ""`, `identity_status = "unresolved"`, `compatibility_status = "abstain"`, `error_code = "SYMBOL_CONTINUITY_BROKEN"`.
  3. If no rename found:
     - Checks if `old_path` exists unchanged; otherwise `identity_status = "unresolved"`, `error_code = "NO_GIT_RENAME"`.

---

## 3. Empirical Results on 1,325 Real Cases

All four baselines were executed across the entire frozen benchmark of 1,325 real structural evolution cases from 9 repositories (`click`, `dateutil`, `flask`, `itsdangerous`, `jinja`, `packaging`, `requests`, `urllib3`, `werkzeug`).

### Primary Comparison Table

| Method | Total Cases ($N$) | Mapped Identities | Ambiguous Cases | Unresolved Cases | Compatible | Incompatible | Abstained | Unsupported (Variadic) | Decision Coverage | Runtime |
|---|---|---|---|---|---|---|---|---|---|---|
| **B0 (Exact Path)** | 1,325 | 13 | 0 | 1,312 | 13 | 0 | 1,312 | 0 | **0.98%** (13/1,325) | 0.51s |
| **B1 (Same-Symbol)** | 1,325 | 1,231 | 94 | 0 | 1,192 | 0 | 94 | 39 | **89.96%** (1,192/1,325) | 11.75s |
| **B2 (Git Rename)** | 1,325 | 1,324 | 0 | 1 | 1,277 | 1 | 1 | 46 | **96.45%** (1,278/1,325) | 5.26s |
| **B3 (Rename + Symbol)** | 1,325 | 1,324 | 0 | 1 | 1,277 | 1 | 1 | 46 | **96.45%** (1,278/1,325) | 4.86s |

*Note on Denominators*:
- **Decision Coverage** is defined strictly as $\frac{\text{Compatible} + \text{Incompatible}}{N}$, measuring the fraction of historical usages that become statically decidable.
- Unsupported cases ($N=46$ for B2/B3, $N=39$ for B1) represent calls with variadic argument expansion (`*args`, `**kwargs`) or syntax parse errors, which are deterministically preserved and accounted for.

---

## 4. Key Scientific Findings & Discussion

### 1. Direct Static Analysis Fails Completely Under Evolution (B0)
B0 achieves a negligible **0.98% decision coverage** (resolving only 13 out of 1,325 cases). In 1,312 cases (99.02%), direct static analysis is forced to abstain because the target file was moved or renamed. This quantitatively proves that static code analyzers cannot analyze historical repository code without lineage support.

### 2. Naive Same-Symbol Search (B1) Suffers Frequent Collisions
B1 recovers identity in 1,231 cases, but suffers from **94 same-name collisions** across the 9 repositories:
- Examples: `click.command` (defined in 4 files: core, decorators, tests), `click.Option` (defined in both `core.py` and `parser.py`), `click.isatty` (defined in both `_compat.py` and `_winconsole.py`), and `click.pager`.
- Under strict deterministic tie handling, B1 refuses to guess and marks all 94 cases as `AMBIGUOUS_NAME_COLLISION`, limiting its decision coverage to 89.96%.
- **Takeaway**: If an automated Code RAG system relied on simple symbol name matching, it would either misattribute 94 calls to unrelated implementations or forfeit coverage.

### 3. Git Rename Lineage (B2 & B3) vs. JANUS
- On pure `MOVE` cases where symbols maintain their exact name (1,288 of the 1,325 cases), Git file rename tracking plus symbol continuity (B3) recovers the moved symbol definitions, achieving **96.45% decision coverage**.
- **Transparent Analysis of Equivalence**: On pure `MOVE` events, B3 naturally matches JANUS because JANUS's definition of a `MOVE` edge is an explicit Git rename where the symbol is present in both old and new files.
- **Where JANUS Differs from B3**:
  In `benchmark/structural/real_cases.json`, 37 cases involve structural transformations beyond direct moves:
  - 34 `WRAPPER` cases (where a function was replaced by a one-expression forwarding wrapper).
  - 2 `ALIAS` cases (where a symbol was assigned as an alias to another function).
  - 1 `RE_EXPORT` case (where a module imported and re-exported a relocated symbol).
  In these non-MOVE events, B2 and B3 cannot trace the renamed or forwarded symbol, whereas JANUS's explicit AST forwarder and re-export engines resolve the forwarding target.

---

## 5. Artifact Manifest & Verification

All E3 artifacts strictly adhere to the conference sprint contract:

### Code & Tests:
- `experiments/conference/common/schema.py`: Shared prediction dataclass and CSV I/O routines.
- `experiments/conference/e3_baselines/schema.py`: Case normalization and loud validation functions.
- `experiments/conference/e3_baselines/baselines.py`: Implementation of B0, B1, B2, and B3.
- `experiments/conference/e3_baselines/run_baselines.py`: CLI experiment runner.
- `experiments/conference/e3_baselines/test_baselines.py`: Automated unit tests on synthetic Git fixtures (move, collision, no rename, symbol deletion, ambiguity).
- `tests/test_conference_baselines.py`: Pytest test forwarder ensuring integration with full test suite.

### Committed Results:
- `experiments/conference/e3_baselines/baseline_predictions.csv`: 5,301 rows (1 header + 5,300 predictions for 1,325 cases $\times$ 4 methods).
  - Fields: `case_id,method,mapped_target_path,mapped_target_symbol,identity_status,compatibility_status,evidence,error_code`.
- `experiments/conference/e3_baselines/baseline_comparison.csv`: Summary table with per-method denominators, mapped identities, ambiguous cases, unresolved cases, compatibility counts, and runtimes.

### Reproduction Command:
```bash
# Activate virtual environment
source /home/jyothika/.venv/bin/activate

# Execute all baselines on the 1,325 frozen cases
python experiments/conference/e3_baselines/run_baselines.py

# Run all unit tests and invariant checks
PYTHONPATH=. /home/jyothika/.venv/bin/pytest tests/test_conference_baselines.py experiments/conference/e3_baselines/test_baselines.py
```
