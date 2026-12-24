"""The abstract syntax tree of Python source.

``parse`` reads source text with the parser in :mod:`_ast_parser` and builds
the node classes defined here, with CPython 3.15's fields and positions. The
visitors, ``walk``, ``dump`` and the position helpers follow CPython.

``literal_eval`` of a string reads the literal grammar CPython's
``literal_eval`` accepts: numbers (underscores, 0x/0o/0b prefixes, floats,
imaginary numbers, ``real +/- imag`` complex, one sign on a number), str and
bytes literals (prefixes, escapes, implicit concatenation), True/False/None,
tuples, lists, sets (and ``set()``) and dicts. It also takes the node of such
an expression. Anything else raises ``ValueError`` or ``SyntaxError``; nothing
is evaluated approximately. In a string, ``\\N{...}`` escapes are rejected.

Not provided: ``unparse``, type comments, older feature versions, optimized
trees, and ``compile`` of a tree.
"""
from __future__ import annotations

PyCF_ONLY_AST = 0x400
PyCF_TYPE_COMMENTS = 0x1000
PyCF_ALLOW_TOP_LEVEL_AWAIT = 0x2000
PyCF_OPTIMIZED_AST = 0x8400

_POSITION = ("lineno", "col_offset", "end_lineno", "end_col_offset")


class AST:
    """A node. ``_fields`` names its children in order.

    A list field left out starts empty, an optional one is None and ``ctx`` is
    ``Load()``; every other field is required.
    """

    _fields = __match_args__ = ()
    _attributes = ()
    _list_fields = ()
    _optional_fields = ()

    def __init__(self, *args, **kwargs):
        fields = self._fields
        kind = type(self).__name__
        if len(args) > len(fields):
            raise TypeError(
                f"{kind} constructor takes at most "
                f"{len(fields)} positional argument{'' if len(fields) == 1 else 's'}"
            )
        index = 0
        for value in args:
            name = fields[index]
            if name in kwargs:
                raise TypeError(f"ast.{kind} got multiple values for argument {name!r}")
            setattr(self, name, value)
            index += 1
        missing = []
        for name in fields[index:]:
            if name in kwargs:
                continue
            if name in self._list_fields:
                setattr(self, name, [])
            elif name in self._optional_fields:
                setattr(self, name, None)
            elif name == "ctx":
                self.ctx = Load()
            else:
                missing.append(repr(name))
        for name, value in kwargs.items():
            if name not in fields and name not in self._attributes:
                raise TypeError(
                    f"ast.{kind}.__init__ got an unexpected keyword argument {name!r}"
                )
            setattr(self, name, value)
        if missing:
            plural = "" if len(missing) == 1 else "s"
            if len(missing) < 3:
                shown = " and ".join(missing)
            else:
                shown = ", ".join(missing[:-1]) + ", and " + missing[-1]
            raise TypeError(
                f"ast.{kind}.__init__ missing {len(missing)} required "
                f"positional argument{plural}: {shown}"
            )

    def __repr__(self):
        return _short_repr(self, 3)


def _short_repr(value, depth):
    """A node with every field, cut off below ``depth`` levels as CPython does."""
    if isinstance(value, AST):
        if depth <= 0:
            return type(value).__name__ + "(...)"
        parts = []
        for name in value._fields:
            parts.append(name + "=" + _short_repr(getattr(value, name), depth - 1))
        return type(value).__name__ + "(" + ", ".join(parts) + ")"
    if isinstance(value, list):
        if len(value) > 2:
            shown = [_short_repr(value[0], depth), "...", _short_repr(value[-1], depth)]
        else:
            shown = [_short_repr(item, depth) for item in value]
        return "[" + ", ".join(shown) + "]"
    return repr(value)


class mod(AST):
    pass


class Module(mod):
    _fields = __match_args__ = ("body", "type_ignores")
    _list_fields = ("body", "type_ignores")


class Interactive(mod):
    _fields = __match_args__ = ("body",)
    _list_fields = ("body",)


class Expression(mod):
    _fields = __match_args__ = ("body",)


class FunctionType(mod):
    _fields = __match_args__ = ("argtypes", "returns")
    _list_fields = ("argtypes",)


class stmt(AST):
    _attributes = _POSITION


class FunctionDef(stmt):
    _fields = __match_args__ = ("name", "args", "body", "decorator_list", "returns", "type_comment", "type_params")
    _list_fields = ("body", "decorator_list", "type_params")
    _optional_fields = ("returns", "type_comment")


