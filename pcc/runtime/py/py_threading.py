"""Owned Python threading objects over the platform thread/kernel ABI.

Rooting, waiter queues, notification and timeout policy live in this module.
The kernel ABI supplies mutexes, condition variables and safepoints.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_THREAD, PY_TYPE_THREAD_CONDITION, PY_TYPE_THREAD_EVENT, PY_TYPE_THREAD_LOCK, PY_TYPE_THREAD_RLOCK, PY_TYPE_THREAD_SEMAPHORE, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_BOOL, PY_TYPE_FLOAT, PY_TYPE_INT, PYVIRTUALTHREADOBJECT_IDENTITY_OFFSET

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, c_double, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_rmw_i32,
    atomic_load_i64,
    atomic_store_i64,
    cstr,
    define_global_i64,
    define_global_i32,
    stack_alloc,
    memset,
    define_global_ptr_null,
    define_thread_local_i64_block,
    define_thread_local_ptr_null,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_f64,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_f64,
    store_i64,
    store_ptr,
    untag_int,
)


# Waiter nodes reuse the existing raw layout and bounded pool:
# rooted-object@0, next@8, root-handle@16, state@24, lock-depth@32 (40 bytes).
# State 0 is an untimed vthread, 1 a pooled node, -1/-2 a native pending/
# notified waiter. Timed states encode a deadline in us: +deadline+2 for a
# vthread, -deadline-3 for a native waiter. A vthread waiting on a Condition
# keeps the depth to restore on its lock; notify makes that depth negative.
# The per-object mutex protects each FIFO; this small independent mutex protects
# the shared freelist across objects/carriers.  Both are machine primitives,
# while allocation, rooting, queue policy and lifecycle remain pcc-Python owned.
define_global_ptr_null("pcc_threading_vthread_waiter_free_py")
define_global_i64("pcc_threading_vthread_waiter_free_count_py", 0)
define_global_i64("pcc_threading_vthread_waiter_mutex_bits_py", 0)

define_global_i32("pcc_threading_invoke_frame_map", 4)
define_global_i32("pcc_threading_condition_borrowed_frame_map", -3)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)

_VTHREAD_WAITER_POOL_LIMIT = 4096
_WAITER_NEXT_OFFSET = 8
_WAITER_ROOT_HANDLE_OFFSET = 16

pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
pcc_thread_start = extern("pcc_thread_start", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_thread_join = extern("pcc_thread_join", (c_ptr, c_ptr), c_int64)
pcc_thread_detach = extern("pcc_thread_detach", (c_ptr,), c_void)
pcc_thread_vanished = extern("pcc_thread_vanished", (c_ptr,), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_cond_new = extern("pcc_cond_new", (), c_ptr)
pcc_cond_free = extern("pcc_cond_free", (c_ptr,), c_void)
pcc_cond_wait = extern("pcc_cond_wait", (c_ptr, c_ptr), c_int64)
pcc_cond_timedwait_ms = extern(
    "pcc_cond_timedwait_ms", (c_ptr, c_ptr, c_int64), c_int64
)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_cond_signal = extern("pcc_cond_signal", (c_ptr,), c_int64)
pcc_cond_broadcast = extern("pcc_cond_broadcast", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_sync = extern("py_obj_call_sync", (c_ptr, c_ptr, c_ptr), c_ptr)
py_incref_extern = extern("py_incref", (c_ptr,), c_void)
py_decref_extern = extern("py_decref", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_scheduler_root_register_handle = extern(
    "pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr
)
pcc_gc_scheduler_root_unregister_handle = extern(
    "pcc_gc_scheduler_root_unregister_handle", (c_ptr,), c_void
)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
py_virtual_thread_current = extern("py_virtual_thread_current", (), c_ptr)
py_virtual_thread_pin_enter = extern("py_virtual_thread_pin_enter", (c_ptr, c_ptr), c_int64)
py_virtual_thread_pin_leave = extern("py_virtual_thread_pin_leave", (c_ptr,), c_int64)
py_virtual_thread_park = extern("py_virtual_thread_park", (c_ptr,), c_int64)
py_virtual_thread_unpark = extern("py_virtual_thread_unpark", (c_ptr,), c_int64)
py_virtual_thread_sleep = extern("py_virtual_thread_sleep", (c_ptr, c_int64), c_int64)
py_virtual_thread_cancel_timer = extern("py_virtual_thread_cancel_timer", (c_ptr,), c_int64)
py_virtual_thread_current_identity = extern(
    "py_virtual_thread_current_identity", (), c_int64
)
pcc_runtime_monotonic_us = extern("pcc_runtime_monotonic_us", (), c_int64)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
strlen = extern("strlen", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr,
)
py_raise_type_named_error = extern(
    "py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr
)
pcc_vthread_effect_note_waiter_root_enter = extern(
    "pcc_vthread_effect_note_waiter_root_enter", (), c_void
)
pcc_vthread_effect_note_waiter_root_leave = extern(
    "pcc_vthread_effect_note_waiter_root_leave", (), c_void
)
pcc_vthread_waiter_pool_note_allocation = extern(
    "pcc_vthread_waiter_pool_note_allocation", (), c_void
)
pcc_vthread_waiter_pool_note_reuse = extern(
    "pcc_vthread_waiter_pool_note_reuse", (), c_void
)
pcc_vthread_waiter_pool_note_cached = extern(
    "pcc_vthread_waiter_pool_note_cached", (c_int64,), c_void
)


def _waiter_pool_mutex():
    slot = global_addr("pcc_threading_vthread_waiter_mutex_bits_py")
    bits = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate):
        return null()
    candidate_bits = ptr_to_int(candidate)
    installed = atomic_cas_i64(
        slot, 0, 0, candidate_bits, "acq_rel", "acquire"
    )
    if installed != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(installed)
    return candidate


def _waiter_clear(node) -> None:
    if ptr_is_null(node):
        return
    # Fresh malloc storage has no old reference to consume. Pooled nodes have
    # already released/unregistered their root in _waiter_pop; enqueue failure
    # recycles a still-empty node. Match the C mirror's raw initialization.
    store_ptr(node, 0, null())
    store_ptr(node, 8, null())
    store_ptr(node, 16, null())
    store_i64(node, 24, 0)
    store_i64(node, 32, 0)


def _waiter_alloc():
    node = null()
    mutex = _waiter_pool_mutex()
    if ptr_is_null(mutex) == 0 and pcc_mutex_lock(mutex) == 0:
        node = global_load_ptr("pcc_threading_vthread_waiter_free_py")
        if ptr_is_null(node) == 0:
            global_store_ptr(
                "pcc_threading_vthread_waiter_free_py", load_ptr(node, 8)
            )
            count_slot = global_addr(
                "pcc_threading_vthread_waiter_free_count_py"
            )
            count = load_i64(count_slot, 0)
            if count > 0:
                count = count - 1
                store_i64(count_slot, 0, count)
            pcc_vthread_waiter_pool_note_reuse()
            pcc_vthread_waiter_pool_note_cached(count)
        pcc_mutex_unlock(mutex)
    if ptr_is_null(node):
        node = malloc(40)
        if ptr_is_null(node) == 0:
            pcc_vthread_waiter_pool_note_allocation()
    _waiter_clear(node)
    return node


def _waiter_recycle(node) -> None:
    if ptr_is_null(node):
        return
    _waiter_clear(node)
    mutex = _waiter_pool_mutex()
    if ptr_is_null(mutex) or pcc_mutex_lock(mutex) != 0:
        free(node)
        return
    count_slot = global_addr("pcc_threading_vthread_waiter_free_count_py")
    count = load_i64(count_slot, 0)
    if count >= _VTHREAD_WAITER_POOL_LIMIT:
        pcc_mutex_unlock(mutex)
        free(node)
        return
    store_i64(node, 24, 1)
    store_ptr(
        node,
        8,
        global_load_ptr("pcc_threading_vthread_waiter_free_py"),
    )
    global_store_ptr("pcc_threading_vthread_waiter_free_py", node)
    count = count + 1
    store_i64(count_slot, 0, count)
    pcc_vthread_waiter_pool_note_cached(count)
    pcc_mutex_unlock(mutex)


def _waiter_enqueue(owner, head_offset: int, tail_offset: int, vthread) -> int:
    if ptr_is_null(vthread) or ptr_eq(vthread, global_load_ptr("py_None")):
        return -1
    node = _waiter_alloc()
    if ptr_is_null(node):
        return -1
    handle = pcc_gc_scheduler_root_register_handle(node)
    if ptr_is_null(handle):
        _waiter_recycle(node)
        return -1
    store_ptr(node, 16, handle)
    pcc_vthread_effect_note_waiter_root_enter()
    pcc_gc_store_root(node, vthread)
    tail = load_ptr(owner, tail_offset)
    if ptr_is_null(tail):
        store_ptr(owner, head_offset, node)
    else:
        store_ptr(tail, 8, node)
    store_ptr(owner, tail_offset, node)
    return 0


def _waiter_drop(node) -> None:
    handle = load_ptr(node, _WAITER_ROOT_HANDLE_OFFSET)
    pcc_gc_scheduler_root_unregister_handle(handle)
    pcc_vthread_effect_note_waiter_root_leave()
    store_ptr(node, _WAITER_ROOT_HANDLE_OFFSET, null())
    pcc_gc_store_root(node, null())
    _waiter_recycle(node)


def _waiter_remove(owner, head_offset: int, tail_offset: int, vthread) -> None:
    """Remove this task's old registration under the primitive's mutex.

    An unrelated unpark can resume an acquire before its queue node was
    notified. A retry must not register the same task twice.
    """
    previous = null()
    node = load_ptr(owner, head_offset)
    while ptr_is_null(node) == 0:
        following = load_ptr(node, _WAITER_NEXT_OFFSET)
        if ptr_eq(pcc_gc_load_ptr(null(), node), vthread) != 0:
            if ptr_is_null(previous):
                store_ptr(owner, head_offset, following)
            else:
                store_ptr(previous, _WAITER_NEXT_OFFSET, following)
            if ptr_eq(load_ptr(owner, tail_offset), node) != 0:
                store_ptr(owner, tail_offset, previous)
            _waiter_drop(node)
        else:
            previous = node
        node = following


def _waiter_pop(owner, head_offset: int, tail_offset: int):
    while ptr_is_null(load_ptr(owner, head_offset)) == 0:
        node = load_ptr(owner, head_offset)
        after = load_ptr(node, _WAITER_NEXT_OFFSET)
        store_ptr(owner, head_offset, after)
        if ptr_is_null(after):
            store_ptr(owner, tail_offset, null())
        vthread = pcc_gc_load_ptr(null(), node)
        py_incref_extern(vthread)
        _waiter_drop(node)
        if ptr_is_null(vthread) == 0:
            return vthread
        py_decref_extern(vthread)
    return null()


def _waiter_wake_one(owner, head_offset: int, tail_offset: int) -> int:
    """Unpark the oldest waiter that can still run: 1, or 0 when none waits.

    A waiter whose virtual thread finished or was cancelled while queued
    refuses the unpark; it is dropped and the next one takes the handoff, so
    a release never fails or loses its unit to a waiter that left.
    """
    woken: int = 0
    done: int = 0
    while done == 0:
        vthread = _waiter_pop(owner, head_offset, tail_offset)
        if ptr_is_null(vthread):
            done = 1
        else:
            if py_virtual_thread_unpark(vthread) == 0:
                woken = 1
                done = 1
            py_decref_extern(vthread)
    return woken


def _waiter_wake_all(owner, head_offset: int, tail_offset: int) -> int:
    count = 0
    while True:
        vthread = _waiter_pop(owner, head_offset, tail_offset)
        if ptr_is_null(vthread):
            return count
        if py_virtual_thread_unpark(vthread) == 0:
            count = count + 1
        py_decref_extern(vthread)


def _waiters_clear(owner, head_offset: int, tail_offset: int) -> None:
    while True:
        vthread = _waiter_pop(owner, head_offset, tail_offset)
        if ptr_is_null(vthread):
            return
        py_decref_extern(vthread)


def _current_vthread():
    vthread = py_virtual_thread_current()
    if ptr_is_null(vthread) or ptr_eq(
        vthread, global_load_ptr("py_None")
    ):
        py_decref_extern(vthread)
        return null()
    return vthread


def _pin_current_vthread(reason):
    """Pin a virtual thread to its carrier across a blocking OS-level wait.

    Returns the owned vthread to hand to _unpin_current_vthread, or null when
    the caller is not a virtual thread (or the pin was refused)."""
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return vthread
    if py_virtual_thread_pin_enter(vthread, reason) < 0:
        py_decref_extern(vthread)
        return null()
    return vthread


def _unpin_current_vthread(vthread) -> None:
    if ptr_is_null(vthread):
        return
    py_virtual_thread_pin_leave(vthread)
    py_decref_extern(vthread)


def _wait_until(cond, mutex, deadline: int) -> int:
    """Wait on ``cond`` (``mutex`` held) for a wakeup or until ``deadline``.

    ``deadline`` is a monotonic time in us; -1 waits without one and 0 (any
    past time) does not wait. The kernel wait runs exited: a collector walks
    this thread's stack from the waiting frame instead of waiting for it,
    and a thread leaving the wait during a stopped world stays parked until
    the world resumes; the safepoint-aware mutex lock of every other party
    parks too, so the primitive's mutex never blocks a collection. Returns 0
    after a wakeup (the caller rechecks its predicate) or 1 once the
    deadline passed, both with ``mutex`` held, or -1 with it released.
    """
    if deadline < 0:
        if pcc_cond_wait(cond, mutex) != 0:
            pcc_mutex_unlock(mutex)
            return -1
        return 0
    remaining: int = deadline - pcc_runtime_monotonic_us()
    if remaining <= 0:
        return 1
    if pcc_cond_timedwait_ms(cond, mutex, (remaining + 999) // 1000) < 0:
        pcc_mutex_unlock(mutex)
        return -1
    return 0


# Timeout arguments follow CPython: a real number of seconds, converted as
# _PyTime_FromSecondsObject(_PyTime_ROUND_TIMEOUT) to int64 nanoseconds
# (rounded away from zero), then rounded up to the microsecond deadline the
# waits use. A NULL argument object is an omitted argument.


def _no_timeout_ns() -> int:
    # Lock.acquire's ``timeout=-1``: CPython compares the converted value.
    return -1000000000


def _is_real_number(value) -> int:
    if is_tagged_int(value):
        return 1
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FLOAT or tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return 1
    return 0


def _real_seconds(value, out) -> int:
    """PyFloat_AsDouble: out[0] = float(value) for an int, bool or float, or
    through __float__/__index__; 0, or -1 with TypeError raised."""
    if is_tagged_int(value):
        store_f64(out, 0, float(untag_int(value)))
        return 0
    if _is_real_number(value) != 0:
        store_f64(out, 0, py_float_to_f64(value))
        return 0
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    store_f64(out, 0, 0.0)
    # Conversion 8: __float__, falling back to __index__, into an f64.
    py_user_special_dispatch(value, cstr("__float__"), null(), null(), 0, 8, out, handled)
    if py_err_occurred() != 0:
        return -1
    if load_i64(handled, 0) == 0:
        py_raise_type_named_error(cstr("must be real number, not "), value, cstr(""))
        return -1
    return 0


def _seconds_ns(seconds: float, out) -> int:
    """out[0] = ``seconds`` in ns rounded away from zero; 0, or -1 with
    ValueError (NaN) or OverflowError (outside int64 ns) raised."""
    if seconds != seconds:
        py_raise_owned(py_exc_new(2, cstr("Invalid value NaN (not a number)")))
        return -1
    scaled: float = seconds * 1000000000.0
    if scaled < -9223372036854775808.0 or scaled >= 9223372036854775808.0:
        py_raise_owned(py_exc_new(15, cstr("timestamp out of range for C PyTime_t")))
        return -1
    ns: int = int(scaled)
    if scaled > 0.0 and float(ns) < scaled:
        ns = ns + 1
    if scaled < 0.0 and float(ns) > scaled:
        ns = ns - 1
    store_i64(out, 0, ns)
    return 0


def _timeout_ns(value, out) -> int:
    """out[0] = the timeout object ``value`` in ns; 0, or -1 with the error raised."""
    seconds = stack_alloc(8)
    if _real_seconds(value, seconds) != 0:
        return -1
    return _seconds_ns(load_f64(seconds, 0), out)


def _deadline_after_ns(ns: int) -> int:
    """The monotonic deadline (us) ``ns`` from now, rounded up; 0 when ``ns`` is not positive."""
    if ns <= 0:
        return 0
    return pcc_runtime_monotonic_us() + (ns + 999) // 1000


def _blocking_flag(blocking) -> int:
    """``bool(blocking)``, True when omitted; -1 with the __bool__ error raised."""
    if ptr_is_null(blocking):
        return 1
    truth: int = py_obj_truthy(blocking)
    if py_err_occurred() != 0:
        return -1
    if truth != 0:
        return 1
    return 0


def _is_none_or_omitted(value) -> int:
    if ptr_is_null(value) or ptr_eq(value, global_load_ptr("py_None")):
        return 1
    return 0


def _lock_acquire_deadline(blocking, timeout, out) -> int:
    """Lock/RLock.acquire(blocking=True, timeout=-1), as CPython's
    lock_acquire_parse_args: out[0] = -1 (no deadline), 0 (try once) or the
    monotonic deadline in us. 0, or -1 with the error raised."""
    wait: int = _blocking_flag(blocking)
    if wait < 0:
        return -1
    ns: int = _no_timeout_ns()
    if ptr_is_null(timeout) == 0:
        converted = stack_alloc(8)
        if _timeout_ns(timeout, converted) != 0:
            return -1
        ns = load_i64(converted, 0)
    if wait == 0 and ns != _no_timeout_ns():
        py_raise_owned(py_exc_new(2, cstr("can't specify a timeout for a non-blocking call")))
        return -1
    if ns < 0 and ns != _no_timeout_ns():
        py_raise_owned(py_exc_new(2, cstr("timeout value must be a non-negative number")))
        return -1
    if wait == 0:
        store_i64(out, 0, 0)
    elif ns == _no_timeout_ns():
        store_i64(out, 0, -1)
    else:
        store_i64(out, 0, _deadline_after_ns(ns))
    return 0


def _condition_append(cond, node) -> None:
    tail = load_ptr(cond, 40)
    if ptr_is_null(tail):
        store_ptr(cond, 32, node)
    else:
        store_ptr(tail, 8, node)
    store_ptr(cond, 40, node)


def _condition_unlink(cond, target) -> int:
    previous = null()
    node = load_ptr(cond, 32)
    while ptr_is_null(node) == 0:
        after = load_ptr(node, 8)
        if ptr_eq(node, target):
            if ptr_is_null(previous):
                store_ptr(cond, 32, after)
            else:
                store_ptr(previous, 8, after)
            if ptr_eq(load_ptr(cond, 40), node):
                store_ptr(cond, 40, previous)
            store_ptr(node, 8, null())
            return 1
        previous = node
        node = after
    return 0


def _condition_retire(node) -> None:
    handle = load_ptr(node, 16)
    pcc_gc_scheduler_root_unregister_handle(handle)
    if load_i64(node, 24) >= 0:
        pcc_vthread_effect_note_waiter_root_leave()
    store_ptr(node, 16, null())
    pcc_gc_store_root(node, null())
    _waiter_recycle(node)


def _condition_enqueue(cond_root, vthread_root, state: int):
    node = _waiter_alloc()
    if ptr_is_null(node):
        return null()
    handle = pcc_gc_scheduler_root_register_handle(node)
    if ptr_is_null(handle):
        _waiter_recycle(node)
        return null()
    store_ptr(node, 16, handle)
    store_i64(node, 24, state)
    if state >= 0:
        pcc_vthread_effect_note_waiter_root_enter()
        pcc_gc_store_root(node, pcc_gc_load_ptr(null(), vthread_root))
    else:
        # Native waiters retain the healable receiver, not a carrier/task.
        pcc_gc_store_root(node, pcc_gc_load_ptr(null(), cond_root))
    _condition_append(pcc_gc_load_ptr(null(), cond_root), node)
    return node


def _condition_deadline(timeout) -> int:
    """Condition.wait(timeout=None) as CPython: None waits without a deadline
    (-1); ``timeout <= 0`` tries once (0); any other timeout waits that long
    (waiter.acquire(True, timeout)). -2 with the comparison or conversion
    error raised."""
    if _is_none_or_omitted(timeout) != 0:
        return -1
    elapsed: int = py_obj_le(timeout, py_int_from_i64(0))
    deadline: int = -2
    if py_err_occurred() == 0:
        deadline = 0
        if elapsed == 0:
            converted = stack_alloc(8)
            if _timeout_ns(timeout, converted) == 0:
                deadline = _deadline_after_ns(load_i64(converted, 0))
            else:
                deadline = -2
    return deadline


def _lock_is_owned(lock) -> int:
    """Whether the running code holds ``lock``, as CPython's
    Condition._is_owned: a plain Lock has no owner, so held is enough."""
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    owned: int = 0
    if load_i64(lock, 32) != 0:
        if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_THREAD_RLOCK:
            owned = 1
        elif load_i64(lock, 24) == _owner_identity():
            owned = 1
    if pcc_mutex_unlock(m) != 0:
        return -1
    return owned


def _lock_release_save(lock) -> int:
    """Release a held ``lock`` however often its owner entered it. Returns
    the depth _lock_acquire_restore needs, or -1 on failure."""
    if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_THREAD_RLOCK:
        return 1 if py_threading_lock_release(lock) == 0 else -1
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    depth: int = load_i64(lock, 32)
    store_i64(lock, 32, 1)
    if pcc_mutex_unlock(m) != 0:
        return -1
    return depth if py_threading_rlock_release(lock) == 0 else -1


def _lock_restore_depth(lock, depth: int) -> int:
    """Give a ``lock`` its owner entered once the depth it had before."""
    if depth > 1 and load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_THREAD_RLOCK:
        m = load_ptr(lock, 16)
        if pcc_mutex_lock(m) != 0:
            return -1
        store_i64(lock, 32, depth)
        return pcc_mutex_unlock(m)
    return 0


def _lock_acquire_restore(lock, depth: int) -> int:
    if _condition_lock_acquire(lock) != 0:
        return -1
    return _lock_restore_depth(lock, depth)


def _condition_lock_acquire(lock) -> int:
    if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_THREAD_RLOCK:
        return _rlock_acquire_until(lock, -1)
    return _lock_acquire_until(lock, -1)


def _condition_native_wait(cond_root, deadline: int) -> int:
    state: int = -1 if deadline < 0 else 0 - deadline - 3
    cond = pcc_gc_load_ptr(null(), cond_root)
    lock = load_ptr(cond, 48)
    guard = load_ptr(cond, 16)
    if pcc_mutex_lock(guard) != 0:
        return -1
    node = _condition_enqueue(cond_root, null(), state)
    if ptr_is_null(node):
        pcc_mutex_unlock(guard)
        return -1
    # notify needs the lock and then the guard, so it finds this waiter.
    depth: int = _lock_release_save(lock)
    result: int = 0 if depth > 0 else -1
    while load_i64(node, 24) != -2 and result == 0:
        if deadline >= 0 and pcc_runtime_monotonic_us() >= deadline:
            result = 2
        else:
            # notify marks this node under the guard and then broadcasts, so
            # the wait cannot miss it; the node's root heals the receiver
            # while its unmanaged mutex and cond stay put.
            cond = pcc_gc_load_ptr(null(), node)
            if _wait_until(load_ptr(cond, 24), load_ptr(cond, 16), deadline) < 0:
                # A broken platform mutex cannot protect a queue mutation. Keep
                # the registered token alive rather than racing notify.
                _lock_acquire_restore(lock, depth)
                return -1
    cond = pcc_gc_load_ptr(null(), node)
    _condition_unlink(cond, node)
    _condition_retire(node)
    if pcc_mutex_unlock(guard) != 0:
        result = -1
    if depth > 0 and _lock_acquire_restore(lock, depth) != 0:
        result = -1
    return result


def _condition_vm_node(cond, vthread):
    node = load_ptr(cond, 32)
    while ptr_is_null(node) == 0:
        if load_i64(node, 24) >= 0:
            if ptr_eq(pcc_gc_load_ptr(null(), node), vthread):
                return node
        node = load_ptr(node, 8)
    return null()


def _condition_vm_park(vthread, deadline: int) -> int:
    if deadline < 0:
        return py_virtual_thread_park(vthread)
    remaining: int = deadline - pcc_runtime_monotonic_us()
    delay: int = 1 if remaining <= 0 else (remaining + 999) // 1000
    return py_virtual_thread_sleep(vthread, delay)


def _condition_require_owned(cond, message) -> int:
    """0 when the running code holds the lock of ``cond``, else -1 with
    RuntimeError(``message``) raised."""
    owned: int = _lock_is_owned(load_ptr(cond, 48))
    if owned == 0:
        py_raise_owned(py_exc_new(7, message))
    return 0 if owned > 0 else -1


def _condition_vm_wait(cond_root, vthread, deadline: int) -> int:
    """Park ``vthread``, which holds the lock of the condition: 1 parked,
    with the lock released, -1 failure, with the lock held."""
    cond = pcc_gc_load_ptr(null(), cond_root)
    guard = load_ptr(cond, 16)
    if pcc_mutex_lock(guard) != 0:
        return -1
    result: int = -1
    state: int = 0 if deadline < 0 else deadline + 2
    node = _condition_enqueue(cond_root, ptr_add(cond_root, 16), state)
    if ptr_is_null(node) == 0:
        cond = pcc_gc_load_ptr(null(), cond_root)
        if _condition_vm_park(vthread, deadline) == 0:
            depth: int = _lock_release_save(load_ptr(cond, 48))
            if depth > 0:
                store_i64(node, 32, depth)
                result = 1
        if result != 1:
            _condition_unlink(cond, node)
            _condition_retire(node)
    if pcc_mutex_unlock(guard) != 0:
        result = -1
    return result


def _condition_wait(cond, timeout, allow_vthread: int) -> int:
    return _condition_wait_until(cond, timeout, -3, allow_vthread)


def _condition_wait_until(cond, timeout, deadline: int, allow_vthread: int) -> int:
    """Wait until ``deadline``, which -3 takes from the ``timeout`` object:
    0 notified, 1 parked, 2 timed out, -1 failure."""
    if ptr_is_null(cond) or is_tagged_int(cond):
        return -1
    if _condition_require_owned(cond, cstr("cannot wait on un-acquired lock")) != 0:
        return -1
    cond_root = stack_alloc(24)
    memset(cond_root, 0, 24)
    store_ptr(cond_root, 0, cond)
    store_ptr(cond_root, 8, timeout)
    pcc_gc_frame_enter(global_addr("pcc_threading_condition_borrowed_frame_map"), cond_root)
    if deadline == -3:
        deadline = _condition_deadline(pcc_gc_load_ptr(null(), ptr_add(cond_root, 8)))
    result: int = -1
    if deadline != -2:
        vthread = _current_vthread() if allow_vthread != 0 else null()
        store_ptr(cond_root, 16, vthread)
        if ptr_is_null(vthread):
            pinned = _pin_current_vthread(cstr("threading.Condition.wait"))
            store_ptr(cond_root, 16, pinned)
            result = _condition_native_wait(cond_root, deadline)
            store_ptr(cond_root, 16, null())
            if ptr_is_null(pinned) == 0:
                py_virtual_thread_pin_leave(pinned)
                py_decref_extern(pinned)
        elif deadline >= 0 and deadline <= pcc_runtime_monotonic_us():
            # A nonblocking wait still releases/restores the lock.
            lock = load_ptr(pcc_gc_load_ptr(null(), cond_root), 48)
            depth: int = _lock_release_save(lock)
            pcc_thread_safepoint()
            if depth > 0 and _lock_acquire_restore(lock, depth) == 0:
                result = 2
        else:
            result = _condition_vm_wait(cond_root, vthread, deadline)
        if ptr_is_null(vthread) == 0:
            store_ptr(cond_root, 16, null())
            py_decref_extern(vthread)
    pcc_gc_frame_leave(cond_root)
    return result


def _condition_wake_one(cond) -> int:
    node = load_ptr(cond, 32)
    while ptr_is_null(node) == 0:
        state: int = load_i64(node, 24)
        after = load_ptr(node, 8)
        if (state > 1 and pcc_runtime_monotonic_us() >= state - 2) or (state < -2 and pcc_runtime_monotonic_us() >= 0 - state - 3):
            # Expired owners consume their nodes when they resume/relock.
            # Do not spend a notification on an already elapsed wait.
            node = after
            continue
        if state >= 0 and load_i64(node, 32) < 0:
            # Notified before; its task has yet to resume and retire it.
            node = after
            continue
        if state < 0:
            _condition_unlink(cond, node)
            # The waiter can inspect its own still-rooted token outside the
            # primitive. Release/acquire publication cannot lose a notify.
            atomic_store_i64(node, 24, -2, "release")
            return 1 if pcc_cond_broadcast(load_ptr(cond, 24)) == 0 else -1
        # The node keeps the depth of the task's lock until it resumes.
        store_i64(node, 32, 0 - load_i64(node, 32))
        vthread = pcc_gc_load_ptr(null(), node)
        py_incref_extern(vthread)
        if ptr_is_null(vthread) == 0:
            result: int = py_virtual_thread_unpark(vthread)
            py_decref_extern(vthread)
            return 1 if result == 0 else -1
        node = after
    return 0


def _alloc_obj(type_tag: int, size: int):
    return pcc_gc_alloc(size, type_tag, 0)


@c_abi_export("py_threading_get_ident")
def py_threading_get_ident() -> int:
    return pcc_current_thread_id()


@c_abi_export("py_threading_current_thread")
def py_threading_current_thread():
    return py_int_from_i64(pcc_current_thread_id())


# The classes that type() gives for these objects. _thread and threading define
# them in Python and register them; the objects themselves have no class word.
_SYNC_LOCK = 0
_SYNC_RLOCK = 1
_SYNC_EVENT = 2
_SYNC_CONDITION = 3
_SYNC_SEMAPHORE = 4
_SYNC_BOUNDED = 5
define_global_ptr_null("pcc_sync_class_lock")
define_global_ptr_null("pcc_sync_class_rlock")
define_global_ptr_null("pcc_sync_class_event")
define_global_ptr_null("pcc_sync_class_condition")
define_global_ptr_null("pcc_sync_class_semaphore")
define_global_ptr_null("pcc_sync_class_bounded")


def _sync_class_slot(kind: int):
    if kind == _SYNC_LOCK:
        return global_addr("pcc_sync_class_lock")
    if kind == _SYNC_RLOCK:
        return global_addr("pcc_sync_class_rlock")
    if kind == _SYNC_EVENT:
        return global_addr("pcc_sync_class_event")
    if kind == _SYNC_CONDITION:
        return global_addr("pcc_sync_class_condition")
    if kind == _SYNC_SEMAPHORE:
        return global_addr("pcc_sync_class_semaphore")
    return global_addr("pcc_sync_class_bounded")


@c_abi_export("py_threading_register_class")
def py_threading_register_class(kind: int, cls) -> int:
    """Make ``cls`` the class of the objects of ``kind`` (_SYNC_*): 0, or -1.
    A module registers its classes once, before a second thread exists."""
    slot = _sync_class_slot(kind)
    if ptr_is_null(load_ptr(slot, 0)) and ptr_is_null(pcc_gc_scheduler_root_register_handle(slot)):
        return -1
    pcc_gc_store_root(slot, cls)
    return 0


def _sync_class(kind: int):
    """NEW class of the kind, or NULL when its module is not in the program."""
    cls = pcc_gc_load_ptr(null(), _sync_class_slot(kind))
    if not ptr_is_null(cls):
        py_incref_extern(cls)
    return cls


def _sync_kind(o) -> int:
    if ptr_is_null(o) or is_tagged_int(o):
        return -1
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_THREAD_LOCK:
        return _SYNC_LOCK
    if tag == PY_TYPE_THREAD_RLOCK:
        return _SYNC_RLOCK
    if tag == PY_TYPE_THREAD_EVENT:
        return _SYNC_EVENT
    if tag == PY_TYPE_THREAD_CONDITION:
        return _SYNC_CONDITION
    if tag == PY_TYPE_THREAD_SEMAPHORE:
        return _SYNC_BOUNDED if load_i64(o, 56) >= 0 else _SYNC_SEMAPHORE
    return -1


@c_abi_export("py_threading_class_of")
def py_threading_class_of(o):
    """NEW class of a lock, event, condition or semaphore; NULL for another
    object, or when the program does not have the module of the class."""
    kind: int = _sync_kind(o)
    return null() if kind < 0 else _sync_class(kind)


@c_abi_export("py_threading_member")
def py_threading_member(o, name):
    """NEW value of a data attribute that the class's Python code keeps, or
    NULL. The representations of the classes read them."""
    kind: int = _sync_kind(o)
    if kind == _SYNC_RLOCK:
        if strcmp(name, cstr("_owner")) == 0:
            return py_int_from_i64(load_i64(o, 24))
        if strcmp(name, cstr("_count")) == 0:
            return py_int_from_i64(load_i64(o, 32))
    if kind == _SYNC_EVENT and strcmp(name, cstr("_flag")) == 0:
        return py_bool_from_bit(py_threading_event_is_set(o))
    if kind == _SYNC_CONDITION:
        if strcmp(name, cstr("_lock")) == 0:
            lock = load_ptr(o, 48)
            py_incref_extern(lock)
            return lock
        if strcmp(name, cstr("_waiters")) == 0:
            return _condition_waiter_list(o)
        if (strcmp(name, cstr("_is_owned")) == 0 or strcmp(name, cstr("_release_save")) == 0
                or strcmp(name, cstr("_acquire_restore")) == 0):
            # Condition.__init__ takes these from a lock that has them.
            lock = load_ptr(o, 48)
            if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_THREAD_RLOCK:
                return py_obj_getattr(lock, name)
    if kind == _SYNC_SEMAPHORE or kind == _SYNC_BOUNDED:
        if strcmp(name, cstr("_value")) == 0:
            return py_int_from_i64(load_i64(o, 32))
        if kind == _SYNC_BOUNDED and strcmp(name, cstr("_initial_value")) == 0:
            return py_int_from_i64(load_i64(o, 56))
    return null()


def _condition_waiter_list(cond):
    """NEW list with one None for each waiter."""
    mutex = load_ptr(cond, 16)
    count: int = 0
    if pcc_mutex_lock(mutex) == 0:
        node = load_ptr(cond, 32)
        while not ptr_is_null(node):
            count = count + 1
            node = load_ptr(node, _WAITER_NEXT_OFFSET)
        pcc_mutex_unlock(mutex)
    result = py_list_new(0)
    while count > 0 and not ptr_is_null(result):
        py_list_append(result, global_load_ptr("py_None"))
        count = count - 1
    return result


def _has_tag(o, tag: int) -> int:
    if ptr_is_null(o) or is_tagged_int(o):
        return 0
    return 1 if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == tag else 0


def _call_method(o, name, first, second, second_name, falsy: int) -> int:
    """What an entry point of a runtime object does with another object: the
    parameter ``event: Event`` can hold an instance of a subclass, whose own
    method runs. NULL arguments are omitted ones. 0, or ``falsy`` for a false
    result, or -1 with the exception."""
    if ptr_is_null(o):
        return -1
    method = py_obj_getattr(o, name)
    if ptr_is_null(method):
        return -1
    given: int = 0 if ptr_is_null(first) else 1
    arguments = py_tuple_new(given)
    keywords = null()
    if given != 0 and not ptr_is_null(arguments):
        py_tuple_set_item(arguments, 0, first)
    if not ptr_is_null(second):
        keywords = py_dict_new()
        key = py_str_new(second_name, strlen(second_name))
        if not ptr_is_null(keywords) and not ptr_is_null(key):
            py_dict_set(keywords, key, second)
        if not ptr_is_null(key):
            py_decref_extern(key)
    result = null()
    if py_err_occurred() == 0:
        result = py_obj_call_sync(method, arguments, keywords)
    if not ptr_is_null(keywords):
        py_decref_extern(keywords)
    if not ptr_is_null(arguments):
        py_decref_extern(arguments)
    py_decref_extern(method)
    if ptr_is_null(result):
        return -1
    code: int = 0
    if falsy != 0:
        code = 0 if py_obj_truthy(result) != 0 else falsy
    py_decref_extern(result)
    return code if py_err_occurred() == 0 else -1


def _call_flag(o, name) -> int:
    """1 or 0 for a method that answers a bool; -1 with the exception."""
    answer: int = _call_method(o, name, null(), null(), cstr(""), 1)
    return answer if answer < 0 else 1 - answer


@c_abi_export("py_threading_lock_new")
def py_threading_lock_new():
    # header, mutex, cond, held, waiter-head, waiter-tail
    o = _alloc_obj(PY_TYPE_THREAD_LOCK, 56)
    if ptr_is_null(o):
        return o
    m = pcc_mutex_new()
    c = pcc_cond_new()
    if ptr_is_null(m) or ptr_is_null(c):
        pcc_cond_free(c)
        pcc_mutex_free(m)
        pcc_gc_free_object_memory(o)
        return null()
    store_ptr(o, 16, m)
    store_ptr(o, 24, c)
    store_i64(o, 32, 0)
    store_ptr(o, 40, null())
    store_ptr(o, 48, null())
    return o


def _lock_take_free(lock, attempts: int) -> int:
    """Take a Lock that is free, or that its holder releases within
    ``attempts`` looks at it: 1 taken, 0 still held, -1 failure."""
    m = load_ptr(lock, 16)
    while attempts > 0:
        if atomic_load_i64(lock, 32, "relaxed") == 0:
            if pcc_mutex_lock(m) != 0:
                return -1
            taken: int = 1 if load_i64(lock, 32) == 0 else 0
            if taken != 0:
                store_i64(lock, 32, 1)
            if pcc_mutex_unlock(m) != 0:
                return -1
            if taken != 0:
                return 1
        attempts = attempts - 1
    return 0


def _lock_acquire_until(lock, deadline: int) -> int:
    """Take a Lock: 0 acquired, 1 when ``deadline`` passed first, -1 failure."""
    # Most critical sections are shorter than a kernel wait and its wakeup.
    # Taking the lock without that wait does not block a virtual thread's
    # carrier either, so only the wait below pins (two scheduler locks).
    taken: int = _lock_take_free(lock, 1 if deadline == 0 else 4096)
    if taken != 0:
        return 0 if taken > 0 else -1
    m = load_ptr(lock, 16)
    c = load_ptr(lock, 24)
    vthread = _pin_current_vthread(cstr("threading.Lock.acquire"))
    if pcc_mutex_lock(m) != 0:
        _unpin_current_vthread(vthread)
        return -1
    result: int = 0
    while load_i64(lock, 32) != 0 and result == 0:
        result = _wait_until(c, m, deadline)
    if result == 0:
        store_i64(lock, 32, 1)
    if result >= 0 and pcc_mutex_unlock(m) != 0:
        result = -1
    _unpin_current_vthread(vthread)
    return result


@c_abi_export("py_threading_lock_acquire")
def py_threading_lock_acquire(lock) -> int:
    if _has_tag(lock, PY_TYPE_THREAD_LOCK) == 0:
        return _call_method(lock, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(lock) or is_tagged_int(lock):
        return -1
    return _lock_acquire_until(lock, -1)


@c_abi_export("py_threading_lock_reinit")
def py_threading_lock_reinit(lock) -> int:
    """Make a Lock or RLock free, whoever has it: in the new process of a fork
    that may be a thread which is not there."""
    if _is_lock_object(lock) == 0:
        return -1
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    store_i64(lock, 32, 0)
    if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_THREAD_RLOCK:
        store_i64(lock, 24, 0)
        _waiter_wake_one(lock, 48, 56)
        pcc_cond_signal(load_ptr(lock, 40))
    else:
        _waiter_wake_one(lock, 40, 48)
        pcc_cond_signal(load_ptr(lock, 24))
    return pcc_mutex_unlock(m)


def _is_lock_object(lock) -> int:
    if ptr_is_null(lock) or is_tagged_int(lock):
        return 0
    tag: int = load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_THREAD_LOCK or tag == PY_TYPE_THREAD_RLOCK:
        return 1
    return 0


@c_abi_export("py_threading_lock_acquire_args")
def py_threading_lock_acquire_args(lock, blocking, timeout) -> int:
    """Lock.acquire / RLock.acquire(blocking=True, timeout=-1): 0 acquired,
    1 not acquired, -1 with the exception raised."""
    if _is_lock_object(lock) == 0:
        return _call_method(lock, cstr("acquire"), blocking, timeout, cstr("timeout"), 1)
    # Argument conversion may run __bool__/__float__ and collect; the one
    # collector never moves these raw operands.
    deadline = stack_alloc(8)
    converted: int = _lock_acquire_deadline(blocking, timeout, deadline)
    result: int = -1
    if converted == 0:
        if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_THREAD_RLOCK:
            result = _rlock_acquire_until(lock, load_i64(deadline, 0))
        else:
            result = _lock_acquire_until(lock, load_i64(deadline, 0))
    return result


@c_abi_export("py_threading_lock_locked")
def py_threading_lock_locked(lock) -> int:
    """Lock.locked() and RLock.locked(): 1 while held, 0 when free, -1 on error.

    Offset 32 is a Lock's held flag and an RLock's recursion count; both are
    written under the mutex at offset 16.
    """
    if _is_lock_object(lock) == 0:
        return _call_flag(lock, cstr("locked"))
    if ptr_is_null(lock) or is_tagged_int(lock):
        return -1
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    held: int = load_i64(lock, 32)
    if pcc_mutex_unlock(m) != 0:
        return -1
    return 1 if held != 0 else 0


@c_abi_export("py_threading_lock_acquire_vthread")
def py_threading_lock_acquire_vthread(lock) -> int:
    if _has_tag(lock, PY_TYPE_THREAD_LOCK) == 0:
        return _call_method(lock, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(lock):
        return -1
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return py_threading_lock_acquire(lock)
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        py_decref_extern(vthread)
        return -1
    _waiter_remove(lock, 40, 48, vthread)
    if load_i64(lock, 32) == 0:
        store_i64(lock, 32, 1)
        pcc_mutex_unlock(m)
        py_decref_extern(vthread)
        return 0
    if _waiter_enqueue(lock, 40, 48, vthread) != 0:
        pcc_mutex_unlock(m)
        py_decref_extern(vthread)
        return -1
    result = py_virtual_thread_park(vthread)
    if result != 0:
        _waiter_remove(lock, 40, 48, vthread)
    pcc_mutex_unlock(m)
    py_decref_extern(vthread)
    return 1 if result == 0 else -1


@c_abi_export("py_threading_acquire_wait_cancel")
def py_threading_acquire_wait_cancel(resource) -> int:
    """Abandon the current task's pending acquire or event wait.

    If a notified task is closed before it can reacquire, pass availability
    to another waiter. An event wakes all its waiters, so leaving its list is
    enough; a stale entry would wake a later wait of the task's cleanup.
    Preserve the caller's pending exception throughout.
    """
    if ptr_is_null(resource) or is_tagged_int(resource):
        return -1
    tag: int = load_i32(resource, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    head_offset: int = 40
    tail_offset: int = 48
    cond_offset: int = 24
    if tag == PY_TYPE_THREAD_RLOCK:
        head_offset = 48
        tail_offset = 56
        cond_offset = 40
    elif tag != PY_TYPE_THREAD_LOCK and tag != PY_TYPE_THREAD_SEMAPHORE and tag != PY_TYPE_THREAD_EVENT:
        return -1
    current = _current_vthread()
    mutex = load_ptr(resource, 16)
    if pcc_mutex_lock(mutex) != 0:
        py_decref_extern(current)
        return -1
    if ptr_is_null(current) == 0:
        _waiter_remove(resource, head_offset, tail_offset, current)
    state: int = load_i64(resource, 32)
    available: int = 1 if state == 0 else 0
    if tag == PY_TYPE_THREAD_SEMAPHORE:
        available = 1 if state > 0 else 0
    elif tag == PY_TYPE_THREAD_EVENT:
        available = 0
    if available != 0:
        _waiter_wake_one(resource, head_offset, tail_offset)
        pcc_cond_signal(load_ptr(resource, cond_offset))
    result: int = pcc_mutex_unlock(mutex)
    py_decref_extern(current)
    return result


@c_abi_export("py_threading_lock_release")
def py_threading_lock_release(lock) -> int:
    if _has_tag(lock, PY_TYPE_THREAD_LOCK) == 0:
        return _call_method(lock, cstr("release"), null(), null(), cstr(""), 0)
    if ptr_is_null(lock):
        return -1
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    if load_i64(lock, 32) == 0:
        pcc_mutex_unlock(m)
        py_raise_owned(py_exc_new(7, cstr("release unlocked lock")))
        return -1
    # A wake is a notification, not ownership. Reserving the released lock
    # for a queued vthread can deadlock its only carrier when that carrier
    # enters a synchronous acquire before the queued task resumes.
    store_i64(lock, 32, 0)
    woken = _waiter_wake_one(lock, 40, 48)
    if woken < 0:
        pcc_mutex_unlock(m)
        return -1
    pcc_cond_signal(load_ptr(lock, 24))
    return pcc_mutex_unlock(m)


@c_abi_export("py_dealloc_thread_lock")
def py_dealloc_thread_lock(lock) -> None:
    if ptr_is_null(lock):
        return
    _waiters_clear(lock, 40, 48)
    pcc_cond_free(load_ptr(lock, 24))
    pcc_mutex_free(load_ptr(lock, 16))
    pcc_gc_free_object_memory(lock)


# RLock (PyThreadRLockObject): header, mutex@16, owner@24, recursion
# depth@32, cond@40, parked virtual-thread FIFO head@48/tail@56 (64 bytes).
# Owner and depth change only under the mutex; a depth above zero means
# held. The final release hands the lock to the oldest parked virtual thread
# (owner and depth set for it) or else clears the owner and signals ``cond``.


def _owner_identity() -> int:
    """The RLock owner of the running code: a virtual thread's negated
    identity, else the OS thread id.

    Carriers are shared and a virtual thread may resume on another one, so
    the carrier's thread id names neither the holder nor the releaser.
    """
    virtual: int = py_virtual_thread_current_identity()
    if virtual != 0:
        return 0 - virtual
    return pcc_current_thread_id()


@c_abi_export("py_threading_state_key")
def py_threading_state_key() -> int:
    """What a module that keeps state per thread finds it by.

    A virtual thread has a key of its own, which no thread before it had, and
    keeps it when it resumes on another carrier. An ordinary thread's key is
    its identifier.
    """
    return _owner_identity()


# What the C API last read of this thread's context variables. The first word
# is 0 after a change; py_capi_contextvar_runtime owns the rest.
define_thread_local_i64_block("pcc_context_cache", 13)


@c_abi_export("py_context_cache")
def py_context_cache():
    """The calling thread's cache, or NULL in a virtual thread: its carrier
    also runs others, and it can change its context on another carrier."""
    if py_virtual_thread_current_identity() != 0:
        return null()
    return global_addr("pcc_context_cache")


@c_abi_export("py_context_changed")
def py_context_changed(kept) -> None:
    """Empty the calling thread's cache, whose values are borrowed. _contextvars
    calls this after it changed the thread's current context, or which context
    that is. ``kept`` is what it took out, so that this lives until here."""
    store_i64(global_addr("pcc_context_cache"), 0, 0)


@c_abi_export("py_threading_rlock_new")
def py_threading_rlock_new():
    lock = _alloc_obj(PY_TYPE_THREAD_RLOCK, 64)
    if ptr_is_null(lock):
        return lock
    mutex = pcc_mutex_new()
    cond = pcc_cond_new()
    if ptr_is_null(mutex) or ptr_is_null(cond):
        pcc_cond_free(cond)
        pcc_mutex_free(mutex)
        pcc_gc_free_object_memory(lock)
        return null()
    store_ptr(lock, 16, mutex)
    store_i64(lock, 24, 0)
    store_i64(lock, 32, 0)
    store_ptr(lock, 40, cond)
    store_ptr(lock, 48, null())
    store_ptr(lock, 56, null())
    return lock


def _rlock_acquire_until(lock, deadline: int) -> int:
    """Take an RLock: 0 acquired (or re-entered), 1 when ``deadline`` passed
    first, -1 on a primitive failure."""
    owner: int = _owner_identity()
    m = load_ptr(lock, 16)
    c = load_ptr(lock, 40)
    vthread = _pin_current_vthread(cstr("threading.RLock.acquire"))
    if pcc_mutex_lock(m) != 0:
        _unpin_current_vthread(vthread)
        return -1
    result: int = 0
    if load_i64(lock, 32) > 0 and load_i64(lock, 24) == owner:
        store_i64(lock, 32, load_i64(lock, 32) + 1)
    else:
        while load_i64(lock, 32) > 0 and result == 0:
            result = _wait_until(c, m, deadline)
        if result == 0:
            store_i64(lock, 24, owner)
            store_i64(lock, 32, 1)
    if result >= 0 and pcc_mutex_unlock(m) != 0:
        result = -1
    _unpin_current_vthread(vthread)
    return result


@c_abi_export("py_threading_rlock_acquire")
def py_threading_rlock_acquire(lock) -> int:
    if _has_tag(lock, PY_TYPE_THREAD_RLOCK) == 0:
        return _call_method(lock, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(lock) or is_tagged_int(lock):
        return -1
    return _rlock_acquire_until(lock, -1)


@c_abi_export("py_threading_rlock_release")
def py_threading_rlock_release(lock) -> int:
    """RLock.release(): 0, or -1 with RuntimeError raised unless the calling
    thread owns the lock."""
    if _has_tag(lock, PY_TYPE_THREAD_RLOCK) == 0:
        return _call_method(lock, cstr("release"), null(), null(), cstr(""), 0)
    if ptr_is_null(lock) or is_tagged_int(lock):
        return -1
    owner: int = _owner_identity()
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    depth: int = load_i64(lock, 32)
    if depth <= 0 or load_i64(lock, 24) != owner:
        pcc_mutex_unlock(m)
        py_raise_owned(py_exc_new(7, cstr("cannot release un-acquired lock")))
        return -1
    depth = depth - 1
    store_i64(lock, 32, depth)
    if depth == 0:
        store_i64(lock, 24, 0)
        _waiter_wake_one(lock, 48, 56)
        pcc_cond_signal(load_ptr(lock, 40))
    return pcc_mutex_unlock(m)


@c_abi_export("py_threading_rlock_acquire_vthread")
def py_threading_rlock_acquire_vthread(lock) -> int:
    """RLock.acquire() in a resumable frame: 0 acquired or re-entered, 1
    parked until notified to retry acquisition, -1 failure.

    Outside a virtual thread it is the blocking acquire.
    """
    if _has_tag(lock, PY_TYPE_THREAD_RLOCK) == 0:
        return _call_method(lock, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(lock) or is_tagged_int(lock):
        return -1
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return py_threading_rlock_acquire(lock)
    me: int = 0 - load_i64(vthread, PYVIRTUALTHREADOBJECT_IDENTITY_OFFSET)
    m = load_ptr(lock, 16)
    if pcc_mutex_lock(m) != 0:
        py_decref_extern(vthread)
        return -1
    _waiter_remove(lock, 48, 56, vthread)
    result: int = 0
    depth: int = load_i64(lock, 32)
    if depth > 0 and load_i64(lock, 24) == me:
        store_i64(lock, 32, depth + 1)
    elif depth == 0:
        store_i64(lock, 24, me)
        store_i64(lock, 32, 1)
    elif _waiter_enqueue(lock, 48, 56, vthread) != 0:
        result = -1
    elif py_virtual_thread_park(vthread) == 0:
        result = 1
    else:
        _waiter_remove(lock, 48, 56, vthread)
        result = -1
    pcc_mutex_unlock(m)
    py_decref_extern(vthread)
    return result


@c_abi_export("py_dealloc_thread_rlock")
def py_dealloc_thread_rlock(lock) -> None:
    if ptr_is_null(lock) or is_tagged_int(lock):
        return
    _waiters_clear(lock, 48, 56)
    pcc_cond_free(load_ptr(lock, 40))
    pcc_mutex_free(load_ptr(lock, 16))
    pcc_gc_free_object_memory(lock)


@c_abi_export("py_threading_event_new")
def py_threading_event_new():
    # header, mutex, cond, flag, waiter-head, waiter-tail
    o = _alloc_obj(PY_TYPE_THREAD_EVENT, 56)
    if ptr_is_null(o):
        return o
    m = pcc_mutex_new()
    c = pcc_cond_new()
    if ptr_is_null(m) or ptr_is_null(c):
        pcc_mutex_free(m)
        pcc_cond_free(c)
        pcc_gc_free_object_memory(o)
        return null()
    store_ptr(o, 16, m)
    store_ptr(o, 24, c)
    store_i64(o, 32, 0)
    store_ptr(o, 40, null())
    store_ptr(o, 48, null())
    return o


@c_abi_export("py_threading_event_set")
def py_threading_event_set(event) -> int:
    if _has_tag(event, PY_TYPE_THREAD_EVENT) == 0:
        return _call_method(event, cstr("set"), null(), null(), cstr(""), 0)
    if ptr_is_null(event):
        return -1
    m = load_ptr(event, 16)
    c = load_ptr(event, 24)
    if pcc_mutex_lock(m) != 0:
        return -1
    store_i64(event, 32, 1)
    _waiter_wake_all(event, 40, 48)
    pcc_cond_broadcast(c)
    return pcc_mutex_unlock(m)


@c_abi_export("py_threading_event_clear")
def py_threading_event_clear(event) -> int:
    if _has_tag(event, PY_TYPE_THREAD_EVENT) == 0:
        return _call_method(event, cstr("clear"), null(), null(), cstr(""), 0)
    if ptr_is_null(event):
        return -1
    m = load_ptr(event, 16)
    if pcc_mutex_lock(m) != 0:
        return -1
    store_i64(event, 32, 0)
    return pcc_mutex_unlock(m)


@c_abi_export("py_threading_event_is_set")
def py_threading_event_is_set(event) -> int:
    if _has_tag(event, PY_TYPE_THREAD_EVENT) == 0:
        return _call_flag(event, cstr("is_set"))
    if ptr_is_null(event):
        return 0
    return 1 if load_i64(event, 32) != 0 else 0


def _event_wait_until(event, deadline: int) -> int:
    """0 once the flag is set, 1 when ``deadline`` passed first, -1 failure."""
    m = load_ptr(event, 16)
    c = load_ptr(event, 24)
    vthread = _pin_current_vthread(cstr("threading.Event.wait"))
    if pcc_mutex_lock(m) != 0:
        _unpin_current_vthread(vthread)
        return -1
    result: int = 0
    while load_i64(event, 32) == 0 and result == 0:
        result = _wait_until(c, m, deadline)
    if result >= 0 and pcc_mutex_unlock(m) != 0:
        result = -1
    _unpin_current_vthread(vthread)
    return result


@c_abi_export("py_threading_event_wait")
def py_threading_event_wait(event) -> int:
    if _has_tag(event, PY_TYPE_THREAD_EVENT) == 0:
        return _call_method(event, cstr("wait"), null(), null(), cstr(""), 0)
    if ptr_is_null(event) or is_tagged_int(event):
        return -1
    return _event_wait_until(event, -1)


@c_abi_export("py_threading_event_wait_args")
def py_threading_event_wait_args(event, timeout) -> int:
    """Event.wait(timeout=None): 0 when the flag is set, 1 when the timeout
    passed first, -1 with the exception raised."""
    if _has_tag(event, PY_TYPE_THREAD_EVENT) == 0:
        return _call_method(event, cstr("wait"), timeout, null(), cstr(""), 1)
    if ptr_is_null(event) or is_tagged_int(event):
        return -1
    # CPython returns a set flag before it looks at the timeout.
    if atomic_load_i64(event, 32, "acquire") != 0:
        return 0
    deadline: int = _condition_deadline(timeout)
    result: int = -1
    if deadline != -2:
        result = _event_wait_until(event, deadline)
    return result


@c_abi_export("py_threading_event_wait_vthread")
def py_threading_event_wait_vthread(event) -> int:
    if _has_tag(event, PY_TYPE_THREAD_EVENT) == 0:
        return _call_method(event, cstr("wait"), null(), null(), cstr(""), 0)
    if ptr_is_null(event):
        return -1
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return py_threading_event_wait(event)
    m = load_ptr(event, 16)
    if pcc_mutex_lock(m) != 0:
        py_decref_extern(vthread)
        return -1
    if load_i64(event, 32) != 0:
        pcc_mutex_unlock(m)
        py_decref_extern(vthread)
        return 0
    if _waiter_enqueue(event, 40, 48, vthread) != 0:
        pcc_mutex_unlock(m)
        py_decref_extern(vthread)
        return -1
    result = py_virtual_thread_park(vthread)
    pcc_mutex_unlock(m)
    py_decref_extern(vthread)
    return 1 if result == 0 else -1


@c_abi_export("py_dealloc_thread_event")
def py_dealloc_thread_event(event) -> None:
    if ptr_is_null(event):
        return
    _waiters_clear(event, 40, 48)
    pcc_cond_free(load_ptr(event, 24))
    pcc_mutex_free(load_ptr(event, 16))
    pcc_gc_free_object_memory(event)


# Condition: header, guard mutex@16, cond@24, waiter FIFO head@32/tail@40 and
# the owned Lock or RLock the program holds around wait and notify@48 (56
# bytes). The guard protects only the FIFO. Code that takes both holds the
# lock first; a waiter enqueues under the guard before it releases the lock.


def _condition_of_other_lock(lock):
    cls = _sync_class(_SYNC_CONDITION)
    if ptr_is_null(cls):
        py_raise_owned(py_exc_new(11, cstr("threading.Condition supports only the locks of threading.Lock and threading.RLock")))
        return null()
    result = null()
    args = py_tuple_new(1)
    if not ptr_is_null(args):
        py_tuple_set_item(args, 0, lock)
        result = py_obj_call(cls, args, null())
        py_decref_extern(args)
    py_decref_extern(cls)
    return result


@c_abi_export("py_threading_condition_new")
def py_threading_condition_new(lock):
    if _is_none_or_omitted(lock) != 0:
        lock = py_threading_rlock_new()
        if ptr_is_null(lock):
            return null()
    elif _is_lock_object(lock) != 0:
        py_incref_extern(lock)
    else:
        # The threading module's class works over any object with acquire()
        # and release().
        return _condition_of_other_lock(lock)
    o = _alloc_obj(PY_TYPE_THREAD_CONDITION, 56)
    m = pcc_mutex_new()
    c = pcc_cond_new()
    if ptr_is_null(o) or ptr_is_null(m) or ptr_is_null(c):
        pcc_mutex_free(m)
        pcc_cond_free(c)
        if ptr_is_null(o) == 0:
            pcc_gc_free_object_memory(o)
        py_decref_extern(lock)
        return null()
    store_ptr(o, 16, m)
    store_ptr(o, 24, c)
    store_ptr(o, 32, null())
    store_ptr(o, 40, null())
    store_ptr(o, 48, lock)
    return o


@c_abi_export("py_threading_condition_acquire")
def py_threading_condition_acquire(cond) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(cond) or is_tagged_int(cond):
        return -1
    return _condition_lock_acquire(load_ptr(cond, 48))


@c_abi_export("py_threading_condition_acquire_args")
def py_threading_condition_acquire_args(cond, blocking, timeout) -> int:
    """acquire(blocking=True, timeout=-1) of the condition's lock."""
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("acquire"), blocking, timeout, cstr("timeout"), 1)
    if ptr_is_null(cond) or is_tagged_int(cond):
        return -1
    return py_threading_lock_acquire_args(load_ptr(cond, 48), blocking, timeout)


