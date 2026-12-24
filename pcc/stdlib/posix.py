"""CPython's ``posix`` module over the runtime's numbered system calls.

``os`` takes its names from here, as CPython's does. The constants, the name
tables and the calls that only one system has are in ``_posix_darwin`` and
``_posix_linux``. Windows has neither: there ``import posix`` fails.
"""
import sys as _sys

from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    free, fstat_fields, load_i32, load_i64, malloc, ptr_is_null, stack_alloc, store_i64,
)

import _posixcall as _k
from pcc.stdlib import _structseq

if _sys.platform == "darwin":
    from _posix_darwin import *
    from _posix_darwin import (
        _COPYFILE_ACL, _COPYFILE_DATA, _COPYFILE_STAT, _COPYFILE_XATTR, _add_nice,
        _close_range, _confstr_value, _directory_entries, _fcopyfile, _group_list,
        _have_functions, _initialize_groups, _load_averages, _lock_range, _login_name,
        _pathconf_value, _prepare_pseudo_terminal, _pseudo_terminal_name, _statvfs_values,
        _sysconf_value, _terminal_name,
    )
else:
    from _posix_linux import *
    from _posix_linux import (
        _add_nice, _close_range, _confstr_value, _directory_entries, _group_list,
        _have_functions, _initialize_groups, _load_averages, _lock_range, _login_name,
        _pathconf_value, _prepare_pseudo_terminal, _pseudo_terminal_name, _statvfs_values,
        _sysconf_value, _terminal_name,
    )

# c_obj results transfer an independent owner (or the immortal None).
_settle_executable = extern("py_sys_executable_resolve", (), c_rawptr)
_getcwd = extern("py_os_getcwd_str", (), c_obj)
_cpu_count = extern("py_os_cpu_count", (), c_obj)
_uname = extern("py_os_uname", (), c_obj)
_listdir = extern("py_os_listdir", (c_obj,), c_obj)
_urandom = extern("py_os_urandom", (c_obj,), c_obj)
_putenv = extern("py_os_putenv", (c_obj, c_obj), c_obj)
_unsetenv = extern("py_os_unsetenv", (c_obj,), c_obj)
_environ_snapshot = extern("py_os_environ_snapshot", (), c_obj)
_process_exit = extern("pcc_platform_exit", (c_int64,), c_void)
_live_threads = extern("pcc_thread_live_count", (), c_int64)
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
EX_OK = 0
EX_USAGE = 64
EX_DATAERR = 65
EX_NOINPUT = 66
EX_NOUSER = 67
EX_NOHOST = 68
EX_UNAVAILABLE = 69
EX_SOFTWARE = 70
EX_OSERR = 71
EX_OSFILE = 72
EX_CANTCREAT = 73
EX_IOERR = 74
EX_TEMPFAIL = 75
EX_PROTOCOL = 76
EX_NOPERM = 77
EX_CONFIG = 78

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


_STATVFS_FIELDS = ("f_bsize", "f_frsize", "f_blocks", "f_bfree", "f_bavail", "f_files",
                   "f_ffree", "f_favail", "f_flag", "f_namemax")


class statvfs_result(tuple):
    """statvfs_result: Result from statvfs or fstatvfs.

    This object may be accessed either as a tuple of
      (bsize, frsize, blocks, bfree, bavail, files, ffree, favail, flag, namemax),
    or via the attributes f_bsize, f_frsize, f_blocks, f_bfree, and so on.

    See os.statvfs for more information.
    """
    __module__ = "os"
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _STATVFS_FIELDS
    n_fields = 11
    n_sequence_fields = 10
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _STATVFS_FIELDS + ("f_fsid",), 10,
                              "os.statvfs_result")

    f_bsize = _structseq.named(0)
    f_frsize = _structseq.named(1)
    f_blocks = _structseq.named(2)
    f_bfree = _structseq.named(3)
    f_bavail = _structseq.named(4)
    f_files = _structseq.named(5)
    f_ffree = _structseq.named(6)
    f_favail = _structseq.named(7)
    f_flag = _structseq.named(8)
    f_namemax = _structseq.named(9)
    f_fsid = _hidden(0)

    def __repr__(self):
        return _structseq.described(self, "os.statvfs_result", _STATVFS_FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {"f_fsid": self.f_fsid})


def statvfs(path):
    """Perform a statvfs system call on the given path."""
    if _k.names_descriptor(path):
        name = _k.path_descriptor(path)
    else:
        name = _k.encoded(path, "statvfs", "path", _WITH_FD)
    values = _statvfs_values(name)
    if isinstance(values, int):
        _k.fail(values, _k.shown(path))
    return statvfs_result(values[:11])


def fstatvfs(fd, /):
    """Perform an fstatvfs system call on the given fd."""
    values = _statvfs_values(_k.int_argument(fd))
    if isinstance(values, int):
        _k.fail(values)
    return statvfs_result(values[:11])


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


_UNAME_FIELDS = ("sysname", "nodename", "release", "version", "machine")


