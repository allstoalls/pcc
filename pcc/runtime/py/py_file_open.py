"""``open``'s parameters, ``os.fdopen`` and the descriptor functions of ``os``.

Each function is an ordinary function object with CPython's signature that the
process keeps after its first use. One frame shape holds the managed values of
all of them.
"""

__pcc_runtime_port__ = True

from pcc.extern import (
    extern, c_abi_export, c_int32, c_int64, c_ptr, c_void,
)
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_BYTES, PY_TYPE_INT, PY_TYPE_BOOL,
    PYSTROBJECT_BYTE_LEN_OFFSET, PYBYTESOBJECT_BYTE_LEN_OFFSET, PYBYTESOBJECT_DATA_OFFSET,
)
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, close, cstr, function_addr, define_global_i32,
    define_global_i64, define_global_ptr_null, global_addr, global_load_ptr, global_store_ptr,
    int_to_ptr, is_tagged_int, load_i8, load_i32, load_i64, load_ptr, memset, null,
    open_file_flags, ptr_add, ptr_eq, ptr_is_null, ptr_to_int, stack_alloc, store_i8, store_ptr,
    strlen, target_sys_platform,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_index_i64_checked_slots = extern("py_index_i64_checked_slots", (c_ptr,), c_int64)
pcc_platform_pwrite = extern(
    "pcc_platform_pwrite", (c_int64, c_ptr, c_int64, c_int64), c_int64
)
pcc_platform_ftruncate = extern(
    "pcc_platform_ftruncate", (c_int64, c_int64), c_int64
)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
py_signal_poll = extern("py_signal_poll", (), c_int64)
py_file_fdopen_options = extern("py_file_fdopen_options",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_ptr)
py_file_open_buffered = extern("py_file_open_buffered",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
py_os_fspath = extern("py_os_fspath", (c_ptr, c_ptr), c_ptr)
pcc_errno_get = extern("pcc_errno_get", (), c_int32)
PyObject_GetBuffer = extern("PyObject_GetBuffer", (c_ptr, c_ptr, c_int32), c_int32)
PyBuffer_Release = extern("PyBuffer_Release", (c_ptr,), c_void)
py_file_opener_arguments = extern("py_file_opener_arguments",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
py_file_name_by_path = extern("py_file_name_by_path", (c_ptr, c_ptr), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_func_new_named = extern("py_func_new_named", (c_ptr, c_ptr, c_ptr), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
errno_message = extern("pcc_errno_message_into", (c_int32, c_ptr, c_int64), c_int32)
pcc_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)

# Named fixed frame, shared by leaf entrypoints. Every slot owns one reference.
_FO_SLOTS = 24
_FO_OUTPUT = 23
# fdopen callback view; values remain rooted throughout option validation.
_FDOPEN_DESCRIPTOR = 0
_FDOPEN_MODE = 1
_FDOPEN_BUFFERING = 2
_FDOPEN_ENCODING = 3
_FDOPEN_ERRORS = 4
_FDOPEN_NEWLINE = 5
_FDOPEN_CLOSEFD = 6
_FDOPEN_OPENER = 7
_FDOPEN_ARGUMENT_COUNT = 8
_FILE_CALLABLE_CANDIDATE = 0
_FILE_SIGNATURE_NAMES = 1
_FILE_SIGNATURE_KINDS = 2
_FILE_SIGNATURE_PRESENT = 3
_FILE_SIGNATURE_DEFAULTS = 4
_FILE_SIGNATURE_ITEM = 5
_FILE_SIGNATURE = 6
_FILE_CAPTURES_EMPTY = 7
_FILE_CAPTURES = 8
_OS_OPEN_PATH = 0
_OS_OPEN_FLAGS = 1
_OS_OPEN_MODE = 2
_OS_OPEN_DIR_FD = 3
_OS_OPEN_NORMALIZED = 4
# Positional descriptor operations share this named, independently rooted view.
_OS_POSITIONAL_DESCRIPTOR = 0
_OS_POSITIONAL_BUFFER = 1
_OS_POSITIONAL_OFFSET = 2
_OS_TRUNCATE_LENGTH = 1
_FO_SAVED_ERROR = 22

define_global_i32("pcc_file_open_frame_map", _FO_SLOTS)
define_global_i64("pcc_file_open_mutex_bits", 0)
define_global_ptr_null("pcc_file_fdopen_function")
define_global_ptr_null("pcc_file_fdopen_root_handle")
define_global_ptr_null("pcc_os_open_function")
define_global_ptr_null("pcc_os_open_root_handle")
define_global_ptr_null("pcc_os_close_function")
define_global_ptr_null("pcc_os_close_root_handle")
define_global_ptr_null("pcc_os_pwrite_function")
define_global_ptr_null("pcc_os_pwrite_root_handle")
define_global_ptr_null("pcc_os_ftruncate_function")
define_global_ptr_null("pcc_os_ftruncate_root_handle")


def _fo_none():
    return global_load_ptr("py_None")


def _fo_error(tag: int, message):
    py_raise_owned(py_exc_new(tag, message))
    return null()


def _fo_hold(slots, index: int, value) -> None:
    # A NEW return enters its registered slot before the next safepoint.
    if ptr_is_null(value) and not py_err_occurred():
        _fo_error(19, cstr("TemporaryDirectory owned object allocation failed"))
    store_ptr(slots, index * C_POINTER_SIZE, value)


def _fo_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())


def _fo_finish(slots):
    index: int = _FO_OUTPUT
    while index > 0:
        index = index - 1
        _fo_drop(slots, index)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, _FO_OUTPUT * C_POINTER_SIZE))


