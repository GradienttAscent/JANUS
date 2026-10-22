"""
Annotation Schema Validator for E4 Hard Cases.
"""
import re
from typing import Any, Dict, Iterable, List

VALID_IDENTITY = {"MATCH", "MISMATCH", "INDETERMINATE"}
VALID_COMPATIBILITY = {"COMPATIBLE", "INCOMPATIBLE", "INDETERMINATE"}

SHA = re.compile(r"^[0-9a-f]{7,64}$")


def validate_annotation_record(record: Dict[str, Any], allowed_case_ids: set[str] | None = None) -> List[str]:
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
    elif not ("#" in str(record["evidence_reference"]) or ":" in str(record["evidence_reference"])):
        errors.append("Evidence reference must include a SHA/path reference")
    if allowed_case_ids is not None and record.get("case_id") not in allowed_case_ids:
        errors.append("case_id is not in the frozen selection")
    confidence = record.get("confidence")
    try:
        parsed_confidence = float(confidence)
    except (TypeError, ValueError):
        parsed_confidence = -1.0
    if isinstance(confidence, bool) or not 0.0 <= parsed_confidence <= 1.0:
        errors.append("confidence must be a number in [0, 1]")

    return errors


def validate_selection(cases: Iterable[Dict[str, Any]]) -> List[str]:
    errors: List[str] = []
    seen: set[str] = set()
    for index, case in enumerate(cases):
        case_id = case.get("case_id")
        if not case_id or case_id in seen:
            errors.append(f"case {index} has a missing or duplicate case_id")
        seen.add(case_id)
        for sha_key in ("historical_sha", "target_sha"):
            if not SHA.fullmatch(str(case.get(sha_key, ""))):
                errors.append(f"case {case_id} has invalid {sha_key}")
        for path_key in ("old_path", "target_path"):
            if not case.get(path_key):
                errors.append(f"case {case_id} is missing {path_key}")
        evidence = case.get("git_evidence") or {}
        if not evidence.get("evidence_source") or not evidence.get("provenance"):
            errors.append(f"case {case_id} is missing Git evidence")
    return errors
