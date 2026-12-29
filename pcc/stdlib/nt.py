"""CPython's ``nt`` module over the runtime's owned Windows helpers.

``os`` takes its names from here on Windows. The functions that CPython has
there and that this module lacks are absent from ``os`` too; the ones that
raise NotImplementedError have no provider in the runtime yet.
"""
from pcc.unsafe import (
    change_directory, fd_control, free, fstat_fields, load_i32, load_i64, malloc, open_pipe, ptr_is_null,
    load_ptr, null, ptr_diff, seek_file, stack_alloc, store_i8, store_i32, store_ptr,
    strlen, sync_file, terminal_window_size,
)
from pcc.stdlib import _structseq
from _pcc_warn import warn as _warn

from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# c_obj results transfer an independent owner (or the immortal None). Keep
# each result in an ordinary local until the pending exception is checked.
_getpid = extern("pcc_platform_getpid", (), c_int64)
_process_exit = extern("pcc_platform_exit", (c_int64,), c_void)
_process_abort = extern("pcc_platform_abort", (), c_void)
_isatty = extern("isatty", (c_int,), c_int)
_fd_integer = extern("py_int_to_i64", (c_obj, c_rawptr), c_int64)
_errno_message = extern("pcc_errno_message_into", (c_int, c_rawptr, c_int64), c_int)
_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
_take_system_code = extern("pcc_errno_take_system", (c_int64,), c_int64)
_system_text = extern("pcc_errno_system_text", (c_int64, c_rawptr, c_int64), c_int64)
_new_text = extern("py_str_new", (c_rawptr, c_int64), c_obj)
_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
_error_pending = extern("py_err_occurred", (), c_int64)
_environ_snapshot = extern("py_os_environ_snapshot", (), c_obj)
_environ_unset = extern("py_os_unsetenv", (c_obj,), c_obj)
_os_getcwd = extern("py_os_getcwd_str", (), c_obj)
_os_cpu_count = extern("py_os_cpu_count", (), c_obj)
_os_listdir = extern("py_os_listdir", (c_obj,), c_obj)
_os_kill = extern("py_os_kill", (c_obj, c_obj), c_obj)
_os_access = extern("py_os_access", (c_obj, c_int), c_int)
_os_chmod = extern("py_os_chmod", (c_obj, c_int64), c_obj)
_os_readlink = extern("py_os_readlink", (c_obj,), c_obj)
_os_symlink = extern("py_os_symlink", (c_obj, c_obj, c_int64), c_obj)
_os_utime_ns = extern("py_os_utime_ns", (c_obj, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_obj)
_os_read = extern("pcc_platform_read", (c_int64, c_rawptr, c_int64), c_int64)
_read_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_os_write = extern("py_os_write", (c_int, c_obj), c_int)
_os_unlink = extern("py_os_unlink", (c_obj,), c_obj)
_os_rmdir = extern("py_os_rmdir", (c_obj,), c_obj)
_os_rename = extern("py_os_rename", (c_obj, c_obj), c_obj)
_os_replace = extern("py_os_replace", (c_obj, c_obj), c_obj)
_os_urandom = extern("py_os_urandom", (c_obj,), c_obj)
_os_putenv = extern("py_os_putenv", (c_obj, c_obj), c_obj)
_path_stat_fields = extern("py_os_path_stat_fields", (c_obj, c_rawptr, c_int64), c_int64)
_stat_unsigned64_object = extern("PyLong_FromUInt64", (c_int64,), c_obj)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_settle_executable = extern("py_sys_executable_resolve", (), c_rawptr)
_bytes_data = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
_resolved_path = extern("pcc_win_resolved_path", (c_rawptr, c_rawptr, c_int64), c_int64)
_directory_entry_name = extern("pcc_win_directory_entry_name", (c_rawptr, c_rawptr, c_int64), c_int64)
_path_skip_root = extern("PathCchSkipRoot", (c_rawptr, c_rawptr), c_int)
_open_function = extern("py_os_open_function", (), c_obj)
_close_function = extern("py_os_close_function", (), c_obj)
_mkdir_function = extern("py_os_mkdir_function", (), c_obj)
_ftruncate_function = extern("py_os_ftruncate_function", (), c_obj)

# The function objects that direct calls of these names also reach.
open = _open_function()
close = _close_function()
mkdir = _mkdir_function()
ftruncate = _ftruncate_function()

O_RDONLY = 0
O_WRONLY = 1
O_RDWR = 2
O_APPEND = 8
O_RANDOM = 16
O_SEQUENTIAL = 32
O_TEMPORARY = 64
O_NOINHERIT = 128
O_CREAT = 256
O_TRUNC = 512
O_EXCL = 1024
O_SHORT_LIVED = 4096
O_TEXT = 16384
O_BINARY = 32768
TMP_MAX = 2147483647

F_OK = 0
R_OK = 4
W_OK = 2
X_OK = 1
error = OSError
_UTIME_NS = 1000000000

# The fstat_fields record: one signed i64 slot per field (byte offset / 8).
_STAT_MODE = 0
_STAT_INO = 1
_STAT_DEV = 2
_STAT_NLINK = 3
_STAT_UID = 4
_STAT_GID = 5
_STAT_SIZE = 6
_STAT_ATIME = 7
_STAT_CTIME_NS = 12
# Windows fields, in the slots of fields that it does not have.
_STAT_INO_HIGH = 13
_STAT_FILE_ATTRIBUTES = 16
_STAT_REPARSE_TAG = 17
_STAT_BIRTHTIME = 18
_STAT_BIRTHTIME_NS = 19

_STAT_SEQUENCE_NAMES = ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid",
                        "st_gid", "st_size", "unnamed field", "unnamed field",
                        "unnamed field")
