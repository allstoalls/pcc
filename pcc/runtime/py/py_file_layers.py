"""The files below a file (``buffer`` and ``raw``) and what CPython's io
classes have beyond reading and writing.

A file is one stream and the objects over it (py_file). ``open`` makes the top
one only: the BufferedReader under a text file, or the FileIO under a buffered
file, exists once a program asks for it. It then works on the same stream, and
closing any of them closes the stream.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PYMEMORYVIEWOBJECT_READONLY_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_REFCOUNT_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_GC_MALLOC_ALLOC, PY_FLAG_IMMORTAL, PY_TYPE_BYTEARRAY, PY_TYPE_BYTES,
    PY_TYPE_FILE, PY_TYPE_INT, PY_TYPE_MEMORYVIEW, PY_TYPE_STR,
)
from pcc.unsafe import (
    atomic_rmw_i32, cstr, define_global_ptr_null, free, global_load_ptr, global_store_ptr, is_tagged_int,
    load_i32, load_i64, load_i8, load_ptr, malloc, memcpy, memset, null, ptr_add, ptr_eq, ptr_is_null,
    stack_alloc, store_i32, store_i64, store_ptr, strlen, target_sys_platform,
)

fileno = extern("fileno", (c_ptr,), c_int32)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
pcc_file_ahead = extern("pcc_file_ahead", (c_ptr,), c_int64)
pcc_file_copy_opened = extern("pcc_file_copy_opened", (c_ptr,), c_ptr)
pcc_file_fill = extern("pcc_file_fill", (c_ptr, c_int64), c_int64)
pcc_file_forget = extern("pcc_file_forget", (c_ptr,), c_void)
pcc_file_newline_argument = extern("pcc_file_newline_argument", (c_ptr, c_ptr), c_int64)
pcc_file_open_for = extern("pcc_file_open_for", (c_ptr, c_ptr), c_ptr)
pcc_file_read_all = extern("pcc_file_read_all", (c_ptr,), c_ptr)
pcc_file_receive = extern("pcc_file_receive", (c_ptr, c_ptr, c_int64), c_int64)
pcc_file_set_opened = extern("pcc_file_set_opened", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_file_take = extern("pcc_file_take", (c_ptr, c_int64), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_file_linked_function = extern("pcc_file_linked_function", (c_ptr,), c_ptr)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
pcc_sys_stream_follow = extern("pcc_sys_stream_follow", (c_int64, c_int64), c_void)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_class_mark_exception_subclass = extern("py_class_mark_exception_subclass", (c_ptr,), c_void)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_file_flush = extern("py_file_flush", (c_ptr,), c_ptr)
py_file_getattr = extern("py_file_getattr", (c_ptr, c_ptr), c_ptr)
py_file_type_kind = extern("py_file_type_kind", (c_ptr,), c_int64)
py_func_new_named = extern("py_func_new_named", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_with_signature = extern("py_func_with_signature", (c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_memoryview_bytes_data = extern("py_memoryview_bytes_data", (c_ptr,), c_ptr)
py_memoryview_bytes_len = extern("py_memoryview_bytes_len", (c_ptr,), c_int64)
py_memoryview_new = extern("py_memoryview_new", (c_ptr,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_text_codec_id = extern("py_text_codec_id", (c_ptr,), c_int64)
py_text_error_id = extern("py_text_error_id", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)

# The body of a file object and its bits at offset 32: see py_file.
_FILE_SIZE = 96
_STREAM = 16
_CLOSED = 24
_BINARY = 28
_METADATA = 32
_STATE = 40
_OPENED = 48
_LOWER = 56
_DICT = 64
_IO_CLOSE_PENDING = 84
_STANDARD = 255
_READABLE = 256
_WRITABLE = 512
_CODEC_SHIFT = 10
_POLICY_SHIFT = 12
_NEWLINE_SHIFT = 16
_RAW = 524288
_DETACHED = 1048576
_WRITE_THROUGH = 2097152
_KEEPS_DESCRIPTOR = 4194304
_LIBRARY_TEXT = 8388608
_SIGNATURE = 268435456
_LINE_BUFFERED = 536870912
_DESCRIPTOR_NAME = 1073741824
# The decoder state of a text file, or what a buffered file has read ahead.
_STATE_DATA = 0
_STATE_LENGTH = 8
_STATE_POSITION = 16
_STATE_EOF = 40
_READ_AHEAD = 131072

# The method codes of py_file from its _FILE_METHOD_DETACH on.
_DETACH = 20
_READALL = 21
_READ1 = 22
_PEEK = 23
_READINTO = 24

_VALUE_ERROR = 2
_TYPE_ERROR = 3
_ATTRIBUTE_ERROR = 6
_OS_ERROR = 14
_MEMORY_ERROR = 19

_KEYWORD_ONLY = 2

# io.UnsupportedOperation, immortal once made.
define_global_ptr_null("pcc_io_unsupported_operation")


def _tag(value) -> int:
    if is_tagged_int(value) != 0:
        return PY_TYPE_INT
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _fail(kind: int, message):
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(kind, message))
    return null()


def _none():
    value = global_load_ptr("py_None")
    py_incref(value)
    return value


def _is_none(value) -> int:
    return ptr_eq(value, global_load_ptr("py_None"))


@c_abi_export("py_file_unsupported_class")
def py_file_unsupported_class():
    """``io.UnsupportedOperation``, a NEW reference. It is made here because
    files raise it in programs that never import io."""
    cls = global_load_ptr("pcc_io_unsupported_operation")
    if ptr_is_null(cls) != 0:
        bases = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(bases, 0, py_exc_builtin_class(_OS_ERROR))
        store_ptr(bases, C_POINTER_SIZE, py_exc_builtin_class(_VALUE_ERROR))
        cls = py_class_new_builtin(cstr("UnsupportedOperation"), bases, 2, null(), 0)
        if ptr_is_null(cls) != 0:
            return null()
        py_class_mark_exception_subclass(cls)
        module = py_str_new(cstr("io"), 2)
        py_class_setattr_raw(cls, cstr("__module__"), module)
        py_decref(module)
        # Two threads can make two of them; the later one is everybody's.
        global_store_ptr("pcc_io_unsupported_operation", cls)
    py_incref(cls)
    return cls


@c_abi_export("pcc_file_unsupported")
def pcc_file_unsupported(message):
    """Raise io.UnsupportedOperation; NULL."""
    if py_err_occurred() != 0:
        return null()
    cls = py_file_unsupported_class()
    if ptr_is_null(cls) != 0:
        return null()
    arguments = py_tuple_new(1)
    text = py_str_new(message, strlen(message))
    if ptr_is_null(arguments) == 0 and ptr_is_null(text) == 0:
        py_tuple_set_item(arguments, 0, text)
        error = py_obj_call(cls, arguments, null())
        if ptr_is_null(error) == 0:
            py_raise_owned(error)
    py_decref(text)
    py_decref(arguments)
    py_decref(cls)
    return null()


def _lower_slot(file):
    return ptr_add(file, _LOWER)


def _new_lower(file):
    """The file under ``file``, not yet linked to it."""
    metadata: int = load_i64(file, _METADATA)
    standard: int = metadata & _STANDARD
    out = null()
    if standard != 0:
        # The winning standard-stream layer is immortal. This allocation
        # is provisional until it obtains the parent's actual stream.
        out = malloc(_FILE_SIZE)
        if ptr_is_null(out) != 0:
            return _fail(_MEMORY_ERROR, cstr("cannot allocate file object"))
        memset(out, 0, _FILE_SIZE)
        store_i64(out, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
        store_i32(out, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_FILE)
        store_i32(out, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_GC_MALLOC_ALLOC)
        if pcc_gc_pointer_register(out) < 0:
            free(out)
            return _fail(_MEMORY_ERROR, cstr("cannot allocate file object"))
    else:
        out = pcc_gc_alloc(_FILE_SIZE, PY_TYPE_FILE, 0)
        if ptr_is_null(out) != 0:
            return _fail(_MEMORY_ERROR, cstr("cannot allocate file object"))
        memset(ptr_add(out, _STREAM), 0, _FILE_SIZE - _STREAM)
    kept: int = metadata & (_STANDARD | _READABLE | _WRITABLE | _KEEPS_DESCRIPTOR | _DESCRIPTOR_NAME)
    if (metadata & _DESCRIPTOR_NAME) != 0:
        kept = kept | ((metadata >> 32) << 32)
    if load_i32(file, _BINARY) != 0:
        kept = kept | _RAW
    store_i32(out, _BINARY, 1)
    store_i64(out, _METADATA, kept)
    store_ptr(out, _OPENED, pcc_file_copy_opened(file))
    # No provisional wrapper owns a close obligation. Publication is the
    # only place that can attach the parent's current stream.
    store_ptr(out, _STREAM, null())
    store_i32(out, _CLOSED, 1)
    if standard == 0:
        py_gc_track(out)
    return out


@c_abi_export("pcc_file_layer")
def pcc_file_layer(file):
    """NEW reference to the file below: a text file's ``buffer``, a buffered
    file's ``raw``."""
    slot = _lower_slot(file)
    pcc_py_gc_minor_graph_lock()
    lower = pcc_gc_load_ptr(file, slot)
    detached: int = 1 if (load_i64(file, _METADATA) & _DETACHED) != 0 else 0
    pending: int = load_i32(file, _IO_CLOSE_PENDING)
    py_incref(lower)
    pcc_py_gc_minor_graph_unlock()
    if detached != 0:
        py_decref(lower)
        return _fail(_VALUE_ERROR, cstr("underlying buffer has been detached"))
    if ptr_is_null(lower) == 0:
        return lower
    if pending != 0:
        return _fail(_VALUE_ERROR, cstr("file close already pending"))
    made = _new_lower(file)
    if ptr_is_null(made) != 0:
        return null()
    pcc_py_gc_minor_graph_lock()
    lower = pcc_gc_load_ptr(file, slot)
    detached = 1 if (load_i64(file, _METADATA) & _DETACHED) != 0 else 0
    pending = load_i32(file, _IO_CLOSE_PENDING)
    if detached != 0:
        lower = null()
    elif ptr_is_null(lower) != 0 and pending != 0:
        # Do not attach a new unreserved resource to a linked retirement.
        pass
    elif ptr_is_null(lower) != 0:
        # Close and detach use the same graph lease to surrender custody.
        # Read the stream now, never reuse a pre-allocation sample.
        store_ptr(made, _STREAM, load_ptr(file, _STREAM))
        store_i32(made, _CLOSED, load_i32(file, _CLOSED))
        if (load_i64(made, _METADATA) & _STANDARD) != 0:
            atomic_rmw_i32("or", made, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
        pcc_gc_store_ptr(file, slot, made)
        lower = made
        made = null()
    else:
        py_incref(lower)
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(made) == 0:
        # Losing allocations stayed closed and own no stream to retire.
        py_decref(made)
    if detached != 0:
        return _fail(_VALUE_ERROR, cstr("underlying buffer has been detached"))
    if ptr_is_null(lower) != 0 and pending != 0:
        return _fail(_VALUE_ERROR, cstr("file close already pending"))
    return lower


@c_abi_export("pcc_file_dict")
def pcc_file_dict(file, create: int):
    """NEW reference to ``file.__dict__``. There is none, NULL, until
    ``create`` asks for it. As in CPython a FileIO keeps its name there and a
    text file the mode ``open`` was given."""
    slot = ptr_add(file, _DICT)
    pcc_py_gc_minor_graph_lock()
    attributes = pcc_gc_load_ptr(file, slot)
    py_incref(attributes)
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(attributes) == 0 or create == 0:
        return attributes
    kept = null()
    kind: int = py_file_type_kind(file)
    if kind == 4:
        kept = cstr("name")
    elif kind == 0:
        kept = cstr("mode")
    made = py_dict_new()
    if ptr_is_null(made) != 0:
        return null()
    if ptr_is_null(kept) == 0:
        value = py_file_getattr(file, kept)
        if ptr_is_null(value) == 0:
            _dict_store(made, kept, value)
            py_decref(value)
        if py_err_occurred() != 0:
            py_decref(made)
            return null()
    pcc_py_gc_minor_graph_lock()
    attributes = pcc_gc_load_ptr(file, slot)
    if ptr_is_null(attributes) != 0:
        pcc_gc_store_ptr(file, slot, made)
        attributes = made
        made = null()
    else:
        py_incref(attributes)
    pcc_py_gc_minor_graph_unlock()
    py_decref(made)
    return attributes


def _dict_store(attributes, name, value) -> int:
    """Set ``name`` to ``value``, or remove it for NULL: 0, -1 with an
    exception, 1 when there is no such name to remove."""
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return -1
    removed: int = 0
    if ptr_is_null(value) != 0:
        removed = py_dict_del(attributes, key)
    else:
        py_dict_set(attributes, key, value)
    py_decref(key)
    if py_err_occurred() != 0:
        return -1
    return 0 if removed == 0 else 1


@c_abi_export("pcc_file_dict_value")
def pcc_file_dict_value(file, name):
    """NEW value of ``name`` in the file's dictionary; NULL without an
    exception when it is not there."""
    attributes = pcc_file_dict(file, 0)
    if ptr_is_null(attributes) != 0:
        return null()
    value = null()
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) == 0:
        value = py_dict_get(attributes, key)
        py_decref(key)
    py_decref(attributes)
    return value


