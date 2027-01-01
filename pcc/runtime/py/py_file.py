"""pcc-Python runtime ported from the removed C file py_file.c."""

__pcc_runtime_port__ = True

from pcc.extern import (
    extern,
    c_abi_export,
    c_int32,
    c_int64,
    c_ptr,
    c_size_t,
    c_void,
)
from pcc.runtime.py.py_abi_constants import (
    PYBYTESOBJECT_BYTE_LEN_OFFSET, PYBYTESOBJECT_DATA_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET, PYSTROBJECT_DATA_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_REFCOUNT_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_FINALIZED, PY_FLAG_GC_MALLOC_ALLOC, PY_FLAG_IMMORTAL, PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_FILE, PY_TYPE_INT,
    PY_TYPE_LIST, PY_TYPE_MEMORYVIEW, PY_TYPE_STR, PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    abi_constant,
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_rmw_i64,
    cstr,
    define_global_ptr_null,
    define_global_i32,
    define_global_i64,
    define_global_i64_array,
    define_global_null_ptr_array,
    stack_alloc,
    frame_address,
    free,
    fstat_fields,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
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
    ptr_to_int,
    realloc,
    seek_file,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    target_sys_platform,
    write,
)

fclose = extern("fclose", (c_ptr,), c_int32)
ferror = extern("ferror", (c_ptr,), c_int32)
fflush = extern("fflush", (c_ptr,), c_int32)
pcc_stdio_open_path = extern("pcc_stdio_open_path", (c_ptr, c_ptr), c_int64)
pcc_stdio_opened = extern("pcc_stdio_opened", (c_int64, c_ptr), c_ptr)
pcc_stdio_fdopen = extern("pcc_stdio_fdopen", (c_int64, c_ptr, c_int64, c_int64), c_ptr)
pcc_stdio_set_buffering = extern("pcc_stdio_set_buffering", (c_ptr, c_int64), c_int64)
fread = extern("fread", (c_ptr, c_size_t, c_size_t, c_ptr), c_size_t)
# LP64 targets (aarch64-darwin / x86_64-linux): C ``long`` is 64-bit, so
# fseek/ftell take/return c_int64 here.
fseeko = extern("fseeko", (c_ptr, c_int64, c_int32), c_int32)
ftello = extern("ftello", (c_ptr,), c_int64)
fwrite = extern("fwrite", (c_ptr, c_size_t, c_size_t, c_ptr), c_size_t)
fileno = extern("fileno", (c_ptr,), c_int32)
isatty = extern("isatty", (c_int32,), c_int32)
pcc_file_lower_operation = extern("pcc_file_lower_operation",
                                  (c_ptr, c_int64, c_ptr, c_int64), c_ptr)
