"""POSIX shared memory module"""
# CPython 3.15.3's Modules/_multiprocessing/posixshmem.c in Python.
from _clibrary import direct as _direct, int_argument as _int_argument, octets_address as _octets_address, signed as _signed
from _multiprocessing import _EINTR, _check_signals, _entry, _errno, _failure, _name_argument, _open_named

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_shm_open, _shm_unlink = _entry(b"shm_open\0"), _entry(b"shm_unlink\0")


def shm_open(path, flags, mode=0o777):
    """Open a shared memory object.  Returns a file descriptor (integer)."""
    name = _name_argument(path, "shm_open() argument 1")
    flags, mode = _int_argument(flags), _int_argument(mode)
    while True:
        result = _signed(_open_named(_shm_open, name, flags & 0xFFFFFFFF, mode & 0xFFFFFFFF, 0))
        if result >= 0:
            return result
        if _errno() != _EINTR:
            raise _failure(path)
        _check_signals()


def shm_unlink(path, /):
    """Remove a shared memory object (similar to unlink()).

Remove a shared memory object name, and, once all processes have
unmapped the object, de-allocates and destroys the contents of the
associated memory region."""
    name = _name_argument(path, "shm_unlink() argument")
    while _signed(_direct(_shm_unlink, _octets_address(name))) < 0:
        if _errno() != _EINTR:
            raise _failure(path)
        _check_signals()
