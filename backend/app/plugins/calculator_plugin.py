import ast
import math
import operator
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from app.plugins.base import BasePlugin, PluginError, PluginResult

MAX_AST_NODES = 64
MAX_DEPTH = 16
MAX_ABS_EXPONENT = 100
MAX_ABS_VALUE = 1e15

BIN_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _check_finite_bounded(value: int | float) -> int | float:
    if isinstance(value, complex):
        raise PluginError("Complex results are not supported.", status_code=400)
    if not math.isfinite(value):
        raise PluginError("Calculation result is not finite.", status_code=400)
    if abs(value) > MAX_ABS_VALUE:
        raise PluginError("Calculation result exceeds safe magnitude limit.", status_code=400)
    return value


def _safe_pow(left: int | float, right: int | float) -> int | float:
    if abs(right) > MAX_ABS_EXPONENT:
        raise PluginError("Exponent exceeds safe limit (max 100).", status_code=400)
    if left != 0 and right != 0:
        if right * math.log10(abs(left)) > 15:
            raise PluginError("Power result exceeds safe magnitude limit.", status_code=400)
    try:
        result = operator.pow(left, right)
    except OverflowError as exc:
        raise PluginError("Calculation overflowed safe limits.", status_code=400) from exc
    return _check_finite_bounded(result)


def _eval_node(node: ast.AST, depth: int = 0) -> int | float:
    if depth > MAX_DEPTH:
        raise PluginError("Expression nesting is too deep.", status_code=400)
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, depth + 1)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise PluginError("Only numeric literals are allowed.", status_code=400)
        return _check_finite_bounded(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPS:
        return _check_finite_bounded(UNARY_OPS[type(node.op)](_eval_node(node.operand, depth + 1)))
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, depth + 1)
        right = _eval_node(node.right, depth + 1)
        try:
            if isinstance(node.op, ast.Pow):
                return _safe_pow(left, right)
            fn = BIN_OPS.get(type(node.op))
            if fn is None:
                raise PluginError(
                    "Unsupported operator. Use +, -, *, /, //, %, or **.", status_code=400
                )
            return _check_finite_bounded(fn(left, right))
        except ZeroDivisionError as exc:
            raise PluginError("Division by zero is not allowed.", status_code=400) from exc
    raise PluginError("Disallowed syntax in calculator expression.", status_code=400)


def safe_calculate(expression: str) -> int | float:
    cleaned = expression.strip()
    if not cleaned:
        raise PluginError("Calculator expression cannot be blank.", status_code=400)
    paren_depth = 0
    for ch in cleaned:
        if ch == "(":
            paren_depth += 1
            if paren_depth > MAX_DEPTH:
                raise PluginError("Expression nesting is too deep.", status_code=400)
        elif ch == ")":
            paren_depth -= 1
            if paren_depth < 0:
                raise PluginError("Invalid arithmetic expression.", status_code=400)
    if paren_depth != 0:
        raise PluginError("Invalid arithmetic expression.", status_code=400)
    try:
        tree = ast.parse(cleaned, mode="eval")
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise PluginError("Invalid arithmetic expression.", status_code=400) from exc
    if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
        raise PluginError("Expression is too complex.", status_code=400)
    raw = _eval_node(tree)
    if isinstance(raw, int):
        return raw
    if raw.is_integer() and abs(raw) < MAX_ABS_VALUE:
        return int(raw)
    return round(raw, 10)


class CalculatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expression: str = Field(min_length=1, max_length=120)


class CalculatorPlugin(BasePlugin):
    name = "calculator"
    description = "Safely evaluate basic arithmetic expressions without eval or exec."
    input_model = CalculatorInput

    async def run(self, params: BaseModel) -> PluginResult:
        assert isinstance(params, CalculatorInput)
        result = safe_calculate(params.expression)
        return PluginResult(
            summary=f"{params.expression.strip()} = {result}",
            data={"expression": params.expression.strip(), "result": result},
        )
