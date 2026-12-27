"""Read how the runtime takes a value from an entry of a dict that it noted.

``python -m pcc.proof.extract_dict_place`` reads ``pcc_dict_value_at_place``
and its caller ``py_module_attr_get_site``, and prints
``pcc/proof/dict_place_source.py``. A test repeats this.

This translator is trusted. It knows each statement by its text and refuses
any other. The entries of a dict are a list, and an entry past its end is
what the test of ``place`` refuses. A key is an object, so two keys can have
the same text and differ; ``pcc_gc_retain_alone`` only counts.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import RUNTIME, Unsupported

DICTS, MODULES = FILES = ("py_dict.py", "py_module_attrs_runtime.py")

BOUND = "if place < 0 or place >= load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET):\n    return null()"
ENTRY = "entry = ptr_add(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), place * DICTENTRY_SIZE)"
SAME_KEY = "if ptr_eq(load_ptr(entry, DICTENTRY_KEY_OFFSET), key) == 0:\n    return null()"
VALUE = "value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)"
COUNTED = "if ptr_is_null(value) != 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):\n    return null()"
AFTER = "return value"
#: A read site takes the noted value, or looks for the key as before.
SITE = """
attrs = int_to_ptr(attrs_bits)
key = load_ptr(site, _SITE_KEY * C_POINTER_SIZE)
if pcc_gc_counts_alone() == 0:
    return py_dict_get(attrs, key)
place: int = load_i64(site, _SITE_PLACE * C_POINTER_SIZE)
if place > 0:
    value = pcc_dict_value_at_place(attrs, key, place - 1)
    if not ptr_is_null(value):
        return value
value = py_dict_get(attrs, key)
if place >= 0 and (not ptr_is_null(value)):
    place = pcc_dict_place_of_name(attrs, key)
    store_i64(site, _SITE_PLACE * C_POINTER_SIZE, -1 if place < 0 else place + 1)
return value
"""


def function_of(root, name, title):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        for node in ast.parse(handle.read(), name).body:
            if isinstance(node, ast.FunctionDef) and node.name == title:
                return node
    raise Unsupported(title)


def lines(body):
    return [ast.unparse(line) for line in body if not (isinstance(line, ast.Expr) and isinstance(line.value, ast.Constant))]


def translate(root=RUNTIME):
    body = lines(function_of(root, DICTS, "pcc_dict_value_at_place").body)
    if body[:2] != [BOUND, ENTRY] or [line for line in body[2:] if line != SAME_KEY] != [VALUE, COUNTED, AFTER]:
        raise Unsupported("pcc_dict_value_at_place")
    site = function_of(root, MODULES, "py_module_attr_get_site")
    if not any(isinstance(line, ast.If) and ast.unparse(line.test) == "attrs_bits != 0" and "\n".join(lines(line.body)) == SITE.strip() for line in site.body):
        raise Unsupported("py_module_attr_get_site")
    return HEADER.replace("ANSWER", "entry.value if entry.key == key else 0" if body.count(SAME_KEY) == 1 else "entry.value")


HEADER = '''"""How the runtime takes a value from an entry of a dict that it noted.

Written by ``python -m pcc.proof.extract_dict_place``. Do not edit: change the
runtime and write it again. Keys and values are objects; 0 is no object.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Data, Nat


class Entry(Data):
    pass


@dataclass(frozen=True)
class Put(Entry):
    key: Nat
    value: Nat


def at_place(entries: list[Entry], key: Nat, place: Nat) -> Nat:
    """``pcc_dict_value_at_place``."""
    match entries:
        case []:
            return 0
        case [entry, *rest]:
            match place:
                case 0:
                    return ANSWER
                case _:
                    return at_place(rest, key, place - 1)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
