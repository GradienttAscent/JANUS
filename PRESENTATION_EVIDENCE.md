# JANUS Presentation Evidence

## Claim Discipline

This document separates implemented functionality, measured evidence, and research hypotheses.

- **Verified base-system claims** are limited to the named artifacts below and their stated denominators/oracles.
- **ML extension status:** a controlled synthetic reranking study has been run. There is no independently labelled real-world ML training set, real-world held-out ML evaluation, static-versus-ML comparison, or hybrid result.
- **Not evidence:** V2 mined labels are JANUS static-only pseudo-labels; the historical 100-case audit is explicitly invalid for accuracy/prevalence; unreviewed E4 labels are not ground truth. See `README.md`, `docs/PUBLICATION_VALIDATION_PROTOCOL.md`, and `experiments/conference/e4_hardcases/README.md`.

## 1. Research Problem And Motivation

**Problem.** Code retrieval across repository evolution can return a historically relevant snippet whose call is incompatible with the current API. Recency and change detection are insufficient: an API can change while an old call remains valid, or appear similar while the old call breaks.

**MemStrata-inspired retrieval framing.** JANUS is motivated by the broader idea of retrieving useful historical code under change. JANUS adds a compatibility gate: retrieve candidates, recover the current target API where possible, then retain only candidates whose historical calls are compatible with the target signature. This is an architectural motivation, not a direct replication or comparison with MemStrata.

**Verified JANUS claims.** JANUS implements compatibility-aware historical-code filtering, static signature analysis, Git-based structural lineage recovery, and bounded controlled/source/Git/runtime evaluations.

**Hypotheses, not verified claims.**

- A learned classifier trained on future independently adjudicated data may complement static evidence.
- A learned or hybrid approach may improve over static JANUS on a shared frozen test set.
- JANUS may outperform MemStrata or any other external system.

No direct MemStrata evaluation exists in this repository. Do not claim a performance gain over MemStrata.

## 2. Original JANUS Architecture

1. Mine historical Python API evolution and in-repository call sites from Git history.
2. Retrieve historical/current code candidates using BM25 or deterministic dense retrieval.
3. Apply the V1 static compatibility validator to a historical call and current target signature. It emits KEEP/DROP-style evidence for resolvable calls and abstains/marks unsupported cases conservatively.
4. For structural evolution (moves, wrappers, aliases, re-exports), recover a target symbol using Git and target-source evidence, then re-run static compatibility on the mapped target.
5. Pass compatible retrieval evidence to the generation/evaluation pipeline; unresolved/unsupported cases remain visible rather than being converted into positive decisions.

Architecture sources: `README.md`, `janus/structural/composition.py`, and `janus/structural/evaluate.py`.

## 3. New PyTorch MLP Extension

**Implemented architecture.** `CompatibilityMLP` is a CPU-only binary classifier with 16 numeric inputs, `Linear(16,16)`, ReLU, dropout `0.1`, and `Linear(16,1)`. Its scalar output is an incompatibility logit.

**Inference-time features.** `experiments/conference/ml_extension/features.py` derives 16 values from the historical definition, target definition, historical usage AST, declared structural-event type, API-change flag, and lineage-evidence flag:

- historical/target/required parameter counts;
- positional and keyword call counts;
- varargs and `**kwargs` flags;
- missing-required and unknown-keyword lower bounds;
- API-change and lineage-evidence indicators;
- one-hot MOVE, WRAPPER, ALIAS, RE_EXPORT, and OTHER event indicators.

The extractor rejects labels, JANUS decisions, pseudo-labels, static outcomes, and runtime labels. Standardization is fit only on training rows. Training rejects pseudo-label fields, requires a `split_group`, and rejects training/validation group overlap.

