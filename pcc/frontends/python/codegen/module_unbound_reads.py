"""Module variables that code may read before the module binds them.

A function may run before the statement that binds a variable it reads, and a
conditional statement may never bind one. CPython raises NameError then. Only
the names found here need a check at each read; a variable that is bound
before any code that reads it can run is loaded directly.
"""

from __future__ import annotations

from pcc.frontends.python.codegen.definite_assignment import (
    _SCOPED_CALLS, _SKIPPED_FIELDS, _Context, _stmt, load_key,
)
from pcc.frontends.python.codegen.hoist_analysis import _dataclass_field_names, _dataclass_field_value
from pcc.frontends.python.codegen.hoist_boxing import function_local_bindings
from pcc.frontends.python.py_ast import (
    Assign,
    AugAssign,
    BinOp,
    BoolLit,
    BytesLit,
    Call,
    ClassDef,
    ComplexLit,
    DictExpr,
    ExprStmt,
    FloatLit,
    For,
    FuncDef,
    Global,
    Import,
    ImportFrom,
    IntLit,
    Lambda,
    ListExpr,
    Name,
    NoneLit,
    Pass,
    StrLit,
    TupleExpr,
    UnaryOp,
    With,
)

_LITERALS = (IntLit, FloatLit, ComplexLit, BoolLit, NoneLit, StrLit, BytesLit)
#: Constructors that run no code of the program on literals and names.
_CONTAINERS = ("frozenset", "set", "dict", "list", "tuple")
#: Imports that run no code of the program.
_INERT_MODULES = ("__future__", "typing", "dataclasses", "abc")


class _Reads:
    """The names in a statement by when they are read."""

    def __init__(self) -> None:
        self.now: list = []  # (name, key of the load)
        self.scoped: set = set()  # read now, in a scope of its own
        self.later: set = set()  # in the body of a function


def _collect(value, reads, mode) -> None:
    if value is None or isinstance(value, (str, int, float, bool, bytes)):
        return
    if isinstance(value, (tuple, list)):
        for item in value:
            _collect(item, reads, mode)
        return
    if isinstance(value, Assign):
        for target in value.targets:
            _collect_target(target, reads, mode)
        _collect(value.value, reads, mode)
        return
    if isinstance(value, For):
        _collect_target(value.target, reads, mode)
        _collect(value.iter, reads, mode)
        _collect(value.body, reads, mode)
        _collect(value.else_body, reads, mode)
        return
    if isinstance(value, With):
        for item in value.items:
            _collect(item[0], reads, mode)
            _collect_target(item[1], reads, mode)
        _collect(value.body, reads, mode)
        return
    if isinstance(value, Name):
        if mode == "later":
            reads.later.add(value.ident)
        elif mode == "scoped":
            reads.scoped.add(value.ident)
        else:
            reads.now.append((value.ident, load_key(value)))
        return
    if isinstance(value, FuncDef):
        _collect(value.decorators, reads, mode)
        for arg in value.args:
            if arg.default is not None:
                _collect(arg.default, reads, mode)
        _collect(value.body, reads, "later")
        return
    if isinstance(value, Lambda):
        for arg in value.params:
            if arg.default is not None:
                _collect(arg.default, reads, mode)
        _collect(value.body, reads, "later")
        return
    if isinstance(value, ClassDef):
        _collect(value.decorators, reads, mode)
        _collect(value.bases, reads, mode)
        _collect(value.keywords, reads, mode)
        _collect(value.body, reads, "later" if mode == "later" else "scoped")
        return
    if isinstance(value, Call) and mode == "now" and isinstance(value.func, Name):
        if value.func.ident in _SCOPED_CALLS:
            mode = "scoped"
    for field in _dataclass_field_names(value):
        if field not in _SKIPPED_FIELDS:
            _collect(_dataclass_field_value(value, field, None), reads, mode)


def _collect_target(target, reads, mode) -> None:
    """The names that a store reads: those of its objects and indices."""
    if isinstance(target, Name):
        return
    if isinstance(target, (TupleExpr, ListExpr)):
        for item in target.elems:
            _collect_target(item, reads, mode)
        return
    if isinstance(target, Call):  # a starred target
        for item in target.args:
            _collect_target(item, reads, mode)
        return
    _collect(target, reads, mode)


