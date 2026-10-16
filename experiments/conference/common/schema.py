"""Frozen shared schema for conference evidence sprint (14-18 October 2026).

Shared Directory Contract:
experiments/conference/
  e1_correctness/ # Gowri
  e2_provenance/  # Shivha
  e3_baselines/   # Jyothika
  e4_hardcases/   # Nandana
  e5_ablations/   # Sree
  common/         # frozen schema only

Every prediction record: case_id, method, mapped_target_path, mapped_target_symbol,
identity_status, compatibility_status, evidence, error_code.
Preserve unresolved/unsupported cases; never silently drop them.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


VALID_METHODS = {"B0", "B1", "B2", "B3", "JANUS_LINEAGE", "STATIC_DIRECT"}
VALID_IDENTITY_STATUSES = {"mapped", "ambiguous", "unresolved", "error"}
VALID_COMPATIBILITY_STATUSES = {"compatible", "incompatible", "unsupported", "abstain"}

PREDICTION_COLUMNS = [
    "case_id",
    "method",
    "mapped_target_path",
    "mapped_target_symbol",
    "identity_status",
    "compatibility_status",
    "evidence",
    "error_code",
]


@dataclass(frozen=True)
class PredictionRecord:
    """Standardized prediction record meeting the conference sprint contract."""

    case_id: str
    method: str
    mapped_target_path: str
    mapped_target_symbol: str
    identity_status: str
    compatibility_status: str
    evidence: str
    error_code: str = ""

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.case_id:
            errors.append("Missing required case_id")
        if self.identity_status not in VALID_IDENTITY_STATUSES:
            errors.append(
                f"Invalid identity_status {self.identity_status!r}; expected one of {sorted(VALID_IDENTITY_STATUSES)}"
            )
        if self.compatibility_status not in VALID_COMPATIBILITY_STATUSES:
            errors.append(
                f"Invalid compatibility_status {self.compatibility_status!r}; expected one of {sorted(VALID_COMPATIBILITY_STATUSES)}"
            )
        return errors

    def to_dict(self) -> dict[str, str]:
        return {
            "case_id": self.case_id,
            "method": self.method,
            "mapped_target_path": self.mapped_target_path,
            "mapped_target_symbol": self.mapped_target_symbol,
            "identity_status": self.identity_status,
            "compatibility_status": self.compatibility_status,
            "evidence": self.evidence if isinstance(self.evidence, str) else json.dumps(self.evidence),
            "error_code": self.error_code,
        }


def write_predictions_csv(records: Iterable[PredictionRecord], path: Path) -> int:
    """Write prediction records to CSV conforming strictly to the sprint contract."""
    count = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=PREDICTION_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for record in records:
            errs = record.validate()
            if errs:
                raise ValueError(f"Invalid record {record.case_id} ({record.method}): {'; '.join(errs)}")
            writer.writerow(record.to_dict())
            count += 1
    return count


def read_predictions_csv(path: Path) -> list[PredictionRecord]:
    """Read prediction records from CSV."""
    records: list[PredictionRecord] = []
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            records.append(
                PredictionRecord(
                    case_id=row["case_id"],
                    method=row["method"],
                    mapped_target_path=row["mapped_target_path"],
                    mapped_target_symbol=row["mapped_target_symbol"],
                    identity_status=row["identity_status"],
                    compatibility_status=row["compatibility_status"],
                    evidence=row["evidence"],
                    error_code=row.get("error_code", ""),
                )
            )
    return records
