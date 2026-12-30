"""POSIX semaphores and named shared memory of static Linux programs.

A semaphore has glibc's layout, so that a process with glibc can share a named
one: the low half of the first word is the value, and its high half counts the
threads that wait. A named semaphore is the file ``/dev/shm/sem.NAME``. It
appears there complete, because a file without a name is written first and then
linked. Opening a name twice gives two mappings of one semaphore, where glibc
returns the first address again. Shared memory is the file ``/dev/shm/NAME``.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, atomic_rmw_i64, cstr, int_to_ptr, load_i8, load_i64, null, ptr_add,
    ptr_to_int, stack_alloc, store_i8, store_i32, store_i64, syscall6, target_platform_machine,
)

__pcc_freestanding__ = True

pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)
munmap = extern("munmap", (c_int64, c_int64), c_int32)

_SIZE = 32
_WAITER = 4294967296
_VALUE_MASK = 4294967295
_VALUE_MAX = 2147483647
_NAME_MAX = 255
_CREATE = 64
_EXCLUSIVE = 128
_HERE = -100  # AT_FDCWD


@c_abi_export("pcc_linux_semaphore_call")
def _call(x86_64: i64, aarch64: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if load_i8(target_platform_machine(), 0) == 97:
        return syscall6(aarch64, a, b, c, d, e, f)
    return syscall6(x86_64, a, b, c, d, e, f)


@c_abi_export("pcc_linux_semaphore_failure")
def _failure(number: i64) -> i64:
    pcc_errno_set(number)
    return -1


@c_abi_typed_export("sem_init", "i32", ("ptr", "i32", "u32"))
def sem_init(semaphore: c_ptr, shared: i64, value: i64) -> i64:
    if value > _VALUE_MAX:
        return _failure(22)
    store_i64(semaphore, 0, value)
    store_i64(semaphore, 8, 128 if shared != 0 else 0)
    return 0


@c_abi_typed_export("sem_destroy", "i32", ("ptr",))
def sem_destroy(semaphore: c_ptr) -> i64:
    return 0


@c_abi_typed_export("sem_getvalue", "i32", ("ptr", "ptr"))
def sem_getvalue(semaphore: c_ptr, output: c_ptr) -> i64:
    store_i32(output, 0, atomic_load_i64(semaphore, 0, "acquire") & _VALUE_MASK)
    return 0


@c_abi_typed_export("sem_post", "i32", ("ptr",))
def sem_post(semaphore: c_ptr) -> i64:
    state: i64 = atomic_load_i64(semaphore, 0, "relaxed")
    while True:
        if state & _VALUE_MASK == _VALUE_MAX:
            return _failure(75)
        seen: i64 = atomic_cas_i64(semaphore, 0, state, state + 1, "acq_rel", "relaxed")
        if seen == state:
            break
        state = seen
    if state >= _WAITER:
        _call(202, 98, ptr_to_int(semaphore), 1, 1, 0, 0, 0)  # FUTEX_WAKE
    return 0


@c_abi_export("pcc_linux_semaphore_take")
def _take(semaphore: c_ptr, cost: i64) -> i64:
    """Take one from the value, and ``cost`` from the word; 0 when it is zero."""
    state: i64 = atomic_load_i64(semaphore, 0, "relaxed")
    while state & _VALUE_MASK != 0:
        seen: i64 = atomic_cas_i64(semaphore, 0, state, state - cost, "acq_rel", "relaxed")
        if seen == state:
            return 1
        state = seen
    return 0


@c_abi_typed_export("sem_trywait", "i32", ("ptr",))
def sem_trywait(semaphore: c_ptr) -> i64:
    if _take(semaphore, 1) != 0:
        return 0
    return _failure(11)


@c_abi_typed_export("sem_timedwait", "i32", ("ptr", "ptr"))
def sem_timedwait(semaphore: c_ptr, deadline: c_ptr) -> i64:
    """Wait until ``deadline`` of the real-time clock, or without end for NULL."""
    if _take(semaphore, 1) != 0:
        return 0
    limit: i64 = ptr_to_int(deadline)
    if limit != 0:
        nanos: i64 = load_i64(deadline, 8)
        if nanos < 0 or nanos >= 1000000000:
            return _failure(22)
        if load_i64(deadline, 0) < 0:
            return _failure(110)
    atomic_rmw_i64("add", semaphore, 0, _WAITER, "acq_rel")
    while _take(semaphore, _WAITER + 1) == 0:
        # FUTEX_WAIT_BITSET with FUTEX_CLOCK_REALTIME takes an absolute time.
        status: i64 = _call(202, 98, ptr_to_int(semaphore), 265, 0, limit, 0, -1)
        if status < 0 and status != -11:
            atomic_rmw_i64("sub", semaphore, 0, _WAITER, "acq_rel")
            return _failure(0 - status)
    return 0


@c_abi_typed_export("sem_wait", "i32", ("ptr",))
def sem_wait(semaphore: c_ptr) -> i64:
    return sem_timedwait(semaphore, null())


@c_abi_export("pcc_linux_semaphore_path")
def _path(name: c_ptr, path: c_ptr, semaphore: i64) -> i64:
    """Write the file name of a semaphore or of shared memory; an error number, or 0."""
    prefix = cstr("/dev/shm/")
    limit: i64 = _NAME_MAX
    if semaphore != 0:
        prefix = cstr("/dev/shm/sem.")
        limit = _NAME_MAX - 4
    length: i64 = 0
    while load_i8(prefix, length) != 0:
        store_i8(path, length, load_i8(prefix, length))
        length = length + 1
    start: i64 = 1 if load_i8(name, 0) == 47 else 0
    index: i64 = 0
    while load_i8(name, start + index) != 0:
        if load_i8(name, start + index) == 47:
            return 22
        if index < limit:
            store_i8(path, length + index, load_i8(name, start + index))
        index = index + 1
    if index == 0:
        return 22
    if index > limit:
        return 36  # ENAMETOOLONG
    store_i8(path, length + index, 0)
    return 0


@c_abi_export("pcc_linux_semaphore_map")
def _map(descriptor: i64) -> i64:
    """Map an open semaphore file and close it; the address or a negative errno."""
    result: i64 = _call(8, 62, descriptor, 0, 2, 0, 0, 0)  # lseek to the end
    if result >= 0 and result < _SIZE:
        result = -22
    if result >= 0:
        result = _call(9, 222, 0, _SIZE, 3, 1, descriptor, 0)  # shared, for reading and writing
    _call(3, 57, descriptor, 0, 0, 0, 0, 0)
    return result


@c_abi_export("pcc_linux_semaphore_create")
def _create(path: c_ptr, mode: i64, value: i64) -> i64:
    """Link a complete new file as ``path``; the address or a negative errno."""
    # O_TMPFILE holds O_DIRECTORY, whose bit differs; with O_RDWR and O_CLOEXEC.
    flags: i64 = 4194304 + 524288 + 2 + 65536
    if load_i8(target_platform_machine(), 0) == 97:
        flags = 4194304 + 524288 + 2 + 16384
    descriptor: i64 = _call(257, 56, _HERE, ptr_to_int(cstr("/dev/shm")), flags, mode, 0, 0)
    if descriptor < 0:
        return descriptor
    content = stack_alloc(32)
    store_i64(content, 0, value)
    store_i64(content, 8, 128)
    store_i64(content, 16, 0)
    store_i64(content, 24, 0)
    result: i64 = _call(1, 64, descriptor, ptr_to_int(content), _SIZE, 0, 0, 0)
    if result >= 0 and result != _SIZE:
        result = -28
    if result >= 0:
        link = stack_alloc(48)
        prefix = cstr("/proc/self/fd/")
        length: i64 = 0
        while load_i8(prefix, length) != 0:
            store_i8(link, length, load_i8(prefix, length))
            length = length + 1
        scale: i64 = 1
        while descriptor // scale >= 10:
            scale = scale * 10
        while scale > 0:
            store_i8(link, length, 48 + descriptor // scale % 10)
            length = length + 1
            scale = scale // 10
        store_i8(link, length, 0)
        result = _call(265, 37, _HERE, ptr_to_int(link), _HERE, ptr_to_int(path), 1024, 0)
    if result < 0:
        _call(3, 57, descriptor, 0, 0, 0, 0, 0)
        return result
    return _map(descriptor)


@c_abi_typed_export("sem_open", "ptr", ("ptr", "i32", "u32", "u32"))
def sem_open(name: c_ptr, flags: i64, mode: i64, value: i64) -> c_ptr:
    """C declares the last two with an ellipsis; both ABIs pass them alike."""
    path = stack_alloc(272)
    result: i64 = 0 - _path(name, path, 1)
    if result == 0 and flags & _CREATE != 0 and value > _VALUE_MAX:
        result = -22
    attempts: i64 = 0
    while result == 0:
        result = -2
        if flags & (_CREATE + _EXCLUSIVE) != _CREATE + _EXCLUSIVE:
            # O_RDWR, O_CLOEXEC and O_NOFOLLOW, whose bit differs
            access: i64 = 2 + 524288 + 131072
            if load_i8(target_platform_machine(), 0) == 97:
                access = 2 + 524288 + 32768
            result = _call(257, 56, _HERE, ptr_to_int(path), access, 0, 0, 0)
            if result >= 0:
                result = _map(result)
        if result == -2 and flags & _CREATE != 0:
            result = _create(path, mode, value)
            attempts = attempts + 1
            if result == -17 and flags & _EXCLUSIVE == 0 and attempts < 100:
                result = 0  # another process made it first
    if result < 0:
        pcc_errno_set(0 - result)
        return null()
    return int_to_ptr(result)


@c_abi_typed_export("sem_close", "i32", ("ptr",))
def sem_close(semaphore: c_ptr) -> i64:
    return munmap(ptr_to_int(semaphore), _SIZE)


@c_abi_typed_export("sem_unlink", "i32", ("ptr",))
def sem_unlink(name: c_ptr) -> i64:
    return _unlink(name, 1)


@c_abi_export("pcc_linux_shared_name_unlink")
def _unlink(name: c_ptr, semaphore: i64) -> i64:
    path = stack_alloc(272)
    result: i64 = -2  # a name that no file can have
    if _path(name, path, semaphore) == 0:
        result = _call(263, 35, _HERE, ptr_to_int(path), 0, 0, 0, 0)
    if result == -1:
        result = -13  # another user's file in the sticky directory
    if result < 0:
        return _failure(0 - result)
    return 0


@c_abi_typed_export("shm_open", "i32", ("ptr", "i32", "u32"))
def shm_open(name: c_ptr, flags: i64, mode: i64) -> i64:
    path = stack_alloc(272)
    result: i64 = 0 - _path(name, path, 0)
    if result == 0:
        # with O_CLOEXEC and O_NOFOLLOW, whose bit differs
        access: i64 = flags | 524288 | 131072
        if load_i8(target_platform_machine(), 0) == 97:
            access = flags | 524288 | 32768
        result = _call(257, 56, _HERE, ptr_to_int(path), access, mode, 0, 0)
        if result == -21:
            result = -22
    if result < 0:
        return _failure(0 - result)
    return result


@c_abi_typed_export("shm_unlink", "i32", ("ptr",))
def shm_unlink(name: c_ptr) -> i64:
    return _unlink(name, 0)
