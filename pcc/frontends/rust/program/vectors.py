"""The vector functions of `core::intrinsics::simd` and the Arm functions that `core::arch` takes from the code generator.

The code generator has no vector registers, so every function works on the elements one after another, in terms of what a
`Machine` can do. The Arm functions are those of the Arm C Language Extensions; `core::arch` names them as LLVM does.
"""
from __future__ import annotations

import re

from .layout import Scalar
from .machine import Place, Value
from .tokens import RustError, Unsupported

_BOOL = Scalar("int", 8, False, 0, 1)
_BYTE = Scalar("int", 8)


# Elements

def vector(m, type):
    """The element and the number of elements of a vector type."""
    form = m.layout(type).form
    if form[0] != "vector":
        raise RustError("internal error: a vector was expected", m.pos)
    return form[1], form[2]


def lanes(m, value):
    scalar, count = vector(m, value.type)
    place = m.in_memory(value)
    return [m.load_scalar(place, n * scalar.size, scalar) for n in range(count)]


def give(m, out, parts):
    """Store the elements of the result."""
    scalar, count = vector(m, out.type)
    if len(parts) != count:
        raise RustError("internal error: %d elements for %d" % (len(parts), count), m.pos)
    for n, part in enumerate(parts):
        m.store_scalar(out, n * scalar.size, scalar, part)


def give_one(m, out, part):
    m.store(out, Value(out.type, (part,)))


def numbers(m, value):
    """The elements of a constant vector or array of 32-bit numbers."""
    memory = value.constant
    if memory is None and value.address is not None:
        memory = getattr(value.address, "memory", None)
    if memory is None:
        raise RustError("the elements to choose must be a constant", m.pos)
    start = getattr(value.address, "offset", 0) if value.constant is None else 0
    data = bytes(memory.data[start:start + m.layout(value.type).size])
    return [int.from_bytes(data[n:n + 4], "little") for n in range(0, len(data), 4)]


def mask(m, scalar, truth):
    """All bits of the element for a true comparison."""
    return m.select(truth, m.integer((1 << scalar.bits) - 1, scalar), m.integer(0, scalar), scalar)


def is_set(m, scalar, part):
    return m.compare("!=", part, m.integer(0, scalar), scalar)


def signed(scalar, bits=None, sign=True):
    return Scalar("int", bits or scalar.bits, sign)


def clamp(m, part, wide, scalar):
    """The nearest number that the element can have, of a wider number."""
    low, high = (-(1 << scalar.bits - 1), (1 << scalar.bits - 1) - 1) if scalar.signed else (0, (1 << scalar.bits) - 1)
    every = (1 << wide.bits) - 1
    least, most = m.integer(low & every, wide), m.integer(high, wide)
    if wide.signed or low:
        part = m.select(m.compare("<", part, least, wide), least, part, wide)
    part = m.select(m.compare(">", part, most, wide), most, part, wide)
    return m.resize(part, wide, scalar)


# The functions of `core::intrinsics::simd`

_PLAIN = {"add": "+", "sub": "-", "mul": "*", "div": "/", "rem": "%", "and": "&", "or": "|", "xor": "^", "shl": "<<",
          "shr": ">>"}
_COMPARED = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
_FLOATS = {"ceil": "ceil", "floor": "floor", "round": "round", "round_ties_even": "round_ties_even", "trunc": "trunc",
           "fsqrt": "sqrt", "fma": "fma", "relaxed_fma": "fma", "fsin": "sin", "fcos": "cos", "fexp": "exp",
           "fexp2": "exp2", "flog10": "log10", "flog2": "log2", "flog": "log", "fabs": "fabs", "fmin": "minnum",
           "fmax": "maxnum"}


def run(m, name, args, values, out):
    """Do what `simd_<name>` does. It is false if there is only the body in the library."""
    handler = _SIMD.get(name)
    if handler is not None:
        handler(m, args, values, out)
        return True
    if name in _PLAIN or name in _COMPARED or name in _FLOATS or name in ("saturating_add", "saturating_sub"):
        scalar, _ = vector(m, values[0].type)
        columns = zip(*[lanes(m, v) for v in values])
        if name in _PLAIN:
            give(m, out, [m.arithmetic(_PLAIN[name], a, b, scalar) for a, b in columns])
        elif name in _COMPARED:
            wanted, _ = vector(m, out.type)
            give(m, out, [mask(m, wanted, m.compare(_COMPARED[name], a, b, scalar)) for a, b in columns])
        elif name in _FLOATS:
            give(m, out, [m.float_call(_FLOATS[name], list(c), scalar) for c in columns])
        else:
            give(m, out, [saturated(m, "+" if name.endswith("add") else "-", a, b, scalar) for a, b in columns])
        return True
    return False


def saturated(m, operator, a, b, scalar):
    """The nearest number to the exact result that the type has."""
    number, flag = m.overflowing(operator, a, b, scalar)
    most = (1 << scalar.bits) - 1
    if not scalar.signed:
        end = m.integer(most if operator == "+" else 0, scalar)
    else:  # The sign of the first number tells to which side it went.
        negative = m.compare("<", a, m.integer(0, scalar), scalar)
        end = m.select(negative, m.integer(1 << scalar.bits - 1, scalar), m.integer(most >> 1, scalar), scalar)
    return m.select(flag, end, number, scalar)


_SIMD = {}


