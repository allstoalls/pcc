"""The scopes that assignment expressions bind their names in (PEP 572).

A generator expression runs as a function of its own, and ``:=`` in it binds in
the scope that contains the expression. The function declares the name nonlocal
or global, and the function that contains the expression counts the name among
its own, as ``bind_generator_walruses`` makes it.

``lambda x: (y := x + 1) * y`` binds ``y`` in the lambda's own scope, like an
assignment in a ``def``. The lambda's body is an expression of the
statement that contains it, and the passes that work out what a function or a
module binds, captures or keeps in a cell read it there. The lifter therefore
spells such a name ``y.lambda``: no other scope can bind that spelling, so it
never meets the ``y`` of an enclosing scope. ``written_name`` gives back the
name a program sees, in ``locals()`` and in an UnboundLocalError.

A parameter that the body binds again keeps its name, since every scope pass
already knows it as the lambda's.
"""

from __future__ import annotations

from pcc.frontends.python.builtin_function_values import walrus_target_names
from pcc.frontends.python.codegen.hoist_boxing import collect_scope_bindings, scope_declared_names
from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_field_names,
    _py_ast_field_value,
    _py_ast_node_replace,
)
from pcc.frontends.python.py_ast import (
    Assign, DynType, ExprStmt, Global, Lambda, Name, NoneLit, NoneType, Nonlocal, StrLit,
)

_SUFFIX = ".lambda"
_SKIPPED_FIELDS = ("span", "ty")


def written_name(name: str) -> str:
    if name.endswith(_SUFFIX):
        return name[:-len(_SUFFIX)]
    return name


def walrus_declarations(span, names, global_names):
    """The declarations that open the function of a generator expression whose
    ``:=`` bind ``names``. ``global_names`` are the names the enclosing
    function declares global, or None at module level."""
    global_part = []
    nonlocal_part = []
    for name in names:
        part = nonlocal_part
        if global_names is None or name in global_names:
            part = global_part
        if name not in part:
            part.append(name)
    out = []
    if global_part:
        out.append(Global(span, tuple(global_part)))
    if nonlocal_part:
        out.append(Nonlocal(span, tuple(nonlocal_part)))
    return tuple(out)


def bind_generator_walruses(args, body, names):
    """A function body whose generator expressions bind ``names``, with each
    one that nothing else in the function binds made a local of it.

    A bare annotation does that: it binds no value.
    """
    known = set(collect_scope_bindings(body))
    known.update(scope_declared_names(body, True, True))
    for arg in args:
        known.add(arg.name)
    dyn = DynType("dyn")
    locals_ = []
    span = body[0].span
    for name in names:
        if name not in known:
            known.add(name)
            locals_.append(Assign(
                span, (Name(span, dyn, name),), NoneLit(span, NoneType("None")), dyn, False,
            ))
    if not locals_:
        return body
    head = 0
    if isinstance(body[0], ExprStmt) and isinstance(body[0].expr, StrLit):
        head = 1
    return tuple(body[:head]) + tuple(locals_) + tuple(body[head:])


def spell_lambda_locals(params, body):
    """``body`` with the names it binds, other than ``params``, respelled."""
    names = walrus_target_names(body)
    for param in params:
        names.discard(param.name)
    if not names:
        return body
    return _respell(body, names)


def _respell(node, names):
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return node
    if isinstance(node, tuple):
        items = []
        changed = False
        for item in node:
            new_item = _respell(item, names)
            if new_item is not item:
                changed = True
            items.append(new_item)
        return tuple(items) if changed else node
    if isinstance(node, Name):
        if node.ident in names:
            return _py_ast_node_replace(node, {"ident": node.ident + _SUFFIX})
        return node
    inner = names
    if isinstance(node, Lambda):
        inner = set(names)
        for param in node.params:
            inner.discard(param.name)
    changes = {}
    for field in _py_ast_field_names(node):
        if field in _SKIPPED_FIELDS:
            continue
        value = _py_ast_field_value(node, field, None)
        new_value = _respell(value, inner if field == "body" else names)
        if new_value is not value:
            changes[field] = new_value
    return _py_ast_node_replace(node, changes) if changes else node
