"""Darwin LP64 scalar interfaces over the PCC runtime and the process clock."""
from pcc import i64
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_long, c_ptr, extern
from pcc.unsafe import clock_gettime, cstr, load_i64, null, stack_alloc, unsigned_div_i64

__pcc_freestanding__ = True

strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_long)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)


@c_abi_typed_export("getenv", "ptr", ("ptr",))
def getenv_c(name: c_ptr) -> c_ptr:
    return pcc_platform_getenv(name)


@c_abi_typed_export("atol", "i64", ("ptr",))
def atol_c(text: c_ptr) -> i64:
    return strtol(text, null(), 10)


@c_abi_typed_export("labs", "i64", ("i64",))
def labs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_typed_export("clock", "i64", ())
def clock_c() -> i64:
    # Darwin CLOCK_PROCESS_CPUTIME_ID, measured in microseconds by clock().
    value = stack_alloc(16)
    if clock_gettime(2, value) != 0:
        return -1
    return load_i64(value, 0) * 1000000 + unsigned_div_i64(load_i64(value, 8), 1000)


time_word = extern("pcc_time_format_word", (c_int64, c_int64, c_int64), c_ptr)


@c_abi_typed_export("nl_langinfo", "ptr", ("i32",))
def nl_langinfo_c(item: i64) -> c_ptr:
    """Darwin nl_item numbers for the freestanding C locale."""
    if item == 0:
        return cstr("US-ASCII")
    if item == 1:
        return cstr("%a %b %e %H:%M:%S %Y")
    if item == 2:
        return cstr("%m/%d/%y")
    if item == 3:
        return cstr("%H:%M:%S")
    if item == 4:
        return cstr("%I:%M:%S %p")
    if item == 5:
        return cstr("AM")
    if item == 6:
        return cstr("PM")
    if item >= 7 and item < 14:
        return time_word(item - 7, 0, 1)
    if item >= 14 and item < 21:
        return time_word(item - 14, 0, 0)
    if item >= 21 and item < 33:
        return time_word(item - 21, 1, 1)
    if item >= 33 and item < 45:
        return time_word(item - 33, 1, 0)
    if item == 50:
        return cstr(".")
    if item == 52:
        return cstr("^[yY]")
    if item == 53:
        return cstr("^[nN]")
    return cstr("")
