"""AST-backed function signature extraction."""

from __future__ import annotations

import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class Parameter:
    """A function parameter relevant to call compatibility."""

    name: str
    kind: str
    has_default: bool = False


@dataclass(frozen=True)
class FunctionSignature:
    """The callable portion of a Python function definition."""

    name: str
    parameters: tuple[Parameter, ...]
    has_vararg: bool = False
    has_kwarg: bool = False
    implicit_receiver: bool = False

    def render(self) -> str:
        """Return a compact, deterministic representation for evidence."""
        parts = []
        for parameter in self.parameters:
            prefix = "" if parameter.kind == "positional" else f"{parameter.kind}:"
            suffix = "=..." if parameter.has_default else ""
            parts.append(f"{prefix}{parameter.name}{suffix}")
        if self.has_vararg:
            parts.append("*args")
        if self.has_kwarg:
            parts.append("**kwargs")
        return f"{self.name}({', '.join(parts)})"


def signature_from_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef, implicit_receiver: bool = False
) -> FunctionSignature:
    """Extract a compatibility-oriented signature from an AST function node."""
    positional = [*node.args.posonlyargs, *node.args.args]
    defaults_start = len(positional) - len(node.args.defaults)
    parameters = [
        Parameter(
            name=argument.arg,
            kind="positional_only" if index < len(node.args.posonlyargs) else "positional",
            has_default=index >= defaults_start,
        )
        for index, argument in enumerate(positional)
    ]
    parameters.extend(
        Parameter(
            name=argument.arg,
            kind="keyword_only",
            has_default=default is not None,
        )
        for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults)
    )
    return FunctionSignature(
        name=node.name,
        parameters=tuple(parameters),
        has_vararg=node.args.vararg is not None,
        has_kwarg=node.args.kwarg is not None,
        implicit_receiver=implicit_receiver,
    )


def signature_from_source(source: str, function_name: str | None = None) -> FunctionSignature:
    """Parse source and return the first matching top-level function signature."""
    module = ast.parse(source)
    lookup_name = function_name.rsplit(".", 1)[-1] if function_name else None
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            lookup_name is None or node.name == lookup_name
        ):
            return signature_from_function(node)
        if isinstance(node, ast.ClassDef) and node.name == lookup_name:
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name == "__init__":
                    return signature_from_function(member, implicit_receiver=True)
    name = lookup_name or "function"
    raise ValueError(f"Function {name!r} was not found in source.")
