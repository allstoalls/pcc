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

A field or an item of a local is such an operand as well, as in ``b.x - c.x``
and ``x[i] * y[i]``, and so is one of these in turn. Where the object of the
only thread has it in its own place, reading it runs no code either, and the
value is looked at before anything can drop it, so it is not even counted
(pcc/proof/borrowed_reads.py). Everything that is read comes before the first
operation. Nothing has happened then, so the general way can begin again:
pcc/proof/float_trees.py.

Of such an expression the source often does not tell that it is about floats,
and for other values the attempt is for nothing. A place where it failed
leaves it out the next _REST times.
"""

from __future__ import annotations

from pcc.ir.compat import ir
from pcc.ir.ir import new_call_site

from pcc.frontends.python.py_ast import (
    Attr, BinOp, ClassType, DynType, FloatLit, FloatType, IntLit, IntType, ListType, Name, Subscript, TupleType, UnaryOp,
)
from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_FLOAT
from pcc.frontends.python.codegen.ownership_lowering import cell_is_owned, note_owned_cell

_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_CSTR = ir.IntType(8).as_pointer()

_TREE_OPS = ("+", "-", "*", "/")
_COMPARE_OPS = ("==", "!=", "<", "<=", ">", ">=")
_MAX_LEAVES = 8
_MAX_EXACT_INT = 1 << 53
_REST = 31

_REFUSED = 0
_INT = 1
_FLOAT = 2
# An operand by itself: a float or a small int.
_LEAF = 3


def _place(host, expr):
    """What names the place that ``expr`` reads, the same for two reads of one
    place, or None when reading it can run code of the program."""
    if type(expr) is Name:
        return expr.ident if host._slot_call_in_place_operand(expr) else None
    if type(expr) is Attr:
        place = _place(host, expr.obj) if _holds_others(host, expr.obj) else None
        return None if place is None else place + "." + expr.name
    if type(expr) is Subscript:
        if type(expr.idx) is IntLit and expr.idx.ty.name == "int" and -_MAX_EXACT_INT <= expr.idx.value <= _MAX_EXACT_INT:
            index = str(expr.idx.value)
        elif type(expr.idx) is Name and isinstance(expr.idx.ty, (DynType, IntType)):
            index = _place(host, expr.idx)
        else:
            return None
        place = _place(host, expr.obj) if index is not None and _holds_others(host, expr.obj) else None
        return None if place is None else place + "[" + index + "]"
    return None


def _holds_others(host, expr) -> bool:
    """Whether the object that ``expr`` gives may be one with fields or items."""
    if host._freestanding_module or host._runtime_port_module:
        return False
    return (isinstance(expr.ty, (DynType, ListType, TupleType))
            or isinstance(expr.ty, ClassType) and not host._is_valueclass_payload_type(expr.ty))


def _float_only(host, expr, kind, leaves) -> int:
    """``kind`` where an integer would give another answer: an ``expr`` that
    is read from its place has to be a float here."""
    if kind != _LEAF:
        return kind
    if isinstance(expr.ty, IntType):
        return _REFUSED
    leaves[_place(host, expr)] = (expr, False)
    return _FLOAT


def _tree_kind(host, expr, leaves) -> int:
    """What ``expr`` is when each place that it reads holds a float; ``leaves``
    gets these by name, and whether a small int does as well."""
    if type(expr) is FloatLit:
        return _FLOAT
    if type(expr) is IntLit:
        return _INT if -_MAX_EXACT_INT <= expr.value <= _MAX_EXACT_INT else _REFUSED
    if type(expr) is Name or type(expr) is Attr or type(expr) is Subscript:
        if not (isinstance(expr.ty, (DynType, FloatType)) or isinstance(expr.ty, IntType) and expr.ty.name == "int"):
            return _REFUSED
        place = _place(host, expr)
        if place is None or place not in leaves and len(leaves) >= _MAX_LEAVES:
            return _REFUSED
        if place not in leaves:
            leaves[place] = (expr, True)
        return _LEAF
    if type(expr) is UnaryOp and expr.op == "-":
        kind = _float_only(host, expr.operand, _tree_kind(host, expr.operand, leaves), leaves)
        # Of integers only a literal: ``-0`` is no negative zero.
        return kind if kind == _FLOAT or type(expr.operand) is IntLit else _REFUSED
    if type(expr) is BinOp and expr.op in _TREE_OPS:
        left = _tree_kind(host, expr.lhs, leaves)
        if left == _REFUSED:
            return _REFUSED
        right = _tree_kind(host, expr.rhs, leaves)
        if left == _FLOAT or right == _FLOAT:
            return _REFUSED if right == _REFUSED else _FLOAT
        if right == _REFUSED or left == _INT and right == _INT:
            return _REFUSED
        if expr.op == "/":
            # Of two integers that are doubles too, the nearest double.
            return _FLOAT
        # The sum, difference and product of two integers are integers.
        if (_float_only(host, expr.lhs, left, leaves) == _REFUSED
                or _float_only(host, expr.rhs, right, leaves) == _REFUSED):
            return _REFUSED
        return _FLOAT
    return _REFUSED


def _names_a_float(expr) -> bool:
    """Whether the source itself says that ``expr`` is about floats."""
    if type(expr) is FloatLit:
        return True
    if type(expr) is Name or type(expr) is Attr or type(expr) is Subscript:
        return isinstance(expr.ty, FloatType)
    if type(expr) is UnaryOp:
        return _names_a_float(expr.operand)
    if type(expr) is BinOp:
        return expr.op == "/" or _names_a_float(expr.lhs) or _names_a_float(expr.rhs)
    return False


def _may_be_floats(expr) -> bool:
    """Whether ``expr`` is worth an attempt without that: it has a product of
    two values, or a difference of two that are read from objects. Code about
    text, lists and positions has neither."""
    if type(expr) is UnaryOp:
        return _may_be_floats(expr.operand)
    if type(expr) is not BinOp:
        return False
    if expr.op == "*" and type(expr.lhs) is not IntLit and type(expr.rhs) is not IntLit:
        return True
    if expr.op == "-" and type(expr.lhs) in (Attr, Subscript) and type(expr.rhs) in (Attr, Subscript):
        return True
    return _may_be_floats(expr.lhs) or _may_be_floats(expr.rhs)


def _lone_product(expr) -> bool:
    """One operation on two locals: its result is an object in any case."""
    return type(expr) is BinOp and type(expr.lhs) is Name and type(expr.rhs) is Name


def float_tree_leaves(host, expr):
    """The places that ``expr`` reads, by name, when it is such an expression,
    else None."""
    if (host._float_tree_general or type(expr) is not BinOp or expr.op not in _TREE_OPS
            or host.current_function is None
            or not (_names_a_float(expr) or _may_be_floats(expr) and not _lone_product(expr))):
        return None
    leaves = {}
    if _tree_kind(host, expr, leaves) != _FLOAT or not leaves:
        return None
    return leaves


def float_comparison_leaves(host, expr):
    """The same for a comparison of two such expressions, one place or a
    literal among them."""
    if (host._float_tree_general or expr.op not in _COMPARE_OPS or host.current_function is None
            or not (_names_a_float(expr.lhs) or _names_a_float(expr.rhs)
                    or _may_be_floats(expr.lhs) or _may_be_floats(expr.rhs))):
        return None
    leaves = {}
    left = _tree_kind(host, expr.lhs, leaves)
    if left == _REFUSED:
        return None
    right = _tree_kind(host, expr.rhs, leaves)
    if right == _REFUSED or left == _INT and right == _INT or not leaves:
        return None
    return leaves


def _emit_attempt(host, sure, leaves, slow):
    """Where the attempt goes when a value is no float: to ``slow``, which
    the next times have at once. It costs next to nothing where all values are
    locals and the source is ``sure`` about floats: there it is always made."""
    if sure and all(type(expr) is Name for expr, _ in leaves.values()):
        return slow
    builder = host.builder
    rest = ir.GlobalVariable(host.module, _I32, name=host._fresh(".float.rest"))
    rest.linkage = "internal"
    rest.initializer = ir.Constant(_I32, 0)
    waiting = host.current_function.append_basic_block(host._fresh("float.waiting"))
    attempt = host.current_function.append_basic_block(host._fresh("float.attempt"))
    missed = host.current_function.append_basic_block(host._fresh("float.missed"))
    left = builder.load_atomic(rest, "monotonic", 4, name=host._fresh("float.rest.left"))
    builder.cbranch(
        builder.icmp_signed("==", left, ir.Constant(_I32, 0), name=host._fresh("float.try")), attempt, waiting,
    )
    builder.position_at_end(waiting)
    builder.store_atomic(builder.sub(left, ir.Constant(_I32, 1)), rest, "monotonic", 4)
    builder.branch(slow)
    builder.position_at_end(missed)
    builder.store_atomic(ir.Constant(_I32, _REST), rest, "monotonic", 4)
    builder.branch(slow)
    builder.position_at_end(attempt)
    return missed


def _emit_place(host, expr, held):
    """The object at the place that ``expr`` reads, without a reference, or
    NULL; ``held`` has those that were read before."""
    builder = host.builder
    if type(expr) is IntLit:
        return host._emit_int_literal_object(expr.value)
    place = _place(host, expr)
    if place in held:
        return held[place]
    if type(expr) is Name:
        found = builder.load(host.env[expr.ident][0], name=host._fresh("float.local"))
    elif type(expr) is Subscript:
        box = _emit_place(host, expr.obj, held)
        found = builder.call(
            host.runtime["pcc_item_borrow_alone"], [box, _emit_place(host, expr.idx, held)],
            name=host._fresh("float.item"),
        )
    else:
        entry, arguments = _emit_field_reference(host, expr, _emit_place(host, expr.obj, held))
        found = builder.call(host.runtime[entry + "_borrow_alone"], arguments, name=host._fresh("float.field"))
    held[place] = found
    return found


def _emit_number(host, value, small_ints, slow):
    """The number of the object ``value``; branches to ``slow`` unless it is
    an exact float, or an int of at most 2**53 if ``small_ints``. Nothing can
    drop the object before the number is read."""
    builder = host.builder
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
    if type(expr) is Name or type(expr) is Attr or type(expr) is Subscript:
        return values[_place(host, expr)]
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


def _emit_values(host, leaves, slow):
    held, values = {}, {}
    for place, (expr, small_ints) in leaves.items():
        values[place] = _emit_number(host, _emit_place(host, expr, held), small_ints, slow)
    return values


def _emit_field_reference(host, expr, owner):
    """Which runtime entries read and write the field that ``expr`` names, of
    the object ``owner``, and their first arguments."""
    index = host._declared_instance_field_read_index(expr)
    if index is not None and type(expr.obj) is Name and host._receiver_class_is_proven(expr.obj):
        return "pcc_field", [
            owner, ir.Constant(_I32, index), host.class_lowering.field_name_ptr(host.current_class, expr.name, index)]
    return "pcc_attr", [
        owner, host._attr_name_ptr(host._slot_attribute_runtime_name(expr)),
        host.builder.bitcast(new_call_site(host.module), _CSTR)]


def emit_float_place_store(host, expr, leaves, target, slow, done) -> None:
    """``target = expr`` for a field or an item whose place can be read as
    _place says; branches to ``slow`` when a value is no float, and to ``done``
    where the float that is there has taken the new value. The builder ends
    where the object that is made has to be stored the ordinary way, which is
    the result, a NEW reference."""
    builder = host.builder
    value = _emit_result(host, expr, leaves, slow)
    held = {}
    owner = _emit_place(host, target.obj, held)
    if type(target) is Subscript:
        entry, arguments = "pcc_item", [owner, _emit_place(host, target.idx, held)]
    else:
        entry, arguments = _emit_field_reference(host, target, owner)
    written = builder.call(
        host.runtime[entry + "_float_write_over"], arguments + [value], name=host._fresh("float.written"),
    )
    store = host.current_function.append_basic_block(host._fresh("float.place.store"))
    builder.cbranch(
        builder.icmp_signed("!=", written, ir.Constant(_I64, 0), name=host._fresh("float.place.same")), done, store,
    )
    builder.position_at_end(store)
    return builder.call(host.runtime["py_float_from_f64"], [value], name=host._fresh("float.place.value"))


def float_store_leaves(host, expr, target):
    """float_tree_leaves for a store to a field or an item whose place nothing
    can move while ``expr`` is computed, else None."""
    if type(target) not in (Attr, Subscript) or host._float_tree_general or _place(host, target) is None:
        return None
    return float_tree_leaves(host, expr)


def _emit_result(host, expr, leaves, slow):
    """The number of ``expr``; branches to ``slow`` when a place holds none or
    a divisor is zero."""
    slow = _emit_attempt(host, _names_a_float(expr), leaves, slow)
    return _emit_tree(host, expr, _emit_values(host, leaves, slow), slow)


def emit_boxed_float_tree(host, expr, leaves, slow, output) -> None:
    """The value of ``expr`` as an object in the empty root ``output``;
    branches to ``slow`` when a place in ``leaves`` holds no such number or a
    divisor is zero. The error block in force releases ``output``."""
    value = _emit_result(host, expr, leaves, slow)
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


def emit_float_tree_store(host, expr, leaves, slow, name, slot, span) -> None:
    """``name = expr`` for the local in ``slot``; branches to ``slow`` as
    emit_boxed_float_tree does. No object is made when the local held a float
    that nobody else has."""
    value = _emit_result(host, expr, leaves, slow)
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


def emit_float_comparison(host, expr, leaves, general):
    """The truth of a comparison as a bit; ``general`` emits it the general
    way."""
    builder = host.builder
    slow = host.current_function.append_basic_block(host._fresh("float.compare.slow"))
    join = host.current_function.append_basic_block(host._fresh("float.compare.join"))
    missed = _emit_attempt(host, _names_a_float(expr.lhs) or _names_a_float(expr.rhs), leaves, slow)
    values = _emit_values(host, leaves, missed)
    left = _emit_tree(host, expr.lhs, values, missed)
    right = _emit_tree(host, expr.rhs, values, missed)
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
