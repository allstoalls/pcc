"""The library's source files, named by the program that links the library.

A module tells its functions, tracebacks and ``__file__`` where its source is.
For a module of pcc's own library that is a place in the installation, so an
object with the path in it fits one installation only. The objects of library
modules therefore refer to two symbols for each file, and the program's entry
module, which is compiled for every program anyway, defines them with the paths
of the installation at hand. One object of a library module then serves every
program on every machine with the same compiler and target.
"""

from __future__ import annotations

import os

from pcc.ir.compat import ir
from pcc.frontends.python.pipeline_dependency_closure import (
    _native_stdlib_root_for_path, _pcc_package_dir_candidates,
)
from pcc.frontends.python.symbol_names import module_symbol_suffix

_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)

# Stands for the library's directory where only a name is wanted: in the keys
# of kept objects and in debug information.
LIBRARY = "<pcc>"

# How the symbols of the files begin, and what the entry defines beside them.
SYMBOL = "pcc_library_file_"
PROGRAM_SYMBOL = "pcc_program_library_files"


def library_root(path: str) -> str:
    """The library directory that holds the file, else ""."""
    if not path:
        return ""
    return _native_stdlib_root_for_path(path) or ""


def library_source(path: str) -> str:
    """``<pcc>/json/decoder.py`` for a file of pcc's library, else ""."""
    root = library_root(path)
    if not root:
        return ""
    return LIBRARY + "/" + os.path.relpath(os.path.abspath(path), root).replace(os.sep, "/")


def library_path(name: str) -> str:
    """The file of this installation for a ``library_source``; any other name
    is a path already."""
    if not name.startswith(LIBRARY + "/"):
        return name
    for package in _pcc_package_dir_candidates():
        return os.path.join(package, "stdlib", *name[len(LIBRARY) + 1:].split("/"))
    return name


def linked_library_files(src_paths, module_names, module_name: str, entry_module: str) -> list:
    """The ``(module, path)`` rows whose symbols this module uses or, as the
    program's entry, defines."""
    rows = []
    for source, name in zip(src_paths, module_names):
        name = str(name)
        if name == entry_module or (module_name != entry_module and name != module_name):
            continue
        path = os.path.abspath(str(source))
        if library_source(path):
            rows.append((name, path))
    return rows


def _external(host, name: str, kind):
    known = host.module.globals.get(name)
    if known is None:
        known = ir.GlobalVariable(host.module, kind, name=name)
        known.linkage = "external"
    return known


def _string_type(size: int):
    return ir.LiteralStructType([_I64, _I32, _I32, _I64, _I64, _I64, ir.ArrayType(_I8, size)])


def _define(host, name: str, text: str) -> None:
    """The C string NAME and the str object NAME_object with this text."""
    data = host._utf8_byte_values(text)
    body = data + [0]
    body_type = ir.ArrayType(_I8, len(body))
    chars = ir.GlobalVariable(host.module, body_type, name=name)
    chars.global_constant = True
    chars.initializer = ir.Constant(body_type, body)
    # The layout of L1CodeGen._emit_str_literal.
    kind = _string_type(len(body))
    value = ir.GlobalVariable(host.module, kind, name=name + "_object")
    value.initializer = ir.Constant(kind, [
        ir.Constant(_I64, 1), ir.Constant(_I32, 4), ir.Constant(_I32, 1),
        ir.Constant(_I64, len(data)), ir.Constant(_I64, -1), ir.Constant(_I64, -1),
        ir.Constant(body_type, body),
    ])


def is_library_object(data: bytes) -> bool:
    """Whether an object is that of a library module. The program's entry has
    the same symbols, and PROGRAM_SYMBOL."""
    return SYMBOL.encode("ascii") in data and PROGRAM_SYMBOL.encode("ascii") not in data


def is_program_entry(data: bytes) -> bool:
    return PROGRAM_SYMBOL.encode("ascii") in data


def bind_library_files(host) -> None:
    """Before a module is lowered: define the names, or have its file's path
    refer to them."""
    if host._linked_library_files and not host._skip_program_main:
        _define(host, PROGRAM_SYMBOL, "")
    for module_name, path in host._linked_library_files:
        symbol = SYMBOL + module_symbol_suffix(module_name)
        folder = ""
        if os.path.basename(path) == "__init__.py":
            folder = os.path.dirname(path)
        if not host._skip_program_main:
            _define(host, symbol, path)
            if folder:
                _define(host, symbol + "_folder", folder)
            continue
        host._cstr_pool[path] = _external(host, symbol, ir.ArrayType(_I8, 1))
        host._str_obj_pool[path] = _external(host, symbol + "_object", _string_type(1))
        if folder:
            host._str_obj_pool[folder] = _external(host, symbol + "_folder_object", _string_type(1))