**Training workflow.** `experiments/conference/ml_extension/train.py` uses CPU tensors, seed `20261022`, deterministic PyTorch algorithms, AdamW (`lr=0.001`, `weight_decay=0.0001`), `BCEWithLogitsLoss`, up to 200 epochs, and validation-loss early stopping with patience 20. The best validation-loss weights are restored and checkpointed. Validation selects stopping only; this code does not evaluate a test set.

**Synthetic implementation verification only.** The fixtures contain 4 synthetic training rows and 2 synthetic validation rows:

- `experiments/conference/ml_extension/fixtures/synthetic_train.json`
- `experiments/conference/ml_extension/fixtures/synthetic_validation.json`

The smoke command and five ML-extension tests executed successfully. This proves that training, preprocessing, checkpointing, and inference run; it is not a research training outcome, accuracy result, JANUS comparison, or performance gain.

```powershell
python -m experiments.conference.ml_extension.train --train experiments/conference/ml_extension/fixtures/synthetic_train.json --validation experiments/conference/ml_extension/fixtures/synthetic_validation.json --checkpoint .janus_ml_smoke.pt --epochs 8 --patience 3
python -m pytest -q tests/test_ml_extension.py
```

**Controlled synthetic reranking result.** `experiments/conference/ml_extension/controlled_study/run.py` generated 252 train, 84 validation, and 84 held-out test candidates from disjoint source-generation templates (3/1/1 templates respectively), with 12 ambiguous candidates per split excluded from BCE and pairwise supervised loss. The held-out binary denominator is 72 candidates (36 compatible, 36 incompatible) across 12 identical candidate pools. With seed `20261022`, AdamW (`lr=0.01`, `weight_decay=0.0001`), and early stopping, logistic regression, the joint two-branch reranker, and a conservative source-only static signature-binding baseline each obtain incompatible-class precision/recall/F1 of 1.000 (TP=36, FP=0, TN=36, FN=0). The static baseline abstains on the 12 starred/dynamic candidates. Removing structural features from the two-branch model gives precision=0.500, recall=0.639, F1=0.561; removing retrieval features or pairwise loss does not change the perfect binary result. Raw BM25 ranks an incompatible candidate first in 1/12 queries; the joint model and static binding do so in 12/12, reflecting the study's incompatibility-first ranking objective.

This is controlled source-authored mechanism evidence only. The template families are intentionally simple and directly expose signature-binding facts, so the tied perfect scores do not establish an ML improvement over static JANUS, retrieval quality, calibration, real-world generalization, or a MemStrata comparison. Reproducible artifacts are `experiments/conference/ml_extension/controlled_study/metrics.json`, `results_table.csv`, `loss_curves.csv`, `loss_curves.svg`, and `two_branch_joint.pt`.

**JANUS-Hard controlled study.** `experiments/conference/ml_extension/janus_hard/run.py` freezes 11 source-authored mechanisms before evaluation: direct signature evolution, forwarding wrappers, aliases, dynamic argument expansion, and incomplete lineage. Train/validation/test use disjoint API-family templates (165/110/110 cases); each held-out set has 50 compatible and 60 incompatible reference labels. JANUS and source binding receive the same exposed target identity/source, historical call, and lineage evidence. ML receives only AST/signature/lineage-derived features plus target-availability and dynamic-call flags, never labels, JANUS outcomes, hidden target source, or runtime outcomes. Three fixed seeds (`20261022` through `20261024`) use the same fixed threshold; the hybrid rule was fixed before test evaluation: retain JANUS decisions and apply MLP only to JANUS abstentions.

On the 110-case held-out set, JANUS static resolves 70/110 (63.6%), abstains on 40, and has incompatible F1=0.500, recall=0.333 (20 TP, 0 FP, 20 TN, 10 FN among resolved outcomes; all-case balanced accuracy=0.367; Wilson 95% interval for incompatible recall=[0.227, 0.459]). Source-only binding resolves 50/110 and has the same all-case F1/recall. Logistic regression and the MLP tie: mean incompatible F1=0.918, recall=0.944, balanced accuracy=0.906, and full coverage; seed-level MLP F1 is 0.909, 0.923, and 0.923. The fixed hybrid is worse: mean F1=0.707, recall=0.611, balanced accuracy=0.639. Removing signature features lowers MLP mean F1 to 0.714 and balanced accuracy to 0.617; removing lineage features gives F1=0.923 and balanced accuracy=0.900.

