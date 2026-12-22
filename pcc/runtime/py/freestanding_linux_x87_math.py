"""Exact extended libm operations for Linux x86-64's x87 ABI."""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_ptr, c_void, extern
from pcc.unsafe import (
    f80_asin, f80_atan, f80_log, f80_log2, f80_rint, x86_fenv_round,
    f80_acos, f80_acosh_large, f80_acosh_mid, f80_acosh_near, f80_atan2, f80_copysign, f80_fmod, f80_load, f80_pair_first, f80_pair_second,
    f80_store, load_i8, load_i64, logical_shift_left_i64, stack_alloc,
    store_i8, store_i64, x86_fenv_raise,
)

__pcc_freestanding__ = True


@c_abi_typed_export("creall", "f80", ("complex_x87",))
def pcc_creall(value: complex) -> float:
    return f80_pair_first(value)


@c_abi_typed_export("cimagl", "f80", ("complex_x87",))
def pcc_cimagl(value: complex) -> float:
    return f80_pair_second(value)


@c_abi_typed_export("copysignl", "f80", ("f80", "f80"))
def pcc_copysignl(magnitude: float, sign: float) -> float:
    return f80_copysign(magnitude, sign)


# The explicit x87 integer bit is the high bit of the 64-bit significand.
_INTEGER_BIT: i64 = -9223372036854775808
_QUIET_BIT: i64 = 4611686018427387904
_ERRNO_DOMAIN: i64 = 33
pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


@c_abi_export("pcc_x87_value_tag")
def _tag(slot: c_ptr) -> i64:
    return (load_i8(slot, 8) & 255) | ((load_i8(slot, 9) & 255) << 8)


@c_abi_export("pcc_x87_write_value")
def _write(slot: c_ptr, sig: i64, tag: i64) -> None:
    store_i64(slot, 0, sig)
    store_i8(slot, 8, tag & 255)
    store_i8(slot, 9, tag >> 8)


@c_abi_export("pcc_x87_quiet_significand")
def _quiet_nan(sig: i64) -> i64:
    if (sig & _QUIET_BIT) == 0:
        x86_fenv_raise(1)  # FE_INVALID for a signaling NaN.
    return sig | _QUIET_BIT


@c_abi_typed_export("floorl", "f80", ("f80",))
def pcc_floorl(value: float) -> float:
    # Decode only the value bits. Integer bit slicing introduces neither
    # FE_INEXACT nor rounding-mode dependence for finite values.
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    sign: i64 = tag & 32768
    if exponent == 32767 and sig != _INTEGER_BIT:
        _write(slot, _quiet_nan(sig), tag)
    elif exponent < 16383:
        if sig != 0 and sign != 0:
            _write(slot, _INTEGER_BIT, 49151)  # -1
        else:
            _write(slot, 0, sign)
    elif exponent < 16446:
        unit: i64 = logical_shift_left_i64(1, 16446 - exponent)
        truncated: i64 = sig & ~(unit - 1)
        if sign != 0 and truncated != sig:
            truncated = truncated + unit
            if truncated == 0:
                truncated = _INTEGER_BIT
                tag = tag + 1
        _write(slot, truncated, tag)
    return f80_load(slot)


@c_abi_typed_export("modfl", "f80", ("f80", "ptr"))
def pcc_modfl(value: float, integral: c_ptr) -> float:
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    sign: i64 = tag & 32768
    if exponent < 16383:
        _write(integral, 0, sign)
    elif exponent == 32767 and sig != _INTEGER_BIT:
        quiet: i64 = _quiet_nan(sig)
        _write(integral, quiet, tag)
        _write(slot, quiet, tag)
    elif exponent >= 16446:
        _write(integral, sig, tag)
        _write(slot, 0, sign)
    else:
        mask: i64 = logical_shift_left_i64(1, 16446 - exponent) - 1
        fraction: i64 = sig & mask
        _write(integral, sig & ~mask, tag)
        if fraction == 0:
            _write(slot, 0, sign)
        else:
            # Renormalize the exact discarded bits; this fraction cannot
            # be subnormal because the original value had an integer part.
            while fraction >= 0:
                fraction = logical_shift_left_i64(fraction, 1)
                exponent = exponent - 1
            _write(slot, fraction, exponent | sign)
    return f80_load(slot)


