"""System calls for the ports of ``posix``, ``fcntl``, ``termios`` and others.

``call`` performs a numbered operation of the runtime (freestanding_darwin_posix
and freestanding_linux_posix; freestanding_windows_socket has those of sockets)
and returns its result or a negative errno. The rest of the module converts
arguments and reports errors as CPython's posixmodule.c does.
"""
import sys as _sys

from _pcc_warn import warn
from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    free, load_i32, load_i64, malloc, ptr_is_null, stack_alloc, store_i32, store_i64, strlen,
)

call = extern(
    "pcc_posix_call",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64)
call_blocking = extern(
    "pcc_posix_call_blocking",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64)
bytes_address = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
error_pending = extern("py_err_occurred", (), c_int64)
_get_buffer = extern("PyObject_GetBuffer", (c_obj, c_rawptr, c_int), c_int)
_release_buffer = extern("PyBuffer_Release", (c_rawptr,), c_void)
_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
_errno_message = extern("pcc_errno_message_into", (c_int, c_rawptr, c_int64), c_int)
_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
_take_system_code = extern("pcc_errno_take_system", (c_int64,), c_int64)
_system_text = extern("pcc_errno_system_text", (c_int64, c_rawptr, c_int64), c_int64)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_int_to_i64 = extern("py_int_to_i64", (c_obj, c_rawptr), c_int64)
monotonic_ns = extern("py_time_monotonic_ns", (), c_obj)

DARWIN = _sys.platform == "darwin"
_WINDOWS = _sys.platform == "win32"
AT_FDCWD = -2 if DARWIN else -100
AT_SYMLINK_NOFOLLOW = 32 if DARWIN else 256
SIGNAL_LIMIT = 32 if DARWIN else 65
SIG_SETMASK = 3 if DARWIN else 2


def check_signals():
    """Run the handlers of signals that arrived during a call."""
    _thread_safepoint()
    if error_pending():
        raise


def system_call(number, a=0, b=0, c=0, d=0, e=0, f=0):
    """The result of a call that may wait. It begins again after a signal,
    unless the handler raises (PEP 475)."""
    while True:
        result = call_blocking(number, a, b, c, d, e, f)
        if result != -4:
            return result
        check_signals()


def message(number):
    """The system's text for an error number."""
    text = stack_alloc(256)
    if _errno_message(number, text, 256) < 0:
        return "Unknown error " + str(number)
    return new_bytes(text, strlen(text)).decode("utf-8", "replace")


def error_number(number):
    """The errno that Python has for an error number of the runtime."""
    if _WINDOWS and number == 11:
        return 10035  # only sockets call this module there
    return _errno_public(number)


def _windows_error(code):
    """OSError for a code of Windows, which gives it its errno and its text."""
    text = stack_alloc(1024)
    if _system_text(code, text, 1024) < 0:
        words = message(code)
    else:
        words = new_bytes(text, strlen(text)).decode("utf-8", "replace")
    return OSError(0, words, None, code)


def fail(result, filename=None, filename2=None):
    """Raise the OSError of a negative result."""
    number = -result
    if _WINDOWS:
        code = _take_system_code(number) or error_number(number)
        if code >= 10000:
            raise _windows_error(code)
        number = error_number(number)
    if filename2 is not None:
        raise OSError(number, message(number), filename, None, filename2)
    if filename is not None:
        raise OSError(number, message(number), filename)
    raise OSError(number, message(number))


def check(result):
    if result < 0:
        fail(result)
    return result


def index(value):
    result = _index_value(value)
    if error_pending():
        raise
    return result


def _machine_integer(value, name):
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    number = _int_to_i64(index(value), overflow)
    if load_i32(overflow, 0):
        raise OverflowError("Python int too large to convert to C " + name)
    return number


def integer(value):
    """A 64-bit argument, as the "l" format and Py_off_t convert it."""
    return _machine_integer(value, "long")


def size_integer(value):
    return _machine_integer(value, "ssize_t")


def int_argument(value):
    number = _machine_integer(value, "int")
    if number < -2147483648 or number > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return number


def short_integer(value, limit, name):
    """An argument that CPython converts to an unsigned type of C."""
    number = index(value)
    if number < 0:
        raise ValueError("Cannot convert negative int")
    if number > limit:
        raise OverflowError("Python int too large for C " + name)
    return number


def nanoseconds(value, unit=1000000000):
    """A duration in nanoseconds. A fraction rounds away from zero, so that
    no wait ends early."""
    if isinstance(value, float):
        if value != value:
            raise ValueError("Invalid value NaN (not a number)")
        scaled = value * unit
        if not -9223372036854775808 <= scaled < 9223372036854775808:
            raise OverflowError("timestamp out of range for C PyTime_t")
        result = int(scaled)
        if result < scaled:
            return result + 1
        return result - 1 if result > scaled else result
    kind = type(value)
    if not hasattr(kind, "__index__"):
        if hasattr(kind, "__float__"):
            return nanoseconds(float(value), unit)
        raise TypeError("must be real number, not " + type_name(value))
    result = index(value) * unit
    if not -9223372036854775808 <= result <= 9223372036854775807:
        raise OverflowError("timestamp out of range for C PyTime_t")
    return result


def type_name(value):
    """A value's type in the text of an argument error."""
    return "None" if value is None else type(value).__name__


