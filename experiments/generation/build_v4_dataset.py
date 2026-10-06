"""V3 to V4 Dataset Adapter.

This module ingests the V3 retrieval results (which contain historical chunks,
compatibility verdicts, and provenance) and maps them into the V4
GenerationTask schema.

It explicitly maps the experimental conditions as follows:
- RAW: All retrieved chunks (up to the retrieved limit).
- STATIC_ONLY: Chunks where `filter_verdicts['static_only']` is True.
- JANUS: Chunks where `compatibility_status` is 'compatible'.
- NO_CONTEXT: Generated dynamically by the pipeline (empty context).

Missing fields (task_description, test_code) are explicitly marked as missing,
triggering validation errors to prevent execution until real benchmark inputs
are provided.
"""

from __future__ import annotations

import json
from dataclasses import asdict
import sys
from pathlib import Path

# Add repo root to sys path to import janus modules if needed,
# though we only depend on the V4 GenerationTask structure.
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from janus.generation.prompts import ContextItem
from experiments.generation.run_generation import GenerationTask


import sys

def build_v4_dataset(v3_results_path: Path) -> tuple[list[GenerationTask], dict]:
    """Load V3 retrieval results and map to V4 GenerationTasks.
    Returns (tasks, stats).
    """
    with open(v3_results_path, "r", encoding="utf-8") as f:
        v3_data = json.load(f)

    # We will use the BM25 top-10 runs for the V4 benchmark contexts.
    bm25_runs = v3_data.get("bm25_runs", {})
    if "10" not in bm25_runs:
        raise ValueError("V3 results do not contain top-10 BM25 runs.")

    # Map query_id to its full metadata in the top-level queries array
    query_meta = {q["query_id"]: q for q in v3_data.get("queries", [])}

    tasks: list[GenerationTask] = []

    stats = {
        "total_source_cases": len(bm25_runs["10"]),
        "successfully_mapped": 0,
        "missing_task_descriptions": 0,
        "missing_tests": 0,
        "missing_any_required_condition": 0,
        "inconsistent_metadata": 0,
        "usable_for_v4_execution": 0,
    }

    for q_run in bm25_runs["10"]:
        query_id = q_run["query_id"]
        meta = query_meta.get(query_id, {})

        # Verify consistency
        if q_run["case_id"] != meta.get("case_id") or q_run["repo"] != meta.get("repo"):
            stats["inconsistent_metadata"] += 1
            continue

        case_id = q_run["case_id"]
        repo = q_run["repo"]
        target_commit = meta.get("target_commit", "")
        file_path = meta.get("file_path", "")
        target_signature = meta.get("target_definition", "")

        # Determine contexts based on filter_verdicts and compatibility_status
        raw_contexts = []
        static_contexts = []
        janus_contexts = []

        for slot in q_run.get("retrieved_slots", []):
            item = ContextItem(
                context_id=slot.get("chunk_id", ""),
                snippet=slot.get("historical_source", ""),
                rank=slot.get("rank", 0),
                source_commit=slot.get("source_commit", ""),
            )

            # RAW: All retrieved chunks in the pool (e.g. up to top 10)
            raw_contexts.append(item)

            # STATIC_ONLY: Based on static signature compatibility
            verdicts = slot.get("filter_verdicts", {})
            if verdicts.get("static_only") is True:
                static_contexts.append(item)

            # JANUS: Based on overall compatibility status from JANUS V1 predictions
            if slot.get("compatibility_status") == "compatible":
                janus_contexts.append(item)

        # MISSING FIELDS (By design, V1-V3 do not have executable harnesses)
        task_description = ""
        test_code = ""

        task = GenerationTask(
            task_id=case_id,
            task_description=task_description,
            repository=repo,
            target_file=file_path,
            target_commit=target_commit,
            target_signature=target_signature,
            test_code=test_code,
            condition_contexts={
                "RAW": raw_contexts,
                "STATIC_ONLY": static_contexts,
                "JANUS": janus_contexts,
            }
        )
        tasks.append(task)
        stats["successfully_mapped"] += 1

        if not task.task_description:
            stats["missing_task_descriptions"] += 1
        if not task.test_code:
            stats["missing_tests"] += 1

        # Check condition presence
        if "RAW" not in task.condition_contexts or "STATIC_ONLY" not in task.condition_contexts or "JANUS" not in task.condition_contexts:
            stats["missing_any_required_condition"] += 1

        if task.task_description and task.test_code:
            stats["usable_for_v4_execution"] += 1

    return tasks, stats

def validate_tasks_for_execution(tasks: list[GenerationTask]):
    """Strictly validate that no task is passed to execution without real tests."""
    for t in tasks:
        if not t.task_description or not t.task_description.strip():
            raise ValueError(f"Task {t.task_id} is missing a required task_description.")
        if not t.test_code or not t.test_code.strip():
            raise ValueError(f"Task {t.task_id} is missing required executable test_code.")

if __name__ == "__main__":
    # Add repo root to path for imports
    v3_path = Path(__file__).resolve().parents[2] / "results" / "retrieval" / "retrieval_results.json"

    print("V3 -> V4 Dataset Adapter")
    print("========================")

    try:
        tasks, stats = build_v4_dataset(v3_path)
        for k, v in stats.items():
            print(f"{k}: {v}")

        # Intentionally fail validation to prove we are correctly flagging missing test cases
        print("\nAttempting to validate mapped tasks for execution...")
        validate_tasks_for_execution(tasks)
    except Exception as e:
        print(f"\nVALIDATION FAILED (Expected): {e}")
        sys.exit(0)
