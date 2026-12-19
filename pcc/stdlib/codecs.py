"""pcc-owned subset of :mod:`codecs` used by Python build tools.

Meson's parser needs the UTF BOM constants plus ``unicode_escape``
encode/decode.  Keeping that surface here prevents the recursive stdlib walker
from selecting CPython's large registry-based ``codecs.py``.  Unknown codecs
fail explicitly; this module does not pretend to provide CPython's full codec
registry.
"""

from __future__ import annotations


BOM_UTF8 = b"\xef\xbb\xbf"
BOM_UTF16_LE = b"\xff\xfe"
BOM_UTF16_BE = b"\xfe\xff"
BOM_UTF32_LE = b"\xff\xfe\x00\x00"
BOM_UTF32_BE = b"\x00\x00\xfe\xff"

# pcc's current native targets are little-endian.  These aliases match
# CPython on every target pcc currently supports.
BOM_LE = BOM_UTF16_LE
BOM_BE = BOM_UTF16_BE
BOM_UTF16 = BOM_UTF16_LE
BOM_UTF32 = BOM_UTF32_LE
BOM = BOM_UTF16


def _encoding_key(encoding: str) -> str:
    # As in encodings.normalize_encoding, punctuation separates runs.
    # Removing spaces would alias an invalid "ut f8" to a cached UTF-8.
    if not isinstance(encoding, str):
        raise TypeError("lookup() argument must be str")
    parts = []
    separator = False
    for ch in encoding.lower():
        if "a" <= ch <= "z" or "0" <= ch <= "9" or ch == ".":
            if separator and parts:
                parts.append("-")
            parts.append(ch)
            separator = False
        else:
            separator = True
    return "".join(parts)


def _bytes_text(data: bytes) -> str:
    """One-codepoint-per-byte text without relying on a latin-1 decoder."""
    out = ""
    for value in data:
        out = out + chr(value)
    return out


def _hex_value(text: str) -> int:
    value = 0
    for ch in text:
        value = value * 16
        if ch >= "0" and ch <= "9":
            value = value + ord(ch) - ord("0")
        elif ch >= "a" and ch <= "f":
            value = value + ord(ch) - ord("a") + 10
        elif ch >= "A" and ch <= "F":
            value = value + ord(ch) - ord("A") + 10
        else:
            raise ValueError("invalid hexadecimal escape")
    return value


def _octal_value(text: str) -> int:
    value = 0
    for ch in text:
        if ch < "0" or ch > "7":
            raise ValueError("invalid octal escape")
        value = value * 8 + ord(ch) - ord("0")
    return value


def _named_character(name: str) -> str:
    # The build-tool grammar accepts named escapes, but its own sources only
    # require a very small stable set.  Common algorithmic ASCII names keep
    # the useful surface generic; uncommon Unicode names remain an explicit
    # unsupported boundary rather than silently producing the wrong text.
    if name == "SPACE":
        return " "
    if name == "TAB":
        return "\t"
    if name == "LINE FEED" or name == "NEW LINE":
        return "\n"
    if name == "SNOWMAN":
        return chr(0x2603)
    if name == "EURO SIGN":
        return chr(0x20AC)
    if name.startswith("LATIN CAPITAL LETTER "):
        tail = name[len("LATIN CAPITAL LETTER ") :]
        if len(tail) == 1 and tail >= "A" and tail <= "Z":
            return tail
    if name.startswith("LATIN SMALL LETTER "):
        tail = name[len("LATIN SMALL LETTER ") :]
        if len(tail) == 1 and tail >= "A" and tail <= "Z":
            return tail.lower()
    raise NotImplementedError(
        "unicode character name is outside pcc codecs subset"
    )


