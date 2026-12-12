"""Argument contracts of the per-name native str/bytes method routes.

The codegen calls a native str or bytes helper by method name (for example
``py_str_partition`` for ``text.partition(sep)``). Those helpers trust their
operands: they read a payload without checking its type or the values
CPython rejects (an empty separator, a fill of the wrong length, a byte value
outside ``range(256)``). The type's own member (``py_str_member_call``,
``py_bytes_member_call``) binds and validates every argument the way CPython
does.

``text_method_operands_proven`` is the one gate in front of every such route:
a call takes its native route only when the static operand types (and, for
value-dependent positions, the literal values) prove that CPython would accept
it. Any other call binds the type's member, which raises CPython's error. The
contracts follow the CPython 3.15 method signatures.
"""

from __future__ import annotations

from pcc.frontends.python.py_ast import (
    BoolLit,
    BoolType,
    ByteArrayType,
    BytesLit,
    BytesType,
    Call,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    NoneLit,
    NoneType,
    StrLit,
    StrType,
    TupleExpr,
    TupleType,
)

# Operand kinds. "Text" is the receiver's own family: str for str, and
# bytes or bytearray for bytes and bytearray.
TEXT = "text"                # a text value
CHARS = "chars"              # text or None
PREFIX = "prefix"            # text or a tuple of text
SEP = "sep"                  # a non-empty text literal
FILL = "fill"                # a text literal of length one
ITEMS = "items"              # a list or tuple (str: py_str_join checks each
                             # item; bytes: of statically bytes-like items)
SUB = "sub"                  # text; for bytes also an int literal in range(256)
INDEX = "index"              # an int or bool
BOUND = "bound"              # an int, bool or None
CHECKED = "checked"          # any value: the route's runtime helper raises
                             # CPython's error itself (codec names; split
                             # separators, which must be None or non-empty;
                             # str.translate tables, looked up per character)
BYTES_TABLE = "bytes_table"  # a bytes value (its length is checked at run time)

_NO_ARGS = ((), 0, frozenset())
# A route that binds and validates every argument itself.
ROUTE_BINDS = None


def _contract(parameters, required=None, keywords=()):
    """``(names and kinds, required positional count, keyword names)``."""
    count = len(parameters) if required is None else required
    return tuple(parameters), count, frozenset(keywords)


_FIND = _contract((("sub", SUB), ("start", BOUND), ("end", BOUND)), 1)
_AFFIX_MATCH = _contract((("prefix", PREFIX), ("start", BOUND), ("end", BOUND)), 1)
_JUSTIFY = _contract((("width", INDEX), ("fillchar", FILL)), 1)
_STRIP = _contract((("chars", CHARS),), 0)
_SPLIT = _contract((("sep", CHECKED), ("maxsplit", INDEX)), 0, ("sep", "maxsplit"))
_PARTITION = _contract((("sep", SEP),))
_AFFIX = _contract((("affix", TEXT),))
_REPLACE = _contract((("old", TEXT), ("new", TEXT), ("count", INDEX)), 2, ("count",))
_JOIN = _contract((("iterable", ITEMS),))
_ZFILL = _contract((("width", INDEX),))
_EXPANDTABS = _contract((("tabsize", INDEX),), 0, ("tabsize",))
_SPLITLINES = _contract((("keepends", INDEX),), 0, ("keepends",))
_CODEC = _contract((("encoding", CHECKED), ("errors", CHECKED)), 0, ("encoding", "errors"))

_SHARED_CONTRACTS = {
    "upper": _NO_ARGS,
    "lower": _NO_ARGS,
    "capitalize": _NO_ARGS,
    "swapcase": _NO_ARGS,
    "title": _NO_ARGS,
    "isdigit": _NO_ARGS,
    "isalpha": _NO_ARGS,
    "isspace": _NO_ARGS,
    "isalnum": _NO_ARGS,
    "isupper": _NO_ARGS,
    "islower": _NO_ARGS,
    "isascii": _NO_ARGS,
    "istitle": _NO_ARGS,
    "strip": _STRIP,
    "lstrip": _STRIP,
    "rstrip": _STRIP,
    "split": _SPLIT,
    "rsplit": _SPLIT,
    "partition": _PARTITION,
    "rpartition": _PARTITION,
    "removeprefix": _AFFIX,
    "removesuffix": _AFFIX,
    "rjust": _JUSTIFY,
    "ljust": _JUSTIFY,
    "center": _JUSTIFY,
    "zfill": _ZFILL,
    "expandtabs": _EXPANDTABS,
    "join": _JOIN,
    "replace": _REPLACE,
    "find": _FIND,
    "rfind": _FIND,
    "count": _FIND,
    "index": _FIND,
    "rindex": _FIND,
    "startswith": _AFFIX_MATCH,
    "endswith": _AFFIX_MATCH,
    "splitlines": _SPLITLINES,
}

STR_METHOD_CONTRACTS = {
    **_SHARED_CONTRACTS,
    "casefold": _NO_ARGS,
    "isidentifier": _NO_ARGS,
    "isprintable": _NO_ARGS,
    "isnumeric": _NO_ARGS,
    "isdecimal": _NO_ARGS,
    "translate": _contract((("table", CHECKED),)),
    # The encode route binds encoding and errors itself and raises CPython's
    # TypeError for a duplicate, unknown or excess argument and a non-str
    # name (py_str_encode_with_encoding).
    "encode": ROUTE_BINDS,
}

