"""The classes of the nodes of a syntax tree.

CPython makes them in C (``Python/Python-ast.c``) from the grammar in
``Python.asdl``, which their docstrings show. :mod:`ast` publishes them.
"""

# CPython has these functions in C.
__pcc_builtin_functions__ = True

PyCF_ALLOW_TOP_LEVEL_AWAIT = 0x2000
PyCF_ONLY_AST = 0x400
PyCF_TYPE_COMMENTS = 0x1000
PyCF_OPTIMIZED_AST = 0x8400

_Optional = type(int | None)
_ListOf = type(list[int])
_POSITION = ("lineno", "col_offset", "end_lineno", "end_col_offset")


class AST:
    __module__ = "ast"
    _fields = __match_args__ = _attributes = ()

    def __init__(self, /, *args, **kwargs):
        fields = type(self)._fields
        if args and not kwargs and len(args) == len(fields):
            index = 0
            for value in args:
                setattr(self, fields[index], value)
                index += 1
        else:
            _fill(self, fields, args, kwargs)

    def __repr__(self):
        return _short_repr(self, 3, ())

    def __reduce__(self):
        # Only positional arguments make the copy, so that no field is missing;
        # they are None, because child nodes there could recurse without end.
        state = self.__dict__
        known = []
        for name in getattr(type(self), "_fields", ()):
            if name not in state:
                break
            known.append(None)
        return type(self), tuple(known), state

    def __replace__(self, /, **fields):
        """Return a copy of the AST node with new values for the specified fields."""
        cls = type(self)
        state = self.__dict__
        payload = {}
        for name in (*getattr(cls, "_fields", ()), *getattr(cls, "_attributes", ())):
            if name in state:
                payload[name] = state[name]
        payload.update(fields)
        return cls(**payload)


def _fill(node, fields, args, kwargs):
    """Set the fields of ``node`` as its constructor does."""
    cls = type(node)
    shown = cls.__qualname__
    if cls.__module__ not in ("builtins", "__main__"):
        shown = f"{cls.__module__}.{shown}"
    if cls in _ABSTRACT:
        from _pcc_warn import warn

        warn(DeprecationWarning, f"Instantiating abstract AST node class {shown} is deprecated. "
             "This will become an error in Python 3.20")
    left = set(fields)
    count = len(fields)
    if count < len(args):
        raise TypeError(f"{cls.__name__} constructor takes at most {count} "
                        f"positional argument{'' if count == 1 else 's'}")
    for index, value in enumerate(args):
        setattr(node, fields[index], value)
        left.discard(fields[index])
    for name, value in kwargs.items():
        if name in fields:
            if name not in left:
                raise TypeError(f"{shown} got multiple values for argument {name!r}")
            left.discard(name)
        elif name not in cls._attributes:
            raise TypeError(f"{shown}.__init__ got an unexpected keyword argument {name!r}")
        setattr(node, name, value)
    if not left:
        return
    kinds = getattr(cls, "_field_types", None)
    if kinds is None:
        return  # a class of the program: such fields stay unset
    missing = []
    for name in fields:
        if name not in left:
            continue
        if name not in kinds:
            raise TypeError(f"Field {name!r} is missing from {shown}._field_types")
        kind = kinds[name]
        if type(kind) is _Optional:
            pass  # the class has None
        elif type(kind) is _ListOf:
            setattr(node, name, [])
        elif kind is expr_context:
            setattr(node, name, _LOAD)
        else:
            missing.append(repr(name))
    if missing:
        names = " and ".join(missing)
        if len(missing) > 2:
            names = ", ".join(missing[:-1]) + ", and " + missing[-1]
        raise TypeError(f"{shown}.__init__ missing {len(missing)} required positional "
                        f"argument{'' if len(missing) == 1 else 's'}: {names}")