class AsyncFunctionDef(stmt):
    _fields = __match_args__ = ("name", "args", "body", "decorator_list", "returns", "type_comment", "type_params")
    _list_fields = ("body", "decorator_list", "type_params")
    _optional_fields = ("returns", "type_comment")


class ClassDef(stmt):
    _fields = __match_args__ = ("name", "bases", "keywords", "body", "decorator_list", "type_params")
    _list_fields = ("bases", "keywords", "body", "decorator_list", "type_params")


class Return(stmt):
    _fields = __match_args__ = ("value",)
    _optional_fields = ("value",)


class Delete(stmt):
    _fields = __match_args__ = ("targets",)
    _list_fields = ("targets",)


class Assign(stmt):
    _fields = __match_args__ = ("targets", "value", "type_comment")
    _list_fields = ("targets",)
    _optional_fields = ("type_comment",)


class TypeAlias(stmt):
    _fields = __match_args__ = ("name", "type_params", "value")
    _list_fields = ("type_params",)


class AugAssign(stmt):
    _fields = __match_args__ = ("target", "op", "value")


class AnnAssign(stmt):
    _fields = __match_args__ = ("target", "annotation", "value", "simple")
    _optional_fields = ("value",)


class For(stmt):
    _fields = __match_args__ = ("target", "iter", "body", "orelse", "type_comment")
    _list_fields = ("body", "orelse")
    _optional_fields = ("type_comment",)


class AsyncFor(stmt):
    _fields = __match_args__ = ("target", "iter", "body", "orelse", "type_comment")
    _list_fields = ("body", "orelse")
    _optional_fields = ("type_comment",)


class While(stmt):
    _fields = __match_args__ = ("test", "body", "orelse")
    _list_fields = ("body", "orelse")


class If(stmt):
    _fields = __match_args__ = ("test", "body", "orelse")
    _list_fields = ("body", "orelse")


class With(stmt):
    _fields = __match_args__ = ("items", "body", "type_comment")
    _list_fields = ("items", "body")
    _optional_fields = ("type_comment",)


class AsyncWith(stmt):
    _fields = __match_args__ = ("items", "body", "type_comment")
    _list_fields = ("items", "body")
    _optional_fields = ("type_comment",)


class Match(stmt):
    _fields = __match_args__ = ("subject", "cases")
    _list_fields = ("cases",)


class Raise(stmt):
    _fields = __match_args__ = ("exc", "cause")
    _optional_fields = ("exc", "cause")


class Try(stmt):
    _fields = __match_args__ = ("body", "handlers", "orelse", "finalbody")
    _list_fields = ("body", "handlers", "orelse", "finalbody")


class TryStar(stmt):
    _fields = __match_args__ = ("body", "handlers", "orelse", "finalbody")
    _list_fields = ("body", "handlers", "orelse", "finalbody")


class Assert(stmt):
    _fields = __match_args__ = ("test", "msg")
    _optional_fields = ("msg",)


class Import(stmt):
    _fields = __match_args__ = ("names", "is_lazy")
    _list_fields = ("names",)
    _optional_fields = ("is_lazy",)


class ImportFrom(stmt):
    _fields = __match_args__ = ("module", "names", "level", "is_lazy")
    _list_fields = ("names",)
    _optional_fields = ("module", "level", "is_lazy")


class Global(stmt):
    _fields = __match_args__ = ("names",)
    _list_fields = ("names",)


class Nonlocal(stmt):
    _fields = __match_args__ = ("names",)
    _list_fields = ("names",)


class Expr(stmt):
    _fields = __match_args__ = ("value",)


class Pass(stmt):
    pass


class Break(stmt):
    pass


class Continue(stmt):
    pass


class expr(AST):
    _attributes = _POSITION


class BoolOp(expr):
    _fields = __match_args__ = ("op", "values")
    _list_fields = ("values",)


class NamedExpr(expr):
    _fields = __match_args__ = ("target", "value")


class BinOp(expr):
    _fields = __match_args__ = ("left", "op", "right")


class UnaryOp(expr):
    _fields = __match_args__ = ("op", "operand")


class Lambda(expr):
    _fields = __match_args__ = ("args", "body")


class IfExp(expr):
    _fields = __match_args__ = ("test", "body", "orelse")


class Dict(expr):
    _fields = __match_args__ = ("keys", "values")
    _list_fields = ("keys", "values")


class Set(expr):
    _fields = __match_args__ = ("elts",)
    _list_fields = ("elts",)


class ListComp(expr):
    _fields = __match_args__ = ("elt", "generators")
    _list_fields = ("generators",)


