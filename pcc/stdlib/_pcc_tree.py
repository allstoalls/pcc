"""Trees that a program gives to :func:`compile`, and optimized trees.

``checked`` makes a new tree out of the nodes of the program, which may be
incomplete, shared or of its own classes, as ``PyAST_obj2mod`` of CPython does,
and refuses what ``Python/ast.c`` refuses. ``optimized`` is what is left of
``Python/ast_preprocess.c``: ``__debug__``, docstrings, ``%`` with a tuple and
the numbers of patterns.
"""
import _ast as ast
from _ast_parser import _AND, _BINARY_NODES, _COMPARE_NODES, _DEL, _IN, _IS, _IS_NOT, _LOAD
from _ast_parser import _NOT, _NOT_IN, _OR, _PREFIX_NODES, _STORE

# The functions that count toward the recursion limit: one in every cycle of calls.
__pcc_recursion_counts__ = ("_node", "_expression", "_statement", "_pattern", "_constant", "_folded",
                            "_pattern_number")

_MODES = {
    "exec": ast.Module, "eval": ast.Expression, "single": ast.Interactive,
    "func_type": ast.FunctionType,
}
_UNSET = object()


# ---------------------------------------------------------------- a new tree


class _Kinds:
    """The node classes, read from :mod:`_ast` when the first tree comes."""

    def __init__(self):
        optional = type(int | None)
        listed = type(list[int])
        # The one node of a class without fields that all trees share.
        self.shared = {type(node): node for node in (
            _LOAD, _STORE, _DEL, _AND, _OR, _NOT, _IN, _NOT_IN, _IS, _IS_NOT,
            *_BINARY_NODES.values(), *_PREFIX_NODES.values(), *_COMPARE_NODES.values())}
        # The classes of a base in the grammar's order, and the base of each class.
        self.classes = {}
        self.bases = {}
        # For each class: (name, 0 required 1 optional 2 a list, what it holds).
        self.fields = {}
        for cls in list(vars(ast).values()):
            if not isinstance(cls, type) or not issubclass(cls, ast.AST) or cls is ast.AST:
                continue
            types = cls.__dict__.get("_field_types")
            if types is None:
                self.classes[cls] = []
                continue
            base = cls.__base__
            self.bases[cls] = base
            if base is not ast.AST:
                self.classes[base].append(cls)
            fields = []
            for name, kind in types.items():
                how = 0
                if type(kind) is optional:
                    how = 1
                    kind = kind.__args__[0]
                elif type(kind) is listed:
                    how = 2
                    kind = kind.__args__[0]
                if kind is str and name in ("type_comment", "kind", "tag"):
                    kind = bytes            # the grammar's string, not an identifier
                fields.append((name, how, kind))
            self.fields[cls] = tuple(fields)


_kinds = None


def _integer(value):
    if not isinstance(value, int):
        raise ValueError(f"invalid integer value: {value!r}")
    value = int(value)
    if not -2147483648 <= value <= 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return value


def _part(value, kind):
    """The copy of one field's value."""
    if kind is str:
        if type(value) is not str and value is not None:
            raise TypeError("AST identifier must be of type str")
        return value
    if kind is int:
        return _integer(value)
    if kind is object:
        return value
    if kind is bytes:
        if type(value) is not str and type(value) is not bytes:
            raise TypeError("AST string must be of type str")
        return value
    return _node(value, kind)


def _place(node, name, needs_end):
    """The four positions of a node."""
    line = getattr(node, "lineno", _UNSET)
    if line is _UNSET:
        raise TypeError(f'required field "lineno" missing from {name}')
    line = _integer(line)
    column = getattr(node, "col_offset", _UNSET)
    if column is _UNSET:
        raise TypeError(f'required field "col_offset" missing from {name}')
    column = _integer(column)
    ends = []
    for attribute, start in ("end_lineno", line), ("end_col_offset", column):
        end = getattr(node, attribute, _UNSET)
        if needs_end:
            if end is _UNSET:
                raise TypeError(f'required field "{attribute}" missing from {name}')
        elif end is _UNSET or end is None:
            end = start
        ends.append(_integer(end))
    return line, column, ends[0], ends[1]


