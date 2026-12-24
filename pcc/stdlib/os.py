"""Ordinary ``os`` and ``os.path`` providers over the owned runtime ABI.

The same callables serve managed modules, saved imports and dynamic receivers.
Native calls use the existing target-aware runtime helpers. Interpreted source
use follows the host ``os`` module, as the ``time`` provider does.
"""

from __future__ import annotations

import os as _native_os
import sys as _native_sys

from pcc.unsafe import (
    change_directory, fd_control, free, fstat_fields, load_i32, load_i64, malloc, open_pipe,
    ptr_is_null, seek_file, stack_alloc, store_i32, strlen, sync_file, terminal_window_size,
)
from pcc.stdlib import _structseq

from pcc.extern import (
    c_int, c_int64, c_obj, c_ptr, c_rawptr, c_str, c_void, extern,
)

_getenv = extern("getenv", (c_str,), c_rawptr)
_setenv = extern("setenv", (c_str, c_str, c_int), c_int)
_getcwd = extern("getcwd", (c_str, c_int64), c_rawptr)
_access = extern("pcc_platform_access", (c_str, c_int64), c_int64)
_getpid = extern("pcc_platform_getpid", (), c_int64)
_process_exit = extern("pcc_platform_exit", (c_int64,), c_void)
_isatty = extern("isatty", (c_int,), c_int)
_fd_integer = extern("py_int_to_i64", (c_obj, c_rawptr), c_int64)
_errno_message = extern("pcc_errno_message_into", (c_int, c_rawptr, c_int64), c_int)
_new_text = extern("py_str_new", (c_rawptr, c_int64), c_obj)
_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
_error_pending = extern("py_err_occurred", (), c_int64)
_walk_scan = extern("py_os_walk_scan", (c_obj, c_obj, c_obj), c_obj)
_walk_prefix = extern("py_os_walk_prefix", (c_obj,), c_obj)
_path_islink_result = extern("py_os_path_islink_result", (c_obj,), c_obj)
_path_lexists_result = extern("py_os_path_lexists_result", (c_obj,), c_obj)
_environ_get = extern("py_os_getenv", (c_obj, c_obj), c_obj)
_environ_getitem = extern("py_os_environ_getitem", (c_obj,), c_obj)
_environ_setitem = extern("py_os_environ_setitem", (c_obj, c_obj), c_obj)
_environ_unset = extern("py_os_unsetenv", (c_obj,), c_obj)
_environ_contains = extern("py_os_environ_contains", (c_obj,), c_int)
_environ_snapshot = extern("py_os_environ_snapshot", (), c_obj)
_module_attribute = extern("py_module_attr_get", (c_str, c_str), c_obj)

