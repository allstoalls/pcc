"""A dict dies on the short way as on the long one: the theorem, and the runtime against its model."""

from __future__ import annotations

import ast

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.dict_death import Alone, Ends, Entry, Freed, Gone, Less, Pair, Removed, Tables, as_before, long_way, short_way
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool
from pcc.proof.sequence_death import Leaf, Other, Stays


def for_all_entries(tables: Bool, entries: list[Entry]) -> Eq[short_way(tables, entries), long_way(tables, entries)]:
    return as_before(tables, entries)


def a_value_that_ends_later() -> Eq[
        short_way(True, [Pair(Leaf(), Stays()), Removed(), Pair(Stays(), Other()), Pair(Leaf(), Leaf())]),
        [Freed(), Less(), Less(), Ends(), Freed(), Freed(), Tables(), Gone()]]:
    return Refl()


def an_empty_one() -> Eq[short_way(False, []), [Gone()]]:
    return Refl()
'''


def test_the_theorem():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _text(name, file="py_obj.py"):
    return [ast.unparse(node) for node in statements(functions_of(RUNTIME, file)[name])]


def test_the_short_way_is_as_modelled():
    """The loop gives up a whole entry, or the entries begin with what is left of it."""
    assert _text("_end_dict_alone")[2:] == [
        "if flags & PY_FLAG_GC_TRACKED != 0:\n    py_gc_untrack(o)",
        "if load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) != _DICT_NO_TABLES:\n"
        "    entry = load_ptr(o, PYDICTOBJECT_ENTRIES_OFFSET)\n"
        "    left: int = load_i64(o, PYDICTOBJECT_ENTRIES_USED_OFFSET)\n"
        "    while left > 0:\n"
        "        key = load_ptr(entry, DICTENTRY_KEY_OFFSET)\n"
        "        if ptr_is_null(key) == 0:\n"
        "            if _gives_up_alone(key) == 0:\n"
        "                break\n"
        "            value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)\n"
        "            if _gives_up_alone(value) == 0:\n"
        "                store_ptr(entry, DICTENTRY_KEY_OFFSET, value)\n"
        "                store_ptr(entry, DICTENTRY_VALUE_OFFSET, null())\n"
        "                break\n"
        "        entry = ptr_add(entry, DICTENTRY_SIZE)\n"
        "        left = left - 1\n"
        "    if left > 0:\n"
        "        store_ptr(o, PYDICTOBJECT_ENTRIES_OFFSET, entry)\n"
        "        store_i64(o, PYDICTOBJECT_ENTRIES_USED_OFFSET, left)\n"
        "        _py_decref_checked_tail(o)\n"
        "        return\n"
        "    free(load_ptr(o, PYDICTOBJECT_INDICES_OFFSET))\n"
        "    store_i64(o, PYDICTOBJECT_CAPACITY_OFFSET, _DICT_NO_TABLES)",
        "if pcc_allocator_free_small_alone(o) == 0 and pcc_allocator_free_live_alone(o) == 0:\n    _py_decref_checked_tail(o)",
    ]


def test_an_item_is_given_up_as_for_a_store():
    """``_gives_up_alone`` is ``_let_go_alone`` (lone_store.py), but for an item with an end of its own it does nothing."""
    gives, lets = _text("_gives_up_alone"), _text("_let_go_alone")
    told = [text.replace("item", "old").replace("references", "left").replace("return 1", "return") for text in gives]
    assert told[:-1] == lets[:-1]
    assert (gives[-1], lets[-1]) == ("return _leaf_ends_alone(item)", "_end_alone(old)")
    assert _text("_end_alone")[0] == "if _leaf_ends_alone(o) != 0:\n    return"


def test_the_long_way_is_as_modelled():
    assert _text("py_dealloc_dict", "py_obj_dealloc.py") == [
        "if load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:\n    pcc_gc_free_object_memory(o)\n    return",
        "entries = load_ptr(o, PYDICTOBJECT_ENTRIES_OFFSET)",
        "if ptr_is_null(entries) == 0:\n"
        "    entries_used: int = load_i64(o, PYDICTOBJECT_ENTRIES_USED_OFFSET)\n"
        "    i: int = 0\n"
        "    while i < entries_used:\n"
        "        off: int = i * DICTENTRY_SIZE\n"
        "        key = load_ptr(entries, off + DICTENTRY_KEY_OFFSET)\n"
        "        if ptr_is_null(key) == 0:\n"
        "            key = pcc_gc_load_ptr(o, ptr_add(entries, off + DICTENTRY_KEY_OFFSET))\n"
        "            value = pcc_gc_load_ptr(o, ptr_add(entries, off + DICTENTRY_VALUE_OFFSET))\n"
        "            _debug_check_dict_dealloc_slot(o, i, 8, key)\n"
        "            _debug_check_dict_dealloc_slot(o, i, 16, value)\n"
        "            py_decref(key)\n"
        "            if ptr_is_null(value) == 0:\n"
        "                py_decref(value)\n"
        "        i = i + 1",
        "free(load_ptr(o, PYDICTOBJECT_INDICES_OFFSET))",
        "pcc_gc_free_object_memory(o)",
    ]


def test_it_asks_what_the_end_of_a_sequence_asks():
    """Somebody who has to hear of the death, or the collector at work, gets the long way."""
    assert _text("_end_dict_alone")[:2] == _text("_end_sequence_alone")[:2]


def test_the_two_know_a_dict_without_tables_alike():
    numbers = []
    for file in ("py_obj.py", "py_obj_dealloc.py"):
        with open(f"{RUNTIME}/{file}", encoding="utf-8") as source:
            numbers += [node.value.value for node in ast.parse(source.read()).body
                        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "_DICT_NO_TABLES"]
    assert numbers == [1, 1]
