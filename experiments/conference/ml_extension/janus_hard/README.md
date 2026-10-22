# JANUS-Hard

`JANUS-Hard` is a frozen controlled-synthetic benchmark for mechanisms that constrain JANUS: forwarding wrappers, aliases, dynamic argument expansion, signature evolution, and incomplete lineage. Labels are the source-authored reference specification in `run.py`, never JANUS output.

Information policy: JANUS and source binding receive exposed target identity/source, historical call, and lineage event evidence. ML receives only derived AST/signature/lineage features, plus target-availability and dynamic-call flags. It never receives labels, JANUS output, runtime output, or source hidden by incomplete lineage. The hybrid rule is fixed before test evaluation: retain JANUS decisions and use MLP only for JANUS abstentions.

Run `python -m experiments.conference.ml_extension.janus_hard.run`. Artifacts are `dataset.json`, `metrics.json`, and `learning_curves.csv`.