def _is_one_of(name, first, second, third) -> int:
    if strcmp(name, first) == 0 or strcmp(name, second) == 0 or strcmp(name, third) == 0:
        return 1
    return 0


@c_abi_export("py_file_store")
def py_file_store(file, name, value) -> int:
    """Set attribute ``name`` of a file, or delete it when ``value`` is NULL.
    0; -1 with an exception; 1 when there is no such attribute to delete; 2
    when it is one of the type's attributes, which no file can replace."""
    kind: int = py_file_type_kind(file)
    member: int = 0
    if _is_one_of(name, cstr("closed"), cstr("__dict__"), cstr("__class__")) != 0:
        return 2
    if kind == 4:
        if _is_one_of(name, cstr("closefd"), cstr("mode"), cstr("closed")) != 0:
            return 2
    elif kind != 0:
        if _is_one_of(name, cstr("name"), cstr("mode"), cstr("closed")) != 0:
            return 2
        member = 1 if strcmp(name, cstr("raw")) == 0 else 0
    else:
        if _is_one_of(name, cstr("name"), cstr("buffer"), cstr("errors")) != 0:
            return 2
        if strcmp(name, cstr("newlines")) == 0:
            return 2
        member = _is_one_of(name, cstr("encoding"), cstr("line_buffering"), cstr("write_through"))
    if member != 0:
        _fail(_ATTRIBUTE_ERROR, cstr("readonly attribute"))
        return -1
    attributes = pcc_file_dict(file, 1)
    if ptr_is_null(attributes) != 0:
        return -1
    status: int = _dict_store(attributes, name, value)
    py_decref(attributes)
    return status


