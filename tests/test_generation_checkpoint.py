"""Unit tests for incremental checkpointing, safe resume, and rate limiting in V4 generation."""

import json
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from experiments.generation.run_generation import (
    GenerationRecord,
    GenerationTask,
    ModelConfig,
    ModelInterface,
    RateLimiter,
    append_checkpoint_record,
    load_checkpoint_records,
    run_generation,
)


# ---------------------------------------------------------------------------
# RateLimiter Tests
# ---------------------------------------------------------------------------

class TestRateLimiter:
    def test_zero_interval_no_wait(self):
        limiter = RateLimiter(min_interval_seconds=0.0)
        slept = limiter.wait()
        assert slept == 0.0
        slept_again = limiter.wait()
        assert slept_again == 0.0

    def test_enforces_interval(self):
        interval = 0.05  # 50 ms
        limiter = RateLimiter(min_interval_seconds=interval)

        # First request sets timestamp
        slept1 = limiter.wait()
        assert slept1 == 0.0

        # Immediate second request must sleep ~50 ms
        t0 = time.monotonic()
        slept2 = limiter.wait()
        elapsed = time.monotonic() - t0

        assert slept2 > 0.0
        assert elapsed >= interval * 0.8  # Allow slight timing tolerance


# ---------------------------------------------------------------------------
# Checkpoint Serialization & Deserialization Tests
# ---------------------------------------------------------------------------

class TestCheckpointPersistence:
    def test_append_and_load_records(self, tmp_path: Path):
        checkpoint_file = tmp_path / "checkpoint.jsonl"
        assert not checkpoint_file.exists()

        # Missing file returns empty
        records, keys = load_checkpoint_records(checkpoint_file)
        assert records == []
        assert keys == set()

        rec1 = GenerationRecord(
            task_id="task-1",
            model="test-model",
            condition="NO_CONTEXT",
            sample_id=1,
            prompt_hash="hash1",
            prompt="prompt text 1",
            system_prompt="sys prompt",
            context_ids=[],
            generated_output="output 1",
            generation_timestamp="2026-01-01T00:00:00Z",
            configuration={"model_id": "test-model"},
        )
        rec2 = GenerationRecord(
            task_id="task-1",
            model="test-model",
            condition="RAW",
            sample_id=1,
            prompt_hash="hash2",
            prompt="prompt text 2",
            system_prompt="sys prompt",
            context_ids=["ctx-1"],
            generated_output="output 2",
            generation_timestamp="2026-01-01T00:01:00Z",
            configuration={"model_id": "test-model"},
        )

        append_checkpoint_record(checkpoint_file, rec1)
        append_checkpoint_record(checkpoint_file, rec2)

        loaded_records, loaded_keys = load_checkpoint_records(checkpoint_file)
        assert len(loaded_records) == 2
        assert len(loaded_keys) == 2
        assert ("task-1", "NO_CONTEXT", 1) in loaded_keys
        assert ("task-1", "RAW", 1) in loaded_keys
        assert loaded_records[0].task_id == "task-1"
        assert loaded_records[0].condition == "NO_CONTEXT"
        assert loaded_records[0].generated_output == "output 1"
        assert loaded_records[1].task_id == "task-1"
        assert loaded_records[1].condition == "RAW"
        assert loaded_records[1].generated_output == "output 2"

    def test_duplicate_prevention_on_load(self, tmp_path: Path):
        checkpoint_file = tmp_path / "checkpoint.jsonl"

        rec = GenerationRecord(
            task_id="task-dup",
            model="test-model",
            condition="NO_CONTEXT",
            sample_id=1,
            prompt_hash="hash1",
            prompt="prompt text",
            system_prompt="sys",
            context_ids=[],
            generated_output="output",
            generation_timestamp="2026-01-01T00:00:00Z",
            configuration={},
        )

        # Write the exact same record twice to simulate duplicates
        append_checkpoint_record(checkpoint_file, rec)
        append_checkpoint_record(checkpoint_file, rec)

        loaded_records, loaded_keys = load_checkpoint_records(checkpoint_file)
        # Should deduplicate down to 1
        assert len(loaded_records) == 1
        assert len(loaded_keys) == 1
        assert ("task-dup", "NO_CONTEXT", 1) in loaded_keys

    def test_corrupted_lines_handled_gracefully(self, tmp_path: Path):
        checkpoint_file = tmp_path / "corrupted.jsonl"
        with open(checkpoint_file, "w", encoding="utf-8") as f:
            f.write("NOT JSON\n")
            f.write(json.dumps({
                "task_id": "task-valid",
                "model": "m",
                "condition": "RAW",
                "sample_id": 1,
                "prompt_hash": "h",
                "prompt": "p",
                "generated_output": "code",
            }) + "\n")
            f.write("ALSO NOT JSON\n")

        records, keys = load_checkpoint_records(checkpoint_file)
        assert len(records) == 1
        assert len(keys) == 1
        assert ("task-valid", "RAW", 1) in keys


