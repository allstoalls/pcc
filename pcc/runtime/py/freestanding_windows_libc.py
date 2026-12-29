"""Standard C functions only a Windows program needs from the runtime.

Those shared with Linux are in freestanding_libc_common.py.
"""

from pcc import i64
from pcc.extern import (
    c_abi_typed_export, c_int, c_int32, c_int64, c_long, c_ptr, c_void, extern,
)
from pcc.unsafe import (
    define_global_null_ptr_array, f32_copysign, f32_floor, f32_sqrt, free, global_addr, load_i8, memcpy,
    null, ptr_add, ptr_is_null, stack_alloc, store_i8, strlen,
)

__pcc_freestanding__ = True

pcc_errno_location = extern("pcc_errno_location", (), c_ptr)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
GetTempPathW = extern("GetTempPathW", (c_int, c_ptr), c_int)
GetFileAttributesW = extern("GetFileAttributesW", (c_ptr,), c_int)
utf16 = extern("pcc_win_utf16", (c_ptr,), c_ptr)
utf8 = extern("pcc_win_utf8", (c_ptr,), c_ptr)
random_bytes_into = extern("arc4random_buf", (c_ptr, c_int64), c_void)
pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)
strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_long)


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


define_global_null_ptr_array("pcc_win_tmpnam_storage", 33)


@c_abi_typed_export("tmpnam", "ptr", ("ptr",))
def tmpnam_c(output: c_ptr) -> c_ptr:
    """The name of no file in the directory for temporary files. As the C
    standard has it, nothing keeps another program from taking the name."""
    wide = stack_alloc(524)
    length: i64 = GetTempPathW(261, wide)
    if length <= 0 or length > 261:
        pcc_errno_set(2)
        return null()
    directory = utf8(wide)
    if ptr_is_null(directory):
        pcc_errno_set(12)
        return null()
    size: i64 = strlen(directory)
    if size + 15 > 260:  # L_tmpnam
        free(directory)
        pcc_errno_set(34)
        return null()
    candidate = stack_alloc(264)
    memcpy(candidate, directory, size)
    free(directory)
    store_i8(candidate, size, 112)
    noise = stack_alloc(16)
    attempt: i64 = 0
    while attempt < 100:
        random_bytes_into(noise, 13)
        index: i64 = 0
        while index < 13:
            digit: i64 = load_i8(noise, index) & 31
            store_i8(candidate, size + 1 + index, 97 + digit if digit < 26 else 24 + digit)
            index = index + 1
        store_i8(candidate, size + 14, 0)
        name = utf16(candidate)
        if ptr_is_null(name):
            pcc_errno_set(12)
            return null()
        attributes: i64 = GetFileAttributesW(name)
        free(name)
        if attributes == -1:
            if ptr_is_null(output):
                output = global_addr("pcc_win_tmpnam_storage")
            memcpy(output, candidate, size + 15)
            return output
        attempt = attempt + 1
    pcc_errno_set(17)
    return null()
