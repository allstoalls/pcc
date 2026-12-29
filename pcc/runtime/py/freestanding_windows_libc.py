"""Standard C functions only a Windows program needs from the runtime.

Those shared with Linux are in freestanding_libc_common.py, and those shared
with wasm64 in freestanding_c_library.py.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_int, c_int32, c_int64, c_long, c_ptr, c_void, extern,
)
from pcc.unsafe import (
    cstr, define_global_i64_array, define_global_null_ptr_array, f32_copysign, f32_floor, f32_sqrt, free,
    global_addr, load_i32, load_i64, load_i8, load_ptr, malloc, memcpy, null, ptr_add, ptr_is_null,
    stack_alloc, store_i32, store_i64, store_i8, store_ptr, strlen,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

pcc_errno_location = extern("pcc_errno_location", (), c_ptr)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
GetTempPathW = extern("GetTempPathW", (c_int, c_ptr), c_int)
GetFileAttributesW = extern("GetFileAttributesW", (c_ptr,), c_int)
utf16 = extern("pcc_win_utf16", (c_ptr,), c_ptr)
utf8 = extern("pcc_win_utf8", (c_ptr,), c_ptr)
strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_long)
set_errno = extern("pcc_errno_set", (c_int32,), c_void)
errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
errno_message = extern("pcc_errno_windows_message", (c_int64,), c_ptr)
fileno = extern("fileno", (c_ptr,), c_int32)
isatty = extern("isatty", (c_int64,), c_int64)
localtime_r = extern("localtime_r", (c_ptr, c_ptr), c_ptr)
platform_read = extern("pcc_win_read", (c_int64, c_ptr, c_int64), c_int64)
platform_write = extern("pcc_win_write", (c_int64, c_ptr, c_int64), c_int64)
platform_close = extern("pcc_win_close", (c_int64,), c_int64)
platform_access = extern("pcc_win_access", (c_ptr, c_int64), c_int64)
platform_unlink = extern("pcc_win_unlinkat", (c_ptr, c_int64), c_int64)
platform_rename = extern("pcc_win_rename_path", (c_ptr, c_ptr, c_int64), c_int64)
platform_mkdir = extern("pcc_win_mkdir", (c_ptr, c_int64), c_int64)
platform_chdir = extern("pcc_win_change_directory", (c_ptr,), c_int64)
platform_open = extern("pcc_win_open_file_flags", (c_ptr, c_int64, c_int64, c_int64), c_int64)
platform_clock = extern("pcc_win_clock_gettime", (c_int64, c_ptr), c_int64)
platform_sleep = extern("pcc_win_nanosleep", (c_ptr, c_ptr), c_int64)
duplicate = extern("pcc_windows_descriptor_duplicate", (c_int64,), c_int64)
fdopen = extern("pcc_stdio_fdopen", (c_int64, c_ptr, c_int64, c_int64), c_ptr)
random_bytes = extern("arc4random_buf", (c_ptr, c_int64), c_void)
spawn_command = extern("pcc_windows_process_spawn_with_command",
                       (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
cpu_count = extern("pcc_platform_cpu_count", (), c_int64)
wait_process = extern("pcc_win_waitpid", (c_int64, c_ptr, c_int64), c_int64)

define_global_i64_array("pcc_windows_calendar", 0, 0, 0, 0, 0, 0, 0)
define_global_null_ptr_array("pcc_win_tmpnam_storage", 33)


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


@c_abi_export("pcc_windows_c_status")
def status(result: i64) -> i64:
    """A system function's result as C reports it."""
    if result < 0:
        set_errno(0 - result)
        return -1
    return result


@c_abi_typed_export("__acrt_iob_func", "ptr", ("u32",))
def standard_stream(index: i64) -> c_ptr:
    """stdin, stdout or stderr by its number."""
    if index == 0:
        return load_ptr(global_addr("stdin"), 0)
    return load_ptr(global_addr("stdout"), 0) if index == 1 else load_ptr(global_addr("stderr"), 0)


@c_abi_typed_export("_fileno", "i32", ("ptr",))
def descriptor_of(stream: c_ptr) -> i64:
    return fileno(stream)


