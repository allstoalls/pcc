"""Read how ``str.strip`` asks whether a character is one of those to strip.

``python -m pcc.proof.extract_strip_members`` reads ``_ascii_members`` and
``_strip_characters`` of ``pcc/runtime/py/py_str_accessors.py`` and prints
``pcc/proof/strip_members_source.py``. A test repeats this.

This translator is trusted. The table is the function from a place to its
byte, which ``memset`` makes zero. Characters that are not ASCII are compared
whole; ``tests/python/test_str_strip_characters.py`` runs that part.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py", "py_str_accessors.py")
MEMBERS = '''
memset(table, 0, 128)
wide: int = 0
index: int = 0
while index < count:
    byte: int = load_i8(chars_data, index) & 0xFF
    if byte < 128:
        store_i8(table, byte, 1)
    else:
        wide = wide + 1
    index = index + 1
return wide
'''
ASK = "width = load_i8(table, byte)"
#: Statements of ``_strip_characters`` that have to be there so often.
WANTED = {
    "table = stack_alloc(128)": 1,
    "wide: int = _ascii_members(chars_data, count, table)": 1,
    "byte: int = load_i8(data, lo) & 0xFF": 1,
    "byte = load_i8(data, hi - 1) & 0xFF": 1,
    ASK: 2,
}


def translate(source=SOURCE):
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), os.path.basename(source))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in ("_ascii_members", "_strip_characters")}
    if [ast.unparse(node) for node in functions["_ascii_members"].body[1:]] != [ast.unparse(node) for node in ast.parse(MEMBERS).body]:
        raise Unsupported("_ascii_members")
    there = [ast.unparse(node) for node in ast.walk(functions["_strip_characters"]) if isinstance(node, ast.stmt)]
    for statement, count in WANTED.items():
        if there.count(ast.unparse(ast.parse(statement))) != count:
            raise Unsupported(statement)
    asks = [ast.unparse(node.test) for node in ast.walk(functions["_strip_characters"])
            if isinstance(node, ast.If) and ast.unparse(node.body[0]) == ast.unparse(ast.parse(ASK))]
    if asks != ["byte < 128", "byte < 128"]:
        raise Unsupported("the table is asked about ASCII only")
    if sum(ast.unparse(node).count("table") for node in functions["_strip_characters"].body) != 4:
        raise Unsupported("nothing else writes the table")
    return TEXT


TEXT = '''"""The table of the ASCII characters to strip, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_strip_members``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Fn, Nat


def put(table: Fn[Nat, Nat], byte: Nat) -> Fn[Nat, Nat]:
    return lambda place: 1 if place == byte else table(place)


def members(table: Fn[Nat, Nat], text: list[Nat]) -> Fn[Nat, Nat]:
    match text:
        case []:
            return table
        case [byte, *rest]:
            return members(put(table, byte) if byte < 128 else table, rest)


def nothing(place: Nat) -> Nat:
    return 0


def taken(text: list[Nat], byte: Nat) -> Nat:
    """How many bytes a side of ``strip`` takes for a byte below 128."""
    return members(nothing, text)(byte)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
