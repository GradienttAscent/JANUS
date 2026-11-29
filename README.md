<div align="center">

# JANUS

### 🔍 Compatibility-Aware Code RAG for Evolving Python APIs

**Retrieve the relevant. Reject the obsolete. Preserve the evidence.**

`Python` · `AST` · `Git Mining` · `Static Analysis` · `BM25` · `PyTorch` · `Code RAG`

*Exploring retrieval reliability at the intersection of software evolution and AI-assisted programming.*

</div>

---

## 👀 What is this?

JANUS is a research prototype that helps prevent coding assistants from retrieving outdated, incompatible Python code examples.

APIs evolve. Parameters disappear, signatures change, functions move, and yesterday's perfectly valid code becomes today's runtime error.

Traditional retrieval systems rank examples by relevance. But **relevant does not necessarily mean compatible**.

JANUS mines historical API changes from Git, retrieves code with its original provenance, and statically checks whether historical calls still bind to the target API signature.

Instead of throwing away every example associated with a changed API, it identifies which individual calls remain usable.

---

## 📊 At a glance

<div align="center">

| 9 | 15,387 | 700 | 2,269 |
|:---:|:---:|:---:|:---:|
| Repositories | Git commits | API evolution events | Historical usages |

| 94.74% | 100% | 95.09% |
|:---:|:---:|:---:|
| Harmful targets removed | Useful targets retained | Structural resolution coverage |

</div>

*Recorded experimental results within scoped evaluation protocols. Structural resolution coverage is not classification accuracy.*

---

## ✨ Highlights

| | |
|---|---|
| 🕰️ **Temporal awareness** | Mines historical API signatures and call sites directly from Git revisions. |
| 🔍 **Static compatibility** | Checks individual calls using Python-style argument binding. |
| 🧬 **Structural lineage** | Tracks API continuity through moves, aliases, wrappers and re-exports. |
| 📚 **Compatibility-aware retrieval** | Combines relevance ranking with static compatibility filtering. |
| 🧾 **Traceable evidence** | Preserves repository, commit, file, symbol and decision provenance. |
| 🛡️ **Conservative analysis** | Separates unsupported and uncertain cases from verified compatibility decisions. |
| 🧪 **Reproducible evaluation** | Frozen inputs, deterministic ranking, recorded artifacts and regression tests. |

---

## 🎯 Why does this matter?

Imagine a coding assistant retrieves an example written against an older version of a Python library.

The original API:

```python
def fetch_data(url, timeout=10):
    ...
```

A later revision removes the `timeout` parameter:

```python
def fetch_data(url):
    ...
```

Both historical examples may appear relevant to a retrieval system:

```python
fetch_data(url, timeout=30)
fetch_data(url)
```

JANUS evaluates them individually:

| Retrieved example | Decision | Reason |
|---|---|---|
| `fetch_data(url, timeout=30)` | ❌ DROP | Target signature does not accept `timeout`. |
| `fetch_data(url)` | ✅ KEEP | Arguments remain compatible. |

A simple API-change filter might discard both examples.

JANUS retains the compatible one.

**The goal is safer retrieval without unnecessarily sacrificing useful context.**

---

## 🏗️ How it works

```text
 Git repository / pinned revisions
               │
               ├──► AST definition extraction
               │           │
               │           ▼
               │    API signature evolution
               │           │
               ├──► Historical call-site extraction
               │           │
               │           ▼
               │    Import-aware resolution
               │           │
               ▼           ▼
        Provenance-preserving corpus
                       │
 Target API + Query ──► Exact API candidate pool
                       │
                       ▼
              BM25 / Dense ranking
                       │
                       ▼
            Static compatibility gate
                       │
              ┌────────┴────────┐
              ▼                 ▼
         KEEP context      DROP / Unsupported
              │                 │
              ▼                 ▼
       Filtered context    Exclusion reason
```

An optional structural lineage analysis layer incorporates Git rename evidence, aliases, wrappers and re-exports into compatibility analysis.

### Under the hood

- **Git mining:** compares AST-extracted definitions across parent and commit pairs to identify API evolution.
- **Call-site extraction:** uses import and alias information to attribute historical calls to their intended API.
- **Retrieval:** ranks historical examples within exact repository, file and symbol candidate pools.
- **Compatibility gate:** statically checks whether retrieved arguments bind to the target signature.
- **Structural lineage:** investigates whether callable identity persists across structural API changes.
- **Evaluation:** records provenance, compatibility decisions, exclusion reasons and retrieval metrics.

---

## 🔬 What JANUS understands

### Signature evolution

JANUS implements static checks for several common Python API compatibility failures.

