"""TypedDict class statements bind typing forms.

pcc resolves ``typing`` at compile time. A name imported from typing other
than Generic, Protocol and TypeVar has no run-time value, and a module-level
alias of one binds none (``Shape: TypeAlias = int | Sequence[int]``). A
class statement whose base is TypedDict, or a class defined that way, is such
a form too: its body holds only annotations, which pcc does not evaluate.

This pass rewrites the statement into the assignment ``Name = Base`` of its
first TypedDict base, so exports, inference and code generation all bind the
name as the typing form it is. Keywords such as ``total=False`` only describe
the keys and are dropped with the body. Reading the name as a value, which in
CPython gives a class whose call builds a dict, is a compile-time error.

Only statements of the module body and of its ``if`` and ``try`` blocks are
rewritten. A decorated class is left alone and keeps class lowering's error.
"""

from __future__ import annotations

from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.py_ast import Assign, Attr, ClassDef, DynType, If, Import, ImportFrom, Module, Name, Subscript, Try

_DYN = DynType(name="dyn")


def _typing_bindings(statements, typeddict_names: set, typing_modules: set) -> None:
    for stmt in statements:
        if isinstance(stmt, ImportFrom):
            if stmt.module == "typing" and not stmt.level:
                for imported, alias in stmt.names:
                    if imported == "TypedDict":
                        typeddict_names.add(alias or imported)
        elif isinstance(stmt, Import):
            for module_name, alias in stmt.names:
                if module_name == "typing":
                    typing_modules.add(alias or "typing")
        elif isinstance(stmt, If):
            _typing_bindings(stmt.body, typeddict_names, typing_modules)
            _typing_bindings(stmt.else_body, typeddict_names, typing_modules)
        elif isinstance(stmt, Try):
            _typing_bindings(stmt.body, typeddict_names, typing_modules)
            _typing_bindings(stmt.else_body, typeddict_names, typing_modules)


def _typeddict_base(base, typeddict_names: set, typing_modules: set):
    """The typing form ``base`` names when it is TypedDict or a TypedDict
    class, else None. ``Movie[int]`` of a generic one names Movie."""
    if isinstance(base, Subscript):
        base = base.obj
    if isinstance(base, Name):
        if base.ident in typeddict_names:
            return base
        return None
    if (isinstance(base, Attr) and base.name == "TypedDict"
            and isinstance(base.obj, Name) and base.obj.ident in typing_modules):
        return base
    return None


def _rewrite(statements, typeddict_names: set, typing_modules: set):
    """``statements`` with each TypedDict class statement made an assignment,
    or the same tuple when none is."""
    changed = False
    result = []
    for stmt in statements:
        replacement = stmt
        if isinstance(stmt, ClassDef) and not stmt.decorators:
            for base in stmt.bases:
                form = _typeddict_base(base, typeddict_names, typing_modules)
                if form is not None:
                    target = Name(span=stmt.span, ty=_DYN, ident=stmt.name)
                    replacement = Assign(span=stmt.span, targets=(target,), value=form, annotation=None)
                    typeddict_names.add(stmt.name)
                    break
        elif isinstance(stmt, If):
            body = _rewrite(stmt.body, typeddict_names, typing_modules)
            else_body = _rewrite(stmt.else_body, typeddict_names, typing_modules)
            if body is not stmt.body or else_body is not stmt.else_body:
                replacement = _py_ast_node_replace(stmt, {"body": body, "else_body": else_body})
        elif isinstance(stmt, Try):
            body = _rewrite(stmt.body, typeddict_names, typing_modules)
            else_body = _rewrite(stmt.else_body, typeddict_names, typing_modules)
            if body is not stmt.body or else_body is not stmt.else_body:
                replacement = _py_ast_node_replace(stmt, {"body": body, "else_body": else_body})
        if replacement is not stmt:
            changed = True
        result.append(replacement)
    if not changed:
        return statements
    return tuple(result)


def lower_typeddict_classes(module: Module) -> Module:
    """``module`` with its TypedDict class statements bound as typing forms."""
    typeddict_names: set = set()
    typing_modules: set = set()
    _typing_bindings(module.body, typeddict_names, typing_modules)
    if not typeddict_names and not typing_modules:
        return module
    body = _rewrite(module.body, typeddict_names, typing_modules)
    if body is module.body:
        return module
    return _py_ast_node_replace(module, {"body": body})
