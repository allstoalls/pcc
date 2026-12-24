"""The Linux side of ``posix``: constants, name tables, and the operations that
the kernel does not have as one system call and a C library composes."""
from pcc.unsafe import load_i8, load_i32, load_i64, stack_alloc, store_i32, store_i64, strlen
from pcc.unsafe import target_platform_machine

import _posixcall as _k

_ARM = load_i8(target_platform_machine(), 0) == 97

CLD_CONTINUED = 6
CLD_DUMPED = 3
CLD_EXITED = 1
CLD_KILLED = 2
CLD_STOPPED = 5
CLD_TRAPPED = 4
CLONE_FILES = 0x400
CLONE_FS = 0x200
CLONE_NEWCGROUP = 0x2000000
CLONE_NEWIPC = 0x8000000
CLONE_NEWNET = 0x40000000
CLONE_NEWNS = 0x20000
CLONE_NEWPID = 0x20000000
CLONE_NEWTIME = 0x80
CLONE_NEWUSER = 0x10000000
CLONE_NEWUTS = 0x4000000
CLONE_SIGHAND = 0x800
CLONE_SYSVSEM = 0x40000
CLONE_THREAD = 0x10000
CLONE_VM = 0x100
EFD_CLOEXEC = 0x80000
EFD_NONBLOCK = 0x800
EFD_SEMAPHORE = 1
F_LOCK = 1
F_TEST = 3
F_TLOCK = 2
F_ULOCK = 0
GRND_NONBLOCK = 1
GRND_RANDOM = 2
MFD_ALLOW_SEALING = 2
MFD_CLOEXEC = 1
MFD_HUGETLB = 4
MFD_HUGE_16GB = -2013265920
MFD_HUGE_16MB = 1610612736
MFD_HUGE_1GB = 2013265920
MFD_HUGE_1MB = 1342177280
MFD_HUGE_256MB = 1879048192
MFD_HUGE_2GB = -2080374784
MFD_HUGE_2MB = 1409286144
MFD_HUGE_32MB = 1677721600
MFD_HUGE_512KB = 1275068416
MFD_HUGE_512MB = 1946157056
MFD_HUGE_64KB = 1073741824
MFD_HUGE_8MB = 1543503872
MFD_HUGE_MASK = 63
MFD_HUGE_SHIFT = 26
NGROUPS_MAX = 65536
NODEV = 0xFFFFFFFFFFFFFFFF
O_ACCMODE = 3
O_APPEND = 0x400
O_ASYNC = 0x2000
O_CLOEXEC = 0x80000
O_CREAT = 0x40
O_DIRECT = 0x10000 if _ARM else 0x4000
O_DIRECTORY = 0x4000 if _ARM else 0x10000
O_DSYNC = 0x1000
O_EXCL = 0x80
O_FSYNC = 0x101000
O_LARGEFILE = 0
O_NDELAY = 0x800
O_NOATIME = 0x40000
O_NOCTTY = 0x100
O_NOFOLLOW = 0x8000 if _ARM else 0x20000
O_NONBLOCK = 0x800
O_PATH = 0x200000
O_RDONLY = 0
O_RDWR = 2
O_RSYNC = 0x101000
O_SYNC = 0x101000
O_TMPFILE = 0x400000 | O_DIRECTORY
O_TRUNC = 0x200
O_WRONLY = 1
PIDFD_NONBLOCK = 0x800
POSIX_FADV_DONTNEED = 4
POSIX_FADV_NOREUSE = 5
POSIX_FADV_NORMAL = 0
POSIX_FADV_RANDOM = 1
POSIX_FADV_SEQUENTIAL = 2
POSIX_FADV_WILLNEED = 3
POSIX_SPAWN_CLOSE = 1
POSIX_SPAWN_CLOSEFROM = 3
POSIX_SPAWN_DUP2 = 2
POSIX_SPAWN_OPEN = 0
PRIO_PGRP = 1
PRIO_PROCESS = 0
PRIO_USER = 2
P_ALL = 0
P_PGID = 2
P_PID = 1
P_PIDFD = 3
RTLD_DEEPBIND = 8
RTLD_GLOBAL = 256
RTLD_LAZY = 1
RTLD_LOCAL = 0
RTLD_NODELETE = 4096
RTLD_NOLOAD = 4
RTLD_NOW = 2
RWF_APPEND = 16
RWF_DSYNC = 2
RWF_HIPRI = 1
RWF_NOWAIT = 8
RWF_SYNC = 4
SCHED_BATCH = 3
SCHED_DEADLINE = 6
SCHED_FIFO = 1
SCHED_IDLE = 5
SCHED_OTHER = 0
SCHED_RESET_ON_FORK = 1073741824
SCHED_RR = 2
SEEK_DATA = 3
SEEK_HOLE = 4
SPLICE_F_MORE = 4
SPLICE_F_MOVE = 1
SPLICE_F_NONBLOCK = 2
ST_APPEND = 256
ST_MANDLOCK = 64
ST_NOATIME = 1024
ST_NODEV = 4
ST_NODIRATIME = 2048
ST_NOEXEC = 8
ST_NOSUID = 2
ST_RDONLY = 1
ST_RELATIME = 4096
ST_SYNCHRONOUS = 16
ST_WRITE = 128
TFD_CLOEXEC = 0x80000
TFD_NONBLOCK = 0x800
TFD_TIMER_ABSTIME = 1
TFD_TIMER_CANCEL_ON_SET = 2
WCONTINUED = 8
WEXITED = 4
WNOHANG = 1
WNOWAIT = 16777216
WSTOPPED = 2
WUNTRACED = 2
XATTR_CREATE = 1
XATTR_REPLACE = 2
XATTR_SIZE_MAX = 65536
sysconf_names = {
    "SC_ARG_MAX": 0, "SC_CHILD_MAX": 1, "SC_CLK_TCK": 2, "SC_NGROUPS_MAX": 3,
    "SC_OPEN_MAX": 4, "SC_STREAM_MAX": 5, "SC_TZNAME_MAX": 6,
    "SC_JOB_CONTROL": 7, "SC_SAVED_IDS": 8, "SC_REALTIME_SIGNALS": 9,
    "SC_PRIORITY_SCHEDULING": 10, "SC_TIMERS": 11, "SC_ASYNCHRONOUS_IO": 12,
    "SC_PRIORITIZED_IO": 13, "SC_SYNCHRONIZED_IO": 14, "SC_FSYNC": 15,
    "SC_MAPPED_FILES": 16, "SC_MEMLOCK": 17, "SC_MEMLOCK_RANGE": 18,
    "SC_MEMORY_PROTECTION": 19, "SC_MESSAGE_PASSING": 20, "SC_SEMAPHORES": 21,
    "SC_SHARED_MEMORY_OBJECTS": 22, "SC_AIO_LISTIO_MAX": 23, "SC_AIO_MAX": 24,
    "SC_AIO_PRIO_DELTA_MAX": 25, "SC_DELAYTIMER_MAX": 26, "SC_MQ_OPEN_MAX":
    27, "SC_MQ_PRIO_MAX": 28, "SC_VERSION": 29, "SC_PAGESIZE": 30,
    "SC_RTSIG_MAX": 31, "SC_SEM_NSEMS_MAX": 32, "SC_SEM_VALUE_MAX": 33,
    "SC_SIGQUEUE_MAX": 34, "SC_TIMER_MAX": 35, "SC_BC_BASE_MAX": 36,
    "SC_BC_DIM_MAX": 37, "SC_BC_SCALE_MAX": 38, "SC_BC_STRING_MAX": 39,
    "SC_COLL_WEIGHTS_MAX": 40, "SC_EXPR_NEST_MAX": 42, "SC_LINE_MAX": 43,
    "SC_RE_DUP_MAX": 44, "SC_2_VERSION": 46, "SC_2_C_BIND": 47, "SC_2_C_DEV":
    48, "SC_2_FORT_DEV": 49, "SC_2_FORT_RUN": 50, "SC_2_SW_DEV": 51,
    "SC_2_LOCALEDEF": 52, "SC_PII": 53, "SC_PII_XTI": 54, "SC_PII_SOCKET": 55,
    "SC_PII_INTERNET": 56, "SC_PII_OSI": 57, "SC_POLL": 58, "SC_SELECT": 59,
    "SC_IOV_MAX": 60, "SC_PII_INTERNET_STREAM": 61, "SC_PII_INTERNET_DGRAM":
    62, "SC_PII_OSI_COTS": 63, "SC_PII_OSI_CLTS": 64, "SC_PII_OSI_M": 65,
    "SC_T_IOV_MAX": 66, "SC_THREADS": 67, "SC_THREAD_SAFE_FUNCTIONS": 68,
    "SC_GETGR_R_SIZE_MAX": 69, "SC_GETPW_R_SIZE_MAX": 70, "SC_LOGIN_NAME_MAX":
    71, "SC_TTY_NAME_MAX": 72, "SC_THREAD_DESTRUCTOR_ITERATIONS": 73,
    "SC_THREAD_KEYS_MAX": 74, "SC_THREAD_STACK_MIN": 75,
    "SC_THREAD_THREADS_MAX": 76, "SC_THREAD_ATTR_STACKADDR": 77,
    "SC_THREAD_ATTR_STACKSIZE": 78, "SC_THREAD_PRIORITY_SCHEDULING": 79,
    "SC_THREAD_PRIO_INHERIT": 80, "SC_THREAD_PRIO_PROTECT": 81,
    "SC_THREAD_PROCESS_SHARED": 82, "SC_NPROCESSORS_CONF": 83,
    "SC_NPROCESSORS_ONLN": 84, "SC_PHYS_PAGES": 85, "SC_AVPHYS_PAGES": 86,
    "SC_ATEXIT_MAX": 87, "SC_PASS_MAX": 88, "SC_XOPEN_VERSION": 89,
    "SC_XOPEN_XCU_VERSION": 90, "SC_XOPEN_UNIX": 91, "SC_XOPEN_CRYPT": 92,
    "SC_XOPEN_ENH_I18N": 93, "SC_XOPEN_SHM": 94, "SC_2_CHAR_TERM": 95,
    "SC_2_UPE": 97, "SC_XOPEN_XPG2": 98, "SC_XOPEN_XPG3": 99, "SC_XOPEN_XPG4":
    100, "SC_CHAR_BIT": 101, "SC_CHAR_MAX": 102, "SC_CHAR_MIN": 103,
    "SC_INT_MAX": 104, "SC_INT_MIN": 105, "SC_LONG_BIT": 106, "SC_WORD_BIT":
    107, "SC_MB_LEN_MAX": 108, "SC_NZERO": 109, "SC_SSIZE_MAX": 110,
    "SC_SCHAR_MAX": 111, "SC_SCHAR_MIN": 112, "SC_SHRT_MAX": 113,
    "SC_SHRT_MIN": 114, "SC_UCHAR_MAX": 115, "SC_UINT_MAX": 116,
    "SC_ULONG_MAX": 117, "SC_USHRT_MAX": 118, "SC_NL_ARGMAX": 119,
    "SC_NL_LANGMAX": 120, "SC_NL_MSGMAX": 121, "SC_NL_NMAX": 122,
    "SC_NL_SETMAX": 123, "SC_NL_TEXTMAX": 124, "SC_XBS5_ILP32_OFF32": 125,
    "SC_XBS5_ILP32_OFFBIG": 126, "SC_XBS5_LP64_OFF64": 127,
    "SC_XBS5_LPBIG_OFFBIG": 128, "SC_XOPEN_LEGACY": 129, "SC_XOPEN_REALTIME":
    130, "SC_XOPEN_REALTIME_THREADS": 131, "SC_PAGE_SIZE": 30,
    "SC_SS_REPL_MAX": 241, "SC_MINSIGSTKSZ": 249
}
confstr_names = {
    "CS_PATH": 0, "CS_GNU_LIBC_VERSION": 2, "CS_GNU_LIBPTHREAD_VERSION": 3,
    "CS_LFS_CFLAGS": 1000, "CS_LFS_LDFLAGS": 1001, "CS_LFS_LIBS": 1002,
    "CS_LFS_LINTFLAGS": 1003, "CS_LFS64_CFLAGS": 1004, "CS_LFS64_LDFLAGS":
    1005, "CS_LFS64_LIBS": 1006, "CS_LFS64_LINTFLAGS": 1007,
    "CS_XBS5_ILP32_OFF32_CFLAGS": 1100, "CS_XBS5_ILP32_OFF32_LDFLAGS": 1101,
    "CS_XBS5_ILP32_OFF32_LIBS": 1102, "CS_XBS5_ILP32_OFF32_LINTFLAGS": 1103,
    "CS_XBS5_ILP32_OFFBIG_CFLAGS": 1104, "CS_XBS5_ILP32_OFFBIG_LDFLAGS": 1105,
    "CS_XBS5_ILP32_OFFBIG_LIBS": 1106, "CS_XBS5_ILP32_OFFBIG_LINTFLAGS": 1107,
    "CS_XBS5_LP64_OFF64_CFLAGS": 1108, "CS_XBS5_LP64_OFF64_LDFLAGS": 1109,
    "CS_XBS5_LP64_OFF64_LIBS": 1110, "CS_XBS5_LP64_OFF64_LINTFLAGS": 1111,
    "CS_XBS5_LPBIG_OFFBIG_CFLAGS": 1112, "CS_XBS5_LPBIG_OFFBIG_LDFLAGS": 1113,
    "CS_XBS5_LPBIG_OFFBIG_LIBS": 1114, "CS_XBS5_LPBIG_OFFBIG_LINTFLAGS": 1115
}
pathconf_names = {
    "PC_LINK_MAX": 0, "PC_MAX_CANON": 1, "PC_MAX_INPUT": 2, "PC_NAME_MAX": 3,
    "PC_PATH_MAX": 4, "PC_PIPE_BUF": 5, "PC_CHOWN_RESTRICTED": 6,
    "PC_NO_TRUNC": 7, "PC_VDISABLE": 8, "PC_SYNC_IO": 9, "PC_ASYNC_IO": 10,
    "PC_PRIO_IO": 11, "PC_SOCK_MAXBUF": 12, "PC_FILESIZEBITS": 13,
    "PC_REC_INCR_XFER_SIZE": 14, "PC_REC_MAX_XFER_SIZE": 15,
    "PC_REC_MIN_XFER_SIZE": 16, "PC_REC_XFER_ALIGN": 17, "PC_ALLOC_SIZE_MIN":
    18, "PC_SYMLINK_MAX": 19
}
_have_functions = [
    "HAVE_FACCESSAT", "HAVE_FCHDIR", "HAVE_FCHMOD", "HAVE_FCHMODAT",
    "HAVE_FCHOWN", "HAVE_FCHOWNAT", "HAVE_FEXECVE", "HAVE_FDOPENDIR",
    "HAVE_FPATHCONF", "HAVE_FSTATAT", "HAVE_FSTATVFS", "HAVE_FTRUNCATE",
    "HAVE_FUTIMENS", "HAVE_LINKAT", "HAVE_LCHOWN", "HAVE_LSTAT",
    "HAVE_LUTIMES", "HAVE_MEMFD_CREATE", "HAVE_MKDIRAT", "HAVE_MKFIFOAT",
    "HAVE_MKNODAT", "HAVE_OPENAT", "HAVE_READLINKAT", "HAVE_RENAMEAT",
    "HAVE_SYMLINKAT", "HAVE_UNLINKAT", "HAVE_UTIMENSAT"
]