def _decode_unicode_escape(data: bytes, errors: str) -> str:
    text = _bytes_text(data)
    out = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch != "\\":
            out = out + ch
            i += 1
            continue
        if i + 1 >= len(text):
            if errors == "ignore":
                return out
            if errors == "replace":
                return out + chr(0xFFFD)
            raise ValueError("trailing backslash in unicode_escape input")
        esc = text[i + 1]
        i += 2
        if esc == "\\" or esc == "'" or esc == '"':
            out = out + esc
        elif esc == "a":
            out = out + chr(7)
        elif esc == "b":
            out = out + chr(8)
        elif esc == "f":
            out = out + chr(12)
        elif esc == "n":
            out = out + "\n"
        elif esc == "r":
            out = out + "\r"
        elif esc == "t":
            out = out + "\t"
        elif esc == "v":
            out = out + chr(11)
        elif esc == "x":
            if i + 2 > len(text):
                raise ValueError("truncated hexadecimal escape")
            out = out + chr(_hex_value(text[i : i + 2]))
            i += 2
        elif esc == "u":
            if i + 4 > len(text):
                raise ValueError("truncated Unicode escape")
            out = out + chr(_hex_value(text[i : i + 4]))
            i += 4
        elif esc == "U":
            if i + 8 > len(text):
                raise ValueError("truncated long Unicode escape")
            out = out + chr(_hex_value(text[i : i + 8]))
            i += 8
        elif esc == "N" and i < len(text) and text[i] == "{":
            end = text.find("}", i + 1)
            if end < 0:
                raise ValueError("malformed named Unicode escape")
            out = out + _named_character(text[i + 1 : end])
            i = end + 1
        elif esc >= "0" and esc <= "7":
            digits = esc
            count = 1
            while (
                count < 3
                and i < len(text)
                and text[i] >= "0"
                and text[i] <= "7"
            ):
                digits = digits + text[i]
                i += 1
                count += 1
            out = out + chr(_octal_value(digits))
        else:
            # CPython preserves unknown escapes and warns.  Warnings are not
            # part of Meson's parser contract, but preserving the text is.
            out = out + "\\" + esc
    return out


def _encode_unicode_escape(text: str) -> bytes:
    return text.encode("unicode_escape")


def _encode_raw_unicode_escape(text: str) -> bytes:
    return text.encode("raw_unicode_escape")


def _decode_raw_unicode_escape(data: bytes, errors: str) -> str:
    """Bytes as code points, except \\uXXXX and \\UXXXXXXXX after an odd
    number of backslashes (CPython's _PyUnicode_DecodeRawUnicodeEscape)."""
    text = _bytes_text(data)
    out = ""
    i = 0
    count = len(text)
    while i < count:
        ch = text[i]
        if ch != "\\":
            out = out + ch
            i += 1
            continue
        start = i
        while i < count and text[i] == "\\":
            i += 1
        out = out + text[start:i]
        if (i - start) % 2 == 0 or i >= count or (text[i] != "u" and text[i] != "U"):
            continue
        digits = 4 if text[i] == "u" else 8
        if i + 1 + digits > count:
            if errors == "strict":
                raise ValueError("truncated \\uXXXX escape" if digits == 4 else "truncated \\UXXXXXXXX escape")
            out = out[:-1]
            if errors == "replace":
                out = out + chr(0xFFFD)
            i = count
            continue
        out = out[:-1] + chr(_hex_value(text[i + 1 : i + 1 + digits]))
        i += 1 + digits
    return out


def decode(data: bytes, encoding: str = "utf-8", errors: str = "strict") -> str:
    key = _encoding_key(encoding)
    if key in ("utf-16", "utf16", "u16", "csutf16"):
        if data.startswith(BOM_UTF16_BE):
            return data[2:].decode("utf-16-be", errors)
        if data.startswith(BOM_UTF16_LE):
            data = data[2:]
        return data.decode("utf-16-le", errors)
    if key == "unicode-escape":
        return _decode_unicode_escape(data, errors)
    if key == "raw-unicode-escape":
        return _decode_raw_unicode_escape(data, errors)
    if key == "utf-8" or key == "utf8":
        if errors == "ignore":
            return data.decode("utf-8", "ignore")
        if errors == "strict":
            return data.decode("utf-8")
        raise NotImplementedError("pcc codecs utf-8 decode error mode unsupported")
    if key == "ascii":
        text = _bytes_text(data)
        for ch in text:
            if ord(ch) > 127:
                raise ValueError("ordinal not in range(128)")
        return text
    if key == "latin-1" or key == "latin1" or key == "iso-8859-1":
        return _bytes_text(data)
    raise LookupError("unknown encoding: " + encoding)