_STAT_PLATFORM_NAMES = ("st_birthtime", "st_birthtime_ns", "st_file_attributes",
                        "st_reparse_tag")
_STAT_HIDDEN_NAMES = ("st_atime", "st_mtime", "st_ctime", "st_atime_ns",
                      "st_mtime_ns", "st_ctime_ns") + _STAT_PLATFORM_NAMES
_STAT_NAMES = _STAT_SEQUENCE_NAMES + _STAT_HIDDEN_NAMES


def getpid() -> int:
    # The portable owned platform ABI selects the target process primitive.
    # Keep this live on every call, including after a fork.
    return _getpid()


def fsync(fd):
    """Force write of fd to disk."""
    if isinstance(fd, bool):
        _warn(RuntimeWarning, "bool is used as a file descriptor")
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
        _os_error(-status)


def dup(fd, /):
    """Return a duplicate of a file descriptor."""
    result = fd_control(_native_c_int(fd), 1030, 0)  # F_DUPFD_CLOEXEC
    if result < 0:
        _os_error(-result)
    return result


def closerange(fd_low, fd_high, /):
    """Closes all file descriptors in [fd_low, fd_high), ignoring errors."""
    for number in range(max(_native_c_int(fd_low), 0), _native_c_int(fd_high)):
        try:
            close(number)
        except OSError:
            pass


# The runtime's fcntl for Windows takes Linux's commands and flags. For a pipe
# O_NONBLOCK is its PIPE_NOWAIT state, the only descriptor with such a state.
_F_GETFL = 3
_F_SETFL = 4
_O_NONBLOCK = 2048


def _status_flags(number):
    flags = fd_control(number, _F_GETFL, 0)
    if flags < 0:
        _os_error(-flags)
    return flags


def get_blocking(fd, /):
    """Get the blocking mode of the file descriptor."""
    return _status_flags(_native_c_int(fd)) & _O_NONBLOCK == 0


def set_blocking(fd, blocking, /):
    """Set the blocking mode of the specified file descriptor."""
    number = _native_c_int(fd)
    flags = _status_flags(number)
    wanted = flags & ~_O_NONBLOCK if blocking else flags | _O_NONBLOCK
    if wanted != flags:
        result = fd_control(number, _F_SETFL, wanted)
        if result < 0:
            _os_error(-result)


def lseek(fd, position, whence, /):
    """Set the position of a file descriptor and return the new position."""
    number = _native_c_int(fd)
    offset = _native_integer(position)
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    distance = _fd_integer(offset, overflow)
    if load_i32(overflow, 0):
        raise OverflowError("Python int too large to convert to C long")
    result = seek_file(number, distance, _native_c_int(whence))
    if result < 0:
        _os_error(-result)
    return result