@c_abi_export("pcc_file_lower_operation")
def pcc_file_lower_operation(file, code: int, operand, size: int):
    """The methods from ``detach`` on, whose codes py_file gives."""
    if code == _DETACH:
        return _detach(file)
    if code == _READALL:
        # A raw file's message, whatever a buffered file would say.
        if ptr_is_null(pcc_file_open_for(file, cstr(""))) != 0:
            return null()
        if (load_i64(file, _METADATA) & _READABLE) == 0:
            return pcc_file_unsupported(cstr("File not open for reading"))
        return pcc_file_read_all(file)
    if code == _READ1:
        return _read1(file, size)
    if code == _PEEK:
        return _peek(file)
    return _readinto(file, operand, 1 if code != _READINTO else 0)


def _native_layer_open_locked(lower) -> int:
    # A raw layer may have won its own close while the top-level flush ran.
    # Follow native owning edges only, with custody publication/retirement
    # excluded by the graph lease. No I/O or user lookup here.
    current = lower
    while ptr_is_null(current) == 0:
        if (_tag(current) != PY_TYPE_FILE or load_i32(current, _CLOSED) != 0
                or load_i32(current, _IO_CLOSE_PENDING) != 0):
            return 0
        if (load_i64(current, _METADATA) & (_DETACHED | _LIBRARY_TEXT)) != 0:
            return 0
        current = pcc_gc_load_ptr(current, _lower_slot(current))
    return 1