def simd(*names):
    def add(function):
        for name in names:
            _SIMD[name] = function
        return function
    return add


def _index(m, value):
    """A constant position, as a handle for an address."""
    return m.resize(value.parts[0], m.scalar_of(value.type), m.size_scalar)


@simd("extract", "extract_dyn")
def _extract(m, args, values, out):
    scalar, _ = vector(m, values[0].type)
    place = m.in_memory(values[0])
    address = m.scaled(place.address, _index(m, values[1]), scalar.size)
    m.store(out, m.load(Place(out.type, address, None, scalar.size)))


@simd("insert", "insert_dyn")
def _insert(m, args, values, out):
    scalar, _ = vector(m, values[0].type)
    where, value = _index(m, values[1]), values[2]
    give(m, out, lanes(m, values[0]))
    m.store(Place(value.type, m.scaled(out.address, where, scalar.size), None, scalar.size), value)


@simd("shuffle")
def _shuffle(m, args, values, out):
    both = lanes(m, values[0]) + lanes(m, values[1])
    give(m, out, [both[n] for n in numbers(m, values[2])])


@simd("neg")
def _neg(m, args, values, out):
    scalar, _ = vector(m, out.type)
    zero = m.integer(0, scalar)
    give(m, out, [m.negate(a, scalar) if scalar.kind == "float" else m.arithmetic("-", zero, a, scalar)
                  for a in lanes(m, values[0])])


def convert(m, part, a, b):
    if a.kind != "float" and b.kind != "float":
        return m.resize(part, a, b)
    if a.kind != "float":
        return m.to_float(part, a, b)
    if b.kind != "float":
        return m.to_integer(part, a, b)
    return part if a.bits == b.bits else m.resize_float(part, a, b)


@simd("cast", "as", "cast_ptr", "expose_provenance", "with_exposed_provenance")
def _cast(m, args, values, out):
    (a, _), (b, _) = vector(m, values[0].type), vector(m, out.type)
    give(m, out, [convert(m, part, a, b) for part in lanes(m, values[0])])


@simd("arith_offset")
def _arith_offset(m, args, values, out):
    size = m.layout(m.layouts.field_types(values[0].type)[0].args[0].args[0]).size
    give(m, out, [m.scaled(a, b, size) for a, b in zip(lanes(m, values[0]), lanes(m, values[1]))])


def _funnel(left):
    def handler(m, args, values, out):
        scalar, _ = vector(m, out.type)
        found = []
        for a, b, shift in zip(*[lanes(m, v) for v in values]):
            plain, wide = signed(scalar, sign=False), Scalar("int", 2 * scalar.bits)
            whole = m.arithmetic("|", m.arithmetic("<<", m.resize(a, plain, wide), m.integer(scalar.bits, wide), wide),
                                 m.resize(b, plain, wide), wide)
            shift = m.resize(m.arithmetic("&", shift, m.integer(scalar.bits - 1, scalar), scalar), plain, wide)
            if left:
                shift = m.arithmetic("-", m.integer(scalar.bits, wide), shift, wide)
            found.append(m.resize(m.arithmetic(">>", whole, shift, wide), wide, scalar))
        give(m, out, found)
    return handler


_SIMD["funnel_shl"], _SIMD["funnel_shr"] = _funnel(True), _funnel(False)


def _bits(name):
    def handler(m, args, values, out):
        scalar, _ = vector(m, out.type)
        give(m, out, [m.same_bits(m.bits(name, a, scalar), scalar, scalar) for a in lanes(m, values[0])])
    return handler


for _name in ("bswap", "bitreverse", "ctlz", "ctpop", "cttz"):
    _SIMD[_name] = _bits(_name)


def fold(m, parts, step):
    """All elements as one, by pairs of neighbours."""
    while len(parts) > 1:
        parts = [step(a, b) for a, b in zip(parts[::2], parts[1::2])] + ([parts[-1]] if len(parts) % 2 else [])
    return parts[0]


def _reduce(operator):
    def handler(m, args, values, out):
        scalar, _ = vector(m, values[0].type)
        parts = lanes(m, values[0])
        if len(values) > 1:  # The order counts for floating-point numbers.
            found = values[1].parts[0]
            for part in parts:
                found = m.arithmetic(operator, found, part, scalar)
        else:
            found = fold(m, parts, lambda a, b: m.arithmetic(operator, a, b, scalar))
        give_one(m, out, found)
    return handler


for _name, _operator in (("add_ordered", "+"), ("add_unordered", "+"), ("mul_ordered", "*"), ("mul_unordered", "*"),
                         ("and", "&"), ("or", "|"), ("xor", "^")):
    _SIMD["reduce_" + _name] = _reduce(_operator)


def extreme(m, operator, a, b, scalar):
    if scalar.kind == "float":
        return m.float_call("minnum" if operator == "<" else "maxnum", [a, b], scalar)
    return m.select(m.compare(operator, a, b, scalar), a, b, scalar)


def _extreme(operator):
    def handler(m, args, values, out):
        scalar, _ = vector(m, values[0].type)
        give_one(m, out, fold(m, lanes(m, values[0]), lambda a, b: extreme(m, operator, a, b, scalar)))
    return handler


_SIMD["reduce_max"], _SIMD["reduce_min"] = _extreme(">"), _extreme("<")


def _truths(every):
    def handler(m, args, values, out):
        scalar, _ = vector(m, values[0].type)
        found = fold(m, lanes(m, values[0]), lambda a, b: m.arithmetic("&" if every else "|", a, b, scalar))
        give_one(m, out, is_set(m, scalar, found))
    return handler


