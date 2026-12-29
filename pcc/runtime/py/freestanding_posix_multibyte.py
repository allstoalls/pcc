"""Single-byte conversion in the C locale on targets with 32-bit wchar_t."""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import load_i8, load_i32, null, ptr_is_null, store_i32

__pcc_freestanding__ = True


@c_abi_typed_export("mbrtowc", "i64", ("ptr", "ptr", "u64", "ptr"))
def mbrtowc_c(output: c_ptr, text: c_ptr, size: i64, state: c_ptr) -> i64:
    # setlocale offers the C locale alone, where every byte is a character.
    if ptr_is_null(text):
        return 0
    if size == 0:
        return -2
    value: i64 = load_i8(text, 0) & 255
    if not ptr_is_null(output):
        store_i32(output, 0, value)
    return 1 if value != 0 else 0


@c_abi_typed_export("mbrlen", "i64", ("ptr", "u64", "ptr"))
def mbrlen_c(text: c_ptr, size: i64, state: c_ptr) -> i64:
    return mbrtowc_c(null(), text, size, state)


@c_abi_typed_export("mbstowcs", "u64", ("ptr", "ptr", "u64"))
def mbstowcs_c(output: c_ptr, text: c_ptr, limit: i64) -> i64:
    count: i64 = 0
    while ptr_is_null(output) or count < limit or limit < 0:
        value: i64 = load_i8(text, count) & 255
        if not ptr_is_null(output):
            store_i32(output, count * 4, value)
        if value == 0:
            break
        count += 1
    return count


@c_abi_typed_export("wcscoll", "i32", ("ptr", "ptr"))
def wcscoll_c(left: c_ptr, right: c_ptr) -> i64:
    offset: i64 = 0
    while True:
        a: i64 = load_i32(left, offset)
        b: i64 = load_i32(right, offset)
        if a != b or a == 0:
            return a - b
        offset += 4


@c_abi_typed_export("wcsxfrm", "u64", ("ptr", "ptr", "u64"))
def wcsxfrm_c(output: c_ptr, text: c_ptr, limit: i64) -> i64:
    count: i64 = 0
    while True:
        value: i64 = load_i32(text, count * 4)
        if count < limit or limit < 0:
            store_i32(output, count * 4, value)
        if value == 0:
            return count
        count += 1
