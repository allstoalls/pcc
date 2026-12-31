"""Base64 and CRC-32 of short and long data, in one line and in many."""

import binascii


# Every input repeats after eight rounds.
_BLOCKS = tuple(bytes((number * 7 + size) % 256 for number in range(size))
                for size in (1, 2, 16, 57, 100, 1023, 1024, 4096))
_TEXTS = tuple(binascii.b2a_base64(block, newline=False) for block in _BLOCKS)
_LINES = tuple(binascii.b2a_base64(block, wrapcol=76) for block in _BLOCKS)


def encode(count: int) -> int:
    total = 0
    for i in range(count):
        text = binascii.b2a_base64(_BLOCKS[i % 8])
        total += len(text) + text[-3]
    return total


def decode(count: int) -> int:
    total = 0
    for i in range(count):
        data = binascii.a2b_base64(_TEXTS[i % 8])
        total += len(data) + data[-1]
    return total


def decode_lines(count: int) -> int:
    total = 0
    for i in range(count):
        data = binascii.a2b_base64(_LINES[i % 8])
        total += len(data) + data[-1]
    return total


def checksum(count: int) -> int:
    total = 0
    for i in range(count):
        total += binascii.crc32(_BLOCKS[i % 8], i % 8) % 1000003
    return total


CASES = {
    "core.binary.base64-encode": (encode, 72704),
    "core.binary.base64-decode": (decode, 59256),
    "core.binary.base64-decode-lines": (decode_lines, 59256),
    "core.binary.crc32": (checksum, 38381616),
}
