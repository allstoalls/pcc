"""pthread-backed runtime kernel authored in pcc-Python.

Selected only for an explicit ``PCC_WITH_THREADS=1`` runtime archive.  The
module calls the named pthread ABI directly and keeps the stop-the-world,
thread-registration, join/detach, mutex, condition, and atomic-refcount
contracts formerly mixed into ``pcc_threads.c``.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i64,
    atomic_load_i32,
    atomic_cas_i32,
    atomic_cas_i64,
    atomic_rmw_i64,
    atomic_store_i32,
    atomic_store_i64,
    call_ptr1,
    call_void_ptr2,
    capture_gc_registers,
    define_global_i32,
    define_global_i64,
    define_global_i64_array,
    define_global_null_ptr_array,
    define_global_ptr_null,
    define_thread_local_i32,
    define_thread_local_ptr_null,
    frame_address,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
    target_platform_machine,
)


# The poll flag compiled code and runtime polls read: a running mutator
# must come to a safepoint. Set with the stop request and cleared once
# every other mutator is parked or exited, so the owner's own polls while
# it holds the world take the fast path.
#
# Every poll of every thread reads these two words and only a stop writes
# them. The world counters after them change whenever a thread parks or
# blocks, and the words before them belong to whichever module the linker
# placed there. Keep the poll flags on lines of their own.
define_global_i64_array(
    "pcc_thread_stop_flags_isolation_before",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_global_i32("pcc_thread_stop_requested", 0)
# Whether a stopped-world epoch is active, from the request to the resume;
# registration, blocking leaves and the locked safepoint loop wait on it.
define_global_i32("pcc_thread_world_stop_py", 0)
# How many forks made this process out of the one the program started as.
# Every mutex and condition compares it (_primitive_current).
define_global_i64("pcc_fork_generation_py", 0)
define_global_i64_array(
    "pcc_thread_stop_flags_isolation_after",
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
define_thread_local_i32("pcc_native_thread_identity_token", 0)
define_thread_local_ptr_null("pcc_tls_thread_id_py")
# This thread's lock, lease and stop state in one word, so the object-graph
# lock and the safepoint poll look up a single thread-local (on Darwin each
# lookup is a _tlv_get_addr call, and a graph lock and unlock made seven):
#   bits  0-23  no-park depth            mask 16777215
#   bits 24-47  object-graph lock depth  unit 16777216, mask 281474959933440
#   bit  48     scheduler lock held      281474976710656
#   bit  49     registered               562949953421312
#   bit  50     parked for a stop        1125899906842624
#   bit  51     deferred tripwire        2251799813685248
#   bit  52     owns a graph wait node   4503599627370496
# Only the owning thread reads or writes it.
define_thread_local_ptr_null("pcc_tls_thread_state_py")
define_thread_local_i32("pcc_tls_unregister_in_progress_py", 0)
# 1 while this thread runs under _thread_trampoline, whose exit always
# reaches pcc_thread_unregister_current. A raw pthread the runtime registers
# lazily has no such exit, so per-thread state it publishes elsewhere must
# not outlive its use (py_substrate's exception root).
define_thread_local_i32("pcc_tls_exit_unregisters_py", 0)
define_thread_local_ptr_null("pcc_tls_parked_epoch_py")
define_global_ptr_null("pcc_world_lock_py")
define_global_ptr_null("pcc_world_cond_py")
# A stop's owner waits on a condition of its own until every other mutator
# is parked or exited; parked peers wait on the world condition, for the
# resume alone. The active pointer names the owner's condition while a stop
# is held. Both pointers are protected by the world lock; the ready
# condition lives as long as the world condition.
define_global_ptr_null("pcc_world_ready_cond_py")
define_global_ptr_null("pcc_world_active_ready_cond_py")
define_global_i32("pcc_world_init_state_py", 0)
define_global_i64("pcc_next_thread_id_py", 1)
define_global_i64("pcc_live_thread_count_py", 0)
define_global_i64("pcc_parked_thread_count_py", 0)
define_global_i64("pcc_stop_owner_thread_id_py", 0)
define_global_i64("pcc_stop_epoch_py", 0)
define_global_i64("pcc_stop_depth_py", 0)
define_global_i64("pcc_registration_waiter_count_py", 0)
# Registered mutators that are blocked in a kernel wait ("exited"): a
# stop-the-world counts them as stopped, as Fil-C's handshakes and Go's
# syscall states do, instead of waiting for them to reach a poll.
define_global_i64("pcc_exited_thread_count_py", 0)
# The one thread the newest fork left in this process.
define_global_i64("pcc_fork_survivor_thread_id_py", 0)
define_global_i64("pcc_fork_renewal_lock_py", 0)
# One record per registered mutator, linked under the world lock:
#   0 next, 8 thread id, 16 state (0 running, 1 parked, 2 exited),
#   24 frame pointer whose callers a stack walk visits while not running,
#   32 outermost frame pointer seen at registration,
#   40 1 while parked at an application gate (a poll in compiled program
#      code, where every live managed reference is in a mapped or
#      registered root and is reloaded after the poll); 0 in runtime code.
define_global_ptr_null("pcc_thread_records_head_py")
define_thread_local_ptr_null("pcc_tls_thread_record_py")
# Enabled only by the tracing prototype before managed allocation. Snapshots
# include raw runtime locals which precise application stack maps do not own.
define_global_i32("pcc_thread_conservative_roots_enabled", 0)
# The handle a native root binding answers when the conservative scan
# already roots its slots (_native_slots_conservative): nothing is bound.
define_global_i64("pcc_thread_native_root_stack_handle", 0)
# Layout of the borrowed, thread-owned descriptor in freestanding_process_main.
_PROCESS_MAIN_FRAME: int = 0
_PROCESS_MAIN_LIMIT: int = 8
pcc_process_main_boundary = extern("pcc_process_main_boundary", (), c_ptr)

_THREAD_OUTERMOST_FRAME: int = 32
_THREAD_FRAME_RECORD_BYTES: int = 16
_THREAD_MAX_STACK_SNAPSHOT_BYTES: int = 1073741824
_THREAD_ROOT_DATA: int = 48
_THREAD_ROOT_BYTES: int = 56
_THREAD_ROOT_CAPACITY: int = 64
_THREAD_LOCAL_ROOT_ARENA: int = 72
_THREAD_ROOT_REGISTERS: int = 80
_THREAD_ROOT_REGISTER_BYTES: int = 128
_THREAD_NATIVE_FRAME_HEAD: int = 208
# Where to send this thread a signal, and the address of its innermost
# frame record. faulthandler reads the second from a signal handler.
_THREAD_SYSTEM: int = 216
_THREAD_FRAME_TOP: int = 224
# Not 0 while this thread's collection has let the world go to run finalizers.
_THREAD_RELEASED_DEPTH: int = 232
_THREAD_RECORD_BYTES: int = 240

# Mutexes and conditions have blocks of 128 bytes, more than any platform's
# need. The last word is the generation that made or renewed them.
_PRIMITIVE_GENERATION: int = 120

# The block pcc_thread_start answers.
_HANDLE_GENERATION: int = 40
_HANDLE_THREAD_ID: int = 48
_HANDLE_BYTES: int = 56

# Only contended acquisitions use these cold structures. A context is keyed by
# the actual lock-word address, not a hash bucket: unrelated lock critical
# sections must not acquire an accidental dependency through one wait queue.
# Contexts are immutable after CAS publication except for their atomic tail;
# they live for the process, so a lock address can be looked up without hazards.
define_global_ptr_null("pcc_graph_wait_context_head_py")
define_thread_local_ptr_null("pcc_tls_graph_wait_node_py")

_GRAPH_WAIT_NEXT: i64 = 0
_GRAPH_WAIT_READY: i64 = 8
_GRAPH_WAIT_CONTEXT: i64 = 16
_GRAPH_WAIT_ALLOCATION: i64 = 24
# A waiter's sleep has lines of its own: grants and polls never touch them.
_GRAPH_WAIT_MUTEX: i64 = 128
_GRAPH_WAIT_COND: i64 = 256
# READY is 0 while the waiter polls, 1 when it was handed the lock word, 2
# while it sleeps, and 3 when it was woken as the queue's head, which has to
# take the word itself. Only the waiter writes 2, only its predecessor 1 and 3.
_GRAPH_READY_OWNER: i64 = 1
_GRAPH_READY_ASLEEP: i64 = 2
_GRAPH_READY_HEAD: i64 = 3
# Polls before a waiter gives up its CPU: a few tens of microseconds, the
# price of a sleep and a wakeup. Shorter waits never leave the CPU.
_GRAPH_SPIN_POLLS: i64 = 65536
_GRAPH_NAP_FIRST_NS: i64 = 20000
_GRAPH_NAP_LIMIT_NS: i64 = 1000000
_GRAPH_CONTEXT_WORD: i64 = 0
_GRAPH_CONTEXT_NEXT: i64 = 8
_GRAPH_CONTEXT_TAIL: i64 = 16
_GRAPH_CONTEXT_ALLOCATION: i64 = 24
_GRAPH_QUEUED_BIT: i64 = 4503599627370496

# Per-object container locks (GC0): one 0/1 word per 128-byte stripe (64
# stripes, 8 KiB: 512 stripes cost one worker an L1 miss per transaction),
# chosen by the object's address, so every transaction on one object takes
# the same word and transactions on unrelated objects rarely share one. A holder sets bit 53 (9007199254740992) of the thread state word
# next to its no-park level. The state word is a plain int, so the masks
# below are literals.
define_global_null_ptr_array("pcc_container_lock_stripes", 1024)


pcc_os_thread_create = extern(
    "pcc_os_thread_create", (c_ptr, c_ptr, c_ptr), c_int64
)
pthread_join = extern("pthread_join", (c_ptr, c_ptr), c_int64)
pthread_detach = extern("pthread_detach", (c_ptr,), c_int64)
pthread_mutex_init = extern("pthread_mutex_init", (c_ptr, c_ptr), c_int64)
pthread_mutex_destroy = extern("pthread_mutex_destroy", (c_ptr,), c_int64)
pthread_mutex_trylock = extern("pthread_mutex_trylock", (c_ptr,), c_int64)
pthread_mutex_lock = extern("pthread_mutex_lock", (c_ptr,), c_int64)
pthread_mutex_unlock = extern("pthread_mutex_unlock", (c_ptr,), c_int64)
pthread_cond_init = extern("pthread_cond_init", (c_ptr, c_ptr), c_int64)
pthread_cond_destroy = extern("pthread_cond_destroy", (c_ptr,), c_int64)
pthread_cond_wait = extern("pthread_cond_wait", (c_ptr, c_ptr), c_int64)
pthread_cond_timedwait = extern(
    "pthread_cond_timedwait", (c_ptr, c_ptr, c_ptr), c_int64
)
pthread_cond_signal = extern("pthread_cond_signal", (c_ptr,), c_int64)
pthread_cond_broadcast = extern("pthread_cond_broadcast", (c_ptr,), c_int64)
sched_yield = extern("sched_yield", (), c_int64)
pcc_system_thread_identity = extern("pcc_system_thread_identity", (), c_int64)
pcc_system_thread_signal = extern("pcc_system_thread_signal", (c_int64, c_int64), c_int64)
py_frame_top_address = extern("py_frame_top_address", (), c_ptr)
pcc_platform_wall_time_us = extern("pcc_platform_wall_time_us", (), c_int64)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_allocator_lock_acquire = extern("pcc_allocator_lock_acquire", (), c_void)
pcc_allocator_lock_release = extern("pcc_allocator_lock_release", (), c_void)
pcc_gc_after_fork_child = extern("pcc_gc_after_fork_child", (), c_void)
pcc_extension_lock_give_up = extern("pcc_extension_lock_give_up", (), c_void)
pcc_extension_lock_try_again = extern("pcc_extension_lock_try_again", (), c_int64)
pcc_extension_lock_take_again = extern("pcc_extension_lock_take_again", (), c_void)
pcc_extension_lock_after_fork_child = extern("pcc_extension_lock_after_fork_child", (), c_void)
pcc_gc_thread_unregister_buffers = extern(
    "pcc_gc_thread_unregister_buffers", (), c_void
)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tls_exc_retire_root = extern("py_tls_exc_retire_root", (), c_void)
pcc_diagnostics_runtime_log_event_code = extern(
    "pcc_diagnostics_runtime_log_event_code",
    (c_int64, c_int64, c_int64, c_int64, c_ptr),
    c_void,
)


pcc_diagnostics_runtime_log_suspension_pair = extern(
    "pcc_diagnostics_runtime_log_suspension_pair",
    (c_int64, c_int64, c_int64),
    c_void,
)


def _thread_log(event: int, status: int, handle) -> None:
    # Local raw constants avoid runtime module-initialization dependencies.
    # Never call this under world/state locks or after thread unregister.
    thread_category: int = 9
    pcc_diagnostics_runtime_log_event_code(
        thread_category, event, status, 0, handle
    )


def _thread_trace(event: int, value0: int, value1: int, pointer) -> None:
    # Sink activity is permitted only outside world/scheduler/state locks.
    pcc_diagnostics_runtime_log_event_code(9, event, value0, value1, pointer)


def _in_blocking_region() -> int:
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record) or load_i64(record, 16) != 2:
        return 0
    return 1


def _suspend_permitted(lock) -> int:
    # Recheck at the actual suspension boundary, before publishing parked.
    # A full logger here could deadlock. Release the world lock and fail-stop;
    # never clear a lease/ownership marker to make an unsafe suspension pass.
    # Scheduler lock held (bit 48) or any no-park depth (bits 0-23).
    # A thread in a blocking region is counted there already: counted as
    # parked or as the owner too, it would stand for a thread that still runs.
    if (load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 281474993487871) != 0 or _in_blocking_region() != 0:
        pthread_mutex_unlock(lock)
        pcc_platform_abort()
        return 0
    return 1


def _state_parked() -> int:
    if (load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 1125899906842624) != 0:
        return 1
    return 0


def _state_set_parked(parked: int) -> None:
    slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(slot, 0)
    if parked != 0:
        store_i64(slot, 0, state | 1125899906842624)
    elif (state & 1125899906842624) != 0:
        store_i64(slot, 0, state - 1125899906842624)


def _flush_suspend_trace(records, count: int, last_epoch: int, thread_id: int) -> None:
    # Raw stack records contain epoch and actual condition-wait call count.
    # Emit only after unlocking, with explicit deferred names: log timestamps
    # describe delivery, not the earlier suspend/resume transition times.
    # These callers have returned from an allowed suspension, hold no world
    # lock, and have not unregistered. Pass their captured ID; the paired sink
    # must not register or independently drop the two halves under contention.
    index: int = 0
    while index < count and index < 8:
        epoch: int = load_i64(records, index * 16)
        waits: int = load_i64(records, index * 16 + 8)
        pcc_diagnostics_runtime_log_suspension_pair(thread_id, epoch, waits)
        index = index + 1
    if count > 8:
        _thread_trace(25, last_epoch, count - 8, null())


def _tls_i64(slot) -> int:
    return ptr_to_int(load_ptr(slot, 0))


def _tls_store_i64(slot, value: int) -> None:
    store_ptr(slot, 0, int_to_ptr(value))


def _world_i64(slot) -> int:
    return load_i64(slot, 0)


def _world_store_i64(slot, value: int) -> None:
    store_i64(slot, 0, value)


def _world_init() -> int:
    state = atomic_load_i32(
        global_addr("pcc_world_init_state_py"), 0, "acquire"
    )
    if state == 2:
        return 0
    observed = atomic_cas_i32(
        global_addr("pcc_world_init_state_py"), 0, 0, 1, "acq_rel", "acquire"
    )
    if observed == 0:
        mutex = pcc_mutex_new()
        cond = pcc_cond_new()
        ready = pcc_cond_new()
        if ptr_is_null(mutex) or ptr_is_null(cond) or ptr_is_null(ready):
            pcc_mutex_free(mutex)
            pcc_cond_free(cond)
            pcc_cond_free(ready)
            atomic_store_i32(
                global_addr("pcc_world_init_state_py"), 0, 0, "release"
            )
            return -1
        global_store_ptr("pcc_world_lock_py", mutex)
        global_store_ptr("pcc_world_cond_py", cond)
        global_store_ptr("pcc_world_ready_cond_py", ready)
        atomic_store_i32(
            global_addr("pcc_world_init_state_py"), 0, 2, "release"
        )
        return 0
    while atomic_load_i32(
        global_addr("pcc_world_init_state_py"), 0, "acquire"
    ) == 1:
        sched_yield()
    if atomic_load_i32(
        global_addr("pcc_world_init_state_py"), 0, "acquire"
    ) == 2:
        return 0
    return -1


@c_abi_export("pcc_threads_enabled")
def pcc_threads_enabled() -> int:
    return 1


@c_abi_export("pcc_thread_live_count")
def pcc_thread_live_count() -> int:
    """Registered mutator threads (at least the caller once it is registered)."""
    if _world_init() != 0:
        return 1
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    count = _world_i64(global_addr("pcc_live_thread_count_py"))
    pthread_mutex_unlock(lock)
    return count


@c_abi_export("pcc_thread_stop_requested_acquire")
def pcc_thread_stop_requested_acquire() -> int:
    return atomic_load_i32(
        global_addr("pcc_thread_world_stop_py"), 0, "acquire"
    )


@c_abi_export("pcc_refcount_strategy")
def pcc_refcount_strategy() -> int:
    return 1


@c_abi_export("pcc_current_native_thread_token")
def pcc_current_native_thread_token():
    return global_addr("pcc_native_thread_identity_token")


@c_abi_export("pcc_refcount_incref")
def pcc_refcount_incref(slot) -> int:
    if ptr_is_null(slot):
        return 0
    return atomic_rmw_i64("add", slot, 0, 1, "relaxed") + 1


@c_abi_export("pcc_refcount_decref")
def pcc_refcount_decref(slot) -> int:
    if ptr_is_null(slot):
        return 0
    return atomic_rmw_i64("sub", slot, 0, 1, "acq_rel") - 1


@c_abi_export("pcc_refcount_load")
def pcc_refcount_load(slot) -> int:
    if ptr_is_null(slot):
        return 0
    return atomic_load_i64(slot, 0, "acquire")


@c_abi_export("pcc_refcount_forget")
def pcc_refcount_forget(slot) -> None:
    return


def _primitive_renew(primitive, is_cond: int) -> int:
    generation: int = atomic_load_i64(global_addr("pcc_fork_generation_py"), 0, "acquire")
    result: int = 0
    if is_cond != 0:
        result = pthread_cond_init(primitive, null())
    else:
        result = pthread_mutex_init(primitive, null())
    atomic_store_i64(primitive, _PRIMITIVE_GENERATION, generation, "release")
    return result


def _primitive_current(primitive, is_cond: int) -> None:
    """Make a mutex or a condition of the parent process usable in this one.

    In the parent another thread may have held the mutex or waited on the
    condition when the process was copied, and that thread is not here to let
    go. The thread that forked held none: it was in Python code. So the first
    use in the new process starts them afresh.
    """
    generation: int = atomic_load_i64(global_addr("pcc_fork_generation_py"), 0, "acquire")
    if generation == 0 or atomic_load_i64(primitive, _PRIMITIVE_GENERATION, "acquire") == generation:
        return
    lock = global_addr("pcc_fork_renewal_lock_py")
    while atomic_cas_i64(lock, 0, 0, 1, "acquire", "relaxed") != 0:
        pass
    if atomic_load_i64(primitive, _PRIMITIVE_GENERATION, "acquire") != generation:
        if _primitive_renew(primitive, is_cond) != 0:
            pcc_platform_abort()
    atomic_store_i64(lock, 0, 0, "release")


@c_abi_export("pcc_mutex_new")
def pcc_mutex_new():
    mutex = malloc(128)
    if ptr_is_null(mutex):
        return null()
    if _primitive_renew(mutex, 0) != 0:
        free(mutex)
        return null()
    return mutex


@c_abi_export("pcc_mutex_free")
def pcc_mutex_free(mutex) -> None:
    if ptr_is_null(mutex):
        return
    _primitive_current(mutex, 0)
    pthread_mutex_destroy(mutex)
    free(mutex)


@c_abi_export("pcc_mutex_lock")
def pcc_mutex_lock(mutex) -> int:
    if ptr_is_null(mutex):
        return -1
    _primitive_current(mutex, 0)
    # Runtime mutexes guard short critical sections: retry on the CPU before
    # yielding, since a yield puts a system call (and possibly a reschedule)
    # into a contended handoff. A failed trylock only reads the held lock
    # word, so retrying does not take the line from the holder; 64 retries
    # ended most four-worker scheduler waits in yields. Every retry still
    # polls for a stop; past the budget each failure yields as before.
    spins: int = 0
    while True:
        result = pthread_mutex_trylock(mutex)
        if result == 0:
            return 0
        if result != 16:
            return -1
        pcc_thread_wait_poll()
        if spins < 1024:
            spins = spins + 1
        else:
            sched_yield()
    return -1


@c_abi_export("pcc_mutex_unlock")
def pcc_mutex_unlock(mutex) -> int:
    if ptr_is_null(mutex):
        return -1
    if pthread_mutex_unlock(mutex) == 0:
        return 0
    return -1


@c_abi_export("pcc_cond_new")
def pcc_cond_new():
    cond = malloc(128)
    if ptr_is_null(cond):
        return null()
    if _primitive_renew(cond, 1) != 0:
        free(cond)
        return null()
    return cond


@c_abi_export("pcc_cond_free")
def pcc_cond_free(cond) -> None:
    if ptr_is_null(cond):
        return
    _primitive_current(cond, 1)
    pthread_cond_destroy(cond)
    free(cond)


def _extension_lock_give_up(entered: int) -> None:
    if entered != 0:
        pcc_extension_lock_give_up()


def _extension_lock_after_wait(entered: int, mutex) -> None:
    """Take the extension lock again without the condition's mutex: its
    holder may be about to lock that. The caller finds what it finds after
    any wakeup and looks at its condition again."""
    if entered != 0 and pcc_extension_lock_try_again() == 0:
        pthread_mutex_unlock(mutex)
        pcc_extension_lock_take_again()
        pthread_mutex_lock(mutex)


@c_abi_export("pcc_cond_wait")
def pcc_cond_wait(cond, mutex) -> int:
    if ptr_is_null(cond) or ptr_is_null(mutex):
        return -1
    _primitive_current(cond, 1)
    entered: int = _enter_exited(frame_address())
    _extension_lock_give_up(entered)
    result = pthread_cond_wait(cond, mutex)
    _leave_exited(entered)
    _extension_lock_after_wait(entered, mutex)
    if result == 0:
        return 0
    return -1


@c_abi_export("pcc_cond_timedwait_ms")
def pcc_cond_timedwait_ms(cond, mutex, timeout_ms: int) -> int:
    if ptr_is_null(cond) or ptr_is_null(mutex):
        return -1
    _primitive_current(cond, 1)
    if timeout_ms < 0:
        timeout_ms = 0
    now = pcc_platform_wall_time_us()
    target_us = now + timeout_ms * 1000
    timespec = stack_alloc(16)
    store_i64(timespec, 0, target_us // 1000000)
    store_i64(timespec, 8, (target_us % 1000000) * 1000)
    entered: int = _enter_exited(frame_address())
    _extension_lock_give_up(entered)
    result = pthread_cond_timedwait(cond, mutex, timespec)
    _leave_exited(entered)
    _extension_lock_after_wait(entered, mutex)
    if result == 0:
        return 0
    if result == 60 or result == 110:
        return 1
    return -1


@c_abi_export("pcc_cond_signal")
def pcc_cond_signal(cond) -> int:
    if ptr_is_null(cond):
        return -1
    _primitive_current(cond, 1)
    if pthread_cond_signal(cond) != 0:
        return -1
    return 0


@c_abi_export("pcc_cond_broadcast")
def pcc_cond_broadcast(cond) -> int:
    if ptr_is_null(cond):
        return -1
    _primitive_current(cond, 1)
    if pthread_cond_broadcast(cond) != 0:
        return -1
    return 0


def _signal_stop_owner_when_ready(ready) -> None:
    # Under the world mutex, park and enter-exited only improve this
    # predicate. An exited peer cannot run again until final resume.
    # Unregistration tests it after updating both parked and live counts.
    live: int = _world_i64(global_addr("pcc_live_thread_count_py"))
    if (live <= 1 or _world_i64(global_addr("pcc_parked_thread_count_py"))
            + _world_i64(global_addr("pcc_exited_thread_count_py")) >= live - 1):
        if pcc_cond_signal(ready) != 0:
            pcc_platform_abort()


def _notify_stop_owner_ready() -> None:
    # Only a stop's owner waits for arrivals, on its own ready condition,
    # and is told once, when the last peer is in. Every thread waiting on
    # the world condition waits for the resume, which no arrival brings.
    ready = global_load_ptr("pcc_world_active_ready_cond_py")
    if not ptr_is_null(ready):
        _signal_stop_owner_when_ready(ready)


pcc_allocator_thread_cache_enter = extern(
    "pcc_allocator_thread_cache_enter", (), c_void
)


pcc_publish_counts_alone = extern("pcc_publish_counts_alone", (), c_void)
# The thread that runs alone among several, or 0, and how many threads wait for
# it to let them run. Both change under the world lock.
define_global_i64("pcc_one_runs_thread_py", 0)
define_global_i64("pcc_one_runs_waiters_py", 0)


def _one_runs_holding() -> int:
    """Whether the thread that runs alone is inside a container lock that it
    left out."""
    if load_i32(global_addr("pcc_one_runs"), 0) == 0:
        return 0
    return load_i32(global_addr("pcc_one_runs_holds"), 0)


def _one_runs_begin() -> None:
    """Let this thread run alone when every other one is in a blocking region.

    A program with several threads has them wait most of the time. The caller
    runs, holds the world lock and no container lock. It found the ways of
    several threads before; from here on it takes those of one, until it ends
    that itself (``_one_runs_end``): nothing changes the words while it is
    between a look at them and what follows from it. Another thread that wants
    to run waits for that, as a thread waits for the lock of CPython's
    interpreter. pcc/proof/one_runs.py.
    """
    if (
        load_i32(global_addr("pcc_one_runs"), 0) != 0
        or load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0
        or _world_i64(global_addr("pcc_one_runs_waiters_py")) != 0
        or _world_i64(global_addr("pcc_exited_thread_count_py"))
        != _world_i64(global_addr("pcc_live_thread_count_py")) - 1
    ):
        return
    _world_store_i64(global_addr("pcc_one_runs_thread_py"), _tls_i64(global_addr("pcc_tls_thread_id_py")))
    # What another thread found for itself when it ran alone.
    store_ptr(global_addr("pcc_allocator_alone_magazine"), 0, null())
    store_ptr(global_addr("pcc_alone_young_log"), 0, null())
    store_i32(global_addr("pcc_one_runs_holds"), 0, 0)
    store_i32(global_addr("pcc_one_runs"), 0, 1)
    pcc_publish_counts_alone()
    atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 0, "release")


def _one_runs_end() -> None:
    """Let other threads run again, if this one runs alone among several. The
    caller holds the world lock and no container lock."""
    if _world_i64(global_addr("pcc_one_runs_thread_py")) != _tls_i64(global_addr("pcc_tls_thread_id_py")):
        return
    store_i32(global_addr("pcc_counts_alone"), 0, 0)
    store_i32(global_addr("pcc_one_runs"), 0, 0)
    _world_store_i64(global_addr("pcc_one_runs_thread_py"), 0)
    if _world_i64(global_addr("pcc_one_runs_waiters_py")) != 0:
        pcc_cond_broadcast(global_load_ptr("pcc_world_cond_py"))


def _one_runs_ask() -> None:
    """Have the last thread that runs look at its next poll whether it is
    alone. The caller holds the world lock."""
    if (
        load_i32(global_addr("pcc_one_runs"), 0) == 0
        and load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0
        and _world_i64(global_addr("pcc_exited_thread_count_py"))
        == _world_i64(global_addr("pcc_live_thread_count_py")) - 1
    ):
        atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 1, "release")


def _one_runs_waiter(change: int) -> None:
    """Count a thread that may have to wait until it runs, and then no more.
    The caller holds the world lock."""
    waiters = global_addr("pcc_one_runs_waiters_py")
    _world_store_i64(waiters, _world_i64(waiters) + change)


def _one_runs_other() -> int:
    """Whether another thread runs alone, and have it look at its next poll
    who waits. The caller holds the world lock and does not run."""
    if (
        load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0
        or _world_i64(global_addr("pcc_one_runs_thread_py")) == 0
    ):
        return 0
    atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 1, "release")
    return 1


@c_abi_export("pcc_thread_wait_poll")
def pcc_thread_wait_poll() -> None:
    """One poll of a loop that waits for what another thread does, such as
    the release of a lock: a thread that runs alone would wait forever."""
    pcc_thread_safepoint()
    # The word alone does not say it: the start of a thread writes a 0 there,
    # and the new one still waits for this one.
    if (
        _one_runs_holding() != 0
        or _world_i64(global_addr("pcc_one_runs_thread_py"))
        != _tls_i64(global_addr("pcc_tls_thread_id_py"))
    ):
        return
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    _one_runs_end()
    pthread_mutex_unlock(lock)


def _one_runs_turn() -> None:
    """At a poll of program code that was asked for: end or begin to run alone."""
    if (
        (load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 281474993487871) != 0
        or _tls_i64(global_addr("pcc_tls_thread_id_py")) == 0
        or _one_runs_holding() != 0
    ):
        return
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0:
        atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 0, "release")
        if _world_i64(global_addr("pcc_one_runs_waiters_py")) != 0:
            _one_runs_end()
        else:
            _one_runs_begin()
    pthread_mutex_unlock(lock)


@c_abi_export("pcc_current_thread_id")
def pcc_current_thread_id() -> int:
    thread_id = _tls_i64(global_addr("pcc_tls_thread_id_py"))
    if thread_id != 0:
        return thread_id
    if _world_init() != 0:
        # Registration is a lease in the stopped-world accounting.  Returning
        # a synthetic id here would let a caller run without joining the live
        # set and would make a no-park region fail open.
        pcc_platform_abort()
        return 0
    lock = global_load_ptr("pcc_world_lock_py")
    cond = global_load_ptr("pcc_world_cond_py")
    pthread_mutex_lock(lock)
    thread_id = _tls_i64(global_addr("pcc_tls_thread_id_py"))
    # A first-time raw/extension pthread is outside the stopped epoch's live
    # count.  It must not return into user code until the owner resumes, and
    # not while another thread runs alone.
    _one_runs_waiter(1)
    waiting_for_admission = 0
    while thread_id == 0 and (
        load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0 or _one_runs_other() != 0
    ):
        if waiting_for_admission == 0:
            _world_store_i64(
                global_addr("pcc_registration_waiter_count_py"),
                _world_i64(global_addr("pcc_registration_waiter_count_py")) + 1,
            )
            waiting_for_admission = 1
        pthread_cond_wait(cond, lock)
        thread_id = _tls_i64(global_addr("pcc_tls_thread_id_py"))
    if waiting_for_admission != 0:
        _world_store_i64(
            global_addr("pcc_registration_waiter_count_py"),
            _world_i64(global_addr("pcc_registration_waiter_count_py")) - 1,
        )
    _one_runs_waiter(-1)
    if thread_id == 0:
        thread_id = _world_i64(global_addr("pcc_next_thread_id_py"))
        _world_store_i64(global_addr("pcc_next_thread_id_py"), thread_id + 1)
        _world_store_i64(
            global_addr("pcc_live_thread_count_py"),
            _world_i64(global_addr("pcc_live_thread_count_py")) + 1,
        )
        _tls_store_i64(global_addr("pcc_tls_thread_id_py"), thread_id)
        state_slot = global_addr("pcc_tls_thread_state_py")
        store_i64(state_slot, 0, load_i64(state_slot, 0) | 562949953421312)
        _thread_record_link(thread_id)
        pcc_allocator_thread_cache_enter()
        pcc_cond_broadcast(global_load_ptr("pcc_world_cond_py"))
    pthread_mutex_unlock(lock)
    return thread_id


@c_abi_export("pcc_thread_world_lock_if_sole")
def pcc_thread_world_lock_if_sole() -> int:
    """Take the world lock when the caller is the only registered thread.

    Returns 1 with the lock held (release it with pcc_thread_world_unlock),
    else 0. A thread registers under this lock, so until the release no
    other thread can join and read state that only registered threads read.
    """
    if _world_init() != 0:
        return 0
    if _tls_i64(global_addr("pcc_tls_thread_id_py")) == 0:
        return 0
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    if _world_i64(global_addr("pcc_live_thread_count_py")) == 1:
        return 1
    pthread_mutex_unlock(lock)
    return 0


@c_abi_export("pcc_thread_world_unlock")
def pcc_thread_world_unlock() -> None:
    pthread_mutex_unlock(global_load_ptr("pcc_world_lock_py"))


@c_abi_export("pcc_thread_registered")
def pcc_thread_registered() -> int:
    """Whether the calling thread is in the live set already."""
    if ptr_to_int(load_ptr(global_addr("pcc_tls_thread_id_py"), 0)) != 0:
        return 1
    return 0


@c_abi_export("pcc_thread_exit_unregisters")
def pcc_thread_exit_unregisters() -> int:
    """Whether this thread's exit is certain to unregister it."""
    return load_i32(global_addr("pcc_tls_exit_unregisters_py"), 0)


