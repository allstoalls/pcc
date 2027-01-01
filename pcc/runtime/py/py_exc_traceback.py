"""pcc-Python runtime ported from the removed C file py_exc_traceback.c.

Traceback frame growth, fail-closed runtime-contract errors, and cold
unhandled-exception formatting. Output matches the C runtime's stderr text,
but uses pcc.unsafe.write instead of variadic fprintf.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_FLAG_IMMORTAL,
    PYCLASSOBJECT_NAME_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PY_FLAG_EXC_SUPPRESS_CONTEXT,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_EXC,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_store_i64,
    atomic_load_i32,
    atomic_rmw_i32,
    calloc,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    frame_address,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    ptr_to_int,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    realloc,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    write,
)

# PyFrameRecord: {func 0, file 8, source 16, line i32 24, flags i32 28,
# carets i64 32, code 40}. ``code`` is the definition's descriptor or NULL.
_FRAME_RECORD_SIZE = 48
_RECORD_OWNS_TEXTS = 1
_RECORD_IN_CHAIN = 2
# A frame of the evaluator whose texts and line have not been read. The head
# of the chain is then no traceback object but a tuple (frame, place, tb_next)
# that _tb_resolve_links replaces.
_RECORD_IS_LINK = 4

fflush = extern("fflush", (c_ptr,), c_int32)
c_exit = extern("exit", (c_int32,), c_void)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_thread_blocking_leave = extern("pcc_thread_blocking_leave", (c_int64,), c_void)
getpid = extern("pcc_platform_getpid", (), c_int64)
platform_kill = extern("pcc_platform_kill", (c_int64, c_int64), c_int64)
pcc_signal_set_disposition = extern("pcc_signal_set_disposition", (c_int64, c_int64), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
pcc_capi_exception_type = extern("pcc_capi_exception_type", (c_ptr,), c_ptr)
py_exc_state_ensure_slot = extern("py_exc_state_ensure_slot", (c_ptr,), c_int64)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tls_exc_get = extern("py_tls_exc_get", (), c_ptr)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_exc_set_implicit_context_slots = extern("py_exc_set_implicit_context_slots", (c_ptr, c_ptr), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_code_class = extern("py_code_class", (), c_ptr)
py_code_of = extern("py_code_of", (c_ptr,), c_ptr)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_class_new_cache_candidate = extern("pcc_class_new_cache_candidate", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
pcc_class_publish_cache_candidate = extern("pcc_class_publish_cache_candidate", (c_ptr,), c_int64)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)

py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)

define_global_ptr_null("py_traceback_class_cache")
define_global_ptr_null("py_frame_class_cache")


# Cache slots are process-lifetime owners. The mutex protects registration and
# publication, never managed allocation or destruction. Candidates remain in
# an ordinary construction frame until publication (including reentrant calls).
define_global_i64("pcc_traceback_cache_mutex_bits", 0)
define_global_i32("pcc_traceback_cache_registered", 0)
define_global_i32("pcc_frame_cache_registered", 0)
define_global_i32("pcc_traceback_borrowed_map", -1)
define_global_i32("pcc_traceback_owned_map", 9)

_TB_EXCEPTION = 0
_TB_CLASS = 1
_TB_FRAME_CLASS = 2
_TB_CODE_CLASS = 3
_TB_CHAIN = 4
_TB_CODE = 5
_TB_FRAME = 6
_TB_ENTRY = 7
_TB_VALUE = 8
_TB_SLOT_COUNT = 9

pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
py_handled_exception_slot = extern("py_handled_exception_slot", (), c_ptr)

py_runtime_error_if_unset_abi = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
py_cleanup_one_root_preserving_exception = extern("py_cleanup_one_root_preserving_exception", (c_ptr,), c_void)
py_frame_top = extern("py_frame_top", (), c_ptr)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)
py_func_definition = extern("py_func_definition", (c_ptr,), c_ptr)
pcc_cached_name_key = extern("pcc_cached_name_key", (c_ptr,), c_ptr)
py_gen_shown = extern("py_gen_shown", (c_ptr,), c_ptr)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_module_namespace_of_file = extern("py_module_namespace_of_file", (c_ptr,), c_ptr)


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT       # PY_TYPE_INT
    return load_i32(obj, 8)


def _instance_like(obj) -> int:
    if ptr_is_null(obj) != 0:
        return 0
    if is_tagged_int(obj):
        return 0
    tag: int = _type_of(obj)
    if tag == PY_TYPE_INSTANCE:             # PY_TYPE_INSTANCE
        return 1
    if tag >= PY_TYPE_USER_CLASS_START:
        return 1
    return 0


def _is_user_exception(obj) -> int:
    if _instance_like(obj) == 0:
        return 0
    base = py_exc_builtin_class(0)       # PY_EXC_BASE
    if ptr_is_null(base) != 0:
        return 0
    return py_isinstance(obj, base)


def _write_error(data, count: int) -> None:
    # The standard error may be a pipe that another thread reads.
    entered: int = pcc_thread_blocking_enter(frame_address())
    write(2, data, count)
    pcc_thread_blocking_leave(entered)


def _write_raw(p) -> None:
    if ptr_is_null(p) != 0:
        return
    n: int = strlen(p)
    if n > 0:
        _write_error(p, n)


def _write_raw_or(p, fallback) -> None:
    if ptr_is_null(p) != 0:
        _write_raw(fallback)
        return
    _write_raw(p)


def _write_i64(v: int) -> None:
    if v == 0:
        _write_error(cstr("0"), 1)
        return
    if v < 0:
        _write_error(cstr("-"), 1)
        v = 0 - v

    buf = malloc(32)
    if ptr_is_null(buf) != 0:
        return
    n: int = 0
    while v > 0:
        digit: int = v % 10
        store_i8(buf, n, 48 + digit)
        n = n + 1
        v = v // 10
    i: int = n - 1
    while i >= 0:
        _write_error(ptr_add(buf, i), 1)
        i = i - 1
    free(buf)


def _write_heading(e) -> None:
    cls_name = cstr("Exception")
    cls = pcc_gc_load_ptr(e, ptr_add(e, 16))
    if ptr_is_null(cls) == 0:
        name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        if ptr_is_null(name) == 0:
            cls_name = name

    text = _exc_display_text(e)
    if ptr_is_null(text) == 0:
        _write_raw(cls_name)
        _write_error(cstr(": "), 2)
        _write_raw(py_str_utf8(text))
        _write_error(cstr("\n"), 1)
        py_decref(text)
        return
    _write_raw(cls_name)
    _write_error(cstr("\n"), 1)


def _exc_display_text(e):
    """NEW non-empty ``str(e)`` of a builtin exception object, or NULL.

    Non-str arguments (``ValueError(3)``, ``KeyError(('a', 1))``) render as
    CPython's ``str(exc)`` does instead of being dropped from the heading.
    """
    msg = pcc_gc_load_ptr(e, ptr_add(e, 24))
    if ptr_is_null(msg) != 0:
        return null()
    text = py_obj_str(e)
    if ptr_is_null(text) != 0:
        if py_err_occurred() != 0:
            py_clear_exception()
        return null()
    if _type_of(text) != PY_TYPE_STR or strlen(py_str_utf8(text)) == 0:
        py_decref(text)
        return null()
    return text


def _instance_class_name(exc):
    """The class name in the heading of an exception that is no builtin
    exception object. A C type's tp_name holds the module as well."""
    name = null()
    type_obj = pcc_capi_exception_type(exc)
    if ptr_is_null(type_obj) == 0:
        name = load_ptr(type_obj, 32)
    else:
        cls = pcc_gc_load_ptr(exc, ptr_add(exc, 16))
        if ptr_is_null(cls) == 0:
            name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    if ptr_is_null(name) != 0:
        return cstr("Exception")
    return name


def _write_user_exception_heading(exc) -> None:
    cls_name = _instance_class_name(exc)

    saved_exc = py_current_exception()
    if ptr_is_null(saved_exc) == 0:
        py_incref(saved_exc)
        py_tls_exc_set(null())
    msg = py_obj_str(exc)
    if ptr_is_null(py_tls_exc_get()) == 0:
        py_clear_exception()
    if ptr_is_null(saved_exc) == 0:
        py_tls_exc_set(saved_exc)
        py_decref(saved_exc)
    if ptr_is_null(msg) == 0:
        if _type_of(msg) == PY_TYPE_STR:          # PY_TYPE_STR
            raw = py_str_utf8(msg)
            if ptr_is_null(raw) == 0:
                if strlen(raw) > 0:
                    _write_raw(cls_name)
                    _write_error(cstr(": "), 2)
                    _write_raw(raw)
                    _write_error(cstr("\n"), 1)
                    py_decref(msg)
                    return
        py_decref(msg)
    _write_raw(cls_name)
    _write_error(cstr("\n"), 1)


@c_abi_export("py_exc_is_traceback")
def py_exc_is_traceback(obj) -> int:
    """1 if ``obj`` is a traceback object, an instance of the traceback
    class py_exc_traceback_object builds, else 0."""
    if _instance_like(obj) == 0:
        return 0
    cls = int_to_ptr(atomic_load_i64(global_addr("py_traceback_class_cache"), 0, "acquire"))
    if ptr_is_null(cls) != 0:
        return 0
    if ptr_eq(pcc_gc_load_ptr(obj, ptr_add(obj, 16)), cls) != 0:
        return 1
    return 0


@c_abi_export("py_exc_append_frame")
def py_exc_append_frame(exc, func_name, filename, line: int) -> None:
    py_exc_append_frame_source(exc, func_name, filename, null(), line)


@c_abi_export("py_exc_append_frame_source")
def py_exc_append_frame_source(
    exc, func_name, filename, source_line, line: int
) -> None:
    py_exc_append_frame_carets(exc, func_name, filename, source_line, line, 0)


@c_abi_export("py_exc_append_frame_carets")
def py_exc_append_frame_carets(
    exc, func_name, filename, source_line, line: int, carets: int
) -> None:
    """Record a frame the exception passes through. ``carets`` packs the
    caret line printed under ``source_line`` (0 for none): four 16-bit
    counts, low to high, of spaces, ``~``, ``^`` and ``~``."""
    # A user exception instance records its frames in its state object.
    exc = py_exc_state(exc)
    if ptr_is_null(exc) != 0:
        return

    n_frames: int = load_i32(exc, 56)
    cap_frames: int = load_i32(exc, 60)
    if n_frames == cap_frames:
        new_cap: int = 8
        if cap_frames != 0:
            new_cap = cap_frames * 2
        newbuf = realloc(load_ptr(exc, 48), new_cap * _FRAME_RECORD_SIZE)
        if ptr_is_null(newbuf) != 0:
            return
        store_ptr(exc, 48, newbuf)
        store_i32(exc, 60, new_cap)

    traceback = load_ptr(exc, 48)
    fr = ptr_add(traceback, n_frames * _FRAME_RECORD_SIZE)
    store_ptr(fr, 0, func_name)
    store_ptr(fr, 8, filename)
    store_ptr(fr, 16, source_line)
    store_i32(fr, 24, line)
    store_i32(fr, 28, 0)
    store_i64(fr, 32, carets)
    # The frame that the exception leaves is still the innermost one.
    active = py_frame_top()
    if ptr_is_null(active) == 0:
        active = load_ptr(active, _FRAME_RECORD_DESC)
    store_ptr(fr, 40, active)
    store_i32(exc, 56, n_frames + 1)


@c_abi_export("py_exc_take_frames")
def py_exc_take_frames(destination, source) -> None:
    """Move exception ``source``'s frame records to the end of
    ``destination``'s: an exception raised in place of another keeps the
    frames the original passed through (``from m import name`` turning the
    member lookup's AttributeError into ImportError). The moved records
    keep their strings, and ``destination`` builds its own chain."""
    destination = py_exc_state(destination)
    source = py_exc_state(source)
    if ptr_is_null(destination) != 0 or ptr_is_null(source) != 0:
        return
    if ptr_eq(destination, source) != 0:
        return
    _tb_read_links(source)
    pcc_py_gc_minor_graph_lock()
    records = load_ptr(source, 48)
    count: int = load_i32(source, 56)
    store_i32(source, 56, 0)
    pcc_py_gc_minor_graph_unlock()
    index: int = 0
    while index < count:
        record = ptr_add(records, index * _FRAME_RECORD_SIZE)
        if _tb_reserve_record(destination) != 0:
            n_frames: int = load_i32(destination, 56)
            moved = ptr_add(load_ptr(destination, 48), n_frames * _FRAME_RECORD_SIZE)
            store_ptr(moved, 0, load_ptr(record, 0))
            store_ptr(moved, 8, load_ptr(record, 8))
            store_ptr(moved, 16, load_ptr(record, 16))
            store_i32(moved, 24, load_i32(record, 24))
            store_i32(moved, 28, load_i32(record, 28) & 1)  # owned strings; not in a chain
            store_i64(moved, 32, load_i64(record, 32))
            store_ptr(moved, 40, load_ptr(record, 40))
            store_i32(destination, 56, n_frames + 1)
        else:
            # Owned by neither exception now: release its strings.
            _tb_free_owned(record)
        index = index + 1


def _tb_reserve_record(exc) -> int:
    """1 when ``exc`` has room for one more frame record, growing its
    array if needed; 0 when it cannot grow."""
    n_frames: int = load_i32(exc, 56)
    cap_frames: int = load_i32(exc, 60)
    if n_frames < cap_frames:
        return 1
    new_cap: int = 8
    if cap_frames != 0:
        new_cap = cap_frames * 2
    grown = realloc(load_ptr(exc, 48), new_cap * _FRAME_RECORD_SIZE)
    if ptr_is_null(grown) != 0:
        return 0
    store_ptr(exc, 48, grown)
    store_i32(exc, 60, new_cap)
    return 1


