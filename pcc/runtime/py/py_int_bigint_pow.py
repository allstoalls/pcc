"""Powers of heap ints, plain and modular."""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_int64, c_ptr
from pcc.runtime.py.py_abi_constants import PYINTOBJECT_DIGITS_OFFSET, PYINTOBJECT_NDIGITS_OFFSET, PYINTOBJECT_SIGN_OFFSET
from pcc.unsafe import (
    free,
    load_i32,
    logical_shift_left_i64,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    store_i32,
    unsigned_rem_i64,
    wrapping_mul_i64,
)


py_bigint_alloc = extern("py_bigint_alloc", (c_int64,), c_ptr)
py_bigint_from_i64 = extern("py_bigint_from_i64", (c_int64,), c_ptr)
py_bigint_mul = extern("py_bigint_mul", (c_ptr, c_ptr), c_ptr)
py_bigint_shl = extern("py_bigint_shl", (c_ptr, c_int64), c_ptr)
py_limbs_mul = extern("py_limbs_mul", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
py_limbs_rem_normalized = extern("py_limbs_rem_normalized", (c_ptr, c_ptr, c_int64, c_int64), c_int64)

_LIMB_MASK = 4294967295


def _load_u32(obj, offset: int) -> int:
    return load_i32(obj, offset) & _LIMB_MASK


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


def _limb_top_bit(limb: int) -> int:
    """The index of the highest set bit of a nonzero limb."""
    bit: int = 31
    while (limb >> bit) == 0:
        bit = bit - 1
    return bit


def _power_of_two_pow(base, exp):
    """``base ** exp`` for |base| == 2**k and a one-limb exponent."""
    negative: int = 0
    if load_i32(base, PYINTOBJECT_SIGN_OFFSET) < 0:
        negative = _load_u32(exp, PYINTOBJECT_DIGITS_OFFSET) & 1
    shift: int = _limb_top_bit(_load_u32(base, PYINTOBJECT_DIGITS_OFFSET))
    one = py_bigint_from_i64(1)
    if ptr_is_null(one):
        return one
    r = py_bigint_shl(one, shift * _load_u32(exp, PYINTOBJECT_DIGITS_OFFSET))
    free(one)
    if negative != 0 and not ptr_is_null(r):
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, -1)
    return r


@c_abi_export("py_bigint_pow")
def py_bigint_pow(base, exp):
    if load_i32(exp, PYINTOBJECT_SIGN_OFFSET) < 0:
        return null()
    if load_i32(exp, PYINTOBJECT_SIGN_OFFSET) == 0:
        return py_bigint_from_i64(1)
    if load_i32(base, PYINTOBJECT_SIGN_OFFSET) == 0:
        return py_bigint_alloc(0)
    if load_i32(base, PYINTOBJECT_NDIGITS_OFFSET) == 1 and load_i32(exp, PYINTOBJECT_NDIGITS_OFFSET) == 1:
        limb: int = _load_u32(base, PYINTOBJECT_DIGITS_OFFSET)
        if (limb & (limb - 1)) == 0:
            return _power_of_two_pow(base, exp)

    top_digit: int = load_i32(exp, PYINTOBJECT_NDIGITS_OFFSET) - 1
    result = _bigint_copy(base)
    if ptr_is_null(result):
        return result

    di: int = top_digit
    bit: int = _limb_top_bit(_load_u32(exp, PYINTOBJECT_DIGITS_OFFSET + top_digit * 4)) - 1
    while di >= 0:
        digit: int = _load_u32(exp, PYINTOBJECT_DIGITS_OFFSET + di * 4)
        while bit >= 0:
            sq = py_bigint_mul(result, result)
            free(result)
            if ptr_is_null(sq):
                return null()
            result = sq
            if ((digit >> bit) & 1) != 0:
                m = py_bigint_mul(result, base)
                free(result)
                if ptr_is_null(m):
                    return null()
                result = m
            bit = bit - 1
        di = di - 1
        bit = 31
    return result


def _pow_mod_limb(base: int, exp, modulus: int) -> int:
    """The modular power below a one-limb modulus: machine words only."""
    result: int = 1
    ndigits: int = load_i32(exp, PYINTOBJECT_NDIGITS_OFFSET)
    i: int = 0
    while i < ndigits:
        digit: int = _load_u32(exp, PYINTOBJECT_DIGITS_OFFSET + i * 4)
        bits: int = 32
        if i == ndigits - 1:
            bits = _limb_top_bit(digit) + 1
        while bits > 0:
            if (digit & 1) != 0:
                result = unsigned_rem_i64(wrapping_mul_i64(result, base), modulus)
            base = unsigned_rem_i64(wrapping_mul_i64(base, base), modulus)
            digit = digit >> 1
            bits = bits - 1
        i = i + 1
    return result


def _mul_mod(out, a, b, modulus, n: int, work) -> int:
    """``out`` = ``a`` * ``b`` mod the normalized n-limb ``modulus``. ``work``
    has 2 * n limbs. ``out`` may be ``a`` or ``b``."""
    if py_limbs_mul(work, a, n, b, n) != 0:
        return -1
    # The product of two residues has a high half below the modulus.
    py_limbs_rem_normalized(work, modulus, n * 2 - 1, n)
    memcpy(out, work, n * 4)
    return 0


