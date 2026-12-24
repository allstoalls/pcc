"""TypeScript tokens, read one at a time on request of the parser.

The lexical grammar depends on the syntactic context (ECMAScript 12): a `/`
starts a division or a regular expression, a `}` ends a block or a template
hole, and a `>` closes type arguments or starts `>>=`. `scan` reads the common
case and the parser asks for the other one with a `rescan_*` method.

A string value is the sequence of UTF-16 code units of the literal: surrogate
pairs are joined to one character and lone surrogates stay as they are, so
`value.encode("utf-16-le", "surrogatepass")` gives the exact units.
"""
from ..source_tree import SourceError, Token

RESERVED_WORDS = frozenset(
    "break case catch class const continue debugger default delete do else enum export extends false finally for "
    "function if import in instanceof new null return super switch this throw true try typeof var void while "
    "with".split())

# The spellings that start with a character, longest first. `>` is always read
# alone: only an expression may join it with what follows.
PUNCTUATORS = {}
for _spelling in ("... ===  !== **= <<= &&= ||= ??= => == != <= ++ -- << ** && || ?? ?. += -= *= /= %= &= |= ^= "
                  "{ } ( ) [ ] . ; , < > + - * / % & | ^ ! ~ ? : = @").split():
    PUNCTUATORS.setdefault(_spelling[0], []).append(_spelling)

GREATER_SPELLINGS = (">>>=", ">>>", ">>=", ">>", ">=", ">")

DIGITS = frozenset("0123456789")
RADIX_DIGITS = {
    "x": frozenset("0123456789abcdefABCDEF"),
    "o": frozenset("01234567"),
    "b": frozenset("01"),
}
RADIXES = {"x": 16, "o": 8, "b": 2}
NAME_START = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ$_")
NAME_PART = NAME_START | DIGITS
LINE_ENDS = frozenset("\n\r\u2028\u2029")
SPACES = frozenset("\t\v\f \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f"
                   "\u205f\u3000\ufeff")
SIMPLE_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r"}
REGULAR_EXPRESSION_FLAGS = "dgimsuvy"


def starts_name(character):
    """Whether a name can start with the character (ID_Start, `$`, `_`)."""
    if character < "\x80":
        return character in NAME_START
    # str.isidentifier() follows XID_Start, which leaves out some letters.
    return character.isidentifier() or character.isalpha() and character != "\u2e2f" or character in "\u309b\u309c"


def continues_name(character):
    """Whether a name can go on with the character (ID_Continue, `$`, joiners)."""
    if character < "\x80":
        return character in NAME_PART
    return character in "\u200c\u200d" or ("a" + character).isidentifier() or starts_name(character)


def join_surrogates(text):
    """The text with every high surrogate and the low surrogate after it joined."""
    joined, index = [], 0
    while index < len(text):
        character = text[index]
        if "\ud800" <= character <= "\udbff" and index + 1 < len(text) and "\udc00" <= text[index + 1] <= "\udfff":
            character = chr(0x10000 + (ord(character) - 0xD800) * 0x400 + ord(text[index + 1]) - 0xDC00)
            index += 1
        joined.append(character)
        index += 1
    return "".join(joined)