@c_abi_export("py_exc_append_current_frame")
def py_exc_append_current_frame(site: c_ptr, index: int) -> None:
    """Record where the current exception leaves a function. ``site`` is the
    function's constant {name, file, lines, sources, carets} record; the last
    three are module tables that ``index``, the raise site, selects from."""
    if py_err_occurred() == 0:
        # An operation has answered that it failed, and has not raised.
        py_raise_owned(py_exc_new(7, cstr("an operation failed without an exception")))
    py_exc_append_frame_carets(
        py_current_exception(),
        load_ptr(site, 0),
        load_ptr(site, 8),
        load_ptr(load_ptr(site, 24), index * 8),
        load_i32(load_ptr(site, 16), index * 4),
        load_i64(load_ptr(site, 32), index * 8),
    )


@c_abi_export("py_attribute_error_if_unset")
def py_attribute_error_if_unset(message: c_ptr) -> None:
    """Raise AttributeError(message) for a lookup that found nothing and has
    raised nothing itself."""
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(6, message))  # PY_EXC_ATTRIBUTEERROR


@c_abi_export("py_runtime_error_if_unset")
def py_runtime_error_if_unset(helper_name: c_ptr, message: c_ptr) -> c_ptr:
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(helper_name) != 0:
        helper_name = cstr("<pcc runtime>")
    if ptr_is_null(message) != 0:
        message = cstr(
            "runtime helper returned NULL without setting an exception"
        )
    exc = py_exc_new(7, message)  # PY_EXC_RUNTIMEERROR
    if ptr_is_null(exc) == 0:
        py_exc_append_frame_source(
            exc,
            helper_name,
            cstr("<pcc runtime>"),
            cstr("runtime contract: NULL result without an exception"),
            0,
        )
        py_raise_owned(exc)
    return null()


@c_abi_export("py_exc_print_unhandled")
def py_exc_print_unhandled(exc) -> None:
    state = py_exc_state(exc)
    if ptr_is_null(state) != 0:
        if _is_user_exception(exc) != 0:
            _write_user_exception_heading(exc)
            _write_notes(exc)
            return
        _write_error(cstr("Unhandled non-exception object"), 30)
        if ptr_is_null(exc) != 0:
            _write_error(cstr(" (null)\n"), 8)
            return
        if is_tagged_int(exc):
            _write_error(cstr(" (tagged int)\n"), 14)
            return
        tag: int = _type_of(exc)
        _write_error(cstr(" (tag="), 6)
        _write_i64(tag)
        _write_error(cstr(")"), 1)
        if tag == PY_TYPE_STR:             # PY_TYPE_STR
            _write_error(cstr(": "), 2)
            _write_raw(ptr_add(exc, 40))
        _write_error(cstr("\n"), 1)
        return

    cause = pcc_gc_load_ptr(state, ptr_add(state, 32))
    context = pcc_gc_load_ptr(state, ptr_add(state, 40))
    suppressed: int = atomic_load_i32(state, 12, "relaxed") & PY_FLAG_EXC_SUPPRESS_CONTEXT
    if ptr_is_null(py_exc_state(cause)) == 0:
        py_exc_print_unhandled(cause)
        _write_error(
            cstr(
                "\nThe above exception was the direct cause of the "
                "following exception:\n\n"
            ),
            71,
        )
    elif suppressed == 0 and ptr_is_null(py_exc_state(context)) == 0:
        py_exc_print_unhandled(context)
        _write_error(
            cstr(
                "\nDuring handling of the above exception, another "
                "exception occurred:\n\n"
            ),
            70,
        )

    _write_error(cstr("Traceback (most recent call last):\n"), 35)
    state = py_exc_state(exc)
    _tb_read_links(state)
    traceback = load_ptr(state, 48)
    n_frames: int = load_i32(state, 56)
    i: int = n_frames - 1
    while i >= 0:
        fr = ptr_add(traceback, i * _FRAME_RECORD_SIZE)
        func_name = load_ptr(fr, 0)
        filename = load_ptr(fr, 8)
        source_line = load_ptr(fr, 16)
        line: int = load_i32(fr, 24)
        carets: int = load_i64(fr, 32)
        _write_error(cstr("  File \""), 8)
        _write_raw_or(filename, cstr("<unknown>"))
        _write_error(cstr("\", line "), 8)
        _write_i64(line)
        _write_error(cstr(", in "), 5)
        _write_raw_or(func_name, cstr("<module>"))
        _write_error(cstr("\n"), 1)
        source_buf = _tb_buf_new()
        if ptr_is_null(source_buf) == 0:
            _tb_source_into(source_buf, source_line, carets)
            if load_i64(source_buf, 8) > 0:
                _write_error(load_ptr(source_buf, 0), load_i64(source_buf, 8))
            _tb_buf_free(source_buf)
        i = i - 1
    if ptr_eq(state, exc) != 0:
        _write_heading(exc)
    else:
        _write_user_exception_heading(exc)
    _write_notes(exc)


# ---- traceback.format_exc() / traceback.print_exc() -----------------
#
# PccTbBuf helpers: a growable heap
# buffer {buf ptr @0, len i64 @8, cap i64 @16} that collects the
# CPython-style traceback text. Frames are emitted in reverse trail
# order (pcc appends the raise site first; CPython prints the outermost
# frame first under "most recent call last").


def _tb_buf_new():
    b = malloc(24)
    if ptr_is_null(b) != 0:
        return null()
    store_ptr(b, 0, null())
    store_i64(b, 8, 0)
    store_i64(b, 16, 0)
    return b


def _tb_buf_free(b) -> None:
    free(load_ptr(b, 0))
    free(b)


def _tb_reserve(b, extra: int) -> int:
    length: int = load_i64(b, 8)
    cap: int = load_i64(b, 16)
    if length + extra + 1 <= cap:
        return 1
    new_cap: int = cap
    if new_cap == 0:
        new_cap = 256
    while new_cap < length + extra + 1:
        new_cap = new_cap * 2
    nb = realloc(load_ptr(b, 0), new_cap)
    if ptr_is_null(nb) != 0:
        return 0
    store_ptr(b, 0, nb)
    store_i64(b, 16, new_cap)
    return 1


def _tb_append_n(b, s, n: int) -> None:
    if ptr_is_null(s) != 0:
        return
    if n <= 0:
        return
    if _tb_reserve(b, n) == 0:
        return
    buf = load_ptr(b, 0)
    length: int = load_i64(b, 8)
    memcpy(ptr_add(buf, length), s, n)
    store_i64(b, 8, length + n)
    store_i8(buf, length + n, 0)


def _tb_append(b, s) -> None:
    if ptr_is_null(s) != 0:
        return
    _tb_append_n(b, s, strlen(s))


def _tb_append_repeat(b, text, count: int) -> None:
    """Append the one-byte C string ``text`` ``count`` times."""
    while count > 0:
        _tb_append_n(b, text, 1)
        count = count - 1


def _tb_append_carets(b, carets: int) -> None:
    """Append the caret line ``carets`` packs (no indent, no newline)."""
    _tb_append_repeat(b, cstr(" "), carets & 0xFFFF)
    _tb_append_repeat(b, cstr("~"), (carets >> 16) & 0xFFFF)
    _tb_append_repeat(b, cstr("^"), (carets >> 32) & 0xFFFF)
    _tb_append_repeat(b, cstr("~"), (carets >> 48) & 0xFFFF)


def _tb_source_into(b, source, carets: int) -> None:
    """Append a frame's recorded source text, each of its lines indented
    by four spaces, then the caret line ``carets`` packs (none for 0)."""
    if ptr_is_null(source) != 0:
        return
    n: int = strlen(source)
    if n == 0:
        return
    start: int = 0
    index: int = 0
    while index <= n:
        if index == n or load_i8(source, index) == 10:
            _tb_append_n(b, cstr("    "), 4)
            _tb_append_n(b, ptr_add(source, start), index - start)
            _tb_append_n(b, cstr("\n"), 1)
            start = index + 1
        index = index + 1
    if carets != 0:
        _tb_append_n(b, cstr("    "), 4)
        _tb_append_carets(b, carets)
        _tb_append_n(b, cstr("\n"), 1)


def _tb_append_i64(b, v: int) -> None:
    if v == 0:
        _tb_append_n(b, cstr("0"), 1)
        return
    if v < 0:
        _tb_append_n(b, cstr("-"), 1)
        v = 0 - v
    tmp = malloc(32)
    if ptr_is_null(tmp) != 0:
        return
    n: int = 0
    while v > 0:
        digit: int = v % 10
        store_i8(tmp, n, 48 + digit)
        n = n + 1
        v = v // 10
    i: int = n - 1
    while i >= 0:
        _tb_append_n(b, ptr_add(tmp, i), 1)
        i = i - 1
    free(tmp)


def _tb_append_exc_heading(b, e) -> None:
    cls_name = cstr("Exception")
    cls = pcc_gc_load_ptr(e, ptr_add(e, 16))
    if ptr_is_null(cls) == 0:
        name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        if ptr_is_null(name) == 0:
            cls_name = name

    text = _exc_display_text(e)
    if ptr_is_null(text) == 0:
        _tb_append(b, cls_name)
        _tb_append_n(b, cstr(": "), 2)
        _tb_append(b, py_str_utf8(text))
        _tb_append_n(b, cstr("\n"), 1)
        py_decref(text)
        return
    _tb_append(b, cls_name)
    _tb_append_n(b, cstr("\n"), 1)


def _tb_append_user_exc_heading(b, exc) -> None:
    cls_name = _instance_class_name(exc)

    saved_exc = py_current_exception()
    if ptr_is_null(saved_exc) == 0:
        py_incref(saved_exc)
        py_tls_exc_set(null())
    msg = py_obj_str(exc)
    if ptr_is_null(py_tls_exc_get()) == 0:
        py_clear_exception()
    if ptr_is_null(saved_exc) == 0:
        py_tls_exc_set(saved_exc)
        py_decref(saved_exc)
    if ptr_is_null(msg) == 0:
        if _type_of(msg) == PY_TYPE_STR:          # PY_TYPE_STR
            raw = py_str_utf8(msg)
            if ptr_is_null(raw) == 0:
                if strlen(raw) > 0:
                    _tb_append(b, cls_name)
                    _tb_append_n(b, cstr(": "), 2)
                    _tb_append(b, raw)
                    _tb_append_n(b, cstr("\n"), 1)
                    py_decref(msg)
                    return
        py_decref(msg)
    _tb_append(b, cls_name)
    _tb_append_n(b, cstr("\n"), 1)


def _tb_format_into(b, exc, depth: int) -> None:
    if ptr_is_null(exc) != 0:
        _tb_append(b, cstr("NoneType: None\n"))
        return
    if is_tagged_int(exc):
        _tb_append(b, cstr("NoneType: None\n"))
        return
    state = py_exc_state(exc)
    if ptr_is_null(state) != 0:
        if _is_user_exception(exc) != 0:
            # An instance with no state object (none was made for it)
            # carries no frame records: emit the heading under the CPython
            # banner so callers still see the exception identity.
            _tb_append(b, cstr("Traceback (most recent call last):\n"))
            _tb_append_user_exc_heading(b, exc)
            _tb_append_notes(b, exc)
            return
        _tb_append(b, cstr("NoneType: None\n"))
        return

    # Chained causes oldest-first, CPython-style. Depth-capped so a
    # pathological __context__ cycle cannot recurse forever.
    if depth < 8:
        cause = pcc_gc_load_ptr(state, ptr_add(state, 32))
        context = pcc_gc_load_ptr(state, ptr_add(state, 40))
        suppressed: int = atomic_load_i32(state, 12, "relaxed") & PY_FLAG_EXC_SUPPRESS_CONTEXT
        if ptr_is_null(py_exc_state(cause)) == 0:
            _tb_format_into(b, cause, depth + 1)
            _tb_append(
                b,
                cstr(
                    "\nThe above exception was the direct cause of the "
                    "following exception:\n\n"
                ),
            )
        elif suppressed == 0 and ptr_is_null(py_exc_state(context)) == 0:
            _tb_format_into(b, context, depth + 1)
            _tb_append(
                b,
                cstr(
                    "\nDuring handling of the above exception, another "
                    "exception occurred:\n\n"
                ),
            )

    _tb_append(b, cstr("Traceback (most recent call last):\n"))
    state = py_exc_state(exc)
    _tb_read_links(state)
    traceback = load_ptr(state, 48)
    n_frames: int = load_i32(state, 56)
    i: int = n_frames - 1
    while i >= 0:
        fr = ptr_add(traceback, i * _FRAME_RECORD_SIZE)
        func_name = load_ptr(fr, 0)
        filename = load_ptr(fr, 8)
        source_line = load_ptr(fr, 16)
        line: int = load_i32(fr, 24)
        carets: int = load_i64(fr, 32)
        _tb_append_n(b, cstr("  File \""), 8)
        if ptr_is_null(filename) != 0:
            _tb_append_n(b, cstr("<unknown>"), 9)
        else:
            _tb_append(b, filename)
        _tb_append_n(b, cstr("\", line "), 8)
        _tb_append_i64(b, line)
        _tb_append_n(b, cstr(", in "), 5)
        if ptr_is_null(func_name) != 0:
            _tb_append_n(b, cstr("<module>"), 8)
        else:
            _tb_append(b, func_name)
        _tb_append_n(b, cstr("\n"), 1)
        _tb_source_into(b, source_line, carets)
        i = i - 1
    if ptr_eq(state, exc) != 0:
        _tb_append_exc_heading(b, exc)
    else:
        _tb_append_user_exc_heading(b, exc)
    _tb_append_notes(b, exc)


