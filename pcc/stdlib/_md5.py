"""CPython's ``_md5`` over the runtime's MD5."""

from _hash_blocks import Hash as _Hash, start as _start

_GIL_MINSIZE = 2048


class MD5Type(_Hash):
    __slots__ = ()


def md5(data=None, *, usedforsecurity=True, string=None):
    """Return a new MD5 hash object; optionally initialized with a string."""
    return _start(MD5Type, "md5", data, string)
