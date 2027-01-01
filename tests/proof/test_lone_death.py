"""An object dies in a process with one thread as it does on the long way: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_lone_death, lone_death_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(lone_death_source.__file__).parent
OBJ, DEALLOC, BACKEND, ALLOCATOR = "py_obj.py", "py_obj_dealloc.py", "py_gc_backend.py", "freestanding_allocator.py"
ITEMS, EXTENSION = extract_lone_death.ITEMS, extract_lone_death.EXTENSION
NAMES = (*extract_lone_death.FILES, *extract_lone_death.MEMORY, ITEMS, EXTENSION)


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
    assert (PROOF / "lone_death_source.py").read_text("utf-8") == extract_lone_death.translate(), (
        "run python -m pcc.proof.extract_lone_death > pcc/proof/lone_death_source.py and repair the proof"
    )


def checked_with(source):
    session = Session()
    session._check_source("<lone_death_source>", "pcc.proof.lone_death_source", source)
    session._check_source(str(PROOF / "lone_death.py"), "pcc.proof.lone_death", (PROOF / "lone_death.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_lone_death.translate())


#: What the theorems say, read from the outside: a tuple that nothing notes.
CLAIMS = '''
from pcc.proof.lone_death import dies_as_before, ends_as_before, leaf_as_note_and_free, noted_and_freed, over
from pcc.proof.lone_death_source import (
    Account, Back, Bytes, Complex, Deeper, Dict, Drain, Event, Float, Items, Leaf, Poison, Put, Retire, Str, Trace, Tuple, Untrack, Whole, dies,
    dies_alone, ends_alone, frees_alone, frees_memory, notes, written_over,
)
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool


def a_tuple(defers: Bool, references: Bool) -> Eq[
    dies(False, True, False, False, True, True, False, False, True, references, defers, Tuple()),
    Both(True, [Untrack(), Deeper(), Items(), Drain(), Back()]),
]:
    return dies_as_before(False, True, False, False, True, True, False, False, True, references, defers, Tuple())


def a_dict_inside(defers: Bool, references: Bool) -> Eq[
    dies(False, True, False, False, True, True, False, False, False, references, defers, Dict()),
    Both(True, [Untrack(), Deeper(), Items(), Back()]),
]:
    return dies_as_before(False, True, False, False, True, True, False, False, False, references, defers, Dict())


def a_str(defers: Bool, references: Bool, deep: Bool) -> Eq[
    dies(False, False, False, False, True, True, True, deep, True, references, defers, Str()), Both(True, [Leaf()]),
]:
    return dies_as_before(False, False, False, False, True, True, True, deep, True, references, defers, Str())


def a_float_at_once() -> And[
    Eq[frees_alone(False, True, False, False, True, True, True, False), Both(True, [Retire(), Account(), Trace(), Poison(), Put()])],
    Eq[ends_alone(False, False, False, False, False, True, False, False, True, True, True, False, Float()),
       Both(True, [Retire(), Account(), Trace(), Poison(), Put()])],
]:
    return Both(Refl(), ends_as_before(False, False, False, False, False, True, False, False, True, True, True, False, Float()))


def bytes_as_with_a_note() -> And[
    Eq[noted_and_freed(notes(False, True, False, False, True), frees_memory(False, True, False, False, True, True, True, False)),
       Both(True, [Retire(), Account(), Trace(), Poison(), Put()])],
    Eq[ends_alone(False, False, False, False, False, True, False, False, True, True, True, False, Bytes()),
       Both(True, [Retire(), Account(), Trace(), Poison(), Put()])],
]:
    return Both(leaf_as_note_and_free(False, True, False, False, True, True, True, False),
                ends_as_before(False, False, False, False, False, True, False, False, True, True, True, False, Bytes()))


def a_complex(defers: Bool, references: Bool, deep: Bool) -> Eq[
    dies(False, False, False, False, True, True, True, deep, True, references, defers, Complex()), Both(True, [Leaf()]),
]:
    return dies_as_before(False, False, False, False, True, True, True, deep, True, references, defers, Complex())


def one_that_never_dies() -> Eq[
    ends_alone(True, False, False, False, False, True, False, False, True, True, True, False, Str()), Both(True, [Whole()]),
]:
    return ends_as_before(True, False, False, False, False, True, False, False, True, True, True, False, Str())


def over_both_words() -> Eq[written_over(), True]:
    return over()
'''


def test_the_theorem_gives_the_steps_of_the_long_way():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # A weak reference would be left to a dead object.
    (DEALLOC, "pcc_dealloc_alone", "if (flags & PY_FLAG_WEAK_REFERENCED) != 0:", "if (flags & PY_FLAG_WEAK_REFERENCED) == 0:"),
    # Deaths could go as deep as a list of lists, on the C stack.
    (DEALLOC, "pcc_dealloc_alone", "if depth > 48 or", "if"),
    # The collector would still have the object on its list.
    (DEALLOC, "pcc_dealloc_alone", "    if (flags & PY_FLAG_GC_TRACKED) != 0:\n        py_gc_untrack(o)\n", ""),
    # Deaths that waited would wait for the next one.
    (DEALLOC, "pcc_dealloc_alone", "    if depth_after == 1:\n        _trash_drain()\n", ""),
    # Something was to be noted.
    (BACKEND, "pcc_gc_frees_unnoted", "return 0 if atomic_load_i64(global_addr(\"pcc_gc_foreign_lease_active\"), 0, \"acquire\") < 0 else 1", "return 1"),
    (BACKEND, "pcc_gc_frees_unnoted", "    if pcc_gc_counts_alone() == 0:\n        return 0\n", ""),
    # An instance would be freed while the collector has it.
    (BACKEND, "pcc_gc_free_dead_instance", "        py_gc_untrack(o)\n        return _free_alone(o)", "        return _free_alone(o)"),
    # A task, whose death has more to it, would die at once.
    (OBJ, "_py_decref_checked_tail", "(last_tag >= PY_TYPE_NONE and last_tag < PY_TYPE_CONTINUATION)", "last_tag >= PY_TYPE_NONE"),
    # An object that never dies would.
    (OBJ, "_py_decref_checked_tail", "if (last_flags & PY_FLAG_IMMORTAL) == 0 and (", "if ("),
    # Nobody would know that the object is dead, a weak reference least of all.
    (OBJ, "_py_decref_checked_tail", "last_flags | 524288)", "last_flags)"),
    # The cell of a str would be freed that a table still has, or that an identity stands for.
    (OBJ, "_leaf_ends_alone", "| PY_FLAG_STR_INTERNED ", ""),
    (OBJ, "_leaf_ends_alone", "        and pcc_gc_frees_unnoted() != 0\n", ""),
    # A str that somebody else has.
    (OBJ, "_leaf_ends_alone", "        and load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1\n", ""),
    # A tuple would keep what it holds for ever.
    (OBJ, "_leaf_ends_alone", "tag == PY_TYPE_COMPLEX)", "tag == PY_TYPE_TUPLE)"),
    (OBJ, "_finish_dead", "tag_dbg == PY_TYPE_COMPLEX)", "tag_dbg == PY_TYPE_TUPLE)"),
    (DEALLOC, "pcc_dealloc_alone", "tag == PY_TYPE_COMPLEX)", "tag == PY_TYPE_TUPLE)"),
    # Something more is let go of with the bytes.
    (DEALLOC, "_dealloc_dispatch", "    if tag == PY_TYPE_SET:\n", "    if tag == PY_TYPE_BYTES:\n        py_dealloc_str(o)\n        return\n    if tag == PY_TYPE_SET:\n"),
    (DEALLOC, "py_dealloc_generic", "    pcc_gc_free_object_memory(o)", "    py_dealloc_str(o)"),
    (EXTENSION, "pcc_capi_dealloc_cext_object", "    if offset < 0 or offset >= count:", "    if offset >= count:"),
    # The count of a dead object would stay on the free cell.
    (ALLOCATOR, "_object_magazine_put", "store_ptr(cell, 0, load_ptr(state, head_offset))", "store_ptr(cell, 16, load_ptr(state, head_offset))"),
    # The last reference in a tuple would be dropped and its object kept for ever.
    (ITEMS, "_release_nonterminal_alone", "or references <= 1:", "or references <= 0:"),
    (ITEMS, "_release_nonterminal_alone", "                store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, references - 1)\n", "                pass\n"),
    # The long way has one more step.
    (OBJ, "_finish_dead", "    pcc_gc_note_object_freeing(o)\n", "    pass\n"),
    # A cell that is on the cache already would get on it twice.
    (ALLOCATOR, "pcc_allocator_free_live_alone", " or load_i64(ptr, 8) == FREE_LIST_POISON", ""),
    # A cell that is not in use would be given back.
    (ALLOCATOR, "pcc_allocator_free_live_alone", "if load_i64(ptr, state_offset) != GC_STATE_LIVE or", "if"),
    # The counts would grow for ever.
    (ALLOCATOR, "pcc_allocator_free_live_alone", "    _magazine_account(magazine, 0 - load_i64(ptr, GRANULE_REQUESTED_SIZE_OFFSET), 0 - usable)\n", ""),
    # No second free would be seen.
    (ALLOCATOR, "pcc_allocator_free_live_alone", "    store_i64(ptr, 8, FREE_LIST_POISON)\n", ""),
    # The same of the quick way, which has to leave what it declines as it was.
    (ALLOCATOR, "pcc_allocator_free_small_alone", " or load_i64(ptr, 8) == poison", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", " or state != GC_STATE_LIVE", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "usable > 128 or ", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "    store_i64(magazine, MAGAZINE_STAT_USABLE, in_use)\n", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "    store_i64(magazine, MAGAZINE_STAT_REQUESTED, requested)\n", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "    store_i64(ptr, 8, poison)\n", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "state - 1", "state"),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "    store_ptr(ptr, 0, following)\n", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", "    if count >= OBJECT_MAGAZINE_SMALL_LIMIT:\n        return 0\n", ""),
    (ALLOCATOR, "pcc_allocator_free_small_alone", " or ptr_is_null(load_ptr(magazine, MAGAZINE_TRACE)) == 0", ""),
    # Another cell, which the cache has at the same place.
    (ALLOCATOR, "pcc_allocator_free_small_alone", " or load_i64(global_addr(\"pcc_allocator_exact_object_cache\"), object_slot) != object_bits", ""),
])
def test_a_shorter_way_is_refused(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_lone_death.translate(runtime_with(tmp_path, name, function, old, new)))
