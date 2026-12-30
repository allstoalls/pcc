"""Arithmetic on floats without an object for each intermediate result.

``s += f * 2.0 + 1.0`` made three float objects, each in the protocol call of
its operator. An expression of ``+ - * /`` over locals and number literals
runs no code of the program while every local holds an exact float. Its value
is then one chain of machine operations behind one type test of each local,
and only the result becomes an object. With any other operand, or a zero
divisor, the general way does the whole expression. A comparison of two such
expressions needs no object at all.

A local may hold a small int too where the operator makes a float of it: beside
a float, like ``i`` in ``i * 0.5``, in a division and in a comparison. It is
taken as a double only when that is the same number, so nothing is rounded
that Python does not round.
"""

from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import BinOp, DynType, FloatLit, FloatType, IntLit, IntType, Name, UnaryOp
from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_FLOAT
from pcc.frontends.python.codegen.ownership_lowering import cell_is_owned, note_owned_cell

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
# A local by itself: a float or a small int.
_LOCAL = 3


def _float_only(expr, kind, names) -> int:
    """``kind`` where an integer would give another answer: a local ``expr``
    has to hold a float here."""
    if kind != _LOCAL:
        return kind
    if isinstance(expr.ty, IntType):
        return _REFUSED
    names[expr.ident] = (names[expr.ident][0], False)
    return _FLOAT


def _tree_kind(host, expr, names) -> int:
    """What ``expr`` is when each of its locals is a float; ``names`` gets
    the slots of these, and whether a small int does as well."""
    if type(expr) is FloatLit:
        return _FLOAT
    if type(expr) is IntLit:
        return _INT if -_MAX_EXACT_INT <= expr.value <= _MAX_EXACT_INT else _REFUSED
    if type(expr) is Name:
        if expr.ident not in names:
            if (len(names) >= _MAX_NAMES
                    or not (isinstance(expr.ty, (DynType, FloatType))
                            or isinstance(expr.ty, IntType) and expr.ty.name == "int")
                    or not host._slot_call_in_place_operand(expr)):
                return _REFUSED
            names[expr.ident] = (host.env[expr.ident][0], True)
        return _LOCAL
    if type(expr) is UnaryOp and expr.op == "-":
        kind = _float_only(expr.operand, _tree_kind(host, expr.operand, names), names)
        # Of integers only a literal: ``-0`` is no negative zero.
        return kind if kind == _FLOAT or type(expr.operand) is IntLit else _REFUSED
    if type(expr) is BinOp and expr.op in _TREE_OPS:
        left = _tree_kind(host, expr.lhs, names)
        if left == _REFUSED:
            return _REFUSED
        right = _tree_kind(host, expr.rhs, names)
        if left == _FLOAT or right == _FLOAT:
            return _REFUSED if right == _REFUSED else _FLOAT
        if right == _REFUSED or left == _INT and right == _INT:
            return _REFUSED
        if expr.op == "/":
            # Of two integers that are doubles too, the nearest double.
            return _FLOAT
        # The sum, difference and product of two integers are integers.
        if _float_only(expr.lhs, left, names) == _REFUSED or _float_only(expr.rhs, right, names) == _REFUSED:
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


