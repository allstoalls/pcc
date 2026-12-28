"""Encodings and tokens of the XML parser in ``pyexpat``.

Expat is a C library; this module is a Python port of its tokenizer (version
2.11.0). ``pyexpat.LICENSE.txt`` has its license.

A scanner works on two byte strings of equal length: ``t`` holds the class of
each code unit and ``a`` its ASCII code, 254 or 255 for a UTF-16 unit above
255. Positions count units. A scanner returns ``position << 7 | token``, the
position being the token's end or the place of an error.
"""

# Classes of code units. The order matters: a scanner tests ranges of classes.
_NONXML = 0
_MALFORM = 1
_TRAIL = 2
_LEAD2 = 3
_LEAD3 = 4
_LEAD4 = 5
_LEADW = 6          # first half of a UTF-16 surrogate pair
_AMP = 7
_LT = 8
_RSQB = 9
_CR = 10
_LF = 11
_S = 12
_QUOT = 13
_APOS = 14
_EQUALS = 15
_QUEST = 16
_EXCL = 17
_SOL = 18
_SEMI = 19
_NUM = 20
_LSQB = 21
_GT = 22
_COLON = 23
_WIDE_START = 24    # a UTF-16 unit above 255 that can start a name
_NMSTRT = 25
_HEX = 26
_DIGIT = 27
_NAME = 28
_MINUS = 29
_WIDE_NAME = 30     # a UTF-16 unit above 255 that a name can hold
_WIDE = 31
_OTHER = 32
_PERCNT = 33
_LPAR = 34
_RPAR = 35
_AST = 36
_PLUS = 37
_COMMA = 38
_VERBAR = 39

# Tokens. The first six end a scan without a complete token.
INVALID = 0
PARTIAL = 1
PARTIAL_CHAR = 2
NONE = 3
TRAILING_CR = 4
TRAILING_RSQB = 5
START_TAG_WITH_ATTS = 8
START_TAG_NO_ATTS = 9
EMPTY_ELEMENT_WITH_ATTS = 10
EMPTY_ELEMENT_NO_ATTS = 11
END_TAG = 12
DATA_CHARS = 13
DATA_NEWLINE = 14
CDATA_SECT_OPEN = 15
ENTITY_REF = 16
CHAR_REF = 17
PI = 18
XML_DECL = 19
COMMENT = 20
BOM = 21
PROLOG_S = 22
DECL_OPEN = 23
DECL_CLOSE = 24
NAME = 25
NMTOKEN = 26
POUND_NAME = 27
OR = 28
PERCENT = 29
OPEN_PAREN = 30
CLOSE_PAREN = 31
OPEN_BRACKET = 32
CLOSE_BRACKET = 33
LITERAL = 34
PARAM_ENTITY_REF = 35
INSTANCE_START = 36
NAME_QUESTION = 37
NAME_ASTERISK = 38
NAME_PLUS = 39
COND_SECT_OPEN = 40
COND_SECT_CLOSE = 41
CLOSE_PAREN_QUESTION = 42
CLOSE_PAREN_ASTERISK = 43
CLOSE_PAREN_PLUS = 44
COMMA = 45
ATTRIBUTE_VALUE_S = 46
CDATA_SECT_CLOSE = 47
PREFIXED_NAME = 48
IGNORE_SECT = 49
# Added to a token that the end of the input may have cut short.
AT_END = 64


def _ascii_classes(cr):
    classes = bytearray(256)
    for code in range(0x20, 0x80):
        classes[code] = _OTHER
    classes[0x09] = _S
    classes[0x0A] = _LF
    classes[0x0D] = cr
    for char, kind in (
            (" ", _S), ("!", _EXCL), ('"', _QUOT), ("#", _NUM), ("%", _PERCNT),
            ("&", _AMP), ("'", _APOS), ("(", _LPAR), (")", _RPAR), ("*", _AST),
            ("+", _PLUS), (",", _COMMA), ("-", _MINUS), (".", _NAME),
            ("/", _SOL), (":", _COLON), (";", _SEMI), ("<", _LT),
            ("=", _EQUALS), (">", _GT), ("?", _QUEST), ("[", _LSQB),
            ("]", _RSQB), ("_", _NMSTRT), ("|", _VERBAR)):
        classes[ord(char)] = kind
    for code in range(0x30, 0x3A):
        classes[code] = _DIGIT
    for code in range(0x41, 0x5B):
        classes[code] = _HEX if code < 0x47 else _NMSTRT
        classes[code + 0x20] = classes[code]
    return classes


def _utf8_classes(cr):
    classes = _ascii_classes(cr)
    for code in range(0x80, 0xC0):
        classes[code] = _TRAIL
    for code in range(0xC0, 0xE0):
        classes[code] = _LEAD2
    for code in range(0xE0, 0xF0):
        classes[code] = _LEAD3
    for code in range(0xF0, 0xF5):
        classes[code] = _LEAD4
    classes[0xFE] = _MALFORM
    classes[0xFF] = _MALFORM
    return classes


