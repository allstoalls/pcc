"""CPython's C version of ``ZoneInfo`` (Modules/_zoneinfo.c).

The class is the one of ``zoneinfo._zoneinfo``, which reads the same files and
answers the same questions. C writes its texts a little differently.
"""
from __future__ import annotations

from zoneinfo._zoneinfo import ZoneInfo

__all__ = ["ZoneInfo"]


def _type_name(zone):
    cls = type(zone)
    if cls.__module__ in ("builtins", "__main__"):
        return cls.__qualname__
    return f"{cls.__module__}.{cls.__qualname__}"


def __repr__(self):
    if self._key is not None:
        return f"{_type_name(self)}(key={self._key!r})"
    return f"{_type_name(self)}.from_file({self._file_repr})"


def _file_reduce(self):
    from pickle import PicklingError

    raise PicklingError("Cannot pickle a ZoneInfo file from a file stream.")


ZoneInfo.__repr__ = __repr__
ZoneInfo._file_reduce = _file_reduce
