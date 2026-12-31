"""System functions of C programs on Linux and wasm64: clocks, descriptors,
directories, terminals, signals and commands.

pcc_linux_posix_kernel_call takes the x86-64 number of a system call on every
machine. wasm64's host answers the ones a program without a system can have
(pcc/runtime/wasm64/host.mjs), the others fail with ENOSYS there.
freestanding_c_library has what does not depend on the system.

References: POSIX.1-2017; Linux system calls.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_abi_variadic_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, free, int_to_ptr, load_i32, load_i64, load_i8, load_ptr, malloc, memcpy, memset, null, process_exit,
    ptr_add, ptr_is_null, ptr_to_int, stack_alloc, store_i32, store_i64, store_i8, store_ptr, strlen,
    va_arg_i64, va_end, va_start,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

set_errno = extern("pcc_errno_set", (c_int32,), c_void)
kernel = extern(
    "pcc_linux_posix_kernel_call",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64
)
directory_open = extern("pcc_linux_directory_open", (c_ptr,), c_ptr)
directory_next = extern("pcc_linux_directory_next", (c_ptr,), c_ptr)
directory_close = extern("pcc_linux_directory_close", (c_ptr,), c_int64)
environment = extern("pcc_platform_env_snapshot", (), c_ptr)
environment_free = extern("pcc_platform_env_snapshot_free", (c_ptr,), c_void)


@c_abi_export("pcc_linux_c_status")
def status(result: i64) -> i64:
    """A system call's result as C reports it."""
    if result < 0:
        set_errno(0 - result)
        return -1
    return result


@c_abi_typed_export("clock_gettime", "i32", ("i32", "ptr"))
def clock_gettime(clock: i64, output: c_ptr) -> i64:
    return status(kernel(228, clock, ptr_to_int(output), 0, 0, 0, 0))


@c_abi_typed_export("clock_getres", "i32", ("i32", "ptr"))
def clock_getres(clock: i64, output: c_ptr) -> i64:
    return status(kernel(229, clock, ptr_to_int(output), 0, 0, 0, 0))


@c_abi_typed_export("chdir", "i32", ("ptr",))
def chdir(path: c_ptr) -> i64:
    return status(kernel(80, ptr_to_int(path), 0, 0, 0, 0, 0))


@c_abi_typed_export("dup", "i32", ("i32",))
def dup(descriptor: i64) -> i64:
    return status(kernel(32, descriptor, 0, 0, 0, 0, 0))


@c_abi_typed_export("dup2", "i32", ("i32", "i32"))
def dup2(descriptor: i64, wanted: i64) -> i64:
    return status(kernel(33, descriptor, wanted, 0, 0, 0, 0))


@c_abi_typed_export("flock", "i32", ("i32", "i32"))
def flock(descriptor: i64, operation: i64) -> i64:
    return status(kernel(73, descriptor, operation, 0, 0, 0, 0))


@c_abi_typed_export("umask", "u32", ("u32",))
def umask(mask: i64) -> i64:
    return kernel(95, mask, 0, 0, 0, 0, 0)


@c_abi_typed_export("uname", "i32", ("ptr",))
def uname(names: c_ptr) -> i64:
    return status(kernel(63, ptr_to_int(names), 0, 0, 0, 0, 0))


@c_abi_typed_export("gethostname", "i32", ("ptr", "u64"))
def gethostname(name: c_ptr, size: i64) -> i64:
    """uname's node name. A name that does not fit is cut, and reported, as glibc does."""
    names = stack_alloc(390)
    if uname(names) != 0:
        return -1
    node = ptr_add(names, 65)
    needed: i64 = strlen(node) + 1
    fits: bool = size < 0 or needed <= size
    memcpy(name, node, needed if fits else size)
    if fits:
        return 0
    set_errno(36)
    return -1


