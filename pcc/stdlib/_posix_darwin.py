"""The macOS side of ``posix``: constants and calls that Linux does not have
or does otherwise."""
from pcc.unsafe import load_i32, load_i64, load_i8, stack_alloc, strlen

import _posixcall as _k

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

NODEV = -1
O_ACCMODE = 3
O_APPEND = 8
O_ASYNC = 64
O_CLOEXEC = 16777216
O_CREAT = 512
O_DIRECTORY = 1048576
O_DSYNC = 4194304
O_EVTONLY = 32768
O_EXCL = 2048
O_EXEC = 1073741824
O_EXLOCK = 32
O_FSYNC = 128
O_NDELAY = 4
O_NOCTTY = 131072
O_NOFOLLOW = 256
O_NOFOLLOW_ANY = 536870912
O_NONBLOCK = 4
O_RDONLY = 0
O_RDWR = 2
O_SEARCH = 1074790400
O_SHLOCK = 16
O_SYMLINK = 2097152
O_SYNC = 128
O_TRUNC = 1024
O_WRONLY = 1
SEEK_DATA = 4
SEEK_HOLE = 3
TMP_MAX = 308915776
_COPYFILE_ACL = 1
_COPYFILE_DATA = 8
_COPYFILE_STAT = 2
_COPYFILE_XATTR = 4
_have_functions = [
    "HAVE_FACCESSAT", "HAVE_FCHDIR", "HAVE_FCHMOD", "HAVE_FCHMODAT",
    "HAVE_FCHOWN", "HAVE_FCHOWNAT", "HAVE_FDOPENDIR", "HAVE_FPATHCONF",
    "HAVE_FSTATAT", "HAVE_FSTATVFS", "HAVE_FTRUNCATE", "HAVE_FUTIMENS",
    "HAVE_FUTIMES", "HAVE_LINKAT", "HAVE_LCHFLAGS", "HAVE_LCHMOD",
    "HAVE_LCHOWN", "HAVE_LSTAT", "HAVE_LUTIMES", "HAVE_MKDIRAT",
    "HAVE_MKFIFOAT", "HAVE_MKNODAT", "HAVE_OPENAT", "HAVE_READLINKAT",
    "HAVE_RENAMEAT", "HAVE_SYMLINKAT", "HAVE_UNLINKAT", "HAVE_UTIMENSAT"
]


def _filled_name(number, *operands):
    """The text that a call writes into a buffer of 1024 bytes."""
    text = stack_alloc(1024)
    if operands:
        _k.check(_k.call(number, operands[0], text, 1024, 0, 0, 0))
    else:
        _k.check(_k.call(number, text, 1024, 0, 0, 0, 0))
    return _k.new_bytes(text, strlen(text)).decode("utf-8", "surrogateescape")


def _close_range(first, last):
    while first <= last:
        _k.call(3, first, 0, 0, 0, 0, 0)
        first += 1


def _directory_entries(fd):
    """[(name in bytes, type, inode)] of an open directory. Closes ``fd``."""
    stream = _k.call(1010, fd, 0, 0, 0, 0, 0)
    if stream < 0:
        _k.call(3, fd, 0, 0, 0, 0, 0)
        return stream
    entries = []
    while True:
        # struct dirent: inode, offset, record and name length, type, name.
        entry = _k.system_call(1011, stream)
        if entry <= 0:
            break
        length = load_i32(entry, 16) >> 16 & 0xFFFF
        name = _k.new_bytes(entry + 21, length)
        if name != b"." and name != b"..":
            entries.append((name, load_i8(entry, 20) & 255, load_i64(entry, 0)))
    _k.system_call(1012, stream)
    return entry if entry < 0 else entries


def _device_number(value):
    # dev_t has 32 bits; _PyLong_AsDev takes -1 and any unsigned value.
    number = _k.index(value)
    if number < -1:
        raise OverflowError("can't convert negative int to unsigned")
    if number > 0xFFFFFFFFFFFFFFFF:
        raise OverflowError("int too big to convert")
    if number > 0xFFFFFFFF:
        raise OverflowError("Python int too large to convert to C dev_t")
    return number


def major(device, /):
    """Extracts a device major number from a raw device number."""
    return _device_number(device) >> 24 & 255


def minor(device, /):
    """Extracts a device minor number from a raw device number."""
    return _device_number(device) & 0xFFFFFF


def makedev(major, minor, /):
    """Composes a raw device number from the major and minor device numbers."""
    first = _device_number(major)
    second = _device_number(minor)
    device = (first << 24 | second) & 0xFFFFFFFF
    return -1 if device == 0xFFFFFFFF else device


def chflags(path, flags, follow_symlinks=True):
    """Set file flags."""
    name = _k.encoded(path, "chflags")
    number = 1023 if follow_symlinks else 1024
    result = _k.system_call(number, _k.bytes_address(name), _k.integer(flags) & 0xFFFFFFFF)
    if result < 0:
        _k.fail(result, _k.shown(path))


def lchflags(path, flags):
    """Set file flags. This function will not follow symbolic links."""
    name = _k.encoded(path, "lchflags")
    result = _k.system_call(1024, _k.bytes_address(name), _k.integer(flags) & 0xFFFFFFFF)
    if result < 0:
        _k.fail(result, _k.shown(path))


def lchmod(path, mode):
    """Change the access permissions of a file, without following symbolic links."""
    name = _k.encoded(path, "lchmod")
    result = _k.system_call(1026, _k.bytes_address(name), _k.int_argument(mode) & 0xFFFF)
    if result < 0:
        _k.fail(result, _k.shown(path))


def _fcopyfile(in_fd, out_fd, flags, /):
    """Efficiently copy content or metadata of 2 regular file descriptors (macOS)."""
    result = _k.system_call(1035, _k.int_argument(in_fd), _k.int_argument(out_fd), _k.int_argument(flags))
    if result < 0:
        _k.fail(result)