def _fo_mutex():
    slot = global_addr("pcc_file_open_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate):
        _fo_error(19, cstr("TemporaryDirectory registry allocation failed"))
        return null()
    previous: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if previous != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(previous)
    return candidate


def _fo_os_error(status: int, name):
    tag: int = 14
    if status == -2:
        tag = 34
    elif status == -17:
        tag = 35
    elif status == -13 or status == -1:
        tag = 36
    elif status == -20:
        tag = 38
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    py_incref(name)
    _fo_hold(slots, 0, name)
    message = stack_alloc(256)
    number: int = pcc_errno_public(0 - status)
    errno_message(number, message, 256)
    _fo_hold(slots, 1, py_exc_new(tag, message))
    _fo_hold(slots, 2, py_int_from_i64(number))
    _fo_hold(slots, 3, py_str_new(message, strlen(message)))
    _fo_hold(slots, 4, py_tuple_new(2))
    exc = load_ptr(slots, C_POINTER_SIZE)
    if not ptr_is_null(exc) and not py_err_occurred():
        py_tuple_set_item(load_ptr(slots, 4 * C_POINTER_SIZE), 0, load_ptr(slots, 2 * C_POINTER_SIZE))
        py_tuple_set_item(load_ptr(slots, 4 * C_POINTER_SIZE), 1, load_ptr(slots, 3 * C_POINTER_SIZE))
        if py_obj_setattr(exc, cstr("errno"), load_ptr(slots, 2 * C_POINTER_SIZE)) != 0:
            return _fo_finish(slots)
        if py_obj_setattr(exc, cstr("strerror"), load_ptr(slots, 3 * C_POINTER_SIZE)) != 0:
            return _fo_finish(slots)
        # A descriptor operation names no file; str() would show ": None".
        if not ptr_eq(load_ptr(slots, 0), _fo_none()) and py_obj_setattr(
                exc, cstr("filename"), load_ptr(slots, 0)) != 0:
            return _fo_finish(slots)
        if py_obj_setattr(exc, cstr("args"), load_ptr(slots, 4 * C_POINTER_SIZE)) != 0:
            return _fo_finish(slots)
        if not py_err_occurred():
            py_incref(exc)
            py_raise_owned(exc)
    return _fo_finish(slots)


def _fo_copy_cached_owner(slots, source) -> None:
    output = ptr_add(slots, _FO_OUTPUT * C_POINTER_SIZE)
    if pcc_gc_root_copy(output, source) < 0:
        _fo_error(7, cstr("cached owner copy failed"))
        return
    # The output slot owns the copy.
    _fo_hold(slots, _FO_OUTPUT, load_ptr(output, 0))


def _fdopen_signature(slots):
    count: int = _FDOPEN_ARGUMENT_COUNT
    index: int = _FILE_SIGNATURE_NAMES
    while index <= _FILE_SIGNATURE_DEFAULTS:
        _fo_hold(slots, index, py_tuple_new(count))
        index = index + 1
    index = _FDOPEN_DESCRIPTOR
    while index < count:
        name = cstr("fd")
        if index == _FDOPEN_MODE:
            name = cstr("mode")
        elif index == _FDOPEN_BUFFERING:
            name = cstr("buffering")
        elif index == _FDOPEN_ENCODING:
            name = cstr("encoding")
        elif index == _FDOPEN_ERRORS:
            name = cstr("errors")
        elif index == _FDOPEN_NEWLINE:
            name = cstr("newline")
        elif index == _FDOPEN_CLOSEFD:
            name = cstr("closefd")
        elif index == _FDOPEN_OPENER:
            name = cstr("opener")
        _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_str_new(name, strlen(name)))
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_NAMES * C_POINTER_SIZE), index,
                          load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE))
        _fo_drop(slots, _FILE_SIGNATURE_ITEM)
        _fo_hold(slots, _FILE_SIGNATURE_ITEM,
                 py_int_from_i64(0))
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_KINDS * C_POINTER_SIZE), index,
                          load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE))
        _fo_drop(slots, _FILE_SIGNATURE_ITEM)
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_PRESENT * C_POINTER_SIZE), index,
            global_load_ptr("py_False") if index == _FDOPEN_DESCRIPTOR else global_load_ptr("py_True"))
        default = _fo_none()
        if index == _FDOPEN_MODE:
            _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_str_new(cstr("r"), 1))
            default = load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE)
        elif index == _FDOPEN_BUFFERING:
            _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_int_from_i64(-1))
            default = load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE)
        elif index == _FDOPEN_CLOSEFD:
            default = global_load_ptr("py_True")
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_DEFAULTS * C_POINTER_SIZE), index, default)
        _fo_drop(slots, _FILE_SIGNATURE_ITEM)
        index = index + 1
    _fo_hold(slots, _FILE_SIGNATURE, py_tuple_new(5))
    _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_str_new(cstr("__pcc_func_signature_v1__"), 25))
    py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE * C_POINTER_SIZE), 0,
                      load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE))
    index = _FILE_SIGNATURE_NAMES
    while index <= _FILE_SIGNATURE_DEFAULTS:
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE * C_POINTER_SIZE), index,
                          load_ptr(slots, index * C_POINTER_SIZE))
        index = index + 1
    _fo_hold(slots, _FILE_CAPTURES_EMPTY, py_tuple_new(0))
    _fo_hold(slots, _FILE_CAPTURES, py_tuple_new(2))
    py_tuple_set_item(load_ptr(slots, _FILE_CAPTURES * C_POINTER_SIZE), 0,
                      load_ptr(slots, _FILE_CAPTURES_EMPTY * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _FILE_CAPTURES * C_POINTER_SIZE), 1,
                      load_ptr(slots, _FILE_SIGNATURE * C_POINTER_SIZE))
    return load_ptr(slots, _FILE_CAPTURES * C_POINTER_SIZE)


