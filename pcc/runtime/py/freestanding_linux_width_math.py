"""Owned Linux x86-64 libm operations at the x87 width."""
from pcc.extern import c_abi_typed_export, c_int32, c_void, extern
from pcc.unsafe import f80_sqrt, raw_float_is_negative

__pcc_freestanding__ = True

pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


@c_abi_typed_export("sqrtl", "f80", ("f80",))
def pcc_sqrtl(value: float) -> float:
    if raw_float_is_negative(value):
        pcc_errno_set(33)
    return f80_sqrt(value)