@c_abi_export("pcc_thread_is_running")
def pcc_thread_is_running() -> int:
    """Whether this thread is admitted and currently participates as running.

    An ID alone is insufficient: blocking/exited threads keep their ID while
    stop-the-world excludes them. This predicate never consumes a blocking
    token or implicitly readmits a callback; its caller keeps the cold path.
    """
    state: int = load_i64(global_addr("pcc_tls_thread_state_py"), 0)
    if (state & 562949953421312) == 0:
        return 0
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record) != 0:
        return 0
    return 1 if load_i64(record, 16) == 0 else 0


def _running_thread_record_for(state: int):
    """pcc_thread_is_running's verdict for an already loaded thread-state
    word, as the record it read: this thread's record while it participates
    as running, else null. A caller that needs the record next reads each
    thread-local once (on Darwin every lookup is a _tlv_get_addr call)."""
    if (state & 562949953421312) == 0:
        return null()
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record) != 0:
        return null()
    if load_i64(record, 16) != 0:
        return null()
    return record


def _running_thread_record():
    return _running_thread_record_for(load_i64(global_addr("pcc_tls_thread_state_py"), 0))


def _outermost_frame_pointer() -> int:
    if load_i8(target_platform_machine(), 0) == 119:
        # wasm64 keeps return addresses outside memory: no chain, no bound.
        return 0
    frame = frame_address()
    outer: int = ptr_to_int(frame)
    steps: int = 0
    walking: int = 1
    while walking != 0:
        caller = load_ptr(frame, 0)
        if ptr_is_null(caller) != 0 or steps >= 100000:
            walking = 0
        else:
            outer = ptr_to_int(caller)
            frame = caller
            steps = steps + 1
    return outer