def _detach(file):
    """Give the file below away; this one is of no use from then on."""
    flushed = py_file_flush(file)
    if ptr_is_null(flushed) != 0:
        return null()
    py_decref(flushed)
    lower = pcc_file_layer(file)
    if ptr_is_null(lower) != 0:
        return null()
    # Flushing can call out. Revalidate the current lower owner and commit
    # the detach as one custody transfer, serialized with close/publication.
    pcc_py_gc_minor_graph_lock()
    metadata: int = load_i64(file, _METADATA)
    accepted: int = 0
    if ((metadata & (_DETACHED | _LIBRARY_TEXT)) == 0 and load_i32(file, _CLOSED) == 0
            and ptr_eq(pcc_gc_load_ptr(file, _lower_slot(file)), lower) != 0
            and _native_layer_open_locked(lower) != 0):
        store_i64(file, _METADATA, metadata | _DETACHED)
        store_ptr(file, _STREAM, null())
        # The returned reference owns lower independently of this edge.
        pcc_gc_store_ptr(file, _lower_slot(file), null())
        accepted = 1
    pcc_py_gc_minor_graph_unlock()
    if accepted == 0:
        py_decref(lower)
        return _fail(_VALUE_ERROR, cstr("file is closed or has been detached"))
    pcc_file_forget(file)
    return lower


def _written_first(file) -> int:
    """What was written comes before what is read next: 0, or -1 with the
    error set."""
    if (load_i64(file, _METADATA) & _WRITABLE) == 0:
        return 0
    flushed = py_file_flush(file)
    if ptr_is_null(flushed) != 0:
        return -1
    py_decref(flushed)
    return 0


def _read1(file, size: int):
    if (load_i64(file, _METADATA) & (_READABLE | _DETACHED)) == 0:
        return pcc_file_unsupported(cstr("read1"))
    if ptr_is_null(pcc_file_open_for(file, cstr("read of closed file"))) != 0:
        return null()
    if size < 0:
        size = _READ_AHEAD
    if size == 0:
        return py_bytes_new(cstr(""), 0)
    if pcc_file_ahead(file) == 0:
        if _written_first(file) != 0:
            return null()
        if size > _READ_AHEAD:
            data = malloc(size)
            if ptr_is_null(data) != 0:
                return _fail(_MEMORY_ERROR, cstr("cannot allocate file read result"))
            received: int = pcc_file_receive(file, data, size)
            out = null()
            if received != -1:
                out = py_bytes_new(data, received if received > 0 else 0)
            free(data)
            return out
        if pcc_file_fill(file, size) == -1:
            return null()
    return pcc_file_take(file, size)


def _peek(file):
    """The bytes that wait, after one read when none did; they stay."""
    if ptr_is_null(pcc_file_open_for(file, cstr("peek of closed file"))) != 0:
        return null()
    if pcc_file_ahead(file) == 0:
        if _written_first(file) != 0:
            return null()
        if pcc_file_fill(file, _READ_AHEAD) == -1:
            return null()
    waiting: int = pcc_file_ahead(file)
    if waiting <= 0:
        return py_bytes_new(cstr(""), 0)
    state = load_ptr(file, _STATE)
    return py_bytes_new(
        ptr_add(load_ptr(state, _STATE_DATA), load_i64(state, _STATE_POSITION)), waiting)


