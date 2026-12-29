"""Freestanding pcc-Python definitions for the residual numeric libc ABI.

These symbols are called by existing pcc-Python runtime modules and the
transitional C-API shim.  Keeping their definitions here removes the vendored
musl object closure from the production archive.  The implementation uses no
managed Python objects and is safe during runtime bootstrap.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export,
    c_abi_typed_export,
    c_int32,
    c_void,
    extern,
)
from pcc.unsafe import (
    cstr,
    define_global_i64_array,
    f64_div,
    f64_bits,
    f64_signbit,
    f64_sqrt,
    f32_narrow,
    f32_widen,
    float_to_i64,
    global_addr,
    i64_to_float,
    load_i32,
    load_f64,
    load_i64,
    load_i8,
    logical_shift_left_i64,
    logical_shift_right_i64,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_f64,
    store_f32,
    store_i32,
    store_i64,
    store_ptr,
    unsigned_div_i64,
    unsigned_greater_i64,
    unsigned_rem_i64,
    volatile_store_i64,
    wrapping_mul_i64,
)

__pcc_freestanding__ = True


pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


@c_abi_typed_export("toupper", "i32", ("i32",))
def pcc_toupper(value: i64) -> i64:
    # The owned runtime currently uses the fixed C locale. Valid inputs are
    # unsigned-char values or EOF; bytes outside ASCII lowercase stay intact.
    if value >= 97 and value <= 122:
        return value - 32
    return value


@c_abi_export("pcc_numeric_ascii_lower")
def _ascii_lower(value: i64) -> i64:
    if value >= 65 and value <= 90:
        return value + 32
    return value


@c_abi_export("pcc_numeric_is_space")
def _is_space(value: i64) -> bool:
    return (
        value == 32
        or value == 9
        or value == 10
        or value == 13
        or value == 11
        or value == 12
    )


@c_abi_typed_export("atoi", "i32", ("ptr",))
def atoi(text) -> i64:
    # The runtime's fixed C locale. ISO C leaves out-of-int-range inputs
    # undefined; accumulate negatively so INT_MIN itself never overflows.
    # This function deliberately does not promise strtol's errno behavior.
    offset: i64 = 0
    byte: i64 = load_i8(text, offset) & 255
    while _is_space(byte):
        offset = offset + 1
        byte = load_i8(text, offset) & 255
    negative: i64 = 0
    if byte == 45 or byte == 43:
        negative = 1 if byte == 45 else 0
        offset = offset + 1
        byte = load_i8(text, offset) & 255
    value: i64 = 0
    while byte >= 48 and byte <= 57:
        value = value * 10 - (byte - 48)
        offset = offset + 1
        byte = load_i8(text, offset) & 255
    if negative != 0:
        return value
    return 0 - value


@c_abi_export("pcc_numeric_match_word")
def _match_word(text, word, length: i64) -> bool:
    index: i64 = 0
    while index < length:
        if _ascii_lower(load_i8(text, index) & 255) != load_i8(word, index):
            return False
        index = index + 1
    return True


@c_abi_export("pcc_numeric_float_from_bits")
def _float_from_bits(bits: i64) -> float:
    slot = stack_alloc(8)
    store_i64(slot, 0, bits)
    return load_f64(slot, 0)


@c_abi_export("pcc_numeric_positive_infinity")
def _positive_infinity() -> float:
    return _float_from_bits(9218868437227405312)


@c_abi_export("pcc_numeric_not_a_number")
def _not_a_number() -> float:
    return _float_from_bits(9221120237041090560)


@c_abi_export("pcc_numeric_nan_result")
def _nan_result(value: float) -> float:
    # Arithmetic propagation preserves a quiet payload and makes a signaling
    # NaN quiet while raising FE_INVALID, as the libm entrypoints require.
    return value + value


@c_abi_export("pcc_numeric_math_invalid")
def _math_invalid(value: float) -> float:
    pcc_errno_set(33)  # EDOM
    zero: float = value - value
    return f64_div(zero, zero)


@c_abi_export("pcc_numeric_math_divzero")
def _math_divzero(negative: i64) -> float:
    pcc_errno_set(34)  # ERANGE
    numerator: float = 1.0
    if negative != 0:
        numerator = -1.0
    return f64_div(numerator, 0.0)


@c_abi_export("pcc_numeric_math_overflow")
def _math_overflow(negative: i64) -> float:
    pcc_errno_set(34)  # ERANGE
    return _math_overflow_value(negative)


@c_abi_export("pcc_numeric_math_overflow_value")
def _math_overflow_value(negative: i64) -> float:
    factor: float = _float_from_bits((1023 + 769) * 4503599627370496)
    if negative != 0:
        factor = 0.0 - factor
    return factor * _float_from_bits((1023 + 769) * 4503599627370496)


@c_abi_export("pcc_numeric_math_underflow")
def _math_underflow(negative: i64) -> float:
    pcc_errno_set(34)  # ERANGE
    return _math_underflow_value(negative)


@c_abi_export("pcc_numeric_math_underflow_value")
def _math_underflow_value(negative: i64) -> float:
    factor: float = _float_from_bits((1023 - 767) * 4503599627370496)
    if negative != 0:
        factor = 0.0 - factor
    return factor * _float_from_bits((1023 - 767) * 4503599627370496)


@c_abi_export("pcc_numeric_is_nan")
def _is_nan(value: float) -> bool:
    bits: i64 = f64_bits(value)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    fraction: i64 = bits & 4503599627370495
    return exponent == 2047 and fraction != 0


@c_abi_export("pcc_numeric_is_signaling_nan")
def _is_signaling_nan(value: float) -> bool:
    bits: i64 = f64_bits(value)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    fraction: i64 = bits & 4503599627370495
    return (
        exponent == 2047
        and fraction != 0
        and (fraction & 2251799813685248) == 0
    )


@c_abi_export("pcc_numeric_is_infinite")
def _is_infinite(value: float) -> bool:
    bits: i64 = f64_bits(value)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    fraction: i64 = bits & 4503599627370495
    return exponent == 2047 and fraction == 0


@c_abi_export("pcc_numeric_absolute")
def _absolute(value: float) -> float:
    bits: i64 = f64_bits(value) & 9223372036854775807
    slot = stack_alloc(8)
    store_i64(slot, 0, bits)
    return load_f64(slot, 0)


@c_abi_export("pcc_numeric_digit_value")
def _digit_value(value: i64) -> i64:
    value = value & 255
    if value >= 48 and value <= 57:
        return value - 48
    if value >= 65 and value <= 70:
        return value - 55
    if value >= 97 and value <= 102:
        return value - 87
    return -1


@c_abi_export("pcc_numeric_small_power10")
def _small_power10(exponent: i64) -> i64:
    value: i64 = 1
    while exponent > 0:
        value = value * 10
        exponent = exponent - 1
    return value


@c_abi_export("pcc_numeric_small_power2")
def _small_power2(exponent: i64) -> i64:
    value: i64 = 1
    while exponent > 0:
        value = value * 2
        exponent = exponent - 1
    return value


@c_abi_export("pcc_numeric_floor_div_positive")
def _floor_div_positive(value: i64, divisor: i64) -> i64:
    if value >= 0:
        return unsigned_div_i64(value, divisor)
    absolute: i64 = 0 - value
    quotient: i64 = unsigned_div_i64(absolute, divisor)
    if unsigned_rem_i64(absolute, divisor) != 0:
        quotient = quotient + 1
    return 0 - quotient


# Unrounded scaling, after Russ Cox, "Floating-Point Printing and Parsing Can
# Be Simple And Fast" (https://research.swtch.com/fp).  An unrounded value u
# stands for a real v >= 0 as floor(4 v), with bit 0 also set when any bit
# below v's half bit is set: u >> 2 is floor(v), bit 1 is the half bit and
# bit 0 is sticky, so floor, ceiling and round-half-even of v are all exact
# from u.  One 64 x 128-bit product against pcc_numeric_pow10_table (defined
# at the end of this module) gives u for x * 2**e * 10**p.


@c_abi_export("pcc_numeric_bit_length")
def _bit_length(value: i64) -> i64:
    # Bits in a positive signed lane: floor(log2 value) + 1.
    length: i64 = 0
    if value >= 4294967296:
        value = logical_shift_right_i64(value, 32)
        length = length + 32
    if value >= 65536:
        value = logical_shift_right_i64(value, 16)
        length = length + 16
    if value >= 256:
        value = logical_shift_right_i64(value, 8)
        length = length + 8
    if value >= 16:
        value = logical_shift_right_i64(value, 4)
        length = length + 4
    if value >= 4:
        value = logical_shift_right_i64(value, 2)
        length = length + 2
    if value >= 2:
        value = logical_shift_right_i64(value, 1)
        length = length + 1
    return length + value


@c_abi_export("pcc_numeric_mul_high")
def _mul_high(left: i64, right: i64) -> i64:
    # High 64 bits of the 128-bit product of two unsigned 64-bit lanes.
    left_low: i64 = left & 4294967295
    left_high: i64 = logical_shift_right_i64(left, 32)
    right_low: i64 = right & 4294967295
    right_high: i64 = logical_shift_right_i64(right, 32)
    low_low: i64 = wrapping_mul_i64(left_low, right_low)
    low_high: i64 = wrapping_mul_i64(left_low, right_high)
    high_low: i64 = wrapping_mul_i64(left_high, right_low)
    high_high: i64 = wrapping_mul_i64(left_high, right_high)
    middle: i64 = (
        logical_shift_right_i64(low_low, 32)
        + (low_high & 4294967295)
        + (high_low & 4294967295)
    )
    return (
        high_high
        + logical_shift_right_i64(low_high, 32)
        + logical_shift_right_i64(high_low, 32)
        + logical_shift_right_i64(middle, 32)
    )


@c_abi_export("pcc_numeric_uscale")
def _uscale(value: i64, binary_exponent: i64, power: i64) -> i64:
    # The unrounded value of value * 2**binary_exponent * 10**power for an
    # unsigned 64-bit ``value`` at (or near) full width, or -1 when the
    # product cannot decide the sticky bit.  The table entry for ``power`` is
    # pm = ceil(10**power / 2**pe), pe = floor(log2 10**power) - 127, so the
    # 192-bit product value * pm exceeds the exact value * 10**power / 2**pe
    # by less than 2**64; callers keep power in [-343, 341].
    log2_power: i64 = (power * 108853) >> 15
    shift: i64 = 0 - (binary_exponent + log2_power + 3)
    entry = ptr_add(global_addr("pcc_numeric_pow10_table"), (power + 343) * 16)
    power_high: i64 = load_i64(entry, 0)
    power_low: i64 = load_i64(entry, 8)
    top: i64 = _mul_high(value, power_high)
    middle: i64 = wrapping_mul_i64(value, power_high)
    middle_sum: i64 = middle + _mul_high(value, power_low)
    if unsigned_greater_i64(middle, middle_sum):
        top = top + 1
    floor4: i64 = logical_shift_right_i64(top, shift)
    if (top & (logical_shift_left_i64(1, shift) - 1)) != 0 or middle_sum != 0:
        # At least 2**64 below the quarter unit outweighs the error: the
        # exact value has the same floor and is inexact.
        return floor4 | 1
    if power >= 0 and power <= 55:
        # pm is exactly 10**power, so the product is exact.
        if wrapping_mul_i64(value, power_low) != 0:
            return floor4 | 1
        return floor4
    if power < 0 and power >= -27:
        # value * 2**e / 10**-power is dyadic exactly when 5**-power
        # divides value; 5**27 still fits a signed lane.
        five: i64 = 1
        count: i64 = 0 - power
        while count > 0:
            five = five * 5
            count = count - 1
        if unsigned_rem_i64(value, five) == 0:
            quotient: i64 = unsigned_div_i64(value, five)
            scale: i64 = binary_exponent + 2 + power
            if scale >= 0:
                return logical_shift_left_i64(quotient, scale)
            scale = 0 - scale
            if scale >= 64:
                return 1
            exact: i64 = logical_shift_right_i64(quotient, scale)
            if (quotient & (logical_shift_left_i64(1, scale) - 1)) != 0:
                return exact | 1
            return exact
    return -1


@c_abi_export("pcc_numeric_shortest_f64")
def _shortest_f64(bits: i64, exponent_out) -> i64:
    # Shortest decimal digits that read back as the finite nonzero double
    # with these bits (sign ignored), nearest to it when several are equally
    # short and even on an exact tie: CPython's repr (David Gay's mode 0).
    # Returns the digits and stores the decimal exponent, so the value is
    # digits * 10**exponent, or returns -1 if uscale declines, which Cox's
    # proof rules out for these inputs.
    biased: i64 = logical_shift_right_i64(bits, 52) & 2047
    fraction: i64 = bits & 4503599627370495
    significand: i64 = fraction
    ulp_exponent: i64 = -1074
    if biased != 0:
        significand = fraction | 4503599627370496
        ulp_exponent = biased - 1075
    zeros: i64 = 64 - _bit_length(significand)
    mantissa: i64 = logical_shift_left_i64(significand, zeros)
    binary_exponent: i64 = ulp_exponent - zeros
    # 10**power times the rounding interval's width lies in [1, 10): the
    # interval holds at most one multiple of ten and at least one integer.
    power: i64 = 0
    lower: i64 = 0
    if fraction == 0 and biased > 1:
        # A power of two: the gap below is half the gap above, and the
        # interval is three quarters of an ulp wide.
        power = 0 - ((ulp_exponent * 631305 - 261663) >> 21)
        lower = mantissa - logical_shift_left_i64(1, zeros - 2)
    else:
        power = 0 - ((ulp_exponent * 78913) >> 18)
        lower = mantissa - logical_shift_left_i64(1, zeros - 1)
    upper: i64 = mantissa + logical_shift_left_i64(1, zeros - 1)
    lower_unrounded: i64 = _uscale(lower, binary_exponent, power)
    upper_unrounded: i64 = _uscale(upper, binary_exponent, power)
    if lower_unrounded < 0 or upper_unrounded < 0:
        return -1
    # Reading rounds a midpoint to the even neighbour, so the interval is
    # closed for an even significand and open for an odd one.
    odd: i64 = significand & 1
    smallest: i64 = (lower_unrounded + odd + 3) >> 2
    largest: i64 = (upper_unrounded - odd) >> 2
    tens: i64 = unsigned_div_i64(largest, 10)
    if tens * 10 >= smallest:
        exponent: i64 = 1 - power
        while unsigned_rem_i64(tens, 10) == 0:
            tens = unsigned_div_i64(tens, 10)
            exponent = exponent + 1
        store_i64(exponent_out, 0, exponent)
        return tens
    digits: i64 = smallest
    if smallest < largest:
        nearest: i64 = _uscale(mantissa, binary_exponent, power)
        if nearest < 0:
            return -1
        digits = (nearest + 1 + (logical_shift_right_i64(nearest, 2) & 1)) >> 2
    store_i64(exponent_out, 0, 0 - power)
    return digits


@c_abi_export("pcc_numeric_decimal_fast")
def _decimal_fast(text, end_pointer, negative: i64, result) -> i64:
    # Read at most 19 significant digits d < 2**63 and an exponent p, and
    # round d * 10**p with one uscale.  Returns 1 after storing the double
    # at ``result`` and the end pointer, or 0 without touching either (or
    # errno) for anything else: more digits, no digits, an exact value below
    # DBL_MIN or a result past DBL_MAX, where the bignum scanner applies
    # ERANGE and subnormal rounding.
    cursor = text
    significand: i64 = 0
    digit_count: i64 = 0
    decimal_exponent: i64 = 0
    got_digit: i64 = 0
    character: i64 = load_i8(cursor, 0) & 255
    while character == 48:
        got_digit = 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
    while character >= 48 and character <= 57:
        if digit_count == 19:
            return 0
        got_digit = 1
        significand = significand * 10 + character - 48
        digit_count = digit_count + 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
    if character == 46:
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
        if digit_count == 0:
            while character == 48:
                got_digit = 1
                decimal_exponent = decimal_exponent - 1
                cursor = ptr_add(cursor, 1)
                character = load_i8(cursor, 0) & 255
        while character >= 48 and character <= 57:
            if digit_count == 19:
                return 0
            got_digit = 1
            significand = significand * 10 + character - 48
            digit_count = digit_count + 1
            decimal_exponent = decimal_exponent - 1
            cursor = ptr_add(cursor, 1)
            character = load_i8(cursor, 0) & 255
    if got_digit == 0 or significand < 0:
        # No digits, or 19 digits at or above 2**63 (the lane wrapped).
        return 0
    if character == 101 or character == 69:
        exponent_cursor = ptr_add(cursor, 1)
        exponent_negative: i64 = 0
        character = load_i8(exponent_cursor, 0) & 255
        if character == 45:
            exponent_negative = 1
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        elif character == 43:
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        exponent_value: i64 = 0
        exponent_digits: i64 = 0
        while character >= 48 and character <= 57:
            exponent_digits = exponent_digits + 1
            if exponent_value < 100000:
                exponent_value = exponent_value * 10 + character - 48
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        if exponent_digits != 0:
            if exponent_negative != 0:
                exponent_value = 0 - exponent_value
            decimal_exponent = decimal_exponent + exponent_value
            cursor = exponent_cursor
    if significand == 0:
        if ptr_is_null(end_pointer) == 0:
            store_ptr(end_pointer, 0, cursor)
        if negative != 0:
            store_f64(result, 0, -0.0)
        else:
            store_f64(result, 0, 0.0)
        return 1
    if decimal_exponent < -343 or decimal_exponent > 341:
        return 0
    # d * 10**p * 2**exponent lies in [2**52, 2**54).
    length: i64 = _bit_length(significand)
    exponent: i64 = 53 - length - ((decimal_exponent * 108853) >> 15)
    unrounded: i64 = _uscale(
        logical_shift_left_i64(significand, 64 - length),
        exponent - 64 + length,
        decimal_exponent,
    )
    if unrounded < 0:
        return 0
    # The exact value's binade, before rounding: below DBL_MIN, subnormal
    # rounding and the scanner's ERANGE (tininess before rounding) apply
    # even when the result rounds up to DBL_MIN.
    exact_biased: i64 = 1075 - exponent
    if logical_shift_right_i64(unrounded, 2) >= 9007199254740992:
        exact_biased = exact_biased + 1
    if exact_biased < 1:
        return 0
    mantissa: i64 = (unrounded + 1 + (logical_shift_right_i64(unrounded, 2) & 1)) >> 2
    if mantissa >= 9007199254740992:
        # Halve the unrounded value, keeping the dropped bit sticky.
        unrounded = logical_shift_right_i64(unrounded, 1) | (unrounded & 1)
        mantissa = (unrounded + 1 + (logical_shift_right_i64(unrounded, 2) & 1)) >> 2
        exponent = exponent - 1
        if mantissa == 9007199254740992:
            mantissa = 4503599627370496
            exponent = exponent - 1
    biased: i64 = 1075 - exponent
    if biased < 1 or biased > 2046:
        return 0
    bits: i64 = logical_shift_left_i64(biased, 52) | (mantissa - 4503599627370496)
    if negative != 0:
        bits = bits | logical_shift_left_i64(1, 63)
    if ptr_is_null(end_pointer) == 0:
        store_ptr(end_pointer, 0, cursor)
    store_f64(result, 0, _float_from_bits(bits))
    return 1


@c_abi_export("pcc_numeric_decimal")
def _decimal(text, original, end_pointer, negative: i64) -> float:
    return _decimal_value(text, original, end_pointer, negative, 0)


@c_abi_export("pcc_numeric_round_binary32")
def _round_binary32(mantissa: i64, width: i64, exponent: i64, sticky: i64, negative: i64) -> float:
    # The scanners keep 53 (decimal) or 32 (hex) leading bits, then
    # the nonzero tail. Round once to 24 bits, even at an exact midpoint.
    # Narrowing a *rounded* double would lose the tail near those points.
    shift: i64 = width - 24
    if exponent + shift < -149:
        shift = -149 - exponent
    if shift > width:
        return _math_underflow(negative)
    unit: i64 = logical_shift_left_i64(1, shift)
    discarded: i64 = mantissa & (unit - 1)
    half: i64 = logical_shift_right_i64(unit, 1)
    rounded: i64 = logical_shift_right_i64(mantissa, shift)
    if discarded > half or (discarded == half and (sticky != 0 or (rounded & 1) != 0)):
        rounded = rounded + 1
    if rounded == 0:
        return _math_underflow(negative)
    scale: i64 = exponent + shift
    if scale > 104 or (scale == 104 and rounded == 16777216):
        return _math_overflow(negative)
    if rounded < 8388608 and (discarded != 0 or sticky != 0):
        pcc_errno_set(34)  # ERANGE for an inexact subnormal.
    value: float = pcc_scalbn(i64_to_float(rounded), scale)
    if negative != 0:
        return 0.0 - value
    return value


@c_abi_export("pcc_numeric_decimal_value")
def _decimal_value(text, original, end_pointer, negative: i64, single: i64) -> float:
    # Multi-precision specialization of musl's decfloat scanner. Base-1e9
    # limbs retain the complete significant input (with sticky truncation only
    # after 1116 decimal digits), then binary scaling and an explicit tail
    # choose the correctly rounded result at the requested precision.
    limbs = stack_alloc(1024)
    cursor = text
    digit_groups: i64 = 0
    group_digits: i64 = 0
    radix_position: i64 = 0
    decimal_digits: i64 = 0
    got_digit: i64 = 0
    got_radix: i64 = 0

    character: i64 = load_i8(cursor, 0) & 255
    while character == 48:
        got_digit: i64 = 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
    if character == 46:
        got_radix: i64 = 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
        while character == 48:
            got_digit: i64 = 1
            radix_position = radix_position - 1
            cursor = ptr_add(cursor, 1)
            character = load_i8(cursor, 0) & 255

    store_i64(limbs, 0, 0)
    while (character >= 48 and character <= 57) or character == 46:
        if character == 46:
            if got_radix != 0:
                break
            got_radix: i64 = 1
            radix_position = decimal_digits
        elif digit_groups < 125:
            decimal_digits = decimal_digits + 1
            digit: i64 = character - 48
            if group_digits != 0:
                store_i64(
                    limbs,
                    digit_groups * 8,
                    load_i64(limbs, digit_groups * 8) * 10 + digit,
                )
            else:
                store_i64(limbs, digit_groups * 8, digit)
            group_digits = group_digits + 1
            if group_digits == 9:
                digit_groups = digit_groups + 1
                group_digits: i64 = 0
            got_digit: i64 = 1
        else:
            decimal_digits = decimal_digits + 1
            if character != 48:
                store_i64(limbs, 124 * 8, load_i64(limbs, 124 * 8) | 1)
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
    if got_radix == 0:
        radix_position = decimal_digits

    if got_digit != 0 and (character == 101 or character == 69):
        exponent_mark = cursor
        exponent_cursor = ptr_add(cursor, 1)
        exponent_negative: i64 = 0
        character = load_i8(exponent_cursor, 0) & 255
        if character == 45:
            exponent_negative: i64 = 1
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        elif character == 43:
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        exponent_value: i64 = 0
        exponent_digits: i64 = 0
        while character >= 48 and character <= 57:
            exponent_digits = exponent_digits + 1
            if exponent_value < 100000:
                exponent_value = exponent_value * 10 + character - 48
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        if exponent_digits != 0:
            if exponent_negative != 0:
                exponent_value = 0 - exponent_value
            radix_position = radix_position + exponent_value
            cursor = exponent_cursor
        else:
            cursor = exponent_mark

    if got_digit == 0:
        pcc_errno_set(22)  # EINVAL, matching the retained musl oracle.
        if ptr_is_null(end_pointer) == 0:
            store_ptr(end_pointer, 0, original)
        return 0.0
    if ptr_is_null(end_pointer) == 0:
        store_ptr(end_pointer, 0, cursor)
    if load_i64(limbs, 0) == 0:
        if negative != 0:
            return -0.0
        return 0.0
    if radix_position > 537:
        return _math_overflow(negative)
    if radix_position < -1180:
        return _math_underflow(negative)

    if group_digits != 0:
        while group_digits < 9:
            store_i64(
                limbs,
                digit_groups * 8,
                load_i64(limbs, digit_groups * 8) * 10,
            )
            group_digits = group_digits + 1
        digit_groups = digit_groups + 1

    first: i64 = 0
    after_last: i64 = digit_groups
    binary_exponent: i64 = 0
    radix: i64 = radix_position
    while load_i64(limbs, (after_last - 1) * 8) == 0:
        after_last = after_last - 1

    remainder9: i64 = 0
    if radix >= 0:
        remainder9 = unsigned_rem_i64(radix, 9)
    else:
        remainder9 = unsigned_rem_i64(0 - radix, 9)
        if remainder9 != 0:
            remainder9 = 9 - remainder9
    if remainder9 != 0:
        divisor: i64 = _small_power10(9 - remainder9)
        carry: i64 = 0
        index: i64 = first
        while index != after_last:
            limb: i64 = load_i64(limbs, index * 8)
            tail: i64 = unsigned_rem_i64(limb, divisor)
            store_i64(
                limbs,
                index * 8,
                unsigned_div_i64(limb, divisor) + carry,
            )
            carry = unsigned_div_i64(1000000000, divisor) * tail
            if index == first and load_i64(limbs, index * 8) == 0:
                first = (first + 1) & 127
                radix = radix - 9
            index = (index + 1) & 127
        if carry != 0:
            store_i64(limbs, after_last * 8, carry)
            after_last = (after_last + 1) & 127
        radix = radix + 9 - remainder9

    while True:
        leading: i64 = load_i64(limbs, first * 8)
        second: i64 = 0
        if ((first + 1) & 127) != after_last:
            second = load_i64(limbs, ((first + 1) & 127) * 8)
        enough: i64 = 0
        if radix > 18:
            enough: i64 = 1
        elif radix == 18:
            if leading > 9007199 or (
                leading == 9007199 and second >= 254740991
            ):
                enough: i64 = 1
        if enough != 0:
            break
        carry: i64 = 0
        index = (after_last - 1) & 127
        while True:
            limb = load_i64(limbs, index * 8)
            combined: i64 = limb * 536870912 + carry
            if combined > 1000000000:
                carry = unsigned_div_i64(combined, 1000000000)
                store_i64(
                    limbs,
                    index * 8,
                    unsigned_rem_i64(combined, 1000000000),
                )
            else:
                carry: i64 = 0
                store_i64(limbs, index * 8, combined)
            if (
                index == ((after_last - 1) & 127)
                and index != first
                and load_i64(limbs, index * 8) == 0
            ):
                after_last = index
            if index == first:
                break
            index = (index - 1) & 127
        binary_exponent = binary_exponent - 29
        if carry != 0:
            radix = radix + 9
            first = (first - 1) & 127
            if first == after_last:
                after_last = (after_last - 1) & 127
                store_i64(
                    limbs,
                    ((after_last - 1) & 127) * 8,
                    load_i64(limbs, ((after_last - 1) & 127) * 8)
                    | load_i64(limbs, after_last * 8),
                )
            store_i64(limbs, first * 8, carry)

    while True:
        threshold_index: i64 = 0
        while threshold_index < 2:
            index = (first + threshold_index) & 127
            threshold: i64 = 9007199
            if threshold_index == 1:
                threshold: i64 = 254740991
            if index == after_last or load_i64(limbs, index * 8) < threshold:
                threshold_index: i64 = 2
                break
            if load_i64(limbs, index * 8) > threshold:
                break
            threshold_index = threshold_index + 1
        if threshold_index == 2 and radix == 18:
            break
        shift: i64 = 1
        if radix > 27:
            shift: i64 = 9
        binary_exponent = binary_exponent + shift
        carry: i64 = 0
        index = first
        while index != after_last:
            limb = load_i64(limbs, index * 8)
            discarded: i64 = limb & (_small_power2(shift) - 1)
            store_i64(
                limbs,
                index * 8,
                logical_shift_right_i64(limb, shift) + carry,
            )
            carry = logical_shift_right_i64(1000000000, shift) * discarded
            if index == first and load_i64(limbs, index * 8) == 0:
                first = (first + 1) & 127
                radix = radix - 9
            index = (index + 1) & 127
        if carry != 0:
            if ((after_last + 1) & 127) != first:
                store_i64(limbs, after_last * 8, carry)
                after_last = (after_last + 1) & 127
            else:
                store_i64(
                    limbs,
                    ((after_last - 1) & 127) * 8,
                    load_i64(limbs, ((after_last - 1) & 127) * 8) | 1,
                )

    assembled: float = 0.0
    assembled_count: i64 = 0
    while assembled_count < 2:
        index = (first + assembled_count) & 127
        if index == after_last:
            store_i64(limbs, after_last * 8, 0)
            after_last = (after_last + 1) & 127
        assembled = 1000000000.0 * assembled + i64_to_float(
            load_i64(limbs, index * 8)
        )
        assembled_count = assembled_count + 1
    if single != 0:
        sticky: i64 = 0
        index = (first + 2) & 127
        while index != after_last:
            if load_i64(limbs, index * 8) != 0:
                sticky = 1
                break
            index = (index + 1) & 127
        return _round_binary32(float_to_i64(assembled), 53, binary_exponent, sticky, negative)
    if negative != 0:
        assembled = 0.0 - assembled

    precision_bits: i64 = 53
    denormal: i64 = 0
    available_bits: i64 = 1127 + binary_exponent
    if precision_bits > available_bits:
        precision_bits = available_bits
        if precision_bits < 0:
            precision_bits: i64 = 0
        denormal: i64 = 1

    fraction: float = 0.0
    bias: float = 0.0
    if precision_bits < 53:
        bias = pcc_scalbn(1.0, 105 - precision_bits)
        if negative != 0:
            bias = 0.0 - bias
        fraction = pcc_fmod(assembled, pcc_scalbn(1.0, 53 - precision_bits))
        assembled = assembled - fraction
        assembled = assembled + bias

    tail_index: i64 = (first + 2) & 127
    if tail_index != after_last:
        tail_limb: i64 = load_i64(limbs, tail_index * 8)
        more_tail: i64 = 0
        if ((tail_index + 1) & 127) != after_last:
            more_tail: i64 = 1
        sign_quarter: float = 0.25
        if negative != 0:
            sign_quarter = -0.25
        if tail_limb < 500000000 and (tail_limb != 0 or more_tail != 0):
            fraction = fraction + sign_quarter
        elif tail_limb > 500000000:
            fraction = fraction + 3.0 * sign_quarter
        elif tail_limb == 500000000:
            if more_tail == 0:
                fraction = fraction + 2.0 * sign_quarter
            else:
                fraction = fraction + 3.0 * sign_quarter
        if 53 - precision_bits >= 2 and pcc_fmod(fraction, 1.0) == 0.0:
            fraction = fraction + 1.0

    assembled = assembled + fraction
    assembled = assembled - bias
    if binary_exponent + 53 > 1019:
        if _absolute(assembled) >= 9007199254740992.0:
            if denormal != 0 and precision_bits == 1127 + binary_exponent:
                denormal: i64 = 0
            assembled = assembled * 0.5
            binary_exponent = binary_exponent + 1
    if binary_exponent + 53 > 1024 or (denormal != 0 and fraction != 0.0):
        pcc_errno_set(34)  # ERANGE
    return pcc_scalbn(assembled, binary_exponent)


@c_abi_export("pcc_numeric_hexadecimal")
def _hexadecimal(text, end_pointer, negative: i64) -> float:
    return _hexadecimal_value(text, end_pointer, negative, 0)


@c_abi_export("pcc_numeric_hexadecimal_value")
def _hexadecimal_value(text, end_pointer, negative: i64, single: i64) -> float:
    cursor = text
    significand: i64 = 0
    fraction: float = 0.0
    scale: float = 1.0
    got_tail: i64 = 0
    got_radix: i64 = 0
    got_digit: i64 = 0
    radix_position: i64 = 0
    digit_count: i64 = 0
    character: i64 = load_i8(cursor, 0) & 255
    while character == 48:
        got_digit: i64 = 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
    if character == 46:
        got_radix: i64 = 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
        while character == 48:
            got_digit: i64 = 1
            radix_position = radix_position - 1
            cursor = ptr_add(cursor, 1)
            character = load_i8(cursor, 0) & 255

    digit: i64 = _digit_value(character)
    while digit >= 0 or character == 46:
        if character == 46:
            if got_radix != 0:
                break
            radix_position = digit_count
            got_radix: i64 = 1
        else:
            got_digit: i64 = 1
            if digit_count < 8:
                significand = significand * 16 + digit
            elif digit_count < 14:
                scale = f64_div(scale, 16.0)
                fraction = fraction + i64_to_float(digit) * scale
            elif digit != 0 and got_tail == 0:
                fraction = fraction + 0.5 * scale
                got_tail: i64 = 1
            digit_count = digit_count + 1
        cursor = ptr_add(cursor, 1)
        character = load_i8(cursor, 0) & 255
        digit = _digit_value(character)
    if got_radix == 0:
        radix_position = digit_count
    while digit_count < 8:
        significand = significand * 16
        digit_count = digit_count + 1

    binary_exponent: i64 = 4 * radix_position - 32
    if character == 112 or character == 80:
        exponent_mark = cursor
        exponent_cursor = ptr_add(cursor, 1)
        exponent_negative: i64 = 0
        character = load_i8(exponent_cursor, 0) & 255
        if character == 45:
            exponent_negative: i64 = 1
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        elif character == 43:
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        exponent_value: i64 = 0
        exponent_digits: i64 = 0
        while character >= 48 and character <= 57:
            exponent_digits = exponent_digits + 1
            if exponent_value < 100000:
                exponent_value = exponent_value * 10 + character - 48
            exponent_cursor = ptr_add(exponent_cursor, 1)
            character = load_i8(exponent_cursor, 0) & 255
        if exponent_digits != 0:
            if exponent_negative != 0:
                exponent_value = 0 - exponent_value
            binary_exponent = binary_exponent + exponent_value
            cursor = exponent_cursor
        else:
            cursor = exponent_mark
    if ptr_is_null(end_pointer) == 0:
        store_ptr(end_pointer, 0, cursor)
    if significand == 0:
        if negative != 0:
            return -0.0
        return 0.0
    if binary_exponent > 1074:
        return _math_overflow(negative)
    if binary_exponent < -1180:
        return _math_underflow(negative)

    while significand < 2147483648:
        if fraction >= 0.5:
            significand = significand + significand + 1
            fraction = fraction + fraction - 1.0
        else:
            significand = significand + significand
            fraction = fraction + fraction
        binary_exponent = binary_exponent - 1

    if single != 0:
        sticky: i64 = 0
        if fraction != 0.0:
            sticky = 1
        return _round_binary32(significand, 32, binary_exponent, sticky, negative)
    precision_bits: i64 = 53
    available_bits: i64 = 32 + binary_exponent + 1074
    if precision_bits > available_bits:
        precision_bits = available_bits
        if precision_bits < 0:
            precision_bits: i64 = 0
    bias: float = 0.0
    if precision_bits < 53:
        bias = pcc_scalbn(1.0, 84 - precision_bits)
        if negative != 0:
            bias = 0.0 - bias
    if precision_bits < 32 and fraction != 0.0 and (significand & 1) == 0:
        significand = significand + 1
        fraction = 0.0
    sign_value: float = 1.0
    if negative != 0:
        sign_value = -1.0
    result: float = bias + sign_value * i64_to_float(significand)
    result = result + sign_value * fraction
    result = result - bias
    if result == 0.0:
        pcc_errno_set(34)  # ERANGE
    return pcc_scalbn(result, binary_exponent)


@c_abi_export("strtod")
def pcc_strtod(text, end_pointer) -> float:
    return _scan_float(text, end_pointer, 0)


@c_abi_typed_export("strtof", "f32", ("ptr", "ptr"))
def pcc_strtof(text, end_pointer) -> float:
    return f32_narrow(_scan_float(text, end_pointer, 1))


@c_abi_export("pcc_numeric_scan_float")
def _scan_float(text, end_pointer, single: i64) -> float:
    original = text
    if ptr_is_null(text) != 0:
        if ptr_is_null(end_pointer) == 0:
            store_ptr(end_pointer, 0, null())
        return 0.0
    while _is_space(load_i8(text, 0) & 255):
        text = ptr_add(text, 1)
    negative: i64 = 0
    if load_i8(text, 0) == 45:
        negative: i64 = 1
        text = ptr_add(text, 1)
    elif load_i8(text, 0) == 43:
        text = ptr_add(text, 1)

    number_start = text
    if _match_word(text, cstr("inf"), 3):
        end = ptr_add(text, 3)
        if _match_word(text, cstr("infinity"), 8):
            end = ptr_add(text, 8)
        if ptr_is_null(end_pointer) == 0:
            store_ptr(end_pointer, 0, end)
        infinity: float = _positive_infinity()
        if negative != 0:
            return 0.0 - infinity
        return infinity
    if _match_word(text, cstr("nan"), 3):
        end = ptr_add(text, 3)
        if load_i8(end, 0) == 40:
            payload = ptr_add(end, 1)
            payload_cursor = payload
            while True:
                character: i64 = load_i8(payload_cursor, 0) & 255
                if (
                    (character >= 48 and character <= 57)
                    or (character >= 65 and character <= 90)
                    or (character >= 97 and character <= 122)
                    or character == 95
                ):
                    payload_cursor = ptr_add(payload_cursor, 1)
                    continue
                if character == 41:
                    end = ptr_add(payload_cursor, 1)
                break
        if ptr_is_null(end_pointer) == 0:
            store_ptr(end_pointer, 0, end)
        return _not_a_number()

    # A hexadecimal prefix is committed only when at least one hexadecimal
    # digit exists on either side of the radix point.  Otherwise decimal
    # scanning consumes the leading zero and leaves the end pointer at 'x'.
    if load_i8(text, 0) == 48 and (
        load_i8(text, 1) == 120 or load_i8(text, 1) == 88
    ):
        hexadecimal_start = ptr_add(text, 2)
        first_hex: i64 = _digit_value(load_i8(hexadecimal_start, 0))
        if first_hex >= 0 or (
            load_i8(hexadecimal_start, 0) == 46
            and _digit_value(load_i8(hexadecimal_start, 1)) >= 0
        ):
            return _hexadecimal_value(hexadecimal_start, end_pointer, negative, single)
    if single != 0:
        return _decimal_value(number_start, original, end_pointer, negative, single)
    fast_result = stack_alloc(8)
    if _decimal_fast(number_start, end_pointer, negative, fast_result) != 0:
        return load_f64(fast_result, 0)
    return _decimal(number_start, original, end_pointer, negative)


# Private C-locale conversion service for the owned string scanner.
@c_abi_export("pcc_numeric_scan_double")
def pcc_numeric_scan_double(text, end_pointer) -> float:
    return pcc_strtod(text, end_pointer)


@c_abi_export("scalbn")
def pcc_scalbn(value: float, exponent: i64) -> float:
    return _scale_binary64(value, exponent, True)


@c_abi_typed_export("ldexp", "f64", ("f64", "i32"))
def pcc_ldexp(value: float, exponent: i64) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value) or value == 0.0:
        return value
    scaled: float = _scale_binary64(value, exponent, False)
    # Unlike the existing scalbn policy, a finite nonzero result (including
    # a subnormal) does not set errno, even when the scaling rounded.
    if _is_infinite(scaled) or scaled == 0.0:
        pcc_errno_set(34)
    return scaled


@c_abi_export("pcc_numeric_scale_binary64")
def _scale_binary64(value: float, exponent: i64, scalbn_errno: bool) -> float:
    # Native C callers pass the second parameter as i32. On the supported ABIs
    # the argument register is zero-extended; recover negative i32 values when
    # this pcc-Python definition is lowered with its internal i64 integer type.
    if exponent >= 2147483648 and exponent <= 4294967295:
        exponent = exponent - 4294967296
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value) or value == 0.0:
        return value

    absolute_bits: i64 = f64_bits(_absolute(value))
    biased_exponent: i64 = logical_shift_right_i64(absolute_bits, 52) & 2047
    input_exponent: i64 = biased_exponent - 1023
    if biased_exponent == 0:
        fraction_bits: i64 = absolute_bits & 4503599627370495
        highest_bit: i64 = -1
        while fraction_bits != 0:
            fraction_bits = logical_shift_right_i64(fraction_bits, 1)
            highest_bit = highest_bit + 1
        input_exponent = highest_bit - 1074
    target_exponent: i64 = input_exponent + exponent
    if target_exponent > 1023:
        if scalbn_errno:
            return _math_overflow(f64_signbit(value))
        return _math_overflow_value(f64_signbit(value))
    if target_exponent < -1075:
        if scalbn_errno:
            return _math_underflow(f64_signbit(value))
        return _math_underflow_value(f64_signbit(value))

    result: float = value
    # Port of musl scalbn: the 2**-969 pre-scaling keeps the final multiply
    # below 2**-53 in the subnormal range and therefore avoids double rounding.
    if exponent > 1023:
        result = result * 8.98846567431158e307
        exponent = exponent - 1023
        if exponent > 1023:
            result = result * 8.98846567431158e307
            exponent = exponent - 1023
            if exponent > 1023:
                exponent: i64 = 1023
    elif exponent < -1022:
        result = result * 2.004168360008973e-292
        exponent = exponent + 969
        if exponent < -1022:
            result = result * 2.004168360008973e-292
            exponent = exponent + 969
            if exponent < -1022:
                exponent: i64 = -1022
    factor_bits: i64 = (1023 + exponent) * 4503599627370496
    factor_slot = stack_alloc(8)
    store_i64(factor_slot, 0, factor_bits)
    scaled: float = result * load_f64(factor_slot, 0)
    if scalbn_errno and (
        _is_infinite(scaled)
        or scaled == 0.0
        or _absolute(scaled) < 2.2250738585072014e-308
    ):
        pcc_errno_set(34)  # ERANGE; the multiply owns the FP flag.
    return scaled


@c_abi_export("fabs")
def pcc_fabs(value: float) -> float:
    return _absolute(value)


@c_abi_export("copysign")
def pcc_copysign(value: float, sign_source: float) -> float:
    # A binary64 sign transfer is not floating-point arithmetic; keep the
    # magnitude and payload bits, including signaling NaNs, untouched.
    magnitude: i64 = f64_bits(value) & 9223372036854775807
    sign: i64 = f64_bits(sign_source) & -9223372036854775808
    return _float_from_bits(magnitude | sign)


@c_abi_export("nextafter")
def pcc_nextafter(value: float, toward: float) -> float:
    # C11 7.12.11.3/F.9.8.3: the adjacent binary64 value is exact and
    # independent of the current rounding direction.  Range exceptions are
    # still observable.  The errno convention matches the GNU/Linux real
    # provider: an exact zero origin raises underflow but preserves errno.
    if _is_nan(value) or _is_nan(toward):
        return value + toward
    if value == toward:
        return toward  # includes both signs of zero
    value_bits: i64 = f64_bits(value)
    sign: i64 = f64_signbit(value)
    if value == 0.0:
        sign = f64_signbit(toward)
        next_bits: i64 = 1
        if sign != 0:
            next_bits = -9223372036854775807
    else:
        next_bits = value_bits
        if (value < toward) == (sign == 0):
            next_bits = next_bits + 1
        else:
            next_bits = next_bits - 1
    magnitude: i64 = next_bits & 9223372036854775807
    if magnitude == 9218868437227405312 and not _is_infinite(value):
        pcc_errno_set(34)
        # The arithmetic witness raises overflow/inexact in every rounding
        # mode; its numerical result may be max finite in directed modes.
        signal: float = _math_overflow_value(sign)
        observed: i64 = f64_bits(signal) & 9223372036854775807
        if observed == 9218868437227405312 or observed == 9218868437227405311:
            return _float_from_bits(next_bits)
        return signal
    if magnitude < 4503599627370496:
        if value != 0.0:
            pcc_errno_set(34)
        # The witness is tiny and inexact even when the exact adjacent
        # result is nonzero. Its possible rounded magnitude is zero or one.
        signal = _math_underflow_value(sign)
        observed = f64_bits(signal) & 9223372036854775807
        if observed <= 1:
            return _float_from_bits(next_bits)
        return signal
    return _float_from_bits(next_bits)


@c_abi_export("trunc")
def pcc_trunc(value: float) -> float:
    # Clearing fraction bits rounds toward zero independently of the active
    # floating-point rounding mode, and preserves negative zero.
    bits: i64 = f64_bits(value)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    if exponent == 2047:
        if (bits & 4503599627370495) != 0:
            return _nan_result(value)
        return value
    if exponent < 1023:
        return _float_from_bits(bits & -9223372036854775808)
    if exponent >= 1075:
        return value
    mask: i64 = -1 << (1075 - exponent)
    return _float_from_bits(bits & mask)


@c_abi_export("frexp")
def pcc_frexp(value: float, exponent_output) -> float:
    bits: i64 = f64_bits(value)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    fraction: i64 = bits & 4503599627370495
    if exponent == 2047:
        store_i32(exponent_output, 0, 0)
        if fraction != 0:
            return _nan_result(value)
        return value
    if exponent == 0:
        if fraction == 0:
            store_i32(exponent_output, 0, 0)
            return value
        # Scaling a nonzero binary64 subnormal by 2**54 is exact. The
        # resulting normal exponent is corrected after extracting its bits.
        scaled: float = value * 18014398509481984.0
        bits = f64_bits(scaled)
        exponent = logical_shift_right_i64(bits, 52) & 2047
        store_i32(exponent_output, 0, exponent - 1076)
    else:
        store_i32(exponent_output, 0, exponent - 1022)
    return _float_from_bits((bits & -9218868437227405313) | 4602678819172646912)


@c_abi_export("modf")
def pcc_modf(value: float, integral_output) -> float:
    bits: i64 = f64_bits(value)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    signed_zero: float = _float_from_bits(bits & -9223372036854775808)
    if exponent == 2047:
        if (bits & 4503599627370495) != 0:
            quiet: float = _nan_result(value)
            store_f64(integral_output, 0, quiet)
            return quiet
        store_f64(integral_output, 0, value)
        return signed_zero
    if exponent < 1023:
        store_f64(integral_output, 0, signed_zero)
        return value
    if exponent >= 1075:
        store_f64(integral_output, 0, value)
        return signed_zero
    integral: float = pcc_trunc(value)
    store_f64(integral_output, 0, integral)
    if f64_bits(integral) == bits:
        return signed_zero
    # For finite nonintegral |value| >= 1, Sterbenz's lemma guarantees
    # this subtraction is exact in every rounding mode.
    return value - integral


@c_abi_export("floor")
def pcc_floor(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0 or _is_infinite(value):
        return value
    absolute: float = _absolute(value)
    # Every binary64 value at or above 2**52 is already integral.
    if absolute >= 4503599627370496.0:
        return value
    truncated: i64 = float_to_i64(value)
    result: float = i64_to_float(truncated)
    if value < result:
        result = result - 1.0
    return result


@c_abi_export("ceil")
def pcc_ceil(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0 or _is_infinite(value):
        return value
    if _absolute(value) >= 4503599627370496.0:
        return value
    truncated: i64 = float_to_i64(value)
    result: float = i64_to_float(truncated)
    if result < value:
        result = result + 1.0
    if result == 0.0 and f64_signbit(value) != 0:
        return -0.0
    return result


@c_abi_export("pcc_numeric_round_ties_even")
def _round_ties_even(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0 or _is_infinite(value):
        return value
    absolute: float = _absolute(value)
    if absolute >= 4503599627370496.0:
        return value
    lower: float = pcc_floor(value)
    fraction: float = value - lower
    rounded: float = lower
    if fraction > 0.5:
        rounded = lower + 1.0
    elif fraction == 0.5:
        lower_integer: i64 = float_to_i64(lower)
        if (lower_integer & 1) != 0:
            rounded = lower + 1.0
    if rounded == 0.0 and f64_signbit(value) != 0:
        return -0.0
    return rounded


@c_abi_export("rint")
def pcc_rint(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0 or _is_infinite(value):
        return value
    absolute: float = _absolute(value)
    if absolute >= 4503599627370496.0:
        return value
    # musl's add/subtract-toint construction delegates the decision to the
    # active hardware rounding mode and naturally raises FE_INEXACT for a
    # finite non-integral operand.  LLVM's strict (non-fast-math) fadd/fsub
    # preserve these operations in both native backends.
    to_integer: float = 4503599627370496.0
    rounded: float = 0.0
    if f64_signbit(value) != 0:
        rounded = value - to_integer
        rounded = rounded + to_integer
    else:
        rounded = value + to_integer
        rounded = rounded - to_integer
    if rounded == 0.0:
        if f64_signbit(value) != 0:
            return -0.0
        return 0.0
    return rounded


@c_abi_export("sqrt")
def pcc_sqrt(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0:
        return value
    if value < 0.0:
        return _math_invalid(value)
    if _is_infinite(value):
        return value

    # The machine instruction is correctly rounded.
    return f64_sqrt(value)


@c_abi_export("pcc_numeric_expansion_grow")
def _expansion_grow(expansion, count: i64, value: float) -> i64:
    # Adds value to the expansion of count binary64 components at
    # expansion, exactly (Shewchuk's GROW-EXPANSION); returns the new
    # count, count + 1. The components do not overlap and grow in
    # magnitude, zeros aside, so the last nonzero one has the sign of the
    # sum.
    index: i64 = 0
    carry: float = value
    while index < count:
        component: float = load_f64(expansion, index * 8)
        total: float = carry + component
        store_f64(expansion, index * 8, _two_sum_error(carry, component))
        carry = total
        index = index + 1
    store_f64(expansion, count * 8, carry)
    return count + 1


@c_abi_export("pcc_numeric_expansion_sign")
def _expansion_sign(expansion, count: i64) -> i64:
    # -1, 0 or 1: the sign of the sum of an expansion.
    index: i64 = count - 1
    while index >= 0:
        component: float = load_f64(expansion, index * 8)
        if component > 0.0:
            return 1
        if component < 0.0:
            return -1
        index = index - 1
    return 0


@c_abi_export("pcc_numeric_hypot_side")
def _hypot_side(a: float, b: float, centre: float, offset: float) -> i64:
    # The sign of a**2 + b**2 - (centre + offset)**2, exactly, for an
    # offset that is a power of two or 0.5 and products that neither
    # overflow nor lose bits to underflow.
    terms = stack_alloc(64)
    count: i64 = 0
    count = _expansion_grow(terms, count, a * a)
    count = _expansion_grow(terms, count, _two_product_error(a, a))
    count = _expansion_grow(terms, count, b * b)
    count = _expansion_grow(terms, count, _two_product_error(b, b))
    count = _expansion_grow(terms, count, 0.0 - centre * centre)
    count = _expansion_grow(terms, count, 0.0 - _two_product_error(centre, centre))
    count = _expansion_grow(terms, count, 0.0 - (offset + offset) * centre)
    count = _expansion_grow(terms, count, 0.0 - offset * offset)
    return _expansion_sign(terms, count)


@c_abi_export("pcc_numeric_hypot_subnormal")
def _hypot_subnormal(a: float, b: float) -> float:
    # hypot for a < 2**-1022: with A = a 2**1074 and B = b 2**1074, both
    # integers below 2**52, the result is R 2**-1074 for R the integer
    # nearest sqrt(A**2 + B**2), below 2**52.5, whatever its binade. No
    # sqrt of a sum of two integer squares is a half-integer, so there is
    # no tie.
    scale: float = _power_of_two(537)
    a = a * scale * scale
    b = b * scale * scale
    nearest: float = pcc_floor(f64_sqrt(a * a + b * b) + 0.5)
    while _hypot_side(a, b, nearest, 0.5) > 0:
        nearest = nearest + 1.0
    while _hypot_side(a, b, nearest, -0.5) < 0:
        nearest = nearest - 1.0
    scale = _power_of_two(-537)
    return nearest * scale * scale


@c_abi_export("hypot")
def pcc_hypot(left: float, right: float) -> float:
    # sqrt(left**2 + right**2), correctly rounded. With a >= b the
    # magnitudes, a scaled to [1, 2) by a power of two: the sum of the
    # exact squares in double-double, its square root to about 2**-102,
    # and the round test at 2**-100. Otherwise the sign of a**2 + b**2 -
    # m**2, exactly, for the midpoint m next to the result decides, and
    # an exact midpoint (a Pythagorean triple) rounds to even.
    a: float = _absolute(left)
    b: float = _absolute(right)
    if _is_infinite(a) or _is_infinite(b):
        if _is_signaling_nan(left):
            _nan_result(left)
        if _is_signaling_nan(right):
            _nan_result(right)
        return _positive_infinity()
    if _is_nan(a) or _is_nan(b):
        return a + b
    if b > a:
        temporary: float = a
        a = b
        b = temporary
    if a == 0.0:
        return 0.0
    # b**2 below 2**-120 of a**2 moves the result by less than 2**-121 of
    # a, so it rounds to a.
    if b * 1152921504606846976.0 < a:
        return a
    result: float = 0.0
    if a < 2.2250738585072014e-308:
        result = _hypot_subnormal(a, b)
        if result < 2.2250738585072014e-308:
            pcc_errno_set(34)  # ERANGE, as for any subnormal result.
        return result
    shift: i64 = 1023 - (logical_shift_right_i64(f64_bits(a), 52) & 2047)
    first: i64 = shift >> 1
    second: i64 = shift - first
    a = a * _power_of_two(first) * _power_of_two(second)
    b = b * _power_of_two(first) * _power_of_two(second)
    square: float = a * a
    other: float = b * b
    sum_high: float = square + other
    sum_low: float = _two_sum_error(square, other) + (
        _two_product_error(a, a) + _two_product_error(b, b)
    )
    root = stack_alloc(16)
    _dd_sqrt(root, sum_high, sum_low)
    high: float = load_f64(root, 0)
    low: float = load_f64(root, 8)
    # Normalized, so that |low| is at most half an ulp of high.
    result = high + low
    low = low - (result - high)
    high = result
    result = _round_test(high, low, high * 7.888609052210118e-31)
    if result != result:
        # The midpoint next to high + low, on the side of low.
        lower: float = high
        if low < 0.0:
            lower = _float_from_bits(f64_bits(high) - 1)
        half: float = _power_of_two(
            (logical_shift_right_i64(f64_bits(lower), 52) & 2047) - 1076
        )
        side: i64 = _hypot_side(a, b, lower, half)
        result = lower
        if side > 0 or (side == 0 and (f64_bits(lower) & 1) != 0):
            result = _float_from_bits(f64_bits(lower) + 1)
    result = result * _power_of_two(0 - first) * _power_of_two(0 - second)
    if _is_infinite(result):
        return _math_overflow(0)
    return result


# Correctly rounded exponentials and logarithms.
#
# exp, exp2, expm1, log, log2, log10, log1p and pow run in two phases
# (Ziv's strategy). A table-driven fast phase gets the value as high + low
# to a relative error below 2**-66 and returns its rounding when everything
# within a 2**-63 bound rounds the same way. Otherwise (about one call in
# five hundred; up to a few in a hundred for expm1 near +-0.01 and for pow
# when |y log x| is in the hundreds) the accurate phase evaluates the
# function in triple-double arithmetic, a value being the unevaluated sum
# of three binary64 numbers, each below half an ulp of the one before, to a
# relative error near 2**-150, and rounds it once, breaking a tie at the
# second component by the sign of the third. Values next to a rounding
# boundary come in families that a double-double, at 2**-100, cannot round:
# exp(j * 2**-53), expm1(2**-52) and (1 + j * 2**-52) ** 1.5 sit between
# 2**-110 and 2**-100 from a midpoint. The accurate phase misrounds only
# values within 2**-150 of one. Exact results and midpoints need no
# precision: exp and log of a rational other than 0 and 1 are irrational,
# and pow rounds its dyadic results exactly in _pow_exact. Host libms are
# close but not exact here (glibc documents about 0.52 ulp; macOS log1p
# misses about one argument in a hundred, exp about two in a thousand), so
# where CPython's result differs, pcc's is the correctly rounded one. A
# double-double comes back through a 16-byte slot (high at 0, low at 8), a
# triple-double through a 24-byte one.


@c_abi_export("pcc_numeric_two_sum_error")
def _two_sum_error(left: float, right: float) -> float:
    # Knuth's TwoSum: left + right == fl(left + right) + error exactly.
    total: float = left + right
    virtual: float = total - left
    return (left - (total - virtual)) + (right - virtual)


@c_abi_export("pcc_numeric_two_product_error")
def _two_product_error(left: float, right: float) -> float:
    # Dekker's TwoProduct: left * right == fl(left * right) + error exactly.
    product: float = left * right
    # Veltkamp splits, inline: callers keep |left|, |right| below 2**995.
    scaled: float = 134217729.0 * left
    left_high: float = scaled - (scaled - left)
    left_low: float = left - left_high
    scaled = 134217729.0 * right
    right_high: float = scaled - (scaled - right)
    right_low: float = right - right_high
    return (
        ((left_high * right_high - product) + left_high * right_low)
        + left_low * right_high
    ) + left_low * right_low


@c_abi_export("pcc_numeric_dd_store")
def _dd_store(out, high: float, low: float) -> None:
    # Normalize high + low, |high| >= |low|, into out.
    total: float = high + low
    store_f64(out, 0, total)
    store_f64(out, 8, low - (total - high))


@c_abi_export("pcc_numeric_td_store")
def _td_store(out, x0: float, x1: float, x2: float) -> None:
    # x0 + x1 + x2 with x0 leading, renormalized exactly into out.
    s: float = x1 + x2
    e2: float = _two_sum_error(x1, x2)
    r0: float = x0 + s
    e1: float = _two_sum_error(x0, s)
    store_f64(out, 0, r0)
    store_f64(out, 8, e1 + e2)
    store_f64(out, 16, _two_sum_error(e1, e2))


@c_abi_export("pcc_numeric_td_add")
def _td_add(out, a, b0: float, b1: float, b2: float) -> None:
    # a + (b0 + b1 + b2) into out, which may be a.
    a0: float = load_f64(a, 0)
    a1: float = load_f64(a, 8)
    a2: float = load_f64(a, 16)
    s0: float = a0 + b0
    e0: float = _two_sum_error(a0, b0)
    s1: float = a1 + b1
    e1: float = _two_sum_error(a1, b1)
    t1: float = s1 + e0
    f1: float = _two_sum_error(s1, e0)
    _td_store(out, s0, t1, f1 + (e1 + (a2 + b2)))


@c_abi_export("pcc_numeric_td_mul")
def _td_mul(out, a, b0: float, b1: float, b2: float) -> None:
    # a * (b0 + b1 + b2) into out, which may be a. Products of order three
    # and beyond, below 2**-159 relative, are dropped.
    a0: float = load_f64(a, 0)
    a1: float = load_f64(a, 8)
    a2: float = load_f64(a, 16)
    p0: float = a0 * b0
    q0: float = _two_product_error(a0, b0)
    p1: float = a0 * b1
    q1: float = _two_product_error(a0, b1)
    p2: float = a1 * b0
    q2: float = _two_product_error(a1, b0)
    s1: float = p1 + p2
    e: float = _two_sum_error(p1, p2)
    t1: float = q0 + s1
    f: float = _two_sum_error(q0, s1)
    _td_store(
        out, p0, t1,
        (e + f) + ((q1 + q2) + (a0 * b2 + (a1 * b1 + a2 * b0))),
    )


@c_abi_export("pcc_numeric_td_round")
def _td_round(a) -> float:
    # a0 + a1 + a2 rounded to nearest. value = h + e1 + e2 exactly, and
    # only a tie in h + e1, which binary64 addition breaks to even, needs
    # e2: then e1 is exactly half the gap and h + 2 * e1 the other side.
    a1: float = load_f64(a, 8)
    a2: float = load_f64(a, 16)
    s: float = a1 + a2
    e2: float = _two_sum_error(a1, a2)
    h: float = load_f64(a, 0) + s
    e1: float = _two_sum_error(load_f64(a, 0), s)
    if (e1 > 0.0 and e2 > 0.0) or (e1 < 0.0 and e2 < 0.0):
        twice: float = e1 + e1
        if _two_sum_error(h, twice) == 0.0:
            return h + twice
    return h


@c_abi_export("pcc_numeric_td_scale")
def _td_scale(a, exponent: i64, subnormal_errno: bool, negative: i64) -> float:
    # round(+-a * 2**exponent) with one rounding, for a positive normalized
    # triple-double; the sign applies before rounding, so directed rounding
    # modes round the signed value. ERANGE on overflow and on a zero
    # result, and on a subnormal one when subnormal_errno.
    top: i64 = exponent + (logical_shift_right_i64(f64_bits(load_f64(a, 0)), 52) & 2047) - 1023
    if top > 1023:
        return _math_overflow(negative)
    if top >= -1022:
        rounded: float = _td_round(a)
        if negative != 0:
            rounded = 0.0 - rounded
        # Exact unless rounding carried the top binade past 2**1024.
        scaled: float = _scale_binary64(rounded, exponent, False)
        if _is_infinite(scaled):
            return _math_overflow(negative)
        return scaled
    if top < -1076:
        return _math_underflow(negative)
    # Below 2**-1022 the grid is 2**-1074: scaled by 2**1022 it is the
    # 2**-52 grid of [1, 2), so sign + value rounds once to it.
    sign: float = 1.0
    if negative != 0:
        sign = -1.0
    factor: float = _scale_binary64(sign, exponent + 1022, False)
    shifted = stack_alloc(24)
    store_f64(shifted, 0, factor * load_f64(a, 0))
    store_f64(shifted, 8, factor * load_f64(a, 8))
    store_f64(shifted, 16, factor * load_f64(a, 16))
    _td_add(shifted, shifted, sign, 0.0, 0.0)
    grid: float = _td_round(shifted)
    # A zero result keeps the sign: -1 + 1 is +0.
    result: float = pcc_copysign(_scale_binary64(grid - sign, -1022, False), sign)
    if (load_f64(shifted, 0) - grid) + load_f64(shifted, 8) + load_f64(shifted, 16) != 0.0:
        # The scaling back is exact, so the inexact subnormal needs its
        # underflow raised. Make the arithmetic result observable: otherwise
        # ordinary dead-code elimination can discard the floating exception.
        volatile_store_i64(stack_alloc(8), 0, f64_bits(_math_underflow_value(negative)))
    if result == 0.0 or (subnormal_errno and _absolute(result) < 2.2250738585072014e-308):
        pcc_errno_set(34)
    return result


@c_abi_export("pcc_numeric_td_expm1_kernel")
def _td_expm1_kernel(out, r) -> None:
    # exp(r) - 1 for |r| < 0.36 into out, which may be r. The Taylor series
    # runs on s = r / 4096 (|s| < 2**-13.5) through 1/11!, whose next term
    # is below 2**-164 relative; E = exp(s) - 1 then goes back up through
    # twelve steps of E * (E + 2).
    s = stack_alloc(24)
    store_f64(s, 0, load_f64(r, 0) * 0.000244140625)
    store_f64(s, 8, load_f64(r, 8) * 0.000244140625)
    store_f64(s, 16, load_f64(r, 16) * 0.000244140625)
    table = global_addr("pcc_numeric_td_factorial_table")
    entry = ptr_add(table, 216)
    store_f64(out, 0, load_f64(entry, 0))
    store_f64(out, 8, load_f64(entry, 8))
    store_f64(out, 16, load_f64(entry, 16))
    offset: i64 = 192
    while offset >= 0:
        entry = ptr_add(table, offset)
        _td_mul(out, s, load_f64(out, 0), load_f64(out, 8), load_f64(out, 16))
        _td_add(out, out, load_f64(entry, 0), load_f64(entry, 8), load_f64(entry, 16))
        offset = offset - 24
    _td_mul(out, s, load_f64(out, 0), load_f64(out, 8), load_f64(out, 16))
    _td_add(out, out, 1.0, 0.0, 0.0)
    _td_mul(out, s, load_f64(out, 0), load_f64(out, 8), load_f64(out, 16))
    step: i64 = 0
    while step < 12:
        e0: float = load_f64(out, 0)
        e1: float = load_f64(out, 8)
        e2: float = load_f64(out, 16)
        _td_add(out, out, 2.0, 0.0, 0.0)
        _td_mul(out, out, e0, e1, e2)
        step = step + 1


@c_abi_export("pcc_numeric_td_exp")
def _td_exp(out, x) -> i64:
    # exp(x) = 2**n * (out's value) for a triple-double x, |x| < 1100, into
    # out, which may be x; n returned. ln2 = L0 + L1 + L2 + L3 with L0, L1
    # and L2 of 42 significant bits, so n * L0, n * L1 and n * L2 are exact
    # for |n| < 2**11.
    nearest: float = _round_ties_even(load_f64(x, 0) * 1.4426950408889634)
    _td_add(out, x, 0.0 - nearest * 0.6931471805598903, 0.0, 0.0)
    _td_add(
        out, out,
        0.0 - nearest * 5.4979230187085024e-14,
        0.0 - nearest * -1.3124698417785365e-27,
        0.0 - nearest * 1.0908259040173159e-41,
    )
    _td_expm1_kernel(out, out)
    _td_add(out, out, 1.0, 0.0, 0.0)
    return float_to_i64(nearest)


@c_abi_export("pcc_numeric_td_log")
def _td_log(out, x) -> None:
    # log(x) for a positive finite triple-double x, into out, which may be
    # x. x = 2**k * M with M in [sqrt(1/2), sqrt(2)) and y the binary64
    # estimate of log(M): log(M) = y + log1p(d), d = M * exp(-y) - 1
    # = (M - 1) + M * (exp(-y) - 1), with M - 1 exact and no cancellation
    # beyond what log(M) itself has; |d| < 2**-52, so log1p(d) is
    # d - d**2/2 + d**3/3 to 2**-156.
    x0: float = load_f64(x, 0)
    x1: float = load_f64(x, 8)
    x2: float = load_f64(x, 16)
    shift: i64 = 0
    if x0 < 2.2250738585072014e-308:
        x0 = x0 * 1.8014398509481984e16
        x1 = x1 * 1.8014398509481984e16
        x2 = x2 * 1.8014398509481984e16
        shift = 54
    binary: i64 = (logical_shift_right_i64(f64_bits(x0), 52) & 2047) - 1023
    factor: float = _scale_binary64(1.0, 0 - binary, False)
    if x0 * factor > 1.4142135623730951:
        binary = binary + 1
        factor = factor * 0.5
    m = stack_alloc(24)
    store_f64(m, 0, x0 * factor)
    store_f64(m, 8, x1 * factor)
    store_f64(m, 16, x2 * factor)
    estimate: float = _log_estimate(load_f64(m, 0))
    d = stack_alloc(24)
    _td_store(d, 0.0 - estimate, 0.0, 0.0)
    _td_expm1_kernel(d, d)
    _td_mul(d, m, load_f64(d, 0), load_f64(d, 8), load_f64(d, 16))
    _td_add(d, d, load_f64(m, 0) - 1.0, load_f64(m, 8), load_f64(m, 16))
    d0: float = load_f64(d, 0)
    _td_add(d, d, d0 * d0 * (-0.5 + d0 * 0.3333333333333333), 0.0, 0.0)
    _td_add(out, d, estimate, 0.0, 0.0)
    k: i64 = binary - shift
    if k != 0:
        # k * ln2: three exact products renormalized exactly, then L3.
        multiple: float = i64_to_float(k)
        _td_store(
            m, multiple * 0.6931471805598903, multiple * 5.4979230187085024e-14,
            multiple * -1.3124698417785365e-27,
        )
        _td_add(m, m, multiple * 1.0908259040173159e-41, 0.0, 0.0)
        _td_add(out, out, load_f64(m, 0), load_f64(m, 8), load_f64(m, 16))


@c_abi_export("pcc_numeric_td_div")
def _td_div(out, a, b) -> None:
    # a / b for triple-doubles into out, which may be a or b: three
    # quotient digits, each from the remainder the ones before leave.
    divisor = stack_alloc(24)
    store_f64(divisor, 0, load_f64(b, 0))
    store_f64(divisor, 8, load_f64(b, 8))
    store_f64(divisor, 16, load_f64(b, 16))
    remainder = stack_alloc(24)
    product = stack_alloc(24)
    first: float = f64_div(load_f64(a, 0), load_f64(divisor, 0))
    _td_mul(product, divisor, first, 0.0, 0.0)
    _td_add(
        remainder, a,
        0.0 - load_f64(product, 0), 0.0 - load_f64(product, 8), 0.0 - load_f64(product, 16),
    )
    second: float = f64_div(load_f64(remainder, 0), load_f64(divisor, 0))
    _td_mul(product, divisor, second, 0.0, 0.0)
    _td_add(
        remainder, remainder,
        0.0 - load_f64(product, 0), 0.0 - load_f64(product, 8), 0.0 - load_f64(product, 16),
    )
    _td_store(out, first, second, f64_div(load_f64(remainder, 0), load_f64(divisor, 0)))


@c_abi_export("pcc_numeric_td_sqrt")
def _td_sqrt(out, a) -> None:
    # sqrt(a) for a positive triple-double into out, which may be a: two
    # Newton steps r + (a - r**2) / (2r) from the binary64 root, the first
    # to about 2**-105 and the second to 2**-158.
    value = stack_alloc(24)
    store_f64(value, 0, load_f64(a, 0))
    store_f64(value, 8, load_f64(a, 8))
    store_f64(value, 16, load_f64(a, 16))
    first: float = f64_sqrt(load_f64(value, 0))
    half_inverse: float = f64_div(0.5, first)
    _td_store(out, first, 0.0, 0.0)
    residual = stack_alloc(24)
    step: i64 = 0
    while step < 2:
        _td_mul(residual, out, load_f64(out, 0), load_f64(out, 8), load_f64(out, 16))
        _td_add(
            residual, value,
            0.0 - load_f64(residual, 0), 0.0 - load_f64(residual, 8),
            0.0 - load_f64(residual, 16),
        )
        _td_mul(residual, residual, half_inverse, 0.0, 0.0)
        _td_add(out, out, load_f64(residual, 0), load_f64(residual, 8), load_f64(residual, 16))
        step = step + 1


@c_abi_export("pcc_numeric_td_log1p")
def _td_log1p(out, u) -> None:
    # log(1 + u) for a triple-double u > -1 into out, which may be u, with
    # a relative error near 2**-150 however small u is. Near zero, with y
    # the binary64 log1p(u0): d = (1 + u) exp(-y) - 1 = u + E + E u for
    # E = exp(-y) - 1, and log(1 + u) = y + d - d**2/2 + d**3/3.
    if _absolute(load_f64(u, 0)) >= 0.25:
        _td_add(out, u, 1.0, 0.0, 0.0)
        _td_log(out, out)
        return
    estimate: float = pcc_log1p(load_f64(u, 0))
    d = stack_alloc(24)
    _td_store(d, 0.0 - estimate, 0.0, 0.0)
    _td_expm1_kernel(d, d)
    e0: float = load_f64(d, 0)
    e1: float = load_f64(d, 8)
    e2: float = load_f64(d, 16)
    _td_mul(d, u, e0, e1, e2)
    _td_add(d, d, e0, e1, e2)
    _td_add(d, d, load_f64(u, 0), load_f64(u, 8), load_f64(u, 16))
    d0: float = load_f64(d, 0)
    _td_add(d, d, d0 * d0 * (-0.5 + d0 * 0.3333333333333333), 0.0, 0.0)
    _td_add(out, d, estimate, 0.0, 0.0)


@c_abi_export("pcc_numeric_round_test")
def _round_test(high: float, low: float, error: float) -> float:
    # high + low rounded to binary64 when every value within error of it
    # rounds the same way, NaN otherwise.
    below: float = high + (low - error)
    above: float = high + (low + error)
    if below == above:
        return below
    return _not_a_number()


@c_abi_export("pcc_numeric_power_of_two")
def _power_of_two(exponent: i64) -> float:
    # 2**exponent for -1022 <= exponent <= 1023.
    return _float_from_bits((exponent + 1023) * 4503599627370496)


@c_abi_export("pcc_numeric_exp_core")
def _exp_core(out, r_high: float, r_low: float, k: i64) -> None:
    # 2**((k mod 64) / 64) * exp(r) for r = r_high + r_low, |r| <= ln2/128
    # plus rounding, into out as a normalized high + low with a relative
    # error below 2**-66: exp(r) = 1 + r + q with q from a degree-7
    # polynomial in binary64, and the product with the table entry exact in
    # its leading part.
    entry = ptr_add(global_addr("pcc_numeric_exp_table"), (k & 63) * 16)
    t_high: float = load_f64(entry, 0)
    t_low: float = load_f64(entry, 8)
    q: float = (r_high * r_high) * (
        0.5 + r_high * (
            0.16666666666666666 + r_high * (
                0.041666666666666664 + r_high * (
                    0.008333333333333333 + r_high * (
                        0.001388888888888889 + r_high * 0.0001984126984126984
                    )
                )
            )
        )
    )
    s: float = r_low + (q + r_low * r_high)
    p_high: float = t_high * r_high
    p_low: float = _two_product_error(t_high, r_high)
    y_high: float = t_high + p_high
    error: float = p_high - (y_high - t_high)
    # The low part carries t_high * s, far above an ulp of y_high:
    # renormalize for callers that divide by or multiply the result.
    _dd_store(out, y_high, error + (p_low + (t_high * s + (t_low + t_low * r_high))))


@c_abi_export("pcc_numeric_exp_fast")
def _exp_fast(out, high: float, low: float) -> i64:
    # exp(high + low) = 2**(k >> 6) * (out's high + low) to a relative error
    # below 2**-66; k returned. |high| < 1400 keeps k below 2**17, so
    # k * C1 and k * C2 (36 significant bits each) are exact, and so is
    # high - k * C1 by Sterbenz's lemma.
    nearest: float = _round_ties_even(high * 92.33248261689366)
    head: float = high - nearest * 0.010830424696223417
    middle: float = nearest * 2.5728046223228848e-14
    r_high: float = head - middle
    r_low: float = _two_sum_error(head, 0.0 - middle) + (
        low - nearest * 4.784126150029144e-26
    )
    k: i64 = float_to_i64(nearest)
    _exp_core(out, r_high, r_low, k)
    return k


@c_abi_export("pcc_numeric_log_fast")
def _log_fast(out, high: float, low: float) -> None:
    # log(high + low) for a positive normal high, into out as a normalized
    # high + low with a relative error below 2**-66. high = 2**k * z with z
    # in [0.6875, 1.375); log(high) = k ln2 - log(invc) + log1p(z invc - 1)
    # with |z invc - 1| <= 2**-7, z invc - 1 exact as a double-double, its
    # square exact, and the cube and beyond in binary64.
    bits: i64 = f64_bits(high)
    shifted: i64 = bits - 4604367669032910848  # bits(0.6875)
    k: i64 = shifted >> 52
    z: float = _float_from_bits(bits - (shifted & -4503599627370496))
    entry = ptr_add(global_addr("pcc_numeric_log_table"), ((shifted >> 45) & 127) * 24)
    inverse: float = load_f64(entry, 0)
    p_high: float = z * inverse
    p_low: float = _two_product_error(z, inverse)
    if low != 0.0:
        p_low = p_low + _scale_binary64(low, 0 - k, False) * inverse
    z_head: float = p_high - 1.0
    z_high: float = z_head + p_low
    z_low: float = _two_sum_error(z_head, p_low)
    square_high: float = z_high * z_high
    square_low: float = _two_product_error(z_high, z_high)
    series: float = 0.3333333333333333 + z_high * (
        -0.25 + z_high * (
            0.2 + z_high * (
                -0.16666666666666666 + z_high * (
                    0.14285714285714285 + z_high * (
                        -0.125 + z_high * (
                            0.1111111111111111 + z_high * (
                                -0.1 + z_high * 0.09090909090909091
                            )
                        )
                    )
                )
            )
        )
    )
    s_high: float = z_high - 0.5 * square_high
    tail: float = ((z_high - s_high) - 0.5 * square_high) + (
        z_low - z_high * z_low - 0.5 * square_low + (square_high * z_high) * series
    )
    multiple: float = i64_to_float(k)
    k_high: float = multiple * 0.6931471805598903
    t_high: float = k_high + load_f64(entry, 8)
    t_error: float = _two_sum_error(k_high, load_f64(entry, 8))
    y_high: float = t_high + s_high
    y_low: float = _two_sum_error(t_high, s_high) + (t_error + (tail + (
        load_f64(entry, 16) + (
            multiple * 5.4979230187085024e-14 + multiple * -1.3124698417785255e-27
        )
    )))
    # tail carries the z**3 terms, far above an ulp of y_high: renormalize.
    _dd_store(out, y_high, y_low)


@c_abi_export("exp")
def pcc_exp(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value):
        if f64_signbit(value) != 0:
            return 0.0
        return value
    if value > 709.79:
        return _math_overflow(0)
    if value < -745.14:
        return _math_underflow(0)
    if _absolute(value) < 5.551115123125783e-17:
        # |x| < 2**-54: 1 + x is the rounded result.
        return 1.0 + value
    result = stack_alloc(24)
    if value > -707.0 and value < 709.0:
        # The result is normal: 2**n scales the rounded value exactly.
        k: i64 = _exp_fast(result, value, 0.0)
        y_high: float = load_f64(result, 0)
        rounded: float = _round_test(y_high, load_f64(result, 8), y_high * 1.0842021724855044e-19)
        if rounded == rounded:
            return rounded * _power_of_two(k >> 6)
    _td_store(result, value, 0.0, 0.0)
    exponent: i64 = _td_exp(result, result)
    return _td_scale(result, exponent, True, 0)


@c_abi_export("exp2")
def pcc_exp2(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value):
        if f64_signbit(value) != 0:
            return 0.0
        return value
    if value >= 1024.0:
        return _math_overflow(0)
    if value <= -1075.0:
        return _math_underflow(0)
    if _absolute(value) < 5.551115123125783e-17:
        # Same binary64 rounded side of one for |x| < 2**-54, without
        # a spurious underflow from multiplying a tiny x by log(2).
        return 1.0 + value

    reduced = stack_alloc(24)
    if value > -1020.0 and value < 1022.0:
        # 2**x = 2**(k/64) * exp(t ln2), t = x - k/64 exact, |t| <= 1/128.
        sixty_fourths: float = _round_ties_even(value * 64.0)
        t: float = value - sixty_fourths * 0.015625
        k: i64 = float_to_i64(sixty_fourths)
        _exp_core(
            reduced, t * 0.6931471805599453,
            _two_product_error(t, 0.6931471805599453) + t * 2.3190468138462996e-17,
            k,
        )
        y_high: float = load_f64(reduced, 0)
        rounded: float = _round_test(y_high, load_f64(reduced, 8), y_high * 1.0842021724855044e-19)
        if rounded == rounded:
            return rounded * _power_of_two(k >> 6)

    nearest: float = _round_ties_even(value)
    exponent: i64 = float_to_i64(nearest)
    fraction: float = value - nearest
    if fraction == 0.0:
        # Exact powers include subnormals down to 2**-1074. IEC 60559
        # default handling requires no underflow/inexact for exact results.
        return _scale_binary64(1.0, exponent, False)

    # 2**x = 2**n * exp(f ln2) with |f| <= 1/2. Linux libm sets errno for
    # a result rounded to zero but not for an inexact nonzero subnormal.
    _td_store(reduced, fraction, 0.0, 0.0)
    _td_mul(reduced, reduced, 0.6931471805599453, 2.3190468138462996e-17, 5.707708438416212e-34)
    exponent = exponent + _td_exp(reduced, reduced)
    return _td_scale(reduced, exponent, False, 0)


@c_abi_export("log")
def pcc_log(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0:
        return _math_divzero(1)
    if value < 0.0:
        return _math_invalid(value)
    if _is_infinite(value):
        return value
    result = stack_alloc(24)
    if value >= 2.2250738585072014e-308:
        _log_fast(result, value, 0.0)
        y_high: float = load_f64(result, 0)
        rounded: float = _round_test(
            y_high, load_f64(result, 8), _absolute(y_high) * 1.0842021724855044e-19
        )
        if rounded == rounded:
            return rounded
    _td_store(result, value, 0.0, 0.0)
    _td_log(result, result)
    return _td_round(result)


@c_abi_export("pcc_numeric_scaled_log")
def _scaled_log(
    value: float, scale_high: float, scale_low: float, scale_tail: float
) -> float:
    # log(x) * scale rounded once, for a positive finite x.
    logarithm = stack_alloc(24)
    if value >= 2.2250738585072014e-308:
        _log_fast(logarithm, value, 0.0)
        log_high: float = load_f64(logarithm, 0)
        product: float = log_high * scale_high
        rounded: float = _round_test(
            product,
            _two_product_error(log_high, scale_high)
            + (log_high * scale_low + load_f64(logarithm, 8) * scale_high),
            _absolute(product) * 1.0842021724855044e-19,
        )
        if rounded == rounded:
            return rounded
    _td_store(logarithm, value, 0.0, 0.0)
    _td_log(logarithm, logarithm)
    _td_mul(logarithm, logarithm, scale_high, scale_low, scale_tail)
    return _td_round(logarithm)


# _log_estimate is a freestanding pcc-Python port of fdlibm's e_log.c (also
# carried by FreeBSD msun and by musl before 2018).
#
# Copyright (C) 2004 by Sun Microsystems, Inc. All rights reserved.
# Permission to use, copy, modify, and distribute this software is freely
# granted, provided that this notice is preserved.


@c_abi_export("pcc_numeric_log_estimate")
def _log_estimate(value: float) -> float:
    # The binary64 log of a positive finite value, within one ulp: the
    # starting point of _td_log's correction.
    # fdlibm e_log.c: value = 2**k * (1 + f) with sqrt(2)/2 < 1 + f < sqrt(2),
    # log(1 + f) = f - f**2/2 + s * (f**2/2 + R) with s = f / (2 + f) and a
    # Remez polynomial R(s**2). The error is below one ulp.
    bits: i64 = f64_bits(value)
    high: i64 = logical_shift_right_i64(bits, 32)
    k: i64 = 0
    if high < 1048576:
        # Subnormal: scale by 2**54.
        k = -54
        value = value * 1.8014398509481984e16
        bits = f64_bits(value)
        high = logical_shift_right_i64(bits, 32)
    k = k + (high >> 20) - 1023
    high = high & 1048575
    # Normalize to [1, 2) or, above sqrt(2), to [0.5, 1) with k + 1.
    half: i64 = (high + 614244) & 1048576
    value = _float_from_bits(
        logical_shift_left_i64(high | (1072693248 - half), 32)
        | (bits & 4294967295)
    )
    k = k + (half >> 20)
    f: float = value - 1.0
    dk: float = i64_to_float(k)
    if ((high + 2) & 1048575) < 3:
        # |f| < 2**-20.
        if f == 0.0:
            if k == 0:
                return 0.0
            return dk * 0.6931471803691238 + dk * 1.9082149292705877e-10
        r_small: float = f * f * (0.5 - 0.3333333333333333 * f)
        if k == 0:
            return f - r_small
        return dk * 0.6931471803691238 - (
            (r_small - dk * 1.9082149292705877e-10) - f
        )
    s: float = f64_div(f, 2.0 + f)
    z: float = s * s
    lower: i64 = high - 398458
    w: float = z * z
    upper: i64 = 440401 - high
    t1: float = w * (
        0.3999999999940942
        + w * (0.22222198432149784 + w * 0.15313837699209373)
    )
    t2: float = z * (
        0.6666666666666735
        + w * (
            0.2857142874366239
            + w * (0.1818357216161805 + w * 0.14798198605116586)
        )
    )
    r: float = t2 + t1
    if (lower | upper) > 0:
        half_square: float = 0.5 * f * f
        if k == 0:
            return f - (half_square - s * (half_square + r))
        return dk * 0.6931471803691238 - (
            (half_square - (s * (half_square + r) + dk * 1.9082149292705877e-10))
            - f
        )
    if k == 0:
        return f - s * (f - r)
    return dk * 0.6931471803691238 - (
        (s * (f - r) - dk * 1.9082149292705877e-10) - f
    )


@c_abi_export("log2")
def pcc_log2(value: float) -> float:
    # Reuse log's domain/NaN/errno behavior before normalization. Reducing
    # first avoids multiplying a rounded large log and makes powers of two
    # exact, including every subnormal power down to 2**-1074.
    if _is_nan(value) or value <= 0.0 or _is_infinite(value):
        return pcc_log(value)
    # log(x) / ln2; powers of two (subnormal ones included) come out exact.
    return _scaled_log(value, 1.4426950408889634, 2.0355273740931033e-17, -1.0614659956117258e-33)


@c_abi_export("log10")
def pcc_log10(value: float) -> float:
    if _is_nan(value) or value <= 0.0 or _is_infinite(value):
        return pcc_log(value)
    # log(x) / ln10; exact powers of ten give exact integers.
    return _scaled_log(value, 0.4342944819032518, 1.098319650216765e-17, 3.717181233110959e-34)


# The Payne-Hanek reducer below is a freestanding pcc-Python port of fdlibm's
# e_rem_pio2.c and k_rem_pio2.c (also carried by musl/msun).
#
# Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
# Developed at SunSoft, a Sun Microsystems, Inc. business.
# Permission to use, copy, modify, and distribute this software is freely
# granted, provided that this notice is preserved.


@c_abi_export("pcc_numeric_two_over_pi_column")
def _two_over_pi_column(table, x0: i64, x1: i64, x2: i64, column: i64) -> i64:
    # x0 d_column + x1 d_(column+1) + x2 d_(column+2) for the 24-bit digits
    # d_j of 2/pi in table, zero before the first: below 3 * 2**48.
    total: i64 = 0
    if column >= 0:
        total = x0 * load_i64(table, column * 8)
    if column >= -1:
        total = total + x1 * load_i64(table, column * 8 + 8)
    if column >= -2:
        total = total + x2 * load_i64(table, column * 8 + 16)
    return total


@c_abi_export("pcc_numeric_rem_pio2_columns")
def _rem_pio2_columns(mantissa: i64, exponent: i64, table, columns) -> i64:
    # The digits of v * 2/pi for v = m 2**e > pi/4 (Payne and Hanek), into
    # twelve i64 at columns; returns s, the binary exponent of the first
    # digit's unit. The mantissa m is any unsigned 64-bit integer. With m in
    # 24-bit digits x0, x1, x2 and 2/pi in 24-bit digits d_j of weight
    # 2**(-24 (j + 1)), the product is the sum of columns
    # c_n = x0 d_n + x1 d_(n+1) + x2 d_(n+2) of weight 2**(e - 24 (n + 1)).
    # The twelve from the first of weight below 4 are kept: higher ones are
    # multiples of 4, lower ones add less than 2**-237. They carry into
    # 24-bit digits, exactly in i64; digit t has weight 2**(s - 24 t).
    x0: i64 = mantissa & 16777215
    x1: i64 = logical_shift_right_i64(mantissa, 24) & 16777215
    x2: i64 = logical_shift_right_i64(mantissa, 48)
    first: i64 = _floor_div_positive(exponent + 238, 24) - 10
    index: i64 = 0
    while index < 12:
        store_i64(columns, index * 8, _two_over_pi_column(table, x0, x1, x2, first + index))
        index = index + 1
    index = 11
    while index > 0:
        column: i64 = load_i64(columns, index * 8)
        store_i64(columns, index * 8, column & 16777215)
        store_i64(columns, (index - 1) * 8, load_i64(columns, (index - 1) * 8) + (column >> 24))
        index = index - 1
    store_i64(columns, 0, load_i64(columns, 0) & 16777215)
    return exponent - 24 * (first + 1)


@c_abi_export("pcc_numeric_rem_pio2_leading")
def _rem_pio2_leading(columns, shift: i64, out) -> float:
    # From the two leading digits: k mod 4, returned, and the top of the
    # fraction in [-1/2, 1/2], into out.
    leading: float = i64_to_float(
        load_i64(columns, 0) * 16777216 + load_i64(columns, 8)
    ) * _power_of_two(shift - 24)
    leading = leading - 4.0 * pcc_floor(leading * 0.25)
    nearest: float = pcc_floor(leading + 0.5)
    store_f64(out, 0, leading - nearest)
    return nearest


@c_abi_export("pcc_numeric_td_rem_pio2")
def _td_rem_pio2(value: float, out) -> i64:
    # value - k pi/2 for |value| > pi/4 into out as a triple-double; returns
    # k mod 4. |value - k pi/2| > 2**-62 for every binary64, so the fraction
    # keeps about 2**-155 of relative accuracy for the product with pi/2.
    bits: i64 = f64_bits(_absolute(value))
    quadrant: i64 = _td_rem_pio2_scaled(
        (bits & 4503599627370495) | 4503599627370496,
        (logical_shift_right_i64(bits, 52) & 2047) - 1075,
        global_addr("pcc_numeric_two_over_pi_table"), out,
    )
    if f64_signbit(value) != 0:
        store_f64(out, 0, 0.0 - load_f64(out, 0))
        store_f64(out, 8, 0.0 - load_f64(out, 8))
        store_f64(out, 16, 0.0 - load_f64(out, 16))
        quadrant = (0 - quadrant) & 3
    return quadrant


@c_abi_export("pcc_numeric_td_rem_pio2_scaled")
def _td_rem_pio2_scaled(mantissa: i64, exponent: i64, table, out) -> i64:
    # As _td_rem_pio2, for v = mantissa * 2**exponent > pi/4 and the digits
    # of 2/pi in table. The ten digits after the two leading ones join the
    # top of the fraction in triple-double, as their complement when the
    # fraction is negative so that nothing cancels.
    columns = stack_alloc(96)
    shift: i64 = _rem_pio2_columns(mantissa, exponent, table, columns)
    nearest: float = _rem_pio2_leading(columns, shift, out)
    leading: float = load_f64(out, 0)
    fraction = stack_alloc(24)
    index: i64 = 2
    if leading >= 0.0:
        _td_store(fraction, leading, 0.0, 0.0)
        while index < 12:
            _td_add(
                fraction, fraction,
                i64_to_float(load_i64(columns, index * 8)) * _power_of_two(shift - 24 * index),
                0.0, 0.0,
            )
            index = index + 1
    else:
        # -fraction = (|leading| - u) + (u - digits), u = 2**(shift - 24).
        _td_store(fraction, (0.0 - leading) - _power_of_two(shift - 24), 0.0, 0.0)
        while index < 12:
            _td_add(
                fraction, fraction,
                i64_to_float(16777215 - load_i64(columns, index * 8))
                * _power_of_two(shift - 24 * index),
                0.0, 0.0,
            )
            index = index + 1
        _td_add(fraction, fraction, _power_of_two(shift - 264), 0.0, 0.0)
        store_f64(fraction, 0, 0.0 - load_f64(fraction, 0))
        store_f64(fraction, 8, 0.0 - load_f64(fraction, 8))
        store_f64(fraction, 16, 0.0 - load_f64(fraction, 16))
    _td_mul(out, fraction, 1.5707963267948966, 6.123233995736766e-17, -1.4973849048591698e-33)
    return float_to_i64(nearest) & 3


@c_abi_export("pcc_numeric_dd_rem_pio2")
def _dd_rem_pio2(value: float, out) -> i64:
    # value - k pi/2 for |value| > pi/4 into out as a normalized high + low
    # with a relative error below 2**-100; returns k mod 4. As
    # _td_rem_pio2 with digits 2 to 7 summed in double-double: the rest
    # adds less than 2**-166, which is 2**-104 of the smallest fraction.
    columns = stack_alloc(96)
    bits: i64 = f64_bits(_absolute(value))
    shift: i64 = _rem_pio2_columns(
        (bits & 4503599627370495) | 4503599627370496,
        (logical_shift_right_i64(bits, 52) & 2047) - 1075,
        global_addr("pcc_numeric_two_over_pi_table"), columns,
    )
    nearest: float = _rem_pio2_leading(columns, shift, out)
    leading: float = load_f64(out, 0)
    negative: i64 = f64_signbit(value)
    high: float = leading
    low: float = 0.0
    term: float = 0.0
    index: i64 = 2
    if leading >= 0.0:
        while index < 8:
            term = i64_to_float(load_i64(columns, index * 8)) * _power_of_two(shift - 24 * index)
            low = low + _two_sum_error(high, term)
            high = high + term
            index = index + 1
    else:
        negative = negative ^ 1
        high = (0.0 - leading) - _power_of_two(shift - 24)
        while index < 8:
            term = i64_to_float(16777215 - load_i64(columns, index * 8)) * _power_of_two(
                shift - 24 * index
            )
            low = low + _two_sum_error(high, term)
            high = high + term
            index = index + 1
        term = _power_of_two(shift - 168)
        low = low + _two_sum_error(high, term)
        high = high + term
    fraction: float = high + low
    low = low - (fraction - high)
    high = fraction * 1.5707963267948966
    low = _two_product_error(fraction, 1.5707963267948966) + (
        fraction * 6.123233995736766e-17 + low * 1.5707963267948966
    )
    fraction = high + low
    low = low - (fraction - high)
    if negative != 0:
        fraction = 0.0 - fraction
        low = 0.0 - low
    store_f64(out, 0, fraction)
    store_f64(out, 8, low)
    quadrant: i64 = float_to_i64(nearest) & 3
    if f64_signbit(value) != 0:
        quadrant = (0 - quadrant) & 3
    return quadrant


@c_abi_export("pcc_numeric_trig_fast_reduce")
def _trig_fast_reduce(value: float, out) -> i64:
    # value - k pi/2 for pi/4 < |value| < 2**20 into out as a normalized
    # high + low; returns k. pi/2 is three 33-bit pieces, whose products
    # with |k| < 2**20 are exact, and a fourth whose product is formed
    # exactly; the 2**-160 of pi/2 left over and the low part's roundings
    # keep the error below 2**-139 + 2**-104 |r|, and |r| > 2**-61 below
    # 2**20.
    nearest: float = pcc_floor(value * 0.6366197723675814 + 0.5)
    high: float = value - nearest * 1.5707963267341256
    product: float = nearest * 6.077100506303966e-11
    next_high: float = high - product
    low: float = _two_sum_error(high, 0.0 - product)
    high = next_high
    product = nearest * 2.0222662487111665e-21
    next_high = high - product
    low = low + _two_sum_error(high, 0.0 - product)
    high = next_high
    product = nearest * 8.4784276603689e-32
    next_high = high - product
    low = low + (
        _two_sum_error(high, 0.0 - product)
        - _two_product_error(nearest, 8.4784276603689e-32)
    )
    high = next_high
    result: float = high + low
    store_f64(out, 0, result)
    store_f64(out, 8, low - (result - high))
    return float_to_i64(nearest)


@c_abi_export("pcc_numeric_trig_fast_kernel")
def _trig_fast_kernel(high: float, low: float, want: i64, out) -> None:
    # sin (want & 1) and cos (want & 2) of a normalized high + low,
    # |r| <= pi/4 + 2**-30, into out as double-doubles: sin at 0 and 8, cos
    # at 16 and 24. With a = i/256 the nearest table point and d = r - a,
    # |d| <= 2**-9: sin(a + d) = sin a + cos a sin d + sin a (cos d - 1) and
    # cos(a + d) = cos a - sin a sin d + cos a (cos d - 1), with sin d - d
    # (below 2**-19.6 of d) and cos d - 1 (below 2**-19) in binary64, whose
    # roundings and products stay below 2**-69 of the result; only cos a d
    # and sin a d are formed exactly. The callers' round test allows 2**-67.
    negative: i64 = 0
    if high < 0.0:
        negative = 1
        high = 0.0 - high
        low = 0.0 - low
    index: i64 = float_to_i64(high * 256.0 + 0.5)
    d_high: float = high - i64_to_float(index) * 0.00390625
    # Renormalized, because low may be 2**-45 of d_high and the series
    # below take it to first order only.
    total: float = d_high + low
    d_low: float = low - (total - d_high)
    d_high = total
    z: float = d_high * d_high
    # sin d = d_high + s_low, cos d - 1 = m_high + m_low.
    s_low: float = d_low * (1.0 - 0.5 * z) + d_high * z * (
        -0.16666666666666666 + z * (0.008333333333333333 - z * 0.0001984126984126984)
    )
    m_high: float = -0.5 * z
    m_low: float = z * z * (0.041666666666666664 - z * 0.001388888888888889) - d_high * d_low
    sine_high: float = 0.0
    sine_low: float = 0.0
    cosine_high: float = 0.0
    cosine_low: float = 0.0
    first: float = 0.0
    second: float = 0.0
    product: float = 0.0
    square: float = 0.0
    tail: float = 0.0
    if index == 0:
        sine_high = d_high + s_low
        sine_low = s_low - (sine_high - d_high)
        first = 1.0 + m_high
        tail = _two_sum_error(1.0, m_high) + m_low
        cosine_high = first + tail
        cosine_low = tail - (cosine_high - first)
    else:
        entry = ptr_add(global_addr("pcc_numeric_trig_sincos_table"), index * 32)
        sa_high: float = load_f64(entry, 0)
        sa_low: float = load_f64(entry, 8)
        ca_high: float = load_f64(entry, 16)
        ca_low: float = load_f64(entry, 24)
        if (want & 1) != 0:
            product = ca_high * d_high
            square = sa_high * m_high
            first = sa_high + product
            second = first + square
            tail = (
                (_two_sum_error(sa_high, product) + _two_sum_error(first, square))
                + _two_product_error(ca_high, d_high)
            ) + (
                (sa_low + ca_low * d_high)
                + (ca_high * s_low + (sa_high * m_low + sa_low * m_high))
            )
            sine_high = second + tail
            sine_low = tail - (sine_high - second)
        if (want & 2) != 0:
            product = (0.0 - sa_high) * d_high
            square = ca_high * m_high
            first = ca_high + product
            second = first + square
            tail = (
                (_two_sum_error(ca_high, product) + _two_sum_error(first, square))
                + _two_product_error(0.0 - sa_high, d_high)
            ) + (
                (ca_low - sa_low * d_high)
                + ((ca_high * m_low + ca_low * m_high) - sa_high * s_low)
            )
            cosine_high = second + tail
            cosine_low = tail - (cosine_high - second)
    if negative != 0:
        sine_high = 0.0 - sine_high
        sine_low = 0.0 - sine_low
    store_f64(out, 0, sine_high)
    store_f64(out, 8, sine_low)
    store_f64(out, 16, cosine_high)
    store_f64(out, 24, cosine_low)


@c_abi_export("pcc_numeric_td_sincos")
def _td_sincos(r, want: i64, sine, cosine) -> None:
    # sin (want & 1) and cos (want & 2) of a triple-double |r| <= pi/4 +
    # 2**-30 into sine and cosine by their Taylor series through 1/39! and
    # 1/38!, whose next terms are below 2**-170; Horner in -r**2.
    square = stack_alloc(24)
    _td_mul(square, r, load_f64(r, 0), load_f64(r, 8), load_f64(r, 16))
    z0: float = 0.0 - load_f64(square, 0)
    z1: float = 0.0 - load_f64(square, 8)
    z2: float = 0.0 - load_f64(square, 16)
    table = global_addr("pcc_numeric_td_factorial_table")
    entry = ptr_add(table, 888)
    k: i64 = 0
    if (want & 1) != 0:
        store_f64(sine, 0, load_f64(entry, 0))
        store_f64(sine, 8, load_f64(entry, 8))
        store_f64(sine, 16, load_f64(entry, 16))
        k = 37
        while k >= 3:
            entry = ptr_add(table, (k - 2) * 24)
            _td_mul(sine, sine, z0, z1, z2)
            _td_add(sine, sine, load_f64(entry, 0), load_f64(entry, 8), load_f64(entry, 16))
            k = k - 2
        _td_mul(sine, sine, z0, z1, z2)
        _td_add(sine, sine, 1.0, 0.0, 0.0)
        _td_mul(sine, sine, load_f64(r, 0), load_f64(r, 8), load_f64(r, 16))
    if (want & 2) != 0:
        entry = ptr_add(table, 864)
        store_f64(cosine, 0, load_f64(entry, 0))
        store_f64(cosine, 8, load_f64(entry, 8))
        store_f64(cosine, 16, load_f64(entry, 16))
        k = 36
        while k >= 2:
            entry = ptr_add(table, (k - 2) * 24)
            _td_mul(cosine, cosine, z0, z1, z2)
            _td_add(cosine, cosine, load_f64(entry, 0), load_f64(entry, 8), load_f64(entry, 16))
            k = k - 2
        _td_mul(cosine, cosine, z0, z1, z2)
        _td_add(cosine, cosine, 1.0, 0.0, 0.0)


@c_abi_export("pcc_numeric_trig_accurate")
def _trig_accurate(value: float, which: i64) -> float:
    # sin (which 0), cos (1) or tan (2) of a finite value in triple-double,
    # rounded once.
    r = stack_alloc(24)
    quadrant: i64 = 0
    if _absolute(value) > 0.7853981633974483:
        quadrant = _td_rem_pio2(value, r)
    else:
        _td_store(r, value, 0.0, 0.0)
    sine = stack_alloc(24)
    cosine = stack_alloc(24)
    if which == 2:
        _td_sincos(r, 3, sine, cosine)
        if (quadrant & 1) != 0:
            # tan = -cos / sin.
            _td_div(cosine, cosine, sine)
            return 0.0 - _td_round(cosine)
        _td_div(sine, sine, cosine)
        return _td_round(sine)
    lane: i64 = (quadrant + which) & 3
    result: float = 0.0
    if (lane & 1) == 0:
        _td_sincos(r, 1, sine, cosine)
        result = _td_round(sine)
    else:
        _td_sincos(r, 2, sine, cosine)
        result = _td_round(cosine)
    if (lane & 2) != 0:
        return 0.0 - result
    return result


@c_abi_export("pcc_numeric_trig")
def _trig(value: float, which: i64) -> float:
    # sin (which 0), cos (1) or tan (2) of a finite value: the fast phase in
    # double-double, rounded when the round test decides, otherwise
    # _trig_accurate. The reductions err by less than 2**-100 and the
    # kernel by less than 2**-69, so the round test allows 2**-67, and
    # 2**-66 for the quotient of tan.
    magnitude: float = _absolute(value)
    reduction = stack_alloc(24)
    quadrant: i64 = 0
    high: float = value
    low: float = 0.0
    if magnitude > 0.7853981633974483:
        if magnitude < 1048576.0:
            quadrant = _trig_fast_reduce(value, reduction)
        else:
            quadrant = _dd_rem_pio2(value, reduction)
        high = load_f64(reduction, 0)
        low = load_f64(reduction, 8)
    kernel = stack_alloc(32)
    rounded: float = 0.0
    if which == 2:
        _trig_fast_kernel(high, low, 3, kernel)
        pair = stack_alloc(16)
        if (quadrant & 1) != 0:
            _dd_div(
                pair, 0.0 - load_f64(kernel, 16), 0.0 - load_f64(kernel, 24),
                load_f64(kernel, 0), load_f64(kernel, 8),
            )
        else:
            _dd_div(
                pair, load_f64(kernel, 0), load_f64(kernel, 8),
                load_f64(kernel, 16), load_f64(kernel, 24),
            )
        quotient: float = load_f64(pair, 0)
        rounded = _round_test(
            quotient, load_f64(pair, 8), _absolute(quotient) * 1.3552527156068805e-20
        )
    else:
        lane: i64 = (quadrant + which) & 3
        offset: i64 = 0
        if (lane & 1) == 0:
            _trig_fast_kernel(high, low, 1, kernel)
        else:
            _trig_fast_kernel(high, low, 2, kernel)
            offset = 16
        result_high: float = load_f64(kernel, offset)
        rounded = _round_test(
            result_high, load_f64(kernel, offset + 8),
            _absolute(result_high) * 6.776263578034403e-21,
        )
        if (lane & 2) != 0:
            rounded = 0.0 - rounded
    if rounded == rounded:
        return rounded
    return _trig_accurate(value, which)


# sin, cos and tan round correctly: a fast phase in double-double (the
# reduction by Cody and Waite below 2**20 and by _dd_rem_pio2 above, then a
# table of sin and cos at i/256) whose result goes through the round test,
# and a triple-double phase for the rest.


@c_abi_export("sin")
def pcc_sin(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value):
        return _math_invalid(value)
    if _absolute(value) < 1.4901161193847656e-08:
        # sin x = x - x**3/6 rounds to x below 2**-26.
        return value
    return _trig(value, 0)


@c_abi_export("cos")
def pcc_cos(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value):
        return _math_invalid(value)
    if _absolute(value) < 7.450580596923828e-09:
        # cos x = 1 - x**2/2 rounds to 1 below 2**-27.
        return 1.0
    return _trig(value, 1)


@c_abi_export("tan")
def pcc_tan(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value):
        return _math_invalid(value)
    if _absolute(value) < 7.450580596923828e-09:
        # tan x = x + x**3/3 rounds to x below 2**-27.
        return value
    return _trig(value, 2)


@c_abi_export("pcc_numeric_atan_dd")
def _atan_dd(high: float, low: float, out) -> None:
    # atan(high + low) for 0 <= high + low <= 1 + 2**-50 into out as a
    # double-double: atan a from a table at a = i/256 plus atan t for
    # t = (u - a) / (1 + u a), |t| <= 2**-9, with atan t - t (below
    # 2**-19.6 of t) in binary64. The relative error stays below 2**-69;
    # the callers' round test allows 2**-67 or 2**-66.
    index: i64 = float_to_i64(high * 256.0 + 0.5)
    offset: float = i64_to_float(index) * 0.00390625
    n_high: float = high - offset
    total: float = n_high + low
    n_low: float = low - (total - n_high)
    product: float = high * offset
    _dd_div(
        out, total, n_low, 1.0 + product,
        _two_sum_error(1.0, product) + (_two_product_error(high, offset) + low * offset),
    )
    t_high: float = load_f64(out, 0)
    z: float = t_high * t_high
    rest: float = load_f64(out, 8) * (1.0 - z) + t_high * z * (
        -0.3333333333333333 + z * (0.2 - z * 0.14285714285714285)
    )
    entry = ptr_add(global_addr("pcc_numeric_atan_table"), index * 16)
    a_high: float = load_f64(entry, 0)
    first: float = a_high + t_high
    tail: float = _two_sum_error(a_high, t_high) + (load_f64(entry, 8) + rest)
    result: float = first + tail
    store_f64(out, 0, result)
    store_f64(out, 8, tail - (result - first))


@c_abi_export("pcc_numeric_dd_minus")
def _dd_minus(out, c_high: float, c_low: float, high: float, low: float) -> None:
    # (c_high + c_low) - (high + low) into out, normalized, for a result
    # not far below c_high.
    difference: float = c_high - high
    tail: float = _two_sum_error(c_high, 0.0 - high) + (c_low - low)
    result: float = difference + tail
    store_f64(out, 0, result)
    store_f64(out, 8, tail - (result - difference))


@c_abi_export("pcc_numeric_td_minus")
def _td_minus(out, c0: float, c1: float, c2: float) -> None:
    # (c0 + c1 + c2) - out into out.
    store_f64(out, 0, 0.0 - load_f64(out, 0))
    store_f64(out, 8, 0.0 - load_f64(out, 8))
    store_f64(out, 16, 0.0 - load_f64(out, 16))
    _td_add(out, out, c0, c1, c2)


@c_abi_export("pcc_numeric_atan_td")
def _atan_td(u, out) -> None:
    # atan of a triple-double 0 <= u <= 1 into out: y0 from _atan_dd, then
    # y0 + (u cos y0 - sin y0) / (cos y0 + u sin y0), which is
    # y0 + tan(y - y0) and differs from y by (y - y0)**3/3, below 2**-200
    # of y.
    pair = stack_alloc(16)
    _atan_dd(load_f64(u, 0), load_f64(u, 8) + load_f64(u, 16), pair)
    angle = stack_alloc(24)
    _td_store(angle, load_f64(pair, 0), load_f64(pair, 8), 0.0)
    sine = stack_alloc(24)
    cosine = stack_alloc(24)
    _td_sincos(angle, 3, sine, cosine)
    numerator = stack_alloc(24)
    _td_mul(numerator, u, load_f64(cosine, 0), load_f64(cosine, 8), load_f64(cosine, 16))
    _td_add(
        numerator, numerator,
        0.0 - load_f64(sine, 0), 0.0 - load_f64(sine, 8), 0.0 - load_f64(sine, 16),
    )
    denominator = stack_alloc(24)
    _td_mul(denominator, u, load_f64(sine, 0), load_f64(sine, 8), load_f64(sine, 16))
    _td_add(
        denominator, denominator,
        load_f64(cosine, 0), load_f64(cosine, 8), load_f64(cosine, 16),
    )
    _td_div(numerator, numerator, denominator)
    _td_add(out, angle, load_f64(numerator, 0), load_f64(numerator, 8), load_f64(numerator, 16))


# atan, asin, acos and atan2 round correctly the same way: the fast phase
# reduces to atan u for 0 <= u <= 1 in double-double (through 1/x, through
# u = x / sqrt(1 - x**2), or for |x| > 1/2 through
# v = sqrt((1 - |x|) / (1 + |x|)) with asin x = pi/2 - 2 atan v and
# acos x = 2 atan v), and the accurate phase repeats that in triple-double.


@c_abi_export("atan")
def pcc_atan(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    magnitude: float = _absolute(value)
    if magnitude < 7.450580596923828e-09:
        # atan x = x - x**3/3 rounds to x below 2**-27.
        return value
    if magnitude > 18014398509481984.0:
        # pi/2 - 1/x rounds to the binary64 below pi/2 above 2**54.
        return pcc_copysign(1.5707963267948966, value)
    u_high: float = magnitude
    u_low: float = 0.0
    if magnitude > 1.0:
        u_high = f64_div(1.0, magnitude)
        u_low = f64_div(
            (1.0 - magnitude * u_high) - _two_product_error(magnitude, u_high), magnitude
        )
    pair = stack_alloc(16)
    _atan_dd(u_high, u_low, pair)
    if magnitude > 1.0:
        _dd_minus(pair, 1.5707963267948966, 6.123233995736766e-17, load_f64(pair, 0), load_f64(pair, 8))
    high: float = load_f64(pair, 0)
    rounded: float = _round_test(high, load_f64(pair, 8), high * 6.776263578034403e-21)
    if rounded != rounded:
        u = stack_alloc(24)
        _td_store(u, magnitude, 0.0, 0.0)
        if magnitude > 1.0:
            divisor = stack_alloc(24)
            _td_store(divisor, magnitude, 0.0, 0.0)
            _td_store(u, 1.0, 0.0, 0.0)
            _td_div(u, u, divisor)
        angle = stack_alloc(24)
        _atan_td(u, angle)
        if magnitude > 1.0:
            _td_minus(angle, 1.5707963267948966, 6.123233995736766e-17, -1.4973849048591698e-33)
        rounded = _td_round(angle)
    return pcc_copysign(rounded, value)


@c_abi_export("pcc_numeric_asin_acos")
def _asin_acos(value: float, cosine: i64) -> float:
    # asin (cosine 0) or acos (cosine 1) of a value with
    # 2**-57 <= |value| < 1.
    magnitude: float = _absolute(value)
    pair = stack_alloc(16)
    square: float = 0.0
    if magnitude <= 0.5:
        # atan(x / sqrt(1 - x**2)), with 1 - x**2 from exact products.
        square = magnitude * magnitude
        _dd_sqrt(
            pair, 1.0 - square,
            _two_sum_error(1.0, 0.0 - square) - _two_product_error(magnitude, magnitude),
        )
        _dd_div(pair, magnitude, 0.0, load_f64(pair, 0), load_f64(pair, 8))
        _atan_dd(load_f64(pair, 0), load_f64(pair, 8), pair)
        if value < 0.0:
            store_f64(pair, 0, 0.0 - load_f64(pair, 0))
            store_f64(pair, 8, 0.0 - load_f64(pair, 8))
        if cosine != 0:
            _dd_minus(pair, 1.5707963267948966, 6.123233995736766e-17, load_f64(pair, 0), load_f64(pair, 8))
    else:
        # 2 atan v for v = sqrt((1 - |x|) / (1 + |x|)), 1 - |x| exact.
        _dd_div(pair, 1.0 - magnitude, 0.0, 1.0 + magnitude, _two_sum_error(1.0, magnitude))
        _dd_sqrt(pair, load_f64(pair, 0), load_f64(pair, 8))
        _atan_dd(load_f64(pair, 0), load_f64(pair, 8), pair)
        store_f64(pair, 0, 2.0 * load_f64(pair, 0))
        store_f64(pair, 8, 2.0 * load_f64(pair, 8))
        if cosine == 0:
            _dd_minus(pair, 1.5707963267948966, 6.123233995736766e-17, load_f64(pair, 0), load_f64(pair, 8))
            if value < 0.0:
                store_f64(pair, 0, 0.0 - load_f64(pair, 0))
                store_f64(pair, 8, 0.0 - load_f64(pair, 8))
        elif value < 0.0:
            _dd_minus(pair, 3.141592653589793, 1.2246467991473532e-16, load_f64(pair, 0), load_f64(pair, 8))
    high: float = load_f64(pair, 0)
    rounded: float = _round_test(high, load_f64(pair, 8), _absolute(high) * 1.3552527156068805e-20)
    if rounded == rounded:
        return rounded
    u = stack_alloc(24)
    angle = stack_alloc(24)
    if magnitude <= 0.5:
        square = magnitude * magnitude
        _td_store(u, 1.0, 0.0 - square, 0.0 - _two_product_error(magnitude, magnitude))
        _td_sqrt(u, u)
        _td_store(angle, magnitude, 0.0, 0.0)
        _td_div(u, angle, u)
        _atan_td(u, angle)
        if value < 0.0:
            store_f64(angle, 0, 0.0 - load_f64(angle, 0))
            store_f64(angle, 8, 0.0 - load_f64(angle, 8))
            store_f64(angle, 16, 0.0 - load_f64(angle, 16))
        if cosine != 0:
            _td_minus(angle, 1.5707963267948966, 6.123233995736766e-17, -1.4973849048591698e-33)
        return _td_round(angle)
    _td_store(u, 1.0 - magnitude, 0.0, 0.0)
    _td_store(angle, 1.0 + magnitude, _two_sum_error(1.0, magnitude), 0.0)
    _td_div(u, u, angle)
    _td_sqrt(u, u)
    _atan_td(u, angle)
    store_f64(angle, 0, 2.0 * load_f64(angle, 0))
    store_f64(angle, 8, 2.0 * load_f64(angle, 8))
    store_f64(angle, 16, 2.0 * load_f64(angle, 16))
    if cosine == 0:
        _td_minus(angle, 1.5707963267948966, 6.123233995736766e-17, -1.4973849048591698e-33)
        if value < 0.0:
            return 0.0 - _td_round(angle)
    elif value < 0.0:
        _td_minus(angle, 3.141592653589793, 1.2246467991473532e-16, -2.9947698097183397e-33)
    return _td_round(angle)


@c_abi_export("asin")
def pcc_asin(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    magnitude: float = _absolute(value)
    if magnitude > 1.0:
        return _math_invalid(value)
    if magnitude == 1.0:
        return pcc_copysign(1.5707963267948966, value)
    if magnitude < 1.4901161193847656e-08:
        # asin x = x + x**3/6 rounds to x below 2**-26.
        return value
    return _asin_acos(value, 0)


@c_abi_export("acos")
def pcc_acos(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _absolute(value) > 1.0:
        return _math_invalid(value)
    if value == 1.0:
        return 0.0
    if value == -1.0:
        return 3.141592653589793
    if _absolute(value) < 6.938893903907228e-18:
        # pi/2 - x rounds to the binary64 below pi/2 below 2**-57.
        return 1.5707963267948966
    return _asin_acos(value, 1)


@c_abi_export("pcc_numeric_expm1_reduced")
def _expm1_reduced(value: float) -> float:
    # Horner form of expm1(r)/r on |r| <= log(2)/2; eighteen
    # Taylor terms have a truncation bound below binary64 noise.
    polynomial: float = 1.0
    divisor: i64 = 18
    while divisor >= 2:
        polynomial = 1.0 + f64_div(value * polynomial, i64_to_float(divisor))
        divisor = divisor - 1
    return value * polynomial


@c_abi_export("expm1")
def pcc_expm1(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value):
        if f64_signbit(value) != 0:
            return -1.0
        return value
    if value == 0.0:
        return value
    magnitude: float = _absolute(value)
    if magnitude < 2.2250738585072014e-308:
        # The product raises underflow for the inexact tiny result. Under
        # upward rounding it can round to +minsubnormal and cancel the
        # smallest negative input; retain that input's sign/value rather
        # than manufacture a positive zero.
        tiny: float = value + value * value
        if tiny == 0.0:
            return value
        return tiny
    if magnitude < 5.551115123125783e-17:
        return value
    if value < -37.5:
        return -1.0
    if value > 709.782712893384:
        return _math_overflow(0)

    result = stack_alloc(24)
    if _absolute(value) * 92.33248261689366 < 0.5:
        # |x| < ln2/128: x + x**2/2 + ... with the square exact.
        square_high: float = value * value
        half: float = 0.5 * square_high
        e_high: float = value + half
        rounded: float = _round_test(
            e_high,
            (half - (e_high - value)) + (
                0.5 * _two_product_error(value, value) + (square_high * value) * (
                    0.16666666666666666 + value * (
                        0.041666666666666664 + value * (
                            0.008333333333333333 + value * (
                                0.001388888888888889 + value * 0.0001984126984126984
                            )
                        )
                    )
                )
            ),
            _absolute(e_high) * 1.0842021724855044e-19,
        )
        if rounded == rounded:
            return rounded
    else:
        # 2**n * y - 1 with the subtraction exact; near -1 the low part's
        # own rounding, below 2**-100, joins the bound.
        k: i64 = _exp_fast(result, value, 0.0)
        n: i64 = k >> 6
        # The fast scaling constant must be representable as a finite normal.
        # At n == 1024, _power_of_two would fabricate infinity and TwoSum
        # would raise FE_INVALID before the accurate finite result is computed.
        if n >= -1022 and n <= 1023:
            factor: float = _power_of_two(n)
            scaled: float = factor * load_f64(result, 0)
            z_high: float = scaled - 1.0
            rounded: float = _round_test(
                z_high,
                _two_sum_error(scaled, -1.0) + factor * load_f64(result, 8),
                scaled * 1.0842021724855044e-19 + _absolute(z_high) * 7.888609052210118e-31,
            )
            if rounded == rounded:
                return rounded

    _td_store(result, value, 0.0, 0.0)
    if magnitude < 0.36:
        _td_expm1_kernel(result, result)
        return _td_round(result)
    exponent: i64 = _td_exp(result, result)
    if exponent > 1000:
        # The subtracted one is far below half an ulp.
        return _td_scale(result, exponent, False, 0)
    # 2**n * y - 1, with 2**n exact on each component (n >= -55 here).
    factor: float = _scale_binary64(1.0, exponent, False)
    store_f64(result, 0, factor * load_f64(result, 0))
    store_f64(result, 8, factor * load_f64(result, 8))
    store_f64(result, 16, factor * load_f64(result, 16))
    _td_add(result, result, -1.0, 0.0, 0.0)
    return _td_round(result)


@c_abi_export("pcc_numeric_hyperbolic_overflow")
def _hyperbolic_overflow(negative: i64) -> float:
    # Overflow still raises FE_OVERFLOW/INEXACT under directed rounding,
    # but glibc's sinh/cosh range errno is reported only for an infinity,
    # not a finite saturated result.
    result: float = _math_overflow_value(negative)
    if _is_infinite(result):
        pcc_errno_set(34)
    return result


# sinh, cosh, tanh, asinh, acosh and atanh round correctly with the
# exponentials' two phases: a fast one in double-double built on _exp_fast
# and _log_fast, or for |x| < 2**-6 an odd series, with a round test; then
# the triple-double accurate phase. Near zero the accurate phase works with
# exp(x) - 1 and log(1 + u) so that cosh(x) - 1, sinh(x) and asinh(x) keep
# their relative accuracy: cosh(2**-26) = 1 + 2**-53 + 2**-104/24 needs it.


@c_abi_export("pcc_numeric_odd_series")
def _odd_series(
    x: float, c1: float, c2: float, c3: float, c4: float, c5: float, c6: float
) -> float:
    # x + x**3 * (c1 + c2 x**2 + ... + c6 x**10) for 0 < x < 2**-6, rounded
    # when the round test decides, NaN otherwise. The cubic term is below
    # x * 2**-13, so its binary64 rounding stays below x * 2**-64.
    square: float = x * x
    polynomial: float = c1 + square * (c2 + square * (c3 + square * (c4 + square * (c5 + square * c6))))
    term: float = (x * square) * polynomial
    high: float = x + term
    return _round_test(high, term - (high - x), high * 1.0842021724855044e-19)


@c_abi_export("pcc_numeric_dd_div")
def _dd_div(out, a_high: float, a_low: float, b_high: float, b_low: float) -> None:
    # (a_high + a_low) / (b_high + b_low) to about 2**-104, into out.
    quotient: float = f64_div(a_high, b_high)
    remainder: float = (
        (a_high - b_high * quotient) - _two_product_error(b_high, quotient)
    ) + (a_low - b_low * quotient)
    store_f64(out, 0, quotient)
    store_f64(out, 8, f64_div(remainder, b_high))


@c_abi_export("pcc_numeric_dd_sqrt")
def _dd_sqrt(out, high: float, low: float) -> None:
    # sqrt(high + low) to about 2**-104, into out.
    root: float = f64_sqrt(high)
    store_f64(out, 0, root)
    store_f64(
        out, 8,
        f64_div(((high - root * root) - _two_product_error(root, root)) + low, root + root),
    )


@c_abi_export("pcc_numeric_hyperbolic_fast")
def _hyperbolic_fast(out, magnitude: float, sign: float) -> float:
    # (exp(a) + sign * exp(-a)) / 2 for 2**-28 <= a < 709 from _exp_fast and
    # its reciprocal, rounded when the round test decides, NaN otherwise.
    # Both terms carry the 2**-66 error of _exp_fast; from n = 40 on
    # exp(-a) is below 2**-79 of the result and left out.
    k: i64 = _exp_fast(out, magnitude, 0.0)
    n: i64 = k >> 6
    half: float = _power_of_two(n - 1)
    a_high: float = half * load_f64(out, 0)
    a_low: float = half * load_f64(out, 8)
    b_high: float = 0.0
    b_low: float = 0.0
    if n < 40:
        y_high: float = load_f64(out, 0)
        inverse: float = f64_div(1.0, y_high)
        residual: float = (
            (1.0 - y_high * inverse) - _two_product_error(y_high, inverse)
        ) - load_f64(out, 8) * inverse
        quarter: float = sign * _power_of_two(-1 - n)
        b_high = quarter * inverse
        b_low = quarter * (residual * inverse)
    high: float = a_high + b_high
    low: float = _two_sum_error(a_high, b_high) + (a_low + b_low)
    return _round_test(high, low, (a_high + _absolute(b_high)) * 2.710505431213761e-20)


@c_abi_export("pcc_numeric_hyperbolic_accurate")
def _hyperbolic_accurate(magnitude: float, sign: float) -> float:
    # (exp(a) + sign * exp(-a)) / 2 in triple-double, rounded once. Below
    # 0.36 with D = exp(a) - 1: sinh = (D + D / (D + 1)) / 2 and
    # cosh = 1 + D**2 / (2 (D + 1)), free of cancellation.
    t = stack_alloc(24)
    d = stack_alloc(24)
    if magnitude < 0.36:
        _td_store(d, magnitude, 0.0, 0.0)
        _td_expm1_kernel(d, d)
        _td_add(t, d, 1.0, 0.0, 0.0)
        if sign < 0.0:
            _td_div(t, d, t)
            _td_add(t, t, load_f64(d, 0), load_f64(d, 8), load_f64(d, 16))
            store_f64(t, 0, 0.5 * load_f64(t, 0))
            store_f64(t, 8, 0.5 * load_f64(t, 8))
            store_f64(t, 16, 0.5 * load_f64(t, 16))
            return _td_round(t)
        _td_add(t, t, load_f64(t, 0), load_f64(t, 8), load_f64(t, 16))
        _td_mul(d, d, load_f64(d, 0), load_f64(d, 8), load_f64(d, 16))
        _td_div(t, d, t)
        _td_add(t, t, 1.0, 0.0, 0.0)
        return _td_round(t)
    _td_store(t, magnitude, 0.0, 0.0)
    n: i64 = _td_exp(t, t)
    if n < 60:
        # exp(-a) = 2**-n / Y for exp(a) = 2**n * Y.
        _td_store(d, 1.0, 0.0, 0.0)
        _td_div(d, d, t)
        factor: float = sign * _power_of_two(-2 * n)
        _td_add(
            t, t,
            factor * load_f64(d, 0), factor * load_f64(d, 8), factor * load_f64(d, 16),
        )
    return _td_scale(t, n - 1, False, 0)


@c_abi_export("sinh")
def pcc_sinh(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value) or value == 0.0:
        return value
    magnitude: float = _absolute(value)
    if magnitude < 2.2250738585072014e-308:
        return pcc_copysign(magnitude + magnitude * magnitude, value)
    if magnitude < 3.725290298461914e-9:
        # sinh(x) = x (1 + x**2/6 + ...) rounds to x.
        return value
    if magnitude > 710.4758600739439:
        return _hyperbolic_overflow(f64_signbit(value))
    rounded: float = _not_a_number()
    if magnitude < 0.015625:
        rounded = _odd_series(
            magnitude, 0.16666666666666666, 0.008333333333333333,
            0.0001984126984126984, 2.7557319223985893e-06, 0.0, 0.0,
        )
    elif magnitude < 709.0:
        rounded = _hyperbolic_fast(stack_alloc(16), magnitude, -1.0)
    if rounded != rounded:
        rounded = _hyperbolic_accurate(magnitude, -1.0)
    return pcc_copysign(rounded, value)


@c_abi_export("cosh")
def pcc_cosh(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    magnitude: float = _absolute(value)
    if _is_infinite(magnitude):
        return magnitude
    if magnitude < 7.450580596923828e-9:
        # 1 + x**2/2 is within half an ulp of one.
        return 1.0
    if magnitude > 710.4758600739439:
        return _hyperbolic_overflow(0)
    if magnitude < 709.0:
        rounded: float = _hyperbolic_fast(stack_alloc(16), magnitude, 1.0)
        if rounded == rounded:
            return rounded
    return _hyperbolic_accurate(magnitude, 1.0)


@c_abi_export("tanh")
def pcc_tanh(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0:
        return value
    magnitude: float = _absolute(value)
    if magnitude < 2.2250738585072014e-308:
        return pcc_copysign(magnitude - magnitude * magnitude, value)
    if magnitude < 5.551115123125783e-17:
        # A signed tiny multiplication preserves the rounding-dependent
        # underflow at -DBL_MIN; the result differs by at most one ulp.
        return value * (1.0 + value)
    if magnitude < 3.725290298461914e-9:
        return value
    if magnitude >= 20.0:
        # 1 - tanh(x) < 2**-56.
        return pcc_copysign(1.0, value)
    rounded: float = _not_a_number()
    if magnitude < 0.015625:
        rounded = _odd_series(
            magnitude, -0.3333333333333333, 0.13333333333333333,
            -0.05396825396825397, 0.021869488536155203, -0.008863235529902197, 0.0,
        )
    else:
        # tanh(a) = (1 - D) / (1 + D) for D = exp(-2a), whose 2**-66 error
        # grows by D / (1 - D) in the numerator.
        pair = stack_alloc(16)
        k: i64 = _exp_fast(pair, -2.0 * magnitude, 0.0)
        factor: float = _power_of_two(k >> 6)
        d_high: float = factor * load_f64(pair, 0)
        d_low: float = factor * load_f64(pair, 8)
        n_high: float = 1.0 - d_high
        _dd_div(
            pair, n_high, _two_sum_error(1.0, 0.0 - d_high) - d_low,
            1.0 + d_high, _two_sum_error(1.0, d_high) + d_low,
        )
        quotient: float = load_f64(pair, 0)
        rounded = _round_test(
            quotient, load_f64(pair, 8),
            quotient * (f64_div(d_high, n_high) * 2.710505431213761e-20 + 8.077935669463161e-28),
        )
    if rounded != rounded:
        # tanh(a) = -D / (2 + D) for D = exp(-2a) - 1.
        d = stack_alloc(24)
        _td_store(d, -2.0 * magnitude, 0.0, 0.0)
        if magnitude < 0.18:
            _td_expm1_kernel(d, d)
        else:
            exponent: i64 = _td_exp(d, d)
            scale: float = _power_of_two(exponent)
            store_f64(d, 0, scale * load_f64(d, 0))
            store_f64(d, 8, scale * load_f64(d, 8))
            store_f64(d, 16, scale * load_f64(d, 16))
            _td_add(d, d, -1.0, 0.0, 0.0)
        t = stack_alloc(24)
        _td_add(t, d, 2.0, 0.0, 0.0)
        store_f64(d, 0, 0.0 - load_f64(d, 0))
        store_f64(d, 8, 0.0 - load_f64(d, 8))
        store_f64(d, 16, 0.0 - load_f64(d, 16))
        _td_div(t, d, t)
        rounded = _td_round(t)
    return pcc_copysign(rounded, value)


@c_abi_export("log1p")
def pcc_log1p(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == -1.0:
        return _math_divzero(1)
    if value < -1.0:
        return _math_invalid(value)
    if _is_infinite(value) or value == 0.0:
        return value

    magnitude: float = _absolute(value)
    if magnitude < 2.2250738585072014e-308:
        # log(1+x) differs from x by less than half a subnormal ulp.
        # The product raises underflow for this inexact tiny result and
        # also preserves the direction of the tiny negative correction.
        return value - value * value
    if magnitude < 5.551115123125783e-17:
        return value
    # log of the exact double-double 1 + x.
    result = stack_alloc(24)
    # 1 + x as an exact double-double; at 2**53 and above x + 1 directly,
    # with no rounding to overflow.
    total: float = value
    total_low: float = 1.0
    if value < 9007199254740992.0:
        total = 1.0 + value
        total_low = _two_sum_error(1.0, value)
    _log_fast(result, total, total_low)
    y_high: float = load_f64(result, 0)
    rounded: float = _round_test(
        y_high, load_f64(result, 8), _absolute(y_high) * 1.0842021724855044e-19
    )
    if rounded == rounded:
        return rounded
    _td_store(result, total, total_low, 0.0)
    _td_log(result, result)
    return _td_round(result)


@c_abi_export("pcc_numeric_large_inverse_hyperbolic")
def _large_inverse_hyperbolic(value: float, correction: float) -> float:
    # log(2x) + correction for x >= 2**28, where asinh and acosh differ from
    # log(2x) by +-1/(4x**2) + O(x**-4), below 2**-112 relative; NaN when
    # the round test cannot decide.
    pair = stack_alloc(16)
    _log_fast(pair, value, 0.0)
    log_high: float = load_f64(pair, 0)
    high: float = log_high + 0.6931471805599453
    low: float = _two_sum_error(log_high, 0.6931471805599453) + (
        load_f64(pair, 8) + (2.3190468138462996e-17 + correction)
    )
    return _round_test(high, low, high * 1.0842021724855044e-19)


@c_abi_export("pcc_numeric_log_of_pair")
def _log_of_pair(high: float, low: float) -> float:
    # log(high + low) for a pair above one, rounded when the round test
    # decides, NaN otherwise.
    pair = stack_alloc(16)
    _log_fast(pair, high, low)
    log_high: float = load_f64(pair, 0)
    return _round_test(log_high, load_f64(pair, 8), log_high * 1.0842021724855044e-19)


@c_abi_export("pcc_numeric_td_log_plus_ln2")
def _td_log_plus_ln2(value: float, correction: float) -> float:
    # log(x) + ln2 + correction in triple-double, rounded once, for
    # x >= 2**60, where the correction +-1/(4x**2) leaves out 2**-243.
    t = stack_alloc(24)
    _td_store(t, value, 0.0, 0.0)
    _td_log(t, t)
    _td_add(t, t, 0.6931471805599453, 2.3190468138462996e-17, 5.707708438416212e-34)
    _td_add(t, t, correction, 0.0, 0.0)
    return _td_round(t)


@c_abi_export("asinh")
def pcc_asinh(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if _is_infinite(value) or value == 0.0:
        return value
    magnitude: float = _absolute(value)
    if magnitude < 2.2250738585072014e-308:
        # The true correction is far below a subnormal ulp; the inexact
        # product also observes underflow for a nonzero tiny result.
        return pcc_copysign(magnitude - magnitude * magnitude, value)
    if magnitude < 3.725290298461914e-9:
        return value
    rounded: float = _not_a_number()
    if magnitude < 0.015625:
        rounded = _odd_series(
            magnitude, -0.16666666666666666, 0.075, -0.044642857142857144,
            0.030381944444444444, -0.022372159090909092, 0.017352764423076924,
        )
    elif magnitude >= 268435456.0:
        rounded = _large_inverse_hyperbolic(
            magnitude, f64_div(f64_div(0.25, magnitude), magnitude)
        )
    else:
        # log(a + sqrt(a**2 + 1)) with the square and the root as pairs.
        pair = stack_alloc(16)
        square: float = magnitude * magnitude
        _dd_sqrt(
            pair, square + 1.0,
            _two_sum_error(square, 1.0) + _two_product_error(magnitude, magnitude),
        )
        root: float = load_f64(pair, 0)
        rounded = _log_of_pair(
            magnitude + root, _two_sum_error(magnitude, root) + load_f64(pair, 8)
        )
    if rounded != rounded:
        if magnitude >= 1152921504606846976.0:
            rounded = _td_log_plus_ln2(
                magnitude, f64_div(f64_div(0.25, magnitude), magnitude)
            )
        else:
            # S = sqrt(1 + a**2); below one half log1p(a + a**2 / (1 + S)),
            # else log(a + S).
            s = stack_alloc(24)
            t = stack_alloc(24)
            _td_store(s, magnitude * magnitude, _two_product_error(magnitude, magnitude), 0.0)
            _td_add(s, s, 1.0, 0.0, 0.0)
            _td_sqrt(s, s)
            if magnitude < 0.5:
                _td_add(s, s, 1.0, 0.0, 0.0)
                _td_store(t, magnitude * magnitude, _two_product_error(magnitude, magnitude), 0.0)
                _td_div(s, t, s)
                _td_add(s, s, magnitude, 0.0, 0.0)
                _td_log1p(t, s)
            else:
                _td_add(s, s, magnitude, 0.0, 0.0)
                _td_log(t, s)
            rounded = _td_round(t)
    return pcc_copysign(rounded, value)


@c_abi_export("atanh")
def pcc_atanh(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    magnitude: float = _absolute(value)
    if magnitude > 1.0:
        return _math_invalid(value)
    if magnitude == 1.0:
        return _math_divzero(f64_signbit(value))
    if value == 0.0:
        return value
    if magnitude < 2.2250738585072014e-308:
        return pcc_copysign(magnitude + magnitude * magnitude, value)
    if magnitude < 3.725290298461914e-9:
        return value
    rounded: float = _not_a_number()
    if magnitude < 0.015625:
        rounded = _odd_series(
            magnitude, 0.3333333333333333, 0.2, 0.14285714285714285,
            0.1111111111111111, 0.09090909090909091, 0.07692307692307693,
        )
    else:
        # log((1 + a) / (1 - a)) / 2, with 1 + a and 1 - a exact pairs.
        pair = stack_alloc(16)
        _dd_div(
            pair, 1.0 + magnitude, _two_sum_error(1.0, magnitude),
            1.0 - magnitude, _two_sum_error(1.0, 0.0 - magnitude),
        )
        _log_fast(pair, load_f64(pair, 0), load_f64(pair, 8))
        log_high: float = load_f64(pair, 0)
        rounded = _round_test(
            0.5 * log_high, 0.5 * load_f64(pair, 8), log_high * 5.421010862427522e-20
        )
    if rounded != rounded:
        # log1p(2a / (1 - a)) / 2.
        q = stack_alloc(24)
        d = stack_alloc(24)
        _td_store(q, magnitude + magnitude, 0.0, 0.0)
        _td_store(d, 1.0 - magnitude, _two_sum_error(1.0, 0.0 - magnitude), 0.0)
        _td_div(q, q, d)
        _td_log1p(q, q)
        store_f64(q, 0, 0.5 * load_f64(q, 0))
        store_f64(q, 8, 0.5 * load_f64(q, 8))
        store_f64(q, 16, 0.5 * load_f64(q, 16))
        rounded = _td_round(q)
    return pcc_copysign(rounded, value)


@c_abi_export("acosh")
def pcc_acosh(value: float) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value < 1.0:
        return _math_invalid(value)
    if value == 1.0:
        return 0.0
    if _is_infinite(value):
        return value
    rounded: float = _not_a_number()
    if value >= 268435456.0:
        rounded = _large_inverse_hyperbolic(
            value, 0.0 - f64_div(f64_div(0.25, value), value)
        )
    else:
        # log(x + sqrt((x - 1)(x + 1))) with each factor an exact pair.
        pair = stack_alloc(16)
        below: float = value - 1.0
        below_low: float = _two_sum_error(value, -1.0)
        above: float = value + 1.0
        above_low: float = _two_sum_error(value, 1.0)
        product: float = below * above
        _dd_sqrt(
            pair, product,
            _two_product_error(below, above) + (below * above_low + below_low * above),
        )
        root: float = load_f64(pair, 0)
        rounded = _log_of_pair(value + root, _two_sum_error(value, root) + load_f64(pair, 8))
    if rounded == rounded:
        return rounded
    if value >= 1152921504606846976.0:
        return _td_log_plus_ln2(value, 0.0 - f64_div(f64_div(0.25, value), value))
    s = stack_alloc(24)
    t = stack_alloc(24)
    if value < 2.0:
        # d = x - 1 exact; log1p(d + sqrt(d**2 + 2d)).
        d: float = value - 1.0
        _td_store(s, d * d, _two_product_error(d, d), 0.0)
        _td_add(s, s, d + d, 0.0, 0.0)
        _td_sqrt(s, s)
        _td_add(s, s, d, 0.0, 0.0)
        _td_log1p(t, s)
        return _td_round(t)
    _td_store(s, value * value, _two_product_error(value, value), 0.0)
    _td_add(s, s, -1.0, 0.0, 0.0)
    _td_sqrt(s, s)
    _td_add(s, s, value, 0.0, 0.0)
    _td_log(t, s)
    return _td_round(t)


@c_abi_export("pcc_numeric_cbrt_side")
def _cbrt_side(value: float, centre: float, offset: float) -> i64:
    # The sign of value - (centre + offset)**3, exactly, for value and
    # centre near 1 and an offset that is a power of two.
    square: float = centre * centre
    square_error: float = _two_product_error(centre, centre)
    terms = stack_alloc(96)
    count: i64 = 0
    count = _expansion_grow(terms, count, value)
    # centre**3 = (square + square_error) * centre
    count = _expansion_grow(terms, count, 0.0 - square * centre)
    count = _expansion_grow(terms, count, 0.0 - _two_product_error(square, centre))
    count = _expansion_grow(terms, count, 0.0 - square_error * centre)
    count = _expansion_grow(terms, count, 0.0 - _two_product_error(square_error, centre))
    # 3 centre**2 offset
    count = _expansion_grow(terms, count, 0.0 - (3.0 * square) * offset)
    count = _expansion_grow(terms, count, 0.0 - _two_product_error(3.0, square) * offset)
    count = _expansion_grow(terms, count, 0.0 - (3.0 * square_error) * offset)
    count = _expansion_grow(terms, count, 0.0 - _two_product_error(3.0, square_error) * offset)
    # 3 centre offset**2 + offset**3
    count = _expansion_grow(terms, count, 0.0 - (3.0 * centre) * (offset * offset))
    count = _expansion_grow(
        terms, count, 0.0 - _two_product_error(3.0, centre) * (offset * offset)
    )
    count = _expansion_grow(terms, count, 0.0 - offset * offset * offset)
    return _expansion_sign(terms, count)


@c_abi_export("cbrt")
def pcc_cbrt(value: float) -> float:
    # The real cube root, correctly rounded. value = m 2**(3q) with m in
    # [1, 8): a polynomial on [1, 2) (2**-19) and a Halley step give y
    # within a few ulps of cbrt m; y + d - d**2 / y for d = (m - y**3) /
    # (3 y**2), with y**3 from exact products, is within 2**-100. The
    # round test allows 2**-98; otherwise the sign of m - c**3, exactly,
    # for the midpoint c next to the result decides. No midpoint is a cube
    # root of a binary64: its cube needs more than 53 bits.
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0 or _is_infinite(value):
        return value
    magnitude: float = _absolute(value)
    bits: i64 = f64_bits(magnitude)
    biased: i64 = logical_shift_right_i64(bits, 52) & 2047
    exponent: i64 = biased - 1023
    if biased == 0:
        magnitude = magnitude * 18014398509481984.0
        bits = f64_bits(magnitude)
        biased = logical_shift_right_i64(bits, 52) & 2047
        exponent = biased - 1077
    quotient: i64 = _floor_div_positive(exponent, 3)
    remainder: i64 = exponent - 3 * quotient
    fraction: float = _float_from_bits((bits & 4503599627370495) | 4607182418800017408)
    reduced: float = fraction * _power_of_two(remainder)
    estimate: float = 0.47514693623890253 + fraction * (
        0.8317431442479309 + fraction * (
            -0.4602977267696209 + fraction * (
                0.19665479701360075 + fraction * (
                    -0.048318320681661135 + fraction * 0.005072953325277491
                )
            )
        )
    )
    if remainder == 1:
        estimate = estimate * 1.2599210498948732
    elif remainder == 2:
        estimate = estimate * 1.5874010519681994
    cube: float = estimate * estimate * estimate
    estimate = estimate * f64_div(cube + 2.0 * reduced, 2.0 * cube + reduced)
    square: float = estimate * estimate
    square_error: float = _two_product_error(estimate, estimate)
    cube = square * estimate
    residual: float = (
        (reduced - cube) - _two_product_error(square, estimate)
    ) - square_error * estimate
    step: float = f64_div(residual, 3.0 * square)
    step = step - f64_div(step * step, estimate)
    high: float = estimate + step
    low: float = _two_sum_error(estimate, step)
    root: float = _round_test(high, low, high * 3.1554436208840472e-30)
    if root != root:
        lower: float = high
        if low < 0.0:
            lower = _float_from_bits(f64_bits(high) - 1)
        half: float = _power_of_two(
            (logical_shift_right_i64(f64_bits(lower), 52) & 2047) - 1076
        )
        root = lower
        if _cbrt_side(reduced, lower, half) > 0:
            root = _float_from_bits(f64_bits(lower) + 1)
    root = root * _power_of_two(quotient)
    if value < 0.0:
        return 0.0 - root
    return root


@c_abi_export("pcc_numeric_erf_series")
def _erf_series(out, x: float, square: float, error: float) -> None:
    # erf(x) * exp(x*x) * sqrt(pi) / 2, 0 < x < 3. After factoring out x
    # the series starts at 1 and each term is the preceding one times
    # x*x / (k + 1/2). All terms are positive. Accumulate a numerator and
    # denominator by Horner's rule, so only the final division rounds.
    # At the upper end of each interval the omitted tail is below 2**-168.
    k: i64 = 88
    if x <= 0.5:
        k = 30
    elif x <= 1.0:
        k = 42
    elif x <= 2.0:
        k = 64
    denominator = stack_alloc(24)
    _td_store(out, 1.0, 0.0, 0.0)
    _td_store(denominator, 1.0, 0.0, 0.0)
    while k > 0:
        _td_mul(denominator, denominator, i64_to_float(k) + 0.5, 0.0, 0.0)
        _td_mul(out, out, square, error, 0.0)
        _td_add(out, out, load_f64(denominator, 0), load_f64(denominator, 8),
                load_f64(denominator, 16))
        k = k - 1
    _td_div(out, out, denominator)
    _td_mul(out, out, x, 0.0, 0.0)


@c_abi_export("pcc_numeric_erfc_fraction")
def _erfc_fraction(out, x: float) -> None:
    # erfc(x) * exp(x*x) * sqrt(pi) = 1/(x + (1/2)/(x + 1/(x + ...))).
    # Laplace's fraction has positive terms. Consecutive convergents bound
    # it, and their relative gap decreases with x. At each lower endpoint
    # the last pair is less than 2**-164 apart (see the rational test).
    k: i64 = 224
    if x >= 16.0:
        k = 32
    elif x >= 10.0:
        k = 48
    elif x >= 6.0:
        k = 80
    elif x >= 4.0:
        k = 140
    numerator = stack_alloc(24)
    _td_store(out, x, 0.0, 0.0)
    while k > 0:
        _td_store(numerator, 0.5 * i64_to_float(k), 0.0, 0.0)
        _td_div(out, numerator, out)
        _td_add(out, out, x, 0.0, 0.0)
        k = k - 1
    _td_store(numerator, 1.0, 0.0, 0.0)
    _td_div(out, numerator, out)


@c_abi_export("pcc_numeric_error_function")
def _error_function(value: float, complement: bool) -> float:
    if _is_nan(value):
        return _nan_result(value)
    if value == 0.0:
        return 1.0 if complement else value
    x: float = _absolute(value)
    negative: i64 = f64_signbit(value)
    if x >= 6.0:
        # 0 < erfc(6) < 2**-55, and erfc(28) < 2**-1075.
        if not complement:
            return pcc_copysign(1.0, value)
        if negative != 0:
            return 2.0
        if _is_infinite(x):
            return 0.0
        if x >= 28.0:
            return _math_underflow(0)
    result = stack_alloc(24)
    if x < _power_of_two(-80):
        # The cubic correction is below 2**-160 relative. Keep even the
        # smallest subnormal normal through the product, then round once.
        if complement:
            return 1.0
        _td_store(result, x * _power_of_two(600), 0.0, 0.0)
        _td_mul(result, result, 1.1283791670955126, 1.533545961316588e-17,
                -4.765684596693686e-34)
        return _td_scale(result, -600, False, negative)
    square: float = x * x
    error: float = _two_product_error(x, x)
    exponential = stack_alloc(24)
    _td_store(exponential, 0.0 - square, 0.0 - error, 0.0)
    exponent: i64 = _td_exp(exponential, exponential)
    if x < 3.0:
        _erf_series(result, x, square, error)
        exponent = exponent + 1
    else:
        _erfc_fraction(result, x)
    # Multiply by 1/sqrt(pi) and exp(-x*x) without first rounding the
    # square or underflowing the exponential in the positive erfc tail.
    _td_mul(result, result, 0.5641895835477563, 7.66772980658294e-18,
            -2.382842298346843e-34)
    _td_mul(result, result, load_f64(exponential, 0), load_f64(exponential, 8),
            load_f64(exponential, 16))
    if x >= 3.0 and complement and negative == 0:
        return _td_scale(result, exponent, False, 0)
    _td_mul(result, result, _power_of_two(exponent), 0.0, 0.0)
    if x < 3.0:
        if not complement:
            return pcc_copysign(_td_round(result), value)
        if negative != 0:
            _td_add(result, result, 1.0, 0.0, 0.0)
        else:
            _td_minus(result, 1.0, 0.0, 0.0)
        return _td_round(result)
    if complement:
        _td_minus(result, 2.0, 0.0, 0.0)
        return _td_round(result)
    _td_minus(result, 1.0, 0.0, 0.0)
    return pcc_copysign(_td_round(result), value)


@c_abi_export("erf")
def pcc_erf(value: float) -> float:
    return _error_function(value, False)


@c_abi_export("erfc")
def pcc_erfc(value: float) -> float:
    return _error_function(value, True)


@c_abi_export("atan2")
def pcc_atan2(y_value: float, x_value: float) -> float:
    if _is_nan(x_value) or _is_nan(y_value):
        return x_value + y_value
    y_negative: i64 = f64_signbit(y_value)
    x_negative: i64 = f64_signbit(x_value)
    if y_value == 0.0:
        if x_negative == 0:
            return y_value
        if y_negative != 0:
            return -3.141592653589793
        return 3.141592653589793
    if x_value == 0.0:
        if y_negative != 0:
            return -1.5707963267948966
        return 1.5707963267948966
    if _is_infinite(x_value) and _is_infinite(y_value):
        angle: float = 0.7853981633974483
        if x_negative != 0:
            angle = 2.356194490192345
        if y_negative != 0:
            return 0.0 - angle
        return angle
    if _is_infinite(y_value):
        if y_negative != 0:
            return -1.5707963267948966
        return 1.5707963267948966
    if _is_infinite(x_value):
        if x_negative == 0:
            return y_value * 0.0
        if y_negative != 0:
            return -3.141592653589793
        return 3.141592653589793

    # atan u for u = min(|y|, |x|) / max(|y|, |x|), then pi/2 - that when
    # |y| > |x| and pi - that when x < 0, in double-double and if the round
    # test fails in triple-double.
    numerator: float = _absolute(y_value)
    denominator: float = _absolute(x_value)
    swapped: i64 = 0
    if numerator > denominator:
        swapped = 1
        numerator = _absolute(x_value)
        denominator = _absolute(y_value)
    ratio: float = f64_div(numerator, denominator)
    rounded: float = 0.0
    if ratio < 1.3877787807814457e-17:
        # Below 2**-56, atan u = u (1 - u**2/3) is closer to u than any
        # quotient of binary64 values comes to a rounding midpoint
        # (2**-106 relative), so the rounded quotient is the result, even
        # when subnormal; pi - u, pi/2 - u and pi/2 + u round to the
        # constants.
        rounded = ratio
        if swapped != 0:
            rounded = 1.5707963267948966
        elif x_negative != 0:
            rounded = 3.141592653589793
    else:
        # Scaled by a power of two so that the exact products stay in range.
        if denominator > 3.273390607896142e+150:
            numerator = numerator * 2.409919865102884e-181
            denominator = denominator * 2.409919865102884e-181
        elif denominator < 3.054936363499605e-151:
            numerator = numerator * 4.149515568880993e+180
            denominator = denominator * 4.149515568880993e+180
        u_high: float = f64_div(numerator, denominator)
        u_low: float = f64_div(
            (numerator - denominator * u_high) - _two_product_error(denominator, u_high),
            denominator,
        )
        pair = stack_alloc(16)
        _atan_dd(u_high, u_low, pair)
        if swapped != 0:
            _dd_minus(pair, 1.5707963267948966, 6.123233995736766e-17, load_f64(pair, 0), load_f64(pair, 8))
        if x_negative != 0:
            _dd_minus(pair, 3.141592653589793, 1.2246467991473532e-16, load_f64(pair, 0), load_f64(pair, 8))
        high: float = load_f64(pair, 0)
        rounded = _round_test(high, load_f64(pair, 8), high * 6.776263578034403e-21)
        if rounded != rounded:
            u = stack_alloc(24)
            divisor = stack_alloc(24)
            _td_store(u, numerator, 0.0, 0.0)
            _td_store(divisor, denominator, 0.0, 0.0)
            _td_div(u, u, divisor)
            arc = stack_alloc(24)
            _atan_td(u, arc)
            if swapped != 0:
                _td_minus(arc, 1.5707963267948966, 6.123233995736766e-17, -1.4973849048591698e-33)
            if x_negative != 0:
                _td_minus(arc, 3.141592653589793, 1.2246467991473532e-16, -2.9947698097183397e-33)
            rounded = _td_round(arc)
    return pcc_copysign(rounded, y_value)


@c_abi_export("fmod")
def pcc_fmod(left: float, right: float) -> float:
    if _is_nan(left) or _is_nan(right):
        return left + right
    if right == 0.0 or _is_infinite(left):
        return _math_invalid(left)
    if _is_infinite(right):
        return left
    remainder: float = _absolute(left)
    divisor: float = _absolute(right)
    if remainder < divisor:
        return left
    if remainder == divisor:
        return left * 0.0

    # Binary long division avoids converting an unbounded quotient to i64.
    # At most the binary64 exponent range (~2100 iterations) is visited.
    scaled: float = divisor
    while scaled <= remainder * 0.5:
        scaled = scaled * 2.0
    while scaled >= divisor:
        if remainder >= scaled:
            remainder = remainder - scaled
        scaled = scaled * 0.5
    if remainder == 0.0:
        return left * 0.0
    if f64_signbit(left) != 0:
        return 0.0 - remainder
    return remainder


@c_abi_export("pcc_numeric_integer_parity")
def _integer_parity(value: float) -> i64:
    # -1 means non-integral, 0 even, and 1 odd.
    absolute: float = _absolute(value)
    if absolute >= 9007199254740992.0:
        # Binary64 spacing is at least two here, so every finite value is even.
        return 0
    integer: i64 = float_to_i64(value)
    if i64_to_float(integer) != value:
        return -1
    return integer & 1


@c_abi_export("pcc_numeric_pow_exact")
def _pow_exact(base: float, exponent: float, negative: i64) -> float:
    # +-x**y for positive finite x when x**y is a dyadic rational that 63
    # bits hold, rounded once; NaN otherwise. Only such a result can be a
    # binary64 value or the midpoint between two, the cases no finite
    # precision of exp(y log x) can round. With x = m * 2**e, m odd, and
    # y = Y / 2**k, Y odd, x**y is rational only if m is a perfect 2**k-th
    # power and 2**k divides e; it is then a dyadic rational, which a
    # negative Y rules out unless m is one, and then x**y is a power of two.
    bits: i64 = f64_bits(base)
    biased: i64 = logical_shift_right_i64(bits, 52) & 2047
    mantissa: i64 = bits & 4503599627370495
    binary: i64 = biased - 1075
    if biased == 0:
        binary = -1074
    else:
        mantissa = mantissa | 4503599627370496
    while (mantissa & 1) == 0:
        mantissa = logical_shift_right_i64(mantissa, 1)
        binary = binary + 1
    power: float = exponent
    while _integer_parity(power) < 0:
        if (binary & 1) != 0:
            return _not_a_number()
        root: i64 = float_to_i64(pcc_sqrt(i64_to_float(mantissa)))
        if root * root != mantissa:
            return _not_a_number()
        mantissa = root
        binary = binary >> 1
        power = power * 2.0
    if mantissa == 1:
        # A power of two: x**y = 2**(binary * power).
        doublings: float = i64_to_float(binary) * power
        if doublings > 1100.0:
            return _math_overflow(negative)
        if doublings < -1100.0:
            return _math_underflow(negative)
        one = stack_alloc(24)
        _td_store(one, 1.0, 0.0, 0.0)
        return _td_scale(one, float_to_i64(doublings), True, negative)
    if power < 0.0:
        return _not_a_number()
    count: i64 = float_to_i64(power)
    product: i64 = 1
    while count > 0:
        if product > unsigned_div_i64(9223372036854775807, mantissa):
            return _not_a_number()
        product = product * mantissa
        count = count - 1
    high: float = i64_to_float(product)
    exact = stack_alloc(24)
    store_f64(exact, 0, high)
    store_f64(exact, 8, i64_to_float(product - float_to_i64(high)))
    store_f64(exact, 16, 0.0)
    return _td_scale(exact, binary * float_to_i64(power), True, negative)


@c_abi_export("pow")
def pcc_pow(base: float, exponent: float) -> float:
    if exponent == 0.0:
        if _is_signaling_nan(base):
            return base + exponent
        return 1.0
    if base == 1.0:
        if _is_signaling_nan(exponent):
            return base + exponent
        return 1.0
    if _is_nan(base) or _is_nan(exponent):
        return base + exponent

    absolute_base: float = _absolute(base)
    if _is_infinite(exponent):
        if absolute_base == 1.0:
            return 1.0
        if (absolute_base > 1.0) == (exponent > 0.0):
            return _positive_infinity()
        return 0.0

    parity: i64 = _integer_parity(exponent)
    if base == 0.0:
        if exponent < 0.0:
            if f64_signbit(base) != 0 and parity == 1:
                return _math_divzero(1)
            return _math_divzero(0)
        if f64_signbit(base) != 0 and parity == 1:
            return base
        return 0.0
    if _is_infinite(base):
        if exponent > 0.0:
            if f64_signbit(base) != 0 and parity == 1:
                return base
            return absolute_base
        if f64_signbit(base) != 0 and parity == 1:
            return f64_div(1.0, base)
        return 0.0
    # sqrt is correctly rounded; fdlibm keeps this case on it as well.
    if exponent == 0.5:
        return pcc_sqrt(base)

    # Avoid fptosi poison for huge finite exponents. Such binary64 values are
    # even integers, and only the overflow/underflow direction remains.
    if _absolute(exponent) >= 9223372036854775808.0:
        if absolute_base == 1.0:
            return 1.0
        if (absolute_base > 1.0) == (exponent > 0.0):
            return _math_overflow(0)
        return _math_underflow(0)

    negative: i64 = 0
    if base < 0.0:
        if parity < 0:
            return _math_invalid(base)
        negative = parity
    result: float = 0.0
    if exponent == 1.0:
        result = base
    elif exponent == -1.0:
        result = f64_div(1.0, base)
    elif exponent == 2.0:
        result = base * base
    else:
        logarithm = stack_alloc(24)
        if absolute_base >= 2.2250738585072014e-308:
            # exp(y log|x|): the logarithm's relative error, below 2**-66,
            # becomes |y log|x|| times that in the result.
            _log_fast(logarithm, absolute_base, 0.0)
            log_high: float = load_f64(logarithm, 0)
            z_high: float = exponent * log_high
            if _absolute(z_high) < 707.0:
                k: i64 = _exp_fast(
                    logarithm, z_high,
                    _two_product_error(exponent, log_high)
                    + exponent * load_f64(logarithm, 8),
                )
                y_high: float = load_f64(logarithm, 0)
                rounded: float = _round_test(
                    y_high, load_f64(logarithm, 8),
                    y_high * (1.0842021724855044e-19 + _absolute(z_high) * 2.710505431213761e-20),
                )
                if rounded == rounded:
                    if negative != 0:
                        rounded = 0.0 - rounded
                    return rounded * _power_of_two(k >> 6)
        result = _pow_exact(absolute_base, exponent, negative)
        if result == result:
            if _is_infinite(result) or result == 0.0 or _absolute(result) < 2.2250738585072014e-308:
                pcc_errno_set(34)
            return result
        # exp(y * log|x|) with the logarithm and the product in
        # triple-double: one rounding at the end.
        _td_store(logarithm, absolute_base, 0.0, 0.0)
        _td_log(logarithm, logarithm)
        _td_mul(logarithm, logarithm, exponent, 0.0, 0.0)
        if load_f64(logarithm, 0) > 1100.0:
            return _math_overflow(negative)
        if load_f64(logarithm, 0) < -1100.0:
            return _math_underflow(negative)
        scale: i64 = _td_exp(logarithm, logarithm)
        result = _td_scale(logarithm, scale, True, negative)
    if (
        _is_infinite(result)
        or result == 0.0
        or _absolute(result) < 2.2250738585072014e-308
    ):
        pcc_errno_set(34)
    return result


# Shared owned raw complex numeric services. The public Linux pair ABI
# calls these two finite caller-buffer boundaries, not public host libm.
@c_abi_export("pcc_numeric_complex_neg")
def _complex_neg(value: float) -> float:
    return _float_from_bits(f64_bits(value) ^ -9223372036854775808)



@c_abi_export("pcc_numeric_complex_invalid")
def _complex_invalid(value: float) -> float:
    # An actual nonfinite operand owns the invalid exception; do not fold
    # a literal zero/zero into a precomputed quiet NaN.
    zero: float = value - value
    return f64_div(zero, zero)



@c_abi_export("pcc_numeric_complex_infinity")
def _complex_infinity(sign: float) -> float:
    return pcc_copysign(_float_from_bits(9218868437227405312), sign)



@c_abi_export("pcc_numeric_complex_sin_component")
def _complex_sin(value: float) -> float:
    # sin of a component, without the domain error math.sin reports for an
    # infinity: the complex functions report their own special cases.
    if _is_nan(value) or _is_infinite(value):
        return value - value
    return pcc_sin(value)


@c_abi_export("pcc_numeric_complex_cos_component")
def _complex_cos(value: float) -> float:
    if _is_nan(value) or _is_infinite(value):
        return value - value
    return pcc_cos(value)


@c_abi_export("pcc_numeric_complex_exp_component")
def _complex_exp(value: float) -> float:
    # Reuse the stable Horner reducer rather than accumulate 18 full
    # magnitude terms under directed rounding. Scale exactly by powers two.
    if value < -745.1332191019411:
        return _math_underflow_value(0)
    nearest: float = _round_ties_even(value * 1.4426950408889634)
    exponent: i64 = float_to_i64(nearest)
    reduced: float = (value - nearest * 0.6931471803691238) - nearest * 1.9082149292705877e-10
    return _scale_binary64(1.0 + _expm1_reduced(reduced), exponent, False)


@c_abi_export("pcc_numeric_complex_finish_component")
def _complex_finish_component(value: float) -> float:
    # A genuinely tiny nonzero final transcendental component is inexact.
    # Raise underflow here, not in normalized or pre-scaled phase powers.
    magnitude: i64 = f64_bits(value) & 9223372036854775807
    if magnitude != 0 and magnitude < 4503599627370496:
        tiny: float = value + value * value
        if tiny == 0.0:
            return value
        return tiny
    return value


@c_abi_export("pcc_numeric_complex_scale_hyperbolic_tail")
def _complex_scaled_hyperbolic(magnitude: float, coefficient: float) -> float:
    # For x >= 22, sinh(x) and cosh(x) are exp(x)/2 to binary64
    # relative precision. Multiply the coefficient before the final scale:
    # an overflowing exp(x) alone may still have a finite scaled component.
    if coefficient == 0.0:
        return coefficient
    if magnitude <= 700.0:
        return coefficient * (0.5 * _complex_exp(magnitude))
    if magnitude <= 1400.0:
        factor: float = _complex_exp(magnitude * 0.5)
        return (coefficient * factor) * (0.5 * factor)
    if magnitude <= 1456.0:
        # A quarter is exact binary scaling, unlike dividing x by three.
        factor = _complex_exp(magnitude * 0.25)
        return (((coefficient * factor) * factor) * factor) * (0.5 * factor)
    return _math_overflow_value(f64_signbit(coefficient))



@c_abi_typed_export("pcc_numeric_complex_store_pair", "void", ("ptr","f64","f64"))
def _complex_store_pair(out, real: float, imag: float) -> None:
    store_f64(out, 0, _complex_finish_component(real))
    store_f64(out, 8, _complex_finish_component(imag))



@c_abi_typed_export("pcc_numeric_complex_hyperbolic_into", "void", ("f64","f64","i64","ptr"))
def _complex_hyperbolic_into(a: float, b: float, cosine: i64, out) -> None:
    # csinh(a+ib) and ccosh(a+ib) share the exact same real trig
    # reductions and scale magnitudes. Special values are handled before
    # any 0*infinity, spurious domain error or invalid comparison.
    if _is_nan(a):
        q: float = _nan_result(a)
        if _is_nan(b):
            other: float = _nan_result(b)
            _complex_store_pair(out, q, other)
            return
        if b == 0.0:
            _complex_store_pair(out, q, b)
            return
        _complex_store_pair(out, q, q)
        return
    if _is_infinite(a):
        if _is_nan(b):
            q = _nan_result(b)
            _complex_store_pair(out, _absolute(a), q)
            return
        if _is_infinite(b):
            q = _complex_invalid(b)
            _complex_store_pair(out, _absolute(a), q)
            return
        if b == 0.0:
            if cosine != 0:
                _complex_store_pair(out, _absolute(a), _complex_neg(b) if f64_signbit(a) else b)
                return
            _complex_store_pair(out, a, b)
            return
        sine: float = _complex_sin(b)
        cos_b: float = _complex_cos(b)
        if cosine != 0:
            _complex_store_pair(out, _complex_infinity(cos_b), _complex_infinity(_complex_neg(sine) if f64_signbit(a) else sine))
            return
        _complex_store_pair(out, _complex_infinity(_complex_neg(cos_b) if f64_signbit(a) else cos_b), _complex_infinity(sine))
        return
    if _is_nan(b):
        q = _nan_result(b)
        if a == 0.0:
            if cosine != 0:
                _complex_store_pair(out, q, 0.0)
                return
            _complex_store_pair(out, a, q)
            return
        if cosine == 0:
            q = _complex_invalid(a)
        _complex_store_pair(out, q, q)
        return
    if _is_infinite(b):
        q = _complex_invalid(b)
        if a == 0.0:
            if cosine != 0:
                _complex_store_pair(out, q, 0.0)
                return
            _complex_store_pair(out, a, q)
            return
        _complex_store_pair(out, q, q)
        return

    magnitude: float = _absolute(a)
    if b == 0.0:
        if cosine != 0:
            imag: float = _complex_neg(b) if f64_signbit(a) else b
            if magnitude != 0.0 and magnitude < 2.2250738585072014e-308:
                imag = pcc_sinh(a) * b
            _complex_store_pair(out, pcc_cosh(a), imag)
            return
        if magnitude < 7.450580596923828e-9:
            _complex_store_pair(out, a, b)
            return
        _complex_store_pair(out, pcc_sinh(a), b)
        return
    sine = _complex_sin(b)
    cos_b = _complex_cos(b)
    if magnitude >= 22.0:
        if cosine != 0:
            _complex_store_pair(out, _complex_scaled_hyperbolic(magnitude, cos_b), _complex_scaled_hyperbolic(magnitude, _complex_neg(sine) if f64_signbit(a) else sine))
            return
        _complex_store_pair(out, _complex_scaled_hyperbolic(magnitude, _complex_neg(cos_b) if f64_signbit(a) else cos_b), _complex_scaled_hyperbolic(magnitude, sine))
        return
    sinh_a: float = a
    cosh_a: float = 1.0
    if magnitude >= 7.450580596923828e-9:
        sinh_a = pcc_sinh(a)
        cosh_a = pcc_cosh(a)
    if cosine != 0:
        _complex_store_pair(out, cosh_a * cos_b, sinh_a * sine)
        return
    _complex_store_pair(out, sinh_a * cos_b, cosh_a * sine)
    return



@c_abi_typed_export("pcc_numeric_complex_tanh_into", "void", ("f64","f64","ptr"))
def _complex_tanh_into(a: float, b: float, out) -> None:
    if _is_nan(a):
        q: float = _nan_result(a)
        if _is_nan(b):
            other: float = _nan_result(b)
            _complex_store_pair(out, q, other)
            return
        if b == 0.0:
            _complex_store_pair(out, q, b)
            return
        if _is_infinite(b):
            q = _complex_invalid(b)
        _complex_store_pair(out, q, q)
        return
    if _is_infinite(a):
        if _is_nan(b):
            q = _nan_result(b)
            _complex_store_pair(out, pcc_copysign(1.0, a), pcc_copysign(0.0, q))
            return
        if _is_infinite(b):
            _complex_store_pair(out, pcc_copysign(1.0, a), pcc_copysign(0.0, b))
            return
        if b == 0.0:
            _complex_store_pair(out, pcc_copysign(1.0, a), b)
            return
        sine: float = _complex_sin(b)
        cos_b: float = _complex_cos(b)
        sign: i64 = (f64_bits(sine) ^ f64_bits(cos_b)) & -9223372036854775808
        _complex_store_pair(out, pcc_copysign(1.0, a), _float_from_bits(sign))
        return
    if _is_nan(b):
        q = _nan_result(b)
        if a == 0.0:
            _complex_store_pair(out, a, q)
            return
        _complex_store_pair(out, q, q)
        return
    if _is_infinite(b):
        q = _complex_invalid(b)
        if a == 0.0:
            _complex_store_pair(out, a, q)
            return
        _complex_store_pair(out, q, q)
        return
    if b == 0.0:
        if _absolute(a) < 7.450580596923828e-9:
            _complex_store_pair(out, a, b)
        else:
            _complex_store_pair(out, pcc_tanh(a), b)
        return
    if a == 0.0:
        if _absolute(b) < 7.450580596923828e-9:
            _complex_store_pair(out, a, b)
        else:
            _complex_store_pair(out, a, pcc_tan(b))
        return

    magnitude: float = _absolute(a)
    sine = _complex_sin(b)
    cos_b = _complex_cos(b)
    if magnitude >= 20.0:
        # The omitted denominator correction is O(exp(-2|a|)) < 2**-57.
        # Compute sin(2*b) through the reduced components, never overflow
        # the phase by forming 2*b for a large finite b.
        coefficient: float = (4.0 * sine) * cos_b
        if coefficient == 0.0:
            _complex_store_pair(out, pcc_copysign(1.0, a), coefficient)
            return
        if magnitude > 745.0:
            _complex_store_pair(out, pcc_copysign(1.0, a), _math_underflow_value(f64_signbit(coefficient)))
            return
        factor: float = _complex_exp(_complex_neg(magnitude))
        _complex_store_pair(out, pcc_copysign(1.0, a), coefficient * factor * factor)
        return

    # tanh(a+ib) = (sinh(a)cosh(a) + i*sin(b)cos(b)) /
    #               (sinh(a)^2 + cos(b)^2).
    # Normalize both denominator components to avoid a false zero at
    # a pole, and don't square a normalized fraction too small to matter.
    sinh_a: float = a
    cosh_a: float = 1.0
    if magnitude >= 3.725290298461914e-9:
        sinh_a = pcc_sinh(a)
        cosh_a = pcc_cosh(a)
    scale: float = _absolute(sinh_a)
    if _absolute(cos_b) > scale:
        scale = _absolute(cos_b)
    u: float = f64_div(sinh_a, scale)
    v: float = f64_div(cos_b, scale)
    denominator: float = 0.0
    if _absolute(u) >= 7.450580596923828e-9:
        denominator = u * u
    if _absolute(v) >= 7.450580596923828e-9:
        denominator = denominator + v * v
    real_part: float = f64_div(f64_div(u * cosh_a, denominator), scale)
    imag_part: float = f64_div(f64_div(v * sine, denominator), scale)
    _complex_store_pair(out, real_part, imag_part)
    return


# ceil(10**p / 2**(floor(log2 10**p) - 127)) as (high, low) signed i64 lanes
# for p = -343 .. 341; tests/python/test_freestanding_libc_numeric.py checks
# every entry against that formula.
define_global_i64_array(
    "pcc_numeric_pow10_table",
    -0x40D6235457D02152, 0x7432EE873880FC34,  # 1e-343
    -0x110BAC296DC429A6, 0x113FAA2906A13B40,  # 1e-342
    -0x6AA74B99E49A9A08, 0x4AC7CA59A424C508,  # 1e-341
    -0x45511E805DC1408A, 0x5D79BCF00D2DF64A,  # 1e-340
    -0x16A56620753190AD, -0x0B27D3D3EF868C23,  # 1e-339
    -0x6E275FD4493EFA6C, 0x79071B9B8A4BE86A,  # 1e-338
    -0x49B137C95B8EB907, -0x68B71D7D93211D7B,  # 1e-337
    -0x1C1D85BBB2726749, -0x02E4E4DCF7E964DA,  # 1e-336
    -0x719273954F87808E, -0x01CF0F0A1AF1DF08,  # 1e-335
    -0x4DF7107AA36960B1, -0x4242D2CCA1AE56CA,  # 1e-334
    -0x2174D4994C43B8DD, -0x52D3877FCA19EC7D,  # 1e-333
    -0x74E904DFCFAA538A, 0x4C3BCB5021AFCC32,  # 1e-332
    -0x52234617C394E86D, -0x20B541DBD5E440C2,  # 1e-331
    -0x26AC179DB47A2288, -0x28E29252CB5D50F2,  # 1e-330
    -0x782B8EC290CC5595, -0x798D9B73BF1A5297,  # 1e-329
    -0x5636727334FF6AFA, 0x680EFDAF511F18C3,  # 1e-328
    -0x2BC40F10023F45B8, 0x0212BD1B2566DEF3,  # 1e-327
    -0x7B5A896A01678B93, 0x014BB630F7604B58,  # 1e-326
    -0x5A312BC481C16E78, 0x419EA3BD35385E2E,  # 1e-325
    -0x30BD76B5A231CA16, 0x52064CAC828675BA,  # 1e-324
    -0x7E766A31855F1E4E, 0x7343EFEBD1940994,  # 1e-323
    -0x5E1404BDE6B6E5E1, 0x1014EBE6C5F90BF9,  # 1e-322
    -0x359905ED60649F5A, -0x2BE5D91F8888B109,  # 1e-321
    -0x02FF4768B87DC730, -0x76DF4F676AAADD4B,  # 1e-320
    -0x61DF8CA1734E9C7E, 0x55B46E5F5D5535B1,  # 1e-319
    -0x3A576FC9D022439E, -0x14DE7608CB557CE2,  # 1e-318
    -0x08ED4BBC442AD485, -0x5A16138AFE2ADC1B,  # 1e-317
    -0x65944F55AA9AC4D3, 0x47B233C92125366F,  # 1e-316
    -0x3EF9632B15417608, -0x66613F4496917BF5,  # 1e-315
    -0x0EB7BBF5DA91D38A, -0x3FF98F15BC35DAF2,  # 1e-314
    -0x6932D579A89B2436, 0x380406926A5E5729,  # 1e-313
    -0x437F8AD812C1ED44, -0x39FAF7C8FB0A130D,  # 1e-312
    -0x145F6D8E17726895, -0x0879B5BB39CC97D1,  # 1e-311
    -0x6CBBA478CEA7815D, 0x7AB3EE6AFBE0211E,  # 1e-310
    -0x47EA8D97025161B4, 0x5960EA05BAD82965,  # 1e-309
    -0x19E530FCC2E5BA21, 0x6FB92487298E33BE,  # 1e-308
    -0x702F3E9DF9CF9455, -0x5A2C492B86071FA9,  # 1e-307
    -0x4C3B0E457843796A, -0x70B75B766788E793,  # 1e-306
    -0x1F49D1D6D65457C4, 0x331ACDABFE94DE88,  # 1e-305
    -0x738E232645F4B6DB, -0x600F3F7480E2F4EB,  # 1e-304
    -0x5071ABEFD771E491, 0x07ECF0AE5EE44DDA,  # 1e-303
    -0x248E16EBCD4E5DB6, -0x3617D32609629EAF,  # 1e-302
    -0x76D8CE536050FA92, -0x41CEE3F7C5DDA32D,  # 1e-301
    -0x548F01E838653936, 0x6DBD630A48AAF407,  # 1e-300
    -0x29B2C262467E8783, 0x092CBBCCDAD5B109,  # 1e-299
    -0x7A0FB97D6C0F14B2, 0x25BBF56008C58EA6,  # 1e-298
    -0x5893A7DCC712D9DF, -0x50D50D47F5090DB1,  # 1e-297
    -0x2EB891D3F8D79056, 0x1AF5AF660DB4AEE2,  # 1e-296
    -0x7D335B247B86BA36, 0x50D98D9FC890ED4E,  # 1e-295
    -0x5C8031ED9A6868C4, -0x1AF00EF8454AD75F,  # 1e-294
    -0x33A03E69010282F4, 0x1E53ED49A96272C9,  # 1e-293
    -0x00884E03414323B1, 0x25E8E89C13BB0F7B,  # 1e-292
    -0x605530C208C9F64F, 0x77B191618C54E9AD,  # 1e-291
    -0x386A7CF28AFC73E3, -0x2A620A461095DBE8,  # 1e-290
    -0x06851C2F2DBB90DB, 0x4B0573286B44AD1E,  # 1e-289
    -0x6413319D7C953A89, 0x4EE367F9430AEC33,  # 1e-288
    -0x3D17FE04DBBA892B, 0x229C41F793CDA740,  # 1e-287
    -0x0C5DFD8612A92B76, 0x6B43527578C11110,  # 1e-286
    -0x67BABE73CBA9BB2A, -0x7CF5EC7694875556,  # 1e-285
    -0x41A96E10BE9429F4, 0x23CC986BC656D554,  # 1e-284
    -0x1213C994EE393471, 0x2CBFBE86B7EC8AA9,  # 1e-283
    -0x6B4C5DFD14E3C0C7, 0x7BF7D71432F3D6AA,  # 1e-282
    -0x461F757C5A1CB0F9, -0x250A3326C04F33AC,  # 1e-281
    -0x17A752DB70A3DD37, -0x2E4CBFF070630097,  # 1e-280
    -0x6EC893C926666A42, 0x23100809B9C21FA2,  # 1e-279
    -0x4A7AB8BB700004D3, -0x542BF5F3D7CD5875,  # 1e-278
    -0x1D1966EA4C000607, 0x16C90C8F323F516D,  # 1e-277
    -0x722FE0526F8003C5, -0x51C2582680986D1C,  # 1e-276
    -0x4EBBD8670B6004B6, -0x6632EE3020BE8863,  # 1e-275
    -0x226ACE80CE3805E3, 0x40405643D711D584,  # 1e-274
    -0x7582C11080E303AE, 0x482835EA666B2573,  # 1e-273
    -0x52E37154A11BC49A, -0x25CDBC9AFFFA1130,  # 1e-272
    -0x279C4DA9C962B5C0, -0x6F412BC1BFF8957D,  # 1e-271
    -0x78C1B08A1DDDB198, 0x5A7744A6E804A292,  # 1e-270
    -0x56F21CACA5551DFE, 0x711515D0A205CB37,  # 1e-269
    -0x2CAEA3D7CEAA657D, 0x0D5A5B44CA873E04,  # 1e-268
    -0x7BED2666E12A7F6F, -0x17A786F5016B793D,  # 1e-267
    -0x5AE8700099751F4A, 0x626E974DBE39A873,  # 1e-266
    -0x31A28C00BFD2671D, -0x04F5C2DED237ED70,  # 1e-265
    -0x7F05978077E38072, 0x7CE66634BC9D0B9A,  # 1e-264
    -0x5EC6FD6095DC608E, 0x1C1FFFC1EBC44E81,  # 1e-263
    -0x3678BCB8BB5378B2, -0x5CD8004D994A9DDF,  # 1e-262
    -0x0416EBE6EA2856DE, 0x4BF1FF9F0062BAA9,  # 1e-261
    -0x628E53705259364B, 0x6F773FC3603DB4AA,  # 1e-260
    -0x3B31E84C66EF83DE, -0x34AAF04BC7B2DE2C,  # 1e-259
    -0x09FE625F80AB64D5, 0x7E2A53A146606A49,  # 1e-258
    -0x663EFD7BB06B1F05, 0x2EDA7444CBFC426E,  # 1e-257
    -0x3FCEBCDA9C85E6C7, -0x056EEEAA0104ACF7,  # 1e-256
    -0x0FC26C1143A76078, 0x793555AB7EBA27CB,  # 1e-255
    -0x69D9838ACA489C4B, 0x4BC1558B2F3458DF,  # 1e-254
    -0x444FE46D7CDAC35E, -0x614E551204FE90E9,  # 1e-253
    -0x1563DD88DC117435, 0x465E15A979C1CADD,  # 1e-252
    -0x6D5E6A75898AE8A1, 0x0BFACD89EC191ECA,  # 1e-251
    -0x48B60512EBEDA2CA, -0x31067F1398E09984,  # 1e-250
    -0x1AE38657A6E90B7C, -0x7D481ED87F18BFE5,  # 1e-249
    -0x70CE33F6C851A72E, -0x2E4D13474F6F77EF,  # 1e-248
    -0x4D01C0F47A6610F9, -0x79E05819234B55EA,  # 1e-247
    -0x2042313198FF9537, 0x67A791E093E1D49B,  # 1e-246
    -0x74295EBEFF9FBD43, -0x1F3744D3A392DB1F,  # 1e-245
    -0x5133B66EBF87AC93, 0x58FAE9F773886E19,  # 1e-244
    -0x2580A40A6F6997B8, -0x50C65B8AAF957661,  # 1e-243
    -0x7770668685A1FED3, 0x6D8406C952429604,  # 1e-242
    -0x554C8028270A7E88, -0x371AF784592CC47C,  # 1e-241
    -0x2A9FA03230CD1E2A, -0x04E1B5656F77F59B,  # 1e-240
    -0x7AA3C41F5E8032DA, 0x5CF2EEA09A550680,  # 1e-239
    -0x594CB52736203F91, -0x0BD055B73F15B7E1,  # 1e-238
    -0x2F9FE27103A84F75, -0x0EC46B250EDB25D9,  # 1e-237
    -0x7DC3ED86A24931A9, 0x76C53D08D6B70859,  # 1e-236
    -0x5D34E8E84ADB7E13, 0x54768C4B0C64CA6F,  # 1e-235
    -0x348223225D925D98, -0x566BD0A2308202F6,  # 1e-234
    -0x01A2ABEAF4F6F4FE, -0x2C06C4CABCA283B3,  # 1e-233
    -0x6105AB72D91A591F, -0x3B843AFEB5E59250,  # 1e-232
    -0x3947164F8F60EF66, 0x359AB6419CA1091C,  # 1e-231
    -0x0798DBE373392B40, -0x3CFE9C2DFC36B49D,  # 1e-230
    -0x64BF896E2803BB08, 0x79E0DE63425DCF1E,  # 1e-229
    -0x3DEF6BC9B204A9CA, -0x67A6EA03ED0ABD1B,  # 1e-228
    -0x0D6B46BC1E85D43C, 0x3E6F5B7B17B2939E,  # 1e-227
    -0x68630C359313A4A6, -0x58FA66D3113063BD,  # 1e-226
    -0x427BCF42F7D88DCF, 0x50C6FF782A838354,  # 1e-225
    -0x131AC313B5CEB143, -0x5B0740A9CADB9BD7,  # 1e-224
    -0x6BF0B9EC51A12ECA, -0x78E4886A1EC94166,  # 1e-223
    -0x46ECE86766097A7C, 0x28E2557B59846E40,  # 1e-222
    -0x18A822813F8BD91B, 0x331AEADA2FE589D0,  # 1e-221
    -0x6F691590C7B767B1, 0x3FF0D2C85DEF7622,  # 1e-220
    -0x4B435AF4F9A5419D, 0x0FED077A756B53AA,  # 1e-219
    -0x1E1431B2380E9205, -0x2C17B6A6ED39D76B,  # 1e-218
    -0x72CC9F0F63091B43, 0x64712DD7ABBBD95D,  # 1e-217
    -0x4F7FC6D33BCB6214, -0x427286B26955304C,  # 1e-216
    -0x235FB8880ABE3A99, -0x130F285F03AA7C5F,  # 1e-215
    -0x761BD35506B6E4A0, -0x0BE9793B624A8DBB,  # 1e-214
    -0x53A2C82A48649DC7, 0x311C2875C522CED6,  # 1e-213
    -0x288B7A34DA7DC539, 0x7D633293366B828C,  # 1e-212
    -0x79572C61088E9B44, -0x51A20063FDFCCE68,  # 1e-211
    -0x57ACF7794AB24215, -0x260A807CFD7C0203,  # 1e-210
    -0x2D9835579D5ED29A, -0x2F8D209C3CDB0284,  # 1e-209
    -0x7C7F2156C25B43A0, 0x4247CB9E59F71E6E,  # 1e-208
    -0x5B9EE9AC72F21488, 0x52D9BE85F074E609,  # 1e-207
    -0x3286A4178FAE99AA, 0x67902E276C921F8C,  # 1e-206
    -0x7F94268EB9CD200A, 0x00BA1CD8A3DB53B7,  # 1e-205
    -0x5F7930326840680D, -0x7F175BF1332DD75B,  # 1e-204
    -0x37577C3F02508210, 0x6122CD128006B2CE,  # 1e-203
    -0x052D5B4EC2E4A294, 0x796B805720085F82,  # 1e-202
    -0x633C591139CEE59D, -0x341CCFC98BFAC44F,  # 1e-201
    -0x3C0B6F5588429F04, -0x412403BBEEF97563,  # 1e-200
    -0x0B0E4B2AEA5346C5, -0x116D04AAEAB7D2BB,  # 1e-199
    -0x66E8EEFAD2740C3B, 0x751BDD152D4D1C4B,  # 1e-198
    -0x40A32AB987110F4A, -0x2D9D2BA5875F9CA2,  # 1e-197
    -0x10CBF567E8D5531C, -0x7904768EE93783CB,  # 1e-196
    -0x6A7F7960F18553F2, -0x2BA2CA1951C2B25F,  # 1e-195
    -0x451F57B92DE6A8EE, -0x768B7C9FA6335EF6,  # 1e-194
    -0x16672DA779605329, 0x2BD1A438703FC94C,  # 1e-193
    -0x6E007C88ABDC33FA, 0x7B6306A34627DDD0,  # 1e-192
    -0x49809BAAD6D340F8, 0x1A3BC84C17B1D543,  # 1e-191
    -0x1BE0C2958C881136, 0x20CABA5F1D9E4A94,  # 1e-190
    -0x716C799D77D50AC2, 0x547EB47B7282EE9D,  # 1e-189
    -0x4DC79804D5CA4D73, -0x16619E65B0DC55BC,  # 1e-188
    -0x21397E060B3CE0CF, 0x6405FA00E2EC94D5,  # 1e-187
    -0x74C3EEC3C7060C82, -0x217C43BF722C22FB,  # 1e-186
    -0x51F4EA74B8C78FA2, -0x69DB54AF4EB72BBA,  # 1e-185
    -0x26722511E6F9738A, 0x3BADD624DD9B0958,  # 1e-184
    -0x7807572B305BE837, -0x1AB35A28F57F1A29,  # 1e-183
    -0x56092CF5FC72E244, 0x5E9FCF4CCD211F4D,  # 1e-182
    -0x2B8B78337B8F9AD5, 0x7647C32000696720,  # 1e-181
    -0x7B372B202D39C0C5, 0x29ECD9F40041E074,  # 1e-180
    -0x5A04F5E8388830F7, -0x0B97EF8EFFADA76F,  # 1e-179
    -0x3086336246AA3D34, 0x7182148D4066EEB5,  # 1e-178
    -0x7E53E01D6C2A6641, -0x390EB327B7BFAACF,  # 1e-177
    -0x5DE8D824C734FFD1, -0x47525FF1A5AF9583,  # 1e-176
    -0x35630E2DF9023FC5, -0x5926F7EE0F1B7AE3,  # 1e-175
    -0x02BBD1B97742CFB6, -0x6F70B5E992E2599C,  # 1e-174
    -0x61B56313EA89C1D2, -0x65A671B1FBCD7801,  # 1e-173
    -0x3A22BBD8E52C3246, 0x40EFF1E1853F29FE,  # 1e-172
    -0x08AB6ACF1E773ED8, -0x2ED411A619710B83,  # 1e-171
    -0x656B22C1730A8747, -0x7D448B07CFE6A731,  # 1e-170
    -0x3EC5EB71CFCD2919, -0x1C95ADC9C3E050FE,  # 1e-169
    -0x0E77664E43C0735F, -0x23BB193C34D8653E,  # 1e-168
    -0x690A9FF0EA58481B, 0x29AB103A5EF8C0BA,  # 1e-167
    -0x434D47ED24EE5A22, 0x7415D448F6B6F0E8,  # 1e-166
    -0x142099E86E29F0AA, 0x111B495B3464AD22,  # 1e-165
    -0x6C94603144DA366B, -0x354EF226FF4113CB,  # 1e-164
    -0x47B9783D9610C405, 0x3D5D514F40EEA743,  # 1e-163
    -0x19A7D64CFB94F506, 0x0CB4A5A3112A5113,  # 1e-162
    -0x7008E5F01D3D1924, 0x47F0E785EABA72AC,  # 1e-161
    -0x4C0B1F6C248C5F6D, 0x59ED216765690F57,  # 1e-160
    -0x1F0DE7472DAF7748, 0x306869C13EC3532D,  # 1e-159
    -0x7368B08C7C8DAA8D, 0x1E414218C73A13FC,  # 1e-158
    -0x5042DCAF9BB11531, -0x1A2E6D6106F76705,  # 1e-157
    -0x245393DB829D5A7D, -0x20BA08B948B540C6,  # 1e-156
    -0x76B43C6931A2588E, 0x6B8BBA8C328EB784,  # 1e-155
    -0x54614B837E0AEEB1, 0x066EA92F3F326565,  # 1e-154
    -0x29799E645D8DAA5E, -0x37F5AC84F1010142,  # 1e-153
    -0x79EC02FEBA788A7B, -0x42F98BD316A0A0C9,  # 1e-152
    -0x586703BE6916AD19, 0x2C48113823B73705,  # 1e-151
    -0x2E80C4AE035C5860, -0x08A5EA79D35AFB3A,  # 1e-150
    -0x7D107AECC219B73C, -0x6567B28C2418DD04,  # 1e-149
    -0x5C5499A7F2A0250B, -0x3EC19F2F2D1F1445,  # 1e-148
    -0x3369C011EF482E4D, 0x318DF905079926A9,  # 1e-147
    -0x004430166B1A39E1, -0x020E88B9B6808FAD,  # 1e-146
    -0x602A9E0E02F0642D, -0x01491574121059CC,  # 1e-145
    -0x3835459183AC7D38, -0x019B5AD11694703F,  # 1e-144
    -0x064296F5E4979C85, 0x3DFDCE7AA3C673B1,  # 1e-143
    -0x63E99E59AEDEC1D3, 0x06BEA10CA65C084F,  # 1e-142
    -0x3CE405F01A967248, 0x486E494FCFF30A63,  # 1e-141
    -0x0C1D076C213C0EDA, 0x5A89DBA3C3EFCCFB,  # 1e-140
    -0x679224A394C58949, -0x0769D6B9A58A1FE3,  # 1e-139
    -0x4176ADCC79F6EB9B, -0x09444C680EECA7DC,  # 1e-138
    -0x11D4593F9874A681, 0x746AA07DED582E2D,  # 1e-137
    -0x6B24B7C7BF48E811, -0x573D5BB14BA8E323,  # 1e-136
    -0x45EDE5B9AF1B2215, -0x6D0CB29D9E931BEC,  # 1e-135
    -0x17695F281AE1EA9A, 0x77B020BAF9C81D18,  # 1e-134
    -0x6EA1DB7910CD32A0, 0x0ACE1474DC1D122F,  # 1e-133
    -0x4A4A525755007F48, 0x0D819992132456BB,  # 1e-132
    -0x1CDCE6ED2A409F1A, 0x10E1FFF697ED6C6A,  # 1e-131
    -0x720A10543A686371, -0x3572C005E10B9C3E,  # 1e-130
    -0x4E8C946949027C4D, -0x42CF7007594E834D,  # 1e-129
    -0x222FB9839B431B60, -0x53834C092FA22421,  # 1e-128
    -0x755DD3F24109F11C, 0x6BCDF07A423AA96C,  # 1e-127
    -0x52B548EED14C6D63, -0x793E93672D36AC39,  # 1e-126
    -0x27629B2A859F88BC, -0x178E3840F8845748,  # 1e-125
    -0x789DA0FA9383B575, 0x11471CD764AD4973,  # 1e-124
    -0x56C509393864A2D3, -0x2A671BF2C2276430,  # 1e-123
    -0x2C764B87867DCB87, 0x4AFF1D108D4EC2C4,  # 1e-122
    -0x7BC9EF34B40E9F35, -0x31208DD5A7AEC645,  # 1e-121
    -0x5ABC6B01E1124702, -0x3D68B14B119A77D7,  # 1e-120
    -0x316B85C25956D8C2, 0x733D226229FEEA33,  # 1e-119
    -0x7EE3339977D64779, 0x0806357D5A3F5260,  # 1e-118
    -0x5E9C007FD5CBD958, -0x35F83D234F30D908,  # 1e-117
    -0x3643009FCB3ECFAE, -0x03764C6C22FD0F4A,  # 1e-116
    -0x03D3C0C7BE0E8399, -0x4453DF872BBC531D,  # 1e-115
    -0x6264587CD6C91240, -0x2AB46BB47B55B3F2,  # 1e-114
    -0x3AFD6E9C0C7B56CF, 0x0A9E795E65D4DF12,  # 1e-113
    -0x09BCCA430F9A2C83, 0x4D4617B5FF4A16D6,  # 1e-112
    -0x6615FE69E9C05BD2, 0x504BCED1BF8E4E46,  # 1e-111
    -0x3F9B7E04643072C7, -0x1BA13D79D08E1E29,  # 1e-110
    -0x0F825D857D3C8F78, 0x5D767327BB4E5A4D,  # 1e-109
    -0x69B17A736E45D9AB, 0x3A6A07F8D510F870,  # 1e-108
    -0x441DD91049D75016, -0x76FB7608F5AAC974,  # 1e-107
    -0x15254F545C4D241B, 0x2B45AC74CCEA842F,  # 1e-106
    -0x6D375194B9B03691, 0x3B0B8BC90012929E,  # 1e-105
    -0x488525F9E81C4435, 0x09CE6EBB40173745,  # 1e-104
    -0x1AA66F7862235543, -0x33BDF595EFE2FAEA,  # 1e-103
    -0x70A805AB3D56154A, -0x6056B97DB5EDDCD2,  # 1e-102
    -0x4CD207160CAB9A9C, 0x47939822DC96ABFA,  # 1e-101
    -0x200688DB8FD68143, 0x59787E2B93BC56F8,  # 1e-100
    -0x7404158939E610CA, 0x57EB4EDB3C55B65B,  # 1e-99
    -0x51051AEB885F94FD, -0x1219DD6DF494DC0E,  # 1e-98
    -0x254661A66A777A3C, -0x16A054C971BA1312,  # 1e-97
    -0x774BFD08028AAC65, 0x11DBCB0218EBB415,  # 1e-96
    -0x551EFC4A032D577F, -0x29AD423D60D95EE6,  # 1e-95
    -0x2A66BB5C83F8AD5E, 0x4BE76D3346F04960,  # 1e-94
    -0x7A803519D27B6C5B, 0x6F70A4400C562DDC,  # 1e-93
    -0x59204260471A4772, -0x34B332AFF09446AD,  # 1e-92
    -0x2F6852F858E0D94E, 0x7E2000A41346A7A8,  # 1e-91
    -0x7DA133DB378C87D1, -0x712BFF9973F3D737,  # 1e-90
    -0x5D0980D2056FA9C5, 0x728900802F0F32FB,  # 1e-89
    -0x344BE10686CB9436, 0x4F2B40A03AD2FFBA,  # 1e-88
    -0x015ED948287E7944, -0x1D09EF37B6784057,  # 1e-87
    -0x60DB47CD194F0BCA, 0x0DD9CA7D2DF4D7CA,  # 1e-86
    -0x391219C05FA2CEBD, -0x6EAFC2E3868DF244,  # 1e-85
    -0x0756A030778B826C, 0x75A44C6397CE912B,  # 1e-84
    -0x6496241E4AB73184, -0x36795041C11EE545,  # 1e-83
    -0x3DBBAD25DD64FDE5, -0x0417A45231669E97,  # 1e-82
    -0x0D2A986F54BE3D5E, -0x051D8D66BDC0463C,  # 1e-81
    -0x683A9F4594F6E65B, -0x2332786036982BE5,  # 1e-80
    -0x42494716FA349FF1, 0x5400E987BBC1C921,  # 1e-79
    -0x12DB98DCB8C1C7ED, 0x290123E9AAB23B69,  # 1e-78
    -0x6BC93F89F3791CF5, -0x065F498DF5509ADE,  # 1e-77
    -0x46BB8F6C70576432, -0x07F71BF172A4C196,  # 1e-76
    -0x186A73478C6D3D3E, -0x49F4E2EDCF4DF1FB,  # 1e-75
    -0x6F42880CB7C44647, -0x4E390DD4A190B73D,  # 1e-74
    -0x4B132A0FE5B557D8, 0x1E38AEB6360B1AF4,  # 1e-73
    -0x1DD7F493DF22ADCE, 0x25C6DA63C38DE1B1,  # 1e-72
    -0x72A6F8DC6B75ACA1, 0x579C487E5A38AD0F,  # 1e-71
    -0x4F50B713865317C9, 0x2D835A9DF0C6D852,  # 1e-70
    -0x2324E4D867E7DDBC, -0x071BCEBA9307719A,  # 1e-69
    -0x75F70F0740F0EA95, 0x1B8E9ECB641B5900,  # 1e-68
    -0x5374D2C9112D253B, -0x1D8DB981C2DDD0C0,  # 1e-67
    -0x2852077B55786E89, 0x5B0ED81DCC6ABB10,  # 1e-66
    -0x793344AD156B4516, -0x6716B8ED603D4B16,  # 1e-65
    -0x578015D85AC6165B, 0x3F2398D747B36225,  # 1e-64
    -0x2D601B4E71779BF2, -0x711380F2E65FC552,  # 1e-63
    -0x7C5C111106EAC177, 0x1953CF68300424AD,  # 1e-62
    -0x5B73155548A571D5, 0x5FA8C3423C052DD8,  # 1e-61
    -0x324FDAAA9ACECE4A, 0x3792F412CB06794E,  # 1e-60
    -0x7F71E8AAA0C140EF, -0x1D442774411BF42F,  # 1e-59
    -0x5F4E62D548F1912A, 0x5B6ACEAEAE9D0EC5,  # 1e-58
    -0x3721FB8A9B2DF575, -0x0DBA7DA5A5BBAD8A,  # 1e-57
    -0x04EA7A6D41F972D2, -0x11291D0F0F2A98ED,  # 1e-56
    -0x63128C84493BE7C3, 0x55464DD69685606C,  # 1e-55
    -0x3BD72FA55B8AE1B4, -0x55681EB3C3D94779,  # 1e-54
    -0x0ACCFB8EB26D9A21, -0x2AC22660B4CF9957,  # 1e-53
    -0x66C01D392F848055, -0x1AB957FC7101BFD6,  # 1e-52
    -0x407024877B65A06A, -0x2167ADFB8D422FCC,  # 1e-51
    -0x108C2DA95A3F0884, -0x69C1997A7092BBBF,  # 1e-50
    -0x6A579C89D8676553, -0x2218FFEC865BB557,  # 1e-49
    -0x44ED83AC4E813EA7, 0x5560C018580D5D53,  # 1e-48
    -0x1628E49762218E51, -0x55470FE191EF4B59,  # 1e-47
    -0x6DD98EDE9D54F8F3, -0x354C69ECFB358F17,  # 1e-46
    -0x494FF29644AA372F, 0x3D607B97C5FD0D23,  # 1e-45
    -0x1BA3EF3BD5D4C4FB, -0x734765824883AF95,  # 1e-44
    -0x7146758565A4FB1D, 0x77F3608E92ADB243,  # 1e-43
    -0x4D9812E6BF0E39E4, 0x55F038B237591ED4,  # 1e-42
    -0x20FE17A06ED1C85D, 0x6B6C46DEC52F6689,  # 1e-41
    -0x749ECEC445431D3A, 0x2323AC4B3B3DA016,  # 1e-40
    -0x51C682755693E489, -0x541368A1F5F2F7E5,  # 1e-39
    -0x26382312AC38DDAB, -0x691842CA736FB5DE,  # 1e-38
    -0x77E315EBABA38A8B, 0x7E50D64177DA2E55,  # 1e-37
    -0x55DBDB66968C6D2E, -0x221AF42E2A2F4616,  # 1e-36
    -0x2B52D2403C2F8879, -0x6AA1B139B4BB179B,  # 1e-35
    -0x7B13C368259DB54C, -0x42A50EC410F4EEC1,  # 1e-34
    -0x59D8B4422F05229F, -0x134E527515322A71,  # 1e-33
    -0x304EE152BAC66B46, 0x67DE18EDA5814AF3,  # 1e-32
    -0x7E314CD3B4BC030C, -0x7F15306B788F3128,  # 1e-31
    -0x5DBDA008A1EB03CF, -0x5EDA7C8656B2FD72,  # 1e-30
    -0x352D080ACA65C4C2, 0x096EE45813A04331,  # 1e-29
    -0x02784A0D7CFF35F3, -0x74356291E777AC03,  # 1e-28
    -0x618B2E486E1F81B8, 0x775EA264CF55347E,  # 1e-27
    -0x39EDF9DA89A76226, -0x6AC9B501FCD57E62,  # 1e-26
    -0x086978512C113AAF, 0x3A83DDBD83F52205,  # 1e-25
    -0x6541EB32BB8AC4AE, -0x3B6D95698D86CABD,  # 1e-24
    -0x3E9265FF6A6D75D9, 0x75B7053C0F178294,  # 1e-23
    -0x0E36FF7F4508D34F, 0x5324C68B12DD6339,  # 1e-22
    -0x68E25FAF8B258412, -0x2C0903E91435A1FC,  # 1e-21
    -0x431AF79B6DEEE516, -0x770B44E359430A7B,  # 1e-20
    -0x13E1B582496A9E5B, 0x2B31E9E3D06C32E6,  # 1e-19
    -0x6C6D11716DE2A2F9, 0x3AFF322E62439FD0,  # 1e-18
    -0x478855CDC95B4BB7, 0x09BEFEB9FAD487C3,  # 1e-17
    -0x196A6B413BB21EA5, 0x4C2EBE687989A9B4,  # 1e-16
    -0x6FE28308C54F5327, 0x0F9D37014BF60A11,  # 1e-15
    -0x4BDB23CAF6A327F1, 0x538484C19EF38C95,  # 1e-14
    -0x1ED1ECBDB44BF1ED, 0x2865A5F206B06FBA,  # 1e-13
    -0x734333F690AF7735, -0x06C07848BBD1BA2C,  # 1e-12
    -0x501400F434DB5502, -0x0870965AEAC628B7,  # 1e-11
    -0x2419013142122A42, -0x4A8CBBF1A577B2E4,  # 1e-10
    -0x768FA0BEC94B5A69, 0x31680A88F8953031,  # 1e-9
    -0x543388EE7B9E3104, -0x023DF2D4C94583C2,  # 1e-8
    -0x29406B2A1A85BD44, 0x3D32907604691B4D,  # 1e-7
    -0x79C842FA5093964B, -0x59C065B63D3E4EF0,  # 1e-6
    -0x583A53B8E4B87BDD, 0x0FCF80DC33721D54,  # 1e-5
    -0x2E48E8A71DE69AD5, -0x2C3C9EECBFB15B57,  # 1e-4
    -0x7CED916872B020C5, 0x645A1CAC083126EA,  # 1e-3
    -0x5C28F5C28F5C28F6, 0x3D70A3D70A3D70A4,  # 1e-2
    -0x3333333333333334, -0x3333333333333333,  # 1e-1
    -0x8000000000000000, 0x0000000000000000,  # 1e0
    -0x6000000000000000, 0x0000000000000000,  # 1e1
    -0x3800000000000000, 0x0000000000000000,  # 1e2
    -0x0600000000000000, 0x0000000000000000,  # 1e3
    -0x63C0000000000000, 0x0000000000000000,  # 1e4
    -0x3CB0000000000000, 0x0000000000000000,  # 1e5
    -0x0BDC000000000000, 0x0000000000000000,  # 1e6
    -0x6769800000000000, 0x0000000000000000,  # 1e7
    -0x4143E00000000000, 0x0000000000000000,  # 1e8
    -0x1194D80000000000, 0x0000000000000000,  # 1e9
    -0x6AFD070000000000, 0x0000000000000000,  # 1e10
    -0x45BC48C000000000, 0x0000000000000000,  # 1e11
    -0x172B5AF000000000, 0x0000000000000000,  # 1e12
    -0x6E7B18D600000000, 0x0000000000000000,  # 1e13
    -0x4A19DF0B80000000, 0x0000000000000000,  # 1e14
    -0x1CA056CE60000000, 0x0000000000000000,  # 1e15
    -0x71E43640FC000000, 0x0000000000000000,  # 1e16
    -0x4E5D43D13B000000, 0x0000000000000000,  # 1e17
    -0x21F494C589C00000, 0x0000000000000000,  # 1e18
    -0x7538DCFB76180000, 0x0000000000000000,  # 1e19
    -0x5287143A539E0000, 0x0000000000000000,  # 1e20
    -0x2728D948E8858000, 0x0000000000000000,  # 1e21
    -0x787987CD91537000, 0x0000000000000000,  # 1e22
    -0x5697E9C0F5A84C00, 0x0000000000000000,  # 1e23
    -0x2C3DE43133125F00, 0x0000000000000000,  # 1e24
    -0x7BA6AE9EBFEB7B60, 0x0000000000000000,  # 1e25
    -0x5A905A466FE65A38, 0x0000000000000000,  # 1e26
    -0x313470D80BDFF0C6, 0x0000000000000000,  # 1e27
    -0x7EC0C687076BF67C, 0x4000000000000000,  # 1e28
    -0x5E70F828C946F41B, 0x5000000000000000,  # 1e29
    -0x360D3632FB98B122, -0x5C00000000000000,  # 1e30
    -0x039083BFBA7EDD6A, 0x4D00000000000000,  # 1e31
    -0x623A5257D48F4A63, -0x0FE0000000000000,  # 1e32
    -0x3AC8E6EDC9B31CFB, 0x6C28000000000000,  # 1e33
    -0x097B20A93C1FE43A, -0x38CE000000000000,  # 1e34
    -0x65ECF469C593EEA4, 0x3C7F400000000000,  # 1e35
    -0x3F68318436F8EA4D, 0x4B9F100000000000,  # 1e36
    -0x0F423DE544B724E0, 0x1E86D40000000000,  # 1e37
    -0x698966AF4AF2770C, 0x1314448000000000,  # 1e38
    -0x43EBC05B1DAF14CF, 0x17D955A000000000,  # 1e39
    -0x14E6B071E51ADA03, 0x5DCFAB0800000000,  # 1e40
    -0x6D102E472F30C842, 0x5AA1CAE500000000,  # 1e41
    -0x485439D8FAFCFA53, -0x0EB5C261C0000000,  # 1e42
    -0x1A69484F39BC38E7, 0x6D9CCD05D0000000,  # 1e43
    -0x7081CD318415A391, -0x1B7DFFDC5E000000,  # 1e44
    -0x4CA2407DE51B0C75, -0x225D7FD375800000,  # 1e45
    -0x1FCAD09D5E61CF92, -0x2AF4DFC852E00000,  # 1e46
    -0x73DEC2625AFD21BB, 0x4526F422CC340000,  # 1e47
    -0x50D672FAF1BC6A2A, -0x698F4ED480BF0000,  # 1e48
    -0x250C0FB9AE2B84B4, 0x3C0CDD765F114000,  # 1e49
    -0x772789D40CDB32F1, -0x5A77F59604953800,  # 1e50
    -0x54F16C491011FFAD, -0x7115F2FB85BA8600,  # 1e51
    -0x2A2DC75B54167F98, 0x72A4904598D6D880,  # 1e52
    -0x7A5C9C99148E0FBF, 0x47A6DA2B7F864750,  # 1e53
    -0x58F3C3BF59B193AF, -0x666F6F49A09826DC,  # 1e54
    -0x2F30B4AF301DF89B, -0x000B4B1C08BE3093,  # 1e55
    -0x7D7E70ED7E12BB61, -0x40070EF18576DE5B,  # 1e56
    -0x5CDE0D28DD976A39, -0x5008D2ADE6D495F2,  # 1e57
    -0x3415907314FD44C7, -0x640B07596089BB6F,  # 1e58
    -0x011AF48FDA3C95F8, 0x02F236D04753D5B5,  # 1e59
    -0x60B0D8D9E865DDBB, 0x01D762422C946591,  # 1e60
    -0x38DD0F10627F552A, 0x424D3AD2B7B97EF6,  # 1e61
    -0x071452D47B1F2A75, -0x2D1F76789A58214D,  # 1e62
    -0x646CB3C4CCF37A89, 0x63CC55F49F88EB30,  # 1e63
    -0x3D87E0B60030592B, 0x3CBF6B71C76B25FC,  # 1e64
    -0x0CE9D8E3803C6F76, -0x7410B9B1C6BA1085,  # 1e65
    -0x6812278E3025C5AA, -0x688A740F1C344A53,  # 1e66
    -0x4216B171BC2F3714, 0x3D52EEED1CBEA318,  # 1e67
    -0x129C5DCE2B3B04D9, 0x4CA7AAA863EE4BDE,  # 1e68
    -0x6BA1BAA0DB04E308, -0x70173556C18B1095,  # 1e69
    -0x468A294911C61BCA, -0x4C1D02AC71EDD4BB,  # 1e70
    -0x182CB39B5637A2BC, 0x60DBBCA87196B617,  # 1e71
    -0x6F1BF04115E2C5B6, -0x4376AA16B901CE32,  # 1e72
    -0x4AE2EC515B5B7723, 0x6BABAB6398BDBE42,  # 1e73
    -0x1D9BA765B23254EC, -0x396969C38112D22E,  # 1e74
    -0x7281489F8F5F7514, -0x03E1E21A30ABC35D,  # 1e75
    -0x4F219AC773375258, 0x3B25A55F43294BCC,  # 1e76
    -0x22EA0179500526EE, 0x49EF0EB713F39EBF,  # 1e77
    -0x75D240EBD2033855, 0x6E3569326C784338,  # 1e78
    -0x5346D126C684066A, 0x49C2C37F07965405,  # 1e79
    -0x2818857078250805, -0x23CC8BA1368416F9,  # 1e80
    -0x790F53664B172503, 0x69A028BB3DED71A4,  # 1e81
    -0x5753283FDDDCEE44, -0x3BF7CD15F29731F3,  # 1e82
    -0x2D27F24FD55429D5, -0x0AF5C05B6F3CFE6F,  # 1e83
    -0x7C38F771E5549A25, 0x792667C6DA79E0FB,  # 1e84
    -0x5B47354E5EA9C0AE, 0x577001B891185939,  # 1e85
    -0x321902A1F65430DA, -0x12B3FDD94AA19079,  # 1e86
    -0x7F4FA1A539F49E88, 0x544F8158315B05B5,  # 1e87
    -0x5F238A0E8871C62A, 0x696361AE3DB1C722,  # 1e88
    -0x36EC6C922A8E37B4, 0x03BC3A19CD1E38EA,  # 1e89
    -0x04A787B6B531C5A1, 0x04AB48A04065C724,  # 1e90
    -0x62E8B4D2313F1B85, 0x62EB0D64283F9C77,  # 1e91
    -0x3BA2E206BD8EE266, 0x3BA5D0BD324F8395,  # 1e92
    -0x0A8B9A886CF29B00, -0x3570BB13811C9B86,  # 1e93
    -0x669740954417A0E0, 0x7E998B13CF4E1ECC,  # 1e94
    -0x403D10BA951D8918, -0x61C012273CDE5981,  # 1e95
    -0x104C54E93A64EB5E, -0x3A3016B10C15EFE1,  # 1e96
    -0x6A2FB511C47F131B, -0x445E0E2EA78DB5ED,  # 1e97
    -0x44BBA256359ED7E1, 0x2A8A6E45AE8EDC98,  # 1e98
    -0x15EA8AEBC3068DDA, -0x0AD2F628E5CD6C42,  # 1e99
    -0x6DB296D359E418A8, 0x593C2626705F9C57,  # 1e100
    -0x491F3C88305D1ED2, 0x6F8B2FB00C77836D,  # 1e101
    -0x1B670BAA3C746686, 0x0B6DFB9C0F956448,  # 1e102
    -0x7120674A65C8C014, 0x4724BD4189BD5EAD,  # 1e103
    -0x4D68811CFF3AF019, 0x58EDEC91EC2CB658,  # 1e104
    -0x20C2A1643F09AC1F, 0x2F2967B66737E3EE,  # 1e105
    -0x7479A4DEA7660B94, -0x42861F2DFF7D118B,  # 1e106
    -0x51980E16513F8E79, -0x1327A6F97F5C55EE,  # 1e107
    -0x25FE119BE58F7217, -0x17F190B7DF336B6A,  # 1e108
    -0x77BECB016F79A74E, 0x3109058D147FDCDE,  # 1e109
    -0x55AE7DC1CB581122, -0x42B4B90FA6602BEA,  # 1e110
    -0x2B1A1D323E2E156A, 0x6C9E18AC7007C91B,  # 1e111
    -0x7AF0523F66DCCD62, 0x03E2CF6BC604DDB1,  # 1e112
    -0x59AC66CF409400BB, -0x7B247CB94879EAE3,  # 1e113
    -0x3017808310B900EA, -0x19ED9BE79A98659C,  # 1e114
    -0x7E0EB051EA73A092, 0x4FCB7E8F3F60C07F,  # 1e115
    -0x5D925C66651088B7, -0x1C41A1CCF0C70F62,  # 1e116
    -0x34F6F37FFE54AAE4, 0x5CADF5BFD3072CC6,  # 1e117
    -0x0234B05FFDE9D59D, 0x73D9732FC7C8F7F7,  # 1e118
    -0x6160EE3BFEB22582, 0x2867E7FDDCDD9AFB,  # 1e119
    -0x39B929CAFE5EAEE3, -0x4D7E1E02ABEAFE47,  # 1e120
    -0x0827743DBDF65A9B, 0x1F225A7CA91A4227,  # 1e121
    -0x6518A8A696B9F8A1, 0x3375788DE9B06959,  # 1e122
    -0x3E5ED2D03C6876C9, 0x0052D6B1641C83AF,  # 1e123
    -0x0DF687844B82947C, -0x3F9873A242DC5B65,  # 1e124
    -0x68BA14B2AF319CCE, -0x07BF484569C9B91F,  # 1e125
    -0x42E899DF5AFE0401, -0x49AF1A56C43C2767,  # 1e126
    -0x13A2C05731BD8501, -0x5C1AE0EC754B3141,  # 1e127
    -0x6C45B8367F167321, -0x3990CC93C94EFEC8,  # 1e128
    -0x475726441EDC0FE9, -0x47F4FFB8BBA2BE7B,  # 1e129
    -0x192CEFD5269313E3, -0x59F23FA6EA8B6E1A,  # 1e130
    -0x6FBC15E5381BEC6E, -0x783767C8529724D0,  # 1e131
    -0x4BAB1B5E8622E789, 0x29BABE4598C311FC,  # 1e132
    -0x1E95E23627ABA16C, -0x0BD69229010C2985,  # 1e133
    -0x731DAD61D8CB44E3, 0x1899E4A65F58660D,  # 1e134
    -0x4FE518BA4EFE161C, 0x5EC05DCFF72E7F90,  # 1e135
    -0x23DE5EE8E2BD9BA3, 0x76707543F4FA1F74,  # 1e136
    -0x766AFB518DB68146, 0x6A06494A791C53A9,  # 1e137
    -0x5405BA25F1242197, 0x0487DB9D17636893,  # 1e138
    -0x290728AF6D6D29FD, 0x45A9D2845D3C42B7,  # 1e139
    -0x79A4796DA4643A3E, 0x0B8A2392BA45A9B3,  # 1e140
    -0x580D97C90D7D48CE, -0x719353889728EBE1,  # 1e141
    -0x2E10FDBB50DC9B01, 0x3207D795430CD927,  # 1e142
    -0x7CCA9E951289E0E1, 0x7F44E6BD49E807B9,  # 1e143
    -0x5BFD463A572C5919, 0x5F16206C9C6209A7,  # 1e144
    -0x32FC97C8ECF76F5F, 0x36DBA887C37A8C10,  # 1e145
    -0x7FDDDEDD941AA59C, -0x3DB6B6AB25D36876,  # 1e146
    -0x5FD55694F9214F03, -0x0D246455EF484293,  # 1e147
    -0x37CAAC3A3769A2C3, 0x6F92829494E5ACC8,  # 1e148
    -0x05BD5748C5440B74, -0x3488DCC645E0E806,  # 1e149
    -0x6396568D7B4A8729, -0x00D589FBEBAC9104,  # 1e150
    -0x3C7BEC30DA1D28F3, -0x010AEC7AE697B545,  # 1e151
    -0x0B9AE73D10A4732F, 0x7EB258665FC25D6A,  # 1e152
    -0x6740D0862A66C7FE, -0x10D088C00426859E,  # 1e153
    -0x411104A7B50079FD, -0x5504AAF005302705,  # 1e154
    -0x115545D1A240987C, -0x6A45D5AC067C30C7,  # 1e155
    -0x6AD54BA305685F4E, -0x226BA58B840D9E7C,  # 1e156
    -0x458A9E8BC6C27721, -0x6B068EEE6511061B,  # 1e157
    -0x16ED462EB87314E9, 0x7A37CD5601AAB85E,  # 1e158
    -0x6E544BDD3347ED12, -0x539D1FAA3EF54CC5,  # 1e159
    -0x49E95ED48019E856, 0x577B986B314D600A,  # 1e160
    -0x1C63B689A020626C, -0x12A5817A025F47F4,  # 1e161
    -0x71BE521604143D83, 0x14588F13BE847308,  # 1e162
    -0x4E2DE69B85194CE4, 0x596EB2D8AE258FC9,  # 1e163
    -0x21B96042665FA01D, 0x6FCA5F8ED9AEF3BC,  # 1e164
    -0x7513DC297FFBC412, 0x25DE7BB9480D5855,  # 1e165
    -0x5258D333DFFAB517, -0x50A9E55865EF5195,  # 1e166
    -0x26EF0800D7F9625C, 0x1B2BA1518094DA05,  # 1e167
    -0x7855650086FBDD7A, -0x6F04BB2D0FA2F7BD,  # 1e168
    -0x566ABE40A8BAD4D8, 0x353A1607AC744A54,  # 1e169
    -0x2C056DD0D2E98A0E, 0x42889B8997915CE9,  # 1e170
    -0x7B8364A283D1F649, 0x69956135FEBADA12,  # 1e171
    -0x5A643DCB24C673DB, 0x43FAB9837E699096,  # 1e172
    -0x30FD4D3DEDF810D2, -0x6B06981BA1FC0B44,  # 1e173
    -0x7E9E5046B4BB0A83, 0x1D1BE0EEBAC278F6,  # 1e174
    -0x5E45E45861E9CD24, 0x6462D92A69731733,  # 1e175
    -0x35D75D6E7A64406D, 0x7D7B8F7503CFDCFF,  # 1e176
    -0x034D34CA18FD5088, 0x5CDA735244C3D43F,  # 1e177
    -0x621040FE4F9E5255, 0x3A0888136AFA64A8,  # 1e178
    -0x3A94513DE385E6EA, 0x088AAA1845B8FDD1,  # 1e179
    -0x0939658D5C6760A5, -0x7552AB61A8D8C2BA,  # 1e180
    -0x65C3DF7859C09C67, 0x36AC54E2F678864C,  # 1e181
    -0x3F34D7567030C381, -0x7BA895E44BE95822,  # 1e182
    -0x0F020D2C0C3CF461, 0x656D44A2A11C51D6,  # 1e183
    -0x6961483B87A618BD, -0x609BB51A5B4E4CDA,  # 1e184
    -0x43B99A4A698F9EEC, -0x78C2A260F221E011,  # 1e185
    -0x14A800DD03F386A7, -0x56F34AF92EAA5815,  # 1e186
    -0x6CE9008A22783428, 0x09A7F12442D588F3,  # 1e187
    -0x482340ACAB164132, 0x0C11ED6D538AEB30,  # 1e188
    -0x1A2C10D7D5DBD17F, -0x70E9973757925A05,  # 1e189
    -0x705B8A86E5A962F0, -0x0691FE8296BB7843,  # 1e190
    -0x4C726D289F13BBAB, 0x37C981DCC395A9AD,  # 1e191
    -0x1F8F0872C6D8AA96, -0x7A441DAC0B84EBE8,  # 1e192
    -0x73B96547BC476A9E, -0x6C6A928B87331371,  # 1e193
    -0x50A7BE99AB594545, 0x387AC8D1970027B3,  # 1e194
    -0x24D1AE40162F9696, 0x06997B05FCC0319F,  # 1e195
    -0x77030CE80DDDBE1E, 0x441FECE3BDF81F04,  # 1e196
    -0x54C3D02211552DA6, -0x2AD817E35289D93C,  # 1e197
    -0x29F4C42A95AA790F, -0x758E1DDC272C4F8B,  # 1e198
    -0x7A38FA9A9D8A8BAA, -0x0978D2A9987BB1B6,  # 1e199
    -0x58C7394144ED2E94, -0x4BD70753FE9A9E24,  # 1e200
    -0x2EF9079196287A39, -0x1ECCC928FE4145AD,  # 1e201
    -0x7D5BA4BAFDD94C64, -0x133FFDB99EE8CB8C,  # 1e202
    -0x5CB28DE9BD4F9F7C, 0x27F002D7F95D0191,  # 1e203
    -0x33DF31642CA3875B, 0x31EC038DF7B441F5,  # 1e204
    -0x00D6FDBD37CC6932, 0x7E67047175A15272,  # 1e205
    -0x60865E9642DFC1BF, 0x0F0062C6E984D387,  # 1e206
    -0x38A7F63BD397B22F, 0x52C07B78A3E60869,  # 1e207
    -0x06D1F3CAC87D9EBB, -0x588F65A93320757D,  # 1e208
    -0x6443385EBD4E8335, -0x77599F89BFF4496E,  # 1e209
    -0x3D5406766CA22402, 0x6ACFF893D00EA436,  # 1e210
    -0x0CA9081407CAAD02, 0x0583F6B8C4124D44,  # 1e211
    -0x67E9A50C84DEAC22, -0x3C8D85CC85748FB5,  # 1e212
    -0x41E40E4FA616572A, 0x744F18C0592E4C5D,  # 1e213
    -0x125D11E38F9BECF4, 0x1162DEF06F79DF74,  # 1e214
    -0x6B7A2B2E39C17419, -0x752234A9BA53D457,  # 1e215
    -0x4658B5F9C831D11F, 0x6D953E2BD7173693,  # 1e216
    -0x17EEE3783A3E4567, -0x370572493322FBC8,  # 1e217
    -0x6EF54E2B2466EB60, 0x1D9C9892400A22A3,  # 1e218
    -0x4AB2A1B5ED80A638, 0x2503BEB6D00CAB4C,  # 1e219
    -0x1D5F4A2368E0CFC6, 0x2E44AE64840FD61E,  # 1e220
    -0x725B8E56218C81DC, 0x5CEAECFED289E5D3,  # 1e221
    -0x4EF271EBA9EFA253, 0x7425A83E872C5F48,  # 1e222
    -0x22AF0E66946B8AE8, -0x2ED0EDB1D70888E6,  # 1e223
    -0x75AD69001CC336D1, -0x7D42948F26655590,  # 1e224
    -0x5318C34023F40485, 0x636CC64D1001550C,  # 1e225
    -0x27DEF4102CF105A6, 0x3C47F7E05401AA4F,  # 1e226
    -0x78EB588A1C16A388, 0x65ACFAEC34810A72,  # 1e227
    -0x57262EACA31C4C6A, 0x7F1839A741A14D0E,  # 1e228
    -0x2CEFBA57CBE35F84, 0x1EDE48111209A051,  # 1e229
    -0x7C15D476DF6E1BB3, -0x6CB512F554B9FBCD,  # 1e230
    -0x5B1B49949749A2A0, -0x07E257B2A9E87AC0,  # 1e231
    -0x31E21BF9BD1C0B47, 0x36251260AB9D668F,  # 1e232
    -0x7F2D517C1631870D, -0x3E28D48394BD9FE6,  # 1e233
    -0x5EF8A5DB1BBDE8D0, -0x4DB309A479ED07E0,  # 1e234
    -0x36B6CF51E2AD6304, -0x211FCC0D986849D8,  # 1e235
    -0x046483265B58BBC4, 0x169840EF017DA3B2,  # 1e236
    -0x62BED1F7F917755B, -0x71E0D76A9F1179B1,  # 1e237
    -0x3B6E8675F75D52B2, -0x0E590D4546D5D81D,  # 1e238
    -0x0A4A28137534A75E, -0x51EF5096988B4E24,  # 1e239
    -0x666E590C2940E89B, -0x5335925E1F5710D6,  # 1e240
    -0x4009EF4F339122C1, 0x17FD090A58D32AF4,  # 1e241
    -0x100C6B2300756B72, -0x2203B4B310F80A4F,  # 1e242
    -0x6A07C2F5E0496327, 0x4ABDAF101564F98F,  # 1e243
    -0x4489B3B3585BBBF1, -0x6292E52BE541C80E,  # 1e244
    -0x15AC20A02E72AAED, -0x7B379E76DE923A12,  # 1e245
    -0x6D8B94641D07AAD4, 0x32FD3CF5B4E49BB5,  # 1e246
    -0x48EE797D24499589, 0x3FBC8C33221DC2A2,  # 1e247
    -0x1B2A17DC6D5BFAEB, 0x0FABAF3FEAA5334B,  # 1e248
    -0x70FA4EE9C4597CD3, 0x29CB4D87F2A7400F,  # 1e249
    -0x4D38E2A4356FDC08, 0x743E20E9EF511013,  # 1e250
    -0x20871B4D42CBD30A, -0x6EB256DB94DAABE9,  # 1e251
    -0x7454711049BF63E6, 0x1AD089B6C2F7548F,  # 1e252
    -0x51698D545C2F3CE0, -0x5E7B53DB8C4AD64E,  # 1e253
    -0x25C3F0A9733B0C18, -0x361A28D26F5D8BE1,  # 1e254
    -0x779A7669E804E78F, 0x7E2FA67C7A658893,  # 1e255
    -0x5581140462062173, -0x22446FE467011548,  # 1e256
    -0x2AE159057A87A9CF, 0x552A74227F3EA566,  # 1e257
    -0x7ACCD7A36C94CA22, -0x2AC5776A7078D8A0,  # 1e258
    -0x59800D8C47B9FCAA, -0x7576D5450C970EC8,  # 1e259
    -0x2FE010EF59A87BD4, 0x2D2B7569B0432D86,  # 1e260
    -0x7DEC0A9598094D65, -0x63C4D69DF1D6038C,  # 1e261
    -0x5D670D3AFE0BA0BE, -0x7CB60C456E4B8470,  # 1e262
    -0x34C0D089BD8E88ED, 0x241C70A936219A74,  # 1e263
    -0x01F104AC2CF22B29, -0x12DC732C7C55FEEF,  # 1e264
    -0x6136A2EB9C175AFA, -0x0BC9C7FBCDB5BF55,  # 1e265
    -0x39844BA6831D31B8, -0x4EBC39FAC1232F2A,  # 1e266
    -0x07E55E9023E47E26, -0x226B4879716BFAF5,  # 1e267
    -0x64EF5B1A166ECED8, -0x35830D4BE6E37CD9,  # 1e268
    -0x3E2B31E09C0A828E, -0x02E3D09EE09C5C0F,  # 1e269
    -0x0DB5FE58C30D2331, -0x439CC4C698C37313,  # 1e270
    -0x6891BEF779E835FF, -0x2A41FAFC1F7A27EC,  # 1e271
    -0x42B62EB55862437E, 0x4B2D8644D8A74E19,  # 1e272
    -0x1363BA62AE7AD45E, -0x22071829F12EDE61,  # 1e273
    -0x6C1E547DAD0CC4BB, -0x35446F1A36BD4AFC,  # 1e274
    -0x4725E99D184FF5E9, 0x3D6A751F3B936244,  # 1e275
    -0x18EF64045E63F363, 0x0CC512670A783AD5,  # 1e276
    -0x6F959E82BAFE781E, 0x27FB2B80668B24C6,  # 1e277
    -0x4B7B062369BE1626, -0x4E06099F7FD21209,  # 1e278
    -0x1E59C7AC442D9BAF, 0x5E7873F8A0396974,  # 1e279
    -0x72F81CCBAA9C814E, -0x24F4B7849BDC1E17,  # 1e280
    -0x4FB623FE9543A1A1, -0x6E31E565C2D3259D,  # 1e281
    -0x23A3ACFE3A948A09, 0x7641A140CC7810FC,  # 1e282
    -0x76464C1EE49CD646, -0x5616FB378034F562,  # 1e283
    -0x53D7DF269DC40BD7, 0x546345FA9FBDCD45,  # 1e284
    -0x28CDD6F045350ECD, -0x5683E886B852BF6A,  # 1e285
    -0x7980A6562B412940, 0x49ED8EABCCCC485E,  # 1e286
    -0x57E0CFEBB6117390, 0x5C68F256BFFF5A75,  # 1e287
    -0x2DD903E6A395D074, 0x73832EEC6FFF3112,  # 1e288
    -0x7CA7A270263DA249, -0x37CE02AC3A008154,  # 1e289
    -0x5BD18B0C2FCD0ADB, -0x45C183574880A1AA,  # 1e290
    -0x32C5EDCF3BC04D91, 0x28CE1BD2E55F35EC,  # 1e291
    -0x7FBBB4A18558307B, 0x7980D163CF5B81B4,  # 1e292
    -0x5FAAA1C9E6AE3C9A, -0x281EFA433CCD9DE0,  # 1e293
    -0x37954A3C6059CBC0, -0x7226B8D40C010558,  # 1e294
    -0x057A9CCB78703EB0, -0x4EB067090F0146AE,  # 1e295
    -0x636CA1FF2B46272E, 0x6ED1BF9A569F33D4,  # 1e296
    -0x3C47CA7EF617B0F9, 0x0A862F80EC4700C9,  # 1e297
    -0x0B59BD1EB39D9D38, -0x32D8449ED8A73F05,  # 1e298
    -0x6718163330428243, -0x7FC72AE347688763,  # 1e299
    -0x40DE1BBFFC5322D4, -0x1FB8F59C1942A93C,  # 1e300
    -0x1115A2AFFB67EB88, 0x1858CCFCE06CAC75,  # 1e301
    -0x6AAD85ADFD20F335, 0x0F37801E0C43EBC9,  # 1e302
    -0x4558E7197C693003, -0x2CFA9FDA70AB1945,  # 1e303
    -0x16AF20DFDB837C03, 0x47C6B82EF32A206A,  # 1e304
    -0x6E2D748BE9322D82, 0x4CDC331D57FA5442,  # 1e305
    -0x49B8D1AEE37EB8E3, -0x1FECC01B520716AD,  # 1e306
    -0x1C27061A9C5E671B, 0x58180FDDD97723A7,  # 1e307
    -0x719863D0A1BB0071, 0x570F09EAA7EA7649,  # 1e308
    -0x4DFE7CC4CA29C08D, 0x2CD2CC6551E513DB,  # 1e309
    -0x217E1BF5FCB430B1, -0x07F8808159A1A72E,  # 1e310
    -0x74EED179BDF09E6F, -0x04FB5050D805087D,  # 1e311
    -0x522A85D82D6CC60A, 0x79C5DB9AF1F9B564,  # 1e312
    -0x26B5274E38C7F78C, 0x18375281AE7822BD,  # 1e313
    -0x78313890E37CFAB8, -0x70DD6C6EF2F4EA4A,  # 1e314
    -0x563D86B51C5C3966, -0x4D14C78AAFB224DD,  # 1e315
    -0x2BCCE862637347BF, 0x5FA60692A46151EC,  # 1e316
    -0x7B60113D7E280CD8, -0x24383BE459432CCC,  # 1e317
    -0x5A38158CDDB2100D, 0x12B9B522906C0801,  # 1e318
    -0x30C61AF0151E9411, -0x2897DD94CB78F5FF,  # 1e319
    -0x7E7BD0D60D331C8B, -0x195EEA7CFF2B99BF,  # 1e320
    -0x5E1AC50B907FE3AD, 0x60495AE3C1097FD1,  # 1e321
    -0x35A1764E749FDC98, 0x385BB19CB14BDFC5,  # 1e322
    -0x0309D3E211C7D3BE, 0x46729E03DD9ED7B6,  # 1e323
    -0x61E6246D4B1CE457, 0x6C07A2C26A8346D2,  # 1e324
    -0x3A5FAD889DE41D6D, -0x38F6748CFADBE77A,  # 1e325
    -0x08F798EAC55D24C8, -0x473411B03992E158,  # 1e326
    -0x659ABF92BB5A36FD, 0x737F74F1DC043329,  # 1e327
    -0x3F016F776A30C4BC, 0x505F522E53053FF3,  # 1e328
    -0x0EC1CB5544BCF5EB, 0x647726B9E7C68FF0,  # 1e329
    -0x69391F154AF619B3, 0x5ECA783430DC19F6,  # 1e330
    -0x438766DA9DB3A020, -0x4982E9BEC2ECDF8D,  # 1e331
    -0x1469409145208828, -0x1BE3A42E73A81770,  # 1e332
    -0x6CC1C85ACB345519, -0x716E469D08490EA6,  # 1e333
    -0x47F23A717E016A5F, 0x723627BBB5A4ADB1,  # 1e334
    -0x19EEC90DDD81C4F7, -0x313C4E555CF226E3,  # 1e335
    -0x70353DA8AA711B1A, 0x213A4F0AA5E8A7B2,  # 1e336
    -0x4C428D12D50D61E1, -0x56771D32B09D2E62,  # 1e337
    -0x1F5330578A50BA59, -0x6C14E47F5CC479FA,  # 1e338
    -0x7393FE36B6727478, -0x438D0ECF99FACC3C,  # 1e339
    -0x5078FDC4640F1196, -0x1470528380797F4B,  # 1e340
    -0x24973D357D12D5FB, -0x598C67246097DF1E,  # 1e341
)


# 2**(j/64) for j = 0 .. 63 as (high, low) binary64 bit patterns: high is
# the nearest binary64 and low the nearest to the rest. The fast exp path
# reads entry k mod 64; tests/python/test_owned_libm_accuracy.py checks
# every entry against that definition.
define_global_i64_array(
    "pcc_numeric_exp_table",
    0x3FF0000000000000, 0x0000000000000000,  # j = 0
    0x3FF02C9A3E778061, -0x438E6F7CACA4F7A3,  # j = 1
    0x3FF059B0D3158574, 0x3C8D73E2A475B465,  # j = 2
    0x3FF0874518759BC8, 0x3C6186BE4BB284FF,  # j = 3
    0x3FF0B5586CF9890F, 0x3C98A62E4ADC610B,  # j = 4
    0x3FF0E3EC32D3D1A2, 0x3C403A1727C57B53,  # j = 5
    0x3FF11301D0125B51, -0x43693AEFC6BB64C6,  # j = 6
    0x3FF1429AAEA92DE0, -0x436CD040650EC962,  # j = 7
    0x3FF172B83C7D517B, -0x437E6FBE4628758A,  # j = 8
    0x3FF1A35BEB6FCB75, 0x3C8E5B4C7B4968E4,  # j = 9
    0x3FF1D4873168B9AA, 0x3C9E016E00A2643C,  # j = 10
    0x3FF2063B88628CD6, 0x3C8DC775814A8495,  # j = 11
    0x3FF2387A6E756238, 0x3C99B07EB6C70573,  # j = 12
    0x3FF26B4565E27CDD, 0x3C82BD339940E9D9,  # j = 13
    0x3FF29E9DF51FDEE1, 0x3C8612E8AFAD1255,  # j = 14
    0x3FF2D285A6E4030B, 0x3C90024754DB41D5,  # j = 15
    0x3FF306FE0A31B715, 0x3C86F46AD23182E4,  # j = 16
    0x3FF33C08B26416FF, 0x3C932721843659A6,  # j = 17
    0x3FF371A7373AA9CB, -0x4369C51540BD151E,  # j = 18
    0x3FF3A7DB34E59FF7, -0x438A1BC9299E0A1D,  # j = 19
    0x3FF3DEA64C123422, 0x3C8ADA0911F09EBC,  # j = 20
    0x3FF4160A21F72E2A, -0x43A10C96E3CF6D88,  # j = 21
    0x3FF44E086061892D, 0x3C489B7A04EF80D0,  # j = 22
    0x3FF486A2B5C13CD0, 0x3C73C1A3B69062F0,  # j = 23
    0x3FF4BFDAD5362A27, 0x3C7D4397AFEC42E2,  # j = 24
    0x3FF4F9B2769D2CA7, -0x436B4CF62DA6A81D,  # j = 25
    0x3FF5342B569D4F82, -0x437F8541E24EC353,  # j = 26
    0x3FF56F4736B527DA, 0x3C99BB2C011D93AD,  # j = 27
    0x3FF5AB07DD485429, 0x3C96324C054647AD,  # j = 28
    0x3FF5E76F15AD2148, 0x3C9BA6F93080E65E,  # j = 29
    0x3FF6247EB03A5585, -0x436C7C3E81BF4B69,  # j = 30
    0x3FF6623882552225, -0x436449F678A6E3CC,  # j = 31
    0x3FF6A09E667F3BCD, -0x436422CBEC4D9BAA,  # j = 32
    0x3FF6DFB23C651A2F, -0x439441C597C37755,  # j = 33
    0x3FF71F75E8EC5F74, -0x437E91B879778567,  # j = 34
    0x3FF75FEB564267C9, -0x436FDBA6A8CE922D,  # j = 35
    0x3FF7A11473EB0187, -0x437BEA8811FB66D1,  # j = 36
    0x3FF7E2F336CF4E62, 0x3C705D02BA15797E,  # j = 37
    0x3FF82589994CCE13, -0x4362B3E22BEACD28,  # j = 38
    0x3FF868D99B4492ED, -0x43603907642B0946,  # j = 39
    0x3FF8ACE5422AA0DB, 0x3C96E9F156864B27,  # j = 40
    0x3FF8F1AE99157736, 0x3C85CC13A2E3976C,  # j = 41
    0x3FF93737B0CDC5E5, -0x4398A0387E4A8144,  # j = 42
    0x3FF97D829FDE4E50, -0x4362E7A483E47A2F,  # j = 43
    0x3FF9C49182A3F090, 0x3C7C7C46B071F2BE,  # j = 44
    0x3FFA0C667B5DE565, -0x436CA6B6A2E32ACD,  # j = 45
    0x3FFA5503B23E255D, -0x4362D0912472BE1F,  # j = 46
    0x3FFA9E6B5579FDBF, 0x3C90FAC90EF7FD31,  # j = 47
    0x3FFAE89F995AD3AD, 0x3C97A1CD345DCC81,  # j = 48
    0x3FFB33A2B84F15FB, -0x439D7FA1CF7B28F8,  # j = 49
    0x3FFB7F76F2FB5E47, -0x438AA7B081AB53C5,  # j = 50
    0x3FFBCC1E904BC1D2, 0x3C823DD07A2D9E84,  # j = 51
    0x3FFC199BDD85529C, 0x3C811065895048DD,  # j = 52
    0x3FFC67F12E57D14B, 0x3C92884DFF483CAD,  # j = 53
    0x3FFCB720DCEF9069, 0x3C7503CBD1E949DB,  # j = 54
    0x3FFD072D4A07897C, -0x436343C8BC868564,  # j = 55
    0x3FFD5818DCFBA487, 0x3C82ED02D75B3707,  # j = 56
    0x3FFDA9E603DB3285, 0x3C9C2300696DB532,  # j = 57
    0x3FFDFC97337B9B5F, -0x436E5A32B0E7B4A4,  # j = 58
    0x3FFE502EE78B3FF6, 0x3C839E8980A9CC8F,  # j = 59
    0x3FFEA4AFA2A490DA, -0x436163DCE863D76D,  # j = 60
    0x3FFEFA1BEE615A27, 0x3C9DC7F486A4B6B0,  # j = 61
    0x3FFF50765B6E4540, 0x3C99D3E12DD8A18B,  # j = 62
    0x3FFFA7C1819E90D8, 0x3C874853F3A5931E,  # j = 63
)


# The fast log path writes x = 2**k * z with z in [0.6875, 1.375) and takes
# interval i from the top seven bits of bits(x) - bits(0.6875). Per
# interval: invc, 1/c for its center c rounded to binary64, or exactly one
# on the two intervals that touch 1.0, then -log(invc) as (high, low).
# tests/python/test_owned_libm_accuracy.py checks every entry.
define_global_i64_array(
    "pcc_numeric_log_table",
    0x3FF734F0C541FE8D, -0x40283380824B95F2, -0x4381C38023CDC3D3,  # i = 0
    0x3FF713786D9C7C09, -0x40289011346B8E8A, 0x3C7398D9EB4EA363,  # i = 1
    0x3FF6F26016F26017, -0x4028EC1CC5B95E84, 0x3C6F6CF40B5C71A6,  # i = 2
    0x3FF6D1A62681C861, -0x402947A4B3005C03, 0x3C61AF2C8DAFCB08,  # i = 3
    0x3FF6B1490AA31A3D, -0x4029A2AA72B31FF5, 0x3C74E05A4748480A,  # i = 4
    0x3FF691473A88D0C0, -0x4029FD2F750F6E14, -0x4385BA2483026DD0,  # i = 5
    0x3FF6719F3601671A, -0x402A57352441205F, -0x43C9B0AF7ECF80DE,  # i = 6
    0x3FF6524F853B4AA3, -0x402AB0BCE4841E58, 0x3C50B3F6EF6AE452,  # i = 7
    0x3FF63356B88AC0DE, -0x402B09C8144567F0, 0x3C768CB3124B9245,  # i = 8
    0x3FF614B36831AE94, -0x402B62580C433BE0, 0x3C6D964A168CCACB,  # i = 9
    0x3FF5F66434292DFC, -0x402BBA6E1FAC60B7, -0x43B5892923D87D26,  # i = 10
    0x3FF5D867C3ECE2A5, -0x402C120B9C3E97C2, 0x3C6C852FE587DEF8,  # i = 11
    0x3FF5BABCC647FA91, -0x402C6931CA6440AD, 0x3C45C5663663D163,  # i = 12
    0x3FF59D61F123CCAA, -0x402CBFE1ED513460, -0x43906AADC523A361,  # i = 13
    0x3FF5805601580560, -0x402D161D431EDD7A, 0x3C6F3ED72E23E134,  # i = 14
    0x3FF56397BA7C52E2, -0x402D6BE504E79484, -0x43B95B9871455D00,  # i = 15
    0x3FF54725E6BB82FE, -0x402DC13A66E145B7, -0x43D89145CA440F21,  # i = 16
    0x3FF52AFF56A8054B, -0x402E161E9877660B, -0x43A9B4F22D9786C7,  # i = 17
    0x3FF50F22E111C4C5, -0x402E6A92C4643D07, -0x43AF18A5CABD7A91,  # i = 18
    0x3FF4F38F62DD4C9B, -0x402EBE9810C9887C, -0x438107DB2550AC17,  # i = 19
    0x3FF4D843BEDC2C4C, -0x402F122F9F487F7E, -0x439D2B49EF282B0B,  # i = 20
    0x3FF4BD3EDDA68FE1, -0x402F655A8D19392C, -0x438061E8CBCBD957,  # i = 21
    0x3FF4A27FAD76014A, -0x402FB819F3217C49, -0x438F779634061CBC,  # i = 22
    0x3FF4880522014880, -0x403014DDCC15F835, -0x43D721FF6C74B3D0,  # i = 23
    0x3FF46DCE34596066, -0x4030B8B4ECB20DD8, 0x3C39F1DF7B5DAAB7,  # i = 24
    0x3FF453D9E2C776CA, -0x40315BBB60FB550B, 0x3C6F33919AB94074,  # i = 25
    0x3FF43A2730ABEE4D, -0x4031FDF339DCA54B, 0x3C6F0ADB91423F18,  # i = 26
    0x3FF420B5265E5951, -0x40329F5E806FCAEC, 0x3C650DF841A71B7A,  # i = 27
    0x3FF40782D10E6566, -0x40333FFF3624C3AE, -0x43A985D57AFF8D62,  # i = 28
    0x3FF3EE8F42A5AF07, -0x4033DFD754E8064B, -0x4393EE55C7AC5A10,  # i = 29
    0x3FF3D5D991AA75C6, -0x40347EE8CF47DC2C, 0x3C5D7C46328983C6,  # i = 30
    0x3FF3BD60D9232955, -0x40351D359098D428, 0x3C6A4A356155F779,  # i = 31
    0x3FF3A524387AC822, -0x4035BABF7D1954FD, 0x3C5E0DF823A3CB3D,  # i = 32
    0x3FF38D22D366088E, -0x40365788721455C6, -0x43AD70404F1C0F04,  # i = 33
    0x3FF3755BD1C945EE, -0x4036F39246034325, 0x3C5357718D7CA4CF,  # i = 34
    0x3FF35DCE5F9F2AF8, -0x40378EDEC8AF166C, 0x3C6A97A0CA115D60,  # i = 35
    0x3FF34679ACE01346, -0x4038296FC350A533, 0x3C60B17C301D6E14,  # i = 36
    0x3FF32F5CED6A1DFA, -0x4038C346F8B02EB3, 0x3C6721A000B4CF01,  # i = 37
    0x3FF3187758E9EBB6, -0x40395C6625442C7D, -0x43989CCD42B4CBE1,  # i = 38
    0x3FF301C82AC40260, -0x4039F4CEFF4F6B8C, -0x439AD9311F0280B6,  # i = 39
    0x3FF2EB4EA1FED14B, -0x403A8C8336FE7323, 0x3C600B28EF013C72,  # i = 40
    0x3FF2D50A012D50A0, -0x403B238476843E39, -0x43B49F51E00F17D2,  # i = 41
    0x3FF2BEF98E5A3711, -0x403BB9D462364C24, 0x3C485388D830C709,  # i = 42
    0x3FF2A91C92F3C105, -0x403C4F7498A80D59, -0x439A1E52641F5B33,  # i = 43
    0x3FF293725BB804A5, -0x403CE466B2C5B07A, 0x3C61238B5EFE0665,  # i = 44
    0x3FF27DFA38A1CE4D, -0x403D78AC43EE545E, 0x3C67394D9FA33313,  # i = 45
    0x3FF268B37CD60127, -0x403E0C46DA0DA2BC, -0x439F74D841B194EB,  # i = 46
    0x3FF2539D7E9177B2, -0x403E9F37FDB4D850, 0x3C4355BFD870AFEB,  # i = 47
    0x3FF23EB79717605B, -0x403F318132333D75, -0x43BE4A8015772568,  # i = 48
    0x3FF22A0122A0122A, -0x403FC323F5AE13F3, -0x439E61D2C07482F0,  # i = 49
    0x3FF21579804855E6, -0x4040A843826FFA25, 0x3C5D361574FB24E2,  # i = 50
    0x3FF2012012012012, -0x4041C8F811CFB785, -0x43B6C6626550C4CD,  # i = 51
    0x3FF1ECF43C7FB84C, -0x4042E86877DE6C9E, 0x3C5B12841044A96C,  # i = 52
    0x3FF1D8F5672E4ABD, -0x40440697896035E8, 0x3C506E4FB7AF9C69,  # i = 53
    0x3FF1C522FC1CE059, -0x4045238811A51572, -0x43A28270C64119A8,  # i = 54
    0x3FF1B17C67F2BAE3, -0x40463F3CD2B2DAB3, 0x3C5627A0E199F569,  # i = 55
    0x3FF19E0119E0119E, -0x404759B8856E23D7, 0x3C53D4190A482421,  # i = 56
    0x3FF18AB083902BDB, -0x404872FDD9C27D29, -0x43A3435A4B024782,  # i = 57
    0x3FF1778A191BD684, -0x40498B0F76C9A588, -0x43B359B1667F1FB8,  # i = 58
    0x3FF1648D50FC3201, -0x404AA1EFFAF1FC7E, -0x43A65F9D61C68C1C,  # i = 59
    0x3FF151B9A3FDD5C9, -0x404BB7A1FC242050, -0x43AC45CB65524393,  # i = 60
    0x3FF13F0E8D344724, -0x404CCC2807E7C0B6, 0x3C4ADAA06E211E9E,  # i = 61
    0x3FF12C8B89EDC0AC, -0x404DDF84A387AB5F, -0x43A4C0FBCE104EAC,  # i = 62
    0x3FF11A3019A74826, -0x404EF1BA4C3517D7, -0x43A64A128D19268C,  # i = 63
    0x3FF107FBBE011080, -0x40500596EE546CF7, 0x3C4CD9F1F95C2EF1,  # i = 64
    0x3FF0F5EDFAB325A2, -0x40522575239811A7, 0x3C431936790BB3B2,  # i = 65
    0x3FF0E40655826011, -0x4054431403970BDC, 0x3C4CD1862F854848,  # i = 66
    0x3FF0D24456359E3A, -0x40565E784A8C217F, -0x4404EC4D90D67596,  # i = 67
    0x3FF0C0A7868B4171, -0x405877A6A5CA8838, -0x43ED083B3A4C3743,  # i = 68
    0x3FF0AF2F722EECB5, -0x405A8EA3B3FC311F, -0x43BAEFE23B1406E1,  # i = 69
    0x3FF09DDBA6AF8360, -0x405CA374055ECF97, 0x3C050830A65543A8,  # i = 70
    0x3FF08CABB37565E2, -0x405EB61C1BFFA573, 0x3C3A9A4168FCEBEB,  # i = 71
    0x3FF07B9F29B8EAE2, -0x40618D40D7EC3196, 0x3C38A4BBA6A354FA,  # i = 72
    0x3FF06AB59C7912FB, -0x4065AA0AB73A3BD9, -0x43D09F2D03C95F27,  # i = 73
    0x3FF059EEA0727586, -0x4069C29E8796F442, 0x3C318ED4D357C9DC,  # i = 74
    0x3FF04949CC1664C5, -0x406DD704E015D1F6, -0x43DCD7B66E01C2A4,  # i = 75
    0x3FF038C6B78247FC, -0x4073CE8C7B38A0F3, -0x43D7F9DF73FB3DE1,  # i = 76
    0x3FF02864FC7729E9, -0x407BE6D60697CCF4, -0x43DC5517F64BC230,  # i = 77
    0x3FF0182436517A37, -0x4087EDEDEBA794FE, 0x3C1C7D68C0D910F2,  # i = 78
    0x3FF0000000000000, 0x0000000000000000, 0x0000000000000000,  # i = 79
    0x3FF0000000000000, 0x0000000000000000, 0x0000000000000000,  # i = 80
    0x3FEFA11CAA01FA12, 0x3F87DC475F810A69, 0x3C274944BC161072,  # i = 81
    0x3FEF6310ACA0DBB5, 0x3F93CEA44346A584, -0x43D79A52B7EA6300,  # i = 82
    0x3FEF25F644230AB5, 0x3F9B9FC027AF919A, -0x43C6F5196DD6237A,  # i = 83
    0x3FEEE9C7F8458E02, 0x3FA1B0D98923D97F, -0x43B8B28BBB229DBF,  # i = 84
    0x3FEEAE807ABA01EB, 0x3FA58A5BAFC8E4D3, -0x4403547A963A91C0,  # i = 85
    0x3FEE741AA59750E4, 0x3FA95C830EC8E3F2, 0x3C3EB41D00A417E9,  # i = 86
    0x3FEE3A9179DC1A73, 0x3FAD276B8ADB0B56, 0x3C4078F14C95FF53,  # i = 87
    0x3FEE01E01E01E01E, 0x3FB075983598E471, 0x3C5006D2999E22DC,  # i = 88
    0x3FEDCA01DCA01DCA, 0x3FB253F62F0A1417, 0x3C21F6D34E01D981,  # i = 89
    0x3FED92F2231E7F8A, 0x3FB42EDCBEA646EE, -0x43AAEEA7C9ACCB65,  # i = 90
    0x3FED5CAC807572B2, 0x3FB60658A93750C4, -0x43B0EF74E27BC92D,  # i = 91
    0x3FED272CA3FC5B1A, 0x3FB7DA766D7B12D0, 0x3C4A2240644D7DA2,  # i = 92
    0x3FECF26E5C44BFC6, 0x3FB9AB42462033AE, -0x43B5F661E3E7B172,  # i = 93
    0x3FECBE6D9601CBE7, 0x3FBB78C82BB0EDA0, -0x43AC10F19E064FC4,  # i = 94
    0x3FEC8B265AFB8A42, 0x3FBD4313D66CB35D, 0x3C5B90DD951D90FA,  # i = 95
    0x3FEC5894D10D4986, 0x3FBF0A30C01162A4, 0x3C48BE64B8B7759B,  # i = 96
    0x3FEC26B5392EA01C, 0x3FC0671512CA596F, -0x43AD0C647EB86499,  # i = 97
    0x3FEBF583EE868D8B, 0x3FC14785846742AC, 0x3C394409F1D3F83A,  # i = 98
    0x3FEBC4FD65883E7B, 0x3FC2266F190A5ACD, -0x4392547BF1809E89,  # i = 99
    0x3FEB951E2B18FF23, 0x3FC303D718E47FD5, -0x4394A518E09A7DB9,  # i = 100
    0x3FEB65E2E3BEEE05, 0x3FC3DFC2B0ECC62A, 0x3C6BA62B8C13F7F4,  # i = 101
    0x3FEB37484AD806CE, 0x3FC4BA36F39A55E5, -0x43908981BCC36756,  # i = 102
    0x3FEB094B31D922A4, 0x3FC59338D9982085, 0x3C68D16EAABA9419,  # i = 103
    0x3FEADBE87F94905E, 0x3FC66ACD4272AD51, -0x43B6DFE363C2AE9B,  # i = 104
    0x3FEAAF1D2F87EBFD, 0x3FC740F8F54037A3, 0x3C56D9BF9D57B326,  # i = 105
    0x3FEA82E65130E159, 0x3FC815C0A14357E9, 0x3C5141B7F8C5FA9E,  # i = 106
    0x3FEA574107688A4A, 0x3FC8E928DE886D41, 0x3C42589EB96A6240,  # i = 107
    0x3FEA2C2A87C51CA0, 0x3FC9BB362E7DFB85, -0x43AAEBC63E007C19,  # i = 108
    0x3FEA01A01A01A01A, 0x3FCA8BECFC882F19, -0x43A573C86E73C615,  # i = 109
    0x3FE9D79F176B682D, 0x3FCB5B519E8FB5A6, -0x4392A27FDC19E1A1,  # i = 110
    0x3FE9AE24EA5510DA, 0x3FCC2968558C18C2, 0x3C36108E3AE024AC,  # i = 111
    0x3FE9852F0D8EC0FF, 0x3FCCF6354E09C5DD, 0x3C6339A07D55B696,  # i = 112
    0x3FE95CBB0BE377AE, 0x3FCDC1BCA0ABEC7B, 0x3C5C698A33316DFB,  # i = 113
    0x3FE934C67F9B2CE6, 0x3FCE8C0252AA5A60, -0x43C23F8B8C806ECB,  # i = 114
    0x3FE90D4F120190D5, 0x3FCF550A564B7B37, -0x439EC5F6DFD018C3,  # i = 115
    0x3FE8E6527AF1373F, 0x3FD00E6C45AD501D, -0x439C46A970090153,  # i = 116
    0x3FE8BFCE8062FF3A, 0x3FD071B85FCD590D, 0x3C608B83FCBDEF40,  # i = 117
    0x3FE899C0F601899C, 0x3FD0D46B579AB74B, 0x3C721F640E1E5EC9,  # i = 118
    0x3FE87427BCC092B9, 0x3FD136870293A8B0, 0x3C686CC531DBA494,  # i = 119
    0x3FE84F00C2780614, 0x3FD1980D2DD4236F, -0x438FD3D1B0E4D147,  # i = 120
    0x3FE82A4A0182A4A0, 0x3FD1F8FF9E48A2F3, -0x4396C040CBE769F3,  # i = 121
    0x3FE8060180601806, 0x3FD2596010DF763A, -0x43B6112751F142C4,  # i = 122
    0x3FE7E225515A4F1D, 0x3FD2B9303AB89D25, -0x43A7A52809EB54AF,  # i = 123
    0x3FE7BEB3922E017C, 0x3FD31871C9544185, -0x43915CA6767EC991,  # i = 124
    0x3FE79BAA6BB6398B, 0x3FD3772662BFD85C, 0x3C602A7589FBA088,  # i = 125
    0x3FE77908119AC60D, 0x3FD3D54FA5C1F710, 0x3C553668E578D9CD,  # i = 126
    0x3FE756CAC201756D, 0x3FD432EF2A04E813, -0x4397CD9D1D4A6DFA,  # i = 127
)


# 1/k! for k = 2 .. 39 as triple-doubles (each component the binary64
# nearest to what the ones before it leave), for the accurate phase's
# exp(r) - 1, sin and cos. tests/python/test_owned_libm_accuracy.py checks
# every entry.
define_global_i64_array(
    "pcc_numeric_td_factorial_table",
    0x3FE0000000000000, 0x0000000000000000, 0x0000000000000000,  # k = 2
    0x3FC5555555555555, 0x3C65555555555555, 0x3905555555555555,  # k = 3
    0x3FA5555555555555, 0x3C45555555555555, 0x38E5555555555555,  # k = 4
    0x3F81111111111111, 0x3C01111111111111, 0x3881111111111111,  # k = 5
    0x3F56C16C16C16C17, -0x4410B60B60B60B61, -0x477D82D82D82D82E,  # k = 6
    0x3F2A01A01A01A01A, 0x3B6A01A01A01A01A, 0x37AA01A01A01A01A,  # k = 7
    0x3EFA01A01A01A01A, 0x3B3A01A01A01A01A, 0x377A01A01A01A01A,  # k = 8
    0x3EC71DE3A556C734, -0x4493EAB072239400, 0x38071DE3A556C734,  # k = 9
    0x3E927E4FB7789F5C, 0x3B3CBBC05B4FA99A, -0x484392D8777C170B,  # k = 10
    0x3E5AE64567F544E4, -0x4503F9D1F92E0DF7, 0x377C7880ADCBC46E,  # k = 11
    0x3E21EED8EFF8D898, -0x453D5136A61EB3FA, 0x3742FB0073DD2D9E,  # k = 12
    0x3DE6124613A86D09, 0x3A8F28E0CC748EBE, -0x48D84D3B3757BF44,  # k = 13
    0x3DA93974A8C07C9D, 0x3A305D6F8A2EFD1F, 0x36C3AA3346236A5D,  # k = 14
    0x3D6AE7F3E733B81F, 0x39E1D8656B0EE8CB, -0x49D91EBD5EC707DB,  # k = 15
    0x3D2AE7F3E733B81F, 0x39A1D8656B0EE8CB, -0x4A191EBD5EC707DB,  # k = 16
    0x3CE952C77030AD4A, 0x398AC981465DDC6C, -0x4A5A7748D1AC43A1,  # k = 17
    0x3CA6827863B97D97, 0x394EEC01221A8B0B, -0x4A1A9786799DEE75,  # k = 18
    0x3C62F49B46814157, 0x38F2650F61DBDCB4, -0x4A696AFD6E8340C5,  # k = 19
    0x3C1E542BA4020225, 0x387EA72B4AFE3C2F, -0x4AEBBFDF2029A374,  # k = 20
    0x3BD71B8EF6DCF572, -0x4782FBC51BF3B9B9, 0x34F486121E81D5FE,  # k = 21
    0x3B90CE396DB7F853, -0x47C5143242DFCCE4, -0x4B2C7577A874B28B,  # k = 22
    0x3B4761B41316381A, -0x482CBDC3826EBFB1, 0x346E6135BFC1194A,  # k = 23
    0x3AFF2CF01972F578, -0x4876525A033E54EC, 0x342440CE7FD610DC,  # k = 24
    0x3AB3F3CCDD165FA9, -0x48BA722520CBBB79, -0x4C117127FFE52982,  # k = 25
    0x3A688E85FC6A4E5A, -0x48F8E3C8142E9AC0, 0x33A494676265A364,  # k = 26
    0x3A1D1AB1C2DCCEA3, 0x36A054D0C78AEA14, -0x4CBE6940E93CC5AA,  # k = 27
    0x39D0A18A2635085D, 0x366B9E2E28E1AA54, 0x330A8549A9D99586,  # k = 28
    0x398259F98B4358AD, 0x362EAF8C39DD9BC5, -0x4D391D666F5D904A,  # k = 29
    0x3933932C5047D60E, 0x35D832B7B530A627, 0x3255D2C61F6D124C,  # k = 30
    0x38E434D2E783F5BC, 0x3580B87B91BE9AFF, 0x31FC89DB1796DB75,  # k = 31
    0x389434D2E783F5BC, 0x3530B87B91BE9AFF, 0x31AC89DB1796DB75,  # k = 32
    0x3843981254DD0D52, -0x4B1D4E0B37FEA5D1, -0x4E727D50DC124925,  # k = 33
    0x37F2710231C0FD7A, 0x3473F8A2B4AF9D6B, 0x311C32215A9F317E,  # k = 34
    0x37A0DC59C716D91F, 0x343419E3FAD3F031, 0x30BD9D7ED1981FFC,  # k = 35
    0x374DF983290C2CA9, 0x33D5835C6895393B, -0x4F9FA870BA4E5552,  # k = 36
    0x36F9EC8D1C94E85B, -0x4C998F162B87B13A, 0x30079FE5954939A2,  # k = 37
    0x36A5D4ACB9C0C3AB, -0x4CD913D370A4EC4E, 0x2FCE2860AAA59188,  # k = 38
    0x3651E99449A4BACE, -0x4D20104476AEB4C4, -0x508ACBCC08BC5D27,  # k = 39
)


# sin(i/256) and cos(i/256) for i = 0 .. 201 as double-doubles (high,
# low), for the fast phase of sin, cos and tan.
# tests/python/test_owned_libm_accuracy.py checks every entry.
define_global_i64_array(
    "pcc_numeric_trig_sincos_table",
    0x0000000000000000, 0x0000000000000000, 0x3FF0000000000000, 0x0000000000000000,  # i = 0
    0x3F6FFFFAAAAAEEEF, -0x441D4ED4F3164DC9, 0x3FEFFFF000015555, 0x3C827D27DF7DF7BB,  # i = 1
    0x3F7FFFEAAAAEEEEF, -0x43E1BA1D13984884, 0x3FEFFFC000155552, 0x3C8F4A01A0196DAE,  # i = 2
    0x3F87FFDC00103330, -0x43DEA105D41AFC25, 0x3FEFFF70006BFFE0, -0x437667B3A8193048,  # i = 3
    0x3F8FFFAAAAEEEED5, -0x43FD549C6560F88A, 0x3FEFFF000155549F, 0x3C828A28A03A5EF3,  # i = 4
    0x3F93FFACAB12D517, 0x3C3519B3218ACCCF, 0x3FEFFE700341529F, -0x4394C43DA1C1B34D,  # i = 5
    0x3F97FF7001033255, 0x3BFEFE2B51527336, 0x3FEFFDC006BFF7E6, 0x3C8AE6DAE86977BD,  # i = 6
    0x3F9BFF1B57858E83, 0x3C3DF20C232A4F03, 0x3FEFFCF00C8140E9, -0x4373C1C17A81D2D0,  # i = 7
    0x3F9FFEAAAEEEE86F, -0x43C32BF904DDB51E, 0x3FEFFC00155527D3, -0x437C4ABB6D2764A5,  # i = 8
    0x3FA1FF0D03D81EFC, 0x3C4B74E4AA1F4C7F, 0x3FEFFAF0222BA3BD, -0x439BD9FEC00F0149,  # i = 9
    0x3FA3FEB2B12D45D5, 0x3C34EC54203D1C11, 0x3FEFF9C03414A7BA, 0x3C6991F4BE6C59BF,  # i = 10
    0x3FA5FE445FD1660F, 0x3C4D7A6E37A23793, 0x3FEFF8704C4021C8, -0x43927F3A6D9B49CF,  # i = 11
    0x3FA7FDC01032FBA9, -0x43BA66420B916686, 0x3FEFF7006BFDF99F, -0x43874C4A9F9B72A1,  # i = 12
    0x3FA9FD23C2D680DF, -0x43C8F4E5D45A0A70, 0x3FEFF57094BE0F62, 0x3C8780A6D6B9AAC9,  # i = 13
    0x3FABFC6D78586DAC, 0x3C18E4FD03DBF236, 0x3FEFF3C0C8103A31, 0x3C74856DBDDC0E66,  # i = 14
    0x3FADFB9B316F372A, -0x43D4C524D3270189, 0x3FEFF1F107A44695, 0x3C52552D1D5613D6,  # i = 15
    0x3FAFFAAAEEED4EDB, -0x43BD2E92CD97B497, 0x3FEFF0015549F4D3, 0x3C8328387B99426F,  # i = 16
    0x3FB0FCCD58E190EC, -0x43A10AB1A48648C4, 0x3FEFEDF1B2F0F71D, -0x43ACA7FCFBDC6762,  # i = 17
    0x3FB1FC343D808BEF, -0x43A0C2CD190C41B1, 0x3FEFEBC222A8EF9F, 0x3C57934934F54C77,  # i = 18
    0x3FB2FB8925ECC920, -0x43CE5311496BB449, 0x3FEFE972A6A16E73, -0x43A64BED854C2AB8,  # i = 19
    0x3FB3FACB12D1755B, -0x43A6DE6EAD66B975, 0x3FEFE7034129EF6F, -0x439340BCC8369069,  # i = 20
    0x3FB4F9F904ECB8FF, 0x3C56FDD8BF8CDA76, 0x3FEFE473F4B1D7D6, 0x3C8A001DD2227ED4,  # i = 21
    0x3FB5F911FD10B737, -0x43AFE7B0FD416EFE, 0x3FEFE1C4C3C873EB, -0x43CA5636FA83B5FE,  # i = 22
    0x3FB6F814FC248D1F, -0x43BE185EB1D86496, 0x3FEFDEF5B11CF45D, -0x43817CC5F79CB7D0,  # i = 23
    0x3FB7F701032550E4, 0x3C3AFC2D1800501A, 0x3FEFDC06BF7E6B9B, 0x3C831902B535F8DB,  # i = 24
    0x3FB8F5D5132710C4, 0x3C2AE29046DE7C88, 0x3FEFD8F7F1DBCB07, -0x43738AD1305567A5,  # i = 25
    0x3FB9F4902D55D1F9, 0x3C52696D7EAC1DC1, 0x3FEFD5C94B43E000, -0x439D189734B06D07,  # i = 26
    0x3FBAF33152F68F8F, 0x3C53F7698BDD23F1, 0x3FEFD27ACEE550DB, 0x3C8C3F64BE936B41,  # i = 27
    0x3FBBF1B78568391D, 0x3C5E91841DEA4CC8, 0x3FEFCF0C800E99B1, 0x3C6EA3D786D186AC,  # i = 28
    0x3FBCF021C624B168, -0x43E0951208C04EC1, 0x3FEFCB7E622E090E, 0x3C8EFEE620DED043,  # i = 29
    0x3FBDEE6F16C1CCE6, -0x43BAF071D048E98D, 0x3FEFC7D078D1BC88, 0x3C8075D2447DB685,  # i = 30
    0x3FBEEC9E78F2502B, 0x3C33535175887F66, 0x3FEFC402C7A79D2C, 0x3C7F515D61E3B7D1,  # i = 31
    0x3FBFEAAEEE86EE36, -0x43B5034D43390FC5, 0x3FEFC015527D5BD3, 0x3C8B68F35094EFB8,  # i = 32
    0x3FC0744FBCB7A34F, -0x439CA0F7F4BB91B9, 0x3FEFBC081D406D54, 0x3C819CA5C619C114,  # i = 33
    0x3FC0F3378DDD71D1, 0x3C6D8468724F0F9E, 0x3FEFB7DB2BFE0695, 0x3C821DADF4F65AB1,  # i = 34
    0x3FC1720E6BCD1C11, -0x439C8F58973D7337, 0x3FEFB38E82E31880, -0x43832BA3D7221A31,  # i = 35
    0x3FC1F0D3D7AFCEAF, -0x4399106AF668965B, 0x3FEFAF22263C4BD3, -0x43AAD531ECC5D897,  # i = 36
    0x3FC26F8752C02859, 0x3C399D3F99560E16, 0x3FEFAA961A75FCD7, 0x3C8154AEDC530B90,  # i = 37
    0x3FC2EE285E4AB88F, -0x4391B2F0FA211FA8, 0x3FEFA5EA641C36F2, 0x3C404DA6ED17CC7C,  # i = 38
    0x3FC36CB67BAE7E52, -0x43BD4A736C7A01F3, 0x3FEFA11F07DAB019, 0x3C84C36F0CFAC1A2,  # i = 39
    0x3FC3EB312C5D66CB, 0x3C647D666B66CB91, 0x3FEF9C340A7CC428, 0x3C8C5B6B063B7462,  # i = 40
    0x3FC46997F1DCCBD6, 0x3C25772779EDAA4C, 0x3FEF972970ED7014, 0x3C882D46FF943B09,  # i = 41
    0x3FC4E7EA4DC5F27B, 0x3C5949DB2AC072FC, 0x3FEF91FF40374D01, -0x43982FC0B2C561B4,  # i = 42
    0x3FC56627C1C68959, -0x4393E59D9060CA07, 0x3FEF8CB57D848B36, -0x43C1D7359ADB3368,  # i = 43
    0x3FC5E44FCFA126F3, -0x43990BBCF9C0764A, 0x3FEF874C2E1EECF6, -0x43739AEB1ECCD4EA,  # i = 44
    0x3FC66261F92DC7F2, 0x3C54732388B03388, 0x3FEF81C3576FC132, -0x4385DEF08D62FBD8,  # i = 45
    0x3FC6E05DC05A4D4C, -0x442CD3A3747E36E7, 0x3FEF7C1AFEFFDE24, -0x43870AA43B8ABF4F,  # i = 46
    0x3FC75E42A72AFA53, 0x3C625101DBBE3DE1, 0x3FEF76532A779BC3, -0x43833D499E08C1E9,  # i = 47
    0x3FC7DC102FBAF2B5, 0x3C45AB50E23C97C3, 0x3FEF706BDF9ECE1C, -0x43796737F3C9234C,  # i = 48
    0x3FC859C5DC3CB85D, 0x3C5BDACB1BB1532A, 0x3FEF6A65245CBF89, 0x3C821006D1EE0324,  # i = 49
    0x3FC8D7632EFAA944, -0x439DF05D9D3446AD, 0x3FEF643EFEB82ACD, 0x3C76B00AC1FE28AC,  # i = 50
    0x3FC954E7AA577D22, 0x3C6ADD11E2B03481, 0x3FEF5DF974D73509, -0x437EFBE46E3BE1D7,  # i = 51
    0x3FC9D252D0CEC312, 0x3C59C43D80B1137D, 0x3FEF57948CFF6797, 0x3C6E3A0D3E03B1D4,  # i = 52
    0x3FCA4FA424F55F0F, 0x3C688FC2611AA255, 0x3FEF51104D95A9C8, -0x437E43982BDBC8D0,  # i = 53
    0x3FCACCDB297A0765, -0x43A677C4A8293216, 0x3FEF4A6CBD1E3A79, 0x3C813DF0EDAEBB57,  # i = 54
    0x3FCB49F76125C1FD, 0x3C3697D0C986B191, 0x3FEF43A9E23CA996, -0x4373FA866E08BD19,  # i = 55
    0x3FCBC6F84EDC6199, 0x3C69C1A56A7B0CAB, 0x3FEF3CC7C3B3D16E, -0x439DE5C52D75CB6C,  # i = 56
    0x3FCC43DD759D02EE, -0x43FA433D1CFB99DA, 0x3FEF35C66865CFF8, 0x3C87CDA41F3FEEF8,  # i = 57
    0x3FCCC0A6588289A3, -0x4397972F64378395, 0x3FEF2EA5D753FFED, 0x3C8CC4215F56D583,  # i = 58
    0x3FCD3D527AC41D38, -0x43A905A65BB85ECC, 0x3FEF2766179EF1C7, -0x439D6CD07678434A,  # i = 59
    0x3FCDB9E15FB5A5D0, -0x439CD1DF2933903E, 0x3FEF20073086649F, 0x3C7B940416C1984B,  # i = 60
    0x3FCE36528AC848DA, -0x43CDBF48C0C69C02, 0x3FEF188929693EF2, -0x4377E09A9156B331,  # i = 61
    0x3FCEB2A57F8AE5A3, -0x439F41F950A8D315, 0x3FEF10EC09C5873B, 0x3C8D9072762C1283,  # i = 62
    0x3FCF2ED9C1AA91C4, -0x4399EBD217EF3D49, 0x3FEF092FD9385C7E, 0x3C4750563A9BED86,  # i = 63
    0x3FCFAAEED4F31577, -0x439EA277AF71CD48, 0x3FEF01549F7DEEA1, 0x3C8D3C1E99E5CAFD,  # i = 64
    0x3FD013721EA7B3E5, 0x3C710FA1D5106315, 0x3FEEF95A647176B9, -0x4375D5103F990DAF,  # i = 65
    0x3FD0515CBF65155C, -0x4386473D62027139, 0x3FEEF141300D2F26, -0x437D55E4F7212C8E,  # i = 66
    0x3FD08F370EC7138A, -0x439E7C282BDA1814, 0x3FEEE9090A6A4BA0, 0x3C848D59A9171632,  # i = 67
    0x3FD0CD00CEF36436, -0x438604F5F36C1D4C, 0x3FEEE0B1FBC0F11C, -0x43B402DC7F443C4F,  # i = 68
    0x3FD10AB9C2204C59, -0x4387BC39D6A5F841, 0x3FEED83C0C682D90, 0x3C68605A9115BEAE,  # i = 69
    0x3FD14861AA94DDEB, -0x4394177E4A49EA5C, 0x3FEECFA744D5EFA1, -0x43AA92F5B50ABE30,  # i = 70
    0x3FD185F84AA9359B, -0x439AB791218B244E, 0x3FEEC6F3AD9EFE2A, -0x437F43F404495156,  # i = 71
    0x3FD1C37D64C6B876, 0x3C746076FE0DCFF4, 0x3FEEBE214F76EFA8, -0x437FD060ED45ABC2,  # i = 72
    0x3FD200F0BB685180, 0x3C631BDC968EF588, 0x3FEEB53033302187, -0x438BF1C17E81E9BF,  # i = 73
    0x3FD23E52111AAF36, -0x438B0F7FCCB100E8, 0x3FEEAC2061BBAF4F, 0x3C62C1D53E94658D,  # i = 74
    0x3FD27BA1287C8102, -0x43BF04BE75AA7E50, 0x3FEEA2F1E42969B4, -0x4374299499D82FE9,  # i = 75
    0x3FD2B8DDC43EB49F, 0x3C61553899F2D807, 0x3FEE99A4C3A7CD83, -0x437DD9B4E43AC318,  # i = 76
    0x3FD2F607A724B365, 0x3C770F6B47BD3FC4, 0x3FEE90390983FA78, -0x437D76AB38072271,  # i = 77
    0x3FD3331E94049F87, 0x3C7E0CB6B40C302C, 0x3FEE86AEBF29A9ED, 0x3C89397AFDBB58A7,  # i = 78
    0x3FD370224DC7913D, -0x43945235D3F3B830, 0x3FEE7D05EE232573, -0x4373B9DE49A2DD05,  # i = 79
    0x3FD3AD129769D3D8, 0x3C003D550487839A, 0x3FEE733EA0193D40, -0x4379BD74CAB931ED,  # i = 80
    0x3FD3E9EF33FB22CB, -0x43A327A54CC0EE4C, 0x3FEE6958DED33E8E, -0x43B5D2B59D4FF367,  # i = 81
    0x3FD426B7E69EE697, -0x4380F638A8FA3A61, 0x3FEE5F54B436E9D0, 0x3C87EB0FD02FC8BC,  # i = 82
    0x3FD4636C728C71A8, -0x439C1637206D9E59, 0x3FEE55322A4868CE, -0x43700A640B4F7F7C,  # i = 83
    0x3FD4A00C9B0F3D20, 0x3C7823BA6BB08EAD, 0x3FEE4AF14B2A449C, -0x4379735FD17597CD,  # i = 84
    0x3FD4DC982387258B, -0x438A84903C81EB28, 0x3FEE4092211D5B7E, 0x3C7BC7573ACC79E9,  # i = 85
    0x3FD5190ECF68A77A, 0x3C7B357155EEF0F3, 0x3FEE3614B680D6A5, -0x438D886C55FEADC9,  # i = 86
    0x3FD55570623D1C18, 0x3C44CDAA70975DBE, 0x3FEE2B7915D21FCC, 0x3C83149BE81A8FD3,  # i = 87
    0x3FD591BC9FA2F597, 0x3C67C74BAC3FE0CB, 0x3FEE20BF49ACD6C1, -0x43A99F5138109C95,  # i = 88
    0x3FD5CDF34B4DFB98, 0x3C77458B493A1D20, 0x3FEE15E75CCAC6C3, 0x3C83261811C2A8D6,  # i = 89
    0x3FD60A1429078775, 0x3C5B1FD80BA89133, 0x3FEE0AF15A03DBCE, 0x3C5FE8E702771AE6,  # i = 90
    0x3FD6461EFCAEC077, -0x4386B238E87428CC, 0x3FEDFFDD4C4E17BE, 0x3C851415AF290396,  # i = 91
    0x3FD682138A38D7F7, -0x4382776DFDBBB553, 0x3FEDF4AB3EBD875E, -0x4371D2758198C93C,  # i = 92
    0x3FD6BDF195B1456A, -0x439E3FA2B2BE8648, 0x3FEDE95B3C84374D, 0x3C88B4BF71C7DE42,  # i = 93
    0x3FD6F9B8E33A0255, 0x3C742BC14EE9DA0D, 0x3FEDDDED50F228D6, -0x43917F372BD45D41,  # i = 94
    0x3FD73569370BC62B, 0x3C7BF3442BDD527E, 0x3FEDD26187754695, 0x3C7F16517D83BBCA,  # i = 95
    0x3FD7710255764214, -0x43991528CEB44932, 0x3FEDC6B7EB995912, 0x3C54B364776DCD35,  # i = 96
    0x3FD7AC8402E05C9B, 0x3C7A39E39EA9F25C, 0x3FEDBAF08907FB2F, 0x3C89A5395924F2FF,  # i = 97
    0x3FD7E7EE03C86D4E, -0x43849C432540A50E, 0x3FEDAF0B6B888E83, 0x3C8A249E2B5E5CEA,  # i = 98
    0x3FD823401CC47836, -0x438F7F6E47269B39, 0x3FEDA3089F002F90, -0x437EA4659D29FEBF,  # i = 99
    0x3FD85E7A12826949, 0x3C78A40E9B5FACE0, 0x3FED96E82F71A9DC, 0x3C8FF61BD5D2039D,  # i = 100
    0x3FD8999BA9C84FBA, 0x3C4C1FEF1753C7BF, 0x3FED8AAA28FD6BF6, -0x43728B14A0D7589B,  # i = 101
    0x3FD8D4A4A774992F, 0x3C744A02EA766326, 0x3FED7E4E97E17B4A, -0x439C488FCAD4126C,  # i = 102
    0x3FD90F94D07E4CE8, 0x3C732C8FB2F2EA25, 0x3FED71D5887967EE, -0x43AAE91FFC26229C,  # i = 103
    0x3FD94A6BE9F546C5, -0x4389631EC197C0A8, 0x3FED653F073E4040, -0x43789DC9BCB413C9,  # i = 104
    0x3FD98529B9027235, -0x4388F3F3DCE2B7F8, 0x3FED588B20C6846E, -0x437410AB4F0CD589,  # i = 105
    0x3FD9BFCE02E80510, 0x3C709E39A320B0A4, 0x3FED4BB9E1C619E0, 0x3C8F34BB77858F61,  # i = 106
    0x3FD9FA588D01BA55, -0x43B955CA51A21E96, 0x3FED3ECB570E3E87, 0x3C88B4D9843B2BF5,  # i = 107
    0x3FDA34C91CC50CCA, -0x43A5CEF1C4AF3133, 0x3FED31BF8D8D7C06, 0x3C7E60DD3089CBDD,  # i = 108
    0x3FDA6F1F77C1718A, 0x3C7E7B0A3486494F, 0x3FED2496924F9AC7, 0x3C8F17673D6927FF,  # i = 109
    0x3FDAA95B63A09277, -0x4399D6C14EC3FC7F, 0x3FED1750727D94F0, 0x3C80D52B1EC1A48E,  # i = 110
    0x3FDAE37CA626888A, 0x3C62D294CF918262, 0x3FED09ED3B5D8937, 0x3C8A8D847BC2C5BB,  # i = 111
    0x3FDB1D8305321617, -0x43851DBD34660AE7, 0x3FECFC6CFA52AD9F, 0x3C88B5B5508F2A0D,  # i = 112
    0x3FDB576E46BCE0E6, 0x3C7BEB8A2F9CDE89, 0x3FECEECFBCDD4213, 0x3C3B682A76D7E904,  # i = 113
    0x3FDB913E30DBAC43, -0x4381C752D093C00F, 0x3FECE115909A82E5, 0x3C81F139BB31109A,  # i = 114
    0x3FDBCAF289BE92DD, 0x3C78B06E5FB8DAAC, 0x3FECD33E83449B34, 0x3C661068CD16DA9F,  # i = 115
    0x3FDC048B17B140A3, 0x3C619FE6757E9FA7, 0x3FECC54AA2B2972E, 0x3C64EE162BA83A98,  # i = 116
    0x3FDC3E07A11B2C6E, -0x439893D9EAC21BB9, 0x3FECB739FCD8563C, -0x4378186C4AA1595E,  # i = 117
    0x3FDC7767EC7FD19E, -0x43A14EB2E5C2A7DA, 0x3FECA90C9FC67D0B, -0x439B957EB7A1CB9E,  # i = 118
    0x3FDCB0ABC07EE997, -0x438D291403183FB0, 0x3FEC9AC299AA677F, 0x3C87560844703578,  # i = 119
    0x3FDCE9D2E3D4A51F, -0x439D0375ED251D68, 0x3FEC8C5BF8CE1A84, 0x3C7AB3D1A1590123,  # i = 120
    0x3FDD22DD1D59E5A4, -0x439C5BC61872ABC0, 0x3FEC7DD8CB9835C3, -0x43722DC3C5587A09,  # i = 121
    0x3FDD5BCA34047661, 0x3C728A44A75FC29C, 0x3FEC6F39208BE53B, -0x4378BE24045524BE,  # i = 122
    0x3FDD9499EEE7456B, 0x3C440792A7DEE83D, 0x3FEC607D0648D2C1, -0x438DE9605F1731B9,  # i = 123
    0x3FDDCD4C15329C9A, 0x3C70D4C6E171FD9A, 0x3FEC51A48B8B175E, -0x439E444BC4655780,  # i = 124
    0x3FDE05E06E345A5D, 0x3C60F838535E3A93, 0x3FEC42AFBF2B2C93, -0x4390D5884F80EB1A,  # i = 125
    0x3FDE3E56C1582A69, -0x43AF5B7DEF660771, 0x3FEC339EB01DDD81, -0x4373550A117D3A40,  # i = 126
    0x3FDE76AED627BE4E, 0x3C78937D7FE3F57F, 0x3FEC24716D7437F3, -0x438B78B7AF1A26D9,  # i = 127
    0x3FDEAEE8744B05F0, -0x43A8764BC364FD83, 0x3FEC1528065B7D50, -0x43776DEEECED17D8,  # i = 128
    0x3FDEE703638867DA, -0x438C78D0E550A343, 0x3FEC05C28A1D1369, 0x3C8F9A1AC93AEE95,  # i = 129
    0x3FDF1EFF6BC4F97B, 0x3C717212F8A7525C, 0x3FEBF641081E7536, 0x3C8B7BD71628A9A1,  # i = 130
    0x3FDF56DC5504B742, 0x3C7A18434FC65E81, 0x3FEBE6A38FE1236A, 0x3C7FDAB7587B02AC,  # i = 131
    0x3FDF8E99E76ABC97, 0x3C59D950AF2D00A3, 0x3FEBD6EA310294F5, 0x3C731BBCC88C109D,  # i = 132
    0x3FDFC637EB397BB8, 0x3C7D8F507B2EA243, 0x3FEBC714FB3C2766, 0x3C7EB19C8A06C310,  # i = 133
    0x3FDFFDB628D2F57A, 0x3C6F4A992E905B6A, 0x3FEBB723FE630F32, 0x3C772BD2452D0A39,  # i = 134
    0x3FE01A8A345C7871, 0x3C8A6DEB08435EE0, 0x3FEBA7174A6847DE, -0x43C2104D76AC0989,  # i = 135
    0x3FE0362939C69955, -0x437D273287C684FF, 0x3FEB96EEEF58840E, 0x3C545A3CC78FADE0,  # i = 136
    0x3FE051B80908DA4A, 0x3C6F7686B96F8F0E, 0x3FEB86AAFD5C1D79, 0x3C8A6CC07549DB15,  # i = 137
    0x3FE06D3686946E5B, 0x3C83F5AE4538FF1B, 0x3FEB764B84B704C2, -0x4370A7B73DE4C765,  # i = 138
    0x3FE088A496EADA47, 0x3C7E07780127666D, 0x3FEB65D095C8B12E, 0x3C71D33CB4DB26BD,  # i = 139
    0x3FE0A4021E9E1001, -0x437909BC5EC6EB0A, 0x3FEB553A410C104E, 0x3C58FF7947027A15,  # i = 140
    0x3FE0BF4F02508A1C, 0x3C6DA0CED695FE43, 0x3FEB44889717757C, 0x3C2B17C0070C2815,  # i = 141
    0x3FE0DA8B26B5672E, -0x4375A7210F4116F7, 0x3FEB33BBA89C8948, 0x3C8EA6A51D1F6CA9,  # i = 142
    0x3FE0F5B670908515, 0x3C7A7ED13E5FBB05, 0x3FEB22D3866838C8, -0x43B9165A0B00A483,  # i = 143
    0x3FE110D0C4B69C3B, 0x3C8D918998809981, 0x3FEB11D04162A4C6, 0x3C71DD561EFBC0C2,  # i = 144
    0x3FE12BDA080D5ABC, 0x3C8D3A97FEE7E959, 0x3FEB00B1EA8F10DE, -0x4376A728E6AA04C1,  # i = 145
    0x3FE146D21F8B7F82, 0x3C7BF9535E2739A8, 0x3FEAEF78930BD275, -0x43807C9D868B906C,  # i = 146
    0x3FE161B8F038F54E, -0x43A3A11A321B7E88, 0x3FEADE244C123F9F, 0x3C88D3FC4DFA0F9C,  # i = 147
    0x3FE17C8E5F2EEDB0, 0x3C635E57102E2488, 0x3FEACCB526F69DE5, 0x3C88FB6A8DD6B6CC,  # i = 148
    0x3FE197525197FBEF, 0x3C6810A2D8E3468A, 0x3FEABB2B352810EE, 0x3C8DB59F6F843F91,  # i = 149
    0x3FE1B204ACB02FDD, -0x43A0E6F38F344A02, 0x3FEAA98688308913, -0x43F47C29F832AF8E,  # i = 150
    0x3FE1CCA555C5309B, -0x43A03AC24CEDF57D, 0x3FEA97C731B4B1D2, 0x3C71245D6144E0CD,  # i = 151
    0x3FE1E7343236574C, 0x3C722A3FA4F41D5A, 0x3FEA85ED4373E02D, 0x3C69BE06385EC792,  # i = 152
    0x3FE201B12774C9B6, -0x43B2CE01D6C2EFCC, 0x3FEA73F8CF4800E8, -0x4393C8D12B421041,  # i = 153
    0x3FE21C1C1B0394CF, 0x3C5E5B324B23AA31, 0x3FEA61E9E72586AF, 0x3C858330E2FD453F,  # i = 154
    0x3FE23674F277C73C, 0x3C787167F61285FF, 0x3FEA4FC09D1B5825, -0x437B3318BE04CC5B,  # i = 155
    0x3FE250BB93788BBB, 0x3C7EA3D02457BCCE, 0x3FEA3D7D0352BDCF, -0x43797245135E6997,  # i = 156
    0x3FE26AEFE3BF437C, -0x43C9A84BFEFF3C5A, 0x3FEA2B1F2C0F4FF0, 0x3C7C9FE748EEDC9C,  # i = 157
    0x3FE28511C917A067, -0x437FE20E265E9490, 0x3FEA18A729AEE445, 0x3C395E25736C0357,  # i = 158
    0x3FE29F21295FBF51, -0x437942CCC4F4F345, 0x3FEA06150EA97BA3, 0x3C8BC4A6CDCBF214,  # i = 159
    0x3FE2B91DEA88421E, -0x43705C8E24DE9550, 0x3FE9F368ED912F85, -0x437E2DFF3A86E9FA,  # i = 160
    0x3FE2D307F29469CF, 0x3C7BA5FE5F921E0B, 0x3FE9E0A2D9121F73, -0x438A1845D429B0F6,  # i = 161
    0x3FE2ECDF279A3082, 0x3C8D3557E0E7E37E, 0x3FE9CDC2E3F25E5C, 0x3C83F99112993F62,  # i = 162
    0x3FE306A36FC26359, -0x437DECFA459B8C55, 0x3FE9BAC92111DFCE, 0x3C80CE9C6F353E9A,  # i = 163
    0x3FE32054B148BC4F, 0x3C8F6B42095A135B, 0x3FE9A7B5A36A6514, 0x3C8722CFCC9FA7A9,  # i = 164
    0x3FE339F2D27BFC05, -0x437220B8E8DAB191, 0x3FE994887E0F6A3F, 0x3C70BE6CEA471D02,  # i = 165
    0x3FE3537DB9BE0367, 0x3C6B327E7AF040F0, 0x3FE98141C42E1310, 0x3C8D1FF80488F08D,  # i = 166
    0x3FE36CF54D83ED56, 0x3C66E1F20C8B5B7D, 0x3FE96DE1890D17CE, 0x3C8CAA25DC8E6991,  # i = 167
    0x3FE386597456282B, -0x438EF05256C4F858, 0x3FE95A67E00CB1FD, -0x437F41025DE079D3,  # i = 168
    0x3FE39FAA14D08F31, -0x43932E9B477316FE, 0x3FE946D4DCA688FC, 0x3C802C6F2978AF1D,  # i = 169
    0x3FE3B8E715A2840A, -0x438689AC582D0F86, 0x3FE93328926D9E92, -0x4374488FFC9FF326,  # i = 170
    0x3FE3D2105D8F07FE, 0x3C61602A42D4B3D4, 0x3FE91F63150E3B52, -0x4397F42CC04C20D2,  # i = 171
    0x3FE3EB25D36CD53A, -0x43A41A8F1EA8F040, 0x3FE90B84784DDAF7, -0x438F014EF546C479,  # i = 172
    0x3FE404275E2677F7, -0x43807A655217602E, 0x3FE8F78CD00B1899, -0x43A2A2C25653C22D,  # i = 173
    0x3FE41D14E4BA6790, 0x3C84608FD287ECF5, 0x3FE8E37C303D9AD1, -0x439B9C5B4AC2B408,  # i = 174
    0x3FE435EE4E3B1F86, 0x3C8FD05667361565, 0x3FE8CF52ACF5FFC0, 0x3C7EB45B71AC7CC5,  # i = 175
    0x3FE44EB381CF386B, -0x437C1293E195AAFB, 0x3FE8BB105A5DC900, 0x3C8863E03E9474C1,  # i = 176
    0x3FE4676466B180B9, 0x3C7D4F2A623CABD3, 0x3FE8A6B54CB74779, 0x3C8754938ECCAC38,  # i = 177
    0x3FE48000E431159F, -0x4374E6B58B9C12F0, 0x3FE89241985D871F, 0x3C8C48D9C413ED84,  # i = 178
    0x3FE49888E1B17BA8, 0x3C785F236B9EF692, 0x3FE87DB551C43A98, 0x3C5CC790421E159A,  # i = 179
    0x3FE4B0FC46AAB761, 0x3C20DA05738CC59C, 0x3FE869108D77A6C6, 0x3C7338FFE2BFE9DD,  # i = 180
    0x3FE4C95AFAA965D9, 0x3C899F87B905EEF7, 0x3FE85453601C8E3E, -0x43977D97AC18A9F6,  # i = 181
    0x3FE4E1A4E54ED51B, -0x4375B6D076483896, 0x3FE83F7DDE701CA0, -0x43BEAD309F643918,  # i = 182
    0x3FE4F9D9EE511C85, 0x3C82ED6C74C625F7, 0x3FE82A901D47D1DC, 0x3C87CBB4128C4C1E,  # i = 183
    0x3FE511F9FD7B351C, -0x437A3F179E3B77CF, 0x3FE8158A31916D5D, -0x43921746F47DD722,  # i = 184
    0x3FE52A04FAAD11B6, 0x3C807D7BD78BCB9C, 0x3FE8006C3052D917, 0x3C8AA8FB560A8D95,  # i = 185
    0x3FE541FACDDBB724, 0x3C7232C28520D391, 0x3FE7EB362EAA1488, 0x3C5A1D65A4A5959F,  # i = 186
    0x3FE559DB5F115436, -0x4388DD6081229FB0, 0x3FE7D5E841CD1F93, 0x3C5BA5492FA6D189,  # i = 187
    0x3FE571A6966D59B3, 0x3C5C843B4D0FB197, 0x3FE7C0827F09E54F, -0x43938C2928D51198,  # i = 188
    0x3FE5895C5C24923B, 0x3C8B97F22C957C4F, 0x3FE7AB04FBC626B6, 0x3C836A41F9C8150A,  # i = 189
    0x3FE5A0FC98813A12, -0x43727D1D482BDD85, 0x3FE7956FCD7F6543, -0x43754D89162BA51C,  # i = 190
    0x3FE5B88733E316D1, -0x437F883CC32A18AF, 0x3FE77FC309CACD6E, 0x3C5A61550088DB65,  # i = 191
    0x3FE5CFFC16BF8F0D, 0x3C896CB370EB578A, 0x3FE769FEC655211F, -0x4397D82A3073973B,  # i = 192
    0x3FE5E75B29A1C1DF, 0x3C8C266E6544BA29, 0x3FE7542318E2A1FA, 0x3C8DA5B28E9EB3B9,  # i = 193
    0x3FE5FEA4552A9E57, 0x3C80B6CEF7EE20B7, 0x3FE73E30174EFBA1, -0x439A2C51C26B52A1,  # i = 194
    0x3FE615D78210FADD, -0x4381C7D82F3FCCEB, 0x3FE72825D78D2DD2, -0x437A38116F4BFF57,  # i = 195
    0x3FE62CF49921AC79, -0x43712267AA49DBE6, 0x3FE712046FA77678, 0x3C8425B0A5029C81,  # i = 196
    0x3FE643FB833F9E07, -0x439B5E3A32FBBD33, 0x3FE6FBCBF5BF3BA2, 0x3C8EAEC3811B3B5D,  # i = 197
    0x3FE65AEC2963E755, 0x3C8126F96B71053C, 0x3FE6E57C800CF55E, 0x3C860286DEDBD0A6,  # i = 198
    0x3FE671C6749DE429, -0x437A846A21E1E021, 0x3FE6CF1624E01782, 0x3C7D2F32A51E82E8,  # i = 199
    0x3FE6888A4E134B2F, -0x4379482C89BB2A1A, 0x3FE6B898FA9EFB5D, 0x3C715AC786CCF4B2,  # i = 200
    0x3FE69F379F0044D7, 0x3C8D89D29F8584F8, 0x3FE6A20517C6C950, 0x3C8A6FD059B9724C,  # i = 201
)


# atan(i/256) for i = 0 .. 256 as double-doubles (high, low), for the
# fast phase of atan, asin, acos and atan2.
# tests/python/test_owned_libm_accuracy.py checks every entry.
define_global_i64_array(
    "pcc_numeric_atan_table",
    0x0000000000000000, 0x0000000000000000,  # i = 0
    0x3F6FFFF5555BBBB7, 0x3BF4BB12AFB6B6D5,  # i = 1
    0x3F7FFFD555BBBA97, 0x3C068062351FBBE6,  # i = 2
    0x3F87FFB80184C30A, -0x43D8DAFE8AF7DCB5,  # i = 3
    0x3F8FFF555BBB729B, -0x43DDDF3C62B200B0,  # i = 4
    0x3F93FF595F18A700, -0x43CDEC153C9304D4,  # i = 5
    0x3F97FEE0184A5C36, -0x43CBCE7603F5CAB5,  # i = 6
    0x3F9BFE36DF291712, -0x43D1E41388A9EFF2,  # i = 7
    0x3F9FFD55BBA97625, -0x43CA13BCEBBB6ED4,  # i = 8
    0x3FA1FE1A5C2EC497, 0x3C4886091E8FC4CB,  # i = 9
    0x3FA3FD65F169C9D9, 0x3C27230A716461B5,  # i = 10
    0x3FA5FC89A5FA3B2D, 0x3C42BB73BF4E7F99,  # i = 11
    0x3FA7FB818430DA2A, -0x43F79107086B0EFB,  # i = 12
    0x3FA9FA49986984DF, 0x3C4322907AF0ABC2,  # i = 13
    0x3FABF8DDF139C444, -0x43B7601CB4D58058,  # i = 14
    0x3FADF73A9F9F1882, -0x43EDAE4A3BEF434C,  # i = 15
    0x3FAFF55BB72CFDEA, -0x43C36CB2792DC0E3,  # i = 16
    0x3FB0F99EA71D52A7, -0x43DDF960113C9DB1,  # i = 17
    0x3FB1F86DBF082D59, -0x43BF6A2388CD107F,  # i = 18
    0x3FB2F719318A4A9A, 0x3C03FD1779B9801F,  # i = 19
    0x3FB3F59F0E7C559D, 0x3C5AC4CE285DF847,  # i = 20
    0x3FB4F3FD677292FB, 0x3C4008D36264979E,  # i = 21
    0x3FB5F2324FD2D7B2, 0x3C58A8DA4401318E,  # i = 22
    0x3FB6F03BDCEA4B0D, -0x43CC0FF1AED05E83,  # i = 23
    0x3FB7EE182602F10F, -0x43A3049AB3F3C268,  # i = 24
    0x3FB8EBC54478FB28, 0x3C4732880CAD24CC,  # i = 25
    0x3FB9E94153CFDCF1, 0x3C5A332E1D69C47E,  # i = 26
    0x3FBAE68A71C722B8, 0x3C4C014E6910B9DB,  # i = 27
    0x3FBBE39EBE6F07C3, 0x3C5F7B8F29A05987,  # i = 28
    0x3FBCE07C5C3CCA32, 0x3C4138E6425918A7,  # i = 29
    0x3FBDDD21701EBA6E, 0x3C594EFFCD76FE58,  # i = 30
    0x3FBED98C2190043B, -0x43DC5A67A6D384ED,  # i = 31
    0x3FBFD5BA9AAC2F6E, -0x43B32C897989F3E9,  # i = 32
    0x3FC068D584212B3E, -0x43961D2D7CFE6403,  # i = 33
    0x3FC0E6ADCCF40882, -0x43928E5CE44672F3,  # i = 34
    0x3FC1646541060850, 0x3C66BCEE8AE7EA92,  # i = 35
    0x3FC1E1FAFB043727, -0x43B4B7A6EB253074,  # i = 36
    0x3FC25F6E171A535C, 0x3C67C6D7BDE1A310,  # i = 37
    0x3FC2DCBDB2FBA1FF, 0x3C58F28705561534,  # i = 38
    0x3FC359E8EDEB99A4, -0x4395A028B1B9FB3A,  # i = 39
    0x3FC3D6EEE8C6626C, 0x3C661A3B0CE9281B,  # i = 40
    0x3FC453CEC6092A9E, 0x3C61F653B3A5A78B,  # i = 41
    0x3FC4D087A9DA4F17, 0x3C61F323F1ADF158,  # i = 42
    0x3FC54D18BA11570A, 0x3C618282F2884073,  # i = 43
    0x3FC5C9811E3EC26A, -0x43AFAB54D3FEF0C3,  # i = 44
    0x3FC645BFFFB3AA74, -0x43C0AC949883D34C,  # i = 45
    0x3FC6C1D4898933D9, -0x43AD6AB589FC3BD9,  # i = 46
    0x3FC73DBDE8A7D202, -0x43AA52F092B599A3,  # i = 47
    0x3FC7B97B4BCE5B02, 0x3C5347B0B4F881CA,  # i = 48
    0x3FC8350BE398EBC8, -0x43AA56ECCD4636F3,  # i = 49
    0x3FC8B06EE2879C29, -0x439EE732CFCF73B1,  # i = 50
    0x3FC92BA37D050272, -0x439F2C212F00B89C,  # i = 51
    0x3FC9A6A8E96C8626, 0x3C4CF601E7B4348E,  # i = 52
    0x3FCA217E601081A6, -0x439F210759F50C8C,  # i = 53
    0x3FCA9C231B403279, 0x3C60E8BBE89CCA85,  # i = 54
    0x3FCB1696574D780C, -0x43A7A54703EA598D,  # i = 55
    0x3FCB90D7529260A2, 0x3C217B10D2E0E5AB,  # i = 56
    0x3FCC0AE54D768467, -0x439FB3240AA0D924,  # i = 57
    0x3FCC84BF8A742E6E, -0x43A6A422F97D15DA,  # i = 58
    0x3FCCFE654E1D5395, 0x3C647B9A3F71EAFB,  # i = 59
    0x3FCD77D5DF205736, 0x3C6C648D1534597E,  # i = 60
    0x3FCDF110864C9D9E, -0x43CA7E74AC40B87F,  # i = 61
    0x3FCE6A148E96EC4D, 0x3C6866B22029F765,  # i = 62
    0x3FCEE2E1451D980D, -0x43A6588F73B9456F,  # i = 63
    0x3FCF5B75F92C80DD, 0x3C68AB6E3CF7AFBD,  # i = 64
    0x3FCFD3D1FC40DBE4, 0x3C437146F3A1C5EA,  # i = 65
    0x3FD025FA510665B6, -0x43898D2097CD05B8,  # i = 66
    0x3FD061EEA03D6291, -0x43BA089F24EABCFF,  # i = 67
    0x3FD09DC597D86362, 0x3C762E47390CB865,  # i = 68
    0x3FD0D97EE509ACB3, 0x3C747C317BD5A3EB,  # i = 69
    0x3FD1151A362431CA, -0x438B237236F88461,  # i = 70
    0x3FD150973A9CE547, -0x4388694580635CD8,  # i = 71
    0x3FD18BF5A30BF178, 0x3C630CA4748B1BF9,  # i = 72
    0x3FD1C735212DD884, -0x439826538734D0D2,  # i = 73
    0x3FD2025567E47C96, -0x439E7CDCD70BD6F2,  # i = 74
    0x3FD23D562B381042, -0x43A3ACE8E9DFFF78,  # i = 75
    0x3FD278372057EF46, -0x438F88322C92037F,  # i = 76
    0x3FD2B2F7FD9B5FE2, 0x3C2423CFC1C2D443,  # i = 77
    0x3FD2ED987A823CFE, 0x3C6B91258EA012CA,  # i = 78
    0x3FD328184FB58952, -0x43856A0F566C60D1,  # i = 79
    0x3FD362773707EBCC, -0x43969C5ABB498D28,  # i = 80
    0x3FD39CB4EB76157C, -0x438D0B25A5DEB8ED,  # i = 81
    0x3FD3D6D129271134, 0x3C7137CA41CC958A,  # i = 82
    0x3FD410CBAD6C7D33, -0x4384F37451EC4AEE,  # i = 83
    0x3FD44AA436C2AF0A, -0x438A2A1BC3AA4C46,  # i = 84
    0x3FD4845A84D0C21B, 0x3C71E28A7563C6A6,  # i = 85
    0x3FD4BDEE586890E7, -0x4391B23883DD58A9,  # i = 86
    0x3FD4F75F73869979, -0x43A6A5E30800EEF8,  # i = 87
    0x3FD530AD9951CD4A, -0x439DA99B7F77BF7E,  # i = 88
    0x3FD569D88E1B4CD8, -0x4390139E18EC301E,  # i = 89
    0x3FD5A2E0175E0F4E, 0x3C713B7A8F82E457,  # i = 90
    0x3FD5DBC3FBBE768D, 0x3C6EA0EC1B76F7DA,  # i = 91
    0x3FD614840309CFE2, -0x43858DA8EA8EE100,  # i = 92
    0x3FD64D1FF635C1C6, -0x43805BFC183F0242,  # i = 93
    0x3FD685979F5FA6FE, -0x43BDA87EB2E52564,  # i = 94
    0x3FD6BDEAC9CBD76D, -0x43A5A3A9C19217D8,  # i = 95
    0x3FD6F61941E4DEF1, -0x43839C55190916E8,  # i = 96
    0x3FD72E22D53AA2AA, -0x4382636CB1860D84,  # i = 97
    0x3FD7660752817502, -0x43B22EE86E338A00,  # i = 98
    0x3FD79DC6899118D1, 0x3C2B7413A0EF606D,  # i = 99
    0x3FD7D5604B63B3F7, 0x3C769C885C2B249A,  # i = 100
    0x3FD80CD46A14B1D1, -0x43818606697B05E7,  # i = 101
    0x3FD84422B8DF95D7, 0x3C7D76A0299B41B6,  # i = 102
    0x3FD87B4B0C1EBEDC, -0x438923055D05B8F1,  # i = 103
    0x3FD8B24D394A1B25, 0x3C7B6D0BA3748FA8,  # i = 104
    0x3FD8E92916F5CDE8, 0x3C74C0A7E12BFAFB,  # i = 105
    0x3FD91FDE7CD0C662, 0x3C71074188054B53,  # i = 106
    0x3FD9566D43A34907, 0x3C69B01537E0AF2B,  # i = 107
    0x3FD98CD5454D6B18, 0x3C79E6C988FD0A77,  # i = 108
    0x3FD9C3165CC58107, 0x3C4B669602250CFB,  # i = 109
    0x3FD9F93066168002, -0x43837D8FB836BC66,  # i = 110
    0x3FDA2F233E5E530B, 0x3C5814D5F797086B,  # i = 111
    0x3FDA64EEC3CC23FD, -0x438DB213E4AF4801,  # i = 112
    0x3FDA9A92D59E98CF, 0x3C42E42DFF75D817,  # i = 113
    0x3FDAD00F5422058B, 0x3C7FC4C33891D2E8,  # i = 114
    0x3FDB056420AE9344, -0x4386CEC6B9C9CBAB,  # i = 115
    0x3FDB3A911DA65C6C, 0x3C7AE187B1CA5040,  # i = 116
    0x3FDB6F962E737EFC, -0x43A35ACB9B67E18F,  # i = 117
    0x3FDBA473378624A5, 0x3C7519A1B46E4AFF,  # i = 118
    0x3FDBD9281E528192, -0x438B4EABC650949A,  # i = 119
    0x3FDC0DB4C94EC9F0, -0x43833E318F6CB3CC,  # i = 120
    0x3FDC42191FF11EB7, -0x4384E820BCB4C112,  # i = 121
    0x3FDC76550AAD71F9, -0x4388B474008FBC1C,  # i = 122
    0x3FDCAA6872F3631B, 0x3C29506781636F48,  # i = 123
    0x3FDCDE53432C1351, -0x4385D305BBE70E53,  # i = 124
    0x3FDD121566B7F2AD, 0x3C7BE67835886C30,  # i = 125
    0x3FDD45AEC9EC862B, 0x3C689421163EF92D,  # i = 126
    0x3FDD791F5A1226F5, -0x439BFE815A49B58A,  # i = 127
    0x3FDDAC670561BB4F, 0x3C7A2B7F222F65E2,  # i = 128
    0x3FDDDF85BB026974, 0x3C643BBB0C0A1226,  # i = 129
    0x3FDE127B6B0744B0, -0x43AD4F679C672B55,  # i = 130
    0x3FDE4548066CF51A, 0x3C43A3AA12CE98F2,  # i = 131
    0x3FDE77EB7F175A34, 0x3C70E53DC1BF3435,  # i = 132
    0x3FDEAA65C7CF28C4, 0x3C62FB2CECA3BF05,  # i = 133
    0x3FDEDCB6D43F8435, -0x43A03689CCF77B1C,  # i = 134
    0x3FDF0EDE98F393D0, -0x438D0BF57834E76C,  # i = 135
    0x3FDF40DD0B541418, -0x4395C66D23C7D5DD,  # i = 136
    0x3FDF72B221A4E495, 0x3C5489C20F7EB740,  # i = 137
    0x3FDFA45DD3029259, -0x43835A9C23D7274B,  # i = 138
    0x3FDFD5E0175FDF83, 0x3C63A87B1EC49B15,  # i = 139
    0x3FE0039C73C1A40C, -0x4374CD36B6362A6D,  # i = 140
    0x3FE01C341E82422D, 0x3C83DB44FCCA90EE,  # i = 141
    0x3FE034B709250488, 0x3C78F9B38D855410,  # i = 142
    0x3FE04D25314342E6, -0x437E379C9BBD3899,  # i = 143
    0x3FE0657E94DB30D0, -0x4382A4B6A09CB61A,  # i = 144
    0x3FE07DC3324E9B38, 0x3C7B70C9E04450AC,  # i = 145
    0x3FE095F30861A590, -0x438EDE4DF5EA560D,  # i = 146
    0x3FE0AE0E1639866C, 0x3C7075ABF2DE445A,  # i = 147
    0x3FE0C6145B5B43DA, 0x3C5974FA13B5404F,  # i = 148
    0x3FE0DE05D7AA6F7D, -0x4387C97B4E3AD655,  # i = 149
    0x3FE0F5E28B67E295, 0x3BE311B17EC990D0,  # i = 150
    0x3FE10DAA77307A0D, 0x3C869C33D44C7B05,  # i = 151
    0x3FE1255D9BFBD2A9, -0x43AD42511E3F11CB,  # i = 152
    0x3FE13CFBFB1B056E, 0x3C83110E6FC3ED38,  # i = 153
    0x3FE154859637646A, -0x437B4583AB740C3D,  # i = 154
    0x3FE16BFA6F5137E1, 0x3C79606FE141BD35,  # i = 155
    0x3FE1835A88BE7C13, 0x3C8C621CEC00C301,  # i = 156
    0x3FE19AA5E5299F9A, -0x43759F93D3A707CB,  # i = 157
    0x3FE1B1DC87904285, -0x439DE173751070D7,  # i = 158
    0x3FE1C8FE7341F64F, 0x3C728BBC9D5E792A,  # i = 159
    0x3FE1E00BABDEFEB4, -0x43A6D720D7859971,  # i = 160
    0x3FE1F7043557138A, 0x3C76C659F6D7DD47,  # i = 161
    0x3FE20DE813E823B2, -0x43786E28AC1448BC,  # i = 162
    0x3FE224B74C1D192A, 0x3C8D6D3DF88A60C4,  # i = 163
    0x3FE23B71E2CC9E6A, 0x3C6C421C9F38224E,  # i = 164
    0x3FE25217DD17E501, 0x3C856AA88C1B679C,  # i = 165
    0x3FE268A940696DA6, 0x3C5D1348A04C73CC,  # i = 166
    0x3FE27F261273D1B3, 0x3C843BF36151DD9F,  # i = 167
    0x3FE2958E59308E31, -0x438F618C4F393F79,  # i = 168
    0x3FE2ABE21ADED073, 0x3C8C28C001AD022E,  # i = 169
    0x3FE2C2215E024466, -0x43BB47EF25C5B41F,  # i = 170
    0x3FE2D84C2961E48C, -0x4380DABDF5C91AFA,  # i = 171
    0x3FE2EE628406CBCA, 0x3C8C5D5E9FF0CF8D,  # i = 172
    0x3FE30464753B090B, -0x438C18ED9E25E70D,  # i = 173
    0x3FE31A52048874BE, 0x3C840CAB87A7AC24,  # i = 174
    0x3FE3302B39B78856, 0x3C85DD2ED87BA82B,  # i = 175
    0x3FE345F01CCE37BB, 0x3C81021137C71102,  # i = 176
    0x3FE35BA0B60ECCCE, 0x3C8E3BA19B9368B9,  # i = 177
    0x3FE3713D0DF6C504, -0x43AB08761FCE9F93,  # i = 178
    0x3FE386C52D3DB11F, -0x4374871E34141960,  # i = 179
    0x3FE39C391CD4171A, -0x437DCFBCCE2740BA,  # i = 180
    0x3FE3B198E5E2564B, -0x438D06DDE0F8AD54,  # i = 181
    0x3FE3C6E491C78DC5, -0x4371EBAF6B02F459,  # i = 182
    0x3FE3DC1C2A188504, 0x3C82CE6370F4E971,  # i = 183
    0x3FE3F13FB89E96F4, 0x3C7ECF8B492644F0,  # i = 184
    0x3FE4064F47569F49, -0x4375527706E40D4E,  # i = 185
    0x3FE41B4AE06FEA41, 0x3C63D60A53277652,  # i = 186
    0x3FE430328E4B26D6, -0x437ECEA6EF8F4661,  # i = 187
    0x3FE445065B795B56, -0x4380892FE9C08638,  # i = 188
    0x3FE459C652BADC7F, 0x3C8199698E8E135C,  # i = 189
    0x3FE46E727EFE4716, -0x439C6464E47BB337,  # i = 190
    0x3FE4830AEB5F7BFE, -0x43A5D9A99989B58D,  # i = 191
    0x3FE4978FA3269EE1, 0x3C72419A87F2A458,  # i = 192
    0x3FE4AC00B1C71762, 0x3C8B20E72382B900,  # i = 193
    0x3FE4C05E22DE94E5, -0x4373F53E0F60D121,  # i = 194
    0x3FE4D4A8023414E8, 0x3C6E3A891DAA88B0,  # i = 195
    0x3FE4E8DE5BB6EC04, 0x3C84A33DBEB3796C,  # i = 196
    0x3FE4FD013B7DD17E, 0x3C7D513F3E7C24B5,  # i = 197
    0x3FE51110ADC5ED81, 0x3C723DCD6832A63E,  # i = 198
    0x3FE5250CBEF1E9FB, -0x43AAC6485CDD7790,  # i = 199
    0x3FE538F57B89061F, -0x437E448B5425ADF4,  # i = 200
    0x3FE54CCAF0362C8F, 0x3C88A3247F8F43C1,  # i = 201
    0x3FE5608D29C70C34, 0x3C89939CF0DE8088,  # i = 202
    0x3FE5743C352B33BA, -0x43715FF2CB37815A,  # i = 203
    0x3FE587D81F732FBB, -0x438A1A36273A56B0,  # i = 204
    0x3FE59B60F5CFAB9E, -0x437E4FB3BEFD943B,  # i = 205
    0x3FE5AED6C5909517, 0x3C87312F714A9436,  # i = 206
    0x3FE5C2399C244261, -0x437CE42B161A94CB,  # i = 207
    0x3FE5D58987169B18, 0x3C60028E4BC5E7CA,  # i = 208
    0x3FE5E8C6941043D0, -0x438F408A41BAE190,  # i = 209
    0x3FE5FBF0D0D5CC4A, -0x43A4B302FFF48EA8,  # i = 210
    0x3FE60F084B46E05F, -0x43724479666BAE6D,  # i = 211
    0x3FE6220D115D7B8E, -0x439D487ACAF1173F,  # i = 212
    0x3FE634FF312D1F3B, 0x3C89D2F315F2B598,  # i = 213
    0x3FE647DEB8E20B90, -0x43A135FBFDC5AE31,  # i = 214
    0x3FE65AABB6C07B03, -0x43986C64C50CD8D7,  # i = 215
    0x3FE66D663923E087, -0x4389159014174446,  # i = 216
    0x3FE6800E4E7E2858, -0x43A71595E4C16F10,  # i = 217
    0x3FE692A40556FB6A, 0x3C8D94B95A8EA2CC,  # i = 218
    0x3FE6A5276C4B0576, -0x4370949A63B95962,  # i = 219
    0x3FE6B798920B3D99, -0x43757FC79E773AF2,  # i = 220
    0x3FE6C9F7855C3198, 0x3C7C09DE29BD280D,  # i = 221
    0x3FE6DC44551553AF, -0x43A40779CA8C7D72,  # i = 222
    0x3FE6EE7F10204AEF, 0x3C8692EEA3066272,  # i = 223
    0x3FE700A7C5784634, -0x43873CB2DA55210A,  # i = 224
    0x3FE712BE84295198, 0x3C85CD90337D8881,  # i = 225
    0x3FE724C35B4FAE7B, 0x3C5948B32DB3499B,  # i = 226
    0x3FE736B65A172DFF, 0x3C7775FD06A892D1,  # i = 227
    0x3FE748978FBA8E0F, 0x3C47B2A6165884A1,  # i = 228
    0x3FE75A670B82D8D8, 0x3C8EE4AC4C729087,  # i = 229
    0x3FE76C24DCC6C6C0, 0x3C81952551ADC83D,  # i = 230
    0x3FE77DD112EA22C7, 0x3C8732608FC10D3D,  # i = 231
    0x3FE78F6BBD5D315E, 0x3C8406A089803740,  # i = 232
    0x3FE7A0F4EB9C19A2, 0x3C613C67CD815F57,  # i = 233
    0x3FE7B26CAD2E50FE, -0x437317F20CFBEE05,  # i = 234
    0x3FE7C3D311A6092B, 0x3C8BB3CB2D303288,  # i = 235
    0x3FE7D528289FA093, 0x3C8560821E2F3AA9,  # i = 236
    0x3FE7E66C01C114FE, -0x43737D477489F473,  # i = 237
    0x3FE7F79EACB97898, 0x3C8FD5CA80EAD221,  # i = 238
    0x3FE808C03940694B, -0x437FF0CD88EA095B,  # i = 239
    0x3FE819D0B7158A4D, -0x4384089DD62C46E9,  # i = 240
    0x3FE82AD036000005, 0x3C74592FCE924D24,  # i = 241
    0x3FE83BBEC5CDEE22, 0x3C63107104FFC6C3,  # i = 242
    0x3FE84C9C7653F7EB, -0x43C7C9EE01F5C171,  # i = 243
    0x3FE85D69576CC2C5, 0x3C66B66E7FC8B8C3,  # i = 244
    0x3FE86E2578F87AE5, 0x3C8022B1375CFE34,  # i = 245
    0x3FE87ED0EADC5A2A, 0x3C70AF5AD957F4BC,  # i = 246
    0x3FE88F6BBD023119, -0x43ACD2E2DA5459A0,  # i = 247
    0x3FE89FF5FF57F1F8, -0x437AA465A1E885E5,  # i = 248
    0x3FE8B06FC1CF3DFF, -0x437F04CED9A92493,  # i = 249
    0x3FE8C0D9145CF49D, 0x3C8BEA4076DC4333,  # i = 250
    0x3FE8D13206F8C4CB, -0x4384FE7345576575,  # i = 251
    0x3FE8E17AA99CC05E, -0x43813E7D54FBD09F,  # i = 252
    0x3FE8F1B30C44F167, 0x3C6DD1CAB93933FD,  # i = 253
    0x3FE901DB3EEEF187, 0x3C868665E5603C8F,  # i = 254
    0x3FE911F35199833B, 0x3C63AE8A0EDBF522,  # i = 255
    0x3FE921FB54442D18, 0x3C81A62633145C07,  # i = 256
)


# 2/pi in 24-bit digits, 66 of them (1584 bits), for the reductions of
# sin, cos and tan. tests/python/test_owned_libm_accuracy.py checks them.
define_global_i64_array(
    "pcc_numeric_two_over_pi_table",
    0xA2F983, 0x6E4E44, 0x1529FC, 0x2757D1, 0xF534DD, 0xC0DB62,
    0x95993C, 0x439041, 0xFE5163, 0xABDEBB, 0xC561B7, 0x246E3A,
    0x424DD2, 0xE00649, 0x2EEA09, 0xD1921C, 0xFE1DEB, 0x1CB129,
    0xA73EE8, 0x8235F5, 0x2EBB44, 0x84E99C, 0x7026B4, 0x5F7E41,
    0x3991D6, 0x398353, 0x39F49C, 0x845F8B, 0xBDF928, 0x3B1FF8,
    0x97FFDE, 0x05980F, 0xEF2F11, 0x8B5A0A, 0x6D1F6D, 0x367ECF,
    0x27CB09, 0xB74F46, 0x3F669E, 0x5FEA2D, 0x7527BA, 0xC7EBE5,
    0xF17B3D, 0x0739F7, 0x8A5292, 0xEA6BFB, 0x5FB11F, 0x8D5D08,
    0x560330, 0x46FC7B, 0x6BABF0, 0xCFBC20, 0x9AF436, 0x1DA9E3,
    0x91615E, 0xE61B08, 0x659985, 0x5F14A0, 0x68408D, 0xFFD880,
    0x4D7327, 0x310606, 0x1556CA, 0x73A8C9, 0x60E27B, 0xC08C6B,
)


@c_abi_typed_export("fmodf", "f32", ("f32", "f32"))
def pcc_fmodf(left: float, right: float) -> float:
    # Exact binary32 promotion. The finite remainder is representable in
    # binary32: align the divisor to the dividend's binade, subtract exact
    # multiples, and each reduction has at most the input significand width.
    return f32_narrow(pcc_fmod(f32_widen(left), f32_widen(right)))


@c_abi_typed_export("modff", "f32", ("f32", "ptr"))
def pcc_modff(value: float, integer_part) -> float:
    # Both parts of the binary32 value are exactly representable. Never
    # pass the caller's 4-byte pointer to the binary64 implementation.
    slot = stack_alloc(8)
    fraction = pcc_modf(f32_widen(value), slot)
    store_f32(integer_part, f32_narrow(load_f64(slot, 0)))
    return f32_narrow(fraction)


@c_abi_typed_export("logf", "f32", ("f32",))
def pcc_logf(value: float) -> float:
    # Input promotion is exact. For positive binary32 other than 1, the
    # magnitude of log is far from the underflow/overflow range of binary32;
    # the existing kernel supplies domain/pole errors before narrowing.
    return f32_narrow(pcc_log(f32_widen(value)))


@c_abi_typed_export("log2f", "f32", ("f32",))
def pcc_log2f(value: float) -> float:
    wide: float = f32_widen(value)
    bits: i64 = f64_bits(wide)
    exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
    # Widening normalizes even binary32 subnormals. Extract the exact
    # answer for positive powers of two without raising FE_INEXACT.
    if bits > 0 and exponent < 2047 and (bits & 4503599627370495) == 0:
        return f32_narrow(i64_to_float(exponent - 1023))
    return f32_narrow(pcc_log2(wide))


@c_abi_typed_export("log1pf", "f32", ("f32",))
def pcc_log1pf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 2.9802322387695312e-8:
        # Here log(1+x) lies strictly between x and the midpoint to
        # its next smaller float, even on binade boundaries. Construct
        # an exact binary64 value inside the same interval. Narrowing
        # raises inexact/underflow as appropriate, including for tiny
        # inputs where the binary64 log kernel can just return x.
        return f32_narrow(wide - _absolute(wide) * 1.4901161193847656e-8)
    return f32_narrow(pcc_log1p(wide))


@c_abi_typed_export("acosf", "f32", ("f32",))
def pcc_acosf(value: float) -> float:
    # Promotion is exact. For binary32 inputs strictly below one, even the
    # nearest representable value gives a normal result; +1 maps to zero.
    # The owned binary64 kernel handles the domain before narrowing.
    return f32_narrow(pcc_acos(f32_widen(value)))


@c_abi_typed_export("acoshf", "f32", ("f32",))
def pcc_acoshf(value: float) -> float:
    # Exact input widening; the entire finite positive output range of
    # acosh on binary32 values fits in the normal binary32 range. Domain
    # and signaling-NaN handling are owned by the binary64 kernel.
    return f32_narrow(pcc_acosh(f32_widen(value)))


@c_abi_typed_export("sinf", "f32", ("f32",))
def pcc_sinf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 0.0001220703125:
        # The result is between x and the midpoint toward zero, as in asinhf.
        return f32_narrow(wide - wide * 1.4901161193847656e-8)
    return f32_narrow(pcc_sin(wide))


@c_abi_typed_export("cosf", "f32", ("f32",))
def pcc_cosf(value: float) -> float:
    return f32_narrow(pcc_cos(f32_widen(value)))


@c_abi_typed_export("tanf", "f32", ("f32",))
def pcc_tanf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 0.0001220703125:
        # The result is between x and the midpoint away from zero, as in asinf.
        return f32_narrow(wide + wide * 1.4901161193847656e-8)
    return f32_narrow(pcc_tan(wide))


@c_abi_typed_export("rintf", "f32", ("f32",))
def pcc_rintf(value: float) -> float:
    return f32_narrow(pcc_rint(f32_widen(value)))


@c_abi_typed_export("asinf", "f32", ("f32",))
def pcc_asinf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 0.0001220703125:
        # At and below 2**-13 the true result is between x and the midpoint
        # away from zero. Widened surrogates preserve that interval and
        # let the narrowing observe the caller's rounding and fenv.
        return f32_narrow(wide + wide * 1.4901161193847656e-8)
    return f32_narrow(pcc_asin(wide))


@c_abi_typed_export("asinhf", "f32", ("f32",))
def pcc_asinhf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 0.0001220703125:
        return f32_narrow(wide - wide * 1.4901161193847656e-8)
    return f32_narrow(pcc_asinh(wide))


@c_abi_typed_export("atanf", "f32", ("f32",))
def pcc_atanf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 0.0001220703125:
        return f32_narrow(wide - wide * 1.4901161193847656e-8)
    return f32_narrow(pcc_atan(wide))


@c_abi_typed_export("atanhf", "f32", ("f32",))
def pcc_atanhf(value: float) -> float:
    wide: float = f32_widen(value)
    if wide != 0.0 and _absolute(wide) <= 0.0001220703125:
        return f32_narrow(wide + wide * 1.4901161193847656e-8)
    return f32_narrow(pcc_atanh(wide))


@c_abi_typed_export("atan2f", "f32", ("f32", "f32"))
def pcc_atan2f(y: float, x: float) -> float:
    yy: float = f32_widen(y)
    xx: float = f32_widen(x)
    if xx > 0.0 and not _is_infinite(xx) and yy != 0.0 and not _is_nan(yy) and not _is_infinite(yy):
        ratio: float = f64_div(_absolute(yy), xx)
        if ratio <= 3.725290298461914e-9:  # 2**-28
            # atan(u) is strictly below u, by less than 2**-57 relative
            # here. Binary32 quotients that are not exactly on a float
            # value or midpoint stay on the same side of that boundary.
            bits: i64 = f64_bits(ratio)
            exponent: i64 = logical_shift_right_i64(bits, 52) & 2047
            shift: i64 = 29
            if exponent < 897:  # a binary32 subnormal interval
                shift = shift + 897 - exponent
            if shift <= 53:
                half: i64 = logical_shift_left_i64(1, shift - 1)
                significand: i64 = (bits & 4503599627370495) | 4503599627370496
                if (significand & (half - 1)) == 0:
                    ratio = ratio - ratio * 1.4901161193847656e-8
            slot = stack_alloc(4)
            signed_angle: float = pcc_copysign(ratio, yy)
            store_f32(slot, f32_narrow(signed_angle))
            if (load_i32(slot, 0) & 2147483647) == 0:
                pcc_errno_set(34)  # ERANGE only if the angle rounds to zero.
            return f32_narrow(signed_angle)
    return f32_narrow(pcc_atan2(yy, xx))