def pipe():
    """Create a pipe."""
    pair = stack_alloc(8)
    status = open_pipe(pair)
    if status < 0:
        _os_error(-status)
    return load_i32(pair, 0), load_i32(pair, 4)


def isatty(fd, /):
    """Return True if the fd is connected to a terminal."""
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
    number = _native_c_int(fd)
    window = stack_alloc(8)  # struct winsize: rows, columns, two pixel sizes
    status = terminal_window_size(number, window)
    if status < 0:
        _os_error(-status)
    size = load_i32(window, 0)
    return terminal_size(((size >> 16) & 0xFFFF, size & 0xFFFF))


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
    seconds = _stat_slot(record, _STAT_BIRTHTIME)
    nanoseconds = _stat_slot(record, _STAT_BIRTHTIME_NS)
    values.append(seconds + nanoseconds * 1e-9)
    values.append(seconds * 1000000000 + nanoseconds)
    values.append(_stat_slot(record, _STAT_FILE_ATTRIBUTES))
    values.append(_stat_slot(record, _STAT_REPARSE_TAG))
    return stat_result(values)


def fstat(fd):
    """Perform a stat system call on the given file descriptor."""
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


def _path_splitroot(path, /):
    """Remove everything after the Windows root, as importlib needs."""
    # The private CPython API uses PathCchSkipRoot, not ntpath.splitroot's
    # three-field lexical grammar. Importlib calls this while os is starting.
    value = fspath(path)
    if isinstance(value, bytes):
        text = value.decode("utf-8", "surrogatepass")
    else:
        text = value
    if "\0" in text:
        raise ValueError("embedded null byte")
    wide = text.encode("utf-16-le", "surrogatepass")
    if len(wide) > 65534:
        raise ValueError("path too long for Windows")
    normalized = (text.replace("/", "\\").encode("utf-16-le", "surrogatepass")
                  if "/" in text else wide)
    terminated = normalized + b"\0\0"
    buffer = malloc(len(terminated))
    if ptr_is_null(buffer):
        raise MemoryError("Windows root path buffer")
    try:
        # Like the other owned Windows providers, give the native API an
        # independent raw allocation, never an interior GC-managed address.
        for offset in range(len(terminated)):
            store_i8(buffer, offset, terminated[offset])
        end_slot = stack_alloc(8)
        store_ptr(end_slot, 0, null())
        status = _path_skip_root(buffer, end_slot)
        if status < 0:
            return "", value
        end = load_ptr(end_slot, 0)
        if ptr_is_null(end):
            raise RuntimeError("PathCchSkipRoot returned no root position")
        size = ptr_diff(end, buffer)
        if size < 0 or size > len(wide) or size % 2:
            raise RuntimeError("PathCchSkipRoot returned an invalid root position")
        if size == 0:
            return value, ""
        # Both slices use the original wide spelling, not the normalized
        # temporary. UTF-16 offsets preserve supplementary characters.
        return (wide[:size].decode("utf-16-le", "surrogatepass"),
                wide[size:].decode("utf-16-le", "surrogatepass"))
    finally:
        free(buffer)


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
    """Raise the error ``number`` of the runtime with Windows' own code."""
    code = _take_system_code(number)
    if code != 0:
        _windows_error(code, filename)
    number = _errno_public(number)
    message = strerror(number)
    if filename is not None:
        raise OSError(number, message, filename)
    raise OSError(number, message)


def _windows_error(code, filename=None):
    buffer = stack_alloc(1024)
    _system_text(code, buffer, 1024)
    message = _new_text(buffer, strlen(buffer))
    if _error_pending():
        raise
    # OSError takes its errno from the code.
    raise OSError(0, message, filename, code, None)


def getcwd():
    result = _os_getcwd()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise RuntimeError("owned os.getcwd helper returned NULL without an exception")
    return result


def chdir(path):
    """Change the current working directory to the specified path."""
    if isinstance(path, int):
        raise TypeError("chdir: path should be string, bytes or os.PathLike, not int")
    encoded = _native_file_path(path).encode("utf-8", "surrogateescape")
    # sys.executable is resolved against the directory the program started in.
    _settle_executable()
    # The local keeps the bytes, and their final NUL, alive during the call.
    status = change_directory(_bytes_data(encoded))
    if status < 0:
        _os_error(-status, path)


