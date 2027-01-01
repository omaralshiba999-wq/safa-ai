from __future__ import annotations

import ast
import operator
import re
from datetime import datetime, timezone
from typing import Any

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
    ast.Not: operator.not_,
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


_CALC_RE = re.compile(
    r"(?:احسب|calculate|calc)\s*[:：]?\s*([0-9\s\.\+\-\*/%\(\)\^]+)", re.IGNORECASE
)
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


# ---------------------------------------------------------------------------
# Personal-memory fact extraction (explicit, local, reviewable in the UI)
# ---------------------------------------------------------------------------

_MEMORY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("الاسم", re.compile(r"(?:اسمي|أنا اسمي|my name is)\s+([^\n،,.]{2,60})", re.IGNORECASE)),
    ("المدينة", re.compile(r"(?:أسكن في|أعيش في|مدينتي|i live in)\s+([^\n،,.]{2,60})", re.IGNORECASE)),
    ("العمل", re.compile(r"(?:أعمل|شغلي|مهنتي|i work as)\s+(?:كـ?|في\s+)?([^\n،,.]{2,80})", re.IGNORECASE)),
    ("التفضيل", re.compile(r"(?:أفضّل|افضل|أحب|i prefer|i like)\s+([^\n،,.]{2,100})", re.IGNORECASE)),
    ("ملاحظة", re.compile(r"(?:تذكّر أن|تذكر أن|احفظ أن|remember that)\s+([^\n]{3,200})", re.IGNORECASE)),
]


def extract_memory_facts(message: str) -> list[tuple[str, str]]:
    facts: list[tuple[str, str]] = []
    for key, pattern in _MEMORY_PATTERNS:
        match = pattern.search(message)
        if match:
            value = match.group(1).strip(" .،")
            # Stop a fact at a following clause: "اسمي عمر وأسكن في لينتس".
            value = re.split(
                r"\s+و(?:أسكن|أعيش|أعمل|أفضّل|افضل|أحب)\b", value
            )[0].strip(" .،")
            if value:
                facts.append((key, value))
    return facts


def summarize_conversation(messages: list[dict[str, Any]], max_chars: int = 700) -> str:
    """Small extractive rolling summary stored with the conversation."""
    user_lines = [
        " ".join(m["content"].split())[:180]
        for m in messages
        if m.get("role") == "user" and m.get("content")
    ]
    if not user_lines:
        return ""
    summary = "مواضيع المستخدم: " + "؛ ".join(user_lines[-6:])
    return summary[:max_chars]


# ---------------------------------------------------------------------------
# Safe code sandbox: a tiny AST interpreter, never Python eval/exec.
# Supports literals, variables, arithmetic, comparisons, lists/dicts,
# indexing/slicing, if/for/while (bounded), print, len/range/sum/min/max/
# sorted/abs/round/str/int/float. No imports, attributes, dunder, files,
# network, or arbitrary calls.
# ---------------------------------------------------------------------------

class SandboxError(ValueError):
    pass


_MAX_STEPS = 5000
_MAX_OUTPUT = 4000
_BUILTINS = {
    "len": len,
    "range": lambda *args: list(range(*[int(a) for a in args]))[:1000],
    "sum": lambda values: sum(values),
    "min": lambda *args: min(*args),
    "max": lambda *args: max(*args),
    "sorted": lambda values: sorted(values),
    "abs": abs,
    "round": round,
    "str": str,
    "int": int,
    "float": float,
    "bool": bool,
}
_COMPARE = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


