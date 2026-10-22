# E5 Methodology Status

The committed E5 runner calls `analyze_composition()` on the already mined `benchmark/structural/real_cases.json`. It does not invoke `mine_structural_edges()` for each configuration.

Therefore the committed figures and CSVs are **post-mining sensitivity analysis**: they measure the effect of refusing preclassified event types while keeping the frozen 1,325-record population. They are useful coverage diagnostics, but are not source-level component ablations and must not be reported as such.

The original outputs are retained unchanged for provenance. A future source-level ablation must remine each pinned repository/configuration and record the resulting candidate population and exclusions.
