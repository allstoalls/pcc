"""The functions of `core::intrinsics`, in terms of what a `Machine` can do.

A handler gets the machine, the generic arguments, the values of the parameters and the place of the result. An
intrinsic without a handler runs the body that the library gives for that case.
"""
from __future__ import annotations

import hashlib
import re

from . import vectors
from .items import variants
from .layout import Scalar
from .machine import Place, Value
from .tokens import RustError, Unsupported
from .types import BOOL, I32, U8, UNIT, describe

_HANDLERS = {}
_FLOATS = re.compile(r"(sqrt|powi|sin|cos|pow|exp|exp2|log|log10|log2|fma|fmuladd|fabs|minnum|maxnum|copysign|floor|"
                     r"ceil|trunc|round_ties_even_|round)(f16|f32|f64|f128)\Z")
_ORDERS = {0: "monotonic", 1: "release", 2: "acquire", 3: "acq_rel", 4: "seq_cst"}


def run(machine, instance, values, out):
    """Do what an intrinsic does. It is false if there is only the body in the library."""
    name = instance.item.name
    handler = _HANDLERS.get(name)
    if handler is None:
        match = _FLOATS.match(name)
        if match:
            scalar = machine.scalar_of(values[0].type)
            part = machine.float_call(match[1].rstrip("_"), [v.parts[0] for v in values], scalar)
            machine.store(out, Value(out.type, (part,)))
            return True
        if name.startswith("atomic_"):
            _atomic(machine, name[7:], instance.args, values, out)
            return True
        if name.startswith("simd_") and vectors.run(machine, name[5:], instance.args, values, out):
            return True
        if instance.item.node.body is None:
            raise Unsupported("the intrinsic `" + name + "`", machine.pos)
        return False
    handler(machine, instance.args, values, out)
    return True


def handles(*names):
    def add(function):
        for name in names:
            _HANDLERS[name] = function
        return function
    return add


def _give(machine, out, *parts):
    machine.store(out, Value(out.type, parts))


def _truth(machine, out, flag):
    _give(machine, out, machine.integer(int(flag), machine.scalar_of(BOOL)))


# Types

@handles("catch_unwind")
def _catch_unwind(m, args, values, out):
    m.catch(values, Place(UNIT, m.dangling(1), None, 1), out)


@handles("size_of")
def _size_of(m, args, values, out):
    _give(m, out, m.size(m.layout(args[0]).size))


@handles("align_of")
def _align_of(m, args, values, out):
    _give(m, out, m.size(m.layout(args[0]).align))


def _behind(m, value):
    """The type and the metadata behind a pointer."""
    return value.type.args[0], value.parts[1] if len(value.parts) > 1 else None


@handles("size_of_val")
def _size_of_val(m, args, values, out):
    _give(m, out, m.dynamic_layout(*_behind(m, values[0]))[0])


@handles("align_of_val")
def _align_of_val(m, args, values, out):
    _give(m, out, m.dynamic_layout(*_behind(m, values[0]))[1])


@handles("vtable_size")
def _vtable_size(m, args, values, out):
    _give(m, out, m.table_entry(values[0].parts[0], 1))


@handles("vtable_align")
def _vtable_align(m, args, values, out):
    _give(m, out, m.table_entry(values[0].parts[0], 2))


@handles("needs_drop")
def _needs_drop(m, args, values, out):
    _truth(m, out, m.instances.needs_drop(args[0]))


@handles("type_name")
def _type_name(m, args, values, out):
    data = describe(args[0]).encode()
    _give(m, out, m.static_bytes(data), m.size(len(data)))


def type_number(type):
    """A number for a type that is the same in all parts of the program."""
    return hashlib.sha256(describe(type).encode()).digest()[:16]


@handles("type_id")
def _type_id(m, args, values, out):
    data = m.static_bytes(type_number(args[0]))
    m.move_memory(out.address, data, 16, 1) if out.slots is None else m.store(out, m.load(Place(out.type, data, None, 1)))