def _thread_record_link(thread_id: int) -> None:
    # Caller holds the world lock and has just counted this thread live.
    record = malloc(_THREAD_RECORD_BYTES)
    if ptr_is_null(record):
        pcc_platform_abort()
        return
    store_ptr(record, 0, global_load_ptr("pcc_thread_records_head_py"))
    store_i64(record, 8, thread_id)
    store_i64(record, 16, 0)
    store_ptr(record, 24, null())
    store_i64(record, _THREAD_OUTERMOST_FRAME, _outermost_frame_pointer())
    store_i64(record, 40, 0)
    store_ptr(record, _THREAD_ROOT_DATA, null())
    store_i64(record, _THREAD_ROOT_BYTES, 0)
    store_i64(record, _THREAD_ROOT_CAPACITY, 0)
    store_ptr(record, _THREAD_LOCAL_ROOT_ARENA, null())
    store_ptr(record, _THREAD_NATIVE_FRAME_HEAD, null())
    store_i64(record, _THREAD_SYSTEM, pcc_system_thread_identity())
    store_ptr(record, _THREAD_FRAME_TOP, py_frame_top_address())
    store_i64(record, _THREAD_RELEASED_DEPTH, 0)
    global_store_ptr("pcc_thread_records_head_py", record)
    global_store_ptr("pcc_tls_thread_record_py", record)


def _thread_record_unlink() -> None:
    # Caller holds the world lock and is leaving the live set.
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record):
        return
    if ptr_is_null(load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)) == 0:
        pcc_platform_abort()
        return
    arena = load_ptr(record, _THREAD_LOCAL_ROOT_ARENA)
    if ptr_is_null(arena) == 0:
        if load_i64(arena, 24) != 0 or load_i64(arena, 32) != 0:
            pcc_platform_abort()
            return
        pcc_gc_local_frame_destroy(arena)
        store_ptr(record, _THREAD_LOCAL_ROOT_ARENA, null())
    global_store_ptr("pcc_tls_thread_record_py", null())
    previous = null()
    node = global_load_ptr("pcc_thread_records_head_py")
    searching: int = 1
    while searching != 0 and ptr_is_null(node) == 0:
        if ptr_to_int(node) == ptr_to_int(record):
            if ptr_is_null(previous):
                global_store_ptr("pcc_thread_records_head_py", load_ptr(node, 0))
            else:
                store_ptr(previous, 0, load_ptr(node, 0))
            searching = 0
        else:
            previous = node
            node = load_ptr(node, 0)
    free(load_ptr(record, _THREAD_ROOT_DATA))
    free(record)


def _thread_conservative_stack_high(record, low: int) -> int:
    outer: int = load_i64(record, _THREAD_OUTERMOST_FRAME)
    fallback: int = outer + _THREAD_FRAME_RECORD_BYTES
    anchor = pcc_process_main_boundary()
    if ptr_is_null(anchor) != 0:
        return fallback
    entry: int = ptr_to_int(load_ptr(anchor, _PROCESS_MAIN_FRAME))
    # The startup constructor that registered us may have run from a
    # different extent of the stack. Use today's anchored chain, not its
    # saved end, to validate an application start boundary.
    if entry == 0 or (entry & 7) != 0:
        return fallback
    limit: int = ptr_to_int(load_ptr(anchor, _PROCESS_MAIN_LIMIT))
    # A copied stack, a foreign carrier or a call outside main must not
    # use a boundary merely because an address has been published.
    if limit < low or limit > entry or (limit & 7) != 0:
        return fallback
    frame = frame_address()
    current: int = ptr_to_int(frame)
    if entry < current or entry - current > _THREAD_MAX_STACK_SNAPSHOT_BYTES:
        return fallback
    steps: int = 0
    while current < entry and steps < 100000:
        caller = load_ptr(frame, 0)
        next_frame: int = ptr_to_int(caller)
        if next_frame <= current or next_frame > entry or (next_frame & 7) != 0:
            return fallback
        frame = caller
        current = next_frame
        steps = steps + 1
    return limit if current == entry else fallback


def _thread_snapshot_roots(record) -> None:
    """Freeze machine words before publishing a parked or exited state.

    A blocking-enter helper can return before the kernel wait. Its spill area
    can then be overwritten, so retaining only its SP is insufficient. Copy
    the words while the entire capture frame is live, together with GPRs that
    have not been spilled. The world lock protects snapshot replacement.
    """
    low = capture_gc_registers(ptr_add(record, _THREAD_ROOT_REGISTERS))
    high: int = _thread_conservative_stack_high(record, ptr_to_int(low))
    size: int = high - ptr_to_int(low)
    if (ptr_to_int(low) & 7) != 0 or size <= 0 or size > 1073741824:
        pcc_platform_abort()
        return
    if size > load_i64(record, _THREAD_ROOT_CAPACITY):
        data = malloc(size)
        if ptr_is_null(data):
            pcc_platform_abort()
            return
        free(load_ptr(record, _THREAD_ROOT_DATA))
        store_ptr(record, _THREAD_ROOT_DATA, data)
        store_i64(record, _THREAD_ROOT_CAPACITY, size)
    memcpy(load_ptr(record, _THREAD_ROOT_DATA), low, size)
    store_i64(record, _THREAD_ROOT_BYTES, size)


@c_abi_export("pcc_thread_enable_conservative_roots")
def pcc_thread_enable_conservative_roots() -> None:
    """One-way startup admission; the collector freezes this before allocation."""
    atomic_store_i32(global_addr("pcc_thread_conservative_roots_enabled"), 0, 1, "release")


def _thread_record_mark(state: int, frame) -> None:
    # Caller holds the world lock. Publish before advertising parked/exited;
    # the raw flush neither allocates nor polls nor acquires another lock.
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record):
        return
    if state != 0 and atomic_load_i32(
        global_addr("pcc_thread_conservative_roots_enabled"), 0, "acquire"
    ) != 0:
        _thread_snapshot_roots(record)
    store_i64(record, 16, state)
    store_ptr(record, 24, frame)


@c_abi_export("pcc_thread_safepoint_gate")
def pcc_thread_safepoint_gate() -> None:
    """The poll of compiled program code: a moving collector may relocate
    objects while this thread is parked here, because every managed
    reference it holds is rooted and reloaded after the poll."""
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record):
        pcc_thread_safepoint()
        return
    store_i64(record, 40, 1)
    pcc_thread_safepoint()
    store_i64(record, 40, 0)
    if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") != 0:
        _one_runs_turn()


@c_abi_export("pcc_thread_safepoint_turn")
def pcc_thread_safepoint_turn() -> None:
    """The poll of a program where it can hold references that no root has,
    so that nothing may be relocated: a loop on machine integers, or C code
    that waits for another thread. Unlike the polls inside the runtime it
    lets a waiting thread run."""
    pcc_thread_safepoint()
    if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") != 0:
        _one_runs_turn()


@c_abi_export("pcc_thread_current_record")
def pcc_thread_current_record():
    """This thread's entry in the list of threads, or NULL."""
    return global_load_ptr("pcc_tls_thread_record_py")


@c_abi_export("pcc_thread_signal")
def pcc_thread_signal(thread_id: int, number: int) -> int:
    """Send a signal to the thread that pcc_current_thread_id names. 0 or a
    negative errno, ESRCH for no such thread."""
    if _world_init() != 0:
        return -3
    lock = global_load_ptr("pcc_world_lock_py")
    # A thread cannot end while this lock is held: it leaves the list first.
    pthread_mutex_lock(lock)
    result: int = -3
    node = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(node) == 0:
        if load_i64(node, 8) == thread_id:
            result = pcc_system_thread_signal(load_i64(node, _THREAD_SYSTEM), number)
            break
        node = load_ptr(node, 0)
    pthread_mutex_unlock(lock)
    return result


@c_abi_export("pcc_thread_all_stopped_at_gates")
def pcc_thread_all_stopped_at_gates() -> int:
    """1 when every other registered mutator is parked at an application gate.

    The caller owns a stopped world. A mutator parked or exited inside
    runtime code may hold raw object pointers in registers that no root
    describes: relocating then loses its writes or frees storage under it,
    so a moving collector relocates only when this answers 1.
    """
    if _world_init() != 0:
        return 0
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    own = global_load_ptr("pcc_tls_thread_record_py")
    gated: int = 1
    node = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(node) == 0 and gated != 0:
        if ptr_to_int(node) != ptr_to_int(own):
            if load_i64(node, 16) != 1 or load_i64(node, 40) == 0:
                gated = 0
        node = load_ptr(node, 0)
    pthread_mutex_unlock(lock)
    return gated


