"""Virtual-thread scheduler authored in pcc-Python.

This is the production owner for the bounded carrier scheduler.  Queue, timer,
and IO nodes are raw allocation records whose object slots are registered with
the shared GC root registry.  The module reuses the pcc-Python thread kernel,
waitset, and platform clock ABIs; no host Python or C scheduler owns the
policy.

The scheduler keeps a baseline carrier count of one for the calling thread,
matching the C oracle ABI.  A native pool adds at most 64 carrier threads.
Ready work uses bounded per-carrier deques with independently locked node
pools. Local execution and stealing do not take the scheduler mutex in the
ordinary case; external submissions, overflow, wait registrations and stale
claim retirement retain it. Periodic oldest-item and injection polling keep
local LIFO scheduling from starving older work.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import PCC_VTHREAD_CHANNEL_KIND_CORE, PCC_VTHREAD_CHANNEL_KIND_RECEIVER, PCC_VTHREAD_CHANNEL_KIND_SENDER, PCC_VTHREAD_CHANNEL_MAX_CAPACITY, PCC_VTHREAD_CHANNEL_MODE_MPSC, PCC_VTHREAD_CHANNEL_MODE_ONESHOT, PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED, PCC_VTHREAD_CHANNEL_RECV_SENDER_CLOSED, PCC_VTHREAD_CHANNEL_RECV_VALUE, PCC_VTHREAD_WAIT_CHANNEL_RECV, PCC_VTHREAD_WAIT_CHANNEL_SELECT2, PCC_VTHREAD_WAIT_CHANNEL_SEND, PY_TYPE_CONTINUATION, PY_TYPE_GEN, PY_TYPE_VTHREAD_CHANNEL, PY_TYPE_VIRTUAL_THREAD, PYVIRTUALTHREADOBJECT_IDENTITY_OFFSET, PYVIRTUALTHREADOBJECT_SIZE
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_fence,
    atomic_load_i64,
    atomic_rmw_i64,
    atomic_store_i64,
    call_i64_i64_i64_ptr,
    call_i64_ptr2,
    call_void_ptr0,
    calloc,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_i64_array,
    define_global_null_ptr_array,
    define_global_ptr_null,
    define_thread_local_i32,
    define_thread_local_ptr_null,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    page_alloc,
    poll_fd,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)


# Scheduler state. Raw node layouts are documented at each allocator below.
define_global_ptr_null("pcc_vthread_ready_head_py")
define_global_ptr_null("pcc_vthread_ready_tail_py")
define_global_ptr_null("pcc_vthread_io_ready_head_py")
define_global_ptr_null("pcc_vthread_io_ready_tail_py")
define_global_ptr_null("pcc_vthread_io_ready_priority_py")
define_global_i64("pcc_vthread_io_ready_pending_py", 0)
define_global_i32("pcc_vthread_io_ready_turn_py", 0)
define_global_ptr_null("pcc_vthread_ready_free_py")
# The earliest timer: the root of a pairing heap (see _timer_meld).
define_global_ptr_null("pcc_vthread_timer_head_py")
define_global_ptr_null("pcc_vthread_timer_free_py")
define_global_i64("pcc_vthread_timer_count_py", 0)
define_global_i64("pcc_vthread_timer_sequence_py", 0)
# Its deadline, for polls that find nothing due without the scheduler lock.
define_global_i64("pcc_vthread_timer_deadline_py", 9223372036854775807)
define_global_ptr_null("pcc_vthread_join_free_py")
define_global_i64("pcc_vthread_join_free_count_py", 0)
define_global_ptr_null("pcc_vthread_channel_free_py")
define_global_i64("pcc_vthread_channel_free_count_py", 0)
# Waits for descriptors and open TCP descriptors, both found by fd (see
# _fd_bucket), and the earliest deadline among the waits (see _timer_meld).
define_global_null_ptr_array("pcc_vthread_io_waits_py", 67)
define_global_null_ptr_array("pcc_vthread_io_resources_py", 67)
define_global_ptr_null("pcc_vthread_io_deadline_head_py")
define_global_ptr_null("pcc_vthread_io_free_py")
define_global_i64("pcc_vthread_io_resource_generation_py", 0)
define_global_i64("pcc_vthread_ready_count_py", 0)
define_global_i64("pcc_vthread_injection_pending_py", 0)
define_global_i64("pcc_vthread_io_count_py", 0)
define_global_i64("pcc_vthread_io_registration_epoch_py", 0)
define_global_i64("pcc_vthread_ready_alloc_py", 0)
define_global_i64("pcc_vthread_ready_reuse_py", 0)
define_global_i64("pcc_vthread_ready_cached_py", 0)
define_global_i64("pcc_vthread_timer_alloc_py", 0)
define_global_i64("pcc_vthread_timer_reuse_py", 0)
define_global_i64("pcc_vthread_timer_cached_py", 0)
define_global_i64("pcc_vthread_io_alloc_py", 0)
define_global_i64("pcc_vthread_io_reuse_py", 0)
define_global_i64("pcc_vthread_io_cached_py", 0)
define_global_i64("pcc_vthread_waiter_alloc_py", 0)
define_global_i64("pcc_vthread_waiter_reuse_py", 0)
define_global_i64("pcc_vthread_waiter_cached_py", 0)
define_global_i64("pcc_vthread_pin_depth_py", 0)
define_global_i64("pcc_vthread_pin_events_py", 0)
define_global_i64("pcc_vthread_pin_reason_dropped_py", 0)
define_global_i64_array(
    "pcc_vthread_pin_reason_hashes_py",
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_i64_array(
    "pcc_vthread_pin_reason_events_py",
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_ptr_null("pcc_vthread_effect_buffer_py")
define_global_i64("pcc_vthread_effect_count_py", 0)
define_global_i64("pcc_vthread_effect_dropped_py", 0)
# Set by py_virtual_thread_effect_reset: effects are recorded only after it.
define_global_i32("pcc_vthread_effects_enabled_py", 0)
define_thread_local_ptr_null("pcc_current_virtual_thread_py")
# Source of PyVirtualThreadObject.identity; incremented atomically.
define_global_i64("pcc_vthread_identity_counter_py", 0)
define_thread_local_i32("pcc_current_virtual_thread_carrier_py", -1)
define_global_i64_array(
    "pcc_vthread_waitset_py", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
)
define_global_i32("pcc_vthread_waitset_ready_py", 0)
define_global_i32("pcc_vthread_waitset_backend_py", 0)
define_global_i32("pcc_vthread_wait_active_py", 0)

# Scheduler synchronization and bounded carrier state.  Pointer-valued
# one-time initialization uses integer bits so pcc-Python can install the
# mutex/condition with an atomic CAS without a C-owned initializer.
define_global_i64("pcc_vthread_scheduler_mutex_bits_py", 0)
define_global_i64("pcc_vthread_scheduler_cond_bits_py", 0)
# A wakeup requested inside a scheduler critical section; read and written
# only under the scheduler mutex (see _scheduler_unlock).
define_global_i64("pcc_vthread_scheduler_signal_pending_py", 0)
# Three independently locked free lists: ready, join, and channel nodes.
# Each lock owns 128 bytes, plus one alignment allowance for the array base.
define_global_null_ptr_array("pcc_vthread_node_pool_locks_py", 64)
# 64 records, each a 128-byte header and 256 raw ready-node slots, plus
# 128 bytes so the effective base can be aligned independently of linking.
# Nodes retain their separately registered GC roots while queued here.
define_global_null_ptr_array("pcc_vthread_carrier_queues_py", 17424)
define_global_i64("pcc_vthread_carrier_queue_count_py", 0)
define_thread_local_i32("pcc_vthread_local_poll_budget_py", 0)
define_thread_local_i32("pcc_vthread_io_ready_budget_py", 0)
define_global_i64("pcc_vthread_sleepers_py", 0)
# 1 from the signal to a sleeping carrier until one returns from its wait;
# written only under the scheduler mutex.
define_global_i64("pcc_vthread_carrier_waking_py", 0)
define_global_i64("pcc_vthread_carrier_count_py", 1)
define_global_i64("pcc_vthread_carrier_steal_count_py", 0)
define_global_i64("pcc_vthread_carrier_failures_py", 0)
define_global_i64("pcc_vthread_bounded_pool_running_py", 0)
define_global_i64("pcc_vthread_persistent_pool_running_py", 0)
# 1 while the running pool was started by carrier_pool_claim and nobody asked
# for it through carrier_pool_start: its claimant stops it.
define_global_i64("pcc_vthread_persistent_pool_claimed_py", 0)
define_global_i64("pcc_vthread_persistent_pool_stop_py", 0)
define_global_i64("pcc_vthread_persistent_pool_failures_py", 0)
define_global_i64("pcc_vthread_persistent_carrier_count_py", 0)
define_global_i64("pcc_vthread_persistent_joined_count_py", 0)
define_global_i64("pcc_vthread_persistent_cleanup_active_py", 0)
define_global_ptr_null("pcc_vthread_persistent_handles_py")
define_global_ptr_null("pcc_vthread_persistent_args_py")


pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_free_object_memory = extern(
    "pcc_gc_free_object_memory", (c_ptr,), c_void
)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_runtime_monotonic_us = extern("pcc_runtime_monotonic_us", (), c_int64)
pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
pcc_thread_start = extern("pcc_thread_start", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_thread_join = extern("pcc_thread_join", (c_ptr, c_ptr), c_int64)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_thread_no_park_enter = extern("pcc_thread_no_park_enter", (), c_void)
pcc_thread_no_park_exit = extern("pcc_thread_no_park_exit", (), c_void)
pcc_thread_scheduler_lock_acquired = extern(
    "pcc_thread_scheduler_lock_acquired", (), c_void
)
pcc_thread_scheduler_lock_released = extern(
    "pcc_thread_scheduler_lock_released", (), c_void
)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_diagnostics_runtime_log_event_code = extern(
    "pcc_diagnostics_runtime_log_event_code",
    (c_int64, c_int64, c_int64, c_int64, c_ptr),
    c_void,
)
pcc_cond_new = extern("pcc_cond_new", (), c_ptr)
pcc_cond_free = extern("pcc_cond_free", (c_ptr,), c_void)
pcc_cond_signal = extern("pcc_cond_signal", (c_ptr,), c_int64)
pcc_cond_broadcast = extern("pcc_cond_broadcast", (c_ptr,), c_int64)
pcc_cond_timedwait_ms = extern(
    "pcc_cond_timedwait_ms", (c_ptr, c_ptr, c_int64), c_int64
)

pcc_io_waitset_init = extern("pcc_io_waitset_init", (c_ptr, c_int64), c_int64)
pcc_io_waitset_dispose = extern("pcc_io_waitset_dispose", (c_ptr,), c_void)
pcc_io_waitset_add = extern(
    "pcc_io_waitset_add", (c_ptr, c_int64, c_int64, c_int64, c_int64), c_int64
)
pcc_io_waitset_remove = extern(
    "pcc_io_waitset_remove", (c_ptr, c_int64), c_int64
)
pcc_io_waitset_set_ready = extern(
    "pcc_io_waitset_set_ready", (c_ptr, c_int64, c_int64), c_void
)
pcc_io_waitset_wait = extern(
    "pcc_io_waitset_wait", (c_ptr, c_int64, c_ptr), c_int64
)
pcc_io_waitset_wait_until = extern(
    "pcc_io_waitset_wait_until",
    (c_ptr, c_int64, c_int64, c_ptr),
    c_int64,
)
pcc_io_waitset_interrupt = extern(
    "pcc_io_waitset_interrupt", (c_ptr,), c_int64
)
pcc_io_waitset_wait_prepare = extern(
    "pcc_io_waitset_wait_prepare",
    (c_ptr, c_int64, c_int64, c_ptr),
    c_int64,
)
pcc_io_waitset_wait_block = extern(
    "pcc_io_waitset_wait_block", (c_ptr, c_ptr), c_int64
)
pcc_io_waitset_wait_finish = extern(
    "pcc_io_waitset_wait_finish", (c_ptr, c_ptr, c_ptr), c_int64
)
pcc_io_waitset_wait_discard = extern(
    "pcc_io_waitset_wait_discard", (c_ptr,), c_void
)
pcc_io_waitset_kqueue_available = extern(
    "pcc_io_waitset_kqueue_available", (), c_int32
)
pcc_io_waitset_epoll_available = extern(
    "pcc_io_waitset_epoll_available", (), c_int32
)

py_continuation_resume_pc = extern(
    "py_continuation_resume_pc", (c_ptr,), c_ptr
)
py_continuation_resume_abi = extern(
    "py_continuation_resume_abi", (c_ptr,), c_int64
)
py_continuation_get_slot = extern(
    "py_continuation_get_slot", (c_ptr, c_int64), c_ptr
)
py_gen_next = extern("py_gen_next", (c_ptr,), c_ptr)
py_gen_next_direct = extern("py_gen_next_direct", (c_ptr, c_ptr), c_ptr)
py_gen_state = extern("py_gen_state", (c_ptr,), c_int64)
py_gen_set_done = extern("py_gen_set_done", (c_ptr,), c_void)
py_gen_close = extern("py_gen_close", (c_ptr,), c_ptr)
py_gen_unwind = extern("py_gen_unwind", (c_ptr,), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_handled_context_swap = extern("py_handled_context_swap", (c_ptr,), c_ptr)
py_handled_context_retire = extern("py_handled_context_retire", (), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_get_message = extern("py_exc_get_message", (c_ptr,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern(
    "py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void
)


# Channel object kinds and task wait/result states use the imported generated
# ABI constants directly.  Freestanding library objects export their functions
# without running this module's top-level initializer, so a module-level alias
# would remain zero-initialized and corrupt wait-kind/endpoint discrimination.


def _counter(slot) -> int:
    return atomic_load_i64(slot, 0, "acquire")


def _counter_add(slot, value: int) -> int:
    old = atomic_rmw_i64("add", slot, 0, value, "acq_rel")
    return old + value


def _counter_set(slot, value: int) -> None:
    atomic_store_i64(slot, 0, value, "release")


def _install_scheduler_primitive(slot, candidate, is_mutex: int):
    if ptr_is_null(candidate):
        return null()
    candidate_bits = ptr_to_int(candidate)
    installed = atomic_cas_i64(
        slot,
        0,
        0,
        candidate_bits,
        "acq_rel",
        "acquire",
    )
    if installed != 0:
        if is_mutex != 0:
            pcc_mutex_free(candidate)
        else:
            pcc_cond_free(candidate)
        return int_to_ptr(installed)
    return candidate


def _scheduler_init() -> int:
    mutex_bits = _counter(global_addr("pcc_vthread_scheduler_mutex_bits_py"))
    if mutex_bits == 0:
        mutex = _install_scheduler_primitive(
            global_addr("pcc_vthread_scheduler_mutex_bits_py"),
            pcc_mutex_new(),
            1,
        )
        if ptr_is_null(mutex):
            return -1
    cond_bits = _counter(global_addr("pcc_vthread_scheduler_cond_bits_py"))
    if cond_bits == 0:
        cond = _install_scheduler_primitive(
            global_addr("pcc_vthread_scheduler_cond_bits_py"),
            pcc_cond_new(),
            0,
        )
        if ptr_is_null(cond):
            return -1
    return 0


def _scheduler_mutex():
    return int_to_ptr(
        _counter(global_addr("pcc_vthread_scheduler_mutex_bits_py"))
    )


def _scheduler_cond():
    return int_to_ptr(
        _counter(global_addr("pcc_vthread_scheduler_cond_bits_py"))
    )


def _scheduler_lock() -> int:
    if _scheduler_init() != 0:
        return -1
    # Newcomer admission may wait for STW and must precede lock ownership.
    pcc_current_thread_id()
    mutex = _scheduler_mutex()
    pcc_diagnostics_runtime_log_event_code(9, 9, 0, 0, mutex)
    status = pcc_mutex_lock(mutex)
    if status == 0:
        pcc_thread_scheduler_lock_acquired()
        # The holder must not park at a safepoint: a carrier that needs this
        # lock to reach its own safepoint would block, and a stop-the-world
        # would wait for it forever.  Loops in locked regions carry
        # compiler-inserted polls; exit parks once the lock is released.
        pcc_thread_no_park_enter()
    else:
        pcc_diagnostics_runtime_log_event_code(9, 12, status, 0, mutex)
    return status


def _scheduler_unlock() -> None:
    mutex = _scheduler_mutex()
    # Signal a wakeup requested in this critical section only once the
    # mutex is free: the signal (a system call when a carrier sleeps) stays
    # out of the critical section, and the woken carrier finds the lock
    # released instead of contending with the signaller.
    #
    # One carrier at a time is woken. It passes the wakeup on when it finds
    # more work than it can take (_carrier_wait_locked). A signal for every
    # new thread woke carriers that found the queue empty again, and each of
    # them then took this lock from the thread that was filling the queue.
    pending_slot = global_addr("pcc_vthread_scheduler_signal_pending_py")
    waking_slot = global_addr("pcc_vthread_carrier_waking_py")
    signal: int = 0
    if load_i64(pending_slot, 0) != 0:
        store_i64(pending_slot, 0, 0)
        if (_counter(global_addr("pcc_vthread_sleepers_py")) > 0
                and _counter(waking_slot) == 0):
            _counter_set(waking_slot, 1)
            signal = 1
    if pcc_mutex_unlock(mutex) != 0:
        # Do not erase ownership or let outer exit park after a failed unlock.
        pcc_platform_abort()
        return
    if signal != 0:
        cond = _scheduler_cond()
        if ptr_is_null(cond) == 0:
            pcc_cond_signal(cond)
    pcc_thread_scheduler_lock_released()
    pcc_thread_no_park_exit()
    # Acquisition is recorded after release, never while the lock is held.
    # A no-park exit may itself suspend; names explicitly disclose deferral.
    pcc_diagnostics_runtime_log_event_code(9, 10, 0, 0, mutex)
    pcc_diagnostics_runtime_log_event_code(9, 11, 0, 0, mutex)


def _scheduler_signal() -> None:
    """Request a carrier wakeup; the holder sends it after unlocking."""
    store_i64(global_addr("pcc_vthread_scheduler_signal_pending_py"), 0, 1)


def _scheduler_signal_unlocked() -> None:
    # Pair publication with the sleeper's registration-before-check fence.
    # A condition signal alone could precede its actual wait: if a sleeper
    # exists, acquire its mutex so wait and notification cannot cross.
    atomic_fence("seq_cst")
    if (_counter(global_addr("pcc_vthread_sleepers_py")) == 0
            or _counter(global_addr("pcc_vthread_carrier_waking_py")) != 0):
        # Nobody sleeps, or the carrier that is waking sees this publication:
        # it clears its mark before it counts the ready threads.
        return
    if _scheduler_lock() != 0:
        pcc_platform_abort()
        return
    _scheduler_signal()
    _scheduler_unlock()


def _checked(vthread):
    if ptr_is_null(vthread) or is_tagged_int(vthread):
        py_raise_owned(py_exc_new(3, cstr("object is not a virtual thread")))
        return null()
    resolved = vthread
    if ptr_is_null(resolved) == 0:
        vthread = resolved
    if load_i32(vthread, 8) != PY_TYPE_VIRTUAL_THREAD:
        py_raise_owned(py_exc_new(3, cstr("object is not a virtual thread")))
        return null()
    return vthread


def _now_ms() -> int:
    return pcc_runtime_monotonic_us() // 1000


def _effect_buffer():
    buffer = global_load_ptr("pcc_vthread_effect_buffer_py")
    if ptr_is_null(buffer):
        buffer = page_alloc(131072)
        if ptr_is_null(buffer) == 0:
            global_store_ptr("pcc_vthread_effect_buffer_py", buffer)
    return buffer


def _effect(kind: int, detail: int, root_delta: int, state: int) -> None:
    # An observation facility: py_virtual_thread_effect_reset turns it on.
    # Until then a scheduler event touches no shared counter (each took one
    # or two atomics on one cache line, from every carrier).
    if load_i32(global_addr("pcc_vthread_effects_enabled_py"), 0) == 0:
        return
    buffer = _effect_buffer()
    index = atomic_rmw_i64(
        "add", global_addr("pcc_vthread_effect_count_py"), 0, 1, "acq_rel"
    )
    if index < 0 or index >= 4096 or ptr_is_null(buffer):
        _counter_add(global_addr("pcc_vthread_effect_dropped_py"), 1)
        return
    event = ptr_add(buffer, index * 32)
    store_i64(event, 0, kind)
    store_i64(event, 8, detail)
    store_i64(event, 16, root_delta)
    store_i64(event, 24, state)


def _effect_field(index: int, field: int) -> int:
    count = _counter(global_addr("pcc_vthread_effect_count_py"))
    buffer = global_load_ptr("pcc_vthread_effect_buffer_py")
    if index < 0 or index >= count or index >= 4096 or ptr_is_null(buffer):
        return -1
    if field < 0 or field > 3:
        return -1
    return load_i64(buffer, index * 32 + field * 8)


@c_abi_export("py_virtual_thread_effect_reset")
def py_virtual_thread_effect_reset() -> int:
    _effect_buffer()
    _counter_set(global_addr("pcc_vthread_effect_count_py"), 0)
    _counter_set(global_addr("pcc_vthread_effect_dropped_py"), 0)
    store_i32(global_addr("pcc_vthread_effects_enabled_py"), 0, 1)
    return 0


@c_abi_export("py_virtual_thread_effect_count")
def py_virtual_thread_effect_count() -> int:
    count = _counter(global_addr("pcc_vthread_effect_count_py"))
    if count > 4096:
        return 4096
    return count


@c_abi_export("py_virtual_thread_effect_dropped")
def py_virtual_thread_effect_dropped() -> int:
    return _counter(global_addr("pcc_vthread_effect_dropped_py"))


@c_abi_export("py_virtual_thread_effect_kind_at")
def py_virtual_thread_effect_kind_at(index: int) -> int:
    return _effect_field(index, 0)


@c_abi_export("py_virtual_thread_effect_detail_at")
def py_virtual_thread_effect_detail_at(index: int) -> int:
    return _effect_field(index, 1)


@c_abi_export("py_virtual_thread_effect_root_delta_at")
def py_virtual_thread_effect_root_delta_at(index: int) -> int:
    return _effect_field(index, 2)


@c_abi_export("py_virtual_thread_effect_state_at")
def py_virtual_thread_effect_state_at(index: int) -> int:
    return _effect_field(index, 3)


@c_abi_export("pcc_vthread_effect_note_waiter_root_enter")
def pcc_vthread_effect_note_waiter_root_enter() -> None:
    _effect(1, 1, 1, -1)


@c_abi_export("pcc_vthread_effect_note_waiter_root_leave")
def pcc_vthread_effect_note_waiter_root_leave() -> None:
    _effect(2, 1, -1, -1)


@c_abi_export("pcc_vthread_waiter_pool_note_allocation")
def pcc_vthread_waiter_pool_note_allocation() -> None:
    _counter_add(global_addr("pcc_vthread_waiter_alloc_py"), 1)


@c_abi_export("pcc_vthread_waiter_pool_note_reuse")
def pcc_vthread_waiter_pool_note_reuse() -> None:
    _counter_add(global_addr("pcc_vthread_waiter_reuse_py"), 1)


@c_abi_export("pcc_vthread_waiter_pool_note_cached")
def pcc_vthread_waiter_pool_note_cached(count: int) -> None:
    _counter_set(global_addr("pcc_vthread_waiter_cached_py"), count)


def _raw_queue_lock(word) -> None:
    # Admit before taking ownership. A holder and its spinning waiters must
    # not park at compiler-inserted loop polls while a collector waits for
    # every carrier. No allocation, GC barrier or other lock is taken inside.
    pcc_current_thread_id()
    pcc_thread_no_park_enter()
    while True:
        if atomic_load_i64(word, 0, "relaxed") == 0:
            if atomic_cas_i64(word, 0, 0, 1, "acquire", "relaxed") == 0:
                return


def _raw_queue_unlock(word) -> None:
    atomic_store_i64(word, 0, 0, "release")
    pcc_thread_no_park_exit()


def _node_pool_lock_word(kind: int):
    storage: int = ptr_to_int(global_addr("pcc_vthread_node_pool_locks_py"))
    aligned = int_to_ptr((storage + 127) & ~127)
    return ptr_add(aligned, (kind - 1) * 128)


# ReadyNode keeps the shared 32-byte waiter prefix and an I/O-deque back link.
# thread@0, next@8, root_handle@16, pool_kind@24, previous@32, deadline@40.
# Join/channel nodes keep their own layouts and never enter the I/O deque.
READY_NODE_SIZE = 48
READY_NODE_PREVIOUS_OFFSET = 32
READY_NODE_DEADLINE_OFFSET = 40
READY_NODE_NO_DEADLINE = 9223372036854775807


def _pooled_node_root(node):
    # A cached node keeps its empty slot registered. Reusing that stable
    # address needs only the normal root write barrier, not registry mutation.
    handle = load_ptr(node, 16)
    if ptr_is_null(handle):
        handle = pcc_gc_scheduler_root_register_handle(node)
        store_ptr(node, 16, handle)
    return handle


def _pooled_node_dispose(node) -> None:
    # Only an empty, uncached node reaches here, outside every pool lock.
    handle = load_ptr(node, 16)
    if ptr_is_null(handle) == 0:
        store_ptr(node, 16, null())
        pcc_gc_scheduler_root_unregister_handle(handle)
    free(node)


def _ready_alloc():
    word = _node_pool_lock_word(1)
    _raw_queue_lock(word)
    node = global_load_ptr("pcc_vthread_ready_free_py")
    if ptr_is_null(node) == 0:
        global_store_ptr("pcc_vthread_ready_free_py", load_ptr(node, 8))
        _counter_add(global_addr("pcc_vthread_ready_cached_py"), -1)
        _counter_add(global_addr("pcc_vthread_ready_reuse_py"), 1)
    _raw_queue_unlock(word)
    if ptr_is_null(node):
        node = malloc(READY_NODE_SIZE)
        if ptr_is_null(node) == 0:
            store_ptr(node, 16, null())
            _counter_add(global_addr("pcc_vthread_ready_alloc_py"), 1)
    if ptr_is_null(node) == 0:
        store_ptr(node, 0, null())
        store_ptr(node, 8, null())
        store_ptr(node, READY_NODE_PREVIOUS_OFFSET, null())
        store_i64(node, READY_NODE_DEADLINE_OFFSET, READY_NODE_NO_DEADLINE)
        store_i64(node, 24, 1)
    return node


# Channel waiter group (80 bytes): the ready prefix owns the one scheduler
# root for the selecting task.  arm0 is next@32/prev@40/group@48 and arm1 is
# next@56/prev@64/group@72.  Links only name stable raw arms (never an address
# inside a relocatable core), giving select-loser removal O(1) safely.
def _channel_group_alloc():
    word = _node_pool_lock_word(3)
    _raw_queue_lock(word)
    group = global_load_ptr("pcc_vthread_channel_free_py")
    if ptr_is_null(group) == 0:
        global_store_ptr("pcc_vthread_channel_free_py", load_ptr(group, 8))
        _counter_add(global_addr("pcc_vthread_channel_free_count_py"), -1)
        pcc_vthread_waiter_pool_note_reuse()
    _raw_queue_unlock(word)
    if ptr_is_null(group):
        group = malloc(80)
        if ptr_is_null(group) == 0:
            store_ptr(group, 16, null())
            pcc_vthread_waiter_pool_note_allocation()
    if ptr_is_null(group) == 0:
        store_ptr(group, 0, null())
        store_ptr(group, 8, null())
        store_i64(group, 24, 3)
        store_ptr(group, 32, null())
        store_ptr(group, 40, null())
        store_ptr(group, 48, group)
        store_ptr(group, 56, null())
        store_ptr(group, 64, null())
        store_ptr(group, 72, group)
    pcc_vthread_waiter_pool_note_cached(
        _counter(global_addr("pcc_vthread_channel_free_count_py"))
    )
    return group


def _channel_group_recycle(group) -> None:
    store_i64(group, 24, 3)
    store_ptr(group, 32, null())
    store_ptr(group, 40, null())
    store_ptr(group, 48, group)
    store_ptr(group, 56, null())
    store_ptr(group, 64, null())
    store_ptr(group, 72, group)
    word = _node_pool_lock_word(3)
    _raw_queue_lock(word)
    cached = _counter(global_addr("pcc_vthread_channel_free_count_py"))
    if cached >= 4096:
        _raw_queue_unlock(word)
        _pooled_node_dispose(group)
        return
    store_ptr(group, 8, global_load_ptr("pcc_vthread_channel_free_py"))
    global_store_ptr("pcc_vthread_channel_free_py", group)
    _counter_add(global_addr("pcc_vthread_channel_free_count_py"), 1)
    pcc_vthread_waiter_pool_note_cached(cached + 1)
    _raw_queue_unlock(word)


def _channel_group_release(group) -> None:
    handle = load_ptr(group, 16)
    if ptr_is_null(handle) == 0:
        pcc_vthread_effect_note_waiter_root_leave()
    pcc_gc_store_root(group, null())
    _channel_group_recycle(group)


def _channel_group_reserve(vthread):
    group = _channel_group_alloc()
    if ptr_is_null(group):
        return null()
    handle = _pooled_node_root(group)
    if ptr_is_null(handle):
        _channel_group_release(group)
        return null()
    pcc_vthread_effect_note_waiter_root_enter()
    pcc_gc_store_root(group, vthread)
    return group


def _ready_release(node) -> None:
    pool_kind = load_i64(node, 24)
    handle = load_ptr(node, 16)
    if ptr_is_null(handle) == 0:
        if pool_kind == 2:
            _effect(2, 1, -1, -1)
        elif pool_kind == 3:
            pcc_vthread_effect_note_waiter_root_leave()
        else:
            _effect(2, 0, -1, -1)
    pcc_gc_store_root(node, null())
    if pool_kind == 2:
        _join_recycle(node)
        return
    if pool_kind == 3:
        _channel_group_recycle(node)
        return
    store_ptr(node, READY_NODE_PREVIOUS_OFFSET, null())
    store_i64(node, 24, 1)
    word = _node_pool_lock_word(1)
    _raw_queue_lock(word)
    if _counter(global_addr("pcc_vthread_ready_cached_py")) >= 4096:
        _raw_queue_unlock(word)
        _pooled_node_dispose(node)
        return
    store_ptr(node, 8, global_load_ptr("pcc_vthread_ready_free_py"))
    global_store_ptr("pcc_vthread_ready_free_py", node)
    _counter_add(global_addr("pcc_vthread_ready_cached_py"), 1)
    _raw_queue_unlock(word)


# Join node shares the ready prefix and carries pool_kind=2 at offset 24.
def _join_alloc():
    word = _node_pool_lock_word(2)
    _raw_queue_lock(word)
    node = global_load_ptr("pcc_vthread_join_free_py")
    if ptr_is_null(node) == 0:
        global_store_ptr("pcc_vthread_join_free_py", load_ptr(node, 8))
        _counter_add(global_addr("pcc_vthread_join_free_count_py"), -1)
        pcc_vthread_waiter_pool_note_reuse()
    _raw_queue_unlock(word)
    if ptr_is_null(node):
        node = malloc(32)
        if ptr_is_null(node) == 0:
            store_ptr(node, 16, null())
            pcc_vthread_waiter_pool_note_allocation()
    if ptr_is_null(node) == 0:
        store_ptr(node, 0, null())
        store_ptr(node, 8, null())
        store_i64(node, 24, 2)
    pcc_vthread_waiter_pool_note_cached(
        _counter(global_addr("pcc_vthread_join_free_count_py"))
    )
    return node


def _join_recycle(node) -> None:
    store_i64(node, 24, 2)
    word = _node_pool_lock_word(2)
    _raw_queue_lock(word)
    cached = _counter(global_addr("pcc_vthread_join_free_count_py"))
    if cached >= 4096:
        _raw_queue_unlock(word)
        _pooled_node_dispose(node)
        return
    store_ptr(node, 8, global_load_ptr("pcc_vthread_join_free_py"))
    global_store_ptr("pcc_vthread_join_free_py", node)
    _counter_add(global_addr("pcc_vthread_join_free_count_py"), 1)
    pcc_vthread_waiter_pool_note_cached(cached + 1)
    _raw_queue_unlock(word)


def _join_release(node) -> None:
    handle = load_ptr(node, 16)
    if ptr_is_null(handle) == 0:
        pcc_vthread_effect_note_waiter_root_leave()
    pcc_gc_store_root(node, null())
    _join_recycle(node)


def _queue_push(head_slot, tail_slot, node) -> None:
    # The shared injection FIFO publishes under the scheduler lock. Its hint
    # avoids taking that lock when the queue is empty.
    store_ptr(node, 8, null())
    tail = load_ptr(tail_slot, 0)
    if ptr_is_null(tail):
        store_ptr(head_slot, 0, node)
    else:
        store_ptr(tail, 8, node)
    store_ptr(tail_slot, 0, node)
    _counter_set(global_addr("pcc_vthread_injection_pending_py"), 1)


def _io_ready_push(node) -> None:
    # The scheduler mutex owns both links. Only _ready_reserve nodes enter
    # this queue, so the extended ReadyNode layout is always available.
    # Keep one deadline-selected candidate inside the FIFO, not in a separate
    # ownership lane. Later long-budget wakeups cannot bury an urgent owner
    # in the middle of a co-ready batch. Equal deadlines favour new work;
    # alternate FIFO dispatch still guarantees progress for older owners.
    priority = global_load_ptr("pcc_vthread_io_ready_priority_py")
    if (
        ptr_is_null(priority)
        or load_i64(node, READY_NODE_DEADLINE_OFFSET)
        <= load_i64(priority, READY_NODE_DEADLINE_OFFSET)
    ):
        global_store_ptr("pcc_vthread_io_ready_priority_py", node)
    tail = global_load_ptr("pcc_vthread_io_ready_tail_py")
    store_ptr(node, 8, null())
    store_ptr(node, READY_NODE_PREVIOUS_OFFSET, tail)
    if ptr_is_null(tail):
        global_store_ptr("pcc_vthread_io_ready_head_py", node)
    else:
        store_ptr(tail, 8, node)
    global_store_ptr("pcc_vthread_io_ready_tail_py", node)
    _counter_set(global_addr("pcc_vthread_io_ready_pending_py"), 1)


def _carrier_queue(index: int):
    # CarrierDeque: lock@0, begin@8, length@16, owner_turn@24,
    # padding through 128, then 256 raw ready-node pointers.
    storage: int = ptr_to_int(global_addr("pcc_vthread_carrier_queues_py"))
    aligned = int_to_ptr((storage + 127) & ~127)
    return ptr_add(aligned, index * 2176)


def _carrier_begin_slot(queue):
    return ptr_add(queue, 8)


def _carrier_length_slot(queue):
    return ptr_add(queue, 16)


def _carrier_turn_slot(queue):
    return ptr_add(queue, 24)


def _carrier_ring_slot(queue, index: int):
    return ptr_add(queue, 128 + index * 8)


def _carrier_push(index: int, node) -> int:
    queue = _carrier_queue(index)
    _raw_queue_lock(queue)
    # Closing publishes zero before draining under the same queue locks.
    # An outsider that sampled the old count cannot strand a late node.
    active = _counter(global_addr("pcc_vthread_carrier_queue_count_py"))
    length_slot = _carrier_length_slot(queue)
    length = load_i64(length_slot, 0)
    if index >= active or length >= 256:
        _raw_queue_unlock(queue)
        return 0
    begin = load_i64(_carrier_begin_slot(queue), 0)
    store_ptr(_carrier_ring_slot(queue, (begin + length) % 256), 0, node)
    store_i64(length_slot, 0, length + 1)
    _raw_queue_unlock(queue)
    return 1


def _carrier_pop_locked(queue, owner: int):
    length_slot = _carrier_length_slot(queue)
    length = load_i64(length_slot, 0)
    if length == 0:
        return null()
    begin_slot = _carrier_begin_slot(queue)
    begin = load_i64(begin_slot, 0)
    take_front: int = 1
    if owner != 0:
        turn_slot = _carrier_turn_slot(queue)
        turn = load_i64(turn_slot, 0)
        # Alternate old work and newly readied work. Pure FIFO under a large
        # cohort put a newly woken I/O owner behind the whole cohort; mostly
        # LIFO let a hot tail repeatedly overtake old work. Each end now gets
        # one of every two owner pops, while thieves still take the front.
        take_front = turn & 1
        store_i64(turn_slot, 0, take_front ^ 1)
    index = begin
    if take_front == 0:
        index = (begin + length - 1) % 256
    else:
        store_i64(begin_slot, 0, (begin + 1) % 256)
    slot = _carrier_ring_slot(queue, index)
    node = load_ptr(slot, 0)
    store_ptr(slot, 0, null())
    store_i64(length_slot, 0, length - 1)
    return node


def _carrier_pop(index: int, owner: int):
    queue = _carrier_queue(index)
    _raw_queue_lock(queue)
    node = null()
    if index < _counter(global_addr("pcc_vthread_carrier_queue_count_py")):
        node = _carrier_pop_locked(queue, owner)
    _raw_queue_unlock(queue)
    return node


def _push_ready_node(node) -> None:
    """Publish under the scheduler lock, acquiring at most one local lock."""
    carrier_count = _counter(
        global_addr("pcc_vthread_carrier_queue_count_py")
    )
    index = load_i32(global_addr("pcc_current_virtual_thread_carrier_py"), 0)
    if index >= 0 and index < carrier_count:
        if _carrier_push(index, node) != 0:
            return
    _queue_push(
        global_addr("pcc_vthread_ready_head_py"),
        global_addr("pcc_vthread_ready_tail_py"),
        node,
    )


def _publish_ready_node(vthread, node, io_ready: int = 0) -> None:
    """Queue READY ``vthread`` on its rooted ``node``, or leave it to the step.

    Offset 40 is 2 while a carrier runs the thread, from its dequeue until
    _step_finished. Another carrier can wake it in that window: after it
    parked on a lock, join or channel but before its resume returned to the
    scheduler, or when it yields. Queueing it then let a second carrier
    resume it from its previous continuation while the first was still
    leaving it (lost updates, a probe run twice), and the first, finding it
    RUNNING again, completed it with None. Its READY state records the
    wakeup instead, and _step_finished queues it. A thread already queued
    (1) is not queued twice: a second node let a carrier dequeue it again
    while another ran it, after the stale pop cleared the running mark.
    """
    # The caller stored READY; _step_finished clears the mark. See there.
    atomic_fence("seq_cst")
    if atomic_cas_i64(vthread, 40, 0, 1, "acq_rel", "acquire") != 0:
        _ready_release(node)
        return
    # Claim the queue entry and count it before a consumer can see the node.
    # A consumer may immediately claim mark 1 -> 2; publishing must never
    # overwrite that running mark or increment the count after its decrement.
    _counter_add(global_addr("pcc_vthread_ready_count_py"), 1)
    _effect(3, 0, 0, 1)
    if io_ready != 0:
        _io_ready_push(node)
    else:
        _push_ready_node(node)
    _scheduler_signal()


def _step_finished(vthread) -> int:
    """The carrier no longer runs ``vthread``: queue a wakeup it kept."""
    # A thread that finished in this step had its run mark cleared by
    # complete/fail on this carrier, after publishing FINISHED. A finished
    # thread is never woken or queued again, so the locked check below
    # (which acts only on a mark of 2) has nothing to do.
    state = atomic_load_i64(vthread, 32, "acquire")
    if state == 4 and atomic_load_i64(vthread, 40, "acquire") == 0:
        return 0
    if state == 3:
        # A parked thread gives up its claim without the lock. A waker stores
        # READY and then reads the mark; this side clears the mark and then
        # reads the state, each behind a full fence. So either the waker sees
        # the cleared mark and queues the thread, or READY shows here.
        if atomic_cas_i64(vthread, 40, 2, 0, "acq_rel", "acquire") != 2:
            return 0
        atomic_fence("seq_cst")
        if atomic_load_i64(vthread, 32, "acquire") != 1:
            return 0
        if _scheduler_lock() != 0:
            return -1
        woken = _enqueue(vthread)
        _scheduler_unlock()
        return woken
    # A yield keeps the running claim. Prepare its private, rooted node
    # before taking the scheduler mutex so pool contention and registration
    # cannot serialize other carriers. A wakeup can still arrive while a
    # parked task enters the mutex. Recheck both the claim and state there.
    prepared = state == 1 and atomic_load_i64(vthread, 40, "acquire") == 2
    node = null()
    if prepared:
        node = _ready_reserve(vthread)
    if _scheduler_lock() != 0:
        if ptr_is_null(node) == 0:
            _ready_release(node)
        return -1
    result: int = 0
    if atomic_cas_i64(vthread, 40, 2, 0, "acq_rel", "acquire") == 2:
        if atomic_load_i64(vthread, 32, "acquire") == 1:
            if not prepared:
                result = _enqueue(vthread)
            elif ptr_is_null(node):
                result = -1
            else:
                _publish_ready_node(vthread, node)
                node = null()
    _scheduler_unlock()
    if ptr_is_null(node) == 0:
        _ready_release(node)
    return result


def _carrier_queues_open(carrier_count: int) -> int:
    if carrier_count <= 0:
        return 0
    if carrier_count > 64:
        carrier_count = 64
    existing = _counter(global_addr("pcc_vthread_carrier_queue_count_py"))
    if existing > 0:
        if existing == carrier_count:
            return 0
        return -1
    index = 0
    while index < carrier_count:
        queue = _carrier_queue(index)
        _raw_queue_lock(queue)
        if load_i64(_carrier_length_slot(queue), 0) != 0:
            pcc_platform_abort()
        store_i64(_carrier_begin_slot(queue), 0, 0)
        store_i64(_carrier_turn_slot(queue), 0, 0)
        _raw_queue_unlock(queue)
        index = index + 1
    _counter_set(
        global_addr("pcc_vthread_carrier_queue_count_py"), carrier_count
    )

    # Previously injected work keeps its FIFO position and root ownership.
    return 0


def _carrier_queues_close() -> None:
    carrier_count = _counter(
        global_addr("pcc_vthread_carrier_queue_count_py")
    )
    _counter_set(global_addr("pcc_vthread_carrier_queue_count_py"), 0)
    index = 0
    while index < carrier_count:
        queue = _carrier_queue(index)
        _raw_queue_lock(queue)
        node = _carrier_pop_locked(queue, 0)
        while ptr_is_null(node) == 0:
            _queue_push(global_addr("pcc_vthread_ready_head_py"),
                        global_addr("pcc_vthread_ready_tail_py"), node)
            node = _carrier_pop_locked(queue, 0)
        _raw_queue_unlock(queue)
        index = index + 1


def _enqueue(vthread) -> int:
    # The caller stored READY; _step_finished clears the mark. See there.
    atomic_fence("seq_cst")
    if (atomic_load_i64(vthread, 40, "acquire") != 0
            or atomic_load_i64(vthread, 32, "acquire") != 1):
        return 0
    node = _ready_alloc()
    if ptr_is_null(node):
        return -1
    handle = _pooled_node_root(node)
    if ptr_is_null(handle):
        _pooled_node_dispose(node)
        return -1
    pcc_gc_store_root(node, vthread)
    _effect(1, 0, 1, -1)
    _publish_ready_node(vthread, node)
    return 0


def _ready_reserve(vthread):
    """Allocate and root a ready node without publishing it yet."""
    node = _ready_alloc()
    if ptr_is_null(node):
        return null()
    handle = _pooled_node_root(node)
    if ptr_is_null(handle):
        _ready_release(node)
        return null()
    pcc_gc_store_root(node, vthread)
    _effect(1, 0, 1, -1)
    return node


def _ready_commit(vthread, node, io_ready: int = 0) -> None:
    """Publish a previously rooted ready or join node."""
    store_i64(vthread, 120, 0)
    atomic_store_i64(vthread, 32, 1, "release")
    _publish_ready_node(vthread, node, io_ready)


def _make_ready(vthread) -> int:
    if ptr_is_null(vthread):
        return 0
    state = atomic_load_i64(vthread, 32, "acquire")
    while state != 1:
        if state == 4:
            return 0
        observed = atomic_cas_i64(vthread, 32, state, 1, "acq_rel", "acquire")
        if observed == state:
            break
        state = observed
    return _enqueue(vthread)


def _join_enqueue(target, waiter) -> int:
    node = _join_alloc()
    if ptr_is_null(node):
        return -1
    handle = _pooled_node_root(node)
    if ptr_is_null(handle):
        _join_release(node)
        return -1
    pcc_vthread_effect_note_waiter_root_enter()
    pcc_gc_store_root(node, waiter)
    tail = load_ptr(target, 96)
    if ptr_is_null(tail):
        store_ptr(target, 88, node)
    else:
        store_ptr(tail, 8, node)
    store_ptr(target, 96, node)
    store_ptr(waiter, 104, node)
    store_i64(waiter, 120, 4)
    atomic_store_i64(waiter, 32, 3, "release")
    _effect(5, 1, 0, 3)
    return 0


def _join_wake_all(target) -> int:
    while ptr_is_null(load_ptr(target, 88)) == 0:
        node = load_ptr(target, 88)
        waiter = pcc_gc_load_ptr(null(), node)
        valid = (
            ptr_is_null(waiter) == 0
            and is_tagged_int(waiter) == 0
            and load_i32(waiter, 8) == PY_TYPE_VIRTUAL_THREAD
            and ptr_eq(load_ptr(waiter, 104), node) != 0
            and atomic_load_i64(waiter, 32, "acquire") == 3
            # Not queued; 2 is a waiter whose carrier is still leaving it.
            and atomic_load_i64(waiter, 40, "acquire") != 1
        )
        if valid:
            after = load_ptr(node, 8)
            store_ptr(target, 88, after)
            if ptr_is_null(after):
                store_ptr(target, 96, null())
            store_ptr(waiter, 104, null())
            store_i64(waiter, 120, 0)
            atomic_store_i64(waiter, 32, 1, "release")
            _publish_ready_node(waiter, node)
            # Publication transfers the last root: another carrier may have
            # already run and freed this waiter. Record the published state.
            _effect(6, 1, 0, 1)
            continue
        after = load_ptr(node, 8)
        store_ptr(target, 88, after)
        if ptr_is_null(after):
            store_ptr(target, 96, null())
        _join_release(node)
    return 0


def _join_unlink_waiter(waiter):
    """Detach waiter's join node, retaining its scheduler-root ownership."""
    target_node = load_ptr(waiter, 104)
    if ptr_is_null(target_node):
        return null()
    target = pcc_gc_load_ptr(waiter, ptr_add(waiter, 112))
    if (
        ptr_is_null(target)
        or is_tagged_int(target)
        or load_i32(target, 8) != PY_TYPE_VIRTUAL_THREAD
    ):
        return null()
    previous = null()
    node = load_ptr(target, 88)
    while ptr_is_null(node) == 0 and ptr_eq(node, target_node) == 0:
        previous = node
        node = load_ptr(node, 8)
    if ptr_is_null(node):
        return null()
    after = load_ptr(node, 8)
    if ptr_is_null(previous):
        store_ptr(target, 88, after)
    else:
        store_ptr(previous, 8, after)
    if ptr_eq(load_ptr(target, 96), node) != 0:
        store_ptr(target, 96, previous)
    store_ptr(node, 8, null())
    store_ptr(waiter, 104, null())
    pcc_gc_store_ptr(waiter, ptr_add(waiter, 112), null())
    store_i64(waiter, 120, 0)
    return node