def _writable_view(file, operand, once: int):
    """memoryview(operand), NEW, when it can be written to."""
    message = cstr("readinto() argument must be read-write bytes-like object, not ")
    if (load_i64(file, _METADATA) & _RAW) != 0:
        message = cstr("readinto() argument 1 must be read-write bytes-like object, not ")
    elif once != 0:
        message = cstr("readinto1() argument must be read-write bytes-like object, not ")
    tag: int = _tag(operand)
    if (tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_MEMORYVIEW
            and (tag == PY_TYPE_BYTES or py_obj_special_state(operand, cstr("__buffer__")) != 1)):
        py_raise_type_named_error(message, operand, cstr(""))
        return null()
    view = py_memoryview_new(operand)
    if ptr_is_null(view) != 0:
        return null()
    if load_i32(view, PYMEMORYVIEWOBJECT_READONLY_OFFSET) != 0:
        py_decref(view)
        py_raise_type_named_error(message, operand, cstr(""))
        return null()
    return view


def _readinto(file, operand, once: int):
    view = _writable_view(file, operand, once)
    if ptr_is_null(view) != 0:
        return null()
    # The view keeps the buffer's memory in place until it goes.
    result = _readinto_view(file, view, once)
    py_decref(view)
    return result


def _readinto_view(file, view, once: int):
    metadata: int = load_i64(file, _METADATA)
    if (metadata & (_READABLE | _RAW | _DETACHED)) == 0:
        return pcc_file_unsupported(cstr("read1") if once != 0 else cstr("read"))
    if ptr_is_null(pcc_file_open_for(file, cstr("readinto of closed file"))) != 0:
        return null()
    if (metadata & _READABLE) == 0:
        return pcc_file_unsupported(cstr("File not open for reading"))
    data = py_memoryview_bytes_data(view)
    if ptr_is_null(data) != 0:
        return null()
    size: int = py_memoryview_bytes_len(view)
    if pcc_file_ahead(file) == 0 and _written_first(file) != 0:
        return null()
    total: int = 0
    received: int = 1
    while received > 0 and total < size:
        if ((metadata & _RAW) == 0 and size - total < _READ_AHEAD
                and pcc_file_ahead(file) == 0):
            received = pcc_file_fill(file, _READ_AHEAD)
            if received <= 0:
                break
        received = pcc_file_receive(file, ptr_add(data, total), size - total)
        if received > 0:
            total = total + received
        if once != 0 or (metadata & _RAW) != 0:
            break
    if received == -1:
        return null()
    if received == -2 and total == 0:
        return _none()
    return py_int_from_i64(total)


@c_abi_export("pcc_file_newlines")
def pcc_file_newlines(seen: int):
    """``newlines`` for the line ends seen: 1 "\\n", 2 "\\r", 4 "\\r\\n"."""
    if seen == 0:
        return _none()
    if seen == 1:
        return py_str_new(cstr("\n"), 1)
    if seen == 2:
        return py_str_new(cstr("\r"), 1)
    if seen == 4:
        return py_str_new(cstr("\r\n"), 2)
    kinds = py_tuple_new(3 if seen == 7 else 2)
    if ptr_is_null(kinds) != 0:
        return null()
    index: int = 0
    # In the order "\r", "\n", "\r\n".
    order: int = 0
    while order < 3:
        bit: int = 2
        text = cstr("\r")
        if order == 1:
            bit = 1
            text = cstr("\n")
        elif order == 2:
            bit = 4
            text = cstr("\r\n")
        if (seen & bit) != 0:
            item = py_str_new(text, strlen(text))
            py_tuple_set_item(kinds, index, item)
            py_decref(item)
            index = index + 1
        order = order + 1
    return kinds


# ---- reconfigure --------------------------------------------------------


@c_abi_export("pcc_file_reconfigure_function")
def pcc_file_reconfigure_function(file):
    """``file.reconfigure``: a function that binds CPython's keywords."""
    captures = py_tuple_new(1)
    if ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, file)
    target = py_func_new_named(_reconfigure_entry, captures, cstr("reconfigure"))
    py_decref(captures)
    if ptr_is_null(target) != 0:
        return null()
    signature = py_member_signature_new(5)
    if ptr_is_null(signature) != 0:
        py_decref(target)
        return null()
    none = global_load_ptr("py_None")
    # None is a value of ``newline``: an omitted one is Ellipsis.
    omitted = global_load_ptr("py_Ellipsis")
    status: int = py_member_formal(signature, 0, cstr("encoding"), _KEYWORD_ONLY, none)
    status = status | py_member_formal(signature, 1, cstr("errors"), _KEYWORD_ONLY, none)
    status = status | py_member_formal(signature, 2, cstr("newline"), _KEYWORD_ONLY, omitted)
    status = status | py_member_formal(signature, 3, cstr("line_buffering"), _KEYWORD_ONLY, none)
    status = status | py_member_formal(signature, 4, cstr("write_through"), _KEYWORD_ONLY, none)
    function = null()
    if status == 0:
        function = py_func_with_signature(target, signature, cstr("reconfigure"))
    py_decref(signature)
    py_decref(target)
    return function


