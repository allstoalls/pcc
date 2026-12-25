"""Whether a program reads its functions' annotations at run time.

A module that mentions a reader keeps the annotations of its own functions
(py_parse.reads_annotations). The reader can be in another module: a framework
that calls ``inspect.signature`` on the functions it is given, or ``help()``.
Then every module of the application keeps its own. pcc's library and pcc
itself decide by their own text: their functions are not what an application
inspects. The workers of a compilation find the answer in their environment.
"""

from __future__ import annotations

import os

from pcc.frontends.python.py_parse import reads_annotations

_ENVIRONMENT = "PCC_PROGRAM_READS_ANNOTATIONS"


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


# A module that assigns this name keeps its enum classes classes of ``enum``,
# whether or not the program reads annotations. Every module of pcc's library
# whose enums intenum_classes would expand has it: the module is compiled once
# for all programs.
ENUM_CLASSES_MARKER = "__pcc_enum_classes__"


def is_application_module(name: str, path: str) -> bool:
    if name == "pcc" or name.startswith("pcc."):
        return False
    return "/pcc/stdlib/" not in os.path.abspath(path).replace("\\", "/")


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
