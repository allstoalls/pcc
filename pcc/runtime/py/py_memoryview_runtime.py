"""memoryview: the view object, its items, slices and casts, and its members.

https://docs.python.org/3/library/stdtypes.html#memory-views

A view describes elements inside one bytes or bytearray object, its base:
the address of the first element, an item format, a shape and a stride per
dimension (PyMemoryViewObject in py_internal.h). Slicing, cast() and
memoryview(view) build another view of the same base and copy no element, so
a write through one view is seen through the base and every other view.

Lifetime. Each view owns one reference to its base and counts one export of a
bytearray base, whose length and storage therefore stay fixed. release()
gives both back and clears the start address, which is what a released view
is recognised by; the other views of the base are unaffected. A view with a
live C buffer record refuses release(). Every operation that runs user code
(__index__, __float__, __eq__) checks for release again before it touches the
elements. Releasing a view in one thread while another thread reads its
elements is not excluded; the program synchronises that itself.

Errors and messages are CPython 3.15's (Objects/memoryobject.c).

The attributes and methods are members of the memoryview type object, which
py_class installs as it does int's and float's (py_number_members).
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_double, c_ptr, c_int32, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYINTOBJECT_DIGITS_OFFSET,
    PYINTOBJECT_NDIGITS_OFFSET,
    PYINTOBJECT_SIGN_OFFSET,
    PYMEMORYVIEWOBJECT_BASE_OFFSET,
    PYMEMORYVIEWOBJECT_BUFFER_OFFSET,
    PYMEMORYVIEWOBJECT_DIMS_OFFSET,
    PYMEMORYVIEWOBJECT_EXPORTS_OFFSET,
    PYMEMORYVIEWOBJECT_HASH_OFFSET,
    PYMEMORYVIEWOBJECT_FORMAT_OFFSET,
    PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET,
    PYMEMORYVIEWOBJECT_NBYTES_OFFSET,
    PYMEMORYVIEWOBJECT_NDIM_OFFSET,
    PYMEMORYVIEWOBJECT_READONLY_OFFSET,
    PYMEMORYVIEWOBJECT_START_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYBYTEARRAYOBJECT_EXPORTS_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_ELLIPSIS,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_MANAGED_BUFFER,
    PY_TYPE_NONE,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    atomic_load_i64,
    cstr,
    define_global_ptr_null,
    f32_narrow,
    f64_bits,
    free,
    global_load_ptr,
    global_store_ptr,
    i64_to_float,
    int_to_ptr,
    is_tagged_int,
    load_f64,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    malloc,
    memcpy,
    memmove,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_f32,
    store_f64,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
    tag_int,
    target_sys_platform,
    wrapping_mul_i64,
)

pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_thread_world_stop_epoch_held = extern("pcc_thread_world_stop_epoch_held", (), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_memoryview_free_owned_buffer = extern("pcc_memoryview_free_owned_buffer", (c_ptr,), c_void)
pcc_capi_exporter_view = extern("pcc_capi_exporter_view", (c_ptr,), c_ptr)
pcc_capi_managed_buffer_exporter = extern("pcc_capi_managed_buffer_exporter", (c_ptr,), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_bytearray_view_export = extern("py_bytearray_view_export", (c_ptr, c_int64), c_void)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,), c_ptr)
py_bytes_member_call = extern("py_bytes_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_bytes_member_signature = extern("py_bytes_member_signature", (c_int64,), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_add = extern("py_int_add", (c_ptr, c_ptr), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_value_of = extern("py_float_value_of", (c_ptr,), c_double)
py_complex_new = extern("py_complex_new", (c_double, c_double), c_ptr)
py_complex_from_object = extern("py_complex_from_object", (c_ptr,), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_instance_getattr = extern("py_instance_getattr", (c_ptr, c_ptr), c_ptr)
py_builtin_generic_alias = extern("py_builtin_generic_alias", (c_ptr, c_ptr), c_ptr)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_sequence_index_i64 = extern("py_sequence_index_i64", (c_ptr, c_ptr, c_ptr), c_int64)
py_slice_index_i64 = extern("py_slice_index_i64", (c_ptr, c_int64), c_int64)
py_member_signature_new = extern("py_member_signature_new", (c_int64,), c_ptr)
py_member_formal = extern("py_member_formal", (c_ptr, c_int64, c_ptr, c_int64, c_ptr), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise_conversion_result_error = extern("py_raise_conversion_result_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_argument_error = extern("py_raise_argument_error", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)

_EXC_VALUE_ERROR = 2
_EXC_TYPE_ERROR = 3
_EXC_INDEX_ERROR = 5
_EXC_NOT_IMPLEMENTED = 11
_EXC_OVERFLOW_ERROR = 15
_EXC_MEMORY_ERROR = 19
_EXC_BUFFER_ERROR = 62

_MAX_NDIM = 64
_MAX_SSIZE = 9223372036854775807
_WORD = 8
# The object holds a format of up to seven characters. This bit, in the byte
# after them, marks the address of a longer one.
_FORMAT_BYTES = 7
_LONG_FORMAT = 72057594037927936  # 1 << 56, which would not be a constant here

# Format characters, by code point.
_F_BOOL = 63         # ?
_F_NATIVE = 64       # @
_F_UBYTE = 66        # B
_F_ULONG = 76        # L
_F_NSIZE = 78        # N
_F_UINT = 73         # I
_F_USHORT = 72       # H
_F_POINTER = 80      # P
_F_ULONGLONG = 81    # Q
_F_COMPLEX = 90      # Z, followed by f or d
_F_SBYTE = 98        # b
_F_CHAR = 99         # c
_F_DOUBLE = 100      # d
_F_HALF = 101        # e
_F_FLOAT = 102       # f
_F_SHORT = 104       # h
_F_INT = 105         # i
_F_LONG = 108        # l
_F_SSIZE = 110       # n
_F_LONGLONG = 113    # q
# The characters of an array, which a view shows but does not convert.
_F_WCHAR = 117       # u
_F_UCS4 = 119        # w


def _tag(value) -> int:
    if ptr_is_null(value) != 0:
        return -1
    if is_tagged_int(value) != 0:
        return PY_TYPE_INT
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


# A conditional expression over raw pointers retains the selected one as an
# object, so this module selects pointers with statements.


def _str_payload(value):
    """The exact str a str (sub)class instance holds, borrowed, or NULL."""
    if is_tagged_int(value) != 0:
        return null()
    return py_str_payload(value)


def _bytes_payload(value):
    """The exact bytes a bytes (sub)class instance holds, borrowed, or NULL."""
    if is_tagged_int(value) != 0:
        return null()
    return py_bytes_payload(value)


def _raise(kind: int, message):
    py_raise_owned(py_exc_new(kind, message))
    return null()


def _fail(kind: int, message) -> int:
    py_raise_owned(py_exc_new(kind, message))
    return -1


def _bool(bit: int):
    result = py_bool_from_bit(bit)
    py_incref(result)
    return result


def _none():
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


def _append(message, at: int, text) -> int:
    index: int = 0
    while load_i8(text, index) != 0:
        store_i8(message, at, load_i8(text, index))
        at = at + 1
        index = index + 1
    store_i8(message, at, 0)
    return at


def _append_decimal(message, at: int, value: int) -> int:
    digits = stack_alloc(24)
    count: int = 0
    while count == 0 or value > 0:
        store_i8(digits, count, 48 + value % 10)
        value = value // 10
        count = count + 1
    while count > 0:
        count = count - 1
        store_i8(message, at, load_i8(digits, count))
        at = at + 1
    store_i8(message, at, 0)
    return at


# ---- the object ----------------------------------------------------------------


def _start(view):
    return load_ptr(view, PYMEMORYVIEWOBJECT_START_OFFSET)


def _ndim(view) -> int:
    return load_i32(view, PYMEMORYVIEWOBJECT_NDIM_OFFSET)


def _itemsize(view) -> int:
    return load_i64(view, PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET)


def _format(view):
    """The view's format string: in the object, or a longer one's address
    below the byte that then is not 0."""
    if load_i8(view, PYMEMORYVIEWOBJECT_FORMAT_OFFSET + _FORMAT_BYTES) != 0:
        return int_to_ptr(load_i64(view, PYMEMORYVIEWOBJECT_FORMAT_OFFSET) & (_LONG_FORMAT - 1))
    return ptr_add(view, PYMEMORYVIEWOBJECT_FORMAT_OFFSET)


@c_abi_export("py_memoryview_format")
def py_memoryview_format(view):
    return _format(view)


def _readonly(view) -> int:
    return load_i32(view, PYMEMORYVIEWOBJECT_READONLY_OFFSET)


def _shape(view):
    return ptr_add(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET)


def _strides(view):
    return ptr_add(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET + _ndim(view) * _WORD)


@c_abi_export("py_memoryview_released")
def py_memoryview_released(view) -> int:
    """Whether ``view`` was released; nothing is raised."""
    return 1 if ptr_is_null(_start(view)) != 0 else 0


def _live(view) -> int:
    """0 for a usable view; -1 with ValueError for a released one."""
    if ptr_is_null(_start(view)) != 0:
        return _fail(_EXC_VALUE_ERROR, cstr("operation forbidden on released memoryview object"))
    return 0


def _export_storage(base):
    """The actual bytearray storage, borrowed through the held base."""
    tag: int = _tag(base)
    if tag == PY_TYPE_BYTEARRAY:
        return base
    if tag != PY_TYPE_BYTES and tag != -1:
        return py_bytearray_payload(base)
    return null()


def _count_export(base, delta: int) -> None:
    """The view owns its exporter. Only the payload counts resize exclusions."""
    storage = _export_storage(base)
    if ptr_is_null(storage) == 0:
        py_bytearray_view_export(storage, delta)


def _publish(view):
    # All raw layout words and the counted base/export must precede tracking.
    if ptr_is_null(view) == 0:
        py_gc_track(view)
    return view


def _new(base, ndim: int, itemsize: int, text, readonly: int):
    """A view object of ``base`` with its shape, strides, size and start
    still to be filled; NEW, or NULL with MemoryError."""
    view = pcc_gc_alloc(PYMEMORYVIEWOBJECT_DIMS_OFFSET + ndim * 2 * _WORD, PY_TYPE_MEMORYVIEW, 0)
    if ptr_is_null(view) != 0:
        if py_err_occurred() == 0:
            _raise(_EXC_MEMORY_ERROR, cstr("memoryview: out of memory"))
        return null()
    # The allocation is zero-filled, so base reads NULL until it is stored.
    store_i64(view, PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET, itemsize)
    store_i32(view, PYMEMORYVIEWOBJECT_READONLY_OFFSET, readonly)
    store_i32(view, PYMEMORYVIEWOBJECT_NDIM_OFFSET, ndim)
    store_i64(view, PYMEMORYVIEWOBJECT_HASH_OFFSET, -1)
    if strlen(text) > _FORMAT_BYTES:
        store_i64(view, PYMEMORYVIEWOBJECT_FORMAT_OFFSET, ptr_to_int(text) | _LONG_FORMAT)
    else:
        index: int = 0
        while load_i8(text, index) != 0:
            store_i8(view, PYMEMORYVIEWOBJECT_FORMAT_OFFSET + index, load_i8(text, index))
            index = index + 1
    pcc_gc_store_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET), base)
    _count_export(base, 1)
    return view


def _clone(view):
    """Another view of the same elements, NEW."""
    ndim: int = _ndim(view)
    base = pcc_gc_load_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    copy = _new(base, ndim, _itemsize(view), _format(view), _readonly(view))
    if ptr_is_null(copy) != 0:
        return null()
    store_i64(copy, PYMEMORYVIEWOBJECT_NBYTES_OFFSET, load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
    memcpy(_shape(copy), _shape(view), ndim * 2 * _WORD)
    store_ptr(copy, PYMEMORYVIEWOBJECT_START_OFFSET, _start(view))
    return copy


@c_abi_export("py_buffer_method_view")
def py_buffer_method_view(source):
    """The view a Python class's ``__buffer__`` returns for a read (PEP 688),
    NEW; NULL, without an exception when the class has no such method.

    The class's ``__release_buffer__`` is not called."""
    if py_obj_special_state(source, cstr("__buffer__")) != 1:
        return null()
    method = py_obj_getattr(source, cstr("__buffer__"))
    if ptr_is_null(method) != 0:
        return null()
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        py_decref(method)
        return null()
    py_tuple_set_item(args, 0, tag_int(284))  # PyBUF_FULL_RO
    view = py_obj_call(method, args, global_load_ptr("py_None"))
    py_decref(args)
    py_decref(method)
    if ptr_is_null(view) != 0:
        return null()
    if _tag(view) != PY_TYPE_MEMORYVIEW:
        py_raise_conversion_result_error(
            source, cstr(".__buffer__() must return a memoryview, not "), view)
        py_decref(view)
        return null()
    return view


