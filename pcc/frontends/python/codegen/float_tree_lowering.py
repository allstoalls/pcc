"""Arithmetic on floats without an object for each intermediate result.

``s += f * 2.0 + 1.0`` made three float objects, each in the protocol call of
its operator. An expression of ``+ - * /`` over locals and number literals
runs no code of the program while every local holds an exact float. Its value
is then one chain of machine operations behind one type test of each local,
and only the result becomes an object. With any other operand, or a zero
divisor, the general way does the whole expression. A comparison of two such
expressions needs no object at all.
"""

from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import BinOp, DynType, FloatLit, FloatType, IntLit, Name, UnaryOp
from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_FLOAT

_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_CSTR = ir.IntType(8).as_pointer()

_TREE_OPS = ("+", "-", "*", "/")
_COMPARE_OPS = ("==", "!=", "<", "<=", ">", ">=")
_MAX_NAMES = 6
_MAX_EXACT_INT = 1 << 53

_REFUSED = 0
_INT = 1
_FLOAT = 2


def _tree_kind(host, expr, names) -> int:
    """What ``expr`` is when each of its locals is a float; ``names`` gets
    the slots of these."""
    if type(expr) is FloatLit:
        return _FLOAT
    if type(expr) is IntLit:
        return _INT if -_MAX_EXACT_INT <= expr.value <= _MAX_EXACT_INT else _REFUSED
    if type(expr) is Name:
        if expr.ident not in names:
            if (len(names) >= _MAX_NAMES or not isinstance(expr.ty, (DynType, FloatType))
                    or not host._slot_call_in_place_operand(expr)):
                return _REFUSED
            names[expr.ident] = host.env[expr.ident][0]
        return _FLOAT
    if type(expr) is UnaryOp and expr.op == "-":
        kind = _tree_kind(host, expr.operand, names)
        # Of integers only a literal: ``-0`` is no negative zero.
        return kind if kind == _FLOAT or type(expr.operand) is IntLit else _REFUSED
    if type(expr) is BinOp and expr.op in _TREE_OPS:
        left = _tree_kind(host, expr.lhs, names)
        if left == _REFUSED:
            return _REFUSED
        right = _tree_kind(host, expr.rhs, names)
        # Two integers have an integer result, or a division of their own.
        if right == _REFUSED or left == _INT and right == _INT:
            return _REFUSED
        return _FLOAT
    return _REFUSED


def _names_a_float(expr) -> bool:
    """Whether the source itself says that ``expr`` is about floats."""
    if type(expr) is FloatLit:
        return True
    if type(expr) is Name:
        return isinstance(expr.ty, FloatType)
    if type(expr) is UnaryOp:
        return _names_a_float(expr.operand)
    if type(expr) is BinOp:
        return expr.op == "/" or _names_a_float(expr.lhs) or _names_a_float(expr.rhs)
    return False


def float_tree_names(host, expr):
    """The slots of the locals of ``expr`` by name when it is such an
    expression, else None."""
    if (host._float_tree_general or type(expr) is not BinOp or expr.op not in _TREE_OPS
            or host.current_function is None or not _names_a_float(expr)):
        return None
    names = {}
    if _tree_kind(host, expr, names) != _FLOAT or not names:
        return None
    return names


def float_comparison_names(host, expr):
    """The same for a comparison of two such expressions, a lone local or a
    literal among them."""
    if (host._float_tree_general or expr.op not in _COMPARE_OPS or host.current_function is None
            or not (_names_a_float(expr.lhs) or _names_a_float(expr.rhs))):
        return None
    names = {}
    left = _tree_kind(host, expr.lhs, names)
    if left == _REFUSED:
        return None
    right = _tree_kind(host, expr.rhs, names)
    if right == _REFUSED or left == _INT and right == _INT or not names:
        return None
    return names


