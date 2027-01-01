"""pcc-Python owners for the no-libpython buffer/memoryview surface.

Replaces the PyObject_CheckBuffer / PyObject_GetBuffer / PyMemoryView_*
block of the removed py_capi_shim.c. A buffer lies in a bytes or bytearray
leaf, which a memoryview holds as its base; PyBuffer_Release lives in
py_capi_misc_runtime.py.

Py_buffer layout (CPython): buf@0, obj@8, len@16, itemsize@24,
readonly@32 (i32), ndim@36 (i32), format@40, shape@48, strides@56,
suboffsets@64, internal@72.
PccBufferMeta: shape@0 (i64), strides@8 (i64).
Bytes/bytearray payloads use the shared py_bytes_data_ptr accessor.
PyMemoryViewObject is declared in py_internal.h.

A view caches one public 80-byte Py_buffer for PyMemoryView_GET_BUFFER. Its
obj is a borrowed alias of the view's base reference, which the GC visits;
its format, shape and strides point into the view. The opaque internal@72
word stays NULL: the one collector never moves the payload, so no exporter
record exists.

Owned surface (stable C ABI names):

  PyObject_CheckBuffer, PyObject_GetBuffer, PyByteArray_FromStringAndSize,
  PyMemoryView_Check,
  PyMemoryView_FromObject, PyMemoryView_FromMemory, PyMemoryView_GetContiguous,
  PyBuffer_IsContiguous

py_memoryview_new takes the views of extension objects from
pcc_capi_exporter_view. The base of such a view is a private tracked owner of the
actual returned Py_buffer.obj and its record.

Public object type tags come from the generated ``py_abi_constants`` module.
Private buffer flags remain owned here:
  PyBUF_WRITABLE 0x0001, PyBUF_FORMAT 0x0004, PyBUF_ND 0x0008,
  PyBUF_STRIDES 0x0018, PyBUF_WRITE 0x0200
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET,
    PYBYTEARRAYOBJECT_CAPACITY_OFFSET,
    PYBYTEARRAYOBJECT_DATA_OFFSET,
    PYBYTEARRAYOBJECT_EXPORTS_OFFSET,
    PYMEMORYVIEWOBJECT_BASE_OFFSET,
    PYMEMORYVIEWOBJECT_DIMS_OFFSET,
    PYMEMORYVIEWOBJECT_EXPORTS_OFFSET,
    PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET,
    PYMEMORYVIEWOBJECT_NBYTES_OFFSET,
    PYMEMORYVIEWOBJECT_NDIM_OFFSET,
    PYMEMORYVIEWOBJECT_READONLY_OFFSET,
    PYMEMORYVIEWOBJECT_START_OFFSET,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_MANAGED_BUFFER,
)

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i64,
    atomic_store_i64,
    call_c_abi,
    cstr,
    define_global_i32,
    define_global_ptr_null,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
)

py_type_of = extern("pcc_py_type_of", (c_ptr,), c_int64)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
PyType_GetSlot = extern("PyType_GetSlot", (c_ptr, c_int32), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_data_ptr = extern("py_bytes_data_ptr", (c_ptr,), c_ptr)
py_memoryview_new = extern("py_memoryview_new", (c_ptr,), c_ptr)
pcc_memoryview_over_strided_items = extern(
    "pcc_memoryview_over_strided_items", (c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_int64, c_ptr, c_ptr, c_int64), c_ptr)
py_memoryview_is_contiguous = extern("py_memoryview_is_contiguous", (c_ptr,), c_int64)
py_memoryview_is_fortran_contiguous = extern("py_memoryview_is_fortran_contiguous", (c_ptr,), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_buffer_method_view = extern("py_buffer_method_view", (c_ptr,), c_ptr)
py_memoryview_format = extern("py_memoryview_format", (c_ptr,), c_ptr)
py_memoryview_tobytes = extern("py_memoryview_tobytes", (c_ptr,), c_ptr)
py_memoryview_tobytes_in_order = extern("py_memoryview_tobytes_in_order", (c_ptr, c_int64), c_ptr)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
PyMem_Malloc = extern("PyMem_Malloc", (c_int64,), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_raise_joined = extern("pcc_capi_raise_joined", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_void)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
PyBuffer_Release = extern("PyBuffer_Release", (c_ptr,), c_void)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_bytearray_payload_lock = extern("py_bytearray_payload_lock", (c_ptr,), c_void)
py_bytearray_payload_unlock = extern("py_bytearray_payload_unlock", (c_ptr,), c_void)
pcc_gc_memoryview_initialize_owned_buffer = extern(
    "pcc_gc_memoryview_initialize_owned_buffer", (c_ptr, c_ptr), c_int64
)
pcc_gc_memoryview_refresh_owned_buffer = extern(
    "pcc_gc_memoryview_refresh_owned_buffer", (c_ptr,), c_int64
)
pcc_gc_note_frame_enter_local_checked = extern(
    "pcc_gc_note_frame_enter_local_checked", (c_ptr, c_ptr), c_int64
)
pcc_gc_note_frame_leave_local = extern("pcc_gc_note_frame_leave_local", (c_ptr,), c_void)
pcc_thread_no_park_enter = extern("pcc_thread_no_park_enter", (), c_void)
pcc_extension_lock_enter = extern("pcc_extension_lock_enter", (), c_int64)
pcc_extension_lock_leave = extern("pcc_extension_lock_leave", (c_int64,), c_void)
pcc_thread_no_park_exit = extern("pcc_thread_no_park_exit", (), c_void)
pcc_gc_resolve_borrowed_root_slot_unlocked = extern(
    "pcc_gc_resolve_borrowed_root_slot_unlocked", (c_ptr, c_int64), c_ptr
)

define_global_ptr_null("pcc_capi_buffer_lease_head")

# Private temporary borrowed original, never part of either public record.
_GET_ORIGINAL = 0
_GET_ROOT_BYTES = 8
_GET_UNSUPPORTED = -1
_GET_READONLY = -2
_GET_NO_ROOTS = -3
_GET_RELEASED = -4
_GET_REFUSED = -5
define_global_i32("pcc_capi_buffer_get_borrowed_map", -1)

# The cached Py_buffer; its opaque internal word stays NULL.
_OWNED_BUFFER_INTERNAL = 72
_OWNED_BUFFER_BYTES = 80


def _not_a_buffer(obj, before) -> None:
    kind = pcc_capi_type(obj)
    name = cstr("object")
    if not ptr_is_null(kind):
        name = load_ptr(kind, 32)  # tp_name
    pcc_capi_raise_joined(3, before, cstr("a bytes-like object is required, not '"), name, cstr("'"), null())


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _runtime_error(message) -> None:
    py_raise_owned(py_exc_new(7, message))  # PY_EXC_RUNTIMEERROR


def _value_error(message) -> None:
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


def _buffer_leaf(obj) -> c_ptr:
    """The bytes or bytearray that holds an exporter's bytes, borrowed: the
    object itself, or a memoryview's base. NULL for a released view and for
    any other object."""
    if ptr_is_null(obj) or is_tagged_int(obj):
        return null()
    tag: int = load_i32(obj, 8)
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return obj
    if tag == PY_TYPE_MEMORYVIEW:
        return pcc_gc_load_ptr(obj, ptr_add(obj, PYMEMORYVIEWOBJECT_BASE_OFFSET))
    return null()


def _is_view(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    return 1 if load_i32(obj, 8) == PY_TYPE_MEMORYVIEW else 0


def _bytearray_from_memory(data, length: int) -> c_ptr:
    if length < 0:
        length = 0
    overhead: int = PYBYTEARRAYOBJECT_DATA_OFFSET + 1
    if length > 9223372036854775807 - overhead:
        py_raise_owned(py_exc_new(19, cstr("byte count is too large")))
        return null()
    total: int = overhead + length
    obj = pcc_gc_alloc(total, PY_TYPE_BYTEARRAY, 0)  # PY_TYPE_BYTEARRAY
    if ptr_is_null(obj):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("bytearray: out of memory")))
        return null()
    store_i64(obj, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, length)
    store_i64(obj, PYBYTEARRAYOBJECT_CAPACITY_OFFSET, length)
    payload = py_bytes_data_ptr(obj)
    if length > 0 and not ptr_is_null(data):
        memcpy(payload, data, length)
    store_i8(payload, length, 0)
    return obj


@c_abi_typed_export("PyByteArray_FromStringAndSize", "ptr", ("ptr", "i64"))
def PyByteArray_FromStringAndSize(data, size: int) -> c_ptr:
    if size < 0:
        py_raise_owned(py_exc_new(64, cstr("Negative size passed to PyByteArray_FromStringAndSize")))
        return null()
    return _bytearray_from_memory(data, size)


@c_abi_typed_export("PyObject_CheckBuffer", "i32", ("ptr",))
def PyObject_CheckBuffer(obj) -> int:
    if _is_view(obj) != 0 or not ptr_is_null(_buffer_leaf(obj)):
        return 1
    type_obj = pcc_capi_cext_type_for_object(obj)
    if not ptr_is_null(type_obj) and not ptr_is_null(PyType_GetSlot(type_obj, 1)):
        return 1
    return 1 if py_obj_special_state(obj, cstr("__buffer__")) == 1 else 0


def _buffer_get_open_roots(obj, flags: int, roots) -> int:
    # The C caller keeps its input alive. Borrow only the original across
    # metadata allocation: its view may release and drop the base there.
    # Caller has already entered no-park. Validate before fallible registration.
    pcc_py_gc_minor_graph_lock()
    status: int = 0
    if _is_view(obj) != 0:
        if ptr_is_null(load_ptr(obj, PYMEMORYVIEWOBJECT_START_OFFSET)):
            status = _GET_RELEASED
        elif not ptr_is_null(_view_request_error(obj, flags)):
            status = _GET_REFUSED
    else:
        leaf = _buffer_leaf(obj)
        if ptr_is_null(leaf):
            status = _GET_UNSUPPORTED
        elif (flags & 0x0001) != 0 and load_i32(leaf, 8) == PY_TYPE_BYTES:
            status = _GET_READONLY
    if status == 0:
        store_ptr(roots, _GET_ORIGINAL, obj)
    pcc_py_gc_minor_graph_unlock()
    # No-park still protects the initialized original. Allocate a frame
    # arena outside the graph transaction if needed.
    if status == 0:
        if pcc_gc_note_frame_enter_local_checked(
            global_addr("pcc_capi_buffer_get_borrowed_map"), roots
        ) != 1:
            store_ptr(roots, _GET_ORIGINAL, null())
            status = _GET_NO_ROOTS
        else:
            status = 1
    return status


def _buffer_get_close_roots(roots, registered: int) -> None:
    store_ptr(roots, _GET_ORIGINAL, null())
    if registered == 1:
        pcc_gc_note_frame_leave_local(roots)


def _view_request_error(obj, flags: int) -> c_ptr:
    """memory_getbuf's refusal of a live view's request, or NULL."""
    if (flags & 0x0001) != 0 and load_i32(obj, PYMEMORYVIEWOBJECT_READONLY_OFFSET) != 0:
        return cstr("memoryview: underlying buffer is not writable")
    contiguous: int = py_memoryview_is_contiguous(obj)
    strides: int = 1 if (flags & 0x0018) == 0x0018 else 0
    # PyBUF_C_CONTIGUOUS, and any request that does not take strides.
    if contiguous == 0 and ((flags & 0x0038) == 0x0038 or strides == 0):
        return cstr("memoryview: underlying buffer is not C-contiguous")
    if load_i32(obj, PYMEMORYVIEWOBJECT_NDIM_OFFSET) > 1 or contiguous == 0:
        # In one dimension the two orders are the same.
        if (flags & 0x0058) == 0x0058 and py_memoryview_is_fortran_contiguous(obj) == 0:
            return cstr("memoryview: underlying buffer is not Fortran contiguous")
    if (flags & 0x0098) == 0x0098 and contiguous == 0 and py_memoryview_is_fortran_contiguous(obj) == 0:
        return cstr("memoryview: underlying buffer is not contiguous")
    if (flags & 0x0008) == 0 and (flags & 0x0004) != 0:
        return cstr("memoryview: cannot cast to unsigned bytes if the format flag is present")
    return null()


def _view_describe(obj, view, flags: int) -> None:
    """Publish a memoryview's own layout in a Py_buffer. shape and strides
    point into the view, which view->obj keeps alive and whose release()
    waits for the record counted here."""
    ndim: int = load_i32(obj, PYMEMORYVIEWOBJECT_NDIM_OFFSET)
    store_ptr(view, 0, load_ptr(obj, PYMEMORYVIEWOBJECT_START_OFFSET))
    store_i64(view, 16, load_i64(obj, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
    store_i64(view, 24, load_i64(obj, PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET))
    store_i32(view, 32, load_i32(obj, PYMEMORYVIEWOBJECT_READONLY_OFFSET))
    if (flags & 0x0004) != 0:
        store_ptr(view, 40, py_memoryview_format(obj))
    if (flags & 0x0008) != 0:
        store_i32(view, 36, ndim)
        # A 0-dimension view publishes no shape; the record starts zeroed.
        shape = ptr_add(obj, PYMEMORYVIEWOBJECT_DIMS_OFFSET)
        if ndim > 0:
            store_ptr(view, 48, shape)
        if ndim > 0 and (flags & 0x0018) == 0x0018:
            store_ptr(view, 56, ptr_add(shape, ndim * 8))
    atomic_rmw_i64("add", obj, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, 1, "acq_rel")


@c_abi_typed_export("PyObject_GetBuffer", "i32", ("ptr", "ptr", "i32"))
def PyObject_GetBuffer(obj, view, flags: int) -> int:
    if ptr_is_null(view):
        _runtime_error(cstr("NULL Py_buffer"))
        return -1
    pcc_thread_no_park_enter()
    memset(view, 0, 80)
    roots = stack_alloc(_GET_ROOT_BYTES)
    memset(roots, 0, _GET_ROOT_BYTES)
    registered: int = _buffer_get_open_roots(obj, flags, roots)
    pcc_thread_no_park_exit()
    if registered == _GET_UNSUPPORTED:
        # The exporter fills the complete view, including its own opaque
        # internal pointer and one strong reference in view->obj. Call it
        # outside the graph lock and the no-park region.
        type_obj = pcc_capi_cext_type_for_object(obj)
        if not ptr_is_null(type_obj):
            getbuffer = PyType_GetSlot(type_obj, 1)  # Py_bf_getbuffer
            if not ptr_is_null(getbuffer):
                result = stack_alloc(4)
                entered: int = pcc_extension_lock_enter()
                call_c_abi(getbuffer, "i32", ("ptr", "ptr", "i32"), (obj, view, flags), result)
                pcc_extension_lock_leave(entered)
                return load_i32(result, 0)
        exported = py_buffer_method_view(obj)
        if not ptr_is_null(exported):
            # view->obj is this memoryview, not the object CPython gives.
            status: int = PyObject_GetBuffer(exported, view, flags)
            py_decref(exported)
            return status
        if py_err_occurred() == 0:
            _not_a_buffer(obj, null())
        return -1
    if registered == _GET_READONLY:
        py_raise_owned(py_exc_new(62, cstr("Object is not writable.")))  # PY_EXC_BUFFERERROR
        return -1
    if registered == _GET_NO_ROOTS:
        _runtime_error(cstr("out of memory creating buffer view"))
        return -1
    if registered == _GET_RELEASED:
        _value_error(cstr("operation forbidden on released memoryview object"))
        return -1
    if registered == _GET_REFUSED:
        py_raise_owned(py_exc_new(62, _view_request_error(obj, flags)))  # PY_EXC_BUFFERERROR
        return -1
    meta = PyMem_Malloc(48)
    if ptr_is_null(meta):
        _buffer_get_close_roots(roots, registered)
        _runtime_error(cstr("out of memory creating buffer view"))
        return -1
    pcc_py_gc_minor_graph_lock()
    obj = pcc_gc_resolve_borrowed_root_slot_unlocked(roots, _GET_ORIGINAL)
    # The borrowed original survives; its former base need not. Revalidate
    # admission before sampling the base or publishing any lease record.
    if _is_view(obj) != 0 and ptr_is_null(load_ptr(obj, PYMEMORYVIEWOBJECT_START_OFFSET)):
        pcc_py_gc_minor_graph_unlock()
        PyMem_Free(meta)
        _buffer_get_close_roots(roots, registered)
        _value_error(cstr("operation forbidden on released memoryview object"))
        return -1
    lease_owner = _buffer_leaf(obj)
    # Sample once, at registration, never across the metadata allocation.
    # A bytearray's pointer and length are one pair under its payload lock.
    # Another owner holds memory that only its view describes.
    leaf_type: int = load_i32(lease_owner, 8)
    buf = null()
    length: int = 0
    if leaf_type == PY_TYPE_BYTES or leaf_type == PY_TYPE_BYTEARRAY:
        py_bytearray_payload_lock(lease_owner)
        buf = py_bytes_data_ptr(lease_owner)
        length = load_i64(lease_owner, 16)
        if leaf_type == PY_TYPE_BYTEARRAY:
            count: int = load_i64(lease_owner, PYBYTEARRAYOBJECT_EXPORTS_OFFSET)
            store_i64(lease_owner, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, count + 1)
        py_bytearray_payload_unlock(lease_owner)
    readonly: int = 1 if leaf_type == PY_TYPE_BYTES else 0
    store_i64(meta, 0, length)  # shape
    store_i64(meta, 8, 1)  # strides
    store_ptr(meta, 16, lease_owner)
    store_ptr(meta, 24, obj)
    store_i64(meta, 40, 0)  # external until the actual managed owner adopts it
    store_ptr(meta, 32, global_load_ptr("pcc_capi_buffer_lease_head"))
    global_store_ptr("pcc_capi_buffer_lease_head", meta)
    store_ptr(view, 0, buf)  # buf
    store_ptr(view, 8, obj)  # obj
    store_i64(view, 16, length)  # len
    store_i64(view, 24, 1)  # itemsize
    store_i32(view, 32, readonly)  # readonly
    if (flags & 0x0008) != 0:  # PyBUF_ND
        store_i32(view, 36, 1)  # ndim
    else:
        store_i32(view, 36, 0)
    if (flags & 0x0004) != 0:  # PyBUF_FORMAT
        store_ptr(view, 40, cstr("B"))
    else:
        store_ptr(view, 40, null())
    if (flags & 0x0008) != 0:
        store_ptr(view, 48, meta)  # shape
        if (flags & 0x0018) == 0x0018:  # PyBUF_STRIDES
            store_ptr(view, 56, ptr_add(meta, 8))  # strides
        else:
            store_ptr(view, 56, null())
    else:
        store_ptr(view, 48, null())
        store_ptr(view, 56, null())
    store_ptr(view, 64, null())  # suboffsets
    store_ptr(view, 72, meta)  # internal
    if _is_view(obj) != 0:
        _view_describe(obj, view, flags)
    pcc_py_gc_minor_graph_unlock()
    py_incref(obj)  # The installed record pins the original across this call.
    _buffer_get_close_roots(roots, registered)
    return 0


def _copy_in_c_order(target, view) -> None:
    """The elements of a strided view, last index fastest."""
    ndim: int = load_i32(view, 36)
    size: int = load_i64(view, 24)
    shape = load_ptr(view, 48)
    strides = load_ptr(view, 56)
    suboffsets = load_ptr(view, 64)
    count: int = 1
    axis: int = 0
    while axis < ndim:
        count = count * load_i64(shape, axis * 8)
        axis = axis + 1
    index = stack_alloc(64 * 8)
    memset(index, 0, 64 * 8)
    done: int = 0
    while done < count:
        item = load_ptr(view, 0)
        axis = 0
        while axis < ndim:
            item = ptr_add(item, load_i64(index, axis * 8) * load_i64(strides, axis * 8))
            if not ptr_is_null(suboffsets) and load_i64(suboffsets, axis * 8) >= 0:
                item = ptr_add(load_ptr(item, 0), load_i64(suboffsets, axis * 8))
            axis = axis + 1
        memcpy(ptr_add(target, done * size), item, size)
        done = done + 1
        axis = ndim - 1
        while axis >= 0:
            step: int = load_i64(index, axis * 8) + 1
            if step < load_i64(shape, axis * 8):
                store_i64(index, axis * 8, step)
                break
            store_i64(index, axis * 8, 0)
            axis = axis - 1


@c_abi_typed_export("pcc_capi_exporter_bytes", "ptr", ("ptr",))
def pcc_capi_exporter_bytes(obj) -> c_ptr:
    """The memory a C object exports, or a view its class's ``__buffer__``
    returns, in C order, as a NEW bytes; NULL -- without an exception when
    the type exports none."""
    if ptr_is_null(obj) or is_tagged_int(obj):
        return null()
    actual = pcc_capi_cext_type_for_object(obj)
    if ptr_is_null(actual) or ptr_is_null(PyType_GetSlot(actual, 1)):  # bf_getbuffer
        exported = py_buffer_method_view(obj)
        if ptr_is_null(exported):
            return null()
        copied = py_memoryview_tobytes(exported)
        py_decref(exported)
        return copied
    view = stack_alloc(80)
    memset(view, 0, 80)
    if PyObject_GetBuffer(obj, view, 0x011C) != 0:  # PyBUF_FULL_RO
        return null()
    length: int = load_i64(view, 16)
    out = null()
    if load_i32(view, 36) > 64:
        _value_error(cstr("memoryview: number of dimensions must not exceed 64"))
    elif ptr_is_null(load_ptr(view, 56)):
        out = py_bytes_new(load_ptr(view, 0), length)
    else:
        out = py_bytes_new(null(), length)
        if not ptr_is_null(out):
            _copy_in_c_order(py_bytes_data_ptr(out), view)
    PyBuffer_Release(view)
    return out


# ---- views of an extension's memory -------------------------------------------------
#
# Each derived view owns the same private managed-buffer object. Its field
# at 16 owns exactly the reference returned in Py_buffer.obj; the record's
# copy is an alias until the intact record takes that owner back for release.
# Offset 24 holds the actual, not copied, Py_buffer allocation.
# Offset 32 remembers an authenticated internal lease node, or NULL.


def _managed_buffer(base) -> c_ptr:
    if ptr_is_null(base) or is_tagged_int(base) or load_i32(base, 8) != PY_TYPE_MANAGED_BUFFER:
        return null()
    return load_ptr(base, 24)


@c_abi_typed_export("pcc_capi_managed_buffer_take", "ptr", ("ptr",))
def pcc_capi_managed_buffer_take(base) -> c_ptr:
    # The ordinary last owner is untracked before deallocation. The GC
    # calls this only with the world stopped, after closing its chosen
    # views' admission. Detach both fields before invoking any C callback.
    buffer = _managed_buffer(base)
    if not ptr_is_null(buffer):
        meta = load_ptr(base, 32)
        if not ptr_is_null(meta):
            # This record is still ours; the list node cannot retire before
            # its one PyBuffer_Release. Reclassify the intact raw lease as
            # external BEFORE removing its counted graph edge. A stop
            # between these stores is conservative rather than missing it.
            if atomic_load_i64(meta, 40, "acquire") != ptr_to_int(base):
                pcc_platform_abort()
            atomic_store_i64(meta, 40, 0, "release")
            store_ptr(base, 32, null())
        store_ptr(base, 24, null())
        store_ptr(base, 16, null())
    return buffer


@c_abi_typed_export("pcc_capi_managed_buffer_drop_record", "void", ("ptr",))
def pcc_capi_managed_buffer_drop_record(buffer) -> None:
    if not ptr_is_null(buffer):
        PyBuffer_Release(buffer)
        PyMem_Free(buffer)


@c_abi_typed_export("py_dealloc_managed_buffer", "void", ("ptr",))
def py_dealloc_managed_buffer(base) -> None:
    pcc_capi_managed_buffer_drop_record(pcc_capi_managed_buffer_take(base))
    pcc_gc_free_object_memory(base)


@c_abi_typed_export("pcc_capi_managed_buffer_exporter", "ptr", ("ptr",))
def pcc_capi_managed_buffer_exporter(base) -> c_ptr:
    """Borrow the actual returned buffer owner, never a synthetic view edge."""
    if ptr_is_null(_managed_buffer(base)):
        return null()
    return load_ptr(base, 16)


def _view_of_buffer(base, buffer) -> c_ptr:
    """memoryobject.c mbuf_add_view and init_shape_strides: a NEW view of ``buffer``, which ``base`` manages."""
    ndim: int = load_i32(buffer, 36)
    if ndim > 64:
        _value_error(cstr("memoryview: number of dimensions must not exceed 64"))
        return null()
    suboffsets = load_ptr(buffer, 64)
    axis: int = 0
    while not ptr_is_null(suboffsets) and axis < ndim:
        if load_i64(suboffsets, axis * 8) >= 0:
            py_raise_owned(py_exc_new(62, cstr("memoryview: suboffsets are not supported")))  # PY_EXC_BUFFERERROR
            return null()
        axis = axis + 1
    itemsize: int = load_i64(buffer, 24)
    text = load_ptr(buffer, 40)
    if ptr_is_null(text):
        text = cstr("B")
    shape = load_ptr(buffer, 48)
    if ptr_is_null(shape):
        # Only a buffer of one dimension may leave out its shape.
        shape = stack_alloc(8)
        store_i64(shape, 0, load_i64(buffer, 16) // itemsize if itemsize > 0 else 0)
    start = load_ptr(buffer, 0)
    if ptr_is_null(start):
        start = buffer  # An empty buffer without an address; a view without one is released.
    return pcc_memoryview_over_strided_items(
        base, start, text, itemsize, load_i32(buffer, 32), ndim, shape,
        load_ptr(buffer, 56), load_i64(buffer, 16))


def _adopt_internal_view_lease(base, buffer) -> None:
    # A forwarding exporter can return an existing view's real lease.
    # Authenticate the opaque word through actual list membership AND
    # returned owner identity; never dereference a foreign internal word.
    owner = load_ptr(buffer, 8)
    if _is_view(owner) == 0:
        return
    internal = load_ptr(buffer, 72)
    if ptr_is_null(internal):
        return
    pcc_py_gc_minor_graph_lock()
    meta = global_load_ptr("pcc_capi_buffer_lease_head")
    while not ptr_is_null(meta):
        if ptr_eq(meta, internal):
            if ptr_eq(load_ptr(meta, 24), owner):
                # Successful GetBuffer transfers a fresh acquisition.
                if atomic_load_i64(meta, 40, "acquire") != 0:
                    pcc_platform_abort()
                store_ptr(base, 32, meta)
                atomic_store_i64(meta, 40, ptr_to_int(base), "release")
            break
        meta = load_ptr(meta, 32)
    pcc_py_gc_minor_graph_unlock()


@c_abi_typed_export("pcc_capi_exporter_view", "ptr", ("ptr",))
def pcc_capi_exporter_view(obj) -> c_ptr:
    """A NEW memoryview of the memory that a C object exports; NULL, without an
    exception when its type exports none."""
    if ptr_is_null(obj) or is_tagged_int(obj):
        return null()
    actual = pcc_capi_cext_type_for_object(obj)
    if ptr_is_null(actual) or ptr_is_null(PyType_GetSlot(actual, 1)):  # bf_getbuffer
        return null()
    buffer = PyMem_Malloc(80)
    if ptr_is_null(buffer):
        _runtime_error(cstr("out of memory creating buffer view"))
        return null()
    if PyObject_GetBuffer(obj, buffer, 0x011C) != 0:  # PyBUF_FULL_RO
        PyMem_Free(buffer)
        return null()
    return _view_of_record(buffer)


def _view_of_record(buffer) -> c_ptr:
    """A NEW memoryview that takes over ``buffer``, a complete Py_buffer in memory of its own."""
    base = pcc_gc_alloc(40, PY_TYPE_MANAGED_BUFFER, 0)
    if ptr_is_null(base):
        PyBuffer_Release(buffer)
        PyMem_Free(buffer)
        if py_err_occurred() == 0:
            _runtime_error(cstr("out of memory creating buffer view"))
        return null()
    # Move the already-counted Py_buffer.obj reference to the graph slot.
    # Raw record retains its alias for the original release protocol.
    store_ptr(base, 16, load_ptr(buffer, 8))
    store_ptr(base, 24, buffer)
    py_gc_track(base)
    _adopt_internal_view_lease(base, buffer)
    view = _view_of_buffer(base, buffer)
    py_decref(base)
    return view


@c_abi_typed_export("PyMemoryView_Check", "i32", ("ptr",))
def PyMemoryView_Check(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    if load_i32(obj, 8) == PY_TYPE_MEMORYVIEW:  # PY_TYPE_MEMORYVIEW
        return 1
    return 0


@c_abi_typed_export("PyMemoryView_FromObject", "ptr", ("ptr",))
def PyMemoryView_FromObject(obj) -> c_ptr:
    # py_memoryview_new names the wrong type or the released view itself.
    return py_memoryview_new(obj)


@c_abi_typed_export("PyMemoryView_FromBuffer", "ptr", ("ptr",))
def PyMemoryView_FromBuffer(view) -> c_ptr:
    """Copy the description. The caller keeps both the memory and its export lease."""
    if ptr_is_null(view) or ptr_is_null(load_ptr(view, 0)):
        _value_error(cstr("PyMemoryView_FromBuffer(): info->buf must not be NULL"))
        return null()
    ndim: int = load_i32(view, 36)
    if ndim < 0 or ndim > 64 or load_i64(view, 16) < 0 or load_i64(view, 24) <= 0:
        _value_error(cstr("invalid memoryview dimensions or item size"))
        return null()
    if ndim > 1 and ptr_is_null(load_ptr(view, 48)):
        _value_error(cstr("a multidimensional buffer requires a shape"))
        return null()
    # Py_buffer can be stack-local. Copy its arrays alongside the private
    # record without retaining obj or releasing the exporter's internal state.
    width: int = ndim * 8
    buffer = PyMem_Malloc(80 + 3 * width)
    if ptr_is_null(buffer):
        _runtime_error(cstr("out of memory creating memoryview"))
        return null()
    memcpy(buffer, view, 80)
    store_ptr(buffer, 8, null())
    store_ptr(buffer, 72, null())
    index: int = 0
    while index < 3:
        field: int = 48 + index * 8  # shape, strides, suboffsets
        source = load_ptr(view, field)
        if not ptr_is_null(source):
            dest = ptr_add(buffer, 80 + index * width)
            memcpy(dest, source, width)
            store_ptr(buffer, field, dest)
        index = index + 1
    return _view_of_record(buffer)


@c_abi_typed_export("PyMemoryView_FromMemory", "ptr", ("ptr", "i64", "i32"))
def PyMemoryView_FromMemory(mem, size: int, flags: int) -> c_ptr:
    if size < 0:
        _value_error(cstr("negative memoryview size"))
        return null()
    if ptr_is_null(mem) and size > 0:
        _value_error(cstr("NULL memoryview buffer"))
        return null()
    # PyBuffer_FillInfo without an exporter: the caller keeps the memory alive.
    buffer = PyMem_Malloc(80)
    if ptr_is_null(buffer):
        _runtime_error(cstr("out of memory creating memoryview"))
        return null()
    store_ptr(buffer, 0, mem)
    store_ptr(buffer, 8, null())  # obj
    store_i64(buffer, 16, size)
    store_i64(buffer, 24, 1)  # itemsize
    store_i32(buffer, 32, 0 if (flags & 0x0200) != 0 else 1)  # PyBUF_WRITE
    store_i32(buffer, 36, 1)  # ndim
    store_ptr(buffer, 40, cstr("B"))
    store_ptr(buffer, 48, ptr_add(buffer, 16))  # The shape is the length.
    store_ptr(buffer, 56, ptr_add(buffer, 24))  # The stride is the size of an item.
    store_ptr(buffer, 64, null())
    store_ptr(buffer, 72, null())
    return _view_of_record(buffer)


def _contiguous_strides(strides, shape, ndim: int, itemsize: int, fortran: int) -> None:
    """The strides of ``ndim`` dimensions without gaps, in Fortran or in C order."""
    step: int = itemsize
    done: int = 0
    while done < ndim:
        axis: int = done if fortran != 0 else ndim - 1 - done
        store_i64(strides, axis * 8, step)
        step = step * load_i64(shape, axis * 8)
        done = done + 1


@c_abi_typed_export("PyMemoryView_GetContiguous", "ptr", ("ptr", "i32", "i32"))
def PyMemoryView_GetContiguous(obj, buffertype: int, order: int) -> c_ptr:
    """memoryobject.c: a view of ``obj`` itself when that is contiguous, else a
    read-only view of a copy in the order asked for."""
    order = order & 0xFF  # A C char.
    view = PyMemoryView_FromObject(obj)
    if ptr_is_null(view):
        return null()
    if buffertype == 0x0200 and load_i32(view, PYMEMORYVIEWOBJECT_READONLY_OFFSET) != 0:  # PyBUF_WRITE
        py_raise_owned(py_exc_new(62, cstr("underlying buffer is not writable")))  # PY_EXC_BUFFERERROR
        py_decref(view)
        return null()
    contiguous: int = 0
    if order != 70:  # 'F'
        contiguous = py_memoryview_is_contiguous(view)
    if contiguous == 0 and order != 67:  # 'C'
        contiguous = py_memoryview_is_fortran_contiguous(view)
    if contiguous != 0:
        return view
    if buffertype == 0x0200:
        py_raise_owned(py_exc_new(62, cstr("writable contiguous buffer requested for a non-contiguous object.")))
        py_decref(view)
        return null()
    fortran: int = 1 if order == 70 else 0
    copied = py_memoryview_tobytes_in_order(view, fortran)
    result = null()
    if not ptr_is_null(copied):
        ndim: int = load_i32(view, PYMEMORYVIEWOBJECT_NDIM_OFFSET)
        itemsize: int = load_i64(view, PYMEMORYVIEWOBJECT_ITEMSIZE_OFFSET)
        shape = ptr_add(view, PYMEMORYVIEWOBJECT_DIMS_OFFSET)
        strides = stack_alloc(512)  # 64 dimensions
        _contiguous_strides(strides, shape, ndim, itemsize, fortran)
        result = pcc_memoryview_over_strided_items(
            copied, py_bytes_data_ptr(copied), py_memoryview_format(view), itemsize, 1, ndim, shape, strides,
            load_i64(view, PYMEMORYVIEWOBJECT_NBYTES_OFFSET))
        py_decref(copied)
    py_decref(view)
    return result


def _buffer_has_strides(view, fortran: int) -> int:
    """Whether a Py_buffer's strides are those of one run of memory in the given order."""
    strides = load_ptr(view, 56)
    shape = load_ptr(view, 48)
    ndim: int = load_i32(view, 36)
    if ptr_is_null(strides):
        # C order by definition; Fortran order too when one dimension at most has several items.
        if fortran == 0 or ndim <= 1:
            return 1
        several: int = 0
        axis: int = 0
        while axis < ndim:
            if load_i64(shape, axis * 8) > 1:
                several = several + 1
            axis = axis + 1
        return 1 if several <= 1 else 0
    step: int = load_i64(view, 24)
    done: int = 0
    while done < ndim:
        axis = done if fortran != 0 else ndim - 1 - done
        items: int = load_i64(shape, axis * 8)
        if items > 1 and load_i64(strides, axis * 8) != step:
            return 0
        step = step * items
        done = done + 1
    return 1


