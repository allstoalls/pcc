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
many only makes a definition an ordinary module variable.
"""
from __future__ import annotations

from pcc.frontends.python.py_parse import (
    _Assign,
    _ClassDef,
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
    whether it is a package, or None for a module outside the program."""

    def __init__(self, read_module):
        self.read_module = read_module
        self.bound = {}

    def names(self, module, module_name, is_package) -> set:
        """The names that the star imports of the parsed ``module`` can bind."""
        found: set = set()
        for source in _star_sources(module.body, module_name, is_package):
            found |= self.bound_names(source)
        return found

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
        for source in _star_sources(module.body, module_name, is_package):
            found |= self.bound_names(source)
        self.bound[module_name] = found
        return found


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
