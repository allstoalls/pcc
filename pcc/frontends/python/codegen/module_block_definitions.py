"""The definitions of a module, wherever its statements place them.

``def`` and ``class`` are executable statements: a module-level ``if``,
``try``, ``with`` or loop runs them like the module's own statements. The
hoisting pass reads those blocks through these helpers.
"""

from __future__ import annotations

from dataclasses import replace as _replace

from pcc.frontends.python.py_ast import (
    Assign,
    AugAssign,
    Call,
    ClassDef,
    DynType,
    For,
    FuncDef,
    If,
    Import,
    ImportFrom,
    ListExpr,
    Name,
    Try,
    TupleExpr,
    While,
    With,
)
from pcc.frontends.python.codegen.hoist_analysis import (
    _dataclass_field_names,
    _dataclass_field_value,
    _import_names_from_stmt,
)
from pcc.frontends.python.private_names import source_name as _source_name

_DYN = DynType(name="dyn")


def lift_nested_classes(module, qualnames, outer_classes):
    """Declare classes nested in module-level class bodies at module level.

    ``class Inner`` inside ``class Outer`` runs within the outer body and
    becomes an attribute of ``Outer``. Class lowering declares only module
    classes and skipped the nested statement, so ``Outer.Inner`` raised
    AttributeError and a method call on ``Outer.Inner()`` crashed codegen.
    Each nested class now precedes its outer class at module level under its
    own name (suffixed when that name is already bound), records
    ``Outer.Inner`` as its qualified name, and the outer body binds the
    attribute to it. The nested class body then runs before the outer one:
    class_body_statements keeps a nested class in place only when a program
    cannot tell. ``outer_classes`` gets the names and spans of the class
    statements around each one, which a traceback out of its body lists.
    """
    taken = set()
    module_bound_names(module.body, taken)
    body = _lift_block_classes(module.body, taken, qualnames, outer_classes)
    if body is module.body:
        return module
    return _replace(module, body=body)


def _lift_block_classes(stmts, taken, qualnames, outer_classes):
    """``stmts`` with the classes nested in its class statements before them.

    A class statement in a module-level ``if`` or ``try`` body is lifted into
    that body, where it runs only when the block does.
    """
    body = []
    changed = False
    for stmt in stmts:
        if isinstance(stmt, ClassDef):
            lifted, stmt = _lift_class_members(stmt, stmt.name, taken, qualnames, outer_classes, ())
            if lifted:
                body.extend(lifted)
                changed = True
        else:
            rebuilt = map_statement_blocks(
                stmt, lambda block: _lift_block_classes(block, taken, qualnames, outer_classes))
            if rebuilt is not stmt:
                stmt = rebuilt
                changed = True
        body.append(stmt)
    if not changed:
        return stmts
    return tuple(body)


def map_statement_blocks(stmt, rewrite):
    """``stmt`` with each statement list of a compound statement rewritten.

    ``rewrite`` returns its argument when it changed nothing, and then so does
    this function. A function or class body is a scope of its own, not a block
    of the enclosing one, and stays as it is.
    """
    changed = {}
    if isinstance(stmt, (If, While, For)):
        fields = ("body", "else_body")
    elif isinstance(stmt, With):
        fields = ("body",)
    elif isinstance(stmt, Try):
        fields = ("body", "else_body", "finally_body")
        handlers = []
        handler_changed = False
        for handler in stmt.handlers:
            block = _dataclass_field_value(handler, "body", ())
            body = rewrite(block)
            if body is not block:
                handler = _replace(handler, body=body)
                handler_changed = True
            handlers.append(handler)
        if handler_changed:
            changed["handlers"] = tuple(handlers)
    else:
        return stmt
    for field in fields:
        block = getattr(stmt, field)
        body = rewrite(block)
        if body is not block:
            changed[field] = body
    if not changed:
        return stmt
    return _replace(stmt, **changed)


def same_name_function_groups(stmts):
    """The functions defined more than once in ``stmts``, by name."""
    by_name = {}
    repeated = {}
    for stmt in stmts:
        if isinstance(stmt, FuncDef):
            same = by_name.setdefault(stmt.name, [])
            same.append(stmt)
            if len(same) == 2:
                repeated[stmt.name] = same
    return repeated