# Channel cores keep both waiter queues as raw arm pointers.  Each arm has raw
# next/previous links, so a select loser can be removed without walking either
# FIFO.  All helpers below run under the scheduler mutex.
def _channel_queue_push(core, head_offset: int, tail_offset: int, arm) -> None:
    tail = load_ptr(core, tail_offset)
    store_ptr(arm, 0, null())
    store_ptr(arm, 8, tail)
    if ptr_is_null(tail):
        store_ptr(core, head_offset, arm)
    else:
        store_ptr(tail, 0, arm)
    store_ptr(core, tail_offset, arm)


def _channel_queue_unlink(core, tail_offset: int, arm) -> int:
    previous = load_ptr(arm, 8)
    after = load_ptr(arm, 0)
    if ptr_is_null(previous):
        if ptr_eq(load_ptr(core, tail_offset - 8), arm) == 0:
            return 0
        store_ptr(core, tail_offset - 8, after)
    else:
        if ptr_eq(load_ptr(previous, 0), arm) == 0:
            return 0
        store_ptr(previous, 0, after)
    if ptr_is_null(after):
        store_ptr(core, tail_offset, previous)
    else:
        store_ptr(after, 8, previous)
    store_ptr(arm, 0, null())
    store_ptr(arm, 8, null())
    return 1


