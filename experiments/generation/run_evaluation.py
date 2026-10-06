"""V4 execution evaluation runner.

Reads raw generation records, evaluates each in an isolated sandbox,
and writes execution results as JSONL.  Execution results are linked to
generations via task_id + model + condition + sample_id.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from janus.generation.evaluator import (
    ExecutionResult,
    evaluate_generation,
    compute_condition_metrics,
)


# ---------------------------------------------------------------------------
# Evaluation runner
# ---------------------------------------------------------------------------

def run_evaluation(
    generations_path: Path,
    task_test_code: dict[str, str],
    output_dir: Path | None = None,
    timeout: int = 30,
) -> list[ExecutionResult]:
    """Evaluate all generations from a JSONL file.

    Parameters
    ----------
    generations_path:
        Path to ``raw_generations.jsonl``.
    task_test_code:
        Mapping from task_id to test harness code.
    output_dir:
        Directory for ``execution_results.jsonl`` output.
    timeout:
        Per-generation execution timeout in seconds.

    Returns
    -------
    list[ExecutionResult]
    """
    output_dir = output_dir or generations_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    results: list[ExecutionResult] = []

    with open(generations_path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            record = json.loads(line)
            task_id = record["task_id"]
            test_code = task_test_code.get(task_id, "")
            if not test_code:
                print(f"WARNING: No test code for task {task_id}, skipping",
                      file=sys.stderr)
                continue

            result = evaluate_generation(
                task_id=task_id,
                model=record["model"],
                condition=record["condition"],
                sample_id=record["sample_id"],
                model_output=record["generated_output"],
                test_code=test_code,
                timeout=timeout,
            )
            results.append(result)

    # Write execution results
    results_path = output_dir / "execution_results.jsonl"
    with open(results_path, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r.to_dict()) + "\n")

    # Write metrics
    metrics = compute_condition_metrics(results)
    metrics_dict = {
        "conditions": {k: v.to_dict() for k, v in metrics.items()},
        "total_evaluations": len(results),
    }
    metrics_path = output_dir / "metrics.json"
    metrics_path.write_text(
        json.dumps(metrics_dict, indent=2) + "\n", encoding="utf-8"
    )

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("V4 Execution Evaluation - Pilot Run")
    print("=" * 50)

    gen_dir = _ROOT / "results" / "generation"
    gen_path = gen_dir / "raw_generations.jsonl"

    if not gen_path.exists():
        print("No raw_generations.jsonl found.  Run run_generation.py first.")
        sys.exit(1)

    # Pilot test code (must match tasks from run_generation.py)
    pilot_test_code = {
        "pilot-001": (
            "_run_test('test_add_positive', lambda: "
            "    exec('assert add(2, 3) == 5', globals()))\n"
            "_run_test('test_add_negative', lambda: "
            "    exec('assert add(-1, 1) == 0', globals()))\n"
            "_run_test('test_add_zero', lambda: "
            "    exec('assert add(0, 0) == 0', globals()))\n"
        ),
        "pilot-002": (
            "_run_test('test_connect', lambda: "
            "    exec('assert connect(\"localhost\", 8080) == "
            "\"connected to localhost:8080\"', globals()))\n"
        ),
    }

    results = run_evaluation(
        generations_path=gen_path,
        task_test_code=pilot_test_code,
        output_dir=gen_dir,
    )

    print(f"\nEvaluated {len(results)} generations")
    for r in results:
        print(f"  {r.task_id}/{r.condition}: {r.outcome.value} "
              f"(tests: {r.tests_passed}/{r.tests_total})")

    # Print metrics summary
    metrics = compute_condition_metrics(results)
    print("\nMetrics by condition:")
    for condition, m in sorted(metrics.items()):
        print(f"  {condition}: pass@1={m.pass_rate:.2%} "
              f"({m.pass_count}/{m.total_tasks})")
