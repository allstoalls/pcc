"""CPython's ``_sha1`` over the runtime's block compression."""

from _hash_blocks import Hash as _Hash, MISSING as _MISSING, start as _start

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_GIL_MINSIZE = 2048


class SHA1Type(_Hash):
    __slots__ = ()


def sha1(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new SHA1 hash object; optionally initialized with a string."""
    return _start(SHA1Type, "sha1", data, string)
