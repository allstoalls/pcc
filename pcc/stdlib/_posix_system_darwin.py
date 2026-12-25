"""The macOS side of the calls of ``_posix_system``."""
from pcc.unsafe import load_f64, load_i32, load_i64, stack_alloc, store_i64

import _posixcall as _k
from _posix_darwin import _filled_name

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

F_LOCK = 1
F_TEST = 3
F_TLOCK = 2
F_ULOCK = 0
NGROUPS_MAX = 16
PRIO_DARWIN_BG = 4096
PRIO_DARWIN_NONUI = 4097
PRIO_DARWIN_PROCESS = 4
PRIO_DARWIN_THREAD = 3
PRIO_PGRP = 1
PRIO_PROCESS = 0
PRIO_USER = 2
RTLD_GLOBAL = 8
RTLD_LAZY = 1
RTLD_LOCAL = 4
RTLD_NODELETE = 128
RTLD_NOLOAD = 16
RTLD_NOW = 2
SCHED_FIFO = 4
SCHED_OTHER = 1
SCHED_RR = 2
ST_NOSUID = 2
ST_RDONLY = 1
sysconf_names = {
    "SC_2_CHAR_TERM": 20, "SC_2_C_BIND": 18, "SC_2_C_DEV": 19,
    "SC_2_FORT_DEV": 21, "SC_2_FORT_RUN": 22, "SC_2_LOCALEDEF": 23,
    "SC_2_SW_DEV": 24, "SC_2_UPE": 25, "SC_2_VERSION": 17,
    "SC_AIO_LISTIO_MAX": 42, "SC_AIO_MAX": 43, "SC_AIO_PRIO_DELTA_MAX": 44,
    "SC_ARG_MAX": 1, "SC_ASYNCHRONOUS_IO": 28, "SC_ATEXIT_MAX": 107,
    "SC_BC_BASE_MAX": 9, "SC_BC_DIM_MAX": 10, "SC_BC_SCALE_MAX": 11,
    "SC_BC_STRING_MAX": 12, "SC_CHILD_MAX": 2, "SC_CLK_TCK": 3,
    "SC_COLL_WEIGHTS_MAX": 13, "SC_DELAYTIMER_MAX": 45, "SC_EXPR_NEST_MAX":
    14, "SC_FSYNC": 38, "SC_GETGR_R_SIZE_MAX": 70, "SC_GETPW_R_SIZE_MAX": 71,
    "SC_IOV_MAX": 56, "SC_JOB_CONTROL": 6, "SC_LINE_MAX": 15,
    "SC_LOGIN_NAME_MAX": 73, "SC_MAPPED_FILES": 47, "SC_MEMLOCK": 30,
    "SC_MEMLOCK_RANGE": 31, "SC_MEMORY_PROTECTION": 32, "SC_MESSAGE_PASSING":
    33, "SC_MQ_OPEN_MAX": 46, "SC_MQ_PRIO_MAX": 75, "SC_NGROUPS_MAX": 4,
    "SC_NPROCESSORS_CONF": 57, "SC_NPROCESSORS_ONLN": 58, "SC_OPEN_MAX": 5,
    "SC_PAGESIZE": 29, "SC_PAGE_SIZE": 29, "SC_PASS_MAX": 131,
    "SC_PHYS_PAGES": 200, "SC_PRIORITIZED_IO": 34, "SC_PRIORITY_SCHEDULING":
    35, "SC_REALTIME_SIGNALS": 36, "SC_RE_DUP_MAX": 16, "SC_RTSIG_MAX": 48,
    "SC_SAVED_IDS": 7, "SC_SEMAPHORES": 37, "SC_SEM_NSEMS_MAX": 49,
    "SC_SEM_VALUE_MAX": 50, "SC_SHARED_MEMORY_OBJECTS": 39, "SC_SIGQUEUE_MAX":
    51, "SC_STREAM_MAX": 26, "SC_SYNCHRONIZED_IO": 40, "SC_THREADS": 96,
    "SC_THREAD_ATTR_STACKADDR": 82, "SC_THREAD_ATTR_STACKSIZE": 83,
    "SC_THREAD_DESTRUCTOR_ITERATIONS": 85, "SC_THREAD_KEYS_MAX": 86,
    "SC_THREAD_PRIORITY_SCHEDULING": 89, "SC_THREAD_PRIO_INHERIT": 87,
    "SC_THREAD_PRIO_PROTECT": 88, "SC_THREAD_PROCESS_SHARED": 90,
    "SC_THREAD_SAFE_FUNCTIONS": 91, "SC_THREAD_STACK_MIN": 93,
    "SC_THREAD_THREADS_MAX": 94, "SC_TIMERS": 41, "SC_TIMER_MAX": 52,
    "SC_TTY_NAME_MAX": 101, "SC_TZNAME_MAX": 27, "SC_VERSION": 8,
    "SC_XBS5_ILP32_OFF32": 122, "SC_XBS5_ILP32_OFFBIG": 123,
    "SC_XBS5_LP64_OFF64": 124, "SC_XBS5_LPBIG_OFFBIG": 125, "SC_XOPEN_CRYPT":
    108, "SC_XOPEN_ENH_I18N": 109, "SC_XOPEN_LEGACY": 110,
    "SC_XOPEN_REALTIME": 111, "SC_XOPEN_REALTIME_THREADS": 112,
    "SC_XOPEN_SHM": 113, "SC_XOPEN_UNIX": 115, "SC_XOPEN_VERSION": 116,
    "SC_XOPEN_XCU_VERSION": 121
}
confstr_names = {
    "CS_PATH": 1, "CS_XBS5_ILP32_OFF32_CFLAGS": 20,
    "CS_XBS5_ILP32_OFF32_LDFLAGS": 21, "CS_XBS5_ILP32_OFF32_LIBS": 22,
    "CS_XBS5_ILP32_OFF32_LINTFLAGS": 23, "CS_XBS5_ILP32_OFFBIG_CFLAGS": 24,
    "CS_XBS5_ILP32_OFFBIG_LDFLAGS": 25, "CS_XBS5_ILP32_OFFBIG_LIBS": 26,
    "CS_XBS5_ILP32_OFFBIG_LINTFLAGS": 27, "CS_XBS5_LP64_OFF64_CFLAGS": 28,
    "CS_XBS5_LP64_OFF64_LDFLAGS": 29, "CS_XBS5_LP64_OFF64_LIBS": 30,
    "CS_XBS5_LP64_OFF64_LINTFLAGS": 31, "CS_XBS5_LPBIG_OFFBIG_CFLAGS": 32,
    "CS_XBS5_LPBIG_OFFBIG_LDFLAGS": 33, "CS_XBS5_LPBIG_OFFBIG_LIBS": 34,
    "CS_XBS5_LPBIG_OFFBIG_LINTFLAGS": 35
}
pathconf_names = {
    "PC_ASYNC_IO": 17, "PC_CHOWN_RESTRICTED": 7, "PC_FILESIZEBITS": 18,
    "PC_LINK_MAX": 1, "PC_MAX_CANON": 2, "PC_MAX_INPUT": 3, "PC_NAME_MAX": 4,
    "PC_NO_TRUNC": 8, "PC_PATH_MAX": 5, "PC_PIPE_BUF": 6, "PC_PRIO_IO": 19,
    "PC_SYNC_IO": 25, "PC_VDISABLE": 9, "PC_MIN_HOLE_SIZE": 27,
    "PC_ALLOC_SIZE_MIN": 16, "PC_REC_INCR_XFER_SIZE": 20,
    "PC_REC_MAX_XFER_SIZE": 21, "PC_REC_MIN_XFER_SIZE": 22,
    "PC_REC_XFER_ALIGN": 23, "PC_SYMLINK_MAX": 24
}


