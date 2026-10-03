"""Function signature evolution event detection."""

from enum import Enum

from janus.evolution.signatures import FunctionSignature


class EvolutionEvent(str, Enum):
    """Supported V1 API signature changes."""

    PARAMETER_ADDED = "PARAMETER_ADDED"
    PARAMETER_REMOVED = "PARAMETER_REMOVED"
    PARAMETER_RENAMED = "PARAMETER_RENAMED"
    SIGNATURE_CHANGED = "SIGNATURE_CHANGED"


def detect_signature_events(
    historical: FunctionSignature, target: FunctionSignature
) -> list[EvolutionEvent]:
    """Describe parameter-level differences between two function signatures."""
    events: list[EvolutionEvent] = []
    historical_parameters = historical.parameters
    target_parameters = target.parameters
    shared_count = min(len(historical_parameters), len(target_parameters))

    for index in range(shared_count):
        old_parameter = historical_parameters[index]
        new_parameter = target_parameters[index]
        if old_parameter.name != new_parameter.name:
            events.append(EvolutionEvent.PARAMETER_RENAMED)

    if len(target_parameters) > len(historical_parameters):
        events.append(EvolutionEvent.PARAMETER_ADDED)
    if len(target_parameters) < len(historical_parameters):
        events.append(EvolutionEvent.PARAMETER_REMOVED)
    if (
        historical.parameters != target.parameters
        or historical.has_vararg != target.has_vararg
        or historical.has_kwarg != target.has_kwarg
    ):
        events.append(EvolutionEvent.SIGNATURE_CHANGED)
    return events
