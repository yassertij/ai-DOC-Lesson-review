"""Deterministic calculator (spec §4.6: results are recomputed, never taken from the model).

Walks the Python AST with a whitelist instead of eval(): numbers, + - * / % **, parentheses,
pi, e and a few math functions. Used for checking generated answers and for parsing student
answers like "3/4" or "2,5"."""
import ast
import math
import operator

MAX_LEN = 300
MAX_EXP = 1000
FUNCS = {"sqrt": math.sqrt, "ln": math.log, "log": math.log, "log10": math.log10, "exp": math.exp,
         "sin": math.sin, "cos": math.cos, "tan": math.tan, "abs": abs, "asin": math.asin,
         "acos": math.acos, "atan": math.atan}
CONSTS = {"pi": math.pi, "e": math.e}
BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow}
UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}


class CalcError(ValueError):
    pass


def evaluate(expr: str) -> float:
    s = expr.strip().replace("^", "**").replace("×", "*").replace("÷", "/").replace("−", "-")
    if not s or len(s) > MAX_LEN:
        raise CalcError("length")
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError:
        raise CalcError("syntax")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.Name) and n.id in CONSTS:
            return CONSTS[n.id]
        if isinstance(n, ast.UnaryOp) and type(n.op) in UN:
            return UN[type(n.op)](ev(n.operand))
        if isinstance(n, ast.BinOp) and type(n.op) in BIN:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > MAX_EXP or abs(a) > 1e100):
                raise CalcError("too large")
            return BIN[type(n.op)](a, b)
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS
                and len(n.args) == 1 and not n.keywords):
            return FUNCS[n.func.id](ev(n.args[0]))
        raise CalcError("not allowed")

    try:
        v = float(ev(tree))
    except (ArithmeticError, ValueError, TypeError) as e:
        raise CalcError(str(e))
    if not math.isfinite(v):
        raise CalcError("not finite")
    return v


def parse_number(text: str) -> float:
    """Student answer: '2,5', '1 200', '3/4', '2.5e3', or a small expression."""
    t = text.strip().replace(" ", "").replace(" ", "")
    if t.count(",") == 1 and "." not in t:
        t = t.replace(",", ".")
    return evaluate(t)


def close(a: float, b: float, rel: float) -> bool:
    return abs(a - b) <= max(rel * abs(b), 1e-9)