| API change or call condition | Analysis |
|---|---|
| Removed parameter | Detects invalid keyword usage |
| Renamed parameter | Detects obsolete keyword names |
| New required parameter | Detects missing arguments |
| Excess positional arguments | Detects invalid positional binding |
| Positional-only parameter | Detects incorrect keyword usage |
| Duplicate argument binding | Detects multiple values for one parameter |
| Unknown keyword | Checks whether the target signature accepts it |
| Dynamic `*args` / `**kwargs` expansion | Conservatively excludes unsupported cases |

Compatibility is evaluated at the signature level. A successful binding does not guarantee identical runtime behavior.

### Structural evolution

APIs do not always remain in the same file or retain the same name.

JANUS also investigates structural continuity through:

- Git-backed file moves and renames.
- Callable aliases.
- Wrapper functions.
- Module re-exports.
- Ambiguous callable identity.

When continuity cannot be established reliably, the analysis preserves uncertainty instead of assuming compatibility.

---

## 🧠 Retrieval in a nutshell

JANUS separates two questions that are often treated as one:

1. **Is this code relevant to the query?**
2. **Is this code compatible with the target API?**

Relevance is evaluated through:

- **BM25:** lexical ranking over historical code examples.
- **Deterministic dense retrieval:** seeded random-projection representations ranked using cosine similarity.

The static compatibility gate then evaluates retrieved calls against the target signature.

```text
Relevant example
       │
       ▼
Resolve target API
       │
       ▼
Validate argument binding
       │
       ├── Compatible ─────► KEEP
       ├── Incompatible ───► DROP
       └── Unsupported ─────► Conservative exclusion
```

The dense baseline is intentionally reproducible and does not use a pretrained code encoder.

---

## 📈 Experimental results

### Repository mining

| Metric | Result |
|---|---:|
| Python repositories | 9 |
| Git commits mined | 15,387 |
| API evolution events | 700 |
| Historical usages extracted | 2,269 |

The mined corpus preserves historical signatures, source blobs, call sites and Git provenance.

📄 [Mining report](results/mining/mining_report.json)

### Retrieval performance

| Method | Recall@5 | MRR |
|---|---:|---:|
| **BM25** | **0.64** | **0.4215** |
| Deterministic dense retrieval | 0.61 | 0.3990 |

📄 [Retrieval metrics](results/retrieval/metrics.json)

### Does compatibility filtering help?

In the recorded BM25@5 evaluation:

```text
Harmful retrieval targets

Before filtering   ███████████████████  38
After filtering    █                     2

Useful retrieval targets

Before filtering   █████████████        26
After filtering    █████████████        26
```

| Metric | Result |
|---|---:|
| Harmful targets removed | 36 / 38 |
| Harmful-target removal rate | **94.74%** |
| Useful targets retained | **26 / 26** |
| Useful-target retention rate | **100%** |

The evaluation is restricted to independently audited target slots within exact-API candidate pools. These results do not establish repository-wide retrieval safety or downstream code-generation accuracy.

### Structural lineage

| Outcome | Cases |
|---|---:|
| Total cases | 1,325 |
| Resolved | 1,260 |
| Abstentions | 19 |
| Unsupported | 46 |
| **Resolution coverage** | **95.09%** |

Among resolved cases, 1,259 were classified as compatible and one as incompatible.

Resolution coverage measures the ability to produce a structural and static resolution, not whether every classification is correct.

📄 [Structural composition results](results/structural/lineage_static_composition.json)

<details>
<summary><b>🧪 Controlled compatibility and runtime experiments</b></summary>

### Controlled compatibility

The static compatibility core achieved:

- **25/25** correct classifications.
- Accuracy: **1.0**
- F1 score: **1.0**

These are curated fixture results, not generalization estimates.

### Retrieval pilot

Across five controlled scenarios and 15 retrieval slots:

- Incompatible slots before filtering: **5**
- Incompatible slots after filtering: **0**

### Runtime validation

Four cases were successfully evaluated at runtime, all compatible and passing.

The remaining cases encountered:

- 16 setup failures.
- 13 dependency failures.
- 17 unsupported cases.

No incompatible case was successfully evaluated at runtime, so the available evidence cannot establish two-class runtime classification accuracy.

**Artifacts:**

- [Controlled compatibility metrics](results/core/metrics.json)
- [Retrieval pilot](results/core/retrieval_pilot.json)
- [Runtime validation report](results/structural/runtime_validation_report.md)

</details>

---

## 🛡️ Reliability by design

JANUS treats uncertainty and evaluation correctness as first-class concerns.

