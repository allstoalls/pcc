"""The lock that C extensions written for CPython's GIL rely on.

pcc has no GIL: compiled Python code runs in parallel. An extension that does
not declare ``Py_mod_gil = Py_MOD_GIL_NOT_USED`` may keep free lists, caches
and counters that only a GIL guards. CPython's free-threaded build enables its
GIL when it imports such a module. Here one lock keeps two threads out of
extension code at the same time from the first such import on, and leaves
compiled Python code alone.

A thread takes the lock when the runtime calls an extension function
(py_capi_entry_runtime.py) and gives it up when the outermost of these calls
ends. As with a GIL it also gives it up around every wait of the runtime and
between Py_BEGIN_ALLOW_THREADS and Py_END_ALLOW_THREADS, and, when another
thread has waited for 5 ms, at the next function entry or loop back edge of
Python code that the extension called.

The owner of a stopped world runs alone and calls extension code without it.

The thread's words, ``pcc_tls_extension_lock``, are how many calls into
extension code it is in, and its state.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i32,
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i32,
    atomic_store_i64,
    define_global_i32,
    define_global_i64,
    define_thread_local_i64_block,
    frame_address,
    global_addr,
    load_i32,
    load_i64,
    store_i32,
    store_i64,
)


__pcc_freestanding__ = True


pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_thread_owns_stopped_world = extern("pcc_thread_owns_stopped_world", (), c_int64)
pcc_thread_no_park_depth = extern("pcc_thread_no_park_depth", (), c_int64)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)

# Whether an extension that needs the lock was imported.
define_global_i32("pcc_extension_lock_needed", 0)
define_global_i32("pcc_extension_lock_held", 0)
define_global_i32("pcc_extension_lock_waiters", 0)
# Set by a thread that has waited long, until the holder lets go.
define_global_i32("pcc_extension_lock_asked", 0)
# How often the lock was taken.
define_global_i64("pcc_extension_lock_turns", 0)
define_thread_local_i64_block("pcc_tls_extension_lock", 2)
_DEPTH = 0
_STATE = 8
_GIVEN_UP = 0
_HELD = 1
_WAITING = 2

_SPINS = 200
_PAUSE_NS = 20000
_PAUSES_BEFORE_ASKING = 250


@c_abi_export("pcc_extension_lock_need")
def pcc_extension_lock_need() -> None:
    store_i32(global_addr("pcc_extension_lock_needed"), 0, 1)


@c_abi_export("pcc_extension_lock_try")
def pcc_extension_lock_try() -> i64:
    if atomic_cas_i32(global_addr("pcc_extension_lock_held"), 0, 0, 1, "acquire", "relaxed") != 0:
        return 0
    turns = global_addr("pcc_extension_lock_turns")
    atomic_store_i64(turns, 0, atomic_load_i64(turns, 0, "relaxed") + 1, "relaxed")
    return 1


@c_abi_export("pcc_extension_lock_ask")
def pcc_extension_lock_ask() -> None:
    """Send function entries and loop back edges to a poll, as a signal does."""
    atomic_store_i32(global_addr("pcc_extension_lock_asked"), 0, 1, "release")
    atomic_store_i32(global_addr("pcc_py_recursion_entry_limit"), 0, 0, "release")
    atomic_rmw_i32("or", global_addr("pcc_gc_auto_step_pending"), 0, 2, "release")


@c_abi_export("pcc_extension_lock_wait")
def pcc_extension_lock_wait(own) -> None:
    held = global_addr("pcc_extension_lock_held")
    spins: i64 = 0
    while spins < _SPINS:
        if atomic_load_i32(held, 0, "relaxed") == 0 and pcc_extension_lock_try() != 0:
            return
        spins = spins + 1
    store_i64(own, _STATE, _WAITING)
    waiters = global_addr("pcc_extension_lock_waiters")
    atomic_rmw_i32("add", waiters, 0, 1, "acq_rel")
    entered: i64 = pcc_thread_blocking_enter(frame_address())
    pauses: i64 = 0
    while pcc_extension_lock_try() == 0:
        pcc_platform_sleep_ns(_PAUSE_NS)
        pauses = pauses + 1
        if pauses == _PAUSES_BEFORE_ASKING:
            pcc_extension_lock_ask()
            pauses = 0
    atomic_rmw_i32("sub", waiters, 0, 1, "acq_rel")
    pcc_thread_blocking_leave(entered)


@c_abi_export("pcc_extension_lock_take")
def pcc_extension_lock_take(own) -> None:
    if pcc_extension_lock_try() == 0:
        pcc_extension_lock_wait(own)
    store_i64(own, _STATE, _HELD)


@c_abi_export("pcc_extension_lock_release")
def pcc_extension_lock_release(own) -> None:
    store_i64(own, _STATE, _GIVEN_UP)
    atomic_store_i32(global_addr("pcc_extension_lock_held"), 0, 0, "release")


@c_abi_export("pcc_extension_lock_enter")
def pcc_extension_lock_enter() -> i64:
    """Before a call into extension code. The result goes to the leave."""
    if load_i32(global_addr("pcc_extension_lock_needed"), 0) == 0:
        return 0
    own = global_addr("pcc_tls_extension_lock")
    depth: i64 = load_i64(own, _DEPTH)
    if depth == 0:
        if pcc_thread_owns_stopped_world() != 0:
            return 0
        pcc_extension_lock_take(own)
    store_i64(own, _DEPTH, depth + 1)
    return 1


@c_abi_export("pcc_extension_lock_leave")
def pcc_extension_lock_leave(entered: i64) -> None:
    if entered == 0:
        return
    own = global_addr("pcc_tls_extension_lock")
    depth: i64 = load_i64(own, _DEPTH) - 1
    store_i64(own, _DEPTH, depth)
    if depth == 0:
        pcc_extension_lock_release(own)


@c_abi_export("pcc_extension_lock_give_up")
def pcc_extension_lock_give_up() -> None:
    """The thread starts to wait for something or lets other threads run."""
    own = global_addr("pcc_tls_extension_lock")
    if load_i64(own, _STATE) == _HELD:
        pcc_extension_lock_release(own)


@c_abi_export("pcc_extension_lock_try_again")
def pcc_extension_lock_try_again() -> i64:
    """What pcc_extension_lock_take_again does, if it does not have to wait;
    0 if it has."""
    own = global_addr("pcc_tls_extension_lock")
    if load_i64(own, _DEPTH) == 0 or load_i64(own, _STATE) != _GIVEN_UP:
        return 1
    if pcc_extension_lock_try() == 0:
        return 0
    store_i64(own, _STATE, _HELD)
    return 1


@c_abi_export("pcc_extension_lock_take_again")
def pcc_extension_lock_take_again() -> None:
    """The wait is over: a thread that is inside extension code goes on with
    the lock."""
    own = global_addr("pcc_tls_extension_lock")
    if load_i64(own, _DEPTH) != 0 and load_i64(own, _STATE) == _GIVEN_UP:
        pcc_extension_lock_take(own)


@c_abi_export("pcc_extension_lock_poll")
def pcc_extension_lock_poll() -> i64:
    """At a poll of compiled code: let a thread that asked have the lock. 1 if
    the request was answered, so that polls are cheap again."""
    asked = global_addr("pcc_extension_lock_asked")
    if atomic_load_i32(asked, 0, "acquire") == 0:
        return 0
    own = global_addr("pcc_tls_extension_lock")
    if (load_i64(own, _STATE) != _HELD or pcc_thread_no_park_depth() != 0
            or pcc_thread_owns_stopped_world() != 0):
        return 0
    atomic_store_i32(asked, 0, 0, "release")
    turns = global_addr("pcc_extension_lock_turns")
    before: i64 = atomic_load_i64(turns, 0, "relaxed")
    entered: i64 = pcc_thread_blocking_enter(frame_address())
    if entered != 0:
        # The region gave the lock up. Its waiters look every few
        # microseconds: do not win against all of them.
        while (atomic_load_i32(global_addr("pcc_extension_lock_waiters"), 0, "acquire") != 0
                and atomic_load_i64(turns, 0, "relaxed") == before):
            pcc_platform_sleep_ns(_PAUSE_NS)
        pcc_thread_blocking_leave(entered)
    return 1


@c_abi_export("pcc_extension_lock_after_fork_child")
def pcc_extension_lock_after_fork_child() -> None:
    """Only the thread that forked is in the new process."""
    own = global_addr("pcc_tls_extension_lock")
    store_i32(global_addr("pcc_extension_lock_waiters"), 0, 0)
    store_i32(global_addr("pcc_extension_lock_asked"), 0, 0)
    store_i32(global_addr("pcc_extension_lock_held"), 0, 1 if load_i64(own, _STATE) == _HELD else 0)
