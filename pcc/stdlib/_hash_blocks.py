"""The algorithms behind ``_md5``, ``_sha1``, ``_sha2``, ``_sha3``, ``_blake2``
and ``_hashlib``, over the runtime's block compression. Private to pcc.

A hash object keeps an immutable state, the bytes of an unfinished block and
the total length. MD5 and the SHA-256 family keep all three in one native
snapshot instead.
"""
from __future__ import annotations

from pcc.extern import c_int64, c_obj, extern

_linked_module = extern("pcc_linked_module", (c_obj,), c_obj)
_blocks = extern("py_hash_blocks", (c_int64, c_obj, c_obj, c_int64), c_obj)
_sha256_new = extern("py_sha256_state_new", (), c_obj)
_sha256_update = extern("py_sha256_state_update", (c_obj, c_obj), c_obj)
_sha256_digest = extern("py_sha256_state_digest", (c_obj,), c_obj)
_iterate = extern("py_hash_hmac_iterations", (c_int64, c_obj, c_obj, c_obj, c_int64), c_obj)
_mix = extern("py_hash_scrypt_mix", (c_obj, c_int64, c_int64), c_obj)
_md5_new = extern("py_md5_state_new", (), c_obj)
_md5_update = extern("py_md5_state_update", (c_obj, c_obj), c_obj)
_md5_digest = extern("py_md5_state_digest", (c_obj,), c_obj)

SHA1: int = 1
SHA512: int = 2
KECCAK: int = 3
BLAKE2B: int = 4
BLAKE2S: int = 5
SHA256: int = 6
MD5: int = 7


def _words(size, *values):
    return b"".join([value.to_bytes(size, "little") for value in values])


_START_SHA224 = _words(4, 0xC1059ED8, 0x367CD507, 0x3070DD17, 0xF70E5939,
                       0xFFC00B31, 0x68581511, 0x64F98FA7, 0xBEFA4FA4)


class Algorithm:
    __slots__ = ("name", "kind", "block_size", "digest_size", "start", "suffix")

    def __init__(self, name, kind, block_size, digest_size, start, suffix=0):
        self.name = name
        self.kind = kind
        self.block_size = block_size
        self.digest_size = digest_size
        self.start = start
        self.suffix = suffix


def _native_start(name):
    start = _md5_new() if name == "md5" else _sha256_new()
    return _START_SHA224 + start[32:] if name == "sha224" else start


ALGORITHMS = {
    "md5": Algorithm("md5", MD5, 64, 16, _native_start("md5")),
    "sha1": Algorithm("sha1", SHA1, 64, 20, _words(
        4, 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0)),
    "sha224": Algorithm("sha224", SHA256, 64, 28, _native_start("sha224")),
    "sha256": Algorithm("sha256", SHA256, 64, 32, _native_start("sha256")),
    "sha384": Algorithm("sha384", SHA512, 128, 48, _words(
        8, 0xCBBB9D5DC1059ED8, 0x629A292A367CD507, 0x9159015A3070DD17, 0x152FECD8F70E5939,
        0x67332667FFC00B31, 0x8EB44A8768581511, 0xDB0C2E0D64F98FA7, 0x47B5481DBEFA4FA4)),
    "sha512": Algorithm("sha512", SHA512, 128, 64, _words(
        8, 0x6A09E667F3BCC908, 0xBB67AE8584CAA73B, 0x3C6EF372FE94F82B, 0xA54FF53A5F1D36F1,
        0x510E527FADE682D1, 0x9B05688C2B3E6C1F, 0x1F83D9ABFB41BD6B, 0x5BE0CD19137E2179)),
    "sha512_224": Algorithm("sha512_224", SHA512, 128, 28, _words(
        8, 0x8C3D37C819544DA2, 0x73E1996689DCD4D6, 0x1DFAB7AE32FF9C82, 0x679DD514582F9FCF,
        0x0F6D2B697BD44DA8, 0x77E36F7304C48942, 0x3F9D85A86A1D36C8, 0x1112E6AD91D692A1)),
    "sha512_256": Algorithm("sha512_256", SHA512, 128, 32, _words(
        8, 0x22312194FC2BF72C, 0x9F555FA3C84C64C2, 0x2393B86B6F53B151, 0x963877195940EABD,
        0x96283EE2A88EFFE3, 0xBE5E1E2553863992, 0x2B0199FC2C85B8AA, 0x0EB72DDC81C52CA2)),
    "sha3_224": Algorithm("sha3_224", KECCAK, 144, 28, bytes(200), 6),
    "sha3_256": Algorithm("sha3_256", KECCAK, 136, 32, bytes(200), 6),
    "sha3_384": Algorithm("sha3_384", KECCAK, 104, 48, bytes(200), 6),
    "sha3_512": Algorithm("sha3_512", KECCAK, 72, 64, bytes(200), 6),
    "shake_128": Algorithm("shake_128", KECCAK, 168, 0, bytes(200), 31),
    "shake_256": Algorithm("shake_256", KECCAK, 136, 0, bytes(200), 31),
}


def octets(data):
    """The bytes of a hash function's argument."""
    if type(data) is bytes:
        return data
    if isinstance(data, str):
        raise TypeError("Strings must be encoded before hashing")
    try:
        view = memoryview(data)
    except TypeError as error:
        if str(error).startswith("memoryview: "):
            raise TypeError("object supporting the buffer API required") from None
        raise
    if view.ndim > 1:
        raise BufferError("Buffer must be single dimension")
    return view.tobytes()


