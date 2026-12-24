"""Division of heap ints: floor quotient and remainder.

Magnitudes are 32-bit limbs, the lowest first. A one-limb divisor takes one
machine division per limb of the dividend. A longer one is Knuth's algorithm
D (The Art of Computer Programming, 4.3.1): the divisor is shifted until its
top bit is set, the quotient limb is estimated from the top two limbs, and
the estimate is at most one too large once the third limb has been checked.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_double, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import (
    cstr,
    free,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    malloc,
    memcpy,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
    unsigned_div_i64,
    unsigned_greater_i64,
    wrapping_mul_i64,
)


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_shl = extern("py_bigint_shl", (c_ptr, c_int64), c_ptr)
py_bigint_shr = extern("py_bigint_shr", (c_ptr, c_int64), c_ptr)
py_bigint_to_i64 = extern("py_bigint_to_i64", (c_ptr, c_ptr), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)

_LIMB_MASK = 4294967295


def _limbs_normalized_size(limbs, n: int) -> int:
    while n > 0 and load_i32(limbs, (n - 1) * 4) == 0:
        n = n - 1
    return n


def _limb_leading_zeros(limb: int) -> int:
    zeros: int = 0
    if limb < 65536:
        zeros = 16
        limb = limb * 65536
    if limb < 16777216:
        zeros = zeros + 8
        limb = limb * 256
    if limb < 268435456:
        zeros = zeros + 4
        limb = limb * 16
    if limb < 1073741824:
        zeros = zeros + 2
        limb = limb * 4
    if limb < 2147483648:
        zeros = zeros + 1
    return zeros


def _limbs_shift_left(out, a, n: int, bits: int) -> int:
    """``out`` = ``a`` << ``bits`` (0 .. 31); returns the limb shifted out."""
    carry: int = 0
    offset: int = 0
    end: int = n * 4
    while offset < end:
        cur: int = logical_shift_left_i64(load_i32(a, offset) & _LIMB_MASK, bits) | carry
        store_i32(out, offset, cur)
        carry = cur >> 32
        offset = offset + 4
    return carry


def _limbs_shift_right(a, n: int, bits: int) -> None:
    """``a`` >>= ``bits`` (0 .. 31) in place."""
    if bits == 0:
        return
    high: int = 0
    offset: int = (n - 1) * 4
    while offset >= 0:
        cur: int = logical_shift_left_i64(high, 32) | (load_i32(a, offset) & _LIMB_MASK)
        store_i32(a, offset, cur >> bits)
        high = cur & _LIMB_MASK
        offset = offset - 4


def _limbs_div_limb(quotient, a, n: int, divisor: int) -> int:
    """``a`` divided by one limb: the remainder, and n quotient limbs unless
    ``quotient`` is NULL. ``quotient`` may be ``a``."""
    rem: int = 0
    keep: int = 1
    if ptr_is_null(quotient):
        keep = 0
    offset: int = (n - 1) * 4
    while offset >= 0:
        cur: int = logical_shift_left_i64(rem, 32) | (load_i32(a, offset) & _LIMB_MASK)
        digit: int = unsigned_div_i64(cur, divisor)
        rem = (cur - wrapping_mul_i64(digit, divisor)) & _LIMB_MASK
        if keep != 0:
            store_i32(quotient, offset, digit)
        offset = offset - 4
    return rem


def _limbs_sub_mul(u, v, n: int, factor: int) -> int:
    """``u`` -= ``v`` * ``factor`` over n limbs; returns what the limb above
    still owes."""
    carry: int = 0
    offset: int = 0
    end: int = n * 4
    pairs: int = end - 4
    while offset < pairs:
        # The loop below, for the two limbs of one word.
        two: int = load_i64(v, offset)
        old: int = load_i64(u, offset)
        low: int = wrapping_mul_i64(two & _LIMB_MASK, factor) + carry
        low_diff: int = (old & _LIMB_MASK) - (low & _LIMB_MASK)
        high: int = (wrapping_mul_i64(logical_shift_right_i64(two, 32), factor)
                     + logical_shift_right_i64(low, 32) - (low_diff >> 32))
        high_diff: int = logical_shift_right_i64(old, 32) - (high & _LIMB_MASK)
        store_i64(u, offset, (low_diff & _LIMB_MASK) | logical_shift_left_i64(high_diff, 32))
        carry = logical_shift_right_i64(high, 32) - (high_diff >> 32)
        offset = offset + 8
    while offset < end:
        product: int = wrapping_mul_i64(load_i32(v, offset) & _LIMB_MASK, factor) + carry
        diff: int = (load_i32(u, offset) & _LIMB_MASK) - (product & _LIMB_MASK)
        store_i32(u, offset, diff)
        carry = logical_shift_right_i64(product, 32) - (diff >> 32)
        offset = offset + 4
    return carry


def _limbs_add_back(u, v, n: int) -> int:
    """``u`` += ``v`` over n limbs; returns the carry."""
    carry: int = 0
    offset: int = 0
    end: int = n * 4
    while offset < end:
        total: int = (load_i32(u, offset) & _LIMB_MASK) + (load_i32(v, offset) & _LIMB_MASK) + carry
        store_i32(u, offset, total)
        carry = total >> 32
        offset = offset + 4
    return carry


def _limbs_div_long(quotient, u, v, na: int, nb: int) -> None:
    """Algorithm D on normalized operands, nb >= 2.

    ``u`` holds na + 1 limbs and ends as the remainder in its low nb limbs.
    ``v``'s top bit is set. ``quotient`` gets na - nb + 1 limbs unless NULL.
    """
    keep: int = 1
    if ptr_is_null(quotient):
        keep = 0
    top: int = load_i32(v, (nb - 1) * 4) & _LIMB_MASK
    second: int = load_i32(v, (nb - 2) * 4) & _LIMB_MASK
    j: int = na - nb
    while j >= 0:
        window = ptr_add(u, j * 4)
        head: int = load_i32(window, nb * 4) & _LIMB_MASK
        next_limb: int = load_i32(window, (nb - 1) * 4) & _LIMB_MASK
        third: int = load_i32(window, (nb - 2) * 4) & _LIMB_MASK
        digit: int = _LIMB_MASK
        rest: int = next_limb + top
        if head < top:
            # head == top would give 2**32, one more than a limb holds; its
            # estimate is 2**32 - 1 with the remainder set above.
            pair: int = logical_shift_left_i64(head, 32) | next_limb
            digit = unsigned_div_i64(pair, top)
            rest = (pair - wrapping_mul_i64(digit, top)) & _LIMB_MASK
        while rest <= _LIMB_MASK and unsigned_greater_i64(
                wrapping_mul_i64(digit, second), logical_shift_left_i64(rest, 32) | third):
            digit = digit - 1
            rest = rest + top
        if digit != 0:
            left: int = head - _limbs_sub_mul(window, v, nb, digit)
            if left < 0:
                digit = digit - 1
                left = left + _limbs_add_back(window, v, nb)
            store_i32(window, nb * 4, left)
        if keep != 0:
            store_i32(quotient, j * 4, digit)
        j = j - 1


@c_abi_export("py_limbs_rem_normalized")
def py_limbs_rem_normalized(u, v, na: int, nb: int) -> int:
    """Leave ``u`` mod ``v`` in the low nb limbs of ``u``, which holds na + 1
    limbs, the highest below ``v``'s. nb >= 2 and ``v``'s top bit is set."""
    _limbs_div_long(null(), u, v, na, nb)
    return 0


def _limbs_divmod(quotient, remainder, a, na: int, b, nb: int) -> int:
    """``a`` divided by ``b``, whose top limb is not zero, for na >= nb >= 1.

    ``quotient`` (na - nb + 1 limbs) may be NULL; ``remainder`` gets nb
    limbs. Returns -1 without memory.
    """
    if nb == 1:
        store_i32(remainder, 0, _limbs_div_limb(quotient, a, na, load_i32(b, 0) & _LIMB_MASK))
        return 0
    work = malloc((na + 1 + nb) * 4)
    if ptr_is_null(work):
        return -1
    divisor = ptr_add(work, (na + 1) * 4)
    bits: int = _limb_leading_zeros(load_i32(b, (nb - 1) * 4) & _LIMB_MASK)
    store_i32(work, na * 4, _limbs_shift_left(work, a, na, bits))
    _limbs_shift_left(divisor, b, nb, bits)
    _limbs_div_long(quotient, work, divisor, na, nb)
    _limbs_shift_right(work, nb, bits)
    memcpy(remainder, work, nb * 4)
    free(work)
    return 0


def _limbs_increment(a, n: int) -> None:
    offset: int = 0
    end: int = n * 4
    while offset < end:
        total: int = (load_i32(a, offset) & _LIMB_MASK) + 1
        store_i32(a, offset, total)
        if total <= _LIMB_MASK:
            return
        offset = offset + 4


def _limbs_reverse_sub(r, b, n: int) -> None:
    """``r`` = ``b`` - ``r`` over n limbs, for r <= b."""
    borrow: int = 0
    offset: int = 0
    end: int = n * 4
    while offset < end:
        diff: int = (load_i32(b, offset) & _LIMB_MASK) - (load_i32(r, offset) & _LIMB_MASK) + borrow
        store_i32(r, offset, diff)
        borrow = diff >> 32
        offset = offset + 4


def _set_size_and_sign(value, n: int, sign: int) -> None:
    n = _limbs_normalized_size(ptr_add(value, PYINTOBJECT_DIGITS_OFFSET), n)
    store_i32(value, PYINTOBJECT_NDIGITS_OFFSET, n)
    if n == 0:
        sign = 0
    store_i32(value, PYINTOBJECT_SIGN_OFFSET, sign)


@c_abi_export("py_bigint_divmod")
def py_bigint_divmod(a, b, q_out, r_out) -> int:
    """Store ``a // b`` and ``a % b`` as new heap ints through ``q_out`` and
    ``r_out``. Either may be NULL, and that result is not built. Returns -1
    for a zero divisor or without memory, storing nothing."""
    sign_a: int = load_i32(a, PYINTOBJECT_SIGN_OFFSET)
    sign_b: int = load_i32(b, PYINTOBJECT_SIGN_OFFSET)
    if sign_b == 0:
        return -1
    na: int = 0
    if sign_a != 0:
        na = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    nb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    want_q: int = 1
    if ptr_is_null(q_out):
        want_q = 0
    nq: int = 0
    if na >= nb:
        nq = na - nb + 1
    q = null()
    q_limbs = null()
    if want_q != 0:
        # One more limb for the step to the floor.
        q = py_bigint_alloc(nq + 1)
        if ptr_is_null(q):
            return -1
        q_limbs = ptr_add(q, PYINTOBJECT_DIGITS_OFFSET)
    r = py_bigint_alloc(nb)
    if ptr_is_null(r):
        free(q)
        return -1
    r_limbs = ptr_add(r, PYINTOBJECT_DIGITS_OFFSET)
    a_limbs = ptr_add(a, PYINTOBJECT_DIGITS_OFFSET)
    b_limbs = ptr_add(b, PYINTOBJECT_DIGITS_OFFSET)
    if nq == 0:
        memcpy(r_limbs, a_limbs, na * 4)
    elif _limbs_divmod(q_limbs, r_limbs, a_limbs, na, b_limbs, nb) != 0:
        free(q)
        free(r)
        return -1
    if sign_a + sign_b == 0 and _limbs_normalized_size(r_limbs, nb) != 0:
        # Signs differ: the floor is one further from zero and the remainder
        # takes the divisor's sign.
        _limbs_reverse_sub(r_limbs, b_limbs, nb)
        if want_q != 0:
            _limbs_increment(q_limbs, nq + 1)
    if want_q != 0:
        _set_size_and_sign(q, nq + 1, 1 if sign_a == sign_b else -1)
        store_ptr(q_out, 0, q)
    if ptr_is_null(r_out):
        free(r)
    else:
        _set_size_and_sign(r, nb, sign_b)
        store_ptr(r_out, 0, r)
    return 0


def _bit_length_mag(a) -> int:
    n: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    if n <= 0:
        return 0
    top: int = load_i32(a, PYINTOBJECT_DIGITS_OFFSET + (n - 1) * 4) & _LIMB_MASK
    return n * 32 - _limb_leading_zeros(top)


def _copy_with_sign(a, sign: int):
    n: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    result = py_bigint_alloc(n)
    if ptr_is_null(result):
        return result
    memcpy(ptr_add(result, PYINTOBJECT_DIGITS_OFFSET), ptr_add(a, PYINTOBJECT_DIGITS_OFFSET), n * 4)
    _set_size_and_sign(result, n, sign)
    return result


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
    # With the divisor's sign the quotient is the one of the magnitudes.
    dividend = _copy_with_sign(a, load_i32(b, PYINTOBJECT_SIGN_OFFSET))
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
    status: int = py_bigint_divmod(scaled, b, parts, ptr_add(parts, 8))
    free(scaled)
    if status != 0:
        return _out_of_memory()
    bits: int = _bit_length_mag(load_ptr(parts, 0))
    # The scaled quotient has at most 56 bits (fewer for a subnormal),
    # so it fits i64. The ABI still requires its optional overflow slot.
    value: int = py_bigint_to_i64(load_ptr(parts, 0), null())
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
        digit: int = load_i32(value, PYINTOBJECT_DIGITS_OFFSET + index * 4) & _LIMB_MASK
        if (digit & (logical_shift_left_i64(1, rest) - 1)) != 0:
            return 1
    return 0


def _quotient_too_large() -> float:
    py_raise_owned(py_exc_new(15, cstr("integer division result too large for a float")))
    return 0.0


def _out_of_memory() -> float:
    py_raise_owned(py_exc_new(19, cstr("out of memory")))
    return 0.0
