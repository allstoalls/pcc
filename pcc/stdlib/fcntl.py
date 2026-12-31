"""This module performs file control and I/O control on file
descriptors.  It is an interface to the fcntl() and ioctl() Unix
routines.  File descriptors can be obtained with the fileno() method of
a file or socket object."""
import sys as _sys

import _posixcall as _k

# CPython has these functions in C.
__pcc_builtin_functions__ = True

F_DUPFD = 0
F_GETFD = 1
F_SETFD = 2
F_GETFL = 3
F_SETFL = 4
FD_CLOEXEC = 1
LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8
if _sys.platform in ("darwin", "ios"):
    FASYNC = 64
    F_DUPFD_CLOEXEC = 67
    F_FULLFSYNC = 51
    F_GETLEASE = 107
    F_GETLK = 7
    F_GETNOSIGPIPE = 74
    F_GETOWN = 5
    F_GETPATH = 50
    F_NOCACHE = 48
    F_OFD_GETLK = 92
    F_OFD_SETLK = 90
    F_OFD_SETLKW = 91
    F_RDAHEAD = 45
    F_RDLCK = 1
    F_SETLEASE = 106
    F_SETLK = 8
    F_SETLKW = 9
    F_SETNOSIGPIPE = 73
    F_SETOWN = 6
    F_UNLCK = 2
    F_WRLCK = 3
else:
    DN_ACCESS = 1
    DN_ATTRIB = 32
    DN_CREATE = 4
    DN_DELETE = 8
    DN_MODIFY = 2
    DN_MULTISHOT = 2147483648
    DN_RENAME = 16
    FASYNC = 8192
    FICLONE = 1074041865
    FICLONERANGE = 1075876877
    F_ADD_SEALS = 1033
    F_DUPFD_CLOEXEC = 1030
    F_EXLCK = 4
    F_GETLEASE = 1025
    F_GETLK = 5
    F_GETLK64 = 5
    F_GETOWN = 9
    F_GETOWN_EX = 16
    F_GETPIPE_SZ = 1032
    F_GETSIG = 11
    F_GET_FILE_RW_HINT = 1037
    F_GET_RW_HINT = 1035
    F_GET_SEALS = 1034
    F_NOTIFY = 1026
    F_OFD_GETLK = 36
    F_OFD_SETLK = 37
    F_OFD_SETLKW = 38
    F_OWNER_PGRP = 2
    F_OWNER_PID = 1
    F_OWNER_TID = 0
    F_RDLCK = 0
    F_SEAL_FUTURE_WRITE = 16
    F_SEAL_GROW = 4
    F_SEAL_SEAL = 1
    F_SEAL_SHRINK = 2
    F_SEAL_WRITE = 8
    F_SETLEASE = 1024
    F_SETLK = 6
    F_SETLK64 = 6
    F_SETLKW = 7
    F_SETLKW64 = 7
    F_SETOWN = 8
    F_SETOWN_EX = 15
    F_SETPIPE_SZ = 1031
    F_SETSIG = 10
    F_SET_FILE_RW_HINT = 1038
    F_SET_RW_HINT = 1036
    F_SHLCK = 8
    F_UNLCK = 2
    F_WRLCK = 1
    LOCK_MAND = 32
    LOCK_READ = 64
    LOCK_RW = 192
    LOCK_WRITE = 128
    RWH_WRITE_LIFE_EXTREME = 5
    RWH_WRITE_LIFE_LONG = 4
    RWH_WRITE_LIFE_MEDIUM = 3
    RWH_WRITE_LIFE_NONE = 1
    RWH_WRITE_LIFE_NOT_SET = 0
    RWH_WRITE_LIFE_SHORT = 2


def _native_word(value, low, high):
    """An integer as the C conversion takes it: modulo 2**64, with a warning
    when the type of the argument cannot hold it."""
    if value < low or value > high:
        _k.warn(DeprecationWarning, "integer value out of range")
    value &= 0xFFFFFFFFFFFFFFFF
    return value - 0x10000000000000000 if value > 0x7FFFFFFFFFFFFFFF else value


def _is_integer(value):
    return getattr(type(value), "__index__", None) is not None


def _buffer_argument(value, function):
    """The memory of a string or a bytes-like argument."""
    if isinstance(value, str):
        return value.encode("utf-8")
    try:
        return memoryview(value)
    except TypeError:
        raise TypeError(function + "() argument 3 must be an integer, a bytes-like object, "
                        "or a string, not " + type(value).__name__) from None


def _on_copy(number, descriptor, code, content):
    """Give the kernel a copy of the memory and return it as bytes."""
    copy = bytearray(content)
    # The kernel may write more than a short argument has room for.
    size = len(copy)
    copy.extend(bytes(1024))
    views = _k.Buffers([copy], True)
    try:
        if number == 16:
            _k.check(_k.call_blocking(number, descriptor, code, views.data(), 0, 0, 0))
        else:
            _k.check(_k.system_call(number, descriptor, code, views.data()))
    finally:
        views.release()
    return bytes(copy[:size])


