"""Inference-time AST, signature, and lineage features.

This module deliberately rejects labels and JANUS decisions from feature inputs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Any

import torch

FORBIDDEN_FEATURE_KEYS = {
    "compatibility_label", "human_label", "ground_truth_compatible", "pseudo_label",
    "janus_prediction", "janus_pseudo_label", "static_only_outcome",
    "janus_lineage_outcome", "runtime_label", "label", "target",
}
EVENT_TYPES = ("MOVE", "WRAPPER", "ALIAS", "RE_EXPORT", "OTHER")
FEATURE_NAMES = (
    "historical_parameter_count", "target_parameter_count", "target_required_count",
    "call_positional_count", "call_keyword_count", "target_has_varargs",
    "target_has_varkw", "missing_required_lower_bound", "unknown_keyword_count",
    "api_changed", "lineage_evidence", "event_MOVE", "event_WRAPPER", "event_ALIAS",
    "event_RE_EXPORT", "event_OTHER",
)


def _reject_forbidden(record: dict[str, Any]) -> None:
    present = FORBIDDEN_FEATURE_KEYS & set(record)
    if present:
        raise ValueError(f"Feature input contains forbidden label/prediction fields: {sorted(present)}")


def _function(source: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node
    raise ValueError("definition must contain a function")


def _call(source: str) -> ast.Call:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            return node
    raise ValueError("historical_usage must contain a call")


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[list[ast.arg], list[ast.expr | None], bool, bool]:
    args = function.args
    positional = [*args.posonlyargs, *args.args]
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    return positional, defaults, args.vararg is not None, args.kwarg is not None


def extract_features(record: dict[str, Any]) -> list[float]:
    """Return only information available when classifying a historical call."""
    _reject_forbidden(record)
    required = ("historical_definition", "target_definition", "historical_usage")
    if any(not isinstance(record.get(key), str) for key in required):
        raise ValueError(f"record must contain string fields: {required}")
    historical = _function(record["historical_definition"])
    target = _function(record["target_definition"])
    call = _call(record["historical_usage"])
    old_params, _, _, _ = _parameters(historical)
    target_params, target_defaults, has_varargs, has_varkw = _parameters(target)
    required_names = {arg.arg for arg, default in zip(target_params, target_defaults) if default is None}
    provided_positional = len(call.args)
    provided_keywords = {keyword.arg for keyword in call.keywords if keyword.arg is not None}
    provided_names = {arg.arg for arg in target_params[:provided_positional]} | provided_keywords
    target_names = {arg.arg for arg in target_params}
    unknown_keywords = provided_keywords - target_names
    event = str(record.get("structural_event_type", "OTHER")).upper()
    if event not in EVENT_TYPES:
        event = "OTHER"
    values = [
        len(old_params), len(target_params), len(required_names), provided_positional,
        len(provided_keywords), float(has_varargs), float(has_varkw),
        len(required_names - provided_names), len(unknown_keywords),
        float(record.get("api_changed", False)), float(record.get("lineage_evidence", False)),
    ]
    values.extend(float(event == candidate) for candidate in EVENT_TYPES)
    return [float(value) for value in values]


@dataclass
class FeaturePreprocessor:
    """Standardization fit exclusively on the supplied training feature matrix."""

    mean: torch.Tensor | None = None
    scale: torch.Tensor | None = None

    def fit(self, rows: list[dict[str, Any]]) -> "FeaturePreprocessor":
        if not rows:
            raise ValueError("cannot fit preprocessing on an empty training set")
        matrix = torch.tensor([extract_features(row) for row in rows], dtype=torch.float32)
        self.mean = matrix.mean(dim=0)
        raw_scale = matrix.std(dim=0, unbiased=False)
        # A training-constant feature must not magnify a held-out value at inference.
        self.scale = torch.where(raw_scale == 0, torch.ones_like(raw_scale), raw_scale)
        return self

    def transform(self, rows: list[dict[str, Any]]) -> torch.Tensor:
        if self.mean is None or self.scale is None:
            raise ValueError("preprocessing must be fit on training data before transform")
        matrix = torch.tensor([extract_features(row) for row in rows], dtype=torch.float32)
        return (matrix - self.mean) / self.scale

    def state_dict(self) -> dict[str, list[float]]:
        if self.mean is None or self.scale is None:
            raise ValueError("cannot serialize an unfitted preprocessor")
        return {"mean": self.mean.tolist(), "scale": self.scale.tolist()}

    @classmethod
    def from_state_dict(cls, state: dict[str, list[float]]) -> "FeaturePreprocessor":
        return cls(torch.tensor(state["mean"]), torch.tensor(state["scale"]))
