"""The imports of library modules that do not link what they name.

A function of a library module can import a module that only some programs
have (``_UNLINKED_PROVIDER_EDGES`` and ``pipeline_rare_links``). The code of
the library module is the same in all of them: it does not ask whether this
program has the module, and looks it up where the import runs, among the
modules that the program links. ModuleNotFoundError says that it has none.
"""

from __future__ import annotations

from pcc.frontends.python.module_inputs import settled_answer
from pcc.frontends.python.provider_platform import provider_platform

# Builtin dispatch lowers all that the module takes from these, so the import
# needs no module in any program.
_LOWERED = {
    "_sitebuiltins": ("os",),
    "functools": ("threading", "weakref"),
    "importlib.util": ("threading",),
    "site": ("textwrap",),
}
# Where builtin_function_values reads exit, help and the like, which a library
# module that defines such a name reads only while it has no value.
_LOOKED_UP = ("_pcc_site", "_pcc_site_texts")
# What the compiler lowers of these depends on whether the program has them.
_COMPILER_KNOWS = ("sys", "typing")


def library_imports(module_name: str, source_path: str):
    """``{module: whether the import looks it up}`` for the imports of a
    library module that link nothing; a name stands for the modules below it
    too. None for a module that is not of the library.

    An import that is not looked up finds no module: the compiler lowers what
    it is for, or the target's platform never runs it."""
    from pcc.frontends.python.pipeline_dependency_closure import _native_stdlib_root_for_path, _unlinked_imports

    if not source_path or _native_stdlib_root_for_path(source_path) is None:
        return None
    found = {}
    for name in _LOOKED_UP + _unlinked_imports(module_name):
        if name not in _COMPILER_KNOWS and name != module_name:
            found[name] = True
    for name in _LOWERED.get(module_name, ()):
        found[name] = False
    if module_name == "os":
        found["posixpath" if provider_platform() == "win32" else "ntpath"] = False
    return found


class _LibraryModules:
    """An answer for each module that the library has: it is the program's."""

    def get(self, name: str):
        from pcc.frontends.python.pipeline_dependency_closure import _locate_native_stdlib_module_source

        return None if _locate_native_stdlib_module_source(name) is None else True


def modules_without_extension(imports, program_names):
    """The modules for which a module with these ``library_imports`` looks for
    no native extension. The library's own come before those of a package."""
    return program_names if imports is None else _settled("program", program_names, _LibraryModules())


def is_settled(imports, name: str) -> bool:
    """Whether NAME is one of the imports of ``library_imports``."""
    return bool(imports) and settled_answer(imports, name) is not None


def bind_program_modules(codegen, imports, sibling_inits, program_names) -> None:
    """Give code generation the program's module lists, for a module with
    these ``library_imports``."""
    codegen._library_imports = imports
    if imports:
        # Looked up like a module of the program whose exports are unknown.
        sibling_inits = _settled("inits", sibling_inits, imports)
        absent = {}
        for name in imports:
            absent[name] = False
        program_names = _settled("program", program_names, absent)
    codegen._sibling_module_inits = sibling_inits
    codegen._program_module_names = program_names


def _settled(kind: str, names, answers):
    from pcc.frontends.python.module_inputs import ProgramNames

    if not isinstance(names, ProgramNames):
        names = ProgramNames(kind, names)
    return names.with_answers(answers)