class SetComp(expr):
    _fields = __match_args__ = ("elt", "generators")
    _list_fields = ("generators",)


class DictComp(expr):
    _fields = __match_args__ = ("key", "value", "generators")
    _list_fields = ("generators",)
    _optional_fields = ("value",)


class GeneratorExp(expr):
    _fields = __match_args__ = ("elt", "generators")
    _list_fields = ("generators",)


class Await(expr):
    _fields = __match_args__ = ("value",)


class Yield(expr):
    _fields = __match_args__ = ("value",)
    _optional_fields = ("value",)


class YieldFrom(expr):
    _fields = __match_args__ = ("value",)


class Compare(expr):
    _fields = __match_args__ = ("left", "ops", "comparators")
    _list_fields = ("ops", "comparators")


class Call(expr):
    _fields = __match_args__ = ("func", "args", "keywords")
    _list_fields = ("args", "keywords")


class FormattedValue(expr):
    _fields = __match_args__ = ("value", "conversion", "format_spec")
    _optional_fields = ("format_spec",)


class Interpolation(expr):
    _fields = __match_args__ = ("value", "str", "conversion", "format_spec")
    _optional_fields = ("format_spec",)


class JoinedStr(expr):
    _fields = __match_args__ = ("values",)
    _list_fields = ("values",)


class TemplateStr(expr):
    _fields = __match_args__ = ("values",)
    _list_fields = ("values",)


class Constant(expr):
    _fields = __match_args__ = ("value", "kind")
    _optional_fields = ("kind",)


class Attribute(expr):
    _fields = __match_args__ = ("value", "attr", "ctx")


class Subscript(expr):
    _fields = __match_args__ = ("value", "slice", "ctx")


class Starred(expr):
    _fields = __match_args__ = ("value", "ctx")


class Name(expr):
    _fields = __match_args__ = ("id", "ctx")


class List(expr):
    _fields = __match_args__ = ("elts", "ctx")
    _list_fields = ("elts",)


class Tuple(expr):
    _fields = __match_args__ = ("elts", "ctx")
    _list_fields = ("elts",)


class Slice(expr):
    _fields = __match_args__ = ("lower", "upper", "step")
    _optional_fields = ("lower", "upper", "step")


class expr_context(AST):
    pass


class Load(expr_context):
    pass


class Store(expr_context):
    pass


class Del(expr_context):
    pass


class boolop(AST):
    pass


class And(boolop):
    pass


class Or(boolop):
    pass


class operator(AST):
    pass


class Add(operator):
    pass


class Sub(operator):
    pass


class Mult(operator):
    pass


class MatMult(operator):
    pass


class Div(operator):
    pass


class Mod(operator):
    pass


class Pow(operator):
    pass


class LShift(operator):
    pass


class RShift(operator):
    pass


class BitOr(operator):
    pass


class BitXor(operator):
    pass


class BitAnd(operator):
    pass


class FloorDiv(operator):
    pass


class unaryop(AST):
    pass


class Invert(unaryop):
    pass


class Not(unaryop):
    pass


class UAdd(unaryop):
    pass


class USub(unaryop):
    pass


class cmpop(AST):
    pass


class Eq(cmpop):
    pass


class NotEq(cmpop):
    pass


class Lt(cmpop):
    pass


class LtE(cmpop):
    pass


class Gt(cmpop):
    pass


class GtE(cmpop):
    pass


class Is(cmpop):
    pass


class IsNot(cmpop):
    pass


class In(cmpop):
    pass


class NotIn(cmpop):
    pass


class comprehension(AST):
    _fields = __match_args__ = ("target", "iter", "ifs", "is_async")
    _list_fields = ("ifs",)


class excepthandler(AST):
    _attributes = _POSITION


class ExceptHandler(excepthandler):
    _fields = __match_args__ = ("type", "name", "body")
    _list_fields = ("body",)
    _optional_fields = ("type", "name")


class arguments(AST):
    _fields = __match_args__ = ("posonlyargs", "args", "vararg", "kwonlyargs", "kw_defaults", "kwarg", "defaults")
    _list_fields = ("posonlyargs", "args", "kwonlyargs", "kw_defaults", "defaults")
    _optional_fields = ("vararg", "kwarg")


class arg(AST):
    _fields = __match_args__ = ("arg", "annotation", "type_comment")
    _optional_fields = ("annotation", "type_comment")
    _attributes = _POSITION


class keyword(AST):
    _fields = __match_args__ = ("arg", "value")
    _optional_fields = ("arg",)
    _attributes = _POSITION


