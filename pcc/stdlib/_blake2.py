"""CPython's ``_blake2``: BLAKE2b and BLAKE2s with keys and tree parameters."""

from _hash_blocks import (
    Algorithm as _Algorithm, BLAKE2B as _BLAKE2B, BLAKE2S as _BLAKE2S, Hash as _Hash, MISSING as _MISSING,
    constructor_data as _constructor_data, octets as _octets,
)

_GIL_MINSIZE = 2048
BLAKE2B_MAX_DIGEST_SIZE = 64
BLAKE2B_MAX_KEY_SIZE = 64
BLAKE2B_PERSON_SIZE = 16
BLAKE2B_SALT_SIZE = 16
BLAKE2S_MAX_DIGEST_SIZE = 32
BLAKE2S_MAX_KEY_SIZE = 32
BLAKE2S_PERSON_SIZE = 8
BLAKE2S_SALT_SIZE = 8
_IV_B = (0x6A09E667F3BCC908, 0xBB67AE8584CAA73B, 0x3C6EF372FE94F82B, 0xA54FF53A5F1D36F1,
         0x510E527FADE682D1, 0x9B05688C2B3E6C1F, 0x1F83D9ABFB41BD6B, 0x5BE0CD19137E2179)


def _in_range(name, value, low, high):
    value = value.__index__()
    if not low <= value <= high:
        raise ValueError("'" + name + "' must be between " + str(low) + " and " + str(high))
    return value


def _unsigned(value, bits, c_type):
    value = value.__index__()
    if value < 0:
        raise ValueError("value must be positive") if bits == 64 else OverflowError(
            "can't convert negative int to unsigned")
    if value >> 64:
        raise OverflowError("Python int too large for C " + c_type)
    return value


class _Blake2(_Hash):
    __slots__ = ("_last_node",)

    def _configure(self, wide, data, digest_size, key, salt, person, fanout, depth, leaf_size,
                   node_offset, node_depth, inner_size, last_node):
        name = "blake2b" if wide else "blake2s"
        word = 8 if wide else 4
        most = 8 * word
        digest_size = digest_size.__index__()
        if not 1 <= digest_size <= most:
            raise ValueError("digest_size for " + name + " must be between 1 and " + str(most)
                             + " bytes, got " + str(digest_size))
        salt = _octets(salt)
        if len(salt) > 2 * word:
            raise ValueError("maximum salt length is " + str(2 * word) + " bytes, got " + str(len(salt)))
        person = _octets(person)
        if len(person) > 2 * word:
            raise ValueError("maximum person length is " + str(2 * word) + " bytes, got " + str(len(person)))
        fanout = _in_range("fanout", fanout, 0, 255)
        depth = _in_range("depth", depth, 1, 255)
        if leaf_size > 0xFFFFFFFF:
            raise OverflowError("'leaf_size' is too large")
        if node_offset > (0xFFFFFFFFFFFFFFFF if wide else 0xFFFFFFFFFFFF):
            raise OverflowError("Python int too large for C unsigned long long" if node_offset >> 64
                                else "'node_offset' is too large")
        node_depth = _in_range("node_depth", node_depth, 0, 255)
        inner_size = _in_range("inner_size", inner_size, 0, most)
        key = _octets(key)
        if len(key) > most:
            raise ValueError("maximum key length is " + str(most) + " bytes, got " + str(len(key)))
        # RFC 7693 section 2.5 and the BLAKE2 paper's tree parameters.
        block = bytes([digest_size, len(key), fanout, depth]) + leaf_size.to_bytes(4, "little")
        block += node_offset.to_bytes(8 if wide else 6, "little") + bytes([node_depth, inner_size])
        if wide:
            block += bytes(14)
        block += salt + bytes(2 * word - len(salt)) + person + bytes(2 * word - len(person))
        state = b""
        for index in range(8):
            value = int.from_bytes(block[index * word:(index + 1) * word], "little")
            start = _IV_B[index] if wide else _IV_B[index] >> 32
            state += (start ^ value).to_bytes(word, "little")
        self._last_node = bool(last_node)
        self._start(_Algorithm(name, _BLAKE2B if wide else _BLAKE2S, 16 * word, digest_size,
                               state + bytes(4 * word)), b"")
        if key:
            self._absorb(key + bytes(16 * word - len(key)))
        if data:
            self._absorb(data)
        return self

    def _finalised(self):
        """The state with the flags of the last block set."""
        word = 8 if self._algorithm.kind == _BLAKE2B else 4
        return (self._state[:10 * word] + b"\xff" * word
                + (b"\xff" if self._last_node else b"\0") * word)

    def copy(self):
        """Return a copy of the hash object."""
        other = _Hash.copy(self)
        other._last_node = self._last_node
        return other


class blake2b(_Blake2):
    """Return a new BLAKE2b hash object."""

    __slots__ = ()
    MAX_DIGEST_SIZE = BLAKE2B_MAX_DIGEST_SIZE
    MAX_KEY_SIZE = BLAKE2B_MAX_KEY_SIZE
    PERSON_SIZE = BLAKE2B_PERSON_SIZE
    SALT_SIZE = BLAKE2B_SALT_SIZE

    def __new__(cls, data=_MISSING, *, digest_size=BLAKE2B_MAX_DIGEST_SIZE, key=b"", salt=b"", person=b"",
                fanout=1, depth=1, leaf_size=0, node_offset=0, node_depth=0, inner_size=0,
                last_node=False, usedforsecurity=True, string=_MISSING):
        return object.__new__(cls)._configure(
            True, _constructor_data(data, string), digest_size, key, salt, person, fanout, depth,
            leaf_size, node_offset, node_depth, inner_size, last_node)


class blake2s(_Blake2):
    """Return a new BLAKE2s hash object."""

    __slots__ = ()
    MAX_DIGEST_SIZE = BLAKE2S_MAX_DIGEST_SIZE
    MAX_KEY_SIZE = BLAKE2S_MAX_KEY_SIZE
    PERSON_SIZE = BLAKE2S_PERSON_SIZE
    SALT_SIZE = BLAKE2S_SALT_SIZE

    def __new__(cls, data=_MISSING, *, digest_size=BLAKE2S_MAX_DIGEST_SIZE, key=b"", salt=b"", person=b"",
                fanout=1, depth=1, leaf_size=0, node_offset=0, node_depth=0, inner_size=0,
                last_node=False, usedforsecurity=True, string=_MISSING):
        return object.__new__(cls)._configure(
            False, _constructor_data(data, string), digest_size, key, salt, person, fanout, depth,
            leaf_size, node_offset, node_depth, inner_size, last_node)
