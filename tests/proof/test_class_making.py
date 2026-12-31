"""A call of a class from the record of the class does what the general call does: the runtime against the proof."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from pcc.proof import class_making_source, extract_class_making
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

PROOF = Path(class_making_source.__file__).parent
(SPECIAL,), BODY, STATE = extract_class_making.FILES, extract_class_making.BODY, extract_class_making.STATE


def runtime_with(folder, name, function, old, new):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    start = text.index(f"def {function}(")
    after = re.compile(r"\n(?=[^\s)])").search(text, start)
    end = after.start() if after else len(text)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    for other in {SPECIAL, BODY, STATE} - {name}:
        (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<class_making_source>", "pcc.proof.class_making_source", source)
    session._check_source(str(PROOF / "class_making.py"), "pcc.proof.class_making", (PROOF / "class_making.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "class_making_source.py").read_text("utf-8") == extract_class_making.translate(), (
        "run python -m pcc.proof.extract_class_making > pcc/proof/class_making_source.py and repair the proof"
    )


CLAIMS = '''
from pcc.proof.callable_birth import Take
from pcc.proof.class_making import alone_as_made, exception_as_called, fresh_cells, plain_as_called, right, stored, text_as_called, whole
from pcc.proof.class_making_source import (
    First, Init, Instance, Keep, allotted_plain, allotted_raised, allotted_text, called_plain, called_raised, called_text,
    alone_raised, made_plain, made_raised, made_text, recorded_plain, recorded_raised, recorded_text)
from pcc.proof.lists import append
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat


def an_exception(
    metaclass: Bool, calls: Bool, has_new: Bool, first: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool, retired: Bool,
    words: Bool, many: Bool, one: Bool, several: Bool, named: Bool, failed: Bool, odd: Bool,
) -> right(
    recorded_raised(metaclass, calls, has_new, new_put, init_put, has_init, compiled, objects),
    made_raised(has_init, retired, words, many, one, several, named, failed, odd),
    whole(allotted_raised(has_new, first, new_put, one, several), called_raised(metaclass, calls, init_put, has_init, compiled, named, failed, odd)),
):
    return exception_as_called(metaclass, calls, has_new, first, new_put, init_put, has_init, compiled, objects, retired, words, many, one, several, named, failed, odd)


def the_only_thread(has_init: Bool, retired: Bool, one: Bool, failed: Bool, odd: Bool) -> right(
    Both(True, []), alone_raised(has_init, one), made_raised(has_init, retired, True, False, one, False, False, failed, odd),
):
    return alone_as_made(has_init, retired, one, failed, odd)


def a_state(cls: Nat, argument: Nat) -> Eq[append(stored([], cls), stored([], argument)), [Take(cls), Take(argument)]]:
    return fresh_cells(cls, argument)


def they_answer() -> And[
    Eq[made_plain(True, False, False, False), Both(True, [Instance(), Init()])],
    Eq[made_raised(True, False, True, False, True, False, False, False, False), Both(True, [Keep(First()), Init()])],
]:
    return Both(Refl(), Refl())
'''


def test_the_theorems_say_that_both_calls_do_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # A metaclass that has its own say.
    (SPECIAL, "_class_making_lookup", " or load_i32(entry, 12) != _SELECTS_NOTHING", ""),
    # A __new__ and an __init__ that the program assigned to the class.
    (SPECIAL, "_class_making_lookup", " or _object_overrides(cls, cstr(\"__new__\")) != 0", ""),
    (SPECIAL, "_class_making_lookup", "    if py_class_init_is_assigned(cls) != 0:\n        return _MAKES_OTHER\n", ""),
    # A class that changed since its record was found.
    (SPECIAL, "_direct_class_call", "            return 1\n        store_ptr", "            making = _MAKES_PLAIN\n        store_ptr"),
    # A plain class without an __init__ refuses arguments.
    (SPECIAL, "_class_making_lookup", "return making if making != _MAKES_PLAIN else _MAKES_OTHER", "return making"),
    # BaseException's __init__ refuses keywords.
    (SPECIAL, "_direct_builtin_new", " or ptr_is_null(load_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)) != 0)", ")"),
    # One argument is kept as it is.
    (SPECIAL, "_direct_builtin_new", "pcc_exception_new_kept(cls, load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET), 0)", "pcc_exception_new_kept(cls, args, 1)"),
    (SPECIAL, "_direct_class_call", "        return _direct_class_init(roots, sources, counts, null())\n    if making", "        return 0\n    if making"),
    # The way for the only thread: one argument, and no __init__ of the program.
    (SPECIAL, "_exception_call_alone", "pcc_exception_new_kept(cls, load_ptr(load_ptr(sources, 0), 0), 0)", "pcc_exception_new_kept(cls, null(), 0)"),
    (SPECIAL, "_exception_call_alone", "    if ptr_is_null(load_ptr(entry, 16)) == 0:\n        return 1\n", ""),
    (SPECIAL, "py_class_call_borrowed_roots", "counts == 0 or counts == 1", "counts <= 2"),
    (SPECIAL, "py_class_call_borrowed_roots", " and pcc_gc_counts_alone() != 0", ""),
    # The function of the general call outlives a writer of the method table.
    (BODY, "_class_initializer", "        py_incref(found)\n", "        pass\n"),
    (BODY, "_class_initializer", "        pcc_py_gc_minor_graph_lock()\n", ""),
    (STATE, "py_exc_set_args", "        if count == 1:\n            replacement", "        if count == 2:\n            replacement"),
])
def test_another_way_does_not_check(tmp_path, name, function, old, new):
    folder = runtime_with(tmp_path, name, function, old, new)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_class_making.translate(folder))


def test_only_these_bases_have_a_record():
    """What the general call has no other way for: the classes that ``class_making_source`` speaks of."""
    functions = functions_of(RUNTIME, SPECIAL)
    for name, steps in (("_class_making_lookup", (
        "making: int = _MAKES_PLAIN", "if _class_has_plain_bases(cls) == 0:",
        "if kind == 0:\n        making = _class_making_of_bases(cls)\n        if making == _MAKES_OTHER:\n            return _MAKES_OTHER",
    )), ("_class_making_of_bases", (
        "PY_FLAG_IMMORTAL | PY_FLAG_CLASS_DICT_SUBCLASS | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS | _STRUCTSEQ_CLASS_FLAG",
        "if raised != 0 and (py_exc_layout_count(cls) != 0 or py_class_exception_override(cls, cstr('__new__')) != 0):\n    return _MAKES_OTHER",
        "if tag == PY_TYPE_STR and raised == 0:", "elif tag != -2:\n            return _MAKES_OTHER",
        "(raised == 0 or _is_builtin_exception_class(owner) == 0):\n            return _MAKES_OTHER", "return making",
    ))):
        text = "\n".join(map(ast.unparse, statements(functions[name])))
        order = [text.index(step) for step in steps]
        assert order == sorted(order)


def test_the_state_of_an_exception_is_whole_before_anyone_has_it():
    functions = functions_of(RUNTIME, STATE)
    text = "\n".join(map(ast.unparse, statements(functions["_exc_new_alone"])))
    order = [text.index(step) for step in (
        "e = pcc_gc_alloc(88, PY_TYPE_EXC, 0)", "py_incref(cls)\nstore_ptr(e, 16, cls)",
        "py_incref(value)\nstore_ptr(e, 24, value)", "py_gc_track(e)", "return e")]
    assert order == sorted(order) and text.count("store_ptr(") == 2 and text.count("py_incref(") == 2
    # The other cells and the header are the allocator's: lone_birth.py for the quick way.
    made = "\n".join(map(ast.unparse, statements(functions_of(RUNTIME, "py_obj.py")["pcc_gc_alloc"])))
    order = [made.index(step) for step in (
        "memset(obj, 0, size)", "store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)", "store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)")]
    assert order == sorted(order)
    # The instance takes the reference of the root in its empty cell.
    kept = ast.unparse(functions["_exception_new_kept"])
    alone = kept[kept.index("elif pcc_gc_counts_alone() != 0 and ptr_is_null(load_ptr(owner, 0)) != 0:"):kept.index("    else:\n")]
    order = [alone.index(step) for step in ("store_ptr(owner, 0, state)", "store_ptr(slots, C_POINTER_SIZE, null())")]
    assert order == sorted(order) and alone.count("store_ptr(") == 2 and "py_incref(" not in alone and "py_decref(" not in alone
    first = ast.unparse(statements(functions["py_exc_new_with_value"])[0])
    assert first.startswith("if pcc_gc_counts_alone() != 0:")
