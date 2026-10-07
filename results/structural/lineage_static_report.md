# Lineage Then Static Composition

Resolution/coverage analysis only. These outputs are not compatibility ground truth and must not be described as correct without independent or runtime labels.

## Coverage

| metric | value |
| --- | ---: |
| N | 1325 |
| direct_static_resolved | 13 |
| direct_static_abstained | 1312 |
| lineage_mappings | 1325 |
| mapped_target_definitions_recovered | 1295 |
| lineage_static_resolved | 1260 |
| mapped_static_resolved_on_direct_abstentions | 1247 |
| lineage_static_compatible | 1259 |
| lineage_static_incompatible | 1 |
| lineage_static_abstained | 19 |
| lineage_static_unsupported | 46 |
| direct_resolution_coverage | 0.009811320754716982 |
| lineage_static_resolution_coverage | 0.9509433962264151 |
| absolute_coverage_increase | 0.9411320754716981 |

## Representatives

### click tests/test_types.py#_non_utf8_filenames_supported
- Commits: `87f7a316f482d88d7ef45660da12cdcc5a5c14f6` -> `b8a4486d52083981babc1642449420db6b09662e`
- Historical usage: `_non_utf8_filenames_supported()`
- Lineage: `git_rename` / `R037`
- Mapped target: `tests/test_types/test_Path.py#_non_utf8_filenames_supported` `_non_utf8_filenames_supported()`
- STATIC after lineage: `compatible`: Historical call binds to mapped target signature.

### click tests/test_types.py#_symlinks_supported
- Commits: `87f7a316f482d88d7ef45660da12cdcc5a5c14f6` -> `b8a4486d52083981babc1642449420db6b09662e`
- Historical usage: `_symlinks_supported()`
- Lineage: `git_rename` / `R037`
- Mapped target: `tests/test_types/test_Path.py#_symlinks_supported` `_symlinks_supported()`
- STATIC after lineage: `compatible`: Historical call binds to mapped target signature.

### click tests/test_utils_2/test_echo_via_pager.py#_test_gen_func
- Commits: `700798252a509ca57bc7a12f7aa7fd67f9f8fd25` -> `47cc96fb1fcaca88f55c1937afc50ba518d0ca8a`
- Historical usage: `_test_gen_func()`
- Lineage: `git_rename` / `R100`
- Mapped target: `tests/test_utils/test_echo_via_pager.py#_test_gen_func` `_test_gen_func()`
- STATIC after lineage: `compatible`: Historical call binds to mapped target signature.

### click tests/test_utils_2/test_echo_via_pager.py#_test_gen_func_echo
- Commits: `700798252a509ca57bc7a12f7aa7fd67f9f8fd25` -> `47cc96fb1fcaca88f55c1937afc50ba518d0ca8a`
- Historical usage: `_test_gen_func_echo()`
- Lineage: `git_rename` / `R100`
- Mapped target: `tests/test_utils/test_echo_via_pager.py#_test_gen_func_echo` `_test_gen_func_echo(file=...)`
- STATIC after lineage: `compatible`: Historical call binds to mapped target signature.

### click tests/test_utils_2/test_echo_via_pager.py#_test_gen_func_fails
- Commits: `700798252a509ca57bc7a12f7aa7fd67f9f8fd25` -> `47cc96fb1fcaca88f55c1937afc50ba518d0ca8a`
- Historical usage: `_test_gen_func_fails()`
- Lineage: `git_rename` / `R100`
- Mapped target: `tests/test_utils/test_echo_via_pager.py#_test_gen_func_fails` `_test_gen_func_fails()`
- STATIC after lineage: `compatible`: Historical call binds to mapped target signature.