@handles("variant_count")
def _variant_count(m, args, values, out):
    _give(m, out, m.size(len(variants(args[0].item))))


@handles("offset_of")
def _offset_of(m, args, values, out):
    raise Unsupported("the intrinsic `offset_of`", m.pos)


@handles("assert_inhabited", "assert_zero_valid", "assert_mem_uninitialized_valid", "forget", "assume", "cold_path",
         "const_deallocate", "prefetch_read_data", "prefetch_write_data", "prefetch_read_instruction",
         "prefetch_write_instruction")
def _nothing(m, args, values, out):
    pass


@handles("ub_checks", "overflow_checks", "is_val_statically_known", "contract_checks")
def _no(m, args, values, out):
    _truth(m, out, False)


@handles("likely", "unlikely", "rustc_peek")
def _same(m, args, values, out):
    m.store(out, values[0])


@handles("black_box")
def _black_box(m, args, values, out):
    m.store(out, m.hidden(values[0]) if hasattr(m, "hidden") else values[0])


@handles("caller_location")
def _caller_location(m, args, values, out):
    _give(m, out, m.caller())


@handles("const_eval_select")
def _const_eval_select(m, args, values, out):
    """The first function when the program is compiled, the second when it runs."""
    packed, compiled, running = values
    function = compiled if m.evaluator is m else running
    place = m.as_place(packed) if packed.parts is not None else Place(packed.type, packed.address, None, packed.align)
    inner = [m.load(m.field(place, n)) for n in range(len(packed.type.args))]
    m.call_instance(m.instances.resolve(function.type.item, function.type.args), inner, out)


@handles("unreachable")
def _unreachable(m, args, values, out):
    m.stop(False) if hasattr(m, "stop") else m.fail("it reaches code that cannot be reached")


@handles("abort", "breakpoint")
def _abort(m, args, values, out):
    m.stop(True) if hasattr(m, "stop") else m.fail("it aborts")


# Values as others

@handles("transmute", "transmute_unchecked")
def _transmute(m, args, values, out):
    value = values[0]
    a, b = m.layout(value.type), m.layout(out.type)
    if a.size != b.size:
        raise RustError("cannot transmute between types of different sizes: `%s` (%d bytes) and `%s` (%d bytes)" % (
            describe(value.type), a.size, describe(out.type), b.size), m.pos)
    if not a.size:
        return
    if value.parts is not None and a.form[0] == b.form[0]:
        if all(x.bits == y.bits for x, y in zip(a.form[1:], b.form[1:])):
            m.store(out, Value(out.type, tuple([
                p if x.same(y) else m.same_bits(p, x, y) for p, x, y in zip(value.parts, a.form[1:], b.form[1:])])))
            return
    place = m.in_memory(value)
    if out.slots is None:
        m.move_memory(out.address, place.address, a.size, min(out.align, place.align))
    else:
        m.store(out, m.load(Place(out.type, place.address, None, place.align)))


@handles("discriminant_value")
def _discriminant_value(m, args, values, out):
    place = Place(args[0], values[0].parts[0], None, m.layout(args[0]).align)
    _give(m, out, m.discriminant(place, out.type))


@handles("read_via_copy", "volatile_load", "unaligned_volatile_load")
def _read(m, args, values, out):
    type = values[0].type.args[0]
    layout = m.layout(type)
    if layout.size:
        m.store(out, m.load(Place(type, values[0].parts[0], None, layout.align)))


@handles("write_via_move", "volatile_store", "unaligned_volatile_store", "nontemporal_store")
def _write(m, args, values, out):
    type = values[0].type.args[0]
    layout = m.layout(type)
    if layout.size:
        m.store(Place(type, values[0].parts[0], None, layout.align), values[1])


