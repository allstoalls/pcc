"""All empty dicts share one table that nothing changes or frees: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import dict_tables_source, extract_dict_tables
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(dict_tables_source.__file__).parent
DICTS, DEALLOC, SWEEP, SNAPSHOT = NAMES = extract_dict_tables.FILES


def runtime_with(folder, name, old, new, function=None):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    start = text.index(f"\ndef {function}(") if function else 0
    end = text.find("\n\n\n", start) if function else len(text)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    for other in NAMES:
        if other != name:
            (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def checked_with(source, claims=None):
    session = Session()
    session._check_source("<dict_tables_source>", "pcc.proof.dict_tables_source", source)
    session._check_source(str(PROOF / "dict_tables.py"), "pcc.proof.dict_tables", (PROOF / "dict_tables.py").read_text("utf-8"))
    if claims:
        session._check_source("<claims>", "claims", claims)


CLAIMS = '''
from pcc.proof.dict_tables import Operation, an_entry, done_by, never_back, no_room, shared_are_spared, spared
from pcc.proof.dict_tables_source import entries_at, first_capacity, rehash_declines, room_in_dict_put_run, room_of, shared_capacity, shared_used
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def spares_them(operation: Operation) -> Eq[spared(done_by(operation, 1)), True]:
    return shared_are_spared(operation)


def a_copy_has_no_room() -> Eq[room_in_dict_put_run(1, 1), False]:
    return no_room().right.right


def more_than_one(asked: Nat, capacity: Nat, own: Eq[1 < capacity, True]) -> Eq[1 < first_capacity(asked), True]:
    return never_back(asked, capacity, own).left.left


def and_so_on(asked: Nat, capacity: Nat, own: Eq[1 < capacity, True]) -> Eq[True if rehash_declines(asked, capacity) else 1 < asked, True]:
    return never_back(asked, capacity, own).right


def inside(capacity: Nat, i: Nat, there: Eq[i < capacity, True]) -> Eq[entries_at(capacity) + i * 24 + 24 <= room_of(capacity), True]:
    return an_entry(capacity, i, there)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "dict_tables_source.py").read_text("utf-8") == extract_dict_tables.translate(), (
        "run python -m pcc.proof.extract_dict_tables > pcc/proof/dict_tables_source.py and repair the proof"
    )


def test_the_proof_checks_with_the_translation():
    checked_with(extract_dict_tables.translate(), CLAIMS)


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # A new dict with room for one entry would write it to the shared words.
    (DICTS, "py_dict_new", "_DICT_NO_TABLES, 1)", "_DICT_NO_TABLES, 0)"),
    (DICTS, "_dict_insert_fast0", "ei >= capacity", "ei > capacity"),
    (DICTS, "_dict_insert_rooted_slot", "and entries_used < capacity", "and entries_used <= capacity"),
    (DICTS, "_dict_put_run", "* 2) // 3", "* 3) // 3"),
    # An index slot with an entry, or one that was removed, sends the probe on.
    (DICTS, None, '"pcc_dict_no_tables", -1, 0,', '"pcc_dict_no_tables", 0, 0,'),
    (DICTS, None, '"pcc_dict_no_tables", -1, 0, 0, 0, 0)', '"pcc_dict_no_tables", -1, 0, 0, 0)'),
    # The first own tables would look like the shared ones.
    (DICTS, None, "_FIRST_CAPACITY = 8\n", "_FIRST_CAPACITY = 1\n"),
    # Whatever frees tables or empties them where they are.
    (DICTS, "_rehash", "    if load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:\n        return _dict_first_tables(d, new_capacity)\n", ""),
    (DICTS, "_dict_take_tables", "if taken != 0 and old_capacity != _DICT_NO_TABLES:", "if taken != 0:"),
    (DICTS, "_dict_clear_small_locked", "    if capacity == _DICT_NO_TABLES:\n        return 0\n", ""),
    (DEALLOC, "py_dealloc_dict",
     "    if load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) == _DICT_NO_TABLES:\n        pcc_gc_free_object_memory(o)\n        return\n", ""),
    (SWEEP, "pcc_gc_clear_container_metadata", "        if load_i64(obj, 24) == _DICT_NO_TABLES:\n            return\n", ""),
    (SNAPSHOT, "_dict_storage_snapshot_add", "    if capacity == _DICT_NO_TABLES:\n        return 0\n", ""),
    # The entries would end behind the memory, or begin in the generation.
    (DICTS, "_tables_room", "* (8 + DICTENTRY_SIZE) + 8", "* (8 + DICTENTRY_SIZE)"),
    (DICTS, "_tables_entries", "capacity * 8 + 8", "capacity * 8"),
])
def test_a_change_of_the_shared_tables_does_not_check(tmp_path, name, function, old, new):
    folder = runtime_with(tmp_path, name, old, new, function)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_dict_tables.translate(folder))


def test_a_writer_that_is_not_listed_is_refused(tmp_path):
    folder = runtime_with(
        tmp_path, DICTS, "def _maybe_grow(d) -> int:\n",
        "def _forget(d) -> None:\n    store_i64(load_ptr(d, PYDICTOBJECT_INDICES_OFFSET), 0, -1)\n\n\ndef _maybe_grow(d) -> int:\n")
    with pytest.raises(Unsupported, match="_forget"):
        extract_dict_tables.translate(folder)


def test_all_files_have_the_same_mark(tmp_path):
    folder = runtime_with(tmp_path, SWEEP, "_DICT_NO_TABLES = 1", "_DICT_NO_TABLES = 2")
    with pytest.raises(Unsupported, match="_DICT_NO_TABLES"):
        extract_dict_tables.translate(folder)
