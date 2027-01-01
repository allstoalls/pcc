"""Token trees of Rust source (Reference: lexical structure).

A delimited sequence is one token, a `Group`. A macro therefore matches and
copies trees, and the body of a function stays unread until something needs it.
"""
from __future__ import annotations

import re
from bisect import bisect_right

IDENT, LIFETIME, LITERAL, PUNCT, GROUP, END = "identifier", "lifetime", "literal", "punctuation", "group", "end"


class RustError(ValueError):
    """A diagnostic with the place in the source that it is about."""

    def __init__(self, message, pos=0, code="rust.error"):
        super().__init__(message)
        self.message, self.pos, self.code, self.notes = message, pos, code, []

    def __str__(self):
        return "\n".join([SOURCES.describe(self.pos) + ": " + self.message, *self.notes])


class Unsupported(RustError):
    """Valid Rust that this compiler does not implement yet."""

    def __init__(self, message, pos=0):
        super().__init__(message + " is not implemented", pos, "rust.unsupported")


class Sources:
    """The texts of all files. A position is one number: the start of the file plus the offset in it."""

    def __init__(self):
        self.starts, self.files, self.end = [], [], 1

    def add(self, name, text):
        start = self.end
        self.starts.append(start)
        self.files.append((name, text))
        self.end += len(text) + 1
        return start

    def find(self, pos):
        """The name of the file, the line and the column of a position."""
        index = bisect_right(self.starts, pos) - 1
        if index < 0:
            return "<generated>", 0, 0
        name, text = self.files[index]
        offset = pos - self.starts[index]
        return name, text.count("\n", 0, offset) + 1, offset - (text.rfind("\n", 0, offset) + 1) + 1

    def describe(self, pos):
        return "%s:%d:%d" % self.find(pos)


SOURCES = Sources()


class Token:
    """`text` is the spelling, and `value` what a literal means: its kind, its value and its suffix.

    `mark` tells which expansion wrote an identifier (0 for the source itself).
    """
    __slots__ = ("kind", "text", "pos", "mark", "value")

    def __init__(self, kind, text, pos, mark=0, value=None):
        self.kind, self.text, self.pos, self.mark, self.value = kind, text, pos, mark, value

    def __repr__(self):
        return self.text


class Group:
    """A sequence between delimiters. The one around the match of a macro fragment has none: `delimiter` is ""."""
    __slots__ = ("kind", "text", "pos", "mark", "value", "delimiter", "items", "close")

    def __init__(self, delimiter, items, pos, close, fragment=None):
        self.kind, self.text, self.pos, self.mark, self.value = GROUP, delimiter, pos, 0, fragment
        self.delimiter, self.items, self.close = delimiter, items, close

    def __repr__(self):
        return self.delimiter + " ".join(map(repr, self.items)) + CLOSING.get(self.delimiter, "")


CLOSING = {"(": ")", "[": "]", "{": "}"}
_WORD = r"[^\W\d]\w*"
_SUFFIX = r"(?:" + _WORD + r")?"
_SCANNER = re.compile(r"""
    (?P<space>\s+)
  | (?P<comment>//[^\n]*)
  | (?P<block>/\*)
  | (?P<raw>(?:br|cr|r)(?P<hashes>\#*)"(?P<rawtext>.*?)"(?P=hashes)(?P<rawsuffix>SUFFIX))
  | (?P<string>(?P<stringkind>[bc]?)"(?P<text>(?:[^"\\]|\\.)*)"(?P<stringsuffix>SUFFIX))
  | (?P<char>(?P<charkind>b?)'(?P<chartext>[^'\\\n]|\\(?:[^xu]|x[0-9a-fA-F]{2}|u\{[0-9a-fA-F_]+\}))'(?P<charsuffix>SUFFIX))
  | (?P<lifetime>'(?:r\#)?WORD)
  | (?P<rawword>r\#WORD)
  | (?P<word>WORD)
  | (?P<number>0x[0-9a-fA-F_]*|0o[0-7_]*|0b[01_]*
      |[0-9][0-9_]*(?:\.(?![._]|[^\W\d])(?:[0-9][0-9_]*)?)?(?:[eE][+-]?_*[0-9][0-9_]*)?)(?P<numbersuffix>SUFFIX)
  | (?P<punct><<=|>>=|\.\.\.|\.\.=|::|->|=>|<-|==|!=|<=|>=|&&|\|\||\+=|-=|\*=|/=|%=|\^=|&=|\|=|<<|>>|\.\.|[-+*/%^!&|=<>@.,;:\#$?~])
  | (?P<open>[(\[{])
  | (?P<close>[)\]}])
""".replace("SUFFIX", _SUFFIX).replace("WORD", _WORD), re.X | re.S)
_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "0": "\0", "'": "'", '"': '"'}
_ESCAPE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|u\{([0-9a-fA-F_]+)\}|\n\s*|(.))", re.S)
_COMMENT_EDGE = re.compile(r"/\*|\*/")