def module_definition_statements(body, out):
    """Collect the ``def`` and ``class`` statements that bind module names."""
    for stmt in body:
        if isinstance(stmt, (FuncDef, ClassDef)):
            out.append(stmt)
        elif isinstance(stmt, (If, While, For)):
            module_definition_statements(stmt.body, out)
            module_definition_statements(stmt.else_body, out)
        elif isinstance(stmt, With):
            module_definition_statements(stmt.body, out)
        elif isinstance(stmt, Try):
            module_definition_statements(stmt.body, out)
            for handler in stmt.handlers:
                module_definition_statements(_dataclass_field_value(handler, "body", ()), out)
            module_definition_statements(stmt.else_body, out)
            module_definition_statements(stmt.finally_body, out)


def module_bound_names(body, taken):
    """Collect module-scope names bound by ``body``, including in blocks."""
    for stmt in body:
        if isinstance(stmt, (ClassDef, FuncDef)):
            taken.add(stmt.name)
        elif isinstance(stmt, Assign):
            for target in stmt.targets:
                _target_bound_names(target, taken)
        elif isinstance(stmt, AugAssign):
            _target_bound_names(stmt.target, taken)
        elif isinstance(stmt, (Import, ImportFrom)):
            for _name, bound in _import_names_from_stmt(stmt):
                if bound:
                    taken.add(bound.split(".")[0])
        elif isinstance(stmt, For):
            _target_bound_names(stmt.target, taken)
            module_bound_names(stmt.body, taken)
            module_bound_names(stmt.else_body, taken)
        elif isinstance(stmt, (If, While)):
            module_bound_names(stmt.body, taken)
            module_bound_names(stmt.else_body, taken)
        elif isinstance(stmt, With):
            for _ctx, as_var in stmt.items:
                if as_var is not None:
                    _target_bound_names(as_var, taken)
            module_bound_names(stmt.body, taken)
        elif isinstance(stmt, Try):
            module_bound_names(stmt.body, taken)
            for handler in stmt.handlers:
                handler_name = _dataclass_field_value(handler, "name", None)
                if handler_name:
                    taken.add(handler_name)
                module_bound_names(_dataclass_field_value(handler, "body", ()), taken)
            module_bound_names(stmt.else_body, taken)
            module_bound_names(stmt.finally_body, taken)


def _target_bound_names(target, taken):
    if isinstance(target, Name):
        taken.add(target.ident)
    elif isinstance(target, (TupleExpr, ListExpr)):
        for element in target.elems:
            _target_bound_names(element, taken)
    elif (isinstance(target, Call) and isinstance(target.func, Name)
          and target.func.ident == "__starred__" and target.args):
        _target_bound_names(target.args[0], taken)


def _renamed_reads(node, names):
    """``node``, a class header, reading earlier nested classes by the names
    they have at module level."""
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return node
    if isinstance(node, tuple):
        return tuple(_renamed_reads(item, names) for item in node)
    if isinstance(node, Name):
        return _replace(node, ident=names[node.ident]) if node.ident in names else node
    replacements = {}
    for field in _dataclass_field_names(node):
        if field in ("span", "ty", "annotation", "return_ty"):
            continue
        value = _dataclass_field_value(node, field, None)
        renamed = _renamed_reads(value, names)
        if renamed is not value:
            replacements[field] = renamed
    return _replace(node, **replacements) if replacements else node


def _lift_class_members(cd, qualname, taken, qualnames, outer_classes, around):
    around = around + ((_source_name(cd), cd.span),)
    lifted = []
    members = []
    lifted_names = {}
    for item in cd.body:
        if not isinstance(item, ClassDef):
            members.append(item)
            continue
        if lifted_names:
            # The class body lowering keeps a class here only when nothing
            # else in the body binds the names its header reads.
            item = _replace(
                item, bases=_renamed_reads(item.bases, lifted_names),
                keywords=_renamed_reads(item.keywords, lifted_names),
                decorators=_renamed_reads(item.decorators, lifted_names),
            )
        inner_qualname = qualname + "." + _source_name(item)
        inner_lifted, inner = _lift_class_members(
            item, inner_qualname, taken, qualnames, outer_classes, around)
        name = item.name
        suffix = 0
        while name in taken:
            suffix += 1
            name = item.name + "_nest" + str(suffix)
        taken.add(name)
        lifted_names[item.name] = name
        qualnames[name] = inner_qualname
        outer_classes[name] = around
        lifted.extend(inner_lifted)
        lifted.append(_replace(inner, name=name))
        members.append(Assign(
            span=item.span,
            targets=(Name(span=item.span, ty=_DYN, ident=item.name),),
            value=Name(span=item.span, ty=_DYN, ident=name),
        ))
    if not lifted:
        return [], cd
    return lifted, _replace(cd, body=tuple(members))