def _emit_local_float(host, slot, small_ints, slow):
    """The value of the local in ``slot``; branches to ``slow`` unless it is
    an exact float, or an int of at most 2**53 if ``small_ints``. Nothing can
    rebind a local before the value is read."""
    builder = host.builder
    value = builder.load(slot, name=host._fresh("float.local"))
    bits = builder.ptrtoint(value, _I64, name=host._fresh("float.local.bits"))
    if small_ints:
        small = host.current_function.append_basic_block(host._fresh("float.local.small"))
        other = host.current_function.append_basic_block(host._fresh("float.local.other"))
        join = host.current_function.append_basic_block(host._fresh("float.local.join"))
        builder.cbranch(
            builder.icmp_unsigned("!=", builder.and_(bits, ir.Constant(_I64, 1)), ir.Constant(_I64, 0),
                                  name=host._fresh("float.local.tagged")),
            small, other,
        )
        builder.position_at_end(small)
        number = builder.ashr(bits, ir.Constant(_I64, 1), name=host._fresh("float.local.int"))
        same = host.current_function.append_basic_block(host._fresh("float.local.same"))
        builder.cbranch(
            builder.icmp_unsigned(
                "<=", builder.add(number, ir.Constant(_I64, _MAX_EXACT_INT), name=host._fresh("float.local.above")),
                ir.Constant(_I64, 2 * _MAX_EXACT_INT), name=host._fresh("float.local.exact.int"),
            ),
            same, slow,
        )
        builder.position_at_end(same)
        converted = builder.sitofp(number, _DOUBLE, name=host._fresh("float.local.converted"))
        builder.branch(join)
        builder.position_at_end(other)
        held = _emit_object_float(host, value, bits, slow)
        held_end = builder.block
        builder.branch(join)
        builder.position_at_end(join)
        result = builder.phi(_DOUBLE, name=host._fresh("float.local.number"))
        result.add_incoming(converted, same)
        result.add_incoming(held, held_end)
        return result
    return _emit_object_float(host, value, bits, slow)


def _emit_object_float(host, value, bits, slow):
    builder = host.builder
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
    for ident, (slot, small_ints) in names.items():
        values[ident] = _emit_local_float(host, slot, small_ints, slow)
    return values


def emit_boxed_float_tree(host, expr, names, slow, output) -> None:
    """The value of ``expr`` as an object in the empty root ``output``;
    branches to ``slow`` when a local in ``names`` holds no such number or a
    divisor is zero. The error block in force releases ``output``."""
    value = _emit_tree(host, expr, _emit_values(host, names, slow), slow)
    boxed = host.builder.call(
        host.runtime["py_float_from_f64"], [value], name=host._fresh("float.result"),
    )
    host._publish_slot_call_owned(output, boxed, label="float result")
    host._guard_cpy_value_not_null(boxed)


def _emit_owned_word(host, name, slot):
    """The owned flag of the local ``name`` in ``slot``, and its value now."""
    flag = host._ensure_owned_local_flag(name, slot)
    held = cell_is_owned(host, flag, name + ".owned.load")
    return flag, host.builder.zext(held, _I64, name=host._fresh(name + ".owned.word"))


def emit_float_tree_store(host, expr, names, slow, name, slot, span) -> None:
    """``name = expr`` for the local in ``slot``; branches to ``slow`` as
    emit_boxed_float_tree does. No object is made when the local held a float
    that nobody else has."""
    value = _emit_tree(host, expr, _emit_values(host, names, slow), slow)
    flag, owned = _emit_owned_word(host, name, slot)
    status = host.builder.call(
        host.runtime["py_float_store_local"], [host._as_gc_ptr(slot), owned, value],
        name=host._fresh("float.store"),
    )
    host._emit_post_call_err_check(span, error_status=status)
    note_owned_cell(host, flag)


def emit_float_update(host, name, slot, right, code, slow, span) -> None:
    """``name <op>= right`` by the runtime when they are floats; branches to
    ``slow`` for anything else."""
    flag, owned = _emit_owned_word(host, name, slot)
    status = host.builder.call(
        host.runtime["py_float_update_local"],
        [host._as_gc_ptr(slot), owned, right, ir.Constant(_I64, code)],
        name=host._fresh("float.update"),
    )
    updated = host.current_function.append_basic_block(host._fresh("float.update.known"))
    host.builder.cbranch(
        host.builder.icmp_signed("==", status, ir.Constant(_I64, 0), name=host._fresh("float.update.none")),
        slow, updated,
    )
    host.builder.position_at_end(updated)
    host._emit_post_call_err_check(span, error_status=status)
    note_owned_cell(host, flag)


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
