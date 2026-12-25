# CPython 3.15.3's Modules/_multiprocessing in Python over the C library's
# named semaphores, for macOS and Linux.
import sys as _sys
from time import time as _time

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform == "win32":
    raise ImportError("_multiprocessing is not implemented for Windows")

from _clibrary import (
    call as _call, direct as _direct, int_argument as _int_argument, library_function as _library_function,
    octets_address as _octets_address, open_library as _open_library, signed as _signed,
)
from _posixcall import check_signals as _check_signals, message as _message
from _thread import get_ident as _get_ident
from pcc.unsafe import (
    call_c_abi as _call_c_abi, free as _free, int_to_ptr as _int_to_ptr, load_i32 as _load_i32,
    load_i64 as _load_i64, malloc as _malloc, ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc,
    store_i64 as _store_i64,
)

_DARWIN = _sys.platform == "darwin"
_libraries = [_open_library((b"/usr/lib/libSystem.B.dylib\0",), (b"libc.so.6\0",))]
if not _DARWIN:
    _libraries += [_open_library((), (b"libpthread.so.0\0",)), _open_library((), (b"librt.so.1\0",))]


def _entry(name):
    for library in _libraries:
        address = _library_function(library, name) if library else 0
        if address:
            return address
    raise ImportError("the C library has no " + name[:-1].decode())


_error_number = _entry(b"__error\0" if _DARWIN else b"__errno_location\0")
_sem_open, _sem_close, _sem_unlink = _entry(b"sem_open\0"), _entry(b"sem_close\0"), _entry(b"sem_unlink\0")
_sem_post, _sem_wait, _sem_trywait = _entry(b"sem_post\0"), _entry(b"sem_wait\0"), _entry(b"sem_trywait\0")
_sem_getvalue = _entry(b"sem_getvalue\0")
_sem_timedwait = 0 if _DARWIN else _entry(b"sem_timedwait\0")

_EINTR = 4
_EAGAIN = 35 if _DARWIN else 11
_ETIMEDOUT = 60 if _DARWIN else 110
_CREATE = 0xA00 if _DARWIN else 0xC0  # O_CREAT | O_EXCL

if _DARWIN:
    flags = {"HAVE_SEM_OPEN": 1, "HAVE_BROKEN_SEM_GETVALUE": 1}
else:
    flags = {"HAVE_SEM_OPEN": 1, "HAVE_SEM_TIMEDWAIT": 1}


def _errno():
    return _load_i32(_int_to_ptr(_direct(_error_number)), 0)


def _failure(path=None):
    number = _errno()
    return OSError(number, _message(number)) if path is None else OSError(number, _message(number), path)


def _real(value):
    kind = type(value)
    if not hasattr(kind, "__float__") and not hasattr(kind, "__index__"):
        raise TypeError("must be real number, not " + kind.__name__)
    return float(value)


def _name_argument(name, function):
    if not isinstance(name, str):
        raise TypeError(function + " must be str, not " + type(name).__name__)
    if "\0" in name:
        raise ValueError("embedded null character")
    return name.encode() + b"\0"


def _open_named(function, name, flags, first, second):
    """Call sem_open or shm_open, whose third and fourth arguments are
    variable: macOS takes these on the stack on arm64."""
    result = _stack_alloc(8)
    _store_i64(result, 0, 0)
    address = _octets_address(name)
    if _DARWIN:
        _call_c_abi(_int_to_ptr(function), "i64",
                    ("i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64"),
                    (address, flags, first, second, 0, 0, 0, 0, first, second), result)
    else:
        _call_c_abi(_int_to_ptr(function), "i64", ("i64", "i64", "i64", "i64"), (address, flags, first, second),
                    result)
    return _load_i64(result, 0)


def _try_wait(handle):
    """0, or the error number."""
    while _signed(_direct(_sem_trywait, handle)) < 0:
        number = _errno()
        if number != _EINTR:
            return number
        _check_signals()
    return 0