def _exc_notes_value(exc):
    """NEW ``exc.__notes__``, or NULL when it has none. The exception being
    handled stays the current one."""
    saved_exc = py_current_exception()
    if ptr_is_null(saved_exc) == 0:
        py_incref(saved_exc)
        py_tls_exc_set(null())
    notes = py_obj_getattr(exc, cstr("__notes__"))
    if ptr_is_null(py_tls_exc_get()) == 0:
        py_clear_exception()
    if ptr_is_null(saved_exc) == 0:
        py_tls_exc_set(saved_exc)
        py_decref(saved_exc)
    return notes


def _tb_append_note_text(b, text) -> None:
    """Append the str ``text`` (a NEW reference, released here) and a
    newline; a failed conversion (NULL) appends nothing."""
    if ptr_is_null(text) != 0:
        if py_err_occurred() != 0:
            py_clear_exception()
        return
    if _type_of(text) == PY_TYPE_STR:
        _tb_append(b, py_str_utf8(text))
        _tb_append_n(b, cstr("\n"), 1)
    py_decref(text)


def _tb_append_notes(b, exc) -> None:
    """The lines of ``exc.__notes__`` after the heading, as CPython's
    traceback prints them: str() of each note of a list or tuple, else
    repr() of the value when it is not None."""
    notes = _exc_notes_value(exc)
    if ptr_is_null(notes) != 0:
        return
    kind: int = _type_of(notes)
    if kind == PY_TYPE_LIST or kind == PY_TYPE_TUPLE:
        count: int = 0
        if kind == PY_TYPE_LIST:
            count = py_list_len(notes)
        else:
            count = py_tuple_len(notes)
        index: int = 0
        while index < count:
            note = null()
            if kind == PY_TYPE_LIST:
                note = py_list_get(notes, index)
            else:
                note = py_tuple_get(notes, index)
            if ptr_is_null(note) == 0:
                _tb_append_note_text(b, py_obj_str(note))
                py_decref(note)
            index = index + 1
    elif ptr_eq(notes, global_load_ptr("py_None")) == 0:
        _tb_append_note_text(b, py_obj_repr(notes))
    py_decref(notes)


def _write_notes(exc) -> None:
    b = _tb_buf_new()
    if ptr_is_null(b) != 0:
        return
    _tb_append_notes(b, exc)
    buf = load_ptr(b, 0)
    length: int = load_i64(b, 8)
    if ptr_is_null(buf) == 0:
        if length > 0:
            _write_error(buf, length)
        free(buf)
    free(b)


@c_abi_export("py_exc_traceback_format_exc")
def py_exc_traceback_format_exc(exc):
    b = _tb_buf_new()
    if ptr_is_null(b) != 0:
        return py_str_new(cstr(""), 0)
    _tb_format_into(b, exc, 0)
    buf = load_ptr(b, 0)
    length: int = load_i64(b, 8)
    if ptr_is_null(buf) != 0:
        free(b)
        return py_str_new(cstr(""), 0)
    result = py_str_new(buf, length)
    free(buf)
    free(b)
    return result


@c_abi_export("py_exc_handled_current")
def py_exc_handled_current():
    """NEW reference to the exception being handled, or None: what
    sys.exception() returns. Nothing allocates between the load from the
    handler's slot and the incref."""
    source = py_handled_exception_slot()
    value = null()
    if ptr_is_null(source) == 0:
        value = pcc_gc_load_ptr(null(), source)
    if ptr_is_null(value) != 0:
        value = global_load_ptr("py_None")
    py_incref(value)
    return value


define_global_i32("pcc_sys_exc_info_map", 4)


@c_abi_export("py_sys_exc_info")
def py_sys_exc_info():
    """NEW ``sys.exc_info()``: (type, value, traceback) of the exception
    being handled, or (None, None, None). Slot 0 holds the value, 1 its
    type, 2 its traceback and 3 the tuple, each registered before the
    next allocating call."""
    slots = stack_alloc(4 * C_POINTER_SIZE)
    memset(slots, 0, 4 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_exc_info_map"), slots)
    store_ptr(slots, 0, py_exc_handled_current())
    none = global_load_ptr("py_None")
    ok: int = 1
    if ptr_eq(pcc_gc_load_ptr(null(), slots), none) != 0:
        pcc_gc_store_root(ptr_add(slots, C_POINTER_SIZE), none)
        pcc_gc_store_root(ptr_add(slots, 2 * C_POINTER_SIZE), none)
    else:
        store_ptr(slots, C_POINTER_SIZE, py_type_builtin(pcc_gc_load_ptr(null(), slots)))
        store_ptr(slots, 2 * C_POINTER_SIZE, py_obj_getattr(pcc_gc_load_ptr(null(), slots), cstr("__traceback__")))
        if ptr_is_null(load_ptr(slots, C_POINTER_SIZE)) != 0 or ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) != 0:
            ok = 0
    if ok != 0:
        store_ptr(slots, 3 * C_POINTER_SIZE, py_tuple_new(3))
        if ptr_is_null(load_ptr(slots, 3 * C_POINTER_SIZE)) != 0:
            ok = 0
    if ok != 0:
        result = ptr_add(slots, 3 * C_POINTER_SIZE)
        py_tuple_set_item(pcc_gc_load_ptr(null(), result), 0, pcc_gc_load_ptr(null(), ptr_add(slots, C_POINTER_SIZE)))
        py_tuple_set_item(pcc_gc_load_ptr(null(), result), 1, pcc_gc_load_ptr(null(), slots))
        py_tuple_set_item(pcc_gc_load_ptr(null(), result), 2, pcc_gc_load_ptr(null(), ptr_add(slots, 2 * C_POINTER_SIZE)))
    index: int = 0
    while index < 3:
        py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    if ok == 0:
        py_cleanup_one_root_preserving_exception(ptr_add(slots, 3 * C_POINTER_SIZE))
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, 3 * C_POINTER_SIZE))


def _tb_cache_mutex():
    slot = global_addr("pcc_traceback_cache_mutex_bits")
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


def _tb_error(message) -> int:
    py_runtime_error_if_unset_abi(cstr("traceback construction"), message)
    return -1


def _tb_adopt(slot) -> None:
    pass
    # NEW results are stored directly into an empty registered slot before
    # any call. The barrier reloads under the relocation graph lock.


def _frame_runs(code) -> int:
    """Whether this thread is in a compiled function of the code object."""
    record = py_frame_top()
    while ptr_is_null(record) == 0:
        if _is_source_record(record) == 0:
            running = py_code_of(load_ptr(record, _FRAME_RECORD_DESC))
            if ptr_is_null(running) != 0:
                return -1
            same: int = ptr_eq(running, code)
            py_decref(running)
            if same != 0:
                return 1
        record = load_ptr(record, _FRAME_RECORD_BACK)
    return 0


def _frame_clear_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """frame.clear(). The frame object of a function that was left holds none
    of its variables, so there is nothing to do for it."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    result = null()
    owner = cstr("frame")
    if py_builtin_member_begin(args, slots, owner, cstr("clear"), 1, 0) == 0:
        cls = int_to_ptr(atomic_load_i64(global_addr("py_frame_class_cache"), 0, "acquire"))
        if _instance_like(load_ptr(slots, 0)) == 0 or py_isinstance(load_ptr(slots, 0), cls) == 0:
            py_builtin_member_receiver_error(1, owner, cstr("clear"), load_ptr(slots, 0))
        else:
            code = py_obj_getattr(load_ptr(slots, 0), cstr("f_code"))
            runs: int = -1
            if ptr_is_null(code) == 0:
                runs = _frame_runs(code)
                py_decref(code)
            if runs > 0:
                py_raise_owned(py_exc_new(7, cstr("cannot clear an executing frame")))
            elif runs == 0:
                # Only that of a suspended function has no f_locals.
                variables = py_obj_getattr(load_ptr(slots, 0), cstr("f_locals"))
                if ptr_is_null(variables) != 0:
                    py_clear_exception()
                    py_raise_owned(py_exc_new(7, cstr("cannot clear an suspended frame")))
                else:
                    py_decref(variables)
                    result = global_load_ptr("py_None")
                    py_incref(result)
    py_builtin_member_end(slots)
    return result


def _frame_class_add_clear(cls) -> int:
    captures = py_builtin_member_captures()
    if ptr_is_null(captures) != 0:
        return -1
    function = py_func_new_bound(_frame_clear_entry, captures, cstr("clear"), null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, cstr("clear"), function)
    py_decref(function)
    return status


def _tb_cache_class(cache, registered, name, destination, candidate) -> int:
    mutex = _tb_cache_mutex()
    if ptr_is_null(mutex) or pcc_mutex_lock(mutex) != 0:
        return _tb_error(cstr("class cache lock failed"))
    if load_i32(registered, 0) == 0:
        handle = pcc_gc_scheduler_root_register_handle(cache)
        if ptr_is_null(handle):
            pcc_mutex_unlock(mutex)
            return _tb_error(cstr("class cache root registration failed"))
        store_i32(registered, 0, 1)
    pcc_py_gc_minor_graph_lock()
    pcc_gc_store_root(destination, pcc_gc_load_ptr(null(), cache))
    pcc_py_gc_minor_graph_unlock()
    pcc_mutex_unlock(mutex)
    if ptr_is_null(load_ptr(destination, 0)) == 0:
        return 0

    # A finalizer may reenter here and publish first. No cache mutex or graph
    # lock spans construction, and the losing candidate never escapes.
    # Each frame and traceback receives these fields as it is built. Declare
    # them once so ordinary stores need no per-instance attribute dictionary.
    # A suspended frame can still leave f_locals unbound.
    fields = stack_alloc(7 * C_POINTER_SIZE)
    count: int = 6
    if ptr_eq(cache, global_addr("py_frame_class_cache")) != 0:
        count = 7
        store_ptr(fields, 0, cstr("f_code"))
        store_ptr(fields, C_POINTER_SIZE, cstr("f_lineno"))
        store_ptr(fields, 2 * C_POINTER_SIZE, cstr("f_lasti"))
        store_ptr(fields, 3 * C_POINTER_SIZE, cstr("f_globals"))
        store_ptr(fields, 4 * C_POINTER_SIZE, cstr("f_locals"))
        store_ptr(fields, 5 * C_POINTER_SIZE, cstr("f_generator"))
        store_ptr(fields, 6 * C_POINTER_SIZE, cstr("f_back"))
    else:
        store_ptr(fields, 0, cstr("tb_frame"))
        store_ptr(fields, C_POINTER_SIZE, cstr("tb_lineno"))
        store_ptr(fields, 2 * C_POINTER_SIZE, cstr("tb_lasti"))
        store_ptr(fields, 3 * C_POINTER_SIZE, cstr("_pcc_source"))
        store_ptr(fields, 4 * C_POINTER_SIZE, cstr("_pcc_carets"))
        store_ptr(fields, 5 * C_POINTER_SIZE, cstr("tb_next"))
    store_ptr(candidate, 0, pcc_class_new_cache_candidate(name, null(), 0, fields, count))
    _tb_adopt(candidate)
    if ptr_is_null(load_ptr(candidate, 0)):
        return _tb_error(cstr("class cache allocation failed"))
    if ptr_eq(cache, global_addr("py_frame_class_cache")) != 0 and _frame_class_add_clear(load_ptr(candidate, 0)) != 0:
        return -1
    if pcc_mutex_lock(mutex) != 0:
        py_cleanup_one_root_preserving_exception(candidate)
        return _tb_error(cstr("class cache publication lock failed"))
    pcc_py_gc_minor_graph_lock()
    published = pcc_gc_load_ptr(null(), cache)
    if ptr_is_null(published):
        cls = pcc_gc_load_ptr(null(), candidate)
        if pcc_class_publish_cache_candidate(cls) != 0:
            pcc_py_gc_minor_graph_unlock()
            pcc_mutex_unlock(mutex)
            py_cleanup_one_root_preserving_exception(candidate)
            return _tb_error(cstr("class list allocation failed"))
        # Cache is already a registered root. Transfer the sole candidate
        # owner after the last fallible publication step.
        atomic_store_i64(cache, 0, ptr_to_int(cls), "release")
        store_ptr(candidate, 0, null())
    pcc_gc_store_root(destination, pcc_gc_load_ptr(null(), cache))
    pcc_py_gc_minor_graph_unlock()
    pcc_mutex_unlock(mutex)
    # A losing candidate is still mortal and never discoverable.
    py_cleanup_one_root_preserving_exception(candidate)
    return 0


@c_abi_export("py_traceback_object_type")
def py_traceback_object_type(frame: int):
    """types.TracebackType, or types.FrameType with ``frame``, NEW."""
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    found = ptr_add(slots, _TB_CLASS * C_POINTER_SIZE)
    candidate = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if frame != 0:
        _tb_cache_class(global_addr("py_frame_class_cache"), global_addr("pcc_frame_cache_registered"), cstr("frame"), found, candidate)
    else:
        _tb_cache_class(global_addr("py_traceback_class_cache"), global_addr("pcc_traceback_cache_registered"), cstr("traceback"), found, candidate)
    py_cleanup_one_root_preserving_exception(candidate)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(found)


@c_abi_export("py_frame_is")
def py_frame_is(o) -> int:
    """Whether ``o`` is a frame object of compiled code."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    frame_class = int_to_ptr(atomic_load_i64(global_addr("py_frame_class_cache"), 0, "acquire"))
    if ptr_is_null(frame_class) != 0:
        return 0
    return ptr_eq(load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), frame_class)




def _tb_new_instance(slots, class_index: int, result_index: int) -> int:
    source = ptr_add(slots, class_index * C_POINTER_SIZE)
    destination = ptr_add(slots, result_index * C_POINTER_SIZE)
    store_ptr(destination, 0, py_instance_new(load_ptr(source, 0)))
    _tb_adopt(destination)
    if ptr_is_null(load_ptr(destination, 0)):
        return _tb_error(cstr("instance allocation failed"))
    return 0


