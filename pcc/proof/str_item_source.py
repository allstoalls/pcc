"""Where the runtime finds a character of a text, by its number and by its byte.

Written by ``python -m pcc.proof.extract_str_item``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Int


def normalise_index(i: Int, cp_len: Int) -> Int:
    """``_normalise_index``."""
    return (-1 if (((i + cp_len) if i < 0 else i) < 0 or cp_len <= ((i + cp_len) if i < 0 else i)) else ((i + cp_len) if i < 0 else i))


def byte_offset(cp_idx: Int, byte_len: Int, cp_len: Int, skipped: Int) -> Int:
    """``_utf8_byte_offset_for_codepoint``."""
    return (0 if cp_idx <= 0 else (byte_len if cp_len <= cp_idx else (cp_idx if cp_len == byte_len else skipped)))


def width(byte_off: Int, byte_len: Int, byte: Int, wide: Int) -> Int:
    """``_utf8_codepoint_byte_len``."""
    return (0 if byte_off < 0 else (0 if byte_len <= byte_off else (1 if byte < 128 else wide)))