class alias(AST):
    _fields = __match_args__ = ("name", "asname")
    _optional_fields = ("asname",)
    _attributes = _POSITION


class withitem(AST):
    _fields = __match_args__ = ("context_expr", "optional_vars")
    _optional_fields = ("optional_vars",)


class match_case(AST):
    _fields = __match_args__ = ("pattern", "guard", "body")
    _list_fields = ("body",)
    _optional_fields = ("guard",)


class pattern(AST):
    _attributes = _POSITION


class MatchValue(pattern):
    _fields = __match_args__ = ("value",)


class MatchSingleton(pattern):
    _fields = __match_args__ = ("value",)


class MatchSequence(pattern):
    _fields = __match_args__ = ("patterns",)
    _list_fields = ("patterns",)


class MatchMapping(pattern):
    _fields = __match_args__ = ("keys", "patterns", "rest")
    _list_fields = ("keys", "patterns")
    _optional_fields = ("rest",)


class MatchClass(pattern):
    _fields = __match_args__ = ("cls", "patterns", "kwd_attrs", "kwd_patterns")
    _list_fields = ("patterns", "kwd_attrs", "kwd_patterns")


class MatchStar(pattern):
    _fields = __match_args__ = ("name",)
    _optional_fields = ("name",)


class MatchAs(pattern):
    _fields = __match_args__ = ("pattern", "name")
    _optional_fields = ("pattern", "name")


class MatchOr(pattern):
    _fields = __match_args__ = ("patterns",)
    _list_fields = ("patterns",)


class type_ignore(AST):
    pass


class TypeIgnore(type_ignore):
    _fields = __match_args__ = ("lineno", "tag")


class type_param(AST):
    _attributes = _POSITION


class TypeVar(type_param):
    _fields = __match_args__ = ("name", "bound", "default_value")
    _optional_fields = ("bound", "default_value")


class ParamSpec(type_param):
    _fields = __match_args__ = ("name", "default_value")
    _optional_fields = ("default_value",)


class TypeVarTuple(type_param):
    _fields = __match_args__ = ("name", "default_value")
    _optional_fields = ("default_value",)


# -- reading and walking trees ---------------------------------------------------


def parse(source, filename="<unknown>", mode="exec", *,
          type_comments=False, feature_version=None, optimize=-1, module=None):
    """The tree of ``source``: a Module, or an Expression in mode ``"eval"``."""
    if type_comments or feature_version is not None or optimize > 0:
        raise NotImplementedError(
            "ast.parse does not support type_comments, feature_version or optimize"
        )
    from _ast_parser import parse_source

    return parse_source(source, filename, mode, 0, module)


def iter_fields(node):
    """The ``(name, value)`` pairs of the fields that are set."""
    for name in node._fields:
        try:
            yield name, getattr(node, name)
        except AttributeError:
            pass


def iter_child_nodes(node):
    for _, value in iter_fields(node):
        if isinstance(value, AST):
            yield value
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, AST):
                    yield item


def walk(node):
    """``node`` and everything under it, level by level."""
    todo = [node]
    index = 0
    while index < len(todo):
        current = todo[index]
        index += 1
        todo.extend(iter_child_nodes(current))
        yield current


class NodeVisitor:
    """Calls ``visit_<class name>`` for a node, or visits its children."""

    def visit(self, node):
        visitor = getattr(self, "visit_" + type(node).__name__, None)
        if visitor is None:
            return self.generic_visit(node)
        return visitor(node)

    def generic_visit(self, node):
        for _, value in iter_fields(node):
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, AST):
                        self.visit(item)
            elif isinstance(value, AST):
                self.visit(value)


class NodeTransformer(NodeVisitor):
    """A visitor whose results replace the visited nodes; None removes one."""

    def generic_visit(self, node):
        for name, old in list(iter_fields(node)):
            if isinstance(old, list):
                new = []
                for item in old:
                    if isinstance(item, AST):
                        item = self.visit(item)
                        if item is None:
                            continue
                        if not isinstance(item, AST):
                            new.extend(item)
                            continue
                    new.append(item)
                old[:] = new
            elif isinstance(old, AST):
                new = self.visit(old)
                if new is None:
                    delattr(node, name)
                else:
                    setattr(node, name, new)
        return node


def copy_location(new_node, old_node):
    for name in _POSITION:
        if name in old_node._attributes and name in new_node._attributes:
            value = getattr(old_node, name, None)
            if value is not None or (hasattr(old_node, name) and name.startswith("end_")):
                setattr(new_node, name, value)
    return new_node