_SIMD["reduce_all"], _SIMD["reduce_any"] = _truths(True), _truths(False)


def _width(count):
    return max(8, 1 << (count - 1).bit_length())


@simd("bitmask")
def _bitmask(m, args, values, out):
    scalar, count = vector(m, values[0].type)
    whole = Scalar("int", _width(count))
    parts = []
    for n, part in enumerate(lanes(m, values[0])):
        one = m.integer(1 << n, whole)
        parts.append(m.select(is_set(m, scalar, part), one, m.integer(0, whole), whole))
    found = fold(m, parts, lambda a, b: m.arithmetic("|", a, b, whole))
    if m.layout(out.type).form[0] == "scalar":
        wanted = m.scalar_of(out.type)
        give_one(m, out, m.resize(found, whole, wanted))
    else:
        m.write(out.address, whole, found, out.align)


@simd("select")
def _select(m, args, values, out):
    own, _ = vector(m, values[0].type)
    scalar, _ = vector(m, out.type)
    give(m, out, [m.select(is_set(m, own, c), a, b, scalar) for c, a, b in zip(*[lanes(m, v) for v in values])])


@simd("select_bitmask")
def _select_bitmask(m, args, values, out):
    scalar, count = vector(m, out.type)
    whole = Scalar("int", _width(count))
    if values[0].parts is not None and len(values[0].parts) == 1:
        found = m.resize(values[0].parts[0], m.scalar_of(values[0].type), whole)
    else:
        found = m.read(m.in_memory(values[0]).address, whole, 1)
    parts = []
    for n, (a, b) in enumerate(zip(lanes(m, values[1]), lanes(m, values[2]))):
        bit = m.arithmetic("&", found, m.integer(1 << n, whole), whole)
        parts.append(m.select(is_set(m, whole, bit), a, b, scalar))
    give(m, out, parts)


def _unless(m, flag, address, scalar, other):
    """The address if the flag is set, and that of a place of its own, which has `other`, if not."""
    room = m.new_memory(scalar.size, scalar.size)
    m.write(room, scalar, other, scalar.size)
    return m.select(flag, address, room, Scalar("pointer", 64))


@simd("gather")
def _gather(m, args, values, out):
    scalar, _ = vector(m, out.type)
    own, _ = vector(m, values[2].type)
    found = []
    for other, address, flag in zip(*[lanes(m, v) for v in values]):
        found.append(m.read(_unless(m, is_set(m, own, flag), address, scalar, other), scalar, scalar.size))
    give(m, out, found)


@simd("scatter")
def _scatter(m, args, values, out):
    scalar, _ = vector(m, values[0].type)
    own, _ = vector(m, values[2].type)
    for part, address, flag in zip(*[lanes(m, v) for v in values]):
        m.write(_unless(m, is_set(m, own, flag), address, scalar, part), scalar, part, scalar.size)


@simd("masked_load")
def _masked_load(m, args, values, out):
    own, _ = vector(m, values[0].type)
    scalar, _ = vector(m, out.type)
    start, found = values[1].parts[0], []
    for n, (flag, other) in enumerate(zip(lanes(m, values[0]), lanes(m, values[2]))):
        address = m.add(start, n * scalar.size)
        found.append(m.read(_unless(m, is_set(m, own, flag), address, scalar, other), scalar, 1))
    give(m, out, found)


@simd("masked_store")
def _masked_store(m, args, values, out):
    own, _ = vector(m, values[0].type)
    scalar, _ = vector(m, values[2].type)
    start = values[1].parts[0]
    for n, (flag, part) in enumerate(zip(lanes(m, values[0]), lanes(m, values[2]))):
        address = m.add(start, n * scalar.size)
        m.write(_unless(m, is_set(m, own, flag), address, scalar, part), scalar, part, 1)


# Arm's functions

_ARM = {}
_NAME = re.compile(r"llvm\.(aarch64\.neon\.|aarch64\.crypto\.|aarch64\.|)([a-z0-9_]+(?:\.sat|\.rot\d+)?)(?:\.|\Z)")


def arm(*names):
    def add(function):
        for name in names:
            _ARM[name] = function
        return function
    return add


def foreign(m, name, values, out):
    """Do what the function `llvm.<...>` does."""
    match = _NAME.match(name)
    handler = _ARM.get(match[1] + match[2]) if match else None
    if handler is None:
        raise Unsupported("the function `" + name + "`", m.pos)
    handler(m, values, out)


def _elements(m, value):
    """The elements of a vector, or a number as if it were one."""
    if value.parts is not None and len(value.parts) == 1:
        return m.scalar_of(value.type), [value.parts[0]]
    return vector(m, value.type)[0], lanes(m, value)


def _store(m, out, parts):
    if m.layout(out.type).form[0] == "vector":
        give(m, out, parts)
    else:
        give_one(m, out, parts[0])


def _wanted(m, out):
    return vector(m, out.type)[0] if m.layout(out.type).form[0] == "vector" else m.scalar_of(out.type)


def _sign(name):
    """Whether Arm's name is for signed numbers. The types say it too, but not for every function."""
    return name.startswith("s")