def _node(node, base):
    """A new node for ``node``, which stands where the grammar has ``base``."""
    fields = _kinds.fields.get(base)
    place = None
    if fields is None:
        # One of several classes.
        cls = type(node)
        shared = _kinds.shared.get(cls)
        if shared is not None and _kinds.bases[cls] is base:
            return shared
        if node is None and (base._attributes or base is ast.type_ignore):
            return None
        if base._attributes:
            place = _place(node, base.__name__, base is ast.pattern or base is ast.type_param)
        if _kinds.bases.get(cls) is not base:
            for cls in _kinds.classes[base]:
                if isinstance(node, cls):
                    break
            else:
                raise TypeError(f"expected some sort of {base.__name__}, but got {node!r}")
            shared = _kinds.shared.get(cls)
            if shared is not None:
                return shared
        fields = _kinds.fields[cls]
    else:
        cls = base
    values = []
    for name, how, kind in fields:
        value = getattr(node, name, _UNSET)
        if how == 2:
            if value is _UNSET:
                value = []
            elif not isinstance(value, list):
                raise TypeError(f'{cls.__name__} field "{name}" must be a list, '
                                f"not a {type(value).__name__}")
            items = []
            count = len(value)
            for index in range(count):
                items.append(_part(value[index], kind))
                if len(value) != count:
                    raise RuntimeError(f'{cls.__name__} field "{name}" changed size during iteration')
            value = items
        elif value is _UNSET:
            if how == 0:
                raise TypeError(f'required field "{name}" missing from {cls.__name__}')
            value = 0 if kind is int else None
        elif how == 0 or value is not None:
            value = _part(value, kind)
        elif kind is int:
            value = 0
        values.append(value)
    if place is None and cls._attributes:
        place = _place(node, cls.__name__, False)
    index = 0
    for name, how, kind in fields:
        if how == 0 and values[index] is None and kind is not object:
            raise ValueError(f"field '{name}' is required for {cls.__name__}")
        index += 1
    made = cls(*values)
    if place is not None:
        made.lineno, made.col_offset, made.end_lineno, made.end_col_offset = place
    return made


def checked(tree, mode):
    """A new valid tree like ``tree`` for compile()'s ``mode``."""
    global _kinds
    wanted = _MODES[mode]
    if not isinstance(tree, wanted):
        raise TypeError(f"expected {wanted.__name__} node, got {type(tree).__name__}")
    if _kinds is None:
        _kinds = _Kinds()
    made = _node(tree, ast.mod)
    if mode == "exec" or mode == "single":
        _statements(made.body)
    elif mode == "eval":
        _expression(made.body, _LOAD)
    else:
        _expressions(made.argtypes)
        _expression(made.returns, _LOAD)
    return made


# --------------------------------------------------------------- what is valid


def _check_place(node):
    first, last = node.lineno, node.end_lineno
    start, end = node.col_offset, node.end_col_offset
    if first > last:
        raise ValueError(f"AST node line range ({first}, {last}) is not valid")
    if (first < 0 and last != first) or (start < 0 and start != end):
        raise ValueError(f"AST node column range ({start}, {end}) for line range "
                         f"({first}, {last}) is not valid")
    if first == last and start > end:
        raise ValueError(f"line {first}, column {start}-{end} is not a valid range")


def _name(name):
    if name in ("None", "True", "False"):
        raise ValueError(f"identifier field can't represent '{name}' constant")


def _constant(value):
    if value is None or value is ...:
        return
    kind = type(value)
    if kind in (int, float, complex, bool, str, bytes):
        return
    if kind is not tuple and kind is not frozenset:
        raise TypeError(f"got an invalid type in Constant: {kind.__name__}")
    for item in value:
        _constant(item)