@c_abi_typed_export("fmodl", "f80", ("f80", "f80"))
def pcc_fmodl(value: float, divisor: float) -> float:
    left = stack_alloc(16)
    right = stack_alloc(16)
    f80_store(left, value)
    f80_store(right, divisor)
    a: i64 = load_i64(left, 0)
    b: i64 = load_i64(right, 0)
    ae: i64 = _tag(left) & 32767
    be: i64 = _tag(right) & 32767
    a_nan = ae == 32767 and a != _INTEGER_BIT
    b_nan = be == 32767 and b != _INTEGER_BIT
    if a_nan:
        if b_nan and (b & _QUIET_BIT) == 0:
            x86_fenv_raise(1)
        _write(left, _quiet_nan(a), _tag(left))
        return f80_load(left)
    if b_nan:
        _write(right, _quiet_nan(b), _tag(right))
        return f80_load(right)
    if ae == 32767 or (be == 0 and b == 0):
        pcc_errno_set(_ERRNO_DOMAIN)
        x86_fenv_raise(1)
        _write(left, _INTEGER_BIT | _QUIET_BIT, 65535)
        return f80_load(left)
    if be == 32767:
        return value
    return f80_fmod(value, divisor)


@c_abi_typed_export("acosl", "f80", ("f80",))
def pcc_acosl(value: float) -> float:
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    if exponent == 32767 and sig != _INTEGER_BIT:
        _write(slot, _quiet_nan(sig), tag)
        return f80_load(slot)
    if exponent > 16383 or (exponent == 16383 and sig != _INTEGER_BIT):
        pcc_errno_set(_ERRNO_DOMAIN)
        x86_fenv_raise(1)
        _write(slot, _INTEGER_BIT | _QUIET_BIT, 65535)
        return f80_load(slot)
    if exponent == 16383 and sig == _INTEGER_BIT:
        # Build a positive zero explicitly; subtraction can produce -0
        # under FE_DOWNWARD, which would put the endpoint in the wrong quadrant.
        _write(slot, 0, 0)
        if tag == 16383:
            return f80_load(slot)
        return f80_atan2(f80_load(slot), value)
    return f80_acos(value)


@c_abi_typed_export("acoshl", "f80", ("f80",))
def pcc_acoshl(value: float) -> float:
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    if exponent == 32767 and sig != _INTEGER_BIT:
        _write(slot, _quiet_nan(sig), tag)
        return f80_load(slot)
    if tag < 16383 or tag >= 32768:
        pcc_errno_set(_ERRNO_DOMAIN)
        x86_fenv_raise(1)
        _write(slot, _INTEGER_BIT | _QUIET_BIT, 65535)
        return f80_load(slot)
    if exponent == 32767:
        return value
    if exponent == 16383 and sig == _INTEGER_BIT:
        _write(slot, 0, 0)
        return f80_load(slot)
    # For x >= 2^40, log(2*x) differs by less than 2^-81.
    # The near threshold x < 1+33/1024 keeps the FYL2XP1 operand < 0.289.
    if exponent >= 16423:
        f80_store(slot, f80_acosh_large(value))
    elif exponent == 16383 and sig < -8926134461448323072:
        f80_store(slot, f80_acosh_near(value))
    else:
        f80_store(slot, f80_acosh_mid(value))
    # A power of two may give a hardware-exact intermediate; acoshl is
    # inexact for every finite representable input strictly greater than 1.
    x86_fenv_raise(32)
    return f80_load(slot)


@c_abi_typed_export("atan2l", "f80", ("f80", "f80"))
def pcc_atan2l(y: float, x: float) -> float:
    result_slot = stack_alloc(16)
    f80_store(result_slot, f80_atan2(y, x))
    if (_tag(result_slot) & 32767) == 0 and load_i64(result_slot, 0) == 0:
        # An angle rounded all the way to zero is a range error for
        # finite nonzero y and finite x. Exact signed zero (including
        # finite y over infinite x) is not an underflow.
        arg = stack_alloc(16)
        f80_store(arg, y)
        y_exp: i64 = _tag(arg) & 32767
        if y_exp != 32767 and (y_exp != 0 or load_i64(arg, 0) != 0):
            f80_store(arg, x)
            if (_tag(arg) & 32767) != 32767:
                pcc_errno_set(34)  # ERANGE
    return f80_load(result_slot)


