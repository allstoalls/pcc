"""CPython's ``_sha2``: SHA-224, SHA-256, SHA-384 and SHA-512."""

from _hash_blocks import Hash as _Hash, MISSING as _MISSING, start as _start

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_GIL_MINSIZE = 2048


class SHA224Type(_Hash):
    __slots__ = ()


class SHA256Type(_Hash):
    __slots__ = ()


class SHA384Type(_Hash):
    __slots__ = ()


class SHA512Type(_Hash):
    __slots__ = ()


def sha224(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new SHA-224 hash object; optionally initialized with a string."""
    return _start(SHA224Type, "sha224", data, string)


def sha256(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new SHA-256 hash object; optionally initialized with a string."""
    return _start(SHA256Type, "sha256", data, string)


def sha384(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new SHA-384 hash object; optionally initialized with a string."""
    return _start(SHA384Type, "sha384", data, string)


def sha512(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new SHA-512 hash object; optionally initialized with a string."""
    return _start(SHA512Type, "sha512", data, string)
