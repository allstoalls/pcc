from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline
from tests.owned_c_execution import COMPILER_SUPPORT, run_assembler


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
STRICT_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_cycle_collector.py"
MANAGED_SOURCE = RUNTIME_DIR / "py" / "py_obj_gc.py"
MAKEFILE = RUNTIME_DIR / "Makefile"
OWNED_SYMBOLS = {
    "pcc_gc_cycle_filter_exported_views",
    "pcc_gc_cycle_prepare_memoryview_exports",
    "pcc_gc_cycle_retain_exported_views",
    "pcc_gc_cycle_retain_external_buffer_views",
    "pcc_gc_cycle_ignore_value_edge",
    "pcc_gc_cycle_rearm_raw_weak_candidates",
    "pcc_gc_cycle_recheck_batch_mode",
    "pcc_gc_cycle_settle_value_only_clear",
    "pcc_gc_cycle_settle_managed_buffers",
    "pcc_gc_cycle_pending_managed_buffer",
    "pcc_gc_cycle_managed_buffer_views_admitted",
    "pcc_gc_cycle_close_managed_buffer_views",
    "pcc_gc_cycle_open_deferred_drops",
    "pcc_gc_cycle_close_deferred_drops",
    "pcc_gc_defer_last_drop",
    "pcc_gc_cycle_drain_deferred_drops",
    "pcc_gc_cycle_subset_node",
    "pcc_gc_cycle_subset_prepare",
    "pcc_gc_cycle_subset_finish",
    "pcc_gc_cycle_subset_recompute",
    "pcc_gc_cycle_collect_candidates",
    "pcc_gc_cycle_collect_impl",
    "pcc_gc_cycle_is_weak_candidate",
    "pcc_gc_cycle_dealloc_unreachable",
    "pcc_gc_cycle_mark_cext_survivor",
    "pcc_gc_cycle_release_survivor",
    "pcc_gc_cycle_mapped_root_count",
    "pcc_gc_cycle_mark_root_slot",
    "pcc_gc_cycle_mark_root_slots",
    "pcc_gc_cycle_mark_runtime_roots",
    "pcc_gc_cycle_maybe_finalize_unreachable",
    "pcc_gc_cycle_pending_finalizer_index",
    "pcc_gc_cycle_settle_late_finalizers",
    "pcc_gc_cycle_capture_callback_holds",
    "pcc_gc_cycle_revalidate_callback_holds",
    "pcc_gc_cycle_append_dropped_holds",
    "pcc_gc_cycle_recheck_batch",
    "pcc_gc_cycle_recompute_reachability",
    "pcc_gc_cycle_visit_mapped_root_slots",
    "pcc_gc_cycle_visit_scheduler_root_slots",
    "py_gc_collect",
}
OWNED_TLS = {"pcc_gc_deferred_drop_scope"}
# Whether that scope is open, for the only thread.
OWNED_WORDS = {"pcc_last_drops_deferred"}
RAW_IMPORTS = {
    # Authenticated external buffer leases are roots before resource settlement.
    "pcc_capi_buffer_lease_head",
    "pcc_gc_cycle_is_unreachable",
    "pcc_capi_cext_clear_pending",
    "pcc_capi_managed_buffer_take",
    "pcc_capi_managed_buffer_drop_record",
    "pcc_py_gc_minor_graph_lock_depth",
    "pcc_capi_clear_cext_object",
    "pcc_capi_visit_cext_object_edges",
    "pcc_gc_cycle_cext_edge_mode",
    "py_weakref_clear_gc0_candidates_open",
    "pcc_thread_owns_stopped_world",
    "pcc_class_del_defined_count",
    "pcc_gc_tracking_young_bit",
    "pcc_gc_tracked_materialize",
    "pcc_gc_tracked_count_flush",
    "pcc_platform_abort",
    "pcc_thread_world_reacquire_held",
    "pcc_thread_world_release_held",
    "py_decref",
    "py_incref",
    "py_user_del_pending",
    # An unreachable extension object's tp_finalize, in the same window.
    "pcc_capi_cext_finalize_pending",
    "pcc_capi_finalize_cext_object",
    "py_weakref_queue_gc0_batch",
    "py_weakref_run_queued_callbacks",
    "pcc_gc_tracking_flag_mode",
    "pcc_gc_tracking_materialized",
    "pcc_gc_tracked_dematerialize",
    "pcc_gc_cycle_subset_active",
    "pcc_gc_cycle_subset_pairs",
    "pcc_gc_cycle_subset_count",
    "py_gc_index_find",
    "pcc_gc_reclaim_retired_index_tables",
    "free",
    "malloc",
    "pcc_capi_dealloc_cext_object",
    "pcc_capi_cext_release_hold",
    "pcc_gc_cycle_direct_dispose_tag",
    "pcc_capi_is_cext_type_tag",
    "pcc_gc_cycle_clear_referents",
    "pcc_gc_cycle_mark_reachable",
    "pcc_gc_cycle_visit_subtract",
    # Mapped native roots use the runtime's atomic pointer load.
    "pcc_gc_continuation_root_head",
    "pcc_gc_default_table_lock",
    "pcc_gc_default_table_unlock",
    "pcc_gc_default_table_release_held",
    "pcc_gc_default_table_reacquire_held",
    "pcc_gc_default_unlink_tracked_node",
    "pcc_gc_frame_head",
    "pcc_gc_note_object_freeing",
    "pcc_gc_scheduler_root_head",
    # Every mutator's mapped stack frames (a13c5b4a1), walked only while
    # GC0's frame roots are on.
    "pcc_gc_visit_native_root_frames",
    "pcc_resume_world",
    "pcc_platform_monotonic_us",
    "pcc_gc_record_collection_stw_pause",
    "pcc_stop_the_world",
    "pcc_thread_safepoint",
    "py_class_dealloc",
    "py_descriptor_dealloc",
    "py_dealloc_continuation",
    "py_dealloc_coroutine",
    "py_dealloc_dict",
    "py_dealloc_exc",
    "py_dealloc_file",
    "py_dealloc_float",
    "py_dealloc_func",
    "py_dealloc_gen",
    "py_dealloc_generic",
    "py_dealloc_int",
    "py_dealloc_iter",
    "py_dealloc_list",
    "py_dealloc_managed_buffer",
    "py_dealloc_memoryview",
    "py_dealloc_set",
    "py_dealloc_str",
    "py_dealloc_bytearray",
    "py_dealloc_task",
    "py_dealloc_tuple",
    "py_dealloc_described_layout",
    "py_dealloc_virtual_thread",
    "py_dealloc_vthread_channel",
    "py_dealloc_weakref",
    "py_gc_collecting",
    "py_gc_head",
    "py_gc_index_remove",
    "py_gc_tracked_count",
    "py_instance_dealloc",
    "py_user_del_dispatch",
    "py_weakref_invalidate",
    "py_weakref_clear_gc0_candidates",
    "pcc_memoryview_gc_has_exports",
    "pcc_memoryview_gc_prepare_clear",
    "pcc_thread_gc_release_hold",
}


