"""E3 Baselines package for JANUS conference evidence sprint."""
from experiments.conference.e3_baselines.schema import NormalizedCase, normalize_case, normalize_cases_list
from experiments.conference.e3_baselines.baselines import (
    GitBaselineContext,
    run_baseline_b0,
    run_baseline_b1,
    run_baseline_b2,
    run_baseline_b3,
    run_baseline_method,
    BASELINE_REGISTRY,
)

__all__ = [
    "NormalizedCase",
    "normalize_case",
    "normalize_cases_list",
    "GitBaselineContext",
    "run_baseline_b0",
    "run_baseline_b1",
    "run_baseline_b2",
    "run_baseline_b3",
    "run_baseline_method",
    "BASELINE_REGISTRY",
]
