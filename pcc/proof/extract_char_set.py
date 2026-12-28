"""Read how the runtime fills the set of a string's ASCII characters.

``python -m pcc.proof.extract_char_set`` reads ``_fill_char_set`` and the place
in ``py_str_contains_codepoint`` that asks the set, both of
``pcc/runtime/py/py_str_accessors.py``, and prints
``pcc/proof/char_set_source.py``. A test repeats this.

This translator is trusted. It checks that both are the ones below, word for
word. The bytes after the first word of an entry are a function to it, and the
bytes of the string a list of numbers under 256.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "runtime/py/py_str_accessors.py"
FILLS = """
memset(entry, 0, _CHAR_SET_BYTES)
i: int = 0
while i < n:
    b: int = load_i8(data, i) & 255
    if b < 128:
        store_i8(entry, 8 + b, 1)
    i = i + 1
store_ptr(entry, 0, t)
"""
ASKS = """
if n > 16 and n <= _CHAR_SET_LONGEST and (pcc_gc_counts_alone() != 0) and (load_i32(t, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL != 0):
    entry = ptr_add(global_addr('pcc_str_char_sets'), (ptr_to_int(t) >> 4 & _CHAR_SETS - 1) * _CHAR_SET_BYTES)
    if ptr_eq(load_ptr(entry, 0), t) == 0:
        _fill_char_set(entry, t, data, n)
    return load_i8(entry, 8 + cp)
"""


class Unsupported(ValueError):
    pass


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    if [ast.unparse(node) for node in functions["_fill_char_set"].body] != [ast.unparse(node) for node in ast.parse(FILLS).body]:
        raise Unsupported("_fill_char_set")
    asks, = [ast.unparse(node) for node in ast.parse(ASKS).body]
    places = [node for node in ast.walk(functions["py_str_contains_codepoint"]) if isinstance(node, ast.If) and ast.unparse(node.test) == "cp < 128"]
    if len(places) != 1 or ast.unparse(places[0].body[0]) != asks:
        raise Unsupported("py_str_contains_codepoint")
    numbers = {ast.unparse(node.targets[0]): ast.literal_eval(node.value) for node in tree.body
               if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]).startswith("_CHAR_SET")}
    sizes = [ast.literal_eval(node.value.args[1]) for node in tree.body if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
             and ast.unparse(node.value).startswith("define_global_null_ptr_array('pcc_str_char_sets'")]
    if numbers["_CHAR_SET_BYTES"] != 8 + 128 or sizes != [numbers["_CHAR_SETS"] * numbers["_CHAR_SET_BYTES"] // 8]:
        raise Unsupported("the sets do not fit their place")
    if numbers["_CHAR_SETS"] & numbers["_CHAR_SETS"] - 1:
        raise Unsupported("_CHAR_SETS")
    return TEXT


TEXT = '''"""The set of a string's ASCII characters, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_char_set``. Do not edit: change
``py_str_accessors.py`` and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def cleared(place: Nat) -> Bool:
    """The bytes of an entry after ``memset``."""
    return False


def marked(bits: Fn[Nat, Bool], byte: Nat) -> Fn[Nat, Bool]:
    return (lambda place: True if place == byte else bits(place)) if byte < 128 else bits


def filled(text: list[Nat], bits: Fn[Nat, Bool]) -> Fn[Nat, Bool]:
    """``_fill_char_set`` from one byte of the string on."""
    match text:
        case []:
            return bits
        case [byte, *rest]:
            return filled(rest, marked(bits, byte))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
