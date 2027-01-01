"""TypedDict class statements.

``class Movie(TypedDict)`` makes a class whose call builds a dict and whose
body holds only annotations. No such class needs the layout, methods or
fields of a compiled class, so this pass rewrites the statement into the
assignment ``Movie = _typed_dict(...)`` (pcc/stdlib/_typing_dicts.py). Its
arguments are the module's name, the class's name and bases, for each key its
name and the qualifiers written around its type, the function that evaluates
the annotations when something reads them, and the value of ``total``. An
annotation that names the class gives no static type.

This form serves statements of the module body and of its ``if`` and ``try``
blocks that hold annotations alone. One in a function or a class, a decorated
one, and one whose body does more (a docstring, ``__pydantic_config__ =
...``) stays a class statement: its bases and keys become arguments of the
metaclass ``_typed_dict_class``, which makes the same class from the names
that the body bound.
"""

from __future__ import annotations

from pcc.frontends.python.class_annotations import ANNOTATE_FUNCTION
from pcc.frontends.python.class_statement_scopes import ScopedClassLowering
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.py_ast import (
    Assign, Attr, BoolLit, BoolType, Call, ClassDef, DictExpr, DynType, FuncDef, If, Import, ImportFrom, Module, Name,
    NoneLit, NoneType, Pass, Return, StrLit, StrType, Subscript, Try, TupleExpr,
)
from pcc.frontends.python.type_parameter_names import typing_value

_DYN = DynType(name="dyn")
_MAKE = "_typed_dict"
_METACLASS = "_typed_dict_class"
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


def _annotate_function(stmt):
    for item in stmt.body:
        if isinstance(item, FuncDef) and item.name == ANNOTATE_FUNCTION:
            return item
    return None


def _keys(stmt):
    keys = []
    function = _annotate_function(stmt)
    for inner in function.body if function is not None else ():
        if isinstance(inner, Return) and isinstance(inner.value, DictExpr):
            for key, annotation in inner.value.pairs:
                keys.append(_key(key, annotation))
    return TupleExpr(stmt.span, _DYN, tuple(keys))


def _declares_only(stmt) -> bool:
    """Whether the body of ``stmt`` holds annotations alone."""
    for item in stmt.body:
        if isinstance(item, Assign) and item.annotation is not None and not item.has_value or isinstance(item, Pass):
            continue
        if not isinstance(item, FuncDef) or item.name != ANNOTATE_FUNCTION:
            return False
    return True


def _class_statements(stmt) -> list:
    """The statements that make the TypedDict class ``stmt``."""
    span = stmt.span
    fields = NoneLit(span, NoneType(name="None"))
    result = []
    function = _annotate_function(stmt)
    if function is not None:
        name = _FIELDS + stmt.name
        result.append(_py_ast_node_replace(function, {"name": name, "decorators": (), "is_method": False}))
        fields = Name(span, _DYN, name)
    arguments = (
        Name(span, _DYN, "__name__"), StrLit(span, StrType(name="str"), stmt.name),
        TupleExpr(span, _DYN, tuple(stmt.bases)), _keys(stmt), fields,
    )
    call = Call(span, _DYN, Name(span, _DYN, typing_value(_MAKE)), arguments, tuple(stmt.keywords))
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
        if isinstance(stmt, ClassDef):
            for base in stmt.bases:
                form = _typeddict_base(base, typeddict_names, typing_modules)
                if form is not None:
                    typeddict_names.add(stmt.name)
                    if not stmt.decorators and _declares_only(stmt):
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


class _Scope:
    """The names that one scope binds, and which of them are TypedDict, a
    TypedDict class or the module typing."""

    def __init__(self, bound, is_class, typeddict_names, typing_modules):
        self.bound, self.is_class = bound, is_class
        self.typeddict_names, self.typing_modules = typeddict_names, typing_modules


class _ScopedLowering(ScopedClassLowering):
    """The rewrite of the class statements that _rewrite leaves."""

    def __init__(self, typeddict_names, typing_modules):
        self.scopes = [_Scope(frozenset(), False, typeddict_names, typing_modules)]

    def visible(self):
        """What the names mean in the innermost scope."""
        names, modules = set(), set()
        for index, scope in enumerate(self.scopes):
            if scope.is_class and index + 1 < len(self.scopes):
                continue
            names = names - scope.bound | scope.typeddict_names
            modules = modules - scope.bound | scope.typing_modules
        return names, modules

    def replaced(self, node, field, hidden):
        if not isinstance(node, (ClassDef, FuncDef)):
            return super().replaced(node, field, hidden)
        from pcc.frontends.python.codegen.hoist_boxing import collect_scope_bindings, function_local_bindings
        is_class = isinstance(node, ClassDef)
        bound = set(collect_scope_bindings(node.body) if is_class else function_local_bindings(node))
        scope = _Scope(bound, is_class, set(), set())
        _typing_bindings(node.body, scope.typeddict_names, scope.typing_modules)
        self.scopes.append(scope)
        try:
            return super().replaced(node, field, hidden)
        finally:
            self.scopes.pop()

    def class_statement(self, cls, hidden, top_level):
        names, modules = self.visible()
        for base in cls.bases:
            if _typeddict_base(base, names, modules) is not None:
                break
        else:
            return cls
        if _annotate_function(cls) is None and any(
                isinstance(item, Assign) and item.annotation is not None for item in cls.body):
            return cls
        self.scopes[-1].typeddict_names.add(cls.name)
        span = cls.span
        return _py_ast_node_replace(cls, {"bases": (), "keywords": (
            ("metaclass", Name(span, _DYN, typing_value(_METACLASS))),
            ("written", TupleExpr(span, _DYN, tuple(cls.bases))), ("keys", _keys(cls)),
        ) + tuple(cls.keywords)})


def makes_typed_dict(stmt) -> bool:
    """Whether the class statement ``stmt`` is one that this pass wrote."""
    for keyword, value in stmt.keywords:
        if keyword == "metaclass" and isinstance(value, Name) and value.ident == typing_value(_METACLASS):
            return True
    return False


def _imports_typeddict_inside(statements) -> bool:
    """Whether a function or a class imports TypedDict or typing for itself."""
    for stmt in statements:
        if isinstance(stmt, (ClassDef, FuncDef)):
            names, modules = set(), set()
            _typing_bindings(stmt.body, names, modules)
            if names or modules or _imports_typeddict_inside(stmt.body):
                return True
        elif isinstance(stmt, (If, Try)):
            if _imports_typeddict_inside(stmt.body) or _imports_typeddict_inside(stmt.else_body):
                return True
    return False


def lower_typeddict_classes(module: Module) -> Module:
    """``module`` with its TypedDict class statements rewritten."""
    typeddict_names: set = set()
    typing_modules: set = set()
    _typing_bindings(module.body, typeddict_names, typing_modules)
    if not typeddict_names and not typing_modules and not _imports_typeddict_inside(module.body):
        return module
    body = _rewrite(module.body, typeddict_names, typing_modules)
    body = _ScopedLowering(typeddict_names, typing_modules).statements(body, frozenset())
    if body is module.body:
        return module
    at = 0
    while isinstance(body[at], ImportFrom) and body[at].module == "__future__":
        at += 1
    make = ImportFrom(body[at].span, "_typing_dicts", tuple((name, typing_value(name)) for name in (_MAKE, _METACLASS)))
    return _py_ast_node_replace(module, {"body": tuple(body[:at]) + (make,) + tuple(body[at:])})
