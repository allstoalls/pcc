"""The token reader behind :mod:`tokenize`.

CPython implements this module in C (Python/Python-tokenize.c over
Parser/lexer). This is a Python implementation of the same ``TokenizerIter``:
it yields ``(type, string, (srow, scol), (erow, ecol), line)`` tuples and
raises SyntaxError, IndentationError or TabError where CPython's does. Only
the form ``tokenize`` uses exists, the one with ``extra_tokens=True``.
``SourceTokens`` gives the parser its tokens: it leaves out comments and the
line ends inside brackets, and checks brackets, names and numbers.

Every line a source gives ends with a newline here, a missing one is added, so
a scan for the end of a name, number or comment stays inside its line.
"""
from token import (
    COMMENT, DEDENT, ENDMARKER, FSTRING_END, FSTRING_MIDDLE, FSTRING_START,
    INDENT, NAME, NEWLINE, NL, NUMBER, OP, STRING, TSTRING_END,
    TSTRING_MIDDLE, TSTRING_START, TYPE_COMMENT,
)

_TAB_SIZE = 8
_MAX_INDENT = 100
_MAX_LEVEL = 200
_MAX_STRING_LEVEL = 150
_MAX_EXPRESSION_NESTING = 3

_TWO_CHARACTER_OPERATORS = frozenset((
    "!=", "%=", "&=", "**", "*=", "+=", "-=", "->", "//", "/=", ":=", "<<",
    "<=", "==", ">=", ">>", "@=", "^=", "|=",
))
_THREE_CHARACTER_OPERATORS = frozenset(("**=", "//=", "<<=", ">>="))


def _is_digit(c):
    return "0" <= c <= "9"


def _is_hex_digit(c):
    return "0" <= c <= "9" or "a" <= c <= "f" or "A" <= c <= "F"


def _is_octal_digit(c):
    return "0" <= c <= "7"


def _is_binary_digit(c):
    return c == "0" or c == "1"


def _is_name_start(c):
    return "a" <= c <= "z" or "A" <= c <= "Z" or c == "_" or c >= "\x80"


def _is_name_character(c):
    return "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9" or c == "_" or c >= "\x80"


class _StringMode:
    """The f-string or t-string being read, and where its expressions are."""

    def __init__(self, kind, quote, raw, start, line_start, first_line):
        self.kind = kind                # "f" or "t"
        self.quote = quote              # the one or three closing quotes
        self.raw = raw
        self.start = start
        self.line_start = line_start
        self.first_line = first_line
        self.in_text = True             # text, not a replacement field
        self.in_format = False
        self.depth = 0                  # brackets open since the string began
        self.field_depth = -1           # the depth its current field opened at


