"""Tests for the V3 to V4 dataset adapter."""

import json
from pathlib import Path
import pytest

from experiments.generation.build_v4_dataset import build_v4_dataset, validate_tasks_for_execution


def test_build_v4_dataset(tmp_path):
    """Test mapping V3 data to V4 GenerationTask objects."""

    mock_v3_data = {
        "bm25_runs": {
            "10": [
                {
                    "query_id": "q1",
                    "case_id": "case-1",
                    "repo": "test/repo",
                    "retrieved_slots": [
                        {
                            "chunk_id": "c1",
                            "historical_source": "def foo(): pass",
                            "rank": 1,
                            "source_commit": "abc1234",
                            "filter_verdicts": {
                                "raw": True,
                                "static_only": True
                            },
                            "compatibility_status": "incompatible"
                        },
                        {
                            "chunk_id": "c2",
                            "historical_source": "def bar(): pass",
                            "rank": 2,
                            "source_commit": "def5678",
                            "filter_verdicts": {
                                "raw": True,
                                "static_only": False
                            },
                            "compatibility_status": "compatible"
                        }
                    ]
                }
            ]
        },
        "queries": [
            {
                "query_id": "q1",
                "case_id": "case-1",
                "repo": "test/repo",
                "target_commit": "xyz987",
                "file_path": "test.py",
                "target_definition": "def foo(x): pass"
            }
        ]
    }

    test_file = tmp_path / "v3_mock.json"
    test_file.write_text(json.dumps(mock_v3_data))

    tasks, stats = build_v4_dataset(test_file)

    assert len(tasks) == 1
    t = tasks[0]

    # Check fields mapped correctly
    assert t.task_id == "case-1"
    assert t.repository == "test/repo"
    assert t.target_commit == "xyz987"
    assert t.target_file == "test.py"
    assert t.target_signature == "def foo(x): pass"

    # Check empty fields for missing data
    assert t.task_description == ""
    assert t.test_code == ""

    # Check conditions
    assert "RAW" in t.condition_contexts
    assert len(t.condition_contexts["RAW"]) == 2
    assert t.condition_contexts["RAW"][0].context_id == "c1"
    assert t.condition_contexts["RAW"][1].context_id == "c2"

    assert "STATIC_ONLY" in t.condition_contexts
    assert len(t.condition_contexts["STATIC_ONLY"]) == 1
    assert t.condition_contexts["STATIC_ONLY"][0].context_id == "c1"

    assert "JANUS" in t.condition_contexts
    assert len(t.condition_contexts["JANUS"]) == 1
    assert t.condition_contexts["JANUS"][0].context_id == "c2"

    # Stats
    assert stats["total_source_cases"] == 1
    assert stats["successfully_mapped"] == 1
    assert stats["usable_for_v4_execution"] == 0


def test_validate_tasks_for_execution_fails():
    """Ensure missing test_code or task_description raises errors."""
    mock_v3_data = {
        "bm25_runs": {"10": [{"query_id": "q1", "case_id": "c1", "repo": "r"}]},
        "queries": [{"query_id": "q1", "case_id": "c1", "repo": "r"}]
    }

    # We can just manually construct a task
    from experiments.generation.run_generation import GenerationTask
    t = GenerationTask(
        task_id="c1",
        task_description="",
        repository="r",
        target_file="f",
        target_commit="c",
        target_signature="s",
        test_code=""
    )

    with pytest.raises(ValueError, match="missing a required task_description"):
        validate_tasks_for_execution([t])

    t.task_description = "Write a script."
    with pytest.raises(ValueError, match="missing required executable test_code"):
        validate_tasks_for_execution([t])

    t.test_code = "assert True"
    # Should pass now
    validate_tasks_for_execution([t])