@c_abi_typed_export("ioctl", "i32", ("i32", "i64"))
@c_abi_variadic_export("ioctl")
def ioctl(descriptor: i64, request: i64) -> i64:
    cursor = va_start()
    argument: i64 = va_arg_i64(cursor)
    va_end(cursor)
    return status(kernel(16, descriptor, request, argument, 0, 0, 0))


@c_abi_typed_export("select", "i32", ("i32", "ptr", "ptr", "ptr", "ptr"))
def select(count: i64, readable: c_ptr, writable: c_ptr, broken: c_ptr, limit: c_ptr) -> i64:
    return status(kernel(23, count, ptr_to_int(readable), ptr_to_int(writable), ptr_to_int(broken), ptr_to_int(limit), 0))


@c_abi_export("pcc_c_create_exclusive")
def create_exclusive(name: c_ptr, directory: i64) -> i64:
    """A new directory, or the descriptor of a new file (O_RDWR | O_CREAT | O_EXCL)."""
    if directory != 0:
        return kernel(258, -100, ptr_to_int(name), 448, 0, 0, 0)
    return kernel(257, -100, ptr_to_int(name), 194, 384, 0, 0)


@c_abi_typed_export("getentropy", "i32", ("ptr", "i64"))
def getentropy(target: c_ptr, size: i64) -> i64:
    if size > 256:
        set_errno(5)
        return -1
    return 0 if status(kernel(318, ptr_to_int(target), size, 0, 0, 0, 0)) == size else -1


@c_abi_typed_export("getgid", "u32", ())
def getgid() -> i64:
    return kernel(104, 0, 0, 0, 0, 0, 0)


# DIR: the owned stream, whose first word is the descriptor, then the current
# struct dirent (inode, offset, record size, type at 18, name at 19).


@c_abi_export("pcc_linux_c_directory")
def directory_of(stream: c_ptr) -> c_ptr:
    if ptr_is_null(stream):
        return null()
    directory = malloc(296)
    if ptr_is_null(directory):
        directory_close(stream)
        set_errno(12)
        return null()
    store_ptr(directory, 0, stream)
    return directory


@c_abi_export("opendir")
def opendir(path: c_ptr) -> c_ptr:
    return directory_of(directory_open(path))


@c_abi_typed_export("fdopendir", "ptr", ("i32",))
def fdopendir(descriptor: i64) -> c_ptr:
    # The directory "." seen from the descriptor is the descriptor's own.
    seen: i64 = status(kernel(257, descriptor, ptr_to_int(cstr(".")), 0, 0, 0, 0))
    if seen < 0:
        return null()
    kernel(3, seen, 0, 0, 0, 0, 0)
    stream = directory_open(cstr("/"))
    if ptr_is_null(stream):
        return null()
    kernel(3, load_i64(stream, 0), 0, 0, 0, 0, 0)
    store_i64(stream, 0, descriptor)
    return directory_of(stream)


@c_abi_typed_export("dirfd", "i32", ("ptr",))
def dirfd(directory: c_ptr) -> i64:
    return load_i64(load_ptr(directory, 0), 0)


@c_abi_export("readdir")
def readdir(directory: c_ptr) -> c_ptr:
    name = directory_next(load_ptr(directory, 0))
    if ptr_is_null(name):
        return null()
    # The kernel's record has the layout of struct dirent.
    entry = ptr_add(directory, 8)
    size: i64 = strlen(name)
    if size > 255:
        size = 255
    memcpy(entry, ptr_add(name, -19), 19 + size)
    store_i8(entry, 19 + size, 0)
    return entry


@c_abi_typed_export("rewinddir", "void", ("ptr",))
def rewinddir(directory: c_ptr) -> None:
    stream = load_ptr(directory, 0)
    kernel(8, load_i64(stream, 0), 0, 0, 0, 0, 0)
    # The position, the size and the error of what was read.
    store_i64(stream, 8, 0)
    store_i64(stream, 16, 0)
    store_i64(stream, 24, 0)


@c_abi_typed_export("closedir", "i32", ("ptr",))
def closedir(directory: c_ptr) -> i64:
    result: i64 = directory_close(load_ptr(directory, 0))
    free(directory)
    return 0 if result == 0 else -1


