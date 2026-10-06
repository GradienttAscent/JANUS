"""Tests for the V4 generation evaluation pipeline.

Tests cover prompt rendering, condition handling, output schema, code
extraction, execution-result classification, timeout handling, environment
failure handling, metric calculation, paired analysis, manifest generation,
and leakage checks.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import textwrap
from pathlib import Path

import pytest

from janus.generation.evaluator import (
    ConditionMetrics,
    ExecutionOutcome,
    ExecutionResult,
    FailureCategory,
    FailureRecord,
    TestDetail,
    check_syntax,
    compute_condition_metrics,
    evaluate_generation,
    execute_in_sandbox,
    extract_code,
)
from janus.generation.prompts import (
    SYSTEM_PROMPT,
    ContextItem,
    RenderedPrompt,
    render_prompt,
)


# =========================================================================
# Prompt rendering tests
# =========================================================================

class TestPromptRendering:
    """Tests for the prompt construction module."""

    def test_render_no_context_prompt(self):
        prompt = render_prompt(
            task_id="t1",
            task_description="Write function foo.",
            repository="test-repo",
            target_file="api.py",
            target_commit="abc123",
            target_signature="def foo(x): ...",
            condition="NO_CONTEXT",
        )
        assert isinstance(prompt, RenderedPrompt)
        assert prompt.task_id == "t1"
        assert prompt.condition == "NO_CONTEXT"
        assert prompt.context_ids == []
        assert "No retrieved examples" in prompt.user_prompt
        assert prompt.prompt_hash  # non-empty

    def test_render_with_context(self):
        items = [
            ContextItem("ctx-1", "def foo(x): return x", rank=1, source_commit="old1"),
            ContextItem("ctx-2", "def foo(x, y): return x+y", rank=2, source_commit="old2"),
        ]
        prompt = render_prompt(
            task_id="t2",
            task_description="Write function foo.",
            repository="test-repo",
            target_file="api.py",
            target_commit="abc123",
            target_signature="def foo(x): ...",
            condition="RAW",
            context_items=items,
        )
        assert prompt.context_ids == ["ctx-1", "ctx-2"]
        assert "Example 1" in prompt.user_prompt
        assert "Example 2" in prompt.user_prompt
        assert "def foo(x): return x" in prompt.user_prompt

    def test_prompt_does_not_reveal_condition(self):
        """Prompt must not tell the model which condition it is in."""
        for condition in ("NO_CONTEXT", "RAW", "STATIC_ONLY", "JANUS"):
            prompt = render_prompt(
                task_id="t3",
                task_description="Write function foo.",
                repository="test-repo",
                target_file="api.py",
                target_commit="abc123",
                target_signature="def foo(x): ...",
                condition=condition,
            )
            # The condition name should not appear in the user prompt
            assert condition not in prompt.user_prompt
            # Should not mention JANUS or compatibility labels
            assert "janus" not in prompt.user_prompt.lower()
            assert "compatible" not in prompt.user_prompt.lower()
            assert "incompatible" not in prompt.user_prompt.lower()

    def test_prompt_hash_is_deterministic(self):
        kwargs = dict(
            task_id="t4",
            task_description="Write foo.",
            repository="repo",
            target_file="f.py",
            target_commit="sha",
            target_signature="def foo(): ...",
            condition="NO_CONTEXT",
        )
        p1 = render_prompt(**kwargs)
        p2 = render_prompt(**kwargs)
        assert p1.prompt_hash == p2.prompt_hash

    def test_different_contexts_produce_different_hashes(self):
        base = dict(
            task_id="t5",
            task_description="Write foo.",
            repository="repo",
            target_file="f.py",
            target_commit="sha",
            target_signature="def foo(): ...",
        )
        p1 = render_prompt(**base, condition="NO_CONTEXT")
        p2 = render_prompt(
            **base,
            condition="RAW",
            context_items=[ContextItem("c1", "code", 1, "old")],
        )
        assert p1.prompt_hash != p2.prompt_hash

    def test_prompt_sections_present(self):
        prompt = render_prompt(
            task_id="t6",
            task_description="Task desc.",
            repository="repo",
            target_file="f.py",
            target_commit="sha",
            target_signature="def f(): ...",
            condition="NO_CONTEXT",
        )
        assert "## Task" in prompt.user_prompt
        assert "## Target file context" in prompt.user_prompt
        assert "## Retrieved code examples" in prompt.user_prompt
        assert "## Output requirements" in prompt.user_prompt


# =========================================================================
# Code extraction tests
# =========================================================================

class TestCodeExtraction:
    """Tests for extract_code."""

    def test_extract_python_fenced(self):
        output = "Here is the code:\n```python\ndef foo():\n    return 42\n```\nDone."
        code = extract_code(output)
        assert code == "def foo():\n    return 42"

    def test_extract_generic_fenced(self):
        output = "```\ndef bar():\n    pass\n```"
        code = extract_code(output)
        assert code == "def bar():\n    pass"

    def test_no_code_block(self):
        output = "Just some text without code blocks."
        assert extract_code(output) is None

    def test_empty_output(self):
        assert extract_code("") is None

    def test_extracts_first_block(self):
        output = "```python\nfirst\n```\n```python\nsecond\n```"
        code = extract_code(output)
        assert code == "first"


# =========================================================================
# Syntax check tests
# =========================================================================

class TestSyntaxCheck:
    """Tests for check_syntax."""

    def test_valid_syntax(self):
        ok, err = check_syntax("def foo():\n    return 1")
        assert ok is True
        assert err is None

    def test_invalid_syntax(self):
        ok, err = check_syntax("def foo(:\n    return 1")
        assert ok is False
        assert err is not None


# =========================================================================
# Execution tests
# =========================================================================

class TestExecution:
    """Tests for sandbox execution."""

    def test_successful_execution(self):
        code = "def add(a, b): return a + b"
        test_code = "_run_test('test_add', lambda: exec('assert add(1,2)==3', globals()))"
        sandbox = execute_in_sandbox(code, test_code, timeout=10)
        assert sandbox["outcome"] == "ok"
        parsed = sandbox["parsed_result"]
        assert parsed["passed"] == 1
        assert parsed["failed"] == 0

    def test_failing_test(self):
        code = "def add(a, b): return a - b"  # wrong
        test_code = "_run_test('test_add', lambda: exec('assert add(1,2)==3', globals()))"
        sandbox = execute_in_sandbox(code, test_code, timeout=10)
        assert sandbox["outcome"] == "ok"  # harness succeeded
        parsed = sandbox["parsed_result"]
        assert parsed["failed"] == 1

    def test_runtime_error(self):
        code = "raise RuntimeError('boom')"
        test_code = "_run_test('t', lambda: None)"
        sandbox = execute_in_sandbox(code, test_code, timeout=10)
        assert sandbox["outcome"] == "runtime_error"

    def test_timeout(self):
        code = "import time; time.sleep(100)"
        test_code = "_run_test('t', lambda: None)"
        sandbox = execute_in_sandbox(code, test_code, timeout=2)
        assert sandbox["outcome"] == "timeout"


# =========================================================================
# Evaluate generation end-to-end tests
# =========================================================================

class TestEvaluateGeneration:
    """Tests for the high-level evaluate_generation function."""

    def test_pass(self):
        model_output = "```python\ndef add(a, b): return a + b\n```"
        test_code = "_run_test('test_add', lambda: exec('assert add(2,3)==5', globals()))"
        result = evaluate_generation(
            task_id="e1", model="test", condition="NO_CONTEXT",
            sample_id=1, model_output=model_output, test_code=test_code,
            timeout=10,
        )
        assert result.outcome == ExecutionOutcome.PASS
        assert result.generation_produced is True
        assert result.code_extracted is True
        assert result.parses is True
        assert result.tests_executed is True
        assert result.complete_task_success is True
        assert result.tests_passed >= 1

    def test_fail(self):
        model_output = "```python\ndef add(a, b): return a - b\n```"
        test_code = "_run_test('test_add', lambda: exec('assert add(2,3)==5', globals()))"
        result = evaluate_generation(
            task_id="e2", model="test", condition="RAW",
            sample_id=1, model_output=model_output, test_code=test_code,
            timeout=10,
        )
        assert result.outcome == ExecutionOutcome.FAIL
        assert result.complete_task_success is False

    def test_no_output(self):
        result = evaluate_generation(
            task_id="e3", model="test", condition="NO_CONTEXT",
            sample_id=1, model_output="", test_code="pass",
            timeout=10,
        )
        assert result.outcome == ExecutionOutcome.NO_CODE_EXTRACTED
        assert result.generation_produced is False

    def test_no_code_block(self):
        result = evaluate_generation(
            task_id="e4", model="test", condition="NO_CONTEXT",
            sample_id=1, model_output="Just text, no code block.",
            test_code="pass", timeout=10,
        )
        assert result.outcome == ExecutionOutcome.NO_CODE_EXTRACTED
        assert result.generation_produced is True
        assert result.code_extracted is False

    def test_syntax_error(self):
        model_output = "```python\ndef foo(:\n```"
        result = evaluate_generation(
            task_id="e5", model="test", condition="NO_CONTEXT",
            sample_id=1, model_output=model_output, test_code="pass",
            timeout=10,
        )
        assert result.outcome == ExecutionOutcome.SYNTAX_ERROR

    def test_timeout(self):
        model_output = "```python\nimport time; time.sleep(100)\n```"
        result = evaluate_generation(
            task_id="e6", model="test", condition="RAW",
            sample_id=1, model_output=model_output,
            test_code="_run_test('t', lambda: None)",
            timeout=2,
        )
        assert result.outcome == ExecutionOutcome.TIMEOUT
        assert result.timeout is True

    def test_result_to_dict(self):
        result = evaluate_generation(
            task_id="e7", model="m", condition="JANUS",
            sample_id=1,
            model_output="```python\nx = 1\n```",
            test_code="_run_test('t', lambda: exec('assert x==1', globals()))",
            timeout=10,
        )
        d = result.to_dict()
        assert d["task_id"] == "e7"
        assert d["condition"] == "JANUS"
        assert isinstance(d["outcome"], str)


# =========================================================================
# Condition handling tests
# =========================================================================

class TestConditionHandling:
    """Tests that conditions are handled correctly."""

    def test_all_conditions_produce_valid_prompts(self):
        for cond in ("NO_CONTEXT", "RAW", "STATIC_ONLY", "JANUS"):
            ctx = [] if cond == "NO_CONTEXT" else [
                ContextItem("c1", "code", 1, "old")
            ]
            prompt = render_prompt(
                task_id="ch1",
                task_description="Task.",
                repository="r",
                target_file="f.py",
                target_commit="sha",
                target_signature="def f(): ...",
                condition=cond,
                context_items=ctx,
            )
            assert prompt.condition == cond

    def test_no_context_has_no_context_ids(self):
        prompt = render_prompt(
            task_id="ch2",
            task_description="Task.",
            repository="r",
            target_file="f.py",
            target_commit="sha",
            target_signature="def f(): ...",
            condition="NO_CONTEXT",
        )
        assert prompt.context_ids == []

    def test_identical_context_same_hash(self):
        """Same content, different condition name should produce same prompt hash
        since conditions are not included in the prompt text."""
        items = [ContextItem("c1", "code", 1, "old")]
        base = dict(
            task_id="ch3",
            task_description="Task.",
            repository="r",
            target_file="f.py",
            target_commit="sha",
            target_signature="def f(): ...",
            context_items=items,
        )
        p1 = render_prompt(**base, condition="RAW")
        p2 = render_prompt(**base, condition="STATIC_ONLY")
        # Same prompt content means same hash
        assert p1.prompt_hash == p2.prompt_hash


# =========================================================================
# Metrics tests
# =========================================================================

class TestMetrics:
    """Tests for metric computation."""

    def _make_result(self, task_id, condition, outcome, tests_passed=0, tests_failed=0):
        return ExecutionResult(
            task_id=task_id,
            model="test",
            condition=condition,
            sample_id=1,
            outcome=outcome,
            tests_passed=tests_passed,
            tests_failed=tests_failed,
            tests_total=tests_passed + tests_failed,
            complete_task_success=outcome == ExecutionOutcome.PASS,
        )

    def test_pass_rate(self):
        results = [
            self._make_result("t1", "NO_CONTEXT", ExecutionOutcome.PASS, 2, 0),
            self._make_result("t2", "NO_CONTEXT", ExecutionOutcome.FAIL, 1, 1),
        ]
        metrics = compute_condition_metrics(results)
        m = metrics["NO_CONTEXT"]
        assert m.pass_rate == 0.5
        assert m.total_tasks == 2

    def test_separate_conditions(self):
        results = [
            self._make_result("t1", "NO_CONTEXT", ExecutionOutcome.PASS, 1, 0),
            self._make_result("t1", "RAW", ExecutionOutcome.FAIL, 0, 1),
        ]
        metrics = compute_condition_metrics(results)
        assert metrics["NO_CONTEXT"].pass_rate == 1.0
        assert metrics["RAW"].pass_rate == 0.0

    def test_test_pass_fraction(self):
        results = [
            self._make_result("t1", "X", ExecutionOutcome.FAIL, 3, 2),
        ]
        m = compute_condition_metrics(results)["X"]
        assert m.test_pass_fraction == 3 / 5

    def test_empty_results(self):
        metrics = compute_condition_metrics([])
        assert metrics == {}


# =========================================================================
# Paired analysis tests
# =========================================================================

class TestPairedAnalysis:
    """Tests for statistical analysis functions."""

    def test_compare_identical_conditions(self):
        # Import here to avoid circular imports at module level
        from experiments.generation.analyze_generation import compare_conditions

        results = [
            {"task_id": "t1", "condition": "A", "sample_id": 1,
             "outcome": "pass", "complete_task_success": True},
            {"task_id": "t1", "condition": "B", "sample_id": 1,
             "outcome": "pass", "complete_task_success": True},
            {"task_id": "t2", "condition": "A", "sample_id": 1,
             "outcome": "fail", "complete_task_success": False},
            {"task_id": "t2", "condition": "B", "sample_id": 1,
             "outcome": "fail", "complete_task_success": False},
        ]
        comp = compare_conditions(results, "A", "B")
        assert comp.n_tasks == 2
        assert comp.absolute_difference == 0.0
        assert comp.n_discordant_ab == 0
        assert comp.n_discordant_ba == 0

    def test_compare_different_conditions(self):
        from experiments.generation.analyze_generation import compare_conditions

        results = [
            {"task_id": "t1", "condition": "A", "sample_id": 1,
             "outcome": "fail", "complete_task_success": False},
            {"task_id": "t1", "condition": "B", "sample_id": 1,
             "outcome": "pass", "complete_task_success": True},
        ]
        comp = compare_conditions(results, "A", "B")
        assert comp.pass_a == 0
        assert comp.pass_b == 1
        assert comp.absolute_difference == 1.0
        assert comp.n_discordant_ba == 1


# =========================================================================
# Manifest tests
# =========================================================================

class TestManifest:
    """Tests for experiment manifest generation."""

    def test_manifest_fields(self):
        from experiments.generation.run_generation import (
            ExperimentManifest,
            compute_prompt_template_hash,
        )

        manifest = ExperimentManifest(
            benchmark_version="v4-test",
            task_ids=["t1", "t2"],
            conditions=["NO_CONTEXT", "RAW"],
            model_config={"model_id": "test"},
            prompt_template_hash=compute_prompt_template_hash(),
            samples_per_condition=1,
            generation_timeout_seconds=30,
            experiment_date="2026-01-01T00:00:00Z",
        )
        d = manifest.to_dict()
        assert "benchmark_version" in d
        assert d["task_ids"] == ["t1", "t2"]
        assert d["prompt_template_hash"]  # non-empty

    def test_prompt_template_hash_stable(self):
        from experiments.generation.run_generation import compute_prompt_template_hash

        h1 = compute_prompt_template_hash()
        h2 = compute_prompt_template_hash()
        assert h1 == h2


# =========================================================================
# Leakage check tests
# =========================================================================

class TestLeakageChecks:
    """Tests for leakage detection."""

    def test_clean_prompt_has_no_leakage(self):
        from experiments.generation.run_generation import check_leakage

        prompt = render_prompt(
            task_id="leak1",
            task_description="Write foo.",
            repository="r",
            target_file="f.py",
            target_commit="sha",
            target_signature="def foo(): ...",
            condition="NO_CONTEXT",
        )
        warnings = check_leakage(prompt.user_prompt)
        assert warnings == []

    def test_solution_leakage_detected(self):
        from experiments.generation.run_generation import check_leakage

        prompt_text = "Write foo. def foo(): return 42"
        solution = "def foo(): return 42"
        warnings = check_leakage(prompt_text, target_solution=solution)
        assert any("TARGET_SOLUTION" in w for w in warnings)

    def test_condition_label_leakage(self):
        from experiments.generation.run_generation import check_leakage

        # The check looks for "condition: <keyword>" in lowered text
        prompt_text = "The condition: no_context is applied."
        warnings = check_leakage(prompt_text, condition="NO_CONTEXT")
        assert any("CONDITION_LEAKED" in w for w in warnings)


# =========================================================================
# Output schema tests
# =========================================================================

class TestOutputSchema:
    """Tests that output records conform to the expected schema."""

    def test_generation_record_schema(self):
        from experiments.generation.run_generation import GenerationRecord

        record = GenerationRecord(
            task_id="s1",
            model="m",
            condition="RAW",
            sample_id=1,
            prompt_hash="abc",
            prompt="p",
            system_prompt="sp",
            context_ids=["c1"],
            generated_output="out",
            generation_timestamp="2026-01-01T00:00:00Z",
            configuration={"model_id": "m"},
        )
        d = record.to_dict()
        required_keys = {
            "task_id", "model", "condition", "sample_id", "prompt_hash",
            "prompt", "context_ids", "generated_output",
            "generation_timestamp", "configuration",
        }
        assert required_keys.issubset(d.keys())

    def test_execution_result_schema(self):
        result = ExecutionResult(
            task_id="s2", model="m", condition="JANUS",
            sample_id=1, outcome=ExecutionOutcome.PASS,
        )
        d = result.to_dict()
        assert d["outcome"] == "pass"
        assert "tests_passed" in d
        assert "tests_failed" in d

    def test_failure_record_schema(self):
        fr = FailureRecord(
            task_id="s3",
            condition="RAW",
            context_ids=["c1"],
            generated_code="code",
            test_failure="error",
            failure_categories=[FailureCategory.OBSOLETE_API_CALL.value],
        )
        d = fr.to_dict()
        assert d["failure_categories"] == ["copied_obsolete_api_call"]


# =========================================================================
# Environment failure handling tests
# =========================================================================

class TestEnvironmentFailure:
    """Tests that environment failures are classified separately."""

    def test_environment_failure_classification(self):
        result = ExecutionResult(
            task_id="ef1", model="m", condition="NO_CONTEXT",
            sample_id=1,
            outcome=ExecutionOutcome.ENVIRONMENT_FAILURE,
            environment_failure=True,
        )
        assert result.outcome == ExecutionOutcome.ENVIRONMENT_FAILURE
        assert result.environment_failure is True

    def test_environment_failure_separate_from_model_failure(self):
        results = [
            ExecutionResult(
                task_id="ef2", model="m", condition="X",
                sample_id=1, outcome=ExecutionOutcome.RUNTIME_ERROR,
            ),
            ExecutionResult(
                task_id="ef3", model="m", condition="X",
                sample_id=1, outcome=ExecutionOutcome.ENVIRONMENT_FAILURE,
                environment_failure=True,
            ),
        ]
        metrics = compute_condition_metrics(results)
        m = metrics["X"]
        assert m.runtime_error_count == 1
        assert m.environment_failure_count == 1


# =========================================================================
# Failure taxonomy tests
# =========================================================================

class TestFailureTaxonomy:
    """Tests for the failure category enumeration."""

    def test_all_categories_have_string_values(self):
        for cat in FailureCategory:
            assert isinstance(cat.value, str)
            assert len(cat.value) > 0

    def test_expected_categories_exist(self):
        expected = {
            "copied_obsolete_api_call",
            "wrong_parameter_name",
            "removed_parameter_used",
            "hallucinated_api",
            "execution_environment_failure",
            "other",
        }
        actual = {cat.value for cat in FailureCategory}
        assert expected.issubset(actual)
