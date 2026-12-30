"""The Python parser behind :func:`ast.parse` and :func:`compile`.

A recursive-descent parser over the tokens of :mod:`_tokenize`. It builds the
node classes of :mod:`ast` with the fields and positions that CPython's parser
gives them. It reads one token ahead and stops at the first one it cannot use;
:mod:`_ast_errors` then finds the message and place CPython reports.
"""
from __future__ import annotations

import _ast as ast
import sys
from _tokenize import EndOfSource, SourceTokens, invalid_escape
from token import (
    DEDENT, ENDMARKER, FSTRING_END, FSTRING_MIDDLE, FSTRING_START, INDENT,
    NAME, NEWLINE, NUMBER, OP, STRING, TSTRING_END, TSTRING_MIDDLE,
    TSTRING_START, TYPE_COMMENT,
)

# The functions that count toward the recursion limit: one in every cycle of calls.
__pcc_recursion_counts__ = (
    "primary", "statement", "parameters", "closed_pattern", "field", "store", "delete",
)

_KEYWORDS = frozenset((
    "False", "None", "True", "and", "as", "assert", "async", "await", "break",
    "class", "continue", "def", "del", "elif", "else", "except", "finally",
    "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal",
    "not", "or", "pass", "raise", "return", "try", "while", "with", "yield",
))

# Flags of compile() that change the reading of the source.
DONT_IMPLY_DEDENT = 0x200
TYPE_COMMENTS = 0x1000
ALLOW_INCOMPLETE_INPUT = 0x4000
BARRY_AS_BDFL = 0x400000
FUTURE_ANNOTATIONS = 0x1000000

_FUTURES = (
    "nested_scopes", "generators", "division", "absolute_import", "with_statement",
    "print_function", "unicode_literals", "generator_stop",
)

# One node of each kind serves all trees.
_LOAD, _STORE, _DEL = ast.Name("").ctx, ast.Store(), ast.Del()
_AND, _OR, _NOT = ast.And(), ast.Or(), ast.Not()
_POW, _NOT_EQUAL = ast.Pow(), ast.NotEq()
_IN, _NOT_IN, _IS, _IS_NOT = ast.In(), ast.NotIn(), ast.Is(), ast.IsNot()

_BINARY_LEVELS = {
    "|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4, "+": 5, "-": 5,
    "*": 6, "/": 6, "//": 6, "%": 6, "@": 6,
}
_BINARY_NODES = {
    "|": ast.BitOr(), "^": ast.BitXor(), "&": ast.BitAnd(), "<<": ast.LShift(),
    ">>": ast.RShift(), "+": ast.Add(), "-": ast.Sub(), "*": ast.Mult(),
    "/": ast.Div(), "//": ast.FloorDiv(), "%": ast.Mod(), "@": ast.MatMult(),
    "**": _POW,
}
_PREFIX_NODES = {"-": ast.USub(), "+": ast.UAdd(), "~": ast.Invert()}
_AUGMENTED_NODES = {text + "=": node for text, node in _BINARY_NODES.items()}
_COMPARE_NODES = {
    "==": ast.Eq(), "!=": _NOT_EQUAL, "<": ast.Lt(), "<=": ast.LtE(),
    ">": ast.Gt(), ">=": ast.GtE(), "<>": _NOT_EQUAL,
}

_SIMPLE_ESCAPES = {
    "\\": "\\", "'": "'", '"': '"', "a": "\x07", "b": "\x08",
    "f": "\x0c", "n": "\n", "r": "\r", "t": "\t", "v": "\x0b", "\n": "",
}


class _LineReader:
    """The source as a ``readline`` function; lines end at ``\\n`` only."""

    def __init__(self, lines):
        self.lines = lines
        self.next = 0

    def readline(self):
        if self.next >= len(self.lines):
            return ""
        line = self.lines[self.next]
        self.next += 1
        return line


def _split_lines(text):
    lines = [line + "\n" for line in text.split("\n")]
    last = lines.pop()
    if last != "\n":
        lines.append(last[:-1])
    return lines


def _declared_encoding(source):
    """The encoding named by a comment in the first two lines (PEP 263) and
    the number of the line, or UTF-8 and 0."""
    row = 0
    for line in source.split(b"\n", 2)[:2]:
        row += 1
        text = line.decode("latin-1").strip(" \t\f\r")
        if not text.startswith("#"):
            if text:
                break
            continue
        at = text.find("coding")
        while at >= 0:
            if text[at + 6:at + 7] in (":", "="):
                name = text[at + 7:].lstrip(" \t")
                end = 0
                while end < len(name) and (name[end].isascii() and name[end].isalnum() or name[end] in "-_."):
                    end += 1
                if end:
                    known = name[:end].lower().replace("_", "-")
                    if known == "utf-8" or known.startswith("utf-8-"):
                        return "utf-8", 0
                    for alias in ("latin-1", "iso-8859-1", "iso-latin-1"):
                        if known == alias or known.startswith(alias + "-"):
                            return "iso-8859-1", row
                    return name[:end], row
            at = text.find("coding", at + 6)
    return "utf-8", 0


def _decoded(source, filename):
    has_mark = source.startswith(b"\xef\xbb\xbf")
    if has_mark:
        source = source[3:]
    encoding, row = _declared_encoding(source)
    if has_mark and row:
        line = source.split(b"\n", 2)[row - 1].decode("utf-8", "replace")
        raise _unread("encoding problem: " + encoding + " with BOM", filename, row, 0, line, len(line))
    try:
        return source.decode(encoding)
    except LookupError as error:
        message = str(error)
        if message.startswith("unknown encoding"):
            message = "unknown encoding: " + encoding
        row = 1
    except UnicodeDecodeError as error:
        message = str(error)
        at = error.start
    if row:
        raise SyntaxError(message, (filename, 0, -1, None))
    row = source.count(b"\n", 0, at) + 1
    first = source.rfind(b"\n", 0, at) + 1
    last = source.find(b"\n", at)
    line = source[first:last if last >= 0 else len(source)].decode("utf-8", "replace")
    column = len(source[first:at].decode("utf-8")) + 1
    raise _unread(
        "Non-UTF-8 code starting with '\\x" + format(source[at], "02x") + "' on line " + str(row)
        + ", but no encoding declared; see https://peps.python.org/pep-0263/ for details",
        filename, row, column, line, column)


def _unread(message, filename, row, column, line, end):
    """An error of the tokenizer's reader, which gets the file's name later."""
    error = SyntaxError(message, (None, row, column, line, row, end))
    error.filename = filename
    return error


def source_text(source, filename="<string>"):
    """The text of a source with plain line ends."""
    if not isinstance(source, str):
        source = _decoded(bytes(source), filename)
    elif not source.isascii():
        source.encode("utf-8")          # fails for a lone surrogate
    if "\0" in source:
        raise SyntaxError("source code string cannot contain null bytes")
    if "\r" in source:
        source = source.replace("\r\n", "\n").replace("\r", "\n")
    return source


def give_warning(message, filename, line, module=None):
    """Issue a SyntaxWarning and tell whether the filters make it an error."""
    warnings = sys.modules.get("warnings")
    if warnings is not None:
        try:
            if module is None:
                # An explicit None would suppress the warning.
                warnings.warn_explicit(message, SyntaxWarning, filename, line)
            else:
                warnings.warn_explicit(message, SyntaxWarning, filename, line, module)
        except SyntaxWarning:
            return True
    elif (message, filename, line) not in _given and sys.stderr is not None:
        # A program without the module has no filters.
        _given.append((message, filename, line))
        sys.stderr.write(filename + ":" + str(line) + ": SyntaxWarning: " + message + "\n")
    return False


_given = []


class _Warnings:
    """The SyntaxWarnings of one source."""

    def __init__(self, filename, module):
        self.filename = filename
        self.module = module

    def give(self, message, line):
        return give_warning(message, self.filename, line, self.module)


class _Rejected(Exception):
    """The next token does not fit; ``_ast_errors`` finds out what is wrong."""


