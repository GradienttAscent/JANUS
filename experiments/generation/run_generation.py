"""V4 generation experiment runner.

Iterates over benchmark tasks and conditions, renders prompts, calls the
generation model, and saves raw generation records as JSONL.

This script consumes frozen benchmark inputs and produces machine-readable
outputs.  It does NOT modify retrieval, filtering, or compatibility logic.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Add repo root to path so janus is importable
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from janus.generation.prompts import ContextItem, render_prompt


# ---------------------------------------------------------------------------
# Experiment conditions
# ---------------------------------------------------------------------------

VALID_CONDITIONS = ("NO_CONTEXT", "RAW", "STATIC_ONLY", "JANUS", "INCOMPATIBLE_ONLY")


# ---------------------------------------------------------------------------
# Model abstraction
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ModelConfig:
    """Immutable model configuration for reproducibility."""

    model_id: str
    provider: str
    model_version: str | None = None
    temperature: float = 0.0
    top_p: float = 1.0
    max_output_tokens: int = 2048
    seed: int | None = None
    context_token_budget: int = 4096

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "provider": self.provider,
            "model_version": self.model_version,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "max_output_tokens": self.max_output_tokens,
            "seed": self.seed,
            "context_token_budget": self.context_token_budget,
        }


class ModelInterface:
    """Abstract model interface for generation.

    Subclass this and implement ``generate`` for a real model backend.
    The default implementation returns a stub indicating no model is
    configured, so the infrastructure can be tested end-to-end without
    an API key.
    """

    def __init__(self, config: ModelConfig):
        self.config = config

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a completion.  Override in subclasses."""
        return (
            "```python\n"
            "# STUB: No model backend configured.\n"
            "# This is a placeholder generation for infrastructure testing.\n"
            "def placeholder():\n"
            "    pass\n"
            "```"
        )