def fcntl(fd, cmd, arg=0, /):
    """Perform the operation cmd on file descriptor fd.

    The values used for cmd are operating system dependent, and are
    available as constants in the fcntl module, using the same names as used
    in the relevant C header files.  The argument arg is optional, and
    defaults to 0; it may be an integer, a bytes-like object or a string.
    If arg is given as a string, it will be encoded to binary using the
    UTF-8 encoding.

    If the arg given is an integer or if none is specified, the result value
    is an integer corresponding to the return value of the fcntl() call in
    the C code.

    If arg is given as a bytes-like object, the return value of fcntl() is a
    bytes object of that length, containing the resulting value put in the
    arg buffer by the operating system."""
    descriptor = _k.fileno(fd)
    command = _k.int_argument(cmd)
    if not _is_integer(arg):
        return _on_copy(72, descriptor, command, _buffer_argument(arg, "fcntl"))
    word = _native_word(_k.index(arg), -0x80000000, 0xFFFFFFFF) & 0xFFFFFFFF
    return _k.check(_k.system_call(72, descriptor, command, word))


def ioctl(fd, request, arg=0, mutate_flag=True, /):
    """Perform the operation request on file descriptor fd.

    The values used for request are operating system dependent, and are
    available as constants in the fcntl or termios library modules, using
    the same names as used in the relevant C header files.

    The argument arg is optional, and defaults to 0; it may be an integer, a
    bytes-like object or a string.  If arg is given as a string, it will be
    encoded to binary using the UTF-8 encoding.

    If the arg given is an integer or if none is specified, the result value
    is an integer corresponding to the return value of the ioctl() call in
    the C code.

    If the argument is a mutable buffer (such as a bytearray) and the
    mutate_flag argument is true (default) then the buffer is (in effect)
    passed to the operating system and changes made by the OS will be
    reflected in the contents of the buffer after the call has returned.
    The return value is the integer returned by the ioctl() system call.

    If the argument is a mutable buffer and the mutable_flag argument is
    false, the behavior is as if an immutable buffer had been passed.

    If the argument is an immutable buffer then a copy of the buffer is
    passed to the operating system and the return value is a bytes object of
    the same length containing whatever the operating system put in the
    buffer."""
    descriptor = _k.fileno(fd)
    if not _is_integer(request):
        raise TypeError("ioctl() argument 2 must be int, not " + type(request).__name__)
    code = _native_word(_k.index(request), -0x8000000000000000, 0xFFFFFFFFFFFFFFFF)
    if _is_integer(arg):
        word = _k.index(arg)
        if word > 0x7FFFFFFF:
            raise OverflowError("signed integer is greater than maximum")
        if word < -0x80000000:
            raise OverflowError("signed integer is less than minimum")
        return _k.check(_k.call_blocking(16, descriptor, code, word, 0, 0, 0))
    content = _buffer_argument(arg, "ioctl")
    if not mutate_flag or isinstance(content, bytes) or content.readonly:
        return _on_copy(16, descriptor, code, content)
    copy = bytearray(content)
    size = len(copy)
    copy.extend(bytes(1024))
    views = _k.Buffers([copy], True)
    try:
        result = _k.check(_k.call_blocking(16, descriptor, code, views.data(), 0, 0, 0))
    finally:
        views.release()
    memoryview(arg).cast("B")[:] = copy[:size]
    return result


def flock(fd, operation, /):
    """Perform the lock operation on file descriptor fd.

    See the Unix manual page for flock(2) for details (On some systems, this
    function is emulated using fcntl())."""
    _k.check(_k.system_call(73, _k.fileno(fd), _k.int_argument(operation)))


def lockf(fd, cmd, len=0, start=0, whence=0, /):
    """A wrapper around the fcntl() locking calls.

    fd is the file descriptor of the file to lock or unlock, and operation
    is one of the following values:

        LOCK_UN - unlock
        LOCK_SH - acquire a shared lock
        LOCK_EX - acquire an exclusive lock

    When operation is LOCK_SH or LOCK_EX, it can also be bitwise ORed with
    LOCK_NB to avoid blocking on lock acquisition.  If LOCK_NB is used and
    the lock cannot be acquired, an OSError will be raised and the exception
    will have an errno attribute set to EACCES or EAGAIN (depending on the
    operating system -- for portability, check for either value).

    len is the number of bytes to lock, with the default meaning to lock to
    EOF.  start is the byte offset, relative to whence, to that the lock
    starts.  whence is as with fileobj.seek(), specifically:

        0 - relative to the start of the file (SEEK_SET)
        1 - relative to the current buffer position (SEEK_CUR)
        2 - relative to the end of the file (SEEK_END)"""
    descriptor = _k.fileno(fd)
    operation = _k.int_argument(cmd)
    origin = _k.int_argument(whence)
    if operation == LOCK_UN:
        kind = F_UNLCK
    elif operation & LOCK_SH:
        kind = F_RDLCK
    elif operation & LOCK_EX:
        kind = F_WRLCK
    else:
        raise ValueError("unrecognized lockf argument")
    first = _k.integer(start).to_bytes(8, "little", signed=True)
    count = _k.integer(len).to_bytes(8, "little", signed=True)
    kinds = kind.to_bytes(2, "little") + (origin & 0xFFFF).to_bytes(2, "little")
    # struct flock: macOS has the range and the process id first, Linux last.
    if _k.DARWIN:
        record = first + count + bytes(4) + kinds
    else:
        record = kinds + bytes(4) + first + count + bytes(8)
    _k.check(_k.system_call(72, descriptor, F_SETLK if operation & LOCK_NB else F_SETLKW,
                            _k.bytes_address(record)))