def cpu_count():
    result = _os_cpu_count()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError('owned os.cpu_count result allocation failed')
    return result if result > 0 else None


def listdir(path="."):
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


def kill(pid, signal, /):
    # The owned helper implements __index__, C-width checking and the
    # ProcessLookupError/PermissionError distinctions for both live operands.
    result = _os_kill(pid, signal)
    if _error_pending():
        raise
    return result


def strerror(code, /):
    """The system's message for error number ``code``."""
    number = _native_c_int(code)
    buffer = stack_alloc(256)
    if _errno_message(number, buffer, 256) < 0:
        raise ValueError("strerror() argument out of range")
    message = _new_text(buffer, strlen(buffer))
    if _error_pending():
        raise
    return message


def abort():
    """End the process at once as a failure, without any cleanup."""
    _process_abort()


def _exit(status, /):
    """End the process at once with ``status``. No cleanup handler runs and
    no buffer is flushed."""
    _process_exit(_native_c_int(status))


def access(path, mode, *, dir_fd=None, effective_ids=False, follow_symlinks=True):
    if dir_fd is not None or effective_ids or not follow_symlinks:
        raise NotImplementedError("owned os.access only supports the default path lookup")
    value = _native_file_path(path)
    permission = _native_c_int(mode)
    result = _os_access(value, permission)
    if _error_pending():
        raise
    return result != 0


def chmod(path, mode, *, dir_fd=None, follow_symlinks=True):
    if dir_fd is not None or not follow_symlinks or isinstance(path, int):
        raise NotImplementedError("owned os.chmod only supports the default path lookup")
    value = _native_file_path(path)
    permission = _native_c_int(mode)
    result = _os_chmod(value, permission)
    if _error_pending():
        raise
    return result


def readlink(path, *, dir_fd=None):
    if dir_fd is not None:
        raise NotImplementedError("owned os.readlink dir_fd is not implemented")
    path = fspath(path)
    narrow = isinstance(path, bytes)
    result = _os_readlink(_native_file_path(path.decode("utf-8", "surrogatepass") if narrow else path))
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise RuntimeError('owned os.readlink helper returned NULL without an exception')
    return result.encode("utf-8", "surrogatepass") if narrow else result


def _path_answer(path, resolve):
    """What the system has for a path: with ``resolve`` the path of the file
    without links, else the name of the file in its directory."""
    path = fspath(path)
    narrow = isinstance(path, bytes)
    encoded = path if narrow else _native_file_path(path).encode("utf-8", "surrogatepass")
    if b"\0" in encoded:
        raise ValueError("embedded null byte")
    # A path has at most 32767 UTF-16 units, of at most three bytes each.
    buffer = malloc(98304)
    if ptr_is_null(buffer):
        raise MemoryError
    try:
        if resolve:
            status = _resolved_path(_bytes_data(encoded), buffer, 98304)
        else:
            status = _directory_entry_name(_bytes_data(encoded), buffer, 98304)
        if status < 0:
            _os_error(-status, path)
        answer = _read_bytes(buffer, strlen(buffer))
        if _error_pending():
            raise
    finally:
        free(buffer)
    return answer if narrow else answer.decode("utf-8", "surrogatepass")


def _getfinalpathname(path, /):
    """A helper function for samepath on windows."""
    return _path_answer(path, True)


def _findfirstfile(path, /):
    """A function to get the real file name without accessing the file in Windows."""
    return _path_answer(path, False)


def symlink(src, dst, target_is_directory=False, *, dir_fd=None):
    if dir_fd is not None:
        raise NotImplementedError("owned os.symlink dir_fd is not implemented")
    _os_symlink(_native_file_path(src), _native_file_path(dst), 1 if target_is_directory else 0)
    if _error_pending():
        raise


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


def read(fd, length, /):
    """Return at most length bytes from one descriptor read, including short reads."""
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
            number = -size
            if number != 4:
                _os_error(number)
            _thread_safepoint()
            if _error_pending():
                raise
    finally:
        free(buffer)