# Terminals. The kernel's struct termios has 19 control characters and no
# speeds; that of C has 32, and the speeds at 52 and 56.


@c_abi_typed_export("tcgetattr", "i32", ("i32", "ptr"))
def tcgetattr(descriptor: i64, attributes: c_ptr) -> i64:
    held = stack_alloc(64)
    if status(kernel(16, descriptor, 21505, ptr_to_int(held), 0, 0, 0)) < 0:
        return -1
    memset(attributes, 0, 60)
    memcpy(attributes, held, 36)
    speed: i64 = load_i32(held, 8) & 4111
    store_i32(attributes, 52, speed)
    store_i32(attributes, 56, speed)
    return 0


@c_abi_typed_export("tcsetattr", "i32", ("i32", "i32", "ptr"))
def tcsetattr(descriptor: i64, action: i64, attributes: c_ptr) -> i64:
    if action < 0 or action > 2:
        set_errno(22)
        return -1
    held = stack_alloc(64)
    memcpy(held, attributes, 36)
    return status(kernel(16, descriptor, 21506 + action, ptr_to_int(held), 0, 0, 0))


@c_abi_typed_export("cfgetispeed", "u32", ("ptr",))
def cfgetispeed(attributes: c_ptr) -> i64:
    return load_i32(attributes, 52)


@c_abi_typed_export("cfgetospeed", "u32", ("ptr",))
def cfgetospeed(attributes: c_ptr) -> i64:
    return load_i32(attributes, 56)


@c_abi_typed_export("cfsetospeed", "i32", ("ptr", "u32"))
def cfsetospeed(attributes: c_ptr, speed: i64) -> i64:
    if (speed & 4111) != speed:
        set_errno(22)
        return -1
    store_i32(attributes, 8, load_i32(attributes, 8) & -4112 | speed)
    store_i32(attributes, 56, speed)
    return 0


@c_abi_typed_export("cfsetispeed", "i32", ("ptr", "u32"))
def cfsetispeed(attributes: c_ptr, speed: i64) -> i64:
    # One speed serves both directions; 0 leaves that of the output.
    if speed != 0 and cfsetospeed(attributes, speed) != 0:
        return -1
    store_i32(attributes, 52, speed)
    return 0


@c_abi_export("cfmakeraw")
def cfmakeraw(attributes: c_ptr) -> None:
    """Every byte as it comes: no signals, echo, lines or conversions, eight bits, one byte a read."""
    store_i32(attributes, 0, load_i32(attributes, 0) & ~0x5EB)
    store_i32(attributes, 4, load_i32(attributes, 4) & ~0x1)
    store_i32(attributes, 8, (load_i32(attributes, 8) & ~0x130) | 0x30)
    store_i32(attributes, 12, load_i32(attributes, 12) & ~0x804B)
    store_i8(attributes, 17 + 6, 1)  # VMIN
    store_i8(attributes, 17 + 5, 0)  # VTIME


@c_abi_typed_export("tcsendbreak", "i32", ("i32", "i32"))
def tcsendbreak(descriptor: i64, duration: i64) -> i64:
    return status(kernel(16, descriptor, 21513, 0, 0, 0, 0))


@c_abi_typed_export("tcdrain", "i32", ("i32",))
def tcdrain(descriptor: i64) -> i64:
    return status(kernel(16, descriptor, 21513, 1, 0, 0, 0))


@c_abi_typed_export("tcflush", "i32", ("i32", "i32"))
def tcflush(descriptor: i64, queue: i64) -> i64:
    return status(kernel(16, descriptor, 21515, queue, 0, 0, 0))


@c_abi_typed_export("tcflow", "i32", ("i32", "i32"))
def tcflow(descriptor: i64, action: i64) -> i64:
    return status(kernel(16, descriptor, 21514, action, 0, 0, 0))


# Signals. The kernel's set has 8 bytes, that of C has 128.


