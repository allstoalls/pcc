"""CPython's ``_sha3``: the fixed-length SHA-3 functions and SHAKE."""

from _hash_blocks import (
    Hash as _Hash, MISSING as _MISSING, requested_length as _requested_length, start as _start,
)

_GIL_MINSIZE = 2048
implementation = "HACL"


class _Sponge(_Hash):
    __slots__ = ()

    @property
    def _capacity_bits(self):
        return 1600 - 8 * self._algorithm.block_size

    @property
    def _rate_bits(self):
        return 8 * self._algorithm.block_size

    @property
    def _suffix(self):
        return bytes([self._algorithm.suffix])


class sha3_224(_Sponge):
    """sha3_224([data], *, usedforsecurity=True) -> SHA3 object

Return a new SHA3 hash object with a hashbit length of 28 bytes."""

    __slots__ = ()

    def __new__(cls, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
        return _start(cls, "sha3_224", data, string)


class sha3_256(_Sponge):
    """sha3_256([data], *, usedforsecurity=True) -> SHA3 object

Return a new SHA3 hash object with a hashbit length of 32 bytes."""

    __slots__ = ()

    def __new__(cls, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
        return _start(cls, "sha3_256", data, string)


class sha3_384(_Sponge):
    """sha3_384([data], *, usedforsecurity=True) -> SHA3 object

Return a new SHA3 hash object with a hashbit length of 48 bytes."""

    __slots__ = ()

    def __new__(cls, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
        return _start(cls, "sha3_384", data, string)


class sha3_512(_Sponge):
    """sha3_512([data], *, usedforsecurity=True) -> SHA3 object

Return a new SHA3 hash object with a hashbit length of 64 bytes."""

    __slots__ = ()

    def __new__(cls, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
        return _start(cls, "sha3_512", data, string)


class shake_128(_Sponge):
    """shake_128([data], *, usedforsecurity=True) -> SHAKE object

Return a new SHAKE hash object."""

    __slots__ = ()

    def __new__(cls, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
        return _start(cls, "shake_128", data, string)

    def digest(self, length):
        """Return the digest value as a bytes object."""
        return self._finish(_requested_length(length))

    def hexdigest(self, length):
        """Return the digest value as a string of hexadecimal digits."""
        return self._finish(_requested_length(length)).hex()


class shake_256(_Sponge):
    """shake_256([data], *, usedforsecurity=True) -> SHAKE object

Return a new SHAKE hash object."""

    __slots__ = ()

    def __new__(cls, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
        return _start(cls, "shake_256", data, string)

    def digest(self, length):
        """Return the digest value as a bytes object."""
        return self._finish(_requested_length(length))

    def hexdigest(self, length):
        """Return the digest value as a string of hexadecimal digits."""
        return self._finish(_requested_length(length)).hex()