| Failure mode | Safeguard |
|---|---|
| Similarly named APIs in different files | Exact repository, file and symbol matching |
| Outdated historical calls | Static signature-binding checks |
| Ambiguous callable identity | Conservative structural resolution |
| Unsupported dynamic arguments | Explicit unsupported outcomes |
| Analysis failures mistaken for incompatibility | Separate analysis-error classifications |
| Experimental label leakage | Label non-observability tests |
| Overlapping experimental groups | Group-disjoint and template-disjoint split checks |
| Irreproducible results | Frozen inputs, deterministic ranking and recorded artifacts |

The system distinguishes relevance, compatibility, structural coverage and runtime correctness rather than treating them as interchangeable measures.

---

## 🚀 Quick start

**You'll need:** Python 3.10+, Git and PyTorch 2.0+.

```bash
git clone https://github.com/GradienttAscent/JANUS.git
cd JANUS

python -m venv .venv
```

Activate the virtual environment.

**Windows PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
```

### Try the compatibility-aware retrieval pilot

```bash
python -m experiments.core.retrieval_pilot
```

### Run the repository retrieval evaluation

```bash
python experiments/retrieval/evaluate_repository_retrieval.py
```

This regenerates repository retrieval evaluation artifacts. Existing recorded results are available under `results/`.

### Run targeted tests

```bash
python -m pytest -q tests/test_core_compatibility.py tests/test_structural.py tests/test_validation.py
```

Latest targeted audit:

```text
24 passed in 0.31s
```

This covers selected compatibility, structural analysis and validation tests, not the entire repository test suite.

---

## 🗂️ Repo map

```text
janus/
├── analysis/       Static signature compatibility
├── evolution/      Git mining and API evolution
├── retrieval/      Ranking, filtering and evaluation
└── structural/     Structural lineage and composition

experiments/
├── core/           Controlled compatibility experiments
├── retrieval/      Repository retrieval evaluation
├── structural/     Structural and runtime validation
├── generation/     Downstream generation experiments
└── conference/     Additional ML experiments

results/
├── core/           Controlled experiment artifacts
├── mining/         Repository mining reports
├── retrieval/      Retrieval metrics
├── structural/     Lineage and runtime evidence
└── generation/     Generation artifacts

tests/              Regression and validation tests
requirements.txt    Python dependencies
pyproject.toml      Project configuration
```

### Key implementation files

| Component | Source |
|---|---|
| Git mining | [`git_miner.py`](janus/evolution/git_miner.py) |
| Static compatibility | [`compatibility.py`](janus/analysis/compatibility.py) |
| Retrieval gate | [`gate.py`](janus/retrieval/gate.py) |
| BM25 ranking | [`bm25.py`](janus/retrieval/bm25.py) |
| Dense ranking | [`dense.py`](janus/retrieval/dense.py) |
| Retrieval evaluation | [`evaluate.py`](janus/retrieval/evaluate.py) |
| Git-backed lineage | [`git_lineage.py`](janus/structural/git_lineage.py) |
| Structural composition | [`composition.py`](janus/structural/composition.py) |

---

## ⚠️ What JANUS does not claim

JANUS is a research prototype, not a complete Python compatibility verifier.

- Signature compatibility does not establish behavioral equivalence.
- General method resolution and dynamic dispatch remain limited.
- Dynamic imports, star imports and reflective resolution are unsupported.
- Dynamic argument expansions are conservatively excluded.
- Retrieval experiments currently operate within exact-target API candidate pools.
- Structural resolution coverage is not classification accuracy.
- Runtime validation remains exploratory.
- Downstream code-generation quality improvements have not yet been established.

Experimental results should be interpreted within their respective evaluation protocols.

---

## 🔭 What's next?

- Repository-wide compatibility-aware retrieval.
- Learned code embeddings and hybrid ranking.
- Broader interprocedural callable resolution.
- Compatibility-aware context selection for coding agents.
- Larger-scale runtime validation.
- Downstream code-generation correctness evaluation.
- Measuring the trade-off between retrieval safety and useful-context coverage.

---

## 🛠️ Built with

| Technology | Purpose |
|---|---|
| Python | Core implementation and experimentation |
| AST | Static definition and call-site analysis |
| Git | Historical API evolution and provenance |
| BM25 | Lexical code retrieval |
| Random projection | Deterministic dense retrieval |
| PyTorch | Additional ML experiments |
| Pytest | Regression and correctness validation |

---

<div align="center">

**Code evolves. Retrieved knowledge should keep up.**

*JANUS — Exploring more reliable code retrieval through provenance, static analysis and compatibility-aware context selection.*

</div>
