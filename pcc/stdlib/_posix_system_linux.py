"""The Linux side of the calls of ``_posix_system``."""
from pcc.extern import c_int, extern
from pcc.unsafe import load_i32, load_i64, stack_alloc, store_i32, store_i64

import _posixcall as _k
from _posix_linux import _ARM, makedev

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

_page_size = extern("getpagesize", (), c_int)

AT_NO_AUTOMOUNT = 0x800
AT_STATX_DONT_SYNC = 0x4000
AT_STATX_FORCE_SYNC = 0x2000
AT_STATX_SYNC_AS_STAT = 0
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
PIDFD_NONBLOCK = 0x800
POSIX_FADV_DONTNEED = 4
POSIX_FADV_NOREUSE = 5
POSIX_FADV_NORMAL = 0
POSIX_FADV_RANDOM = 1
POSIX_FADV_SEQUENTIAL = 2
POSIX_FADV_WILLNEED = 3
PRIO_PGRP = 1
PRIO_PROCESS = 0
PRIO_USER = 2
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
SCHED_NORMAL = 0
SCHED_OTHER = 0
SCHED_RESET_ON_FORK = 1073741824
SCHED_RR = 2
SPLICE_F_MORE = 4
SPLICE_F_MOVE = 1
SPLICE_F_NONBLOCK = 2
STATX_ATIME = 0x20
STATX_BASIC_STATS = 0x7FF
STATX_BLOCKS = 0x400
STATX_BTIME = 0x800
STATX_CTIME = 0x80
STATX_DIOALIGN = 0x2000
STATX_DIO_READ_ALIGN = 0x20000
STATX_GID = 0x10
STATX_INO = 0x100
STATX_MNT_ID = 0x1000
STATX_MNT_ID_UNIQUE = 0x4000
STATX_MODE = 2
STATX_MTIME = 0x40
STATX_NLINK = 4
STATX_SIZE = 0x200
STATX_SUBVOL = 0x8000
STATX_TYPE = 1
STATX_UID = 8
STATX_WRITE_ATOMIC = 0x10000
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
    "SC_EQUIV_CLASS_MAX": 41, "SC_CHARCLASS_NAME_MAX": 45, "SC_UIO_MAXIOV": 60,
    "SC_2_C_VERSION": 96, "SC_MINSIGSTKSZ": 249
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
                return int(line.split()[1]) * 1024 // _page_size()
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
        return _page_size()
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


def _indented(function):
    """Indent the lines after the first as the builtin has them. The compiler removes the margin of a docstring."""
    text = function.__doc__
    if text is not None:
        first, *lines = text.split("\n")
        function.__doc__ = "\n".join([first] + ["  " + line if line else line for line in lines])
    return function


@_indented
def timerfd_create(clockid, /, *, flags=0):
    """Create and return a timer file descriptor.

  clockid
    A valid clock ID constant as timer file descriptor.

    time.CLOCK_REALTIME
    time.CLOCK_MONOTONIC
    time.CLOCK_BOOTTIME
  flags
    0 or a bit mask of os.TFD_NONBLOCK or os.TFD_CLOEXEC.

    os.TFD_NONBLOCK
        If *TFD_NONBLOCK* is set as a flag, read doesn't blocks.
        If *TFD_NONBLOCK* is not set as a flag, read block until the timer fires.

    os.TFD_CLOEXEC
        If *TFD_CLOEXEC* is set as a flag, enable the close-on-exec flag"""
    return _k.check(_k.call(283, _k.int_argument(clockid), _k.index(flags) & 0xFFFFFFFF, 0, 0, 0, 0))


def _timer_seconds(value):
    """Nanoseconds of a time in seconds, rounded down as CPython does here."""
    if type(value) is not float:
        kind = type(value)
        if not hasattr(kind, "__float__") and not hasattr(kind, "__index__"):
            raise TypeError("must be real number, not " + _k.type_name(value))
        value = float(value)
    scaled = value * 1000000000
    if not -9223372036854775808 <= scaled < 9223372036854775808:
        raise OverflowError("timestamp out of range for C PyTime_t")
    result = int(scaled)
    return result - 1 if result > scaled else result


def _timer_nanoseconds(value):
    number = _k.index(value)
    if not -9223372036854775808 <= number <= 9223372036854775807:
        raise OverflowError("int too big to convert")
    return number


def _timer_pair(words, seconds):
    """The next expiration and the interval of a kernel's itimerspec."""
    interval = (load_i64(words, 0), load_i64(words, 8))
    following = (load_i64(words, 16), load_i64(words, 24))
    if seconds:
        return (following[0] + following[1] * 1e-9, interval[0] + interval[1] * 1e-9)
    return (following[0] * 1000000000 + following[1], interval[0] * 1000000000 + interval[1])


