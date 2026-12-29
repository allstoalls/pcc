"""Owned thread-kernel ABI adapters over Windows threads, SRW locks and CVs.

The shared GC thread-registration/safepoint kernel remains in
freestanding_thread_kernel_pthread; its small pthread-shaped substrate is
implemented here. No pthread DLL or C runtime is linked.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int, c_int64, c_ptr, c_uint8, c_void, extern
from pcc.unsafe import (
    malloc, free, null, ptr_is_null, load_ptr, load_i64, store_ptr, store_i64,
    function_addr, call_ptr1, call_void_ptr0, call_void_ptr1, atomic_cas_i32, atomic_load_i32, atomic_rmw_i64, atomic_store_i32,
    define_global_i64, define_global_null_ptr_array, define_thread_local_ptr_null, global_addr, load_i32, ptr_to_int,
    stack_alloc, store_i32,
)

__pcc_freestanding__ = True

CreateThread = extern("CreateThread", (c_ptr, c_int64, c_ptr, c_ptr, c_int, c_ptr), c_ptr)
WaitForSingleObject = extern("WaitForSingleObject", (c_ptr, c_int), c_int)
CloseHandle = extern("CloseHandle", (c_ptr,), c_int)
AcquireSRWLockExclusive = extern("AcquireSRWLockExclusive", (c_ptr,), c_void)
# Windows BOOLEAN occupies only AL. The other return bits can remain
# nonzero when a contended try fails, so reading a BOOL would grant a
# caller ownership of a lock it never acquired.
TryAcquireSRWLockExclusive = extern("TryAcquireSRWLockExclusive", (c_ptr,), c_uint8)
ReleaseSRWLockExclusive = extern("ReleaseSRWLockExclusive", (c_ptr,), c_void)
AcquireSRWLockShared = extern("AcquireSRWLockShared", (c_ptr,), c_void)
TryAcquireSRWLockShared = extern("TryAcquireSRWLockShared", (c_ptr,), c_uint8)
ReleaseSRWLockShared = extern("ReleaseSRWLockShared", (c_ptr,), c_void)
SleepConditionVariableSRW = extern("SleepConditionVariableSRW", (c_ptr, c_ptr, c_int, c_int), c_int)
WakeConditionVariable = extern("WakeConditionVariable", (c_ptr,), c_void)
WakeAllConditionVariable = extern("WakeAllConditionVariable", (c_ptr,), c_void)
Sleep = extern("Sleep", (c_int,), c_void)
GetLastError = extern("GetLastError", (), c_int)
GetCurrentThreadId = extern("GetCurrentThreadId", (), c_int)
wall_time_us = extern("pcc_platform_wall_time_us", (), c_int64)

# The record of this thread, which is null in one that pthread_create did not start.
define_thread_local_ptr_null("pcc_windows_thread_record")
# This thread's thread_local objects of C++: {next, destructor, object}, last first.
define_thread_local_ptr_null("pcc_windows_thread_objects")
# This thread's values of pthread keys, 128 pointers once it has one.
define_thread_local_ptr_null("pcc_windows_thread_values")
define_global_null_ptr_array("pcc_windows_key_destructors", 128)
define_global_i64("pcc_windows_key_count", 0)


@c_abi_export("pcc_windows_threads_release_record")
def release_record(record: c_ptr) -> None:
    if atomic_rmw_i64("add", record, 32, -1, "acq_rel") == 1:
        free(record)


@c_abi_export("pcc_windows_thread_objects_end")
def thread_objects_end() -> None:
    head = global_addr("pcc_windows_thread_objects")
    while not ptr_is_null(load_ptr(head, 0)):
        node = load_ptr(head, 0)
        store_ptr(head, 0, load_ptr(node, 0))
        call_void_ptr1(load_ptr(node, 8), load_ptr(node, 16))
        free(node)


@c_abi_export("pcc_windows_thread_values_end")
def thread_values_end() -> None:
    """Run the destructors of this thread's pthread keys, which may set others."""
    values = load_ptr(global_addr("pcc_windows_thread_values"), 0)
    if ptr_is_null(values):
        return
    turn: i64 = 0
    found: i64 = 1
    while turn < 4 and found != 0:
        found = 0
        key: i64 = 0
        while key < 128:
            value = load_ptr(values, key * 8)
            destructor = load_ptr(global_addr("pcc_windows_key_destructors"), key * 8)
            if not ptr_is_null(value) and not ptr_is_null(destructor):
                store_ptr(values, key * 8, null())
                call_void_ptr1(destructor, value)
                found = 1
            key = key + 1
        turn = turn + 1
    store_ptr(global_addr("pcc_windows_thread_values"), 0, null())
    free(values)