def _bind_names(target, bound) -> None:
    if isinstance(target, Name):
        bound.add(target.ident)
    elif isinstance(target, (TupleExpr, ListExpr)):
        for item in target.elems:
            _bind_names(item, bound)
    elif isinstance(target, Call):  # a starred target
        for item in target.args:
            _bind_names(item, bound)


def _collect_bound(value, bound) -> None:
    """Names that a statement of the module, or ``global`` in a function, binds."""
    if isinstance(value, tuple):
        for item in value:
            _collect_bound(item, bound)
        return
    if isinstance(value, Assign):
        for target in value.targets:
            _bind_names(target, bound)
        return
    if isinstance(value, (AugAssign, For)):
        _bind_names(value.target, bound)
    elif isinstance(value, With):
        for item in value.items:
            if item[1] is not None:
                _bind_names(item[1], bound)
    elif isinstance(value, Import):
        for module_name, alias in value.names:
            bound.add(alias or module_name.split(".", 1)[0])
        return
    elif isinstance(value, ImportFrom):
        for attr_name, alias in value.names:
            bound.add(alias or attr_name)
        return
    elif isinstance(value, (FuncDef, ClassDef)):
        _collect_globals(value.body, bound)
        return
    for attribute in ("body", "else_body", "finally_body", "handlers"):
        child = getattr(value, attribute, None)
        if isinstance(child, tuple):
            _collect_bound(child, bound)


def _collect_globals(value, bound) -> None:
    if isinstance(value, tuple):
        for item in value:
            _collect_globals(item, bound)
        return
    if isinstance(value, Global):
        for name in value.names:
            bound.add(name)
        return
    for attribute in ("body", "else_body", "finally_body", "handlers"):
        child = getattr(value, attribute, None)
        if isinstance(child, tuple):
            _collect_globals(child, bound)


def _collect_local_classes(value, in_function, names) -> None:
    if isinstance(value, tuple):
        for item in value:
            _collect_local_classes(item, in_function, names)
        return
    if isinstance(value, ClassDef) and in_function:
        names.add(value.name)
    if isinstance(value, FuncDef):
        in_function = True
    for attribute in ("body", "else_body", "finally_body", "handlers"):
        child = getattr(value, attribute, None)
        if isinstance(child, tuple):
            _collect_local_classes(child, in_function, names)


def _collect_outside_reads(value, names, read) -> None:
    if value is None or not names or isinstance(value, (str, int, float, bool, bytes)):
        return
    if isinstance(value, (tuple, list)):
        for item in value:
            _collect_outside_reads(item, names, read)
        return
    if isinstance(value, Name):
        if value.ident in names:
            read.add(value.ident)
        return
    if isinstance(value, FuncDef):
        _collect_outside_reads(value.decorators, names, read)
        for arg in value.args:
            _collect_outside_reads(arg.default, names, read)
        inner = names.difference(function_local_bindings(value))
        _collect_outside_reads(value.body, inner, read)
        return
    if isinstance(value, Lambda):
        for arg in value.params:
            _collect_outside_reads(arg.default, names, read)
        inner = names.difference([arg.name for arg in value.params])
        _collect_outside_reads(value.body, inner, read)
        return
    for field in _dataclass_field_names(value):
        if field not in _SKIPPED_FIELDS:
            _collect_outside_reads(_dataclass_field_value(value, field, None), names, read)


def local_class_names_read_outside(body) -> tuple:
    """Names of classes made in functions that code outside those functions
    reads. Such a read means the module's own name, bound through its
    namespace, or a NameError; never the function's class."""
    names: set = set()
    _collect_local_classes(body, False, names)
    read: set = set()
    _collect_outside_reads(body, names, read)
    return tuple(sorted(read))


