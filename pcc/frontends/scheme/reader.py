"""Scheme source text to data: R6RS lexical syntax and the Chez Scheme extensions.

`parse_source(text, filename)` returns a `program` node whose children are the
top-level data. The node kinds are

    list, dotted (the last child is the tail), vector, box, record (value: name,
        of a symbol or a gensym)
    fxvector, flvector, bytevector, stencil-vector (value: mask)
    symbol, number, string, char, boolean, gensym (value: name, unique name)
    constant (`eof`, `bwp`, `base-rtd`), script-header
    mark (value: n, the datum of `#n=`) and reference (value: n, `#n#`)

A sized vector `#4(a)` has the value 4. The abbreviations `'x`, `` `x ``, `,x`,
`,@x`, `#'x` and so on, and the primitive syntax `#%x`, are read as the lists
that they stand for, as the language defines them. Brackets make the same
datum as parentheses. Comments, also `#;datum`, have no node.

`#!eof` between data ends the program, as when Chez Scheme loads the file.
Macros are not expanded here: that is a later step over these data.
"""
from pcc.frontends.source_tree import Node, SourceError, SourceText

from .numbers import NotRepresentable, parse_number

WHITESPACE = frozenset(" \t\n\v\f\r\x85\xa0\u1680\u2028\u2029\u202f\u205f\u3000"
                       + "".join(chr(code) for code in range(0x2000, 0x200b)))
LINE_ENDS = frozenset("\n\r\x85\u2028")
DELIMITERS = WHITESPACE | frozenset("()[]\";#{}'`,")
# A symbol also ends at these, but `#` inside a number-like token does not end it.
NUMBER_DELIMITERS = DELIMITERS - {"#"}
NUMBER_LIKE = frozenset("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-+./@|#")
HEX = frozenset("0123456789abcdefABCDEF")
OCTAL = frozenset("01234567")
STRING_ESCAPES = {"\\": "\\", '"': '"', "'": "'", "n": "\n", "a": "\a", "b": "\b", "f": "\f", "r": "\r",
                  "t": "\t", "v": "\v"}
CHARACTER_NAMES = {"space": " ", "tab": "\t", "return": "\r", "page": "\f", "linefeed": "\n", "newline": "\n",
                   "backspace": "\b", "rubout": "\x7f", "nul": "\0", "bel": "\a", "vt": "\v", "esc": "\x1b",
                   "vtab": "\v", "delete": "\x7f", "alarm": "\a", "nel": "\x85", "ls": "\u2028"}
R6RS_CHARACTER_NAMES = frozenset("nul alarm backspace tab linefeed newline vtab page return esc space delete".split())
ABBREVIATIONS = {"'": "quote", "`": "quasiquote", ",": "unquote", ",@": "unquote-splicing", "#'": "syntax",
                 "#`": "quasisyntax", "#,": "unsyntax", "#,@": "unsyntax-splicing"}
VECTORS = {"fx": "fxvector", "fl": "flvector", "u8": "bytevector", "s": "stencil-vector"}
FIXNUM_LIMIT = 1 << 60


class _Frame:
    """An open list, vector or prefix that still collects data."""

    __slots__ = ("kind", "offset", "closer", "value", "items", "dot")

    def __init__(self, kind, offset, closer=None, value=None):
        self.kind, self.offset, self.closer, self.value = kind, offset, closer, value
        self.items, self.dot = [], None