class Parser:
    keywords = _KEYWORDS

    def __init__(self, source, filename, mode, flags=0, module=None, version=15):
        self.filename = filename
        self.single = mode == "single"
        self.start_rule = {
            "exec": "file", "eval": "eval", "single": "interactive", "func_type": "func_type",
        }[mode]
        # The minor version of the Python whose grammar the source must keep.
        self.version = version
        self.allows_incomplete = bool(flags & ALLOW_INCOMPLETE_INPUT)
        self.implies_dedent = not flags & DONT_IMPLY_DEDENT
        self.lines = _split_lines(source)
        if mode == "exec" and self.lines and self.lines[-1][-1:] != "\n":
            self.lines[-1] += "\n"
        self.warnings = _Warnings(filename, module)
        self.tokens = SourceTokens(_LineReader(self.lines).readline, filename, mode != "exec",
                                   self.warnings.give)
        self.flufl = bool(flags & BARRY_AS_BDFL)
        self.tokens.flufl = self.flufl
        self.tokens.type_comments = bool(flags & TYPE_COMMENTS)
        # The tokens read so far; ``index`` is the next one to use.
        self.kinds = []
        self.texts = []
        self.starts = []
        self.ends = []
        self.index = 0
        self.started = False
        # The tokenizer's error, after which there are no more tokens.
        self.failure = None
        self.failure_is_layout = False
        # For the messages: the start of the present statement outside blocks,
        # of the one before, and of the first one that has a "match (a)" which
        # is an expression.
        self.top_statement = 0
        self.reading_from = 0
        self.matching_from = -1
        self.depth = 0                  # of blocks
        # The end of the last consumed token that is not layout.
        self.last_end = (1, 0)
        # The last token with a warning about an escape, and the error if the
        # warning is one.
        self.warned = -1
        self.refusal = None

    # -- tokens ------------------------------------------------------------------

    def fetch(self):
        """Read the next token."""
        if self.failure is not None:
            raise self.failure
        tokens = self.tokens
        try:
            kind, text, start, end = tokens.read()
        except EndOfSource:
            tokens.ended = True
            self.failure_is_layout = True
            self.failure = self.unclosed_error()
            raise self.failure
        except SyntaxError as error:
            self.failure_is_layout = tokens.layout_failed
            self.failure = error
            raise
        if kind == ENDMARKER and self.single and self.started:
            # The end of the source ends a statement, and then its blocks.
            kind = NEWLINE
            self.started = False
            if self.implies_dedent:
                tokens.drop_indentation()
        else:
            self.started = True
        self.kinds.append(kind)
        self.texts.append(text)
        self.starts.append(start)
        self.ends.append(end)

    def unclosed_error(self):
        """The error for a source that ends too early."""
        unclosed = self.tokens.unclosed()
        row, column = self.tokens.place()
        if unclosed is None:
            return SyntaxError("unexpected EOF while parsing",
                               (self.filename, row, column, self.shown_line(row, 0), row, -1))
        opening, first_row, first_column = unclosed
        return SyntaxError("'" + opening + "' was never closed", (
            self.filename, first_row, first_column + 1, self.shown_line(first_row, 0), first_row, 0))

    def shown_line(self, row, current):
        """The text of an error in ``row``. The parser's last token ends in the
        row ``current``, or the tokenizer is there if this is 0."""
        if self.start_rule == "file" and self.filename[:1] != "<":
            line = file_line(self.filename, row)
            if line is not None:
                return line
        if not current and self.tokens.place()[0] <= row:
            return self.tokens.shown_text()
        if not 0 < row <= len(self.lines):
            return ""
        line = self.lines[row - 1]
        return line if row == current or line[-1] != "\n" else line[:-1]

    def fail(self):
        raise _Rejected()

    def needs(self, version, what, complete=False):
        """Refuse ``what`` in the source of an older Python. It is ``complete``
        if CPython's parser sees no token after it."""
        if self.version < version:
            self.refuse(what + " only supported in Python 3." + str(version) + " and greater",
                        self.index if complete else self.index + 1)

    def refuse(self, message, count):
        """A mistake that stops CPython's parser at once, after ``count`` tokens."""
        from _ast_errors import refusal

        self.refusal = refusal(self, message, count)
        raise self.refusal

    def advance(self):
        index = self.index
        kind = self.kinds[index]
        if kind != NEWLINE and kind != INDENT and kind != DEDENT:
            self.last_end = self.ends[index]
        index += 1
        self.index = index
        if index == len(self.kinds) and kind != ENDMARKER:
            self.fetch()
        return self.texts[index - 1]

    def end_statement(self):
        """Step over the newline of a statement. A single one is not followed
        by another token: the parser must not see what comes after it."""
        if self.kinds[self.index] != NEWLINE:
            self.fail()
        if self.single and self.depth == 0:
            self.index += 1
        else:
            self.advance()

    def reset(self, state):
        self.index, self.last_end = state

    def at_op(self, text):
        return self.kinds[self.index] == OP and self.texts[self.index] == text

    def at_word(self, word):
        return self.kinds[self.index] == NAME and self.texts[self.index] == word

    def at_name(self):
        return self.kinds[self.index] == NAME and self.texts[self.index] not in _KEYWORDS

    def next_is(self, kind, text):
        index = self.index + 1
        if index == len(self.kinds):
            self.fetch()
        return self.kinds[index] == kind and self.texts[index] == text

    def next_is_name(self):
        index = self.index + 1
        if index == len(self.kinds):
            self.fetch()
        return self.kinds[index] == NAME and self.texts[index] not in _KEYWORDS

    def take_op(self, text):
        if self.at_op(text):
            self.advance()
            return True
        return False

    def take_word(self, word):
        if self.at_word(word):
            self.advance()
            return True
        return False

    def expect_op(self, text):
        if not self.take_op(text):
            self.fail()

    def expect_word(self, word):
        if not self.take_word(word):
            self.fail()

    def type_comment(self):
        """The type comment that may stand here, or None."""
        return self.advance() if self.kinds[self.index] == TYPE_COMMENT else None

    def function_comment(self):
        """The one of a function: at the end of the line, or alone in the next."""
        if self.kinds[self.index] == NEWLINE and self.tokens.type_comments:
            index = self.index
            while len(self.kinds) <= index + 3 and self.kinds[-1] != ENDMARKER:
                self.fetch()
            if self.kinds[index + 1:index + 4] == [TYPE_COMMENT, NEWLINE, INDENT]:
                self.advance()
        return self.type_comment()

    def expect_kind(self, kind):
        if self.kinds[self.index] != kind:
            self.fail()
        return self.advance()

    def identifier(self):
        if not self.at_name():
            self.fail()
        return self.normal_name(self.advance())

    def normal_name(self, name):
        if name.isascii():
            return name
        import unicodedata

        name = unicodedata.normalize("NFKC", name)
        if name in ("None", "True", "False"):
            raise ValueError("identifier field can't represent '" + name + "' constant")
        return name

    def column(self, position):
        """A token's column counted in UTF-8 bytes."""
        row, column = position
        if row > len(self.lines):
            return column
        line = self.lines[row - 1]
        return column if line.isascii() else len(line[:column].encode("utf-8"))

    def place(self, node, start, end=None):
        """Give ``node`` the span from ``start`` to the last consumed token."""
        if end is None:
            end = self.last_end
        node.lineno = start[0]
        node.col_offset = self.column(start)
        node.end_lineno = end[0]
        node.end_col_offset = self.column(end)
        return node

    def field_text(self, start, end):
        """The source between two positions without its comments."""
        parts = []
        for comment_start, comment_end in self.tokens.comments:
            if start <= comment_start and comment_end <= end:
                parts.append(self.text_between(start, comment_start))
                start = comment_end
        parts.append(self.text_between(start, end))
        return "".join(parts)

    def text_between(self, start, end):
        if start[0] == end[0]:
            return self.lines[start[0] - 1][start[1]:end[1]]
        parts = [self.lines[start[0] - 1][start[1]:]]
        parts.extend(self.lines[start[0]:end[0] - 1])
        parts.append(self.lines[end[0] - 1][:end[1]])
        return "".join(parts)

    # -- modules and blocks ------------------------------------------------------

    def tree(self):
        self.fetch()
        if self.start_rule == "file":
            return self.module()
        if self.start_rule == "func_type":
            return self.function_type()
        return self.interactive() if self.single else self.expression_input()

    def module(self):
        body = []
        while self.kinds[self.index] != ENDMARKER:
            self.reading_from = self.top_statement
            self.top_statement = self.index
            self.statement(body)
        return ast.Module(body, [ast.TypeIgnore(row, tag) for row, tag in self.tokens.type_ignores])

    def function_type(self):
        """``(int, *str, **Any) -> bool``, what a type comment of a function says."""
        self.expect_op("(")
        kinds = []
        stars = 0
        while not self.at_op(")"):
            if kinds:
                self.expect_op(",")
            if self.at_op("*") or self.at_op("**"):
                count = len(self.advance())
                if count <= stars:
                    self.fail()
                stars = count
            elif stars:
                self.fail()
            kinds.append(self.expression())
        self.expect_op(")")
        self.expect_op("->")
        return ast.FunctionType(kinds, self.whole(self.expression()))

    def whole(self, value):
        """``value``, which only newlines follow."""
        while self.kinds[self.index] == NEWLINE:
            self.advance()
        if self.kinds[self.index] != ENDMARKER:
            self.fail()
        return value

    def interactive(self):
        body = []
        if self.kinds[self.index] == NEWLINE:
            start = self.starts[self.index]
            self.index += 1
            body.append(self.place(ast.Pass(), start, start))
        elif self.statement(body):
            self.end_statement()
        return ast.Interactive(body)

    def expression_input(self):
        start = self.starts[self.index]
        body = self.expression()
        if self.at_op(","):
            items = [body]
            while self.take_op(","):
                if self.at_expression_end():
                    break
                items.append(self.expression())
            body = self.place(ast.Tuple(items, _LOAD), start)
        return ast.Expression(self.whole(body))

    def block(self):
        self.expect_op(":")
        return self.suite()

    def suite(self):
        body = []
        self.depth += 1
        if self.kinds[self.index] != NEWLINE:
            self.simple_statements(body)
        else:
            self.advance()
            self.expect_kind(INDENT)
            while self.kinds[self.index] != DEDENT:
                self.statement(body)
            self.advance()
        self.depth -= 1
        return body

    def simple_statements(self, body):
        while True:
            body.append(self.simple_statement())
            if not self.take_op(";"):
                break
            if self.kinds[self.index] == NEWLINE:
                break
        self.end_statement()

    def statement(self, body):
        """Parse one line of simple statements, or one compound statement and
        return True."""
        index = self.index
        kind = self.kinds[index]
        compound = None
        if kind == NAME:
            compound = self.compound_statement(self.texts[index])
        elif kind == OP and self.texts[index] == "@":
            compound = self.decorated()
        if compound is None:
            self.simple_statements(body)
            return False
        body.append(compound)
        return True

    def compound_statement(self, word):
        start = self.starts[self.index]
        if word == "if":
            return self.if_statement()
        if word == "def":
            return self.function(start, [], False)
        if word == "for":
            return self.for_statement(start, False)
        if word == "with":
            return self.with_statement(start, False)
        if word == "class":
            return self.class_definition(start, [])
        if word == "while":
            self.advance()
            test = self.named_expression()
            body = self.block()
            return self.place(ast.While(test, body, self.else_block()), start)
        if word == "try":
            return self.try_statement(start)
        if word == "async":
            return self.async_statement(start, [])
        if word == "match":
            found = self.match_statement(start)
            if found is None and self.matching_from < 0:
                self.matching_from = self.top_statement
            return found
        return None

    def else_block(self):
        return self.block() if self.take_word("else") else []

    def if_statement(self):
        parts = []
        while not parts or self.at_word("elif"):
            start = self.starts[self.index]
            self.advance()
            test = self.named_expression()
            parts.append((start, test, self.block()))
        orelse = self.else_block()
        while parts:
            start, test, body = parts.pop()
            orelse = [self.place(ast.If(test, body, orelse), start)]
        return orelse[0]

    def async_statement(self, start, decorators):
        self.advance()
        if self.at_word("def"):
            return self.function(start, decorators, True)
        if decorators:
            self.fail()
        if self.at_word("for"):
            return self.for_statement(start, True)
        if self.at_word("with"):
            return self.with_statement(start, True)
        self.fail()

    def for_statement(self, start, is_async):
        self.advance()
        target = self.targets()
        self.expect_word("in")
        iterable = self.star_expressions()
        self.expect_op(":")
        comment = self.type_comment()
        body = self.suite()
        orelse = self.else_block()
        if is_async:
            self.needs(5, "Async for loops are", bool(orelse))
            node = ast.AsyncFor(target, iterable, body, orelse, comment)
        else:
            node = ast.For(target, iterable, body, orelse, comment)
        return self.place(node, start)

    def with_statement(self, start, is_async):
        self.advance()
        items = self.parenthesized_with_items() if self.at_op("(") else None
        plain = items is None
        if plain:
            items = [self.with_item()]
            while self.take_op(","):
                items.append(self.with_item())
        self.expect_op(":")
        # CPython forgets it after ``async with (a as b)``.
        comment = self.type_comment() if plain or not is_async else None
        body = self.suite()
        if is_async:
            self.needs(5, "Async with statements are", True)
            node = ast.AsyncWith(items, body, comment)
        else:
            node = ast.With(items, body, comment)
        return self.place(node, start)

    def parenthesized_with_items(self):
        """``(a as b, c)`` before the colon, or None if the parentheses belong
        to an expression."""
        state = (self.index, self.last_end)
        try:
            self.advance()
            items = [self.with_item()]
            while self.take_op(","):
                if self.at_op(")"):
                    break
                items.append(self.with_item())
            if self.take_op(")") and self.at_op(":"):
                return items
        except _Rejected:
            pass
        self.reset(state)
        return None

    def with_item(self):
        value = self.expression()
        target = None
        if self.take_word("as"):
            target = self.store(self.star_target())
        return ast.withitem(value, target)

    def try_statement(self, start):
        self.advance()
        body = self.block()
        handlers = []
        star = False
        while self.at_word("except"):
            at = self.starts[self.index]
            self.advance()
            if self.at_op("*"):
                if handlers and not star:
                    self.fail()
                self.advance()
                star = True
            elif star:
                self.fail()
            kind = None
            name = None
            bare = False                # several kinds without parentheses
            if not self.at_op(":"):
                first = self.starts[self.index]
                kind = self.expression()
                if self.at_op(","):
                    kinds = [kind]
                    while self.take_op(","):
                        if self.at_op(":"):
                            break
                        kinds.append(self.expression())
                    kind = self.place(ast.Tuple(kinds, _LOAD), first)
                    bare = True
                elif self.take_word("as"):
                    name = self.identifier()
            elif star:
                self.fail()
            handler = self.block()
            if bare:
                self.needs(14, "except expressions without parentheses are", True)
            handlers.append(self.place(ast.ExceptHandler(kind, name, handler), at))
        orelse = self.else_block() if handlers else []
        final = self.block() if self.take_word("finally") else []
        if not handlers and not final:
            self.fail()
        if star:
            self.needs(11, "Exception groups are", bool(final))
            node = ast.TryStar(body, handlers, orelse, final)
        else:
            node = ast.Try(body, handlers, orelse, final)
        return self.place(node, start)

    # -- definitions -------------------------------------------------------------

    def decorated(self):
        decorators = []
        while self.take_op("@"):
            decorators.append(self.named_expression())
            self.expect_kind(NEWLINE)
        start = self.starts[self.index]
        if self.at_word("def"):
            return self.function(start, decorators, False)
        if self.at_word("class"):
            return self.class_definition(start, decorators)
        if self.at_word("async"):
            return self.async_statement(start, decorators)
        self.fail()

    def function(self, start, decorators, is_async):
        self.advance()
        name = self.identifier()
        type_params = self.type_parameters()
        self.expect_op("(")
        arguments = self.parameters(")", True)
        self.expect_op(")")
        returns = self.expression() if self.take_op("->") else None
        self.expect_op(":")
        comment = self.function_comment()
        body = self.suite()
        if is_async:
            self.needs(5, "Async functions are", True)
            node = ast.AsyncFunctionDef(
                name, arguments, body, decorators, returns, comment, type_params
            )
        else:
            node = ast.FunctionDef(name, arguments, body, decorators, returns, comment, type_params)
        return self.place(node, start)

    def class_definition(self, start, decorators):
        self.advance()
        name = self.identifier()
        type_params = self.type_parameters()
        bases = []
        keywords = []
        if self.take_op("("):
            if self.arguments(bases, keywords):
                self.fail()
            self.expect_op(")")
        body = self.block()
        return self.place(
            ast.ClassDef(name, bases, keywords, body, decorators, type_params), start
        )

    def type_parameters(self):
        params = []
        if not self.take_op("["):
            return params
        while True:
            start = self.starts[self.index]
            if self.take_op("**"):
                name = self.identifier()
                default = self.type_default()
                node = ast.ParamSpec(name, default)
            elif self.take_op("*"):
                name = self.identifier()
                default = None
                if self.take_op("="):
                    default = self.star_expression()
                    self.needs(13, "Type parameter defaults are")
                node = ast.TypeVarTuple(name, default)
            else:
                name = self.identifier()
                bound = self.expression() if self.take_op(":") else None
                default = self.type_default()
                node = ast.TypeVar(name, bound, default)
            params.append(self.place(node, start))
            if not self.take_op(",") or self.at_op("]"):
                break
        self.expect_op("]")
        self.needs(12, "Type parameter lists are", True)
        return params

    def type_default(self):
        if not self.take_op("="):
            return None
        value = self.expression()
        self.needs(13, "Type parameter defaults are")
        return value

    def parameter(self, annotated, starred=False):
        start = self.starts[self.index]
        name = self.identifier()
        annotation = None
        if annotated and self.take_op(":"):
            if starred and self.at_op("*"):
                annotation = self.star_expression()
            else:
                annotation = self.expression()
        return self.place(ast.arg(name, annotation, None), start)

    def parameters(self, closing, annotated):
        positional_only = []
        plain = []
        vararg = None
        keyword_only = []
        keyword_defaults = []
        kwarg = None
        defaults = []
        after_star = False
        more = True
        while more and not self.at_op(closing):
            argument = None             # the one a type comment is about
            if self.take_op("**"):
                kwarg = argument = self.parameter(annotated)
                more = False
            elif self.at_op("/"):
                if after_star or positional_only or not plain:
                    self.fail()
                self.advance()
                positional_only = plain
                plain = []
            elif self.at_op("*"):
                if after_star:
                    self.fail()
                self.advance()
                after_star = True
                if self.at_op(","):
                    if self.next_is(OP, closing) or self.next_is(OP, "**"):
                        self.fail()
                else:
                    vararg = argument = self.parameter(annotated, True)
            else:
                argument = self.parameter(annotated)
                default = self.expression() if self.take_op("=") else None
                if after_star:
                    keyword_only.append(argument)
                    keyword_defaults.append(default)
                else:
                    plain.append(argument)
                    if default is not None:
                        defaults.append(default)
                    elif defaults:
                        self.fail()
            if not self.take_op(","):
                more = False
            if argument is not None and annotated:
                comment = self.type_comment()
                if comment is not None:
                    argument.type_comment = comment
        if not self.at_op(closing):
            self.fail()
        if after_star and vararg is None and not keyword_only:
            self.fail()
        if positional_only:
            self.needs(8, "Positional-only parameters are")
        return ast.arguments(
            positional_only, plain, vararg, keyword_only, keyword_defaults, kwarg, defaults
        )

    # -- simple statements -------------------------------------------------------

    def simple_statement(self):
        index = self.index
        start = self.starts[index]
        if self.kinds[index] == NAME:
            word = self.texts[index]
            if word in _KEYWORDS:
                node = self.keyword_statement(word)
                if node is not None:
                    return self.place(node, start)
            elif word == "type" and self.next_is_name():
                return self.type_alias(start)
            elif word == "lazy" and (self.next_is(NAME, "import") or self.next_is(NAME, "from")):
                self.advance()
                return self.place(self.import_statement(1), start)
        return self.expression_statement(start)

    def at_statement_end(self):
        return self.kinds[self.index] == NEWLINE or self.at_op(";")

    def keyword_statement(self, word):
        """The statement ``word`` begins, or None if it begins an expression."""
        if word == "return":
            self.advance()
            return ast.Return(None if self.at_statement_end() else self.star_expressions())
        if word == "pass":
            self.advance()
            return ast.Pass()
        if word == "raise":
            self.advance()
            if self.at_statement_end():
                return ast.Raise(None, None)
            value = self.expression()
            return ast.Raise(value, self.expression() if self.take_word("from") else None)
        if word == "import" or word == "from":
            return self.import_statement(0)
        if word == "assert":
            self.advance()
            test = self.expression()
            return ast.Assert(test, self.expression() if self.take_op(",") else None)
        if word == "break":
            self.advance()
            return ast.Break()
        if word == "continue":
            self.advance()
            return ast.Continue()
        if word == "del":
            self.advance()
            targets = [self.delete(self.binary(1))]
            while self.take_op(","):
                if self.at_statement_end():
                    break
                targets.append(self.delete(self.binary(1)))
            return ast.Delete(targets)
        if word == "global" or word == "nonlocal":
            self.advance()
            names = [self.identifier()]
            while self.take_op(","):
                names.append(self.identifier())
            return ast.Global(names) if word == "global" else ast.Nonlocal(names)
        return None

    def import_statement(self, is_lazy):
        if self.take_word("import"):
            names = [self.import_name(True)]
            while self.take_op(","):
                names.append(self.import_name(True))
            if is_lazy:
                self.needs(15, "Lazy imports are")
            return ast.Import(names, is_lazy)
        self.expect_word("from")
        level = 0
        while self.at_op(".") or self.at_op("..."):
            level += len(self.advance())
        module = None
        dots = self.last_end
        start = self.starts[self.index]
        if not self.at_word("import"):
            module = self.dotted_name()
        elif not level:
            self.fail()
        end = self.last_end
        self.expect_word("import")
        if self.at_op("*"):
            star = self.starts[self.index]
            self.advance()
            names = [self.place(ast.alias("*", None), star)]
        else:
            parenthesized = self.take_op("(")
            names = [self.import_name(False)]
            while self.take_op(","):
                if parenthesized and self.at_op(")"):
                    break
                names.append(self.import_name(False))
            if parenthesized:
                self.expect_op(")")
        if is_lazy:
            self.needs(15, "Lazy imports are")
        if module == "__future__" and not level:
            if is_lazy:
                self.fail()
            for item in names:
                if item.name == "barry_as_FLUFL":
                    self.flufl = True
                    self.tokens.flufl = True
        elif module == "lazy" and level and not is_lazy and start != dots:
            shown = "." * level
            self.warn_node("'from " + shown + " lazy import' is the same as 'from " + shown
                           + "lazy import'; did you mean 'lazy from " + shown + " import'?",
                           self.place(ast.Name(module, _LOAD), start, end))
        return ast.ImportFrom(module, names, level, is_lazy)

    def dotted_name(self):
        name = self.identifier()
        while self.take_op("."):
            name += "." + self.identifier()
        return name

    def import_name(self, dotted):
        start = self.starts[self.index]
        name = self.dotted_name() if dotted else self.identifier()
        asname = self.identifier() if self.take_word("as") else None
        return self.place(ast.alias(name, asname), start)

    def type_alias(self, start):
        self.advance()
        at = self.starts[self.index]
        name = self.place(ast.Name(self.identifier(), _STORE), at)
        type_params = self.type_parameters()
        self.expect_op("=")
        value = self.expression()
        self.needs(12, "Type statement is")
        return self.place(ast.TypeAlias(name, type_params, value), start)

    def right_side(self):
        return self.yield_expression() if self.at_word("yield") else self.star_expressions()

    def expression_statement(self, start):
        parenthesized = self.at_op("(")
        value = self.right_side()
        if self.at_op("="):
            targets = []
            while self.at_op("="):
                targets.append(self.store(value))
                self.advance()
                value = self.right_side()
            return self.place(ast.Assign(targets, value, self.type_comment()), start)
        if self.at_op(":"):
            if not isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)):
                self.fail()
            simple = 1 if isinstance(value, ast.Name) and not parenthesized else 0
            self.advance()
            target = self.store(value)
            annotation = self.expression()
            assigned = self.right_side() if self.take_op("=") else None
            self.needs(6, "Variable annotation syntax is" if simple else "Variable annotations syntax is")
            return self.place(ast.AnnAssign(target, annotation, assigned, simple), start)
        if self.kinds[self.index] == OP:
            operator = _AUGMENTED_NODES.get(self.texts[self.index])
            if operator is not None:
                if not isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)):
                    self.fail()
                self.advance()
                if self.texts[self.index - 1] == "@=":
                    self.needs(5, "The '@' operator is", True)
                target = self.store(value)
                return self.place(ast.AugAssign(target, operator, self.right_side()), start)
        return self.place(ast.Expr(value), start)

    # -- targets -----------------------------------------------------------------

    def store(self, node):
        """``node`` as an assignment target."""
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
            pass
        elif isinstance(node, ast.Starred):
            self.store(node.value)
        elif isinstance(node, (ast.Tuple, ast.List)):
            for item in node.elts:
                self.store(item)
        else:
            self.fail()
        node.ctx = _STORE
        return node

    def delete(self, node):
        if isinstance(node, (ast.Tuple, ast.List)):
            for item in node.elts:
                self.delete(item)
        elif not isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
            self.fail()
        node.ctx = _DEL
        return node

    def star_target(self):
        if self.at_op("*"):
            start = self.starts[self.index]
            self.advance()
            return self.place(ast.Starred(self.binary(1), _LOAD), start)
        return self.binary(1)

    def targets(self):
        """The targets between ``for`` and ``in``."""
        start = self.starts[self.index]
        first = self.star_target()
        if not self.at_op(","):
            return self.store(first)
        items = [first]
        while self.take_op(","):
            if self.at_word("in"):
                break
            items.append(self.star_target())
        return self.store(self.place(ast.Tuple(items, _LOAD), start))

    # -- expressions -------------------------------------------------------------

    def at_expression_end(self):
        """Whether a comma just taken was a trailing one."""
        kind = self.kinds[self.index]
        if kind == NEWLINE or kind == ENDMARKER:
            return True
        if kind == OP:
            text = self.texts[self.index]
            return (text in (")", "]", "}", ":", "=", ";", "!")
                    or text in _AUGMENTED_NODES)
        return kind == NAME and self.texts[self.index] == "in"

    def star_expression(self):
        if self.at_op("*"):
            start = self.starts[self.index]
            self.advance()
            return self.place(ast.Starred(self.binary(1), _LOAD), start)
        return self.expression()

    def star_expressions(self):
        start = self.starts[self.index]
        first = self.star_expression()
        if not self.at_op(","):
            return first
        items = [first]
        while self.take_op(","):
            if self.at_expression_end():
                break
            items.append(self.star_expression())
        return self.place(ast.Tuple(items, _LOAD), start)

    def star_named_expression(self):
        return self.star_expression() if self.at_op("*") else self.named_expression()

    def named_expression(self):
        if self.at_name() and self.next_is(OP, ":="):
            start = self.starts[self.index]
            target = self.place(ast.Name(self.identifier(), _STORE), start)
            self.advance()
            value = self.expression()
            self.needs(8, "Assignment expressions are")
            return self.place(ast.NamedExpr(target, value), start)
        return self.expression()

    def yield_expression(self):
        start = self.starts[self.index]
        self.advance()
        if self.take_word("from"):
            return self.place(ast.YieldFrom(self.expression()), start)
        value = None if self.at_expression_end() else self.star_expressions()
        return self.place(ast.Yield(value), start)

    def expression(self):
        start = self.starts[self.index]
        if self.at_word("lambda"):
            return self.chained_expression(start, None)
        value = self.disjunction()
        if self.at_word("if"):
            return self.chained_expression(start, value)
        return value

    def chained_expression(self, start, value):
        """Lambdas and conditional expressions, which end with an expression.
        ``value`` is what stands before the first ``if``, or None."""
        pending = []
        while True:
            if value is None and self.take_word("lambda"):
                pending.append((start, self.parameters(":", False), None))
                self.expect_op(":")
            else:
                if value is None:
                    value = self.disjunction()
                if not self.take_word("if"):
                    break
                pending.append((start, self.disjunction(), value))
                self.expect_word("else")
                value = None
            start = self.starts[self.index]
        while pending:
            start, first, body = pending.pop()
            value = self.place(ast.Lambda(first, value) if body is None else ast.IfExp(first, body, value), start)
        return value

    def disjunction(self):
        start = self.starts[self.index]
        value = self.conjunction()
        if not self.at_word("or"):
            return value
        values = [value]
        while self.take_word("or"):
            values.append(self.conjunction())
        return self.place(ast.BoolOp(_OR, values), start)

    def conjunction(self):
        start = self.starts[self.index]
        value = self.inversion()
        if not self.at_word("and"):
            return value
        values = [value]
        while self.take_word("and"):
            values.append(self.inversion())
        return self.place(ast.BoolOp(_AND, values), start)

    def inversion(self):
        if not self.at_word("not"):
            return self.comparison()
        starts = []
        while self.at_word("not"):
            starts.append(self.starts[self.index])
            self.advance()
        value = self.comparison()
        while starts:
            value = self.place(ast.UnaryOp(_NOT, value), starts.pop())
        return value

    def comparison_operator(self):
        kind = self.kinds[self.index]
        text = self.texts[self.index]
        if kind == OP:
            node = _COMPARE_NODES.get(text)
            if node is None:
                return None
            if text == "!=" and self.flufl:
                self.fail()
            self.advance()
            return node
        if kind != NAME:
            return None
        if text == "in":
            self.advance()
            return _IN
        if text == "is":
            self.advance()
            return _IS_NOT if self.take_word("not") else _IS
        if text == "not" and self.next_is(NAME, "in"):
            self.advance()
            self.advance()
            return _NOT_IN
        return None

    def comparison(self):
        start = self.starts[self.index]
        left = self.binary(1)
        operator = self.comparison_operator()
        if operator is None:
            return left
        operators = []
        others = []
        while operator is not None:
            operators.append(operator)
            others.append(self.binary(1))
            operator = self.comparison_operator()
        return self.place(ast.Compare(left, operators, others), start)

    def binary(self, minimum):
        """An expression of binary operators that bind at least so tightly."""
        start = self.starts[self.index]
        left = self.factor()
        while self.kinds[self.index] == OP:
            text = self.texts[self.index]
            level = _BINARY_LEVELS.get(text, 0)
            if level < minimum:
                break
            self.advance()
            right = self.binary(level + 1)
            if text == "@":
                self.needs(5, "The '@' operator is")
            left = self.place(ast.BinOp(left, _BINARY_NODES[text], right), start)
        return left

    def factor(self):
        start = self.starts[self.index]
        if self.kinds[self.index] == OP and self.texts[self.index] in _PREFIX_NODES:
            return self.chained_factor(start, None)
        value = self.awaited()
        if self.at_op("**"):
            return self.chained_factor(start, value)
        return value

    def chained_factor(self, start, value):
        """Signs and powers, which end with another factor. ``value`` is what
        stands before the first ``**``, or None."""
        pending = []
        while True:
            operator = None
            if value is None and self.kinds[self.index] == OP:
                operator = _PREFIX_NODES.get(self.texts[self.index])
            if operator is not None:
                self.advance()
                pending.append((start, operator, None))
            else:
                if value is None:
                    value = self.awaited()
                if not self.take_op("**"):
                    break
                pending.append((start, None, value))
                value = None
            start = self.starts[self.index]
        while pending:
            start, operator, left = pending.pop()
            value = self.place(ast.BinOp(left, _POW, value) if operator is None
                               else ast.UnaryOp(operator, value), start)
        return value

    def awaited(self):
        if self.at_word("await"):
            start = self.starts[self.index]
            self.advance()
            value = self.primary()
            self.needs(5, "Await expressions are")
            return self.place(ast.Await(value), start)
        return self.primary()

    def primary(self):
        start = self.starts[self.index]
        value = self.atom()
        while self.kinds[self.index] == OP:
            text = self.texts[self.index]
            if text == ".":
                self.advance()
                value = self.place(ast.Attribute(value, self.identifier(), _LOAD), start)
            elif text == "(":
                opening = self.starts[self.index]
                self.advance()
                arguments = []
                keywords = []
                alone = self.arguments(arguments, keywords)
                self.expect_op(")")
                if alone:
                    # A lone generator expression borrows the call's parentheses.
                    self.place(arguments[0], opening)
                value = self.place(ast.Call(value, arguments, keywords), start)
            elif text == "[":
                self.advance()
                index = self.subscript()
                self.expect_op("]")
                value = self.place(ast.Subscript(value, index, _LOAD), start)
            else:
                break
        return value

    def arguments(self, arguments, keywords):
        """Fill the lists up to the closing parenthesis; True for ``f(x for ...)``."""
        unpacked = False
        while not self.at_op(")"):
            start = self.starts[self.index]
            if self.take_op("**"):
                keywords.append(self.place(ast.keyword(None, self.expression()), start))
                unpacked = True
            elif self.at_name() and self.next_is(OP, "="):
                name = self.identifier()
                self.advance()
                keywords.append(self.place(ast.keyword(name, self.expression()), start))
            else:
                starred = self.at_op("*")
                if starred:
                    self.advance()
                    value = self.place(ast.Starred(self.expression(), _LOAD), start)
                else:
                    value = self.named_expression()
                if self.at_comprehension():
                    value = self.place(ast.GeneratorExp(value, self.comprehensions()), start)
                    if arguments or keywords or not self.at_op(")"):
                        self.fail()
                    arguments.append(value)
                    return True
                if unpacked or (keywords and not starred):
                    self.fail()
                arguments.append(value)
            if not self.take_op(","):
                break
        return False

    def subscript(self):
        start = self.starts[self.index]
        first = self.slice()
        if not self.at_op(","):
            if isinstance(first, ast.Starred):
                return self.place(ast.Tuple([first], _LOAD), start)
            return first
        items = [first]
        while self.take_op(","):
            if self.at_op("]"):
                break
            items.append(self.slice())
        return self.place(ast.Tuple(items, _LOAD), start)

    def slice(self):
        start = self.starts[self.index]
        if self.take_op("*"):
            return self.place(ast.Starred(self.expression(), _LOAD), start)
        lower = None
        if not self.at_op(":"):
            opening = self.texts[self.index]
            lower = self.named_expression()
            if not self.at_op(":") or (isinstance(lower, ast.NamedExpr) and opening != "("):
                return lower
        self.expect_op(":")
        upper = None
        step = None
        if not (self.at_op(":") or self.at_op(",") or self.at_op("]")):
            upper = self.expression()
        if self.take_op(":") and not (self.at_op(",") or self.at_op("]")):
            step = self.expression()
        return self.place(ast.Slice(lower, upper, step), start)

    # -- atoms -------------------------------------------------------------------

    def atom(self):
        index = self.index
        kind = self.kinds[index]
        text = self.texts[index]
        start = self.starts[index]
        if kind == NAME:
            if text not in _KEYWORDS:
                return self.place(ast.Name(self.identifier(), _LOAD), start)
            if text == "None":
                value = None
            elif text == "True":
                value = True
            elif text == "False":
                value = False
            else:
                self.fail()
            self.advance()
            return self.place(ast.Constant(value, None), start)
        if kind == NUMBER:
            if self.version < 6 and "_" in text:
                self.refuse("Underscores in numeric literals are only supported in Python 3.6 and greater",
                            index + 1)
            try:
                value = self.number(text)
            except ValueError:
                self.fail()             # a limit on the digits
            self.advance()
            return self.place(ast.Constant(value, None), start)
        if kind == STRING or kind == FSTRING_START or kind == TSTRING_START:
            return self.strings()
        if kind == OP:
            if text == "(":
                return self.parenthesized(start)
            if text == "[":
                return self.list_display(start)
            if text == "{":
                return self.brace_display(start)
            if text == "...":
                self.advance()
                return self.place(ast.Constant(..., None), start)
        self.fail()

    def number(self, text):
        text = text.replace("_", "")
        radix = text[1:2]
        if text[0] == "0" and radix and radix in "xXoObB":
            return int(text, 0)
        if text[-1] in "jJ":
            return complex(0.0, float(text[:-1]))
        if "." in text or "e" in text or "E" in text:
            return float(text)
        return int(text)

    def at_comprehension(self):
        return self.at_word("for") or (self.at_word("async") and self.next_is(NAME, "for"))

    def comprehensions(self):
        generators = []
        while self.at_comprehension():
            is_async = 1 if self.take_word("async") else 0
            self.advance()
            target = self.targets()
            self.expect_word("in")
            iterable = self.disjunction()
            conditions = []
            while self.take_word("if"):
                conditions.append(self.disjunction())
            if is_async:
                self.needs(6, "Async comprehensions are")
            generators.append(ast.comprehension(target, iterable, conditions, is_async))
        return generators

    def display_items(self, first, closing):
        items = [first]
        while self.take_op(","):
            if self.at_op(closing):
                break
            items.append(self.star_named_expression())
        return items

    def parenthesized(self, start):
        self.advance()
        if self.take_op(")"):
            return self.place(ast.Tuple([], _LOAD), start)
        if self.at_word("yield"):
            value = self.yield_expression()
            self.expect_op(")")
            return value
        if self.at_op("*"):
            at = self.starts[self.index]
            self.advance()
            first = self.place(ast.Starred(self.spread_operand(")"), _LOAD), at)
        else:
            first = self.named_expression()
        if self.at_comprehension():
            generators = self.comprehensions()
            self.expect_op(")")
            return self.place(ast.GeneratorExp(first, generators), start)
        if self.at_op(","):
            items = self.display_items(first, ")")
            self.expect_op(")")
            return self.place(ast.Tuple(items, _LOAD), start)
        if isinstance(first, ast.Starred):
            self.fail()
        self.expect_op(")")
        return first

    def spread_operand(self, closing):
        """What follows a star at the start of a display. Before a
        comprehension it may be any expression."""
        state = (self.index, self.last_end)
        if not (self.at_word("not") or self.at_word("lambda")):
            value = self.binary(1)
            if self.at_op(",") or self.at_op(closing) or self.at_comprehension():
                return value
            self.reset(state)
        value = self.expression()
        if not self.at_comprehension():
            self.fail()
        return value

    def list_display(self, start):
        self.advance()
        if self.take_op("]"):
            return self.place(ast.List([], _LOAD), start)
        first = self.star_named_expression()
        if self.at_comprehension():
            generators = self.comprehensions()
            self.expect_op("]")
            return self.place(ast.ListComp(first, generators), start)
        items = self.display_items(first, "]")
        self.expect_op("]")
        return self.place(ast.List(items, _LOAD), start)

    def brace_display(self, start):
        self.advance()
        if self.take_op("}"):
            return self.place(ast.Dict([], []), start)
        keys = []
        values = []
        if self.take_op("**"):
            keys.append(None)
            values.append(self.spread_operand("}"))
            if self.at_comprehension():
                generators = self.comprehensions()
                self.expect_op("}")
                return self.place(ast.DictComp(values[0], None, generators), start)
        else:
            opening = self.texts[self.index]
            first = self.star_named_expression()
            if not self.at_op(":") or isinstance(first, ast.Starred) or (
                    isinstance(first, ast.NamedExpr) and opening != "("):
                if self.at_comprehension():
                    generators = self.comprehensions()
                    self.expect_op("}")
                    return self.place(ast.SetComp(first, generators), start)
                items = self.display_items(first, "}")
                self.expect_op("}")
                return self.place(ast.Set(items), start)
            self.advance()
            keys.append(first)
            values.append(self.expression())
            if self.at_comprehension():
                generators = self.comprehensions()
                self.expect_op("}")
                return self.place(ast.DictComp(first, values[0], generators), start)
        while self.take_op(","):
            if self.at_op("}"):
                break
            if self.take_op("**"):
                keys.append(None)
                values.append(self.binary(1))
            else:
                keys.append(self.expression())
                self.expect_op(":")
                values.append(self.expression())
        self.expect_op("}")
        return self.place(ast.Dict(keys, values), start)

    # -- strings -----------------------------------------------------------------

    def strings(self):
        """One or more adjacent literals."""
        start = self.starts[self.index]
        pieces = []
        formatted = False
        template = False
        plain = False
        is_bytes = None
        while True:
            kind = self.kinds[self.index]
            if kind == STRING:
                at = self.starts[self.index]
                text = self.texts[self.index]
                value = self.plain_string(text)
                self.advance()
                if is_bytes is not None and is_bytes != isinstance(value, bytes):
                    self.fail()
                is_bytes = isinstance(value, bytes)
                plain = True
                unicode_kind = "u" if text[0] == "u" else None
                pieces.append(self.place(ast.Constant(value, unicode_kind), at))
            elif kind == FSTRING_START or kind == TSTRING_START:
                if is_bytes:
                    self.fail()
                is_bytes = False
                if kind == FSTRING_START:
                    formatted = True
                else:
                    template = True
                raw = "r" in self.advance().lower()
                ending = FSTRING_END if kind == FSTRING_START else TSTRING_END
                pieces.extend(self.string_parts(raw, kind == TSTRING_START, ending))
                self.expect_kind(ending)
                if kind == TSTRING_START:
                    self.needs(14, "t-strings are", True)
            else:
                break
        if template and (formatted or plain):
            self.fail()
        if formatted or template:
            values = self.joined(pieces)
            node = ast.TemplateStr(values) if template else ast.JoinedStr(values)
            return self.place(node, start)
        if len(pieces) == 1:
            return pieces[0]
        joined = (b"" if is_bytes else "").join([piece.value for piece in pieces])
        return self.place(ast.Constant(joined, pieces[0].kind), start)

    def joined(self, pieces):
        """Neighbouring constants as one, without empty ones."""
        result = []
        index = 0
        while index < len(pieces):
            piece = pieces[index]
            index += 1
            if not isinstance(piece, ast.Constant):
                result.append(piece)
                continue
            texts = [piece.value]
            last = piece
            while index < len(pieces) and isinstance(pieces[index], ast.Constant):
                last = pieces[index]
                texts.append(last.value)
                index += 1
            text = "".join(texts)
            if not text:
                continue
            node = ast.Constant(text, piece.kind)
            node.lineno = piece.lineno
            node.col_offset = piece.col_offset
            node.end_lineno = last.end_lineno
            node.end_col_offset = last.end_col_offset
            result.append(node)
        return result

    def plain_string(self, text):
        """The value of a string token."""
        length = 0
        while text[length] not in "'\"":
            length += 1
        prefix = text[:length].lower()
        width = 3 if text[length:length + 3] in ("'''", '"""') and len(text) >= length + 6 else 1
        body = text[length + width:len(text) - width]
        if "b" in prefix:
            if not body.isascii():
                self.fail()
            if "r" not in prefix and "\\" in body:
                return self.unescape(body, True).encode("latin-1")
            return body.encode("ascii")
        if "r" not in prefix and "\\" in body:
            body = self.unescape(body, False)
        return body

    def unescape(self, body, is_bytes):
        parts = []
        position = 0
        length = len(body)
        invalid = -1
        while True:
            backslash = body.find("\\", position)
            if backslash < 0:
                parts.append(body[position:])
                break
            parts.append(body[position:backslash])
            position = backslash + 1
            if position == length:
                # Only f-string text can end here: the brace after it is a field.
                parts.append("\\")
                break
            letter = body[position]
            position += 1
            simple = _SIMPLE_ESCAPES.get(letter)
            if simple is not None:
                parts.append(simple)
            elif "0" <= letter <= "7":
                end = position
                while end < position + 2 and end < length and "0" <= body[end] <= "7":
                    end += 1
                value = int(body[position - 1:end], 8)
                if value > 0xFF and invalid < 0:
                    invalid = position - 1
                parts.append(chr(value & 0xFF if is_bytes else value))
                position = end
            elif letter == "x" or (not is_bytes and (letter == "u" or letter == "U")):
                width = 2 if letter == "x" else 4 if letter == "u" else 8
                digits = body[position:position + width]
                if len(digits) != width or digits.strip("0123456789abcdefABCDEF"):
                    self.fail()
                value = int(digits, 16)
                if value > 0x10FFFF:
                    self.fail()
                parts.append(chr(value))
                position += width
            elif letter == "N" and not is_bytes:
                end = body.find("}", position)
                if body[position:position + 1] != "{" or end < 0:
                    self.fail()
                import unicodedata

                try:
                    parts.append(unicodedata.lookup(body[position + 1:end]))
                except KeyError:
                    self.fail()
                position = end + 1
            else:
                if invalid < 0 and letter < "\x80":
                    invalid = position - 1
                parts.append("\\" + letter)
        if invalid >= 0:
            self.warn_escape(body, invalid)
        return "".join(parts)

    def warn_node(self, message, node):
        if self.warnings.give(message, node.lineno):
            self.refusal = SyntaxError(message, place_of(self.filename, node))
            raise self.refusal

    def warn_escape(self, body, position):
        """A SyntaxWarning for the escape at ``position`` of a literal, which
        is the present token or a part of it."""
        index = self.index
        if index <= self.warned or (body[position] in "{}" and self.kinds[index] != STRING):
            return
        self.warned = index
        row, column = self.starts[index]
        if self.kinds[index] != STRING:
            row = self.ends[index][0]
        rows = body.count("\n", 0, position)
        first = 0
        if rows:
            row += rows
            column = 0
            first = body.rfind("\n", 0, position) + 1
        else:
            for letter in self.texts[index]:
                if letter not in "'\"":
                    break
                column += 1
        # CPython counts ten characters for one that is not ASCII.
        for letter in body[first:position]:
            column += 1 if letter < "\x80" else 10
        text = body[position:position + 3] if "0" <= body[position] <= "7" else body[position]
        warning, mistake = invalid_escape(text)
        if self.warnings.give(warning, row):
            line = self.lines[row - 1] if row <= len(self.lines) else ""
            self.refusal = SyntaxError(mistake, (
                self.filename, row, min(column, len(line) + 1), line,
                row, min(column + 2, len(line) + 1)))
            raise self.refusal

    def string_parts(self, raw, template, ending):
        """The text and fields of an f-string or t-string up to its end, or of
        a format specification up to its closing brace."""
        parts = []
        while True:
            kind = self.kinds[self.index]
            start = self.starts[self.index]
            if kind == FSTRING_MIDDLE or kind == TSTRING_MIDDLE:
                text = self.texts[self.index]
                value = text
                if not raw and "\\" in text:
                    value = self.unescape(text, False)
                self.advance()
                end = self.last_end
                if text and text[-1] in "{}" and self.starts[self.index] != end:
                    # A doubled brace: the token leaves out the second one.
                    end = (end[0], end[1] + 1)
                text = value
                parts.append(self.place(ast.Constant(text, None), start, end))
            elif kind == OP and self.texts[self.index] == "{":
                self.field(parts, raw, template, ending)
            else:
                return parts

    def field(self, parts, raw, template, ending):
        start = self.starts[self.index]
        self.advance()
        opened = self.last_end
        value = self.right_side()
        source_end = self.starts[self.index]
        debug = False
        if self.take_op("="):
            debug = True
            # The text is shown as written, with the spaces around the sign.
            shown_end = self.starts[self.index]
            shown = self.field_text(opened, shown_end)
            parts.append(self.place(ast.Constant(shown, None), opened, shown_end))
        conversion = -1
        if self.take_op("!"):
            if self.starts[self.index] != self.last_end:
                self.fail()
            name = self.identifier()
            if name not in ("s", "r", "a"):
                self.fail()
            conversion = ord(name)
        specification = None
        if self.at_op(":"):
            at = self.starts[self.index]
            self.advance()
            pieces = self.string_parts(raw, False, ending)
            specification = self.place(ast.JoinedStr(self.joined(pieces)), at)
        elif debug and conversion < 0:
            conversion = ord("r")
        self.expect_op("}")
        if template:
            node = ast.Interpolation(
                value, self.field_text(opened, source_end), conversion, specification
            )
        else:
            node = ast.FormattedValue(value, conversion, specification)
        parts.append(self.place(node, start))

    # -- match -------------------------------------------------------------------

    def match_statement(self, start):
        """A ``match`` statement, or None where ``match`` is a plain name."""
        state = (self.index, self.last_end)
        subject = None
        try:
            self.advance()
            first = self.starts[self.index]
            subject = self.star_named_expression()
            if self.at_op(","):
                items = [subject]
                while self.take_op(","):
                    if self.at_op(":"):
                        break
                    items.append(self.star_named_expression())
                subject = self.place(ast.Tuple(items, _LOAD), first)
            elif isinstance(subject, ast.Starred):
                subject = None
            if not (self.take_op(":") and self.kinds[self.index] == NEWLINE):
                subject = None
        except _Rejected:
            subject = None
        if subject is None:
            self.reset(state)
            return None
        self.advance()
        self.expect_kind(INDENT)
        cases = []
        while self.kinds[self.index] != DEDENT:
            self.expect_word("case")
            pattern = self.open_pattern()
            guard = self.named_expression() if self.take_word("if") else None
            cases.append(ast.match_case(pattern, guard, self.block()))
        self.advance()
        self.needs(10, "Pattern matching is", True)
        return self.place(ast.Match(subject, cases), start)

    def open_pattern(self):
        """A pattern, or a sequence pattern without brackets."""
        start = self.starts[self.index]
        first = self.maybe_star_pattern()
        if not self.at_op(","):
            if isinstance(first, ast.MatchStar):
                self.fail()
            return first
        items = [first]
        while self.take_op(","):
            if self.at_op(":") or self.at_word("if"):
                break
            items.append(self.maybe_star_pattern())
        return self.place(ast.MatchSequence(items), start)

    def maybe_star_pattern(self):
        if self.at_op("*"):
            start = self.starts[self.index]
            self.advance()
            name = self.identifier()
            return self.place(ast.MatchStar(None if name == "_" else name), start)
        return self.pattern()

    def pattern(self):
        start = self.starts[self.index]
        first = self.closed_pattern()
        if self.at_op("|"):
            choices = [first]
            while self.take_op("|"):
                choices.append(self.closed_pattern())
            first = self.place(ast.MatchOr(choices), start)
        if self.take_word("as"):
            name = self.identifier()
            if name == "_":
                self.fail()
            return self.place(ast.MatchAs(first, name), start)
        return first

    def closed_pattern(self):
        index = self.index
        kind = self.kinds[index]
        text = self.texts[index]
        start = self.starts[index]
        if kind == NAME:
            if text == "None" or text == "True" or text == "False":
                constant = self.atom()
                return self.place(ast.MatchSingleton(constant.value), start)
            if text != "_" and (self.next_is(OP, ".") or self.next_is(OP, "(")):
                name = self.pattern_name()
                if self.at_op("("):
                    return self.class_pattern(name, start)
                return self.place(ast.MatchValue(name), start)
            name = self.identifier()
            return self.place(ast.MatchAs(None, None if name == "_" else name), start)
        if kind == OP and text in ("(", "["):
            return self.sequence_pattern(start, text)
        if kind == OP and text == "{":
            return self.mapping_pattern(start)
        return self.place(ast.MatchValue(self.literal_pattern()), start)

    def pattern_name(self):
        """``name`` or ``name.attribute...``."""
        start = self.starts[self.index]
        value = self.place(ast.Name(self.identifier(), _LOAD), start)
        while self.take_op("."):
            value = self.place(ast.Attribute(value, self.identifier(), _LOAD), start)
        return value

    def signed_number(self):
        start = self.starts[self.index]
        operator = None
        if self.take_op("-"):
            operator = ast.USub()
        elif self.take_op("+"):
            operator = ast.UAdd()
        if self.kinds[self.index] != NUMBER:
            self.fail()
        value = self.atom()
        return value if operator is None else self.place(ast.UnaryOp(operator, value), start)

    def literal_pattern(self):
        kind = self.kinds[self.index]
        start = self.starts[self.index]
        if kind == STRING or kind == FSTRING_START or kind == TSTRING_START:
            return self.strings()
        left = self.signed_number()
        if self.at_op("+") or self.at_op("-"):
            number = left.operand if isinstance(left, ast.UnaryOp) else left
            if isinstance(number.value, complex):
                self.fail()
            operator = ast.Add() if self.advance() == "+" else ast.Sub()
            if self.kinds[self.index] != NUMBER:
                self.fail()
            right = self.atom()
            if not isinstance(right.value, complex):
                self.fail()
            return self.place(ast.BinOp(left, operator, right), start)
        return left

    def sequence_pattern(self, start, opening):
        closing = ")" if opening == "(" else "]"
        self.advance()
        items = []
        comma = False
        while not self.at_op(closing):
            items.append(self.maybe_star_pattern())
            comma = self.take_op(",")
            if not comma:
                break
        self.expect_op(closing)
        if opening == "(" and len(items) == 1 and not comma:
            if isinstance(items[0], ast.MatchStar):
                self.fail()
            return items[0]
        return self.place(ast.MatchSequence(items), start)

    def mapping_pattern(self, start):
        self.advance()
        keys = []
        patterns = []
        rest = None
        while not self.at_op("}"):
            if self.take_op("**"):
                rest = self.identifier()
                if rest == "_":
                    self.fail()
                self.take_op(",")
                break
            kind = self.kinds[self.index]
            if kind == NAME:
                if self.texts[self.index] in ("None", "True", "False"):
                    keys.append(self.atom())
                else:
                    key = self.pattern_name()
                    if isinstance(key, ast.Name):
                        self.fail()
                    keys.append(key)
            else:
                keys.append(self.literal_pattern())
            self.expect_op(":")
            patterns.append(self.pattern())
            if not self.take_op(","):
                break
        self.expect_op("}")
        return self.place(ast.MatchMapping(keys, patterns, rest), start)

    def class_pattern(self, name, start):
        self.advance()
        patterns = []
        keywords = []
        keyword_patterns = []
        while not self.at_op(")"):
            if self.at_name() and self.next_is(OP, "="):
                keywords.append(self.identifier())
                self.advance()
                keyword_patterns.append(self.pattern())
            elif keywords:
                self.fail()
            else:
                patterns.append(self.pattern())
            if not self.take_op(","):
                break
        self.expect_op(")")
        return self.place(ast.MatchClass(name, patterns, keywords, keyword_patterns), start)


