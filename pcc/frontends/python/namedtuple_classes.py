"""Lower field-only typing.NamedTuple declarations to the owned tuple factory.

The typing provider has no class object. Preserve field order, the defining
module and normal class identity by binding the factory's result at the
original statement. Leave other class bodies to normal class diagnostics.
"""
from __future__ import annotations

from pcc.frontends.python import py_ast as pa

_DYN = pa.DynType("dyn")
_STR = pa.StrType("str")


def _fields(cls):
    fields = []
    names = set()
    for statement in cls.body:
        if (not isinstance(statement, pa.Assign) or statement.annotation is None
                or statement.has_value or len(statement.targets) != 1):
            return None
        target = statement.targets[0]
        if not isinstance(target, pa.Name) or target.ident in names:
            return None
        names.add(target.ident)
        fields.append(pa.StrLit(target.span, _STR, target.ident))
    if not fields:
        return None
    return pa.TupleExpr(cls.span, _DYN, tuple(fields))


def _declaration(cls, factory, fields):
    span = cls.span
    typename = pa.StrLit(span, _STR, cls.name)
    module = pa.Name(span, _DYN, "__name__")
    call = pa.Call(
        span, _DYN, pa.Name(span, _DYN, factory), (typename, fields),
        (("module", module),),
    )
    return pa.Assign(span, (pa.Name(span, _DYN, cls.name),), call)


def lower_namedtuple_classes(module):
    """Only act on an unambiguous import preceding a module-level class."""
    names = set()
    modules = set()
    counts = None
    factory = ""
    result = []
    for stmt in module.body:
        if isinstance(stmt, pa.ImportFrom) and stmt.module == "typing" and not stmt.level:
            for name, alias in stmt.names:
                if name == "NamedTuple":
                    names.add(alias or name)
        elif isinstance(stmt, pa.Import):
            for name, alias in stmt.names:
                if name == "typing":
                    modules.add(alias or name)
        elif (isinstance(stmt, pa.ClassDef) and len(stmt.bases) == 1
              and not stmt.decorators and not stmt.keywords):
            base = stmt.bases[0]
            binding = ""
            if isinstance(base, pa.Name) and base.ident in names:
                binding = base.ident
            elif (isinstance(base, pa.Attr) and base.name == "NamedTuple"
                  and isinstance(base.obj, pa.Name) and base.obj.ident in modules):
                binding = base.obj.ident
            if binding:
                if counts is None:
                    from pcc.frontends.python.pipeline_exports import scope_binding_counts
                    counts = scope_binding_counts(module.body)
                fields = _fields(stmt)
                if counts.get(binding) == 1 and fields is not None:
                    if not factory:
                        factory = "_pcc_namedtuple"
                        while factory in counts:
                            factory += "_"
                        result.append(pa.ImportFrom(stmt.span, "collections", (("namedtuple", factory),)))
                    result.append(_declaration(stmt, factory, fields))
                    continue
        result.append(stmt)
    if not factory:
        return module
    return pa.Module(module.name, tuple(result), module.docstring)
