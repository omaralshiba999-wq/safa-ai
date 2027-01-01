from __future__ import annotations

import ast
import operator
import re
from datetime import datetime, timezone

_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_calculate(expression: str) -> float:
    """Evaluate a basic arithmetic expression without eval()."""
    tree = ast.parse(expression, mode="eval")

    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 12:
                raise ValueError("exponent too large")
            return float(_OPERATORS[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
            return float(_OPERATORS[type(node.op)](evaluate(node.operand)))
        raise ValueError("unsupported expression")

    return evaluate(tree)


_CALC_RE = re.compile(r"(?:احسب|calculate|calc)\s*[:：]?\s*([0-9\s\.\+\-\*/%\(\)\^]+)", re.IGNORECASE)
_TIME_WORDS = ("كم الساعة", "ما الوقت", "الوقت الآن", "what time", "current time")


def maybe_run_tool(message: str) -> str | None:
    """Return a tool answer for simple, safe requests; otherwise None."""
    match = _CALC_RE.search(message)
    if match:
        expression = match.group(1).strip().replace("^", "**")
        try:
            result = safe_calculate(expression)
        except (ValueError, ZeroDivisionError, SyntaxError):
            return "تعذّر حساب هذا التعبير. جرّب صيغة مثل: احسب 12 * (3 + 4)"
        formatted = int(result) if result.is_integer() else round(result, 8)
        return f"نتيجة الحساب: {expression.replace('**', '^')} = {formatted}"

    lowered = message.lower()
    if any(word in lowered for word in _TIME_WORDS):
        now = datetime.now(timezone.utc)
        return f"الوقت الحالي بتوقيت UTC هو {now:%Y-%m-%d %H:%M:%S}."
    return None