# c_obj results transfer an independent owner (or the immortal None). Keep
# each result in an ordinary local until the pending exception is checked.
_settle_executable = extern("py_sys_executable_resolve", (), c_rawptr)
_os_platform = extern("py_sys_platform_str", (), c_obj)
_os_getcwd = extern("py_os_getcwd_str", (), c_obj)
_os_cpu_count = extern("py_os_cpu_count", (), c_obj)
_os_uname = extern("py_os_uname", (), c_obj)
_os_listdir = extern("py_os_listdir", (c_obj,), c_obj)
_os_makedirs = extern("py_os_makedirs", (c_obj, c_int64, c_int), c_obj)
_os_kill = extern("py_os_kill", (c_obj, c_obj), c_obj)
_os_access = extern("py_os_access", (c_obj, c_int), c_int)
_os_chmod = extern("py_os_chmod", (c_obj, c_int64), c_obj)
_os_readlink = extern("py_os_readlink", (c_obj,), c_obj)
_os_symlink = extern("py_os_symlink", (c_obj, c_obj, c_int64), c_obj)
_os_utime_ns = extern("py_os_utime_ns", (c_obj, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_obj)
_os_read = extern("pcc_platform_read", (c_int64, c_rawptr, c_int64), c_int64)
_read_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_bytes_data = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
_os_write = extern("py_os_write", (c_int, c_obj), c_int)
_os_unlink = extern("py_os_unlink", (c_obj,), c_obj)
_os_rmdir = extern("py_os_rmdir", (c_obj,), c_obj)
_os_replace = extern("py_os_replace", (c_obj, c_obj), c_obj)
_os_urandom = extern("py_os_urandom", (c_obj,), c_obj)
_os_putenv = extern("py_os_putenv", (c_obj, c_obj), c_obj)
_os_open_function = extern("py_os_open_function", (), c_obj)
_os_mkdir_function = extern("py_os_mkdir_function", (), c_obj)
_path_stat_fields = extern("py_os_path_stat_fields", (c_obj, c_rawptr, c_int64), c_int64)
_stat_unsigned64_object = extern("PyLong_FromUInt64", (c_int64,), c_obj)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_errno_get = extern("pcc_errno_get", (), c_int)
_http_download = extern("py_http_download_to_file", (c_obj, c_obj), c_int64)
_file_digest = extern("py_sha256_file_hex", (c_obj,), c_obj)
_file_digest_bounded = extern("py_sha256_file_hex_bounded", (c_obj, c_int64), c_obj)

_path_join = extern("py_os_path_join", (c_obj,), c_obj)
_path_basename = extern("py_os_path_basename", (c_obj,), c_obj)
_path_dirname = extern("py_os_path_dirname", (c_obj,), c_obj)
_path_split = extern("py_os_path_split", (c_obj,), c_obj)
_path_isfile = extern("py_os_path_isfile", (c_obj,), c_int)
_path_isdir = extern("py_os_path_isdir", (c_obj,), c_int)
_path_getmtime = extern("py_os_path_getmtime", (c_obj,), c_obj)
_path_getsize = extern("py_os_path_getsize", (c_obj,), c_obj)
_path_abspath = extern("py_os_path_abspath", (c_obj,), c_obj)
_path_commonpath = extern("py_os_path_commonpath", (c_obj,), c_obj)
_path_commonprefix = extern("py_os_path_commonprefix", (c_obj,), c_obj)
_path_normcase = extern("py_os_path_normcase", (c_obj,), c_obj)
_path_normpath = extern("py_os_path_normpath", (c_obj,), c_obj)
_path_splitdrive = extern("py_os_path_splitdrive", (c_obj,), c_obj)
_path_expanduser = extern("py_os_path_expanduser", (c_obj,), c_obj)
_path_expandvars = extern("py_os_path_expandvars", (c_obj,), c_obj)
_path_relpath = extern("py_os_path_relpath", (c_obj, c_obj), c_obj)
_path_realpath = extern("py_os_path_realpath", (c_obj,), c_obj)


def _target_platform_name():
    if _native_sys.implementation.name != "pcc":
        return _native_sys.platform
    result = _os_platform()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned target platform result allocation failed')
    return result


# Platform ABI choices describe the executing target; later user writes to
# sys.platform must not select a different kernel error convention.
_platform_name = _target_platform_name()


# POSIX file-access constants.
F_OK: int = 0
R_OK: int = 4
W_OK: int = 2
X_OK: int = 1

SEEK_SET: int = 0
SEEK_CUR: int = 1
SEEK_END: int = 2

name: str = "nt" if _platform_name == "win32" else "posix"
sep: str = "\\" if _platform_name == "win32" else "/"
linesep: str = "\r\n" if _platform_name == "win32" else "\n"
altsep = "/" if _platform_name == "win32" else None
pathsep: str = ";" if _platform_name == "win32" else ":"
curdir: str = "."
pardir: str = ".."
extsep: str = "."
devnull: str = "nul" if _platform_name == "win32" else "/dev/null"


def getpid() -> int:
    # The portable owned platform ABI selects the target process primitive.
    # Keep this live on every call, including after a fork.
    return _getpid()


def fsync(fd):
    """Synchronize an integer descriptor or an object exposing fileno()."""
    if isinstance(fd, bool):
        import warnings
        warnings.warn(
            "bool is used as a file descriptor", RuntimeWarning, stacklevel=2,
        )
    descriptor = fd
    if not isinstance(descriptor, int):
        try:
            method = fd.fileno
        except AttributeError:
            raise TypeError("argument must be an int, or have a fileno() method.") from None
        descriptor = method()
        if not isinstance(descriptor, int):
            raise TypeError(type(fd).__name__ + ".fileno() must return an int, not "
                            + type(descriptor).__name__)
    # Convert the integer payload directly, without invoking __index__ or
    # overloaded comparisons. Validate before the platform's C-int narrowing.
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    number = _fd_integer(descriptor, overflow)
    if load_i32(overflow, 0) or number < -2147483648 or number > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    if number < 0:
        raise ValueError("file descriptor cannot be a negative integer (" + str(number) + ")")
    # fd and descriptor remain ordinary rooted locals until this call exits;
    # a temporary file object must not close between fileno and the syscall.
    status = sync_file(number)
    while status == -4:
        _thread_safepoint()
        if _error_pending():
            raise
        status = sync_file(number)
    if status < 0:
        buffer = stack_alloc(256)
        result = _errno_message(-status, buffer, 256)
        if result < 0:
            raise OSError(-status, "file synchronization failed")
        message = _new_text(buffer, strlen(buffer))
        if message is None:
            raise MemoryError("file synchronization error message allocation failed")
        raise OSError(-status, message)
    return None



def dup(fd, /):
    """A new non-inheritable descriptor for the same open file."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.dup(fd)
    number = _native_c_int(fd)
    if _platform_name == "win32":
        raise NotImplementedError("native os.dup requires an owned Windows provider")
    # F_DUPFD_CLOEXEC: the duplicate is non-inheritable, as CPython's is.
    command = 67 if _platform_name == "darwin" else 1030
    result = fd_control(number, command, 0)
    while result == -4:
        _thread_safepoint()
        if _error_pending():
            raise
        result = fd_control(number, command, 0)
    if result < 0:
        _os_error(-result)
    return result


def _descriptor_status_flags(number):
    result = fd_control(number, 3, 0)  # F_GETFL
    if result < 0:
        _os_error(-result)
    return result


def get_blocking(fd, /):
    """Whether the descriptor blocks: its O_NONBLOCK flag is clear."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.get_blocking(fd)
    number = _native_c_int(fd)
    if _platform_name == "win32":
        raise NotImplementedError("native os.get_blocking requires an owned Windows provider")
    nonblocking = 4 if _platform_name == "darwin" else 2048
    return (_descriptor_status_flags(number) & nonblocking) == 0


def set_blocking(fd, blocking, /):
    """Clear the descriptor's O_NONBLOCK flag when ``blocking`` is true, set
    it otherwise."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.set_blocking(fd, blocking)
    number = _native_c_int(fd)
    if _platform_name == "win32":
        raise NotImplementedError("native os.set_blocking requires an owned Windows provider")
    nonblocking = 4 if _platform_name == "darwin" else 2048
    flags = _descriptor_status_flags(number)
    wanted = flags | nonblocking
    if blocking:
        wanted = flags & ~nonblocking
    if wanted != flags:
        result = fd_control(number, 4, wanted)  # F_SETFL
        if result < 0:
            _os_error(-result)


def lseek(fd, position, whence, /):
    """Set the position of a file descriptor and return the new position."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.lseek(fd, position, whence)
    number = _native_c_int(fd)
    offset = _native_integer(position)
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    distance = _fd_integer(offset, overflow)
    if load_i32(overflow, 0):
        raise OverflowError("Python int too large to convert to C long")
    result = seek_file(number, distance, _native_c_int(whence))
    if result < 0:
        # libSystem reports through errno; the other targets return it.
        _os_error(_errno_get() if _platform_name == "darwin" else -result)
    return result


def pipe():
    """Create a pipe; its (read, write) descriptors are not inheritable."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.pipe()
    if _platform_name == "win32":
        raise NotImplementedError("native os.pipe requires an owned Windows provider")
    pair = stack_alloc(8)
    status = open_pipe(pair)
    if status < 0:
        _os_error(-status)
    reader = load_i32(pair, 0)
    writer = load_i32(pair, 4)
    if _platform_name == "darwin":
        fd_control(reader, 2, 1)  # F_SETFD, FD_CLOEXEC
        fd_control(writer, 2, 1)
    return reader, writer


def isatty(fd, /):
    """Return True if the fd is connected to a terminal."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.isatty(fd)
    return _isatty(_native_c_int(fd)) != 0


class terminal_size(tuple):
    """A tuple of (columns, lines) for holding terminal window size"""
    __slots__ = ()
    __pcc_struct_sequence__ = True
    n_fields = 2
    n_sequence_fields = 2
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, ("columns", "lines"), 2,
                              "os.terminal_size")

    @property
    def columns(self):
        return self[0]

    @property
    def lines(self):
        return self[1]

    def __repr__(self):
        return "os.terminal_size(columns=" + repr(self[0]) + ", lines=" + repr(self[1]) + ")"

    def __reduce__(self):
        return type(self), (tuple(self), {})


