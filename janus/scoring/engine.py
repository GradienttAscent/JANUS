"""V1 compatibility scoring that joins evolution and static call analysis."""

from __future__ import annotations

from janus.analysis.calls import extract_call
from janus.analysis.compatibility import validate_call
from janus.evolution.events import detect_signature_events
from janus.evolution.signatures import signature_from_source
from janus.models import CompatibilityResult, Decision


def assess_compatibility(
    historical_source: str,
    target_source: str,
    historical_usage: str,
    function_name: str,
) -> CompatibilityResult:
    """Assess whether one historical call remains valid against the target API."""
    historical = signature_from_source(historical_source, function_name)
    target = signature_from_source(target_source, function_name)
    call = extract_call(historical_usage, function_name)
    verdict = validate_call(call, target)
    events = detect_signature_events(historical, target)
    return CompatibilityResult(
        compatible=verdict.compatible,
        decision=Decision.KEEP if verdict.compatible else Decision.DROP,
        reasons=verdict.reasons or ["Historical call is valid against target signature."],
        evolution_events=[event.value for event in events],
        evidence={
            "historical_signature": historical.render(),
            "target_signature": target.render(),
            "call": {
                "positional_count": call.positional_count,
                "keywords": list(call.keywords),
            },
        },
    )