@c_abi_export("py_threading_condition_release")
def py_threading_condition_release(cond) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("release"), null(), null(), cstr(""), 0)
    if ptr_is_null(cond) or is_tagged_int(cond):
        return -1
    lock = load_ptr(cond, 48)
    if load_i32(lock, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_THREAD_RLOCK:
        return py_threading_rlock_release(lock)
    return py_threading_lock_release(lock)


@c_abi_export("py_threading_condition_locked")
def py_threading_condition_locked(cond) -> int:
    """Condition.locked(): 1 while its lock is held, 0 when free, -1 on error."""
    if ptr_is_null(cond) or is_tagged_int(cond):
        return -1
    return py_threading_lock_locked(load_ptr(cond, 48))


@c_abi_export("py_threading_condition_wait")
def py_threading_condition_wait(cond) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("wait"), null(), null(), cstr(""), 0)
    return _condition_wait(cond, global_load_ptr("py_None"), 0)


@c_abi_export("py_threading_condition_wait_timeout")
def py_threading_condition_wait_timeout(cond, timeout) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("wait"), timeout, null(), cstr(""), 2)
    return _condition_wait(cond, timeout, 0)


@c_abi_export("py_threading_condition_wait_vthread")
def py_threading_condition_wait_vthread(cond) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("wait"), null(), null(), cstr(""), 0)
    return _condition_wait(cond, global_load_ptr("py_None"), 1)


