"""Lexical Python private names (Language Reference 6.2.1, "Private name
mangling").

Inside a class, an identifier of the form ``__spam`` that does not end in two
underscores is written ``_ClassName__spam``, with the class name's leading
underscores removed. The innermost enclosing class decides. The rule covers
every identifier the compiler sees in the class and in the functions defined
in it: names read and bound, attribute names, parameters, ``def`` and
``class`` bindings, ``global``/``nonlocal`` names, ``except ... as`` names,
and the names in imports (an undotted module name, an imported member, an
``as`` name, or the binding of a dotted import). Keyword names in a call
are not mangled, and a ``def`` or ``class`` keeps its written ``__name__``.

The lifter applies ``mangle_class_body`` to each class body before any other
rewrite, so names that later passes generate are not mangled. A call the
lifter wrote by a builtin's name (``Call.builtin_callee``: an f-string field's
``format``, the f-string join ``__pcc_fstring_concat``) keeps that name; only
its operands are the program's identifiers.
"""

from __future__ import annotations

from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_field_names,
    _py_ast_field_value,
    _py_ast_node_replace,
)
from pcc.frontends.python.py_ast import (
    Arg,
    Assign,
    Attr,
    Call,
    ClassDef,
    ClassType,
    DynType,
    ExceptHandler,
    FuncDef,
    Global,
    Import,
    ImportFrom,
    Name,
    Nonlocal,
    StrLit,
    StrType,
    ValueClassType,
)


def mangle_private_name(class_name: str, name: str) -> str:
    if not name.startswith("__") or name.endswith("__") or "." in name:
        return name
    if name.startswith("__pcc_"):
        return name  # The compiler made it; no class body wrote it.
    owner = class_name.lstrip("_")
    if not owner:
        return name
    return f"_{owner}{name}"


def source_name(node) -> str:
    """The name a ``def`` or ``class`` statement was written with, its
    ``__name__``. The statement binds ``node.name``."""
    if node.source_name:
        return node.source_name
    return node.name


def mangle_class_body(class_name, body):
    """``body``, a lifted class body, with its private names mangled for
    ``class_name``, the written name of the class.

    The lifter calls it through the object-pointer export of
    ``layer1_support`` like its other class-body transforms.

    A class nested in ``body`` had its own body mangled when it was lifted;
    only its binding, bases, keywords and decorators belong to this class.
    """
    if not class_name.lstrip("_"):
        return body
    return _mangle_value(body, class_name)


# Fields that hold no identifiers of the program: positions and the types
# inference fills in.
_SKIPPED_FIELDS = ("span", "ty")


def _mangle_value(value, owner: str):
    if isinstance(value, tuple):
        items = []
        changed = False
        for item in value:
            if isinstance(item, Import):
                imports = _mangle_import(item, owner)
                if len(imports) != 1 or imports[0] is not item:
                    changed = True
                items.extend(imports)
                continue
            new_item = _mangle_value(item, owner)
            if new_item is not item:
                changed = True
            items.append(new_item)
        if not changed:
            return value
        return tuple(items)
    # ``None`` first: ``type(None).__name__`` is the AST kind ``NoneType``.
    if value is None or len(_py_ast_field_names(value)) == 0:
        return value
    return _mangle_node(value, owner)


def _mangle_node(node, owner: str):
    changes = {}
    if isinstance(node, Name):
        _rename(changes, "ident", node.ident, owner)
        return _rebuilt(node, changes)
    if isinstance(node, Call) and node.builtin_callee:
        # The callee names a builtin, never a binding of the program.
        _mangle_fields(changes, node, owner, ("args", "kwargs"))
        return _rebuilt(node, changes)
    if isinstance(node, ClassType) or isinstance(node, ValueClassType):
        # An annotation names a class through a name or an attribute chain;
        # each of its identifiers is mangled.
        _rename(changes, "name", node.name, owner)
        if node.module:
            parts = []
            for part in node.module.split("."):
                parts.append(mangle_private_name(owner, part))
            module = ".".join(parts)
            if module != node.module:
                changes["module"] = module
        return _rebuilt(node, changes)
    if isinstance(node, Global) or isinstance(node, Nonlocal):
        names = []
        for name in node.names:
            names.append(mangle_private_name(owner, name))
        if tuple(names) != tuple(node.names):
            changes["names"] = tuple(names)
        return _rebuilt(node, changes)
    if isinstance(node, ImportFrom):
        if node.module:
            _rename(changes, "module", node.module, owner)
        names = []
        for member, alias in node.names:
            new_alias = alias
            if alias:
                new_alias = mangle_private_name(owner, alias)
            names.append((mangle_private_name(owner, member), new_alias))
        if tuple(names) != tuple(node.names):
            changes["names"] = tuple(names)
        return _rebuilt(node, changes)
    if isinstance(node, ClassDef):
        _rename_definition(changes, node, owner)
        _mangle_fields(changes, node, owner, ("bases", "keywords", "decorators"))
        return _rebuilt(node, changes)
    if isinstance(node, FuncDef):
        _rename_definition(changes, node, owner)
    elif isinstance(node, Attr) or isinstance(node, Arg):
        _rename(changes, "name", node.name, owner)
    elif isinstance(node, ExceptHandler):
        if node.name:
            _rename(changes, "name", node.name, owner)
    skipped = ("name", "ident", "source_name") + _SKIPPED_FIELDS
    for field_name in _py_ast_field_names(node):
        if field_name in skipped:
            continue
        _mangle_field(changes, node, field_name, owner)
    return _rebuilt(node, changes)


def _mangle_fields(changes, node, owner, field_names):
    for field_name in field_names:
        _mangle_field(changes, node, field_name, owner)


def _mangle_field(changes, node, field_name, owner):
    old = _py_ast_field_value(node, field_name, None)
    new = _mangle_value(old, owner)
    if new is not old:
        changes[field_name] = new


def _rename(changes, field_name, name, owner):
    mangled = mangle_private_name(owner, name)
    if mangled != name:
        changes[field_name] = mangled


def _rename_definition(changes, node, owner):
    mangled = mangle_private_name(owner, node.name)
    if mangled != node.name:
        changes["name"] = mangled
        changes["source_name"] = source_name(node)


def _mangle_import(node, owner):
    """Preserve the import order, including aliases in a compound statement.

    With no from-list, __import__("__pkg.child") returns the package. A
    normal `as` alias would bind the child. Only the package's local name is
    private here, so keep the original import string and store the result
    directly under that name. The callee is a builtin, never a local read.
    """
    result = []
    names = []
    for module, alias in node.names:
        head = module.split(".", 1)[0]
        binding = mangle_private_name(owner, head)
        if not alias and "." in module and binding != head:
            if names:
                result.append(Import(node.span, tuple(names)))
                names = []
            span = node.span
            dynamic = DynType(name="dyn")
            package = Call(
                span, dynamic, Name(span, dynamic, "__import__"),
                (StrLit(span, StrType(name="str"), module),), builtin_callee=True,
            )
            result.append(Assign(span, (Name(span, dynamic, binding),), package))
        else:
            names.append((mangle_private_name(owner, module),
                          mangle_private_name(owner, alias) if alias else alias))
    if names:
        if not result and tuple(names) == node.names:
            return [node]
        result.append(Import(node.span, tuple(names)))
    return result


def _rebuilt(node, changes):
    if not changes:
        return node
    return _py_ast_node_replace(node, changes)