@c_abi_export("pcc_thread_stack_high")
def pcc_thread_stack_high() -> int:
    """Outermost frame pointer of this registered thread (0 when unknown)."""
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record):
        return 0
    return load_i64(record, 32)


@c_abi_export("pcc_thread_collect_stopped_frames")
def pcc_thread_collect_stopped_frames(frames, capacity: int) -> int:
    """Copy every other mutator's walk frame and outermost frame pointer.

    ``frames`` holds ``capacity`` (frame, high) pairs. Returns the pair
    count, or -1 when another registered mutator is running (it has no
    stable stack to walk) or there are more threads than ``capacity``.
    The caller owns a stopped world, so every other mutator is parked or
    exited and its frames stay put until the world resumes.
    """
    if _world_init() != 0:
        return -1
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    own = global_load_ptr("pcc_tls_thread_record_py")
    count: int = 0
    status: int = 0
    node = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(node) == 0 and status == 0:
        if ptr_to_int(node) != ptr_to_int(own):
            frame = load_ptr(node, 24)
            if load_i64(node, 16) == 0 or ptr_is_null(frame) or count >= capacity:
                status = -1
            else:
                store_ptr(frames, count * 16, frame)
                store_i64(frames, count * 16 + 8, load_i64(node, 32))
                count = count + 1
        node = load_ptr(node, 0)
    pthread_mutex_unlock(lock)
    if status != 0:
        return -1
    return count


def _enter_exited(frame) -> int:
    # Returns 1 when this thread entered the exited state. A thread inside
    # a no-park scope, or one the kernel never registered, keeps running
    # state: the stop owner then waits for it as before.
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record) or (
        load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 16777215
    ) != 0 or _one_runs_holding() != 0:
        return 0
    if _world_init() != 0:
        return 0
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    # A C API wait can be nested inside Py_BEGIN_ALLOW_THREADS. The
    # outer scope owns the published frame and the single exited count.
    if load_i64(record, 16) == 2:
        pthread_mutex_unlock(lock)
        return 0
    _one_runs_end()
    _thread_record_mark(2, frame)
    _world_store_i64(
        global_addr("pcc_exited_thread_count_py"),
        _world_i64(global_addr("pcc_exited_thread_count_py")) + 1,
    )
    _one_runs_ask()
    _notify_stop_owner_ready()
    pthread_mutex_unlock(lock)
    return 1


def _leave_exited(entered: int) -> None:
    # A thread returning from a blocking wait must not touch managed state
    # while another thread owns a stopped world or runs alone: it stays exited
    # until then, and runs again.
    if entered == 0:
        return
    self_id: int = _tls_i64(global_addr("pcc_tls_thread_id_py"))
    lock = global_load_ptr("pcc_world_lock_py")
    cond = global_load_ptr("pcc_world_cond_py")
    pthread_mutex_lock(lock)
    _one_runs_waiter(1)
    while (
        load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0
        and _world_i64(global_addr("pcc_stop_owner_thread_id_py")) != self_id
    ) or _one_runs_other() != 0:
        pthread_cond_wait(cond, lock)
    _one_runs_waiter(-1)
    _thread_record_mark(0, null())
    _world_store_i64(
        global_addr("pcc_exited_thread_count_py"),
        _world_i64(global_addr("pcc_exited_thread_count_py")) - 1,
    )
    _one_runs_begin()
    pthread_mutex_unlock(lock)


@c_abi_export("pcc_thread_blocking_enter")
def pcc_thread_blocking_enter(frame) -> int:
    """Enter the exited state around a blocking platform call.

    ``frame`` is the caller's ``frame_address()``; it stays live until the
    matching leave, and a collector walks this thread's stack from it
    instead of waiting for a poll. The caller touches no managed object
    between enter and leave. Returns the token for the leave. A thread that
    waits lets other threads run extension code.
    """
    entered: int = _enter_exited(frame)
    _extension_lock_give_up(entered)
    return entered


@c_abi_export("pcc_thread_blocking_leave")
def pcc_thread_blocking_leave(entered: int) -> None:
    """Leave the exited state; waits while another thread owns a stopped
    world, or runs extension code if this one was in such code."""
    _leave_exited(entered)
    if entered != 0:
        pcc_extension_lock_take_again()


@c_abi_export("pcc_thread_blocking_interrupt")
def pcc_thread_blocking_interrupt():
    """Run again inside a blocking region, for a callback that uses objects.

    Returns the frame that the region published, or null when this thread is
    in none. The callback gives the frame back to pcc_thread_blocking_enter
    when it ends, so the region's own leave finds the state it expects.
    """
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record) or load_i64(record, 16) != 2:
        return null()
    frame = load_ptr(record, 24)
    _leave_exited(1)
    pcc_extension_lock_take_again()
    return frame


@c_abi_export("pcc_thread_scheduler_lock_acquired")
def pcc_thread_scheduler_lock_acquired() -> None:
    # Independent ownership evidence: a missing no-park lease must not turn
    # a scheduler-lock holder into a suspendable thread.
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 281474976710656) != 0:
        pcc_platform_abort()
        return
    store_i64(state_slot, 0, state | 281474976710656)


@c_abi_export("pcc_thread_scheduler_lock_released")
def pcc_thread_scheduler_lock_released() -> None:
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 281474976710656) == 0:
        pcc_platform_abort()
        return
    store_i64(state_slot, 0, state - 281474976710656)


@c_abi_export("pcc_thread_no_park_enter")
def pcc_thread_no_park_enter() -> None:
    # Registration is defensive; a raw newcomer must register before it
    # acquires any managed owner/slot.  Do not safepoint an already-registered
    # live caller here: it may have just canonicalized the owner, and
    # live/unparked accounting makes the STW owner wait for outer exit.
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    depth: int = state & 16777215
    if depth == 16777215:
        pcc_platform_abort()
        return
    # The same registered bit used by graph-lock entry already proves this
    # thread belongs to the live set. Its ID lookup has no other effect on
    # that path; keep the cold registration and state reload below.
    if depth != 0 or (state & 562949953421312) != 0:
        store_i64(state_slot, 0, state + 1)
        return
    if pcc_current_thread_id() == 0:
        # Defensive fail-stop: depth must never become nonzero unless this
        # pthread is represented in the live-thread count.
        pcc_platform_abort()
        return
    # Registration sets the registered bit: reload.
    store_i64(state_slot, 0, load_i64(state_slot, 0) + 1)


def _graph_wait_node():
    node = global_load_ptr("pcc_tls_graph_wait_node_py")
    if ptr_is_null(node) == 0:
        return node
    # malloc(512) contains three complete 128-byte-aligned lines: the queue
    # words, the mutex and the condition of this thread's sleep. The allocator
    # base is retained separately for exact thread-exit free.
    allocation = malloc(512)
    if ptr_is_null(allocation) != 0:
        return null()
    node = int_to_ptr((ptr_to_int(allocation) + 127) & ~127)
    if pthread_mutex_init(ptr_add(node, _GRAPH_WAIT_MUTEX), null()) != 0:
        free(allocation)
        return null()
    if pthread_cond_init(ptr_add(node, _GRAPH_WAIT_COND), null()) != 0:
        pthread_mutex_destroy(ptr_add(node, _GRAPH_WAIT_MUTEX))
        free(allocation)
        return null()
    store_ptr(node, _GRAPH_WAIT_ALLOCATION, allocation)
    atomic_store_i64(node, _GRAPH_WAIT_NEXT, 0, "relaxed")
    atomic_store_i64(node, _GRAPH_WAIT_READY, 0, "relaxed")
    store_ptr(node, _GRAPH_WAIT_CONTEXT, null())
    global_store_ptr("pcc_tls_graph_wait_node_py", node)
    return node


def _graph_wait_context(lock_word):
    head_slot = global_addr("pcc_graph_wait_context_head_py")
    prepared = null()
    allocation = null()
    while True:
        head_bits: i64 = i64(atomic_load_i64(head_slot, 0, "acquire"))
        current = int_to_ptr(head_bits)
        while ptr_is_null(current) == 0:
            if ptr_to_int(load_ptr(current, _GRAPH_CONTEXT_WORD)) == ptr_to_int(lock_word):
                if ptr_is_null(allocation) == 0:
                    free(allocation)
                return current
            current = load_ptr(current, _GRAPH_CONTEXT_NEXT)
        if ptr_is_null(prepared) != 0:
            allocation = malloc(256)
            if ptr_is_null(allocation) != 0:
                return null()
            prepared = int_to_ptr((ptr_to_int(allocation) + 127) & ~127)
            store_ptr(prepared, _GRAPH_CONTEXT_WORD, lock_word)
            store_ptr(prepared, _GRAPH_CONTEXT_ALLOCATION, allocation)
            atomic_store_i64(prepared, _GRAPH_CONTEXT_TAIL, 0, "relaxed")
        store_ptr(prepared, _GRAPH_CONTEXT_NEXT, int_to_ptr(head_bits))
        published: i64 = i64(atomic_cas_i64(
            head_slot, 0, head_bits, ptr_to_int(prepared), "release", "relaxed"
        ))
        if published == head_bits:
            return prepared
        # The losing publisher rechecks the new immutable prefix. It must
        # discard its own unpublished context if the same key already won.


def _graph_wait_follow(node) -> int:
    """Wait for the predecessor. Return 1 once this thread owns the lock word,
    0 when it is the queue's head and has to take the word itself.

    With more runnable threads than CPUs a waiter may not be running when its
    turn comes, and a word handed to it stays unusable until it runs. So a
    waiter that polled long enough says that it sleeps; its predecessor then
    frees the word for whichever thread runs, and wakes it. The waiter stays
    linked and no-park throughout.
    """
    polls: i64 = 0
    while polls < _GRAPH_SPIN_POLLS:
        if atomic_load_i64(node, _GRAPH_WAIT_READY, "acquire") != 0:
            return 1
        polls = polls + 1
    if atomic_cas_i64(node, _GRAPH_WAIT_READY, 0, _GRAPH_READY_ASLEEP,
                      "acq_rel", "acquire") != 0:
        return 1
    mutex = ptr_add(node, _GRAPH_WAIT_MUTEX)
    pthread_mutex_lock(mutex)
    while atomic_load_i64(node, _GRAPH_WAIT_READY, "acquire") == _GRAPH_READY_ASLEEP:
        pthread_cond_wait(ptr_add(node, _GRAPH_WAIT_COND), mutex)
    pthread_mutex_unlock(mutex)
    return 0


def _graph_wait_acquire(lock_word) -> int:
    # Allocation and registry lookup happen before linking or entering
    # no-park. OOM retains the original polling-CAS path, not a new abort.
    node = _graph_wait_node()
    if ptr_is_null(node) != 0:
        return 0
    context = _graph_wait_context(lock_word)
    if ptr_is_null(context) != 0:
        return 0
    pcc_thread_no_park_enter()
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: i64 = i64(load_i64(state_slot, 0))
    if (state & _GRAPH_QUEUED_BIT) != 0:
        pcc_platform_abort()
        return 0
    store_i64(state_slot, 0, state | _GRAPH_QUEUED_BIT)
    atomic_store_i64(node, _GRAPH_WAIT_NEXT, 0, "relaxed")
    atomic_store_i64(node, _GRAPH_WAIT_READY, 0, "relaxed")
    store_ptr(node, _GRAPH_WAIT_CONTEXT, context)
    predecessor_bits: i64 = i64(atomic_rmw_i64(
        "xchg", context, _GRAPH_CONTEXT_TAIL, ptr_to_int(node), "acq_rel"
    ))
    if predecessor_bits != 0:
        predecessor = int_to_ptr(predecessor_bits)
        atomic_store_i64(predecessor, _GRAPH_WAIT_NEXT, ptr_to_int(node), "release")
        if _graph_wait_follow(node) != 0:
            # The queued predecessor retained lock_word=1. Its release grant
            # transfers physical ownership and publishes the critical section.
            return 1
    # The head still competes with an unqueued owner or fast arrival. Poll
    # read-only while held; followers wait on their own nodes. An unqueued
    # owner does not know of the head and cannot wake it, so a long wait naps.
    # sched_yield would not do: Darwin keeps a thread that yields below every
    # busy one for up to 10 ms.
    acquired: int = 0
    polls: i64 = 0
    nap: i64 = _GRAPH_NAP_FIRST_NS
    while acquired == 0:
        if atomic_load_i32(lock_word, 0, "acquire") == 0:
            if atomic_cas_i32(lock_word, 0, 0, 1, "acq_rel", "acquire") == 0:
                acquired = 1
        if acquired == 0:
            polls = polls + 1
            if polls >= _GRAPH_SPIN_POLLS:
                polls = 0
                pcc_platform_sleep_ns(nap)
                if nap < _GRAPH_NAP_LIMIT_NS:
                    nap = nap * 2
    return 1


def _graph_wait_release(lock_word) -> None:
    node = global_load_ptr("pcc_tls_graph_wait_node_py")
    if ptr_is_null(node) != 0:
        pcc_platform_abort()
        return
    context = load_ptr(node, _GRAPH_WAIT_CONTEXT)
    if ptr_is_null(context) != 0:
        pcc_platform_abort()
        return
    successor_bits: i64 = i64(atomic_load_i64(node, _GRAPH_WAIT_NEXT, "acquire"))
    if successor_bits == 0:
        if atomic_cas_i64(context, _GRAPH_CONTEXT_TAIL, ptr_to_int(node), 0,
                          "release", "relaxed") == ptr_to_int(node):
            store_ptr(node, _GRAPH_WAIT_CONTEXT, null())
            # A new predecessor-less head may already have exchanged tail,
            # but must acquire the word after this release, never by grant.
            atomic_store_i32(lock_word, 0, 0, "release")
            return
        # A successor exchanged tail but has not published predecessor.next.
        # Both nodes remain live/no-park until this publication completes.
        while successor_bits == 0:
            successor_bits = i64(atomic_load_i64(node, _GRAPH_WAIT_NEXT, "acquire"))
    successor = int_to_ptr(successor_bits)
    store_ptr(node, _GRAPH_WAIT_CONTEXT, null())
    # Keep lock_word=1: only this linked successor may take ownership.
    if atomic_cas_i64(successor, _GRAPH_WAIT_READY, 0, _GRAPH_READY_OWNER,
                      "release", "relaxed") == 0:
        # No subsequent access to successor or any shared field of this node.
        return
    # The successor sleeps. Free the word first, so that a running thread can
    # use it until the successor runs. The successor cannot leave its wait, let
    # alone free its node, before it has this mutex.
    atomic_store_i32(lock_word, 0, 0, "release")
    mutex = ptr_add(successor, _GRAPH_WAIT_MUTEX)
    pthread_mutex_lock(mutex)
    atomic_store_i64(successor, _GRAPH_WAIT_READY, _GRAPH_READY_HEAD, "release")
    pthread_cond_signal(ptr_add(successor, _GRAPH_WAIT_COND))
    pthread_mutex_unlock(mutex)