@c_abi_export("py_memoryview_new")
def py_memoryview_new(source):
    """memoryview(source), NEW."""
    tag: int = _tag(source)
    if tag == PY_TYPE_MEMORYVIEW:
        if _live(source) != 0:
            return null()
        return _publish(_clone(source))
    if tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY:
        # A bytes subclass instance exports the buffer of the exact bytes it
        # holds. The view's base is that bytes, so its .obj is the held
        # bytes, not the instance CPython gives.
        held = _bytes_payload(source)
        if ptr_is_null(held) != 0:
            exported = py_buffer_method_view(source)
            if ptr_is_null(exported) == 0:
                # Another view of the same base, so that releasing it leaves
                # a view that the object keeps. Its .obj is that base, not
                # the object CPython gives.
                view = null()
                if _live(exported) == 0:
                    view = _publish(_clone(exported))
                py_decref(exported)
                return view
            if py_err_occurred() != 0:
                return null()
            exported = pcc_capi_exporter_view(source)
            if ptr_is_null(exported) == 0 or py_err_occurred() != 0:
                return exported
            return py_raise_type_named_error(
                cstr("memoryview: a bytes-like object is required, not '"), source, cstr("'"))
        source = held
        tag = PY_TYPE_BYTES
    return _storage_view(source, source, 1 if tag == PY_TYPE_BYTES else 0)


@c_abi_export("py_bytearray_member_view")
def py_bytearray_member_view(owner, storage):
    """A writable view from bytearray.__buffer__ with its original receiver."""
    return _storage_view(owner, storage, 0)


def _storage_view(owner, source, readonly: int):
    view = _new(owner, 1, 1, cstr("B"), readonly)
    if ptr_is_null(view) != 0:
        return null()
    # The export is counted, so the length and the storage are fixed now.
    length: int = py_bytes_len(source)
    store_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET, length)
    store_i64(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET, length)
    store_i64(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET + _WORD, 1)
    store_ptr(view, PYMEMORYVIEWOBJECT_START_OFFSET, py_bytes_data_ptr(source))
    return _publish(view)


@c_abi_export("py_memoryview_over_memory")
def py_memoryview_over_memory(owner, address, size: int, readonly: int):
    """A view of ``size`` bytes at ``address`` that ``owner``, neither bytes
    nor bytearray, keeps in place while the view holds it; NEW.

    ``.obj`` is the ``__pcc_exporter__`` of an owner that has one."""
    shape = stack_alloc(8)
    store_i64(shape, 0, size)
    return py_memoryview_over_items(owner, address, cstr("B"), 1, readonly, 1, shape)


@c_abi_export("py_memoryview_over_items")
def py_memoryview_over_items(owner, address, text, itemsize: int, readonly: int, ndim: int, shape):
    """The same for items in C order; ``shape`` has ``ndim`` words. The owner
    also keeps the format ``text``."""
    return _over_items(owner, address, text, itemsize, readonly, ndim, shape, null(), -1)


@c_abi_export("pcc_memoryview_over_strided_items")
def pcc_memoryview_over_strided_items(owner, address, text, itemsize: int, readonly: int, ndim: int, shape, strides, nbytes: int):
    """A C export supplies its exact strides and byte size before tracking."""
    return _over_items(owner, address, text, itemsize, readonly, ndim, shape, strides, nbytes)


def _over_items(owner, address, text, itemsize: int, readonly: int, ndim: int, shape, strides, nbytes: int):
    view = _new(owner, ndim, itemsize, text, readonly)
    if ptr_is_null(view) != 0:
        return null()
    size: int = itemsize
    dim: int = ndim - 1
    while dim >= 0:
        length: int = load_i64(shape, dim * _WORD)
        store_i64(_shape(view), dim * _WORD, length)
        store_i64(_strides(view), dim * _WORD, size)
        size = size * length
        dim = dim - 1
    if ptr_is_null(strides) == 0:
        memcpy(_strides(view), strides, ndim * _WORD)
    if nbytes >= 0:
        size = nbytes
    store_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET, size)
    store_ptr(view, PYMEMORYVIEWOBJECT_START_OFFSET, address)
    return _publish(view)


@c_abi_export("py_memoryview_release")
def py_memoryview_release(view) -> int:
    """memoryview.release(): 0, or -1 with BufferError while C code holds a
    buffer of the view. Releasing twice is allowed."""
    # GetBuffer publishes the record and increments exports under this same
    # graph lease. Close admission before giving up the lease.
    pcc_py_gc_minor_graph_lock()
    if ptr_is_null(_start(view)) != 0:
        pcc_py_gc_minor_graph_unlock()
        return 0
    exports: int = atomic_load_i64(view, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, "acquire")
    if exports > 0:
        pcc_py_gc_minor_graph_unlock()
        message = stack_alloc(80)
        at: int = _append(message, 0, cstr("memoryview has "))
        at = _append_decimal(message, at, exports)
        if exports == 1:
            _append(message, at, cstr(" exported buffer"))
        else:
            _append(message, at, cstr(" exported buffers"))
        return _fail(_EXC_BUFFER_ERROR, message)
    slot = ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET)
    base = pcc_gc_load_ptr(view, slot)
    store_ptr(view, PYMEMORYVIEWOBJECT_START_OFFSET, null())
    pcc_py_gc_minor_graph_unlock()
    # The base still has its counted field owner. Only the winning release
    # returns the resize exclusion and clears the field. The potentially
    # reentrant last-owner drop must not run inside the graph lease.
    _count_export(base, -1)
    pcc_gc_store_field_ptr(view, slot, null())
    return 0


@c_abi_export("pcc_memoryview_gc_has_exports")
def pcc_memoryview_gc_has_exports(view) -> int:
    return 1 if atomic_load_i64(view, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, "acquire") > 0 else 0


@c_abi_export("pcc_memoryview_gc_prepare_clear")
def pcc_memoryview_gc_prepare_clear(view) -> None:
    """Final stopped verdict, before clearing ANY candidate owner slot."""
    if pcc_thread_world_stop_epoch_held() < 0 or pcc_memoryview_gc_has_exports(view) != 0:
        pcc_platform_abort()
        return
    base = pcc_gc_load_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    if ptr_is_null(base) != 0:
        return
    # A selected subclass can lose its payload slot during the next pass.
    # Resolve it while the entire graph is intact. No callback or drop here.
    storage = _export_storage(base)
    if ptr_is_null(storage) == 0:
        exports: int = load_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET)
        if exports <= 0:
            pcc_platform_abort()
            return
        store_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, exports - 1)
    store_ptr(view, PYMEMORYVIEWOBJECT_START_OFFSET, null())


@c_abi_export("py_dealloc_memoryview")
def py_dealloc_memoryview(view) -> None:
    if ptr_is_null(view) != 0:
        return
    buffer_view = load_ptr(view, PYMEMORYVIEWOBJECT_BUFFER_OFFSET)
    if ptr_is_null(buffer_view) == 0:
        # The cached Py_buffer's obj is a borrowed alias of base: freeing the
        # record must not release the base a second time.
        store_ptr(view, PYMEMORYVIEWOBJECT_BUFFER_OFFSET, null())
        pcc_memoryview_free_owned_buffer(buffer_view)
    base = pcc_gc_load_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    if ptr_is_null(base) == 0:
        _count_export(base, -1)
        py_decref(base)
    pcc_gc_free_object_memory(view)


@c_abi_export("py_memoryview_whole_base")
def py_memoryview_whole_base(view) -> int:
    """Whether a live view shows exactly all bytes of its base in order."""
    base = pcc_gc_load_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    if py_memoryview_is_contiguous(view) == 0:
        return 0
    if _tag(base) != PY_TYPE_BYTES and _tag(base) != PY_TYPE_BYTEARRAY:
        return 0
    if load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET) != py_bytes_len(base):
        return 0
    return ptr_eq(_start(view), py_bytes_data_ptr(base))


@c_abi_export("py_memoryview_exporter")
def py_memoryview_exporter(view):
    """memoryview.obj: the object the view shows, NEW."""
    if _live(view) != 0:
        return null()
    base = pcc_gc_load_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    if _tag(base) == PY_TYPE_MANAGED_BUFFER:
        exporter = pcc_capi_managed_buffer_exporter(base)
        if ptr_is_null(exporter) != 0:
            exporter = global_load_ptr("py_None")
        py_incref(exporter)
        return exporter
    if (_tag(base) != PY_TYPE_BYTES and _tag(base) != PY_TYPE_BYTEARRAY
            and ptr_is_null(py_bytearray_payload(base)) != 0):
        exporter = pcc_capi_managed_buffer_exporter(base)
        if ptr_is_null(exporter) == 0:
            py_incref(exporter)
            return exporter
        if py_obj_special_state(base, cstr("__pcc_exporter__")) == 1:
            return py_obj_getattr(base, cstr("__pcc_exporter__"))
    py_incref(base)
    return base


