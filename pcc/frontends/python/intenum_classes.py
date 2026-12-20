"""Keep the class and identity of literal IntEnum members during lifting.

An integer constant alone loses member methods and aliases outside the
declaring module. Build the integer subclass using the ordinary int payload
and attribute paths. Only a statically bound enum.IntEnum and a class body
of literal integers and methods qualify for this expansion.
"""
from __future__ import annotations

from pcc.frontends.python import py_ast as pa

_DYN = pa.DynType("dyn")
_STR = pa.StrType("str")


def _member_value(expr):
    if isinstance(expr, pa.IntLit):
        return expr.value
    if isinstance(expr, pa.UnaryOp) and expr.op == "-" and isinstance(expr.operand, pa.IntLit):
        return -expr.operand.value
    return None


def _lookup_method(cls, comparisons):
    span = cls.span
    value = pa.Name(span, _DYN, "value")
    text = pa.Call(span, _DYN, pa.Name(span, _DYN, "repr"), (value,))
    message = pa.BinOp(span, _DYN, "+", text, pa.StrLit(span, _STR, " is not a valid " + cls.name))
    error = pa.Call(span, _DYN, pa.Name(span, _DYN, "ValueError"), (message,))
    comparisons.append(pa.Raise(span, error, None))
    args = (pa.Arg("cls", None, None, "pos"), pa.Arg("value", None, None, "pos"))
    return pa.FuncDef(span, "__new__", args, None, tuple(comparisons))


def _member_property(span, name):
    field = pa.Attr(span, _DYN, pa.Name(span, _DYN, "self"), "_" + name + "_")
    args = (pa.Arg("self", None, None, "pos"),)
    return pa.FuncDef(span, name, args, None, (pa.Return(span, field),),
                      (pa.Name(span, _DYN, "property"),))


def _member_text(cls, name):
    span = cls.span
    receiver = pa.Name(span, _DYN, "self")
    number = pa.Attr(span, _DYN, receiver, "_value_")
    text = pa.Call(span, _DYN, pa.Name(span, _DYN, "str"), (number,))
    if name == "__repr__":
        prefix = pa.StrLit(span, _STR, "<" + cls.name + ".")
        label = pa.Attr(span, _DYN, receiver, "_name_")
        result = pa.BinOp(span, _DYN, "+", prefix, label)
        for part in (pa.StrLit(span, _STR, ": "), text, pa.StrLit(span, _STR, ">")):
            result = pa.BinOp(span, _DYN, "+", result, part)
        text = result
    args = (pa.Arg("self", None, None, "pos"),)
    return pa.FuncDef(span, name, args, None, (pa.Return(span, text),))


def _expand(cls):
    if cls.decorators or cls.keywords:
        return None
    seen = set()
    first = {}
    body = []
    comparisons = []
    assignments = []
    for stmt in cls.body:
        if isinstance(stmt, pa.FuncDef):
            if stmt.name in ("__new__", "__init__", "name", "value") or stmt.name in seen:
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
        number = _member_value(stmt.value)
        if number is None or name in seen or name in ("name", "value"):
            return None
        seen.add(name)
        span = stmt.span
        owner = pa.Name(span, _DYN, cls.name)
        member = pa.Attr(span, _DYN, owner, name)
        if number in first:
            assignments.append(pa.Assign(span, (member,), pa.Attr(span, _DYN, owner, first[number])))
            continue
        first[number] = name
        # Construct once without calling the lookup method, then publish
        # the member's two attributes through the normal instance namespace.
        create = pa.Attr(span, _DYN, pa.Name(span, _DYN, "int"), "__new__")
        instance = pa.Call(span, _DYN, create, (owner, stmt.value))
        assignments.append(pa.Assign(span, (member,), instance))
        assignments.append(pa.Assign(span, (pa.Attr(span, _DYN, member, "_name_"),),
                                     pa.StrLit(span, _STR, name)))
        assignments.append(pa.Assign(span, (pa.Attr(span, _DYN, member, "_value_"),), stmt.value))
        match = pa.Compare(span, _DYN, "==", pa.Name(span, _DYN, "value"), stmt.value)
        existing = pa.Attr(span, _DYN, pa.Name(span, _DYN, "cls"), name)
        comparisons.append(pa.If(span, match, (pa.Return(span, existing),)))
    if not first:
        return None
    body.append(_lookup_method(cls, comparisons))
    body.append(_member_property(cls.span, "name"))
    body.append(_member_property(cls.span, "value"))
    for name in ("__repr__", "__str__"):
        if name not in seen:
            body.append(_member_text(cls, name))
    base = pa.Name(cls.span, _DYN, "int")
    result = [pa.ClassDef(cls.span, cls.name, (base,), (), tuple(body))]
    result.extend(assignments)
    return result


def lower_intenum_classes(module):
    """Only expand module classes after the unique binding of their base."""
    aliases = set()
    modules = set()
    counts = None
    result = []
    for stmt in module.body:
        if isinstance(stmt, pa.ImportFrom) and not stmt.level and stmt.module == "enum":
            for name, alias in stmt.names:
                if name == "IntEnum":
                    aliases.add(alias or name)
        elif isinstance(stmt, pa.Import):
            for name, alias in stmt.names:
                if name == "enum":
                    modules.add(alias or name)
        elif isinstance(stmt, pa.ClassDef) and len(stmt.bases) == 1:
            base = stmt.bases[0]
            binding = ""
            if isinstance(base, pa.Name) and base.ident in aliases:
                binding = base.ident
            elif (isinstance(base, pa.Attr) and base.name == "IntEnum"
                  and isinstance(base.obj, pa.Name) and base.obj.ident in modules):
                binding = base.obj.ident
            if binding:
                if counts is None:
                    from pcc.frontends.python.pipeline_exports import scope_binding_counts
                    counts = scope_binding_counts(module.body)
                if counts.get(binding) == 1 and not any(
                    key in counts for key in ("int", "property", "repr", "str", "ValueError")
                ):
                    expanded = _expand(stmt)
                    if expanded is not None:
                        result.extend(expanded)
                        continue
        result.append(stmt)
    if len(result) == len(module.body):
        return module
    return pa.Module(module.name, tuple(result), module.docstring)
