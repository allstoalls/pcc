"""pcc-Python runtime ported from the removed C file py_int_addsub.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import load_i32, load_i64, logical_shift_right_i64, memcpy, ptr_add, ptr_is_null, store_i32, store_i64


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_room = extern("py_bigint_room", (c_int64,), c_ptr)


_LIMB_MASK = 4294967295


def _load_u32(obj, offset: int) -> int:
    v: int = load_i32(obj, offset)
    if v < 0:
        v = v + 4294967296
    return v


def _normalize(b) -> None:
    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    while ndigits > 0 and _load_u32(b, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4) == 0:
        ndigits = ndigits - 1
    store_i32(b, PYINTOBJECT_NDIGITS_OFFSET, ndigits)
    if ndigits == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 0)
    elif load_i32(b, PYINTOBJECT_SIGN_OFFSET) == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 1)


def _bigint_copy(a):
    ndigits: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    r = py_bigint_room(ndigits)
    if ptr_is_null(r):
        return r
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, load_i32(a, PYINTOBJECT_SIGN_OFFSET))
    memcpy(ptr_add(r, PYINTOBJECT_DIGITS_OFFSET), ptr_add(a, PYINTOBJECT_DIGITS_OFFSET), ndigits * 4)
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


def _abs_add(a, b, sign_if_nonzero: int):
    la: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    lb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    if la < lb:
        return _abs_add(b, a, sign_if_nonzero)
    r = py_bigint_room(la + 1)
    if ptr_is_null(r):
        return r
    carry: int = 0
    offset: int = PYINTOBJECT_DIGITS_OFFSET
    shared: int = PYINTOBJECT_DIGITS_OFFSET + lb * 4
    end: int = PYINTOBJECT_DIGITS_OFFSET + la * 4
    pairs: int = shared - 4
    while offset < pairs:
        # A word at a time. A carry leaves bit 63 when both operands have it,
        # or either has it and the sum lost it.
        x: int = load_i64(a, offset)
        y: int = load_i64(b, offset)
        word: int = x + y + carry
        store_i64(r, offset, word)
        carry = logical_shift_right_i64((x & y) | ((x | y) & (word ^ -1)), 63)
        offset = offset + 8
    while offset < shared:
        total: int = (load_i32(a, offset) & _LIMB_MASK) + (load_i32(b, offset) & _LIMB_MASK) + carry
        store_i32(r, offset, total)
        carry = total >> 32
        offset = offset + 4
    while offset < end:
        total = (load_i32(a, offset) & _LIMB_MASK) + carry
        store_i32(r, offset, total)
        carry = total >> 32
        offset = offset + 4
    if carry != 0:
        store_i32(r, end, carry)
    else:
        store_i32(r, PYINTOBJECT_NDIGITS_OFFSET, la)
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, sign_if_nonzero)
    return r


def _abs_sub(a, b, sign_if_nonzero: int):
    """|a| - |b| for |a| >= |b|."""
    la: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    lb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    r = py_bigint_room(la)
    if ptr_is_null(r):
        return r
    borrow: int = 0
    offset: int = PYINTOBJECT_DIGITS_OFFSET
    shared: int = PYINTOBJECT_DIGITS_OFFSET + lb * 4
    end: int = PYINTOBJECT_DIGITS_OFFSET + la * 4
    pairs: int = shared - 4
    while offset < pairs:
        x: int = load_i64(a, offset)
        y: int = load_i64(b, offset)
        word: int = x - y + borrow
        store_i64(r, offset, word)
        borrow = (((x ^ -1) & y) | (((x ^ -1) | y) & word)) >> 63
        offset = offset + 8
    while offset < shared:
        # ``borrow`` is 0 or -1.
        diff: int = (load_i32(a, offset) & _LIMB_MASK) - (load_i32(b, offset) & _LIMB_MASK) + borrow
        store_i32(r, offset, diff)
        borrow = diff >> 32
        offset = offset + 4
    while offset < end:
        diff = (load_i32(a, offset) & _LIMB_MASK) + borrow
        store_i32(r, offset, diff)
        borrow = diff >> 32
        offset = offset + 4
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, sign_if_nonzero)
    _normalize(r)
    return r


@c_abi_export("py_bigint_add")
def py_bigint_add(a, b):
    sa: int = load_i32(a, PYINTOBJECT_SIGN_OFFSET)
    sb: int = load_i32(b, PYINTOBJECT_SIGN_OFFSET)
    if sa == 0:
        return _bigint_copy(b)
    if sb == 0:
        return _bigint_copy(a)
    if sa == sb:
        return _abs_add(a, b, sa)
    c: int = _abs_cmp(a, b)
    if c == 0:
        return py_bigint_alloc(0)
    if c > 0:
        return _abs_sub(a, b, sa)
    return _abs_sub(b, a, sb)


@c_abi_export("py_bigint_sub")
def py_bigint_sub(a, b):
    sa: int = load_i32(a, PYINTOBJECT_SIGN_OFFSET)
    sb: int = load_i32(b, PYINTOBJECT_SIGN_OFFSET)
    if sb == 0:
        return _bigint_copy(a)
    if sa == 0:
        r = _bigint_copy(b)
        if ptr_is_null(r):
            return r
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, 0 - load_i32(r, PYINTOBJECT_SIGN_OFFSET))
        return r
    if sa != sb:
        return _abs_add(a, b, sa)
    c: int = _abs_cmp(a, b)
    if c == 0:
        return py_bigint_alloc(0)
    if c > 0:
        return _abs_sub(a, b, sa)
    return _abs_sub(b, a, 0 - sa)
