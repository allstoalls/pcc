"""pcc-Python runtime ported from the removed C file py_int_bitwise.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import load_i32, memcpy, ptr_add, ptr_is_null, store_i32


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)


_LIMB_MASK = 4294967295


def _normalize(b) -> None:
    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    while ndigits > 0 and load_i32(b, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4) == 0:
        ndigits = ndigits - 1
    store_i32(b, PYINTOBJECT_NDIGITS_OFFSET, ndigits)
    if ndigits == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 0)


def _op_limb(x: int, y: int, op: int) -> int:
    if op == 0:
        return x & y
    if op == 1:
        return x | y
    return x ^ y


def _bitop(a, b, op: int):
    """Two's complement limb by limb: a negative operand's limb is its
    complement plus the carry of the + 1, and beyond its last limb an
    operand continues with 0 or all ones."""
    na: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    nb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    sign_a: int = load_i32(a, PYINTOBJECT_SIGN_OFFSET)
    sign_b: int = load_i32(b, PYINTOBJECT_SIGN_OFFSET)
    n: int = na
    if nb > na:
        n = nb
    if sign_a >= 0 and sign_b >= 0:
        shared: int = na + nb - n
        if op == 0:
            n = shared
        r = py_bigint_alloc(n)
        if ptr_is_null(r):
            return r
        offset: int = PYINTOBJECT_DIGITS_OFFSET
        end: int = PYINTOBJECT_DIGITS_OFFSET + shared * 4
        while offset < end:
            store_i32(r, offset, _op_limb(load_i32(a, offset), load_i32(b, offset), op))
            offset = offset + 4
        if n > shared:
            longer = a
            if nb > na:
                longer = b
            memcpy(ptr_add(r, offset), ptr_add(longer, offset), (n - shared) * 4)
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, 1)
        _normalize(r)
        return r
    # -2**(32 * n) | ... needs one limb more than its operands.
    n = n + 1
    r = py_bigint_alloc(n)
    if ptr_is_null(r):
        return r
    flip_a: int = 0
    flip_b: int = 0
    if sign_a < 0:
        flip_a = _LIMB_MASK
    if sign_b < 0:
        flip_b = _LIMB_MASK
    # The result is negative exactly when its infinite sign extension is.
    flip_r: int = _op_limb(flip_a, flip_b, op)
    carry_a: int = flip_a & 1
    carry_b: int = flip_b & 1
    carry_r: int = flip_r & 1
    i: int = 0
    while i < n:
        limb_a: int = 0
        limb_b: int = 0
        if i < na:
            limb_a = load_i32(a, PYINTOBJECT_DIGITS_OFFSET + i * 4) & _LIMB_MASK
        if i < nb:
            limb_b = load_i32(b, PYINTOBJECT_DIGITS_OFFSET + i * 4) & _LIMB_MASK
        limb_a = (limb_a ^ flip_a) + carry_a
        limb_b = (limb_b ^ flip_b) + carry_b
        carry_a = limb_a >> 32
        carry_b = limb_b >> 32
        limb: int = ((_op_limb(limb_a, limb_b, op) & _LIMB_MASK) ^ flip_r) + carry_r
        store_i32(r, PYINTOBJECT_DIGITS_OFFSET + i * 4, limb)
        carry_r = limb >> 32
        i = i + 1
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
