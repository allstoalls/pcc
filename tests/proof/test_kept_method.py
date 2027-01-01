"""A call of a method object gives its function the receiver and then the arguments: the theorems, and the runtime against the model."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_kept_method, kept_method_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(kept_method_source.__file__).parent
FILES = (extract_kept_method.SOURCE, extract_kept_method.COLLECTOR)
FUNCTIONS, COLLECTOR = FILES

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.kept_method import (
    code_is_no_object, every_reference_goes_back, every_reference_is_seen, frame_words, frame_words_alone, holds, objects, read, short_words, tuple_words,
)
from pcc.proof.kept_method_source import code_at, in_a_frame, in_a_frame_alone, in_a_short_frame, in_a_tuple, released, taken, visited
from pcc.proof.lists import length
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Fn, Nat


def the_binder_gets(items: Fn[Nat, Nat], receiver: Nat, given: list[Nat]) -> Eq[
        read(in_a_tuple(items, receiver, given), 0, length(given) + 1), [receiver, *given]]:
    return tuple_words(items, receiver, given)


def the_body_gets(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, first: Nat, rest: list[Nat]) -> And[
    Eq[read(in_a_frame(frame, captures, receiver, first, rest), 0, length(rest) + 3), [captures, receiver, first, *rest]],
    Eq[read(in_a_frame_alone(frame, captures, receiver, rest), 0, length(rest) + 2), [captures, receiver, *rest]],
]:
    return Both(frame_words(frame, captures, receiver, first, rest), frame_words_alone(frame, captures, receiver, rest))


def the_short_frame_has(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat], few: Eq[length(given) <= 3, True]) -> Eq[
        read(in_a_short_frame(frame, captures, receiver, given), 0, length(given) + 2), [captures, receiver, *given]]:
    return short_words(frame, captures, receiver, given, few)


def the_collector(address: Bool) -> And[
    And[Eq[objects(address, visited()), taken(address)], Eq[objects(address, released()), taken(address)]],
    And[Eq[holds(visited(), code_at()), False], Eq[holds(released(), code_at()), False]],
]:
    return Both(Both(every_reference_is_seen(address), every_reference_goes_back(address)), code_is_no_object())


def they_take_something() -> And[Eq[length(taken(False)), 2], Eq[length(taken(True)), 1]]:
    return Both(Refl(), Refl())
'''


def runtime_with(folder, name, function, old, new):
    for other in set(FILES) - {name}:
        (folder / other).symlink_to(Path(RUNTIME) / other)
    text = (Path(RUNTIME) / name).read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.find("\n\n\n", start)
    end = len(text) if end < 0 else end
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<kept_method_source>", "pcc.proof.kept_method_source", source)
    session._check_source(str(PROOF / "kept_method.py"), "pcc.proof.kept_method", (PROOF / "kept_method.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    source = extract_kept_method.translate()
    assert (PROOF / "kept_method_source.py").read_text("utf-8") == source, (
        "run python -m pcc.proof.extract_kept_method > pcc/proof/kept_method_source.py and repair the proof"
    )
    checked_with(source)


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # The receiver after the arguments, twice, or not at all.
    (FUNCTIONS, "_receiver_and", "py_tuple_set_item(full, 0, receiver)", "py_tuple_set_item(full, 1, receiver)"),
    (FUNCTIONS, "_receiver_and", "py_tuple_set_item(full, index + 1,", "py_tuple_set_item(full, index,"),
    (FUNCTIONS, "_call_plain_method", "store_ptr(frame, 1 * C_POINTER_SIZE,", "store_ptr(frame, 2 * C_POINTER_SIZE,"),
    (FUNCTIONS, "_call_plain_method", "store_ptr(frame, 4 * C_POINTER_SIZE,", "store_ptr(frame, 3 * C_POINTER_SIZE,"),
    (FUNCTIONS, "_call_plain_method", "    if n > 1:", "    if n > 2:"),
    (FUNCTIONS, "_vector_call_bound", "(_VECTOR_FRAME_ARGS_SLOT + first - 1)", "(_VECTOR_FRAME_ARGS_SLOT + first)"),
    (FUNCTIONS, "_vector_call_bound", "(_VECTOR_FRAME_ARGS_SLOT + first + index)", "(_VECTOR_FRAME_ARGS_SLOT + index)"),
    (FUNCTIONS, "_vector_call_bound", "    if ptr_is_null(receiver) == 0:\n        first = 1\n", ""),
    (FUNCTIONS, "_func_call_kwargs_body", "_receiver_and(load_ptr(fn, _FUNC_RECEIVER_OFFSET), args_tuple)", "_receiver_and(load_ptr(fn, _FUNC_CALLABLE_OFFSET), args_tuple)"),
    # A function with another number of formals.
    (FUNCTIONS, "py_func_try_vector_call_method_roots", "_plain_entry(function, given + 1)", "_plain_entry(function, given)"),
    # A reference too many or too few, and one that the collector does not see.
    (FUNCTIONS, "_new_method", "    py_incref(receiver)\n", ""),
    (FUNCTIONS, "_new_method", "        py_decref(callable_obj)\n", ""),
    (FUNCTIONS, "py_dealloc_func", "    py_decref(captures)\n", ""),
    (FUNCTIONS, "py_dealloc_func", "        py_decref(self_obj)\n", "        py_decref(self_obj)\n        py_decref(self_obj)\n"),
    (FUNCTIONS, "py_instance_bind_method", "_FUNC_ADDRESS_OFFSET", "_FUNC_CALLABLE_OFFSET"),
    (COLLECTOR, "_visit_fixed_owner_slots", "        _visit_slot(o, 88, 1, visitor, context)\n        return 1\n    if tag == abi_constant(\"object.type.file\")",
     "        _visit_slot(o, 16, 1, visitor, context)\n        return 1\n    if tag == abi_constant(\"object.type.file\")"),
    (COLLECTOR, "_visit_fixed_owner_slots",
     "        _visit_slot(o, 64, 1, visitor, context)\n        _visit_slot(o, 80, 1, visitor, context)\n", "        _visit_slot(o, 64, 1, visitor, context)\n"),
])
def test_another_runtime_does_not_check(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_kept_method.translate(runtime_with(tmp_path, name, function, old, new)))