def _file_c_int_argument(slots, index: int) -> int:
    # This is an authoritative owning frame slot. The protocol helper retains
    # both the receiver and callback result across arbitrary __index__ code.
    value: int = py_index_i64_checked_slots(ptr_add(slots, index * C_POINTER_SIZE))
    if not py_err_occurred() and (value < -2147483648 or value > 2147483647):
        _fo_error(15, cstr("Python int too large to convert to C int"))
    return value


def _open_names_descriptor(slots) -> int:
    """Whether the first operand of open or fdopen is an integer."""
    return _open_names_slot_integer(slots, _FDOPEN_DESCRIPTOR)


def _open_names_slot_integer(slots, index: int) -> int:
    """Whether the object in this slot is an int, bool included."""
    descriptor = load_ptr(slots, index * C_POINTER_SIZE)
    if is_tagged_int(descriptor):
        return 1
    if ptr_is_null(descriptor):
        return 0
    tag: int = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    return 1 if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL else 0


def _fdopen_descriptor_type(slots) -> int:
    # os.fdopen explicitly requires an int before delegating to io.open;
    # an arbitrary __index__ provider is accepted by os.close, not fdopen.
    if _open_names_descriptor(slots) != 0:
        return 0
    # Slots 9 and 10 are free in fdopen; _fo_finish_operation releases them.
    _fo_hold(slots, 9, py_type_builtin(load_ptr(slots, _FDOPEN_DESCRIPTOR * C_POINTER_SIZE)))
    if not py_err_occurred():
        _fo_hold(slots, 10, py_obj_repr(load_ptr(slots, 9 * C_POINTER_SIZE)))
    if py_err_occurred():
        return -1
    message = stack_alloc(256)
    length: int = _fo_append(message, 0, cstr("invalid fd type ("))
    length = _fo_append(message, length, py_str_utf8(load_ptr(slots, 10 * C_POINTER_SIZE)))
    _fo_append(message, length if length < 217 else 217, cstr(", expected integer)"))
    _fo_error(3, message)
    return -1


