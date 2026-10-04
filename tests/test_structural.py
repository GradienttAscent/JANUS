import json
from pathlib import Path
import pytest
from janus.structural.lineage import StructuralLineageDetector

BENCHMARK_PATH = Path("benchmark/controlled/structural_cases.json")

def test_structural_benchmark_schema():
    """Verify structural benchmark file exists and conforms to standard field requirements."""
    assert BENCHMARK_PATH.exists(), f"Benchmark file not found at {BENCHMARK_PATH}"
    
    with open(BENCHMARK_PATH, "r", encoding="utf-8") as f:
        cases = json.load(f)
        
    assert isinstance(cases, list)
    assert len(cases) == 5, "Benchmark should contain 5 structural cases."
    
    required_fields = {
        "id", "repository", "category", "evolution_type", 
        "historical_snippet", "ground_truth_compatible", "lineage_evidence"
    }
    
    for case in cases:
        missing = required_fields - set(case.keys())
        assert not missing, f"Case {case.get('id')} is missing required fields: {missing}"
        assert isinstance(case["ground_truth_compatible"], bool)

def test_structural_detector_predictions():
    """Verify StructuralLineageDetector decisions match execution-backed ground truth."""
    assert BENCHMARK_PATH.exists(), f"Benchmark file not found at {BENCHMARK_PATH}"
    
    with open(BENCHMARK_PATH, "r", encoding="utf-8") as f:
        cases = json.load(f)

    detector = StructuralLineageDetector()

    for case in cases:
        result = detector.analyze_structural_compatibility(case)
        expected_keep = case["ground_truth_compatible"]
        actual_keep = (result["decision"] == "KEEP")
        
        assert actual_keep == expected_keep, (
            f"Case {case['id']} ({case['category']}) failed! "
            f"Expected ground truth KEEP={expected_keep}, but got decision={result['decision']}."
        )