"""Small no-libpython C-API core symbols owned by pcc-Python."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_FINALIZED,
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_IMMORTAL,
    PY_FLAG_WEAK_REFERENCED,
    PY_TYPE_CPY_HANDLE,
    PY_TYPE_INT,
    PYOBJECTHEADER_FLAGS_OFFSET,
)

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i64,
    cstr,
    define_global_ptr_null,
    frame_address,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_ptr,
    null,
    ptr_is_null,
    ptr_eq,
    ptr_to_int,
)


pcc_gc_pointer_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_refcount_forget = extern("pcc_refcount_forget", (c_ptr,), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
PyModule_GetDict = extern("PyModule_GetDict", (c_ptr,), c_ptr)
pcc_thread_blocking_enter = extern(
    "pcc_thread_blocking_enter", (c_ptr,), c_int64
)
pcc_thread_blocking_leave = extern(
    "pcc_thread_blocking_leave", (c_int64,), c_void
)
pcc_capi_critical_sections_suspend = extern("pcc_capi_critical_sections_suspend", (), c_void)
pcc_capi_critical_sections_resume = extern("pcc_capi_critical_sections_resume", (), c_void)


define_global_ptr_null("pcc_capi_builtins")
# PyDateTime_IMPORT fills it for every extension of the program.
define_global_ptr_null("PyDateTimeAPI")


@c_abi_typed_export("pcc_py_type_of", "i64", ("ptr",))
def pcc_py_type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT  # PY_TYPE_INT
    return load_i32(obj, 8)


@c_abi_typed_export("PyEval_GetBuiltins", "ptr", ())
def PyEval_GetBuiltins():
    """The builtins module's dictionary, a borrowed reference: the module
    cache keeps the module as long as the process runs."""
    module = py_linked_module_import(cstr("builtins"))
    if not ptr_is_null(module):
        namespace = PyModule_GetDict(module)
        py_decref(module)
        return namespace
    if py_err_occurred() != 0:
        return null()
    # A program that contains no builtins module: every program built with an
    # extension that asks for it does.
    builtins = global_load_ptr("pcc_capi_builtins")
    if ptr_is_null(builtins):
        builtins = py_dict_new()
        if ptr_is_null(builtins):
            return null()
        global_store_ptr("pcc_capi_builtins", builtins)
    return builtins


@c_abi_typed_export("pcc_capi_publish_static_header", "void", ("ptr",))
def pcc_capi_publish_static_header(obj) -> None:
    """Publish an initialized C object before handing it to the runtime.

    Only C API entry points with a valid PyObject may inspect this header.
    A raw address reaching the collector must still pass its exact pointer
    lookup. Extension code and static storage live as long as the process.
    Concurrent first users can insert the same key. Publish the internal
    count only after the index has accepted that exact address.
    """
    if ptr_is_null(obj) or is_tagged_int(obj):
        return
    if (load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return
    if atomic_load_i64(obj, 0, "acquire") != ptr_to_int(obj):
        return
    if pcc_gc_pointer_register(obj) < 0:
        pcc_platform_abort()
        return
    atomic_store_i64(obj, 0, 1, "release")


@c_abi_typed_export("Py_INCREF", "void", ("ptr",))
def Py_INCREF(obj) -> None:
    pcc_capi_publish_static_header(obj)
    py_incref(obj)


@c_abi_typed_export("Py_DECREF", "void", ("ptr",))
def Py_DECREF(obj) -> None:
    pcc_capi_publish_static_header(obj)
    py_decref(obj)


@c_abi_typed_export("pcc_capi_refcnt", "i64", ("ptr",))
def pcc_capi_refcnt(obj) -> int:
    if ptr_is_null(obj):
        return 0
    # A tagged int has no count, and an immortal object's count word does
    # not move on INCREF (None and literals keep 1 there). Neither may read
    # as uniquely owned, which lets C code mutate an object in place, so
    # both report CPython's immortal count: _Py_IMMORTAL_INITIAL_REFCNT on
    # 64-bit, 3 << 30. It is no layout value, so py_abi_constants, which is
    # generated from the runtime headers, does not carry it.
    if is_tagged_int(obj):
        return 3221225472
    if (load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return 3221225472
    return atomic_load_i64(obj, 0, "acquire")


@c_abi_typed_export("pcc_capi_set_refcnt", "void", ("ptr", "i64"))
def pcc_capi_set_refcnt(obj, refcnt: int) -> None:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return
    # The image-owned empty tuple is shared and immortal. Py_SET_REFCNT
    # must not change its ownership or make the uniqueness query succeed.
    if ptr_eq(obj, global_addr("pcc_empty_tuple_storage")) != 0:
        return
    # CPython ignores Py_SET_REFCNT on any immortal object too.
    if (load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
        return
    pcc_refcount_forget(obj)
    atomic_store_i64(obj, 0, refcnt, "release")


@c_abi_typed_export("_Py_NewReference", "void", ("ptr",))
def _Py_NewReference(obj) -> None:
    # An extension is taking its own storage off a free list. Preserve its
    # allocation flags, type and size across the new lifetime.
    atomic_rmw_i32("and", obj, PYOBJECTHEADER_FLAGS_OFFSET,
                   ~(PY_FLAG_GC_DEALLOCATING | PY_FLAG_FINALIZED | PY_FLAG_WEAK_REFERENCED), "acq_rel")
    pcc_capi_set_refcnt(obj, 1)


@c_abi_typed_export("PyTraceMalloc_Track", "i32", ("i32", "i64", "i64"))
def PyTraceMalloc_Track(domain: int, ptr: int, size: int) -> int:
    return 0


@c_abi_typed_export("PyTraceMalloc_Untrack", "i32", ("i32", "i64"))
def PyTraceMalloc_Untrack(domain: int, ptr: int) -> int:
    return 0


@c_abi_typed_export("PyEval_SaveThread", "ptr", ())
def PyEval_SaveThread():
    """Py_BEGIN_ALLOW_THREADS: detach around a blocking call.

    The thread enters the blocking state from its caller's frame, which
    stays live until PyEval_RestoreThread, so a stop of the world does not
    wait for a poll the thread cannot make while it blocks. The caller
    touches no object until it restores. The returned token goes back to
    PyEval_RestoreThread."""
    pcc_capi_critical_sections_suspend()
    entered: int = pcc_thread_blocking_enter(load_ptr(frame_address(), 0))
    return int_to_ptr(entered + 1)


@c_abi_typed_export("PyEval_RestoreThread", "void", ("ptr",))
def PyEval_RestoreThread(ts) -> None:
    """Py_END_ALLOW_THREADS: wait out a stopped world, then run again."""
    if ptr_is_null(ts) != 0:
        return
    pcc_thread_blocking_leave(ptr_to_int(ts) - 1)
    pcc_capi_critical_sections_resume()


@c_abi_typed_export("Py_IsInitialized", "i32", ())
def Py_IsInitialized() -> int:
    return 1


@c_abi_typed_export(
    "PyUnstable_Object_IsUniqueReferencedTemporary", "i32", ("ptr",)
)
def PyUnstable_Object_IsUniqueReferencedTemporary(op) -> int:
    return 0


@c_abi_typed_export("PyUnstable_Object_IsUniquelyReferenced", "i32", ("ptr",))
def PyUnstable_Object_IsUniquelyReferenced(obj) -> int:
    if pcc_capi_refcnt(obj) == 1:
        return 1
    return 0