def file_line(filename, row):
    """A line of the file ``filename``, or None."""
    try:
        with open(filename, "rb") as handle:
            source = handle.read()
        return _split_lines(source_text(source))[row - 1]
    except (OSError, SyntaxError, IndexError, ValueError):
        return None


def docstring(body):
    """The docstring of a body, or None."""
    if body and type(body[0]) is ast.Expr:
        value = body[0].value
        if type(value) is ast.Constant and isinstance(value.value, str):
            return value.value
    return None


def future_flags(tree, filename):
    """The flags of the __future__ imports of ``tree`` and the last import."""
    flags = 0
    last = None
    body = tree.body if isinstance(tree, (ast.Module, ast.Interactive)) else ()
    for index in range(0 if docstring(body) is None else 1, len(body)):
        statement = body[index]
        if type(statement) is not ast.ImportFrom or statement.level or statement.module != "__future__":
            break
        for alias in statement.names:
            if alias.name == "annotations":
                flags |= FUTURE_ANNOTATIONS
            elif alias.name == "barry_as_FLUFL":
                flags |= BARRY_AS_BDFL
            elif alias.name == "braces":
                raise placed_error("not a chance", filename, alias)
            elif alias.name not in _FUTURES:
                raise placed_error("future feature " + alias.name[:100] + " is not defined", filename, alias)
        last = statement
    return flags, last


