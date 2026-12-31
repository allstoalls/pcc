"""The birth of a function object and of the constants of its definition: the theorems, and the runtime against them."""

from __future__ import annotations

import ast

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.callable_birth import (
    Constant, Step, Take, all_kept, after_all, birth, dropped, ends_alike, immortal, keep, lasting_leaves, leased,
    never_free, one_owner_each, same_one, taken, the_first_stays)
from pcc.proof.lists import append
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def a_lease_counts_nothing(it: Nat, meanwhile: list[Step], later: list[Step], object: Nat) -> Eq[
    taken(leased(it, meanwhile, later), object) + dropped(append(meanwhile, later), object),
    taken(append(meanwhile, later), object) + dropped(leased(it, meanwhile, later), object),
]:
    return ends_alike(it, meanwhile, later, object)


def owners(captures: Nat, signature: Nat, pair: Nat, function: Nat, object: Nat) -> Eq[
    taken(birth(captures, signature, pair, function), object),
    dropped(birth(captures, signature, pair, function), object)
    + (same_one(object, pair) + same_one(object, captures) + same_one(object, signature) + same_one(object, function)),
]:
    return one_owner_each(captures, signature, pair, function, object)


def not_the_last(captures: Nat, signature: Nat, pair: Nat, function: Nat) -> Eq[
    1 < taken([Take(pair), Take(captures), Take(signature), Take(function), Take(pair)], pair), True,
]:
    return never_free(captures, signature, pair, function)


def one_for_all(first: Nat, others: list[Nat], full: Eq[first == 0, False]) -> Eq[after_all(first, others), first]:
    return the_first_stays(first, others, full)


def nothing_to_free(items: Constant) -> Eq[immortal(keep(items)), lasting_leaves(items)]:
    return all_kept(items)
'''


def _text(module, name):
    return "\n".join(ast.unparse(node) for node in statements(functions_of(RUNTIME, module)[name]))


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_steps_of_a_new_function():
    """``birth``: the pair takes its two items, the function takes the pair, and the maker lets go of it."""
    text = _text("py_func.py", "_func_new_signature_alone")
    order = [text.index(step) for step in (
        "store_ptr(words, 0, load_ptr(captures_slot, 0))", "store_ptr(words, C_POINTER_SIZE, load_ptr(signature_slot, 0))",
        "pair = py_tuple_of_values(words, 2, 0)", "store_ptr(output_slot, 0, py_func_new_named_raw(entry, pair, name))",
        "py_decref(pair)", "return -1")]
    assert order == sorted(order) and text.count("py_decref(") == 1 and "py_incref" not in text
    # The function takes its own reference to the pair.
    made = _text("py_func.py", "_func_new")
    assert "pcc_gc_store_ptr(fn, ptr_add(fn, 64), captures)" in made
    slots = _text("py_func.py", "py_func_new_signature_slots")
    assert slots.index("if pcc_gc_counts_alone() != 0:") < slots.index("pcc_gc_scheduler_root_register_handle")


def test_a_constant_of_a_definition_is_made_once():
    once = _text("py_dict.py", "_static_agg_once")
    order = [once.index(step) for step in (
        "made: int = atomic_load_i64(cell, 0, 'acquire')", "if made == 0:", "fresh = _static_agg_at(desc, cursor)",
        "_static_agg_keep(fresh)", "made = atomic_cas_i64(cell, 0, 0, ptr_to_int(fresh), 'acq_rel', 'acquire')",
        "return fresh", "return int_to_ptr(made)")]
    assert order == sorted(order)
    assert _text("py_dict.py", "_static_agg_keep") == (
        "index: int = 0\n"
        "while index < load_i64(made, PYTUPLEOBJECT_LEN_OFFSET):\n"
        "    item = load_ptr(made, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)\n"
        "    if is_tagged_int(item) == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:\n"
        "        _static_agg_keep(item)\n"
        "    index = index + 1\n"
        "pcc_gc_immortalize(made)")
