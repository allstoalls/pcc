"""``f.__annotations__`` and ``f.__annotate__`` of functions and methods.

A function's annotations are evaluated when ``__annotations__`` is first
read, in the scope that defined the function, and the dict is kept on the
function (PEP 649; Language Reference 8.7). Under ``from __future__ import
annotations`` each value is instead the annotation's source text as
``ast.unparse`` writes it.

In a module that mentions a reader of annotations
(py_parse.reads_annotations) the lifter puts the function that evaluates them
next to each annotated ``def`` and stores it as the function's
``__annotate__``, which the run-time ``__annotations__`` calls
(py_obj_ops_dispatch):

* after an undecorated ``def``, ``f.__annotate__ = ...``;
* after a class statement, the same for the functions in its namespace,
  behind a staticmethod, classmethod or property too;
* any other decorator can keep or replace the function, so the function is
  annotated by a decorator of its own that runs first;
* after a dataclass, the same for the ``__init__`` that the decorator writes.
  Its accessor reads the annotations of the classes that declare the fields.

A decorated module-level ``def`` hands its function object to its decorators
(``@show.register`` reads the first parameter's annotation) whatever the
module mentions, so ``add_decorated_annotate_accessors`` gives each one with
annotations an accessor named by ``decorated_accessor_key``. Its definition
sets that accessor as the function's ``__annotate__`` before any decorator
runs (user_function_lowering).
"""

from __future__ import annotations

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.class_annotations import _name, _number, _store, _text, with_fake_globals
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.py_lex import Token
from pcc.frontends.python.py_ast import (
    Assign,
    Attr,
    BinOp,
    BoolLit,
    Call,
    DictExpr,
    ExprStmt,
    FloatLit,
    FuncDef,
    If,
    ImportFrom,
    IntLit,
    ListExpr,
    Name,
    NoneLit,
    StrLit,
    Subscript,
    TupleExpr,
    UnaryOp,
)
from pcc.frontends.python.type_parameters import rename_reads

ACCESSOR_PREFIX = "__pcc_annotate_"
# A decorator inside a class body: a name with two underscores is private there.
ANNOTATED_PREFIX = "_pcc_annotated_"
CACHE_PREFIX = "__pcc_annotations_"
ACCESSOR_SOURCE_FILE = "<pcc-annotations>"
_CLASS_VALUE = "__pcc_class_value_"
# Decorators of a method whose result keeps the function, and the attribute
# that holds it; the result of the others is the function.
_KEEPS_FUNCTION = {
    "staticmethod": "__func__", "classmethod": "__func__", "property": "fget",
    "getter": "fget", "setter": "fset", "deleter": "fdel",
    "abstractmethod": "", "final": "", "override": "",
}
# The annotations of a dataclass's __init__ (Lib/dataclasses.py,
# _make_annotate_function): of its fields, in the order they are declared,
# from the first class that annotates the name. ``annotations_of`` is
# annotationlib's, for the formats that are not values.
_INIT_ANNOTATE = '''
def KEY(format, owner=OWNER):
    if format > 2:
        raise NotImplementedError(format)
    read = getattr(format, "annotations_of", None)
    found = {}
    for item in owner.__pcc_dataclass_fields__.split(","):
        name, colon, flags = item.partition(":")
        if name and "i" not in flags and "x" not in flags:
            for base in owner.__mro__:
                own = base.__annotations__ if read is None else read(base)
                if name in own:
                    found[name] = own[name]
                    break
    found["return"] = None
    return found
if "__init__" in getattr(OWNER, "__dict__", ()):
    OWNER.__dict__["__init__"].__annotate__ = KEY
'''


def annotation_entries(node) -> list:
    """The ``(key, annotation)`` pairs of a parsed ``def``, in order."""
    out = []
    for param in node.params:
        if len(param) == 4 and param[2] is not None:
            out.append((param[1], param[2]))
    if node.returns is not None:
        out.append(("return", node.returns))
    return out