def get_terminal_size(fd=1, /):
    """Return the size of the terminal window as (columns, lines)."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.get_terminal_size(fd)
    number = _native_c_int(fd)
    window = stack_alloc(8)  # struct winsize: rows, columns, two pixel sizes
    status = terminal_window_size(number, window)
    if status < 0:
        _os_error(-status)
    size = load_i32(window, 0)
    return terminal_size(((size >> 16) & 0xFFFF, size & 0xFFFF))


# The fstat_fields record: one signed i64 slot per field (byte offset / 8).
_STAT_MODE = 0
_STAT_INO = 1
_STAT_DEV = 2
_STAT_NLINK = 3
_STAT_UID = 4
_STAT_GID = 5
_STAT_SIZE = 6
_STAT_ATIME = 7
_STAT_ATIME_NS = 8
_STAT_MTIME = 9
_STAT_MTIME_NS = 10
_STAT_CTIME = 11
_STAT_CTIME_NS = 12
_STAT_BLKSIZE = 13
_STAT_BLOCKS = 14
_STAT_RDEV = 15
_STAT_FLAGS = 16
_STAT_GEN = 17
_STAT_BIRTHTIME = 18
_STAT_BIRTHTIME_NS = 19
# Windows fields, in the slots of fields that it does not have.
_STAT_INO_HIGH = _STAT_BLKSIZE
_STAT_FILE_ATTRIBUTES = _STAT_FLAGS
_STAT_REPARSE_TAG = _STAT_GEN

_STAT_SEQUENCE_NAMES = ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid",
                        "st_gid", "st_size", "unnamed field", "unnamed field",
                        "unnamed field")
# The named fields outside the tuple. After the times, each platform has its
# own, as in CPython's os.stat_result.
if _platform_name == "darwin":
    _STAT_PLATFORM_NAMES = ("st_blksize", "st_blocks", "st_rdev", "st_flags",
                            "st_gen", "st_birthtime")
elif _platform_name == "win32":
    _STAT_PLATFORM_NAMES = ("st_birthtime", "st_birthtime_ns",
                            "st_file_attributes", "st_reparse_tag")
else:
    _STAT_PLATFORM_NAMES = ("st_blksize", "st_blocks", "st_rdev")
_STAT_HIDDEN_NAMES = ("st_atime", "st_mtime", "st_ctime", "st_atime_ns",
                      "st_mtime_ns", "st_ctime_ns") + _STAT_PLATFORM_NAMES
_STAT_NAMES = _STAT_SEQUENCE_NAMES + _STAT_HIDDEN_NAMES


def _stat_platform_field(value, name):
    if name not in _STAT_PLATFORM_NAMES:
        raise AttributeError("'os.stat_result' object has no attribute '" + name + "'")
    return _structseq.hidden_fields(value)[6 + _STAT_PLATFORM_NAMES.index(name)]


def _stat_time(value, index):
    # Built from a bare tuple, a float time is the integer item, as in CPython.
    result = _structseq.hidden_fields(value)[index]
    if result is None:
        return value[7 + index]
    return result


class stat_result(tuple):
    """stat_result: Result from stat, fstat, or lstat."""
    __slots__ = ()
    __pcc_struct_sequence__ = True
    n_fields = 16 + len(_STAT_PLATFORM_NAMES)
    n_sequence_fields = 10
    n_unnamed_fields = 3

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _STAT_NAMES, 10, "os.stat_result")

    @property
    def st_mode(self):
        return self[0]

    @property
    def st_ino(self):
        return self[1]

    @property
    def st_dev(self):
        return self[2]

    @property
    def st_nlink(self):
        return self[3]

    @property
    def st_uid(self):
        return self[4]

    @property
    def st_gid(self):
        return self[5]

    @property
    def st_size(self):
        return self[6]

    @property
    def st_atime(self):
        return _stat_time(self, 0)

    @property
    def st_mtime(self):
        return _stat_time(self, 1)

    @property
    def st_ctime(self):
        return _stat_time(self, 2)

    @property
    def st_atime_ns(self):
        return _structseq.hidden_fields(self)[3]

    @property
    def st_mtime_ns(self):
        return _structseq.hidden_fields(self)[4]

    @property
    def st_ctime_ns(self):
        return _structseq.hidden_fields(self)[5]

    @property
    def st_blksize(self):
        return _stat_platform_field(self, "st_blksize")

    @property
    def st_blocks(self):
        return _stat_platform_field(self, "st_blocks")

    @property
    def st_rdev(self):
        return _stat_platform_field(self, "st_rdev")

    @property
    def st_flags(self):
        return _stat_platform_field(self, "st_flags")

    @property
    def st_gen(self):
        return _stat_platform_field(self, "st_gen")

    @property
    def st_birthtime(self):
        return _stat_platform_field(self, "st_birthtime")

    @property
    def st_birthtime_ns(self):
        return _stat_platform_field(self, "st_birthtime_ns")

    @property
    def st_file_attributes(self):
        return _stat_platform_field(self, "st_file_attributes")

    @property
    def st_reparse_tag(self):
        return _stat_platform_field(self, "st_reparse_tag")

    def __repr__(self):
        names = ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid",
                 "st_size", "st_atime", "st_mtime", "st_ctime")
        parts = []
        for index in range(10):
            parts.append(names[index] + "=" + repr(self[index]))
        return "os.stat_result(" + ", ".join(parts) + ")"

    def __reduce__(self):
        hidden = _structseq.hidden_fields(self)
        fields = {}
        for index in range(len(_STAT_HIDDEN_NAMES)):
            fields[_STAT_HIDDEN_NAMES[index]] = hidden[index]
        return type(self), (tuple(self), fields)


def _unsigned_64(value):
    # The normalized stat record carries unsigned C fields as signed i64
    # bit patterns. Box those bits through the runtime's owned u64-to-int
    # constructor; 2**64 itself cannot be a machine immediate.
    return _stat_unsigned64_object(value)


def _stat_device(value):
    # CPython's _PyLong_FromDev: NODEV stays -1, any other value is unsigned.
    if value == -1:
        return -1
    return _unsigned_64(value)


def _stat_owner(value):
    # CPython's _PyLong_FromUid/_PyLong_FromGid: (uid_t)-1 is -1.
    if value == 4294967295:
        return -1
    return value


def _stat_slot(record, slot):
    return load_i64(record, slot * 8)


def _stat_inode(record):
    inode = _unsigned_64(_stat_slot(record, _STAT_INO))
    if _platform_name == "win32":
        high = _stat_slot(record, _STAT_INO_HIGH)
        if high != 0:
            inode = (_unsigned_64(high) << 64) | inode
    return inode


def _stat_result_from_record(record):
    values = [
        _stat_slot(record, _STAT_MODE),
        _stat_inode(record),
        _stat_device(_stat_slot(record, _STAT_DEV)),
        _stat_slot(record, _STAT_NLINK),
        _stat_owner(_stat_slot(record, _STAT_UID)),
        _stat_owner(_stat_slot(record, _STAT_GID)),
        _stat_slot(record, _STAT_SIZE),
    ]
    times = []
    slot = _STAT_ATIME
    while slot <= _STAT_CTIME_NS:
        times.append((_stat_slot(record, slot), _stat_slot(record, slot + 1)))
        slot = slot + 2
    for seconds, nanoseconds in times:
        values.append(seconds)
    for seconds, nanoseconds in times:
        values.append(seconds + nanoseconds * 1e-9)
    for seconds, nanoseconds in times:
        values.append(seconds * 1000000000 + nanoseconds)
    if _platform_name == "win32":
        seconds = _stat_slot(record, _STAT_BIRTHTIME)
        nanoseconds = _stat_slot(record, _STAT_BIRTHTIME_NS)
        values.append(seconds + nanoseconds * 1e-9)
        values.append(seconds * 1000000000 + nanoseconds)
        values.append(_stat_slot(record, _STAT_FILE_ATTRIBUTES))
        values.append(_stat_slot(record, _STAT_REPARSE_TAG))
        return stat_result(values)
    values.append(_stat_slot(record, _STAT_BLKSIZE))
    values.append(_stat_slot(record, _STAT_BLOCKS))
    values.append(_stat_device(_stat_slot(record, _STAT_RDEV)))
    if _platform_name == "darwin":
        values.append(_stat_slot(record, _STAT_FLAGS))
        values.append(_stat_slot(record, _STAT_GEN))
        values.append(_stat_slot(record, _STAT_BIRTHTIME)
                      + _stat_slot(record, _STAT_BIRTHTIME_NS) * 1e-9)
    return stat_result(values)


def fstat(fd):
    """Perform a stat system call on the given file descriptor."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.fstat(fd)
    number = _native_c_int(fd)
    record = stack_alloc(160)  # twenty i64 fstat_fields slots
    status = fstat_fields(number, record)
    while status == -4:
        _thread_safepoint()
        if _error_pending():
            raise
        status = fstat_fields(number, record)
    if status < 0:
        _os_error(-status)
    return _stat_result_from_record(record)