@c_abi_typed_export("PyBuffer_IsContiguous", "i32", ("ptr", "i32"))
def PyBuffer_IsContiguous(view, order: int) -> int:
    order = order & 0xFF  # A C char.
    if not ptr_is_null(load_ptr(view, 64)):  # suboffsets
        return 0
    if load_i64(view, 16) == 0:
        return 1 if order == 67 or order == 70 or order == 65 else 0
    if (order == 67 or order == 65) and _buffer_has_strides(view, 0) != 0:
        return 1
    if (order == 70 or order == 65) and _buffer_has_strides(view, 1) != 0:
        return 1
    return 0


# --- pcc_PyMemoryView_GET_BASE ---------------------------------------


@c_abi_typed_export("pcc_memoryview_free_owned_buffer", "void", ("ptr",))
def pcc_memoryview_free_owned_buffer(buffer_view) -> None:
    # Only the memoryview-owned cache uses this record. PyObject_GetBuffer
    # has a different internal layout and must still use PyBuffer_Release.
    if ptr_is_null(buffer_view):
        return
    store_ptr(buffer_view, _OWNED_BUFFER_INTERNAL, null())
    PyMem_Free(buffer_view)


def _refresh_record(obj) -> None:
    """Write a view's record again, with the format and the object that
    memoryview.format and .obj give. The collector's projection of a view knows
    neither a long format nor a managed buffer."""
    pcc_gc_memoryview_refresh_owned_buffer(obj)
    bits: int = atomic_load_i64(obj, 24, "acquire")
    base = pcc_gc_load_ptr(obj, ptr_add(obj, 16))  # view->base
    if bits == 0 or ptr_is_null(base):
        return
    store_ptr(int_to_ptr(bits), 40, py_memoryview_format(obj))
    exporter = pcc_capi_managed_buffer_exporter(base)
    if (not is_tagged_int(base) and load_i32(base, 8) == PY_TYPE_MANAGED_BUFFER) or not ptr_is_null(exporter):
        store_ptr(int_to_ptr(bits), 8, exporter)


