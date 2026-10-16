"""Case and prediction schema normalization for E3 baselines.

Contract Requirements:
• schema.py — Normalize source case fields and baseline prediction fields; fail loudly on missing case IDs.
• Every prediction record: case_id, method, mapped_target_path, mapped_target_symbol,
  identity_status, compatibility_status, evidence, error_code.
"""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.conference.common.schema import (
    PREDICTION_COLUMNS,
    PredictionRecord,
    VALID_COMPATIBILITY_STATUSES,
    VALID_IDENTITY_STATUSES,
    read_predictions_csv,
    write_predictions_csv,
)

CORE_REQUIRED_FIELDS = (
    "repository",
    "historical_sha",
    "target_sha",
    "old_path",
    "old_symbol",
)


@dataclass(frozen=True)
class NormalizedCase:
    """A fully normalized structural evolution case guaranteed to have an unambiguous case_id."""

    case_id: str
    repository: str
    historical_sha: str
    target_sha: str
    old_path: str
    old_symbol: str
    target_path: str
    target_symbol: str
    structural_event_type: str
    historical_usage: dict[str, Any]
    git_evidence: dict[str, Any] = field(default_factory=dict)
    static_only_outcome: str = "abstain"
    janus_lineage_outcome: str = "abstain"
    reference_evidence: str = ""

    def validate(self) -> None:
        if not self.case_id or not isinstance(self.case_id, str):
            raise ValueError(f"Normalized case must have a non-empty string case_id; got {self.case_id!r}")
        for field_name in CORE_REQUIRED_FIELDS:
            val = getattr(self, field_name)
            if not val or not isinstance(val, str):
                raise ValueError(
                    f"Normalized case {self.case_id} missing core required field {field_name!r}; got {val!r}"
                )


def compute_case_id(case: dict[str, Any], usage: dict[str, Any] | None = None) -> str:
    """Compute the canonical deterministic case_id for a structural evolution case.

    Format: rv-{sha256(identity)[:16]}, matching runtime_validate_lineage.py.
    """
    for field_name in CORE_REQUIRED_FIELDS:
        if not case.get(field_name):
            raise ValueError(
                f"Cannot compute case_id: missing required field {field_name!r} in case: {case}"
            )

    usage = usage or (case.get("historical_usages") or [{}])[0]
    identity = "|".join((
        str(case["repository"]),
        str(case["historical_sha"]),
        str(case["target_sha"]),
        str(case["old_path"]),
        str(case["old_symbol"]),
        str(case.get("target_path", "")),
        str(case.get("target_symbol", "")),
        str(case.get("structural_event_type", "")),
        str(usage.get("path", "")),
        str(usage.get("line", "")),
    ))
    return f"rv-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:16]}"


def normalize_case(raw_case: dict[str, Any], require_existing_id: bool = False) -> NormalizedCase:
    """Normalize a raw dictionary case into a NormalizedCase.

    If require_existing_id is True, raises ValueError if raw_case does not have a 'case_id'.
    Otherwise, derives the canonical deterministic case_id from core identity fields.
    Fails loudly if any core required fields are missing.
    """
    if not isinstance(raw_case, dict):
        raise TypeError(f"Expected case dictionary; got {type(raw_case).__name__}")

    # Validate core fields
    for field_name in CORE_REQUIRED_FIELDS:
        if field_name not in raw_case or not raw_case[field_name]:
            raise ValueError(
                f"Source case missing required field {field_name!r}: {raw_case}"
            )

    usage = (raw_case.get("historical_usages") or [{}])[0]

    if require_existing_id and "case_id" not in raw_case:
        raise ValueError(
            f"Case missing required 'case_id' under require_existing_id=True: {raw_case.get('old_path')}#{raw_case.get('old_symbol')}"
        )

    cid = raw_case.get("case_id") or compute_case_id(raw_case, usage)
    if not cid or not isinstance(cid, str):
        raise ValueError(f"Computed or provided case_id is empty/invalid: {cid!r}")

    normalized = NormalizedCase(
        case_id=cid,
        repository=str(raw_case["repository"]),
        historical_sha=str(raw_case["historical_sha"]),
        target_sha=str(raw_case["target_sha"]),
        old_path=str(raw_case["old_path"]),
        old_symbol=str(raw_case["old_symbol"]),
        target_path=str(raw_case.get("target_path", "")),
        target_symbol=str(raw_case.get("target_symbol", "")),
        structural_event_type=str(raw_case.get("structural_event_type", "")),
        historical_usage=usage,
        git_evidence=raw_case.get("git_evidence", {}),
        static_only_outcome=str(raw_case.get("static_only_outcome", "abstain")),
        janus_lineage_outcome=str(raw_case.get("janus_lineage_outcome", "abstain")),
        reference_evidence=str(raw_case.get("reference_evidence", "")),
    )
    normalized.validate()
    return normalized


def normalize_cases_list(
    raw_cases: list[dict[str, Any]], require_existing_id: bool = False
) -> list[NormalizedCase]:
    """Normalize a list of cases, ensuring non-empty and unique case IDs."""
    normalized: list[NormalizedCase] = []
    seen_ids: set[str] = set()

    for idx, c in enumerate(raw_cases):
        norm = normalize_case(c, require_existing_id=require_existing_id)
        if norm.case_id in seen_ids:
            raise ValueError(f"Duplicate case_id {norm.case_id!r} encountered at index {idx}")
        seen_ids.add(norm.case_id)
        normalized.append(norm)

    return normalized