def encode(text: str, encoding: str = "utf-8", errors: str = "strict") -> bytes:
    key = _encoding_key(encoding)
    if key in ("utf-16", "utf16", "u16", "csutf16"):
        return BOM_UTF16 + text.encode("utf-16-le", errors)
    if key == "unicode-escape":
        return _encode_unicode_escape(text)
    if key == "raw-unicode-escape":
        return _encode_raw_unicode_escape(text)
    if errors != "strict":
        raise NotImplementedError("pcc codecs encode error mode unsupported")
    if key == "utf-8" or key == "utf8":
        return text.encode("utf-8")
    if key == "latin-1" or key == "latin1" or key == "iso-8859-1":
        return text.encode("latin-1")
    if key == "ascii":
        for ch in text:
            if ord(ch) > 127:
                raise ValueError("ordinal not in range(128)")
        return text.encode("utf-8")
    raise LookupError("unknown encoding: " + encoding)


# CPython's names of the codecs str.encode and bytes.decode implement, by the
# name normalized as the codec registry normalizes it.
_CODEC_NAMES = {
    "ascii": "ascii", "us-ascii": "ascii", "646": "ascii",
    "utf-8": "utf-8", "utf8": "utf-8", "u8": "utf-8", "utf": "utf-8",
    "cp65001": "utf-8", "utf-8-sig": "utf-8-sig", "utf8-sig": "utf-8-sig",
    "utf8-ucs2": "utf-8", "utf8-ucs4": "utf-8", "csutf8": "utf-8",
    "iso646-us": "ascii", "iso-ir-6": "ascii", "ansi-x3-4-1968": "ascii",
    "ansi-x3.4-1968": "ascii", "ansi-x3.4-1986": "ascii", "iso-646.irv-1991": "ascii",
    "latin-1": "iso8859-1", "latin1": "iso8859-1", "latin": "iso8859-1",
    "l1": "iso8859-1", "iso-8859-1": "iso8859-1", "iso8859-1": "iso8859-1",
    "8859": "iso8859-1", "cp819": "iso8859-1",
    "iso-8859-1-1987": "iso8859-1", "iso-ir-100": "iso8859-1",
    "utf-16": "utf-16", "utf16": "utf-16", "u16": "utf-16", "csutf16": "utf-16",
    "utf-16-le": "utf-16-le", "utf-16le": "utf-16-le",
    "utf-16-be": "utf-16-be", "utf-16be": "utf-16-be",
    "utf-32-le": "utf-32-le", "utf-32le": "utf-32-le",
    "utf-32-be": "utf-32-be", "utf-32be": "utf-32-be",
}


def _codec_functions(name):
    # CodecInfo holds the callables themselves. Returning bound methods on
    # each lookup would create distinct objects even for the same encoding.
    def encoder(input, errors="strict"):
        if not isinstance(input, str):
            raise TypeError("encoder input must be str")
        if name in ("utf-16", "unicode-escape", "raw-unicode-escape"):
            return encode(input, name, errors), len(input)
        return input.encode(name, errors), len(input)

    def decoder(input, errors="strict"):
        # bytes(integer) and bytes(iterable) also construct bytes, even
        # though those values do not export a buffer.
        data = input if type(input) is bytes else bytes(memoryview(input))
        if name in ("utf-16", "unicode-escape", "raw-unicode-escape"):
            return decode(data, name, errors), len(data)
        return data.decode(name, errors), len(data)

    return encoder, decoder


class CodecInfo:
    """What lookup() returns: the codec's name and its two functions."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.encode, self.decode = _codec_functions(name)


_codec_cache = {}


def lookup(encoding: str) -> CodecInfo:
    """The codec of that name.

    LookupError for a name no codec has, NotImplementedError for one that
    CPython has and pcc does not.
    """
    key = _encoding_key(encoding)
    dotted = "." in key and key not in _CODEC_NAMES
    if dotted:
        # Only aliases accept the dot-to-underscore retry. Check with the
        # runtime's generated alias table before using a cached codec.
        "".encode(encoding)
        key = key.replace(".", "-")
    name = _CODEC_NAMES.get(key, key)
    cached = _codec_cache.get(name)
    if cached is not None:
        return cached
    if not dotted and name not in ("utf-16", "unicode-escape", "raw-unicode-escape"):
        "".encode(encoding)
    return _codec_cache.setdefault(name, CodecInfo(name))


def getencoder(encoding):
    """Return the registered encoder, which reports the consumed characters."""
    return lookup(encoding).encode


def getdecoder(encoding):
    """Return the registered decoder, which reports the consumed bytes."""
    return lookup(encoding).decode