pcc_file_unsupported = extern("pcc_file_unsupported", (c_ptr,), c_ptr)
pcc_file_dict = extern("pcc_file_dict", (c_ptr, c_int64), c_ptr)
pcc_file_dict_value = extern("pcc_file_dict_value", (c_ptr, c_ptr), c_ptr)
pcc_file_layer = extern("pcc_file_layer", (c_ptr,), c_ptr)
pcc_file_newlines = extern("pcc_file_newlines", (c_int64,), c_ptr)
pcc_file_reconfigure_function = extern("pcc_file_reconfigure_function", (c_ptr,), c_ptr)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_next = extern("py_obj_next", (c_ptr,), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_err_report_unraisable = extern("py_err_report_unraisable", (c_ptr, c_ptr), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)
py_module_attr_store = extern("py_module_attr_store", (c_ptr, c_ptr, c_ptr), c_int64)
py_module_attr_remove = extern("py_module_attr_remove", (c_ptr, c_ptr), c_int64)
pcc_platform_ftruncate = extern("pcc_platform_ftruncate", (c_int64, c_int64), c_int64)
pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
py_signal_poll = extern("py_signal_poll", (), c_int64)
pcc_thread_blocking_enter = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
pcc_file_blocking_leave = extern("pcc_file_blocking_leave", (c_int64,), c_void)

define_global_ptr_null("py_sys_stdin_object")
define_global_ptr_null("py_sys_stdout_object")
define_global_ptr_null("py_sys_stderr_object")

py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_argument_error = extern("py_raise_argument_error", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_index_i64_checked_slots = extern("py_index_i64_checked_slots", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_set = extern("py_list_set", (c_ptr, c_int64, c_ptr), c_void)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_obj_special_call_slots = extern("py_obj_special_call_slots",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_errno_get = extern("pcc_errno_get", (), c_int32)
pcc_errno_set = extern("pcc_errno_set", (c_int32,), c_void)
pcc_errno_exception_kind = extern("pcc_errno_exception_kind", (c_int32,), c_int64)
pcc_errno_message_into = extern("pcc_errno_message_into", (c_int32, c_ptr, c_int64), c_int32)
pcc_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
py_str_splitlines_keepends = extern(
    "py_str_splitlines_keepends", (c_ptr, c_int32), c_ptr
)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT
    return load_i32(obj, 8)


def _coerce_str(o):
    if ptr_is_null(o):
        return null()
    if _type_of(o) == PY_TYPE_STR:
        return o
    return py_obj_str(o)


def _mode_is_binary(mode_s) -> int:
    if ptr_is_null(mode_s):
        return 0
    data = py_str_utf8(mode_s)
    n: int = py_str_byte_len(mode_s)
    i: int = 0
    while i < n:
        if (load_i8(data, i) & 255) == 98:
            return 1
        i = i + 1
    return 0


# Offset 32 of a file object: bits 0-7 hold ``fd + 1`` for a standard stream
# (0 for opened files), bit 8 readable, bit 9 writable.
def _mode_access_bits(mode_s) -> int:
    if ptr_is_null(mode_s):
        return 256
    data = py_str_utf8(mode_s)
    n: int = py_str_byte_len(mode_s)
    bits: int = 0
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 255
        if c == 114:  # r
            bits = bits | 256
        elif c == 119 or c == 97 or c == 120:  # w a x
            bits = bits | 512
        elif c == 43:  # +
            bits = bits | 768
        i = i + 1
    return bits


def _file_std_fd_plus1(file) -> int:
    return load_i64(file, 32) & 255


def _file_binary(file) -> int:
    return load_i32(file, 28)


def _file_bytes_like(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    tag: int = _type_of(value)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        return 1
    return 1 if py_obj_special_state(value, cstr("__buffer__")) == 1 else 0


# File body: header + FILE* + closed/binary + access/codec/error bits + native
# decoder-state pointer + opening-argument texts + the file below + __dict__
# (72 bytes).
# The decoder and the texts own only malloc storage; managed owners stay in the
# explicit frame below. The file below and the dictionary are the GC's edges.
_FILE_FIRST = 0
_FILE_SECOND = 1
_FILE_ENCODING = 2
_FILE_ERRORS = 3
_FILE_NEWLINE = 4
_FILE_TEMP = 5
_FILE_RESULT = 6
_FILE_ERROR = 7
_FILE_COUNT = 8
_FILE_BYTES = 8
_FILE_SIZE = 96
# The deferred linked wrapper is an owning slot. The scalar admission/claim
# words and logical close owner are protected by the graph lease.
_FILE_IO_LINKED = 72
_FILE_IO_ACTIVE = 80
_FILE_IO_CLOSE_PENDING = 84
_FILE_IO_CLOSE_OWNER = 88
_FILE_IO_LAYERS = 3
_FILE_GC_CLOSE = 2
_FILE_LINKED_PENDING = 2
_FILE_LINKED_CLOSING = 3
_FILE_STATE_SIZE = 96
# Offset 32 keeps the original descriptor name after the FILE has closed.
_FILE_DESCRIPTOR_NAME = 1073741824
_FILE_DESCRIPTOR_SHIFT = 32
# Offset 48: what ``open`` was given, for the attributes that repeat it. Each
# text has its length here, -1 when it was not given, and the bytes of all of
# them follow in the same block.
_FILE_OPENED = 48
_FILE_OPENED_NAME = 0
_FILE_OPENED_MODE = 8
_FILE_OPENED_ENCODING = 16
_FILE_OPENED_ERRORS = 24
_FILE_OPENED_NAME_IS_BYTES = 32
_FILE_OPENED_TEXT = 40
# Offset 56: once a program asks for it, a text file's ``buffer`` or a buffered
# file's ``raw``. All of them work on the one stream at offset 16, and closing
# a file closes the one below it.
_FILE_LOWER = 56
# Offset 64: the attributes a program gave the file (pcc_file_dict), once
# there are any.
_FILE_DICT = 64
# Bits 16-18: open()'s newline, for None, "", "\n", "\r" and "\r\n".
_FILE_NEWLINE_SHIFT = 16
_FILE_NEWLINE_KEPT = 1
_FILE_NEWLINE_LF = 2
_FILE_NEWLINE_CR = 3
_FILE_NEWLINE_CRLF = 4
# A FileIO: open() with buffering=0, or a buffered file's ``raw``.
_FILE_RAW = 524288
# detach() has given the file below away.
_FILE_DETACHED = 1048576
_FILE_WRITE_THROUGH = 2097152
# The file does not close its descriptor (closefd=False).
_FILE_KEEPS_DESCRIPTOR = 4194304
# reconfigure() chose a codec that only the linked library has: the file below
# is the library's text layer, which does all the work from then on.
_FILE_LIBRARY_TEXT = 8388608
# A text file opened with buffering=1: a write that ends a line flushes.
_FILE_LINE_BUFFERED = 536870912
# A utf-8-sig text file: UTF-8 with the signature EF BB BF at offset 0, which
# reading skips and writing puts there.
_FILE_SIGNATURE = 268435456
_FILE_FDOPEN_OWNED = 6
_FILE_FDOPEN_BORROWED = 7
_FILE_ERRNO_EXCEPTION = 0
_FILE_ERRNO_NUMBER = 1
_FILE_ERRNO_MESSAGE = 2
_FILE_ERRNO_ARGS = 3
_FILE_ERRNO_FILENAME = 4
_FILE_DYNAMIC_METHOD = 8
_FILE_BOUND_METHOD = 9
_FILE_FSPATH = 10
# open() with an opener checks the path and the other arguments as a path open
# does, then returns (path, flags) for the opener instead of opening.
_FILE_OPENER_CHECK = 11
_FILE_METHOD_CAPTURES = 0
_FILE_METHOD_ARGS = 1
_FILE_METHOD_CODE = 2
_FILE_METHOD_OPERAND = 3
_FILE_METHOD_RECEIVER = 5

# Native decoder-state layout. Input tails never exceed three UTF-8 bytes. A
# buffered binary file keeps what it read ahead in the first three fields.
_FILE_DECODED = 0
_FILE_LENGTH = 8
_FILE_POSITION = 16
_FILE_TAIL = 24
_FILE_TAIL_LENGTH = 32
_FILE_EOF = 40
_FILE_PENDING_CR = 48
_FILE_CR_OFFSET = 56
_FILE_RAW_OFFSET = 64
_FILE_MAP = 72
_FILE_LOGICAL_OFFSET = 80
# The line ends seen: 1 for "\n", 2 for "\r", 4 for "\r\n", and 8 while the
# last character is a "\r" that a "\n" may follow.
_FILE_NEWLINES_SEEN = 88
# How much a buffered file reads ahead: io.DEFAULT_BUFFER_SIZE.
_FILE_READ_AHEAD = 131072
# Error-handler span list filled by py_text_decode_buffer_spans.
_TEXT_SPANS_RECORDS = 0
_TEXT_SPANS_COUNT = 8
_TEXT_SPANS_CAPACITY = 16
_TEXT_SPAN_BYTES = 24
_TEXT_SPAN_OUT_START = 0
_TEXT_SPAN_OUT_LENGTH = 8
_TEXT_SPAN_RAW_END = 16
# tell() inside a multi-character handler unit (backslashreplace) returns the
# unit's first input byte plus, from bit 56, the characters already returned.
# seek() re-decodes the unit and skips them, like CPython's opaque cookies.
_FILE_COOKIE_SKIP_SHIFT = 56
_FILE_COOKIE_OFFSET_MASK = 72057594037927935

pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
py_virtual_thread_current_identity = extern("py_virtual_thread_current_identity", (), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_text_codec_id = extern("py_text_codec_id", (c_ptr,), c_int64)
py_text_error_id = extern("py_text_error_id", (c_ptr,), c_int64)
py_text_decode_buffer_spans = extern(
    "py_text_decode_buffer_spans",
    (c_ptr, c_int64, c_int64, c_int64, c_int64, c_ptr, c_ptr), c_int64,
)
py_text_encode_ids = extern("py_text_encode_ids", (c_ptr, c_int64, c_int64), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
define_global_i32("pcc_file_borrowed_map", -5)
define_global_i32("pcc_file_owned_map", _FILE_COUNT)
define_global_i32("pcc_file_io_map", _FILE_IO_LAYERS)
define_global_i32("pcc_file_io_one_map", 1)


def _file_error(kind: int, message) -> int:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(kind, message))
    return -1


def _file_lower(file):
    """BORROW the file below, or NULL before anything asked for it."""
    return pcc_gc_load_ptr(file, ptr_add(file, _FILE_LOWER))


def _file_has_dict(file) -> int:
    return 0 if ptr_is_null(pcc_gc_load_ptr(file, ptr_add(file, _FILE_DICT))) != 0 else 1


def _file_newline_mode(file) -> int:
    return (load_i64(file, 32) >> _FILE_NEWLINE_SHIFT) & 7


def _file_is_closed(file) -> int:
    current = file
    while ptr_is_null(current) == 0:
        if load_i32(current, 24) != 0:
            return 1
        current = _file_lower(current)
    return 0


def _file_detached_error(file):
    if _file_binary(file) != 0:
        _file_error(2, cstr("raw stream has been detached"))
    else:
        _file_error(2, cstr("underlying buffer has been detached"))
    return null()


def _file_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * _FILE_BYTES), null())


def _file_adopt(slots, index: int) -> int:
    slot = ptr_add(slots, index * _FILE_BYTES)
    if ptr_is_null(load_ptr(slot, 0)):
        return _file_error(19, cstr("file operation could not allocate a result"))
    return 0


def _file_text_is(value, text: c_ptr, length: int) -> int:
    """1 when ``value`` is a str with exactly ``length`` bytes ``text``."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0 or _type_of(value) != PY_TYPE_STR:
        return 0
    if load_i64(value, PYSTROBJECT_BYTE_LEN_OFFSET) != length:
        return 0
    index: int = 0
    while index < length:
        if load_i8(value, PYSTROBJECT_DATA_OFFSET + index) != load_i8(text, index):
            return 0
        index = index + 1
    return 1


def _file_is_none(value) -> int:
    return ptr_is_null(value) or ptr_eq(value, global_load_ptr("py_None"))


def _file_encoding(file) -> int:
    return (load_i64(file, 32) >> 10) & 3


def _file_errors(file) -> int:
    # Policy 8 keeps an unknown handler name; like CPython, it is reported
    # only when a codec error needs the handler.
    policy: int = (load_i64(file, 32) >> 12) & 15
    return -1 if policy == 8 else policy


def _file_validate_cstr(value, label) -> int:
    if ptr_is_null(value) or is_tagged_int(value) or _type_of(value) != PY_TYPE_STR:
        return _file_error(3, label)
    count: int = py_str_byte_len(value)
    data = py_str_utf8(value)
    index: int = 0
    while index < count:
        if load_i8(data, index) == 0:
            return _file_error(2, cstr("embedded null character"))
        index = index + 1
    return 0


def _file_validate_mode(mode) -> int:
    """io.open's checks of the mode characters, with CPython's messages.

    A mode without one of x, r, w and a passes here; FileIO reports it after
    io.open has checked the binary-mode arguments (_file_mode_has_access).
    """
    data = py_str_utf8(mode)
    count: int = py_str_byte_len(mode)
    seen: int = 0
    index: int = 0
    while index < count:
        char: int = load_i8(data, index)
        bit: int = 0
        if char == 120:  # x
            bit = 1
        elif char == 114:  # r
            bit = 2
        elif char == 119:  # w
            bit = 4
        elif char == 97:  # a
            bit = 8
        elif char == 43:  # +
            bit = 16
        elif char == 116:  # t
            bit = 32
        elif char == 98:  # b
            bit = 64
        if bit == 0 or (seen & bit) != 0:
            return _file_invalid_mode(mode)
        seen = seen | bit
        index = index + 1
    if (seen & 96) == 96:
        return _file_error(2, cstr("can't have text and binary mode at once"))
    access: int = (seen & 1) + ((seen >> 1) & 1) + ((seen >> 2) & 1) + ((seen >> 3) & 1)
    if access > 1:
        return _file_error(2, cstr("must have exactly one of create/read/write/append mode"))
    return 0


def _file_invalid_mode(mode) -> int:
    # CPython: "invalid mode: 'rr'".
    message = stack_alloc(160)
    prefix = cstr("invalid mode: '")
    length: int = _file_message_append(message, 0, prefix, strlen(prefix))
    length = _file_message_append(message, length, py_str_utf8(mode), py_str_byte_len(mode))
    store_i8(message, length, 39)
    store_i8(message, length + 1, 0)
    return _file_error(2, message)


def _file_mode_has_access(mode) -> int:
    """FileIO's check that the mode opens the file in one way."""
    data = py_str_utf8(mode)
    count: int = py_str_byte_len(mode)
    index: int = 0
    while index < count:
        char: int = load_i8(data, index)
        if char == 120 or char == 114 or char == 119 or char == 97:
            return 0
        index = index + 1
    return _file_error(2, cstr(
        "Must have exactly one of create/read/write/append mode and at most one plus"))


def _file_native_mode(mode, output) -> int:
    """The letters fopen takes for ``mode``; returns their number."""
    data = py_str_utf8(mode)
    count: int = py_str_byte_len(mode)
    index: int = 0
    base: int = 114
    plus: int = 0
    binary: int = 0
    while index < count:
        char: int = load_i8(data, index)
        if char == 114 or char == 119 or char == 97 or char == 120:
            base = char
        elif char == 43:
            plus = 1
        elif char == 98:
            binary = 1
        index = index + 1
    store_i8(output, 0, base)
    index = 1
    if binary:
        store_i8(output, index, 98)
        index = index + 1
    if plus:
        store_i8(output, index, 43)
        index = index + 1
    store_i8(output, index, 0)
    return index


def _file_raise_errno(code: int, filename_slot) -> int:
    slots = stack_alloc(_FILE_COUNT * _FILE_BYTES)
    memset(slots, 0, _FILE_COUNT * _FILE_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_file_owned_map"), slots)
    if not ptr_is_null(filename_slot):
        # Copy from the caller's authoritative input slot before allocating.
        # This owner preserves the exact str/bytes filename through cleanup.
        if pcc_gc_root_copy_borrowed(
                ptr_add(slots, _FILE_ERRNO_FILENAME * _FILE_BYTES), filename_slot) < 0:
            _file_error(19, cstr("file error could not retain its filename"))
    message = stack_alloc(256)
    code = pcc_errno_public(code)
    pcc_errno_message_into(code, message, 256)
    count: int = 0
    while count < 255 and load_i8(message, count) != 0:
        count = count + 1
    if not py_err_occurred():
        kind: int = pcc_errno_exception_kind(code)
        store_ptr(slots, _FILE_ERRNO_EXCEPTION * _FILE_BYTES, py_exc_new(kind, message))
    if not py_err_occurred() and _file_adopt(slots, _FILE_ERRNO_EXCEPTION) == 0:
        store_ptr(slots, _FILE_ERRNO_NUMBER * _FILE_BYTES, py_int_from_i64(code))
        if _file_adopt(slots, _FILE_ERRNO_NUMBER) == 0:
            store_ptr(slots, _FILE_ERRNO_MESSAGE * _FILE_BYTES, py_str_new(message, count))
            if _file_adopt(slots, _FILE_ERRNO_MESSAGE) == 0:
                store_ptr(slots, _FILE_ERRNO_ARGS * _FILE_BYTES, py_tuple_new(2))
                _file_adopt(slots, _FILE_ERRNO_ARGS)
        if not py_err_occurred():
            exception = load_ptr(slots, _FILE_ERRNO_EXCEPTION * _FILE_BYTES)
            number = load_ptr(slots, _FILE_ERRNO_NUMBER * _FILE_BYTES)
            text = load_ptr(slots, _FILE_ERRNO_MESSAGE * _FILE_BYTES)
            args = load_ptr(slots, _FILE_ERRNO_ARGS * _FILE_BYTES)
            py_tuple_set_item(args, 0, number)
            py_tuple_set_item(args, 1, text)
            py_obj_setattr(exception, cstr("errno"), number)
            if not py_err_occurred():
                py_obj_setattr(exception, cstr("strerror"), text)
            if not py_err_occurred() and not ptr_is_null(filename_slot):
                py_obj_setattr(exception, cstr("filename"),
                    load_ptr(slots, _FILE_ERRNO_FILENAME * _FILE_BYTES))
            if not py_err_occurred():
                py_obj_setattr(exception, cstr("args"), args)
            if not py_err_occurred():
                py_incref(exception)
                py_raise_owned(exception)
    py_tls_exc_swap_slot(ptr_add(slots, _FILE_ERROR * _FILE_BYTES))
    index: int = _FILE_ERRNO_FILENAME
    while index >= _FILE_ERRNO_EXCEPTION:
        _file_drop(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(slots, _FILE_ERROR * _FILE_BYTES))
    pcc_gc_frame_leave(slots)
    return -1


def _file_message_append(message, length: int, text, count: int) -> int:
    if count > 120:
        count = 120
    memcpy(ptr_add(message, length), text, count)
    return length + count


def _file_message_int(message, length: int, number: int) -> int:
    value = py_int_from_i64(number)
    text = py_obj_str(value)
    if ptr_is_null(text) == 0:
        length = _file_message_append(message, length, py_str_utf8(text), py_str_byte_len(text))
        py_decref(text)
    py_decref(value)
    return length


def _file_number_error(kind: int, head, number: int, tail) -> int:
    """An error whose message shows ``number`` between two texts."""
    message = stack_alloc(300)
    length: int = _file_message_append(message, 0, head, strlen(head))
    length = _file_message_int(message, length, number)
    length = _file_message_append(message, length, tail, strlen(tail))
    store_i8(message, length, 0)
    return _file_error(kind, message)


def _file_message_type(message, length: int, value) -> int:
    name = py_obj_type_name(value)
    if ptr_is_null(name):
        return length
    length = _file_message_append(message, length, py_str_utf8(name), py_str_byte_len(name))
    py_decref(name)
    return length


def _file_fspath_type_error(value, result) -> int:
    # CPython: "expected str, bytes or os.PathLike object, not float", and for
    # a bad result "expected Bad.__fspath__() to return str or bytes, not int".
    message = stack_alloc(400)
    length: int = 0
    if ptr_is_null(result):
        prefix = cstr("expected str, bytes or os.PathLike object, not ")
        length = _file_message_append(message, length, prefix, strlen(prefix))
        length = _file_message_type(message, length, value)
    else:
        prefix = cstr("expected ")
        length = _file_message_append(message, length, prefix, strlen(prefix))
        length = _file_message_type(message, length, value)
        middle = cstr(".__fspath__() to return str or bytes, not ")
        length = _file_message_append(message, length, middle, strlen(middle))
        length = _file_message_type(message, length, result)
    store_i8(message, length, 0)
    return _file_error(3, message)


def _file_mode_type_error(value) -> int:
    message = stack_alloc(400)
    prefix = cstr("open() argument 'mode' must be str, not ")
    length: int = _file_message_append(message, 0, prefix, strlen(prefix))
    if _file_is_none(value) != 0:
        length = _file_message_append(message, length, cstr("None"), 4)
    else:
        length = _file_message_type(message, length, value)
    store_i8(message, length, 0)
    return _file_error(3, message)


@c_abi_export("pcc_file_newline_argument")
def _file_newline_argument(value, label) -> int:
    """The newline mode for a ``newline`` argument, which ``label`` names in
    a TypeError; -1 with the error set."""
    if _file_is_none(value) != 0:
        return 0
    if is_tagged_int(value) != 0 or _type_of(value) != PY_TYPE_STR:
        py_raise_type_named_error(label, value, cstr(""))
        return -1
    if _file_text_is(value, cstr(""), 0) != 0:
        return _FILE_NEWLINE_KEPT
    if _file_text_is(value, cstr("\n"), 1) != 0:
        return _FILE_NEWLINE_LF
    if _file_text_is(value, cstr("\r"), 1) != 0:
        return _FILE_NEWLINE_CR
    if _file_text_is(value, cstr("\r\n"), 2) != 0:
        return _FILE_NEWLINE_CRLF
    message = stack_alloc(200)
    prefix = cstr("illegal newline value: ")
    length: int = _file_message_append(message, 0, prefix, strlen(prefix))
    length = _file_message_append(message, length, py_str_utf8(value), py_str_byte_len(value))
    store_i8(message, length, 0)
    return _file_error(2, message)


def _file_subclass_text(value):
    """BORROW the exact str or bytes an instance of a str or bytes subclass
    holds; NULL for any other object, an exact str or bytes included."""
    if ptr_is_null(value) or is_tagged_int(value):
        return null()
    tag: int = _type_of(value)
    if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES:
        return null()
    text = py_str_payload(value)
    if ptr_is_null(text):
        text = py_bytes_payload(value)
    return text


def _file_fspath_body(slots) -> int:
    value = load_ptr(slots, _FILE_FIRST * _FILE_BYTES)
    text = _file_subclass_text(value)
    if not ptr_is_null(text):
        py_incref(text)
        store_ptr(slots, _FILE_RESULT * _FILE_BYTES, text)
        return _file_adopt(slots, _FILE_RESULT)
    if not ptr_is_null(value) and not is_tagged_int(value):
        tag: int = _type_of(value)
        if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES:
            py_incref(value)
            store_ptr(slots, _FILE_RESULT * _FILE_BYTES, value)
            return _file_adopt(slots, _FILE_RESULT)
    # os.fspath performs special-method lookup on the type, bypassing an
    # instance's __getattribute__/__getattr__ and same-named instance field.
    handled = stack_alloc(_FILE_BYTES)
    store_i64(handled, 0, 0)
    if py_obj_special_call_slots(ptr_add(slots, _FILE_FIRST * _FILE_BYTES),
            cstr("__fspath__"), null(), null(),
            ptr_add(slots, _FILE_RESULT * _FILE_BYTES), handled) != 0:
        return -1
    if load_i64(handled, 0) == 0:
        return _file_fspath_type_error(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), null())
    if _file_adopt(slots, _FILE_RESULT) != 0:
        return -1
    result = load_ptr(slots, _FILE_RESULT * _FILE_BYTES)
    if is_tagged_int(result) or (_type_of(result) != PY_TYPE_STR and _type_of(result) != PY_TYPE_BYTES):
        return _file_fspath_type_error(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), result)
    return 0


def _file_is_descriptor(path) -> int:
    """Whether the first operand of ``open`` is an integer."""
    if is_tagged_int(path):
        return 1
    if ptr_is_null(path):
        return 0
    tag: int = _type_of(path)
    return 1 if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL else 0


def _file_text_length(value) -> int:
    """The UTF-8 length of an opening argument's text, or -1 without one."""
    if _file_is_none(value) != 0 or is_tagged_int(value):
        return -1
    if _type_of(value) == PY_TYPE_STR:
        return py_str_byte_len(value)
    if _type_of(value) == PY_TYPE_BYTES:
        return load_i64(value, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    return -1


def _file_text_copy(opened, at: int, field: int, value, length: int) -> int:
    store_i64(opened, field, length)
    if length <= 0:
        return at
    if _type_of(value) == PY_TYPE_STR:
        memcpy(ptr_add(opened, at), py_str_utf8(value), length)
    else:
        memcpy(ptr_add(opened, at), ptr_add(value, PYBYTESOBJECT_DATA_OFFSET), length)
    return at + length


def _file_opened_texts(name, mode, encoding, errors):
    """Keep what the file's attributes repeat; NULL with MemoryError."""
    name_length: int = _file_text_length(name)
    mode_length: int = _file_text_length(mode)
    encoding_length: int = _file_text_length(encoding)
    errors_length: int = _file_text_length(errors)
    total: int = _FILE_OPENED_TEXT
    if name_length > 0:
        total = total + name_length
    if mode_length > 0:
        total = total + mode_length
    if encoding_length > 0:
        total = total + encoding_length
    if errors_length > 0:
        total = total + errors_length
    opened = malloc(total)
    if ptr_is_null(opened):
        _file_error(19, cstr("cannot allocate file object"))
        return null()
    name_is_bytes: int = 0
    if name_length >= 0 and _type_of(name) == PY_TYPE_BYTES:
        name_is_bytes = 1
    store_i64(opened, _FILE_OPENED_NAME_IS_BYTES, name_is_bytes)
    at: int = _file_text_copy(opened, _FILE_OPENED_TEXT, _FILE_OPENED_NAME, name, name_length)
    at = _file_text_copy(opened, at, _FILE_OPENED_MODE, mode, mode_length)
    at = _file_text_copy(opened, at, _FILE_OPENED_ENCODING, encoding, encoding_length)
    _file_text_copy(opened, at, _FILE_OPENED_ERRORS, errors, errors_length)
    return opened


@c_abi_export("pcc_file_set_opened")
def pcc_file_set_opened(file, name, encoding, errors) -> int:
    """Change what the file's attributes repeat: each of the three that is
    not NULL replaces the old text. -1 with MemoryError."""
    mode = _file_opened_text(file, _FILE_OPENED_MODE)
    old_name = _file_opened_text(file, _FILE_OPENED_NAME)
    old_encoding = _file_opened_text(file, _FILE_OPENED_ENCODING)
    old_errors = _file_opened_text(file, _FILE_OPENED_ERRORS)
    opened = null()
    if py_err_occurred() == 0:
        opened = _file_opened_texts(
            old_name if ptr_is_null(name) else name, mode,
            old_encoding if ptr_is_null(encoding) else encoding,
            old_errors if ptr_is_null(errors) else errors)
    py_decref(mode)
    py_decref(old_name)
    py_decref(old_encoding)
    py_decref(old_errors)
    if ptr_is_null(opened):
        return -1
    free(load_ptr(file, _FILE_OPENED))
    store_ptr(file, _FILE_OPENED, opened)
    return 0


@c_abi_export("pcc_file_copy_opened")
def pcc_file_copy_opened(file):
    """What the file below ``file`` repeats: the same name and mode."""
    if ptr_is_null(load_ptr(file, _FILE_OPENED)):
        return null()
    name = _file_opened_text(file, _FILE_OPENED_NAME)
    mode = _file_opened_text(file, _FILE_OPENED_MODE)
    opened = null()
    if py_err_occurred() == 0:
        opened = _file_opened_texts(name, mode, null(), null())
    py_decref(name)
    py_decref(mode)
    return opened


def _file_opened_text(file, field: int):
    """The text ``open`` was given for ``field``, a new str or bytes; NULL
    without an exception when there was none."""
    opened = load_ptr(file, _FILE_OPENED)
    if ptr_is_null(opened):
        return null()
    length: int = load_i64(opened, field)
    if length < 0:
        return null()
    at: int = _FILE_OPENED_TEXT
    before: int = 0
    while before < field:
        if load_i64(opened, before) > 0:
            at = at + load_i64(opened, before)
        before = before + 8
    if field == _FILE_OPENED_NAME and load_i64(opened, _FILE_OPENED_NAME_IS_BYTES) != 0:
        return py_bytes_new(ptr_add(opened, at), length)
    return py_str_new(ptr_add(opened, at), length)


def _file_mode_has(opened, letter: int) -> int:
    """Whether the mode ``open`` was given has this letter."""
    if ptr_is_null(opened):
        return 0
    at: int = _FILE_OPENED_TEXT
    if load_i64(opened, _FILE_OPENED_NAME) > 0:
        at = at + load_i64(opened, _FILE_OPENED_NAME)
    end: int = at + load_i64(opened, _FILE_OPENED_MODE)
    while at < end:
        if (load_i8(opened, at) & 255) == letter:
            return 1
        at = at + 1
    return 0


def _file_mode_attribute(file):
    """``mode``: as given for a text file, and the raw file's own spelling
    for a binary one."""
    if _file_std_fd_plus1(file) != 0:
        return py_str_new(cstr("rb") if _file_std_fd_plus1(file) == 1 else cstr("wb"),
                          1 + _file_binary(file))
    if _file_binary(file) == 0:
        return _file_opened_text(file, _FILE_OPENED_MODE)
    opened = load_ptr(file, _FILE_OPENED)
    if ptr_is_null(opened):
        return null()
    text = stack_alloc(4)
    letter: int = 114
    if _file_mode_has(opened, 120) != 0:
        letter = 120
    elif _file_mode_has(opened, 97) != 0:
        letter = 97
    elif _file_mode_has(opened, 119) != 0:
        letter = 119
    store_i8(text, 0, letter)
    store_i8(text, 1, 98)
    size: int = 2
    if _file_mode_has(opened, 43) != 0:
        store_i8(text, 2, 43)
        size = 3
    return py_str_new(text, size)


def _file_attribute(file, name):
    """The attributes of a file but its methods, as NEW objects; NULL without
    an exception for any other name."""
    metadata: int = load_i64(file, 32)
    standard: int = _file_std_fd_plus1(file)
    if strcmp(name, cstr("closed")) == 0:
        if (metadata & _FILE_DETACHED) != 0:
            return _file_detached_error(file)
        return py_bool_from_bit(_file_is_closed(file))
    if strcmp(name, cstr("name")) == 0:
        if (metadata & _FILE_DETACHED) != 0:
            return _file_detached_error(file)
        lower = _file_lower(file)
        if ptr_is_null(lower) == 0:
            return py_obj_getattr(lower, name)
        if _file_has_dict(file) != 0 and (metadata & _FILE_RAW) != 0:
            return pcc_file_dict_value(file, name)
        return _file_name(file)
    if _file_binary(file) != 0:
        if strcmp(name, cstr("mode")) == 0:
            if (metadata & _FILE_DETACHED) != 0:
                return _file_detached_error(file)
            return _file_mode_attribute(file)
        if (metadata & _FILE_RAW) != 0:
            if strcmp(name, cstr("closefd")) == 0:
                return py_bool_from_bit(
                    0 if standard != 0 or (metadata & _FILE_KEEPS_DESCRIPTOR) != 0 else 1)
            return null()
        if strcmp(name, cstr("raw")) == 0:
            return _file_layer_or_none(file)
        return null()
    if strcmp(name, cstr("mode")) == 0:
        if _file_has_dict(file) != 0:
            return pcc_file_dict_value(file, name)
        return _file_mode_attribute(file)
    if strcmp(name, cstr("buffer")) == 0:
        return _file_layer_or_none(file)
    if strcmp(name, cstr("encoding")) == 0:
        value = _file_opened_text(file, _FILE_OPENED_ENCODING)
        if ptr_is_null(value) == 0 or py_err_occurred() != 0:
            return value
        return py_str_new(cstr("utf-8"), 5)
    if strcmp(name, cstr("errors")) == 0:
        value = _file_opened_text(file, _FILE_OPENED_ERRORS)
        if ptr_is_null(value) == 0 or py_err_occurred() != 0:
            return value
        if standard == 3:
            return py_str_new(cstr("backslashreplace"), 16)
        if standard != 0:
            return py_str_new(cstr("surrogateescape"), 15)
        return py_str_new(cstr("strict"), 6)
    if strcmp(name, cstr("newlines")) == 0:
        if (metadata & _FILE_DETACHED) != 0:
            return _file_detached_error(file)
        state = load_ptr(file, 40)
        return pcc_file_newlines(0 if ptr_is_null(state) else load_i64(state, _FILE_NEWLINES_SEEN) & 7)
    if strcmp(name, cstr("line_buffering")) == 0:
        return py_bool_from_bit(1 if (metadata & _FILE_LINE_BUFFERED) != 0 else 0)
    if strcmp(name, cstr("write_through")) == 0:
        return py_bool_from_bit(1 if (metadata & _FILE_WRITE_THROUGH) != 0 else 0)
    return null()


def _file_name(file):
    metadata: int = load_i64(file, 32)
    standard: int = _file_std_fd_plus1(file)
    if (metadata & _FILE_DESCRIPTOR_NAME) != 0:
        return py_int_from_i64(metadata >> _FILE_DESCRIPTOR_SHIFT)
    if standard == 1:
        return py_str_new(cstr("<stdin>"), 7)
    if standard != 0:
        return py_str_new(cstr("<stdout>") if standard == 2 else cstr("<stderr>"), 8)
    return _file_opened_text(file, _FILE_OPENED_NAME)


def _file_layer_or_none(file):
    if (load_i64(file, 32) & _FILE_DETACHED) != 0:
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    return pcc_file_layer(file)


def _file_opener_flags(mode) -> int:
    """The os.open flags io.FileIO gives an opener for ``mode``, as in
    CPython's Modules/_io/fileio.c, with O_CLOEXEC; Linux, Darwin or, with
    O_BINARY and O_NOINHERIT, Windows values."""
    platform: int = load_i8(target_sys_platform(), 0)
    creat: int = 64
    trunc: int = 512
    excl: int = 128
    append: int = 1024
    flags: int = 524288
    if (platform == 100 or platform == 105):
        creat = 512
        trunc = 1024
        excl = 2048
        append = 8
        flags = 16777216
    elif platform == 119:
        creat = 256
        excl = 1024
        append = 8
        flags = 32896
    data = py_str_utf8(mode)
    count: int = py_str_byte_len(mode)
    readable: int = 0
    writable: int = 0
    index: int = 0
    while index < count:
        letter: int = load_i8(data, index) & 255
        if letter == 114:  # r
            readable = 1
        elif letter == 119:  # w
            writable = 1
            flags = flags | creat | trunc
        elif letter == 120:  # x
            writable = 1
            flags = flags | excl | creat
        elif letter == 97:  # a
            writable = 1
            flags = flags | append | creat
        elif letter == 43:  # +
            readable = 1
            writable = 1
        index = index + 1
    if readable != 0 and writable != 0:
        return flags | 2  # O_RDWR
    if readable != 0:
        return flags  # O_RDONLY
    return flags | 1  # O_WRONLY


def _file_opener_arguments(slots, path, mode) -> int:
    """RESULT becomes ``(path, flags)``, the arguments of open()'s opener."""
    flags: int = _file_opener_flags(mode)
    _file_drop(slots, _FILE_TEMP)
    store_ptr(slots, _FILE_TEMP * _FILE_BYTES, py_int_from_i64(flags))
    if _file_adopt(slots, _FILE_TEMP) != 0:
        return -1
    arguments = py_tuple_new(2)
    if ptr_is_null(arguments):
        return _file_error(19, cstr("cannot allocate the opener arguments"))
    py_tuple_set_item(arguments, 0, path)
    py_tuple_set_item(arguments, 1, load_ptr(slots, _FILE_TEMP * _FILE_BYTES))
    _file_drop(slots, _FILE_RESULT)
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, arguments)
    return 0


def _file_is_directory(descriptor: int) -> int:
    fields = stack_alloc(160)
    if fstat_fields(descriptor, fields) != 0:
        return 0
    return 1 if (load_i64(fields, 0) & 61440) == 16384 else 0


def _file_open_body(slots, descriptor_mode: int = 0, buffering: int = -1) -> int:
    opener_check: int = 0
    if descriptor_mode == _FILE_OPENER_CHECK:
        opener_check = 1
        descriptor_mode = 0
    path = load_ptr(slots, _FILE_FIRST * _FILE_BYTES)
    if descriptor_mode == 0 and _file_is_descriptor(path) != 0:
        # open(3) adopts descriptor 3 and closes it with the file.
        descriptor_mode = _FILE_FDOPEN_OWNED
    # io.open resolves any other path object through os.fspath and reports
    # the converted str/bytes as OSError.filename; RESULT owns it until the
    # native open has used its bytes.
    path_slot: int = _FILE_FIRST
    converted: int = 0
    if descriptor_mode == 0 and not is_tagged_int(path):
        path_tag: int = -1 if ptr_is_null(path) else _type_of(path)
        if (path_tag != PY_TYPE_STR and path_tag != PY_TYPE_BYTES
                and path_tag != PY_TYPE_INT and path_tag != PY_TYPE_BOOL):
            if _file_fspath_body(slots) != 0:
                return -1
            converted = 1
            if ptr_is_null(_file_subclass_text(load_ptr(slots, _FILE_FIRST * _FILE_BYTES))):
                path_slot = _FILE_RESULT
            path = load_ptr(slots, _FILE_RESULT * _FILE_BYTES)
    mode = load_ptr(slots, _FILE_SECOND * _FILE_BYTES)
    path_data = null()
    path_count: int = 0
    descriptor: int = -1
    if descriptor_mode != 0:
        if ptr_is_null(path) or (_type_of(path) != PY_TYPE_INT and _type_of(path) != PY_TYPE_BOOL):
            return _file_error(3, cstr("invalid fd type: expected integer"))
        overflow = stack_alloc(4)
        store_i32(overflow, 0, 0)
        descriptor = py_int_to_i64(path, overflow)
        if py_err_occurred():
            return -1
        # io.open considers only C-int-range integers to be descriptors.
        if load_i32(overflow, 0) != 0 or descriptor < -2147483648 or descriptor > 2147483647:
            return _file_error(3, cstr("expected str, bytes or os.PathLike object, not int"))
        if descriptor < 0:
            return _file_error(2, cstr("negative file descriptor"))
    elif not ptr_is_null(path) and not is_tagged_int(path) and _type_of(path) == PY_TYPE_BYTES:
        path_data = ptr_add(path, PYBYTESOBJECT_DATA_OFFSET)
        path_count = load_i64(path, PYBYTESOBJECT_BYTE_LEN_OFFSET)
        index: int = 0
        while index < path_count:
            if load_i8(path_data, index) == 0:
                return _file_error(2, cstr("embedded null byte"))
            index = index + 1
    else:
        if _file_validate_cstr(path, cstr("native open path must be str or bytes")) != 0:
            return -1
        path_data = py_str_utf8(path)
    if ptr_is_null(mode):
        store_ptr(slots, _FILE_TEMP * _FILE_BYTES, py_str_new(cstr("r"), 1))
        if _file_adopt(slots, _FILE_TEMP) != 0:
            return -1
        mode = load_ptr(slots, _FILE_TEMP * _FILE_BYTES)
    if is_tagged_int(mode) or _type_of(mode) != PY_TYPE_STR:
        return _file_mode_type_error(mode)
    if _file_validate_cstr(mode, cstr("open() argument 'mode' must be str")) != 0:
        return -1
    if _file_validate_mode(mode) != 0:
        return -1
    binary: int = _mode_is_binary(mode)
    encoding = load_ptr(slots, _FILE_ENCODING * _FILE_BYTES)
    errors = load_ptr(slots, _FILE_ERRORS * _FILE_BYTES)
    newline = load_ptr(slots, _FILE_NEWLINE * _FILE_BYTES)
    if binary != 0:
        if _file_is_none(encoding) == 0:
            return _file_error(2, cstr("binary mode doesn't take an encoding argument"))
        if _file_is_none(errors) == 0:
            return _file_error(2, cstr("binary mode doesn't take an errors argument"))
        if _file_is_none(newline) == 0:
            return _file_error(2, cstr("binary mode doesn't take a newline argument"))
    if _file_mode_has_access(mode) != 0:
        return -1
    if opener_check != 0:
        # io.open checks the rest after FileIO has opened the file.
        return _file_opener_arguments(slots, path, mode)
    if buffering == 0 and binary == 0:
        return _file_error(2, cstr("can't have unbuffered text I/O"))
    newline_mode: int = _file_newline_argument(
        newline, cstr("open() argument 'newline' must be str or None, not "))
    if newline_mode < 0:
        return -1
    codec: int = 0
    policy: int = 0
    signature: int = 0
    if _file_is_none(encoding) == 0 and _file_text_is(encoding, cstr("locale"), 6) != 0:
        # The locale's encoding is UTF-8 here, as in CPython's UTF-8 mode.
        encoding = global_load_ptr("py_None")
        store_ptr(slots, _FILE_ENCODING * _FILE_BYTES, encoding)
    if _file_is_none(encoding) == 0:
        codec = py_text_codec_id(encoding)
        if py_err_occurred() != 0:
            return _file_open_linked(slots, mode, descriptor_mode, buffering, converted)
        if codec == 5:
            codec = 0
            signature = _FILE_SIGNATURE
    if _file_is_none(errors) == 0:
        policy = py_text_error_id(errors)
        if py_err_occurred() != 0:
            return -1
    if policy < 0 or policy == 7:
        # A handler without native code runs in the linked codecs.
        opener = pcc_file_linked_function(cstr("_open_text"))
        if ptr_is_null(opener) == 0:
            py_decref(opener)
            return _file_open_linked(slots, mode, descriptor_mode, buffering, converted)
        if policy < 0:
            policy = 8
    access: int = _mode_access_bits(mode)
    mode_data = stack_alloc(8)
    mode_length: int = _file_native_mode(mode, mode_data)
    opened = _file_opened_texts(path, mode, load_ptr(slots, _FILE_ENCODING * _FILE_BYTES),
                                load_ptr(slots, _FILE_ERRORS * _FILE_BYTES))
    if ptr_is_null(opened):
        return -1
    fp = null()
    out = null()
    if descriptor_mode == 0:
        # "e": no child process inherits the descriptor.
        store_i8(mode_data, mode_length, 101)
        store_i8(mode_data, mode_length + 1, 0)
        # A FIFO has no end to talk to until another thread opens it.
        entered: int = pcc_thread_blocking_enter(frame_address())
        descriptor = pcc_stdio_open_path(path_data, mode_data)
        pcc_file_blocking_leave(entered)
        if descriptor >= 0:
            fp = pcc_stdio_opened(descriptor, mode_data)
        if ptr_is_null(fp) == 0 and _file_is_directory(fileno(fp)) != 0:
            # The system opens a directory for reading.
            fclose(fp)
            free(opened)
            return _file_raise_errno(21, ptr_add(slots, path_slot * _FILE_BYTES))
        if ptr_is_null(fp) == 0 and pcc_stdio_set_buffering(fp, buffering) != 0:
            fclose(fp)
            free(opened)
            return _file_error(19, cstr("cannot allocate file buffer"))
    else:
        if _file_is_directory(descriptor) != 0:
            free(opened)
            return _file_raise_errno(21, ptr_add(slots, path_slot * _FILE_BYTES))
        # An unsuccessful fdopen never consumes the caller's descriptor.
        # Finish managed allocation/rooting before native FILE adoption.
        out = pcc_gc_alloc(_FILE_SIZE, PY_TYPE_FILE, 0)
        if ptr_is_null(out):
            free(opened)
            return _file_error(19, cstr("cannot allocate file object"))
        memset(ptr_add(out, 16), 0, _FILE_SIZE - 16)
        # From here the file object owns the texts.
        store_ptr(out, _FILE_OPENED, opened)
        store_ptr(slots, _FILE_RESULT * _FILE_BYTES, out)
        if _file_adopt(slots, _FILE_RESULT) != 0:
            return -1
        fp = pcc_stdio_fdopen(descriptor, mode_data,
                             1 if descriptor_mode == _FILE_FDOPEN_OWNED else 0, buffering)
    if ptr_is_null(fp):
        # Snapshot errno before any allocation, formatting or owner release.
        code: int = pcc_errno_get()
        if descriptor_mode != 0:
            return _file_raise_errno(code, null())
        free(opened)
        return _file_raise_errno(code, ptr_add(slots, path_slot * _FILE_BYTES))
    if descriptor_mode == 0:
        if converted != 0:
            _file_drop(slots, _FILE_RESULT)
        out = pcc_gc_alloc(_FILE_SIZE, PY_TYPE_FILE, 0)
        if ptr_is_null(out):
            fclose(fp)
            free(opened)
            return _file_error(19, cstr("cannot allocate file object"))
        memset(ptr_add(out, 16), 0, _FILE_SIZE - 16)
        store_ptr(out, _FILE_OPENED, opened)
    else:
        out = load_ptr(slots, _FILE_RESULT * _FILE_BYTES)
    store_ptr(out, 16, fp)
    store_i32(out, 28, binary)
    metadata: int = (access | (codec << 10) | (policy << 12) | signature
                     | (newline_mode << _FILE_NEWLINE_SHIFT))
    if binary != 0:
        if buffering == 0:
            metadata = metadata | _FILE_RAW
    elif buffering == 1 or buffering < 0 and (access & 512) != 0 and isatty(fileno(fp)) != 0:
        metadata = metadata | _FILE_LINE_BUFFERED
    if descriptor_mode == _FILE_FDOPEN_BORROWED:
        metadata = metadata | _FILE_KEEPS_DESCRIPTOR
    if descriptor_mode != 0:
        metadata = metadata | _FILE_DESCRIPTOR_NAME | (descriptor << _FILE_DESCRIPTOR_SHIFT)
    store_i64(out, 32, metadata)
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, out)
    # Its layers and its attributes can lead back to it.
    py_gc_track(out)
    if descriptor_mode != 0:
        return 0
    return _file_adopt(slots, _FILE_RESULT)


@c_abi_export("pcc_file_linked_function")
def pcc_file_linked_function(name):
    """A function of ``_io``, a NEW reference, or NULL without an exception
    when the program holds no ``_io``."""
    module = py_linked_module_import(cstr("_io"))
    if ptr_is_null(module):
        return null()
    function = py_obj_getattr(module, name)
    py_decref(module)
    return function


def _file_open_linked(slots, mode, descriptor_mode: int, buffering: int, converted: int) -> int:
    """Open a text file whose codec or error handler only the linked library
    has. The pending error, if any, stands when there is no such library."""
    py_tls_exc_swap_slot(ptr_add(slots, _FILE_ERROR * _FILE_BYTES))
    opener = pcc_file_linked_function(cstr("_open_text"))
    if py_err_occurred() != 0:
        return -1
    py_tls_exc_swap_slot(ptr_add(slots, _FILE_ERROR * _FILE_BYTES))
    if ptr_is_null(opener):
        return -1
    py_clear_exception()
    letters = stack_alloc(4)
    _file_native_mode(mode, letters)
    binary_mode = stack_alloc(8)
    store_i8(binary_mode, 0, load_i8(letters, 0))
    store_i8(binary_mode, 1, 98)
    size: int = 2
    if load_i8(letters, 1) != 0:
        store_i8(binary_mode, 2, 43)
        size = 3
    mode_text = py_str_new(binary_mode, size)
    path_slot: int = _FILE_FIRST
    if converted != 0 and ptr_is_null(load_ptr(slots, _FILE_RESULT * _FILE_BYTES)) == 0:
        path_slot = _FILE_RESULT
    binary = _file_guarded(
        load_ptr(slots, path_slot * _FILE_BYTES), mode_text, null(), null(), null(),
        descriptor_mode, -1 if buffering == 1 else buffering)
    py_decref(mode_text)
    if ptr_is_null(binary):
        py_decref(opener)
        return -1
    arguments = py_tuple_new(6)
    if ptr_is_null(arguments):
        py_decref(opener)
        py_decref(binary)
        return _file_error(19, cstr("cannot allocate file object"))
    lines: int = 1 if buffering == 1 else 0
    if buffering < 0 and isatty(fileno(load_ptr(binary, 16))) != 0:
        lines = 1
    line_buffering = py_bool_from_bit(lines)
    none = global_load_ptr("py_None")
    encoding = load_ptr(slots, _FILE_ENCODING * _FILE_BYTES)
    errors = load_ptr(slots, _FILE_ERRORS * _FILE_BYTES)
    newline = load_ptr(slots, _FILE_NEWLINE * _FILE_BYTES)
    py_tuple_set_item(arguments, 0, binary)
    py_tuple_set_item(arguments, 1, mode)
    py_tuple_set_item(arguments, 2, line_buffering)
    py_tuple_set_item(arguments, 3, none if ptr_is_null(encoding) else encoding)
    py_tuple_set_item(arguments, 4, none if ptr_is_null(errors) else errors)
    py_tuple_set_item(arguments, 5, none if ptr_is_null(newline) else newline)
    py_decref(line_buffering)
    py_decref(binary)
    result = py_obj_call(opener, arguments, null())
    py_decref(opener)
    py_decref(arguments)
    _file_drop(slots, _FILE_RESULT)
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, result)
    return _file_adopt(slots, _FILE_RESULT)


# A read, and a write that the stream's buffer cannot take, may block until
# another thread of the program uses the other end of a pipe. A collection on
# a third thread must not wait for that: it has stopped the thread that would
# do so. The memory is C's, or a caller holds the object it belongs to, and no
# object moves while a thread is in such a call.
def _stream_write(data, count: int, fp) -> int:
    """How many of ``count`` bytes the stream took."""
    if ptr_is_null(load_ptr(fp, abi_constant("stdio.file.buffer_offset"))) == 0 and count <= load_i64(
            fp, abi_constant("stdio.file.buffer_capacity_offset")) - load_i64(
            fp, abi_constant("stdio.file.buffer_length_offset")):
        return fwrite(data, 1, count, fp)
    entered: int = pcc_thread_blocking_enter(frame_address())
    wrote: int = fwrite(data, 1, count, fp)
    pcc_file_blocking_leave(entered)
    return wrote


def _stream_flush(fp) -> int:
    if load_i64(fp, abi_constant("stdio.file.buffer_length_offset")) == 0:
        return fflush(fp)
    entered: int = pcc_thread_blocking_enter(frame_address())
    status: int = fflush(fp)
    pcc_file_blocking_leave(entered)
    return status


def _stream_read(target, count: int, fp) -> int:
    entered: int = pcc_thread_blocking_enter(frame_address())
    received: int = fread(target, 1, count, fp)
    pcc_file_blocking_leave(entered)
    return received


def _file_interrupted() -> int:
    """Between a call that a signal ended and its repetition: the signal's
    Python handler runs now, not after the data that the call waits for
    (PEP 475). -1 when the handler raised."""
    pcc_thread_safepoint()
    if py_signal_poll() != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _file_seek_code(position: int) -> int:
    """The errno of a seek_file() that failed."""
    if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105):
        return pcc_errno_get()
    return 0 - position


