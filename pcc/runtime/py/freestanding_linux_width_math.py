"""Owned Linux x86-64 libm operations at the binary32 and x87 widths."""
from pcc.extern import c_abi_typed_export, c_int32, c_void, extern
from pcc.unsafe import f32_copysign, f32_floor, f32_sqrt, f80_sqrt, raw_float_is_negative

__pcc_freestanding__ = True

pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


@c_abi_typed_export("copysignf", "f32", ("f32", "f32"))
def pcc_copysignf(magnitude: float, sign: float) -> float:
    return f32_copysign(magnitude, sign)


@c_abi_typed_export("floorf", "f32", ("f32",))
def pcc_floorf(value: float) -> float:
    return f32_floor(value)


@c_abi_typed_export("sqrtf", "f32", ("f32",))
def pcc_sqrtf(value: float) -> float:
    if raw_float_is_negative(value):
        pcc_errno_set(33)  # EDOM; the hardware sqrt reports FE_INVALID.
    return f32_sqrt(value)


@c_abi_typed_export("sqrtl", "f80", ("f80",))
def pcc_sqrtl(value: float) -> float:
    if raw_float_is_negative(value):
        pcc_errno_set(33)
    return f80_sqrt(value)