pcc_platform_monotonic_us = extern("pcc_platform_monotonic_us", (), c_int64)
pcc_gc_record_graph_lock_wait = extern(
    "pcc_gc_record_graph_lock_wait", (c_int64, c_int64, c_int64), c_void
)


@c_abi_export("pcc_thread_graph_lock_acquire")
def pcc_thread_graph_lock_acquire(lock_word) -> None:
    pcc_thread_graph_lock_acquire_for(lock_word, 0)


@c_abi_export("pcc_thread_graph_lock_acquire_for")
def pcc_thread_graph_lock_acquire_for(lock_word, site: i64) -> None:
    """Keep the 0/1 fast word; queue only contended outer acquisitions.

    A queued thread stays registered and no-park through dequeue. A stop waits
    for that finite queue to drain; a grant can never target a parked waiter.
    A linked successor inherits ownership directly while it polls. One that
    sleeps is woken as the queue's head after the word is free. A fresh fast
    CAS may still barge before the head acquires the word.
    """
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    graph_depth: int = state & 281474959933440
    if graph_depth != 0:
        if graph_depth == 281474959933440:
            pcc_platform_abort()
            return
        store_i64(state_slot, 0, state + 16777216)
        return
    # 9007199254740992: the container-lock held bit.
    if (state & 9007199254740992) != 0:
        # The graph lock is taken outside a container lock, never inside:
        # waiting for it here could wait on a holder that waits for us.
        pcc_platform_abort()
        return
    if (state & 562949953421312) == 0:
        if pcc_current_thread_id() <= 0:
            pcc_platform_abort()
            return
        # Registration may change this thread's state. The registered fast
        # path has no state writer between its initial load and the CAS.
        state = load_i64(state_slot, 0)
    acquired: int = 0
    queued: int = 0
    contended: int = 0
    wait_started: i64 = 0
    wait_finished: i64 = 0
    if atomic_cas_i32(lock_word, 0, 0, 1, "acq_rel", "acquire") == 0:
        acquired = 1
    else:
        # Measure the slow acquisition, including any pending-stop service,
        # queue setup and OOM fallback polls. Fast CAS and recursive entries
        # read no clock. This is not critical-section or pure-spin time.
        contended = 1
        wait_started = i64(pcc_platform_monotonic_us())
        # Service a pending stop before publishing a waiter. An existing
        # outer no-park scope retains the normal poll suppression contract.
        pcc_thread_safepoint()
        queued = _graph_wait_acquire(lock_word)
        if queued != 0:
            acquired = 1
        while acquired == 0:
            # Node/context OOM: the preexisting CAS+poll loop remains legal.
            if atomic_cas_i32(lock_word, 0, 0, 1, "acq_rel", "acquire") == 0:
                acquired = 1
            else:
                pcc_thread_safepoint()
        wait_finished = i64(pcc_platform_monotonic_us())
        # Polls and queue entry can change the no-park and queued bits.
        state = load_i64(state_slot, 0)
    if queued != 0:
        # The queue entered no-park before linking; do not count it twice.
        store_i64(state_slot, 0, state + 16777216)
        pcc_gc_record_graph_lock_wait(site, wait_started, wait_finished)
        return
    if (state & 16777215) == 16777215:
        pcc_platform_abort()
        return
    store_i64(state_slot, 0, state + 16777217)
    if contended != 0:
        pcc_gc_record_graph_lock_wait(site, wait_started, wait_finished)


@c_abi_export("pcc_thread_graph_lock_release")
def pcc_thread_graph_lock_release(lock_word) -> int:
    """Release one object-graph lock level with one thread-local lookup.

    The outermost release frees or hands off the word, then leaves no-park
    (polling a pending stop) and returns 0; when a tripwire was deferred while
    the lock was held it returns 1 before leaving no-park. The caller reports
    the tripwire and then calls pcc_thread_no_park_exit. A release without a
    held level returns 0 and changes nothing."""
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 281474959933440) == 0:
        return 0
    state = state - 16777216
    if (state & 281474959933440) != 0:
        store_i64(state_slot, 0, state)
        return 0
    queued_state: i64 = i64(state)
    if (queued_state & _GRAPH_QUEUED_BIT) != 0:
        # Dequeue before the deferred-tripwire return or any possible park.
        # This slow branch is the only release path that reads queue TLS.
        _graph_wait_release(lock_word)
        state = int(queued_state & ~_GRAPH_QUEUED_BIT)
    else:
        atomic_store_i32(lock_word, 0, 0, "release")
    if (state & 2251799813685248) != 0:
        store_i64(state_slot, 0, state - 2251799813685248)
        return 1
    if (state & 16777215) == 0:
        pcc_platform_abort()
        return 0
    state = state - 1
    store_i64(state_slot, 0, state)
    if (state & 16777215) == 0:
        # As in pcc_thread_no_park_exit.
        if (state & 281474976710656) != 0:
            pcc_platform_abort()
            return 0
        if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") != 0:
            pcc_thread_safepoint()
    return 0


@c_abi_export("pcc_thread_graph_lock_depth")
def pcc_thread_graph_lock_depth() -> int:
    """This thread's object-graph lock nesting depth."""
    return (
        load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 281474959933440
    ) // 16777216


def _container_stripe_index(obj) -> int:
    address: int = ptr_to_int(obj)
    return ((address >> 4) ^ (address >> 13)) & 63


def _container_stripe_word(index: int):
    return ptr_add(global_addr("pcc_container_lock_stripes"), index * 128)


def _container_stripe(obj):
    return _container_stripe_word(_container_stripe_index(obj))


def _container_enter() -> None:
    """Mark this thread as a no-park container-lock holder."""
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 9007199254740992) != 0 or (state & 16777215) == 16777215:
        pcc_platform_abort()
        return
    if (state & 562949953421312) == 0:
        if pcc_current_thread_id() <= 0:
            pcc_platform_abort()
            return
        state = load_i64(state_slot, 0)
    store_i64(state_slot, 0, state + 9007199254740992 + 1)


def _container_acquire(word) -> None:
    # An uncontended stripe is one CAS on a straight path; a held stripe
    # spins as before, reading until it looks free and then trying the CAS.
    if atomic_cas_i32(word, 0, 0, 1, "acquire", "relaxed") == 0:
        return
    acquired: int = 0
    while acquired == 0:
        if atomic_load_i32(word, 0, "relaxed") == 0:
            if atomic_cas_i32(word, 0, 0, 1, "acquire", "relaxed") == 0:
                acquired = 1


def _container_exit() -> None:
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 9007199254740992) == 0 or (state & 16777215) == 0:
        pcc_platform_abort()
        return
    state = state - 9007199254740992 - 1
    store_i64(state_slot, 0, state)
    if (state & 16777215) == 0:
        # As in pcc_thread_no_park_exit.
        if (state & 281474976710656) != 0:
            pcc_platform_abort()
            return
        if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") != 0:
            pcc_thread_safepoint()


@c_abi_export("pcc_container_lock")
def pcc_container_lock(obj) -> None:
    """Lock one container for a transaction on its own memory (GC0).

    The graph lock may be held outside. The holder takes neither the graph
    lock nor another container lock (both abort), runs no user code and
    releases displaced values after unlocking. Holder and waiter are
    no-park, as the graph lock's: a stop waits for the transactions ahead of
    it, and none of them waits on anything but its own stripes. One body,
    no calls on the uncontended path (_container_enter, _container_stripe
    and _container_acquire written out).

    While one thread runs there is no one to exclude: nothing is locked. The
    holder lets no other thread run before the unlock (``_one_runs_turn``,
    ``_enter_exited``), and so the unlock finds the same answer
    (pcc/proof/lone_transaction.py).
    """
    if load_i32(global_addr("pcc_one_runs"), 0) != 0:
        holds: int = load_i32(global_addr("pcc_one_runs_holds"), 0) + 1
        store_i32(global_addr("pcc_one_runs_holds"), 0, holds)
        return
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 9007199254740992) != 0 or (state & 16777215) == 16777215:
        pcc_platform_abort()
        return
    if (state & 562949953421312) == 0:
        if pcc_current_thread_id() <= 0:
            pcc_platform_abort()
            return
        state = load_i64(state_slot, 0)
    store_i64(state_slot, 0, state + 9007199254740992 + 1)
    address: int = ptr_to_int(obj)
    word = ptr_add(
        global_addr("pcc_container_lock_stripes"),
        (((address >> 4) ^ (address >> 13)) & 63) * 128,
    )
    # As _container_acquire: one CAS when the stripe is free, the spin loop
    # only when it is held.
    if atomic_cas_i32(word, 0, 0, 1, "acquire", "relaxed") == 0:
        return
    acquired: int = 0
    while acquired == 0:
        if atomic_load_i32(word, 0, "relaxed") == 0:
            if atomic_cas_i32(word, 0, 0, 1, "acquire", "relaxed") == 0:
                acquired = 1


@c_abi_export("pcc_container_unlock")
def pcc_container_unlock(obj) -> None:
    """Release pcc_container_lock (_container_exit written out)."""
    if load_i32(global_addr("pcc_one_runs"), 0) != 0:
        holds: int = load_i32(global_addr("pcc_one_runs_holds"), 0) - 1
        store_i32(global_addr("pcc_one_runs_holds"), 0, holds)
        return
    address: int = ptr_to_int(obj)
    atomic_store_i32(
        ptr_add(
            global_addr("pcc_container_lock_stripes"),
            (((address >> 4) ^ (address >> 13)) & 63) * 128,
        ),
        0, 0, "release",
    )
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 9007199254740992) == 0 or (state & 16777215) == 0:
        pcc_platform_abort()
        return
    state = state - 9007199254740992 - 1
    store_i64(state_slot, 0, state)
    if (state & 16777215) == 0:
        # As in pcc_thread_no_park_exit.
        if (state & 281474976710656) != 0:
            pcc_platform_abort()
            return
        if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") != 0:
            pcc_thread_safepoint()


@c_abi_export("pcc_container_lock_drain")
def pcc_container_lock_drain() -> None:
    """Wait for every container transaction that began before this call.

    A reader may confirm a published word and retain the object it stands for
    inside one container transaction. A writer that first retires the word
    and then drains knows that no such reader still relies on the old one: a
    transaction that takes a stripe after the drain passed it sees the
    retirement. One stripe is held at a time, so no wait closes a cycle. The
    caller holds no container lock.
    """
    if load_i32(global_addr("pcc_one_runs"), 0) != 0:
        return
    _container_enter()
    index: int = 0
    while index < 64:
        word = _container_stripe_word(index)
        _container_acquire(word)
        atomic_store_i32(word, 0, 0, "release")
        index = index + 1
    _container_exit()


@c_abi_export("pcc_container_lock_pair")
def pcc_container_lock_pair(first, second) -> None:
    """Lock two containers for one transaction over both (GC0).

    The stripes are taken in index order, a shared stripe once. A waiter
    then holds only stripes below the one it waits for, so no wait closes a
    cycle. The holder rules are pcc_container_lock's.
    """
    if load_i32(global_addr("pcc_one_runs"), 0) != 0:
        holds: int = load_i32(global_addr("pcc_one_runs_holds"), 0) + 1
        store_i32(global_addr("pcc_one_runs_holds"), 0, holds)
        return
    low: int = _container_stripe_index(first)
    high: int = _container_stripe_index(second)
    swap: int = 0
    if high < low:
        swap = low
        low = high
        high = swap
    _container_enter()
    _container_acquire(_container_stripe_word(low))
    if high != low:
        _container_acquire(_container_stripe_word(high))


@c_abi_export("pcc_container_unlock_pair")
def pcc_container_unlock_pair(first, second) -> None:
    if load_i32(global_addr("pcc_one_runs"), 0) != 0:
        holds: int = load_i32(global_addr("pcc_one_runs_holds"), 0) - 1
        store_i32(global_addr("pcc_one_runs_holds"), 0, holds)
        return
    low: int = _container_stripe_index(first)
    high: int = _container_stripe_index(second)
    if high != low:
        atomic_store_i32(_container_stripe_word(high), 0, 0, "release")
    atomic_store_i32(_container_stripe_word(low), 0, 0, "release")
    _container_exit()


@c_abi_export("pcc_thread_note_deferred_tripwire")
def pcc_thread_note_deferred_tripwire() -> None:
    """Have the outermost graph-lock release report a deferred tripwire."""
    state_slot = global_addr("pcc_tls_thread_state_py")
    store_i64(state_slot, 0, load_i64(state_slot, 0) | 2251799813685248)


@c_abi_export("pcc_thread_no_park_exit")
def pcc_thread_no_park_exit() -> None:
    state_slot = global_addr("pcc_tls_thread_state_py")
    state: int = load_i64(state_slot, 0)
    if (state & 16777215) == 0:
        pcc_platform_abort()
        return
    state = state - 1
    store_i64(state_slot, 0, state)
    if (state & 16777215) == 0:
        # Leaving the last no-park level is pcc_thread_safepoint's poll. This
        # thread is registered (entering no-park required it) and not marked
        # parked (it is running). A stop request is the only one a poll
        # serves: no collector requests gray-batch publication any more.
        if (state & 281474976710656) != 0:
            pcc_platform_abort()
            return
        if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") == 0:
            return
        pcc_thread_safepoint()


@c_abi_export("pcc_thread_no_park_depth")
def pcc_thread_no_park_depth() -> int:
    return load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 16777215


