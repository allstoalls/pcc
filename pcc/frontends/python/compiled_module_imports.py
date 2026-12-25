"""The compiled-module imports a module's code makes, and the closure check.

``py_compiled_module_import_by_name`` resolves through the image's own
registry, so naming a module the closure does not contain produces a binary
that links cleanly and then raises "No module named X" the first time that
import runs. Every route that generates a program module's code checks its
imports against the program's closure: the serial and single-module routes
from the IR text, the frontend workers from the generated module's globals.
"""

from __future__ import annotations

from pcc.frontends.python.library_imports import is_settled


# One per compiled-module import that codegen/import_lowering.py emits:
# ``import m``, the initializer guard, ``from m import x`` and
# ``from m import *``. Each global's name is the prefix and the module name.
COMPILED_MODULE_IMPORT_GLOBAL_PREFIXES = (
    ".pcc.compiled.mod.",
    ".pcc.compiled.ensure.",
    ".pcc.compiled.from.mod.",
    ".pcc.compiled.star.mod.",
)


def compiled_module_import_targets(ir_text: str) -> list:
    """Module names named by compiled-module imports in ``ir_text``.

    A plain scan rather than a regex: the pipeline is in the self-host
    closure and has no ``re`` import.
    """
    out: list = []
    for global_prefix in COMPILED_MODULE_IMPORT_GLOBAL_PREFIXES:
        prefix = "@" + global_prefix
        start = ir_text.find(prefix)
        while start >= 0:
            cursor = start + len(prefix)
            end = cursor
            while end < len(ir_text):
                ch = ir_text[end]
                if ch == "." or ch == "_" or ch.isalnum():
                    end += 1
                    continue
                break
            name = ir_text[cursor:end]
            if name and name not in out:
                out.append(name)
            start = ir_text.find(prefix, end)
    return out


def compiled_module_import_targets_in_globals(global_names) -> list:
    """Module names named by compiled-module imports among ``global_names``,
    the names of a generated module's globals."""
    out: list = []
    for name in global_names:
        for prefix in COMPILED_MODULE_IMPORT_GLOBAL_PREFIXES:
            if name.startswith(prefix) and len(name) > len(prefix):
                target = name[len(prefix):]
                if target not in out:
                    out.append(target)
                break
    return out


def missing_compiled_module_imports_message(mod_name: str, targets, module_names, looked_up=None) -> str:
    """The closure error for ``targets`` outside ``module_names``, or "". The
    imports ``looked_up`` (library_imports) may name an absent module."""
    if not module_names:
        return ""
    available = set(module_names)
    missing = []
    for target in targets:
        if target in available or target in missing or is_settled(looked_up, target):
            continue
        missing.append(target)
    if not missing:
        return ""
    return (
        "module "
        + mod_name
        + " imports compiled module(s) missing from the closure: "
        + ", ".join(sorted(missing))
        + "; admit the provider (see "
        + "pipeline_import_policy.NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER)"
        + " or give the imported names a native lowering"
    )