def _tb_set_slot(slots, object_index: int, name, value_index: int) -> int:
    destination = ptr_add(slots, object_index * C_POINTER_SIZE)
    value = ptr_add(slots, value_index * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(value, 0)):
        return -1
    return py_instance_setattr(load_ptr(destination, 0), name, load_ptr(value, 0))


def _tb_set_value(slots, object_index: int, name) -> int:
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    _tb_adopt(value)
    rc: int = _tb_set_slot(slots, object_index, name, _TB_VALUE)
    py_cleanup_one_root_preserving_exception(value)
    return rc


def _tb_cstr_or(p, fallback):
    if ptr_is_null(p) != 0:
        return py_str_new(fallback, strlen(fallback))
    return py_str_new(p, strlen(p))


def _tb_strdup(text):
    """A malloc'd copy of the C string ``text``; NULL for NULL or when out
    of memory."""
    if ptr_is_null(text) != 0:
        return null()
    size: int = strlen(text)
    out = malloc(size + 1)
    if ptr_is_null(out) == 0:
        memcpy(out, text, size)
        store_i8(out, size, 0)
    return out


def _tb_free_owned(record) -> None:
    """Free a record's own strings (flag bit 0) and clear its flags."""
    if (load_i32(record, 28) & 1) != 0:
        free(load_ptr(record, 0))
        free(load_ptr(record, 8))
        if ptr_is_null(load_ptr(record, 16)) == 0:
            free(load_ptr(record, 16))
        store_ptr(record, 0, null())
        store_ptr(record, 8, null())
        store_ptr(record, 16, null())
    store_i32(record, 28, 0)


def _tb_new_entry(slots, index: int) -> int:
    """Build through authoritative slots, passing raw values only to ABI calls.

    Frame metadata points to immutable native strings, not managed objects;
    a record's own strings (rebuilt from an assigned traceback) are copied
    under the lock, since a finalizer run by an allocation below could
    reassign the traceback and free them."""
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), ptr_add(slots, _TB_EXCEPTION * C_POINTER_SIZE)))
    fr = ptr_add(load_ptr(state, 48), index * _FRAME_RECORD_SIZE)
    owned: int = load_i32(fr, 28) & 1
    func_name = load_ptr(fr, 0)
    filename = load_ptr(fr, 8)
    source_line = load_ptr(fr, 16)
    line: int = load_i32(fr, 24)
    carets: int = load_i64(fr, 32)
    code = load_ptr(fr, 40)
    if _describes(code, func_name, filename) == 0:
        code = null()
    if owned != 0:
        func_name = _tb_strdup(func_name)
        filename = _tb_strdup(filename)
        source_line = _tb_strdup(source_line)
    pcc_py_gc_minor_graph_unlock()
    rc: int = _tb_new_entry_from(slots, func_name, filename, source_line, line, carets, code)
    if owned != 0:
        free(func_name)
        free(filename)
        if ptr_is_null(source_line) == 0:
            free(source_line)
    return rc


def _describes(descriptor, func_name, filename) -> int:
    """Whether a record's names are those of the compiled definition
    ``descriptor``. Only the evaluator knows the namespaces of its own."""
    if (ptr_is_null(descriptor) != 0 or ptr_is_null(func_name) != 0 or ptr_is_null(filename) != 0
            or ptr_eq(descriptor, global_addr("pcc_source_frame_code")) != 0
            or load_i64(descriptor, _FRAME_DESC_IS_MODULE) == 2):
        return 0
    if strcmp(load_ptr(descriptor, _FRAME_DESC_NAME), func_name) != 0:
        return 0
    return 1 if strcmp(load_ptr(descriptor, _FRAME_DESC_FILENAME), filename) == 0 else 0


def _tb_new_code(slots, func_name, filename, line: int) -> int:
    """The code object, in _TB_CODE, of a frame that has no definition."""
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if _tb_new_instance(slots, _TB_CODE_CLASS, _TB_CODE) != 0:
        return -1
    store_ptr(value, 0, _tb_cstr_or(filename, cstr("<unknown>")))
    if _tb_set_value(slots, _TB_CODE, cstr("co_filename")) != 0:
        return -1
    store_ptr(value, 0, _tb_cstr_or(func_name, cstr("<module>")))
    if _tb_set_value(slots, _TB_CODE, cstr("co_name")) != 0:
        return -1
    store_ptr(value, 0, _tb_cstr_or(func_name, cstr("<module>")))
    if _tb_set_value(slots, _TB_CODE, cstr("co_qualname")) != 0:
        return -1
    store_ptr(value, 0, py_int_from_i64(line))
    return _tb_set_value(slots, _TB_CODE, cstr("co_firstlineno"))


def _tb_new_entry_from(slots, func_name, filename, source_line, line: int, carets: int, definition) -> int:
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if ptr_is_null(definition) == 0:
        store_ptr(slots, _TB_CODE * C_POINTER_SIZE, py_code_of(definition))
        if ptr_is_null(load_ptr(slots, _TB_CODE * C_POINTER_SIZE)) != 0:
            return -1
    elif _tb_new_code(slots, func_name, filename, line) != 0:
        return -1
    if _tb_new_instance(slots, _TB_FRAME_CLASS, _TB_FRAME) != 0:
        return -1
    if _tb_set_slot(slots, _TB_FRAME, cstr("f_code"), _TB_CODE) != 0:
        return -1
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _TB_CODE * C_POINTER_SIZE))
    store_ptr(value, 0, py_int_from_i64(line))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_lineno")) != 0:
        return -1
    store_ptr(value, 0, py_int_from_i64(-1))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_lasti")) != 0:
        return -1
    if ptr_is_null(definition) == 0:
        if _frame_set_namespaces(slots, definition, 0) != 0:
            return -1
    else:
        # The record has no module: the namespace is the one of the file.
        namespace = py_module_namespace_of_file(filename)
        if ptr_is_null(namespace) == 0:
            py_incref(namespace)
            store_ptr(value, 0, namespace)
        else:
            store_ptr(value, 0, py_dict_new())
        if _tb_set_value(slots, _TB_FRAME, cstr("f_globals")) != 0:
            return -1
        of_module: int = ptr_is_null(func_name)
        if of_module == 0 and strcmp(func_name, cstr("<module>")) == 0:
            of_module = 1
        if of_module != 0 and ptr_is_null(namespace) == 0:
            py_incref(namespace)
            store_ptr(value, 0, namespace)
        else:
            store_ptr(value, 0, py_dict_new())
        if _tb_set_value(slots, _TB_FRAME, cstr("f_locals")) != 0:
            return -1
    pcc_gc_store_root(value, global_load_ptr("py_None"))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_generator")) != 0:
        return -1
    pcc_gc_store_root(value, global_load_ptr("py_None"))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_back")) != 0:
        return -1
    if _tb_new_instance(slots, _TB_CLASS, _TB_ENTRY) != 0:
        return -1
    if _tb_set_slot(slots, _TB_ENTRY, cstr("tb_frame"), _TB_FRAME) != 0:
        return -1
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _TB_FRAME * C_POINTER_SIZE))
    store_ptr(value, 0, py_int_from_i64(line))
    if _tb_set_value(slots, _TB_ENTRY, cstr("tb_lineno")) != 0:
        return -1
    store_ptr(value, 0, py_int_from_i64(-1))
    if _tb_set_value(slots, _TB_ENTRY, cstr("tb_lasti")) != 0:
        return -1
    # The recorded source text, for the traceback module to format the
    # entry without reading its file; None when none was recorded.
    if ptr_is_null(source_line) == 0 and strlen(source_line) > 0:
        store_ptr(value, 0, py_str_new(source_line, strlen(source_line)))
    else:
        pcc_gc_store_root(value, global_load_ptr("py_None"))
    if _tb_set_value(slots, _TB_ENTRY, cstr("_pcc_source")) != 0:
        return -1
    # The caret line printed under it, or None.
    pcc_gc_store_root(value, global_load_ptr("py_None"))
    if carets != 0:
        caret_buf = _tb_buf_new()
        if ptr_is_null(caret_buf) != 0:
            return _tb_error(cstr("traceback caret text out of memory"))
        _tb_append_carets(caret_buf, carets)
        text = py_str_new(load_ptr(caret_buf, 0), load_i64(caret_buf, 8))
        _tb_buf_free(caret_buf)
        if ptr_is_null(text) != 0:
            return -1
        py_cleanup_one_root_preserving_exception(value)
        store_ptr(value, 0, text)
    if _tb_set_value(slots, _TB_ENTRY, cstr("_pcc_carets")) != 0:
        return -1
    return _tb_set_slot(slots, _TB_ENTRY, cstr("tb_next"), _TB_CHAIN)


def _tb_finish(slots, borrowed, success: int):
    index: int = 0
    while index < _TB_SLOT_COUNT:
        if index != _TB_CHAIN or success == 0:
            py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    result = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


def _tb_read_links(state) -> None:
    """Give the frames of the evaluator in the records of ``state`` their
    texts and lines."""
    if _is_link(pcc_gc_load_ptr(state, ptr_add(state, 80))) == 0:
        return
    saved_exc = py_current_exception()
    if ptr_is_null(saved_exc) == 0:
        py_incref(saved_exc)
        py_tls_exc_set(null())
    chain = py_exc_traceback_object(state)
    if ptr_is_null(chain) != 0:
        py_clear_exception()
    else:
        py_decref(chain)
    if ptr_is_null(saved_exc) == 0:
        py_tls_exc_set(saved_exc)
        py_decref(saved_exc)


def _is_link(head) -> int:
    if ptr_is_null(head) != 0:
        return 0
    return _type_of(head) == PY_TYPE_TUPLE


def _tb_link_text(slots, index: int):
    """A malloc'd copy of item ``index``, a str, of the tuple in _TB_CODE."""
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    store_ptr(value, 0, py_tuple_get(load_ptr(slots, _TB_CODE * C_POINTER_SIZE), index))
    text = _tb_strdup(py_str_utf8(load_ptr(value, 0)))
    py_cleanup_one_root_preserving_exception(value)
    return text


def _tb_resolve_link(slots, place: int, record_index: int) -> int:
    """Put a traceback object for the link at ``place`` of the list in
    _TB_FRAME_CLASS on top of _TB_CHAIN, and give its record what it shows."""
    code = ptr_add(slots, _TB_CODE * C_POINTER_SIZE)
    frame = ptr_add(slots, _TB_FRAME * C_POINTER_SIZE)
    entry = ptr_add(slots, _TB_ENTRY * C_POINTER_SIZE)
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    chain = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    store_ptr(code, 0, py_list_get(load_ptr(slots, _TB_FRAME_CLASS * C_POINTER_SIZE), place))
    store_ptr(frame, 0, py_tuple_get(load_ptr(code, 0), 0))
    at = py_tuple_get(load_ptr(code, 0), 1)  # an immediate int
    py_cleanup_one_root_preserving_exception(code)
    store_ptr(entry, 0, py_obj_getattr(load_ptr(frame, 0), cstr("traced")))
    if ptr_is_null(load_ptr(entry, 0)) != 0:
        return -1
    store_ptr(value, 0, py_tuple_new(1))
    if ptr_is_null(load_ptr(value, 0)) != 0:
        return -1
    py_tuple_set_item(load_ptr(value, 0), 0, at)
    store_ptr(code, 0, py_obj_call(load_ptr(entry, 0), load_ptr(value, 0), null()))
    py_cleanup_one_root_preserving_exception(entry)
    py_cleanup_one_root_preserving_exception(value)
    py_cleanup_one_root_preserving_exception(frame)
    if ptr_is_null(load_ptr(code, 0)) != 0:
        return -1
    # It gave (frame object, line, name, file name).
    store_ptr(frame, 0, py_tuple_get(load_ptr(code, 0), 0))
    line: int = py_int_value_i64(py_tuple_get(load_ptr(code, 0), 1))
    if _tb_new_frame_entry(slots, line, 2 * py_int_value_i64(at)) != 0:
        return -1
    py_cleanup_one_root_preserving_exception(frame)
    name = _tb_link_text(slots, 2)
    filename = _tb_link_text(slots, 3)
    py_cleanup_one_root_preserving_exception(code)
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    kept: int = 0
    if record_index < load_i32(state, 56):
        record = ptr_add(load_ptr(state, 48), record_index * _FRAME_RECORD_SIZE)
        if (load_i32(record, 28) & _RECORD_IS_LINK) != 0:
            store_ptr(record, 0, name)
            store_ptr(record, 8, filename)
            store_i32(record, 24, line)
            store_i32(record, 28, _RECORD_OWNS_TEXTS | _RECORD_IN_CHAIN)
            kept = 1
    pcc_py_gc_minor_graph_unlock()
    if kept == 0:
        free(name)
        free(filename)
    py_cleanup_one_root_preserving_exception(chain)
    if pcc_gc_root_move(chain, entry) != 0:
        return _tb_error(cstr("traceback chain owner transfer failed"))
    return 0


