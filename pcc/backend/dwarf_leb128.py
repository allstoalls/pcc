"""DWARF variable-length integers (DWARF4 section 7.6).

The assembler's unwind tables and the compiler's debug records share them.
This module must not import the compiler: it would become part of every
standalone linker and assembler program.
"""
from __future__ import annotations

from . import BackendUnavailable


def _uleb(value: int) -> bytes:
    if value < 0:
        raise BackendUnavailable("negative DWARF unsigned value")
    data = []
    while True:
        byte = value & 127
        value >>= 7
        data.append(byte | (128 if value else 0))
        if not value:
            return bytes(data)


def _sleb(value: int) -> bytes:
    data = []
    while True:
        byte = value & 127
        value >>= 7
        done = (value == 0 and byte & 64 == 0) or (value == -1 and byte & 64 != 0)
        data.append(byte | (0 if done else 128))
        if done:
            return bytes(data)
