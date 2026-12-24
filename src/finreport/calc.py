"""Everything that is done with a number after it was read: this is Python's job, not the model's."""

import ast
import math
import operator
import re

SCALES = {"ones": 1, "thousands": 1e3, "millions": 1e6, "billions": 1e9}
UNITS = {
    "percent": 0.01,
    "ratio": 1,
    "days": 1,
    "USD": 1,
    "USD thousands": 1e3,
    "USD millions": 1e6,
    "USD billions": 1e9,
}
NUMBER = re.compile(r"\(?-?\$?\s?\(?\d[\d,]*(?:\.\d+)?|\(?-?\$?\s?\(?\.\d+")
# In a statement, brackets mean "minus". For a cost or a payment that only repeats what its name says.
CAN_BE_NEGATIVE = re.compile(
    r"income|earning|profit|loss|margin|change|increase|decrease|cash (?:flow|provided|from|used)", re.I
)


def amount(printed: str) -> float | None:
    """`(1,577)` -> -1577.0. A dash stands for zero. None if there is no number."""
    text = printed.strip()
    if re.fullmatch(r"\$?\s*[—–-]+\s*", text):
        return 0.0
    match = NUMBER.search(text)
    if not match:
        return None
    value = float(re.sub(r"[^\d.]", "", match[0]))
    return -value if re.match(r"\$?\s*(?:\(|-|−)", text) else value


def signed(item: str, value: float) -> float:
    return value if CAN_BE_NEGATIVE.search(item) else abs(value)


OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}


def calculate(formula: str, values: dict[str, float]) -> float:
    """Evaluate a formula of + - * / ** and brackets. Anything else is refused: a model wrote it."""

    def walk(node: ast.AST) -> float:
        match node:
            case ast.Expression():
                return walk(node.body)
            case ast.Constant(value=int() | float()):
                return node.value
            case ast.Name() if node.id in values:
                return values[node.id]
            case ast.UnaryOp(op=ast.USub()):
                return -walk(node.operand)
            case ast.Call(func=ast.Name(id="pow"), args=[base, exponent], keywords=[]):
                return walk(ast.BinOp(base, ast.Pow(), exponent))
            case ast.BinOp() if type(node.op) in OPERATORS:
                left, right = walk(node.left), walk(node.right)
                if isinstance(node.op, ast.Pow) and abs(right) > 10:
                    raise ValueError("exponent too large")
                return OPERATORS[type(node.op)](left, right)
        raise ValueError(f"not allowed in a formula: {ast.unparse(node)}")

    try:
        result = walk(ast.parse(re.sub(r"[{}]", "", formula).strip(), mode="eval"))
    except (SyntaxError, ZeroDivisionError, OverflowError) as error:
        raise ValueError(f"cannot calculate {formula!r}: {error}") from error
    if isinstance(result, complex) or not math.isfinite(result):
        raise ValueError(f"{formula!r} has no finite result")
    return result


def without_hundred(formula: str) -> str:
    """Percent is a unit here. A model that also multiplies by 100 would do it twice."""
    return re.sub(r"\s*\*\s*100(?:\.0)?\b(?!\d)|\b100(?:\.0)?\s*\*\s*", "", formula)


def show(value: float, unit: str, decimals: int) -> str:
    number = f"{value / UNITS[unit]:,.{decimals}f}"
    if unit == "percent":
        return f"{number}%"
    if unit.startswith("USD"):
        return f"${number}{unit.removeprefix('USD').rstrip()}".replace("$-", "-$")
    return f"{number} days" if unit == "days" else number
