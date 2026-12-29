"""Bind weak metadata stores to actual collector slot classification."""
import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract
from pcc.proof.extract_early_weakref import translate as early
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
SLOT_HASHES = {
    "pcc_gc_visit_object_slots_slice": "35c78f6176c56301a2b662ea12d01184d478e322befd988a7bea96ef820d6296",
    "pcc_gc_visit_object_slots": "876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7",
    "_visit_slot": "ecd6ae9f3e1ca9c43538230dbed142514662fb84a9a01e11cc1467e45aee87bc",
    "_visit_weakref_slots": "2b0090d113f9c1440d7122cb523aaa5acbae2edf843c07d31378d0130982f2a6",
}
MARK_HASHES = {
    "pcc_gc_backend0_subtract_slot": "e5f020e46552fbd2ef51e6c0cbd5e73d5cd25ce40fee3140a8fe5dd924695ee7",
    "pcc_gc_backend0_mark_slot": "cae6ea4830ff70b36b10b05baeea0047805406667d7d2be8eb99cf253319a840",
    "pcc_gc_backend0_visit_subtract": "902cdb6f3157e3f18489e9e86b7aec4d5cd6f778192d453d4eb2271cab506302",
}


def checked(tree, hashes):
    validate_bindings(tree, {n: ("function", n) for n in hashes})
    for name, wanted in hashes.items():
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != wanted:
            raise ValueError("unsupported weak metadata source: " + name)


def translate(weak=ROOT / "py_weakref.py", collector=ROOT / "freestanding_gc_backend0_collector.py",
              slots=ROOT / "freestanding_gc_object_slots.py", marker=ROOT / "freestanding_gc_backend0_slots.py"):
    early(weak, collector)
    body = ast.parse(Path(weak).read_text())
    checked(body, {"_unlink_raw": "8b362057a713259ee2724c9a838b894ad30e830560c264c67bbf5421580ad1e7"})
    slot_tree = ast.parse(Path(slots).read_text())
    mark_tree = ast.parse(Path(marker).read_text())
    checked(slot_tree, SLOT_HASHES)
    checked(mark_tree, MARK_HASHES)
    validate_bindings(slot_tree, {
        **{n: ("pcc.unsafe", n) for n in ("abi_constant", "load_i32", "load_i64", "load_ptr",
                                         "ptr_add", "ptr_is_null", "is_tagged_int", "call_void_ptr_i64_ptr")},
        "i64": ("pcc", "i64"),
        "c_abi_export": ("pcc.extern", "c_abi_export"),
    })
    validate_bindings(mark_tree, {
        **{n: ("pcc.unsafe", n) for n in ("load_i32", "load_i64", "load_ptr",
                                         "store_i64", "store_i32", "ptr_is_null", "is_tagged_int")},
        **{n: ("pcc.extern", n) for n in ("extern", "c_ptr", "c_int64", "c_abi_export")},
        "pcc_gc_visit_object_slots": ("other", "pcc_gc_visit_object_slots"),
    })
    expected = ast.parse('pcc_gc_visit_object_slots = extern("pcc_gc_visit_object_slots", (c_ptr, c_ptr, c_ptr), c_int64)').body[0]
    found = [n for n in mark_tree.body if isinstance(n, ast.Assign) and
             any(isinstance(t, ast.Name) and t.id == "pcc_gc_visit_object_slots" for t in n.targets)]
    if len(found) != 1 or normalized(found[0]) != normalized(expected):
        raise ValueError("unsupported collector slot visitor ABI")
    return '''"""Projected weak metadata writes and actual strong-slot roles.

The slice visitor's weakref family 19 has two locations: target @16
(role 3, ignored by subtraction/marking) and callback @24 (ordinary
strong role). Links @32 and @40 are not visited by that family.
The early deferral/unlink, target clear and late reattachment stores
touch only target, previous and next words of actual live weakrefs.
Queue ownership, directory allocator/hash writes, diagnostics, globals
and complete stable-list identity remain explicitly separate effects.
"""
from __future__ import annotations
from dataclasses import dataclass

from pcc.proof.memory import At, Link, Memory, Ptr, put
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data, Nat


class Kind(Data):
    pass


@dataclass(frozen=True)
class Target(Kind):
    pass


@dataclass(frozen=True)
class Prev(Kind):
    pass


@dataclass(frozen=True)
class Next(Kind):
    pass


class Edit(Data):
    pass


@dataclass(frozen=True)
class Write(Edit):
    block: Nat
    kind: Kind
    value: Ptr


def offset(kind: Kind) -> Nat:
    match kind:
        case Target():
            return 16
        case Prev():
            return 32
        case Next():
            return 40


def weak_strong_slot(o: Nat) -> Bool:
    return o==24


def apply_edit(m: Memory,e: Edit) -> Memory:
    return put(m,At(e.block,0),offset(e.kind),Link(e.value))


def apply_metadata(m: Memory,edits: List[Edit]) -> Memory:
    match edits:
        case Nil():
            return m
        case Cons(e,rest):
            return apply_metadata(apply_edit(m,e),rest)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
