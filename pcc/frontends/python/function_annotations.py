"""``f.__annotations__`` for a module-level function ``f``.

A function's annotations are evaluated when ``__annotations__`` is first
read, in the scope that defined the function, and the dict is kept on the
function (PEP 649; Language Reference 8.7). Under ``from __future__ import
annotations`` each value is instead the annotation's source text as
``ast.unparse`` writes it. Compiled function objects carry no annotate
function, so the lifter rewrites a read of ``f.__annotations__``, where ``f``
names one undecorated module-level ``def`` that nothing else binds, into a
call of a generated accessor. On its first call the accessor builds the dict
from the annotation expressions in parameter order, ``return`` last, and it
returns that same dict on every later call. Any other read keeps the
run-time attribute lookup.

A decorated module-level ``def`` hands its function object to its
decorators (``@show.register`` reads the first parameter's annotation), so
``add_decorated_annotate_accessors`` gives each one with annotations an
accessor too, named by ``decorated_accessor_key``. Its definition sets that
accessor as the function's ``__annotate__`` before any decorator runs
(user_function_lowering), and the run-time ``__annotations__`` calls it on
the first read (py_obj_ops_dispatch), as CPython 3.14 does.

The lifter calls ``add_function_annotation_accessors`` through the
object-pointer export of ``layer1_support`` like its other module transforms.
"""

from __future__ import annotations

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.codegen.hoist_boxing import (
    collect_scope_bindings,
    function_local_bindings,
)
from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_field_names,
    _py_ast_field_value,
    _py_ast_node_replace,
)
from pcc.frontends.python.py_ast import (
    Assign,
    Attr,
    AugAssign,
    BinOp,
    BoolLit,
    Call,
    ClassDef,
    Delete,
    DictExpr,
    DynType,
    ExprStmt,
    FloatLit,
    For,
    FuncDef,
    Global,
    If,
    ImportFrom,
    IntLit,
    Lambda,
    ListExpr,
    Name,
    NoneLit,
    StrLit,
    Subscript,
    TupleExpr,
    UnaryOp,
    With,
)

ACCESSOR_PREFIX = "__pcc_annotate_"
CACHE_PREFIX = "__pcc_annotations_"
ACCESSOR_SOURCE_FILE = "<pcc-annotations>"
_COMPREHENSIONS = ("_list_comp", "_dict_comp", "_set_comp", "_gen_comp")
_SKIPPED_FIELDS = ("span", "ty")


def add_function_annotation_accessors(module, candidates):
    """``module`` with accessors for the qualifying ``candidates``.

    Each candidate is ``(name, entries)`` for an undecorated module-level
    ``def name`` whose ``__annotations__`` the module reads; ``entries`` are
    ``(key, lifted annotation expression)`` pairs in ``__annotations__``
    order.
    """
    selected = []
    for candidate in candidates:
        if not _rebound(module.body, candidate[0]):
            selected.append(candidate)
    if not selected:
        return module
    names = []
    for candidate in selected:
        names.append(candidate[0])
    future = _has_future_annotations(module.body)
    body = _rewrite_value(module.body, names)
    definitions = []
    for candidate in selected:
        for stmt in _accessor_definitions(candidate[0], candidate[1], future, module.name):
            definitions.append(stmt)
    index = _insertion_index(body)
    new_body = tuple(body[:index]) + tuple(definitions) + tuple(body[index:])
    return _py_ast_node_replace(module, {"body": new_body})


def decorated_accessor_key(name, line):
    """The accessor key of the decorated module-level ``def name`` on ``line``."""
    return name + "__line" + str(line)


