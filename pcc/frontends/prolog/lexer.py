"""The scanner: the text of a file to the tokens of one clause at a time.

A token's kind is "name", "var", "integer", "float", "string", "end", or the
bracket, comma or bar itself. `value` holds the decoded name, number or string.
A quoted name has the kind "name" too: quotes do not change what it means, and a
quoted operator is still an operator.
"""
import unicodedata

from pcc.frontends.source_tree import SourceError, SourceText, Token

DIGITS = frozenset("0123456789")
LOWER = frozenset("abcdefghijklmnopqrstuvwxyz")
UPPER = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ_")
WORD = DIGITS | LOWER | UPPER
GRAPHIC = frozenset("#$&*+-./:<=>?@^~\\")
PUNCTUATION = frozenset("()[]{},|")
LAYOUT = frozenset(" \t\n\r\v\f")
QUOTES = frozenset("'\"`")
QUOTABLE = WORD | GRAPHIC - {"\\"} | PUNCTUATION | frozenset(" !;%")
RADIX_DIGITS = {
    "x": (16, frozenset("0123456789abcdefABCDEF")),
    "o": (8, frozenset("01234567")),
    "b": (2, frozenset("01")),
}
CONTROL_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
DECIMAL_CHUNK = 4000  # int() refuses longer decimal texts.


def is_word(char):
    """Whether a name or variable goes on with this character."""
    if char < "\x80":
        return char in WORD
    return char > "\x9f" and not char.isspace()


def decimal(digits):
    value = 0
    for start in range(0, len(digits), DECIMAL_CHUNK):
        chunk = digits[start:start + DECIMAL_CHUNK]
        value = value * 10 ** len(chunk) + int(chunk)
    return value


