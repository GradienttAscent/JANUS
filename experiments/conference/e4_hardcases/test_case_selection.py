import json
from pathlib import Path
from experiments.conference.e4_hardcases.annotation_schema import validate_annotation_record

def test_packets_are_blinded():
    packet_dir = Path("experiments/conference/e4_hardcases/annotation_packets")
    if not packet_dir.exists():
        return

    forbidden_keys = {"decision", "verdict", "janus_prediction", "predicted_compatibility"}
    
    for p_file in packet_dir.glob("*.json"):
        with open(p_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        leaked = forbidden_keys.intersection(set(data.keys()))
        assert not leaked, f"Prediction leakage detected in packet {p_file.name}: {leaked}"

def test_annotation_record_schema():
    valid_record = {
        "case_id": "c1",
        "reviewer_id": "Nandana",
        "identity_label": "MATCH",
        "compatibility_label": "COMPATIBLE",
        "evidence_reference": "commit_abc123",
        "rationale": "Forwarding wrapper retained",
        "confidence": 1.0
    }
    errors = validate_annotation_record(valid_record)
    assert not errors, f"Unexpected validation errors: {errors}"