# An argument not passed; None is one that is no buffer.
MISSING = object()


def constructor_data(data, string):
    """The one argument given as ``data`` or, still, as ``string``."""
    if string is MISSING:
        return b"" if data is MISSING else octets(data)
    if data is not MISSING:
        raise TypeError("'data' and 'string' are mutually exclusive and support for 'string' "
                        "keyword parameter is slated for removal in a future version.")
    warnings = _linked_module("warnings")
    if warnings is not None:
        warnings.warn("the 'string' keyword parameter is deprecated since Python 3.15 and slated "
                      "for removal in Python 3.19; use the 'data' keyword parameter or pass the data "
                      "to hash as a positional argument instead", DeprecationWarning, stacklevel=3)
    return octets(string)


class Hash:
    """The methods every hash object has."""

    __slots__ = ("_algorithm", "_state", "_tail", "_total")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '" + cls.__module__ + "." + cls.__qualname__ + "' instances")

    def _start(self, algorithm, data):
        self._algorithm = algorithm
        self._state = algorithm.start
        self._tail = b""
        self._total = 0
        if data:
            self._absorb(data)
        return self

    def _absorb(self, data):
        algorithm = self._algorithm
        kind: int = algorithm.kind
        if kind == SHA256:
            self._state = _sha256_update(self._state, data)
            return
        if kind == MD5:
            self._state = _md5_update(self._state, data)
            return
        self._total += len(data)
        if self._tail:
            data = self._tail + data
        block_size: int = algorithm.block_size
        size: int = len(data)
        whole: int = size - size % block_size
        if kind >= BLAKE2B and whole == size and whole > 0:
            # The last block needs its own flag, so one always waits.
            whole -= block_size
        if whole:
            self._state = _blocks(kind, self._state, data if whole == size else data[:whole],
                                  block_size if kind == KECCAK else 0)
            data = data[whole:]
        self._tail = data

    def _finish(self, length):
        algorithm = self._algorithm
        kind: int = algorithm.kind
        if kind == SHA256:
            return _sha256_digest(self._state)[:length]
        if kind == MD5:
            return _md5_digest(self._state)
        tail = self._tail
        block_size: int = algorithm.block_size
        if kind == KECCAK:
            last = bytearray(tail)
            last.append(algorithm.suffix)
            last += bytes(block_size - len(last))
            last[-1] |= 0x80
            state = _blocks(kind, self._state, bytes(last), block_size)
            out = state[:block_size]
            if length > block_size:
                parts = [out]
                left: int = length - block_size
                empty = bytes(block_size)
                while left > 0:
                    state = _blocks(kind, state, empty, block_size)
                    parts.append(state[:block_size])
                    left -= block_size
                out = b"".join(parts)
            return out[:length]
        if kind >= BLAKE2B:
            state = _blocks(kind, self._finalised(), tail + bytes(block_size - len(tail)), 1 + len(tail))
            return state[:length]
        word: int = 4 if kind == SHA1 else 8
        # One set bit, zeros, and the length in bits in the last two words.
        padding: int = (block_size - 1 - 2 * word - len(tail)) % block_size
        state = _blocks(kind, self._state,
                        tail + b"\x80" + bytes(padding) + (self._total * 8).to_bytes(2 * word, "big"), 0)
        return _swapped(state, word)[:length]

    def digest(self):
        """Return the digest value as a bytes object."""
        return self._finish(self._algorithm.digest_size)

    def hexdigest(self):
        """Return the digest value as a string of hexadecimal digits."""
        return self._finish(self._algorithm.digest_size).hex()

    def update(self, obj, /):
        """Update this hash object's state with the provided string."""
        data = octets(obj)
        if data:
            self._absorb(data)

    def copy(self):
        """Return a copy of the hash object."""
        other = object.__new__(type(self))
        other._algorithm = self._algorithm
        other._state = self._state
        other._tail = self._tail
        other._total = self._total
        return other

    @property
    def name(self):
        return self._algorithm.name

    @property
    def block_size(self):
        return self._algorithm.block_size

    @property
    def digest_size(self):
        return self._algorithm.digest_size


def _swapped(state, word):
    out = bytearray(state)
    out.reverse()
    return b"".join([bytes(out[start:start + word]) for start in range(len(out) - word, -1, -word)])


def requested_length(length):
    length = length.__index__()
    if length < 0:
        raise ValueError("length cannot be negative")
    if length >= 1 << 29:
        raise ValueError("length is too large")
    return length


def start(cls, name, data, string=MISSING):
    """A new object of the hash class ``cls`` for the algorithm ``name``."""
    return object.__new__(cls)._start(ALGORITHMS[name], constructor_data(data, string))


def hmac_iterations(inner, outer, value, count):
    """``value`` xored with the next ``count`` links of PBKDF2's chain, whose
    HMAC key ``inner`` and ``outer`` have absorbed."""
    algorithm = inner._algorithm
    kind: int = algorithm.kind
    if kind != KECCAK:
        return _iterate(kind, inner._state, outer._state, value, count) if count else value
    out = int.from_bytes(value)
    for _ in range(count):
        link = inner.copy()
        link._absorb(value)
        last = outer.copy()
        last._absorb(link.digest())
        value = last.digest()
        out ^= int.from_bytes(value)
    return out.to_bytes(len(value))


def scrypt_mix(block, n, r):
    """RFC 7914's scryptROMix."""
    result = _mix(block, n, r)
    if result is None:
        raise MemoryError()
    return result