def _lanewise(step):
    """`step(m, a, b..., scalar)` for the elements at each position."""
    def make(name):
        def handler(m, values, out):
            own = _elements(m, values[0])[0]
            scalar = signed(own, sign=_sign(name)) if own.kind == "int" else own
            _store(m, out, [step(m, *c, scalar) for c in zip(*[_elements(m, v)[1] for v in values])])
        return handler
    return make


def _define(prefixes, name, make):
    for prefix in prefixes:
        _ARM["aarch64.neon." + prefix + name] = make(prefix + name)


def _halving(operator, more):
    def step(m, a, b, scalar):
        wide = signed(scalar, 2 * scalar.bits, scalar.signed)
        found = m.arithmetic(operator, m.resize(a, scalar, wide), m.resize(b, scalar, wide), wide)
        if more:
            found = m.arithmetic("+", found, m.integer(1, wide), wide)
        found = m.arithmetic(">>", found, m.integer(1, wide), wide)
        return m.resize(found, wide, scalar)
    return step


_define("us", "hadd", _lanewise(_halving("+", False)))
_define("us", "rhadd", _lanewise(_halving("+", True)))
_define("us", "hsub", _lanewise(_halving("-", False)))
_define("us", "qadd", _lanewise(lambda m, a, b, s: saturated(m, "+", a, b, s)))
_define("us", "qsub", _lanewise(lambda m, a, b, s: saturated(m, "-", a, b, s)))


def distance(m, a, b, scalar):
    if scalar.kind == "float":
        return m.float_call("fabs", [m.arithmetic("-", a, b, scalar)], scalar)
    return m.select(m.compare("<", a, b, scalar), m.arithmetic("-", b, a, scalar), m.arithmetic("-", a, b, scalar), scalar)


_define("usf", "abd", _lanewise(distance))


@arm("aarch64.neon.suqadd", "aarch64.neon.usqadd")
def _mixed_add(m, values, out):
    scalar, parts = _elements(m, values[0])
    others = _elements(m, values[1])[1]
    wide = Scalar("int", 128, True)
    other = signed(scalar, sign=not scalar.signed)
    _store(m, out, [clamp(m, m.arithmetic("+", m.resize(a, scalar, wide), m.resize(b, other, wide), wide), wide, scalar)
                    for a, b in zip(parts, others)])


def shifted(m, part, count, scalar, rounding, saturating):
    """A shift to the left, or to the right by a negative count, as if the number had room for it."""
    wide = Scalar("int", 128, scalar.signed)
    count = m.resize(m.resize(count, scalar, _BYTE), signed(_BYTE), signed(wide))
    whole = signed(wide)
    zero = m.integer(0, whole)
    left = m.compare(">=", count, zero, whole)
    most = m.integer(scalar.bits, whole)
    up = m.select(left, count, zero, whole)
    up = m.select(m.compare(">", up, most, whole), most, up, whole)
    limit = m.integer(scalar.bits + 1, whole)
    down = m.select(left, zero, m.arithmetic("-", zero, count, whole), whole)
    down = m.select(m.compare(">", down, limit, whole), limit, down, whole)
    part = m.resize(part, scalar, wide)
    higher = m.arithmetic("<<", part, up, wide)
    if rounding:  # Half of the last place that stays.
        half = m.arithmetic(">>", m.arithmetic("<<", m.integer(1, wide), down, wide), m.integer(1, wide), Scalar("int", 128))
        part = m.arithmetic("+", part, half, wide)
    lower = m.arithmetic(">>", part, down, wide)
    if saturating:
        return m.select(left, clamp(m, higher, wide, scalar), m.resize(lower, wide, scalar), scalar)
    return m.resize(m.select(left, higher, lower, wide), wide, scalar)


for _name, _rounding, _saturating in (("shl", False, False), ("rshl", True, False), ("qshl", False, True),
                                      ("qrshl", True, True)):
    def _step(m, a, b, scalar, rounding=_rounding, saturating=_saturating):
        return shifted(m, a, b, scalar, rounding, saturating)
    _define("us", _name, _lanewise(_step))


@arm("aarch64.neon.sqshlu")
def _shift_unsigned(m, values, out):
    scalar, parts = _elements(m, values[0])
    own, wide = signed(scalar), Scalar("int", 128, True)
    counts = _elements(m, values[1])[1]
    _store(m, out, [clamp(m, m.arithmetic("<<", m.resize(a, own, wide), m.resize(b, own, wide), wide), wide,
                          signed(scalar, sign=False)) for a, b in zip(parts, counts)])


def _narrow(half, operator=None):
    """A shift to the right into elements of half the size, for `q`, `r` and `un` in the name."""
    def make(name):
        saturating, rounding = "q" in name, "r" in name.replace("shrn", "").replace("shrun", "")

        def handler(m, values, out):
            own, parts = _elements(m, values[0])
            source, target = signed(own, sign=_sign(name)), _wanted(m, out)
            target = signed(target, sign=_sign(name) and "un" not in name)
            wide = Scalar("int", 128, source.signed)
            if half:
                counts = [m.integer(target.bits, wide)] * len(parts)
                others = _elements(m, values[1])[1]
                parts = [m.arithmetic(operator, a, b, source) for a, b in zip(parts, others)]
            elif len(values) > 1:
                of, counts = _elements(m, values[1])
                counts = [m.resize(c, of, wide) for c in counts]
                counts = counts * len(parts) if len(counts) == 1 else counts
            else:
                counts = [None] * len(parts)
            found = []
            for part, count in zip(parts, counts):
                part = m.resize(part, source, wide)
                if count is not None:
                    if rounding:
                        one = m.integer(1, wide)
                        part = m.arithmetic("+", part, m.arithmetic(
                            "<<", one, m.arithmetic("-", count, one, wide), wide), wide)
                    part = m.arithmetic(">>", part, count, wide)
                found.append(clamp(m, part, wide, target) if saturating else m.resize(part, wide, target))
            _store(m, out, found)
        return handler
    return make