class Scanner:
    def __init__(self, text, filename):
        self.source = SourceText(text, filename)
        self.text = text
        self.size = len(text)
        self.start = 1 if text.startswith("\ufeff") else 0  # A byte order mark is no text.
        self.offset = self.start
        self.open_quote = False  # The next token is a quoted name whose quote is already read.

    def error(self, offset, message):
        return SourceError(self.source.position(offset), message)

    def char(self, offset):
        return self.text[offset] if offset < self.size else ""

    def clause(self):
        """The tokens up to and including the next end, or [] at the end of the text."""
        before, tokens = self.offset, []
        self.skip_layout()
        if self.offset >= self.size:
            return tokens
        self.offset = before  # The first token records the layout before it.
        while True:
            token = self.token()
            tokens.append(token)
            if token.kind == "end":
                return tokens

    def skip_layout(self):
        text, size, offset = self.text, self.size, self.offset
        while offset < size:
            char = text[offset]
            if char in LAYOUT:
                offset += 1
            elif char == "%":
                line_end = text.find("\n", offset)
                offset = size if line_end < 0 else line_end + 1
            elif char == "/" and text.startswith("/*", offset):
                comment_end = text.find("*/", offset + 2)
                if comment_end < 0:
                    raise self.error(offset, "this block comment has no end")
                offset = comment_end + 2
            else:
                break
        self.offset = offset

    def token(self):
        before = self.offset
        if self.open_quote:
            self.open_quote = False
            value = self.quoted(before, before, "'")
            return self.made("name", before, before, value)
        self.skip_layout()
        start = self.offset
        if start >= self.size:
            raise self.error(start, "the text ends before the '.' that ends this clause")
        char = self.text[start]
        if char in LOWER:
            return self.word("name", before, start)
        if char in UPPER:
            return self.word("var", before, start)
        if char in PUNCTUATION:
            self.offset = start + 1
            return self.made(char, before, start)
        if char == "." and (start + 1 == self.size or self.text[start + 1] in LAYOUT or self.text[start + 1] == "%"):
            self.offset = start + 1
            return self.made("end", before, start)
        if char in GRAPHIC:
            offset = start + 1
            while offset < self.size and self.text[offset] in GRAPHIC:
                offset += 1
            self.offset = offset
            return self.made("name", before, start, self.text[start:offset])
        if char in DIGITS:
            value = self.number(start)
            return self.made("float" if isinstance(value, float) else "integer", before, start, value)
        if char == "!" or char == ";":
            self.offset = start + 1
            return self.made("name", before, start, char)
        if char == "'":
            return self.made("name", before, start, self.quoted(start, start + 1, "'"))
        if char == '"':
            return self.made("string", before, start, self.quoted(start, start + 1, '"'))
        if char == "`":
            raise self.error(start, "back-quoted text is not a term")
        if char < "\x80":
            raise self.error(start, f"unexpected character U+{ord(char):04X}")
        if char.isupper():
            return self.word("var", before, start)
        if char.isalpha() or char.islower() or unicodedata.category(char) == "Nl":
            return self.word("name", before, start)
        if unicodedata.category(char) in ("Mn", "Mc"):
            # Whether a mark counts as a letter needs a Unicode property that Python does not offer.
            raise SourceError(self.source.position(start), f"a name that starts with the mark U+{ord(char):04X}",
                              code="prolog.unsupported.name-starts-with-mark")
        raise self.error(start, f"unexpected character U+{ord(char):04X}")

    def made(self, kind, before, start, value=None):
        """The token from `start` to the current offset; layout may stand between `before` and it."""
        first = before == self.start or self.text.find("\n", before, start) >= 0
        return Token(kind, self.text[start:self.offset], self.source.position(start), value, start > before, first)

    def word(self, kind, before, start):
        text, size, offset = self.text, self.size, start + 1
        while offset < size and (text[offset] in WORD or is_word(text[offset])):
            offset += 1
        self.offset = offset
        return self.made(kind, before, start, text[start:offset])

    def quoted(self, start, offset, quote):
        """The decoded text from `offset` to the closing quote; `start` is where the token begins."""
        text, size, parts = self.text, self.size, []
        while True:
            run = offset
            while offset < size and text[offset] in QUOTABLE:
                offset += 1
            if offset > run:
                parts.append(text[run:offset])
            if offset >= size:
                raise self.error(start, f"this quoted text has no closing {quote}")
            char = text[offset]
            if char == quote:
                if self.char(offset + 1) != quote:
                    self.offset = offset + 1
                    return "".join(parts)
                parts.append(quote)
                offset += 2
            elif char in QUOTES:
                parts.append(char)
                offset += 1
            elif char == "\\" and self.char(offset + 1) == "\n":
                offset += 2  # The text goes on in the next line.
            else:
                char, offset = self.plain_or_escaped(offset)
                parts.append(char)

    def plain_or_escaped(self, offset):
        """One character of quoted text other than a quote, and the offset after it."""
        char = self.char(offset)
        if char in QUOTABLE or (char >= "\x80" and is_word(char)):
            return char, offset + 1
        if char == "\n":
            raise self.error(offset, "a line break in quoted text needs a backslash before it")
        if char != "\\":
            raise self.error(offset, f"the character U+{ord(char):04X} in quoted text must be written as an escape")
        escape = self.char(offset + 1)
        if escape in CONTROL_ESCAPES:
            return CONTROL_ESCAPES[escape], offset + 2
        if escape in QUOTES or escape == "\\":
            return escape, offset + 2
        radix, digits = RADIX_DIGITS["x" if escape == "x" else "o"]
        first = end = offset + (2 if escape == "x" else 1)
        while self.char(end) in digits:
            end += 1
        if end == first and escape != "x":
            raise self.error(offset, "unknown escape sequence")
        if end == first or self.char(end) != "\\":
            raise self.error(offset, "a numeric escape needs digits and a closing backslash")
        code = int(self.text[first:end], radix)
        if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
            raise self.error(offset, "this escape is not a Unicode character")
        return chr(code), end + 1

    def number(self, start):
        """Read a number that starts with a digit; the sign belongs to the reader."""
        text, size, offset, digits = self.text, self.size, start, []
        while True:
            run = offset
            while offset < size and text[offset] in DIGITS:
                offset += 1
            digits.append(text[run:offset])
            if self.char(offset) != "_":
                break
            self.offset = offset + 1
            self.skip_layout()  # Layout may follow the "_" between two groups of digits.
            if self.char(self.offset) not in DIGITS:
                raise self.error(offset, "a digit must follow '_' in a number")
            offset = self.offset
        whole = "".join(digits)
        following = self.char(offset)
        if following == "." and self.char(offset + 1) in DIGITS:
            return self.fraction(start, whole, offset)
        self.offset = offset
        if whole == "0" and following == "'":
            return self.character_code(offset)
        if whole == "0" and following in RADIX_DIGITS:
            radix, allowed = RADIX_DIGITS[following]
            end = offset + 1
            while end < size and text[end] in allowed:
                end += 1
            if end > offset + 1:
                self.offset = end
                return int(text[offset + 1:end], radix)
        return decimal(whole)

    def fraction(self, start, whole, point):
        offset = point + 1
        while self.char(offset) in DIGITS:
            offset += 1
        if self.char(offset) in ("e", "E"):
            exponent = offset + 1
            if self.char(exponent) in ("+", "-"):
                exponent += 1
            if self.char(exponent) in DIGITS:  # Otherwise the "e" starts a name.
                offset = exponent
                while self.char(offset) in DIGITS:
                    offset += 1
        self.offset = offset
        value = float(whole + self.text[point:offset])
        if value == float("inf"):
            raise self.error(start, "this number is too large for a float")
        return value

    def character_code(self, quote):
        """The code after 0', or 0 when the quote starts a quoted name instead."""
        char = self.char(quote + 1)
        if char == "\\" and self.char(quote + 2) == "\n":
            self.offset = quote + 3
            self.open_quote = True
            return 0
        if char == "'":
            if self.char(quote + 2) != "'":
                return 0
            self.offset = quote + 3
            return ord(char)
        if char == "":
            raise self.error(quote, "a character must follow 0'")
        if char in QUOTES:
            self.offset = quote + 2
            return ord(char)
        char, self.offset = self.plain_or_escaped(quote + 1)
        return ord(char)