False-positive inspection is saved in `janus_hard/metrics.json`: the full MLP/logistic models make no false positives for seed `20261022`, but classify all 10 held-out `lineage_missing_ok` cases as incompatible for the other two seeds. JANUS’s 10 resolved false negatives are `forward_reject` wrappers: the public wrapper accepts `**kwargs`, while its effective callee requires an unforwarded `token`. This shows a controlled capability gap, but not a statistically or practically meaningful real-world ML advantage: the benchmark is source-authored, small, and its labels are not external behavior labels. The MLP also does not outperform logistic regression, and the hybrid rule regresses materially. Artifacts include `dataset.json`, `metrics.json` with confusion matrices/Wilson intervals/false positives, and per-seed `learning_curves.csv`.

**Compatibility-aware retrieval reranking follow-up.** `experiments/conference/ml_extension/compatibility_retrieval/run.py` builds frozen, candidate-disjoint query groups from the same JANUS-Hard source-authored mechanisms because no independently labelled real grouped retrieval corpus exists. It uses disjoint train/validation/test API-family templates (15/10/10 queries; 165/110/110 candidates), identical candidate pools, actual JANUS structural composition as the static gate, BM25, and AST/signature/lineage plus BM25 learned fusion. The predeclared learned score is `BM25 - predicted incompatibility`; static filtering removes only candidates JANUS labels incompatible and retains abstentions. Three seeds use AdamW and BCE; checkpoints, split manifest, metrics, and loss curves are saved beside the runner.

At K=3 on 10 held-out controlled queries, BM25 has compatible-query recall=10/10, 20 incompatible candidates in 30 retrieved slots (66.7%), MRR=0.600, and nDCG=0.331. BM25 plus static JANUS has 14/30 incompatible slots (46.7%), MRR=0.800, nDCG=0.553; JANUS resolves 70/110 candidates. Logistic fusion yields 0/30 incompatible slots, MRR=1.000, nDCG=1.000 for all three seeds (classification F1=0.968). Neural fusion also yields 0/30 incompatible slots, MRR=1.000, nDCG=1.000 for all seeds (classification F1=0.909--0.923); it does not improve on logistic fusion. Removing structural features regresses mean incompatible slots to 17.3/30, MRR=0.667, and nDCG=0.420. This experiment is saturated and mechanically generated, so it is not statistically or practically meaningful evidence of a learned-reranking advantage, real-world retrieval utility, or any MemStrata comparison.

## 4. Verified Experimental Evidence

All results below retain their original scope. None is ML performance.