@c_abi_typed_export("__cxa_thread_atexit_impl", "i32", ("ptr", "ptr", "ptr"))
def thread_atexit(destructor: c_ptr, value: c_ptr, library: c_ptr) -> i64:
    """End a thread_local object of C++ with its thread, or before static objects."""
    node = malloc(24)
    if ptr_is_null(node):
        return -1
    head = global_addr("pcc_windows_thread_objects")
    store_ptr(node, 0, load_ptr(head, 0))
    store_ptr(node, 8, destructor)
    store_ptr(node, 16, value)
    store_ptr(head, 0, node)
    return 0


@c_abi_typed_export("pthread_self", "ptr", ())
def pthread_self() -> c_ptr:
    record = load_ptr(global_addr("pcc_windows_thread_record"), 0)
    # The address of a thread's own cell is as unique as a record.
    return global_addr("pcc_windows_thread_record") if ptr_is_null(record) else record


@c_abi_typed_export("pthread_equal", "i32", ("ptr", "ptr"))
def pthread_equal(left: c_ptr, right: c_ptr) -> i64:
    return 1 if ptr_to_int(left) == ptr_to_int(right) else 0


@c_abi_typed_export("pthread_key_create", "i32", ("ptr", "ptr"))
def pthread_key_create(key: c_ptr, destructor: c_ptr) -> i64:
    number: i64 = atomic_rmw_i64("add", global_addr("pcc_windows_key_count"), 0, 1, "acq_rel")
    if number >= 128:
        return 11
    store_ptr(global_addr("pcc_windows_key_destructors"), number * 8, destructor)
    store_i32(key, 0, number)
    return 0


@c_abi_typed_export("pthread_key_delete", "i32", ("u32",))
def pthread_key_delete(key: i64) -> i64:
    # The number is not used again.
    if key >= 128:
        return 22
    store_ptr(global_addr("pcc_windows_key_destructors"), key * 8, null())
    return 0


@c_abi_typed_export("pthread_getspecific", "ptr", ("u32",))
def pthread_getspecific(key: i64) -> c_ptr:
    values = load_ptr(global_addr("pcc_windows_thread_values"), 0)
    return null() if key >= 128 or ptr_is_null(values) else load_ptr(values, key * 8)


@c_abi_typed_export("pthread_setspecific", "i32", ("u32", "ptr"))
def pthread_setspecific(key: i64, value: c_ptr) -> i64:
    if key >= 128:
        return 22
    values = load_ptr(global_addr("pcc_windows_thread_values"), 0)
    if ptr_is_null(values):
        values = malloc(1024)
        if ptr_is_null(values):
            return 12
        index: i64 = 0
        while index < 128:
            store_ptr(values, index * 8, null())
            index = index + 1
        store_ptr(global_addr("pcc_windows_thread_values"), 0, values)
    store_ptr(values, key * 8, value)
    return 0


