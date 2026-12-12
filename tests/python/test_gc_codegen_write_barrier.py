from __future__ import annotations

from pathlib import Path
import os
import subprocess
import textwrap


REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_SRC = REPO_ROOT / "pcc" / "runtime" / "src"
RUNTIME_PY = REPO_ROOT / "pcc" / "runtime" / "py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _body(filename, name):
    import ast
    text = _read(RUNTIME_PY / filename)
    node = next(node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef) and node.name == name)
    return ast.get_source_segment(text, node)


def _order(body, *steps):
    index = 0
    for step in steps:
        position = body.find(step, index)
        assert position >= 0, (step, body)
        index = position + len(step)


def test_capi_internal_owner_slots_follow_gc_slot_contract():
    """C oracle and production pcc-Python owners share one slot contract."""

    type_expectations = {
        "pcc_capi_contextvar_type": (
            "pcc_capi_contextvar_traverse",
            "pcc_capi_contextvar_dealloc",
        ),
        "pcc_capi_seqiter_type": (
            "pcc_capi_seqiter_traverse",
            "pcc_capi_seqiter_dealloc",
        ),
        "pcc_capi_slice_obj_type": (
            "pcc_capi_slice_traverse",
            "pcc_capi_slice_dealloc",
        ),
    }

    production_expectations = {
        RUNTIME_PY / "py_capi_contextvar_runtime.py": (
            "pcc_capi_visit_slot(ptr_add(obj, 32), visit, arg)",
            "pcc_capi_visit_slot(ptr_add(obj, 40), visit, arg)",
            "pcc_gc_store_ptr(obj, ptr_add(obj, 32), def_obj)",
            "pcc_gc_load_ptr(var, ptr_add(var, 40))",
            "pcc_gc_load_ptr(var, ptr_add(var, 32))",
            "pcc_gc_store_ptr(self, ptr_add(self, 40), previous)",
        ),
        RUNTIME_PY / "py_capi_seqiter_runtime.py": (
            "pcc_capi_visit_slot(ptr_add(obj, 24), visit, arg)",
            "pcc_gc_store_ptr(obj, ptr_add(obj, 24), seq)",
            "pcc_gc_load_ptr(obj, ptr_add(obj, 24))",
        ),
        RUNTIME_PY / "py_capi_slice_runtime.py": (
            "pcc_capi_visit_slot(ptr_add(obj, 24), visit, arg)",
            "pcc_capi_visit_slot(ptr_add(obj, 32), visit, arg)",
            "pcc_capi_visit_slot(ptr_add(obj, 40), visit, arg)",
            "pcc_gc_store_ptr(obj, ptr_add(obj, 24), start)",
            "pcc_gc_store_ptr(obj, ptr_add(obj, 32), stop)",
            "pcc_gc_store_ptr(obj, ptr_add(obj, 40), step)",
            "pcc_gc_load_ptr(r, ptr_add(r, 24))",
            "pcc_gc_load_ptr(r, ptr_add(r, 32))",
            "pcc_gc_load_ptr(r, ptr_add(r, 40))",
        ),
    }
    for path, needles in production_expectations.items():
        source = _read(path)
        for needle in needles:
            assert needle in source, f"{path.name} missing {needle!r}"


def test_tls_exception_accessors_preserve_nonmoving_borrowed_reference():
    from tests.python.runtime_body_model import load_functions
    for value in (0, 35, 8192):
        ns = dict(py_tls_exc_get=lambda: value, ptr_eq=lambda a,b: a == b,
                  ptr_is_null=lambda p: p == 0)
        load_functions(RUNTIME_PY / "py_exc_tls.py", {"_resolve_current_exception", "py_current_exception"}, ns, local_helpers=False)
        assert ns["py_current_exception"]() == value
    for name in ("py_clear_exception", "_take_pending_exception", "py_raise_rooted"):
        assert "_resolve_current_exception()" in _body("py_exc_tls.py",name)


def test_public_counted_store_publishes_before_releasing_displaced_value():
    _order(_body("py_obj.py","pcc_gc_store_ptr"), "old = load_ptr(slot, 0)", "ptr_eq(old, value)",
           "py_incref(value)", "store_ptr(slot, 0, value)", "py_decref(old)")


def test_list_reverse_permutes_owners_in_one_transaction():
    body = _body("py_list.py","_native_body_py_list_reverse")
    _order(body, "_list_lock(locked)", "while ", "store_ptr(", "store_ptr(", "_list_unlock(locked)")
    assert "py_decref(" not in body and "py_incref(" not in body


