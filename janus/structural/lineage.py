"""Deterministic structural compatibility analysis for Python call sites."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from janus.analysis.calls import extract_call
from janus.analysis.compatibility import validate_call
from janus.evolution.events import detect_signature_events
from janus.evolution.signatures import FunctionSignature, signature_from_source
from janus.models import CompatibilityResult, Decision


class StructuralStatus(str, Enum):
    """Whether structural analysis produced a safe compatibility decision."""

    COMPATIBLE = "compatible"
    INCOMPATIBLE = "incompatible"
    UNSUPPORTED = "unsupported"
    ANALYSIS_ERROR = "analysis_error"


@dataclass(frozen=True)
class StructuralAnalysis:
    """A statusful adapter around the canonical JANUS compatibility result."""

    status: StructuralStatus
    compatibility_result: CompatibilityResult | None
    reasons: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)


def _function_node(source: str, function_name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    module = ast.parse(source)
    name = function_name.rsplit(".", 1)[-1]
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
        if isinstance(node, ast.ClassDef) and node.name == name:
            constructor = next(
                (
                    member
                    for member in node.body
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name == "__init__"
                ),
                None,
            )
            if constructor is not None:
                return constructor
    raise ValueError(f"Function {name!r} was not found in source.")


def _annotation(annotation: ast.expr | None) -> str | None:
    rendered = _annotation_text(annotation)
    if rendered is None:
        return None
    return rendered if rendered in {"int", "str", "float", "bool", "bytes", "None"} else None


def _annotation_text(annotation: ast.expr | None) -> str | None:
    if annotation is None:
        return None
    return ast.unparse(annotation)


def _parameter_annotations(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, str | None]:
    arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
    return {argument.arg: _annotation_text(argument.annotation) for argument in arguments}


def _ensure_unique_parameters(node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
    names = [argument.arg for argument in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]]
    if len(names) != len(set(names)):
        raise ValueError("Function definition contains duplicate parameter names.")


def _literal_type(value: ast.expr) -> str | None:
    if isinstance(value, ast.Constant):
        if value.value is None:
            return "None"
        if isinstance(value.value, bool):
            return "bool"
        if isinstance(value.value, int):
            return "int"
        if isinstance(value.value, float):
            return "float"
        if isinstance(value.value, str):
            return "str"
        if isinstance(value.value, bytes):
            return "bytes"
    return None


def _call_values(source: str, function_name: str) -> tuple[list[str | None], dict[str, str | None]]:
    module = ast.parse(source)
    name = function_name
    calls = [
        node for node in ast.walk(module)
        if isinstance(node, ast.Call)
        and ast.unparse(node.func) == name
    ]
    if len(calls) != 1:
        raise ValueError(f"Expected exactly one call to {function_name!r}; found {len(calls)}.")
    call = calls[0]
    return ([_literal_type(value) for value in call.args], {
        keyword.arg: _literal_type(keyword.value)
        for keyword in call.keywords if keyword.arg is not None
    })


def _structural_events(historical: FunctionSignature, target: FunctionSignature) -> list[str]:
    # Signature shape alone cannot distinguish a rename from a removal and
    # unrelated addition, so do not claim parameter identity without lineage.
    return [
        event.value
        for event in detect_signature_events(historical, target)
        if event.value != "PARAMETER_RENAMED"
    ]


class StructuralLineageDetector:
    """Compare source-defined APIs without accepting benchmark labels or identifiers.

    Calls are always validated against the target signature. Parameter identity
    is not inferred from matching indexes, so rename events are not emitted from
    signatures alone. Variadic call expansions, unknown values, and unsupported
    annotations are unresolved. Changed simple annotations are checked only for
    literal call values, and a changed return annotation requires an explicit
    consumer expectation.
    """

    def analyze(
        self,
        historical_source: str,
        target_source: str,
        historical_usage: str,
        function_name: str,
        *,
        expected_return_type: str | None = None,
    ) -> StructuralAnalysis:
        try:
            historical = signature_from_source(historical_source, function_name)
            target = signature_from_source(target_source, function_name)
            call = extract_call(historical_usage, function_name)
            historical_node = _function_node(historical_source, function_name)
            target_node = _function_node(target_source, function_name)
            _ensure_unique_parameters(historical_node)
            _ensure_unique_parameters(target_node)
            positional_types, keyword_types = _call_values(historical_usage, function_name)
        except (SyntaxError, ValueError, TypeError) as exc:
            return StructuralAnalysis(StructuralStatus.ANALYSIS_ERROR, None, [str(exc)])

        verdict = validate_call(call, target)
        events = _structural_events(historical, target)
        evidence = {
            "historical_signature": historical.render(),
            "target_signature": target.render(),
            "call": {"positional_count": call.positional_count, "keywords": list(call.keywords)},
            "rename_evidence": "Parameter identity is not inferred from signature shape alone.",
        }
        if call.has_starred_args or call.has_keyword_expansion:
            expansion = "*args" if call.has_starred_args else "**kwargs"
            return StructuralAnalysis(
                StructuralStatus.UNSUPPORTED,
                None,
                [f"Variadic {expansion} binding cannot be statically proven."],
                evidence,
            )

        if not verdict.compatible:
            return self._decision(False, verdict.reasons, events, evidence)

        type_compatible, type_reason = self._check_changed_parameter_types(
            historical, target, historical_node, target_node, positional_types, keyword_types
        )
        if type_compatible is None:
            return StructuralAnalysis(StructuralStatus.UNSUPPORTED, None, [type_reason], evidence)
        if type_compatible is False:
            return self._decision(False, [type_reason], events + ["PARAMETER_TYPE_CHANGED"], evidence)

        new_return = _annotation(target_node.returns)
        old_return_ast = ast.dump(historical_node.returns) if historical_node.returns else None
        new_return_ast = ast.dump(target_node.returns) if target_node.returns else None
        if old_return_ast != new_return_ast:
            if expected_return_type is None:
                return StructuralAnalysis(
                    StructuralStatus.UNSUPPORTED, None,
                    ["Return annotation changed but the consumer expectation is unknown."], evidence,
                )
            if new_return is None or expected_return_type not in {"int", "str", "float", "bool", "bytes", "None"}:
                return StructuralAnalysis(
                    StructuralStatus.UNSUPPORTED, None,
                    ["Return annotation is not in the supported simple-type subset."], evidence,
                )
            if expected_return_type != new_return:
                return self._decision(
                    False,
                    [f"Target return type {new_return!r} does not meet expected {expected_return_type!r}."],
                    events + ["RETURN_TYPE_CHANGED"], evidence,
                )
            events.append("RETURN_TYPE_CHANGED")

        return self._decision(True, ["Historical call is valid against the target API."], events, evidence)

    def _check_changed_parameter_types(
        self,
        historical: FunctionSignature,
        target: FunctionSignature,
        historical_node: ast.FunctionDef | ast.AsyncFunctionDef,
        target_node: ast.FunctionDef | ast.AsyncFunctionDef,
        positional_types: list[str | None],
        keyword_types: dict[str, str | None],
    ) -> tuple[bool | None, str]:
        old_annotations = _parameter_annotations(historical_node)
        new_annotations = _parameter_annotations(target_node)
        target_parameters = target.parameters[1:] if target.implicit_receiver else target.parameters
        for index, parameter in enumerate(target_parameters):
            old_parameter = historical.parameters[index + (1 if historical.implicit_receiver else 0)] if index < len(historical.parameters) - (1 if historical.implicit_receiver else 0) else None
            if old_parameter is None or old_annotations.get(old_parameter.name) == new_annotations.get(parameter.name):
                continue
            expected = new_annotations.get(parameter.name)
            if expected not in {"int", "str", "float", "bool", "bytes", "None"}:
                return None, f"Changed type for parameter {parameter.name!r} is outside the supported simple-type subset."
            actual = positional_types[index] if index < len(positional_types) else keyword_types.get(parameter.name)
            if actual is None:
                return None, f"Changed type for parameter {parameter.name!r} cannot be verified from a non-literal or omitted argument."
            if actual != expected:
                return False, f"Literal type {actual!r} is incompatible with target parameter {parameter.name!r} annotated {expected!r}."
        return True, ""

    @staticmethod
    def _decision(
        compatible: bool,
        reasons: list[str],
        events: list[str],
        evidence: dict[str, Any],
    ) -> StructuralAnalysis:
        return StructuralAnalysis(
            StructuralStatus.COMPATIBLE if compatible else StructuralStatus.INCOMPATIBLE,
            CompatibilityResult(
                compatible=compatible,
                decision=Decision.KEEP if compatible else Decision.DROP,
                reasons=reasons,
                evolution_events=events,
                evidence=evidence,
            ),
            reasons,
            evidence,
        )
