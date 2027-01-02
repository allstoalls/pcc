"""Compare the compiler's question about a loop with the text that loop_ranges.py says.

A dictionary of intervals is a function there that answers ``Unknown`` for a
name that is not in it. ``name = value`` on a name of ``sequences`` is refused,
so the two dictionaries never know the same name.

What is read and not proved: that a name of the source is the name of the
model, that every call of the function was seen (``_direct_call_sites``), and
that the code of the function adds, compares and divides words as ``value``
says, with the quotient rounded down.
"""
from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof.source_shape import Unsupported, body, definition, places

RANGES = Path(__file__).resolve().parents[1] / "frontends" / "python" / "codegen" / "typed_int_bounded_proof.py"

LIMITS = {"_I64_MIN": "-(1 << 63)", "_I64_MAX": "(1 << 63) - 1"}

#: ``checked``.
CHECKED_INTERVAL = '''
if lo > hi or lo < _I64_MIN or hi > _I64_MAX:
    return None
return (lo, hi)
'''

#: An argument of a call: a ``From`` of one number, or the ``Items`` of a list with their ``count``.
LITERAL_VALUE = '''
if isinstance(expr, IntLit):
    value = int(expr.value)
    interval = _checked_interval(value, value)
    if interval is None:
        return None
    return (interval, -1)
if isinstance(expr, ListExpr):
    if not expr.elems:
        return ((0, 0), 0)
    values: list[int] = []
    for elem in expr.elems:
        if not isinstance(elem, IntLit):
            return None
        value = int(elem.value)
        if _checked_interval(value, value) is None:
            return None
        values.append(value)
    return ((min(values), max(values)), len(values))
return None
'''

#: ``interval``. Names of functions that are being read (``active``) keep a helper from calling itself, so a call is a
#: finite ``Expr``; ``approved`` only collects.
EXPR_INTERVAL = '''
if isinstance(expr, IntLit):
    value = int(expr.value)
    return _checked_interval(value, value)
if isinstance(expr, Name):
    return env.get(expr.ident)
if isinstance(expr, Compare):
    if _expr_interval(expr.lhs, env, functions, approved, active) is None:
        return None
    if _expr_interval(expr.rhs, env, functions, approved, active) is None:
        return None
    return (0, 1)
if isinstance(expr, BinOp):
    lhs = _expr_interval(expr.lhs, env, functions, approved, active)
    rhs = _expr_interval(expr.rhs, env, functions, approved, active)
    if lhs is None or rhs is None:
        return None
    a, b = lhs
    c, d = rhs
    if expr.op == "+":
        return _checked_interval(a + c, b + d)
    if expr.op == "-":
        return _checked_interval(a - d, b - c)
    if expr.op == "*":
        values = (a * c, a * d, b * c, b * d)
        return _checked_interval(min(values), max(values))
    if expr.op == "%" and c == d and c > 0:
        return _checked_interval(0, c - 1)
    if expr.op == "//" and c == d and c > 0:
        return _checked_interval(a // c, b // c)
    return None
if isinstance(expr, Call):
    if expr.kwargs or not isinstance(expr.func, Name):
        return None
    target = functions.get(expr.func.ident)
    if (
        target is None
        or target.name in active
        or not _function_has_bounded_int_signature(target, False)
        or len(expr.args) != len(target.args)
    ):
        return None
    arg_ranges = []
    for arg_expr in expr.args:
        interval = _expr_interval(arg_expr, env, functions, approved, active)
        if interval is None:
            return None
        arg_ranges.append(interval)
    if len(target.body) != 1 or not isinstance(target.body[0], Return):
        return None
    returned = target.body[0].value
    if returned is None:
        return None
    target_env: dict[str, tuple[int, int]] = {}
    for index, arg in enumerate(target.args):
        target_env[arg.name] = arg_ranges[index]
    active.add(target.name)
    interval = _expr_interval(returned, target_env, functions, approved, active)
    active.remove(target.name)
    if interval is not None:
        approved.add(target.name)
    return interval
return None
'''

