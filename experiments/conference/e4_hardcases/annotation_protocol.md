# JANUS Annotation Protocol (E4 Hard Cases)

## Objective
Independently evaluate historical code snippet compatibility against target repository states without exposure to JANUS predicted labels or verdicts.

## Label Definitions

### Identity Labels
* **MATCH:** Target symbol represents the identical functional evolution of the historical symbol.
* **MISMATCH:** Target symbol is a distinct functional entity.
* **INDETERMINATE:** Insufficient evidence in source history to establish identity.

### Compatibility Labels
* **COMPATIBLE (KEEP):** Historical usage pattern executes cleanly or is preserved via wrappers/re-exports.
* **INCOMPATIBLE (DROP):** Historical usage crashes, passes invalid arguments, or references deleted internal paths.
* **INDETERMINATE:** Operational status cannot be verified without further runtime context.

## Blinding and Rules
1. Annotators must never view predicted compatibility fields or method decisions during labelling.
2. Every record must include a specific source SHA/path reference and narrative evidence rationale.
3. Indeterminate cases must be recorded explicitly and never coerced into valid/invalid decisions.
