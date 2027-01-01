"""pcc-Python owners for the no-libpython C-API object basics.

Replaces the simple PyObject_* block of the removed py_capi_shim.c: type, truth, str,
repr, bytes, format, hash, size, item access, iteration, rich comparison,
isinstance, weakref invalidation, GC-track no-ops, file-descriptor coercion,
and length hinting.  Every function delegates to the existing pcc-Python
object ABIs (py_obj_*, py_type_builtin, py_weakref_invalidate,
py_builtin_len) or to pcc-Python-owned C-API siblings
(PyLong_Check/AsLong, PyObject_Free).

Not yet moved (kept C-side, each a later bounded slice):
  PyObject_GetAttr/SetAttr/HasAttr (needs the retained
    pcc_capi_builtin_object_getattr list.sort method bridge),
  PyObject_IsSubclass / PyType_IsSubtype (cext type-object machinery),
  PyObject_CheckBuffer / PyObject_GetBuffer (buffer-slice),
  PyObject_Print (FILE* stdio wiring),
  PyObject_GetBuffer / vectorcall / call machinery,
  PyObject_GenericGetAttr / GenericSetAttr / GenericGetDict,
  PyObject_Call* family.

Public object type tags come from the generated ``py_abi_constants`` module.
Private exception codes remain owned by this C-API contract:
  PY_EXC_TYPEERROR=3 KEYERROR=4 VALUEERROR=2 OSError=14
  Py_LT=0 LE=1 EQ=2 NE=3 GT=4 GE=5
"""

__pcc_runtime_port__ = True

from pcc.extern import (
    c_abi_typed_export,
    c_int32,
    c_int64,
    c_long,
    c_ptr,
    c_void,
    extern,
)
from pcc.unsafe import (
    atomic_rmw_i32,
    cstr,
    define_global_i32,
    global_addr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_ptr,
)