def _reconfigure_entry(captures, arguments):
    file = py_tuple_get(captures, 0)
    encoding = py_tuple_get(arguments, 0)
    errors = py_tuple_get(arguments, 1)
    newline = py_tuple_get(arguments, 2)
    line_buffering = py_tuple_get(arguments, 3)
    write_through = py_tuple_get(arguments, 4)
    result = null()
    if _reconfigure(file, encoding, errors, newline, line_buffering, write_through) == 0:
        result = _none()
    py_decref(write_through)
    py_decref(line_buffering)
    py_decref(newline)
    py_decref(errors)
    py_decref(encoding)
    py_decref(file)
    return result


def _has_read(file) -> int:
    """Whether decoded text waits, which ties the file to its codec."""
    state = load_ptr(file, _STATE)
    if ptr_is_null(state) != 0:
        return 0
    if load_i64(state, _STATE_EOF) != 0 and load_i64(state, _STATE_POSITION) >= load_i64(state, _STATE_LENGTH):
        return 0
    return 1


def _name_argument(value, message) -> int:
    if _is_none(value) != 0 or is_tagged_int(value) == 0 and _tag(value) == PY_TYPE_STR:
        return 0
    if _is_none(value) == 0:
        py_raise_type_named_error(message, value, cstr(""))
    return -1


def _reconfigure(file, encoding, errors, newline, line_buffering, write_through) -> int:
    if _name_argument(encoding, cstr("reconfigure() argument 'encoding' must be str or None, not ")) != 0:
        return -1
    if _name_argument(errors, cstr("reconfigure() argument 'errors' must be str or None, not ")) != 0:
        return -1
    changes_newline: int = 1 if ptr_eq(newline, global_load_ptr("py_Ellipsis")) == 0 else 0
    changes_codec: int = 1 if _is_none(encoding) == 0 or _is_none(errors) == 0 else 0
    if ptr_is_null(pcc_file_open_for(file, null())) != 0:
        return -1
    if (changes_newline != 0 or changes_codec != 0) and _has_read(file) != 0:
        pcc_file_unsupported(cstr(
            "It is not possible to set the encoding or newline of stream after the first read"))
        return -1
    expected_metadata: int = load_i64(file, _METADATA)
    metadata: int = expected_metadata
    if changes_newline != 0:
        mode: int = pcc_file_newline_argument(newline, cstr("reconfigure() argument 'newline' must be str or None, not "))
        if mode < 0:
            return -1
        metadata = (metadata & ~(7 << _NEWLINE_SHIFT)) | (mode << _NEWLINE_SHIFT)
    if _is_none(line_buffering) == 0:
        metadata = metadata & ~_LINE_BUFFERED
        if py_obj_truthy(line_buffering) != 0:
            metadata = metadata | _LINE_BUFFERED
    if _is_none(write_through) == 0:
        metadata = metadata & ~_WRITE_THROUGH
        if py_obj_truthy(write_through) != 0:
            metadata = metadata | _WRITE_THROUGH
    if py_err_occurred() != 0:
        return -1
    flushed = py_file_flush(file)
    if ptr_is_null(flushed) != 0:
        return -1
    py_decref(flushed)
    if _is_none(encoding) == 0 and _native_codec(encoding) == 0:
        return _use_library_text(file, expected_metadata, metadata, encoding, errors)
    if changes_codec != 0:
        metadata = _change_codec(file, metadata, encoding, errors)
        if metadata < 0:
            return -1
    if changes_newline != 0 or changes_codec != 0:
        pcc_file_forget(file)
    store_i64(file, _METADATA, metadata)
    standard: int = metadata & _STANDARD
    if standard > 1:
        # print() writes UTF-8 to a standard stream itself, unless the stream
        # is no longer what it was made as.
        policy: int = (metadata >> _POLICY_SHIFT) & 15
        plain: int = 0
        if load_i8(target_sys_platform(), 0) != 119:
            plain = 2 << _NEWLINE_SHIFT
        same: int = 0
        if ((metadata & (_SIGNATURE | (3 << _CODEC_SHIFT))) == 0
                and (metadata & (7 << _NEWLINE_SHIFT)) == plain
                and policy == (5 if standard == 3 else 3)):
            same = 1
        pcc_sys_stream_follow(standard - 1, same)
    return 0


def _native_codec(encoding) -> int:
    if _text_is(encoding, cstr("locale")) != 0:
        return 1
    py_text_codec_id(encoding)
    if py_err_occurred() == 0:
        return 1
    py_clear_exception()
    return 0