def _latin1_classes():
    classes = _ascii_classes(_CR)
    for code in range(0x80, 0xC0):
        classes[code] = _OTHER
    for code in range(0xC0, 0x100):
        classes[code] = _NMSTRT
    classes[0xB7] = _NAME
    classes[0xD7] = _OTHER
    classes[0xF7] = _OTHER
    return classes


def _starts_name(code):
    """Whether a character from U+0080 to U+FFFF can start a name."""
    if code < 0x2000:
        return (code >= 0xC0 and code != 0xD7 and code != 0xF7
                and not 0x300 <= code <= 0x36F and code != 0x37E)
    return (0x200C <= code <= 0x200D or 0x2070 <= code <= 0x218F
            or 0x2C00 <= code <= 0x2FEF or 0x3001 <= code <= 0xD7FF
            or 0xF900 <= code <= 0xFDCF or 0xFDF0 <= code <= 0xFFFD)


def _continues_name(code):
    """Whether a character from U+0080 to U+FFFF can follow in a name."""
    return (_starts_name(code) or code == 0xB7 or 0x300 <= code <= 0x36F
            or 0x203F <= code <= 0x2040)


class Encoding:
    """One encoding of the input: how to class its units and decode them."""

    __slots__ = ("name", "shift", "big", "direct", "table", "chars", "codec")

    def __init__(self, name, table, codec, shift=0, big=False, direct=False,
                 chars=None):
        self.name = name
        # A unit is ``1 << shift`` bytes.
        self.shift = shift
        self.big = big
        # Text in this encoding is UTF-8 already.
        self.direct = direct
        self.table = table
        self.chars = chars
        self.codec = codec

    def units(self, data):
        """The class and the ASCII code of each unit of ``data``."""
        table = self.table
        if not self.shift:
            return data.translate(table), data
        size = len(data) & -2
        if self.big:
            high = data[0:size:2]
            low = data[1:size:2]
        else:
            high = data[1:size:2]
            low = data[0:size:2]
        kinds = low.translate(table)
        if high.count(0) == len(high):
            return kinds, low
        kinds = bytearray(kinds)
        codes = bytearray(low)
        for index in range(len(high)):
            top = high[index]
            if top:
                code = top << 8 | low[index]
                codes[index] = 255
                if 0xD8 <= top <= 0xDB:
                    kinds[index] = _LEADW
                    if code >= 0xDB80:
                        # A pair that no name can hold.
                        codes[index] = 254
                elif 0xDC <= top <= 0xDF:
                    kinds[index] = _TRAIL
                elif code >= 0xFFFE:
                    kinds[index] = _NONXML
                elif _starts_name(code):
                    kinds[index] = _WIDE_START
                elif _continues_name(code):
                    kinds[index] = _WIDE_NAME
                else:
                    kinds[index] = _WIDE
        return bytes(kinds), bytes(codes)

    def text(self, raw):
        chars = self.chars
        if chars is None:
            return raw.decode(self.codec)
        return "".join([chars[code] for code in raw])

    def utf8(self, raw):
        if self.direct:
            return raw
        return self.text(raw).encode("utf-8")


def _family(namespaces):
    """The built-in encodings, with ``:`` as a name character or on its own."""
    tables = [_latin1_classes(), _ascii_classes(_CR), _utf8_classes(_CR),
              _utf8_classes(_S)]
    if not namespaces:
        for table in tables:
            table[0x3A] = _NMSTRT
    latin1, ascii_, utf8, internal = [bytes(table) for table in tables]
    big = Encoding("UTF-16BE", latin1, "utf-16-be", 1, True)
    family = {
        "ISO-8859-1": Encoding("ISO-8859-1", latin1, "latin-1"),
        "US-ASCII": Encoding("US-ASCII", ascii_, "ascii", direct=True),
        "UTF-8": Encoding("UTF-8", utf8, "utf-8", direct=True),
        "UTF-16": big,
        "UTF-16BE": big,
        "UTF-16LE": Encoding("UTF-16LE", latin1, "utf-16-le", 1),
        # The replacement text of an entity: line ends are normalized, so a
        # carriage return can only come from a character reference.
        "internal": Encoding("internal", internal, "utf-8", direct=True),
    }
    return family


_families = [None, None]


def family(namespaces):
    index = 1 if namespaces else 0
    found = _families[index]
    if found is None:
        found = _family(namespaces)
        _families[index] = found
    return found


def mapped(chars, namespaces):
    """An encoding whose bytes stand for the 256 characters of ``chars``.

    U+FFFD marks a byte without a character. None if the parser cannot use it.
    """
    latin1 = family(namespaces)["ISO-8859-1"].table
    table = bytearray(256)
    for index in range(256):
        code = ord(chars[index])
        if index < 128:
            kind = latin1[index]
            if kind != _OTHER and kind != _NONXML and code != index:
                return None
        if code == 0xFFFD:
            table[index] = _MALFORM
        elif code < 0x80:
            kind = latin1[code]
            if kind != _OTHER and kind != _NONXML and code != index:
                return None
            table[index] = kind
        elif not is_character(code):
            table[index] = _NONXML
        elif code > 0xFFFF:
            return None
        elif _starts_name(code):
            table[index] = _NMSTRT
        elif _continues_name(code):
            table[index] = _NAME
        else:
            table[index] = _OTHER
    return Encoding("mapped", bytes(table), None, chars=chars)


