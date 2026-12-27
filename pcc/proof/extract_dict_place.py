"""Bind a dictionary entry lookup and both module read-site ABIs to their source.

``python -m pcc.proof.extract_dict_place`` prints ``pcc/proof/dict_place_source.py``.
The dictionary theorem assumes a valid table with distinct keys by text and
a pinned, stable key. A successful retain only changes the reference count.
The ABI and the order of the tests are checked here, outside the theorem.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_allocator_layout import validate_layout
from pcc.proof.extract_root_transfer import normalized
from pcc.proof.ways import RUNTIME, Unsupported

DICTS, MODULES = FILES = ("py_dict.py", "py_module_attrs_runtime.py")

# The key check must precede both reading the value and counting it.
LOOKUP = """
pcc_gc_retain_alone = extern("pcc_gc_retain_alone", (c_ptr,), c_int64)

@c_abi_export("pcc_dict_value_at_place")
def pcc_dict_value_at_place(d, key, place: int):
    if place < 0 or place >= load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET):
        return null()
    entry = ptr_add(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), place * DICTENTRY_SIZE)
    if ptr_eq(load_ptr(entry, DICTENTRY_KEY_OFFSET), key) == 0:
        return null()
    value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)
    if ptr_is_null(value) != 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):
        return null()
    return value
"""

SITES = """
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
pcc_dict_place_of_name = extern("pcc_dict_place_of_name", (c_ptr, c_ptr), c_int64)
pcc_dict_value_at_place = extern("pcc_dict_value_at_place", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)

@c_abi_export("py_module_attr_get_site")
def py_module_attr_get_site(site, module_name, attr_name):
    attrs_bits: int = atomic_load_i64(site, _SITE_ATTRS * C_POINTER_SIZE, "acquire")
    if attrs_bits != 0:
        return py_dict_get(int_to_ptr(attrs_bits), load_ptr(site, _SITE_KEY * C_POINTER_SIZE))
    return _resolve_module_attr_site(site, module_name, attr_name)


@c_abi_export("py_module_attr_get_site_indexed")
def py_module_attr_get_site_indexed(site, module_name, attr_name):
    if pcc_gc_counts_alone() != 0:
        place: int = load_i64(site, _SITE_PLACE * C_POINTER_SIZE)
        if place > 0:
            value = pcc_dict_value_at_place(
                load_ptr(site, _SITE_ATTRS * C_POINTER_SIZE), load_ptr(site, _SITE_KEY * C_POINTER_SIZE), place - 1,
            )
            if not ptr_is_null(value):
                return value
    return _module_attr_of_site(site, module_name, attr_name)


def _module_attr_of_site(site, module_name, attr_name):
    attrs_bits: int = atomic_load_i64(site, _SITE_ATTRS * C_POINTER_SIZE, "acquire")
    if attrs_bits != 0:
        attrs = int_to_ptr(attrs_bits)
        key = load_ptr(site, _SITE_KEY * C_POINTER_SIZE)
        value = py_dict_get(attrs, key)
        if pcc_gc_counts_alone() != 0 and not ptr_is_null(value):
            place: int = load_i64(site, _SITE_PLACE * C_POINTER_SIZE)
            if place >= 0:
                place = pcc_dict_place_of_name(attrs, key)
                store_i64(site, _SITE_PLACE * C_POINTER_SIZE, -1 if place < 0 else place + 1)
        return value
    return _resolve_module_attr_site(site, module_name, attr_name)


def _resolve_module_attr_site(site, module_name, attr_name):
    if ptr_is_null(attr_name):
        return null()
    attrs = _module_find(module_name)
    if ptr_is_null(attrs):
        return null()
    cached = _cached_name_key(attr_name)
    if ptr_is_null(cached):
        return py_module_attr_get(module_name, attr_name)
    store_ptr(site, _SITE_KEY * C_POINTER_SIZE, cached)
    atomic_store_i64(site, _SITE_ATTRS * C_POINTER_SIZE, ptr_to_int(attrs), "release")
    return py_dict_get(attrs, cached)
"""


def check(path, source, operations, offsets, layout):
    tree = ast.parse(path.read_text("utf-8"), str(path))
    bindings = {
        **{name: ("pcc.unsafe", name) for name in operations},
        **{name: ("pcc.runtime.py.py_abi_constants", name) for name in offsets},
        **{name: ("pcc.extern", name) for name in ("extern", "c_abi_export", "c_ptr", "c_int64")},
    }
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for expected in ast.parse(source).body:
        if isinstance(expected, ast.FunctionDef):
            name = expected.name
            bindings[name] = ("function", name)
            actual = functions.get(name)
            if actual is None:
                raise Unsupported(name)
            if ast.get_docstring(actual) is not None:
                actual.body = actual.body[1:]
            if normalized(actual) != normalized(expected):
                raise Unsupported(name)
        else:
            name = expected.targets[0].id
            bindings[name] = ("other", name)
            if not any(normalized(n) == normalized(expected) for n in tree.body if isinstance(n, ast.Assign)):
                raise Unsupported(name)
    try:
        validate_layout(tree, bindings, layout)
    except ValueError as exc:
        raise Unsupported(f"{path.name}: {exc}") from exc


def translate(root=RUNTIME):
    check(Path(root) / DICTS, LOOKUP,
          ("load_ptr", "load_i64", "ptr_add", "ptr_eq", "ptr_is_null", "is_tagged_int", "null"),
          ("PYDICTOBJECT_ENTRIES_USED_OFFSET", "PYDICTOBJECT_ENTRIES_OFFSET",
           "DICTENTRY_SIZE", "DICTENTRY_KEY_OFFSET", "DICTENTRY_VALUE_OFFSET"), {})
    check(Path(root) / MODULES, SITES,
          ("load_ptr", "load_i64", "store_ptr", "store_i64", "atomic_load_i64",
           "atomic_store_i64", "int_to_ptr", "ptr_to_int", "ptr_is_null", "null"),
          ("C_POINTER_SIZE",), {"_SITE_ATTRS": 0, "_SITE_KEY": 1, "_SITE_PLACE": 2})
    return HEADER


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
                    return entry.value if entry.key == key else 0
                case _:
                    return at_place(rest, key, place - 1)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