def _read_path_stat_fields(path, record, operation: int):
    path = fspath(path)
    status = _path_stat_fields(path, record, operation)
    while status == -4 and not _error_pending():
        _thread_safepoint()
        if _error_pending():
            raise
        status = _path_stat_fields(path, record, operation)
    if _error_pending():
        raise
    if status < 0:
        _os_error(-status, path)


def stat(path, *, dir_fd=None, follow_symlinks=True):
    """Read one path metadata record; do not open file contents."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.stat(path, dir_fd=dir_fd, follow_symlinks=follow_symlinks)
    if dir_fd is not None:
        raise NotImplementedError("native os.stat dir_fd requires an owned statat provider")
    if isinstance(path, int):
        if not follow_symlinks:
            raise ValueError("stat: cannot use fd and follow_symlinks together")
        return fstat(path)
    record = stack_alloc(160)
    _read_path_stat_fields(path, record, 0 if follow_symlinks else 1)
    return _stat_result_from_record(record)


def lstat(path, *, dir_fd=None):
    return stat(path, dir_fd=dir_fd, follow_symlinks=False)


def _native_dir_fd_functions():
    # The callables os.open and os.mkdir evaluate to; both take dir_fd.
    if _native_sys.implementation.name != "pcc":
        return _native_os.supports_dir_fd
    functions = set()
    for function in (_os_open_function(), _os_mkdir_function()):
        if _error_pending():
            raise
        functions.add(function)
    return functions


supports_dir_fd = _native_dir_fd_functions()
# No owned function accepts a descriptor in place of a path, effective ids
# or follow_symlinks=False (they raise NotImplementedError instead).
supports_fd = set() if _native_sys.implementation.name == "pcc" else _native_os.supports_fd
supports_effective_ids = (set() if _native_sys.implementation.name == "pcc"
                          else _native_os.supports_effective_ids)
supports_follow_symlinks = (set() if _native_sys.implementation.name == "pcc"
                            else _native_os.supports_follow_symlinks)

def getenv(key, default=None):
    # LOAD_GLOBAL must observe replacements and deletion in this provider's
    # registered namespace.  The object ABI transfers an independent owner;
    # a missing NULL is distinct from an explicit Python None binding.
    mapping = _module_attribute(__name__, "environ")
    if _error_pending():
        raise
    if ptr_is_null(mapping):
        raise NameError("name 'environ' is not defined")
    return mapping.get(key, default)


class _EnvironView:
    def __init__(self, mapping, kind):
        self._mapping = mapping
        self._kind = kind

    def __len__(self):
        return len(self._mapping)

    def __iter__(self):
        for key in self._mapping:
            if self._kind == 0:
                yield key
            elif self._kind == 1:
                yield self._mapping[key]
            else:
                yield key, self._mapping[key]

    def __contains__(self, value):
        if self._kind == 0:
            return value in self._mapping
        for candidate in self:
            if candidate == value:
                return True
        return False


class _Environ:
    """A live environment mapping backed by the owned platform helpers."""

    def __getitem__(self, key):
        value = _environ_getitem(key)
        if _error_pending():
            raise
        return value

    def __setitem__(self, key, value):
        _environ_setitem(key, value)
        if _error_pending():
            raise

    def __delitem__(self, key):
        previous = _environ_getitem(key)
        if _error_pending():
            raise
        _environ_unset(key)
        if _error_pending():
            raise

    def __contains__(self, key):
        found = _environ_contains(key)
        if _error_pending():
            raise
        return found != 0

    def __iter__(self):
        for key in self.copy():
            yield key

    def __len__(self):
        return len(self.copy())

    def get(self, key, default=None):
        value = _environ_get(key, default)
        if _error_pending():
            raise
        return value

    def copy(self):
        value = _environ_snapshot()
        if _error_pending():
            raise
        return value

    def keys(self):
        return _EnvironView(self, 0)

    def values(self):
        return _EnvironView(self, 1)

    def items(self):
        return _EnvironView(self, 2)

    def pop(self, key, *default):
        if len(default) > 1:
            raise TypeError("pop expected at most 2 arguments")
        try:
            value = self[key]
        except KeyError:
            if default:
                return default[0]
            raise
        del self[key]
        return value


environ = _Environ()


def exists(path) -> bool:
    """True if ``path`` exists on disk, via ``access(path, F_OK)``.

    The owned platform ABI follows symlinks and returns failure as a status,
    so a missing or inaccessible path is False rather than an exception.
    """
    try:
        value = _native_file_path(path)
    except ValueError:
        return False
    return _access(value, F_OK) == 0


class PathLike:
    """Base protocol for objects that provide a filesystem path."""

    def __fspath__(self):
        raise NotImplementedError("PathLike subclasses must define __fspath__")


def fspath(path):
    """Return the filesystem representation of a path-like object."""
    if isinstance(path, (str, bytes)):
        return path
    # Special methods belong to the type, not an instance's attribute dict.
    # Catch only the missing-method lookup: AttributeError raised *inside*
    # __fspath__ is the provider's error and must reach the caller unchanged.
    try:
        path_repr = type(path).__fspath__
    except AttributeError:
        raise TypeError(
            "expected str, bytes or os.PathLike object, not " + type(path).__name__
        )
    result = path_repr(path)
    if not isinstance(result, (str, bytes)):
        raise TypeError(
            "expected " + type(path).__name__
            + ".__fspath__() to return str or bytes, not " + type(result).__name__
        )
    return result


def _native_path_text(value):
    # The legacy lexical/file helpers consume text, not repr(path). Convert
    # the protocol once, before entering helpers that may read their input
    # more than once. islink has its own complete bytes/PathLike boundary.
    result = fspath(value)
    if isinstance(result, bytes):
        raise NotImplementedError("owned OS/path text helper does not support bytes paths")
    return result


def _native_file_path(value):
    result = _native_path_text(value)
    if "\0" in result:
        raise ValueError("embedded null byte")
    return result


def _native_integer(value):
    result = _index_value(value)
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned integer index result allocation failed')
    return result


def _native_c_int(value):
    integer = _native_integer(value)
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    number = _fd_integer(integer, overflow)
    if _error_pending():
        raise
    if load_i32(overflow, 0) or number < -2147483648 or number > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return number


def _os_error(number, filename=None):
    buffer = stack_alloc(256)
    status = _errno_message(number, buffer, 256)
    if status < 0:
        message = "operating system call failed"
    else:
        message = _new_text(buffer, strlen(buffer))
        if _error_pending():
            raise
    if filename is not None:
        raise OSError(number, message, filename)
    raise OSError(number, message)


def getcwd():
    if _native_sys.implementation.name != "pcc":
        return _native_os.getcwd()
    result = _os_getcwd()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise RuntimeError("owned os.getcwd helper returned NULL without an exception")
    return result


def chdir(path):
    """Change the current working directory to the specified path."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.chdir(path)
    if isinstance(path, int):
        raise NotImplementedError("owned os.chdir to a file descriptor is not implemented")
    encoded = fsencode(path)
    if b"\0" in encoded:
        raise ValueError("embedded null byte")
    # sys.executable is resolved against the directory the program started in.
    _settle_executable()
    # The local keeps the bytes, and their final NUL, alive during the call.
    status = change_directory(_bytes_data(encoded))
    if status < 0:
        _os_error(-status, path)