def _tb_resolve_links(slots) -> int:
    """Replace the links at the head of the exception's chain by traceback
    objects. -1 with an error set."""
    links = ptr_add(slots, _TB_FRAME_CLASS * C_POINTER_SIZE)
    chain = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    in_chain: int = 0
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    pending: int = 0
    if ptr_is_null(state) == 0:
        head = pcc_gc_load_ptr(state, ptr_add(state, 80))
        pending = _is_link(head)
        if pending != 0:
            pcc_gc_store_root(chain, head)
            records = load_ptr(state, 48)
            while in_chain < load_i32(state, 56) and (
                    load_i32(ptr_add(records, in_chain * _FRAME_RECORD_SIZE), 28) & _RECORD_IN_CHAIN) != 0:
                in_chain = in_chain + 1
    pcc_py_gc_minor_graph_unlock()
    if pending == 0:
        return 0
    if _tb_cache_class(global_addr("py_traceback_class_cache"), global_addr("pcc_traceback_cache_registered"),
                       cstr("traceback"), ptr_add(slots, _TB_CLASS * C_POINTER_SIZE),
                       ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)) != 0:
        return -1
    store_ptr(links, 0, py_list_new(8))
    count: int = 0
    while _is_link(load_ptr(chain, 0)) != 0:
        py_list_append(load_ptr(links, 0), load_ptr(chain, 0))
        count = count + 1
        if py_list_len(load_ptr(links, 0)) != count:
            return _tb_error(cstr("traceback out of memory"))
        rest = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
        store_ptr(rest, 0, py_tuple_get(load_ptr(chain, 0), 2))
        py_cleanup_one_root_preserving_exception(chain)
        if pcc_gc_root_move(chain, rest) != 0:
            return _tb_error(cstr("traceback chain owner transfer failed"))
    index: int = count - 1
    while index >= 0:
        if _tb_resolve_link(slots, index, in_chain - 1 - index) != 0:
            return -1
        index = index - 1
    head = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    store_ptr(head, 0, py_list_get(load_ptr(links, 0), 0))
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    # A finalizer may have changed the traceback meanwhile.
    if ptr_eq(pcc_gc_load_ptr(state, ptr_add(state, 80)), load_ptr(head, 0)) != 0:
        pcc_gc_store_ptr(state, ptr_add(state, 80), load_ptr(chain, 0))
    py_cleanup_one_root_preserving_exception(head)
    py_cleanup_one_root_preserving_exception(links)
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _TB_CLASS * C_POINTER_SIZE))
    py_cleanup_one_root_preserving_exception(chain)
    return 0


@c_abi_export("py_exc_traceback_object")
def py_exc_traceback_object(exc):
    """NEW reference to the traceback chain, starting at the outermost
    recorded frame.

    The chain is cached in the exception's tb_head (offset 80), so reading
    ``__traceback__`` twice gives the same object. A read builds entries
    only for the records appended since the chain was built (flag bit 1
    clear), each on top of the cached head, as CPython prepends a frame's
    entry while the exception unwinds through it.

    Register the incoming borrowed argument before the first call; all managed
    construction state thereafter lives in collector-rewritten owning slots.
    """
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, exc)
    pcc_gc_frame_enter(global_addr("pcc_traceback_borrowed_map"), borrowed)
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    if pcc_gc_root_copy_borrowed(slots, borrowed) < 0:
        _tb_error(cstr("exception owner acquisition failed"))
        return _tb_finish(slots, borrowed, 0)
    if _tb_resolve_links(slots) != 0:
        return _tb_finish(slots, borrowed, 0)
    chain = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    # A user exception instance's frame records are in its state object,
    # which the rooted instance keeps alive.
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    n_frames: int = 0
    first: int = 0
    head = null()
    if ptr_is_null(state) == 0:
        records = load_ptr(state, 48)
        if ptr_is_null(records) == 0:
            n_frames = load_i32(state, 56)
            while first < n_frames and (load_i32(ptr_add(records, first * _FRAME_RECORD_SIZE), 28) & 2) != 0:
                first = first + 1
        head = pcc_gc_load_ptr(state, ptr_add(state, 80))
    if first == 0 or ptr_is_null(head) != 0:
        first = 0
        head = global_load_ptr("py_None")
    pcc_gc_store_root(chain, head)
    pcc_py_gc_minor_graph_unlock()
    if first >= n_frames:
        return _tb_finish(slots, borrowed, 1)
    candidate = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if _tb_cache_class(global_addr("py_traceback_class_cache"), global_addr("pcc_traceback_cache_registered"), cstr("traceback"), ptr_add(slots, _TB_CLASS * C_POINTER_SIZE), candidate) != 0:
        return _tb_finish(slots, borrowed, 0)
    if _tb_cache_class(global_addr("py_frame_class_cache"), global_addr("pcc_frame_cache_registered"), cstr("frame"), ptr_add(slots, _TB_FRAME_CLASS * C_POINTER_SIZE), candidate) != 0:
        return _tb_finish(slots, borrowed, 0)
    code_class = py_code_class()
    if ptr_is_null(code_class) != 0:
        return _tb_finish(slots, borrowed, 0)
    pcc_gc_store_root(ptr_add(slots, _TB_CODE_CLASS * C_POINTER_SIZE), code_class)
    index: int = first
    while index < n_frames:
        if _tb_new_entry(slots, index) != 0:
            return _tb_finish(slots, borrowed, 0)
        py_cleanup_one_root_preserving_exception(chain)
        if pcc_gc_root_move(chain, ptr_add(slots, _TB_ENTRY * C_POINTER_SIZE)) != 0:
            _tb_error(cstr("traceback chain owner transfer failed"))
            return _tb_finish(slots, borrowed, 0)
        index = index + 1
    # Cache the chain unless a finalizer replaced or cleared the records
    # while the entries were built.
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    publish: int = 0
    if ptr_is_null(state) == 0:
        records = load_ptr(state, 48)
        if ptr_is_null(records) == 0 and load_i32(state, 56) >= n_frames:
            publish = 1
            if first > 0 and ptr_eq(pcc_gc_load_ptr(state, ptr_add(state, 80)), head) == 0:
                publish = 0
            index = first
            while publish != 0 and index < n_frames:
                record = ptr_add(records, index * _FRAME_RECORD_SIZE)
                store_i32(record, 28, load_i32(record, 28) | 2)
                index = index + 1
    pcc_py_gc_minor_graph_unlock()
    if publish != 0:
        # Releasing the old head can run finalizers: no lock is held.
        pcc_gc_store_ptr(state, ptr_add(state, 80), pcc_gc_load_ptr(null(), chain))
    return _tb_finish(slots, borrowed, 1)


@c_abi_export("py_exc_clear_traceback")
def py_exc_clear_traceback(state) -> None:
    """``exc.__traceback__ = None`` on the exception state ``state``: no
    frame records and no cached chain."""
    pcc_py_gc_minor_graph_lock()
    records = load_ptr(state, 48)
    n_frames: int = load_i32(state, 56)
    store_i32(state, 56, 0)
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(records) == 0:
        index: int = 0
        while index < n_frames:
            _tb_free_owned(ptr_add(records, index * _FRAME_RECORD_SIZE))
            index = index + 1
    pcc_gc_store_ptr(state, ptr_add(state, 80), null())


define_global_i32("pcc_traceback_assign_map", 5)
_TBA_EXCEPTION = 0
_TBA_TRACEBACK = 1
_TBA_CURSOR = 2
_TBA_VALUE = 3
_TBA_INNER = 4


def _tba_getattr(slots, source: int, name, destination: int) -> int:
    """Store the NEW attribute ``name`` of slot ``source`` into the empty
    slot ``destination``; -1 with the error set when it fails."""
    store_ptr(slots, destination * C_POINTER_SIZE,
              py_obj_getattr(load_ptr(slots, source * C_POINTER_SIZE), name))
    if ptr_is_null(load_ptr(slots, destination * C_POINTER_SIZE)) != 0:
        return -1
    return 0


def _tba_step(slots, source: int, name, destination: int) -> int:
    """Replace slot ``destination`` by attribute ``name`` of slot ``source``."""
    store_ptr(slots, _TBA_VALUE * C_POINTER_SIZE,
              py_obj_getattr(load_ptr(slots, source * C_POINTER_SIZE), name))
    if ptr_is_null(load_ptr(slots, _TBA_VALUE * C_POINTER_SIZE)) != 0:
        return -1
    py_cleanup_one_root_preserving_exception(ptr_add(slots, destination * C_POINTER_SIZE))
    if pcc_gc_root_move(ptr_add(slots, destination * C_POINTER_SIZE), ptr_add(slots, _TBA_VALUE * C_POINTER_SIZE)) != 0:
        return _tb_error(cstr("traceback assignment owner transfer failed"))
    return 0


def _tba_text(slots, source: int, name, fallback):
    """A malloc'd copy of the str attribute ``name`` of slot ``source``,
    ``fallback`` when it is missing or not a str (NULL fallback: NULL)."""
    store_ptr(slots, _TBA_VALUE * C_POINTER_SIZE,
              py_obj_getattr(load_ptr(slots, source * C_POINTER_SIZE), name))
    value = load_ptr(slots, _TBA_VALUE * C_POINTER_SIZE)
    out = null()
    if ptr_is_null(value) != 0:
        py_clear_exception()
    elif _type_of(value) == PY_TYPE_STR:
        out = _tb_strdup(py_str_utf8(value))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _TBA_VALUE * C_POINTER_SIZE))
    if ptr_is_null(out) != 0 and ptr_is_null(fallback) == 0:
        out = _tb_strdup(fallback)
    return out


def _tba_carets(slots, source: int) -> int:
    """The packed caret line of the str attribute ``_pcc_carets`` of slot
    ``source``: 0 when it is missing, not a str, or not spaces then runs
    of ``~``, ``^`` and ``~``."""
    store_ptr(slots, _TBA_VALUE * C_POINTER_SIZE,
              py_obj_getattr(load_ptr(slots, source * C_POINTER_SIZE), cstr("_pcc_carets")))
    value = load_ptr(slots, _TBA_VALUE * C_POINTER_SIZE)
    packed: int = 0
    if ptr_is_null(value) != 0:
        py_clear_exception()
    elif _type_of(value) == PY_TYPE_STR:
        packed = _tb_pack_carets(py_str_utf8(value))
    py_cleanup_one_root_preserving_exception(ptr_add(slots, _TBA_VALUE * C_POINTER_SIZE))
    return packed


def _tb_pack_carets(text) -> int:
    n: int = strlen(text)
    index: int = 0
    counts = stack_alloc(32)
    memset(counts, 0, 32)
    run: int = 0
    ch: int = 0
    want: int = 0
    count: int = 0
    while index < n:
        ch = load_i8(text, index) & 0xFF
        want = 32
        if run == 1 or run == 3:
            want = 126
        elif run == 2:
            want = 94
        while ch != want and run < 4:
            run = run + 1
            if run == 1 or run == 3:
                want = 126
            elif run == 2:
                want = 94
        if run >= 4:
            return 0
        count = load_i64(counts, run * 8) + 1
        if count > 0xFFFF:
            return 0
        store_i64(counts, run * 8, count)
        index = index + 1
    return (load_i64(counts, 0) | (load_i64(counts, 8) << 16)
            | (load_i64(counts, 16) << 32) | (load_i64(counts, 24) << 48))


def _tba_finish(slots, records, count: int, rc: int) -> int:
    if ptr_is_null(records) == 0:
        index: int = 0
        while index < count:
            _tb_free_owned(ptr_add(records, index * _FRAME_RECORD_SIZE))
            index = index + 1
        free(records)
    index = 0
    while index < 5:
        py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    pcc_gc_frame_leave(slots)
    return rc


