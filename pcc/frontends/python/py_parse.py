"""P6C.3 — native Python parser skeleton.

Recursive-descent parser over the tokens produced by
:mod:`pcc.frontends.python.py_lex`. Produces pcc's internal AST (the same
node types already used by :mod:`pcc.frontends.python.py_ast`).

Current scope is intentionally narrow — just enough to parse
``hello.py``-class programs end-to-end so the P6C.3 milestone has a
concrete proof. The full grammar (f-strings, match/case, decorators
with arguments, walrus, starred assignments) is staged in
successive iterations. CPython's own parser (``Parser/Python.asdl``
and ``Parser/parser.c``) is the reference.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import sys

import pcc.frontends.python.py_lex as _py_lex
from pcc.frontends.python.py_lex import LexError, Lexer, Token
from pcc.frontends.python.string_escapes import clean_docstring, decode_escapes

# Keep these token-kind strings local to avoid pulling sibling-module
# constant imports through the multi-file CPython fallback path.
TK_NEWLINE = "NEWLINE"
TK_INDENT = "INDENT"
TK_DEDENT = "DEDENT"
TK_NAME = "NAME"
TK_NUMBER = "NUMBER"
TK_STRING = "STRING"
TK_OP = "OP"
TK_KEYWORD = "KEYWORD"
TK_EOF = "EOF"


class ParseError(Exception):
    pass


def _debug_parse_enabled() -> bool:
    try:
        value = str(os.environ.get("PCC_DEBUG_PY_PARSE", "") or "")
    except Exception:
        return False
    value = value.strip().lower()
    return value in ("1", "true", "yes", "on")


def _debug_parse(message: str) -> None:
    try:
        sys.stderr.write("[pcc.py_parse] " + message + "\n")
    except Exception:
        pass


def _token_debug_text(t) -> str:
    kind = "<missing>"
    text = "<missing>"
    line = "-1"
    try:
        kind = str(t.kind)
    except Exception:
        pass
    try:
        text = str(t.text)
    except Exception:
        pass
    try:
        line = str(t.line)
    except Exception:
        pass
    return "kind=" + kind + " text=" + text + " line=" + line


def _join_strings(parts: list[str], sep: str) -> str:
    if not parts:
        return ""
    out = parts[0]
    i = 1
    while i < len(parts):
        out += sep + parts[i]
        i += 1
    return out


# What makes annotations readable at run time.
_ANNOTATION_READERS = (
    "__type_params__", "__annotations__", "__annotate__", "get_type_hints", "get_annotations",
    "annotationlib",
)


def reads_annotations(source: str) -> bool:
    for name in _ANNOTATION_READERS:
        if name in source:
            return True
    if "signature" in source and "inspect" in source:
        return True
    return "dataclass" in source and _applies_dataclass(source)


def _applies_dataclass(source: str) -> bool:
    """Whether ``dataclass`` is used as a value (``dataclass(cls)``,
    ``partial(dataclass, frozen=True)``) and not as a decorator:
    dataclasses.py then reads the annotations of a class."""
    at = source.find("dataclass")
    while at >= 0:
        start = at
        end = at + len("dataclass")
        while end < len(source) and source[end] == " ":
            end += 1
        if end < len(source) and source[end] not in "(),]}\n" and source[end:end + 3] != "if ":
            at = source.find("dataclass", at + 1)
            continue
        if start == 0 or not (source[start - 1].isalnum() or source[start - 1] == "_"):
            while start > 0 and (source[start - 1].isalnum() or source[start - 1] in "_."):
                start -= 1
            while start > 0 and source[start - 1] == " ":
                start -= 1
            if start > 0 and source[start - 1] in "=(,[" or source[max(0, start - 6):start] == "return":
                line = source.rfind("\n", 0, start) + 1
                if "import " not in source[line:start]:
                    return True
        at = source.find("dataclass", at + 1)
    return False


def _reads_field_types(statement, source: str) -> bool:
    """Whether the import binds ``dataclasses.fields``, whose result has the
    annotation of each field, or the module that a ``.fields(`` reads."""
    if isinstance(statement, _Import):
        for name, _alias in statement.names:
            if name == "dataclasses":
                return ".fields(" in source
        return False
    if not isinstance(statement, _ImportFrom) or statement.module != "dataclasses":
        return False
    for name, _alias in statement.names:
        if name == "fields" or name == "*":
            return True
    return False


def _parse_float_literal(text: str) -> float:
    return float(text.replace("_", ""))


@dataclass
class _Module:
    body: list
    # 0: no type parameter and no type statement; 1: some; 2: some, in a
    # source that can read annotations or __type_params__ (type_parameters.py).
    type_parameters: int = 0
    # Whether the source mentions a reader of annotations.
    reads_annotations: bool = False
    # Whether it has a template string (py_lift imports their constructors).
    template_strings: bool = False
    # Whether it names get_overloads or clear_overloads: then its functions
    # decorated with typing.overload are defined and registered.
    keeps_overloads: bool = False
    # Whether it names __lazy_modules__ (lazy_import_lowering).
    lazy_modules: bool = False
    # Names bound by assignment expressions in this scope, including ones
    # inside comprehensions. Signature-only consumers do not visit expressions.
    expression_bindings: tuple = ()


@dataclass
class _Pass:
    line: int


@dataclass
class _Return:
    value: "object | None"
    line: int
    ignores_result: bool = False


@dataclass
class _Expr:
    expr: object
    line: int


def _clean_leading_docstring(body: list) -> None:
    """Take the source's indentation out of the docstring that starts a body."""
    if not body or not isinstance(body[0], _Expr) or not isinstance(body[0].expr, _Str):
        return
    literal = body[0].expr
    try:
        text = "".join([part if raw else decode_escapes(part) for part, raw in literal.parts])
    except SyntaxError:
        return  # The lifter refuses the escape, with the position of the literal.
    cleaned = clean_docstring(text)
    if cleaned != text:
        literal.parts = ((cleaned, True),)


@dataclass
class _Num:
    text: str
    line: int
    is_int: bool
    # Source range, as CPython's ast gives it (lineno, col_offset,
    # end_lineno, end_col_offset: 0-based columns, the end exclusive);
    # col -1 when the parser did not record one. ``line`` keeps the
    # parser's own convention (some nodes take a later token's line).
    # Every expression node below has the same four fields.
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _ComplexNum:
    text: str
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Str:
    parts: tuple[tuple[str, bool], ...]
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Bytes:
    parts: tuple[tuple[str, bool], ...]
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Name:
    ident: str
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _BinOp:
    op: str
    lhs: object
    rhs: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Call:
    func: object
    args: list
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _If:
    cond: object
    body: list
    else_body: list
    line: int


@dataclass
class _FuncDef:
    name: str
    params: list
    body: list
    line: int
    decorators: list = None
    returns: object = None
    is_async: bool = False
    type_params: list = None
    expression_bindings: tuple = ()


@dataclass
class _TypeParam:
    name: str
    kind: str
    bound: object
    default_value: object
    line: int


@dataclass
class _TypeAlias:
    name: str
    type_params: list
    value: object
    line: int


@dataclass
class _Await:
    value: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Assign:
    target: object
    value: object
    annotation: "object | None"
    line: int
    has_value: bool = True
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _AugAssign:
    target: object
    op: str  # ``+=`` / ``-=`` / ...
    value: object
    line: int


@dataclass
class _While:
    cond: object
    body: list
    else_body: list
    line: int


@dataclass
class _For:
    target: object
    iter: object
    body: list
    else_body: list
    line: int
    is_async: bool = False


@dataclass
class _Break:
    line: int


@dataclass
class _Continue:
    line: int


@dataclass
class _Import:
    names: list  # list of (module, as_name)
    line: int
    is_lazy: bool = False  # ``lazy import`` (PEP 810)


@dataclass
class _ImportFrom:
    module: str
    names: list  # list of (attr, as_name)
    level: int
    line: int
    is_lazy: bool = False


@dataclass
class _ClassDef:
    name: str
    bases: list
    body: list
    decorators: list
    line: int
    type_params: list = None
    # A traceback shows the statement, from ``class`` to its last line.
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0
    expression_bindings: tuple = ()


@dataclass
class _Raise:
    exc: "object | None"
    cause: "object | None"
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Try:
    body: list
    handlers: list  # list of (exc_type, as_name, body)
    else_body: list
    finally_body: list
    line: int


@dataclass
class _Attr:
    obj: object
    name: str
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Subscript:
    obj: object
    idx: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Slice:
    lo: object
    hi: object
    step: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _List:
    elems: list
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Tuple:
    elems: list
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _UnaryOp:
    op: str
    operand: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _BoolOp:
    op: str  # "and" / "or" / "chain" (comparisons share their middle operands)
    values: list
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


def _extend_boolop(lhs, op: str, rhs, line: int) -> _BoolOp:
    if isinstance(lhs, _BoolOp) and lhs.op == op:
        values = list(lhs.values)
        values.append(rhs)
        return _BoolOp(op=op, values=values, line=line)
    return _BoolOp(op=op, values=[lhs, rhs], line=line)


@dataclass
class _Compare:
    op: str
    lhs: object
    rhs: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Bool:
    value: bool
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _None:
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Dict:
    keys: list
    values: list
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _DictCompElt:
    key: object
    value: object
    line: int


@dataclass
class _Set:
    elems: list
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Lambda:
    params: list  # same shape as _FuncDef.params
    body: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Del:
    targets: list
    line: int


@dataclass
class _Ternary:
    then_expr: object
    cond: object
    else_expr: object
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Comp:
    kind: str  # "list" / "set" / "dict" / "gen"
    elt: object  # _DictCompElt for dict comprehensions
    generators: list  # list of (target, iter, [ifs])
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Yield:
    value: "object | None"
    is_from: bool
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Starred:
    value: object
    is_kw: bool  # ``*x`` vs ``**x``
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _Global:
    names: list
    line: int


@dataclass
class _Nonlocal:
    names: list
    line: int


@dataclass
class _With:
    items: list  # Pairs of context and target (bare name, attribute or None).
    body: list
    line: int
    is_async: bool = False


@dataclass
class _Assert:
    test: object
    msg: "object | None"
    line: int


@dataclass
class _Pattern:
    """A pattern of a ``case``. ``kind`` tells which fields it uses:

    - "wildcard"; "capture": ``name``; "star": ``name``, "_" for ``*_``
    - "value" (compared with ==) and "singleton" (with ``is``): ``value``
    - "or": ``items``; "as": ``items[0]`` and ``name``
    - "sequence": ``items``, one of which can be a "star"
    - "mapping": ``keys``, ``items`` and ``name``, "" without ``**rest``
    - "class": ``value``, and ``items``: the positional patterns, then one
      for each attribute name in ``keys``
    """

    kind: str
    line: int
    value: "object | None" = None
    name: str = ""
    keys: "list | None" = None
    items: "list | None" = None


@dataclass
class _FStringText:
    text: str
    is_raw: bool
    line: int


@dataclass
class _FString:
    parts: list  # mix of _FStringText and embedded expr nodes
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _FStringFormat:
    expr: object
    conversion: "str | None"
    spec: object  # None, the text, or an _FString with fields or escapes
    line: int


@dataclass
class _TString:
    """A template string (PEP 750)."""

    parts: list  # mix of _FStringText and _TStringField
    line: int
    start_line: int = 0
    col: int = -1
    end_line: int = 0
    end_col: int = 0


@dataclass
class _TStringField:
    expr: object
    source: str  # the expression as written, without comments or a ``=``
    conversion: "str | None"
    spec: object  # as in _FStringFormat
    line: int


@dataclass
class _FStringExprParts:
    expr: str
    conversion: "str | None"
    spec: "str | None"


# The builtin types whose class pattern takes one positional pattern, for the
# subject itself. Their subclasses do so too, which the runtime decides.
_SELF_MATCHING_TYPES = (
    "bool", "bytearray", "bytes", "dict", "float", "frozendict", "frozenset",
    "int", "list", "set", "str", "tuple",
)


def _pattern_key_text(key: object) -> str:
    """The text of a literal mapping key, equal for equal keys, or "" when
    only the run time can compare it."""
    if isinstance(key, _Bool):
        return "1" if key.value else "0"
    if isinstance(key, _None):
        return "None"
    if isinstance(key, _Num) and key.is_int:
        return str(int(key.text, 0)) if key.text[:1] != "0" or len(key.text) > 1 else "0"
    if isinstance(key, _Str):
        return "'" + "".join([part[0] for part in key.parts]) + "'"
    if isinstance(key, _Bytes):
        return "b'" + "".join([part[0] for part in key.parts]) + "'"
    return ""


_COMPREHENSION_NOUNS = {
    "list": "list comprehension", "set": "set comprehension",
    "dict": "dict comprehension", "gen": "generator expression",
}


def _expression_noun(node) -> str:
    """What CPython calls an expression that cannot be a target. "" for a name
    that can be one."""
    if isinstance(node, _Name):
        if node.ident == "...":
            return "ellipsis"
        return "__debug__" if node.ident == "__debug__" else ""
    if isinstance(node, _Bool):
        return "True" if node.value else "False"
    if isinstance(node, _Comp):
        return _COMPREHENSION_NOUNS[node.kind]
    if isinstance(node, (_Num, _ComplexNum, _Str, _Bytes)):
        return "literal"
    for kind, noun in (
        (_None, "None"), (_Tuple, "tuple"), (_List, "list"), (_Starred, "starred"),
        (_Call, "function call"), (_Compare, "comparison"), (_Ternary, "conditional expression"),
        (_Lambda, "lambda"), (_Dict, "dict literal"), (_Set, "set display"),
        (_FString, "f-string expression"), (_TString, "t-string expression"),
        (_Await, "await expression"), (_Yield, "yield expression"),
        (_Assign, "named expression"),
    ):
        if isinstance(node, kind):
            return noun
    return "expression"


_COMPOUND_STATEMENTS = ("async", "class", "def", "for", "if", "try", "while", "with")


_NUMBER_KINDS = {"0x": "hexadecimal", "0o": "octal", "0b": "binary"}


def _number_error(text: str) -> str:
    """What is wrong with a number literal, or ""."""
    kind = text[:2].lower()
    digits = "0123456789"
    if kind in ("0x", "0o", "0b"):
        if kind == "0x":
            digits = "0123456789abcdefABCDEF"
        if len(text) == 2:
            return "invalid " + _NUMBER_KINDS[kind] + " literal"
    if "_" in text:
        for index in range(len(text)):
            if text[index] != "_":
                continue
            prefix = index == 2 and kind in ("0x", "0o", "0b")
            if (index + 1 == len(text) or text[index + 1] not in digits
                    or not prefix and text[index - 1] not in digits):
                return "invalid " + _NUMBER_KINDS.get(kind, "decimal") + " literal"
    if text[0] == "0" and len(text) > 1:
        for char in text:
            if char not in "0123456789_":
                return ""
        for char in text:
            if char not in "0_":
                return ("leading zeros in decimal integer literals are not permitted;"
                        " use an 0o prefix for octal integers")
    return ""


class Parser:
    """Hand-written recursive-descent parser over the py_lex token
    stream. Returns a narrow AST (the ``_*`` dataclasses above) that
    a companion lowering step (not yet written) will convert into
    :mod:`pcc.frontends.python.py_ast` nodes.
    """

    # Direct/public Parser use (including subclasses and manually supplied
    # token streams) keeps the original recursive-descent hook chain.
    _owned_binary_precedence = False

    def __init__(self, src: str, filename: str = "<input>") -> None:
        self._owned_binary_precedence = False
        self.filename = filename
        self.source = src
        self.type_parameters = False
        self.template_strings = False
        self._expression_bindings: list = []
        # Whether another module of the program reads this one's annotations.
        self.keeps_annotations = False
        lexer = Lexer(src, filename)
        self.tokens: list[Token] = Lexer.tokenize(lexer)
        self.token_start_lines: list[int] = lexer.token_start_lines
        self.token_end_lines: list[int] = lexer.token_end_lines
        self.token_end_cols: list[int] = lexer.token_end_cols
        self.ignored_return_lines: set[int] = lexer.ignored_return_lines
        # Expression nodes get source ranges unless this is cleared (an
        # f-string's embedded expression is parsed on its own).
        self._track_positions = True
        self.pos = 0
        self._match_counter = 0
        # The names in _SELF_MATCHING_TYPES that a parameter has taken.
        self._builtin_parameters: list = []
        self._with_counter = 0
        self._star_counter = 0
        self._unpack_counter = 0
        # Entered while parsing single-line suites produced by
        # ``_parse_block`` (for example ``if x: a(); b()``). In this
        # mode, semicolons stay available for the block parser to consume
        # so it can continue parsing subsequent statements on the same line.
        self._in_single_line_block = False
        # (message, line, column) once ``_refuse`` made an error.
        self.refusal = None

    # --------------------------------------------------- token helpers

    def _peek(self, off: int = 0) -> Token:
        t = self.tokens[min(self.pos + off, len(self.tokens) - 1)]
        if t is None:
            raise RuntimeError(
                f"lexer token table entry is None at pos={self.pos + off}"
            )
        if not hasattr(t, "kind"):
            raise RuntimeError(
                f"lexer token table entry missing kind at pos={self.pos + off}: "
                f"{type(t)}"
            )
        return t

    def _advance(self) -> Token:
        t = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return t

    def _accept(self, kind: str, text: str | None = None) -> Token | None:
        t_idx = self.pos
        if t_idx >= len(self.tokens):
            return None
        t = self.tokens[t_idx]
        if t.kind != kind:
            return None
        if text is not None and t.text != text:
            return None
        if text is not None and kind == TK_NAME and t.raw_text and t.raw_text != text:
            return None
        self._advance()
        return t

    def _expect(self, kind: str, text: str | None = None) -> Token:
        # Treat EOF as an implicit NEWLINE — files without a trailing
        # newline are common enough to tolerate.
        if kind == TK_NEWLINE:
            p = self._peek()
            if p.kind == TK_EOF:
                return p
            # ``a; b`` — semicolon is a soft statement terminator.
            if p.kind == TK_OP and p.text == ";":
                if self._in_single_line_block:
                    return p
                return self._advance()
        t = self._accept(kind, text)
        if t is None:
            got = self._peek()
            exp = text or kind
            raise ParseError(
                self.filename
                + ": expected "
                + exp
                + ", got "
                + got.kind
                + " "
                + got.text
            )
        return t

    def _skip_newlines(self) -> None:
        while self._accept(TK_NEWLINE) is not None:
            pass

    def _pos(self, node, start: int):
        """``node``, given the source range of the tokens from index
        ``start`` through the last one consumed. A node that has a range
        keeps it."""
        return self._pos_tokens(node, start, self.pos - 1)

    def _pos_tokens(self, node, start: int, last: int):
        if node.end_line != 0 or not self._track_positions:
            return node
        if start < 0 or last < start or last >= len(self.token_end_lines):
            return node
        node.start_line = self.token_start_lines[start]
        node.col = self.tokens[start].col - 1
        node.end_line = self.token_end_lines[last]
        node.end_col = self.token_end_cols[last] - 1
        return node

    # --------------------------------------------------- entry

    def parse_module(self) -> _Module:
        stmts: list = []
        stmt_index = 0
        debug_parse = _debug_parse_enabled()
        while self._peek().kind != TK_EOF:
            self._skip_newlines()
            if self._peek().kind == TK_EOF:
                break
            start_token = self._peek()
            if debug_parse:
                _debug_parse(
                    "stmt_start index="
                    + str(stmt_index)
                    + " "
                    + _token_debug_text(start_token)
                )
            try:
                stmt = self._parse_stmt()
            except Exception as ex:
                raise ParseError(
                    "stmt #"
                    + str(stmt_index)
                    + " failed at "
                    + _token_debug_text(start_token)
                    + ": "
                    + type(ex).__name__
                    + ": "
                    + str(ex)
                )
            if debug_parse:
                _debug_parse("stmt_done index=" + str(stmt_index))
            if isinstance(stmt, list):
                stmts.extend(stmt)
            else:
                stmts.append(stmt)
            stmt_index += 1
        _clean_leading_docstring(stmts)
        reads = self.keeps_annotations or reads_annotations(self.source)
        if not reads and "fields" in self.source:
            for stmt in stmts:
                if _reads_field_types(stmt, self.source):
                    reads = True
        level = 0
        if self.type_parameters:
            level = 2 if reads else 1
        overloads = "get_overloads" in self.source or "clear_overloads" in self.source
        return _Module(body=stmts, type_parameters=level, reads_annotations=reads,
                       template_strings=self.template_strings, keeps_overloads=overloads,
                       lazy_modules="__lazy_modules__" in self.source,
                       expression_bindings=tuple(self._expression_bindings))

    def _parse_scope_block(self):
        # Defaults, decorators and class bases have already been parsed in
        # the enclosing scope. Ordinary suites keep their enclosing owner.
        outer = self._expression_bindings
        self._expression_bindings = []
        try:
            body = self._parse_block()
            return body, tuple(self._expression_bindings)
        finally:
            self._expression_bindings = outer

    # --------------------------------------------------- statements

    def _parse_stmt(self):
        t = self._peek()
        if self._in_single_line_block and (
                t.kind == TK_KEYWORD and t.text in _COMPOUND_STATEMENTS or t.kind == TK_OP and t.text == "@"):
            raise ParseError(
                f"{self.filename}:{t.line}: a compound statement cannot follow ':' or ';' on its line")
        if t.kind == TK_KEYWORD:
            if t.text == "async":
                return self._parse_async_stmt()
            if t.text == "def":
                return self._parse_funcdef()
            if t.text == "return":
                return self._parse_return()
            if t.text == "if":
                return self._parse_if()
            if t.text == "pass":
                self._advance()
                self._expect(TK_NEWLINE)
                return _Pass(line=t.line)
            if t.text == "while":
                return self._parse_while()
            if t.text == "for":
                return self._parse_for()
            if t.text == "break":
                self._advance()
                self._expect(TK_NEWLINE)
                return _Break(line=t.line)
            if t.text == "continue":
                self._advance()
                self._expect(TK_NEWLINE)
                return _Continue(line=t.line)
            if t.text == "import":
                return self._parse_import()
            if t.text == "from":
                return self._parse_import_from()
            if t.text == "class":
                return self._parse_classdef(())
            if t.text == "raise":
                return self._parse_raise()
            if t.text == "try":
                return self._parse_try()
            if t.text == "del":
                return self._parse_del()
            if t.text == "global":
                return self._parse_global_or_nonlocal("global")
            if t.text == "nonlocal":
                return self._parse_global_or_nonlocal("nonlocal")
            if t.text == "with":
                return self._parse_with()
            if t.text == "assert":
                return self._parse_assert()
        if (t.kind == TK_NAME and t.text == "match"
                and not t.raw_text and self._looks_like_match_stmt()):
            return self._parse_match()
        if (t.kind == TK_NAME and t.text == "lazy" and not t.raw_text
                and self._peek(1).kind == TK_KEYWORD
                and self._peek(1).text in ("import", "from")):
            # ``lazy`` names nothing here: no expression goes on with either.
            self._advance()
            if self._peek().text == "import":
                statement = self._parse_import()
            else:
                statement = self._parse_import_from()
            statement.is_lazy = True
            return statement
        if t.kind == TK_OP and t.text == "@":
            # Decorator chain — followed by either ``def`` or ``class``.
            return self._parse_decorated()
        return self._parse_simple_stmt()

    def _looks_like_match_stmt(self) -> bool:
        """Return true only for soft-keyword ``match subject:``.

        ``match`` remains a legal identifier in Python. The lexer keeps
        it as ``NAME`` already, so the parser must only enter pattern
        matching when a statement-level colon terminates the subject.
        """
        depth = 0
        i = 1
        saw_subject_token = False
        assignment_ops = (
            "=",
            "+=",
            "-=",
            "*=",
            "/=",
            "//=",
            "%=",
            "**=",
            "&=",
            "|=",
            "^=",
            "@=",
            "<<=",
            ">>=",
        )
        while True:
            tok = self._peek(i)
            if tok.kind in (TK_NEWLINE, TK_EOF, TK_INDENT, TK_DEDENT):
                return False
            if tok.kind == TK_OP:
                if tok.text in ("(", "[", "{"):
                    depth += 1
                elif tok.text in (")", "]", "}"):
                    if depth > 0:
                        depth -= 1
                elif depth == 0:
                    if tok.text in assignment_ops or tok.text == ";":
                        return False
                    if tok.text == ":":
                        # ``match[x]: int = 3`` goes on after the colon.
                        return saw_subject_token and self._peek(i + 1).kind == TK_NEWLINE
            saw_subject_token = True
            i += 1

    def _refuse(self, line: int, message: str, node=None) -> ParseError:
        """The error for source that CPython's grammar or compiler refuses with
        ``message``. ``refusal`` keeps it for ``compile()``, apart from the
        context that enclosing statements add to the text."""
        col = 0
        if node is not None and node.start_line:
            line = node.start_line
            col = node.col
        self.refusal = (message, line, col)
        return ParseError(f"{self.filename}:{line}: {message}")

    def _mark_parameter_kinds(self, params: list, line: int) -> None:
        """Give each parameter its kind from the separators around it.

        Parameters are parsed one by one, so a name after ``*`` or ``*args`` and a
        name before ``/`` still carry the ordinary ``pos`` marker here. The
        separators stay in the list, as entries with an empty name.
        """
        if not params:
            return
        names: set[str] = set()
        kw_only_mode = False
        default_seen = False
        for param_index in range(len(params)):
            param = params[param_index]
            param_kind = param[0]
            name = param[1]
            if param_index and params[param_index - 1][0] == "**kwargs":
                raise self._refuse(line, "parameters cannot follow var-keyword parameter")
            if param_kind in ("kwonly-sep", "*args"):
                if kw_only_mode:
                    raise self._refuse(line, "* may appear only once")
                if param_kind == "kwonly-sep" and (
                        param_index + 1 == len(params) or params[param_index + 1][0] != "pos"):
                    raise self._refuse(line, "named parameters must follow bare *")
            if param_kind == "pos" and not kw_only_mode:
                if param[3] is not None:
                    default_seen = True
                elif default_seen:
                    raise self._refuse(line, "parameter without a default follows parameter with a default")
            if name:
                if name in names:
                    raise self._refuse(line, f"duplicate parameter '{name}' in function definition")
                names.add(name)
            if param_kind == "pos-only-sep":
                if not param_index:
                    raise self._refuse(line, "at least one parameter must precede /")
                for previous_index in range(param_index):
                    previous = params[previous_index]
                    if previous[0] != "pos":
                        raise self._refuse(line, "/ must be ahead of *" if kw_only_mode else "/ may appear only once")
                    params[previous_index] = (
                        "pos_only",
                        previous[1],
                        previous[2],
                        previous[3],
                    )
                continue
            if param_kind == "kwonly-sep":
                kw_only_mode = True
                continue
            if param_kind == "*args":
                kw_only_mode = True
                continue
            if param_kind == "pos" and kw_only_mode:
                params[param_index] = (
                    "kw_only",
                    param[1],
                    param[2],
                    param[3],
                )

    def _check_arguments(self, args: list, line: int, call=None) -> None:
        """Refuse an argument order or a repeated keyword that no call takes."""
        names: set[str] = set()
        unpacked_mapping = False
        for arg in args:
            if isinstance(arg, tuple):
                name = arg[1]
                if name in names:
                    raise self._refuse(line, "keyword argument repeated: " + name, call)
                names.add(name)
            elif isinstance(arg, _Starred):
                if arg.is_kw:
                    unpacked_mapping = True
                elif unpacked_mapping:
                    raise self._refuse(
                        line, "iterable argument unpacking follows keyword argument unpacking", arg)
            elif unpacked_mapping:
                raise self._refuse(
                    line, "positional argument follows keyword argument unpacking", call)
            elif names:
                raise self._refuse(line, "positional argument follows keyword argument", call)

    def _require_target(self, node, line: int, action: str = "assign to", suggest: bool = False) -> None:
        """Refuse what ``action`` ("assign to" or "delete") cannot apply to.
        ``suggest`` is for a target of ``=``."""
        if isinstance(node, (_Tuple, _List)):
            starred = 0
            for elem in node.elems:
                target = elem
                if isinstance(elem, _Starred) and action != "delete":
                    starred += 1
                    target = elem.value
                self._require_target(target, line, action)
            if starred > 1:
                raise self._refuse(line, "multiple starred expressions in assignment", node)
            return
        if isinstance(node, (_Attr, _Subscript)):
            return
        noun = _expression_noun(node)
        if not noun:
            return
        if noun == "starred" and action != "delete":
            raise self._refuse(line, "starred assignment target must be in a list or tuple", node)
        message = "cannot " + action + " " + noun
        if suggest and noun not in (
                "None", "True", "False", "__debug__", "comparison", "conditional expression", "lambda"):
            message += " here. Maybe you meant '==' instead of '='?"
        raise self._refuse(line, message, node)

    def _require_single_target(self, node, line: int, annotated: bool) -> None:
        """Refuse what an annotation or an augmented assignment cannot take."""
        if isinstance(node, (_Attr, _Subscript)):
            return
        noun = _expression_noun(node)
        if noun == "__debug__":
            raise self._refuse(line, "cannot assign to __debug__", node)
        if not noun:
            return
        if not annotated:
            raise self._refuse(
                line, "'" + noun + "' is an illegal expression for augmented assignment", node)
        if noun in ("tuple", "list"):
            raise self._refuse(
                line, "only single target (not " + noun + ") can be annotated", node)
        raise self._refuse(line, "illegal target for annotation", node)

    def _parse_star_expressions(self, line: int):
        """``a``, or the tuple ``a, *b``: the value of a statement."""
        start = self.pos
        value = self._parse_list_item()
        if not self._at_op(","):
            if isinstance(value, _Starred):
                raise self._refuse(line, "can't use starred expression here")
            return value
        elems = [value]
        while self._accept(TK_OP, ","):
            after = self._peek()
            if after.kind == TK_NEWLINE or after.kind == TK_OP and after.text in ("=", ";"):
                break
            elems.append(self._parse_list_item())
        return self._pos(_Tuple(elems=elems, line=line), start)

    def _parse_del(self) -> _Del:
        kw = self._expect(TK_KEYWORD, "del")
        targets = [self._parse_expr()]
        while self._accept(TK_OP, ",") and not self._at_statement_end():
            targets.append(self._parse_expr())
        for target in targets:
            self._require_target(target, kw.line, "delete")
        self._expect(TK_NEWLINE)
        return _Del(targets=targets, line=kw.line)

    def _parse_global_or_nonlocal(self, which: str):
        kw = self._advance()
        first = self._expect(TK_NAME)
        names = [first.text]
        while self._accept(TK_OP, ","):
            tok = self._expect(TK_NAME)
            names.append(tok.text)
        self._expect(TK_NEWLINE)
        if which == "global":
            return _Global(names=names, line=kw.line)
        return _Nonlocal(names=names, line=kw.line)

    def _parse_with(
        self, *, is_async: bool = False, line_override: int | None = None
    ) -> _With:
        kw = self._expect(TK_KEYWORD, "with")
        items = self._parse_grouped_with_items()
        if not items:
            items = [self._parse_with_item()]
            while self._accept(TK_OP, ","):
                items.append(self._parse_with_item())
        self._expect(TK_OP, ":")
        body = self._parse_block()
        line = kw.line
        if line_override is not None:
            line = line_override
        return self._with_statement(items, body, line, is_async)

    def _parse_grouped_with_items(self) -> list:
        """The items of ``with (a as b, c):``. Empty, and nothing is read, when
        the parentheses belong to an expression, as in ``with (a).b as c:``,
        ``with (*a, b):``, ``with (a := b, c):`` and ``with (a for a in b):``."""
        if not self._parentheses_enclose_header():
            return []
        start = self.pos
        self._advance()
        items: list = []
        while not (self._peek().kind == TK_OP and self._peek().text == "*"
                   or self._peek(1).kind == TK_OP and self._peek(1).text == ":="):
            items.append(self._parse_with_item())
            more = self._accept(TK_OP, ",") is not None
            if self._accept(TK_OP, ")"):
                return items
            if not more:
                break
        self.pos = start
        return []

    def _parentheses_enclose_header(self) -> bool:
        """Whether a ``(`` starts here whose ``)`` ends the statement's header."""
        if self._peek().kind != TK_OP or self._peek().text != "(":
            return False
        depth = 0
        index = self.pos
        while index < len(self.tokens):
            token = self.tokens[index]
            index += 1
            if token.kind != TK_OP:
                continue
            if token.text == "(" or token.text == "[" or token.text == "{":
                depth += 1
            elif token.text == ")" or token.text == "]" or token.text == "}":
                depth -= 1
                if depth == 0:
                    break
        if index >= len(self.tokens):
            return False
        return self.tokens[index].kind == TK_OP and self.tokens[index].text == ":"

    def _with_statement(self, items: list, body: list, line: int, is_async: bool) -> _With:
        """The statement for ``items`` around ``body``.

        ``with a as (x, y), b:`` stores x and y inside a's block, before b is
        entered. So a tuple, list or subscript target becomes an assignment
        that starts the block, and the items after it a statement of their own.
        """
        index = 0
        while index < len(items):
            context, target = items[index]
            if isinstance(target, (_Tuple, _List, _Subscript)):
                temp = f"__pcc_with_{self._with_counter}"
                self._with_counter += 1
                assign = _Assign(target=target, value=_Name(temp, line), annotation=None, line=line)
                # Nothing keeps the value when the assignment fails either.
                store = [_Try(
                    body=[assign], handlers=[], else_body=[],
                    finally_body=[_Del(targets=[_Name(temp, line)], line=line)], line=line,
                )]
                rest = items[index + 1:]
                if rest:
                    body = [self._with_statement(rest, body, line, is_async)]
                return _With(
                    items=items[:index] + [(context, temp)],
                    body=store + body,
                    line=line,
                    is_async=is_async,
                )
            index += 1
        return _With(
            items=items,
            body=body,
            line=line,
            is_async=is_async,
        )

    def _parse_with_item(self) -> tuple:
        ctx = self._parse_expr()
        as_name = None
        if self._accept(TK_KEYWORD, "as"):
            as_name = self._parse_with_target()
        return (ctx, as_name)

    def _parse_with_target(self):
        # A comma separates context managers, never unparenthesized targets.
        t = self._peek()
        if t.kind != TK_NAME and not (t.kind == TK_OP and t.text in ("(", "[")):
            raise ParseError(f"{self.filename}: unsupported with target")
        target = self._parse_for_target_atom()
        if isinstance(target, _Name):
            return target.ident
        return target

    def _parse_assert(self) -> _Assert:
        kw = self._expect(TK_KEYWORD, "assert")
        test = self._parse_expr()
        msg = None
        if self._accept(TK_OP, ","):
            msg = self._parse_expr()
        self._expect(TK_NEWLINE)
        return _Assert(test=test, msg=msg, line=kw.line)

    # ------------------------------------------------ match statement

    def _parse_match(self) -> list:
        """``match`` as an assignment of its subject and a chain of ``if``.

        A case's condition is one expression, so a pattern or a guard that
        fails falls through to the next case. It asks the runtime
        (py_match_runtime.py) through calls of ``__pcc_match_...__`` names,
        which the program cannot rebind.
        """
        kw = self._expect(TK_NAME, "match")
        subject = self._parse_list_item()
        if self._peek().kind == TK_OP and self._peek().text == ",":
            elems = [subject]
            while self._accept(TK_OP, ","):
                if self._peek().kind == TK_OP and self._peek().text == ":":
                    break
                elems.append(self._parse_list_item())
            subject = _Tuple(elems, kw.line)
        elif isinstance(subject, _Starred):
            raise ParseError(f"{self.filename}:{kw.line}: invalid syntax")
        self._expect(TK_OP, ":")
        self._expect(TK_NEWLINE)
        self._skip_newlines()
        self._expect(TK_INDENT)

        subject_name = self._match_temporary(kw.line)
        cases: list = []
        always = ""
        while self._peek().kind != TK_DEDENT:
            self._skip_newlines()
            if self._peek().kind == TK_DEDENT:
                break
            case_tok = self._expect(TK_NAME, "case")
            if always:
                self._refuse_unreachable_patterns(always, case_tok.line)
            pattern = self._parse_patterns()
            self._check_pattern_names(pattern, [])
            guard = None
            if self._accept(TK_KEYWORD, "if"):
                guard = self._parse_expr()
            else:
                always = self._pattern_that_always_matches(pattern)
            self._expect(TK_OP, ":")
            body = self._parse_block()
            cases.append((pattern, guard, body, case_tok.line))
        self._expect(TK_DEDENT)
        if not cases:
            raise ParseError(f"{self.filename}:{kw.line}: expected at least one case")

        chain: list = []
        i = len(cases) - 1
        while i >= 0:
            pattern, guard, body, line = cases[i]
            conds: list = []
            captures: list = []
            self._lower_pattern(subject_name, pattern, conds, captures)
            if guard is None:
                body = [
                    _Assign(target=_Name(name, line), value=value, annotation=None, line=line)
                    for name, value in captures
                ] + body
            else:
                # The guard sees the names, which stay bound when it fails.
                for name, value in captures:
                    conds.append(self._match_bind(name, value, line))
                conds.append(guard)
            if conds:
                chain = [_If(cond=self._match_all(conds, line), body=body, else_body=chain, line=line)]
            else:
                chain = body
            i -= 1
        return [
            _Assign(
                target=subject_name,
                value=subject,
                annotation=None,
                line=kw.line,
            )
        ] + chain

    def _match_temporary(self, line: int) -> _Name:
        temp = f"__pcc_match_{self._match_counter}"
        self._match_counter += 1
        return _Name(temp, line)

    def _refuse_unreachable_patterns(self, name: str, line: int) -> None:
        what = "wildcard" if name == "_" else f"name capture '{name}'"
        raise ParseError(f"{self.filename}:{line}: {what} makes remaining patterns unreachable")

    def _pattern_that_always_matches(self, pattern: _Pattern) -> str:
        """The name whose pattern matches every subject ("_" for the
        wildcard), or ""."""
        while pattern.kind == "as":
            pattern = pattern.items[0]
        if pattern.kind == "wildcard":
            return "_"
        if pattern.kind == "capture":
            return pattern.name
        if pattern.kind == "or":
            return self._pattern_that_always_matches(pattern.items[len(pattern.items) - 1])
        return ""

    def _check_pattern_names(self, pattern: _Pattern, names: list) -> None:
        """Add the names ``pattern`` binds to ``names``."""
        kind = pattern.kind
        if kind == "or":
            first: list = []
            count = len(pattern.items)
            for index in range(count):
                item = pattern.items[index]
                if index + 1 < count:
                    always = self._pattern_that_always_matches(item)
                    if always:
                        self._refuse_unreachable_patterns(always, item.line)
                bound: list = []
                self._check_pattern_names(item, bound)
                if index == 0:
                    first = bound
                elif sorted(bound) != sorted(first):
                    raise ParseError(
                        f"{self.filename}:{item.line}: alternative patterns bind different names")
            for name in first:
                self._bind_pattern_name(name, names, pattern.line)
            return
        if pattern.items:
            for item in pattern.items:
                self._check_pattern_names(item, names)
        if pattern.name and pattern.name != "_":
            self._bind_pattern_name(pattern.name, names, pattern.line)

    def _bind_pattern_name(self, name: str, names: list, line: int) -> None:
        if name in names:
            raise ParseError(
                f"{self.filename}:{line}: multiple assignments to name '{name}' in pattern")
        names.append(name)

    # patterns       -> star_pattern ',' ... | pattern
    # star_pattern   -> '*' NAME | pattern
    # pattern        -> closed ('|' closed)* ['as' NAME]
    # closed         -> literal | NAME | NAME ('.' NAME)+ | class '(' ... ')'
    #                   | '(' ... ')' | '[' ... ']' | '{' ... '}'

    def _at_op(self, text: str) -> bool:
        token = self._peek()
        return token.kind == TK_OP and token.text == text

    def _at_statement_end(self) -> bool:
        token = self._peek()
        return token.kind in (TK_NEWLINE, TK_EOF) or token.kind == TK_OP and token.text == ";"

    def _pattern_error(self, message: str = "invalid syntax") -> ParseError:
        return ParseError(f"{self.filename}:{self._peek().line}: {message}")

    def _parse_patterns(self) -> _Pattern:
        line = self._peek().line
        first = self._parse_star_pattern()
        if not self._at_op(","):
            if first.kind == "star":
                raise self._pattern_error()
            return first
        items = [first]
        while self._accept(TK_OP, ","):
            token = self._peek()
            if self._at_op(":") or (token.kind == TK_KEYWORD and token.text == "if"):
                break
            items.append(self._parse_star_pattern())
        return self._sequence_pattern(items, line)

    def _sequence_pattern(self, items: list, line: int) -> _Pattern:
        stars = 0
        for item in items:
            if item.kind == "star":
                stars += 1
        if stars > 1:
            raise ParseError(
                f"{self.filename}:{line}: multiple starred names in sequence pattern")
        return _Pattern("sequence", line, items=items)

    def _parse_star_pattern(self) -> _Pattern:
        line = self._peek().line
        if self._accept(TK_OP, "*"):
            return _Pattern("star", line, name=self._expect(TK_NAME).text)
        return self._parse_pattern()

    def _parse_pattern(self) -> _Pattern:
        line = self._peek().line
        pattern = self._parse_closed_pattern()
        if self._at_op("|"):
            items = [pattern]
            while self._accept(TK_OP, "|"):
                items.append(self._parse_closed_pattern())
            pattern = _Pattern("or", line, items=items)
        if self._accept(TK_KEYWORD, "as"):
            target = self._peek()
            if target.kind != TK_NAME:
                raise self._pattern_error("invalid pattern target")
            if target.text == "_":
                raise self._pattern_error("cannot use '_' as a target")
            self._advance()
            if self._at_op("."):
                raise self._pattern_error("cannot use attribute as pattern target")
            pattern = _Pattern("as", line, name=target.text, items=[pattern])
        return pattern

    def _parse_closed_pattern(self) -> _Pattern:
        token = self._peek()
        line = token.line
        if token.kind == TK_OP:
            if token.text == "(":
                return self._parse_group_pattern()
            if token.text == "[":
                self._advance()
                return self._sequence_pattern(self._parse_pattern_items("]"), line)
            if token.text == "{":
                return self._parse_mapping_pattern()
        if token.kind != TK_NAME:
            return self._parse_literal_pattern()
        after = self._peek(1)
        if not (after.kind == TK_OP and after.text in (".", "(")):
            self._advance()
            if token.text == "_":
                return _Pattern("wildcard", line)
            return _Pattern("capture", line, name=token.text)
        value = self._parse_pattern_name()
        if self._at_op("("):
            return self._parse_class_pattern(value, line)
        return _Pattern("value", line, value=value)

    def _parse_pattern_name(self):
        """``NAME ('.' NAME)*``."""
        start = self.pos
        token = self._expect(TK_NAME)
        value = self._pos(_Name(token.text, token.line), start)
        while self._accept(TK_OP, "."):
            name = self._expect(TK_NAME)
            value = self._pos(_Attr(obj=value, name=name.text, line=name.line), start)
        return value

    def _parse_literal_pattern(self) -> _Pattern:
        token = self._peek()
        line = token.line
        if token.kind == TK_KEYWORD and token.text in ("None", "True", "False"):
            return _Pattern("singleton", line, value=self._parse_atom())
        if token.kind == TK_STRING:
            value = self._parse_atom()
            if not isinstance(value, (_Str, _Bytes)):
                raise ParseError(
                    f"{self.filename}:{line}: patterns may only match literals and attribute lookups")
            return _Pattern("value", line, value=value)
        start = self.pos
        value = self._parse_signed_number()
        if self._at_op("+") or self._at_op("-"):
            operator = self._advance()
            if isinstance(value, _ComplexNum):
                raise self._pattern_error("real number required in complex literal")
            if self._peek().kind != TK_NUMBER:
                raise self._pattern_error()
            imaginary = self._parse_atom()
            if not isinstance(imaginary, _ComplexNum):
                raise self._pattern_error("imaginary number required in complex literal")
            value = self._pos(
                _BinOp(op=operator.text, lhs=value, rhs=imaginary, line=line), start)
        return _Pattern("value", line, value=value)

    def _parse_signed_number(self):
        start = self.pos
        sign = ""
        if self._at_op("-") or self._at_op("+"):
            sign = self._advance().text
        token = self._peek()
        if token.kind != TK_NUMBER:
            raise self._pattern_error()
        number = self._parse_atom()
        if not sign:
            return number
        return self._pos(_UnaryOp(op=sign, operand=number, line=token.line), start)

    def _parse_pattern_items(self, closing: str) -> list:
        """The patterns up to ``closing``, which is consumed."""
        items: list = []
        while not self._at_op(closing):
            items.append(self._parse_star_pattern())
            if not self._accept(TK_OP, ","):
                break
        self._expect(TK_OP, closing)
        return items

    def _parse_group_pattern(self) -> _Pattern:
        line = self._expect(TK_OP, "(").line
        if self._accept(TK_OP, ")"):
            return _Pattern("sequence", line, items=[])
        first = self._parse_star_pattern()
        if self._accept(TK_OP, ","):
            return self._sequence_pattern([first] + self._parse_pattern_items(")"), line)
        if first.kind == "star":
            raise self._pattern_error()
        self._expect(TK_OP, ")")
        return first

    def _parse_mapping_pattern(self) -> _Pattern:
        line = self._expect(TK_OP, "{").line
        keys: list = []
        items: list = []
        rest = ""
        while not self._at_op("}"):
            if rest:
                raise self._pattern_error(
                    "double star pattern must be the last (right-most) subpattern in the mapping pattern")
            if self._accept(TK_OP, "**"):
                rest = self._expect(TK_NAME).text
                if rest == "_":
                    raise self._pattern_error()
            else:
                token = self._peek()
                if token.kind == TK_NAME:
                    key = self._parse_pattern_name()
                    if isinstance(key, _Name):
                        raise self._pattern_error()
                else:
                    key = self._parse_literal_pattern().value
                    self._refuse_repeated_key(keys, key, token.line)
                self._expect(TK_OP, ":")
                keys.append(key)
                items.append(self._parse_pattern())
            if not self._accept(TK_OP, ","):
                break
        self._expect(TK_OP, "}")
        return _Pattern("mapping", line, name=rest, keys=keys, items=items)

    def _refuse_repeated_key(self, keys: list, key: object, line: int) -> None:
        text = _pattern_key_text(key)
        if not text:
            return
        for known in keys:
            if _pattern_key_text(known) == text:
                shown = text
                if isinstance(key, _Bool):
                    shown = str(key.value)
                raise ParseError(
                    f"{self.filename}:{line}: mapping pattern checks duplicate key ({shown})")

    def _parse_class_pattern(self, cls: object, line: int) -> _Pattern:
        self._expect(TK_OP, "(")
        names: list = []
        items: list = []
        while not self._at_op(")"):
            token = self._peek()
            after = self._peek(1)
            if token.kind == TK_NAME and after.kind == TK_OP and after.text == "=":
                if token.text in names:
                    raise self._pattern_error(
                        f"attribute name repeated in class pattern: {token.text}")
                names.append(token.text)
                self._advance()
                self._advance()
            elif names:
                raise self._pattern_error("positional patterns follow keyword patterns")
            items.append(self._parse_pattern())
            if not self._accept(TK_OP, ","):
                break
        self._expect(TK_OP, ")")
        return _Pattern("class", line, value=cls, keys=names, items=items)

    def _match_call(self, name: str, args: list, line: int) -> _Call:
        return _Call(func=_Name(f"__pcc_match_{name}__", line), args=args, line=line)

    def _match_all(self, conds: list, line: int):
        if len(conds) == 1:
            return conds[0]
        return _BoolOp(op="and", values=conds, line=line)

    def _match_store(self, name: str, value: object, line: int) -> _Assign:
        """``name := value``."""
        self._expression_bindings.append(name)
        return _Assign(target=_Name(name, line), value=value, annotation="walrus", line=line)

    def _match_bind(self, name: str, value: object, line: int) -> _BoolOp:
        """A condition that binds ``name`` and holds."""
        stored = _Compare(op="is", lhs=self._match_store(name, value, line), rhs=_None(line), line=line)
        return _BoolOp(op="or", values=[stored, _Bool(True, line)], line=line)

    def _match_parts(self, call: _Call, conds: list, line: int) -> _Name:
        """Keep the tuple that ``call`` returns, or fail when it is None."""
        parts = self._match_temporary(line)
        conds.append(_Compare(
            op="is not", lhs=self._match_store(parts.ident, call, line), rhs=_None(line), line=line))
        return parts

    def _lower_pattern_item(self, value: object, pattern: _Pattern, conds: list, captures: list) -> None:
        """Match ``pattern`` against ``value``, an expression that gives the
        same object each time but is kept when it is used more than once."""
        if pattern.kind not in ("wildcard", "capture", "value", "singleton"):
            kept = self._match_temporary(pattern.line)
            conds.append(self._match_bind(kept.ident, value, pattern.line))
            value = kept
        self._lower_pattern(value, pattern, conds, captures)

    def _lower_pattern(self, subject: object, pattern: _Pattern, conds: list, captures: list) -> None:
        """Add to ``conds`` what must hold for ``pattern`` to match
        ``subject``, and to ``captures`` the names it then binds."""
        kind = pattern.kind
        line = pattern.line
        if kind == "wildcard":
            return
        if kind == "capture":
            captures.append((pattern.name, subject))
        elif kind == "value":
            conds.append(_Compare(op="==", lhs=subject, rhs=pattern.value, line=line))
        elif kind == "singleton":
            conds.append(_Compare(op="is", lhs=subject, rhs=pattern.value, line=line))
        elif kind == "as":
            self._lower_pattern(subject, pattern.items[0], conds, captures)
            captures.append((pattern.name, subject))
        elif kind == "or":
            self._lower_or_pattern(subject, pattern, conds, captures)
        elif kind == "sequence":
            self._lower_sequence_pattern(subject, pattern, conds, captures)
        elif kind == "mapping":
            self._lower_mapping_pattern(subject, pattern, conds, captures)
        else:
            self._lower_class_pattern(subject, pattern, conds, captures)

    def _lower_or_pattern(self, subject: object, pattern: _Pattern, conds: list, captures: list) -> None:
        line = pattern.line
        names: list = []
        kept: list = []
        choices: list = []
        for item in pattern.items:
            item_conds: list = []
            item_captures: list = []
            self._lower_pattern(subject, item, item_conds, item_captures)
            for name, value in item_captures:
                if name not in names:
                    names.append(name)
                    kept.append(self._match_temporary(line))
                item_conds.append(self._match_bind(kept[names.index(name)].ident, value, line))
            choices.append(self._match_all(item_conds, line) if item_conds else _Bool(True, line))
        conds.append(_BoolOp(op="or", values=choices, line=line))
        for index in range(len(names)):
            captures.append((names[index], kept[index]))

    def _lower_sequence_pattern(self, subject: object, pattern: _Pattern, conds: list, captures: list) -> None:
        """Reference 8.6.4.7: a sequence of the right length, whose items
        match. str, bytes and bytearray are no sequences here."""
        line = pattern.line
        items = pattern.items
        star = -1
        for index in range(len(items)):
            if items[index].kind == "star":
                star = index
        count = len(items) if star < 0 else len(items) - 1
        conds.append(self._match_call(
            "sequence", [subject, _Num(str(count), line, True), _Bool(star >= 0, line)], line))
        parts = subject
        if star >= 0:
            needed = items[star].name != "_"
            for index in range(star + 1, len(items)):
                if items[index].kind != "wildcard":
                    needed = True
            if needed:
                parts = self._match_parts(self._match_call(
                    "unpack",
                    [subject, _Num(str(star), line, True), _Num(str(count - star), line, True)],
                    line), conds, line)
        for index in range(len(items)):
            item = items[index]
            if item.kind == "star" and item.name == "_":
                continue
            value = _Subscript(obj=parts, idx=_Num(str(index), line, True), line=line)
            if item.kind == "star":
                captures.append((item.name, value))
            elif item.kind != "wildcard":
                self._lower_pattern_item(value, item, conds, captures)

    def _lower_mapping_pattern(self, subject: object, pattern: _Pattern, conds: list, captures: list) -> None:
        line = pattern.line
        conds.append(self._match_call(
            "mapping", [subject, _Num(str(len(pattern.keys)), line, True)], line))
        keys = _Tuple(pattern.keys, line)
        if pattern.keys:
            parts = self._match_parts(self._match_call("keys", [subject, keys], line), conds, line)
            for index in range(len(pattern.items)):
                self._lower_pattern_item(
                    _Subscript(obj=parts, idx=_Num(str(index), line, True), line=line),
                    pattern.items[index], conds, captures)
        if pattern.name:
            captures.append((pattern.name, self._match_call("rest", [subject, keys], line)))

    def _lower_class_pattern(self, subject: object, pattern: _Pattern, conds: list, captures: list) -> None:
        """Reference 8.6.4.9. The runtime reads ``__match_args__`` and the
        attributes. int, str and the other builtin types that match
        themselves take one positional pattern, for the subject."""
        line = pattern.line
        cls = pattern.value
        items = pattern.items
        names = pattern.keys
        itself = (
            isinstance(cls, _Name)
            and cls.ident in _SELF_MATCHING_TYPES
            and len(items) - len(names) <= 1
            and not self._module_rebinds(cls.ident)
        )
        if not itself:
            conds.append(self._match_call("type", [cls], line))
        conds.append(self._match_call("isinstance", [subject, cls], line))
        if itself and len(items) == 1 and not names:
            self._lower_pattern(subject, items[0], conds, captures)
            return
        if not items:
            return
        wanted: list = [_Num(str(len(items) - len(names)), line, True)]
        for name in names:
            wanted.append(_Str(parts=((name, False),), line=line))
        parts = self._match_parts(
            self._match_call("class", [subject, cls, _Tuple(wanted, line)], line), conds, line)
        for index in range(len(items)):
            self._lower_pattern_item(
                _Subscript(obj=parts, idx=_Num(str(index), line, True), line=line),
                items[index], conds, captures)

    def _note_builtin_parameters(self, params: list) -> None:
        for param in params:
            if param[1] in _SELF_MATCHING_TYPES:
                self._builtin_parameters.append(param[1])

    def _module_rebinds(self, ident: str) -> bool:
        """Whether the module may bind ``ident`` itself: ``class set``,
        ``def f(set)``, ``import x as set``, ``set = ...``."""
        if ident in self._builtin_parameters:
            return True
        count = len(self.tokens)
        for index in range(1, count - 1):
            token = self.tokens[index]
            if token.kind == TK_OP and token.text == "*" and self.tokens[index - 1].text == "import":
                return True
            if token.kind != TK_NAME or token.text != ident:
                continue
            before = self.tokens[index - 1]
            after = self.tokens[index + 1]
            if before.kind == TK_KEYWORD and before.text in ("class", "def", "import", "as", "for", "global"):
                return True
            if after.kind != TK_OP:
                continue
            if after.text in ("=", ":=", ":"):
                return True
            if after.text == "," and before.kind in (TK_NEWLINE, TK_INDENT, TK_DEDENT):
                return True
        return False

    def _parse_simple_stmt(self):
        """Expression statement OR ``name (: ann)? = value`` assign OR
        ``target op= value`` augmented assign. Also handles tuple
        unpacking on the LHS: ``a, b = pair``."""
        first = self._peek()
        if (first.kind == TK_NAME and first.text == "type" and not first.raw_text
                and self._peek(1).kind == TK_NAME
                and self._peek(2).kind == TK_OP and self._peek(2).text in ("[", "=")):
            return self._parse_type_alias()
        start = self.pos
        if self._peek().kind == TK_OP and self._peek().text == "*":
            lhs = self._parse_list_item()
        else:
            lhs = self._parse_expr()
        # Tuple LHS: ``a, b = ...`` — fold the comma list into a _Tuple
        # so the assign target is a single node.
        if self._peek().kind == TK_OP and self._peek().text == ",":
            elems = [lhs]
            while self._accept(TK_OP, ","):
                p = self._peek()
                if p.kind == TK_NEWLINE:
                    break
                if p.kind == TK_OP and p.text in ("=", ":", ";"):
                    break
                elems.append(self._parse_list_item())
            line = self._peek().line
            lhs = self._pos(_Tuple(elems=elems, line=line), start)
        t = self._peek()
        if t.kind == TK_OP and t.text == ":":
            # Annotation. Consume ``: type`` and optional ``= value``.
            self._advance()
            self._require_single_target(lhs, t.line, True)
            ann_node = self._parse_expr()
            has_value = False
            if self._accept(TK_OP, "="):
                value = self._parse_star_expressions(t.line)
                has_value = True
            else:
                value = _None(line=t.line)
            self._expect(TK_NEWLINE)
            return _Assign(
                target=lhs,
                value=value,
                annotation=ann_node,
                line=t.line,
                has_value=has_value,
            )
        if t.kind == TK_OP and t.text == "=":
            self._advance()
            self._require_target(lhs, t.line, "assign to", True)
            value = self._parse_star_expressions(t.line)
            last = value
            # Chained assignment ``a = b = c`` is parsed as repeated
            # ``= rhs`` — fold extras into nested assigns.
            while self._peek().kind == TK_OP and self._peek().text == "=":
                self._advance()
                self._require_target(last, t.line)
                nxt = self._parse_star_expressions(t.line)
                last = nxt
                # Rewrite ``a = b = c`` as ``a = (b := c)`` — model
                # with a nested _Assign on the RHS.
                value = _Assign(
                    target=value,
                    value=nxt,
                    annotation=None,
                    line=t.line,
                )
            self._expect(TK_NEWLINE)
            return _Assign(target=lhs, value=value, annotation=None, line=t.line)
        if t.kind == TK_OP and t.text in (
            "+=",
            "-=",
            "*=",
            "/=",
            "//=",
            "%=",
            "**=",
            "&=",
            "|=",
            "^=",
            "@=",
            "<<=",
            ">>=",
        ):
            op_tok = self._advance()
            op = op_tok.text
            self._require_single_target(lhs, t.line, False)
            value = self._parse_star_expressions(t.line)
            self._expect(TK_NEWLINE)
            return _AugAssign(target=lhs, op=op, value=value, line=t.line)
        # Plain expression statement.
        if isinstance(lhs, _Starred):
            raise self._refuse(t.line, "can't use starred expression here")
        self._expect(TK_NEWLINE)
        return _Expr(expr=lhs, line=t.line)

    def _parse_while(self) -> _While:
        kw = self._expect(TK_KEYWORD, "while")
        cond = self._parse_expr()
        self._expect(TK_OP, ":")
        body = self._parse_block()
        else_body: list = []
        if self._peek().kind == TK_KEYWORD and self._peek().text == "else":
            self._advance()
            self._expect(TK_OP, ":")
            else_body = self._parse_block()
        return _While(cond=cond, body=body, else_body=else_body, line=kw.line)

    def _parse_for(
        self, *, is_async: bool = False, line_override: int | None = None
    ) -> _For:
        kw = self._expect(TK_KEYWORD, "for")
        target = self._parse_for_target()
        self._require_target(target, kw.line)
        self._expect(TK_KEYWORD, "in")
        iter_start = self.pos
        it = self._parse_list_item()
        # ``for a in b, *c, d:`` — implicit tuple iterable.
        if self._peek().kind == TK_OP and self._peek().text == ",":
            elems = [it]
            while self._accept(TK_OP, ","):
                if self._peek().text == ":":
                    break
                elems.append(self._parse_list_item())
            it = self._pos(_Tuple(elems=elems, line=kw.line), iter_start)
        elif isinstance(it, _Starred):
            raise self._refuse(kw.line, "can't use starred expression here")
        self._expect(TK_OP, ":")
        body = self._parse_block()
        else_body: list = []
        if self._peek().kind == TK_KEYWORD and self._peek().text == "else":
            self._advance()
            self._expect(TK_OP, ":")
            else_body = self._parse_block()
        line = kw.line
        if line_override is not None:
            line = line_override
        return _For(
            target=target,
            iter=it,
            body=body,
            else_body=else_body,
            line=line,
            is_async=is_async,
        )

    def _parse_for_target(self):
        """Loop variable: NAME, ``*name``, tuple ``(a, b)``, or comma-list ``a, b``."""
        start = self.pos
        first = self._parse_for_target_atom()
        if self._peek().kind == TK_OP and self._peek().text == ",":
            elems = [first]
            while self._accept(TK_OP, ","):
                if self._peek().kind == TK_KEYWORD and self._peek().text == "in":
                    break
                if self._peek().kind == TK_OP and self._peek().text in (
                    ")",
                    "]",
                ):
                    break
                elems.append(self._parse_for_target_atom())
            line = 0
            if hasattr(first, "line"):
                line = first.line
            return self._pos(_Tuple(elems=elems, line=line), start)
        return first

    def _display_starts_primary(self) -> bool:
        """Whether the bracketed group here goes on, as in ``(f or g)().x``:
        then it is an expression, not a tuple or list target."""
        depth = 0
        ahead = 0
        while True:
            t = self._peek(ahead)
            if t.kind == TK_EOF:
                return False
            if t.kind == TK_OP:
                if t.text in ("(", "[", "{"):
                    depth += 1
                elif t.text in (")", "]", "}"):
                    depth -= 1
                    if depth == 0:
                        after = self._peek(ahead + 1)
                        return after.kind == TK_OP and after.text in (".", "(", "[")
            ahead += 1

    def _target_is_one_group(self, first: int) -> bool:
        """Whether the target from token ``first`` to here is one ``(...)``."""
        depth = 0
        index = first
        while index < self.pos:
            text = self.tokens[index].text
            if self.tokens[index].kind == TK_OP and text in ("(", "[", "{"):
                depth += 1
            elif self.tokens[index].kind == TK_OP and text in (")", "]", "}"):
                depth -= 1
                if depth == 0:
                    return index + 1 == self.pos
            index += 1
        return False

    def _parse_for_target_atom(self):
        t = self._peek()
        start = self.pos
        group = t.kind == TK_OP and t.text in ("(", "[") and not self._display_starts_primary()
        if group and t.text == "(":
            self._advance()
            inner = self._parse_for_target()
            self._expect(TK_OP, ")")
            if isinstance(inner, _Tuple):
                # A parenthesized tuple's range takes in its parentheses.
                inner.end_line = 0
                self._pos(inner, start)
            return inner
        if group:
            # ``[a, b]`` is a list target, and so is ``[a]``; its range is
            # its brackets'.
            self._advance()
            first = self.pos
            inner = self._parse_for_target()
            several = isinstance(inner, _Tuple) and not (
                self.tokens[first].text == "(" and self._target_is_one_group(first))
            self._expect(TK_OP, "]")
            elems = inner.elems if several else [inner]
            return self._pos(_List(elems=elems, line=t.line), start)
        if t.kind == TK_OP and t.text == "*":
            self._advance()
            if self._peek().kind == TK_OP and self._peek().text == "*":
                self._expect(TK_NAME)
            return self._pos(
                _Starred(
                    value=self._parse_for_target_atom(),
                    is_kw=False,
                    line=t.line,
                ),
                start,
            )
        if t.kind != TK_NAME and not (t.kind == TK_OP and t.text in ("(", "[")):
            self._expect(TK_NAME)
        # A name, or an attribute or subscript of any primary: ``f().x``.
        node = self._parse_atom_trailer()
        if not isinstance(node, (_Name, _Attr, _Subscript)):
            raise ParseError(f"{self.filename}:{t.line}: cannot assign to this target")
        return node

    def _parse_import(self) -> _Import:
        kw = self._expect(TK_KEYWORD, "import")
        names: list = []
        names.append(self._parse_dotted_name_as_pair())
        while self._accept(TK_OP, ","):
            names.append(self._parse_dotted_name_as_pair())
        self._expect(TK_NEWLINE)
        return _Import(names=names, line=kw.line)

    def _parse_import_from(self) -> _ImportFrom:
        kw = self._expect(TK_KEYWORD, "from")
        level = 0
        while True:
            if self._accept(TK_OP, "."):
                level += 1
            elif self._accept(TK_OP, "..."):
                # The lexer keeps an ellipsis as one token in every context.
                # In a relative import it contributes three import levels.
                level += 3
            else:
                break
        if level and self._peek().kind == TK_KEYWORD:
            # Pure ``from . import x`` — no dotted-name portion.
            module = ""
        else:
            module = self._parse_dotted_name()
        self._expect(TK_KEYWORD, "import")
        names: list = []
        if self._accept(TK_OP, "*"):
            names.append(("*", None))
        elif self._accept(TK_OP, "("):
            names.append(self._parse_import_name_item())
            while self._accept(TK_OP, ","):
                if self._peek().text == ")":
                    break
                names.append(self._parse_import_name_item())
            self._expect(TK_OP, ")")
        else:
            names.append(self._parse_import_name_item())
            while self._accept(TK_OP, ","):
                names.append(self._parse_import_name_item())
        self._expect(TK_NEWLINE)
        return _ImportFrom(module=module, names=names, level=level, line=kw.line)

    def _parse_dotted_name_as_pair(self) -> tuple:
        mod = self._parse_dotted_name()
        as_name = None
        if self._accept(TK_KEYWORD, "as"):
            tok = self._expect(TK_NAME)
            as_name = tok.text
        return (mod, as_name)

    def _parse_import_name_item(self) -> tuple:
        name_tok = self._expect(TK_NAME)
        name = name_tok.text
        as_name = None
        if self._accept(TK_KEYWORD, "as"):
            as_tok = self._expect(TK_NAME)
            as_name = as_tok.text
        return (name, as_name)

    def _parse_dotted_name(self) -> str:
        first = self._expect(TK_NAME)
        parts = [first.text]
        while self._accept(TK_OP, "."):
            tok = self._expect(TK_NAME)
            parts.append(tok.text)
        return _join_strings(parts, ".")

    def _parse_raise(self) -> _Raise:
        start = self.pos
        kw = self._expect(TK_KEYWORD, "raise")
        exc = None
        cause = None
        if not self._at_statement_end():
            exc = self._parse_expr()
            if self._accept(TK_KEYWORD, "from"):
                cause = self._parse_expr()
        statement = self._pos(_Raise(exc=exc, cause=cause, line=kw.line), start)
        self._expect(TK_NEWLINE)
        return statement

    def _parse_try(self) -> _Try:
        kw = self._expect(TK_KEYWORD, "try")
        self._expect(TK_OP, ":")
        body = self._parse_block()
        handlers: list = []
        else_body: list = []
        finally_body: list = []
        star = False
        bare_line = 0
        while self._peek().kind == TK_KEYWORD and self._peek().text == "except":
            except_line = self._advance().line
            is_star = bool(self._accept(TK_OP, "*"))
            if handlers and is_star != star:
                raise ParseError(
                    f"{self.filename}:{except_line}: cannot have both 'except' and "
                    "'except*' on the same 'try'"
                )
            star = is_star
            exc_type = None
            as_name = None
            if self._peek().kind != TK_OP or self._peek().text != ":":
                start = self.pos
                exc_type = self._parse_expr()
                if self._peek().kind == TK_OP and self._peek().text == ",":
                    # ``except A, B:`` lists types without parentheses (PEP 758).
                    types = [exc_type]
                    while self._accept(TK_OP, ",") and self._peek().text != ":":
                        types.append(self._parse_expr())
                    exc_type = self._pos(_Tuple(elems=types, line=kw.line), start)
                    if self._peek().kind == TK_KEYWORD and self._peek().text == "as":
                        raise self._refuse(
                            except_line, "multiple exception types must be parenthesized when using 'as'")
                if self._accept(TK_KEYWORD, "as"):
                    as_tok = self._expect(TK_NAME)
                    as_name = as_tok.text
            elif star:
                raise ParseError(
                    f"{self.filename}:{except_line}: expected one or more exception types"
                )
            if handlers and handlers[-1][0] is None:
                raise self._refuse(bare_line, "default 'except:' must be last")
            self._expect(TK_OP, ":")
            if exc_type is None:
                bare_line = except_line
            handlers.append((exc_type, as_name, self._parse_block()))
        if handlers and self._accept(TK_KEYWORD, "else"):
            self._expect(TK_OP, ":")
            else_body = self._parse_block()
        if not handlers and not (self._peek().kind == TK_KEYWORD and self._peek().text == "finally"):
            raise self._refuse(self._peek().line, "expected 'except' or 'finally' block")
        if self._peek().kind == TK_KEYWORD and self._peek().text == "finally":
            self._advance()
            self._expect(TK_OP, ":")
            finally_body = self._parse_block()
        if star:
            from pcc.frontends.python.except_star import except_star_handlers, leaves_block

            for handler in handlers:
                if leaves_block(handler[2]):
                    raise ParseError(
                        f"{self.filename}:{kw.line}: 'break', 'continue' and 'return' "
                        "cannot appear in an except* block"
                    )
            handlers = except_star_handlers(handlers, kw.line, self._star_counter)
            self._star_counter += 1
        return _Try(
            body=body,
            handlers=handlers,
            else_body=else_body,
            finally_body=finally_body,
            line=kw.line,
        )

    def _parse_decorated(self):
        decorators: list = []
        while self._accept(TK_OP, "@"):
            decorators.append(self._parse_expr())
            self._expect(TK_NEWLINE)
            # Blank lines and comments can stand between decorators.
            self._skip_newlines()
        t = self._peek()
        if t.kind == TK_KEYWORD and t.text == "def":
            return self._parse_funcdef(decorators=list(decorators))
        if t.kind == TK_KEYWORD and t.text == "async":
            fn = self._parse_async_stmt(decorators=list(decorators))
            if not isinstance(fn, _FuncDef):
                raise ParseError(
                    f"{self.filename}:{t.line}: expected async def after " "decorators"
                )
            return fn
        if t.kind == TK_KEYWORD and t.text == "class":
            return self._parse_classdef(tuple(decorators))
        raise ParseError(
            f"{self.filename}:{t.line}: expected def or class after " "decorators"
        )

    def _parse_classdef(self, decorators: tuple) -> _ClassDef:
        start = self.pos
        kw = self._expect(TK_KEYWORD, "class")
        name_tok = self._expect(TK_NAME)
        name = name_tok.text
        type_params = self._parse_type_parameters()
        bases: list = []
        if self._accept(TK_OP, "("):
            if self._peek().text != ")":
                bases.append(self._parse_call_arg())
                while self._accept(TK_OP, ","):
                    if self._peek().text == ")":
                        break
                    bases.append(self._parse_call_arg())
                self._check_arguments(bases, kw.line)
            self._expect(TK_OP, ")")
        self._expect(TK_OP, ":")
        body, expression_bindings = self._parse_scope_block()
        _clean_leading_docstring(body)
        last = self.pos - 1
        while self.tokens[last].kind in (TK_NEWLINE, TK_INDENT, TK_DEDENT):
            last -= 1
        return self._pos_tokens(_ClassDef(
            name=name, bases=bases, body=body, decorators=list(decorators), line=kw.line,
            type_params=type_params,
            expression_bindings=expression_bindings,
        ), start, last)

    def _parse_type_parameters(self) -> list:
        if not self._accept(TK_OP, "["):
            return []
        self.type_parameters = True
        parameters = []
        names = []
        default_seen = False
        while True:
            kind = "TypeVar"
            if self._accept(TK_OP, "**"):
                kind = "ParamSpec"
            elif self._accept(TK_OP, "*"):
                kind = "TypeVarTuple"
            token = self._expect(TK_NAME)
            if token.text in names:
                raise ParseError(f"{self.filename}:{token.line}: duplicate type parameter {token.text!r}")
            names.append(token.text)
            bound = None
            if self._accept(TK_OP, ":"):
                if kind != "TypeVar":
                    raise ParseError(f"{self.filename}:{token.line}: cannot use bound with {kind}")
                bound = self._parse_expr()
            default = None
            if self._accept(TK_OP, "="):
                default_seen = True
                if kind == "TypeVarTuple" and self._accept(TK_OP, "*"):
                    default = _Starred(self._parse_expr(), False, token.line)
                else:
                    default = self._parse_expr()
            elif default_seen:
                raise ParseError(
                    f"{self.filename}:{token.line}: non-default type parameter {token.text!r} follows default type parameter"
                )
            parameters.append(_TypeParam(token.text, kind, bound, default, token.line))
            if self._accept(TK_OP, "]"):
                return parameters
            self._expect(TK_OP, ",")
            if self._accept(TK_OP, "]"):
                return parameters

    def _parse_type_alias(self) -> _TypeAlias:
        keyword = self._expect(TK_NAME, "type")
        self.type_parameters = True
        name = self._expect(TK_NAME)
        parameters = self._parse_type_parameters()
        self._expect(TK_OP, "=")
        alias = _TypeAlias(name.text, parameters, self._parse_expr(), keyword.line)
        self._expect(TK_NEWLINE)
        return alias

    def _parse_async_stmt(self, decorators: list | None = None):
        kw = self._expect(TK_KEYWORD, "async")
        if self._peek().kind == TK_KEYWORD and self._peek().text == "def":
            return self._parse_funcdef(
                is_async=True,
                line_override=kw.line,
                decorators=decorators,
            )
        if self._peek().kind == TK_KEYWORD and self._peek().text == "for":
            return self._parse_for(is_async=True, line_override=kw.line)
        if self._peek().kind == TK_KEYWORD and self._peek().text == "with":
            return self._parse_with(is_async=True, line_override=kw.line)
        raise ParseError(f"{self.filename}:{kw.line}: expected async def/for/with")

    def _parse_funcdef(
        self,
        *,
        is_async: bool = False,
        line_override: int | None = None,
        decorators: list | None = None,
    ) -> _FuncDef:
        phase = "def"
        name = "<unknown>"
        try:
            kw = self._expect(TK_KEYWORD, "def")
            phase = "name"
            name_tok = self._expect(TK_NAME)
            name = name_tok.text
            type_params = self._parse_type_parameters()
            if _debug_parse_enabled():
                _debug_parse("func_start name=" + name + " line=" + str(kw.line))
            phase = "open_paren"
            self._expect(TK_OP, "(")
            # Each element is a tuple (kind, name) where kind ∈
            # {"pos", "*args", "**kwargs"}. We drop type / default info at
            # the skeleton layer; the AST lift will pick them up once we
            # wire it in.
            params: list[tuple[str, str]] = []
            phase = "params"
            if self._peek().text != ")":
                params.append(self._parse_funcdef_param())
                while self._accept(TK_OP, ","):
                    if self._peek().text == ")":
                        break
                    params.append(self._parse_funcdef_param())
            self._mark_parameter_kinds(params, kw.line)
            self._note_builtin_parameters(params)
            phase = "close_paren"
            self._expect(TK_OP, ")")
            # Optional ``-> type`` return annotation.
            returns = None
            phase = "returns"
            if self._accept(TK_OP, "->"):
                returns = self._parse_type_expr()
            phase = "colon"
            self._expect(TK_OP, ":")
            phase = "body"
            body, expression_bindings = self._parse_scope_block()
            _clean_leading_docstring(body)
            phase = "construct"
            line = kw.line
            if line_override is not None:
                line = line_override
            decorators_list = []
            if decorators is not None:
                decorators_list = decorators
            return _FuncDef(
                name=name,
                params=params,
                body=body,
                line=line,
                decorators=decorators_list,
                returns=returns,
                is_async=is_async,
                type_params=type_params,
                expression_bindings=expression_bindings,
            )
        except Exception as ex:
            raise ParseError(
                "funcdef "
                + name
                + " failed phase="
                + phase
                + " at "
                + _token_debug_text(self._peek())
                + ": "
                + type(ex).__name__
                + ": "
                + str(ex)
            )

    def _parse_funcdef_param(self, in_lambda: bool = False):
        """Parse one parameter. Returns a 4-tuple
        ``(kind, name, annotation, default)`` — ``annotation`` is the
        AST node for the ``: T`` part (or ``None``), ``default`` the
        value expression after ``=`` (or ``None``)."""
        t = self._peek()
        if t.kind == TK_OP and t.text == "*":
            self._advance()
            if self._peek().kind == TK_OP and self._peek().text in (",", ":"):
                return ("kwonly-sep", "", None, None)
            pname_tok = self._expect(TK_NAME)
            pname = pname_tok.text
            ann = None
            if not in_lambda and self._accept(TK_OP, ":"):
                ann = self._parse_type_expr(True)
            return ("*args", pname, ann, None)
        if t.kind == TK_OP and t.text == "**":
            self._advance()
            pname_tok = self._expect(TK_NAME)
            pname = pname_tok.text
            ann = None
            if not in_lambda and self._accept(TK_OP, ":"):
                ann = self._parse_type_expr()
            return ("**kwargs", pname, ann, None)
        if t.kind == TK_OP and t.text == "/":
            self._advance()
            return ("pos-only-sep", "", None, None)
        pname_tok = self._expect(TK_NAME)
        pname = pname_tok.text
        ann = None
        default = None
        if not in_lambda and self._accept(TK_OP, ":"):
            ann = self._parse_type_expr()
        if self._accept(TK_OP, "="):
            default = self._parse_expr()
        return ("pos", pname, ann, default)

    def _parse_type_expr(self, starred: bool = False):
        """Parse an annotation and return it as an expression AST node.

        An annotation is any expression (Language Reference 8.7,
        ``annotation: ':' expression``); a ``*args`` annotation may also be
        starred (PEP 646, ``*args: *Ts``).
        """
        t = self._peek()
        if starred and t.kind == TK_OP and t.text == "*":
            start = self.pos
            self._advance()
            return self._pos(_Starred(value=self._parse_expr(), is_kw=False, line=t.line), start)
        return self._parse_expr()

    def _parse_return(self) -> _Return:
        kw = self._expect(TK_KEYWORD, "return")
        if self._at_statement_end():
            self._expect(TK_NEWLINE)
            return _Return(value=None, line=kw.line)
        value = self._parse_star_expressions(kw.line)
        end = self._expect(TK_NEWLINE)
        ignored = kw.line in self.ignored_return_lines or end.line in self.ignored_return_lines
        return _Return(value=value, line=kw.line, ignores_result=ignored)

    def _parse_if(self) -> _If:
        kw = self._expect(TK_KEYWORD, "if")
        cond = self._parse_expr()
        self._expect(TK_OP, ":")
        body = self._parse_block()
        # Each ``elif`` is the whole else body of the statement before it. A
        # chain is read in a loop: its length is no nesting.
        first = _If(cond=cond, body=body, else_body=[], line=kw.line)
        last = first
        while self._peek().kind == TK_KEYWORD and self._peek().text == "elif":
            kw = self._advance()
            cond = self._parse_expr()
            self._expect(TK_OP, ":")
            body = self._parse_block()
            following = _If(cond=cond, body=body, else_body=[], line=kw.line)
            last.else_body = [following]
            last = following
        if self._peek().kind == TK_KEYWORD and self._peek().text == "else":
            self._advance()
            self._expect(TK_OP, ":")
            last.else_body = self._parse_block()
        return first

    def _parse_block(self) -> list:
        # Single-line suite: ``if x: return 1`` — body follows on the
        # same line instead of indenting. CPython supports this for
        # most compound statements.
        if self._peek().kind != TK_NEWLINE:
            saved_single_line = self._in_single_line_block
            self._in_single_line_block = True
            stmts: list = []
            block_index = 0
            debug_parse = _debug_parse_enabled()
            try:
                start_token = self._peek()
                if debug_parse:
                    _debug_parse(
                        "block_stmt_start index="
                        + str(block_index)
                        + " "
                        + _token_debug_text(start_token)
                    )
                try:
                    stmt = self._parse_stmt()
                except Exception as ex:
                    raise ParseError(
                        "block stmt #"
                        + str(block_index)
                        + " failed at "
                        + _token_debug_text(start_token)
                        + ": "
                        + type(ex).__name__
                        + ": "
                        + str(ex)
                    )
                if debug_parse:
                    _debug_parse("block_stmt_done index=" + str(block_index))
                if isinstance(stmt, list):
                    stmts.extend(stmt)
                else:
                    stmts.append(stmt)
                block_index += 1
                while self._peek().kind == TK_OP and self._peek().text == ";":
                    self._advance()
                    # A ``;`` may end the line: the suite owns that NEWLINE,
                    # so that an ``elif`` or ``else`` below continues it.
                    if self._accept(TK_NEWLINE) is not None or self._peek().kind == TK_EOF:
                        break
                    start_token = self._peek()
                    if debug_parse:
                        _debug_parse(
                            "block_stmt_start index="
                            + str(block_index)
                            + " "
                            + _token_debug_text(start_token)
                        )
                    try:
                        stmt = self._parse_stmt()
                    except Exception as ex:
                        raise ParseError(
                            "block stmt #"
                            + str(block_index)
                            + " failed at "
                            + _token_debug_text(start_token)
                            + ": "
                            + type(ex).__name__
                            + ": "
                            + str(ex)
                        )
                    if debug_parse:
                        _debug_parse("block_stmt_done index=" + str(block_index))
                    if isinstance(stmt, list):
                        stmts.extend(stmt)
                    else:
                        stmts.append(stmt)
                    block_index += 1
            finally:
                self._in_single_line_block = saved_single_line
            return stmts
        self._expect(TK_NEWLINE)
        # Allow blank / comment-only lines between the colon and the
        # indented block — the lexer emits a NEWLINE for each.
        self._skip_newlines()
        self._expect(TK_INDENT)
        stmts = []
        block_index = 0
        debug_parse = _debug_parse_enabled()
        while self._peek().kind != TK_DEDENT:
            self._skip_newlines()
            if self._peek().kind == TK_DEDENT:
                break
            start_token = self._peek()
            if debug_parse:
                _debug_parse(
                    "block_stmt_start index="
                    + str(block_index)
                    + " "
                    + _token_debug_text(start_token)
                )
            try:
                stmt = self._parse_stmt()
            except Exception as ex:
                raise ParseError(
                    "block stmt #"
                    + str(block_index)
                    + " failed at "
                    + _token_debug_text(start_token)
                    + ": "
                    + type(ex).__name__
                    + ": "
                    + str(ex)
                )
            if debug_parse:
                _debug_parse("block_stmt_done index=" + str(block_index))
            if isinstance(stmt, list):
                stmts.extend(stmt)
            else:
                stmts.append(stmt)
            block_index += 1
        self._expect(TK_DEDENT)
        return stmts

    # --------------------------------------------------- expressions
    #
    # Precedence ladder (narrow but covers pcc source):
    #   or       -> or_term (or or_term)*
    #   or_term  -> and_term (and and_term)*
    #   and_term -> not_term
    #   not_term -> 'not' not_term | compare
    #   compare  -> add ((<|>|<=|>=|==|!=|is|in|'not' 'in') add)*
    #   add      -> mul ((+|-) mul)*
    #   mul      -> unary ((*|/|//|%) unary)*
    #   unary    -> (+|-|~) unary | power
    #   power    -> atom trailer*        trailer = (args) | [idx] | .name
    #   atom     -> NUMBER | STRING | NAME | True | False | None |
    #               '(' expr ')' | '[' items ']' | '(' items ',' ')'

    def _parse_expr(self):
        # Top-level expression accepts ``lambda``, ``yield``, ternary
        # ``a if b else c`` and walrus ``name := expr``. Ternary has the
        # lowest precedence above ``or``; lambda / yield / walrus are
        # parallel entry points.
        t = self._peek()
        start = self.pos
        if t.kind == TK_KEYWORD and t.text == "lambda":
            return self._pos(self._parse_lambda(), start)
        if t.kind == TK_KEYWORD and t.text == "yield":
            return self._pos(self._parse_yield_expr(), start)
        # Walrus: ``name := expr``. Only when the next-next token is
        # exactly ``:=``.
        if (
            t.kind == TK_NAME
            and self._peek(1).kind == TK_OP
            and self._peek(1).text == ":="
        ):
            self._require_named_expression_place(t)
            target_tok = self._advance()
            self._advance()  # ':='
            self._expression_bindings.append(target_tok.text)
            val = self._parse_expr()
            # Model as an _Assign so the lowering stage can see it
            # as both an expression and a binding.
            return self._pos(
                _Assign(
                    target=self._pos_tokens(
                        _Name(target_tok.text, target_tok.line), start, start
                    ),
                    value=val,
                    annotation="walrus",
                    line=target_tok.line,
                ),
                start,
            )
        lhs = self._parse_or()
        if self._peek().kind == TK_KEYWORD and self._peek().text == "if":
            self._advance()
            cond = self._parse_or()
            self._expect(TK_KEYWORD, "else")
            else_expr = self._parse_expr()
            line = self._peek().line
            return self._pos(
                _Ternary(
                    then_expr=lhs,
                    cond=cond,
                    else_expr=else_expr,
                    line=line,
                ),
                start,
            )
        return lhs

    def _require_named_expression_place(self, token) -> None:
        """``name := value`` stands without its own parentheses only where the
        grammar has a named expression: a condition, a subject, a decorator
        or an item in brackets."""
        if self.pos:
            before = self.tokens[self.pos - 1]
            if before.kind == TK_OP and before.text in ("(", "[", "{", "@"):
                return
            if before.kind == TK_OP and before.text == "," and self._inside_brackets():
                return
            if before.kind == TK_KEYWORD and before.text in ("if", "elif", "while"):
                return
            if before.kind == TK_NAME and before.text == "match":
                return
        raise ParseError(
            f"{self.filename}:{token.line}: an assignment expression needs parentheses here")

    def _inside_brackets(self) -> bool:
        """Whether the logical line has an open bracket before this token."""
        depth = 0
        index = self.pos - 1
        while index >= 0:
            token = self.tokens[index]
            if token.kind == TK_NEWLINE:
                return False
            if token.kind == TK_OP:
                if token.text in (")", "]", "}"):
                    depth += 1
                elif token.text in ("(", "[", "{"):
                    if not depth:
                        return True
                    depth -= 1
            index -= 1
        return False

    def _parse_lambda(self):
        kw = self._expect(TK_KEYWORD, "lambda")
        params: list = []
        if self._peek().text != ":":
            params.append(self._parse_funcdef_param(in_lambda=True))
            while self._accept(TK_OP, ","):
                if self._peek().text == ":":
                    break
                params.append(self._parse_funcdef_param(in_lambda=True))
        self._mark_parameter_kinds(params, kw.line)
        self._note_builtin_parameters(params)
        self._expect(TK_OP, ":")
        outer = self._expression_bindings
        self._expression_bindings = []
        try:
            body = self._parse_expr()
        finally:
            self._expression_bindings = outer
        return _Lambda(params=params, body=body, line=kw.line)

    def _parse_yield_expr(self):
        kw = self._expect(TK_KEYWORD, "yield")
        if self._accept(TK_KEYWORD, "from"):
            val = self._parse_expr()
            if self._at_op(","):
                raise ParseError(f"{self.filename}:{kw.line}: 'yield from' takes one expression")
            return _Yield(value=val, is_from=True, line=kw.line)
        # Empty ``yield`` allowed as a standalone expression.
        t = self._peek()
        if t.kind == TK_NEWLINE or (
            t.kind == TK_OP and t.text in (")", "]", "}", ",", ":", ";")
        ):
            return _Yield(value=None, is_from=False, line=kw.line)
        value_start = self.pos
        val = self._parse_list_item()
        # Implicit tuple: ``yield a, b`` yields the tuple ``(a, b)`` (matches
        # CPython and ``return a, b``).  Without this the trailing ``, b`` is
        # consumed by the enclosing testlist as ``(yield a), b``, which leaks
        # the ``_yield`` sentinel to runtime as ``NameError: _yield``.
        if self._peek().kind == TK_OP and self._peek().text == ",":
            elems = [val]
            while self._accept(TK_OP, ","):
                nt = self._peek()
                if nt.kind == TK_NEWLINE or (
                    nt.kind == TK_OP and nt.text in (")", "]", "}", ":", "=", ";")
                ):
                    break
                elems.append(self._parse_list_item())
            val = self._pos(_Tuple(elems=elems, line=kw.line), value_start)
        elif isinstance(val, _Starred):
            raise self._refuse(kw.line, "can't use starred expression here")
        return _Yield(value=val, is_from=False, line=kw.line)

    def _parse_or(self):
        start = self.pos
        lhs = self._parse_and()
        while self._peek().kind == TK_KEYWORD and self._peek().text == "or":
            self._advance()
            rhs = self._parse_and()
            line = self._peek().line
            lhs = self._pos(_extend_boolop(lhs, "or", rhs, line), start)
        return lhs

    def _parse_and(self):
        start = self.pos
        lhs = self._parse_not()
        while self._peek().kind == TK_KEYWORD and self._peek().text == "and":
            self._advance()
            rhs = self._parse_not()
            line = self._peek().line
            lhs = self._pos(_extend_boolop(lhs, "and", rhs, line), start)
        return lhs

    def _parse_not(self):
        if self._peek().kind == TK_KEYWORD and self._peek().text == "not":
            start = self.pos
            kw = self._advance()
            inner = self._parse_not()
            return self._pos(_UnaryOp(op="not", operand=inner, line=kw.line), start)
        return self._parse_compare()

    def _parse_compare(self):
        start = self.pos
        lhs = self._parse_bitor()
        comparisons = []
        prev = lhs
        op = None
        while True:
            t = self._peek()
            line = t.line
            if t.kind == TK_OP and t.text in (
                "<",
                ">",
                "<=",
                ">=",
                "==",
                "!=",
            ):
                op_tok = self._advance()
                op = op_tok.text
            elif t.kind == TK_KEYWORD and t.text == "is":
                self._advance()
                if self._accept(TK_KEYWORD, "not"):
                    op = "is not"
                else:
                    op = "is"
            elif t.kind == TK_KEYWORD and t.text == "in":
                self._advance()
                op = "in"
            elif (
                t.kind == TK_KEYWORD
                and t.text == "not"
                and self._peek(1).kind == TK_KEYWORD
                and self._peek(1).text == "in"
            ):
                self._advance()  # not
                self._advance()  # in
                op = "not in"
            else:
                break
            rhs = self._parse_bitor()
            # A chain's comparisons each span the whole chain so far, as
            # CPython's one Compare node does.
            comparisons.append(
                self._pos(_Compare(op=op, lhs=prev, rhs=rhs, line=line), start)
            )
            prev = rhs
        if not comparisons:
            return lhs
        if len(comparisons) == 1:
            return comparisons[0]
        line = comparisons[0].line
        return self._pos(_BoolOp(op="chain", values=comparisons, line=line), start)

    def _parse_binary_precedence(self, minimum: int):
        # Only the six left-associative bitwise/arithmetic levels participate.
        # Unary, power, comparisons, boolean syntax and all atom readers retain
        # their existing grammar and location/error owners.
        start = self.pos
        lhs = self._parse_unary()
        while True:
            t = self._peek()
            if t.kind != TK_OP:
                return lhs
            op = t.text
            priority = _BINARY_PRECEDENCE.get(op, 0)
            if priority < minimum:
                return lhs
            self._advance()
            rhs = self._parse_binary_precedence(priority + 1)
            # Legacy levels use the lookahead after the higher-precedence RHS,
            # not the operator token's location.
            line = self._peek().line
            lhs = self._pos(_BinOp(op=op, lhs=lhs, rhs=rhs, line=line), start)

    def _parse_bitor(self):
        if self._owned_binary_precedence:
            return self._parse_binary_precedence(1)
        start = self.pos
        lhs = self._parse_bitxor()
        while self._peek().kind == TK_OP and self._peek().text == "|":
            self._advance()
            rhs = self._parse_bitxor()
            line = self._peek().line
            lhs = self._pos(_BinOp(op="|", lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    def _parse_bitxor(self):
        start = self.pos
        lhs = self._parse_bitand()
        while self._peek().kind == TK_OP and self._peek().text == "^":
            self._advance()
            rhs = self._parse_bitand()
            line = self._peek().line
            lhs = self._pos(_BinOp(op="^", lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    def _parse_bitand(self):
        start = self.pos
        lhs = self._parse_shift()
        while self._peek().kind == TK_OP and self._peek().text == "&":
            self._advance()
            rhs = self._parse_shift()
            line = self._peek().line
            lhs = self._pos(_BinOp(op="&", lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    def _parse_shift(self):
        start = self.pos
        lhs = self._parse_add()
        while self._peek().kind == TK_OP and self._peek().text in ("<<", ">>"):
            op_tok = self._advance()
            op = op_tok.text
            rhs = self._parse_add()
            line = self._peek().line
            lhs = self._pos(_BinOp(op=op, lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    def _parse_add(self):
        start = self.pos
        lhs = self._parse_mul()
        while self._peek().kind == TK_OP and self._peek().text in ("+", "-"):
            op_tok = self._advance()
            op = op_tok.text
            rhs = self._parse_mul()
            line = self._peek().line
            lhs = self._pos(_BinOp(op=op, lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    def _parse_mul(self):
        start = self.pos
        lhs = self._parse_unary()
        while self._peek().kind == TK_OP and self._peek().text in (
            "*",
            "/",
            "//",
            "%",
            "@",
        ):
            op_tok = self._advance()
            op = op_tok.text
            rhs = self._parse_unary()
            line = self._peek().line
            lhs = self._pos(_BinOp(op=op, lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    def _parse_unary(self):
        t = self._peek()
        start = self.pos
        if t.kind == TK_KEYWORD and t.text == "await":
            self._advance()
            return self._pos(_Await(value=self._parse_power(), line=t.line), start)
        if t.kind == TK_OP and t.text in ("-", "+", "~"):
            self._advance()
            inner = self._parse_unary()
            return self._pos(_UnaryOp(op=t.text, operand=inner, line=t.line), start)
        return self._parse_power()

    def _parse_power(self):
        start = self.pos
        lhs = self._parse_atom_trailer()
        if self._peek().kind == TK_OP and self._peek().text == "**":
            self._advance()
            rhs = self._parse_unary()  # right-associative
            line = self._peek().line
            return self._pos(_BinOp(op="**", lhs=lhs, rhs=rhs, line=line), start)
        return lhs

    @staticmethod
    def _string_prefix(raw: str) -> str:
        i = 0
        while i < len(raw) and raw[i] not in ("'", '"'):
            i += 1
        return raw[:i]

    @classmethod
    def _string_body(cls, raw: str) -> str:
        """Strip quotes and the optional prefix (``b``/``f``/``r``/``t``/``u``
        and 2-char combinations) from a STRING token's raw text.

        Returns the string body *with escapes unprocessed* — the
        lowering stage owns escape handling because it needs to know
        whether the prefix said ``r`` (raw, no processing) or not."""
        rest = raw[len(cls._string_prefix(raw)) :]
        if rest[:3] in ('"""', "'''"):
            return rest[3:-3]
        return rest[1:-1]

    @classmethod
    def _string_piece(cls, raw: str) -> tuple[str, bool]:
        prefix = cls._string_prefix(raw).lower()
        return (cls._string_body(raw), "r" in prefix)

    @classmethod
    def _string_is_f(cls, raw: str) -> bool:
        return "f" in cls._string_prefix(raw).lower()

    @classmethod
    def _string_is_t(cls, raw: str) -> bool:
        return "t" in cls._string_prefix(raw).lower()

    @classmethod
    def _string_is_b(cls, raw: str) -> bool:
        return "b" in cls._string_prefix(raw).lower()

    @staticmethod
    def _split_fstring_expr_parts(
        text: str,
    ) -> _FStringExprParts:
        expression, conversion, spec = Lexer(text + "}").split_replacement_field()
        return _FStringExprParts(expression, conversion, spec)

    @staticmethod
    def _without_trailing_space(text: str) -> str:
        """``text`` without the white space and the joined lines at its end."""
        while True:
            stripped = text.rstrip()
            size = len(stripped)
            if not stripped.endswith("\\") or text[size:size + 1] != "\n":
                return stripped
            text = stripped[:-1]

    def _fstring_field_parts(self, text: str, is_raw: bool, line: int, template: bool) -> list:
        """The replacement field ``{text}`` as f-string parts: the source text
        that ``{name=}`` shows, when there is one, and the value. A t-string
        keeps the value's own source text, conversion and format apart."""
        try:
            parts = Parser._split_fstring_expr_parts(text)
        except LexError:
            raise ParseError(
                self.filename + ":" + str(line) + ": unterminated f-string expression"
            )
        expr_text = Parser._without_trailing_space(parts.expr).lstrip()
        source = parts.expr
        conversion = parts.conversion
        format_spec = parts.spec
        out = []
        if expr_text.endswith("="):
            out.append(_FStringText(parts.expr, True, line))
            source = Parser._without_trailing_space(source)[:-1]
            expr_text = Parser._without_trailing_space(expr_text[:-1])
            if conversion is None and format_spec is None:
                conversion = "r"
        if not expr_text:
            raise ParseError(
                self.filename + ":" + str(line) + ": empty f-string expression"
            )
        if "," in expr_text or "\n" in expr_text:
            # A tuple needs no parentheses here, and a line break does not
            # end the expression.
            expr_text = "(" + expr_text + ")"
        parser = Parser(expr_text, self.filename)
        parser._expression_bindings = self._expression_bindings
        parser._track_positions = False
        # Use explicit unbound calls for the nested parser. In self-hosted
        # pcc-py, a fresh local Parser alias can lose method-dispatch metadata
        # and return NULL for parser._parse_expr().
        try:
            expr = Parser._parse_expr(parser)
        except ParseError:
            if parser.refusal is not None:
                self.refusal = (parser.refusal[0], line, 0)
            raise
        if parser.template_strings:
            self.template_strings = True
        while Parser._peek(parser).kind == TK_NEWLINE:
            Parser._advance(parser)
        if Parser._peek(parser).kind != TK_EOF:
            t = Parser._peek(parser)
            raise ParseError(
                self.filename
                + ":"
                + str(line)
                + ": trailing f-string expression input near "
                + repr(t.text)
            )
        if conversion is not None:
            conversion = conversion.rstrip()
            if conversion != "r" and conversion != "s" and conversion != "a":
                raise ParseError(
                    self.filename
                    + ":"
                    + str(line)
                    + ": unsupported f-string conversion !"
                    + conversion
                )
        if conversion is None and format_spec is None and not template:
            out.append(expr)
            return out
        spec = format_spec
        if spec is not None and ("{" in spec or ("\\" in spec and not is_raw)):
            spec = _FString(self._fstring_body_parts(spec, is_raw, line, True, False), line)
        if template:
            out.append(_TStringField(expr, source, conversion, spec, line))
            return out
        out.append(_FStringFormat(expr=expr, conversion=conversion, spec=spec, line=line))
        return out

    def _fstring_source_parts(self, raw: str, line: int) -> list:
        is_raw = "r" in self._string_prefix(raw).lower()
        return Lexer(self._string_body(raw), self.filename).split_fstring_body(is_raw, False)

    def _fstring_body_parts(
        self, body: str, is_raw: bool, line: int, in_spec: bool, template: bool
    ) -> list:
        out = []
        try:
            source_parts = Lexer(body, self.filename).split_fstring_body(is_raw, in_spec)
        except LexError as error:
            raise ParseError(self.filename + ":" + str(line) + ": " + str(error).split(": ", 1)[-1])
        for text, is_expression in source_parts:
            if is_expression:
                out.extend(self._fstring_field_parts(text, is_raw, line, template))
            else:
                out.append(_FStringText(text, is_raw, line))
        return out

    def _parse_fstring_parts(self, raw: str, line: int) -> list:
        is_raw = "r" in self._string_prefix(raw).lower()
        return self._fstring_body_parts(
            self._string_body(raw), is_raw, line, False, self._string_is_t(raw)
        )

    def _parse_subscript(self):
        """``expr``, ``a:b``, ``a:b:c`` or tuple of subscripts."""
        start = self.pos
        first = self._parse_subscript_elem()
        if self._peek().kind == TK_OP and self._peek().text == ",":
            elems = [first]
            while self._accept(TK_OP, ","):
                if self._peek().text == "]":
                    break
                elems.append(self._parse_subscript_elem())
            line = self._peek().line
            return self._pos(_Tuple(elems=elems, line=line), start)
        if isinstance(first, _Starred):
            # ``x[*items]`` subscripts with a tuple (PEP 646).
            return self._pos(_Tuple(elems=[first], line=first.line), start)
        return first

    def _parse_subscript_elem(self):
        """Single subscript: expression or ``start:stop[:step]`` slice."""
        if self._peek().kind == TK_OP and self._peek().text == ":":
            lo = None
        elif self._peek().kind == TK_OP and self._peek().text == "*":
            start = self.pos
            star = self._advance()
            return self._pos(_Starred(value=self._parse_expr(), is_kw=False, line=star.line), start)
        else:
            lo = self._parse_expr()
        if not (self._peek().kind == TK_OP and self._peek().text == ":"):
            return lo
        self._advance()  # ':'
        if self._peek().kind == TK_OP and self._peek().text in (":", "]", ","):
            hi = None
        else:
            hi = self._parse_expr()
        step = None
        if self._accept(TK_OP, ":"):
            if self._peek().kind == TK_OP and self._peek().text in ("]", ","):
                step = None
            else:
                step = self._parse_expr()
        line = self._peek().line
        return _Slice(lo, hi, step, line)

    def _parse_call_arg(self):
        """Call argument: expression, ``*expr``, ``**expr``, or
        ``name=expr`` kwarg. Lifts to an _Assign / _Starred where
        appropriate so the lowering stage can distinguish shapes."""
        t = self._peek()
        start = self.pos
        if t.kind == TK_OP and t.text == "*" and self._peek(1).text != "*":
            self._advance()
            val = self._parse_expr()
            return self._pos(_Starred(value=val, is_kw=False, line=t.line), start)
        if t.kind == TK_OP and t.text == "**":
            self._advance()
            val = self._parse_expr()
            return self._pos(_Starred(value=val, is_kw=True, line=t.line), start)
        # ``name=expr`` kwarg. We need one-token lookahead past the
        # name — but since we parse the whole expression first, we
        # detect the kwarg shape by looking at ``NAME '='`` ahead.
        if (
            t.kind == TK_NAME
            and self._peek(1).kind == TK_OP
            and self._peek(1).text == "="
        ):
            name_tok = self._advance()
            self._advance()  # '='
            val = self._parse_expr()
            return ("__pcc_kwarg__", name_tok.text, val, name_tok.line)
        return self._parse_expr()

    def _parse_atom_trailer(self):
        start = self.pos
        node = self._parse_atom()
        while True:
            t = self._peek()
            if t.kind == TK_OP and t.text == "(":
                opening = self.pos
                self._advance()
                args: list = []
                if self._peek().text != ")":
                    first_arg = self._parse_call_arg()
                    # ``f(x for y in z)`` — generator comprehension as
                    # the sole argument. The grammar allows a bare
                    # ``for`` right after the first expression. Its range
                    # includes the call's parentheses.
                    if self._at_comp_for():
                        if isinstance(first_arg, tuple):
                            raise ParseError(f"{self.filename}:{t.line}: a keyword argument is no generator")
                        if isinstance(first_arg, _Starred):
                            if first_arg.is_kw:
                                raise ParseError(f"{self.filename}:{t.line}: '**' unpacks into no generator")
                            comp = self._parse_unpacking_comp("gen", first_arg.value, t.line)
                        else:
                            gens = self._parse_comp_for()
                            comp = _Comp(kind="gen", elt=first_arg, generators=gens, line=t.line)
                        self._expect(TK_OP, ")")
                        args.append(self._pos(comp, opening))
                        node = self._pos(_Call(func=node, args=args, line=t.line), start)
                        continue
                    else:
                        args.append(first_arg)
                        while self._accept(TK_OP, ","):
                            if self._peek().text == ")":
                                break
                            args.append(self._parse_call_arg())
                self._expect(TK_OP, ")")
                node = self._pos(_Call(func=node, args=args, line=t.line), start)
                if len(args) > 1:
                    self._check_arguments(args, t.line, node)
            elif t.kind == TK_OP and t.text == "[":
                self._advance()
                idx = self._parse_subscript()
                self._expect(TK_OP, "]")
                node = self._pos(_Subscript(obj=node, idx=idx, line=t.line), start)
            elif t.kind == TK_OP and t.text == ".":
                self._advance()
                attr_tok = self._expect(TK_NAME)
                attr = attr_tok.text
                node = self._pos(_Attr(node, attr, t.line), start)
            else:
                break
        return node

    def _parse_atom(self):
        start = self.pos
        return self._pos(self._parse_atom_node(), start)

    def _parse_atom_node(self):
        t = self._peek()
        if t.kind == TK_NUMBER:
            self._advance()
            problem = _number_error(t.text)
            if problem:
                raise self._refuse(t.line, problem)
            clean = t.text.replace("_", "")
            if clean.lower().endswith("j"):
                imag_text = clean[:-1]
                if imag_text == "" or imag_text == "+":
                    imag_text = "1"
                elif imag_text == "-":
                    imag_text = "-1"
                return _ComplexNum(imag_text, t.line)
            low = clean.lower()
            if low.startswith("0x") or low.startswith("0o") or low.startswith("0b"):
                # Hex / octal / binary literal: always an int. A hex literal's
                # 'e'/'E' is a digit (0xDEADBEEF), NOT a float exponent — so the
                # '.'/'e' float test below must not fire for these.
                return _Num(clean, t.line, True)
            if "." in clean or "e" in low:
                return _Num(clean, t.line, False)
            return _Num(clean, t.line, True)
        if t.kind == TK_STRING:
            self._advance()
            strings = [t]
            # Implicit concatenation: ``"foo" "bar"`` / ``"foo" r"bar"``.
            while self._peek().kind == TK_STRING:
                nxt = self._advance()
                strings.append(nxt)
            has_f_string = False
            t_strings = 0
            bytes_literals = 0
            for tok in strings:
                if self._string_is_f(tok.text):
                    has_f_string = True
                elif self._string_is_t(tok.text):
                    t_strings += 1
                elif self._string_is_b(tok.text):
                    bytes_literals += 1
            if t_strings:
                if t_strings != len(strings):
                    raise ParseError(
                        f"{self.filename}:{t.line}: cannot mix t-string literals"
                        " with string or bytes literals"
                    )
                tparts = []
                for tok in strings:
                    tparts.extend(self._parse_fstring_parts(tok.text, tok.line))
                self.template_strings = True
                return _TString(tparts, t.line)
            if bytes_literals and bytes_literals != len(strings):
                raise ParseError(
                    f"{self.filename}:{t.line}: cannot mix bytes and nonbytes literals"
                )
            if has_f_string:
                fparts = []
                for tok in strings:
                    if self._string_is_f(tok.text):
                        fparts.extend(self._parse_fstring_parts(tok.text, tok.line))
                    else:
                        body, is_raw = self._string_piece(tok.text)
                        fparts.append(_FStringText(body, is_raw, tok.line))
                return _FString(fparts, t.line)
            pieces = []
            for tok in strings:
                if bytes_literals and not tok.text.isascii():
                    raise self._refuse(tok.line, "bytes can only contain ASCII literal characters")
                pieces.append(self._string_piece(tok.text))
            if bytes_literals:
                return _Bytes(tuple(pieces), t.line)
            return _Str(tuple(pieces), t.line)
        if t.kind == TK_KEYWORD:
            if t.text == "True":
                self._advance()
                return _Bool(True, t.line)
            if t.text == "False":
                self._advance()
                return _Bool(False, t.line)
            if t.text == "None":
                self._advance()
                return _None(t.line)
        if t.kind == TK_OP and t.text == "...":
            self._advance()
            # The unbindable spelling matches the host parser and keeps
            # the literal distinct from a user binding named Ellipsis.
            return _Name("...", t.line)
        if t.kind == TK_NAME:
            self._advance()
            return _Name(t.text, t.line)
        if t.kind == TK_OP and t.text == "(":
            self._advance()
            if self._accept(TK_OP, ")"):
                return _Tuple(elems=[], line=t.line)
            first = self._parse_list_item()
            # Generator expression: ``(x for y in z)``.
            if self._at_comp_for() and isinstance(first, _Starred):
                comp = self._parse_unpacking_comp("gen", first.value, t.line)
                self._expect(TK_OP, ")")
                return comp
            if self._at_comp_for():
                gens = self._parse_comp_for()
                self._expect(TK_OP, ")")
                return _Comp(kind="gen", elt=first, generators=gens, line=t.line)
            if self._accept(TK_OP, ","):
                elems = [first]
                if self._peek().text != ")":
                    elems.append(self._parse_list_item())
                    while self._accept(TK_OP, ","):
                        if self._peek().text == ")":
                            break
                        elems.append(self._parse_list_item())
                self._expect(TK_OP, ")")
                return _Tuple(elems=elems, line=t.line)
            if isinstance(first, _Starred):
                raise self._refuse(t.line, "cannot use starred expression here")
            self._expect(TK_OP, ")")
            return first
        if t.kind == TK_OP and t.text == "[":
            self._advance()
            if self._accept(TK_OP, "]"):
                return _List(elems=[], line=t.line)
            first = self._parse_list_item()
            # List comprehension: ``[expr for ...]``.
            if self._at_comp_for() and isinstance(first, _Starred):
                comp = self._parse_unpacking_comp("list", first.value, t.line)
                self._expect(TK_OP, "]")
                return comp
            if self._at_comp_for():
                gens = self._parse_comp_for()
                self._expect(TK_OP, "]")
                return _Comp(kind="list", elt=first, generators=gens, line=t.line)
            elems: list = [first]
            while self._accept(TK_OP, ","):
                if self._peek().text == "]":
                    break
                elems.append(self._parse_list_item())
            self._expect(TK_OP, "]")
            return _List(elems=elems, line=t.line)
        if t.kind == TK_OP and t.text == "{":
            self._advance()
            if self._accept(TK_OP, "}"):
                # Empty ``{}`` is a dict literal, not a set.
                return _Dict(keys=[], values=[], line=t.line)
            # ``{*x, ...}`` → set with unpacking. Detect before the
            # generic expression parse because ``*`` isn't valid at
            # _parse_expr's top.
            if (
                self._peek().kind == TK_OP
                and self._peek().text == "*"
                and self._peek(1).text != "*"
            ):
                first = self._parse_list_item()
                if self._at_comp_for():
                    comp = self._parse_unpacking_comp("set", first.value, t.line)
                    self._expect(TK_OP, "}")
                    return comp
                elems = [first]
                while self._accept(TK_OP, ","):
                    if self._peek().text == "}":
                        break
                    elems.append(self._parse_list_item())
                self._expect(TK_OP, "}")
                return _Set(elems=elems, line=t.line)
            # ``{**m}`` → dict. Otherwise parse first expression and
            # look at the next token to decide dict vs set vs comp.
            if self._peek().kind == TK_OP and self._peek().text == "**":
                self._advance()
                val = self._parse_expr()
                if self._at_comp_for():
                    comp = self._parse_unpacking_comp("dict", val, t.line)
                    self._expect(TK_OP, "}")
                    return comp
                keys: list = [None]
                values: list = [val]
                while self._accept(TK_OP, ","):
                    if self._peek().text == "}":
                        break
                    if self._accept(TK_OP, "**"):
                        keys.append(None)
                        values.append(self._parse_expr())
                    else:
                        k = self._parse_dict_key()
                        self._expect(TK_OP, ":")
                        keys.append(k)
                        values.append(self._parse_expr())
                self._expect(TK_OP, "}")
                return _Dict(keys=keys, values=values, line=t.line)
            named = self._peek(1).kind == TK_OP and self._peek(1).text == ":="
            first = self._parse_expr()
            if self._accept(TK_OP, ":"):
                if named:
                    raise ParseError(
                        f"{self.filename}:{t.line}: an assignment expression needs parentheses here")
                # Dict literal or dict comprehension.
                v = self._parse_expr()
                if self._at_comp_for():
                    gens = self._parse_comp_for()
                    self._expect(TK_OP, "}")
                    elt = (first, v)
                    return _Comp(kind="dict", elt=elt, generators=gens, line=t.line)
                keys = [first]
                values = [v]
                while self._accept(TK_OP, ","):
                    if self._peek().text == "}":
                        break
                    if self._accept(TK_OP, "**"):
                        keys.append(None)
                        values.append(self._parse_expr())
                        continue
                    k = self._parse_dict_key()
                    self._expect(TK_OP, ":")
                    keys.append(k)
                    values.append(self._parse_expr())
                self._expect(TK_OP, "}")
                return _Dict(keys=keys, values=values, line=t.line)
            if self._at_comp_for():
                gens = self._parse_comp_for()
                self._expect(TK_OP, "}")
                return _Comp(kind="set", elt=first, generators=gens, line=t.line)
            # Plain set literal.
            elems = [first]
            while self._accept(TK_OP, ","):
                if self._peek().text == "}":
                    break
                elems.append(self._parse_list_item())
            self._expect(TK_OP, "}")
            return _Set(elems=elems, line=t.line)
        raise ParseError(f"{self.filename}:{t.line}:{t.col}: unexpected token {t!r}")

    def _parse_dict_key(self):
        if self._peek(1).kind == TK_OP and self._peek(1).text == ":=":
            raise ParseError(
                f"{self.filename}:{self._peek().line}: an assignment expression needs parentheses here")
        return self._parse_expr()

    def _parse_list_item(self):
        """Element inside ``[...]`` / ``{...}`` / tuple — accepts a
        plain expression or ``*expr`` unpacking (PEP 448)."""
        t = self._peek()
        if t.kind == TK_OP and t.text == "*" and self._peek(1).text != "*":
            start = self.pos
            self._advance()
            val = self._parse_expr()
            return self._pos(_Starred(value=val, is_kw=False, line=t.line), start)
        return self._parse_expr()

    def _at_comp_for(self) -> bool:
        """Whether a comprehension's first clause starts here."""
        t = self._peek()
        if t.kind != TK_KEYWORD:
            return False
        if t.text == "async":
            t = self._peek(1)
            return t.kind == TK_KEYWORD and t.text == "for"
        return t.text == "for"

    def _parse_unpacking_comp(self, kind: str, value: object, line: int) -> _Comp:
        """``[*value for ...]`` or ``{**value for ...}`` (PEP 798), as one more
        clause that iterates ``value`` innermost."""
        gens = self._parse_comp_for()
        name = f"__pcc_unpack_{self._unpack_counter}"
        self._unpack_counter += 1
        if kind == "dict":
            # A plain dict's items: ``**`` decides what a mapping is.
            items = _Call(
                func=_Attr(_Dict(keys=[None], values=[value], line=line), "items", line),
                args=[],
                line=line,
            )
            key = name + "_key"
            target = _Tuple(elems=[_Name(key, line), _Name(name, line)], line=line)
            gens.append((target, items, []))
            return _Comp(
                kind=kind, elt=(_Name(key, line), _Name(name, line)), generators=gens, line=line
            )
        gens.append((_Name(name, line), value, []))
        return _Comp(kind=kind, elt=_Name(name, line), generators=gens, line=line)

    def _parse_comp_for(self) -> list:
        """Parse one or more ``[async] for <target> in <iter> [if <cond>]``
        clauses. An async clause's iterable is a call of ``__async_iter__``,
        which async_generators.py lowers."""
        gens: list = []
        while self._at_comp_for():
            start = self.pos
            line = self._peek().line
            is_async = self._accept(TK_KEYWORD, "async")
            self._advance()
            target = self._parse_for_target()
            self._require_target(target, line)
            self._expect(TK_KEYWORD, "in")
            # Disjunction rather than full expr to avoid swallowing
            # the trailing ``if``/``for``.
            it = self._parse_or()
            if is_async:
                it = self._pos(
                    _Call(func=self._pos(_Name("__async_iter__", line), start), args=[it], line=line), start)
            ifs: list = []
            while self._peek().kind == TK_KEYWORD and self._peek().text == "if":
                self._advance()
                ifs.append(self._parse_or())
            gens.append((target, it, ifs))
        return gens


_BINARY_PRECEDENCE_ITEMS = (
    ("|", 1), ("^", 2), ("&", 3), ("<<", 4), (">>", 4),
    ("+", 5), ("-", 5), ("*", 6), ("/", 6), ("//", 6), ("%", 6), ("@", 6),
)
_BINARY_PRECEDENCE = {
    "|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4,
    "+": 5, "-": 5, "*": 6, "/": 6, "//": 6, "%": 6, "@": 6,
}
_OWNED_BINARY_PRECEDENCE = _BINARY_PRECEDENCE
_OWNED_BINARY_PARSER = Parser
_OWNED_BINARY_LEXER = Lexer
_OWNED_BINARY_TOKEN = Token


def _binary_precedence_hooks():
    # Capture the original producer and all methods whose call count/order
    # the precedence replacement can change, plus its direct atom owner.
    return (
        Parser.__init__, Parser.parse_module, Parser._parse_compare,
        Parser._peek, Parser._advance, Parser._parse_bitor,
        Parser._parse_bitxor, Parser._parse_bitand, Parser._parse_shift,
        Parser._parse_add, Parser._parse_mul, Parser._parse_binary_precedence,
        Parser._parse_unary, Parser._parse_power, Parser._parse_atom_trailer,
        Parser._parse_atom,
        Lexer.__init__, Lexer.tokenize, Lexer._code_at, Lexer._slice,
        Lexer._peek_code, Lexer._peek, Lexer._emit_indent, Lexer._emit_newline,
        Lexer._name_codepoint, Lexer._read_name, Lexer._read_number,
        Lexer._read_string, Lexer._read_op,
    )


_OWNED_BINARY_HOOKS = _binary_precedence_hooks()


def _binary_precedence_route_is_owned(parser, source, filename):
    # Untyped receiver/type check is intentional: a typed narrowed receiver
    # can fold an exact-type predicate and admit a caller's subclass.
    if (type(parser) is not _OWNED_BINARY_PARSER
            or type(source) is not str or type(filename) is not str
            or Parser is not _OWNED_BINARY_PARSER
            or Lexer is not _OWNED_BINARY_LEXER
            or Token is not _OWNED_BINARY_TOKEN
            or _py_lex.Lexer is not _OWNED_BINARY_LEXER
            or _py_lex.Token is not _OWNED_BINARY_TOKEN
            or _BINARY_PRECEDENCE is not _OWNED_BINARY_PRECEDENCE):
        return False
    try:
        current = _binary_precedence_hooks()
        for i in range(len(_OWNED_BINARY_HOOKS)):
            if current[i] is not _OWNED_BINARY_HOOKS[i]:
                return False
        if len(_BINARY_PRECEDENCE) != len(_BINARY_PRECEDENCE_ITEMS):
            return False
        for op, priority in _BINARY_PRECEDENCE_ITEMS:
            if _BINARY_PRECEDENCE.get(op, 0) != priority:
                return False
    except Exception:
        # A substituted or removed hook retains the legacy parser route.
        return False
    return True


def parse(src: str, filename: str = "<input>", keeps_annotations: bool = False) -> _Module:
    parser = Parser(src, filename)
    parser.keeps_annotations = keeps_annotations
    if _binary_precedence_route_is_owned(parser, src, filename):
        parser._owned_binary_precedence = True
    return Parser.parse_module(parser)
