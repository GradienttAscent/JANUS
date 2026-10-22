import json
from pathlib import Path

from experiments.conference.e5_ablations.export_janus_predictions import export


def test_frozen_janus_export_matches_reported_coverage():
    root = Path(__file__).resolve().parents[3]
    cases = json.loads((root / "benchmark" / "structural" / "real_cases.json").read_text(encoding="utf-8"))["cases"]
    rows = export(cases)
    assert len(rows) == 1325
    assert len({row["source_case_id"] for row in rows}) == 1325
    assert sum(row["compatibility_status"] in {"compatible", "incompatible"} for row in rows) == 1260
