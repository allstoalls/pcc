"""Raw storage for the collector.

This definition-only module keeps collector state in the strict freestanding
kernel.  Managed GC APIs and telemetry formatting live in their existing
pcc-Python modules and reference these symbols through ``pcc.unsafe``.
"""

from pcc import i64
from pcc.unsafe import (
    define_global_i32,
    define_global_i64,
    define_global_i64_array,
    define_global_ptr_null,
)

__pcc_freestanding__ = True


# A layered callback stop may skip the pin walk only if the current window
# installed no candidate pin through the shared root-owner protocol.
define_global_i32("pcc_gc_callback_candidate_pin_dirty", 0)


# Backend-0 cycle collector and public gc-module policy.
define_global_i32("py_gc_enabled", 1)
# CPython 3.15: gc.get_threshold() == (2000, 10, 10).
define_global_i32("py_gc_threshold0", 2000)
define_global_i32("py_gc_threshold1", 10)
define_global_i32("py_gc_threshold2", 10)
# Set by the first managed allocation (pcc_gc_fix_backend): from then on the
# selected collector never changes (pcc_gc_set_backend refuses another).
define_global_i32("pcc_gc_backend_frozen", 0)
# 1 when lists take their own container lock instead of the graph lock: GC0
# without the refcount provenance probe. Set with pcc_gc_backend_frozen,
# before the first object exists, and never changed afterwards.
define_global_i32("pcc_gc_list_container_mode", 0)
# 1 once any thread has armed a free watch (pcc_gc_free_watch_begin); never
# cleared. While it is 0 a terminal free skips the watch's thread-local
# evidence.
define_global_i32("pcc_gc_free_watch_used", 0)
# Never set by the one collector: list entries need native activation frames
# (py_list_native_entry).
define_global_i32("pcc_gc_nonmoving_count_free", 0)
# 1 for header-only tracking. Cold stopped-world views build nodes from the
# live objects carrying the flag. Fixed when the runtime is configured.
define_global_i32("pcc_gc_tracking_flag_mode", 0)
# 1 while pcc_gc_tracked_materialize's nodes exist (stopped world, whole
# table held); track and untrack then keep the nodes exact.
define_global_i32("pcc_gc_tracking_materialized", 0)
# Generational cycle collection of the fused collector (GC0). An object
# tracked in flag mode also gets pcc_gc_tracking_young_bit (131072 on GC0,
# 0 elsewhere: the relocating collector uses that header bit for
# forwarding). A young collection builds its view from the objects carrying
# both flags (pcc_gc_tracking_young_view set); every view's teardown clears
# the bit, which promotes the survivors.
define_global_i32("pcc_gc_tracking_young_bit", 0)
define_global_i32("pcc_gc_tracking_young_view", 0)
define_global_i32("pcc_gc_cycle_young_collections", 0)
# CPython's middle generation: how often the automatic collections took in
# what the young ones before them had kept, since the last full collection,
# and the blocks of these objects' addresses (freestanding_gc_tracking.py).
define_global_i32("pcc_gc_cycle_middle_collections", 0)
define_global_ptr_null("pcc_gc_middle_blocks")
# gc.get_stats(): three generations of four i64 words each, the collections,
# the objects collected, the objects examined and the microseconds spent.
define_global_i64_array("pcc_gc_generation_stats", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
define_global_i64("pcc_gc_tracked_after_full", 0)
# The same, but lowered to what is left when many of them died since.
define_global_i64("pcc_gc_tracked_full_base", 0)
define_global_i64("pcc_gc_young_log_chunks", 0)
# Retired full-view blocks, protected by the stopped world.
define_global_ptr_null("pcc_gc_young_handover_blocks")
define_global_i32("pcc_gc_young_log_chunk_count", 0)
define_global_i32("pcc_gc_young_log_lost", 0)
# Full collection of the fused collector in bounded stops
# (freestanding_gc_cycle_incremental.py). pcc_gc_full_phase is the cycle's
# phase (0: none). pcc_gc_full_view_active is 1 while the cycle's nodes are in
# the tracked index: untrack then removes the object's node. Those nodes carry
# node bit 64 and belong to no stopped-world view. pcc_gc_full_marking routes
# the root visitors' marks to the cycle. pcc_gc_full_slice_pending says that
# an automatic-collection request came from the cycle's pacing.
# pcc_gc_full_slice_us bounds the work of one stop.
define_global_i32("pcc_gc_full_phase", 0)
define_global_i32("pcc_gc_full_view_active", 0)
define_global_i32("pcc_gc_full_marking", 0)
define_global_i32("pcc_gc_full_slice_pending", 0)
define_global_i64("pcc_gc_full_slice_us", 200)
define_global_i64("pcc_gc_full_cycles", 0)
define_global_i64("pcc_gc_full_slices", 0)
define_global_i64("pcc_gc_full_candidates_found", 0)
define_global_ptr_null("pcc_gc_full_state")
# The cycle's collector thread.
# With pcc_gc_full_concurrent set, a cycle that begins in a threaded program
# starts a thread (pcc_gc_full_worker is 1 while it lives) that does the
# cycle's passes with the world running; mutators then only assist, when
# pcc_gc_full_work_done is behind pcc_gc_full_work_due, the work their
# allocation asks for. pcc_gc_full_finished tells a mutator that the
# cycle's candidates wait for a young collection. pcc_gc_full_release_head
# lists the objects whose last reference the thread ended up holding: a
# mutator releases them, because that may run a finalizer.
# Mode 2 is the default: start a worker only with multiple registered
# mutators. Explicit 1 also permits a worker in a one-mutator threaded build.
# -1 rules one out for the rest of the process: some thread's counts are not atomic.
define_global_i32("pcc_gc_full_concurrent", 2)
define_global_i32("pcc_gc_full_worker_lifecycle", 0)
define_global_i32("pcc_gc_full_worker_shutdown", 0)
define_global_i32("pcc_gc_full_worker_atexit", 0)
define_global_i32("pcc_gc_full_worker", 0)
define_global_i32("pcc_gc_full_finished", 0)
# 1 while the handover of a piece of full candidates is incomplete.
define_global_i32("pcc_gc_full_handover_active", 0)
define_global_i64("pcc_gc_full_work_done", 0)
define_global_i64("pcc_gc_full_work_due", 0)
define_global_i64("pcc_gc_full_worker_batches", 0)
define_global_i64("pcc_gc_full_release_head", 0)
define_global_ptr_null("pcc_gc_full_worker_handle")
define_global_ptr_null("py_gc_head")
define_global_ptr_null("pcc_gc_deferred_node_free_head")
# Recycled 40-byte tracking nodes (freestanding_gc_tracking.py). Mutators
# keep lists per shard; the full-table owner temporarily merges them here.
# The atomic pool count is one shared reservation budget capped at 4096;
# collector-side deferred frees remain outside that reusable pool.
define_global_i32("pcc_gc_tracked_node_pool_count", 0)
define_global_i64("pcc_gc_table_lock_owner_token", 0)
# Tracking mutators own one address-selected shard. The full-table owner
# temporarily joins those heads/pools into the legacy globals for collection
# and cold snapshots. One extra stride permits an explicitly aligned base.
define_global_i64("pcc_gc_table_lock_depth", 0)
define_global_i64_array(
    "pcc_gc_tracked_shards",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# GC0 adds to and subtracts from the tracked count for every container it
# allocates and frees, from every thread. Whatever shared its cache line
# missed on each of those updates, and which words did depended on where
# the linker happened to place this module's data. Keep the count, and the
# growth baseline read with it, on lines of their own.
define_global_i64_array(
    "pcc_gc_tracked_count_isolation_before",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_i32("py_gc_tracked_count", 0)
# Tracked objects left after the last automatic collection: the next is
# scheduled once tracking has grown by max(threshold0, this) since.
define_global_i64("pcc_gc_tracked_after_collect", 0)
define_global_i64_array(
    "pcc_gc_tracked_count_isolation_after",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_i32("py_gc_collecting", 0)
# Collector-private candidate context; nonzero only in a stopped world.
define_global_i32("pcc_gc_cycle_subset_active", 0)
define_global_ptr_null("pcc_gc_cycle_subset_pairs")
define_global_i64("pcc_gc_cycle_subset_count", 0)
define_global_ptr_null("py_gc_callbacks")
define_global_i32("py_gc_callbacks_firing", 0)

# Shared selector, accounting, pacing, and configuration state.
# The configuration words below are read by every thread on every reference
# count update, barrier and field read, and written only when the backend or
# the probe is chosen. Allocation accounting next to them (debt, live bytes,
# metrics) is written by every thread: sharing a cache line with it made
# each of these reads miss under concurrency. Keep them on lines of their own.
define_global_i64_array(
    "pcc_gc_hot_config_isolation_before",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_i32("pcc_gc_backend_selected", 0)
# pcc_gc_refcount_provenance_probe: whether the
# refcount hot path asks pcc_gc_pointer_is_managed before it touches a header.
# 0 trusts the caller (default), 1 probes and counts misses in
# pcc_gc_unmanaged_refcount_ops, 2 probes, counts and reports the first miss
# on stderr, 3 also aborts on that first miss so the crash report names the
# site. Starts at 1 so a refcount that runs before pcc_gc_config_ensure has
# read PCC_GC_REFCOUNT_PROVENANCE_PROBE keeps the check.
define_global_i32("pcc_gc_refcount_provenance_probe", 1)
# 1 while py_incref/py_decref may update an ordinary object's count in place:
# backend 0, no provenance probe and the single-threaded kernel (a plain
# load/store instead of the kernel call).  Set wherever the backend or the
# probe is chosen; 0 before configuration keeps every call on the full path.
define_global_i32("pcc_gc_refcount_fast", 0)
# Backend 0 without the provenance probe: ordinary objects take inline
# atomic reference-count updates (any number of threads), and only a
# count that would reach zero takes the full release path.
define_global_i32("pcc_gc_refcount_atomic", 0)
# Without the provenance probe pcc_gc_pin/pcc_gc_unpin return at once: no
# object moves and the cycle collector reads no pin. Set with
# pcc_gc_refcount_atomic; 0 before configuration keeps the full path.
define_global_i32("pcc_gc_pins_inert", 0)
# Collectors 0-3 without the provenance probe: an address lease guards
# nothing there (none moves an object, and none can be replaced once an
# object exists), so pcc_gc_foreign_lease_acquire answers 0 before reading
# its slot. Slot calls read this word inline instead of calling. Set with
# the selected backend; 0 before configuration keeps every lease call.
define_global_i32("pcc_gc_leases_inert", 0)
# Configuration runs before the first managed allocation publishes a header.
define_global_i32("pcc_gc_config_initialized", 0)
# The one collector never moves an object, so no slot can name a forwarded
# address and no read needs a barrier: the word is 0 for the whole process.
# The AArch64 load short path and the dict, tuple and instance field readers
# take their plain loads on 0. Nothing stores it since the moving collectors
# and their refresh were removed; an initial 1 sent every compiled object
# load through a pcc_gc_load_ptr call.
define_global_i32("pcc_gc_read_barrier_enabled", 0)
define_global_i32("pcc_gc_cycle_frame_roots_enabled", 0)
# 1 while compiled frames register nothing: the configuration is parsed,
# backend 0 is selected and its frame roots are off. Republished wherever
# one of those three words is stored, so a frame entry and the AArch64 short
# path load one word instead of three.
define_global_i32("pcc_gc_frame_registry_inactive", 0)
define_global_i64_array(
    "pcc_gc_hot_config_isolation_after",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# pcc_gc_unmanaged_refcount_ops.  i64 because it
# counts every refcount operation that missed provenance, which on a long-lived
# service is not bounded by anything an i32 covers.
define_global_i64("pcc_gc_unmanaged_refcount_ops", 0)
define_global_i32("pcc_gc_refcount_provenance_probe_reported", 0)
define_global_i32("pcc_gc_metric_store", 0)
define_global_i32("pcc_gc_metric_load", 0)
define_global_i32("pcc_gc_metric_safepoint", 0)
# Recorded collector-call totals can exceed 2**31 during one compiler link.
# These are independent scalar symbols, not offsets within a packed layout.
define_global_i64("pcc_gc_metric_step", 0)
define_global_i64("pcc_gc_metric_max_pause_us", 0)
define_global_i64("pcc_gc_metric_pause_count", 0)
define_global_i64("pcc_gc_metric_pause_sum_us", 0)
define_global_i32("pcc_gc_metric_pause_hist0", 0)
define_global_i32("pcc_gc_metric_pause_hist1", 0)
define_global_i32("pcc_gc_metric_pause_hist2", 0)
define_global_i32("pcc_gc_metric_pause_hist3", 0)
# Complete collection-owned stopped-world windows, separate from inclusive
# step/call timing. These are recorded before the collector resumes mutators.
define_global_i64("pcc_gc_metric_collection_stw_count", 0)
define_global_i64("pcc_gc_metric_collection_stw_sum_us", 0)
define_global_i64("pcc_gc_metric_collection_stw_max_us", 0)
define_global_i64("pcc_gc_metric_collection_stw_hist0", 0)
define_global_i64("pcc_gc_metric_collection_stw_hist1", 0)
define_global_i64("pcc_gc_metric_collection_stw_hist2", 0)
define_global_i64("pcc_gc_metric_collection_stw_hist3", 0)
# Completed local sweep phases; only candidate timing excludes its entry lock wait.
define_global_i64("pcc_gc_metric_sweep_candidate_calls", 0)
define_global_i64("pcc_gc_metric_sweep_candidate_nodes", 0)
define_global_i64("pcc_gc_metric_sweep_candidate_work", 0)
define_global_i64("pcc_gc_metric_sweep_candidate_sum_us", 0)
define_global_i64("pcc_gc_metric_sweep_pass0_calls", 0)
define_global_i64("pcc_gc_metric_sweep_pass0_nodes", 0)
define_global_i64("pcc_gc_metric_sweep_pass0_work", 0)
define_global_i64("pcc_gc_metric_sweep_pass0_sum_us", 0)
define_global_i64("pcc_gc_metric_sweep_pass1_calls", 0)
define_global_i64("pcc_gc_metric_sweep_pass1_nodes", 0)
define_global_i64("pcc_gc_metric_sweep_pass1_work", 0)
define_global_i64("pcc_gc_metric_sweep_pass1_sum_us", 0)
define_global_i64("pcc_gc_metric_sweep_pass2_calls", 0)
define_global_i64("pcc_gc_metric_sweep_pass2_nodes", 0)
define_global_i64("pcc_gc_metric_sweep_pass2_work", 0)
define_global_i64("pcc_gc_metric_sweep_pass2_sum_us", 0)
define_global_i64("pcc_gc_metric_sweep_recheck_calls", 0)
define_global_i64("pcc_gc_metric_sweep_recheck_nodes", 0)
define_global_i64("pcc_gc_metric_sweep_recheck_work", 0)
define_global_i64("pcc_gc_metric_sweep_recheck_sum_us", 0)
# Completed contended outer graph-lock acquisitions, classified by call site.
define_global_i64("pcc_gc_metric_graph_wait_other_count", 0)
define_global_i64("pcc_gc_metric_graph_wait_other_sum_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_other_max_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_barrier_count", 0)
define_global_i64("pcc_gc_metric_graph_wait_barrier_sum_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_barrier_max_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_allocation_count", 0)
define_global_i64("pcc_gc_metric_graph_wait_allocation_sum_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_allocation_max_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_store_count", 0)
define_global_i64("pcc_gc_metric_graph_wait_store_sum_us", 0)
define_global_i64("pcc_gc_metric_graph_wait_store_max_us", 0)
# Byte accounting must cover a heap and allocation debt beyond 2 GiB.
# The public byte-count APIs are i64; retain that width in raw state too.
define_global_i64("pcc_gc_debt_bytes", 0)
define_global_i32("pcc_gc_auto_step_pending", 0)
define_global_i64("pcc_gc_live_bytes", 0)
# Bytes the last completed tracing mark found reachable (Go's heap marked):
# the pacing threshold grows with it, not with garbage awaiting its sweep.
define_global_i32("pcc_gc_pause", 1000)
define_global_i32("pcc_gc_stepmul", 10000)
define_global_i64("pcc_gc_debt_threshold_override", 0)
define_global_i32("pcc_gc_explicit_collect_active", 0)

# Counters of removed collectors: telemetry still answers 0 for them.
define_global_i32("pcc_gc_minor_heap_size", 1048576)
define_global_i32("pcc_gc_minor_alloc_max", 256)
define_global_i32("pcc_gc_minor_allocations", 0)
define_global_i32("pcc_gc_minor_collections", 0)
define_global_i32("pcc_gc_minor_bytes", 0)
define_global_i32("pcc_gc_cms_worker_starts", 0)
define_global_i32("pcc_gc_cms_queue_pushes", 0)
define_global_i32("pcc_gc_cms_worker_drains", 0)
define_global_i32("pcc_gc_cms_mutator_assists", 0)
define_global_i32("pcc_gc_cms_worker_traces", 0)
define_global_i32("pcc_gc_minor_arena_refills", 0)
define_global_i32("pcc_gc_minor_arena_bumps", 0)
define_global_i32("pcc_gc_minor_arena_fallbacks", 0)
define_global_i32("pcc_gc_cms_worker_stops", 0)
define_global_i32("pcc_gc_cms_wb_flushes", 0)

define_global_i32("pcc_gc_relocation_forwards", 0)
define_global_i32("pcc_gc_relocation_barrier_forwards", 0)
define_global_i32("pcc_gc_relocation_pin_rejects", 0)

# Raw linked structures and root registries.
define_global_ptr_null("pcc_gc_last_alloc")
define_global_ptr_null("pcc_gc_identity_head")
define_global_ptr_null("pcc_gc_object_node_free_head")
define_global_i32("pcc_gc_object_node_free_count", 0)
define_global_i32("pcc_gc_mark_active", 0)
define_global_i32("pcc_gc_cycle_requested", 0)
# The finish commit at which a walk found no sweep candidate; -1: none yet.
# The finish commit at which GC4 last selected relocation pages; -1: none.
# GC1/GC2 automatic collections leave proven-dead plain objects to the
# collector thread: allowed while such a sweep runs its stopped world, state
# 1 while deferred objects remain, the array the sweep recorded them in, its
# length and the next entry to free, the classes it kept (retired later in a
# stop) and the objects the thread freed.
# The nodes a count-free GC1-GC3 mark's finish found white, their count
# (-1: the list could not grow and is not used), the mapped capacity, and
# the finish commit that filled them (-1: none; the sweep retires it).
# The stopped-world epoch the last mark finished in (-1: the world ran).
# The stopped-world epoch the current mark's roots were seeded in. A final
# remark in that same stop already has those roots.
# Finalizers (__del__, generator close) that ran user code; a sweep
# rechecks reachability after PASS 0 only when this moved.
define_global_i64("pcc_gc_user_finalizer_runs", 0)
define_global_i32("pcc_gc_root_count", 0)
define_global_ptr_null("pcc_gc_root_slots")
define_global_ptr_null("pcc_gc_frame_head")
# Start of the linked precise stack-map table, published by a table-enabled
# executable's main through pcc_gc_register_precise_stackmap_table.
define_global_ptr_null("pcc_gc_precise_stackmap_table")
# Mapped managed objects collected by the step-3 differential stack walk.
# The published table's admission, by its header: its function count once
# admitted, -1 when its header is not admitted, 0 before the first look.
define_global_i64("pcc_gc_stackmap_index_count", 0)
# PCC_GC_STACKMAP_ROOTS, read once: -1 unread, 1 default, 2 report.
define_global_i32("pcc_gc_stackmap_roots_setting", -1)
# The final pcc_gc_stackmap_roots_mode answer for mapped frame entries:
# 0 no admitted table yet (they register), 1 they take no registry node. An
# admitted table stays admitted and a published table whose header is not
# admitted aborts, so a published 1 never changes.
define_global_i32("pcc_gc_stackmap_walk_state", 0)
# Every task registers and unregisters its continuation and scheduler
# roots: these three words are written under the graph lock by every
# thread. The stack-map words above are read at each mapped frame entry and
# the scan cursors below belong to collections. Keep the registry heads on
# lines of their own.
define_global_i64_array(
    "pcc_gc_root_registry_isolation_before",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_ptr_null("pcc_gc_continuation_root_head")
define_global_ptr_null("pcc_gc_scheduler_root_head")
define_global_i64("pcc_gc_root_registry_revision", 0)
define_global_i64_array(
    "pcc_gc_root_registry_isolation_after",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
# Single-source compiler proof: 0 unproved, 1 admitted, 2 permanently revoked.
define_global_ptr_null("pcc_gc_object_head")
define_global_ptr_null("pcc_gc_trace_cursor")