def _channel_queue_pop(core, head_offset: int, tail_offset: int):
    arm = load_ptr(core, head_offset)
    if ptr_is_null(arm):
        return null()
    _channel_queue_unlink(core, tail_offset, arm)
    return arm


def _channel_arm_group(arm):
    return load_ptr(arm, 16)


def _channel_arm_index(group, arm) -> int:
    if ptr_eq(arm, ptr_add(group, 56)) != 0:
        return 1
    return 0


def _channel_valid_object(obj, kind: int):
    if ptr_is_null(obj) or is_tagged_int(obj):
        return null()
    obj = obj
    if ptr_is_null(obj) or load_i32(obj, 8) != PY_TYPE_VTHREAD_CHANNEL:
        return null()
    if load_i64(obj, 16) != kind:
        return null()
    return obj


def _channel_core(endpoint, kind: int):
    endpoint = _channel_valid_object(endpoint, kind)
    if ptr_is_null(endpoint):
        return null()
    core = pcc_gc_load_ptr(endpoint, ptr_add(endpoint, 24))
    return _channel_valid_object(core, PCC_VTHREAD_CHANNEL_KIND_CORE)


def _channel_ring_slot(core, index: int):
    return ptr_add(core, 128 + index * 8)


def _channel_ring_push(core, value) -> None:
    tail = load_i64(core, 48)
    pcc_gc_store_ptr(core, _channel_ring_slot(core, tail), value)
    tail = tail + 1
    if tail == load_i64(core, 24):
        tail = 0
    store_i64(core, 48, tail)
    store_i64(core, 32, load_i64(core, 32) + 1)


def _channel_ring_pop(core):
    head = load_i64(core, 40)
    slot = _channel_ring_slot(core, head)
    value = pcc_gc_load_ptr(core, slot)
    if ptr_is_null(value) == 0:
        py_incref(value)
    pcc_gc_store_ptr(core, slot, null())
    head = head + 1
    if head == load_i64(core, 24):
        head = 0
    store_i64(core, 40, head)
    store_i64(core, 32, load_i64(core, 32) - 1)
    return value


def _channel_ring_clear(core) -> None:
    while load_i64(core, 32) > 0:
        value = _channel_ring_pop(core)
        if ptr_is_null(value) == 0:
            py_decref(value)


def _channel_consumer_busy(core) -> int:
    return load_i64(core, 120) & 1


def _channel_consumer_acquire(core) -> int:
    flags = load_i64(core, 120)
    if flags & 1 != 0:
        return -1
    store_i64(core, 120, flags | 1)
    return 0


def _channel_consumer_release(core) -> None:
    flags = load_i64(core, 120)
    store_i64(core, 120, flags & -2)


def _channel_send_lease_acquire(core) -> None:
    store_i64(core, 120, load_i64(core, 120) + 2)


def _channel_send_lease_release(core) -> None:
    flags = load_i64(core, 120)
    if flags >= 2:
        store_i64(core, 120, flags - 2)


def _channel_send_leases(core) -> int:
    return load_i64(core, 120) // 2


def _channel_task_clear(vthread, clear_value: int) -> None:
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 136), null())
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 144), null())
    if clear_value != 0:
        pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), null())
    store_ptr(vthread, 152, null())
    store_ptr(vthread, 160, null())
    store_i64(vthread, 120, 0)


def _channel_publish_ready(vthread, group, status: int, index: int, value) -> None:
    if ptr_is_null(value):
        value = global_load_ptr("py_None")
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), value)
    store_i64(vthread, 176, status)
    store_i64(vthread, 184, index)
    _channel_task_clear(vthread, 0)
    _ready_commit(vthread, group)


def _channel_detach_wait_locked(vthread):
    wait_kind = load_i64(vthread, 120)
    if (
        wait_kind != PCC_VTHREAD_WAIT_CHANNEL_SEND
        and wait_kind != PCC_VTHREAD_WAIT_CHANNEL_RECV
        and wait_kind != PCC_VTHREAD_WAIT_CHANNEL_SELECT2
    ):
        return null()
    arm0 = load_ptr(vthread, 152)
    arm1 = load_ptr(vthread, 160)
    core0 = pcc_gc_load_ptr(vthread, ptr_add(vthread, 136))
    core1 = pcc_gc_load_ptr(vthread, ptr_add(vthread, 144))
    group = null()
    if ptr_is_null(arm0) == 0:
        group = _channel_arm_group(arm0)
        if ptr_is_null(core0) == 0:
            if wait_kind == PCC_VTHREAD_WAIT_CHANNEL_SEND:
                if _channel_queue_unlink(core0, 96, arm0) != 0:
                    _channel_send_lease_release(core0)
            else:
                if _channel_queue_unlink(core0, 112, arm0) != 0:
                    _channel_consumer_release(core0)
    if ptr_is_null(arm1) == 0:
        if ptr_is_null(group):
            group = _channel_arm_group(arm1)
        if ptr_is_null(core1) == 0:
            if _channel_queue_unlink(core1, 112, arm1) != 0:
                _channel_consumer_release(core1)
    if wait_kind == PCC_VTHREAD_WAIT_CHANNEL_SEND and ptr_is_null(core0) == 0:
        _channel_maybe_wake_sender_closed(core0)
    _channel_task_clear(vthread, 1)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    return group


def _channel_terminal_cleanup_locked(vthread) -> int:
    wait_kind = load_i64(vthread, 120)
    if (
        wait_kind != PCC_VTHREAD_WAIT_CHANNEL_SEND
        and wait_kind != PCC_VTHREAD_WAIT_CHANNEL_RECV
        and wait_kind != PCC_VTHREAD_WAIT_CHANNEL_SELECT2
    ):
        return 0
    group = _channel_detach_wait_locked(vthread)
    if ptr_is_null(group):
        return -1
    _channel_group_release(group)
    return 1


def _channel_wake_recv_arm(core, arm, status: int, value) -> int:
    group = _channel_arm_group(arm)
    vthread = pcc_gc_load_ptr(null(), group)
    if ptr_is_null(vthread) or load_i32(vthread, 8) != PY_TYPE_VIRTUAL_THREAD:
        _channel_consumer_release(core)
        _channel_group_release(group)
        return -1
    index = _channel_arm_index(group, arm)
    if index == 0:
        other_arm = load_ptr(vthread, 160)
        other_core = pcc_gc_load_ptr(vthread, ptr_add(vthread, 144))
    else:
        other_arm = load_ptr(vthread, 152)
        other_core = pcc_gc_load_ptr(vthread, ptr_add(vthread, 136))
    if ptr_is_null(other_arm) == 0 and ptr_is_null(other_core) == 0:
        if _channel_queue_unlink(other_core, 112, other_arm) != 0:
            _channel_consumer_release(other_core)
    _channel_consumer_release(core)
    if (
        status == PCC_VTHREAD_CHANNEL_RECV_VALUE
        and load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT
    ):
        store_i64(core, 80, 2)
    _channel_publish_ready(vthread, group, status, index, value)
    return 0


def _channel_wake_sender_arm(core, arm, accepted: int) -> int:
    group = _channel_arm_group(arm)
    vthread = pcc_gc_load_ptr(null(), group)
    if ptr_is_null(vthread) or load_i32(vthread, 8) != PY_TYPE_VIRTUAL_THREAD:
        _channel_send_lease_release(core)
        _channel_group_release(group)
        return -1
    if accepted != 0:
        value = pcc_gc_load_ptr(vthread, ptr_add(vthread, 168))
        if ptr_is_null(value):
            _channel_send_lease_release(core)
            _channel_group_release(group)
            return -1
        _channel_ring_push(core, value)
    _channel_send_lease_release(core)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), null())
    store_i64(vthread, 176, accepted)
    _channel_task_clear(vthread, 0)
    _ready_commit(vthread, group)
    return 0


def _channel_take_sender(core, arm):
    group = _channel_arm_group(arm)
    vthread = pcc_gc_load_ptr(null(), group)
    if ptr_is_null(vthread) or load_i32(vthread, 8) != PY_TYPE_VIRTUAL_THREAD:
        _channel_send_lease_release(core)
        _channel_group_release(group)
        return null()
    value = pcc_gc_load_ptr(vthread, ptr_add(vthread, 168))
    if ptr_is_null(value):
        _channel_send_lease_release(core)
        _channel_group_release(group)
        return null()
    py_incref(value)
    _channel_send_lease_release(core)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), null())
    store_i64(vthread, 176, 1)
    _channel_task_clear(vthread, 0)
    _ready_commit(vthread, group)
    return value


def _channel_fill_from_sender(core) -> int:
    if load_i64(core, 64) != 0:
        return 0
    if load_i64(core, 32) >= load_i64(core, 24):
        return 0
    arm = _channel_queue_pop(core, 88, 96)
    if ptr_is_null(arm):
        return 0
    return _channel_wake_sender_arm(core, arm, 1)


def _channel_maybe_wake_sender_closed(core) -> int:
    if (
        load_i64(core, 64) == 0
        and load_i64(core, 56) == 0
        and _channel_send_leases(core) == 0
        and load_i64(core, 32) == 0
        and ptr_is_null(load_ptr(core, 88)) != 0
    ):
        recv_arm = _channel_queue_pop(core, 104, 112)
        if ptr_is_null(recv_arm) == 0:
            return _channel_wake_recv_arm(
                core,
                recv_arm,
                PCC_VTHREAD_CHANNEL_RECV_SENDER_CLOSED,
                null(),
            )
    return 0


def _channel_raise(message) -> None:
    exception = py_exc_new(7, message)
    py_raise(exception)
    py_decref(exception)


def _channel_endpoint_new(core, kind: int):
    root_slot = stack_alloc(8)
    store_ptr(root_slot, 0, null())
    handle = pcc_gc_scheduler_root_register_handle(root_slot)
    if ptr_is_null(handle):
        return null()
    pcc_gc_store_root(root_slot, core)
    endpoint = pcc_gc_alloc(40, PY_TYPE_VTHREAD_CHANNEL, 0)
    if ptr_is_null(endpoint):
        pcc_gc_scheduler_root_unregister_handle(handle)
        pcc_gc_store_root(root_slot, null())
        return null()
    core = pcc_gc_load_ptr(null(), root_slot)
    store_i64(endpoint, 16, kind)
    store_ptr(endpoint, 24, null())
    store_i64(endpoint, 32, 0)
    pcc_gc_store_ptr(endpoint, ptr_add(endpoint, 24), core)
    py_gc_track(endpoint)
    pcc_gc_scheduler_root_unregister_handle(handle)
    pcc_gc_store_root(root_slot, null())
    return endpoint


def _channel_pair_new(capacity: int, mode: int):
    if capacity <= 0 or capacity > PCC_VTHREAD_CHANNEL_MAX_CAPACITY:
        _channel_raise(cstr("channel capacity must be between 1 and 1048576"))
        return null()
    core = pcc_gc_alloc(
        128 + capacity * 8,
        PY_TYPE_VTHREAD_CHANNEL,
        0,
    )
    if ptr_is_null(core):
        return null()
    store_i64(core, 16, PCC_VTHREAD_CHANNEL_KIND_CORE)
    store_i64(core, 24, capacity)
    store_i64(core, 32, 0)
    store_i64(core, 40, 0)
    store_i64(core, 48, 0)
    store_i64(core, 56, 1)
    store_i64(core, 64, 0)
    store_i64(core, 72, mode)
    store_i64(core, 80, 0)
    store_ptr(core, 88, null())
    store_ptr(core, 96, null())
    store_ptr(core, 104, null())
    store_ptr(core, 112, null())
    store_i64(core, 120, 0)
    index = 0
    while index < capacity:
        store_ptr(core, 128 + index * 8, null())
        index = index + 1
    py_gc_track(core)

    root_slots = stack_alloc(24)
    store_ptr(root_slots, 0, null())
    store_ptr(root_slots, 8, null())
    store_ptr(root_slots, 16, null())
    core_handle = pcc_gc_scheduler_root_register_handle(root_slots)
    if ptr_is_null(core_handle):
        py_decref(core)
        return null()
    pcc_gc_store_root(root_slots, core)
    sender = _channel_endpoint_new(core, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    core = pcc_gc_load_ptr(null(), root_slots)
    if ptr_is_null(sender):
        pcc_gc_scheduler_root_unregister_handle(core_handle)
        pcc_gc_store_root(root_slots, null())
        py_decref(core)
        return null()
    sender_handle = pcc_gc_scheduler_root_register_handle(ptr_add(root_slots, 8))
    if ptr_is_null(sender_handle):
        pcc_gc_scheduler_root_unregister_handle(core_handle)
        pcc_gc_store_root(root_slots, null())
        py_decref(sender)
        py_decref(core)
        return null()
    pcc_gc_store_root(ptr_add(root_slots, 8), sender)
    receiver = _channel_endpoint_new(core, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    sender = pcc_gc_load_ptr(null(), ptr_add(root_slots, 8))
    core = pcc_gc_load_ptr(null(), root_slots)
    if ptr_is_null(receiver):
        pcc_gc_scheduler_root_unregister_handle(sender_handle)
        pcc_gc_scheduler_root_unregister_handle(core_handle)
        pcc_gc_store_root(ptr_add(root_slots, 8), null())
        pcc_gc_store_root(root_slots, null())
        py_decref(sender)
        py_decref(core)
        return null()
    receiver_handle = pcc_gc_scheduler_root_register_handle(
        ptr_add(root_slots, 16)
    )
    if ptr_is_null(receiver_handle):
        py_decref(receiver)
        pcc_gc_scheduler_root_unregister_handle(sender_handle)
        pcc_gc_scheduler_root_unregister_handle(core_handle)
        pcc_gc_store_root(ptr_add(root_slots, 8), null())
        pcc_gc_store_root(root_slots, null())
        py_decref(sender)
        py_decref(core)
        return null()
    pcc_gc_store_root(ptr_add(root_slots, 16), receiver)
    pair = py_tuple_new(2)
    sender = pcc_gc_load_ptr(null(), ptr_add(root_slots, 8))
    receiver = pcc_gc_load_ptr(null(), ptr_add(root_slots, 16))
    core = pcc_gc_load_ptr(null(), root_slots)
    if ptr_is_null(pair) == 0:
        py_tuple_set_item(pair, 0, sender)
        py_tuple_set_item(pair, 1, receiver)
    pcc_gc_scheduler_root_unregister_handle(receiver_handle)
    pcc_gc_scheduler_root_unregister_handle(sender_handle)
    pcc_gc_scheduler_root_unregister_handle(core_handle)
    pcc_gc_store_root(ptr_add(root_slots, 16), null())
    pcc_gc_store_root(ptr_add(root_slots, 8), null())
    pcc_gc_store_root(root_slots, null())
    py_decref(receiver)
    py_decref(sender)
    py_decref(core)
    return pair


@c_abi_export("py_virtual_thread_channel_mpsc")
def py_virtual_thread_channel_mpsc(capacity: int):
    return _channel_pair_new(capacity, PCC_VTHREAD_CHANNEL_MODE_MPSC)


@c_abi_export("py_virtual_thread_channel_oneshot")
def py_virtual_thread_channel_oneshot():
    return _channel_pair_new(1, PCC_VTHREAD_CHANNEL_MODE_ONESHOT)


@c_abi_export("py_virtual_thread_channel_sender_clone")
def py_virtual_thread_channel_sender_clone(sender):
    core = _channel_core(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    if ptr_is_null(core):
        _channel_raise(cstr("sender_clone requires a channel sender"))
        return null()
    if load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT:
        _channel_raise(cstr("oneshot senders cannot be cloned"))
        return null()
    root_slot = stack_alloc(8)
    store_ptr(root_slot, 0, null())
    handle = pcc_gc_scheduler_root_register_handle(root_slot)
    if ptr_is_null(handle):
        return null()
    pcc_gc_store_root(root_slot, core)
    clone = _channel_endpoint_new(core, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    core = pcc_gc_load_ptr(null(), root_slot)
    if ptr_is_null(clone) == 0:
        if _scheduler_lock() != 0:
            py_decref(clone)
            clone = null()
        else:
            sender = _channel_valid_object(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
            if (
                ptr_is_null(sender)
                or load_i64(sender, 32) != 0
                or load_i64(core, 64) != 0
            ):
                py_decref(clone)
                clone = null()
            else:
                store_i64(core, 56, load_i64(core, 56) + 1)
            _scheduler_unlock()
    pcc_gc_scheduler_root_unregister_handle(handle)
    pcc_gc_store_root(root_slot, null())
    if ptr_is_null(clone):
        _channel_raise(cstr("cannot clone a closed channel sender"))
    return clone


def _channel_current_running(vthread) -> int:
    current = global_load_ptr("pcc_current_virtual_thread_py")
    current = current
    if ptr_is_null(current) or ptr_eq(current, vthread) == 0:
        return 0
    if atomic_load_i64(vthread, 32, "acquire") != 2 or load_i64(vthread, 120) != 0:
        return 0
    if ptr_is_null(load_ptr(vthread, 152)) == 0:
        return 0
    if ptr_is_null(load_ptr(vthread, 160)) == 0:
        return 0
    if load_i64(vthread, 176) != -1:
        return 0
    return 1


def _channel_store_immediate(vthread, status: int, index: int, value) -> None:
    if ptr_is_null(value):
        value = global_load_ptr("py_None")
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), value)
    store_i64(vthread, 176, status)
    store_i64(vthread, 184, index)


def _channel_consume_oneshot_sender(sender, core) -> None:
    store_i64(sender, 32, 1)
    if load_i64(core, 56) > 0:
        store_i64(core, 56, load_i64(core, 56) - 1)
    store_i64(core, 80, 1)


def _channel_recv_ready_status(core) -> int:
    if load_i64(core, 64) != 0:
        return PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED
    if (
        load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT
        and load_i64(core, 80) == 2
    ):
        return PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED
    if load_i64(core, 32) > 0:
        return PCC_VTHREAD_CHANNEL_RECV_VALUE
    if ptr_is_null(load_ptr(core, 88)) == 0:
        return PCC_VTHREAD_CHANNEL_RECV_VALUE
    if load_i64(core, 56) == 0:
        return PCC_VTHREAD_CHANNEL_RECV_SENDER_CLOSED
    return 0


def _channel_recv_now(core, vthread, index: int) -> int:
    status = _channel_recv_ready_status(core)
    if status == 0:
        return 0
    if status == PCC_VTHREAD_CHANNEL_RECV_VALUE:
        if load_i64(core, 32) > 0:
            value = _channel_ring_pop(core)
            if load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT:
                store_i64(core, 80, 2)
            _channel_fill_from_sender(core)
        else:
            arm = _channel_queue_pop(core, 88, 96)
            value = _channel_take_sender(core, arm)
        _channel_store_immediate(vthread, status, index, value)
        if ptr_is_null(value) == 0:
            py_decref(value)
    else:
        _channel_store_immediate(vthread, status, index, null())
    return 1


@c_abi_export("py_virtual_thread_channel_send_begin")
def py_virtual_thread_channel_send_begin(vthread, sender, value) -> int:
    vthread = _checked(vthread)
    core = _channel_core(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    if ptr_is_null(vthread) or ptr_is_null(core) or ptr_is_null(value):
        return -1
    if _scheduler_lock() != 0:
        return -1
    sender = _channel_valid_object(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    if ptr_is_null(sender):
        _scheduler_unlock()
        return -1
    core = _channel_core(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    if ptr_is_null(core) or _channel_current_running(vthread) == 0:
        _scheduler_unlock()
        return -1
    if load_i64(sender, 32) != 0:
        _scheduler_unlock()
        return -1
    _channel_send_lease_acquire(core)
    if load_i64(core, 64) != 0:
        if (
            load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT
            and load_i64(core, 80) == 0
        ):
            _channel_consume_oneshot_sender(sender, core)
        _channel_store_immediate(vthread, 0, -1, null())
        _channel_send_lease_release(core)
        _scheduler_unlock()
        return 1
    if load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT and load_i64(core, 80) != 0:
        _channel_send_lease_release(core)
        _scheduler_unlock()
        return -1
    recv_arm = _channel_queue_pop(core, 104, 112)
    if ptr_is_null(recv_arm) == 0:
        if load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT:
            _channel_consume_oneshot_sender(sender, core)
        if _channel_wake_recv_arm(
            core, recv_arm, PCC_VTHREAD_CHANNEL_RECV_VALUE, value
        ) != 0:
            _channel_send_lease_release(core)
            _scheduler_unlock()
            return -1
        _channel_store_immediate(vthread, 1, -1, null())
        _channel_send_lease_release(core)
        _scheduler_unlock()
        return 1
    if load_i64(core, 32) < load_i64(core, 24):
        if load_i64(core, 72) == PCC_VTHREAD_CHANNEL_MODE_ONESHOT:
            _channel_consume_oneshot_sender(sender, core)
        _channel_ring_push(core, value)
        _channel_store_immediate(vthread, 1, -1, null())
        _channel_send_lease_release(core)
        _scheduler_unlock()
        return 1
    group = _channel_group_reserve(vthread)
    if ptr_is_null(group):
        _channel_send_lease_release(core)
        _scheduler_unlock()
        return -1
    arm = ptr_add(group, 32)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 136), core)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), value)
    store_ptr(vthread, 152, arm)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_i64(vthread, 120, PCC_VTHREAD_WAIT_CHANNEL_SEND)
    atomic_store_i64(vthread, 32, 3, "release")
    _channel_queue_push(core, 88, 96, arm)
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_channel_send_result")
def py_virtual_thread_channel_send_result(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if _scheduler_lock() != 0:
        return -1
    status = load_i64(vthread, 176)
    if load_i64(vthread, 120) != 0 or (status != 0 and status != 1):
        _scheduler_unlock()
        return -1
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), null())
    if load_i64(vthread, 128) == 2:
        store_i64(vthread, 128, 1)
    _scheduler_unlock()
    return status


@c_abi_export("py_virtual_thread_channel_recv_begin")
def py_virtual_thread_channel_recv_begin(vthread, receiver) -> int:
    vthread = _checked(vthread)
    core = _channel_core(receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if ptr_is_null(vthread) or ptr_is_null(core):
        return -1
    if _scheduler_lock() != 0:
        return -1
    receiver = _channel_valid_object(receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if ptr_is_null(receiver):
        _scheduler_unlock()
        return -1
    core = _channel_core(receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if ptr_is_null(core) or _channel_current_running(vthread) == 0:
        _scheduler_unlock()
        return -1
    if load_i64(receiver, 32) != 0 or load_i64(core, 64) != 0:
        _channel_store_immediate(
            vthread, PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED, 0, null()
        )
        _scheduler_unlock()
        return 1
    if _channel_consumer_busy(core) != 0:
        _scheduler_unlock()
        return -1
    if _channel_consumer_acquire(core) != 0:
        _scheduler_unlock()
        return -1
    if _channel_recv_now(core, vthread, 0) != 0:
        _channel_consumer_release(core)
        _scheduler_unlock()
        return 1
    group = _channel_group_reserve(vthread)
    if ptr_is_null(group):
        _channel_consumer_release(core)
        _scheduler_unlock()
        return -1
    arm = ptr_add(group, 32)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 136), core)
    store_ptr(vthread, 152, arm)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_i64(vthread, 120, PCC_VTHREAD_WAIT_CHANNEL_RECV)
    atomic_store_i64(vthread, 32, 3, "release")
    _channel_queue_push(core, 104, 112, arm)
    _scheduler_unlock()
    return 0


def _channel_result_tuple(vthread, select_result: int):
    root_slots = stack_alloc(24)
    store_ptr(root_slots, 0, null())
    store_ptr(root_slots, 8, null())
    store_ptr(root_slots, 16, null())
    vthread_handle = pcc_gc_scheduler_root_register_handle(root_slots)
    if ptr_is_null(vthread_handle):
        return null()
    pcc_gc_store_root(root_slots, vthread)
    tuple_size = 2
    if select_result != 0:
        tuple_size = 3
    result = py_tuple_new(tuple_size)
    if ptr_is_null(result):
        pcc_gc_scheduler_root_unregister_handle(vthread_handle)
        pcc_gc_store_root(root_slots, null())
        return null()
    result_handle = pcc_gc_scheduler_root_register_handle(
        ptr_add(root_slots, 8)
    )
    value_handle = pcc_gc_scheduler_root_register_handle(
        ptr_add(root_slots, 16)
    )
    if ptr_is_null(result_handle) or ptr_is_null(value_handle):
        if ptr_is_null(result_handle) == 0:
            pcc_gc_scheduler_root_unregister_handle(result_handle)
        if ptr_is_null(value_handle) == 0:
            pcc_gc_scheduler_root_unregister_handle(value_handle)
        py_decref(result)
        pcc_gc_scheduler_root_unregister_handle(vthread_handle)
        pcc_gc_store_root(root_slots, null())
        return null()
    pcc_gc_store_root(ptr_add(root_slots, 8), result)
    vthread = pcc_gc_load_ptr(null(), root_slots)
    if _scheduler_lock() != 0:
        pcc_gc_scheduler_root_unregister_handle(value_handle)
        pcc_gc_scheduler_root_unregister_handle(result_handle)
        pcc_gc_store_root(ptr_add(root_slots, 8), null())
        py_decref(result)
        pcc_gc_scheduler_root_unregister_handle(vthread_handle)
        pcc_gc_store_root(root_slots, null())
        return null()
    status = load_i64(vthread, 176)
    index = load_i64(vthread, 184)
    if (
        load_i64(vthread, 120) != 0
        or status < PCC_VTHREAD_CHANNEL_RECV_VALUE
        or status > PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED
    ):
        _scheduler_unlock()
        pcc_gc_scheduler_root_unregister_handle(value_handle)
        pcc_gc_scheduler_root_unregister_handle(result_handle)
        pcc_gc_store_root(ptr_add(root_slots, 8), null())
        py_decref(result)
        pcc_gc_scheduler_root_unregister_handle(vthread_handle)
        pcc_gc_store_root(root_slots, null())
        return null()
    value = pcc_gc_load_ptr(vthread, ptr_add(vthread, 168))
    if ptr_is_null(value):
        value = global_load_ptr("py_None")
    pcc_gc_store_root(ptr_add(root_slots, 16), value)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), null())
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    if load_i64(vthread, 128) == 2:
        store_i64(vthread, 128, 1)
    _scheduler_unlock()
    status_obj = py_int_from_i64(status)
    result = pcc_gc_load_ptr(null(), ptr_add(root_slots, 8))
    value = pcc_gc_load_ptr(null(), ptr_add(root_slots, 16))
    if select_result != 0:
        index_obj = py_int_from_i64(index)
        result = pcc_gc_load_ptr(null(), ptr_add(root_slots, 8))
        value = pcc_gc_load_ptr(null(), ptr_add(root_slots, 16))
        py_tuple_set_item(result, 0, index_obj)
        py_tuple_set_item(result, 1, status_obj)
        py_tuple_set_item(result, 2, value)
        py_decref(index_obj)
    else:
        py_tuple_set_item(result, 0, status_obj)
        py_tuple_set_item(result, 1, value)
    py_decref(status_obj)
    result = pcc_gc_load_ptr(null(), ptr_add(root_slots, 8))
    pcc_gc_scheduler_root_unregister_handle(value_handle)
    pcc_gc_store_root(ptr_add(root_slots, 16), null())
    pcc_gc_scheduler_root_unregister_handle(result_handle)
    pcc_gc_store_root(ptr_add(root_slots, 8), null())
    pcc_gc_scheduler_root_unregister_handle(vthread_handle)
    pcc_gc_store_root(root_slots, null())
    return result