def _file_receive_direct(fp, target, size: int) -> int:
    """One read of the stream: its byte count, 0 at the end of the file, -1
    with the error set, or -2 when a non-blocking descriptor has nothing. A
    read that a signal interrupts starts again."""
    while True:
        # The stream's error flag outlives the call that set it, for example
        # a failed seek on a pipe; errno tells whether this read failed.
        pcc_errno_set(0)
        received: int = _stream_read(target, size, fp)
        if received > 0 or ferror(fp) == 0:
            return received
        code: int = pcc_errno_get()
        if code == 0:
            return 0
        if code == 11 and load_i8(target_sys_platform(), 0) == 108:
            return -2
        if code == 35 and (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105):
            return -2
        if code != 4:
            return _file_raise_errno(code, null())
        if _file_interrupted() != 0:
            return -1


@c_abi_export("pcc_file_ahead")
def _file_ahead(file) -> int:
    """How many bytes a binary file has read that no caller has had yet."""
    if _file_binary(file) == 0:
        return 0
    state = load_ptr(file, 40)
    if ptr_is_null(state):
        return 0
    return load_i64(state, _FILE_LENGTH) - load_i64(state, _FILE_POSITION)


def _file_source(file):
    """BORROW the file whose waiting bytes come before the stream's: a text
    file's buffer once it has one, else the file itself."""
    if _file_binary(file) == 0:
        lower = _file_lower(file)
        if ptr_is_null(lower) == 0:
            return lower
    return file


@c_abi_export("pcc_file_receive")
def _file_receive(file, target, size: int) -> int:
    """Up to ``size`` of the file's next bytes, from those that wait or else
    from one read; results as of _file_receive_direct."""
    source = _file_source(file)
    waiting: int = _file_ahead(source)
    if waiting <= 0:
        return _file_receive_direct(load_ptr(file, 16), target, size)
    if size > waiting:
        size = waiting
    state = load_ptr(source, 40)
    position: int = load_i64(state, _FILE_POSITION)
    memcpy(target, ptr_add(load_ptr(state, _FILE_DECODED), position), size)
    store_i64(state, _FILE_POSITION, position + size)
    return size


def _file_receive_text(file, target, size: int) -> int:
    received: int = _file_receive(file, target, size)
    if received == -2:
        return _file_raise_errno(
            35 if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105) else 11, null())
    return received


@c_abi_export("pcc_file_fill")
def _file_fill(file, size: int) -> int:
    """Read ahead once, at most ``size`` bytes, when nothing waits."""
    state = load_ptr(file, 40)
    if ptr_is_null(state):
        state = malloc(_FILE_STATE_SIZE)
        if ptr_is_null(state):
            return _file_error(19, cstr("cannot allocate file input buffer"))
        memset(state, 0, _FILE_STATE_SIZE)
        store_ptr(file, 40, state)
    data = load_ptr(state, _FILE_DECODED)
    if ptr_is_null(data):
        data = malloc(_FILE_READ_AHEAD)
        if ptr_is_null(data):
            return _file_error(19, cstr("cannot allocate file input buffer"))
        store_ptr(state, _FILE_DECODED, data)
    received: int = _file_receive_direct(load_ptr(file, 16), data, size)
    store_i64(state, _FILE_POSITION, 0)
    store_i64(state, _FILE_LENGTH, received if received > 0 else 0)
    return received


def _file_buffered_bytes(data, count: int):
    """NEW bytes with ``count`` bytes of a file's buffer. The allocation can
    collect, and a finalizer can read or close the file, so it gets a copy."""
    if count <= 512:
        short = stack_alloc(512)
        memcpy(short, data, count)
        return py_bytes_new(short, count)
    copy = malloc(count)
    if ptr_is_null(copy):
        _file_error(19, cstr("cannot allocate file read result"))
        return null()
    memcpy(copy, data, count)
    out = py_bytes_new(copy, count)
    free(copy)
    return out