def _sysconf_value(number):
    value = stack_alloc(8)
    _k.check(_k.call(1001, number, value, 0, 0, 0, 0))
    return load_i64(value, 0)


def _confstr_value(number):
    size = _k.call(1002, number, 0, 0, 0, 0, 0)
    if size < 0:
        _k.fail(size)
    if size == 0:
        return None
    text = bytes(size)
    _k.call(1002, number, _k.bytes_address(text), size, 0, 0, 0)
    return text[:-1].decode("utf-8", "surrogateescape")


def _pathconf_value(name, number):
    """The limit, or a negative errno; ``name`` is a path in bytes or a
    descriptor. The second item tells the two apart."""
    value = stack_alloc(8)
    if isinstance(name, int):
        result = _k.system_call(1004, name, number, value)
    else:
        result = _k.system_call(1003, _k.bytes_address(name), number, value)
    return (load_i64(value, 0) if result == 0 else 0), result


def _load_averages():
    values = stack_alloc(24)
    if _k.call(1000, values, 3, 0, 0, 0, 0) != 3:
        return None
    return load_f64(values, 0), load_f64(values, 8), load_f64(values, 16)


def _statvfs_values(name):
    record = stack_alloc(64)
    if isinstance(name, int):
        result = _k.system_call(138, name, record)
    else:
        result = _k.system_call(137, _k.bytes_address(name), record)
    if result < 0:
        return result
    values = [load_i64(record, 0), load_i64(record, 8)]
    for offset in range(16, 40, 4):  # six counts of 32 bits
        values.append(load_i32(record, offset) & 0xFFFFFFFF)
    values.append(load_i64(record, 48))
    values.append(load_i64(record, 56))
    values.append(load_i64(record, 40))
    return values