def _newline_object(mode: int):
    """NEW: the ``newline`` that open() was given for the mode."""
    if mode == 0:
        return _none()
    if mode == 2:
        return py_str_new(cstr("\n"), 1)
    if mode == 3:
        return py_str_new(cstr("\r"), 1)
    if mode == 4:
        return py_str_new(cstr("\r\n"), 2)
    return py_str_new(cstr(""), 0)


def _give(arguments, index: int, item) -> None:
    """Move ``item`` into the tuple."""
    if ptr_is_null(item) == 0:
        py_tuple_set_item(arguments, index, item)
        py_decref(item)


def _use_library_text(file, expected_metadata: int, metadata: int, encoding, errors) -> int:
    """Construct a non-closing provisional wrapper, then transfer custody."""
    maker = pcc_file_linked_function(cstr("_recode_text"))
    if ptr_is_null(maker) != 0:
        if py_err_occurred() == 0:
            py_text_codec_id(encoding)
        return -1
    lower = pcc_file_layer(file)
    if ptr_is_null(lower) != 0:
        py_decref(maker)
        return -1
    # Keep a real owner of the old lower throughout arbitrary codec callbacks.
    pcc_py_gc_minor_graph_lock()
    stream = load_ptr(file, _STREAM)
    admitted: int = 0
    if (load_i64(file, _METADATA) == expected_metadata
            and (expected_metadata & (_DETACHED | _LIBRARY_TEXT)) == 0
            and load_i32(file, _CLOSED) == 0 and ptr_is_null(stream) == 0
            and ptr_eq(pcc_gc_load_ptr(file, _lower_slot(file)), lower) != 0
            and _native_layer_open_locked(lower) != 0):
        admitted = 1
    pcc_py_gc_minor_graph_unlock()
    if admitted == 0:
        py_decref(lower)
        py_decref(maker)
        _fail(_VALUE_ERROR, cstr("file changed during reconfigure"))
        return -1
    arguments = py_tuple_new(7)
    if ptr_is_null(arguments) != 0:
        py_decref(lower)
        py_decref(maker)
        return -1
    py_tuple_set_item(arguments, 0, lower)
    _give(arguments, 1, py_file_getattr(file, cstr("mode")))
    _give(arguments, 2, py_bool_from_bit(1 if (metadata & _LINE_BUFFERED) != 0 else 0))
    _give(arguments, 3, py_bool_from_bit(1 if (metadata & _WRITE_THROUGH) != 0 else 0))
    py_tuple_set_item(arguments, 4, encoding)
    py_tuple_set_item(arguments, 5, errors)
    _give(arguments, 6, _newline_object((metadata >> _NEWLINE_SHIFT) & 7))
    text = null()
    if py_err_occurred() == 0:
        text = py_obj_call(maker, arguments, null())
    py_decref(arguments)
    py_decref(maker)
    if ptr_is_null(text) != 0:
        py_decref(lower)
        return -1
    # The maker may have reentered the FILE API, or another mutator may
    # have won close/detach/recode. Never publish over a changed owner.
    accepted: int = 0
    pcc_py_gc_minor_graph_lock()
    if (load_i64(file, _METADATA) == expected_metadata
            and load_i32(file, _CLOSED) == 0
            and ptr_eq(load_ptr(file, _STREAM), stream) != 0
            and ptr_eq(pcc_gc_load_ptr(file, _lower_slot(file)), lower) != 0
            and _native_layer_open_locked(lower) != 0):
        # Old lower still has the counted local owner: replacing the slot
        # cannot invoke its terminal callback in the graph transaction.
        pcc_file_forget(file)
        pcc_gc_store_ptr(file, _lower_slot(file), text)
        store_ptr(file, _STREAM, null())
        store_i64(file, _METADATA, metadata | _LIBRARY_TEXT)
        accepted = 1
    pcc_py_gc_minor_graph_unlock()
    # A provisional library wrapper never closes the borrowed stream from
    # its destructor. Native FILE is the exclusive close dispatcher on win.
    py_decref(text)
    py_decref(lower)
    if accepted == 0:
        _fail(_VALUE_ERROR, cstr("file changed during reconfigure"))
        return -1
    standard: int = metadata & _STANDARD
    if standard > 1:
        pcc_sys_stream_follow(standard - 1, 0)
    return 0