@c_abi_typed_export("pthread_once", "i32", ("ptr", "ptr"))
def pthread_once(state: c_ptr, function: c_ptr) -> i64:
    # 0 before the call, 1 during it, 2 after it.
    while atomic_load_i32(state, 0, "acquire") != 2:
        if atomic_cas_i32(state, 0, 0, 1, "acq_rel", "acquire") == 0:
            call_void_ptr0(function)
            atomic_store_i32(state, 0, 2, "release")
        else:
            Sleep(0)
    return 0


# A read-write lock: a slim lock, then whether a writer holds it, which its two
# ways of releasing need. The writer changes that word only while it holds it.


@c_abi_typed_export("pthread_rwlock_init", "i32", ("ptr", "ptr"))
def pthread_rwlock_init(lock: c_ptr, attributes: c_ptr) -> i64:
    store_i64(lock, 0, 0)
    store_i64(lock, 8, 0)
    return 0


@c_abi_typed_export("pthread_rwlock_destroy", "i32", ("ptr",))
def pthread_rwlock_destroy(lock: c_ptr) -> i64:
    return 0


@c_abi_typed_export("pthread_rwlock_rdlock", "i32", ("ptr",))
def pthread_rwlock_rdlock(lock: c_ptr) -> i64:
    AcquireSRWLockShared(lock)
    return 0


@c_abi_typed_export("pthread_rwlock_tryrdlock", "i32", ("ptr",))
def pthread_rwlock_tryrdlock(lock: c_ptr) -> i64:
    return 0 if TryAcquireSRWLockShared(lock) else 16


@c_abi_typed_export("pthread_rwlock_wrlock", "i32", ("ptr",))
def pthread_rwlock_wrlock(lock: c_ptr) -> i64:
    AcquireSRWLockExclusive(lock)
    store_i64(lock, 8, 1)
    return 0


@c_abi_typed_export("pthread_rwlock_trywrlock", "i32", ("ptr",))
def pthread_rwlock_trywrlock(lock: c_ptr) -> i64:
    if TryAcquireSRWLockExclusive(lock):
        store_i64(lock, 8, 1)
        return 0
    return 16


@c_abi_typed_export("pthread_rwlock_unlock", "i32", ("ptr",))
def pthread_rwlock_unlock(lock: c_ptr) -> i64:
    if load_i64(lock, 8) != 0:
        store_i64(lock, 8, 0)
        ReleaseSRWLockExclusive(lock)
    else:
        ReleaseSRWLockShared(lock)
    return 0


@c_abi_export("pcc_win_thread_entry")
def thread_entry(record: c_ptr) -> i64:
    store_ptr(global_addr("pcc_windows_thread_record"), 0, record)
    result = call_ptr1(load_ptr(record, 8), load_ptr(record, 16))
    store_ptr(record, 24, result)
    thread_objects_end()
    thread_values_end()
    release_record(record)
    return 0


@c_abi_export("pcc_system_thread_identity")
def pcc_system_thread_identity() -> i64:
    return 0


@c_abi_export("pcc_system_thread_number")
def pcc_system_thread_number() -> i64:
    """The number by which the system's tools show the calling thread."""
    number: i64 = GetCurrentThreadId()
    return number & 0xFFFFFFFF


@c_abi_export("pcc_system_thread_set_name")
def pcc_system_thread_set_name(name: c_ptr) -> i64:
    return -38  # ENOSYS


@c_abi_export("pcc_system_thread_signal")
def pcc_system_thread_signal(thread: i64, number: i64) -> i64:
    return -38  # ENOSYS: Windows sends no signal to a thread


@c_abi_export("pthread_create")
def pthread_create(output: c_ptr, attrs: c_ptr, function: c_ptr, argument: c_ptr) -> i64:
    if not ptr_is_null(attrs):
        return 22
    record = malloc(40)
    if ptr_is_null(record):
        return 12
    store_ptr(record, 8, function)
    store_ptr(record, 16, argument)
    store_ptr(record, 24, null())
    store_i64(record, 32, 2)
    handle = CreateThread(null(), 0, function_addr("pcc_win_thread_entry"), record, 0, null())
    if ptr_is_null(handle):
        free(record)
        return 11
    store_ptr(record, 0, handle)
    store_ptr(output, 0, record)
    return 0


