"""Shared dependency-free data models for JANUS experiments."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Decision(str, Enum):
    """Compatibility action for a retrieved code chunk."""

    KEEP = "keep"
    DOWNRANK = "downrank"
    DROP = "drop"


@dataclass
class CompatibilityResult:
    """Compatibility assessment and its supporting evidence."""

    compatible: bool
    decision: Decision
    reasons: list[str] = field(default_factory=list)
    evolution_events: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None


@dataclass
class RetrievalResult:
    """A retrieved historical chunk with its compatibility assessment."""

    case_id: str
    rank: int
    relevance_score: float
    chunk: str
    source_commit: str
    compatibility_result: CompatibilityResult | None = None


@dataclass
class GenerationResult:
    """An evaluated generation result for a benchmark case."""

    case_id: str
    condition: str
    model: str
    output: str
    test_result: Any | None = None
    correctness: bool | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
