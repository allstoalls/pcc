"""Integers of 64 bits, for languages whose machine integer needs all of them.

A wide integer is an ordinary integer word when it fits in 63 bits and a box
with the machine word when it does not. The choice is unique, so an integer
word never equals a box. The usual case is tested and done where it stands.
A function does the rest. Every result wraps to 64 bits.
"""
from pcc.ir.compat import ir
from pcc.ir.managed import I64, word

from .primitives import condition, operation
from .runtime import WIDE

TWICE = ir.IntType(128)


def _join(builder, test, usual, other):
    """The value of `usual` or `other`, which are emitted into blocks of their own."""
    function = builder.function
    yes, no, done = (function.append_basic_block(name) for name in ("small", "wide", "number"))
    builder.cbranch(test, yes, no)
    ends = []
    for block, emit in ((yes, usual), (no, other)):
        builder.position_at_end(block)
        value = emit()
        ends.append((value, builder.block))
        builder.branch(done)
    builder.position_at_end(done)
    result = builder.phi(ends[0][0].type)
    for value, block in ends:
        result.add_incoming(value, block)
    return result


def _is_zero(builder, value):
    return builder.icmp_unsigned("==", value, word(0))


def _odd(builder, *values):
    """Whether all values are integer words."""
    both = values[0]
    for value in values[1:]:
        both = builder.and_(both, value)
    return builder.icmp_unsigned("!=", builder.and_(both, word(1)), word(0))


def read(runtime, builder, value):
    """The machine word."""
    def emit(function, b):
        value, = function.args
        boxed = runtime.when(function, b, _odd(b, value))
        b.ret(runtime.native(b, value))
        b.position_at_end(boxed)
        b.ret(runtime.raw_word(b, value, 0))
    return builder.call(runtime.helper("wide_read", I64, [I64], emit), [value])


def box(runtime, builder, number):
    """The value of a machine word."""
    def emit(function, b):
        number, = function.args
        small = runtime.integer(b, number)
        large = runtime.when(function, b, b.icmp_signed("==", runtime.native(b, small), number))
        b.ret(small)
        b.position_at_end(large)
        b.ret(runtime.make(b, WIDE, (), (number,)))
    return builder.call(runtime.helper("wide_box", I64, [I64], emit), [number])


def _general(runtime, builder, name, compute, values):
    """Any operands: `compute` gives a machine word from machine words."""
    def emit(function, b):
        b.ret(box(runtime, b, compute(function, b, *(read(runtime, b, item) for item in function.args))))
    return builder.call(runtime.helper(name, I64, [I64] * len(values), emit), list(values))


@operation("wide_add", "bb")
def _add(runtime, builder, left, right):
    total = builder.add(builder.sub(left, word(1)), right)
    overflow = builder.lshr(builder.and_(builder.xor(left, total), builder.xor(right, total)), word(63))
    odd = builder.and_(builder.and_(left, right), word(1))
    return _join(builder, builder.icmp_unsigned(">", odd, overflow), lambda: total, lambda: _general(
        runtime, builder, "wide_add", lambda function, b, left, right: b.add(left, right), (left, right)))


@operation("wide_subtract", "bb")
def _subtract(runtime, builder, left, right):
    total = builder.add(builder.sub(left, right), word(1))
    overflow = builder.lshr(builder.and_(builder.xor(left, right), builder.xor(left, total)), word(63))
    odd = builder.and_(builder.and_(left, right), word(1))
    return _join(builder, builder.icmp_unsigned(">", odd, overflow), lambda: total, lambda: _general(
        runtime, builder, "wide_subtract", lambda function, b, left, right: b.sub(left, right), (left, right)))


@operation("wide_multiply", "bb")
def _multiply(runtime, builder, left, right):
    """Factors of 31 bits are the usual case, as their product always fits."""
    first, second = runtime.native(builder, left), runtime.native(builder, right)
    limit = word(1 << 30)
    range_ = builder.or_(builder.add(first, limit), builder.add(second, limit))
    odd = builder.and_(builder.and_(left, right), word(1))
    test = builder.icmp_unsigned("==", builder.or_(builder.lshr(range_, word(31)), builder.xor(odd, word(1))), word(0))
    return _join(builder, test, lambda: runtime.integer(builder, builder.mul(first, second)), lambda: _general(
        runtime, builder, "wide_multiply", lambda function, b, left, right: b.mul(left, right), (left, right)))


def _division(name, method, unsigned, by_minus_one):
    def compute(function, b, left, right):
        if unsigned:
            return getattr(b, method)(left, right)
        other = function.append_basic_block("by_minus_one")
        divide, done = function.append_basic_block("divide"), function.append_basic_block("divided")
        b.cbranch(b.icmp_signed("==", right, word(-1)), other, divide)
        b.position_at_end(divide)
        result = getattr(b, method)(left, right)
        b.branch(done)
        b.position_at_end(other)
        special = by_minus_one(b, left)
        b.branch(done)
        b.position_at_end(done)
        joined = b.phi(I64)
        joined.add_incoming(result, divide)
        joined.add_incoming(special, other)
        return joined

    @operation(name, "bb")
    def emit(runtime, builder, left, right):
        """The divisor must not be zero. The least number divided by -1 wraps."""
        # Signed and unsigned agree on numbers that are not negative.
        signs = builder.lshr(builder.or_(left, right), word(63))
        odd = builder.and_(builder.and_(left, right), word(1))
        return _join(
            builder, builder.icmp_unsigned(">", odd, signs),
            lambda: runtime.integer(builder, getattr(builder, "sdiv" if method in ("sdiv", "udiv") else "srem")(
                runtime.native(builder, left), runtime.native(builder, right))),
            lambda: _general(runtime, builder, name, compute, (left, right)))


