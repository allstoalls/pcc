"""Scala 2.13 lexical subset with source coordinates for the shared type checker."""
from bisect import bisect_right
import re

from pcc.frontends.java.source_syntax import Token


class ScalaError(ValueError):
    """A source error or a specific capability missing from the Scala frontend."""

    def __init__(self, message, *, code=None):
        super().__init__(message)
        self.code = code


def fail(token, reason, gap=None):
    message = f"{token.filename}:{token.line}:{token.column}: {reason}"
    raise ScalaError(message, code="scala.unsupported." + gap if gap else None)


_WORD = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_NUMBER = re.compile(r"[0-9]+[lL]?")
_OPERATOR = re.compile(r"[!#%&*+/:<=>?@\\^|~-]+")
_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "'": "'", "\\": "\\"}


def _string(text, start, token):
    if text.startswith('"""', start):
        fail(token, "multi-line string literal", "multiline-string")
    result = []
    index = start + 1
    while index < len(text):
        char = text[index]
        index += 1
        if char == '"':
            raw = "".join(result).encode("utf-16-le", "surrogatepass")
            return index, tuple(raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2))
        if char in "\r\n":
            break
        if char == "\\":
            if index == len(text) or text[index] not in _ESCAPES:
                fail(token, "unsupported escape in string literal", "string-escape")
            char = _ESCAPES[text[index]]
            index += 1
        result.append(char)
    fail(token, "unterminated string literal")


def tokenize(source, filename):
    """Keep newlines observable for semicolon inference, including inside nested comments."""
    if not isinstance(source, str) or not isinstance(filename, str):
        raise ScalaError("Scala source and filename must be text")
    if len(source) > 1_048_576:
        raise ScalaError("Scala source exceeds the 1 MiB input limit", code="scala.unsupported.source-size")
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    starts = [0] + [i + 1 for i, char in enumerate(text) if char == "\n"]
    tokens = []
    index = 0
    while index < len(text):
        char = text[index]
        if char in " \t\n\f":
            index += 1
            continue
        if text.startswith("//", index):
            end = text.find("\n", index)
            index = len(text) if end == -1 else end
            continue
        line = bisect_right(starts, index)
        column = index - starts[line - 1] + 1
        first = Token(char, filename, line, column)
        if text.startswith("/*", index):
            depth = 1
            index += 2
            while depth and index < len(text):
                if text.startswith("/*", index):
                    depth += 1
                    index += 2
                elif text.startswith("*/", index):
                    depth -= 1
                    index += 2
                else:
                    index += 1
            if depth:
                fail(first, "unterminated block comment")
            continue
        start, units = index, None
        if char == '"':
            index, units = _string(text, start, first)
        elif char in "{}[]();,.":
            index += 1
        else:
            match = _WORD.match(text, index) or _NUMBER.match(text, index) or _OPERATOR.match(text, index)
            if match is None:
                fail(first, "unsupported character " + repr(char), "token")
            index = match.end()
            if char == "0" and index > start + 1 and text[start + 1].isdigit():
                fail(first, "leading zero in decimal integer literal", "integer-literal")
        tokens.append(Token(text[start:index], filename, line, column, units))
    tokens.append(Token("<eof>", filename, len(starts), len(text) - starts[-1] + 1))
    return tokens