# ---------------------------------------------------------------------------
# End-to-End Incremental Checkpointing & Resume in run_generation
# ---------------------------------------------------------------------------

class CrashableMockModel(ModelInterface):
    """Mock model that counts calls and can simulate failure on a specific call."""

    def __init__(self, fail_on_call: int | None = None):
        super().__init__(ModelConfig(model_id="crashable-mock", provider="mock"))
        self.call_count = 0
        self.fail_on_call = fail_on_call
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.call_count += 1
        self.calls.append((system_prompt, user_prompt))
        if self.fail_on_call is not None and self.call_count == self.fail_on_call:
            raise RuntimeError(f"Simulated transient error on call #{self.call_count}")
        return f"```python\n# Result for call {self.call_count}\n```"


class TestIncrementalCheckpointAndResume:
    def test_resume_skips_completed_and_prevents_duplicates(self, tmp_path: Path):
        output_dir = tmp_path / "results"
        checkpoint_name = "test_generations.jsonl"
        checkpoint_path = output_dir / checkpoint_name

        tasks = [
            GenerationTask(
                task_id="task-A",
                task_description="Task A description",
                repository="repo-A",
                target_file="a.py",
                target_commit="sha-A",
                target_signature="def a(): ...",
                test_code="assert True",
            ),
            GenerationTask(
                task_id="task-B",
                task_description="Task B description",
                repository="repo-B",
                target_file="b.py",
                target_commit="sha-B",
                target_signature="def b(): ...",
                test_code="assert True",
            ),
        ]
        conditions = ["NO_CONTEXT", "RAW"]
        # Total expected: 2 tasks * 2 conditions * 1 sample = 4 generations

        # Phase 1: Simulate crash on call #3
        failing_model = CrashableMockModel(fail_on_call=3)
        with pytest.raises(RuntimeError, match="Simulated transient error on call #3"):
            run_generation(
                tasks=tasks,
                model=failing_model,
                conditions=conditions,
                samples_per_condition=1,
                output_dir=output_dir,
                output_file=checkpoint_name,
                inter_request_delay_seconds=0.0,
                resume=True,
            )

        # Verify: Exactly 2 records were written and persisted immediately before call #3 crashed
        assert checkpoint_path.exists()
        persisted_records, persisted_keys = load_checkpoint_records(checkpoint_path)
        assert len(persisted_records) == 2
        assert len(persisted_keys) == 2
        assert ("task-A", "NO_CONTEXT", 1) in persisted_keys
        assert ("task-A", "RAW", 1) in persisted_keys

        # Phase 2: Resume with a healthy model
        healthy_model = CrashableMockModel()
        resumed_records, manifest = run_generation(
            tasks=tasks,
            model=healthy_model,
            conditions=conditions,
            samples_per_condition=1,
            output_dir=output_dir,
            output_file=checkpoint_name,
            inter_request_delay_seconds=0.0,
            resume=True,
        )

        # Verify: Only the remaining 2 units were executed by healthy_model
        assert healthy_model.call_count == 2
        # Final output contains all 4 records
        assert len(resumed_records) == 4
        final_persisted, final_keys = load_checkpoint_records(checkpoint_path)
        assert len(final_persisted) == 4
        assert len(final_keys) == 4
        # Verify no duplicate entries
        assert set(final_keys) == {
            ("task-A", "NO_CONTEXT", 1),
            ("task-A", "RAW", 1),
            ("task-B", "NO_CONTEXT", 1),
            ("task-B", "RAW", 1),
        }
        # Verify raw_generations.jsonl was NOT created or overwritten
        assert not (output_dir / "raw_generations.jsonl").exists()
