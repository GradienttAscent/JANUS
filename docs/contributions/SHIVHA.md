# Shivha Handoff

## WHAT I IMPLEMENTED

V2 git-history mining for JANUS.

`janus/evolution/git_miner.py` mines real, versioned Python API evolution and
the real historical call sites of the changed APIs, then scores each mined
historical call with the V1 core. It produces a frozen-schema benchmark, an
auditable provenance report, and the exclusions that explain what was not mined.

Scope kept deliberately inside V1 capability:

- Signature evolution is delegated to the V1 detector
  (`janus/scoring/signatures.py::detect_signature_events`) on verbatim
  definitions read out of git. No new evolution detection was invented.
- Call compatibility is delegated to the V1 engine
  (`janus/scoring/engine.py::assess_compatibility`). No second compatibility
  model exists in this project, so mined labels are V1 STATIC-ONLY verdicts.
- `benchmark/schema.json` and `janus/models.py` are unchanged; mined records are
  validated against the frozen schema before being written.

## FILES I ADDED/MODIFIED

- `janus/evolution/git_miner.py`: the miner (git history scan, blob cache,
  import-aware usage extraction, record construction, schema validation, report).
- `experiments/mining/mine_github.py`: reproducible CLI entry point.
- `tests/test_mining.py`: offline synthetic-repository tests plus tests that
  validate the committed artifacts.
- `benchmark/mined/<repo>_cases.json`: generated records for nine repositories.
- `results/mining/mining_report.json`: generated aggregate report.
- `.gitignore`: ignores the local clone cache `.janus_mine/`.
- `README.md`: added the validated V2 real prevalence section.

## HOW TO RUN IT

```powershell
python -m pytest
python -m experiments.mining.mine_github
```

The CLI clones each repository into `.janus_mine/` (network required once),
checks out the pinned revision, mines, validates every record against the frozen
schema, and writes `benchmark/mined/*_cases.json` plus
`results/mining/mining_report.json`. Useful flags: `--repositories`,
`--max-commits`, `--max-usages-per-event`, `--max-usage-files-per-event`,
`--no-cache`, `--out-dir`, `--report`.

Pinned revisions (`urllib3`, `requests`, `click`, `flask`, `werkzeug`, `jinja`,
`itsdangerous`, `dateutil`, `packaging`) are recorded in the report under
`protocol.revisions` so a rerun is comparable.

## EXPERIMENT PERFORMED

For each repository, full `git log --raw --root --no-renames` history is walked.
Every commit whose diff touches a `.py` file is inspected:

1. Parse module-level `def`/`class` definitions from the defining file at the
   first parent (`HEAD~1` form) and at the evolving commit.
2. Run the V1 detector on both definition sets and keep commits where at least
   one symbol changed.
3. Keep the highest-severity event as the case category
   (removed > renamed > added > signature changed); keep every detected event in
   metadata.
4. Read blobs through `git cat-file --batch` with an in-memory cache and mine the
   historical call sites: the defining module plus any module importing the
   defining module or the symbol by name (absolute or relative, `import x as y`,
   `from x import y`), resolved against the repository's source layout.
5. Score every mined call with `assess_compatibility` and record the decision,
   reasons, call shape, file, line, revision pair, and upstream URL.

Every emitted record is validated with `validate_record` against
`benchmark/schema.json`. Records are used at usage level; the report additionally
provides one deduplicated verdict per evolution event, where an event is
incompatible if any of its mined usages is incompatible.

## RESULTS

Committed run (full history, 9 repositories, 15,387 commits):

| metric | value |
| --- | --- |
| repositories scanned / with records | 9 / 9 |
| commits examined | 15,387 |
| candidate events | 1,764 |
| usable events (after mining) | 700 |
| historical usages mined | 2,269 |
| usage-level compatible / incompatible | 1,779 / 490 (78.40% compatible) |
| event-level compatible / incompatible | 447 / 253 (72 mixed-outcome events) |

By evolution type (events / usages / compatible / incompatible / repos):

| type | events | usages | compatible | incompatible | repos |
| --- | --- | --- | --- | --- | --- |
| parameter_added | 303 | 1,003 | 814 | 189 | 9 |
| parameter_removed | 133 | 434 | 290 | 144 | 9 |
| parameter_renamed | 220 | 719 | 572 | 147 | 9 |
| signature_changed | 44 | 113 | 103 | 10 | 7 |

By repository (events / usages / compatible / incompatible):

| repo | events | usages | compatible | incompatible |
| --- | --- | --- | --- | --- |
| urllib3 | 134 | 680 | 587 | 93 |
| werkzeug | 188 | 663 | 571 | 92 |
| click | 111 | 294 | 227 | 67 |
| flask | 68 | 166 | 104 | 62 |
| requests | 83 | 184 | 83 | 101 |
| packaging | 33 | 88 | 45 | 43 |
| jinja | 56 | 155 | 126 | 29 |
| dateutil | 17 | 29 | 26 | 3 |
| itsdangerous | 10 | 10 | 10 | 0 |