@c_abi_export("py_virtual_thread_channel_recv_result")
def py_virtual_thread_channel_recv_result(vthread):
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return null()
    return _channel_result_tuple(vthread, 0)


@c_abi_export("py_virtual_thread_channel_close_sender")
def py_virtual_thread_channel_close_sender(sender) -> int:
    core = _channel_core(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    if ptr_is_null(core):
        return -1
    if _scheduler_lock() != 0:
        return -1
    sender = _channel_valid_object(sender, PCC_VTHREAD_CHANNEL_KIND_SENDER)
    if ptr_is_null(sender):
        _scheduler_unlock()
        return -1
    if load_i64(sender, 32) != 0:
        _scheduler_unlock()
        return 0
    store_i64(sender, 32, 1)
    count = load_i64(core, 56)
    if count > 0:
        count = count - 1
        store_i64(core, 56, count)
    if count == 0:
        _channel_maybe_wake_sender_closed(core)
    _scheduler_unlock()
    return 1


@c_abi_export("py_virtual_thread_channel_close_receiver")
def py_virtual_thread_channel_close_receiver(receiver) -> int:
    core = _channel_core(receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if ptr_is_null(core):
        return -1
    if _scheduler_lock() != 0:
        return -1
    receiver = _channel_valid_object(receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if ptr_is_null(receiver):
        _scheduler_unlock()
        return -1
    if load_i64(receiver, 32) != 0:
        _scheduler_unlock()
        return 0
    store_i64(receiver, 32, 1)
    store_i64(core, 64, 1)
    _channel_ring_clear(core)
    recv_arm = _channel_queue_pop(core, 104, 112)
    if ptr_is_null(recv_arm) == 0:
        _channel_wake_recv_arm(
            core, recv_arm, PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED, null()
        )
    while ptr_is_null(load_ptr(core, 88)) == 0:
        send_arm = _channel_queue_pop(core, 88, 96)
        _channel_wake_sender_arm(core, send_arm, 0)
    _scheduler_unlock()
    return 1


@c_abi_export("py_virtual_thread_channel_select2_begin")
def py_virtual_thread_channel_select2_begin(
    vthread, left_receiver, right_receiver
) -> int:
    vthread = _checked(vthread)
    left_core = _channel_core(left_receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    right_core = _channel_core(right_receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if (
        ptr_is_null(vthread)
        or ptr_is_null(left_core)
        or ptr_is_null(right_core)
        or ptr_eq(left_core, right_core) != 0
    ):
        return -1
    if _scheduler_lock() != 0:
        return -1
    left_receiver = _channel_valid_object(
        left_receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER
    )
    right_receiver = _channel_valid_object(
        right_receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER
    )
    if (
        ptr_is_null(left_receiver)
        or ptr_is_null(right_receiver)
    ):
        _scheduler_unlock()
        return -1
    left_core = _channel_core(left_receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    right_core = _channel_core(right_receiver, PCC_VTHREAD_CHANNEL_KIND_RECEIVER)
    if (
        ptr_is_null(left_core)
        or ptr_is_null(right_core)
        or ptr_eq(left_core, right_core) != 0
        or _channel_current_running(vthread) == 0
    ):
        _scheduler_unlock()
        return -1
    if (
        _channel_consumer_busy(left_core) != 0
        or _channel_consumer_busy(right_core) != 0
    ):
        _scheduler_unlock()
        return -1
    if load_i64(left_receiver, 32) != 0:
        _channel_store_immediate(
            vthread, PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED, 0, null()
        )
        _scheduler_unlock()
        return 1
    if _channel_consumer_acquire(left_core) != 0:
        _scheduler_unlock()
        return -1
    if _channel_consumer_acquire(right_core) != 0:
        _channel_consumer_release(left_core)
        _scheduler_unlock()
        return -1
    if _channel_recv_now(left_core, vthread, 0) != 0:
        _channel_consumer_release(right_core)
        _channel_consumer_release(left_core)
        _scheduler_unlock()
        return 1
    if load_i64(right_receiver, 32) != 0:
        _channel_store_immediate(
            vthread, PCC_VTHREAD_CHANNEL_RECV_RECEIVER_CLOSED, 1, null()
        )
        _channel_consumer_release(right_core)
        _channel_consumer_release(left_core)
        _scheduler_unlock()
        return 1
    if _channel_recv_now(right_core, vthread, 1) != 0:
        _channel_consumer_release(right_core)
        _channel_consumer_release(left_core)
        _scheduler_unlock()
        return 1
    group = _channel_group_reserve(vthread)
    if ptr_is_null(group):
        _channel_consumer_release(right_core)
        _channel_consumer_release(left_core)
        _scheduler_unlock()
        return -1
    left_arm = ptr_add(group, 32)
    right_arm = ptr_add(group, 56)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 136), left_core)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 144), right_core)
    store_ptr(vthread, 152, left_arm)
    store_ptr(vthread, 160, right_arm)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_i64(vthread, 120, PCC_VTHREAD_WAIT_CHANNEL_SELECT2)
    atomic_store_i64(vthread, 32, 3, "release")
    _channel_queue_push(left_core, 104, 112, left_arm)
    _channel_queue_push(right_core, 104, 112, right_arm)
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_channel_select2_result")
def py_virtual_thread_channel_select2_result(vthread):
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return null()
    return _channel_result_tuple(vthread, 1)


def _ready_node_take(node, scheduler_locked: int):
    """Transfer a detached node's root to a running claim, outside queue locks.

    The caller is no-park through the root transfer and state CAS, as the old
    scheduler-mutex holder was. A failed READY CAS takes the scheduler mutex
    before retiring mark 2: a wakeup that saw that mark must be consumed here
    or published by a later waker, never left READY without a queue entry.
    """
    _counter_add(global_addr("pcc_vthread_ready_count_py"), -1)
    # The detached node owns one strong reference. Move that reference
    # into the claim while still in the caller's no-park region. Recycling
    # sees an empty registered slot, even on a failed or stale claim.
    thread = pcc_gc_take_slot(node)
    _ready_release(node)
    if (
        ptr_is_null(thread) == 0
        and is_tagged_int(thread) == 0
        and load_i32(thread, 8) == PY_TYPE_VIRTUAL_THREAD
    ):
        if atomic_cas_i64(thread, 40, 1, 2, "acq_rel", "acquire") == 1:
            if atomic_cas_i64(thread, 32, 1, 2, "acq_rel", "acquire") == 1:
                _effect(7, 0, 0, 2)
                return thread
            if scheduler_locked == 0:
                if _scheduler_lock() != 0:
                    pcc_platform_abort()
                    return null()
            resumed: int = 0
            if atomic_load_i64(thread, 40, "acquire") == 2:
                if atomic_cas_i64(thread, 32, 1, 2, "acq_rel", "acquire") == 1:
                    resumed = 1
                else:
                    atomic_cas_i64(thread, 40, 2, 0, "acq_rel", "acquire")
            if scheduler_locked == 0:
                _scheduler_unlock()
            if resumed != 0:
                _effect(7, 0, 0, 2)
                return thread
    if ptr_is_null(thread) == 0:
        py_decref(thread)
    return null()


def _dequeue_from(head_slot, tail_slot):
    # Only the injection FIFO uses this helper, under the scheduler mutex.
    while True:
        node = load_ptr(head_slot, 0)
        if ptr_is_null(node):
            return null()
        next_node = load_ptr(node, 8)
        store_ptr(head_slot, 0, next_node)
        if ptr_is_null(next_node):
            store_ptr(tail_slot, 0, null())
        thread = _ready_node_take(node, 1)
        if ptr_is_null(thread) == 0:
            return thread


def _dequeue_global():
    if _scheduler_lock() != 0:
        return null()
    thread = _dequeue_from(global_addr("pcc_vthread_ready_head_py"),
                           global_addr("pcc_vthread_ready_tail_py"))
    pending: int = 0
    if ptr_is_null(global_load_ptr("pcc_vthread_ready_head_py")) == 0:
        pending = 1
    _counter_set(global_addr("pcc_vthread_injection_pending_py"), pending)
    _scheduler_unlock()
    return thread


def _dequeue_io_ready():
    if _scheduler_lock() != 0:
        return null()
    thread = null()
    while True:
        node = global_load_ptr("pcc_vthread_io_ready_head_py")
        if ptr_is_null(node):
            break
        # Alternate the deadline-selected candidate and the oldest owner.
        # The candidate is already linked and rooted; detaching it needs no
        # scan, allocation or new syscall. This is not a global EDF heap:
        # when no candidate remains, old work continues in FIFO order until
        # another readiness observation supplies one.
        turn_slot = global_addr("pcc_vthread_io_ready_turn_py")
        turn = load_i32(turn_slot, 0)
        priority = global_load_ptr("pcc_vthread_io_ready_priority_py")
        if turn == 0 and ptr_is_null(priority) == 0:
            node = priority
            store_i32(turn_slot, 0, 1)
        else:
            store_i32(turn_slot, 0, 0)
        previous = load_ptr(node, READY_NODE_PREVIOUS_OFFSET)
        after = load_ptr(node, 8)
        if ptr_is_null(previous):
            global_store_ptr("pcc_vthread_io_ready_head_py", after)
        else:
            store_ptr(previous, 8, after)
        if ptr_is_null(after):
            global_store_ptr("pcc_vthread_io_ready_tail_py", previous)
        else:
            store_ptr(after, READY_NODE_PREVIOUS_OFFSET, previous)
        if ptr_eq(priority, node):
            global_store_ptr("pcc_vthread_io_ready_priority_py", null())
        store_ptr(node, 8, null())
        store_ptr(node, READY_NODE_PREVIOUS_OFFSET, null())
        thread = _ready_node_take(node, 1)
        if ptr_is_null(thread) == 0:
            break
    pending: int = 0
    if ptr_is_null(global_load_ptr("pcc_vthread_io_ready_head_py")) == 0:
        pending = 1
    _counter_set(global_addr("pcc_vthread_io_ready_pending_py"), pending)
    _scheduler_unlock()
    return thread


def _dequeue_carrier(index: int, owner: int):
    while True:
        node = _carrier_pop(index, owner)
        if ptr_is_null(node):
            return null()
        thread = _ready_node_take(node, 0)
        if ptr_is_null(thread) == 0:
            return thread


def _dequeue():
    if _counter(global_addr("pcc_vthread_ready_count_py")) == 0:
        return null()
    io_pending = atomic_load_i64(
        global_addr("pcc_vthread_io_ready_pending_py"), 0, "acquire"
    )
    if io_pending != 0:
        # Ready I/O must not wait behind a cohort of new application tasks.
        # Give ordinary work at least one opportunity after eight I/O tasks;
        # an empty ordinary queue falls back to I/O without an idle sleep.
        io_budget_slot = global_addr("pcc_vthread_io_ready_budget_py")
        io_budget = load_i32(io_budget_slot, 0)
        if io_budget < 8:
            store_i32(io_budget_slot, 0, io_budget + 1)
            thread = _dequeue_io_ready()
            if ptr_is_null(thread) == 0:
                return thread
        else:
            store_i32(io_budget_slot, 0, 0)
    carrier_count = _counter(
        global_addr("pcc_vthread_carrier_queue_count_py")
    )
    own = load_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"), 0
    )
    if carrier_count > 0 and own >= 0 and own < carrier_count:
        budget_slot = global_addr("pcc_vthread_local_poll_budget_py")
        budget = load_i32(budget_slot, 0)
        store_i32(budget_slot, 0, (budget + 1) % 32)
        injected = _counter(global_addr("pcc_vthread_injection_pending_py"))
        if budget == 31 or (injected != 0 and budget % 2 == 1):
            # Share service with an actual injection backlog. One global
            # item per 32 local steps multiplied the wait of an overflow
            # cohort by 32. Keep periodic polling even without the hint;
            # a missed/empty poll still proceeds to local work.
            thread = _dequeue_global()
            if ptr_is_null(thread) == 0:
                return thread
        thread = _dequeue_carrier(own, 1)
        if ptr_is_null(thread) == 0:
            return thread
        offset = 1
        while offset < carrier_count:
            victim = (own + offset) % carrier_count
            thread = _dequeue_carrier(victim, 0)
            if ptr_is_null(thread) == 0:
                _counter_add(
                    global_addr("pcc_vthread_carrier_steal_count_py"), 1
                )
                return thread
            offset = offset + 1
    elif carrier_count > 0:
        index = 0
        while index < carrier_count:
            thread = _dequeue_carrier(index, 0)
            if ptr_is_null(thread) == 0:
                return thread
            index = index + 1
    thread = _dequeue_global()
    if ptr_is_null(thread) == 0 or io_pending == 0:
        return thread
    return _dequeue_io_ready()


# Timer node (56 bytes): thread@0, deadline@8, next@16, root_handle@24,
# child@32, previous@40, sequence@48. next links a node to its right sibling,
# or to the next free node; previous names its left sibling, or the parent of
# a first child. The sequence keeps equal deadlines in insertion order.
TIMER_NODE_SIZE = 56
TIMER_NEXT_OFFSET = 16
TIMER_CHILD_OFFSET = 32
TIMER_PREVIOUS_OFFSET = 40
TIMER_SEQUENCE_OFFSET = 48


def _timer_alloc():
    node = global_load_ptr("pcc_vthread_timer_free_py")
    if ptr_is_null(node) == 0:
        global_store_ptr("pcc_vthread_timer_free_py", load_ptr(node, TIMER_NEXT_OFFSET))
        _counter_add(global_addr("pcc_vthread_timer_cached_py"), -1)
        _counter_add(global_addr("pcc_vthread_timer_reuse_py"), 1)
    else:
        node = malloc(TIMER_NODE_SIZE)
        if ptr_is_null(node) == 0:
            _counter_add(global_addr("pcc_vthread_timer_alloc_py"), 1)
    if ptr_is_null(node) == 0:
        store_ptr(node, 0, null())
        store_i64(node, 8, 0)
        store_ptr(node, TIMER_NEXT_OFFSET, null())
        store_ptr(node, 24, null())
        store_ptr(node, TIMER_CHILD_OFFSET, null())
        store_ptr(node, TIMER_PREVIOUS_OFFSET, null())
        store_i64(node, TIMER_SEQUENCE_OFFSET, 0)
    return node


def _timer_meld(left, right):
    """Join two heaps under the earlier root and return it.

    All pending timers form one pairing heap, linked through their nodes and
    changed only under the scheduler lock; the deadlines of waits for
    descriptors form another. A sorted list made each sleeping
    thread walk past every earlier timer with that lock held: 50 million
    steps for 10,000 threads, while every carrier waited. Adding a timer to
    the heap takes one comparison, and removing one takes O(log n) amortized.
    Nothing here allocates, so no step can fail.
    """
    if ptr_is_null(left):
        return right
    if ptr_is_null(right):
        return left
    winner = left
    loser = right
    left_deadline = load_i64(left, 8)
    right_deadline = load_i64(right, 8)
    if (right_deadline < left_deadline
            or (right_deadline == left_deadline
                and load_i64(right, TIMER_SEQUENCE_OFFSET) < load_i64(left, TIMER_SEQUENCE_OFFSET))):
        winner = right
        loser = left
    first = load_ptr(winner, TIMER_CHILD_OFFSET)
    store_ptr(loser, TIMER_NEXT_OFFSET, first)
    store_ptr(loser, TIMER_PREVIOUS_OFFSET, winner)
    if ptr_is_null(first) == 0:
        store_ptr(first, TIMER_PREVIOUS_OFFSET, loser)
    store_ptr(winner, TIMER_CHILD_OFFSET, loser)
    return winner


def _timer_take_children(node):
    """Detach the children of ``node`` and return them as one heap.

    Neighbours meld in pairs first, and the pairs then meld from the right:
    this order is what bounds the average cost of later removals.
    """
    child = load_ptr(node, TIMER_CHILD_OFFSET)
    store_ptr(node, TIMER_CHILD_OFFSET, null())
    pairs = null()
    while ptr_is_null(child) == 0:
        sibling = load_ptr(child, TIMER_NEXT_OFFSET)
        after = null()
        store_ptr(child, TIMER_NEXT_OFFSET, null())
        if ptr_is_null(sibling) == 0:
            after = load_ptr(sibling, TIMER_NEXT_OFFSET)
            store_ptr(sibling, TIMER_NEXT_OFFSET, null())
        pair = _timer_meld(child, sibling)
        store_ptr(pair, TIMER_NEXT_OFFSET, pairs)
        pairs = pair
        child = after
    root = null()
    while ptr_is_null(pairs) == 0:
        after = load_ptr(pairs, TIMER_NEXT_OFFSET)
        store_ptr(pairs, TIMER_NEXT_OFFSET, null())
        root = _timer_meld(root, pairs)
        pairs = after
    if ptr_is_null(root) == 0:
        store_ptr(root, TIMER_PREVIOUS_OFFSET, null())
    return root


def _timer_heap_add(head, node):
    """Add a node that holds its deadline and return the new root."""
    sequence_slot = global_addr("pcc_vthread_timer_sequence_py")
    sequence = load_i64(sequence_slot, 0) + 1
    store_i64(sequence_slot, 0, sequence)
    store_i64(node, TIMER_SEQUENCE_OFFSET, sequence)
    return _timer_meld(head, node)


def _timer_heap_remove(head, node):
    """Take a node out, wherever it is in the heap, and return the new root."""
    rest = _timer_take_children(node)
    if ptr_eq(node, head):
        return rest
    previous = load_ptr(node, TIMER_PREVIOUS_OFFSET)
    after = load_ptr(node, TIMER_NEXT_OFFSET)
    if ptr_eq(load_ptr(previous, TIMER_CHILD_OFFSET), node):
        store_ptr(previous, TIMER_CHILD_OFFSET, after)
    else:
        store_ptr(previous, TIMER_NEXT_OFFSET, after)
    if ptr_is_null(after) == 0:
        store_ptr(after, TIMER_PREVIOUS_OFFSET, previous)
    return _timer_meld(head, rest)


def _timer_set_head(node) -> None:
    global_store_ptr("pcc_vthread_timer_head_py", node)
    deadline = READY_NODE_NO_DEADLINE
    if ptr_is_null(node) == 0:
        deadline = load_i64(node, 8)
    _counter_set(global_addr("pcc_vthread_timer_deadline_py"), deadline)


def _timer_link(node) -> None:
    """Queue a node that holds its thread, deadline and root."""
    _timer_set_head(_timer_heap_add(global_load_ptr("pcc_vthread_timer_head_py"), node))
    _counter_add(global_addr("pcc_vthread_timer_count_py"), 1)


def _timer_unlink(node) -> None:
    _timer_set_head(_timer_heap_remove(global_load_ptr("pcc_vthread_timer_head_py"), node))
    _counter_add(global_addr("pcc_vthread_timer_count_py"), -1)


def _timer_release(node) -> None:
    handle = load_ptr(node, 24)
    if ptr_is_null(handle) == 0:
        pcc_gc_scheduler_root_unregister_handle(handle)
        _effect(2, 2, -1, -1)
    pcc_gc_store_root(node, null())
    store_ptr(node, TIMER_NEXT_OFFSET, global_load_ptr("pcc_vthread_timer_free_py"))
    store_ptr(node, 24, null())
    global_store_ptr("pcc_vthread_timer_free_py", node)
    _counter_add(global_addr("pcc_vthread_timer_cached_py"), 1)


def _timer_cancel(vthread) -> int:
    node = load_ptr(vthread, 56)
    if load_i64(vthread, 120) == 1:
        store_i64(vthread, 120, 0)
    if ptr_is_null(node):
        return 0
    # A thread names its node exactly while the node is queued: both change
    # in the same critical section.
    store_ptr(vthread, 56, null())
    _timer_unlink(node)
    _timer_release(node)
    _effect(12, 2, 0, atomic_load_i64(vthread, 32, "acquire"))
    return 1


def _timer_add(vthread, deadline: int) -> int:
    current = global_load_ptr("pcc_vthread_timer_head_py")
    advances_head = ptr_is_null(current) != 0
    if ptr_is_null(current) == 0 and deadline < load_i64(current, 8):
        advances_head = True
    # Interrupt before publication, while retaining the scheduler mutex.
    # wait_finish must reacquire this mutex, so a retained eventfd/EVFILT_USER
    # wake cannot pass the forthcoming publication. Failure leaves the old
    # timer/task untouched; a later allocation failure is only a harmless wake.
    if advances_head and _io_interrupt_locked() != 0:
        return -1
    # Reserve the replacement before touching the caller's current wait. A
    # failed allocation must not leave a Condition waiter (or a caller that
    # catches the error) with a newly armed timer or retire its old one.
    node = _timer_alloc()
    if ptr_is_null(node):
        return -1
    handle = pcc_gc_scheduler_root_register_handle(node)
    if ptr_is_null(handle):
        free(node)
        return -1
    store_ptr(node, 24, handle)
    store_i64(node, 8, deadline)
    pcc_gc_store_root(node, vthread)
    _effect(1, 2, 1, -1)
    _timer_cancel(vthread)
    _timer_link(node)
    store_ptr(vthread, 56, node)
    store_i64(vthread, 120, 1)
    atomic_store_i64(vthread, 32, 3, "release")
    _effect(8, 2, 0, 3)
    return 0


def _scheduler_wait_deadline_locked(now: int, timeout_ms: int) -> int:
    """Bound a kernel wait by the earliest sleep timer and I/O deadline."""
    deadline = -1
    if timeout_ms >= 0:
        deadline = now + timeout_ms
    timer = global_load_ptr("pcc_vthread_timer_head_py")
    if ptr_is_null(timer) == 0 and (deadline < 0 or load_i64(timer, 8) < deadline):
        deadline = load_i64(timer, 8)
    wait = global_load_ptr("pcc_vthread_io_deadline_head_py")
    if ptr_is_null(wait) == 0 and (deadline < 0 or load_i64(wait, 8) < deadline):
        deadline = load_i64(wait, 8)
    return deadline


# Records found by fd: the waits for descriptors and the open TCP descriptors.
# A record holds a link of three words: fd@0, next@8, and the address of the
# pointer that leads to it@16, so it can be unlinked without a search. A table
# is 67 words: larger buckets@0 and their number@8 once it has outgrown the 64
# at its end, then the number of records@16. The scheduler lock guards both.
FD_NEXT_OFFSET = 8
FD_SLOT_OFFSET = 16


def _fd_mask(table) -> int:
    size = load_i64(table, 8)
    if size == 0:
        return 63
    return size - 1


def _fd_bucket(table, index: int):
    larger = load_ptr(table, 0)
    if ptr_is_null(larger):
        return ptr_add(table, 24 + index * 8)
    return ptr_add(larger, index * 8)


def _fd_match(link, fd: int):
    while ptr_is_null(link) == 0 and load_i64(link, 0) != fd:
        link = load_ptr(link, FD_NEXT_OFFSET)
    return link


def _fd_first(table, fd: int):
    """The newest link for ``fd``, or null. Older ones follow it, reached by
    _fd_match(next, fd)."""
    return _fd_match(load_ptr(_fd_bucket(table, fd & _fd_mask(table)), 0), fd)


def _fd_place(slot, link) -> None:
    """Put ``link`` where the pointer at ``slot`` leads."""
    after = load_ptr(slot, 0)
    store_ptr(link, FD_NEXT_OFFSET, after)
    store_ptr(link, FD_SLOT_OFFSET, slot)
    if ptr_is_null(after) == 0:
        store_ptr(after, FD_SLOT_OFFSET, ptr_add(link, FD_NEXT_OFFSET))
    store_ptr(slot, 0, link)


def _fd_grow(table) -> None:
    """Double the buckets. Without memory the chains only get longer."""
    size = _fd_mask(table) + 1
    grown = calloc(size * 2, 8)
    if ptr_is_null(grown):
        return
    index = 0
    while index < size:
        # Each chain splits in two and keeps its order.
        low = ptr_add(grown, index * 8)
        high = ptr_add(grown, (index + size) * 8)
        link = load_ptr(_fd_bucket(table, index), 0)
        while ptr_is_null(link) == 0:
            after = load_ptr(link, FD_NEXT_OFFSET)
            if load_i64(link, 0) & size != 0:
                _fd_place(high, link)
                high = ptr_add(link, FD_NEXT_OFFSET)
            else:
                _fd_place(low, link)
                low = ptr_add(link, FD_NEXT_OFFSET)
            link = after
        index = index + 1
    free(load_ptr(table, 0))
    store_ptr(table, 0, grown)
    store_i64(table, 8, size * 2)


def _fd_link(table, link, fd: int) -> None:
    count = load_i64(table, 16) + 1
    store_i64(table, 16, count)
    if count > _fd_mask(table) + 1:
        _fd_grow(table)
    store_i64(link, 0, fd)
    _fd_place(_fd_bucket(table, fd & _fd_mask(table)), link)


def _fd_unlink(table, link) -> None:
    slot = load_ptr(link, FD_SLOT_OFFSET)
    after = load_ptr(link, FD_NEXT_OFFSET)
    store_ptr(slot, 0, after)
    if ptr_is_null(after) == 0:
        store_ptr(after, FD_SLOT_OFFSET, slot)
    store_i64(table, 16, load_i64(table, 16) - 1)


def _fd_after(table, link):
    """The link after ``link`` in a walk over the whole table, which starts
    and ends with null."""
    bucket = 0
    mask = _fd_mask(table)
    if ptr_is_null(link) == 0:
        after = load_ptr(link, FD_NEXT_OFFSET)
        if ptr_is_null(after) == 0:
            return after
        bucket = (load_i64(link, 0) & mask) + 1
    while bucket <= mask:
        after = load_ptr(_fd_bucket(table, bucket), 0)
        if ptr_is_null(after) == 0:
            return after
        bucket = bucket + 1
    return null()


# IO node: the seven words of a timer node, which put a wait with a deadline
# into the heap of I/O deadlines, then its fd link@56 and events@80.
# The deadline@8 is -1 for a wait without one.
IO_NODE_SIZE = 88
IO_LINK_OFFSET = 56
IO_EVENTS_OFFSET = 80


def _io_alloc():
    node = global_load_ptr("pcc_vthread_io_free_py")
    if ptr_is_null(node) == 0:
        global_store_ptr("pcc_vthread_io_free_py", load_ptr(node, TIMER_NEXT_OFFSET))
        _counter_add(global_addr("pcc_vthread_io_cached_py"), -1)
        _counter_add(global_addr("pcc_vthread_io_reuse_py"), 1)
    else:
        node = malloc(IO_NODE_SIZE)
        if ptr_is_null(node) == 0:
            _counter_add(global_addr("pcc_vthread_io_alloc_py"), 1)
    if ptr_is_null(node) == 0:
        store_ptr(node, 0, null())
        store_i64(node, 8, -1)
        store_ptr(node, TIMER_NEXT_OFFSET, null())
        store_ptr(node, 24, null())
        store_ptr(node, TIMER_CHILD_OFFSET, null())
        store_ptr(node, TIMER_PREVIOUS_OFFSET, null())
    return node


def _io_release(node) -> None:
    handle = load_ptr(node, 24)
    if ptr_is_null(handle) == 0:
        pcc_gc_scheduler_root_unregister_handle(handle)
        _effect(2, 3, -1, -1)
    pcc_gc_store_root(node, null())
    store_ptr(node, TIMER_NEXT_OFFSET, global_load_ptr("pcc_vthread_io_free_py"))
    store_ptr(node, 24, null())
    global_store_ptr("pcc_vthread_io_free_py", node)
    _counter_add(global_addr("pcc_vthread_io_cached_py"), 1)


def _io_link(node, fd: int) -> None:
    """Queue a node that holds its thread, root, events and deadline."""
    _fd_link(global_addr("pcc_vthread_io_waits_py"), ptr_add(node, IO_LINK_OFFSET), fd)
    if load_i64(node, 8) >= 0:
        global_store_ptr(
            "pcc_vthread_io_deadline_head_py",
            _timer_heap_add(global_load_ptr("pcc_vthread_io_deadline_head_py"), node),
        )
    _counter_add(global_addr("pcc_vthread_io_count_py"), 1)


def _io_unlink(node) -> None:
    _fd_unlink(global_addr("pcc_vthread_io_waits_py"), ptr_add(node, IO_LINK_OFFSET))
    if load_i64(node, 8) >= 0:
        global_store_ptr(
            "pcc_vthread_io_deadline_head_py",
            _timer_heap_remove(global_load_ptr("pcc_vthread_io_deadline_head_py"), node),
        )
    _counter_add(global_addr("pcc_vthread_io_count_py"), -1)


def _io_owner(node):
    """The thread that waits through ``node``, or null for a stale node."""
    thread = pcc_gc_load_ptr(null(), node)
    if (
        ptr_is_null(thread)
        or is_tagged_int(thread)
        or load_i32(thread, 8) != PY_TYPE_VIRTUAL_THREAD
        or ptr_eq(load_ptr(thread, 64), node) == 0
    ):
        return null()
    return thread


def _io_forget(thread) -> None:
    """Clear what a thread records about its wait for a descriptor."""
    store_ptr(thread, 64, null())
    wait_kind = load_i64(thread, 120)
    if wait_kind == 2 or wait_kind == 3:
        store_i64(thread, 120, 0)


def _io_is_parked(thread) -> int:
    if ptr_is_null(thread) or atomic_load_i64(thread, 32, "acquire") != 3:
        return 0
    wait_kind = load_i64(thread, 120)
    if wait_kind == 2 or wait_kind == 3:
        return 1
    return 0


def _waitset_dispose_locked() -> int:
    if load_i32(global_addr("pcc_vthread_wait_active_py"), 0) != 0:
        return -1
    if load_i32(global_addr("pcc_vthread_waitset_ready_py"), 0) != 0:
        pcc_io_waitset_dispose(global_addr("pcc_vthread_waitset_py"))
    store_i32(global_addr("pcc_vthread_waitset_ready_py"), 0, 0)
    store_i32(global_addr("pcc_vthread_waitset_backend_py"), 0, 0)
    store_i32(global_addr("pcc_vthread_wait_active_py"), 0, 0)
    return 0


def _waitset_init() -> int:
    if load_i32(global_addr("pcc_vthread_waitset_ready_py"), 0) != 0:
        return 0
    requested = pcc_platform_getenv(cstr("PCC_VTHREAD_IO_BACKEND"))
    force_poll = _cstr_equals(requested, cstr("poll"))
    force_kqueue = _cstr_equals(requested, cstr("kqueue"))
    force_epoll = _cstr_equals(requested, cstr("epoll"))
    backend = 0
    if force_kqueue != 0 and pcc_io_waitset_kqueue_available() != 0:
        backend = 1
    elif force_epoll != 0 and pcc_io_waitset_epoll_available() != 0:
        backend = 2
    elif (
        force_poll == 0
        and force_kqueue == 0
        and force_epoll == 0
        and pcc_io_waitset_kqueue_available() != 0
    ):
        backend = 1
    elif (
        force_poll == 0
        and force_kqueue == 0
        and force_epoll == 0
        and pcc_io_waitset_epoll_available() != 0
    ):
        backend = 2
    ws = global_addr("pcc_vthread_waitset_py")
    if pcc_io_waitset_init(ws, backend) != 0:
        backend = 0
        if pcc_io_waitset_init(ws, 0) != 0:
            return -1
    store_i32(global_addr("pcc_vthread_waitset_backend_py"), 0, backend)
    store_i32(global_addr("pcc_vthread_wait_active_py"), 0, 0)
    store_i32(global_addr("pcc_vthread_waitset_ready_py"), 0, 1)
    # The scheduler's GC-rooted IO waits survive a carrier-pool stop.  Rebuild
    # the disposed kernel registrations before the restarted pool can run.
    waits = global_addr("pcc_vthread_io_waits_py")
    link = _fd_after(waits, null())
    while ptr_is_null(link) == 0:
        fd = load_i64(link, 0)
        # One registration serves all waits for an fd.
        if ptr_eq(link, _fd_first(waits, fd)) and _io_refresh_registered(fd) != 0:
            _waitset_dispose_locked()
            return -1
        link = _fd_after(waits, link)
    return 0


def _cstr_equals(left, right) -> int:
    if ptr_is_null(left) or ptr_is_null(right):
        return 0
    index = 0
    while index < 16:
        lhs = load_i8(left, index)
        rhs = load_i8(right, index)
        if lhs != rhs:
            return 0
        if lhs == 0:
            return 1
        index = index + 1
    return 0


def _io_interrupt_locked() -> int:
    if load_i32(global_addr("pcc_vthread_wait_active_py"), 0) == 0:
        return 0
    if load_i32(global_addr("pcc_vthread_waitset_ready_py"), 0) == 0:
        return 0
    return pcc_io_waitset_interrupt(global_addr("pcc_vthread_waitset_py"))


def _io_refresh_registered(fd: int) -> int:
    """Register the union of what the waits for ``fd`` ask for.

    The scheduler keeps the deadlines, so the waitset gets none.
    """
    interest = 0
    link = _fd_first(global_addr("pcc_vthread_io_waits_py"), fd)
    while ptr_is_null(link) == 0:
        interest = interest | load_i64(link, IO_EVENTS_OFFSET - IO_LINK_OFFSET)
        link = _fd_match(load_ptr(link, FD_NEXT_OFFSET), fd)
    ws = global_addr("pcc_vthread_waitset_py")
    pcc_io_waitset_remove(ws, fd)
    result = 0
    if interest != 0:
        result = pcc_io_waitset_add(ws, fd, interest, -1, 0)
    if _io_interrupt_locked() != 0:
        result = -1
    return result


def _io_refresh(fd: int) -> int:
    if _waitset_init() != 0:
        return -1
    return _io_refresh_registered(fd)


def _io_cancel(vthread) -> int:
    # A thread names its node exactly while the node is queued: both change
    # in the same critical section.
    node = load_ptr(vthread, 64)
    _io_forget(vthread)
    if ptr_is_null(node):
        return 0
    fd = load_i64(node, IO_LINK_OFFSET)
    _io_unlink(node)
    _io_release(node)
    refresh_result = _io_refresh(fd)
    _effect(13, 3, 0, atomic_load_i64(vthread, 32, "acquire"))
    if refresh_result != 0:
        return -1
    return 1


def _io_wake_locked(node, events: int) -> int:
    """End a wait whose descriptor reported ``events`` or whose time is up.

    Returns 1 when its thread became ready, 0 for a stale node, and -1 when
    there was no memory for the ready entry; the wait then stays as it is.
    """
    thread = _io_owner(node)
    parked = _io_is_parked(thread)
    ready_node = null()
    if parked != 0:
        # Reserve allocation and root ownership before unlinking the node.
        ready_node = _ready_reserve(thread)
        if ptr_is_null(ready_node):
            return -1
    _io_unlink(node)
    if ptr_is_null(thread) == 0:
        _io_forget(thread)
    if parked != 0:
        deadline = load_i64(node, 8)
        if deadline >= 0:
            store_i64(ready_node, READY_NODE_DEADLINE_OFFSET, deadline)
        # A disconnect cohort still needs cleanup, but must
        # not fill the priority lane ahead of new read/write events.
        # Ordinary service remains bounded by the I/O dispatch budget.
        # Keep timeout wakeups prompt: they may drive a listener's
        # periodic accept check as well as request deadline handling.
        io_ready: int = 1
        if (events & 56) != 0:
            io_ready = 0
        _ready_commit(thread, ready_node, io_ready)
        _effect(11, 3, 0, 1)
    _io_release(node)
    return parked


def _io_wake_fd_locked(fd: int, events: int, now: int) -> int:
    """End the waits for ``fd`` that ``events`` satisfy or whose deadline has
    passed, and register ``fd`` again for the rest.

    Returns the number of threads made ready, or -1 when memory or the
    registration failed; a wait that could not end is then still queued.
    """
    woken = 0
    failed = 0
    link = _fd_first(global_addr("pcc_vthread_io_waits_py"), fd)
    while ptr_is_null(link) == 0:
        node = ptr_add(link, -IO_LINK_OFFSET)
        link = _fd_match(load_ptr(link, FD_NEXT_OFFSET), fd)
        deadline = load_i64(node, 8)
        if (events & (load_i64(node, IO_EVENTS_OFFSET) | 56) != 0
                or (deadline >= 0 and deadline <= now)):
            outcome = _io_wake_locked(node, events)
            if outcome < 0:
                failed = 1
            else:
                woken = woken + outcome
    if _io_refresh(fd) != 0 or failed != 0:
        return -1
    return woken


def _io_close_waiters_locked(fd: int) -> int:
    """Reserve every ready root before retiring waiters for a closing fd."""
    waits = global_addr("pcc_vthread_io_waits_py")
    reserved = null()
    reserved_tail = null()
    link = _fd_first(waits, fd)
    while ptr_is_null(link) == 0:
        thread = _io_owner(ptr_add(link, -IO_LINK_OFFSET))
        if _io_is_parked(thread) != 0:
            ready = _ready_reserve(thread)
            if ptr_is_null(ready):
                while ptr_is_null(reserved) == 0:
                    after = load_ptr(reserved, 8)
                    _ready_release(reserved)
                    reserved = after
                return -1
            store_ptr(ready, 8, null())
            if ptr_is_null(reserved_tail):
                reserved = ready
            else:
                store_ptr(reserved_tail, 8, ready)
            reserved_tail = ready
        link = _fd_match(load_ptr(link, FD_NEXT_OFFSET), fd)

    link = _fd_first(waits, fd)
    while ptr_is_null(link) == 0:
        node = ptr_add(link, -IO_LINK_OFFSET)
        link = _fd_match(load_ptr(link, FD_NEXT_OFFSET), fd)
        thread = _io_owner(node)
        parked = _io_is_parked(thread)
        _io_unlink(node)
        if ptr_is_null(thread) == 0:
            _io_forget(thread)
        if parked != 0:
            ready = reserved
            reserved = load_ptr(ready, 8)
            store_ptr(ready, 8, null())
            _ready_commit(thread, ready)
            _effect(11, 3, 0, 1)
        _io_release(node)
    if load_i32(global_addr("pcc_vthread_waitset_ready_py"), 0) != 0:
        pcc_io_waitset_remove(global_addr("pcc_vthread_waitset_py"), fd)
        _io_interrupt_locked()
    return 0


def _io_add(vthread, fd: int, events: int, deadline: int) -> int:
    node = _io_alloc()
    if ptr_is_null(node):
        return -1
    handle = pcc_gc_scheduler_root_register_handle(node)
    if ptr_is_null(handle):
        free(node)
        return -1
    store_ptr(node, 24, handle)
    pcc_gc_store_root(node, vthread)
    store_i64(node, 8, deadline)
    store_i64(node, IO_EVENTS_OFFSET, events)
    _io_link(node, fd)
    store_ptr(vthread, 64, node)
    if events & 4 != 0:
        store_i64(vthread, 120, 3)
    else:
        store_i64(vthread, 120, 2)
    if _io_refresh(fd) != 0:
        _io_cancel(vthread)
        return -1
    # Publish successful registrations, including a replacement that leaves
    # the number of waiting descriptors unchanged.
    atomic_rmw_i64("add", global_addr("pcc_vthread_io_registration_epoch_py"), 0, 1, "release")
    _effect(1, 3, 1, -1)
    _effect(10, 3, 0, atomic_load_i64(vthread, 32, "acquire"))
    return 0


@c_abi_export("py_virtual_thread_new")
def py_virtual_thread_new(continuation):
    vthread = pcc_gc_alloc(PYVIRTUALTHREADOBJECT_SIZE, PY_TYPE_VIRTUAL_THREAD, 0)
    if ptr_is_null(vthread):
        return null()
    identity: int = atomic_rmw_i64(
        "add", global_addr("pcc_vthread_identity_counter_py"), 0, 1, "relaxed"
    ) + 1
    store_i64(vthread, PYVIRTUALTHREADOBJECT_IDENTITY_OFFSET, identity)
    store_ptr(vthread, 16, null())
    store_ptr(vthread, 24, null())
    store_i64(vthread, 32, 0)
    store_i64(vthread, 40, 0)
    store_i64(vthread, 48, 0)
    store_ptr(vthread, 56, null())
    store_ptr(vthread, 64, null())
    store_ptr(vthread, 72, null())
    store_i64(vthread, 80, 0)
    store_ptr(vthread, 88, null())
    store_ptr(vthread, 96, null())
    store_ptr(vthread, 104, null())
    store_ptr(vthread, 112, null())
    store_i64(vthread, 120, 0)
    store_i64(vthread, 128, 0)
    store_ptr(vthread, 136, null())
    store_ptr(vthread, 144, null())
    store_ptr(vthread, 152, null())
    store_ptr(vthread, 160, null())
    store_ptr(vthread, 168, null())
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    if ptr_is_null(continuation):
        continuation = global_load_ptr("py_None")
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 16), continuation)
    py_gc_track(vthread)
    return vthread


