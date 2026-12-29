"""System functions of wasm64 programs: clocks, files, directories, signals to
the program itself, and thread objects in a program with one thread.

freestanding_c_library has the rest of the library.
References: POSIX.1-2017; Linux system calls (host.mjs).
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_void_ptr0, call_void_ptr1, define_global_i64, define_global_null_ptr_array, define_global_ptr_null, free,
    function_addr, global_addr, load_i32, load_i64, load_ptr, malloc, memcpy, memset, null, ptr_add, ptr_is_null,
    store_i32, store_i64, store_i8, store_ptr, strlen, syscall6,
)

__pcc_freestanding__ = True
__pcc_c_library__ = True

set_errno = extern("pcc_errno_set", (c_int32,), c_void)
directory_open = extern("pcc_linux_directory_open", (c_ptr,), c_ptr)
directory_next = extern("pcc_linux_directory_next", (c_ptr,), c_ptr)
directory_close = extern("pcc_linux_directory_close", (c_ptr,), c_int64)
run_first_at_exit = extern("pcc_c_run_first_at_exit", (c_ptr,), c_void)

define_global_null_ptr_array("pcc_wasm64_thread_values", 128)
define_global_i64("pcc_wasm64_thread_keys", 0)
define_global_ptr_null("pcc_wasm64_thread_exit_head")


@c_abi_export("pcc_wasm64_status")
def status(result: i64) -> i64:
    """A system call's result as C reports it."""
    if result < 0:
        set_errno(0 - result)
        return -1
    return result


@c_abi_typed_export("clock_gettime", "i32", ("i32", "ptr"))
def clock_gettime(clock: i64, output: c_ptr) -> i64:
    return status(syscall6(228, clock, output, 0, 0, 0, 0))


@c_abi_typed_export("clock_getres", "i32", ("i32", "ptr"))
def clock_getres(clock: i64, output: c_ptr) -> i64:
    return status(syscall6(229, clock, output, 0, 0, 0, 0))


@c_abi_typed_export("rename", "i32", ("ptr", "ptr"))
def rename(source: c_ptr, target: c_ptr) -> i64:
    return status(syscall6(82, source, target, 0, 0, 0, 0))


@c_abi_typed_export("chdir", "i32", ("ptr",))
def chdir(path: c_ptr) -> i64:
    return status(syscall6(80, path, 0, 0, 0, 0, 0))


@c_abi_typed_export("dup", "i32", ("i32",))
def dup(descriptor: i64) -> i64:
    return status(syscall6(32, descriptor, 0, 0, 0, 0, 0))


@c_abi_typed_export("dup2", "i32", ("i32", "i32"))
def dup2(descriptor: i64, wanted: i64) -> i64:
    return status(syscall6(33, descriptor, wanted, 0, 0, 0, 0))


@c_abi_export("pcc_c_create_exclusive")
def create_exclusive(name: c_ptr, directory: i64) -> i64:
    """A new directory, or the descriptor of a new file (O_RDWR | O_CREAT | O_EXCL)."""
    if directory != 0:
        return syscall6(83, name, 448, 0, 0, 0, 0)
    return syscall6(2, name, 194, 384, 0, 0, 0)


@c_abi_typed_export("getentropy", "i32", ("ptr", "i64"))
def getentropy(target: c_ptr, size: i64) -> i64:
    if size > 256:
        set_errno(5)
        return -1
    return 0 if status(syscall6(318, target, size, 0, 0, 0, 0)) == size else -1


@c_abi_typed_export("getppid", "i32", ())
def getppid() -> i64:
    return 0


@c_abi_typed_export("getuid", "u32", ())
def getuid() -> i64:
    return syscall6(102, 0, 0, 0, 0, 0, 0)


@c_abi_typed_export("getgid", "u32", ())
def getgid() -> i64:
    return syscall6(104, 0, 0, 0, 0, 0, 0)


# DIR: the owned stream, then the current struct dirent (inode, offset,
# record size, type at 18, name at 19).