@c_abi_export("pcc_file_take")
def _file_take(file, limit: int):
    """At most ``limit`` of the bytes that wait, as NEW bytes."""
    waiting: int = _file_ahead(file)
    if waiting <= 0:
        return py_bytes_new(cstr(""), 0)
    if limit > waiting:
        limit = waiting
    state = load_ptr(file, 40)
    position: int = load_i64(state, _FILE_POSITION)
    store_i64(state, _FILE_POSITION, position + limit)
    return _file_buffered_bytes(ptr_add(load_ptr(state, _FILE_DECODED), position), limit)


@c_abi_export("pcc_file_synchronize")
def _file_synchronize(file) -> int:
    """Move the stream back over the bytes that wait, as a write or a change
    of position needs. What a pipe has given stays. -1 with the error set."""
    waiting: int = _file_ahead(file)
    if waiting <= 0:
        return 0
    if seek_file(fileno(load_ptr(file, 16)), 0, 1) < 0:
        return 0
    if fseeko(load_ptr(file, 16), 0 - waiting, 1) != 0:
        return _file_raise_errno(pcc_errno_get(), null())
    state = load_ptr(file, 40)
    store_i64(state, _FILE_POSITION, 0)
    store_i64(state, _FILE_LENGTH, 0)
    return 0


def _file_reads_ahead(file) -> int:
    """Whether a binary file may take more from the stream than it was asked
    for, which a raw file may not."""
    return 1 if (load_i64(file, 32) & _FILE_RAW) == 0 else 0


@c_abi_export("pcc_file_forget")
def _file_clear_decoder(file) -> None:
    state = load_ptr(file, 40)
    if ptr_is_null(state) == 0:
        store_ptr(file, 40, null())
        free(load_ptr(state, _FILE_DECODED))
        free(load_ptr(state, _FILE_MAP))
        free(state)


def _file_skip_signature(file, state) -> None:
    """Read past the signature; other first bytes stay for the decoder."""
    head = stack_alloc(4)
    count: int = 0
    while count < 3:
        received: int = _file_receive(file, ptr_add(head, count), 3 - count)
        if received <= 0:
            # The read that follows reports an error of the stream.
            py_clear_exception()
            break
        count = count + received
    store_i64(state, _FILE_RAW_OFFSET, count)
    if (count == 3 and (load_i8(head, 0) & 255) == 239
            and (load_i8(head, 1) & 255) == 187 and (load_i8(head, 2) & 255) == 191):
        store_i64(state, _FILE_LOGICAL_OFFSET, 3)
        return
    if count < 3 and count > 0 and (load_i8(head, 0) & 255) == 239:
        if count == 1 or (load_i8(head, 1) & 255) == 187:
            # The whole file is the start of a signature: CPython's decoder
            # waits for the rest and reports no text.
            return
    index: int = 0
    while index < count:
        store_i8(state, _FILE_TAIL + index, load_i8(head, index))
        index = index + 1
    store_i64(state, _FILE_TAIL_LENGTH, count)


def _file_write_signature(file) -> int:
    """Start an empty stream with the signature; -1 with the error set."""
    fp = load_ptr(file, 16)
    position: int = ftello(fp)
    if position == 0 and _file_mode_has(load_ptr(file, _FILE_OPENED), 97) != 0:
        # An appending file starts writing at its end.
        position = seek_file(fileno(fp), 0, 2)
    if position != 0:
        return 0
    head = stack_alloc(4)
    store_i8(head, 0, 239)
    store_i8(head, 1, 187)
    store_i8(head, 2, 191)
    if _stream_write(head, 3, fp) != 3:
        return _file_write_failed()
    return 0


def _file_write_failed() -> int:
    code: int = pcc_errno_get()
    if code != 0:
        return _file_raise_errno(code, null())
    return _file_error(14, cstr("file write failed"))


def _file_decoder(file):
    state = load_ptr(file, 40)
    if ptr_is_null(state):
        state = malloc(_FILE_STATE_SIZE)
        if ptr_is_null(state):
            _file_error(19, cstr("cannot allocate file decoder"))
            return null()
        memset(state, 0, _FILE_STATE_SIZE)
        # A failed ftell poisons the owned FILE error flag (notably on
        # pipes). Probe the descriptor directly, leaving FILE state intact.
        fp = load_ptr(file, 16)
        if (load_i64(file, 32) & 512) != 0:
            if _stream_flush(fp) != 0:
                free(state)
                _file_write_failed()
                return null()
        position: int = seek_file(fileno(fp), 0, 1) - _file_ahead(_file_source(file))
        if position < 0:
            position = 0
        store_i64(state, _FILE_RAW_OFFSET, position)
        store_i64(state, _FILE_LOGICAL_OFFSET, position)
        store_ptr(file, 40, state)
        if position == 0 and (load_i64(file, 32) & _FILE_SIGNATURE) != 0:
            _file_skip_signature(file, state)
    return state


def _file_text_width(data, at: int) -> int:
    first: int = load_i8(data, at) & 255
    if first < 128:
        return 1
    if first < 224:
        return 2
    if first < 240:
        return 3
    return 4


def _file_text_fill(file, state) -> int:
    if load_i64(state, _FILE_EOF) != 0:
        return 0
    free(load_ptr(state, _FILE_DECODED))
    free(load_ptr(state, _FILE_MAP))
    store_ptr(state, _FILE_DECODED, null())
    store_ptr(state, _FILE_MAP, null())
    store_i64(state, _FILE_LENGTH, 0)
    store_i64(state, _FILE_POSITION, 0)
    raw = malloc(8196)
    if ptr_is_null(raw):
        return _file_error(19, cstr("cannot allocate file input buffer"))
    previous: int = load_i64(state, _FILE_TAIL_LENGTH)
    index: int = 0
    while index < previous:
        store_i8(raw, index, load_i8(state, _FILE_TAIL + index))
        index = index + 1
    origin: int = load_i64(state, _FILE_RAW_OFFSET) - previous
    received: int = _file_receive_text(file, ptr_add(raw, previous), 8192)
    if received < 0:
        free(raw)
        return -1
    total: int = previous + received
    store_i64(state, _FILE_RAW_OFFSET, origin + total)
    final: int = 1 if received == 0 else 0
    return _file_decode_chunk(file, state, raw, total, origin, final)


def _file_note_newlines(state, text, count: int, final: int, no_cr: int) -> None:
    """Add the line ends of the next ``count`` bytes to those that
    ``newlines`` reports. ``no_cr`` says that no byte is a carriage return."""
    seen: int = load_i64(state, _FILE_NEWLINES_SEEN)
    index: int = 0
    if no_cr != 0 and (seen & 8) == 0:
        while (seen & 1) == 0 and index < count:
            if load_i8(text, index) == 10:
                seen = seen | 1
            index = index + 1
        store_i64(state, _FILE_NEWLINES_SEEN, seen)
        return
    while index < count:
        byte: int = load_i8(text, index)
        if byte == 10:
            seen = (seen | (4 if (seen & 8) != 0 else 1)) & 7
        else:
            if (seen & 8) != 0:
                seen = (seen | 2) & 7
            if byte == 13:
                seen = seen | 8
        index = index + 1
    if final != 0 and (seen & 8) != 0:
        seen = (seen | 2) & 7
    store_i64(state, _FILE_NEWLINES_SEEN, seen)


def _file_raw_text_kind(raw, total: int, folds: int) -> int:
    """0: contains a CR to fold, 1: ASCII, 2: with non-ASCII.

    The malloc buffer is aligned. Each word read is wholly inside the
    received bytes. Repeated byte masks are independent of byte order;
    the unsigned 32-bit word, subtraction and complements fit in i64.
    """
    index: int = 0
    ascii_only: int = 1
    while index <= total - 4:
        word: int = load_i32(raw, index) & 4294967295
        if (word & 2155905152) != 0:
            ascii_only = 0
        if folds != 0:
            cr: int = word ^ 218959117
            if ((cr - 16843009) & ~cr & 2155905152) != 0:
                return 0
        index = index + 4
    while index < total:
        byte: int = load_i8(raw, index) & 255
        if byte == 13 and folds != 0:
            return 0
        if byte >= 128:
            ascii_only = 0
        index = index + 1
    return 1 if ascii_only != 0 else 2


def _file_adopt_affine_chunk(state, raw, length: int, tail: int, final: int) -> int:
    # A nonempty decoded buffer with a NULL map now denotes a byte-for-byte
    # decoded prefix. At every complete codepoint boundary its raw offset is
    # RAW_OFFSET - TAIL_LENGTH - LENGTH + POSITION. The tail has already
    # been copied into state (or is empty); keep the raw allocation under
    # the existing decoded-buffer owner, never both owners at once.
    if length == 0:
        free(raw)
        raw = null()
    store_ptr(state, _FILE_DECODED, raw)
    store_ptr(state, _FILE_MAP, null())
    store_i64(state, _FILE_LENGTH, length)
    store_i64(state, _FILE_POSITION, 0)
    store_i64(state, _FILE_TAIL_LENGTH, tail)
    store_i64(state, _FILE_EOF, final)
    return length


def _file_decode_chunk(file, state, raw, total: int, origin: int, final: int) -> int:
    codec: int = _file_encoding(file)
    raw_kind: int = 0
    mode: int = _file_newline_mode(file)
    folds: int = 1 if mode == 0 else 0
    # UTF-8, ASCII and Latin-1 have the same ASCII prefix. No CR may be
    # waiting from a previous chunk; otherwise universal-newline folding
    # must run even if today's bytes contain only LF.
    if (codec <= 2 and total <= 1152921504606846973
            and load_i64(state, _FILE_PENDING_CR) == 0):
        raw_kind = _file_raw_text_kind(raw, total, folds)
    if mode <= _FILE_NEWLINE_KEPT:
        # In all of these codecs the bytes 10 and 13 are the line ends.
        tail: int = load_i64(state, _FILE_TAIL_LENGTH)
        _file_note_newlines(state, ptr_add(raw, tail), total - tail, final,
                            1 if folds != 0 and raw_kind != 0 else 0)
    if raw_kind == 1:
        return _file_adopt_affine_chunk(state, raw, total, 0, final)
    decoded = stack_alloc(24)
    spans = stack_alloc(24)
    memset(spans, 0, 24)
    status: int = py_text_decode_buffer_spans(
        raw, total, codec, _file_errors(file), final, decoded, spans)
    records = load_ptr(spans, _TEXT_SPANS_RECORDS)
    if status != 0:
        free(records)
        free(raw)
        # The bytes have been consumed by the OS even when decoding fails.
        store_i64(state, _FILE_TAIL_LENGTH, 0)
        return -1
    consumed: int = load_i64(decoded, 16)
    remaining: int = total - consumed
    index = 0
    while index < remaining:
        store_i8(state, _FILE_TAIL + index, load_i8(raw, consumed + index))
        index = index + 1
    store_i64(state, _FILE_TAIL_LENGTH, remaining)
    text = load_ptr(decoded, 0)
    count: int = load_i64(decoded, 8)
    if count > 1152921504606846973:
        free(records)
        free(text)
        free(raw)
        return _file_error(15, cstr("text file buffer is too large"))
    # Under UTF-8 the decoder copies each accepted codepoint verbatim.
    # No span means no ignored/replaced/expanded input; no raw CR and no
    # pending CR mean the universal-newline stage is also an identity.
    # An incomplete final prefix is still retained in the state's tail.
    if (raw_kind == 2 and codec == 0 and count == consumed
            and load_i64(spans, _TEXT_SPANS_COUNT) == 0):
        free(records)
        free(text)
        return _file_adopt_affine_chunk(state, raw, consumed, remaining, final)
    output = malloc(count + 2)
    offsets = malloc((count + 2) * 8)
    if ptr_is_null(output) or ptr_is_null(offsets):
        free(output)
        free(offsets)
        free(records)
        free(text)
        free(raw)
        return _file_error(19, cstr("cannot allocate text file buffer"))
    # Decoded characters copy their input, except error-handler units, whose
    # input extents come from the decoder's span list.
    single_byte: int = 1 if _file_encoding(file) != 0 else 0
    span_count: int = load_i64(spans, _TEXT_SPANS_COUNT)
    span_index: int = 0
    unit_end: int = 0
    unit_raw_start: int = 0
    unit_raw_end: int = 0
    unit_chars: int = 0
    source: int = 0
    position: int = 0
    used: int = 0
    pending_cr: int = load_i64(state, _FILE_PENDING_CR)
    cr_offset: int = load_i64(state, _FILE_CR_OFFSET)
    while position < count:
        width: int = _file_text_width(text, position)
        first: int = load_i8(text, position) & 255
        while span_index < span_count and load_i64(records, span_index * _TEXT_SPAN_BYTES + _TEXT_SPAN_OUT_START) == position:
            span = ptr_add(records, span_index * _TEXT_SPAN_BYTES)
            span_index = span_index + 1
            if load_i64(span, _TEXT_SPAN_OUT_LENGTH) == 0:
                # Ignored input is consumed before the next character.
                source = load_i64(span, _TEXT_SPAN_RAW_END)
            else:
                unit_end = position + load_i64(span, _TEXT_SPAN_OUT_LENGTH)
                unit_raw_start = source
                unit_raw_end = load_i64(span, _TEXT_SPAN_RAW_END)
                unit_chars = 0
        end: int = 0
        if position < unit_end:
            unit_chars = unit_chars + 1
            if position + width < unit_end:
                end = (origin + unit_raw_start) | (unit_chars << _FILE_COOKIE_SKIP_SHIFT)
            else:
                source = unit_raw_end
                end = origin + source
        else:
            source = source + (1 if single_byte != 0 else width)
            end = origin + source
        if pending_cr != 0:
            store_i8(output, used, 10)
            store_i64(offsets, used * 8, end if first == 10 else cr_offset)
            used = used + 1
            pending_cr = 0
            if first == 10:
                position = position + 1
                continue
        if first == 13 and folds != 0:
            pending_cr = 1
            cr_offset = end
        else:
            index = 0
            while index < width:
                store_i8(output, used, load_i8(text, position + index))
                store_i64(offsets, used * 8, end)
                used = used + 1
                index = index + 1
        position = position + width
    if final != 0 and pending_cr != 0:
        store_i8(output, used, 10)
        store_i64(offsets, used * 8, cr_offset)
        used = used + 1
        pending_cr = 0
    store_i64(state, _FILE_PENDING_CR, pending_cr)
    store_i64(state, _FILE_CR_OFFSET, cr_offset)
    store_i64(state, _FILE_EOF, final)
    store_ptr(state, _FILE_DECODED, output)
    store_ptr(state, _FILE_MAP, offsets)
    store_i64(state, _FILE_LENGTH, used)
    free(records)
    free(text)
    free(raw)
    return used


def _file_text_fill_all(file, state) -> int:
    free(load_ptr(state, _FILE_DECODED))
    free(load_ptr(state, _FILE_MAP))
    store_ptr(state, _FILE_DECODED, null())
    store_ptr(state, _FILE_MAP, null())
    store_i64(state, _FILE_LENGTH, 0)
    store_i64(state, _FILE_POSITION, 0)
    capacity: int = 8192
    raw = malloc(capacity)
    if ptr_is_null(raw):
        return _file_error(19, cstr("cannot allocate file input buffer"))
    total: int = load_i64(state, _FILE_TAIL_LENGTH)
    index: int = 0
    while index < total:
        store_i8(raw, index, load_i8(state, _FILE_TAIL + index))
        index = index + 1
    origin: int = load_i64(state, _FILE_RAW_OFFSET) - total
    while True:
        if capacity - total < 4096:
            if capacity > 4611686018427387903:
                free(raw)
                return _file_error(15, cstr("file read result is too large"))
            capacity = capacity * 2
            grown = realloc(raw, capacity)
            if ptr_is_null(grown):
                free(raw)
                return _file_error(19, cstr("cannot grow file input buffer"))
            raw = grown
        received: int = _file_receive_text(file, ptr_add(raw, total), capacity - total)
        if received < 0:
            free(raw)
            return -1
        total = total + received
        if received == 0:
            break
    store_i64(state, _FILE_RAW_OFFSET, origin + total)
    return _file_decode_chunk(file, state, raw, total, origin, 1)


def _file_read_body(file, limit: int, line: int):
    if (load_i64(file, 32) & 256) == 0 and (_file_binary(file) != 0 or _file_is_closed(file) == 0):
        if (load_i64(file, 32) & (_FILE_RAW | _FILE_DETACHED)) == 0:
            pcc_file_unsupported(cstr("read") if _file_binary(file) != 0 else cstr("not readable"))
            return null()
    checked = _file_open_for(file, cstr("readline of closed file") if line != 0 else cstr("read of closed file"))
    if ptr_is_null(checked):
        return null()
    if (load_i64(file, 32) & 256) == 0:
        pcc_file_unsupported(cstr("File not open for reading"))
        return null()
    if _file_binary(file) != 0:
        if (load_i64(file, 32) & 512) != 0 and _stream_flush(load_ptr(file, 16)) != 0:
            # What was written comes before what is read next.
            _file_raise_errno(pcc_errno_get(), null())
            return null()
        if line != 0:
            return _file_binary_readline(file, limit)
        if limit < 0:
            return pcc_file_read_all(file)
        return _file_binary_read(file, limit)
    state = _file_decoder(file)
    if ptr_is_null(state):
        return null()
    return _file_read_text(file, state, limit, line)


def _file_line_end(data, at: int, length: int, mode: int, previous: int) -> int:
    """Where the line that goes on at ``at`` ends, just after its line end,
    or -1 when the text before ``length`` does not end it. ``previous`` is the
    character before ``at`` in the same line."""
    if mode == 0 or mode == _FILE_NEWLINE_LF:
        while at < length:
            if load_i8(data, at) == 10:
                return at + 1
            at = at + 1
        return -1
    while at < length:
        byte: int = load_i8(data, at)
        if mode == _FILE_NEWLINE_KEPT:
            if previous == 13:
                # A lone carriage return ended the line before this byte.
                return at + 1 if byte == 10 else at
            if byte == 10:
                return at + 1
        elif mode == _FILE_NEWLINE_CR:
            if byte == 13:
                return at + 1
        elif byte == 10 and previous == 13:
            return at + 1
        previous = byte
        at = at + 1
    return -1


def _file_text_advance(state, position: int) -> None:
    """The caller has had the decoded text before ``position``."""
    store_i64(state, _FILE_POSITION, position)
    offsets = load_ptr(state, _FILE_MAP)
    if ptr_is_null(offsets):
        logical: int = (
            load_i64(state, _FILE_RAW_OFFSET)
            - load_i64(state, _FILE_TAIL_LENGTH)
            - load_i64(state, _FILE_LENGTH)
            + position
        )
        store_i64(state, _FILE_LOGICAL_OFFSET, logical)
    else:
        store_i64(state, _FILE_LOGICAL_OFFSET, load_i64(offsets, (position - 1) * 8))


