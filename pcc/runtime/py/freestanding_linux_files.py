"""C file and identity calls of static Linux programs over kernel calls.

These are separate from freestanding_linux_libc.py so that a C program that
defines one of these names itself links that module without a duplicate.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern,
)
from pcc.unsafe import (
    close, cstr, define_global_i64_array, global_addr, load_i8, load_i64, memcpy, null, ptr_add, ptr_is_null, stack_alloc, store_i8,
    store_i64, strlen, syscall6, target_platform_machine,
)

__pcc_freestanding__ = True

pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)
pcc_stdio_fdopen = extern("pcc_stdio_fdopen", (c_int64, c_ptr, c_int64, c_int64), c_ptr)

# L_tmpnam is 20 in the owned Linux C headers. NULL uses static storage.
define_global_i64_array("pcc_linux_tmpnam_storage", 0, 0, 0)


@c_abi_export("pcc_linux_file_call_number")
def _number(x86_64: i64, aarch64: i64) -> i64:
    if load_i8(target_platform_machine(), 0) == 97:
        return aarch64
    return x86_64


@c_abi_export("pcc_linux_file_call_result")
def _result(result: i64) -> i64:
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


# Path calls use the *at forms with AT_FDCWD (-100): AArch64 has no others.
# struct stat has the kernel layout on both supported Linux ABIs.
@c_abi_typed_export("access", "i32", ("ptr", "i32"))
def access_c(path: c_ptr, mode: i64) -> i64:
    return _result(syscall6(_number(269, 48), -100, path, mode, 0, 0, 0))


@c_abi_typed_export("stat", "i32", ("ptr", "ptr"))
def stat_c(path: c_ptr, output: c_ptr) -> i64:
    return _result(syscall6(_number(262, 79), -100, path, output, 0, 0, 0))


@c_abi_typed_export("lstat", "i32", ("ptr", "ptr"))
def lstat_c(path: c_ptr, output: c_ptr) -> i64:
    # AT_SYMLINK_NOFOLLOW.
    return _result(syscall6(_number(262, 79), -100, path, output, 256, 0, 0))


@c_abi_typed_export("fstat", "i32", ("i32", "ptr"))
def fstat_c(fd: i64, output: c_ptr) -> i64:
    return _result(syscall6(_number(5, 80), fd, output, 0, 0, 0, 0))


@c_abi_typed_export("unlink", "i32", ("ptr",))
def unlink_c(path: c_ptr) -> i64:
    return _result(syscall6(_number(263, 35), -100, path, 0, 0, 0, 0))


@c_abi_typed_export("rmdir", "i32", ("ptr",))
def rmdir_c(path: c_ptr) -> i64:
    # AT_REMOVEDIR.
    return _result(syscall6(_number(263, 35), -100, path, 512, 0, 0, 0))


@c_abi_typed_export("readlink", "i64", ("ptr", "ptr", "u64"))
def readlink_c(path: c_ptr, buffer: c_ptr, size: i64) -> i64:
    return _result(syscall6(_number(267, 78), -100, path, buffer, size, 0, 0))


@c_abi_typed_export("fchmod", "i32", ("i32", "i32"))
def fchmod_c(fd: i64, mode: i64) -> i64:
    return _result(syscall6(_number(91, 52), fd, mode, 0, 0, 0, 0))


@c_abi_typed_export("fchown", "i32", ("i32", "i32", "i32"))
def fchown_c(fd: i64, owner: i64, group: i64) -> i64:
    return _result(syscall6(_number(93, 55), fd, owner, group, 0, 0, 0))


@c_abi_typed_export("chown", "i32", ("ptr", "i32", "i32"))
def chown_c(path: c_ptr, owner: i64, group: i64) -> i64:
    return _result(syscall6(_number(260, 54), -100, path, owner, group, 0, 0))


@c_abi_typed_export("rename", "i32", ("ptr", "ptr"))
def rename_c(old: c_ptr, new: c_ptr) -> i64:
    return _result(syscall6(_number(264, 38), -100, old, -100, new, 0, 0))


@c_abi_typed_export("fsync", "i32", ("i32",))
def fsync_c(fd: i64) -> i64:
    return _result(syscall6(_number(74, 82), fd, 0, 0, 0, 0, 0))


@c_abi_typed_export("ftruncate", "i32", ("i32", "i64"))
def ftruncate_c(fd: i64, size: i64) -> i64:
    return _result(syscall6(_number(77, 46), fd, size, 0, 0, 0, 0))


@c_abi_typed_export("pread", "i64", ("i32", "ptr", "u64", "i64"))
def pread_c(fd: i64, buffer: c_ptr, size: i64, offset: i64) -> i64:
    return _result(syscall6(_number(17, 67), fd, buffer, size, offset, 0, 0))


@c_abi_typed_export("pwrite", "i64", ("i32", "ptr", "u64", "i64"))
def pwrite_c(fd: i64, buffer: c_ptr, size: i64, offset: i64) -> i64:
    return _result(syscall6(_number(18, 68), fd, buffer, size, offset, 0, 0))


@c_abi_typed_export("utimes", "i32", ("ptr", "ptr"))
def utimes_c(path: c_ptr, times: c_ptr) -> i64:
    # Two LP64 struct timeval; utimensat takes nanoseconds, and NULL requests
    # the current time. The kernel rejects a microsecond count out of range.
    converted = null()
    if not ptr_is_null(times):
        converted = stack_alloc(32)
        store_i64(converted, 0, load_i64(times, 0))
        store_i64(converted, 8, load_i64(times, 8) * 1000)
        store_i64(converted, 16, load_i64(times, 16))
        store_i64(converted, 24, load_i64(times, 24) * 1000)
    return _result(syscall6(_number(280, 88), -100, path, converted, 0, 0, 0))


@c_abi_typed_export("gettimeofday", "i32", ("ptr", "ptr"))
def gettimeofday_c(output: c_ptr, zone: c_ptr) -> i64:
    return _result(syscall6(_number(96, 169), output, zone, 0, 0, 0, 0))


@c_abi_typed_export("getuid", "i32", ())
def getuid_c() -> i64:
    return syscall6(_number(102, 174), 0, 0, 0, 0, 0, 0)


@c_abi_typed_export("geteuid", "i32", ())
def geteuid_c() -> i64:
    return syscall6(_number(107, 175), 0, 0, 0, 0, 0, 0)


@c_abi_typed_export("fdopen", "ptr", ("i32", "ptr"))
def fdopen_c(fd: i64, mode: c_ptr) -> c_ptr:
    return pcc_stdio_fdopen(fd, mode, 1, -1)


@c_abi_export("pcc_linux_tmpnam_candidate")
def _tmpnam_candidate(output) -> i64:
    # Exactly 19 characters and NUL, including the directory prefix.
    # Thirteen base32 digits yield 65 random bits, not a counter or PID.
    random_bytes = stack_alloc(13)
    filled: i64 = 0
    while filled < 13:
        got: i64 = syscall6(_number(318, 278), ptr_add(random_bytes, filled),
            13 - filled, 0, 0, 0, 0)
        if got == -4:  # EINTR before receiving bytes
            continue
        if got <= 0:
            pcc_errno_set(0 - got if got < 0 else 5)
            return -1
        filled = filled + got
    memcpy(output, cstr("/tmp/p"), 6)
    index: i64 = 0
    while index < 13:
        digit: i64 = load_i8(random_bytes, index) & 31
        store_i8(output, 6 + index, 97 + digit if digit < 26 else 50 + digit - 26)
        index = index + 1
    store_i8(output, 19, 0)
    return 0


@c_abi_typed_export("tmpnam", "ptr", ("ptr",))
def tmpnam_c(output) -> c_ptr:
    """Legacy C API: name only, never reserves or opens the candidate.

    The check cannot remove the standard tmpnam check/use race. Callers
    needing safe creation must use an exclusive open or tmpfile instead.
    """
    candidate = stack_alloc(20)
    stat_buffer = stack_alloc(256)
    attempt: i64 = 0
    while attempt < 100:
        if _tmpnam_candidate(candidate) != 0:
            return null()
        # Inspect with AT_SYMLINK_NOFOLLOW so even a dangling symlink counts
        # as an existing name. Only ENOENT establishes an absent candidate.
        found: i64 = syscall6(_number(262, 79), -100, candidate, stat_buffer, 256, 0, 0)
        if found == -2:
            if ptr_is_null(output):
                output = global_addr("pcc_linux_tmpnam_storage")
            memcpy(output, candidate, 20)
            return output
        if found < 0:
            pcc_errno_set(0 - found)
            return null()
        attempt = attempt + 1
    pcc_errno_set(17)
    return null()


@c_abi_typed_export("tmpfile", "ptr", ())
def tmpfile_c() -> c_ptr:
    """A stream over a new file that has no name and goes away when it closes."""
    path = stack_alloc(32)
    prefix = cstr("/tmp/pcc-")
    start: i64 = strlen(prefix)
    memcpy(path, prefix, start)
    store_i8(path, start + 16, 0)
    fd: i64 = -17
    left: i64 = 100
    while fd == -17 and left > 0:  # EEXIST
        syscall6(_number(318, 278), ptr_add(path, start), 16, 0, 0, 0, 0)  # getrandom
        index: i64 = start
        while index < start + 16:
            store_i8(path, index, 97 + (load_i8(path, index) & 15))
            index = index + 1
        # O_RDWR, O_CREAT, O_EXCL and O_CLOEXEC; only the owner may open it.
        fd = syscall6(_number(257, 56), -100, path, 524482, 384, 0, 0)
        left = left - 1
    if fd < 0:
        pcc_errno_set(0 - fd)
        return null()
    syscall6(_number(263, 35), -100, path, 0, 0, 0, 0)
    stream = pcc_stdio_fdopen(fd, cstr("w+"), 1, -1)
    if ptr_is_null(stream):
        close(fd)
    return stream