@c_abi_export("pcc_thread_safepoint")
def pcc_thread_safepoint() -> None:
    # A normal implicit poll inside a valid lease remains suppressed. Outside
    # one, scheduler-lock ownership fails closed: a broken or missing lease
    # must not poll.
    state: int = load_i64(global_addr("pcc_tls_thread_state_py"), 0)
    if (state & 16777215) != 0:
        return
    if (state & 281474976710656) != 0:
        pcc_platform_abort()
        return
    # No collector records gray batches (only the removed tracing
    # collectors did), so a poll has no batch to publish.
    # Nothing requested and nothing to undo: this thread is registered
    # (pcc_current_thread_id admits a newcomer under the world lock), it is
    # not still marked parked from an earlier stop, and either no stop is
    # pending or this thread owns it (an owner never parks for its own stop,
    # and only the owner changes the owner word). A stop requested after this
    # read waits for this thread's next poll, as it waits for any running
    # mutator. Taking the world lock on every poll put it on every graph
    # unlock, allocation gate and, inside a stopped-world collection, every
    # object the collector frees.
    if (state & 1125899906842624) == 0 and (state & 562949953421312) != 0:
        if atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire") == 0:
            return
        if _world_i64(global_addr("pcc_stop_owner_thread_id_py")) == _tls_i64(
            global_addr("pcc_tls_thread_id_py")
        ):
            return
    if _world_init() != 0:
        pcc_platform_abort()
        return
    self_id = pcc_current_thread_id()
    lock = global_load_ptr("pcc_world_lock_py")
    cond = global_load_ptr("pcc_world_cond_py")
    trace_records = null()
    trace_count: int = 0
    trace_epoch: int = 0
    if pcc_thread_stop_requested_acquire() != 0:
        # Observation/intent only: owner polls and a racing resume need not
        # suspend. Actual waits are reported separately after world unlock.
        _thread_trace(13, 0, 0, null())
    pthread_mutex_lock(lock)
    while load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0 and _world_i64(
        global_addr("pcc_stop_owner_thread_id_py")
    ) != self_id:
        if _suspend_permitted(lock) == 0:
            return
        epoch = _world_i64(global_addr("pcc_stop_epoch_py"))
        if trace_epoch != epoch:
            if ptr_is_null(trace_records):
                trace_records = stack_alloc(128)
            if trace_count < 8:
                store_i64(trace_records, trace_count * 16, epoch)
                store_i64(trace_records, trace_count * 16 + 8, 0)
            trace_count = trace_count + 1
            trace_epoch = epoch
        if _state_parked() == 0 or _tls_i64(
            global_addr("pcc_tls_parked_epoch_py")
        ) != epoch:
            _state_set_parked(1)
            _tls_store_i64(global_addr("pcc_tls_parked_epoch_py"), epoch)
            _thread_record_mark(1, frame_address())
            _world_store_i64(
                global_addr("pcc_parked_thread_count_py"),
                _world_i64(global_addr("pcc_parked_thread_count_py")) + 1,
            )
            _notify_stop_owner_ready()
        if trace_count <= 8:
            offset: int = (trace_count - 1) * 16 + 8
            store_i64(trace_records, offset, load_i64(trace_records, offset) + 1)
        pthread_cond_wait(cond, lock)
    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0:
        _state_set_parked(0)
        _tls_store_i64(global_addr("pcc_tls_parked_epoch_py"), 0)
        _thread_record_mark(0, null())
    pthread_mutex_unlock(lock)
    _flush_suspend_trace(trace_records, trace_count, trace_epoch, self_id)


@c_abi_export("pcc_thread_owns_stopped_world")
def pcc_thread_owns_stopped_world() -> int:
    if _world_init() != 0:
        return 0
    self_id = _tls_i64(global_addr("pcc_tls_thread_id_py"))
    if self_id == 0:
        return 0
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    owns = 0
    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0 and _world_i64(
        global_addr("pcc_stop_owner_thread_id_py")
    ) == self_id:
        owns = 1
    pthread_mutex_unlock(lock)
    return owns


@c_abi_export("pcc_thread_world_stop_epoch_held")
def pcc_thread_world_stop_epoch_held() -> int:
    """The epoch of the stopped world when the calling thread holds it, else
    -1. Two calls answering the same epoch bracket runtime code during which
    every other mutator stayed parked: only the holder resumes the world, and
    each outermost stop takes a new epoch. The holder reads its own state, so
    no lock is needed."""
    if atomic_load_i32(global_addr("pcc_thread_world_stop_py"), 0, "acquire") == 0:
        return -1
    if _world_i64(global_addr("pcc_stop_owner_thread_id_py")) != pcc_current_thread_id():
        return -1
    return _world_i64(global_addr("pcc_stop_epoch_py"))


@c_abi_export("pcc_thread_registration_waiter_count")
def pcc_thread_registration_waiter_count() -> int:
    # The diagnostic itself must not let a raw newcomer cross an active stop.
    pcc_current_thread_id()
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    count = _world_i64(global_addr("pcc_registration_waiter_count_py"))
    pthread_mutex_unlock(lock)
    return count


@c_abi_export("pcc_stop_the_world")
def pcc_stop_the_world() -> int:
    # A scheduler-lock owner cannot wait for mutators that need this lock,
    # nor a container-lock owner for mutators waiting on its container.
    if (
        load_i64(global_addr("pcc_tls_thread_state_py"), 0)
        & (281474976710656 | 9007199254740992)
    ) != 0:
        pcc_platform_abort()
        return -1
    if _world_init() != 0:
        return -1
    self_id = pcc_current_thread_id()
    # A thread in a blocking region has said that it touches no object.
    if _in_blocking_region() != 0:
        pcc_platform_abort()
        return -1
    lock = global_load_ptr("pcc_world_lock_py")
    cond = global_load_ptr("pcc_world_cond_py")
    trace_records = null()
    trace_count: int = 0
    trace_epoch: int = 0
    _thread_trace(16, 0, 0, null())
    pthread_mutex_lock(lock)
    while load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0 and _world_i64(
        global_addr("pcc_stop_owner_thread_id_py")
    ) != self_id:
        if _suspend_permitted(lock) == 0:
            return -1
        epoch = _world_i64(global_addr("pcc_stop_epoch_py"))
        if trace_epoch != epoch:
            if ptr_is_null(trace_records):
                trace_records = stack_alloc(128)
            if trace_count < 8:
                store_i64(trace_records, trace_count * 16, epoch)
                store_i64(trace_records, trace_count * 16 + 8, 0)
            trace_count = trace_count + 1
            trace_epoch = epoch
        if _state_parked() == 0 or _tls_i64(
            global_addr("pcc_tls_parked_epoch_py")
        ) != epoch:
            _state_set_parked(1)
            _tls_store_i64(global_addr("pcc_tls_parked_epoch_py"), epoch)
            _thread_record_mark(1, frame_address())
            _world_store_i64(
                global_addr("pcc_parked_thread_count_py"),
                _world_i64(global_addr("pcc_parked_thread_count_py")) + 1,
            )
            _notify_stop_owner_ready()
        if trace_count <= 8:
            offset: int = (trace_count - 1) * 16 + 8
            store_i64(trace_records, offset, load_i64(trace_records, offset) + 1)
        pthread_cond_wait(cond, lock)
    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0 and _state_parked() != 0:
        _state_set_parked(0)
        _tls_store_i64(global_addr("pcc_tls_parked_epoch_py"), 0)
        _thread_record_mark(0, null())
    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0:
        _world_store_i64(
            global_addr("pcc_stop_depth_py"),
            _world_i64(global_addr("pcc_stop_depth_py")) + 1,
        )
        epoch = _world_i64(global_addr("pcc_stop_epoch_py"))
        depth = _world_i64(global_addr("pcc_stop_depth_py"))
        pthread_mutex_unlock(lock)
        _flush_suspend_trace(trace_records, trace_count, trace_epoch, self_id)
        _thread_trace(18, epoch, depth, null())
        return 0
    if atomic_load_i32(
        global_addr("pcc_thread_conservative_roots_enabled"), 0, "acquire"
    ) != 0:
        _thread_snapshot_roots(global_load_ptr("pcc_tls_thread_record_py"))
    atomic_store_i32(
        global_addr("pcc_thread_world_stop_py"), 0, 1, "release"
    )
    atomic_store_i32(
        global_addr("pcc_thread_stop_requested"), 0, 1, "release"
    )
    _world_store_i64(global_addr("pcc_stop_owner_thread_id_py"), self_id)
    _world_store_i64(global_addr("pcc_stop_depth_py"), 1)
    epoch = _world_i64(global_addr("pcc_stop_epoch_py")) + 1
    if epoch <= 0:
        epoch = 1
    _world_store_i64(global_addr("pcc_stop_epoch_py"), epoch)
    _world_store_i64(global_addr("pcc_parked_thread_count_py"), 0)
    # The owner waits on its ready condition, which an arrival signals once
    # every other mutator is parked or exited. Waiting on the world
    # condition, where parked peers wait, each arrival had to broadcast it:
    # k arrivals woke the peers already parked about k*k/2 times, each to
    # take this lock only to wait again, and the last arrival queued for the
    # lock behind them.
    ready = global_load_ptr("pcc_world_ready_cond_py")
    global_store_ptr("pcc_world_active_ready_cond_py", ready)
    # Awakening mutators from a prior epoch still uses the world condition.
    pcc_cond_broadcast(cond)
    while _world_i64(global_addr("pcc_live_thread_count_py")) > 1 and _world_i64(
        global_addr("pcc_parked_thread_count_py")
    ) + _world_i64(global_addr("pcc_exited_thread_count_py")) < _world_i64(
        global_addr("pcc_live_thread_count_py")
    ) - 1:
        if _suspend_permitted(lock) == 0:
            return -1
        pthread_cond_wait(ready, lock)
    # Every other mutator is parked or exited: none of them polls before the
    # world resumes (a thread leaving an exited wait or registering checks
    # the stopped world under this lock), so this thread's own polls while
    # it holds the world take the fast path.
    atomic_store_i32(
        global_addr("pcc_thread_stop_requested"), 0, 0, "release"
    )
    live = _world_i64(global_addr("pcc_live_thread_count_py"))
    pthread_mutex_unlock(lock)
    _flush_suspend_trace(trace_records, trace_count, trace_epoch, self_id)
    _thread_trace(17, epoch, live, null())
    # Every parked thread's staged allocations enter the object list and
    # index before the holder walks either.
    return 0


@c_abi_export("pcc_resume_world")
def pcc_resume_world() -> int:
    if _world_init() != 0:
        return -1
    self_id = pcc_current_thread_id()
    lock = global_load_ptr("pcc_world_lock_py")
    cond = global_load_ptr("pcc_world_cond_py")
    _thread_trace(19, 0, 0, null())
    # A stop that moved objects rewrites every reference to them before any
    # mutator runs again: running threads load slots without asking whether
    # a value was forwarded. Only the owner writes these words while it owns
    # the world, and only its outermost resume releases it.
    pthread_mutex_lock(lock)
    epoch = _world_i64(global_addr("pcc_stop_epoch_py"))
    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0 or _world_i64(
        global_addr("pcc_stop_owner_thread_id_py")
    ) != self_id:
        pthread_mutex_unlock(lock)
        _thread_trace(23, epoch, -1, null())
        return -1
    depth = _world_i64(global_addr("pcc_stop_depth_py"))
    if depth > 1:
        _world_store_i64(global_addr("pcc_stop_depth_py"), depth - 1)
        pthread_mutex_unlock(lock)
        _thread_trace(21, epoch, depth - 1, null())
        return 0
    atomic_store_i32(
        global_addr("pcc_thread_stop_requested"), 0, 0, "release"
    )
    atomic_store_i32(
        global_addr("pcc_thread_world_stop_py"), 0, 0, "release"
    )
    _world_store_i64(global_addr("pcc_stop_owner_thread_id_py"), 0)
    _world_store_i64(global_addr("pcc_stop_depth_py"), 0)
    _world_store_i64(global_addr("pcc_parked_thread_count_py"), 0)
    global_store_ptr("pcc_world_active_ready_cond_py", null())
    _one_runs_ask()
    pcc_cond_broadcast(cond)
    pthread_mutex_unlock(lock)
    _thread_trace(20, epoch, 0, null())
    return 0


@c_abi_export("pcc_thread_world_release_held")
def pcc_thread_world_release_held() -> int:
    """Resume the world this thread holds, at every nested depth.

    A collector runs user code -- finalizers, weakref callbacks -- only with
    the world running (CPython's gc_collect_internal does the same): a
    parked mutator may hold a lock that code takes. Returns the depth to
    restore with pcc_thread_world_reacquire_held, or 0 when this thread holds
    no stopped world and nothing was resumed.
    """
    if pcc_thread_world_stop_epoch_held() < 0:
        return 0
    depth: int = _world_i64(global_addr("pcc_stop_depth_py"))
    record = global_load_ptr("pcc_tls_thread_record_py")
    store_i64(record, _THREAD_RELEASED_DEPTH, load_i64(record, _THREAD_RELEASED_DEPTH) + depth)
    released: int = 0
    while released < depth:
        if pcc_resume_world() != 0:
            pcc_platform_abort()
            return released
        released = released + 1
    return depth


@c_abi_export("pcc_thread_world_reacquire_held")
def pcc_thread_world_reacquire_held(depth: int) -> None:
    """Stop the world again to the depth pcc_thread_world_release_held gave.

    Each stop takes a new epoch, so verdicts of the released world are
    revalidated by their owners; a stop that must wait parks at a safepoint.
    """
    stopped: int = 0
    while stopped < depth:
        _stop_until_held()
        stopped = stopped + 1
    if depth > 0:
        record = global_load_ptr("pcc_tls_thread_record_py")
        store_i64(record, _THREAD_RELEASED_DEPTH, load_i64(record, _THREAD_RELEASED_DEPTH) - depth)


def _stop_until_held() -> None:
    while pcc_stop_the_world() != 0:
        pcc_thread_safepoint()


def _finalizers_run_elsewhere() -> int:
    # The caller holds the world.
    own = global_load_ptr("pcc_tls_thread_record_py")
    node = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(node) == 0:
        if ptr_to_int(node) != ptr_to_int(own) and load_i64(node, _THREAD_RELEASED_DEPTH) != 0:
            return 1
        node = load_ptr(node, 0)
    return 0


@c_abi_export("pcc_thread_fork_prepare")
def pcc_thread_fork_prepare() -> None:
    """Stop the program where a copy with this thread alone can go on.

    The new process has no other thread, and what those were doing stays as
    it was. While the world is held none of them is in the middle of changing
    an object, of a step of the collector or of a section under a lock of the
    runtime that spins: those sections never park. A thread that is starting
    or ending is not part of the world, and allocates, so this one takes the
    world's mutex and the allocator's lock too. That leaves the mutexes and
    conditions, which _primitive_current starts afresh in the new process.

    A collection lets the world go while it runs finalizers, with the garbage
    it found in no list. It gets a second to end. One that a finalizer keeps
    longer, perhaps by waiting for this very thread, is copied as it is: the
    new process takes it for a running one, so it frees what falls to a count
    of zero and never looks for cycles.
    """
    waited: int = 0
    _stop_until_held()
    while waited < 1000 and _finalizers_run_elsewhere() != 0:
        pcc_resume_world()
        entered: int = _enter_exited(frame_address())
        pcc_platform_sleep_ns(1000000)
        _leave_exited(entered)
        waited = waited + 1
        _stop_until_held()
    pthread_mutex_lock(global_load_ptr("pcc_world_lock_py"))
    pcc_allocator_lock_acquire()