@handles("select_unpredictable")
def _select_unpredictable(m, args, values, out):
    condition, a, b = values
    form = m.layout(out.type).form
    if a.parts is not None:
        _give(m, out, *[m.select(condition.parts[0], x, y, s) for x, y, s in zip(a.parts, b.parts, form[1:])])
        return
    scalar = Scalar("pointer", 64)
    address = m.select(condition.parts[0], a.address, b.address, scalar)
    m.store(out, Value(out.type, None, address, None, a.align))


# Pointers

@handles("offset", "arith_offset")
def _offset(m, args, values, out):
    stride = m.layout(values[0].type.args[0]).size
    _give(m, out, m.scaled(values[0].parts[0], values[1].parts[0], stride))


@handles("ptr_offset_from", "ptr_offset_from_unsigned")
def _offset_from(m, args, values, out):
    stride = m.layout(args[0]).size
    a, b = (m.same_bits(v.parts[0], m.layout(v.type).form[1], m.size_scalar) for v in values)
    signed = Scalar("int", 64, True)
    distance = m.arithmetic("-", a, b, signed)
    _give(m, out, m.exact_division(distance, stride, signed) if hasattr(m, "exact_division") else m.arithmetic(
        "/", distance, m.integer(stride, signed), signed))


@handles("ptr_mask")
def _ptr_mask(m, args, values, out):
    scalar = m.layout(values[0].type).form[1]
    number = m.arithmetic("&", m.same_bits(values[0].parts[0], scalar, m.size_scalar), values[1].parts[0], m.size_scalar)
    _give(m, out, m.same_bits(number, m.size_scalar, scalar))


@handles("ptr_guaranteed_cmp")
def _ptr_guaranteed_cmp(m, args, values, out):
    """1 for equal, 0 for different, and 2 for what the compiler cannot know."""
    a, b = values[0].parts[0], values[1].parts[0]
    if m.evaluator is m and a.__class__ is not b.__class__:
        _give(m, out, 0 if 0 in (a, b) else 2)
        return
    same = m.compare("==", a, b, m.layout(values[0].type).form[1])
    _give(m, out, m.resize(same, m.scalar_of(BOOL), m.scalar_of(U8)))


@handles("aggregate_raw_ptr")
def _aggregate_raw_ptr(m, args, values, out):
    parts = list(values[0].parts)
    goal = m.layout(out.type).form
    for part, scalar in zip(values[1].parts if len(goal) > 2 else (), m.layout(values[1].type).form[1:]):
        parts.append(part if scalar.same(goal[2]) else m.same_bits(part, scalar, goal[2]))
    _give(m, out, *parts[:len(goal) - 1])


@handles("ptr_metadata")
def _ptr_metadata(m, args, values, out):
    if len(values[0].parts) > 1:
        a, b = m.layout(values[0].type).form[2], m.layout(out.type).form[1]
        part = values[0].parts[1]
        _give(m, out, part if a.same(b) else m.same_bits(part, a, b))


@handles("slice_get_unchecked")
def _slice_get_unchecked(m, args, values, out):
    stride = m.layout(out.type.args[0]).size
    _give(m, out, m.scaled(values[0].parts[0], values[1].parts[0], stride))


# Many values

def _count(m, args, count):
    size = m.layout(args[0]).size
    return m.arithmetic("*", count.parts[0], m.size(size), m.size_scalar) if size != 1 else count.parts[0]


@handles("copy_nonoverlapping")
def _copy_nonoverlapping(m, args, values, out):
    m.move_many(values[1].parts[0], values[0].parts[0], _count(m, args, values[2]), m.layout(args[0]).align, False, False)


@handles("copy")
def _copy(m, args, values, out):
    m.move_many(values[1].parts[0], values[0].parts[0], _count(m, args, values[2]), m.layout(args[0]).align, True, False)


@handles("volatile_copy_nonoverlapping_memory", "volatile_copy_memory")
def _volatile_copy(m, args, values, out):
    m.move_many(values[0].parts[0], values[1].parts[0], _count(m, args, values[2]), m.layout(args[0]).align, True, True)