def _short_repr(value, depth, outer):
    """A node with every field, cut off below ``depth`` levels."""
    if isinstance(value, AST):
        shown = "ast.AST" if type(value) is AST else type(value).__name__
        if depth <= 0 or id(value) in outer:
            return shown + "(...)"
        outer = (*outer, id(value))
        parts = []
        for name in type(value)._fields:
            parts.append(f"{name}={_short_repr(getattr(value, name), depth - 1, outer)}")
        return f"{shown}({', '.join(parts)})"
    if isinstance(value, (list, tuple)) and value:
        items = [value[0], value[-1]] if len(value) > 1 else [value[0]]
        parts = [_short_repr(item, depth, outer) if isinstance(item, AST) else repr(item)
                 for item in items]
        if len(value) > 2:
            parts.insert(1, "...")
        shown = ", ".join(parts)
        return f"[{shown}]" if isinstance(value, list) else f"({shown})"
    return repr(value)


class mod(AST):
    __doc__ = (
        "mod = Module(stmt* body, type_ignore* type_ignores)\n"
        "    | Interactive(stmt* body)\n"
        "    | Expression(expr body)\n"
        "    | FunctionType(expr* argtypes, expr returns)"
    )
    __module__ = "ast"


class Module(mod):
    """Module(stmt* body, type_ignore* type_ignores)"""

    __module__ = "ast"
    _fields = __match_args__ = ("body", "type_ignores")


class Interactive(mod):
    """Interactive(stmt* body)"""

    __module__ = "ast"
    _fields = __match_args__ = ("body",)


class Expression(mod):
    """Expression(expr body)"""

    __module__ = "ast"
    _fields = __match_args__ = ("body",)


class FunctionType(mod):
    """FunctionType(expr* argtypes, expr returns)"""

    __module__ = "ast"
    _fields = __match_args__ = ("argtypes", "returns")


class stmt(AST):
    __doc__ = (
        "stmt = FunctionDef(identifier name, arguments args, stmt* body, expr* decorator_list, expr? returns, string? type_comment, type_param* type_params)\n"
        "     | AsyncFunctionDef(identifier name, arguments args, stmt* body, expr* decorator_list, expr? returns, string? type_comment, type_param* type_params)\n"
        "     | ClassDef(identifier name, expr* bases, keyword* keywords, stmt* body, expr* decorator_list, type_param* type_params)\n"
        "     | Return(expr? value)\n"
        "     | Delete(expr* targets)\n"
        "     | Assign(expr* targets, expr value, string? type_comment)\n"
        "     | TypeAlias(expr name, type_param* type_params, expr value)\n"
        "     | AugAssign(expr target, operator op, expr value)\n"
        "     | AnnAssign(expr target, expr annotation, expr? value, int simple)\n"
        "     | For(expr target, expr iter, stmt* body, stmt* orelse, string? type_comment)\n"
        "     | AsyncFor(expr target, expr iter, stmt* body, stmt* orelse, string? type_comment)\n"
        "     | While(expr test, stmt* body, stmt* orelse)\n"
        "     | If(expr test, stmt* body, stmt* orelse)\n"
        "     | With(withitem* items, stmt* body, string? type_comment)\n"
        "     | AsyncWith(withitem* items, stmt* body, string? type_comment)\n"
        "     | Match(expr subject, match_case* cases)\n"
        "     | Raise(expr? exc, expr? cause)\n"
        "     | Try(stmt* body, excepthandler* handlers, stmt* orelse, stmt* finalbody)\n"
        "     | TryStar(stmt* body, excepthandler* handlers, stmt* orelse, stmt* finalbody)\n"
        "     | Assert(expr test, expr? msg)\n"
        "     | Import(alias* names, int? is_lazy)\n"
        "     | ImportFrom(identifier? module, alias* names, int? level, int? is_lazy)\n"
        "     | Global(identifier* names)\n"
        "     | Nonlocal(identifier* names)\n"
        "     | Expr(expr value)\n"
        "     | Pass\n"
        "     | Break\n"
        "     | Continue"
    )
    __module__ = "ast"
    _attributes = _POSITION
    end_lineno = end_col_offset = None


class FunctionDef(stmt):
    """FunctionDef(identifier name, arguments args, stmt* body, expr* decorator_list, expr? returns, string? type_comment, type_param* type_params)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "args", "body", "decorator_list", "returns", "type_comment", "type_params")
    returns = type_comment = None


class AsyncFunctionDef(stmt):
    """AsyncFunctionDef(identifier name, arguments args, stmt* body, expr* decorator_list, expr? returns, string? type_comment, type_param* type_params)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "args", "body", "decorator_list", "returns", "type_comment", "type_params")
    returns = type_comment = None


