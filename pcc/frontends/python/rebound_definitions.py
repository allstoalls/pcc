"""Module names that a definition shares with an import.

``def``, ``class`` and ``import`` bind a name to a value when they run::

    try:
        from _queue import Empty
    except ImportError:
        class Empty(Exception):
            pass

The compiler resolves a class or a function by its name, for each of these
statements at once, so one name with two of them is ambiguous: reads used
whichever statement was declared last, and two classes stopped the compile.
Each such statement now binds a name of its own and assigns its value to the
source's name where it runs. That name is then an ordinary module variable,
and every read of it gets the value it holds::

    try:
        from _queue import Empty as __pcc_def1__Empty
        Empty = __pcc_def1__Empty
        del __pcc_def1__Empty
    except ImportError:
        class __pcc_def2__Empty(Exception):   # __name__ stays "Empty"
            pass
        Empty = __pcc_def2__Empty

A name with two class statements, or a class and a ``def``, is ambiguous in
the same way. So is a class that an assignment replaces, in the module
(``C = decorated(C)``) or in a function that declares the name global. Functions alone are not: codegen reads a function name with
several definitions as a variable. A name imported from a module whose
members the compiler lowers itself (typing, threading's locks) has no value
to assign, so its statements stay as they are.
"""
from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.codegen.module_block_definitions import map_statement_blocks
from pcc.frontends.python.pipeline_import_policy import owned_base
from pcc.frontends.python.private_names import source_name
from pcc.frontends.python.py_ast import (
    Assign, ClassDef, Delete, DynType, FuncDef, Global, Import, ImportFrom, ListExpr, Name, TupleExpr,
)

# The module's namespace gets no class whose name starts so.
REBOUND_NAME_PREFIX = "__pcc_def"
_DYN = DynType(name="dyn")


def lower_rebound_definitions(module):
    """``module`` with a name of its own for each ambiguous definition."""
    bindings = {}
    _collect_bindings(module.body, bindings)
    if any("class" in kinds for kinds in bindings.values()):
        shared = set()
        _collect_global_names(module.body, shared)
        for name in shared:
            if name in bindings:
                bindings[name].append("value")
    names = set()
    for name in bindings:
        kinds = bindings[name]
        if len(kinds) > 1 and "owned" not in kinds and ("class" in kinds or ("def" in kinds and "import" in kinds)):
            names.add(name)
    if not names:
        return module
    return replace(module, body=_Rebinding(names).statements(module.body))


def _collect_global_names(body, names):
    """Add the names that functions in ``body`` declare global to ``names``."""
    for stmt in body:
        if isinstance(stmt, Global):
            names.update(stmt.names)
        elif isinstance(stmt, (FuncDef, ClassDef)):
            _collect_global_names(stmt.body, names)
        else:
            map_statement_blocks(stmt, lambda block: _collect_global_names(block, names) or block)


def _assigned_names(target):
    if isinstance(target, Name):
        return [target.ident]
    names = []
    if isinstance(target, (TupleExpr, ListExpr)):
        for elem in target.elems:
            names.extend(_assigned_names(elem))
    return names


def _collect_bindings(body, bindings):
    """Add the kinds of statements that bind each name to ``bindings``."""
    for stmt in body:
        if isinstance(stmt, ClassDef):
            bindings.setdefault(stmt.name, []).append("class")
        elif isinstance(stmt, FuncDef):
            bindings.setdefault(stmt.name, []).append("def")
        elif isinstance(stmt, Import):
            for imported, alias in stmt.names:
                bindings.setdefault(alias or imported.split(".")[0], []).append("import")
        elif isinstance(stmt, ImportFrom):
            for imported, alias in stmt.names:
                owned = not stmt.level and owned_base(stmt.module or "", imported)
                bindings.setdefault(alias or imported, []).append("owned" if owned else "import")
        elif isinstance(stmt, Assign):
            for target in stmt.targets if stmt.has_value else ():
                for name in _assigned_names(target):
                    bindings.setdefault(name, []).append("value")
        else:
            map_statement_blocks(stmt, lambda block: _collect_bindings(block, bindings) or block)


class _Rebinding:
    """The rewrite of one module."""

    def __init__(self, names):
        self.names = names
        self.made = 0

    def statements(self, body):
        out = []
        changed = False
        for stmt in body:
            lowered = self.statement(stmt)
            changed = changed or len(lowered) != 1 or lowered[0] is not stmt
            out.extend(lowered)
        return tuple(out) if changed else body

    def statement(self, stmt):
        """The statements that take the place of ``stmt``."""
        if isinstance(stmt, (ClassDef, FuncDef)):
            if stmt.name not in self.names:
                return (stmt,)
            hidden = self.hidden_name(stmt.name)
            made = replace(stmt, name=hidden, source_name=source_name(stmt))
            return (made,) + _renaming(stmt.span, hidden, stmt.name, isinstance(stmt, FuncDef))
        if isinstance(stmt, (Import, ImportFrom)):
            return self.import_statement(stmt)
        return (map_statement_blocks(stmt, lambda block: self.statements(block)),)

    def import_statement(self, stmt):
        """One import binds its names in order, and may fail at any of them."""
        out = []
        kept = []
        for imported, alias in stmt.names:
            bound = alias or imported
            if isinstance(stmt, Import) and not alias:
                bound = imported.split(".")[0]
            if bound not in self.names:
                kept.append((imported, alias))
                continue
            if bound != imported and not alias:
                # ``import a.b`` imports a.b and binds a.
                hidden = self.hidden_name(bound)
                out.append(replace(stmt, names=tuple(kept) + ((imported, hidden),)))
                out.append(Delete(stmt.span, (Name(stmt.span, _DYN, hidden),)))
                kept = []
                imported = bound
            hidden = self.hidden_name(bound)
            out.append(replace(stmt, names=tuple(kept) + ((imported, hidden),)))
            out.extend(_renaming(stmt.span, hidden, bound, True))
            kept = []
        if not out:
            return (stmt,)
        if kept:
            out.append(replace(stmt, names=tuple(kept)))
        return tuple(out)

    def hidden_name(self, name):
        self.made += 1
        return REBOUND_NAME_PREFIX + str(self.made) + "__" + name


def _renaming(span, hidden, name, published):
    """``name`` takes over the value of ``hidden``, which leaves the module's
    namespace when it was ``published`` there."""
    source = Name(span, _DYN, hidden)
    assign = Assign(span, (Name(span, _DYN, name),), source)
    if not published:
        return (assign,)
    return (assign, Delete(span, (source,)))