def fix_missing_locations(node):
    """Give nodes without a position the one of their parent."""
    def fix(node, lineno, col_offset, end_lineno, end_col_offset):
        if "lineno" in node._attributes:
            if not hasattr(node, "lineno"):
                node.lineno = lineno
            else:
                lineno = node.lineno
            if getattr(node, "end_lineno", None) is None:
                node.end_lineno = end_lineno
            else:
                end_lineno = node.end_lineno
            if not hasattr(node, "col_offset"):
                node.col_offset = col_offset
            else:
                col_offset = node.col_offset
            if getattr(node, "end_col_offset", None) is None:
                node.end_col_offset = end_col_offset
            else:
                end_col_offset = node.end_col_offset
        for child in iter_child_nodes(node):
            fix(child, lineno, col_offset, end_lineno, end_col_offset)

    fix(node, 1, 0, 1, 0)
    return node


def _dump(node, annotate_fields, include_attributes, indent, show_empty, level):
    """The text of ``node`` and whether it is short enough to share a line."""
    prefix = ""
    separator = ", "
    if indent is not None:
        level += 1
        prefix = "\n" + indent * level
        separator = ",\n" + indent * level
    if isinstance(node, list):
        if not node:
            return "[]", True
        items = [
            _dump(item, annotate_fields, include_attributes, indent, show_empty, level)[0]
            for item in node
        ]
        return "[" + prefix + separator.join(items) + "]", False
    if not isinstance(node, AST):
        return repr(node), True
    parts = []
    skipped = []
    simple = True
    keywords = annotate_fields
    for name in node._fields:
        if not hasattr(node, name):
            keywords = True
            continue
        value = getattr(node, name)
        if value is None and name in node._optional_fields:
            keywords = True
            continue
        if not show_empty:
            if isinstance(value, list) and not value and name in node._list_fields:
                if not keywords:
                    skipped.append("[]")
                continue
            if name == "ctx" and isinstance(value, Load):
                if not keywords:
                    skipped.append("Load()")
                continue
            if not keywords:
                parts.extend(skipped)
                skipped = []
        text, short = _dump(
            value, annotate_fields, include_attributes, indent, show_empty, level
        )
        simple = simple and short
        parts.append(name + "=" + text if keywords else text)
    if include_attributes:
        for name in node._attributes:
            value = getattr(node, name, None)
            if value is not None:
                parts.append(name + "=" + repr(value))
    name = type(node).__name__
    if simple and len(parts) <= 3:
        return name + "(" + ", ".join(parts) + ")", not parts
    return name + "(" + prefix + separator.join(parts) + ")", False


def dump(node, annotate_fields=True, include_attributes=False, *,
         color=False, indent=None, show_empty=False):
    """The tree as constructor calls. ``color`` has no effect."""
    if not isinstance(node, AST):
        raise TypeError("expected AST, got %r" % type(node).__name__)
    if indent is not None and not isinstance(indent, str):
        indent = " " * indent
    return _dump(node, annotate_fields, include_attributes, indent, show_empty, 0)[0]


def get_docstring(node, clean=True):
    if not isinstance(node, (AsyncFunctionDef, FunctionDef, ClassDef, Module)):
        raise TypeError("%r can't have docstrings" % type(node).__name__)
    if not (node.body and isinstance(node.body[0], Expr)):
        return None
    value = node.body[0].value
    if not (isinstance(value, Constant) and isinstance(value.value, str)):
        return None
    if clean:
        import inspect

        return inspect.cleandoc(value.value)
    return value.value


# -- literals --------------------------------------------------------------------


def _literal_number(node):
    if isinstance(node, Constant) and type(node.value) in (int, float, complex):
        return node.value
    raise _malformed_node(node)


def _literal_signed(node):
    if isinstance(node, UnaryOp) and isinstance(node.op, (UAdd, USub)):
        operand = node.operand
        if isinstance(operand, Constant) and type(operand.value) in (int, float, complex):
            return +operand.value if isinstance(node.op, UAdd) else -operand.value
    return _literal_number(node)


def _malformed_node(node):
    if node is None:
        return ValueError("malformed node or string: None")
    where = f" on line {node.lineno}" if getattr(node, "lineno", None) else ""
    return ValueError(f"malformed node or string{where}: {node!r}")