@c_abi_export("py_threading_condition_wait_vthread_timeout")
def py_threading_condition_wait_vthread_timeout(cond, timeout) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("wait"), timeout, null(), cstr(""), 2)
    return _condition_wait(cond, timeout, 1)


@c_abi_export("py_threading_condition_wait_for")
def py_threading_condition_wait_for(cond, predicate, timeout):
    """Condition.wait_for(predicate, timeout=None): the last value of
    ``predicate()`` (NEW), or NULL with the exception raised."""
    if ptr_is_null(cond) or is_tagged_int(cond):
        return null()
    arguments = py_tuple_new(0)
    if ptr_is_null(arguments):
        return null()
    deadline: int = -2
    result = py_obj_call_sync(predicate, arguments, null())
    while ptr_is_null(result) == 0:
        truth: int = py_obj_truthy(result)
        waited: int = 0
        if py_err_occurred() != 0:
            waited = -1
        elif truth == 0:
            if deadline == -2:
                deadline = _condition_deadline(timeout)
                waited = -1 if deadline == -2 else 1
            elif deadline < 0 or pcc_runtime_monotonic_us() < deadline:
                waited = 1
        if waited == 0:
            break
        py_decref_extern(result)
        result = null()
        if waited > 0 and _condition_wait_until(cond, null(), deadline, 0) >= 0:
            result = py_obj_call_sync(predicate, arguments, null())
    py_decref_extern(arguments)
    return result