_define(("u", "s"), "qxtn", _narrow(False))
_define(("s",), "qxtun", _narrow(False))
_define(("u", "s"), "qshrn", _narrow(False))
_define(("u", "s"), "qrshrn", _narrow(False))
_define(("s",), "qshrun", _narrow(False))
_define(("s",), "qrshrun", _narrow(False))
_define(("",), "rshrn", _narrow(False))
_ARM["aarch64.neon.raddhn"] = _narrow(True, "+")("raddhn")
_ARM["aarch64.neon.rsubhn"] = _narrow(True, "-")("rsubhn")


def _signs(name):
    def handler(m, values, out):
        own, parts = _elements(m, values[0])
        scalar, wide = signed(own), Scalar("int", 128, True)
        zero, found = m.integer(0, wide), []
        for part in parts:
            part = m.resize(part, scalar, wide)
            less = m.arithmetic("-", zero, part, wide)
            if "abs" in name:
                less = m.select(m.compare("<", part, zero, wide), less, part, wide)
            found.append(clamp(m, less, wide, scalar) if "q" in name else m.resize(less, wide, scalar))
        _store(m, out, found)
    return handler


for _name in ("abs", "sqabs", "sqneg"):
    _ARM["aarch64.neon." + _name] = _signs(_name)


@arm("aarch64.neon.cls")
def _leading_signs(m, values, out):
    own, parts = _elements(m, values[0])
    scalar, plain, found = signed(own), signed(own, sign=False), []
    for part in parts:
        sign = m.arithmetic(">>", part, m.integer(own.bits - 1, scalar), scalar)
        found.append(m.arithmetic("-", m.bits("ctlz", m.arithmetic("^", part, sign, scalar), plain),
                                  m.integer(1, plain), plain))
    _store(m, out, found)


def polynomial(m, a, b, scalar, wide):
    """The product of two polynomials over the numbers 0 and 1."""
    b, found, zero = m.resize(b, scalar, wide), m.integer(0, wide), m.integer(0, scalar)
    for n in range(scalar.bits):
        bit = m.arithmetic("&", a, m.integer(1 << n, scalar), scalar)
        term = m.arithmetic("<<", b, m.integer(n, wide), wide)
        found = m.arithmetic("^", found, m.select(m.compare("!=", bit, zero, scalar), term, m.integer(0, wide), wide), wide)
    return found


@arm("aarch64.neon.pmul", "aarch64.neon.pmull", "aarch64.neon.pmull64")
def _polynomials(m, values, out):
    scalar, parts = _elements(m, values[0])
    plain = signed(scalar, sign=False)
    wide = Scalar("int", 2 * scalar.bits)
    found = [polynomial(m, a, b, plain, wide) for a, b in zip(parts, _elements(m, values[1])[1])]
    wanted, _ = vector(m, out.type)
    if scalar.bits == 64:
        m.write(out.address, wide, found[0], out.align)
    else:
        give(m, out, found if wanted.bits == wide.bits else [m.resize(f, wide, plain) for f in found])


def _long_product(name):
    def handler(m, values, out):
        own, parts = _elements(m, values[0])
        scalar, wide = signed(own, sign=_sign(name)), signed(own, 2 * own.bits, _sign(name))
        found = []
        for a, b in zip(parts, _elements(m, values[1])[1]):
            a, b = m.resize(a, scalar, wide), m.resize(b, scalar, wide)
            product = m.arithmetic("*", a, b, wide)
            found.append(saturated(m, "+", product, product, wide) if "qd" in name else product)
        _store(m, out, found)
    return handler


for _name in ("smull", "umull", "sqdmull"):
    _ARM["aarch64.neon." + _name] = _long_product(_name)
_ARM["aarch64.neon.sqdmulls"] = _long_product("sqdmulls")


def _high_product(name):
    def handler(m, values, out):
        own, parts = _elements(m, values[0])
        scalar, wide = signed(own), Scalar("int", 128, True)
        rows, before = [_elements(m, v)[1] for v in values], None
        if len(rows) == 3:
            before, rows = rows[0], rows[1:]
        found = []
        for n, (a, b) in enumerate(zip(*rows)):
            whole = m.arithmetic("*", m.resize(a, scalar, wide), m.resize(b, scalar, wide), wide)
            whole = m.arithmetic("<<", whole, m.integer(1, wide), wide)
            if before is not None:
                first = m.arithmetic("<<", m.resize(before[n], scalar, wide), m.integer(own.bits, wide), wide)
                whole = m.arithmetic("-" if name.endswith("sh") else "+", first, whole, wide)
            if "rd" in name:
                whole = m.arithmetic("+", whole, m.integer(1 << own.bits - 1, wide), wide)
            found.append(clamp(m, m.arithmetic(">>", whole, m.integer(own.bits, wide), wide), wide, scalar))
        _store(m, out, found)
    return handler


for _name in ("sqdmulh", "sqrdmulh", "sqrdmlah", "sqrdmlsh"):
    _ARM["aarch64.neon." + _name] = _high_product(_name)


