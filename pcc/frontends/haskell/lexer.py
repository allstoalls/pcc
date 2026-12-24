"""The scanner: header pragmas, then tokens with the column that layout uses.

A token kind is one of: reserved (keywords, punctuation, reserved operators),
varid, conid, qvarid, qconid, varsym, consym, qvarsym, qconsym, prefix and
tight (an operator with special meaning because of the space around it),
integer, fraction, char, string, primitive, label, ipvar, quasi, pragma,
pragma-end, eof. Layout adds the kind virtual.
"""
import unicodedata

from ..source_tree import Node, SourceError, SourceText, Token
from .extensions import check_name

_LOWER = frozenset("abcdefghijklmnopqrstuvwxyz_")
_UPPER = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
_DIGITS = frozenset("0123456789")
_IDENT = _LOWER | _UPPER | _DIGITS | frozenset("'")
_SYMBOL = frozenset("!#$%&*+./<=>?@\\^|-~:")
_SPACE = frozenset(" \t\f\v\r")
_BASE_DIGITS = {2: frozenset("01"), 8: frozenset("01234567"), 10: _DIGITS,
                16: frozenset("0123456789abcdefABCDEF")}
_BRACKETS = frozenset("()[],;`{}")
_SMART_QUOTES = frozenset("\u201c\u201d\u2018\u2019")

_KEYWORDS = frozenset((
    "case", "class", "data", "default", "deriving", "do", "else", "forall", "if", "import", "in", "infix", "infixl",
    "infixr", "instance", "let", "module", "newtype", "of", "then", "type", "where", "_"))
# keyword: the extensions of which one must be on.
_EXTENSION_KEYWORDS = {
    "foreign": ("ForeignFunctionInterface",), "mdo": ("RecursiveDo",), "rec": ("RecursiveDo", "Arrows"),
    "proc": ("Arrows",), "pattern": ("PatternSynonyms",), "static": ("StaticPointers",),
    "by": ("TransformListComp",), "using": ("TransformListComp",),
}
_OPERATORS = {
    "..": (), "::": (), "=": (), "\\": (), "|": (), "<-": (), "->": (), "=>": (),
    "-<": ("Arrows",), ">-": ("Arrows",), "-<<": ("Arrows",), ">>-": ("Arrows",),
}
_UNICODE_OPERATORS = {
    "\u2237": "::", "\u21d2": "=>", "\u2192": "->", "\u2190": "<-", "\u2200": "forall", "\u22b8": "\u22b8",
    "\u2919": "-<", "\u291a": ">-", "\u291b": "-<<", "\u291c": ">>-",
}

# Pragmas that become tokens, by normalized name.
_PRAGMAS = frozenset((
    "RULES", "INLINE", "INLINABLE", "NOINLINE", "OPAQUE", "SPECIALIZE", "SOURCE", "WARNING", "DEPRECATED", "SCC",
    "UNPACK", "NOUNPACK", "ANN", "MINIMAL", "OVERLAPS", "OVERLAPPABLE", "OVERLAPPING", "INCOHERENT", "CTYPE",
    "COMPLETE"))
_TWO_WORD_PRAGMAS = frozenset(("INLINE CONLIKE", "NOINLINE CONLIKE", "SPECIALIZE INLINE", "SPECIALIZE NOINLINE"))
_PRAGMA_SPELLINGS = {"INLINEABLE": "INLINABLE", "NOTINLINE": "NOINLINE", "SPECIALISE": "SPECIALIZE",
                     "CONSTRUCTORLIKE": "CONLIKE"}
_HEADER_PRAGMAS = frozenset(("LANGUAGE", "OPTIONS", "OPTIONS_GHC", "OPTIONS_HADDOCK", "INCLUDE"))

_PRIMITIVE_TYPES = frozenset((
    "Word", "Word8", "Word16", "Word32", "Word64", "Int", "Int8", "Int16", "Int32", "Int64"))

_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "\\": "\\", '"': '"',
            "'": "'"}