def is_character(code):
    """Whether a character reference may name this code point."""
    if code < 0x20:
        return code == 9 or code == 10 or code == 13
    return not (0xD800 <= code <= 0xDFFF or 0xFFFE <= code <= 0xFFFF)


def _char(t: bytes, a: bytes, p: int, end: int, kind: int):
    """Units of the character at p; 0 if it is cut short, -1 if it is invalid."""
    if kind == _LEADW:
        if end - p < 2:
            return 0
        return 2 if t[p + 1] == _TRAIL else -1
    if kind < _LEAD2:
        return -1
    width = kind - 1
    if end - p < width:
        return 0
    if t[p + 1] != _TRAIL:
        return -1
    lead = a[p]
    if width == 2:
        return 2 if lead >= 0xC2 else -1
    second = a[p + 1]
    if t[p + 2] != _TRAIL:
        return -1
    if width == 3:
        if lead == 0xE0:
            return 3 if second >= 0xA0 else -1
        if lead == 0xED:
            return 3 if second <= 0x9F else -1
        if lead == 0xEF and second == 0xBF and a[p + 2] > 0xBD:
            return -1
        return 3
    if t[p + 3] != _TRAIL:
        return -1
    if lead == 0xF0:
        return 4 if second >= 0x90 else -1
    if lead == 0xF4:
        return 4 if second <= 0x8F else -1
    return 4


def _name_char(t: bytes, a: bytes, p: int, end: int, kind: int, start: int):
    """Like _char, and -1 for a character that a name cannot have there."""
    width = _char(t, a, p, end, kind)
    if width <= 0:
        return width
    lead = a[p]
    if kind == _LEADW:
        return 2 if lead == 255 else -1
    if width == 4:
        # U+F0000 and above are private use.
        return 4 if lead < 0xF3 or (lead == 0xF3 and a[p + 1] < 0xB0) else -1
    if width == 2:
        code = (lead & 0x1F) << 6 | (a[p + 1] & 0x3F)
    else:
        code = (lead & 0x0F) << 12 | (a[p + 1] & 0x3F) << 6 | (a[p + 2] & 0x3F)
    if start:
        return width if _starts_name(code) else -1
    return width if _continues_name(code) else -1


# _name_start and _name_rest return the position after the name's characters,
# -1 if a character is cut short, or -2 - p for an error at p.

def _name_start(t: bytes, a: bytes, p: int, end: int):
    kind = t[p]
    if _WIDE_START <= kind <= _HEX:
        return p + 1
    if _LEAD2 <= kind <= _LEADW:
        width = _name_char(t, a, p, end, kind, True)
        if width > 0:
            return p + width
        if width == 0:
            return -1
    return -2 - p


def _name_rest(t: bytes, a: bytes, p: int, end: int):
    while p < end:
        kind = t[p]
        if _WIDE_START <= kind <= _WIDE_NAME:
            p += 1
        elif _LEAD2 <= kind <= _LEADW:
            width = _name_char(t, a, p, end, kind, False)
            if width == 0:
                return -1
            if width < 0:
                return -2 - p
            p += width
        else:
            return p
    return p


def _name_error(start: int, code: int):
    if code == -1:
        return start << 7 | PARTIAL_CHAR
    return (-2 - code) << 7 | INVALID


def _skip_space(t: bytes, p: int, end: int):
    while p < end and _CR <= t[p] <= _S:
        p += 1
    return p


def _scan_comment(t: bytes, a: bytes, start: int, p: int, end: int):
    # p is after "<!-".
    if p >= end:
        return start << 7 | PARTIAL
    if a[p] != 0x2D:
        return p << 7 | INVALID
    p += 1
    while p < end:
        kind = t[p]
        if kind == _MINUS:
            p += 1
            if p >= end:
                break
            if a[p] == 0x2D:
                p += 1
                if p >= end:
                    break
                if a[p] != 0x3E:
                    return p << 7 | INVALID
                return (p + 1) << 7 | COMMENT
        elif kind > _LEADW:
            p += 1
        else:
            width = _char(t, a, p, end, kind)
            if width == 0:
                return start << 7 | PARTIAL_CHAR
            if width < 0:
                return p << 7 | INVALID
            p += width
    return start << 7 | PARTIAL


def _pi_kind(a: bytes, p: int, end: int):
    """The token of a processing instruction, or INVALID for a target like XML."""
    if (end - p != 3 or a[p] | 0x20 != 0x78 or a[p + 1] | 0x20 != 0x6D
            or a[p + 2] | 0x20 != 0x6C):
        return PI
    if a[p] == 0x78 and a[p + 1] == 0x6D and a[p + 2] == 0x6C:
        return XML_DECL
    return INVALID


