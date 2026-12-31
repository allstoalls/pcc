"""Linux libc-shaped OS leaves implemented with owned kernel calls."""

from pcc import i64
from pcc.extern import (
    c_abi_export,
    c_abi_typed_export,
    c_abi_variadic_export,
    c_int32,
    c_int64,
    c_long,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import (
    syscall6, target_platform_machine, load_i8, load_i64, store_i64,
    ptr_add, ptr_eq, ptr_is_null, stack_alloc, mkdir, null,
    close, read, write, socket_open, socket_connect, socket_send, socket_recv,
    waitpid, load_i32, process_exit, va_arg_i32, va_arg_i64, va_arg_ptr,
    va_start, va_end,
    atomic_cas_i32, atomic_store_i32, call_void_ptr0, call_void_ptr1,
    define_global_i32, define_global_i64, define_global_ptr_null,
    define_global_null_ptr_array, free, global_addr, global_load_ptr, global_store_ptr, load_ptr, malloc,
    ptr_diff, ptr_to_int, store_ptr, open_file_flags, seek_file, cstr,
    unsigned_div_i64,
)

__pcc_freestanding__ = True

abort = extern("pcc_platform_abort", (), c_void)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_platform_cpu_count = extern("pcc_platform_cpu_count", (), c_int64)
pcc_errno_location = extern("pcc_errno_location", (), c_ptr)
pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)
c_fflush = extern("fflush", (c_ptr,), c_int32)
strtol = extern("strtol", (c_ptr, c_ptr, c_int32), c_long)
errno_c_locale_message = extern("pcc_errno_linux_c_locale_message", (c_int32,), c_ptr)

# An exit handler: the next node, the function, its argument, the library that
# registered it (NULL for the program), and whether the node was allocated.
# C requires at least 32 registrations: provide that many without allocation.
_EXIT_NODE = 40
_EXIT_RESERVE = 32
define_global_null_ptr_array("pcc_c_atexit_reserve", 160)
define_global_i64("pcc_c_atexit_reserve_used", 0)
define_global_ptr_null("pcc_c_atexit_head")
define_global_i32("pcc_c_atexit_lock", 0)
define_global_i32("pcc_c_exit_started", 0)
define_global_ptr_null("pcc_c_exit_first")

# The handlers of pthread_atfork: three functions, the record before and the
# record after. A fork reads the list without the lock, so it never waits for a
# thread that is stopped or, in the new process, absent.
define_global_ptr_null("pcc_c_atfork_oldest")
define_global_ptr_null("pcc_c_atfork_newest")
define_global_i32("pcc_c_atfork_lock", 0)


@c_abi_typed_export("__errno_location", "ptr", ())
def errno_location_c() -> c_ptr:
    # This Linux-only libc provider owns the standard accessor at an owned
    # link. Share the existing cell with syscall wrappers; never create a
    # second errno or ask host libc for one. Hosted oracle links omit this
    # provider and resolve the same C declaration in their own libc.
    return pcc_errno_location()


@c_abi_typed_export("getenv", "ptr", ("ptr",))
def getenv_c(name: c_ptr) -> c_ptr:
    # Share the process environment with the Python runtime and its mutations.
    return pcc_platform_getenv(name)


@c_abi_typed_export("atol", "i64", ("ptr",))
def atol_c(text: c_ptr) -> i64:
    return strtol(text, null(), 10)


@c_abi_typed_export("labs", "i64", ("i64",))
def labs_c(value: i64) -> i64:
    return -value if value < 0 else value


@c_abi_typed_export("clock", "i64", ())
def clock_c() -> i64:
    # The CPU time of the process in CLOCKS_PER_SEC, one million, a second.
    value = stack_alloc(16)
    machine = target_platform_machine()
    number: i64 = 113 if load_i8(machine, 0) == 97 else 228
    if syscall6(number, 2, value, 0, 0, 0, 0) != 0:
        return -1
    return load_i64(value, 0) * 1000000 + unsigned_div_i64(load_i64(value, 8), 1000)


