"""CPython's ``_md5`` over the runtime's MD5."""

from _hash_blocks import Hash as _Hash, MISSING as _MISSING, start as _start

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_GIL_MINSIZE = 2048


class MD5Type(_Hash):
    __slots__ = ()


def md5(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new MD5 hash object; optionally initialized with a string."""
    return _start(MD5Type, "md5", data, string)