def cpu_count():
    if _native_sys.implementation.name != "pcc":
        return _native_os.cpu_count()
    result = _os_cpu_count()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned os.cpu_count result allocation failed')
    return result if result > 0 else None


class uname_result(tuple):
    __slots__ = ()
    n_fields = 5
    n_sequence_fields = 5
    n_unnamed_fields = 0

    @property
    def sysname(self):
        return self[0]

    @property
    def nodename(self):
        return self[1]

    @property
    def release(self):
        return self[2]

    @property
    def version(self):
        return self[3]

    @property
    def machine(self):
        return self[4]


def uname():
    if _native_sys.implementation.name != "pcc":
        return _native_os.uname()
    result = _os_uname()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned os.uname result allocation failed')
    return uname_result(result)


def listdir(path="."):
    if _native_sys.implementation.name != "pcc":
        return _native_os.listdir(path)
    if path is None:
        path = "."
    if isinstance(path, int):
        raise NotImplementedError("owned os.listdir directory descriptors are not implemented")
    value = _native_file_path(path)
    result = _os_listdir(value)
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise RuntimeError('owned os.listdir helper returned NULL without an exception')
    return result


def makedirs(name, mode=0o777, exist_ok=False):
    if _native_sys.implementation.name != "pcc":
        return _native_os.makedirs(name, mode, exist_ok)
    value = _native_file_path(name)
    permission = _native_c_int(mode)
    result = _os_makedirs(value, permission, bool(exist_ok))
    if _error_pending():
        raise
    return result


def kill(pid, signal, /):
    if _native_sys.implementation.name != "pcc":
        return _native_os.kill(pid, signal)
    # The owned helper implements __index__, C-width checking and the
    # ProcessLookupError/PermissionError distinctions for both live operands.
    result = _os_kill(pid, signal)
    if _error_pending():
        raise
    return result


