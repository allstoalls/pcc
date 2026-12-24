"""Tokens of an OCaml source file, by the lexical rules of OCaml 5.5.

The kind of a keyword or punctuation token is its spelling. The other kinds are
lident, uident, int, float, char, string, label (`~x:`), optlabel (`?x:`),
infix0 to infix4, prefix, hashop, dotop, letop, andop, quoted_extension
(`{%id|...|}`), quoted_item (`{%%id|...|}`) and eof. A string value is `bytes`
(the UTF-8 encoding of the source plus the escapes), a char value is its code.

A lexical error becomes a final `error` token, so that a syntax error before it
is the one reported.
"""
from pcc.frontends.source_tree import Position, SourceError, SourceText, Token

KEYWORDS = frozenset("""and as assert begin class constraint do done downto effect else end exception external false
    for fun function functor if in include inherit initializer lazy let match method module mutable new nonrec object
    of open or private rec sig struct then to true try type val virtual when while with""".split())
WORD_OPERATORS = {"mod": "infix3", "land": "infix3", "lor": "infix3", "lxor": "infix3",
                  "lsl": "infix4", "lsr": "infix4", "asr": "infix4"}

DIGITS = frozenset("0123456789")
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
LOWER = frozenset("abcdefghijklmnopqrstuvwxyz_")
UPPER = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
WORD_START = LOWER | UPPER
WORD_PART = WORD_START | DIGITS | {"'"}
LITERAL_MODIFIERS = frozenset("ghijklmnopqrstuvwxyzGHIJKLMNOPQRSTUVWXYZ")
RADIX_DIGITS = {"x": HEX_DIGITS, "X": HEX_DIGITS, "o": frozenset("01234567"), "O": frozenset("01234567"),
                "b": frozenset("01"), "B": frozenset("01")}
BLANKS = frozenset(" \t\f")

SYMBOLS = frozenset("!$%&*+-./:<=>?@^|~")
SYMBOLS_OR_HASH = SYMBOLS | {"#"}
DOT_SYMBOLS = frozenset("!$%&*+-/:=>?@^|")
KEYWORD_SYMBOLS = frozenset("$&*+-/<=>@^|")
# An operator run that is a token of its own instead of a member of its class.
EXACT_OPERATORS = frozenset(["=", "<", "<-", ">", "|", "||", "&", "&&", "+", "+.", "+=", "-", "-.", "->", "*", "%"])
OPERATOR_CLASSES = {"=": "infix0", "<": "infix0", ">": "infix0", "|": "infix0", "&": "infix0", "$": "infix0",
                    "@": "infix1", "^": "infix1", "+": "infix2", "-": "infix2",
                    "*": "infix3", "/": "infix3", "%": "infix3"}
# Longest spelling first.
PUNCTUATION = {"[": ("[@@@", "[@@", "[%%", "[@", "[%", "[|", "[<", "[>", "["), "]": ("]",), "}": ("}",),
               "(": ("(",), ")": (")",), ",": (",",), "`": ("`",), ";": (";;", ";"), ":": ("::", ":=", ":>", ":")}

MAX_INT = 2 ** 62 - 1
SIMPLE_ESCAPES = {"\\": 92, "'": 39, '"': 34, "n": 10, "t": 9, "b": 8, "r": 13, " ": 32}

# Letters outside ASCII that identifiers may contain. A letter followed by a combining mark is the composed letter.
UPPER_LETTERS = frozenset("ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞŠŽŒŸẞ")
LOWER_LETTERS = frozenset("àáâãäåæçèéêëìíîïðñòóôõöøùúûüýþšžœÿß")
COMPOSED = {"\u0300": ("AEIOUaeiou", "ÀÈÌÒÙàèìòù"), "\u0301": ("AEIOUYaeiouy", "ÁÉÍÓÚÝáéíóúý"),
            "\u0302": ("AEIOUaeiou", "ÂÊÎÔÛâêîôû"), "\u0303": ("ANOano", "ÃÑÕãñõ"),
            "\u0308": ("AEIOUYaeiouy", "ÄËÏÖÜŸäëïöüÿ"), "\u030a": ("Aa", "Åå"), "\u0327": ("Cc", "Çç"),
            "\u030c": ("SZsz", "ŠŽšž")}


