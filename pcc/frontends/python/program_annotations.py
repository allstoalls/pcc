"""Whether a program reads its functions' annotations at run time.

A module that mentions a reader keeps the annotations of its own functions
(py_parse.reads_annotations). The reader can be in another module: a framework
that calls ``inspect.signature`` on the functions it is given, or ``help()``.
Then every module of the application keeps its own. pcc's library and pcc
itself decide by their own text: their functions are not what an application
inspects. The workers of a compilation find the answer in their environment.

The enums of literals are another such question. ``intenum_classes`` makes them
without the ``enum`` module. Where that is in the program for another module or
for an extension, those can ask whether a value is an ``Enum``. So then the
enums of the application are classes of it.

``PCC_LAZY_MODULES`` holds names of modules, with commas between them. Every
module of the application imports these and their submodules on the first use
of a name, as if each had them in its ``__lazy_modules__``. It is a setting of
the user: a program can so leave out what a run does not reach.

An annotation that names a builtin type is a contract in the user's own code.
An installed package was written for CPython, which compares no value with an
annotation, and may pass a tuple for ``attrs: list``. In the modules of a
package site these annotations are hints, and with ``PCC_ANNOTATIONS=hints``
in every module of the application. A module that imports ``pcc`` was written
for it and keeps its contracts.
"""

from __future__ import annotations

import os

from pcc.frontends.python.pipeline_packages import is_installed_module
from pcc.frontends.python.py_parse import reads_annotations

_ENVIRONMENT = "PCC_PROGRAM_READS_ANNOTATIONS"
_ENUM_ENVIRONMENT = "PCC_PROGRAM_HAS_ENUM"
_LAZY_ENVIRONMENT = "PCC_LAZY_MODULES"
_HINTS_ENVIRONMENT = "PCC_ANNOTATIONS"


def program_reads_annotations() -> bool:
    return os.environ.get(_ENVIRONMENT, "") == "1"


def set_program_reads_annotations(value: bool) -> bool:
    """Store the answer for this process and its workers; the previous one."""
    before = program_reads_annotations()
    if value:
        os.environ[_ENVIRONMENT] = "1"
    else:
        os.environ.pop(_ENVIRONMENT, None)
    return before


def program_has_enum() -> bool:
    return os.environ.get(_ENUM_ENVIRONMENT, "") == "1"


def set_program_has_enum(value: bool) -> bool:
    """Store the answer for this process and its workers; the previous one."""
    before = program_has_enum()
    if value:
        os.environ[_ENUM_ENVIRONMENT] = "1"
    else:
        os.environ.pop(_ENUM_ENVIRONMENT, None)
    return before


def program_keeps_enums() -> bool:
    """Whether the application's enums of literals are classes of ``enum``."""
    return program_reads_annotations() or program_has_enum()


def program_lazy_modules() -> tuple:
    """The modules that ``PCC_LAZY_MODULES`` names."""
    names: list = []
    for name in os.environ.get(_LAZY_ENVIRONMENT, "").split(","):
        if name.strip():
            names.append(name.strip())
    return tuple(names)


def program_question() -> str:
    """What the name of a question about a source text needs after it, if the
    answer depends on the program in these ways."""
    answer = ""
    if program_reads_annotations():
        answer = " with annotations"
    elif program_has_enum():
        answer = " with enum"
    lazily = program_lazy_modules()
    return answer + " without " + ",".join(lazily) if lazily else answer


def is_application_module(name: str, path: str) -> bool:
    if name == "pcc" or name.startswith("pcc."):
        return False
    return "/pcc/stdlib/" not in os.path.abspath(path).replace("\\", "/")


def annotations_are_hints(name: str, path: str) -> bool:
    """Whether no annotation of a builtin type in the module is a contract."""
    if not is_application_module(name, path):
        return False
    setting = os.environ.get(_HINTS_ENVIRONMENT, "").strip()
    if setting == "hints":
        return True
    if setting not in ("", "contracts"):
        raise ValueError(_HINTS_ENVIRONMENT + " is hints or contracts, not " + setting)
    return setting == "" and is_installed_module(path)


def keeps_program_annotations(name: str, path: str) -> bool:
    return program_reads_annotations() and is_application_module(name, path)


def a_module_reads_another(src_paths, module_names) -> bool:
    """Whether an application module that mentions no reader is in a program
    with one that does. ``help()`` also shows how the classes are made."""
    if "pydoc" in module_names:
        return True
    found = False
    silent = False
    for index in range(len(src_paths)):
        if not is_application_module(module_names[index], src_paths[index]):
            continue
        with open(src_paths[index], "r", encoding="utf-8") as stream:
            source = stream.read()
        if reads_annotations(source):
            found = True
        else:
            silent = True
    return found and silent
