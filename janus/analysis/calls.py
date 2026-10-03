"""Historical call-site extraction from Python source."""

from __future__ import annotations

import ast
from dataclasses import dataclass

from janus.analysis.ast_parser import dotted_name, parse_source


@dataclass(frozen=True)
class CallArguments:
    """The argument shape of one call expression."""

    positional_count: int
    keywords: tuple[str, ...]
    has_starred_args: bool = False
    has_keyword_expansion: bool = False


def extract_calls(source: str, function_name: str) -> list[CallArguments]:
    """Extract calls whose direct or dotted callee matches ``function_name``."""
    calls: list[CallArguments] = []
    for node in ast.walk(parse_source(source)):
        if not isinstance(node, ast.Call) or dotted_name(node.func) != function_name:
            continue
        calls.append(
            CallArguments(
                positional_count=len(node.args),
                keywords=tuple(keyword.arg for keyword in node.keywords if keyword.arg is not None),
                has_starred_args=any(isinstance(argument, ast.Starred) for argument in node.args),
                has_keyword_expansion=any(keyword.arg is None for keyword in node.keywords),
            )
        )
    return calls


def extract_call(source: str, function_name: str) -> CallArguments:
    """Extract exactly one historical call for a compatibility assessment."""
    calls = extract_calls(source, function_name)
    if len(calls) != 1:
        raise ValueError(f"Expected exactly one call to {function_name!r}; found {len(calls)}.")
    return calls[0]