@c_abi_export("pcc_thread_fork_finish")
def pcc_thread_fork_finish(pid: int) -> None:
    """Go on after the fork that pcc_thread_fork_prepare came before: ``pid``
    is 0 in the new process."""
    pcc_allocator_lock_release()
    if pid != 0:
        pthread_mutex_unlock(global_load_ptr("pcc_world_lock_py"))
        pcc_resume_world()
        return
    generation: int = atomic_load_i64(global_addr("pcc_fork_generation_py"), 0, "acquire") + 1
    _world_store_i64(global_addr("pcc_fork_survivor_thread_id_py"), pcc_current_thread_id())
    atomic_store_i64(global_addr("pcc_fork_generation_py"), 0, generation, "release")
    _primitive_current(global_load_ptr("pcc_world_lock_py"), 0)
    _primitive_current(global_load_ptr("pcc_world_cond_py"), 1)
    _primitive_current(global_load_ptr("pcc_world_ready_cond_py"), 1)
    _world_become_sole()
    pcc_extension_lock_after_fork_child()
    pcc_gc_after_fork_child()


def _thread_records_keep_own() -> None:
    # The other threads' stacks and registered roots stay mapped, and the
    # references in them are counted, so nothing that they name is freed.
    own = global_load_ptr("pcc_tls_thread_record_py")
    node = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(node) == 0:
        following = load_ptr(node, 0)
        if ptr_to_int(node) != ptr_to_int(own):
            free(load_ptr(node, _THREAD_ROOT_DATA))
            free(node)
        node = following
    store_ptr(own, 0, null())
    store_i64(own, _THREAD_SYSTEM, pcc_system_thread_identity())
    global_store_ptr("pcc_thread_records_head_py", own)


def _world_become_sole() -> None:
    """In the new process of a fork, leave the thread that held the world as
    the only one, running, in no stop."""
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    _thread_records_keep_own()
    _world_store_i64(global_addr("pcc_registration_waiter_count_py"), 0)
    global_store_ptr("pcc_world_active_ready_cond_py", null())
    _world_store_i64(global_addr("pcc_live_thread_count_py"), 1)
    _world_store_i64(global_addr("pcc_exited_thread_count_py"), 0)
    _world_store_i64(global_addr("pcc_parked_thread_count_py"), 0)
    _world_store_i64(global_addr("pcc_stop_owner_thread_id_py"), 0)
    _world_store_i64(global_addr("pcc_stop_depth_py"), 0)
    # The thread that held the world is the one that ran alone, if one did.
    _world_store_i64(global_addr("pcc_one_runs_waiters_py"), 0)
    atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 0, "release")
    atomic_store_i32(global_addr("pcc_thread_world_stop_py"), 0, 0, "release")
    pthread_mutex_unlock(lock)


@c_abi_export("pcc_thread_vanished")
def pcc_thread_vanished(handle) -> int:
    """Whether the thread of ``handle`` ran in the process that this one was
    copied from, and is not here."""
    if load_i64(handle, _HANDLE_GENERATION) == atomic_load_i64(
            global_addr("pcc_fork_generation_py"), 0, "acquire"):
        return 0
    survivor: int = _world_i64(global_addr("pcc_fork_survivor_thread_id_py"))
    return 0 if load_i64(handle, _HANDLE_THREAD_ID) == survivor else 1


def _handle_dispose(handle) -> None:
    pcc_cond_free(load_ptr(handle, 32))
    pcc_mutex_free(load_ptr(handle, 8))
    free(handle)


pcc_allocator_thread_cache_drain = extern(
    "pcc_allocator_thread_cache_drain", (), c_void
)


@c_abi_export("pcc_thread_unregister_current")
def pcc_thread_unregister_current() -> None:
    if (load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 281474976710656) != 0:
        pcc_platform_abort()
        return
    if pcc_thread_no_park_depth() != 0 or _one_runs_holding() != 0:
        pcc_platform_abort()
        return
    if load_i32(global_addr("pcc_tls_unregister_in_progress_py"), 0) != 0:
        pcc_platform_abort()
        return
    if _tls_i64(global_addr("pcc_tls_thread_id_py")) == 0:
        return
    # Exited threads are excluded from the stop's live-running set. They must
    # complete their original blocking_leave token before cleanup or detach;
    # otherwise a stopped-world visitor could read their disappearing stack.
    # A running thread remains counted through cleanup and cannot disappear
    # after the collector has completed its stop admission.
    if pcc_thread_is_running() == 0:
        pcc_platform_abort()
        return
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)) == 0:
        pcc_platform_abort()
        return
    arena = load_ptr(record, _THREAD_LOCAL_ROOT_ARENA)
    if ptr_is_null(arena) == 0 and (load_i64(arena, 24) != 0 or load_i64(arena, 32) != 0):
        pcc_platform_abort()
        return
    # The owner must finish the active stop before leaving the live set. This
    # check precedes exception/buffer cleanup because either can decref and
    # reenter runtime code.
    if pcc_thread_owns_stopped_world() != 0:
        pcc_platform_abort()
        return
    store_i32(global_addr("pcc_tls_unregister_in_progress_py"), 0, 1)
    # The current-exception slot owns its reference and, in the pcc-Python
    # runtime, publishes its native-TLS address through the common GC root
    # registry, which a live thread keeps while its slot is empty.  Retire
    # both before the pthread's TLS storage disappears.
    py_clear_exception()
    py_tls_exc_retire_root()
    store_i32(global_addr("pcc_tls_exit_unregisters_py"), 0, 0)
    pcc_gc_thread_unregister_buffers()
    pcc_allocator_thread_cache_drain()
    if _world_init() != 0:
        pcc_platform_abort()
        return
    lock = global_load_ptr("pcc_world_lock_py")
    pthread_mutex_lock(lock)
    self_id = _tls_i64(global_addr("pcc_tls_thread_id_py"))
    # Cleanup above can decref and reenter.  Revalidate depth and STW
    # ownership under the same lock that protects live/owner accounting.
    if pcc_thread_no_park_depth() != 0 or pcc_thread_is_running() == 0 or (
        self_id != 0
        and load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0
        and _world_i64(global_addr("pcc_stop_owner_thread_id_py")) == self_id
    ):
        pthread_mutex_unlock(lock)
        pcc_platform_abort()
        return
    if self_id != 0:
        if _state_parked() != 0:
            _state_set_parked(0)
            parked = _world_i64(global_addr("pcc_parked_thread_count_py"))
            if parked > 0:
                _world_store_i64(
                    global_addr("pcc_parked_thread_count_py"), parked - 1
                )
            _tls_store_i64(global_addr("pcc_tls_parked_epoch_py"), 0)
        # This asks for the thread's number.
        _one_runs_end()
        _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)
        state_slot = global_addr("pcc_tls_thread_state_py")
        unregistered: int = load_i64(state_slot, 0)
        if (unregistered & 562949953421312) != 0:
            store_i64(state_slot, 0, unregistered - 562949953421312)
        _thread_record_unlink()
        live = _world_i64(global_addr("pcc_live_thread_count_py"))
        if live > 0:
            _world_store_i64(global_addr("pcc_live_thread_count_py"), live - 1)
        _one_runs_ask()
        # The normal wakeup may also serve a registration/resume waiter.
        # A changed live count must reach a private stop-owner wait as well.
        ready = global_load_ptr("pcc_world_active_ready_cond_py")
        if not ptr_is_null(ready):
            _signal_stop_owner_when_ready(ready)
        pcc_cond_broadcast(global_load_ptr("pcc_world_cond_py"))
    pthread_mutex_unlock(lock)
    # All exception/buffer/allocator cleanup that can reenter graph locking
    # has finished, and no other mutator can still name our detached node.
    node = global_load_ptr("pcc_tls_graph_wait_node_py")
    if ptr_is_null(node) == 0:
        if ptr_is_null(load_ptr(node, _GRAPH_WAIT_CONTEXT)) == 0:
            pcc_platform_abort()
            return
        global_store_ptr("pcc_tls_graph_wait_node_py", null())
        pthread_cond_destroy(ptr_add(node, _GRAPH_WAIT_COND))
        pthread_mutex_destroy(ptr_add(node, _GRAPH_WAIT_MUTEX))
        free(load_ptr(node, _GRAPH_WAIT_ALLOCATION))
    store_i32(global_addr("pcc_tls_unregister_in_progress_py"), 0, 0)


@c_abi_export("pcc_thread_trampoline_py")
def _thread_trampoline(start):
    thread_enter_event: int = 2
    thread_exit_event: int = 3
    entry = load_ptr(start, 0)
    arg = load_ptr(start, 8)
    handle = load_ptr(start, 16)
    free(start)
    store_i64(handle, _HANDLE_THREAD_ID, pcc_current_thread_id())
    store_i32(global_addr("pcc_tls_exit_unregisters_py"), 0, 1)
    pcc_thread_safepoint()
    _thread_log(thread_enter_event, 0, handle)
    result = call_ptr1(entry, arg)
    # Callback return precedes result publication and TLS teardown.
    _thread_log(thread_exit_event, 0, handle)
    state_lock = load_ptr(handle, 8)
    if pcc_mutex_lock(state_lock) != 0:
        pcc_platform_abort()
        return result
    store_ptr(handle, 24, result)
    if pcc_mutex_unlock(state_lock) != 0:
        pcc_platform_abort()
        return result
    # The tail below uses the condition without pcc_cond_broadcast.
    _primitive_current(load_ptr(handle, 32), 1)
    # Keep done clear while cleanup can park: join must keep polling until
    # this pthread leaves the live set.  Publishing done earlier lets join
    # block in pthread_join while teardown and a collector wait for its poll.
    pcc_thread_unregister_current()
    # Final handoff uses only the raw platform lock and allocator.  No logger,
    # safepoint-aware mutex wrapper, callback or registration may run here.
    # A detacher that sees done == 0 leaves the handle for this tail; otherwise
    # the same lock transfers disposal to it.  Both cannot own the handle.
    if pthread_mutex_lock(state_lock) != 0:
        pcc_platform_abort()
        return result
    store_i32(handle, 16, 1)
    detached = load_i32(handle, 20)
    done_cond = load_ptr(handle, 32)
    # The joiner waits on done_cond under state_lock; broadcasting before the
    # unlock is the last touch of a joinable handle.
    pthread_cond_broadcast(done_cond)
    if pthread_mutex_unlock(state_lock) != 0:
        pcc_platform_abort()
        return result
    if detached != 0:
        pthread_cond_destroy(done_cond)
        free(done_cond)
        pthread_mutex_destroy(state_lock)
        free(state_lock)
        free(handle)
    return result


@c_abi_export("pcc_thread_start")
def pcc_thread_start(out, entry, arg) -> int:
    thread_start_event: int = 1
    thread_start_failed_event: int = 6
    invalid_argument: int = -1
    handle_allocation_failed: int = -2
    state_lock_allocation_failed: int = -3
    start_allocation_failed: int = -4
    done_cond_allocation_failed: int = -5
    if ptr_is_null(out) or ptr_is_null(entry):
        _thread_log(thread_start_failed_event, invalid_argument, null())
        return -1
    # Handle: pthread@0, state_lock@8, done@16 (i32), detached@20 (i32),
    # result@24, done_cond@32 (signalled under state_lock when done is set),
    # fork generation@40, thread id@48 (0 until the thread has it).
    handle = malloc(_HANDLE_BYTES)
    if ptr_is_null(handle):
        _thread_log(thread_start_failed_event, handle_allocation_failed, null())
        return -1
    state_lock = pcc_mutex_new()
    if ptr_is_null(state_lock):
        free(handle)
        _thread_log(thread_start_failed_event, state_lock_allocation_failed, null())
        return -1
    done_cond = pcc_cond_new()
    if ptr_is_null(done_cond):
        pcc_mutex_free(state_lock)
        free(handle)
        _thread_log(thread_start_failed_event, done_cond_allocation_failed, null())
        return -1
    store_ptr(handle, 0, null())
    store_ptr(handle, 8, state_lock)
    store_i32(handle, 16, 0)
    store_i32(handle, 20, 0)
    store_ptr(handle, 24, null())
    store_ptr(handle, 32, done_cond)
    store_i64(handle, _HANDLE_GENERATION, atomic_load_i64(global_addr("pcc_fork_generation_py"), 0, "acquire"))
    store_i64(handle, _HANDLE_THREAD_ID, 0)
    start = malloc(24)
    if ptr_is_null(start):
        pcc_cond_free(done_cond)
        pcc_mutex_free(state_lock)
        free(handle)
        _thread_log(thread_start_failed_event, start_allocation_failed, null())
        return -1
    store_ptr(start, 0, entry)
    store_ptr(start, 8, arg)
    store_ptr(start, 16, handle)
    # Attempt is logged before creation, even when the child runs immediately.
    _thread_log(thread_start_event, 0, handle)
    status = pcc_os_thread_create(
        handle, function_addr("pcc_thread_trampoline_py"), start
    )
    if status != 0:
        _thread_log(thread_start_failed_event, status, handle)
        free(start)
        pcc_cond_free(done_cond)
        pcc_mutex_free(state_lock)
        free(handle)
        return -1
    store_ptr(out, 0, handle)
    return 0


@c_abi_export("pcc_thread_join")
def pcc_thread_join(handle, result_out) -> int:
    thread_join_event: int = 4
    thread_joined_event: int = 5
    thread_join_failed_event: int = 7
    invalid_argument: int = -1
    if ptr_is_null(handle):
        _thread_log(thread_join_failed_event, invalid_argument, null())
        return -1
    _thread_log(thread_join_event, 0, handle)
    if pcc_thread_vanished(handle) != 0:
        # It ended with the process that had it. There is nothing to wait for.
        if ptr_is_null(result_out) == 0:
            store_ptr(result_out, 0, load_ptr(handle, 24))
        _thread_log(thread_joined_event, 0, handle)
        _handle_dispose(handle)
        return 0
    state_lock = load_ptr(handle, 8)
    done_cond = load_ptr(handle, 32)
    if pcc_mutex_lock(state_lock) != 0:
        _thread_log(thread_join_failed_event, invalid_argument, handle)
        return -1
    # The condition wait runs exited: a collector walks this joiner's stack
    # instead of waiting for it, so the exiting thread's teardown may park.
    while load_i32(handle, 16) == 0:
        if pcc_cond_wait(done_cond, state_lock) != 0:
            pcc_mutex_unlock(state_lock)
            _thread_log(thread_join_failed_event, invalid_argument, handle)
            return -1
    local_result = load_ptr(handle, 24)
    pcc_mutex_unlock(state_lock)
    joined = stack_alloc(8)
    store_ptr(joined, 0, null())
    result = pthread_join(load_ptr(handle, 0), joined)
    if ptr_is_null(result_out) == 0:
        value = local_result
        if result == 0:
            value = load_ptr(joined, 0)
        store_ptr(result_out, 0, value)
    # Correlation handle remains valid until the following free.
    if result == 0:
        _thread_log(thread_joined_event, 0, handle)
    else:
        _thread_log(thread_join_failed_event, result, handle)
    pcc_cond_free(done_cond)
    pcc_mutex_free(state_lock)
    free(handle)
    if result == 0:
        return 0
    return -1