@c_abi_export("opendir")
def opendir(path: c_ptr) -> c_ptr:
    stream = directory_open(path)
    if ptr_is_null(stream):
        return null()
    directory = malloc(296)
    if ptr_is_null(directory):
        directory_close(stream)
        set_errno(12)
        return null()
    store_ptr(directory, 0, stream)
    return directory


@c_abi_export("readdir")
def readdir(directory: c_ptr) -> c_ptr:
    name = directory_next(load_ptr(directory, 0))
    if ptr_is_null(name):
        return null()
    # The kernel's record has the layout of struct dirent.
    entry = ptr_add(directory, 8)
    size: i64 = strlen(name)
    memcpy(entry, ptr_add(name, -19), 19 + (size if size < 255 else 255))
    store_i8(entry, 19 + (size if size < 255 else 255), 0)
    return entry


@c_abi_typed_export("closedir", "i32", ("ptr",))
def closedir(directory: c_ptr) -> i64:
    result: i64 = directory_close(load_ptr(directory, 0))
    free(directory)
    return 0 if result == 0 else -1


# Signals that the program sends itself


@c_abi_typed_export("raise", "i32", ("i32",))
def raise_signal(number: i64) -> i64:
    return status(syscall6(234, 1, 1, number, 0, 0, 0))


@c_abi_typed_export("kill", "i32", ("i32", "i32"))
def kill(process: i64, number: i64) -> i64:
    return status(syscall6(62, process, number, 0, 0, 0, 0))


@c_abi_typed_export("sigprocmask", "i32", ("i32", "ptr", "ptr"))
def sigprocmask(how: i64, wanted: c_ptr, old: c_ptr) -> i64:
    if not ptr_is_null(old):
        memset(old, 0, 128)
    return status(syscall6(14, how, wanted, old, 8, 0, 0))


@c_abi_typed_export("pthread_sigmask", "i32", ("i32", "ptr", "ptr"))
def pthread_sigmask(how: i64, wanted: c_ptr, old: c_ptr) -> i64:
    return 0 if sigprocmask(how, wanted, old) == 0 else 22


@c_abi_typed_export("sigpending", "i32", ("ptr",))
def sigpending(pending: c_ptr) -> i64:
    memset(pending, 0, 128)
    return status(syscall6(127, pending, 8, 0, 0, 0, 0))


@c_abi_typed_export("system", "i32", ("ptr",))
def system(command: c_ptr) -> i64:
    # There is no command processor.
    if ptr_is_null(command):
        return 0
    set_errno(38)
    return -1


# Thread objects of a program with one thread


@c_abi_export("pcc_wasm64_thread_objects_end")
def thread_objects_end() -> None:
    head = global_addr("pcc_wasm64_thread_exit_head")
    while not ptr_is_null(load_ptr(head, 0)):
        node = load_ptr(head, 0)
        store_ptr(head, 0, load_ptr(node, 0))
        call_void_ptr1(load_ptr(node, 8), load_ptr(node, 16))
        free(node)


@c_abi_typed_export("__cxa_thread_atexit_impl", "i32", ("ptr", "ptr", "ptr"))
def thread_atexit(destructor: c_ptr, value: c_ptr, library: c_ptr) -> i64:
    """End a thread_local object: before any object of static storage ends."""
    node = malloc(24)
    if ptr_is_null(node):
        return -1
    head = global_addr("pcc_wasm64_thread_exit_head")
    store_ptr(node, 0, load_ptr(head, 0))
    store_ptr(node, 8, destructor)
    store_ptr(node, 16, value)
    store_ptr(head, 0, node)
    run_first_at_exit(function_addr("pcc_wasm64_thread_objects_end"))
    return 0


@c_abi_typed_export("pthread_self", "i64", ())
def pthread_self() -> i64:
    return 1


@c_abi_typed_export("pthread_equal", "i32", ("i64", "i64"))
def pthread_equal(left: i64, right: i64) -> i64:
    return 1 if left == right else 0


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