| Evidence | Exact source | Denominator and verified result | Claim boundary |
|---|---|---|---|
| Core controlled compatibility | `results/core/metrics.json` | 25 controlled cases. STATIC-ONLY and JANUS CORE: 25/25 accuracy, confusion matrix TP=13, FP=0, TN=12, FN=0. CHANGE-ONLY: 16/25 accuracy. | Controlled source-authored cases; not real-world generalization. STATIC-ONLY and JANUS CORE have no disagreements. |
| Curated real core cases | `results/core/real_metrics.json` | 10 curated cases. STATIC-ONLY and JANUS CORE: 10/10 accuracy, TP=5, FP=0, TN=5, FN=0. CHANGE-ONLY: 5/10 accuracy. | Small curated set; no claim of repository-scale evidence. |
| Controlled retrieval pilot | `results/core/retrieval_pilot.json` | 5 scenarios, 15 retrieved slots. 5 incompatible retrieved before JANUS filtering; 0 after. Compatible historical retention=5/5; harmful removal=5/5. | Demonstration with controlled cases plus one real evolution event; not an external benchmark. |
| Controlled structural benchmark | `experiments/conference/controlled_benchmark/RESULTS.md` | 10 rows/method; 8 determinate oracle cases. B1 exact 6/8, B2 7/8, JANUS 8/8; JANUS abstentions=1/10. | Source-authored synthetic benchmark. |
| Capability-focused structural benchmark | `experiments/conference/capability_evaluation/RESULTS.md` | 10 synthetic fixtures; JANUS identity TP=7, FP=0, FN=2, precision=100%, recall=77.78%; compatibility correct=7/9; coverage=7/10; incompatible detected=1/3. | Static signature binding, not runtime behavior. |
| Heldout evolution benchmark | `experiments/conference/heldout_evolution/RESULTS.md` | 24 source-authored synthetic histories, 16 scored after 8 indeterminate controls. JANUS exact=16/16, mapped=20/24, compatible=8, incompatible=8, abstain/unsupported=8. | Synthetic only; preserves abstentions and excludes indeterminate controls. |
| Controlled historical retrieval ablation | `experiments/conference/historical_retrieval_ablation/RESULTS.md` | 3 controlled cases. D_JANUS correct identity=3/3, compatible retained=1/1, incompatible retained=0/1, abstained=1/3. | Explicitly synthetic controlled evidence only, not V3/SOTA/real-world generalization. |
| Real-history source/Git adjudication | `experiments/conference/real_history_audit/RESULTS.md` | 40 selected, 36 frozen/re-verified, 33 evaluable, 3 UNVERIFIABLE. JANUS exact=33/33; B1=31/33; B2/B3=33/33. All 33 evaluable labels are MATCH/COMPATIBLE and 0 are MATCH/INCOMPATIBLE. | Deterministic source/Git adjudication, not blinded multi-reviewer annotation or runtime behavioral testing; no incompatible class is evaluated. |
| Structural lineage coverage | `results/structural/lineage_static_report.md` | 1,325 real-history structural candidates. Direct static resolved 13/1,325; lineage-static resolved 1,260/1,325 (95.09%); 1,247 direct abstentions became resolved. Output composition: 1,259 compatible, 1 incompatible, 19 abstained, 46 unsupported. | Resolution/coverage only, not compatibility accuracy. |
| Structural ablation | `experiments/conference/e5_ablations/ablation_results.json` | The fixed N=1,325 is retained across 6 configurations. Resolved counts: Direct STATIC=13; MOVE-only=1,255; Disable RE_EXPORT=1,259; Disable WRAPPER=1,256; Disable ALIAS=1,260; full LINEAGE -> STATIC=1,260. | Component-isolation coverage analysis, not a correctness or accuracy result. |
| Runtime validation | `results/structural/runtime_validation_results.json` and `results/structural/runtime_validation_report.md` | Deterministically selected N=50; evaluable N=4. PASS_COMPATIBLE=4, FAIL_COMPATIBILITY=0, setup failures=16, dependency failures=13, unsupported=17. | Four literal calls executed successfully; incompatible-class precision/recall are not estimable. This is narrow executable evidence, not general two-class accuracy. |

**Excluded result artifacts.** Do not present `results/retrieval/metrics.json` as verified independent evidence: its stated 100-case audit conflicts with the repository’s explicit protocol that this historical audit is preliminary and derives most labels from JANUS predictions. Do not use mined `ground_truth_compatible` fields, invalid human-audit rows, or unreviewed E4 labels for accuracy or ML training.

## 5. Limitations And Required Next Evidence

