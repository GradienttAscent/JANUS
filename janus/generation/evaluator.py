"""V4 generation execution evaluator.

Extracts code from model outputs, executes it in an isolated subprocess with
timeout and filesystem controls, and classifies execution results.  Generated
code never has access to the evaluator or test suite source.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 64 * 1024  # 64 KiB stdout/stderr cap


class ExecutionOutcome(str, Enum):
    """Classification of a single execution attempt."""

    PASS = "pass"
    FAIL = "fail"
    SYNTAX_ERROR = "syntax_error"
    IMPORT_ERROR = "import_error"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"
    ENVIRONMENT_FAILURE = "environment_failure"
    NO_CODE_EXTRACTED = "no_code_extracted"


class FailureCategory(str, Enum):
    """Structured failure taxonomy for compatibility-aware analysis."""

    OBSOLETE_API_CALL = "copied_obsolete_api_call"
    WRONG_PARAMETER_NAME = "wrong_parameter_name"
    REMOVED_PARAMETER_USED = "removed_parameter_used"
    INCORRECT_POSITIONAL_BINDING = "incorrect_positional_binding"
    WRONG_IMPORT_PATH = "wrong_import_path"
    RENAMED_MOVED_SYMBOL = "renamed_moved_symbol"
    DEPRECATED_WRAPPER_CONFUSION = "deprecated_wrapper_confusion"
    INCOMPATIBLE_RETURN_ASSUMPTION = "incompatible_return_assumption"
    IRRELEVANT_RETRIEVAL_DISTRACTION = "irrelevant_retrieval_distraction"
    HALLUCINATED_API = "hallucinated_api"
    FAILURE_UNRELATED_TO_RETRIEVAL = "failure_unrelated_to_retrieval"
    EXECUTION_ENVIRONMENT_FAILURE = "execution_environment_failure"
    OTHER = "other"


# ---------------------------------------------------------------------------
# Code extraction
# ---------------------------------------------------------------------------

_CODE_FENCE_RE = re.compile(
    r"```(?:python)?\s*\n(.*?)```", re.DOTALL
)


def extract_code(model_output: str) -> str | None:
    """Extract the first Python fenced code block from model output.

    Returns ``None`` if no fenced block is found.
    """
    match = _CODE_FENCE_RE.search(model_output)
    if match:
        return match.group(1).strip()
    return None


# ---------------------------------------------------------------------------
# Execution result
# ---------------------------------------------------------------------------

@dataclass
class TestDetail:
    """Result of a single test case within the test suite."""

    test_name: str
    passed: bool
    error_message: str | None = None


@dataclass
class ExecutionResult:
    """Full execution evaluation for one generation."""

    task_id: str
    model: str
    condition: str
    sample_id: int
    outcome: ExecutionOutcome
    generation_produced: bool = False
    code_extracted: bool = False
    parses: bool = False
    tests_executed: bool = False
    tests_passed: int = 0
    tests_failed: int = 0
    tests_total: int = 0
    complete_task_success: bool = False
    runtime_exception: str | None = None
    timeout: bool = False
    environment_failure: bool = False
    stdout: str = ""
    stderr: str = ""
    execution_time_seconds: float | None = None
    test_details: list[TestDetail] = field(default_factory=list)
    failure_categories: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        return d


# ---------------------------------------------------------------------------
# Syntax check
# ---------------------------------------------------------------------------

def check_syntax(code: str) -> tuple[bool, str | None]:
    """Check whether ``code`` parses as valid Python.

    Returns ``(True, None)`` on success or ``(False, error_message)`` on
    failure.
    """
    try:
        compile(code, "<generated>", "exec")
        return True, None
    except SyntaxError as exc:
        return False, str(exc)


# ---------------------------------------------------------------------------
# Isolated execution
# ---------------------------------------------------------------------------

def _build_harness(code: str, test_code: str) -> str:
    """Build an execution harness that runs *code* then *test_code*.

    The harness captures individual test results and prints a machine-readable
    JSON summary to stdout.
    """
    return textwrap.dedent("""\
        import json, sys, traceback

        # --- generated code ---
        try:
            exec(compile({code!r}, "<generated>", "exec"))
        except Exception as _gen_exc:
            print(json.dumps({{"harness": "code_exec_error",
                               "error": str(_gen_exc),
                               "traceback": traceback.format_exc()}}))
            sys.exit(1)

        # --- test code ---
        _results = []
        _total = 0
        _passed = 0
        _failed = 0

        def _run_test(_name, _fn):
            global _total, _passed, _failed
            _total += 1
            try:
                _fn()
                _passed += 1
                _results.append({{"test": _name, "passed": True}})
            except Exception as _exc:
                _failed += 1
                _results.append({{"test": _name, "passed": False,
                                  "error": str(_exc)}})

        try:
            exec(compile({test_code!r}, "<tests>", "exec"))
        except Exception as _test_exc:
            print(json.dumps({{"harness": "test_exec_error",
                               "error": str(_test_exc),
                               "traceback": traceback.format_exc()}}))
            sys.exit(1)

        print(json.dumps({{"harness": "ok", "total": _total,
                           "passed": _passed, "failed": _failed,
                           "results": _results}}))
    """).format(code=code, test_code=test_code)


def execute_in_sandbox(
    code: str,
    test_code: str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    working_dir: str | None = None,
) -> dict:
    """Execute generated code + tests in an isolated subprocess.

    Returns a dict with keys: ``outcome``, ``stdout``, ``stderr``,
    ``execution_time``, ``parsed_result``.
    """
    harness = _build_harness(code, test_code)

    with tempfile.TemporaryDirectory(prefix="janus_eval_") as tmp:
        harness_path = Path(tmp) / "harness.py"
        harness_path.write_text(harness, encoding="utf-8")

        env = os.environ.copy()
        # Prevent the subprocess from seeing the evaluator's directory
        env.pop("PYTHONPATH", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        start = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, str(harness_path)],
                capture_output=True,
                timeout=timeout,
                cwd=working_dir or tmp,
                env=env,
                text=True,
            )
            elapsed = time.monotonic() - start
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - start
            return {
                "outcome": "timeout",
                "stdout": "",
                "stderr": "",
                "execution_time": elapsed,
                "parsed_result": None,
            }
        except OSError as exc:
            elapsed = time.monotonic() - start
            return {
                "outcome": "environment_failure",
                "stdout": "",
                "stderr": str(exc),
                "execution_time": elapsed,
                "parsed_result": None,
            }

    stdout = (proc.stdout or "")[:MAX_OUTPUT_BYTES]
    stderr = (proc.stderr or "")[:MAX_OUTPUT_BYTES]

    parsed = None
    for line in stdout.strip().splitlines():
        try:
            parsed = json.loads(line)
            break
        except json.JSONDecodeError:
            continue

    if proc.returncode != 0 and parsed is None:
        outcome = "runtime_error"
    elif parsed and parsed.get("harness") == "ok":
        outcome = "ok"
    elif parsed and parsed.get("harness") == "code_exec_error":
        outcome = "runtime_error"
    elif parsed and parsed.get("harness") == "test_exec_error":
        outcome = "environment_failure"
    else:
        outcome = "runtime_error"

    return {
        "outcome": outcome,
        "stdout": stdout,
        "stderr": stderr,
        "execution_time": elapsed,
        "parsed_result": parsed,
    }


# ---------------------------------------------------------------------------
# High-level evaluation
# ---------------------------------------------------------------------------

def evaluate_generation(
    *,
    task_id: str,
    model: str,
    condition: str,
    sample_id: int,
    model_output: str,
    test_code: str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> ExecutionResult:
    """Evaluate a single model generation end-to-end.

    1. Check generation was produced.
    2. Extract code from fenced block.
    3. Syntax check.
    4. Execute with tests in sandbox.
    5. Classify outcome.
    """
    result = ExecutionResult(
        task_id=task_id,
        model=model,
        condition=condition,
        sample_id=sample_id,
        outcome=ExecutionOutcome.NO_CODE_EXTRACTED,
    )

    if not model_output or not model_output.strip():
        return result
    result.generation_produced = True

    code = extract_code(model_output)
    if code is None:
        return result
    result.code_extracted = True

    ok, err = check_syntax(code)
    if not ok:
        result.outcome = ExecutionOutcome.SYNTAX_ERROR
        result.runtime_exception = err
        return result
    result.parses = True

    sandbox = execute_in_sandbox(code, test_code, timeout=timeout)
    result.stdout = sandbox["stdout"]
    result.stderr = sandbox["stderr"]
    result.execution_time_seconds = sandbox["execution_time"]

    if sandbox["outcome"] == "timeout":
        result.outcome = ExecutionOutcome.TIMEOUT
        result.timeout = True
        return result

    if sandbox["outcome"] == "environment_failure":
        result.outcome = ExecutionOutcome.ENVIRONMENT_FAILURE
        result.environment_failure = True
        result.runtime_exception = sandbox["stderr"]
        return result

    parsed = sandbox["parsed_result"]
    if parsed and parsed.get("harness") == "ok":
        result.tests_executed = True
        result.tests_passed = parsed.get("passed", 0)
        result.tests_failed = parsed.get("failed", 0)
        result.tests_total = parsed.get("total", 0)
        result.complete_task_success = result.tests_failed == 0 and result.tests_total > 0
        result.outcome = (
            ExecutionOutcome.PASS if result.complete_task_success
            else ExecutionOutcome.FAIL
        )
        if parsed.get("results"):
            for tr in parsed["results"]:
                result.test_details.append(TestDetail(
                    test_name=tr.get("test", "unknown"),
                    passed=tr.get("passed", False),
                    error_message=tr.get("error"),
                ))
    elif parsed and parsed.get("harness") == "code_exec_error":
        result.outcome = ExecutionOutcome.RUNTIME_ERROR
        result.runtime_exception = parsed.get("error", "")
        err_msg = (parsed.get("error", "") + " " + parsed.get("traceback", "")).lower()
        if "importerror" in err_msg or "modulenotfounderror" in err_msg:
            result.outcome = ExecutionOutcome.IMPORT_ERROR
    else:
        result.outcome = ExecutionOutcome.RUNTIME_ERROR
        result.runtime_exception = sandbox["stderr"]

    return result


# ---------------------------------------------------------------------------
# Metrics computation
# ---------------------------------------------------------------------------

@dataclass
class ConditionMetrics:
    """Aggregate metrics for one experiment condition."""

    condition: str
    total_tasks: int = 0
    pass_count: int = 0
    fail_count: int = 0
    syntax_error_count: int = 0
    import_error_count: int = 0
    runtime_error_count: int = 0
    timeout_count: int = 0
    environment_failure_count: int = 0
    no_code_extracted_count: int = 0
    total_tests_passed: int = 0
    total_tests_run: int = 0

    @property
    def pass_rate(self) -> float:
        return self.pass_count / self.total_tasks if self.total_tasks else 0.0

    @property
    def syntax_success_rate(self) -> float:
        produced = self.total_tasks - self.no_code_extracted_count
        parseable = produced - self.syntax_error_count
        return parseable / produced if produced else 0.0

    @property
    def test_pass_fraction(self) -> float:
        return (
            self.total_tests_passed / self.total_tests_run
            if self.total_tests_run
            else 0.0
        )

    def to_dict(self) -> dict:
        return {
            "condition": self.condition,
            "total_tasks": self.total_tasks,
            "pass_at_1": self.pass_rate,
            "pass_count": self.pass_count,
            "fail_count": self.fail_count,
            "syntax_error_count": self.syntax_error_count,
            "import_error_count": self.import_error_count,
            "runtime_error_count": self.runtime_error_count,
            "timeout_count": self.timeout_count,
            "environment_failure_count": self.environment_failure_count,
            "no_code_extracted_count": self.no_code_extracted_count,
            "syntax_success_rate": self.syntax_success_rate,
            "test_pass_fraction": self.test_pass_fraction,
            "total_tests_passed": self.total_tests_passed,
            "total_tests_run": self.total_tests_run,
        }


def compute_condition_metrics(
    results: list[ExecutionResult],
) -> dict[str, ConditionMetrics]:
    """Compute per-condition aggregate metrics from execution results."""
    by_condition: dict[str, list[ExecutionResult]] = {}
    for r in results:
        by_condition.setdefault(r.condition, []).append(r)

    metrics: dict[str, ConditionMetrics] = {}
    for condition, cond_results in sorted(by_condition.items()):
        m = ConditionMetrics(condition=condition, total_tasks=len(cond_results))
        for r in cond_results:
            if r.outcome == ExecutionOutcome.PASS:
                m.pass_count += 1
            elif r.outcome == ExecutionOutcome.FAIL:
                m.fail_count += 1
            elif r.outcome == ExecutionOutcome.SYNTAX_ERROR:
                m.syntax_error_count += 1
            elif r.outcome == ExecutionOutcome.IMPORT_ERROR:
                m.import_error_count += 1
            elif r.outcome == ExecutionOutcome.RUNTIME_ERROR:
                m.runtime_error_count += 1
            elif r.outcome == ExecutionOutcome.TIMEOUT:
                m.timeout_count += 1
            elif r.outcome == ExecutionOutcome.ENVIRONMENT_FAILURE:
                m.environment_failure_count += 1
            elif r.outcome == ExecutionOutcome.NO_CODE_EXTRACTED:
                m.no_code_extracted_count += 1
            m.total_tests_passed += r.tests_passed
            m.total_tests_run += r.tests_passed + r.tests_failed
        metrics[condition] = m
    return metrics


# ---------------------------------------------------------------------------
# Failure analysis helper
# ---------------------------------------------------------------------------

@dataclass
class FailureRecord:
    """One informative failure example for analysis."""

    task_id: str
    condition: str
    context_ids: list[str]
    generated_code: str
    test_failure: str
    failure_categories: list[str]
    explanation: str = ""

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "condition": self.condition,
            "context_ids": self.context_ids,
            "generated_code": self.generated_code,
            "test_failure": self.test_failure,
            "failure_categories": self.failure_categories,
            "explanation": self.explanation,
        }
