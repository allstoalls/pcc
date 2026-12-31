"""TypedDict class statements.

``class Movie(TypedDict)`` makes a class whose call builds a dict and whose
body holds only annotations. No such class needs the layout, methods or
fields of a compiled class, so this pass rewrites the statement into the
assignment ``Movie = _typed_dict(...)`` (pcc/stdlib/_typing_dicts.py). Its
arguments are the module's name, the class's name and bases, for each key its
name and the qualifiers written around its type, the function that evaluates
the annotations when something reads them, and the value of ``total``. An
annotation that names the class gives no static type.

Only statements of the module body and of its ``if`` and ``try`` blocks are
rewritten. A decorated class is left alone and keeps class lowering's error.
"""

from __future__ import annotations

from pcc.frontends.python.class_annotations import ANNOTATE_FUNCTION
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.py_ast import (
    Assign, Attr, BoolLit, BoolType, Call, ClassDef, DictExpr, DynType, FuncDef, If, Import, ImportFrom, Module, Name,
    NoneLit, NoneType, Return, StrLit, StrType, Subscript, Try, TupleExpr,
)
from pcc.frontends.python.type_parameter_names import typing_value

_DYN = DynType(name="dyn")
_MAKE = "_typed_dict"
_FIELDS = "_pcc_typed_dict_fields_"
_QUALIFIERS = ("Annotated", "ReadOnly", "Required", "NotRequired")


def _typing_bindings(statements, typeddict_names: set, typing_modules: set) -> None:
    for stmt in statements:
        if isinstance(stmt, ImportFrom):
            if stmt.module == "typing" and not stmt.level:
                for imported, alias in stmt.names:
                    if imported in ("TypedDict", "*"):
                        typeddict_names.add(alias or "TypedDict")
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


def _head(node) -> str:
    if isinstance(node, Attr):
        return node.name
    return node.ident if isinstance(node, Name) else ""


def _key(key, annotation):
    """``(name, whether it is required or None, whether it is read-only)``."""
    span = key.span
    required = NoneLit(span, NoneType(name="None"))
    readonly = False
    while isinstance(annotation, Subscript) and _head(annotation.obj) in _QUALIFIERS:
        name = _head(annotation.obj)
        if name == "ReadOnly":
            readonly = True
        elif name != "Annotated" and isinstance(required, NoneLit):
            required = BoolLit(span, BoolType(name="bool"), name == "Required")
        annotation = annotation.idx
        if isinstance(annotation, TupleExpr):
            annotation = annotation.elems[0]
    return TupleExpr(span, _DYN, (key, required, BoolLit(span, BoolType(name="bool"), readonly)))


def _class_statements(stmt) -> list:
    """The statements that make the TypedDict class ``stmt``."""
    span = stmt.span
    fields = NoneLit(span, NoneType(name="None"))
    keys = []
    result = []
    for item in stmt.body:
        if not isinstance(item, FuncDef) or item.name != ANNOTATE_FUNCTION:
            continue
        name = _FIELDS + stmt.name
        result.append(_py_ast_node_replace(item, {"name": name, "decorators": (), "is_method": False}))
        fields = Name(span, _DYN, name)
        for inner in item.body:
            if isinstance(inner, Return) and isinstance(inner.value, DictExpr):
                for key, annotation in inner.value.pairs:
                    keys.append(_key(key, annotation))
    arguments = (
        Name(span, _DYN, "__name__"), StrLit(span, StrType(name="str"), stmt.name),
        TupleExpr(span, _DYN, tuple(stmt.bases)), TupleExpr(span, _DYN, tuple(keys)), fields,
    )
    total = []
    for keyword, value in stmt.keywords:
        if keyword == "total":
            total.append((keyword, value))
    call = Call(span, _DYN, Name(span, _DYN, typing_value(_MAKE)), arguments, tuple(total))
    target = Name(span=span, ty=_DYN, ident=stmt.name)
    result.append(Assign(span=span, targets=(target,), value=call, annotation=None))
    return result


def _rewrite(statements, typeddict_names: set, typing_modules: set):
    """``statements`` with each TypedDict class statement rewritten, or the
    same tuple when there is none."""
    changed = False
    result = []
    for stmt in statements:
        replacement = stmt
        if isinstance(stmt, ClassDef) and not stmt.decorators:
            for base in stmt.bases:
                form = _typeddict_base(base, typeddict_names, typing_modules)
                if form is not None:
                    typeddict_names.add(stmt.name)
                    result.extend(_class_statements(stmt))
                    replacement = None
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
        if replacement is not None:
            result.append(replacement)
    if not changed:
        return statements
    return tuple(result)


def lower_typeddict_classes(module: Module) -> Module:
    """``module`` with its TypedDict class statements rewritten."""
    typeddict_names: set = set()
    typing_modules: set = set()
    _typing_bindings(module.body, typeddict_names, typing_modules)
    if not typeddict_names and not typing_modules:
        return module
    body = _rewrite(module.body, typeddict_names, typing_modules)
    if body is module.body:
        return module
    at = 0
    while isinstance(body[at], ImportFrom) and body[at].module == "__future__":
        at += 1
    make = ImportFrom(body[at].span, "_typing_dicts", ((_MAKE, typing_value(_MAKE)),))
    return _py_ast_node_replace(module, {"body": tuple(body[:at]) + (make,) + tuple(body[at:])})