@c_abi_export("pcc_x87_tiny_odd_angle")
def _tiny_odd_angle(slot: c_ptr, sig: i64, tag: i64, away: i64) -> None:
    exponent: i64 = tag & 32767
    sign: i64 = tag & 32768
    mode: i64 = x86_fenv_round()
    flags: i64 = 32
    if exponent == 0:
        flags = 48
    if away != 0:
        if (mode == 1 and sign != 0) or (mode == 2 and sign == 0):
            if exponent == 0 and sig == 9223372036854775807:
                _write(slot, _INTEGER_BIT, sign | 1)
            elif sig == -1:
                _write(slot, _INTEGER_BIT, sign | (exponent + 1))
            else:
                _write(slot, sig + 1, tag)
    elif mode == 3 or (mode == 1 and sign == 0) or (mode == 2 and sign != 0):
        if exponent != 0 and sig == _INTEGER_BIT:
            if exponent == 1:
                _write(slot, 9223372036854775807, sign)
                flags = 48
            else:
                _write(slot, -1, sign | (exponent - 1))
        else:
            _write(slot, sig - 1, tag)
    x86_fenv_raise(flags)


@c_abi_typed_export("asinl", "f80", ("f80",))
def pcc_asinl(value: float) -> float:
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    if exponent == 32767 and sig != _INTEGER_BIT:
        _write(slot, _quiet_nan(sig), tag)
        return f80_load(slot)
    if exponent > 16383 or (exponent == 16383 and sig != _INTEGER_BIT):
        pcc_errno_set(_ERRNO_DOMAIN)
        x86_fenv_raise(1)
        _write(slot, _INTEGER_BIT | _QUIET_BIT, 65535)
        return f80_load(slot)
    if exponent < 16351:  # |x| < 2**-32; the exact correction is < half an ulp.
        if sig != 0:
            _tiny_odd_angle(slot, sig, tag, 1)
        return f80_load(slot)
    return f80_asin(value)


@c_abi_typed_export("atanl", "f80", ("f80",))
def pcc_atanl(value: float) -> float:
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    if exponent == 32767 and sig != _INTEGER_BIT:
        _write(slot, _quiet_nan(sig), tag)
        return f80_load(slot)
    if exponent < 16351:
        if sig != 0:
            _tiny_odd_angle(slot, sig, tag, 0)
        return f80_load(slot)
    return f80_atan(value)


@c_abi_typed_export("pcc_x87_log_impl", "f80", ("f80", "i64"))
def _log_impl(value: float, base_two: i64) -> float:
    slot = stack_alloc(16)
    f80_store(slot, value)
    sig: i64 = load_i64(slot, 0)
    tag: i64 = _tag(slot)
    exponent: i64 = tag & 32767
    if exponent == 32767 and sig != _INTEGER_BIT:
        _write(slot, _quiet_nan(sig), tag)
    elif exponent == 0 and sig == 0:
        pcc_errno_set(34)
        x86_fenv_raise(4)
        _write(slot, _INTEGER_BIT, 65535)
    elif tag >= 32768:
        pcc_errno_set(_ERRNO_DOMAIN)
        x86_fenv_raise(1)
        _write(slot, _INTEGER_BIT | _QUIET_BIT, 65535)
    elif tag == 16383 and sig == _INTEGER_BIT:
        _write(slot, 0, 0)
    elif exponent != 32767:
        if base_two != 0:
            return f80_log2(value)
        return f80_log(value)
    return f80_load(slot)


@c_abi_typed_export("logl", "f80", ("f80",))
def pcc_logl(value: float) -> float:
    return _log_impl(value, 0)


@c_abi_typed_export("log2l", "f80", ("f80",))
def pcc_log2l(value: float) -> float:
    return _log_impl(value, 1)


@c_abi_typed_export("rintl", "f80", ("f80",))
def pcc_rintl(value: float) -> float:
    return f80_rint(value)