def _scan_pi(t: bytes, a: bytes, start: int, p: int, end: int):
    # p is after "<?".
    if p >= end:
        return start << 7 | PARTIAL
    target = p
    p = _name_start(t, a, p, end)
    if p >= 0:
        p = _name_rest(t, a, p, end)
    if p < 0:
        return _name_error(start, p)
    if p >= end:
        return start << 7 | PARTIAL
    kind = t[p]
    if _CR <= kind <= _S:
        token = _pi_kind(a, target, p)
        if token == INVALID:
            return p << 7 | INVALID
        p += 1
        while p < end:
            kind = t[p]
            if kind == _QUEST:
                p += 1
                if p >= end:
                    break
                if a[p] == 0x3E:
                    return (p + 1) << 7 | token
            elif kind > _LEADW:
                p += 1
            else:
                width = _char(t, a, p, end, kind)
                if width == 0:
                    return start << 7 | PARTIAL_CHAR
                if width < 0:
                    return p << 7 | INVALID
                p += width
        return start << 7 | PARTIAL
    if kind == _QUEST:
        token = _pi_kind(a, target, p)
        if token == INVALID:
            return p << 7 | INVALID
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        if a[p] == 0x3E:
            return (p + 1) << 7 | token
    return p << 7 | INVALID


def _scan_reference(t: bytes, a: bytes, start: int, p: int, end: int):
    # p is after "&".
    if p >= end:
        return start << 7 | PARTIAL
    if t[p] == _NUM:
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        last = _DIGIT
        first = _DIGIT
        if a[p] == 0x78:
            p += 1
            if p >= end:
                return start << 7 | PARTIAL
            first = _HEX
        if not first <= t[p] <= last:
            return p << 7 | INVALID
        p += 1
        while p < end:
            kind = t[p]
            if kind == _SEMI:
                return (p + 1) << 7 | CHAR_REF
            if not first <= kind <= last:
                return p << 7 | INVALID
            p += 1
        return start << 7 | PARTIAL
    p = _name_start(t, a, p, end)
    if p >= 0:
        p = _name_rest(t, a, p, end)
    if p < 0:
        return _name_error(start, p)
    if p >= end:
        return start << 7 | PARTIAL
    if t[p] == _SEMI:
        return (p + 1) << 7 | ENTITY_REF
    return p << 7 | INVALID


def _scan_end_tag(t: bytes, a: bytes, start: int, p: int, end: int, atts: list):
    # p is after "</".
    if p >= end:
        return start << 7 | PARTIAL
    p = _name_start(t, a, p, end)
    while True:
        if p >= 0:
            p = _name_rest(t, a, p, end)
        if p < 0:
            return _name_error(start, p)
        if p >= end:
            return start << 7 | PARTIAL
        kind = t[p]
        if kind != _COLON:
            break
        p += 1
    atts.append(p)
    if _CR <= kind <= _S:
        p = _skip_space(t, p, end)
        if p >= end:
            return start << 7 | PARTIAL
    if t[p] == _GT:
        return (p + 1) << 7 | END_TAG
    return p << 7 | INVALID


def _close_tag(a: bytes, start: int, p: int, end: int, token: int):
    # p is after the "/" of an empty element.
    if p >= end:
        return start << 7 | PARTIAL
    if a[p] != 0x3E:
        return p << 7 | INVALID
    return (p + 1) << 7 | token


def _scan_start_tag(t: bytes, a: bytes, start: int, p: int, end: int, atts: list):
    """Scan a start tag from its name on.

    After the tag name's end, add five numbers for each attribute: where its
    name and its value begin and end, and whether the value can be used as is.
    """
    p = _name_start(t, a, p, end)
    colon = False
    while True:
        if p >= 0:
            p = _name_rest(t, a, p, end)
        if p < 0:
            return _name_error(start, p)
        if p >= end:
            return start << 7 | PARTIAL
        kind = t[p]
        if kind != _COLON:
            break
        if colon:
            return p << 7 | INVALID
        colon = True
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        p = _name_start(t, a, p, end)
    atts.append(p)
    if kind == _GT:
        return (p + 1) << 7 | START_TAG_NO_ATTS
    if kind == _SOL:
        return _close_tag(a, start, p + 1, end, EMPTY_ELEMENT_NO_ATTS)
    if not _CR <= kind <= _S:
        return p << 7 | INVALID
    p = _skip_space(t, p, end)
    if p >= end:
        return start << 7 | PARTIAL
    kind = t[p]
    if kind == _GT:
        return (p + 1) << 7 | START_TAG_NO_ATTS
    if kind == _SOL:
        return _close_tag(a, start, p + 1, end, EMPTY_ELEMENT_NO_ATTS)
    while True:
        # An attribute name.
        name = p
        p = _name_start(t, a, p, end)
        colon = False
        while True:
            if p >= 0:
                p = _name_rest(t, a, p, end)
            if p < 0:
                return _name_error(start, p)
            if p >= end:
                return start << 7 | PARTIAL
            kind = t[p]
            if kind != _COLON:
                break
            if colon:
                return p << 7 | INVALID
            colon = True
            p += 1
            if p >= end:
                return start << 7 | PARTIAL
            p = _name_start(t, a, p, end)
        name_end = p
        if _CR <= kind <= _S:
            p = _skip_space(t, p, end)
            if p >= end:
                return start << 7 | PARTIAL
            kind = t[p]
        if kind != _EQUALS:
            return p << 7 | INVALID
        p = _skip_space(t, p + 1, end)
        if p >= end:
            return start << 7 | PARTIAL
        quote = t[p]
        if quote != _QUOT and quote != _APOS:
            return p << 7 | INVALID
        p += 1
        value = p
        plain = 1
        while True:
            if p >= end:
                return start << 7 | PARTIAL
            kind = t[p]
            if kind == quote:
                break
            if kind > _S:
                p += 1
            elif kind == _S:
                if plain and (p == value or a[p] != 0x20 or (
                        p + 1 < end and (a[p + 1] == 0x20 or t[p + 1] == quote))):
                    plain = 0
                p += 1
            elif kind == _AMP:
                found = _scan_reference(t, a, start, p + 1, end)
                if found & 127 < START_TAG_WITH_ATTS:
                    return found
                p = found >> 7
                plain = 0
            elif kind == _CR or kind == _LF:
                plain = 0
                p += 1
            elif kind == _RSQB:
                p += 1
            elif kind == _LT:
                return p << 7 | INVALID
            else:
                width = _char(t, a, p, end, kind)
                if width == 0:
                    return start << 7 | PARTIAL_CHAR
                if width < 0:
                    return p << 7 | INVALID
                p += width
        atts.append(name)
        atts.append(name_end)
        atts.append(value)
        atts.append(p)
        atts.append(plain)
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        kind = t[p]
        if _CR <= kind <= _S:
            p = _skip_space(t, p, end)
            if p >= end:
                return start << 7 | PARTIAL
            kind = t[p]
            if kind != _SOL and kind != _GT:
                continue
        if kind == _GT:
            return (p + 1) << 7 | START_TAG_WITH_ATTS
        if kind == _SOL:
            return _close_tag(a, start, p + 1, end, EMPTY_ELEMENT_WITH_ATTS)
        return p << 7 | INVALID