class TokenizerIter:
    def __init__(self, readline, /, *, encoding=None, extra_tokens=False):
        if not extra_tokens:
            raise NotImplementedError("TokenizerIter needs extra_tokens=True")
        self._readline = readline
        self._encoding = encoding
        self._filename = "<string>"
        # The text read for the tokens in progress, and positions in it.
        self._text = ""
        self._position = 0
        self._start = -1
        self._line_start = 0
        self._lineno = 0
        self._implicit_newline = False
        self._at_end = False
        # Where CPython's buffer would begin, for the place of one error.
        self._buffer_start = 0
        self._finished = False
        # Where the last string token began.
        self._string_line = 0
        self._string_line_start = 0
        self._at_line_start = True
        self._comment_newline = False
        self._pending = 0
        self._indents = [0]
        self._alternate_indents = [0]
        self._level = 0
        self._bracket_lines = []        # a closed bracket's entry stays
        self._modes = []
        self._last_line = ""
        self._last_lineno = 0
        # SourceTokens clears the first and may set the others: a last line
        # without a newline ends its token with the end of the source, and
        # "<>" is an operator.
        self._extra = True
        self._ends_open = False
        self.flufl = False

    def __iter__(self):
        return self

    def __next__(self):
        if self._finished:
            raise StopIteration("EOF")
        try:
            modes = self._modes
            if modes and modes[-1].in_text:
                kind, start, end = self._string_text(modes[-1])
            else:
                kind, start, end = self._token()
        except BaseException:
            self._finished = True
            raise
        if kind == ENDMARKER:
            self._finished = True
        return self._result(kind, start, end)

    # ---- The token tuple -----------------------------------------------------

    def _result(self, kind, start, end):
        lineno = self._lineno
        if kind == ENDMARKER or (kind == DEDENT and self._at_end):
            self._last_lineno = lineno
            position = (lineno + 1, 0)
            return (kind, self._text[start:end], position, position, "")
        first_lineno = lineno
        line_start = self._line_start
        if (kind == STRING or FSTRING_START <= kind <= FSTRING_END
                or TSTRING_START <= kind <= TSTRING_END):
            first_lineno = self._string_line
            line_start = self._string_line_start
        if lineno != self._last_lineno:
            stop = len(self._text)
            if self._implicit_newline and stop > line_start:
                stop -= 1
            self._last_line = self._text[line_start:stop]
        self._last_lineno = first_lineno
        string = self._text[start:end]
        column = start - line_start if start >= line_start else -1
        end_column = end - self._line_start
        if kind == NEWLINE:
            if self._implicit_newline:
                pass
            elif self._text[start] == "\r":
                string = "\r\n"
            else:
                string = "\n"
            end_column += 1
        elif kind == NL and self._implicit_newline:
            string = ""
        return (kind, string, (first_lineno, column),
                (lineno, end_column), self._last_line)

    # ---- Reading lines -------------------------------------------------------

    def _read_line(self):
        """Add the next line to the text; False at the end of the source."""
        if self._at_end:
            return False
        try:
            line = self._readline()
        except StopIteration:
            line = ""
        else:
            if self._encoding is not None:
                if not isinstance(line, bytes):
                    raise TypeError("readline() returned a non-bytes object")
                line = line.decode(self._encoding, "replace")
            elif not isinstance(line, str):
                raise TypeError("readline() returned a non-string object")
        if not line:
            self._at_end = True
            return False
        if self._start < 0:
            if not self._modes:
                self._text = ""
                self._position = 0
            self._buffer_start = len(self._text)
        self._implicit_newline = line[-1] != "\n"
        if self._implicit_newline:
            line += "\n"
        self._line_start = len(self._text)
        self._text += line
        self._lineno += 1
        if "\0" in line:
            self._fail("source code cannot contain null bytes")
        return True

    def _peek(self):
        """The next character, or "" at the end of the source."""
        if self._position == len(self._text) and not self._read_line():
            return ""
        c = self._text[self._position]
        if c == "\n" and self._ends_open and self._implicit_newline:
            # The newline was added for the scans here; the source has none.
            self._at_end = True
            return ""
        return c

    # ---- Errors --------------------------------------------------------------

    def _line_text(self):
        text = self._text[self._line_start:]
        return text[:text.index("\n")].partition("\0")[0]

    def _fail(self, message, column=-1, end_column=-1):
        """SyntaxError at the current position, or over the given columns."""
        if column < 0:
            column = self._position - self._line_start
            end_column = column
        raise SyntaxError(message, (self._filename, self._lineno, column, self._line_text(),
                                    self._lineno, end_column))

    def _fail_line(self, kind, message):
        """The error of a whole line, for indentation and continuation lines."""
        if not self._extra:
            self._fail_source_line(kind, message)
        text = self._text[:-1]
        raise kind(message, (self._filename, self._lineno, len(text) + 1, text, None, None))

    def _fail_end(self):
        if not self._extra:
            raise EndOfSource()
        error = SyntaxError("unexpected EOF in multi-line statement")
        error.filename = self._filename
        error.lineno = self._lineno
        # CPython's buffer holds the lines since the token began, and nothing
        # between tokens. It counts bytes.
        error.offset = len(self._text.encode("utf-8")) if self._start >= 0 else 0
        error.end_lineno = self._lineno
        raise error

    # ---- Tokens outside string text ------------------------------------------

    def _continuation(self):
        """Step over the line end a backslash leaves open."""
        if self._peek() == "\r":
            self._position += 1
        c = self._peek()
        if c != "\n":
            if c != "":
                self._position += 1
            self._fail_line(SyntaxError, "unexpected character after line continuation character")
        self._position += 1
        if self._peek() == "":
            self._fail_end()

    def _indentation(self):
        """Measure a new line's indentation; True for a line without code."""
        column = 0
        alternate = 0
        continued = 0
        while True:
            c = self._peek()
            if c == " ":
                column += 1
                alternate += 1
            elif c == "\t":
                column = (column // _TAB_SIZE + 1) * _TAB_SIZE
                alternate += 1
            elif c == "\f":
                column = 0
                alternate = 0
            elif c == "\\":
                # The first backslash after white space decides the level.
                continued = continued or column
                self._position += 1
                self._continuation()
                continue
            else:
                break
            self._position += 1
        if c == "#" or c == "\n" or c == "\r":
            return True
        if self._level:
            return False
        column = continued or column
        alternate = continued or alternate
        indents = self._indents
        alternates = self._alternate_indents
        if column > indents[-1]:
            if len(indents) >= _MAX_INDENT:
                self._fail_line(IndentationError, "too many levels of indentation")
            if alternate <= alternates[-1]:
                self._fail_tabs()
            self._pending += 1
            indents.append(column)
            alternates.append(alternate)
            return False
        while column < indents[-1]:
            self._pending -= 1
            indents.pop()
            alternates.pop()
        if column != indents[-1]:
            self._fail_line(IndentationError, "unindent does not match any outer indentation level")
        if alternate != alternates[-1]:
            self._fail_tabs()
        return False

    def _fail_tabs(self):
        self._fail_line(TabError, "inconsistent use of tabs and spaces in indentation")

    def _token(self):
        blank = False
        self._start = -1
        if self._at_line_start:
            self._at_line_start = False
            blank = self._indentation()
        if self._pending < 0:
            self._pending += 1
            return DEDENT, self._position, self._position
        if self._pending > 0:
            self._pending -= 1
            return INDENT, 0, self._position
        while True:
            c = self._peek()
            while c == " " or c == "\t" or c == "\f":
                self._position += 1
                c = self._peek()
            start = self._position
            if c == "\r" and self._text[start + 1] == "\\":
                self._position += 1
            elif c != "\\":
                break
            self._start = start
            self._position += 1
            self._continuation()
            self._start = -1
        if c == "":
            if self._level:
                self._fail_end()
            return ENDMARKER, self._position, self._position
        self._start = start
        text = self._text
        if c == "#":
            end = start
            while text[end] != "\n" and text[end] != "\r":
                end += 1
            self._position = end
            self._comment_newline = blank
            return COMMENT, start, end
        if _is_name_start(c):
            return self._name(start)
        position = start
        if c == "\r":
            # Anything but a newline after it makes one token with it.
            position += 1
            self._position = position
            c = text[position]
        if c == "\n":
            self._position += 1
            self._at_line_start = True
            if blank or self._level or self._comment_newline:
                self._comment_newline = False
                return NL, start, self._position
            return NEWLINE, start, self._position - 1
        if _is_digit(c) or (c == "." and _is_digit(text[position + 1])):
            self._number(position)
            return NUMBER, start, self._position
        if c == "'" or c == '"':
            return self._string(start, c)
        return self._operator(start, c)

    def _name(self, start):
        text = self._text
        end = start
        seen = ""
        while True:
            letter = text[end].lower()
            if letter not in ("b", "f", "r", "t", "u") or letter in seen:
                break
            seen += letter
            end += 1
            if text[end] == "'" or text[end] == '"':
                self._position = end
                self._check_prefix(start, seen)
                if "f" in seen:
                    return self._string_start(start, "f", "r" in seen)
                if "t" in seen:
                    return self._string_start(start, "t", "r" in seen)
                return self._string(start, text[end])
        while _is_name_character(text[end]):
            end += 1
        self._position = end
        if not self._extra and not text[start:end].isascii():
            self._check_name(start, end)
        return NAME, start, end

    def _check_name(self, start, end):
        name = self._text[start:end]
        if name.isidentifier():
            return
        length = 1
        while name[:length].isidentifier():
            length += 1
        c = name[length - 1]
        self._position = start + length
        if c.isprintable():
            self._fail(f"invalid character '{c}' (U+{ord(c):04X})")
        self._fail(f"invalid non-printable character U+{ord(c):04X}")

    def _check_prefix(self, start, seen):
        for first, second in ("ub", "ur", "uf", "ut", "bf", "bt", "ft"):
            if first in seen and second in seen:
                self._position += 1
                self._fail(f"'{first}' and '{second}' prefixes are incompatible",
                           start + 1 - self._line_start, self._position - self._line_start)

    # ---- Numbers -------------------------------------------------------------

    def _digits(self, is_digit):
        """Step over digits with single underscores between them."""
        text = self._text
        end = self._position
        while True:
            while is_digit(text[end]):
                end += 1
            self._position = end
            if text[end] != "_":
                return
            end += 1
            if not is_digit(text[end]):
                self._position = end
                self._fail("invalid decimal literal")

    def _radix_digits(self, is_digit, name):
        text = self._text
        end = self._position
        while True:
            if text[end] == "_":
                end += 1
            c = text[end]
            if not is_digit(c):
                self._position = end
                self._fail_radix(c, name)
            while is_digit(text[end]):
                end += 1
            if text[end] != "_":
                break
        self._position = end
        if _is_digit(text[end]):
            self._fail_radix(text[end], name)
        self._check_number_end(name)

    def _fail_radix(self, c, name):
        if _is_digit(c):
            self._position += 1
            self._fail(f"invalid digit '{c}' in {name} literal")
        self._fail(f"invalid {name} literal")

    def _number(self, start):
        text = self._text
        if text[start] == "0":
            self._position = start + 2
            radix = text[start + 1]
            if radix == "x" or radix == "X":
                return self._radix_digits(_is_hex_digit, "hexadecimal")
            if radix == "o" or radix == "O":
                return self._radix_digits(_is_octal_digit, "octal")
            if radix == "b" or radix == "B":
                return self._radix_digits(_is_binary_digit, "binary")
        self._position = start
        if text[start] != ".":
            self._digits(_is_digit)
        if text[self._position] == ".":
            self._position += 1
            if _is_digit(text[self._position]):
                self._digits(_is_digit)
        c = text[self._position]
        if c == "e" or c == "E":
            exponent = self._position
            self._position += 1
            c = text[self._position]
            if c == "+" or c == "-":
                self._position += 1
                if not _is_digit(text[self._position]):
                    self._fail("invalid decimal literal")
            elif not _is_digit(c):
                # Not an exponent: the number ends before the letter.
                self._position = exponent
                self._check_number_end("decimal")
                return
            self._digits(_is_digit)
            c = text[self._position]
        if c == "j" or c == "J":
            self._position += 1
            self._check_number_end("imaginary")
            return
        if not self._extra:
            if text[start] == "0":
                self._check_leading_zeros(start)
            self._check_number_end("decimal")

    def _check_leading_zeros(self, start):
        """``007`` is an error, ``000`` and ``007.5`` are numbers."""
        text = self._text
        digits = text[start:self._position].replace("_", "")
        if not digits.isdecimal() or not digits.strip("0"):
            return
        end = start
        while text[end] == "0" or text[end] == "_":
            end += 1
        self._fail("leading zeros in decimal integer literals are not permitted; "
                   "use an 0o prefix for octal integers",
                   start + 1 - self._line_start, end + 1 - self._line_start)

    def _check_number_end(self, name):
        """A letter or digit right after a number: an error, or a warning where
        it begins a keyword that may follow one."""
        if self._extra:
            return
        text = self._text
        end = self._position
        if not _is_name_character(text[end]) or text[end] >= "\x80":
            return
        for word in ("and", "else", "for", "if", "in", "is", "or", "not"):
            if text.startswith(word, end) and (
                    word[0] == "i" or not _is_name_character(text[end + len(word)])):
                if self._warn("invalid " + name + " literal", self._lineno):
                    break
                if word[0] != "i" and self._ends_open and self._implicit_newline and (
                        end + len(word) == len(text) - 1):
                    self._at_end = True
                return
        self._fail("invalid " + name + " literal")

    # ---- Strings -------------------------------------------------------------

    def _string(self, start, quote):
        self._string_line = self._lineno
        self._string_line_start = self._line_start
        text = self._text
        position = self._position
        width = 1
        if text[position + 1] == quote:
            if text[position + 2] != quote:
                self._position = position + 2
                return STRING, start, self._position
            width = 3
        self._position = position + width
        found = 0
        escaped_quote = False
        while found != width:
            c = self._peek()
            if c == "" or (width == 1 and c == "\n"):
                self.ended = c == ""
                self._fail_string(start, quote * width, escaped_quote)
            self._position += 1
            if c == quote:
                found += 1
                continue
            found = 0
            if c == "\\":
                c = self._peek()
                if c == quote:
                    escaped_quote = True
                if c == "\r":
                    self._position += 1
                    c = self._peek()
                if c != "":
                    self._position += 1
        return STRING, start, self._position

    def _fail_string(self, start, quotes, escaped_quote):
        detected = self._lineno
        self._position = start + 1
        self._line_start = self._string_line_start
        self._lineno = self._string_line
        if self._modes:
            # The quote that would end the f-string around it: what is missing
            # is the field's closing brace.
            mode = self._modes[-1]
            if mode.quote == quotes:
                self.ended = False
                opened = self._bracket_lines[self._level - mode.depth + mode.field_depth]
                where = "" if opened == self._lineno else f" to close '{{' on line {opened}"
                self._fail(f"{mode.kind}-string: expecting '}}'{where}")
        if len(quotes) == 3:
            self._fail(f"unterminated triple-quoted string literal (detected at line {detected})")
        hint = "; perhaps you escaped the end quote?" if escaped_quote else ""
        self._fail(f"unterminated string literal (detected at line {detected}){hint}")

    def _string_start(self, start, kind, raw):
        self._string_line = self._lineno
        self._string_line_start = self._line_start
        text = self._text
        position = self._position
        quote = text[position]
        if text[position + 1] == quote and text[position + 2] == quote:
            quote = quote * 3
        self._position = position + len(quote)
        if len(self._modes) + 2 > _MAX_STRING_LEVEL:
            self._fail("too many nested f-strings or t-strings")
        self._modes.append(_StringMode(kind, quote, raw, start, self._line_start, self._lineno))
        return FSTRING_START if kind == "f" else TSTRING_START, start, self._position

    def _open_field(self, mode):
        mode.field_depth += 1
        if mode.field_depth >= _MAX_EXPRESSION_NESTING:
            self._fail(f"{mode.kind}-string: expressions nested too deeply")
        mode.in_text = False

    def _string_text(self, mode):
        """A piece of string text, the end of the string, or the first token
        of a replacement field that begins here."""
        middle = FSTRING_MIDDLE if mode.kind == "f" else TSTRING_MIDDLE
        quote = mode.quote
        start = self._position
        self._start = start
        self._string_line = self._lineno
        c = self._peek()
        self._string_line_start = self._line_start
        if c == "{" and self._text[self._position + 1] != "{":
            self._open_field(mode)
            return self._token()
        if c != "" and self._text.startswith(quote, self._position):
            self._position += len(quote)
            self._modes.pop()
            return FSTRING_END if mode.kind == "f" else TSTRING_END, start, self._position
        named_escape = False
        found = 0
        while found != len(quote):
            c = self._peek()
            in_format = mode.in_format and mode.field_depth >= 0
            if c == "" or (c == "\n" and len(quote) == 1):
                if in_format and c == "\n":
                    self._position += 1
                    self._fail(f"{mode.kind}-string: newlines are not allowed in format "
                               f"specifiers for single quoted {mode.kind}-strings")
                self.ended = c == "" and len(quote) == 3
                self._fail_string_text(mode)
            self._position += 1
            if c == quote[0]:
                found += 1
                continue
            found = 0
            if c == "{":
                end = self._position
                if self._peek() == "{" and not in_format:
                    self._position += 1
                    return middle, start, end
                self._position -= 1
                self._open_field(mode)
                return middle, start, self._position
            if c == "}":
                end = self._position
                if named_escape:
                    return middle, start, end
                if self._peek() == "}" and not in_format and mode.depth == 0:
                    self._position += 1
                    return middle, start, end
                self._position -= 1
                mode.in_text = False
                return middle, start, self._position
            if c == "\\":
                c = self._peek()
                if c == "\r":
                    self._position += 1
                    c = self._peek()
                if c == "{" or c == "}":
                    if not mode.raw and not self._extra:
                        warning, mistake = invalid_escape(c)
                        if self._warn(warning, self._lineno):
                            self._position += 1
                            self._fail(mistake)
                    continue
                if c != "":
                    self._position += 1
                if c == "N" and not mode.raw and self._peek() == "{":
                    self._position += 1
                    named_escape = True
        self._position -= len(quote)
        return middle, start, self._position

    def _fail_string_text(self, mode):
        detected = self._lineno
        self._position = mode.start + 1
        self._line_start = mode.line_start
        self._lineno = mode.first_line
        quoted = "triple-quoted " if len(mode.quote) == 3 else ""
        self._fail(f"unterminated {quoted}{mode.kind}-string literal (detected at line {detected})")

    # ---- Operators -----------------------------------------------------------

    def _operator(self, start, c):
        text = self._text
        mode = self._modes[-1] if self._modes else None
        if c == ":" and mode is not None and mode.depth - 1 == mode.field_depth:
            mode.in_text = True
            mode.in_format = True
            self._position += 1
            return OP, start, self._position
        position = self._position
        if text[position:position + 2] in _TWO_CHARACTER_OPERATORS:
            self._position += 3 if text[position:position + 3] in _THREE_CHARACTER_OPERATORS else 2
            return OP, start, self._position
        if self.flufl and text.startswith("<>", position):
            self._position += 2
            return OP, start, self._position
        if text.startswith("...", position):
            self._position += 3
            return OP, start, self._position
        self._position += 1
        if c == "(" or c == "[" or c == "{":
            if self._level >= _MAX_LEVEL:
                self._fail("too many nested parentheses")
            del self._bracket_lines[self._level:]
            self._bracket_lines.append(self._lineno)
            if not self._extra:
                del self.brackets[self._level:]
                self.brackets.append((c, self._lineno, start - self._line_start))
            self._level += 1
            if mode is not None:
                mode.depth += 1
        elif c == ")" or c == "]" or c == "}":
            if mode is not None and not mode.depth and c == "}":
                self._fail(f"{mode.kind}-string: single '}}' is not allowed")
            if not self._extra:
                self._check_bracket(c, mode)
            if self._level:
                self._level -= 1
            if mode is not None:
                mode.depth -= 1
                if mode.depth < 0:
                    self._fail(f"{mode.kind}-string: unmatched '{c}'")
                if c == "}" and mode.depth == mode.field_depth:
                    mode.field_depth -= 1
                    mode.in_text = True
                    mode.in_format = False
        if c < " " or c == "\x7f":
            self._fail(f"invalid non-printable character U+{ord(c):04X}")
        return OP, start, self._position

    def _check_bracket(self, c, mode):
        """Whether the bracket ``c`` closes the last open one."""
        if not self._level:
            self._fail(f"unmatched '{c}'")
        opening, lineno, _ = self.brackets[self._level - 1]
        if opening + c in ("()", "[]", "{}"):
            return
        if mode is not None and opening == "{" and mode.depth - 1 == mode.field_depth:
            self._fail(f"{mode.kind}-string: unmatched '{c}'")
        where = "" if lineno == self._lineno else f" on line {lineno}"
        self._fail(f"closing parenthesis '{c}' does not match opening parenthesis '{opening}'{where}")


def looks_ahead(kind, text, line, column):
    """Whether CPython met the end of the source at a token that ends at
    ``column`` of the last line: most tokens end with the character after."""
    if text == "." and line[column:] == ".":
        return True
    if column == len(line) and (kind == STRING or kind == FSTRING_END or kind == TSTRING_END):
        # Two quotes may begin a longer one.
        quotes = line[column - 2:]
        return (quotes == "''" or quotes == '""') and (
            column == 2 or line[column - 3] not in "'\"") and (
            kind == STRING and len(text.lstrip("bBrRuU")) == 2 or (
                kind != STRING and line[column - 3:column - 2] in ("f", "F", "r", "R", "t", "T")))
    return column == len(line) and (kind != OP or len(text) < 3)


def invalid_escape(text):
    """The warning for ``\\`` before ``text``, and the message where it is an error."""
    kind = "octal escape sequence. " if len(text) == 3 else "escape sequence. "
    start = "\"\\" + text + "\" is an invalid " + kind
    end = "Did you mean \"\\\\" + text + "\"? A raw string is also an option."
    return start + "Such sequences will not work in the future. " + end, start + end


class EndOfSource(Exception):
    """The source ended inside brackets or after a backslash."""


class SourceTokens(TokenizerIter):
    """The tokens of a whole source as CPython's parser reads them.

    ``read`` gives ``(type, string, (row, column), (end row, end column))``.
    Indentation tokens and the end marker have the column -1. ``brackets`` are
    the open brackets and ``comments`` the places of the comments. ``warn``
    takes the text and line of a SyntaxWarning and tells whether it is an error.
    """

    def __init__(self, readline, filename, ends_open, warn):
        TokenizerIter.__init__(self, readline, extra_tokens=True)
        self._extra = False
        self._filename = filename
        self._ends_open = ends_open
        self.brackets = []
        self.comments = []
        self._warn = warn
        # With ``type_comments`` a "# type: ..." is a token of its own. The rows
        # and ends of the "# type: ignore..." go to ``type_ignores``.
        self.type_comments = False
        self.type_ignores = []
        # Whether the last token, or the failure, met the end of the source.
        self.ended = False
        # Whether the failure is one of the layout: an indentation, a backslash.
        self.layout_failed = False

    def read(self):
        comment = -1
        self.ended = False
        while True:
            modes = self._modes
            if modes and modes[-1].in_text:
                kind, start, end = self._string_text(modes[-1])
            else:
                kind, start, end = self._token()
            if kind == COMMENT:
                comment = start
                self.comments.append((
                    (self._lineno, start - self._line_start), (self._lineno, end - self._line_start)))
                if self.type_comments:
                    found = self._type_comment(start, end)
                    if found == -2:
                        comment = -1
                    elif found >= 0:
                        kind, start = TYPE_COMMENT, found
                        self._comment_newline = False
                        break
            elif kind == NL:
                comment = -1
            else:
                break
        lineno = self._lineno
        text = self._text[start:end]
        if self._ends_open and self._implicit_newline and self._position >= len(self._text) - 2:
            if looks_ahead(kind, text, self._text[:-1], self._position):
                self._at_end = True
        self.ended = self._at_end
        if kind == ENDMARKER or kind == INDENT or kind == DEDENT:
            return kind, "", (lineno, -1), (lineno, -1)
        first_lineno = lineno
        line_start = self._line_start
        if kind == STRING or FSTRING_START <= kind <= FSTRING_END or TSTRING_START <= kind <= TSTRING_END:
            first_lineno = self._string_line
            line_start = self._string_line_start
        end_column = end - self._line_start
        if kind == NEWLINE:
            end_column += 1
            if comment >= 0:
                start = comment
        return kind, text, (first_lineno, start - line_start), (lineno, end_column)

    def _type_comment(self, start, end):
        """Where the type begins in the comment between two positions, -1 if it
        has none and -2 if it says to ignore."""
        text = self._text
        start += 1
        while text[start] in " \t":
            start += 1
        if not text.startswith("type:", start):
            return -1
        start += 5
        if start == end == len(text) - 1 and self._ends_open and self._implicit_newline:
            return -1
        while text[start] in " \t":
            start += 1
        last = text[start + 6] if start + 6 < end else " "
        if not text.startswith("ignore", start) or not last.isascii() or last.isalnum():
            return start
        # Alone in its line, it takes the end of the line with it.
        self.type_ignores.append((self._lineno, text[start + 6:end + self._comment_newline]))
        return -2

    def place(self):
        """The row and column the reader has reached."""
        return self._lineno, self._position - self._line_start

    def drop_indentation(self):
        """Close every block with DEDENT tokens."""
        self._pending = 1 - len(self._indents)
        self._indents = [0]
        self._alternate_indents = [0]

    def rest_is_blank(self):
        """Whether only white space and comments follow the last token."""
        while True:
            c = self._peek()
            if c == "":
                return True
            if c == "#":
                while c != "\n" and c != "":
                    self._position += 1
                    c = self._peek()
            elif c != " " and c != "\t" and c != "\n" and c != "\f":
                return False
            else:
                self._position += 1

    def unclosed(self):
        """The last open bracket as ``(bracket, row, column)``, or None."""
        return self.brackets[self._level - 1] if self._level else None

    def in_string(self):
        return bool(self._modes)

    def in_raw_string(self):
        return bool(self._modes) and self._modes[-1].raw

    def shown_text(self):
        """The line being read, or the lines of a string that does not end."""
        text = self._text[self._line_start:]
        return text[:-1] if self._ends_open and self._implicit_newline else text

    def _fail_source_line(self, kind, message):
        self.layout_failed = True
        text = self.shown_text()
        if kind is SyntaxError:         # after a backslash; counts from the first line
            size = len(self._text[self._buffer_start:self._position - 1].encode("utf-8"))
            shown = text.encode("utf-8")
            column, end_column = len(shown[:size].decode("utf-8", "replace")) + 1, 0
        elif message.startswith("unindent"):
            column, end_column = len(text), -1
        else:
            column, end_column = 1, 0
        raise kind(message, (self._filename, self._lineno, column, text, self._lineno, end_column))