def _file_read_text(file, state, limit: int, line: int):
    mode: int = _file_newline_mode(file)
    result = null()
    capacity: int = 0
    used: int = 0
    characters: int = 0
    stop: int = 0
    # As in _file_buffered_bytes, the string gets a copy of the decoded text.
    short_text = stack_alloc(512)
    while stop == 0 and (limit < 0 or characters < limit):
        position: int = load_i64(state, _FILE_POSITION)
        length: int = load_i64(state, _FILE_LENGTH)
        if position >= length:
            if load_i64(state, _FILE_EOF) != 0:
                break
            count: int = 0
            if limit < 0 and line == 0:
                count = _file_text_fill_all(file, state)
            else:
                count = _file_text_fill(file, state)
            if count < 0:
                free(result)
                return null()
            if count == 0:
                continue
            position = 0
            length = load_i64(state, _FILE_LENGTH)
        data = load_ptr(state, _FILE_DECODED)
        end: int = length
        if line != 0:
            previous: int = 0
            if used > 0:
                previous = load_i8(result, used - 1)
            end = _file_line_end(data, position, length, mode, previous)
            if end >= 0:
                stop = 1
            else:
                end = length
        if limit >= 0:
            # Decoded text is valid UTF-8 and ends at a whole character.
            at: int = position
            while at < end and characters < limit:
                at = at + _file_text_width(data, at)
                characters = characters + 1
            if at < end:
                stop = 1
            end = at
        width: int = end - position
        if width <= 0:
            continue
        if used == 0 and width <= 512 and (stop != 0 or limit >= 0 and characters >= limit
                                           or end == length and load_i64(state, _FILE_EOF) != 0):
            memcpy(short_text, ptr_add(data, position), width)
            _file_text_advance(state, end)
            return py_str_new(short_text, width)
        if used + width > capacity:
            if capacity > 4611686018427387903:
                free(result)
                _file_error(15, cstr("file read result is too large"))
                return null()
            capacity = capacity * 2
            if capacity < used + width:
                capacity = used + width
            grown = realloc(result, capacity)
            if ptr_is_null(grown):
                free(result)
                _file_error(19, cstr("cannot allocate file read result"))
                return null()
            result = grown
        memcpy(ptr_add(result, used), ptr_add(data, position), width)
        used = used + width
        _file_text_advance(state, end)
    if ptr_is_null(result):
        return py_str_new(cstr(""), 0)
    output = py_str_new(result, used)
    free(result)
    return output


def _file_ends_line(encoded, count: int) -> int:
    """Whether ``count`` encoded bytes hold a line feed or carriage return."""
    index: int = 0
    while index < count:
        byte: int = load_i8(encoded, PYBYTESOBJECT_DATA_OFFSET + index)
        if byte == 10 or byte == 13:
            return 1
        index = index + 1
    return 0


def _file_write_translated(file, encoded, count: int, line_end, line_end_length: int) -> int:
    """Write encoded text with each line feed as ``line_end``; -1 with the
    error set."""
    fp = load_ptr(file, 16)
    data = ptr_add(encoded, PYBYTESOBJECT_DATA_OFFSET)
    position: int = 0
    while position < count:
        end: int = position
        while end < count and load_i8(data, end) != 10:
            end = end + 1
        if end > position and _stream_write(ptr_add(data, position), end - position, fp) != end - position:
            return _file_write_failed()
        if end < count and _stream_write(line_end, line_end_length, fp) != line_end_length:
            return _file_write_failed()
        position = end + 1
    return 0


def _file_write_raw(slots, data, count: int) -> int:
    """One write to the descriptor: how much it took, or None when a
    non-blocking descriptor takes nothing."""
    fd: int = fileno(load_ptr(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), 16))
    wrote: int = 0
    while count > 0:
        entered: int = pcc_thread_blocking_enter(frame_address())
        wrote = write(fd, data, count)
        pcc_file_blocking_leave(entered)
        if wrote >= 0:
            break
        code: int = _file_seek_code(wrote)
        if code == (35 if (load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105) else 11):
            none = global_load_ptr("py_None")
            py_incref(none)
            store_ptr(slots, _FILE_RESULT * _FILE_BYTES, none)
            return 0
        if code != 4:
            return _file_raise_errno(code, null())
        if _file_interrupted() != 0:
            return -1
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, py_int_from_i64(wrote))
    return _file_adopt(slots, _FILE_RESULT)


def _file_write_binary(slots) -> int:
    file = load_ptr(slots, _FILE_FIRST * _FILE_BYTES)
    value = load_ptr(slots, _FILE_SECOND * _FILE_BYTES)
    metadata: int = load_i64(file, 32)
    if (metadata & (512 | _FILE_RAW)) == 0:
        pcc_file_unsupported(cstr("write"))
        return -1
    if _file_bytes_like(value) == 0:
        py_raise_type_named_error(cstr("a bytes-like object is required, not '"), value, cstr("'"))
        return -1
    if ptr_is_null(_file_open_for(file, cstr("write to closed file"))):
        return -1
    if (metadata & 512) == 0:
        pcc_file_unsupported(cstr("File not open for writing"))
        return -1
    store_ptr(slots, _FILE_TEMP * _FILE_BYTES, py_bytes_from_obj(value))
    if _file_adopt(slots, _FILE_TEMP) != 0:
        return -1
    encoded = load_ptr(slots, _FILE_TEMP * _FILE_BYTES)
    count: int = load_i64(encoded, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    if (metadata & _FILE_RAW) != 0:
        return _file_write_raw(slots, ptr_add(encoded, PYBYTESOBJECT_DATA_OFFSET), count)
    if _file_synchronize(file) != 0:
        return -1
    pcc_errno_set(0)
    if count > 0 and _stream_write(ptr_add(encoded, PYBYTESOBJECT_DATA_OFFSET), count, load_ptr(file, 16)) != count:
        return _file_write_failed()
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, py_int_from_i64(count))
    return _file_adopt(slots, _FILE_RESULT)


def _file_write_body(slots) -> int:
    file = load_ptr(slots, _FILE_FIRST * _FILE_BYTES)
    if _file_binary(file) != 0:
        return _file_write_binary(slots)
    text = load_ptr(slots, _FILE_SECOND * _FILE_BYTES)
    if (load_i64(file, 32) & _FILE_DETACHED) != 0:
        _file_detached_error(file)
        return -1
    if ptr_is_null(text) or is_tagged_int(text) or _type_of(text) != PY_TYPE_STR:
        text = _file_str_payload(slots, text)
        if ptr_is_null(text):
            return -1
    if ptr_is_null(_checked_open_file(file)):
        return -1
    if (load_i64(file, 32) & 512) == 0:
        pcc_file_unsupported(cstr("not writable"))
        return -1
    store_ptr(slots, _FILE_TEMP * _FILE_BYTES, py_text_encode_ids(text, _file_encoding(file), _file_errors(file)))
    if _file_adopt(slots, _FILE_TEMP) != 0:
        return -1
    if _file_synchronize(_file_source(file)) != 0:
        return -1
    pcc_errno_set(0)
    if (load_i64(file, 32) & _FILE_SIGNATURE) != 0 and _file_write_signature(file) != 0:
        return -1
    encoded = load_ptr(slots, _FILE_TEMP * _FILE_BYTES)
    count: int = load_i64(encoded, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    mode: int = _file_newline_mode(file)
    if mode == _FILE_NEWLINE_CR:
        if _file_write_translated(file, encoded, count, cstr("\r"), 1) != 0:
            return -1
    elif mode == _FILE_NEWLINE_CRLF or mode == 0 and load_i8(target_sys_platform(), 0) == 119:
        if _file_write_translated(file, encoded, count, cstr("\r\n"), 2) != 0:
            return -1
    elif count > 0:
        if _stream_write(ptr_add(encoded, PYBYTESOBJECT_DATA_OFFSET), count, load_ptr(file, 16)) != count:
            return _file_write_failed()
    if (load_i64(file, 32) & _FILE_LINE_BUFFERED) != 0 and _file_ends_line(encoded, count) != 0:
        if _stream_flush(load_ptr(file, 16)) != 0:
            return _file_write_failed()
    _file_clear_decoder(file)
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, py_int_from_i64(py_str_len(text)))
    return _file_adopt(slots, _FILE_RESULT)


def _file_str_payload(slots, value):
    """BORROW the text of an instance of a str subclass; else NULL with
    TextIOWrapper.write's TypeError."""
    text = null()
    if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:
        text = py_str_payload(value)
    if ptr_is_null(text) != 0 and py_err_occurred() == 0:
        py_raise_argument_error(cstr("write() argument must be str, not "), value)
    return text


def _file_readlines_body(slots, hint: int) -> int:
    """All lines, or, for a positive ``hint``, those until so many characters
    were read."""
    file = load_ptr(slots, _FILE_FIRST * _FILE_BYTES)
    if ptr_is_null(_checked_open_file(file)):
        return -1
    total: int = 0
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, py_list_new(0))
    if _file_adopt(slots, _FILE_RESULT) != 0:
        return -1
    while True:
        store_ptr(slots, _FILE_TEMP * _FILE_BYTES, py_file_readline(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), -1))
        if _file_adopt(slots, _FILE_TEMP) != 0:
            return -1
        line = load_ptr(slots, _FILE_TEMP * _FILE_BYTES)
        length: int = py_str_byte_len(line) if _type_of(line) == PY_TYPE_STR else load_i64(line, PYBYTESOBJECT_BYTE_LEN_OFFSET)
        if length == 0:
            return 0
        py_list_append(load_ptr(slots, _FILE_RESULT * _FILE_BYTES), line)
        if py_err_occurred() != 0:
            return -1
        total = total + (py_str_len(line) if _type_of(line) == PY_TYPE_STR else length)
        _file_drop(slots, _FILE_TEMP)
        if hint > 0 and total >= hint:
            return 0


def _file_restore_pending(slots, index: int) -> None:
    py_tls_exc_swap_slot(ptr_add(slots, index * _FILE_BYTES))


def _file_writelines_body(slots) -> int:
    if ptr_is_null(_checked_open_file(load_ptr(slots, _FILE_FIRST * _FILE_BYTES))):
        return -1
    store_ptr(slots, _FILE_TEMP * _FILE_BYTES, py_obj_iter(load_ptr(slots, _FILE_SECOND * _FILE_BYTES)))
    if _file_adopt(slots, _FILE_TEMP) != 0:
        return -1
    # The iterator now owns everything it needs. Reuse the independently
    # owned input slot for each item, and the result slot for each write.
    _file_drop(slots, _FILE_SECOND)
    while True:
        store_ptr(slots, _FILE_SECOND * _FILE_BYTES, py_obj_next(load_ptr(slots, _FILE_TEMP * _FILE_BYTES)))
        if ptr_is_null(load_ptr(slots, _FILE_SECOND * _FILE_BYTES)):
            if py_err_occurred() != 0:
                # Publish the pending exception in an owning slot before
                # class-cache construction can allocate.
                error_slot = ptr_add(slots, _FILE_ERRORS * _FILE_BYTES)
                py_tls_exc_swap_slot(error_slot)
                if _file_adopt(slots, _FILE_ERRORS) != 0:
                    _file_restore_pending(slots, _FILE_ERRORS)
                    return -1
                cls = py_exc_builtin_class(8)
                py_incref(cls)
                store_ptr(slots, _FILE_ENCODING * _FILE_BYTES, cls)
                if _file_adopt(slots, _FILE_ENCODING) != 0:
                    _file_restore_pending(slots, _FILE_ERRORS)
                    return -1
                exhausted: int = py_exc_matches(load_ptr(error_slot, 0), load_ptr(slots, _FILE_ENCODING * _FILE_BYTES))
                if exhausted == 0:
                    _file_restore_pending(slots, _FILE_ERRORS)
                    return -1
                _file_drop(slots, _FILE_ERRORS)
                py_clear_exception()
            none = global_load_ptr("py_None")
            py_incref(none)
            store_ptr(slots, _FILE_RESULT * _FILE_BYTES, none)
            return _file_adopt(slots, _FILE_RESULT)
        if _file_adopt(slots, _FILE_SECOND) != 0:
            return -1
        store_ptr(slots, _FILE_RESULT * _FILE_BYTES, py_file_write(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), load_ptr(slots, _FILE_SECOND * _FILE_BYTES)))
        if _file_adopt(slots, _FILE_RESULT) != 0:
            return -1
        _file_drop(slots, _FILE_RESULT)
        _file_drop(slots, _FILE_SECOND)


def _file_io_owner() -> int:
    current: int = py_virtual_thread_current_identity()
    return 0 - current if current != 0 else pcc_current_thread_id()


def _file_io_enter(file, leases) -> int:
    # The caller registers the zeroed three-slot owner frame before entry.
    # A native text -> buffer -> raw chain has at most three layers. Reject
    # unexpected native chains instead of proceeding with unprotected slots.
    # Each admitted identity is retained, so even a callback changing a lower
    # edge cannot turn retirement into a release of a different object.
    identity: int = _file_io_owner()
    pcc_py_gc_minor_graph_lock()
    current = file
    count: int = 0
    status: int = 0
    while ptr_is_null(current) == 0:
        if count == _FILE_IO_LAYERS or _type_of(current) != PY_TYPE_FILE:
            status = 2
            break
        mode: int = load_i32(current, _FILE_IO_CLOSE_PENDING)
        if mode != 0 and (mode != _FILE_LINKED_CLOSING or identity == 0
                or load_i64(current, _FILE_IO_CLOSE_OWNER) != identity):
            status = 1
            break
        active: int = load_i32(current, _FILE_IO_ACTIVE)
        if active >= 2147483647:
            status = 2
            break
        pcc_gc_store_root(ptr_add(leases, count * _FILE_BYTES), current)
        store_i32(current, _FILE_IO_ACTIVE, active + 1)
        current = _file_lower(current)
        count = count + 1
    pcc_py_gc_minor_graph_unlock()
    if status == 1:
        return _file_error(2, cstr("I/O operation on closed file"))
    if status != 0:
        return _file_error(19, cstr("invalid native file operation lease"))
    return 0


