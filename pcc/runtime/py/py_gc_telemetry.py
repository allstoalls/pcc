"""GC telemetry split out from py_gc_backend.

The core GC backend archive member is always pulled into ordinary programs via
allocation/barrier symbols. Keep the read-only telemetry switch in a separate
member so programs that do not query GC counters do not also carry the large
``pcc_gc_telemetry`` dispatch body.

``pcc_gc_telemetry_reset`` intentionally stays in ``py_gc_backend.py`` because
it reseeds backend4 epoch state and clears deferred object flags.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    gc_backend_current,
    global_addr,
    load_i32,
    load_i64,
)


__pcc_freestanding__ = True


pcc_gc_live_bytes_flush = extern("pcc_gc_live_bytes_flush", (), c_void)
pcc_gc_metric_pin_balance = extern("pcc_gc_metric_pin_balance", (), c_int64)
pcc_gc_metric_allocation_count = extern("pcc_gc_metric_allocation_count", (), c_int64)
pcc_gc_metric_store_count = extern("pcc_gc_metric_store_count", (), c_int64)
pcc_gc_scheduler_root_count = extern("pcc_gc_scheduler_root_count", (), c_int64)
pcc_gc_frame_root_slot_count = extern("pcc_gc_frame_root_slot_count", (), c_int64)
pcc_gc_coroutine_root_score = extern("pcc_gc_coroutine_root_score", (), c_int64)


@c_abi_export("pcc_gc_telemetry")
def pcc_gc_telemetry(metric: i64) -> i64:
    gc_backend_current()
    # This thread's allocation debt and count, and its live-byte change, are
    # published in batches: publish the rest before reading.
    pcc_gc_live_bytes_flush()
    if metric == 146:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_other_count"), 0, "relaxed")
    if metric == 147:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_other_sum_us"), 0, "relaxed")
    if metric == 148:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_other_max_us"), 0, "relaxed")
    if metric == 149:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_barrier_count"), 0, "relaxed")
    if metric == 150:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_barrier_sum_us"), 0, "relaxed")
    if metric == 151:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_barrier_max_us"), 0, "relaxed")
    if metric == 152:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_allocation_count"), 0, "relaxed")
    if metric == 153:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_allocation_sum_us"), 0, "relaxed")
    if metric == 154:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_allocation_max_us"), 0, "relaxed")
    if metric == 155:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_store_count"), 0, "relaxed")
    if metric == 156:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_store_sum_us"), 0, "relaxed")
    if metric == 157:
        return atomic_load_i64(global_addr("pcc_gc_metric_graph_wait_store_max_us"), 0, "relaxed")
    if metric == 126:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_candidate_calls"), 0, "relaxed")
    if metric == 127:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_candidate_nodes"), 0, "relaxed")
    if metric == 128:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_candidate_work"), 0, "relaxed")
    if metric == 129:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_candidate_sum_us"), 0, "relaxed")
    if metric == 130:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass0_calls"), 0, "relaxed")
    if metric == 131:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass0_nodes"), 0, "relaxed")
    if metric == 132:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass0_work"), 0, "relaxed")
    if metric == 133:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass0_sum_us"), 0, "relaxed")
    if metric == 134:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass1_calls"), 0, "relaxed")
    if metric == 135:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass1_nodes"), 0, "relaxed")
    if metric == 136:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass1_work"), 0, "relaxed")
    if metric == 137:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass1_sum_us"), 0, "relaxed")
    if metric == 138:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass2_calls"), 0, "relaxed")
    if metric == 139:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass2_nodes"), 0, "relaxed")
    if metric == 140:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass2_work"), 0, "relaxed")
    if metric == 141:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_pass2_sum_us"), 0, "relaxed")
    if metric == 142:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_recheck_calls"), 0, "relaxed")
    if metric == 143:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_recheck_nodes"), 0, "relaxed")
    if metric == 144:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_recheck_work"), 0, "relaxed")
    if metric == 145:
        return atomic_load_i64(global_addr("pcc_gc_metric_sweep_recheck_sum_us"), 0, "relaxed")
    if metric == 119:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_count"), 0, "relaxed")
    if metric == 120:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_sum_us"), 0, "relaxed")
    if metric == 121:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_max_us"), 0, "relaxed")
    if metric == 122:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_hist0"), 0, "relaxed")
    if metric == 123:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_hist1"), 0, "relaxed")
    if metric == 124:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_hist2"), 0, "relaxed")
    if metric == 125:
        return atomic_load_i64(global_addr("pcc_gc_metric_collection_stw_hist3"), 0, "relaxed")
    if metric == 116:
        return load_i64(global_addr("pcc_gc_unmanaged_refcount_ops"), 0)
    if metric == 117:
        return load_i32(global_addr("pcc_gc_refcount_provenance_probe"), 0)
    if metric == 118:
        return load_i64(global_addr("pcc_allocator_double_frees"), 0)
    if metric == 6:
        return load_i64(global_addr("pcc_gc_debt_bytes"), 0)
    if metric == 7:
        return load_i64(global_addr("pcc_gc_metric_max_pause_us"), 0)
    if metric == 32:
        return load_i64(global_addr("pcc_gc_metric_pause_count"), 0)
    if metric == 33:
        return load_i64(global_addr("pcc_gc_metric_pause_sum_us"), 0)
    if metric == 34:
        return load_i32(global_addr("pcc_gc_metric_pause_hist0"), 0)
    if metric == 35:
        return load_i32(global_addr("pcc_gc_metric_pause_hist1"), 0)
    if metric == 36:
        return load_i32(global_addr("pcc_gc_metric_pause_hist2"), 0)
    if metric == 37:
        return load_i32(global_addr("pcc_gc_metric_pause_hist3"), 0)
    if metric == 8:
        return atomic_load_i32(global_addr("pcc_gc_minor_allocations"), 0, "relaxed")
    if metric == 9:
        return atomic_load_i32(global_addr("pcc_gc_minor_collections"), 0, "relaxed")
    if metric == 10:
        return atomic_load_i32(global_addr("pcc_gc_minor_bytes"), 0, "relaxed")
    if metric == 11:
        return load_i32(global_addr("pcc_gc_cms_worker_starts"), 0)
    if metric == 12:
        return load_i32(global_addr("pcc_gc_cms_queue_pushes"), 0)
    if metric == 13:
        return load_i32(global_addr("pcc_gc_cms_worker_drains"), 0)
    if metric == 14:
        return load_i32(global_addr("pcc_gc_cms_mutator_assists"), 0)
    if metric == 15:
        return load_i32(global_addr("pcc_gc_relocation_forwards"), 0)
    if metric == 16:
        return load_i32(global_addr("pcc_gc_relocation_barrier_forwards"), 0)
    if metric == 17:
        return load_i32(global_addr("pcc_gc_relocation_pin_rejects"), 0)
    if metric == 18:
        return load_i32(global_addr("pcc_gc_cms_worker_traces"), 0)
    if metric == 19:
        return atomic_load_i32(global_addr("pcc_gc_minor_arena_refills"), 0, "relaxed")
    if metric == 20:
        return atomic_load_i32(global_addr("pcc_gc_minor_arena_bumps"), 0, "relaxed")
    if metric == 21:
        return atomic_load_i32(global_addr("pcc_gc_minor_arena_fallbacks"), 0, "relaxed")
    if metric == 22:
        return load_i32(global_addr("pcc_gc_cms_worker_stops"), 0)
    if metric == 23:
        return load_i32(global_addr("pcc_gc_cms_wb_flushes"), 0)
    if metric == 38:
        return pcc_gc_scheduler_root_count()
    if metric == 39:
        return pcc_gc_frame_root_slot_count()
    if metric == 40:
        return pcc_gc_coroutine_root_score()
    if metric == 28:
        return load_i32(global_addr("pcc_gc_cms_queue_pushes"), 0) + load_i32(
            global_addr("pcc_gc_cms_worker_starts"), 0
        )
    if metric == 29:
        return load_i32(global_addr("pcc_gc_cms_queue_pushes"), 0)
    if metric == 30:
        return atomic_load_i32(
            global_addr("pcc_gc_minor_arena_refills"), 0, "relaxed"
        ) + atomic_load_i32(
            global_addr("pcc_gc_minor_arena_bumps"), 0, "relaxed"
        )
    if metric == 31:
        return atomic_load_i32(
            global_addr("pcc_gc_minor_arena_refills"), 0, "relaxed"
        ) + atomic_load_i32(
            global_addr("pcc_gc_minor_arena_bumps"), 0, "relaxed"
        )
    if metric == 0:
        return pcc_gc_metric_allocation_count()
    if metric == 1:
        return pcc_gc_metric_store_count()
    if metric == 2:
        return load_i32(global_addr("pcc_gc_metric_load"), 0)
    if metric == 3:
        return load_i32(global_addr("pcc_gc_metric_safepoint"), 0)
    if metric == 4:
        return pcc_gc_metric_pin_balance()
    if metric == 5:
        return load_i64(global_addr("pcc_gc_metric_step"), 0)
    return -1
