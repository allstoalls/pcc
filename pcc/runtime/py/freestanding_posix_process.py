"""Blocking POSIX calls, and process creation with a list of child steps.

A process of ``pcc_posix_fork_exec`` runs only the code of this module between
fork and exec, and on macOS the handlers of pthread_atfork: this module takes
no lock, allocates nothing and touches no managed object. ``pcc.stdlib.posix`` prepares every string and vector before the fork.
``pcc_posix_fork`` makes one that goes on as the program, and
``pcc_posix_fork_beside`` one that is a child of this process's parent.

A child step is eight 64-bit words: the number of a ``pcc_posix_call``
operation, its operands a to d, the address of the text that reports a failure
of the step (or 0), 1 to go on after a failure, and one unused word. The
numbers from 2000 are steps that only a child takes.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, define_global_i32, frame_address, global_addr, int_to_ptr, load_i32, load_i64, load_i8, load_ptr,
    process_exit, ptr_add, ptr_is_null, ptr_to_int, stack_alloc, store_i8, strlen, target_sys_platform,
)

__pcc_freestanding__ = True

pcc_posix_call = extern(
    "pcc_posix_call",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64
)
pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
pcc_thread_fork_prepare = extern("pcc_thread_fork_prepare", (), c_void)
pcc_thread_fork_finish = extern("pcc_thread_fork_finish", (c_int64,), c_void)
fork = extern("fork", (), c_int32)
pcc_errno_location = extern("pcc_errno_location", (), c_ptr)

# Whether the C library's fork() runs the runtime's handlers (pcc_capi_fork_ready).
define_global_i32("pcc_posix_fork_handled", 0)


@c_abi_export("pcc_posix_call_blocking")
def pcc_posix_call_blocking(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    """The call, while a collector on another thread need not wait for it."""
    entered: i64 = pcc_thread_blocking_enter(frame_address())
    result: i64 = pcc_posix_call(number, a, b, c, d, e, f)
    pcc_thread_blocking_leave(entered)
    return result


@c_abi_export("pcc_posix_fork")
def pcc_posix_fork() -> i64:
    """The id of a new process in which this thread goes on, 0 in that
    process, or a negative errno. Other threads may run; none of them is in
    the new process."""
    if load_i32(global_addr("pcc_posix_fork_handled"), 0) != 0:
        return pcc_posix_fork_with_handlers()
    pcc_thread_fork_prepare()
    pid: i64 = pcc_posix_call(57, 0, 0, 0, 0, 0, 0)
    pcc_thread_fork_finish(pid)
    return pid


@c_abi_export("pcc_posix_fork_with_handlers")
def pcc_posix_fork_with_handlers() -> i64:
    """The same through the C library's fork(), whose handlers stop the program
    and let it go on (py_capi_fork_runtime.py). The C library may hold a lock
    while a handler waits for the other threads, so a thread that waits for the
    lock is not among them."""
    entered: i64 = pcc_thread_blocking_enter(frame_address())
    pid: i64 = fork()
    error: i64 = 0
    if pid < 0:
        error = load_i32(pcc_errno_location(), 0)
    pcc_thread_blocking_leave(entered)
    return pid if pid >= 0 else 0 - error


@c_abi_export("pcc_posix_fork_beside")
def pcc_posix_fork_beside() -> i64:
    """As ``pcc_posix_fork``, but the new process is a child of this one's
    parent, which waits for it. Only Linux makes one; elsewhere the answer is
    a negative errno."""
    pcc_thread_fork_prepare()
    # clone(CLONE_PARENT | SIGCHLD): this stack and this thread's storage.
    pid: i64 = pcc_posix_call(56, 32785, 0, 0, 0, 0, 0)
    pcc_thread_fork_finish(pid)
    return pid


@c_abi_export("pcc_posix_child_open")
def _child_open(path: i64, flags: i64, mode: i64, target: i64, directory: i64) -> i64:
    fd: i64 = pcc_posix_call(257, directory, path, flags, mode, 0, 0)
    if fd < 0 or fd == target:
        return fd
    result: i64 = pcc_posix_call(33, fd, target, 0, 0, 0, 0)
    pcc_posix_call(3, fd, 0, 0, 0, 0, 0)
    return result


@c_abi_export("pcc_posix_child_dup2")
def _child_dup2(source: i64, target: i64) -> i64:
    # dup2 of a descriptor onto itself would leave it closed by the exec.
    if source == target:
        return pcc_posix_call(1061, source, 1, 0, 0, 0, 0)
    return pcc_posix_call(33, source, target, 0, 0, 0, 0)


@c_abi_export("pcc_posix_child_report")
def _child_report(fd: i64, error: i64, text: i64) -> None:
    """``OSError:<errno in hexadecimal>:<text>``, what subprocess reads."""
    if fd < 0:
        return
    pcc_posix_call(1, fd, ptr_to_int(cstr("OSError:")), 8, 0, 0, 0)
    digits = stack_alloc(16)
    at: i64 = 16
    while error > 0 and at > 0:
        digit: i64 = error & 15
        at = at - 1
        store_i8(digits, at, digit + 48 if digit < 10 else digit + 87)
        error = error >> 4
    pcc_posix_call(1, fd, ptr_to_int(ptr_add(digits, at)), 16 - at, 0, 0, 0)
    pcc_posix_call(1, fd, ptr_to_int(cstr(":")), 1, 0, 0, 0)
    if text != 0:
        pcc_posix_call(1, fd, text, strlen(int_to_ptr(text)), 0, 0, 0)


@c_abi_export("pcc_posix_child_steps")
def pcc_posix_child_steps(steps: i64, count: i64, report: i64) -> i64:
    """Take the steps in order; 0, or the errno of the step that failed."""
    index: i64 = 0
    while index < count:
        step = int_to_ptr(steps + index * 64)
        number: i64 = load_i64(step, 0)
        a: i64 = load_i64(step, 8)
        b: i64 = load_i64(step, 16)
        c: i64 = load_i64(step, 24)
        d: i64 = load_i64(step, 32)
        result: i64 = 0
        if number == 2000:
            result = _child_open(a, b, c, d, load_i64(step, 56))
        elif number == 2001:
            result = _child_dup2(a, b)
        else:
            result = pcc_posix_call(number, a, b, c, d, 0, 0)
        if result < 0 and load_i64(step, 48) == 0:
            _child_report(report, 0 - result, load_i64(step, 40))
            return 0 - result
        index = index + 1
    return 0


@c_abi_export("pcc_posix_child_exec")
def pcc_posix_child_exec(paths: i64, argv: i64, environment: i64, report: i64) -> i64:
    """Try each path of a null-terminated vector; return only on failure."""
    vector = int_to_ptr(paths)
    index: i64 = 0
    saved: i64 = 0
    error: i64 = 2
    while not ptr_is_null(load_ptr(vector, index * 8)):
        error = 0 - pcc_posix_call(59, ptr_to_int(load_ptr(vector, index * 8)), argv, environment, 0, 0, 0)
        # ENOENT and ENOTDIR go on to the next directory of the search path.
        if error != 2 and error != 20 and saved == 0:
            saved = error
        index = index + 1
    if saved != 0:
        error = saved
    _child_report(report, error, 0)
    return error


@c_abi_export("pcc_posix_fork_exec")
def pcc_posix_fork_exec(steps: i64, count: i64, paths: i64, argv: i64, environment: i64, report: i64) -> i64:
    """The process id of a child that takes the steps and then executes the
    first usable path, or a negative errno of fork. The child writes a failure
    to ``report``, a descriptor that the exec closes, and exits with 255.
    Without a report (-1) it exits with 127, as os.spawnv and a shell do."""
    pid: i64 = 0
    if load_i32(global_addr("pcc_posix_fork_handled"), 0) != 0 and load_i8(target_sys_platform(), 0) != 108:
        # Every fork() of macOS runs the handlers. Linux makes this child with
        # a system call, so none runs there.
        pid = pcc_posix_fork_with_handlers()
    else:
        pid = pcc_posix_call(57, 0, 0, 0, 0, 0, 0)
    if pid != 0:
        return pid
    if pcc_posix_child_steps(steps, count, report) == 0:
        pcc_posix_child_exec(paths, argv, environment, report)
    process_exit(127 if report < 0 else 255)
    return -1
