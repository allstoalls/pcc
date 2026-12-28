"""The method table of a class never has an attribute that the class let go: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import class_table_source, extract_class_table
from pcc.proof.extract_sole_thread import RUNTIME
from pcc.proof.session import CheckError, Session

PROOF = Path(class_table_source.__file__).parent
CLASSES, SPECIAL, SPACE = "py_class.py", "py_class_special.py", "freestanding_class_namespace.py"


def checked_with(source, model=None):
    session = Session()
    session._check_source("<class_table_source>", "pcc.proof.class_table_source", source)
    session._check_source(str(PROOF / "class_table.py"), "pcc.proof.class_table", model or (PROOF / "class_table.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "class_table_source.py").read_text("utf-8") == extract_class_table.translate(), (
        "run python -m pcc.proof.extract_class_table > pcc/proof/class_table_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.class_table import Move, Name, a_record_that_holds, run, table_follows
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def in_the_table(space: Nat, moves: list[Move]) -> Eq[
    run(Name(space, True, space, False, 0, False), moves).table == run(Name(space, True, space, False, 0, False), moves).space
    if run(Name(space, True, space, False, 0, False), moves).entry else True, True
]:
    return table_follows(space, moves)


def in_a_record(space: Nat, moves: list[Move]) -> Eq[
    run(Name(space, True, space, False, 0, False), moves).seen == run(Name(space, True, space, False, 0, False), moves).space
    if run(Name(space, True, space, False, 0, False), moves).fresh else True, True
]:
    return a_record_that_holds(space, moves)
'''


def test_the_theorems_say_that_the_class_has_the_attribute():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("old, new", [
    # The table follows after the namespace's transaction, as it once did.
    ("return Name(value, keeps_an_entry(entry, function), value, False, seen, False)", "return Name(value, entry, table, False, seen, False)"),
    # The epoch does not change in it.
    ("return Name(value, keeps_an_entry(entry, function), value, False, seen, False)", "return Name(value, keeps_an_entry(entry, function), value, begun, seen, fresh)"),
    # A thread enters what it bound without asking whether another has bound the name since.
    ("value, value == space and function)\n                case Begin", "value, function)\n                case Begin"),
], ids=["later", "epoch", "unasked"])
def test_the_theorems_reject_a_runtime_that_can_name_a_dead_attribute(old, new):
    model = (PROOF / "class_table.py").read_text("utf-8")
    assert model.count(old) == 1
    with pytest.raises(CheckError):
        checked_with((PROOF / "class_table_source.py").read_text("utf-8"), model.replace(old, new))


def runtime_with(folder, name, old, new):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    for other in Path(RUNTIME).glob("*.py"):
        if other.name != name:
            (folder / other.name).symlink_to(other)
    (folder / name).write_text(text.replace(old, new), "utf-8")
    return str(folder)


ALONE = "    if ptr_is_null(payload) == 0 and load_i32(entry, 8) == _class_attr_cache_epoch() and pcc_gc_retain_alone(payload) != 0:\n        return payload\n"
FOLLOW = "    if follow != 0 and status == 0:\n        status = _class_method_alias_follow_locked(cls, name, value)\n"


@pytest.mark.parametrize("name, old, new, title", [
    (CLASSES, FOLLOW, "", "written_together"),
    (CLASSES, FOLLOW + "    _bump_class_attr_cache_epoch()\n    pcc_py_gc_minor_graph_unlock()\n",
     "    _bump_class_attr_cache_epoch()\n    pcc_py_gc_minor_graph_unlock()\n" + FOLLOW, "written_together"),
    (CLASSES, "_class_attr_exchange(cls, name, null(), displaced, 1)", "_class_attr_exchange(cls, name, null(), displaced, 1) + 0", "written_together"),
    (CLASSES, "    if ptr_eq(current, value) != 0:\n        if _class_method_alias_follow_locked", "    if True:\n        if _class_method_alias_follow_locked", "enters_under_the_lock"),
    # A write between the lookup and this read would go unseen.
    (SPECIAL, "    store_i32(entry, 8, epoch)\n    store_i32(entry, 12, selection)\n", "    store_i32(entry, 8, _class_attr_cache_epoch())\n    store_i32(entry, 12, selection)\n", "epoch_before_the_lookup"),
    (CLASSES, "    if load_i32(entry, 8) == _class_attr_cache_epoch():\n        py_incref(payload)\n        held = payload\n    pcc_py_gc_minor_graph_unlock()\n",
     "    if load_i32(entry, 8) == _class_attr_cache_epoch():\n        held = payload\n    pcc_py_gc_minor_graph_unlock()\n    py_incref(held)\n", "checked_and_counted_together"),
    # The only thread needs no lock, but it has to ask the same and to know that it is the only one.
    (CLASSES, ALONE, ALONE.replace("load_i32(entry, 8) == _class_attr_cache_epoch() and ", ""), "checked_and_counted_together"),
    (CLASSES, ALONE, ALONE.replace("pcc_gc_retain_alone(payload) != 0:\n", "True:\n        py_incref(payload)\n"), "checked_and_counted_together"),
    # A lookup that writes back what it read can enter what a writer has taken out since.
    (CLASSES, "                            return load_ptr(methods, m_off + PYCLASSMETHOD_FUNC_OFFSET)\n",
     "                            func = load_ptr(methods, m_off + PYCLASSMETHOD_FUNC_OFFSET)\n                            store_ptr(methods, m_off + PYCLASSMETHOD_FUNC_OFFSET, func)\n                            return func\n", "nobody_else_enters"),
    (SPACE, "                store_ptr(methods, offset + PYCLASSMETHOD_FUNC_OFFSET, null())\n", "                pass\n", "nobody_else_enters"),
], ids=["no-follow", "after-the-lock", "other-call", "unasked", "late-epoch", "late-count", "alone-unasked", "alone-unsure", "write-back", "kept"])
def test_the_translation_sees_a_change_of_the_runtime(tmp_path, name, old, new, title):
    try:
        projected = extract_class_table.translate(runtime_with(tmp_path, name, old, new))
    except (extract_class_table.Unsupported, ValueError):
        return
    found = projected[projected.index(f"def {title}("):]
    assert "return False" in found[:found.index("\n    return ") + 20]
    with pytest.raises(CheckError):
        checked_with(projected)
