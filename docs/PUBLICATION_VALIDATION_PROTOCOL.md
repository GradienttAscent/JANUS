# Publication Validation Protocol

## Label Provenance

The frozen `benchmark/schema.json` retains `ground_truth_compatible` for compatibility. In mined records this legacy name means a JANUS STATIC-ONLY pseudo-label, not human ground truth or runtime evidence. New evaluation artifacts use distinct `janus_pseudo_label`, `human_label`, `runtime_label`, or `unsupported` states; no conversion between them is automatic.

The historical 100-case audit is preliminary only: its finalization script populated most labels from JANUS predictions and asserted expected aggregate totals. It must not be used as independent ground truth, an accuracy estimate, or a prevalence estimate.

LLM-generated annotations are not independent human ground truth. They are stored separately as `llm_label_A`, `llm_label_B`, and, if a third blinded model is used, `model_adjudicated_label`; they are never written to `human_label`.

## Blinded Validation Benchmark

`python -m experiments.mining.validation` regenerates a 100-case prediction-blinded package from the preserved unique-event starting sample. Annotators independently complete `annotator_A.json` and `annotator_B.json`. Agreement computation refuses blank labels and prediction-bearing input. Adjudication and benchmark freezing are permitted only after actual human annotations exist.

## Runtime Preparation

`runtime_validation_plan.json` contains a deterministic approximately 40-case evolution-type-stratified sample, selected before runtime execution. Raw records must retain command, environment, stdout, stderr, exception, exit code, target SHA, historical usage, target API, and evidence. Outcomes are `PASS`, `FAIL_COMPATIBILITY`, `SETUP_FAILURE`, `DEPENDENCY_FAILURE`, `TIMEOUT`, `UNSUPPORTED`, and `INCONCLUSIVE`; environment failures are never compatibility failures.
`experiments.mining.validation.runtime_summary` regenerates an aggregate only from completed raw outcome records and excludes non-executable outcomes from compatibility rates.

## Prevalence Preparation

`results/validation/prevalence/` is physically separate from validation. It selects one usage per eligible event then takes a seeded SHA-256 simple random sample, without pseudo-label quotas or balancing. It is frozen before labels exist and cannot support prevalence estimates until people annotate it.