# ---- layout ----------------------------------------------------------------------


def _is_contiguous(view, fortran: int) -> int:
    """memoryobject.c init_flags: whether the elements are adjacent in C
    (last index fastest) or in Fortran order."""
    ndim: int = _ndim(view)
    itemsize: int = _itemsize(view)
    shape = _shape(view)
    strides = _strides(view)
    if ndim == 0:
        return 1
    if ndim == 1:
        return 1 if load_i64(shape, 0) == 1 or load_i64(strides, 0) == itemsize else 0
    if load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET) == 0:
        return 1
    expected: int = itemsize
    step: int = 0
    while step < ndim:
        dim: int = step
        if fortran == 0:
            dim = ndim - 1 - step
        length: int = load_i64(shape, dim * _WORD)
        if length > 1 and load_i64(strides, dim * _WORD) != expected:
            return 0
        expected = expected * length
        step = step + 1
    return 1


@c_abi_export("py_memoryview_is_contiguous")
def py_memoryview_is_contiguous(view) -> int:
    """Whether the view's bytes are one adjacent C-ordered run. An empty
    view is, whatever its stride; a released one is not."""
    if ptr_is_null(_start(view)) != 0:
        return 0
    if load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET) == 0:
        return 1
    return _is_contiguous(view, 0)


@c_abi_export("py_memoryview_is_fortran_contiguous")
def py_memoryview_is_fortran_contiguous(view) -> int:
    """Whether a live view's elements are one run in Fortran order."""
    return _is_contiguous(view, 1)


@c_abi_export("py_memoryview_bytes_len")
def py_memoryview_bytes_len(view) -> int:
    """The view's size in bytes; 0 with ValueError for a released view."""
    if _live(view) != 0:
        return 0
    return load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET)


@c_abi_export("py_memoryview_bytes_data")
def py_memoryview_bytes_data(view):
    """The address of the view's bytes for a consumer that needs one
    adjacent run (PyBUF_SIMPLE); NULL with CPython's error when released or
    not C-contiguous."""
    if _live(view) != 0:
        return null()
    if py_memoryview_is_contiguous(view) == 0:
        return _raise(_EXC_BUFFER_ERROR, cstr("memoryview: underlying buffer is not C-contiguous"))
    return _start(view)


@c_abi_export("py_memoryview_check_iterable")
def py_memoryview_check_iterable(view) -> int:
    """0 when iter(view) is allowed, else -1 with CPython's exception."""
    if _live(view) != 0:
        return -1
    if _ndim(view) == 0:
        return _fail(_EXC_TYPE_ERROR, cstr("invalid indexing of 0-dim memory"))
    if _ndim(view) != 1:
        return _fail(_EXC_NOT_IMPLEMENTED, cstr("multi-dimensional sub-views are not implemented"))
    return 0


@c_abi_export("py_memoryview_len")
def py_memoryview_len(view) -> int:
    """len(view): the first dimension's length; 0 with an exception when the
    view is released or has no dimension."""
    if _live(view) != 0:
        return 0
    if _ndim(view) == 0:
        _raise(_EXC_TYPE_ERROR, cstr("0-dim memory has no length"))
        return 0
    return load_i64(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET)


# A record describes any buffer operand, a view or a bytes-like object, for
# copying and comparison: start, ndim, itemsize, format, shape and strides,
# with room for the one dimension of a bytes-like object.
_REC_START = 0
_REC_NDIM = 8
_REC_ITEMSIZE = 16
_REC_FORMAT = 24
_REC_SHAPE = 32
_REC_STRIDES = 40
_REC_LENGTH = 48
_REC_STRIDE = 56
_REC_NBYTES = 64
_REC_BYTES = 72


