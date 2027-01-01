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

A name with two class statements, a class and a ``def``, or a class and a
``del`` is ambiguous in the same way. So is a class that an assignment
replaces, in the module (``C = decorated(C)``) or in a function that declares
the name global. Functions alone are not: codegen reads a function name with
several definitions as a variable. Generators and coroutines are: a call of
one makes its object from the definition that the name resolves to. A name imported from a module whose
members the compiler lowers itself (typing, threading's locks) has no value
to assign, so its statements stay as they are.

A star import binds names that only its module tells: ``star_names`` has them
(star_import_names). It stays as it is, and codegen assigns its values to the
module variables that the definitions of the same names became, and to a name
that ``if False: name = name`` declares.

Another module can replace a definition too::

    threading.excepthook = hook

``replaced_names`` has the names of this module that the program replaces so.
Its own functions then read the value that the name has when they run. An
annotated variable that another module assigns loses its annotation, which
would give it storage for values of that type only. A name of a star import
that another module assigns is declared as above.
"""
from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.assigned_bases import BASES, assigned_bases
from pcc.frontends.python.codegen.module_block_definitions import map_statement_blocks
from pcc.frontends.python.generator_functions import funcdef_has_source_yield
from pcc.frontends.python.pipeline_import_policy import owned_base
from pcc.frontends.python.private_names import source_name
from pcc.frontends.python.py_ast import (
    Assign, BoolLit, BoolType, ClassDef, Delete, DynType, FuncDef, Global, If, Import, ImportFrom, ListExpr, Name,
    TupleExpr,
)

# The module's namespace gets no class whose name starts so.
REBOUND_NAME_PREFIX = "__pcc_def"
_DYN = DynType(name="dyn")


def lower_rebound_definitions(module, star_names, replaced_names):
    """``module`` with a name of its own for each ambiguous definition;
    ``star_names`` are those that its star imports can bind and
    ``replaced_names`` those that other modules assign."""
    bindings = {}
    _collect_bindings(module.body, bindings)
    for name in star_names:
        if name in bindings:
            bindings[name].append("import")
    if any("class" in kinds for kinds in bindings.values()):
        shared = set()
        _collect_global_names(module.body, shared)
        for name in shared:
            if name in bindings:
                bindings[name].append("value")
    names = set()
    for name in bindings:
        kinds = bindings[name]
        if "owned" in kinds:
            continue
        if name in replaced_names or (
                len(kinds) > 1 and ("class" in kinds or "generator" in kinds or (
                    "def" in kinds and "import" in kinds))):
            names.add(name)
    body = module.body
    declared = [name for name in replaced_names if name in star_names and name not in bindings]
    if replaced_names:
        body = _without_annotations(body, replaced_names)
    if names:
        body = _Rebinding(names).statements(body)
    if declared:
        body = tuple(body) + (_declaration(body[-1].span, declared),)
    return module if body is module.body else replace(module, body=body)


def _declaration(span, names):
    """``if False:`` with an assignment of each name to itself."""
    assigned = []
    for name in names:
        value = Name(span, _DYN, name)
        assigned.append(Assign(span, (value,), value))
    return If(span, BoolLit(span, BoolType(name="bool"), False), tuple(assigned))


def defined_names(module, star_names) -> list:
    """The names of ``module`` that are no plain variables: an assignment to
    one in another module would not reach the functions of this one."""
    from pcc.frontends.python.pipeline_exports import module_value_binding_names

    bindings = {}
    _collect_bindings(module.body, bindings)
    names = []
    for name in bindings:
        kinds = bindings[name]
        if ("owned" not in kinds and any(kind not in ("del", "value") for kind in kinds)
                and not name.startswith(REBOUND_NAME_PREFIX)):
            names.append(name)
    if star_names:
        assigned = module_value_binding_names(module.body)
        for name in sorted(star_names):
            if name not in bindings and name not in assigned:
                names.append(name)
    if not _can_hold_raw_pointers(module):
        for stmt in module.body:
            name = _annotated_name(stmt)
            if name is not None and name not in names:
                names.append(name)
    return names


def _annotated_name(stmt):
    if isinstance(stmt, Assign) and stmt.has_value and stmt.annotation is not None and isinstance(
            stmt.targets[0], Name):
        return stmt.targets[0].ident
    return None


def _can_hold_raw_pointers(module) -> bool:
    """Whether annotations of ``module`` may tell a pointer from an object."""
    for stmt in module.body:
        names = ()
        if isinstance(stmt, Import):
            names = [imported for imported, _alias in stmt.names]
        elif isinstance(stmt, ImportFrom):
            names = [stmt.module or ""]
        for imported in names:
            if imported == "pcc" or imported.startswith(("pcc.extern", "pcc.unsafe")):
                return True
    return False


def _without_annotations(body, names):
    out = []
    changed = False
    for stmt in body:
        if _annotated_name(stmt) in names:
            stmt = replace(stmt, annotation=None)
            changed = True
        out.append(stmt)
    return tuple(out) if changed else body


def replaced_definitions(attribute_writes, definitions) -> dict:
    """``{module: [name, ...]}`` for the definitions that other modules
    assign. ``attribute_writes`` has the assignments as ``(module, name)``;
    ``definitions`` what defined_names gives for each module. Among them are
    the classes that get other bases (assigned_bases)."""
    replaced: dict = assigned_bases(attribute_writes, definitions)
    for module_name, name in attribute_writes:
        if name != BASES and name in definitions.get(module_name, ()):
            names = replaced.setdefault(module_name, [])
            if name not in names:
                names.append(name)
    return replaced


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
            bindings.setdefault(stmt.name, []).append(
                "generator" if stmt.is_async or funcdef_has_source_yield(stmt) else "def")
        elif isinstance(stmt, Delete):
            for target in stmt.targets:
                if isinstance(target, Name):
                    bindings.setdefault(target.ident, []).append("del")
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
