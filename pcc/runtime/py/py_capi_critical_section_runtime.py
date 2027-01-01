"""Critical sections of the C API: a lock for each object, as in CPython's
free-threaded build, since pcc has no GIL either.

An object header has no room for a lock, so 1024 one-byte locks (PyMutex) are
shared among all objects by address. Two objects with one lock exclude each
other more than needed and nothing else: like CPython, a thread that would
have to wait for a lock first gives up the sections it is in, and takes the
innermost of them again when the inner one ends.

PyCriticalSection is 16 bytes: the enclosing section@0 and its lock@8, NULL if
the section took none. PyCriticalSection2 has a second lock@16. The thread's
innermost section, pcc_tls_critical_sections, and each enclosing one is an
address with two flags: 1 for a section that was given up, 2 for one with two
locks.

A thread that detaches (PyEval_SaveThread, a contended PyMutex_Lock) gives up
its sections too. A wait inside the runtime itself, as of
threading.Lock.acquire, does not.

Owned surface (stable C ABI names):

  PyCriticalSection_Begin, PyCriticalSection_BeginMutex, PyCriticalSection_End,
  PyCriticalSection2_Begin, PyCriticalSection2_BeginMutex,
  PyCriticalSection2_End, pcc_capi_critical_sections_suspend,
  pcc_capi_critical_sections_resume
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_clear,
    atomic_test_and_set,
    define_global_null_ptr_array,
    define_thread_local_ptr_null,
    frame_address,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i64,
    store_ptr,
)

pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_platform_sleep_ns = extern("pcc_platform_sleep_ns", (c_int64,), c_int64)

define_thread_local_ptr_null("pcc_tls_critical_sections")
define_global_null_ptr_array("pcc_capi_object_locks", 128)


def _object_lock(value) -> c_ptr:
    word: int = ptr_to_int(value) >> 4
    return ptr_add(global_addr("pcc_capi_object_locks"), (word ^ (word >> 10)) & 1023)


def _wait_for(lock) -> None:
    """Take a lock while the thread holds no section."""
    while atomic_test_and_set(lock, 0, "acquire") != 0:
        entered: int = pcc_thread_blocking_enter(frame_address())
        pcc_platform_sleep_ns(20000)
        pcc_thread_blocking_leave(entered)


def _take(first, second) -> int:
    """1 if both locks were free. The second may be NULL."""
    if atomic_test_and_set(first, 0, "acquire") != 0:
        return 0
    if not ptr_is_null(second) and atomic_test_and_set(second, 0, "acquire") != 0:
        atomic_clear(first, 0, "release")
        return 0
    return 1


def _enter(section, first, second) -> None:
    """Begin a section with one or two different locks, the lower address
    first."""
    mark: int = 0 if ptr_is_null(second) else 2
    outer: int = ptr_to_int(global_load_ptr("pcc_tls_critical_sections"))
    if outer != 0 and (outer & 1) == 0 and (outer & 2) == mark:
        held = int_to_ptr(outer & -4)
        if ptr_eq(load_ptr(held, 8), first) and (mark == 0 or ptr_eq(load_ptr(held, 16), second)):
            store_ptr(section, 8, null())  # The enclosing section has the locks.
            return
    if _take(first, second) == 0:
        pcc_capi_critical_sections_suspend()
        _wait_for(first)
        if mark != 0:
            _wait_for(second)
    store_ptr(section, 0, global_load_ptr("pcc_tls_critical_sections"))
    store_ptr(section, 8, first)
    if mark != 0:
        store_ptr(section, 16, second)
    global_store_ptr("pcc_tls_critical_sections", int_to_ptr(ptr_to_int(section) | mark))


def _release(section, mark: int) -> None:
    if mark != 0:
        atomic_clear(load_ptr(section, 16), 0, "release")
    atomic_clear(load_ptr(section, 8), 0, "release")


def _leave(section, mark: int) -> None:
    if ptr_is_null(load_ptr(section, 8)):
        return
    _release(section, mark)
    outer = load_ptr(section, 0)
    global_store_ptr("pcc_tls_critical_sections", outer)
    if (ptr_to_int(outer) & 1) != 0:
        pcc_capi_critical_sections_resume()


@c_abi_typed_export("pcc_capi_critical_sections_suspend", "void", ())
def pcc_capi_critical_sections_suspend() -> None:
    """Give up the locks of the sections this thread is in."""
    place = global_addr("pcc_tls_critical_sections")
    word: int = load_i64(place, 0)
    while word != 0 and (word & 1) == 0:
        section = int_to_ptr(word & -4)
        _release(section, word & 2)
        store_i64(place, 0, word | 1)
        place = section
        word = load_i64(place, 0)


@c_abi_typed_export("pcc_capi_critical_sections_resume", "void", ())
def pcc_capi_critical_sections_resume() -> None:
    """Take the locks of the innermost section again. Those around it follow
    when the sections inside them end."""
    word: int = ptr_to_int(global_load_ptr("pcc_tls_critical_sections"))
    if (word & 1) == 0:
        return
    section = int_to_ptr(word & -4)
    _wait_for(load_ptr(section, 8))
    if (word & 2) != 0:
        _wait_for(load_ptr(section, 16))
    global_store_ptr("pcc_tls_critical_sections", int_to_ptr(word & -2))


@c_abi_typed_export("PyCriticalSection_BeginMutex", "void", ("ptr", "ptr"))
def PyCriticalSection_BeginMutex(section, mutex) -> None:
    _enter(section, mutex, null())


@c_abi_typed_export("PyCriticalSection_Begin", "void", ("ptr", "ptr"))
def PyCriticalSection_Begin(section, value) -> None:
    _enter(section, _object_lock(value), null())


@c_abi_typed_export("PyCriticalSection_End", "void", ("ptr",))
def PyCriticalSection_End(section) -> None:
    _leave(section, 0)


@c_abi_typed_export("PyCriticalSection2_BeginMutex", "void", ("ptr", "ptr", "ptr"))
def PyCriticalSection2_BeginMutex(section, first, second) -> None:
    store_ptr(section, 16, null())
    if ptr_eq(first, second):
        _enter(section, first, null())
    elif ptr_to_int(first) < ptr_to_int(second):
        _enter(section, first, second)
    else:
        _enter(section, second, first)


@c_abi_typed_export("PyCriticalSection2_Begin", "void", ("ptr", "ptr", "ptr"))
def PyCriticalSection2_Begin(section, first, second) -> None:
    PyCriticalSection2_BeginMutex(section, _object_lock(first), _object_lock(second))


@c_abi_typed_export("PyCriticalSection2_End", "void", ("ptr",))
def PyCriticalSection2_End(section) -> None:
    _leave(section, 0 if ptr_is_null(load_ptr(section, 16)) else 2)
