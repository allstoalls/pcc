"""Owned Windows directory streams and the names a directory can hold."""

from pcc import i64
from pcc.extern import c_abi_export, c_ptr, c_int, c_int32, c_int64, c_void, extern
from pcc.unsafe import (
    malloc, free, null, ptr_is_null, ptr_to_int, ptr_add, load_i8, load_i64, load_ptr, store_i8,
    store_i64, store_ptr,
)

__pcc_freestanding__ = True

FindFirstFileW = extern("FindFirstFileW", (c_ptr, c_ptr), c_ptr)
FindNextFileW = extern("FindNextFileW", (c_ptr, c_ptr), c_int)
FindClose = extern("FindClose", (c_ptr,), c_int)
GetLastError = extern("GetLastError", (), c_int)
GetFileAttributesW = extern("GetFileAttributesW", (c_ptr,), c_int)
utf16 = extern("pcc_win_utf16", (c_ptr,), c_ptr)
utf8 = extern("pcc_win_utf8", (c_ptr,), c_ptr)
error = extern("pcc_win_error", (), c_int64)
error_code = extern("pcc_win_error_code", (c_int64,), c_int64)
pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)


@c_abi_export("pcc_win_tempdir_component_valid")
def tempdir_component_valid(name: c_ptr, length: i64) -> i64:
    # A length-delimited UNICODE_STRING must name precisely one child. Never
    # permit a directory entry to turn RootDirectory into a path traversal.
    if length <= 0 or length > 65534 or length & 1:
        return 0
    if load_i8(name, 0) == 46 and load_i8(name, 1) == 0:
        if length == 2 or (length == 4 and load_i8(name, 2) == 46 and load_i8(name, 3) == 0):
            return 0
    offset: i64 = 0
    while offset < length:
        low: i64 = load_i8(name, offset) & 255
        high: i64 = load_i8(name, offset + 1) & 255
        if high == 0 and (low == 0 or low == 47 or low == 92 or low == 58):
            return 0
        offset = offset + 2
    return 1


@c_abi_export("pcc_win_tempdir_dos_leaf_valid")
def tempdir_dos_leaf_valid(name: c_ptr, length: i64) -> i64:
    # The public name uses the Win32 namespace. NT-only trailing-dot/space and
    # DOS device aliases must not create a different object behind that name.
    if load_i8(name, length - 1) == 0 and (load_i8(name, length - 2) == 46 or load_i8(name, length - 2) == 32):
        return 0
    value: i64 = 0
    count: i64 = 0
    offset: i64 = 0
    base: i64 = 1
    ascii_base: i64 = 1
    while offset < length:
        low: i64 = load_i8(name, offset) & 255
        high: i64 = load_i8(name, offset + 1) & 255
        if high == 0 and (low == 34 or low == 60 or low == 62 or low == 124 or low == 63 or low == 42 or low < 32):
            return 0
        if high == 0 and low == 46:
            base = 0
        if base:
            if high != 0:
                ascii_base = 0
            if low >= 97 and low <= 122:
                low = low - 32
            if count < 7:
                value = value * 256 + low
            count = count + 1
        offset = offset + 2
    if not ascii_base:
        return 1
    if count == 3 and (value == 4411214 or value == 5263950 or value == 4281688 or value == 5133644):
        return 0  # CON, PRN, AUX, NUL.
    if count == 4 and (value // 256 == 4411213 or value // 256 == 5001300):
        last: i64 = value & 255
        if last >= 49 and last <= 57 or last == 178 or last == 179 or last == 185:
            return 0  # COM/LPT, including the three DOS superscript digits.
    if count == 6 and value == 74007894904356 or count == 7 and value == 18946021196649508:
        return 0  # CONIN$, CONOUT$.
    return 1


@c_abi_export("pcc_win_directory_not_opened")
def directory_not_opened(value: i64) -> c_ptr:
    # A null stream leaves the reason in errno, as the other systems do.
    number: i64 = 0 - error_code(value)
    pcc_errno_set(number)
    return null()


@c_abi_export("pcc_win_directory_open")
def directory_open(path: c_ptr) -> c_ptr:
    check = utf16(path)
    if ptr_is_null(check):
        return directory_not_opened(123)  # ERROR_INVALID_NAME
    attributes: i64 = GetFileAttributesW(check)
    failure: i64 = GetLastError()
    free(check)
    if attributes == -1:
        return directory_not_opened(failure)
    if not (attributes & 16):
        return directory_not_opened(267)  # ERROR_DIRECTORY
    length: i64 = 0
    while load_i8(path, length) != 0:
        length = length + 1
    pattern = malloc(length + 3)
    stream = malloc(624)
    if ptr_is_null(pattern) or ptr_is_null(stream):
        free(pattern)
        free(stream)
        return directory_not_opened(8)  # ERROR_NOT_ENOUGH_MEMORY
    index: i64 = 0
    while index < length:
        store_i8(pattern, index, load_i8(path, index))
        index = index + 1
    if length and load_i8(pattern, length - 1) != 47 and load_i8(pattern, length - 1) != 92:
        store_i8(pattern, length, 92)
        length = length + 1
    store_i8(pattern, length, 42)
    store_i8(pattern, length + 1, 0)
    wide = utf16(pattern)
    free(pattern)
    if ptr_is_null(wide):
        free(stream)
        return directory_not_opened(8)
    handle = FindFirstFileW(wide, ptr_add(stream, 32))
    failure = GetLastError()
    free(wide)
    empty: i64 = 0
    if ptr_to_int(handle) == -1:
        if failure != 2:
            free(stream)
            return directory_not_opened(failure)
        empty = 1
    store_ptr(stream, 0, handle)
    store_i64(stream, 8, 2 if empty else 1)
    store_ptr(stream, 16, null())
    store_i64(stream, 24, 0)
    return stream


@c_abi_export("pcc_win_directory_next")
def directory_next(stream: c_ptr) -> c_ptr:
    if load_i64(stream, 8) == 2:
        return null()
    if load_i64(stream, 8) == 1:
        store_i64(stream, 8, 0)
    elif not FindNextFileW(load_ptr(stream, 0), ptr_add(stream, 32)):
        store_i64(stream, 24, 0 if GetLastError() == 18 else error())
        return null()
    previous = load_ptr(stream, 16)
    text = utf8(ptr_add(stream, 76))  # WIN32_FIND_DATAW.cFileName is byte 44.
    store_ptr(stream, 16, text)
    free(previous)
    if ptr_is_null(text):
        store_i64(stream, 24, -12)
    return text


@c_abi_export("pcc_win_directory_error")
def directory_error(stream: c_ptr) -> i64:
    return load_i64(stream, 24)


@c_abi_export("pcc_win_directory_close")
def directory_close(stream: c_ptr) -> i64:
    result: i64 = 0
    if ptr_to_int(load_ptr(stream, 0)) != -1:
        result = 0 if FindClose(load_ptr(stream, 0)) else error()
    free(load_ptr(stream, 16))
    free(stream)
    return result
