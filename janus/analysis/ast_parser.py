"""Small AST helpers shared by V1 source analyses."""

from __future__ import annotations

import ast


def parse_source(source: str) -> ast.Module:
    """Parse Python source into an AST module."""
    return ast.parse(source)


def dotted_name(node: ast.AST) -> str | None:
    """Return a dotted name for a simple name or attribute expression."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else None
    return None