def _dot(first, second, columns):
    """Sums of the products of bytes: of four neighbours, or of the rows of two matrices."""
    def handler(m, values, out):
        scalar, sums = _elements(m, values[0])
        a, b = lanes(m, values[1]), lanes(m, values[2])
        x, y, found = signed(_BYTE, sign=first), signed(_BYTE, sign=second), []
        for n, total in enumerate(sums):
            base = n & ~3
            for k in range(8 if columns else 4):
                left, right = (base * 4 + 8 * (n >> 1 & 1) + k, base * 4 + 8 * (n & 1) + k) if columns else (4 * n + k,) * 2
                product = m.arithmetic("*", m.resize(a[left], x, scalar), m.resize(b[right], y, scalar), scalar)
                total = m.arithmetic("+", total, product, scalar)
            found.append(total)
        give(m, out, found)
    return handler


for _name, _first, _second in (("s", True, True), ("u", False, False), ("us", False, True)):
    _ARM["aarch64.neon." + _name + "dot"] = _dot(_first, _second, False)
    _ARM["aarch64.neon." + _name + "mmla"] = _dot(_first, _second, True)


def _pairwise(step):
    def make(name):
        def handler(m, values, out):
            own, parts = _elements(m, values[0])
            if len(values) > 1:
                parts = parts + _elements(m, values[1])[1]
            scalar = signed(own, sign=_sign(name)) if own.kind == "int" else own
            _store(m, out, [step(m, a, b, scalar) for a, b in zip(parts[::2], parts[1::2])])
        return handler
    return make


def number_extreme(m, operator, a, b, scalar):
    """Arm's greatest or least number: NaN if there is one, and 0 is greater than -0."""
    plain = Scalar("int", scalar.bits)
    x, y = m.same_bits(a, scalar, plain), m.same_bits(b, scalar, plain)
    same = m.same_bits(m.arithmetic("&" if operator == ">" else "|", x, y, plain), plain, scalar)
    found = m.select(m.compare(operator, a, b, scalar), a, b, scalar)
    found = m.select(m.compare("==", a, b, scalar), same, found, scalar)
    total = m.arithmetic("+", a, b, scalar)  # NaN if one of them is.
    return m.select(m.arithmetic("&", m.compare("==", a, a, scalar), m.compare("==", b, b, scalar), _BOOL), found, total,
                    scalar)


_define(("", "f"), "addp", _pairwise(lambda m, a, b, s: m.arithmetic("+", a, b, s)))
for _name, _operator in (("max", ">"), ("min", "<")):
    def _of_integers(m, a, b, scalar, operator=_operator):
        return extreme(m, operator, a, b, scalar)

    def _of_floats(m, a, b, scalar, operator=_operator):
        return number_extreme(m, operator, a, b, scalar)

    _define("us", _name + "p", _pairwise(_of_integers))
    _define("f", _name + "p", _pairwise(_of_floats))
    _define("f", _name + "nmp", _pairwise(_of_integers))
    _define("f", _name, _lanewise(_of_floats))


def _across(step):
    def handler(m, values, out):
        scalar, parts = _elements(m, values[0])
        give_one(m, out, fold(m, parts, lambda a, b: step(m, a, b, scalar)))
    return handler


_ARM["aarch64.neon.faddv"] = _across(lambda m, a, b, s: m.arithmetic("+", a, b, s))
for _name, _operator in (("max", ">"), ("min", "<")):
    def _of_floats(m, a, b, scalar, operator=_operator):
        return number_extreme(m, operator, a, b, scalar)

    def _of_numbers(m, a, b, scalar, operator=_operator):
        return extreme(m, operator, a, b, scalar)

    _ARM["aarch64.neon.f" + _name + "v"] = _across(_of_floats)
    _ARM["aarch64.neon.f" + _name + "nmv"] = _across(_of_numbers)


def _long_sums(name):
    def handler(m, values, out):
        own, parts = _elements(m, values[0])
        scalar, wanted = signed(own, sign=_sign(name)), _wanted(m, out)
        parts = [m.resize(p, scalar, wanted) for p in parts]
        add = lambda a, b: m.arithmetic("+", a, b, wanted)
        if name.endswith("v"):
            give_one(m, out, fold(m, parts, add))
        else:
            _store(m, out, [add(a, b) for a, b in zip(parts[::2], parts[1::2])])
    return handler


for _name in ("uaddlv", "saddlv", "uaddlp", "saddlp"):
    _ARM["aarch64.neon." + _name] = _long_sums(_name)


def _looked_up(count, extends):
    def handler(m, values, out):
        first = values[0] if extends else None
        tables, positions = values[int(extends):-1], lanes(m, values[-1])
        size = 16 * count
        room = m.new_memory(size, 16)
        for n, table in enumerate(tables):
            place = m.in_memory(table)
            m.move_memory(m.add(room, 16 * n), place.address, 16, place.align)
        plain, found = Scalar("int", 8), []
        for n, position in enumerate(positions):
            inside = m.compare("<", position, m.integer(size, plain), plain)
            where = m.select(inside, position, m.integer(0, plain), plain)
            one = m.read(m.scaled(room, m.resize(where, plain, m.size_scalar), 1), plain, 1)
            other = lanes(m, first)[n] if extends else m.integer(0, plain)
            found.append(m.select(inside, one, other, plain))
        give(m, out, found)
    return handler