@c_abi_export("pcc_os_thread_create")
def pcc_os_thread_create(output: c_ptr, function: c_ptr, argument: c_ptr) -> i64:
    return pthread_create(output, null(), function, argument)


@c_abi_export("pthread_join")
def pthread_join(record: c_ptr, output: c_ptr) -> i64:
    if ptr_is_null(record):
        return 22
    if WaitForSingleObject(load_ptr(record, 0), -1) != 0:
        return 22
    if not ptr_is_null(output):
        store_ptr(output, 0, load_ptr(record, 24))
    CloseHandle(load_ptr(record, 0))
    release_record(record)
    return 0


@c_abi_export("pthread_detach")
def pthread_detach(record: c_ptr) -> i64:
    if ptr_is_null(record):
        return 22
    CloseHandle(load_ptr(record, 0))
    release_record(record)
    return 0


@c_abi_export("pthread_mutex_init")
def mutex_init(lock: c_ptr, attrs: c_ptr) -> i64:
    if not ptr_is_null(attrs):
        return 22
    store_i64(lock, 0, 0)
    return 0


@c_abi_export("pthread_mutex_destroy")
def mutex_destroy(lock: c_ptr) -> i64:
    return 0


@c_abi_export("pthread_mutex_lock")
def mutex_lock(lock: c_ptr) -> i64:
    AcquireSRWLockExclusive(lock)
    return 0


@c_abi_export("pthread_mutex_trylock")
def mutex_trylock(lock: c_ptr) -> i64:
    if TryAcquireSRWLockExclusive(lock):
        return 0
    return 16


@c_abi_export("pthread_mutex_unlock")
def mutex_unlock(lock: c_ptr) -> i64:
    ReleaseSRWLockExclusive(lock)
    return 0


@c_abi_export("pthread_cond_init")
def cond_init(condition: c_ptr, attrs: c_ptr) -> i64:
    if not ptr_is_null(attrs):
        return 22
    store_i64(condition, 0, 0)
    return 0


@c_abi_export("pthread_cond_destroy")
def cond_destroy(condition: c_ptr) -> i64:
    return 0


@c_abi_export("pthread_cond_wait")
def cond_wait(condition: c_ptr, lock: c_ptr) -> i64:
    if SleepConditionVariableSRW(condition, lock, -1, 0):
        return 0
    return 22


@c_abi_export("pthread_cond_timedwait")
def cond_timedwait(condition: c_ptr, lock: c_ptr, timeout: c_ptr) -> i64:
    # Windows C timespec uses a 64-bit time_t and 32-bit long tv_nsec;
    # the four padding bytes must not participate in the timeout value.
    nanos: i64 = load_i32(timeout, 8)
    if nanos < 0 or nanos >= 1000000000:
        return 22
    deadline: i64 = load_i64(timeout, 0) * 1000000 + nanos // 1000
    remaining: i64 = deadline - wall_time_us()
    if remaining < 0:
        remaining = 0
    milliseconds: i64 = (remaining + 999) // 1000
    if milliseconds > 4294967294:
        milliseconds = 4294967294
    if SleepConditionVariableSRW(condition, lock, milliseconds, 0):
        return 0
    if GetLastError() == 1460:
        return 110
    return 22


@c_abi_export("pthread_cond_signal")
def cond_signal(condition: c_ptr) -> i64:
    WakeConditionVariable(condition)
    return 0


@c_abi_export("pthread_cond_broadcast")
def cond_broadcast(condition: c_ptr) -> i64:
    WakeAllConditionVariable(condition)
    return 0


@c_abi_export("sched_yield")
def sched_yield() -> i64:
    Sleep(0)
    return 0