def _data(t: bytes, a: bytes, p: int, end: int, content: bool):
    """Scan character data after its first character."""
    while p < end:
        kind = t[p]
        if kind > _LF:
            p += 1
        elif _LEAD2 <= kind <= _LEADW:
            width = _char(t, a, p, end, kind)
            if width <= 0:
                break
            p += width
        elif not content:
            if kind != _AMP and kind != _LT:
                break
            p += 1
        elif kind == _RSQB:
            if end - p < 2:
                break
            if a[p + 1] == 0x5D:
                if end - p < 3:
                    break
                if a[p + 2] == 0x3E:
                    return (p + 2) << 7 | INVALID
            p += 1
        else:
            break
    return p << 7 | DATA_CHARS


def content(t: bytes, a: bytes, p: int, end: int, atts: list):
    """The next content token. For tags, atts[0] is the end of the name."""
    if p >= end:
        return p << 7 | NONE
    start = p
    kind = t[p]
    if kind > _LF:
        return _data(t, a, p + 1, end, True)
    if kind == _LT:
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        kind = t[p]
        if _WIDE_START <= kind <= _HEX or _LEAD2 <= kind <= _LEADW:
            return _scan_start_tag(t, a, start, p, end, atts)
        if kind == _SOL:
            return _scan_end_tag(t, a, start, p + 1, end, atts)
        if kind == _EXCL:
            p += 1
            if p >= end:
                return start << 7 | PARTIAL
            kind = t[p]
            if kind == _MINUS:
                return _scan_comment(t, a, start, p + 1, end)
            if kind == _LSQB:
                p += 1
                if end - p < 6:
                    return start << 7 | PARTIAL
                for code in b"CDATA[":
                    if a[p] != code:
                        return p << 7 | INVALID
                    p += 1
                return p << 7 | CDATA_SECT_OPEN
            return p << 7 | INVALID
        if kind == _QUEST:
            return _scan_pi(t, a, start, p + 1, end)
        return p << 7 | INVALID
    if kind == _AMP:
        return _scan_reference(t, a, start, p + 1, end)
    if kind == _LF:
        return (p + 1) << 7 | DATA_NEWLINE
    if kind == _CR:
        p += 1
        if p >= end:
            return start << 7 | TRAILING_CR
        if t[p] == _LF:
            p += 1
        return p << 7 | DATA_NEWLINE
    if kind == _RSQB:
        p += 1
        if p >= end:
            return start << 7 | TRAILING_RSQB
        if a[p] == 0x5D:
            if p + 1 >= end:
                return start << 7 | TRAILING_RSQB
            if a[p + 1] == 0x3E:
                return (p + 1) << 7 | INVALID
        return _data(t, a, p, end, True)
    width = _char(t, a, p, end, kind)
    if width == 0:
        return start << 7 | PARTIAL_CHAR
    if width < 0:
        return p << 7 | INVALID
    return _data(t, a, p + width, end, True)