# The expressions in each kind of expression, in the order CPython looks at
# them. The kinds that need more than that are in _expression.
_PARTS = {
    ast.BoolOp: ("values",), ast.BinOp: ("left", "right"), ast.UnaryOp: ("operand",),
    ast.Lambda: ("body",), ast.IfExp: ("test", "body", "orelse"), ast.Dict: ("values",),
    ast.Set: ("elts",), ast.ListComp: ("elt",), ast.SetComp: ("elt",), ast.GeneratorExp: ("elt",),
    ast.DictComp: ("key", "value"), ast.Yield: ("value",), ast.YieldFrom: ("value",),
    ast.Await: ("value",), ast.Compare: ("comparators", "left"), ast.Call: ("func", "args"),
    ast.JoinedStr: ("values",), ast.TemplateStr: ("values",),
    ast.FormattedValue: ("value", "format_spec"), ast.Interpolation: ("value", "format_spec"),
    ast.Attribute: ("value",), ast.Subscript: ("slice", "value"),
    ast.Slice: ("lower", "upper", "step"), ast.NamedExpr: ("value",),
}


def _expression(node, context):
    _check_place(node)
    kind = type(node)
    if kind is ast.Name:
        _name(node.id)
    if "ctx" in kind._fields:
        if node.ctx is not context:
            raise ValueError(f"expression must have {type(context).__name__} context "
                             f"but has {type(node.ctx).__name__} instead")
        if kind is ast.List or kind is ast.Tuple:
            _expressions(node.elts, context)
        elif kind is ast.Starred:
            _expression(node.value, context)
    elif context is not _LOAD:
        raise ValueError("expression which can't be assigned to in "
                         f"{type(context).__name__} context")
    elif kind is ast.Constant:
        _constant(node.value)
    elif kind is ast.BoolOp:
        if len(node.values) < 2:
            raise ValueError("BoolOp with less than 2 values")
    elif kind is ast.Lambda:
        _arguments(node.args)
    elif kind is ast.Dict:
        if len(node.keys) != len(node.values):
            raise ValueError("Dict doesn't have the same number of keys as values")
        _expressions(node.keys, _LOAD, True)
    elif kind is ast.Compare:
        if not node.comparators:
            raise ValueError("Compare with no comparators")
        if len(node.comparators) != len(node.ops):
            raise ValueError("Compare has a different number of comparators and operands")
    elif kind is ast.NamedExpr:
        if type(node.target) is not ast.Name:
            raise TypeError("NamedExpr target must be a Name")
    elif "generators" in kind._fields:
        if not node.generators:
            raise ValueError("comprehension with no generators")
        for part in node.generators:
            _expression(part.target, _STORE)
            _expression(part.iter, _LOAD)
            _expressions(part.ifs)
    for name in _PARTS.get(kind, ()):
        value = getattr(node, name)
        if type(value) is list:
            _expressions(value)
        elif value is not None:
            _expression(value, _LOAD)
    if kind is ast.Call:
        for keyword in node.keywords:
            _expression(keyword.value, _LOAD)


def _expressions(nodes, context=_LOAD, may_be_none=False):
    for node in nodes:
        if node is not None:
            _expression(node, context)
        elif not may_be_none:
            raise ValueError("None disallowed in expression list")


def _optional(node):
    if node is not None:
        _expression(node, _LOAD)


def _arguments(node):
    for parameters in node.posonlyargs, node.args, [node.vararg], node.kwonlyargs, [node.kwarg]:
        for parameter in parameters:
            if parameter is not None:
                if parameter is not node.vararg and parameter is not node.kwarg:
                    _check_place(parameter)
                _optional(parameter.annotation)
    if len(node.defaults) > len(node.posonlyargs) + len(node.args):
        raise ValueError("more positional defaults than args on arguments")
    if len(node.kw_defaults) != len(node.kwonlyargs):
        raise ValueError("length of kwonlyargs is not the same as kw_defaults on arguments")
    _expressions(node.defaults)
    _expressions(node.kw_defaults, _LOAD, True)


def _type_parameters(nodes):
    for node in nodes:
        if node is not None:
            _check_place(node)
            _name(node.name)
            _optional(getattr(node, "bound", None))
            _optional(node.default_value)


def _some(nodes, what, owner):
    if not nodes:
        raise ValueError(f"empty {what} on {owner}")