def _literal_node(node):
    """The value of an expression made of literals."""
    if isinstance(node, Constant):
        return node.value
    if isinstance(node, Tuple):
        return tuple([_literal_node(item) for item in node.elts])
    if isinstance(node, List):
        return [_literal_node(item) for item in node.elts]
    if isinstance(node, Set):
        return set([_literal_node(item) for item in node.elts])
    if isinstance(node, Dict):
        if len(node.keys) != len(node.values):
            raise _malformed_node(node)
        result = {}
        for index in range(len(node.keys)):
            key = _literal_node(node.keys[index])
            result[key] = _literal_node(node.values[index])
        return result
    if isinstance(node, Call):
        if (isinstance(node.func, Name) and node.func.id == "set"
                and not node.args and not node.keywords):
            return set()
        raise _malformed_node(node)
    if isinstance(node, BinOp) and isinstance(node.op, (Add, Sub)):
        left = _literal_signed(node.left)
        right = _literal_number(node.right)
        if isinstance(left, (int, float)) and isinstance(right, complex):
            return left + right if isinstance(node.op, Add) else left - right
    return _literal_signed(node)


def _malformed_literal():
    raise ValueError("malformed node or string")


_SIMPLE_ESCAPES = {
    "\\": "\\", "'": "'", '"': '"', "a": "\x07", "b": "\x08",
    "f": "\x0c", "n": "\n", "r": "\r", "t": "\t", "v": "\x0b",
}
_HEX_DIGITS = "0123456789abcdefABCDEF"


class _Reader:
    def __init__(self, text):
        self.text = text
        self.pos = 0
        # Inside brackets a newline is whitespace, as for the tokenizer.
        self.depth = 0

    def skip_space(self):
        text = self.text
        n = len(text)
        while self.pos < n:
            ch = text[self.pos]
            if ch == " " or ch == "\t" or ch == "\x0c":
                self.pos += 1
            elif ch == "\\" and self.pos + 1 < n and text[self.pos + 1] == "\n":
                self.pos += 2
            elif (ch == "\n" or ch == "\r") and self.depth > 0:
                self.pos += 1
            elif ch == "#":
                while self.pos < n and text[self.pos] != "\n":
                    self.pos += 1
            else:
                return

    def peek(self):
        self.skip_space()
        if self.pos < len(self.text):
            return self.text[self.pos]
        return ""

    def take(self, expected):
        if self.peek() != expected:
            raise SyntaxError("invalid syntax")
        self.pos += 1


def _is_digit(ch):
    return "0" <= ch <= "9"


def _is_name_char(ch):
    return ch == "_" or ("a" <= ch <= "z") or ("A" <= ch <= "Z") or _is_digit(ch)


def _is_hex(ch):
    return ch in _HEX_DIGITS


def _is_octal(ch):
    return "0" <= ch <= "7"


def _is_binary(ch):
    return ch == "0" or ch == "1"


def _digit_part(text, pos, digit_ok):
    """End of ``digit (["_"] digit)*`` starting at ``pos`` (``pos`` if none)."""
    n = len(text)
    if pos >= n or not digit_ok(text[pos]):
        return pos
    pos += 1
    while pos < n:
        if digit_ok(text[pos]):
            pos += 1
        elif text[pos] == "_" and pos + 1 < n and digit_ok(text[pos + 1]):
            pos += 2
        else:
            return pos
    return pos


def _read_number(reader):
    text = reader.text
    n = len(text)
    start = reader.pos
    if start + 1 < n and text[start] == "0" and text[start + 1] in "xXoObB":
        kind = text[start + 1].lower()
        pos = start + 2
        if pos < n and text[pos] == "_":
            pos += 1
        if kind == "x":
            end = _digit_part(text, pos, _is_hex)
        elif kind == "o":
            end = _digit_part(text, pos, _is_octal)
        else:
            end = _digit_part(text, pos, _is_binary)
        if end == pos or (end < n and _is_name_char(text[end])):
            raise SyntaxError("invalid " + kind + " literal")
        reader.pos = end
        return int(text[start:end], 0)
    pos = _digit_part(text, start, _is_digit)
    integer_end = pos
    is_float = False
    if pos < n and text[pos] == ".":
        is_float = True
        pos = _digit_part(text, pos + 1, _is_digit)
        if integer_end == start and pos == integer_end + 1:
            raise SyntaxError("invalid syntax")
    elif pos == start:
        raise SyntaxError("invalid syntax")
    if pos < n and (text[pos] == "e" or text[pos] == "E"):
        exp = pos + 1
        if exp < n and (text[exp] == "+" or text[exp] == "-"):
            exp += 1
        end = _digit_part(text, exp, _is_digit)
        if end == exp:
            raise SyntaxError("invalid float literal")
        pos = end
        is_float = True
    imaginary = pos < n and (text[pos] == "j" or text[pos] == "J")
    token = text[start:pos]
    if imaginary:
        pos += 1
    if pos < n and _is_name_char(text[pos]):
        raise SyntaxError("invalid decimal literal")
    reader.pos = pos
    if imaginary:
        return complex(0.0, float(token))
    if is_float:
        return float(token)
    digits = token.replace("_", "")
    if len(digits) > 1 and digits[0] == "0" and digits.strip("0") != "":
        raise SyntaxError("leading zeros in decimal integer literals are not permitted")
    return int(digits)