@handles("write_bytes")
def _write_bytes(m, args, values, out):
    m.set_many(values[0].parts[0], values[1].parts[0], _count(m, args, values[2]), m.layout(args[0]).align, False)


@handles("volatile_set_memory")
def _volatile_set(m, args, values, out):
    m.set_many(values[0].parts[0], values[1].parts[0], _count(m, args, values[2]), m.layout(args[0]).align, True)


@handles("compare_bytes")
def _compare_bytes(m, args, values, out):
    _give(m, out, m.compare_bytes(values[0].parts[0], values[1].parts[0], values[2].parts[0]))


@handles("raw_eq")
def _raw_eq(m, args, values, out):
    size = m.layout(args[0]).size
    if not size:
        _truth(m, out, True)
        return
    order = m.compare_bytes(values[0].parts[0], values[1].parts[0], m.size(size))
    scalar = m.scalar_of(I32)
    _give(m, out, m.compare("==", order, m.integer(0, scalar), scalar))


@handles("typed_swap_nonoverlapping")
def _swap(m, args, values, out):
    layout = m.layout(args[0])
    if layout.size:
        a, b = (Place(args[0], v.parts[0], None, layout.align) for v in values)
        x, y = m.load(a), m.load(b)
        if x.parts is None:
            kept = m.new_memory(layout.size, layout.align)
            m.move_memory(kept, a.address, layout.size, layout.align)
            x = Value(args[0], None, kept, None, layout.align)
        m.store(a, y)
        m.store(b, x)


# Integers

_PLAIN = {"wrapping_add": "+", "wrapping_sub": "-", "wrapping_mul": "*", "unchecked_add": "+", "unchecked_sub": "-",
          "unchecked_mul": "*", "unchecked_div": "/", "unchecked_rem": "%", "exact_div": "/", "disjoint_bitor": "|",
          "fadd_fast": "+", "fsub_fast": "-", "fmul_fast": "*", "fdiv_fast": "/", "frem_fast": "%",
          "fadd_algebraic": "+", "fsub_algebraic": "-", "fmul_algebraic": "*", "fdiv_algebraic": "/",
          "frem_algebraic": "%", "unchecked_shl": "<<", "unchecked_shr": ">>"}


def _operator(operator):
    def handler(m, args, values, out):
        m.store(out, m.binary(operator, values[0], values[1], out.type))
    return handler


for _name, _sign in _PLAIN.items():
    _HANDLERS[_name] = _operator(_sign)


def _with_overflow(operator):
    def handler(m, args, values, out):
        scalar = m.scalar_of(values[0].type)
        number, flag = m.overflowing(operator, values[0].parts[0], values[1].parts[0], scalar)
        m.store(m.field(out, 0), Value(values[0].type, (number,)))
        m.store(m.field(out, 1), Value(BOOL, (flag,)))
    return handler


for _name, _sign in (("add_with_overflow", "+"), ("sub_with_overflow", "-"), ("mul_with_overflow", "*")):
    _HANDLERS[_name] = _with_overflow(_sign)


def _saturating(operator):
    def handler(m, args, values, out):
        _give(m, out, vectors.saturated(m, operator, values[0].parts[0], values[1].parts[0], m.scalar_of(out.type)))
    return handler


_HANDLERS["saturating_add"], _HANDLERS["saturating_sub"] = _saturating("+"), _saturating("-")


def _bits(name):
    def handler(m, args, values, out):
        scalar = m.scalar_of(values[0].type)
        found = m.bits(name, values[0].parts[0], scalar)
        if name.startswith("ct"):
            found = m.resize(found, _WIDE, m.scalar_of(out.type))
        _give(m, out, found)
    return handler


_WIDE = Scalar("int", 128)
for _name in ("ctpop", "ctlz", "cttz", "bswap", "bitreverse"):
    _HANDLERS[_name] = _bits(_name)
_HANDLERS["ctlz_nonzero"], _HANDLERS["cttz_nonzero"] = _HANDLERS["ctlz"], _HANDLERS["cttz"]