@c_abi_export("py_threading_condition_wait_resume")
def py_threading_condition_wait_resume(cond) -> int:
    """Continue a parked wait whose caller holds the lock again: 0 notified,
    2 timed out, both with the lock at its former depth, 1 parked again with
    the lock released, -1 failure."""
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return -1
    lock = load_ptr(cond, 48)
    guard = load_ptr(cond, 16)
    if pcc_mutex_lock(guard) != 0:
        py_decref_extern(vthread)
        return -1
    result: int = 0
    depth: int = 1
    node = _condition_vm_node(cond, vthread)
    if ptr_is_null(node) == 0:
        depth = load_i64(node, 32)
        # The timer cannot masquerade as notify: an entry with a positive
        # depth is still our waiter.
        if depth > 0:
            state: int = load_i64(node, 24)
            deadline: int = -1 if state == 0 else state - 2
            if deadline >= 0 and pcc_runtime_monotonic_us() >= deadline:
                result = 2
            elif _condition_vm_park(vthread, deadline) == 0:
                result = 1 if _lock_release_save(lock) > 0 else -1
            else:
                result = -1
        else:
            depth = 0 - depth
        if result != 1:
            _condition_unlink(cond, node)
            _condition_retire(node)
            if result != 0:
                py_virtual_thread_cancel_timer(vthread)
    if pcc_mutex_unlock(guard) != 0:
        result = -1
    if result != 1 and _lock_restore_depth(lock, depth) != 0:
        result = -1
    py_decref_extern(vthread)
    return result