@c_abi_export("pcc_file_gc_linked_close")
def pcc_file_gc_linked_close(file, wrapper):
    """Reserve the actual native chain for the private linked close owner.

    Each layer retains the same wrapper while pending. This also covers a
    raw borrower which does not hold the wrapper or its upper buffer.
    """
    result = stack_alloc(8)
    store_ptr(result, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_file_io_one_map"), result)
    held = stack_alloc(8)
    store_ptr(held, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_file_io_one_map"), held)
    pcc_gc_store_root(held, wrapper)
    layers = stack_alloc(24)
    memset(layers, 0, 24)
    pcc_gc_frame_enter(global_addr("pcc_file_io_map"), layers)
    identity: int = _file_io_owner()
    pcc_py_gc_minor_graph_lock()
    current = file
    count: int = 0
    status: int = 0
    busy: int = 0
    running: int = 0
    while ptr_is_null(current) == 0:
        if count == _FILE_IO_LAYERS or _type_of(current) != PY_TYPE_FILE or _file_foreign(current) != 0:
            status = 2
            break
        pcc_gc_store_root(ptr_add(layers, count * _FILE_BYTES), current)
        count = count + 1
        mode: int = load_i32(current, _FILE_IO_CLOSE_PENDING)
        linked = load_ptr(current, _FILE_IO_LINKED)
        if mode == _FILE_LINKED_PENDING or mode == _FILE_LINKED_CLOSING:
            if ptr_eq(linked, wrapper) == 0:
                status = 2
                break
            if mode == _FILE_LINKED_CLOSING:
                running = 1
        elif mode != 0 or ptr_is_null(linked) == 0:
            status = 2
            break
        elif load_i32(current, 24) != 0 or (load_i64(current, 32) & _FILE_DETACHED) != 0:
            status = 1
            break
        if load_i32(current, _FILE_IO_ACTIVE) != 0:
            busy = 1
        current = _file_lower(current)
    if count == 0 or identity == 0:
        status = 2
    claimed: int = 0
    if status == 0 and running == 0:
        next_mode: int = _FILE_LINKED_PENDING if busy != 0 else _FILE_LINKED_CLOSING
        index: int = 0
        while index < count:
            current = load_ptr(layers, index * _FILE_BYTES)
            # Empty or the exact same existing wrapper. Retaining into an
            # empty owning slot cannot run a destructor under this lease.
            pcc_gc_store_ptr(current, ptr_add(current, _FILE_IO_LINKED), wrapper)
            store_i64(current, _FILE_IO_CLOSE_OWNER, identity if busy == 0 else 0)
            store_i32(current, _FILE_IO_CLOSE_PENDING, next_mode)
            index = index + 1
        if busy == 0:
            claimed = 1
    pcc_py_gc_minor_graph_unlock()
    if status == 2:
        _file_error(2, cstr("invalid linked native file close owner"))
    elif claimed != 0:
        # Exclusive logical close owner may flush/write the retained chain.
        # Other operations cannot enter it, including a different virtual
        # thread running on this carrier. Call outside the graph lease.
        store_ptr(result, 0, _file_foreign_call(wrapper, cstr("close"), 0, null(), null()))
        pcc_py_gc_minor_graph_lock()
        index: int = 0
        while index < count:
            current = load_ptr(layers, index * _FILE_BYTES)
            if (load_i32(current, _FILE_IO_CLOSE_PENDING) != _FILE_LINKED_CLOSING
                    or load_i64(current, _FILE_IO_CLOSE_OWNER) != identity
                    or load_i32(current, _FILE_IO_ACTIVE) != 0
                    or ptr_eq(load_ptr(current, _FILE_IO_LINKED), wrapper) == 0):
                pcc_platform_abort()
            # Transfer the layer's wrapper owner to the local cleanup count.
            # The registered wrapper hold stays live until every drop.
            store_ptr(current, _FILE_IO_LINKED, null())
            store_i64(current, _FILE_IO_CLOSE_OWNER, 0)
            store_i32(current, _FILE_IO_CLOSE_PENDING, 0)
            index = index + 1
        pcc_py_gc_minor_graph_unlock()
        index = 0
        while index < count:
            py_decref(wrapper)
            index = index + 1
    else:
        none = global_load_ptr("py_None")
        py_incref(none)
        store_ptr(result, 0, none)
    pending = stack_alloc(8)
    store_ptr(pending, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_file_io_one_map"), pending)
    py_tls_exc_swap_slot(pending)
    while count > 0:
        count = count - 1
        pcc_gc_store_root(ptr_add(layers, count * _FILE_BYTES), null())
    pcc_gc_store_root(held, null())
    py_clear_exception()
    py_tls_exc_swap_slot(pending)
    pcc_gc_frame_leave(pending)
    pcc_gc_frame_leave(layers)
    pcc_gc_frame_leave(held)
    pcc_gc_frame_leave(result)
    return pcc_gc_take_slot(result)


def _file_io_leave(leases) -> None:
    # Release the exact admitted owners as a batch. The final operation
    # claims any pending retirement without waiting for another thread.
    # Keep the pending bit set until close claims the resource, so new
    # operations cannot start in the interval before that close.
    pcc_py_gc_minor_graph_lock()
    count: int = 0
    ready: int = 0
    while count < _FILE_IO_LAYERS:
        file = load_ptr(leases, count * _FILE_BYTES)
        if ptr_is_null(file):
            break
        active: int = load_i32(file, _FILE_IO_ACTIVE) - 1
        store_i32(file, _FILE_IO_ACTIVE, active)
        mode: int = load_i32(file, _FILE_IO_CLOSE_PENDING)
        if active == 0 and (mode == 1 or mode == _FILE_LINKED_PENDING):
            ready = ready | (1 << count)
        count = count + 1
    pcc_py_gc_minor_graph_unlock()
    pending = stack_alloc(8)
    store_ptr(pending, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_file_io_one_map"), pending)
    py_tls_exc_swap_slot(pending)
    if ready != 0:
        linked = stack_alloc(8)
        store_ptr(linked, 0, null())
        pcc_gc_frame_enter(global_addr("pcc_file_io_one_map"), linked)
        index: int = 0
        while index < count:
            if (ready & (1 << index)) != 0:
                file = load_ptr(leases, index * _FILE_BYTES)
                pcc_py_gc_minor_graph_lock()
                mode = load_i32(file, _FILE_IO_CLOSE_PENDING)
                if mode == _FILE_LINKED_PENDING:
                    wrapper = load_ptr(file, _FILE_IO_LINKED)
                    if ptr_is_null(wrapper):
                        pcc_platform_abort()
                    pcc_gc_store_root(linked, wrapper)
                pcc_py_gc_minor_graph_unlock()
                if mode == 1:
                    _file_close(file, _FILE_GC_CLOSE)
                    py_err_report_unraisable(cstr("Exception ignored while finalizing file"), file)
                elif mode == _FILE_LINKED_PENDING and ptr_is_null(load_ptr(linked, 0)) == 0:
                    wrapper = load_ptr(linked, 0)
                    py_decref(_file_foreign_call(wrapper, cstr("_native_gc_close"), 0, null(), null()))
                    py_err_report_unraisable(cstr("Exception ignored while finalizing file"), wrapper)
                    pcc_gc_store_root(linked, null())
            index = index + 1
        pcc_gc_frame_leave(linked)
    # No heap release or close callback occurs under the admission lease.
    while count > 0:
        count = count - 1
        pcc_gc_store_root(ptr_add(leases, count * _FILE_BYTES), null())
    py_clear_exception()
    py_tls_exc_swap_slot(pending)
    pcc_gc_frame_leave(pending)


def _file_aux_guarded(file, operation: int, operand, first: int, second: int):
    result = stack_alloc(8)
    store_ptr(result, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_file_io_one_map"), result)
    leases = stack_alloc(24)
    memset(leases, 0, 24)
    pcc_gc_frame_enter(global_addr("pcc_file_io_map"), leases)
    if _file_io_enter(file, leases) == 0:
        if operation == 1:
            store_ptr(result, 0, _file_seek_body(file, first, second))
        elif operation == 2:
            store_ptr(result, 0, _file_tell_body(file))
        elif operation == 3:
            store_ptr(result, 0, _file_truncate_body(file, first))
        elif operation == 4:
            store_ptr(result, 0, _file_flush_body(file))
        elif operation == 5:
            store_ptr(result, 0, _file_fileno_body(file))
        elif operation == 6:
            store_ptr(result, 0, pcc_file_lower_operation(file, first, operand, second))
        elif operation == 7:
            if ptr_is_null(_file_descriptor_ready(file)) == 0:
                store_ptr(result, 0, py_bool_from_bit(isatty(fileno(load_ptr(file, 16)))))
        elif operation == 8:
            if ptr_is_null(_file_descriptor_ready(file)) == 0:
                store_ptr(result, 0, py_bool_from_bit(seek_file(fileno(load_ptr(file, 16)), 0, 1) >= 0))
    _file_io_leave(leases)
    pcc_gc_frame_leave(leases)
    pcc_gc_frame_leave(result)
    return pcc_gc_take_slot(result)


def _file_guarded(first, second, encoding, errors, newline, operation: int, limit: int):
    borrowed = stack_alloc(5 * _FILE_BYTES)
    store_ptr(borrowed, 0, first)
    store_ptr(borrowed, 8, second)
    store_ptr(borrowed, 16, encoding)
    store_ptr(borrowed, 24, errors)
    store_ptr(borrowed, 32, newline)
    pcc_gc_frame_enter(global_addr("pcc_file_borrowed_map"), borrowed)
    slots = stack_alloc(_FILE_COUNT * _FILE_BYTES)
    memset(slots, 0, _FILE_COUNT * _FILE_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_file_owned_map"), slots)
    index: int = 0
    status: int = 0
    while index < 5 and status == 0:
        if pcc_gc_root_copy_borrowed(ptr_add(slots, index * _FILE_BYTES), ptr_add(borrowed, index * _FILE_BYTES)) < 0:
            status = _file_error(19, cstr("file operation could not retain an input"))
        index = index + 1
    io_leases = stack_alloc(24)
    memset(io_leases, 0, 24)
    io_guard: int = 0
    if status == 0 and operation >= 1 and operation <= 5:
        pcc_gc_frame_enter(global_addr("pcc_file_io_map"), io_leases)
        io_guard = 1
        status = _file_io_enter(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), io_leases)
    if status == 0:
        if operation == 0:
            status = _file_open_body(slots, 0, limit)
        elif operation == _FILE_FDOPEN_OWNED or operation == _FILE_FDOPEN_BORROWED:
            status = _file_open_body(slots, operation, limit)
        elif operation == _FILE_DYNAMIC_METHOD:
            status = _file_method_body(slots)
        elif operation == _FILE_BOUND_METHOD:
            status = _file_bound_method_body(slots, limit)
        elif operation == _FILE_FSPATH:
            status = _file_fspath_body(slots)
        elif operation == _FILE_OPENER_CHECK:
            status = _file_open_body(slots, _FILE_OPENER_CHECK, limit)
        elif operation == 3:
            status = _file_write_body(slots)
        elif operation == 4:
            status = _file_readlines_body(slots, limit)
        elif operation == 5:
            status = _file_writelines_body(slots)
        else:
            store_ptr(slots, _FILE_RESULT * _FILE_BYTES, _file_read_body(load_ptr(slots, _FILE_FIRST * _FILE_BYTES), limit, 1 if operation == 2 else 0))
            status = _file_adopt(slots, _FILE_RESULT)
    result = ptr_add(slots, _FILE_RESULT * _FILE_BYTES)
    pending = ptr_add(slots, _FILE_ERROR * _FILE_BYTES)
    py_tls_exc_swap_slot(pending)
    if io_guard != 0:
        _file_io_leave(io_leases)
        pcc_gc_frame_leave(io_leases)
    memset(borrowed, 0, 5 * _FILE_BYTES)
    if status != 0:
        _file_drop(slots, _FILE_RESULT)
    index = _FILE_TEMP
    while index >= 0:
        _file_drop(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(pending)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


@c_abi_export("py_file_open_options")
def py_file_open_options(path, mode, encoding, errors, newline):
    return _file_guarded(path, mode, encoding, errors, newline, 0, -1)


@c_abi_export("py_file_open_buffered")
def py_file_open_buffered(path, mode, encoding, errors, newline, buffering: int):
    return _file_guarded(path, mode, encoding, errors, newline, 0, buffering)


@c_abi_export("py_file_fdopen_options")
def py_file_fdopen_options(descriptor, mode, encoding, errors, newline, closefd: int, buffering: int):
    operation: int = _FILE_FDOPEN_OWNED if closefd else _FILE_FDOPEN_BORROWED
    return _file_guarded(descriptor, mode, encoding, errors, newline, operation, buffering)


@c_abi_export("py_file_opener_arguments")
def py_file_opener_arguments(path, mode, encoding, errors, newline, buffering: int):
    """Check an open() of ``path`` as io.open does; NEW ``(path, flags)`` for
    its opener, the path after os.fspath."""
    return _file_guarded(path, mode, encoding, errors, newline, _FILE_OPENER_CHECK, buffering)


@c_abi_export("py_file_name_by_path")
def py_file_name_by_path(file, name) -> int:
    """Give a file opened on the descriptor an opener returned the path open()
    was given as its name; -1 with MemoryError."""
    if ptr_is_null(file):
        return 0
    if _type_of(file) != PY_TYPE_FILE:
        # The text layer that the linked library puts on a file.
        lower = py_obj_getattr(file, cstr("buffer"))
        if ptr_is_null(lower):
            return -1
        named: int = 0
        if _type_of(lower) == PY_TYPE_FILE:
            named = py_file_name_by_path(lower, name)
        py_decref(lower)
        return named
    if pcc_file_set_opened(file, name, null(), null()) != 0:
        return -1
    metadata: int = load_i64(file, 32) & ~_FILE_DESCRIPTOR_NAME
    store_i64(file, 32, metadata & 4294967295)
    return 0


@c_abi_export("py_file_fspath")
def py_file_fspath(path):
    return _file_guarded(path, null(), null(), null(), null(), _FILE_FSPATH, 0)


@c_abi_export("py_file_open")
def py_file_open(path, mode):
    return py_file_open_options(path, mode, null(), null(), null())


def _file_foreign(file) -> int:
    """Whether another object does the work of ``file``: the file is, for
    example, the text layer open() took from the linked library for its
    codec, or stands for one."""
    if ptr_is_null(file) != 0:
        return 0
    if _type_of(file) != PY_TYPE_FILE:
        return 1
    return 1 if (load_i64(file, 32) & _FILE_LIBRARY_TEXT) != 0 else 0


def _file_foreign_call(file, name, count: int, first, second):
    """``file.name(first, second)`` with the first ``count`` arguments."""
    if _type_of(file) == PY_TYPE_FILE:
        file = _file_lower(file)
    method = py_obj_getattr(file, name)
    if ptr_is_null(method):
        return null()
    arguments = py_tuple_new(count)
    if ptr_is_null(arguments):
        py_decref(method)
        return null()
    if count > 0:
        py_tuple_set_item(arguments, 0, first)
    if count > 1:
        py_tuple_set_item(arguments, 1, second)
    result = py_obj_call(method, arguments, null())
    py_decref(arguments)
    py_decref(method)
    return result


def _file_foreign_limit(file, name, limit: int):
    number = py_int_from_i64(limit)
    result = _file_foreign_call(file, name, 1, number, null())
    py_decref(number)
    return result


@c_abi_export("py_file_read_all")
def py_file_read_all(file):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("read"), 0, null(), null())
    return _file_guarded(file, null(), null(), null(), null(), 1, -1)


@c_abi_export("py_file_read")
def py_file_read(file, limit: int):
    if _file_foreign(file) != 0:
        return _file_foreign_limit(file, cstr("read"), limit)
    return _file_guarded(file, null(), null(), null(), null(), 1, limit)


@c_abi_export("py_file_readline")
def py_file_readline(file, limit: int):
    if _file_foreign(file) != 0:
        return _file_foreign_limit(file, cstr("readline"), limit)
    return _file_guarded(file, null(), null(), null(), null(), 2, limit)


@c_abi_export("py_file_write")
def py_file_write(file, text):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("write"), 1, text, null())
    return _file_guarded(file, text, null(), null(), null(), 3, 0)


@c_abi_export("pcc_file_read_all")
def pcc_file_read_all(file):
    """The rest of a readable binary file; None when a non-blocking
    descriptor has nothing yet."""
    capacity: int = 8192
    length: int = 0
    buf = malloc(capacity)
    if ptr_is_null(buf):
        _file_error(19, cstr("cannot allocate file read result"))
        return null()
    received: int = 1
    while received > 0:
        if capacity - length < 4096:
            grown = null()
            if capacity < 4611686018427387904:
                grown = realloc(buf, capacity * 2)
            if ptr_is_null(grown):
                free(buf)
                _file_error(19, cstr("cannot allocate file read result"))
                return null()
            buf = grown
            capacity = capacity * 2
        # A pipe or terminal returns less than asked before its end.
        received = _file_receive(file, ptr_add(buf, length), capacity - length)
        if received > 0:
            length = length + received
    out = null()
    if received == -2 and length == 0:
        out = global_load_ptr("py_None")
        py_incref(out)
    elif received != -1:
        out = py_bytes_new(buf, length)
    free(buf)
    return out


def _file_binary_read(file, limit: int):
    if limit <= _file_ahead(file):
        return _file_take(file, limit)
    raw: int = load_i64(file, 32) & _FILE_RAW
    buf = malloc(limit)
    if ptr_is_null(buf):
        _file_error(19, cstr("cannot allocate file read result"))
        return null()
    length: int = 0
    received: int = 1
    while received > 0 and length < limit:
        if (limit - length < _FILE_READ_AHEAD and _file_ahead(file) == 0
                and _file_reads_ahead(file) != 0):
            received = _file_fill(file, _FILE_READ_AHEAD)
            if received <= 0:
                break
        received = _file_receive(file, ptr_add(buf, length), limit - length)
        if received > 0:
            length = length + received
        if raw != 0:
            break
    out = null()
    if received == -2 and length == 0:
        out = global_load_ptr("py_None")
        py_incref(out)
    elif received != -1:
        out = py_bytes_new(buf, length)
    free(buf)
    return out


def _file_open_for(file, closed):
    """BORROW an open file; NULL with the error set for a detached one, and
    for a closed one: ``closed`` is a buffered file's message for that. NULL
    without an error for no file at all."""
    if ptr_is_null(file):
        return null()
    if _type_of(file) != PY_TYPE_FILE:
        return null()
    metadata: int = load_i64(file, 32)
    if (metadata & _FILE_DETACHED) != 0:
        return _file_detached_error(file)
    if _file_is_closed(file) != 0 or ptr_is_null(load_ptr(file, 16)):
        if _file_binary(file) == 0 or ptr_is_null(closed):
            closed = cstr("I/O operation on closed file.")
        elif (metadata & _FILE_RAW) != 0:
            closed = cstr("I/O operation on closed file")
        _file_error(2, closed)
        return null()
    return file


@c_abi_export("pcc_file_open_for")
def pcc_file_open_for(file, closed):
    return _file_open_for(file, closed)


def _checked_open_file(file):
    return _file_open_for(file, null())


def _file_descriptor_ready(file):
    """An open file for a question about its descriptor."""
    metadata: int = load_i64(file, 32)
    if (metadata & _FILE_DETACHED) == 0 and _file_is_closed(file) != 0:
        _file_error(2, cstr("I/O operation on closed file"))
        return null()
    return _file_open_for(file, null())


def _file_binary_readline(file, limit: int):
    fp = load_ptr(file, 16)
    # A file that may not read ahead is read in blocks and then moved back to
    # the end of the line. A pipe or terminal cannot take anything back, so it
    # is read by the byte.
    size: int = _FILE_READ_AHEAD
    exact: int = 0
    if _file_reads_ahead(file) == 0:
        exact = 1
        size = 1
        if seek_file(fileno(fp), 0, 1) >= 0 and isatty(fileno(fp)) == 0:
            size = 4096
    buf = null()
    length: int = 0
    capacity: int = 0
    stop: int = 0
    while stop == 0 and (limit < 0 or length < limit):
        waiting: int = _file_ahead(file)
        if waiting <= 0:
            waiting = _file_fill(file, size)
            if waiting == -1:
                free(buf)
                return null()
            if waiting <= 0:
                break
        state = load_ptr(file, 40)
        position: int = load_i64(state, _FILE_POSITION)
        data = ptr_add(load_ptr(state, _FILE_DECODED), position)
        if limit >= 0 and waiting > limit - length:
            waiting = limit - length
        end: int = 0
        while end < waiting and stop == 0:
            if load_i8(data, end) == 10:
                stop = 1
            end = end + 1
        store_i64(state, _FILE_POSITION, position + end)
        if ptr_is_null(buf) and (stop != 0 or end == limit):
            out = _file_buffered_bytes(data, end)
            if exact != 0 and _file_synchronize(file) != 0:
                py_decref(out)
                return null()
            return out
        if length + end > capacity:
            capacity = capacity * 2
            if capacity < length + end:
                capacity = length + end
            grown = realloc(buf, capacity)
            if ptr_is_null(grown):
                free(buf)
                _file_error(19, cstr("cannot allocate file read result"))
                return null()
            buf = grown
        memcpy(ptr_add(buf, length), data, end)
        length = length + end
    if exact != 0 and _file_synchronize(file) != 0:
        free(buf)
        return null()
    if ptr_is_null(buf):
        return py_bytes_new(cstr(""), 0)
    out = py_bytes_new(buf, length)
    free(buf)
    return out


@c_abi_export("py_file_seek")
def py_file_seek(file, offset: int, whence: int):
    if _file_foreign(file) != 0:
        position = py_int_from_i64(offset)
        origin = py_int_from_i64(whence)
        moved = _file_foreign_call(file, cstr("seek"), 2, position, origin)
        py_decref(position)
        py_decref(origin)
        return moved
    return _file_aux_guarded(file, 1, null(), offset, whence)


def _file_seek_body(file, offset: int, whence: int):
    f = _file_open_for(file, cstr("seek of closed file"))
    if ptr_is_null(f):
        return null()
    if _file_binary(f) == 0:
        return _file_text_seek(f, offset, whence)
    if (load_i64(f, 32) & _FILE_RAW) == 0 and (whence < 0 or whence > 4):
        _file_number_error(2, cstr("whence value "), whence, cstr(" unsupported"))
        return null()
    return _file_seek_stream(f, offset, whence)


def _file_seek_stream(f, offset: int, whence: int):
    fp = load_ptr(f, 16)
    if _stream_flush(fp) != 0:
        _file_write_failed()
        return null()
    source = _file_source(f)
    if whence == 1:
        offset = offset - _file_ahead(source)
    if whence < 0 or whence > 2:
        position: int = seek_file(fileno(fp), offset, whence)
        if position < 0:
            _file_raise_errno(_file_seek_code(position), null())
            return null()
        offset = position
        whence = 0
    if fseeko(fp, offset, whence) != 0:
        _file_raise_errno(pcc_errno_get(), null())
        return null()
    _file_clear_decoder(f)
    _file_clear_decoder(source)
    return py_int_from_i64(ftello(fp))


def _file_text_seek(f, offset: int, whence: int):
    if whence < 0 or whence > 2:
        _file_number_error(2, cstr("invalid whence ("), whence, cstr(", should be 0, 1 or 2)"))
        return null()
    if whence == 0 and offset < 0:
        _file_number_error(2, cstr("negative seek position "), offset, cstr(""))
        return null()
    if seek_file(fileno(load_ptr(f, 16)), 0, 1) < 0:
        pcc_file_unsupported(cstr("underlying stream is not seekable"))
        return null()
    if whence != 0 and offset != 0:
        if whence == 1:
            pcc_file_unsupported(cstr("can't do nonzero cur-relative seeks"))
        else:
            pcc_file_unsupported(cstr("can't do nonzero end-relative seeks"))
        return null()
    if whence == 1:
        return py_file_tell(f)
    if whence == 0 and offset > _FILE_COOKIE_OFFSET_MASK:
        return _file_seek_cookie(f, offset)
    return _file_seek_stream(f, offset, whence)


def _file_seek_cookie(f, cookie: int):
    # Re-decode the handler unit at the cookie's input offset, then skip the
    # characters a previous read already returned from it.
    position = _file_seek_stream(f, cookie & _FILE_COOKIE_OFFSET_MASK, 0)
    if ptr_is_null(position):
        return null()
    py_decref(position)
    state = _file_decoder(f)
    if ptr_is_null(state):
        return null()
    # An incomplete sequence decodes only once more input or EOF arrives.
    while load_i64(state, _FILE_LENGTH) == 0 and load_i64(state, _FILE_EOF) == 0:
        if _file_text_fill(f, state) < 0:
            return null()
    data = load_ptr(state, _FILE_DECODED)
    length: int = load_i64(state, _FILE_LENGTH)
    skip: int = cookie >> _FILE_COOKIE_SKIP_SHIFT
    position: int = 0
    while skip > 0 and position < length:
        position = position + _file_text_width(data, position)
        skip = skip - 1
    store_i64(state, _FILE_POSITION, position)
    store_i64(state, _FILE_LOGICAL_OFFSET, cookie)
    return py_int_from_i64(cookie)


@c_abi_export("py_file_tell")
def py_file_tell(file):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("tell"), 0, null(), null())
    return _file_aux_guarded(file, 2, null(), 0, 0)


def _file_tell_body(file):
    f = _checked_open_file(file) if _file_binary(file) == 0 else _file_descriptor_ready(file)
    if ptr_is_null(f):
        return null()
    fp = load_ptr(f, 16)
    current: int = seek_file(fileno(fp), 0, 1)
    if current < 0:
        code: int = _file_seek_code(current)
        if _file_binary(f) == 0:
            pcc_file_unsupported(cstr("underlying stream is not seekable"))
        else:
            _file_raise_errno(code, null())
        return null()
    pos: int = ftello(fp) - _file_ahead(_file_source(f))
    state = load_ptr(f, 40)
    if _file_binary(f) == 0 and ptr_is_null(state) == 0:
        pos = load_i64(state, _FILE_LOGICAL_OFFSET)
    return py_int_from_i64(pos)


def _file_truncate(file, size: int):
    return _file_aux_guarded(file, 3, null(), size, 0)


def _file_truncate_body(file, size: int):
    """Set the file's size, by default (-1) to the stream position, which
    stays. A NEW int, or NULL with the error set."""
    f = _file_open_for(file, cstr("truncate of closed file"))
    if ptr_is_null(f):
        return null()
    fp = load_ptr(f, 16)
    if (load_i64(f, 32) & 512) == 0:
        if (load_i64(f, 32) & _FILE_RAW) != 0:
            pcc_file_unsupported(cstr("File not open for writing"))
        else:
            pcc_file_unsupported(cstr("truncate"))
        return null()
    if _stream_flush(fp) != 0:
        _file_write_failed()
        return null()
    if _file_synchronize(_file_source(f)) != 0:
        return null()
    if size == -1:
        size = seek_file(fileno(fp), 0, 1)
        if size < 0:
            # A pipe or terminal has no position.
            _file_raise_errno(_file_seek_code(size), null())
            return null()
    status: int = pcc_platform_ftruncate(fileno(fp), size)
    while status == -4:
        if _file_interrupted() != 0:
            return null()
        status = pcc_platform_ftruncate(fileno(fp), size)
    if status < 0:
        _file_raise_errno(0 - status, null())
        return null()
    return py_int_from_i64(size)


@c_abi_export("py_file_flush")
def py_file_flush(file):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("flush"), 0, null(), null())
    return _file_aux_guarded(file, 4, null(), 0, 0)


def _file_flush_body(file):
    # Only a buffered file that is written has a message of its own.
    buffered: int = 1 if (load_i64(file, 32) & (512 | _FILE_RAW)) == 512 else 0
    f = _file_open_for(file, cstr("flush of closed file") if buffered != 0 else null())
    if ptr_is_null(f):
        return null()
    if _stream_flush(load_ptr(f, 16)) != 0:
        _file_write_failed()
        return null()
    if (load_i64(f, 32) & 768) == 768 and _file_synchronize(_file_source(f)) != 0:
        return null()
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


@c_abi_export("py_file_fileno")
def py_file_fileno(file):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("fileno"), 0, null(), null())
    return _file_aux_guarded(file, 5, null(), 0, 0)


def _file_fileno_body(file):
    if ptr_is_null(file):
        return null()
    f = _file_descriptor_ready(file)
    if ptr_is_null(f):
        return null()
    fd: int = fileno(load_ptr(f, 16))
    if fd < 0:
        py_raise_owned(py_exc_new(14, cstr("could not get file descriptor")))
        return null()
    return py_int_from_i64(fd)


def _file_close(file, report: int) -> None:
    if ptr_is_null(file):
        return
    if _type_of(file) != PY_TYPE_FILE:
        if report != 0:
            py_decref(_file_foreign_call(file, cstr("close"), 0, null(), null()))
        return
    identity: int = _file_io_owner()
    # Claim retirement against the publication/detach graph lease. Keep a
    # counted owner of the lower layer before the graph edge can be removed.
    # Decoder cleanup, stream I/O and recursive/foreign close run afterwards.
    pcc_py_gc_minor_graph_lock()
    if (load_i64(file, 32) & _FILE_DETACHED) != 0:
        pcc_py_gc_minor_graph_unlock()
        if report != 0:
            _file_detached_error(file)
        return
    if load_i32(file, 24) != 0:
        pcc_py_gc_minor_graph_unlock()
        return
    # A GC-triggered ancestor retirement must not close an admitted lower
    # file while its operation still has the raw stream or decoder in use.
    # Leaving the lower owner to finish is nonblocking even when the GC
    # thread itself must supply the bytes for a blocked reader.
    mode: int = load_i32(file, _FILE_IO_CLOSE_PENDING)
    if mode == _FILE_LINKED_PENDING or (mode == _FILE_LINKED_CLOSING
            and load_i64(file, _FILE_IO_CLOSE_OWNER) != identity):
        pcc_py_gc_minor_graph_unlock()
        if report != _FILE_GC_CLOSE and report != 0:
            _file_error(2, cstr("file close already pending"))
        return
    if report == _FILE_GC_CLOSE and load_i32(file, _FILE_IO_ACTIVE) != 0:
        if mode != _FILE_LINKED_CLOSING:
            store_i32(file, _FILE_IO_CLOSE_PENDING, 1)
        pcc_py_gc_minor_graph_unlock()
        return
    if mode != _FILE_LINKED_CLOSING:
        store_i32(file, _FILE_IO_CLOSE_PENDING, 0)
    fp = load_ptr(file, 16)
    lower = _file_lower(file)
    py_incref(lower)
    foreign: int = _file_foreign(file)
    standard: int = _file_std_fd_plus1(file)
    store_i32(file, 24, 1)
    if ptr_is_null(lower) == 0 or (standard == 0 and ptr_is_null(fp) == 0):
        store_ptr(file, 16, null())
    pcc_py_gc_minor_graph_unlock()
    _file_clear_decoder(file)
    if foreign != 0:
        # The foreign dispatch choice and retained edge were captured in
        # the same claim as the native close. Call through the retained
        # object, never re-read the parent's now-reconfigurable edge.
        if ptr_is_null(lower) == 0:
            if report == _FILE_GC_CLOSE:
                py_decref(_file_foreign_call(lower, cstr("_native_gc_close"), 0, null(), null()))
            else:
                py_decref(_file_foreign_call(lower, cstr("close"), 0, null(), null()))
            py_decref(lower)
        return
    if ptr_is_null(lower) == 0:
        # What was written goes out when the lowest file closes the stream.
        _file_close(lower, report)
        py_decref(lower)
        return
    if ptr_is_null(fp):
        return
    pcc_errno_set(0)
    if standard != 0:
        # sys.stdin/stdout/stderr: closefd=False, like CPython.
        if _stream_flush(fp) != 0 and report != 0:
            _file_write_failed()
        return
    _stream_flush(fp)  # fclose() reports what stays
    if fclose(fp) != 0 and report != 0:
        _file_write_failed()


@c_abi_export("py_file_close")
def py_file_close(file) -> None:
    _file_close(file, 0 if _file_foreign(file) == 0 else 1)


@c_abi_export("py_file_close_checked")
def py_file_close_checked(file) -> None:
    _file_close(file, 1)


@c_abi_export("py_file_finalize_pending")
def py_file_finalize_pending(file) -> int:
    """1 when py_file_finalize would close ``file``, else 0.

    Reads only the file's own words: a collector asks this in a stopped world
    to learn whether it must resume the world before finalizing. Whether the
    object behind a foreign file is closed is not known here.
    """
    if (load_i32(file, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_FINALIZED) != 0:
        return 0
    if load_i32(file, 24) != 0 or (load_i64(file, 32) & _FILE_DETACHED) != 0:
        return 0
    return 1


@c_abi_export("py_file_finalize")
def py_file_finalize(file) -> None:
    """Close, once, a file that the program cannot reach any more.

    As in CPython the exception on its way stays, and an error of the close
    goes to sys.unraisablehook. The caller owns a reference to ``file``.
    """
    if py_file_finalize_pending(file) == 0:
        return
    atomic_rmw_i32("or", file, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_FINALIZED, "acq_rel")
    atomic_rmw_i64("add", global_addr("pcc_gc_user_finalizer_runs"), 0, 1, "relaxed")
    pending = stack_alloc(_FILE_BYTES)
    store_ptr(pending, 0, null())
    py_tls_exc_swap_slot(pending)
    _file_close(file, _FILE_GC_CLOSE)
    py_err_report_unraisable(cstr("Exception ignored while finalizing file"), file)
    py_tls_exc_swap_slot(pending)


@c_abi_export("py_file_readlines")
def py_file_readlines(file):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("readlines"), 0, null(), null())
    return _file_guarded(file, null(), null(), null(), null(), 4, 0)


@c_abi_export("py_file_writelines")
def py_file_writelines(file, lines):
    if _file_foreign(file) != 0:
        return _file_foreign_call(file, cstr("writelines"), 1, lines, null())
    return _file_guarded(file, lines, null(), null(), null(), 5, 0)


def _std_stream_new(fd: int):
    """A file object over the runtime's own standard stream ``fd``.

    The freestanding stdio's standard streams carry no buffer, so writes go
    straight to the descriptor and interleave with print() and the direct
    ``sys.stdout.write`` path, and reads consume no more than
    ``sys.stdin.readline()`` does.  Cached in a raw global pointer, so it gets
    stable storage like the ``object`` root.  Offset 32 marks it as standard
    stream ``fd``: it never closes its descriptor (CPython's closefd=False).
    """
    fp = null()
    if fd == 0:
        fp = global_addr("pcc_stdio_stdin_storage")
    elif fd == 1:
        fp = global_addr("pcc_stdio_stdout_storage")
    else:
        fp = global_addr("pcc_stdio_stderr_storage")
    out = malloc(_FILE_SIZE)
    if ptr_is_null(out):
        return null()
    memset(out, 0, _FILE_SIZE)
    store_i64(out, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    store_i32(out, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_FILE)
    store_i32(out, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL | PY_FLAG_GC_MALLOC_ALLOC)
    if pcc_gc_pointer_register(out) < 0:
        free(out)
        return null()
    store_ptr(out, 16, fp)
    store_i32(out, 24, 0)
    store_i32(out, 28, 0)
    metadata: int = (fd + 1) | (256 if fd == 0 else 512)
    if load_i8(target_sys_platform(), 0) != 119:
        # As in CPython, only Windows translates their line ends.
        metadata = metadata | (_FILE_NEWLINE_LF << _FILE_NEWLINE_SHIFT)
    if fd == 2 or fd == 1 and isatty(fd) != 0:
        metadata = metadata | _FILE_LINE_BUFFERED
    if fd == 2:
        metadata = metadata | (5 << 12)  # backslashreplace
    else:
        metadata = metadata | (3 << 12)  # surrogateescape, as in UTF-8 mode
    store_i64(out, 32, metadata)
    return out


# What the program assigned to sys.stdin, sys.stdout and sys.stderr. A slot is
# read only while its state is 1; states are 0 for the runtime's own stream, 1
# for an assigned object and 2 for a deleted name.
define_global_null_ptr_array("pcc_sys_stream_replacements", 3)
define_global_i64_array("pcc_sys_stream_states", 0, 0, 0)
# 1 for a stream that reconfigure() changed so that print() has to write
# through it. Its state is 1 then while sys names it.
define_global_i64_array("pcc_sys_stream_follows", 0, 0, 0)
define_global_i32("pcc_sys_stream_roots_registered", 0)
define_global_i64("pcc_sys_stream_mutex_bits", 0)

pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int32)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int32)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)