@c_abi_export("py_exc_set_traceback")
def py_exc_set_traceback(state, tb) -> int:
    """``exc.__traceback__ = tb`` for a traceback object ``tb`` on the
    exception state ``state``: 0, or -1 with an error set.

    The frame records are rebuilt from ``tb``'s chain, innermost first, as
    records the exception owns (flag bit 0): each entry's code name and
    file, line and recorded source text. ``tb`` becomes the cached chain
    (flag bit 1 on every record), so ``__traceback__`` reads back ``tb``
    and frames recorded later are prepended to it."""
    slots = stack_alloc(5 * C_POINTER_SIZE)
    memset(slots, 0, 5 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_assign_map"), slots)
    py_incref(state)
    store_ptr(slots, _TBA_EXCEPTION * C_POINTER_SIZE, state)
    py_incref(tb)
    store_ptr(slots, _TBA_TRACEBACK * C_POINTER_SIZE, tb)
    none = global_load_ptr("py_None")
    count: int = 0
    pcc_gc_store_root(ptr_add(slots, _TBA_CURSOR * C_POINTER_SIZE), tb)
    while ptr_eq(load_ptr(slots, _TBA_CURSOR * C_POINTER_SIZE), none) == 0:
        if count >= 1048576:
            _tb_error(cstr("traceback chain too long"))
            return _tba_finish(slots, null(), 0, -1)
        count = count + 1
        if _tba_step(slots, _TBA_CURSOR, cstr("tb_next"), _TBA_CURSOR) != 0:
            return _tba_finish(slots, null(), 0, -1)
    records = malloc(count * _FRAME_RECORD_SIZE)
    if ptr_is_null(records) != 0:
        _tb_error(cstr("traceback assignment out of memory"))
        return _tba_finish(slots, null(), 0, -1)
    memset(records, 0, count * _FRAME_RECORD_SIZE)
    pcc_gc_store_root(ptr_add(slots, _TBA_CURSOR * C_POINTER_SIZE), tb)
    index: int = 0
    while index < count:
        # The head is the outermost frame: it becomes the last record.
        record = ptr_add(records, (count - 1 - index) * _FRAME_RECORD_SIZE)
        store_i32(record, 28, 3)
        line: int = 0
        if _tba_getattr(slots, _TBA_CURSOR, cstr("tb_lineno"), _TBA_INNER) != 0:
            return _tba_finish(slots, records, count, -1)
        if is_tagged_int(load_ptr(slots, _TBA_INNER * C_POINTER_SIZE)) != 0:
            line = py_int_value_i64(load_ptr(slots, _TBA_INNER * C_POINTER_SIZE))
        py_cleanup_one_root_preserving_exception(ptr_add(slots, _TBA_INNER * C_POINTER_SIZE))
        store_i32(record, 24, line)
        store_ptr(record, 16, _tba_text(slots, _TBA_CURSOR, cstr("_pcc_source"), null()))
        store_i64(record, 32, _tba_carets(slots, _TBA_CURSOR))
        if _tba_getattr(slots, _TBA_CURSOR, cstr("tb_frame"), _TBA_INNER) != 0:
            return _tba_finish(slots, records, count, -1)
        if _tba_step(slots, _TBA_INNER, cstr("f_code"), _TBA_INNER) != 0:
            return _tba_finish(slots, records, count, -1)
        store_ptr(record, 0, _tba_text(slots, _TBA_INNER, cstr("co_name"), cstr("<module>")))
        store_ptr(record, 8, _tba_text(slots, _TBA_INNER, cstr("co_filename"), cstr("<unknown>")))
        py_cleanup_one_root_preserving_exception(ptr_add(slots, _TBA_INNER * C_POINTER_SIZE))
        if ptr_is_null(load_ptr(record, 0)) != 0 or ptr_is_null(load_ptr(record, 8)) != 0:
            _tb_error(cstr("traceback assignment out of memory"))
            return _tba_finish(slots, records, count, -1)
        if _tba_step(slots, _TBA_CURSOR, cstr("tb_next"), _TBA_CURSOR) != 0:
            return _tba_finish(slots, records, count, -1)
        index = index + 1
    state = load_ptr(slots, _TBA_EXCEPTION * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    old = load_ptr(state, 48)
    old_count: int = load_i32(state, 56)
    store_ptr(state, 48, records)
    store_i32(state, 56, count)
    store_i32(state, 60, count)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr(state, ptr_add(state, 80), load_ptr(slots, _TBA_TRACEBACK * C_POINTER_SIZE))
    return _tba_finish(slots, old, old_count, 0)


def _tb_attribute_text(slots, object_index: int, name):
    """A malloc'd copy of a str attribute; NULL with an error set."""
    value = py_obj_getattr(load_ptr(slots, object_index * C_POINTER_SIZE), name)
    if ptr_is_null(value) != 0:
        return null()
    text = null()
    if is_tagged_int(value) == 0 and _type_of(value) == PY_TYPE_STR:
        text = _tb_strdup(py_str_utf8(value))
    py_decref(value)
    if ptr_is_null(text) != 0:
        _tb_error(cstr("a code object needs names of type str"))
    return text


def _tb_publish_entry(slots, line: int) -> int:
    """Make _TB_ENTRY, whose tb_next is the chain in _TB_CHAIN, the head of
    the exception's traceback, with a record that owns its texts."""
    entry = load_ptr(slots, _TB_ENTRY * C_POINTER_SIZE)
    code = ptr_add(slots, _TB_CODE * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(code, 0)) != 0:
        store_ptr(code, 0, py_obj_getattr(load_ptr(slots, _TB_FRAME * C_POINTER_SIZE), cstr("f_code")))
        if ptr_is_null(load_ptr(code, 0)) != 0:
            return -1
    name = _tb_attribute_text(slots, _TB_CODE, cstr("co_name"))
    if ptr_is_null(name) != 0:
        return -1
    filename = _tb_attribute_text(slots, _TB_CODE, cstr("co_filename"))
    if ptr_is_null(filename) != 0:
        free(name)
        return -1
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    current: int = 0
    if _tb_reserve_record(state) != 0:
        # The chain is whole unless a finalizer changed the traceback.
        n_frames: int = load_i32(state, 56)
        head = pcc_gc_load_ptr(state, ptr_add(state, 80))
        record = ptr_add(load_ptr(state, 48), n_frames * _FRAME_RECORD_SIZE)
        if n_frames == 0:
            current = ptr_is_null(head)
        elif (load_i32(ptr_add(load_ptr(state, 48), (n_frames - 1) * _FRAME_RECORD_SIZE), 28) & 2) != 0:
            current = ptr_eq(head, load_ptr(slots, _TB_CHAIN * C_POINTER_SIZE))
        if current != 0:
            store_ptr(record, 0, name)
            store_ptr(record, 8, filename)
            store_ptr(record, 16, null())
            store_i32(record, 24, line)
            store_i32(record, 28, 3)
            store_i64(record, 32, 0)
            store_ptr(record, 40, null())
            store_i32(state, 56, n_frames + 1)
    pcc_py_gc_minor_graph_unlock()
    if current == 0:
        free(name)
        free(filename)
        return py_exc_set_traceback(state, entry)
    pcc_gc_store_ptr(state, ptr_add(state, 80), entry)
    return 0


def _tb_prepend_frame_body(slots, borrowed) -> int:
    """Prepend a borrowed Python frame, keeping the exact prior traceback."""
    # PyErr_SetRaisedException also accepts a freshly constructed exception
    # subclass. Such an instance need not have been raised by Python yet.
    if py_exc_state_ensure_slot(slots) != 0:
        return _tb_error(cstr("PyTraceBack_Here requires a raised exception"))
    frame = ptr_add(slots, _TB_FRAME * C_POINTER_SIZE)
    if pcc_gc_root_copy_borrowed(frame, borrowed) < 0:
        return _tb_error(cstr("frame owner acquisition failed"))
    obj = pcc_gc_load_ptr(null(), frame)
    cls = int_to_ptr(atomic_load_i64(global_addr("py_frame_class_cache"), 0, "acquire"))
    if _instance_like(obj) == 0 or ptr_is_null(cls) != 0 or py_isinstance(obj, cls) == 0:
        py_raise_owned(py_exc_new(3, cstr("PyTraceBack_Here requires a frame")))
        return -1
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if _tb_cache_class(global_addr("py_traceback_class_cache"), global_addr("pcc_traceback_cache_registered"),
                       cstr("traceback"), ptr_add(slots, _TB_CLASS * C_POINTER_SIZE), value) != 0:
        return -1
    chain = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    store_ptr(chain, 0, py_exc_traceback_object(pcc_gc_load_ptr(null(), slots)))
    if ptr_is_null(load_ptr(chain, 0)) != 0 or py_err_occurred() != 0:
        return -1
    store_ptr(value, 0, py_obj_getattr(load_ptr(frame, 0), cstr("f_lineno")))
    if ptr_is_null(load_ptr(value, 0)) != 0:
        py_clear_exception()
        # Active native frames have no bytecode instruction pointer. Their
        # code descriptor supplies the first known source location.
        code = ptr_add(slots, _TB_CODE * C_POINTER_SIZE)
        store_ptr(code, 0, py_obj_getattr(load_ptr(frame, 0), cstr("f_code")))
        if ptr_is_null(load_ptr(code, 0)) != 0:
            return -1
        store_ptr(value, 0, py_obj_getattr(load_ptr(code, 0), cstr("co_firstlineno")))
    line: int = 0
    if is_tagged_int(load_ptr(value, 0)) != 0:
        line = py_int_value_i64(load_ptr(value, 0))
    py_cleanup_one_root_preserving_exception(value)
    store_ptr(value, 0, py_obj_getattr(load_ptr(frame, 0), cstr("f_lasti")))
    lasti: int = -1
    if ptr_is_null(load_ptr(value, 0)) != 0:
        py_clear_exception()
    elif is_tagged_int(load_ptr(value, 0)) != 0:
        lasti = py_int_value_i64(load_ptr(value, 0))
    py_cleanup_one_root_preserving_exception(value)
    if _tb_new_frame_entry(slots, line, lasti) != 0:
        return -1
    return _tb_publish_entry(slots, line)


def _tb_new_frame_entry(slots, line: int, lasti: int) -> int:
    """A traceback object in _TB_ENTRY for the frame in _TB_FRAME whose
    tb_next is _TB_CHAIN."""
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if _tb_new_instance(slots, _TB_CLASS, _TB_ENTRY) != 0:
        return -1
    if _tb_set_slot(slots, _TB_ENTRY, cstr("tb_frame"), _TB_FRAME) != 0:
        return -1
    store_ptr(value, 0, py_int_from_i64(line))
    if _tb_set_value(slots, _TB_ENTRY, cstr("tb_lineno")) != 0:
        return -1
    store_ptr(value, 0, py_int_from_i64(lasti))
    if _tb_set_value(slots, _TB_ENTRY, cstr("tb_lasti")) != 0:
        return -1
    pcc_gc_store_root(value, global_load_ptr("py_None"))
    if _tb_set_value(slots, _TB_ENTRY, cstr("_pcc_source")) != 0:
        return -1
    pcc_gc_store_root(value, global_load_ptr("py_None"))
    if _tb_set_value(slots, _TB_ENTRY, cstr("_pcc_carets")) != 0:
        return -1
    return _tb_set_slot(slots, _TB_ENTRY, cstr("tb_next"), _TB_CHAIN)


def _tb_add_link(slots, place: int) -> int:
    """Put a link for the evaluator's frame in _TB_FRAME at the head of the
    exception's traceback."""
    if py_exc_state_ensure_slot(slots) != 0:
        return _tb_error(cstr("a traceback requires a raised exception"))
    chain = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    whole: int = 0
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    n_frames: int = load_i32(state, 56)
    head = pcc_gc_load_ptr(state, ptr_add(state, 80))
    if n_frames == 0:
        whole = 1
        head = global_load_ptr("py_None")
    elif ptr_is_null(head) == 0:
        last = ptr_add(load_ptr(state, 48), (n_frames - 1) * _FRAME_RECORD_SIZE)
        whole = load_i32(last, 28) & _RECORD_IN_CHAIN
    if whole != 0:
        pcc_gc_store_root(chain, head)
    pcc_py_gc_minor_graph_unlock()
    if whole == 0:
        # Frames of compiled code came since: they get their objects first.
        store_ptr(chain, 0, py_exc_traceback_object(state))
        if ptr_is_null(load_ptr(chain, 0)) != 0:
            return -1
    link = ptr_add(slots, _TB_ENTRY * C_POINTER_SIZE)
    store_ptr(link, 0, py_tuple_new(3))
    if ptr_is_null(load_ptr(link, 0)) != 0:
        return -1
    py_tuple_set_item(load_ptr(link, 0), 0, load_ptr(slots, _TB_FRAME * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(link, 0), 1, py_int_from_i64(place))
    py_tuple_set_item(load_ptr(link, 0), 2, load_ptr(chain, 0))
    pcc_py_gc_minor_graph_lock()
    state = py_exc_state(pcc_gc_load_ptr(null(), slots))
    kept: int = _tb_reserve_record(state)
    if kept != 0:
        n_frames = load_i32(state, 56)
        record = ptr_add(load_ptr(state, 48), n_frames * _FRAME_RECORD_SIZE)
        memset(record, 0, _FRAME_RECORD_SIZE)
        store_i32(record, 28, _RECORD_IN_CHAIN | _RECORD_IS_LINK)
        store_i32(state, 56, n_frames + 1)
    pcc_py_gc_minor_graph_unlock()
    if kept != 0:
        pcc_gc_store_ptr(state, ptr_add(state, 80), load_ptr(link, 0))
    return 0


@c_abi_export("py_exc_trace_source")
def py_exc_trace_source(exc, frame, place: int) -> int:
    """Put the evaluator's ``frame`` at the head of the traceback of ``exc``,
    which was raised at instruction ``place`` or arrives there. The objects
    that show it are made when somebody reads the traceback: most errors are
    caught without that. -1 with an error set."""
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    pcc_gc_store_root(slots, exc)
    pcc_gc_store_root(ptr_add(slots, _TB_FRAME * C_POINTER_SIZE), frame)
    rc: int = _tb_add_link(slots, place)
    index: int = 0
    while index < _TB_SLOT_COUNT:
        py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    pcc_gc_frame_leave(slots)
    return rc


@c_abi_export("py_exc_prepend_frame")
def py_exc_prepend_frame(frame) -> int:
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, frame)
    pcc_gc_frame_enter(global_addr("pcc_traceback_borrowed_map"), borrowed)
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    # Swap the raised owner only. The caller's handled exception remains
    # visible during callbacks, and success must not chain it to the error.
    py_tls_exc_swap_slot(slots)
    rc: int = _tb_prepend_frame_body(slots, borrowed)
    if rc == 0 and py_err_occurred() == 0:
        py_tls_exc_swap_slot(slots)
    else:
        rc = _tb_error(cstr("could not prepend frame"))
        # The supplied frame already has a class. This unused slot owns
        # the new failure while it is chained to the original exception.
        failure = ptr_add(slots, _TB_FRAME_CLASS * C_POINTER_SIZE)
        py_tls_exc_swap_slot(failure)
        py_exc_set_implicit_context_slots(failure, slots)
        py_tls_exc_swap_slot(failure)
    index: int = 0
    while index < _TB_SLOT_COUNT:
        py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return rc


# Active frame records (py_recursion_runtime): word 0 the line being executed,
# word 1 the previous record, word 2 the descriptor (py_code_object).
_FRAME_RECORD_LINE = 0
_FRAME_RECORD_BACK = 8
_FRAME_RECORD_DESC = 16
_FRAME_RECORD_STATE = 24  # of a frame of the evaluator
_FRAME_RECORD_GENERATOR = 24  # of a generator's or coroutine's body, or NULL
_FRAME_DESC_MODULE = 0
_FRAME_DESC_NAME = 8
_FRAME_DESC_FILENAME = 24
_FRAME_DESC_FIRSTLINENO = 32
_FRAME_DESC_IS_MODULE = 40
_FRAME_DESC_PUBLIC_MODULE = 48
_FRAME_DESC_FLAGS = 56
_CO_ANY_GENERATOR = 0x2A0  # CO_GENERATOR, CO_COROUTINE, CO_ASYNC_GENERATOR


def _frame_set_namespace(slots, name, namespace) -> int:
    """Set a frame attribute to the borrowed module namespace."""
    py_incref(namespace)
    store_ptr(ptr_add(slots, _TB_VALUE * C_POINTER_SIZE), 0, namespace)
    return _tb_set_value(slots, _TB_FRAME, name)


def _frame_set_namespaces(slots, desc, suspended: int) -> int:
    """Give the frame in _TB_FRAME the f_globals and f_locals of ``desc``.

    Its globals are its module's live namespace; a module body's locals are
    that same namespace. A compiled function keeps no locals mapping, so its
    f_locals is a new empty dict; the frame of a ``suspended`` one has none,
    as its variables exist."""
    namespace = py_module_attrs_dict(load_ptr(desc, _FRAME_DESC_MODULE), 1)
    if ptr_is_null(namespace):
        return _tb_error(cstr("frame module namespace unavailable"))
    if _frame_set_namespace(slots, cstr("f_globals"), namespace) != 0:
        return -1
    if load_i64(desc, _FRAME_DESC_IS_MODULE) != 0:
        # The namespace stays owned by the module table across the call.
        return _frame_set_namespace(slots, cstr("f_locals"), namespace)
    if suspended != 0:
        return 0
    store_ptr(ptr_add(slots, _TB_VALUE * C_POINTER_SIZE), 0, py_dict_new())
    return _tb_set_value(slots, _TB_FRAME, cstr("f_locals"))


def _is_source_record(record) -> int:
    return ptr_eq(load_ptr(record, _FRAME_RECORD_DESC), global_addr("pcc_source_frame_code"))


def _source_frame_entry(slots, record) -> int:
    """The evaluator's frame object of ``record``, in _TB_FRAME."""
    store_ptr(slots, _TB_FRAME * C_POINTER_SIZE,
              py_obj_getattr(load_ptr(record, _FRAME_RECORD_STATE), cstr("shown")))
    if ptr_is_null(load_ptr(slots, _TB_FRAME * C_POINTER_SIZE)) != 0:
        return -1
    return 0


def _record_generator(record):
    """Borrowed generator, coroutine or async generator that the activation of
    ``record`` runs for, or NULL."""
    if (load_i64(load_ptr(record, _FRAME_RECORD_DESC), _FRAME_DESC_FLAGS) & _CO_ANY_GENERATOR) == 0:
        return null()
    generator = load_ptr(record, _FRAME_RECORD_GENERATOR)
    if ptr_is_null(generator) != 0:
        return null()  # the call that makes the generator
    return py_gen_shown(generator)


def _frame_new_entry(slots, record, suspended: int) -> int:
    """A frame object for ``record`` in _TB_FRAME whose f_back is _TB_CHAIN.

    f_lineno is the line of the call in progress, which the activation stored
    before it.
    """
    if _is_source_record(record) != 0:
        return _source_frame_entry(slots, record)
    desc = load_ptr(record, _FRAME_RECORD_DESC)
    value = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if _tb_new_instance(slots, _TB_FRAME_CLASS, _TB_FRAME) != 0:
        return -1
    store_ptr(value, 0, py_code_of(desc))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_code")) != 0:
        return -1
    line: int = load_i64(record, _FRAME_RECORD_LINE)
    if line == 0:
        # Nothing the function called so far could run Python code.
        line = load_i64(desc, _FRAME_DESC_FIRSTLINENO)
    store_ptr(value, 0, py_int_from_i64(line))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_lineno")) != 0:
        return -1
    # Compiled code has no bytecode for it to index.
    store_ptr(value, 0, py_int_from_i64(-1))
    if _tb_set_value(slots, _TB_FRAME, cstr("f_lasti")) != 0:
        return -1
    generator = _record_generator(record)
    if ptr_is_null(generator) != 0:
        generator = global_load_ptr("py_None")
    py_incref(generator)
    store_ptr(value, 0, generator)
    if _tb_set_value(slots, _TB_FRAME, cstr("f_generator")) != 0:
        return -1
    if load_i64(desc, _FRAME_DESC_IS_MODULE) == 2:
        # A generator of source that exec() runs. Only the evaluator knows
        # its variables.
        return _tb_set_slot(slots, _TB_FRAME, cstr("f_back"), _TB_CHAIN)
    if _frame_set_namespaces(slots, desc, suspended) != 0:
        return -1
    return _tb_set_slot(slots, _TB_FRAME, cstr("f_back"), _TB_CHAIN)


def _getframe_finish(slots, records, success: int):
    if ptr_is_null(records) == 0:
        free(records)
    index: int = 0
    while index < _TB_SLOT_COUNT:
        if index != _TB_CHAIN or success == 0:
            py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    result = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(result)


def _active_record(depth: int):
    """Borrow the requested activation for the duration of a frame query."""
    record = py_frame_top()
    while depth > 0 and ptr_is_null(record) == 0:
        record = load_ptr(record, _FRAME_RECORD_BACK)
        depth = depth - 1
    return record


@c_abi_export("py_frame_module_name_at")
def py_frame_module_name_at(depth: int):
    """NEW defining module name, or None beyond the outermost activation.

    Renaming a module does not rename functions it already defined. A
    published function can have its own __module__ replaced. Check its
    definition before consulting it, as the global may since have changed.
    """
    record = _active_record(depth)
    if ptr_is_null(record):
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    if _is_source_record(record) != 0:
        return py_obj_getattr(load_ptr(record, _FRAME_RECORD_STATE), cstr("module_name"))
    desc = load_ptr(record, _FRAME_RECORD_DESC)
    if load_i64(desc, _FRAME_DESC_IS_MODULE) == 0:
        function = py_module_attr_get(load_ptr(desc, _FRAME_DESC_MODULE), load_ptr(desc, _FRAME_DESC_NAME))
        if ptr_is_null(function) == 0:
            if ptr_eq(py_func_definition(function), desc) != 0:
                result = py_obj_getattr(function, cstr("__module__"))
                py_decref(function)
                return result
            py_decref(function)
        elif py_err_occurred() != 0:
            return null()
    text = load_ptr(desc, _FRAME_DESC_PUBLIC_MODULE)
    cached = pcc_cached_name_key(text)
    if ptr_is_null(cached):
        return py_str_new(text, strlen(text))
    py_incref(cached)
    return cached


@c_abi_export("py_sys_getframe")
def py_sys_getframe(depth: int):
    """NEW ``sys._getframe(depth)``: the frame ``depth`` activations below
    the calling one, with its f_back chain built eagerly (records live only
    as long as their native frames) down to a frame of the evaluator, which
    finds its own caller. A negative depth is 0, as in CPython; a depth past
    the outermost frame raises ValueError."""
    record = _active_record(depth)
    if ptr_is_null(record):
        py_raise_owned(py_exc_new(2, cstr("call stack is not deep enough")))  # PY_EXC_VALUEERROR
        return null()
    return _frame_chain(record, 0)


@c_abi_export("py_frame_suspended")
def py_frame_suspended(descriptor, line: int, generator):
    """NEW frame object of ``generator``, or a coroutine, that this thread
    does not run, at ``line`` or, for 0, at its first line. It has no f_back. For source
    that exec() runs, ``line`` is one of the evaluator."""
    if load_i64(descriptor, _FRAME_DESC_IS_MODULE) == 2:
        line = 0
    record = stack_alloc(4 * C_POINTER_SIZE)
    store_i64(record, _FRAME_RECORD_LINE, line)
    store_ptr(record, _FRAME_RECORD_BACK, null())
    store_ptr(record, _FRAME_RECORD_DESC, descriptor)
    store_ptr(record, _FRAME_RECORD_GENERATOR, generator)
    return _frame_chain(record, 1)


# Where a coroutine was made: the number of frames and then, innermost first,
# a file name, a line, a function name and whether the two names are copies.
_ORIGIN_ENTRY = 32


def _origin_copy(code, name):
    """A copy of a text attribute of a borrowed code object, or NULL."""
    text = py_obj_getattr(code, name)
    if ptr_is_null(text) != 0:
        return null()
    copy = _tb_strdup(py_str_utf8(text))
    py_decref(text)
    return copy


def _origin_source_entry(entry, record) -> None:
    """The entry of a frame that the evaluator runs. Its code can go before the coroutine."""
    store_i64(entry, 24, 1)
    shown = py_obj_getattr(load_ptr(record, _FRAME_RECORD_STATE), cstr("shown"))
    if ptr_is_null(shown) == 0:
        line = py_obj_getattr(shown, cstr("f_lineno"))
        if ptr_is_null(line) == 0:
            store_i64(entry, 8, py_int_value_i64(line))
            py_decref(line)
        code = py_obj_getattr(shown, cstr("f_code"))
        if ptr_is_null(code) == 0:
            store_ptr(entry, 0, _origin_copy(code, cstr("co_filename")))
            store_ptr(entry, 16, _origin_copy(code, cstr("co_name")))
            py_decref(code)
        py_decref(shown)
    if py_err_occurred() != 0:
        py_clear_exception()


@c_abi_export("py_frame_origin")
def py_frame_origin(descriptor, depth: int):
    """Up to ``depth`` active frames, from the one that calls the coroutine function of
    ``descriptor``, in C memory; NULL for none (genobject.c compute_cr_origin)."""
    record = py_frame_top()
    if ptr_is_null(record) == 0 and ptr_eq(load_ptr(record, _FRAME_RECORD_DESC), descriptor) != 0 and ptr_is_null(
            load_ptr(record, _FRAME_RECORD_GENERATOR)) != 0:
        record = load_ptr(record, _FRAME_RECORD_BACK)  # The call that makes the coroutine.
    count: int = 0
    walk = record
    while count < depth and ptr_is_null(walk) == 0:
        count = count + 1
        walk = load_ptr(walk, _FRAME_RECORD_BACK)
    if count == 0:
        return null()
    origin = calloc(1, 8 + count * _ORIGIN_ENTRY)
    if ptr_is_null(origin) != 0:
        return null()
    store_i64(origin, 0, count)
    index: int = 0
    while index < count:
        entry = ptr_add(origin, 8 + index * _ORIGIN_ENTRY)
        if _is_source_record(record) != 0:
            _origin_source_entry(entry, record)
        else:
            desc = load_ptr(record, _FRAME_RECORD_DESC)
            line: int = load_i64(record, _FRAME_RECORD_LINE)
            store_ptr(entry, 0, load_ptr(desc, _FRAME_DESC_FILENAME))
            store_i64(entry, 8, line if line != 0 else load_i64(desc, _FRAME_DESC_FIRSTLINENO))
            store_ptr(entry, 16, load_ptr(desc, _FRAME_DESC_NAME))
        record = load_ptr(record, _FRAME_RECORD_BACK)
        index = index + 1
    return origin


def _origin_text(text):
    if ptr_is_null(text) != 0:
        text = cstr("?")
    return py_str_new(text, strlen(text))


@c_abi_export("py_frame_origin_tuple")
def py_frame_origin_tuple(origin):
    """NEW tuple of (file name, line, function name) for each frame, or None."""
    if ptr_is_null(origin) != 0:
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    count: int = load_i64(origin, 0)
    result = py_tuple_new(count)
    index: int = 0
    while index < count and ptr_is_null(result) == 0:
        entry = ptr_add(origin, 8 + index * _ORIGIN_ENTRY)
        frame = py_tuple_new(3)
        if ptr_is_null(frame) != 0:
            py_decref(result)
            return null()
        part: int = 0
        while part < 3:
            item = py_int_from_i64(load_i64(entry, 8)) if part == 1 else _origin_text(load_ptr(entry, part * 8))
            if ptr_is_null(item) != 0:
                py_decref(frame)
                py_decref(result)
                return null()
            py_tuple_set_item(frame, part, item)
            py_decref(item)
            part = part + 1
        py_tuple_set_item(result, index, frame)
        py_decref(frame)
        index = index + 1
    return result


@c_abi_export("py_frame_origin_free")
def py_frame_origin_free(origin) -> None:
    if ptr_is_null(origin) != 0:
        return
    index: int = 0
    while index < load_i64(origin, 0):
        entry = ptr_add(origin, 8 + index * _ORIGIN_ENTRY)
        if load_i64(entry, 24) != 0:
            free(load_ptr(entry, 0))
            free(load_ptr(entry, 16))
        index = index + 1
    free(origin)


@c_abi_export("py_frame_running")
def py_frame_running(generator):
    """NEW frame object of a generator or a coroutine's body that this thread
    runs, or NULL without an error for one that another thread runs."""
    record = py_frame_top()
    while ptr_is_null(record) == 0:
        if (_is_source_record(record) == 0
                and (load_i64(load_ptr(record, _FRAME_RECORD_DESC), _FRAME_DESC_FLAGS) & _CO_ANY_GENERATOR) != 0
                and ptr_eq(load_ptr(record, _FRAME_RECORD_GENERATOR), generator) != 0):
            return _frame_chain(record, 0)
        record = load_ptr(record, _FRAME_RECORD_BACK)
    return null()


@c_abi_export("py_source_frame_back")
def py_source_frame_back(record):
    """NEW frame object of what called the evaluator's frame of ``record``,
    or None."""
    below = load_ptr(record, _FRAME_RECORD_BACK)
    if ptr_is_null(below) == 0:
        return _frame_chain(below, 0)
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


@c_abi_export("py_source_frame_below")
def py_source_frame_below(record):
    """NEW evaluator's own frame that called the one of ``record``; None if
    there is none or it is compiled."""
    below = load_ptr(record, _FRAME_RECORD_BACK)
    state = global_load_ptr("py_None")
    if ptr_is_null(below) == 0 and _is_source_record(below) != 0:
        state = load_ptr(below, _FRAME_RECORD_STATE)
    py_incref(state)
    return state


@c_abi_export("py_source_frame_outer")
def py_source_frame_outer(record):
    """NEW evaluator's own frame that is next below ``record``, or below the
    top of this thread for NULL, with any compiled ones between; or None."""
    walk = py_frame_top() if ptr_is_null(record) != 0 else load_ptr(record, _FRAME_RECORD_BACK)
    while ptr_is_null(walk) == 0 and _is_source_record(walk) == 0:
        walk = load_ptr(walk, _FRAME_RECORD_BACK)
    state = global_load_ptr("py_None")
    if ptr_is_null(walk) == 0:
        state = load_ptr(walk, _FRAME_RECORD_STATE)
    py_incref(state)
    return state


@c_abi_export("py_source_frame_active")
def py_source_frame_active():
    """NEW innermost frame of this thread if the evaluator runs it, its own
    object, or None."""
    record = py_frame_top()
    state = global_load_ptr("py_None")
    if ptr_is_null(record) == 0 and _is_source_record(record) != 0:
        state = load_ptr(record, _FRAME_RECORD_STATE)
    py_incref(state)
    return state


def _frame_chain(record, suspended: int):
    """NEW frame object of ``record``, with those of the records below it."""
    count: int = 0
    walk = record
    while ptr_is_null(walk) == 0:
        count = count + 1
        if _is_source_record(walk) != 0:
            break
        walk = load_ptr(walk, _FRAME_RECORD_BACK)
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    records = malloc(count * C_POINTER_SIZE)
    if ptr_is_null(records):
        _tb_error(cstr("frame record list allocation failed"))
        return _getframe_finish(slots, records, 0)
    walk = record
    index: int = 0
    while index < count:
        store_ptr(records, index * C_POINTER_SIZE, walk)
        walk = load_ptr(walk, _FRAME_RECORD_BACK)
        index = index + 1
    pcc_gc_store_root(ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE), global_load_ptr("py_None"))
    candidate = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    if _tb_cache_class(global_addr("py_frame_class_cache"), global_addr("pcc_frame_cache_registered"), cstr("frame"), ptr_add(slots, _TB_FRAME_CLASS * C_POINTER_SIZE), candidate) != 0:
        return _getframe_finish(slots, records, 0)
    # Oldest first, so each frame's f_back is the one built before it.
    index = count - 1
    while index >= 0:
        if _frame_new_entry(slots, load_ptr(records, index * C_POINTER_SIZE), suspended) != 0:
            return _getframe_finish(slots, records, 0)
        py_cleanup_one_root_preserving_exception(ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE))
        if pcc_gc_root_move(ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE), ptr_add(slots, _TB_FRAME * C_POINTER_SIZE)) != 0:
            _tb_error(cstr("frame chain owner transfer failed"))
            return _getframe_finish(slots, records, 0)
        index = index - 1
    return _getframe_finish(slots, records, 1)


