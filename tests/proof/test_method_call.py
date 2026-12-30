"""A method found and entered by one call: the theorems, and the runtime and the compiler against their model."""

from __future__ import annotations

import ast

import pytest

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.method_call import (
    Local, Operand, Constant, State, World, both_failures, by_one, by_two, looked_at, looked_up, no_number_fails,
    no_object_fails, same_arguments, same_steps, values,
)
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def the_arguments_are_the_same(operands: list[Operand], state: World, others: Nat) -> Eq[
        values(operands, state), values(operands, looked_up(state, others))]:
    return same_arguments(operands, state, others)


def the_steps_are_the_same(knows: Bool, plain: Bool, method: Nat, words: list[Nat]) -> Eq[
        by_one(knows, plain, method, words), by_two(plain, method, words)]:
    return same_steps(knows, plain, method, words)


def an_object_is_no_failure(sixteens: Nat, fours: Nat, address: Eq[fours, 4 * (sixteens + 1)]) -> Eq[
        1 <= looked_at(fours, 0, 0), True]:
    return no_object_fails(sixteens, fours, address)


def a_number_is_no_failure(fours: Nat, second: Nat) -> Eq[1 <= looked_at(fours, second, 1), True]:
    return no_number_fails(fours, second)


def null_and_two_are(second: Nat) -> Eq[looked_at(0, second, 0), 0]:
    return both_failures(second)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def _body(file, name):
    return [ast.unparse(node) for node in statements(functions_of(RUNTIME, file)[name])]


@pytest.mark.parametrize("count", range(4))
def test_one_call_enters_what_it_finds(count):
    names = ["first", "second", "third"][:count]
    given = "ptr_add(frame, 2 * C_POINTER_SIZE)" if count else "null()"
    assert _body("py_func.py", f"py_call_method_at_{count}") == [
        f"frame = stack_alloc({count + 2} * C_POINTER_SIZE)",
        "store_ptr(frame, 1 * C_POINTER_SIZE, o)",
        *(f"store_ptr(frame, {place} * C_POINTER_SIZE, {name})" for place, name in enumerate(names, 2)),
        "method = pcc_class_method_alone(o, name, site)",
        f"entry = _plain_entry(method, {count + 1})",
        f"if ptr_is_null(entry) != 0:\n    return pcc_call_method_by_words(o, name, {given}, {count}, site)",
        "return _call_plain(method, entry, frame)",
    ]


def test_the_method_is_held_while_it_runs():
    assert _body("py_func.py", "_call_plain") == [
        "if pcc_gc_retain_alone(method) == 0:\n    py_incref(method)",
        "store_ptr(frame, _VECTOR_FRAME_CAPTURES_SLOT * C_POINTER_SIZE, _tuple_borrow_known(load_ptr(method, 64), 0))",
        "result = _enter_vector(entry, frame)",
        "if ptr_is_null(result) != 0:\n"
        "    _func_runtime_error_if_unset(load_ptr(method, 72), cstr('compiled native function returned NULL without exception'))",
        "py_decref(method)",
        "return result",
    ]


def test_the_site_has_the_method_that_a_load_there_finds():
    asked = ("_site_knows(o, site) != 0", "load_i32(site, 12) == _ATTR_RES_METHOD", "_nothing_own(o, name, site) != 0")
    assert _body("py_class.py", "pcc_class_method_alone") == [
        "if " + " and ".join(f"({part})" if "_own" in part else part for part in asked) + ":\n"
        "    return load_ptr(site, 16)",
        "return null()",
    ]
    loaded = _body("py_class.py", "py_obj_load_method_at")[0]
    assert loaded.startswith(
        f"if {asked[0]}:\n    if {asked[1]} and {asked[2]}:\n"
        "        method = load_ptr(site, 16)\n"
        "        if pcc_gc_retain_alone(method) != 0:\n")


def test_the_questions_of_the_vector_call():
    """What sends py_func_try_vector_call_method_roots to a binder, or back, is asked by _plain_entry too."""
    plain = " ".join(_body("py_func.py", "_plain_entry"))
    whole = " ".join(_body("py_func.py", "py_func_try_vector_call_method_roots"))
    for question in (
        "ptr_is_null(method) != 0",
        "ptr_is_null(descriptor) != 0",
        "(PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY) != 0",
        "load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET) != given",
        "ptr_is_null(load_ptr(method, 80)) == 0",
        "_is_tuple(captures) == 0",
        "load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2",
    ):
        assert question in plain and question in whole, question
    assert "py_err_occurred() != 0" in plain
    assert "if py_err_occurred() == 0:" in " ".join(_body("py_class_create.py", "py_obj_call_vector_borrowed_roots"))


def test_the_other_way_is_the_two_calls():
    body = _body("py_class_create.py", "pcc_call_method_by_words")
    text = "\n".join(body)
    load = text.index("py_obj_load_method_at(o, name, receiver_slot, site)")
    failed = text.index("return int_to_ptr(2)")
    owned = text.index("py_obj_call_loaded_method_owned_roots(words, receiver_slot, null(), 0, result_slot)")
    borrowed = text.index("py_obj_call_vector_borrowed_roots(words, receiver_slot, sources, i64(count), result_slot, 1)")
    assert load < failed < owned < borrowed < text.index("py_decref(load_ptr(words, 0))")
    assert body[-1] == "return load_ptr(result_slot, 0)"
