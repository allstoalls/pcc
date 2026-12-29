"""CPython's ``posix`` module over the runtime's numbered system calls.

``os`` takes its names from here, as CPython's does. What only one system has
is in ``_posix_darwin`` and ``_posix_linux``. The functions that few programs
use are in ``_posix_system`` and ``_posix_programs``, which a program links on
demand. Windows has none of them: there ``import posix`` fails.
"""
import sys as _sys

from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    free, fstat_fields, load_i32, load_i64, malloc, ptr_is_null, stack_alloc, store_i64,
)

import _posixcall as _k
from pcc.stdlib import _structseq

# CPython has these functions in C.
__pcc_builtin_functions__ = True

try:
    from _os_generic import GenericAlias as _GenericAlias
except ImportError:
    _GenericAlias = None

if _sys.platform == "darwin":
    from _posix_darwin import *
    from _posix_darwin import (
        _COPYFILE_ACL, _COPYFILE_DATA, _COPYFILE_STAT, _COPYFILE_XATTR, _close_range,
        _directory_entries, _fcopyfile, _have_functions,
    )
else:
    from _posix_linux import *
    from _posix_linux import _close_range, _directory_entries, _have_functions, _unsigned

# c_obj results transfer an independent owner (or the immortal None).
_settle_executable = extern("py_sys_executable_resolve", (), c_rawptr)
_getcwd = extern("py_os_getcwd_str", (), c_obj)
_cpu_count = extern("py_os_cpu_count", (), c_obj)
_listdir = extern("py_os_listdir", (c_obj,), c_obj)
_urandom = extern("py_os_urandom", (c_obj,), c_obj)
_putenv = extern("py_os_putenv", (c_obj, c_obj), c_obj)
_unsetenv = extern("py_os_unsetenv", (c_obj,), c_obj)
_environ_snapshot = extern("py_os_environ_snapshot", (), c_obj)
_process_exit = extern("pcc_platform_exit", (c_int64,), c_void)
_process_abort = extern("pcc_platform_abort", (), c_void)
_open_function = extern("py_os_open_function", (), c_obj)
_close_function = extern("py_os_close_function", (), c_obj)
_mkdir_function = extern("py_os_mkdir_function", (), c_obj)
_pwrite_function = extern("py_os_pwrite_function", (), c_obj)
_ftruncate_function = extern("py_os_ftruncate_function", (), c_obj)

# The function objects that direct calls of these names also reach.
open = _open_function()
close = _close_function()
mkdir = _mkdir_function()
pwrite = _pwrite_function()
ftruncate = _ftruncate_function()

error = OSError

F_OK = 0
R_OK = 4
W_OK = 2
X_OK = 1
TMP_MAX = 238328 if _sys.platform != "darwin" else 308915776

_WITH_FD = "string, bytes, os.PathLike or integer"
_WITH_FD_OR_NONE = "string, bytes, os.PathLike, integer or None"


def _owned(result):
    if _k.error_pending():
        raise
    return result


# ---------------------------------------------------------------- structures

def _hidden(position):
    return property(lambda self: _structseq.hidden_fields(self)[position])


_STAT_FIELDS = ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid", "st_size",
                "st_atime", "st_mtime", "st_ctime")
_STAT_SEQUENCE_NAMES = _STAT_FIELDS[:7] + ("unnamed field",) * 3
if _k.DARWIN:
    _STAT_PLATFORM_NAMES = ("st_blksize", "st_blocks", "st_rdev", "st_flags", "st_gen",
                            "st_birthtime")
else:
    _STAT_PLATFORM_NAMES = ("st_blksize", "st_blocks", "st_rdev")
_STAT_HIDDEN_NAMES = ("st_atime", "st_mtime", "st_ctime", "st_atime_ns", "st_mtime_ns",
                      "st_ctime_ns") + _STAT_PLATFORM_NAMES
_STAT_NAMES = _STAT_SEQUENCE_NAMES + _STAT_HIDDEN_NAMES


def _stat_time(value, position):
    # Built from a bare tuple, a float time is the integer item, as in CPython.
    result = _structseq.hidden_fields(value)[position]
    return value[7 + position] if result is None else result


