"""Which programs need the import system, and the interpreter of source files.

A compiled program imports its linked modules without either. A module of the
program's own asks for the import system (``_imp`` and importlib's two core
modules) when it names something that only the import system makes, and for
the interpreter (``_pcc_eval``) when it may run a source file that the program
does not have: with a loader, by a module name made at run time, or by an
import that finds nothing at compile time after a change of ``sys.path``.

This module reads the text of the program's own modules; the imports of
library modules are in the tables of pipeline_dependency_closure.py.
"""

from __future__ import annotations

# What a module object, or a module's globals, gets from the import system.
_MODULE_ATTRIBUTES = ("__spec__", "__loader__")

# Names of what runs or compiles the source of a file.
_SOURCE_RUNNERS = (
    "FileFinder", "PathFinder", "SourceFileLoader", "exec_module", "get_code", "load_module", "run_module",
    "run_path", "source_to_code", "spec_from_file_location", "walk_packages",
)

# What a program that puts a zip file on sys.path writes somewhere.
_ZIP_FILES = ("zipapp", "zipfile", "zipimport", ".egg", ".pyz", ".whl", ".zip")

# Functions of importlib that import a module when they run.
_LAZY_IMPORTS = (("LazyLoader", "threading"), ("decode_source", "tokenize"), ("get_source", "tokenize"))

_SYS_PATH_CHANGES = (
    "sys.path.insert(", "sys.path.append(", "sys.path.extend(", "sys.path[", "sys.path +=", "sys.path =",
)


def _word_character(ch):
    return ch.isalnum() or ch == "_"


def _has_word(source, word):
    at = source.find(word)
    while at >= 0:
        end = at + len(word)
        if not (at > 0 and _word_character(source[at - 1])) and not (
                end < len(source) and _word_character(source[end])):
            return True
        at = source.find(word, end)
    return False


def _imports_computed_name(source):
    """Whether ``import_module`` is called with a name that is no literal, or
    used without a call."""
    at = source.find("import_module")
    while at >= 0:
        end = at + len("import_module")
        if not (at > 0 and _word_character(source[at - 1])) and source[end:end + 1] == "(":
            argument = source[end + 1:end + 200].lstrip()
            if argument[:1] not in ("'", '"'):
                return True
            quote = argument[:1]
            closing = argument.find(quote, 1)
            # "package." + name
            if argument[closing + 1:].lstrip()[:1] not in (")", ","):
                return True
        at = source.find("import_module", end)
    return False


def changes_sys_path(source):
    for change in _SYS_PATH_CHANGES:
        if change in source:
            return True
    return False


def looked_up_names(source):
    """The module names that ``find_spec`` is called with. A library module
    that the program does not import is found when it is linked."""
    names = []
    at = source.find("find_spec(")
    while at >= 0:
        at += len("find_spec(")
        argument = source[at:at + 200].lstrip()
        quote = argument[:1]
        if quote in ("'", '"'):
            closing = argument.find(quote, 1)
            if closing > 1 and argument[1] != ".":
                names.append(argument[1:closing])
        at = source.find("find_spec(", at)
    return names


def namespace_packages(modules):
    """The packages that only the modules below them show."""
    found = set()
    for name in modules:
        package = name.rpartition(".")[0]
        while package and package not in modules and package not in found:
            found.add(package)
            package = package.rpartition(".")[0]
    return found


def binds_namespace_package(source, packages, modules):
    """Whether an import of this source gives the module of one of these
    packages a name. ``from a import b`` of a module ``a.b`` gives ``b`` one."""
    package = None  # of a from-import whose names go on in the next line
    for line in source.splitlines():
        line = line.split("#", 1)[0].strip()
        if package is not None:
            names = line
        elif line.startswith("import "):
            for part in line[len("import "):].split(";", 1)[0].split(","):
                words = part.split()
                if words and (words[0] if "as" in words else words[0].split(".", 1)[0]) in packages:
                    return True
            continue
        elif line.startswith("from ") and " import " in line:
            package, _, names = line[len("from "):].partition(" import ")
            package = package.strip()
        else:
            continue
        for name in names.split(";", 1)[0].strip("() ").split(","):
            words = name.split()
            if words and (package + "." + words[0] in packages
                          or package in packages and package + "." + words[0] not in modules):
                return True
        if ")" in names or "(" not in names and names is not line:
            package = None
    return False


def _names_zip_files(source):
    for name in _ZIP_FILES:
        if name in source:
            return True
    return False


def linked_import_modules(source):
    """The modules that the text of one of the program's own modules asks for."""
    found = []
    for name in _MODULE_ATTRIBUTES:
        if _has_word(source, name):
            found.append("_imp")
            break
    if "importlib" in source or "runpy" in source or "pkgutil" in source or "zipimport" in source:
        if _imports_computed_name(source):
            found.append("_pcc_eval")
        else:
            for name in _SOURCE_RUNNERS:
                if _has_word(source, name):
                    found.append("_pcc_eval")
                    break
        for name, module in _LAZY_IMPORTS:
            if _has_word(source, name):
                found.append(module)
        if _names_zip_files(source):
            found.append("zipimport")
            if "importlib.metadata" in source:
                found.append("zipfile")
    return found


def linked_path_modules(source):
    """The same for a module that changes ``sys.path`` and imports what is
    not there at compile time."""
    found = ["_imp", "_pcc_eval"]
    if _names_zip_files(source):
        found.append("zipimport")
    return found
