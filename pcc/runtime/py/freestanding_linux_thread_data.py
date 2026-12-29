"""Values of each thread, once-only calls and read-write locks of Linux threads.

freestanding_linux_threads has the threads, their mutexes and conditions.
Reference: POSIX.1-2017 pthread_key_create, pthread_once, pthread_rwlock_rdlock.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, extern
from pcc.unsafe import (
    atomic_cas_i32, atomic_load_i32, atomic_rmw_i32, atomic_rmw_i64, atomic_store_i32, call_void_ptr0,
    call_void_ptr1, define_global_i64, define_global_null_ptr_array, define_thread_local_ptr_null, free,
    function_addr, global_addr, load_ptr, malloc, memset, null, ptr_is_null, store_i32, store_ptr,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

futex = extern("pcc_linux_threads_futex", (c_ptr, c_int64, c_int64, c_ptr), c_int64)
at_thread_end = extern("__cxa_thread_atexit_impl", (c_ptr, c_ptr, c_ptr), c_int32)
created_thread = extern("pcc_linux_thread_is_created", (), c_int64)

define_global_i64("pcc_linux_key_count", 0)
define_global_null_ptr_array("pcc_linux_key_destructors", 128)
define_thread_local_ptr_null("pcc_linux_thread_values")


@c_abi_export("pcc_linux_thread_values_end")
def thread_values_end(values: c_ptr) -> None:
    """Give each value to its key's destructor, which may set others: four rounds."""
    turn: i64 = 0
    found: i64 = 1
    while turn < 4 and found != 0:
        found = 0
        key: i64 = 0
        while key < 128:
            value = load_ptr(values, key * 8)
            destructor = load_ptr(global_addr("pcc_linux_key_destructors"), key * 8)
            if not ptr_is_null(value) and not ptr_is_null(destructor):
                store_ptr(values, key * 8, null())
                call_void_ptr1(destructor, value)
                found = 1
            key = key + 1
        turn = turn + 1
    store_ptr(global_addr("pcc_linux_thread_values"), 0, null())
    free(values)


@c_abi_typed_export("pthread_key_create", "i32", ("ptr", "ptr"))
def pthread_key_create(key: c_ptr, destructor: c_ptr) -> i64:
    number: i64 = atomic_rmw_i64("add", global_addr("pcc_linux_key_count"), 0, 1, "acq_rel")
    if number >= 128:
        return 11
    store_ptr(global_addr("pcc_linux_key_destructors"), number * 8, destructor)
    store_i32(key, 0, number)
    return 0


@c_abi_typed_export("pthread_key_delete", "i32", ("u32",))
def pthread_key_delete(key: i64) -> i64:
    # The number is not used again.
    if key >= 128:
        return 22
    store_ptr(global_addr("pcc_linux_key_destructors"), key * 8, null())
    return 0


@c_abi_typed_export("pthread_getspecific", "ptr", ("u32",))
def pthread_getspecific(key: i64) -> c_ptr:
    values = load_ptr(global_addr("pcc_linux_thread_values"), 0)
    return null() if key >= 128 or ptr_is_null(values) else load_ptr(values, key * 8)


@c_abi_typed_export("pthread_setspecific", "i32", ("u32", "ptr"))
def pthread_setspecific(key: i64, value: c_ptr) -> i64:
    if key >= 128:
        return 22
    values = load_ptr(global_addr("pcc_linux_thread_values"), 0)
    if ptr_is_null(values):
        values = malloc(1024)
        if ptr_is_null(values):
            return 12
        memset(values, 0, 1024)
        # The end of the program is not the end of its first thread.
        if created_thread() and at_thread_end(function_addr("pcc_linux_thread_values_end"), values, null()) != 0:
            free(values)
            return 12
        store_ptr(global_addr("pcc_linux_thread_values"), 0, values)
    store_ptr(values, key * 8, value)
    return 0


@c_abi_typed_export("pthread_once", "i32", ("ptr", "ptr"))
def pthread_once(state: c_ptr, function: c_ptr) -> i64:
    # 0 before the call, 1 during it, 2 after it.
    while atomic_load_i32(state, 0, "acquire") != 2:
        if atomic_cas_i32(state, 0, 0, 1, "acq_rel", "acquire") == 0:
            call_void_ptr0(function)
            atomic_store_i32(state, 0, 2, "release")
            futex(state, 129, 2147483647, null())
        else:
            futex(state, 128, 1, null())
    return 0


# A read-write lock: at 0 the number of readers, or -1 for a writer, and at 4
# the number of threads that wait. A waiter is counted before it sleeps, and the
# kernel lets it sleep only while the first word is the one that it read. Who
# gives the lock up reads the count by an update, after it changed that word: it
# sees the waiter, or the waiter sees the change.
_WAITERS = 4


@c_abi_export("pcc_linux_rwlock_wait")
def rwlock_wait(lock: c_ptr, held: i64) -> None:
    atomic_rmw_i32("add", lock, _WAITERS, 1, "seq_cst")
    futex(lock, 128, held, null())
    atomic_rmw_i32("sub", lock, _WAITERS, 1, "seq_cst")


@c_abi_typed_export("pthread_rwlock_init", "i32", ("ptr", "ptr"))
def pthread_rwlock_init(lock: c_ptr, attributes: c_ptr) -> i64:
    atomic_store_i32(lock, 0, 0, "release")
    atomic_store_i32(lock, _WAITERS, 0, "release")
    return 0


@c_abi_typed_export("pthread_rwlock_destroy", "i32", ("ptr",))
def pthread_rwlock_destroy(lock: c_ptr) -> i64:
    return 0 if atomic_load_i32(lock, 0, "acquire") == 0 else 16


@c_abi_typed_export("pthread_rwlock_tryrdlock", "i32", ("ptr",))
def pthread_rwlock_tryrdlock(lock: c_ptr) -> i64:
    held: i64 = atomic_load_i32(lock, 0, "relaxed")
    while held >= 0:
        found: i64 = atomic_cas_i32(lock, 0, held, held + 1, "acquire", "relaxed")
        if found == held:
            return 0
        held = found
    return 16


@c_abi_typed_export("pthread_rwlock_trywrlock", "i32", ("ptr",))
def pthread_rwlock_trywrlock(lock: c_ptr) -> i64:
    return 0 if atomic_cas_i32(lock, 0, 0, -1, "acquire", "relaxed") == 0 else 16


@c_abi_typed_export("pthread_rwlock_rdlock", "i32", ("ptr",))
def pthread_rwlock_rdlock(lock: c_ptr) -> i64:
    while pthread_rwlock_tryrdlock(lock) != 0:
        rwlock_wait(lock, -1)
    return 0


@c_abi_typed_export("pthread_rwlock_wrlock", "i32", ("ptr",))
def pthread_rwlock_wrlock(lock: c_ptr) -> i64:
    while pthread_rwlock_trywrlock(lock) != 0:
        held: i64 = atomic_load_i32(lock, 0, "relaxed")
        if held != 0:
            rwlock_wait(lock, held)
    return 0


@c_abi_typed_export("pthread_rwlock_unlock", "i32", ("ptr",))
def pthread_rwlock_unlock(lock: c_ptr) -> i64:
    if atomic_load_i32(lock, 0, "relaxed") < 0:
        atomic_store_i32(lock, 0, 0, "release")
    elif atomic_rmw_i32("sub", lock, 0, 1, "release") != 1:
        return 0
    if atomic_rmw_i32("add", lock, _WAITERS, 0, "seq_cst") != 0:
        futex(lock, 129, 2147483647, null())
    return 0