def _describe(value, record) -> int:
    """1 with ``record`` filled for a buffer, 0 for another object, -1 with
    ValueError for a released view. The caller keeps ``value`` alive."""
    tag: int = _tag(value)
    if tag == PY_TYPE_MEMORYVIEW:
        if _live(value) != 0:
            return -1
        store_ptr(record, _REC_START, _start(value))
        store_i64(record, _REC_NDIM, _ndim(value))
        store_i64(record, _REC_ITEMSIZE, _itemsize(value))
        store_ptr(record, _REC_FORMAT, _format(value))
        store_ptr(record, _REC_SHAPE, _shape(value))
        store_ptr(record, _REC_STRIDES, _strides(value))
        store_i64(record, _REC_NBYTES, load_i64(value, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
        return 1
    leaf = value
    if tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY:
        if tag == -1 or is_tagged_int(value) != 0:
            return 0
        leaf = py_bytes_payload(value)
        if ptr_is_null(leaf) != 0:
            leaf = py_bytearray_payload(value)
            if ptr_is_null(leaf) != 0:
                return 0
    length: int = py_bytes_len(leaf)
    store_ptr(record, _REC_START, py_bytes_data_ptr(leaf))
    store_i64(record, _REC_NDIM, 1)
    store_i64(record, _REC_ITEMSIZE, 1)
    store_ptr(record, _REC_FORMAT, cstr("B"))
    store_ptr(record, _REC_SHAPE, ptr_add(record, _REC_LENGTH))
    store_ptr(record, _REC_STRIDES, ptr_add(record, _REC_STRIDE))
    store_i64(record, _REC_LENGTH, length)
    store_i64(record, _REC_STRIDE, 1)
    store_i64(record, _REC_NBYTES, length)
    return 1


def _gather(view, dim: int, source, out):
    """Copy the elements from dimension ``dim`` on to ``out`` in C order;
    the address after the last byte written."""
    itemsize: int = _itemsize(view)
    ndim: int = _ndim(view)
    if dim == ndim:
        memcpy(out, source, itemsize)
        return ptr_add(out, itemsize)
    length: int = load_i64(_shape(view), dim * _WORD)
    stride: int = load_i64(_strides(view), dim * _WORD)
    if dim == ndim - 1:
        if stride == itemsize:
            memcpy(out, source, length * itemsize)
            return ptr_add(out, length * itemsize)
        index: int = 0
        while index < length:
            if itemsize == 1:
                store_i8(out, index, load_i8(source, index * stride))
            else:
                memcpy(ptr_add(out, index * itemsize), ptr_add(source, index * stride), itemsize)
            index = index + 1
        return ptr_add(out, length * itemsize)
    position: int = 0
    while position < length:
        out = _gather(view, dim + 1, ptr_add(source, position * stride), out)
        position = position + 1
    return out


@c_abi_export("py_memoryview_copy_out")
def py_memoryview_copy_out(view, out) -> int:
    """Copy the elements to ``out`` (nbytes bytes) in C order: 0, or -1 with
    ValueError for a released view."""
    if _live(view) != 0:
        return -1
    if load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET) == 0:
        return 0
    if _is_contiguous(view, 0) != 0:
        memcpy(out, _start(view), load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
        return 0
    _gather(view, 0, _start(view), out)
    return 0


def _gather_fortran(view, out) -> None:
    """Copy the elements to ``out`` with the first index varying fastest."""
    ndim: int = _ndim(view)
    itemsize: int = _itemsize(view)
    shape = _shape(view)
    strides = _strides(view)
    count: int = load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET) // itemsize
    position: int = 0
    while position < count:
        rest: int = position
        offset: int = 0
        dim: int = 0
        while dim < ndim:
            length: int = load_i64(shape, dim * _WORD)
            offset = offset + (rest % length) * load_i64(strides, dim * _WORD)
            rest = rest // length
            dim = dim + 1
        memcpy(ptr_add(out, position * itemsize), ptr_add(_start(view), offset), itemsize)
        position = position + 1


def _tobytes(view, fortran: int):
    if _live(view) != 0:
        return null()
    result = py_bytes_new(null(), load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
    if ptr_is_null(result) != 0:
        if py_err_occurred() == 0:
            _raise(_EXC_MEMORY_ERROR, cstr("memoryview: out of memory"))
        return null()
    if fortran != 0 and _ndim(view) > 1:
        _gather_fortran(view, py_bytes_data_ptr(result))
    elif py_memoryview_copy_out(view, py_bytes_data_ptr(result)) != 0:
        py_decref(result)
        return null()
    return result


@c_abi_export("py_memoryview_tobytes_in_order")
def py_memoryview_tobytes_in_order(view, fortran: int):
    """py_memoryview_tobytes, in Fortran order when ``fortran`` is set."""
    return _tobytes(view, fortran)


@c_abi_export("py_memoryview_tobytes")
def py_memoryview_tobytes(view):
    """The view's elements in C order as bytes, NEW; NULL with ValueError
    for a released view."""
    return _tobytes(view, 0)


# ---- elements ----------------------------------------------------------------------


def _code(text) -> int:
    """The format character of ``text``, without the optional '@'."""
    if load_i8(text, 0) == _F_NATIVE:
        return load_i8(text, 1)
    return load_i8(text, 0)


def _bare(text):
    """``text`` without the optional '@'."""
    if load_i8(text, 0) == _F_NATIVE:
        return ptr_add(text, 1)
    return text


def _item_code(text) -> int:
    """The format character of ``text`` after any byte order."""
    code: int = load_i8(text, 0)
    if code == _F_NATIVE or code == 60 or code == 61 or code == 62 or code == 33:  # @ < = > !
        return load_i8(text, 1)
    return code


def _is_compound(code: int) -> int:
    """Whether no single item starts with ``code``: a byte order, a shape, or
    the format of a pointer, a structure or a function."""
    return 1 if code < 63 or code == 84 or code == 88 else 0


def _format_size(text) -> int:
    """The item size of a native single-item format with an optional '@'; 0
    for any other text."""
    bare = _bare(text)
    code: int = load_i8(bare, 0)
    if code == _F_COMPLEX:
        if load_i8(bare, 1) == 0 or load_i8(bare, 2) != 0:
            return 0
        if load_i8(bare, 1) == _F_FLOAT:
            return 8
        return 16 if load_i8(bare, 1) == _F_DOUBLE else 0
    if code == 0 or load_i8(bare, 1) != 0:
        return 0
    if code == _F_UBYTE or code == _F_SBYTE or code == _F_CHAR or code == _F_BOOL:
        return 1
    if code == _F_SHORT or code == _F_USHORT or code == _F_HALF:
        return 2
    if code == _F_INT or code == _F_UINT or code == _F_FLOAT:
        return 4
    if code == _F_LONG or code == _F_ULONG:
        # C long is 32 bits on Windows, 64 elsewhere.
        return 4 if load_i8(target_sys_platform(), 0) == 119 else 8
    if (code == _F_LONGLONG or code == _F_ULONGLONG or code == _F_SSIZE or code == _F_NSIZE
            or code == _F_POINTER or code == _F_DOUBLE):
        return 8
    return 0


def _is_signed(code: int) -> int:
    if (code == _F_SBYTE or code == _F_SHORT or code == _F_INT or code == _F_LONG
            or code == _F_LONGLONG or code == _F_SSIZE):
        return 1
    return 0


def _load_word(data, size: int) -> int:
    """The little-endian integer of ``size`` bytes at any alignment, zero
    extended below 8 bytes."""
    if size == 1:
        return load_i8(data, 0) & 255
    if size == 8:
        return load_i64(data, 0)
    if size == 4:
        return load_i32(data, 0) & 4294967295
    return (load_i8(data, 0) & 255) | ((load_i8(data, 1) & 255) << 8)


def _store_word(data, size: int, bits: int) -> None:
    if size == 1:
        store_i8(data, 0, bits)
    elif size == 8:
        store_i64(data, 0, bits)
    elif size == 4:
        store_i32(data, 0, bits)
    else:
        store_i8(data, 0, bits & 255)
        store_i8(data, 1, (bits >> 8) & 255)


def _unsigned_int(bits: int):
    """The int of an unsigned 64-bit pattern, NEW."""
    if bits >= 0:
        return py_int_from_i64(bits)
    # 2 * (bits >> 1) + (bits & 1), with the halved value in i64 range.
    half = py_int_from_i64(logical_shift_right_i64(bits, 1))
    if ptr_is_null(half) != 0:
        return null()
    doubled = py_int_add(half, half)
    py_decref(half)
    if ptr_is_null(doubled) != 0 or (bits & 1) == 0:
        return doubled
    result = py_int_add(doubled, tag_int(1))
    py_decref(doubled)
    return result


def _double_of_bits(bits: int) -> float:
    slot = stack_alloc(8)
    store_i64(slot, 0, bits)
    return load_f64(slot, 0)


def _widen(bits: int, exponent_bits: int, fraction_bits: int) -> float:
    """The binary64 value of a binary16 or binary32 pattern, exactly."""
    sign: int = (bits >> (exponent_bits + fraction_bits)) & 1
    largest: int = (1 << exponent_bits) - 1
    exponent: int = (bits >> fraction_bits) & largest
    fraction: int = bits & ((1 << fraction_bits) - 1)
    bias: int = largest >> 1
    if exponent == 0:
        # Zero or subnormal: fraction * 2**(1 - bias - fraction_bits).
        unit: float = _double_of_bits((1023 + 1 - bias - fraction_bits) << 52)
        value: float = i64_to_float(fraction) * unit
        if sign == 0:
            return value
        if fraction == 0:
            return _double_of_bits(logical_shift_left_i64(1, 63))
        return 0.0 - value
    wide: int = 2047
    if exponent != largest:
        wide = exponent - bias + 1023
    return _double_of_bits(
        logical_shift_left_i64(sign, 63) | (wide << 52) | (fraction << (52 - fraction_bits)))


def _load_real(data, code: int) -> float:
    if code == _F_DOUBLE:
        return load_f64(data, 0)
    if code == _F_FLOAT:
        return _widen(_load_word(data, 4), 8, 23)
    return _widen(_load_word(data, 2), 5, 10)


def _unsupported(text):
    message = malloc(strlen(text) + 48)
    if ptr_is_null(message) != 0:
        return _raise(_EXC_MEMORY_ERROR, cstr("memoryview: out of memory"))
    if _is_compound(_code(text)) != 0:
        _append(message, _append(message, 0, cstr("memoryview: unsupported format ")), text)
    else:
        at: int = _append(message, 0, cstr("memoryview: format "))
        at = _append(message, at, text)
        _append(message, at, cstr(" not supported"))
    _raise(_EXC_NOT_IMPLEMENTED, message)
    free(message)
    return null()


def _unpack(text, itemsize: int, data):
    """memoryobject.c unpack_single: the element at ``data``, NEW."""
    code: int = _code(text)
    if _is_compound(code) != 0:
        return _unsupported(text)
    return _unpack_code(code, text, itemsize, data)


def _unpack_code(code: int, text, itemsize: int, data):
    if code == _F_UBYTE:
        return tag_int(load_i8(data, 0) & 255)
    if code == _F_CHAR:
        return py_bytes_new(data, 1)
    if code == _F_BOOL:
        return _bool(1 if load_i8(data, 0) != 0 else 0)
    if code == _F_DOUBLE or code == _F_FLOAT or code == _F_HALF:
        return py_float_from_f64(_load_real(data, code))
    if code == _F_COMPLEX:
        part: int = _F_DOUBLE if itemsize == 16 else _F_FLOAT
        return py_complex_new(_load_real(data, part), _load_real(ptr_add(data, itemsize // 2), part))
    if code == _F_UCS4 or code == _F_WCHAR:
        return _unsupported(text)
    bits: int = _load_word(data, itemsize)
    if _is_signed(code) == 0:
        return _unsigned_int(bits)
    if itemsize < 8:
        half: int = 1 << (itemsize * 8 - 1)
        if bits >= half:
            bits = bits - 2 * half
    return py_int_from_i64(bits)


def _format_error(kind: int, prefix, text) -> int:
    message = stack_alloc(80)
    at: int = _append(message, 0, prefix)
    at = _append(message, at, _bare(text))
    _append(message, at, cstr("'"))
    return _fail(kind, message)


def _invalid_value(text) -> int:
    return _format_error(_EXC_VALUE_ERROR, cstr("memoryview: invalid value for format '"), text)


def _pending_is(kind: int) -> int:
    current = py_current_exception()
    if ptr_is_null(current) != 0:
        return 0
    return py_exc_matches(current, py_exc_builtin_class(kind))


def _conversion_failed(text) -> int:
    """pack_single's err_occurred: a TypeError, OverflowError or ValueError
    of the conversion becomes the view's own; any other error stays."""
    if _pending_is(_EXC_TYPE_ERROR) != 0:
        py_clear_exception()
        return _format_error(_EXC_TYPE_ERROR, cstr("memoryview: invalid type for format '"), text)
    if _pending_is(_EXC_OVERFLOW_ERROR) != 0 or _pending_is(_EXC_VALUE_ERROR) != 0:
        py_clear_exception()
        return _invalid_value(text)
    return -1


def _pack_integer(value, code: int, size: int, text, out) -> int:
    """Convert ``value`` by __index__ to the item's bit pattern in ``out``."""
    number = py_obj_index(value)
    if ptr_is_null(number) != 0:
        return _conversion_failed(text)
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    bits: int = py_int_to_i64(number, overflow)
    valid: int = 1
    if load_i32(overflow, 0) != 0:
        # Two 32-bit digits past the signed range: the upper half of u64.
        valid = 0
        if (size == 8 and _is_signed(code) == 0 and load_i32(number, PYINTOBJECT_SIGN_OFFSET) > 0
                and load_i32(number, PYINTOBJECT_NDIGITS_OFFSET) == 2):
            bits = (logical_shift_left_i64(load_i32(number, PYINTOBJECT_DIGITS_OFFSET + 4), 32)
                    | (load_i32(number, PYINTOBJECT_DIGITS_OFFSET) & 4294967295))
            valid = 1
    elif _is_signed(code) != 0:
        if size < 8:
            limit: int = 1 << (size * 8 - 1)
            if bits >= limit or bits < 0 - limit:
                valid = 0
    elif bits < 0:
        # PyLong_AsVoidPtr takes a negative address; the others are unsigned.
        valid = 1 if code == _F_POINTER else 0
    elif size < 8 and bits >= (1 << (size * 8)):
        valid = 0
    py_decref(number)
    if valid == 0:
        return _invalid_value(text)
    store_i64(out, 0, bits)
    return 0


def _narrow_half(value: float) -> int:
    """The binary16 pattern nearest ``value``, ties to even; -1 when it is
    too large (PyFloat_Pack2)."""
    bits: int = f64_bits(value)
    sign: int = logical_shift_right_i64(bits, 63) << 15
    exponent: int = (bits >> 52) & 2047
    fraction: int = bits & 4503599627370495
    if exponent == 2047:
        payload: int = fraction >> 42
        if fraction != 0 and payload == 0:
            payload = 1
        return sign | 31744 | payload
    power: int = exponent - 1023
    if exponent == 0 or power < -25:
        return sign
    if power > 15:
        return -1
    shift: int = 42
    if power < -14:
        shift = 42 - 14 - power
    significand: int = 4503599627370496 | fraction
    result: int = significand >> shift
    rest: int = significand & ((1 << shift) - 1)
    middle: int = 1 << (shift - 1)
    if rest > middle or (rest == middle and (result & 1) != 0):
        result = result + 1
    if power >= -14:
        # ``result`` still holds the implicit bit, worth one exponent step.
        result = result + ((power + 14) << 10)
    if result >= 31744:
        return -1
    return sign | result


def _pack_real(value: float, code: int, text, out) -> int:
    if code == _F_DOUBLE:
        store_f64(out, 0, value)
        return 0
    if code == _F_FLOAT:
        store_f32(out, f32_narrow(value))
        return 0
    half: int = _narrow_half(value)
    if half < 0:
        return _invalid_value(text)
    _store_word(out, 2, half)
    return 0


def _pack(text, itemsize: int, value, out) -> int:
    """memoryobject.c pack_single into the 16-byte buffer ``out``; -1 with
    the exception set. Conversion may run user code."""
    code: int = _code(text)
    if _is_compound(code) != 0:
        _unsupported(text)
        return -1
    if code == _F_CHAR:
        held = value
        if _tag(value) != PY_TYPE_BYTES:
            held = _bytes_payload(value)
        if ptr_is_null(held) != 0:
            return _format_error(_EXC_TYPE_ERROR, cstr("memoryview: invalid type for format '"), text)
        if py_bytes_len(held) != 1:
            return _invalid_value(text)
        store_i8(out, 0, load_i8(py_bytes_data_ptr(held), 0))
        return 0
    if code == _F_BOOL:
        truth: int = py_obj_truthy(value)
        if py_err_occurred() != 0:
            return -1
        store_i8(out, 0, 1 if truth != 0 else 0)
        return 0
    if code == _F_DOUBLE or code == _F_FLOAT or code == _F_HALF or code == _F_COMPLEX:
        if _tag(value) == PY_TYPE_STR:
            # float() and complex() parse a str; a buffer store does not.
            return _format_error(_EXC_TYPE_ERROR, cstr("memoryview: invalid type for format '"), text)
        if code != _F_COMPLEX:
            real: float = py_float_value_of(value)
            if py_err_occurred() != 0:
                return _conversion_failed(text)
            return _pack_real(real, code, text, out)
        number = py_complex_from_object(value)
        if ptr_is_null(number) != 0:
            return _conversion_failed(text)
        part: int = _F_DOUBLE if itemsize == 16 else _F_FLOAT
        # A complex object holds its two binary64 parts at 16 and 24.
        _pack_real(load_f64(number, 16), part, text, out)
        _pack_real(load_f64(number, 24), part, text, ptr_add(out, itemsize // 2))
        py_decref(number)
        return 0
    if code == _F_UCS4 or code == _F_WCHAR:
        _unsupported(text)
        return -1
    if _pack_integer(value, code, itemsize, text, out) != 0:
        return -1
    _store_word(out, itemsize, load_i64(out, 0))
    return 0


def _store_element(view, data, value) -> int:
    packed = stack_alloc(16)
    itemsize: int = _itemsize(view)
    if _pack(_format(view), itemsize, value, packed) != 0:
        return -1
    # The conversion may have released the view.
    if _live(view) != 0:
        return -1
    if itemsize == 1:
        store_i8(data, 0, load_i8(packed, 0))
    else:
        memcpy(data, packed, itemsize)
    return 0


# ---- subscripts ----------------------------------------------------------------------


def _dimension_offset(view, dim: int, index: int, out) -> int:
    """Add the byte offset of ``index`` in dimension ``dim`` to ``out``; -1
    with IndexError when it is out of bounds."""
    length: int = load_i64(_shape(view), dim * _WORD)
    if index < 0:
        index = index + length
    if index < 0 or index >= length:
        message = stack_alloc(64)
        _append_decimal(message, _append(message, 0, cstr("index out of bounds on dimension ")), dim + 1)
        return _fail(_EXC_INDEX_ERROR, message)
    store_i64(out, 0, load_i64(out, 0) + index * load_i64(_strides(view), dim * _WORD))
    return 0


@c_abi_export("py_memoryview_item")
def py_memoryview_item(view, index: int):
    """view[index] for an integer index (memory_item), NEW."""
    if _live(view) != 0:
        return null()
    ndim: int = _ndim(view)
    if ndim != 1:
        if ndim == 0:
            return _raise(_EXC_TYPE_ERROR, cstr("invalid indexing of 0-dim memory"))
        return _raise(_EXC_NOT_IMPLEMENTED, cstr("multi-dimensional sub-views are not implemented"))
    offset = stack_alloc(8)
    store_i64(offset, 0, 0)
    if _dimension_offset(view, 0, index, offset) != 0:
        return null()
    return _unpack(_format(view), _itemsize(view), ptr_add(_start(view), load_i64(offset, 0)))


def _is_index(key) -> int:
    tag: int = _tag(key)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return 1
    return py_obj_has_index(key)


def _index(key) -> int:
    return py_sequence_index_i64(key, cstr("memoryview: invalid slice key"), cstr(""))


def _is_index_tuple(key) -> int:
    """A tuple whose items are all integers (is_multiindex)."""
    if _tag(key) != PY_TYPE_TUPLE:
        return 0
    count: int = py_tuple_len(key)
    position: int = 0
    while position < count:
        item = py_tuple_get(key, position)
        accepted: int = _is_index(item)
        py_decref(item)
        if accepted == 0:
            return 0
        position = position + 1
    return 1


def _is_slice_tuple(key) -> int:
    """A non-empty tuple whose items are all slices (is_multislice)."""
    if _tag(key) != PY_TYPE_TUPLE:
        return 0
    count: int = py_tuple_len(key)
    position: int = 0
    while position < count:
        item = py_tuple_get(key, position)
        accepted: int = 0
        if is_tagged_int(item) == 0:
            accepted = py_obj_is_slice(item)
        py_decref(item)
        if accepted == 0:
            return 0
        position = position + 1
    return 1 if count > 0 else 0


def _tuple_offset(view, key, out) -> int:
    """The byte offset an integer tuple names, or -1 with the exception."""
    ndim: int = _ndim(view)
    count: int = py_tuple_len(key)
    if count < ndim:
        return _fail(_EXC_NOT_IMPLEMENTED, cstr("sub-views are not implemented"))
    if count > ndim:
        message = stack_alloc(112)
        at: int = _append_decimal(message, _append(message, 0, cstr("cannot index ")), ndim)
        at = _append_decimal(message, _append(message, at, cstr("-dimension view with ")), count)
        _append(message, at, cstr("-element tuple"))
        return _fail(_EXC_TYPE_ERROR, message)
    store_i64(out, 0, 0)
    dim: int = 0
    while dim < count:
        item = py_tuple_get(key, dim)
        index: int = _index(item)
        py_decref(item)
        if py_err_occurred() != 0 or _live(view) != 0:
            return -1
        if _dimension_offset(view, dim, index, out) != 0:
            return -1
        dim = dim + 1
    return 0


def _is_whole_key(key) -> int:
    """The keys of a 0-dimension view: ``()`` is 1, ``...`` is 2, else 0."""
    tag: int = _tag(key)
    if tag == PY_TYPE_TUPLE and py_tuple_len(key) == 0:
        return 1
    return 2 if tag == PY_TYPE_ELLIPSIS else 0


def _is_slice(key) -> int:
    if is_tagged_int(key) != 0 or _tag(key) == PY_TYPE_INT:
        return 0
    return py_obj_is_slice(key)


def _slice_by_key(view, key):
    """view[slice object], NEW."""
    lo = py_instance_getattr(key, cstr("start"))
    hi = py_instance_getattr(key, cstr("stop"))
    step = py_instance_getattr(key, cstr("step"))
    result = null()
    if ptr_is_null(lo) == 0 and ptr_is_null(hi) == 0 and ptr_is_null(step) == 0:
        result = py_memoryview_slice(view, lo, hi, step)
    if ptr_is_null(lo) == 0:
        py_decref(lo)
    if ptr_is_null(hi) == 0:
        py_decref(hi)
    if ptr_is_null(step) == 0:
        py_decref(step)
    return result


@c_abi_export("py_memoryview_getitem")
def py_memoryview_getitem(view, key):
    """view[key] (memory_subscript), NEW."""
    if is_tagged_int(key) != 0 and ptr_is_null(_start(view)) == 0:
        return py_memoryview_item(view, _index(key))
    if _live(view) != 0:
        return null()
    if _ndim(view) == 0:
        whole: int = _is_whole_key(key)
        if whole == 1:
            return _unpack(_format(view), _itemsize(view), _start(view))
        if whole == 2:
            py_incref(view)
            return view
        return _raise(_EXC_TYPE_ERROR, cstr("invalid indexing of 0-dim memory"))
    if _is_slice(key) != 0:
        return _slice_by_key(view, key)
    if _is_index(key) != 0:
        index: int = _index(key)
        if py_err_occurred() != 0:
            return null()
        return py_memoryview_item(view, index)
    if _is_index_tuple(key) != 0:
        offset = stack_alloc(8)
        if _tuple_offset(view, key, offset) != 0:
            return null()
        return _unpack(_format(view), _itemsize(view), ptr_add(_start(view), load_i64(offset, 0)))
    if _is_slice_tuple(key) != 0:
        return _raise(_EXC_NOT_IMPLEMENTED, cstr("multi-dimensional slicing is not implemented"))
    return _raise(_EXC_TYPE_ERROR, cstr("memoryview: invalid slice key"))


def _clip(position: int, length: int, step: int) -> int:
    """One bound of PySlice_AdjustIndices."""
    if position < 0:
        position = position + length
        if position < 0:
            return -1 if step < 0 else 0
        return position
    if position >= length:
        if step < 0:
            return length - 1
        return length
    return position


@c_abi_export("py_memoryview_slice")
def py_memoryview_slice(view, lo, hi, step):
    """view[lo:hi:step]: a view of the first dimension's selected part, NEW.
    A bound is None or NULL when omitted."""
    if _live(view) != 0:
        return null()
    if _ndim(view) == 0:
        return _raise(_EXC_TYPE_ERROR, cstr("invalid indexing of 0-dim memory"))
    stride: int = py_slice_index_i64(step, 1)
    if py_err_occurred() != 0:
        return null()
    if stride == 0:
        return _raise(_EXC_VALUE_ERROR, cstr("slice step cannot be zero"))
    if stride < 0 - _MAX_SSIZE:
        stride = 0 - _MAX_SSIZE
    lowest: int = 0
    highest: int = _MAX_SSIZE
    if stride < 0:
        lowest = _MAX_SSIZE
        highest = 0 - _MAX_SSIZE - 1
    first: int = py_slice_index_i64(lo, lowest)
    if py_err_occurred() != 0:
        return null()
    last: int = py_slice_index_i64(hi, highest)
    if py_err_occurred() != 0 or _live(view) != 0:
        return null()
    length: int = load_i64(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET)
    first = _clip(first, length, stride)
    last = _clip(last, length, stride)
    count: int = 0
    if stride < 0:
        if last < first:
            count = (first - last - 1) // (0 - stride) + 1
    elif first < last:
        count = (last - first - 1) // stride + 1
    part = _clone(view)
    if ptr_is_null(part) != 0:
        return null()
    strides = _strides(part)
    item_stride: int = load_i64(strides, 0)
    if length > 0:
        store_i64(part, PYMEMORYVIEWOBJECT_NBYTES_OFFSET,
                  load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET) // length * count)
    store_i64(part, PYMEMORYVIEWOBJECT_DIMS_OFFSET, count)
    store_i64(strides, 0, wrapping_mul_i64(item_stride, stride))
    store_ptr(part, PYMEMORYVIEWOBJECT_START_OFFSET, ptr_add(_start(view), first * item_stride))
    return _publish(part)


def _same_layout(target, source) -> int:
    """equiv_structure: equal formats, item sizes and shapes."""
    if strcmp(_bare(load_ptr(target, _REC_FORMAT)), _bare(load_ptr(source, _REC_FORMAT))) != 0:
        return 0
    if load_i64(target, _REC_ITEMSIZE) != load_i64(source, _REC_ITEMSIZE):
        return 0
    return _same_shape(target, source)


def _same_shape(left, right) -> int:
    """equiv_shape; dimensions after an empty one do not count."""
    ndim: int = load_i64(left, _REC_NDIM)
    if ndim != load_i64(right, _REC_NDIM):
        return 0
    dim: int = 0
    while dim < ndim:
        length: int = load_i64(load_ptr(left, _REC_SHAPE), dim * _WORD)
        if length != load_i64(load_ptr(right, _REC_SHAPE), dim * _WORD):
            return 0
        if length == 0:
            return 1
        dim = dim + 1
    return 1


def _copy_strided(target, target_stride: int, source, source_stride: int, count: int, itemsize: int) -> None:
    index: int = 0
    while index < count:
        memcpy(ptr_add(target, index * target_stride), ptr_add(source, index * source_stride), itemsize)
        index = index + 1


def _assign_slice(view, key, value) -> int:
    """view[slice] = buffer of the same format and shape (copy_single)."""
    source = stack_alloc(_REC_BYTES)
    kind: int = _describe(value, source)
    if kind < 0:
        return -1
    if kind == 0:
        py_raise_type_named_error(cstr("a bytes-like object is required, not '"), value, cstr("'"))
        return -1
    part = _slice_by_key(view, key)
    if ptr_is_null(part) != 0:
        return -1
    target = stack_alloc(_REC_BYTES)
    _describe(part, target)
    # A bound's __index__ may have released or resized the source.
    kind = _describe(value, source)
    if kind < 0:
        py_decref(part)
        return -1
    if _same_layout(target, source) == 0:
        py_decref(part)
        return _fail(_EXC_VALUE_ERROR,
                     cstr("memoryview assignment: lvalue and rvalue have different structures"))
    itemsize: int = load_i64(target, _REC_ITEMSIZE)
    count: int = load_i64(load_ptr(target, _REC_SHAPE), 0)
    target_stride: int = load_i64(load_ptr(target, _REC_STRIDES), 0)
    source_stride: int = load_i64(load_ptr(source, _REC_STRIDES), 0)
    into = load_ptr(target, _REC_START)
    from_ = load_ptr(source, _REC_START)
    status: int = 0
    if target_stride == itemsize and source_stride == itemsize:
        if count > 0:
            memmove(into, from_, count * itemsize)
    elif count > 0:
        # The two may overlap in any pattern: copy through a private block.
        block = malloc(count * itemsize)
        if ptr_is_null(block) != 0:
            status = _fail(_EXC_MEMORY_ERROR, cstr("memoryview: out of memory"))
        else:
            _copy_strided(block, itemsize, from_, source_stride, count, itemsize)
            _copy_strided(into, target_stride, block, itemsize, count, itemsize)
            free(block)
    py_decref(part)
    return status


@c_abi_export("py_memoryview_setitem")
def py_memoryview_setitem(view, key, value) -> int:
    """view[key] = value, or del view[key] for NULL (memory_ass_sub): 0, or
    -1 with the exception set."""
    if _live(view) != 0:
        return -1
    if _readonly(view) != 0:
        return _fail(_EXC_TYPE_ERROR, cstr("cannot modify read-only memory"))
    if ptr_is_null(value) != 0:
        return _fail(_EXC_TYPE_ERROR, cstr("cannot delete memory"))
    ndim: int = _ndim(view)
    if ndim == 0:
        if _is_whole_key(key) == 0:
            return _fail(_EXC_TYPE_ERROR, cstr("invalid indexing of 0-dim memory"))
        return _store_element(view, _start(view), value)
    offset = stack_alloc(8)
    store_i64(offset, 0, 0)
    if _is_slice(key) != 0:
        if ndim > 1:
            return _fail(_EXC_NOT_IMPLEMENTED,
                         cstr("memoryview slice assignments are currently restricted to ndim = 1"))
        return _assign_slice(view, key, value)
    if _is_index(key) != 0:
        if ndim > 1:
            return _fail(_EXC_NOT_IMPLEMENTED, cstr("sub-views are not implemented"))
        index: int = _index(key)
        if py_err_occurred() != 0 or _live(view) != 0:
            return -1
        if _dimension_offset(view, 0, index, offset) != 0:
            return -1
        return _store_element(view, ptr_add(_start(view), load_i64(offset, 0)), value)
    if _is_index_tuple(key) != 0:
        if _tuple_offset(view, key, offset) != 0:
            return -1
        return _store_element(view, ptr_add(_start(view), load_i64(offset, 0)), value)
    if _is_slice_tuple(key) != 0:
        return _fail(_EXC_NOT_IMPLEMENTED,
                     cstr("memoryview slice assignments are currently restricted to ndim = 1"))
    return _fail(_EXC_TYPE_ERROR, cstr("memoryview: invalid slice key"))


# ---- comparison and hash ------------------------------------------------------------------


def _bitwise_comparable(text) -> int:
    """Formats whose equal elements have equal bytes, and only those."""
    code: int = _item_code(text)
    if (code == _F_DOUBLE or code == _F_FLOAT or code == _F_HALF or code == _F_COMPLEX
            or code == _F_BOOL):
        return 0
    return 1


def _same_bytes(left, right, count: int) -> int:
    index: int = 0
    while index + 8 <= count:
        if load_i64(left, index) != load_i64(right, index):
            return 0
        index = index + 8
    while index < count:
        if load_i8(left, index) != load_i8(right, index):
            return 0
        index = index + 1
    return 1


def _equal_elements(left, right, left_data, right_data, bitwise: int) -> int:
    """1, 0, or -1 with the exception of an element's comparison."""
    itemsize: int = load_i64(left, _REC_ITEMSIZE)
    if bitwise != 0:
        return _same_bytes(left_data, right_data, itemsize)
    text = load_ptr(left, _REC_FORMAT)
    first = _unpack_code(_item_code(text), text, itemsize, left_data)
    if ptr_is_null(first) != 0:
        return -1
    text = load_ptr(right, _REC_FORMAT)
    second = _unpack_code(_item_code(text), text, load_i64(right, _REC_ITEMSIZE), right_data)
    if ptr_is_null(second) != 0:
        py_decref(first)
        return -1
    equal: int = py_obj_eq(first, second)
    py_decref(first)
    py_decref(second)
    if py_err_occurred() != 0:
        return -1
    return 1 if equal != 0 else 0


def _equal_from(left, right, dim: int, left_data, right_data, bitwise: int) -> int:
    """Compare the elements from dimension ``dim`` on, in C order."""
    ndim: int = load_i64(left, _REC_NDIM)
    if dim == ndim:
        return _equal_elements(left, right, left_data, right_data, bitwise)
    length: int = load_i64(load_ptr(left, _REC_SHAPE), dim * _WORD)
    left_stride: int = load_i64(load_ptr(left, _REC_STRIDES), dim * _WORD)
    right_stride: int = load_i64(load_ptr(right, _REC_STRIDES), dim * _WORD)
    itemsize: int = load_i64(left, _REC_ITEMSIZE)
    if bitwise != 0 and dim == ndim - 1 and left_stride == itemsize and right_stride == itemsize:
        return _same_bytes(left_data, right_data, length * itemsize)
    index: int = 0
    while index < length:
        equal: int = _equal_from(left, right, dim + 1, ptr_add(left_data, index * left_stride),
                                 ptr_add(right_data, index * right_stride), bitwise)
        if equal != 1:
            return equal
        index = index + 1
    return 1


@c_abi_export("py_memoryview_equal")
def py_memoryview_equal(left, right) -> int:
    """Whether two buffers, at least one a memoryview, have equal shapes and
    equal elements: 1 or 0, 2 when an operand is no buffer (NotImplemented),
    -1 with an exception. A released view equals only itself."""
    if ((_tag(left) == PY_TYPE_MEMORYVIEW and ptr_is_null(_start(left)) != 0)
            or (_tag(right) == PY_TYPE_MEMORYVIEW and ptr_is_null(_start(right)) != 0)):
        return 1 if ptr_eq(left, right) != 0 else 0
    first = stack_alloc(_REC_BYTES)
    second = stack_alloc(_REC_BYTES)
    if _describe(left, first) != 1 or _describe(right, second) != 1:
        return 2
    if _same_shape(first, second) == 0:
        return 0
    code: int = _item_code(load_ptr(first, _REC_FORMAT))
    other: int = _item_code(load_ptr(second, _REC_FORMAT))
    if code == _F_UCS4 or code == _F_WCHAR or other == _F_UCS4 or other == _F_WCHAR:
        return 0
    if _is_compound(code) != 0 or _is_compound(other) != 0:
        return 0
    if load_i64(first, _REC_NBYTES) == 0:
        return 1
    bitwise: int = 0
    if (strcmp(_bare(load_ptr(first, _REC_FORMAT)), _bare(load_ptr(second, _REC_FORMAT))) == 0
            and _bitwise_comparable(load_ptr(first, _REC_FORMAT)) != 0):
        bitwise = 1
    return _equal_from(first, second, 0, load_ptr(first, _REC_START), load_ptr(second, _REC_START), bitwise)


@c_abi_export("py_memoryview_hash")
def py_memoryview_hash(view) -> int:
    """hash(view) == hash(view.tobytes()) for a read-only byte view
    (memory_hash); -1 with ValueError otherwise. A hash taken before
    release() stays valid."""
    known: int = load_i64(view, PYMEMORYVIEWOBJECT_HASH_OFFSET)
    if known != -1:
        return known
    if _live(view) != 0:
        return -1
    if _readonly(view) == 0:
        return _fail(_EXC_VALUE_ERROR, cstr("cannot hash writable memoryview object"))
    code: int = _code(_format(view))
    if code != _F_UBYTE and code != _F_SBYTE and code != _F_CHAR:
        return _fail(_EXC_VALUE_ERROR,
                     cstr("memoryview: hashing is restricted to formats 'B', 'b' or 'c'"))
    held = _tobytes(view, 0)
    if ptr_is_null(held) != 0:
        return -1
    result: int = py_obj_hash(held)
    py_decref(held)
    store_i64(view, PYMEMORYVIEWOBJECT_HASH_OFFSET, result)
    return result


# ---- methods -------------------------------------------------------------------------------


def _tolist(view, dim: int, data):
    if dim == _ndim(view):
        return _unpack(_format(view), _itemsize(view), data)
    length: int = load_i64(_shape(view), dim * _WORD)
    stride: int = load_i64(_strides(view), dim * _WORD)
    out = py_list_new(length)
    if ptr_is_null(out) != 0:
        return null()
    index: int = 0
    while index < length:
        item = _tolist(view, dim + 1, ptr_add(data, index * stride))
        if ptr_is_null(item) != 0:
            py_decref(out)
            return null()
        py_list_append(out, item)
        py_decref(item)
        index = index + 1
    return out


def _tobytes_member(view, order):
    if _live(view) != 0:
        return null()
    fortran: int = 0
    if _tag(order) != PY_TYPE_NONE:
        text = _str_payload(order)
        if ptr_is_null(text) != 0:
            return py_raise_type_named_error(
                cstr("tobytes() argument 'order' must be str or None, not "), order, cstr(""))
        letter: int = 0
        if load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET) == 1:
            letter = load_i8(text, PYSTROBJECT_DATA_OFFSET)
        if letter == 70:  # F
            fortran = 1
        elif letter == 65:  # A
            fortran = 1 if _is_contiguous(view, 1) != 0 and _is_contiguous(view, 0) == 0 else 0
        elif letter != 67:  # C
            return _raise(_EXC_VALUE_ERROR, cstr("order must be 'C', 'F' or 'A'"))
    return _tobytes(view, fortran)


def _hex_member(view, args):
    held = _tobytes(view, 0)
    if ptr_is_null(held) != 0:
        return null()
    result = py_bytes_member_call(_BYTES_MEMBER_HEX, held, args)
    py_decref(held)
    return result


def _is_byte_format(text) -> int:
    code: int = _code(text)
    return 1 if code == _F_UBYTE or code == _F_SBYTE or code == _F_CHAR else 0


def _shape_length(shape) -> int:
    if _tag(shape) == PY_TYPE_LIST:
        return py_list_len(shape)
    return py_tuple_len(shape)


def _shape_item(shape, index: int):
    if _tag(shape) == PY_TYPE_LIST:
        return py_list_get(shape, index)
    return py_tuple_get(shape, index)


def _read_shape(shape, ndim: int, itemsize: int, lengths) -> int:
    """Store the shape's lengths; the product times ``itemsize``, or -1."""
    total: int = itemsize
    dim: int = 0
    while dim < ndim:
        item = _shape_item(shape, dim)
        tag: int = _tag(item)
        if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
            if tag != -1:
                py_decref(item)
            return _fail(_EXC_TYPE_ERROR, cstr("memoryview.cast(): elements of shape must be integers"))
        overflow = stack_alloc(4)
        store_i32(overflow, 0, 0)
        length: int = py_int_to_i64(item, overflow)
        py_decref(item)
        if load_i32(overflow, 0) != 0:
            return _fail(_EXC_OVERFLOW_ERROR, cstr("Python int too large to convert to C ssize_t"))
        if length <= 0:
            return _fail(_EXC_VALUE_ERROR,
                         cstr("memoryview.cast(): elements of shape must be integers > 0"))
        if length > _MAX_SSIZE // total:
            return _fail(_EXC_VALUE_ERROR, cstr("memoryview.cast(): product(shape) > SSIZE_MAX"))
        store_i64(lengths, dim * _WORD, length)
        total = total * length
        dim = dim + 1
    return total


def _has_zero_dimension(view) -> int:
    dim: int = 0
    while dim < _ndim(view) * 2:
        if load_i64(_shape(view), dim * _WORD) == 0:
            return 1
        dim = dim + 1
    return 0


def _cast_member(view, format_, shape):
    """memory_cast: the same memory as another format, optionally between
    one and several dimensions. ``shape`` is NULL when omitted."""
    if _live(view) != 0:
        return null()
    text = _str_payload(format_)
    if ptr_is_null(text) != 0:
        return py_raise_argument_error(cstr("cast() argument 'format' must be str, not "), format_)
    if py_memoryview_is_contiguous(view) == 0:
        return _raise(_EXC_TYPE_ERROR, cstr("memoryview: casts are restricted to C-contiguous views"))
    if (ptr_is_null(shape) == 0 or _ndim(view) != 1) and _has_zero_dimension(view) != 0:
        return _raise(_EXC_TYPE_ERROR, cstr("memoryview: cannot cast view with zeros in shape or strides"))
    ndim: int = 1
    if ptr_is_null(shape) == 0:
        if _tag(shape) != PY_TYPE_LIST and _tag(shape) != PY_TYPE_TUPLE:
            return _raise(_EXC_TYPE_ERROR, cstr("shape must be a list or a tuple"))
        ndim = _shape_length(shape)
        if ndim > _MAX_NDIM:
            return _raise(_EXC_VALUE_ERROR, cstr("memoryview: number of dimensions must not exceed 64"))
        if _ndim(view) != 1 and ndim != 1:
            return _raise(_EXC_TYPE_ERROR, cstr("memoryview: cast must be 1D -> ND or ND -> 1D"))
    name = ptr_add(text, PYSTROBJECT_DATA_OFFSET)
    itemsize: int = 0
    if load_i64(text, PYSTROBJECT_BYTE_LEN_OFFSET) == strlen(name):
        itemsize = _format_size(name)
    if itemsize == 0:
        return _raise(_EXC_VALUE_ERROR, cstr(
            "memoryview: destination format must be a native format prefixed with an optional '@'"))
    if _is_byte_format(_format(view)) == 0 and _is_byte_format(name) == 0:
        return _raise(_EXC_TYPE_ERROR, cstr("memoryview: cannot cast between two non-byte formats"))
    nbytes: int = load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET)
    if nbytes % itemsize != 0:
        return _raise(_EXC_TYPE_ERROR, cstr("memoryview: length is not a multiple of itemsize"))
    lengths = stack_alloc(512)  # _MAX_NDIM words
    store_i64(lengths, 0, nbytes // itemsize)
    if ptr_is_null(shape) == 0:
        product: int = _read_shape(shape, ndim, itemsize, lengths)
        if product < 0:
            return null()
        if product != nbytes:
            return _raise(_EXC_TYPE_ERROR, cstr("memoryview: product(shape) * itemsize != buffer size"))
    base = pcc_gc_load_ptr(view, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    result = _new(base, ndim, itemsize, name, _readonly(view))
    if ptr_is_null(result) != 0:
        return null()
    store_i64(result, PYMEMORYVIEWOBJECT_NBYTES_OFFSET, nbytes)
    memcpy(_shape(result), lengths, ndim * _WORD)
    stride: int = itemsize
    dim: int = ndim - 1
    while dim >= 0:
        store_i64(_strides(result), dim * _WORD, stride)
        stride = stride * load_i64(lengths, dim * _WORD)
        dim = dim - 1
    store_ptr(result, PYMEMORYVIEWOBJECT_START_OFFSET, _start(view))
    return _publish(result)


def _bound(value, default: int) -> int:
    """index()'s start or stop; None is no bound here."""
    if _tag(value) == PY_TYPE_NONE:
        _raise(_EXC_TYPE_ERROR, cstr("slice indices must be integers or have an __index__ method"))
        return 0
    return py_method_bound_i64(value, default)


def _index_member(view, value, start, stop):
    first: int = _bound(start, 0)
    if py_err_occurred() != 0:
        return null()
    last: int = _bound(stop, _MAX_SSIZE)
    if py_err_occurred() != 0 or _live(view) != 0:
        return null()
    if _ndim(view) == 0:
        return _raise(_EXC_TYPE_ERROR, cstr("invalid lookup on 0-dim memory"))
    if _ndim(view) != 1:
        return _raise(_EXC_NOT_IMPLEMENTED, cstr("multi-dimensional lookup is not implemented"))
    length: int = load_i64(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET)
    if first < 0:
        first = first + length
        if first < 0:
            first = 0
    if last < 0:
        last = last + length
    if last > length:
        last = length
    position: int = first
    while position < last:
        item = py_memoryview_item(view, position)
        if ptr_is_null(item) != 0:
            return null()
        equal: int = py_obj_eq(item, value)
        py_decref(item)
        if py_err_occurred() != 0:
            return null()
        if equal != 0:
            return py_int_from_i64(position)
        position = position + 1
    return _raise(_EXC_VALUE_ERROR, cstr("memoryview.index(x): x not found"))


def _count_member(view, value):
    length: int = py_memoryview_len(view)
    if py_err_occurred() != 0:
        return null()
    total: int = 0
    position: int = 0
    while position < length:
        item = py_memoryview_item(view, position)
        if ptr_is_null(item) != 0:
            return null()
        equal: int = py_obj_eq(item, value)
        py_decref(item)
        if py_err_occurred() != 0:
            return null()
        if equal != 0:
            total = total + 1
        position = position + 1
    return py_int_from_i64(total)


def _toreadonly_member(view):
    if _live(view) != 0:
        return null()
    result = _clone(view)
    if ptr_is_null(result) == 0:
        store_i32(result, PYMEMORYVIEWOBJECT_READONLY_OFFSET, 1)
    return _publish(result)


def _buffer_member(view, flags):
    """__buffer__(flags): another view, when the request can be met."""
    request: int = py_obj_index_i64(flags)
    if py_err_occurred() != 0 or _live(view) != 0:
        return null()
    if (request & 1) != 0 and _readonly(view) != 0:  # PyBUF_WRITABLE
        return _raise(_EXC_BUFFER_ERROR, cstr("memoryview: underlying buffer is not writable"))
    if (request & 24) != 24 and py_memoryview_is_contiguous(view) == 0:  # PyBUF_STRIDES
        return _raise(_EXC_BUFFER_ERROR, cstr("memoryview: underlying buffer is not C-contiguous"))
    return _publish(_clone(view))


def _dimension_tuple(words, count: int):
    result = py_tuple_new(count)
    if ptr_is_null(result) != 0:
        return null()
    index: int = 0
    while index < count:
        value = py_int_from_i64(load_i64(words, index * _WORD))
        py_tuple_set_item(result, index, value)
        py_decref(value)
        index = index + 1
    return result


# ---- members of the type object ---------------------------------------------------------------

# Operations 1-12 are data attributes, 13-22 methods, 23-37 special methods
# and 38 the classmethod __class_getitem__.
_VIEW_OBJ = 1
_VIEW_NBYTES = 2
_VIEW_READONLY = 3
_VIEW_ITEMSIZE = 4
_VIEW_FORMAT = 5
_VIEW_NDIM = 6
_VIEW_SHAPE = 7
_VIEW_STRIDES = 8
_VIEW_SUBOFFSETS = 9
_VIEW_C_CONTIGUOUS = 10
_VIEW_F_CONTIGUOUS = 11
_VIEW_CONTIGUOUS = 12
_VIEW_RELEASE = 13
_VIEW_TOBYTES = 14
_VIEW_HEX = 15
_VIEW_TOLIST = 16
_VIEW_CAST = 17
_VIEW_TOREADONLY = 18
_VIEW_INDEX = 19
_VIEW_COUNT = 20
_VIEW_ENTER = 21
_VIEW_EXIT = 22
_VIEW_LEN = 23
_VIEW_GETITEM = 24
_VIEW_SETITEM = 25
_VIEW_DELITEM = 26
_VIEW_EQ = 27
_VIEW_NE = 28
_VIEW_LT = 29
_VIEW_GE = 32
_VIEW_HASH = 33
_VIEW_ITER = 34
_VIEW_REPR = 35
_VIEW_BUFFER = 36
_VIEW_RELEASE_BUFFER = 37
_VIEW_CLASS_GETITEM = 38

_BYTES_MEMBER_HEX = 7  # py_bytes_members: hex(sep, bytes_per_sep)

# Native binder parameter kinds (py_func signature v1).
_SIG_POSITIONAL = 0
_SIG_POSITIONAL_ONLY = 1
_SIG_VAR_POSITIONAL = 3

# cast()'s omitted ``shape``; None is an argument CPython rejects.
define_global_ptr_null("pcc_memoryview_no_shape")


def _member_names():
    """The names of operations 1-38, in order, each NUL-terminated."""
    return cstr(
        "obj\x00nbytes\x00readonly\x00itemsize\x00format\x00ndim\x00shape\x00strides\x00suboffsets\x00"
        "c_contiguous\x00f_contiguous\x00contiguous\x00release\x00tobytes\x00hex\x00tolist\x00cast\x00"
        "toreadonly\x00index\x00count\x00__enter__\x00__exit__\x00__len__\x00__getitem__\x00__setitem__\x00"
        "__delitem__\x00__eq__\x00__ne__\x00__lt__\x00__le__\x00__gt__\x00__ge__\x00__hash__\x00__iter__\x00"
        "__repr__\x00__buffer__\x00__release_buffer__\x00__class_getitem__\x00")


@c_abi_export("py_memoryview_member_name")
def py_memoryview_member_name(operation: int):
    """The static name of member ``operation`` (1-38)."""
    name = _member_names()
    while operation > 1:
        name = ptr_add(name, strlen(name) + 1)
        operation = operation - 1
    return name


@c_abi_export("py_memoryview_member_operation")
def py_memoryview_member_operation(name) -> int:
    """The member called ``name``, or 0."""
    candidate = _member_names()
    operation: int = 1
    while operation <= _VIEW_CLASS_GETITEM:
        if strcmp(candidate, name) == 0:
            return operation
        candidate = ptr_add(candidate, strlen(candidate) + 1)
        operation = operation + 1
    return 0


@c_abi_export("py_memoryview_member_is_data")
def py_memoryview_member_is_data(operation: int) -> int:
    return 1 if operation <= _VIEW_CONTIGUOUS else 0


@c_abi_export("py_memoryview_member_is_class")
def py_memoryview_member_is_class(operation: int) -> int:
    return 1 if operation == _VIEW_CLASS_GETITEM else 0


@c_abi_export("py_memoryview_member_is_slot")
def py_memoryview_member_is_slot(operation: int) -> int:
    """Whether CPython makes the member a slot wrapper (memoryview.__len__)
    rather than a method descriptor (memoryview.tobytes)."""
    return 1 if operation >= _VIEW_LEN and operation <= _VIEW_RELEASE_BUFFER else 0


def _formal_count(operation: int) -> int:
    if operation == _VIEW_INDEX:
        return 4
    if operation == _VIEW_CAST or operation == _VIEW_SETITEM:
        return 3
    if (operation == _VIEW_TOBYTES or operation == _VIEW_COUNT or operation == _VIEW_EXIT
            or operation == _VIEW_GETITEM or operation == _VIEW_BUFFER
            or operation == _VIEW_RELEASE_BUFFER or operation == _VIEW_CLASS_GETITEM):
        return 2
    if operation >= _VIEW_DELITEM and operation <= _VIEW_GE:
        return 2
    return 1


def _no_shape():
    marker = global_load_ptr("pcc_memoryview_no_shape")
    if ptr_is_null(marker) == 0:
        return marker
    # Type construction runs under the builtin-type mutex: one writer.
    marker = py_tuple_new(1)
    if ptr_is_null(marker) != 0:
        return null()
    py_tuple_set_item(marker, 0, global_load_ptr("py_None"))
    global_store_ptr("pcc_memoryview_no_shape", marker)
    return marker


def _default_formal(signature, index: int, name, kind: int, value) -> int:
    """py_member_formal with an owned default, which it releases."""
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_member_formal(signature, index, name, kind, value)
    py_decref(value)
    return status


@c_abi_export("py_memoryview_member_signature")
def py_memoryview_member_signature(operation: int):
    """CPython's signature of member ``operation`` for the native binder, NEW."""
    if operation == _VIEW_HEX:
        return py_bytes_member_signature(_BYTES_MEMBER_HEX)
    signature = py_member_signature_new(_formal_count(operation))
    if ptr_is_null(signature) != 0:
        return null()
    receiver = cstr("self")
    if operation == _VIEW_CLASS_GETITEM:
        receiver = cstr("cls")
    status: int = py_member_formal(signature, 0, receiver, _SIG_POSITIONAL_ONLY, null())
    if operation == _VIEW_TOBYTES:
        status = status | _default_formal(
            signature, 1, cstr("order"), _SIG_POSITIONAL, py_str_new(cstr("C"), 1))
    elif operation == _VIEW_CAST:
        status = status | py_member_formal(signature, 1, cstr("format"), _SIG_POSITIONAL, null())
        marker = _no_shape()
        if ptr_is_null(marker) != 0:
            py_decref(signature)
            return null()
        status = status | py_member_formal(signature, 2, cstr("shape"), _SIG_POSITIONAL, marker)
    elif operation == _VIEW_INDEX:
        status = status | py_member_formal(signature, 1, cstr("value"), _SIG_POSITIONAL_ONLY, null())
        status = status | _default_formal(
            signature, 2, cstr("start"), _SIG_POSITIONAL_ONLY, py_int_from_i64(0))
        status = status | _default_formal(
            signature, 3, cstr("stop"), _SIG_POSITIONAL_ONLY, py_int_from_i64(_MAX_SSIZE))
    elif operation == _VIEW_EXIT:
        status = status | py_member_formal(signature, 1, cstr("exc_info"), _SIG_VAR_POSITIONAL, null())
    elif operation == _VIEW_SETITEM:
        status = status | py_member_formal(signature, 1, cstr("key"), _SIG_POSITIONAL_ONLY, null())
        status = status | py_member_formal(signature, 2, cstr("value"), _SIG_POSITIONAL_ONLY, null())
    elif _formal_count(operation) == 2:
        name = cstr("value")
        if operation == _VIEW_GETITEM or operation == _VIEW_DELITEM or operation == _VIEW_CLASS_GETITEM:
            name = cstr("key")
        elif operation == _VIEW_BUFFER:
            name = cstr("flags")
        elif operation == _VIEW_RELEASE_BUFFER:
            name = cstr("buffer")
        status = status | py_member_formal(signature, 1, name, _SIG_POSITIONAL_ONLY, null())
    if status != 0:
        py_decref(signature)
        return null()
    return signature


def _data_member(operation: int, view):
    if _live(view) != 0:
        return null()
    if operation == _VIEW_OBJ:
        return py_memoryview_exporter(view)
    if operation == _VIEW_NBYTES:
        return py_int_from_i64(load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
    if operation == _VIEW_READONLY:
        return _bool(_readonly(view))
    if operation == _VIEW_ITEMSIZE:
        return py_int_from_i64(_itemsize(view))
    if operation == _VIEW_FORMAT:
        return py_str_new(_format(view), strlen(_format(view)))
    if operation == _VIEW_NDIM:
        return py_int_from_i64(_ndim(view))
    if operation == _VIEW_SHAPE:
        return _dimension_tuple(_shape(view), _ndim(view))
    if operation == _VIEW_STRIDES:
        return _dimension_tuple(_strides(view), _ndim(view))
    if operation == _VIEW_SUBOFFSETS:
        return py_tuple_new(0)
    if operation == _VIEW_C_CONTIGUOUS:
        return _bool(_is_contiguous(view, 0))
    if operation == _VIEW_F_CONTIGUOUS:
        return _bool(_is_contiguous(view, 1))
    return _bool(1 if _is_contiguous(view, 0) != 0 or _is_contiguous(view, 1) != 0 else 0)


def _compare_member(operation: int, view, value):
    if operation == _VIEW_EQ or operation == _VIEW_NE:
        equal: int = py_memoryview_equal(view, value)
        if equal < 0:
            return null()
        if equal != 2:
            if operation == _VIEW_NE:
                equal = 1 - equal
            return _bool(equal)
    result = global_load_ptr("py_NotImplemented")
    py_incref(result)
    return result


def _argument(args, index: int):
    """Bound argument ``index``, NEW. ``args`` points at the words of a
    member's arguments, receiver first: the items of the argument tuple, or
    the slots of a vector call. The caller keeps them until the call returns."""
    value = load_ptr(args, index * C_POINTER_SIZE)
    if ptr_is_null(value) == 0:
        py_incref(value)
    return value


def _call(operation: int, view, args, first):
    """Methods and special methods; ``first`` is the first argument after
    the receiver (borrowed), or NULL."""
    if operation == _VIEW_RELEASE or operation == _VIEW_EXIT:
        if py_memoryview_release(view) != 0:
            return null()
        return _none()
    if operation == _VIEW_TOBYTES:
        return _tobytes_member(view, first)
    if operation == _VIEW_HEX:
        return _hex_member(view, args)
    if operation == _VIEW_TOLIST:
        if _live(view) != 0:
            return null()
        return _tolist(view, 0, _start(view))
    if operation == _VIEW_CAST:
        shape = _argument(args, 2)
        given = shape
        if ptr_eq(shape, _no_shape()) != 0:
            given = null()
        result = _cast_member(view, first, given)
        py_decref(shape)
        return result
    if operation == _VIEW_TOREADONLY:
        return _toreadonly_member(view)
    if operation == _VIEW_INDEX:
        start = _argument(args, 2)
        stop = _argument(args, 3)
        position = _index_member(view, first, start, stop)
        py_decref(start)
        py_decref(stop)
        return position
    if operation == _VIEW_COUNT:
        return _count_member(view, first)
    if operation == _VIEW_ENTER:
        if _live(view) != 0:
            return null()
        py_incref(view)
        return view
    if operation == _VIEW_LEN:
        length: int = py_memoryview_len(view)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(length)
    if operation == _VIEW_GETITEM:
        return py_memoryview_getitem(view, first)
    if operation == _VIEW_SETITEM:
        value = _argument(args, 2)
        stored: int = py_memoryview_setitem(view, first, value)
        py_decref(value)
        if stored != 0:
            return null()
        return _none()
    if operation == _VIEW_DELITEM:
        if py_memoryview_setitem(view, first, null()) != 0:
            return null()
        return _none()
    if operation >= _VIEW_EQ and operation <= _VIEW_GE:
        return _compare_member(operation, view, first)
    if operation == _VIEW_HASH:
        hashed: int = py_memoryview_hash(view)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(hashed)
    if operation == _VIEW_ITER:
        return py_obj_iter(view)
    if operation == _VIEW_REPR:
        return py_obj_repr(view)
    if operation == _VIEW_BUFFER:
        return _buffer_member(view, first)
    if operation == _VIEW_RELEASE_BUFFER:
        if _tag(first) != PY_TYPE_MEMORYVIEW:
            return _raise(_EXC_TYPE_ERROR, cstr("expected a memoryview object"))
        if py_memoryview_release(first) != 0:
            return null()
        return _none()
    return _raise(_EXC_TYPE_ERROR, cstr("unknown memoryview member"))


@c_abi_export("py_memoryview_member_call")
def py_memoryview_member_call(operation: int, view, args):
    """Member ``operation`` of an exact memoryview, NEW. ``args`` points at the
    words of its bound arguments, receiver first."""
    if operation <= _VIEW_CONTIGUOUS:
        return _data_member(operation, view)
    first = null()
    if _formal_count(operation) > 1 or operation == _VIEW_HEX:
        first = _argument(args, 1)
    result = _call(operation, view, args, first)
    if ptr_is_null(first) == 0:
        py_decref(first)
    return result


@c_abi_export("py_memoryview_class_member_call")
def py_memoryview_class_member_call(cls, args):
    """memoryview.__class_getitem__(key): a types.GenericAlias, NEW."""
    key = _argument(args, 1)
    result = py_builtin_generic_alias(cls, key)
    py_decref(key)
    return result