class stat_result(tuple):
    """stat_result: Result from stat, fstat, or lstat.

    This object may be accessed either as a tuple of
      (mode, ino, dev, nlink, uid, gid, size, atime, mtime, ctime)
    or via the attributes st_mode, st_ino, st_dev, st_nlink, st_uid, and so on.
    """
    __module__ = "os"
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _STAT_FIELDS[:7]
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

    st_atime_ns = _hidden(3)
    st_mtime_ns = _hidden(4)
    st_ctime_ns = _hidden(5)
    st_blksize = _hidden(6)
    st_blocks = _hidden(7)
    st_rdev = _hidden(8)
    if _k.DARWIN:
        st_flags = _hidden(9)
        st_gen = _hidden(10)
        st_birthtime = _hidden(11)

    def __repr__(self):
        return _structseq.described(self, "os.stat_result", _STAT_FIELDS)

    def __reduce__(self):
        hidden = _structseq.hidden_fields(self)
        fields = {}
        for position in range(len(_STAT_HIDDEN_NAMES)):
            fields[_STAT_HIDDEN_NAMES[position]] = hidden[position]
        return type(self), (tuple(self), fields)


def _unsigned(value):
    return value & 0xFFFFFFFFFFFFFFFF if value < 0 else value


def _device(value):
    return -1 if value == -1 else _unsigned(value)


def _stat_result(record):
    """The result of a record of twenty words (freestanding_*_posix)."""
    # Words 7 to 12: access, modification and change time.
    access = load_i64(record, 56)
    access_part = load_i64(record, 64)
    change = load_i64(record, 72)
    change_part = load_i64(record, 80)
    status = load_i64(record, 88)
    status_part = load_i64(record, 96)
    values = [
        load_i64(record, 0), _unsigned(load_i64(record, 8)), _device(load_i64(record, 16)),
        load_i64(record, 24), _k.identifier_value(load_i64(record, 32)),
        _k.identifier_value(load_i64(record, 40)), load_i64(record, 48),
        access, change, status,
        access + access_part * 1e-9, change + change_part * 1e-9, status + status_part * 1e-9,
        access * 1000000000 + access_part, change * 1000000000 + change_part,
        status * 1000000000 + status_part,
        load_i64(record, 104), load_i64(record, 112), _device(load_i64(record, 120)),
    ]
    if _k.DARWIN:
        values.append(load_i64(record, 128))
        values.append(load_i64(record, 136))
        values.append(load_i64(record, 144) + load_i64(record, 152) * 1e-9)
    return stat_result(values)


def _stat_descriptor(fd, filename=None):
    record = stack_alloc(160)
    result = fstat_fields(fd, record)
    while result == -4:
        _k.check_signals()
        result = fstat_fields(fd, record)
    if result < 0:
        _k.fail(result, filename)
    return _stat_result(record)


def _stat_name(name, directory, follow, filename):
    record = stack_alloc(160)
    result = _k.system_call(1262, directory, _k.bytes_address(name),
                            0 if follow else _k.AT_SYMLINK_NOFOLLOW, record)
    if result < 0:
        _k.fail(result, filename)
    return _stat_result(record)


def stat(path, *, dir_fd=None, follow_symlinks=True):
    """Perform a stat system call on the given path."""
    if _k.names_descriptor(path):
        if dir_fd is not None:
            raise ValueError("stat: can't specify dir_fd without matching path")
        if not follow_symlinks:
            raise ValueError("stat: cannot use fd and follow_symlinks together")
        return _stat_descriptor(_k.path_descriptor(path), path)
    name = _k.encoded(path, "stat", "path", _WITH_FD)
    return _stat_name(name, _k.directory(dir_fd), follow_symlinks, _k.shown(path))


def lstat(path, *, dir_fd=None):
    """Perform a stat system call on the given path, without following symbolic links."""
    name = _k.encoded(path, "lstat")
    return _stat_name(name, _k.directory(dir_fd), False, _k.shown(path))


def fstat(fd):
    """Perform a stat system call on the given file descriptor."""
    return _stat_descriptor(_k.int_argument(fd))


_TERMINAL_FIELDS = ("columns", "lines")