def _memoryview_owned_buffer(obj) -> c_ptr:
    if ptr_is_null(load_ptr(obj, PYMEMORYVIEWOBJECT_START_OFFSET)):
        _value_error(cstr("operation forbidden on released memoryview object"))
        return null()
    bits: int = atomic_load_i64(
        obj, 24, "acquire"
    )
    if bits != 0:
        _refresh_record(obj)
        return int_to_ptr(bits)

    base = pcc_gc_load_ptr(
        obj, ptr_add(obj, 16)
    )
    if ptr_is_null(base):
        _value_error(cstr("operation forbidden on released memoryview object"))
        return null()
    candidate = PyMem_Malloc(_OWNED_BUFFER_BYTES)
    if ptr_is_null(candidate):
        _runtime_error(cstr("out of memory creating memoryview buffer"))
        return null()
    # Validation can fail before the initializer writes any public field.
    store_ptr(candidate, _OWNED_BUFFER_INTERNAL, null())
    if pcc_gc_memoryview_initialize_owned_buffer(obj, candidate) == 0:
        pcc_memoryview_free_owned_buffer(candidate)
        _type_error(cstr("memoryview base does not support buffer protocol"))
        return null()

    candidate_bits: int = ptr_to_int(candidate)
    installed: int = atomic_cas_i64(
        obj,
        24,
        0,
        candidate_bits,
        "acq_rel",
        "acquire",
    )
    if installed != 0:
        pcc_memoryview_free_owned_buffer(candidate)
        _refresh_record(obj)
        return int_to_ptr(installed)
    _refresh_record(obj)
    return candidate