def _unescape(text, pos, octets):
    """The characters of a literal, or its bytes if it is one of bytes or a C string."""
    if "\\" not in text:
        return text.encode() if octets else text
    parts, at = [], 0

    def add(piece):
        parts.append(piece.encode() if octets else piece)
    for match in _ESCAPE.finditer(text):
        add(text[at:match.start()])
        at = match.end()
        two, code, one = match.groups()
        if two is not None:
            value = int(two, 16)
            if octets:
                parts.append(bytes((value,)))
            elif value > 0x7F:
                raise RustError("this escape must be at most \\x7F", pos)
            else:
                parts.append(chr(value))
        elif code is not None:
            value = int(code.replace("_", ""), 16)
            if value > 0x10FFFF or 0xD800 <= value < 0xE000:
                raise RustError("this is not the number of a character", pos)
            add(chr(value))
        elif one is not None:
            if one not in _ESCAPES:
                raise RustError("unknown character escape `" + one + "`", pos)
            add(_ESCAPES[one])
    add(text[at:])
    return (b"" if octets else "").join(parts)


def _number(text, suffix):
    base = {"0x": 16, "0o": 8, "0b": 2}.get(text[:2], 10)
    digits = text.replace("_", "")
    if base == 10 and ("." in digits or "e" in digits or "E" in digits or suffix in ("f32", "f64")):
        return "float", digits, suffix
    return "integer", int(digits[2:] if base != 10 else digits, base), suffix


def _after_block(source, at, pos):
    depth = 1
    while depth:
        edge = _COMMENT_EDGE.search(source, at)
        if edge is None:
            raise RustError("unterminated block comment", pos)
        depth += 1 if edge.group() == "/*" else -1
        at = edge.end()
    return at


def literal_text(value):
    """The source text of a literal that no source holds."""
    kind, value, suffix = value
    if kind == "string":
        return '"' + value.translate(_ESCAPED) + '"'
    if kind == "bool":
        return "true" if value else "false"
    if kind == "char":
        return "'" + chr(value) + "'"
    return str(value) + suffix


_ESCAPED = str.maketrans({'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\0": "\\0"})


def _documentation(text, inner, pos):
    """`/// text` means `#[doc = "text"]`."""
    items = [Token(IDENT, "doc", pos), Token(PUNCT, "=", pos), Token(LITERAL, literal_text(("string", text, "")), pos, 0, ("string", text, ""))]
    return [Token(PUNCT, "#", pos), *([Token(PUNCT, "!", pos)] if inner else []), Group("[", items, pos, pos)]


def _literal(kind, match, pos):
    """The token of a literal that the scanner has found."""
    if kind == "numbersuffix":
        value = _number(match["number"], match["numbersuffix"])
    elif kind == "string":
        what = {"": "string", "b": "bytes", "c": "c string"}[match["stringkind"]]
        value = what, _unescape(match["text"].replace("\r\n", "\n"), pos, what != "string"), match["stringsuffix"]
    elif kind == "raw":
        what = {"r": "string", "b": "bytes", "c": "c string"}[match.group()[0]]
        text = match["rawtext"].replace("\r\n", "\n")
        value = what, text if what == "string" else text.encode(), match["rawsuffix"]
    else:
        octet = match["charkind"] == "b"
        text = _unescape(match["chartext"], pos, octet)
        value = ("byte", text[0], "") if octet else ("char", ord(text), "")
    return Token(LITERAL, match.group(), pos, 0, value)


def literal_token(text, pos):
    """The token of a literal that no file has."""
    match = _SCANNER.match(text)
    if match is None or match.end() != len(text) or match.lastgroup not in ("numbersuffix", "string", "raw", "char"):
        raise RustError("`" + text + "` is not a literal", pos)
    return _literal(match.lastgroup, match, pos)


def tokenize(name, source):
    """The token trees of a file."""
    base, at, size = SOURCES.add(name, source), 0, len(source)
    if source.startswith("\ufeff"):
        at = 1
    if source.startswith("#!", at) and not re.match(r"#!\s*\[", source[at:]):
        at = source.find("\n", at) if "\n" in source else size
    items, enclosing, scan = [], [], _SCANNER.match
    while at < size:
        match = scan(source, at)
        pos = base + at
        if match is None:
            raise RustError("unknown start of a token: " + repr(source[at]), pos)
        kind, at = match.lastgroup, match.end()  # A group closes after the groups in it.
        if kind == "space":
            continue
        if kind == "word":
            items.append(Token(IDENT, match.group(), pos))
        elif kind == "punct":
            items.append(Token(PUNCT, match.group(), pos))
        elif kind == "open":
            enclosing.append((items, match.group(), pos))
            items = []
        elif kind == "close":
            if not enclosing or CLOSING[enclosing[-1][1]] != match.group():
                raise RustError("mismatched closing delimiter `" + match.group() + "`", pos)
            inside = items
            items, delimiter, start = enclosing.pop()
            items.append(Group(delimiter, inside, start, pos))
        elif kind == "comment":
            text = match.group()
            if text.startswith("///") and not text.startswith("////") or text.startswith("//!"):
                items += _documentation(text[3:].rstrip("\r"), text[2] == "!", pos)
        elif kind == "block":
            end = _after_block(source, at, pos)
            text = source[at:end - 2]
            if text.startswith("!") or text.startswith("*") and not text.startswith("**") and len(text) > 1:
                items += _documentation(text[1:], text[0] == "!", pos)
            at = end
        elif kind in ("numbersuffix", "string", "raw", "char"):
            items.append(_literal(kind, match, pos))
        elif kind == "lifetime":
            items.append(Token(LIFETIME, match.group().replace("r#", ""), pos))
        else:  # A raw identifier is never a keyword. The mark in its value tells so.
            items.append(Token(IDENT, match.group()[2:], pos, 0, "raw"))
    if enclosing:
        raise RustError("this delimiter is never closed", enclosing[-1][2])
    return items
