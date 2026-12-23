"""Standard C functions a Windows program expects from its C library.

Other targets take these from libc. The locale is fixed to "C": every
classification covers ASCII, and other characters map to themselves.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_double, c_int64, c_ptr, c_void, extern,
)
from pcc.unsafe import f32_copysign, f32_floor, f32_narrow, f32_sqrt, f32_widen

__pcc_freestanding__ = True

pcc_errno_location = extern("pcc_errno_location", (), c_ptr)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_platform_setenv = extern("pcc_platform_setenv", (c_ptr, c_ptr, c_int64), c_int64)
pcc_platform_unsetenv = extern("pcc_platform_unsetenv", (c_ptr,), c_int64)
ceil = extern("ceil", (c_double,), c_double)
fabs = extern("fabs", (c_double,), c_double)
trunc = extern("trunc", (c_double,), c_double)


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


@c_abi_typed_export("setenv", "i32", ("ptr", "ptr", "i32"))
def setenv_c(name: c_ptr, value: c_ptr, overwrite: i64) -> i64:
    return pcc_platform_setenv(name, value, overwrite)


@c_abi_typed_export("unsetenv", "i32", ("ptr",))
def unsetenv_c(name: c_ptr) -> i64:
    return pcc_platform_unsetenv(name)


@c_abi_export("round")
def round_c(value: float) -> float:
    # Halfway cases go away from zero. Both operands of the difference are
    # exact, and trunc keeps the sign of a zero result.
    whole: float = trunc(value)
    if value - whole >= 0.5:
        return whole + 1.0
    if whole - value >= 0.5:
        return whole - 1.0
    return whole


@c_abi_typed_export("roundf", "f32", ("f32",))
def roundf_c(value: float) -> float:
    return f32_narrow(round_c(f32_widen(value)))


@c_abi_typed_export("truncf", "f32", ("f32",))
def truncf(value: float) -> float:
    return f32_narrow(trunc(f32_widen(value)))


@c_abi_typed_export("floorf", "f32", ("f32",))
def floorf(value: float) -> float:
    return f32_floor(value)


@c_abi_typed_export("ceilf", "f32", ("f32",))
def ceilf(value: float) -> float:
    return f32_narrow(ceil(f32_widen(value)))


@c_abi_typed_export("fabsf", "f32", ("f32",))
def fabsf(value: float) -> float:
    return f32_narrow(fabs(f32_widen(value)))


@c_abi_typed_export("copysignf", "f32", ("f32", "f32"))
def copysignf(magnitude: float, sign: float) -> float:
    return f32_copysign(magnitude, sign)


@c_abi_typed_export("sqrtf", "f32", ("f32",))
def sqrtf(value: float) -> float:
    return f32_sqrt(value)


@c_abi_typed_export("isdigit", "i32", ("i32",))
def isdigit(value: i64) -> i64:
    return 1 if value >= 48 and value <= 57 else 0


@c_abi_typed_export("isupper", "i32", ("i32",))
def isupper(value: i64) -> i64:
    return 1 if value >= 65 and value <= 90 else 0


@c_abi_typed_export("islower", "i32", ("i32",))
def islower(value: i64) -> i64:
    return 1 if value >= 97 and value <= 122 else 0


@c_abi_typed_export("isalpha", "i32", ("i32",))
def isalpha(value: i64) -> i64:
    return isupper(value) | islower(value)


@c_abi_typed_export("isalnum", "i32", ("i32",))
def isalnum(value: i64) -> i64:
    return isalpha(value) | isdigit(value)


@c_abi_typed_export("isxdigit", "i32", ("i32",))
def isxdigit(value: i64) -> i64:
    if value >= 97 and value <= 102 or value >= 65 and value <= 70:
        return 1
    return isdigit(value)


@c_abi_typed_export("isblank", "i32", ("i32",))
def isblank(value: i64) -> i64:
    return 1 if value == 32 or value == 9 else 0


@c_abi_typed_export("isspace", "i32", ("i32",))
def isspace(value: i64) -> i64:
    return 1 if value == 32 or value >= 9 and value <= 13 else 0


@c_abi_typed_export("isprint", "i32", ("i32",))
def isprint(value: i64) -> i64:
    return 1 if value >= 32 and value <= 126 else 0


@c_abi_typed_export("isgraph", "i32", ("i32",))
def isgraph(value: i64) -> i64:
    return 1 if value >= 33 and value <= 126 else 0


@c_abi_typed_export("ispunct", "i32", ("i32",))
def ispunct(value: i64) -> i64:
    if isalnum(value) != 0:
        return 0
    return isgraph(value)


@c_abi_typed_export("iscntrl", "i32", ("i32",))
def iscntrl(value: i64) -> i64:
    return 1 if value >= 0 and value < 32 or value == 127 else 0


@c_abi_typed_export("tolower", "i32", ("i32",))
def tolower(value: i64) -> i64:
    return value + 32 if value >= 65 and value <= 90 else value


@c_abi_typed_export("iswdigit", "i32", ("i32",))
def iswdigit(value: i64) -> i64:
    return isdigit(value)


@c_abi_typed_export("iswupper", "i32", ("i32",))
def iswupper(value: i64) -> i64:
    return isupper(value)


@c_abi_typed_export("iswlower", "i32", ("i32",))
def iswlower(value: i64) -> i64:
    return islower(value)


@c_abi_typed_export("iswalpha", "i32", ("i32",))
def iswalpha(value: i64) -> i64:
    return isalpha(value)


@c_abi_typed_export("iswalnum", "i32", ("i32",))
def iswalnum(value: i64) -> i64:
    return isalnum(value)


@c_abi_typed_export("iswspace", "i32", ("i32",))
def iswspace(value: i64) -> i64:
    return isspace(value)


@c_abi_typed_export("iswprint", "i32", ("i32",))
def iswprint(value: i64) -> i64:
    return isprint(value)


@c_abi_typed_export("iswgraph", "i32", ("i32",))
def iswgraph(value: i64) -> i64:
    return isgraph(value)


@c_abi_typed_export("iswcntrl", "i32", ("i32",))
def iswcntrl(value: i64) -> i64:
    return iscntrl(value)


@c_abi_typed_export("towlower", "i32", ("i32",))
def towlower(value: i64) -> i64:
    return tolower(value)


@c_abi_typed_export("towupper", "i32", ("i32",))
def towupper(value: i64) -> i64:
    return value - 32 if islower(value) != 0 else value


@c_abi_typed_export("wcwidth", "i32", ("i32",))
def wcwidth(value: i64) -> i64:
    if value == 0:
        return 0
    return 1 if isprint(value) != 0 else -1