pcc_extension_call_i64_ptr1 = extern("pcc_extension_call_i64_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_void_ptr1 = extern("pcc_extension_call_void_ptr1", (c_ptr, c_ptr), c_void)

pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_dir_slots = extern("py_obj_dir_slots", (c_ptr, c_ptr), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_obj_ascii = extern("py_obj_ascii", (c_ptr,), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_obj_format = extern("py_obj_format", (c_ptr, c_ptr), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_builtin_len = extern("py_builtin_len", (c_ptr,), c_int64)
py_obj_length_hint = extern("py_obj_length_hint", (c_ptr, c_int64), c_int64)
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_obj_setitem = extern("py_obj_setitem", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_delitem = extern("py_obj_delitem", (c_ptr, c_ptr), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_richcompare = extern("py_obj_richcompare", (c_ptr, c_ptr, c_int64), c_ptr)
py_obj_isinstance = extern("py_obj_isinstance", (c_ptr, c_ptr), c_int64)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
PyLong_Check = extern("PyLong_Check", (c_ptr,), c_int32)
PyLong_AsLong = extern("PyLong_AsLong", (c_ptr,), c_long)
PyObject_Free = extern("PyObject_Free", (c_ptr,), c_void)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


@c_abi_typed_export("PyObject_Type", "ptr", ("ptr",))
def PyObject_Type(obj):
    if ptr_is_null(obj):
        _type_error(cstr("NULL object"))
        return null()
    # C code reads the result as a PyTypeObject (tp_name, tp_flags), so it
    # gets the type object Py_TYPE gives, as a new reference.
    found = pcc_capi_type(obj)
    if not ptr_is_null(found):
        py_incref(found)
        return found
    return py_type_builtin(obj)


@c_abi_typed_export("PyObject_IsTrue", "i32", ("ptr",))
def PyObject_IsTrue(obj) -> int:
    truth: int = py_obj_truthy(pcc_capi_type_to_value(obj))
    if py_err_occurred() != 0:
        return -1
    if truth != 0:
        return 1
    return 0


@c_abi_typed_export("PyObject_Not", "i32", ("ptr",))
def PyObject_Not(obj) -> int:
    truth: int = PyObject_IsTrue(obj)
    if truth < 0:
        return -1
    if truth != 0:
        return 0
    return 1


@c_abi_typed_export("PyObject_Str", "ptr", ("ptr",))
def PyObject_Str(obj):
    out = py_obj_str(pcc_capi_type_to_value(obj))
    if ptr_is_null(out) and py_err_occurred() == 0:
        _type_error(cstr("object cannot be converted to str"))
    return out


@c_abi_typed_export("PyObject_Repr", "ptr", ("ptr",))
def PyObject_Repr(obj):
    out = py_obj_repr(pcc_capi_type_to_value(obj))
    if ptr_is_null(out) and py_err_occurred() == 0:
        _type_error(cstr("object cannot be converted to repr"))
    return out


define_global_i32("pcc_capi_dir_frame_map", 2)


@c_abi_typed_export("PyObject_Dir", "ptr", ("ptr",))
def PyObject_Dir(obj) -> c_ptr:
    if ptr_is_null(obj):
        # The names of the caller's frame: only compiled code knows them.
        py_raise_owned(py_exc_new(11, cstr("PyObject_Dir(NULL) is not supported: a compiled frame has no name table")))
        return null()
    slots = stack_alloc(16)
    store_ptr(slots, 0, null())
    store_ptr(slots, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_capi_dir_frame_map"), slots)
    pcc_gc_store_root(slots, pcc_capi_type_to_value(obj))
    py_obj_dir_slots(slots, ptr_add(slots, 8))
    if py_err_occurred() != 0:
        pcc_gc_store_root(ptr_add(slots, 8), null())
    pcc_gc_store_root(slots, null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(ptr_add(slots, 8))


@c_abi_typed_export("PyObject_ASCII", "ptr", ("ptr",))
def PyObject_ASCII(obj):
    return py_obj_ascii(pcc_capi_type_to_value(obj))


@c_abi_typed_export("PyObject_Bytes", "ptr", ("ptr",))
def PyObject_Bytes(obj):
    out = py_bytes_from_obj(obj)
    if ptr_is_null(out) and py_err_occurred() == 0:
        _type_error(cstr("object cannot be converted to bytes"))
    return out


@c_abi_typed_export("PyObject_Format", "ptr", ("ptr", "ptr"))
def PyObject_Format(obj, format_spec):
    out = py_obj_format(pcc_capi_type_to_value(obj), format_spec)
    if ptr_is_null(out) and py_err_occurred() == 0:
        py_raise_owned(py_exc_new(2, cstr("object cannot be formatted")))  # ValueError
    return out


@c_abi_typed_export("PyObject_Hash", "i64", ("ptr",))
def PyObject_Hash(obj) -> int:
    if ptr_is_null(obj):
        _type_error(cstr("NULL object"))
        return -1
    value: int = py_obj_hash(pcc_capi_type_to_value(obj))
    if value != -1 and py_err_occurred() != 0:
        return -1  # What a class of the program raised.
    return value


def _append_cstr_bounded(out, at: int, text, limit: int) -> int:
    count: int = 0
    while count < limit and load_i8(text, count) != 0:
        store_i8(out, at + count, load_i8(text, count))
        count = count + 1
    return at + count


@c_abi_typed_export("pcc_capi_raise_type_named", "void", ("i64", "ptr", "ptr", "ptr"))
def pcc_capi_raise_type_named(exc_code: int, prefix, obj, suffix) -> None:
    """Raise ``prefix + Py_TYPE(obj)->tp_name[:200] + suffix`` (CPython's
    ``%.200s`` of tp_name); prefix and suffix stay under 64 bytes each."""
    name_obj = null()
    name = null()
    type_obj = pcc_capi_type(obj)
    if not ptr_is_null(type_obj):
        name = load_ptr(type_obj, 32)  # tp_name
    if ptr_is_null(name):
        name_obj = py_obj_type_name(obj)
        if not ptr_is_null(name_obj):
            name = py_str_utf8(name_obj)
    if ptr_is_null(name):
        name = cstr("object")
    message = stack_alloc(336)
    at: int = _append_cstr_bounded(message, 0, prefix, 64)
    at = _append_cstr_bounded(message, at, name, 200)
    at = _append_cstr_bounded(message, at, suffix, 64)
    store_i8(message, at, 0)
    if not ptr_is_null(name_obj):
        py_decref(name_obj)
    py_raise_owned(py_exc_new(exc_code, message))


@c_abi_typed_export("PyObject_HashNotImplemented", "i64", ("ptr",))
def PyObject_HashNotImplemented(obj) -> int:
    pcc_capi_raise_type_named(3, cstr("unhashable type: '"), obj, cstr("'"))  # TypeError
    return -1


@c_abi_typed_export("PyObject_Size", "i64", ("ptr",))
def PyObject_Size(obj) -> int:
    if ptr_is_null(obj):
        _type_error(cstr("NULL object"))
        return -1
    return py_builtin_len(pcc_capi_type_to_value(obj))


@c_abi_typed_export("PyObject_Length", "i64", ("ptr",))
def PyObject_Length(obj) -> int:
    return PyObject_Size(obj)


@c_abi_typed_export("PyObject_GetItem", "ptr", ("ptr", "ptr"))
def PyObject_GetItem(obj, key):
    if ptr_is_null(obj) or ptr_is_null(key):
        _type_error(cstr("invalid PyObject_GetItem call"))
        return null()
    out = py_obj_subscript(pcc_capi_type_to_value(obj), pcc_capi_type_to_value(key))
    return pcc_capi_class_to_type_new(out)


@c_abi_typed_export("PyObject_SetItem", "i32", ("ptr", "ptr", "ptr"))
def PyObject_SetItem(obj, key, value) -> int:
    if ptr_is_null(obj) or ptr_is_null(key) or ptr_is_null(value):
        _type_error(cstr("invalid PyObject_SetItem call"))
        return -1
    rc: int = py_obj_setitem(obj, pcc_capi_type_to_value(key), pcc_capi_type_to_value(value))
    if rc != 0 and py_err_occurred() == 0:
        _type_error(cstr("object does not support item assignment"))
    if rc == 0:
        return 0
    return -1


@c_abi_typed_export("PyObject_DelItem", "i32", ("ptr", "ptr"))
def PyObject_DelItem(obj, key) -> int:
    if ptr_is_null(obj) or ptr_is_null(key):
        _type_error(cstr("invalid PyObject_DelItem call"))
        return -1
    rc: int = py_obj_delitem(obj, pcc_capi_type_to_value(key))
    if rc != 0 and py_err_occurred() == 0:
        _type_error(cstr("object does not support item deletion"))
    if rc == 0:
        return 0
    return -1


@c_abi_typed_export("PyObject_GetIter", "ptr", ("ptr",))
def PyObject_GetIter(obj):
    if ptr_is_null(obj):
        _type_error(cstr("NULL object is not iterable"))
        return null()
    return py_obj_iter(pcc_capi_type_to_value(obj))


@c_abi_typed_export("PyObject_SelfIter", "ptr", ("ptr",))
def PyObject_SelfIter(obj):
    if ptr_is_null(obj):
        _type_error(cstr("NULL object has no self iterator"))
        return null()
    py_incref(obj)
    return obj


@c_abi_typed_export("PyObject_RichCompare", "ptr", ("ptr", "ptr", "i32"))
def PyObject_RichCompare(left, right, opid: int):
    """``left <op> right`` as the comparison methods answered it: an array
    for elementwise operands, not its truth."""
    if ptr_is_null(left) or ptr_is_null(right):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(64, cstr("null argument to internal routine")))  # SystemError
        return null()
    if opid < 0 or opid > 5:
        py_raise_owned(py_exc_new(2, cstr("invalid rich-compare operation")))  # ValueError
        return null()
    result = py_obj_richcompare(pcc_capi_type_to_value(left), pcc_capi_type_to_value(right), opid)
    if ptr_is_null(result):
        return null()
    return pcc_capi_class_to_type_new(result)


@c_abi_typed_export("PyObject_RichCompareBool", "i32", ("ptr", "ptr", "i32"))
def PyObject_RichCompareBool(left, right, opid: int) -> int:
    """The truth of the comparison; an object equals itself."""
    if ptr_eq(left, right) and not ptr_is_null(left):
        if opid == 2:  # Py_EQ
            return 1
        if opid == 3:  # Py_NE
            return 0
    result = PyObject_RichCompare(left, right, opid)
    if ptr_is_null(result):
        return -1
    truth: int = PyObject_IsTrue(result)
    py_decref(result)
    return truth


@c_abi_typed_export("PyObject_IsInstance", "i32", ("ptr", "ptr"))
def PyObject_IsInstance(obj, cls) -> int:
    if ptr_is_null(obj) or ptr_is_null(cls):
        _type_error(cstr("invalid PyObject_IsInstance call"))
        return -1
    result: int = py_obj_isinstance(pcc_capi_type_to_value(obj), pcc_capi_type_to_value(cls))
    if result < 0:
        return -1
    if result != 0:
        return 1
    return 0


@c_abi_typed_export("PyObject_ClearWeakRefs", "void", ("ptr",))
def PyObject_ClearWeakRefs(obj) -> None:
    if not ptr_is_null(obj):
        py_weakref_invalidate(obj)


py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_type_is_gc = extern("pcc_capi_type_is_gc", (c_ptr,), c_int64)


def _cext_object(op) -> int:
    if ptr_is_null(op) or is_tagged_int(op):
        return 0
    return pcc_capi_is_cext_type_tag(load_i32(op, 8))


@c_abi_typed_export("PyObject_GC_IsTracked", "i32", ("ptr",))
def PyObject_GC_IsTracked(op) -> int:
    if ptr_is_null(op) or is_tagged_int(op):
        return 0
    return 1 if (load_i32(op, 12) & 2) != 0 else 0  # PY_FLAG_GC_TRACKED


@c_abi_typed_export("PyObject_GC_Track", "void", ("ptr",))
def PyObject_GC_Track(op) -> None:
    """Track an extension object of a GC type, so the cycle collector finds
    cycles through it (PyObject_GC_New leaves it untracked). pcc's own
    objects track themselves; the call leaves them alone."""
    if _cext_object(op) == 0:
        return
    if PyObject_GC_IsTracked(op) != 0:
        return
    if pcc_capi_type_is_gc(load_ptr(op, 16)) == 0:  # ob_type
        return
    py_gc_track(op)


@c_abi_typed_export("PyObject_GC_UnTrack", "void", ("ptr",))
def PyObject_GC_UnTrack(op) -> None:
    """Stop tracking an extension object (its tp_dealloc does this first).
    Untracking an untracked object does nothing, as in CPython."""
    if _cext_object(op) == 0:
        return
    if PyObject_GC_IsTracked(op) == 0:
        return
    py_gc_untrack(op)


pcc_gc_immortalize = extern("pcc_gc_immortalize", (c_ptr,), c_void)


@c_abi_typed_export("_Py_SetImmortal", "void", ("ptr",))
def _Py_SetImmortal(op) -> None:
    """Keep ``op`` for the rest of the process.

    Reference counting stops here, so the count no longer shows who holds
    the object. Untrack it first, as CPython does: the cycle collector would
    otherwise compare that count with the references it finds.
    """
    if ptr_is_null(op) or is_tagged_int(op):
        return
    if (load_i32(op, 12) & 2) != 0:  # PY_FLAG_GC_TRACKED
        py_gc_untrack(op)
    pcc_gc_immortalize(op)


py_current_exception = extern("py_current_exception", (), c_ptr)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)
pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)


def _cext_finalizer(op):
    """The extension object's tp_finalize, or NULL."""
    type_obj = load_ptr(op, 16)  # ob_type
    if ptr_is_null(type_obj):
        return null()
    return load_ptr(type_obj, 400)  # tp_finalize


def _cext_type_has_gc_flag(op) -> int:
    type_obj = load_ptr(op, 16)  # ob_type
    if ptr_is_null(type_obj):
        return 0
    if (load_i64(type_obj, 176) & 16384) == 0:  # Py_TPFLAGS_HAVE_GC
        return 0
    return 1


@c_abi_typed_export("PyObject_CallFinalizer", "void", ("ptr",))
def PyObject_CallFinalizer(op) -> None:
    """Run an extension object's tp_finalize (PEP 442). An object of a GC
    type is then marked finalized and never finalized again, as in CPython.
    pcc's own objects finalize through __del__; the call leaves them alone."""
    if _cext_object(op) == 0:
        return
    finalize = _cext_finalizer(op)
    if ptr_is_null(finalize):
        return
    gc: int = _cext_type_has_gc_flag(op)
    if gc != 0 and (load_i32(op, 12) & 4) != 0:  # PY_FLAG_FINALIZED
        return
    pcc_extension_call_void_ptr1(finalize, op)
    if gc != 0:
        atomic_rmw_i32("or", op, 12, 4, "acq_rel")


@c_abi_typed_export("PyObject_CallFinalizerFromDealloc", "i32", ("ptr",))
def PyObject_CallFinalizerFromDealloc(op) -> int:
    """tp_dealloc's call to its finalizer: the object is alive again (count
    1) while tp_finalize runs, as in CPython. -1 means the finalizer
    resurrected it: tp_dealloc returns at once, and pcc keeps the object
    (pcc_capi_dealloc_cext_object sees the count). The temporary owner
    follows __del__'s (py_dunder _finalizer_owner_enter/leave): the dying
    bit is off while the finalizer runs and comes back only if the object
    dies. A resurrected object of a GC type is tracked again, since pcc
    untracks an extension object before its tp_dealloc runs and CPython
    leaves it tracked."""
    if _cext_object(op) == 0:
        return 0
    if load_i64(op, 0) != 0:  # only a dying object
        return 0
    dying: int = load_i32(op, 12) & 524288  # PY_FLAG_GC_DEALLOCATING
    pcc_py_gc_minor_graph_lock()
    pcc_refcount_incref(op)
    atomic_rmw_i32("and", op, 12, ~524288, "acq_rel")
    pcc_py_gc_minor_graph_unlock()
    PyObject_CallFinalizer(op)
    # Not Py_DECREF: reaching zero must not free the object a second time.
    pcc_py_gc_minor_graph_lock()
    remaining: int = pcc_refcount_decref(op)
    if dying != 0 and remaining == 0:
        atomic_rmw_i32("or", op, 12, 524288, "acq_rel")
    pcc_py_gc_minor_graph_unlock()
    if remaining == 0:
        return 0
    if (load_i32(op, 12) & 2) == 0 and pcc_capi_type_is_gc(load_ptr(op, 16)) != 0:
        py_gc_track(op)
    return -1


@c_abi_typed_export("PyObject_GC_IsFinalized", "i32", ("ptr",))
def PyObject_GC_IsFinalized(op) -> int:
    if ptr_is_null(op) or is_tagged_int(op):
        return 0
    if (load_i32(op, 12) & 4) != 0:  # PY_FLAG_FINALIZED
        return 1
    return 0


@c_abi_typed_export("pcc_capi_cext_finalize_pending", "i64", ("ptr",))
def pcc_capi_cext_finalize_pending(op) -> int:
    """1 when op is an extension object whose tp_finalize has not run: the
    collector then resumes the world to run it, as for __del__."""
    if _cext_object(op) == 0:
        return 0
    if ptr_is_null(_cext_finalizer(op)):
        return 0
    if (load_i32(op, 12) & 4) != 0:  # PY_FLAG_FINALIZED
        return 0
    return 1


@c_abi_typed_export("pcc_capi_finalize_cext_object", "i64", ("ptr",))
def pcc_capi_finalize_cext_object(op) -> int:
    """The collector's tp_finalize call for an unreachable extension object
    (CPython's finalize_garbage): marked finalized first, so its tp_dealloc
    and any later collection do not run it again. The collector's hold keeps
    the object alive, and a resurrection shows when reachability is
    recomputed. As for __del__, the caller's exception is set aside and one
    the finalizer leaves behind is dropped."""
    if pcc_capi_cext_finalize_pending(op) == 0:
        return 0
    atomic_rmw_i32("or", op, 12, 4, "acq_rel")  # PY_FLAG_FINALIZED
    saved = py_current_exception()
    if not ptr_is_null(saved):
        py_incref(saved)
        py_tls_exc_set(null())
    pcc_extension_call_void_ptr1(_cext_finalizer(op), op)
    py_clear_exception()
    if not ptr_is_null(saved):
        py_tls_exc_set(saved)
        py_decref(saved)
    return 1


@c_abi_typed_export("pcc_capi_cext_clear_pending", "i64", ("ptr",))
def pcc_capi_cext_clear_pending(op) -> int:
    if _cext_object(op) == 0:
        return 0
    type_obj = load_ptr(op, 16)
    if ptr_is_null(type_obj):
        return 0
    return 0 if ptr_is_null(load_ptr(type_obj, 200)) else 1


@c_abi_typed_export("pcc_capi_clear_cext_object", "i64", ("ptr",))
def pcc_capi_clear_cext_object(op) -> int:
    """Call tp_clear with a real collector hold and no GC leases.

    The caller revalidates the current graph after this arbitrary callback.
    A missing or incomplete clear is not permission to free an object.
    """
    if pcc_capi_cext_clear_pending(op) == 0:
        return 0
    type_obj = load_ptr(op, 16)
    clear = load_ptr(type_obj, 200)
    if ptr_is_null(clear):
        return 0
    saved = py_current_exception()
    if not ptr_is_null(saved):
        py_incref(saved)
        py_tls_exc_set(null())
    pcc_extension_call_i64_ptr1(clear, op)
    py_clear_exception()
    if not ptr_is_null(saved):
        py_tls_exc_set(saved)
        py_decref(saved)
    return 1


@c_abi_typed_export("PyObject_GC_Del", "void", ("ptr",))
def PyObject_GC_Del(op) -> None:
    PyObject_Free(op)


@c_abi_typed_export("PyObject_AsFileDescriptor", "i32", ("ptr",))
def PyObject_AsFileDescriptor(o) -> int:
    if not ptr_is_null(o) and PyLong_Check(o) != 0:
        return PyLong_AsLong(o)
    _type_error(cstr("argument must be an int file descriptor"))
    return -1


@c_abi_typed_export("PyObject_LengthHint", "i64", ("ptr", "i64"))
def PyObject_LengthHint(obj, default_value: int) -> int:
    if default_value < 0:
        py_raise_owned(py_exc_new(2, cstr("default length hint must be non-negative")))
        return -1
    if ptr_is_null(obj):
        _type_error(cstr("NULL object"))
        return -1
    source_slot = stack_alloc(8)
    store_ptr(source_slot, 0, pcc_capi_type_to_value(obj))  # The caller has a reference.
    return py_obj_length_hint(source_slot, default_value)