class Scanner:
    """The token at a position of the text. `start` and `offset` are the ends of the last token read."""

    def __init__(self, source):
        self.source = source
        self.text = source.text
        self.size = len(source.text)
        self.start = 0
        self.offset = 0
        if self.text.startswith("#!"):
            self.offset = self.line_end(0)

    def error(self, offset, message):
        return SourceError(self.source.position(offset), message)

    def line_end(self, offset):
        while offset < self.size and self.text[offset] not in LINE_ENDS:
            offset += 1
        return offset

    # Tokens.

    def scan(self):
        """The next token. `/` is an operator, `}` a punctuator and `>` stands alone."""
        text, size = self.text, self.size
        offset = before = self.offset
        first = before == 0
        while offset < size:
            character = text[offset]
            if character == " " or character in SPACES:
                offset += 1
            elif character in LINE_ENDS:
                first = True
                offset += 1
            elif character == "/" and text.startswith("//", offset):
                offset = self.line_end(offset)
            elif character == "/" and text.startswith("/*", offset):
                end = text.find("*/", offset + 2)
                if end < 0:
                    raise self.error(offset, "unterminated comment")
                first = first or self.has_line_end(offset, end)
                offset = end + 2
            else:
                break
        spaced = offset > before
        self.start = offset
        if offset >= size:
            self.offset = offset
            return Token("end", "", self.source.position(offset), None, spaced, first)
        if character in NAME_START:
            end = offset + 1
            while end < size and text[end] in NAME_PART:
                end += 1
            if end == size or text[end] < "\x80" and text[end] != "\\":
                self.offset = end
                word = text[offset:end]
                kind = "reserved" if word in RESERVED_WORDS else "name"
                return Token(kind, word, self.source.position(offset), None, spaced, first)
            return self.long_name("name", offset, spaced, first)
        if character in DIGITS or character == "." and text[offset + 1:offset + 2] in DIGITS:
            return self.number(offset, spaced, first)
        if character == '"' or character == "'":
            return self.string(offset, spaced, first)
        if character == "`":
            return self.template(offset, spaced, first)
        for spelling in PUNCTUATORS.get(character, ()):
            if text.startswith(spelling, offset):
                if spelling == "?." and text[offset + 2:offset + 3] in DIGITS:
                    continue  # `a?.5:b` is a conditional expression.
                self.offset = offset + len(spelling)
                return Token("punctuator", spelling, self.source.position(offset), None, spaced, first)
        if character == "#" and offset + 1 < size and (text[offset + 1] == "\\" or starts_name(text[offset + 1])):
            return self.long_name("private_name", offset, spaced, first)
        if character == "\\" or starts_name(character):
            return self.long_name("name", offset, spaced, first)
        raise self.error(offset, f"unexpected character {character!r}")

    def has_line_end(self, start, end):
        return any(self.text.find(character, start, end) >= 0 for character in LINE_ENDS)

    def token(self, kind, end, value, spaced, first):
        self.offset = end
        return Token(kind, self.text[self.start:end], self.source.position(self.start), value, spaced, first)

    def rescan_greater(self, token):
        """The operator that starts with the `>` just read."""
        for spelling in GREATER_SPELLINGS:
            if self.text.startswith(spelling, self.start):
                return self.token("punctuator", self.start + len(spelling), None, token.spaced, token.first)
        raise self.error(self.start, "expected '>'")

    def rescan_less(self, token):
        """The first `<` of the `<<` just read."""
        return self.token("punctuator", self.start + 1, None, token.spaced, token.first)

    def rescan_template(self, token):
        """The template text after the `}` just read."""
        return self.template(self.start, token.spaced, token.first)

    def rescan_regular_expression(self, token):
        """The regular expression that starts with the `/` or `/=` just read. Its value is (pattern, flags)."""
        text, start = self.text, self.start
        offset, in_class = start + 1, False
        while True:
            if offset >= self.size or text[offset] in LINE_ENDS:
                raise self.error(start, "unterminated regular expression")
            character = text[offset]
            if character == "\\":
                offset += 1
                if offset >= self.size or text[offset] in LINE_ENDS:
                    raise self.error(start, "unterminated regular expression")
            elif character == "[":
                in_class = True
            elif character == "]":
                in_class = False
            elif character == "/" and not in_class:
                break
            offset += 1
        end = offset + 1
        while end < self.size and continues_name(text[end]):
            flag = text[end]
            if flag not in REGULAR_EXPRESSION_FLAGS:
                raise self.error(end, f"unknown regular expression flag {flag!r}")
            if flag in text[offset + 1:end]:
                raise self.error(end, f"repeated regular expression flag {flag!r}")
            end += 1
        flags = text[offset + 1:end]
        if "u" in flags and "v" in flags:
            raise self.error(offset + 1, "the regular expression flags 'u' and 'v' exclude each other")
        return self.token("regular_expression", end, (text[start + 1:offset], flags), token.spaced, token.first)

    # Names.

    def long_name(self, kind, start, spaced, first):
        """A name with an escape or a character outside ASCII, or a private name with its `#`.

        The value is the decoded name if the spelling has an escape. A reserved
        word stays reserved then, but the spelling no longer matches a keyword.
        """
        text, offset = self.text, start
        decoded, escaped = [], False
        if kind == "private_name":
            decoded.append("#")
            offset += 1
        at_start = True
        while offset < self.size:
            character, end = text[offset], offset + 1
            if character == "\\":
                if not text.startswith("u", end):
                    raise self.error(offset, "expected a Unicode escape in a name")
                character, end = self.unicode_escape(offset)
                escaped = True
                if not (starts_name(character) if at_start else continues_name(character)):
                    raise self.error(offset, "the escaped character cannot be part of a name")
            elif not (starts_name(character) if at_start else continues_name(character)):
                break
            decoded.append(character)
            offset, at_start = end, False
        name = "".join(decoded)
        if kind == "name" and name in RESERVED_WORDS:
            kind = "reserved"
        return self.token(kind, offset, name if escaped else None, spaced, first)

    # Numbers.

    def digits(self, offset, allowed):
        """The end of the digits at the offset. A `_` stands between two digits."""
        text, start = self.text, offset
        while offset < self.size:
            if text[offset] == "_":
                if offset == start or text[offset - 1] == "_" or text[offset + 1:offset + 2] not in allowed:
                    raise self.error(offset, "a numeric separator needs a digit on both sides")
            elif text[offset] not in allowed:
                break
            offset += 1
        return offset

    def number(self, start, spaced, first):
        """A number, whose value is a float, or a bigint, whose value is an int."""
        text = self.text
        radix = text[start + 1:start + 2].lower() if text[start] == "0" else ""
        if radix in RADIXES:
            end = self.digits(start + 2, RADIX_DIGITS[radix])
            if end == start + 2:
                raise self.error(end, "expected a digit")
            integer = int(text[start + 2:end].replace("_", ""), RADIXES[radix])
            if text.startswith("n", end):
                return self.finish_number("bigint", end + 1, integer, spaced, first)
            try:
                value = float(integer)
            except OverflowError:
                value = float("inf")
            return self.finish_number("number", end, value, spaced, first)
        if radix in DIGITS or radix == "_":
            raise self.error(start, "a decimal number cannot start with 0")
        end = self.digits(start, DIGITS)
        if text.startswith("n", end):
            return self.finish_number("bigint", end + 1, int(text[start:end].replace("_", "")), spaced, first)
        if text.startswith(".", end):
            end = self.digits(end + 1, DIGITS)
        if text[end:end + 1] in ("e", "E"):
            exponent = end + 1
            if text[exponent:exponent + 1] in ("+", "-"):
                exponent += 1
            end = self.digits(exponent, DIGITS)
            if end == exponent:
                raise self.error(end, "expected a digit")
        return self.finish_number("number", end, float(text[start:end].replace("_", "")), spaced, first)

    def finish_number(self, kind, end, value, spaced, first):
        if end < self.size and (self.text[end] == "\\" or continues_name(self.text[end])):
            raise self.error(end, "a name cannot directly follow a number")
        return self.token(kind, end, value, spaced, first)

    # Strings and templates.

    def unicode_escape(self, offset):
        """The character of the `\\uXXXX` or `\\u{X}` escape at the offset, and the offset after it."""
        text = self.text
        if text.startswith("{", offset + 2):
            end = offset + 3
            while end < self.size and text[end] in RADIX_DIGITS["x"]:
                end += 1
            if end == offset + 3 or not text.startswith("}", end):
                raise self.error(offset, "invalid Unicode escape")
            code = int(text[offset + 3:end], 16)
            if code > 0x10FFFF:
                raise self.error(offset, "the Unicode escape is above 10FFFF")
            return chr(code), end + 1
        return self.hexadecimal_escape(offset, 4)

    def hexadecimal_escape(self, offset, length):
        digits = self.text[offset + 2:offset + 2 + length]
        if len(digits) < length or not all(digit in RADIX_DIGITS["x"] for digit in digits):
            raise self.error(offset, "invalid Unicode escape" if length == 4 else "invalid hexadecimal escape")
        return chr(int(digits, 16)), offset + 2 + length

    def escape(self, offset):
        """The text of the escape at the offset, and the offset after it."""
        text = self.text
        character = text[offset + 1:offset + 2]
        if not character:
            raise self.error(offset, "unterminated escape")
        if character in SIMPLE_ESCAPES:
            return SIMPLE_ESCAPES[character], offset + 2
        if character in LINE_ENDS:  # A line continuation.
            return "", offset + (3 if text.startswith("\r\n", offset + 1) else 2)
        if character == "u":
            return self.unicode_escape(offset)
        if character == "x":
            return self.hexadecimal_escape(offset, 2)
        if character in DIGITS:
            if character != "0" or text[offset + 2:offset + 3] in DIGITS:
                raise self.error(offset, "octal escapes are not allowed")
            return "\0", offset + 2
        return character, offset + 2

    def string(self, start, spaced, first):
        text, quote = self.text, self.text[start]
        offset, chunk, chunks, surrogates = start + 1, start + 1, [], False
        while True:
            if offset >= self.size or text[offset] in "\r\n":
                raise self.error(start, "unterminated string")
            character = text[offset]
            if character == quote:
                break
            if character == "\\":
                chunks.append(text[chunk:offset])
                decoded, offset = self.escape(offset)
                surrogates = surrogates or "\ud800" <= decoded <= "\udfff"
                chunks.append(decoded)
                chunk = offset
            else:
                offset += 1
        chunks.append(text[chunk:offset])
        value = "".join(chunks)
        return self.token("string", offset + 1, join_surrogates(value) if surrogates else value, spaced, first)

    def template(self, start, spaced, first):
        """The part of a template that starts with the "`" or `}` at the offset.

        The value is (cooked, raw, error). An invalid escape makes the cooked
        text None and is an error only in a template without a tag.
        """
        text = self.text
        self.start = start
        opening = text[start] == "`"
        offset, chunk, cooked, surrogates, error = start + 1, start + 1, [], False, None
        while True:
            if offset >= self.size:
                raise self.error(start, "unterminated template")
            character = text[offset]
            if character == "`":
                kind, end = "template" if opening else "template_tail", offset + 1
                break
            if character == "$" and text.startswith("{", offset + 1):
                kind, end = "template_head" if opening else "template_middle", offset + 2
                break
            if character == "\\":
                cooked.append(text[chunk:offset])
                try:
                    decoded, offset = self.escape(offset)
                except SourceError as invalid:
                    if offset + 1 >= self.size:
                        raise
                    error = error or invalid
                    decoded, offset = "", offset + 2
                surrogates = surrogates or "\ud800" <= decoded <= "\udfff"
                cooked.append(decoded)
                chunk = offset
            elif character == "\r":  # Both texts have \n for \r\n and for \r.
                cooked.append(text[chunk:offset])
                cooked.append("\n")
                offset += 2 if text.startswith("\r\n", offset) else 1
                chunk = offset
            else:
                offset += 1
        cooked.append(text[chunk:offset])
        value = "".join(cooked)
        if surrogates:
            value = join_surrogates(value)
        raw = text[start + 1:offset].replace("\r\n", "\n").replace("\r", "\n")
        return self.token(kind, end, (None if error else value, raw, error), spaced, first)