def _sys_stream_mutex() -> c_ptr:
    slot = global_addr("pcc_sys_stream_mutex_bits")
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


def _sys_stream_slot(fd: int) -> c_ptr:
    return ptr_add(global_addr("pcc_sys_stream_replacements"), fd * 8)


def _sys_stream_register_roots() -> int:
    """Make the replacement slots roots of the collector, once. The caller
    holds the stream mutex. -1 when a registration fails."""
    if load_i32(global_addr("pcc_sys_stream_roots_registered"), 0) != 0:
        return 0
    fd: int = 0
    while fd < 3:
        if ptr_is_null(pcc_gc_scheduler_root_register_handle(_sys_stream_slot(fd))):
            return -1
        fd = fd + 1
    store_i32(global_addr("pcc_sys_stream_roots_registered"), 0, 1)
    return 0


def _sys_stream_missing(fd: int):
    if fd == 0:
        return _file_error_null(6, cstr("module 'sys' has no attribute 'stdin'"))
    if fd == 1:
        return _file_error_null(6, cstr("module 'sys' has no attribute 'stdout'"))
    return _file_error_null(6, cstr("module 'sys' has no attribute 'stderr'"))


def _file_error_null(kind: int, message):
    py_raise_owned(py_exc_new(kind, message))
    return null()


@c_abi_export("py_sys_stream_state")
def py_sys_stream_state(fd: int) -> int:
    """0 while sys's stream ``fd`` is the runtime's own, 1 after the program
    assigned another object to the name and 2 after it deleted the name."""
    return load_i64(global_addr("pcc_sys_stream_states"), fd * 8)


@c_abi_export("py_sys_stream_set")
def py_sys_stream_set(fd: int, value) -> None:
    """``sys.stdin = value`` and its siblings; a NULL value deletes the name."""
    state: int = 1
    stored = value
    if ptr_is_null(value):
        if py_sys_stream_state(fd) == 2:
            _sys_stream_missing(fd)
            return
        state = 2
    else:
        original = _sys_stream_original(fd)
        if ptr_is_null(original):
            return
        if ptr_eq(value, original) and load_i64(global_addr("pcc_sys_stream_follows"), fd * 8) == 0:
            state = 0
            stored = null()
        py_decref(original)
    _sys_stream_store(fd, state, stored)
    if py_err_occurred() == 0:
        _sys_stream_publish(fd, state)


def _sys_stream_store(fd: int, state: int, stored) -> None:
    mutex = _sys_stream_mutex()
    if ptr_is_null(mutex) or pcc_mutex_lock(mutex) != 0:
        _file_error_null(7, cstr("sys stream lock failed"))
        return
    if _sys_stream_register_roots() != 0:
        pcc_mutex_unlock(mutex)
        _file_error_null(19, cstr("sys stream root registration failed"))
        return
    slot = _sys_stream_slot(fd)
    pcc_py_gc_minor_graph_lock()
    old = pcc_gc_load_ptr(null(), slot)
    if not ptr_is_null(old):
        py_incref(old)
    pcc_gc_store_root(slot, stored)
    store_i64(global_addr("pcc_sys_stream_states"), fd * 8, state)
    pcc_py_gc_minor_graph_unlock()
    pcc_mutex_unlock(mutex)
    # The displaced stream may run a finalizer: no lock is held here.
    if not ptr_is_null(old):
        py_decref(old)


@c_abi_export("pcc_sys_stream_follow")
def pcc_sys_stream_follow(fd: int, direct: int) -> None:
    """After reconfigure(): print() writes through sys's own stream ``fd``,
    or, when ``direct``, straight to the descriptor again."""
    store_i64(global_addr("pcc_sys_stream_follows"), fd * 8, 0 if direct != 0 else 1)
    original = _sys_stream_original(fd)
    current = original
    if py_sys_stream_state(fd) == 1:
        current = py_sys_stream_object(fd)
        py_decref(current)
    if py_sys_stream_state(fd) != 2 and ptr_eq(current, original) != 0:
        if direct != 0:
            _sys_stream_store(fd, 0, null())
        else:
            _sys_stream_store(fd, 1, original)
    py_decref(original)


def _sys_stream_publish(fd: int, state: int) -> None:
    """Give sys's namespace the value its stream ``fd`` has now. Code that
    holds the module object reads the name there."""
    if ptr_is_null(py_module_attrs_dict(cstr("sys"), 0)):
        return
    name = cstr("stderr")
    if fd == 0:
        name = cstr("stdin")
    elif fd == 1:
        name = cstr("stdout")
    if state == 2:
        py_module_attr_remove(cstr("sys"), name)
        return
    current = py_sys_stream_object(fd)
    if not ptr_is_null(current):
        py_module_attr_store(cstr("sys"), name, current)
        py_decref(current)


@c_abi_export("py_sys_stream_object")
def py_sys_stream_object(fd: int):
    """``sys.stdin`` / ``sys.stdout`` / ``sys.stderr`` (fd 0/1/2) as values,
    and the originals under ``sys.__stdin__`` and its siblings (3/4/5)."""
    if fd >= 3:
        return _sys_stream_original(fd - 3)
    if py_sys_stream_state(fd) == 0:
        return _sys_stream_original(fd)
    pcc_py_gc_minor_graph_lock()
    assigned = pcc_gc_load_ptr(null(), _sys_stream_slot(fd))
    if not ptr_is_null(assigned):
        py_incref(assigned)
    pcc_py_gc_minor_graph_unlock()
    if not ptr_is_null(assigned):
        return assigned
    if py_sys_stream_state(fd) == 2:
        return _sys_stream_missing(fd)
    return _sys_stream_original(fd)


def _sys_stream_original(fd: int):
    """NEW reference to the runtime's own standard stream ``fd``."""
    cached = null()
    if fd == 0:
        cached = global_load_ptr("py_sys_stdin_object")
    elif fd == 1:
        cached = global_load_ptr("py_sys_stdout_object")
    else:
        cached = global_load_ptr("py_sys_stderr_object")
    if ptr_is_null(cached):
        if fd == 0:
            cached = _std_stream_new(0)
            global_store_ptr("py_sys_stdin_object", cached)
        elif fd == 1:
            cached = _std_stream_new(1)
            global_store_ptr("py_sys_stdout_object", cached)
        else:
            cached = _std_stream_new(2)
            global_store_ptr("py_sys_stderr_object", cached)
        if ptr_is_null(cached):
            return null()
    py_incref(cached)
    return cached


# Dynamic method codes for file objects (``destination.write(text)`` on a
# file that no static type describes).
_FILE_METHOD_WRITE = 1
_FILE_METHOD_READ = 2
_FILE_METHOD_READLINE = 3
_FILE_METHOD_READLINES = 4
_FILE_METHOD_WRITELINES = 5
_FILE_METHOD_FLUSH = 6
_FILE_METHOD_CLOSE = 7
_FILE_METHOD_FILENO = 8
_FILE_METHOD_SEEK = 9
_FILE_METHOD_TELL = 10
_FILE_METHOD_ISATTY = 11
_FILE_METHOD_ENTER = 12
_FILE_METHOD_EXIT = 13
_FILE_METHOD_READABLE = 14
_FILE_METHOD_WRITABLE = 15
_FILE_METHOD_SEEKABLE = 16
_FILE_METHOD_TRUNCATE = 17
_FILE_METHOD_ITER = 18
_FILE_METHOD_NEXT = 19
# From here on py_file_layers has the method: pcc_file_lower_operation.
_FILE_METHOD_DETACH = 20
_FILE_METHOD_READALL = 21
_FILE_METHOD_READ1 = 22
_FILE_METHOD_PEEK = 23
_FILE_METHOD_READINTO = 24
_FILE_METHOD_READINTO1 = 25
_FILE_METHOD_COUNT = 26