def _body(nodes, owner):
    _some(nodes, "body", owner)
    _statements(nodes)


def _statements(nodes):
    for node in nodes:
        if node is None:
            raise ValueError("None disallowed in statement list")
        _statement(node)


def _statement(node):
    _check_place(node)
    kind = type(node)
    owner = kind.__name__
    if kind is ast.Expr:
        _expression(node.value, _LOAD)
    elif kind is ast.Assign:
        _some(node.targets, "targets", owner)
        _expressions(node.targets, _STORE)
        _expression(node.value, _LOAD)
    elif kind is ast.Return:
        _optional(node.value)
    elif kind is ast.If or kind is ast.While:
        _expression(node.test, _LOAD)
        _body(node.body, owner)
        _statements(node.orelse)
    elif kind is ast.FunctionDef or kind is ast.AsyncFunctionDef:
        _body(node.body, owner)
        _name(node.name)
        _type_parameters(node.type_params)
        _arguments(node.args)
        _expressions(node.decorator_list)
        _optional(node.returns)
    elif kind is ast.ClassDef:
        _body(node.body, owner)
        _name(node.name)
        _type_parameters(node.type_params)
        _expressions(node.bases)
        for keyword in node.keywords:
            _expression(keyword.value, _LOAD)
        _expressions(node.decorator_list)
    elif kind is ast.Delete:
        _some(node.targets, "targets", owner)
        _expressions(node.targets, _DEL)
    elif kind is ast.AugAssign:
        _expression(node.target, _STORE)
        _expression(node.value, _LOAD)
    elif kind is ast.AnnAssign:
        if node.simple and type(node.target) is not ast.Name:
            raise TypeError("AnnAssign with simple non-Name target")
        _expression(node.target, _STORE)
        _optional(node.value)
        _expression(node.annotation, _LOAD)
    elif kind is ast.TypeAlias:
        if type(node.name) is not ast.Name:
            raise TypeError("TypeAlias with non-Name name")
        _expression(node.name, _STORE)
        _type_parameters(node.type_params)
        _expression(node.value, _LOAD)
    elif kind is ast.For or kind is ast.AsyncFor:
        _expression(node.target, _STORE)
        _expression(node.iter, _LOAD)
        _body(node.body, owner)
        _statements(node.orelse)
    elif kind is ast.With or kind is ast.AsyncWith:
        _some(node.items, "items", owner)
        for item in node.items:
            _expression(item.context_expr, _LOAD)
            if item.optional_vars is not None:
                _expression(item.optional_vars, _STORE)
        _body(node.body, owner)
    elif kind is ast.Match:
        _expression(node.subject, _LOAD)
        _some(node.cases, "cases", owner)
        for case in node.cases:
            _pattern(case.pattern, False)
            _optional(case.guard)
            _body(case.body, "match_case")
    elif kind is ast.Raise:
        if node.exc is None and node.cause is not None:
            raise ValueError("Raise with cause but no exception")
        _optional(node.exc)
        _optional(node.cause)
    elif kind is ast.Try or kind is ast.TryStar:
        _body(node.body, owner)
        if not node.handlers and not node.finalbody:
            raise ValueError(f"{owner} has neither except handlers nor finalbody")
        if not node.handlers and node.orelse:
            raise ValueError(f"{owner} has orelse but no except handlers")
        for handler in node.handlers:
            if kind is ast.Try:
                _check_place(handler)
            _optional(handler.type)
            if kind is ast.Try and handler.name is not None:
                _name(handler.name)
            _body(handler.body, "ExceptHandler")
        _statements(node.finalbody)
        _statements(node.orelse)
    elif kind is ast.Assert:
        _expression(node.test, _LOAD)
        _optional(node.msg)
    elif kind is ast.Import or kind is ast.ImportFrom:
        if kind is ast.ImportFrom and (node.level or 0) < 0:
            raise ValueError("Negative ImportFrom level")
        _some(node.names, "names", owner)
        for alias in node.names:
            _name(alias.name)
            if alias.asname is not None:
                _name(alias.asname)
    elif kind is ast.Global or kind is ast.Nonlocal:
        _some(node.names, "names", owner)