_division("wide_quotient", "sdiv", False, lambda b, left: b.sub(word(0), left))
_division("wide_remainder", "srem", False, lambda b, left: word(0))
_division("wide_quotient_unsigned", "udiv", True, None)
_division("wide_remainder_unsigned", "urem", True, None)


def _high_product(name, extend):
    @operation(name, "bb")
    def emit(runtime, builder, left, right):
        """The upper 64 bits of the product, which has 128."""
        def compute(function, b, left, right):
            product = b.mul(getattr(b, extend)(left, TWICE), getattr(b, extend)(right, TWICE))
            return b.trunc(b.lshr(product, ir.Constant(TWICE, 64)), I64)
        return _general(runtime, builder, name, compute, (left, right))


_high_product("wide_high_product", "sext")
_high_product("wide_high_product_unsigned", "zext")


def _bitwise(name, method, usual):
    @operation(name, "bb")
    def emit(runtime, builder, left, right):
        return _join(builder, _odd(builder, left, right), lambda: usual(builder, left, right), lambda: _general(
            runtime, builder, name, lambda function, b, left, right: getattr(b, method)(left, right), (left, right)))


_bitwise("wide_and", "and_", lambda b, left, right: b.and_(left, right))
_bitwise("wide_or", "or_", lambda b, left, right: b.or_(left, right))
_bitwise("wide_xor", "xor", lambda b, left, right: b.or_(b.xor(left, right), word(1)))


@operation("wide_shift_left", "bi")
def _shift_left(runtime, builder, left, right):
    """The count must be from 0 to 63."""
    count = runtime.native(builder, right)
    doubled = builder.sub(left, word(1))
    shifted = builder.shl(doubled, count)
    lost = builder.xor(builder.ashr(shifted, count), doubled)
    test = _is_zero(builder, builder.or_(lost, builder.xor(builder.and_(left, word(1)), word(1))))
    return _join(builder, test, lambda: builder.or_(shifted, word(1)), lambda: _general(
        runtime, builder, "wide_shift_left", lambda function, b, left, right: b.shl(left, right), (left, right)))


@operation("wide_shift_right", "bi")
def _shift_right(runtime, builder, left, right):
    count = runtime.native(builder, right)
    return _join(builder, _odd(builder, left), lambda: builder.or_(builder.ashr(left, count), word(1)), lambda: _general(
        runtime, builder, "wide_shift_right", lambda function, b, left, right: b.ashr(left, right), (left, right)))


@operation("wide_shift_right_logical", "bi")
def _shift_right_logical(runtime, builder, left, right):
    count = runtime.native(builder, right)
    test = builder.icmp_unsigned(">", builder.and_(left, word(1)), builder.lshr(left, word(63)))
    return _join(builder, test, lambda: builder.or_(builder.lshr(left, count), word(1)), lambda: _general(
        runtime, builder, "wide_shift_right_logical", lambda function, b, left, right: b.lshr(left, right), (left, right)))


def _comparison(name, symbol, unsigned=False):
    @condition(name, "bb")
    def emit(runtime, builder, left, right):
        def compare(b, left, right):
            return (b.icmp_unsigned if unsigned else b.icmp_signed)(symbol, left, right)

        def body(function, b):
            b.ret(b.zext(compare(b, *(read(runtime, b, item) for item in function.args)), I64))
        # The words of small numbers have the same order as the numbers, signed and unsigned.
        return _join(builder, _odd(builder, left, right), lambda: compare(builder, left, right), lambda: builder.icmp_unsigned(
            "!=", builder.call(runtime.helper(name, I64, [I64, I64], body), [left, right]), word(0)))


for _name, _symbol in (("wide_equal", "=="), ("wide_not_equal", "!="), ("wide_less", "<"), ("wide_less_equal", "<=")):
    _comparison(_name, _symbol)
_comparison("wide_below", "<", unsigned=True)
_comparison("wide_below_equal", "<=", unsigned=True)


def _ones(function, b, value):
    """The number of ones in a machine word."""
    pairs = b.sub(value, b.and_(b.lshr(value, word(1)), word(0x5555555555555555)))
    fours = b.add(b.and_(pairs, word(0x3333333333333333)), b.and_(b.lshr(pairs, word(2)), word(0x3333333333333333)))
    bytes_ = b.and_(b.add(fours, b.lshr(fours, word(4))), word(0x0F0F0F0F0F0F0F0F))
    return b.lshr(b.mul(bytes_, word(0x0101010101010101)), word(56))


def _leading(function, b, value):
    for count in (1, 2, 4, 8, 16, 32):
        value = b.or_(value, b.lshr(value, word(count)))
    return b.sub(word(64), _ones(function, b, value))


def _trailing(function, b, value):
    lowest = b.and_(value, b.sub(word(0), value))
    return _ones(function, b, b.sub(lowest, word(1)))


def _count(name, compute):
    @operation(name, "b", "i")
    def emit(runtime, builder, value):
        return _general(runtime, builder, name, compute, (value,))


_count("wide_ones", _ones)
_count("wide_leading_zeros", _leading)
_count("wide_trailing_zeros", _trailing)


@operation("float_of_wide", "b")
def _float_of_wide(runtime, builder, value):
    return runtime.float_box(builder, builder.sitofp(read(runtime, builder, value), ir.DoubleType()))


@operation("wide_of_float", "b")
def _wide_of_float(runtime, builder, value):
    """Toward zero. The value must fit."""
    return box(runtime, builder, builder.fptosi(runtime.float_value(builder, value), I64))


@operation("wide_join", "ii")
def _wide_join(runtime, builder, high, low):
    """The number high * 2^32 + low, for constants of a program."""
    return box(runtime, builder, builder.or_(builder.shl(runtime.native(builder, high), word(32)), runtime.native(builder, low)))