def is_capitalized(name):
    return name[0] in UPPER or name[0] in UPPER_LETTERS


class Scanner:
    def __init__(self, text, filename):
        self.source = SourceText(text, filename)
        self.text, self.length = text, len(text)
        self.directives = []  # (offset, line after the directive, its physical line, file name)

    def position(self, offset):
        position = self.source.position(offset)
        for start, line, physical, filename in reversed(self.directives):
            if offset >= start:
                return Position(filename, position.line - physical + line, position.column)
        return position

    def fail(self, offset, message):
        raise SourceError(self.position(offset), message)

    def scan(self):
        """All tokens; the last one is `eof`, or `error` with the SourceError as its value."""
        tokens = []
        try:
            offset = self.skip_blanks(0)
            while offset < self.length:
                kind, end, value = self.token(offset)
                tokens.append(Token(kind, self.text[offset:end], self.position(offset), value))
                offset = self.skip_blanks(end)
            tokens.append(Token("eof", "", self.position(offset)))
        except SourceError as error:
            tokens.append(Token("error", "", error.position, error))
        return tokens

    def at(self, offset):
        return self.text[offset] if offset < self.length else ""

    # White space, comments and line directives

    def skip_blanks(self, offset):
        text, length = self.text, self.length
        while offset < length:
            char = text[offset]
            if char in " \n\t\f":
                offset += 1
            elif char == "(" and text.startswith("(*", offset):
                offset = self.comment_end(offset)
            elif char == "\r":
                newline = self.newline_end(offset)
                if newline == offset:
                    self.fail(offset, "illegal character '\\r'")
                offset = newline
            elif char == "#" and (offset == 0 or text[offset - 1] == "\n"):
                end = self.line_directive(offset)
                if end == offset:
                    return offset
                offset = end
            else:
                return offset
        return offset

    def newline_end(self, offset):
        """The offset after `\\r* \\n`, or `offset` when none starts there."""
        end = offset
        while self.at(end) == "\r":
            end += 1
        return end + 1 if self.at(end) == "\n" else offset

    def line_directive(self, offset):
        """Apply `# 12 "file"` and return the offset of the line end, or `offset` when it is no directive."""
        text = self.text
        end = text.find("\n", offset)
        line = text[offset + 1:self.length if end < 0 else end].split("\r")[0]
        end = offset + 1 + len(line)
        number, quote, rest = line.partition('"')
        name, closing, _ = rest.partition('"')
        number = number.strip(" \t")
        if not quote or not closing or not number.isascii() or not number.isdigit():
            return offset
        if int(number) > MAX_INT:
            self.fail(offset + 1, "invalid line directive: line number out of range")
        self.directives.append((end, int(number) - 1, self.source.position(offset).line, name))
        return end

    def comment_end(self, offset):
        """The offset after the comment at `offset`; literals inside it may contain comment delimiters."""
        text, length = self.text, self.length
        openings = [offset]
        offset += 2
        while offset < length:
            char = text[offset]
            if char == "*" and text.startswith("*)", offset):
                openings.pop()
                offset += 2
                if not openings:
                    return offset
            elif char == "(" and text.startswith("(*", offset):
                openings.append(offset)
                offset += 2
            elif char == '"':
                offset = self.string(offset, openings[-1])[1]
            elif char == "{":
                offset = self.commented_brace(offset, openings[-1])
            elif char == "'":
                offset = self.commented_quote(offset)
            elif char in WORD_START or char >= "\x80":
                offset = self.word_end(offset)
            else:
                offset += 1
        self.fail(openings[-1], "comment not terminated")

    def commented_brace(self, offset, opening):
        name_end = offset + 1
        if self.at(name_end) == "%":
            start = name_end + (2 if self.at(name_end + 1) == "%" else 1)
            end = self.dotted_word_end(start)
            if end > start:
                while self.at(end) in BLANKS:
                    end += 1
                name_end = end
        end = self.delimiter_end(name_end)
        if self.at(end) != "|":
            return offset + 1
        delimiter = self.compose(self.text[name_end:end])
        if any(not (char in LOWER or char in LOWER_LETTERS) for char in delimiter):
            return end + 1
        return self.quoted_text(end + 1, delimiter, opening, "comment contains an unterminated string literal")[1]

    def commented_quote(self, offset):
        if self.at(offset + 1) == "'":
            return offset + 2
        newline = self.newline_end(offset + 1)
        if newline > offset + 1:
            return newline + 1 if self.at(newline) == "'" else offset + 1
        end = self.character(offset)[1]
        return end if end else offset + 1

    # Words

    def word_end(self, offset):
        text, length = self.text, self.length
        while offset < length and (text[offset] in WORD_PART or text[offset] >= "\x80"):
            offset += 1
        return offset

    def starts_word(self, offset):
        char = self.at(offset)
        return char in WORD_START or char >= "\x80"

    def dotted_word_end(self, offset):
        """The offset after `a.b.c`, or `offset` when no word starts there."""
        if not self.starts_word(offset):
            return offset
        offset = self.word_end(offset)
        while self.at(offset) == "." and self.starts_word(offset + 1):
            offset = self.word_end(offset + 1)
        return offset

    def delimiter_end(self, offset):
        while self.starts_word(offset):
            offset += 1
        return offset

    def compose(self, name):
        if name.isascii():
            return name
        letters = []
        for char in name:
            bases, composed = COMPOSED.get(char, ("", ""))
            index = bases.find(letters[-1]) if letters and bases else -1
            if index >= 0:
                letters[-1] = composed[index]
            else:
                letters.append(char)
        return "".join(letters)

    def name(self, start, end):
        """The identifier between two offsets, with its letters checked and composed."""
        name = self.compose(self.text[start:end])
        if not name.isascii():
            for char in name:
                if char >= "\x80" and char not in UPPER_LETTERS and char not in LOWER_LETTERS:
                    self.fail(start, f"invalid character U+{ord(char):04X} in identifier")
        return name

    def word(self, offset):
        end = self.word_end(offset)
        spelling = self.text[offset:end]
        if spelling in KEYWORDS:
            if spelling in ("let", "and") and self.at(end) in KEYWORD_SYMBOLS:
                return spelling + "op", self.run_end(end + 1, DOT_SYMBOLS), None
            return spelling, end, None
        if spelling == "_":
            return "_", end, None
        if spelling in WORD_OPERATORS:
            return WORD_OPERATORS[spelling], end, None
        name = self.name(offset, end)
        return "uident" if is_capitalized(name) else "lident", end, None if name == spelling else name

    def raw_word(self, offset):
        """`\\#name`: a lowercase identifier even when it is spelled like a keyword."""
        if not self.text.startswith("\\#", offset) or not self.starts_word(offset + 2):
            self.fail(offset, "illegal character '\\\\'")
        end = self.word_end(offset + 2)
        name = self.name(offset + 2, end)
        if is_capitalized(name):
            self.fail(offset, f"`{name}` cannot be a raw identifier: it must start with a lowercase letter")
        return "lident", end, name

    def label(self, offset):
        """`~name:` or `?name:`, or None when the mark at `offset` does not start a label."""
        raw = self.text.startswith("\\#", offset + 1)
        start = offset + 3 if raw else offset + 1
        if not self.starts_word(start):
            return None
        end = self.word_end(start)
        if self.at(end) != ":":
            return None
        name = self.name(start, end)
        if is_capitalized(name):
            self.fail(offset, f"`{name}` cannot be a label: it must start with a lowercase letter")
        if not raw and (name in KEYWORDS or name in WORD_OPERATORS):
            self.fail(offset, f"`{name}` is a keyword, it cannot be a label")
        return "label" if self.text[offset] == "~" else "optlabel", end + 1, name

    # Literals

    def number(self, offset):
        text = self.text
        kind, end = "int", offset + 1
        digits, exponents = DIGITS, ("e", "E")
        radix = RADIX_DIGITS.get(self.at(end)) if text[offset] == "0" else None
        if radix is not None and self.at(end + 1) in radix:
            digits, exponents, end = radix, ("p", "P") if radix is HEX_DIGITS else (), end + 2
        end = self.digits_end(end, digits)
        if exponents:
            if self.at(end) == ".":
                kind, end = "float", self.digits_end(end + 1, digits)
            if self.at(end) in exponents:
                start = end + 2 if self.at(end + 1) in ("+", "-") else end + 1
                if self.at(start) in DIGITS:
                    kind, end = "float", self.digits_end(start, DIGITS)
        rest = self.word_end(end)
        if rest > end:
            if rest > end + 1 or text[end] not in LITERAL_MODIFIERS:
                self.fail(offset, f"invalid literal {text[offset:rest]}")
            end = rest
        return kind, end, None

    def digits_end(self, offset, digits):
        text, length = self.text, self.length
        while offset < length and (text[offset] in digits or text[offset] == "_"):
            offset += 1
        return offset

    def character(self, offset):
        """(code, end) of the character literal at `offset`, or (0, 0) when it is not one."""
        char = self.at(offset + 1)
        if char and char not in "\\'\r\n" and char < "\x80":
            return (ord(char), offset + 3) if self.at(offset + 2) == "'" else (0, 0)
        if char == "\\":
            code, end = self.escape(offset + 1)
            if end and self.at(end) == "'":
                return code, end + 1
        return 0, 0

    def quote(self, offset):
        newline = self.newline_end(offset + 1)
        if newline > offset + 1 and self.at(newline) == "'":
            return "char", newline + 1, 10
        if self.at(offset + 1) == "'":
            self.fail(offset, "illegal empty character literal ''")
        code, end = self.character(offset)
        if end:
            if code > 255:
                self.fail(offset, f"illegal escape in character: {code} is outside the range 0-255")
            return "char", end, code
        if self.at(offset + 1) == "\\" and self.at(offset + 2) not in ("#", ""):
            self.fail(offset, f"illegal backslash escape in character ({self.text[offset + 1:offset + 3]})")
        return "'", offset + 1, None

    def escape(self, offset):
        """(code, end) of the one-byte escape at the backslash, or (0, 0) when it is not one."""
        char = self.at(offset + 1)
        if char in SIMPLE_ESCAPES:
            return SIMPLE_ESCAPES[char], offset + 2
        base, start, count = 10, offset + 1, 3
        if char == "o":
            base, start = 8, offset + 2
        elif char == "x":
            base, start, count = 16, offset + 2, 2
        digits = self.text[start:start + count]
        allowed = HEX_DIGITS if base == 16 else RADIX_DIGITS["o"] if base == 8 else DIGITS
        if len(digits) < count or any(digit not in allowed for digit in digits):
            return 0, 0
        return int(digits, base), start + count

    def string(self, offset, comment=None):
        """(bytes, end) of the string at `offset`; `comment` is the start of the comment around it."""
        text, length = self.text, self.length
        pieces, start, index = [], offset + 1, offset + 1
        while index < length:
            char = text[index]
            if char == '"':
                pieces.append(text[start:index].encode())
                return b"".join(pieces), index + 1
            if char == "\\" and index + 1 < length:
                piece, end = self.string_escape(index, comment)
                pieces.append(text[start:index].encode())
                pieces.append(piece)
                start = index = end
            elif char == "\r" and self.at(index + 1) == "\n":
                pieces.append(text[start:index].encode())  # `\r\n` reads as `\n`.
                start = index = index + 1
            else:
                index += 1
        if comment is not None:
            self.fail(comment, "comment contains an unterminated string literal")
        self.fail(offset, "string literal not terminated")

    def string_escape(self, offset, comment):
        newline = self.newline_end(offset + 1)
        if newline > offset + 1:
            while self.at(newline) in (" ", "\t"):
                newline += 1
            return b"", newline
        code, end = self.escape(offset)
        if end:
            if code > 255:
                if comment is None:
                    self.fail(offset, f"illegal escape in string: {code} is outside the range 0-255")
                code = 0
            return bytes([code]), end
        if self.text.startswith("\\u{", offset):
            start = end = offset + 3
            while self.at(end) in HEX_DIGITS:
                end += 1
            if end > start and self.at(end) == "}":
                code = int(self.text[start:end], 16)
                if end - start > 6 or code > 0x10FFFF or 0xD800 <= code < 0xE000:
                    self.fail(offset, f"illegal escape in string: {self.text[start:end]} is not a Unicode scalar value")
                return chr(code).encode(), end + 1
        # OCaml only warns about an unknown escape and keeps the backslash.
        return self.text[offset:offset + 2].encode(), offset + 2

    def quoted_text(self, start, delimiter, reported, message="string literal not terminated"):
        """(bytes, end) of the text up to `|delimiter}`."""
        end = self.text.find("|" + delimiter + "}", start)
        if end < 0:
            self.fail(reported, message)
        return self.text[start:end].replace("\r\n", "\n").encode(), end + len(delimiter) + 2

    def quoted_string(self, offset, start):
        """The value and end of `delimiter|...|delimiter}` at `start`, or None when no bar follows the delimiter."""
        end = self.delimiter_end(start)
        if self.at(end) != "|":
            return None
        delimiter = self.compose(self.text[start:end])
        if any(not (char in LOWER or char in LOWER_LETTERS) for char in delimiter):
            self.fail(offset, f"`{delimiter}` cannot be a quoted string delimiter:"
                              " it must contain only lowercase letters")
        return self.quoted_text(end + 1, delimiter, offset)

    def brace(self, offset):
        text = self.text
        if text.startswith("{<", offset):
            return "{<", offset + 2, None
        if text.startswith("{%", offset):
            item = text.startswith("{%%", offset)
            start = offset + 3 if item else offset + 2
            end = self.dotted_word_end(start)
            after = end
            while self.at(after) in BLANKS:
                after += 1
            quoted = None
            if end > start and (after > end or self.at(end) == "|"):
                quoted = self.quoted_string(offset, after)
            if quoted is not None:
                value = (self.name(start, end), quoted[0])
                return "quoted_item" if item else "quoted_extension", quoted[1], value
            return "{", offset + 1, None
        quoted = self.quoted_string(offset, offset + 1)
        if quoted is not None:
            return "string", quoted[1], quoted[0]
        return "{", offset + 1, None

    # Operators and punctuation

    def run_end(self, offset, symbols):
        text, length = self.text, self.length
        while offset < length and text[offset] in symbols:
            offset += 1
        return offset

    def token(self, offset):
        """(kind, end, value) of the token at `offset`."""
        text = self.text
        char = text[offset]
        if char in WORD_START or char >= "\x80":
            return self.word(offset)
        if char in PUNCTUATION:
            for spelling in PUNCTUATION[char]:
                if text.startswith(spelling, offset):
                    return spelling, offset + len(spelling), None
        if char in OPERATOR_CLASSES:
            return self.operator(offset)
        if char in DIGITS:
            return self.number(offset)
        if char == '"':
            value, end = self.string(offset)
            return "string", end, value
        if char == "'":
            return self.quote(offset)
        if char == "{":
            return self.brace(offset)
        if char == ".":
            following = self.at(offset + 1)
            if following == ".":
                return "..", offset + 2, None
            if following == "~":
                self.fail(offset, "reserved character sequence `.~`")
            if following and following in DOT_SYMBOLS:
                return "dotop", self.run_end(offset + 2, SYMBOLS), None
            return ".", offset + 1, None
        if char in "~?":
            label = self.label(offset)
            if label is not None:
                return label
        if char in "~?!#":
            end = self.run_end(offset + 1, SYMBOLS_OR_HASH)
            if end == offset + 1:
                return char, end, None
            if char == "#":
                return "hashop", end, None
            return "infix0" if text[offset:end] == "!=" else "prefix", end, None
        if char == "\\":
            return self.raw_word(offset)
        self.fail(offset, f"illegal character {char!r}")

    def operator(self, offset):
        end = self.run_end(offset + 1, SYMBOLS)
        spelling = self.text[offset:end]
        closing = self.text[offset:end + 1]
        if closing in ("|]", ">]", ">}"):
            return closing, end + 1, None
        if spelling in EXACT_OPERATORS:
            return spelling, end, None
        return "infix4" if spelling.startswith("**") else OPERATOR_CLASSES[spelling[0]], end, None


def scan(text, filename):
    return Scanner(text, filename).scan()