#: ``terms`` and ``totals``: the stack gives the terms from the left.
FLATTEN_ACCUMULATOR_DELTA = '''
terms: list[Expr] = []
found = 0
pending: list[Expr] = [expr]
while pending:
    node = pending.pop()
    if isinstance(node, BinOp) and node.op == "+":
        pending.append(node.rhs)
        pending.append(node.lhs)
        continue
    if isinstance(node, Name) and node.ident == name:
        found += 1
        continue
    terms.append(node)
if found != 1:
    return None
return terms
'''

#: ``grows_safely`` with ``added`` and ``stays``. ``env.pop`` is ``in_turn``: no term knows the total.
PROVE_ACCUMULATOR_UPDATE = '''
if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], Name):
    return None
name = stmt.targets[0].ident
initial = env.pop(name, None)
if initial is None:
    return None
terms = _flatten_accumulator_delta(stmt.value, name)
if terms is None or not terms:
    return None
delta = (0, 0)
for term in terms:
    part = _expr_interval(term, env, functions, approved, active)
    if part is None:
        return None
    delta = _checked_interval(delta[0] + part[0], delta[1] + part[1])
    if delta is None:
        return None
scaled_lo = delta[0] * iterations
scaled_hi = delta[1] * iterations
return name, _checked_interval(
    initial[0] + min(scaled_lo, scaled_hi),
    initial[1] + max(scaled_lo, scaled_hi),
)
'''

#: ``accepted`` with ``counts_safely``, ``counted`` and ``walks_safely``. ``env`` is ``ranges`` and ``sequences`` is
#: ``lists``. It also refuses a loop of more than ten million turns and a sum without a term.
PROVE_LOOP_ROOT = '''
if not _function_has_bounded_int_signature(function, True):
    return None
if len(literal_args) != len(function.args):
    return None
env: dict[str, tuple[int, int]] = {}
sequences: dict[str, tuple[tuple[int, int], int]] = {}
for index, arg in enumerate(function.args):
    value = literal_args[index]
    if value is None:
        return None
    interval, length = value
    if length >= 0:
        sequences[arg.name] = (interval, length)
    else:
        env[arg.name] = interval

loop = None
returned = None
for stmt in function.body:
    if isinstance(stmt, Assign):
        if loop is not None or len(stmt.targets) != 1 or not isinstance(stmt.targets[0], Name):
            return None
        if stmt.targets[0].ident in sequences:
            return None
        interval = _expr_interval(stmt.value, env, functions, set(), set())
        if interval is None:
            return None
        env[stmt.targets[0].ident] = interval
        continue
    if isinstance(stmt, While) or isinstance(stmt, For):
        if loop is not None:
            return None
        loop = stmt
        continue
    if isinstance(stmt, Return):
        if loop is None or returned is not None or stmt.value is None:
            return None
        returned = stmt.value
        continue
    return None
if loop is None or not isinstance(returned, Name):
    return None

approved: set[str] = {function.name}
active: set[str] = {function.name}
iterations = -1
accumulator_stmt = None
if isinstance(loop, While):
    cond = loop.cond
    if (
        loop.else_body
        or not isinstance(cond, Compare)
        or cond.op != "<"
        or not isinstance(cond.lhs, Name)
        or not isinstance(cond.rhs, Name)
    ):
        return None
    counter = cond.lhs.ident
    bound = env.get(cond.rhs.ident)
    start = env.get(counter)
    if bound is None or start is None or start[0] != start[1]:
        return None
    iterations = max(0, bound[1] - start[0])
    if iterations > _MAX_PROVEN_ITERATIONS:
        return None
    env[counter] = (start[0], max(start[0], bound[1] - 1))
    counter_updates = 0
    counter_updated_first = False
    for body_stmt in loop.body:
        if not isinstance(body_stmt, Assign) or len(body_stmt.targets) != 1 or not isinstance(body_stmt.targets[0], Name):
            return None
        target_name = body_stmt.targets[0].ident
        if target_name == counter:
            if not (
                isinstance(body_stmt.value, BinOp)
                and body_stmt.value.op == "+"
                and isinstance(body_stmt.value.lhs, Name)
                and body_stmt.value.lhs.ident == counter
                and isinstance(body_stmt.value.rhs, IntLit)
                and int(body_stmt.value.rhs.value) == 1
            ):
                return None
            counter_updates += 1
            if accumulator_stmt is None:
                counter_updated_first = True
        else:
            if accumulator_stmt is not None:
                return None
            accumulator_stmt = body_stmt
    if counter_updates != 1:
        return None
    if accumulator_stmt is not None and accumulator_stmt.targets[0].ident == cond.rhs.ident:
        return None
    if cond.rhs.ident == counter:
        return None
    if counter_updated_first:
        incremented = _checked_interval(
            start[0] + 1,
            max(start[0] + 1, bound[1]),
        )
        if incremented is None:
            return None
        env[counter] = incremented
else:
    if loop.else_body or loop.is_async or not isinstance(loop.target, Name) or not isinstance(loop.iter, Name):
        return None
    sequence = sequences.get(loop.iter.ident)
    if sequence is None or len(loop.body) != 1 or not isinstance(loop.body[0], Assign):
        return None
    if loop.target.ident == returned.ident:
        return None
    env[loop.target.ident] = sequence[0]
    iterations = sequence[1]
    accumulator_stmt = loop.body[0]

if accumulator_stmt is None:
    return None
update = _prove_accumulator_update(
    accumulator_stmt,
    env,
    iterations,
    functions,
    approved,
    active,
)
if update is None or update[1] is None:
    return None
if returned.ident != update[0]:
    return None
return approved
'''