def cdata(t: bytes, a: bytes, p: int, end: int):
    """The next token of a CDATA section."""
    if p >= end:
        return p << 7 | NONE
    start = p
    kind = t[p]
    if kind == _RSQB:
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        if a[p] == 0x5D:
            if p + 1 >= end:
                return start << 7 | PARTIAL
            if a[p + 1] == 0x3E:
                return (p + 2) << 7 | CDATA_SECT_CLOSE
        return _data(t, a, p, end, False)
    if kind == _LF:
        return (p + 1) << 7 | DATA_NEWLINE
    if kind == _CR:
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        if t[p] == _LF:
            p += 1
        return p << 7 | DATA_NEWLINE
    if kind > _LEADW:
        return _data(t, a, p + 1, end, False)
    width = _char(t, a, p, end, kind)
    if width == 0:
        return start << 7 | PARTIAL_CHAR
    if width < 0:
        return p << 7 | INVALID
    return _data(t, a, p + width, end, False)


def ignored(t: bytes, a: bytes, p: int, end: int):
    """The rest of an ignored conditional section."""
    start = p
    level = 0
    while p < end:
        kind = t[p]
        if kind == _LT:
            p += 1
            if p >= end:
                break
            if a[p] == 0x21:
                p += 1
                if p >= end:
                    break
                if a[p] == 0x5B:
                    level += 1
                    p += 1
        elif kind == _RSQB:
            p += 1
            if p >= end:
                break
            if a[p] == 0x5D:
                p += 1
                if p >= end:
                    break
                if a[p] == 0x3E:
                    p += 1
                    if level == 0:
                        return p << 7 | IGNORE_SECT
                    level -= 1
        elif kind > _LEADW:
            p += 1
        else:
            width = _char(t, a, p, end, kind)
            if width == 0:
                return start << 7 | PARTIAL_CHAR
            if width < 0:
                return p << 7 | INVALID
            p += width
    return start << 7 | PARTIAL


def _scan_declaration(t: bytes, a: bytes, start: int, p: int, end: int):
    # p is after "<!".
    if p >= end:
        return start << 7 | PARTIAL
    kind = t[p]
    if kind == _MINUS:
        return _scan_comment(t, a, start, p + 1, end)
    if kind == _LSQB:
        return (p + 1) << 7 | COND_SECT_OPEN
    if kind != _NMSTRT and kind != _HEX:
        return p << 7 | INVALID
    p += 1
    while p < end:
        kind = t[p]
        if kind == _PERCNT:
            if end - p < 2:
                return start << 7 | PARTIAL
            kind = t[p + 1]
            if _CR <= kind <= _S or kind == _PERCNT:
                return p << 7 | INVALID
            return p << 7 | DECL_OPEN
        if _CR <= kind <= _S:
            return p << 7 | DECL_OPEN
        if kind != _NMSTRT and kind != _HEX:
            return p << 7 | INVALID
        p += 1
    return start << 7 | PARTIAL


def _scan_percent(t: bytes, a: bytes, start: int, p: int, end: int):
    # p is after "%".
    if p >= end:
        return start << 7 | PARTIAL
    kind = t[p]
    if _CR <= kind <= _S or kind == _PERCNT:
        return p << 7 | PERCENT
    p = _name_start(t, a, p, end)
    if p >= 0:
        p = _name_rest(t, a, p, end)
    if p < 0:
        return _name_error(start, p)
    if p >= end:
        return start << 7 | PARTIAL
    if t[p] == _SEMI:
        return (p + 1) << 7 | PARAM_ENTITY_REF
    return p << 7 | INVALID


def _scan_pound_name(t: bytes, a: bytes, start: int, p: int, end: int):
    # p is after "#".
    if p >= end:
        return start << 7 | PARTIAL
    p = _name_start(t, a, p, end)
    if p >= 0:
        p = _name_rest(t, a, p, end)
    if p < 0:
        return _name_error(start, p)
    if p >= end:
        return start << 7 | AT_END | POUND_NAME
    kind = t[p]
    if (_CR <= kind <= _S or kind == _RPAR or kind == _GT or kind == _PERCNT
            or kind == _VERBAR):
        return p << 7 | POUND_NAME
    return p << 7 | INVALID


def _scan_literal(t: bytes, a: bytes, start: int, p: int, end: int, quote: int):
    # p is after the opening quote.
    while p < end:
        kind = t[p]
        if kind == quote:
            p += 1
            if p >= end:
                return start << 7 | AT_END | LITERAL
            kind = t[p]
            if (_CR <= kind <= _S or kind == _GT or kind == _PERCNT
                    or kind == _LSQB):
                return p << 7 | LITERAL
            return p << 7 | INVALID
        if kind > _LEADW:
            p += 1
        else:
            width = _char(t, a, p, end, kind)
            if width == 0:
                return start << 7 | PARTIAL_CHAR
            if width < 0:
                return p << 7 | INVALID
            p += width
    return start << 7 | PARTIAL


