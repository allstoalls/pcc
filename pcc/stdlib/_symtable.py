"""The compiler's symbol tables for :mod:`symtable`: CPython's ``_symtable``."""

import os
import sys

import _pcc_symbols
from _ast_parser import future_flags, parse_source, placed_error

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# Like C code, only the recursive function counts toward the recursion limit.
__pcc_recursion_counts__ = ("_entry",)

DEF_GLOBAL = 1
DEF_LOCAL = 2
DEF_PARAM = 4
DEF_NONLOCAL = 8
USE = 16
DEF_FREE_CLASS = 64
DEF_IMPORT = 128
DEF_ANNOT = 256
DEF_COMP_ITER = 512
DEF_TYPE_PARAM = 1024
DEF_COMP_CELL = 2048
DEF_BOUND = DEF_LOCAL | DEF_PARAM | DEF_IMPORT

SCOPE_OFF = 12
SCOPE_MASK = 15
LOCAL = 1
GLOBAL_EXPLICIT = 2
GLOBAL_IMPLICIT = 3
FREE = 4
CELL = 5

TYPE_FUNCTION = 0
TYPE_CLASS = 1
TYPE_MODULE = 2
TYPE_ANNOTATION = 3
TYPE_TYPE_ALIAS = 4
TYPE_TYPE_PARAMETERS = 5
TYPE_TYPE_VARIABLE = 6

_TYPES = {
    "function": TYPE_FUNCTION, "class": TYPE_CLASS, "module": TYPE_MODULE, "annotation": TYPE_ANNOTATION,
    "alias": TYPE_TYPE_ALIAS, "parameters": TYPE_TYPE_PARAMETERS, "variable": TYPE_TYPE_VARIABLE,
}


class _Entry:
    """A block: ``symbols`` has the flags and the scope of each name."""

    def __init__(self, name, line):
        self.id = id(self)
        self.name = name
        self.lineno = line
        self.symbols = {}
        self.varnames = []
        self.children = []
        self.nested = 0
        self.type = TYPE_MODULE

    def __repr__(self):
        return "<symtable entry " + self.name + "(" + str(self.id) + "), line " + str(self.lineno) + ">"


_Entry.__name__ = _Entry.__qualname__ = "symtable entry"


def _entry(block):
    if block.parent is None:
        found = _Entry("top", 0)
    else:
        found = _Entry(block.name, block.place.lineno)
        found.nested = int(block.nested)
        found.type = _TYPES[block.kind]
    for name in block.symbols:
        found.symbols[name] = block.symbols[name] | block.names[name] << SCOPE_OFF
    found.varnames = list(block.parameters)
    for child in block.children:
        found.children.append(_entry(child))
    return found


def _described(value):
    return "None" if value is None else type(value).__name__


def symtable(source, filename, startstr, /, *, module=None):
    """Return symbol and scope dictionaries used internally by compiler."""
    if isinstance(filename, (bytes, str)):
        filename = os.fsdecode(filename)
    elif isinstance(filename, (bytearray, memoryview)):
        filename = os.fsdecode(bytes(filename))
    else:
        filename = os.fsdecode(os.fspath(filename))
    if not isinstance(startstr, str):
        raise TypeError("symtable() argument 3 must be str, not " + _described(startstr))
    if module is not None and not isinstance(module, str):
        raise TypeError("symtable() argument 'module' must be str or None, not " + _described(module))
    if startstr not in ("exec", "eval", "single"):
        raise ValueError("symtable() arg 3 must be 'exec' or 'eval' or 'single'")
    if isinstance(source, (bytes, bytearray, memoryview)):
        source = bytes(source)
    elif not isinstance(source, str):
        raise TypeError("symtable() arg 1 must be a string or bytes object")

    def fail(message, node):
        raise placed_error(message, filename, node)

    def ignore(message, node):
        pass

    tree = parse_source(source, filename, startstr, 0, module)
    flags, last_future = future_flags(tree, filename)
    blocks = _pcc_symbols.build(tree, fail, ignore, flags, last_future, sys.flags.optimize)
    return _entry(blocks[id(tree)])
