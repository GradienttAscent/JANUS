# Heldout Evolution Results

Source-authored synthetic histories only. Exact scoring preserves raw unresolved, abstain, and unsupported statuses; indeterminate oracle controls are excluded from the exact denominator.

## Command

`py -m experiments.conference.final_research heldout`

## Stdout

```text
heldout_cases=24 predictions=120 oracle_sha256=48915c81e8fdbe82a4ba36b214a1a77c921140d73491668ab7c98a17f4f682bc
B0: exact=0/16 mapped=0
B1: exact=16/16 mapped=20
B2: exact=16/16 mapped=24
B3: exact=16/16 mapped=20
JANUS: exact=16/16 mapped=20
```

## Results

| Method | Rows | Scored | Exact | Exact rate | Mapped | Compatible | Incompatible | Abstain/unsupported |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B0 | 24 | 16 | 0 | 0.00% | 0 | 0 | 0 | 24 |
| B1 | 24 | 16 | 16 | 100.00% | 20 | 8 | 8 | 8 |
| B2 | 24 | 16 | 16 | 100.00% | 24 | 8 | 8 | 8 |
| B3 | 24 | 16 | 16 | 100.00% | 20 | 8 | 8 | 8 |
| JANUS | 24 | 16 | 16 | 100.00% | 20 | 8 | 8 | 8 |