def test_hash_rehash_copies_owners_before_publishing_and_unlocks_before_free():
    # A set's rehash holds its table lock inside the graph lock and releases
    # both through _set_graph_table_unlock, which ends with the graph unlock.
    _order(_body("py_set.py", "_set_graph_table_unlock"),
           "_set_table_unlock(s)", "pcc_py_gc_minor_graph_unlock()")
    for filename, copy, publish, unlock in (
        ("py_set.py","store_ptr(new_entries, new_off + 8, key)", "store_ptr(s, 40, new_entries)",
         "_set_graph_table_unlock(s)"),
        ("py_dict.py","store_ptr(new_entries, new_off + DICTENTRY_VALUE_OFFSET, value)",
         "store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, new_entries)", "pcc_py_gc_minor_graph_unlock()"),
    ):
        body = _body(filename,"_rehash")
        _order(body, copy, publish, unlock, "free(old_entries)")
        assert "py_obj_eq" not in _body(filename,"_rehash_find_empty_slot")


def test_list_extend_publishes_only_initialized_owners_then_finishes_unlocked():
    body = _body("py_list.py","_list_extend_locked")
    _order(body,"_list_lock_pair(", "pcc_gc_store_ptr_plan_commit_locked(",
           "store_i64(a, PYLISTOBJECT_LENGTH_OFFSET, length + committed)", "_list_unlock_pair(",
           "pcc_gc_store_ptr_plan_finish(")


def test_list_growth_validates_old_storage_and_releases_it_after_publication():
    body = _body("py_list.py","_grow_if_needed")
    assert "realloc(" not in body
    _order(body,"_list_unlock(locked)","new_items = malloc(","_list_lock(locked)",
           "ptr_eq(load_ptr(l, PYLISTOBJECT_ITEMS_OFFSET), old_items)", "memmove(new_items, old_items,",
           "store_ptr(l, PYLISTOBJECT_ITEMS_OFFSET, new_items)","_list_unlock(locked)","free(old_items)")


def test_list_growth_callers_revalidate_and_retain_child_before_publishing_length():
    caller = _body("py_list.py","_native_body_py_list_append")
    _order(caller, "_append_existing_capacity_gc0(", "_append_rooted(")
    for name in ("_append_existing_capacity_gc0","_append_grow_gc0"):
        body = _body("py_list.py",name)
        _order(body, "_list_lock(locked)", "_append_mode_admitted_locked()", "load_ptr(list_slot, 0)",
               "pcc_gc_init_admitted_ptr_locked(", "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)",
               "_list_unlock(locked)")


def test_list_get_pop_reverse_use_callback_free_graph_transactions():
    _order(_body("py_list.py","_list_get_gc0"),"_list_lock(lst)","pcc_gc_try_init_ptr_locked(cell, source)","_list_unlock(lst)")
    _order(_body("py_list.py","_native_body_py_list_pop"), "_list_lock(", "pcc_gc_load_ptr(", "memmove(",
           "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET", "_list_unlock(")
    body = _body("py_list.py","_native_body_py_list_reverse")
    assert "py_obj_eq(" not in body and "py_decref(" not in body


def test_list_equality_callbacks_run_unlocked_and_remove_reloads_current_index():
    scan = _body("py_list.py","_list_equality_scan")
    _order(scan, "_list_scan_simple_locked(", "_list_eq_at_callback(")
    callback = _body("py_list.py","_list_eq_at_callback")
    _order(callback, "_list_lock(", "_list_unlock(", "py_obj_eq(")
    remove = _body("py_list.py","_native_body_py_list_remove")
    _order(remove, "_list_eq_at_callback(", "_list_lock(locked)", "load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)",
           "if index < length:", "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length - 1)",
           "_list_unlock(locked)", "py_decref(candidate)")


def test_list_clear_publishes_empty_before_split_decref_tails():
    _order(_body("py_list.py","_native_body_py_list_clear"),
           "_list_lock(", "pcc_gc_store_ptr_plan_commit_locked(", "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, 0)",
           "_list_unlock(", "pcc_gc_store_ptr_plan_finish(")


def test_list_delete_slice_converts_bounds_before_locked_compaction_and_decref_tails():
    _order(_body("py_list.py","_native_body_py_list_del_slice"), "step_v = py_obj_index_i64(step)",
           "_list_lock(locked)", "pcc_gc_store_ptr_plan_commit_locked(", "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, dst)",
           "_list_unlock(locked)", "pcc_gc_store_ptr_plan_finish(")


def test_list_set_slice_snapshots_then_publishes_whole_payload_before_decref_tails():
    _order(_body("py_list_set_slice.py","_set_slice_transaction"), "step_v = py_obj_index_i64(step)",
           "_snapshot_set_slice_replacement(replacement)", "_list_lock(locked)", "pcc_gc_retain_plan_prepare_locked(",
           "pcc_gc_store_ptr_plan_commit_locked(", "store_ptr(lst, 32, new_items)", "_list_unlock(locked)",
           "pcc_gc_retain_plan_finish(", "pcc_gc_store_ptr_plan_finish(")