for _count in range(1, 5):
    _ARM["aarch64.neon.tbl" + str(_count)] = _looked_up(_count, False)
    _ARM["aarch64.neon.tbx" + str(_count)] = _looked_up(_count, True)


@arm("aarch64.neon.vsli")
def _insert_left(m, values, out):
    scalar, parts = _elements(m, values[0])
    plain = signed(scalar, sign=False)
    count = m.resize(values[2].parts[0], m.scalar_of(values[2].type), plain)
    low = m.arithmetic("-", m.arithmetic("<<", m.integer(1, plain), count, plain), m.integer(1, plain), plain)
    _store(m, out, [m.arithmetic("|", m.arithmetic("&", a, low, plain), m.arithmetic("<<", b, count, plain), plain)
                    for a, b in zip(parts, _elements(m, values[1])[1])])


@arm("aarch64.neon.vsri")
def _insert_right(m, values, out):
    scalar, parts = _elements(m, values[0])
    plain, wide = signed(scalar, sign=False), Scalar("int", 128)
    count = m.resize(values[2].parts[0], m.scalar_of(values[2].type), wide)
    kept = m.arithmetic(">>", m.integer((1 << scalar.bits) - 1, wide), count, wide)
    high = m.arithmetic("^", m.resize(kept, wide, plain), m.integer((1 << scalar.bits) - 1, plain), plain)
    found = []
    for a, b in zip(parts, _elements(m, values[1])[1]):
        b = m.resize(m.arithmetic(">>", m.resize(b, plain, wide), count, wide), wide, plain)
        found.append(m.arithmetic("|", m.arithmetic("&", a, high, plain), b, plain))
    _store(m, out, found)


# Numbers with a fraction

def _power(m, exponent, scalar):
    """A power of two as a floating-point number."""
    from .numbers import float_bits
    exact = "%d.0" % (1 << exponent) if exponent >= 0 else None
    if exact is None:
        from fractions import Fraction
        from decimal import Decimal, localcontext
        with localcontext() as context:
            context.prec = 200
            number = Fraction(1, 1 << -exponent)
            exact = format(Decimal(number.numerator) / Decimal(number.denominator), "f")
    return m.integer(float_bits(exact, scalar.bits), scalar)


def _constant(m, value):
    """A constant argument."""
    if value.parts is not None and value.parts[0].__class__ is int:
        return value.parts[0]
    text = value.parts[0][1] if value.parts is not None else ""
    if not text.lstrip("-").isdigit():
        raise RustError("the argument must be a constant", m.pos)
    return int(text)


@arm("aarch64.neon.vcvtfxu2fp", "aarch64.neon.vcvtfxs2fp")
def _from_fixed(m, values, out):
    own, parts = _elements(m, values[0])
    wanted = _wanted(m, out)
    scale = _power(m, -_constant(m, values[1]), wanted)
    _store(m, out, [m.arithmetic("*", m.to_float(p, own, wanted), scale, wanted) for p in parts])


@arm("aarch64.neon.vcvtfp2fxu", "aarch64.neon.vcvtfp2fxs")
def _to_fixed(m, values, out):
    own, parts = _elements(m, values[0])
    scale = _power(m, _constant(m, values[1]), own)
    _store(m, out, [m.to_integer(m.arithmetic("*", p, scale, own), own, _wanted(m, out)) for p in parts])


def _rounded(how):
    def handler(m, values, out):
        own, parts = _elements(m, values[0])
        _store(m, out, [m.to_integer(m.float_call(how, [p], own) if how else p, own, _wanted(m, out)) for p in parts])
    return handler


for _name, _how in (("a", "round"), ("m", "floor"), ("n", "round_ties_even"), ("p", "ceil")):
    _ARM["aarch64.neon.fcvt" + _name + "s"] = _ARM["aarch64.neon.fcvt" + _name + "u"] = _rounded(_how)
_ARM["fptosi.sat"] = _ARM["fptoui.sat"] = _rounded(None)


@arm("roundeven", "nearbyint", "aarch64.neon.frintn")
def _nearest(m, values, out):
    own, parts = _elements(m, values[0])
    _store(m, out, [m.float_call("round_ties_even", [p], own) for p in parts])


def _compared(operator):
    def handler(m, values, out):
        own, parts = _elements(m, values[0])
        wanted, found = _wanted(m, out), []
        for a, b in zip(parts, _elements(m, values[1])[1]):
            a, b = m.float_call("fabs", [a], own), m.float_call("fabs", [b], own)
            found.append(mask(m, wanted, m.compare(operator, a, b, own)))
        _store(m, out, found)
    return handler


_ARM["aarch64.neon.facge"], _ARM["aarch64.neon.facgt"] = _compared(">="), _compared(">")


def _special(m, a, b, scalar, usual, other):
    """`usual`, but `other` for the product of 0 and infinity."""
    zero = m.integer(0, scalar)
    infinite = {16: 0x7C00, 32: 0x7F800000, 64: 0x7FF << 52}[scalar.bits]
    infinite = m.integer(infinite, scalar)
    sizes = [m.float_call("fabs", [p], scalar) for p in (a, b)]
    one = m.arithmetic("&", m.compare("==", sizes[0], zero, scalar), m.compare("==", sizes[1], infinite, scalar), _BOOL)
    two = m.arithmetic("&", m.compare("==", sizes[1], zero, scalar), m.compare("==", sizes[0], infinite, scalar), _BOOL)
    return m.select(m.arithmetic("|", one, two, _BOOL), other, usual, scalar)