def _is_number(node, *kinds):
    return type(node) is ast.Constant and type(node.value) in kinds


def _is_signed(node, *kinds):
    return (type(node) is ast.UnaryOp and type(node.op) in (ast.USub, ast.UAdd)
            and _is_number(node.operand, *kinds))


def _pattern_value(node):
    _expression(node, _LOAD)
    kind = type(node)
    if kind is ast.Constant:
        if type(node.value) not in (int, float, bytes, complex, str):
            raise ValueError("unexpected constant inside of a literal pattern")
    elif kind not in (ast.Attribute, ast.JoinedStr, ast.TemplateStr):
        if not (_is_signed(node, int, float, complex)
                or kind is ast.BinOp and type(node.op) in (ast.Add, ast.Sub)
                and (_is_number(node.left, int, float) or _is_signed(node.left, int, float))
                and _is_number(node.right, complex)):
            raise ValueError("patterns may only match literals and attribute lookups")


def _capture(name):
    if name == "_":
        raise ValueError("can't capture name '_' in patterns")
    _name(name)


def _patterns(nodes, may_be_star=False):
    for node in nodes:
        _pattern(node, may_be_star)


def _pattern(node, may_be_star):
    _check_place(node)
    kind = type(node)
    if kind is ast.MatchValue:
        _pattern_value(node.value)
    elif kind is ast.MatchSingleton:
        if node.value is not None and type(node.value) is not bool:
            raise ValueError("MatchSingleton can only contain True, False and None")
    elif kind is ast.MatchSequence:
        _patterns(node.patterns, True)
    elif kind is ast.MatchMapping:
        if len(node.keys) != len(node.patterns):
            raise ValueError("MatchMapping doesn't have the same number of keys as patterns")
        if node.rest is not None:
            _capture(node.rest)
        for key in node.keys:
            if type(key) is not ast.Constant or key.value is not None and type(key.value) is not bool:
                _pattern_value(key)
        _patterns(node.patterns)
    elif kind is ast.MatchClass:
        if len(node.kwd_attrs) != len(node.kwd_patterns):
            raise ValueError("MatchClass doesn't have the same number of keyword attributes as patterns")
        _expression(node.cls, _LOAD)
        cls = node.cls
        while type(cls) is ast.Attribute:
            cls = cls.value
        if type(cls) is not ast.Name:
            raise ValueError("MatchClass cls field can only contain Name or Attribute nodes.")
        for name in node.kwd_attrs:
            _name(name)
        _patterns(node.patterns)
        _patterns(node.kwd_patterns)
    elif kind is ast.MatchStar:
        if not may_be_star:
            raise ValueError("can't use MatchStar here")
        if node.name is not None:
            _capture(node.name)
    elif kind is ast.MatchAs:
        if node.name is not None:
            _capture(node.name)
        if node.pattern is not None:
            if node.name is None:
                raise ValueError("MatchAs must specify a target name if a pattern is given")
            _pattern(node.pattern, False)
    elif kind is ast.MatchOr:
        if len(node.patterns) < 2:
            raise ValueError("MatchOr requires at least 2 patterns")
        _patterns(node.patterns)


# ------------------------------------------------------------- optimized trees


def optimized(tree, optimize, folds, text_annotations):
    """Change ``tree`` as CPython does before it compiles one. Without
    ``folds`` only the docstrings go. ``text_annotations`` stay as they are."""
    if type(tree) is not ast.FunctionType:
        _folded(tree, optimize, folds, text_annotations)
    return tree


def _docstring(body):
    return (bool(body) and type(body[0]) is ast.Expr and type(body[0].value) is ast.Constant
            and type(body[0].value.value) is str)


def _placed(node, place):
    node.lineno, node.col_offset = place.lineno, place.col_offset
    node.end_lineno, node.end_col_offset = place.end_lineno, place.end_col_offset
    return node


