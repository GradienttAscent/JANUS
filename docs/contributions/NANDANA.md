# Nandana Handoff

## Structural API Compatibility

`janus.structural.lineage.StructuralLineageDetector` compares one historical
Python function definition, one target definition, and one historical call. It
returns `StructuralAnalysis`, which contains a canonical `CompatibilityResult`
only for a safe compatible or incompatible decision. Unsupported and parser
failure states do not become `KEEP` or `DROP` decisions.

Supported deterministic checks are parameter addition/removal, required versus
optional parameters, target-call binding, and simple (`int`, `str`, `float`,
`bool`, `bytes`, `None`) annotation changes for literal call values. Parameter
identity is not inferred from same-index signature changes: without independent
lineage evidence, a possible rename remains a neutral signature change. Changed
return annotations require an explicit consumer expectation.

The detector does not accept benchmark records, case IDs, categories, labels,
or ground-truth reasons. `janus.structural.evaluate.predict_case` passes only
the old and target definitions, historical call, symbol, and optional return
expectation. Evaluation reads ground truth only after prediction.

## Benchmark And Evaluation

`benchmark/controlled/structural_cases.json` contains schema-valid controlled
fixtures. The `janus-controlled` revision names identify inline controlled API
fixtures, following the existing controlled benchmark convention; they do not
claim to be third-party Git revisions. These records are not mined corpus
entries, so retrieval does not load or evaluate them.

`evaluate_cases` computes total, evaluated, unsupported, analysis-error,
correct, incorrect, confusion matrix, accuracy, precision, recall, and F1 from
predictions and labels. Accuracy and classification metrics exclude unsupported
and analysis-error cases; those counts are reported separately. No metrics are
committed or hard-coded in documentation.

Run:

```bash
python -m pytest tests/test_structural.py
```

## Integration And Limitations

The detector uses `janus.models.CompatibilityResult` and `Decision` for
determinate results. It is intentionally separate from V3 repository retrieval:
the retrieval corpus is loaded only from `benchmark/mined`, whose records have
real mined provenance. No retrieval filter or mining path consumes V5 yet.

Unsupported cases include `*args` and `**kwargs` expansions, non-literal values
for changed parameter types, annotations outside the simple-type subset, changed
return annotations without a consumer expectation, and ambiguous call
extraction. Unsupported cases produce no compatibility decision and are excluded
from the controlled-fixture accuracy, precision, recall, and F1 denominators;
their counts remain reported separately. Syntax errors, missing functions, and
duplicate parameters are analysis errors. Import graph, module move, re-export,
wrapper, alias, overload, generic, and runtime-subtyping analysis are not
implemented.