def _run_excepthook(exc) -> int:
    """Pass ``exc`` to the function the program assigned to sys.excepthook.

    0 when there is none, as in every program without the sys provider: the
    caller prints the traceback. The exception leaves the thread state first,
    as an attribute read answers nothing while one is pending.
    """
    if ptr_is_null(exc) != 0:
        return 0
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    held = ptr_add(slots, _TB_EXCEPTION * C_POINTER_SIZE)
    module_slot = ptr_add(slots, _TB_CHAIN * C_POINTER_SIZE)
    hook_slot = ptr_add(slots, _TB_CLASS * C_POINTER_SIZE)
    first_slot = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
    args_slot = ptr_add(slots, _TB_ENTRY * C_POINTER_SIZE)
    result_slot = ptr_add(slots, _TB_FRAME * C_POINTER_SIZE)
    py_incref(exc)
    pcc_gc_store_root(held, exc)
    py_clear_exception()
    ran: int = 0
    module = py_sys_modules_import_cached(cstr("sys"))
    if ptr_is_null(module) == 0:
        pcc_gc_store_root(module_slot, module)
        hook = py_obj_getattr(module, cstr("excepthook"))
        if ptr_is_null(hook) == 0:
            pcc_gc_store_root(hook_slot, hook)
            first = py_obj_getattr(module, cstr("__excepthook__"))
            if ptr_is_null(first) == 0:
                pcc_gc_store_root(first_slot, first)
            if ptr_eq(hook, first) == 0:
                ran = 1
    py_clear_exception()
    if ran != 0:
        args = py_tuple_new(3)
        if ptr_is_null(args) == 0:
            pcc_gc_store_root(args_slot, args)
            py_tuple_set_item(args, 0, py_obj_getattr(exc, cstr("__class__")))
            py_incref(exc)
            py_tuple_set_item(args, 1, exc)
            py_tuple_set_item(args, 2, py_obj_getattr(exc, cstr("__traceback__")))
            result = py_obj_call(hook, args, null())
            if ptr_is_null(result) == 0:
                pcc_gc_store_root(result_slot, result)
        if py_err_occurred() != 0:
            _write_error(cstr("Error in sys.excepthook:\n"), 25)
            py_exc_print_unhandled(py_current_exception())
            py_clear_exception()
            _write_error(cstr("\nOriginal exception was:\n"), 25)
            ran = 0
    index: int = 0
    while index < _TB_SLOT_COUNT:
        if index != _TB_EXCEPTION:
            py_cleanup_one_root_preserving_exception(ptr_add(slots, index * C_POINTER_SIZE))
        index = index + 1
    py_cleanup_one_root_preserving_exception(held)
    pcc_gc_frame_leave(slots)
    return ran


