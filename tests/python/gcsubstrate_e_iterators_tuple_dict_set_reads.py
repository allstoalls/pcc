"""Iterator, tuple, dict and set rooted reads with callback-relocation owner reloads.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
from _gc_substrate_common import *  # noqa: F401,F403


def test_py_obj_next_roots_internal_iterator_state_across_call_and_equality():

    py_source = (RUNTIME_DIR / "py" / "py_iter.py").read_text(encoding="utf-8")
    py_body = py_source.split("def py_obj_next(it_obj):", 1)[1].split(
        '@c_abi_export("py_enumerate_list")', 1
    )[0]
    # The sentinel comparison may run user code; the iterator state is read
    # back from its slot afterwards and the sentinel released after it.
    eq_at = py_body.index("is_stop: int = py_obj_eq(")
    assert py_body.index("py_decref(load_ptr(sentinel_slot, 0))", eq_at) > eq_at
    done_at = py_body.index("store_i64(it_obj, 24, -2)", eq_at)
    assert py_body.rindex("load_ptr(it_slot, 0)", eq_at, done_at) < done_at


def test_tuple_method_scans_share_rooted_callback_and_owned_element_cleanup():

    py_source = (RUNTIME_DIR / "py" / "py_tuple.py").read_text(encoding="utf-8")
    py_scan = py_source.split("def _tuple_method_scan(", 1)[1].split(
        '@c_abi_export("py_tuple_count")', 1
    )[0]
    eq_at = py_scan.index("equal: int = py_obj_eq(")
    assert py_scan.index("py_decref(element)", eq_at) > eq_at


def test_dict_get_contains_use_rooted_restartable_hash_equality_lookup():
    # dict, key, value and the equality candidate are all rooted.

    py_source = (RUNTIME_DIR / "py" / "py_dict.py").read_text(encoding="utf-8")
    py_read = py_source.split("def _dict_rooted_op(", 1)[1].split(
        "def _rehash_find_empty_slot", 1
    )[0]
    hash_at = py_read.index("hash_val: int = py_obj_hash(key)")
    eq_at = py_read.index("equal = py_obj_eq(entry_key, key)")
    assert hash_at < eq_at
    assert "if stable == 0:" in py_read


def test_set_contains_uses_rooted_restartable_hash_equality_lookup():

    py_source = (RUNTIME_DIR / "py" / "py_set.py").read_text(encoding="utf-8")
    py_read = py_source.split(
        "def _set_lookup_rooted(s, item, mode: int, hash_val: int, "
        "hash_known: int) -> int:",
        1,
    )[1].split("def _rehash_find_empty_slot", 1)[0]
    # The legacy ABI now enters the same leased lookup as variadic methods.
    assert "return _set_scalar_rooted(s, item, mode, hash_val, hash_known)" in py_read
    scalar = py_source.split("def _set_scalar_rooted(", 1)[1].split("def _set_pop_owned(", 1)[0]
    # Before it, a tagged int or an exact str has one transaction without a callback.
    held = scalar.index("_set_hold_binary_operands(")
    guard = scalar.index("if hash_known == 0:", held)
    hashed = scalar.index("hash_value = py_obj_hash(_set_call_load(slots, 7))", guard)
    lookup = scalar.index("_set_call_lookup(slots, tokens, 0, hash_value, mode)", hashed)
    assert held < guard < hashed < lookup
    core = py_source.split("def _set_call_lookup(", 1)[1].split("def _set_call_bulk_register", 1)[0]
    candidate = core.index("_set_call_copy_prepare(")
    unlock = core.index("_set_graph_table_unlock(", candidate)
    eq = core.index("py_obj_eq(_set_call_load(slots, 9), _set_call_load(slots, 7))", unlock)
    lock = core.index("_set_graph_table_lock(", eq)
    stable = core.index("load_i64(entries, capacity * 16) != version", lock)
    assert candidate < unlock < eq < lock < stable


def test_set_remove_commits_tombstone_and_size_before_decref_finish():

    py_source = (RUNTIME_DIR / "py" / "py_set.py").read_text(encoding="utf-8")
    py_remove = py_source.split("def _set_remove_rooted_slot(", 1)[1].split(
        "def _set_lookup_rooted", 1
    )[0]
    plan = py_remove.index("pcc_gc_store_ptr_plan_init")
    lock = py_remove.index("_set_graph_table_lock(", plan)
    commit = py_remove.index("pcc_gc_store_ptr_plan_commit_sentinel_aware_locked", lock)
    size = py_remove.index('atomic_store_i64(s, 16, size - 1, "release")', commit)
    unlock = py_remove.index("_set_graph_table_unlock(", size)
    finish = py_remove.index("pcc_gc_store_ptr_plan_finish", unlock)
    assert plan < lock < commit < size < unlock < finish


def test_set_add_commits_key_hash_and_counters_under_graph_lock():

    py_source = (RUNTIME_DIR / "py" / "py_set.py").read_text(encoding="utf-8")
    lookup = py_source.split("def _set_call_lookup(", 1)[1].split("def _set_call_bulk_register(", 1)[0]
    lock = lookup.index("_set_graph_table_lock(")
    prepare = lookup.index("_set_call_insert_prepare(", lock)
    unlock = lookup.index("_set_graph_table_unlock(", prepare)
    finish = lookup.index("_set_call_insert_finish(", unlock)
    assert lock < prepare < unlock < finish
    insert = py_source.split("def _set_call_insert_prepare(", 1)[1].split("def _set_call_insert_finish(", 1)[0]
    plan = insert.index("pcc_gc_store_ptr_plan_init")
    commit = insert.index("pcc_gc_store_ptr_plan_commit_sentinel_aware_locked(", plan)
    entry_hash = insert.index("store_i64(entries, position * 16, hash_value)", commit)
    size = insert.index('atomic_store_i64(s, 16, load_i64(s, 16) + 1, "release")', entry_hash)
    fill = insert.index("store_i64(s, 32, load_i64(s, 32) + 1)", size)
    assert plan < commit < entry_hash < size < fill
    assert "_set_graph_table_unlock(" not in insert[:fill]



def test_strict_cext_managed_dealloc_flag_matches_public_bit62_abi():
    sources = [
        RUNTIME_DIR / "py" / "py_capi_contextvar_runtime.py",
        RUNTIME_DIR / "py" / "py_capi_seqiter_runtime.py",
        RUNTIME_DIR / "py" / "py_capi_slice_runtime.py",
    ]
    for path in sources:
        source = path.read_text(encoding="utf-8")
        assert "4611686018427387904" in source
        assert "0x1000000" not in source
    fake_python = (
        REPO_ROOT / "utils" / "fake_libc_include" / "Python.h"
    ).read_text(encoding="utf-8")
    assert "#define PCC_TPFLAGS_MANAGED_DEALLOC (1UL << 62)" in fake_python
