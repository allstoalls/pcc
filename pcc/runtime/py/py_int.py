"""pcc-Python runtime ported from the removed C file py_int.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_double, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import (
    cstr,
    free,
    load_i32,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_ptr,
    unsigned_div_i64,
    unsigned_greater_i64,
    unsigned_rem_i64,
    wrapping_mul_i64,
)


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_from_i64 = extern("py_bigint_from_i64", (c_int64,), c_ptr)
py_bigint_add = extern("py_bigint_add", (c_ptr, c_ptr), c_ptr)
py_bigint_sub = extern("py_bigint_sub", (c_ptr, c_ptr), c_ptr)
py_bigint_shl = extern("py_bigint_shl", (c_ptr, c_int64), c_ptr)
py_bigint_shr = extern("py_bigint_shr", (c_ptr, c_int64), c_ptr)
py_bigint_to_i64 = extern("py_bigint_to_i64", (c_ptr,), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)


def _load_u32(obj, offset: int) -> int:
    v: int = load_i32(obj, offset)
    if v < 0:
        v = v + 4294967296
    return v


def _copy_abs(a):
    ndigits: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    r = py_bigint_alloc(ndigits)
    if ptr_is_null(r):
        return r
    if ndigits == 0 or load_i32(a, PYINTOBJECT_SIGN_OFFSET) == 0:
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, 0)
        store_i32(r, PYINTOBJECT_NDIGITS_OFFSET, 0)
        return r
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, 1)
    i: int = 0
    while i < ndigits:
        store_i32(r, PYINTOBJECT_DIGITS_OFFSET + i * 4, load_i32(a, PYINTOBJECT_DIGITS_OFFSET + i * 4))
        i = i + 1
    return r


def _abs_cmp(a, b) -> int:
    na: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    nb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    if na != nb:
        if na < nb:
            return -1
        return 1
    i: int = na - 1
    while i >= 0:
        av: int = _load_u32(a, PYINTOBJECT_DIGITS_OFFSET + i * 4)
        bv: int = _load_u32(b, PYINTOBJECT_DIGITS_OFFSET + i * 4)
        if av != bv:
            if av < bv:
                return -1
            return 1
        i = i - 1
    return 0


def _bit_length_mag(a) -> int:
    ndigits: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    if ndigits <= 0:
        return 0
    top: int = _load_u32(a, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4)
    bits: int = (ndigits - 1) * 32
    while top > 0:
        bits = bits + 1
        top = top >> 1
    return bits


def _trim(value) -> None:
    """Drop the leading zero digits of a nonnegative integer."""
    count: int = load_i32(value, PYINTOBJECT_NDIGITS_OFFSET)
    while count > 0 and load_i32(value, PYINTOBJECT_DIGITS_OFFSET + (count - 1) * 4) == 0:
        count = count - 1
    store_i32(value, PYINTOBJECT_NDIGITS_OFFSET, count)
    store_i32(value, PYINTOBJECT_SIGN_OFFSET, 0 if count == 0 else 1)


def _store_u32(obj, offset: int, value: int) -> None:
    if value >= 2147483648:
        value = value - 4294967296
    store_i32(obj, offset, value)


def _divide_by_digit(a, divisor: int, q_out, r_out) -> int:
    """|a| divided by one 32-bit digit."""
    count: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    quotient = py_bigint_alloc(count)
    if ptr_is_null(quotient):
        return -1
    rest: int = 0
    index: int = count - 1
    while index >= 0:
        offset: int = PYINTOBJECT_DIGITS_OFFSET + index * 4
        part: int = logical_shift_left_i64(rest, 32) | _load_u32(a, offset)
        _store_u32(quotient, offset, unsigned_div_i64(part, divisor))
        rest = unsigned_rem_i64(part, divisor)
        index = index - 1
    _trim(quotient)
    remainder = py_bigint_from_i64(rest)
    if ptr_is_null(remainder):
        free(quotient)
        return -1
    store_ptr(q_out, 0, quotient)
    store_ptr(r_out, 0, remainder)
    return 0


def _quotient_digit(top: int, second: int, third: int, head: int, following: int) -> int:
    """The digit Knuth's step D3 finds for three digits of the dividend over
    the first two of the normalized divisor: right, or one too large."""
    part: int = logical_shift_left_i64(top, 32) | second
    digit: int = unsigned_div_i64(part, head)
    rest: int = unsigned_rem_i64(part, head)
    while digit > 4294967295 or unsigned_greater_i64(
            wrapping_mul_i64(digit, following), logical_shift_left_i64(rest, 32) | third):
        digit = digit - 1
        rest = rest + head
        if rest > 4294967295:
            return digit
    return digit


def _subtract_multiple(u, start: int, v, count: int, digit: int) -> int:
    """Take ``digit`` times ``v`` from the digits of ``u`` at ``start``; 1 when
    that went below zero and one ``v`` was added back."""
    carry: int = 0
    index: int = 0
    offset: int = PYINTOBJECT_DIGITS_OFFSET + start * 4
    while index < count:
        product: int = wrapping_mul_i64(digit, _load_u32(v, PYINTOBJECT_DIGITS_OFFSET + index * 4))
        left: int = _load_u32(u, offset + index * 4) - (product & 4294967295) - carry
        _store_u32(u, offset + index * 4, left & 4294967295)
        carry = logical_shift_right_i64(product, 32) - (left >> 32)
        index = index + 1
    left = _load_u32(u, offset + count * 4) - carry
    _store_u32(u, offset + count * 4, left & 4294967295)
    if left >= 0:
        return 0
    carry = 0
    index = 0
    while index < count:
        total: int = (_load_u32(u, offset + index * 4) + carry
                      + _load_u32(v, PYINTOBJECT_DIGITS_OFFSET + index * 4))
        _store_u32(u, offset + index * 4, total & 4294967295)
        carry = total >> 32
        index = index + 1
    _store_u32(u, offset + count * 4, (_load_u32(u, offset + count * 4) + carry) & 4294967295)
    return 1


def _divide_magnitudes(a, b, q_out, r_out) -> int:
    """|a| // |b| and |a| % |b| as new nonnegative integers, by Knuth's
    algorithm D over 32-bit digits; -1 when memory runs out."""
    if _abs_cmp(a, b) < 0:
        store_ptr(q_out, 0, py_bigint_alloc(0))
        store_ptr(r_out, 0, _copy_abs(a))
        if ptr_is_null(load_ptr(q_out, 0)) or ptr_is_null(load_ptr(r_out, 0)):
            free(load_ptr(q_out, 0))
            free(load_ptr(r_out, 0))
            return -1
        return 0
    n: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    if n == 1:
        return _divide_by_digit(a, _load_u32(b, PYINTOBJECT_DIGITS_OFFSET), q_out, r_out)
    m: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    shift: int = n * 32 - _bit_length_mag(b)
    v = py_bigint_alloc(n)
    u = py_bigint_alloc(m + 1)
    quotient = py_bigint_alloc(m - n + 1)
    if ptr_is_null(v) or ptr_is_null(u) or ptr_is_null(quotient):
        free(v)
        free(u)
        free(quotient)
        return -1
    _shift_digits_left(b, n, shift, v, n)
    _shift_digits_left(a, m, shift, u, m + 1)
    head: int = _load_u32(v, PYINTOBJECT_DIGITS_OFFSET + (n - 1) * 4)
    following: int = _load_u32(v, PYINTOBJECT_DIGITS_OFFSET + (n - 2) * 4)
    j: int = m - n
    while j >= 0:
        offset: int = PYINTOBJECT_DIGITS_OFFSET + (j + n) * 4
        digit: int = _quotient_digit(
            _load_u32(u, offset), _load_u32(u, offset - 4), _load_u32(u, offset - 8), head, following)
        if digit != 0:
            digit = digit - _subtract_multiple(u, j, v, n, digit)
        _store_u32(quotient, PYINTOBJECT_DIGITS_OFFSET + j * 4, digit)
        j = j - 1
    # The remainder is left in the low digits of u, still shifted.
    j = 0
    while j < n:
        low: int = _load_u32(u, PYINTOBJECT_DIGITS_OFFSET + j * 4) >> shift
        high: int = _load_u32(u, PYINTOBJECT_DIGITS_OFFSET + (j + 1) * 4)
        _store_u32(u, PYINTOBJECT_DIGITS_OFFSET + j * 4,
                   low | (logical_shift_left_i64(high, 32 - shift) & 4294967295))
        j = j + 1
    store_i32(u, PYINTOBJECT_NDIGITS_OFFSET, n)
    free(v)
    _trim(u)
    _trim(quotient)
    store_ptr(q_out, 0, quotient)
    store_ptr(r_out, 0, u)
    return 0


def _shift_digits_left(source, count: int, shift: int, out, room: int) -> None:
    """The ``count`` digits of ``source`` times 2**shift, shift < 32, in the
    ``room`` digits of ``out``."""
    carry: int = 0
    index: int = 0
    while index < room:
        digit: int = 0
        if index < count:
            digit = _load_u32(source, PYINTOBJECT_DIGITS_OFFSET + index * 4)
        total: int = logical_shift_left_i64(digit, shift) | carry
        _store_u32(out, PYINTOBJECT_DIGITS_OFFSET + index * 4, total & 4294967295)
        carry = total >> 32
        index = index + 1


@c_abi_export("py_bigint_divmod")
def py_bigint_divmod(a, b, q_out, r_out) -> int:
    if load_i32(b, PYINTOBJECT_SIGN_OFFSET) == 0:
        return -1

    parts = stack_alloc(16)
    if _divide_magnitudes(a, b, parts, ptr_add(parts, 8)) != 0:
        return -1
    q = load_ptr(parts, 0)
    r = load_ptr(parts, 8)

    sa: int = load_i32(a, PYINTOBJECT_SIGN_OFFSET)
    sb: int = load_i32(b, PYINTOBJECT_SIGN_OFFSET)
    if sa != 0:
        if sa == sb:
            store_i32(q, PYINTOBJECT_SIGN_OFFSET, 1)
        else:
            store_i32(q, PYINTOBJECT_SIGN_OFFSET, -1)
        if load_i32(q, PYINTOBJECT_NDIGITS_OFFSET) == 0:
            store_i32(q, PYINTOBJECT_SIGN_OFFSET, 0)

        if load_i32(r, PYINTOBJECT_NDIGITS_OFFSET) == 0:
            store_i32(r, PYINTOBJECT_SIGN_OFFSET, 0)
        else:
            store_i32(r, PYINTOBJECT_SIGN_OFFSET, sa)

    if sa * sb < 0 and load_i32(r, PYINTOBJECT_NDIGITS_OFFSET) > 0:
        one = py_bigint_from_i64(1)
        if ptr_is_null(one):
            free(q)
            free(r)
            return -1
        q2 = py_bigint_sub(q, one)
        free(one)
        free(q)
        if ptr_is_null(q2):
            free(r)
            return -1
        q = q2

        r2 = py_bigint_add(r, b)
        free(r)
        if ptr_is_null(r2):
            free(q)
            return -1
        r = r2

    store_ptr(q_out, 0, q)
    store_ptr(r_out, 0, r)
    return 0


@c_abi_export("py_bigint_true_divide")
def py_bigint_true_divide(a, b) -> float:
    """``a / b`` for ``b`` other than zero, rounded half to even from the exact
    quotient as CPython's long_true_divide does; raises OverflowError when no
    float is that large."""
    negative: int = 0
    if (load_i32(a, PYINTOBJECT_SIGN_OFFSET) < 0) != (load_i32(b, PYINTOBJECT_SIGN_OFFSET) < 0):
        negative = 1
    difference: int = _bit_length_mag(a) - _bit_length_mag(b)
    if load_i32(a, PYINTOBJECT_SIGN_OFFSET) == 0 or difference < -1075:
        return -0.0 if negative != 0 else 0.0
    if difference > 1024:
        return _quotient_too_large()
    # Scale the quotient to 55 or 56 bits, or fewer for a subnormal result.
    shift: int = difference - 55
    if difference < -1021:
        shift = -1021 - 55
    inexact: int = 0
    dividend = _copy_abs(a)
    if ptr_is_null(dividend):
        return _out_of_memory()
    if shift <= 0:
        scaled = py_bigint_shl(dividend, 0 - shift)
    else:
        inexact = _low_bits_nonzero(dividend, shift)
        scaled = py_bigint_shr(dividend, shift)
    free(dividend)
    if ptr_is_null(scaled):
        return _out_of_memory()
    parts = stack_alloc(16)
    status: int = _divide_magnitudes(scaled, b, parts, ptr_add(parts, 8))
    free(scaled)
    if status != 0:
        return _out_of_memory()
    bits: int = _bit_length_mag(load_ptr(parts, 0))
    value: int = py_bigint_to_i64(load_ptr(parts, 0))
    if load_i32(load_ptr(parts, 8), PYINTOBJECT_SIGN_OFFSET) != 0:
        inexact = 1
    free(load_ptr(parts, 0))
    free(load_ptr(parts, 8))
    extra: int = bits - 53
    if -1021 - shift > bits:
        extra = -1021 - shift - 53
    half: int = logical_shift_left_i64(1, extra - 1)
    value = value | inexact
    if (value & half) != 0 and (value & (3 * half - 1)) != 0:
        value = value + half
    value = value & (-2 * half)
    result: float = float(value)
    if shift + bits > 1024 or (shift + bits == 1024 and value == logical_shift_left_i64(1, bits)):
        return _quotient_too_large()
    while shift >= 32:
        result = result * 4294967296.0
        shift = shift - 32
    while shift > 0:
        result = result * 2.0
        shift = shift - 1
    while shift <= -32:
        result = result / 4294967296.0
        shift = shift + 32
    while shift < 0:
        result = result / 2.0
        shift = shift + 1
    return result * -1.0 if negative != 0 else result


def _low_bits_nonzero(value, count: int) -> int:
    index: int = 0
    while index < (count >> 5):
        if load_i32(value, PYINTOBJECT_DIGITS_OFFSET + index * 4) != 0:
            return 1
        index = index + 1
    rest: int = count & 31
    if rest != 0:
        digit: int = _load_u32(value, PYINTOBJECT_DIGITS_OFFSET + index * 4)
        if (digit & (logical_shift_left_i64(1, rest) - 1)) != 0:
            return 1
    return 0


def _quotient_too_large() -> float:
    py_raise_owned(py_exc_new(15, cstr("integer division result too large for a float")))
    return 0.0


def _out_of_memory() -> float:
    py_raise_owned(py_exc_new(19, cstr("out of memory")))
    return 0.0
