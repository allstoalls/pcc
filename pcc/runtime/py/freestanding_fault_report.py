"""Tracebacks of compiled code, written without the managed runtime.

faulthandler writes them from a signal handler or from a thread that the
runtime does not know, while the interrupted code may hold any lock. So this
module allocates nothing and touches no Python object: it follows the frame
records that every compiled function links (py_recursion_runtime) and calls
write(). The text is CPython's (Python/traceback.c).
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_rmw_i32,
    atomic_store_i32,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    null,
    process_exit,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    strlen,
)

__pcc_freestanding__ = True

platform_write = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)
wall_time_us = extern("pcc_platform_wall_time_us", (), c_int64)
monotonic_us = extern("pcc_platform_monotonic_us", (), c_int64)
frame_top = extern("py_frame_top", (), c_ptr)
current_thread_record = extern("pcc_thread_current_record", (), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
mutex_new = extern("pcc_mutex_new", (), c_ptr)
cond_new = extern("pcc_cond_new", (), c_ptr)
thread_create = extern("pcc_os_thread_create", (c_ptr, c_ptr, c_ptr), c_int64)
pthread_join = extern("pthread_join", (c_ptr, c_ptr), c_int64)
pthread_mutex_lock = extern("pthread_mutex_lock", (c_ptr,), c_int64)
pthread_mutex_unlock = extern("pthread_mutex_unlock", (c_ptr,), c_int64)
pthread_cond_signal = extern("pthread_cond_signal", (c_ptr,), c_int64)
pthread_cond_timedwait = extern("pthread_cond_timedwait", (c_ptr, c_ptr, c_ptr), c_int64)

# 1 while a report is written: a fault inside one does not begin another.
define_global_i32("pcc_fault_reporting", 0)
# The thread of dump_traceback_later and what it was told.
define_global_ptr_null("pcc_fault_watch_mutex")
define_global_ptr_null("pcc_fault_watch_cond")
define_global_ptr_null("pcc_fault_watch_header")
define_global_i64("pcc_fault_watch_thread", 0)
# The fork generation of the process that has the watching thread.
define_global_i64("pcc_fault_watch_generation", 0)
define_global_i64("pcc_fault_watch_timeout_us", 0)
define_global_i64("pcc_fault_watch_max_threads", 0)
define_global_i32("pcc_fault_watch_active", 0)
define_global_i32("pcc_fault_watch_cancelled", 0)
define_global_i32("pcc_fault_watch_fd", -1)
define_global_i32("pcc_fault_watch_repeat", 0)
define_global_i32("pcc_fault_watch_exit", 0)


@c_abi_export("pcc_fault_put")
def _put(fd: i64, text) -> None:
    platform_write(fd, text, strlen(text))


@c_abi_export("pcc_fault_put_decimal")
def _put_decimal(fd: i64, value: i64) -> None:
    digits = stack_alloc(24)
    place: i64 = 24
    rest: i64 = value
    while True:
        place = place - 1
        store_i8(digits, place, 48 + rest % 10)
        rest = rest // 10
        if rest == 0:
            break
    platform_write(fd, ptr_add(digits, place), 24 - place)


@c_abi_export("pcc_fault_put_hexadecimal")
def _put_hexadecimal(fd: i64, value: i64, width: i64) -> None:
    digits = stack_alloc(16)
    place: i64 = width
    rest: i64 = value
    while place > 0:
        place = place - 1
        digit: i64 = rest & 15
        store_i8(digits, place, digit + (48 if digit < 10 else 87))
        rest = (rest >> 4) & 1152921504606846975
    platform_write(fd, digits, width)


@c_abi_export("pcc_fault_put_text")
def _put_text(fd: i64, text) -> None:
    """At most 500 characters of UTF-8 text, the others than printable ASCII
    as escapes."""
    count: i64 = 0
    place: i64 = 0
    while True:
        start: i64 = place
        while count < 500:
            plain: i64 = load_i8(text, place)
            if plain < 32 or plain > 126:
                break
            place = place + 1
            count = count + 1
        if place > start:
            platform_write(fd, ptr_add(text, start), place - start)
        byte: i64 = load_i8(text, place) & 255
        if byte == 0:
            return
        if count == 500:
            _put(fd, cstr("..."))
            return
        follow: i64 = 0
        code: i64 = byte
        if byte >= 240:
            follow = 3
            code = byte & 7
        elif byte >= 224:
            follow = 2
            code = byte & 15
        elif byte >= 192:
            follow = 1
            code = byte & 31
        place = place + 1
        while follow > 0 and (load_i8(text, place) & 192) == 128:
            code = (code << 6) | (load_i8(text, place) & 63)
            place = place + 1
            follow = follow - 1
        if code <= 255:
            _put(fd, cstr("\\x"))
            _put_hexadecimal(fd, code, 2)
        elif code <= 65535:
            _put(fd, cstr("\\u"))
            _put_hexadecimal(fd, code, 4)
        else:
            _put(fd, cstr("\\U"))
            _put_hexadecimal(fd, code, 8)
        count = count + 1


@c_abi_export("pcc_fault_hidden_frame")
def _hidden_frame(descriptor) -> i64:
    """1 for a function of a module that CPython writes in C: there it has
    no frame."""
    if ptr_is_null(descriptor):
        return 0
    module = load_ptr(descriptor, 0)
    if ptr_is_null(module):
        return 0
    if (strcmp(module, cstr("faulthandler")) == 0 or strcmp(module, cstr("_signal")) == 0
            or strcmp(module, cstr("_posixcall")) == 0 or strcmp(module, cstr("posix")) == 0
            or strcmp(module, cstr("_posix_programs")) == 0 or strcmp(module, cstr("_thread")) == 0
            or strcmp(module, cstr("time")) == 0 or strcmp(module, cstr("select")) == 0
            or strcmp(module, cstr("_socket")) == 0 or strcmp(module, cstr("_ssl")) == 0
            or strcmp(module, cstr("_queue")) == 0 or strcmp(module, cstr("_sqlite3")) == 0):
        return 1
    return 0


@c_abi_export("pcc_fault_put_frames")
def _put_frames(fd: i64, top) -> None:
    """The frames from a record {line, back, descriptor}; a descriptor is
    {module, name, qualname, filename, first line, flags}."""
    if ptr_is_null(top):
        _put(fd, cstr("  <no Python frame>\n"))
        return
    record = top
    depth: i64 = 0
    while not ptr_is_null(record) and depth < 100:
        # The record can end while it is written.
        back = load_ptr(record, 8)
        descriptor = load_ptr(record, 16)
        if _hidden_frame(descriptor) != 0:
            record = back
            continue
        line: i64 = load_i64(record, 0)
        if ptr_is_null(descriptor):
            _put(fd, cstr("  <invalid frame>\n"))
            return
        if line == 0:
            line = load_i64(descriptor, 32)
        filename = load_ptr(descriptor, 24)
        name = load_ptr(descriptor, 8)
        _put(fd, cstr("  File "))
        if ptr_is_null(filename):
            _put(fd, cstr("???"))
        else:
            _put(fd, cstr("\""))
            _put_text(fd, filename)
            _put(fd, cstr("\""))
        _put(fd, cstr(", line "))
        _put_decimal(fd, line)
        _put(fd, cstr(" in "))
        if ptr_is_null(name):
            _put(fd, cstr("???"))
        else:
            _put_text(fd, name)
        _put(fd, cstr("\n"))
        record = back
        depth = depth + 1


@c_abi_export("pcc_fault_put_threads")
def _put_threads(fd: i64, own, max_threads: i64) -> None:
    """Every thread of the kernel's list {next, id, .., frame top's address
    at 224}, the newest first."""
    thread = global_load_ptr("pcc_thread_records_head_py")
    count: i64 = 0
    while not ptr_is_null(thread):
        if count != 0:
            _put(fd, cstr("\n"))
        if count >= max_threads:
            _put(fd, cstr("...\n"))
            return
        mine: i64 = 0
        if not ptr_is_null(own):
            if load_i64(own, 8) == load_i64(thread, 8):
                mine = 1
        _put(fd, cstr("Current thread 0x") if mine else cstr("Thread 0x"))
        _put_hexadecimal(fd, load_i64(thread, 8), 16)
        _put(fd, cstr(" (most recent call first):\n"))
        _put_frames(fd, load_ptr(load_ptr(thread, 224), 0))
        thread = load_ptr(thread, 0)
        count = count + 1


@c_abi_export("pcc_fault_write_traceback")
def pcc_fault_write_traceback(fd: i64, all_threads: i64, max_threads: i64) -> None:
    """Write the traceback of the calling thread, or of every thread."""
    if atomic_rmw_i32("xchg", global_addr("pcc_fault_reporting"), 0, 1, "acq_rel") != 0:
        return
    if all_threads != 0:
        _put_threads(fd, current_thread_record(), max_threads)
    else:
        _put(fd, cstr("Stack (most recent call first):\n"))
        _put_frames(fd, frame_top())
    atomic_store_i32(global_addr("pcc_fault_reporting"), 0, 0, "release")


@c_abi_export("pcc_fault_write_native_stack")
def pcc_fault_write_native_stack(fd: i64) -> None:
    _put(fd, cstr("Current thread's C stack trace (most recent call first):\n"))
    _put(fd, cstr("  <cannot get C stack on this system>\n"))


@c_abi_export("pcc_fault_watch")
def _watch(argument):
    """Report every thread each time the timeout passes. The program's
    threads may all be stuck, so this one is unknown to the runtime and
    waits for none of them."""
    mutex = global_load_ptr("pcc_fault_watch_mutex")
    cond = global_load_ptr("pcc_fault_watch_cond")
    cancelled = global_addr("pcc_fault_watch_cancelled")
    timeout: i64 = load_i64(global_addr("pcc_fault_watch_timeout_us"), 0)
    fd: i64 = load_i32(global_addr("pcc_fault_watch_fd"), 0)
    limit = stack_alloc(16)
    pthread_mutex_lock(mutex)
    while True:
        end: i64 = monotonic_us() + timeout
        left: i64 = timeout
        while left > 0 and load_i32(cancelled, 0) == 0:
            target: i64 = wall_time_us() + (left if left < 3600000000 else 3600000000)
            store_i64(limit, 0, target // 1000000)
            store_i64(limit, 8, target % 1000000 * 1000)
            pthread_cond_timedwait(cond, mutex, limit)
            left = end - monotonic_us()
        if load_i32(cancelled, 0) != 0:
            break
        _put(fd, global_load_ptr("pcc_fault_watch_header"))
        _put_threads(fd, null(), load_i64(global_addr("pcc_fault_watch_max_threads"), 0))
        if load_i32(global_addr("pcc_fault_watch_exit"), 0) != 0:
            process_exit(1)
        if load_i32(global_addr("pcc_fault_watch_repeat"), 0) == 0:
            break
    pthread_mutex_unlock(mutex)
    return null()


@c_abi_export("pcc_fault_watch_is_elsewhere")
def _watch_is_elsewhere() -> i64:
    """Whether the watching thread and its lock are those of the process that
    this one was forked from."""
    if load_i64(global_addr("pcc_fault_watch_generation"), 0) == load_i64(global_addr("pcc_fork_generation_py"), 0):
        return 0
    return 1


@c_abi_export("pcc_fault_watch_cancel")
def pcc_fault_watch_cancel() -> None:
    """End the watching thread; it writes nothing after this returns."""
    if load_i32(global_addr("pcc_fault_watch_active"), 0) == 0 or _watch_is_elsewhere() != 0:
        return
    mutex = global_load_ptr("pcc_fault_watch_mutex")
    pthread_mutex_lock(mutex)
    store_i32(global_addr("pcc_fault_watch_cancelled"), 0, 1)
    pthread_cond_signal(global_load_ptr("pcc_fault_watch_cond"))
    pthread_mutex_unlock(mutex)
    pthread_join(load_ptr(global_addr("pcc_fault_watch_thread"), 0), null())
    store_i32(global_addr("pcc_fault_watch_active"), 0, 0)


@c_abi_export("pcc_fault_watch_start")
def pcc_fault_watch_start(timeout_us: i64, header, fd: i64, repeat: i64, leave: i64, max_threads: i64) -> i64:
    """Start the watching thread; -1 when that fails. ``header`` stays in
    place until the cancel."""
    if ptr_is_null(global_load_ptr("pcc_fault_watch_mutex")) or _watch_is_elsewhere() != 0:
        store_i64(global_addr("pcc_fault_watch_generation"), 0, load_i64(global_addr("pcc_fork_generation_py"), 0))
        global_store_ptr("pcc_fault_watch_mutex", mutex_new())
        global_store_ptr("pcc_fault_watch_cond", cond_new())
        if ptr_is_null(global_load_ptr("pcc_fault_watch_mutex")) or ptr_is_null(
                global_load_ptr("pcc_fault_watch_cond")):
            return -1
    store_i64(global_addr("pcc_fault_watch_timeout_us"), 0, timeout_us)
    global_store_ptr("pcc_fault_watch_header", header)
    store_i32(global_addr("pcc_fault_watch_fd"), 0, fd)
    store_i32(global_addr("pcc_fault_watch_repeat"), 0, repeat)
    store_i32(global_addr("pcc_fault_watch_exit"), 0, leave)
    store_i64(global_addr("pcc_fault_watch_max_threads"), 0, max_threads)
    store_i32(global_addr("pcc_fault_watch_cancelled"), 0, 0)
    if thread_create(global_addr("pcc_fault_watch_thread"), function_addr("pcc_fault_watch"), null()) != 0:
        return -1
    store_i32(global_addr("pcc_fault_watch_active"), 0, 1)
    return 0
