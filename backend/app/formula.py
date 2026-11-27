# -*- coding: utf-8 -*-
"""Whitelist parser/evaluator for KPI formulas (PRD §5.1, §6.4).

Allowed grammar: numbers, `num`, `den`, `+ - * /`, unary `+/-`, parentheses.
No function calls, no attribute access, no Python `eval()`.
"""
from __future__ import annotations

import ast
import math

MAX_LENGTH = 200
MAX_DEPTH = 25
ALLOWED_NAMES = {"num", "den"}


class FormulaError(ValueError):
    """Raised when a formula is empty, too long, or uses a disallowed construct."""


def parse(expr: str) -> ast.Expression:
    if not isinstance(expr, str) or not expr.strip():
        raise FormulaError("สูตรว่าง")
    if len(expr) > MAX_LENGTH:
        raise FormulaError(f"สูตรยาวเกิน {MAX_LENGTH} ตัวอักษร")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"สูตรไวยากรณ์ผิด: {exc.msg}") from exc
    _check(tree.body, 0)
    return tree


def _check(node: ast.AST, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise FormulaError("สูตรซ้อนลึกเกินกำหนด")
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise FormulaError("อนุญาตเฉพาะตัวเลขในสูตร")
        return
    if isinstance(node, ast.Name):
        if node.id not in ALLOWED_NAMES:
            raise FormulaError(f"ชื่อตัวแปร '{node.id}' ไม่อยู่ในรายการที่อนุญาต (num, den)")
        return
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            raise FormulaError("อนุญาตเฉพาะตัวดำเนินการ + - * /")
        _check(node.left, depth + 1)
        _check(node.right, depth + 1)
        return
    if isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, (ast.UAdd, ast.USub)):
            raise FormulaError("อนุญาตเฉพาะเครื่องหมาย +/- หน้าเลข")
        _check(node.operand, depth + 1)
        return
    raise FormulaError(f"ไม่อนุญาตให้ใช้ {type(node).__name__} ในสูตร")


def evaluate(tree: ast.Expression, num: float | int | None, den: float | int | None) -> float | None:
    """Evaluate a parsed formula. Returns None when a needed value is missing
    (no denominator supplied) or when the result is not a finite number."""
    value = _eval(tree.body, {"num": num, "den": den})
    if value is None or not math.isfinite(value):
        return None
    return value


def _eval(node: ast.AST, values: dict[str, float | int | None]) -> float | None:
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        v = values.get(node.id)
        return None if v is None else float(v)
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, values)
        if v is None:
            return None
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp):
        left = _eval(node.left, values)
        right = _eval(node.right, values)
        if left is None or right is None:
            return None
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            return left / right
        except ZeroDivisionError:
            return None
    raise FormulaError(f"ไม่อนุญาตให้ใช้ {type(node).__name__} ในสูตร")


def parse_safe(expr: str) -> tuple[ast.Expression | None, str | None]:
    """Convenience wrapper: (tree, error_message)."""
    try:
        return parse(expr), None
    except FormulaError as exc:
        return None, str(exc)
