# CPython 3.15.3's Modules/_dbmmodule.c in Python, over the ndbm functions of
# the system's C library. pcc has it on macOS, where that library has them.
import os as _os
from _thread import RLock as _RLock

from pcc.extern import c_int, c_int64, c_obj, c_rawptr, extern
from pcc.unsafe import (
    call_c_abi as _call_c_abi, int_to_ptr as _int_to_ptr, load_i32 as _load_i32,
    load_i64 as _load_i64, stack_alloc as _stack_alloc,
)
from _compression_library import (
    library_function as _library_function, octets_address as _octets_address,
    open_library as _open_library,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

library = "GNU gdbm"

_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_get_errno = extern("pcc_errno_get", (), c_int)

_INSERT = 0
_REPLACE = 1
_CLOSED = "DBM object has already been closed"
_BAD_ELEMENT = "dbm mappings have bytes or string elements only"
_BAD_KEY = "dbm mappings have bytes or string keys only"

_library = _open_library((b"/usr/lib/libSystem.B.dylib\0",), ())
_dbm_open = _library_function(_library, b"dbm_open\0")
_dbm_close = _library_function(_library, b"dbm_close\0")
_dbm_fetch = _library_function(_library, b"dbm_fetch\0")
_dbm_store = _library_function(_library, b"dbm_store\0")
_dbm_delete = _library_function(_library, b"dbm_delete\0")
_dbm_firstkey = _library_function(_library, b"dbm_firstkey\0")
_dbm_nextkey = _library_function(_library, b"dbm_nextkey\0")
_dbm_error = _library_function(_library, b"dbm_error\0")
_dbm_clearerr = _library_function(_library, b"dbm_clearerr\0")


class error(OSError):
    __module__ = "_dbm"


def _data(value):
    """The bytes of a str or bytes; None for another object."""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    return None


def _key_data(key, where):
    """The bytes of a key, or the TypeError of the argument parser."""
    data = _data(key)
    if data is not None:
        return data
    if isinstance(key, (bytearray, memoryview)) or hasattr(type(key), "__buffer__"):
        raise TypeError(where + " must be read-only bytes-like object, not " + type(key).__name__)
    raise TypeError("a bytes-like object is required, not '" + type(key).__name__ + "'")


def _entry(function, handle):
    """The key that dbm_firstkey or dbm_nextkey returns, or None."""
    datum = _stack_alloc(16)
    _call_c_abi(_int_to_ptr(function), "{ptr,i64}", ("ptr",), (_int_to_ptr(handle),), datum)
    address = _load_i64(datum, 0)
    if address == 0:
        return None
    return _new_bytes(_int_to_ptr(address), _load_i64(datum, 8))


def _fetch(handle, key):
    """The value of a key, or None."""
    datum = _stack_alloc(16)
    _call_c_abi(
        _int_to_ptr(_dbm_fetch), "{ptr,i64}", ("ptr", "{ptr,i64}"),
        (_int_to_ptr(handle), (_int_to_ptr(_octets_address(key)), len(key))), datum)
    address = _load_i64(datum, 0)
    if address == 0:
        return None
    return _new_bytes(_int_to_ptr(address), _load_i64(datum, 8))


def _store(handle, key, value, how):
    status = _stack_alloc(8)
    _call_c_abi(
        _int_to_ptr(_dbm_store), "i32", ("ptr", "{ptr,i64}", "{ptr,i64}", "i32"),
        (_int_to_ptr(handle), (_int_to_ptr(_octets_address(key)), len(key)),
         (_int_to_ptr(_octets_address(value)), len(value)), how), status)
    if _load_i32(status, 0) < 0:
        _handle_call(_dbm_clearerr, handle)
        raise error("cannot add item to database")


def _delete(handle, key):
    """Whether the key was there and is gone."""
    status = _stack_alloc(8)
    _call_c_abi(
        _int_to_ptr(_dbm_delete), "i32", ("ptr", "{ptr,i64}"),
        (_int_to_ptr(handle), (_int_to_ptr(_octets_address(key)), len(key))), status)
    if _load_i32(status, 0) < 0:
        _handle_call(_dbm_clearerr, handle)
        return False
    return True


def _handle_call(function, handle):
    status = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(function), "i32", ("ptr",), (_int_to_ptr(handle),), status)
    return _load_i32(status, 0)


def _check(handle):
    """Raise the error that the library noted, if there is one."""
    if _handle_call(_dbm_error, handle):
        _handle_call(_dbm_clearerr, handle)
        raise error("")