# What sysconf answers for the values that never change on Linux. The names
# that are absent here and in _sysconf_value have no limit: the result is -1.
_POSIX = 200809
_FIXED = {
    2: 100, 3: 65536, 5: 16, 7: 1, 8: 1, 9: _POSIX, 10: _POSIX, 11: _POSIX, 12: _POSIX,
    13: _POSIX, 14: _POSIX, 15: _POSIX, 16: _POSIX, 17: _POSIX, 18: _POSIX, 19: _POSIX,
    20: _POSIX, 21: _POSIX, 22: _POSIX, 25: 20, 26: 2147483647, 28: 32768, 29: _POSIX,
    31: 32, 33: 2147483647, 36: 99, 37: 2048, 38: 99, 39: 1000, 40: 255, 42: 32,
    43: 2048, 44: 32767, 46: _POSIX, 47: _POSIX, 48: _POSIX, 52: _POSIX, 60: 1024,
    67: _POSIX, 68: _POSIX, 69: 1024, 70: 1024, 71: 256, 72: 32, 73: 4, 74: 1024,
    75: 16384, 77: _POSIX, 78: _POSIX, 79: _POSIX, 80: _POSIX, 81: _POSIX, 82: _POSIX,
    87: 2147483647, 89: 700, 90: 4, 91: 1, 92: 1, 93: 1, 94: 1, 95: _POSIX,
    101: 8, 102: 127, 103: -128, 104: 2147483647, 105: -2147483648, 106: 64, 107: 32,
    108: 16, 109: 20, 110: 9223372036854775807, 111: 127, 112: -128, 113: 32767,
    114: -32768, 115: 255, 116: 4294967295, 117: -1, 118: 65535, 119: 4096,
    120: 2048, 121: 2147483647, 122: 2147483647, 123: 2147483647, 124: 2147483647,
    127: 1, 129: 1, 130: 1, 131: 1,
}


