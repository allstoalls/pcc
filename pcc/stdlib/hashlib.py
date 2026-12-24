"""pcc.stdlib.hashlib - secure hash and message digest algorithms.

The functions, names and errors of CPython's ``hashlib``. CPython picks each
constructor at run time and writes stand-ins for missing ones with ``exec``;
here every algorithm exists, so the names are bound directly, and a program
that hashes does not link an evaluator.
"""

from _blake2 import blake2b, blake2s
from _hashlib import (
    new as _new, openssl_md5 as md5, openssl_sha1 as sha1, openssl_sha224 as sha224,
    openssl_sha256 as sha256, openssl_sha384 as sha384, openssl_sha512 as sha512,
    openssl_sha3_224 as sha3_224, openssl_sha3_256 as sha3_256, openssl_sha3_384 as sha3_384,
    openssl_sha3_512 as sha3_512, openssl_shake_128 as shake_128, openssl_shake_256 as shake_256,
    pbkdf2_hmac, scrypt,
)
from _hashlib import openssl_md_meth_names as _names

_always_supported = ('md5', 'sha1', 'sha224', 'sha256', 'sha384', 'sha512',
                     'blake2b', 'blake2s',
                     'sha3_224', 'sha3_256', 'sha3_384', 'sha3_512',
                     'shake_128', 'shake_256')

algorithms_guaranteed = set(_always_supported)
algorithms_available = set(_always_supported) | _names

__all__ = _always_supported + ('new', 'algorithms_guaranteed',
                               'algorithms_available', 'file_digest', 'pbkdf2_hmac', 'scrypt')


def new(name, *args, **kwargs):
    """new(name, data=b'') - Return a new hashing object using the named algorithm;
    optionally initialized with data (which must be a bytes-like object).
    """
    if name == 'blake2b':
        return blake2b(*args, **kwargs)
    if name == 'blake2s':
        return blake2s(*args, **kwargs)
    try:
        return _new(name, *args, **kwargs)
    except ValueError:
        # CPython's error for a name that neither OpenSSL nor its own modules know.
        raise ValueError(f'unsupported hash algorithm {name}')


def file_digest(fileobj, digest, /, *, _bufsize=2**18):
    """Hash the contents of a file-like object. Returns a digest object.

    *fileobj* must be a file-like object opened for reading in binary mode.
    It accepts file objects from open(), io.BytesIO(), and SocketIO objects.
    The function may bypass Python's I/O and use the file descriptor *fileno*
    directly.

    *digest* must either be a hash algorithm name as a *str*, a hash
    constructor, or a callable that returns a hash object.
    """
    if isinstance(digest, str):
        digestobj = new(digest)
    else:
        digestobj = digest()

    if hasattr(fileobj, "getbuffer"):
        # io.BytesIO object, use zero-copy buffer
        with fileobj.getbuffer() as buf:
            digestobj.update(buf[fileobj.tell():])
        return digestobj

    # Only binary files implement readinto().
    if not (
        hasattr(fileobj, "readinto")
        and hasattr(fileobj, "readable")
        and fileobj.readable()
    ):
        raise ValueError(
            f"'{fileobj!r}' is not a file-like object in binary reading mode."
        )

    buf = bytearray(_bufsize)  # Reusable buffer to reduce allocations.
    view = memoryview(buf)
    while True:
        size = fileobj.readinto(buf)
        if size is None:
            raise BlockingIOError("I/O operation would block.")
        if size == 0:
            break  # EOF
        digestobj.update(view[:size])

    return digestobj
