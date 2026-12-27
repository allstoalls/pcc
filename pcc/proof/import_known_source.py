"""What an import statement gives for a module that has run, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_import_known``. Do not edit: change the
runtime and write it again. ``linked`` says that the program has the module,
``complete`` that its code has run, ``started`` that the program has an import
system with finders, ``support`` that the name is one of pcc's own, ``component``
that the module belongs to the library, and ``entry`` is what sys.modules has.
``owned``: a thread is
running its code now; ``running``: importlib is still running the module, which its spec says;
``settled``: the quick look could read there that it is not.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data


class Entry(Data):
    pass


@dataclass(frozen=True)
class Module(Entry):
    pass


@dataclass(frozen=True)
class NoneThere(Entry):
    """The program stored None: the import fails."""


@dataclass(frozen=True)
class Missing(Entry):
    pass


class Import(Data):
    pass


@dataclass(frozen=True)
class Same(Import):
    """The entry of sys.modules, with one more reference."""


@dataclass(frozen=True)
class Nothing(Import):
    """The quick look has no answer and has done nothing."""


@dataclass(frozen=True)
class Other(Import):
    """Code of a module or of the import system runs, or an error is raised."""


def is_module(entry: Entry) -> Bool:
    match entry:
        case Module():
            return True
        case _:
            return False


def linked_import(linked: Bool, complete: Bool, entry: Entry) -> Import:
    """``py_linked_module_import``."""
    return Same() if (linked and complete) and is_module(entry) else Other()


def system_import(entry: Entry, running: Bool) -> Import:
    """The import by the import system, which gives an entry of sys.modules that is not still running."""
    return Same() if is_module(entry) and (not running) else Other()


def quick(alone: Bool, linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, settled: Bool, entry: Entry) -> Import:
    """The first question of ``py_compiled_module_import_by_name``."""
    return (((Same() if ((not started) or support or settled) else Nothing()) if is_module(entry) else Nothing()) if ((not (not linked)) and complete and alone) else Nothing())


def whole(linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, owned: Bool, running: Bool, entry: Entry) -> Import:
    """The rest of it."""
    return (linked_import(linked, complete, entry) if support else (((Other() if ((not component) and (not complete)) else (linked_import(linked, complete, entry) if (not started) else (linked_import(linked, complete, entry) if ((not (not linked)) and (not complete) and owned) else system_import(entry, running)))) if (not (not linked)) else (linked_import(linked, complete, entry) if (not started) else (linked_import(linked, complete, entry) if ((not (not linked)) and (not complete) and owned) else system_import(entry, running)))) if (not started) else (linked_import(linked, complete, entry) if (not started) else (linked_import(linked, complete, entry) if ((not (not linked)) and (not complete) and owned) else system_import(entry, running)))))
