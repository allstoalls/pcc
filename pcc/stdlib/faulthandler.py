"""faulthandler module."""
# CPython 3.15.3's Modules/faulthandler.c. A signal handler and the thread of
# dump_traceback_later write the frames without the runtime's help
# (pcc/runtime/py/freestanding_fault_report.py). The C stack is not written:
# the text is that of a CPython built without backtrace().
import _signal
import sys as _sys

from pcc.extern import c_int, c_int64, c_obj, c_rawptr, c_void, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_write_traceback = extern("pcc_fault_write_traceback", (c_int64, c_int64, c_int64), c_void)
_write_native_stack = extern("pcc_fault_write_native_stack", (c_int64,), c_void)
_watch_start = extern(
    "pcc_fault_watch_start", (c_int64, c_rawptr, c_int64, c_int64, c_int64, c_int64), c_int64)
_watch_cancel = extern("pcc_fault_watch_cancel", (), c_void)
_set_handler = extern("pcc_fault_set_handler", (c_int64, c_int64, c_int64, c_int64, c_int64), c_int64)
_remove_handler = extern("pcc_fault_remove_handler", (c_int64,), c_int64)
_set_enabled = extern("pcc_fault_set_enabled", (c_int64, c_int64), c_void)
_errno = extern("pcc_errno_get", (), c_int)
_stop_world = extern("pcc_stop_the_world", (), c_int64)
_resume_world = extern("pcc_resume_world", (), c_void)
_bytes_address = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_error_pending = extern("py_err_occurred", (), c_int64)

_LARGEST = 0x7FFFFFFFFFFFFFFF

if _sys.platform != "win32":
    import _posixcall as _k
    from pcc.unsafe import free, malloc, ptr_to_int, store_i64

    _FATAL = (_signal.SIGBUS, _signal.SIGILL, _signal.SIGFPE, _signal.SIGABRT, _signal.SIGSEGV)

# The files stay open while a handler or the watching thread may write.
_enabled = False
_fatal_file = None
_user_files = {}
_watch_file = None
_watch_header = None


def _index(value):
    result = _index_value(value)
    if _error_pending():
        raise
    return result


def _count(value):
    result = _index(value)
    if not -_LARGEST - 1 <= result <= _LARGEST:
        raise OverflowError("Python int too large to convert to C ssize_t")
    return result


def _descriptor(file):
    """The descriptor to write to and the file that must stay open for it."""
    if file is None:
        file = _sys.stderr
        if file is None:
            raise RuntimeError("sys.stderr is None")
    elif isinstance(file, int):
        if isinstance(file, bool):
            from _pcc_warn import warn
            warn(RuntimeWarning, "bool is used as a file descriptor")
        number = _index(file)
        if not -2147483648 <= number <= 2147483647:
            raise OverflowError("Python int too large to convert to C int")
        if number < 0:
            raise ValueError("file is not a valid file descriptor")
        return number, None
    number = file.fileno()
    if not isinstance(number, int) or not 0 <= number < 2147483647:
        raise RuntimeError("file.fileno() is not a valid file descriptor")
    try:
        file.flush()
    except Exception:
        pass
    return _index(number), file


def dump_traceback(file=None, all_threads=True, *, max_threads=100):
    """Dump the traceback of the current thread into file.

Dump the traceback of all threads if all_threads is true. max_threads
caps the number of threads dumped."""
    all_threads = bool(all_threads)
    max_threads = _count(max_threads)
    fd, file = _descriptor(file)
    if all_threads:
        _stop_world()
        _write_traceback(fd, 1, max_threads)
        _resume_world()
    else:
        _write_traceback(fd, 0, max_threads)


def dump_c_stack(file=None):
    """Dump the C stack of the current thread."""
    fd, file = _descriptor(file)
    _write_native_stack(fd)


def _timeout(value):
    """Microseconds, rounded up."""
    if isinstance(value, int):
        result = _index(value) * 1000000
    else:
        if getattr(type(value), "__float__", None) is None:
            raise TypeError("must be real number, not " + type(value).__name__)
        value = float(value)
        if value != value:
            raise ValueError("Invalid value NaN (not a number)")
        if not -9223372036.854775 <= value <= 9223372036.854775:
            raise OverflowError("timestamp out of range for C PyTime_t")
        exact = value * 1000000.0
        result = int(exact)
        if result < exact:
            result += 1
    if not -(1 << 63) <= result * 1000 < 1 << 63:
        raise OverflowError("timestamp out of range for C PyTime_t")
    return result


