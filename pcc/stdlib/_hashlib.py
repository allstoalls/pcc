"""CPython's ``_hashlib`` without OpenSSL: the same functions and types over
the runtime's block compression. ``openssl_md_meth_names`` lists what exists.
"""

from _hash_blocks import (
    ALGORITHMS as _ALGORITHMS, Hash as _Hash, MISSING as _MISSING, constructor_data as _constructor_data,
    hmac_iterations as _hmac_iterations, octets as _octets, requested_length as _requested_length,
    scrypt_mix as _scrypt_mix, start as _start,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_GIL_MINSIZE = 2048

openssl_md_meth_names = frozenset(_ALGORITHMS) | {"blake2b", "blake2s"}


class UnsupportedDigestmodError(ValueError):
    pass


class HASH(_Hash):
    """A hash is an object used to calculate a checksum of a string of information.

Methods:

update() -- updates the current digest with an additional string
digest() -- return the current digest value
hexdigest() -- return the current digest as a string of hexadecimal digits
copy() -- return a copy of the current hash object

Attributes:

name -- the hash algorithm being used by this object
digest_size -- number of bytes in this hashes output"""

    __slots__ = ()

    def __repr__(self):
        return ("<" + self.name + " _hashlib." + type(self).__name__ + " object @ "
                + hex(id(self)) + ">")


class HASHXOF(HASH):
    """A hash is an object used to calculate a checksum of a string of information.

Methods:

update() -- updates the current digest with an additional string
digest(length) -- return the current digest value
hexdigest(length) -- return the current digest as a string of hexadecimal digits
copy() -- return a copy of the current hash object

Attributes:

name -- the hash algorithm being used by this object
digest_size -- number of bytes in this hashes output"""

    __slots__ = ()

    def digest(self, length):
        """Return the digest value as a bytes object."""
        return self._finish(_requested_length(length))

    def hexdigest(self, length):
        """Return the digest value as a string of hexadecimal digits."""
        return self._finish(_requested_length(length)).hex()


def _unsupported(name):
    return UnsupportedDigestmodError(
        "[digital envelope routines] unsupported hash algorithm " + str(name))


def new(name, data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Return a new hash object using the named algorithm.

An optional string argument may be provided and will be
automatically hashed.

The MD5 and SHA1 algorithms are always supported."""
    if not isinstance(name, str):
        raise TypeError("new() argument 'name' must be str, not " + type(name).__name__)
    key = name.lower().replace("-", "_")
    if key not in _ALGORITHMS:
        key = "sha" + key[4:] if key.startswith("sha_") else key.replace("/", "_")
        if key not in _ALGORITHMS:
            raise _unsupported(name)
    return _start(HASHXOF if key.startswith("shake") else HASH, key, data, string)


def _bytes_argument(value):
    if isinstance(value, str):
        raise TypeError("a bytes-like object is required, not 'str'")
    try:
        return memoryview(value).tobytes()
    except TypeError as error:
        raise TypeError(str(error).removeprefix("memoryview: ")) from None


def _digest_name(digest):
    """The algorithm a ``digest`` argument stands for."""
    if isinstance(digest, str):
        name = digest.lower().replace("-", "_")
    else:
        name = _constructors.get(digest)
    if name is None or name not in _ALGORITHMS:
        raise _unsupported(digest)
    if name.startswith("shake"):
        raise _unsupported(digest)
    return name


def _padded_key(name, key):
    block_size = _ALGORITHMS[name].block_size
    if len(key) > block_size:
        key = _start(HASH, name, key).digest()
    return key + bytes(block_size - len(key))


_INNER = bytes([value ^ 0x36 for value in range(256)])
_OUTER = bytes([value ^ 0x5C for value in range(256)])


class HMAC:
    """The object used to calculate HMAC of a message.

Methods:

update() -- updates the current digest with an additional string
digest() -- return the current digest value
hexdigest() -- return the current digest as a string of hexadecimal digits
copy() -- return a copy of the current hash object

Attributes:

name -- the name, including the hash algorithm used by this object
digest_size -- number of bytes in digest() output
"""

    __slots__ = ("_inner", "_outer")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_hashlib.HMAC' instances")

    def update(self, msg):
        """Update the HMAC object with msg."""
        self._inner.update(msg)

    def digest(self):
        """Return the digest of the bytes passed to the update() method so far."""
        outer = self._outer.copy()
        outer.update(self._inner.digest())
        return outer.digest()

    def hexdigest(self):
        """Return hexadecimal digest of the bytes passed to the update() method so far.

This may be used to exchange the value safely in email or other non-binary
environments."""
        return self.digest().hex()

    def copy(self):
        """Return a copy ("clone") of the HMAC object."""
        other = object.__new__(HMAC)
        other._inner = self._inner.copy()
        other._outer = self._outer
        return other

    @property
    def name(self):
        return "hmac-" + self._inner.name.replace("_", "-")

    @property
    def block_size(self):
        return self._inner.block_size

    @property
    def digest_size(self):
        return self._inner.digest_size

    def __repr__(self):
        return "<" + self._inner.name.replace("_", "-") + " HMAC object @ " + hex(id(self)) + ">"


def hmac_new(key, msg=b"", digestmod=None):
    """Return a new hmac object."""
    if digestmod is None:
        raise TypeError("Missing required parameter 'digestmod'.")
    key = _bytes_argument(key)
    name = _digest_name(digestmod)
    padded = _padded_key(name, key)
    result = object.__new__(HMAC)
    result._inner = _start(HASH, name, padded.translate(_INNER))
    result._outer = _start(HASH, name, padded.translate(_OUTER))
    if msg is not None:
        result.update(msg)
    return result


def hmac_digest(key, msg, digest):
    """Single-shot HMAC."""
    return hmac_new(_bytes_argument(key), _bytes_argument(msg), digest).digest()


def pbkdf2_hmac(hash_name, password, salt, iterations, dklen=None):
    """Password based key derivation function 2 (PKCS #5 v2.0) with HMAC as pseudorandom function."""
    if not isinstance(hash_name, str):
        raise TypeError("pbkdf2_hmac() argument 'hash_name' must be str, not " + type(hash_name).__name__)
    password = _bytes_argument(password)
    salt = _bytes_argument(salt)
    iterations = iterations.__index__()
    name = _digest_name(hash_name)
    if iterations < 1:
        raise ValueError("iteration value must be greater than 0.")
    size = _ALGORITHMS[name].digest_size
    dklen = size if dklen is None else dklen.__index__()
    if dklen < 1:
        raise ValueError("key length must be greater than 0.")
    padded = _padded_key(name, password)
    inner = _start(HASH, name, padded.translate(_INNER))
    outer = _start(HASH, name, padded.translate(_OUTER))
    out = b""
    index = 1
    while len(out) < dklen:
        first = inner.copy()
        first.update(salt + index.to_bytes(4, "big"))
        last = outer.copy()
        last.update(first.digest())
        out += _hmac_iterations(inner, outer, last.digest(), iterations - 1)
        index += 1
    return out[:dklen]


def scrypt(password, *, salt, n, r, p, maxmem=0, dklen=64):
    """scrypt password-based key derivation function."""
    password = _bytes_argument(password)
    salt = _bytes_argument(salt)
    n = n.__index__()
    r = r.__index__()
    p = p.__index__()
    maxmem = maxmem.__index__()
    dklen = dklen.__index__()
    if n < 2 or n & (n - 1):
        raise ValueError("n must be a power of 2")
    if not 0 <= maxmem <= 2147483647:
        raise ValueError("maxmem must be positive and at most 2147483647")
    if not 1 <= dklen <= 2147483647:
        raise ValueError("dklen must be at least 1 and at most 2147483647")
    if r < 1 or p < 1 or r * p >= 1 << 30 or n >> min(16 * r, 64):
        raise ValueError("Invalid parameter combination for n, r, p, maxmem.")
    if 128 * r * (n + p + 2) > (maxmem or 32 * 1024 * 1024):
        raise ValueError("[digital envelope routines] memory limit exceeded")
    size = 128 * r
    mixed = pbkdf2_hmac("sha256", password, salt, 1, p * size)
    mixed = b"".join([_scrypt_mix(mixed[at:at + size], n, r) for at in range(0, p * size, size)])
    return pbkdf2_hmac("sha256", password, mixed, 1, dklen)


def get_fips_mode():
    """Determine the OpenSSL FIPS mode of operation: always 0, there is no such mode."""
    return 0


def compare_digest(a, b, /):
    """Return 'a == b'.

This function uses an approach designed to prevent
timing analysis, making it appropriate for cryptography.

a and b must both be of the same type: either str (ASCII only),
or any bytes-like object.

Note: If a and b are of different lengths, or if an error occurs,
a timing attack could theoretically reveal information about the
types and lengths of a and b--but not their values."""
    if isinstance(a, str) and isinstance(b, str):
        if not (a.isascii() and b.isascii()):
            raise TypeError("comparing strings with non-ASCII characters is not supported")
        a = a.encode("ascii")
        b = b.encode("ascii")
    else:
        for value in (a, b):
            if isinstance(value, (str, int)) or not hasattr(value, "__buffer__"):
                raise TypeError("a bytes-like object is required, not '" + type(value).__name__ + "'")
        a = memoryview(a).tobytes()
        b = memoryview(b).tobytes()
    difference: int = 0 if len(a) == len(b) else 1
    if difference:
        a = b
    for left, right in zip(a, b):
        difference |= left ^ right
    return difference == 0


def openssl_md5(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a md5 hash object; optionally initialized with a string"""
    return _start(HASH, "md5", data, string)


def openssl_sha1(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha1 hash object; optionally initialized with a string"""
    return _start(HASH, "sha1", data, string)


def openssl_sha224(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha224 hash object; optionally initialized with a string"""
    return _start(HASH, "sha224", data, string)


def openssl_sha256(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha256 hash object; optionally initialized with a string"""
    return _start(HASH, "sha256", data, string)


def openssl_sha384(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha384 hash object; optionally initialized with a string"""
    return _start(HASH, "sha384", data, string)


def openssl_sha512(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha512 hash object; optionally initialized with a string"""
    return _start(HASH, "sha512", data, string)


def openssl_sha3_224(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha3-224 hash object; optionally initialized with a string"""
    return _start(HASH, "sha3_224", data, string)


def openssl_sha3_256(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha3-256 hash object; optionally initialized with a string"""
    return _start(HASH, "sha3_256", data, string)


def openssl_sha3_384(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha3-384 hash object; optionally initialized with a string"""
    return _start(HASH, "sha3_384", data, string)


def openssl_sha3_512(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a sha3-512 hash object; optionally initialized with a string"""
    return _start(HASH, "sha3_512", data, string)


def openssl_shake_128(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a shake-128 variable hash object; optionally initialized with a string"""
    return _start(HASHXOF, "shake_128", data, string)


def openssl_shake_256(data=_MISSING, *, usedforsecurity=True, string=_MISSING):
    """Returns a shake-256 variable hash object; optionally initialized with a string"""
    return _start(HASHXOF, "shake_256", data, string)


_constructors = {
    openssl_md5: "md5",
    openssl_sha1: "sha1",
    openssl_sha224: "sha224",
    openssl_sha256: "sha256",
    openssl_sha384: "sha384",
    openssl_sha512: "sha512",
    openssl_sha3_224: "sha3_224",
    openssl_sha3_256: "sha3_256",
    openssl_sha3_384: "sha3_384",
    openssl_sha3_512: "sha3_512",
    openssl_shake_128: "shake_128",
    openssl_shake_256: "shake_256",
}