class Reader:
    def __init__(self, text, filename):
        self.source, self.text, self.at = SourceText(text, filename), text, 0
        self.r6rs = self.fold_case = False
        self.marks, self.references = {}, []

    # Diagnostics ---------------------------------------------------------

    def error(self, offset, message):
        raise SourceError(self.source.position(offset), message)

    def extension(self, offset, what):
        if self.r6rs:
            self.error(offset, what + " syntax is not allowed in #!r6rs mode")

    # Characters ----------------------------------------------------------

    def peek(self, distance=0):
        index = self.at + distance
        return self.text[index] if index < len(self.text) else ""

    def require_delimiter(self, start, what):
        character = self.peek()
        if character and character not in DELIMITERS:
            self.error(start, f"invalid delimiter {character} for {what}")

    def code_point(self, start, digits, what):
        value = int(digits, 16)
        if value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
            self.error(start, f"invalid code point value in {what}: {digits}")
        return chr(value)

    def hex_escape(self, start, what):
        """`\\x41;` with the position after the x."""
        begin = self.at
        while self.peek() in HEX and self.peek():
            self.at += 1
        if self.peek() != ";":
            self.error(start, f"invalid character in {what}")
        # `\x;` is code point 0, as Chez Scheme reads it.
        digits = self.text[begin:self.at] or "0"
        self.at += 1
        return self.code_point(start, digits, what)

    # Tokens --------------------------------------------------------------

    def skip_blank(self):
        text, size = self.text, len(self.text)
        while self.at < size:
            character = text[self.at]
            if character in WHITESPACE:
                self.at += 1
            elif character == ";":
                while self.at < size and text[self.at] not in LINE_ENDS:
                    self.at += 1
            elif character == "#" and self.peek(1) == "|":
                self.block_comment()
            else:
                return

    def block_comment(self):
        start, depth = self.at, 0
        self.at += 2
        while True:
            pair = self.text[self.at:self.at + 2]
            if len(pair) < 2:
                self.error(start, "unexpected end of file reading a block comment")
            if pair == "|#":
                self.at += 2
                if depth == 0:
                    return
                depth -= 1
            elif pair == "#|":
                self.at += 2
                depth += 1
            else:
                self.at += 1

    def string(self):
        start, parts = self.at, []
        self.at += 1
        while True:
            character = self.peek()
            if not character:
                self.error(start, "unexpected end of file reading a string")
            here = self.at
            self.at += 1
            if character == '"':
                return Node("string", self.source.position(start), "".join(parts))
            if character == "\\":
                parts.append(self.string_escape(start, here))
            elif character in "\n\x85\u2028\r":
                if character == "\r" and self.peek() in ("\n", "\x85"):
                    self.at += 1
                parts.append("\n")
            else:
                parts.append(character)

    def string_escape(self, start, here):
        character = self.peek()
        if not character:
            self.error(start, "unexpected end of file reading a string")
        self.at += 1
        if character in STRING_ESCAPES:
            if character == "'":
                self.extension(here, "\\' string character")
            return STRING_ESCAPES[character]
        if character == "x":
            return self.hex_escape(here, "string hex escape")
        if character in OCTAL:
            self.extension(here, "octal string character")
            digits = character + self.text[self.at:self.at + 2]
            if len(digits) != 3 or not set(digits) <= OCTAL or int(digits, 8) > 255:
                self.error(here, "invalid string character \\" + digits)
            self.at += 2
            return chr(int(digits, 8))
        # Backslash, blanks, line end, blanks: a continued line.
        self.at -= 1
        while self.peek() and self.peek() in WHITESPACE and self.peek() not in LINE_ENDS:
            self.at += 1
        ending = self.peek()
        if not ending or ending not in LINE_ENDS:
            self.error(here, "invalid string character \\" + character)
        self.at += 1
        if ending == "\r" and self.peek() in ("\n", "\x85"):
            self.at += 1
        while self.peek() and self.peek() in WHITESPACE and self.peek() not in LINE_ENDS:
            self.at += 1
        return ""

    def character(self, start):
        """After `#\\`."""
        character = self.peek()
        if not character:
            self.error(start, "unexpected end of file reading a character")
        self.at += 1
        begin = self.at - 1
        if "a" <= character <= "z" or "A" <= character <= "Z" or character in OCTAL:
            while self.peek() and self.peek() not in DELIMITERS:
                self.at += 1
        name = self.text[begin:self.at]
        position = self.source.position(start)
        if len(name) == 1:
            self.require_delimiter(start, "character")
            return Node("char", position, name)
        if name[0] == "x" and set(name[1:]) <= HEX:
            return Node("char", position, self.code_point(start, name[1:], "character"))
        if name[0] in OCTAL:
            self.extension(start, "octal character")
            if len(name) != 3 or not set(name) <= OCTAL or int(name, 8) > 255:
                self.error(start, "invalid character #\\" + name)
            return Node("char", position, chr(int(name, 8)))
        found = CHARACTER_NAMES.get(name.casefold() if self.fold_case else name)
        if found is None or self.r6rs and name not in R6RS_CHARACTER_NAMES:
            self.error(start, "invalid character name #\\" + name)
        return Node("char", position, found)

    def symbol_text(self, start, prefix=""):
        """The rest of a symbol: escapes are decoded, unescaped text is folded."""
        parts, escaped = [prefix], False
        while True:
            character = self.peek()
            if character == "\\":
                here = self.at
                self.at += 1
                if self.peek() == "x":
                    self.at += 1
                    parts.append(self.hex_escape(here, "symbol hex escape"))
                    continue
                self.extension(here, "non-hex back-slash symbol escape")
                if not self.peek():
                    self.error(start, "unexpected end of file reading a symbol")
                parts.append(self.peek())
                self.at += 1
                escaped = True
            elif character == "|":
                self.extension(self.at, "|...| symbol escape")
                self.at += 1
                end = self.text.find("|", self.at)
                if end < 0:
                    self.error(start, "unexpected end of file reading a symbol")
                parts.append(self.text[self.at:end])
                self.at, escaped = end + 1, True
            elif not character or character in DELIMITERS:
                break
            else:
                parts.append(character)
                self.at += 1
        name = "".join(parts)
        return name.casefold() if self.fold_case and not escaped else name

    def symbol(self, start, prefix=""):
        return Node("symbol", self.source.position(start), self.symbol_text(start, prefix))

    def number(self, start, *, or_symbol):
        """A token that starts like a number; anything else in it makes a symbol."""
        end = self.at
        while end < len(self.text) and self.text[end] in NUMBER_LIKE and not (self.r6rs and self.text[end] == "#"
                                                                              and end > start):
            end += 1
        following = self.text[end:end + 1]
        if or_symbol and following and following not in NUMBER_DELIMITERS and not (self.r6rs and following == "#"):
            prefix, self.at = self.text[start:end], end
            return self.symbol(start, prefix)
        if not or_symbol:
            while end < len(self.text) and self.text[end] not in NUMBER_DELIMITERS:
                end += 1
        text, self.at = self.text[start:end], end
        try:
            number = parse_number(text)
        except NotRepresentable:
            self.error(start, "cannot represent " + text)
        if number is not None:
            if number.extended:
                self.extension(start, text + " number")
            return Node("number", self.source.position(start), number.value)
        if not or_symbol:
            self.error(start, "invalid number syntax " + text)
        self.extension(start, text + " symbol")
        return Node("symbol", self.source.position(start), text.casefold() if self.fold_case else text)

    def gensym(self, start):
        """`#{name unique}` after the brace."""
        names = []
        for _ in range(2):
            while self.peek() and self.peek() in WHITESPACE:
                self.at += 1
            names.append(self.symbol_text(start))
        if self.peek() != "}":
            self.error(start, "expected close brace terminating gensym syntax")
        self.at += 1
        return Node("gensym", self.source.position(start), tuple(names))

    def boolean(self, start):
        letter = self.peek().lower()
        name = "true" if letter == "t" else "false"
        self.at += 1
        if self.peek().isalpha():
            end = self.at + len(name) - 1
            if self.text[self.at:end].lower() != name[1:]:
                self.error(start, "invalid boolean " + self.text[start:end])
            self.extension(start, "alternative boolean")
            self.at = end
        self.require_delimiter(start, "boolean")
        return Node("boolean", self.source.position(start), letter == "t")

    def primitive(self, start, level=None):
        """`#%car` and `#3%car` stand for lists that start with $primitive."""
        self.extension(start, "#% primitive")
        self.at += 1
        position = self.source.position(start)
        items = [Node("symbol", position, "$primitive")]
        if level is not None:
            items.append(Node("number", position, level))
        items.append(self.symbol(self.at))
        return Node("list", position, None, items)

    def hash_bang(self, start):
        """`#!eof` and its kind are data; the reader modes return None."""
        for name in ("r6rs", "fold-case", "no-fold-case", "chezscheme"):
            if self.text.startswith(name, self.at):
                self.at += len(name)
                if name in ("r6rs", "chezscheme"):
                    self.r6rs = name == "r6rs"
                else:
                    self.fold_case = name == "fold-case"
                return None
        begin = self.at
        while self.peek() and self.peek() not in DELIMITERS:
            self.at += 1
        name = self.text[begin:self.at]
        if name not in ("eof", "bwp", "base-rtd"):
            self.error(start, "invalid syntax #!" + name)
        self.extension(start, "#!" + name)
        return Node("constant", self.source.position(start), name)

    def hash_vector(self, start, size=None):
        """`#vu8(`, `#vfx(`, `#vfl(`, `#5vs(` after the v."""
        begin = self.at
        while self.peek() and self.peek() not in DELIMITERS:
            self.at += 1
        name = self.text[begin:self.at]
        kind = VECTORS.get(name)
        if kind is None:
            self.error(start, "invalid syntax " + self.text[start:self.at])
        if self.peek() != "(":
            self.error(start, "expected left paren after " + self.text[start:self.at])
        self.at += 1
        if name != "u8" or size is not None:
            self.extension(start, kind)
        if kind == "stencil-vector" and size is None:
            self.error(start, "mask required for stencil vector")
        return _Frame(kind, start, ")", size)

    def hash_number(self, start):
        """`#4(`, `#10r12`, `#0=`, `#0#`, `#2%car`, `#4vfx(` at the first digit."""
        begin = self.at
        while "0" <= self.peek() <= "9":
            self.at += 1
        digits, character = self.text[begin:self.at], self.peek()
        value = int(digits)
        if character == "(":
            self.extension(start, "#<n>(...) vector")
            self.at += 1
            return _Frame("vector", start, ")", value)
        if character and character in "rR":
            self.at = start
            return self.number(start, or_symbol=False)
        if character == "=":
            self.extension(start, "#<n>= mark")
            self.at += 1
            if value in self.marks:
                self.error(start, f"duplicate mark #{value}= seen")
            self.marks[value] = start
            return _Frame("mark", start, None, value)
        if character == "#":
            self.extension(start, "#<n># insert")
            self.at += 1
            self.references.append((value, start))
            return Node("reference", self.source.position(start), value)
        if character == "v":
            self.at += 1
            return self.hash_vector(start, value)
        if character == "%" and value in (2, 3):
            return self.primitive(start, value)
        self.error(start, f"invalid sharp-sign prefix #{digits}{character}")

    def hash(self, start):
        """A node, a frame that needs more data, or None after a reader mode."""
        self.at += 1
        character = self.peek()
        if not character:
            self.error(start, "unexpected end of file reading a # prefix")
        if character in "fFtT":
            return self.boolean(start)
        if "0" <= character <= "9":
            return self.hash_number(start)
        if character in "xXoObBdDiIeE":
            self.at = start
            return self.number(start, or_symbol=False)
        if character == "%":
            return self.primitive(start)
        self.at += 1
        if character == "\\":
            return self.character(start)
        if character == "(":
            return _Frame("vector", start, ")")
        if character in "'`,":
            return self.abbreviation(start, "#" + character)
        if character == "[":
            self.extension(start, "#[...] record")
            return _Frame("record", start, "]")
        if character == "{":
            self.extension(start, "#{...} gensym")
            return self.gensym(start)
        if character == "&":
            self.extension(start, "#& box")
            return _Frame("box", start)
        if character == ";":
            return _Frame("comment", start)
        if character == "!":
            return self.hash_bang(start)
        if character == "v":
            return self.hash_vector(start)
        if character == ":":
            self.extension(start, "#: gensym")
            return Node("gensym", self.source.position(start), (self.symbol_text(start), None))
        if character == "@":
            self.error(start, "fast-load data is not source text")
        self.error(start, "invalid sharp-sign prefix #" + character)

    def abbreviation(self, start, spelling):
        if spelling.endswith(",") and self.peek() == "@":
            self.at += 1
            spelling += "@"
        return _Frame("abbreviation", start, None, ABBREVIATIONS[spelling])

    def dots(self, start):
        """`.` as punctuation returns the string "."; `...` and `.5` are atoms."""
        following = self.peek(1)
        if not following or following in DELIMITERS:
            self.at += 1
            return "."
        if following != ".":
            return self.number(start, or_symbol=True)
        node = self.symbol(start)
        if node.value != "...":
            self.extension(start, node.value + " symbol")
        return node

    # Data ----------------------------------------------------------------

    def atom_or_opening(self, start, character):
        if character == "(":
            self.at += 1
            return _Frame("list", start, ")")
        if character == "[":
            self.at += 1
            return _Frame("list", start, "]")
        if character == '"':
            return self.string()
        if character == "#":
            return self.hash(start)
        if character in "'`,":
            self.at += 1
            return self.abbreviation(start, character)
        if character == ".":
            return self.dots(start)
        if character in "{}":
            self.extension(start, "brace")
            self.at += 1
            return Node("symbol", self.source.position(start), character)
        if "0" <= character <= "9":
            return self.number(start, or_symbol=True)
        if character in "+-":
            following = self.peek(1)
            if not following or following in DELIMITERS or character == "-" and following == ">":
                return self.symbol(start)
            return self.number(start, or_symbol=True)
        return self.symbol(start)

    def program(self):
        """Every top-level datum; an explicit stack holds the open ones."""
        data = self.script_header()
        stack = []
        while True:
            self.skip_blank()
            start, character = self.at, self.peek()
            if not character:
                if stack:
                    self.unfinished(stack)
                return data
            if character in ")]":
                self.at += 1
                datum = self.close(stack, start, character)
            else:
                datum = self.atom_or_opening(start, character)
                if datum is None:
                    continue
                if isinstance(datum, _Frame):
                    stack.append(datum)
                    continue
                if datum == ".":
                    self.dot(stack, start)
                    continue
            # A finished datum completes every prefix that waits for it.
            while stack and stack[-1].closer is None:
                datum = self.apply_prefix(stack.pop(), datum)
                if datum is None:
                    break
            if datum is None:
                continue
            if stack:
                self.collect(stack[-1], datum)
                continue
            if datum.kind == "constant" and datum.value == "eof":
                return data
            for value, offset in self.references:
                if value not in self.marks:
                    self.error(offset, f"mark #{value}= missing")
            self.marks, self.references = {}, []
            data.append(datum)

    def script_header(self):
        """`#! /usr/bin/scheme --script` on the first line."""
        if self.text[:3] not in ("#! ", "#!/"):
            return []
        end = self.text.find("\n")
        self.at = len(self.text) if end < 0 else end
        return [Node("script-header", self.source.position(0), self.text[2:self.at].strip())]

    def unfinished(self, stack):
        frame = next((item for item in reversed(stack) if item.closer is not None), stack[-1])
        what = "bracketed list" if frame.kind == "list" and frame.closer == "]" else (
            frame.value if frame.kind == "abbreviation" else frame.kind)
        self.error(frame.offset, f"unexpected end of file reading a {what}")

    def close(self, stack, start, character):
        name = "parenthesis" if character == ")" else "bracket"
        if not stack or stack[-1].closer is None:
            self.error(start, "unexpected close " + name)
        frame = stack[-1]
        if frame.closer != character:
            if frame.kind != "list":
                self.error(start, "unexpected close " + name)
            self.error(frame.offset, "parenthesized list terminated by bracket" if character == "]" else
                       "bracketed list terminated by parenthesis")
        if frame.dot is not None and len(frame.items) == frame.dot:
            self.error(start, "expected one item after dot (.)")
        stack.pop()
        position = self.source.position(frame.offset)
        kind, value, items = frame.kind, frame.value, frame.items
        if kind == "list":
            return Node("dotted" if frame.dot is not None else "list", position, None, items)
        if kind == "record":
            if not items or items[0].kind not in ("symbol", "gensym"):
                self.error(frame.offset, "non-symbol found after #[")
            return Node("record", position, items[0].value, items[1:])
        if kind == "stencil-vector":
            if value.bit_count() != len(items):
                self.error(frame.offset, ("too many" if len(items) > value.bit_count() else "not enough")
                           + " stencil vector elements supplied")
        elif value is not None and len(items) > value:
            self.error(frame.offset, f"too many {kind} elements supplied")
        return Node(kind, position, value, items)

    def dot(self, stack, start):
        if not stack or stack[-1].kind != "list" or not stack[-1].items or stack[-1].dot is not None:
            self.error(start, "unexpected dot (.)")
        stack[-1].dot = len(stack[-1].items)

    def collect(self, frame, datum):
        if frame.dot is not None and len(frame.items) > frame.dot:
            self.error(self.source_offset(datum), "more than one item found after dot (.)")
        number = datum.value if datum.kind == "number" else None
        if frame.kind == "bytevector" and not (type(number) is int and 0 <= number <= 255):
            self.error(self.source_offset(datum), "invalid value found in bytevector")
        if frame.kind == "fxvector" and not (type(number) is int and -FIXNUM_LIMIT <= number < FIXNUM_LIMIT):
            self.error(self.source_offset(datum), "non-fixnum found in fxvector")
        if frame.kind == "flvector" and type(number) is not float:
            self.error(self.source_offset(datum), "non-flonum found in flvector")
        frame.items.append(datum)

    def source_offset(self, node):
        return self.source.line_starts[node.position.line - 1] + node.position.column - 1

    def apply_prefix(self, frame, datum):
        position = self.source.position(frame.offset)
        if frame.kind == "comment":
            return None
        if frame.kind == "abbreviation":
            return Node("list", position, None, [Node("symbol", position, frame.value), datum])
        return Node(frame.kind, position, frame.value, [datum])  # box and mark


def parse_source(text, filename="<scheme>"):
    """Read one file; the module docstring lists the node kinds."""
    reader = Reader(text, filename)
    return Node("program", reader.source.position(0), None, reader.program())
