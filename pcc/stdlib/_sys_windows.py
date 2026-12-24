"""``sys.getwindowsversion``, which only Windows has."""

from __future__ import annotations

import sys as _sys

from pcc.extern import c_int, c_ptr, extern
from pcc.unsafe import (
    free as _free, load_i8 as _load_i8, load_i32 as _load_i32, malloc as _malloc, memset as _memset,
    ptr_is_null as _ptr_is_null, store_i32 as _store_i32,
)

# The version that Windows does not change for an older program's manifest.
_read_version = extern("RtlGetVersion", (c_ptr,), c_int)
_RECORD_SIZE = 284  # OSVERSIONINFOEXW


class _WindowsVersion(_sys._Info):
    """sys.getwindowsversion

Return info about the running version of Windows as a named tuple."""

    __slots__ = ()
    _names = ("major", "minor", "build", "platform", "service_pack")
    n_sequence_fields = 5
    n_fields = 10
    n_unnamed_fields = 0


_WindowsVersion.__name__ = _WindowsVersion.__qualname__ = "getwindowsversion"


def _word(record, offset):
    return (_load_i8(record, offset) & 255) | (_load_i8(record, offset + 1) & 255) << 8


def getwindowsversion():
    """Return info about the running version of Windows as a named tuple.

The members are named: major, minor, build, platform, service_pack,
service_pack_major, service_pack_minor, suite_mask, product_type and
platform_version. For backward compatibility, only the first 5 items
are available by indexing. All elements are numbers, except
service_pack and platform_type which are strings, and platform_version
which is a 3-tuple. Platform is always 2. Product_type may be 1 for a
workstation, 2 for a domain controller, 3 for a server.
Platform_version is a 3-tuple containing a version number that is
intended for identifying the OS rather than feature detection."""
    record = _malloc(_RECORD_SIZE)
    if _ptr_is_null(record):
        raise MemoryError()
    try:
        _memset(record, 0, _RECORD_SIZE)
        _store_i32(record, 0, _RECORD_SIZE)
        if _read_version(record) != 0:
            raise OSError("RtlGetVersion failed")
        numbers = (_load_i32(record, 4), _load_i32(record, 8), _load_i32(record, 12))
        pack = ""
        offset = 20
        while _word(record, offset) != 0 and offset < 276:
            pack += chr(_word(record, offset))
            offset += 2
        items = numbers + (_load_i32(record, 16), pack)
        # The attributes that are not items; a program sees one version.
        _WindowsVersion._hidden = {
            "service_pack_major": _word(record, 276), "service_pack_minor": _word(record, 278),
            "suite_mask": _word(record, 280), "product_type": _load_i8(record, 282) & 255,
            "platform_version": numbers,
        }
        return _WindowsVersion(items)
    finally:
        _free(record)
