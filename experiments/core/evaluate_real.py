"""Evaluate V1 core compatibility methods on curated real cases."""

from __future__ import annotations

import json

from experiments.core.evaluate import ROOT, evaluate


BENCHMARK_PATH = ROOT / "benchmark" / "curated_real" / "timeout_rename_cases.json"
RESULTS_PATH = ROOT / "results" / "core" / "real_metrics.json"


if __name__ == "__main__":
    print(json.dumps(evaluate(BENCHMARK_PATH, RESULTS_PATH), indent=2))
