"""Which programs need the codecs that the runtime has no native code for.

The runtime encodes and decodes UTF-8, UTF-8-SIG, ASCII, Latin-1 and
UTF-16-LE/BE itself. Every other codec, and every error handler that a
program registers, is in the linked module ``_codecs``. A program that
imports ``codecs`` holds it; for the others this module reads the source: an
encoding that is not one of the native names, or that only the running program
knows, adds the module, and ``_io`` for the files that a program opens with
one. The library modules that a codec needs in a
rare case only (``pcc_linked_module`` finds them) are added here as well. The
CJK codecs carry large tables, so a program holds the ones it names. Text
inside strings and comments counts too, which costs a link and changes nothing
else.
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
    ("big5", ("big5", "big5_tw", "csbig5", "x_mac_trad_chinese")),
    ("big5hkscs", ("big5hkscs", "big5_hkscs", "csbig5hkscs", "hkscs")),
    ("cp932", ("cp932", "932", "cswindows31j", "ms932", "mskanji", "ms_kanji", "windows_31j")),
    ("cp949", ("cp949", "949", "csksc56011987", "iso_ir_149", "korean", "ks_c_5601_1987", "ks_c_5601_1989", "ksc5601",
               "ks_c_5601", "ksc_5601", "ksx1001", "ks_x_1001", "ms949", "uhc")),
    ("cp950", ("cp950", "950", "ms950")),
    ("euc_jis_2004", ("euc_jis_2004", "jisx0213", "eucjis2004", "euc_jis2004")),
    ("euc_jisx0213", ("euc_jisx0213", "eucjisx0213")),
    ("euc_jp", ("euc_jp", "cseucpkdfmtjapanese", "eucjp", "ujis", "u_jis")),
    ("euc_kr", ("euc_kr", "cseuckr", "euckr", "x_mac_korean")),
    ("gb18030", ("gb18030", "csgb18030", "gb18030_2000")),
    ("gb2312", ("gb2312", "chinese", "csgb2312", "csiso58gb231280", "euc_cn", "euccn", "eucgb2312_cn", "gb2312_1980",
                "gb2312_80", "gb_2312_80", "iso_ir_58", "x_mac_simp_chinese")),
    ("gbk", ("gbk", "936", "cp936", "csgbk", "ms936", "windows_936")),
    ("hz", ("hz", "hzgb", "hz_gb", "hz_gb_2312")),
    ("iso2022_jp", ("iso2022_jp", "csiso2022jp", "iso2022jp", "iso_2022_jp")),
    ("iso2022_jp_1", ("iso2022_jp_1", "iso2022jp_1", "iso_2022_jp_1")),
    ("iso2022_jp_2", ("iso2022_jp_2", "csiso2022jp2", "iso2022jp_2", "iso_2022_jp_2")),
    ("iso2022_jp_2004", ("iso2022_jp_2004", "iso_2022_jp_2004", "iso2022jp_2004")),
    ("iso2022_jp_3", ("iso2022_jp_3", "iso2022jp_3", "iso_2022_jp_3")),
    ("iso2022_jp_ext", ("iso2022_jp_ext", "iso2022jp_ext", "iso_2022_jp_ext")),
    ("iso2022_kr", ("iso2022_kr", "csiso2022kr", "iso2022kr", "iso_2022_kr")),
    ("johab", ("johab", "cp1361", "ms1361")),
    ("shift_jis", ("shift_jis", "csshiftjis", "shiftjis", "sjis", "s_jis", "x_mac_japanese")),
    ("shift_jis_2004", ("shift_jis_2004", "shiftjis2004", "sjis_2004", "s_jis_2004")),
    ("shift_jisx0213", ("shift_jisx0213", "shiftjisx0213", "sjisx0213", "s_jisx0213")),
)

# The same for the codecs with native code: only encodings.search_function asks
# for their modules.
_NATIVE_CODECS = (
    ("ascii", ("ascii", "us_ascii", "646", "us")),
    ("latin_1", ("latin_1", "latin1", "latin", "iso_8859_1", "iso8859_1", "l1", "8859", "cp819", "iso8859")),
    ("utf_16_be", ("utf_16_be", "utf_16be")),
    ("utf_16_le", ("utf_16_le", "utf_16le")),
    ("utf_8", ("utf_8", "utf8", "utf", "u8", "cp65001")),
    ("utf_8_sig", ("utf_8_sig", "utf8_sig")),
)

# The codecs that a module of the library asks the registry for.
_CODEC_NEEDS = {
    "encodings.idna": ("encodings.punycode",),
    "http.client": ("encodings.idna",),
    "ssl": ("encodings.idna",),
}

# Ordinary words and numbers that count as a codec only where the program
# passes them as one, or names other codecs of the package.
_ORDINARY = ("chinese", "korean", "932", "936", "949", "950", "zip", "hz")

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


def _argument(source, start):
    """The normalized codec name passed at ``start``: "" when there is none
    there, None when only the running program knows it."""
    size = len(source)
    while start < size and source[start] in " \t\r\n":
        start += 1
    if start >= size or source[start] in ")=":
        return ""
    if source[start] in "'\"":
        text = _string_at(source, start)
        return None if text is None else _normalized(text)
    for skipped in ("None", "errors=", "encoding="):
        if source.startswith(skipped, start):
            return ""
    return None


def _spelled_names(source):
    """Every short string literal that could be the name of a codec."""
    names = {}
    for quote in "'\"":
        at = source.find(quote)
        while at >= 0:
            text = _string_at(source, at)
            if text and len(text) < 24 and text[-1] in "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ":
                names[_normalized(text)] = True
            at = source.find(quote, at + 1)
    return names


def _is_other_codec(name):
    """Whether ``name`` looks like a codec without native code."""
    if not name.startswith(_DISTINCTIVE) or name in _NATIVE_NAMES:
        return False
    for ch in name:
        if "0" <= ch <= "9":
            return True
    return name in ("macroman", "mac_roman", "palmos")


def needed_codec_modules(module_name):
    """The codecs' modules that a linked module of the library needs."""
    return _CODEC_NEEDS.get(module_name, ())


