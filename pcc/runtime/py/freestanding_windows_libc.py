"""Standard C functions only a Windows program needs from the runtime.

Those shared with Linux are in freestanding_libc_common.py.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern,
)
from pcc.unsafe import f32_copysign, f32_floor, f32_sqrt, null

__pcc_freestanding__ = True

pcc_errno_location = extern("pcc_errno_location", (), c_ptr)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_int64)


@c_abi_export("abort")
def abort_c() -> None:
    pcc_platform_abort()


@c_abi_typed_export("_errno", "ptr", ())
def errno_location_c() -> c_ptr:
    # The accessor behind <errno.h>; the cell is the runtime's own.
    return pcc_errno_location()


@c_abi_typed_export("getenv", "ptr", ("ptr",))
def getenv_c(name: c_ptr) -> c_ptr:
    # Shared with the Python runtime, including its later changes.
    return pcc_platform_getenv(name)


# long is 32 bits wide here.
@c_abi_typed_export("atol", "i32", ("ptr",))
def atol_c(text: c_ptr) -> i64:
    return strtol(text, null(), 10)


@c_abi_typed_export("labs", "i32", ("i32",))
def labs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_typed_export("floorf", "f32", ("f32",))
def floorf(value: float) -> float:
    return f32_floor(value)


@c_abi_typed_export("copysignf", "f32", ("f32", "f32"))
def copysignf(magnitude: float, sign: float) -> float:
    return f32_copysign(magnitude, sign)


@c_abi_typed_export("sqrtf", "f32", ("f32",))
def sqrtf(value: float) -> float:
    return f32_sqrt(value)