def statements_before(node, lifter, nested) -> list:
    """What runs before the parsed statement ``node``: the decorators that
    annotate its functions. ``nested`` says that a ``def`` is not a statement
    of the module itself."""
    if isinstance(node, pp._FuncDef):
        if nested and node.decorators:
            return _annotating_decorator(node, node.name, lifter)
        return []
    out = []
    if isinstance(node, pp._ClassDef):
        for item in node.body:
            if (isinstance(item, pp._FuncDef) and item.decorators
                    and _kept_in(item.decorators) is None):
                out.extend(_annotating_decorator(item, node.name + "_" + item.name, lifter))
    return out


def statements_after(node, lifter) -> list:
    """What runs after ``node``: the stores of ``__annotate__``."""
    line = node.line
    if isinstance(node, pp._FuncDef):
        entries = annotation_entries(node)
        if node.decorators or not entries:
            return []
        key = ACCESSOR_PREFIX + decorated_accessor_key(node.name, line)
        return [
            _definition(key, entries, [], lifter, line),
            _store(_member(_name(node.name, line), "__annotate__", line), _name(key, line), line),
        ]
    out = []
    if isinstance(node, pp._ClassDef):
        _annotate_methods(node, _name(node.name, line), node.name, bool(node.decorators), lifter, out)
    return out


def _annotate_methods(node, owner, path, decorated, lifter, out) -> None:
    functions = {}
    others = []
    for item in node.body:
        if isinstance(item, pp._FuncDef):
            kept = _kept_in(item.decorators or ())
            if kept is not None:
                functions[(item.name, kept)] = item
        else:
            others.append(item)
    bound = lifter.names_bound_by(others)
    for (name, kept), item in functions.items():
        entries = annotation_entries(item)
        if not entries or name in bound:
            continue
        line = item.line
        key = ACCESSOR_PREFIX + decorated_accessor_key(path + "_" + name, line)
        own = _text(mangle_private_name(node.name, name), line)
        namespace = _member(owner, "__dict__", line)
        if decorated:
            namespace = pp._Call(
                func=_name("getattr", line), args=[owner, _text("__dict__", line), pp._Tuple(elems=[], line=line)],
                line=line,
            )
        if name == "__new__":
            function = _member(owner, name, line)
        elif name in ("__init_subclass__", "__class_getitem__"):
            function = _member(_member(owner, name, line), "__func__", line)
        else:
            function = pp._Subscript(obj=_member(owner, "__dict__", line), idx=own, line=line)
        if kept and not name.startswith("__new__"):
            function = _member(function, kept, line)
        names = lifter.names_bound_by(node.body)
        out.append(_definition(key, entries, [owner] + names, lifter, line))
        out.append(pp._If(
            cond=pp._Compare(op="in", lhs=own, rhs=namespace, line=line),
            body=[_store(_member(function, "__annotate__", line), _name(key, line), line)], else_body=[], line=line,
        ))
    if _dataclass_decorators(node, lifter) and "__init__" not in lifter.names_bound_by(node.body):
        out.extend(_init_accessor(owner, path, node.line))
    for item in others:
        if isinstance(item, pp._ClassDef) and len(item.decorators or ()) == _dataclass_decorators(item, lifter):
            _annotate_methods(
                item, _member(owner, mangle_private_name(node.name, item.name), item.line), path + "_" + item.name,
                decorated or bool(item.decorators), lifter, out,
            )


def _dataclass_decorators(node, lifter) -> int:
    """How many decorators of the parsed class are ``@dataclass``."""
    count = 0
    for decorator in node.decorators or ():
        if isinstance(decorator, pp._Call):
            decorator = decorator.func
        if (lifter.dataclass_imports.member(decorator) == ("dataclasses", "dataclass")
                or isinstance(decorator, pp._Name) and decorator.ident == "dataclass"):
            count += 1
    return count


