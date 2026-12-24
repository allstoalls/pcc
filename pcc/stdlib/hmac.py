"""pcc.stdlib.hmac - HMAC (RFC 2104) over pcc's hashlib constructors."""
from __future__ import annotations

import hashlib


digest_size = None


def _as_bytes(data):
    if data is None:
        return b""
    if isinstance(data, bytes):
        return data
    if isinstance(data, bytearray):
        return bytes(data)
    if isinstance(data, str):
        return data.encode()
    return bytes(data)


def _select_blocksize(obj, default):
    if hasattr(obj, "block_size"):
        blocksize = obj.block_size
        if blocksize >= 16:
            return blocksize
        text = (f"block_size of {blocksize} seems too small; "
                f"using our default of {default}.")
    else:
        text = ("No block_size attribute on given digest object; "
                f"Assuming {default}.")
    import warnings

    warnings.warn(text, RuntimeWarning, stacklevel=3)
    return default


def _hash_factory(digestmod):
    """Return a callable ``factory(data=b"")`` for ``digestmod``.

    Like CPython, ``digestmod`` is required and may be a hashlib name, a
    constructor such as ``hashlib.sha256``, or a module exposing ``new``.
    """
    if digestmod is None:
        raise TypeError("Missing required parameter 'digestmod'.")
    if isinstance(digestmod, str):
        name = digestmod

        def by_name(data=b""):
            return hashlib.new(name, data)

        return by_name
    if callable(digestmod):
        return digestmod
    return digestmod.new


class HMAC:
    blocksize = 64  # 512-bit HMAC; can be changed in subclasses.

    def __init__(self, key, msg=None, digestmod=None):
        if not isinstance(key, (bytes, bytearray)):
            raise TypeError("key: expected bytes or bytearray, "
                            f"but got {type(key).__name__!r}")
        self._factory = _hash_factory(digestmod)
        self._inner = self._factory()
        self.digest_size = self._inner.digest_size
        self.block_size = _select_blocksize(self._inner, self.blocksize)
        key_b = bytes(key)
        if len(key_b) > self.block_size:
            key_b = self._factory(key_b).digest()
        if len(key_b) < self.block_size:
            key_b = key_b + (b"\x00" * (self.block_size - len(key_b)))
        ipad = bytearray()
        opad = bytearray()
        i = 0
        while i < len(key_b):
            b = key_b[i]
            ipad.append(b ^ 0x36)
            opad.append(b ^ 0x5C)
            i += 1
        self._inner.update(bytes(ipad))
        self._outer_key = bytes(opad)
        if msg is not None:
            self.update(msg)

    @property
    def name(self):
        return "hmac-" + self._inner.name

    def update(self, msg):
        self._inner.update(_as_bytes(msg))

    def copy(self):
        other = HMAC.__new__(HMAC)
        other._factory = self._factory
        other._inner = self._inner.copy()
        other.digest_size = self.digest_size
        other.block_size = self.block_size
        other._outer_key = self._outer_key
        return other

    def digest(self):
        outer = self._factory(self._outer_key)
        outer.update(self._inner.digest())
        return outer.digest()

    def hexdigest(self):
        return "".join(f"{b:02x}" for b in self.digest())


def new(key, msg=None, digestmod=None):
    return HMAC(key, msg, digestmod)


def digest(key, msg, digest):
    # Unlike new(), this takes any bytes-like key.
    if isinstance(key, memoryview):
        key = bytes(key)
    elif not isinstance(key, (bytes, bytearray)):
        raise TypeError(f"a bytes-like object is required, not {type(key).__name__!r}")
    return HMAC(key, msg, digest).digest()


def compare_digest(a, b):
    """Compare without an early exit on the first differing byte."""
    if isinstance(a, str) or isinstance(b, str):
        if not (isinstance(a, str) and isinstance(b, str)):
            raise TypeError(
                "unsupported operand types(s) or combination of types: "
                f"'{type(a).__name__}' and '{type(b).__name__}'")
        try:
            left = a.encode("ascii")
            right = b.encode("ascii")
        except UnicodeEncodeError:
            raise TypeError("comparing strings with non-ASCII characters is not supported")
    else:
        left = bytes(a)
        right = bytes(b)
    result = 0
    if len(left) != len(right):
        # Still walk ``right`` so the time depends only on its length.
        left = right
        result = 1
    i = 0
    while i < len(right):
        result |= left[i] ^ right[i]
        i += 1
    return result == 0
