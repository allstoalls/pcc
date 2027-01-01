"""Keep the identity of literal Enum and IntEnum members during lifting.

Scalar replacement loses member methods, names and aliases once a member
escapes its declaration. Allocate each distinct member once with its
ordinary payload and use metaclass dispatch for iteration over the class.
"""
from __future__ import annotations

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
from pcc.frontends.python.program_annotations import (
    is_application_module, program_has_enum, program_reads_annotations,
)

_DYN = pa.DynType("dyn")
_STR = pa.StrType("str")


def _member_value(expr):
    if isinstance(expr, (pa.IntLit, pa.StrLit, pa.BoolLit)):
        return expr.value
    if isinstance(expr, pa.UnaryOp) and expr.op == "-" and isinstance(expr.operand, pa.IntLit):
        return -expr.operand.value
    return None


def _lookup_method(cls, comparisons):
    span = cls.span
    value = pa.Name(span, _DYN, "value")
    owner = pa.Name(span, _DYN, "cls")
    actual = pa.Call(span, _DYN, pa.Name(span, _DYN, "type"), (value,))
    same_class = pa.Compare(span, _DYN, "is", actual, owner)
    comparisons.insert(0, pa.If(span, same_class, (pa.Return(span, value),)))
    text = pa.Call(span, _DYN, pa.Name(span, _DYN, "repr"), (value,))
    message = pa.BinOp(span, _DYN, "+", text, pa.StrLit(span, _STR, " is not a valid " + cls.name))
    error = pa.Call(span, _DYN, pa.Name(span, _DYN, "ValueError"), (message,))
    comparisons.append(pa.Raise(span, error, None))
    args = (pa.Arg("cls", None, None, "pos"), pa.Arg("value", None, None, "pos"))
    return pa.FuncDef(span, "__new__", args, None, tuple(comparisons))


def _copies(span, seen):
    """Enum.__copy__ and __deepcopy__, which give the member itself, and
    __reduce_ex__, which looks it up by its value."""
    receiver = pa.Name(span, _DYN, "self")
    value = pa.TupleExpr(span, _DYN, (pa.Attr(span, _DYN, receiver, "_value_"),))
    looked_up = pa.TupleExpr(span, _DYN, (pa.Attr(span, _DYN, receiver, "__class__"), value))
    methods = []
    for name, parameters, result in (("__copy__", ("self",), receiver), ("__deepcopy__", ("self", "memo"), receiver),
                                     ("__reduce_ex__", ("self", "protocol"), looked_up)):
        if name not in seen:
            args = tuple([pa.Arg(parameter, None, None, "pos") for parameter in parameters])
            methods.append(pa.FuncDef(span, name, args, None, (pa.Return(span, result),)))
    return methods


def _member_property(span, name):
    field = pa.Attr(span, _DYN, pa.Name(span, _DYN, "self"), "_" + name + "_")
    args = (pa.Arg("self", None, None, "pos"),)
    return pa.FuncDef(span, name, args, None, (pa.Return(span, field),),
                      (pa.Name(span, _DYN, "property"),))


def _member_text(cls, name, payload):
    span = cls.span
    receiver = pa.Name(span, _DYN, "self")
    value = pa.Attr(span, _DYN, receiver, "_value_")
    label = pa.Attr(span, _DYN, receiver, "_name_")
    if name == "__repr__":
        prefix = pa.StrLit(span, _STR, "<" + cls.name + ".")
        text = pa.Call(span, _DYN, pa.Name(span, _DYN, "repr"), (value,))
        result = pa.BinOp(span, _DYN, "+", prefix, label)
        for part in (pa.StrLit(span, _STR, ": "), text, pa.StrLit(span, _STR, ">")):
            result = pa.BinOp(span, _DYN, "+", result, part)
        text = result
    elif payload == "int":
        text = pa.Call(span, _DYN, pa.Name(span, _DYN, "str"), (value,))
    else:
        text = pa.BinOp(span, _DYN, "+", pa.StrLit(span, _STR, cls.name + "."), label)
    args = (pa.Arg("self", None, None, "pos"),)
    return pa.FuncDef(span, name, args, None, (pa.Return(span, text),))


def _member_format(span):
    """Enum.__format__, which formats what str() gives."""
    text = pa.Call(span, _DYN, pa.Name(span, _DYN, "str"), (pa.Name(span, _DYN, "self"),))
    result = pa.Call(span, _DYN, pa.Name(span, _DYN, "format"), (text, pa.Name(span, _DYN, "spec")))
    args = (pa.Arg("self", None, None, "pos"), pa.Arg("spec", None, None, "pos"))
    return pa.FuncDef(span, "__format__", args, None, (pa.Return(span, result),))


def _repr(span, value):
    return pa.Call(span, _DYN, pa.Name(span, _DYN, "repr"), (value,))


