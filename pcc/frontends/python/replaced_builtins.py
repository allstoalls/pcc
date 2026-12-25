"""Builtins that a program replaces.

An assignment to ``open`` of the ``builtins`` module, or a ``mock.patch`` of it,
changes what every module's ``open`` means, and one to a new attribute makes a
name of every module. The compiler gives a builtin its meaning when it compiles, so a
module of the program that reads such a name gets it as ``_pcc_live_open``
instead, which codegen looks up in the ``builtins`` module where the read runs.
A builtin that is not there is the builtin itself.

What replaces a builtin is found in the program's texts: an assignment to an
attribute of the module, a call with the module and a literal name, an item of
its ``__dict__``, and a call of ``patch`` or ``setattr`` with a literal
``"builtins.NAME"``. An annotation means the builtin. Modules of pcc's library
keep the builtins they were compiled with. The functions of ``_FRAME_READERS``
read their caller's frame, so a value cannot stand for them.
"""

from __future__ import annotations

import re

PREFIX = "_pcc_live_"  # one underscore: a class body does not mangle it
# What a module's list of replaced definitions has before a builtin's name.
MARK = "builtins."

_FRAME_READERS = ("dir", "eval", "exec", "globals", "locals", "super", "vars")
_IMPORTED_AS = re.compile(r"\bimport\s+builtins\s+as\s+(\w+)")
_PATCHED = re.compile(r"""\b(?:patch|setattr)\(\s*["']builtins\.([A-Za-z_]\w*)["']""")


def replaced_names(source: str) -> list:
    """The names that a text gives a value in the ``builtins`` module."""
    if "builtins" not in source:
        return []
    module = "(?:" + "|".join(["builtins", "__builtins__"] + _IMPORTED_AS.findall(source)) + ")"
    found = _PATCHED.findall(source)
    found.extend(re.findall(r"\b" + module + r"\.([A-Za-z_]\w*)\s*(?::[^=\n]*)?=(?!=)", source))
    found.extend(re.findall(
        r"(?<!getattr)(?<!hasattr)\(\s*" + module + r"""\s*,\s*["']([A-Za-z_]\w*)["']""", source))
    found.extend(re.findall(
        r"(?:\b" + module + r"\.__dict__|\bvars\(\s*" + module + r"""\s*\))\s*\[\s*["']([A-Za-z_]\w*)["']\s*\]\s*=(?!=)""",
        source))
    return sorted({name for name in found if name not in _FRAME_READERS and not name.startswith("__")})


def readers_of_replaced(sources, installs_translation: bool) -> dict:
    """``{module: ["builtins.open", ...]}`` for the modules of the program that
    read a replaced name. ``sources`` has each module's name and text;
    gettext's ``install`` gives every module ``_``."""
    names = {"_"} if installs_translation else set()
    for _module, source in sources:
        names.update(replaced_names(source))
    found: dict = {}
    if not names:
        return found
    pattern = re.compile(r"(?<![\w.])(?:" + "|".join(sorted(names)) + r")\b")
    for module, source in sources:
        read = sorted(set(pattern.findall(source)))
        if read:
            found[module] = [MARK + name for name in read]
    return found


def add_readers(replaced: dict, sources, installs_translation: bool) -> dict:
    """``replaced`` (rebound_definitions.replaced_definitions) with the marks
    of readers_of_replaced."""
    for module, marks in readers_of_replaced(sources, installs_translation).items():
        replaced[module] = list(replaced.get(module, ())) + marks
    return replaced


def rename_replaced(module, marks) -> None:
    """Give the reads that ``marks`` name the names codegen looks up, in a
    parser tree."""
    names = [mark[len(MARK):] for mark in marks if mark.startswith(MARK)]
    if names:
        from pcc.frontends.python.py_lift import lower_annotation_scopes, scope_bindings
        from pcc.frontends.python.type_parameters import rename_module_reads

        lower_annotation_scopes(module)
        rename_module_reads(module, names, PREFIX, scope_bindings)


def live_name(name: str) -> str:
    """The builtin's name that codegen looks up for this one, else ""."""
    return name[len(PREFIX):] if name.startswith(PREFIX) else ""