# SOH precedes SO because the longest name wins.
_ASCII_NAMES = (
    ("NUL", 0), ("SOH", 1), ("STX", 2), ("ETX", 3), ("EOT", 4), ("ENQ", 5), ("ACK", 6), ("BEL", 7), ("BS", 8),
    ("HT", 9), ("LF", 10), ("VT", 11), ("FF", 12), ("CR", 13), ("SO", 14), ("SI", 15), ("DLE", 16), ("DC1", 17),
    ("DC2", 18), ("DC3", 19), ("DC4", 20), ("NAK", 21), ("SYN", 22), ("ETB", 23), ("CAN", 24), ("EM", 25),
    ("SUB", 26), ("ESC", 27), ("FS", 28), ("GS", 29), ("RS", 30), ("US", 31), ("SP", 32), ("DEL", 127))

_CATEGORY_CLASSES = {"Lu": "upper", "Lt": "upper", "Ll": "lower", "Lo": "lower", "Lm": "ident", "Mn": "ident",
                     "Nd": "digit", "Nl": "digit", "No": "digit", "Zs": "space", "Pc": "symbol", "Pd": "symbol",
                     "Po": "symbol", "Sm": "symbol", "Sc": "symbol", "Sk": "symbol", "So": "symbol"}


def _character_class(char):
    """The class of a character outside ASCII: upper, lower, ident, digit, symbol, space or graphic."""
    return _CATEGORY_CLASSES.get(unicodedata.category(char), "graphic")


class Header:
    """The pragmas before the first token, the switches they contain and where the body starts."""

    def __init__(self):
        self.pragmas, self.switches, self.definitions, self.end = [], [], {}, 0


