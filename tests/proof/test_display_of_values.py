"""A tuple or a list of the words of a display: the theorems, and the runtime against their model."""

from __future__ import annotations

import ast

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat
from pcc.proof.display_of_values import (
    counted, counts, each_once, new_references, none_left, not_given, one, one_each, stored, upto,
)


def the_object_has_one_reference(given: Bool, others: Nat, count: Nat, before: Eq[count, others + one(given)]) -> Eq[
        count + new_references(given), others + 1]:
    return one_each(given, others, count, before)


def an_error_keeps_none(given: Bool, others: Nat, count: Nat, after: Nat, before: Eq[count, others + one(given)],
        dropped: Eq[after + one(given), count]) -> Eq[after, others]:
    return none_left(given, others, count, after, before, dropped)


def every_word_is_an_item(words: Nat) -> Eq[stored(0, words), upto(0, words)]:
    return each_once(0, words)


def the_others_are_counted(given: list[Nat], words: Nat) -> Eq[counted(given, 0, words), not_given(given, upto(0, words))]:
    return counts(given, 0, words)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _body(file, name):
    return [ast.unparse(node) for node in statements(functions_of(RUNTIME, file)[name])]


def test_the_tuple_is_as_modelled():
    given = "logical_shift_right_i64(given, index) & 1"
    assert _body("py_tuple.py", "py_tuple_of_values") == [
        "made = py_tuple_new(count)",
        "index: int = 0",
        "if ptr_is_null(made) != 0:\n"
        "    while index < count:\n"
        f"        if {given} != 0:\n"
        "            py_decref(load_ptr(items, index * C_POINTER_SIZE))\n"
        "        index = index + 1\n"
        "    return null()",
        "in_cycles: int = 0",
        "while index < count:\n"
        "    item = load_ptr(items, index * C_POINTER_SIZE)\n"
        "    if ptr_is_null(item) == 0 and is_tagged_int(item) == 0:\n"
        f"        if {given} == 0:\n"
        "            py_incref(item)\n"
        "        if in_cycles == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) > PY_TYPE_STR"
        " and (_tuple_item_can_participate_in_cycle(item) != 0):\n"
        "            in_cycles = 1\n"
        "    store_ptr(made, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE, item)\n"
        "    index = index + 1",
        "if in_cycles != 0:\n    py_gc_track(made)",
        "return made",
    ]


def test_the_list_is_as_modelled():
    given = "logical_shift_right_i64(given, index) & 1"
    assert _body("py_list.py", "py_list_of_values") == [
        "made = py_list_new(count)",
        "index: int = 0",
        "if ptr_is_null(made) != 0:\n"
        "    while index < count:\n"
        f"        if {given} != 0:\n"
        "            py_decref(load_ptr(items, index * C_POINTER_SIZE))\n"
        "        index = index + 1\n"
        "    return null()",
        "words = load_ptr(made, PYLISTOBJECT_ITEMS_OFFSET)",
        "while index < count:\n"
        "    item = load_ptr(items, index * C_POINTER_SIZE)\n"
        f"    if {given} == 0:\n"
        "        py_incref(item)\n"
        "    store_ptr(words, index * C_POINTER_SIZE, item)\n"
        "    index = index + 1",
        "store_i64(made, PYLISTOBJECT_LENGTH_OFFSET, count)",
        "return made",
    ]