def write(fd, data, /):
    descriptor = _native_c_int(fd)
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("a bytes-like object is required")
    result = _os_write(descriptor, data)
    if _error_pending():
        raise
    while result < 0:
        number = -result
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
    if dir_fd is not None:
        raise NotImplementedError("owned os.unlink dir_fd is not implemented")
    result = _os_unlink(_native_file_path(path))
    if _error_pending():
        raise
    return result


def remove(path, *, dir_fd=None):
    if dir_fd is not None:
        raise NotImplementedError("owned os.remove dir_fd is not implemented")
    result = _os_unlink(_native_file_path(path))
    if _error_pending():
        raise
    return result


def rmdir(path, *, dir_fd=None):
    if dir_fd is not None:
        raise NotImplementedError("owned os.rmdir dir_fd is not implemented")
    result = _os_rmdir(_native_file_path(path))
    if _error_pending():
        raise
    return result


def replace(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    if src_dir_fd is not None or dst_dir_fd is not None:
        raise NotImplementedError("owned os.replace directory descriptors are not implemented")
    source = _native_file_path(src)
    destination = _native_file_path(dst)
    result = _os_replace(source, destination)
    if _error_pending():
        raise
    return result


def rename(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    """Rename a file or directory."""
    if src_dir_fd is not None or dst_dir_fd is not None:
        raise NotImplementedError("owned os.rename directory descriptors are not implemented")
    source = _native_file_path(src)
    destination = _native_file_path(dst)
    result = _os_rename(source, destination)
    if _error_pending():
        raise
    return result


def urandom(size, /):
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


def _create_environ():
    """Return a fresh dictionary of Windows environment strings."""
    result = _environ_snapshot()
    if _error_pending():
        raise
    if ptr_is_null(result):
        raise MemoryError("could not allocate the environment dictionary")
    # The CRT's _wenviron excludes Win32 pseudo-variables such as =C:.
    # The owned snapshot splits on the first '='; only those have an empty key.
    if "" in result:
        del result[""]
    return result


# Like CPython's nt module, publish one ordinary dictionary at import.
# It is not os.environ's live mapping and its keys retain their spelling.
environ = _create_environ()


def putenv(key, value, /):
    result = _os_putenv(key, value)
    if _error_pending():
        raise
    return result


def unsetenv(key, /):
    result = _environ_unset(key)
    if _error_pending():
        raise
    return result


_REPARSE_MOUNT_POINT = 0xA0000003


class DirEntry:
    """What scandir() gives for each name of a folder."""
    __slots__ = ("name", "path", "_stat", "_lstat")

    def __init__(self, *arguments):
        raise TypeError("cannot create 'nt.DirEntry' instances")

    def __repr__(self):
        return "<DirEntry " + repr(self.name) + ">"

    def __fspath__(self):
        """Returns the path for the entry."""
        return self.path

    def inode(self):
        """Return inode of the entry; cached per entry."""
        return self.stat(follow_symlinks=False).st_ino

    def stat(self, *, follow_symlinks=True):
        """Return stat_result object for the entry; cached per entry."""
        if self._lstat is None:
            self._lstat = lstat(self.path)
        if not follow_symlinks or not self.is_symlink():
            return self._lstat
        if self._stat is None:
            self._stat = stat(self.path)
        return self._stat

    def _is(self, kind, follow):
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
        try:
            return self.stat(follow_symlinks=False).st_reparse_tag == _REPARSE_MOUNT_POINT
        except FileNotFoundError:
            return False


class _ScandirIterator:
    """The entries of a folder, read when the iterator is made."""
    __slots__ = ("_names", "_prefix")

    def __init__(self, path):
        self._names = iter(listdir(path))
        prefix = _native_file_path(path)
        self._prefix = prefix if prefix.endswith(("/", "\\", ":")) else prefix + "\\"

    def __iter__(self):
        return self

    def __next__(self):
        name = next(self._names)
        entry = object.__new__(DirEntry)
        entry.name = name
        entry.path = self._prefix + name
        entry._stat = None
        entry._lstat = None
        return entry

    def close(self):
        self._names = iter(())

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        self.close()


_ScandirIterator.__name__ = _ScandirIterator.__qualname__ = "ScandirIterator"


def scandir(path=None):
    """Return an iterator of DirEntry objects for given path."""
    return _ScandirIterator("." if path is None else path)
