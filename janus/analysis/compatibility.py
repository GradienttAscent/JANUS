"""Static validation of a historical call against a target signature."""

from __future__ import annotations

from dataclasses import dataclass, field

from janus.analysis.calls import CallArguments
from janus.evolution.signatures import FunctionSignature, Parameter


@dataclass(frozen=True)
class CallCompatibility:
    """Static compatibility verdict for one call."""

    compatible: bool
    reasons: list[str] = field(default_factory=list)


def validate_call(call: CallArguments, target: FunctionSignature) -> CallCompatibility:
    """Validate a concrete call shape using Python's parameter binding rules."""
    reasons: list[str] = []
    if call.has_starred_args or call.has_keyword_expansion:
        return CallCompatibility(False, ["Variadic call expansions are unsupported in V1."])

    parameters = target.parameters[1:] if target.implicit_receiver else target.parameters
    positional_parameters = [
        parameter for parameter in parameters if parameter.kind != "keyword_only"
    ]
    positional_only = [
        parameter for parameter in positional_parameters if parameter.kind == "positional_only"
    ]
    named_parameters = {
        parameter.name: parameter
        for parameter in parameters
        if parameter.kind != "positional_only"
    }

    if call.positional_count > len(positional_parameters) and not target.has_vararg:
        reasons.append("Too many positional arguments for target signature.")

    bound_by_position = positional_parameters[: call.positional_count]
    bound_names = {parameter.name for parameter in bound_by_position}
    for keyword in call.keywords:
        if keyword in bound_names:
            reasons.append(f"Parameter {keyword!r} is passed by both position and keyword.")
        elif keyword in {parameter.name for parameter in positional_only}:
            reasons.append(f"Positional-only parameter {keyword!r} is passed by keyword.")
        elif keyword not in named_parameters and not target.has_kwarg:
            reasons.append(f"Keyword {keyword!r} is not accepted by target signature.")
        else:
            bound_names.add(keyword)

    for parameter in parameters:
        if parameter.has_default or parameter.name in bound_names:
            continue
        reasons.append(f"Missing required argument {parameter.name!r}.")

    return CallCompatibility(not reasons, reasons)