- No independently adjudicated, prediction-blind real-world binary labels are currently available for supervised ML training or held-out ML evaluation.
- The MLP has not been trained or evaluated on real independently labelled data and has no real-world threshold selection, hybrid rule, calibration analysis, or comparison against static JANUS.
- JANUS-Hard is a frozen controlled synthetic stress test, not executable or externally adjudicated real-world behavior. Its controlled ML-static gap may reflect known source-analysis blind spots and does not establish practical deployment benefit.
- No direct MemStrata implementation, dataset alignment, or shared-test comparison exists.
- Most structural real-history evidence is coverage/resolution, not correctness. The runtime sample yields only 4 evaluable compatible cases and zero evaluable incompatible cases.
- Current static analysis is Python-focused and limited to statically resolvable in-repository calls; variadic/dynamic cases are conservatively unsupported or abstained.
- Synthetic controlled benchmarks establish mechanism behavior, not external validity.

**Needed before an ML performance claim.** Freeze prediction-blind human/adjudicated labels with provenance; group-disjoint train/validation/test splits by repository or evolution event; fit preprocessing on train only; choose threshold and hybrid rule on validation only; compare static-only, ML-only, and hybrid on the same frozen test cases; report incompatible-class precision/recall/F1, balanced accuracy, confusion matrices, sample counts, abstentions, and uncertainty. Requirements and leakage controls are documented in `experiments/conference/ml_extension/README.md`.

## 6. Seven-Slide Outline

1. **Problem:** historical retrieval under API evolution; relevance is not compatibility.
2. **JANUS idea:** retrieve -> recover lineage -> static compatibility gate -> safe evidence for generation.
3. **Original architecture:** V1 through V5 pipeline and conservative abstention behavior.
4. **What is verified:** controlled, source/Git, coverage, and runtime evidence with scope labels.
5. **ML extension:** CPU MLP, 16 inference-time features, AdamW/BCE, early stopping, leakage guards.
6. **Honest ML status:** controlled synthetic mechanism study only; no real supervised result; required evaluation protocol.
7. **Takeaway and next step:** JANUS is a compatibility-aware retrieval system with bounded evidence; collect independent labels before testing the ML hypothesis.

## 7. Likely Professor Questions

1. **What does JANUS contribute beyond retrieving recent code?**
   It checks whether a historical call binds to the current target API and uses lineage recovery when a symbol moved or was forwarded. It does not equate change with incompatibility.

2. **Does JANUS prove semantic or runtime compatibility?**
   No. Its primary decision is static signature compatibility. The runtime experiment provides executable evidence for only 4 compatible calls, not semantic correctness or general two-class accuracy.

3. **Why does the system abstain?**
   A move, wrapper, alias, dynamic call, or unresolved target can make a confident decision unsafe. JANUS preserves abstain/unsupported states instead of fabricating a binary label.

4. **What is the strongest real-history evidence?**
   The 1,325-candidate lineage analysis establishes coverage, and the 50-case runtime study has 4 independently executable compatible calls. The 36-case source/Git audit is deterministic adjudication, not multi-reviewer human validation.

5. **Why are some reported accuracies 100%?**
   They are bounded by their small controlled or one-class source/Git denominators. They should not be interpreted as real-world generalization or as evidence against a broad benchmark.

6. **Why not train on 2,269 mined cases?**
   Their labels are JANUS V1 static-only pseudo-labels. Training on them would reproduce the system’s own decisions and create circular evaluation.

7. **Is the PyTorch model a research result?**
    Only as controlled-synthetic mechanism evidence. It has no real independently labelled training or test result, and the controlled study shows no improvement over the source-only static binder.

8. **How is leakage prevented in the ML extension?**
   Features reject labels and JANUS/static/runtime prediction fields, preprocessing is fit on training data only, and overlapping train/validation `split_group` values cause an error. The proposed test split must also be group-disjoint.

9. **Why an MLP instead of a larger model?**
   The extension is intentionally small and CPU-only because no valid real label corpus exists yet. A larger model would add capacity without resolving the data-provenance problem.

10. **How would you compare with MemStrata fairly?**
   Implement or obtain MemStrata under the same retrieval corpus and frozen independently labelled test set, use identical candidate pools and denominators, preserve abstentions, and report the same metrics. Until then, no comparative claim is justified.