@c_abi_export("py_threading_condition_wait_cancel")
def py_threading_condition_wait_cancel(cond) -> int:
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return -1
    guard = load_ptr(cond, 16)
    if pcc_mutex_lock(guard) != 0:
        py_decref_extern(vthread)
        return -1
    depth: int = 1
    node = _condition_vm_node(cond, vthread)
    if ptr_is_null(node) == 0:
        depth = load_i64(node, 32)
        _condition_unlink(cond, node)
        _condition_retire(node)
        py_virtual_thread_cancel_timer(vthread)
        if depth < 0:
            # The task ends without using its notification: pass it on.
            depth = 0 - depth
            _condition_wake_one(cond)
    pcc_mutex_unlock(guard)
    py_decref_extern(vthread)
    # Condition.wait restores the lock even when an injected exception ends
    # the wait; the caller's normal with/finally path owns its release.
    return _lock_acquire_restore(load_ptr(cond, 48), depth)


def _condition_notify(cond, count: int) -> int:
    """Wake the ``count`` oldest waiters, all of them when it is negative."""
    if ptr_is_null(cond) or is_tagged_int(cond):
        return -1
    if _condition_require_owned(cond, cstr("cannot notify on un-acquired lock")) != 0:
        return -1
    guard = load_ptr(cond, 16)
    if pcc_mutex_lock(guard) != 0:
        return -1
    woken: int = 1
    while count != 0 and woken > 0:
        woken = _condition_wake_one(cond)
        count = count - 1
    if pcc_mutex_unlock(guard) != 0:
        return -1
    return 0 if woken >= 0 else -1