class SemLock:
    """Semaphore/Mutex type"""

    __slots__ = ("_handle", "_kind", "_maxvalue", "_name", "_held", "_owner")
    SEM_VALUE_MAX = 32767 if _DARWIN else 2147483647

    def __new__(cls, kind, value, maxvalue, name, unlink):
        kind, value, maxvalue = _int_argument(kind), _int_argument(value), _int_argument(maxvalue)
        text = _name_argument(name, "SemLock() argument 'name'")
        unlink = bool(unlink)
        if kind != 0 and kind != 1:
            raise ValueError("unrecognized kind")
        handle = _open_named(_sem_open, text, _CREATE, 0o600, value & 0xFFFFFFFF)
        if handle == (-1 if _DARWIN else 0):
            raise _failure()
        if unlink and _signed(_direct(_sem_unlink, _octets_address(text))) < 0:
            failure = _failure()
            _direct(_sem_close, handle)
            raise failure
        return _new_lock(cls, handle, kind, maxvalue, None if unlink else name)

    def __del__(self):
        if self._handle:
            _direct(_sem_close, self._handle)

    @classmethod
    def _rebuild(cls, handle, kind, maxvalue, name, /):
        if name is not None:
            handle = _open_named(_sem_open, _name_argument(name, "_rebuild() argument 4"), 0, 0, 0)
            if handle == (-1 if _DARWIN else 0):
                raise _failure()
        return _new_lock(cls, handle, _int_argument(kind), _int_argument(maxvalue), name)

    @property
    def handle(self):
        """"""
        return self._handle

    @property
    def kind(self):
        """"""
        return self._kind

    @property
    def maxvalue(self):
        """"""
        return self._maxvalue

    @property
    def name(self):
        """"""
        return self._name

    def acquire(self, block=True, timeout=None):
        """Acquire the semaphore/lock."""
        if self._kind == 0 and self._is_mine():
            self._held += 1
            return True
        block = bool(block)
        end = None
        if timeout is not None:
            end = _time() + max(_real(timeout), 0.0)
        number = _try_wait(self._handle)
        if number == _EAGAIN and block:
            number = self._wait(end)
        if number:
            if number == _EAGAIN or number == _ETIMEDOUT:
                return False
            raise OSError(number, _message(number))
        self._held += 1
        self._owner = _get_ident()
        return True

    def _wait(self, end):
        """Wait until a time, or for ever: 0 or the error number."""
        if end is None:
            while _signed(_call(_sem_wait, self._handle)) < 0:
                number = _errno()
                if number != _EINTR:
                    return number
                _check_signals()
            return 0
        if not _DARWIN:
            limit = _malloc(16)
            try:
                _store_i64(limit, 0, int(end))
                _store_i64(limit, 8, int((end - int(end)) * 1e9))
                while _signed(_call(_sem_timedwait, self._handle, _ptr_to_int(limit))) < 0:
                    number = _errno()
                    if number != _EINTR:
                        return number
                    _check_signals()
                return 0
            finally:
                _free(limit)
        # macOS has no sem_timedwait: look again and again, up to 20 ms apart.
        from time import sleep
        delay = 0.0
        while True:
            number = _try_wait(self._handle)
            if number != _EAGAIN:
                return number
            left = end - _time()
            if left <= 0:
                return _ETIMEDOUT
            delay = min(delay + 0.001, left, 0.02)
            sleep(delay)

    def release(self, /):
        """Release the semaphore/lock."""
        if self._kind == 0:
            if not self._is_mine():
                raise AssertionError("attempt to release recursive lock not owned by thread")
            if self._held > 1:
                self._held -= 1
                return
        elif _DARWIN:
            # The number is not to be had: only a lock can be checked.
            if self._maxvalue == 1:
                number = _try_wait(self._handle)
                if number and number != _EAGAIN:
                    raise OSError(number, _message(number))
                if not number:
                    if _signed(_direct(_sem_post, self._handle)) < 0:
                        raise _failure()
                    raise ValueError("semaphore or lock released too many times")
        elif self._value() >= self._maxvalue:
            raise ValueError("semaphore or lock released too many times")
        if _signed(_direct(_sem_post, self._handle)) < 0:
            raise _failure()
        self._held -= 1

    def __enter__(self, /):
        """Enter the semaphore/lock."""
        return self.acquire()

    def __exit__(self, exc_type=None, exc_value=None, exc_tb=None, /):
        """Exit the semaphore/lock."""
        self.release()

    def _count(self, /):
        """Num of `acquire()`s minus num of `release()`s for this process."""
        return self._held

    def _is_mine(self, /):
        """Whether the lock is owned by this thread."""
        return self._held > 0 and self._owner == _get_ident()

    def _value(self):
        storage = _stack_alloc(8)
        _store_i64(storage, 0, 0)
        if _signed(_direct(_sem_getvalue, self._handle, _ptr_to_int(storage))) < 0:
            raise _failure()
        return _load_i32(storage, 0)

    def _get_value(self, /):
        """Get the value of the semaphore."""
        if _DARWIN:
            raise NotImplementedError
        return max(self._value(), 0)  # Some systems count the waiting threads below 0.

    def _is_zero(self, /):
        """Return whether semaphore has value zero."""
        if not _DARWIN:
            return self._value() == 0
        number = _try_wait(self._handle)
        if number == _EAGAIN:
            return True
        if number:
            raise OSError(number, _message(number))
        if _signed(_direct(_sem_post, self._handle)) < 0:
            raise _failure()
        return False

    def _after_fork(self, /):
        """Rezero the net acquisition count after fork()."""
        self._held = 0


def _new_lock(cls, handle, kind, maxvalue, name):
    self = object.__new__(cls)
    self._handle = handle
    self._kind = kind
    self._maxvalue = maxvalue
    self._name = name
    self._held = 0
    self._owner = 0
    return self


def sem_unlink(name, /):
    text = _name_argument(name, "sem_unlink() argument")
    if _signed(_direct(_sem_unlink, _octets_address(text))) < 0:
        raise _failure()


# How the sources of spawn, resource_tracker and forkserver begin.
_COMMANDS = ("from multiprocessing.", "import sys; from multiprocessing.")


def _run_command():
    """Do what multiprocessing started this process for. Its processes are
    the interpreter with ``-c`` and a source that imports one of its modules;
    here the interpreter is the program itself, whose ``main`` calls this
    before the program's own module runs."""
    words = _sys.argv
    at = 1
    while at < len(words) and words[at][:1] == "-" and words[at] != "-c":
        at += 2 if words[at] == "-X" else 1
    if at + 1 >= len(words) or words[at] != "-c" or not words[at + 1].startswith(_COMMANDS):
        return
    from types import ModuleType

    main = _sys.modules["__main__"] = ModuleType("__main__")
    _sys.argv = ["-c"] + words[at + 2:]
    exec(words[at + 1], main.__dict__)
    _sys.exit()
