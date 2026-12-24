"""pcc-Python runtime ported from the removed C file py_int_decimal.c."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import (
    cstr,
    define_global_i64,
    free,
    global_addr,
    load_i8,
    load_i32,
    load_i64,
    logical_shift_left_i64,
    malloc,
    memmove,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    strlen,
    unsigned_div_i64,
    wrapping_mul_i64,
)


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)

# The most decimal digits that a conversion between int and text accepts, 0 for
# no limit (sys.set_int_max_str_digits). The conversions take quadratic time.
define_global_i64("pcc_int_max_str_digits", 4300)


@c_abi_export("py_int_max_str_digits")
def py_int_max_str_digits() -> int:
    return load_i64(global_addr("pcc_int_max_str_digits"), 0)


@c_abi_export("py_int_set_max_str_digits")
def py_int_set_max_str_digits(limit: int) -> None:
    store_i64(global_addr("pcc_int_max_str_digits"), 0, limit)


def _append_text(out, end: int, text) -> int:
    length: int = strlen(text)
    memmove(ptr_add(out, end), text, length + 1)
    return end + length


def _append_number(out, end: int, value: int) -> int:
    divisor: int = 1
    while value // divisor >= 10:
        divisor = divisor * 10
    while divisor > 0:
        store_i8(out, end, 48 + (value // divisor) % 10)
        end = end + 1
        divisor = divisor // 10
    store_i8(out, end, 0)
    return end


@c_abi_export("py_int_refuse_digits")
def py_int_refuse_digits(limit: int, digits: int) -> None:
    """Raise the ValueError of a conversion of more than ``limit`` digits;
    ``digits`` is their number in a text, or 0 for a number to convert."""
    message = stack_alloc(256)
    end: int = _append_text(message, 0, cstr("Exceeds the limit ("))
    end = _append_number(message, end, limit)
    end = _append_text(message, end, cstr(" digits) for integer string conversion"))
    if digits > 0:
        end = _append_text(message, end, cstr(": value has "))
        end = _append_number(message, end, digits)
        end = _append_text(message, end, cstr(" digits"))
    _append_text(message, end, cstr("; use sys.set_int_max_str_digits() to increase the limit"))
    py_raise_owned(py_exc_new(2, message))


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


def _bigint_copy(a):
    ndigits: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    r = py_bigint_alloc(ndigits)
    if ptr_is_null(r):
        return r
    store_i32(r, PYINTOBJECT_SIGN_OFFSET, load_i32(a, PYINTOBJECT_SIGN_OFFSET))
    i: int = 0
    while i < ndigits:
        store_i32(r, PYINTOBJECT_DIGITS_OFFSET + i * 4, load_i32(a, PYINTOBJECT_DIGITS_OFFSET + i * 4))
        i = i + 1
    return r


def _divmod_small_inplace(a, divisor: int) -> int:
    rem: int = 0
    ndigits: int = load_i32(a, PYINTOBJECT_NDIGITS_OFFSET)
    offset: int = PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4
    while offset >= PYINTOBJECT_DIGITS_OFFSET:
        cur: int = logical_shift_left_i64(rem, 32) | (load_i32(a, offset) & 4294967295)
        digit: int = unsigned_div_i64(cur, divisor)
        store_i32(a, offset, digit)
        rem = cur - wrapping_mul_i64(digit, divisor)
        offset = offset - 4
    # A divisor above 2**29 can clear at most the top limb.
    if ndigits > 0 and load_i32(a, PYINTOBJECT_DIGITS_OFFSET + (ndigits - 1) * 4) == 0:
        store_i32(a, PYINTOBJECT_NDIGITS_OFFSET, ndigits - 1)
    return rem


def _write_digit(buf, pos: int, digit: int) -> int:
    pos = pos - 1
    store_i8(buf, pos, 48 + digit)
    return pos


@c_abi_export("py_bigint_to_cstr")
def py_bigint_to_cstr(b):
    if load_i32(b, PYINTOBJECT_SIGN_OFFSET) == 0:
        s = malloc(2)
        if ptr_is_null(s):
            return s
        store_i8(s, 0, 48)
        store_i8(s, 1, 0)
        return s

    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    limit: int = py_int_max_str_digits()
    # A 32-bit limb is more than 9.6 decimal digits.
    if limit > 0 and (ndigits - 1) * 96 // 10 > limit:
        py_int_refuse_digits(limit, 0)
        return null()
    bufsz: int = ndigits * 10 + 2
    buf = malloc(bufsz)
    if ptr_is_null(buf):
        return buf

    tmp = _bigint_copy(b)
    if ptr_is_null(tmp):
        free(buf)
        return null()
    store_i32(tmp, PYINTOBJECT_SIGN_OFFSET, 1)

    pos: int = bufsz - 1
    store_i8(buf, pos, 0)

    while load_i32(tmp, PYINTOBJECT_NDIGITS_OFFSET) > 0:
        rem: int = _divmod_small_inplace(tmp, 1000000000)
        more: bool = load_i32(tmp, PYINTOBJECT_NDIGITS_OFFSET) > 0
        if not more:
            if rem == 0:
                pos = _write_digit(buf, pos, 0)
            else:
                while rem > 0:
                    tens: int = unsigned_div_i64(rem, 10)
                    pos = _write_digit(buf, pos, rem - tens * 10)
                    rem = tens
        else:
            k: int = 0
            while k < 9:
                tens = unsigned_div_i64(rem, 10)
                pos = _write_digit(buf, pos, rem - tens * 10)
                rem = tens
                k = k + 1
    free(tmp)

    if limit > 0 and bufsz - 1 - pos > limit:
        free(buf)
        py_int_refuse_digits(limit, 0)
        return null()
    if load_i32(b, PYINTOBJECT_SIGN_OFFSET) < 0:
        pos = pos - 1
        store_i8(buf, pos, 45)

    memmove(buf, ptr_add(buf, pos), bufsz - pos)
    return buf


@c_abi_export("py_bigint_to_base_cstr")
def py_bigint_to_base_cstr(b, base: int, prefix_ch: int):
    # Full base-{2,8,16} string for a bignum: "[-]0<prefix_ch><digits>"
    # (lowercase a-f): each digit is the next 1, 3 or 4 bits of the
    # magnitude, the lowest first (b is nonzero here).
    neg: int = 0
    if load_i32(b, PYINTOBJECT_SIGN_OFFSET) < 0:
        neg = 1
    ndigits: int = load_i32(b, PYINTOBJECT_NDIGITS_OFFSET)
    bufsz: int = ndigits * 32 + 8   # base 2 is widest: <=32 bits per limb
    buf = malloc(bufsz)
    if ptr_is_null(buf):
        return buf
    width: int = 1
    if base == 16:
        width = 4
    elif base == 8:
        width = 3
    pos: int = bufsz - 1
    store_i8(buf, pos, 0)           # NUL
    pending: int = 0                # bits not written yet, fewer than 35
    held: int = 0
    i: int = 0
    while i < ndigits or pending != 0:
        if held < width and i < ndigits:
            pending = pending | logical_shift_left_i64(_load_u32(b, PYINTOBJECT_DIGITS_OFFSET + i * 4), held)
            held = held + 32
            i = i + 1
        rem: int = pending & (base - 1)
        pending = pending >> width
        held = held - width
        pos = pos - 1
        ch: int = 48 + rem          # '0' + rem
        if rem >= 10:
            ch = 97 + rem - 10      # 'a' + (rem - 10)
        store_i8(buf, pos, ch)
    pos = pos - 1
    store_i8(buf, pos, prefix_ch)
    pos = pos - 1
    store_i8(buf, pos, 48)          # '0'
    if neg != 0:
        pos = pos - 1
        store_i8(buf, pos, 45)      # '-'
    memmove(buf, ptr_add(buf, pos), bufsz - pos)
    return buf


@c_abi_export("py_bigint_from_cstr")
def py_bigint_from_cstr(s):
    if ptr_is_null(s):
        return null()
    p = s
    sign: int = 1
    ch: int = load_i8(p, 0)
    if ch == 43:
        p = ptr_add(p, 1)
    elif ch == 45:
        sign = -1
        p = ptr_add(p, 1)
    if load_i8(p, 0) == 0:
        return null()

    acc = py_bigint_alloc(0)
    if ptr_is_null(acc):
        return acc

    while load_i8(p, 0) != 0:
        chunk: int = 0
        mul: int = 1
        count: int = 0
        ch = load_i8(p, 0)
        while ch != 0 and count < 9:
            if ch < 48 or ch > 57:
                free(acc)
                return null()
            chunk = chunk * 10 + (ch - 48)
            mul = mul * 10
            count = count + 1
            p = ptr_add(p, 1)
            ch = load_i8(p, 0)
        if count == 0:
            free(acc)
            return null()

        la: int = load_i32(acc, PYINTOBJECT_NDIGITS_OFFSET)
        nxt = py_bigint_alloc(la + 1)
        if ptr_is_null(nxt):
            free(acc)
            return null()

        carry: int = 0
        i: int = 0
        while i < la:
            cur: int = _load_u32(acc, PYINTOBJECT_DIGITS_OFFSET + i * 4) * mul + carry
            _store_u32(nxt, PYINTOBJECT_DIGITS_OFFSET + i * 4, cur & 4294967295)
            carry = cur >> 32
            i = i + 1
        _store_u32(nxt, PYINTOBJECT_DIGITS_OFFSET + la * 4, carry)

        carry = chunk
        i = 0
        while i < load_i32(nxt, PYINTOBJECT_NDIGITS_OFFSET) and carry != 0:
            cur = _load_u32(nxt, PYINTOBJECT_DIGITS_OFFSET + i * 4) + carry
            _store_u32(nxt, PYINTOBJECT_DIGITS_OFFSET + i * 4, cur & 4294967295)
            carry = cur >> 32
            i = i + 1

        store_i32(nxt, PYINTOBJECT_SIGN_OFFSET, 1)
        _normalize(nxt)
        free(acc)
        acc = nxt

    if load_i32(acc, PYINTOBJECT_NDIGITS_OFFSET) == 0:
        store_i32(acc, PYINTOBJECT_SIGN_OFFSET, 0)
    else:
        store_i32(acc, PYINTOBJECT_SIGN_OFFSET, sign)
    return acc