@c_abi_typed_export("_isatty", "i32", ("i32",))
def is_terminal(descriptor: i64) -> i64:
    return isatty(descriptor)


@c_abi_typed_export("strerror", "ptr", ("i32",))
def strerror(number: i64) -> c_ptr:
    # errno has the runtime's numbers in C; the texts go by those of Windows.
    return errno_message(errno_public(number))


@c_abi_export("localtime")
def localtime(clock: c_ptr) -> c_ptr:
    return localtime_r(clock, global_addr("pcc_windows_calendar"))


# Clocks. A timespec is a time_t of 64 bits and a long of 32, then padding.


@c_abi_typed_export("clock_gettime", "i32", ("i32", "ptr"))
def clock_gettime(clock: i64, output: c_ptr) -> i64:
    return status(platform_clock(clock, output))


@c_abi_typed_export("clock_getres", "i32", ("i32", "ptr"))
def clock_getres(clock: i64, output: c_ptr) -> i64:
    if clock < 0 or clock > 3:
        return status(-22)
    if not ptr_is_null(output):
        store_i64(output, 0, 0)
        store_i64(output, 8, 100)
    return 0


@c_abi_typed_export("nanosleep", "i32", ("ptr", "ptr"))
def nanosleep(duration: c_ptr, remaining: c_ptr) -> i64:
    exact = stack_alloc(16)
    store_i64(exact, 0, load_i64(duration, 0))
    store_i64(exact, 8, load_i32(duration, 8))
    return status(platform_sleep(exact, remaining))