@c_abi_export("py_threading_condition_notify")
def py_threading_condition_notify(cond) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("notify"), null(), null(), cstr(""), 0)
    return _condition_notify(cond, 1)


@c_abi_export("py_threading_condition_notify_args")
def py_threading_condition_notify_args(cond, n) -> int:
    """Condition.notify(n=1): 0, or -1 with the exception raised."""
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("notify"), n, null(), cstr(""), 0)
    count: int = 1
    if ptr_is_null(n) == 0:
        positive: int = py_obj_gt(n, py_int_from_i64(0))
        if py_err_occurred() != 0:
            return -1
        count = 0
        if positive != 0:
            if is_tagged_int(n):
                count = untag_int(n)
            elif load_i32(n, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BOOL:
                count = 1
            elif load_i32(n, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_INT:
                count = -1  # more than there can be waiters
            else:
                py_raise_type_named_error(cstr("notify() counts are ints in pcc, not "), n, cstr(""))
                return -1
    return _condition_notify(cond, count)


@c_abi_export("py_threading_condition_notify_all")
def py_threading_condition_notify_all(cond) -> int:
    if _has_tag(cond, PY_TYPE_THREAD_CONDITION) == 0:
        return _call_method(cond, cstr("notify_all"), null(), null(), cstr(""), 0)
    return _condition_notify(cond, -1)


@c_abi_export("py_dealloc_thread_condition")
def py_dealloc_thread_condition(cond) -> None:
    if ptr_is_null(cond):
        return
    lock = load_ptr(cond, 48)
    _waiters_clear(cond, 32, 40)
    pcc_cond_free(load_ptr(cond, 24))
    pcc_mutex_free(load_ptr(cond, 16))
    pcc_gc_free_object_memory(cond)
    py_decref_extern(lock)


# Semaphore and BoundedSemaphore: header, mutex@16, cond@24, value@32,
# waiter-head@40, waiter-tail@48, bound@56 (the BoundedSemaphore initial
# value, -1 when unbounded; 64 bytes).


def _semaphore_alloc(initial: int, bound: int):
    o = _alloc_obj(PY_TYPE_THREAD_SEMAPHORE, 64)
    if ptr_is_null(o):
        return o
    m = pcc_mutex_new()
    c = pcc_cond_new()
    if ptr_is_null(m) or ptr_is_null(c):
        pcc_mutex_free(m)
        pcc_cond_free(c)
        pcc_gc_free_object_memory(o)
        return null()
    store_ptr(o, 16, m)
    store_ptr(o, 24, c)
    store_i64(o, 32, initial)
    store_ptr(o, 40, null())
    store_ptr(o, 48, null())
    store_i64(o, 56, bound)
    return o


@c_abi_export("py_threading_semaphore_new")
def py_threading_semaphore_new(initial: int):
    if initial < 0:
        initial = 0
    return _semaphore_alloc(initial, -1)


def _semaphore_count(value, out) -> int:
    """out[0] = the int count ``value``; 0, or -1 with TypeError raised."""
    if is_tagged_int(value):
        store_i64(out, 0, untag_int(value))
        return 0
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BOOL:
        store_i64(out, 0, 1 if ptr_eq(value, global_load_ptr("py_True")) else 0)
        return 0
    py_raise_type_named_error(
        cstr("threading semaphore counts are machine ints in pcc, not "), value, cstr("")
    )
    return -1


@c_abi_export("py_threading_semaphore_new_args")
def py_threading_semaphore_new_args(value, bounded: int):
    """Semaphore(value=1) / BoundedSemaphore(value=1): a NEW semaphore, or
    NULL with ValueError for a negative value (CPython's ``value < 0``)."""
    initial: int = 1
    if ptr_is_null(value) == 0:
        negative: int = py_obj_lt(value, py_int_from_i64(0))
        if py_err_occurred() != 0:
            return null()
        if negative != 0:
            py_raise_owned(py_exc_new(2, cstr("semaphore initial value must be >= 0")))
            return null()
        count = stack_alloc(8)
        if _semaphore_count(value, count) != 0:
            return null()
        initial = load_i64(count, 0)
    bound: int = -1
    if bounded != 0:
        bound = initial
    return _semaphore_alloc(initial, bound)


def _semaphore_acquire_until(sem, deadline: int) -> int:
    """Take one unit: 0 acquired, 1 when ``deadline`` passed first, -1 failure."""
    m = load_ptr(sem, 16)
    c = load_ptr(sem, 24)
    vthread = _pin_current_vthread(cstr("threading.Semaphore.acquire"))
    if pcc_mutex_lock(m) != 0:
        _unpin_current_vthread(vthread)
        return -1
    result: int = 0
    while load_i64(sem, 32) <= 0 and result == 0:
        result = _wait_until(c, m, deadline)
    if result == 0:
        store_i64(sem, 32, load_i64(sem, 32) - 1)
    if result >= 0 and pcc_mutex_unlock(m) != 0:
        result = -1
    _unpin_current_vthread(vthread)
    return result


@c_abi_export("py_threading_semaphore_acquire")
def py_threading_semaphore_acquire(sem) -> int:
    if _has_tag(sem, PY_TYPE_THREAD_SEMAPHORE) == 0:
        return _call_method(sem, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(sem) or is_tagged_int(sem):
        return -1
    return _semaphore_acquire_until(sem, -1)


def _semaphore_deadline(timeout) -> int:
    """Semaphore.acquire's ``endtime = _time() + timeout`` as a monotonic
    deadline in us (0 when already elapsed), or -2 with the error raised."""
    now_us: int = pcc_runtime_monotonic_us()
    ns = stack_alloc(8)
    if _is_real_number(timeout) != 0:
        builtin_seconds: float = py_float_to_f64(timeout)
        if builtin_seconds < 0.0:
            # CPython's Condition.wait does not convert a negative wait to
            # PyTime_t. Finite seconds and a float's -inf thus try once. An
            # overlarge Python int converted to -inf must still overflow.
            if builtin_seconds >= -1.7976931348623157e308:
                return 0
            if (
                is_tagged_int(timeout) == 0
                and load_i32(timeout, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FLOAT
            ):
                return 0
        if _seconds_ns(builtin_seconds, ns) != 0:
            return -2
        return _deadline_after_ns(load_i64(ns, 0))
    now_seconds: float = float(now_us) / 1000000.0
    start = py_float_from_f64(now_seconds)
    if ptr_is_null(start):
        return -2
    end = py_obj_add(start, timeout)
    py_decref_extern(start)
    if ptr_is_null(end):
        return -2
    seconds = stack_alloc(8)
    converted: int = _real_seconds(end, seconds)
    py_decref_extern(end)
    if converted != 0:
        return -2
    if _seconds_ns(load_f64(seconds, 0) - now_seconds, ns) != 0:
        return -2
    return _deadline_after_ns(load_i64(ns, 0))


@c_abi_export("py_threading_semaphore_acquire_args")
def py_threading_semaphore_acquire_args(sem, blocking, timeout) -> int:
    """Semaphore.acquire(blocking=True, timeout=None): 0 acquired, 1 not
    acquired, -1 with the exception raised."""
    if _has_tag(sem, PY_TYPE_THREAD_SEMAPHORE) == 0:
        return _call_method(sem, cstr("acquire"), blocking, timeout, cstr("timeout"), 1)
    if ptr_is_null(sem) or is_tagged_int(sem):
        return -1
    result: int = -1
    wait: int = _blocking_flag(blocking)
    timed: int = 1 - _is_none_or_omitted(timeout)
    if wait == 0 and timed != 0:
        py_raise_owned(py_exc_new(2, cstr("can't specify timeout for non-blocking acquire")))
    elif wait == 0:
        result = _semaphore_acquire_until(sem, 0)
    elif wait > 0 and timed == 0:
        result = _semaphore_acquire_until(sem, -1)
    elif wait > 0:
        # CPython computes the end time only once the value is zero.
        result = _semaphore_acquire_until(sem, 0)
        if result == 1:
            deadline: int = _semaphore_deadline(timeout)
            result = -1
            if deadline != -2:
                result = _semaphore_acquire_until(sem, deadline)
    return result


@c_abi_export("py_threading_semaphore_acquire_vthread")
def py_threading_semaphore_acquire_vthread(sem) -> int:
    if _has_tag(sem, PY_TYPE_THREAD_SEMAPHORE) == 0:
        return _call_method(sem, cstr("acquire"), null(), null(), cstr(""), 0)
    if ptr_is_null(sem):
        return -1
    vthread = _current_vthread()
    if ptr_is_null(vthread):
        return py_threading_semaphore_acquire(sem)
    m = load_ptr(sem, 16)
    if pcc_mutex_lock(m) != 0:
        py_decref_extern(vthread)
        return -1
    _waiter_remove(sem, 40, 48, vthread)
    value = load_i64(sem, 32)
    if value > 0:
        store_i64(sem, 32, value - 1)
        pcc_mutex_unlock(m)
        py_decref_extern(vthread)
        return 0
    if _waiter_enqueue(sem, 40, 48, vthread) != 0:
        pcc_mutex_unlock(m)
        py_decref_extern(vthread)
        return -1
    result = py_virtual_thread_park(vthread)
    if result != 0:
        _waiter_remove(sem, 40, 48, vthread)
    pcc_mutex_unlock(m)
    py_decref_extern(vthread)
    return 1 if result == 0 else -1


def _semaphore_release_count(sem, n: int) -> int:
    """Release ``n`` units and notify waiters to retry their acquisition.
    0, or -1 with ValueError raised past a BoundedSemaphore's bound."""
    m = load_ptr(sem, 16)
    c = load_ptr(sem, 24)
    if pcc_mutex_lock(m) != 0:
        return -1
    bound: int = load_i64(sem, 56)
    if bound >= 0 and load_i64(sem, 32) + n > bound:
        pcc_mutex_unlock(m)
        py_raise_owned(py_exc_new(2, cstr("Semaphore released too many times")))
        return -1
    released: int = 0
    while released < n:
        store_i64(sem, 32, load_i64(sem, 32) + 1)
        woken = _waiter_wake_one(sem, 40, 48)
        if woken < 0:
            pcc_mutex_unlock(m)
            return -1
        released = released + 1
    if n == 1:
        pcc_cond_signal(c)
    else:
        pcc_cond_broadcast(c)
    return pcc_mutex_unlock(m)


@c_abi_export("py_threading_semaphore_release")
def py_threading_semaphore_release(sem) -> int:
    if _has_tag(sem, PY_TYPE_THREAD_SEMAPHORE) == 0:
        return _call_method(sem, cstr("release"), null(), null(), cstr(""), 0)
    if ptr_is_null(sem):
        return -1
    return _semaphore_release_count(sem, 1)


@c_abi_export("py_threading_semaphore_release_args")
def py_threading_semaphore_release_args(sem, n) -> int:
    """Semaphore.release(n=1): 0, or -1 with ValueError raised for n < 1."""
    if _has_tag(sem, PY_TYPE_THREAD_SEMAPHORE) == 0:
        return _call_method(sem, cstr("release"), n, null(), cstr(""), 0)
    if ptr_is_null(sem) or is_tagged_int(sem):
        return -1
    count: int = 1
    if ptr_is_null(n) == 0:
        # ``n < 1`` may run __lt__ and collect: keep the raw receiver in place.
        below: int = py_obj_lt(n, py_int_from_i64(1))
        if py_err_occurred() != 0:
            return -1
        if below != 0:
            py_raise_owned(py_exc_new(2, cstr("n must be one or more")))
            return -1
        converted = stack_alloc(8)
        if _semaphore_count(n, converted) != 0:
            return -1
        count = load_i64(converted, 0)
    return _semaphore_release_count(sem, count)


@c_abi_export("py_dealloc_thread_semaphore")
def py_dealloc_thread_semaphore(sem) -> None:
    if ptr_is_null(sem):
        return
    _waiters_clear(sem, 40, 48)
    pcc_cond_free(load_ptr(sem, 24))
    pcc_mutex_free(load_ptr(sem, 16))
    pcc_gc_free_object_memory(sem)


# PyThreadObject: header@0, handle@16, callable@24, args@32, result@40,
# started@48, joined@56 (0, 2 while the first joiner reaps, 1), finished@64,
# done mutex@72, done cond@80, ident@88, unused word@96 (formerly the
# handoff pin; 104 bytes). The thread running the target sets
# ``finished`` under the done mutex and broadcasts the cond; is_alive()
# reads it on any thread.


def _is_thread(thread) -> int:
    if ptr_is_null(thread) or is_tagged_int(thread):
        return 0
    if load_i32(thread, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_THREAD:
        return 0
    return 1


@c_abi_export("py_threading_thread_new")
def py_threading_thread_new(callable, args):
    o = _alloc_obj(PY_TYPE_THREAD, 104)
    if ptr_is_null(o):
        return o
    done_mutex = pcc_mutex_new()
    done_cond = pcc_cond_new()
    if ptr_is_null(done_mutex) or ptr_is_null(done_cond):
        pcc_cond_free(done_cond)
        pcc_mutex_free(done_mutex)
        pcc_gc_free_object_memory(o)
        return null()
    none = global_load_ptr("py_None")
    callable_value = callable
    if ptr_is_null(callable_value):
        callable_value = none
    args_value = args
    if ptr_is_null(args_value):
        args_value = none
    store_ptr(o, 16, null())
    store_ptr(o, 24, null())
    store_ptr(o, 32, null())
    store_ptr(o, 40, null())
    store_i64(o, 48, 0)
    store_i64(o, 56, 0)
    store_i64(o, 64, 0)
    store_ptr(o, 72, done_mutex)
    store_ptr(o, 80, done_cond)
    store_i64(o, 88, 0)
    store_i64(o, 96, 0)
    pcc_gc_store_ptr(o, ptr_add(o, 24), callable_value)
    pcc_gc_store_ptr(o, ptr_add(o, 32), args_value)
    py_gc_track(o)
    return o


def _thread_invoke_clear(slots, offset: int) -> None:
    pcc_gc_store_root(ptr_add(slots, offset), null())


def _thread_mark_finished(thread) -> None:
    m = load_ptr(thread, 72)
    if pcc_mutex_lock(m) != 0:
        # Joiners wait on this cond; a broken mutex must not strand them.
        pcc_platform_abort()
        return
    atomic_store_i64(thread, 64, 1, "release")
    pcc_cond_broadcast(load_ptr(thread, 80))
    pcc_mutex_unlock(m)


def _thread_invoke(thread) -> None:
    if atomic_load_i64(thread, 64, "acquire") != 0:
        return
    store_i64(thread, 88, pcc_current_thread_id())
    # Every operand that survives the target body has a root and is reloaded.
    slots = stack_alloc(32)
    memset(slots, 0, 32)
    pcc_gc_frame_enter(global_addr("pcc_threading_invoke_frame_map"), slots)
    pcc_gc_store_root(slots, thread)
    callable_obj = pcc_gc_load_ptr(load_ptr(slots, 0), ptr_add(load_ptr(slots, 0), 24))
    pcc_gc_store_root(ptr_add(slots, 8), callable_obj)
    args_obj = pcc_gc_load_ptr(load_ptr(slots, 0), ptr_add(load_ptr(slots, 0), 32))
    pcc_gc_store_root(ptr_add(slots, 16), args_obj)
    callable_obj = load_ptr(slots, 8)
    if ptr_is_null(callable_obj) == 0 and ptr_eq(callable_obj, global_load_ptr("py_None")) == 0:
        result = py_obj_call_sync(callable_obj, load_ptr(slots, 16), null())
        store_ptr(slots, 24, result)
        thread = load_ptr(slots, 0)
        pcc_gc_store_ptr(thread, ptr_add(thread, 40), load_ptr(slots, 24))
    else:
        pcc_gc_store_ptr(load_ptr(slots, 0), ptr_add(load_ptr(slots, 0), 40), global_load_ptr("py_None"))
    # Result is now owned by Thread, before its returned reference is released.
    _thread_invoke_clear(slots, 24)
    _thread_invoke_clear(slots, 16)
    _thread_invoke_clear(slots, 8)
    _thread_mark_finished(load_ptr(slots, 0))
    _thread_invoke_clear(slots, 0)
    pcc_gc_frame_leave(slots)


@c_abi_export("py_threading_thread_main_py")
def py_threading_thread_main(thread):
    if ptr_is_null(thread):
        return null()
    _thread_invoke(thread)
    # Release the start-handoff reference taken before pcc_thread_start.
    # Read the result first: this decref may free the Thread wrapper when
    # the program dropped its last reference right after start().
    result = pcc_gc_load_ptr(thread, ptr_add(thread, 40))
    py_decref_extern(thread)
    return result


@c_abi_export("py_threading_thread_start")
def py_threading_thread_start(thread) -> int:
    """Thread.start(): 0, or -1 with RuntimeError raised."""
    if _is_thread(thread) == 0:
        return -1
    if load_i64(thread, 48) != 0:
        py_raise_owned(py_exc_new(7, cstr("threads can only be started once")))
        return -1
    # The new thread receives a borrowed pointer, so take an owned handoff
    # reference before it starts: ``t = Thread(...); t.start(); t = None``
    # must not free the wrapper before the thread body runs.
    py_incref_extern(thread)
    # The pointer is also raw until the new thread registers and roots it;
    # the one collector never moves the Thread meanwhile.
    if pcc_thread_start(
        ptr_add(thread, 16),
        function_addr("py_threading_thread_main_py"),
        thread,
    ) != 0:
        py_decref_extern(thread)
        py_raise_owned(py_exc_new(7, cstr("can't start new thread")))
        return -1
    store_i64(thread, 48, 1)
    return 0


def _thread_vanished(thread) -> int:
    """Whether a fork left the started thread behind in the old process."""
    handle = load_ptr(thread, 16)
    return 0 if ptr_is_null(handle) else pcc_thread_vanished(handle)


def _thread_wait_finished(thread, deadline: int) -> int:
    """0 once the target finished, 1 when ``deadline`` passed first, -1 failure."""
    if _thread_vanished(thread) != 0:
        return 0
    m = load_ptr(thread, 72)
    c = load_ptr(thread, 80)
    vthread = _pin_current_vthread(cstr("threading.Thread.join"))
    if pcc_mutex_lock(m) != 0:
        _unpin_current_vthread(vthread)
        return -1
    result: int = 0
    while atomic_load_i64(thread, 64, "acquire") == 0 and result == 0:
        result = _wait_until(c, m, deadline)
    if result >= 0 and pcc_mutex_unlock(m) != 0:
        result = -1
    _unpin_current_vthread(vthread)
    return result


def _thread_reap(thread) -> int:
    """Join the finished platform thread exactly once (the first joiner)."""
    if atomic_cas_i64(thread, 56, 0, 2, "acq_rel", "acquire") != 0:
        return 0
    status: int = 0
    handle = load_ptr(thread, 16)
    if ptr_is_null(handle) == 0:
        vthread = _pin_current_vthread(cstr("threading.Thread.join"))
        status = pcc_thread_join(handle, null())
        _unpin_current_vthread(vthread)
        store_ptr(thread, 16, null())
    atomic_store_i64(thread, 56, 1, "release")
    if status != 0:
        return -1
    return 0


@c_abi_export("py_threading_thread_join_args")
def py_threading_thread_join_args(thread, timeout) -> int:
    """Thread.join(timeout=None): 0 once joined or when the timeout passed
    first (is_alive() tells which), -1 with the exception raised."""
    if _is_thread(thread) == 0:
        py_raise_owned(py_exc_new(3, cstr("join() requires a threading.Thread")))
        return -1
    if load_i64(thread, 48) == 0:
        py_raise_owned(py_exc_new(7, cstr("cannot join thread before it is started")))
        return -1
    if atomic_load_i64(thread, 64, "acquire") == 0 and load_i64(thread, 88) == pcc_current_thread_id():
        py_raise_owned(py_exc_new(7, cstr("cannot join current thread")))
        return -1
    deadline: int = -1
    if _is_none_or_omitted(timeout) == 0:
        # CPython: ``timeout = max(timeout, 0)``, then the handle's timed join.
        negative: int = py_obj_gt(py_int_from_i64(0), timeout)
        if py_err_occurred() != 0:
            deadline = -2
        elif negative != 0:
            deadline = 0
        else:
            converted = stack_alloc(8)
            if _timeout_ns(timeout, converted) != 0:
                deadline = -2
            else:
                deadline = _deadline_after_ns(load_i64(converted, 0))
    result: int = -1
    if deadline != -2:
        result = _thread_wait_finished(thread, deadline)
        if result == 0:
            result = _thread_reap(thread)
        elif result == 1:
            result = 0
        if result < 0 and py_err_occurred() == 0:
            py_raise_owned(py_exc_new(7, cstr("thread join failed")))
    return result


@c_abi_export("py_threading_thread_join")
def py_threading_thread_join(thread) -> int:
    return py_threading_thread_join_args(thread, null())


@c_abi_export("py_threading_thread_is_alive")
def py_threading_thread_is_alive(thread) -> int:
    if _is_thread(thread) == 0:
        return 0
    if load_i64(thread, 48) == 0 or load_i64(thread, 56) != 0 or _thread_vanished(thread) != 0:
        return 0
    return 1 if atomic_load_i64(thread, 64, "acquire") == 0 else 0


# Collector-only terminal accounting. Each record belongs to its caller;
# nesting restores the previous record, and no address is read after release.
define_thread_local_ptr_null("pcc_thread_gc_release_watch_py")


@c_abi_export("pcc_thread_gc_release_hold")
def pcc_thread_gc_release_hold(thread) -> int:
    record = stack_alloc(16)
    store_ptr(record, 0, thread)
    store_i64(record, 8, 0)
    previous = global_load_ptr("pcc_thread_gc_release_watch_py")
    global_store_ptr("pcc_thread_gc_release_watch_py", record)
    py_decref_extern(thread)
    global_store_ptr("pcc_thread_gc_release_watch_py", previous)
    return load_i64(record, 8)


@c_abi_export("py_dealloc_thread_thread")
def py_dealloc_thread_thread(thread) -> None:
    if ptr_is_null(thread):
        return
    handle = load_ptr(thread, 16)
    if ptr_is_null(handle) == 0 and load_i64(thread, 56) == 0:
        pcc_thread_detach(handle)
        store_ptr(thread, 16, null())
    py_decref_extern(pcc_gc_load_ptr(thread, ptr_add(thread, 24)))  # callable
    py_decref_extern(pcc_gc_load_ptr(thread, ptr_add(thread, 32)))  # args
    py_decref_extern(pcc_gc_load_ptr(thread, ptr_add(thread, 40)))  # result
    pcc_cond_free(load_ptr(thread, 80))
    pcc_mutex_free(load_ptr(thread, 72))
    watch = global_load_ptr("pcc_thread_gc_release_watch_py")
    if ptr_is_null(watch) == 0 and ptr_eq(load_ptr(watch, 0), thread) != 0:
        store_i64(watch, 8, 1)
    pcc_gc_free_object_memory(thread)