def _scan_token(t: bytes, a: bytes, start: int, end: int):
    """A name or name token of a declaration, with the mark that follows it."""
    p = start
    kind = t[p]
    if _WIDE_START <= kind <= _HEX:
        token = NAME
        p += 1
    elif _DIGIT <= kind <= _WIDE_NAME or kind == _COLON:
        token = NMTOKEN
        p += 1
    elif _LEAD2 <= kind <= _LEADW:
        token = NAME
        width = _name_char(t, a, p, end, kind, True)
        if width < 0:
            token = NMTOKEN
            width = _name_char(t, a, p, end, kind, False)
        if width == 0:
            return start << 7 | PARTIAL_CHAR
        if width < 0:
            return p << 7 | INVALID
        p += width
    else:
        return p << 7 | INVALID
    while True:
        p = _name_rest(t, a, p, end)
        if p < 0:
            return _name_error(start, p)
        if p >= end:
            return start << 7 | AT_END | token
        kind = t[p]
        if kind != _COLON:
            break
        p += 1
        if token == NAME:
            if p >= end:
                return start << 7 | PARTIAL
            token = PREFIXED_NAME
            kind = t[p]
            if _WIDE_START <= kind <= _WIDE_NAME:
                p += 1
            elif _LEAD2 <= kind <= _LEADW:
                width = _name_char(t, a, p, end, kind, False)
                if width == 0:
                    return start << 7 | PARTIAL_CHAR
                if width < 0:
                    return p << 7 | INVALID
                p += width
            elif kind == _WIDE:
                return p << 7 | INVALID
            else:
                token = NMTOKEN
        elif token == PREFIXED_NAME:
            token = NMTOKEN
    if (_CR <= kind <= _S or kind == _GT or kind == _RPAR or kind == _COMMA
            or kind == _VERBAR or kind == _LSQB or kind == _PERCNT):
        return p << 7 | token
    if token != NMTOKEN:
        if kind == _PLUS:
            return (p + 1) << 7 | NAME_PLUS
        if kind == _AST:
            return (p + 1) << 7 | NAME_ASTERISK
        if kind == _QUEST:
            return (p + 1) << 7 | NAME_QUESTION
    return p << 7 | INVALID


def prolog(t: bytes, a: bytes, p: int, end: int):
    """The next token outside the document element."""
    if p >= end:
        return p << 7 | NONE
    start = p
    kind = t[p]
    if _CR <= kind <= _S:
        if kind == _CR and p + 1 == end:
            return end << 7 | AT_END | PROLOG_S
        p += 1
        while p < end:
            kind = t[p]
            if kind == _CR:
                # The next input may begin with the line feed.
                if p + 1 == end:
                    break
            elif kind != _S and kind != _LF:
                break
            p += 1
        return p << 7 | PROLOG_S
    if kind == _LT:
        p += 1
        if p >= end:
            return start << 7 | PARTIAL
        kind = t[p]
        if kind == _EXCL:
            return _scan_declaration(t, a, start, p + 1, end)
        if kind == _QUEST:
            return _scan_pi(t, a, start, p + 1, end)
        if (_WIDE_START <= kind <= _HEX or _LEAD2 <= kind <= _LEADW
                or kind == _WIDE_NAME or kind == _WIDE):
            return start << 7 | INSTANCE_START
        return p << 7 | INVALID
    if kind == _QUOT or kind == _APOS:
        return _scan_literal(t, a, start, p + 1, end, kind)
    if kind == _GT:
        return (p + 1) << 7 | DECL_CLOSE
    if kind == _PERCNT:
        return _scan_percent(t, a, start, p + 1, end)
    if kind == _NUM:
        return _scan_pound_name(t, a, start, p + 1, end)
    if kind == _VERBAR:
        return (p + 1) << 7 | OR
    if kind == _COMMA:
        return (p + 1) << 7 | COMMA
    if kind == _LPAR:
        return (p + 1) << 7 | OPEN_PAREN
    if kind == _RPAR:
        p += 1
        if p >= end:
            return start << 7 | AT_END | CLOSE_PAREN
        kind = t[p]
        if kind == _AST:
            return (p + 1) << 7 | CLOSE_PAREN_ASTERISK
        if kind == _QUEST:
            return (p + 1) << 7 | CLOSE_PAREN_QUESTION
        if kind == _PLUS:
            return (p + 1) << 7 | CLOSE_PAREN_PLUS
        if (_CR <= kind <= _S or kind == _GT or kind == _COMMA
                or kind == _VERBAR or kind == _RPAR):
            return p << 7 | CLOSE_PAREN
        return p << 7 | INVALID
    if kind == _LSQB:
        return (p + 1) << 7 | OPEN_BRACKET
    if kind == _RSQB:
        p += 1
        if p >= end:
            return start << 7 | AT_END | CLOSE_BRACKET
        if a[p] == 0x5D:
            if end - p < 2:
                return start << 7 | PARTIAL
            if a[p + 1] == 0x3E:
                return (p + 2) << 7 | COND_SECT_CLOSE
        return p << 7 | CLOSE_BRACKET
    return _scan_token(t, a, start, end)


