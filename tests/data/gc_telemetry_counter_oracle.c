/* Frozen metric -> counter mapping of the retired C runtime's
 * pcc_gc_telemetry() (pcc/runtime/src/py_gc_backend.c, removed 2026-09-25).
 * tests/python/test_freestanding_gc_telemetry.py links it as the reference
 * oracle that the pcc-Python py_gc_telemetry.py must keep matching for every
 * metric id.  Change it only together with a deliberate counter ABI change: the counters of
 * the removed collectors left it on 2026-12-30. */

int64_t pcc_gc_telemetry(int64_t metric) {
    pcc_gc_init_config();
    if (metric == PCC_GC_COUNTER_MAX_PAUSE_US) {
        return __atomic_load_n(&pcc_gc_max_pause_us, __ATOMIC_RELAXED);
    }
    if (metric == PCC_GC_COUNTER_PAUSE_COUNT) {
        return __atomic_load_n(&pcc_gc_pause_count, __ATOMIC_RELAXED);
    }
    if (metric == PCC_GC_COUNTER_PAUSE_SUM_US) {
        return __atomic_load_n(&pcc_gc_pause_sum_us, __ATOMIC_RELAXED);
    }
    if (
        metric >= PCC_GC_COUNTER_PAUSE_HIST_LT_100US
        && metric <= PCC_GC_COUNTER_PAUSE_HIST_GE_10MS
    ) {
        return __atomic_load_n(
            &pcc_gc_pause_hist[metric - PCC_GC_COUNTER_PAUSE_HIST_LT_100US],
            __ATOMIC_RELAXED
        );
    }
    if (metric == PCC_GC_COUNTER_SCHEDULER_ROOTS) {
        return pcc_gc_scheduler_root_count();
    }
    if (metric == PCC_GC_COUNTER_FRAME_ROOT_SLOTS) {
        return pcc_gc_frame_root_slot_count();
    }
    if (metric == PCC_GC_COUNTER_COROUTINE_ROOT_SCORE) {
        return pcc_gc_coroutine_root_score();
    }
    if (metric == PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS) {
        return __atomic_load_n(
            &pcc_gc_unmanaged_refcount_ops, __ATOMIC_RELAXED
        );
    }
    if (metric == PCC_GC_COUNTER_REFCOUNT_PROVENANCE_PROBE) {
        return __atomic_load_n(
            &pcc_gc_refcount_provenance_probe, __ATOMIC_RELAXED
        );
    }
    return pcc_gc_metric_load(metric);
}