def strerror(code, /):
    """The system's message for error number ``code``."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.strerror(code)
    number = _native_c_int(code)
    buffer = stack_alloc(256)
    if _errno_message(number, buffer, 256) < 0:
        raise ValueError("strerror() argument out of range")
    message = _new_text(buffer, strlen(buffer))
    if _error_pending():
        raise
    return message


def _exit(status, /):
    """End the process at once with ``status``. No cleanup handler runs and
    no buffer is flushed."""
    if _native_sys.implementation.name != "pcc":
        _native_os._exit(status)
    _process_exit(_native_c_int(status))


def access(path, mode, *, dir_fd=None, effective_ids=False, follow_symlinks=True):
    if _native_sys.implementation.name != "pcc":
        return _native_os.access(path, mode, dir_fd=dir_fd,
                                 effective_ids=effective_ids,
                                 follow_symlinks=follow_symlinks)
    if dir_fd is not None or effective_ids or not follow_symlinks:
        raise NotImplementedError("owned os.access only supports the default path lookup")
    value = _native_file_path(path)
    permission = _native_c_int(mode)
    result = _os_access(value, permission)
    if _error_pending():
        raise
    return result != 0


def chmod(path, mode, *, dir_fd=None, follow_symlinks=True):
    if _native_sys.implementation.name != "pcc":
        return _native_os.chmod(path, mode, dir_fd=dir_fd,
                                follow_symlinks=follow_symlinks)
    if dir_fd is not None or not follow_symlinks or isinstance(path, int):
        raise NotImplementedError("owned os.chmod only supports the default path lookup")
    value = _native_file_path(path)
    permission = _native_c_int(mode)
    result = _os_chmod(value, permission)
    if _error_pending():
        raise
    return result


def readlink(path, *, dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.readlink(path, dir_fd=dir_fd)
    if dir_fd is not None:
        raise NotImplementedError("owned os.readlink dir_fd is not implemented")
    result = _os_readlink(_native_file_path(path))
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise RuntimeError('owned os.readlink helper returned NULL without an exception')
    return result


def symlink(src, dst, target_is_directory=False, *, dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.symlink(src, dst, target_is_directory, dir_fd=dir_fd)
    if dir_fd is not None:
        raise NotImplementedError("owned os.symlink dir_fd is not implemented")
    _os_symlink(_native_file_path(src), _native_file_path(dst), 1 if target_is_directory else 0)
    if _error_pending():
        raise


_UTIME_NS = 1000000000


def _utime_timestamp(value):
    """One ``times`` item as (seconds, nanos), rounded toward negative
    infinity step by step as CPython's _PyTime_DoubleToDenominator does.
    An int is taken exactly; any other real number (``__float__`` or
    ``__index__``) goes through float, as PyFloat_AsDouble does."""
    if isinstance(value, int):
        return _utime_seconds(_native_integer(value)), 0
    if not isinstance(value, float):
        if (isinstance(value, (str, bytes, bytearray))
                or not (hasattr(value, "__float__") or hasattr(value, "__index__"))):
            raise TypeError("must be real number, not " + type(value).__name__)
        value = float(value)
    if value != value:
        raise ValueError("Invalid value NaN (not a number)")
    if value - value != 0.0:
        # Only an infinity makes value - value NaN once NaN is excluded.
        raise OverflowError("timestamp out of range for platform time_t")
    intpart = float(int(value))
    floatpart = (value - intpart) * 1e9
    nanos = int(floatpart)
    if nanos > floatpart:
        nanos = nanos - 1
    if nanos >= _UTIME_NS:
        nanos = nanos - _UTIME_NS
        intpart = intpart + 1.0
    elif nanos < 0:
        nanos = nanos + _UTIME_NS
        intpart = intpart - 1.0
    return _utime_seconds(int(intpart)), nanos


def _utime_seconds(seconds):
    if seconds < -9223372036854775808 or seconds > 9223372036854775807:
        raise OverflowError("timestamp out of range for platform time_t")
    return seconds


def utime(path, times=None, *, ns=None, dir_fd=None, follow_symlinks=True):
    if _native_sys.implementation.name != "pcc":
        return _native_os.utime(path, times, ns=ns, dir_fd=dir_fd,
                                follow_symlinks=follow_symlinks)
    if dir_fd is not None or isinstance(path, int):
        raise NotImplementedError("owned os.utime only supports a path")
    if times is not None and ns is not None:
        raise ValueError("utime: you may specify either 'times' or 'ns' but not both")
    now = 0
    access_seconds = 0
    access_nanos = 0
    modify_seconds = 0
    modify_nanos = 0
    if times is not None:
        if type(times) is not tuple or len(times) != 2:
            raise TypeError("utime: 'times' must be either a tuple of two numbers or None")
        access_seconds, access_nanos = _utime_timestamp(times[0])
        modify_seconds, modify_nanos = _utime_timestamp(times[1])
    elif ns is not None:
        if type(ns) is not tuple or len(ns) != 2:
            raise TypeError("utime: 'ns' must be a tuple of two ints")
        access = _native_integer(ns[0])
        modify = _native_integer(ns[1])
        access_seconds = _utime_seconds(access // _UTIME_NS)
        access_nanos = access % _UTIME_NS
        modify_seconds = _utime_seconds(modify // _UTIME_NS)
        modify_nanos = modify % _UTIME_NS
    else:
        now = 1
    _os_utime_ns(_native_file_path(path), access_seconds, access_nanos,
                 modify_seconds, modify_nanos, now, 0 if follow_symlinks else 1)
    if _error_pending():
        raise


def fsencode(filename):
    """Encode a path-like filename with the filesystem encoding: UTF-8 with
    surrogateescape, or surrogatepass on Windows."""
    filename = fspath(filename)
    if isinstance(filename, str):
        if _platform_name == "win32":
            return filename.encode("utf-8", "surrogatepass")
        return filename.encode("utf-8", "surrogateescape")
    return filename


def fsdecode(filename):
    """Decode a path-like filename with the filesystem encoding."""
    filename = fspath(filename)
    if isinstance(filename, bytes):
        if _platform_name == "win32":
            return filename.decode("utf-8", "surrogatepass")
        return filename.decode("utf-8", "surrogateescape")
    return filename


def read(fd, length, /):
    """Return at most length bytes from one descriptor read, including short reads."""
    if _native_sys.implementation.name != "pcc":
        return _native_os.read(fd, length)
    descriptor = _native_c_int(fd)
    count = _native_integer(length)
    if count < -9223372036854775808 or count > 9223372036854775807:
        raise OverflowError("Python int too large to convert to C ssize_t")
    if count < 0:
        _os_error(22)
    # A zero-length read still has to validate the descriptor.
    buffer = malloc(count if count else 1)
    if ptr_is_null(buffer):
        raise MemoryError("cannot allocate read buffer")
    try:
        while True:
            size = _os_read(descriptor, buffer, count)
            if size >= 0:
                result = _read_bytes(buffer, size)
                if _error_pending():
                    raise
                if ptr_is_null(result):
                    raise MemoryError("cannot allocate read result")
                return result
            number = _errno_get() if _platform_name == "darwin" else -size
            if number != 4:
                _os_error(number)
            _thread_safepoint()
            if _error_pending():
                raise
    finally:
        free(buffer)


def write(fd, data, /):
    if _native_sys.implementation.name != "pcc":
        return _native_os.write(fd, data)
    descriptor = _native_c_int(fd)
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("a bytes-like object is required")
    result = _os_write(descriptor, data)
    if _error_pending():
        raise
    while result < 0:
        # The existing write substrate uses the named libc call on Darwin;
        # Linux/Windows return the portable negative-errno status directly.
        number = _errno_get() if _platform_name == "darwin" else -result
        if number != 4:
            _os_error(number)
        _thread_safepoint()
        if _error_pending():
            raise
        result = _os_write(descriptor, data)
        if _error_pending():
            raise
    return result


def unlink(path, *, dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.unlink(path, dir_fd=dir_fd)
    if dir_fd is not None:
        raise NotImplementedError("owned os.unlink dir_fd is not implemented")
    result = _os_unlink(_native_file_path(path))
    if _error_pending():
        raise
    return result


def remove(path, *, dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.remove(path, dir_fd=dir_fd)
    if dir_fd is not None:
        raise NotImplementedError("owned os.remove dir_fd is not implemented")
    result = _os_unlink(_native_file_path(path))
    if _error_pending():
        raise
    return result


def rmdir(path, *, dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.rmdir(path, dir_fd=dir_fd)
    if dir_fd is not None:
        raise NotImplementedError("owned os.rmdir dir_fd is not implemented")
    result = _os_rmdir(_native_file_path(path))
    if _error_pending():
        raise
    return result


def removedirs(name):
    """Remove a leaf directory and every parent that becomes empty."""
    rmdir(name)
    head, tail = path.split(name)
    if not tail:
        head, tail = path.split(head)
    while head and tail:
        try:
            rmdir(head)
        except OSError:
            break
        head, tail = path.split(head)


def replace(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.replace(src, dst, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)
    if src_dir_fd is not None or dst_dir_fd is not None:
        raise NotImplementedError("owned os.replace directory descriptors are not implemented")
    source = _native_file_path(src)
    destination = _native_file_path(dst)
    result = _os_replace(source, destination)
    if _error_pending():
        raise
    return result


def rename(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    if _native_sys.implementation.name != "pcc":
        return _native_os.rename(src, dst, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)
    if src_dir_fd is not None or dst_dir_fd is not None:
        raise NotImplementedError("owned os.rename directory descriptors are not implemented")
    if _platform_name == "win32":
        raise NotImplementedError("owned os.rename destination-exists semantics on Windows are not implemented")
    source = _native_file_path(src)
    destination = _native_file_path(dst)
    result = _os_replace(source, destination)
    if _error_pending():
        raise
    return result


def urandom(size, /):
    if _native_sys.implementation.name != "pcc":
        return _native_os.urandom(size)
    count = _native_integer(size)
    if count < 0:
        raise ValueError("negative argument not allowed")
    if count > 9223372036854775807:
        raise OverflowError("Python int too large to convert to C ssize_t")
    result = _os_urandom(count)
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError("could not allocate random bytes")
    return result


def putenv(key, value, /):
    if _native_sys.implementation.name != "pcc":
        return _native_os.putenv(key, value)
    result = _os_putenv(key, value)
    if _error_pending():
        raise
    return result


def unsetenv(key, /):
    if _native_sys.implementation.name != "pcc":
        return _native_os.unsetenv(key)
    result = _environ_unset(key)
    if _error_pending():
        raise
    return result


def _pcc_http_download_to_file(url, destination):
    target = _native_file_path(destination)
    result = _http_download(url, target)
    if _error_pending():
        raise
    return result


def _pcc_sha256_file_hex(path):
    result = _file_digest(_native_file_path(path))
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned os._pcc_sha256_file_hex result allocation failed')
    return result


def _pcc_sha256_file_hex_bounded(path, max_bytes):
    value = _native_file_path(path)
    limit = _native_integer(max_bytes)
    if limit < -9223372036854775808 or limit > 9223372036854775807:
        raise OverflowError("maximum file size does not fit in int64")
    result = _file_digest_bounded(value, limit)
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned os._pcc_sha256_file_hex_bounded result allocation failed')
    return result


def walk(top, topdown=True, onerror=None, followlinks=False):
    """Yield owned directory rows, retaining the caller's mutable dirnames."""
    # This is an ordinary generator: path conversion and directory access
    # start at first next(), and normal generator frames own all suspended
    # values. No directory stream survives the synchronous scan boundary.
    pending = [(False, fspath(top))]
    while pending:
        emit, value = pending.pop()
        if emit:
            yield value
            continue
        root = value
        try:
            scanned = _walk_scan(root, topdown, followlinks)
            if isinstance(scanned, BaseException):
                raise scanned
            directories, files, children = scanned
        except OSError as error:
            if onerror is not None:
                onerror(error)
            continue
        row = root, directories, files
        if topdown:
            yield row
            if directories:
                prefix = _walk_prefix(root)
                if isinstance(prefix, BaseException):
                    raise prefix
                # Read the identical list exposed in the row. Recheck links
                # only after the caller's pruning, reordering and replacement.
                for child in reversed(directories):
                    child_path = prefix + child
                    if followlinks:
                        pending.append((False, child_path))
                    else:
                        linked = _path_islink_result(child_path)
                        if isinstance(linked, BaseException):
                            raise linked
                        if not linked:
                            pending.append((False, child_path))
        else:
            pending.append((True, row))
            for child in reversed(children):
                pending.append((False, child))


