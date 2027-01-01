"""The only thread makes a small list on the short way as on the long one: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_list_birth, list_birth_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(list_birth_source.__file__).parent
SOURCE = (Path(RUNTIME) / extract_list_birth.FILE).read_text("utf-8")
MAKE = f"\ndef {extract_list_birth.MAKE}("


def checked_with(source):
    session = Session()
    session._check_source("<list_birth_source>", "pcc.proof.list_birth_source", source)
    session._check_source(str(PROOF / "list_birth.py"), "pcc.proof.list_birth", (PROOF / "list_birth.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source_and_the_proof_checks():
    translated = extract_list_birth.translate()
    assert (PROOF / "list_birth_source.py").read_text("utf-8") == translated, (
        "run python -m pcc.proof.extract_list_birth > pcc/proof/list_birth_source.py and repair the proof"
    )
    checked_with(translated)


@pytest.mark.parametrize(("old", "new"), [
    # The list would seem to have no room, or its items would be nowhere.
    ("            store_i64(made, PYLISTOBJECT_CAPACITY_OFFSET, 4)\n", ""),
    ("            store_i64(made, PYLISTOBJECT_CAPACITY_OFFSET, 4)\n", "            store_i64(made, PYLISTOBJECT_CAPACITY_OFFSET, 8)\n"),
    ("            store_ptr(made, PYLISTOBJECT_ITEMS_OFFSET, inline_items)\n", ""),
    # A cycle through it would stay for ever.
    ("            py_gc_track(made)\n", ""),
    # NULL without an error, as there is no memory.
    ("        if ptr_is_null(made) == 0:\n", "        if ptr_is_null(made) != 0:\n            return made\n        if ptr_is_null(made) == 0:\n"),
    # Another thread may ask for a collection between the cell and the return.
    ("initial_capacity <= 4 and pcc_gc_counts_alone() != 0\n            and ", "initial_capacity <= 4\n            and "),
    # Five items do not fit.
    ("initial_capacity <= 4 and", "initial_capacity <= 5 and"),
    # The place behind the cell would be that of another object.
    ("\n            and load_i32(global_addr(\"pcc_gc_list_container_mode\"), 0) != 0):", "):"),
    ("pcc_gc_alloc(PYLISTOBJECT_SIZE + 4 * C_POINTER_SIZE, PY_TYPE_LIST, 0)", "pcc_gc_alloc(PYLISTOBJECT_SIZE, PY_TYPE_LIST, 0)"),
])
def test_another_way_is_refused(tmp_path, old, new):
    start = SOURCE.index(MAKE)
    end = SOURCE.index("\n\n\n", start)
    body = SOURCE[start:end]
    assert body.count(old) == 1
    (tmp_path / extract_list_birth.FILE).write_text(SOURCE[:start] + body.replace(old, new) + SOURCE[end:], "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_list_birth.translate(str(tmp_path)))