class uname_result(tuple):
    """uname_result: Result from os.uname().

    This object may be accessed either as a tuple of
      (sysname, nodename, release, version, machine),
    or via the attributes sysname, nodename, release, version, and machine.

    See os.uname for more information.
    """
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _UNAME_FIELDS
    n_fields = 5
    n_sequence_fields = 5
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _UNAME_FIELDS, 5, "posix.uname_result")

    sysname = _structseq.named(0)
    nodename = _structseq.named(1)
    release = _structseq.named(2)
    version = _structseq.named(3)
    machine = _structseq.named(4)

    def __repr__(self):
        return _structseq.described(self, "posix.uname_result", _UNAME_FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def uname():
    """Return an object identifying the current operating system."""
    return uname_result(_owned(_uname()))


_TIMES_FIELDS = ("user", "system", "children_user", "children_system", "elapsed")


class times_result(tuple):
    """times_result: Result from os.times().

    This object may be accessed either as a tuple of
      (user, system, children_user, children_system, elapsed),
    or via the attributes user, system, children_user, children_system,
    and elapsed.

    See os.times for more information.
    """
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _TIMES_FIELDS
    n_fields = 5
    n_sequence_fields = 5
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _TIMES_FIELDS, 5, "posix.times_result")

    user = _structseq.named(0)
    system = _structseq.named(1)
    children_user = _structseq.named(2)
    children_system = _structseq.named(3)
    elapsed = _structseq.named(4)

    def __repr__(self):
        return _structseq.described(self, "posix.times_result", _TIMES_FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def times():
    """Return a collection containing process timing information."""
    record = stack_alloc(32)  # struct tms, in ticks of a hundredth of a second
    elapsed = _k.check(_k.call(100, record, 0, 0, 0, 0, 0))
    return times_result((load_i64(record, 0) / 100.0, load_i64(record, 8) / 100.0,
                         load_i64(record, 16) / 100.0, load_i64(record, 24) / 100.0,
                         elapsed / 100.0))


_WAITID_FIELDS = ("si_pid", "si_uid", "si_signo", "si_status", "si_code")


class waitid_result(tuple):
    """waitid_result: Result from waitid.

    This object may be accessed either as a tuple of
      (si_pid, si_uid, si_signo, si_status, si_code),
    or via the attributes si_pid, si_uid, and so on.

    See os.waitid for more information.
    """
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _WAITID_FIELDS
    n_fields = 5
    n_sequence_fields = 5
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _WAITID_FIELDS, 5, "posix.waitid_result")

    si_pid = _structseq.named(0)
    si_uid = _structseq.named(1)
    si_signo = _structseq.named(2)
    si_status = _structseq.named(3)
    si_code = _structseq.named(4)

    def __repr__(self):
        return _structseq.described(self, "posix.waitid_result", _WAITID_FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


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


def _vector_call(number, function, fd, buffers, writable, offset):
    if not hasattr(buffers, "__getitem__") or not hasattr(buffers, "__len__"):
        raise TypeError(function + "() arg 2 must be a sequence")
    memory = _k.Buffers(buffers, writable)
    try:
        return _k.check(_k.system_call(number, fd, memory.address, memory.count, offset))
    finally:
        memory.release()


def readv(fd, buffers, /):
    """Read from a file descriptor fd into an iterable of buffers."""
    return _vector_call(19, "readv", _k.int_argument(fd), buffers, True, 0)


def writev(fd, buffers, /):
    """Iterate over buffers, and write the contents of each to a file descriptor."""
    return _vector_call(20, "writev", _k.int_argument(fd), buffers, False, 0)


def _placed_vector(number, function, fd, buffers, writable, offset, flags):
    descriptor = _k.int_argument(fd)
    position = _k.integer(offset)
    options = _k.int_argument(flags)
    if options != 0 and _k.DARWIN:
        raise NotImplementedError(function + "2: flags unavailable on this platform")
    return _vector_call(number, function, descriptor, buffers, writable, position)


def preadv(fd, buffers, offset, flags=0, /):
    """Reads from a file descriptor into a number of mutable bytes-like objects."""
    return _placed_vector(295, "preadv", fd, buffers, True, offset, flags)


def pwritev(fd, buffers, offset, flags=0, /):
    """Writes the contents of bytes-like objects to a file descriptor at a given offset."""
    return _placed_vector(296, "pwritev", fd, buffers, False, offset, flags)


def lockf(fd, command, length, /):
    """Apply, test or remove a POSIX lock on an open file descriptor."""
    _k.check(_lock_range(_k.int_argument(fd), _k.int_argument(command), _k.integer(length)))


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


def ttyname(fd, /):
    """Return the name of the terminal device connected to 'fd'."""
    return _terminal_name(_k.int_argument(fd))


def ctermid():
    """Return the name of the controlling terminal for this process."""
    return "/dev/tty"


def device_encoding(fd):
    """Return a string describing the encoding of a terminal's file descriptor."""
    return "UTF-8" if isatty(fd) else None


def tcgetpgrp(fd, /):
    """Return the process group associated with the terminal specified by fd."""
    group = stack_alloc(8)
    request = 0x40047477 if _k.DARWIN else 0x540F  # TIOCGPGRP
    _k.check(_k.call(16, _k.int_argument(fd), request, group, 0, 0, 0))
    return load_i32(group, 0)


def tcsetpgrp(fd, pgid, /):
    """Set the process group associated with the terminal specified by fd."""
    group = stack_alloc(8)
    descriptor = _k.int_argument(fd)
    store_i64(group, 0, _k.int_argument(pgid) & 0xFFFFFFFF)
    request = 0x80047476 if _k.DARWIN else 0x5410  # TIOCSPGRP
    _k.check(_k.system_call(16, descriptor, request, group))


def posix_openpt(oflag, /):
    """Open and return a file descriptor for a master pseudo-terminal device."""
    flags = _k.int_argument(oflag)
    if _k.DARWIN:
        result = _k.check(_k.call(1017, flags, 0, 0, 0, 0, 0))
    else:
        result = _k.check(_k.call(257, _k.AT_FDCWD, _k.bytes_address(b"/dev/ptmx"), flags,
                                  0, 0, 0))
    _k.call(1061, result, 0, 0, 0, 0, 0)
    return result


def grantpt(fd, /):
    """Grant access to the slave pseudo-terminal device."""
    _k.check(_k.call(1018, _k.int_argument(fd), 0, 0, 0, 0, 0))


def unlockpt(fd, /):
    """Unlock a pseudo-terminal master/slave pair."""
    _k.check(_k.call(1019, _k.int_argument(fd), 0, 0, 0, 0, 0))


def ptsname(fd, /):
    """Return the name of the slave pseudo-terminal device."""
    return _pseudo_terminal_name(_k.int_argument(fd))


def openpty():
    """Open a pseudo-terminal."""
    controller = posix_openpt(O_RDWR | O_NOCTTY)
    try:
        _prepare_pseudo_terminal(controller)
        name = _pseudo_terminal_name(controller).encode()
        terminal = _k.check(_k.call(257, _k.AT_FDCWD, _k.bytes_address(name),
                                    O_RDWR | O_NOCTTY | O_CLOEXEC, 0, 0, 0))
    except OSError:
        _k.call(3, controller, 0, 0, 0, 0, 0)
        raise
    return controller, terminal


def login_tty(fd, /):
    """Prepare the tty of which fd is a file descriptor for a new login session."""
    _k.check(_k.call(1020, _k.int_argument(fd), 0, 0, 0, 0, 0))


# -------------------------------------------------------- ends of processes

def _wait_status(status):
    return _k.int_argument(status)


def WCOREDUMP(status, /):
    """Return True if the process returning status was dumped to a core file."""
    return _wait_status(status) & 0x80 != 0


def WIFCONTINUED(status):
    """Return True if a particular process was continued from a job control stop.

    Return True if the process returning status was continued from a
    job control stop.
    """
    number = _wait_status(status)
    if _k.DARWIN:
        return number & 0x7F == 0x7F and number >> 8 == 0x13
    return number == 0xFFFF


def WIFSTOPPED(status):
    """Return True if the process returning status was stopped."""
    number = _wait_status(status)
    if _k.DARWIN:
        return number & 0x7F == 0x7F and number >> 8 != 0x13
    return number & 0xFF == 0x7F


def WIFSIGNALED(status):
    """Return True if the process returning status was terminated by a signal."""
    return _wait_status(status) & 0x7F not in (0, 0x7F)


def WIFEXITED(status):
    """Return True if the process returning status exited via the exit() system call."""
    return _wait_status(status) & 0x7F == 0


def WEXITSTATUS(status):
    """Return the process return code from status."""
    return _wait_status(status) >> 8 & 0xFF


def WTERMSIG(status):
    """Return the signal that terminated the process that provided the status value."""
    return _wait_status(status) & 0x7F


def WSTOPSIG(status):
    """Return the signal that stopped the process that provided the status value."""
    number = _wait_status(status) >> 8
    return number if _k.DARWIN else number & 0xFF


def waitstatus_to_exitcode(status):
    """Convert a wait status to an exit code.

    On Unix:

    * If WIFEXITED(status) is true, return WEXITSTATUS(status).
    * If WIFSIGNALED(status) is true, return -WTERMSIG(status).
    * Otherwise, raise a ValueError.

    On Windows, return status shifted right by 8 bits.

    On Unix, if the process is being traced or if waitpid() was called with
    WUNTRACED option, the caller must first check if WIFSTOPPED(status) is
    true.  This function must not be called if WIFSTOPPED(status) is true.
    """
    number = _wait_status(status)
    if WIFEXITED(number):
        return WEXITSTATUS(number)
    if WIFSIGNALED(number):
        return -WTERMSIG(number)
    if WIFSTOPPED(number):
        raise ValueError("process stopped by delivery of signal " + str(WSTOPSIG(number)))
    raise ValueError("invalid wait status: " + str(number))


def _wait_process(pid, options, usage):
    status = stack_alloc(8)
    store_i64(status, 0, 0)
    found = _k.check(_k.system_call(61, pid, status, options, usage))
    return found, load_i32(status, 0)


def wait():
    """Wait for completion of a child process.

    Returns a tuple of information about the child process:
        (pid, status)
    """
    return _wait_process(-1, 0, 0)


def waitpid(pid, options, /):
    """Wait for completion of a given child process.

    Returns a tuple of information regarding the child process:
        (pid, status)

    The options argument is ignored on Windows.
    """
    return _wait_process(_k.int_argument(pid), _k.int_argument(options), 0)


def _wait_with_usage(pid, options):
    import resource

    usage = stack_alloc(144)
    offset = 0
    while offset < 144:
        store_i64(usage, offset, 0)
        offset += 8
    found, status = _wait_process(pid, options, usage)
    return found, status, resource._usage_result(usage)


def wait3(options):
    """Wait for completion of a child process.

    Returns a tuple of information about the child process:
      (pid, status, rusage)
    """
    return _wait_with_usage(-1, _k.int_argument(options))


def wait4(pid, options):
    """Wait for completion of a specific child process.

    Returns a tuple of information about the child process:
      (pid, status, rusage)
    """
    return _wait_with_usage(_k.int_argument(pid), _k.int_argument(options))


def waitid(idtype, id, options, /):
    """Returns the result of waiting for a process or processes.

      idtype
        Must be one of be P_PID, P_PGID or P_ALL.
      id
        The id to wait on.
      options
        Constructed from the ORing of one or more of WEXITED, WSTOPPED
        or WCONTINUED and additionally may be ORed with WNOHANG or WNOWAIT.

    Returns either waitid_result or None if WNOHANG is specified and there are
    no children in a waitable state.
    """
    record = stack_alloc(128)  # siginfo_t
    offset = 0
    while offset < 128:
        store_i64(record, offset, 0)
        offset += 8
    _k.check(_k.system_call(247, _k.int_argument(idtype), _k.int_argument(id), record,
                            _k.int_argument(options)))
    first = 12 if _k.DARWIN else 16
    pid = load_i32(record, first)
    if pid == 0:
        return None
    return waitid_result((pid, _k.identifier_value(load_i32(record, first + 4) & 0xFFFFFFFF),
                          load_i32(record, 0), load_i32(record, first + 8),
                          load_i32(record, 8)))


# --------------------------------------------------------------- new programs

def _argument_list(argv, function):
    """The bytes of an argument list; ``function`` names it in a message."""
    if not isinstance(argv, (tuple, list)):
        raise TypeError(function + ": argv must be a tuple or list")
    if not argv:
        raise ValueError(function + ": argv must not be empty")
    arguments = [_k.converted(argument) for argument in argv]
    if not arguments[0]:
        raise ValueError(function + ": argv first element cannot be empty")
    return arguments


def _environment_list(environment):
    """The "name=value" strings of a mapping, or of the process for None."""
    entries = []
    if environment is None:
        for name, value in _create_environ().items():
            entries.append(name + b"=" + value)
        return entries
    names = list(environment.keys())
    values = list(environment.values())
    for place in range(len(names)):
        name = _k.converted(names[place])
        value = _k.converted(values[place])
        if not name or b"=" in name[1:]:
            raise ValueError("illegal environment variable name")
        entries.append(name + b"=" + value)
    return entries


def _execute(name, arguments, environment):
    vector = _k.Strings(arguments)
    entries = _k.Strings(environment)
    result = _k.call(59, _k.bytes_address(name), vector.address, entries.address, 0, 0, 0)
    vector.release()
    entries.release()
    return result


def execv(path, argv, /):
    """Execute an executable path with arguments, replacing current process.

      path
        Path of executable file.
      argv
        Tuple or list of strings.
    """
    name = _k.encoded(path, "execv")
    if not isinstance(argv, (tuple, list)):
        raise TypeError("execv() arg 2 must be a tuple or list")
    if not argv:
        raise ValueError("execv() arg 2 must not be empty")
    arguments = [_k.converted(argument) for argument in argv]
    if not arguments[0]:
        raise ValueError("execv() arg 2 first element cannot be empty")
    _k.fail(_execute(name, arguments, _environment_list(None)))


def execve(path, argv, env):
    """Execute an executable path with arguments, replacing current process.

      path
        Path of executable file.
      argv
        Tuple or list of strings.
      env
        Dictionary of strings mapping to strings.
    """
    if not _k.DARWIN and _k.names_descriptor(path):
        name = b"/proc/self/fd/" + str(_k.path_descriptor(path)).encode()
    else:
        name = _k.encoded(path, "execve", "path",
                          "string, bytes or os.PathLike" if _k.DARWIN else _WITH_FD)
    if not isinstance(argv, (tuple, list)):
        raise TypeError("execve: argv must be a tuple or list")
    if not argv:
        raise ValueError("execve: argv must not be empty")
    if not hasattr(type(env), "__getitem__"):
        raise TypeError("execve: environment must be a mapping object")
    arguments = _argument_list(argv, "execve")
    result = _execute(name, arguments, _environment_list(env))
    _k.fail(result, _k.shown(path))


def _started_program(paths, arguments, environment, steps=()):
    """The id of a new process, for os.spawnv() and os.popen()."""
    return _k.check(_k.start_program(paths, arguments, environment, steps))


def _file_action(action):
    """The child's step of one posix_spawn file action."""
    if not isinstance(action, tuple) or not action:
        raise TypeError("Each file_actions element must be a non-empty tuple")
    kind = _k.int_argument(action[0])
    if kind == POSIX_SPAWN_OPEN:
        if len(action) != 5:
            raise TypeError("A open file_action tuple must have 5 elements")
        target = _k.int_argument(action[1])
        name = _k.converted(action[2])
        flags = _k.int_argument(action[3])
        mode = _k.index(action[4]) & 0xFFFFFFFF
        return (2000, name, flags, mode, target, 0, 0, _k.AT_FDCWD)
    if kind == POSIX_SPAWN_CLOSE:
        if len(action) != 2:
            raise TypeError("A close file_action tuple must have 2 elements")
        # The GNU C library ignores a descriptor that is not open.
        return (3, _k.int_argument(action[1]), 0, 0, 0, 0, 0 if _k.DARWIN else 1)
    if kind == POSIX_SPAWN_DUP2:
        if len(action) != 3:
            raise TypeError("A dup2 file_action tuple must have 3 elements")
        return (2001, _k.int_argument(action[1]), _k.int_argument(action[2]))
    if kind == 3 and not _k.DARWIN:  # POSIX_SPAWN_CLOSEFROM
        if len(action) != 2:
            raise TypeError("A closefrom file_action tuple must have 2 elements")
        return (1060, _k.int_argument(action[1]))
    raise TypeError("Unknown file_actions identifier")


def _scheduler_steps(scheduler):
    if scheduler is None:
        return []
    if not isinstance(scheduler, tuple) or len(scheduler) != 2:
        raise TypeError("scheduler must be a tuple")
    if _k.DARWIN:
        raise NotImplementedError("The scheduler option is not supported in this system.")
    policy, parameters = scheduler
    priority = _k.int_argument(parameters.sched_priority).to_bytes(4, "little", signed=True)
    if policy is None:
        return [(142, 0, priority)]
    return [(144, 0, _k.int_argument(policy), priority)]


_unchanged = object()


def _spawn(function, path, argv, env, file_actions, setpgroup, resetids, setsid, setsigmask,
           setsigdef, scheduler):
    name = _k.encoded(path, function)
    if not isinstance(argv, (tuple, list)):
        raise TypeError(function + ": argv must be a tuple or list")
    if not argv:
        raise ValueError(function + ": argv must not be empty")
    if env is not None and not hasattr(type(env), "__getitem__"):
        raise TypeError(function + ": environment must be a mapping object or None")
    arguments = _argument_list(argv, function)
    environment = _environment_list(env)
    actions = []
    if file_actions is not None:
        if not hasattr(type(file_actions), "__getitem__"):
            raise TypeError("file_actions must be a sequence or None")
        actions = [_file_action(action) for action in file_actions]
    # In the order in which the C libraries apply the attributes.
    steps = [] if setsigdef is None else [
        (1050, _k.signal_number(number)) for number in setsigdef]
    mask = None if setsigmask is None else _k.signal_mask(setsigmask)
    if setpgroup is not _unchanged:
        group = _k.int_argument(setpgroup)
    steps += _scheduler_steps(scheduler)
    if setsid:
        steps.append((112,))
    if setpgroup is not _unchanged:
        steps.append((109, 0, group))
    if resetids:
        steps.append((1005, getuid()))
        steps.append((1006, getgid()))
    steps += actions
    if mask is not None:
        steps.append((14, _k.SIG_SETMASK, mask.to_bytes(8, "little"), 0, 8))
    paths = [name]
    if function == "posix_spawnp" and b"/" not in name:
        search = _owned(_environ_snapshot()).get("PATH", "/usr/bin:/bin")
        paths = [(folder.encode("utf-8", "surrogateescape") or b".") + b"/" + name
                 for folder in search.split(":")]
    result = _started(paths, arguments, environment, steps)
    if result < 0:
        _k.fail(result, _k.shown(path))
    return result


def _started(paths, arguments, environment, steps):
    """start_program, with the errno of a step or of the exec as the result."""
    receiver, sender = pipe()
    try:
        # Above every descriptor that a step can name.
        lowest = 3
        for step in steps:
            if step[0] == 2000:
                lowest = max(lowest, step[4] + 1)
            elif step[0] == 2001:
                lowest = max(lowest, step[1] + 1, step[2] + 1)
            elif step[0] == 3:
                lowest = max(lowest, step[1] + 1)
        report = _k.check(_k.call(72, sender, 67 if _k.DARWIN else 1030, lowest, 0, 0, 0))
        # A step that closes the higher descriptors keeps the report.
        kept = report.to_bytes(8, "little")
        steps = [step + (kept, 1) if step[0] == 1060 else step for step in steps]
        try:
            pid = _k.start_program(paths, arguments, environment, steps, report)
        finally:
            close(report)
        close(sender)
        sender = -1
        if pid < 0:
            return pid
        message = b""
        while True:
            part = read(receiver, 256)
            if not part:
                break
            message += part
        if not message:
            return pid
        _k.system_call(61, pid)
        return -int(message.split(b":")[1], 16)
    finally:
        close(receiver)
        if sender >= 0:
            close(sender)


def posix_spawn(path, argv, env, /, *, file_actions=(), setpgroup=_unchanged, resetids=False,
                setsid=False, setsigmask=(), setsigdef=(), scheduler=None):
    """Execute the program specified by path in a new process.

    path
      Path of executable file.
    argv
      Tuple or list of strings.
    env
      Dictionary of strings mapping to strings.
    file_actions
      A sequence of file action tuples.
    setpgroup
      The pgroup to use with the POSIX_SPAWN_SETPGROUP flag.
    resetids
      If the value is `true` the POSIX_SPAWN_RESETIDS will be activated.
    setsid
      If the value is `true` the POSIX_SPAWN_SETSID or
      POSIX_SPAWN_SETSID_NP will be activated.
    setsigmask
      The sigmask to use with the POSIX_SPAWN_SETSIGMASK flag.
    setsigdef
      The sigmask to use with the POSIX_SPAWN_SETSIGDEF flag.
    scheduler
      A tuple with the scheduler policy (optional) and parameters.
    """
    return _spawn("posix_spawn", path, argv, env, file_actions, setpgroup, resetids, setsid,
                  setsigmask, setsigdef, scheduler)


def posix_spawnp(path, argv, env, /, *, file_actions=(), setpgroup=_unchanged, resetids=False,
                 setsid=False, setsigmask=(), setsigdef=(), scheduler=None):
    """Execute the program specified by path in a new process.

    path is searched in the folders of PATH; the parameters are those of
    posix_spawn().
    """
    return _spawn("posix_spawnp", path, argv, env, file_actions, setpgroup, resetids, setsid,
                  setsigmask, setsigdef, scheduler)


def system(command):
    """Execute the command in a subshell."""
    text = _k.converted(command)
    if _k.DARWIN:
        return _k.check(_k.call_blocking(1034, _k.bytes_address(text), 0, 0, 0, 0, 0))
    # This process ignores SIGINT and SIGQUIT while the shell runs, and the
    # shell gets their old actions. The kernel's struct sigaction has 32 bytes
    # and its signal sets 8.
    ignored = (1).to_bytes(8, "little") + bytes(24)
    interrupt = bytes(32)
    leave = bytes(32)
    _k.check(_k.call(13, 2, _k.bytes_address(ignored), _k.bytes_address(interrupt), 8, 0, 0))
    _k.check(_k.call(13, 3, _k.bytes_address(ignored), _k.bytes_address(leave), 8, 0, 0))
    try:
        pid = _k.check(_k.start_program(
            [b"/bin/sh"], [b"sh", b"-c", text], _environment_list(None),
            [(13, 2, interrupt, 0, 8), (13, 3, leave, 0, 8)]))
        return waitpid(pid, 0)[1]
    finally:
        _k.call(13, 2, _k.bytes_address(interrupt), 0, 8, 0, 0)
        _k.call(13, 3, _k.bytes_address(leave), 0, 8, 0, 0)


# ------------------------------------------------------- copies of a process

_before_fork = []
_after_fork_in_parent = []
_after_fork_in_child = []


def register_at_fork(*positional, before=_unchanged, after_in_child=_unchanged,
                     after_in_parent=_unchanged):
    """Register callables to be called when forking a new process.

      before
        A callable to be called in the parent before the fork() syscall.
      after_in_child
        A callable to be called in the child after fork().
      after_in_parent
        A callable to be called in the parent after fork().

    'before' callbacks are called in reverse order.
    'after_in_child' and 'after_in_parent' callbacks are called in order.
    """
    if positional:
        raise TypeError("register_at_fork() takes no positional arguments")
    if before is after_in_child is after_in_parent is _unchanged:
        raise TypeError("At least one argument is required.")
    for name, function in (("before", before), ("after_in_child", after_in_child),
                           ("after_in_parent", after_in_parent)):
        if function is not _unchanged and not callable(function):
            raise TypeError("'" + name + "' must be callable, not " + type(function).__name__)
    if before is not _unchanged:
        _before_fork.insert(0, before)
    if after_in_child is not _unchanged:
        _after_fork_in_child.append(after_in_child)
    if after_in_parent is not _unchanged:
        _after_fork_in_parent.append(after_in_parent)


def _run_fork_hooks(hooks):
    for hook in list(hooks):
        try:
            hook()
        except BaseException as error:
            _sys.stderr.write("Exception ignored in atfork callback " + repr(hook) + ":\n")
            _sys.excepthook(type(error), error, error.__traceback__)


def fork():
    """Fork a child process.

    Return 0 to child process and PID of child to parent process.

    The child has only the calling thread. The runtime refuses the call while
    other threads run, because a lock that one of them holds would stay locked
    in the child.
    """
    if _live_threads() > 1:
        raise RuntimeError("os.fork() is not supported while other threads run; "
                           "use subprocess or os.posix_spawn()")
    _run_fork_hooks(_before_fork)
    pid = _k.call(57, 0, 0, 0, 0, 0, 0)
    _run_fork_hooks(_after_fork_in_child if pid == 0 else _after_fork_in_parent)
    return _k.check(pid)


def forkpty():
    """Fork a new process with a new pseudo-terminal as controlling tty.

    Returns a tuple of (pid, master_fd).
    Like fork(), return pid of 0 to the child process,
    and pid of child to the parent process.
    To both, return fd of newly opened pseudo-terminal.
    """
    controller, terminal = openpty()
    try:
        pid = fork()
    except BaseException:
        close(controller)
        close(terminal)
        raise
    if pid == 0:
        close(controller)
        login_tty(terminal)
        return 0, -1
    close(terminal)
    return pid, controller


def abort():
    """Abort the interpreter immediately.

    This function 'dumps core' or otherwise fails in the hardest way possible
    on the hosting operating system.  This function never returns.
    """
    _k.call(1050, 6, 0, 0, 0, 0, 0)
    unblocked = (32).to_bytes(8, "little")
    _k.call(14, 2 if _k.DARWIN else 1, _k.bytes_address(unblocked), 0, 8, 0, 0)
    kill(getpid(), 6)
    _exit(127)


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


def geteuid():
    """Return the current process's effective user id."""
    return _k.identifier_value(_k.call(107, 0, 0, 0, 0, 0, 0))


def getgid():
    """Return the current process's group id."""
    return _k.identifier_value(_k.call(104, 0, 0, 0, 0, 0, 0))


def getegid():
    """Return the current process's effective group id."""
    return _k.identifier_value(_k.call(108, 0, 0, 0, 0, 0, 0))


def setuid(uid, /):
    """Set the current process's user id."""
    _k.check(_k.call(105, _k.identifier(uid, "uid"), 0, 0, 0, 0, 0))


def seteuid(euid, /):
    """Set the current process's effective user id."""
    _k.check(_k.call(1005, _k.identifier(euid, "uid"), 0, 0, 0, 0, 0))


def setgid(gid, /):
    """Set the current process's group id."""
    _k.check(_k.call(106, _k.identifier(gid, "gid"), 0, 0, 0, 0, 0))


def setegid(egid, /):
    """Set the current process's effective group id."""
    _k.check(_k.call(1006, _k.identifier(egid, "gid"), 0, 0, 0, 0, 0))


def setreuid(ruid, euid, /):
    """Set the current process's real and effective user ids."""
    _k.check(_k.call(113, _k.identifier(ruid, "uid"), _k.identifier(euid, "uid"), 0, 0, 0, 0))


def setregid(rgid, egid, /):
    """Set the current process's real and effective group ids."""
    _k.check(_k.call(114, _k.identifier(rgid, "gid"), _k.identifier(egid, "gid"), 0, 0, 0, 0))


def getgroups():
    """Return list of supplemental group IDs for the process."""
    count = _k.check(_k.call(115, 0, 0, 0, 0, 0, 0))
    groups = bytes(count * 4 + 4)
    address = _k.bytes_address(groups)
    count = _k.check(_k.call(115, count, address, 0, 0, 0, 0))
    return [_k.identifier_value(load_i32(address, item * 4) & 0xFFFFFFFF)
            for item in range(count)]


def setgroups(groups, /):
    """Set the groups of the current process to list."""
    if not hasattr(groups, "__getitem__") or not hasattr(groups, "__len__"):
        raise TypeError("setgroups argument must be a sequence")
    if len(groups) > NGROUPS_MAX:
        raise ValueError("too many groups")
    values = b""
    for group in groups:
        if not isinstance(group, int):
            raise TypeError("groups must be integers")
        values += (_k.identifier(group, "gid") & 0xFFFFFFFF).to_bytes(4, "little")
    _k.check(_k.call(116, len(groups), _k.bytes_address(values), 0, 0, 0, 0))


def _user_name(value):
    if not isinstance(value, (str, bytes)):
        result = _k.fspath_result(value)
        if result is None:
            raise TypeError("expected str, bytes or os.PathLike object, not "
                            + type(value).__name__)
        value = result
    if isinstance(value, str):
        value = value.encode("utf-8", "surrogateescape")
    if 0 in value:
        raise ValueError("embedded null byte")
    return value


def getgrouplist(user, group, /):
    """Returns a list of groups to which a user belongs."""
    if not isinstance(user, str):
        raise TypeError("getgrouplist() argument 1 must be str, not " + type(user).__name__)
    number = _k.int_argument(group) if _k.DARWIN else _k.identifier(group, "gid")
    return [_k.identifier_value(item) for item in _group_list(_user_name(user), number)]


def initgroups(username, gid, /):
    """Initialize the group access list."""
    name = _user_name(username)
    _initialize_groups(name, _k.int_argument(gid) if _k.DARWIN else _k.identifier(gid, "gid"))


def getlogin():
    """Return the actual login name."""
    return _login_name()


def getpgid(pid):
    """Call the system call getpgid(), and return the result."""
    return _k.check(_k.call(121, _k.int_argument(pid), 0, 0, 0, 0, 0))


def getpgrp():
    """Return the current process group id."""
    return _k.call(111, 0, 0, 0, 0, 0, 0)


def setpgid(pid, pgrp, /):
    """Call the system call setpgid(pid, pgrp)."""
    _k.check(_k.call(109, _k.int_argument(pid), _k.int_argument(pgrp), 0, 0, 0, 0))


def setpgrp():
    """Make the current process the leader of its process group."""
    _k.check(_k.call(109, 0, 0, 0, 0, 0, 0))


def getsid(pid, /):
    """Call the system call getsid(pid) and return the result."""
    return _k.check(_k.call(124, _k.int_argument(pid), 0, 0, 0, 0, 0))


def setsid():
    """Call the system call setsid()."""
    _k.check(_k.call(112, 0, 0, 0, 0, 0, 0))


def umask(mask, /):
    """Set the current numeric umask and return the previous umask."""
    return _k.check(_k.call(95, _k.int_argument(mask) & 0xFFFF, 0, 0, 0, 0, 0))


def nice(increment, /):
    """Add increment to the priority of process and return the new priority."""
    return _add_nice(_k.int_argument(increment))


def getpriority(which, who):
    """Return program scheduling priority."""
    value = stack_alloc(8)
    _k.check(_k.call(140, _k.int_argument(which), _k.int_argument(who), value, 0, 0, 0))
    return load_i64(value, 0)


def setpriority(which, who, priority):
    """Set program scheduling priority."""
    _k.check(_k.call(141, _k.int_argument(which), _k.int_argument(who),
                     _k.int_argument(priority), 0, 0, 0))


def sched_yield():
    """Voluntarily relinquish the CPU."""
    _k.check(_k.system_call(24))


def sched_get_priority_max(policy):
    """Get the maximum scheduling priority for policy."""
    return _k.check(_k.call(146, _k.int_argument(policy), 0, 0, 0, 0, 0))


def sched_get_priority_min(policy):
    """Get the minimum scheduling priority for policy."""
    return _k.check(_k.call(147, _k.int_argument(policy), 0, 0, 0, 0, 0))


def getloadavg():
    """Return average recent system load information."""
    result = _load_averages()
    if result is None:
        raise OSError("Load averages are unobtainable")
    return result


def cpu_count():
    """Return the number of logical CPUs in the system."""
    result = _owned(_cpu_count())
    return result if result > 0 else None


def sync():
    """Force write of everything to disk."""
    _k.system_call(162)


def urandom(size, /):
    """Return a bytes object containing random bytes suitable for cryptographic use."""
    count = _k.size_integer(size)
    if count < 0:
        raise ValueError("negative argument not allowed")
    return _owned(_urandom(count))


def strerror(code, /):
    """Translate an error code to a message string."""
    return _k.message(_k.int_argument(code))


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


# ---------------------------------------------------- limits and other values

def _configuration_name(name, table):
    if isinstance(name, str):
        if name not in table:
            raise ValueError("unrecognized configuration name")
        return table[name]
    if not hasattr(type(name), "__index__"):
        raise TypeError("configuration names must be strings or integers")
    return _k.int_argument(name)


def sysconf(name, /):
    """Return an integer-valued system configuration variable."""
    return _sysconf_value(_configuration_name(name, sysconf_names))


def confstr(name, /):
    """Return a string-valued system configuration variable."""
    return _confstr_value(_configuration_name(name, confstr_names))


def pathconf(path, name):
    """Return the configuration limit name for the file or directory path."""
    if _k.names_descriptor(path):
        operand = _k.path_descriptor(path)
    else:
        operand = _k.encoded(path, "pathconf", "path", _WITH_FD)
    value, result = _pathconf_value(operand, _configuration_name(name, pathconf_names))
    if result == -22:
        _k.fail(result)
    if result < 0:
        _k.fail(result, _k.shown(path))
    return value


def fpathconf(fd, name, /):
    """Return the configuration limit name for the file descriptor fd."""
    descriptor = _k.fileno(fd)
    value, result = _pathconf_value(descriptor, _configuration_name(name, pathconf_names))
    _k.check(result)
    return value


# ------------------------------------------------------------------- signals

def kill(pid, signal, /):
    """Kill a process with a signal."""
    process = _k.int_argument(pid)
    _k.check(_k.call(62, process, _k.int_argument(signal), 0, 0, 0, 0))
    _k.check_signals()


def killpg(pgid, signal, /):
    """Kill a process group with a signal."""
    group = _k.int_argument(pgid)
    number = _k.int_argument(signal)
    if group < 0:
        _k.fail(-22)
    _k.check(_k.call(62, -group, number, 0, 0, 0, 0))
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
