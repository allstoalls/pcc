"""Classes whose ``__bases__`` a program assigns.

A class statement over named bases settles what the class inherits: its
fields' places, the methods a call reaches, what ``super()`` finds. One over a
value leaves all of it to the running program. A class that gets other bases
later is compiled as one of the second kind::

    class Handler(Base): ...            class Handler((Base,)[0]): ...
    Handler.__bases__ = (Other,)        Handler.__bases__ = (Other,)

An assignment names its class through the module or its imports. One to any
other expression (``cls.__bases__``, ``type(self).__bases__``) may reach every
class of the program, though not those of the library. A class statement with a
subscripted or an unpacked base stays as it is. Where its bases are settled
(``class C(list[int])``) the assignment raises NotImplementedError when it runs
(pcc/runtime/py/py_class_bases.py), as one does that no source shows
(``setattr(cls, name, bases)``).
"""
from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.codegen.module_block_definitions import map_statement_blocks
from pcc.frontends.python.py_ast import (
    Attr, Call, ClassDef, DynType, FuncDef, IntLit, IntType, Name, Subscript, TupleExpr,
)

BASES = "__bases__"
_DYN = DynType(name="dyn")


def assigned_bases(attribute_writes, definitions) -> dict:
    """``{module: [name, ...]}``: ``C.__bases__`` for a class with assigned
    bases, ``__bases__`` for any class of the module. ``attribute_writes`` has
    the assignments as ``(path, name)``, and ``definitions`` the names of each
    module, with ``__bases__`` in those whose classes all count."""
    found: dict = {}
    for path, name in attribute_writes:
        if name != BASES:
            continue
        module_name, _dot, class_name = path.rpartition(".")
        if class_name and class_name in definitions.get(module_name, ()):
            found.setdefault(module_name, {})[class_name + "." + BASES] = True
            continue
        for module_name in definitions:
            if BASES in definitions[module_name]:
                found.setdefault(module_name, {})[BASES] = True
    return {module_name: list(names) for module_name, names in found.items()}


def lower_assigned_bases(module, names):
    """``module`` with a value for each base of the classes in ``names``,
    which assigned_bases gave for it."""
    everywhere = BASES in names
    if not everywhere and not any(name.endswith("." + BASES) for name in names):
        return module
    body = _statements(module.body, names, everywhere)
    return module if body is module.body else replace(module, body=body)


def _statements(body, names, everywhere):
    out = []
    changed = False
    for stmt in body:
        made = stmt
        if isinstance(stmt, (ClassDef, FuncDef)):
            if everywhere:
                inner = _statements(stmt.body, names, True)
                if inner is not stmt.body:
                    made = replace(stmt, body=inner)
            if isinstance(stmt, ClassDef) and (everywhere or stmt.name + "." + BASES in names):
                made = _over_values(made)
        else:
            made = map_statement_blocks(stmt, lambda block: _statements(block, names, everywhere))
        changed = changed or made is not stmt
        out.append(made)
    return tuple(out) if changed else body


def _over_values(stmt):
    bases = stmt.bases
    if not bases:
        # *() requests the same runtime layout without adding a base.
        # __prepare__ and the metaclass see (). Only type.__new__ supplies
        # the default object base, independent of any local named object.
        span = stmt.span
        unpack = Call(span, _DYN, Name(span, _DYN, "*"), (TupleExpr(span, _DYN, ()),))
        return replace(stmt, bases=(unpack,))
    for base in bases:
        while isinstance(base, Attr):
            base = base.obj
        if not isinstance(base, Name):
            return stmt
    return replace(stmt, bases=tuple([
        Subscript(base.span, _DYN, TupleExpr(base.span, _DYN, (base,)), IntLit(base.span, IntType(name="int"), 0))
        for base in bases
    ]))


def base_as_written(base):
    """The base that a class statement names, where _over_values made ``base`` of it."""
    if (isinstance(base, Subscript) and isinstance(base.obj, TupleExpr) and len(base.obj.elems) == 1
            and isinstance(base.idx, IntLit)):
        return base.obj.elems[0]
    return base