class MockModelInterface(ModelInterface):
    """Deterministic mock that returns a fixed response per task."""

    def __init__(self, config: ModelConfig, responses: dict[str, str] | None = None):
        super().__init__(config)
        self._responses = responses or {}
        self._call_log: list[dict] = []

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        prompt_hash = hashlib.sha256(
            (system_prompt + "\n" + user_prompt).encode()
        ).hexdigest()
        self._call_log.append({
            "prompt_hash": prompt_hash,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        # Return a task-specific response if configured, else a generic stub
        for key, resp in self._responses.items():
            if key in user_prompt:
                return resp
        return (
            "```python\ndef placeholder():\n    return 42\n```"
        )


# ---------------------------------------------------------------------------
# Generation task
# ---------------------------------------------------------------------------

@dataclass
class GenerationTask:
    """One benchmark task with its contexts for all conditions."""

    task_id: str
    task_description: str
    repository: str
    target_file: str
    target_commit: str
    target_signature: str
    test_code: str
    # Context items per condition (key = condition name)
    condition_contexts: dict[str, list[ContextItem]] = field(default_factory=dict)

    def get_context(self, condition: str) -> list[ContextItem]:
        if condition == "NO_CONTEXT":
            return []
        return self.condition_contexts.get(condition, [])


# ---------------------------------------------------------------------------
# Generation record
# ---------------------------------------------------------------------------

@dataclass
class GenerationRecord:
    """Raw generation output record (one per model call)."""

    task_id: str
    model: str
    condition: str
    sample_id: int
    prompt_hash: str
    prompt: str
    system_prompt: str
    context_ids: list[str]
    generated_output: str
    generation_timestamp: str
    configuration: dict

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "model": self.model,
            "condition": self.condition,
            "sample_id": self.sample_id,
            "prompt_hash": self.prompt_hash,
            "prompt": self.prompt,
            "system_prompt": self.system_prompt,
            "context_ids": self.context_ids,
            "generated_output": self.generated_output,
            "generation_timestamp": self.generation_timestamp,
            "configuration": self.configuration,
        }

    @classmethod
    def from_dict(cls, data: dict) -> GenerationRecord:
        return cls(
            task_id=data["task_id"],
            model=data["model"],
            condition=data["condition"],
            sample_id=data["sample_id"],
            prompt_hash=data["prompt_hash"],
            prompt=data["prompt"],
            system_prompt=data.get("system_prompt", ""),
            context_ids=data.get("context_ids", []),
            generated_output=data["generated_output"],
            generation_timestamp=data.get("generation_timestamp", ""),
            configuration=data.get("configuration", {}),
        )


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

@dataclass
class ExperimentManifest:
    """Frozen experiment manifest for reproducibility."""

    benchmark_version: str
    task_ids: list[str]
    conditions: list[str]
    model_config: dict
    prompt_template_hash: str
    samples_per_condition: int
    generation_timeout_seconds: int
    experiment_date: str
    random_seed: int | None = None
    retrieval_results_hash: str | None = None
    filtering_results_hash: str | None = None
    test_suite_hash: str | None = None

    def to_dict(self) -> dict:
        return {
            "benchmark_version": self.benchmark_version,
            "task_ids": self.task_ids,
            "conditions": self.conditions,
            "model_config": self.model_config,
            "prompt_template_hash": self.prompt_template_hash,
            "samples_per_condition": self.samples_per_condition,
            "generation_timeout_seconds": self.generation_timeout_seconds,
            "experiment_date": self.experiment_date,
            "random_seed": self.random_seed,
            "retrieval_results_hash": self.retrieval_results_hash,
            "filtering_results_hash": self.filtering_results_hash,
            "test_suite_hash": self.test_suite_hash,
        }


def compute_prompt_template_hash() -> str:
    """SHA-256 of the prompt template source for manifest tracking."""
    from janus.generation.prompts import _USER_TEMPLATE, SYSTEM_PROMPT
    combined = SYSTEM_PROMPT + "\n" + _USER_TEMPLATE
    return hashlib.sha256(combined.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Leakage checks
# ---------------------------------------------------------------------------

def check_leakage(
    rendered_prompt: str,
    target_solution: str | None = None,
    condition: str = "",
) -> list[str]:
    """Run automated leakage checks on a rendered prompt.

    Returns a list of leakage warnings (empty if clean).
    """
    warnings: list[str] = []

    # Check: target solution not in prompt
    if target_solution and target_solution.strip() in rendered_prompt:
        warnings.append("TARGET_SOLUTION_IN_PROMPT: Target solution found in rendered prompt.")

    # Check: condition name not leaked to model
    condition_keywords = ["NO_CONTEXT", "RAW", "STATIC_ONLY", "JANUS", "compatible", "incompatible"]
    for kw in condition_keywords:
        # Only flag if it appears in a context that reveals experiment design
        kw_lower = kw.lower()
        if f"condition: {kw_lower}" in rendered_prompt.lower() or f"condition is {kw_lower}" in rendered_prompt.lower():
            warnings.append(f"CONDITION_LEAKED: '{kw}' appears as condition label in prompt.")

    # Check: compatibility labels not in prompt
    compat_phrases = [
        "janus selected", "janus filtered", "compatibility-aware",
        "this context is compatible", "this context is incompatible",
    ]
    lower_prompt = rendered_prompt.lower()
    for phrase in compat_phrases:
        if phrase in lower_prompt:
            warnings.append(f"COMPATIBILITY_LABEL_LEAKED: '{phrase}' found in prompt.")

    return warnings


# ---------------------------------------------------------------------------
# Rate limiting & Checkpoint management
# ---------------------------------------------------------------------------

class RateLimiter:
    """Deterministic inter-request rate limiter / throttler.

    Guarantees at least `min_interval_seconds` between consecutive requests.
    """

    def __init__(self, min_interval_seconds: float = 0.0):
        self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        self._last_request_time: float | None = None

    def wait(self) -> float:
        """Wait if necessary to ensure at least min_interval_seconds has elapsed.

        Returns the number of seconds slept.
        """
        slept = 0.0
        if self._last_request_time is not None and self.min_interval_seconds > 0:
            elapsed = time.monotonic() - self._last_request_time
            if elapsed < self.min_interval_seconds:
                slept = self.min_interval_seconds - elapsed
                time.sleep(slept)
        self._last_request_time = time.monotonic()
        return slept


def load_checkpoint_records(
    checkpoint_path: Path,
) -> tuple[list[GenerationRecord], set[tuple[str, str, int]]]:
    """Load existing generation records from a JSONL checkpoint file.

    Returns:
        tuple[list[GenerationRecord], set[tuple[str, str, int]]]:
            1. Deduplicated list of records in file order.
            2. Set of completed unique experiment units: (task_id, condition, sample_id).
    """
    records: list[GenerationRecord] = []
    completed_keys: set[tuple[str, str, int]] = set()

    if not checkpoint_path.exists():
        return records, completed_keys

    with open(checkpoint_path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                record = GenerationRecord.from_dict(data)
                key = (record.task_id, record.condition, record.sample_id)
                if key not in completed_keys:
                    completed_keys.add(key)
                    records.append(record)
            except Exception as e:
                print(
                    f"WARNING: Skipping unparseable checkpoint line {line_no} in {checkpoint_path}: {e}",
                    file=sys.stderr,
                )

    return records, completed_keys


def append_checkpoint_record(checkpoint_path: Path, record: GenerationRecord) -> None:
    """Atomically append a single generation record to the checkpoint file and flush to disk."""
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    with open(checkpoint_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record.to_dict()) + "\n")
        f.flush()


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

def run_generation(
    tasks: list[GenerationTask],
    model: ModelInterface,
    conditions: list[str] | None = None,
    samples_per_condition: int = 1,
    output_dir: Path | None = None,
    output_file: str | Path | None = None,
    inter_request_delay_seconds: float = 0.0,
    resume: bool = True,
) -> tuple[list[GenerationRecord], ExperimentManifest]:
    """Run the generation experiment over tasks and conditions.

    Persists each generation immediately to a JSONL checkpoint file and supports
    resuming from existing checkpoints without duplicate records.

    Returns the list of generation records and the experiment manifest.
    """
    conditions = conditions or list(VALID_CONDITIONS)
    for c in conditions:
        if c not in VALID_CONDITIONS:
            raise ValueError(f"Invalid condition: {c!r}")

    output_dir = output_dir or (_ROOT / "results" / "generation")
    output_dir.mkdir(parents=True, exist_ok=True)

    if output_file is not None:
        gen_path = Path(output_file) if Path(output_file).is_absolute() else output_dir / output_file
    else:
        gen_path = output_dir / "raw_generations.jsonl"

    rate_limiter = RateLimiter(min_interval_seconds=inter_request_delay_seconds)

    records: list[GenerationRecord] = []
    completed_keys: set[tuple[str, str, int]] = set()

    if resume and gen_path.exists():
        records, completed_keys = load_checkpoint_records(gen_path)
        if records:
            print(f"Resumed {len(records)} existing checkpoint records from {gen_path.name}")
    elif not resume and gen_path.exists():
        # Truncate / clean start
        with open(gen_path, "w", encoding="utf-8") as f:
            pass

    experiment_date = datetime.now(timezone.utc).isoformat()

    for task in tasks:
        for condition in conditions:
            needed_samples = [
                s for s in range(1, samples_per_condition + 1)
                if (task.task_id, condition, s) not in completed_keys
            ]
            if not needed_samples:
                continue

            context_items = task.get_context(condition)
            rendered = render_prompt(
                task_id=task.task_id,
                task_description=task.task_description,
                repository=task.repository,
                target_file=task.target_file,
                target_commit=task.target_commit,
                target_signature=task.target_signature,
                condition=condition,
                context_items=context_items,
            )

            # Leakage check
            leakage = check_leakage(rendered.user_prompt, condition=condition)
            if leakage:
                print(f"WARNING: Leakage detected for {task.task_id}/{condition}: {leakage}",
                      file=sys.stderr)

            for sample_id in needed_samples:
                key = (task.task_id, condition, sample_id)

                # Deterministic rate limiting wait
                rate_limiter.wait()

                try:
                    output = model.generate(rendered.system_prompt, rendered.user_prompt)
                except Exception as exc:
                    print(
                        f"API / Generation failure for {task.task_id} [{condition}] sample {sample_id}: {exc}",
                        file=sys.stderr,
                    )
                    raise

                record = GenerationRecord(
                    task_id=task.task_id,
                    model=model.config.model_id,
                    condition=condition,
                    sample_id=sample_id,
                    prompt_hash=rendered.prompt_hash,
                    prompt=rendered.user_prompt,
                    system_prompt=rendered.system_prompt,
                    context_ids=rendered.context_ids,
                    generated_output=output,
                    generation_timestamp=datetime.now(timezone.utc).isoformat(),
                    configuration=model.config.to_dict(),
                )

                # Incremental persistence: immediate append & flush
                append_checkpoint_record(gen_path, record)
                records.append(record)
                completed_keys.add(key)

    # Build manifest
    manifest = ExperimentManifest(
        benchmark_version="v4-pilot",
        task_ids=[t.task_id for t in tasks],
        conditions=conditions,
        model_config=model.config.to_dict(),
        prompt_template_hash=compute_prompt_template_hash(),
        samples_per_condition=samples_per_condition,
        generation_timeout_seconds=30,
        experiment_date=experiment_date,
        random_seed=model.config.seed,
    )
    manifest_path = output_dir / "experiment_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest.to_dict(), indent=2) + "\n", encoding="utf-8"
    )

    return records, manifest


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _build_pilot_tasks() -> list[GenerationTask]:
    """Build minimal pilot tasks from the controlled benchmark.

    These tasks are designed for infrastructure validation only.
    """
    # Pilot task 1: Simple function generation
    task1 = GenerationTask(
        task_id="pilot-001",
        task_description=(
            "Write a Python function `add(a, b)` that returns the sum of two "
            "numbers."
        ),
        repository="janus-controlled",
        target_file="math_utils.py",
        target_commit="pilot-target-001",
        target_signature="def add(a, b): ...",
        test_code=(
            "_run_test('test_add_positive', lambda: "
            "    exec('assert add(2, 3) == 5', globals()))\n"
            "_run_test('test_add_negative', lambda: "
            "    exec('assert add(-1, 1) == 0', globals()))\n"
            "_run_test('test_add_zero', lambda: "
            "    exec('assert add(0, 0) == 0', globals()))\n"
        ),
        condition_contexts={
            "RAW": [
                ContextItem(
                    context_id="hist-add-old",
                    snippet="def add(a, b, verbose=False):\n    if verbose:\n        print(f'{a}+{b}')\n    return a + b",
                    rank=1,
                    source_commit="pilot-old-001",
                ),
            ],
            "STATIC_ONLY": [
                ContextItem(
                    context_id="hist-add-old",
                    snippet="def add(a, b, verbose=False):\n    if verbose:\n        print(f'{a}+{b}')\n    return a + b",
                    rank=1,
                    source_commit="pilot-old-001",
                ),
            ],
            "JANUS": [
                ContextItem(
                    context_id="hist-add-old",
                    snippet="def add(a, b, verbose=False):\n    if verbose:\n        print(f'{a}+{b}')\n    return a + b",
                    rank=1,
                    source_commit="pilot-old-001",
                ),
            ],
        },
    )

    # Pilot task 2: Function with parameter evolution (incompatible context)
    task2 = GenerationTask(
        task_id="pilot-002",
        task_description=(
            "Write a Python function `connect(host, port)` that returns "
            "a string 'connected to {host}:{port}'."
        ),
        repository="janus-controlled",
        target_file="network.py",
        target_commit="pilot-target-002",
        target_signature="def connect(host, port): ...",
        test_code=(
            "_run_test('test_connect', lambda: "
            "    exec('assert connect(\"localhost\", 8080) == \"connected to localhost:8080\"', globals()))\n"
        ),
        condition_contexts={
            "RAW": [
                ContextItem(
                    context_id="hist-connect-old",
                    snippet="def connect(host, port, timeout=30):\n    return f'connected to {host}:{port} (timeout={timeout})'",
                    rank=1,
                    source_commit="pilot-old-002",
                ),
            ],
            "STATIC_ONLY": [
                ContextItem(
                    context_id="hist-connect-filtered",
                    snippet="def connect(host, port, timeout=30):\n    return f'connected to {host}:{port} (timeout={timeout})'",
                    rank=1,
                    source_commit="pilot-old-002",
                ),
            ],
            "JANUS": [],  # JANUS filtering removed the incompatible context
        },
    )

    return [task1, task2]


if __name__ == "__main__":
    print("V4 Generation Experiment - Pilot Run")
    print("=" * 50)

    config = ModelConfig(
        model_id="stub-model",
        provider="mock",
        model_version="1.0",
        temperature=0.0,
        top_p=1.0,
        max_output_tokens=2048,
        seed=42,
    )
    model = MockModelInterface(config, responses={
        "add(a, b)": (
            "```python\n"
            "def add(a, b):\n"
            "    return a + b\n"
            "```"
        ),
        "connect(host, port)": (
            "```python\n"
            "def connect(host, port):\n"
            "    return f'connected to {host}:{port}'\n"
            "```"
        ),
    })

    tasks = _build_pilot_tasks()
    records, manifest = run_generation(
        tasks=tasks,
        model=model,
        conditions=list(VALID_CONDITIONS),
        samples_per_condition=1,
    )

    print(f"\nGenerated {len(records)} records across {len(tasks)} tasks")
    print(f"Manifest written to: results/generation/experiment_manifest.json")
    print(f"Generations written to: results/generation/raw_generations.jsonl")
    print(f"\nConditions: {manifest.conditions}")
    print(f"Prompt template hash: {manifest.prompt_template_hash[:16]}...")
