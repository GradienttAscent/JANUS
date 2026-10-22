# JANUS ML Extension

## Status

Implemented functionality: a CPU-only PyTorch binary classifier, AST/signature/lineage feature extraction, train-only standardization, group-overlap checks, deterministic training, checkpoint writing, and a synthetic smoke test.

Unvalidated research hypothesis: independently labelled real repository evolution events may let a learned classifier complement static JANUS evidence. This repository does not contain a valid real supervised dataset for that claim. The smoke fixture is synthetic and its output must never be reported as research performance.

## Architecture

The classifier is `CompatibilityMLP`: `16` inference-time numeric features -> `Linear(16, 16)` -> ReLU -> dropout `0.1` -> `Linear(16, 1)`. The output is an incompatibility logit. Training uses CPU PyTorch, AdamW (learning rate `1e-3`, weight decay `1e-4`), `BCEWithLogitsLoss`, fixed seed `20261022`, and early stopping on validation loss (maximum 200 epochs, patience 20). The best validation-loss state is restored.

Features are derived only from the historical definition, target definition, historical call, declared structural event type, and lineage-evidence flag available at inference time. They include parameter and required-parameter counts, positional/keyword call counts, vararg flags, missing-required and unknown-keyword lower bounds, API-change and lineage flags, and event-type indicators. The extractor rejects labels, JANUS predictions, static outcomes, runtime labels, and pseudo-label fields.

## Synthetic Smoke Test

The fixture under `fixtures/` is explicitly synthetic. It demonstrates only that CPU training, checkpoint serialization, preprocessing, and inference execute.

```powershell
python -m experiments.conference.ml_extension.train --train experiments/conference/ml_extension/fixtures/synthetic_train.json --validation experiments/conference/ml_extension/fixtures/synthetic_validation.json --checkpoint .janus_ml_smoke.pt --epochs 8 --patience 3
python -m pytest -q tests/test_ml_extension.py
```

Do not interpret the printed validation loss or synthetic predictions as accuracy, a JANUS comparison, or evidence of improvement.

## Independent Annotation Requirements

Real records must have a manually adjudicated `compatibility_label` of `compatible` or `incompatible`, an `independent_label_provenance` value identifying the annotation/adjudication source, and a `split_group`. Labels must be created prediction-blind: annotators may inspect source, commits, and executable evidence, but not JANUS, baseline, model, LLM, or pseudo-label outputs. Retain reviewer IDs, rationales, evidence references, annotation timestamps, and an adjudication trail. Exclude uncertain, unsupported, and unreviewed cases from binary supervised labels; report them separately.

The loader rejects JANUS pseudo-labels, legacy `ground_truth_compatible`, invalid historical human-audit data, unreviewed E4 fields, and runtime or static predictions. The existing repository artifacts must not be converted to this schema without new independent adjudication.

## Leakage-Safe Evaluation Protocol

1. Freeze examples and independent labels before model development; define one `split_group` per repository or evolution event.
2. Partition groups into train, validation, and test with no group appearing in more than one partition. Prefer held-out repositories when enough independently labelled repositories exist.
3. Fit feature standardization and all learned parameters on training only. Select architecture, stopping point, threshold, and any hybrid rule on validation only.
4. On the frozen test set, evaluate static-only, ML-only, and any hybrid on exactly the same cases. Do not tune thresholds or hybrid weights on test data.
5. Report incompatible-class precision, recall, F1, balanced accuracy, confusion matrices, resolved/abstained counts, partition sample counts, label provenance, and group composition. Report uncertainty appropriate to the number of independent groups.
6. Define a hybrid before test evaluation, for example validation-selected combination of static evidence and ML probability. Preserve its selected rule and validation results. Do not claim improvement over JANUS, MemStrata, or any other system unless directly evaluated on that same frozen test set.

## Real Training Command

After collecting compliant, separately frozen files, run:

```powershell
python -m experiments.conference.ml_extension.train --train path/to/train.json --validation path/to/validation.json --checkpoint results/ml_extension/model.pt
```

`train.py` does not evaluate a test set. A test evaluator and static/hybrid comparison should be added only after independently adjudicated held-out data exists.
