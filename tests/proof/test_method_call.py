"""A method found and entered by one call: the theorems, and the runtime and the compiler against their model."""

from __future__ import annotations

import ast

import pytest

from pcc.proof.session import Session
from pcc.proof.ways import RUNTIME, functions_of, statements

CLAIMS = '''
from pcc.proof.method_call import (
    Found, Local, OfClass, OfNobody, Operand, Constant, State, World, both_failures, bound, by_one, by_two, count, framed, looked_at,
    looked_up, no_number_fails, no_object_fails, same_arguments, same_frame, same_steps, same_words, values, words_by_one, words_by_two,
)
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat


def the_arguments_are_the_same(operands: list[Operand], state: World, others: Nat) -> Eq[
        values(operands, state), values(operands, looked_up(state, others))]:
    return same_arguments(operands, state, others)


def the_steps_are_the_same(knows: Bool, plain: Bool, method: Nat, words: list[Nat]) -> Eq[
        by_one(knows, plain, method, words), by_two(plain, method, words)]:
    return same_steps(knows, plain, method, words)


def the_words_are_the_same(found: Found, instance: Nat, cls: Nat, given: list[Nat]) -> Eq[
        words_by_one(found, instance, cls, given), words_by_two(found, instance, cls, given)]:
    return same_words(found, instance, cls, given)


def the_binder_fills_the_same_frame(given: list[Nat], defaults: list[Nat], fits: Eq[count(given) <= count(defaults), True]) -> Eq[
        framed(given, defaults), bound(given, defaults)]:
    return same_frame(given, defaults, fits)


def some_frames() -> And[
    And[Eq[words_by_one(OfClass(), 7, 8, [1]), [8, 1]], Eq[words_by_one(OfNobody(), 7, 8, [1]), [1]]],
    Eq[framed([7, 1], [0, 4, 5, 6]), [7, 1, 5, 6]],
]:
    return Both(Both(Refl(), Refl()), Refl())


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
    assert _body("py_func.py", f"py_call_method_at_{count}") == [
        f"frame = stack_alloc({count + 2} * C_POINTER_SIZE)",
        "store_ptr(frame, 1 * C_POINTER_SIZE, o)",
        *(f"store_ptr(frame, {place} * C_POINTER_SIZE, {name})" for place, name in enumerate(names, 2)),
        "method = pcc_class_method_alone(o, name, site)",
        f"entry = _plain_entry(method, {count + 1})",
        f"if ptr_is_null(entry) != 0:\n    return _call_method_otherwise(o, name, method, frame, {count}, site)",
        "return _call_plain(method, entry, frame)",
    ]


def test_a_class_method_gets_the_class_and_a_static_method_nothing():
    """words_by_one, where the function takes exactly these; then the defaults; then the two calls."""
    assert _body("py_func.py", "_call_method_otherwise") == [
        "given = ptr_add(frame, 2 * C_POINTER_SIZE)",
        "total: int = count + 1",
        "if ptr_is_null(method) != 0:\n"
        "    method = pcc_class_wrapped_method_alone(o, name, site, ptr_add(frame, C_POINTER_SIZE))\n"
        "    if ptr_is_null(method) == 0:\n"
        "        if ptr_is_null(load_ptr(frame, C_POINTER_SIZE)) != 0:\n"
        "            total = count\n"
        "            frame = ptr_add(frame, C_POINTER_SIZE)\n"
        "        entry = _plain_entry(method, total)\n"
        "        if ptr_is_null(entry) == 0:\n"
        "            return _call_plain(method, entry, frame)",
        "if ptr_is_null(method) == 0:\n"
        "    handled = stack_alloc(8)\n"
        "    result = _call_with_defaults(method, frame, total, handled)\n"
        "    if load_i64(handled, 0) != 0:\n"
        "        return result",
        "return pcc_call_method_by_words(o, name, given if count > 0 else null(), count, site)",
    ]


def test_the_defaults_follow_the_arguments():
    """framed: the captures stay, the formals from ``given`` on get their defaults, the others the words, in place."""
    body = _body("py_func.py", "_call_with_defaults")
    assert body[0] == "store_i64(handled, 0, 0)"
    assert body[2] == "if ptr_is_null(descriptor) != 0:\n    return null()"
    assert body[3:6] == [
        "shape: int = load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET)",
        "arity: int = shape & 255",
        "if shape >> 16 != 0 or arity > _VECTOR_FRAME_MAX_ARGS or given > arity - (shape >> 8):\n    return null()",
    ]
    assert body[6:] == [
        "entry = _plain_entry(method, shape)",
        "if ptr_is_null(entry) != 0:\n    return null()",
        "frame = stack_alloc(_VECTOR_FRAME_BYTES)",
        "captures = load_ptr(method, 64)",
        "py_incref(captures)",
        "result = null()",
        "if _vector_plain_defaults(frame, captures, given, arity) != 0:\n"
        "    index: int = 1\n"
        "    while index <= given:\n"
        "        store_ptr(frame, index * C_POINTER_SIZE, load_ptr(words, index * C_POINTER_SIZE))\n"
        "        index = index + 1\n"
        "    store_i64(handled, 0, 1)\n"
        "    result = _call_plain(method, entry, frame)",
        "py_decref(captures)",
        "return result",
    ]


@pytest.mark.parametrize("count", (1, 2))
def test_a_function_is_called_with_its_words(count):
    """The getter, the setter or the special method of a class with one or two words that the caller holds."""
    name = {1: "pcc_func_call_one", 2: "pcc_func_call_two"}[count]
    words = ("first", "second")[:count]
    assert _body("py_func.py", name) == [
        f"frame = stack_alloc({count + 1} * C_POINTER_SIZE)",
        *(f"store_ptr(frame, {place} * C_POINTER_SIZE, {word})" for place, word in enumerate(words, 1)),
        f"entry = _plain_entry(function, {count})",
        "if ptr_is_null(entry) == 0:\n    store_i64(handled, 0, 1)\n    return _call_plain(function, entry, frame)",
        *(["sources = stack_alloc(C_POINTER_SIZE)", "store_ptr(sources, 0, ptr_add(frame, 2 * C_POINTER_SIZE))"] if count == 2 else []),
        "py_incref(function)",
        "result = py_func_try_vector_call_method_roots(function, first, "
        + ("sources, 1, handled)" if count == 2 else "null(), 0, handled)"),
        "py_decref(function)",
        "return result",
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
        "ptr_is_null(load_ptr(method, 80)) == 0",
        "_is_tuple(captures) == 0",
        "load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2",
    ):
        assert question in plain and question in whole, question
    assert "load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET) != shape" in plain
    assert "load_i64(descriptor, _VECTOR_DESCRIPTOR_ARITY_OFFSET) != given" in whole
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
