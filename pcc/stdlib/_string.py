"""The parsers behind ``string.Formatter``, which CPython writes in C
(Objects/stringlib/unicode_format.h).
"""
from __future__ import annotations

# CPython has these functions in C.
__pcc_builtin_functions__ = True


def _index(text):
    """The number that ``text`` writes, or -1."""
    if not text:
        return -1
    number = 0
    for char in text:
        digit = -1
        if "0" <= char <= "9":
            digit = ord(char) - 48
        elif char.isdecimal():
            digit = int(char)
        if digit < 0:
            return -1
        if number > (9223372036854775807 - digit) // 10:
            raise ValueError("Too many decimal digits in format string")
        number = number * 10 + digit
    return number


class formatteriterator:
    """The iterator of formatter_parser()."""

    __module__ = "_string"

    def __init__(self, text):
        self._text = text
        self._at = 0

    def __iter__(self):
        return self

    def __next__(self):
        text = self._text
        size = len(text)
        start = at = self._at
        if at >= size:
            raise StopIteration
        char = ""
        while at < size:
            char = text[at]
            at += 1
            if char == "{" or char == "}":
                break
        follows = char if char == "{" or char == "}" else ""
        end = at
        if follows:
            if follows == "}" and (at >= size or text[at] != "}"):
                self._at = at
                raise ValueError("Single '}' encountered in format string")
            if at >= size:
                self._at = at
                raise ValueError("Single '{' encountered in format string")
            if text[at] == follows:
                at += 1  # an escaped brace is part of the literal text
                follows = ""
            else:
                end -= 1
        self._at = at
        literal = text[start:end]
        if not follows:
            return literal, None, None, None
        return self._field(literal)

    def _field(self, literal):
        text = self._text
        size = len(text)
        start = at = self._at
        self._at = size
        char = ""
        while at < size:
            char = text[at]
            at += 1
            if char == "{":
                raise ValueError("unexpected '{' in field name")
            if char == "[":
                while at < size and text[at] != "]":
                    at += 1
            elif char == "}" or char == ":" or char == "!":
                break
        name = text[start:at - 1]
        if char == "}":
            self._at = at
            return literal, name, "", None
        if char != "!" and char != ":":
            raise ValueError("expected '}' before end of string")
        conversion = None
        if char == "!":
            if at >= size:
                raise ValueError("end of string while looking for conversion specifier")
            conversion = text[at]
            at += 1
            if at < size:
                char = text[at]
                at += 1
                if char == "}":
                    self._at = at
                    return literal, name, "", conversion
                if char != ":":
                    raise ValueError("expected ':' after conversion specifier")
        start = at
        depth = 1
        while at < size:
            char = text[at]
            at += 1
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    self._at = at
                    return literal, name, text[start:at - 1], conversion
        raise ValueError("unmatched '{' in format spec")


class fieldnameiterator:
    """The iterator over the accessors of a field name."""

    __module__ = "_string"

    def __init__(self, text, at):
        self._text = text
        self._at = at

    def __iter__(self):
        return self

    def __next__(self):
        text = self._text
        size = len(text)
        at = self._at
        if at >= size:
            raise StopIteration
        char = text[at]
        at += 1
        start = at
        if char == ".":
            while at < size and text[at] != "." and text[at] != "[":
                at += 1
            self._at = at
            name = text[start:at]
            if not name:
                raise ValueError("Empty attribute in format string")
            return True, name
        self._at = at
        if char != "[":
            raise ValueError("Only '.' or '[' may follow ']' in format field specifier")
        while at < size and text[at] != "]":
            at += 1
        if at >= size:
            self._at = at
            raise ValueError("Missing ']' in format string")
        self._at = at + 1
        name = text[start:at]
        number = _index(name)
        if not name:
            raise ValueError("Empty attribute in format string")
        return False, number if number >= 0 else name


def _text(value):
    if not isinstance(value, str):
        raise TypeError("expected str, got " + type(value).__name__)
    return value


def formatter_parser(text, /):
    """parse the argument as a format string"""
    return formatteriterator(_text(text))


def formatter_field_name_split(name, /):
    """split the argument as a field name"""
    _text(name)
    at = 0
    while at < len(name) and name[at] != "." and name[at] != "[":
        at += 1
    first = name[:at]
    number = _index(first)
    return number if number >= 0 else first, fieldnameiterator(name, at)