class terminal_size(tuple):
    """A tuple of (columns, lines) for holding terminal window size"""
    __module__ = "os"
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _TERMINAL_FIELDS
    n_fields = 2
    n_sequence_fields = 2
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _TERMINAL_FIELDS, 2, "os.terminal_size")

    columns = _structseq.named(0)
    lines = _structseq.named(1)

    def __repr__(self):
        return _structseq.described(self, "os.terminal_size", _TERMINAL_FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def get_terminal_size(fd=1, /):
    """Return the size of the terminal window as (columns, lines)."""
    window = stack_alloc(8)  # struct winsize: rows, columns, two pixel sizes
    request = 0x40087468 if _k.DARWIN else 0x5413  # TIOCGWINSZ
    _k.check(_k.system_call(16, _k.int_argument(fd), request, window))
    size = load_i32(window, 0)
    return terminal_size((size >> 16 & 0xFFFF, size & 0xFFFF))


# --------------------------------------------------------- files and folders

def _name_call(number, path, function, *operands):
    """A call that takes one path first and reports it on failure."""
    name = _k.encoded(path, function)
    result = _k.system_call(number, _k.bytes_address(name), *operands)
    if result < 0:
        _k.fail(result, _k.shown(path))
    return result


def _placed_call(number, path, function, dir_fd, second=0, third=0, fourth=0):
    """A call that takes a directory descriptor and a path."""
    name = _k.encoded(path, function)
    result = _k.system_call(number, _k.directory(dir_fd), _k.bytes_address(name),
                            second, third, fourth)
    if result < 0:
        _k.fail(result, _k.shown(path))
    return result


def getcwd():
    """Return a unicode string representing the current working directory."""
    return _owned(_getcwd())


def getcwdb():
    """Return a bytes string representing the current working directory."""
    return _owned(_getcwd()).encode("utf-8", "surrogateescape")


def chdir(path):
    """Change the current working directory to the specified path."""
    # sys.executable is resolved against the directory the program started in.
    _settle_executable()
    if _k.names_descriptor(path):
        result = _k.system_call(81, _k.path_descriptor(path))
    else:
        name = _k.encoded(path, "chdir", "path", _WITH_FD)
        result = _k.system_call(80, _k.bytes_address(name))
    if result < 0:
        _k.fail(result, _k.shown(path))


def fchdir(fd):
    """Change to the directory of the given file descriptor."""
    descriptor = _k.fileno(fd)
    _settle_executable()
    _k.check(_k.system_call(81, descriptor))


def chroot(path):
    """Change root directory to path."""
    _name_call(161, path, "chroot")


def access(path, mode, *, dir_fd=None, effective_ids=False, follow_symlinks=True):
    """Use the real uid/gid to test for access to a path."""
    name = _k.encoded(path, "access")
    wanted = _k.int_argument(mode)
    flags = 0 if follow_symlinks else _k.AT_SYMLINK_NOFOLLOW
    if effective_ids:
        flags |= 16 if _k.DARWIN else 512
    number = 269 if _k.DARWIN or flags == 0 else 439  # faccessat, faccessat2
    return _k.system_call(number, _k.directory(dir_fd), _k.bytes_address(name),
                          wanted, flags) >= 0


def chmod(path, mode, *, dir_fd=None, follow_symlinks=True):
    """Change the access permissions of a file."""
    if _k.names_descriptor(path):
        permission = _k.int_argument(mode)
        if dir_fd is not None:
            raise ValueError("chmod: can't specify dir_fd without matching path")
        if not follow_symlinks:
            raise ValueError("chmod: cannot use fd and follow_symlinks together")
        result = _k.system_call(91, _k.path_descriptor(path), permission)
    else:
        name = _k.encoded(path, "chmod", "path", _WITH_FD)
        permission = _k.int_argument(mode)
        flags = 0 if follow_symlinks else _k.AT_SYMLINK_NOFOLLOW
        number = 268 if _k.DARWIN or flags == 0 else 452  # fchmodat, fchmodat2
        result = _k.system_call(number, _k.directory(dir_fd), _k.bytes_address(name),
                                permission, flags)
        if number == 452 and result == -38:
            result = -95  # EOPNOTSUPP, as the C library reports it
    if result < 0:
        _k.fail(result, _k.shown(path))


def fchmod(fd, mode):
    """Change the access permissions of the file given by file descriptor fd."""
    _k.check(_k.system_call(91, _k.int_argument(fd), _k.int_argument(mode)))


def chown(path, uid, gid, *, dir_fd=None, follow_symlinks=True):
    """Change the owner and group id of path to the numeric uid and gid."""
    descriptor = _k.names_descriptor(path)
    if not descriptor:
        name = _k.encoded(path, "chown", "path", _WITH_FD)
    owner = _k.identifier(uid, "uid")
    group = _k.identifier(gid, "gid")
    if descriptor:
        if dir_fd is not None:
            raise ValueError("chown: can't specify both dir_fd and fd")
        if not follow_symlinks:
            raise ValueError("chown: cannot use fd and follow_symlinks together")
        result = _k.system_call(93, _k.path_descriptor(path), owner, group)
    else:
        result = _k.system_call(260, _k.directory(dir_fd), _k.bytes_address(name), owner, group,
                                0 if follow_symlinks else _k.AT_SYMLINK_NOFOLLOW)
    if result < 0:
        _k.fail(result, _k.shown(path))


def lchown(path, uid, gid):
    """Change the owner and group id of path to the numeric uid and gid.

    This function will not follow symbolic links."""
    name = _k.encoded(path, "lchown")
    result = _k.system_call(260, _k.AT_FDCWD, _k.bytes_address(name), _k.identifier(uid, "uid"),
                            _k.identifier(gid, "gid"), _k.AT_SYMLINK_NOFOLLOW)
    if result < 0:
        _k.fail(result, _k.shown(path))


def fchown(fd, uid, gid):
    """Change the owner and group id of the file specified by file descriptor."""
    _k.check(_k.system_call(93, _k.int_argument(fd), _k.identifier(uid, "uid"),
                            _k.identifier(gid, "gid")))


def unlink(path, *, dir_fd=None):
    """Remove a file (same as remove())."""
    _placed_call(263, path, "unlink", dir_fd)


def remove(path, *, dir_fd=None):
    """Remove a file (same as unlink())."""
    _placed_call(263, path, "remove", dir_fd)


def rmdir(path, *, dir_fd=None):
    """Remove a directory."""
    _placed_call(263, path, "rmdir", dir_fd, 128 if _k.DARWIN else 512)  # AT_REMOVEDIR


def _renamed(function, src, dst, src_dir_fd, dst_dir_fd):
    source = _k.encoded(src, function, "src")
    target = _k.encoded(dst, function, "dst")
    result = _k.system_call(264, _k.directory(src_dir_fd), _k.bytes_address(source),
                            _k.directory(dst_dir_fd), _k.bytes_address(target))
    if result < 0:
        _k.fail(result, _k.shown(src), _k.shown(dst))


def rename(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    """Rename a file or directory."""
    _renamed("rename", src, dst, src_dir_fd, dst_dir_fd)


def replace(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    """Rename a file or directory, overwriting the destination."""
    _renamed("replace", src, dst, src_dir_fd, dst_dir_fd)


def link(src, dst, *, src_dir_fd=None, dst_dir_fd=None, follow_symlinks=True):
    """Create a hard link to a file."""
    source = _k.encoded(src, "link", "src")
    target = _k.encoded(dst, "link", "dst")
    flags = 0
    if follow_symlinks:
        flags = 64 if _k.DARWIN else 1024  # AT_SYMLINK_FOLLOW
    result = _k.system_call(265, _k.directory(src_dir_fd), _k.bytes_address(source),
                            _k.directory(dst_dir_fd), _k.bytes_address(target), flags)
    if result < 0:
        _k.fail(result, _k.shown(src), _k.shown(dst))


def symlink(src, dst, target_is_directory=False, *, dir_fd=None):
    """Create a symbolic link pointing to src named dst."""
    source = _k.encoded(src, "symlink", "src")
    target = _k.encoded(dst, "symlink", "dst")
    result = _k.system_call(266, _k.bytes_address(source), _k.directory(dir_fd),
                            _k.bytes_address(target))
    if result < 0:
        _k.fail(result, _k.shown(src), _k.shown(dst))


def readlink(path, *, dir_fd=None):
    """Return a string representing the path to which the symbolic link points."""
    name = _k.encoded(path, "readlink")
    buffer = stack_alloc(4096)
    size = _k.system_call(267, _k.directory(dir_fd), _k.bytes_address(name), buffer, 4096)
    filename = _k.shown(path)
    if size < 0:
        _k.fail(size, filename)
    text = _k.new_bytes(buffer, size)
    if isinstance(filename, bytes):
        return text
    return text.decode("utf-8", "surrogateescape")


def mkfifo(path, mode=0o666, *, dir_fd=None):
    """Create a "fifo" (a POSIX named pipe)."""
    name = _k.encoded(path, "mkfifo")
    _k.check(_k.system_call(1021, _k.directory(dir_fd), _k.bytes_address(name),
                            _k.int_argument(mode) & 0xFFFF))


def mknod(path, mode=0o600, device=0, *, dir_fd=None):
    """Create a node in the file system."""
    name = _k.encoded(path, "mknod")
    _k.check(_k.system_call(259, _k.directory(dir_fd), _k.bytes_address(name),
                            _k.int_argument(mode) & 0xFFFF, _k.index(device) & 0xFFFFFFFFFFFFFFF))


def truncate(path, length):
    """Truncate a file, specified by path, to a specific length."""
    if _k.names_descriptor(path):
        _k.check(_k.system_call(77, _k.path_descriptor(path), _k.integer(length)))
        return
    name = _k.encoded(path, "truncate", "path", _WITH_FD)
    result = _k.system_call(76, _k.bytes_address(name), _k.integer(length))
    if result < 0:
        _k.fail(result, _k.shown(path))


_BILLION = 1000000000


def _seconds(value):
    if value < -9223372036854775808 or value > 9223372036854775807:
        raise OverflowError("timestamp out of range for platform time_t")
    return value


def _timestamp(value):
    """One ``times`` item as (seconds, nanoseconds), rounded toward negative
    infinity step by step as CPython's _PyTime_DoubleToDenominator does.
    An int is taken exactly; any other real number (``__float__`` or
    ``__index__``) goes through float, as PyFloat_AsDouble does."""
    if isinstance(value, int):
        return _seconds(_k.index(value)), 0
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
    whole = float(int(value))
    part = (value - whole) * 1e9
    nanoseconds = int(part)
    if nanoseconds > part:
        nanoseconds = nanoseconds - 1
    if nanoseconds >= _BILLION:
        nanoseconds = nanoseconds - _BILLION
        whole = whole + 1.0
    elif nanoseconds < 0:
        nanoseconds = nanoseconds + _BILLION
        whole = whole - 1.0
    return _seconds(int(whole)), nanoseconds


def utime(path, times=None, *, ns=None, dir_fd=None, follow_symlinks=True):
    """Set the access and modified time of path."""
    descriptor = _k.names_descriptor(path)
    if not descriptor:
        name = _k.encoded(path, "utime", "path", _WITH_FD)
    if times is not None and ns is not None:
        raise ValueError("utime: you may specify either 'times' or 'ns' but not both")
    record = 0
    if times is not None:
        if type(times) is not tuple or len(times) != 2:
            raise TypeError("utime: 'times' must be either a tuple of two numbers or None")
        first = _timestamp(times[0])
        second = _timestamp(times[1])
        record = stack_alloc(32)
        store_i64(record, 0, first[0])
        store_i64(record, 8, first[1])
        store_i64(record, 16, second[0])
        store_i64(record, 24, second[1])
    elif ns is not None:
        if type(ns) is not tuple or len(ns) != 2:
            raise TypeError("utime: 'ns' must be a tuple of two ints")
        access_time = _k.index(ns[0])
        change_time = _k.index(ns[1])
        record = stack_alloc(32)
        store_i64(record, 0, _seconds(access_time // _BILLION))
        store_i64(record, 8, access_time % _BILLION)
        store_i64(record, 16, _seconds(change_time // _BILLION))
        store_i64(record, 24, change_time % _BILLION)
    if descriptor:
        if dir_fd is not None:
            raise ValueError("utime: can't specify dir_fd without matching path")
        if not follow_symlinks:
            raise ValueError("utime: cannot use fd and follow_symlinks together")
        result = _k.system_call(280, _k.path_descriptor(path), 0, record)
    else:
        result = _k.system_call(280, _k.directory(dir_fd), _k.bytes_address(name), record,
                                0 if follow_symlinks else _k.AT_SYMLINK_NOFOLLOW)
    if result < 0:
        _k.fail(result, _k.shown(path))


def _entries(path, function):
    """The entries of a folder, a path or a descriptor, as (name, type, inode)."""
    if _k.names_descriptor(path):
        fd = _k.path_descriptor(path)
        command = 67 if _k.DARWIN else 1030  # F_DUPFD_CLOEXEC
        copy = _k.check(_k.call(72, fd, command, 0, 0, 0, 0))
        entries = _directory_entries(copy)
        if isinstance(entries, int):
            _k.fail(entries)
        # The copy shares its position with the caller's descriptor.
        _k.call(8, fd, 0, 0, 0, 0, 0)
        return entries
    name = _k.encoded(path, function, "path", _WITH_FD_OR_NONE)
    entries = _k.system_call(257, _k.AT_FDCWD, _k.bytes_address(name),
                             O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NONBLOCK)
    if entries >= 0:
        entries = _directory_entries(entries)
    if isinstance(entries, int):
        _k.fail(entries, _k.shown(path))
    return entries


def listdir(path=None):
    """Return a list containing the names of the files in the directory."""
    if path is None:
        path = "."
    if type(path) is str and "\0" not in path:
        return _owned(_listdir(path))
    names = [entry[0] for entry in _entries(path, "listdir")]
    if isinstance(_k.shown(path), bytes):
        return names
    return [name.decode("utf-8", "surrogateescape") for name in names]


class DirEntry:
    __slots__ = ("name", "path", "_type", "_inode", "_directory", "_stat", "_lstat")

    def __init__(self, *arguments):
        raise TypeError("cannot create 'posix.DirEntry' instances")

    if _GenericAlias is not None:
        __class_getitem__ = classmethod(_GenericAlias)

    def __repr__(self):
        return "<DirEntry " + repr(self.name) + ">"

    def __fspath__(self):
        """Returns the path for the entry."""
        return self.path

    def inode(self):
        """Return inode of the entry; cached per entry."""
        return self._inode

    def _fetch(self, follow):
        # An entry of a folder given by its descriptor is relative to it.
        if self._directory is None:
            name = self.path
            directory = _k.AT_FDCWD
        else:
            name = self.name
            directory = self._directory
        return _stat_name(_k.encoded(name, "DirEntry"), directory, follow, self.path)

    def stat(self, *, follow_symlinks=True):
        """Return stat_result object for the entry; cached per entry."""
        if not follow_symlinks:
            if self._lstat is None:
                self._lstat = self._fetch(False)
            return self._lstat
        if self._stat is None:
            if self.is_symlink():
                self._stat = self._fetch(True)
            else:
                self._stat = self.stat(follow_symlinks=False)
        return self._stat

    def _is(self, kind, follow):
        # The types of a folder's records are bits 12 to 15 of st_mode.
        if self._type != 0 and not (follow and self._type == 10):
            return self._type == kind
        try:
            result = self.stat(follow_symlinks=follow)
        except FileNotFoundError:
            return False
        return result.st_mode >> 12 & 15 == kind

    def is_dir(self, *, follow_symlinks=True):
        """Return True if the entry is a directory; cached per entry."""
        return self._is(4, follow_symlinks)

    def is_file(self, *, follow_symlinks=True):
        """Return True if the entry is a file; cached per entry."""
        return self._is(8, follow_symlinks)

    def is_symlink(self):
        """Return True if the entry is a symbolic link; cached per entry."""
        return self._is(10, False)

    def is_junction(self):
        """Return True if the entry is a junction; cached per entry."""
        return False


class _ScandirIterator:
    """The entries of a folder, read when the iterator is made."""
    __slots__ = ("_entries", "_position", "_prefix", "_text", "_directory")

    def __init__(self, path):
        self._entries = _entries(path, "scandir")
        self._position = 0
        self._directory = None
        self._prefix = None
        self._text = True
        if _k.names_descriptor(path):
            self._directory = _k.path_descriptor(path)
            return
        prefix = _k.shown(path)
        self._text = isinstance(prefix, str)
        if self._text:
            self._prefix = prefix if prefix.endswith("/") or not prefix else prefix + "/"
        else:
            self._prefix = prefix if prefix.endswith(b"/") or not prefix else prefix + b"/"

    def __iter__(self):
        return self

    def __next__(self):
        entries = self._entries
        if self._position >= len(entries):
            raise StopIteration
        name, kind, inode = entries[self._position]
        self._position += 1
        if self._text:
            name = name.decode("utf-8", "surrogateescape")
        entry = object.__new__(DirEntry)
        entry.name = name
        entry.path = name if self._prefix is None else self._prefix + name
        entry._type = kind
        entry._inode = inode
        entry._directory = self._directory
        entry._stat = None
        entry._lstat = None
        return entry

    def close(self):
        self._entries = ()

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        self.close()


_ScandirIterator.__name__ = _ScandirIterator.__qualname__ = "ScandirIterator"


def scandir(path=None):
    """Return an iterator of DirEntry objects for given path."""
    return _ScandirIterator("." if path is None else path)


# -------------------------------------------------------------- descriptors

def fsync(fd):
    """Force write of fd to disk."""
    _k.check(_k.system_call(74, _k.fileno(fd)))


def closerange(fd_low, fd_high, /):
    """Closes all file descriptors in [fd_low, fd_high), ignoring errors."""
    first = _k.int_argument(fd_low)
    last = _k.int_argument(fd_high) - 1
    _close_range(max(first, 0), last)


def dup(fd, /):
    """Return a duplicate of a file descriptor."""
    command = 67 if _k.DARWIN else 1030  # F_DUPFD_CLOEXEC
    return _k.check(_k.system_call(72, _k.int_argument(fd), command, 0))


def dup2(fd, fd2, inheritable=True):
    """Duplicate file descriptor."""
    source = _k.int_argument(fd)
    target = _k.int_argument(fd2)
    if source < 0 or target < 0:
        _k.fail(-9)
    result = _k.check(_k.system_call(33, source, target))
    if not inheritable and source != target:
        _k.check(_k.call(1061, target, 0, 0, 0, 0, 0))
    return result


def lseek(fd, position, whence, /):
    """Set the position of a file descriptor.  Return the new position."""
    number = _k.int_argument(fd)
    distance = _k.integer(position)
    return _k.check(_k.call(8, number, distance, _k.int_argument(whence), 0, 0, 0))


def read(fd, length, /):
    """Read from a file descriptor.  Returns a bytes object."""
    descriptor = _k.int_argument(fd)
    count = _k.size_integer(length)
    if count < 0:
        _k.fail(-22)
    if count > 2147483647 and _k.DARWIN:
        count = 2147483647
    return _read(0, descriptor, count, 0)


def pread(fd, length, offset, /):
    """Read a number of bytes from a file descriptor starting at a particular offset."""
    descriptor = _k.int_argument(fd)
    count = _k.size_integer(length)
    position = _k.integer(offset)
    if count < 0:
        _k.fail(-22)
    return _read(17, descriptor, count, position)


def _read(number, descriptor, count, position):
    buffer = malloc(count or 1)
    if ptr_is_null(buffer):
        raise MemoryError()
    try:
        size = _k.check(_k.system_call(number, descriptor, buffer, count, position))
        return _owned(_k.new_bytes(buffer, size))
    finally:
        free(buffer)


def write(fd, data, /):
    """Write a bytes object to a file descriptor."""
    descriptor = _k.int_argument(fd)
    if type(data) is bytes:
        count = len(data)
        if count > 2147483647 and _k.DARWIN:
            count = 2147483647
        return _k.check(_k.system_call(1, descriptor, _k.bytes_address(data), count))
    memory = _k.Buffers((data,), False)
    try:
        count = memory.total
        if count > 2147483647 and _k.DARWIN:
            count = 2147483647
        return _k.check(_k.system_call(1, descriptor, memory.data(), count))
    finally:
        memory.release()


def readinto(fd, buffer, /):
    """Read into a buffer object from a file descriptor."""
    descriptor = _k.int_argument(fd)
    if isinstance(buffer, bytes):
        raise TypeError("readinto() argument 2 must be read-write bytes-like object, not bytes")
    memory = _k.Buffers((buffer,), True)
    try:
        return _k.check(_k.system_call(0, descriptor, memory.data(), memory.total))
    finally:
        memory.release()


def get_inheritable(fd, /):
    """Get the close-on-exe flag of the specified file descriptor."""
    flags = _k.check(_k.call(72, _k.int_argument(fd), 1, 0, 0, 0, 0))
    return flags & 1 == 0


def set_inheritable(fd, inheritable, /):
    """Set the inheritable flag of the specified file descriptor."""
    descriptor = _k.int_argument(fd)
    _k.check(_k.call(1061, descriptor, 1 if _k.int_argument(inheritable) else 0, 0, 0, 0, 0))


def get_blocking(fd, /):
    """Get the blocking mode of the file descriptor."""
    return _k.check(_k.call(72, _k.int_argument(fd), 3, 0, 0, 0, 0)) & O_NONBLOCK == 0


def set_blocking(fd, blocking, /):
    """Set the blocking mode of the specified file descriptor."""
    descriptor = _k.int_argument(fd)
    flags = _k.check(_k.call(72, descriptor, 3, 0, 0, 0, 0))
    wanted = flags & ~O_NONBLOCK if blocking else flags | O_NONBLOCK
    if wanted != flags:
        _k.check(_k.call(72, descriptor, 4, wanted, 0, 0, 0))


def pipe():
    """Create a pipe."""
    pair = stack_alloc(8)
    # Both ends are not inheritable: O_CLOEXEC where the kernel takes it.
    if _k.DARWIN:
        _k.check(_k.call(22, pair, 0, 0, 0, 0, 0))
    else:
        _k.check(_k.call(293, pair, O_CLOEXEC, 0, 0, 0, 0))
    reader = load_i32(pair, 0)
    writer = load_i32(pair, 4)
    if _k.DARWIN:
        _k.call(1061, reader, 0, 0, 0, 0, 0)
        _k.call(1061, writer, 0, 0, 0, 0, 0)
    return reader, writer


# ---------------------------------------------------------------- terminals

def isatty(fd, /):
    """Return True if the fd is connected to a terminal."""
    state = stack_alloc(80)  # struct termios
    return _k.call(1040, _k.int_argument(fd), state, 0, 0, 0, 0) >= 0


# ----------------------------------------------------- users and the process

def getpid():
    """Return the current process id."""
    return _k.call(39, 0, 0, 0, 0, 0, 0)


def getppid():
    """Return the parent's process id."""
    return _k.call(110, 0, 0, 0, 0, 0, 0)


def getuid():
    """Return the current process's user id."""
    return _k.identifier_value(_k.call(102, 0, 0, 0, 0, 0, 0))


def getgid():
    """Return the current process's group id."""
    return _k.identifier_value(_k.call(104, 0, 0, 0, 0, 0, 0))


def umask(mask, /):
    """Set the current numeric umask and return the previous umask."""
    return _k.check(_k.call(95, _k.int_argument(mask) & 0xFFFF, 0, 0, 0, 0, 0))


def cpu_count():
    """Return the number of logical CPUs in the system."""
    result = _owned(_cpu_count())
    return result if result > 0 else None


def urandom(size, /):
    """Return a bytes object containing random bytes suitable for cryptographic use."""
    count = _k.size_integer(size)
    if count < 0:
        raise ValueError("negative argument not allowed")
    return _owned(_urandom(count))


def strerror(code, /):
    """Translate an error code to a message string."""
    return _k.message(_k.int_argument(code))


def abort():
    """Abort the interpreter immediately.

    This function 'dumps core' or otherwise fails in the hardest way possible
    on the hosting operating system.  This function never returns."""
    _process_abort()


def _exit(status):
    """Exit to the system with specified status, without normal exit processing."""
    _process_exit(_k.int_argument(status))


def putenv(name, value, /):
    """Change or add an environment variable."""
    key = _k.converted(name)
    text = _k.converted(value)
    if b"=" in key:
        raise ValueError("illegal environment variable name")
    if not key:
        _k.fail(-22)
    _owned(_putenv(key.decode("utf-8", "surrogateescape"),
                   text.decode("utf-8", "surrogateescape")))


def unsetenv(name, /):
    """Delete an environment variable."""
    key = _k.converted(name)
    if b"=" in key or not key:
        _k.fail(-22)
    _owned(_unsetenv(key.decode("utf-8", "surrogateescape")))


if not _k.DARWIN:  # glibc has clearenv()
    def _clearenv():
        """Remove every environment variable."""
        for name in _owned(_environ_snapshot()):
            _owned(_unsetenv(name))


def _create_environ():
    """Create the environment dictionary."""
    result = {}
    for key, value in _owned(_environ_snapshot()).items():
        result[key.encode("utf-8", "surrogateescape")] = value.encode("utf-8", "surrogateescape")
    return result


# ------------------------------------------------------------------- signals

def kill(pid, signal, /):
    """Kill a process with a signal."""
    process = _k.int_argument(pid)
    _k.check(_k.call(62, process, _k.int_argument(signal), 0, 0, 0, 0))
    _k.check_signals()


# ------------------------------------------------------------ path arithmetic

def fspath(path):
    """Return the file system path representation of the object."""
    if isinstance(path, (str, bytes)):
        return path
    result = _k.fspath_result(path)
    if result is None:
        raise TypeError("expected str, bytes or os.PathLike object, not " + type(path).__name__)
    return result


def _path_splitroot_ex(p, /):
    """Split a pathname into drive, root and tail."""
    if isinstance(p, bytes):
        slash = b"/"
        empty = b""
    else:
        slash = "/"
        empty = ""
    if p[:1] != slash:
        return empty, empty, p
    if p[1:2] != slash or p[2:3] == slash:
        return empty, slash, p[1:]
    return empty, p[:2], p[2:]


def _path_normpath(path):
    """Normalize path, eliminating double slashes, etc."""
    path = fspath(path)
    if isinstance(path, bytes):
        slash = b"/"
        dot = b"."
        parent = b".."
    else:
        slash = "/"
        dot = "."
        parent = ".."
    if not path:
        return dot
    drive, root, tail = _path_splitroot_ex(path)
    parts = []
    for part in tail.split(slash):
        if not part or part == dot:
            continue
        if part != parent or (not root and not parts) or (parts and parts[-1] == parent):
            parts.append(part)
        elif parts:
            parts.pop()
    return (root + slash.join(parts)) or dot


def __getattr__(name):
    if name == "environ":
        return _create_environ()
    raise AttributeError("module 'posix' has no attribute " + repr(name))


# ------------------------------------------------------------- linked parts

try:
    from _posix_system import *
except ImportError:
    pass
try:
    from _posix_programs import *
except ImportError:
    pass
