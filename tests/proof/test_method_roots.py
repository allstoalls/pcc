"""A call with its operands in roots loads and runs a classmethod's function with its class: the runtime and the compiler against the proof."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from pcc.proof import extract_method_roots, method_roots_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(method_roots_source.__file__).parent
CODEGEN = PROOF.parent / "frontends/python/codegen"
LOAD, CALL = "py_load_method_roots", "_call_with_class_of_root"

#: The theorems as they are to be read, so that a weaker one fails here.
CLAIM = '''
from pcc.proof.lists import append
from pcc.proof.method_call import Found, OfClass, OfNobody, words_by_two
from pcc.proof.method_roots import Null, Roots, TheClass, TheResult, after, class_is_kept, did, loads, others_leave_it, same_words, start, words
from pcc.proof.method_roots_source import call
from pcc.proof.prelude import And, Both, Eq
from pcc.proof.runtime import Bool, Nat


def as_bound(found: Found, known: Bool, counted: Bool, instance: Nat, cls: Nat, given: list[Nat]) -> Eq[
        words(loads(found, known, counted), found, instance, cls, given), words_by_two(found, instance, cls, given)]:
    return same_words(found, known, counted, instance, cls, given)


def one_reference_while_the_arguments_are_evaluated(named: Bool, raised: Bool) -> Eq[
        after(loads(OfClass(), True, True), named, raised, start()), Roots(TheClass(), Null(), False, 1)]:
    match class_is_kept(True, named, False, True, raised):
        case Both(before, _):
            return before


def none_after_the_call(named: Bool, pending: Bool, handled: Bool) -> Eq[
        after(append(loads(OfClass(), True, True), did(call(True, named, pending, handled, False))), named, False, start()),
        Roots(TheResult(), Null(), False, 0)]:
    match class_is_kept(True, named, pending, handled, False):
        case Both(_, done):
            return done


def none_after_an_exception(named: Bool, pending: Bool, handled: Bool) -> Eq[
        after(append(loads(OfClass(), True, True), did(call(True, named, pending, handled, True))), named, True, start()), start()]:
    match class_is_kept(True, named, pending, handled, True):
        case Both(_, done):
            return done


def an_empty_root_for_a_static_method(known: Bool, named: Bool) -> Eq[after(loads(OfNobody(), known, True), named, False, start()), start()]:
    match others_leave_it(known, True, named, False):
        case Both(_, static):
            return static
'''


def checked_with(source):
    session = Session()
    session._check_source("<method_roots_source>", "pcc.proof.method_roots_source", source)
    session._check_source(str(PROOF / "method_roots.py"), "pcc.proof.method_roots", (PROOF / "method_roots.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "method_roots_source.py").read_text("utf-8") == extract_method_roots.translate(), (
        "run python -m pcc.proof.extract_method_roots > pcc/proof/method_roots_source.py and repair the proof"
    )


def test_the_theorems():
    Session()._check_source("<claim>", "claim", CLAIM)


def runtime_with(folder, function, old, new):
    for name in extract_method_roots.FILES:
        text = (Path(RUNTIME) / name).read_text("utf-8")
        if f"def {function}(" in text:
            start = text.index(f"def {function}(")
            end = text.index("\n\n\n", start)
            assert text[start:end].count(old) == 1
            text = text[:start] + text[start:end].replace(old, new) + text[end:]
        (folder / name).write_text(text, "utf-8")
    return str(folder)


@pytest.mark.parametrize(("function", "old", "new"), [
    # The class without an owner, or with the instance before it.
    (LOAD, "            pcc_gc_store_root(class_root, cls)\n", ""),
    (LOAD, "            store_ptr(first_out, 0, class_root)\n", ""),
    (LOAD, "store_ptr(first_out, 0, class_root)", "store_ptr(first_out, 0, receiver_slot)"),
    # A static method with a class, a method without its receiver.
    (LOAD, "        if ptr_is_null(cls) == 0:\n            pcc_gc_store_root(class_root, cls)\n            store_ptr(first_out, 0, class_root)\n",
     "        pcc_gc_store_root(class_root, cls)\n        store_ptr(first_out, 0, class_root)\n"),
    (LOAD, "    if ptr_is_null(load_ptr(first_out, 0)) == 0:\n        store_ptr(first_out, 0, receiver_slot)\n", ""),
    # The class let go of twice, before the result stands there, or never.
    (CALL, "                py_cleanup_one_root_preserving_exception(result_slot)\n",
     "                py_cleanup_one_root_preserving_exception(result_slot)\n                py_decref(cls)\n"),
    (CALL, "            store_ptr(result_slot, 0, result)\n            published: i64 = i64(pcc_gc_publish_owned_root(result_slot))\n            py_decref(cls)\n",
     "            py_decref(cls)\n            store_ptr(result_slot, 0, result)\n            published: i64 = i64(pcc_gc_publish_owned_root(result_slot))\n"),
    (CALL, "            py_decref(cls)\n", ""),
    (CALL, "    py_cleanup_one_root_preserving_exception(held)\n", ""),
    # The ordinary call with the class in the root of its result, or in no root.
    (CALL, "    store_ptr(result_slot, 0, null())\n", ""),
    (CALL, "    store_ptr(held, 0, cls)\n", ""),
    (CALL, '    pcc_gc_frame_enter(global_addr("pcc_class_of_call_map"), held)\n', ""),
    # Keywords for the call that has none, or a call that loses them.
    (CALL, "        if counts > 255:\n            result", "        if counts <= 255:\n            result"),
    (CALL, "    if counts > 255:\n        status", "    if counts <= 255:\n        status"),
    (CALL, "            result = py_func_try_vector_call_named_roots(", "            result = py_func_try_vector_call_method_roots("),
])
def test_another_order_of_events_has_no_proof(tmp_path, function, old, new):
    with pytest.raises((Unsupported, CheckError)):
        checked_with(extract_method_roots.translate(runtime_with(tmp_path, function, old, new)))


def body_of(path, name):
    (function,) = (
        node for node in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(node, ast.FunctionDef) and node.name == name
    )
    return [ast.unparse(line) for line in function.body if not (isinstance(line, ast.Expr) and isinstance(line.value, ast.Constant))]


def test_the_call_asks_the_root_of_the_result_first():
    """Only the load of a classmethod leaves something there (others_leave_it)."""
    ask = ("if ptr_is_null(load_ptr(result_slot, 0)) == 0:\n"
           "    return _call_with_class_of_root(callable_slot, receiver_slot, sources, {}, result_slot)")
    body = body_of(Path(RUNTIME) / "py_class_create.py", "py_obj_call_vector_borrowed_roots")
    assert body[0].startswith("if count <= 0 or count > 8 or ptr_is_null(callable_slot) != 0")
    assert body[1] == ask.format("count")
    body = body_of(Path(RUNTIME) / "py_class_create.py", "py_obj_call_keywords_borrowed_roots")
    assert body[:2] == ["count: int = int(counts) & 255", "named: int = int(counts) >> 8"]
    assert body[2].startswith("if named <= 0 or count + named > 8 or ptr_is_null(callable_slot) != 0")
    assert body[3] == ask.format("counts")


def test_the_compiler_gives_both_the_same_roots():
    """Each root is in the clean-up of the call before the load can raise, and the arguments come after it."""
    load = body_of(CODEGEN / "call_object_lowering.py", "_emit_method_load_of_roots")
    assert "[self._as_gc_ptr(receiver), name_ptr, self._as_gc_ptr(first), self._as_gc_ptr(output), ir.new_call_site(self.module)]" in load[1]
    assert load[-1].startswith("return self.builder.load(first,")
    vector = "\n".join(body_of(CODEGEN / "call_object_lowering.py", "_emit_vector_loaded_method_call"))
    assert "receiver_source = first_root\n" in vector
    assert ("arguments = [self._as_gc_ptr(method), receiver_source, source_array, ir.Constant(_I64, len(items)), "
            "self._as_gc_ptr(output)]") in vector
    positional = "\n".join(body_of(CODEGEN / "method_call_expression_lowering.py", "_emit_method_call_of_roots"))
    generic = "\n".join(body_of(CODEGEN / "call_object_lowering.py", "_emit_slot_generic_method_call"))
    for text, roots in ((positional, "roots"), (generic, "branch_roots")):
        clean_up = text.index(f"self._try_err_block = self._slot_call_cleanup_block(tuple({roots}), target)")
        assert clean_up < text.index("first = self._emit_method_load_of_roots(") < text.index("first_root=first")
