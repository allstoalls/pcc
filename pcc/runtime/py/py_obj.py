"""pcc-Python runtime ported from the removed C file py_obj.c.

py_bool_from_bit + py_incref + py_decref dispatch. The dealloc
implementations are separate ABI symbols, provided by py_obj_dealloc.py.
The immortal singletons live in py_substrate.py.
This port only owns the "dispatch layer".

The object-header layout, flags, and public type-tag values are consumed from
the generated C-header-derived ``py_abi_constants`` module.  Numeric copies do
not belong in this prose because the generator cannot update them.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_double, c_int32, c_int64, c_ptr, c_void
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_GC_PINNED,
    PY_FLAG_GC_TRACKED,
    PY_FLAG_IMMORTAL,
    PY_FLAG_STR_INTERNED,
    PY_FLAG_STR_OFFSETS,
    PY_FLAG_WEAK_REFERENCED,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_COMPLEX,
    PY_TYPE_CONTINUATION,
    PY_TYPE_COROUTINE,
    PY_TYPE_CPY_HANDLE,
    PY_TYPE_DICT,
    PY_TYPE_DESCRIBED_LAYOUT,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_NOTIMPLEMENTED,
    PY_TYPE_EXC,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_ITER,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_NONE,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TASK,
    PY_TYPE_TUPLE,
    PY_TYPE_USER,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_VALUEBOX,
    PY_TYPE_VIRTUAL_THREAD,
    PY_TYPE_VTHREAD_CHANNEL,
    PY_TYPE_WEAKREF,
)
from pcc.unsafe import (
    cstr,
    define_global_i32,
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    atomic_store_i32,
    atomic_store_i64,
    global_addr,
    free,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_ptr,
    load_i32,
    load_i64,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_diff,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_ptr,
    store_i32,
    store_i64,
)

py_dealloc_int = extern("py_dealloc_int", (c_ptr,), c_void)
py_dealloc_float = extern("py_dealloc_float", (c_ptr,), c_void)
py_dealloc_str = extern("py_dealloc_str", (c_ptr,), c_void)
py_dealloc_list = extern("py_dealloc_list", (c_ptr,), c_void)
py_dealloc_tuple = extern("py_dealloc_tuple", (c_ptr,), c_void)
py_dealloc_dict = extern("py_dealloc_dict", (c_ptr,), c_void)
py_dealloc_set = extern("py_dealloc_set", (c_ptr,), c_void)
py_dealloc_func = extern("py_dealloc_func", (c_ptr,), c_void)
py_dealloc_iter = extern("py_dealloc_iter", (c_ptr,), c_void)
py_dealloc_gen = extern("py_dealloc_gen", (c_ptr,), c_void)
py_gen_finalize_from_dealloc = extern("py_gen_finalize_from_dealloc", (c_ptr,), c_int64)
py_dealloc_coroutine = extern("py_dealloc_coroutine", (c_ptr,), c_void)
py_dealloc_continuation = extern("py_dealloc_continuation", (c_ptr,), c_void)
py_dealloc_task = extern("py_dealloc_task", (c_ptr,), c_void)
py_dealloc_memoryview = extern("py_dealloc_memoryview", (c_ptr,), c_void)
py_dealloc_weakref = extern("py_dealloc_weakref", (c_ptr,), c_void)
py_dealloc_generic = extern("py_dealloc_generic", (c_ptr,), c_void)
py_dealloc_thread_lock = extern("py_dealloc_thread_lock", (c_ptr,), c_void)
py_dealloc_thread_rlock = extern("py_dealloc_thread_rlock", (c_ptr,), c_void)
py_dealloc_thread_event = extern("py_dealloc_thread_event", (c_ptr,), c_void)
py_dealloc_thread_condition = extern("py_dealloc_thread_condition", (c_ptr,), c_void)
py_dealloc_thread_semaphore = extern("py_dealloc_thread_semaphore", (c_ptr,), c_void)
py_dealloc_thread_thread = extern("py_dealloc_thread_thread", (c_ptr,), c_void)
py_dealloc_virtual_thread = extern("py_dealloc_virtual_thread", (c_ptr,), c_void)
py_class_dealloc = extern("py_class_dealloc", (c_ptr,), c_void)
py_instance_dealloc = extern("py_instance_dealloc", (c_ptr,), c_void)
# Dynamic C-extension type tags live above the builtin range; strict
# incref/decref must accept registry-proven ones so their refcount
# lifecycle and tp_dealloc dispatch match the C owner (which already
# exempts them). The registry stays the single acceptance authority.
pcc_capi_is_cext_type_tag = extern(
    "pcc_capi_is_cext_type_tag", (c_int64,), c_int64
)
py_dealloc_exc = extern("py_dealloc_exc", (c_ptr,), c_void)
pcc_dealloc_with_trash = extern(
    "pcc_dealloc_with_trash",
    (c_ptr, c_int64),
    c_void,
)
pcc_runtime_monotonic_us = extern("pcc_platform_monotonic_us", (), c_int64)
pcc_gc_record_explicit_pause = extern(
    "pcc_gc_record_explicit_pause", (c_int64, c_int64), c_void
)
pcc_gc_note_generation = extern(
    "pcc_gc_note_generation", (c_int64, c_int64, c_int64, c_int64, c_int64), c_void
)
py_gc_collect = extern("py_gc_collect", (), c_int64)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_remove = extern("py_list_remove", (c_ptr, c_ptr), c_void)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_err_report_unraisable = extern("py_err_report_unraisable", (c_ptr, c_ptr), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
pcc_gc_note_alloc = extern("pcc_gc_note_alloc", (c_int64,), c_void)
pcc_thread_no_park_depth = extern("pcc_thread_no_park_depth", (), c_int64)
pcc_py_gc_minor_graph_lock_depth = extern("pcc_py_gc_minor_graph_lock_depth", (), c_int64)
pcc_gc_pointer_register = extern(
    "pcc_gc_pointer_register",
    (c_ptr,),
    c_int64,
)
pcc_gc_fix_backend = extern("pcc_gc_fix_backend", (), c_void)
pcc_gc_described_extent = extern("pcc_gc_described_extent", (c_ptr,c_int64,c_int64), c_int64)
pcc_gc_pointer_register_raw_into_root = extern("pcc_gc_pointer_register_raw_into_root", (c_ptr,c_ptr), c_int64)
pcc_gc_described_slot_count = extern("pcc_gc_described_slot_count", (c_ptr,c_int64,c_int64), c_int64)
pcc_gc_described_initialize_private = extern("pcc_gc_described_initialize_private", (c_ptr,c_int64,c_ptr,c_int64,c_int64), c_int64)
pcc_allocator_size_class = extern("pcc_allocator_size_class", (c_int64,), c_int64)
pcc_thread_no_park_enter = extern("pcc_thread_no_park_enter", (), c_void)
pcc_thread_no_park_exit = extern("pcc_thread_no_park_exit", (), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_allocator_alloc_object = extern(
    "pcc_allocator_alloc_object", (c_int64,), c_ptr
)
pcc_allocator_object_publish_fresh = extern(
    "pcc_allocator_object_publish_fresh", (c_ptr,), c_int64
)
pcc_gc_free_terminal_leaf = extern("pcc_gc_free_terminal_leaf", (c_ptr,), c_int64)
pcc_allocator_alloc_live_alone = extern("pcc_allocator_alloc_live_alone", (c_int64, c_int64, c_int64), c_ptr)
pcc_gc_frees_unnoted = extern("pcc_gc_frees_unnoted", (), c_int64)
pcc_allocator_free_live_alone = extern("pcc_allocator_free_live_alone", (c_ptr,), c_int64)
pcc_dealloc_alone = extern("pcc_dealloc_alone", (c_ptr, c_int64), c_int64)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_gc_defer_last_drop = extern("pcc_gc_defer_last_drop", (c_ptr,), c_int64)
pcc_gc_note_object_freeing = extern(
    "pcc_gc_note_object_freeing",
    (c_ptr,),
    c_void,
)
pcc_gc_free_watch_begin = extern(
    "pcc_gc_free_watch_begin", (c_ptr, c_ptr), c_void
)
pcc_gc_free_watch_end = extern("pcc_gc_free_watch_end", (c_ptr,), c_int64)
# pcc_gc_free_watch_begin's record (layout owned by py_gc_backend.py).
GC_FREE_WATCH_BYTES = 24
pcc_gc_note_store = extern("pcc_gc_note_store", (), c_void)
pcc_gc_note_safepoint = extern("pcc_gc_note_safepoint", (), c_void)
pcc_gc_tracing_record_pause = extern(
    "pcc_gc_tracing_record_pause", (c_int64, c_int64), c_void
)
pcc_thread_live_count = extern("pcc_thread_live_count", (), c_int64)
pcc_thread_all_stopped_at_gates = extern(
    "pcc_thread_all_stopped_at_gates", (), c_int64
)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_gc_note_frame_enter = extern(
    "pcc_gc_note_frame_enter",
    (c_ptr, c_ptr),
    c_void,
)
pcc_gc_note_frame_leave = extern(
    "pcc_gc_note_frame_leave",
    (c_ptr,),
    c_void,
)
pcc_gc_note_frame_enter_lifo = extern(
    "pcc_gc_note_frame_enter_lifo",
    (c_ptr, c_ptr),
    c_void,
)
pcc_thread_safepoint_gate = extern("pcc_thread_safepoint_gate", (), c_void)
pcc_gc_frame_slots_walked = extern("pcc_gc_frame_slots_walked", (c_ptr,), c_int64)
pcc_gc_note_frame_leave_lifo = extern(
    "pcc_gc_note_frame_leave_lifo",
    (c_ptr,),
    c_void,
)
pcc_gc_object_is_known_no_lock = extern(
    "pcc_gc_object_is_known_no_lock",
    (c_ptr,),
    c_int64,
)
pcc_gc_object_is_known = extern("pcc_gc_object_is_known", (c_ptr,), c_int64)


def _untracked_task_object_is_known(o, backend: int) -> int:
    """pcc_gc_object_is_known for an untracked task object, lock-free on GC0.

    GC0 publishes its object index for lock-free readers, and every caller
    here holds a reference to ``o``, which keeps it in the index; the lock
    only ordered the lookup. A container transaction retains and releases
    values while holding its container lock, where the graph lock may not
    be taken.
    """
    if backend == 0:
        return pcc_gc_object_is_known_no_lock(o)
    return pcc_gc_object_is_known(o)
pcc_gc_external_resource_poll = extern(
    "pcc_gc_external_resource_poll",
    (),
    c_int64,
)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
pcc_gc_reclaim_retired_index_tables_if_alone = extern(
    "pcc_gc_reclaim_retired_index_tables_if_alone", (), c_void
)
pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)
pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)
pcc_refcount_forget = extern("pcc_refcount_forget", (c_ptr,), c_void)
pcc_diagnostics_runtime_log_event_code = extern(
    "pcc_diagnostics_runtime_log_event_code", (c_int32, c_int32, c_int64, c_int64, c_ptr), c_void
)
pcc_debug_note_alloc_size = extern(
    "pcc_debug_note_alloc_size", (c_ptr, c_int64), c_void
)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_lock_for = extern(
    "pcc_py_gc_minor_graph_lock_for", (c_int64,), c_void
)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_foreign_lease_acquire = extern("pcc_gc_foreign_lease_acquire", (c_ptr,), c_int64)
pcc_gc_foreign_lease_release = extern("pcc_gc_foreign_lease_release", (c_ptr, c_int64), c_int64)
pcc_gc_resolve_root_slot_unlocked = extern(
    "pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr
)


def _gc_backend_fast() -> int:
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        return pcc_gc_backend()
    return load_i32(global_addr("pcc_gc_backend_selected"), 0)


pcc_gc_pointer_is_managed = extern(
    "pcc_gc_pointer_is_managed", (c_ptr,), c_int64
)


def _ptr_can_have_header(o) -> bool:
    return pcc_gc_pointer_is_managed(o) != 0


pcc_platform_write = extern(
    "pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64
)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)


def _refcount_provenance_probe_enabled() -> int:
    """Read pcc_gc_refcount_provenance_probe.

    PCC_GC_REFCOUNT_PROVENANCE_PROBE: 0 trusts the caller and skips the
    managed-pointer probe on the refcount hot path, 1 probes and counts misses
    in pcc_gc_unmanaged_refcount_ops, 2 probes, counts and reports the first
    miss on stderr, 3 also aborts on that first miss so the crash report names
    the site.  Every caller reads the selected backend first, which runs
    pcc_gc_config_ensure, so the value is already configured here.
    """
    return load_i32(global_addr("pcc_gc_refcount_provenance_probe"), 0)


def _note_unmanaged_refcount_op(operation: int) -> None:
    """Count one refcount operation that missed provenance.

    PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS (116).  Read the enum comment in
    py_runtime.h for why this is a ratchet and not just telemetry.
    """
    slot = global_addr("pcc_gc_unmanaged_refcount_ops")
    store_i64(slot, 0, load_i64(slot, 0) + 1)
    mode: int = _refcount_provenance_probe_enabled()
    if mode >= 2:
        reported = global_addr("pcc_gc_refcount_provenance_probe_reported")
        if load_i32(reported, 0) == 0:
            store_i32(reported, 0, 1)
            pcc_platform_write(
                2,
                cstr("pcc runtime: refcount operation on an unmanaged pointer (PCC_GC_REFCOUNT_PROVENANCE_PROBE=2)\n"),
                93,
            )
            if operation == 1:
                pcc_platform_write(2, cstr("pcc runtime: refcount provenance operation=incref_prepare\n"), 58)
            elif operation == 2:
                pcc_platform_write(2, cstr("pcc runtime: refcount provenance operation=incref_checked_tail\n"), 63)
            elif operation == 3:
                pcc_platform_write(2, cstr("pcc runtime: refcount provenance operation=decref_prepare\n"), 58)
            elif operation == 4:
                pcc_platform_write(2, cstr("pcc runtime: refcount provenance operation=decref_checked_tail\n"), 63)
            if mode == 3:
                pcc_platform_abort()


def _gc_relocation_candidate(o) -> int:
    if not _ptr_can_have_header(o):
        return 0
    return 1 if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & 2048) != 0 else 0


def _gc_forwarding_population() -> int:
    """Whether a value this thread holds may be a forwarded address.

    Under the nonmoving protocol that is only inside the stop that moved
    it, until its references are rewritten (pcc_gc_backend4_remap_owed):
    edges kept for their grace epochs name sources nothing reaches.
    """
    return load_i32(global_addr("pcc_gc_forwarding_population"), 0)


# Header layout, stable flags, and public type tags come from the generated
# C-header-derived ABI module.  Collector-private state bits remain local to
# their owning implementation because they are not part of PyObjectHeader's
# public port ABI contract.


pcc_gc_tracked_count_flush = extern("pcc_gc_tracked_count_flush", (), c_void)
pcc_gc_backend0_full_begin = extern("pcc_gc_backend0_full_begin", (), c_int64)
pcc_gc_young_request_set = extern("pcc_gc_young_request_set", (c_int64,), c_void)
pcc_gc_young_requested = extern("pcc_gc_young_requested", (), c_int64)
pcc_gc_backend0_full_step = extern("pcc_gc_backend0_full_step", (), c_int64)
pcc_gc_backend0_full_drain_releases = extern(
    "pcc_gc_backend0_full_drain_releases", (), c_int64
)
pcc_allocator_trim = extern("pcc_allocator_trim", (), c_int64)
pcc_allocator_trim_objects = extern("pcc_allocator_trim_objects", (), c_int64)


@c_abi_export("py_bool_from_bit")
def py_bool_from_bit(b: int):
    if b != 0:
        return global_load_ptr("py_True")
    return global_load_ptr("py_False")


def _gc_graph_leaf_tag(tag: int) -> int:
    if tag == PY_TYPE_ELLIPSIS or tag == PY_TYPE_NOTIMPLEMENTED:
        return 1
    if tag == PY_TYPE_NONE:
        return 1
    if tag == PY_TYPE_BOOL:
        return 1
    if tag == PY_TYPE_INT:
        return 1
    if tag == PY_TYPE_FLOAT:
        return 1
    if tag == PY_TYPE_STR:
        return 1
    if tag == PY_TYPE_COMPLEX:
        return 1
    if tag == PY_TYPE_BYTES:
        return 1
    if tag == PY_TYPE_BYTEARRAY:
        return 1
    if tag == PY_TYPE_CPY_HANDLE:
        return 1
    return 0


@c_abi_export("pcc_gc_alloc")
def pcc_gc_alloc(size: int, type_tag: int, flags: int):
    if size < 16 or type_tag == PY_TYPE_DESCRIBED_LAYOUT:
        return null()
    if (pcc_gc_counts_alone() != 0 and load_i32(global_addr("pcc_gc_backend_frozen"), 0) != 0
            and ptr_is_null(global_load_ptr("pcc_py_gc_index_retired_tables")) != 0):
        # Most objects of the only thread: nothing of what follows but the
        # cell and its header. pcc/proof/lone_birth.py.
        fresh = pcc_allocator_alloc_live_alone(size, type_tag, flags)
        if ptr_is_null(fresh) == 0:
            return fresh
    pcc_thread_safepoint()
    pcc_gc_note_alloc(size)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(1, 1, size, type_tag, null())
    # The first managed allocation fixes the collector before reading it.
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"), 0, "acquire") == 0:
        pcc_gc_fix_backend()
    # Zero-filled like calloc: fresh objects are GC-visible before their
    # constructor fills the body; visitors must see NULL slots, not malloc
    # garbage.  Objects draw from the allocator's OBJECT slab family
    # (ARCH-P0 S1) so their granules are registered for exact structural
    # provenance; raw allocations keep using plain malloc and never share
    # these slabs.
    obj = pcc_allocator_alloc_object(size)
    if ptr_is_null(obj) != 0:
        return obj
    memset(obj, 0, size)
    store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    store_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)
    store_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET, flags)
    # The size note runs only with PCC_DEBUG_RUNTIME (cache 1) or before
    # its cache is filled (-1).
    if load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) != 0:
        pcc_debug_note_alloc_size(obj, size)
    # Exact provenance is visible before the tracking layer can publish the
    # object.  Backend-0 objects and graph leaves intentionally stay here.
    # A cell the allocator just handed out publishes without the radix
    # validation pcc_gc_pointer_register gives an arbitrary pointer; a large
    # raw mapping (0) keeps that path.
    published: int = pcc_allocator_object_publish_fresh(obj)
    if published < 0:
        return null()
    if published == 0:
        if pcc_gc_pointer_register(obj) < 0:
            return null()
    # The tracing collectors index the new object; GC0 keeps no index.
    # Count-free GC1/GC2 stage it in this thread's ring and the next
    # graph-lock holder that needs the index registers the batch.
    # An object cell registers through its record without the graph lock
    # under GC1/GC2 (pcc_gc_register_object_cell).
    # Tracking may rehash the object index, which is read without the lock;
    # with one thread the replaced table can go now.
    if ptr_is_null(global_load_ptr("pcc_py_gc_index_retired_tables")) == 0:
        pcc_gc_reclaim_retired_index_tables_if_alone()
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(1, 2, size, type_tag, obj)
    return obj


@c_abi_export("pcc_gc_described_alloc_into_root")
def pcc_gc_described_alloc_into_root(output, descriptor, descriptor_bytes: i64, repeat_count: i64) -> i64:
    """Initialize private geometry/header BEFORE exact LIVE publication.

    A small object-family cell transfers its initial count into the caller's
    empty registered root under the existing no-park boundary. A large raw
    mapping remains completely private during zero/init, then transfers the
    same count as part of the exact-index graph-lock transaction. Never hold
    no-park around a large memset or while waiting for that graph lock.
    """
    if ptr_is_null(output) != 0 or ptr_is_null(load_ptr(output,0)) == 0:
        return 0
    size: int = pcc_gc_described_extent(descriptor, descriptor_bytes, repeat_count)
    if size < 32:
        return 0
    small_class: int = pcc_allocator_size_class(size)
    reference_count: int = pcc_gc_described_slot_count(descriptor, descriptor_bytes, repeat_count)
    if reference_count < 0:
        return 0
    pcc_thread_safepoint()
    pcc_gc_note_alloc(size)
    if atomic_load_i32(global_addr("pcc_gc_backend_frozen"),0,"acquire") == 0:
        pcc_gc_fix_backend()
    obj = pcc_allocator_alloc_object(size)
    if ptr_is_null(obj) != 0:
        return 0
    if small_class != 0:
        pcc_thread_no_park_enter()
    memset(obj,0,size)
    if pcc_gc_described_initialize_private(obj,size,descriptor,descriptor_bytes,repeat_count) == 0:
        if small_class != 0:
            pcc_thread_no_park_exit()
        free(obj)  # private, no managed root or tag visible
        return 0
    store_i64(obj,PYOBJECTHEADER_REFCOUNT_OFFSET,1)
    store_i32(obj,PYOBJECTHEADER_TYPE_TAG_OFFSET,PY_TYPE_DESCRIBED_LAYOUT)
    store_i32(obj,PYOBJECTHEADER_FLAGS_OFFSET,0)
    published: int = pcc_allocator_object_publish_fresh(obj)
    if small_class != 0:
        if published != 1:
            if published == 0:
                pcc_thread_no_park_exit()
                free(obj)  # unexpected private raw mapping, not registered
                return 0
            pcc_platform_abort()  # corrupt lifecycle, do not free an unknown owner
            return 0
        # Release-CAS made complete geometry visible. Transfer before poll.
        store_ptr(output,0,obj)
        pcc_thread_no_park_exit()
    else:
        if published != 0:
            pcc_platform_abort()  # a large raw mapping must not have a cell state
            return 0
        # The raw mapping is still private, zero-filled with complete header.
        # Graph-lock admission can park here, before the index knows it.
        registered: int = pcc_gc_pointer_register_raw_into_root(obj,output)
        if registered < 0:
            free(obj)  # insertion failed, no exact key or root was published
            return 0
        if registered != 1:
            pcc_platform_abort()  # duplicate fresh address: never free a live key
            return 0
    if load_i32(global_addr("pcc_debug_runtime_enabled_cache"),0) != 0:
        pcc_debug_note_alloc_size(load_ptr(output,0),size)
    if reference_count > 0:
        # Track even when all slots are null: later generic field stores may
        # introduce cycles, unlike the immutable tuple's late tracking proof.
        py_gc_track(load_ptr(output,0))
    return 1


@c_abi_export("pcc_gc_publish_initialized")
def pcc_gc_publish_initialized(obj) -> None:
    return


@c_abi_export("pcc_gc_retain")
def pcc_gc_retain(o):
    py_incref(o)
    return o


@c_abi_export("pcc_gc_release")
def pcc_gc_release(o) -> None:
    py_decref(o)


def _heal_forwarded_field(slot, shell, copy) -> None:
    """Point a container field at the GC3 copy of the shell it names.

    GC3 counts a field's reference on the object the field names: promotion
    heals a field by retaining the copy and releasing the shell
    (pcc_gc_generational_promote_owned_slot_mode), and the forwarding node
    holds its own reference on the copy. A plain store left the count on
    the shell, so the field's later release took the node's reference and
    the copy died while other fields still named the shell. Only GC3's
    scalar copies (int, float, str, complex, bytes, bytearray) are forwarded,
    and a field naming one is an owning data slot. The reader that swaps
    the field moves the count; a reader that loses the swap moves nothing.
    """
    py_incref(copy)
    if atomic_cas_i64(slot, 0, ptr_to_int(shell), ptr_to_int(copy), "acq_rel", "acquire") == ptr_to_int(shell):
        py_decref(shell)
    else:
        py_decref(copy)


@c_abi_export("pcc_gc_load_ptr")
def pcc_gc_load_ptr(owner, slot):
    if ptr_is_null(slot):
        return null()
    v = load_ptr(slot, 0)
    if load_i32(global_addr("pcc_gc_read_barrier_enabled"), 0) == 0:
        return v
    backend: int = 0
    return v


@c_abi_export("pcc_gc_load_borrowed_ptr")
def pcc_gc_load_borrowed_ptr(owner, slot):
    if ptr_is_null(slot):
        return null()
    v = load_ptr(slot, 0)
    if load_i32(global_addr("pcc_gc_read_barrier_enabled"), 0) == 0:
        return v
    return v


@c_abi_export("pcc_gc_resolve_owned_ptr")
def pcc_gc_resolve_owned_ptr(value):
    if ptr_is_null(value) != 0:
        return value
    if is_tagged_int(value) != 0:
        return value
    return value


@c_abi_export("pcc_gc_store_ptr")
def pcc_gc_store_ptr(owner, slot, value) -> None:
    if ptr_is_null(slot):
        return
    backend: int = 0
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        backend = pcc_gc_backend()
    else:
        backend = load_i32(global_addr("pcc_gc_backend_selected"), 0)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, owner)
    old = load_ptr(slot, 0)
    # This retaining store already owns the same reference. GC0 has no
    # tracing/relocation barrier to perform for an unchanged edge.
    if ptr_eq(old, value) != 0:
        return
    py_incref(value)
    store_ptr(slot, 0, value)
    py_decref(old)
    return


def _fields_lock_themselves() -> int:
    """Whether an object's shared fields take its own container lock.

    Fixed with the collector (pcc_gc_fix_backend): GC0 without the refcount
    provenance probe, as for lists. Every reader and writer of such a field
    decides by this one word, so both always take the same lock: the
    owner's container lock here, the graph lock otherwise.
    """
    return load_i32(global_addr("pcc_gc_list_container_mode"), 0)


@c_abi_export("pcc_gc_store_field_ptr")
def pcc_gc_store_field_ptr(owner, slot, value) -> None:
    """Rebind a field other carriers may read or rebind (an instance field).

    An unlocked read-modify-write released one old value twice under two
    concurrent stores, and a reader's retain raced the release. Every
    collector swaps such a field inside one transaction and releases the
    displaced value after it; readers load and retain inside one. On GC0
    the transaction holds the owner's container lock, so carriers touching
    different objects no longer wait on the one graph lock; elsewhere it is
    a graph transaction. Private and runtime-owned slots keep
    pcc_gc_store_ptr.
    """
    if ptr_is_null(slot):
        return
    if pcc_gc_counts_alone() != 0 and pcc_gc_store_alone(slot, value) != 0:
        return
    if _fields_lock_themselves() != 0 and _gc0_owner_fast_path() != 0:
        # GC0's StorePlan swaps under the container lock and releases the
        # displaced value after it. Here the owners take pcc_gc_store_root's
        # atomic fast paths, written out (a call would cost what they save);
        # any other object, and a count that would reach zero, still goes
        # through py_incref/py_decref. The caller holds ``value``, so its
        # retain need not be inside the transaction.
        if is_tagged_int(value) == 0 and ptr_is_null(value) == 0:
            retained: int = 0
            new_tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if (
                (new_tag >= PY_TYPE_NONE and new_tag < PY_TYPE_CONTINUATION)
                or new_tag == PY_TYPE_CPY_HANDLE
                or (new_tag >= PY_TYPE_USER and new_tag < PY_TYPE_CEXT_TAG_BASE)
            ):
                if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                    retained = 1
                elif atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed") >= 0:
                    atomic_rmw_i64("add", value, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")
                    retained = 1
            if retained == 0:
                py_incref(value)
        pcc_container_lock(owner)
        displaced = load_ptr(slot, 0)
        store_ptr(slot, 0, value)
        pcc_container_unlock(owner)
        if is_tagged_int(displaced) == 0 and ptr_is_null(displaced) == 0:
            dropped: int = 0
            old_tag: int = load_i32(displaced, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if (
                (old_tag >= PY_TYPE_NONE and old_tag < PY_TYPE_CONTINUATION)
                or old_tag == PY_TYPE_CPY_HANDLE
                or (old_tag >= PY_TYPE_USER and old_tag < PY_TYPE_CEXT_TAG_BASE)
            ):
                if (load_i32(displaced, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                    dropped = 1
                else:
                    count: i64 = i64(atomic_load_i64(
                        displaced, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed"
                    ))
                    while count > 1 and dropped == 0:
                        observed: i64 = i64(atomic_cas_i64(
                            displaced, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1,
                            "release", "relaxed",
                        ))
                        if observed == count:
                            dropped = 1
                        else:
                            count = observed
            if dropped == 0:
                py_decref(displaced)
        return
    backend: int = 0
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        backend = pcc_gc_backend()
    else:
        backend = load_i32(global_addr("pcc_gc_backend_selected"), 0)
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, owner, backend)
    if _fields_lock_themselves() != 0:
        pcc_container_lock(owner)
        pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value)
        pcc_container_unlock(owner)
    else:
        pcc_py_gc_minor_graph_lock_for(3)
        pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value)
        pcc_py_gc_minor_graph_unlock()
    # Both commit paths keep the finish helper's compiled entry stop poll.
    # A stop can arrive after unlock checked its flag; do not replace this
    # shared tail with a direct state7 store.
    pcc_gc_store_ptr_plan_finish(plan)


@c_abi_export("pcc_gc_store_field_ptr_if_empty")
def pcc_gc_store_field_ptr_if_empty(owner, slot, value) -> int:
    """pcc_gc_store_field_ptr for an unbound (NULL) field only.

    Returns 1 when ``value`` was stored (the field retains it) and 0 when
    the field was already bound and is left unchanged. The test and the
    store share one transaction, so concurrent first stores (a lazily
    created instance __dict__) install exactly one value.
    """
    if ptr_is_null(slot):
        return 0
    backend: int = 0
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        backend = pcc_gc_backend()
    else:
        backend = load_i32(global_addr("pcc_gc_backend_selected"), 0)
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, owner, backend)
    stored: int = 0
    if _fields_lock_themselves() != 0:
        pcc_container_lock(owner)
        if ptr_is_null(load_ptr(slot, 0)) != 0:
            stored = pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value)
        pcc_container_unlock(owner)
    else:
        pcc_py_gc_minor_graph_lock_for(3)
        if ptr_is_null(pcc_gc_load_ptr(owner, slot)) != 0:
            stored = pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value)
        pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(plan)
    return stored


# StorePlan keeps its 128-byte ABI: new/old RC records occupy 0..111, then
# backend, mode and commit state. Count-free stores use only the published
# value and this tail. Clear unused records once: conservative stack scanning
# must not interpret old frame contents as additional live object addresses.
# Local scalar layout names fold to immediates; module globals would add loads.


@c_abi_export("pcc_gc_store_root_plan_init")
def pcc_gc_store_root_plan_init(plan, backend: int) -> None:
    _STORE_PLAN_BYTES: i64 = 128
    _STORE_PLAN_BACKEND: i64 = 112
    _STORE_PLAN_MODE: i64 = 120
    _STORE_PLAN_COUNT_FREE: i64 = 1
    if ptr_is_null(plan) != 0:
        return
    memset(plan, 0, _STORE_PLAN_BYTES)
    store_i64(plan, _STORE_PLAN_BACKEND, backend)
    store_i32(plan, _STORE_PLAN_MODE, 0)


@c_abi_export("pcc_gc_store_ptr_plan_init")
def pcc_gc_store_ptr_plan_init(plan, owner, backend: int) -> None:
    pcc_gc_store_root_plan_init(plan, backend)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, owner)


def _gc4_old_slot_is_releasable(value) -> int:
    if pcc_gc_object_is_known_no_lock(value) != 0:
        return 1
    # GC0 objects predate the tracing index after a collector-mode switch.
    # Exact managed provenance covers both slabs and large direct allocations.
    # A live, nonforwarded positive owner remains releasable even when it is
    # a container rather than a leaf. Never dereference unknown addresses.
    if pcc_gc_pointer_is_managed(value) == 0:
        return 0
    flags: int = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & (524288 | 2048)) == 0:
        if load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET) > 0:
            return 1
    # Graph leaves intentionally have no tracing-index node. Allocation
    # provenance still proves their header is live; their slot owner must
    # reach the ordinary decref checks just like a tracked object's owner.
    # Preserve the existing checked leaf path for terminal headers.
    return _gc_graph_leaf_tag(load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET))


def _pcc_gc_store_plan_commit_locked(plan, owner, slot, value) -> int:
    _STORE_PLAN_VALUE: i64 = 0
    _STORE_PLAN_BACKEND: i64 = 112
    _STORE_PLAN_MODE: i64 = 120
    _STORE_PLAN_STATE: i64 = 124
    if ptr_is_null(plan) != 0 or ptr_is_null(slot) != 0:
        return 0
    if load_i32(plan, _STORE_PLAN_STATE) != 0:
        return 0
    store_i32(plan, _STORE_PLAN_STATE, 1)
    backend: int = load_i64(plan, _STORE_PLAN_BACKEND)
    if backend == 1 or backend == 2 or backend == 3 or backend == 4:
        pcc_gc_note_store()
    if backend == 4:
        if _gc_forwarding_population() > 0 and _gc_relocation_candidate(value) != 0:
            value = value
    if load_i32(plan, _STORE_PLAN_MODE) != 0:
        # The existing no-RC prepare/finish routines have no ownership effect.
        # Keep relocation and the insertion barrier, but do not initialize RC
        # records or inspect the old reference solely to release nothing.
        store_ptr(plan, _STORE_PLAN_VALUE, value)
        # This transaction already owns the graph lock. Immediate values have
        # no edges; an idle root has no marking work. Keep the owner-aware
        # barrier for heap fields because generation recording is independent
        # of the major-mark flag. No nested lock or provenance probe is needed
        # for the root case while this same outer lock keeps the phase stable.
        store_ptr(slot, 0, value)
        store_i32(plan, _STORE_PLAN_STATE, 3)
        return 1
    _py_incref_prepare(value, plan)
    if load_i64(plan, 48) != 0:
        # Debug-invalid value: the store note and the deferred diagnostic
        # run, but no slot publication or old-value release occurs.
        return 0
    old = load_ptr(slot, 0)
    store_ptr(slot, 0, load_ptr(plan, 0))
    if ptr_is_null(old) == 0 and is_tagged_int(old) == 0:
        if backend == 4 and _gc4_old_slot_is_releasable(old) == 0:
            old = null()
    _py_decref_prepare(old, ptr_add(plan, 56))
    store_i32(plan, _STORE_PLAN_STATE, 3)
    return 1


def _pcc_gc_store_plan_commit_sentinel_aware_locked(
    plan, owner, slot, value, sentinel
) -> int:
    """Ordinary slot store, except that ``sentinel`` is not a reference.

    A container tombstone is not a reference: nothing ever decrefs it, so
    refcounting it is pure work -- and refcount prepare's first act is the
    provenance probe, so tombstone traffic paid
    ``pcc_gc_granule_is_object_start`` to conclude that a sentinel is not an
    object.  Measured through PCC_GC_COUNTER_UNMANAGED_REFCOUNT_OPS at 5144
    such operations in a 4000-iteration set churn, and it happens in BOTH
    directions: storing the tombstone increfs it, and storing a real element
    over a tombstone decrefs it.  One entry point covers both, because both
    are the same statement -- this value is a sentinel, not a reference.

    py_dict needs none of this: its tombstone is an integer in an index array
    and never reaches the barrier.  py_set uses a pointer sentinel.  See the
    2026-09-08 update in
    docs/investigations/runtime-module-optimizer-throughput.md.

    Everything the barrier really owes is kept: the store note, the slot write
    barrier with today's arguments, the relocation read for a real value, the
    backend-4 known-object guard, and a real old value's release.
    """
    _STORE_PLAN_VALUE: i64 = 0
    _STORE_PLAN_BACKEND: i64 = 112
    _STORE_PLAN_MODE: i64 = 120
    _STORE_PLAN_STATE: i64 = 124
    if ptr_is_null(plan) != 0 or ptr_is_null(slot) != 0:
        return 0
    if load_i32(plan, _STORE_PLAN_STATE) != 0:
        return 0
    store_i32(plan, _STORE_PLAN_STATE, 1)
    backend: int = load_i64(plan, _STORE_PLAN_BACKEND)
    if backend == 1 or backend == 2 or backend == 3 or backend == 4:
        pcc_gc_note_store()
    if load_i32(plan, _STORE_PLAN_MODE) != 0:
        if ptr_eq(value, sentinel) == 0:
            if _gc_forwarding_population() > 0 and _gc_relocation_candidate(value) != 0:
                value = value
        store_ptr(plan, _STORE_PLAN_VALUE, value)
        # This transaction already owns the graph lock. Immediate values have
        # no edges; an idle root has no marking work. Keep the owner-aware
        # barrier for heap fields because generation recording is independent
        # of the major-mark flag. No nested lock or provenance probe is needed
        # for the root case while this same outer lock keeps the phase stable.
        store_ptr(slot, 0, value)
        store_i32(plan, _STORE_PLAN_STATE, 3)
        return 1
    if ptr_eq(value, sentinel) != 0:
        # A sentinel carries no forwarding entry and needs no incref.  The
        # reset keeps the plan's finish inert.
        _py_refcount_prepared_reset(plan, value)
    else:
        if backend == 4:
            if (
                _gc_forwarding_population() > 0
                and _gc_relocation_candidate(value) != 0
            ):
                value = value
        _py_incref_prepare(value, plan)
        if load_i64(plan, 48) != 0:
            return 0
    old = load_ptr(slot, 0)
    store_ptr(slot, 0, load_ptr(plan, 0))
    if ptr_eq(old, sentinel) != 0:
        old = null()
    if ptr_is_null(old) == 0 and is_tagged_int(old) == 0:
        if backend == 4 and _gc4_old_slot_is_releasable(old) == 0:
            old = null()
    _py_decref_prepare(old, ptr_add(plan, 56))
    store_i32(plan, _STORE_PLAN_STATE, 3)
    return 1


@c_abi_export("pcc_gc_store_ptr_plan_commit_sentinel_aware_locked")
def pcc_gc_store_ptr_plan_commit_sentinel_aware_locked(
    plan, owner, slot, value, sentinel
) -> int:
    return _pcc_gc_store_plan_commit_sentinel_aware_locked(
        plan, owner, slot, value, sentinel
    )


@c_abi_export("pcc_gc_store_root_plan_commit_locked")
def pcc_gc_store_root_plan_commit_locked(plan, slot, value) -> int:
    return _pcc_gc_store_plan_commit_locked(plan, null(), slot, value)


@c_abi_export("pcc_gc_store_ptr_plan_commit_locked")
def pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value) -> int:
    return _pcc_gc_store_plan_commit_locked(plan, owner, slot, value)


def _pcc_gc_store_plan_finish(plan, emit_store_log: int) -> None:
    _STORE_PLAN_BACKEND: i64 = 112
    _STORE_PLAN_MODE: i64 = 120
    _STORE_PLAN_STATE: i64 = 124
    if ptr_is_null(plan) != 0:
        return
    state: int = load_i32(plan, _STORE_PLAN_STATE)
    if (state & 1) == 0 or (state & 4) != 0:
        return
    store_i32(plan, _STORE_PLAN_STATE, state | 4)
    if (
        emit_store_log != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0
    ):
        pcc_diagnostics_runtime_log_event_code(
            2, 3, load_i64(plan, _STORE_PLAN_BACKEND), 0, null()
        )
    if load_i32(plan, _STORE_PLAN_MODE) != 0:
        return
    _py_incref_finish(plan)
    if (state & 2) != 0:
        _py_decref_finish(ptr_add(plan, 56))


@c_abi_export("pcc_gc_store_root_plan_finish")
def pcc_gc_store_root_plan_finish(plan) -> None:
    _pcc_gc_store_plan_finish(plan, 1)


@c_abi_export("pcc_gc_store_ptr_plan_finish")
def pcc_gc_store_ptr_plan_finish(plan) -> None:
    _pcc_gc_store_plan_finish(plan, 0)


def _gc0_owner_fast_path() -> int:
    """py_incref/py_decref's own gate: backend 0, no probe, no log, threads.

    Owners then take their atomic fast paths inline instead of two calls that
    repeat this gate, each entering a polled frame. (The single-thread
    non-atomic variant never ran: the runtime is always threaded.)
    PCC_DEBUG_RUNTIME validates a value before reading its header; these
    paths read the tag directly, so they run only once the debug cache is
    known to be off (the first allocation fills it).
    """
    return (
        load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
        and load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) == 0
    )


@c_abi_export("pcc_gc_store_return_root")
def pcc_gc_store_return_root(slot, value) -> None:
    """Store or clear a function's shared return slot (return_lowering).

    The slot keeps the returned value traced while the activation releases
    its other locals and leaves its root frames; the value's reference is
    held elsewhere throughout (the returned local, a borrowed parameter's
    retain or the producing result), so the slot is a root, not an owner.
    GC0 counts, so it stores without counting: pcc_gc_store_root's atomic
    increment and decrement per return changed nothing. Its cycle collector
    marks root slots as reachable rather than discounting them. Every
    tracing collector counts nothing and keeps pcc_gc_store_root, with its
    barriers and relocation healing. The backend is fixed for the process,
    so a slot's store and its clear always take the same path."""
    if ptr_is_null(slot) != 0:
        return
    store_ptr(slot, 0, value)
    return


