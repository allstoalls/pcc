"""C locale and process interfaces used by Linux and Windows.

Darwin has its own process identity and installed locale services.
"""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, extern
from pcc.unsafe import (
    cstr, define_global_null_ptr_array, global_addr, load_i8, null,
    ptr_is_null, store_i8, store_ptr, target_platform_machine, target_sys_platform,
)

__pcc_freestanding__ = True

pcc_platform_getpid = extern("pcc_platform_getpid", (), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
define_global_null_ptr_array("pcc_c_locale_conventions", 12)


@c_abi_typed_export("getpid", "i32", ())
def getpid_c() -> i64:
    return pcc_platform_getpid()


@c_abi_typed_export("strcoll", "i32", ("ptr", "ptr"))
def strcoll(left: c_ptr, right: c_ptr) -> i64:
    return strcmp(left, right)


@c_abi_typed_export("setlocale", "ptr", ("i32", "ptr"))
def setlocale(category: i64, name: c_ptr) -> c_ptr:
    if (ptr_is_null(name) or load_i8(name, 0) == 0 or strcmp(name, cstr("C")) == 0
            or strcmp(name, cstr("POSIX")) == 0):
        return cstr("C")
    return null()


@c_abi_typed_export("localeconv", "ptr", ())
def localeconv() -> c_ptr:
    # Every call stores the same values, so concurrent calls agree.
    conventions = global_addr("pcc_c_locale_conventions")
    store_ptr(conventions, 0, cstr("."))
    offset: i64 = 8
    while offset < 80:
        store_ptr(conventions, offset, cstr(""))
        offset = offset + 8
    # CHAR_MAX means "not available"; plain char is unsigned on arm64 Linux.
    unavailable: i64 = 127
    if load_i8(target_sys_platform(), 0) == 108 and load_i8(target_platform_machine(), 0) == 97:
        unavailable = 255
    while offset < 94:
        store_i8(conventions, offset, unavailable)
        offset = offset + 1
    return conventions