def attribute_value(t: bytes, a: bytes, p: int, end: int):
    """The next token of an attribute value that needs normalizing."""
    if p >= end:
        return p << 7 | NONE
    start = p
    while p < end:
        kind = t[p]
        if kind > _S or kind == _RSQB or kind < _AMP:
            p += 1
        elif p > start:
            if kind == _LT:
                return p << 7 | INVALID
            break
        elif kind == _S:
            return (p + 1) << 7 | ATTRIBUTE_VALUE_S
        elif kind == _LF:
            return (p + 1) << 7 | DATA_NEWLINE
        elif kind == _CR:
            p += 1
            if p >= end:
                return start << 7 | TRAILING_CR
            if t[p] == _LF:
                p += 1
            return p << 7 | DATA_NEWLINE
        elif kind == _AMP:
            return _scan_reference(t, a, start, p + 1, end)
        else:
            return p << 7 | INVALID
    return p << 7 | DATA_CHARS


def entity_value(t: bytes, a: bytes, p: int, end: int):
    """The next token of an entity's value."""
    if p >= end:
        return p << 7 | NONE
    start = p
    while p < end:
        kind = t[p]
        if (kind != _AMP and kind != _PERCNT and kind != _CR
                and kind != _LF):
            p += 1
        elif p > start:
            break
        elif kind == _LF:
            return (p + 1) << 7 | DATA_NEWLINE
        elif kind == _CR:
            p += 1
            if p >= end:
                return start << 7 | TRAILING_CR
            if t[p] == _LF:
                p += 1
            return p << 7 | DATA_NEWLINE
        elif kind == _AMP:
            return _scan_reference(t, a, start, p + 1, end)
        else:
            found = _scan_percent(t, a, start, p + 1, end)
            if found & 127 == PERCENT:
                return found >> 7 << 7 | INVALID
            return found
    return p << 7 | DATA_CHARS


def name_end(t: bytes, p: int):
    """Where the name that starts at p ends; the input holds more than the name."""
    while True:
        kind = t[p]
        if _COLON <= kind <= _WIDE or _TRAIL <= kind <= _LEADW:
            p += 1
        else:
            return p


def skip_space(t: bytes, p: int):
    while _CR <= t[p] <= _S:
        p += 1
    return p


def pseudo_attribute(t: bytes, a: bytes, p: int, end: int, chars):
    """Read a declaration field before its closing question mark at end.

    Return success, name and value offsets, and the next or offending unit.
    A negative name offset marks the end of the declaration.
    """
    if p == end:
        return True, -1, -1, -1, p
    if not _CR <= t[p] <= _S:
        return False, -1, -1, -1, p
    before = p
    name = p = skip_space(t, p + 1)
    if p == end:
        return True, -1, -1, -1, before
    while p < end:
        kind = t[p]
        if kind == _EQUALS or _CR <= kind <= _S:
            break
        code = a[p]
        if chars is not None:
            code = ord(chars[code])
        if code >= 128:
            return False, name, -1, -1, p
        p += 1
    name_end = p
    p = skip_space(t, p)
    if p == name or t[p] != _EQUALS:
        return False, name, name_end, -1, p
    p = skip_space(t, p + 1)
    quote = t[p]
    if quote != _QUOT and quote != _APOS:
        return False, name, name_end, -1, p
    p += 1
    value = p
    while p < end:
        kind = t[p]
        if kind == quote:
            return True, name, name_end, value, p + 1
        # Only ASCII letters, digits, period, underscore and hyphen. Without
        # namespace processing, the scanner classes a colon as a name start.
        if not _NMSTRT <= kind <= _MINUS or a[p] >= 128 or a[p] == 0x3A:
            break
        p += 1
    return False, name, name_end, value, p


def reference_number(a: bytes, p: int):
    """The code point of the character reference at p, or -1."""
    p += 2
    code = 0
    if a[p] == 0x78:
        p += 1
        while a[p] != 0x3B:
            digit = a[p]
            code = code << 4 | (digit - 0x30 if digit < 0x3A else (digit | 0x20) - 0x57)
            if code >= 0x110000:
                return -1
            p += 1
    else:
        while a[p] != 0x3B:
            code = code * 10 + a[p] - 0x30
            if code >= 0x110000:
                return -1
            p += 1
    return code if is_character(code) else -1


def bad_public_id(t: bytes, a: bytes, p: int, end: int):
    """The first position in a quoted public identifier that is not allowed."""
    p += 1
    end -= 1
    while p < end:
        kind = t[p]
        code = a[p]
        if kind == _S:
            if code == 0x09:
                return p
        elif kind == _NAME or kind == _NMSTRT:
            if code >= 0x80:
                return p
        elif not (_EQUALS <= kind <= _NUM or _HEX <= kind <= _DIGIT
                  or kind == _MINUS or kind == _APOS or kind == _COLON
                  or _PERCNT <= kind <= _COMMA or kind == _CR or kind == _LF
                  or code == 0x24 or code == 0x40):
            return p
        p += 1
    return -1


def advance(t: bytes, p: int, end: int, line: int, column: int):
    """The line and column after the units from p to end."""
    last = t.rfind(_LF, p, end)
    if t.find(_CR, p, end) >= 0:
        line += (t.count(_LF, p, end) + t.count(_CR, p, end)
                 - t.count(b"\x0a\x0b", p, end))
        last = max(last, t.rfind(_CR, p, end))
    elif last >= 0:
        line += t.count(_LF, p, end)
    if last >= 0:
        p = last + 1
        column = 0
    return line, column + end - p - t.count(_TRAIL, p, end)