def _fo_append(message, length: int, text) -> int:
    """Append a C string to a message of 256 bytes; return its new length."""
    index: int = 0
    while length < 236 and load_i8(text, index) != 0:
        store_i8(message, length, load_i8(text, index))
        length = length + 1
        index = index + 1
    store_i8(message, length, 0)
    return length


# Slots of an open() with an opener: its arguments and what it returned.
_OPENER_ARGUMENTS = 8
_OPENER_PATH = 9
_OPENER_RESULT = 10


def _opener_returned(slots, descriptor: int) -> None:
    """ValueError: 'opener returned <descriptor>', the descriptor negative."""
    message = stack_alloc(40)
    text = cstr("opener returned -")
    index: int = 0
    while load_i8(text, index) != 0:
        store_i8(message, index, load_i8(text, index))
        index = index + 1
    value: int = 0 - descriptor
    digits: int = 1
    scale: int = 10
    while value >= scale:
        digits = digits + 1
        scale = scale * 10
    at: int = index + digits
    store_i8(message, at, 0)
    while digits > 0:
        at = at - 1
        store_i8(message, at, 48 + value % 10)
        value = value // 10
        digits = digits - 1
    _fo_error(2, message)


def _open_with_opener(slots, buffering: int) -> None:
    """io.open of a path with an opener: ``fd = opener(path, flags)``, then a
    file on that descriptor, closed with the file, named by the path."""
    mode = load_ptr(slots, _FDOPEN_MODE * C_POINTER_SIZE)
    encoding = load_ptr(slots, _FDOPEN_ENCODING * C_POINTER_SIZE)
    errors = load_ptr(slots, _FDOPEN_ERRORS * C_POINTER_SIZE)
    newline = load_ptr(slots, _FDOPEN_NEWLINE * C_POINTER_SIZE)
    _fo_hold(slots, _OPENER_ARGUMENTS, py_file_opener_arguments(
        load_ptr(slots, _FDOPEN_DESCRIPTOR * C_POINTER_SIZE), mode, encoding, errors, newline, buffering))
    if py_err_occurred():
        return
    _fo_hold(slots, _OPENER_PATH, py_tuple_get(load_ptr(slots, _OPENER_ARGUMENTS * C_POINTER_SIZE), 0))
    if py_err_occurred():
        return
    _fo_hold(slots, _OPENER_RESULT, py_obj_call(
        load_ptr(slots, _FDOPEN_OPENER * C_POINTER_SIZE),
        load_ptr(slots, _OPENER_ARGUMENTS * C_POINTER_SIZE), null()))
    if py_err_occurred():
        return
    if _open_names_slot_integer(slots, _OPENER_RESULT) == 0:
        _fo_error(3, cstr("expected integer from opener"))
        return
    descriptor: int = _file_c_int_argument(slots, _OPENER_RESULT)
    if py_err_occurred():
        return
    if descriptor < 0:
        _opener_returned(slots, descriptor)
        return
    _fo_hold(slots, _FO_OUTPUT, py_file_fdopen_options(
        load_ptr(slots, _OPENER_RESULT * C_POINTER_SIZE), mode, encoding, errors, newline, 1, buffering))
    if py_err_occurred():
        # A failed fdopen leaves the descriptor; io.open closes the raw file.
        close(descriptor)
    else:
        py_file_name_by_path(load_ptr(slots, _FO_OUTPUT * C_POINTER_SIZE),
                             load_ptr(slots, _OPENER_PATH * C_POINTER_SIZE))