def _is_real(value):
    return (isinstance(value, int) or isinstance(value, float)) and not isinstance(value, bool)


def _parse_signed_or_number(reader):
    """A number with at most one sign, then an optional ``+/- imag`` term."""
    sign = ""
    ch = reader.peek()
    if ch == "+" or ch == "-":
        sign = ch
        reader.pos += 1
        ch = reader.peek()
    if not (_is_digit(ch) or ch == "."):
        _malformed_literal()
    value = _read_number(reader)
    if sign == "-":
        value = -value
    nxt = reader.peek()
    if nxt == "+" or nxt == "-":
        if not _is_real(value):
            _malformed_literal()
        reader.pos += 1
        ch = reader.peek()
        if not (_is_digit(ch) or ch == "."):
            _malformed_literal()
        imag = _read_number(reader)
        if not isinstance(imag, complex):
            _malformed_literal()
        if nxt == "+":
            return value + imag
        return value - imag
    return value


def _string_prefix(reader):
    """Length of a str/bytes literal prefix at the cursor, or -1."""
    text = reader.text
    pos = reader.pos
    n = len(text)
    end = pos
    while end < n and end - pos < 2 and text[end] in "rRbBuU":
        end += 1
    if end < n and (text[end] == "'" or text[end] == '"'):
        prefix = text[pos:end].lower()
        if prefix in ("", "r", "u", "b", "br", "rb"):
            return end - pos
    return -1


def _hex_run(text, start, width):
    digits = text[start:start + width]
    if len(digits) != width:
        return ""
    index = 0
    while index < width:
        if not _is_hex(digits[index]):
            return ""
        index += 1
    return digits


def _unescape(body, is_bytes):
    out: list = []
    n = len(body)
    i = 0
    while i < n:
        ch = body[i]
        if ch != "\\" or i + 1 >= n:
            if is_bytes and ord(ch) > 127:
                raise SyntaxError("bytes can only contain ASCII literal characters")
            out.append(ch)
            i += 1
            continue
        nxt = body[i + 1]
        if nxt == "\n":
            i += 2
        elif nxt in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[nxt])
            i += 2
        elif _is_octal(nxt):
            end = i + 1
            while end < n and end < i + 4 and _is_octal(body[end]):
                end += 1
            code = int(body[i + 1:end], 8)
            if is_bytes and code > 255:
                raise ValueError("octal escape value outside the byte range")
            out.append(chr(code))
            i = end
        elif nxt == "x":
            digits = _hex_run(body, i + 2, 2)
            if digits == "":
                raise SyntaxError("truncated \\xXX escape")
            out.append(chr(int(digits, 16)))
            i += 4
        elif (nxt == "u" or nxt == "U") and not is_bytes:
            width = 4 if nxt == "u" else 8
            digits = _hex_run(body, i + 2, width)
            if digits == "":
                raise SyntaxError("truncated \\" + nxt + " escape")
            code = int(digits, 16)
            if code > 0x10FFFF:
                raise SyntaxError("illegal Unicode character")
            out.append(chr(code))
            i += 2 + width
        elif nxt == "N" and not is_bytes:
            raise ValueError("pcc ast does not support \\N{...} escapes")
        else:
            # CPython keeps an unrecognized escape as written.
            out.append("\\")
            out.append(nxt)
            i += 2
    return "".join(out)


def _read_string(reader, prefix_length):
    text = reader.text
    n = len(text)
    prefix = text[reader.pos:reader.pos + prefix_length].lower()
    pos = reader.pos + prefix_length
    quote = text[pos]
    triple = text[pos:pos + 3] == quote * 3
    delimiter = quote * 3 if triple else quote
    pos += len(delimiter)
    start = pos
    found = False
    while pos < n and not found:
        ch = text[pos]
        if ch == "\\":
            pos += 2
        elif text[pos:pos + len(delimiter)] == delimiter:
            found = True
        elif (ch == "\n" or ch == "\r") and not triple:
            raise SyntaxError("unterminated string literal")
        else:
            pos += 1
    if not found:
        raise SyntaxError("unterminated string literal")
    body = text[start:pos]
    reader.pos = pos + len(delimiter)
    is_bytes = "b" in prefix
    if "r" in prefix:
        if is_bytes:
            index = 0
            while index < len(body):
                if ord(body[index]) > 127:
                    raise SyntaxError("bytes can only contain ASCII literal characters")
                index += 1
        return is_bytes, body
    return is_bytes, _unescape(body, is_bytes)


