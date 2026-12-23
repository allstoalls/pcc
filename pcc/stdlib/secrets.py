"""pcc-native ``secrets``: random values fit for passwords, tokens and keys.

Every value comes from the operating system through ``random.SystemRandom``.
"""
import base64

from hmac import compare_digest
from random import SystemRandom

__all__ = ["choice", "randbelow", "randbits", "SystemRandom",
           "token_bytes", "token_hex", "token_urlsafe", "compare_digest"]

DEFAULT_ENTROPY = 32  # bytes of a token when the caller names no size

_source = SystemRandom()
randbits = _source.getrandbits
choice = _source.choice


def randbelow(exclusive_upper_bound):
    """A random int in the range [0, exclusive_upper_bound)."""
    if exclusive_upper_bound <= 0:
        raise ValueError("Upper bound must be positive.")
    return _source._randbelow(exclusive_upper_bound)


def token_bytes(nbytes=None):
    """A random bytes object of nbytes bytes."""
    if nbytes is None:
        nbytes = DEFAULT_ENTROPY
    return _source.randbytes(nbytes)


def token_hex(nbytes=None):
    """Random text of two hexadecimal digits for each of nbytes bytes."""
    return token_bytes(nbytes).hex()


def token_urlsafe(nbytes=None):
    """Random URL-safe text that carries nbytes bytes in Base64."""
    return base64.urlsafe_b64encode(token_bytes(nbytes)).rstrip(b"=").decode("ascii")