def _end_program(status: int) -> None:
    """Leave the process as the end of the main program does: the same calls of
    the imported modules, in the same order (_PROGRAM_END_CALLS)."""
    index: int = 0
    while index < 3:
        owner = cstr("threading")
        name = cstr("_shutdown")
        if index == 1:
            owner = cstr("atexit")
            name = cstr("_run_exitfuncs")
        elif index == 2:
            owner = cstr("_posix_programs")
            name = cstr("_forget_fork_hooks")
        module = py_sys_modules_import_cached(owner)
        if ptr_is_null(module) == 0:
            function = py_obj_getattr(module, name)
            args = py_tuple_new(0)
            if ptr_is_null(function) == 0 and ptr_is_null(args) == 0:
                result = py_obj_call(function, args, null())
                if ptr_is_null(result) == 0:
                    py_decref(result)
            if ptr_is_null(args) == 0:
                py_decref(args)
            if ptr_is_null(function) == 0:
                py_decref(function)
            py_decref(module)
        py_clear_exception()
        index = index + 1
    fflush(null())
    c_exit(status)


def _set_sys_last(exc) -> None:
    """sys.last_exc and the three older names for the exception ``exc``."""
    module = py_sys_modules_import_cached(cstr("sys"))
    if ptr_is_null(module) == 0:
        kind = py_obj_getattr(exc, cstr("__class__"))
        traceback = py_obj_getattr(exc, cstr("__traceback__"))
        py_obj_setattr(module, cstr("last_exc"), exc)
        py_obj_setattr(module, cstr("last_value"), exc)
        if ptr_is_null(kind) == 0:
            py_obj_setattr(module, cstr("last_type"), kind)
            py_decref(kind)
        if ptr_is_null(traceback) == 0:
            py_obj_setattr(module, cstr("last_traceback"), traceback)
            py_decref(traceback)
        py_decref(module)
    py_clear_exception()


@c_abi_export("py_err_print")
def py_err_print(set_sys_last: int) -> None:
    """PyErr_PrintEx: print the pending exception and clear it. SystemExit ends
    the program instead, as an uncaught one does."""
    exc = py_current_exception()
    if ptr_is_null(exc) != 0:
        return
    system_exit = py_exc_builtin_class(53)  # PY_EXC_SYSTEMEXIT
    if ptr_is_null(system_exit) == 0 and py_exc_matches(exc, system_exit) != 0:
        status: int = py_exc_handle_uncaught(exc)
        py_clear_exception()
        _end_program(status)
        return
    slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
    held = ptr_add(slots, _TB_EXCEPTION * C_POINTER_SIZE)
    # The exception leaves the thread state: an attribute read answers nothing
    # while one is pending.
    py_incref(exc)
    pcc_gc_store_root(held, exc)
    py_clear_exception()
    if set_sys_last != 0:
        _set_sys_last(load_ptr(held, 0))
    if _run_excepthook(load_ptr(held, 0)) == 0:
        py_exc_print_unhandled(load_ptr(held, 0))
    py_clear_exception()
    py_cleanup_one_root_preserving_exception(held)
    pcc_gc_frame_leave(slots)


@c_abi_export("py_err_report_ignored")
def py_err_report_ignored(exc, text, object) -> None:
    """Hand an exception that no code can handle to sys.unraisablehook.
    ``text`` says what was going on (a str, or None), ``object`` is what it
    happened in, or None. No exception is pending before or after."""
    module = py_sys_modules_import_cached(cstr("sys"))
    report = null()
    if ptr_is_null(module) == 0:
        report = py_obj_getattr(module, cstr("_report_unraisable"))
        py_decref(module)
    py_clear_exception()
    if ptr_is_null(report) == 0:
        args = py_tuple_new(3)
        result = null()
        if ptr_is_null(args) == 0:
            py_tuple_set_item(args, 0, exc)
            py_tuple_set_item(args, 1, text)
            py_tuple_set_item(args, 2, object)
            result = py_obj_call(report, args, null())
            py_decref(args)
        py_decref(report)
        if ptr_is_null(result) == 0:
            py_decref(result)
            return
        py_clear_exception()
    # A program without the sys provider cannot have set a hook.
    if ptr_eq(text, global_load_ptr("py_None")) == 0:
        _write_raw(py_str_utf8(text))
        _write_error(cstr(":\n"), 2)
    py_exc_print_unhandled(exc)
    py_clear_exception()


@c_abi_export("py_err_report_unraisable")
def py_err_report_unraisable(message, object) -> None:
    """Report and clear the pending exception, if any. ``message`` is a C
    string; the repr of ``object``, unless that is null, follows it."""
    exc = py_current_exception()
    if ptr_is_null(exc) != 0:
        return
    py_incref(exc)
    py_clear_exception()
    text = py_str_new(message, strlen(message))
    if ptr_is_null(object) == 0 and ptr_is_null(text) == 0:
        space = py_str_new(cstr(" "), 1)
        shown = py_obj_repr(object)
        head = text
        text = null()
        if ptr_is_null(shown) == 0 and ptr_is_null(space) == 0:
            part = py_str_concat(head, space)
            if ptr_is_null(part) == 0:
                text = py_str_concat(part, shown)
                py_decref(part)
        py_decref(head)
        if ptr_is_null(space) == 0:
            py_decref(space)
        if ptr_is_null(shown) == 0:
            py_decref(shown)
        py_clear_exception()
    none = global_load_ptr("py_None")
    if ptr_is_null(text) != 0:
        text = none
        py_incref(text)
    py_err_report_ignored(exc, text, none)
    py_decref(text)
    py_decref(exc)


@c_abi_export("py_exc_handle_uncaught")
def py_exc_handle_uncaught(exc) -> int:
    """Exit status for an exception that reached the top of the program.

    As in CPython: ``SystemExit(code)`` exits silently with ``code`` (None is
    0, an int is itself, anything else is printed to stderr and exits 1);
    ``KeyboardInterrupt`` prints its traceback and ends the process with
    SIGINT, which a shell reports as 130; every other exception prints its
    traceback and exits 1.
    """
    system_exit = py_exc_builtin_class(53)  # PY_EXC_SYSTEMEXIT
    if ptr_is_null(exc) == 0 and ptr_is_null(system_exit) == 0:
        if py_exc_matches(exc, system_exit) != 0:
            # An attribute read answers nothing while an exception is
            # pending, so the exception leaves the thread state first, held
            # by a root of this frame.
            slots = stack_alloc(_TB_SLOT_COUNT * C_POINTER_SIZE)
            memset(slots, 0, _TB_SLOT_COUNT * C_POINTER_SIZE)
            pcc_gc_frame_enter(global_addr("pcc_traceback_owned_map"), slots)
            held = ptr_add(slots, _TB_VALUE * C_POINTER_SIZE)
            py_incref(exc)
            pcc_gc_store_root(held, exc)
            py_clear_exception()
            code = py_obj_getattr(exc, cstr("code"))
            py_cleanup_one_root_preserving_exception(held)
            pcc_gc_frame_leave(slots)
            if ptr_is_null(code) != 0:
                py_clear_exception()
                return 0
            if ptr_eq(code, global_load_ptr("py_None")) != 0:
                return 0
            if is_tagged_int(code) or _type_of(code) == PY_TYPE_INT:
                exit_status: int = py_int_value_i64(code)
                py_decref(code)
                return exit_status
            text = py_obj_str(code)
            py_decref(code)
            if ptr_is_null(text) == 0:
                raw = py_str_utf8(text)
                if ptr_is_null(raw) == 0:
                    _write_raw(raw)
                _write_error(cstr("\n"), 1)
                py_decref(text)
            return 1
    keyboard_interrupt = py_exc_builtin_class(54)  # PY_EXC_KEYBOARDINTERRUPT
    # The thread state's reference goes when the hook runs.
    if ptr_is_null(exc) == 0:
        py_incref(exc)
    if _run_excepthook(exc) == 0:
        py_exc_print_unhandled(exc)
    if ptr_is_null(exc) == 0:
        interrupted: int = 0
        if ptr_is_null(keyboard_interrupt) == 0:
            interrupted = py_exc_matches(exc, keyboard_interrupt)
        py_decref(exc)
        if interrupted != 0:
            fflush(null())
            if pcc_signal_set_disposition(2, 0) == 0:
                platform_kill(getpid(), 2)
            return 130
    return 1