@c_abi_export("py_file_open_parameters")
def py_file_open_parameters(args):
    """``open`` with all eight parameters given, as a tuple in their order."""
    if py_tuple_len(args) != _FDOPEN_ARGUMENT_COUNT:
        return _fo_error(3, cstr("open expects eight bound arguments"))
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    index: int = _FDOPEN_DESCRIPTOR
    while index < _FDOPEN_ARGUMENT_COUNT:
        _fo_hold(slots, index, py_tuple_get(args, index))
        index = index + 1
    buffering: int = -1
    closefd: int = 1
    if not py_err_occurred():
        buffering = _file_c_int_argument(slots, _FDOPEN_BUFFERING)
    if not py_err_occurred():
        closefd = py_obj_truthy(load_ptr(slots, _FDOPEN_CLOSEFD * C_POINTER_SIZE))
    # An opener opens a path only; open() of a descriptor does not call it.
    opener: int = 0 if ptr_eq(load_ptr(slots, _FDOPEN_OPENER * C_POINTER_SIZE), _fo_none()) else 1
    descriptor: int = _open_names_descriptor(slots)
    if not py_err_occurred() and descriptor == 0 and closefd == 0:
        _fo_error(2, cstr("Cannot use closefd=False with file name"))
    if not py_err_occurred():
        source = load_ptr(slots, _FDOPEN_DESCRIPTOR * C_POINTER_SIZE)
        mode = load_ptr(slots, _FDOPEN_MODE * C_POINTER_SIZE)
        encoding = load_ptr(slots, _FDOPEN_ENCODING * C_POINTER_SIZE)
        errors = load_ptr(slots, _FDOPEN_ERRORS * C_POINTER_SIZE)
        newline = load_ptr(slots, _FDOPEN_NEWLINE * C_POINTER_SIZE)
        if descriptor != 0:
            _fo_hold(slots, _FO_OUTPUT, py_file_fdopen_options(
                source, mode, encoding, errors, newline, closefd, buffering))
        elif opener != 0:
            _open_with_opener(slots, buffering)
        else:
            _fo_hold(slots, _FO_OUTPUT, py_file_open_buffered(
                source, mode, encoding, errors, newline, buffering))
    return _fo_finish_operation(slots)


@c_abi_export("pcc_file_fdopen_entry")
def _fdopen_entry(captures, args):
    if py_tuple_len(args) != _FDOPEN_ARGUMENT_COUNT:
        return _fo_error(3, cstr("fdopen expects eight bound arguments"))
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    index: int = _FDOPEN_DESCRIPTOR
    while index < _FDOPEN_ARGUMENT_COUNT:
        _fo_hold(slots, index, py_tuple_get(args, index))
        index = index + 1
    buffering: int = -1
    closefd: int = 0
    if not py_err_occurred() and _fdopen_descriptor_type(slots) == 0:
        buffering = _file_c_int_argument(slots, _FDOPEN_BUFFERING)
    if not py_err_occurred():
        closefd = py_obj_truthy(load_ptr(slots, _FDOPEN_CLOSEFD * C_POINTER_SIZE))
    # io.open of a descriptor never calls the opener.
    if not py_err_occurred():
        _fo_hold(slots, _FO_OUTPUT, py_file_fdopen_options(
            load_ptr(slots, _FDOPEN_DESCRIPTOR * C_POINTER_SIZE),
            load_ptr(slots, _FDOPEN_MODE * C_POINTER_SIZE),
            load_ptr(slots, _FDOPEN_ENCODING * C_POINTER_SIZE),
            load_ptr(slots, _FDOPEN_ERRORS * C_POINTER_SIZE),
            load_ptr(slots, _FDOPEN_NEWLINE * C_POINTER_SIZE), closefd, buffering))
    return _fo_finish_operation(slots)


def _file_provider_function(which: int):
    """The function object of ``os.fdopen`` (0), ``open`` (2), ``close`` (3),
    ``pwrite`` (4) or ``ftruncate`` (5)."""
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    mutex = _fo_mutex()
    if ptr_is_null(mutex):
        return _fo_finish(slots)
    source = global_addr("pcc_file_fdopen_function")
    if which == 2:
        source = global_addr("pcc_os_open_function")
    elif which == 3:
        source = global_addr("pcc_os_close_function")
    elif which == 4:
        source = global_addr("pcc_os_pwrite_function")
    elif which == 5:
        source = global_addr("pcc_os_ftruncate_function")
    pcc_mutex_lock(mutex)
    if not ptr_is_null(load_ptr(source, 0)):
        pcc_mutex_unlock(mutex)
        _fo_copy_cached_owner(slots, source)
        return _fo_finish(slots)
    pcc_mutex_unlock(mutex)
    captures = _os_descriptor_signature(slots, which) if which >= 2 else _fdopen_signature(slots)
    if not py_err_occurred():
        entry = function_addr("pcc_file_fdopen_entry")
        name = cstr("fdopen")
        if which == 2:
            entry = function_addr("pcc_os_open_entry")
            name = cstr("open")
        elif which == 3:
            entry = function_addr("pcc_os_close_entry")
            name = cstr("close")
        elif which == 4:
            entry = function_addr("pcc_os_pwrite_entry")
            name = cstr("pwrite")
        elif which == 5:
            entry = function_addr("pcc_os_ftruncate_entry")
            name = cstr("ftruncate")
        _fo_hold(slots, _FILE_CALLABLE_CANDIDATE, py_func_new_named(
            entry, captures, name))
    root_failed: int = 0
    pcc_mutex_lock(mutex)
    if not py_err_occurred() and not ptr_is_null(
            load_ptr(slots, _FILE_CALLABLE_CANDIDATE * C_POINTER_SIZE)):
        if ptr_is_null(load_ptr(source, 0)):
            handle = pcc_gc_scheduler_root_register_handle(source)
            if ptr_is_null(handle):
                root_failed = 1
            else:
                if which == 2:
                    global_store_ptr("pcc_os_open_root_handle", handle)
                elif which == 3:
                    global_store_ptr("pcc_os_close_root_handle", handle)
                elif which == 4:
                    global_store_ptr("pcc_os_pwrite_root_handle", handle)
                elif which == 5:
                    global_store_ptr("pcc_os_ftruncate_root_handle", handle)
                else:
                    global_store_ptr("pcc_file_fdopen_root_handle", handle)
                pcc_gc_store_root(source,
                    load_ptr(slots, _FILE_CALLABLE_CANDIDATE * C_POINTER_SIZE))
    pcc_mutex_unlock(mutex)
    if root_failed:
        _fo_error(19, cstr("fdopen callable root registration failed"))
    if not py_err_occurred():
        _fo_copy_cached_owner(slots, source)
    return _fo_finish(slots)