def _member_guard(span, method, args, values, names, prefix, suffix=""):
    """The class's ``method``, which refuses a member's name."""
    text = prefix[0]
    for part in prefix[1:] + (_repr(span, values[1]),):
        text = pa.BinOp(span, _DYN, "+", text, part)
    if suffix:
        text = pa.BinOp(span, _DYN, "+", text, pa.StrLit(span, _STR, suffix))
    error = pa.Call(span, _DYN, pa.Name(span, _DYN, "AttributeError"), (text,))
    member = pa.Compare(span, _DYN, "in", values[1], names)
    default = pa.Attr(span, _DYN, pa.Name(span, _DYN, "type"), method)
    return pa.FuncDef(span, method, args, None, (
        pa.If(span, member, (pa.Raise(span, error, None),)),
        pa.ExprStmt(span, pa.Call(span, _DYN, default, values)),
    ))


def _enum_type(span, meta_name):
    """The iteration order excludes aliases. Lookup by name includes them."""
    owner = pa.Name(span, _DYN, "cls")
    key = pa.Name(span, _DYN, "key")
    ordered = pa.Attr(span, _DYN, owner, "_pcc_enum_members_")
    names = pa.Attr(span, _DYN, owner, "_member_map_")
    values = pa.Attr(span, _DYN, owner, "_pcc_enum_values_")
    unary = (pa.Arg("cls", None, None, "pos"),)
    binary = unary + (pa.Arg("key", None, None, "pos"),)
    iteration = pa.Call(span, _DYN, pa.Name(span, _DYN, "iter"), (ordered,))
    length = pa.Call(span, _DYN, pa.Name(span, _DYN, "len"), (ordered,))
    lookup = pa.Subscript(span, _DYN, names, key)
    contains = pa.BoolExpr(span, _DYN, "or", pa.Compare(span, _DYN, "in", key, ordered),
                           pa.Compare(span, _DYN, "in", key, values))
    backwards = pa.Call(span, _DYN, pa.Name(span, _DYN, "reversed"), (ordered,))
    shown = pa.BinOp(span, _DYN, "+", pa.StrLit(span, _STR, "<enum "),
                     _repr(span, pa.Attr(span, _DYN, owner, "__name__")))
    shown = pa.BinOp(span, _DYN, "+", shown, pa.StrLit(span, _STR, ">"))
    stored = pa.Name(span, _DYN, "stored")
    ternary = binary + (pa.Arg("stored", None, None, "pos"),)
    methods = (
        pa.FuncDef(span, "__iter__", unary, None, (pa.Return(span, iteration),)),
        pa.FuncDef(span, "__reversed__", unary, None, (pa.Return(span, backwards),)),
        pa.FuncDef(span, "__repr__", unary, None, (pa.Return(span, shown),)),
        pa.FuncDef(span, "__len__", unary, None, (pa.Return(span, length),)),
        pa.FuncDef(span, "__getitem__", binary, None, (pa.Return(span, lookup),)),
        pa.FuncDef(span, "__contains__", binary, None, (pa.Return(span, contains),)),
        pa.FuncDef(span, "__members__", unary, None, (pa.Return(span, names),),
                   (pa.Name(span, _DYN, "property"),)),
        _member_guard(span, "__setattr__", ternary, (owner, key, stored), names,
                      (pa.StrLit(span, _STR, "cannot reassign member "),)),
        _member_guard(span, "__delattr__", binary, (owner, key), names,
                      (_repr(span, pa.Attr(span, _DYN, owner, "__name__")),
                       pa.StrLit(span, _STR, " cannot delete member ")), "."),
    )
    return pa.ClassDef(span, meta_name, (pa.Name(span, _DYN, "type"),), (), methods)


def _is_auto(expr, auto_names, modules, counts):
    if not isinstance(expr, pa.Call) or expr.args or expr.kwargs:
        return False
    fn = expr.func
    if isinstance(fn, pa.Name):
        return fn.ident in auto_names and counts.get(fn.ident) == 1
    if isinstance(fn, pa.Attr) and fn.name == "auto" and isinstance(fn.obj, pa.Name):
        return fn.obj.ident in modules and counts.get(fn.obj.ident) == 1
    return False