def _rotate(left):
    def handler(m, args, values, out):
        scalar = m.scalar_of(values[0].type)
        plain = Scalar("int", scalar.bits)
        part, zero = values[0].parts[0], m.integer(0, plain)
        count = m.shift_count(values[1].parts[0], m.scalar_of(values[1].type), plain)
        back = m.arithmetic("&", m.arithmetic("-", zero, count, plain), m.integer(scalar.bits - 1, plain), plain)
        a, b = (count, back) if left else (back, count)
        _give(m, out, m.arithmetic("|", m.arithmetic("<<", part, a, plain), m.arithmetic(">>", part, b, plain), plain))
    return handler


_HANDLERS["rotate_left"], _HANDLERS["rotate_right"] = _rotate(True), _rotate(False)


@handles("three_way_compare")
def _three_way_compare(m, args, values, out):
    """`Ordering` has the values -1, 0 and 1."""
    scalar, wanted = m.scalar_of(values[0].type), m.scalar_of(out.type)
    a, b = values[0].parts[0], values[1].parts[0]
    less, more = m.compare("<", a, b, scalar), m.compare(">", a, b, scalar)
    found = m.select(less, m.integer(0xFF, wanted), m.integer(0, wanted), wanted)
    _give(m, out, m.select(more, m.integer(1, wanted), found, wanted))


@handles("float_to_int_unchecked")
def _float_to_int(m, args, values, out):
    _give(m, out, m.convert(values[0].parts[0], values[0].type, out.type))


# Memory of constants

@handles("const_allocate")
def _const_allocate(m, args, values, out):
    if m.evaluator is not m:
        _give(m, out, m.same_bits(m.size(0), m.size_scalar, m.layout(out.type).form[1]))
        return
    _give(m, out, m.new_memory(values[0].parts[0], values[1].parts[0]))


@handles("const_make_global")
def _const_make_global(m, args, values, out):
    _give(m, out, values[0].parts[0])


# Atomic operations

def _atomic(m, name, args, values, out):
    orders = [_ORDERS[a.item] for a in args if a.kind == "value"]
    if name in ("fence", "singlethreadfence"):
        if m.evaluator is not m:
            m.fence(orders[0], name != "fence")
        return
    if m.evaluator is m:
        m.fail("an atomic operation")
    pointee = values[0].type.args[0]
    scalar, address = m.scalar_of(pointee), values[0].parts[0]
    if name == "load":
        _give(m, out, m.atomic_read(address, scalar, orders[0]))
    elif name == "store":
        m.atomic_write(address, scalar, values[1].parts[0], orders[0])
    elif name in ("cxchg", "cxchgweak"):
        old, done = m.atomic_exchange(address, scalar, values[1].parts[0], values[2].parts[0], *orders, name[5:] == "weak")
        m.store(m.field(out, 0), Value(pointee, (old,)))
        m.store(m.field(out, 1), Value(BOOL, (done,)))
    else:
        other = m.scalar_of(values[1].type)
        part = values[1].parts[0]
        if not other.same(scalar):
            part = m.same_bits(part, other, scalar)
        _give(m, out, m.atomic_update(name, address, scalar, part, orders[0]))


@handles("box_new")
def _box_new(m, args, values, out):
    """`Box::new` puts its argument straight into the new memory."""
    layout = m.layout(args[0])
    function = m.instances.resolve(m.lang["exchange_malloc"], ())
    inputs, output = m.instances.types(function)
    scalar = m.scalar_of(output)
    got = Place(output, None, None, 8, [(0, scalar, m.new_slot(scalar))])
    m.call_instance(function, [Value(t, (m.size(n),)) for t, n in zip(inputs, (layout.size, layout.align))], got)
    address = m.load(got).parts[0]
    if layout.size:
        m.store(Place(args[0], address, None, layout.align), values[0])
    _give(m, out, m.same_bits(address, scalar, m.scalar_of(out.type)))
