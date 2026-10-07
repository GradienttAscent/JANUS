# Blinded Static Compatibility Annotation Protocol

## Purpose and Blinding

Annotators judge whether the recorded historical usage is statically syntactically compatible with the target definition. They must not infer or seek a JANUS decision. `results/validation/blinded_cases.json` and both annotator forms deliberately exclude predictions, pseudo-labels, prior labels, expected answers, and agreement fields.

This task does not judge runtime compatibility or semantic equivalence. A syntactically accepted call can still fail at runtime or change behaviour.

## Labels

- `compatible`: the shown historical call can bind to the shown target definition without a visible argument-binding incompatibility.
- `incompatible`: the visible call cannot bind, for example because it supplies a removed keyword, omits a newly required argument, has too many positional arguments, or uses a renamed keyword not accepted by the target.
- `uncertain`: evidence is insufficient or the answer depends on code not present in the case.

Record a short reason, confidence, and an uncertainty reason where applicable. Do not leave a guessed label for ambiguous framework behaviour.

## Decision Rules

- Default parameters: adding an optional defaulted parameter normally preserves an older call; removing a default or adding a required parameter may not.
- Positional semantic drift: if a call still binds but an inserted/removed/reordered parameter visibly changes which parameter receives a positional value, use `uncertain` unless the supplied evidence establishes the intended semantics. Binding alone is not semantic equivalence.
- Renamed parameters: positional calls can remain syntactically compatible; old keyword calls are incompatible unless the target visibly accepts the old name (for example through `**kwargs` or a wrapper).
- Added/removed parameters: decide against the actual call shape, not merely that an API changed.
- Variadic calls: when `*args` or `**kwargs` expansion prevents determining the argument set, use `uncertain` unless the expansion is visibly resolvable.
- Framework-mediated invocation: use `uncertain` when a framework, decorator, or runtime dispatcher may transform arguments and the supplied source does not establish its behaviour.
- Aliases/wrappers: follow a visible alias or forwarding wrapper only when the evidence shows it; otherwise use `uncertain`.
- Insufficient evidence: never turn missing source, dynamic dispatch, or unknown runtime values into `incompatible`.

## Examples

`def f(x)` changed to `def f(x, *, verbose=False)` and `f(1)` is `compatible`.

`def f(x, timeout=1)` changed to `def f(x)` and `f(1, timeout=2)` is `incompatible`.

`def f(a, b)` changed to `def f(a, mode, b)` and `f(1, 2)` has valid binding but possible positional semantic drift; annotate `uncertain` without evidence of the intended meaning.

These examples are synthetic and are not drawn from evaluation cases.