def _start_fresh_on_carrier(vthread) -> int:
    """1 when a new thread was started locally, 0 for the coordinated path."""
    index = load_i32(global_addr("pcc_current_virtual_thread_carrier_py"), 0)
    count = _counter(global_addr("pcc_vthread_carrier_queue_count_py"))
    if index < 0 or index >= count or atomic_load_i64(vthread, 32, "acquire") != 0:
        return 0
    pcc_current_thread_id()
    pcc_thread_no_park_enter()
    node = _ready_reserve(vthread)
    if ptr_is_null(node):
        pcc_thread_no_park_exit()
        return -1
    if atomic_cas_i64(vthread, 32, 0, 1, "acq_rel", "acquire") != 0:
        _ready_release(node)
        pcc_thread_no_park_exit()
        return 0
    if atomic_cas_i64(vthread, 40, 0, 1, "acq_rel", "acquire") == 0:
        _counter_add(global_addr("pcc_vthread_ready_count_py"), 1)
        _effect(3, 0, 0, 1)
        if _carrier_push(index, node) != 0:
            _scheduler_signal_unlocked()
        else:
            # The bounded local queue is full. Never acquire the scheduler
            # mutex while holding a queue/pool lock; overflow keeps its root.
            if _scheduler_lock() != 0:
                pcc_platform_abort()
                return -1
            _queue_push(global_addr("pcc_vthread_ready_head_py"),
                        global_addr("pcc_vthread_ready_tail_py"), node)
            _scheduler_signal()
            _scheduler_unlock()
    else:
        # Cancellation/readiness won publication after our NEW -> READY CAS.
        _ready_release(node)
    _effect(4, 0, 0, atomic_load_i64(vthread, 32, "acquire"))
    pcc_thread_no_park_exit()
    return 1