@c_abi_export("mkdir")
def mkdir_c(path, mode: i64) -> i64:
    return mkdir(path, mode)


@c_abi_typed_export("getcwd", "ptr", ("ptr", "u64"))
def getcwd_c(buffer: c_ptr, size: i64) -> c_ptr:
    # The standard caller-buffer ABI preserves the actual kernel errno.
    # Do not pass through unsafe.getcwd, whose legacy pointer projection
    # discards the negative status. Numbers match codegen/linux_syscalls.py.
    machine = target_platform_machine()
    number: i64 = 17 if load_i8(machine, 0) == 97 else 79
    result: i64 = syscall6(number, buffer, size, 0, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return null()
    return buffer


@c_abi_typed_export("madvise", "i32", ("ptr", "u64", "i32"))
def madvise_c(address: c_ptr, length: i64, advice: i64) -> i64:
    # Linux x86-64 and AArch64 forward the advice unchanged and share
    # the owned errno cell with all other libc-shaped wrappers.
    machine = target_platform_machine()
    number: i64 = 233 if load_i8(machine, 0) == 97 else 28
    result: i64 = syscall6(number, address, length, advice, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("mmap", "ptr", ("ptr", "u64", "i32", "i32", "i32", "i64"))
def mmap_c(address: c_ptr, length: i64, protection: i64, flags: i64,
           fd: i64, offset: i64) -> c_ptr:
    machine = target_platform_machine()
    number: i64 = 222 if load_i8(machine, 0) == 97 else 9
    result: i64 = syscall6(number, address, length, protection, flags, fd, offset)
    if result < 0 and result >= -4095:
        pcc_errno_set(0 - result)
        result = -1  # MAP_FAILED
    return ptr_add(null(), result)


@c_abi_typed_export("munmap", "i32", ("ptr", "u64"))
def munmap_c(address: c_ptr, length: i64) -> i64:
    machine = target_platform_machine()
    number: i64 = 215 if load_i8(machine, 0) == 97 else 11
    result: i64 = syscall6(number, address, length, 0, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("mprotect", "i32", ("ptr", "u64", "i32"))
def mprotect_c(address: c_ptr, length: i64, protection: i64) -> i64:
    machine = target_platform_machine()
    number: i64 = 226 if load_i8(machine, 0) == 97 else 10
    result: i64 = syscall6(number, address, length, protection, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("setitimer", "i32", ("i32", "ptr", "ptr"))
def setitimer_c(which: i64, value: c_ptr, previous: c_ptr) -> i64:
    machine = target_platform_machine()
    number: i64 = 103 if load_i8(machine, 0) == 97 else 38
    result: i64 = syscall6(number, which, value, previous, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("nanosleep", "i32", ("ptr", "ptr"))
def nanosleep_c(duration: c_ptr, remaining: c_ptr) -> i64:
    machine = target_platform_machine()
    number: i64 = 101 if load_i8(machine, 0) == 97 else 35
    result: i64 = syscall6(number, duration, remaining, 0, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("poll", "i32", ("ptr", "i64", "i32"))
def poll_c(descriptors: c_ptr, count: i64, timeout_ms: i64) -> i64:
    if load_i8(target_platform_machine(), 0) != 97:
        result: i64 = syscall6(7, descriptors, count, timeout_ms, 0, 0, 0)
    elif timeout_ms < 0:
        # arm64 has only ppoll; without a timespec it waits without limit.
        result = syscall6(73, descriptors, count, null(), null(), 0, 0)
    else:
        limit = stack_alloc(16)
        store_i64(limit, 0, timeout_ms // 1000)
        store_i64(limit, 8, timeout_ms % 1000 * 1000000)
        result = syscall6(73, descriptors, count, limit, null(), 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("sysconf", "i64", ("i32",))
def sysconf_c(name: i64) -> i64:
    if name == 83 or name == 84:  # _SC_NPROCESSORS_CONF, _SC_NPROCESSORS_ONLN
        return pcc_platform_cpu_count()
    if name == 30:  # _SC_PAGESIZE
        return _page_size()
    if name == 2:  # _SC_CLK_TCK, the USER_HZ of the kernel's interfaces
        return 100
    if name == 75:  # _SC_THREAD_STACK_MIN
        return 131072 if load_i8(target_platform_machine(), 0) == 97 else 16384
    if name == 180:  # _SC_HOST_NAME_MAX
        return 64
    pcc_errno_set(22)
    return -1


@c_abi_export("pcc_linux_page_size")
def _page_size() -> i64:
    # 4096 on x86-64, while arm64 kernels also use 16384 and 65536.
    size: i64 = getauxval(6)  # AT_PAGESZ
    return size if size > 0 else 4096


@c_abi_export("getauxval")
def getauxval(kind: i64) -> i64:
    """The value the kernel gave the process for kind, or 0 with ENOENT."""
    # Pairs of words. AT_NULL ends them.
    vector = stack_alloc(1024)
    fd: i64 = open_file_flags(cstr("/proc/self/auxv"), 0, 0, -100)
    if fd >= 0:
        size: i64 = read(fd, vector, 1024)
        close(fd)
        offset: i64 = 0
        while offset + 16 <= size:
            if load_i64(vector, offset) == kind:
                return load_i64(vector, offset + 8)
            offset = offset + 16
    pcc_errno_set(2)
    return 0


@c_abi_export("isatty")
def isatty(fd: i64) -> i64:
    buffer = stack_alloc(128)
    machine = target_platform_machine()
    number: i64 = 29 if load_i8(machine, 0) == 97 else 16
    if syscall6(number, fd, 21505, buffer, 0, 0, 0) == 0:
        return 1
    return 0


@c_abi_export("arc4random_buf")
def arc4random_buf(output, size: i64) -> None:
    machine = target_platform_machine()
    number: i64 = 278 if load_i8(machine, 0) == 97 else 318
    offset: i64 = 0
    while offset < size:
        result: i64 = syscall6(number, ptr_add(output, offset), size - offset, 0, 0, 0, 0)
        if result == -4:
            continue
        if result <= 0:
            abort()
            return
        offset = offset + result


@c_abi_typed_export("chmod", "i32", ("ptr", "i32"))
def chmod(path: c_ptr, mode: i64) -> i64:
    # fchmodat follows symlinks, matching chmod; both supported Linux ABIs
    # provide it even where the older chmod syscall does not exist.
    machine = target_platform_machine()
    number: i64 = 53 if load_i8(machine, 0) == 97 else 268
    result: i64 = syscall6(number, -100, path, mode, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return 0


@c_abi_typed_export("utime", "i32", ("ptr", "ptr"))
def utime(path: c_ptr, times: c_ptr) -> i64:
    # LP64 struct utimbuf is two signed time_t seconds. utimensat uses two
    # (seconds, nanoseconds) pairs; NULL requests the kernel's current time.
    # The aarch64 ABI has no legacy utime syscall.
    converted = null()
    if not ptr_is_null(times):
        converted = stack_alloc(32)
        store_i64(converted, 0, load_i64(times, 0))
        store_i64(converted, 8, 0)
        store_i64(converted, 16, load_i64(times, 8))
        store_i64(converted, 24, 0)
    machine = target_platform_machine()
    number: i64 = 88 if load_i8(machine, 0) == 97 else 280
    result: i64 = syscall6(number, -100, path, converted, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return 0


@c_abi_typed_export("_Exit", "void", ("i32",))
def immediate_exit(status: i64) -> None:
    # ISO C _Exit / POSIX _exit terminate the process, including other threads.
    # The intrinsic selects Linux exit_group (231 on x86-64, 94 on AArch64).
    # Do not run callbacks, flush FILE buffers, or substitute thread SYS_exit.
    while True:
        process_exit(status)


@c_abi_typed_export("_exit", "void", ("i32",))
def posix_immediate_exit(status: i64) -> None:
    immediate_exit(status)


@c_abi_typed_export("close", "i32", ("i32",))
def close_c(fd: i64) -> i64:
    # Linux releases the descriptor even when close reports EINTR. Retrying
    # could close an unrelated descriptor reused by another thread.
    result: i64 = close(fd)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("open", "i32", ("ptr", "i32"))
@c_abi_variadic_export("open")
def open_c(path: c_ptr, flags: i64) -> i64:
    # mode_t is an unsigned C int on both Linux LP64 targets. Do not read an
    # absent third argument for ordinary opens, including O_DIRECTORY alone.
    # O_TMPFILE includes the target's O_DIRECTORY bit (040000 on AArch64,
    # 0200000 on x86-64), in addition to the shared 020000000 bit.
    machine = target_platform_machine()
    temporary: i64 = 4210688 if load_i8(machine, 0) == 97 else 4259840
    mode: i64 = 0
    if (flags & 64) != 0 or (flags & temporary) == temporary:
        cursor = va_start()
        mode = va_arg_i32(cursor)
        va_end(cursor)
    # The intrinsic preserves target-native flags and mode, uses openat with
    # AT_FDCWD, and returns raw negative errno without retrying EINTR.
    result: i64 = open_file_flags(path, flags, mode, -100)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("lseek", "i64", ("i32", "i64", "i32"))
def lseek_c(fd: i64, offset: i64, whence: i64) -> i64:
    # off_t is signed 64-bit on both supported LP64 ABIs. Preserve offsets
    # above 32 bits and negative relative seeks; never truncate to C int.
    result: i64 = seek_file(fd, offset, whence)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("strerror", "ptr", ("i32",))
def strerror_c(value: i64) -> c_ptr:
    # The owned errno table returns immutable static C-locale strings. The
    # unknown case is also immutable: no shared scratch buffer, allocation,
    # thread teardown obligation, or change to the caller's TLS errno.
    # C permits a generic unknown-error message; this is not glibc's numeric
    # "Unknown error N" extension. pcc_errno_message_into retains that separate
    # caller-buffer contract for Python OSError and other existing consumers.
    message = errno_c_locale_message(value)
    if ptr_is_null(message):
        return cstr("Unknown error")
    return message


# These C leaves make exactly one kernel operation. Preserve successful short
# transfers and EOF; publish a raw negative errno once, including EINTR/EAGAIN.
# Kernel SA_RESTART behavior still applies, but libc adds no retry policy.
# In particular, send/write retain SIGPIPE and caller-supplied MSG_NOSIGNAL.


@c_abi_typed_export("read", "i64", ("i32", "ptr", "u64"))
def read_c(fd: i64, buffer: c_ptr, size: i64) -> i64:
    result: i64 = read(fd, buffer, size)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("write", "i64", ("i32", "ptr", "u64"))
def write_c(fd: i64, buffer: c_ptr, size: i64) -> i64:
    result: i64 = write(fd, buffer, size)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("socket", "i32", ("i32", "i32", "i32"))
def socket_c(family: i64, kind: i64, protocol: i64) -> i64:
    result: i64 = socket_open(family, kind, protocol)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("connect", "i32", ("i32", "ptr", "u32"))
def connect_c(fd: i64, address: c_ptr, length: i64) -> i64:
    # socklen_t is unsigned 32-bit on both supported Linux LP64 ABIs.
    result: i64 = socket_connect(fd, address, length & 4294967295)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("send", "i64", ("i32", "ptr", "u64", "i32"))
def send_c(fd: i64, buffer: c_ptr, size: i64, flags: i64) -> i64:
    # The named intrinsic lowers to sendto with NULL destination and length 0.
    result: i64 = socket_send(fd, buffer, size, flags)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("recv", "i64", ("i32", "ptr", "u64", "i32"))
def recv_c(fd: i64, buffer: c_ptr, size: i64, flags: i64) -> i64:
    # recvfrom with NULL source address preserves stream and datagram rules.
    result: i64 = socket_recv(fd, buffer, size, flags)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_export("pcc_linux_c_result")
def pcc_linux_c_result(result: i64) -> i64:
    """A kernel result in the form of the C library: -1 and errno for a failure."""
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("bind", "i32", ("i32", "ptr", "u32"))
def bind_c(fd: i64, address: c_ptr, length: i64) -> i64:
    number: i64 = 200 if load_i8(target_platform_machine(), 0) == 97 else 49
    return pcc_linux_c_result(syscall6(number, fd, address, length & 4294967295, 0, 0, 0))


@c_abi_typed_export("listen", "i32", ("i32", "i32"))
def listen_c(fd: i64, backlog: i64) -> i64:
    number: i64 = 201 if load_i8(target_platform_machine(), 0) == 97 else 50
    return pcc_linux_c_result(syscall6(number, fd, backlog, 0, 0, 0, 0))


@c_abi_typed_export("accept", "i32", ("i32", "ptr", "ptr"))
def accept_c(fd: i64, address: c_ptr, length: c_ptr) -> i64:
    number: i64 = 202 if load_i8(target_platform_machine(), 0) == 97 else 43
    return pcc_linux_c_result(syscall6(number, fd, address, length, 0, 0, 0))


@c_abi_typed_export("getsockname", "i32", ("i32", "ptr", "ptr"))
def getsockname_c(fd: i64, address: c_ptr, length: c_ptr) -> i64:
    number: i64 = 204 if load_i8(target_platform_machine(), 0) == 97 else 51
    return pcc_linux_c_result(syscall6(number, fd, address, length, 0, 0, 0))


@c_abi_typed_export("getpeername", "i32", ("i32", "ptr", "ptr"))
def getpeername_c(fd: i64, address: c_ptr, length: c_ptr) -> i64:
    number: i64 = 205 if load_i8(target_platform_machine(), 0) == 97 else 52
    return pcc_linux_c_result(syscall6(number, fd, address, length, 0, 0, 0))


@c_abi_typed_export("shutdown", "i32", ("i32", "i32"))
def shutdown_c(fd: i64, how: i64) -> i64:
    number: i64 = 210 if load_i8(target_platform_machine(), 0) == 97 else 48
    return pcc_linux_c_result(syscall6(number, fd, how, 0, 0, 0, 0))


@c_abi_typed_export("setsockopt", "i32", ("i32", "i32", "i32", "ptr", "u32"))
def setsockopt_c(fd: i64, level: i64, option: i64, value: c_ptr, length: i64) -> i64:
    number: i64 = 208 if load_i8(target_platform_machine(), 0) == 97 else 54
    return pcc_linux_c_result(syscall6(number, fd, level, option, value, length & 4294967295, 0))


@c_abi_typed_export("getsockopt", "i32", ("i32", "i32", "i32", "ptr", "ptr"))
def getsockopt_c(fd: i64, level: i64, option: i64, value: c_ptr, length: c_ptr) -> i64:
    number: i64 = 209 if load_i8(target_platform_machine(), 0) == 97 else 55
    return pcc_linux_c_result(syscall6(number, fd, level, option, value, length, 0))


# Network byte order. Both supported Linux ABIs are little-endian.


@c_abi_typed_export("pipe", "i32", ("ptr",))
def pipe_c(output: c_ptr) -> i64:
    # AArch64 has no legacy pipe syscall. pipe2(..., 0) creates the ordinary
    # blocking, inheritable descriptors and lets the kernel validate int[2].
    machine = target_platform_machine()
    number: i64 = 59 if load_i8(machine, 0) == 97 else 293
    result: i64 = syscall6(number, output, 0, 0, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("pthread_atfork", "i32", ("ptr", "ptr", "ptr"))
def pthread_atfork_c(prepare: c_ptr, parent: c_ptr, child: c_ptr) -> i64:
    """fork() calls ``prepare`` before it makes the process, the newest first, and
    then ``parent`` and ``child`` in their processes, the oldest first."""
    record = malloc(40)
    if ptr_is_null(record):
        return 12  # ENOMEM
    store_ptr(record, 0, prepare)
    store_ptr(record, 8, parent)
    store_ptr(record, 16, child)
    store_ptr(record, 32, null())
    while atomic_cas_i32(global_addr("pcc_c_atfork_lock"), 0, 0, 1, "acquire", "relaxed") != 0:
        pass
    newest = global_load_ptr("pcc_c_atfork_newest")
    store_ptr(record, 24, newest)
    if ptr_is_null(newest):
        global_store_ptr("pcc_c_atfork_oldest", record)
    else:
        store_ptr(newest, 32, record)
    global_store_ptr("pcc_c_atfork_newest", record)
    atomic_store_i32(global_addr("pcc_c_atfork_lock"), 0, 0, "release")
    return 0


@c_abi_export("pcc_c_atfork_forget")
def pcc_c_atfork_forget(first: i64, size: i64) -> None:
    """The library mapped at ``first`` goes away, and its handlers with it."""
    record = global_load_ptr("pcc_c_atfork_oldest")
    while not ptr_is_null(record):
        handler: i64 = 0
        while handler < 24:
            function: i64 = ptr_to_int(load_ptr(record, handler))
            if function >= first and function < first + size:
                store_ptr(record, handler, null())
            handler = handler + 8
        record = load_ptr(record, 32)


@c_abi_export("pcc_c_run_atfork")
def _run_atfork(record: c_ptr, last: c_ptr, handler: i64, following: i64) -> None:
    while not ptr_is_null(record):
        function = load_ptr(record, handler)
        if not ptr_is_null(function):
            call_void_ptr0(function)
        if ptr_eq(record, last):
            return
        record = load_ptr(record, following)


@c_abi_typed_export("fork", "i32", ())
def fork_c() -> i64:
    # Copy the calling process address space and signal SIGCHLD to the parent.
    # AArch64 has clone, not fork. No CLONE_VM/CLONE_THREAD/CLONE_SETTLS flags:
    # its NULL stack keeps the copied user stack and inherited TLS.
    # A multi-threaded parent's locks/thread registry are inherited; the
    # handlers of pthread_atfork, the managed runtime's among them, make the
    # new process usable.
    machine = target_platform_machine()
    result: i64 = 0
    newest = global_load_ptr("pcc_c_atfork_newest")
    oldest = null() if ptr_is_null(newest) else global_load_ptr("pcc_c_atfork_oldest")
    _run_atfork(newest, oldest, 0, 24)
    if load_i8(machine, 0) == 97:
        result = syscall6(220, 17, 0, 0, 0, 0, 0)
    else:
        result = syscall6(57, 0, 0, 0, 0, 0, 0)
    if result == 0:
        atomic_store_i32(global_addr("pcc_c_atfork_lock"), 0, 0, "release")
    _run_atfork(oldest, newest, 16 if result == 0 else 8, 32)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("setpgid", "i32", ("i32", "i32"))
def setpgid_c(pid: i64, group: i64) -> i64:
    # pid_t is signed C int on both Linux ABIs. Keep the libc result/errno
    # contract; syscall numbers match codegen/linux_syscalls.py's mapping.
    machine = target_platform_machine()
    number: i64 = 154 if load_i8(machine, 0) == 97 else 109
    result: i64 = syscall6(number, pid, group, 0, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return 0


@c_abi_typed_export("waitpid", "i32", ("i32", "ptr", "i32"))
def waitpid_c(pid: i64, status: c_ptr, options: i64) -> i64:
    # The existing target ABI maps waitpid to wait4 with NULL struct rusage.
    # Preserve pid selectors, WNOHANG's 0 result and the kernel status word.
    result: i64 = waitpid(pid, status, options)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("getrusage", "i32", ("i32", "ptr"))
def getrusage_c(who: i64, usage: c_ptr) -> i64:
    machine = target_platform_machine()
    number: i64 = 165 if load_i8(machine, 0) == 97 else 98
    result: i64 = syscall6(number, who, usage, 0, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("getrlimit", "i32", ("i32", "ptr"))
def getrlimit_c(resource: i64, limits: c_ptr) -> i64:
    # prlimit64 on the calling process (pid 0), as the C library does it.
    machine = target_platform_machine()
    number: i64 = 261 if load_i8(machine, 0) == 97 else 302
    result: i64 = syscall6(number, 0, resource, 0, limits, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("setrlimit", "i32", ("i32", "ptr"))
def setrlimit_c(resource: i64, limits: c_ptr) -> i64:
    machine = target_platform_machine()
    number: i64 = 261 if load_i8(machine, 0) == 97 else 302
    result: i64 = syscall6(number, 0, resource, limits, 0, 0, 0)
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_typed_export("getpagesize", "i32", ())
def getpagesize_c() -> i64:
    if load_i8(target_platform_machine(), 0) != 97:
        return 4096
    return _page_size()


@c_abi_typed_export("fcntl", "i32", ("i32", "i32"))
@c_abi_variadic_export("fcntl")
def fcntl_c(fd: i64, command: i64) -> i64:
    # Linux LP64: fixed arguments are int, not machine-word C longs. Consume
    # unnamed arguments according to the command; two-argument getters must
    # not fetch an absent argument. Kernel errors are not retry requests.
    machine = target_platform_machine()
    number: i64 = 25 if load_i8(machine, 0) == 97 else 72
    result: i64 = 0
    if command == 9:  # F_GETOWN can legitimately return a negative process group.
        owner = stack_alloc(8)
        result = syscall6(number, fd, 16, owner, 0, 0, 0)  # F_GETOWN_EX
        if result >= 0:
            result = load_i32(owner, 4)
            if load_i32(owner, 0) == 2:  # F_OWNER_PGRP
                return 0 - result
            return result
    elif (
        command == 1 or command == 3 or command == 11
        or command == 1025 or command == 1028
        or command == 1032 or command == 1034
    ):
        result = syscall6(number, fd, command, 0, 0, 0, 0)
    elif (
        command == 0 or command == 2 or command == 4
        or command == 8 or command == 10 or command == 1024
        or command == 1027 or command == 1030 or command == 1031
        or command == 1033
    ):
        cursor = va_start()
        argument: i64 = va_arg_i32(cursor)
        va_end(cursor)
        result = syscall6(number, fd, command, argument, 0, 0, 0)
    elif command == 1026:  # F_NOTIFY uses an unsigned long event mask.
        cursor = va_start()
        mask: i64 = va_arg_i64(cursor)
        va_end(cursor)
        result = syscall6(number, fd, command, mask, 0, 0, 0)
    elif (
        command == 5 or command == 6 or command == 7
        or command == 15 or command == 16 or command == 17
        or command == 36 or command == 37 or command == 38
        or command == 1029 or command == 1035 or command == 1036
        or command == 1037 or command == 1038
    ):
        cursor = va_start()
        argument_ptr = va_arg_ptr(cursor)
        va_end(cursor)
        result = syscall6(number, fd, command, argument_ptr, 0, 0, 0)
    else:
        # Unknown commands have no known variadic argument contract. Do not
        # read arbitrary register/stack data to guess one.
        pcc_errno_set(22)
        return -1
    if result < 0:
        pcc_errno_set(0 - result)
        return -1
    return result


@c_abi_export("pcc_c_atexit_acquire")
def _atexit_acquire() -> None:
    lock = global_addr("pcc_c_atexit_lock")
    while atomic_cas_i32(lock, 0, 0, 1, "acquire", "relaxed") != 0:
        pass


@c_abi_export("pcc_c_atexit_release")
def _atexit_release() -> None:
    atomic_store_i32(global_addr("pcc_c_atexit_lock"), 0, 0, "release")


@c_abi_export("pcc_c_atexit_register")
def _atexit_register(callback: c_ptr, argument: c_ptr, library: c_ptr, plain: i64) -> i64:
    """Add a handler; `plain` marks a function without a parameter."""
    _atexit_acquire()
    used: i64 = load_i64(global_addr("pcc_c_atexit_reserve_used"), 0)
    dynamic: i64 = 0
    if used < _EXIT_RESERVE:
        node = ptr_add(global_addr("pcc_c_atexit_reserve"), used * _EXIT_NODE)
        store_i64(global_addr("pcc_c_atexit_reserve_used"), 0, used + 1)
    else:
        node = malloc(_EXIT_NODE)
        if ptr_is_null(node):
            _atexit_release()
            return -1
        dynamic = 1
    store_ptr(node, 0, load_ptr(global_addr("pcc_c_atexit_head"), 0))
    store_ptr(node, 8, callback)
    store_ptr(node, 16, argument)
    store_ptr(node, 24, library)
    store_i64(node, 32, dynamic + plain * 2)
    store_ptr(global_addr("pcc_c_atexit_head"), 0, node)
    _atexit_release()
    return 0


@c_abi_typed_export("__cxa_atexit", "i32", ("ptr", "ptr", "ptr"))
def cxa_atexit_c(callback: c_ptr, argument: c_ptr, library: c_ptr) -> i64:
    """Run callback(argument) at exit, or before the library's image goes.

    Registration is serialized, and callbacks execute outside this lock so
    they may register another callback, which becomes the next callback to run.
    """
    return _atexit_register(callback, argument, library, 0)


@c_abi_typed_export("atexit", "i32", ("ptr",))
def atexit_c(callback: c_ptr) -> i64:
    # wasm64 checks the type of an indirect call, so the handler keeps its own.
    return _atexit_register(callback, null(), null(), 1)


@c_abi_typed_export("__cxa_finalize", "void", ("ptr",))
def cxa_finalize_c(library: c_ptr) -> None:
    """Run the handlers a library registered, or all of them for NULL, newest first."""
    while True:
        _atexit_acquire()
        slot = global_addr("pcc_c_atexit_head")
        node = load_ptr(slot, 0)
        while not ptr_is_null(node) and not ptr_is_null(library) and not ptr_eq(load_ptr(node, 24), library):
            slot = node
            node = load_ptr(slot, 0)
        if ptr_is_null(node):
            _atexit_release()
            break
        store_ptr(slot, 0, load_ptr(node, 0))
        callback = load_ptr(node, 8)
        argument = load_ptr(node, 16)
        kind: i64 = load_i64(node, 32)
        _atexit_release()
        if kind & 1:
            free(node)
        if kind & 2:
            call_void_ptr0(callback)
        else:
            call_void_ptr1(callback, argument)


@c_abi_export("pcc_c_run_first_at_exit")
def run_first_at_exit(function: c_ptr) -> None:
    """Have ``exit`` call a function before the registered handlers."""
    store_ptr(global_addr("pcc_c_exit_first"), 0, function)


@c_abi_typed_export("exit", "void", ("i32",))
def exit_c(status: i64) -> None:
    # A second/recursive exit is outside this C lifecycle contract; ensure it
    # cannot run the same callback twice or deadlock in a callback-held lock.
    if atomic_cas_i32(global_addr("pcc_c_exit_started"), 0, 0, 1,
                      "acq_rel", "acquire") != 0:
        immediate_exit(status)
    first = load_ptr(global_addr("pcc_c_exit_first"), 0)
    if not ptr_is_null(first):
        call_void_ptr0(first)
    cxa_finalize_c(null())
    # The owned ELF linker supplies these bounds, including for empty arrays.
    # Both direct exit and return from C main reach this same finalizer path.
    finalizers = global_addr("__fini_array_start")
    remaining: i64 = ptr_diff(global_addr("__fini_array_end"), finalizers) // 8
    while remaining > 0:
        remaining = remaining - 1
        call_void_ptr0(load_ptr(finalizers, remaining * 8))
    # A finalizer may register an atexit callback, just like an exit callback.
    cxa_finalize_c(null())
    c_fflush(null())
    # The kernel closes descriptors; no wait for children or stdio flush is
    # part of _Exit itself. An output error does not change the requested code.
    immediate_exit(status)