def _dotted(expr) -> str:
    if isinstance(expr, pp._Name):
        return expr.ident
    return _dotted(expr.obj) + "." + expr.name


def _init_accessor(owner, path, line) -> list:
    """The parsed _INIT_ANNOTATE for the class that the expression ``owner``
    names, all of it on ``line``."""
    key = ACCESSOR_PREFIX + decorated_accessor_key(path + "___init__", line)
    parser = pp.Parser(_INIT_ANNOTATE.replace("KEY", key).replace("OWNER", _dotted(owner)), ACCESSOR_SOURCE_FILE)
    parser._track_positions = False
    tokens = []
    for token in parser.tokens:
        tokens.append(Token(token.kind, token.text, line, token.col, token.raw_text))
    parser.tokens = tokens
    return pp.Parser.parse_module(parser).body


def _kept_in(decorators):
    """The attribute through which the decorated object holds the function,
    "" when it is the function, and None when the decorators do not say."""
    kept = ""
    for decorator in decorators:
        found = _KEEPS_FUNCTION.get(_decorator_name(decorator))
        if found is None:
            return None
        kept = kept or found
    return kept


def _decorator_name(decorator) -> str:
    if isinstance(decorator, pp._Name):
        return decorator.ident
    if isinstance(decorator, pp._Attr):
        return decorator.name
    return ""


def _annotating_decorator(node, name, lifter) -> list:
    """The definitions of a decorator that stores ``__annotate__``, which
    becomes the first one that the parsed ``def`` ``node`` applies."""
    entries = annotation_entries(node)
    line = node.line
    key = decorated_accessor_key(name, line)
    last = node.decorators[len(node.decorators) - 1]
    for decorator in node.decorators:
        if isinstance(decorator, pp._Name) and decorator.ident in lifter.overload_names:
            return []
        if _decorator_name(decorator) == "overload" and not lifter.keeps_overloads:
            return []
    if not entries or isinstance(last, pp._Name) and last.ident == ANNOTATED_PREFIX + key:
        return []
    node.decorators.append(_name(ANNOTATED_PREFIX + key, line))
    function = _name("function", line)
    return [
        _definition(ACCESSOR_PREFIX + key, entries, [], lifter, line),
        pp._FuncDef(
            name=ANNOTATED_PREFIX + key, params=[("", "function", None, None)],
            body=[
                _store(_member(function, "__annotate__", line), _name(ACCESSOR_PREFIX + key, line), line),
                pp._Return(value=function, line=line),
            ],
            line=line, decorators=[], type_params=[],
        ),
    ]


def annotate_definition(name, entries, lifter, line):
    """The accessor of the decorated module-level ``def name`` on ``line``."""
    return _definition(ACCESSOR_PREFIX + decorated_accessor_key(name, line), entries, [], lifter, line)


def _definition(key, entries, scope, lifter, line):
    """``def key(format): return {...}``. ``scope`` is the expression of the
    class the annotations belong to and the names that its body binds."""
    keys = []
    values = []
    for name, annotation in entries:
        keys.append(_text(name, line))
        if lifter.dataclass_imports.future:
            annotation = _text(unparse_annotation(lifter.lift_expr(annotation)), line)
        values.append(annotation)
    body = [
        # CPython's __annotate__(format): VALUE is 1; formats past
        # VALUE_WITH_FAKE_GLOBALS (2) are not supported, as in its own.
        pp._If(
            cond=pp._Compare(op=">", lhs=_name("format", line), rhs=_number(2, line), line=line),
            body=[pp._Raise(exc=_name("NotImplementedError", line), cause=None, line=line)],
            else_body=[], line=line,
        ),
    ]

    def build(shown):
        return [pp._Return(value=pp._Dict(keys=keys, values=shown, line=line), line=line)]

    def value_of(name):
        if name not in scope[1:]:
            return _name(name, line)
        return pp._Ternary(
            cond=pp._Compare(op="in", lhs=_text(name, line), rhs=_member(scope[0], "__dict__", line), line=line),
            then_expr=_member(scope[0], name, line), else_expr=_name(name, line), line=line,
        )

    if not lifter.dataclass_imports.future:
        body.extend(with_fake_globals(values, value_of, build, line))
        for name in rename_reads(values, scope[1:], _CLASS_VALUE):
            body.append(_store(_name(_CLASS_VALUE + name, line), value_of(name), line))
    body.extend(build(values))
    return pp._FuncDef(
        name=key, params=[("", "format", None, None)], body=body, line=line, decorators=[], type_params=[],
    )