def dump_traceback_later(timeout, repeat=False, file=None, exit=False, *, max_threads=100):
    """Dump the traceback of all threads in timeout seconds.

If repeat is true, the tracebacks of all threads are dumped every
timeout seconds.  If exit is true, call _exit(1) which is not safe.
max_threads caps the number of threads dumped."""
    global _watch_file, _watch_header
    repeat = bool(repeat)
    exit = bool(exit)
    max_threads = _count(max_threads)
    timeout = _timeout(timeout)
    if timeout <= 0:
        raise ValueError("timeout must be greater than 0")
    fd, file = _descriptor(file)
    minutes, seconds = divmod(timeout // 1000000, 60)
    hours, minutes = divmod(minutes, 60)
    text = f"Timeout ({hours}:{minutes:02}:{seconds:02}"
    if timeout % 1000000:
        text += f".{timeout % 1000000:06}"
    cancel_dump_traceback_later()
    _watch_header = (text + ")!\n\0").encode()
    _watch_file = file
    if _sys.platform != "win32":
        # The new thread receives no signal: it takes over this thread's mask.
        sets = malloc(16)
        store_i64(sets, 0, -1)
        store_i64(sets, 8, 0)
        _k.call(14, _k.SIG_SETMASK, ptr_to_int(sets), ptr_to_int(sets) + 8, 0, 0, 0)
    result = _watch_start(timeout, _bytes_address(_watch_header), fd, repeat, exit, max_threads)
    if _sys.platform != "win32":
        _k.call(14, _k.SIG_SETMASK, ptr_to_int(sets) + 8, 0, 0, 0, 0)
        free(sets)
    if result:
        _watch_file = _watch_header = None
        raise RuntimeError("unable to start watchdog thread")


def cancel_dump_traceback_later():
    """Cancel the previous call to dump_traceback_later()."""
    global _watch_file, _watch_header
    _watch_cancel()
    _watch_file = _watch_header = None


def is_enabled():
    """Check if the handler is enabled."""
    return _enabled


def enable(file=None, all_threads=True, c_stack=True, *, max_threads=100):
    """Enable the fault handler."""
    global _enabled, _fatal_file
    all_threads = bool(all_threads)
    c_stack = bool(c_stack)
    max_threads = _count(max_threads)
    fd, file = _descriptor(file)
    if _sys.platform == "win32":
        raise NotImplementedError("faulthandler.enable is not implemented for Windows")
    else:
        _fatal_file = file
        _enabled = True
        _set_enabled(1, c_stack)
        for number in _FATAL:
            _handle(number, 0, fd, all_threads, max_threads)


def disable():
    """Disable the fault handler."""
    global _enabled, _fatal_file
    if not _enabled:
        return False
    _enabled = False
    if _sys.platform != "win32":
        _set_enabled(0, 0)
        for number in _FATAL:
            _remove_handler(number)
    _fatal_file = None
    return True


if _sys.platform != "win32":
    def _handle(number, kind, fd, all_threads, max_threads):
        if _set_handler(number, kind, fd, all_threads, max_threads):
            _k.fail(-_errno())

    def _user_signal(signum):
        number = _k.int_argument(signum)
        if number in _FATAL:
            raise RuntimeError(f"signal {number} cannot be registered, use enable() instead")
        if number < 1 or number >= _signal.NSIG:
            raise ValueError("signal number out of range")
        return number

    def register(signum, file=None, all_threads=True, chain=False, *, max_threads=100):
        """Register a handler for the signal 'signum'.

Dump the traceback of the current thread, or of all threads if
all_threads is True, into file. max_threads caps the number of threads
dumped."""
        number = _k.int_argument(signum)
        all_threads = bool(all_threads)
        chain = bool(chain)
        max_threads = _count(max_threads)
        number = _user_signal(number)
        fd, file = _descriptor(file)
        _handle(number, 2 if chain else 1, fd, all_threads, max_threads)
        _user_files[number] = file

    def unregister(signum, /):
        """Unregister the handler of the signal 'signum' registered by register()."""
        number = _user_signal(signum)
        removed = _remove_handler(number)
        _user_files.pop(number, None)
        return bool(removed)


def _sigsegv(release_gil=False, /):
    """Raise a SIGSEGV signal."""
    _signal.raise_signal(_signal.SIGSEGV)


def _sigabrt():
    """Raise a SIGABRT signal."""
    _signal.raise_signal(_signal.SIGABRT)


def _sigfpe():
    """Raise a SIGFPE signal."""
    _signal.raise_signal(_signal.SIGFPE)
