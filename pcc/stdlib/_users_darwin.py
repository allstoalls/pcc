"""The user and group databases of macOS as plain tuples, for pwd and grp.

libSystem asks the directory service. The lookups use its re-entrant functions.
A listing walks the process-wide cursor of getpwent() or getgrent(), which one
lock guards; the names are copied before the lock is released.
"""
import _posixcall as _k
from _thread import allocate_lock as _allocate_lock

from pcc.extern import c_int, c_rawptr, c_size_t, c_uint32, c_void, extern
from pcc.unsafe import free, load_i32, load_i64, malloc, ptr_is_null, store_i64, strlen

_getpwuid_r = extern("getpwuid_r", (c_uint32, c_rawptr, c_rawptr, c_size_t, c_rawptr), c_int)
_getpwnam_r = extern("getpwnam_r", (c_rawptr, c_rawptr, c_rawptr, c_size_t, c_rawptr), c_int)
_getgrgid_r = extern("getgrgid_r", (c_uint32, c_rawptr, c_rawptr, c_size_t, c_rawptr), c_int)
_getgrnam_r = extern("getgrnam_r", (c_rawptr, c_rawptr, c_rawptr, c_size_t, c_rawptr), c_int)
_setpwent = extern("setpwent", (), c_void)
_getpwent = extern("getpwent", (), c_rawptr)
_endpwent = extern("endpwent", (), c_void)
_setgrent = extern("setgrent", (), c_void)
_getgrent = extern("getgrent", (), c_rawptr)
_endgrent = extern("endgrent", (), c_void)

_ENTRY = 80  # struct passwd; struct group is smaller
_ERANGE = 34
_listing = _allocate_lock()


def _text(address: int):
    if ptr_is_null(address):
        return None
    return _k.new_bytes(address, strlen(address)).decode("utf-8", "surrogateescape")


def _identifier(entry: int, offset: int):
    return _k.identifier_value(load_i32(entry, offset) & 0xFFFFFFFF)


def _user(entry: int):
    # struct passwd: name, password, uid, gid, change time, class, gecos,
    # directory, shell and expiry time.
    return (_text(load_i64(entry, 0)), _text(load_i64(entry, 8)), _identifier(entry, 16),
            _identifier(entry, 20), _text(load_i64(entry, 40)), _text(load_i64(entry, 48)),
            _text(load_i64(entry, 56)))


def _group(entry: int):
    members = []
    names = load_i64(entry, 24)
    if not ptr_is_null(names):
        while True:
            name = load_i64(names, 8 * len(members))
            if name == 0:
                break
            members.append(_text(name))
    return (_text(load_i64(entry, 0)), _text(load_i64(entry, 8)), _identifier(entry, 16), members)


def _look_up(function, key, convert):
    """One entry, or None when the database does not have it."""
    size = 16384
    while True:
        entry = malloc(_ENTRY + 8 + size)
        if ptr_is_null(entry):
            raise MemoryError()
        try:
            store_i64(entry, _ENTRY, 0)
            status = function(key, entry, entry + _ENTRY + 8, size, entry + _ENTRY)
            if status == 0 and load_i64(entry, _ENTRY) != 0:
                return convert(entry)
        finally:
            free(entry)
        if status != _ERANGE or size > 1 << 24:
            # A failure of the service reads as an absent entry, as in CPython.
            return None
        size *= 2


def user_by_id(number):
    return _look_up(lambda key, entry, buffer, size, found: _getpwuid_r(
        key & 0xFFFFFFFF, entry, buffer, size, found), number, _user)


def user_by_name(name):
    return _look_up(lambda key, entry, buffer, size, found: _getpwnam_r(
        _k.bytes_address(key), entry, buffer, size, found), name, _user)


def group_by_id(number):
    return _look_up(lambda key, entry, buffer, size, found: _getgrgid_r(
        key & 0xFFFFFFFF, entry, buffer, size, found), number, _group)


def group_by_name(name):
    return _look_up(lambda key, entry, buffer, size, found: _getgrnam_r(
        _k.bytes_address(key), entry, buffer, size, found), name, _group)


def users():
    entries = []
    with _listing:
        _setpwent()
        try:
            while True:
                entry = _getpwent()
                if ptr_is_null(entry):
                    return entries
                entries.append(_user(entry))
        finally:
            _endpwent()


def groups():
    entries = []
    with _listing:
        _setgrent()
        try:
            while True:
                entry = _getgrent()
                if ptr_is_null(entry):
                    return entries
                entries.append(_group(entry))
        finally:
            _endgrent()