KNOWN = {
    "_checked_interval": (CHECKED_INTERVAL, "lo, hi"),
    "_literal_value": (LITERAL_VALUE, "expr"),
    "_expr_interval": (EXPR_INTERVAL, "expr, env, functions, approved, active"),
    "_flatten_accumulator_delta": (FLATTEN_ACCUMULATOR_DELTA, "expr, name"),
    "_prove_accumulator_update": (PROVE_ACCUMULATOR_UPDATE, "stmt, env, iterations, functions, approved, active"),
    "_prove_loop_root": (PROVE_LOOP_ROOT, "function, literal_args, functions"),
}

#: What becomes of the answer: a call that is not proved keeps the function on Python's integers.
ANSWER = '''
proven = _prove_loop_root(function, literal_args, functions)
if proven is None:
    valid = False
    break
'''


def validate(ranges=RANGES):
    """Refuse a compiler that asks for something else, or takes another answer."""
    tree = ast.parse(Path(ranges).read_text("utf-8"))
    for name, (text, parameters) in KNOWN.items():
        function = definition(tree, name)
        if ", ".join(argument.arg for argument in function.args.args) != parameters:
            raise Unsupported(name + " takes " + ast.unparse(function.args))
        places(body(function), text, name)
    for name, value in LIMITS.items():
        given = [node.value for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name]
        if [ast.dump(node) for node in given] != [ast.dump(ast.parse(value, mode="eval").body)]:
            raise Unsupported(name + " is not " + value)
    loops = [node for node in ast.walk(definition(tree, "compute_bounded_int_abi_function_names")) if isinstance(node, ast.For)]
    wanted = [ast.dump(node) for node in ast.parse(ANSWER).body]
    if sum([ast.dump(one) for one in loop.body[at:at + len(wanted)]] == wanted for loop in loops for at in range(len(loop.body))) != 1:
        raise Unsupported("the answer of _prove_loop_root is not taken as it was")