class dbm:
    __slots__ = ("_handle", "_size", "_writable", "_lock")
    __module__ = "_dbm"
    __doc__ = None

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_dbm.dbm' instances")

    def __init_subclass__(cls, **kwargs):
        raise TypeError("type '_dbm.dbm' is not an acceptable base type")

    def __del__(self):
        self.close()

    def _opened(self):
        """The library's handle; the caller has the lock."""
        if not self._handle:
            raise error(_CLOSED)
        return self._handle

    def __len__(self):
        with self._lock:
            handle = self._opened()
            if self._size < 0:
                count = 0
                key = _entry(_dbm_firstkey, handle)
                while key is not None:
                    count += 1
                    key = _entry(_dbm_nextkey, handle)
                self._size = count
            return self._size

    def __bool__(self):
        with self._lock:
            handle = self._opened()
            if self._size < 0:
                if _entry(_dbm_firstkey, handle) is not None:
                    return True
                self._size = 0
            return self._size > 0

    def __getitem__(self, key, /):
        data = _key_data(key, "argument")
        with self._lock:
            handle = self._opened()
            value = _fetch(handle, data)
            if value is None:
                raise KeyError(key)
            _check(handle)
            return value

    def __setitem__(self, key, value, /):
        data = _data(key)
        if data is None:
            raise TypeError(_BAD_KEY)
        with self._lock:
            handle = self._opened()
            self._size = -1
            element = _data(value)
            if element is None:
                raise TypeError(_BAD_ELEMENT)
            _store(handle, data, element, _REPLACE)
            _check(handle)

    def __delitem__(self, key, /):
        data = _data(key)
        if data is None:
            raise TypeError(_BAD_KEY)
        with self._lock:
            handle = self._opened()
            self._size = -1
            if not _delete(handle, data):
                if self._writable:
                    raise KeyError(key)
                raise error("cannot delete item from database")
            _check(handle)

    def __contains__(self, key, /):
        with self._lock:
            handle = self._opened()
            data = _data(key)
            if data is None:
                raise TypeError("dbm key must be bytes or string, not " + type(key).__name__)
            return _fetch(handle, data) is not None

    # The library's databases are not iterable, although they have __len__
    # and __getitem__.
    __iter__ = None

    def close(self, /):
        """Close the database."""
        with self._lock:
            handle = self._handle
            self._handle = 0
            if handle:
                _call_c_abi(_int_to_ptr(_dbm_close), "void", ("ptr",), (_int_to_ptr(handle),), None)

    def keys(self, /):
        """Return a list of all keys in the database."""
        with self._lock:
            handle = self._opened()
            found = []
            key = _entry(_dbm_firstkey, handle)
            while key is not None:
                found.append(key)
                key = _entry(_dbm_nextkey, handle)
            return found

    def get(self, key, default=None, /):
        """Return the value for key if present, otherwise default."""
        data = _key_data(key, "get() argument 1")
        with self._lock:
            value = _fetch(self._opened(), data)
            return default if value is None else value

    def setdefault(self, key, default=b"", /):
        """Return the value for key if present, otherwise default.

If key is not in the database, it is inserted with default as the
value."""
        data = _key_data(key, "setdefault() argument 1")
        with self._lock:
            handle = self._opened()
            value = _fetch(handle, data)
            if value is not None:
                return value
            element = _data(default)
            if element is None:
                raise TypeError(_BAD_ELEMENT)
            _store(handle, data, element, _INSERT)
            return default

    def clear(self, /):
        """Remove all items from the database."""
        with self._lock:
            handle = self._opened()
            self._size = -1
            while True:
                key = _entry(_dbm_firstkey, handle)
                if key is None:
                    return
                if not _delete(handle, key):
                    raise error("cannot delete item from database")

    def __enter__(self, /):
        return self

    def __exit__(self, /, *args):
        self.close()


def open(filename, flags="r", mode=0o666, /):
    """Return a database object.

  filename
    The filename to open.
  flags
    How to open the file.  "r" for reading, "w" for writing, etc.
  mode
    If creating a new file, the mode bits for the new file
    (e.g. os.O_RDWR)."""
    if not isinstance(flags, str):
        kind = "None" if flags is None else type(flags).__name__
        raise TypeError("open() argument 2 must be str, not " + kind)
    if "\0" in flags:
        raise ValueError("embedded null character")
    if not hasattr(type(mode), "__index__"):
        raise TypeError("'" + type(mode).__name__ + "' object cannot be interpreted as an integer")
    mode = mode.__index__()
    if flags == "r":
        wanted = _os.O_RDONLY
    elif flags == "w":
        wanted = _os.O_RDWR
    elif flags == "c" or flags == "rw":
        wanted = _os.O_RDWR | _os.O_CREAT
    elif flags == "n":
        wanted = _os.O_RDWR | _os.O_CREAT | _os.O_TRUNC
    else:
        raise error("arg 2 to open should be 'r', 'w', 'c', or 'n'")
    name = _os.fsencode(filename)
    if b"\0" in name:
        raise ValueError("embedded null byte")
    text = name + b"\0"
    opened = _stack_alloc(8)
    _call_c_abi(
        _int_to_ptr(_dbm_open), "ptr", ("ptr", "i32", "i32"),
        (_int_to_ptr(_octets_address(text)), wanted, mode), opened)
    handle = _load_i64(opened, 0)
    if handle == 0:
        number = _get_errno()
        raise error(number, _os.strerror(number), name.decode("utf-8", "surrogateescape"))
    database = object.__new__(_Database)
    database._handle = handle
    database._size = -1
    database._writable = wanted & _os.O_RDWR != 0
    database._lock = _RLock()
    return database


# The module does not show the type.
_Database = dbm
del dbm