_WINDOW_BITS = 4
_WINDOW_ENTRIES = 16


@c_abi_export("py_bigint_pow_mod")
def py_bigint_pow_mod(base, exp, mod):
    """``base ** exp % mod`` for 0 <= base < mod, exp > 0 and mod > 1.

    The residues are kept modulo ``mod`` << s, whose top bit is set: the
    long division then needs no shift, and the last step reduces the result
    modulo ``mod`` itself, which divides it. The exponent is read four bits
    at a time from the top.
    """
    if load_i32(base, PYINTOBJECT_SIGN_OFFSET) == 0:
        return py_bigint_alloc(0)
    n: int = load_i32(mod, PYINTOBJECT_NDIGITS_OFFSET)
    if n == 1:
        return py_bigint_from_i64(_pow_mod_limb(
            _load_u32(base, PYINTOBJECT_DIGITS_OFFSET), exp, _load_u32(mod, PYINTOBJECT_DIGITS_OFFSET)))
    # One slot of n limbs per window value, then the result, the shifted
    # modulus and the work area of 2 * n limbs.
    size: int = n * 4
    table = malloc(size * (_WINDOW_ENTRIES + 4))
    if ptr_is_null(table):
        return null()
    result = ptr_add(table, size * _WINDOW_ENTRIES)
    modulus = ptr_add(result, size)
    work = ptr_add(modulus, size)
    shift: int = 31 - _limb_top_bit(_load_u32(mod, PYINTOBJECT_DIGITS_OFFSET + (n - 1) * 4))
    carry: int = 0
    i: int = 0
    while i < n:
        cur: int = logical_shift_left_i64(_load_u32(mod, PYINTOBJECT_DIGITS_OFFSET + i * 4), shift) | carry
        store_i32(modulus, i * 4, cur)
        carry = cur >> 32
        i = i + 1
    nexp: int = load_i32(exp, PYINTOBJECT_NDIGITS_OFFSET)
    top: int = _load_u32(exp, PYINTOBJECT_DIGITS_OFFSET + (nexp - 1) * 4)
    # A short exponent is read bit by bit: the table would cost more.
    window: int = _WINDOW_BITS
    if nexp <= 2:
        window = 1
    first = ptr_add(table, size)
    memset(first, 0, size)
    memcpy(first, ptr_add(base, PYINTOBJECT_DIGITS_OFFSET), load_i32(base, PYINTOBJECT_NDIGITS_OFFSET) * 4)
    failed: int = 0
    i = 2
    while i < logical_shift_left_i64(1, window):
        failed = failed | _mul_mod(
            ptr_add(table, i * size), ptr_add(table, (i - 1) * size), first, modulus, n, work)
        i = i + 1
    started: int = 0
    di: int = nexp - 1
    # ``window`` divides 32, so no window crosses a limb.
    position: int = _limb_top_bit(top)
    position = position - (position & (window - 1))
    while di >= 0 and failed == 0:
        digit: int = _load_u32(exp, PYINTOBJECT_DIGITS_OFFSET + di * 4)
        while position >= 0:
            index: int = (digit >> position) & (logical_shift_left_i64(1, window) - 1)
            if started != 0:
                i = 0
                while i < window:
                    failed = failed | _mul_mod(result, result, result, modulus, n, work)
                    i = i + 1
                if index != 0:
                    failed = failed | _mul_mod(
                        result, result, ptr_add(table, index * size), modulus, n, work)
            else:
                # The first window holds the exponent's top bit.
                memcpy(result, ptr_add(table, index * size), size)
                started = 1
            position = position - window
        position = 32 - window
        di = di - 1
    r = null()
    if failed == 0:
        r = _reduced(result, mod, n, shift, work)
    free(table)
    return r


def _reduced(residue, mod, n: int, shift: int, work):
    """``residue`` modulo ``mod``, given modulo ``mod`` << ``shift``: both
    are shifted for the division and the remainder is shifted back."""
    r = py_bigint_alloc(n)
    if ptr_is_null(r):
        return r
    # residue * 2**shift mod (mod * 2**shift) == (residue mod mod) * 2**shift
    carry: int = 0
    i: int = 0
    while i < n:
        cur: int = logical_shift_left_i64(_load_u32(residue, i * 4), shift) | carry
        store_i32(work, i * 4, cur)
        carry = cur >> 32
        i = i + 1
    store_i32(work, n * 4, carry)
    # The shifted modulus lies just below the work area.
    py_limbs_rem_normalized(work, ptr_add(work, 0 - n * 4), n, n)
    high: int = 0
    size: int = 0
    i = n - 1
    while i >= 0:
        cur = logical_shift_left_i64(high, 32) | _load_u32(work, i * 4)
        limb: int = (cur >> shift) & _LIMB_MASK
        store_i32(r, PYINTOBJECT_DIGITS_OFFSET + i * 4, limb)
        if size == 0 and limb != 0:
            size = i + 1
        high = cur & _LIMB_MASK
        i = i - 1
    store_i32(r, PYINTOBJECT_NDIGITS_OFFSET, size)
    if size != 0:
        store_i32(r, PYINTOBJECT_SIGN_OFFSET, 1)
    return r