def _expand(cls, payload, meta_name, auto_names, modules, counts):
    if cls.decorators or cls.keywords:
        return None
    seen = set()
    first = {}
    body = []
    comparisons = []
    assignments = []
    ordered = []
    values = []
    names = []
    next_auto = 1
    owner = pa.Name(cls.span, _DYN, cls.name)
    # The metaclass looks here before every store, the first ones included.
    body.append(pa.Assign(cls.span, (pa.Name(cls.span, _DYN, "_member_map_"),),
                          pa.DictExpr(cls.span, _DYN, ())))
    for stmt in cls.body:
        if isinstance(stmt, pa.FuncDef):
            if (stmt.name in ("__new__", "__init__", "_missing_", "_generate_next_value_", "name", "value")
                    or stmt.name in seen):
                return None
            seen.add(stmt.name)
            body.append(stmt)
            continue
        if isinstance(stmt, pa.Pass) or (isinstance(stmt, pa.ExprStmt) and isinstance(stmt.expr, pa.StrLit)):
            body.append(stmt)
            continue
        if not isinstance(stmt, pa.Assign) or len(stmt.targets) != 1 or not stmt.has_value:
            return None
        target = stmt.targets[0]
        if not isinstance(target, pa.Name) or target.ident.startswith("_"):
            return None
        name = target.ident
        expression = stmt.value
        if _is_auto(expression, auto_names, modules, counts):
            func = expression.func
            binding = func.ident if isinstance(func, pa.Name) else func.obj.ident
            if binding in seen or next_auto is None or payload == "str":
                return None
            expression = pa.IntLit(stmt.span, pa.IntType("int"), next_auto)
        value = _member_value(expression)
        if value is None or name in seen or name in ("name", "value"):
            return None
        if payload == "int" and type(value) is not int:
            return None
        if payload == "str" and type(value) is not str:
            return None
        if isinstance(value, str):
            next_auto = None
        elif next_auto is not None:
            next_auto = value + 1 if not first else max(next_auto, value + 1)
        seen.add(name)
        span = stmt.span
        member = pa.Attr(span, _DYN, owner, name)
        names.append((pa.StrLit(span, _STR, name), member))
        if value in first:
            assignments.append(pa.Assign(span, (member,), pa.Attr(span, _DYN, owner, first[value])))
            continue
        first[value] = name
        ordered.append(member)
        values.append(expression)
        # Construct once without calling the lookup method, then publish
        # the member's two attributes through the normal instance namespace.
        create = pa.Attr(span, _DYN, pa.Name(span, _DYN, payload), "__new__")
        instance = pa.Call(span, _DYN, create, (owner,) if payload == "object" else (owner, expression))
        assignments.append(pa.Assign(span, (member,), instance))
        assignments.append(pa.Assign(span, (pa.Attr(span, _DYN, member, "_name_"),),
                                     pa.StrLit(span, _STR, name)))
        assignments.append(pa.Assign(span, (pa.Attr(span, _DYN, member, "_value_"),), expression))
        match = pa.Compare(span, _DYN, "==", pa.Name(span, _DYN, "value"), expression)
        existing = pa.Attr(span, _DYN, pa.Name(span, _DYN, "cls"), name)
        comparisons.append(pa.If(span, match, (pa.Return(span, existing),)))
    if not first:
        return None
    body.append(_lookup_method(cls, comparisons))
    body.append(_member_property(cls.span, "name"))
    body.append(_member_property(cls.span, "value"))
    for name in ("__repr__", "__str__"):
        if name not in seen:
            body.append(_member_text(cls, name, payload))
    span = cls.span
    # An IntEnum's member formats as the int that it is.
    if payload != "int" and "__format__" not in seen:
        body.append(_member_format(span))
    body.extend(_copies(span, seen))
    if payload == "object" and "__hash__" not in seen and "__eq__" not in seen:
        label = pa.Attr(span, _DYN, pa.Name(span, _DYN, "self"), "_name_")
        hashed = pa.Call(span, _DYN, pa.Name(span, _DYN, "hash"), (label,))
        args = (pa.Arg("self", None, None, "pos"),)
        body.append(pa.FuncDef(span, "__hash__", args, None, (pa.Return(span, hashed),)))
    bases = () if payload == "object" else (pa.Name(span, _DYN, payload),)
    keywords = (("metaclass", pa.Name(span, _DYN, meta_name)),)
    result = [pa.ClassDef(span, cls.name, bases, keywords, tuple(body))]
    result.extend(assignments)
    for attr, items in (("_pcc_enum_members_", ordered), ("_pcc_enum_values_", values)):
        target = pa.Attr(span, _DYN, owner, attr)
        result.append(pa.Assign(span, (target,), pa.TupleExpr(span, _DYN, tuple(items))))
    mapping = pa.DictExpr(span, _DYN, tuple(names))
    result.append(pa.Assign(span, (pa.Attr(span, _DYN, owner, "_member_map_"),), mapping))
    return result


def _reads(node, names) -> bool:
    """Whether ``node`` uses one of ``names``, or exports it by ``__all__``."""
    if isinstance(node, (tuple, list)):
        for item in node:
            if _reads(item, names):
                return True
        return False
    if isinstance(node, pa.Name):
        return node.ident in names
    if isinstance(node, pa.Assign) and node.has_value:
        for target in node.targets:
            if isinstance(target, pa.Name) and target.ident == "__all__":
                if not isinstance(node.value, (pa.ListExpr, pa.TupleExpr)):
                    return True
                for item in node.value.elems:
                    if not isinstance(item, pa.StrLit) or item.value in names:
                        return True
    if isinstance(node, (pa.Stmt, pa.Expr, pa.ExceptHandler, pa.Arg)):
        for field in _py_ast_field_names(node):
            if field != "span" and field != "ty" and _reads(_py_ast_field_value(node, field), names):
                return True
    return False


