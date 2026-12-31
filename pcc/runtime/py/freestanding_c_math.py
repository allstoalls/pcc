"""The rest of <math.h> for programs without a system's library.

freestanding_libc_numeric and freestanding_libc_common have the other
functions. A binary32 function rounds the binary64 result once more; every
binary32 argument is exact in binary64. Where ``long double`` is ``double``
(macOS, wasm64, Windows) the linkers take ``sinl`` for ``sin`` (c_library_names.py).

References: C17 7.12; IEEE 754-2019 5.4.1 (fusedMultiplyAdd); S. Boldo and
G. Melquiond, "Emulation of a FMA and correctly rounded sums: proved
algorithms using rounding to odd", IEEE Transactions on Computers 57 (2008).
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_double, c_int32, c_ptr, c_void, extern
from pcc.unsafe import (
    f32_copysign, f32_floor, f32_sqrt, raw_float_is_negative,
    f32_narrow, f32_widen, f64_bits, f64_div, f64_sqrt, float_to_i64, i64_to_float, load_f64, load_i8, load_i32,
    stack_alloc, store_f64, store_i32, store_i64,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

set_errno = extern("pcc_errno_set", (c_int32,), c_void)
exp = extern("exp", (c_double,), c_double)
exp2 = extern("exp2", (c_double,), c_double)
expm1 = extern("expm1", (c_double,), c_double)
log10 = extern("log10", (c_double,), c_double)
sinh = extern("sinh", (c_double,), c_double)
cosh = extern("cosh", (c_double,), c_double)
tanh = extern("tanh", (c_double,), c_double)
cbrt = extern("cbrt", (c_double,), c_double)
erf = extern("erf", (c_double,), c_double)
erfc = extern("erfc", (c_double,), c_double)
floor = extern("floor", (c_double,), c_double)
rint = extern("rint", (c_double,), c_double)
round_away = extern("round", (c_double,), c_double)
abs_double = extern("fabs", (c_double,), c_double)
pow_double = extern("pow", (c_double, c_double), c_double)
hypot = extern("hypot", (c_double, c_double), c_double)
fmod = extern("fmod", (c_double, c_double), c_double)
copysign = extern("copysign", (c_double, c_double), c_double)
frexp = extern("frexp", (c_double, c_ptr), c_double)
ldexp = extern("ldexp", (c_double, c_int32), c_double)

@c_abi_export("pcc_c_double")
def from_bits(bits: i64) -> float:
    slot = stack_alloc(8)
    store_i64(slot, 0, bits)
    return load_f64(slot, 0)


@c_abi_export("pcc_c_is_nan")
def is_nan(value: float) -> bool:
    return (f64_bits(value) & 9223372036854775807) > 9218868437227405312


@c_abi_export("pcc_c_is_finite")
def is_finite(value: float) -> bool:
    return (f64_bits(value) & 9223372036854775807) < 9218868437227405312


@c_abi_export("pcc_c_nan_payload")
def nan_payload(text: c_ptr) -> i64:
    # The integer that the whole string spells with a base as in C source, or 0.
    base: i64 = 10
    index: i64 = 0
    value: i64 = 0
    if load_i8(text, 0) == 48:
        base = 8
        if load_i8(text, 1) == 120 or load_i8(text, 1) == 88:
            base = 16
            index = 2
    while load_i8(text, index) != 0:
        code: i64 = load_i8(text, index) & 255
        digit: i64 = code - 48
        if code >= 65:
            digit = (code | 32) - 87
            if digit < 10:
                return 0
        if digit < 0 or digit >= base or (code > 57 and code < 65):
            return 0
        value = value * base + digit
        index = index + 1
    return value


# 7.12.11.2: a quiet NaN whose payload is that integer, as far as it fits.
@c_abi_export("nan")
def nan(text: c_ptr) -> float:
    return from_bits(9221120237041090560 | (nan_payload(text) & 2251799813685247))


@c_abi_typed_export("nanf", "f32", ("ptr",))
def nanf(text: c_ptr) -> float:
    return f32_narrow(from_bits(9221120237041090560 | (nan_payload(text) & 4194303) << 29))


# The larger or smaller number; a NaN counts as missing.
@c_abi_export("fmax")
def fmax(left: float, right: float) -> float:
    if is_nan(left):
        return right
    if is_nan(right):
        return left
    if left == right:
        return right if f64_bits(left) < 0 else left
    return left if left > right else right


@c_abi_export("fmin")
def fmin(left: float, right: float) -> float:
    if is_nan(left):
        return right
    if is_nan(right):
        return left
    if left == right:
        return left if f64_bits(left) < 0 else right
    return left if left < right else right


@c_abi_export("fdim")
def fdim(left: float, right: float) -> float:
    if is_nan(left):
        return left
    if is_nan(right):
        return right
    return left - right if left > right else 0.0


# Rounding to an integer, with halves to even.
@c_abi_export("nearbyint")
def nearbyint(value: float) -> float:
    return rint(value)


@c_abi_export("lrint")
def lrint(value: float) -> i64:
    return float_to_i64(rint(value))


@c_abi_export("llrint")
def llrint(value: float) -> i64:
    return float_to_i64(rint(value))


@c_abi_export("lround")
def lround(value: float) -> i64:
    return float_to_i64(round_away(value))


@c_abi_export("llround")
def llround(value: float) -> i64:
    return float_to_i64(round_away(value))


@c_abi_typed_export("ilogb", "i32", ("f64",))
def ilogb(value: float) -> i64:
    if not is_finite(value):
        return -2147483648 if is_nan(value) else 2147483647
    if value == 0.0:
        return -2147483648
    exponent = stack_alloc(4)
    frexp(value, exponent)
    return load_i32(exponent, 0) - 1


@c_abi_export("logb")
def logb(value: float) -> float:
    if not is_finite(value):
        return value * value
    if value == 0.0:
        return from_bits(-4503599627370496)
    return i64_to_float(ilogb(value))


@c_abi_typed_export("scalbln", "f64", ("f64", "long"))
def scalbln(value: float, exponent: i64) -> float:
    if exponent > 5000:
        exponent = 5000
    if exponent < -5000:
        exponent = -5000
    return ldexp(value, exponent)


@c_abi_export("remquo")
def remquo(value: float, divisor: float, quotient: c_ptr) -> float:
    """value - n * divisor for the integer n nearest to their quotient; the low bits of n."""
    store_i32(quotient, 0, 0)
    if is_nan(value) or is_nan(divisor) or not is_finite(value) or divisor == 0.0:
        return f64_div(value * divisor, value * divisor)
    if not is_finite(divisor):
        return value
    size: float = abs_double(divisor)
    # fmod by 8 sizes keeps the low bits of the quotient; without that
    # room, the rest is below 8 sizes already.
    rest: float = abs_double(value)
    if size < 1.0e+307:
        rest = fmod(rest, 8.0 * size)
    count: i64 = 0
    if size < 4.0e+307 and rest >= 4.0 * size:
        rest = rest - 4.0 * size
        count = count + 4
    if size < 8.0e+307 and rest >= 2.0 * size:
        rest = rest - 2.0 * size
        count = count + 2
    if rest >= size:
        rest = rest - size
        count = count + 1
    # Compare twice the rest with the size without an overflow or underflow.
    above: float = rest - (size - rest)
    if size < 4.0e-300:
        above = 2.0 * rest - size
    if above > 0.0 or above == 0.0 and (count & 1) != 0:
        rest = rest - size
        count = count + 1
    if f64_bits(value) < 0:
        rest = -rest
    if (f64_bits(value) < 0) != (f64_bits(divisor) < 0):
        count = 0 - (count & 7)
    else:
        count = count & 7
    store_i32(quotient, 0, count)
    return copysign(rest, value) if rest == 0.0 else rest


@c_abi_export("remainder")
def remainder(value: float, divisor: float) -> float:
    return remquo(value, divisor, stack_alloc(4))


@c_abi_export("pcc_c_sum")
def exact_sum(left: float, right: float, error: c_ptr) -> float:
    """The rounded sum, and what the rounding lost."""
    total: float = left + right
    part: float = total - left
    store_f64(error, 0, (left - (total - part)) + (right - part))
    return total


@c_abi_export("pcc_c_odd_sum")
def odd_sum(left: float, right: float) -> float:
    """The sum rounded to odd: an inexact one keeps its last bit set."""
    error = stack_alloc(8)
    total: float = exact_sum(left, right, error)
    lost: float = load_f64(error, 0)
    if lost != 0.0 and (f64_bits(total) & 1) == 0:
        step: i64 = 1 if (lost > 0.0) == (total > 0.0) else -1
        return from_bits(f64_bits(total) + step)
    return total


@c_abi_export("fma")
def fma(left: float, right: float, addend: float) -> float:
    """left * right + addend, rounded once."""
    if left == 0.0 or right == 0.0 or not is_finite(left) or not is_finite(right):
        return left * right + addend
    if addend == 0.0:
        return left * right
    if not is_finite(addend):
        return addend
    exponent = stack_alloc(4)
    x: float = frexp(left, exponent)
    scale: i64 = load_i32(exponent, 0)
    y: float = frexp(right, exponent)
    scale = scale + load_i32(exponent, 0)
    z: float = frexp(addend, exponent)
    spread: i64 = scale - load_i32(exponent, 0)
    if spread < -56:
        # The product is below half a unit of the addend's neighbours.
        return addend
    if spread <= 106:
        z = ldexp(z, 0 - spread)
    else:
        z = copysign(2.2250738585072014e-308, z)
    # x * y as a sum of two numbers (Dekker's product).
    error = stack_alloc(8)
    split: float = x * 134217729.0
    xh: float = split - (split - x)
    xl: float = x - xh
    split = y * 134217729.0
    yh: float = split - (split - y)
    yl: float = y - yh
    product: float = x * y
    low: float = ((xh * yh - product) + xh * yl + xl * yh) + xl * yl
    head: float = exact_sum(product, z, error)
    tail: float = load_f64(error, 0)
    if head == 0.0:
        return (product + z) + ldexp(low, scale)
    rest: float = odd_sum(tail, low)
    total: float = exact_sum(head, rest, error)
    lost: float = load_f64(error, 0)
    place: i64 = scale + ilogb(total)
    if lost == 0.0 or place > -1023:
        return ldexp(total, scale)
    if place < -1023:
        # Two or more bits go once more: round to odd before that.
        return ldexp(odd_sum(head, rest), scale)
    # One bit goes. What looks like half of the last place is not: it lies on
    # the side of the lost part.
    if (f64_bits(total) & 1) != 0:
        step: i64 = 1 if (lost > 0.0) == (total > 0.0) else -1
        total = from_bits(f64_bits(total) + step)
    return ldexp(total, scale)


@c_abi_typed_export("fmaf", "f32", ("f32", "f32", "f32"))
def fmaf(left: float, right: float, addend: float) -> float:
    # The product of two binary32 numbers is exact in binary64.
    product: float = f32_widen(left) * f32_widen(right)
    other: float = f32_widen(addend)
    if not is_finite(product) or not is_finite(other):
        return f32_narrow(product + other)
    return f32_narrow(odd_sum(product, other))


@c_abi_typed_export("sqrtf", "f32", ("f32",))
def sqrtf(value: float) -> float:
    if raw_float_is_negative(value):
        set_errno(33)  # EDOM; the hardware sqrt reports FE_INVALID.
    return f32_sqrt(value)


@c_abi_typed_export("ldexpf", "f32", ("f32", "i32"))
def ldexpf(value: float, exponent: i64) -> float:
    return f32_narrow(ldexp(f32_widen(value), exponent))


@c_abi_typed_export("scalbnf", "f32", ("f32", "i32"))
def scalbnf(value: float, exponent: i64) -> float:
    return f32_narrow(ldexp(f32_widen(value), exponent))


@c_abi_typed_export("scalblnf", "f32", ("f32", "long"))
def scalblnf(value: float, exponent: i64) -> float:
    return f32_narrow(scalbln(f32_widen(value), exponent))


@c_abi_typed_export("frexpf", "f32", ("f32", "ptr"))
def frexpf(value: float, exponent: c_ptr) -> float:
    return f32_narrow(frexp(f32_widen(value), exponent))


@c_abi_typed_export("remquof", "f32", ("f32", "f32", "ptr"))
def remquof(value: float, divisor: float, quotient: c_ptr) -> float:
    return f32_narrow(remquo(f32_widen(value), f32_widen(divisor), quotient))


@c_abi_typed_export("ilogbf", "i32", ("f32",))
def ilogbf(value: float) -> i64:
    return ilogb(f32_widen(value))


@c_abi_typed_export("nextafterf", "f32", ("f32", "f32"))
def nextafterf(value: float, toward: float) -> float:
    start: float = f32_widen(value)
    end: float = f32_widen(toward)
    if is_nan(start) or is_nan(end):
        return f32_narrow(start + end)
    if start == end:
        return toward
    if start == 0.0:
        return f32_narrow(copysign(1.401298464324817e-45, end))
    if not is_finite(start):
        return f32_narrow(copysign(3.4028234663852886e+38, start))
    outward: bool = (start < end) == (start > 0.0)
    exponent: i64 = ilogb(start)
    if not outward and abs_double(start) == ldexp(1.0, exponent):
        exponent = exponent - 1
    if exponent < -126:
        exponent = -126
    step: float = copysign(ldexp(1.0, exponent - 23), start)
    return f32_narrow(start + step if outward else start - step)


@c_abi_typed_export("expf", "f32", ("f32",))
def expf(value: float) -> float:
    return f32_narrow(exp(f32_widen(value)))


@c_abi_typed_export("exp2f", "f32", ("f32",))
def exp2f(value: float) -> float:
    return f32_narrow(exp2(f32_widen(value)))


@c_abi_typed_export("expm1f", "f32", ("f32",))
def expm1f(value: float) -> float:
    return f32_narrow(expm1(f32_widen(value)))


@c_abi_typed_export("log10f", "f32", ("f32",))
def log10f(value: float) -> float:
    return f32_narrow(log10(f32_widen(value)))


@c_abi_typed_export("sinhf", "f32", ("f32",))
def sinhf(value: float) -> float:
    return f32_narrow(sinh(f32_widen(value)))


@c_abi_typed_export("coshf", "f32", ("f32",))
def coshf(value: float) -> float:
    return f32_narrow(cosh(f32_widen(value)))


@c_abi_typed_export("tanhf", "f32", ("f32",))
def tanhf(value: float) -> float:
    return f32_narrow(tanh(f32_widen(value)))


@c_abi_typed_export("cbrtf", "f32", ("f32",))
def cbrtf(value: float) -> float:
    return f32_narrow(cbrt(f32_widen(value)))


@c_abi_typed_export("erff", "f32", ("f32",))
def erff(value: float) -> float:
    return f32_narrow(erf(f32_widen(value)))


@c_abi_typed_export("erfcf", "f32", ("f32",))
def erfcf(value: float) -> float:
    return f32_narrow(erfc(f32_widen(value)))


@c_abi_typed_export("floorf", "f32", ("f32",))
def floorf(value: float) -> float:
    return f32_floor(value)


@c_abi_typed_export("nearbyintf", "f32", ("f32",))
def nearbyintf(value: float) -> float:
    return f32_narrow(rint(f32_widen(value)))


@c_abi_typed_export("logbf", "f32", ("f32",))
def logbf(value: float) -> float:
    return f32_narrow(logb(f32_widen(value)))


@c_abi_typed_export("powf", "f32", ("f32", "f32"))
def powf(left: float, right: float) -> float:
    return f32_narrow(pow_double(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("hypotf", "f32", ("f32", "f32"))
def hypotf(left: float, right: float) -> float:
    return f32_narrow(hypot(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("remainderf", "f32", ("f32", "f32"))
def remainderf(left: float, right: float) -> float:
    return f32_narrow(remainder(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("copysignf", "f32", ("f32", "f32"))
def copysignf(magnitude: float, sign: float) -> float:
    return f32_copysign(magnitude, sign)


@c_abi_typed_export("fmaxf", "f32", ("f32", "f32"))
def fmaxf(left: float, right: float) -> float:
    return f32_narrow(fmax(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("fminf", "f32", ("f32", "f32"))
def fminf(left: float, right: float) -> float:
    return f32_narrow(fmin(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("fdimf", "f32", ("f32", "f32"))
def fdimf(left: float, right: float) -> float:
    return f32_narrow(fdim(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("lrintf", "long", ("f32",))
def lrintf(value: float) -> i64:
    return lrint(f32_widen(value))


@c_abi_typed_export("llrintf", "i64", ("f32",))
def llrintf(value: float) -> i64:
    return llrint(f32_widen(value))


@c_abi_typed_export("lroundf", "long", ("f32",))
def lroundf(value: float) -> i64:
    return lround(f32_widen(value))


@c_abi_typed_export("llroundf", "i64", ("f32",))
def llroundf(value: float) -> i64:
    return llround(f32_widen(value))
