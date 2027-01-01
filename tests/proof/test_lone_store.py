"""A store in a process with one thread does what the ordinary store does: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_lone_store, lone_store_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(lone_store_source.__file__).parent
OBJ, CLASS, OPERATIONS = NAMES = extract_lone_store.FILES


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
    assert (PROOF / "lone_store_source.py").read_text("utf-8") == extract_lone_store.translate(), (
        "run python -m pcc.proof.extract_lone_store > pcc/proof/lone_store_source.py and repair the proof"
    )


def checked_with(source):
    session = Session()
    session._check_source("<lone_store_source>", "pcc.proof.lone_store_source", source)
    session._check_source(str(PROOF / "lone_store.py"), "pcc.proof.lone_store", (PROOF / "lone_store.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_lone_store.translate())


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # The slot would share a reference with somebody.
    (OBJ, "pcc_gc_store_alone", "            store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)\n", ""),
    # A finalizer of the old value would find it in the slot.
    (OBJ, "pcc_gc_store_alone", "    _let_go_alone(old)\n    return 1", "    _let_go_alone(old)\n    store_ptr(slot, 0, value)\n    return 1"),
    (OBJ, "pcc_gc_clear_root", "        store_ptr(slot, 0, null())\n        _let_go_alone(old)\n", "        _let_go_alone(old)\n        store_ptr(slot, 0, null())\n"),
    # An old value that nobody else has would stay.
    (OBJ, "_let_go_alone", "if left > 1:", "if left > 0:"),
    (OBJ, "_let_go_alone", "    _end_alone(old)", "    return"),
    (OBJ, "pcc_gc_clear_root", "        _let_go_alone(old)\n", ""),
    (OBJ, "pcc_gc_clear_root", "    _pcc_gc_store_root_counted(slot, null())", "    store_ptr(slot, 0, null())"),
    # A borrowed value would be let go of, or an owned one stay.
    (OBJ, "pcc_gc_clear_owned_root", "    if owned != 0:\n        pcc_gc_clear_root(slot)", "    pcc_gc_clear_root(slot)"),
    (OBJ, "pcc_gc_clear_owned_root", "if owned != 0:", "if owned == 0:"),
    # An immortal object would lose counts.
    (OBJ, "_let_go_alone", "        if (load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:\n            return\n", ""),
    # A type that py_incref looks at would only be counted, a dying object too.
    (OBJ, "pcc_gc_store_alone", "tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)\n        ):\n            return 0", "tag >= PY_TYPE_USER)\n        ):\n            return 0"),
    (OBJ, "pcc_gc_store_alone", "            if count < 0:\n                return 0\n", ""),
    # Half a store before the ordinary one.
    (OBJ, "pcc_gc_store_alone", "    if is_tagged_int(value) == 0 and", "    store_ptr(slot, 0, value)\n    if is_tagged_int(value) == 0 and"),
    (OBJ, "pcc_gc_store_root", "if pcc_gc_counts_alone() != 0 and (", "if ("),
    # A count that is not the one before.
    (OBJ, "py_decref", "        _let_go_alone(o)\n        return\n", "        return\n"),
    (OBJ, "py_incref", "    if pcc_gc_retain_alone(o) != 0:\n        return\n", "    if pcc_gc_retain_alone(o) == 0:\n        return\n"),
    # A hook, a descriptor, a dict with the fields or another class would be passed over.
    (CLASS, "_field_store_alone", "    if ptr_is_null(_instance_fields_dict(inst, cls)) == 0:\n        return 0\n", ""),
    (CLASS, "_field_store_alone", "idx * C_POINTER_SIZE), name) == 0:\n        return 0", "idx * C_POINTER_SIZE), name) != 0:\n        return 0"),
    (CLASS, "_field_assign", " and _other_field(cls, idx, name) != 0:\n        return _assign_elsewhere(inst, value, name)", " and idx < 0:\n        return _assign_elsewhere(inst, value, name)"),
    (CLASS, "py_instance_assign_field_named", "_field_store_alone(inst, idx, value, name)", "_field_store_alone(inst, idx, value, null())"),
    (CLASS, "_field_store_alone", "if seen != 0 and (", "if seen == 0 and ("),
    (CLASS, "_field_store_alone", "    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET):\n        return 0\n", ""),
    (CLASS, "_field_store_alone", "tag < PY_TYPE_USER_CLASS_START or ", ""),
    (CLASS, "pcc_class_attr_store_alone", "\n            or ptr_is_null(_instance_fields_dict(inst, cls)) == 0", ""),
    # The word of a data descriptor is no number of a field.
    (CLASS, "pcc_class_attr_store_alone", " or load_i32(entry, 12) != _ATTR_RES_FIELD", ""),
    (CLASS, "pcc_class_attr_store_alone", "site, 2)", "site, 0)"),
    # The mark would say more than what was asked.
    (CLASS, "pcc_class_attr_res_note_store", "_class_may_hook_stores(cls) == 0 and ", ""),
    (CLASS, "pcc_class_attr_res_note_store", " and _instance_exc_member(cls, name) == 0", ""),
    (CLASS, "pcc_class_attr_res_note_store", " or (\n            load_i32(entry, 12) != _ATTR_RES_FIELD and load_i32(entry, 12) != _ATTR_RES_DATA_DESCRIPTOR)", ""),
    (OPERATIONS, "_instance_store", "    if refused <= 0:\n        return refused\n", ""),
    (OPERATIONS, "_instance_store", "    if stored <= 0:\n        return stored\n", ""),
    # The ordinary way does more.
    (CLASS, "_field_assign", "    if not _ptr", "    pcc_thread_safepoint()\n    if not _ptr"),
])
def test_another_way_is_refused(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_lone_store.translate(runtime_with(tmp_path, name, function, old, new)))
