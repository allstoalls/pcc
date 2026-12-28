"""pcc-Python runtime ported from the removed C file py_int_bitwise.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import load_i32, load_i64, memcpy, memset, ptr_add, ptr_is_null, store_i32, store_i64


py_bigint_room = extern("py_bigint_room", (c_int64,), c_ptr)


_LIMB_MASK = 4294967295


def _normalize(b) -> None:
    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    while ndigits > 0 and load_i32(b, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4) == 0:
        ndigits = ndigits - 1
    store_i32(b, PYINTOBJECT_NDIGITS_OFFSET, ndigits)
    if ndigits == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 0)


def _combined(x: int, y: int, op: int) -> int:
    if op == 0:
        return x & y
    if op == 1:
        return x | y
    return x ^ y


def _word(o, offset: int, end: int) -> int:
    """The two limbs at ``offset``, 0 for one that lies past the last limb."""
    if offset + 4 < end:
        return load_i64(o, offset)
    if offset < end:
        return load_i32(o, offset) & _LIMB_MASK
    return 0


def _without_carry(r, a, b, offset: int, end_a: int, end_b: int, flip_a: int, flip_b: int, flip_r: int, op: int) -> int:
    """The whole words from ``offset`` on, for no carry in any of the three
    ints; the offset of the first word that is not whole. The or of two words
    is made with their complements, so there is one loop for both."""
    if op == 2:
        while offset + 4 < end_b:
            store_i64(r, offset, load_i64(a, offset) ^ load_i64(b, offset))
            offset = offset + 8
    else:
        if op == 1:
            flip_a = flip_a ^ -1
            flip_b = flip_b ^ -1
            flip_r = flip_r ^ -1
        while offset + 4 < end_b:
            store_i64(r, offset, ((load_i64(a, offset) ^ flip_a) & (load_i64(b, offset) ^ flip_b)) ^ flip_r)
            offset = offset + 8
    if offset < end_b:
        return offset
    rest: int = end_a - offset
    if rest < 8:
        return offset
    rest = rest & -8
    if op != 2 and flip_b == 0:
        memset(ptr_add(r, offset), flip_r & 255, rest)
    elif op == 2 or flip_a == flip_r:
        memcpy(ptr_add(r, offset), ptr_add(a, offset), rest)
    else:
        end: int = offset + rest
        while offset < end:
            store_i64(r, offset, load_i64(a, offset) ^ -1)
            offset = offset + 8
        return offset
    return offset + rest


def _bitop(a, b, op: int):
    """Two's complement word by word: a word of a negative operand is its
    complement plus the carry of the + 1, and beyond its last limb an operand
    goes on with 0 or all ones. A carry goes on only from a word that became 0
    (pcc/proof/word_carry.py)."""
    na: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    nb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    if na < nb:
        return _bitop(b, a, op)
    flip_a: int = 0
    flip_b: int = 0
    if load_i32(a, PYINTOBJECT_SIGN_OFFSET) < 0:
        flip_a = -1
    if load_i32(b, PYINTOBJECT_SIGN_OFFSET) < 0:
        flip_b = -1
    if op == 0 and flip_b == 0:
        # Nothing is set above the last limb of ``b``.
        na = nb
    # The result is negative exactly when its infinite sign extension is.
    flip_r: int = _combined(flip_a, flip_b, op)
    words: int = (na + 1) // 2
    if flip_r != 0:
        # -2**(32 * n) | ... needs one limb more than its operands.
        words = na // 2 + 1
    r = py_bigint_room(words * 2)
    if ptr_is_null(r):
        return r
    carry_a: int = flip_a & 1
    carry_b: int = flip_b & 1
    carry_r: int = flip_r & 1
    offset: int = PYINTOBJECT_DIGITS_OFFSET
    end: int = PYINTOBJECT_DIGITS_OFFSET + words * 8
    end_a: int = PYINTOBJECT_DIGITS_OFFSET + na * 4
    end_b: int = PYINTOBJECT_DIGITS_OFFSET + nb * 4
    while offset < end:
        if carry_a + carry_b + carry_r == 0:
            offset = _without_carry(r, a, b, offset, end_a, end_b, flip_a, flip_b, flip_r, op)
            if offset >= end:
                break
        x: int = (_word(a, offset, end_a) ^ flip_a) + carry_a
        y: int = (_word(b, offset, end_b) ^ flip_b) + carry_b
        z: int = (_combined(x, y, op) ^ flip_r) + carry_r
        store_i64(r, offset, z)
        if x != 0:
            carry_a = 0
        if y != 0:
            carry_b = 0
        if z != 0:
            carry_r = 0
        offset = offset + 8
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, -1 if flip_r != 0 else 1)
    _normalize(r)
    return r


@c_abi_export("py_bigint_and")
def py_bigint_and(a, b):
    return _bitop(a, b, 0)


@c_abi_export("py_bigint_or")
def py_bigint_or(a, b):
    return _bitop(a, b, 1)


@c_abi_export("py_bigint_xor")
def py_bigint_xor(a, b):
    return _bitop(a, b, 2)