def _emit_local_float(host, slot, slow):
    """The value of the local in ``slot``; branches to ``slow`` unless it is
    an exact float. Nothing can rebind a local before the value is read."""
    builder = host.builder
    value = builder.load(slot, name=host._fresh("float.local"))
    bits = builder.ptrtoint(value, _I64, name=host._fresh("float.local.bits"))
    odd = builder.or_(
        builder.icmp_unsigned("!=", builder.and_(bits, ir.Constant(_I64, 1)), ir.Constant(_I64, 0)),
        builder.icmp_unsigned("==", bits, ir.Constant(_I64, 0)),
        name=host._fresh("float.local.odd"),
    )
    held = host.current_function.append_basic_block(host._fresh("float.local.object"))
    builder.cbranch(odd, slow, held)
    builder.position_at_end(held)
    tag = builder.load(
        builder.bitcast(builder.gep(value, [ir.Constant(_I64, 8)]), _I32.as_pointer()),
        name=host._fresh("float.local.tag"),
    )
    exact = host.current_function.append_basic_block(host._fresh("float.local.exact"))
    builder.cbranch(
        builder.icmp_signed("==", tag, ir.Constant(_I32, PY_TYPE_FLOAT), name=host._fresh("float.local.is")),
        exact, slow,
    )
    builder.position_at_end(exact)
    return builder.load(
        builder.bitcast(builder.gep(value, [ir.Constant(_I64, 16)]), _DOUBLE.as_pointer()),
        name=host._fresh("float.local.value"),
    )


def _emit_tree(host, expr, values, slow):
    builder = host.builder
    if type(expr) is FloatLit or type(expr) is IntLit:
        return ir.Constant(_DOUBLE, float(expr.value))
    if type(expr) is Name:
        return values[expr.ident]
    if type(expr) is UnaryOp:
        if type(expr.operand) is IntLit:
            return ir.Constant(_DOUBLE, float(-expr.operand.value))
        return builder.fneg(_emit_tree(host, expr.operand, values, slow), name=host._fresh("float.neg"))
    left = _emit_tree(host, expr.lhs, values, slow)
    right = _emit_tree(host, expr.rhs, values, slow)
    if expr.op == "+":
        return builder.fadd(left, right, name=host._fresh("float.add"))
    if expr.op == "-":
        return builder.fsub(left, right, name=host._fresh("float.sub"))
    if expr.op == "*":
        return builder.fmul(left, right, name=host._fresh("float.mul"))
    divide = host.current_function.append_basic_block(host._fresh("float.divide"))
    builder.cbranch(
        builder.fcmp_ordered("==", right, ir.Constant(_DOUBLE, 0.0), name=host._fresh("float.divisor.zero")),
        slow, divide,
    )
    builder.position_at_end(divide)
    return builder.fdiv(left, right, name=host._fresh("float.div"))


def _emit_values(host, names, slow):
    values = {}
    for ident, slot in names.items():
        values[ident] = _emit_local_float(host, slot, slow)
    return values


def emit_boxed_float_tree(host, expr, names, slow, output) -> None:
    """The value of ``expr`` as an object in the empty root ``output``;
    branches to ``slow`` when a local in ``names`` holds no float or a
    divisor is zero. The error block in force releases ``output``."""
    value = _emit_tree(host, expr, _emit_values(host, names, slow), slow)
    boxed = host.builder.call(
        host.runtime["py_float_from_f64"], [value], name=host._fresh("float.result"),
    )
    host._publish_slot_call_owned(output, boxed, label="float result")
    host._guard_cpy_value_not_null(boxed)


def emit_float_comparison(host, expr, names, general):
    """The truth of a comparison as a bit; ``general`` emits it the general
    way."""
    builder = host.builder
    slow = host.current_function.append_basic_block(host._fresh("float.compare.slow"))
    join = host.current_function.append_basic_block(host._fresh("float.compare.join"))
    values = _emit_values(host, names, slow)
    left = _emit_tree(host, expr.lhs, values, slow)
    right = _emit_tree(host, expr.rhs, values, slow)
    if expr.op == "!=":
        quick = builder.fcmp_unordered("!=", left, right, name=host._fresh("float.compare"))
    else:
        quick = builder.fcmp_ordered(expr.op, left, right, name=host._fresh("float.compare"))
    quick_end = builder.block
    builder.branch(join)
    builder.position_at_end(slow)
    host._float_tree_general = True
    try:
        truth = general(expr)
    finally:
        host._float_tree_general = False
    truth_end = builder.block
    builder.branch(join)
    builder.position_at_end(join)
    result = builder.phi(ir.IntType(1), name=host._fresh("float.compare.result"))
    result.add_incoming(quick, quick_end)
    result.add_incoming(truth, truth_end)
    return result