def _member(expr, name, line):
    return pp._Attr(obj=expr, name=name, line=line)


def decorated_accessor_key(name, line):
    """The accessor key of the decorated module-level ``def name`` on ``line``."""
    return name + "__line" + str(line)


def add_decorated_annotate_accessors(module, candidates, pcc_names=()):
    """``module`` with an ``__annotate__`` accessor per ``(key, entries, definitions)``
    whose decorated def the module still holds (an overload stub a later
    def replaces is gone) and some decorator of which runs at run time.

    A decorator named from the pcc package (``c_abi_export``) is a compile
    time marker; a runtime module, freestanding ones included, gets none.
    """
    kept = set()
    for stmt in module.body:
        if not isinstance(stmt, FuncDef) or not stmt.decorators:
            continue
        for decorator in stmt.decorators:
            if _decorator_root(decorator) not in pcc_names:
                kept.add(decorated_accessor_key(stmt.name, stmt.span.line))
                break
    future = _has_future_annotations(module.body)
    definitions = []
    for candidate in candidates:
        if candidate[0] not in kept:
            continue
        if candidate[2]:
            definitions.extend(candidate[2])
            continue
        for stmt in _accessor_definitions(candidate[0], candidate[1], future, module.name):
            definitions.append(stmt)
    if not definitions:
        return module
    body = module.body
    index = _insertion_index(body)
    new_body = tuple(body[:index]) + tuple(definitions) + tuple(body[index:])
    return _py_ast_node_replace(module, {"body": new_body})


def _decorator_root(decorator):
    """The name a decorator expression starts from, or None."""
    while True:
        if isinstance(decorator, Call):
            decorator = decorator.func
        elif isinstance(decorator, Attr):
            decorator = decorator.obj
        elif isinstance(decorator, Name):
            return decorator.ident
        else:
            return None


def _has_future_annotations(body):
    for stmt in body:
        if isinstance(stmt, ImportFrom) and stmt.module == "__future__":
            for member in stmt.names:
                if member[0] == "annotations":
                    return True
    return False


# -------------------------------------------------------------- accessors


def _accessor_definitions(name, entries, future, module_name):
    cache = CACHE_PREFIX + name
    items = []
    for entry in entries:
        if future:
            value = repr(unparse_annotation(entry[1]))
        else:
            value = "None"
        items.append(repr(entry[0]) + ": " + value)
    source = (
        cache + " = None\n"
        # CPython's __annotate__(format): VALUE is 1; formats past
        # VALUE_WITH_FAKE_GLOBALS (2) are not supported, as in its own.
        + "def " + ACCESSOR_PREFIX + name + "(annotation_format=1):\n"
        + "    global " + cache + "\n"
        + "    if annotation_format > 2:\n"
        + "        raise NotImplementedError\n"
        + "    if " + cache + " is None:\n"
        + "        " + cache + " = {" + ", ".join(items) + "}\n"
        + "    return " + cache + "\n"
    )
    from pcc.frontends.python.py_lift import lift_module

    lifted = lift_module(pp.parse(source, filename=ACCESSOR_SOURCE_FILE), ACCESSOR_SOURCE_FILE, module_name)
    initial = lifted.body[0]
    accessor = lifted.body[1]
    if future or not entries:
        return [initial, accessor]
    return [initial, _with_annotation_values(accessor, entries)]


