"""V4 statistical analysis for paired generation experiments.

Computes pass rates, absolute/relative differences, bootstrap confidence
intervals, McNemar's test for paired binary comparisons, and effect sizes.

Treats repeated generations from the same task as dependent observations.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_execution_results(path: Path) -> list[dict]:
    """Load execution results from JSONL."""
    results = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                results.append(json.loads(line))
    return results


# ---------------------------------------------------------------------------
# Core metrics
# ---------------------------------------------------------------------------

@dataclass
class PairwiseComparison:
    """Result of a paired comparison between two conditions."""

    condition_a: str
    condition_b: str
    n_tasks: int
    pass_a: int
    pass_b: int
    rate_a: float
    rate_b: float
    absolute_difference: float
    relative_difference: float | None
    # McNemar's test
    n_discordant_ab: int  # pass in A, fail in B
    n_discordant_ba: int  # fail in A, pass in B
    mcnemar_chi2: float | None
    mcnemar_p_value: float | None
    # Bootstrap CI
    bootstrap_ci_lower: float | None = None
    bootstrap_ci_upper: float | None = None
    # Effect size
    cohens_g: float | None = None

    def to_dict(self) -> dict:
        return {
            "condition_a": self.condition_a,
            "condition_b": self.condition_b,
            "n_tasks": self.n_tasks,
            "pass_a": self.pass_a,
            "pass_b": self.pass_b,
            "rate_a": self.rate_a,
            "rate_b": self.rate_b,
            "absolute_difference": self.absolute_difference,
            "relative_difference": self.relative_difference,
            "n_discordant_ab": self.n_discordant_ab,
            "n_discordant_ba": self.n_discordant_ba,
            "mcnemar_chi2": self.mcnemar_chi2,
            "mcnemar_p_value": self.mcnemar_p_value,
            "bootstrap_ci_lower": self.bootstrap_ci_lower,
            "bootstrap_ci_upper": self.bootstrap_ci_upper,
            "cohens_g": self.cohens_g,
        }


def _mcnemar_test(b: int, c: int) -> tuple[float | None, float | None]:
    """McNemar's chi-squared test for paired binary data.

    b = count where A passes but B fails
    c = count where A fails but B passes

    Returns (chi2, p_value).  Returns (None, None) if discordant count is
    too small for a meaningful test.
    """
    n = b + c
    if n == 0:
        return None, None

    # Use continuity correction for small samples
    chi2 = (abs(b - c) - 1) ** 2 / n if n > 0 else 0

    # Approximate p-value from chi-squared(df=1) using the survival function.
    # For a stdlib-only implementation, use the normal approximation.
    # chi2(df=1) ~ N(0,1)^2, so p = 2 * (1 - Phi(sqrt(chi2)))
    if chi2 == 0:
        return 0.0, 1.0

    z = math.sqrt(chi2)
    # Approximate the standard normal survival function
    p_value = _normal_sf(z) * 2  # two-tailed
    return chi2, p_value


def _normal_sf(x: float) -> float:
    """Standard normal survival function (1 - CDF) approximation.

    Uses Abramowitz & Stegun 7.1.26 approximation for erfc.
    """
    if x < 0:
        return 1.0 - _normal_sf(-x)
    # Constants for the approximation
    a1, a2, a3, a4, a5 = (
        0.254829592, -0.284496736, 1.421413741, -1.453152027, 1.061405429
    )
    p = 0.3275911
    t = 1.0 / (1.0 + p * x / math.sqrt(2))
    poly = ((((a5 * t + a4) * t + a3) * t + a2) * t + a1) * t
    return 0.5 * poly * math.exp(-(x * x) / 2)


def _bootstrap_ci(
    paired_outcomes: list[tuple[bool, bool]],
    n_bootstrap: int = 10000,
    ci: float = 0.95,
    seed: int = 42,
) -> tuple[float, float]:
    """Bootstrap confidence interval for the difference in pass rates.

    paired_outcomes: list of (pass_a, pass_b) tuples.
    Returns (lower, upper) bounds.
    """
    rng = random.Random(seed)
    n = len(paired_outcomes)
    if n == 0:
        return 0.0, 0.0

    diffs = []
    for _ in range(n_bootstrap):
        sample = rng.choices(paired_outcomes, k=n)
        rate_a = sum(a for a, _ in sample) / n
        rate_b = sum(b for _, b in sample) / n
        diffs.append(rate_b - rate_a)

    diffs.sort()
    alpha = 1 - ci
    lo_idx = int(math.floor(alpha / 2 * n_bootstrap))
    hi_idx = int(math.ceil((1 - alpha / 2) * n_bootstrap)) - 1
    return diffs[max(0, lo_idx)], diffs[min(len(diffs) - 1, hi_idx)]


def compare_conditions(
    results: list[dict],
    condition_a: str,
    condition_b: str,
    sample_id: int = 1,
) -> PairwiseComparison:
    """Compare two conditions on the same set of tasks (paired design).

    Uses sample_id=1 by default for pass@1 evaluation.
    """
    # Index results by (task_id, condition, sample_id)
    by_key: dict[tuple[str, str, int], dict] = {}
    for r in results:
        key = (r["task_id"], r["condition"], r["sample_id"])
        by_key[key] = r

    # Find tasks present in both conditions
    tasks_a = {r["task_id"] for r in results
               if r["condition"] == condition_a and r["sample_id"] == sample_id}
    tasks_b = {r["task_id"] for r in results
               if r["condition"] == condition_b and r["sample_id"] == sample_id}
    common_tasks = sorted(tasks_a & tasks_b)

    pass_a = 0
    pass_b = 0
    n_ab = 0  # A pass, B fail
    n_ba = 0  # A fail, B pass
    paired_outcomes: list[tuple[bool, bool]] = []

    for task_id in common_tasks:
        ra = by_key.get((task_id, condition_a, sample_id))
        rb = by_key.get((task_id, condition_b, sample_id))
        if ra is None or rb is None:
            continue

        pa = ra.get("complete_task_success", False) or ra.get("outcome") == "pass"
        pb = rb.get("complete_task_success", False) or rb.get("outcome") == "pass"

        if pa:
            pass_a += 1
        if pb:
            pass_b += 1
        if pa and not pb:
            n_ab += 1
        if not pa and pb:
            n_ba += 1

        paired_outcomes.append((pa, pb))

    n = len(common_tasks)
    rate_a = pass_a / n if n else 0.0
    rate_b = pass_b / n if n else 0.0
    abs_diff = rate_b - rate_a
    rel_diff = abs_diff / rate_a if rate_a > 0 else None

    chi2, p_val = _mcnemar_test(n_ab, n_ba)

    # Bootstrap CI for the difference
    if n > 0:
        ci_lo, ci_hi = _bootstrap_ci(paired_outcomes)
    else:
        ci_lo, ci_hi = 0.0, 0.0

    # Cohen's g effect size for McNemar
    total_discordant = n_ab + n_ba
    cohens_g = None
    if total_discordant > 0:
        cohens_g = (max(n_ab, n_ba) / total_discordant) - 0.5

    return PairwiseComparison(
        condition_a=condition_a,
        condition_b=condition_b,
        n_tasks=n,
        pass_a=pass_a,
        pass_b=pass_b,
        rate_a=rate_a,
        rate_b=rate_b,
        absolute_difference=abs_diff,
        relative_difference=rel_diff,
        n_discordant_ab=n_ab,
        n_discordant_ba=n_ba,
        mcnemar_chi2=chi2,
        mcnemar_p_value=p_val,
        bootstrap_ci_lower=ci_lo,
        bootstrap_ci_upper=ci_hi,
        cohens_g=cohens_g,
    )


# ---------------------------------------------------------------------------
# Critical comparisons
# ---------------------------------------------------------------------------

CRITICAL_COMPARISONS = [
    ("NO_CONTEXT", "RAW", "Does retrieval help?"),
    ("RAW", "STATIC_ONLY", "Does compatibility filtering improve correctness?"),
    ("STATIC_ONLY", "JANUS", "Does JANUS provide downstream benefit?"),
]


def run_analysis(
    results: list[dict],
    output_dir: Path | None = None,
) -> dict:
    """Run the full statistical analysis and write results."""
    output_dir = output_dir or (_ROOT / "results" / "generation")
    output_dir.mkdir(parents=True, exist_ok=True)

    comparisons = []
    for cond_a, cond_b, question in CRITICAL_COMPARISONS:
        comp = compare_conditions(results, cond_a, cond_b)
        comparisons.append({
            "question": question,
            **comp.to_dict(),
        })

    # Per-condition summary
    conditions: dict[str, dict] = defaultdict(lambda: {
        "total": 0, "pass": 0, "fail": 0,
    })
    for r in results:
        cond = r["condition"]
        conditions[cond]["total"] += 1
        if r.get("complete_task_success", False) or r.get("outcome") == "pass":
            conditions[cond]["pass"] += 1
        else:
            conditions[cond]["fail"] += 1

    summary = {}
    for cond, counts in sorted(conditions.items()):
        summary[cond] = {
            "total": counts["total"],
            "pass": counts["pass"],
            "fail": counts["fail"],
            "pass_rate": counts["pass"] / counts["total"] if counts["total"] else 0.0,
        }

    report = {
        "condition_summary": summary,
        "critical_comparisons": comparisons,
        "analysis_notes": [
            "Paired comparison using McNemar's test with continuity correction.",
            "Bootstrap 95% CI computed with 10000 resamples (seed=42).",
            "Repeated generations from the same task are NOT treated as independent.",
            "Small non-significant differences are not described as improvements.",
        ],
    }

    analysis_path = output_dir / "analysis_results.json"
    analysis_path.write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )

    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("V4 Statistical Analysis")
    print("=" * 50)

    results_dir = _ROOT / "results" / "generation"
    exec_path = results_dir / "execution_results.jsonl"

    if not exec_path.exists():
        print("No execution_results.jsonl found.  Run run_evaluation.py first.")
        sys.exit(1)

    results = load_execution_results(exec_path)
    report = run_analysis(results, output_dir=results_dir)

    print("\nCondition summary:")
    for cond, s in report["condition_summary"].items():
        print(f"  {cond}: {s['pass']}/{s['total']} = {s['pass_rate']:.2%}")

    print("\nCritical comparisons:")
    for comp in report["critical_comparisons"]:
        print(f"\n  {comp['question']}")
        print(f"    {comp['condition_a']}: {comp['rate_a']:.2%}  vs  "
              f"{comp['condition_b']}: {comp['rate_b']:.2%}")
        print(f"    Δ = {comp['absolute_difference']:+.2%}")
        if comp['bootstrap_ci_lower'] is not None:
            print(f"    95% CI: [{comp['bootstrap_ci_lower']:+.2%}, "
                  f"{comp['bootstrap_ci_upper']:+.2%}]")
        if comp['mcnemar_p_value'] is not None:
            print(f"    McNemar p = {comp['mcnemar_p_value']:.4f}")
