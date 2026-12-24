"""pcc-Python runtime ported from the removed C file py_int_mul.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import load_i32, ptr_is_null, store_i32


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)


def _load_u32(obj, offset: int) -> int:
    v: int = load_i32(obj, offset)
    if v < 0:
        v = v + 4294967296
    return v


def _store_u32(obj, offset: int, value: int) -> None:
    store_i32(obj, offset, value)


def _normalize(b) -> None:
    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    while ndigits > 0 and _load_u32(b, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4) == 0:
        ndigits = ndigits - 1
    store_i32(b, PYINTOBJECT_NDIGITS_OFFSET, ndigits)
    if ndigits == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 0)
    elif load_i32(b, PYINTOBJECT_SIGN_OFFSET) == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 1)


@c_abi_export("py_bigint_mul")
def py_bigint_mul(a, b):
    if load_i32(a, PYINTOBJECT_SIGN_OFFSET) == 0 or load_i32(b, PYINTOBJECT_SIGN_OFFSET) == 0:
        return py_bigint_alloc(0)

    la: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    lb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    r = py_bigint_alloc(la + lb)
    if ptr_is_null(r):
        return r

    i: int = 0
    while i < la:
        carry: int = 0
        av: int = _load_u32(a, PYINTOBJECT_DIGITS_OFFSET + i * 4)
        j: int = 0
        while j < lb:
            bv: int = _load_u32(b, PYINTOBJECT_DIGITS_OFFSET + j * 4)
            off: int = PYINTOBJECT_DIGITS_OFFSET + (i + j) * 4
            # At most 2**64 - 1: all 64 bits are used, and none is lost.
            product: int = av * bv + _load_u32(r, off) + carry
            _store_u32(r, off, product & 4294967295)
            carry = (product >> 32) & 4294967295
            j = j + 1
        _store_u32(r, PYINTOBJECT_DIGITS_OFFSET + (i + lb) * 4, carry)
        i = i + 1

    if load_i32(a, PYINTOBJECT_SIGN_OFFSET) == load_i32(b, PYINTOBJECT_SIGN_OFFSET):
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, 1)
    else:
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, -1)
    _normalize(r)
    return r