BYTES_METHOD_CONTRACTS = {
    **_SHARED_CONTRACTS,
    "decode": _CODEC,
    # The native hex route serves the plain call; a separator binds the
    # member, which checks its length, its ASCII range and bytes_per_sep.
    "hex": _NO_ARGS,
    "translate": _contract((("table", BYTES_TABLE), ("delete", TEXT)), 1, ("delete",)),
    # py_bytes_split_full checks the separator's type and emptiness and
    # converts maxsplit with __index__; the route binds both keywords.
    "split": ROUTE_BINDS,
    "rsplit": ROUTE_BINDS,
}


def _is_text_type(ty, family: str) -> bool:
    if family == "str":
        return isinstance(ty, StrType)
    return isinstance(ty, (BytesType, ByteArrayType))


def _text_literal(expr, family: str):
    if family == "str":
        return expr.value if isinstance(expr, StrLit) else None
    return expr.value if isinstance(expr, BytesLit) else None


def _is_text(expr, family: str) -> bool:
    if _text_literal(expr, family) is not None:
        return True
    return _is_text_type(getattr(expr, "ty", None), family)


def _is_none(expr) -> bool:
    return isinstance(expr, NoneLit) or isinstance(getattr(expr, "ty", None), NoneType)


def _is_index(expr) -> bool:
    if isinstance(expr, (IntLit, BoolLit)):
        return True
    return isinstance(getattr(expr, "ty", None), (IntType, BoolType))


def _text_items(expr, family: str) -> bool:
    if family == "str":
        # py_str_join raises CPython's "sequence item N: expected str
        # instance" itself, but reads nothing other than a list or tuple.
        return (isinstance(expr, (ListExpr, TupleExpr))
                or isinstance(getattr(expr, "ty", None), (ListType, TupleType)))
    if isinstance(expr, (ListExpr, TupleExpr)):
        return all(_is_text(item, family) for item in expr.elems)
    ty = getattr(expr, "ty", None)
    if isinstance(ty, ListType):
        return _is_text_type(ty.elem, family)
    if isinstance(ty, TupleType):
        return all(_is_text_type(item, family) for item in ty.elems)
    return False


def _operand_meets(expr, kind: str, family: str) -> bool:
    if kind == TEXT:
        return _is_text(expr, family)
    if kind == CHARS:
        return _is_none(expr) or _is_text(expr, family)
    if kind == PREFIX:
        if isinstance(expr, TupleExpr):
            return bool(expr.elems) and all(_is_text(item, family) for item in expr.elems)
        ty = getattr(expr, "ty", None)
        if isinstance(ty, TupleType):
            return bool(ty.elems) and all(_is_text_type(item, family) for item in ty.elems)
        return _is_text(expr, family)
    if kind == SEP:
        literal = _text_literal(expr, family)
        return literal is not None and len(literal) > 0
    if kind == FILL:
        literal = _text_literal(expr, family)
        return literal is not None and len(literal) == 1
    if kind == ITEMS:
        return _text_items(expr, family)
    if kind == SUB:
        if family == "bytes" and isinstance(expr, IntLit):
            return isinstance(expr.value, int) and 0 <= expr.value < 256
        return _is_text(expr, family)
    if kind == INDEX:
        return _is_index(expr)
    if kind == BOUND:
        return _is_none(expr) or _is_index(expr)
    if kind == CHECKED:
        return True
    if kind == BYTES_TABLE:
        return _is_text_type(getattr(expr, "ty", None), "bytes") or isinstance(expr, BytesLit)
    raise AssertionError("unknown text operand kind: " + kind)


def text_method_operands_proven(expr: Call, family: str) -> bool:
    """True when the native route may serve ``expr`` without validation.

    ``family`` is ``"str"`` or ``"bytes"`` (bytes and bytearray). A method
    name without a contract has no per-name route of this family, and a
    ``ROUTE_BINDS`` route validates its own arguments: both are left to their
    own lowering. The caller first sends a call with unpacked operands to the
    generic call, which binds them."""
    contracts = STR_METHOD_CONTRACTS if family == "str" else BYTES_METHOD_CONTRACTS
    contract = contracts.get(expr.func.name, ROUTE_BINDS)
    if contract is ROUTE_BINDS:
        return True
    parameters, required, keywords = contract
    arguments = tuple(expr.args)
    if len(arguments) > len(parameters):
        return False
    supplied = len(arguments)
    kinds = dict(parameters)
    for argument, (_name, kind) in zip(arguments, parameters):
        if not _operand_meets(argument, kind, family):
            return False
    named = set()
    for name, value in expr.kwargs or ():
        if name is None or name not in keywords or name in named:
            return False
        position = [entry[0] for entry in parameters].index(name)
        if position < len(arguments):
            return False
        if not _operand_meets(value, kinds[name], family):
            return False
        named.add(name)
    if supplied < required:
        missing = [entry[0] for entry in parameters[supplied:required]]
        if any(name not in named for name in missing):
            return False
    return True

