"""Bounded, deterministic compact header transport for indexed diagnostics.

The codec depends only on owned Python bytes and integer operations; ordinary
compiler PIDX sidecars do not use it. Literal runs are at most 128 bytes and
backreferences copy at most 131 bytes from the previous 64 KiB. The caller
supplies the independently bounded decoded extent before any output grows.
"""
from __future__ import annotations

_WINDOW = 65535
_TABLE_SIZE = 65536


def _key(data: bytes, index: int) -> int:
    # 16-bit hash of four bytes; every candidate is independently compared.
    return ((data[index] << 8 | data[index + 1]) ^
            ((data[index + 2] << 8 | data[index + 3]) * 251)) & 65535


def pack_indexed_header(data: bytes) -> bytes:
    """Greedy bounded-window packing; exact, without external compression."""
    size = len(data)
    # Every match consumes >=5 bytes and writes three, covering the extra
    # literal tag introduced by a split. All-literal encoding is the maximum.
    # The native bytearray has no spare capacity: appending per byte would
    # copy the entire prefix, so own one bounded output buffer instead.
    out = bytearray(size + (size + 127) // 128)
    written = 0
    latest = [-1] * _TABLE_SIZE
    position = 0
    literal = 0
    while position + 4 <= size:
        key = _key(data, position)
        previous = latest[key]
        latest[key] = position
        distance = position - previous
        matched = 0
        if previous >= 0 and distance <= _WINDOW:
            limit = min(size - position, 131)
            while matched < limit and data[previous + matched] == data[position + matched]:
                matched += 1
        if matched >= 5:
            while literal < position:
                literal_size = min(position - literal, 128)
                out[written] = literal_size - 1
                written += 1
                literal_end = literal + literal_size
                while literal < literal_end:
                    out[written] = data[literal]
                    written += 1
                    literal += 1
            out[written] = 128 + matched - 4
            out[written + 1] = distance & 255
            out[written + 2] = distance >> 8
            written += 3
            position += matched
            literal = position
        else:
            position += 1
    while literal < size:
        literal_size = min(size - literal, 128)
        out[written] = literal_size - 1
        written += 1
        literal_end = literal + literal_size
        while literal < literal_end:
            out[written] = data[literal]
            written += 1
            literal += 1
    return bytes(out[:written])


def unpack_indexed_header(data: bytes, expected_size: int, maximum_size: int) -> bytes:
    """Expand exactly the declared, independently bounded byte extent."""
    if expected_size < 0 or expected_size > maximum_size:
        raise ValueError("packed indexed header decoded extent exceeds limit")
    out = bytearray(expected_size)
    written = 0
    offset = 0
    while offset < len(data):
        token = data[offset]
        offset += 1
        if token < 128:
            count = token + 1
            if count > len(data) - offset or count > expected_size - written:
                raise ValueError("invalid packed indexed header literal extent")
            end = offset + count
            while offset < end:
                out[written] = data[offset]
                written += 1
                offset += 1
        else:
            count = token - 128 + 4
            if len(data) - offset < 2 or count > expected_size - written:
                raise ValueError("invalid packed indexed header copy extent")
            distance = data[offset] | (data[offset + 1] << 8)
            offset += 2
            if distance == 0 or distance > written:
                raise ValueError("invalid packed indexed header copy distance")
            while count > 0:
                out[written] = out[written - distance]
                written += 1
                count -= 1
    if written != expected_size:
        raise ValueError("packed indexed header decoded extent differs")
    return bytes(out)