@c_abi_export("py_virtual_thread_start")
def py_virtual_thread_start(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread) or atomic_load_i64(vthread, 32, "acquire") == 4:
        return -1
    started = _start_fresh_on_carrier(vthread)
    if started > 0:
        return 0
    if started < 0:
        return -1
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        _scheduler_unlock()
        return -1
    if load_i64(vthread, 120) >= 4 or ptr_is_null(load_ptr(vthread, 104)) == 0:
        _scheduler_unlock()
        return -1
    _timer_cancel(vthread)
    _io_cancel(vthread)
    state = atomic_load_i64(vthread, 32, "acquire")
    if state == 0 or state == 3:
        atomic_cas_i64(vthread, 32, state, 1, "acq_rel", "acquire")
    result = _enqueue(vthread)
    if result == 0:
        _effect(4, 0, 0, atomic_load_i64(vthread, 32, "acquire"))
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_park")
def py_virtual_thread_park(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread) or atomic_load_i64(vthread, 32, "acquire") == 4:
        return -1
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        _scheduler_unlock()
        return -1
    if load_i64(vthread, 120) != 0:
        _scheduler_unlock()
        return -1
    atomic_store_i64(vthread, 32, 3, "release")
    _effect(5, 0, 0, 3)
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_unpark")
def py_virtual_thread_unpark(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread) or atomic_load_i64(vthread, 32, "acquire") == 4:
        return -1
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        _scheduler_unlock()
        return -1
    if load_i64(vthread, 120) >= 4 or ptr_is_null(load_ptr(vthread, 104)) == 0:
        _scheduler_unlock()
        return -1
    _timer_cancel(vthread)
    _io_cancel(vthread)
    result = _make_ready(vthread)
    if result == 0:
        _effect(6, 0, 0, atomic_load_i64(vthread, 32, "acquire"))
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_sleep")
def py_virtual_thread_sleep(vthread, delay_ms: int) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread) or atomic_load_i64(vthread, 32, "acquire") == 4:
        return -1
    # The carrier owns the running claim until _step_finished. A plain
    # yield only changes RUNNING to READY. Leave queue publication to
    # that same step boundary, including when cancellation races the CAS.
    # A registered wait or another task's sleep needs the scheduler lock.
    if (delay_ms <= 0 and ptr_eq(global_load_ptr("pcc_current_virtual_thread_py"), vthread)
            and atomic_load_i64(vthread, 40, "acquire") == 2
            and atomic_load_i64(vthread, 32, "acquire") == 2
            and load_i64(vthread, 120) == 0
            and ptr_is_null(load_ptr(vthread, 56))
            and ptr_is_null(load_ptr(vthread, 64))
            and ptr_is_null(load_ptr(vthread, 104))
            and atomic_cas_i64(vthread, 32, 2, 1, "acq_rel", "acquire") == 2):
        _effect(6, 0, 0, 1)
        return 0
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        _scheduler_unlock()
        return -1
    if load_i64(vthread, 120) >= 4 or ptr_is_null(load_ptr(vthread, 104)) == 0:
        _scheduler_unlock()
        return -1
    if delay_ms <= 0:
        _io_cancel(vthread)
        _timer_cancel(vthread)
        result = _make_ready(vthread)
        if result == 0:
            _effect(6, 0, 0, atomic_load_i64(vthread, 32, "acquire"))
        _scheduler_unlock()
        return result
    result = _timer_add(vthread, _now_ms() + delay_ms)
    if result == 0:
        # A committed timer replaces the old IO wait atomically under this
        # lock. On preparation failure neither prior wait nor task state moves.
        _io_cancel(vthread)
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_cancel_timer")
def py_virtual_thread_cancel_timer(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if _scheduler_lock() != 0:
        return -1
    result = _timer_cancel(vthread)
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_poll_timers")
def py_virtual_thread_poll_timers() -> int:
    # A timer added after this look is seen by the next poll, like one added
    # just after the lock below was released.
    due = _counter(global_addr("pcc_vthread_timer_deadline_py"))
    if due == READY_NODE_NO_DEADLINE:
        return 0
    now = _now_ms()
    if due > now:
        return 0
    if _scheduler_lock() != 0:
        return -1
    woken = 0
    allocation_failed = 0
    while True:
        node = global_load_ptr("pcc_vthread_timer_head_py")
        if ptr_is_null(node) or load_i64(node, 8) > now:
            break
        thread = pcc_gc_load_ptr(null(), node)
        valid = (
            ptr_is_null(thread) == 0
            and is_tagged_int(thread) == 0
            and load_i32(thread, 8) == PY_TYPE_VIRTUAL_THREAD
            and ptr_eq(load_ptr(thread, 56), node) != 0
            and atomic_load_i64(thread, 32, "acquire") == 3
            and load_i64(thread, 120) == 1
        )
        ready_node = null()
        if valid:
            # Keep the timer node/root linked until the replacement ready root
            # exists. On OOM the old wait remains live for the next poll.
            ready_node = _ready_reserve(thread)
            if ptr_is_null(ready_node):
                allocation_failed = 1
                break
        _timer_unlink(node)
        if valid:
            store_ptr(thread, 56, null())
            store_i64(thread, 120, 0)
            _ready_commit(thread, ready_node)
            woken = woken + 1
            _effect(9, 2, 0, 1)
        elif (
            ptr_is_null(thread) == 0
            and is_tagged_int(thread) == 0
            and load_i32(thread, 8) == PY_TYPE_VIRTUAL_THREAD
            and ptr_eq(load_ptr(thread, 56), node) != 0
        ):
            store_ptr(thread, 56, null())
            if load_i64(thread, 120) == 1:
                store_i64(thread, 120, 0)
        _timer_release(node)
    _scheduler_unlock()
    if allocation_failed != 0:
        return -1
    return woken


@c_abi_export("py_virtual_thread_timer_count")
def py_virtual_thread_timer_count() -> int:
    if _scheduler_lock() != 0:
        return -1
    count = _counter(global_addr("pcc_vthread_timer_count_py"))
    _scheduler_unlock()
    return count


# Open TCP descriptor: fd link@0, generation@24.
RESOURCE_GENERATION_OFFSET = 24


@c_abi_export("py_virtual_thread_io_resource_register")
def py_virtual_thread_io_resource_register(fd: int) -> int:
    if fd < 0 or _scheduler_lock() != 0:
        return -1
    resources = global_addr("pcc_vthread_io_resources_py")
    if ptr_is_null(_fd_first(resources, fd)) == 0:
        _scheduler_unlock()
        return -1
    generation = _counter(
        global_addr("pcc_vthread_io_resource_generation_py")
    )
    if generation >= 9223372036854775807:
        _scheduler_unlock()
        return -1
    generation = generation + 1
    node = malloc(32)
    if ptr_is_null(node):
        _scheduler_unlock()
        return -1
    store_i64(node, RESOURCE_GENERATION_OFFSET, generation)
    _fd_link(resources, node, fd)
    _counter_set(
        global_addr("pcc_vthread_io_resource_generation_py"), generation
    )
    _scheduler_unlock()
    return generation


@c_abi_export("py_virtual_thread_io_resource_generation")
def py_virtual_thread_io_resource_generation(fd: int) -> int:
    if fd < 0 or _scheduler_lock() != 0:
        py_raise_owned(py_exc_new(14, cstr("TCP descriptor is not open")))
        return -1
    node = _fd_first(global_addr("pcc_vthread_io_resources_py"), fd)
    generation = -1
    if ptr_is_null(node) == 0:
        generation = load_i64(node, RESOURCE_GENERATION_OFFSET)
    _scheduler_unlock()
    if generation < 0:
        py_raise_owned(py_exc_new(14, cstr("TCP descriptor is not open")))
    return generation


@c_abi_export("py_virtual_thread_io_resource_operation_begin")
def py_virtual_thread_io_resource_operation_begin(
    fd: int, generation: int
) -> int:
    if fd < 0 or generation <= 0 or _scheduler_lock() != 0:
        py_raise_owned(py_exc_new(14, cstr("TCP descriptor was closed")))
        return -1
    node = _fd_first(global_addr("pcc_vthread_io_resources_py"), fd)
    if ptr_is_null(node) or load_i64(node, RESOURCE_GENERATION_OFFSET) != generation:
        _scheduler_unlock()
        py_raise_owned(py_exc_new(14, cstr("TCP descriptor was closed")))
        return -1
    # Success deliberately retains the scheduler mutex through one
    # nonblocking observation syscall.
    return 0


@c_abi_export("py_virtual_thread_io_resource_operation_end")
def py_virtual_thread_io_resource_operation_end() -> None:
    _scheduler_unlock()


@c_abi_export("py_virtual_thread_io_resource_close_begin")
def py_virtual_thread_io_resource_close_begin(fd: int) -> int:
    if fd < 0 or _scheduler_lock() != 0:
        return -1
    resources = global_addr("pcc_vthread_io_resources_py")
    node = _fd_first(resources, fd)
    if ptr_is_null(node):
        _scheduler_unlock()
        return -1
    if _io_close_waiters_locked(fd) != 0:
        _scheduler_unlock()
        return -1
    _fd_unlink(resources, node)
    free(node)
    # Success deliberately retains the scheduler mutex until close completes.
    return 0


def _block_on_fd_common(
    vthread, fd: int, events: int, timeout_ms: int,
    generation: int, check_generation: int, probe_ready: int,
) -> int:
    """One registration/cancellation protocol for both observation styles."""
    vthread = _checked(vthread)
    if (
        ptr_is_null(vthread)
        or atomic_load_i64(vthread, 32, "acquire") == 4
        or fd < 0
        or (check_generation != 0 and generation <= 0)
    ):
        return -1
    if events == 0:
        events = 1
    if _scheduler_lock() != 0:
        return -1
    if check_generation != 0:
        resource = _fd_first(global_addr("pcc_vthread_io_resources_py"), fd)
        if (ptr_is_null(resource)
                or load_i64(resource, RESOURCE_GENERATION_OFFSET) != generation):
            _scheduler_unlock()
            py_raise_owned(py_exc_new(14, cstr("TCP descriptor was closed")))
            return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        _scheduler_unlock()
        return -1
    if load_i64(vthread, 120) >= 4 or ptr_is_null(load_ptr(vthread, 104)) == 0:
        _scheduler_unlock()
        return -1
    ready: int = 0
    if probe_ready != 0:
        ready = poll_fd(fd, events, 0)
        if ready < 0:
            _scheduler_unlock()
            return -1
    _timer_cancel(vthread)
    _io_cancel(vthread)
    if ready != 0:
        if atomic_load_i64(vthread, 32, "acquire") == 2:
            _scheduler_unlock()
            return 1
        if _make_ready(vthread) != 0:
            _scheduler_unlock()
            return -1
        _scheduler_unlock()
        return 1
    deadline = -1
    if timeout_ms >= 0:
        deadline = _now_ms() + timeout_ms
    atomic_store_i64(vthread, 32, 3, "release")
    result = _io_add(vthread, fd, events, deadline)
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_block_on_fd_generation")
def py_virtual_thread_block_on_fd_generation(
    vthread, fd: int, generation: int, events: int, timeout_ms: int,
) -> int:
    return _block_on_fd_common(vthread, fd, events, timeout_ms, generation, 1, 1)


@c_abi_export("py_virtual_thread_block_on_fd")
def py_virtual_thread_block_on_fd(
    vthread, fd: int, events: int, timeout_ms: int,
) -> int:
    return _block_on_fd_common(vthread, fd, events, timeout_ms, 0, 0, 1)


@c_abi_export("py_virtual_thread_wait_on_fd")
def py_virtual_thread_wait_on_fd(
    vthread, fd: int, events: int, timeout_ms: int,
) -> int:
    # The caller has already attempted its nonblocking operation. Registering
    # interest observes readiness that arrives before or during registration;
    # a separate synchronous poll would repeat that observation. This entry
    # deliberately suspends even if the fd is already ready.
    return _block_on_fd_common(vthread, fd, events, timeout_ms, 0, 0, 0)


@c_abi_export("py_virtual_thread_poll_io")
def py_virtual_thread_poll_io(timeout_ms: int) -> int:
    # Ready-only work has no fd state to observe. A registration that this
    # misses is seen by the next step or the idle driver's blocking poll.
    # Avoid taking the lock, or allocating/polling an empty OS waitset, on
    # every virtual-thread resume.
    if timeout_ms == 0 and _counter(global_addr("pcc_vthread_io_count_py")) == 0:
        return 0
    if _scheduler_lock() != 0:
        return -1
    if timeout_ms == 0 and _counter(global_addr("pcc_vthread_io_count_py")) == 0:
        _scheduler_unlock()
        return 0
    if _waitset_init() != 0:
        _scheduler_unlock()
        return -1
    backend = load_i32(global_addr("pcc_vthread_waitset_backend_py"), 0)
    result = stack_alloc(32)
    now = _now_ms()
    # A quiet fd and a pending sleep timer must not turn an outer stepping
    # driver into an infinite kernel wait. Preparation shares this lock with
    # new timers and I/O waits, which wake a prepared later wait.
    wait_deadline = _scheduler_wait_deadline_locked(now, timeout_ms)
    if backend == 0:
        waits = global_addr("pcc_vthread_io_waits_py")
        link = _fd_after(waits, null())
        used_timeout = 0
        while ptr_is_null(link) == 0:
            wait = 0
            if used_timeout == 0 and timeout_ms > 0:
                wait = wait_deadline - now
                if wait < 0:
                    wait = 0
                used_timeout = 1
            fd = load_i64(link, 0)
            revents = poll_fd(
                fd, load_i64(link, IO_EVENTS_OFFSET - IO_LINK_OFFSET), wait
            )
            if revents < 0:
                _scheduler_unlock()
                return -1
            pcc_io_waitset_set_ready(
                global_addr("pcc_vthread_waitset_py"), fd, revents
            )
            link = _fd_after(waits, link)
        if pcc_io_waitset_wait_until(
            global_addr("pcc_vthread_waitset_py"), now, now, result
        ) != 0:
            _scheduler_unlock()
            return -1
    else:
        if load_i32(global_addr("pcc_vthread_wait_active_py"), 0) != 0:
            _scheduler_unlock()
            return 0
        batch = stack_alloc(64)
        if pcc_io_waitset_wait_prepare(
            global_addr("pcc_vthread_waitset_py"),
            now,
            wait_deadline,
            batch,
        ) != 0:
            _scheduler_unlock()
            return -1
        store_i32(global_addr("pcc_vthread_wait_active_py"), 0, 1)
        _scheduler_unlock()

        pcc_io_waitset_wait_block(
            global_addr("pcc_vthread_waitset_py"), batch
        )

        if _scheduler_lock() != 0:
            store_i32(global_addr("pcc_vthread_wait_active_py"), 0, 0)
            pcc_io_waitset_wait_discard(batch)
            return -1
        store_i32(global_addr("pcc_vthread_wait_active_py"), 0, 0)
        if pcc_io_waitset_wait_finish(
            global_addr("pcc_vthread_waitset_py"), batch, result
        ) != 0:
            _scheduler_unlock()
            return -1
    now = _now_ms()
    woken = 0
    failed = 0
    # Only the reported descriptors and the expired waits are looked at. The
    # waitset dropped each descriptor it reported, and the arrays stay valid
    # while those are registered again: only the next wait reuses them.
    ready_events = load_ptr(result, 0)
    ready_length = load_i64(result, 8)
    index = 0
    while index < ready_length:
        outcome = _io_wake_fd_locked(
            load_i64(ready_events, index * 16),
            load_i64(ready_events, index * 16 + 8),
            now,
        )
        if outcome < 0:
            failed = 1
        else:
            woken = woken + outcome
        index = index + 1
    # After a failure the expired waits stay, and the next poll starts with them.
    while failed == 0:
        node = global_load_ptr("pcc_vthread_io_deadline_head_py")
        if ptr_is_null(node) or load_i64(node, 8) > now:
            break
        outcome = _io_wake_fd_locked(load_i64(node, IO_LINK_OFFSET), 0, now)
        if outcome < 0:
            failed = 1
        else:
            woken = woken + outcome
    _scheduler_unlock()
    if failed != 0:
        return -1
    return woken


@c_abi_export("py_virtual_thread_io_wait_count")
def py_virtual_thread_io_wait_count() -> int:
    if _scheduler_lock() != 0:
        return -1
    count = _counter(global_addr("pcc_vthread_io_count_py"))
    _scheduler_unlock()
    return count


@c_abi_export("py_virtual_thread_io_wait_active")
def py_virtual_thread_io_wait_active() -> int:
    if _scheduler_lock() != 0:
        return 0
    active = load_i32(global_addr("pcc_vthread_wait_active_py"), 0)
    _scheduler_unlock()
    if active != 0:
        return 1
    return 0


@c_abi_export("py_virtual_thread_io_backend")
def py_virtual_thread_io_backend() -> int:
    if _scheduler_lock() != 0:
        return -1
    if _waitset_init() != 0:
        _scheduler_unlock()
        return -1
    backend = load_i32(global_addr("pcc_vthread_waitset_backend_py"), 0)
    _scheduler_unlock()
    return backend


@c_abi_export("py_virtual_thread_poll_ready")
def py_virtual_thread_poll_ready():
    pcc_current_thread_id()
    pcc_thread_no_park_enter()
    ready = _dequeue()
    pcc_thread_no_park_exit()
    return ready


@c_abi_export("py_virtual_thread_ready_count")
def py_virtual_thread_ready_count() -> int:
    # One atomic word: the lock around its load added only contention.
    return _counter(global_addr("pcc_vthread_ready_count_py"))


@c_abi_export("py_virtual_thread_node_pool_stat")
def py_virtual_thread_node_pool_stat(family: int, metric: int) -> int:
    if metric < 0 or metric > 2:
        return -1
    if family == 0:
        if metric == 0:
            return _counter(global_addr("pcc_vthread_ready_alloc_py"))
        if metric == 1:
            return _counter(global_addr("pcc_vthread_ready_reuse_py"))
        return _counter(global_addr("pcc_vthread_ready_cached_py"))
    elif family == 1:
        if metric == 0:
            return _counter(global_addr("pcc_vthread_waiter_alloc_py"))
        if metric == 1:
            return _counter(global_addr("pcc_vthread_waiter_reuse_py"))
        return _counter(global_addr("pcc_vthread_waiter_cached_py"))
    elif family == 2:
        if metric == 0:
            return _counter(global_addr("pcc_vthread_timer_alloc_py"))
        if metric == 1:
            return _counter(global_addr("pcc_vthread_timer_reuse_py"))
        return _counter(global_addr("pcc_vthread_timer_cached_py"))
    elif family == 3:
        if metric == 0:
            return _counter(global_addr("pcc_vthread_io_alloc_py"))
        if metric == 1:
            return _counter(global_addr("pcc_vthread_io_reuse_py"))
        return _counter(global_addr("pcc_vthread_io_cached_py"))
    else:
        return -1


@c_abi_export("py_virtual_thread_carrier_count")
def py_virtual_thread_carrier_count() -> int:
    return _counter(global_addr("pcc_vthread_carrier_count_py"))


@c_abi_export("py_virtual_thread_carrier_steal_count")
def py_virtual_thread_carrier_steal_count() -> int:
    return _counter(global_addr("pcc_vthread_carrier_steal_count_py"))


@c_abi_export("py_virtual_thread_carrier_queue_count")
def py_virtual_thread_carrier_queue_count() -> int:
    return _counter(global_addr("pcc_vthread_carrier_queue_count_py"))


@c_abi_export("py_virtual_thread_carrier_queue_depth")
def py_virtual_thread_carrier_queue_depth(index: int) -> int:
    carrier_count = _counter(
        global_addr("pcc_vthread_carrier_queue_count_py")
    )
    if index < 0 or index >= carrier_count:
        return -1
    queue = _carrier_queue(index)
    _raw_queue_lock(queue)
    depth: int = -1
    if index < _counter(global_addr("pcc_vthread_carrier_queue_count_py")):
        depth = load_i64(_carrier_length_slot(queue), 0)
    _raw_queue_unlock(queue)
    return depth


@c_abi_export("py_virtual_thread_carrier_failure_count")
def py_virtual_thread_carrier_failure_count() -> int:
    return _counter(global_addr("pcc_vthread_carrier_failures_py"))


@c_abi_export("py_virtual_thread_run_once")
def py_virtual_thread_run_once() -> int:
    py_virtual_thread_poll_timers()
    py_virtual_thread_poll_io(0)
    return _run_ready_step()


def _run_ready_step() -> int:
    # One ready virtual thread, with no timer or fd poll of its own.  The
    # caller owns how often the schedule is observed; ``run_once`` keeps the
    # published per-step polling, while the idle driver polls once per batch.
    ready = py_virtual_thread_poll_ready()
    if ptr_is_null(ready):
        return 0
    # This frame and _resume_generator_owned keep the thread and its
    # continuation as raw pointers after the resume returns; the one
    # collector never moves either, so no address lease is needed.
    continuation_slot = ptr_add(ready, 16)
    result = _run_ready_thread(ready, pcc_gc_load_ptr(ready, continuation_slot))
    if result == 2:
        # This step finished the task, and its resume no longer borrows the
        # continuation. Drop captures here, outside scheduler locks, instead
        # of retaining them until a later batch retires the task handles.
        pcc_gc_store_ptr(ready, continuation_slot, null())
        result = 1
    py_decref(ready)
    return result


def _run_ready_thread(ready, continuation) -> int:
    """Run one ready thread; the caller holds and releases ``ready``.

    Until the final _step_finished this carrier owns the thread (offset 40
    is 2): no wakeup queues it, so no other carrier runs it. Everything the
    step decides about the thread -- a failure, completing a body that
    returned without parking -- happens before that call. Read after it,
    the thread's RUNNING state may be another carrier's run, and completing
    it then ended a live thread with None.
    """
    result: int = 1
    continuation_kind: int = 0
    if ptr_is_null(continuation) == 0 and is_tagged_int(continuation) == 0:
        continuation_kind = load_i32(continuation, 8)
    if continuation_kind == PY_TYPE_CONTINUATION or continuation_kind == PY_TYPE_GEN:
        resume = null()
        if continuation_kind == PY_TYPE_CONTINUATION:
            resume = py_continuation_resume_pc(continuation)
        if continuation_kind == PY_TYPE_GEN or ptr_is_null(resume) == 0:
            saved = global_load_ptr("pcc_current_virtual_thread_py")
            global_store_ptr("pcc_current_virtual_thread_py", ready)
            # A scheduled task is a distinct execution context even on this
            # carrier. Inherit no caller handled state; generated resumes
            # reinstall only their own live handler scopes from frame roots.
            saved_handled = py_handled_context_swap(null())
            rc = 0
            if continuation_kind == PY_TYPE_GEN:
                # Match the owned reference previously returned by slot zero.
                py_incref(continuation)
                rc = _resume_generator_owned(ready, continuation)
            elif py_continuation_resume_abi(continuation) == 1:
                rc = call_i64_ptr2(resume, ready, continuation)
            else:
                call_void_ptr0(resume)
            py_handled_context_retire()
            py_handled_context_swap(saved_handled)
            global_store_ptr("pcc_current_virtual_thread_py", saved)
            failure = py_current_exception()
            if ptr_is_null(failure) == 0:
                if py_virtual_thread_fail(ready, failure) == 0:
                    py_clear_exception()
                else:
                    result = -1
            elif rc != 0:
                result = -1
    if result == 1:
        state = atomic_load_i64(ready, 32, "acquire")
        if state == 2:
            if py_virtual_thread_complete(ready, global_load_ptr("py_None")) != 0:
                result = -1
            else:
                result = 2
        elif state == 4:
            result = 2
    # Private result 2 means terminal in this owned step. Do not infer this
    # after _step_finished: another carrier may already be resuming the task.
    # _run_ready_step releases its continuation lease before dropping captures
    # and maps this result back to the public one-step result of 1.
    if _step_finished(ready) != 0:
        return -1
    return result


@c_abi_export("py_virtual_thread_run_until_idle")
def py_virtual_thread_run_until_idle(max_steps: int) -> int:
    if max_steps <= 0:
        return 0
    ran = 0
    steps = 0
    while steps < max_steps:
        # Observe timers and fds once per batch, then drain the threads that
        # were already ready at that observation.  Polling per resumed thread
        # cost three scheduler lock round-trips and a clock read each, which a
        # ready-only workload never amortized; a C=100 profile put this
        # function at 44% of self samples.  The batch is the count sampled
        # before the drain, so a thread re-queued while draining waits for the
        # next observation and cannot starve the timers.
        py_virtual_thread_poll_timers()
        py_virtual_thread_poll_io(0)
        batch = py_virtual_thread_ready_count()
        if batch <= 0:
            # Park the carrier in the existing kqueue/epoll owner when only
            # fd-blocked sequential work remains.  This is not a sleep scan:
            # the waitset owns the interrupt wake and the earliest deadline.
            if py_virtual_thread_io_wait_count() <= 0:
                break
            if py_virtual_thread_poll_io(-1) < 0:
                return -1
            continue
        while batch > 0 and steps < max_steps:
            step = _run_ready_step()
            if step < 0:
                return -1
            if step == 0:
                break
            ran = ran + step
            steps = steps + 1
            batch = batch - 1
    return ran


def _carrier_pool_claim(run) -> int:
    maximum = atomic_load_i64(run, 0, "acquire")
    claimed = atomic_load_i64(run, 8, "acquire")
    while claimed < maximum:
        observed = atomic_cas_i64(
            run, 8, claimed, claimed + 1, "acq_rel", "acquire"
        )
        if observed == claimed:
            return 1
        claimed = observed
    return 0


@c_abi_export("pcc_vthread_carrier_pool_worker_py")
def _carrier_pool_worker(worker):
    run = load_ptr(worker, 0)
    carrier_index = load_i64(worker, 8)
    saved_carrier = load_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"), 0
    )
    store_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"),
        0,
        carrier_index,
    )
    _counter_add(global_addr("pcc_vthread_carrier_count_py"), 1)
    _counter_add(ptr_add(run, 40), 1)
    while atomic_load_i64(run, 48, "acquire") == 0:
        pcc_thread_safepoint()
    while _carrier_pool_claim(run) != 0:
        step = py_virtual_thread_run_once()
        if step < 0:
            _counter_add(ptr_add(run, 24), 1)
            _counter_add(global_addr("pcc_vthread_carrier_failures_py"), 1)
            break
        if step == 0:
            break
        _counter_add(ptr_add(run, 16), step)
    _counter_add(global_addr("pcc_vthread_carrier_count_py"), -1)
    store_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"),
        0,
        saved_carrier,
    )
    return null()