@c_abi_typed_export("pcc_PyMemoryView_GET_BASE", "ptr", ("ptr",))
def pcc_PyMemoryView_GET_BASE(obj) -> c_ptr:
    if PyMemoryView_Check(obj) == 0:
        _type_error(cstr("expected memoryview"))
        return null()
    if ptr_is_null(load_ptr(obj, PYMEMORYVIEWOBJECT_START_OFFSET)):
        return null()
    _refresh_record(obj)
    base = pcc_gc_load_ptr(obj, ptr_add(obj, 16))  # view->base
    if ptr_is_null(base):
        return base
    exporter = pcc_capi_managed_buffer_exporter(base)
    if not is_tagged_int(base) and load_i32(base, 8) == PY_TYPE_MANAGED_BUFFER:
        return exporter
    if not ptr_is_null(exporter):
        return exporter
    return base


# --- pcc_PyMemoryView_GET_BUFFER -------------------------------------


@c_abi_typed_export("pcc_PyMemoryView_GET_BUFFER", "ptr", ("ptr",))
def pcc_PyMemoryView_GET_BUFFER(obj) -> c_ptr:
    if PyMemoryView_Check(obj) == 0:
        _type_error(cstr("expected memoryview"))
        return null()
    return _memoryview_owned_buffer(obj)