class Scanner:
    def __init__(self, source, extensions=frozenset()):
        self.source, self.text, self.end = source, source.text, len(source.text)
        self.extensions = extensions
        self.tokens = []
        self.columns = []  # The layout column of each token; tab stops are 8 apart.
        self.ignored = []  # Nodes for pragmas that are comments to this language.
        self.has_tabs = "\t" in source.text
        self.spaced, self.first = False, True
        self.keywords = set(_KEYWORDS)
        for word, names in _EXTENSION_KEYWORDS.items():
            if any(name in extensions for name in names):
                self.keywords.add(word)
        self.operators = {text for text, names in _OPERATORS.items()
                          if not names or any(name in extensions for name in names)}
        self.magic_hash = "MagicHash" in extensions
        self.unboxed = "UnboxedTuples" in extensions or "UnboxedSums" in extensions
        self.lexical_negation = "LexicalNegation" in extensions
        self.negative_literals = "NegativeLiterals" in extensions or self.lexical_negation
        self.unicode_syntax = "UnicodeSyntax" in extensions
        self.arrows = "Arrows" in extensions
        self.quotes = "TemplateHaskellQuotes" in extensions

    def error(self, offset, message, code=None):
        return SourceError(self.source.position(offset), message, code=code)

    def emit(self, kind, text, offset, value=None):
        self.tokens.append(Token(kind, text, self.source.position(offset), value, self.spaced, self.first))
        self.columns.append(self.column(offset))
        self.spaced = self.first = False

    def column(self, offset):
        start = self.text.rfind("\n", 0, offset) + 1
        if not self.has_tabs or self.text.find("\t", start, offset) < 0:
            return offset - start + 1
        column = 1
        for index in range(start, offset):
            column = (column - 1) // 8 * 8 + 9 if self.text[index] == "\t" else column + 1
        return column

    # White space, comments and pragma names.

    def skip(self, offset):
        """Skip white space and comments, noting whether a new line was started."""
        text, end = self.text, self.end
        while offset < end:
            char = text[offset]
            if char == "\n":
                self.first = self.spaced = True
                offset += 1
                if text.startswith("#", offset) or text.startswith(" #!", offset):
                    offset = self.line_marker(offset)
            elif char in _SPACE:
                self.spaced = True
                offset += 1
            elif char == "-" and text.startswith("--", offset):
                after = offset + 2
                while after < end and text[after] == "-":
                    after += 1
                if after < end and self.is_symbol(text[after]):
                    return offset
                self.spaced = True
                offset = text.find("\n", after)
                if offset < 0:
                    return end
            elif char == "{" and text.startswith("{-", offset):
                if text.startswith("#", offset + 2):
                    return offset
                self.spaced = True
                offset = self.nested_comment(offset)
            elif char > "\x7f" and _character_class(char) == "space":
                self.spaced = True
                offset += 1
            else:
                return offset
        return offset

    def line_marker(self, offset):
        """Skip a script line, or a `# 12 "file"` or `#pragma` line that a preprocessor left."""
        text = self.text
        marker = text[offset + 1:offset + 2] in _DIGITS or text[offset + 2:offset + 3] in _DIGITS \
            and text[offset + 1] == " "
        if not marker and not text.startswith(("#line", "#pragma ", "#!", " #!"), offset):
            return offset
        finish = self.text.find("\n", offset)
        finish = self.end if finish < 0 else finish
        self.ignored.append(Node("line-marker", self.source.position(offset), self.text[offset:finish]))
        return finish

    def nested_comment(self, offset):
        text, depth, cursor = self.text, 1, offset + 2
        while depth:
            close = text.find("-}", cursor)
            if close < 0:
                raise self.error(offset, "unterminated nested comment")
            opened = text.find("{-", cursor, close)
            if opened >= 0:
                depth += 1
                cursor = opened + 2
            else:
                depth -= 1
                cursor = close + 2
        return cursor

    def pragma_word(self, offset):
        while offset < self.end and (self.text[offset] in _SPACE or self.text[offset] == "\n"):
            offset += 1
        start = offset
        while offset < self.end and (self.text[offset] in _IDENT or self.text[offset] == "-") \
                and self.text[offset] != "'" and not self.text.startswith("-}", offset):
            offset += 1
        word = self.text[start:offset].upper()
        return _PRAGMA_SPELLINGS.get(word, word), offset

    def is_symbol(self, char):
        return char in _SYMBOL if char <= "\x7f" else _character_class(char) == "symbol"

    def is_ident(self, char):
        return char in _IDENT if char <= "\x7f" else _character_class(char) in ("upper", "lower", "ident", "digit")

    # The file header.

    def header(self):
        """Read the pragmas before the first token. Called on its own before the extensions are known."""
        found = Header()
        offset = self.line_marker(0) if self.text.startswith(("#", " #!")) else 0
        while True:
            offset = self.skip(offset)
            if not self.text.startswith("{-#", offset):
                break
            word, after = self.pragma_word(offset + 3)
            if word in _HEADER_PRAGMAS:
                offset = self.header_pragma(found, word, offset, after)
            elif word in _PRAGMAS or word == "COLUMN":
                break
            else:
                offset = self.ignored_pragma(offset)
        found.end = offset
        return found

    def header_pragma(self, found, word, start, offset):
        position = self.source.position(start)
        if word != "LANGUAGE":
            finish = self.text.find("#-}", offset)
            if finish < 0:
                raise self.error(start, f"unterminated {word} pragma")
            body = " ".join(self.text[offset:finish].split())
            found.pragmas.append(Node("options", position, (word, body)))
            if word in ("OPTIONS", "OPTIONS_GHC"):
                self.options(found, body.split(), position)
            return finish + 3
        names = []
        while True:
            offset = self.skip(offset)
            begin = offset
            while offset < self.end and self.is_ident(self.text[offset]):
                offset += 1
            name = self.text[begin:offset]
            if not name:
                raise self.error(offset, "expected an extension name")
            check_name(name, self.source.position(begin))
            names.append(Node("extension", self.source.position(begin), name))
            found.switches.append(name)
            offset = self.skip(offset)
            if self.text.startswith("#-}", offset):
                break
            if not self.text.startswith(",", offset):
                raise self.error(offset, "expected , or #-} in a LANGUAGE pragma")
            offset += 1
        found.pragmas.append(Node("language", position, None, names))
        return offset + 3

    def options(self, found, words, position):
        for word in words:
            if word.startswith("-X"):
                check_name(word[2:], position)
                found.switches.append(word[2:])
            elif word == "-cpp":
                found.switches.append("CPP")
            elif word.startswith("-D"):
                name, separator, body = word[2:].partition("=")
                found.definitions[name] = body if separator else "1"

    def ignored_pragma(self, offset):
        finish = self.nested_comment(offset)
        self.ignored.append(Node("ignored-pragma", self.source.position(offset), self.text[offset:finish]))
        self.spaced = True
        return finish

    # Tokens.

    def scan(self, offset=0):
        """Scan from `offset` to the end of the text."""
        text = self.text
        while True:
            offset = self.skip(offset)
            if offset >= self.end:
                break
            char = text[offset]
            if char in _LOWER:
                offset = self.variable(offset)
            elif char in _UPPER:
                offset = self.constructor(offset)
            elif char in _DIGITS:
                offset = self.number(offset, offset)
            elif char in _SYMBOL:
                offset = self.symbols(offset)
            elif char in _BRACKETS:
                offset = self.bracket(offset)
            elif char == '"':
                offset = self.string(offset)
            elif char == "'":
                offset = self.quote(offset)
            else:
                offset = self.other(offset)
        self.emit("eof", "end of file", offset)

    def other(self, offset):
        char = self.text[offset]
        group = _character_class(char) if char > "\x7f" else "control"
        if group == "upper":
            return self.constructor(offset)
        if group == "lower":
            return self.variable(offset)
        if group == "symbol":
            return self.symbols(offset)
        if char in _SMART_QUOTES:
            raise self.error(offset, f"{char} is not a quotation mark of a literal")
        if self.unicode_syntax and char in "\u27e6\u27e7" and self.quotes:
            self.emit("reserved", "[|" if char == "\u27e6" else "|]", offset)
            return offset + 1
        if self.unicode_syntax and char in "\u2987\u2988" and self.arrows:
            self.emit("reserved", "(|" if char == "\u2987" else "|)", offset)
            return offset + 1
        raise self.error(offset, f"unexpected character {char!r}")

    def identifier_end(self, offset):
        text, end = self.text, self.end
        while offset < end:
            char = text[offset]
            if char not in _IDENT and (char <= "\x7f" or not self.is_ident(char)):
                break
            offset += 1
        return offset

    def hashes(self, offset):
        if self.magic_hash:
            while offset < self.end and self.text[offset] == "#":
                offset += 1
        return offset

    def variable(self, start):
        offset = self.identifier_end(start)
        after = self.hashes(offset)
        word = self.text[start:after]
        if word in self.keywords:
            self.emit("reserved", word, start)
        elif word == "cases" and "LambdaCase" in self.extensions and self.after_backslash():
            self.emit("reserved", word, start)
        else:
            self.emit("varid", word, start)
        return after

    def after_backslash(self):
        return bool(self.tokens) and self.tokens[-1].kind == "reserved" and self.tokens[-1].text == "\\"

    def constructor(self, start):
        """A constructor, or a name qualified by the constructors before its dots."""
        text, offset = self.text, start
        while True:
            offset = self.identifier_end(offset)
            following = text[offset + 1:offset + 2]
            if not text.startswith(".", offset) or not following:
                break
            if following in _UPPER or following > "\x7f" and _character_class(following) == "upper":
                offset += 1
                continue
            if following in _LOWER or following > "\x7f" and _character_class(following) == "lower":
                after = self.identifier_end(offset + 1)
                word = text[offset + 1:after]
                if word == "do" or word == "mdo" and "RecursiveDo" in self.extensions:
                    if "QualifiedDo" not in self.extensions:
                        raise self.error(start, f"{text[start:after]} needs the QualifiedDo extension")
                    self.emit("reserved", word, start, text[start:offset])
                    return after
                after = self.hashes(after)
                self.emit("qvarid", text[start:after], start)
                return after
            if self.is_symbol(following):
                after = offset + 1
                while after < self.end and self.is_symbol(text[after]):
                    after += 1
                self.emit("qconsym" if following == ":" else "qvarsym", text[start:after], start)
                return after
            break
        qualified = "." in text[start:offset]
        after = self.hashes(offset)
        self.emit("qconid" if qualified else "conid", text[start:after], start)
        return after

    def bracket(self, offset):
        text, char = self.text, self.text[offset]
        if char == "{" and text.startswith("{-#", offset):
            return self.pragma(offset)
        if char == "(":
            if self.unboxed and text.startswith("(#", offset):
                self.emit("reserved", "(#", offset)
                return offset + 2
            if self.arrows and text.startswith("(|", offset) and text[offset + 2:offset + 3] not in _SYMBOL:
                self.emit("reserved", "(|", offset)
                return offset + 2
        elif char == "[":
            quoted = self.quotation(offset)
            if quoted is not None:
                return quoted
        self.emit("reserved", char, offset)
        return offset + 1

    def quotation(self, offset):
        """`[|`, `[||`, `[e|`, `[p|`, `[d|`, `[t|` and quasi-quotations; None for a plain bracket."""
        text = self.text
        for opening in ("[||", "[|"):
            if text.startswith(opening, offset):
                self.emit("reserved", opening, offset)
                return offset + len(opening)
        if self.quotes:
            for opening, meaning in (("[e||", "[||"), ("[e|", "[|"), ("[p|", "[p|"), ("[d|", "[d|"), ("[t|", "[t|")):
                if text.startswith(opening, offset):
                    self.emit("reserved", meaning, offset)
                    return offset + len(opening)
        if "QuasiQuotes" not in self.extensions:
            return None
        after = offset + 1
        while True:
            start = after
            after = self.identifier_end(after)
            if after == start or text[start] in _DIGITS or text[start] == "'":
                return None
            if text[start] in _LOWER or text[start] > "\x7f" and _character_class(text[start]) == "lower":
                break
            if not text.startswith(".", after):
                return None
            after += 1
        if not text.startswith("|", after):
            return None
        finish = text.find("|]", after + 1)
        if finish < 0:
            raise self.error(offset, "unterminated quasi-quotation")
        self.emit("quasi", text[offset + 1:after], offset, text[after + 1:finish])
        return finish + 2

    def pragma(self, offset):
        word, after = self.pragma_word(offset + 3)
        if word in ("INLINE", "NOINLINE", "SPECIALIZE"):
            second, later = self.pragma_word(after)
            if f"{word} {second}" in _TWO_WORD_PRAGMAS:
                word, after = f"{word} {second}", later
        if word == "COLUMN":
            raise self.error(offset, "the COLUMN pragma is not supported", "haskell.unsupported.column-pragma")
        if word not in _PRAGMAS and word not in _TWO_WORD_PRAGMAS:
            return self.ignored_pragma(offset)
        self.emit("pragma", word, offset)
        return after

    # Operators.

    def opening_after(self, offset):
        """Whether the text at `offset` starts an operand, as seen by an operator just before it."""
        char = self.text[offset:offset + 1]
        if char == "{":
            return self.text[offset + 1:offset + 2] != "-"
        return char != "" and (char in "([\"'_\u27e6\u2987" or char.isalnum())

    def closing_before(self, offset):
        char = self.text[offset - 1:offset] if offset else ""
        if char == "}":
            return self.text[offset - 2:offset - 1] != "-"
        return char != "" and (char in ")]\"'_\u27e7\u2988" or char.isalnum())

    def symbols(self, offset):
        text, end, char = self.text, self.end, self.text[offset]
        if char == "#":
            if self.unboxed and text.startswith("#)", offset):
                self.emit("reserved", "#)", offset)
                return offset + 2
            if text.startswith("#-}", offset):
                self.emit("pragma-end", "#-}", offset)
                return offset + 3
            if "OverloadedLabels" in self.extensions:
                after = self.identifier_end(offset + 1)
                if after > offset + 1:
                    self.emit("label", text[offset:after], offset, text[offset + 1:after])
                    return after
                if text.startswith('"', offset + 1):
                    value, after = self.string_body(offset + 1)
                    self.emit("label", text[offset:after], offset, value)
                    return after
        elif char == "|":
            closing = "||]" if text.startswith("||]", offset) else "|]" if text.startswith("|]", offset) else None
            if self.arrows and text.startswith("|)", offset):
                closing = "|)"
            if closing is not None:
                self.emit("reserved", closing, offset)
                return offset + len(closing)
        elif char == "-" and text[offset + 1:offset + 2] in _DIGITS and text[offset + 1:offset + 2] \
                and not self.closing_before(offset):
            after = self.number(offset + 1, offset)
            if after:
                return after
        elif char == "?" and "ImplicitParams" in self.extensions:
            following = text[offset + 1:offset + 2]
            if following and (following in _LOWER or following > "\x7f" and _character_class(following) == "lower"):
                after = self.identifier_end(offset + 1)
                self.emit("ipvar", text[offset:after], offset, text[offset + 1:after])
                return after
        after = offset + 1
        while after < end and self.is_symbol(text[after]):
            after += 1
        word = text[offset:after]
        if word in self.operators:
            self.emit("reserved", word, offset)
        elif self.unicode_syntax and word in _UNICODE_OPERATORS and self.unicode_operator(word):
            self.emit("reserved", _UNICODE_OPERATORS[word], offset)
        elif char == ":":
            self.emit("consym", word, offset)
        else:
            self.emit(self.operator_kind(word, offset, after), word, offset)
        return after

    def unicode_operator(self, word):
        return _UNICODE_OPERATORS[word] not in _OPERATORS or _UNICODE_OPERATORS[word] in self.operators

    def operator_kind(self, word, start, after):
        """prefix or tight for an operator with a meaning of its own there, else varsym."""
        if word not in ("@", "!", "~", "-", ".", "%", "$", "$$"):
            return "varsym"
        closed, opened = self.closing_before(start), self.opening_after(after)
        if word == "@":
            if closed and not opened:
                raise self.error(start, "the @ of an as-pattern cannot be followed by a space")
            return "tight" if closed else "prefix" if opened else "varsym"
        if word == ".":
            if not opened or "OverloadedRecordDot" not in self.extensions:
                return "varsym"
            return "tight" if closed else "prefix"
        if closed or not opened:
            return "varsym"
        if word in ("!", "~") or word == "-" and self.lexical_negation or word in ("$", "$$") and self.quotes \
                or word == "%" and "LinearTypes" in self.extensions:
            return "prefix"
        return "varsym"

    # Numbers.

    def digits(self, offset, base):
        """The end of a digit sequence with inner underscores; `offset` when there is none."""
        text, allowed, finish = self.text, _BASE_DIGITS[base], offset
        while offset < self.end:
            if text[offset] in allowed:
                offset += 1
                finish = offset
            elif text[offset] == "_":
                offset += 1
            else:
                break
        return finish

    def exponent(self, offset, letters):
        """The end of an exponent at `offset`, or `offset` when there is none."""
        text, cursor = self.text, offset
        while text.startswith("_", cursor):
            cursor += 1
        if text[cursor:cursor + 1] not in letters or cursor >= self.end:
            return offset
        cursor += 1
        if text[cursor:cursor + 1] in ("+", "-"):
            cursor += 1
        if text[cursor:cursor + 1] not in _DIGITS or cursor >= self.end:
            return offset
        return self.digits(cursor, 10)

    def number(self, offset, start):
        """Scan a number whose digits begin at `offset`. With a minus at `start`, 0 when it is not one token."""
        text, base, begin = self.text, 10, offset
        prefix = text[offset:offset + 2].lower()
        if prefix == "0x" and self.digits(offset + 2, 16) > offset + 2:
            base, begin = 16, offset + 2
        elif prefix == "0o" and self.digits(offset + 2, 8) > offset + 2:
            base, begin = 8, offset + 2
        elif prefix == "0b" and self.digits(offset + 2, 2) > offset + 2 and "BinaryLiterals" in self.extensions:
            base, begin = 2, offset + 2
        whole = after = self.digits(begin, base)
        point = after
        if base == 10 or base == 16 and "HexFloatLiterals" in self.extensions:
            if text.startswith(".", after) and text[after + 1:after + 2] in _BASE_DIGITS[base] and after + 1 < self.end:
                point = self.digits(after + 1, base)
            after = self.exponent(point, ("e", "E") if base == 10 else ("p", "P"))
        fractional = after > whole
        literal_end, hashes = after, 0
        suffix = ""
        if self.magic_hash:
            while hashes < 2 and text.startswith("#", after + hashes):
                hashes += 1
        if text.startswith("#", after) and not fractional and "ExtendedLiterals" in self.extensions:
            suffix = text[after + 1:self.identifier_end(after + 1)]
            hashes = 1 if suffix else hashes
        negative = start < offset
        if negative and not hashes and not self.negative_literals:
            return 0
        if "_" in text[offset:literal_end] and "NumericUnderscores" not in self.extensions:
            raise self.error(offset, "underscores in a number need the NumericUnderscores extension")
        if fractional:
            value = self.fraction(begin, whole, point, after, base, negative)
        else:
            value = int(text[begin:whole].replace("_", ""), base)
            value = -value if negative else value
        after += hashes
        if suffix:
            if suffix not in _PRIMITIVE_TYPES:
                raise self.error(literal_end + 1, f"unknown literal suffix {suffix}")
            after += len(suffix)
            self.emit("primitive", text[start:after], start, (suffix + "#", value))
        elif hashes:
            kinds = ("Float#", "Double#") if fractional else ("Int#", "Word#")
            if kinds[hashes - 1] == "Word#" and negative:
                hashes, after = 1, after - 1
            self.emit("primitive", text[start:after], start, (kinds[hashes - 1], value))
        else:
            self.emit("fraction" if fractional else "integer", text[start:after], start, value)
        return after

    def fraction(self, begin, whole, point, after, base, negative):
        """(mantissa, exponent base, exponent) for the digits, the point and the exponent."""
        text = self.text
        places = text[whole + 1:point].replace("_", "") if point > whole else ""
        mantissa = int(text[begin:whole].replace("_", "") + places, base)
        written = text[point:after].replace("_", "")
        exponent = int(written[1:]) if written else 0
        exponent -= len(places) * (4 if base == 16 else 1)
        return (-mantissa if negative else mantissa, 2 if base == 16 else 10, exponent)

    # Characters and strings.

    def quote(self, offset):
        """A character literal, or the tick of a promoted or quoted name."""
        text = self.text
        following = text[offset + 1:offset + 2]
        if following == "\\":
            value, after = self.escape(offset + 1)
            if value is None or not text.startswith("'", after):
                raise self.error(offset, "malformed character literal")
        elif following not in ("", "'", "\n", "\t") and text.startswith("'", offset + 2):
            value, after = following, offset + 2
        elif following == "'":
            self.emit("reserved", "''", offset)
            return offset + 2
        elif following in ("", "\n"):
            raise self.error(offset, "malformed character literal")
        else:
            self.emit("reserved", "'", offset)
            return offset + 1
        after += 1
        if self.magic_hash and text.startswith("#", after):
            self.emit("primitive", text[offset:after + 1], offset, ("Char#", value))
            return after + 1
        self.emit("char", text[offset:after], offset, value)
        return after

    def string(self, offset):
        if "MultilineStrings" in self.extensions and self.text.startswith('"""', offset):
            value, after = self.multiline_string(offset)
        else:
            value, after = self.string_body(offset)
        if self.magic_hash and self.text.startswith("#", after):
            for char in value:
                if char > "\xff":
                    raise self.error(offset, "a primitive string holds only characters up to \\xFF")
            self.emit("primitive", self.text[offset:after + 1], offset, ("Addr#", value))
            return after + 1
        self.emit("string", self.text[offset:after], offset, value)
        return after

    def string_body(self, offset):
        """(value, end) of the string literal at `offset`."""
        text, pieces, cursor = self.text, [], offset + 1
        while True:
            start = cursor
            while cursor < self.end and text[cursor] not in '"\\\n\t':
                cursor += 1
            pieces.append(text[start:cursor])
            char = text[cursor:cursor + 1]
            if char == '"':
                return "".join(pieces), cursor + 1
            if char != "\\":
                raise self.error(offset if char in ("", "\n") else cursor,
                                 "unterminated string literal" if char in ("", "\n") else "a tab in a string literal")
            value, cursor = self.escape(cursor)
            if value is not None:
                pieces.append(value)

    def gap(self, offset):
        """The end of the string gap at `offset`."""
        cursor = offset + 1
        while cursor < self.end and (self.text[cursor] in _SPACE or self.text[cursor] == "\n"):
            cursor += 1
        if not self.text.startswith("\\", cursor):
            raise self.error(offset, "malformed string gap")
        return cursor + 1

    def escape(self, offset):
        """(character, end) of the escape at `offset`; the character is None for \\& and for a gap."""
        text, char = self.text, self.text[offset + 1:offset + 2]
        if char in _ESCAPES:
            return _ESCAPES[char], offset + 2
        if char == "&":
            return None, offset + 2
        if char == "\n" or char in _SPACE:
            return None, self.gap(offset)
        if char == "^":
            control = text[offset + 2:offset + 3]
            if control and "@" <= control <= "_":
                return chr(ord(control) - 64), offset + 3
        base, start = (10, offset + 1) if char in _DIGITS else (8, offset + 2) if char == "o" else (16, offset + 2)
        if char and (char in _DIGITS or char in "ox"):
            after = self.digits(start, base)
            if after > start:
                value = int(text[start:after].replace("_", ""), base)
                if value > 0x10FFFF:
                    raise self.error(offset, "numeric escape sequence out of range")
                return chr(value), after
        for name, value in _ASCII_NAMES:
            if text.startswith(name, offset + 1):
                return chr(value), offset + 1 + len(name)
        raise self.error(offset, "unknown escape sequence")

    def multiline_string(self, offset):
        """(value, end) of a string between triple quotes: gaps, then indentation, then escapes."""
        text, cursor, pieces = self.text, offset + 3, []
        while not text.startswith('"""', cursor):
            char = text[cursor:cursor + 1]
            if not char:
                raise self.error(offset, "unterminated string literal")
            if char == "\\" and (text[cursor + 1:cursor + 2] in _SPACE or text.startswith("\n", cursor + 1)):
                cursor = self.gap(cursor)
            elif char == "\\":
                self.escape(cursor)
                pieces.append(text[cursor:cursor + 2])
                cursor += 2
            else:
                pieces.append(char)
                cursor += 1
        lines = []
        for line in "".join(pieces).replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").split("\n"):
            stripped = line.lstrip(" \t")
            lines.append(line[:len(line) - len(stripped)].expandtabs(8) + stripped)
        indents = [len(line) - len(line.lstrip()) for line in lines[1:] if line.strip()]
        common = min(indents) if indents else 0
        result = [lines[0]]
        for line in lines[1:]:
            result.append(line[common:] if line.strip() else "")
        value = "\n".join(result)
        value = value.removeprefix("\n").removesuffix("\n")
        return self.unescaped(value, offset), cursor + 3

    def unescaped(self, value, offset):
        """Decode the escapes that `multiline_string` already checked."""
        inner = Scanner(SourceText(value, self.source.filename), self.extensions) if "\\" in value else None
        if inner is None:
            return value
        pieces, cursor = [], 0
        while cursor < len(value):
            if value[cursor] != "\\":
                pieces.append(value[cursor])
                cursor += 1
                continue
            char, cursor = inner.escape(cursor)
            if char is not None:
                pieces.append(char)
        return "".join(pieces)
