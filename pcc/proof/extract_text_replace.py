"""Read how ``str.replace`` finds and writes.

``python -m pcc.proof.extract_text_replace`` reads ``_byte_find`` and
``_py_str_replace_impl`` of ``pcc/runtime/py/py_str_accessors.py`` and prints
``pcc/proof/text_replace_source.py``. A test repeats this.

This translator is trusted. Both functions must have the statements below. A
search from ``read`` has ``s_len - read - old_len + 1`` starts, none if that is
negative: ``monus(size, w)`` for the ``size`` bytes that are left and an
``old`` of ``w + 1`` bytes.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

SOURCE = "py_str_accessors.py"
FIND = """
if need_len == 0:
    return 0
if need_len > hay_len:
    return -1
last: int = hay_len - need_len
first_need: int = load_i8(need, 0) & 0xFF
i: int = 0
while i <= last:
    found = _memchr(ptr_add(hay, i), first_need, last - i + 1)
    if ptr_is_null(found) != 0:
        return -1
    i = ptr_to_int(found) - ptr_to_int(hay)
    if need_len == 1 or _bytes_eq(ptr_add(found, 1), ptr_add(need, 1), need_len - 1) != 0:
        return i
    i = i + 1
return -1
"""
REPLACE = """
data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)
old_data = ptr_add(old, PYSTROBJECT_DATA_OFFSET)
new_data = ptr_add(new_value, PYSTROBJECT_DATA_OFFSET)
s_len: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
old_len: int = load_i64(old, PYSTROBJECT_BYTE_LEN_OFFSET)
new_len: int = load_i64(new_value, PYSTROBJECT_BYTE_LEN_OFFSET)

if maxreplace == 0:
    return py_str_unchanged(s)
if old_len == 0:
    return _py_str_interleave(data, s_len, new_data, new_len, maxreplace)
first: int = _byte_find(data, s_len, old_data, old_len)
if first < 0:
    return py_str_unchanged(s)
matches: int = 1
read: int = first + old_len
found: int = 0
while found >= 0 and matches != maxreplace:
    found = _byte_find(ptr_add(data, read), s_len - read, old_data, old_len)
    if found >= 0:
        matches = matches + 1
        read = read + found + old_len

total: int = s_len + ((new_len - old_len) * matches)
if total < 0:
    return null()
out = _str_alloc(total)
if ptr_is_null(out) != 0:
    return null()
dst = ptr_add(out, PYSTROBJECT_DATA_OFFSET)
read = 0
write: int = 0
found = first
while matches > 0:
    memmove(ptr_add(dst, write), ptr_add(data, read), found)
    memmove(ptr_add(dst, write + found), new_data, new_len)
    write = write + found + new_len
    read = read + found + old_len
    matches = matches - 1
    if matches > 0:
        found = _byte_find(ptr_add(data, read), s_len - read, old_data, old_len)
memmove(ptr_add(dst, write), ptr_add(data, read), s_len - read)
return out
"""


def normal(text):
    return [ast.unparse(node) for node in ast.parse(text).body]


def translate(root=RUNTIME):
    functions = functions_of(root, SOURCE)
    if [ast.unparse(node) for node in statements(functions["_byte_find"])] != normal(FIND):
        raise Unsupported("_byte_find")
    replace = [ast.unparse(node) for node in statements(functions["_py_str_replace_impl"])]
    wanted = normal(REPLACE)
    if replace[-len(wanted):] != wanted:
        raise Unsupported("_py_str_replace_impl")
    return TEXT


TEXT = '''"""How ``str.replace`` finds the places of ``old`` and writes the pieces between them.

Written by ``python -m pcc.proof.extract_text_replace``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.lists import append
from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Fn, Nat, suc


def first(hit: Fn[Nat, Bool], at: Nat, places: Nat) -> Nat:
    """How far from ``at`` the first of ``places`` starts stands that ``hit`` is true of; ``places`` for none."""
    match places:
        case 0:
            return 0
        case _:
            return 0 if hit(at) else suc(first(hit, at + 1, places - 1))


def seek(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], rounds: Nat, at: Nat, places: Nat) -> Nat:
    """``_byte_find``: memchr goes to the next first letter, memcmp asks for the rest."""
    match rounds:
        case 0:
            return places
        case _:
            if first(letter, at, places) < places:
                if rest(at + first(letter, at, places)):
                    return first(letter, at, places)
                return suc(first(letter, at, places)) + seek(letter, rest, rounds - 1, suc(at + first(letter, at, places)), monus(places, suc(first(letter, at, places))))
            return places


def copy(text: Fn[Nat, Nat], at: Nat, size: Nat) -> list[Nat]:
    """memmove of ``size`` bytes from ``at``."""
    match size:
        case 0:
            return []
        case _:
            return [text(at), *copy(text, at + 1, size - 1)]


def pieces(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> list[Nat]:
    """The second loop with ``left`` matches to write; ``old`` has ``w + 1`` bytes."""
    match left:
        case 0:
            return copy(text, at, size)
        case _:
            if first(hit, at, monus(size, w)) < monus(size, w):
                return append(copy(text, at, first(hit, at, monus(size, w))), append(new, pieces(
                    text, new, hit, w, left - 1, at + first(hit, at, monus(size, w)) + suc(w), monus(size, first(hit, at, monus(size, w)) + suc(w)))))
            return copy(text, at, size)


def count(hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> Nat:
    """The first loop with a limit of ``left``."""
    match left:
        case 0:
            return 0
        case _:
            if first(hit, at, monus(size, w)) < monus(size, w):
                return suc(count(hit, w, left - 1, at + first(hit, at, monus(size, w)) + suc(w), monus(size, first(hit, at, monus(size, w)) + suc(w))))
            return 0
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
