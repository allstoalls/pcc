"""pcc-Python runtime ported from the removed C file py_os_substrate.c.

The stat helpers delegate ABI-sensitive ``struct stat`` reads to
pcc.unsafe intrinsics. The runtime source stays portable and does not encode
Darwin/Linux field offsets directly.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_INT,
    PY_TYPE_MEMORYVIEW, PY_TYPE_STR,
)

from pcc.extern import (
    extern,
    c_abi_export,
    c_double,
    c_int32,
    c_int64,
    c_ptr,
    c_size_t,
    c_void,
)
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    frame_address,
    free,
    global_load_ptr,
    global_store_ptr,
    global_addr,
    int_to_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    target_platform_machine,
    target_sys_platform,
    windows_full_path,
)

localtime_r = extern("localtime_r", (c_ptr, c_ptr), c_ptr)
strftime = extern("strftime", (c_ptr, c_size_t, c_ptr, c_ptr), c_size_t)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_sys_stream_object = extern("py_sys_stream_object", (c_int64,), c_ptr)
py_sys_stream_state = extern("py_sys_stream_state", (c_int64,), c_int64)
py_sys_stream_call = extern("py_sys_stream_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_file_readline = extern("py_file_readline", (c_ptr, c_int64), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_strip = extern("py_str_strip", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_contains = extern("py_list_contains", (c_ptr, c_ptr), c_int64)
py_os_path_abspath = extern("py_os_path_abspath", (c_ptr,), c_ptr)
py_os_path_expanduser = extern("py_os_path_expanduser", (c_ptr,), c_ptr)
pcc_platform_getenv_copy = extern("pcc_platform_getenv_copy", (c_ptr, c_ptr), c_int64)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
pcc_runtime_now_us = extern("pcc_platform_wall_time_us", (), c_int64)
pcc_runtime_monotonic_us = extern("pcc_platform_monotonic_us", (), c_int64)
pcc_platform_monotonic_ns = extern("pcc_platform_monotonic_ns", (), c_int64)
pcc_platform_wall_time_ns = extern("pcc_platform_wall_time_ns", (), c_int64)
pcc_platform_sleep_interruptible_ns = extern(
    "pcc_platform_sleep_interruptible_ns", (c_int64,), c_int64
)
py_signal_poll = extern("py_signal_poll", (), c_int64)
pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
arc4random_buf = extern("arc4random_buf", (c_ptr, c_size_t), c_void)
write_sys = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)
pcc_platform_access = extern(
    "pcc_platform_access", (c_ptr, c_int64), c_int64
)
pcc_platform_getcwd = extern(
    "pcc_platform_getcwd", (c_ptr, c_int64), c_ptr
)
pcc_platform_stat_kind = extern(
    "pcc_platform_stat_kind", (c_ptr,), c_int64
)
pcc_platform_stat_mtime = extern(
    "pcc_platform_stat_mtime", (c_ptr,), c_double
)
pcc_platform_realpath = extern(
    "pcc_platform_realpath", (c_ptr, c_ptr, c_int64), c_ptr
)
py_program_argc = extern("py_program_argc", (), c_int64)
py_program_argv = extern("py_program_argv", (c_int64,), c_ptr)
py_program_mode = extern("py_program_mode", (), c_int32)

py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_errno_get = extern("pcc_errno_get", (), c_int32)
pcc_errno_exception_kind = extern("pcc_errno_exception_kind", (c_int32,), c_int64)
pcc_errno_message_into = extern("pcc_errno_message_into", (c_int32, c_ptr, c_int64), c_int32)
pcc_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int32)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int32)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)
py_module_attr_store = extern("py_module_attr_store", (c_ptr, c_ptr, c_ptr), c_int64)

_ERRNO_EXCEPTION = 0
_ERRNO_NUMBER = 1
_ERRNO_MESSAGE = 2
_ERRNO_ARGS = 3
_ERRNO_PENDING = 4
_ERRNO_SLOT_COUNT = 5
define_global_i32("pcc_errno_error_frame_map", _ERRNO_SLOT_COUNT)


def _errno_adopt(slots, index: int) -> int:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(slot, 0)):
        if not py_err_occurred():
            py_raise_owned(py_exc_new(19, cstr("OSError allocation failed")))
        return -1
    return -1 if py_err_occurred() else 0


def _errno_error_body(slots, number: int, message) -> None:
    # The existing walk/file error builders use the same owning-slot
    # protocol while constructing errno, strerror and args.
    kind: int = pcc_errno_exception_kind(number)
    store_ptr(slots, _ERRNO_EXCEPTION * C_POINTER_SIZE, py_exc_new(kind, message))
    if _errno_adopt(slots, _ERRNO_EXCEPTION) != 0:
        return
    store_ptr(slots, _ERRNO_NUMBER * C_POINTER_SIZE, py_int_from_i64(number))
    if _errno_adopt(slots, _ERRNO_NUMBER) != 0:
        return
    store_ptr(slots, _ERRNO_MESSAGE * C_POINTER_SIZE, py_str_new(message, strlen(message)))
    if _errno_adopt(slots, _ERRNO_MESSAGE) != 0:
        return
    store_ptr(slots, _ERRNO_ARGS * C_POINTER_SIZE, py_tuple_new(2))
    if _errno_adopt(slots, _ERRNO_ARGS) != 0:
        return
    py_tuple_set_item(load_ptr(slots, _ERRNO_ARGS * C_POINTER_SIZE), 0,
                      load_ptr(slots, _ERRNO_NUMBER * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _ERRNO_ARGS * C_POINTER_SIZE), 1,
                      load_ptr(slots, _ERRNO_MESSAGE * C_POINTER_SIZE))
    if not py_err_occurred():
        py_obj_setattr(load_ptr(slots, _ERRNO_EXCEPTION * C_POINTER_SIZE), cstr("errno"),
                       load_ptr(slots, _ERRNO_NUMBER * C_POINTER_SIZE))
    if not py_err_occurred():
        py_obj_setattr(load_ptr(slots, _ERRNO_EXCEPTION * C_POINTER_SIZE), cstr("strerror"),
                       load_ptr(slots, _ERRNO_MESSAGE * C_POINTER_SIZE))
    if not py_err_occurred():
        py_obj_setattr(load_ptr(slots, _ERRNO_EXCEPTION * C_POINTER_SIZE), cstr("args"),
                       load_ptr(slots, _ERRNO_ARGS * C_POINTER_SIZE))
    if not py_err_occurred():
        error = load_ptr(slots, _ERRNO_EXCEPTION * C_POINTER_SIZE)
        py_incref(error)
        py_raise_owned(error)


def _errno_os_error(number: int) -> None:
    """Raise CPython's errno-selected OSError subclass with (errno, strerror)."""
    if number <= 0:
        py_raise_owned(py_exc_new(7, cstr("platform failure did not publish errno")))
        return
    slots = stack_alloc(_ERRNO_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _ERRNO_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_errno_error_frame_map"), slots)
    message = stack_alloc(256)
    number = pcc_errno_public(number)
    pcc_errno_message_into(number, message, 256)
    _errno_error_body(slots, number, message)
    pending = ptr_add(slots, _ERRNO_PENDING * C_POINTER_SIZE)
    py_tls_exc_swap_slot(pending)
    index: int = _ERRNO_ARGS
    while index >= _ERRNO_EXCEPTION:
        pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(pending)
    pcc_gc_frame_leave(slots)


@c_abi_export("py_os_raise_errno")
def py_os_raise_errno(number: int) -> None:
    """Raise OSError for ``number`` without a filename, as an os call does."""
    _errno_os_error(number)


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT
    return load_i32(obj, 8)


define_global_ptr_null("py_path_getcwd_buf")
define_global_ptr_null("py_path_realpath_buf")


@c_abi_export("py_path_stat_kind")
def py_path_stat_kind(p) -> int:
    return pcc_platform_stat_kind(p)


@c_abi_export("py_path_stat_mtime")
def py_path_stat_mtime(p) -> float:
    return pcc_platform_stat_mtime(p)


@c_abi_export("py_time_monotonic")
def py_time_monotonic():
    return py_float_from_f64(pcc_runtime_monotonic_us() * 0.000001)


@c_abi_export("py_time_perf_counter")
def py_time_perf_counter():
    return py_float_from_f64(pcc_runtime_monotonic_us() * 0.000001)


@c_abi_export("py_time_time")
def py_time_time():
    return py_float_from_f64(pcc_runtime_now_us() * 0.000001)


@c_abi_export("py_time_perf_counter_ns")
def py_time_perf_counter_ns():
    return py_int_from_i64(pcc_platform_monotonic_ns())


@c_abi_export("py_time_monotonic_ns")
def py_time_monotonic_ns():
    return py_int_from_i64(pcc_platform_monotonic_ns())


@c_abi_export("py_time_time_ns")
def py_time_time_ns():
    return py_int_from_i64(pcc_platform_wall_time_ns())


@c_abi_export("py_time_sleep")
def py_time_sleep(delay):
    """``time.sleep(seconds)``.

    There was no native lowering for it, so any module calling ``time.sleep``
    resolved the call through CPython -- which fail-closes the whole enclosing
    function in the native pipeline. asyncio's event loop uses it for
    its idle wait, so a loop that ever went idle died with "no-libpython
    function unavailable: asyncio._run_once".

    Accepts an int or a float the way CPython does. A zero delay is a no-op and
    a negative one is a ValueError, both matching CPython -- an earlier version
    silently accepted a negative delay, which a differential run against
    CPython caught.
    """
    seconds: float = py_float_to_f64(delay)
    if seconds < 0.0:
        py_raise_owned(
            py_exc_new(2, cstr("sleep length must be non-negative"))
        )  # PY_EXC_VALUEERROR
        return null()
    if seconds > 0.0:
        # The sleep runs exited (Go's entersyscall): a collector walks this
        # thread's stack from this frame instead of waiting until it wakes.
        remaining: int = int(seconds * 1000000000.0)
        while remaining > 0:
            entered: int = pcc_thread_blocking_enter(frame_address())
            remaining = pcc_platform_sleep_interruptible_ns(remaining)
            pcc_thread_blocking_leave(entered)
            # A signal ends the sleep only if its handler raises.
            if py_signal_poll() != 0:
                return null()
    return global_load_ptr("py_None")


@c_abi_export("py_time_strftime")
def py_time_strftime(fmt):
    fmt_str = py_obj_str(fmt)
    if ptr_is_null(fmt_str):
        return null()
    raw_fmt = py_str_utf8(fmt_str)
    if ptr_is_null(raw_fmt):
        py_decref(fmt_str)
        return py_str_new(null(), 0)
    now_buf = malloc(8)
    tm_buf = malloc(128)
    out_buf = malloc(256)
    if ptr_is_null(now_buf) or ptr_is_null(tm_buf) or ptr_is_null(out_buf):
        free(now_buf)
        free(tm_buf)
        free(out_buf)
        py_decref(fmt_str)
        return null()
    store_i64(now_buf, 0, pcc_runtime_now_us() // 1000000)
    if ptr_is_null(localtime_r(now_buf, tm_buf)):
        free(now_buf)
        free(tm_buf)
        free(out_buf)
        py_decref(fmt_str)
        return py_str_new(null(), 0)
    n: int = strftime(out_buf, 256, raw_fmt, tm_buf)
    out = py_str_new(out_buf, n)
    free(now_buf)
    free(tm_buf)
    free(out_buf)
    py_decref(fmt_str)
    return out


@c_abi_export("py_sys_stdin_readline")
def py_sys_stdin_readline():
    """sys.stdin.readline(): the next whole line with its newline, '' at EOF.

    It reads through the same file object as iterating over sys.stdin does,
    so no line is lost between the two.
    """
    if py_sys_stream_state(0) != 0:
        return py_sys_stream_call(0, cstr("readline"), null())
    stream = py_sys_stream_object(0)
    if ptr_is_null(stream):
        return null()
    line = py_file_readline(stream, -1)
    py_decref(stream)
    return line


@c_abi_export("py_os_urandom")
def py_os_urandom(n_obj):
    n: int = py_int_value_i64(n_obj)
    if n < 0:
        return null()
    out = py_bytes_new(null(), n)
    if ptr_is_null(out):
        return null()
    if n > 0:
        arc4random_buf(ptr_add(out, 24), n)
    return out


@c_abi_export("py_path_getcwd")
def py_path_getcwd():
    buf = global_load_ptr("py_path_getcwd_buf")
    if ptr_is_null(buf):
        buf = malloc(8192)
        if ptr_is_null(buf):
            py_raise_owned(py_exc_new(19, cstr("could not allocate current directory buffer")))
            return null()
        global_store_ptr("py_path_getcwd_buf", buf)
    result = pcc_platform_getcwd(buf, 8192)
    if ptr_is_null(result):
        # The platform leaf publishes errno before returning NULL. Capture
        # it before formatting, allocation or any other operating-system call.
        number: int = pcc_errno_get()
        _errno_os_error(number)
        return null()
    return buf


@c_abi_export("py_path_realpath")
def py_path_realpath(p):
    if ptr_is_null(p):
        return null()
    buf = global_load_ptr("py_path_realpath_buf")
    if ptr_is_null(buf):
        buf = malloc(8192)
        if ptr_is_null(buf):
            return null()
        global_store_ptr("py_path_realpath_buf", buf)
    result = pcc_platform_realpath(p, buf, 8192)
    if ptr_is_null(result):
        return null()
    return buf


def _str_from_cstr(p):
    if ptr_is_null(p):
        return null()
    return py_str_new(p, strlen(p))


@c_abi_export("py_sys_platform_str")
def py_sys_platform_str():
    return _str_from_cstr(target_sys_platform())


@c_abi_export("py_platform_machine_str")
def py_platform_machine_str():
    machine = target_platform_machine()
    if load_i8(target_sys_platform(), 0) == 119 and load_i8(machine, 0) == 120:
        machine = cstr("AMD64")  # The name Windows gives x86_64.
    return _str_from_cstr(machine)


@c_abi_export("py_platform_release_str")
def py_platform_release_str():
    return py_str_new(cstr("0"), 1)


@c_abi_export("py_os_getcwd_str")
def py_os_getcwd_str():
    path = py_path_getcwd()
    if ptr_is_null(path):
        return null()
    result = _str_from_cstr(path)
    if ptr_is_null(result) and not py_err_occurred():
        py_raise_owned(py_exc_new(19, cstr("could not allocate current directory string")))
    return result


# sys.path and sys.argv are one list each for the whole program: every
# module reads it, and the program changes it in place or assigns another one.
define_global_ptr_null("pcc_sys_path_value")
define_global_i32("pcc_sys_path_rooted", 0)
define_global_ptr_null("pcc_sys_argv_value")
define_global_i32("pcc_sys_argv_rooted", 0)
define_global_i64("pcc_sys_path_mutex_bits", 0)


def _sys_path_mutex() -> c_ptr:
    slot = global_addr("pcc_sys_path_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate):
        return null()
    installed: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if installed != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(installed)
    return candidate


def _sys_list_keep(slot, rooted, value, replace: int):
    """Make ``value`` what ``slot`` holds; with ``replace`` 0 only while it
    holds nothing. NEW reference to the value it has afterwards, or NULL with
    an exception set."""
    mutex = _sys_path_mutex()
    if ptr_is_null(mutex) or pcc_mutex_lock(mutex) != 0:
        py_raise_owned(py_exc_new(7, cstr("sys list lock failed")))
        return null()
    if load_i32(rooted, 0) == 0:
        if ptr_is_null(pcc_gc_scheduler_root_register_handle(slot)):
            pcc_mutex_unlock(mutex)
            py_raise_owned(py_exc_new(19, cstr("sys list root registration failed")))
            return null()
        store_i32(rooted, 0, 1)
    pcc_py_gc_minor_graph_lock()
    old = pcc_gc_load_ptr(null(), slot)
    kept = value
    if not ptr_is_null(old):
        py_incref(old)
        if replace == 0:
            kept = old
    if ptr_eq(kept, value):
        pcc_gc_store_root(slot, value)
    py_incref(kept)
    pcc_py_gc_minor_graph_unlock()
    pcc_mutex_unlock(mutex)
    # The displaced value may run a finalizer: no lock is held here.
    if not ptr_is_null(old):
        py_decref(old)
    return kept


def _sys_list_current(slot):
    """NEW reference to what ``slot`` holds, or NULL."""
    pcc_py_gc_minor_graph_lock()
    current = pcc_gc_load_ptr(null(), slot)
    if not ptr_is_null(current):
        py_incref(current)
    pcc_py_gc_minor_graph_unlock()
    return current


def _sys_list_assign(slot, rooted, name, value) -> None:
    kept = _sys_list_keep(slot, rooted, value, 1)
    if ptr_is_null(kept):
        return
    py_decref(kept)
    # Code that holds the module object reads the name in its namespace.
    if not ptr_is_null(py_module_attrs_dict(cstr("sys"), 0)):
        py_module_attr_store(cstr("sys"), name, value)


@c_abi_export("py_sys_path_list")
def py_sys_path_list():
    """``sys.path``, made when it is first read."""
    slot = global_addr("pcc_sys_path_value")
    current = _sys_list_current(slot)
    if not ptr_is_null(current):
        return current
    made = py_sys_path_new()
    if ptr_is_null(made):
        return null()
    current = _sys_list_keep(slot, global_addr("pcc_sys_path_rooted"), made, 0)
    py_decref(made)
    return current


@c_abi_export("py_sys_path_set")
def py_sys_path_set(value) -> None:
    """``sys.path = value``."""
    _sys_list_assign(global_addr("pcc_sys_path_value"), global_addr("pcc_sys_path_rooted"),
                     cstr("path"), value)


@c_abi_export("py_sys_argv_list")
def py_sys_argv_list():
    """``sys.argv``, made of the process's arguments when it is first read."""
    slot = global_addr("pcc_sys_argv_value")
    current = _sys_list_current(slot)
    if not ptr_is_null(current):
        return current
    count: int = py_program_argc()
    made = py_list_new(count)
    if ptr_is_null(made):
        return null()
    index: int = 0
    while index < count:
        text = _str_from_cstr(py_program_argv(index))
        if ptr_is_null(text):
            py_decref(made)
            return null()
        py_list_append(made, text)
        py_decref(text)
        index += 1
    current = _sys_list_keep(slot, global_addr("pcc_sys_argv_rooted"), made, 0)
    py_decref(made)
    return current


@c_abi_export("py_sys_argv_set")
def py_sys_argv_set(value) -> None:
    """``sys.argv = value``."""
    _sys_list_assign(global_addr("pcc_sys_argv_value"), global_addr("pcc_sys_argv_rooted"),
                     cstr("argv"), value)


_SITE_RAW = 0
_SITE_TRIMMED = 1
_SITE_EXPANDED = 2
_SITE_RESULT = 3
_SITE_COUNT = 4
define_global_i32("pcc_package_site_frame_map", _SITE_COUNT)


def _package_site_entry(start, length: int):
    """Normalize a nonempty component with the runtime's path operations."""
    slots = stack_alloc(_SITE_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SITE_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_package_site_frame_map"), slots)
    raw = py_str_new(start, length)
    store_ptr(slots, _SITE_RAW * C_POINTER_SIZE, raw)
    if not ptr_is_null(raw):
        trimmed = py_str_strip(raw)
        store_ptr(slots, _SITE_TRIMMED * C_POINTER_SIZE, trimmed)
        if not ptr_is_null(trimmed) and py_str_byte_len(trimmed) > 0:
            expanded = py_os_path_expanduser(trimmed)
            store_ptr(slots, _SITE_EXPANDED * C_POINTER_SIZE, expanded)
            if not ptr_is_null(expanded):
                store_ptr(slots, _SITE_RESULT * C_POINTER_SIZE, py_os_path_abspath(expanded))
    index: int = _SITE_EXPANDED
    while index >= _SITE_RAW:
        pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())
        index -= 1
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, _SITE_RESULT * C_POINTER_SIZE))


@c_abi_export("py_package_site_snapshot")
def py_package_site_snapshot():
    """Copy before allocating Python objects or letting another thread run."""
    output = stack_alloc(C_POINTER_SIZE)
    if pcc_platform_getenv_copy(cstr("PCC_PACKAGE_SITE"), output) != 0:
        py_raise_owned(py_exc_new(19, cstr("could not copy PCC_PACKAGE_SITE")))
        return null()
    return load_ptr(output, 0)


@c_abi_export("py_package_site_next")
def py_package_site_next(cursor):
    """Advance a borrowed PCC_PACKAGE_SITE cursor. Return a NEW str or NULL.

    Use the target path separator, including drive letters on Windows. Empty
    fields never add the working directory. Both native extension discovery
    and the initial metadata search path read these same explicit roots.
    """
    separator: int = 59 if load_i8(target_sys_platform(), 0) == 119 else 58
    start = load_ptr(cursor, 0)
    while not ptr_is_null(start) and load_i8(start, 0) != 0:
        length: int = 0
        while load_i8(start, length) != 0 and load_i8(start, length) != separator:
            length += 1
        after = ptr_add(start, length)
        if load_i8(after, 0) != 0:
            after = ptr_add(after, 1)
        store_ptr(cursor, 0, after)
        if length > 0:
            site = _package_site_entry(start, length)
            if not ptr_is_null(site) or py_err_occurred():
                return site
        start = after
    return null()


def _script_path_entry(raw):
    # Windows uses the full launch path, including links. POSIX follows
    # links and permits backslashes as ordinary file name characters.
    windows: int = load_i8(target_sys_platform(), 0) == 119
    buffer = null()
    resolved = null()
    if windows:
        buffer = malloc(131072)
        if not ptr_is_null(buffer):
            resolved = windows_full_path(raw, buffer, 131072)
    else:
        resolved = py_path_realpath(raw)
    if ptr_is_null(resolved):
        resolved = raw

    i: int = 0
    length: int = 0
    while load_i8(resolved, i) != 0:
        byte: int = load_i8(resolved, i)
        if byte == 47 or (windows and byte == 92):
            length = i
            if i == 0 or (windows and load_i8(resolved, i - 1) == 58):
                length = i + 1
        i += 1
    result = py_str_new(resolved, length)
    if not ptr_is_null(buffer):
        free(buffer)
    return result


def _sys_path_first():
    path0 = null()
    mode: int = py_program_mode()
    if mode == 3 or mode == 4:
        path0 = py_str_new(null(), 0)
    elif mode == 1:
        raw = py_program_argv(0)
        if not ptr_is_null(raw):
            path0 = _script_path_entry(raw)
    if ptr_is_null(path0):
        path0 = py_os_getcwd_str()
    if ptr_is_null(path0):
        path0 = py_str_new(null(), 0)
    return path0


_PATH_LIST = 0
_PATH_ENTRY = 1
_PATH_COUNT = 2
define_global_i32("pcc_sys_path_frame_map", _PATH_COUNT)


@c_abi_export("py_sys_path_new")
def py_sys_path_new():
    """Script directory followed by explicit PCC sites, in search order."""
    slots = stack_alloc(_PATH_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _PATH_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_path_frame_map"), slots)
    result = ptr_add(slots, _PATH_LIST * C_POINTER_SIZE)
    entry = ptr_add(slots, _PATH_ENTRY * C_POINTER_SIZE)
    lst = py_list_new(0)
    store_ptr(result, 0, lst)
    if not ptr_is_null(lst):
        cursor = stack_alloc(C_POINTER_SIZE)
        raw = py_package_site_snapshot()
        store_ptr(cursor, 0, raw)
        item = null()
        if not py_err_occurred():
            item = _sys_path_first()
        while not ptr_is_null(item):
            store_ptr(entry, 0, item)
            if not py_err_occurred() and py_list_contains(lst, item) == 0:
                py_list_append(lst, item)
            pcc_gc_store_root(entry, null())
            if ptr_is_null(raw) or py_err_occurred():
                break
            item = py_package_site_next(cursor)
        free(raw)
        if py_err_occurred():
            pcc_gc_store_root(result, null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(result)


@c_abi_export("py_os_access")
def py_os_access(path, mode: int) -> int:
    if ptr_is_null(path):
        return 0
    owned = py_obj_str(path)
    if ptr_is_null(owned):
        return 0
    raw = py_str_utf8(owned)
    ok: int = 0
    if not ptr_is_null(raw):
        if pcc_platform_access(raw, mode) == 0:
            ok = 1
    py_decref(owned)
    return ok


@c_abi_export("py_os_write")
def py_os_write(fd: int, data) -> int:
    if ptr_is_null(data):
        return -1
    ptr = null()
    length = 0
    curr = data
    while not ptr_is_null(curr):
        tag = _type_of(curr)
        if tag == PY_TYPE_STR:  # PY_TYPE_STR
            ptr = py_str_utf8(curr)
            length = py_str_byte_len(curr)
            break
        elif tag == PY_TYPE_BYTES:  # PY_TYPE_BYTES
            ptr = ptr_add(curr, 24)
            length = load_i64(curr, 16)
            break
        elif tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
            # NULL with an exception for a released or strided view.
            length = py_bytes_len(curr)
            ptr = py_bytes_data_ptr(curr)
            break
        else:
            return -1

    if ptr_is_null(ptr) or length < 0:
        return -1
    return write_sys(fd, ptr, length)