@c_abi_export("pcc_gc_store_root")
def pcc_gc_store_root(slot, value) -> None:
    if ptr_is_null(slot) != 0:
        return
    if pcc_gc_counts_alone() != 0 and (ptr_eq(load_ptr(slot, 0), value) != 0 or pcc_gc_store_alone(slot, value) != 0):
        return
    # The rest is a function of its own: with it here, the way above would
    # save registers and make a frame for it.
    _pcc_gc_store_root_counted(slot, value)


@c_abi_export("pcc_gc_try_clear_nonfinal_root")
def pcc_gc_try_clear_nonfinal_root(slot) -> int:
    """Clear one private root only when the store cannot run a callback.

    The caller may have a pending exception. The sole-thread admission
    excludes probes and counting hooks. No poll or callback may intervene
    between the count check and the same root store as on the slow path.
    See pcc/proof/nonfinal_cleanup.py and the projection of _let_go_alone.
    """
    if ptr_is_null(slot) != 0 or pcc_gc_counts_alone() == 0:
        return 0
    old = load_ptr(slot, 0)
    if ptr_is_null(old) == 0 and is_tagged_int(old) == 0:
        tag: int = load_i32(old, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if not (
            (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
            or tag == PY_TYPE_CPY_HANDLE
            or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            return 0
        flags: int = load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET)
        if (flags & PY_FLAG_GC_DEALLOCATING) != 0:
            return 0
        if (flags & PY_FLAG_IMMORTAL) == 0 and load_i64(old, PYOBJECTHEADER_REFCOUNT_OFFSET) <= 1:
            return 0
    pcc_gc_store_root(slot, null())
    return 1


@c_abi_export("pcc_gc_clear_root")
def pcc_gc_clear_root(slot) -> None:
    """``pcc_gc_store_root(slot, null())``, which most of its calls are: a name
    of a function lets go of its value before it has the next one, and at the
    end. The compiler puts this for it (runtime_abi.py)."""
    if ptr_is_null(slot) != 0:
        return
    if pcc_gc_counts_alone() != 0:
        old = load_ptr(slot, 0)
        store_ptr(slot, 0, null())
        _let_go_alone(old)
        return
    _pcc_gc_store_root_counted(slot, null())


@c_abi_export("pcc_gc_clear_owned_root")
def pcc_gc_clear_owned_root(slot, owned: int) -> None:
    """``pcc_gc_clear_root(slot)`` if ``owned`` is not 0: what the way out of a
    function after an error does with each name, which may have a borrowed value."""
    if owned != 0:
        pcc_gc_clear_root(slot)


def _pcc_gc_store_root_counted(slot, value) -> None:
    if _gc0_owner_fast_path() != 0:
        # The new and old owners take their atomic fast paths here; any other
        # object, and a count that would reach zero, still goes through
        # py_incref/py_decref. pcc_gc_store_field_ptr writes the same two
        # paths out around its container lock.
        fast_old = load_ptr(slot, 0)
        if ptr_eq(fast_old, value) != 0:
            return
        if is_tagged_int(value) == 0 and ptr_is_null(value) == 0:
            counted: int = 0
            new_tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if (
                (new_tag >= PY_TYPE_NONE and new_tag < PY_TYPE_CONTINUATION)
                or new_tag == PY_TYPE_CPY_HANDLE
                or (new_tag >= PY_TYPE_USER and new_tag < PY_TYPE_CEXT_TAG_BASE)
            ):
                if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                    counted = 1
                elif atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed") >= 0:
                    # The caller holds a reference: the count cannot reach
                    # zero concurrently.
                    atomic_rmw_i64("add", value, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")
                    counted = 1
            if counted == 0:
                py_incref(value)
        store_ptr(slot, 0, value)
        if is_tagged_int(fast_old) == 0 and ptr_is_null(fast_old) == 0:
            old_tag: int = load_i32(fast_old, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if (
                (old_tag >= PY_TYPE_NONE and old_tag < PY_TYPE_CONTINUATION)
                or old_tag == PY_TYPE_CPY_HANDLE
                or (old_tag >= PY_TYPE_USER and old_tag < PY_TYPE_CEXT_TAG_BASE)
            ):
                if (load_i32(fast_old, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                    return
                count: i64 = i64(atomic_load_i64(
                    fast_old, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed"
                ))
                if count > 1:
                    observed: i64 = i64(atomic_cas_i64(
                        fast_old, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1,
                        "release", "relaxed",
                    ))
                    if observed == count:
                        return
            # A failed CAS consumed no reference. py_decref owns retries
            # and the last-reference path after the new root is visible.
            py_decref(fast_old)
        return
    _pcc_gc_store_root_slow(slot, value)


def _pcc_gc_store_root_slow(slot, value) -> None:
    backend: int = _gc_backend_fast()
    # PCC_DEBUG_RUNTIME validates both values in the store plan, which
    # publishes nothing it refuses; the direct path below cannot refuse.
    if load_i32(global_addr('pcc_debug_runtime_enabled_cache'), 0) == 0:
        if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
            pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, null())
        old = load_ptr(slot, 0)
        if ptr_eq(old, value) != 0:
            return
        # Skip the refcount calls for values that cannot be refcounted.  A
        # tagged immediate and NULL both make py_incref/py_decref return
        # immediately, so the calls are pure overhead -- and codegen emits
        # ~47000 store_root sites, with `pcc_gc_store_root` measuring 17.5% of a
        # list-append loop against 5.6% for the append itself.  The slot store
        # still happens either way; only the no-op refcount calls are elided.
        if is_tagged_int(value) == 0 and ptr_is_null(value) == 0:
            py_incref(value)
        store_ptr(slot, 0, value)
        if is_tagged_int(old) == 0 and ptr_is_null(old) == 0:
            py_decref(old)
        return
    plan = stack_alloc(128)
    pcc_gc_store_root_plan_init(plan, backend)
    pcc_py_gc_minor_graph_lock()
    pcc_gc_store_root_plan_commit_locked(plan, slot, value)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_root_plan_finish(plan)


@c_abi_export("pcc_gc_temp_root_enter_fresh")
def pcc_gc_temp_root_enter_fresh(slot, value) -> None:
    """Root a container the caller has just allocated and owns while it fills
    the container's literal elements.

    In container mode (pcc_gc_list_container_mode: GC0 and the nonmoving
    count-free collectors, no provenance probe) no object a running thread
    names moves: the caller's own reference keeps the container alive (GC0
    finds it through that count) and a tracing mark reaches it through this
    registered slot or the stopped stack. The slot then holds it uncounted,
    a plain store. Any other mode keeps the counted root
    (pcc_gc_store_root). Only pcc_gc_temp_root_leave_fresh clears such a
    slot.
    """
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        store_ptr(slot, 0, value)
        return
    pcc_gc_store_root(slot, value)


@c_abi_export("pcc_gc_temp_root_leave_fresh")
def pcc_gc_temp_root_leave_fresh(slot) -> None:
    """Clear a slot pcc_gc_temp_root_enter_fresh filled (an empty one too)."""
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        store_ptr(slot, 0, null())
        return
    pcc_gc_store_root(slot, null())


@c_abi_export("pcc_gc_store_root_take")
def pcc_gc_store_root_take(slot, value) -> None:
    # Ownership-transferring root store: the caller's reference to ``value``
    # moves into ``slot`` (no retain), the previous slot owner is released.
    # Replaces codegen's ``pin(v); store_root(slot, v); unpin(v); release(v)``
    # on every exact-int assignment (four calls, two of them no-ops for
    # tagged immediates).
    if ptr_is_null(slot) != 0:
        return
    backend: int = _gc_backend_fast()
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, null())
    old = load_ptr(slot, 0)
    store_ptr(slot, 0, value)
    if is_tagged_int(old) == 0 and ptr_is_null(old) == 0:
        py_decref(old)
    return
    # Moving/tracing backends: commit through the relocation-aware plan (which
    # retains the stored value), then release the caller's reference through
    # the slot so a relocated address is never touched.


@c_abi_export("pcc_gc_store_root_known")
def pcc_gc_store_root_known(slot, value) -> None:
    """Retaining store for compiler-owned roots containing initialized objects.

    Both the new value and the previous root owner must be managed objects,
    tagged values or NULL. Raw/foreign slots use the checked root ABI.
    Tracing, relocation, verification and logging keep the original route.
    """
    if ptr_is_null(slot) != 0:
        return
    if _known_ref_checks() != 0 or load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0:
        pcc_gc_store_root(slot, value)
        return
    old = load_ptr(slot, 0)
    if ptr_eq(old, value) != 0:
        return
    if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
        pcc_gc_retain_known(value)
    store_ptr(slot, 0, value)
    if ptr_is_null(old) == 0 and is_tagged_int(old) == 0:
        pcc_gc_release_known(old)


@c_abi_export("pcc_gc_store_root_take_known")
def pcc_gc_store_root_take_known(slot, value) -> None:
    """Transfer an initialized object's owner into a compiler-owned root."""
    if ptr_is_null(slot) != 0:
        return
    if _known_ref_checks() != 0 or load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) != 0:
        pcc_gc_store_root_take(slot, value)
        return
    old = load_ptr(slot, 0)
    store_ptr(slot, 0, value)
    if ptr_is_null(old) == 0 and is_tagged_int(old) == 0:
        pcc_gc_release_known(old)


@c_abi_export("pcc_gc_publish_owned_root")
def pcc_gc_publish_owned_root(slot) -> int:
    """Publish the fresh owner already stored in a registered private root.

    The producer's result is stored before any call or safepoint. The slot
    already owns that reference; this operation neither retains it nor
    exports a raw address. GC0 has no root write barrier, so it needs no
    address lease just to call that barrier. A backend transition sees the
    already published root. Tracing/moving modes keep the full lease and
    authoritative reload protocol, including its failure status.
    """
    if ptr_is_null(slot) != 0:
        return -1
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0
    ):
        return 0
    token: int = pcc_gc_foreign_lease_acquire(slot)
    if token < 0:
        return token
    value = load_ptr(slot, 0)
    return pcc_gc_foreign_lease_release(slot, token)


@c_abi_export("pcc_gc_root_copy_lease")
def pcc_gc_root_copy_lease(destination, source) -> int:
    """Retain an authoritative root into an empty root and lease its address.

    Destination is an already registered owning root. Source is an owning
    root, or a slot no other carrier rebinds during the copy. Both addresses
    remain valid throughout this operation; source is not a raw value copied
    into an unregistered local. The one collector's lease pins nothing and
    keeps no writer out, so a heap slot other carriers rebind is read through
    its owner instead (py_list_getitem, py_instance_get_field), which retains
    the value under the owner's lock. On success the destination owns one
    extra reference and the returned lease token, which must be released
    through destination. NULL/tagged values return the ordinary no-op token.
    A destination that is not empty, or that another carrier fills first,
    answers -4. No Python exception is changed. A negative result leaves both
    owners unchanged.
    Caller holds no outer graph transaction; use the split form for lookup.
    """
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    # py_incref's gate: one thread on backend 0, no probe, no log. For a
    # NULL, tagged or ordinary live object the transaction below only takes
    # the count-only lease, adds one reference and publishes the value into
    # the empty destination; do exactly that. Anything else takes it.
    if (
        load_i32(global_addr("pcc_gc_refcount_fast"), 0) != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
    ):
        if ptr_is_null(load_ptr(destination, 0)) == 0:
            return -4
        fast = load_ptr(source, 0)
        if ptr_is_null(fast) != 0 or is_tagged_int(fast) != 0:
            store_ptr(destination, 0, fast)
            return 0
        fast_tag: int = load_i32(fast, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (
            (fast_tag >= PY_TYPE_NONE and fast_tag < PY_TYPE_CONTINUATION)
            or fast_tag == PY_TYPE_CPY_HANDLE
            or (fast_tag >= PY_TYPE_USER and fast_tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            fast_rc: int = load_i64(fast, PYOBJECTHEADER_REFCOUNT_OFFSET)
            if (load_i32(fast, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0 and fast_rc >= 0:
                fast_token: int = pcc_gc_foreign_lease_acquire(source)
                if fast_token >= 0:
                    store_i64(fast, PYOBJECTHEADER_REFCOUNT_OFFSET, fast_rc + 1)
                    store_ptr(destination, 0, fast)
                return fast_token
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0:
        if load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0:
            # Threaded GC0 without the probe. The source owner keeps its
            # object alive, so one atomic reference and one compare-and-swap
            # into the empty destination are the whole transaction, and the
            # token is the no-op one. The swap gives one of two carriers
            # copying into the same destination the root; the other undoes
            # its reference, which the source owner keeps above zero, and
            # answers -4. No graph lock, so carriers copying their own roots
            # do not serialize.
            if ptr_is_null(load_ptr(destination, 0)) == 0:
                return -4
            shared = load_ptr(source, 0)
            if ptr_is_null(shared) != 0 or is_tagged_int(shared) != 0:
                if ptr_is_null(shared) != 0:
                    return 0
                if atomic_cas_i64(
                    destination, 0, 0, ptr_to_int(shared), "release", "relaxed",
                ) != 0:
                    return -4
                return 0
            shared_tag: int = load_i32(shared, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if (
                (shared_tag >= PY_TYPE_NONE and shared_tag < PY_TYPE_CONTINUATION)
                or shared_tag == PY_TYPE_CPY_HANDLE
                or (shared_tag >= PY_TYPE_USER and shared_tag < PY_TYPE_CEXT_TAG_BASE)
            ):
                if (load_i32(shared, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                    if atomic_cas_i64(
                        destination, 0, 0, ptr_to_int(shared), "release", "relaxed",
                    ) != 0:
                        return -4
                    return 0
                if atomic_load_i64(shared, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed") >= 0:
                    atomic_rmw_i64("add", shared, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")
                    if atomic_cas_i64(
                        destination, 0, 0, ptr_to_int(shared), "release", "relaxed",
                    ) != 0:
                        atomic_rmw_i64(
                            "add", shared, PYOBJECTHEADER_REFCOUNT_OFFSET, -1, "relaxed",
                        )
                        return -4
                    return 0
    _gc_backend_fast()
    pcc_py_gc_minor_graph_lock()
    return _gc_root_copy_lease_locked(destination, source)


def _gc_root_copy_lease_locked(destination, source) -> int:
    # Allocate fixed-frame scratch only after the caller owns the graph lock.
    # Its no-park depth also covers this helper's entry poll until plan init;
    # the public entry/lock wait must not expose uninitialized plan words.
    plan = stack_alloc(128)
    # Configuration may change while acquiring the graph lock, before our
    # first address lease exists. Use the backend of this transaction.
    backend: int = _gc_backend_fast()
    pcc_gc_store_root_plan_init(plan, backend)
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        pcc_py_gc_minor_graph_unlock()
        return -4
    # Acquire reloads/resolves source after any contended outer-lock wait.
    # Its nested unlock cannot park while this transaction owns the lock.
    token: int = pcc_gc_foreign_lease_acquire(source)
    if token >= 0:
        value = load_ptr(source, 0)
        if pcc_gc_store_root_plan_commit_locked(plan, destination, value) == 0:
            released: int = pcc_gc_foreign_lease_release(source, token)
            token = -4 if released == 0 else -3
    pcc_py_gc_minor_graph_unlock()
    # Deferred diagnostics/refcount work runs only after the destination and
    # counted lease have been published, never while a borrowed raw copy is
    # the sole description of an operand.
    pcc_gc_store_root_plan_finish(plan)
    return token


@c_abi_export("pcc_gc_root_move")
def pcc_gc_root_move(destination, source) -> int:
    """Move one owner between distinct registered roots, without a raw return.

    Destination must be empty. A lease already owned by source, if any, moves
    with the value and must subsequently be released through destination.
    Neither references nor lease counts change. Failure leaves owners intact.
    """
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0
    ):
        # As in pcc_gc_root_copy_borrowed_lease: GC0 neither moves nor traces
        # roots concurrently (its cycle collection stops the world) and roots
        # have no barrier, so the move is two plain stores. No graph lock, so
        # concurrent threads do not serialize here.
        if ptr_is_null(load_ptr(destination, 0)) == 0:
            return -4
        store_ptr(destination, 0, load_ptr(source, 0))
        store_ptr(source, 0, null())
        return 0
    _gc_backend_fast()
    pcc_py_gc_minor_graph_lock()
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        pcc_py_gc_minor_graph_unlock()
        return -4
    value = pcc_gc_resolve_root_slot_unlocked(source, 0)
    store_ptr(destination, 0, value)
    store_ptr(source, 0, null())
    pcc_py_gc_minor_graph_unlock()
    return 0


@c_abi_export("pcc_gc_root_copy_borrowed_lease")
def pcc_gc_root_copy_borrowed_lease(destination, source) -> int:
    """Owning destination from an authoritative borrowed slot.

    A parameter's borrowed root must not use the owning-slot resolver: healing
    that source does not acquire/release a reference. Destination still gains
    one owner and an independently counted lease before outer graph unlock.
    Source is a registered borrowed root, or traced borrowed heap metadata
    whose containing object/payload already has a caller-owned address lease.
    The actual source owner must remain live for the invocation.
    Caller holds no outer graph transaction; use the split form for lookup.
    """
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0
    ):
        # GC0 neither moves nor traces roots concurrently (its cycle
        # collection stops the world), and roots have no barrier: the copy
        # is one owner and a plain store, with the no-op lease token. No
        # graph lock, so concurrent threads do not serialize here.
        if ptr_is_null(load_ptr(destination, 0)) == 0:
            return -4
        copied = load_ptr(source, 0)
        if is_tagged_int(copied) == 0 and ptr_is_null(copied) == 0:
            py_incref(copied)
        store_ptr(destination, 0, copied)
        return 0
    _gc_backend_fast()
    pcc_py_gc_minor_graph_lock()
    return _gc_root_copy_borrowed_lease_locked(destination, source)


def _gc_root_copy_borrowed_lease_locked(destination, source) -> int:
    # As above, no plan frame exists during public entry or graph-lock wait.
    # Both plans are initialized before any outer unlock can admit a stop.
    plan = stack_alloc(128)
    rollback = stack_alloc(128)
    backend: int = _gc_backend_fast()
    pcc_gc_store_root_plan_init(plan, backend)
    pcc_gc_store_root_plan_init(rollback, backend)
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        pcc_py_gc_minor_graph_unlock()
        return -4
    value = pcc_gc_load_borrowed_ptr(null(), source)
    token: int = -4
    if pcc_gc_store_root_plan_commit_locked(plan, destination, value) != 0:
        token = pcc_gc_foreign_lease_acquire(destination)
        if token < 0:
            # No raw temporary reaches the deferred release. The rollback
            # prepare clears destination under the same graph transaction.
            pcc_gc_store_root_plan_commit_locked(rollback, destination, null())
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_root_plan_finish(plan)
    pcc_gc_store_root_plan_finish(rollback)
    return token


@c_abi_export("pcc_gc_root_copy_owned_prepare_locked")
def pcc_gc_root_copy_owned_prepare_locked(destination, source, plan) -> int:
    """Retain a source into an empty traced owner without exporting an address.

    The caller holds the graph lock and keeps both slot addresses valid.
    Source is an owning root or an owned heap field whose payload is protected.
    Destination stays registered until consumed; a later raw-address consumer
    must acquire its own lease. Finish plan128 after the outermost unlock.
    """
    pcc_gc_store_root_plan_init(plan, _gc_backend_fast())
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        return -4
    value = pcc_gc_resolve_root_slot_unlocked(source, 0)
    if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
        # Keep the address-lease path's rejection of terminal objects. The
        # copied owner does not reserve an address or a backend transition.
        if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & 524288) != 0:
            return -1
    if pcc_gc_store_root_plan_commit_locked(plan, destination, value) == 0:
        return -4
    return 0


@c_abi_export("pcc_gc_root_copy_local")
def pcc_gc_root_copy_local(destination, source, source_borrowed: int) -> int:
    """Copy between registered private roots without exporting an address.

    Both slots belong to this activation; neither is a shared global or heap
    field. The source owner stays live and its binding is not concurrently
    changed. Destination is distinct and empty. Success adds one destination
    owner, returns zero, and creates no address lease. A later raw consumer
    must acquire its own lease. Borrowed sources must not transfer references
    when relocation heals their slot.
    """
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if source_borrowed != 0 and source_borrowed != 1:
        return -1
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0
    ):
        # The existing borrowed-root GC0 copy has the same nonmoving proof.
        # Private owning roots need no resolver or address transaction either.
        if ptr_is_null(load_ptr(destination, 0)) == 0:
            return -4
        value = load_ptr(source, 0)
        if is_tagged_int(value) == 0 and ptr_is_null(value) == 0:
            py_incref(value)
        store_ptr(destination, 0, value)
        return 0
    _gc_backend_fast()
    pcc_py_gc_minor_graph_lock()
    return _gc_root_copy_local_locked(destination, source, source_borrowed)


def _gc_root_copy_local_locked(destination, source, source_borrowed: int) -> int:
    # Keep this fallback's fixed frame out of every public fast/early path.
    # The held graph lock prevents parking until prepare initializes it.
    plan = stack_alloc(128)
    status: int = -4
    if source_borrowed == 0:
        status = pcc_gc_root_copy_owned_prepare_locked(destination, source, plan)
    else:
        pcc_gc_store_root_plan_init(plan, _gc_backend_fast())
        if ptr_is_null(load_ptr(destination, 0)) != 0:
            value = pcc_gc_load_borrowed_ptr(null(), source)
            valid: int = 1
            if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
                if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & 524288) != 0:
                    valid = 0
                    status = -1
            if valid != 0:
                if pcc_gc_store_root_plan_commit_locked(plan, destination, value) != 0:
                    status = 0
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_root_plan_finish(plan)
    return status


@c_abi_export("pcc_gc_root_copy")
def pcc_gc_root_copy(destination, source) -> int:
    """Retain an authoritative root into an empty root: a status, no lease.

    The one collector's root copy. Destination is an already registered,
    empty owning root. Source is an owning root, or a traced owning slot
    (a module global, a heap field) whose container the caller keeps alive.
    Both addresses stay valid throughout. Success adds one destination owner
    and returns 0; nothing is leased, so nothing is released afterwards. A
    negative result leaves both owners unchanged: -1 invalid slots or a
    terminal object, -4 a nonempty destination or a failed store. No Python
    exception is changed. Caller holds no outer graph transaction.
    """
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    # py_incref's gate (one thread, or atomic counts) with the log off: a
    # NULL, tagged, immortal or ordinary live object needs one reference and
    # a plain store. Other tags, dying counts and the diagnostic paths take
    # the graph transaction below.
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0:
        atomic: int = load_i32(global_addr("pcc_gc_refcount_atomic"), 0)
        if atomic != 0 or load_i32(global_addr("pcc_gc_refcount_fast"), 0) != 0:
            if ptr_is_null(load_ptr(destination, 0)) == 0:
                return -4
            value = load_ptr(source, 0)
            if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
                store_ptr(destination, 0, value)
                return 0
            tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if (
                (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
                or tag == PY_TYPE_CPY_HANDLE
                or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
            ):
                if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                    store_ptr(destination, 0, value)
                    return 0
                if atomic != 0:
                    if atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed") >= 0:
                        atomic_rmw_i64("add", value, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")
                        store_ptr(destination, 0, value)
                        return 0
                else:
                    count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)
                    if count >= 0:
                        store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)
                        store_ptr(destination, 0, value)
                        return 0
    _gc_backend_fast()
    pcc_py_gc_minor_graph_lock()
    return _gc_root_copy_local_locked(destination, source, 0)


@c_abi_export("pcc_gc_root_copy_borrowed")
def pcc_gc_root_copy_borrowed(destination, source) -> int:
    """As pcc_gc_root_copy, from an authoritative borrowed slot.

    Source is a registered borrowed root, or traced borrowed metadata whose
    container the caller keeps alive; its actual owner stays live for the
    call, and reading it transfers no reference. Destination gains one owner.
    Status only, with pcc_gc_root_copy's codes; nothing is leased.
    """
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0
        and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0
    ):
        # The one collector neither moves nor traces roots concurrently (its
        # cycle collection stops the world), and roots have no barrier: one
        # owner and a plain store. No graph lock, so threads do not serialize.
        if ptr_is_null(load_ptr(destination, 0)) == 0:
            return -4
        copied = load_ptr(source, 0)
        if is_tagged_int(copied) == 0 and ptr_is_null(copied) == 0:
            py_incref(copied)
        store_ptr(destination, 0, copied)
        return 0
    _gc_backend_fast()
    pcc_py_gc_minor_graph_lock()
    return _gc_root_copy_local_locked(destination, source, 1)


@c_abi_export("pcc_gc_root_copy_prepare_locked")
def pcc_gc_root_copy_prepare_locked(destination, source, source_borrowed: int, plan) -> int:
    """The one collector's split root copy, inside an existing transaction.

    pcc_gc_root_copy_lease_prepare_locked without the address lease: the
    caller holds the same lock the lease form required and keeps both slots
    valid. plan has 128 writable bytes; finish it with
    pcc_gc_store_root_plan_finish after the outermost unlock, on success and
    failure alike. A status only: 0, -1 invalid slots, -4 a nonempty
    destination or a failed store, with both owners unchanged.
    """
    pcc_gc_store_root_plan_init(plan, _gc_backend_fast())
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if source_borrowed != 0 and source_borrowed != 1:
        return -1
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        return -4
    value = null()
    if source_borrowed == 0:
        value = load_ptr(source, 0)
    else:
        value = pcc_gc_load_borrowed_ptr(null(), source)
    if pcc_gc_store_root_plan_commit_locked(plan, destination, value) == 0:
        return -4
    return 0


@c_abi_export("pcc_gc_root_copy_lease_prepare_locked")
def pcc_gc_root_copy_lease_prepare_locked(destination, source, source_borrowed: int, plan) -> int:
    """Publish a copied owner/lease inside an existing graph transaction.

    Runtime configuration is complete and the caller owns the graph lock.
    plan has 256 writable bytes and must be finished after outermost unlock,
    including failures. Slot preconditions match the ordinary copy helpers.
    """
    backend: int = _gc_backend_fast()
    pcc_gc_store_root_plan_init(plan, backend)
    rollback = ptr_add(plan, 128)
    pcc_gc_store_root_plan_init(rollback, backend)
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return -1
    if ptr_eq(destination, source) != 0:
        return -1
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        return -4
    if source_borrowed == 0:
        token: int = pcc_gc_foreign_lease_acquire(source)
        if token < 0:
            return token
        value = load_ptr(source, 0)
        if pcc_gc_store_root_plan_commit_locked(plan, destination, value) == 0:
            if pcc_gc_foreign_lease_release(source, token) != 0:
                return -3
            return -4
        return token
    value = pcc_gc_load_borrowed_ptr(null(), source)
    if pcc_gc_store_root_plan_commit_locked(plan, destination, value) == 0:
        return -4
    token = pcc_gc_foreign_lease_acquire(destination)
    if token < 0:
        pcc_gc_store_root_plan_commit_locked(rollback, destination, null())
    return token


@c_abi_export("pcc_gc_root_copy_lease_finish")
def pcc_gc_root_copy_lease_finish(plan) -> None:
    pcc_gc_store_root_plan_finish(plan)
    pcc_gc_store_root_plan_finish(ptr_add(plan, 128))


@c_abi_export("pcc_gc_try_store_ptr_take")
def pcc_gc_try_store_ptr_take(owner, slot, value) -> int:
    if ptr_is_null(slot) != 0:
        return 0
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, 0, 0, owner)
    old = load_ptr(slot, 0)
    store_ptr(slot, 0, value)
    # Same-value stores still consume the incoming additional owner.
    if is_tagged_int(old) == 0 and ptr_is_null(old) == 0:
        py_decref(old)
    return 1


@c_abi_export("pcc_gc_try_take_ptr")
def pcc_gc_try_take_ptr(owner, slot):
    if ptr_is_null(slot) != 0:
        return null()
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 3, 0, 0, owner)
    value = load_ptr(slot, 0)
    store_ptr(slot, 0, global_load_ptr("py_None"))
    return value


def _frame_registry_inactive() -> int:
    # GC0 without frame roots registers nothing. Decide it here, in the thin
    # entry every compiled frame calls, before entering the registry body
    # (whose prologue and slot setup cost more than the early return). The
    # runtime publishes the three-word condition as one word.
    return load_i32(global_addr("pcc_gc_frame_registry_inactive"), 0)


@c_abi_export("pcc_gc_frame_enter")
def pcc_gc_frame_enter(frame_map, slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    pcc_gc_note_frame_enter(frame_map, slots)
    return


@c_abi_export("pcc_gc_frame_leave")
def pcc_gc_frame_leave(slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    pcc_gc_note_frame_leave(slots)
    return


@c_abi_export("pcc_gc_frame_enter_lifo")
def pcc_gc_frame_enter_lifo(frame_map, slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    pcc_gc_note_frame_enter_lifo(frame_map, slots)
    return


@c_abi_export("pcc_gc_frame_leave_lifo")
def pcc_gc_frame_leave_lifo(slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    pcc_gc_note_frame_leave_lifo(slots)
    return


# Mapped entries: frames of code that carries precise stack-map records. The
# stack walk roots them while it is active (main publishes the table before
# any frame enters), so they register only when no walk can see them. A
# frame's enter and leave run under the same walk state.
@c_abi_export("pcc_gc_frame_enter_mapped")
def pcc_gc_frame_enter_mapped(frame_map, slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    if pcc_gc_frame_slots_walked(slots) != 0:
        return
    pcc_gc_note_frame_enter(frame_map, slots)
    return


@c_abi_export("pcc_gc_frame_leave_mapped")
def pcc_gc_frame_leave_mapped(slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    if pcc_gc_frame_slots_walked(slots) != 0:
        return
    pcc_gc_note_frame_leave(slots)
    return


@c_abi_export("pcc_gc_frame_enter_lifo_mapped")
def pcc_gc_frame_enter_lifo_mapped(frame_map, slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    if pcc_gc_frame_slots_walked(slots) != 0:
        return
    pcc_gc_note_frame_enter_lifo(frame_map, slots)
    return


@c_abi_export("pcc_gc_frame_leave_lifo_mapped")
def pcc_gc_frame_leave_lifo_mapped(slots) -> None:
    if _frame_registry_inactive() != 0:
        return
    if pcc_gc_frame_slots_walked(slots) != 0:
        return
    pcc_gc_note_frame_leave_lifo(slots)
    return


def _gc_automatic_collection_enabled() -> int:
    # gc.disable() and threshold0 == 0 turn automatic collection off.
    if atomic_load_i32(global_addr("py_gc_enabled"), 0, "acquire") == 0:
        return 0
    if atomic_load_i32(global_addr("py_gc_threshold0"), 0, "acquire") <= 0:
        return 0
    return 1


def _gc_return_free_slabs() -> None:
    # A full collection is where slabs become empty in numbers: give them
    # back to the system. A raw slab is unmapped; an object slab keeps its
    # mapping and span and gives its pages back, to be carved again when
    # its size class next needs cells.
    pcc_allocator_trim()
    pcc_allocator_trim_objects()


def _gc_full_turn() -> int:
    # One turn of the running full collection. A handover that has begun is
    # brought to its end, in further stops of the same bound: waiting for
    # the next request would halve the rate at which garbage goes.
    stepped: int = pcc_gc_backend0_full_step()
    more: int = 8
    while (stepped == 1 and more > 0
            and atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") != 0):
        stepped = pcc_gc_backend0_full_step()
        more = more - 1
    return stepped


def _gc_verdict_generation(handed: int) -> int:
    # The generation whose statistics count a young collection. The one that
    # judges the last piece of a full collection completes it: 2.
    if handed != 0 and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0:
        return 2
    return 0


def _gc_generation_due(young_runs: int, middle_runs: int, pending: int, after_full: int) -> int:
    # CPython's gc_select_generation. The middle generation is due after more
    # than threshold1 young collections, and a full collection after more than
    # threshold2 of the middle one, once a quarter of what the last one left
    # has come to the tracked population since. pcc/proof/generations.py.
    if middle_runs > atomic_load_i32(global_addr("py_gc_threshold2"), 0, "acquire") and pending >= after_full // 4:
        return 2
    if young_runs > atomic_load_i32(global_addr("py_gc_threshold1"), 0, "acquire"):
        return 1
    return 0


def _gc_full_pending(tracked: int) -> int:
    # What has come to the tracked population since the last full collection.
    # CPython's count of it falls with nothing that dies, so this one starts
    # again from what a big drop leaves: garbage would wait otherwise until
    # the program is as large as before.
    base: int = atomic_load_i64(global_addr("pcc_gc_tracked_full_base"), 0, "relaxed")
    if tracked < base:
        atomic_store_i64(global_addr("pcc_gc_tracked_full_base"), 0, tracked, "relaxed")
        return 0
    return tracked - base


def _gc_maybe_auto_collect() -> None:
    # The automatic collection pending for GC0..GC3 (they share the flag
    # that compiled gates poll with GC4's automatic step). py_gc_track
    # schedules GC0's and GC3's from tracking growth; GC1/GC2's collector
    # thread requests the sweep of each mark it completes. One thread takes
    # the request and collects with the world stopped, as an explicit
    # gc.collect() does. A collection already in progress (its finalizers
    # reach gates too) or a disabled collector drops it; the next growth or
    # completed mark requests another.
    if pcc_thread_no_park_depth() != 0 or pcc_py_gc_minor_graph_lock_depth() != 0 or pcc_thread_owns_stopped_world() != 0:
        return
    pending = global_addr("pcc_gc_backend4_auto_step_pending")
    requested: int = atomic_rmw_i32("xchg", pending, 0, 0, "acq_rel")
    if atomic_load_i32(global_addr("pcc_signal_pending"), 0, "acquire") != 0:
        # Bit 1 sends loops here while a signal waits for the main thread.
        atomic_rmw_i32("or", pending, 0, 2, "release")
    if (requested & 1) == 0:
        return
    # A full collection of the fused collector runs in bounded stops or on
    # its collector thread (freestanding_gc_backend0_incremental.py). Every
    # request is this thread's turn to advance or assist it, also while
    # automatic collection is off, when the cycle only releases its view.
    # When it has ended, its candidates are young again and a young
    # collection decides among them now. References the collector thread
    # ended up owning are released here: that may run a finalizer.
    if atomic_load_i64(global_addr("pcc_gc_full_release_head"), 0, "acquire") != 0:
        pcc_gc_backend0_full_drain_releases()
    stepped: int = 0
    if (atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0
            and atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") == 0):
        stepped = _gc_full_turn()
    if atomic_load_i32(global_addr("pcc_gc_full_handover_active"), 0, "acquire") != 0:
        # A young view must not decide on only part of the full candidates.
        # A subsequent allocation tick (or the worker) advances the handover.
        return
    paced: int = atomic_rmw_i32(
        "xchg", global_addr("pcc_gc_full_slice_pending"), 0, 0, "acq_rel"
    )
    completed: int = atomic_rmw_i32(
        "xchg", global_addr("pcc_gc_full_finished"), 0, 0, "acq_rel"
    )
    if _gc_automatic_collection_enabled() == 0:
        return
    if atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") != 0:
        return
    # Generational pacing of the fused collector: a young collection
    # examines the containers tracked since the last collection, and every
    # so often also those that the last young collections kept.
    pcc_gc_tracked_count_flush()
    tracked_now: int = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
    after_full: int = atomic_load_i64(global_addr("pcc_gc_tracked_after_full"), 0, "relaxed")
    pending_full: int = _gc_full_pending(tracked_now)
    young_runs: int = load_i32(global_addr("pcc_gc_backend0_young_collections"), 0)
    if completed == 0 and paced != 0:
        # The request came from the full collection's pacing: a young
        # collection runs only when tracking growth asks for one too.
        grown: int = tracked_now - atomic_load_i64(
            global_addr("pcc_gc_tracked_after_collect"), 0, "relaxed"
        )
        if grown < atomic_load_i32(global_addr("py_gc_threshold0"), 0, "acquire"):
            return
    if atomic_load_i32(global_addr("pcc_gc_tracking_young_bit"), 0, "acquire") == 0:
        # No generations: every collection is a stopped-world full one.
        pcc_gc_collect(2)
    else:
        middle_runs: int = load_i32(global_addr("pcc_gc_backend0_middle_collections"), 0)
        due: int = 0
        if atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0 and completed == 0:
            due = _gc_generation_due(young_runs, middle_runs, pending_full, after_full)
        if completed != 0:
            pcc_gc_young_request_set(3)
            pcc_gc_collect(_gc_verdict_generation(completed))
        elif due == 1:
            pcc_gc_young_request_set(2)
            pcc_gc_collect(1)
        else:
            pcc_gc_young_request_set(1)
            pcc_gc_collect(0)
        # The full collection hands its candidates over in pieces. One turn
        # judges a few of them, each in a stop of its own, so that garbage
        # goes about as fast as allocation asks the cycle to work.
        pieces: int = 1
        while (completed != 0 and pieces < 4
                and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0
                and atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") == 0
                and _gc_automatic_collection_enabled() != 0
                and _gc_full_turn() == 2):
            atomic_store_i32(global_addr("pcc_gc_full_finished"), 0, 0, "release")
            pcc_gc_collect(_gc_verdict_generation(1))
            pieces = pieces + 1
        pcc_gc_young_request_set(0)
        if pieces > 1:
            # The request of the last piece is served. Allocation paces the
            # next turn: garbage must not take every safepoint in between.
            atomic_store_i32(pending, 0, 0, "release")
        if completed != 0 and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") == 0:
            # That young collection completed the full one.
            _gc_return_free_slabs()
            store_i32(global_addr("pcc_gc_backend0_young_collections"), 0, 0)
            store_i32(global_addr("pcc_gc_backend0_middle_collections"), 0, 0)
            pcc_gc_tracked_count_flush()
            left: int = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
            atomic_store_i64(global_addr("pcc_gc_tracked_after_full"), 0, left, "relaxed")
            atomic_store_i64(global_addr("pcc_gc_tracked_full_base"), 0, left, "relaxed")
        elif due == 2 and stepped == 0 and pcc_gc_backend0_full_begin() != 0:
            store_i32(global_addr("pcc_gc_backend0_young_collections"), 0, 0)
            store_i32(global_addr("pcc_gc_backend0_middle_collections"), 0, 0)
        elif due == 1:
            store_i32(global_addr("pcc_gc_backend0_young_collections"), 0, 0)
            store_i32(global_addr("pcc_gc_backend0_middle_collections"), 0, middle_runs + 1)
        else:
            store_i32(global_addr("pcc_gc_backend0_young_collections"), 0, young_runs + 1)
    pcc_gc_tracked_count_flush()
    atomic_store_i64(
        global_addr("pcc_gc_tracked_after_collect"),
        0,
        atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire"),
        "relaxed",
    )


@c_abi_export("pcc_gc_safepoint")
def pcc_gc_safepoint() -> None:
    pcc_gc_note_safepoint()
    # Emitted only at application gates of compiled program code.
    pcc_thread_safepoint_gate()
    _gc_maybe_auto_collect()
    pcc_gc_external_resource_poll()
    return


def _py_gc_callbacks_ensure():
    callbacks = global_load_ptr("py_gc_callbacks")
    if ptr_is_null(callbacks) != 0:
        callbacks = py_list_new(0)
        if ptr_is_null(callbacks) != 0:
            return null()
        global_store_ptr("py_gc_callbacks", callbacks)
    return callbacks


@c_abi_export("py_gc_callbacks_list")
def py_gc_callbacks_list():
    callbacks = _py_gc_callbacks_ensure()
    if ptr_is_null(callbacks) == 0:
        py_incref(callbacks)
    return callbacks


@c_abi_export("py_gc_callbacks_append")
def py_gc_callbacks_append(callback) -> None:
    callbacks = _py_gc_callbacks_ensure()
    if ptr_is_null(callbacks) != 0:
        return
    py_list_append(callbacks, callback)
    return


def _pcc_gc_callback_eq(a, b) -> int:
    if ptr_eq(a, b) != 0:
        return 1
    if ptr_is_null(a) != 0:
        return 0
    if ptr_is_null(b) != 0:
        return 0
    if is_tagged_int(a) != 0 or is_tagged_int(b) != 0:
        return py_obj_eq(a, b)
    a = a
    b = b
    if ptr_eq(a, b) != 0:
        return 1
    if load_i32(a, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
        if load_i32(b, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
            if ptr_eq(load_ptr(a, 56), load_ptr(b, 56)) != 0:
                a_captures = pcc_gc_load_ptr(a, ptr_add(a, 64))
                b_captures = pcc_gc_load_ptr(b, ptr_add(b, 64))
                return py_obj_eq(a_captures, b_captures)
    return py_obj_eq(a, b)


@c_abi_export("py_gc_callbacks_remove")
def py_gc_callbacks_remove(callback) -> None:
    """gc.callbacks.remove(callback) with the callback equality below.

    The comparisons may run Python code, so they run on a copy taken in one
    list transaction; the first equal callback is then removed from the
    shared list by identity, as list.remove does in its own transaction.
    """
    callbacks = _py_gc_callbacks_ensure()
    if ptr_is_null(callbacks) != 0:
        return
    snapshot = py_list_copy(callbacks)
    if ptr_is_null(snapshot) != 0:
        return
    length: int = py_list_len(snapshot)
    i: int = 0
    while i < length:
        existing = py_list_get(snapshot, i)
        if ptr_is_null(existing) != 0:
            py_decref(snapshot)
            return
        equal: int = _pcc_gc_callback_eq(existing, callback)
        if py_err_occurred() != 0:
            py_decref(existing)
            py_decref(snapshot)
            return
        if equal != 0:
            py_list_remove(callbacks, existing)
            py_decref(existing)
            py_decref(snapshot)
            return
        py_decref(existing)
        i = i + 1
    py_decref(snapshot)
    py_list_remove(callbacks, callback)
    return


def _gc_info_put(info, name, name_len: int, value) -> None:
    key = py_str_new(name, name_len)
    if ptr_is_null(key) == 0 and ptr_is_null(value) == 0:
        py_dict_set(info, key, value)
    if ptr_is_null(key) == 0:
        py_decref(key)
    if ptr_is_null(value) == 0:
        py_decref(value)


def _pcc_gc_fire_callbacks(
    phase, phase_len: int, reason: int, collected: int, candidates: int, elapsed_us: int
) -> None:
    """Call the functions of gc.callbacks with ``phase`` and a dict of what
    the collection did, which is nothing yet at its start."""
    callbacks = global_load_ptr("py_gc_callbacks")
    if ptr_is_null(callbacks) != 0:
        return
    if load_i32(global_addr("py_gc_callbacks_firing"), 0) != 0:
        return
    n: int = py_list_len(callbacks)
    if n <= 0:
        return

    store_i32(global_addr("py_gc_callbacks_firing"), 0, 1)
    phase_obj = py_str_new(phase, phase_len)
    info = py_dict_new()
    if ptr_is_null(phase_obj) != 0 or ptr_is_null(info) != 0:
        if ptr_is_null(phase_obj) == 0:
            py_decref(phase_obj)
        if ptr_is_null(info) == 0:
            py_decref(info)
        store_i32(global_addr("py_gc_callbacks_firing"), 0, 0)
        return
    _gc_info_put(info, cstr("generation"), 10, py_int_from_i64(reason if reason == 0 or reason == 1 else 2))
    _gc_info_put(info, cstr("collected"), 9, py_int_from_i64(collected))
    _gc_info_put(info, cstr("uncollectable"), 13, py_int_from_i64(0))
    _gc_info_put(info, cstr("candidates"), 10, py_int_from_i64(candidates))
    _gc_info_put(info, cstr("duration"), 8, py_float_from_f64(elapsed_us / 1000000.0))

    i: int = 0
    while i < n:
        callback = py_list_get(callbacks, i)
        if ptr_is_null(callback) == 0:
            args = py_tuple_new(2)
            if ptr_is_null(args) == 0:
                py_tuple_set_item(args, 0, phase_obj)
                py_tuple_set_item(args, 1, info)
                result = py_obj_call(callback, args, global_load_ptr("py_None"))
                if ptr_is_null(result) == 0:
                    py_decref(result)
                py_decref(args)
            if py_err_occurred() != 0:
                py_err_report_unraisable(cstr("Exception ignored while calling GC callback"), callback)
            py_decref(callback)
        i = i + 1

    py_decref(info)
    py_decref(phase_obj)
    store_i32(global_addr("py_gc_callbacks_firing"), 0, 0)
    return


@c_abi_export("pcc_gc_collect")
def pcc_gc_collect(reason: int) -> int:
    """Collect now. *reason* is the generation whose statistics count it.

    A full collection unless this thread asked for a young one; any reason
    but 0 and 1 counts for generation 2.
    """
    backend: int = _gc_backend_fast()
    # Reentrancy guard (CPython gc.collecting semantics): a gc.collect() invoked
    # from a finalizer (__del__) that runs DURING an in-progress tracing collect
    # must be a no-op. Otherwise the reentrant mark re-whitens objects the outer
    # sweep is mid-iteration on (clobbering its GC_SWEEP_CANDIDATE/1024 flags) and
    # the reentrant sweep frees nodes the outer _sweep_unreachable still holds ->
    # use-after-free segfault on #1/#2/#3/#4. The outer collect keeps
    # pcc_gc_explicit_collect_active set across its whole begin..end (mark+sweep)
    # window, so a non-zero value here means we are reentrant; return 0 before any
    # STW/callbacks (re-entering STW on an already-stopped world would also hang).
    # #0 (refcount+cycle) never sets the flag and is reentrancy-safe already.
    # See gc-5backend-reentrant-collect-during-finalizer-no-libpython.md.
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 1, reason, backend, null())
    _pcc_gc_fire_callbacks(cstr("start"), 5, reason, 0, 0, 0)
    collected: int = 0
    # G-P3: time backend 0's explicit cycle collect (its only
    # pause-like window) so pause telemetry covers all backends.
    # A collection a finalizer asks for does nothing and is not counted.
    counted: int = 1 if atomic_load_i32(global_addr("py_gc_collecting"), 0, "acquire") == 0 else 0
    pcc_gc_tracked_count_flush()
    candidates: int = atomic_load_i32(global_addr("py_gc_tracked_count"), 0, "acquire")
    if reason != 2 and pcc_gc_young_requested() != 0:
        # Only what was tracked since the last collection.
        candidates = candidates - atomic_load_i64(
            global_addr("pcc_gc_tracked_after_collect"), 0, "relaxed"
        )
    pause_t0: int = pcc_runtime_monotonic_us()
    collected = py_gc_collect()
    pause_t1: int = pcc_runtime_monotonic_us()
    pcc_gc_record_explicit_pause(pause_t0, pause_t1)
    if counted != 0:
        generation: int = reason if reason == 0 or reason == 1 else 2
        pcc_gc_note_generation(generation, 1, collected, candidates, pause_t1 - pause_t0)
    if pcc_gc_young_requested() == 0:
        # A full collection, not an automatic young one.
        _gc_return_free_slabs()
    # Release callbacks run after the tracing world is resumed. The shared
    # C-kernel registry has a zero-ready fast path and contains no PyObjects.
    pcc_gc_external_resource_poll()
    _pcc_gc_fire_callbacks(cstr("stop"), 4, reason, collected, candidates, pause_t1 - pause_t0)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(2, 2, collected, backend, null())
    return collected


pcc_gc_pin = extern("pcc_gc_pin", (c_ptr,), c_void)


@c_abi_export("pcc_gc_pin_slot_for_take")
def pcc_gc_pin_slot_for_take(slot, keep_pinned: int) -> int:
    """Pin a call root's object before pcc_gc_take_pinned_slot; return its prior pin.

    Compiled code hands the object to a call as a raw argument. A moving
    collector must not relocate it between the load and the pin, so those
    run inside a graph transaction. GC0 never relocates and the root belongs
    to this activation, so it pins without taking the global lock.
    """
    value = load_ptr(slot, 0)
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return PY_FLAG_GC_PINNED if keep_pinned != 0 else 0
    if load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0:
        # Nothing can move the object between the load and the pin: GC0 and
        # the nonmoving GC1/GC2 never relocate, and a count-free collector
        # keeps in place what this thread's stack slot names.
        prior: int = PY_FLAG_GC_PINNED
        if keep_pinned == 0:
            prior = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_PINNED
        pcc_gc_pin(value)
        return prior
    pcc_py_gc_minor_graph_lock()
    current = pcc_gc_load_ptr(null(), slot)
    moved_prior: int = PY_FLAG_GC_PINNED
    if keep_pinned == 0:
        moved_prior = 0
        if ptr_is_null(current) == 0 and is_tagged_int(current) == 0:
            moved_prior = load_i32(current, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_PINNED
    pcc_gc_pin(current)
    pcc_py_gc_minor_graph_unlock()
    return moved_prior


@c_abi_export("pcc_gc_immortalize")
def pcc_gc_immortalize(o) -> None:
    # Set PY_FLAG_IMMORTAL (0x1) so py_incref/py_decref stop touching this
    # object's refcount cache line. The one collector never moves it.
    # New references are not counted from here on, so the collector, which
    # subtracts every reference it finds, may not see the object as a
    # candidate. Untracked, it keeps what it refers to, as a builtin type does.
    if ptr_is_null(o) != 0:
        return
    if is_tagged_int(o) != 0:
        return
    atomic_rmw_i32("or", o, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
    py_gc_untrack(o)
    return


_pcc_debug_bad_incref = extern("pcc_debug_bad_incref", (c_ptr, c_int32), c_void)
_pcc_debug_runtime_enabled = extern("pcc_debug_runtime_enabled_py", (), c_int64)


def _py_refcount_prepared_reset(prepared, o) -> None:
    store_ptr(prepared, 0, o)
    store_i64(prepared, 8, -1)
    store_i64(prepared, 16, 0)
    store_i64(prepared, 24, -1)
    store_i64(prepared, 32, 0)
    store_i64(prepared, 40, 0)
    store_i64(prepared, 48, 0)


def _debug_refuses_unmanaged(o, prepared) -> int:
    """PCC_DEBUG_RUNTIME: a value without managed provenance is refused
    before its header is read; finish reports it after the caller's lock.

    Every refcount prepare passes here: once the cache is known to be off
    (the first allocation fills it) the answer is one load, not a call.
    """
    if load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) == 0:
        return 0
    if _pcc_debug_runtime_enabled() == 0 or _ptr_can_have_header(o):
        return 0
    store_i64(prepared, 8, -1)
    store_i64(prepared, 48, 1)
    return 1


# PY_TYPE_CEXT_TAG_BASE is the first tag handed out by the extension registry.
# The generated ABI import is statically resolved by the runtime-library
# pipeline. Tags from PY_TYPE_USER_CLASS_START up to this boundary belong to
# pcc user classes and must be refcounted.
def _py_incref_prepare(o, prepared) -> None:
    _py_refcount_prepared_reset(prepared, o)
    if ptr_is_null(o) != 0:
        return
    if is_tagged_int(o) != 0:
        return
    backend: int = 0
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        backend = pcc_gc_backend()
    else:
        backend = load_i32(global_addr("pcc_gc_backend_selected"), 0)
    if _refcount_provenance_probe_enabled() != 0 and not _ptr_can_have_header(o):
        _note_unmanaged_refcount_op(1)
        return
    if _debug_refuses_unmanaged(o, prepared) != 0:
        return
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if (
        tag < PY_TYPE_NONE
        or (tag > PY_TYPE_DESCRIBED_LAYOUT and tag < PY_TYPE_USER)
        or (tag >= (PY_TYPE_CEXT_TAG_BASE) and pcc_capi_is_cext_type_tag(tag) == 0)
    ):
        if _pcc_debug_runtime_enabled() != 0:
            # Debug-invalid value: a store plan must not publish it, and the
            # diagnostic runs from finish once the caller dropped its lock.
            store_i64(prepared, 8, tag)
            store_i64(prepared, 48, 1)
        return
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    store_ptr(prepared, 0, o)
    store_i64(prepared, 8, tag)
    store_i64(prepared, 16, flags)
    store_i64(prepared, 24, backend)
    if (
        (
            tag == PY_TYPE_CONTINUATION
            or tag == PY_TYPE_VIRTUAL_THREAD
            or tag == PY_TYPE_VTHREAD_CHANNEL
        )
        and (flags & PY_FLAG_GC_TRACKED) == 0
        and _untracked_task_object_is_known(o, backend) == 0
    ):
        return
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return
    if load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) < 0:
        return  # already freed (poisoned); stray reference, skip
    new_rc: int = pcc_refcount_incref(o)
    store_i64(prepared, 32, new_rc)
    store_i64(prepared, 40, 1)


def _py_incref_finish(prepared) -> None:
    if load_i64(prepared, 48) != 0:
        _pcc_debug_bad_incref(load_ptr(prepared, 0), load_i64(prepared, 8))
        return
    if load_i64(prepared, 40) == 0:
        return
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(
            3,
            1,
            load_i64(prepared, 32),
            load_i64(prepared, 8),
            load_ptr(prepared, 0),
        )


@c_abi_export("pcc_gc_retain_plan_prepare_locked")
def pcc_gc_retain_plan_prepare_locked(plan, value):
    if ptr_is_null(plan) != 0:
        return null()
    _py_incref_prepare(value, plan)
    return load_ptr(plan, 0)


@c_abi_export("pcc_gc_retain_plan_finish")
def pcc_gc_retain_plan_finish(plan) -> None:
    if ptr_is_null(plan) != 0:
        return
    _py_incref_finish(plan)
    _py_refcount_prepared_reset(plan, null())


@c_abi_export("py_incref")
def py_incref(o) -> None:
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return
    if pcc_gc_retain_alone(o) != 0:
        return
    # Backend 0, no probe, no logging, any number of threads: an ordinary
    # object that is neither immortal nor dying takes one relaxed atomic
    # add. The caller holds a reference, so the count cannot reach zero
    # concurrently; negative counts are collector states and keep the path
    # below.
    if (
        load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
    ):
        atomic_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (
            (atomic_tag >= PY_TYPE_NONE and atomic_tag < PY_TYPE_CONTINUATION)
            or atomic_tag == PY_TYPE_CPY_HANDLE
            or (atomic_tag >= PY_TYPE_USER and atomic_tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            # The existing admission already proves the no-probe/no-log GC0
            # path and an accepted tag. Immortals also need no count change;
            # do not send them through the full configuration/provenance tail.
            if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                return
            if atomic_load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed") >= 0:
                atomic_rmw_i64("add", o, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, "relaxed")
                return
    _py_incref_checked_tail(o)


@c_abi_export("pcc_gc_counts_alone")
def pcc_gc_counts_alone() -> int:
    """Whether the process has one thread, and its counts need no probe, no
    log and no check: what a lookup without locks asks first. The word is
    1 or 0 (freestanding_runtime_debug.py)."""
    return load_i32(global_addr("pcc_counts_alone"), 0)


@c_abi_export("pcc_gc_retain_alone")
def pcc_gc_retain_alone(value) -> int:
    """Count one more reference to ``value``, an object, if no other thread
    can run; 0 when that is not known, and then nothing is counted.

    A reader of a field takes the owner's lock because a writer in another
    thread can drop the last reference between the load and the count. With
    one thread nothing runs between them, and the count is what
    pcc_gc_retain_plan_prepare_locked does for an ordinary object: the same
    tags and states as in py_incref. pcc/proof/lone_reader.py.
    """
    if pcc_gc_counts_alone() == 0:
        return 0
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if not (
        (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
        or tag == PY_TYPE_CPY_HANDLE
        or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
    ):
        return 0
    if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return 1
    count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)
    if count < 0:
        return 0
    store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)
    return 1


def _count_more_alone(value, more: int) -> int:
    """Count ``more`` references to ``value``, an object, as so many calls of
    pcc_gc_retain_alone do; 0 when py_incref has to look at it, and then
    nothing is counted. The caller has asked pcc_gc_counts_alone."""
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if not (
        (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
        or tag == PY_TYPE_CPY_HANDLE
        or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
    ):
        return 0
    if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return 1
    count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)
    if count < 0:
        return 0
    store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + more)
    return 1


@c_abi_export("pcc_gc_share_run")
def pcc_gc_share_run(items, count: int, times: int, out) -> None:
    """Fill ``out`` with the ``count`` items at ``items``, ``times`` times one
    after the other, each place with an owner of its own.

    This is py_incref and a store for each place. The caller keeps the items
    meanwhile, by the lock of their container or because no other thread can
    change it, and ``out`` is room that owns nothing and that nobody reads
    yet. Nothing here runs code of the program. pcc/proof/shared_run.py.
    """
    alone: int = pcc_gc_counts_alone()
    index: int = 0
    while index < count:
        value = load_ptr(items, index * C_POINTER_SIZE)
        if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
            if alone == 0 or _count_more_alone(value, times) == 0:
                owned: int = 0
                while owned < times:
                    py_incref(value)
                    owned = owned + 1
        place: int = index
        filled: int = 0
        while filled < times:
            store_ptr(out, place * C_POINTER_SIZE, value)
            place = place + count
            filled = filled + 1
        index = index + 1


@c_abi_export("pcc_gc_share_steps")
def pcc_gc_share_steps(items, step: int, count: int, out, out_step: int) -> None:
    """pcc_gc_share_run for every ``step``-th word of ``items``, one time, into
    every ``out_step``-th word of ``out``."""
    alone: int = pcc_gc_counts_alone()
    index: int = 0
    while index < count:
        value = load_ptr(items, index * step * C_POINTER_SIZE)
        if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
            if alone == 0 or _count_more_alone(value, 1) == 0:
                py_incref(value)
        store_ptr(out, index * out_step * C_POINTER_SIZE, value)
        index = index + 1


@c_abi_export("pcc_gc_hold_alone")
def pcc_gc_hold_alone(value) -> int:
    """Count one more reference to ``value``, an object that a container has
    or gets, as pcc_gc_init_admitted_ptr_locked does; 0 when the ordinary way
    has to look at it, and then nothing is counted. The caller has asked
    pcc_gc_counts_alone. pcc/proof/lone_list.py."""
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if not (
        (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
        or tag == PY_TYPE_CPY_HANDLE
        or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
    ):
        return 0
    flags: int = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_GC_DEALLOCATING) != 0:
        return 0
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return 1
    count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)
    if count <= 0:
        return 0
    store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)
    return 1


@c_abi_export("pcc_gc_store_alone")
def pcc_gc_store_alone(slot, value) -> int:
    """Let ``slot`` own ``value`` instead of what it owns now; 0 when
    py_incref has to look at ``value``, and then nothing has happened. The
    caller has asked pcc_gc_counts_alone.

    The owner's lock and the atomic counts are for other threads. The steps
    and their order are pcc_gc_store_field_ptr's: count the new value, store
    it, then let go of the old one, which may run its finalizer.
    pcc/proof/lone_store.py.
    """
    if is_tagged_int(value) == 0 and ptr_is_null(value) == 0:
        tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if not (
            (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
            or tag == PY_TYPE_CPY_HANDLE
            or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            return 0
        if (load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
            count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)
            if count < 0:
                return 0
            store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)
    old = load_ptr(slot, 0)
    store_ptr(slot, 0, value)
    _let_go_alone(old)
    return 1


def _let_go_alone(old) -> None:
    """py_decref for a caller that has asked pcc_gc_counts_alone.
    pcc/proof/lone_store.py."""
    if is_tagged_int(old) != 0 or ptr_is_null(old) != 0:
        return
    tag: int = load_i32(old, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if (
        (tag >= PY_TYPE_NONE and tag < PY_TYPE_CONTINUATION)
        or tag == PY_TYPE_CPY_HANDLE
        or (tag >= PY_TYPE_USER and tag < PY_TYPE_CEXT_TAG_BASE)
    ):
        if (load_i32(old, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            return
        left: int = load_i64(old, PYOBJECTHEADER_REFCOUNT_OFFSET)
        if left > 1:
            store_i64(old, PYOBJECTHEADER_REFCOUNT_OFFSET, left - 1)
            return
    _end_alone(old)


def _end_alone(o) -> None:
    """_py_decref_checked_tail for the only thread. The last reference to a str,
    an int, a float, a complex or bytes frees its cell at once: the count and the flag of a dead
    object would be on words that the free cell uses for itself.
    pcc/proof/lone_death.py."""
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if (
        (tag == PY_TYPE_STR or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
         or tag == PY_TYPE_BYTES or tag == PY_TYPE_COMPLEX)
        and load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1
        and (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & (
            PY_FLAG_IMMORTAL | PY_FLAG_WEAK_REFERENCED | PY_FLAG_GC_TRACKED | PY_FLAG_STR_INTERNED | PY_FLAG_STR_OFFSETS | 65536
        )) == 0
        and pcc_gc_frees_unnoted() != 0
        and pcc_allocator_free_live_alone(o) != 0
    ):
        return
    _py_decref_checked_tail(o)


def _py_incref_checked_tail(o) -> None:
    # Keep prepared records and the checked/moving paths out of the common
    # reference-update frame. This body retains the original validation order.
    # Backend 0, no probe, one thread, no logging: an ordinary object that is
    # neither immortal nor dying takes a plain increment -- what the path
    # below does for it after its configuration loads, a dozen tag compares
    # and the kernel call.  Everything else falls through unchanged.
    if (
        load_i32(global_addr("pcc_gc_refcount_fast"), 0) != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
    ):
        fast_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (
            (fast_tag >= PY_TYPE_NONE and fast_tag < PY_TYPE_CONTINUATION)
            or fast_tag == PY_TYPE_CPY_HANDLE
            or (fast_tag >= PY_TYPE_USER and fast_tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
                fast_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)
                if fast_rc >= 0:
                    store_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, fast_rc + 1)
                    return
    # Standalone GC0 operations need no prepare record on the nonterminal
    # path. Keep provenance/type checks and share terminal finish with plans.
    if _refcount_provenance_probe_enabled() != 0 and not _ptr_can_have_header(o):
        _note_unmanaged_refcount_op(2)
        return
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag < PY_TYPE_NONE or (tag > PY_TYPE_DESCRIBED_LAYOUT and tag < PY_TYPE_USER) or (tag >= (PY_TYPE_CEXT_TAG_BASE) and pcc_capi_is_cext_type_tag(tag) == 0):
        return
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (tag == PY_TYPE_CONTINUATION or tag == PY_TYPE_VIRTUAL_THREAD or tag == PY_TYPE_VTHREAD_CHANNEL) and (flags & PY_FLAG_GC_TRACKED) == 0 and _untracked_task_object_is_known(o, 0) == 0:
        return
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return
    if load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) < 0:
        return
    new_rc: int = pcc_refcount_incref(o)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(3, 1, new_rc, tag, o)


def _defer_collector_last_owner(o) -> int:
    # The freestanding queue owner reads its own TLS, not a cross-module
    # global-address lowering which could lose native TLS relocation.
    return pcc_gc_defer_last_drop(o)


def _py_decref_prepare(o, prepared) -> None:
    _py_refcount_prepared_reset(prepared, o)
    if ptr_is_null(o) != 0:
        return
    if is_tagged_int(o) != 0:
        return
    backend: int = 0
    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:
        backend = pcc_gc_backend()
    else:
        backend = load_i32(global_addr("pcc_gc_backend_selected"), 0)
    if _refcount_provenance_probe_enabled() != 0 and not _ptr_can_have_header(o):
        _note_unmanaged_refcount_op(3)
        return
    if _debug_refuses_unmanaged(o, prepared) != 0:
        return
    tag_dbg: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if (
        tag_dbg < PY_TYPE_NONE
        or (tag_dbg > PY_TYPE_DESCRIBED_LAYOUT and tag_dbg < PY_TYPE_USER)
        or (tag_dbg >= (PY_TYPE_CEXT_TAG_BASE) and pcc_capi_is_cext_type_tag(tag_dbg) == 0)
    ):
        if _pcc_debug_runtime_enabled() != 0:
            # As the retain side: refuse, and report from finish.
            store_i64(prepared, 8, tag_dbg)
            store_i64(prepared, 48, 1)
        return
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    store_ptr(prepared, 0, o)
    store_i64(prepared, 8, tag_dbg)
    store_i64(prepared, 16, flags)
    store_i64(prepared, 24, backend)
    if (
        (
            tag_dbg == PY_TYPE_CONTINUATION
            or tag_dbg == PY_TYPE_VIRTUAL_THREAD
            or tag_dbg == PY_TYPE_VTHREAD_CHANNEL
        )
        and (flags & PY_FLAG_GC_TRACKED) == 0
        and _untracked_task_object_is_known(o, backend) == 0
    ):
        return
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return
    # Match the C owner: never mutate a non-positive counter under a graph/root
    # lock.  Capture the underflow token here and fail-stop from finish after
    # the caller has released that lock.
    pre_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)
    if pre_rc <= 0:
        store_i64(prepared, 48, 1)
        return
    if pre_rc == 1 and _defer_collector_last_owner(o) != 0:
        return
    new_rc: int = pcc_refcount_decref(o)
    store_i64(prepared, 32, new_rc)
    store_i64(prepared, 40, 1)
    if new_rc == 0:
        # Publish terminal ownership under the root/graph lock.  The
        # potentially reentrant finalizer/deallocator tail runs in finish.
        atomic_rmw_i32("or", o, PYOBJECTHEADER_FLAGS_OFFSET, 524288, "release")


def _py_decref_finish(prepared) -> None:
    if load_i64(prepared, 48) != 0:
        _pcc_debug_bad_incref(load_ptr(prepared, 0), load_i64(prepared, 8))
        return
    if load_i64(prepared, 40) == 0:
        return
    o = load_ptr(prepared, 0)
    tag_dbg: int = load_i64(prepared, 8)
    flags: int = load_i64(prepared, 16)
    backend: int = load_i64(prepared, 24)
    new_rc: int = load_i64(prepared, 32)
    _py_decref_finish_values(o, tag_dbg, flags, backend, new_rc)


def _py_decref_finish_values(o, tag_dbg: int, flags: int, backend: int, new_rc: int) -> None:
    """The finish of one prepared decref whose record is valid and carries
    no underflow token: the record's fields, passed by value."""
    if new_rc < 0:
        _pcc_debug_bad_incref(o, tag_dbg)
        return
    if new_rc > 0:
        if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
            pcc_diagnostics_runtime_log_event_code(3, 2, new_rc, tag_dbg, o)
        return
    if pcc_gc_counts_alone() != 0 and pcc_dealloc_alone(o, tag_dbg) != 0:
        return
    _finish_dead(o, tag_dbg, flags, backend)


def _finish_dead(o, tag_dbg: int, flags: int, backend: int) -> None:
    """The end of an object whose count has reached zero."""
    if tag_dbg == PY_TYPE_GEN and py_gen_finalize_from_dealloc(o) != 0:
        return
    delay_zpage_freeing_note: int = 0
    if backend == 4 and (flags & 65536) != 0:
        delay_zpage_freeing_note = 1
    delay_instance_metadata: int = 0
    if (
        tag_dbg == PY_TYPE_INSTANCE
        or tag_dbg == PY_TYPE_VALUEBOX
        or tag_dbg >= PY_TYPE_USER_CLASS_START
    ):
        delay_instance_metadata = 1
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(3, 2, 0, tag_dbg, o)
    pcc_refcount_forget(o)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(3, 3, 0, tag_dbg, o)

    # Native instances and C-extension objects finalize while their weakrefs
    # still identify them. Their deallocators (py_instance_dealloc,
    # pcc_capi_dealloc_cext_object) invalidate only after resurrection has
    # been ruled out, so an object its finalizer resurrects keeps its
    # weakrefs, as in CPython. Invalidation visits only the refs of a target
    # that ever had one (its header bit and the target directory); with both
    # lists empty there is nothing to clear, and no weakref to a dead object
    # can appear. The late list is non-empty only inside a collection's weak
    # window.
    if delay_instance_metadata == 0 and (
        ptr_is_null(global_load_ptr("py_weakref_head")) == 0
        or ptr_is_null(global_load_ptr("py_weakref_late_head")) == 0
    ):
        py_weakref_invalidate(o)
    if (tag_dbg == PY_TYPE_STR or tag_dbg == PY_TYPE_FLOAT or tag_dbg == PY_TYPE_INT
            or tag_dbg == PY_TYPE_BYTES or tag_dbg == PY_TYPE_COMPLEX) and (
        load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
        & (PY_FLAG_GC_TRACKED | PY_FLAG_STR_INTERNED | PY_FLAG_STR_OFFSETS | 65536)
    ) == 0:
        # Most deaths of a text program. Interned strings leave their table
        # and others free their offsets first, on the path below.
        if pcc_gc_free_terminal_leaf(o) != 0:
            return
    if delay_zpage_freeing_note == 0 and delay_instance_metadata == 0:
        pcc_gc_note_object_freeing(o)
    # untrack takes the tracked-shard lock before it reads TRACKED. The count
    # that reached zero was acquire-release and nothing tracks an object no
    # one else references, so a death that was never tracked skips it. Read
    # the flag now: another owner may have tracked the object after
    # ``flags`` was sampled (a dict that gained a container value).
    if delay_instance_metadata == 0 and (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_TRACKED) != 0:
        py_gc_untrack(o)
    watch = stack_alloc(GC_FREE_WATCH_BYTES)
    watched: int = 0
    if delay_zpage_freeing_note != 0 and delay_instance_metadata == 0:
        pcc_gc_free_watch_begin(watch, o)
        watched = 1
    pcc_dealloc_with_trash(o, tag_dbg)
    # The delayed note for a death that did not note ``o`` (queued in the
    # trash, or its free skipped the note). A death that did note it may have
    # handed its bytes to another thread's allocation, so the address is not
    # probed then.
    if watched != 0:
        if pcc_gc_free_watch_end(watch) == 0:
            if pcc_gc_pointer_is_managed(o) != 0:
                pcc_gc_note_object_freeing(o)


@c_abi_export("py_decref")
def py_decref(o) -> None:
    if pcc_gc_counts_alone() != 0:
        _let_go_alone(o)
        return
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return
    if (
        load_i32(global_addr("pcc_gc_refcount_atomic"), 0) != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
    ):
        atomic_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (
            (atomic_tag >= PY_TYPE_NONE and atomic_tag < PY_TYPE_CONTINUATION)
            or atomic_tag == PY_TYPE_CPY_HANDLE
            or (atomic_tag >= PY_TYPE_USER and atomic_tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                return
            # Inline the nonterminal drop so a positive count does not enter
            # a second polled frame. Retry polls remain on the loop backedge.
            count: i64 = i64(atomic_load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed"))
            while count > 1:
                observed: i64 = i64(atomic_cas_i64(
                    o, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1, "release", "relaxed"
                ))
                if observed == count:
                    return
                count = observed
    _py_decref_checked_tail(o)


def _py_decref_checked_tail(o) -> None:
    if pcc_gc_counts_alone() != 0 and load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1:
        # The last reference in a process with one thread: the questions
        # below, and then the end of the object.
        last_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        last_flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
        if (last_flags & PY_FLAG_IMMORTAL) == 0 and (
            (last_tag >= PY_TYPE_NONE and last_tag < PY_TYPE_CONTINUATION)
            or last_tag == PY_TYPE_CPY_HANDLE
            or (last_tag >= PY_TYPE_USER and last_tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            if _defer_collector_last_owner(o) != 0:
                return
            store_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, 0)
            store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, last_flags | 524288)
            if pcc_dealloc_alone(o, last_tag) == 0:
                _finish_dead(o, last_tag, last_flags, 0)
            return
    # Terminal counts, tracing/moving collectors and diagnostic modes retain
    # their complete prepare/finish and finalization paths.
    # As in py_incref; a count that would reach zero keeps the full path, so
    # deallocation, weakrefs and resurrection are untouched.
    if (
        load_i32(global_addr("pcc_gc_refcount_fast"), 0) != 0
        and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0
    ):
        fast_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (
            (fast_tag >= PY_TYPE_NONE and fast_tag < PY_TYPE_CONTINUATION)
            or fast_tag == PY_TYPE_CPY_HANDLE
            or (fast_tag >= PY_TYPE_USER and fast_tag < PY_TYPE_CEXT_TAG_BASE)
        ):
            if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
                fast_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)
                if fast_rc > 1:
                    store_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, fast_rc - 1)
                    return
    # Standalone GC0 operations need no prepare record on the nonterminal
    # path. Keep provenance/type checks and share terminal finish with plans.
    if _refcount_provenance_probe_enabled() != 0 and not _ptr_can_have_header(o):
        _note_unmanaged_refcount_op(4)
        return
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag < PY_TYPE_NONE or (tag > PY_TYPE_DESCRIBED_LAYOUT and tag < PY_TYPE_USER) or (tag >= (PY_TYPE_CEXT_TAG_BASE) and pcc_capi_is_cext_type_tag(tag) == 0):
        return
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (tag == PY_TYPE_CONTINUATION or tag == PY_TYPE_VIRTUAL_THREAD or tag == PY_TYPE_VTHREAD_CHANNEL) and (flags & PY_FLAG_GC_TRACKED) == 0 and _untracked_task_object_is_known(o, 0) == 0:
        return
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return
    pre_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)
    if pre_rc <= 0:
        prepared = stack_alloc(56)
        _py_decref_prepare(o, prepared)
        _py_decref_finish(prepared)
        return
    if pre_rc == 1 and _defer_collector_last_owner(o) != 0:
        return
    new_rc: int = pcc_refcount_decref(o)
    if new_rc > 0:
        if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
            pcc_diagnostics_runtime_log_event_code(3, 2, new_rc, tag, o)
        return
    if new_rc == 0:
        atomic_rmw_i32("or", o, PYOBJECTHEADER_FLAGS_OFFSET, 524288, "release")
    # A valid record without an underflow token, passed by value: the
    # 56-byte record was fifteen stores here and seven loads in finish.
    _py_decref_finish_values(o, tag, flags, 0, new_rc)


# Verification is a diagnostic control, set before exercising a workload.
# The ordinary APIs always validate; only compiler-proven object lanes use it.
# -1 means "not yet resolved": the first proven refcount reads
# PCC_GC_KNOWN_REF_CHECKS once and stores 0 or 1.
define_global_i32("pcc_gc_known_ref_checks", -1)


@c_abi_export("pcc_gc_set_known_ref_checks")
def pcc_gc_set_known_ref_checks(enabled: int) -> None:
    atomic_store_i32(global_addr("pcc_gc_known_ref_checks"), 0, 1 if enabled != 0 else 0, "release")


def _known_ref_checks() -> int:
    """Read pcc_known_ref_checks.

    PCC_GC_KNOWN_REF_CHECKS=1 sends every compiler-proven refcount through
    the checked path, so an audit (PCC_GC_REFCOUNT_PROVENANCE_PROBE=2/3) also
    sees the operations the frontend believed needed no provenance.
    """
    checks: int = atomic_load_i32(global_addr("pcc_gc_known_ref_checks"), 0, "acquire")
    if checks >= 0:
        return checks
    checks = 0
    if ptr_is_null(pcc_platform_getenv(cstr("PCC_GC_KNOWN_REF_CHECKS"))) == 0:
        checks = 1
    atomic_store_i32(global_addr("pcc_gc_known_ref_checks"), 0, checks, "release")
    return checks


@c_abi_export("pcc_gc_retain_known")
def pcc_gc_retain_known(o):
    """NEW ref for a proven initialized object, immortal, tagged value or NULL.

    Verification and GC1-4 use the original checked path. GC0 shares the
    refcount primitive; it needs no transaction record for a normal increment.
    """
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return o
    if pcc_gc_retain_alone(o) != 0:
        return o
    if _known_ref_checks() != 0:
        return pcc_gc_retain(o)
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return o
    if load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) < 0:
        return o
    new_rc: int = pcc_refcount_incref(o)
    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
        pcc_diagnostics_runtime_log_event_code(3, 1, new_rc, load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET), o)
    return o


@c_abi_export("pcc_gc_release_known")
def pcc_gc_release_known(o) -> None:
    """Consume one proven owner; terminal release uses the existing finish."""
    if pcc_gc_counts_alone() != 0:
        _let_go_alone(o)
        return
    _release_known_counted(o)


def _release_known_counted(o) -> None:
    """pcc_gc_release_known with other threads, moving objects or a log."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return
    if _known_ref_checks() != 0:
        pcc_gc_release(o)
        return
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_IMMORTAL) != 0:
        return
    pre_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)
    if pre_rc <= 0:
        # Keep the established underflow diagnostic and non-mutating failure.
        pcc_gc_release(o)
        return
    if pre_rc == 1 and _defer_collector_last_owner(o) != 0:
        return
    new_rc: int = pcc_refcount_decref(o)
    if new_rc > 0:
        if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:
            pcc_diagnostics_runtime_log_event_code(3, 2, new_rc, load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET), o)
        return
    if new_rc == 0:
        atomic_rmw_i32("or", o, PYOBJECTHEADER_FLAGS_OFFSET, 524288, "release")
    # Weakrefs, resurrection, reentrant deallocation and the trash stack remain
    # owned by the same finish routine as the checked API.
    prepared = stack_alloc(56)
    _py_refcount_prepared_reset(prepared, o)
    store_i64(prepared, 8, load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET))
    store_i64(prepared, 16, flags)
    store_i64(prepared, 24, 0)
    store_i64(prepared, 32, new_rc)
    store_i64(prepared, 40, 1)
    _py_decref_finish(prepared)