@c_abi_typed_export("kill", "i32", ("i32", "i32"))
def kill(process: i64, number: i64) -> i64:
    return status(kernel(62, process, number, 0, 0, 0, 0))


@c_abi_typed_export("sigprocmask", "i32", ("i32", "ptr", "ptr"))
def sigprocmask(how: i64, wanted: c_ptr, old: c_ptr) -> i64:
    if not ptr_is_null(old):
        memset(old, 0, 128)
    return status(kernel(14, how, ptr_to_int(wanted), ptr_to_int(old), 8, 0, 0))


@c_abi_typed_export("pthread_sigmask", "i32", ("i32", "ptr", "ptr"))
def pthread_sigmask(how: i64, wanted: c_ptr, old: c_ptr) -> i64:
    if not ptr_is_null(old):
        memset(old, 0, 128)
    return 0 - kernel(14, how, ptr_to_int(wanted), ptr_to_int(old), 8, 0, 0)


@c_abi_typed_export("sigpending", "i32", ("ptr",))
def sigpending(pending: c_ptr) -> i64:
    memset(pending, 0, 128)
    return status(kernel(127, ptr_to_int(pending), 8, 0, 0, 0, 0))


@c_abi_typed_export("sigsuspend", "i32", ("ptr",))
def sigsuspend(mask: c_ptr) -> i64:
    return status(kernel(130, ptr_to_int(mask), 8, 0, 0, 0, 0))


# Commands


@c_abi_typed_export("system", "i32", ("ptr",))
def system(command: c_ptr) -> i64:
    """Run a command with /bin/sh. The caller ignores the terminal's signals
    and holds back SIGCHLD until the command ends (POSIX system)."""
    if ptr_is_null(command):
        return 1 if kernel(21, ptr_to_int(cstr("/bin/sh")), 1, 0, 0, 0, 0) == 0 else 0
    names = environment()
    if ptr_is_null(names):
        set_errno(12)
        return -1
    words = stack_alloc(32)
    store_ptr(words, 0, cstr("sh"))
    store_ptr(words, 8, cstr("-c"))
    store_ptr(words, 16, command)
    store_ptr(words, 24, null())
    # A handler, flags, a restorer and a mask: SIG_IGN with nothing else.
    ignored = stack_alloc(32)
    memset(ignored, 0, 32)
    store_i64(ignored, 0, 1)
    interrupt = stack_alloc(32)
    leave = stack_alloc(32)
    blocked = stack_alloc(8)
    store_i64(blocked, 0, 65536)
    before = stack_alloc(8)
    kernel(13, 2, ptr_to_int(ignored), ptr_to_int(interrupt), 8, 0, 0)
    kernel(13, 3, ptr_to_int(ignored), ptr_to_int(leave), 8, 0, 0)
    kernel(14, 0, ptr_to_int(blocked), ptr_to_int(before), 8, 0, 0)
    result = stack_alloc(8)
    store_i64(result, 0, 0)
    child: i64 = kernel(57, 0, 0, 0, 0, 0, 0)
    if child == 0:
        kernel(13, 2, ptr_to_int(interrupt), 0, 8, 0, 0)
        kernel(13, 3, ptr_to_int(leave), 0, 8, 0, 0)
        kernel(14, 2, ptr_to_int(before), 0, 8, 0, 0)
        kernel(59, ptr_to_int(cstr("/bin/sh")), ptr_to_int(words), ptr_to_int(names), 0, 0, 0)
        process_exit(127)
    ended: i64 = child
    while child > 0:
        ended = kernel(61, child, ptr_to_int(result), 0, 0, 0, 0)
        if ended != -4:
            break
    kernel(13, 2, ptr_to_int(interrupt), 0, 8, 0, 0)
    kernel(13, 3, ptr_to_int(leave), 0, 8, 0, 0)
    kernel(14, 2, ptr_to_int(before), 0, 8, 0, 0)
    environment_free(names)
    if ended < 0:
        set_errno(0 - ended)
        return -1
    return load_i32(result, 0)