def _file_text(name):
    """The bytes of a small file, or None when it cannot be read."""
    fd = _k.system_call(257, _k.AT_FDCWD, _k.bytes_address(name), 0x80000)
    if fd < 0:
        return None
    buffer = stack_alloc(4096)
    parts = []
    while True:
        size = _k.system_call(0, fd, buffer, 4096)
        if size <= 0:
            break
        parts.append(_k.new_bytes(buffer, size))
    _k.call(3, fd, 0, 0, 0, 0, 0)
    return b"".join(parts)


def _limit(resource):
    record = stack_alloc(16)
    if _k.call(302, 0, resource, 0, record, 0, 0) < 0:
        return -1
    return load_i64(record, 0)


def _memory_pages(name):
    text = _file_text(b"/proc/meminfo")
    if text is not None:
        for line in text.split(b"\n"):
            if line.startswith(name):
                return int(line.split()[1]) * 1024 // _k.page_size()
    return -1


def _sysconf_value(number):
    value = _FIXED.get(number)
    if value is not None:
        return value
    if number == 0:  # ARG_MAX: a quarter of the stack limit
        stack = _limit(3)
        return max(stack // 4, 131072) if stack > 0 else 2097152
    if number == 1:
        return _limit(6)
    if number == 4:
        return _limit(7)
    if number == 30:
        return _k.page_size()
    if number == 34:
        return _limit(11)
    if number == 83:
        text = _file_text(b"/sys/devices/system/cpu/possible")
        if text is not None:
            count = 0
            for part in text.strip().split(b","):
                ends = part.split(b"-")
                count += int(ends[-1]) - int(ends[0]) + 1
            return count
        number = 84
    if number == 84:
        text = _file_text(b"/proc/stat")
        count = 0
        if text is not None:
            for line in text.split(b"\n"):
                if line.startswith(b"cpu") and line[3:4].isdigit():
                    count += 1
        return count or 1
    if number == 85:
        return _memory_pages(b"MemTotal:")
    if number == 86:
        return _memory_pages(b"MemAvailable:")
    if number == 249:
        return 4720 if _ARM else 1776
    if number < 0 or number > 255:
        _k.fail(-22)
    return -1


def _confstr_value(number):
    if number == 0:
        return "/bin:/usr/bin"
    if number in confstr_names.values():
        return ""
    _k.fail(-22)


def _pathconf_value(name, number):
    """The limit and 0, or 0 and a negative errno; ``name`` is a path in bytes
    or a descriptor. The limits are those of the file system."""
    values = _statvfs_values(name)
    if isinstance(values, int):
        return 0, values
    if number == 0:
        return (65000 if values[11] == 0xEF53 else 127), 0
    if number == 3:
        return values[9], 0
    fixed = {1: 255, 2: 255, 4: 4096, 5: 4096, 6: 1, 7: 1, 8: 0, 13: 64, 19: -1,
             14: values[1], 15: -1, 16: values[1], 17: values[1], 18: values[1]}
    if number < 0 or number > 20:
        return 0, -22
    return fixed.get(number, -1), 0


def _load_averages():
    text = _file_text(b"/proc/loadavg")
    if text is None:
        return None
    parts = text.split()
    return float(parts[0]), float(parts[1]), float(parts[2])


def _statvfs_values(name):
    # struct statfs of the 64-bit kernels, twelve words of eight bytes.
    record = stack_alloc(120)
    if isinstance(name, int):
        result = _k.system_call(138, name, record)
    else:
        result = _k.system_call(137, _k.bytes_address(name), record)
    if result < 0:
        return result
    # The kernel marks a valid flag word with 0x20, which statvfs clears.
    return [load_i64(record, 8), load_i64(record, 72) or load_i64(record, 8),
            load_i64(record, 16), load_i64(record, 24), load_i64(record, 32),
            load_i64(record, 40), load_i64(record, 48), load_i64(record, 48),
            load_i64(record, 80) & ~0x20, load_i64(record, 64),
            load_i64(record, 56) & 0xFFFFFFFFFFFFFFFF, load_i64(record, 0)]


def _group_list(user, group):
    groups = [group & 0xFFFFFFFF]
    text = _file_text(b"/etc/group")
    if text is not None:
        for line in text.split(b"\n"):
            fields = line.split(b":")
            if len(fields) >= 4 and user in fields[3].split(b",") and fields[2].isdigit():
                number = int(fields[2])
                if number not in groups:
                    groups.append(number)
    return groups


def _initialize_groups(user, group):
    groups = _group_list(user, group)
    storage = bytes(len(groups) * 4)
    address = _k.bytes_address(storage)
    for item in range(len(groups)):
        store_i32(address, item * 4, groups[item])
    _k.check(_k.call(116, len(groups), address, 0, 0, 0, 0))


def _login_name():
    # The kernel keeps the user that a login gave the session to.
    text = _file_text(b"/proc/self/loginuid")
    if text is None or not text.strip().isdigit() or int(text) == 4294967295:
        _k.fail(-6)  # ENXIO
    owner = text.strip()
    accounts = _file_text(b"/etc/passwd")
    if accounts is not None:
        for line in accounts.split(b"\n"):
            fields = line.split(b":")
            if len(fields) > 2 and fields[2] == owner:
                return fields[0].decode("utf-8", "surrogateescape")
    _k.fail(-6)


def _terminal_name(fd):
    state = stack_alloc(64)
    _k.check(_k.call(1040, fd, state, 0, 0, 0, 0))
    link = b"/proc/self/fd/" + str(fd).encode()
    text = stack_alloc(4096)
    size = _k.check(_k.call(267, _k.AT_FDCWD, _k.bytes_address(link), text, 4096, 0, 0))
    name = _k.new_bytes(text, size)
    if not name.startswith(b"/dev/"):
        _k.fail(-19)  # ENODEV
    return name.decode("utf-8", "surrogateescape")


def _pseudo_terminal_name(fd):
    number = stack_alloc(8)
    _k.check(_k.call(16, fd, 0x80045430, number, 0, 0, 0))  # TIOCGPTN
    return "/dev/pts/" + str(load_i32(number, 0))


def _prepare_pseudo_terminal(fd):
    _k.check(_k.call(1019, fd, 0, 0, 0, 0, 0))


def _lock_range(fd, command, length):
    record = stack_alloc(32)  # struct flock: type, origin, start, length, owner
    store_i64(record, 8, 0)
    store_i64(record, 16, length)
    store_i64(record, 24, 0)
    write_lock = 1 | 1 << 16  # F_WRLCK, SEEK_CUR
    if command == 3:
        store_i64(record, 0, 1 << 16)  # F_RDLCK
        result = _k.system_call(72, fd, 5, record)  # F_GETLK
        if result < 0:
            return result
        if load_i32(record, 0) & 0xFFFF == 2 or load_i32(record, 24) == _k.call(39, 0, 0, 0, 0, 0, 0):
            return 0
        return -13  # EACCES
    if command == 0:
        store_i64(record, 0, 2 | 1 << 16)  # F_UNLCK
        return _k.system_call(72, fd, 6, record)
    if command == 1 or command == 2:
        store_i64(record, 0, write_lock)
        return _k.system_call(72, fd, 7 if command == 1 else 6, record)
    return -22


def _add_nice(increment):
    value = stack_alloc(8)
    _k.check(_k.call(140, 0, 0, value, 0, 0, 0))
    wanted = min(max(load_i64(value, 0) + increment, -20), 19)
    result = _k.call(141, 0, 0, wanted, 0, 0, 0)
    if result == -13:
        result = -1  # nice reports EPERM
    _k.check(result)
    return wanted


def _close_range(first, last):
    if first < 0:
        first = 0
    if first <= last and _k.call(436, first, last, 0, 0, 0, 0) == -38:
        while first <= last:
            _k.call(3, first, 0, 0, 0, 0, 0)
            first += 1


def _directory_entries(fd):
    """[(name in bytes, type, inode)] of an open directory. Closes ``fd``."""
    entries = []
    storage = bytes(32768)
    buffer = _k.bytes_address(storage)
    while True:
        size = _k.system_call(217, fd, buffer, 32768)
        if size <= 0:
            break
        offset = 0
        while offset < size:
            # struct linux_dirent64: inode, offset, length, type, name.
            record = buffer + offset
            name = _k.new_bytes(record + 19, strlen(record + 19))
            if name != b"." and name != b"..":
                entries.append((name, load_i8(record, 18) & 255,
                                load_i64(record, 0) & 0xFFFFFFFFFFFFFFFF))
            offset += load_i32(record, 16) & 0xFFFF
    _k.call(3, fd, 0, 0, 0, 0, 0)
    return size if size < 0 else entries


def _unsigned(value, name):
    number = _k.index(value)
    if number < -1:
        raise OverflowError("can't convert negative int to unsigned")
    if number > 0xFFFFFFFFFFFFFFFF:
        raise OverflowError("int too big to convert")
    if number > 0xFFFFFFFF and name != "dev_t":
        raise OverflowError("Python int too large to convert to C " + name)
    return number


def major(device, /):
    """Extracts a device major number from a raw device number."""
    number = _unsigned(device, "dev_t") & 0xFFFFFFFFFFFFFFFF
    return (number >> 8 & 0xFFF) | (number >> 32 & 0xFFFFF000)


def minor(device, /):
    """Extracts a device minor number from a raw device number."""
    number = _unsigned(device, "dev_t") & 0xFFFFFFFFFFFFFFFF
    return (number & 0xFF) | (number >> 12 & 0xFFFFFF00)


def makedev(major, minor, /):
    """Composes a raw device number from the major and minor device numbers."""
    first = _unsigned(major, "unsigned int") & 0xFFFFFFFF
    second = _unsigned(minor, "unsigned int") & 0xFFFFFFFF
    return ((first & 0xFFFFF000) << 32 | (first & 0xFFF) << 8
            | (second & 0xFFFFFF00) << 12 | second & 0xFF)


def sendfile(out_fd, in_fd, offset, count):
    """Copy count bytes from file descriptor in_fd to file descriptor out_fd."""
    target = _k.int_argument(out_fd)
    source = _k.int_argument(in_fd)
    if offset is None:
        return _k.check(_k.system_call(40, target, source, 0, _k.size_integer(count)))
    position = stack_alloc(8)
    store_i64(position, 0, _k.integer(offset))
    return _k.check(_k.system_call(40, target, source, position, _k.size_integer(count)))


def fdatasync(fd):
    """Force write of fd to disk without forcing update of metadata."""
    _k.check(_k.system_call(75, _k.fileno(fd)))


def pipe2(flags, /):
    """Create a pipe with flags set atomically."""
    pair = stack_alloc(8)
    _k.check(_k.call(293, pair, _k.int_argument(flags), 0, 0, 0, 0))
    return load_i32(pair, 0), load_i32(pair, 4)


def posix_fallocate(fd, offset, length, /):
    """Ensure a file has allocated at least a particular number of bytes on disk."""
    _k.check(_k.system_call(285, _k.int_argument(fd), 0, _k.integer(offset), _k.integer(length)))


def posix_fadvise(fd, offset, length, advice, /):
    """Announce an intention to access data in a specific pattern."""
    _k.check(_k.system_call(221, _k.int_argument(fd), _k.integer(offset), _k.integer(length),
                      _k.int_argument(advice)))


def copy_file_range(src, dst, count, offset_src=None, offset_dst=None):
    """Copy count bytes from one file descriptor to another."""
    return _transfer(326, src, dst, count, offset_src, offset_dst, 0)


def splice(src, dst, count, offset_src=None, offset_dst=None, flags=0):
    """Transfer count bytes from one pipe to a descriptor or vice versa."""
    return _transfer(275, src, dst, count, offset_src, offset_dst, flags)


def _transfer(number, src, dst, count, offset_src, offset_dst, flags):
    if count < 0:
        raise ValueError("negative value for 'count' not allowed")
    positions = stack_alloc(16)
    first = 0
    second = 0
    if offset_src is not None:
        store_i64(positions, 0, _k.integer(offset_src))
        first = positions
    if offset_dst is not None:
        store_i64(positions, 8, _k.integer(offset_dst))
        second = positions + 8
    return _k.check(_k.system_call(number, _k.int_argument(src), first, _k.int_argument(dst), second,
                             _k.size_integer(count), _k.int_argument(flags)))


def getrandom(size, flags=0):
    """Obtain a series of random bytes."""
    length = _k.size_integer(size)
    if length < 0:
        _k.fail(-22)
    storage = bytes(length)
    result = _k.check(_k.system_call(318, _k.bytes_address(storage), length, _k.int_argument(flags)))
    return storage[:result]


def memfd_create(name, flags=1):
    text = _k.encoded(name, "memfd_create", "name")
    return _k.check(_k.call(319, _k.bytes_address(text), _k.int_argument(flags), 0, 0, 0, 0))


def eventfd(initval, flags=0x80000):
    """Creates and returns an event notification file descriptor."""
    return _k.check(_k.call(290, _k.index(initval), _k.int_argument(flags), 0, 0, 0, 0))


def eventfd_read(fd):
    """Read eventfd value"""
    value = stack_alloc(8)
    _k.check(_k.system_call(0, _k.int_argument(fd), value, 8))
    return load_i64(value, 0) & 0xFFFFFFFFFFFFFFFF


def eventfd_write(fd, value):
    """Write eventfd value."""
    word = int(value).to_bytes(8, "little")
    _k.check(_k.system_call(1, _k.int_argument(fd), _k.bytes_address(word), 8))


def pidfd_open(pid, flags=0):
    """Return a file descriptor referring to the process *pid*."""
    return _k.check(_k.call(434, _k.int_argument(pid), _k.int_argument(flags), 0, 0, 0, 0))


def setns(fd, nstype=0):
    """Move the calling thread into different namespaces."""
    _k.check(_k.call(308, _k.fileno(fd), _k.int_argument(nstype), 0, 0, 0, 0))


def unshare(flags):
    """Disassociate parts of a process (or thread) execution context."""
    _k.check(_k.call(272, _k.int_argument(flags), 0, 0, 0, 0, 0))


def _three_identifiers(number):
    values = stack_alloc(16)
    _k.check(_k.call(number, values, values + 4, values + 8, 0, 0, 0))
    return (load_i32(values, 0) & 0xFFFFFFFF, load_i32(values, 4) & 0xFFFFFFFF,
            load_i32(values, 8) & 0xFFFFFFFF)


def getresuid():
    """Return a tuple of the current process's real, effective, and saved user ids."""
    return _three_identifiers(118)


def getresgid():
    """Return a tuple of the current process's real, effective, and saved group ids."""
    return _three_identifiers(120)


def setresuid(ruid, euid, suid, /):
    """Set the current process's real, effective, and saved user ids."""
    _k.check(_k.call(117, _k.identifier(ruid, "uid"), _k.identifier(euid, "uid"),
               _k.identifier(suid, "uid"), 0, 0, 0))


def setresgid(rgid, egid, sgid, /):
    """Set the current process's real, effective, and saved group ids."""
    _k.check(_k.call(119, _k.identifier(rgid, "gid"), _k.identifier(egid, "gid"),
               _k.identifier(sgid, "gid"), 0, 0, 0))


def _extended_attribute(path, function, follow_symlinks, variants):
    """The number of a call and its first operand: a path, a link or an fd."""
    if _k.names_descriptor(path):
        if not follow_symlinks:
            raise ValueError(function + ": cannot use fd and follow_symlinks together")
        return variants[2], None, _k.path_descriptor(path)
    name = _k.encoded(path, function, "path", "string, bytes, os.PathLike or integer")
    return variants[0 if follow_symlinks else 1], name, 0


def getxattr(path, attribute, *, follow_symlinks=True):
    """Return the value of extended attribute attribute on path."""
    number, name, operand = _extended_attribute(path, "getxattr", follow_symlinks, (191, 192, 193))
    key = _k.encoded(attribute, "getxattr", "attribute")
    while True:
        if name is not None:
            operand = _k.bytes_address(name)
        size = _k.system_call(number, operand, _k.bytes_address(key), 0, 0)
        if size < 0:
            _k.fail(size, _k.shown(path))
        value = bytes(size)
        result = _k.system_call(number, operand, _k.bytes_address(key), _k.bytes_address(value), size)
        if result == -34:  # ERANGE: it grew in between
            continue
        if result < 0:
            _k.fail(result, _k.shown(path))
        return value[:result]


def setxattr(path, attribute, value, flags=0, *, follow_symlinks=True):
    """Set extended attribute attribute on path to value."""
    number, name, operand = _extended_attribute(path, "setxattr", follow_symlinks, (188, 189, 190))
    key = _k.encoded(attribute, "setxattr", "attribute")
    data = _k.Buffers((value,), False)
    try:
        if name is not None:
            operand = _k.bytes_address(name)
        result = _k.system_call(number, operand, _k.bytes_address(key), data.data(), data.total,
                             _k.int_argument(flags))
    finally:
        data.release()
    if result < 0:
        _k.fail(result, _k.shown(path))


def removexattr(path, attribute, *, follow_symlinks=True):
    """Remove extended attribute attribute on path."""
    number, name, operand = _extended_attribute(path, "removexattr", follow_symlinks, (197, 198, 199))
    key = _k.encoded(attribute, "removexattr", "attribute")
    if name is not None:
        operand = _k.bytes_address(name)
    result = _k.system_call(number, operand, _k.bytes_address(key))
    if result < 0:
        _k.fail(result, _k.shown(path))


def listxattr(path=None, *, follow_symlinks=True):
    """Return a list of extended attributes on path."""
    target = "." if path is None else path
    number, name, operand = _extended_attribute(target, "listxattr", follow_symlinks, (194, 195, 196))
    while True:
        if name is not None:
            operand = _k.bytes_address(name)
        size = _k.system_call(number, operand, 0, 0)
        if size < 0:
            _k.fail(size, _k.shown(target))
        value = bytes(size)
        result = _k.system_call(number, operand, _k.bytes_address(value), size)
        if result == -34:
            continue
        if result < 0:
            _k.fail(result, _k.shown(target))
        return [item.decode("utf-8", "surrogateescape") for item in value[:result].split(b"\0")[:-1]]


class sched_param(tuple):
    """Currently has only one field: sched_priority"""
    __slots__ = ()
    n_fields = 1
    n_sequence_fields = 1
    n_unnamed_fields = 0

    def __new__(cls, sched_priority):
        return tuple.__new__(cls, (sched_priority,))

    @property
    def sched_priority(self):
        return self[0]

    def __repr__(self):
        return "posix.sched_param(sched_priority=" + repr(self[0]) + ")"

    def __reduce__(self):
        return type(self), (self[0],)


def _priority_record(value, record):
    if not isinstance(value, sched_param):
        raise TypeError("must have a sched_param object")
    store_i32(record, 0, _k.int_argument(value[0]))


def sched_getparam(pid, /):
    """Returns scheduling parameters for the process identified by pid."""
    record = stack_alloc(8)
    _k.check(_k.call(143, _k.int_argument(pid), record, 0, 0, 0, 0))
    return sched_param(load_i32(record, 0))


def sched_setparam(pid, param, /):
    """Set scheduling parameters for the process identified by pid."""
    record = stack_alloc(8)
    _priority_record(param, record)
    _k.check(_k.call(142, _k.int_argument(pid), record, 0, 0, 0, 0))


def sched_getscheduler(pid, /):
    """Get the scheduling policy for the process identified by pid."""
    return _k.check(_k.call(145, _k.int_argument(pid), 0, 0, 0, 0, 0))


def sched_setscheduler(pid, policy, param, /):
    """Set the scheduling policy for the process identified by pid."""
    record = stack_alloc(8)
    _priority_record(param, record)
    _k.check(_k.call(144, _k.int_argument(pid), _k.int_argument(policy), record, 0, 0, 0))


def sched_rr_get_interval(pid, /):
    """Return the round-robin quantum for the process identified by pid, in seconds."""
    record = stack_alloc(16)
    _k.check(_k.call(148, _k.int_argument(pid), record, 0, 0, 0, 0))
    return load_i64(record, 0) + load_i64(record, 8) * 1e-9


def sched_getaffinity(pid, /):
    """Return the affinity of the process identified by pid (or the current process if zero)."""
    process = _k.int_argument(pid)
    size = 128
    while True:
        mask = bytes(size)
        result = _k.call(204, process, size, _k.bytes_address(mask), 0, 0, 0)
        if result != -22 or size >= 1 << 20:
            break
        size *= 2
    _k.check(result)
    found = set()
    for position in range(result):
        word = mask[position]
        for bit in range(8):
            if word >> bit & 1:
                found.add(position * 8 + bit)
    return found


def sched_setaffinity(pid, mask, /):
    """Set the CPU affinity of the process identified by pid to mask."""
    process = _k.int_argument(pid)
    processors = []
    for item in mask:
        number = _k.int_argument(item)
        if number < 0:
            raise ValueError("negative CPU number")
        processors.append(number)
    words = bytearray(max(processors, default=0) // 64 * 8 + 8)
    for number in processors:
        words[number // 8] |= 1 << number % 8
    value = bytes(words)
    _k.check(_k.call(203, process, len(value), _k.bytes_address(value), 0, 0, 0))
