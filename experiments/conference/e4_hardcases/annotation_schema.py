"""
Annotation Schema Validator for E4 Hard Cases.
"""
from typing import Dict, Any, List

VALID_IDENTITY = {"MATCH", "MISMATCH", "INDETERMINATE"}
VALID_COMPATIBILITY = {"COMPATIBLE", "INCOMPATIBLE", "INDETERMINATE"}

def validate_annotation_record(record: Dict[str, Any]) -> List[str]:
    errors = []
    required_keys = [
        "case_id", "reviewer_id", "identity_label", 
        "compatibility_label", "evidence_reference", "rationale", "confidence"
    ]
    
    for key in required_keys:
        if key not in record:
            errors.append(f"Missing required key: {key}")

    if record.get("identity_label") not in VALID_IDENTITY:
        errors.append(f"Invalid identity_label: {record.get('identity_label')}")

    if record.get("compatibility_label") not in VALID_COMPATIBILITY:
        errors.append(f"Invalid compatibility_label: {record.get('compatibility_label')}")

    if not record.get("evidence_reference"):
        errors.append("Evidence reference cannot be empty")

    return errors