@c_abi_export("py_file_fdopen_function")
def py_file_fdopen_function():
    return _file_provider_function(0)


@c_abi_export("py_os_open_function")
def py_os_open_function():
    return _file_provider_function(2)


@c_abi_export("py_os_close_function")
def py_os_close_function():
    return _file_provider_function(3)


@c_abi_export("py_os_pwrite_function")
def py_os_pwrite_function():
    return _file_provider_function(4)


@c_abi_export("py_os_ftruncate_function")
def py_os_ftruncate_function():
    return _file_provider_function(5)


def _os_descriptor_signature(slots, operation: int):
    closing: int = 1 if operation == 3 else 0
    positional: int = 1 if operation == 4 or operation == 5 else 0
    count: int = 1 if closing else 4
    if operation == 4:
        count = 3
    elif operation == 5:
        count = 2
    index: int = _FILE_SIGNATURE_NAMES
    while index <= _FILE_SIGNATURE_DEFAULTS:
        _fo_hold(slots, index, py_tuple_new(count))
        index = index + 1
    index = 0
    while index < count:
        name = cstr("fd") if closing or positional else cstr("path")
        if positional and index == 1:
            name = cstr("buffer") if operation == 4 else cstr("length")
        elif positional and index == 2:
            name = cstr("offset")
        elif index == _OS_OPEN_FLAGS:
            name = cstr("flags")
        elif index == _OS_OPEN_MODE:
            name = cstr("mode")
        elif index == _OS_OPEN_DIR_FD:
            name = cstr("dir_fd")
        _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_str_new(name, strlen(name)))
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_NAMES * C_POINTER_SIZE), index,
                          load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE))
        _fo_drop(slots, _FILE_SIGNATURE_ITEM)
        kind: int = 1 if positional else (2 if index == _OS_OPEN_DIR_FD else 0)
        _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_int_from_i64(kind))
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_KINDS * C_POINTER_SIZE), index,
                          load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE))
        _fo_drop(slots, _FILE_SIGNATURE_ITEM)
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_PRESENT * C_POINTER_SIZE), index,
            global_load_ptr("py_True") if not positional and index >= _OS_OPEN_MODE else global_load_ptr("py_False"))
        default = _fo_none()
        if not positional and index == _OS_OPEN_MODE:
            _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_int_from_i64(511))
            default = load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE)
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE_DEFAULTS * C_POINTER_SIZE), index, default)
        _fo_drop(slots, _FILE_SIGNATURE_ITEM)
        index = index + 1
    _fo_hold(slots, _FILE_SIGNATURE, py_tuple_new(5))
    _fo_hold(slots, _FILE_SIGNATURE_ITEM, py_str_new(cstr("__pcc_func_signature_v1__"), 25))
    py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE * C_POINTER_SIZE), 0,
                      load_ptr(slots, _FILE_SIGNATURE_ITEM * C_POINTER_SIZE))
    index = _FILE_SIGNATURE_NAMES
    while index <= _FILE_SIGNATURE_DEFAULTS:
        py_tuple_set_item(load_ptr(slots, _FILE_SIGNATURE * C_POINTER_SIZE), index,
                          load_ptr(slots, index * C_POINTER_SIZE))
        index = index + 1
    _fo_hold(slots, _FILE_CAPTURES_EMPTY, py_tuple_new(0))
    _fo_hold(slots, _FILE_CAPTURES, py_tuple_new(2))
    py_tuple_set_item(load_ptr(slots, _FILE_CAPTURES * C_POINTER_SIZE), 0,
                      load_ptr(slots, _FILE_CAPTURES_EMPTY * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _FILE_CAPTURES * C_POINTER_SIZE), 1,
                      load_ptr(slots, _FILE_SIGNATURE * C_POINTER_SIZE))
    return load_ptr(slots, _FILE_CAPTURES * C_POINTER_SIZE)


