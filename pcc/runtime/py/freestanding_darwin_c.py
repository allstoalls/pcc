"""Darwin LP64 scalar interfaces over the PCC runtime and the process clock."""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_long, c_ptr, extern
from pcc.unsafe import (
    clock_gettime, cstr, global_addr, define_global_i64_array, load_i64, memcpy, null, ptr_is_null, ptr_to_int,
    stack_alloc, unsigned_div_i64,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_long)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
errno_message = extern("pcc_errno_darwin_c_locale_message", (c_int32,), c_ptr)
stream_of = extern("pcc_stdio_fdopen", (c_int32, c_ptr, c_int64, c_int64), c_ptr)
make_file = extern("mkstemp", (c_ptr,), c_int32)
close = extern("close", (c_int32,), c_int32)
posix_call = extern(
    "pcc_posix_call",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64
)
define_global_i64_array("pcc_darwin_c_name", 0, 0, 0, 0)


@c_abi_typed_export("getenv", "ptr", ("ptr",))
def getenv_c(name: c_ptr) -> c_ptr:
    return pcc_platform_getenv(name)


@c_abi_typed_export("atol", "i64", ("ptr",))
def atol_c(text: c_ptr) -> i64:
    return strtol(text, null(), 10)


@c_abi_typed_export("labs", "i64", ("i64",))
def labs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_typed_export("strerror", "ptr", ("i32",))
def strerror_c(value: i64) -> c_ptr:
    message = errno_message(value)
    return cstr("Unknown error") if ptr_is_null(message) else message


@c_abi_typed_export("fdopen", "ptr", ("i32", "ptr"))
def fdopen_c(descriptor: i64, mode: c_ptr) -> c_ptr:
    return stream_of(descriptor, mode, 1, -1)


@c_abi_export("pcc_c_create_exclusive")
def create_exclusive(name: c_ptr, directory: i64) -> i64:
    """A new directory, or the descriptor of a new file (O_RDWR | O_CREAT | O_EXCL)."""
    if directory != 0:
        return posix_call(258, -2, ptr_to_int(name), 448, 0, 0, 0)
    return posix_call(257, -2, ptr_to_int(name), 2562, 384, 0, 0)


@c_abi_export("tmpfile")
def tmpfile_c() -> c_ptr:
    """A stream over a new file that has no name and goes away when it closes."""
    name = stack_alloc(32)
    memcpy(name, cstr("/tmp/pcc-XXXXXX"), 16)
    descriptor: i64 = make_file(name)
    if descriptor < 0:
        return null()
    posix_call(263, -2, ptr_to_int(name), 0, 0, 0, 0)
    stream = stream_of(descriptor, cstr("w+"), 1, -1)
    if ptr_is_null(stream):
        close(descriptor)
    return stream


@c_abi_export("tmpnam")
def tmpnam_c(output: c_ptr) -> c_ptr:
    if ptr_is_null(output):
        output = global_addr("pcc_darwin_c_name")
    memcpy(output, cstr("/tmp/pcc-XXXXXX"), 16)
    descriptor: i64 = make_file(output)
    if descriptor < 0:
        return null()
    close(descriptor)
    posix_call(263, -2, ptr_to_int(output), 0, 0, 0, 0)
    return output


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
