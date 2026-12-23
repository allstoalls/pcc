"""pcc.stdlib._codecs - the functions that a pickle names in this module.

CPython writes bytes as ``_codecs.encode(text, "latin1")`` below pickle
protocol 3, so reading and writing those pickles needs the module by this
name. The codecs themselves are the ones of ``codecs``.
"""
from __future__ import annotations

import codecs


def encode(obj, encoding="utf-8", errors="strict"):
    return codecs.encode(obj, encoding, errors)


def decode(obj, encoding="utf-8", errors="strict"):
    return codecs.decode(obj, encoding, errors)


_ESCAPES = {
    ord("\\"): 0x5C, ord("'"): 0x27, ord('"'): 0x22, ord("b"): 8, ord("f"): 12,
    ord("t"): 9, ord("n"): 10, ord("r"): 13, ord("v"): 11, ord("a"): 7,
}


def _hex_digit(value):
    if 0x30 <= value <= 0x39:
        return value - 0x30
    if 0x61 <= value <= 0x66:
        return value - 0x57
    if 0x41 <= value <= 0x46:
        return value - 0x37
    return -1


def escape_decode(data, errors="strict"):
    """The bytes a bytes literal's text ``data`` stands for, and its length."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    out = bytearray()
    count = len(data)
    i = 0
    while i < count:
        value = data[i]
        i += 1
        if value != 0x5C:
            out.append(value)
            continue
        if i >= count:
            raise ValueError("Trailing \\ in string")
        value = data[i]
        i += 1
        if value == 0x0A:
            continue
        if value in _ESCAPES:
            out.append(_ESCAPES[value])
        elif 0x30 <= value <= 0x37:
            octal = value - 0x30
            digits = 1
            while digits < 3 and i < count and 0x30 <= data[i] <= 0x37:
                octal = octal * 8 + data[i] - 0x30
                i += 1
                digits += 1
            out.append(octal & 0xFF)
        elif value == 0x78:
            high = _hex_digit(data[i]) if i < count else -1
            low = _hex_digit(data[i + 1]) if i + 1 < count else -1
            if high >= 0 and low >= 0:
                out.append(high * 16 + low)
                i += 2
                continue
            if errors == "strict":
                raise ValueError(f"invalid \\x escape at position {i - 2}")
            if errors == "replace":
                out.append(0x3F)
            elif errors != "ignore":
                raise ValueError(f"decoding error; unknown error handling code: {errors}")
            if high >= 0:
                i += 1
        else:
            out.append(0x5C)
            out.append(value)
    return bytes(out), count
