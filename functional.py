"""Functional expression synthesis benchmark with a bounded AST interpreter."""
import ast
import re


def _case(id, description, variables, tests):
    prompt = (
        description + "\n"
        "Return only one Python expression using variables " + ", ".join(variables) +
        ". Allowed: integer and boolean literals, +, -, *, //, %, comparisons, "
        "and conditional expressions (a if condition else b). No calls or assignments."
    )
    return {"id": id, "prompt": prompt, "variables": variables, "tests": tests}


CASES = [
    _case("distance", "Compute the absolute distance between integers a and b.",
          ("a", "b"), [((3, 8), 5), ((9, 2), 7), ((0, 0), 0), ((-8, -3), 5), ((-5, 6), 11)]),
    _case("clamp", "Clamp integer x to the inclusive interval [lo, hi]. Assume lo <= hi.",
          ("x", "lo", "hi"), [((0, 2, 8), 2), ((4, 2, 8), 4), ((10, 2, 8), 8),
                               ((-4, -5, -2), -4), ((9, 3, 3), 3), ((2, 2, 8), 2)]),
    _case("ceil_div", "Compute the ceiling of a / b using integer arithmetic. Assume a >= 0 and b > 0.",
          ("a", "b"), [((0, 3), 0), ((1, 3), 1), ((6, 3), 2), ((7, 3), 3),
                        ((99, 10), 10), ((1, 1), 1)]),
    _case("median3", "Return the median value of three integers a, b and c, including ties.",
          ("a", "b", "c"), [((1, 2, 3), 2), ((3, 2, 1), 2), ((2, 3, 1), 2),
                             ((-4, 8, 0), 0), ((2, 2, 8), 2), ((8, 2, 8), 8),
                             ((0, 0, 0), 0), ((3, 1, 2), 2)]),
]

_LIMIT = 1_000_000


def _integer(value):
    if type(value) is not int or abs(value) > _LIMIT:
        raise ValueError("integer out of bounds")
    return value


def _boolean(value):
    if type(value) is not bool:
        raise ValueError("expected boolean")
    return value


def _run(node, env, depth=0):
    if depth > 16:
        raise ValueError("expression too deep")
    def child(n):
        return _run(n, env, depth + 1)

    if isinstance(node, ast.Expression):
        return child(node.body)
    if isinstance(node, ast.Constant):
        if type(node.value) is bool:
            return node.value
        return _integer(node.value)
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ValueError("unknown variable")
        return _integer(env[node.id])
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _integer(child(node.operand))
        return _integer(v if isinstance(node.op, ast.UAdd) else -v)
    if isinstance(node, ast.BinOp):
        a, b = _integer(child(node.left)), _integer(child(node.right))
        if isinstance(node.op, ast.Add):
            return _integer(a + b)
        if isinstance(node.op, ast.Sub):
            return _integer(a - b)
        if isinstance(node.op, ast.Mult):
            return _integer(a * b)
        if isinstance(node.op, ast.FloorDiv):
            return _integer(a // b)
        if isinstance(node.op, ast.Mod):
            return _integer(a % b)
        raise ValueError("unsupported operator")
    if isinstance(node, ast.Compare):
        left = _integer(child(node.left))
        for op, right_node in zip(node.ops, node.comparators):
            right = _integer(child(right_node))
            if isinstance(op, ast.Lt):
                result = left < right
            elif isinstance(op, ast.LtE):
                result = left <= right
            elif isinstance(op, ast.Gt):
                result = left > right
            elif isinstance(op, ast.GtE):
                result = left >= right
            elif isinstance(op, ast.Eq):
                result = left == right
            elif isinstance(op, ast.NotEq):
                result = left != right
            else:
                raise ValueError("unsupported comparison")
            if not result:
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return child(node.body if _boolean(child(node.test)) else node.orelse)
    raise ValueError("unsupported expression")


_ALLOWED = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.UnaryOp,
            ast.UAdd, ast.USub, ast.BinOp, ast.Add, ast.Sub, ast.Mult,
            ast.FloorDiv, ast.Mod, ast.Compare, ast.Lt, ast.LtE, ast.Gt,
            ast.GtE, ast.Eq, ast.NotEq, ast.IfExp)


def grade(case, response):
    if not isinstance(response, str) or len(response) > 1024:
        return False
    source = response.strip()
    fenced = re.fullmatch(r"```(?:python|py)?\s*\n(.*?)\n```", source, re.DOTALL | re.IGNORECASE)
    if fenced:
        source = fenced.group(1).strip()
    try:
        tree = ast.parse(source, mode="eval")
        nodes = list(ast.walk(tree))
        if len(nodes) > 128 or any(not isinstance(n, _ALLOWED) for n in nodes):
            return False
        for n in nodes:
            if isinstance(n, ast.Name) and n.id not in case["variables"]:
                return False
            if isinstance(n, ast.Constant):
                if type(n.value) is not bool:
                    _integer(n.value)
        for values, expected in case["tests"]:
            result = _run(tree, dict(zip(case["variables"], values)))
            if type(result) is not int or result != expected:
                return False
        return True
    except (SyntaxError, ValueError, ZeroDivisionError, RecursionError, OverflowError):
        return False

