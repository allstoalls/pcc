"""Owned complex components and double-complex math (Linux x64/ARM64)."""

from pcc.extern import c_abi_typed_export, c_abi_export, extern, c_double, c_int32, c_int64, c_ptr, c_void
from pcc import i64
from pcc.unsafe import (f32_pair_first, f32_pair_second, f64_pair_first, f64_pair_second, f64_pair_make,
                        f64_bits, stack_alloc, store_i64, load_f64)

__pcc_freestanding__ = True


@c_abi_typed_export("crealf", "f32", ("{f32,f32}",))
def pcc_crealf(value: complex) -> float:
    return f32_pair_first(value)


@c_abi_typed_export("cimagf", "f32", ("{f32,f32}",))
def pcc_cimagf(value: complex) -> float:
    return f32_pair_second(value)


@c_abi_typed_export("creal", "f64", ("{f64,f64}",))
def pcc_creal(value: complex) -> float:
    return f64_pair_first(value)


@c_abi_typed_export("cimag", "f64", ("{f64,f64}",))
def pcc_cimag(value: complex) -> float:
    return f64_pair_second(value)


@c_abi_typed_export("conj", "{f64,f64}", ("{f64,f64}",))
def pcc_conj(value: complex) -> complex:
    # C conjugation changes the imaginary sign, including signed zero
    # and NaN payloads, without an FP arithmetic side effect.
    bits: i64 = f64_bits(f64_pair_second(value)) ^ -9223372036854775808
    slot = stack_alloc(8)
    store_i64(slot, 0, bits)
    return f64_pair_make(f64_pair_first(value), load_f64(slot, 0))


# Exact owned sibling boundaries; neither can bind a public system libm.
numeric_hyperbolic_into = extern("pcc_numeric_complex_hyperbolic_into", (c_double,c_double,c_int64,c_ptr), c_void)
numeric_tanh_into = extern("pcc_numeric_complex_tanh_into", (c_double,c_double,c_ptr), c_void)
errno_get = extern("pcc_errno_get", (), c_int32)
errno_set = extern("pcc_errno_set", (c_int32,), c_void)

@c_abi_export("pcc_linux_complex_value_from_bits")
def _from_bits(bits: i64) -> float:
    slot = stack_alloc(8)
    store_i64(slot, 0, bits)
    return load_f64(slot, 0)



@c_abi_export("pcc_linux_complex_neg")
def _neg(value: float) -> float:
    return _from_bits(f64_bits(value) ^ -9223372036854775808)



@c_abi_typed_export("csinh", "{f64,f64}", ("{f64,f64}",))
def pcc_csinh(value: complex) -> complex:
    saved: i64 = errno_get()
    out = stack_alloc(16)
    numeric_hyperbolic_into(f64_pair_first(value), f64_pair_second(value), 0, out)
    errno_set(saved)
    return f64_pair_make(load_f64(out, 0), load_f64(out, 8))



@c_abi_typed_export("ccosh", "{f64,f64}", ("{f64,f64}",))
def pcc_ccosh(value: complex) -> complex:
    saved: i64 = errno_get()
    out = stack_alloc(16)
    numeric_hyperbolic_into(f64_pair_first(value), f64_pair_second(value), 1, out)
    errno_set(saved)
    return f64_pair_make(load_f64(out, 0), load_f64(out, 8))



@c_abi_typed_export("csin", "{f64,f64}", ("{f64,f64}",))
def pcc_csin(value: complex) -> complex:
    saved: i64 = errno_get()
    # Swap the hyperbolic and trigonometric coordinates directly. Negating
    # a rounded negative overflow afterward would reverse directed rounding.
    out = stack_alloc(16)
    numeric_hyperbolic_into(f64_pair_second(value), f64_pair_first(value), 0, out)
    errno_set(saved)
    return f64_pair_make(load_f64(out, 8), load_f64(out, 0))



@c_abi_typed_export("ccos", "{f64,f64}", ("{f64,f64}",))
def pcc_ccos(value: complex) -> complex:
    saved: i64 = errno_get()
    out = stack_alloc(16)
    numeric_hyperbolic_into(_neg(f64_pair_second(value)), f64_pair_first(value), 1, out)
    errno_set(saved)
    return f64_pair_make(load_f64(out, 0), load_f64(out, 8))



@c_abi_typed_export("ctanh", "{f64,f64}", ("{f64,f64}",))
def pcc_ctanh(value: complex) -> complex:
    saved: i64 = errno_get()
    out = stack_alloc(16)
    numeric_tanh_into(f64_pair_first(value), f64_pair_second(value), out)
    errno_set(saved)
    return f64_pair_make(load_f64(out, 0), load_f64(out, 8))



@c_abi_typed_export("ctan", "{f64,f64}", ("{f64,f64}",))
def pcc_ctan(value: complex) -> complex:
    saved: i64 = errno_get()
    out = stack_alloc(16)
    numeric_tanh_into(f64_pair_second(value), f64_pair_first(value), out)
    errno_set(saved)
    return f64_pair_make(load_f64(out, 8), load_f64(out, 0))