def _file_method_name(code: int):
    if code == _FILE_METHOD_WRITE:
        return cstr("write")
    if code == _FILE_METHOD_READ:
        return cstr("read")
    if code == _FILE_METHOD_READLINE:
        return cstr("readline")
    if code == _FILE_METHOD_READLINES:
        return cstr("readlines")
    if code == _FILE_METHOD_WRITELINES:
        return cstr("writelines")
    if code == _FILE_METHOD_FLUSH:
        return cstr("flush")
    if code == _FILE_METHOD_CLOSE:
        return cstr("close")
    if code == _FILE_METHOD_FILENO:
        return cstr("fileno")
    if code == _FILE_METHOD_SEEK:
        return cstr("seek")
    if code == _FILE_METHOD_TELL:
        return cstr("tell")
    if code == _FILE_METHOD_ISATTY:
        return cstr("isatty")
    if code == _FILE_METHOD_ENTER:
        return cstr("__enter__")
    if code == _FILE_METHOD_EXIT:
        return cstr("__exit__")
    if code == _FILE_METHOD_READABLE:
        return cstr("readable")
    if code == _FILE_METHOD_WRITABLE:
        return cstr("writable")
    if code == _FILE_METHOD_SEEKABLE:
        return cstr("seekable")
    if code == _FILE_METHOD_TRUNCATE:
        return cstr("truncate")
    if code == _FILE_METHOD_ITER:
        return cstr("__iter__")
    if code == _FILE_METHOD_NEXT:
        return cstr("__next__")
    if code == _FILE_METHOD_DETACH:
        return cstr("detach")
    if code == _FILE_METHOD_READALL:
        return cstr("readall")
    if code == _FILE_METHOD_READ1:
        return cstr("read1")
    if code == _FILE_METHOD_PEEK:
        return cstr("peek")
    if code == _FILE_METHOD_READINTO:
        return cstr("readinto")
    return cstr("readinto1")


def _file_has_method(kind: int, code: int) -> int:
    """Whether files of a py_file_type_kind have the method."""
    if code < _FILE_METHOD_DETACH:
        return 1
    if code == _FILE_METHOD_DETACH:
        return 1 if kind < 4 else 0
    if code == _FILE_METHOD_READALL:
        return 1 if kind == 4 else 0
    if code == _FILE_METHOD_READINTO:
        return 1 if kind > 0 else 0
    if code == _FILE_METHOD_PEEK:
        return 1 if kind == 1 or kind == 3 else 0
    return 1 if kind > 0 and kind < 4 else 0


def _file_method_code(file, name) -> int:
    code: int = 1
    while code < _FILE_METHOD_COUNT:
        if strcmp(name, _file_method_name(code)) == 0:
            return code if _file_has_method(py_file_type_kind(file), code) != 0 else 0
        code = code + 1
    return 0


def _file_method_arity(file, code: int, count: int) -> int:
    """0, or -1 with CPython's TypeError for ``count`` arguments."""
    least: int = 0
    most: int = 0
    if code == _FILE_METHOD_EXIT:
        return 0
    if (code == _FILE_METHOD_WRITE or code == _FILE_METHOD_WRITELINES
            or code == _FILE_METHOD_READINTO or code == _FILE_METHOD_READINTO1):
        least = 1
        most = 1
    elif code == _FILE_METHOD_SEEK:
        least = 1
        most = 2
    elif (code == _FILE_METHOD_READ or code == _FILE_METHOD_READLINE or code == _FILE_METHOD_READLINES
            or code == _FILE_METHOD_TRUNCATE or code == _FILE_METHOD_READ1 or code == _FILE_METHOD_PEEK):
        most = 1
    if count >= least and count <= most:
        return 0
    message = stack_alloc(300)
    length: int = 0
    name = _file_method_name(code)
    if most == 0 or least == 1 and most == 1:
        kind: int = py_file_type_kind(file)
        owner = cstr("TextIOWrapper")
        if kind == 1:
            owner = cstr("BufferedReader")
        elif kind == 2:
            owner = cstr("BufferedWriter")
        elif kind == 3:
            owner = cstr("BufferedRandom")
        elif kind == 4:
            owner = cstr("FileIO")
        length = _file_message_append(message, 0, owner, strlen(owner))
        length = _file_message_append(message, length, cstr("."), 1)
        length = _file_message_append(message, length, name, strlen(name))
        middle = cstr("() takes no arguments (") if most == 0 else cstr("() takes exactly one argument (")
        length = _file_message_append(message, length, middle, strlen(middle))
        length = _file_message_int(message, length, count)
        length = _file_message_append(message, length, cstr(" given)"), 7)
    else:
        length = _file_message_append(message, 0, name, strlen(name))
        middle = cstr(" expected at most ") if count > most else cstr(" expected at least ")
        length = _file_message_append(message, length, middle, strlen(middle))
        length = _file_message_int(message, length, most if count > most else least)
        ending = cstr(" arguments, got ") if count > most and most > 1 else cstr(" argument, got ")
        length = _file_message_append(message, length, ending, strlen(ending))
        length = _file_message_int(message, length, count)
    store_i8(message, length, 0)
    return _file_error(3, message)


# _method_arg_i64's ``allow_none`` for a size: None is allowed and CPython's
# message for any other object names both.
_FILE_SIZE_ARGUMENT = 2


def _method_arg_i64(slots, index: int, default: int, allow_none: int) -> int:
    """Convert one rooted method operand without retaining a raw callback result."""
    args = load_ptr(slots, _FILE_METHOD_ARGS * _FILE_BYTES)
    if ptr_is_null(args) != 0 or index >= py_tuple_len(args):
        return default
    _file_drop(slots, _FILE_METHOD_OPERAND)
    store_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES, py_tuple_get(args, index))
    if _file_adopt(slots, _FILE_METHOD_OPERAND) != 0:
        return 0
    operand = load_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES)
    if allow_none != 0 and ptr_eq(operand, global_load_ptr("py_None")) != 0:
        return default
    if allow_none == _FILE_SIZE_ARGUMENT and is_tagged_int(operand) == 0:
        tag: int = _type_of(operand)
        if (tag != PY_TYPE_INT and tag != PY_TYPE_BOOL
                and py_obj_special_state(operand, cstr("__index__")) != 1):
            py_raise_type_named_error(
                cstr("argument should be integer or None, not '"), operand, cstr("'"))
            return 0
    return py_index_i64_checked_slots(ptr_add(slots, _FILE_METHOD_OPERAND * _FILE_BYTES))


def _file_method_body(slots) -> int:
    captures = load_ptr(slots, _FILE_METHOD_CAPTURES * _FILE_BYTES)
    args = load_ptr(slots, _FILE_METHOD_ARGS * _FILE_BYTES)
    store_ptr(slots, _FILE_METHOD_RECEIVER * _FILE_BYTES, py_tuple_get(captures, 0))
    if _file_adopt(slots, _FILE_METHOD_RECEIVER) != 0:
        return -1
    store_ptr(slots, _FILE_METHOD_CODE * _FILE_BYTES, py_tuple_get(captures, 1))
    if _file_adopt(slots, _FILE_METHOD_CODE) != 0:
        return -1
    f = load_ptr(slots, _FILE_METHOD_RECEIVER * _FILE_BYTES)
    code: int = py_int_value_i64(load_ptr(slots, _FILE_METHOD_CODE * _FILE_BYTES))
    nargs: int = 0
    if ptr_is_null(args) == 0:
        nargs = py_tuple_len(args)
    if _file_method_arity(f, code, nargs) != 0:
        return -1
    none = global_load_ptr("py_None")
    result = null()
    if code == _FILE_METHOD_WRITE or code == _FILE_METHOD_WRITELINES:
        store_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES, py_tuple_get(args, 0))
        if _file_adopt(slots, _FILE_METHOD_OPERAND) != 0:
            return -1
        arg = load_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES)
        if code == _FILE_METHOD_WRITE:
            result = py_file_write(f, arg)
        else:
            result = py_file_writelines(f, arg)
    elif code == _FILE_METHOD_READ:
        limit: int = _method_arg_i64(slots, 0, -1, _FILE_SIZE_ARGUMENT)
        if py_err_occurred() == 0:
            if limit < -1 and _file_binary(f) != 0 and (load_i64(f, 32) & (256 | _FILE_RAW)) == 256:
                return _file_error(2, cstr("read length must be non-negative or -1"))
            result = py_file_read(f, limit)
    elif code == _FILE_METHOD_READLINE:
        limit: int = _method_arg_i64(slots, 0, -1, _FILE_SIZE_ARGUMENT if _file_binary(f) != 0 else 0)
        if py_err_occurred() == 0:
            result = py_file_readline(f, limit)
    elif code == _FILE_METHOD_READLINES:
        limit: int = _method_arg_i64(slots, 0, -1, _FILE_SIZE_ARGUMENT)
        if py_err_occurred() == 0:
            result = _file_guarded(f, null(), null(), null(), null(), 4, limit)
    elif code == _FILE_METHOD_FLUSH:
        result = py_file_flush(f)
    elif code == _FILE_METHOD_CLOSE or code == _FILE_METHOD_EXIT:
        py_file_close_checked(f)
        if py_err_occurred() == 0:
            py_incref(none)
            result = none
    elif code == _FILE_METHOD_FILENO:
        result = py_file_fileno(f)
    elif code == _FILE_METHOD_SEEK:
        offset: int = _method_arg_i64(slots, 0, 0, 0)
        whence: int = 0
        if py_err_occurred() == 0:
            whence = _method_arg_i64(slots, 1, 0, 0)
        if py_err_occurred() == 0:
            if whence < -2147483648 or whence > 2147483647:
                return _file_error(15, cstr("Python int too large to convert to C int"))
            result = py_file_seek(f, offset, whence)
    elif code == _FILE_METHOD_TELL:
        result = py_file_tell(f)
    elif code == _FILE_METHOD_ISATTY:
        result = _file_aux_guarded(f, 7, null(), 0, 0)
    elif code == _FILE_METHOD_ENTER or code == _FILE_METHOD_ITER:
        if ptr_is_null(_checked_open_file(f)) == 0:
            py_incref(f)
            result = f
    elif code == _FILE_METHOD_NEXT:
        line = py_file_readline(f, -1)
        if ptr_is_null(line) == 0 and ptr_eq(line, none) == 0:
            length: int = load_i64(line, PYBYTESOBJECT_BYTE_LEN_OFFSET)
            if _type_of(line) == PY_TYPE_STR:
                length = py_str_byte_len(line)
            if length == 0:
                py_decref(line)
                py_raise_owned(py_exc_new(8, null()))
                return -1
        result = line
    elif code == _FILE_METHOD_READABLE or code == _FILE_METHOD_WRITABLE:
        wanted: int = 256 if code == _FILE_METHOD_READABLE else 512
        metadata: int = load_i64(f, 32)
        if (metadata & wanted) == 0 and (metadata & (_FILE_RAW | _FILE_DETACHED)) == 0:
            result = py_bool_from_bit(0)
        elif ptr_is_null(_file_descriptor_ready(f)) == 0:
            result = py_bool_from_bit(1 if (metadata & wanted) != 0 else 0)
    elif code == _FILE_METHOD_SEEKABLE:
        result = _file_aux_guarded(f, 8, null(), 0, 0)
    elif code == _FILE_METHOD_TRUNCATE:
        if (load_i64(f, 32) & 512) == 0:
            result = _file_truncate(f, -1)
        else:
            size: int = _method_arg_i64(slots, 0, -1, 1)
            if py_err_occurred() == 0:
                if size == -1 and nargs != 0:
                    if ptr_eq(load_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES), none) == 0:
                        # A real -1 is invalid, unlike the default.
                        size = -2
                result = _file_truncate(f, size)
    else:
        operand = null()
        size: int = -1 if code != _FILE_METHOD_PEEK else 0
        if code == _FILE_METHOD_READINTO or code == _FILE_METHOD_READINTO1:
            store_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES, py_tuple_get(args, 0))
            operand = load_ptr(slots, _FILE_METHOD_OPERAND * _FILE_BYTES)
        elif nargs != 0:
            size = _method_arg_i64(slots, 0, size, 0)
        if py_err_occurred() == 0:
            if code == _FILE_METHOD_DETACH:
                result = pcc_file_lower_operation(f, code, operand, size)
            else:
                result = _file_aux_guarded(f, 6, operand, code, size)
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES, result)
    if py_err_occurred() != 0:
        return -1
    return _file_adopt(slots, _FILE_RESULT)


def _file_method_entry(captures, args):
    return _file_guarded(captures, args, null(), null(), null(), _FILE_DYNAMIC_METHOD, 0)


def _file_bound_method_body(slots, code: int) -> int:
    store_ptr(slots, _FILE_SECOND * _FILE_BYTES, py_tuple_new(2))
    if _file_adopt(slots, _FILE_SECOND) != 0:
        return -1
    store_ptr(slots, _FILE_ENCODING * _FILE_BYTES, py_int_from_i64(code))
    if _file_adopt(slots, _FILE_ENCODING) != 0:
        return -1
    captures = load_ptr(slots, _FILE_SECOND * _FILE_BYTES)
    file = load_ptr(slots, _FILE_FIRST * _FILE_BYTES)
    py_tuple_set_item(captures, 0, file)
    py_tuple_set_item(captures, 1, load_ptr(slots, _FILE_ENCODING * _FILE_BYTES))
    store_ptr(slots, _FILE_RESULT * _FILE_BYTES,
              py_func_new_bound(_file_method_entry, captures, _file_method_name(code), file))
    return _file_adopt(slots, _FILE_RESULT)


@c_abi_export("py_file_type_kind")
def py_file_type_kind(file) -> int:
    """0 TextIOWrapper, 1 BufferedReader, 2 BufferedWriter, 3 BufferedRandom,
    4 FileIO."""
    if ptr_is_null(file) or _type_of(file) != PY_TYPE_FILE:
        return 0
    if _file_binary(file) == 0:
        return 0
    access: int = load_i64(file, 32) & (768 | _FILE_RAW)
    if access >= _FILE_RAW:
        return 4
    if access == 768:
        return 3
    if access == 512:
        return 2
    return 1


@c_abi_export("py_file_getattr")
def py_file_getattr(file, name):
    """Attribute load on a file object: its data attributes and bound methods.

    NULL without an exception when ``name`` is not a file attribute.
    """
    if ptr_is_null(file) or _type_of(file) != PY_TYPE_FILE or ptr_is_null(name):
        return null()
    if _file_foreign(file) != 0:
        return py_obj_getattr(_file_lower(file), name)
    value = _file_attribute(file, name)
    if ptr_is_null(value) == 0 or py_err_occurred() != 0:
        return value
    if strcmp(name, cstr("__dict__")) == 0:
        return pcc_file_dict(file, 1)
    # What the program stored hides a method, but none of the above.
    value = pcc_file_dict_value(file, name)
    if ptr_is_null(value) == 0 or py_err_occurred() != 0:
        return value
    if _file_binary(file) == 0 and strcmp(name, cstr("reconfigure")) == 0:
        return pcc_file_reconfigure_function(file)
    code: int = _file_method_code(file, name)
    if code == 0:
        return null()
    return _file_guarded(file, null(), null(), null(), null(), _FILE_BOUND_METHOD, code)


# Keep fileinput state indexes as integer literals at use sites below. The
# pcc-Python runtime path cannot safely rely on module-level integer constants
# during early bootstrap module initialization.


def _state_get(state, index: int):
    return py_list_get(state, index)


def _state_get_i64(state, index: int) -> int:
    item = py_list_get(state, index)
    out: int = 0
    none = global_load_ptr("py_None")
    if not ptr_is_null(item) and ptr_eq(item, none) == 0:
        out = py_int_value_i64(item)
    py_decref(item)
    return out


def _state_set_i64(state, index: int, value: int) -> None:
    obj = py_int_from_i64(value)
    py_list_set(state, index, obj)


def _files_len(files) -> int:
    if ptr_is_null(files):
        return 0
    tag: int = _type_of(files)
    if tag == PY_TYPE_STR:
        return 1
    if tag == PY_TYPE_LIST:
        return py_list_len(files)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_len(files)
    return 0


def _files_get(files, index: int):
    if ptr_is_null(files):
        return null()
    tag: int = _type_of(files)
    if tag == PY_TYPE_STR:
        if index != 0:
            return null()
        py_incref(files)
        return files
    if tag == PY_TYPE_LIST:
        return py_list_get(files, index)
    if tag == PY_TYPE_TUPLE:
        return py_tuple_get(files, index)
    return null()


def _fileinput_open_text(filename):
    mode = py_str_new(cstr("r"), 1)
    file = py_file_open(filename, mode)
    py_decref(mode)
    return file


def _open_next(state) -> int:
    files = _state_get(state, 0)
    idx: int = _state_get_i64(state, 2)
    nfiles: int = _files_len(files)
    while idx < nfiles:
        filename = _files_get(files, idx)
        _state_set_i64(state, 2, idx + 1)
        idx = idx + 1
        if ptr_is_null(filename):
            continue
        py_list_set(state, 6, filename)
        file = _fileinput_open_text(filename)
        if ptr_is_null(file):
            py_decref(files)
            return 0
        text = py_file_read_all(file)
        py_file_close(file)
        py_decref(file)
        if ptr_is_null(text):
            py_decref(files)
            return 0
        lines = py_str_splitlines_keepends(text, 1)
        py_decref(text)
        if ptr_is_null(lines):
            py_decref(files)
            return 0
        py_list_set(state, 3, lines)
        _state_set_i64(state, 4, 0)
        if py_list_len(lines) > 0:
            py_decref(files)
            return 1
    py_decref(files)
    return 0


@c_abi_export("py_fileinput_new")
def py_fileinput_new(files, openhook):
    state = py_list_new(7)
    zero = py_int_from_i64(0)
    empty = py_list_new(0)
    none = global_load_ptr("py_None")
    if ptr_is_null(files):
        py_list_append(state, none)
    else:
        py_list_append(state, files)
    if ptr_is_null(openhook):
        py_list_append(state, none)
    else:
        py_list_append(state, openhook)
    py_list_append(state, zero)
    py_list_append(state, empty)
    py_list_append(state, zero)
    py_list_append(state, zero)
    py_list_append(state, none)
    return state


@c_abi_export("py_fileinput_readline")
def py_fileinput_readline(state):
    if ptr_is_null(state):
        return py_str_new(cstr(""), 0)
    while True:
        lines = _state_get(state, 3)
        line_idx: int = _state_get_i64(state, 4)
        nlines: int = py_list_len(lines)
        if line_idx < nlines:
            line = py_list_get(lines, line_idx)
            py_decref(lines)
            _state_set_i64(state, 4, line_idx + 1)
            total: int = _state_get_i64(state, 5)
            _state_set_i64(state, 5, total + 1)
            return line
        py_decref(lines)
        if _open_next(state) == 0:
            return py_str_new(cstr(""), 0)


@c_abi_export("py_fileinput_filename")
def py_fileinput_filename(state):
    filename = _state_get(state, 6)
    if ptr_is_null(filename):
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    return filename


@c_abi_export("py_fileinput_lineno")
def py_fileinput_lineno(state):
    return py_int_from_i64(_state_get_i64(state, 5))


@c_abi_export("py_fileinput_filelineno")
def py_fileinput_filelineno(state):
    return py_int_from_i64(_state_get_i64(state, 4))


@c_abi_export("py_fileinput_isfirstline")
def py_fileinput_isfirstline(state):
    first: int = 0
    if _state_get_i64(state, 4) == 1:
        first = 1
    return py_bool_from_bit(first)


@c_abi_export("py_fileinput_close")
def py_fileinput_close(state):
    none = global_load_ptr("py_None")
    py_incref(none)
    return none