def _group_list(user, group):
    capacity = 16
    while True:
        groups = bytes(capacity * 4)
        address = _k.bytes_address(groups)
        count = stack_alloc(8)
        store_i64(count, 0, capacity)
        result = _k.call(1008, _k.bytes_address(user), group, address, count, 0, 0)
        found = load_i32(count, 0)
        if result >= 0:
            return [load_i32(address, item * 4) & 0xFFFFFFFF for item in range(found)]
        capacity = found if found > capacity else capacity * 2


def _initialize_groups(user, group):
    _k.check(_k.call(1007, _k.bytes_address(user), group, 0, 0, 0, 0))


def _login_name():
    return _filled_name(1009)


def _terminal_name(fd):
    return _filled_name(1015, fd)


def _lock_range(fd, command, length):
    return _k.system_call(1028, fd, command, length)


def _add_nice(increment):
    value = stack_alloc(8)
    _k.check(_k.call(1027, increment, value, 0, 0, 0, 0))
    return load_i64(value, 0)


def sendfile(out_fd, in_fd, offset, count, headers=(), trailers=(), flags=0):
    """Copy count bytes from file descriptor in_fd to file descriptor out_fd."""
    target = _k.int_argument(out_fd)
    source = _k.int_argument(in_fd)
    position = _k.integer(offset)
    size = _k.integer(count)
    options = _k.int_argument(flags)
    before = None
    after = None
    lengths = stack_alloc(16)
    record = stack_alloc(32)  # struct sf_hdtr
    try:
        extra = 0
        if headers is not None and len(headers):
            before = _k.Buffers(headers, False)
            # The count of Darwin's call includes the headers.
            extra = before.total
        if trailers is not None and len(trailers):
            after = _k.Buffers(trailers, False)
        store_i64(record, 0, 0 if before is None else before.address)
        store_i64(record, 8, 0 if before is None else before.count)
        store_i64(record, 16, 0 if after is None else after.address)
        store_i64(record, 24, 0 if after is None else after.count)
        while True:
            store_i64(lengths, 0, size + extra)
            result = _k.system_call(1031, source, target, position, lengths,
                                 0 if before is None and after is None else record, options)
            sent = load_i64(lengths, 0)
            if result < 0:
                # A part was sent before the call would have waited.
                if (result == -35 or result == -16) and sent != 0:
                    return sent
                _k.fail(result)
            return sent
    finally:
        if before is not None:
            before.release()
        if after is not None:
            after.release()