def _steps(name):
    def step(m, a, b, scalar):
        product = m.arithmetic("*", a, b, scalar)
        two, half = _power(m, 1, scalar), _power(m, -1, scalar)
        if name == "fmulx":
            return _special(m, a, b, scalar, product, m.float_call("copysign", [two, _signs_of(m, a, b, scalar)], scalar))
        less = m.negate(a, scalar)
        if name == "frecps":
            return _special(m, a, b, scalar, m.float_call("fma", [less, b, two], scalar), two)
        three = m.arithmetic("+", two, _power(m, 0, scalar), scalar)
        found = m.arithmetic("*", m.float_call("fma", [less, b, three], scalar), half, scalar)
        return _special(m, a, b, scalar, found, m.arithmetic("*", three, half, scalar))
    return step


def _signs_of(m, a, b, scalar):
    """A number with the sign of the product."""
    plain = Scalar("int", scalar.bits)
    found = m.arithmetic("^", m.same_bits(a, scalar, plain), m.same_bits(b, scalar, plain), plain)
    return m.same_bits(found, plain, scalar)


for _name in ("fmulx", "frecps", "frsqrts"):
    _ARM["aarch64.neon." + _name] = _lanewise(_steps(_name))(_name)


# Several vectors in memory

def _parts(m, out):
    """The vectors in the result of a load."""
    if m.layout(out.type).form[0] == "vector":
        return [out]
    return [m.field(out, n) for n in range(len(m.layouts.field_types(out.type)))]


def _load(count, how):
    def handler(m, values, out):
        targets = _parts(m, out)
        scalar, size = vector(m, targets[0].type)
        start = values[-1].parts[0]
        if how == "lane":  # The other elements come from the arguments.
            lane, found = _index(m, values[-2]), [lanes(m, v) for v in values[:count]]
            parts = [m.read(m.add(start, k * scalar.size), scalar, 1) for k in range(count)]
            for target, own, part in zip(targets, found, parts):
                give(m, target, own)
                m.write(m.scaled(target.address, lane, scalar.size), scalar, part, scalar.size)
            return
        found = []
        for k in range(count):
            places = [k] * size if how == "all" else [k * size + n if how == "one" else n * count + k for n in range(size)]
            found.append([m.read(m.add(start, p * scalar.size), scalar, 1) for p in places])
        for target, parts in zip(targets, found):
            give(m, target, parts)
    return handler


def _save(count, how):
    def handler(m, values, out):
        scalar, size = vector(m, values[0].type)
        start = values[-1].parts[0]
        for k in range(count):
            if how == "lane":
                address = m.scaled(m.in_memory(values[k]).address, _index(m, values[-2]), scalar.size)
                m.write(m.add(start, k * scalar.size), scalar, m.read(address, scalar, scalar.size), 1)
                continue
            for n, part in enumerate(lanes(m, values[k])):
                m.write(m.add(start, (k * size + n if how == "one" else n * count + k) * scalar.size), scalar, part, 1)
    return handler


for _count in range(2, 5):
    _ARM["aarch64.neon.ld1x" + str(_count)] = _load(_count, "one")
    _ARM["aarch64.neon.st1x" + str(_count)] = _save(_count, "one")
    _ARM["aarch64.neon.ld" + str(_count)] = _load(_count, "")
    _ARM["aarch64.neon.st" + str(_count)] = _save(_count, "")
    _ARM["aarch64.neon.ld" + str(_count) + "r"] = _load(_count, "all")
    _ARM["aarch64.neon.ld" + str(_count) + "lane"] = _load(_count, "lane")
    _ARM["aarch64.neon.st" + str(_count) + "lane"] = _save(_count, "lane")


# Without vectors

@arm("prefetch", "aarch64.hint")
def _hint(m, values, out):
    """These may do nothing."""


@arm("aarch64.dmb", "aarch64.dsb", "aarch64.isb")
def _barrier(m, values, out):
    m.fence("seq_cst", True)


def _checksum(name):
    bits = {"b": 8, "h": 16, "w": 32, "x": 64}[name[-1]]
    polynomial = 0x82F63B78 if "c" in name[5:-1] else 0xEDB88320

    def handler(m, values, out):
        word = Scalar("int", 32)
        found, data = values[0].parts[0], values[1].parts[0]
        own = signed(m.scalar_of(values[1].type), sign=False)
        for start in range(0, bits, 32):
            part = data
            if start:
                part = m.arithmetic(">>", data, m.integer(start, own), own)
            part = m.resize(part, own, word)
            if bits < 32:
                part = m.arithmetic("&", part, m.integer((1 << bits) - 1, word), word)
            found = m.arithmetic("^", found, part, word)
            for _ in range(min(bits, 32)):
                low = m.compare("!=", m.arithmetic("&", found, m.integer(1, word), word), m.integer(0, word), word)
                less = m.arithmetic(">>", found, m.integer(1, word), word)
                found = m.select(low, m.arithmetic("^", less, m.integer(polynomial, word), word), less, word)
        give_one(m, out, found)
    return handler


for _name in ("crc32b", "crc32h", "crc32w", "crc32x", "crc32cb", "crc32ch", "crc32cw", "crc32cx"):
    _ARM["aarch64." + _name] = _checksum(_name)