def place_of(filename, node):
    """The place of an error in ``node`` for SyntaxError."""
    line = None if filename[:1] == "<" else file_line(filename, node.lineno)
    return (filename, node.lineno, node.col_offset + 1, line, node.end_lineno, node.end_col_offset + 1)


def placed_error(message, filename, node):
    """An error of the names, which has its place in attributes only."""
    error = SyntaxError(message)
    (error.filename, error.lineno, error.offset, error.text,
     error.end_lineno, error.end_offset) = place_of(filename, node)
    return error


def _plain_operand(word):
    """An ASCII decimal or identifier. Reserve all other tokens for SourceTokens."""
    if not word:
        return False
    if word.isdecimal():
        return len(word) == 1 or word[0] != "0"
    return word.isidentifier() and word not in _KEYWORDS


def _line_operand(word, start, end):
    if "0" <= word[0] <= "9":
        node = ast.Constant(int(word), None)
    else:
        node = ast.Name(word, _LOAD)
    node.lineno = node.end_lineno = 1
    node.col_offset = start
    node.end_col_offset = end
    return node


def _plain_expression(text, version):
    """One atom or one binary operation, fully consumed before making nodes.

    Bound speculative scanning on longer input and stay below the minimum
    decimal digit limit. With ASCII only, offsets are already UTF-8 bytes.
    No leading indentation, line breaks, escapes, comments or nested tokens
    qualify. The parser retains all diagnostics and precedence decisions.
    """
    end = len(text)
    if end == 0 or end > 128 or not text.isascii():
        return None
    while end and text[end - 1] in " \t":
        end -= 1
    pos = 0
    while pos < end and text[pos] not in " \t+-*/%@|&^<>":
        pos += 1
    left_end = pos
    left = text[:left_end]
    if not _plain_operand(left):
        return None
    if pos == end:
        return ast.Expression(_line_operand(left, 0, end))
    while pos < end and text[pos] in " \t":
        pos += 1
    op_start = pos
    while pos < end and text[pos] in "+-*/%@|&^<>":
        pos += 1
    symbol = text[op_start:pos]
    if symbol not in _BINARY_NODES or (symbol == "@" and version < 5):
        return None
    while pos < end and text[pos] in " \t":
        pos += 1
    right = text[pos:end]
    if not _plain_operand(right):
        return None
    first = _line_operand(left, 0, left_end)
    second = _line_operand(right, pos, end)
    body = ast.BinOp(first, _BINARY_NODES[symbol], second)
    body.lineno = body.end_lineno = 1
    body.col_offset = 0
    body.end_col_offset = end
    return ast.Expression(body)


def parse_source(source, filename, mode, flags=0, module=None, version=15):
    """The tree of a source. ``module`` is the module name for its warnings."""
    text = source_text(source, filename)
    if mode == "eval" and type(text) is str:
        simple = _plain_expression(text, version)
        if simple is not None:
            return simple
    parser = Parser(text, filename, mode, flags, module, version)
    try:
        tree = parser.tree()
    except (SyntaxError, _Rejected):
        tree = None
    if tree is None:
        error = parser.refusal
        if error is None:
            from _ast_errors import explain

            error = explain(parser)
        # How the parser found it is not the program's business.
        error.__context__ = None
        if parser.refusal is None:
            # traceback looks here for a misspelled keyword.
            error._metadata = (0, 0, "".join(parser.lines))
        raise error
    if parser.single:
        place = parser.tokens.place()
        if not parser.tokens.rest_is_blank():
            from _ast_errors import several_statements

            raise several_statements(parser, place)
    future_flags(tree, parser.filename)
    return tree