Main finding, stated conservatively: across real histories, the majority of
mined historical call sites of a changed API remain statically compatible with
the new signature, and 21.6% (490 of 2,269) are not. Parameter removal is the
most reliably breaking category; `signature_changed` is mostly compatible.

CHANGE-ONLY comparison (agreement on this dataset only): the baseline drops every
chunk whose API changed, so it disagrees with JANUS on 1,779 mined usages, all in
the direction of dropping compatible code, and on 0 usages in the other
direction. These are counted disagreements, not a measured accuracy advantage.

Verification performed:

- `python -m pytest` -> 49 passed.
- Committed records are re-scored by the tests with the same V1 engine and must
  reproduce the committed label; counts and the report are cross-checked against
  the artifacts.
- Committed records are re-scored through the V1 evaluator
  (`experiments.core.evaluate.evaluate_case`) with `symbol` set to the exact
  mined call-site callee, so the V1 pipeline accepts them unchanged.
- Hand-checked against `git show`:
  - `click-c69643b6-pipepager-01`: `generator` removed from `_pipepager`
    (`c5cced7b30..c69643b60c`); the recorded calls at
    `src/click/_termui_impl.py:390,399,407` pass three positional arguments.
  - `jinja-aaf010dd-templatesyntaxerror-08`: `TemplateSyntaxError.__init__`
    `name` -> `filename` (`19cf9c2051..aaf010ddf6e`), called with three
    positional arguments from `jinja2/parser.py:245`; compatible, as expected
    for a positional call.
  - `requests-b1d73ddb-urllib3-request-context-01`: `poolmanager` added as a
    required parameter (`6badbac6e0..b1d73ddb50`); the recorded call passes three
    arguments; incompatible, as expected.
  - `flask-ef95998d-show-server-banner-01`: `env` removed
    (`4c08e3a2ba..ef95998d79`); the recorded call passes three positional
    arguments; incompatible, as expected.

## KNOWN LIMITATIONS

### Final V2 Validation

`results/mining/human_audit_results.json` records the completed independent
human audit. Its frozen evaluation set contains 100 cases from 100 unique
evolution events: 49 human-compatible and 51 human-incompatible. JANUS V1
agrees on 95 cases (95.0%). This is a stratified validation sample, not a random
prevalence sample, so it must not be interpreted as expected GitHub-wide
accuracy. It also does not establish that evolution information beats
STATIC-ONLY.

`results/mining/v3_handoff.json` separates two datasets for V3: a 2,269-usage
retrieval/corpus pool with 172 unsupported variadic cases flagged and 2,097
decidable pseudo-labelled candidates, and the 100-case human-labelled frozen
evaluation set. The former is not independent ground truth; JANUS V1 must not
be tuned from the frozen evaluation labels.

- Full-corpus labels are JANUS STATIC-ONLY verdicts produced by the same engine this
  project evaluates; outside the frozen 100-case audit, they are not
  human-adjudicated ground truth. The report calls this
  `ground_truth_compatible` because the schema field is frozen, not because the
  label is independent of JANUS.
- 172 of the 490 usage-level incompatible labels are conservative
  "variadic call expansion unsupported" verdicts (`**kwargs`/`*args` calls that
  V1 cannot bind), not verified runtime failures. They are listed separately in
  the report as `unsupported_variadic_call_records`.
- Only module-level functions and classes with a direct `__init__` are mined.
  Methods, nested definitions, properties, decorators affecting signatures,
  C-level and conditional definitions, and runtime-dispatched calls are out of
  scope.
- Call sites are found statically: dynamic dispatch, `getattr`, aliasing of an
  imported symbol (`from m import f as g`), star imports, and calls through
  objects or collections are not resolved. Module-attribute access is matched
  syntactically.
- Only Python call sites inside the same repository are mined; downstream usage
  is not observed.
- Capped for cost: at most 8 usages per event and 600 usage files per event, so
  per-event prevalence is a lower bound, and 132 events hit the usage cap.
- Commits that add or remove the defining file are excluded (`file_added_or_removed`)
  because there is no usable parent or target definition.
- Merge commits, rename detection, and cross-repository moves are not handled;
  paths are treated as stable.
- Dataset skew: `noxfile.py`, `conftest.py`, and other harness files are
  included as call sites, so usage counts reflect development-infrastructure
  usage more than library-consumer usage.
- CHANGE-ONLY numbers are agreement counts on this dataset; no claim is made
  about production accuracy, and no other baseline was implemented.

## NEXT VERSION CAN ASSUME

- `benchmark/mined/*_cases.json` and `results/mining/mining_report.json` are
  committed, schema-validated, deterministic artifacts of pinned revisions.
- Re-mining is a single command; the report carries the protocol, the pinned
  revisions, per-record provenance, the exclusion tally, and the label-reason
  breakdown needed to interpret any slice.
- V3 receives the 2,269-usage retrieval/corpus pool separately from the frozen
  100-case human-labelled evaluation set; the latter must remain frozen.
