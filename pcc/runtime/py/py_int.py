"""pcc-Python runtime ported from the removed C file py_int.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import free, load_i32, load_ptr, malloc, null, ptr_add, ptr_is_null, store_i32, store_ptr


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_from_i64 = extern("py_bigint_from_i64", (c_int64,), c_ptr)
py_bigint_add = extern("py_bigint_add", (c_ptr, c_ptr), c_ptr)
py_bigint_sub = extern("py_bigint_sub", (c_ptr, c_ptr), c_ptr)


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


def _digit_bits(value: int) -> int:
    bits: int = 0
    while value > 0:
        bits = bits + 1
        value = value >> 1
    return bits


def _normalize(b) -> None:
    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    while ndigits > 0 and load_i32(b, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4) == 0:
        ndigits = ndigits - 1
    store_i32(b, PYINTOBJECT_NDIGITS_OFFSET, ndigits)
    if ndigits == 0:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 0)
    else:
        store_i32(b, PYINTOBJECT_SIGN_OFFSET, 1)


def _divide_by_digit(q, divisor: int) -> int:
    """Divide the magnitude ``q`` in place by ``divisor``, below 2**31, and
    return the remainder."""
    rem: int = 0
    i: int = load_i32(q, PYINTOBJECT_NDIGITS_OFFSET) - 1
    while i >= 0:
        cur: int = rem * 4294967296 + _load_u32(q, PYINTOBJECT_DIGITS_OFFSET + i * 4)
        store_i32(q, PYINTOBJECT_DIGITS_OFFSET + i * 4, cur // divisor)
        rem = cur % divisor
        i = i - 1
    _normalize(q)
    return rem


def _shifted_digits(a, shift: int, size: int):
    """The magnitude of ``a`` shifted left by less than 32 bits, as ``size``
    digits that the caller frees."""
    digits = malloc(size * 4)
    if ptr_is_null(digits):
        return digits
    ndigits: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    carry: int = 0
    i: int = 0
    while i < size:
        cur: int = carry
        if i < ndigits:
            cur = cur + (_load_u32(a, PYINTOBJECT_DIGITS_OFFSET + i * 4) << shift)
        store_i32(digits, i * 4, cur & 4294967295)
        carry = cur >> 32
        i = i + 1
    return digits


def _quotient_digit(u, v, n: int) -> int:
    """An estimate of the ``n + 1`` digits ``u`` over the ``n`` digits ``v``:
    the digit of the quotient, or a little more."""
    divisor: int = _load_u32(v, (n - 1) * 4)
    top: int = _load_u32(u, n * 4)
    number: int = top * 4294967296 + _load_u32(u, (n - 1) * 4)
    digit: int = 4294967295
    if top < divisor:
        digit = number // divisor
    rem: int = number - digit * divisor
    if n == 1:
        return digit
    second: int = _load_u32(v, (n - 2) * 4)
    third: int = _load_u32(u, (n - 2) * 4)
    while rem < 4294967296:
        # The product uses all 64 bits, so its halves are compared.
        product: int = digit * second
        high: int = (product >> 32) & 4294967295
        if high < rem or (high == rem and (product & 4294967295) <= third):
            return digit
        digit = digit - 1
        rem = rem + divisor
    return digit


def _subtract_product(u, v, n: int, digit: int) -> int:
    """``u -= v * digit`` over ``n + 1`` digits; 1 when that is negative."""
    carry: int = 0
    i: int = 0
    while i < n:
        product: int = _load_u32(v, i * 4) * digit + carry
        left: int = _load_u32(u, i * 4) - (product & 4294967295)
        store_i32(u, i * 4, left & 4294967295)
        carry = (product >> 32) & 4294967295
        if left < 0:
            carry = carry + 1
        i = i + 1
    last: int = _load_u32(u, n * 4) - carry
    store_i32(u, n * 4, last & 4294967295)
    if last < 0:
        return 1
    return 0


def _add_back(u, v, n: int) -> int:
    """``u += v`` over ``n + 1`` digits; the carry out of them."""
    carry: int = 0
    i: int = 0
    while i < n:
        total: int = _load_u32(u, i * 4) + _load_u32(v, i * 4) + carry
        store_i32(u, i * 4, total & 4294967295)
        carry = total >> 32
        i = i + 1
    total = _load_u32(u, n * 4) + carry
    store_i32(u, n * 4, total & 4294967295)
    return total >> 32


def _divide_magnitudes(a, b, q_out, r_out) -> int:
    """|a| // |b| and |a| % |b| as NEW ints; -1 without memory.

    Long division with digits of 32 bits (Knuth's algorithm D). The divisor is
    shifted until its highest digit is at least 2**30 and below 2**31, so that
    this digit after any remainder fits in a signed 64-bit int.
    """
    na: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    nb: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    top: int = _load_u32(b, PYINTOBJECT_DIGITS_OFFSET + (nb - 1) * 4)
    small: int = _abs_cmp(a, b)
    q = null()
    r = null()
    if small < 0 or (nb == 1 and top < 2147483648):
        if small < 0:
            q = py_bigint_alloc(0)
            r = _copy_abs(a)
        else:
            q = _copy_abs(a)
            if ptr_is_null(q):
                return -1
            r = py_bigint_from_i64(_divide_by_digit(q, top))
        if ptr_is_null(q) or ptr_is_null(r):
            free(q)
            free(r)
            return -1
        store_ptr(q_out, 0, q)
        store_ptr(r_out, 0, r)
        return 0

    shift: int = 31 - _digit_bits(top)
    n: int = nb
    if shift < 0:
        shift = 31
        n = nb + 1
    size: int = na + 1 + n - nb
    u = _shifted_digits(a, shift, size)
    v = _shifted_digits(b, shift, n)
    q = py_bigint_alloc(size - n)
    r = py_bigint_alloc(n)
    if ptr_is_null(u) or ptr_is_null(v) or ptr_is_null(q) or ptr_is_null(r):
        free(u)
        free(v)
        free(q)
        free(r)
        return -1
    j: int = size - n - 1
    while j >= 0:
        part = ptr_add(u, j * 4)
        digit: int = _quotient_digit(part, v, n)
        if _subtract_product(part, v, n, digit) != 0:
            digit = digit - 1
            while _add_back(part, v, n) == 0:
                digit = digit - 1
        store_i32(q, PYINTOBJECT_DIGITS_OFFSET + j * 4, digit & 4294967295)
        j = j - 1
    i: int = 0
    while i < n:
        low: int = _load_u32(u, i * 4)
        if i + 1 < n:
            low = low + _load_u32(u, (i + 1) * 4) * 4294967296
        store_i32(r, PYINTOBJECT_DIGITS_OFFSET + i * 4, (low >> shift) & 4294967295)
        i = i + 1
    free(u)
    free(v)
    _normalize(q)
    _normalize(r)
    store_ptr(q_out, 0, q)
    store_ptr(r_out, 0, r)
    return 0


@c_abi_export("py_bigint_divmod")
def py_bigint_divmod(a, b, q_out, r_out) -> int:
    if load_i32(b, PYINTOBJECT_SIGN_OFFSET) == 0:
        return -1

    if _divide_magnitudes(a, b, q_out, r_out) != 0:
        return -1
    q = load_ptr(q_out, 0)
    r = load_ptr(r_out, 0)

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
