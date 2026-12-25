"""The names that a module's star imports can bind.

``from m import *`` does not spell its names out, so a module that also
defines one of them hides that its definitions compete::

    try:
        from _locale import *
    except ImportError:
        def localeconv():
            ...

rebound_definitions gives such definitions names of their own. It needs the
names of the modules of the program that the star imports read. A name too
many only makes a definition an ordinary module variable. A star import that
does not link its module (library_imports) is left out: the library splits a
module in parts that define different names, and the module has to be lifted
alike in programs with and without the part.

A module can also give such names new values without naming them. CPython's
signal turns the constants that it has from _signal into enum members::

    from _signal import *
    IntEnum._convert_('Signals', __name__, lambda name: ...)

``converts_constants`` finds the call and ``assigned_names`` the constants.
"""
from __future__ import annotations

from pcc.frontends.python.py_parse import (
    _Assign,
    _Attr,
    _Call,
    _ClassDef,
    _Expr,
    _For,
    _FuncDef,
    _If,
    _Import,
    _ImportFrom,
    _Name,
    _Try,
    _While,
    _With,
)


class StarImportNames:
    """Finds the names; ``read_module(name)`` gives the parsed source and
    whether it is a package, or None for a module outside the program.
    ``leaves_out(importer, name)`` is true for a star import to leave out."""

    def __init__(self, read_module, leaves_out=None):
        self.read_module = read_module
        self.leaves_out = leaves_out
        self.bound = {}

    def names(self, module, module_name, is_package) -> set:
        """The names that the star imports of the parsed ``module`` can bind."""
        found: set = set()
        for source in self.sources(module.body, module_name, is_package):
            found |= self.bound_names(source)
        return found

    def sources(self, body, module_name, is_package) -> list:
        """The modules whose names the star imports of ``body`` can bind."""
        found = _star_sources(body, module_name, is_package)
        if self.leaves_out is None:
            return found
        return [name for name in found if not self.leaves_out(module_name, name)]

    def bound_names(self, module_name) -> set:
        known = self.bound.get(module_name)
        if known is not None:
            return known
        found: set = set()
        # Modules may import each other.
        self.bound[module_name] = found
        read = self.read_module(module_name)
        if read is None:
            return found
        module, is_package = read
        _collect_bound(module.body, found)
        for source in self.sources(module.body, module_name, is_package):
            found |= self.bound_names(source)
        self.bound[module_name] = found
        return found

    def assigned_names(self, module, module_name, is_package) -> set:
        """Those of ``names`` that hold values which the modules assign."""
        found: set = set()
        pending = [(module, module_name, is_package)]
        read: set = set()
        while pending:
            for source in self.sources(*_body_and_place(pending.pop())):
                program_module = None if source in read else self.read_module(source)
                read.add(source)
                if program_module is not None:
                    _collect_assigned(program_module[0].body, found)
                    pending.append((program_module[0], source, program_module[1]))
        return found


def _body_and_place(entry) -> tuple:
    module, module_name, is_package = entry
    return module.body, module_name, is_package


def converts_constants(module) -> bool:
    """Whether the body calls ``SomeEnum._convert_(name, __name__, ...)``."""
    pending = list(module.body)
    while pending:
        stmt = pending.pop()
        for block in _blocks(stmt):
            pending.extend(block or ())
        call = stmt.expr if isinstance(stmt, _Expr) else None
        if (isinstance(call, _Call) and isinstance(call.func, _Attr) and call.func.name == "_convert_"
                and len(call.args) > 1 and isinstance(call.args[1], _Name) and call.args[1].ident == "__name__"):
            return True
    return False


def _collect_assigned(body, names) -> None:
    for stmt in body or ():
        if isinstance(stmt, _Assign) and isinstance(stmt.target, _Name):
            names.add(str(stmt.target.ident))
        for block in _blocks(stmt):
            _collect_assigned(block, names)


def _blocks(stmt) -> list:
    """The statement lists of a compound statement that run in its scope."""
    if isinstance(stmt, (_If, _While, _For)):
        return [stmt.body, stmt.else_body]
    if isinstance(stmt, _With):
        return [stmt.body]
    if isinstance(stmt, _Try):
        blocks = [stmt.body]
        for handler in stmt.handlers:
            blocks.append(handler[2])
        blocks.append(stmt.else_body)
        blocks.append(stmt.finally_body)
        return blocks
    return []


def _star_sources(body, module_name, is_package) -> list:
    """The absolute names of the modules that ``body`` imports ``*`` from."""
    sources: list = []
    for stmt in body or ():
        if isinstance(stmt, _ImportFrom):
            for imported, _alias in stmt.names:
                if imported == "*":
                    sources.append(_absolute_module(stmt, module_name, is_package))
        for block in _blocks(stmt):
            sources.extend(_star_sources(block, module_name, is_package))
    return sources


def _absolute_module(stmt, module_name, is_package) -> str:
    if not stmt.level:
        return stmt.module or ""
    parts = module_name.split(".")
    dropped = stmt.level - 1 if is_package else stmt.level
    if dropped:
        parts = parts[:-dropped]
    if stmt.module:
        parts.append(stmt.module)
    return ".".join(parts)


def _collect_bound(body, names) -> None:
    """Add the names that ``body`` binds by definitions, imports and plain
    assignments."""
    for stmt in body or ():
        if isinstance(stmt, (_ClassDef, _FuncDef)):
            names.add(str(stmt.name))
        elif isinstance(stmt, _Assign):
            if isinstance(stmt.target, _Name):
                names.add(str(stmt.target.ident))
        elif isinstance(stmt, _Import):
            for imported, alias in stmt.names:
                names.add(alias or imported.split(".")[0])
        elif isinstance(stmt, _ImportFrom):
            for imported, alias in stmt.names:
                if imported != "*":
                    names.add(alias or imported)
        for block in _blocks(stmt):
            _collect_bound(block, names)
