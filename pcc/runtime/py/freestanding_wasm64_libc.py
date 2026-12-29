"""Thread objects of a wasm64 program, which has one thread.

freestanding_linux_c_system has the system functions that it shares with Linux,
and freestanding_c_library the rest of the library.
Reference: POSIX.1-2017.
"""

from pcc import i64
from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import (
    call_void_ptr0, define_global_i64, define_global_null_ptr_array, global_addr, load_i32, load_i64, load_ptr, null,
    store_i32, store_i64, store_ptr,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

define_global_null_ptr_array("pcc_wasm64_thread_values", 128)
define_global_i64("pcc_wasm64_thread_keys", 0)


@c_abi_typed_export("getppid", "i32", ())
def getppid() -> i64:
    return 0


@c_abi_typed_export("pthread_key_create", "i32", ("ptr", "ptr"))
def pthread_key_create(key: c_ptr, destructor: c_ptr) -> i64:
    # The program's only thread ends with the program, which runs no destructor.
    count = global_addr("pcc_wasm64_thread_keys")
    if load_i64(count, 0) == 128:
        return 11
    store_i32(key, 0, load_i64(count, 0))
    store_i64(count, 0, load_i64(count, 0) + 1)
    return 0


@c_abi_typed_export("pthread_key_delete", "i32", ("u32",))
def pthread_key_delete(key: i64) -> i64:
    if key >= 128:
        return 22
    store_ptr(global_addr("pcc_wasm64_thread_values"), key * 8, null())
    return 0


@c_abi_typed_export("pthread_getspecific", "ptr", ("u32",))
def pthread_getspecific(key: i64) -> c_ptr:
    return null() if key >= 128 else load_ptr(global_addr("pcc_wasm64_thread_values"), key * 8)


@c_abi_typed_export("pthread_setspecific", "i32", ("u32", "ptr"))
def pthread_setspecific(key: i64, value: c_ptr) -> i64:
    if key >= 128:
        return 22
    store_ptr(global_addr("pcc_wasm64_thread_values"), key * 8, value)
    return 0


@c_abi_typed_export("pthread_once", "i32", ("ptr", "ptr"))
def pthread_once(state: c_ptr, function: c_ptr) -> i64:
    if load_i32(state, 0) == 0:
        store_i32(state, 0, 1)
        call_void_ptr0(function)
    return 0


# A read-write lock at 0: the number of readers, or -1 for a writer. What
# would wait for another thread can never go on.


@c_abi_typed_export("pthread_rwlock_init", "i32", ("ptr", "ptr"))
def pthread_rwlock_init(lock: c_ptr, attributes: c_ptr) -> i64:
    store_i64(lock, 0, 0)
    return 0


@c_abi_typed_export("pthread_rwlock_destroy", "i32", ("ptr",))
def pthread_rwlock_destroy(lock: c_ptr) -> i64:
    return 0 if load_i64(lock, 0) == 0 else 16


@c_abi_typed_export("pthread_rwlock_tryrdlock", "i32", ("ptr",))
def pthread_rwlock_tryrdlock(lock: c_ptr) -> i64:
    if load_i64(lock, 0) < 0:
        return 16
    store_i64(lock, 0, load_i64(lock, 0) + 1)
    return 0


@c_abi_typed_export("pthread_rwlock_trywrlock", "i32", ("ptr",))
def pthread_rwlock_trywrlock(lock: c_ptr) -> i64:
    if load_i64(lock, 0) != 0:
        return 16
    store_i64(lock, 0, -1)
    return 0


@c_abi_typed_export("pthread_rwlock_rdlock", "i32", ("ptr",))
def pthread_rwlock_rdlock(lock: c_ptr) -> i64:
    return 0 if pthread_rwlock_tryrdlock(lock) == 0 else 35


@c_abi_typed_export("pthread_rwlock_wrlock", "i32", ("ptr",))
def pthread_rwlock_wrlock(lock: c_ptr) -> i64:
    return 0 if pthread_rwlock_trywrlock(lock) == 0 else 35


@c_abi_typed_export("pthread_rwlock_unlock", "i32", ("ptr",))
def pthread_rwlock_unlock(lock: c_ptr) -> i64:
    held: i64 = load_i64(lock, 0)
    if held == 0:
        return 1
    store_i64(lock, 0, 0 if held < 0 else held - 1)
    return 0
