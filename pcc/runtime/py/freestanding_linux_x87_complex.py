"""Complex long double functions for Linux x86-64's x87 format.

A finite result is computed in triple-double, far beyond the 64 bits of the
x87 significand, and rounded once in the caller's rounding direction. The
special values of C11 Annex G come from the binary64 functions.

A magnitude is a record of 40 bytes: a triple-double at 0, 8 and 16, a binary
exponent at 24 that keeps the triple inside binary64's range, and 1 at 32 when
the value is negative.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_double, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    f64_bits, f80_load, f80_pair_first, f80_pair_load, f80_pair_second, f80_store, global_addr, i64_to_float,
    load_f64, load_i64, logical_shift_left_i64, logical_shift_right_i64, ptr_add, stack_alloc,
    store_f64, store_i64, float_to_i64, define_global_i64_array,
    x86_fenv_hold, x86_fenv_raise, x86_fenv_restore, x86_fenv_round, x86_fenv_test,
)

__pcc_freestanding__ = True

_td_store = extern("pcc_numeric_td_store", (c_ptr, c_double, c_double, c_double), c_void)
_td_add = extern("pcc_numeric_td_add", (c_ptr, c_ptr, c_double, c_double, c_double), c_void)
_td_mul = extern("pcc_numeric_td_mul", (c_ptr, c_ptr, c_double, c_double, c_double), c_void)
_td_div = extern("pcc_numeric_td_div", (c_ptr, c_ptr, c_ptr), c_void)
_td_expm1_kernel = extern("pcc_numeric_td_expm1_kernel", (c_ptr, c_ptr), c_void)
_td_sincos = extern("pcc_numeric_td_sincos", (c_ptr, c_int64, c_ptr, c_ptr), c_void)
_td_rem_pio2_scaled = extern("pcc_numeric_td_rem_pio2_scaled", (c_int64, c_int64, c_ptr, c_ptr), c_int64)
_power_of_two = extern("pcc_numeric_power_of_two", (c_int64,), c_double)
_hyperbolic_into = extern("pcc_numeric_complex_hyperbolic_into", (c_double, c_double, c_int64, c_ptr), c_void)
_tanh_into = extern("pcc_numeric_complex_tanh_into", (c_double, c_double, c_ptr), c_void)
_tag = extern("pcc_x87_value_tag", (c_ptr,), c_int64)
_write = extern("pcc_x87_write_value", (c_ptr, c_int64, c_int64), c_void)

_INTEGER_BIT: i64 = -9223372036854775808
_QUIET_BIT: i64 = 4611686018427387904
_NEAREST: i64 = 0
_DOWN: i64 = 1
_UP: i64 = 2


@c_abi_export("pcc_x87_complex_double_stand_in")
def _double_stand_in(slot: c_ptr) -> float:
    """A double with the class and sign of the x87 value; 1 for a finite one."""
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    bits: i64 = 4607182418800017408  # 1.0
    if (tag & 32767) == 32767:
        bits = 9218868437227405312  # infinity
        if sig != _INTEGER_BIT:
            bits = 9221120237041090560  # a quiet NaN
            if (sig & _QUIET_BIT) == 0:
                x86_fenv_raise(1)  # FE_INVALID for a signaling NaN.
    elif sig == 0:
        bits = 0
    box = stack_alloc(8)
    store_i64(box, 0, bits | logical_shift_left_i64(tag & 32768, 48))
    return load_f64(box, 0)


@c_abi_export("pcc_x87_complex_widen")
def _widen(out: c_ptr, value: float) -> None:
    """Store a zero, a one, an infinity or a quiet NaN as an x87 value."""
    bits: i64 = f64_bits(value)
    sign: i64 = logical_shift_right_i64(bits, 48) & 32768
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    fraction: i64 = logical_shift_left_i64(bits, 11) | _INTEGER_BIT
    if exponent == 2047:
        _write(out, fraction, 32767 | sign)
    elif exponent == 0:
        _write(out, 0, sign)
    else:
        _write(out, fraction, (exponent + 15360) | sign)


@c_abi_export("pcc_x87_complex_unpack")
def _unpack(slot: c_ptr, out: c_ptr) -> i64:
    """The magnitude of a finite x87 value, normalized; returns its significand."""
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    if exponent == 0:
        exponent = 1
    exponent = exponent - 16383
    store_i64(out, 32, logical_shift_right_i64(tag & 32768, 15))
    if sig != 0:
        while sig > 0:
            sig = logical_shift_left_i64(sig, 1)
            exponent = exponent - 1
    # The leading 53 bits and the other 11 are exact doubles.
    high: float = i64_to_float(logical_shift_right_i64(sig, 11)) * 2.220446049250313e-16
    low: float = i64_to_float(sig & 2047) * 1.0842021724855044e-19
    _td_store(out, high, low, 0.0)
    store_i64(out, 24, exponent)
    return sig


@c_abi_export("pcc_x87_complex_even_square")
def _even_square(out: c_ptr, value: c_ptr, factor: float) -> None:
    """value**2 * factor for a small value; nothing below 2**-1000, which no
    result near one shows but as inexact."""
    shift: i64 = 2 * load_i64(value, 24)
    if shift < -1000:
        _td_store(out, 0.0, 0.0, 0.0)
        return
    _td_mul(out, value, load_f64(value, 0), load_f64(value, 8), load_f64(value, 16))
    _td_mul(out, out, _power_of_two(shift), 0.0, 0.0)
    _td_store(out, load_f64(out, 0) * factor, load_f64(out, 8) * factor, load_f64(out, 16) * factor)


@c_abi_export("pcc_x87_complex_sincos")
def _sincos(slot: c_ptr, sine: c_ptr, cosine: c_ptr) -> None:
    """The sine and cosine of a finite x87 value."""
    sig: i64 = _unpack(slot, sine)
    exponent: i64 = load_i64(sine, 24)
    negative: i64 = load_i64(sine, 32)
    store_i64(cosine, 24, 0)
    store_i64(cosine, 32, 0)
    if sig == 0:
        _td_store(cosine, 1.0, 0.0, 0.0)
        return
    square = stack_alloc(24)
    if exponent < -40:
        # The next terms, x**4 / 120 and x**4 / 24, are below 2**-164.
        _even_square(square, sine, -0.5)
        _td_store(cosine, 1.0, 0.0, 0.0)
        _td_add(cosine, cosine, load_f64(square, 0), load_f64(square, 8), load_f64(square, 16))
        third: float = 0.3333333333333333
        _td_mul(square, square, third, 1.850371707708594e-17, 1.0271626370065257e-33)
        _td_add(square, square, 1.0, 0.0, 0.0)
        _td_mul(sine, sine, load_f64(square, 0), load_f64(square, 8), load_f64(square, 16))
        return
    angle = stack_alloc(24)
    scale: float = 1.0
    quadrant: i64 = 0
    if exponent < 0:
        scale = _power_of_two(exponent)
    if exponent >= 0 or load_f64(sine, 0) * scale > 0.7853981633974483:
        quadrant = _td_rem_pio2_scaled(sig, exponent - 63, global_addr("pcc_x87_two_over_pi_table"), angle)
    else:
        _td_store(angle, load_f64(sine, 0) * scale, load_f64(sine, 8) * scale, load_f64(sine, 16) * scale)
    if (quadrant & 1) == 0:
        _td_sincos(angle, 3, sine, cosine)
    else:
        _td_sincos(angle, 3, cosine, sine)
    # sin(r + k pi/2) is sin r, cos r, -sin r, -cos r; the cosine is one ahead.
    _settle_sign(sine, negative ^ (quadrant >> 1))
    _settle_sign(cosine, ((quadrant + 1) >> 1) & 1)
    store_i64(sine, 24, 0)


@c_abi_export("pcc_x87_complex_settle_sign")
def _settle_sign(value: c_ptr, negative: i64) -> None:
    """Move the triple's own sign to the record's sign."""
    if load_f64(value, 0) < 0.0:
        store_f64(value, 0, 0.0 - load_f64(value, 0))
        store_f64(value, 8, 0.0 - load_f64(value, 8))
        store_f64(value, 16, 0.0 - load_f64(value, 16))
        negative = negative ^ 1
    store_i64(value, 32, negative)


@c_abi_export("pcc_x87_complex_exp")
def _exp(value: c_ptr, out: c_ptr) -> i64:
    """exp(|value|) = (1 + out) * 2**n; returns n. |value| is not below 2**-40
    and an x of 2**15 stands for every larger one, past any x87 result."""
    exponent: i64 = load_i64(value, 24)
    if exponent >= 15:
        _td_store(out, 32768.0, 0.0, 0.0)
    else:
        scale: float = _power_of_two(exponent)
        _td_store(out, load_f64(value, 0) * scale, load_f64(value, 8) * scale, load_f64(value, 16) * scale)
    n: i64 = float_to_i64(load_f64(out, 0) * 1.4426950408889634 + 0.5)
    multiple = stack_alloc(24)
    _td_store(multiple, -0.6931471805599453, -2.3190468138462996e-17, -5.707708438416212e-34)
    _td_mul(multiple, multiple, i64_to_float(n), 0.0, 0.0)
    _td_add(out, out, load_f64(multiple, 0), load_f64(multiple, 8), load_f64(multiple, 16))
    _td_expm1_kernel(out, out)
    return n


@c_abi_export("pcc_x87_complex_sinhcosh")
def _sinhcosh(slot: c_ptr, sinh: c_ptr, cosh: c_ptr) -> i64:
    """The hyperbolic sine and cosine of a finite x87 value; returns n of
    exp(|x|) = E * 2**n. With n above 100 both are E * 2**(n - 1)."""
    sig: i64 = _unpack(slot, sinh)
    store_i64(cosh, 24, 0)
    store_i64(cosh, 32, 0)
    if sig == 0:
        _td_store(cosh, 1.0, 0.0, 0.0)
        return 0
    square = stack_alloc(24)
    if load_i64(sinh, 24) < -40:
        # The next terms, x**4 / 120 and x**4 / 24, are below 2**-164.
        _even_square(square, sinh, 0.5)
        _td_store(cosh, 1.0, 0.0, 0.0)
        _td_add(cosh, cosh, load_f64(square, 0), load_f64(square, 8), load_f64(square, 16))
        third: float = 0.3333333333333333
        _td_mul(square, square, third, 1.850371707708594e-17, 1.0271626370065257e-33)
        _td_add(square, square, 1.0, 0.0, 0.0)
        _td_mul(sinh, sinh, load_f64(square, 0), load_f64(square, 8), load_f64(square, 16))
        return 0
    small = stack_alloc(24)
    power = stack_alloc(24)
    other = stack_alloc(24)
    n: i64 = _exp(sinh, small)
    _td_add(power, small, 1.0, 0.0, 0.0)
    store_i64(sinh, 24, n - 1)
    store_i64(cosh, 24, n - 1)
    if n > 100:
        _td_store(sinh, load_f64(power, 0), load_f64(power, 8), load_f64(power, 16))
        _td_store(cosh, load_f64(power, 0), load_f64(power, 8), load_f64(power, 16))
        return n
    if n == 0:
        # With t = exp(x) - 1: 2 sinh x = t + t / (1 + t), which cancels
        # nothing, and 2 cosh x = 2 + t * t / (1 + t).
        _td_div(other, small, power)
        _td_add(sinh, small, load_f64(other, 0), load_f64(other, 8), load_f64(other, 16))
        _td_mul(cosh, small, load_f64(other, 0), load_f64(other, 8), load_f64(other, 16))
        _td_add(cosh, cosh, 2.0, 0.0, 0.0)
        return 0
    scale: float = _power_of_two(-2 * n)
    _td_store(other, scale, 0.0, 0.0)
    _td_div(other, other, power)
    _td_add(cosh, power, load_f64(other, 0), load_f64(other, 8), load_f64(other, 16))
    _td_add(sinh, power, 0.0 - load_f64(other, 0), 0.0 - load_f64(other, 8), 0.0 - load_f64(other, 16))
    return n


@c_abi_export("pcc_x87_complex_round")
def _round(out: c_ptr, value: c_ptr, inexact: i64, mode: i64) -> i64:
    """Round a magnitude once to the x87 format; returns the exceptions.
    inexact tells of a difference too small for the triple-double."""
    negative: i64 = load_i64(value, 32)
    sign: i64 = logical_shift_left_i64(negative, 15)
    if load_f64(value, 0) == 0.0:
        _write(out, 0, sign)
        return 0
    bits: i64 = f64_bits(load_f64(value, 0))
    top: i64 = (logical_shift_right_i64(bits, 52) & 2047) - 1023
    exponent: i64 = load_i64(value, 24) + top
    # In units of the 64th bit, the leading double is an integer; the other
    # two add an integer part and a rest in [0, 1), a double and a sign.
    scale: float = _power_of_two(63 - top)
    middle: float = load_f64(value, 8) * scale
    last: float = load_f64(value, 16) * scale
    whole: i64 = float_to_i64(middle)
    if i64_to_float(whole) > middle:
        whole = whole - 1
    rest: float = middle - i64_to_float(whole)
    if rest == 0.0 and last < 0.0:
        whole = whole - 1
        rest = 1.0
    sig: i64 = logical_shift_left_i64((bits & 4503599627370495) | 4503599627370496, 11) + whole
    if sig > 0:
        # The rest pulled a power of two below its binade.
        rest = rest + rest
        last = last + last
        sig = logical_shift_left_i64(sig, 1)
        if rest > 1.0 or (rest == 1.0 and last >= 0.0):
            sig = sig + 1
            rest = rest - 1.0
        exponent = exponent - 1
    below: i64 = 0
    if rest != 0.0 or last != 0.0:
        below = 1
        inexact = 1
    half: i64 = -1  # The rest against one half: below, equal or above.
    if rest > 0.5 or (rest == 0.5 and last > 0.0):
        half = 1
    elif rest == 0.5 and last == 0.0:
        half = 0
    tiny: i64 = 0
    if exponent < -16382:
        shift: i64 = -16382 - exponent
        tiny = 1
        dropped: i64 = 1
        above: i64 = -1  # The dropped bits against half a unit, as a sign.
        if shift > 64:
            sig = 0
        elif shift == 64:
            above = sig ^ _INTEGER_BIT
            sig = 0
        else:
            dropped = sig & (logical_shift_left_i64(1, shift) - 1)
            above = dropped - logical_shift_left_i64(1, shift - 1)
            sig = logical_shift_right_i64(sig, shift)
        half = -1
        if above > 0 or (above == 0 and below != 0):
            half = 1
        elif above == 0:
            half = 0
        if dropped != 0:
            below = 1
            inexact = 1
        exponent = -16383
    away: i64 = 0
    if below != 0:
        if mode == _NEAREST:
            if half > 0 or (half == 0 and (sig & 1) != 0):
                away = 1
        elif mode == _DOWN:
            away = negative
        elif mode == _UP:
            away = 1 - negative
    if away != 0:
        sig = sig + 1
        if sig == 0:
            sig = _INTEGER_BIT
            exponent = exponent + 1
    if tiny != 0 and sig < 0:
        exponent = -16382  # Rounded up to the smallest normal number.
    if exponent > 16383:
        if mode == _NEAREST or (mode == _DOWN and negative != 0) or (mode == _UP and negative == 0):
            _write(out, _INTEGER_BIT, 32767 | sign)
        else:
            _write(out, -1, 32766 | sign)
        return 40  # FE_OVERFLOW | FE_INEXACT
    _write(out, sig, (exponent + 16383) | sign)
    if inexact == 0:
        return 0
    if tiny != 0:
        return 48  # FE_UNDERFLOW | FE_INEXACT
    return 32


@c_abi_export("pcc_x87_complex_product")
def _product(out: c_ptr, left: c_ptr, right: c_ptr) -> None:
    store_i64(out, 32, load_i64(left, 32) ^ load_i64(right, 32))
    store_i64(out, 24, load_i64(left, 24) + load_i64(right, 24))
    if load_f64(left, 0) == 0.0 or load_f64(right, 0) == 0.0:
        _td_store(out, 0.0, 0.0, 0.0)
        return
    _td_mul(out, left, load_f64(right, 0), load_f64(right, 8), load_f64(right, 16))


@c_abi_export("pcc_x87_complex_special")
def _special(first: c_ptr, second: c_ptr, function: i64, out: c_ptr) -> None:
    """The results for an operand that is no finite number: zeros, ones,
    infinities and NaNs, which binary64 holds as well."""
    a: float = _double_stand_in(first)
    b: float = _double_stand_in(second)
    if (_tag(first) & 32767) == 32767 and b * b == 1.0:
        # Only the signs of the sine and the cosine of the second matter.
        sine = stack_alloc(40)
        cosine = stack_alloc(40)
        _sincos(second, sine, cosine)
        if load_i64(cosine, 32) != 0:
            b = 2.0
        else:
            b = 1.0
        if load_i64(sine, 32) != 0:
            b = 0.0 - b
    pair = stack_alloc(16)
    if function == 2:
        _tanh_into(a, b, pair)
    else:
        _hyperbolic_into(a, b, function, pair)
    _widen(out, load_f64(pair, 0))
    _widen(ptr_add(out, 16), load_f64(pair, 8))


@c_abi_export("pcc_x87_complex_hyperbolic")
def _hyperbolic(first: c_ptr, second: c_ptr, function: i64, out: c_ptr) -> None:
    """sinh (0), cosh (1) or tanh (2) of first + i second, both parts to out."""
    mode: i64 = x86_fenv_round()
    state: i64 = x86_fenv_hold()
    flags: i64 = 0
    if (_tag(first) & 32767) == 32767 or (_tag(second) & 32767) == 32767:
        invalid_before: i64 = x86_fenv_test(1)
        _special(first, second, function, out)
        flags = x86_fenv_test(1) & ~invalid_before
    else:
        sinh = stack_alloc(40)
        cosh = stack_alloc(40)
        sine = stack_alloc(40)
        cosine = stack_alloc(40)
        real = stack_alloc(40)
        imaginary = stack_alloc(40)
        n: i64 = _sinhcosh(first, sinh, cosh)
        _sincos(second, sine, cosine)
        if function == 0:
            _product(real, sinh, cosine)
            _product(imaginary, cosh, sine)
        elif function == 1:
            _product(real, cosh, cosine)
            _product(imaginary, sinh, sine)
        else:
            _tangent(n, sinh, cosh, sine, cosine, real, imaginary)
        # Of these functions' values only those at zero are x87 numbers.
        inexact: i64 = 1
        if load_i64(first, 0) == 0 and load_i64(second, 0) == 0:
            inexact = 0
        flags = _round(out, real, inexact, mode) | _round(ptr_add(out, 16), imaginary, inexact, mode)
    x86_fenv_restore(state)
    if flags != 0:
        x86_fenv_raise(flags)


@c_abi_export("pcc_x87_complex_tangent")
def _tangent(n: i64, sinh: c_ptr, cosh: c_ptr, sine: c_ptr, cosine: c_ptr, real: c_ptr, imaginary: c_ptr) -> None:
    """tanh(a + ib) = (sinh a cosh a + i sin b cos b) / (sinh(a)**2 + cos(b)**2)."""
    divisor = stack_alloc(40)
    if n > 100:
        # |tanh| is 1 but for 2 cos(2b) exp(-2a), and 1 / (sinh(a)**2 +
        # cos(b)**2) is 4 exp(-2a) as closely.
        _product(imaginary, sine, cosine)
        _td_mul(divisor, cosh, load_f64(cosh, 0), load_f64(cosh, 8), load_f64(cosh, 16))
        _td_div(imaginary, imaginary, divisor)
        store_i64(imaginary, 24, load_i64(imaginary, 24) - 2 * load_i64(cosh, 24))
        beyond: float = -1.0e-45
        if load_i64(sine, 24) == 0 and load_f64(sine, 0) > load_f64(cosine, 0):
            beyond = 1.0e-45
        store_f64(real, 0, 1.0)
        store_f64(real, 8, 0.0)
        store_f64(real, 16, beyond)
        store_i64(real, 24, 0)
        store_i64(real, 32, load_i64(sinh, 32))
        return
    _td_mul(divisor, cosine, load_f64(cosine, 0), load_f64(cosine, 8), load_f64(cosine, 16))
    shift: i64 = 2 * load_i64(sinh, 24)
    if load_f64(sinh, 0) != 0.0 and shift > -900:
        # The cosine of an x87 value is above 2**-80.
        square = stack_alloc(40)
        _td_mul(square, sinh, load_f64(sinh, 0), load_f64(sinh, 8), load_f64(sinh, 16))
        scale: float = _power_of_two(shift)
        _td_add(divisor, divisor, load_f64(square, 0) * scale, load_f64(square, 8) * scale, load_f64(square, 16) * scale)
    _product(real, sinh, cosh)
    if load_f64(real, 0) != 0.0:
        _td_div(real, real, divisor)
    _product(imaginary, sine, cosine)
    if load_f64(imaginary, 0) != 0.0:
        _td_div(imaginary, imaginary, divisor)


@c_abi_typed_export("csinhl", "complex_x87", ("complex_x87",))
def pcc_csinhl(value: complex) -> complex:
    parts = stack_alloc(32)
    out = stack_alloc(32)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _hyperbolic(parts, ptr_add(parts, 16), 0, out)
    return f80_pair_load(out)


@c_abi_typed_export("ccoshl", "complex_x87", ("complex_x87",))
def pcc_ccoshl(value: complex) -> complex:
    parts = stack_alloc(32)
    out = stack_alloc(32)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _hyperbolic(parts, ptr_add(parts, 16), 1, out)
    return f80_pair_load(out)


@c_abi_typed_export("ctanhl", "complex_x87", ("complex_x87",))
def pcc_ctanhl(value: complex) -> complex:
    parts = stack_alloc(32)
    out = stack_alloc(32)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _hyperbolic(parts, ptr_add(parts, 16), 2, out)
    return f80_pair_load(out)


# With z = x + iy: sin z = -i sinh(iz), cos z = cosh(iz), tan z = -i tanh(iz).


@c_abi_typed_export("csinl", "complex_x87", ("complex_x87",))
def pcc_csinl(value: complex) -> complex:
    parts = stack_alloc(32)
    out = stack_alloc(48)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _hyperbolic(ptr_add(parts, 16), parts, 0, out)
    f80_store(ptr_add(out, 32), f80_load(out))
    return f80_pair_load(ptr_add(out, 16))


@c_abi_typed_export("ccosl", "complex_x87", ("complex_x87",))
def pcc_ccosl(value: complex) -> complex:
    parts = stack_alloc(32)
    out = stack_alloc(32)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _write(ptr_add(parts, 16), load_i64(parts, 16), _tag(ptr_add(parts, 16)) ^ 32768)
    _hyperbolic(ptr_add(parts, 16), parts, 1, out)
    return f80_pair_load(out)


@c_abi_typed_export("ctanl", "complex_x87", ("complex_x87",))
def pcc_ctanl(value: complex) -> complex:
    parts = stack_alloc(32)
    out = stack_alloc(48)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _hyperbolic(ptr_add(parts, 16), parts, 2, out)
    f80_store(ptr_add(out, 32), f80_load(out))
    return f80_pair_load(ptr_add(out, 16))


@c_abi_typed_export("conjl", "complex_x87", ("complex_x87",))
def pcc_conjl(value: complex) -> complex:
    parts = stack_alloc(32)
    f80_store(parts, f80_pair_first(value))
    f80_store(ptr_add(parts, 16), f80_pair_second(value))
    _write(ptr_add(parts, 16), load_i64(parts, 16), _tag(ptr_add(parts, 16)) ^ 32768)
    return f80_pair_load(parts)


# The 24-bit digits of 2/pi for every x87 exponent, the first after the point;
# tests/c/test_owned_linux_x87_complex.py computes them again.
define_global_i64_array(
    "pcc_x87_two_over_pi_table",
    0xA2F983, 0x6E4E44, 0x1529FC, 0x2757D1, 0xF534DD, 0xC0DB62, 0x95993C, 0x439041, 0xFE5163, 0xABDEBB,
    0xC561B7, 0x246E3A, 0x424DD2, 0xE00649, 0x2EEA09, 0xD1921C, 0xFE1DEB, 0x1CB129, 0xA73EE8, 0x8235F5,
    0x2EBB44, 0x84E99C, 0x7026B4, 0x5F7E41, 0x3991D6, 0x398353, 0x39F49C, 0x845F8B, 0xBDF928, 0x3B1FF8,
    0x97FFDE, 0x05980F, 0xEF2F11, 0x8B5A0A, 0x6D1F6D, 0x367ECF, 0x27CB09, 0xB74F46, 0x3F669E, 0x5FEA2D,
    0x7527BA, 0xC7EBE5, 0xF17B3D, 0x0739F7, 0x8A5292, 0xEA6BFB, 0x5FB11F, 0x8D5D08, 0x560330, 0x46FC7B,
    0x6BABF0, 0xCFBC20, 0x9AF436, 0x1DA9E3, 0x91615E, 0xE61B08, 0x659985, 0x5F14A0, 0x68408D, 0xFFD880,
    0x4D7327, 0x310606, 0x1556CA, 0x73A8C9, 0x60E27B, 0xC08C6B, 0x47C419, 0xC367CD, 0xDCE809, 0x2A8359,
    0xC4768B, 0x961CA6, 0xDDAF44, 0xD15719, 0x053EA5, 0xFF0705, 0x3F7E33, 0xE832C2, 0xDE4F98, 0x327DBB,
    0xC33D26, 0xEF6B1E, 0x5EF89F, 0x3A1F35, 0xCAF27F, 0x1D87F1, 0x21907C, 0x7C246A, 0xFA6ED5, 0x772D30,
    0x433B15, 0xC614B5, 0x9D19C3, 0xC2C4AD, 0x414D2C, 0x5D000C, 0x467D86, 0x2D71E3, 0x9AC69B, 0x006233,
    0x7CD2B4, 0x97A7B4, 0xD55537, 0xF63ED7, 0x1810A3, 0xFC764D, 0x2A9D64, 0xABD770, 0xF87C63, 0x57B07A,
    0xE71517, 0x5649C0, 0xD9D63B, 0x3884A7, 0xCB2324, 0x778AD6, 0x23545A, 0xB91F00, 0x1B0AF1, 0xDFCE19,
    0xFF319F, 0x6A1E66, 0x615799, 0x47FBAC, 0xD87F7E, 0xB76522, 0x89E832, 0x60BFE6, 0xCDC4EF, 0x09366C,
    0xD43F5D, 0xD7DE16, 0xDE3B58, 0x929BDE, 0x2822D2, 0xE88628, 0x4D58E2, 0x32CAC6, 0x16E308, 0xCB7DE0,
    0x50C017, 0xA71DF3, 0x5BE018, 0x34132E, 0x621283, 0x014883, 0x5B8EF5, 0x7FB0AD, 0xF2E91E, 0x434A48,
    0xD36710, 0xD8DDAA, 0x425FAE, 0xCE616A, 0xA4280A, 0xB499D3, 0xF2A606, 0x7F775C, 0x83C2A3, 0x883C61,
    0x78738A, 0x5A8CAF, 0xBDD76F, 0x63A62D, 0xCBBFF4, 0xEF818D, 0x67C126, 0x45CA55, 0x36D9CA, 0xD2A828,
    0x8D61C2, 0x77C912, 0x142604, 0x9B4612, 0xC459C4, 0x44C5C8, 0x91B24D, 0xF31700, 0xAD43D4, 0xE54929,
    0x10D5FD, 0xFCBE00, 0xCC941E, 0xEECE70, 0xF53E13, 0x80F1EC, 0xC3E7B3, 0x28F8C7, 0x940593, 0x3E71C1,
    0xB3092E, 0xF3450B, 0x9C1288, 0x7B20AB, 0x9FB52E, 0xC29247, 0x2F327B, 0x6D550C, 0x90A772, 0x1FE76B,
    0x96CB31, 0x4A1679, 0xE27941, 0x89DFF4, 0x9794E8, 0x84E6E2, 0x973199, 0x6BED88, 0x365F5F, 0x0EFDBB,
    0xB49A48, 0x6CA467, 0x427271, 0x325D8D, 0xB8159F, 0x09E5BC, 0x25318D, 0x3974F7, 0x1C0530, 0x010C0D,
    0x68084B, 0x58EE2C, 0x90AA47, 0x02E774, 0x24D6BD, 0xA67DF7, 0x72486E, 0xEF169F, 0xA6948E, 0xF691B4,
    0x5153D1, 0xF20ACF, 0x339820, 0x7E4BF5, 0x6863B2, 0x5F3EDD, 0x035D40, 0x7F8985, 0x295255, 0xC06437,
    0x10D86D, 0x324832, 0x754C5B, 0xD4714E, 0x6E5445, 0xC1090B, 0x69F52A, 0xD56614, 0x9D0727, 0x50045D,
    0xDB3BB4, 0xC576EA, 0x17F987, 0x7D6B49, 0xBA271D, 0x296996, 0xACCCC6, 0x5414AD, 0x6AE290, 0x89D988,
    0x50722C, 0xBEA404, 0x940777, 0x7030F3, 0x27FC00, 0xA871EA, 0x49C266, 0x3DE064, 0x83DD97, 0x973FA3,
    0xFD9443, 0x8C860D, 0xDE4131, 0x9D3992, 0x8C70DD, 0xE7B717, 0x3BDF08, 0x2B3715, 0xA0805C, 0x93805A,
    0x921110, 0xD8E80F, 0xAF806C, 0x4BFFDB, 0x0F9038, 0x761859, 0x15A562, 0xBBCB61, 0xB989C7, 0xBD4010,
    0x04F2D2, 0x277549, 0xF6B6EB, 0xBB22DB, 0xAA140A, 0x2F2689, 0x768364, 0x333B09, 0x1A940E, 0xAA3A51,
    0xC2A31D, 0xAEEDAF, 0x12265C, 0x4DC26D, 0x9C7A2D, 0x9756C0, 0x833F03, 0xF6F009, 0x8C402B, 0x99316D,
    0x07B439, 0x15200C, 0x5BC3D8, 0xC492F5, 0x4BADC6, 0xA5CA4E, 0xCD37A7, 0x36A9E6, 0x9492AB, 0x6842DD,
    0xDE6319, 0xEF8C76, 0x528B68, 0x37DBFC, 0xABA1AE, 0x3115DF, 0xA1AE00, 0xDAFB0C, 0x664D64, 0xB705ED,
    0x306529, 0xBF5657, 0x3AFF47, 0xB9F96A, 0xF3BE75, 0xDF9328, 0x3080AB, 0xF68C66, 0x15CB04, 0x0622FA,
    0x1DE4D9, 0xA4B33D, 0x8F1B57, 0x09CD36, 0xE9424E, 0xA4BE13, 0xB52333, 0x1AAAF0, 0xA8654F, 0xA5C1D2,
    0x0F3F0B, 0xCD785B, 0x76F923, 0x048B7B, 0x721789, 0x53A6C6, 0xE26E6F, 0x00EBEF, 0x584A9B, 0xB7DAC4,
    0xBA66AA, 0xCFCF76, 0x1D02D1, 0x2DF1B1, 0xC1998C, 0x77ADC3, 0xDA4886, 0xA05DF7, 0xF480C6, 0x2FF0AC,
    0x9AECDD, 0xBC5C3F, 0x6DDED0, 0x1FC790, 0xB6DB2A, 0x3A25A3, 0x9AAF00, 0x9353AD, 0x0457B6, 0xB42D29,
    0x7E804B, 0xA707DA, 0x0EAA76, 0xA1597B, 0x2A1216, 0x2DB7DC, 0xFDE5FA, 0xFEDB89, 0xFDBE89, 0x6C76E4,
    0xFCA906, 0x70803E, 0x156E85, 0xFF87FD, 0x073E28, 0x336761, 0x86182A, 0xEABD4D, 0xAFE7B3, 0x6E6D8F,
    0x396795, 0x5BBF31, 0x48D784, 0x16DF30, 0x432DC7, 0x356125, 0xCE70C9, 0xB8CB30, 0xFD6CBF, 0xA200A4,
    0xE46C05, 0xA0DD5A, 0x476F21, 0xD21262, 0x845CB9, 0x496170, 0xE0566B, 0x015299, 0x375550, 0xB7D51E,
    0xC4F133, 0x5F6E13, 0xE4305D, 0xA92E85, 0xC3B21D, 0x3632A1, 0xA4B708, 0xD4B1EA, 0x21F716, 0xE4698F,
    0x77FF27, 0x80030C, 0x2D408D, 0xA0CD4F, 0x99A520, 0xD3A2B3, 0x0A5D2F, 0x42F9B4, 0xCBDA11, 0xD0BE7D,
    0xC1DB9B, 0xBD17AB, 0x81A2CA, 0x5C6A08, 0x17552E, 0x550027, 0xF0147F, 0x8607E1, 0x640B14, 0x8D4196,
    0xDEBE87, 0x2AFDDA, 0xB6256B, 0x34897B, 0xFEF305, 0x9EBFB9, 0x4F6A68, 0xA82A4A, 0x5AC44F, 0xBCF82D,
    0x985AD7, 0x95C7F4, 0x8D4D0D, 0xA63A20, 0x5F57A4, 0xB13F14, 0x953880, 0x0120CC, 0x86DD71, 0xB6DEC9,
    0xF560BF, 0x11654D, 0x6B0701, 0xACB08C, 0xD0C0B2, 0x485551, 0x0EFB1E, 0xC37295, 0x3B06A3, 0x3540C0,
    0x7BDC06, 0xCC45E0, 0xFA294E, 0xC8CAD6, 0x41F3E8, 0xDE647C, 0xD8649B, 0x31BED9, 0xC397A4, 0xD45877,
    0xC5E369, 0x13DAF0, 0x3C3ABA, 0x461846, 0x5F7555, 0xF5BDD2, 0xC6926E, 0x5D2EAC, 0xED440E, 0x423E1C,
    0x87C461, 0xE9FD29, 0xF3D6E7, 0xCA7C22, 0x35916F, 0xC5E008, 0x8DD7FF, 0xE26A6E, 0xC6FDB0, 0xC10893,
    0x745D7C, 0xB2AD6B, 0x9D6ECD, 0x7B723E, 0x6A11C6, 0xA9CFF7, 0xDF7329, 0xBAC9B5, 0x5100B7, 0x0DB2E2,
    0x24BA74, 0x607DE5, 0x8AD874, 0x2C150D, 0x0C1881, 0x94667E, 0x162901, 0x767A9F, 0xBEFDFD, 0xEF4556,
    0x367ED9, 0x13D9EC, 0xB9BA8B, 0xFC97C4, 0x27A831, 0xC36EF1, 0x36C594, 0x56A8D8, 0xB5A8B4, 0x0ECCCF,
    0x2D8912, 0x34576F, 0x89562C, 0xE3CE99, 0xB920D6, 0xAA5E6B, 0x9C2A3E, 0xCC5F11, 0x4A0BFD, 0xFBF4E1,
    0x6D3B8E, 0x2C86E2, 0x84D4E9, 0xA9B4FC, 0xD1EEEF, 0xC9352E, 0x61392F, 0x442138, 0xC8D91B, 0x0AFC81,
    0x6A4AFB, 0xD81C2F, 0x84B453, 0x8C994E, 0xCC2254, 0xDC552A, 0xD6C6C0, 0x96190B, 0xB8701A, 0x649569,
    0x605A26, 0xEE523F, 0x0F117F, 0x11B5F4, 0xF5CBFC, 0x2DBC34, 0xEEBC34, 0xCC5DE8, 0x605EDD, 0x9B8E67,
    0xEF3392, 0xB817C9, 0x9B5861, 0xBC57E1, 0xC68351, 0x103ED8, 0x4871DD, 0xDD1C2D, 0xA118AF, 0x462C21,
    0xD7F359, 0x987AD9, 0xC0549E, 0xFA864F, 0xFC0656, 0xAE79E5, 0x362289, 0x22AD38, 0xDC9367, 0xAAE855,
    0x382682, 0x9BE7CA, 0xA40D51, 0xB13399, 0x0ED7A9, 0x480569, 0xF0B265, 0xA7887F, 0x974C88, 0x36D1F9,
    0xB39221, 0x4A827B, 0x21CF98, 0xDC9F40, 0x5547DC, 0x3A74E1, 0x42EB67, 0xDF9DFE, 0x5FD45E, 0xA4677B,
    0x7AACBA, 0xA2F655, 0x23882B, 0x55BA41, 0x086E59, 0x862A21, 0x834739, 0xE6E389, 0xD49EE5, 0x40FB49,
    0xE956FF, 0xCA0F1C, 0x8A59C5, 0x2BFA94, 0xC5C1D3, 0xCFC50F, 0xAE5ADB, 0x86C547, 0x624385, 0x3B8621,
    0x94792C, 0x876110, 0x7B4C2A, 0x1A2C80, 0x12BF43, 0x902688, 0x893C78, 0xE4C4A8, 0x7BDBE5, 0xC23AC4,
    0xEAF426, 0x8A67F7, 0xBF920D, 0x2BA365, 0xB1933D, 0x0B7CBD, 0xDC51A4, 0x63DD27, 0xDDE169, 0x19949A,
    0x9529A8, 0x28CE68, 0xB4ED09, 0x209F44, 0xCA984E, 0x638270, 0x237C7E, 0x32B90F, 0x8EF5A7, 0xE75614,
    0x08F121, 0x2A9DB5, 0x4D7E6F, 0x5119A5, 0xABF9B5, 0xD6DF82, 0x61DD96, 0x023616, 0x9F3AC4, 0xA1A283,
    0x6DED72, 0x7A8D39, 0xA9B882, 0x5C326B, 0x5B2746, 0xED3400, 0x7700D2, 0x55F4FC, 0x4D5901, 0x8071E0,
    0xE13F89, 0xB295F3, 0x64A8F1, 0xAEA74B, 0x38FC4C, 0xEAB2BB,
)
