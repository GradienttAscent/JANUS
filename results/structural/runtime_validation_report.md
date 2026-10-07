# RQ3 Independent Runtime Validation

## Result

- Eligible newly enabled decisions: 1247
- Deterministic sampled cases: 50 (seed `20261007`)
- Independently evaluable: 4 (8.0% yield)
- PASS_COMPATIBLE: 4; FAIL_COMPATIBILITY: 0
- Environment/setup failures: 16; dependency failures: 13; unsupported: 17; timeouts: 0; inconclusive: 0
- Agreement among evaluable cases: 1.0
- Wilson 95% interval: [0.5101091635454027, 1.0]

## Evaluable Contingency

| STATIC-after-lineage decision | Runtime compatible | Runtime incompatible |
| --- | ---: | ---: |
| compatible | 4 | 0 |
| incompatible | 0 | 0 |

Compatible-class precision: `1.0`; compatible-class recall: `1.0`.
Incompatible-class precision and recall are not estimable because no evaluable runtime-incompatible case exists.

## RQ3 Answer

The evidence is inconclusive for the full RQ3 claim. Four independently reconstructed historical calls executed successfully against their mapped pinned targets, providing narrow executable compatibility evidence for those compatible predictions. No predicted-incompatible case was evaluable, and 46/50 sampled cases were environmental failures or unsupported reconstructions. The justified claim level is executable compatibility evidence for four calls only, not general correctness and not two-class classification accuracy.

The target commit was checked out in an isolated temporary Git worktree and invoked in a fresh Python subprocess. No project-specific dependency environment was synthesized: legacy import failures are reported as setup/dependency outcomes rather than silently repaired or treated as compatibility evidence.

## Claim Boundary

This is executable compatibility evidence only for the literal-reconstructable sampled calls whose mapped target callable was actually invoked. It does not establish semantic compatibility for unsupported or inconclusive calls, and environmental outcomes are excluded from agreement.

## Sample Composition

- Population structural types: `{'MOVE': 1242, 'RE_EXPORT': 1, 'WRAPPER': 4}`
- Sample structural types: `{'MOVE': 45, 'RE_EXPORT': 1, 'WRAPPER': 4}`
- Sample decisions: `{'compatible': 49, 'incompatible': 1}`
- Sample repositories: `{'click': 4, 'dateutil': 2, 'flask': 4, 'itsdangerous': 1, 'jinja': 14, 'packaging': 5, 'requests': 4, 'urllib3': 7, 'werkzeug': 9}`

## Integrity

- sample_selected_before_outcomes: `True`
- sample_membership_preserved: `True`
- every_sampled_case_has_one_valid_outcome: `True`
- classification_does_not_consult_prediction: `True`
- protected_artifacts_unchanged: `True`

## Case Studies

### rv-0648c3feb81b38d8 (PASS_COMPATIBLE)
- `werkzeug` 0f341ea8e5df -> adb0edd6bf25
- MOVE: `debug_repr([])` -> `src/werkzeug/debug/repr.py#debug_repr`
- Prediction retained for scoring only: `compatible`; callable executed: `True`
- Evidence: target callable returned successfully

### rv-4dc93e4362b8111e (DEPENDENCY_FAILURE)
- `requests` 826425fdfde0 -> 36b0481f24aa
- MOVE: `Timeout(e, request=request)` -> `requests/packages/urllib3/util/timeout.py#Timeout`
- Prediction retained for scoring only: `incompatible`; callable executed: `False`
- Evidence: No module named 'cgi'

### rv-0bc35f3af24319d9 (DEPENDENCY_FAILURE)
- `requests` 1832e33753d5 -> 0bfbacd8b15d
- MOVE: `wrap_ord(aBuf[0])` -> `requests/packages/chardet/compat.py#wrap_ord`
- Prediction retained for scoring only: `compatible`; callable executed: `False`
- Evidence: No module named 'cgi'

### rv-27c25bb9eb0558cc (SETUP_FAILURE)
- `jinja` 4a59ac9514d2 -> 86f1432cf8dc
- MOVE: `patch_filters()` -> `src/jinja2/asyncsupport.py#patch_filters`
- Prediction retained for scoring only: `compatible`; callable executed: `False`
- Evidence: cannot import name 'soft_unicode' from 'markupsafe' (C:\Users\gowri\AppData\Local\Programs\Python\Python313\Lib\site-packages\markupsafe\__init__.py)

### rv-0e0ebec681394c04 (UNSUPPORTED)
- `jinja` a9b06f4bd271 -> 1932ce3dc44e
- MOVE: `mark_dualiter("foo", lambda: range(10))` -> `tests/test_async_filters.py#mark_dualiter`
- Prediction retained for scoring only: `compatible`; callable executed: `False`
- Evidence: malformed node or string on line 1: <ast.Lambda object at 0x00000193CAB33650>