def add_decorated_annotate_accessors(module, candidates, pcc_names=()):
    """``module`` with an ``__annotate__`` accessor per ``(key, entries)``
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


def _rebound(body, name):
    """Whether anything but its one undecorated ``def`` binds ``name``."""
    defs = 0
    for stmt in body:
        if isinstance(stmt, FuncDef) and stmt.name == name:
            defs += 1
            if stmt.decorators:
                return True
            continue
        if name in collect_scope_bindings((stmt,)):
            return True
    if defs != 1:
        return True
    return _declared_or_stored(body, name)


def _declared_or_stored(value, name):
    """A ``global name`` declaration, or ``name.__annotations__`` as a target."""
    if isinstance(value, tuple) or isinstance(value, list):
        for item in value:
            if _declared_or_stored(item, name):
                return True
        return False
    if value is None or len(_py_ast_field_names(value)) == 0:
        return False
    if isinstance(value, Global) and name in value.names:
        return True
    if isinstance(value, Assign) or isinstance(value, Delete):
        if _mentions_read(value.targets, name):
            return True
    elif isinstance(value, AugAssign) or isinstance(value, For):
        if _mentions_read(value.target, name):
            return True
    elif isinstance(value, With):
        for item in value.items:
            if item[1] is not None and _mentions_read(item[1], name):
                return True
    for field_name in _py_ast_field_names(value):
        if field_name in _SKIPPED_FIELDS:
            continue
        if _declared_or_stored(_py_ast_field_value(value, field_name, None), name):
            return True
    return False


def _mentions_read(value, name):
    if isinstance(value, tuple) or isinstance(value, list):
        for item in value:
            if _mentions_read(item, name):
                return True
        return False
    if value is None or len(_py_ast_field_names(value)) == 0:
        return False
    if _annotations_read_name(value) == name:
        return True
    for field_name in _py_ast_field_names(value):
        if field_name in _SKIPPED_FIELDS:
            continue
        if _mentions_read(_py_ast_field_value(value, field_name, None), name):
            return True
    return False


def _annotations_read_name(node):
    if (
        isinstance(node, Attr)
        and node.name == "__annotations__"
        and isinstance(node.obj, Name)
    ):
        return node.obj.ident
    return ""


def _has_future_annotations(body):
    for stmt in body:
        if isinstance(stmt, ImportFrom) and stmt.module == "__future__":
            for member in stmt.names:
                if member[0] == "annotations":
                    return True
    return False


def _without(names, removed):
    out = []
    for name in names:
        if name not in removed:
            out.append(name)
    return out


# -------------------------------------------------------------- the rewrite


def _rewrite_value(value, names):
    """Rewrite reads in ``value`` where ``names`` resolve to module globals."""
    if not names:
        return value
    if isinstance(value, tuple):
        items = []
        changed = False
        for item in value:
            new_item = _rewrite_value(item, names)
            if new_item is not item:
                changed = True
            items.append(new_item)
        if not changed:
            return value
        return tuple(items)
    if value is None or len(_py_ast_field_names(value)) == 0:
        return value
    read = _annotations_read_name(value)
    if read and read in names:
        return _accessor_call(value, read)
    if isinstance(value, FuncDef):
        changes = {}
        _rewrite_field(changes, value, "decorators", names)
        _rewrite_field(changes, value, "args", names)
        _rewrite_field(changes, value, "body", _without(names, function_local_bindings(value)))
        return _rebuilt(value, changes)
    if isinstance(value, Lambda):
        params = []
        for param in value.params:
            params.append(param.name)
        changes = {}
        _rewrite_field(changes, value, "params", names)
        _rewrite_field(changes, value, "body", _without(names, params))
        return _rebuilt(value, changes)
    if isinstance(value, ClassDef):
        changes = {}
        _rewrite_field(changes, value, "bases", names)
        _rewrite_field(changes, value, "keywords", names)
        _rewrite_field(changes, value, "decorators", names)
        # A name the class body binds is read from that body's namespace;
        # its methods are left to the run-time lookup as well.
        _rewrite_field(changes, value, "body", _without(names, collect_scope_bindings(value.body)))
        return _rebuilt(value, changes)
    if (
        isinstance(value, Call)
        and isinstance(value.func, Name)
        and value.func.ident in _COMPREHENSIONS
    ):
        targets = []
        for clause in value.args[1:]:
            if isinstance(clause, Call) and clause.args:
                _target_idents(clause.args[0], targets)
        names = _without(names, targets)
    changes = {}
    for field_name in _py_ast_field_names(value):
        if field_name in _SKIPPED_FIELDS:
            continue
        _rewrite_field(changes, value, field_name, names)
    return _rebuilt(value, changes)


def _target_idents(target, out):
    """The names a comprehension clause's target binds."""
    if isinstance(target, Name):
        out.append(target.ident)
    elif isinstance(target, TupleExpr) or isinstance(target, ListExpr):
        for elem in target.elems:
            _target_idents(elem, out)
    elif isinstance(target, Call) and isinstance(target.func, Name) and target.func.ident == "*":
        for arg in target.args:
            _target_idents(arg, out)


def _rewrite_field(changes, node, field_name, names):
    old = _py_ast_field_value(node, field_name, None)
    new = _rewrite_value(old, names)
    if new is not old:
        changes[field_name] = new


def _rebuilt(node, changes):
    if not changes:
        return node
    return _py_ast_node_replace(node, changes)


def _accessor_call(read, name):
    dyn = DynType("dyn")
    return Call(
        read.span,
        dyn,
        Name(read.span, dyn, ACCESSOR_PREFIX + name),
        (),
        (),
        (),
        False,
    )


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
