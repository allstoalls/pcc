"""Kernel-checked certificates for bounded typed-int loops.

The range analysis in ``typed_int_bounded_proof`` decides which loops may run
on raw i64.  With ``PCC_PYTHON_BOUNDED_INT_CERTIFICATE=1`` a loop also needs a
certificate that the ``pcc.proof`` kernel accepts.  A certificate is a small
checked module with three parts of different standing:

* The model, read here straight from the syntax with no range reasoning: the
  counter's and accumulator's starting constants, the increment as a
  ``pcc.proof.bounded_loop.Expr``, whether the counter moves first, and the
  largest argument any call passes.  This reading is trusted.
* The claims ``r`` (largest counter an increment reads) and ``h`` (largest
  increment).  They come from :func:`claims_for`, which is not trusted: a
  wrong claim only makes the kernel reject the certificate.
* The statement ``runs_safely`` with its proof by ``certify``.  The kernel
  checks the proof and decides every numeric side condition by computation.

The model covers the loop shape below on non-negative values, where Python's
``+ * // %`` agree with the natural-number operations of the model::

    def f(n: int) -> int:
        i = <literal>           # in either order
        acc = <literal>
        while i < n:
            acc = acc + <terms over i and literals>
            i = i + 1           # before or after the accumulator
        return acc

The terms are added left to right after ``acc``.  Every addend is
non-negative, so each partial sum lies between ``acc`` and the final sum, the
one sum the model checks.  Other shapes, including calls to helpers, are not
certified and keep the arbitrary-precision ABI.

The checker is ``pcc.proof``, which runs on the host Python only.  The range
analysis loads this module on first use in certificate mode, so neither joins
the compiler's own compiled closure.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass

from pcc.frontends.python.py_ast import Assign, BinOp, Call, Compare, FuncDef, IntLit, IntType, Name, Return, While

I64_MAX = (1 << 63) - 1


# -- the model (trusted) ---------------------------------------------------------

@dataclass(frozen=True)
class Increment:
    """A ``bounded_loop.Expr``: ``kind`` is its constructor name."""

    kind: str
    parts: tuple = ()
    number: int = 0


@dataclass(frozen=True)
class LoopModel:
    start: int
    initial: int
    increment: Increment
    first: bool
    limit: int


def _literal(expr) -> int | None:
    if not isinstance(expr, IntLit):
        return None
    value = int(expr.value)
    if value < 0 or value > I64_MAX:
        return None
    return value


def _is_name(expr, ident: str) -> bool:
    return isinstance(expr, Name) and expr.ident == ident


def _single_target(stmt) -> str | None:
    if isinstance(stmt, Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], Name):
        return stmt.targets[0].ident
    return None


def _addends(expr, accumulator: str) -> list | None:
    """The terms of ``accumulator + t1 + ... + tk``, left to right."""
    terms = []
    found = 0
    pending = [expr]
    while pending:
        node = pending.pop()
        if isinstance(node, BinOp) and node.op == "+":
            pending.append(node.rhs)
            pending.append(node.lhs)
        elif _is_name(node, accumulator):
            found += 1
        else:
            terms.append(node)
    if found != 1 or not terms:
        return None
    return terms


def _increment(expr, counter: str) -> Increment | None:
    number = _literal(expr)
    if number is not None:
        return Increment("Lit", number=number)
    if _is_name(expr, counter):
        return Increment("Counter")
    if not isinstance(expr, BinOp):
        return None
    left = _increment(expr.lhs, counter)
    if left is None:
        return None
    if expr.op in ("%", "//"):
        divisor = _literal(expr.rhs)
        if divisor is None or divisor == 0:
            return None
        return Increment("Mod" if expr.op == "%" else "Div", (left,), divisor - 1)
    if expr.op in ("+", "*"):
        right = _increment(expr.rhs, counter)
        if right is None:
            return None
        return Increment("Add" if expr.op == "+" else "Mul", (left, right))
    return None


def read_loop_model(function: FuncDef, calls: list[Call]) -> LoopModel | None:
    """The model of ``function``, or ``None`` if it is not of the covered shape."""
    if (
        function.is_async
        or function.is_method
        or function.decorators
        or not isinstance(function.return_ty, IntType)
        or len(function.args) != 1
    ):
        return None
    param = function.args[0]
    if param.kind not in ("pos", "pos_only") or param.default is not None:
        return None
    if not isinstance(param.annotation, IntType):
        return None
    arguments = []
    for call in calls:
        if call.kwargs or len(call.args) != 1:
            return None
        value = _literal(call.args[0])
        if value is None:
            return None
        arguments.append(value)
    if not arguments:
        return None

    body = function.body
    if len(body) != 4 or not isinstance(body[2], While) or not isinstance(body[3], Return):
        return None
    constants = {}
    for stmt in body[:2]:
        target = _single_target(stmt)
        value = _literal(stmt.value) if target is not None else None
        if value is None or target in constants or target == param.name:
            return None
        constants[target] = value

    loop = body[2]
    cond = loop.cond
    if loop.else_body or not (
        isinstance(cond, Compare) and cond.op == "<" and _is_name(cond.rhs, param.name)
    ):
        return None
    if not isinstance(cond.lhs, Name) or cond.lhs.ident not in constants:
        return None
    counter = cond.lhs.ident
    accumulator = next(name for name in constants if name != counter)
    returned = body[3].value
    if not _is_name(returned, accumulator):
        return None

    if len(loop.body) != 2:
        return None
    targets = [_single_target(stmt) for stmt in loop.body]
    if sorted(t or "" for t in targets) != sorted((counter, accumulator)):
        return None
    step = loop.body[targets.index(counter)].value
    if not (
        isinstance(step, BinOp)
        and step.op == "+"
        and _is_name(step.lhs, counter)
        and _literal(step.rhs) == 1
    ):
        return None
    terms = _addends(loop.body[targets.index(accumulator)].value, accumulator)
    if terms is None:
        return None
    increment = None
    for term in terms:
        part = _increment(term, counter)
        if part is None:
            return None
        increment = part if increment is None else Increment("Add", (increment, part))
    return LoopModel(
        start=constants[counter],
        initial=constants[accumulator],
        increment=increment,
        first=targets[0] == counter,
        limit=max(arguments),
    )


def _expr_source(node: Increment) -> str:
    if node.kind == "Lit":
        return f"Lit({node.number})"
    if node.kind == "Counter":
        return "Counter()"
    if node.kind in ("Mod", "Div"):
        return f"{node.kind}({_expr_source(node.parts[0])}, {node.number})"
    return f"{node.kind}({_expr_source(node.parts[0])}, {_expr_source(node.parts[1])})"


def certificate_statement(model: LoopModel) -> str:
    """The checked claim: for every argument up to ``limit``, the call runs safely."""
    first = "True" if model.first else "False"
    return (
        f"def certificate(n: Nat, called: Eq[n <= {model.limit}, True]) -> "
        f"Eq[runs_safely(n, {model.start}, {model.initial}, INCREMENT, {first}, {I64_MAX}), True]:"
    )


# -- the claims (not trusted) ----------------------------------------------------

@dataclass(frozen=True)
class Claims:
    r: int
    h: int


def _bound(node: Increment, r: int) -> int:
    """Mirror of ``bounded_loop.bound``; a mistake here only loses the certificate."""
    if node.kind == "Lit":
        return node.number
    if node.kind == "Counter":
        return r
    if node.kind == "Mod":
        return node.number
    if node.kind == "Div":
        return _bound(node.parts[0], r)
    left = _bound(node.parts[0], r)
    right = _bound(node.parts[1], r)
    return left + right if node.kind == "Add" else left * right


def claims_for(model: LoopModel) -> Claims:
    r = model.limit if model.first else max(model.limit - 1, 0)
    return Claims(r=r, h=_bound(model.increment, r))


# -- the certificate ---------------------------------------------------------------

_HEADER = """\
from pcc.proof.bounded_loop import Add, Counter, Div, Expr, Lit, Mod, Mul, certify, runs_safely
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat
"""


def certificate_source(model: LoopModel, claims: Claims) -> str:
    first = "True" if model.first else "False"
    return (
        _HEADER
        + f"\nINCREMENT: Expr = {_expr_source(model.increment)}\n\n\n"
        + certificate_statement(model)
        + "\n    return certify(\n"
        + f"        n, {model.start}, {model.initial}, INCREMENT, {first}, {I64_MAX},\n"
        + f"        {model.limit}, {claims.r}, {claims.h},\n"
        + "        called, Refl(), Refl(), Refl(), Refl(), Refl(), Refl(),\n"
        + "    )\n"
    )


def check_certificate(source: str, name: str = "certificate") -> str | None:
    """``None`` if the kernel accepts ``source``, otherwise the reason it gave."""
    session_module = importlib.import_module("pcc.proof.session")
    session = session_module.Session()
    try:
        session.check_source(f"pcc_bounded_int_certificates.{name}", source, f"<certificate {name}>")
    except session_module.CheckError as error:
        return str(error)
    except RecursionError:
        return f"<certificate {name}>: the checker ran out of stack"
    return None


def certify_loop(function: FuncDef, calls: list[Call]) -> bool:
    model = read_loop_model(function, calls)
    if model is None:
        return False
    return check_certificate(certificate_source(model, claims_for(model)), function.name) is None


__all__ = [
    "Claims",
    "Increment",
    "LoopModel",
    "certificate_source",
    "certificate_statement",
    "certify_loop",
    "check_certificate",
    "claims_for",
    "read_loop_model",
]