def linked_codec_modules(source):
    """The modules that the encodings used in ``source`` add to a program."""
    if type(source) is not str:
        return []
    registry = "codecs" in source
    needed = "namereplace" in source
    text_call = registry
    passed = {}
    for marker in (".encode(", ".decode(", "encoding=", "codecs.lookup(", "codecs.encode(", "codecs.decode("):
        at = source.find(marker)
        if at >= 0:
            text_call = True
        while at >= 0:
            name = _argument(source, at + len(marker))
            if name is None:
                needed = True
            elif name:
                passed[name] = True
                if name not in _NATIVE_NAMES:
                    needed = True
            at = source.find(marker, at + 1)
    found = []
    if "namereplace" in source or "unicode_escape" in source or "unicode-escape" in source:
        found.append("unicodedata")
        found.append("warnings")
    if "codecs.open" in source or ("hashlib" in source and "string=" in source):
        found.append("warnings")
    if not text_call and "str(" not in source and "open(" not in source:
        return found
    spelled = _spelled_names(source)
    ordinary = _ORDINARY
    for _module, names in _PACKAGE_CODECS:
        for name in names:
            if name in spelled and name not in _ORDINARY:
                ordinary = ()
    modules = []
    for module, names in _PACKAGE_CODECS:
        for name in names:
            if name in passed or (name in spelled and name not in ordinary):
                modules.append("encodings." + module)
                break
    if "search_function" in source:
        for module, names in _NATIVE_CODECS:
            for name in names:
                if name in spelled:
                    modules.append("encodings." + module)
                    break
    if not needed:
        for name in spelled:
            if _is_other_codec(name):
                needed = True
                break
    if modules:
        needed = True
    opens = "open(" in source or "read_text(" in source or "write_text(" in source
    if opens and not needed:
        # These two have native code for str and bytes, but not for files.
        for name in ("utf_16_le", "utf_16le", "utf_16_be", "utf_16be"):
            if name in passed or name in spelled:
                needed = True
    if needed:
        found.append("_codecs")
        if opens:
            # The text layer of a file whose codec has no native code.
            found.append("_io")
    found.extend(modules)
    return found
