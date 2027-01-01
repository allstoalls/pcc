"""A tuple or list dies on the short way as on the long one: the theorem, and the runtime against its model."""

from __future__ import annotations

import ast

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat
from pcc.proof.sequence_death import Ends, Freed, Gone, Item, Leaf, Less, Other, Stays, as_before, long_way, short_way


def wherever_the_short_way_stops(steps: Nat, items: list[Item]) -> Eq[short_way(steps, items), long_way(items)]:
    return as_before(steps, items)


def a_number_an_object_and_a_shared_one() -> Eq[
        short_way(8, [Stays(), Other(), Leaf()]), [Less(), Ends(), Freed(), Gone()]]:
    return Refl()
'''


def test_the_theorem():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _text(name, file="py_obj.py"):
    return [ast.unparse(node) for node in statements(functions_of(RUNTIME, file)[name])]


def test_the_short_way_is_as_modelled():
    """The loop leaves an item as it is or gives it up, and what it leaves has the new length."""
    assert _text("_end_sequence_alone")[2:] == [
        "if flags & PY_FLAG_GC_TRACKED != 0:\n    py_gc_untrack(o)",
        "length_at: int = PYTUPLEOBJECT_LEN_OFFSET",
        "items = ptr_add(o, PYTUPLEOBJECT_ITEMS_OFFSET)",
        "if tag == PY_TYPE_LIST:\n"
        "    length_at = PYLISTOBJECT_LENGTH_OFFSET\n"
        "    items = load_ptr(o, PYLISTOBJECT_ITEMS_OFFSET)",
        "left: int = pcc_gc_release_nonterminal_alone(items, load_i64(o, length_at))",
        "while left > 0:\n"
        "    item = load_ptr(items, (left - 1) * C_POINTER_SIZE)\n"
        "    if ptr_is_null(item) != 0 or is_tagged_int(item) != 0 or _leaf_ends_alone(item) == 0:\n"
        "        break\n"
        "    left = pcc_gc_release_nonterminal_alone(items, left - 1)",
        "store_i64(o, length_at, left)",
        "if left != 0:\n    _py_decref_checked_tail(o)\n    return",
        "if tag == PY_TYPE_LIST and ptr_eq(items, ptr_add(o, PYLISTOBJECT_SIZE)) == 0:\n"
        "    store_ptr(o, PYLISTOBJECT_ITEMS_OFFSET, null())\n"
        "    free(items)",
        "if pcc_allocator_free_small_alone(o) == 0 and pcc_allocator_free_live_alone(o) == 0:\n    _py_decref_checked_tail(o)",
    ]


def test_the_long_way_of_a_list_is_as_modelled():
    assert _text("py_dealloc_list", "py_obj_dealloc.py") == [
        "length: int = load_i64(o, PYLISTOBJECT_LENGTH_OFFSET)",
        "items = load_ptr(o, PYLISTOBJECT_ITEMS_OFFSET)",
        "i: int = length",
        "while ptr_is_null(items) == 0 and i > 0:\n"
        "    remaining: int = pcc_gc_release_nonterminal_tail(items, i)\n"
        "    if remaining < i:\n        i = remaining\n        continue\n"
        "    i = i - 1\n"
        "    item = pcc_gc_load_ptr(o, ptr_add(items, i * 8))\n"
        "    if ptr_is_null(item) == 0:\n        py_decref(item)",
        "store_i64(o, PYLISTOBJECT_LENGTH_OFFSET, 0)",
        "store_i64(o, PYLISTOBJECT_CAPACITY_OFFSET, 0)",
        "store_ptr(o, PYLISTOBJECT_ITEMS_OFFSET, null())",
        "if ptr_eq(items, ptr_add(o, PYLISTOBJECT_SIZE)) == 0:\n    free(items)",
        "pcc_gc_free_object_memory(o)",
    ]


def test_the_long_way_of_a_tuple_is_as_modelled():
    assert _text("py_dealloc_tuple", "py_obj_dealloc.py") == [
        "length: int = load_i64(o, PYTUPLEOBJECT_LEN_OFFSET)",
        "i: int = length",
        "while i > 0:\n"
        "    remaining: int = pcc_gc_release_nonterminal_tail(ptr_add(o, PYTUPLEOBJECT_ITEMS_OFFSET), i)\n"
        "    if remaining < i:\n        i = remaining\n        continue\n"
        "    i = i - 1\n"
        "    item = pcc_gc_load_ptr(o, ptr_add(o, PYTUPLEOBJECT_ITEMS_OFFSET + i * 8))\n"
        "    if ptr_is_null(item) == 0:\n        py_decref(item)",
        "pcc_gc_free_object_memory(o)",
    ]


def test_what_the_short_way_asks_first():
    """Somebody who has to hear of the death, or the collector at work, gets the long way."""
    assert _text("_end_sequence_alone")[:2] == ["flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)", (
        "if load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) != 1 or flags & (PY_FLAG_IMMORTAL | PY_FLAG_WEAK_REFERENCED | 65536) != 0"
        " or load_i64(global_addr('pcc_gc_foreign_lease_active'), 0) < 0 or (load_i32(global_addr('pcc_last_drops_deferred'), 0) != 0):\n    _py_decref_checked_tail(o)\n    return"
    )]
