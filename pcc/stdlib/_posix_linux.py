"""The Linux side of ``posix``: constants, and the operations that the kernel
does not have as one system call and a C library composes."""
from pcc.unsafe import load_i32, load_i64, load_i8, strlen
from pcc.unsafe import target_platform_machine

import _posixcall as _k

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

_ARM = load_i8(target_platform_machine(), 0) == 97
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
SEEK_DATA = 3
SEEK_HOLE = 4
_have_functions = [
    "HAVE_FACCESSAT", "HAVE_FCHDIR", "HAVE_FCHMOD", "HAVE_FCHMODAT",
    "HAVE_FCHOWN", "HAVE_FCHOWNAT", "HAVE_FEXECVE", "HAVE_FDOPENDIR",
    "HAVE_FPATHCONF", "HAVE_FSTATAT", "HAVE_FSTATVFS", "HAVE_FTRUNCATE",
    "HAVE_FUTIMENS", "HAVE_LINKAT", "HAVE_LCHOWN", "HAVE_LSTAT",
    "HAVE_LUTIMES", "HAVE_MEMFD_CREATE", "HAVE_MKDIRAT", "HAVE_MKFIFOAT",
    "HAVE_MKNODAT", "HAVE_OPENAT", "HAVE_READLINKAT", "HAVE_RENAMEAT",
    "HAVE_SYMLINKAT", "HAVE_UNLINKAT", "HAVE_UTIMENSAT"
]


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
