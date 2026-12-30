"""A process with one thread reads, appends, replaces and pops an item of a list as the ordinary way does: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_lone_list, lone_list_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(lone_list_source.__file__).parent
LISTS, OBJECTS, ROOTS, LOOPS, OPERATIONS, INTEGERS, ENTRIES, PROTOCOLS = NAMES = extract_lone_list.FILES


def runtime_with(folder, name, function, old, new):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    start = text.index(f"\ndef {function}(")
    end = text.find("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    for other in NAMES:
        if other != name:
            (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "lone_list_source.py").read_text("utf-8") == extract_lone_list.translate(), (
        "run python -m pcc.proof.extract_lone_list > pcc/proof/lone_list_source.py and repair the proof"
    )


def checked_with(source):
    session = Session()
    session._check_source("<lone_list_source>", "pcc.proof.lone_list_source", source)
    session._check_source(str(PROOF / "lone_list.py"), "pcc.proof.lone_list", (PROOF / "lone_list.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_lone_list.translate())


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # Substitution must preserve every store and every evaluated expression.
    (LISTS, "pcc_list_item_alone", "i = i + length", "i = length = i + length"),
    (LISTS, "pcc_list_item_alone", "    if i < 0:", "    length = py_decref(lst)\n"
     "    length = load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)\n    if i < 0:"),
    (LISTS, "pcc_list_item_alone", "pcc_gc_hold_alone(item)", "pcc_gc_hold_alone(item, other=py_decref(lst))"),
    (LISTS, "pcc_list_item_alone", "_is_list_alone(lst)", "_is_list_alone(lst, **effects())"),
    (LISTS, "_native_body_py_list_append", "if appended > 0:\n            return",
     "if appended > 0:\n            return py_decref(lst)"),
    (OPERATIONS, "py_obj_getitem", 'cstr("list indices must be integers or slices, not ")', "py_decref(o)"),
    # The reader would have an item that it does not own.
    (OBJECTS, "pcc_gc_hold_alone", "    store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)\n", ""),
    (LISTS, "pcc_list_item_alone", " or pcc_gc_hold_alone(item) == 0", ""),
    # A dying item, one without a reference, or one that py_incref looks at.
    (OBJECTS, "pcc_gc_hold_alone", "    if (flags & PY_FLAG_GC_DEALLOCATING) != 0:\n        return 0\n", ""),
    (OBJECTS, "pcc_gc_hold_alone", "if count <= 0:", "if count < 0:"),
    (OBJECTS, "pcc_gc_hold_alone", "or tag == PY_TYPE_CPY_HANDLE", "or tag == PY_TYPE_CONTINUATION"),
    # A place that the list does not have.
    (LISTS, "pcc_list_item_alone", "if i < 0 or i >= length:", "if i >= length:"),
    (LISTS, "pcc_list_item_alone", "if i < 0 or i >= length:", "if i < 0 or i > length:"),
    # Another object, a list that goes away, another thread.
    (LISTS, "_is_list_alone", "load_i32(lst, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST\n        and ", ""),
    (LISTS, "_is_list_alone", "\n        and (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) == 0", ""),
    (LISTS, "_is_list_alone", "pcc_gc_counts_alone() == 0 or ", ""),
    # An append past the memory of the list, one that a reader does not see, one that is not counted.
    (LISTS, "pcc_list_append_alone", "if length >= load_i64", "if length > load_i64"),
    (LISTS, "pcc_list_append_alone", "    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)\n", ""),
    (LISTS, "pcc_list_append_alone", " and pcc_gc_hold_alone(item) == 0", " and ptr_is_null(item) != 0"),
    # Half an append before the ordinary one.
    (LISTS, "pcc_list_append_alone", "    if length >= load_i64", "    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)\n    if length >= load_i64"),
    # A list that takes a reference and holds the item once more, or holds it no more; one that is full, or goes away.
    (LISTS, "pcc_list_append_take", "            return\n    py_list_append(lst, item)", "    py_list_append(lst, item)"),
    (LISTS, "pcc_list_append_take", "    py_list_append(lst, item)\n    py_decref(item)", "    py_list_append(lst, item)"),
    (LISTS, "pcc_list_append_take", "    py_list_append(lst, item)\n    py_decref(item)", "    py_decref(item)"),
    (LISTS, "pcc_list_append_take", "            store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)\n", ""),
    (LISTS, "pcc_list_append_take", "length < load_i64", "length <= load_i64"),
    (LISTS, "pcc_list_append_take", " and _is_list_alone(lst) != 0", ""),
    # A store or a pop at a place that the list does not have, or of a list that goes away.
    (LISTS, "pcc_list_store_alone", "if i < 0 or i >= length:", "if i >= length:"),
    (LISTS, "pcc_list_store_alone", "if i < 0 or i >= length:", "if i < 0 or i > length:"),
    (LISTS, "pcc_list_store_alone", "ptr_is_null(item) != 0 or _is_list_alone(lst) == 0", "ptr_is_null(item) != 0"),
    (LISTS, "pcc_list_pop_alone", "if i < 0 or i >= length:", "if i < 0:"),
    # A store that did not happen, one in another place, an old item that nobody lets go.
    (LISTS, "pcc_list_store_alone", "item) == 0:\n        return 0\n", "item) == 0:\n        return 1\n"),
    (LISTS, "pcc_list_store_alone", "i * C_POINTER_SIZE", "(i + 1) * C_POINTER_SIZE"),
    (LISTS, "pcc_list_store_alone", "pcc_gc_store_alone(", "pcc_gc_retain_alone("),
    # A pop that leaves the item in the list, closes the wrong gap or none.
    (LISTS, "pcc_list_pop_alone", "    store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length - 1)\n", ""),
    (LISTS, "pcc_list_pop_alone", "(length - i - 1)", "(length - i)"),
    (LISTS, "pcc_list_pop_alone", "    if i < length - 1:\n", "    if i < length - 2:\n"),
    (LISTS, "_native_body_py_list_pop", "    if idx < length - 1:\n", "    if idx < length:\n"),
    (LISTS, "_native_body_py_list_pop", "    v = pcc_gc_load_ptr(lst, ptr_add(items, idx * 8))\n", "    v = pcc_gc_load_ptr(lst, items)\n"),
    (ENTRIES, "py_list_setitem", "        return pcc_list_body_py_list_setitem(inputs, i)", "        return pcc_list_body_py_list_setitem(inputs, 0)"),
    (OPERATIONS, "py_obj_assign_subscript", "is_tagged_int(key) != 0 and ", "ptr_is_null(key) == 0 and "),
    # A loop that stays where it is, a loop over an iterator, a key that is no small integer.
    (LOOPS, "py_obj_private_for_next", "            store_i64(cursor, 0, index + 1)\n            return listed", "            return listed"),
    (LOOPS, "py_obj_private_for_next", "    if index >= 0:\n", "    if index != 0:\n"),
    (OPERATIONS, "py_obj_subscript", "    if is_tagged_int(k) != 0:\n", "    if ptr_is_null(k) == 0:\n"),
    # Another entry that goes on with something else.
    (ENTRIES, "py_list_getitem", "return pcc_list_body_py_list_getitem(inputs, i)", "return pcc_list_body_py_list_get(inputs, i)"),
    (LISTS, "_native_body_py_list_getitem", "_list_get_gc0(lst, i, 1, taken)", "_list_get_gc0(lst, i, 0, taken)"),
])
def test_another_way_is_refused(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_lone_list.translate(runtime_with(tmp_path, name, function, old, new)))
