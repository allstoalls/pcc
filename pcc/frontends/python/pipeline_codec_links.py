"""Which programs need the codecs that the runtime has no native code for.

The runtime encodes and decodes UTF-8, UTF-8-SIG, ASCII, Latin-1 and
UTF-16-LE/BE itself. Every other codec, and every error handler that a
program registers, is in the linked module ``_codecs``. A program that
imports ``codecs`` holds it; for the others this module reads the source:
an encoding that is not one of the native names, or that only the running
program knows, adds the module. The library modules that a codec needs in a
rare case only (``pcc_linked_module`` finds them) are added here as well. Text inside strings and comments counts too,
which costs a link and changes nothing else.
"""

from __future__ import annotations

_NATIVE_NAMES = (
    "utf_8", "utf8", "utf", "u8", "utf_8_sig", "utf8_sig", "ascii", "us_ascii", "latin_1", "latin1", "latin",
    "iso_8859_1", "iso8859_1", "l1", "utf_16_le", "utf_16le", "utf_16_be", "utf_16be", "locale",
)

# Codecs that are modules of the encodings package, by the names that a
# program can use for them.
_PACKAGE_CODECS = (
    ("base64_codec", ("base64", "base64_codec", "base_64")),
    ("bz2_codec", ("bz2", "bz2_codec")),
    ("hex_codec", ("hex", "hex_codec")),
    ("idna", ("idna",)),
    ("punycode", ("punycode",)),
    ("quopri_codec", ("quopri", "quopri_codec", "quoted_printable", "quotedprintable", "quoted-printable")),
    ("rot_13", ("rot13", "rot_13", "rot-13")),
    ("uu_codec", ("uu", "uu_codec")),
    ("zlib_codec", ("zip", "zlib", "zlib_codec")),
)

# The start of a codec name that is distinctive enough to count wherever the
# program spells it as a string.
_DISTINCTIVE = (
    "utf_16", "utf16", "utf_32", "utf32", "utf_7", "utf7", "cp", "iso", "windows_", "mac_", "macroman", "koi8", "gb",
    "big5", "euc", "shift", "sjis", "ms9", "johab", "hz", "tis", "kz1048", "ptcp", "palmos", "hp_roman", "latin",
)


def _normalized(name):
    out = []
    for ch in name.lower():
        out.append(ch if ("a" <= ch <= "z" or "0" <= ch <= "9" or ch == ".") else "_")
    return "".join(out).strip("_")


def _string_at(source, start):
    """The text of the plain string literal at ``start``, or None."""
    quote = source[start]
    end = source.find(quote, start + 1)
    if end < 0 or end - start > 40:
        return None
    text = source[start + 1:end]
    if "\n" in text or "\\" in text or "{" in text:
        return None
    return text


def _argument_needs_codecs(source, start):
    """Whether the encoding argument at ``start`` can be another codec."""
    size = len(source)
    while start < size and source[start] in " \t\r\n":
        start += 1
    if start >= size or source[start] in ")=":
        return False
    if source[start] in "'\"":
        text = _string_at(source, start)
        return text is None or _normalized(text) not in _NATIVE_NAMES
    for skipped in ("None", "errors=", "encoding="):
        if source.startswith(skipped, start):
            return False
    return True


def _spells_other_codec(source):
    """Whether some string literal is the name of a codec without native code."""
    for quote in "'\"":
        at = source.find(quote)
        while at >= 0:
            text = _string_at(source, at)
            if text and len(text) < 24 and text[-1] in "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ":
                name = _normalized(text)
                if name.startswith(_DISTINCTIVE) and name not in _NATIVE_NAMES:
                    digits = [ch for ch in name if "0" <= ch <= "9"]
                    if digits or name in ("gbk", "johab", "hz", "euc_jp", "euc_kr", "shift_jis", "sjis", "macroman",
                                          "mac_roman", "palmos"):
                        return True
            at = source.find(quote, at + 1)
    return False


def linked_codec_modules(source):
    """The modules that the encodings used in ``source`` add to a program."""
    if type(source) is not str:
        return []
    registry = "codecs" in source
    needed = "namereplace" in source
    text_call = registry
    for marker in (".encode(", ".decode(", "encoding="):
        at = source.find(marker)
        if at >= 0:
            text_call = True
        while at >= 0 and not needed:
            needed = _argument_needs_codecs(source, at + len(marker))
            at = source.find(marker, at + 1)
    found = []
    if "namereplace" in source or "unicode_escape" in source or "unicode-escape" in source:
        found.append("unicodedata")
        found.append("warnings")
    if "codecs.open" in source or ("hashlib" in source and "string=" in source):
        found.append("warnings")
    if not text_call and "str(" not in source and "open(" not in source:
        return found
    if not needed:
        needed = _spells_other_codec(source)
    if needed:
        found.append("_codecs")
    if needed or registry:
        for module, names in _PACKAGE_CODECS:
            for name in names:
                if "'" + name + "'" in source or '"' + name + '"' in source:
                    found.append("encodings." + module)
                    break
    return found