def _with_annotation_values(accessor, entries):
    """The accessor with its dict's placeholder values replaced."""
    guard = accessor.body[2]
    if not isinstance(guard, If) or not isinstance(guard.body[0], Assign):
        raise TypeError("annotation accessor source changed shape")
    store = guard.body[0]
    display = store.value
    if not isinstance(display, DictExpr) or len(display.pairs) != len(entries):
        raise TypeError("annotation accessor source changed shape")
    pairs = []
    index = 0
    while index < len(entries):
        pairs.append((display.pairs[index][0], entries[index][1]))
        index += 1
    display = _py_ast_node_replace(display, {"pairs": tuple(pairs)})
    store = _py_ast_node_replace(store, {"value": display})
    guard = _py_ast_node_replace(guard, {"body": (store,) + tuple(guard.body[1:])})
    body = tuple(accessor.body[:2]) + (guard,) + tuple(accessor.body[3:])
    return _py_ast_node_replace(accessor, {"body": body})


def _insertion_index(body):
    """After the module docstring and ``from __future__`` imports."""
    index = 0
    if (
        index < len(body)
        and isinstance(body[index], ExprStmt)
        and isinstance(body[index].expr, StrLit)
    ):
        index += 1
    while (
        index < len(body)
        and isinstance(body[index], ImportFrom)
        and body[index].module == "__future__"
    ):
        index += 1
    return index


# -------------------------------------------------------------- ast.unparse


def unparse_annotation(expr):
    """``ast.unparse`` of an annotation expression the lifter keeps exactly."""
    if isinstance(expr, Name):
        return expr.ident
    if isinstance(expr, Attr):
        return _unparse_primary(expr.obj) + "." + expr.name
    if isinstance(expr, Subscript):
        return _unparse_primary(expr.obj) + "[" + _unparse_index(expr.idx) + "]"
    if isinstance(expr, StrLit):
        return repr(expr.value)
    if isinstance(expr, NoneLit):
        return "None"
    if isinstance(expr, BoolLit):
        if expr.value:
            return "True"
        return "False"
    if isinstance(expr, IntLit):
        return str(expr.value)
    if isinstance(expr, FloatLit):
        return repr(expr.value)
    if isinstance(expr, UnaryOp) and expr.op == "-" and (
        isinstance(expr.operand, IntLit) or isinstance(expr.operand, FloatLit)
    ):
        return "-" + unparse_annotation(expr.operand)
    if isinstance(expr, TupleExpr):
        return "(" + _unparse_elements(expr.elems) + ")"
    if isinstance(expr, ListExpr):
        return "[" + ", ".join(_unparse_all(expr.elems)) + "]"
    if isinstance(expr, BinOp) and expr.op == "|":
        right = unparse_annotation(expr.rhs)
        if isinstance(expr.rhs, BinOp):
            right = "(" + right + ")"
        return unparse_annotation(expr.lhs) + " | " + right
    raise NotImplementedError(
        "PCC-PY-FUNCTION-ANNOTATIONS-UNIMPLEMENTED: the source text of a "
        + type(expr).__name__ + " annotation under 'from __future__ import annotations'"
    )


def _unparse_primary(expr):
    text = unparse_annotation(expr)
    if isinstance(expr, BinOp) or isinstance(expr, UnaryOp):
        return "(" + text + ")"
    return text


def _unparse_index(expr):
    if isinstance(expr, TupleExpr) and expr.elems:
        return _unparse_elements(expr.elems)
    return unparse_annotation(expr)


def _unparse_elements(elems):
    parts = _unparse_all(elems)
    if len(parts) == 1:
        return parts[0] + ","
    return ", ".join(parts)


def _unparse_all(elems):
    parts = []
    for elem in elems:
        parts.append(unparse_annotation(elem))
    return parts