def _change_codec(file, metadata: int, encoding, errors) -> int:
    """``metadata`` with the new codec and error handler, whose names the
    file's attributes repeat from now on; -1 with the error set."""
    made_encoding = null()
    made_errors = null()
    policy: int = (metadata >> _POLICY_SHIFT) & 15
    if _is_none(encoding) == 0:
        if _text_is(encoding, cstr("locale")) != 0:
            made_encoding = py_str_new(cstr("utf-8"), 5)
            encoding = made_encoding
        codec: int = py_text_codec_id(encoding)
        if py_err_occurred() != 0:
            py_decref(made_encoding)
            return -1
        metadata = metadata & ~(_SIGNATURE | (3 << _CODEC_SHIFT))
        if codec == 5:
            metadata = metadata | _SIGNATURE
        else:
            metadata = metadata | (codec << _CODEC_SHIFT)
        if _is_none(errors) != 0:
            made_errors = py_str_new(cstr("strict"), 6)
            errors = made_errors
    else:
        encoding = null()
    policy = py_text_error_id(errors)
    if policy < 0:
        policy = 8
    if py_err_occurred() != 0 or pcc_file_set_opened(file, null(), encoding, errors) != 0:
        metadata = -1
    else:
        metadata = (metadata & ~(15 << _POLICY_SHIFT)) | (policy << _POLICY_SHIFT)
    py_decref(made_encoding)
    py_decref(made_errors)
    return metadata


def _text_is(value, text) -> int:
    length: int = strlen(text)
    if py_str_byte_len(value) != length:
        return 0
    data = py_str_utf8(value)
    index: int = 0
    while index < length:
        if load_i8(data, index) != load_i8(text, index):
            return 0
        index = index + 1
    return 1


# ---- repr ---------------------------------------------------------------


def _kind_text(kind: int):
    if kind == 0:
        return cstr("<_io.TextIOWrapper")
    if kind == 1:
        return cstr("<_io.BufferedReader")
    if kind == 2:
        return cstr("<_io.BufferedWriter")
    if kind == 3:
        return cstr("<_io.BufferedRandom")
    return cstr("<_io.FileIO")


def _add_text(parts, count: int, text) -> int:
    item = py_str_new(text, strlen(text))
    store_ptr(parts, count * C_POINTER_SIZE, item)
    return count + 1


def _add_attribute(parts, count: int, file, label, name) -> int:
    """`` label=repr(file.name)``, or nothing when there is no such value."""
    value = py_file_getattr(file, name)
    if ptr_is_null(value) != 0:
        py_clear_exception()
        return count
    count = _add_text(parts, count, label)
    store_ptr(parts, count * C_POINTER_SIZE, py_obj_repr(value))
    py_decref(value)
    return count + 1


def _descriptor_text(file):
    """`` fd=6``: what a FileIO without a name shows."""
    parts = stack_alloc(2 * C_POINTER_SIZE)
    count: int = _add_text(parts, 0, cstr(" fd="))
    number = py_int_from_i64(fileno(load_ptr(file, _STREAM)))
    store_ptr(parts, count * C_POINTER_SIZE, py_obj_repr(number))
    py_decref(number)
    return _join_parts(parts, count + 1)


@c_abi_export("py_file_repr")
def py_file_repr(file):
    if (load_i64(file, _METADATA) & _LIBRARY_TEXT) != 0:
        return py_obj_repr(pcc_gc_load_ptr(file, _lower_slot(file)))
    parts = stack_alloc(12 * C_POINTER_SIZE)
    kind: int = py_file_type_kind(file)
    count: int = _add_text(parts, 0, _kind_text(kind))
    closed: int = 0
    if kind == 4:
        closed = load_i32(file, _CLOSED)
    if closed != 0:
        count = _add_text(parts, count, cstr(" [closed]"))
    else:
        named: int = _add_attribute(parts, count, file, cstr(" name="), cstr("name"))
        if named == count and kind == 4 and ptr_is_null(load_ptr(file, _STREAM)) == 0:
            store_ptr(parts, count * C_POINTER_SIZE, _descriptor_text(file))
            named = count + 1
        count = named
    if kind == 0 or kind == 4 and closed == 0:
        count = _add_attribute(parts, count, file, cstr(" mode="), cstr("mode"))
    if kind == 0:
        count = _add_attribute(parts, count, file, cstr(" encoding="), cstr("encoding"))
    if kind == 4 and closed == 0:
        count = _add_attribute(parts, count, file, cstr(" closefd="), cstr("closefd"))
    count = _add_text(parts, count, cstr(">"))
    return _join_parts(parts, count)


def _join_parts(parts, count: int):
    """The texts one after another; every one of them is released."""
    total: int = 0
    failed: int = 0
    index: int = 0
    while index < count:
        part = load_ptr(parts, index * C_POINTER_SIZE)
        if ptr_is_null(part) != 0:
            failed = 1
        else:
            total = total + py_str_byte_len(part)
        index = index + 1
    data = null()
    if failed == 0:
        data = malloc(total + 1)
    out = null()
    at: int = 0
    index = 0
    while index < count:
        part = load_ptr(parts, index * C_POINTER_SIZE)
        if ptr_is_null(data) == 0:
            memcpy(ptr_add(data, at), py_str_utf8(part), py_str_byte_len(part))
            at = at + py_str_byte_len(part)
        py_decref(part)
        index = index + 1
    if ptr_is_null(data) == 0:
        out = py_str_new(data, total)
        free(data)
    elif failed == 0:
        _fail(_MEMORY_ERROR, cstr("cannot allocate a file's repr"))
    return out
