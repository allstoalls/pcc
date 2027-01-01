"""The tokens of Go source files, read as the parser asks for them (https://go.dev/ref/spec#Lexical_elements)."""
from __future__ import annotations

import bisect
import re
import unicodedata


class GoError(ValueError):
    """A program that Go rejects, or a form that this frontend does not have yet."""

    def __init__(self, message, file=None, pos=None):
        self.message, self.file, self.pos = message, file, pos
        super().__init__(message if file is None else file.place(pos) + ": " + message)

    def at(self, file, pos):
        """The same error with its place, if it does not have one."""
        return self if self.file is not None else type(self)(self.message, file, pos if self.pos is None else self.pos)


class Unsupported(GoError):
    pass


KEYWORDS = frozenset("""break case chan const continue default defer else fallthrough for func go goto if import
interface map package range return select struct switch type var""".split())

_OPERATORS = sorted("""<<= >>= &^= ... == != <= >= := ++ -- && || << >> &^ += -= *= /= %= &= |= ^= <- + - * / % & | ^
! < > = ( ) [ ] { } , ; : . ~""".split(), key=len, reverse=True)

_TOKEN = re.compile(r"""
    (?P<space>[ \t\r]+)
  | (?P<name>[^\W\d]\w*)
  | (?P<number>(?:0[xX][0-9a-fA-F_]*(?:\.[0-9a-fA-F_]*)?(?:[pP][+-]?[0-9_]+)?|0[bBoO][0-9_]+
        |(?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9_]+)?)i?)
  | (?P<string>"(?:[^"\\\n]|\\.)*")
  | (?P<raw>`[^`]*`)
  | (?P<rune>'(?:[^'\\\n]|\\(?:x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|[0-7]{3}|.))')
  | (?P<line>\n)
  | (?P<comment>//[^\n]*)
  | (?P<block>/\*.*?\*/)
  | (?P<operator>""" + "|".join(map(re.escape, _OPERATORS)) + r""")
""", re.VERBOSE | re.DOTALL)

# What can hide a brace, and the braces.
_BRACES = re.compile(r""""(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.[^'\n]*)'|`[^`]*`|//[^\n]*|/\*.*?\*/|[{}]""", re.DOTALL)

_ENDS = frozenset(("break", "continue", "fallthrough", "return", "++", "--", ")", "]", "}"))

_ESCAPES = {"a": 7, "b": 8, "f": 12, "n": 10, "r": 13, "t": 9, "v": 11, "\\": 92, "'": 39, '"': 34}


class File:
    """One source file. A position in it is an offset in its text."""

    def __init__(self, path, text):
        if text.startswith("\ufeff"):
            text = text[1:]
        self.path, self.text = path, text
        self._lines = None
        self.package = None
        self.imports = {}
        self.index = -1

    def line(self, pos):
        if self._lines is None:
            self._lines = [m.end() for m in re.finditer("\n", self.text)]
        return bisect.bisect_right(self._lines, pos or 0) + 1

    def column(self, pos):
        return len(self.text[self.text.rfind("\n", 0, pos) + 1:pos].encode()) + 1

    def place(self, pos):
        return self.path if pos is None else "%s:%d:%d" % (self.path, self.line(pos), self.column(pos))

    def __reduce__(self):
        return File, (self.path, self.text)


class Scanner:
    """`kind` and `value` are the token at `pos`. The kinds are name, number, string, rune and end; a keyword or an
    operator is its own kind."""

    def __init__(self, file, start=0, stop=None):
        self.file, self.text = file, file.text
        self.stop = len(file.text) if stop is None else stop
        self.end = start  # Where the next token is looked for.
        self.kind, self.value, self.pos = "", None, start
        self.newline = False  # Whether a line that ends here ends a statement.
        self.next()

    def state(self):
        return self.end, self.kind, self.value, self.pos, self.newline

    def restore(self, state):
        self.end, self.kind, self.value, self.pos, self.newline = state

    def next(self):
        text, at, stop, newline = self.text, self.end, self.stop, self.newline
        match = _TOKEN.match
        while True:
            if at >= stop:
                self.pos = self.end = at
                self.kind, self.value, self.newline = (";", "\n", False) if newline else ("end", None, False)
                return
            found = match(text, at)
            if found is None:
                if newline and text[at] == "\n":
                    break
                raise GoError("invalid character or literal %r" % text[at:at + 12], self.file, at)
            group = found.lastgroup
            if group == "space" or group == "comment":
                at = found.end()
                continue
            if group == "line" or group == "block" and "\n" in found[0]:
                if newline:
                    self.pos, self.end = at, found.end()
                    self.kind, self.value, self.newline = ";", "\n", False
                    return
                at = found.end()
                continue
            if group == "block":
                at = found.end()
                continue
            value = found[0]
            self.pos, self.end = at, found.end()
            if group == "name":
                if value in KEYWORDS:
                    self.kind, self.newline = value, value in _ENDS
                else:
                    self.kind, self.newline = "name", True
                self.value = value
                return
            if group == "operator":
                self.kind, self.newline = value, value in _ENDS
                self.value = value
                return
            self.kind, self.value, self.newline = "string" if group == "raw" else group, value, True
            return

    def skip_braces(self):
        """Go behind the `}` of the `{` at hand, and answer where both are."""
        start, depth = self.pos, 0
        for found in _BRACES.finditer(self.text, start, self.stop):
            value = found[0]
            if value == "{":
                depth += 1
            elif value == "}":
                depth -= 1
                if not depth:
                    self.end, self.newline = found.end(), True
                    self.next()
                    return start, found.end()
        raise GoError("a block without an end", self.file, start)


def exported(name):
    first = name[0]
    return "A" <= first <= "Z" if first < "\x80" else unicodedata.category(first) == "Lu"


def string_bytes(literal):
    """The bytes of a string literal."""
    if literal[0] == "`":
        return literal[1:-1].replace("\r", "").encode("utf-8", "surrogatepass")
    body = literal[1:-1]
    if "\\" not in body:
        return body.encode()
    result, at = bytearray(), 0
    while at < len(body):
        slash = body.find("\\", at)
        if slash < 0:
            result += body[at:].encode()
            break
        result += body[at:slash].encode()
        value, at, wide = _escape(body, slash)
        result += chr(value).encode() if wide else bytes((value,))
    return bytes(result)


def _escape(body, slash):
    """The value of the escape at `slash`, where it ends, and whether it names a character and not a byte."""
    sign = body[slash + 1]
    if sign in _ESCAPES:
        return _ESCAPES[sign], slash + 2, False
    if sign == "x":
        return int(body[slash + 2:slash + 4], 16), slash + 4, False
    if sign == "u":
        return int(body[slash + 2:slash + 6], 16), slash + 6, True
    if sign == "U":
        return int(body[slash + 2:slash + 10], 16), slash + 10, True
    return int(body[slash + 1:slash + 4], 8), slash + 4, False


def rune_value(literal):
    body = literal[1:-1]
    return _escape(body, 0)[0] if body[0] == "\\" else ord(body)
