"""The Python parser behind :func:`ast.parse`.

A recursive-descent parser over the tokens of :mod:`_tokenize`. It builds the
node classes of :mod:`ast` with the fields and positions that CPython's parser
gives them. Invalid source raises SyntaxError at the token where parsing
stopped; CPython's specific messages are not reproduced.
"""
from __future__ import annotations

import ast
from _tokenize import TokenizerIter
from token import (
    COMMENT, DEDENT, ENDMARKER, FSTRING_END, FSTRING_MIDDLE, FSTRING_START,
    INDENT, NAME, NEWLINE, NL, NUMBER, OP, STRING, TSTRING_END,
    TSTRING_MIDDLE, TSTRING_START,
)

_KEYWORDS = frozenset((
    "False", "None", "True", "and", "as", "assert", "async", "await", "break",
    "class", "continue", "def", "del", "elif", "else", "except", "finally",
    "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal",
    "not", "or", "pass", "raise", "return", "try", "while", "with", "yield",
))

_FUTURE_FEATURES = (
    "nested_scopes", "generators", "division", "absolute_import",
    "with_statement", "print_function", "unicode_literals",
    "barry_as_FLUFL", "generator_stop", "annotations",
)

_BINARY_LEVELS = {
    "|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4, "+": 5, "-": 5,
    "*": 6, "/": 6, "//": 6, "%": 6, "@": 6,
}
_BINARY_NODES = {
    "|": ast.BitOr, "^": ast.BitXor, "&": ast.BitAnd, "<<": ast.LShift,
    ">>": ast.RShift, "+": ast.Add, "-": ast.Sub, "*": ast.Mult,
    "/": ast.Div, "//": ast.FloorDiv, "%": ast.Mod, "@": ast.MatMult,
}
_AUGMENTED_NODES = {
    "|=": ast.BitOr, "^=": ast.BitXor, "&=": ast.BitAnd, "<<=": ast.LShift,
    ">>=": ast.RShift, "+=": ast.Add, "-=": ast.Sub, "*=": ast.Mult,
    "/=": ast.Div, "//=": ast.FloorDiv, "%=": ast.Mod, "@=": ast.MatMult,
    "**=": ast.Pow,
}
_COMPARE_NODES = {
    "==": ast.Eq, "!=": ast.NotEq, "<": ast.Lt, "<=": ast.LtE,
    ">": ast.Gt, ">=": ast.GtE,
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
    """The encoding named by a comment in the first two lines, or UTF-8."""
    for line in source.split(b"\n", 2)[:2]:
        text = line.decode("latin-1").strip(" \t\f\r")
        if not text.startswith("#"):
            if text:
                break
            continue
        at = text.find("coding")
        if at >= 0 and text[at + 6:at + 7] in (":", "="):
            name = text[at + 7:].lstrip(" \t")
            end = 0
            while end < len(name) and (name[end].isalnum() or name[end] in "-_."):
                end += 1
            if end:
                return name[:end]
    return "utf-8"


def source_text(source):
    if not isinstance(source, str):
        source = bytes(source)
        if source.startswith(b"\xef\xbb\xbf"):
            source = source[3:]
        encoding = _declared_encoding(source)
        try:
            source = source.decode(encoding)
        except LookupError:
            raise SyntaxError("unknown encoding: " + encoding)
        except UnicodeDecodeError as error:
            raise SyntaxError("(unicode error) " + str(error))
    elif source.startswith("\ufeff"):
        source = source[1:]
    if "\0" in source:
        raise SyntaxError("source code string cannot contain null bytes")
    if "\r" in source:
        source = source.replace("\r\n", "\n").replace("\r", "\n")
    return source


class Parser:
    def __init__(self, source, filename):
        self.filename = filename
        self.lines = _split_lines(source)
        self.kinds = []
        self.texts = []
        self.starts = []
        self.ends = []
        self.comments = []
        self.index = 0
        # The end of the last consumed token that is not layout.
        self.last_end = (1, 0)
        try:
            for kind, text, start, end, _ in TokenizerIter(
                _LineReader(self.lines).readline, extra_tokens=True
            ):
                if kind == COMMENT:
                    self.comments.append((start, end))
                    continue
                if kind == NL:
                    continue
                self.kinds.append(kind)
                self.texts.append(text)
                self.starts.append(start)
                self.ends.append(end)
        except SyntaxError as error:
            error.filename = filename
            raise

    # -- tokens ------------------------------------------------------------------

    def fail(self, message="invalid syntax", at=None):
        row, column = self.starts[self.index] if at is None else at
        text = self.lines[row - 1] if 0 < row <= len(self.lines) else ""
        raise SyntaxError(message, (self.filename, row, column + 1, text))

    def advance(self):
        index = self.index
        kind = self.kinds[index]
        if kind != NEWLINE and kind != INDENT and kind != DEDENT:
            self.last_end = self.ends[index]
        self.index = index + 1
        return self.texts[index]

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
        return index < len(self.kinds) and self.kinds[index] == kind and self.texts[index] == text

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
            self.fail("expected '" + text + "'" if text == ":" else "invalid syntax")

    def expect_word(self, word):
        if not self.take_word(word):
            self.fail()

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
        if not name.isidentifier():
            self.fail("invalid character in identifier")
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
        for comment_start, comment_end in self.comments:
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

    def module(self):
        body = []
        while self.kinds[self.index] != ENDMARKER:
            self.statement(body)
        return ast.Module(body, [])

    def interactive(self):
        body = []
        if self.kinds[self.index] == NEWLINE:
            start = self.starts[self.index]
            self.advance()
            body.append(self.place(ast.Pass(), start, start))
        else:
            self.statement(body)
            while self.kinds[self.index] == NEWLINE:
                self.advance()
        if self.kinds[self.index] != ENDMARKER:
            self.fail("multiple statements found while compiling a single statement")
        return ast.Interactive(body)

    def expression_input(self):
        body = self.star_expressions()
        while self.kinds[self.index] == NEWLINE:
            self.advance()
        if self.kinds[self.index] != ENDMARKER:
            self.fail()
        return ast.Expression(body)

    def block(self):
        self.expect_op(":")
        body = []
        if self.kinds[self.index] != NEWLINE:
            self.simple_statements(body)
            return body
        self.advance()
        if self.kinds[self.index] != INDENT:
            row, column = self.starts[self.index]
            raise IndentationError(
                "expected an indented block",
                (self.filename, row, column + 1, self.lines[row - 1] if row <= len(self.lines) else ""),
            )
        self.advance()
        while self.kinds[self.index] != DEDENT:
            self.statement(body)
        self.advance()
        return body

    def simple_statements(self, body):
        while True:
            body.append(self.simple_statement())
            if not self.take_op(";"):
                break
            if self.kinds[self.index] == NEWLINE:
                break
        self.expect_kind(NEWLINE)

    def statement(self, body):
        """Parse one line of simple statements or one compound statement."""
        index = self.index
        kind = self.kinds[index]
        if kind == INDENT:
            row, column = self.ends[index]
            raise IndentationError(
                "unexpected indent", (self.filename, row, column + 1, self.lines[row - 1])
            )
        compound = None
        if kind == NAME:
            compound = self.compound_statement(self.texts[index])
        elif kind == OP and self.texts[index] == "@":
            compound = self.decorated()
        if compound is None:
            self.simple_statements(body)
        else:
            body.append(compound)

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
            return self.match_statement(start)
        return None

    def else_block(self):
        return self.block() if self.take_word("else") else []

    def if_statement(self):
        start = self.starts[self.index]
        self.advance()
        test = self.named_expression()
        body = self.block()
        orelse = [self.if_statement()] if self.at_word("elif") else self.else_block()
        return self.place(ast.If(test, body, orelse), start)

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
        body = self.block()
        orelse = self.else_block()
        if is_async:
            node = ast.AsyncFor(target, iterable, body, orelse, None)
        else:
            node = ast.For(target, iterable, body, orelse, None)
        return self.place(node, start)

    def with_statement(self, start, is_async):
        self.advance()
        items = self.parenthesized_with_items() if self.at_op("(") else None
        if items is None:
            items = [self.with_item()]
            while self.take_op(","):
                items.append(self.with_item())
        body = self.block()
        if is_async:
            node = ast.AsyncWith(items, body, None)
        else:
            node = ast.With(items, body, None)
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
        except SyntaxError:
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
                    self.fail("cannot have both 'except' and 'except*' on the same 'try'")
                self.advance()
                star = True
            elif star:
                self.fail("cannot have both 'except' and 'except*' on the same 'try'")
            kind = None
            name = None
            if not self.at_op(":"):
                first = self.starts[self.index]
                kind = self.expression()
                if self.at_op(","):
                    kinds = [kind]
                    while self.take_op(","):
                        if self.at_op(":"):
                            break
                        kinds.append(self.expression())
                    kind = self.place(ast.Tuple(kinds, ast.Load()), first)
                    if self.at_word("as"):
                        self.fail("multiple exception types must be parenthesized when using 'as'")
                elif self.take_word("as"):
                    name = self.identifier()
            elif star:
                self.fail("expected one or more exception types")
            handlers.append(self.place(ast.ExceptHandler(kind, name, self.block()), at))
        orelse = self.else_block() if handlers else []
        final = self.block() if self.take_word("finally") else []
        if not handlers and not final:
            self.fail("expected 'except' or 'finally' block")
        if star:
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
        body = self.block()
        if is_async:
            node = ast.AsyncFunctionDef(
                name, arguments, body, decorators, returns, None, type_params
            )
        else:
            node = ast.FunctionDef(name, arguments, body, decorators, returns, None, type_params)
        return self.place(node, start)

    def class_definition(self, start, decorators):
        self.advance()
        name = self.identifier()
        type_params = self.type_parameters()
        bases = []
        keywords = []
        if self.take_op("("):
            self.arguments(bases, keywords)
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
                default = self.expression() if self.take_op("=") else None
                node = ast.ParamSpec(name, default)
            elif self.take_op("*"):
                name = self.identifier()
                default = None
                if self.take_op("="):
                    default = self.star_expression()
                node = ast.TypeVarTuple(name, default)
            else:
                name = self.identifier()
                bound = self.expression() if self.take_op(":") else None
                default = self.expression() if self.take_op("=") else None
                node = ast.TypeVar(name, bound, default)
            params.append(self.place(node, start))
            if not self.take_op(",") or self.at_op("]"):
                break
        self.expect_op("]")
        return params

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
        while not self.at_op(closing):
            if self.take_op("**"):
                kwarg = self.parameter(annotated)
                self.take_op(",")
                break
            if self.at_op("/"):
                if after_star or positional_only or not plain:
                    self.fail()
                self.advance()
                positional_only = plain
                plain = []
            elif self.at_op("*"):
                if after_star:
                    self.fail("* argument may appear only once")
                self.advance()
                after_star = True
                if self.at_op(","):
                    if self.next_is(OP, closing) or self.next_is(OP, "**"):
                        self.fail("named arguments must follow bare *")
                else:
                    vararg = self.parameter(annotated, True)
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
                        self.fail("parameter without a default follows parameter with a default")
            if not self.take_op(","):
                break
        if not self.at_op(closing):
            self.fail()
        if after_star and vararg is None and not keyword_only:
            self.fail("named arguments must follow bare *")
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
            elif word == "type" and self.kinds[index + 1] == NAME:
                if self.texts[index + 1] not in _KEYWORDS:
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
            return ast.Import(names, is_lazy)
        self.expect_word("from")
        level = 0
        while self.at_op(".") or self.at_op("..."):
            level += len(self.advance())
        module = None
        if not self.at_word("import"):
            module = self.dotted_name()
        elif not level:
            self.fail()
        self.expect_word("import")
        if self.at_op("*"):
            start = self.starts[self.index]
            self.advance()
            names = [self.place(ast.alias("*", None), start)]
        else:
            parenthesized = self.take_op("(")
            names = [self.import_name(False)]
            while self.take_op(","):
                if parenthesized and self.at_op(")"):
                    break
                names.append(self.import_name(False))
            if parenthesized:
                self.expect_op(")")
        if module == "__future__" and not level:
            for item in names:
                if item.name not in _FUTURE_FEATURES:
                    self.fail("future feature " + item.name + " is not defined")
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
        name = self.place(ast.Name(self.identifier(), ast.Store()), at)
        type_params = self.type_parameters()
        self.expect_op("=")
        return self.place(ast.TypeAlias(name, type_params, self.expression()), start)

    def right_side(self):
        return self.yield_expression() if self.at_word("yield") else self.star_expressions()

    def expression_statement(self, start):
        parenthesized = self.at_op("(")
        value = self.right_side()
        if self.at_op("="):
            targets = []
            while self.take_op("="):
                targets.append(self.store(value))
                value = self.right_side()
            return self.place(ast.Assign(targets, value, None), start)
        if self.at_op(":"):
            if not isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)):
                self.fail("only single target (not tuple) can be annotated")
            simple = 1 if isinstance(value, ast.Name) and not parenthesized else 0
            self.advance()
            target = self.store(value)
            annotation = self.expression()
            assigned = self.right_side() if self.take_op("=") else None
            return self.place(ast.AnnAssign(target, annotation, assigned, simple), start)
        if self.kinds[self.index] == OP:
            operator = _AUGMENTED_NODES.get(self.texts[self.index])
            if operator is not None:
                if not isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)):
                    self.fail("illegal expression for augmented assignment")
                self.advance()
                target = self.store(value)
                return self.place(ast.AugAssign(target, operator(), self.right_side()), start)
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
            self.fail("cannot assign to this expression", (node.lineno, node.col_offset))
        node.ctx = ast.Store()
        return node

    def delete(self, node):
        if isinstance(node, (ast.Tuple, ast.List)):
            for item in node.elts:
                self.delete(item)
        elif not isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
            self.fail("cannot delete this expression", (node.lineno, node.col_offset))
        node.ctx = ast.Del()
        return node

    def star_target(self):
        if self.at_op("*"):
            start = self.starts[self.index]
            self.advance()
            return self.place(ast.Starred(self.binary(1), ast.Load()), start)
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
        return self.store(self.place(ast.Tuple(items, ast.Load()), start))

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
            return self.place(ast.Starred(self.binary(1), ast.Load()), start)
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
        return self.place(ast.Tuple(items, ast.Load()), start)

    def star_named_expression(self):
        return self.star_expression() if self.at_op("*") else self.named_expression()

    def named_expression(self):
        if self.at_name() and self.next_is(OP, ":="):
            start = self.starts[self.index]
            target = self.place(ast.Name(self.identifier(), ast.Store()), start)
            self.advance()
            return self.place(ast.NamedExpr(target, self.expression()), start)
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
            self.advance()
            arguments = self.parameters(":", False)
            self.expect_op(":")
            return self.place(ast.Lambda(arguments, self.expression()), start)
        value = self.disjunction()
        if self.at_word("if"):
            self.advance()
            test = self.disjunction()
            self.expect_word("else")
            return self.place(ast.IfExp(test, value, self.expression()), start)
        return value

    def disjunction(self):
        start = self.starts[self.index]
        value = self.conjunction()
        if not self.at_word("or"):
            return value
        values = [value]
        while self.take_word("or"):
            values.append(self.conjunction())
        return self.place(ast.BoolOp(ast.Or(), values), start)

    def conjunction(self):
        start = self.starts[self.index]
        value = self.inversion()
        if not self.at_word("and"):
            return value
        values = [value]
        while self.take_word("and"):
            values.append(self.inversion())
        return self.place(ast.BoolOp(ast.And(), values), start)

    def inversion(self):
        if self.at_word("not"):
            start = self.starts[self.index]
            self.advance()
            return self.place(ast.UnaryOp(ast.Not(), self.inversion()), start)
        return self.comparison()

    def comparison_operator(self):
        kind = self.kinds[self.index]
        text = self.texts[self.index]
        if kind == OP:
            node = _COMPARE_NODES.get(text)
            if node is None:
                return None
            self.advance()
            return node()
        if kind != NAME:
            return None
        if text == "in":
            self.advance()
            return ast.In()
        if text == "is":
            self.advance()
            return ast.IsNot() if self.take_word("not") else ast.Is()
        if text == "not" and self.next_is(NAME, "in"):
            self.advance()
            self.advance()
            return ast.NotIn()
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
            left = self.place(ast.BinOp(left, _BINARY_NODES[text](), right), start)
        return left

    def factor(self):
        start = self.starts[self.index]
        if self.kinds[self.index] == OP:
            text = self.texts[self.index]
            operator = None
            if text == "-":
                operator = ast.USub()
            elif text == "+":
                operator = ast.UAdd()
            elif text == "~":
                operator = ast.Invert()
            if operator is not None:
                self.advance()
                return self.place(ast.UnaryOp(operator, self.factor()), start)
        value = self.awaited()
        if self.take_op("**"):
            return self.place(ast.BinOp(value, ast.Pow(), self.factor()), start)
        return value

    def awaited(self):
        if self.at_word("await"):
            start = self.starts[self.index]
            self.advance()
            return self.place(ast.Await(self.primary()), start)
        return self.primary()

    def primary(self):
        start = self.starts[self.index]
        value = self.atom()
        while self.kinds[self.index] == OP:
            text = self.texts[self.index]
            if text == ".":
                self.advance()
                value = self.place(ast.Attribute(value, self.identifier(), ast.Load()), start)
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
                value = self.place(ast.Subscript(value, index, ast.Load()), start)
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
                    value = self.place(ast.Starred(self.expression(), ast.Load()), start)
                else:
                    value = self.named_expression()
                if self.at_comprehension():
                    value = self.place(ast.GeneratorExp(value, self.comprehensions()), start)
                    if arguments or keywords or not self.at_op(")"):
                        self.fail("Generator expression must be parenthesized")
                    arguments.append(value)
                    return True
                if unpacked:
                    self.fail("argument follows keyword argument unpacking")
                if keywords and not starred:
                    self.fail("positional argument follows keyword argument")
                arguments.append(value)
            if not self.take_op(","):
                break
        return False

    def subscript(self):
        start = self.starts[self.index]
        first = self.slice()
        if not self.at_op(","):
            if isinstance(first, ast.Starred):
                return self.place(ast.Tuple([first], ast.Load()), start)
            return first
        items = [first]
        while self.take_op(","):
            if self.at_op("]"):
                break
            items.append(self.slice())
        return self.place(ast.Tuple(items, ast.Load()), start)

    def slice(self):
        start = self.starts[self.index]
        lower = None
        if not self.at_op(":"):
            lower = self.star_named_expression()
            if not self.at_op(":") or isinstance(lower, (ast.Starred, ast.NamedExpr)):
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
                return self.place(ast.Name(self.identifier(), ast.Load()), start)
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
            self.advance()
            return self.place(ast.Constant(self.number(text, start), None), start)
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

    def number(self, text, start):
        text = text.replace("_", "")
        radix = text[1:2]
        if text[0] == "0" and radix and radix in "xXoObB":
            return int(text, 0)
        if text[-1] in "jJ":
            return complex(0.0, float(text[:-1]))
        if "." in text or "e" in text or "E" in text:
            return float(text)
        if text[0] == "0" and text.strip("0"):
            self.fail(
                "leading zeros in decimal integer literals are not permitted; "
                "use an 0o prefix for octal integers", start
            )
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
            return self.place(ast.Tuple([], ast.Load()), start)
        if self.at_word("yield"):
            value = self.yield_expression()
            self.expect_op(")")
            return value
        first = self.star_named_expression()
        if self.at_comprehension():
            generators = self.comprehensions()
            self.expect_op(")")
            return self.place(ast.GeneratorExp(first, generators), start)
        if self.at_op(","):
            items = self.display_items(first, ")")
            self.expect_op(")")
            return self.place(ast.Tuple(items, ast.Load()), start)
        if isinstance(first, ast.Starred):
            self.fail("cannot use starred expression here", start)
        self.expect_op(")")
        return first

    def list_display(self, start):
        self.advance()
        if self.take_op("]"):
            return self.place(ast.List([], ast.Load()), start)
        first = self.star_named_expression()
        if self.at_comprehension():
            generators = self.comprehensions()
            self.expect_op("]")
            return self.place(ast.ListComp(first, generators), start)
        items = self.display_items(first, "]")
        self.expect_op("]")
        return self.place(ast.List(items, ast.Load()), start)

    def brace_display(self, start):
        self.advance()
        if self.take_op("}"):
            return self.place(ast.Dict([], []), start)
        keys = []
        values = []
        if self.take_op("**"):
            keys.append(None)
            values.append(self.binary(1))
            if self.at_comprehension():
                generators = self.comprehensions()
                self.expect_op("}")
                return self.place(ast.DictComp(values[0], None, generators), start)
        else:
            first = self.star_named_expression()
            if isinstance(first, (ast.Starred, ast.NamedExpr)) or not self.at_op(":"):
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
                value, prefix = self.plain_string(self.advance(), at)
                if is_bytes is not None and is_bytes != isinstance(value, bytes):
                    self.fail("cannot mix bytes and nonbytes literals", start)
                is_bytes = isinstance(value, bytes)
                plain = True
                unicode_kind = "u" if prefix == "u" else None
                pieces.append(self.place(ast.Constant(value, unicode_kind), at))
            elif kind == FSTRING_START or kind == TSTRING_START:
                if is_bytes:
                    self.fail("cannot mix bytes and nonbytes literals", start)
                is_bytes = False
                if kind == FSTRING_START:
                    formatted = True
                else:
                    template = True
                raw = "r" in self.advance().lower()
                ending = FSTRING_END if kind == FSTRING_START else TSTRING_END
                pieces.extend(self.string_parts(raw, kind == TSTRING_START, ending))
                self.expect_kind(ending)
            else:
                break
        if template and (formatted or plain):
            self.fail("cannot mix t-string literals with string or bytes literals", start)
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

    def plain_string(self, text, start):
        """The value of a string token and its lower-case prefix."""
        length = 0
        while text[length] not in "'\"":
            length += 1
        prefix = text[:length].lower()
        width = 3 if text[length:length + 3] in ("'''", '"""') and len(text) >= length + 6 else 1
        body = text[length + width:len(text) - width]
        if "b" in prefix:
            if not body.isascii():
                self.fail("bytes can only contain ASCII literal characters", start)
            if "r" not in prefix and "\\" in body:
                return self.unescape(body, True, start).encode("latin-1"), prefix
            return body.encode("ascii"), prefix
        if "r" not in prefix and "\\" in body:
            body = self.unescape(body, False, start)
        return body, prefix

    def unescape(self, body, is_bytes, start):
        parts = []
        position = 0
        length = len(body)
        while True:
            backslash = body.find("\\", position)
            if backslash < 0:
                parts.append(body[position:])
                return "".join(parts)
            parts.append(body[position:backslash])
            position = backslash + 1
            if position == length:
                # Only f-string text can end here: the brace after it is a field.
                parts.append("\\")
                return "".join(parts)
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
                parts.append(chr(value & 0xFF if is_bytes else value))
                position = end
            elif letter == "x" or (not is_bytes and (letter == "u" or letter == "U")):
                width = 2 if letter == "x" else 4 if letter == "u" else 8
                digits = body[position:position + width]
                if len(digits) != width or digits.strip("0123456789abcdefABCDEF"):
                    self.fail("truncated \\" + letter + " escape", start)
                value = int(digits, 16)
                if value > 0x10FFFF:
                    self.fail("illegal Unicode character", start)
                parts.append(chr(value))
                position += width
            elif letter == "N" and not is_bytes:
                end = body.find("}", position)
                if body[position:position + 1] != "{" or end < 0:
                    self.fail("malformed \\N character escape", start)
                import unicodedata

                try:
                    parts.append(unicodedata.lookup(body[position + 1:end]))
                except KeyError:
                    self.fail("unknown Unicode character name", start)
                position = end + 1
            else:
                parts.append("\\" + letter)

    def string_parts(self, raw, template, ending):
        """The text and fields of an f-string or t-string up to its end, or of
        a format specification up to its closing brace."""
        parts = []
        middle = TSTRING_MIDDLE if template else FSTRING_MIDDLE
        while True:
            kind = self.kinds[self.index]
            start = self.starts[self.index]
            if kind == middle:
                text = self.advance()
                end = self.last_end
                if text and text[-1] in "{}" and self.starts[self.index] != end:
                    # A doubled brace: the token leaves out the second one.
                    end = (end[0], end[1] + 1)
                if not raw and "\\" in text:
                    text = self.unescape(text, False, start)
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
                self.fail("conversion type must come right after the exclamation mark")
            name = self.identifier()
            if name not in ("s", "r", "a"):
                self.fail("invalid conversion character")
            conversion = ord(name)
        specification = None
        if self.at_op(":"):
            at = self.starts[self.index]
            self.advance()
            pieces = self.string_parts(raw, template, ending)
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
                subject = self.place(ast.Tuple(items, ast.Load()), first)
            elif isinstance(subject, ast.Starred):
                subject = None
            if not (self.take_op(":") and self.kinds[self.index] == NEWLINE):
                subject = None
        except SyntaxError:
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
                self.fail("cannot use '_' as a target")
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
        value = self.place(ast.Name(self.identifier(), ast.Load()), start)
        while self.take_op("."):
            value = self.place(ast.Attribute(value, self.identifier(), ast.Load()), start)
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
            value = self.strings()
            if not isinstance(value, ast.Constant):
                self.fail("patterns may only match literals and attribute lookups", start)
            return value
        left = self.signed_number()
        if self.at_op("+") or self.at_op("-"):
            operator = ast.Add() if self.advance() == "+" else ast.Sub()
            if self.kinds[self.index] != NUMBER:
                self.fail()
            right = self.atom()
            if not isinstance(right.value, complex):
                self.fail("imaginary number required in complex literal")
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
                self.fail("positional patterns follow keyword patterns")
            else:
                patterns.append(self.pattern())
            if not self.take_op(","):
                break
        self.expect_op(")")
        return self.place(ast.MatchClass(name, patterns, keywords, keyword_patterns), start)


def parse_source(source, filename, mode):
    parser = Parser(source_text(source), filename)
    if mode == "exec":
        return parser.module()
    if mode == "eval":
        return parser.expression_input()
    if mode == "single":
        return parser.interactive()
    raise ValueError("compile() mode must be 'exec', 'eval' or 'single'")
