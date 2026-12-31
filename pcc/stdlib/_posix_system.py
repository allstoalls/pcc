"""The rest of ``posix``: users, sessions, priorities, limits, terminals and
vectored input and output.

A program links this module when it may name one of its functions
(pcc.frontends.python.pipeline_os_links). ``posix`` then takes all of its
names, and without it nothing can tell that they are missing.
"""
import sys as _sys

from pcc.extern import c_obj, extern
from pcc.unsafe import load_i32, load_i64, stack_alloc, store_i64

import _posixcall as _k
from pcc.stdlib import _structseq
from posix import _WITH_FD, _hidden, _owned, isatty

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _posix_system_darwin import *
    from _posix_system_darwin import (
        _add_nice, _confstr_value, _group_list, _initialize_groups, _load_averages, _lock_range,
        _login_name, _pathconf_value, _statvfs_values, _sysconf_value, _terminal_name,
    )
else:
    from _posix_system_linux import *
    from _posix_system_linux import (
        _add_nice, _confstr_value, _group_list, _initialize_groups, _load_averages, _lock_range,
        _login_name, _pathconf_value, _statvfs_values, _sysconf_value, _terminal_name,
    )

_uname = extern("py_os_uname", (), c_obj)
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


_UNAME_FIELDS = ("sysname", "nodename", "release", "version", "machine")


class uname_result(tuple):
    """uname_result: Result from os.uname().

    This object may be accessed either as a tuple of
      (sysname, nodename, release, version, machine),
    or via the attributes sysname, nodename, release, version, and machine.

    See os.uname for more information.
    """
    __module__ = "posix"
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
    __module__ = "posix"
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


def geteuid():
    """Return the current process's effective user id."""
    return _k.identifier_value(_k.call(107, 0, 0, 0, 0, 0, 0))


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


def sync():
    """Force write of everything to disk."""
    _k.system_call(162)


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


def killpg(pgid, signal, /):
    """Kill a process group with a signal."""
    group = _k.int_argument(pgid)
    number = _k.int_argument(signal)
    if group < 0:
        _k.fail(-22)
    _k.check(_k.call(62, -group, number, 0, 0, 0, 0))
    _k.check_signals()