class ClassDef(stmt):
    """ClassDef(identifier name, expr* bases, keyword* keywords, stmt* body, expr* decorator_list, type_param* type_params)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "bases", "keywords", "body", "decorator_list", "type_params")


class Return(stmt):
    """Return(expr? value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)
    value = None


class Delete(stmt):
    """Delete(expr* targets)"""

    __module__ = "ast"
    _fields = __match_args__ = ("targets",)


class Assign(stmt):
    """Assign(expr* targets, expr value, string? type_comment)"""

    __module__ = "ast"
    _fields = __match_args__ = ("targets", "value", "type_comment")
    type_comment = None


class TypeAlias(stmt):
    """TypeAlias(expr name, type_param* type_params, expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "type_params", "value")


class AugAssign(stmt):
    """AugAssign(expr target, operator op, expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("target", "op", "value")


class AnnAssign(stmt):
    """AnnAssign(expr target, expr annotation, expr? value, int simple)"""

    __module__ = "ast"
    _fields = __match_args__ = ("target", "annotation", "value", "simple")
    value = None


class For(stmt):
    """For(expr target, expr iter, stmt* body, stmt* orelse, string? type_comment)"""

    __module__ = "ast"
    _fields = __match_args__ = ("target", "iter", "body", "orelse", "type_comment")
    type_comment = None


class AsyncFor(stmt):
    """AsyncFor(expr target, expr iter, stmt* body, stmt* orelse, string? type_comment)"""

    __module__ = "ast"
    _fields = __match_args__ = ("target", "iter", "body", "orelse", "type_comment")
    type_comment = None


class While(stmt):
    """While(expr test, stmt* body, stmt* orelse)"""

    __module__ = "ast"
    _fields = __match_args__ = ("test", "body", "orelse")


class If(stmt):
    """If(expr test, stmt* body, stmt* orelse)"""

    __module__ = "ast"
    _fields = __match_args__ = ("test", "body", "orelse")


class With(stmt):
    """With(withitem* items, stmt* body, string? type_comment)"""

    __module__ = "ast"
    _fields = __match_args__ = ("items", "body", "type_comment")
    type_comment = None


class AsyncWith(stmt):
    """AsyncWith(withitem* items, stmt* body, string? type_comment)"""

    __module__ = "ast"
    _fields = __match_args__ = ("items", "body", "type_comment")
    type_comment = None


class Match(stmt):
    """Match(expr subject, match_case* cases)"""

    __module__ = "ast"
    _fields = __match_args__ = ("subject", "cases")


class Raise(stmt):
    """Raise(expr? exc, expr? cause)"""

    __module__ = "ast"
    _fields = __match_args__ = ("exc", "cause")
    exc = cause = None


class Try(stmt):
    """Try(stmt* body, excepthandler* handlers, stmt* orelse, stmt* finalbody)"""

    __module__ = "ast"
    _fields = __match_args__ = ("body", "handlers", "orelse", "finalbody")


class TryStar(stmt):
    """TryStar(stmt* body, excepthandler* handlers, stmt* orelse, stmt* finalbody)"""

    __module__ = "ast"
    _fields = __match_args__ = ("body", "handlers", "orelse", "finalbody")


class Assert(stmt):
    """Assert(expr test, expr? msg)"""

    __module__ = "ast"
    _fields = __match_args__ = ("test", "msg")
    msg = None


class Import(stmt):
    """Import(alias* names, int? is_lazy)"""

    __module__ = "ast"
    _fields = __match_args__ = ("names", "is_lazy")
    is_lazy = None


class ImportFrom(stmt):
    """ImportFrom(identifier? module, alias* names, int? level, int? is_lazy)"""

    __module__ = "ast"
    _fields = __match_args__ = ("module", "names", "level", "is_lazy")
    module = level = is_lazy = None


class Global(stmt):
    """Global(identifier* names)"""

    __module__ = "ast"
    _fields = __match_args__ = ("names",)


class Nonlocal(stmt):
    """Nonlocal(identifier* names)"""

    __module__ = "ast"
    _fields = __match_args__ = ("names",)


class Expr(stmt):
    """Expr(expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)


class Pass(stmt):
    """Pass"""

    __module__ = "ast"


class Break(stmt):
    """Break"""

    __module__ = "ast"


class Continue(stmt):
    """Continue"""

    __module__ = "ast"


class expr(AST):
    __doc__ = (
        "expr = BoolOp(boolop op, expr* values)\n"
        "     | NamedExpr(expr target, expr value)\n"
        "     | BinOp(expr left, operator op, expr right)\n"
        "     | UnaryOp(unaryop op, expr operand)\n"
        "     | Lambda(arguments args, expr body)\n"
        "     | IfExp(expr test, expr body, expr orelse)\n"
        "     | Dict(expr?* keys, expr* values)\n"
        "     | Set(expr* elts)\n"
        "     | ListComp(expr elt, comprehension* generators)\n"
        "     | SetComp(expr elt, comprehension* generators)\n"
        "     | DictComp(expr key, expr? value, comprehension* generators)\n"
        "     | GeneratorExp(expr elt, comprehension* generators)\n"
        "     | Await(expr value)\n"
        "     | Yield(expr? value)\n"
        "     | YieldFrom(expr value)\n"
        "     | Compare(expr left, cmpop* ops, expr* comparators)\n"
        "     | Call(expr func, expr* args, keyword* keywords)\n"
        "     | FormattedValue(expr value, int conversion, expr? format_spec)\n"
        "     | Interpolation(expr value, constant str, int conversion, expr? format_spec)\n"
        "     | JoinedStr(expr* values)\n"
        "     | TemplateStr(expr* values)\n"
        "     | Constant(constant value, string? kind)\n"
        "     | Attribute(expr value, identifier attr, expr_context ctx)\n"
        "     | Subscript(expr value, expr slice, expr_context ctx)\n"
        "     | Starred(expr value, expr_context ctx)\n"
        "     | Name(identifier id, expr_context ctx)\n"
        "     | List(expr* elts, expr_context ctx)\n"
        "     | Tuple(expr* elts, expr_context ctx)\n"
        "     | Slice(expr? lower, expr? upper, expr? step)"
    )
    __module__ = "ast"
    _attributes = _POSITION
    end_lineno = end_col_offset = None


class BoolOp(expr):
    """BoolOp(boolop op, expr* values)"""

    __module__ = "ast"
    _fields = __match_args__ = ("op", "values")


class NamedExpr(expr):
    """NamedExpr(expr target, expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("target", "value")


class BinOp(expr):
    """BinOp(expr left, operator op, expr right)"""

    __module__ = "ast"
    _fields = __match_args__ = ("left", "op", "right")


class UnaryOp(expr):
    """UnaryOp(unaryop op, expr operand)"""

    __module__ = "ast"
    _fields = __match_args__ = ("op", "operand")


class Lambda(expr):
    """Lambda(arguments args, expr body)"""

    __module__ = "ast"
    _fields = __match_args__ = ("args", "body")


class IfExp(expr):
    """IfExp(expr test, expr body, expr orelse)"""

    __module__ = "ast"
    _fields = __match_args__ = ("test", "body", "orelse")


class Dict(expr):
    """Dict(expr?* keys, expr* values)"""

    __module__ = "ast"
    _fields = __match_args__ = ("keys", "values")


class Set(expr):
    """Set(expr* elts)"""

    __module__ = "ast"
    _fields = __match_args__ = ("elts",)


class ListComp(expr):
    """ListComp(expr elt, comprehension* generators)"""

    __module__ = "ast"
    _fields = __match_args__ = ("elt", "generators")


class SetComp(expr):
    """SetComp(expr elt, comprehension* generators)"""

    __module__ = "ast"
    _fields = __match_args__ = ("elt", "generators")


class DictComp(expr):
    """DictComp(expr key, expr? value, comprehension* generators)"""

    __module__ = "ast"
    _fields = __match_args__ = ("key", "value", "generators")
    value = None


class GeneratorExp(expr):
    """GeneratorExp(expr elt, comprehension* generators)"""

    __module__ = "ast"
    _fields = __match_args__ = ("elt", "generators")


class Await(expr):
    """Await(expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)


class Yield(expr):
    """Yield(expr? value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)
    value = None


class YieldFrom(expr):
    """YieldFrom(expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)


class Compare(expr):
    """Compare(expr left, cmpop* ops, expr* comparators)"""

    __module__ = "ast"
    _fields = __match_args__ = ("left", "ops", "comparators")


class Call(expr):
    """Call(expr func, expr* args, keyword* keywords)"""

    __module__ = "ast"
    _fields = __match_args__ = ("func", "args", "keywords")


class FormattedValue(expr):
    """FormattedValue(expr value, int conversion, expr? format_spec)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value", "conversion", "format_spec")
    format_spec = None


class Interpolation(expr):
    """Interpolation(expr value, constant str, int conversion, expr? format_spec)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value", "str", "conversion", "format_spec")
    format_spec = None


class JoinedStr(expr):
    """JoinedStr(expr* values)"""

    __module__ = "ast"
    _fields = __match_args__ = ("values",)


class TemplateStr(expr):
    """TemplateStr(expr* values)"""

    __module__ = "ast"
    _fields = __match_args__ = ("values",)


class Constant(expr):
    """Constant(constant value, string? kind)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value", "kind")
    kind = None


class Attribute(expr):
    """Attribute(expr value, identifier attr, expr_context ctx)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value", "attr", "ctx")


class Subscript(expr):
    """Subscript(expr value, expr slice, expr_context ctx)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value", "slice", "ctx")


class Starred(expr):
    """Starred(expr value, expr_context ctx)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value", "ctx")


class Name(expr):
    """Name(identifier id, expr_context ctx)"""

    __module__ = "ast"
    _fields = __match_args__ = ("id", "ctx")


class List(expr):
    """List(expr* elts, expr_context ctx)"""

    __module__ = "ast"
    _fields = __match_args__ = ("elts", "ctx")


class Tuple(expr):
    """Tuple(expr* elts, expr_context ctx)"""

    __module__ = "ast"
    _fields = __match_args__ = ("elts", "ctx")


class Slice(expr):
    """Slice(expr? lower, expr? upper, expr? step)"""

    __module__ = "ast"
    _fields = __match_args__ = ("lower", "upper", "step")
    lower = upper = step = None


class expr_context(AST):
    """expr_context = Load | Store | Del"""

    __module__ = "ast"


class Load(expr_context):
    """Load"""

    __module__ = "ast"


class Store(expr_context):
    """Store"""

    __module__ = "ast"


class Del(expr_context):
    """Del"""

    __module__ = "ast"


class boolop(AST):
    """boolop = And | Or"""

    __module__ = "ast"


class And(boolop):
    """And"""

    __module__ = "ast"


class Or(boolop):
    """Or"""

    __module__ = "ast"


class operator(AST):
    """operator = Add | Sub | Mult | MatMult | Div | Mod | Pow | LShift | RShift | BitOr | BitXor | BitAnd | FloorDiv"""

    __module__ = "ast"


class Add(operator):
    """Add"""

    __module__ = "ast"


class Sub(operator):
    """Sub"""

    __module__ = "ast"


class Mult(operator):
    """Mult"""

    __module__ = "ast"


class MatMult(operator):
    """MatMult"""

    __module__ = "ast"


class Div(operator):
    """Div"""

    __module__ = "ast"


class Mod(operator):
    """Mod"""

    __module__ = "ast"


class Pow(operator):
    """Pow"""

    __module__ = "ast"


class LShift(operator):
    """LShift"""

    __module__ = "ast"


class RShift(operator):
    """RShift"""

    __module__ = "ast"


class BitOr(operator):
    """BitOr"""

    __module__ = "ast"


class BitXor(operator):
    """BitXor"""

    __module__ = "ast"


class BitAnd(operator):
    """BitAnd"""

    __module__ = "ast"


class FloorDiv(operator):
    """FloorDiv"""

    __module__ = "ast"


class unaryop(AST):
    """unaryop = Invert | Not | UAdd | USub"""

    __module__ = "ast"


class Invert(unaryop):
    """Invert"""

    __module__ = "ast"


class Not(unaryop):
    """Not"""

    __module__ = "ast"


class UAdd(unaryop):
    """UAdd"""

    __module__ = "ast"


class USub(unaryop):
    """USub"""

    __module__ = "ast"


class cmpop(AST):
    """cmpop = Eq | NotEq | Lt | LtE | Gt | GtE | Is | IsNot | In | NotIn"""

    __module__ = "ast"


class Eq(cmpop):
    """Eq"""

    __module__ = "ast"


class NotEq(cmpop):
    """NotEq"""

    __module__ = "ast"


class Lt(cmpop):
    """Lt"""

    __module__ = "ast"


class LtE(cmpop):
    """LtE"""

    __module__ = "ast"


class Gt(cmpop):
    """Gt"""

    __module__ = "ast"


class GtE(cmpop):
    """GtE"""

    __module__ = "ast"


class Is(cmpop):
    """Is"""

    __module__ = "ast"


class IsNot(cmpop):
    """IsNot"""

    __module__ = "ast"


class In(cmpop):
    """In"""

    __module__ = "ast"


class NotIn(cmpop):
    """NotIn"""

    __module__ = "ast"


class comprehension(AST):
    """comprehension(expr target, expr iter, expr* ifs, int is_async)"""

    __module__ = "ast"
    _fields = __match_args__ = ("target", "iter", "ifs", "is_async")


class excepthandler(AST):
    """excepthandler = ExceptHandler(expr? type, identifier? name, stmt* body)"""

    __module__ = "ast"
    _attributes = _POSITION
    end_lineno = end_col_offset = None


class ExceptHandler(excepthandler):
    """ExceptHandler(expr? type, identifier? name, stmt* body)"""

    __module__ = "ast"
    _fields = __match_args__ = ("type", "name", "body")
    type = name = None


class arguments(AST):
    """arguments(arg* posonlyargs, arg* args, arg? vararg, arg* kwonlyargs, expr?* kw_defaults, arg? kwarg, expr* defaults)"""

    __module__ = "ast"
    _fields = __match_args__ = ("posonlyargs", "args", "vararg", "kwonlyargs", "kw_defaults", "kwarg", "defaults")
    vararg = kwarg = None


class arg(AST):
    """arg(identifier arg, expr? annotation, string? type_comment)"""

    __module__ = "ast"
    _fields = __match_args__ = ("arg", "annotation", "type_comment")
    _attributes = _POSITION
    annotation = type_comment = end_lineno = end_col_offset = None


class keyword(AST):
    """keyword(identifier? arg, expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("arg", "value")
    _attributes = _POSITION
    arg = end_lineno = end_col_offset = None


class alias(AST):
    """alias(identifier name, identifier? asname)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "asname")
    _attributes = _POSITION
    asname = end_lineno = end_col_offset = None


class withitem(AST):
    """withitem(expr context_expr, expr? optional_vars)"""

    __module__ = "ast"
    _fields = __match_args__ = ("context_expr", "optional_vars")
    optional_vars = None


class match_case(AST):
    """match_case(pattern pattern, expr? guard, stmt* body)"""

    __module__ = "ast"
    _fields = __match_args__ = ("pattern", "guard", "body")
    guard = None


class pattern(AST):
    __doc__ = (
        "pattern = MatchValue(expr value)\n"
        "        | MatchSingleton(constant value)\n"
        "        | MatchSequence(pattern* patterns)\n"
        "        | MatchMapping(expr* keys, pattern* patterns, identifier? rest)\n"
        "        | MatchClass(expr cls, pattern* patterns, identifier* kwd_attrs, pattern* kwd_patterns)\n"
        "        | MatchStar(identifier? name)\n"
        "        | MatchAs(pattern? pattern, identifier? name)\n"
        "        | MatchOr(pattern* patterns)"
    )
    __module__ = "ast"
    _attributes = _POSITION


class MatchValue(pattern):
    """MatchValue(expr value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)


class MatchSingleton(pattern):
    """MatchSingleton(constant value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("value",)


class MatchSequence(pattern):
    """MatchSequence(pattern* patterns)"""

    __module__ = "ast"
    _fields = __match_args__ = ("patterns",)


class MatchMapping(pattern):
    """MatchMapping(expr* keys, pattern* patterns, identifier? rest)"""

    __module__ = "ast"
    _fields = __match_args__ = ("keys", "patterns", "rest")
    rest = None


class MatchClass(pattern):
    """MatchClass(expr cls, pattern* patterns, identifier* kwd_attrs, pattern* kwd_patterns)"""

    __module__ = "ast"
    _fields = __match_args__ = ("cls", "patterns", "kwd_attrs", "kwd_patterns")


class MatchStar(pattern):
    """MatchStar(identifier? name)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name",)
    name = None


class MatchAs(pattern):
    """MatchAs(pattern? pattern, identifier? name)"""

    __module__ = "ast"
    _fields = __match_args__ = ("pattern", "name")
    pattern = name = None


class MatchOr(pattern):
    """MatchOr(pattern* patterns)"""

    __module__ = "ast"
    _fields = __match_args__ = ("patterns",)


class type_ignore(AST):
    """type_ignore = TypeIgnore(int lineno, string tag)"""

    __module__ = "ast"


class TypeIgnore(type_ignore):
    """TypeIgnore(int lineno, string tag)"""

    __module__ = "ast"
    _fields = __match_args__ = ("lineno", "tag")


class type_param(AST):
    __doc__ = (
        "type_param = TypeVar(identifier name, expr? bound, expr? default_value)\n"
        "           | ParamSpec(identifier name, expr? default_value)\n"
        "           | TypeVarTuple(identifier name, expr? default_value)"
    )
    __module__ = "ast"
    _attributes = _POSITION


class TypeVar(type_param):
    """TypeVar(identifier name, expr? bound, expr? default_value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "bound", "default_value")
    bound = default_value = None


class ParamSpec(type_param):
    """ParamSpec(identifier name, expr? default_value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "default_value")
    default_value = None


class TypeVarTuple(type_param):
    """TypeVarTuple(identifier name, expr? default_value)"""

    __module__ = "ast"
    _fields = __match_args__ = ("name", "default_value")
    default_value = None


# The classes that are only bases; _is_abstract is for CPython's tests.
_ABSTRACT = {AST, mod, stmt, expr, expr_context, boolop, operator, unaryop, cmpop, excepthandler,
             pattern, type_ignore, type_param}
_LOAD = Load()


def _is_abstract(cls, /):
    return cls in _ABSTRACT


def _describe(cls, /, **kinds):
    cls._field_types = cls.__annotations__ = kinds


_describe(Module, body=list[stmt], type_ignores=list[type_ignore])
_describe(Interactive, body=list[stmt])
_describe(Expression, body=expr)
_describe(FunctionType, argtypes=list[expr], returns=expr)
_describe(FunctionDef, name=str, args=arguments, body=list[stmt], decorator_list=list[expr],
          returns=expr | None, type_comment=str | None, type_params=list[type_param])
_describe(AsyncFunctionDef, name=str, args=arguments, body=list[stmt], decorator_list=list[expr],
          returns=expr | None, type_comment=str | None, type_params=list[type_param])
_describe(ClassDef, name=str, bases=list[expr], keywords=list[keyword], body=list[stmt],
          decorator_list=list[expr], type_params=list[type_param])
_describe(Return, value=expr | None)
_describe(Delete, targets=list[expr])
_describe(Assign, targets=list[expr], value=expr, type_comment=str | None)
_describe(TypeAlias, name=expr, type_params=list[type_param], value=expr)
_describe(AugAssign, target=expr, op=operator, value=expr)
_describe(AnnAssign, target=expr, annotation=expr, value=expr | None, simple=int)
_describe(For, target=expr, iter=expr, body=list[stmt], orelse=list[stmt], type_comment=str | None)
_describe(AsyncFor, target=expr, iter=expr, body=list[stmt], orelse=list[stmt],
          type_comment=str | None)
_describe(While, test=expr, body=list[stmt], orelse=list[stmt])
_describe(If, test=expr, body=list[stmt], orelse=list[stmt])
_describe(With, items=list[withitem], body=list[stmt], type_comment=str | None)
_describe(AsyncWith, items=list[withitem], body=list[stmt], type_comment=str | None)
_describe(Match, subject=expr, cases=list[match_case])
_describe(Raise, exc=expr | None, cause=expr | None)
_describe(Try, body=list[stmt], handlers=list[excepthandler], orelse=list[stmt],
          finalbody=list[stmt])
_describe(TryStar, body=list[stmt], handlers=list[excepthandler], orelse=list[stmt],
          finalbody=list[stmt])
_describe(Assert, test=expr, msg=expr | None)
_describe(Import, names=list[alias], is_lazy=int | None)
_describe(ImportFrom, module=str | None, names=list[alias], level=int | None, is_lazy=int | None)
_describe(Global, names=list[str])
_describe(Nonlocal, names=list[str])
_describe(Expr, value=expr)
_describe(BoolOp, op=boolop, values=list[expr])
_describe(NamedExpr, target=expr, value=expr)
_describe(BinOp, left=expr, op=operator, right=expr)
_describe(UnaryOp, op=unaryop, operand=expr)
_describe(Lambda, args=arguments, body=expr)
_describe(IfExp, test=expr, body=expr, orelse=expr)
_describe(Dict, keys=list[expr], values=list[expr])
_describe(Set, elts=list[expr])
_describe(ListComp, elt=expr, generators=list[comprehension])
_describe(SetComp, elt=expr, generators=list[comprehension])
_describe(DictComp, key=expr, value=expr | None, generators=list[comprehension])
_describe(GeneratorExp, elt=expr, generators=list[comprehension])
_describe(Await, value=expr)
_describe(Yield, value=expr | None)
_describe(YieldFrom, value=expr)
_describe(Compare, left=expr, ops=list[cmpop], comparators=list[expr])
_describe(Call, func=expr, args=list[expr], keywords=list[keyword])
_describe(FormattedValue, value=expr, conversion=int, format_spec=expr | None)
_describe(Interpolation, value=expr, str=object, conversion=int, format_spec=expr | None)
_describe(JoinedStr, values=list[expr])
_describe(TemplateStr, values=list[expr])
_describe(Constant, value=object, kind=str | None)
_describe(Attribute, value=expr, attr=str, ctx=expr_context)
_describe(Subscript, value=expr, slice=expr, ctx=expr_context)
_describe(Starred, value=expr, ctx=expr_context)
_describe(Name, id=str, ctx=expr_context)
_describe(List, elts=list[expr], ctx=expr_context)
_describe(Tuple, elts=list[expr], ctx=expr_context)
_describe(Slice, lower=expr | None, upper=expr | None, step=expr | None)
_describe(comprehension, target=expr, iter=expr, ifs=list[expr], is_async=int)
_describe(ExceptHandler, type=expr | None, name=str | None, body=list[stmt])
_describe(arguments, posonlyargs=list[arg], args=list[arg], vararg=arg | None,
          kwonlyargs=list[arg], kw_defaults=list[expr], kwarg=arg | None, defaults=list[expr])
_describe(arg, arg=str, annotation=expr | None, type_comment=str | None)
_describe(keyword, arg=str | None, value=expr)
_describe(alias, name=str, asname=str | None)
_describe(withitem, context_expr=expr, optional_vars=expr | None)
_describe(match_case, pattern=pattern, guard=expr | None, body=list[stmt])
_describe(MatchValue, value=expr)
_describe(MatchSingleton, value=object)
_describe(MatchSequence, patterns=list[pattern])
_describe(MatchMapping, keys=list[expr], patterns=list[pattern], rest=str | None)
_describe(MatchClass, cls=expr, patterns=list[pattern], kwd_attrs=list[str],
          kwd_patterns=list[pattern])
_describe(MatchStar, name=str | None)
_describe(MatchAs, pattern=pattern | None, name=str | None)
_describe(MatchOr, patterns=list[pattern])
_describe(TypeIgnore, lineno=int, tag=str)
_describe(TypeVar, name=str, bound=expr | None, default_value=expr | None)
_describe(ParamSpec, name=str, default_value=expr | None)
_describe(TypeVarTuple, name=str, default_value=expr | None)
for _leaf in (Pass, Break, Continue, Load, Store, Del, And, Or, Add, Sub, Mult, MatMult, Div, Mod,
              Pow, LShift, RShift, BitOr, BitXor, BitAnd, FloorDiv, Invert, Not, UAdd, USub, Eq,
              NotEq, Lt, LtE, Gt, GtE, Is, IsNot, In, NotIn):
    _describe(_leaf)
del _leaf
