"""Calculation and time tools for practical engineering conversations."""

from __future__ import annotations

import ast
import operator
import random
from datetime import datetime
from typing import Callable

from langchain_core.tools import tool


_BINARY: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


def _calculate(node: ast.expr) -> float:
    """Evaluate only numeric constants and the listed arithmetic operators."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        return _BINARY[type(node.op)](_calculate(node.left), _calculate(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        number = _calculate(node.operand)
        return number if isinstance(node.op, ast.UAdd) else -number
    raise ValueError("Only basic arithmetic is supported.")


@tool
def calculator(expression: str) -> str:
    """Safely calculate a basic arithmetic expression such as 12 * (3 + 2)."""
    if len(expression) > 200:
        raise ValueError("Expression is too long.")
    result = _calculate(ast.parse(expression, mode="eval").body)
    if not abs(result) < float("inf"):
        raise ValueError("The result must be finite.")
    return str(int(result)) if result.is_integer() else str(result)


@tool
def get_time() -> str:
    """Return the current local date and time with its time zone."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@tool
def roll_dice(sides: int) -> str:
    """Roll one dice with the requested number of sides and return the result."""
    if sides < 2:
        raise ValueError("A dice must have at least two sides.")
    return str(random.randint(1, sides))