@c_abi_export("py_virtual_thread_run_carrier_pool")
def py_virtual_thread_run_carrier_pool(carrier_count: int, max_steps: int) -> int:
    if max_steps <= 0:
        return 0
    if carrier_count <= 1 or pcc_threads_enabled() == 0:
        return py_virtual_thread_run_until_idle(max_steps)
    if carrier_count > 64:
        carrier_count = 64
    handles = calloc(carrier_count, 8)
    workers = calloc(carrier_count, 16)
    run = calloc(1, 56)
    if ptr_is_null(handles) or ptr_is_null(workers) or ptr_is_null(run):
        free(run)
        free(workers)
        free(handles)
        return -1
    store_i64(run, 0, max_steps)
    store_i64(run, 32, carrier_count)

    if _scheduler_lock() != 0:
        free(run)
        free(workers)
        free(handles)
        return -1
    if (
        _counter(global_addr("pcc_vthread_persistent_pool_running_py")) != 0
        or _counter(global_addr("pcc_vthread_bounded_pool_running_py")) != 0
        or _counter(
            global_addr("pcc_vthread_persistent_cleanup_active_py")
        ) != 0
    ):
        _scheduler_unlock()
        free(run)
        free(workers)
        free(handles)
        return -1
    _counter_set(global_addr("pcc_vthread_bounded_pool_running_py"), 1)
    opened = _carrier_queues_open(carrier_count)
    _scheduler_unlock()
    if opened != 0:
        _counter_set(global_addr("pcc_vthread_bounded_pool_running_py"), 0)
        free(run)
        free(workers)
        free(handles)
        return -1

    started = 0
    index = 0
    while index < carrier_count:
        worker = ptr_add(workers, index * 16)
        store_ptr(worker, 0, run)
        store_i64(worker, 8, index)
        if pcc_thread_start(
            ptr_add(handles, index * 8),
            function_addr("pcc_vthread_carrier_pool_worker_py"),
            worker,
        ) != 0:
            _counter_add(ptr_add(run, 24), 1)
            _counter_add(global_addr("pcc_vthread_carrier_failures_py"), 1)
            break
        started = started + 1
        index = index + 1

    # Release the start barrier only after all possible carriers have been
    # created, so one early carrier cannot drain the bounded run by itself.
    atomic_store_i64(run, 32, started, "release")
    while atomic_load_i64(run, 40, "acquire") < started:
        pcc_thread_safepoint()
    atomic_store_i64(run, 48, 1, "release")
    index = 0
    while index < started:
        if pcc_thread_join(load_ptr(handles, index * 8), null()) != 0:
            _counter_add(ptr_add(run, 24), 1)
            _counter_add(global_addr("pcc_vthread_carrier_failures_py"), 1)
        index = index + 1

    if _scheduler_lock() == 0:
        _carrier_queues_close()
        _counter_set(global_addr("pcc_vthread_bounded_pool_running_py"), 0)
        _scheduler_unlock()
    else:
        _counter_set(global_addr("pcc_vthread_bounded_pool_running_py"), 0)
    failures = atomic_load_i64(run, 24, "acquire")
    ran = atomic_load_i64(run, 16, "acquire")
    free(run)
    free(workers)
    free(handles)
    if started == 0 or failures != 0:
        return -1
    return ran


def _carrier_wait_locked() -> None:
    sleepers = global_addr("pcc_vthread_sleepers_py")
    atomic_rmw_i64("add", sleepers, 0, 1, "seq_cst")
    atomic_fence("seq_cst")
    if (_counter(global_addr("pcc_vthread_persistent_pool_stop_py")) == 0
            and _counter(global_addr("pcc_vthread_ready_count_py")) == 0):
        pcc_cond_timedwait_ms(_scheduler_cond(), _scheduler_mutex(), 1)
        _counter_set(global_addr("pcc_vthread_carrier_waking_py"), 0)
        atomic_fence("seq_cst")
        if _counter(global_addr("pcc_vthread_ready_count_py")) > 1:
            _scheduler_signal()
    atomic_rmw_i64("add", sleepers, 0, -1, "seq_cst")


@c_abi_export("pcc_vthread_persistent_carrier_worker_py")
def _persistent_carrier_worker(arg):
    carrier_index = load_i64(arg, 0)
    saved_carrier = load_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"), 0
    )
    store_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"),
        0,
        carrier_index,
    )
    _counter_add(global_addr("pcc_vthread_carrier_count_py"), 1)
    # Observe timers and IO once per bounded ready batch, as the idle driver
    # already does. Stop remains checked before every step; a capped batch
    # also bounds how long newly ready IO/timers wait under a full ready queue.
    ready_batch_limit: int = 64
    ready_steps_remaining: int = 0
    registration_epoch: int = 0
    io_batch_ms: int = -1
    while (
        _counter(global_addr("pcc_vthread_persistent_pool_stop_py")) == 0
    ):
        # A new wait interrupts even a compute batch. An unchanged listener
        # must not force a kernel poll between a child and its joining parent.
        # Bound existing waits by both the I/O step budget and the clock tick.
        epoch = _counter(global_addr("pcc_vthread_io_registration_epoch_py"))
        if ready_steps_remaining > 0:
            if epoch != registration_epoch or (io_batch_ms >= 0 and _now_ms() != io_batch_ms):
                ready_steps_remaining = 0
        if ready_steps_remaining <= 0:
            # Keep the pre-poll epoch. A registration during a split wait
            # might not be in its result and must trigger the next poll.
            registration_epoch = epoch
            io_batch_ms = -1
            if _counter(global_addr("pcc_vthread_io_count_py")) > 0:
                io_batch_ms = _now_ms()
            py_virtual_thread_poll_timers()
            polled = py_virtual_thread_poll_io(0)
            ready_steps_remaining = py_virtual_thread_ready_count()
            batch_limit = ready_batch_limit
            # Readiness needs both prompt polling and prompt dispatch. Keep
            # compute-only batches intact, but do not make pending socket I/O
            # wait through 64 application continuations before observing it.
            if (
                atomic_load_i64(global_addr("pcc_vthread_io_count_py"), 0, "acquire") > 0
                or atomic_load_i64(global_addr("pcc_vthread_io_ready_pending_py"), 0, "acquire") != 0
            ):
                batch_limit = 8
            if polled < 0:
                batch_limit = 1
            if ready_steps_remaining > batch_limit:
                ready_steps_remaining = batch_limit
        step = _run_ready_step()
        ready_steps_remaining = ready_steps_remaining - 1
        if step < 0:
            _counter_add(
                global_addr("pcc_vthread_persistent_pool_failures_py"), 1
            )
            _counter_add(global_addr("pcc_vthread_carrier_failures_py"), 1)
            break
        if step == 0:
            ready_steps_remaining = 0
        if step == 0 and _scheduler_lock() == 0:
            _carrier_wait_locked()
            _scheduler_unlock()
            pcc_thread_safepoint()
    _counter_add(global_addr("pcc_vthread_carrier_count_py"), -1)
    store_i32(
        global_addr("pcc_current_virtual_thread_carrier_py"),
        0,
        saved_carrier,
    )
    return null()


@c_abi_export("py_virtual_thread_carrier_pool_start")
def py_virtual_thread_carrier_pool_start(carrier_count: int) -> int:
    return _carrier_pool_open(carrier_count, 0)


@c_abi_export("py_virtual_thread_carrier_pool_claim")
def py_virtual_thread_carrier_pool_claim(carrier_count: int) -> int:
    """Have a persistent pool run while the caller waits outside every carrier.

    The carrier count when this call started the pool, which the caller then
    ends with carrier_pool_release; 0 when one was already running; -1 when
    none can start now, because a bounded run is active.
    """
    return _carrier_pool_open(carrier_count, 1)


@c_abi_export("py_virtual_thread_carrier_pool_release")
def py_virtual_thread_carrier_pool_release() -> int:
    """Stop a claimed pool, unless carrier_pool_start took it over meanwhile."""
    if atomic_cas_i64(
        global_addr("pcc_vthread_persistent_pool_claimed_py"), 0, 1, 0, "acq_rel", "acquire"
    ) != 1:
        return 0
    return py_virtual_thread_carrier_pool_stop()


def _carrier_pool_open(carrier_count: int, claimed: int) -> int:
    if carrier_count <= 0 or pcc_threads_enabled() == 0:
        return 0
    if carrier_count > 64:
        carrier_count = 64
    handles = calloc(carrier_count, 8)
    args = calloc(carrier_count, 8)
    if ptr_is_null(handles) or ptr_is_null(args):
        free(args)
        free(handles)
        return -1
    if _scheduler_lock() != 0:
        free(args)
        free(handles)
        return -1
    if _counter(global_addr("pcc_vthread_persistent_pool_running_py")) != 0:
        existing = _counter(
            global_addr("pcc_vthread_persistent_carrier_count_py")
        )
        if claimed == 0:
            _counter_set(global_addr("pcc_vthread_persistent_pool_claimed_py"), 0)
        _scheduler_unlock()
        free(args)
        free(handles)
        return 0 if claimed != 0 else existing
    if _counter(global_addr("pcc_vthread_bounded_pool_running_py")) != 0:
        _scheduler_unlock()
        free(args)
        free(handles)
        return -1
    if (
        _counter(global_addr("pcc_vthread_persistent_cleanup_active_py"))
        != 0
    ):
        _scheduler_unlock()
        free(args)
        free(handles)
        return -1
    _counter_set(
        global_addr("pcc_vthread_persistent_cleanup_active_py"), 1
    )
    if _waitset_init() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        _scheduler_unlock()
        free(args)
        free(handles)
        return -1
    if _carrier_queues_open(carrier_count) != 0:
        _waitset_dispose_locked()
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        _scheduler_unlock()
        free(args)
        free(handles)
        return -1
    global_store_ptr("pcc_vthread_persistent_handles_py", handles)
    global_store_ptr("pcc_vthread_persistent_args_py", args)
    _counter_set(global_addr("pcc_vthread_persistent_pool_stop_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_failures_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_carrier_count_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_joined_count_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_claimed_py"), claimed)
    _counter_set(global_addr("pcc_vthread_persistent_pool_running_py"), 1)
    _scheduler_unlock()

    started = 0
    index = 0
    while index < carrier_count:
        arg = ptr_add(args, index * 8)
        store_i64(arg, 0, index)
        if pcc_thread_start(
            ptr_add(handles, index * 8),
            function_addr("pcc_vthread_persistent_carrier_worker_py"),
            arg,
        ) != 0:
            _counter_add(global_addr("pcc_vthread_carrier_failures_py"), 1)
            break
        started = started + 1
        _counter_set(
            global_addr("pcc_vthread_persistent_carrier_count_py"), started
        )
        index = index + 1
    if started == carrier_count:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return started

    _counter_set(global_addr("pcc_vthread_persistent_pool_stop_py"), 1)
    if _scheduler_lock() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    interrupt_result = _io_interrupt_locked()
    pcc_cond_broadcast(_scheduler_cond())
    _scheduler_unlock()
    if interrupt_result != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    index = 0
    join_failed = 0
    while index < started:
        if pcc_thread_join(load_ptr(handles, index * 8), null()) == 0:
            store_ptr(handles, index * 8, null())
            _counter_add(
                global_addr("pcc_vthread_persistent_joined_count_py"), 1
            )
        else:
            _counter_add(global_addr("pcc_vthread_carrier_failures_py"), 1)
            join_failed = 1
        index = index + 1
    if join_failed != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    if _scheduler_lock() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    if _waitset_dispose_locked() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        _scheduler_unlock()
        return -1
    _carrier_queues_close()
    global_store_ptr("pcc_vthread_persistent_handles_py", null())
    global_store_ptr("pcc_vthread_persistent_args_py", null())
    _counter_set(global_addr("pcc_vthread_persistent_carrier_count_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_running_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_stop_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_failures_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_joined_count_py"), 0)
    _counter_set(
        global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
    )
    _scheduler_unlock()
    free(args)
    free(handles)
    return -1


@c_abi_export("py_virtual_thread_carrier_pool_stop")
def py_virtual_thread_carrier_pool_stop() -> int:
    if _counter(global_addr("pcc_vthread_persistent_pool_running_py")) == 0:
        return 0
    cleanup_observed = atomic_cas_i64(
        global_addr("pcc_vthread_persistent_cleanup_active_py"),
        0,
        0,
        1,
        "acq_rel",
        "acquire",
    )
    if cleanup_observed != 0:
        return -1
    _counter_set(global_addr("pcc_vthread_persistent_pool_stop_py"), 1)
    if _scheduler_lock() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    interrupt_result = _io_interrupt_locked()
    pcc_cond_broadcast(_scheduler_cond())
    _scheduler_unlock()
    if interrupt_result != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    handles = global_load_ptr("pcc_vthread_persistent_handles_py")
    args = global_load_ptr("pcc_vthread_persistent_args_py")
    count = _counter(
        global_addr("pcc_vthread_persistent_carrier_count_py")
    )
    joined = 0
    join_failed = 0
    index = 0
    while index < count:
        if ptr_is_null(handles) == 0:
            handle = load_ptr(handles, index * 8)
            if ptr_is_null(handle) == 0:
                if pcc_thread_join(handle, null()) == 0:
                    store_ptr(handles, index * 8, null())
                    joined = joined + 1
                else:
                    _counter_add(
                        global_addr("pcc_vthread_carrier_failures_py"), 1
                    )
                    join_failed = 1
        index = index + 1
    _counter_add(
        global_addr("pcc_vthread_persistent_joined_count_py"), joined
    )
    if join_failed != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    if _scheduler_lock() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        return -1
    if _waitset_dispose_locked() != 0:
        _counter_set(
            global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
        )
        _scheduler_unlock()
        return -1
    _carrier_queues_close()
    joined_total = _counter(
        global_addr("pcc_vthread_persistent_joined_count_py")
    )
    pool_failures = _counter(
        global_addr("pcc_vthread_persistent_pool_failures_py")
    )
    global_store_ptr("pcc_vthread_persistent_handles_py", null())
    global_store_ptr("pcc_vthread_persistent_args_py", null())
    _counter_set(global_addr("pcc_vthread_persistent_carrier_count_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_running_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_stop_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_pool_failures_py"), 0)
    _counter_set(global_addr("pcc_vthread_persistent_joined_count_py"), 0)
    _counter_set(
        global_addr("pcc_vthread_persistent_cleanup_active_py"), 0
    )
    _scheduler_unlock()
    free(args)
    free(handles)
    if pool_failures != 0:
        return -1
    return joined_total


@c_abi_export("py_virtual_thread_current_identity")
def py_virtual_thread_current_identity() -> int:
    """The running virtual thread's nonzero identity, 0 outside one.

    Lock ownership names a virtual thread by it: its carrier's OS thread is
    shared with other virtual threads and can change between parks, and a
    moving collector changes the object's address. Reads no reference.
    """
    current = global_load_ptr("pcc_current_virtual_thread_py")
    if ptr_is_null(current):
        return 0
    return load_i64(current, PYVIRTUALTHREADOBJECT_IDENTITY_OFFSET)


@c_abi_export("py_virtual_thread_current")
def py_virtual_thread_current():
    current = global_load_ptr("pcc_current_virtual_thread_py")
    if ptr_is_null(current):
        current = global_load_ptr("py_None")
    py_incref(current)
    return current


@c_abi_export("py_virtual_thread_cancel_requested")
def py_virtual_thread_cancel_requested(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    # One word written under the scheduler lock. A request racing this read
    # is seen at the next check either way, and acting on it takes the lock.
    return atomic_load_i64(vthread, 128, "acquire")


# What will run a cancelled task again: at most one of its channel wait, its
# join node or a freshly reserved ready node.
_CANCEL_WAKE_CHANNEL = 0
_CANCEL_WAKE_JOIN = 8
_CANCEL_WAKE_READY = 16
_CANCEL_WAKE_BYTES = 24


def _cancel_wake_reserve_locked(vthread, wake) -> int:
    """Detach the task's channel or join wait, or reserve a ready node for it.

    Leaves all three NULL for a task that is running or already queued. -1
    means nothing was detached and no memory was available.
    """
    store_ptr(wake, _CANCEL_WAKE_CHANNEL, null())
    store_ptr(wake, _CANCEL_WAKE_JOIN, null())
    store_ptr(wake, _CANCEL_WAKE_READY, null())
    state = atomic_load_i64(vthread, 32, "acquire")
    if state == 3:
        wait_kind = load_i64(vthread, 120)
        if (
            wait_kind == PCC_VTHREAD_WAIT_CHANNEL_SEND
            or wait_kind == PCC_VTHREAD_WAIT_CHANNEL_RECV
            or wait_kind == PCC_VTHREAD_WAIT_CHANNEL_SELECT2
        ):
            channel_group = _channel_detach_wait_locked(vthread)
            if ptr_is_null(channel_group):
                return -1
            store_ptr(wake, _CANCEL_WAKE_CHANNEL, channel_group)
            return 0
        if ptr_is_null(load_ptr(vthread, 104)) == 0:
            join_node = _join_unlink_waiter(vthread)
            if ptr_is_null(join_node):
                return -1
            store_ptr(wake, _CANCEL_WAKE_JOIN, join_node)
            return 0
    if (
        state == 0
        or state == 3
        or (state == 1 and atomic_load_i64(vthread, 40, "acquire") == 0)
    ):
        # Reserve both allocation and scheduler-root ownership before removing
        # a timer/IO registration. Once those roots are retired there is no
        # future event that could recover an OOM-lost wakeup.
        ready_node = _ready_reserve(vthread)
        if ptr_is_null(ready_node):
            return -1
        store_ptr(wake, _CANCEL_WAKE_READY, ready_node)
    return 0


def _cancel_wake_commit_locked(vthread, wake) -> None:
    """Queue the task through the node ``_cancel_wake_reserve_locked`` kept."""
    channel_group = load_ptr(wake, _CANCEL_WAKE_CHANNEL)
    join_node = load_ptr(wake, _CANCEL_WAKE_JOIN)
    ready_node = load_ptr(wake, _CANCEL_WAKE_READY)
    if ptr_is_null(channel_group) == 0:
        _ready_commit(vthread, channel_group)
        _effect(6, 4, 0, atomic_load_i64(vthread, 32, "acquire"))
    elif ptr_is_null(join_node) == 0:
        # Join and ready nodes share their rooted prefix. Hand the existing
        # node directly to the ready queue without allocation or root churn.
        _ready_commit(vthread, join_node)
        _effect(6, 1, 0, atomic_load_i64(vthread, 32, "acquire"))
    elif ptr_is_null(ready_node) == 0:
        _timer_cancel(vthread)
        _io_cancel(vthread)
        # A waitset refresh can fail after _io_cancel has already retired this
        # task's node/root. The cancellation and ready handoff are still
        # committed: a stale aggregate kernel registration has no live task
        # node and a later refresh will remove it.
        _ready_commit(vthread, ready_node)
        _effect(6, 0, 0, atomic_load_i64(vthread, 32, "acquire"))


# Offset 128 is the cancellation word: 0 none, 1 requested, 2 requested behind
# a committed channel result, 3 completion claimed first, 4 delivered. In 4
# the task runs its cleanup, which may wait like any other code; it no longer
# accepts a request and ends cancelled unless the cleanup raises.
_CANCEL_DELIVERED = 4


def _cancel_deliver(vthread) -> int:
    """Move a running task from requested to delivered, clear of old waits."""
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") != 2 or load_i64(vthread, 128) != 1:
        _scheduler_unlock()
        return -1
    if _channel_terminal_cleanup_locked(vthread) < 0:
        _scheduler_unlock()
        return -1
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 112), null())
    _channel_task_clear(vthread, 1)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_i64(vthread, 120, 0)
    atomic_store_i64(vthread, 128, _CANCEL_DELIVERED, "release")
    _scheduler_unlock()
    return 0


def _cancel_requeue(vthread) -> int:
    """Run a task again whose cancellation arrived while it was suspending.

    The request found the task running and left waking it to this carrier,
    which still owns the step. The next resume delivers the cancellation.
    """
    if _scheduler_lock() != 0:
        return -1
    state = atomic_load_i64(vthread, 32, "acquire")
    if state != 3:
        # A wakeup queued it meanwhile, or it only yielded.
        _scheduler_unlock()
        return py_virtual_thread_unpark(vthread) if state == 2 else 0
    wake = stack_alloc(_CANCEL_WAKE_BYTES)
    result = _cancel_wake_reserve_locked(vthread, wake)
    if result == 0:
        _cancel_wake_commit_locked(vthread, wake)
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_cancel")
def py_virtual_thread_cancel(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if _scheduler_lock() != 0:
        return -1
    state = atomic_load_i64(vthread, 32, "acquire")
    if state == 4 or load_i64(vthread, 128) != 0:
        _scheduler_unlock()
        return 0
    if (
        state == 1
        and load_i64(vthread, 120) == 0
        and load_i64(vthread, 176) >= 0
    ):
        # A channel winner has already transferred its single rooted group to
        # the ready queue, or left the queueing to the carrier that is still
        # leaving the task (_step_finished). Preserve that committed result
        # for one resume; the result accessor promotes this deferred request
        # to an ordinary cooperative cancellation immediately after consuming
        # the value.
        store_i64(vthread, 128, 2)
        _scheduler_unlock()
        return 1

    wake = stack_alloc(_CANCEL_WAKE_BYTES)
    if _cancel_wake_reserve_locked(vthread, wake) != 0:
        _scheduler_unlock()
        return -1

    # A running thread can claim completion (3) without this lock, after the
    # checks above; it then finishes with its result, as if first.
    if atomic_cas_i64(vthread, 128, 0, 1, "acq_rel", "acquire") != 0:
        ready_node = load_ptr(wake, _CANCEL_WAKE_READY)
        if ptr_is_null(ready_node) == 0:
            _ready_release(ready_node)
        _scheduler_unlock()
        return 0
    _cancel_wake_commit_locked(vthread, wake)
    _scheduler_unlock()
    return 1


def _cancel_publish_locked(vthread) -> int:
    pcc_gc_store_ptr(
        vthread,
        ptr_add(vthread, 24),
        global_load_ptr("py_None"),
    )
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 72), null())
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 112), null())
    _channel_task_clear(vthread, 1)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_ptr(vthread, 104, null())
    store_i64(vthread, 80, 3)
    atomic_store_i64(vthread, 32, 4, "release")
    atomic_store_i64(vthread, 40, 0, "release")
    store_i64(vthread, 120, 0)
    store_i64(vthread, 128, 0)
    if _join_wake_all(vthread) != 0:
        return -1
    _effect(16, 0, 0, 4)
    return 0


