"""How the import statements of library modules compile.

One object of a library module serves every program. The object does not ask
whether the program has the import system or the module ``builtins``: the
run-time functions of an import know when there is none. The rest is for
imports that do not link what they name; none is listed yet.

A function of a library module can import a module that only some programs
have (``_UNLINKED_PROVIDER_EDGES`` and ``pipeline_rare_links``). The code of
the library module is the same in all of them: it does not ask whether this
program has the module, and looks it up where the import runs, among the
modules that the program links. ModuleNotFoundError says that it has none.
"""

from __future__ import annotations

from pcc.frontends.python.module_inputs import settled_answer


def library_imports(module_name: str, source_path: str):
    """``{module: whether the import looks it up}`` for the imports of a
    library module that link nothing; a name stands for the modules below it
    too. None for a module that is not of the library."""
    from pcc.frontends.python.pipeline_dependency_closure import _native_stdlib_root_for_path

    if not source_path or _native_stdlib_root_for_path(source_path) is None:
        return None
    return {}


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