def fileno(value):
    """The descriptor of an int or of an object with ``fileno()``."""
    if isinstance(value, bool):
        warn_bool_descriptor()
    if isinstance(value, int):
        number = value
    else:
        method = getattr(value, "fileno", None)
        if method is None:
            raise TypeError("argument must be an int, or have a fileno() method.")
        number = method()
        if not isinstance(number, int):
            raise TypeError(type(value).__name__ + ".fileno() must return an int, not "
                            + type(number).__name__)
    result = int_argument(number)
    if result < 0:
        raise ValueError("file descriptor cannot be a negative integer (" + str(result) + ")")
    return result


def warn_bool_descriptor():
    warn(RuntimeWarning, "bool is used as a file descriptor")


def fspath_result(value):
    """``value.__fspath__()``, or None when its type is no path."""
    method = getattr(type(value), "__fspath__", None)
    if method is None:
        return None
    result = method(value)
    if not isinstance(result, (str, bytes)):
        raise TypeError("expected " + type(value).__name__
                        + ".__fspath__() to return str or bytes, not "
                        + type(result).__name__)
    return result


def shown(value):
    """The object that an OSError names for a path argument."""
    if isinstance(value, (str, bytes)):
        return value
    result = fspath_result(value)
    return value if result is None else result


def encoded(value, function, name="path", kinds="string, bytes or os.PathLike"):
    """The bytes that the kernel gets for a path argument."""
    if not isinstance(value, (str, bytes)):
        result = fspath_result(value)
        if result is None:
            raise TypeError(function + ": " + name + " should be " + kinds + ", not "
                            + type(value).__name__)
        value = result
    if isinstance(value, str):
        value = value.encode("utf-8", "surrogateescape")
    if 0 in value:
        raise ValueError(function + ": embedded null character in " + name)
    return value


def converted(value):
    """The bytes of a string argument, as PyUnicode_FSConverter makes them."""
    if not isinstance(value, (str, bytes)):
        result = fspath_result(value)
        if result is None:
            raise TypeError("expected str, bytes or os.PathLike object, not "
                            + type(value).__name__)
        value = result
    if isinstance(value, str):
        value = value.encode("utf-8", "surrogateescape")
    if 0 in value:
        raise ValueError("embedded null byte")
    return value


def names_descriptor(value):
    """Whether a path argument is a file descriptor."""
    return (not isinstance(value, (str, bytes))
            and getattr(type(value), "__fspath__", None) is None
            and getattr(type(value), "__index__", None) is not None)


def _limited(value, name):
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    whole = index(value)
    number = _int_to_i64(whole, overflow)
    if whole > 2147483647:
        raise OverflowError(name + " is greater than maximum")
    if whole < -2147483648:
        raise OverflowError(name + " is less than minimum")
    return number


def path_descriptor(value):
    if isinstance(value, bool):
        warn_bool_descriptor()
    return _limited(value, "fd")


def directory(value):
    """The descriptor of a ``dir_fd`` argument."""
    if value is None:
        return AT_FDCWD
    if getattr(type(value), "__index__", None) is None:
        raise TypeError("argument should be integer or None, not " + type(value).__name__)
    if isinstance(value, bool):
        warn_bool_descriptor()
    return _limited(value, "fd")


def identifier(value, name):
    """A user or group id. -1 is the id that leaves the old one."""
    if getattr(type(value), "__index__", None) is None:
        raise TypeError(name + " should be integer, not " + type(value).__name__)
    number = index(value)
    if number == -1:
        return -1
    if number < 0:
        raise OverflowError(name + " is less than minimum")
    if number > 4294967294:
        # CPython's converter reports a value past the C long this way, and on
        # 64-bit systems also one that the type of the id cannot hold.
        raise OverflowError(name + " is less than minimum")
    return number


def identifier_value(number):
    """An id that the system returned; (uid_t)-1 is -1."""
    return -1 if number == 4294967295 else number


class Buffers:
    """The memory of bytes-like objects, held while the kernel uses it.

    ``address`` is an array of ``struct iovec`` for the calls that take one.
    """
    __slots__ = ("count", "views", "address", "total")

    def __init__(self, values, writable):
        count = len(values)
        self.count = 0
        self.total = 0
        self.address = 0
        self.views = malloc(count * 96 + 16)
        if ptr_is_null(self.views):
            raise MemoryError()
        self.address = self.views + count * 80
        for value in values:
            view = self.views + self.count * 80  # one Py_buffer
            _get_buffer(value, view, 1 if writable else 0)
            if error_pending():
                self.release()
                raise
            item = self.address + self.count * 16
            size = load_i64(view, 16)
            store_i64(item, 0, load_i64(view, 0))
            store_i64(item, 8, size)
            self.count += 1
            self.total += size

    def data(self):
        """The address of the first object's memory."""
        return load_i64(self.address, 0)

    def release(self):
        while self.count > 0:
            self.count -= 1
            _release_buffer(self.views + self.count * 80)
        free(self.views)
        self.views = 0


def signal_number(value):
    """A member of a signal set."""
    number = index(value)
    if number < 1 or number >= SIGNAL_LIMIT:
        if not -(1 << 63) <= number < 1 << 63:
            number = -1
        raise ValueError("signal number " + str(number) + " out of range [1; "
                         + str(SIGNAL_LIMIT - 1) + "]")
    return number


def signal_mask(signals):
    """A set of signals as the integer that a sigset_t holds."""
    mask = 0
    for value in signals:
        mask |= 1 << signal_number(value) - 1
    return mask