def _exported_symbols(source: str) -> set[str]:
    return set(re.findall(r'@c_abi_export\("([^"]+)"\)', source))


def _compile_object(tmp_path: Path, emitter: str) -> Path:
    llvm_ir = tmp_path / ("freestanding_gc_cycle_collector_" + emitter + ".ll")
    pipeline.compile_python(
        str(STRICT_SOURCE),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    source = llvm_ir
    if emitter == "self":
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "freestanding_gc_cycle_collector.s"
        source.write_text(
            emit_self_asm(llvm_ir.read_text(encoding="utf-8")),
            encoding="utf-8",
        )
    obj = tmp_path / ("freestanding_gc_cycle_collector_" + emitter + ".o")
    result = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return obj


def test_collector_has_one_strict_source_owner():
    strict = STRICT_SOURCE.read_text(encoding="utf-8")
    managed = MANAGED_SOURCE.read_text(encoding="utf-8")
    makefile = MAKEFILE.read_text(encoding="utf-8")

    assert "__pcc_freestanding__ = True" in strict
    assert _exported_symbols(strict) == OWNED_SYMBOLS
    assert "py_gc_collect" not in _exported_symbols(managed)
    assert "freestanding_gc_cycle_collector" in makefile

    # High-level inspection remains managed; raw collection does not. The
    # cold live-heap diagnostics (0409a468b) are inspection too.
    assert _exported_symbols(managed) == {
        "py_gc_get_objects",
        "py_gc_get_referents",
        "py_gc_get_referrers",
        "pcc_gc_live_dict_storage_snapshot",
        "pcc_gc_live_managed_size_snapshot",
        "pcc_gc_live_48_header_snapshot",
    }
    assert "py_list_new = extern(" in managed
    assert "py_list_new = extern(" not in strict
    assert "py_list_append = extern(" not in strict


def test_collector_preserves_ordering_and_graph_contract():
    strict = STRICT_SOURCE.read_text(encoding="utf-8")
    collect = strict.split('@c_abi_export("py_gc_collect")', 1)[1]

    assert collect.index("pcc_stop_the_world()") < collect.index(
        "pcc_gc_default_table_lock()"
    )
    assert collect.index("pcc_gc_default_table_lock()") < collect.index(
        'atomic_store_i32(collecting_slot, 0, 1, "release")'
    )
    assert "pcc_gc_cycle_visit_subtract(" in strict
    assert "pcc_gc_cycle_mark_reachable(" in strict
    assert "pcc_gc_cycle_clear_referents(obj)" in collect
    assert collect.index("py_weakref_queue_gc0_batch(") < collect.index(
        "_maybe_finalize_unreachable("
    )
    assert collect.index("_maybe_finalize_unreachable(") < collect.index(
        "py_weakref_clear_gc0_candidates()"
    )
    assert collect.index("py_weakref_clear_gc0_candidates()") < collect.index(
        "py_weakref_invalidate(obj)"
    )
    assert collect.index("py_weakref_invalidate(obj)") < collect.index(
        "pcc_gc_cycle_clear_referents(obj)"
    )
    # A nested collector may borrow outer node cursors. Only the outermost
    # whole-table unlock owns draining dead-node storage.
    assert "pcc_gc_default_drain_deferred_nodes()" not in collect
    # Wrong-backend candidate calls leave before publishing collecting. The
    # admitted cleanup paths clear collecting before releasing either lock.
    admitted = collect[collect.index('atomic_store_i32(collecting_slot, 0, 1, "release")'):]
    assert admitted.index('atomic_store_i32(collecting_slot, 0, 0, "release")') < admitted.index(
        "pcc_gc_default_table_unlock()"
    )
    assert admitted.index("pcc_gc_default_table_unlock()") < admitted.index(
        "pcc_resume_world()"
    )


@pytest.mark.parametrize("emitter", ["llvm", "self"])
def test_collector_compiles_as_strict_object(tmp_path: Path, emitter: str):
    obj = _compile_object(tmp_path, emitter)
    undefined = subprocess.run(
        ["nm", "-u", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert undefined.returncode == 0, undefined.stdout + undefined.stderr
    assert {
        line.split()[-1].lstrip("_")
        for line in undefined.stdout.splitlines()
        if line.strip()
        # Mach-O reaches a thread's storage through dyld. LLVM clears memory with bzero on macOS.
    } - COMPILER_SUPPORT - {"tlv_bootstrap", "memset", "bzero"} == RAW_IMPORTS - {"memset"}

    symbols = subprocess.run(
        ["nm", "-g", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols.returncode == 0, symbols.stdout + symbols.stderr
    owners = [
        line
        for line in symbols.stdout.splitlines()
        if line.strip()
        and line.split()[-1].lstrip("_") == "py_gc_collect"
        and " U " not in line
    ]
    assert len(owners) == 1, owners
    defined = {
        line.split()[-1].lstrip("_")
        for line in symbols.stdout.splitlines()
        if line.strip() and " U " not in line
    }
    assert defined == OWNED_SYMBOLS | OWNED_TLS | OWNED_WORDS


def test_production_archive_uniquely_owns_collector(
    pcc_runtime_archive: Path,
):
    symbols = subprocess.run(
        ["nm", "-A", "-g", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols.returncode == 0, symbols.stdout + symbols.stderr
    owners = [
        line
        for line in symbols.stdout.splitlines()
        if line.strip()
        and line.split()[-1].lstrip("_") == "py_gc_collect"
        and " U " not in line
    ]
    assert len(owners) == 1, owners
    assert ":freestanding_gc_cycle_collector.o:" in owners[0]
    assert ":py_obj_gc.o:" not in owners[0]