@c_abi_typed_export("gettimeofday", "i32", ("ptr", "ptr"))
def gettimeofday(output: c_ptr, zone: c_ptr) -> i64:
    now = stack_alloc(16)
    result: i64 = status(platform_clock(0, now))
    if result == 0:
        store_i64(output, 0, load_i64(now, 0))
        store_i32(output, 8, load_i64(now, 8) // 1000)
    return result


# Files


@c_abi_typed_export("rename", "i32", ("ptr", "ptr"))
def rename(source: c_ptr, target: c_ptr) -> i64:
    # As POSIX and the other targets do, over a file that is there.
    return status(platform_rename(source, target, 1))


@c_abi_typed_export("unlink", "i32", ("ptr",))
def unlink(path: c_ptr) -> i64:
    return status(platform_unlink(path, 0))


@c_abi_typed_export("rmdir", "i32", ("ptr",))
def rmdir(path: c_ptr) -> i64:
    return status(platform_unlink(path, 1))


@c_abi_typed_export("access", "i32", ("ptr", "i32"))
def access(path: c_ptr, mode: i64) -> i64:
    return status(platform_access(path, mode))


@c_abi_typed_export("chdir", "i32", ("ptr",))
def chdir(path: c_ptr) -> i64:
    return status(platform_chdir(path))


@c_abi_typed_export("read", "i64", ("i32", "ptr", "u64"))
def read(descriptor: i64, buffer: c_ptr, size: i64) -> i64:
    return status(platform_read(descriptor, buffer, size))


@c_abi_typed_export("write", "i64", ("i32", "ptr", "u64"))
def write(descriptor: i64, buffer: c_ptr, size: i64) -> i64:
    return status(platform_write(descriptor, buffer, size))


@c_abi_typed_export("close", "i32", ("i32",))
def close(descriptor: i64) -> i64:
    return status(platform_close(descriptor))


@c_abi_typed_export("dup", "i32", ("i32",))
def dup(descriptor: i64) -> i64:
    return status(duplicate(descriptor))


@c_abi_typed_export("getentropy", "i32", ("ptr", "i64"))
def getentropy(target: c_ptr, size: i64) -> i64:
    if size > 256:
        return status(-5)
    random_bytes(target, size)
    return 0


@c_abi_export("pcc_c_create_exclusive")
def create_exclusive(name: c_ptr, directory: i64) -> i64:
    """A new directory, or the descriptor of a new file."""
    if directory != 0:
        return platform_mkdir(name, 448)
    return platform_open(name, 1282, 384, 0)  # _O_RDWR | _O_CREAT | _O_EXCL


@c_abi_export("pcc_windows_c_temporary_name")
def temporary_name(output: c_ptr, capacity: i64) -> i64:
    """Write a new name in the directory for temporary files; -1 with errno
    set when there is none or the name does not fit."""
    wide = stack_alloc(524)
    length: i64 = GetTempPathW(261, wide)
    if length <= 0 or length > 261:
        return status(-2)
    directory = utf8(wide)
    if ptr_is_null(directory):
        return status(-12)
    size: i64 = strlen(directory)
    if size + 21 > capacity:
        free(directory)
        return status(-34)
    memcpy(output, directory, size)
    free(directory)
    memcpy(ptr_add(output, size), cstr("pcc-"), 4)
    random_bytes(ptr_add(output, size + 4), 16)
    index: i64 = size + 4
    while index < size + 20:
        store_i8(output, index, 97 + (load_i8(output, index) & 15))
        index = index + 1
    store_i8(output, size + 20, 0)
    return 0


@c_abi_export("tmpfile")
def tmpfile() -> c_ptr:
    """A stream over a new file that goes away when it closes."""
    name = stack_alloc(1032)
    if temporary_name(name, 1032) != 0:
        return null()
    # _O_RDWR | _O_CREAT | _O_EXCL | _O_TEMPORARY
    descriptor: i64 = status(platform_open(name, 1346, 384, 0))
    if descriptor < 0:
        return null()
    stream = fdopen(descriptor, cstr("w+"), 1, -1)
    if ptr_is_null(stream):
        platform_close(descriptor)
    return stream


@c_abi_typed_export("tmpnam", "ptr", ("ptr",))
def tmpnam(output: c_ptr) -> c_ptr:
    """The name of no file in the directory for temporary files. As the C
    standard has it, nothing keeps another program from taking the name."""
    candidate = stack_alloc(264)
    attempt: i64 = 0
    while attempt < 100:
        if temporary_name(candidate, 260) != 0:  # L_tmpnam
            return null()
        name = utf16(candidate)
        if ptr_is_null(name):
            set_errno(12)
            return null()
        attributes: i64 = GetFileAttributesW(name)
        free(name)
        if attributes == -1:
            if ptr_is_null(output):
                output = global_addr("pcc_win_tmpnam_storage")
            memcpy(output, candidate, strlen(candidate) + 1)
            return output
        attempt = attempt + 1
    set_errno(17)
    return null()


@c_abi_typed_export("system", "i32", ("ptr",))
def system(command: c_ptr) -> i64:
    if ptr_is_null(command):
        return 1
    shell = pcc_platform_getenv(cstr("ComSpec"))
    if ptr_is_null(shell):
        return status(-2)
    size: i64 = strlen(command)
    line = malloc(strlen(shell) + size + 16)
    if ptr_is_null(line):
        return status(-12)
    store_i8(line, 0, 34)
    memcpy(ptr_add(line, 1), shell, strlen(shell))
    at: i64 = strlen(shell) + 1
    memcpy(ptr_add(line, at), cstr("\" /d /c \""), 10)
    at = at + 10
    memcpy(ptr_add(line, at), command, size)
    store_i8(line, at + size, 34)
    store_i8(line, at + size + 1, 0)
    argv = stack_alloc(16)
    store_ptr(argv, 0, shell)
    store_ptr(argv, 8, null())
    child: i64 = spawn_command(shell, argv, null(), null(), null(), null(), null(), line)
    free(line)
    if child < 0:
        return status(child)
    result = stack_alloc(8)
    store_i64(result, 0, 0)
    waited: i64 = wait_process(child, result, 0)
    if waited < 0:
        return status(waited)
    return load_i32(result, 0)


@c_abi_typed_export("sysconf", "i32", ("i32",))
def sysconf(name: i64) -> i64:
    # The numbers of Linux: _SC_PAGESIZE, _SC_NPROCESSORS_CONF and _SC_NPROCESSORS_ONLN.
    if name == 30:
        return 4096
    if name == 83 or name == 84:
        return cpu_count()
    return status(-22)