@c_abi_export("py_virtual_thread_cancel_complete")
def py_virtual_thread_cancel_complete(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        already_cancelled = load_i64(vthread, 80) == 3
        _scheduler_unlock()
        if already_cancelled:
            return 0
        return -1

    if _channel_terminal_cleanup_locked(vthread) < 0:
        _scheduler_unlock()
        return -1
    join_node = null()
    if ptr_is_null(load_ptr(vthread, 104)) == 0:
        join_node = _join_unlink_waiter(vthread)
        if ptr_is_null(join_node):
            _scheduler_unlock()
            return -1
    if ptr_is_null(join_node) == 0:
        _join_release(join_node)
    _timer_cancel(vthread)
    _io_cancel(vthread)
    result = _cancel_publish_locked(vthread)
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_resume_generator")
def py_virtual_thread_resume_generator(vthread, continuation) -> int:
    generator = py_continuation_get_slot(continuation, 0)
    return _resume_generator_owned(vthread, generator)


def _resume_generator_owned(vthread, generator) -> int:
    """Consume one owned generator reference through the common task protocol."""
    if ptr_is_null(generator):
        return -1
    cancel_pending = py_virtual_thread_cancel_requested(vthread)
    if cancel_pending < 0:
        py_decref(generator)
        return -1
    if cancel_pending == 1:
        generator_state = py_gen_state(generator)
        if generator_state < 0:
            py_decref(generator)
            return -1
        if generator_state == 0:
            # Closing an unstarted generator must not enter its body; marking
            # it done directly preserves Python's no-finally-before-entry rule.
            py_gen_set_done(generator)
            result = py_virtual_thread_cancel_complete(vthread)
            py_decref(generator)
            return result
        if _cancel_deliver(vthread) != 0:
            py_decref(generator)
            return -1
    returned = stack_alloc(8)
    store_i64(returned, 0, 0)
    if cancel_pending == 1:
        yielded = py_gen_unwind(generator)
    else:
        yielded = py_gen_next_direct(generator, returned)
    if ptr_is_null(yielded) == 0 and load_i64(returned, 0) != 0:
        # The generator returned: its value arrives as a new reference
        # instead of a StopIteration to construct, match and clear.
        result = py_virtual_thread_complete(vthread, yielded)
        py_decref(yielded)
        py_decref(generator)
        return result
    if ptr_is_null(yielded) == 0:
        py_decref(yielded)
        result = 0
        state = py_virtual_thread_state(vthread)
        cancel_pending = py_virtual_thread_cancel_requested(vthread)
        if state < 0 or cancel_pending < 0:
            py_decref(generator)
            return -1
        if cancel_pending == 1:
            # The request raced with this generator's transition from RUNNING
            # into a park. Queue the task again: its next resume unwinds it.
            if _cancel_requeue(vthread) == 0:
                py_decref(generator)
                return 0
            # No memory for the wakeup. This carrier still owns the step, so
            # finish the cleanup here; it cannot wait. cancel_complete/fail
            # retires the registration afterwards.
            closed = py_gen_close(generator)
            if ptr_is_null(closed):
                py_decref(generator)
                return -1
            py_decref(closed)
            result = py_virtual_thread_cancel_complete(vthread)
            py_decref(generator)
            return result
        if state == 2:
            result = py_virtual_thread_unpark(vthread)
        py_decref(generator)
        return result
    current = py_current_exception()
    if py_virtual_thread_cancel_requested(vthread) == _CANCEL_DELIVERED:
        # The cleanup is over. Its own error stays pending for the caller to
        # publish as RAISED.
        result = -1
        if py_exc_matches(current, py_exc_builtin_class(55)) != 0:
            py_clear_exception()
            result = py_virtual_thread_cancel_complete(vthread)
        py_decref(generator)
        return result
    if py_exc_matches(current, py_exc_builtin_class(8)) != 0:
        value = py_exc_get_message(current)
        if ptr_is_null(value):
            value = global_load_ptr("py_None")
        py_incref(value)
        py_clear_exception()
        result = py_virtual_thread_complete(vthread, value)
        py_decref(value)
        py_decref(generator)
        return result
    py_decref(generator)
    return -1


@c_abi_export("py_virtual_thread_join_ready")
def py_virtual_thread_join_ready(waiter, target) -> int:
    """Can this running task consume a returned value without a wait edge?

    Only the carrier running the waiter can initiate a join. Its previous
    wait must already be detached. FINISHED publishes an immutable outcome
    and payload, so a successful probe stays valid while the caller owns
    the target. A miss leaves validation, cancellation and errors to join.
    """
    if ptr_is_null(target) or is_tagged_int(target) or load_i32(target, 8) != PY_TYPE_VIRTUAL_THREAD:
        return 0
    if atomic_load_i64(target, 32, "acquire") != 4 or load_i64(target, 80) != 1:
        return 0
    if ptr_is_null(waiter) or ptr_eq(global_load_ptr("pcc_current_virtual_thread_py"), waiter) == 0:
        return 0
    if (atomic_load_i64(waiter, 32, "acquire") != 2
            or atomic_load_i64(waiter, 40, "acquire") != 2
            or load_i64(waiter, 120) != 0
            or ptr_is_null(load_ptr(waiter, 104)) == 0
            or ptr_is_null(pcc_gc_load_ptr(waiter, ptr_add(waiter, 112))) == 0):
        return 0
    return 1


@c_abi_export("py_virtual_thread_join")
def py_virtual_thread_join(vthread, target) -> int:
    waiter = _checked(vthread)
    joined = _checked(target)
    if ptr_is_null(waiter) or ptr_is_null(joined) or ptr_eq(waiter, joined):
        return -1
    current = global_load_ptr("pcc_current_virtual_thread_py")
    if ptr_is_null(current):
        return -1
    resolved = current
    if ptr_is_null(resolved) == 0:
        current = resolved
    if ptr_eq(current, waiter) == 0:
        return -1
    if _scheduler_lock() != 0:
        return -1
    if (
        atomic_load_i64(waiter, 32, "acquire") != 2
        or ptr_is_null(load_ptr(waiter, 104)) == 0
        or ptr_is_null(pcc_gc_load_ptr(waiter, ptr_add(waiter, 112))) == 0
    ):
        _scheduler_unlock()
        return -1
    pcc_gc_store_ptr(waiter, ptr_add(waiter, 112), joined)
    if atomic_load_i64(joined, 32, "acquire") == 4:
        store_i64(waiter, 120, 0)
        _scheduler_unlock()
        return 1
    if _join_enqueue(joined, waiter) != 0:
        pcc_gc_store_ptr(waiter, ptr_add(waiter, 112), null())
        _scheduler_unlock()
        return -1
    # complete() may finish ``joined`` without this lock: it publishes
    # FINISHED and then reads the waiter list, each behind a full fence.
    # Behind ours, reread the state: if it finished meanwhile, it may not
    # have seen this waiter, so leave the list and report it done.
    atomic_fence("seq_cst")
    if atomic_load_i64(joined, 32, "acquire") == 4:
        node = _join_unlink_waiter(waiter)
        if ptr_is_null(node) == 0:
            _join_release(node)
        pcc_gc_store_ptr(waiter, ptr_add(waiter, 112), joined)
        atomic_store_i64(waiter, 32, 2, "release")
        store_i64(waiter, 120, 0)
        _scheduler_unlock()
        return 1
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_join_result")
def py_virtual_thread_join_result(vthread):
    waiter = _checked(vthread)
    if ptr_is_null(waiter):
        return null()
    if _scheduler_lock() != 0:
        return null()
    target = pcc_gc_load_ptr(waiter, ptr_add(waiter, 112))
    if (
        ptr_is_null(target)
        or is_tagged_int(target)
        or load_i32(target, 8) != PY_TYPE_VIRTUAL_THREAD
    ):
        _scheduler_unlock()
        exception = py_exc_new(7, cstr("join has no target"))
        py_raise(exception)
        py_decref(exception)
        return null()
    if atomic_load_i64(target, 32, "acquire") != 4:
        _scheduler_unlock()
        exception = py_exc_new(7, cstr("join target is not done"))
        py_raise(exception)
        py_decref(exception)
        return null()
    outcome = load_i64(target, 80)
    if outcome == 2:
        payload = pcc_gc_load_ptr(target, ptr_add(target, 72))
    else:
        payload = pcc_gc_load_ptr(target, ptr_add(target, 24))
    if ptr_is_null(payload):
        payload = global_load_ptr("py_None")
    py_incref(payload)
    pcc_gc_store_ptr(waiter, ptr_add(waiter, 112), null())
    store_ptr(waiter, 104, null())
    store_i64(waiter, 120, 0)
    _scheduler_unlock()
    if outcome == 1:
        return payload
    if outcome == 2:
        py_raise(payload)
        py_decref(payload)
        return null()
    py_decref(payload)
    if outcome == 3:
        exception = py_exc_new(7, cstr("virtual thread cancelled"))
    else:
        exception = py_exc_new(7, cstr("join target has no outcome"))
    py_raise(exception)
    py_decref(exception)
    return null()


@c_abi_export("py_virtual_thread_state")
def py_virtual_thread_state(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    # One word written under the scheduler lock (FINISHED with release).
    # Every transition a caller makes from it revalidates under the lock.
    return atomic_load_i64(vthread, 32, "acquire")


def _complete_running_unlocked(vthread, result) -> int:
    """Complete the thread this carrier runs without the scheduler lock.

    1 when done, 0 when the locked path must run, -1 on failure. Only the
    common case qualifies: running here (state 2, mark 2), no outcome yet,
    no wait, timer, IO or own join registration. Those fields change only
    under the lock and only while the thread waits, so this carrier owns
    them. Cancellation is the one concurrent writer: 3 at offset 128 claims
    completion against it, and a request already there keeps the locked
    path, which publishes it. Joiners link themselves under the lock and
    then reread the state; FINISHED is published before the waiter list is
    read, each behind a full fence, so one side always sees the other.
    """
    if (atomic_load_i64(vthread, 32, "acquire") != 2 or atomic_load_i64(vthread, 40, "acquire") != 2
            or load_i64(vthread, 80) != 0 or load_i64(vthread, 120) != 0
            or ptr_is_null(load_ptr(vthread, 56)) == 0
            or ptr_is_null(load_ptr(vthread, 64)) == 0
            or ptr_is_null(load_ptr(vthread, 104)) == 0):
        return 0
    if atomic_cas_i64(vthread, 128, 0, 3, "acq_rel", "acquire") != 0:
        return 0
    if ptr_is_null(result):
        result = global_load_ptr("py_None")
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 24), result)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 72), null())
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 112), null())
    _channel_task_clear(vthread, 1)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_i64(vthread, 80, 1)
    atomic_store_i64(vthread, 40, 0, "release")
    atomic_store_i64(vthread, 32, 4, "release")
    atomic_store_i64(vthread, 128, 0, "release")
    atomic_fence("seq_cst")
    if atomic_load_i64(vthread, 88, "acquire") != 0:
        if _scheduler_lock() != 0:
            return -1
        woke = _join_wake_all(vthread)
        _scheduler_unlock()
        if woke != 0:
            return -1
    _effect(14, 0, 0, 4)
    return 1


@c_abi_export("py_virtual_thread_complete")
def py_virtual_thread_complete(vthread, result) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    unlocked: int = _complete_running_unlocked(vthread, result)
    if unlocked > 0:
        return 0
    if unlocked < 0:
        return -1
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4 and load_i64(vthread, 80) != 0:
        already_returned = load_i64(vthread, 80) == 1
        _scheduler_unlock()
        if already_returned:
            return 0
        return -1
    if _channel_terminal_cleanup_locked(vthread) < 0:
        _scheduler_unlock()
        return -1
    join_node = null()
    if ptr_is_null(load_ptr(vthread, 104)) == 0:
        join_node = _join_unlink_waiter(vthread)
        if ptr_is_null(join_node):
            _scheduler_unlock()
            return -1
    if ptr_is_null(join_node) == 0:
        _join_release(join_node)
    if _timer_cancel(vthread) < 0 or _io_cancel(vthread) < 0:
        _scheduler_unlock()
        return -1
    if load_i64(vthread, 128) != 0:
        cancelled = _cancel_publish_locked(vthread)
        _scheduler_unlock()
        return cancelled
    if ptr_is_null(result):
        result = global_load_ptr("py_None")
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 24), result)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 72), null())
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 112), null())
    _channel_task_clear(vthread, 1)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_ptr(vthread, 104, null())
    store_i64(vthread, 80, 1)
    atomic_store_i64(vthread, 32, 4, "release")
    atomic_store_i64(vthread, 40, 0, "release")
    store_i64(vthread, 120, 0)
    store_i64(vthread, 128, 0)
    if _join_wake_all(vthread) != 0:
        _scheduler_unlock()
        return -1
    _effect(14, 0, 0, 4)
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_fail")
def py_virtual_thread_fail(vthread, exception) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread) or ptr_is_null(exception):
        return -1
    if _scheduler_lock() != 0:
        return -1
    outcome = load_i64(vthread, 80)
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        already_raised = outcome == 2
        _scheduler_unlock()
        if already_raised:
            return 0
        return -1
    if _channel_terminal_cleanup_locked(vthread) < 0:
        _scheduler_unlock()
        return -1
    join_node = null()
    if ptr_is_null(load_ptr(vthread, 104)) == 0:
        join_node = _join_unlink_waiter(vthread)
        if ptr_is_null(join_node):
            _scheduler_unlock()
            return -1
    if ptr_is_null(join_node) == 0:
        _join_release(join_node)
    if _timer_cancel(vthread) < 0 or _io_cancel(vthread) < 0:
        _scheduler_unlock()
        return -1
    pcc_gc_store_ptr(
        vthread,
        ptr_add(vthread, 24),
        global_load_ptr("py_None"),
    )
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 72), exception)
    pcc_gc_store_ptr(vthread, ptr_add(vthread, 112), null())
    _channel_task_clear(vthread, 1)
    store_i64(vthread, 176, -1)
    store_i64(vthread, 184, -1)
    store_ptr(vthread, 104, null())
    store_i64(vthread, 80, 2)
    atomic_store_i64(vthread, 32, 4, "release")
    atomic_store_i64(vthread, 40, 0, "release")
    store_i64(vthread, 120, 0)
    store_i64(vthread, 128, 0)
    if _join_wake_all(vthread) != 0:
        _scheduler_unlock()
        return -1
    _effect(15, 0, 0, 4)
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_result")
def py_virtual_thread_result(vthread):
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return null()
    # A finished thread's result, exception and outcome are final: every
    # completion stores them before it releases state 4, and nothing writes
    # them afterwards. Only an unfinished thread's read needs the lock.
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        finished = pcc_gc_load_ptr(vthread, ptr_add(vthread, 24))
        if ptr_is_null(finished):
            finished = global_load_ptr("py_None")
        py_incref(finished)
        return finished
    if _scheduler_lock() != 0:
        return null()
    result = pcc_gc_load_ptr(vthread, ptr_add(vthread, 24))
    if ptr_is_null(result):
        result = global_load_ptr("py_None")
    py_incref(result)
    _scheduler_unlock()
    return result


@c_abi_export("py_virtual_thread_exception")
def py_virtual_thread_exception(vthread):
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return null()
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        finished = pcc_gc_load_ptr(vthread, ptr_add(vthread, 72))
        if ptr_is_null(finished):
            finished = global_load_ptr("py_None")
        py_incref(finished)
        return finished
    if _scheduler_lock() != 0:
        return null()
    exception = pcc_gc_load_ptr(vthread, ptr_add(vthread, 72))
    if ptr_is_null(exception):
        exception = global_load_ptr("py_None")
    py_incref(exception)
    _scheduler_unlock()
    return exception


@c_abi_export("py_virtual_thread_outcome")
def py_virtual_thread_outcome(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        return load_i64(vthread, 80)
    if _scheduler_lock() != 0:
        return -1
    outcome = load_i64(vthread, 80)
    _scheduler_unlock()
    return outcome


def _pin_reason_hash(reason) -> int:
    if ptr_is_null(reason):
        return 1
    value = 5381
    index = 0
    while index < 63:
        byte = load_i8(reason, index)
        if byte == 0:
            break
        if byte < 0:
            byte = byte + 256
        value = ((value * 33) ^ byte) & 2147483647
        index = index + 1
    if value == 0:
        return 1
    return value


def _pin_reason_note(reason) -> None:
    reason_hash = _pin_reason_hash(reason)
    hashes = global_addr("pcc_vthread_pin_reason_hashes_py")
    events = global_addr("pcc_vthread_pin_reason_events_py")
    offset = 0
    while offset < 32:
        index = (reason_hash + offset) % 32
        existing = load_i64(hashes, index * 8)
        if existing == 0:
            store_i64(hashes, index * 8, reason_hash)
            store_i64(events, index * 8, 1)
            return
        if existing == reason_hash:
            store_i64(events, index * 8, load_i64(events, index * 8) + 1)
            return
        offset = offset + 1
    _counter_add(global_addr("pcc_vthread_pin_reason_dropped_py"), 1)


@c_abi_export("py_virtual_thread_pin_reason_event_count")
def py_virtual_thread_pin_reason_event_count(reason) -> int:
    reason_hash = _pin_reason_hash(reason)
    if _scheduler_lock() != 0:
        return -1
    hashes = global_addr("pcc_vthread_pin_reason_hashes_py")
    events = global_addr("pcc_vthread_pin_reason_events_py")
    offset = 0
    while offset < 32:
        index = (reason_hash + offset) % 32
        existing = load_i64(hashes, index * 8)
        if existing == 0:
            _scheduler_unlock()
            return 0
        if existing == reason_hash:
            count = load_i64(events, index * 8)
            _scheduler_unlock()
            return count
        offset = offset + 1
    _scheduler_unlock()
    return 0


@c_abi_export("py_virtual_thread_pin_reason_dropped_count")
def py_virtual_thread_pin_reason_dropped_count() -> int:
    return _counter(global_addr("pcc_vthread_pin_reason_dropped_py"))


@c_abi_export("py_virtual_thread_pin_enter")
def py_virtual_thread_pin_enter(vthread, reason) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread) or atomic_load_i64(vthread, 32, "acquire") == 4:
        return -1
    if _scheduler_lock() != 0:
        return -1
    if atomic_load_i64(vthread, 32, "acquire") == 4:
        _scheduler_unlock()
        return -1
    pinned = load_i64(vthread, 48)
    pinned = pinned + 1
    store_i64(vthread, 48, pinned)
    _counter_add(global_addr("pcc_vthread_pin_depth_py"), 1)
    _counter_add(global_addr("pcc_vthread_pin_events_py"), 1)
    _pin_reason_note(reason)
    _scheduler_unlock()
    return pinned


@c_abi_export("py_virtual_thread_pin_leave")
def py_virtual_thread_pin_leave(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if _scheduler_lock() != 0:
        return -1
    pinned = load_i64(vthread, 48)
    if pinned > 0:
        pinned = pinned - 1
        store_i64(vthread, 48, pinned)
        if _counter(global_addr("pcc_vthread_pin_depth_py")) > 0:
            _counter_add(global_addr("pcc_vthread_pin_depth_py"), -1)
    _scheduler_unlock()
    return pinned


@c_abi_export("py_virtual_thread_pin_count")
def py_virtual_thread_pin_count(vthread) -> int:
    vthread = _checked(vthread)
    if ptr_is_null(vthread):
        return -1
    if _scheduler_lock() != 0:
        return -1
    pinned = load_i64(vthread, 48)
    _scheduler_unlock()
    return pinned


@c_abi_export("py_virtual_thread_pinned_count")
def py_virtual_thread_pinned_count() -> int:
    return _counter(global_addr("pcc_vthread_pin_depth_py"))


@c_abi_export("py_virtual_thread_pin_event_count")
def py_virtual_thread_pin_event_count() -> int:
    return _counter(global_addr("pcc_vthread_pin_events_py"))


@c_abi_export("py_dealloc_virtual_thread")
def py_dealloc_virtual_thread(vthread) -> None:
    if ptr_is_null(vthread):
        return
    continuation = pcc_gc_load_ptr(vthread, ptr_add(vthread, 16))
    result = pcc_gc_load_ptr(vthread, ptr_add(vthread, 24))
    exception = pcc_gc_load_ptr(vthread, ptr_add(vthread, 72))
    join_target = pcc_gc_load_ptr(vthread, ptr_add(vthread, 112))
    channel_owner_a = pcc_gc_load_ptr(vthread, ptr_add(vthread, 136))
    channel_owner_b = pcc_gc_load_ptr(vthread, ptr_add(vthread, 144))
    channel_value = pcc_gc_load_ptr(vthread, ptr_add(vthread, 168))
    if ptr_is_null(continuation) == 0:
        py_decref(continuation)
    if ptr_is_null(result) == 0:
        py_decref(result)
    if ptr_is_null(exception) == 0:
        py_decref(exception)
    if ptr_is_null(join_target) == 0:
        py_decref(join_target)
    if ptr_is_null(channel_owner_a) == 0:
        py_decref(channel_owner_a)
    if ptr_is_null(channel_owner_b) == 0:
        py_decref(channel_owner_b)
    if ptr_is_null(channel_value) == 0:
        py_decref(channel_value)
    pcc_gc_free_object_memory(vthread)


@c_abi_export("py_dealloc_vthread_channel")
def py_dealloc_vthread_channel(channel) -> None:
    if ptr_is_null(channel):
        return
    kind = load_i64(channel, 16)
    if kind == PCC_VTHREAD_CHANNEL_KIND_CORE:
        # Live waiter links/leases own scheduler roots which keep the core
        # reachable.  A nonzero value here therefore denotes corrupted
        # teardown; preserve memory rather than freeing raw nodes underneath
        # another carrier.
        if (
            load_i64(channel, 120) != 0
            or ptr_is_null(load_ptr(channel, 88)) == 0
            or ptr_is_null(load_ptr(channel, 96)) == 0
            or ptr_is_null(load_ptr(channel, 104)) == 0
            or ptr_is_null(load_ptr(channel, 112)) == 0
        ):
            return
        capacity = load_i64(channel, 24)
        if capacity < 0 or capacity > PCC_VTHREAD_CHANNEL_MAX_CAPACITY:
            return
        index = 0
        while index < capacity:
            slot = _channel_ring_slot(channel, index)
            value = pcc_gc_load_ptr(channel, slot)
            store_ptr(slot, 0, null())
            if ptr_is_null(value) == 0:
                py_decref(value)
            index = index + 1
    elif kind == PCC_VTHREAD_CHANNEL_KIND_SENDER or kind == PCC_VTHREAD_CHANNEL_KIND_RECEIVER:
        core = pcc_gc_load_ptr(channel, ptr_add(channel, 24))
        store_ptr(channel, 24, null())
        if ptr_is_null(core) == 0:
            py_decref(core)
    else:
        return
    pcc_gc_free_object_memory(channel)


# --- effect-handler dispatch ------------------------------------------
# Effect-handler dispatch (Handler.Dispatch model): an effect operation
# performed by a virtual thread can be intercepted by a registered handler
# which decides whether to resume the computation (continue=1) or
# short-circuit it (continue=0).  The internal scheduling-audit effect
# buffer (_effect / pcc_vthread_effect_*) is left untouched; this is a
# separate user-visible effect layer.

define_global_null_ptr_array("pcc_vthread_effect_handlers", 512)
define_global_null_ptr_array("pcc_vthread_effect_handler_ctxs", 512)
define_global_i64_array("pcc_vthread_effect_handler_count", 0)



@c_abi_export("py_vthread_effect_set_handler")
def py_vthread_effect_set_handler(kind: int, fn_ptr, ctx) -> int:
    if kind < 0 or kind >= (64):
        return -1
    if ptr_is_null(fn_ptr):
        return -1
    table = global_addr("pcc_vthread_effect_handlers")
    ctxs = global_addr("pcc_vthread_effect_handler_ctxs")
    store_ptr(table, kind * 8, fn_ptr)
    store_ptr(ctxs, kind * 8, ctx)
    _counter_set(global_addr("pcc_vthread_effect_handler_count"), kind + 1)
    return 0


@c_abi_export("py_vthread_effect_clear_handler")
def py_vthread_effect_clear_handler(kind: int) -> int:
    if kind < 0 or kind >= (64):
        return -1
    table = global_addr("pcc_vthread_effect_handlers")
    store_ptr(table, kind * 8, null())
    return 0


@c_abi_export("py_vthread_effect_perform")
def py_vthread_effect_perform(kind: int, detail: int) -> int:
    """Perform an effect operation; the registered handler (if any) decides
    whether the computation continues (1) or short-circuits (0).  Returns -1
    when no handler is registered (unhandled effect)."""
    if kind < 0 or kind >= (64):
        return -1
    table = global_addr("pcc_vthread_effect_handlers")
    fn = load_ptr(table, kind * 8)
    if ptr_is_null(fn):
        return -1
    ctxs = global_addr("pcc_vthread_effect_handler_ctxs")
    ctx = load_ptr(ctxs, kind * 8)
    if ptr_is_null(ctx):
        ctx = global_load_ptr("py_None")
    result = call_i64_i64_i64_ptr(fn, kind, detail, ctx)
    if result == 0:
        return 0
    return 1


@c_abi_export("py_vthread_effect_handled_count")
def py_vthread_effect_handled_count() -> int:
    return _counter(global_addr("pcc_vthread_effect_handler_count"))