def _set_timer(fd, flags, initial, interval, seconds):
    words = stack_alloc(32)
    store_i64(words, 0, interval // 1000000000)
    store_i64(words, 8, interval % 1000000000)
    store_i64(words, 16, initial // 1000000000)
    store_i64(words, 24, initial % 1000000000)
    before = stack_alloc(32)
    _k.check(_k.system_call(286, fd, flags, words, before))
    return _timer_pair(before, seconds)


def _get_timer(fd, seconds):
    words = stack_alloc(32)
    _k.check(_k.system_call(287, _k.fileno(fd), words))
    return _timer_pair(words, seconds)


@_indented
def timerfd_settime(fd, /, *, flags=0, initial=0.0, interval=0.0):
    """Alter a timer file descriptor's internal timer in seconds.

  fd
    A timer file descriptor.
  flags
    0 or a bit mask of TFD_TIMER_ABSTIME or TFD_TIMER_CANCEL_ON_SET.
  initial
    The initial expiration time, in seconds.
  interval
    The timer's interval, in seconds."""
    number = _k.fileno(fd)
    return _set_timer(number, _k.int_argument(flags), _timer_seconds(initial), _timer_seconds(interval), True)


@_indented
def timerfd_settime_ns(fd, /, *, flags=0, initial=0, interval=0):
    """Alter a timer file descriptor's internal timer in nanoseconds.

  fd
    A timer file descriptor.
  flags
    0 or a bit mask of TFD_TIMER_ABSTIME or TFD_TIMER_CANCEL_ON_SET.
  initial
    initial expiration timing in nanoseconds.
  interval
    interval for the timer in nanoseconds."""
    number = _k.fileno(fd)
    return _set_timer(number, _k.int_argument(flags), _timer_nanoseconds(initial), _timer_nanoseconds(interval), False)


@_indented
def timerfd_gettime(fd, /):
    """Return a tuple of a timer file descriptor's (next expiration, interval) in float seconds.

  fd
    A timer file descriptor."""
    return _get_timer(fd, True)


@_indented
def timerfd_gettime_ns(fd, /):
    """Return a tuple of a timer file descriptor's (next expiration, interval) in nanoseconds.

  fd
    A timer file descriptor."""
    return _get_timer(fd, False)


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
    __module__ = "posix"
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


def _statx_field(position):
    return property(lambda self: self._values[position])


_STATX_NAMES = (
    "stx_mask", "stx_blksize", "stx_attributes", "stx_attributes_mask", "stx_rdev_major",
    "stx_rdev_minor", "stx_rdev", "stx_dev_major", "stx_dev_minor", "stx_dev", "stx_mode",
    "stx_nlink", "stx_uid", "stx_gid", "stx_ino", "stx_size", "stx_blocks", "stx_atime",
    "stx_atime_ns", "stx_btime", "stx_btime_ns", "stx_ctime", "stx_ctime_ns", "stx_mtime",
    "stx_mtime_ns", "stx_mnt_id", "stx_dio_mem_align", "stx_dio_offset_align", "stx_subvol",
    "stx_atomic_write_unit_min", "stx_atomic_write_unit_max", "stx_atomic_write_segments_max",
    "stx_dio_read_offset_align", "stx_atomic_write_unit_max_opt",
)


class statx_result:
    __module__ = "os"
    __slots__ = ("_values",)

    def __init__(self, *arguments):
        raise TypeError("cannot create 'os.statx_result' instances")

    stx_mask = _statx_field(0)
    stx_blksize = _statx_field(1)
    stx_attributes = _statx_field(2)
    stx_attributes_mask = _statx_field(3)
    stx_rdev_major = _statx_field(4)
    stx_rdev_minor = _statx_field(5)
    stx_rdev = _statx_field(6)
    stx_dev_major = _statx_field(7)
    stx_dev_minor = _statx_field(8)
    stx_dev = _statx_field(9)
    stx_mode = _statx_field(10)
    stx_nlink = _statx_field(11)
    stx_uid = _statx_field(12)
    stx_gid = _statx_field(13)
    stx_ino = _statx_field(14)
    stx_size = _statx_field(15)
    stx_blocks = _statx_field(16)
    stx_atime = _statx_field(17)
    stx_atime_ns = _statx_field(18)
    stx_btime = _statx_field(19)
    stx_btime_ns = _statx_field(20)
    stx_ctime = _statx_field(21)
    stx_ctime_ns = _statx_field(22)
    stx_mtime = _statx_field(23)
    stx_mtime_ns = _statx_field(24)
    stx_mnt_id = _statx_field(25)
    stx_dio_mem_align = _statx_field(26)
    stx_dio_offset_align = _statx_field(27)
    stx_subvol = _statx_field(28)
    stx_atomic_write_unit_min = _statx_field(29)
    stx_atomic_write_unit_max = _statx_field(30)
    stx_atomic_write_segments_max = _statx_field(31)
    stx_dio_read_offset_align = _statx_field(32)
    stx_atomic_write_unit_max_opt = _statx_field(33)

    def __repr__(self):
        # The first ten fields are always there. The others need their bit.
        parts = []
        for position in range(len(_STATX_NAMES)):
            value = self._values[position]
            if position < 10 or value is not None:
                parts.append(_STATX_NAMES[position] + "=" + repr(value))
        return "os.statx_result(" + ", ".join(parts) + ")"


def _statx_values(record):
    """The values of a struct statx in the order of _STATX_NAMES."""
    mask = load_i32(record, 0) & 0xFFFFFFFF
    values = [mask, load_i32(record, 4) & 0xFFFFFFFF, load_i64(record, 8) & 0xFFFFFFFFFFFFFFFF,
              load_i64(record, 56) & 0xFFFFFFFFFFFFFFFF]
    for offset in (128, 136):
        first = load_i32(record, offset) & 0xFFFFFFFF
        second = load_i32(record, offset + 4) & 0xFFFFFFFF
        values += [first, second, makedev(first, second)]
    values.append(load_i32(record, 28) & 0xFFFF if mask & (STATX_TYPE | STATX_MODE) else None)
    for offset, bit in ((16, STATX_NLINK), (20, STATX_UID), (24, STATX_GID)):
        values.append(load_i32(record, offset) & 0xFFFFFFFF if mask & bit else None)
    for offset, bit in ((32, STATX_INO), (40, STATX_SIZE), (48, STATX_BLOCKS)):
        values.append(load_i64(record, offset) & 0xFFFFFFFFFFFFFFFF if mask & bit else None)
    for offset, bit in ((64, STATX_ATIME), (80, STATX_BTIME), (96, STATX_CTIME), (112, STATX_MTIME)):
        if mask & bit:
            seconds = load_i64(record, offset)
            part = load_i32(record, offset + 8) & 0xFFFFFFFF
            values += [seconds + part * 1e-9, seconds * 1000000000 + part]
        else:
            values += [None, None]
    values.append(load_i64(record, 144) & 0xFFFFFFFFFFFFFFFF if mask & STATX_MNT_ID else None)
    for offset in (152, 156):
        values.append(load_i32(record, offset) & 0xFFFFFFFF if mask & STATX_DIOALIGN else None)
    values.append(load_i64(record, 160) & 0xFFFFFFFFFFFFFFFF if mask & STATX_SUBVOL else None)
    for offset, bit in ((168, STATX_WRITE_ATOMIC), (172, STATX_WRITE_ATOMIC), (176, STATX_WRITE_ATOMIC),
                        (180, STATX_DIO_READ_ALIGN), (184, STATX_WRITE_ATOMIC)):
        values.append(load_i32(record, offset) & 0xFFFFFFFF if mask & bit else None)
    return values


def statx(path, mask, *, flags=0, dir_fd=None, follow_symlinks=True):
    """Perform a statx system call on the given path.

      path
        Path to be examined; can be string, bytes, a path-like object or
        open-file-descriptor int.
      mask
        A bitmask of STATX_* constants defining the requested information.
      flags
        A bitmask of AT_NO_AUTOMOUNT and/or AT_STATX_* flags.
      dir_fd
        If not None, it should be a file descriptor open to a directory,
        and path should be a relative string; path will then be relative to
        that directory.
      follow_symlinks
        If False, and the last element of the path is a symbolic link,
        statx will examine the symbolic link itself instead of the file
        the link points to.

    It's an error to use dir_fd or follow_symlinks when specifying path as
      an open file descriptor."""
    name = b""
    directory = 0
    by_descriptor = _k.names_descriptor(path)
    if by_descriptor:
        directory = _k.path_descriptor(path)
    else:
        name = _k.encoded(path, "statx", "path", "string, bytes, os.PathLike or integer")
    wanted = _k.index(mask) & 0x3FFFF
    options = _k.int_argument(flags)
    if by_descriptor:
        if dir_fd is not None:
            raise ValueError("statx: can't specify dir_fd without matching path")
        if not follow_symlinks:
            raise ValueError("statx: cannot use fd and follow_symlinks together")
    else:
        directory = _k.directory(dir_fd)
    if options & 0x500:  # AT_SYMLINK_FOLLOW, AT_SYMLINK_NOFOLLOW
        raise ValueError("use follow_symlinks kwarg instead of AT_SYMLINK_* flag")
    if options & 0x1000:
        raise ValueError("use dir_fd kwarg instead of AT_EMPTY_PATH flag")
    if by_descriptor:
        options |= 0x1000
    elif not follow_symlinks:
        options |= _k.AT_SYMLINK_NOFOLLOW
    record = stack_alloc(256)
    result = _k.system_call(332, directory, _k.bytes_address(name), options, wanted, record)
    if result < 0:
        _k.fail(result, _k.shown(path))
    value = statx_result.__new__(statx_result)
    value._values = _statx_values(record)
    return value
