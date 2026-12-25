"""The imports of library modules that do not link what they name.

A function of a library module can import a module that only some programs
have (``_UNLINKED_PROVIDER_EDGES`` and ``pipeline_rare_links``). The code of
the library module is the same in all of them: it does not ask whether this
program has the module, and looks it up where the import runs, among the
modules that the program links. ModuleNotFoundError says that it has none.
"""

from __future__ import annotations

from pcc.frontends.python.module_inputs import settled_answer

# Builtin dispatch lowers all that these functions take from the module, so
# the import needs no module in any program.
_LOWERED = {
    "_sitebuiltins": ("os",),
    "functools": ("threading",),
    "importlib.util": ("threading",),
    "site": ("textwrap",),
}
# What the compiler lowers of these depends on whether the program has them.
_COMPILER_KNOWS = ("sys", "typing")


def library_imports(module_name: str, source_path: str):
    """``{module: whether the import looks it up}`` for the imports of a
    library module that link nothing; a name stands for the modules below it
    too. None for a module that is not of the library."""
    from pcc.frontends.python.pipeline_dependency_closure import _native_stdlib_root_for_path, _unlinked_imports

    if not source_path or _native_stdlib_root_for_path(source_path) is None:
        return None
    lowered = _LOWERED.get(module_name, ())
    found = {}
    for name in _unlinked_imports(module_name):
        if name not in _COMPILER_KNOWS and name != module_name:
            found[name] = name not in lowered
    return found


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