@c_abi_export("pcc_thread_detach")
def pcc_thread_detach(handle) -> None:
    thread_detach_event: int = 8
    if ptr_is_null(handle):
        return
    # This void API records a request; the child may free handle after unlock.
    _thread_log(thread_detach_event, 0, handle)
    if pcc_thread_vanished(handle) != 0:
        _handle_dispose(handle)
        return
    pthread_detach(load_ptr(handle, 0))
    state_lock = load_ptr(handle, 8)
    pcc_mutex_lock(state_lock)
    store_i32(handle, 20, 1)
    done = load_i32(handle, 16)
    pcc_mutex_unlock(state_lock)
    if done != 0:
        pcc_cond_free(load_ptr(handle, 32))
        pcc_mutex_free(state_lock)
        free(handle)


pcc_gc_local_frame_destroy = extern("pcc_gc_local_frame_destroy", (c_ptr,), c_void)
pcc_gc_local_frame_contains = extern("pcc_gc_local_frame_contains", (c_ptr, c_ptr), c_int64)
pcc_gc_local_frame_visit_stopped = extern("pcc_gc_local_frame_visit_stopped", (c_ptr, c_ptr, c_ptr, c_int64), c_int64)
pcc_gc_local_frame_slot_count = extern("pcc_gc_local_frame_slot_count", (c_ptr,), c_int64)


@c_abi_export("pcc_thread_local_root_arena_get")
def pcc_thread_local_root_arena_get():
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(record):
        return null()
    return load_ptr(record, _THREAD_LOCAL_ROOT_ARENA)


@c_abi_export("pcc_thread_local_root_arena_set")
def pcc_thread_local_root_arena_set(arena) -> None:
    if pcc_thread_is_running() == 0 or pcc_thread_no_park_depth() <= 0:
        pcc_platform_abort()
        return
    record = global_load_ptr("pcc_tls_thread_record_py")
    if ptr_is_null(arena) or ptr_is_null(load_ptr(record, _THREAD_LOCAL_ROOT_ARENA)) == 0 or load_i64(arena, 48) != load_i64(record, 8):
        pcc_platform_abort()
        return
    store_ptr(record, _THREAD_LOCAL_ROOT_ARENA, arena)


@c_abi_export("pcc_thread_local_root_slots_stopped")
def pcc_thread_local_root_slots_stopped() -> int:
    if pcc_thread_owns_stopped_world() == 0:
        pcc_platform_abort()
        return -1
    total: int = 0
    record = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(record) == 0:
        total = total + pcc_gc_local_frame_slot_count(load_ptr(record, _THREAD_LOCAL_ROOT_ARENA))
        record = load_ptr(record, 0)
    return total


# Native root frames are caller-owned stack descriptors, never registry nodes.
# Frame: previous@0, range storage@8, used@16, capacity@24, owner thread id@32.
# Range: slot base@0, signed count@8 (negative = borrowed, positive = owned).
# This kernel is built with implicit polls disabled. Only the current thread
# mutates its head/ranges; collectors read them while holding the stopped world.
_NATIVE_FRAME_PREVIOUS: int = 0
_NATIVE_FRAME_RANGES: int = 8
_NATIVE_FRAME_CAPACITY: int = 24
_NATIVE_FRAME_USED: int = 16
_NATIVE_FRAME_OWNER: int = 32
_NATIVE_FRAME_BYTES: int = 40
_NATIVE_RANGE_BYTES: int = 16


@c_abi_export("pcc_gc_native_frame_enter")
def pcc_gc_native_frame_enter(frame, ranges, capacity: int) -> int:
    if (ptr_is_null(frame) or ptr_is_null(ranges) or capacity <= 0
            or capacity > 576460752303423487):
        pcc_platform_abort()
        return -1
    # One state load serves the no-park depth (its low 24 bits, as in
    # pcc_thread_no_park_depth) and the running check.
    state: int = load_i64(global_addr("pcc_tls_thread_state_py"), 0)
    if (state & 16777215) == 0:
        pcc_platform_abort()
        return -1
    record = _running_thread_record_for(state)
    if ptr_is_null(record) != 0:
        pcc_platform_abort()
        return -1
    if load_i64(frame, _NATIVE_FRAME_OWNER) != 0:
        pcc_platform_abort()
        return -1
    memset(ranges, 0, capacity * _NATIVE_RANGE_BYTES)
    store_ptr(frame, _NATIVE_FRAME_PREVIOUS, load_ptr(record, _THREAD_NATIVE_FRAME_HEAD))
    store_ptr(frame, _NATIVE_FRAME_RANGES, ranges)
    store_i64(frame, _NATIVE_FRAME_CAPACITY, capacity)
    store_i64(frame, _NATIVE_FRAME_USED, 0)
    store_i64(frame, _NATIVE_FRAME_OWNER, load_i64(record, 8))
    store_ptr(record, _THREAD_NATIVE_FRAME_HEAD, frame)
    return 0


@c_abi_export("pcc_gc_native_frame_leave")
def pcc_gc_native_frame_leave(frame) -> int:
    # No poll, callback, allocation or deallocation after the last root leaves.
    # A raw result is captured/transferred by the enclosing no-poll adapter.
    if ptr_is_null(frame):
        pcc_platform_abort()
        return -1
    record = _running_thread_record()
    if ptr_is_null(record) != 0:
        pcc_platform_abort()
        return -1
    if (ptr_to_int(load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)) != ptr_to_int(frame)
            or load_i64(frame, _NATIVE_FRAME_OWNER) != load_i64(record, 8)):
        pcc_platform_abort()
        return -1
    store_ptr(record, _THREAD_NATIVE_FRAME_HEAD, load_ptr(frame, _NATIVE_FRAME_PREVIOUS))
    store_ptr(frame, _NATIVE_FRAME_PREVIOUS, null())
    store_i64(frame, _NATIVE_FRAME_OWNER, 0)
    return 0


@c_abi_export("pcc_thread_native_slots_conservative")
def _native_slots_conservative(slots) -> int:
    """1 when the conservative stack scan already roots ``slots``: the
    count-free collectors scan every word of every stopped thread's stack
    and keep in place what those words name, so a native root range in
    this thread's own stack needs no binding (as a scheduler root in the
    stack needs no registration, pcc_gc_stack_slot_root_is_conservative)."""
    if atomic_load_i32(
        global_addr("pcc_thread_conservative_roots_enabled"), 0, "acquire"
    ) == 0:
        return 0
    high: int = pcc_thread_stack_high()
    address: int = ptr_to_int(slots)
    if high == 0 or address < ptr_to_int(frame_address()) or address >= high:
        return 0
    return 1


@c_abi_export("pcc_gc_native_root_bind_range")
def pcc_gc_native_root_bind_range(slots, signed_count: int):
    if (ptr_is_null(slots) or signed_count == 0 or signed_count < -1152921504606846975
            or signed_count > 1152921504606846975):
        pcc_platform_abort()
        return null()
    if _native_slots_conservative(slots) != 0:
        return global_addr("pcc_thread_native_root_stack_handle")
    record = _running_thread_record()
    if ptr_is_null(record) != 0:
        pcc_platform_abort()
        return null()
    frame = load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)
    if ptr_is_null(frame) or load_i64(frame, _NATIVE_FRAME_OWNER) != load_i64(record, 8):
        pcc_platform_abort()
        return null()
    ranges = load_ptr(frame, _NATIVE_FRAME_RANGES)
    used: int = load_i64(frame, _NATIVE_FRAME_USED)
    index: int = 0
    while index < used:
        entry = ptr_add(ranges, index * _NATIVE_RANGE_BYTES)
        if ptr_is_null(load_ptr(entry, 0)):
            store_i64(entry, 8, signed_count)
            store_ptr(entry, 0, slots)
            return entry
        index = index + 1
    if used >= load_i64(frame, _NATIVE_FRAME_CAPACITY):
        pcc_platform_abort()
        return null()
    entry = ptr_add(ranges, used * _NATIVE_RANGE_BYTES)
    store_i64(entry, 8, signed_count)
    store_ptr(entry, 0, slots)
    store_i64(frame, _NATIVE_FRAME_USED, used + 1)
    return entry


@c_abi_export("pcc_gc_native_root_unbind")
def pcc_gc_native_root_unbind(entry) -> None:
    if ptr_is_null(entry):
        return
    if ptr_to_int(entry) == ptr_to_int(global_addr("pcc_thread_native_root_stack_handle")):
        return
    record = _running_thread_record()
    if ptr_is_null(record) != 0:
        pcc_platform_abort()
        return
    frame = load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)
    while ptr_is_null(frame) == 0:
        ranges = load_ptr(frame, _NATIVE_FRAME_RANGES)
        offset: int = ptr_to_int(entry) - ptr_to_int(ranges)
        if offset >= 0 and offset < load_i64(frame, _NATIVE_FRAME_USED) * _NATIVE_RANGE_BYTES and (offset & 15) == 0:
            if (load_i64(frame, _NATIVE_FRAME_OWNER) != load_i64(record, 8)
                    or ptr_is_null(load_ptr(entry, 0))):
                pcc_platform_abort()
                return
            store_ptr(entry, 0, null())
            store_i64(entry, 8, 0)
            return
        frame = load_ptr(frame, _NATIVE_FRAME_PREVIOUS)
    pcc_platform_abort()


@c_abi_export("pcc_gc_native_root_unbind_slots")
def pcc_gc_native_root_unbind_slots(slots) -> None:
    if ptr_is_null(slots):
        return
    if _native_slots_conservative(slots) != 0:
        return
    record = _running_thread_record()
    if ptr_is_null(record) != 0:
        pcc_platform_abort()
        return
    frame = load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)
    while ptr_is_null(frame) == 0:
        ranges = load_ptr(frame, _NATIVE_FRAME_RANGES)
        index: int = load_i64(frame, _NATIVE_FRAME_USED)
        while index > 0:
            index = index - 1
            entry = ptr_add(ranges, index * _NATIVE_RANGE_BYTES)
            if ptr_to_int(load_ptr(entry, 0)) == ptr_to_int(slots):
                store_ptr(entry, 0, null())
                store_i64(entry, 8, 0)
                return
        frame = load_ptr(frame, _NATIVE_FRAME_PREVIOUS)
    pcc_platform_abort()


@c_abi_export("pcc_thread_native_root_contains")
def pcc_thread_native_root_contains(slot) -> int:
    if ptr_is_null(slot) or pcc_thread_is_running() == 0:
        return 0
    record = global_load_ptr("pcc_tls_thread_record_py")
    frame = load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)
    while ptr_is_null(frame) == 0:
        ranges = load_ptr(frame, _NATIVE_FRAME_RANGES)
        index: int = 0
        while index < load_i64(frame, _NATIVE_FRAME_USED):
            entry = ptr_add(ranges, index * _NATIVE_RANGE_BYTES)
            base = load_ptr(entry, 0)
            count: int = load_i64(entry, 8)
            if count < 0:
                count = 0 - count
            offset: int = ptr_to_int(slot) - ptr_to_int(base)
            if ptr_is_null(base) == 0 and offset >= 0 and offset < count * 8 and (offset & 7) == 0:
                return 1
            index = index + 1
        frame = load_ptr(frame, _NATIVE_FRAME_PREVIOUS)
    return pcc_gc_local_frame_contains(load_ptr(record, _THREAD_LOCAL_ROOT_ARENA), slot)


@c_abi_export("pcc_thread_visit_native_root_frames")
def pcc_thread_visit_native_root_frames(visitor, context) -> int:
    # Every thread record and every other thread's native stack remain live
    # through this cut.
    if ptr_is_null(visitor) or pcc_thread_owns_stopped_world() == 0:
        pcc_platform_abort()
        return -1
    count: int = 0
    record = global_load_ptr("pcc_thread_records_head_py")
    while ptr_is_null(record) == 0:
        arena = load_ptr(record, _THREAD_LOCAL_ROOT_ARENA)
        if ptr_is_null(arena) == 0 and load_i64(arena, 48) != load_i64(record, 8):
            pcc_platform_abort()
            return -1
        # Owned local ranges precede borrowed aliases, including aliases in
        # explicit native frames.
        count = count + pcc_gc_local_frame_visit_stopped(arena, visitor, context, 0)
        frame = load_ptr(record, _THREAD_NATIVE_FRAME_HEAD)
        while ptr_is_null(frame) == 0:
            if load_i64(frame, _NATIVE_FRAME_OWNER) != load_i64(record, 8):
                pcc_platform_abort()
                return -1
            # Valid callbacks can push/pop nested frames, not pop their caller's
            # enclosing frame. A leave requires both exact top and owner.
            previous = load_ptr(frame, _NATIVE_FRAME_PREVIOUS)
            call_void_ptr2(visitor, frame, context)
            frame = previous
            count = count + 1
        count = count + pcc_gc_local_frame_visit_stopped(arena, visitor, context, 1)
        record = load_ptr(record, 0)
    return count


@c_abi_export("pcc_gc_native_frame_bind_map")
def pcc_gc_native_frame_bind_map(frame_map, slots) -> None:
    # The signed homogeneous map is the same owned/borrowed contract used by
    # compiled frames. Preserve the optional frame-root policy; scheduler
    # replacements bind directly and therefore remain unconditional roots.
    if (load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0):
        return
    if ptr_is_null(frame_map) or ptr_is_null(slots):
        pcc_platform_abort()
        return
    count: int = load_i32(frame_map, 0)
    if count != 0:
        pcc_gc_native_root_bind_range(slots, count)


@c_abi_export("pcc_gc_native_frame_unbind_map")
def pcc_gc_native_frame_unbind_map(slots) -> None:
    if (load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0):
        return
    pcc_gc_native_root_unbind_slots(slots)