def _parse_strings(reader):
    """One literal or several implicitly concatenated ones."""
    parts: list = []
    kind = -1
    prefix_length = _string_prefix(reader)
    while prefix_length >= 0:
        is_bytes, value = _read_string(reader, prefix_length)
        this_kind = 1 if is_bytes else 0
        if kind != -1 and kind != this_kind:
            raise SyntaxError("cannot mix bytes and nonbytes literals")
        kind = this_kind
        parts.append(value)
        reader.skip_space()
        prefix_length = _string_prefix(reader)
    joined = "".join(parts)
    if kind == 1:
        codes: list = []
        for ch in joined:
            codes.append(ord(ch))
        return bytes(codes)
    return joined


def _parse_sequence(reader, closing):
    """Comma-separated values up to ``closing``; returns (items, saw_comma)."""
    items: list = []
    saw_comma = False
    reader.depth += 1
    while reader.peek() != closing:
        items.append(_parse_value(reader))
        if reader.peek() == ",":
            reader.pos += 1
            saw_comma = True
        elif reader.peek() != closing:
            raise SyntaxError("invalid syntax")
    reader.depth -= 1
    reader.pos += 1
    return items, saw_comma


def _parse_braces(reader):
    reader.take("{")
    reader.depth += 1
    if reader.peek() == "}":
        reader.depth -= 1
        reader.pos += 1
        return {}
    first = _parse_value(reader)
    if reader.peek() == ":":
        reader.pos += 1
        result = {first: _parse_value(reader)}
        while reader.peek() == ",":
            reader.pos += 1
            if reader.peek() != "}":
                key = _parse_value(reader)
                reader.take(":")
                result[key] = _parse_value(reader)
        reader.depth -= 1
        reader.take("}")
        return result
    items: list = [first]
    while reader.peek() == ",":
        reader.pos += 1
        if reader.peek() != "}":
            items.append(_parse_value(reader))
    reader.depth -= 1
    reader.take("}")
    return set(items)


def _parse_value(reader):
    ch = reader.peek()
    if ch == "":
        raise SyntaxError("unexpected EOF while parsing")
    if ch == "(":
        reader.pos += 1
        items, saw_comma = _parse_sequence(reader, ")")
        if len(items) == 1 and not saw_comma:
            return items[0]
        return tuple(items)
    if ch == "[":
        reader.pos += 1
        items, _saw_comma = _parse_sequence(reader, "]")
        return items
    if ch == "{":
        return _parse_braces(reader)
    if ch == "+" or ch == "-" or _is_digit(ch) or ch == ".":
        return _parse_signed_or_number(reader)
    prefix_length = _string_prefix(reader)
    if prefix_length >= 0:
        return _parse_strings(reader)
    if _is_name_char(ch):
        start = reader.pos
        while reader.pos < len(reader.text) and _is_name_char(reader.text[reader.pos]):
            reader.pos += 1
        name = reader.text[start:reader.pos]
        if name == "True":
            return True
        if name == "False":
            return False
        if name == "None":
            return None
        if name == "set" and reader.peek() == "(":
            reader.pos += 1
            reader.depth += 1
            if reader.peek() != ")":
                _malformed_literal()
            reader.depth -= 1
            reader.pos += 1
            return set()
        _malformed_literal()
    raise SyntaxError("invalid syntax")


def literal_eval(node_or_string):
    """Evaluate a Python literal, given as a string or as an expression node."""
    if isinstance(node_or_string, Expression):
        node_or_string = node_or_string.body
    if not isinstance(node_or_string, str):
        return _literal_node(node_or_string)
    reader = _Reader(node_or_string.lstrip(" \t").rstrip())
    if reader.peek() == "":
        raise SyntaxError("unexpected EOF while parsing")
    value = _parse_value(reader)
    if reader.peek() == ",":
        items: list = [value]
        while reader.peek() == ",":
            reader.pos += 1
            if reader.peek() != "":
                items.append(_parse_value(reader))
        value = tuple(items)
    if reader.peek() != "":
        raise SyntaxError("invalid syntax")
    return value