@c_abi_export("pcc_os_open_entry")
def _os_open_entry(captures, args):
    if py_tuple_len(args) != 4:
        return _fo_error(3, cstr("os.open expects four bound arguments"))
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    index: int = _OS_OPEN_PATH
    while index <= _OS_OPEN_DIR_FD:
        _fo_hold(slots, index, py_tuple_get(args, index))
        index = index + 1
    flags: int = 0
    permissions: int = 0
    directory_fd: int = -2 if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105) else -100
    if not py_err_occurred():
        _fo_hold(slots, _OS_OPEN_NORMALIZED,
                 py_os_fspath(load_ptr(slots, _OS_OPEN_PATH * C_POINTER_SIZE), cstr("open")))
    if not py_err_occurred():
        flags = _file_c_int_argument(slots, _OS_OPEN_FLAGS)
    if not py_err_occurred():
        permissions = _file_c_int_argument(slots, _OS_OPEN_MODE)
    if not py_err_occurred() and not ptr_eq(load_ptr(slots, _OS_OPEN_DIR_FD * C_POINTER_SIZE), _fo_none()):
        if load_i8(target_sys_platform(), 0) == 119:
            _fo_error(11, cstr("dir_fd unavailable on this platform"))
        else:
            directory_fd = _file_c_int_argument(slots, _OS_OPEN_DIR_FD)
    if not py_err_occurred():
        path = load_ptr(slots, _OS_OPEN_NORMALIZED * C_POINTER_SIZE)
        data = null()
        length: int = 0
        if load_i32(path, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BYTES:
            data = ptr_add(path, PYBYTESOBJECT_DATA_OFFSET)
            length = load_i64(path, PYBYTESOBJECT_BYTE_LEN_OFFSET)
        else:
            data = py_str_utf8(path)
            length = load_i64(path, PYSTROBJECT_BYTE_LEN_OFFSET)
        index = 0
        while index < length:
            if load_i8(data, index) == 0:
                _fo_error(2, cstr("open: embedded null character in path"))
                break
            index = index + 1
        if not py_err_occurred():
            # O_CLOEXEC; on Windows every descriptor is not inheritable.
            platform: int = load_i8(target_sys_platform(), 0)
            if (platform == 100 or platform == 105):
                flags = flags | 16777216
            elif platform != 119:
                flags = flags | 524288
            descriptor: int = open_file_flags(data, flags, permissions, directory_fd)
            while descriptor == -4:
                descriptor = open_file_flags(data, flags, permissions, directory_fd)
            if descriptor < 0:
                _fo_os_error(descriptor, path)
            else:
                _fo_hold(slots, _FO_OUTPUT, py_int_from_i64(descriptor))
                if py_err_occurred():
                    close(descriptor)
    return _fo_finish_operation(slots)


@c_abi_export("pcc_os_close_entry")
def _os_close_entry(captures, args):
    if py_tuple_len(args) != 1:
        return _fo_error(3, cstr("os.close expects one argument"))
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    _fo_hold(slots, _FDOPEN_DESCRIPTOR, py_tuple_get(args, 0))
    descriptor: int = 0
    if not py_err_occurred():
        descriptor = _file_c_int_argument(slots, _FDOPEN_DESCRIPTOR)
    if not py_err_occurred():
        status: int = close(descriptor)
        if status == -1:
            # libSystem reports through errno; the others return it.
            status = 0 - pcc_errno_get()
        if status < 0:
            _fo_os_error(status, _fo_none())
        else:
            py_incref(_fo_none())
            _fo_hold(slots, _FO_OUTPUT, _fo_none())
    return _fo_finish_operation(slots)


@c_abi_export("pcc_os_pwrite_entry")
def _os_pwrite_entry(captures, args):
    if py_tuple_len(args) != 3:
        return _fo_error(3, cstr("os.pwrite expects three positional arguments"))
    if load_i8(target_sys_platform(), 0) == 119:
        return _fo_error(11, cstr("native os.pwrite requires an owned Windows provider"))
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    index: int = _OS_POSITIONAL_DESCRIPTOR
    while index <= _OS_POSITIONAL_OFFSET and not py_err_occurred():
        _fo_hold(slots, index, py_tuple_get(args, index))
        index = index + 1
    # The export keeps a bytearray from being resized while offset.__index__
    # runs and while the call reads its memory.
    view = stack_alloc(80)
    memset(view, 0, 80)
    exported: int = 0
    descriptor: int = 0
    offset: int = 0
    if not py_err_occurred():
        descriptor = _file_c_int_argument(slots, _OS_POSITIONAL_DESCRIPTOR)
    if not py_err_occurred():
        failed: int = PyObject_GetBuffer(
            load_ptr(slots, _OS_POSITIONAL_BUFFER * C_POINTER_SIZE), view, 0)
        if failed == 0:
            exported = 1
    if not py_err_occurred():
        offset = py_index_i64_checked_slots(
            ptr_add(slots, _OS_POSITIONAL_OFFSET * C_POINTER_SIZE)
        )
    if not py_err_occurred():
        status: int = pcc_platform_pwrite(descriptor, load_ptr(view, 0), load_i64(view, 16), offset)
        while status == -4 and not py_err_occurred():
            pcc_thread_safepoint()
            if py_signal_poll() == 0 and not py_err_occurred():
                status = pcc_platform_pwrite(descriptor, load_ptr(view, 0), load_i64(view, 16), offset)
        if not py_err_occurred():
            if status < 0:
                _fo_os_error(status, _fo_none())
            else:
                # A successful short write is observable to Python. The
                # caller decides whether and how to complete the remainder.
                _fo_hold(slots, _FO_OUTPUT, py_int_from_i64(status))
    if exported != 0:
        PyBuffer_Release(view)
    return _fo_finish_operation(slots)


@c_abi_export("pcc_os_ftruncate_entry")
def _os_ftruncate_entry(captures, args):
    if py_tuple_len(args) != 2:
        return _fo_error(3, cstr("os.ftruncate expects two positional arguments"))
    slots = stack_alloc(_FO_SLOTS * C_POINTER_SIZE)
    memset(slots, 0, _FO_SLOTS * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_file_open_frame_map"), slots)
    _fo_hold(slots, _OS_POSITIONAL_DESCRIPTOR, py_tuple_get(args, 0))
    if not py_err_occurred():
        _fo_hold(slots, _OS_TRUNCATE_LENGTH, py_tuple_get(args, 1))
    descriptor: int = 0
    length: int = 0
    if not py_err_occurred():
        descriptor = _file_c_int_argument(slots, _OS_POSITIONAL_DESCRIPTOR)
    if not py_err_occurred():
        length = py_index_i64_checked_slots(
            ptr_add(slots, _OS_TRUNCATE_LENGTH * C_POINTER_SIZE)
        )
    if not py_err_occurred():
        # The platform rejects negative lengths with errno; descriptor
        # lifetime and current offset always remain the caller's property.
        status: int = pcc_platform_ftruncate(descriptor, length)
        while status == -4 and not py_err_occurred():
            pcc_thread_safepoint()
            if py_signal_poll() == 0 and not py_err_occurred():
                status = pcc_platform_ftruncate(descriptor, length)
        if not py_err_occurred():
            if status < 0:
                _fo_os_error(status, _fo_none())
            else:
                py_incref(_fo_none())
                _fo_hold(slots, _FO_OUTPUT, _fo_none())
    return _fo_finish_operation(slots)


def _fo_finish_operation(slots):
    # Retiring file/callable owners may execute user finalizers. Preserve the
    # exception which belongs to this operation until all other owners retire.
    saved_slot = ptr_add(slots, _FO_SAVED_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(saved_slot)
    saved = load_ptr(saved_slot, 0)
    if not ptr_is_null(saved):
        _fo_hold(slots, _FO_SAVED_ERROR, saved)
    index: int = _FO_SAVED_ERROR
    while index > 0:
        index = index - 1
        _fo_drop(slots, index)
    py_clear_exception()
    py_tls_exc_swap_slot(saved_slot)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, _FO_OUTPUT * C_POINTER_SIZE))

