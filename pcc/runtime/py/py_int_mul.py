"""Magnitude multiplication of heap ints.

A heap int holds its magnitude as 32-bit limbs, the lowest first. One limb
product plus two limbs fits 64 bits exactly, so each step is one machine
multiply read as an unsigned word. From _KARATSUBA_LIMBS on, both operands
split in halves and three half-size products replace four.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import (
    free,
    load_i32,
    load_i64,
    logical_shift_left_i64,
    logical_shift_right_i64,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i32,
    store_i64,
    wrapping_mul_i64,
)


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)

_LIMB_MASK = 4294967295
_KARATSUBA_LIMBS = 48


def _limbs_mul_add(out, a, na: int, factor: int) -> int:
    """Add ``a`` * ``factor`` to ``out`` and return the limb carried out."""
    carry: int = 0
    offset: int = 0
    end: int = na * 4
    pairs: int = end - 4
    while offset < pairs:
        # The loop below, for the two limbs of one word.
        two: int = load_i64(a, offset)
        old: int = load_i64(out, offset)
        low: int = wrapping_mul_i64(two & _LIMB_MASK, factor) + (old & _LIMB_MASK) + carry
        high: int = (wrapping_mul_i64(logical_shift_right_i64(two, 32), factor)
                     + logical_shift_right_i64(old, 32) + logical_shift_right_i64(low, 32))
        store_i64(out, offset, (low & _LIMB_MASK) | logical_shift_left_i64(high, 32))
        carry = logical_shift_right_i64(high, 32)
        offset = offset + 8
    while offset < end:
        # (2**32 - 1)**2 + 2 * (2**32 - 1) == 2**64 - 1: the sum of the
        # product, the limb and the carry never leaves an unsigned word.
        total: int = (wrapping_mul_i64(load_i32(a, offset) & _LIMB_MASK, factor)
                      + (load_i32(out, offset) & _LIMB_MASK) + carry)
        store_i32(out, offset, total)
        carry = logical_shift_right_i64(total, 32)
        offset = offset + 4
    return carry


def _limbs_mul_schoolbook(out, a, na: int, b, nb: int) -> None:
    """``out`` (na + nb limbs) = ``a`` * ``b``."""
    memset(out, 0, (na + nb) * 4)
    i: int = 0
    while i < nb:
        factor: int = load_i32(b, i * 4) & _LIMB_MASK
        if factor != 0:
            store_i32(out, (i + na) * 4, _limbs_mul_add(ptr_add(out, i * 4), a, na, factor))
        i = i + 1


def _limbs_square_schoolbook(out, a, n: int) -> None:
    """``out`` (2 * n limbs) = ``a`` squared: each cross product once."""
    memset(out, 0, n * 8)
    i: int = 0
    while i < n - 1:
        factor: int = load_i32(a, i * 4) & _LIMB_MASK
        if factor != 0:
            store_i32(out, (i + n) * 4, _limbs_mul_add(
                ptr_add(out, (2 * i + 1) * 4), ptr_add(a, (i + 1) * 4), n - 1 - i, factor))
        i = i + 1
    # Double the cross products and add the squares on the diagonal.
    carry: int = 0
    shifted: int = 0
    i = 0
    while i < n:
        limb: int = load_i32(a, i * 4) & _LIMB_MASK
        square: int = wrapping_mul_i64(limb, limb)
        cross: int = load_i32(out, i * 8) & _LIMB_MASK
        low: int = ((cross * 2) & _LIMB_MASK) + shifted + (square & _LIMB_MASK) + carry
        store_i32(out, i * 8, low)
        shifted = cross >> 31
        cross = load_i32(out, i * 8 + 4) & _LIMB_MASK
        high: int = (((cross * 2) & _LIMB_MASK) + shifted
                     + logical_shift_right_i64(square, 32) + (low >> 32))
        store_i32(out, i * 8 + 4, high)
        shifted = cross >> 31
        carry = high >> 32
        i = i + 1


def _limbs_abs_diff(out, a, na: int, b, nb: int) -> int:
    """``out`` (na limbs) = |a - b| for na >= nb; 1 when b was larger."""
    borrow: int = 0
    i: int = 0
    while i < na:
        diff: int = (load_i32(a, i * 4) & _LIMB_MASK) + borrow
        if i < nb:
            diff = diff - (load_i32(b, i * 4) & _LIMB_MASK)
        store_i32(out, i * 4, diff)
        borrow = diff >> 32
        i = i + 1
    if borrow == 0:
        return 0
    carry: int = 1
    i = 0
    while i < na:
        flipped: int = (_LIMB_MASK - (load_i32(out, i * 4) & _LIMB_MASK)) + carry
        store_i32(out, i * 4, flipped)
        carry = flipped >> 32
        i = i + 1
    return 1


def _limbs_mul_equal(out, a, b, n: int, scratch) -> None:
    """``out`` (2 * n limbs) = ``a`` * ``b`` of n limbs each.

    Karatsuba with halves of m and n - m <= m limbs: the middle term is
    a0*b0 + a1*b1 - (a0 - a1)*(b0 - b1). ``scratch`` has the room
    _karatsuba_scratch_limbs says.
    """
    same: int = ptr_eq(a, b)
    if n < _KARATSUBA_LIMBS:
        if same != 0:
            _limbs_square_schoolbook(out, a, n)
        else:
            _limbs_mul_schoolbook(out, a, n, b, n)
        return
    m: int = (n + 1) >> 1
    top: int = n - m
    a1 = ptr_add(a, m * 4)
    b1 = ptr_add(b, m * 4)
    deeper = ptr_add(scratch, m * 16)
    da = scratch
    db = scratch
    middle = ptr_add(scratch, m * 8)
    negative: int = _limbs_abs_diff(da, a, m, a1, top)
    if same != 0:
        negative = 0
    else:
        db = ptr_add(scratch, m * 4)
        negative = negative ^ _limbs_abs_diff(db, b, m, b1, top)
    _limbs_mul_equal(middle, da, db, m, deeper)
    high = ptr_add(out, m * 8)
    _limbs_mul_equal(out, a, b, m, deeper)
    _limbs_mul_equal(high, a1, b1, top, deeper)
    carry: int = 0
    i: int = 0
    while i < m * 2:
        total: int = (load_i32(out, i * 4) & _LIMB_MASK) + carry
        if i < top * 2:
            total = total + (load_i32(high, i * 4) & _LIMB_MASK)
        product: int = load_i32(middle, i * 4) & _LIMB_MASK
        if negative != 0:
            total = total + product
        else:
            total = total - product
        store_i32(middle, i * 4, total)
        carry = total >> 32
        i = i + 1
    _limbs_add_into(ptr_add(out, m * 4), middle, m * 2, carry)


def _limbs_add_into(out, a, na: int, carry_limb: int) -> None:
    """Add ``a`` and then ``carry_limb`` above it to ``out``, which has room
    for every carry."""
    carry: int = 0
    i: int = 0
    while i < na:
        total: int = (load_i32(out, i * 4) & _LIMB_MASK) + (load_i32(a, i * 4) & _LIMB_MASK) + carry
        store_i32(out, i * 4, total)
        carry = total >> 32
        i = i + 1
    carry = carry + carry_limb
    while carry != 0:
        total = (load_i32(out, i * 4) & _LIMB_MASK) + carry
        store_i32(out, i * 4, total)
        carry = total >> 32
        i = i + 1


def _karatsuba_scratch_limbs(n: int) -> int:
    # Each level uses 4 * ceil(n / 2) limbs above those of the deeper one.
    limbs: int = 0
    while n >= _KARATSUBA_LIMBS:
        n = (n + 1) >> 1
        limbs = limbs + n * 4
    return limbs


def _limbs_mul_large(out, a, na: int, b, nb: int) -> int:
    """``out`` (na + nb limbs) = ``a`` * ``b`` for na >= nb >=
    _KARATSUBA_LIMBS, in pieces of nb limbs of ``a``; -1 without memory."""
    scratch = malloc((_karatsuba_scratch_limbs(nb) + nb * 2) * 4)
    if ptr_is_null(scratch):
        return -1
    piece = scratch
    deeper = ptr_add(scratch, nb * 8)
    if na == nb:
        _limbs_mul_equal(out, a, b, nb, deeper)
        free(scratch)
        return 0
    memset(out, 0, (na + nb) * 4)
    done: int = 0
    while na - done >= nb:
        _limbs_mul_equal(piece, ptr_add(a, done * 4), b, nb, deeper)
        _limbs_add_into(ptr_add(out, done * 4), piece, nb * 2, 0)
        done = done + nb
    rest: int = na - done
    status: int = 0
    if rest > 0:
        # ``piece`` has room for the nb + rest limbs of the last product.
        if rest < _KARATSUBA_LIMBS:
            _limbs_mul_schoolbook(piece, b, nb, ptr_add(a, done * 4), rest)
        else:
            status = _limbs_mul_large(piece, b, nb, ptr_add(a, done * 4), rest)
        if status == 0:
            _limbs_add_into(ptr_add(out, done * 4), piece, nb + rest, 0)
    free(scratch)
    return status


@c_abi_export("py_limbs_mul")
def py_limbs_mul(out, a, na: int, b, nb: int) -> int:
    """``out`` (na + nb limbs, apart from both operands) = ``a`` * ``b`` for
    na >= nb >= 1; -1 without memory."""
    if nb >= _KARATSUBA_LIMBS:
        return _limbs_mul_large(out, a, na, b, nb)
    if na == nb and ptr_eq(a, b) != 0:
        _limbs_square_schoolbook(out, a, na)
    else:
        _limbs_mul_schoolbook(out, a, na, b, nb)
    return 0


@c_abi_export("py_bigint_mul")
def py_bigint_mul(a, b):
    sign_a: int = load_i32(a, PYINTOBJECT_SIGN_OFFSET)
    sign_b: int = load_i32(b, PYINTOBJECT_SIGN_OFFSET)
    if sign_a == 0 or sign_b == 0:
        return py_bigint_alloc(0)
    na: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    nb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    if na < nb:
        return py_bigint_mul(b, a)
    r = py_bigint_alloc(na + nb)
    if ptr_is_null(r):
        return r
    out = ptr_add(r, PYINTOBJECT_DIGITS_OFFSET)
    if py_limbs_mul(out, ptr_add(a, PYINTOBJECT_DIGITS_OFFSET), na,
                    ptr_add(b, PYINTOBJECT_DIGITS_OFFSET), nb) != 0:
        free(r)
        return null()
    # The operands have no leading zero limb, so at most one is left here.
    ndigits: int = na + nb
    if load_i32(out, (ndigits - 1) * 4) == 0:
        ndigits = ndigits - 1
    store_i32(r, PYINTOBJECT_NDIGITS_OFFSET, ndigits)
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, 1 if sign_a == sign_b else -1)
    return r