class _path:
    """The mutable path namespace, backed by ordinary saved-callable values."""

    sep = sep
    altsep = altsep
    pathsep = pathsep
    curdir = curdir
    pardir = pardir
    extsep = extsep
    devnull = devnull

    @staticmethod
    def join(path, *paths) -> str:
        parts = (path,) + paths
        # The ordinary module namespace must use the same Windows lexical
        # ABI as direct compiler lowering. Preserve the existing host and
        # POSIX provider contracts; this branch belongs to native Win32 only.
        if _platform_name == "win32" and _native_sys.implementation.name == "pcc":
            values = [_native_path_text(value) for value in parts]
            result = _path_join(values)
            if _error_pending():
                raise
            if ptr_is_null(result):
                raise MemoryError('owned os.path.join result allocation failed')
            return result
        out = fspath(parts[0])
        for part in parts[1:]:
            p = fspath(part)
            if not out or p.startswith("/"):
                out = p
            elif out.endswith("/"):
                out = out + p
            else:
                out = out + "/" + p
        return out


    @staticmethod
    def basename(p):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.basename(p)
        value = _native_path_text(p)
        result = _path_basename(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.basename result allocation failed')
        return result


    @staticmethod
    def dirname(p):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.dirname(p)
        # Closed-world ``from os import path`` binds this ordinary namespace.
        # Path.parents therefore needs the same target-aware dirname helper
        # as direct os.path calls, including Windows backslashes and roots.
        value = _native_path_text(p)
        result = _path_dirname(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.dirname result allocation failed')
        return result


    @staticmethod
    def split(p):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.split(p)
        value = _native_path_text(p)
        result = _path_split(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.split result allocation failed')
        return result


    @staticmethod
    def splitext(p):
        p = fspath(p)
        slash = -1
        dot = -1
        i = 0
        while i < len(p):
            if p[i] == "/":
                slash = i
                dot = -1
            elif p[i] == ".":
                dot = i
            i += 1
        if dot <= slash + 1:
            return (p, "")
        return (p[:dot], p[dot:])


    @staticmethod
    def normcase(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.normcase(path)
        value = _native_path_text(path)
        result = _path_normcase(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.normcase result allocation failed')
        return result


    @staticmethod
    def normpath(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.normpath(path)
        value = _native_path_text(path)
        result = _path_normpath(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.normpath result allocation failed')
        return result


    @staticmethod
    def splitdrive(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.splitdrive(path)
        value = _native_path_text(path)
        result = _path_splitdrive(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.splitdrive result allocation failed')
        return result


    @staticmethod
    def expanduser(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.expanduser(path)
        value = _native_path_text(path)
        result = _path_expanduser(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.expanduser result allocation failed')
        return result


    @staticmethod
    def expandvars(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.expandvars(path)
        value = _native_path_text(path)
        result = _path_expandvars(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.expandvars result allocation failed')
        return result


    @staticmethod
    def abspath(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.abspath(path)
        value = _native_path_text(path)
        result = _path_abspath(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise RuntimeError('owned os.path.abspath failed without an OS or allocation error status')
        return result


    @staticmethod
    def exists(p) -> bool:
        return exists(p)


    @staticmethod
    def lexists(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.lexists(path)
        # A no-follow record also observes dangling links. The ordinary-object
        # helper owns fspath/bytes conversion and predicate error suppression.
        result = _path_lexists_result(path)
        if ptr_is_null(result):
            raise RuntimeError("owned os.path.lexists helper returned NULL without an exception")
        if isinstance(result, BaseException):
            raise result
        return result


    @staticmethod
    def isfile(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.isfile(path)
        if isinstance(path, int):
            raise NotImplementedError("owned os.path.isfile file descriptors are not implemented")
        try:
            value = _native_file_path(path)
        except (OSError, ValueError):
            return False
        result = _path_isfile(value)
        if _error_pending():
            raise
        return result != 0


    @staticmethod
    def isdir(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.isdir(path)
        if isinstance(path, int):
            raise NotImplementedError("owned os.path.isdir file descriptors are not implemented")
        try:
            value = _native_file_path(path)
        except (OSError, ValueError):
            return False
        result = _path_isdir(value)
        if _error_pending():
            raise
        return result != 0


    @staticmethod
    def isabs(p) -> bool:
        path = fspath(p)
        if _platform_name != "win32":
            return path.startswith("/")
        # A share or device, or a drive with a root.
        path = path[:3].replace("/", "\\")
        return path.startswith("\\\\") or path[1:3] == ":\\"

    @staticmethod
    def islink(path):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.islink(path)
        # This ordinary-object ABI owns fspath, bytes paths and predicate
        # suppression; it transfers a bool or the original exception object.
        result = _path_islink_result(path)
        if ptr_is_null(result):
            raise RuntimeError("owned os.path.islink helper returned NULL without an exception")
        if isinstance(result, BaseException):
            raise result
        return result


    @staticmethod
    def getmtime(filename):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.getmtime(filename)
        value = _native_file_path(filename)
        result = _path_getmtime(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.getmtime result allocation failed')
        return result


    @staticmethod
    def getsize(filename):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.getsize(filename)
        value = _native_file_path(filename)
        result = _path_getsize(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.getsize result allocation failed')
        return result


    @staticmethod
    def samestat(s1, s2):
        return s1.st_ino == s2.st_ino and s1.st_dev == s2.st_dev

    @staticmethod
    def samefile(f1, f2):
        return path.samestat(stat(f1), stat(f2))

    @staticmethod
    def sameopenfile(fp1, fp2):
        return path.samestat(fstat(fp1), fstat(fp2))

    @staticmethod
    def commonpath(paths) -> str:
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.commonpath(paths)
        values = [_native_path_text(value) for value in paths]
        result = _path_commonpath(values)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.commonpath result allocation failed')
        return result

    @staticmethod
    def commonprefix(m):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.commonprefix(m)
        values = [_native_path_text(value) for value in m]
        result = _path_commonprefix(values)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise MemoryError('owned os.path.commonprefix result allocation failed')
        return result

    @staticmethod
    def relpath(path, start=None):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.relpath(path, start)
        value = _native_path_text(path)
        origin = "." if start is None else _native_path_text(start)
        result = _path_relpath(value, origin)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise RuntimeError('owned os.path.relpath failed without an OS or allocation error status')
        return result

    @staticmethod
    def realpath(filename, *, strict=False):
        if _native_sys.implementation.name != "pcc":
            return _native_os.path.realpath(filename, strict=strict)
        if strict:
            raise NotImplementedError("owned os.path.realpath strict lookup is not implemented")
        value = _native_file_path(filename)
        result = _path_realpath(value)
        if _error_pending():
            raise
        if ptr_is_null(result):
            raise RuntimeError('owned os.path.realpath failed without an OS or allocation error status')
        return result


path = _path()

if _native_sys.implementation.name == "pcc":
    # As CPython's os does: a run-time import of "os.path" finds it here.
    _native_sys.modules["os.path"] = path
