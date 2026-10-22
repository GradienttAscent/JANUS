# ML Deep Dive

## Code and inputs

`features.py:20-25` extracts 16 source-available values: historical/target/required parameter counts; positional/keyword counts; target vararg/varkw flags; missing-required and unknown-keyword bounds; API-change/lineage flags; five event one-hots. It rejects label, JANUS/static/runtime, and pseudo-label fields (`:14-32`). `FeaturePreprocessor` fits mean/scale only on training records (`:95-109`).

`CompatibilityMLP` is `Linear(d,16) -> ReLU -> Dropout(.1) -> Linear(16,1)` and emits an incompatibility logit (`model.py:9-22`). Base smoke use is d=16. JANUS-Hard appends two access/dynamic flags (d=18); fusion retrieval appends BM25 (d=19). The controlled two-branch model is distinct: structural `16->16->ReLU`, retrieval `3->8->ReLU`, concatenation `24->12->ReLU->Dropout(.1)->1` (`controlled_study/run.py:151-159`).

For input x, `[IMPLEMENTED]` `z=W2 Dropout(ReLU(W1 x+b1))+b2`, `p=sigmoid(z)`, BCE `-mean[y log p+(1-y)log(1-p)]`. Generic trainer: CPU, seed 20261022, AdamW lr .001, weight decay .0001, max 200/patience 20 (`train.py`). Controlled studies use lr .01, decay .0001, max 200/patience 25. AdamW is `theta <- theta - alpha(mhat/(sqrt(vhat)+eps)+lambda theta)`.

Controlled two-branch additionally implements `[IMPLEMENTED]` hinge `mean max(0,.25+z_compatible-z_incompatible)` within query, added at weight .5 (`controlled_study/run.py:185-233`). It predicts incompatibility; its reported retrieval sorting is incompatibility-first, so it is not safe retrieval utility evidence.

## Faithful training/inference pseudocode

```text
fit scaler on train only; for epoch <= 200:
  logits=model(train_x); loss=BCE(logits,y) [+ .5 pairwise]
  loss.backward(); AdamW.step()
  stop after 25/20 non-improving validation epochs; restore best state
inference: standardize with train scaler; sigmoid(logit); incompatible iff p >= .5
```

## Verified outcomes and limits

Controlled study: 252/84/84 total rows, 216/72/72 binary and 36/12/12 ambiguous. Test: logistic, two-branch, no-retrieval, BCE-only, and source-only static each TP=36 FP=0 TN=36 FN=0, F1=1.000; no-structural F1=.561 (`controlled_study/metrics.json`). This verifies execution and a structural signal on repeated synthetic archetypes, not ML superiority or real generalization.

JANUS-Hard: 165/110/110 synthetic cases, three seeds. JANUS F1=.500/coverage=.636; logistic and MLP mean F1=.918; hybrid=.707. Every mechanism appears in every split, so this is interpolation, not unseen-mechanism generalization. Fusion retrieval is likewise the same controlled mechanisms and saturates at 0 incompatible top-3 for logistic and neural; neural does not beat logistic.

Commands: `python -m experiments.conference.ml_extension.train ...`; `python -m experiments.conference.ml_extension.controlled_study.run`; `python -m experiments.conference.ml_extension.janus_hard.run`; `python -m experiments.conference.ml_extension.compatibility_retrieval.run`.