def _folded(node, *how):
    """The node that takes the place of ``node``."""
    optimize, folds, text_annotations = how
    kind = type(node)
    documented = False
    if kind in (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef):
        documented = _docstring(node.body)
        if documented and optimize >= 2:
            first = node.body.pop(0)
            if not node.body:
                rest = _placed(ast.Pass(), first)
                rest.end_lineno, rest.end_col_offset = first.lineno, first.col_offset + 4
                node.body.append(rest)
            documented = False
    elif kind is ast.MatchValue:
        node.value = _pattern_number(node.value) if folds else node.value
        return node
    elif kind is ast.MatchMapping and folds:
        node.keys = [_pattern_number(key) for key in node.keys]
    for name in kind._fields:
        value = getattr(node, name)
        if name == "annotation" or name == "returns":
            if text_annotations:
                continue
        elif name == "keys" and kind is ast.MatchMapping:
            continue
        if isinstance(value, ast.AST):
            setattr(node, name, _folded(value, *how))
        elif type(value) is list:
            index = 0
            for item in value:
                if isinstance(item, ast.AST):
                    value[index] = _folded(item, *how)
                index += 1
    if kind in (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef):
        if not documented and _docstring(node.body):
            # A string that came to the front is not the docstring.
            first = node.body[0]
            first.value = _placed(ast.JoinedStr([first.value]), first)
    elif not folds:
        pass
    elif kind is ast.Name:
        if node.id == "__debug__" and node.ctx is _LOAD:
            return _placed(ast.Constant(not optimize), node)
    elif kind is ast.BinOp:
        if (type(node.op) is ast.Mod and type(node.right) is ast.Tuple
                and type(node.left) is ast.Constant and isinstance(node.left.value, str)):
            return _formatted(node, node.left.value, node.right.elts)
    return node


def _pattern_number(node):
    if type(node) is ast.UnaryOp and type(node.op) in (ast.USub, ast.UAdd):
        if type(node.operand) is ast.Constant:
            value = node.operand.value
            return _placed(ast.Constant(-value if type(node.op) is ast.USub else +value), node)
    elif type(node) is ast.BinOp and type(node.op) in (ast.Add, ast.Sub):
        if type(node.right) is ast.Constant:
            node.left = left = _pattern_number(node.left)
            if type(left) is ast.Constant:
                right = node.right.value
                value = left.value + right if type(node.op) is ast.Add else left.value - right
                return _placed(ast.Constant(value), node)
    return node


def _text(value):
    node = ast.Constant(value)
    node.lineno = node.col_offset = node.end_lineno = node.end_col_offset = -1
    return node


def _digits(text, at):
    """The number at ``at``, -1 if it is too long, and where it ends."""
    end = at
    while text[end:end + 1] and text[end] in "0123456789":
        end += 1
    return (int(text[at:end] or "0") if end - at < 3 else -1), end


def _formatted(node, text, items):
    """``text % (items)`` as an f-string, or ``node`` if it has more than the
    simple %s, %r and %a."""
    for item in items:
        if type(item) is ast.Starred:
            return node
    values = []
    count = 0
    at = 0
    while True:
        start = at
        while at < len(text):
            if text[at] != "%":
                at += 1
            elif text[at + 1:at + 2] == "%":
                at += 2
            else:
                break
        if at > start:
            values.append(_text(text[start:at].replace("%%", "%")))
        if at >= len(text):
            break
        if count == len(items):
            return node
        at += 1
        left = False
        while text[at:at + 1] and text[at] in "-+ #0":
            left = left or text[at] == "-"
            at += 1
        begin = at
        width, at = _digits(text, at)
        shown = ""
        if at > begin:
            shown = ("" if left or not width else ">") + str(width)
        precision = 0
        if text[at:at + 1] == ".":
            precision, at = _digits(text, at + 1)
            shown += "." + str(precision)
        if width < 0 or precision < 0 or not text[at:at + 1] or text[at] not in "sra":
            return node
        item = items[count]
        count += 1
        values.append(_placed(ast.FormattedValue(
            item, ord(text[at]), _text(shown) if shown else None), item))
        at += 1
    if count < len(items):
        return node
    return _placed(ast.JoinedStr(values), node)