def _without_enum_import(stmt):
    """``stmt`` when it is no import of ``enum``, else the rest of it or None."""
    if isinstance(stmt, pa.ImportFrom) and not stmt.level and stmt.module == "enum":
        return None
    if isinstance(stmt, pa.Import):
        kept = tuple([item for item in stmt.names if item[0] != "enum"])
        if len(kept) != len(stmt.names):
            return pa.Import(stmt.span, kept) if kept else None
    return stmt


def _imports_inspect(body) -> bool:
    """Whether a module imports what shows how a class is made."""
    for stmt in body:
        if isinstance(stmt, pa.ImportFrom):
            if stmt.module in ("inspect", "pydoc") and not stmt.level:
                return True
        elif isinstance(stmt, pa.Import):
            for name, _alias in stmt.names:
                if name in ("inspect", "pydoc"):
                    return True
    return False


def _is_library_module(body) -> bool:
    # A kept tree names the file by its place in the library (library_files).
    return bool(body) and (body[0].span.file.startswith("<pcc>/")
                           or not is_application_module("", body[0].span.file))


def lower_intenum_classes(module):
    """Expand the enums of a module that uses ``enum`` for nothing else.

    The module then needs no ``enum`` at run time and the import goes away. If
    a single enum is not one of literals, or the module names something else
    of ``enum``, the module gets its classes from pcc/stdlib/enum.py. So does
    one that imports ``inspect`` or ``pydoc``, which show how a class is made
    and have ``enum`` in the program anyway, every module of an application
    with ``enum`` in the program for another one, which can ask for an
    ``Enum``, and every module of a program where another one reads the
    annotations: what reads them asks for the members and the bases of a class
    too. A module of pcc's library is
    compiled once for every program (library_objects), with or without such a
    reader, so its enums are always classes of ``enum``.
    """
    if (not module.body or _imports_inspect(module.body) or program_reads_annotations()
            or _is_library_module(module.body) or program_has_enum()
            and is_application_module(module.name or "", module.body[0].span.file)):
        return module
    aliases = {}
    auto_names = set()
    modules = set()
    counts = None
    meta_name = ""
    result = []
    for stmt in module.body:
        if isinstance(stmt, pa.ImportFrom) and not stmt.level and stmt.module == "enum":
            for name, alias in stmt.names:
                if name in ("Enum", "IntEnum"):
                    aliases[alias or name] = name
                elif name == "auto":
                    auto_names.add(alias or name)
                else:
                    return module
        elif isinstance(stmt, pa.Import):
            for name, alias in stmt.names:
                if name == "enum":
                    modules.add(alias or name)
        elif isinstance(stmt, pa.ClassDef) and len(stmt.bases) in (1, 2):
            base = stmt.bases[-1]
            binding = ""
            family = ""
            if isinstance(base, pa.Name) and base.ident in aliases:
                binding = base.ident
                family = aliases[binding]
            elif (isinstance(base, pa.Attr) and base.name in ("Enum", "IntEnum")
                  and isinstance(base.obj, pa.Name) and base.obj.ident in modules):
                binding = base.obj.ident
                family = base.name
            if binding:
                payload = "int" if family == "IntEnum" else "object"
                if len(stmt.bases) == 2:
                    mixin = stmt.bases[0]
                    if family != "Enum" or not isinstance(mixin, pa.Name) or mixin.ident != "str":
                        return module
                    payload = "str"
                if counts is None:
                    from pcc.frontends.python.pipeline_exports import scope_binding_counts
                    counts = scope_binding_counts(module.body)
                if counts.get(binding) != 1 or any(
                    key in counts for key in ("int", "property", "repr", "str", "ValueError", "AttributeError",
                                              "object", "type", "iter", "len", "hash", "reversed", "format")
                ):
                    return module
                candidate = meta_name or "_pcc_literal_enum_type"
                while candidate in counts:
                    candidate += "_"
                expanded = _expand(stmt, payload, candidate, auto_names, modules, counts)
                if expanded is None:
                    return module
                if not meta_name:
                    meta_name = candidate
                    result.append(_enum_type(stmt.span, meta_name))
                result.extend(expanded)
                continue
        kept = _without_enum_import(stmt)
        if kept is not None:
            result.append(kept)
    if not meta_name or _reads(result, tuple(aliases) + tuple(auto_names) + tuple(modules)):
        return module
    return pa.Module(module.name, tuple(result), module.docstring)
