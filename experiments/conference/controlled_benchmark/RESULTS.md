# Controlled Benchmark Results

This is a controlled synthetic benchmark, not a real-history accuracy claim.

## Command

```text
py -m experiments.conference.controlled_benchmark.run
```

## Stdout

```text
scenarios=10 predictions=30 scenarios_sha256=901bbec07383359aa199f8584585bb3767a14130b838724956a29ab7f29d5481
B1: exact=6/8 abstentions=3
B2: exact=7/8 abstentions=2
JANUS: exact=8/8 abstentions=1
```

## Raw Policy

Predictions retain the status returned by each implementation. `abstain`, `unsupported`, and `unresolved` are not converted into correct decisions. Exact scoring requires both identity and compatibility to equal the frozen oracle (`MATCH`/`NO_MATCH` are compared to raw `mapped`/`unresolved`); oracle-indeterminate controls are reported but excluded from the denominator.

## Results

| Method | Rows | Scored | Exact | Abstentions |
|---|---:|---:|---:|---:|
| B1 | 10 | 8 | 6 | 3 |
| B2 | 10 | 8 | 7 | 2 |
| JANUS | 10 | 8 | 8 | 1 |