def _inert(expr) -> bool:
    """Whether evaluating ``expr`` runs no function of the module."""
    if expr is None or isinstance(expr, (Name, Lambda)) or isinstance(expr, _LITERALS):
        return True
    if isinstance(expr, (TupleExpr, ListExpr)):
        return _all_inert(expr.elems)
    if isinstance(expr, DictExpr):
        for key, value in expr.pairs:
            # A key that is no literal may have a __hash__ of the program.
            if not isinstance(key, _LITERALS) or not _inert(value):
                return False
        return True
    if isinstance(expr, UnaryOp):
        return isinstance(expr.operand, _LITERALS)
    if isinstance(expr, BinOp):
        return isinstance(expr.lhs, _LITERALS) and isinstance(expr.rhs, _LITERALS)
    if isinstance(expr, Call) and isinstance(expr.func, Name) and not expr.kwargs:
        if expr.func.ident in _CONTAINERS and len(expr.args) <= 1:
            for argument in expr.args:
                elements = argument.elems if isinstance(argument, (TupleExpr, ListExpr)) else (argument,)
                for element in elements:
                    if not isinstance(element, _LITERALS):
                        return False
            return True
    return False


def _all_inert(exprs) -> bool:
    for expr in exprs:
        if not _inert(expr):
            return False
    return True


def _runs_code(stmt) -> bool:
    """Whether a function defined earlier could run during ``stmt``."""
    if isinstance(stmt, Pass):
        return False
    if isinstance(stmt, ExprStmt):
        return not _inert(stmt.expr)
    if isinstance(stmt, Assign):
        for target in stmt.targets:
            if not isinstance(target, Name):
                return True
        return stmt.has_value and not _inert(stmt.value)
    if isinstance(stmt, FuncDef):
        for arg in stmt.args:
            if not _inert(arg.default):
                return True
        return len(stmt.decorators) > 0
    if isinstance(stmt, ClassDef):
        if len(stmt.bases) > 0 or len(stmt.keywords) > 0:
            return True
        for decorator in stmt.decorators:
            called = decorator.func if isinstance(decorator, Call) else decorator
            if not isinstance(called, Name) or called.ident != "dataclass":
                return True
        for item in stmt.body:
            if not isinstance(item, (Assign, ExprStmt, FuncDef, Pass)):
                return True
            if isinstance(item, FuncDef) and len(item.decorators) == 1:
                decorator = item.decorators[0]
                if isinstance(decorator, Name) and decorator.ident in (
                    "property", "staticmethod", "classmethod",
                ):
                    continue
            if _runs_code(item):
                return True
        return False
    if isinstance(stmt, ImportFrom):
        return stmt.level != 0 or stmt.module not in _INERT_MODULES
    if isinstance(stmt, Import):
        for module_name, _alias in stmt.names:
            if module_name not in _INERT_MODULES:
                return True
        return False
    return True


def _collect_classes(value, classes) -> None:
    """Names that a class statement of the module, or of a block in it, binds."""
    if isinstance(value, tuple):
        for item in value:
            _collect_classes(item, classes)
        return
    if isinstance(value, ClassDef):
        classes.add(value.name)
        return
    if isinstance(value, FuncDef):
        return
    for attribute in ("body", "else_body", "finally_body", "handlers"):
        child = getattr(value, attribute, None)
        if isinstance(child, tuple):
            _collect_classes(child, classes)


def possibly_unbound_globals(body) -> tuple:
    """The variables and the classes of the module that some code may read
    while they are unbound, two sets of names."""
    classes: set = set()
    _collect_classes(body, classes)
    bound: set = set()
    _collect_bound(body, bound)
    unbound: set = set()
    later: set = set()
    state: set = set()
    context = _Context(set())
    for stmt in body:
        reads = _Reads()
        _collect(stmt, reads, "now")
        later |= reads.later
        unbound |= reads.scoped - state
        if _runs_code(stmt):
            unbound |= later - state
        after = _stmt(stmt, state, context)
        for name, key in reads.now:
            # Bound before the statement, or on every path inside it.
            if name not in state and (key is None or key not in context.safe):
                unbound.add(name)
        if after is None:
            break  # what follows never runs
        state = after
    unbound |= later - state
    return unbound & bound, unbound & classes
