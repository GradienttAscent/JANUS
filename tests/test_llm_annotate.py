from __future__ import annotations

import json
from pathlib import Path

from experiments.mining.llm_annotate import adjudication_queue, annotate, human_check_subset, summarize


def _source(path: Path) -> None:
    path.write_text(json.dumps({"items": [{"case_id": "c1", "event_id": "e1", "repository": "r", "evolution_type": "parameter_added", "historical_definition": "def f(x): ...", "target_definition": "def f(x, y=...): ...", "historical_usage": "f(1)", "source_path": "a.py", "source_line": 1, "target_path": "a.py", "historical_commit": "a", "target_commit": "b", "provenance": "r@a..b"}]}), encoding="utf-8")


def test_llm_annotation_is_blinded_resumable_and_reports_disagreement(tmp_path: Path):
    source, a, b = tmp_path / "cases.json", tmp_path / "A.json", tmp_path / "B.json"
    _source(source)
    def compatible(*_): return '{"label":"compatible","confidence":"high","reason":"default","evidence":"signature"}'
    def incompatible(*_): return '{"label":"incompatible","confidence":"medium","reason":"test","evidence":"test"}'
    annotate(source, a, "A", "model-v1", "https://example.invalid", "key", compatible)
    annotate(source, b, "B", "model-v1", "https://example.invalid", "key", incompatible)
    report = summarize(a, b)
    assert report["N"] == 1 and report["disagreements"][0]["case_id"] == "c1"
    queue = adjudication_queue(report)
    assert queue["items"][0]["model_adjudicated_label"] == ""
    subset = human_check_subset(source, a, b, report, size=1)
    assert subset["items"][0]["human_label"] == ""
    assert "human_label" not in a.read_text(encoding="utf-8")