class _Sandbox:
    def __init__(self) -> None:
        self.env: dict[str, Any] = {}
        self.output: list[str] = []
        self.steps = 0

    def _step(self) -> None:
        self.steps += 1
        if self.steps > _MAX_STEPS:
            raise SandboxError("تجاوز الكود حد الخطوات الآمن (5000).")

    def run(self, code: str) -> dict[str, Any]:
        try:
            tree = ast.parse(code, mode="exec")
        except SyntaxError as exc:
            raise SandboxError(f"خطأ في صياغة الكود: {exc.msg} (سطر {exc.lineno})") from exc
        for node in tree.body:
            self._exec(node)
        output = "\n".join(self.output)[:_MAX_OUTPUT]
        variables = {
            key: repr(value)[:200]
            for key, value in self.env.items()
            if not key.startswith("_")
        }
        return {"output": output, "variables": variables, "steps": self.steps}

    def _exec(self, node: ast.stmt) -> None:
        self._step()
        if isinstance(node, ast.Expr):
            value = self._eval(node.value)
            if value is not None and not isinstance(node.value, ast.Call):
                self.output.append(repr(value))
            return
        if isinstance(node, ast.Assign):
            value = self._eval(node.value)
            for target in node.targets:
                self._assign(target, value)
            return
        if isinstance(node, ast.AugAssign):
            current = self._eval(node.target)
            value = self._binop(node.op, current, self._eval(node.value))
            self._assign(node.target, value)
            return
        if isinstance(node, ast.If):
            branch = node.body if self._eval(node.test) else node.orelse
            for child in branch:
                self._exec(child)
            return
        if isinstance(node, ast.For):
            iterable = self._eval(node.iter)
            if not isinstance(iterable, (list, tuple, range, str)):
                raise SandboxError("حلقة for تدعم القوائم والنصوص وrange فقط.")
            for item in list(iterable)[:1000]:
                self._step()
                self._assign(node.target, item)
                for child in node.body:
                    self._exec(child)
            return
        if isinstance(node, ast.While):
            iterations = 0
            while self._eval(node.test):
                iterations += 1
                if iterations > 1000:
                    raise SandboxError("تجاوزت حلقة while حد 1000 دورة.")
                for child in node.body:
                    self._exec(child)
            return
        if isinstance(node, ast.Pass):
            return
        raise SandboxError(f"عبارة غير مدعومة في المحاكاة الآمنة: {type(node).__name__}")

    def _assign(self, target: ast.expr, value: Any) -> None:
        if isinstance(target, ast.Name):
            if target.id.startswith("_") or target.id in _BUILTINS:
                raise SandboxError("اسم متغير غير مسموح.")
            self.env[target.id] = value
            return
        if isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (list, tuple)):
            if len(target.elts) != len(value):
                raise SandboxError("عدد القيم لا يطابق عدد المتغيرات.")
            for element, item in zip(target.elts, value):
                self._assign(element, item)
            return
        raise SandboxError("هدف إسناد غير مدعوم.")

    def _binop(self, op: ast.operator, left: Any, right: Any) -> Any:
        if type(op) not in _OPERATORS or isinstance(op, ast.Not):
            raise SandboxError("عملية غير مدعومة.")
        if isinstance(op, ast.Pow) and isinstance(right, (int, float)) and abs(right) > 64:
            raise SandboxError("الأس كبير جدًا.")
        if isinstance(op, ast.Mult) and isinstance(left, (str, list)) and isinstance(right, int) and right > 1000:
            raise SandboxError("نتيجة التكرار كبيرة جدًا.")
        try:
            return _OPERATORS[type(op)](left, right)
        except Exception as exc:
            raise SandboxError(f"خطأ أثناء الحساب: {exc}") from exc

    def _eval(self, node: ast.expr) -> Any:
        self._step()
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (str, int, float, bool)) or node.value is None:
                return node.value
            raise SandboxError("قيمة ثابتة غير مدعومة.")
        if isinstance(node, ast.Name):
            if node.id in self.env:
                return self.env[node.id]
            if node.id in _BUILTINS:
                return _BUILTINS[node.id]
            raise SandboxError(f"متغير غير معرّف: {node.id}")
        if isinstance(node, ast.BinOp):
            return self._binop(node.op, self._eval(node.left), self._eval(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](self._eval(node.operand))
        if isinstance(node, ast.BoolOp):
            values = [self._eval(value) for value in node.values]
            return all(values) if isinstance(node.op, ast.And) else any(values)
        if isinstance(node, ast.Compare):
            left = self._eval(node.left)
            for op, comparator in zip(node.ops, node.comparators):
                right = self._eval(comparator)
                if type(op) not in _COMPARE or not _COMPARE[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return self._eval(node.body if self._eval(node.test) else node.orelse)
        if isinstance(node, ast.List):
            return [self._eval(element) for element in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(self._eval(element) for element in node.elts)
        if isinstance(node, ast.Dict):
            return {
                self._eval(key): self._eval(value)
                for key, value in zip(node.keys, node.values)
                if key is not None
            }
        if isinstance(node, ast.Subscript):
            value = self._eval(node.value)
            index = self._eval(node.slice)
            try:
                return value[index]
            except Exception as exc:
                raise SandboxError(f"تعذّر الوصول إلى العنصر: {exc}") from exc
        if isinstance(node, ast.Slice):
            return slice(
                self._eval(node.lower) if node.lower else None,
                self._eval(node.upper) if node.upper else None,
                self._eval(node.step) if node.step else None,
            )
        if isinstance(node, ast.ListComp):
            return self._list_comp(node, 0, {})
        if isinstance(node, ast.Call):
            return self._call(node)
        raise SandboxError(f"تعبير غير مدعوم في المحاكاة الآمنة: {type(node).__name__}")

    def _list_comp(self, node: ast.ListComp, index: int, local: dict[str, Any]) -> list[Any]:
        if index >= len(node.generators):
            saved = dict(self.env)
            self.env.update(local)
            try:
                return [self._eval(node.elt)]
            finally:
                self.env = saved
        generator = node.generators[index]
        saved = dict(self.env)
        self.env.update(local)
        try:
            iterable = self._eval(generator.iter)
        finally:
            self.env = saved
        results: list[Any] = []
        for item in list(iterable)[:1000]:
            self._step()
            next_local = dict(local)
            if isinstance(generator.target, ast.Name):
                next_local[generator.target.id] = item
            else:
                raise SandboxError("هدف comprehension غير مدعوم.")
            self.env.update(next_local)
            try:
                if all(self._eval(condition) for condition in generator.ifs):
                    results.extend(self._list_comp(node, index + 1, next_local))
            finally:
                self.env = saved
        return results

    def _call(self, node: ast.Call) -> Any:
        if node.keywords:
            raise SandboxError("الوسائط المسماة غير مدعومة في المحاكاة الآمنة.")
        if isinstance(node.func, ast.Name) and node.func.id == "print":
            values = [self._eval(arg) for arg in node.args]
            self.output.append(" ".join(str(value) for value in values))
            return None
        if isinstance(node.func, ast.Name) and node.func.id in _BUILTINS:
            args = [self._eval(arg) for arg in node.args]
            try:
                return _BUILTINS[node.func.id](*args)
            except Exception as exc:
                raise SandboxError(f"خطأ في {node.func.id}: {exc}") from exc
        raise SandboxError(
            "استدعاءات الدوال المسموحة فقط: print, len, range, sum, min, max, "
            "sorted, abs, round, str, int, float, bool."
        )


def run_safe_code(code: str) -> dict[str, Any]:
    """Run a bounded Python subset through an AST interpreter (no eval/exec)."""
    if len(code) > 8000:
        raise SandboxError("الكود طويل جدًا (الحد 8000 حرف).")
    return _Sandbox().run(code)
