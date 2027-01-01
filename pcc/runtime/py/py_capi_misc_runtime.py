"""pcc-Python owners for small no-libpython C-API misc symbols.

Replaces the scattered trivial blocks of the removed py_capi_shim.c: the exception
__cause__/__context__/__traceback__ setters, the single-interpreter state
pointers, the dict-proxy no-op view, and the buffer release helper.

Owned surface (stable C ABI names):

  PyException_SetCause, PyException_SetContext, PyException_GetTraceback,
  PyException_SetTraceback,
  PyInterpreterState_Main, PyInterpreterState_Get, PyInterpreterState_GetID,
  PyInterpreterState_GetDict, PyThreadState_Get, PyThreadState_GetUnchecked,
  PyGILState_GetThisThreadState, PyThreadState_GetFrame,
  PyFrame_GetBack, PyFrame_GetCode, PyCode_GetVarnames, PyEval_GetFrameGlobals,
  PyEval_GetFrameLocals, PyEval_GetFrameBuiltins, PyDictProxy_New, PyBuffer_Release,
  Py_CompileString, PyEval_EvalCode, PySys_GetObject

Constants (inlined per the pcc-Python runtime-module contract):
  PY_EXC_TYPEERROR = 3
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_TYPE_STR, PY_TYPE_BYTEARRAY, PY_TYPE_MEMORYVIEW, PYBYTEARRAYOBJECT_EXPORTS_OFFSET,
    PYMEMORYVIEWOBJECT_EXPORTS_OFFSET,
)

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    abi_constant,
    atomic_rmw_i64,
    call_i32_ptr1,
    call_i64_ptr_i64_i64_ptr,
    cstr,
    darwin_libsystem_symbol,
    define_global_i32,
    define_global_i8,
    define_global_ptr_null,
    define_thread_local_ptr_null,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_i8,
    store_ptr,
)

pcc_extension_call_void_ptr2 = extern("pcc_extension_call_void_ptr2", (c_ptr, c_ptr, c_ptr), c_void)

py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_exc_set_cause = extern("py_exc_set_cause", (c_ptr, c_ptr), c_void)
py_exc_set_context = extern("py_exc_set_context", (c_ptr, c_ptr), c_void)
py_exc_state_setattr = extern("py_exc_state_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_exc_state_attr = extern("py_exc_state_attr", (c_ptr, c_ptr), c_ptr)
py_exc_traceback_object = extern("py_exc_traceback_object", (c_ptr,), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
PyType_GetSlot = extern("PyType_GetSlot", (c_ptr, c_int32), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
free_c = extern("free", (c_ptr,), c_void)
py_frame_top = extern("py_frame_top", (), c_ptr)
py_sys_getframe = extern("py_sys_getframe", (c_int64,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
# Moves one owned reference into the thread's exception slot; the old value of
# the slot keeps its reference, so storing NULL hands it to the caller.
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
py_bytearray_payload_lock = extern("py_bytearray_payload_lock", (c_ptr,), c_void)
py_bytearray_payload_unlock = extern("py_bytearray_payload_unlock", (c_ptr,), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)

# One interpreter owns a shared dictionary. Each native thread owns a
# distinct PyThreadState whose first word points at that interpreter.
define_global_i8("pcc_capi_main_interp", 0)
define_thread_local_ptr_null("pcc_capi_tstate_interp")
define_global_ptr_null("pcc_capi_interpreter_dict")
py_dict_new = extern("py_dict_new", (), c_ptr)
pcc_thread_registered = extern("pcc_thread_registered", (), c_int64)
pcc_thread_is_running = extern("pcc_thread_is_running", (), c_int64)
py_signal_on_main_thread = extern("py_signal_on_main_thread", (), c_int64)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


@c_abi_typed_export("PyException_SetCause", "void", ("ptr", "ptr"))
def PyException_SetCause(self_obj, cause) -> None:
    py_exc_set_cause(self_obj, cause)


@c_abi_typed_export("PyException_SetContext", "void", ("ptr", "ptr"))
def PyException_SetContext(self_obj, context) -> None:
    py_exc_set_context(self_obj, context)


def _linked_exception(self_obj, name) -> c_ptr:
    """A NEW reference to a linked exception, NULL for the Python value None."""
    linked = py_exc_state_attr(self_obj, name)
    if ptr_eq(linked, global_load_ptr("py_None")):
        py_decref(linked)
        return null()
    return linked


@c_abi_typed_export("PyException_GetCause", "ptr", ("ptr",))
def PyException_GetCause(self_obj) -> c_ptr:
    return _linked_exception(self_obj, cstr("__cause__"))


@c_abi_typed_export("PyException_GetContext", "ptr", ("ptr",))
def PyException_GetContext(self_obj) -> c_ptr:
    return _linked_exception(self_obj, cstr("__context__"))


@c_abi_typed_export("PyException_GetArgs", "ptr", ("ptr",))
def PyException_GetArgs(self_obj) -> c_ptr:
    # As CPython reads the field, an ``args`` of a subclass is not consulted.
    return py_exc_state_attr(self_obj, cstr("args"))


@c_abi_typed_export("PyException_SetArgs", "void", ("ptr", "ptr"))
def PyException_SetArgs(self_obj, args) -> None:
    py_exc_state_setattr(self_obj, cstr("args"), args)


@c_abi_typed_export("PyException_GetTraceback", "ptr", ("ptr",))
def PyException_GetTraceback(self_obj) -> c_ptr:
    """Return a new reference, or NULL for the Python value None."""
    tb = py_exc_traceback_object(self_obj)
    if ptr_eq(tb, global_load_ptr("py_None")):
        py_decref(tb)
        return null()
    return tb


@c_abi_typed_export("PyException_SetTraceback", "i32", ("ptr", "ptr"))
def PyException_SetTraceback(self_obj, tb) -> int:
    # Use the same validation, frame records and cached head as Python
    # assignment. Neither argument is stolen.
    status = py_exc_state_setattr(self_obj, cstr("__traceback__"), tb)
    if status == -2:
        _type_error(cstr("expected an exception instance"))
        return -1
    return status


@c_abi_typed_export("PyInterpreterState_Main", "ptr", ())
def PyInterpreterState_Main() -> c_ptr:
    return global_addr("pcc_capi_main_interp")


@c_abi_typed_export("PyInterpreterState_Get", "ptr", ())
def PyInterpreterState_Get() -> c_ptr:
    return PyInterpreterState_Main()


@c_abi_typed_export("PyInterpreterState_GetID", "i64", ("ptr",))
def PyInterpreterState_GetID(interp) -> int:
    # One identity for the single interpreter shared by all attached threads.
    if ptr_eq(interp, PyInterpreterState_Main()):
        return 0
    py_raise_owned(py_exc_new(7, cstr("unrecognized interpreter")))
    return -1


@c_abi_typed_export("PyInterpreterState_GetDict", "ptr", ("ptr",))
def PyInterpreterState_GetDict(interp) -> c_ptr:
    """Borrow the one dictionary for the lifetime of the main interpreter."""
    if not ptr_eq(interp, PyInterpreterState_Main()):
        return null()
    slot = global_addr("pcc_capi_interpreter_dict")
    pcc_py_gc_minor_graph_lock()
    current = load_ptr(slot, 0)
    pcc_py_gc_minor_graph_unlock()
    if not ptr_is_null(current):
        return current
    # Allocate without the graph lock. Exactly one owned reference moves
    # into the permanent interpreter slot. Drop other candidates unlocked.
    candidate = py_dict_new()
    if ptr_is_null(candidate):
        return null()
    pcc_py_gc_minor_graph_lock()
    current = load_ptr(slot, 0)
    if ptr_is_null(current):
        store_ptr(slot, 0, candidate)
        current = candidate
        candidate = null()
    pcc_py_gc_minor_graph_unlock()
    if not ptr_is_null(candidate):
        py_decref(candidate)
    return current


@c_abi_typed_export("PyThreadState_Get", "ptr", ())
def PyThreadState_Get() -> c_ptr:
    storage = global_addr("pcc_capi_tstate_interp")
    store_ptr(storage, 0, global_addr("pcc_capi_main_interp"))
    return storage


@c_abi_typed_export("PyGILState_GetThisThreadState", "ptr", ())
def PyGILState_GetThisThreadState() -> c_ptr:
    """The thread's associated state survives a temporary SaveThread."""
    if pcc_thread_registered() == 0 and py_signal_on_main_thread() == 0:
        return null()
    return PyThreadState_Get()


@c_abi_typed_export("PyThreadState_GetUnchecked", "ptr", ())
def PyThreadState_GetUnchecked() -> c_ptr:
    """Observe attachment without admitting a foreign or blocked thread."""
    if pcc_thread_registered() != 0 and pcc_thread_is_running() == 0:
        return null()
    return PyGILState_GetThisThreadState()


@c_abi_typed_export("PyThreadState_GetFrame", "ptr", ("ptr",))
def PyThreadState_GetFrame(tstate) -> c_ptr:
    """NEW reference to the Python frame that called into C, or NULL without
    an exception when this thread runs no Python code.

    It is the frame of sys._getframe(0), so each call builds a new object.
    """
    if ptr_is_null(py_frame_top()):
        return null()
    pending = py_current_exception()
    if not ptr_is_null(pending):
        py_tls_exc_set(null())
    frame = py_sys_getframe(0)
    if ptr_is_null(frame):
        py_clear_exception()
    if not ptr_is_null(pending):
        py_tls_exc_set(pending)
    return frame


def _frame_attribute(frame, name) -> c_ptr:
    """NEW attribute of a frame. C code asks for it while it handles an
    error, so a pending exception neither stops the lookup nor gets lost."""
    pending = py_current_exception()
    if ptr_is_null(pending):
        return py_obj_getattr(frame, name)
    py_tls_exc_set(null())
    value = py_obj_getattr(frame, name)
    py_clear_exception()
    py_tls_exc_set(pending)
    return value


@c_abi_typed_export("PyFrame_GetBack", "ptr", ("ptr",))
def PyFrame_GetBack(frame) -> c_ptr:
    """NEW reference to the calling frame, or NULL for the outermost one."""
    back = _frame_attribute(frame, cstr("f_back"))
    if ptr_eq(back, global_load_ptr("py_None")) != 0:
        py_decref(back)
        return null()
    return back


@c_abi_typed_export("PyFrame_GetCode", "ptr", ("ptr",))
def PyFrame_GetCode(frame) -> c_ptr:
    """NEW reference to the code object of the frame."""
    return _frame_attribute(frame, cstr("f_code"))


@c_abi_typed_export("PyCode_GetVarnames", "ptr", ("ptr",))
def PyCode_GetVarnames(code) -> c_ptr:
    return _frame_attribute(code, cstr("co_varnames"))


def _current_frame_namespace(name) -> c_ptr:
    frame = PyThreadState_GetFrame(PyThreadState_Get())
    if ptr_is_null(frame):
        return null()
    namespace = _frame_attribute(frame, name)
    py_decref(frame)
    return namespace


@c_abi_typed_export("PyEval_GetFrameGlobals", "ptr", ())
def PyEval_GetFrameGlobals() -> c_ptr:
    return _current_frame_namespace(cstr("f_globals"))


py_dict_check = extern("py_dict_check", (c_ptr,), c_int64)
PyDict_Update = extern("PyDict_Update", (c_ptr, c_ptr), c_int32)
PyEval_GetBuiltins = extern("PyEval_GetBuiltins", (), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("PyEval_GetFrameLocals", "ptr", ())
def PyEval_GetFrameLocals() -> c_ptr:
    """Preserve a namespace dictionary. Snapshot an optimized frame's locals proxy."""
    local = _current_frame_namespace(cstr("f_locals"))
    if ptr_is_null(local) or py_dict_check(local) != 0:
        return local
    snapshot = py_dict_new()
    if not ptr_is_null(snapshot) and PyDict_Update(snapshot, local) != 0:
        py_decref(snapshot)
        snapshot = null()
    py_decref(local)
    return snapshot


@c_abi_typed_export("PyEval_GetFrameBuiltins", "ptr", ())
def PyEval_GetFrameBuiltins() -> c_ptr:
    """NEW reference to the caller's builtins, including an exec override."""
    frame = PyThreadState_GetFrame(PyThreadState_Get())
    if not ptr_is_null(frame):
        value = py_obj_getattr_maybe(frame, cstr("f_builtins"))
        py_decref(frame)
        if not ptr_is_null(value) or not ptr_is_null(py_current_exception()):
            return value
    # Native frames have no override. PyEval_GetBuiltins returns a borrow.
    builtins = PyEval_GetBuiltins()
    if not ptr_is_null(builtins):
        py_incref(builtins)
    return builtins


@c_abi_typed_export("PyDictProxy_New", "ptr", ("ptr",))
def PyDictProxy_New(mapping) -> c_ptr:
    if ptr_is_null(mapping):
        _type_error(cstr("PyDictProxy_New requires a mapping"))
        return null()
    py_incref(mapping)
    return mapping


@c_abi_typed_export("PyBuffer_Release", "void", ("ptr",))
def PyBuffer_Release(view) -> None:
    if ptr_is_null(view):
        return
    obj = load_ptr(view, 8)
    if ptr_is_null(obj):
        return
    type_obj = pcc_capi_cext_type_for_object(obj)
    if not ptr_is_null(type_obj):
        # An extension owns view->internal. Never read it as PccBufferMeta
        # or free it, even when the exporter has no release callback.
        release = PyType_GetSlot(type_obj, 2)  # Py_bf_releasebuffer
        if not ptr_is_null(release):
            pcc_extension_call_void_ptr2(release, obj, view)
        store_ptr(view, 8, null())
        py_decref(obj)
        return
    internal = load_ptr(view, 72)  # Py_buffer.internal
    if not ptr_is_null(internal):
        pcc_py_gc_minor_graph_lock()
        node = global_load_ptr("pcc_capi_buffer_lease_head")
        previous = null()
        while not ptr_is_null(node) and ptr_eq(node, internal) == 0:
            previous = node
            node = load_ptr(node, 32)
        if not ptr_is_null(node):
            nxt = load_ptr(node, 32)
            if ptr_is_null(previous):
                global_store_ptr("pcc_capi_buffer_lease_head", nxt)
            else:
                store_ptr(previous, 32, nxt)
            leaf = load_ptr(node, 16)
            if load_i32(leaf, 8) == PY_TYPE_BYTEARRAY:
                py_bytearray_payload_lock(leaf)
                count: int = load_i64(leaf, PYBYTEARRAYOBJECT_EXPORTS_OFFSET)
                store_i64(leaf, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, count - 1)
                py_bytearray_payload_unlock(leaf)
        pcc_py_gc_minor_graph_unlock()
        if not ptr_is_null(node):
            free_c(node)
            if load_i32(obj, 8) == PY_TYPE_MEMORYVIEW:
                # The view counted this record; release() waits for it.
                atomic_rmw_i64("add", obj, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, -1, "acq_rel")
    memset(view, 0, 80)
    py_decref(obj)


define_global_ptr_null("pcc_capi_sys_flags")


# --- Py_GenericAlias / PyTuple_GetSlice ------------------------------

py_incref = extern("py_incref", (c_ptr,), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
PyTuple_New = extern("PyTuple_New", (c_int64,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
py_generic_alias_new = extern("py_generic_alias_new", (c_ptr, c_ptr), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)


@c_abi_typed_export("Py_GenericAlias", "ptr", ("ptr", "ptr"))
def Py_GenericAlias(origin, args) -> c_ptr:
    """types.GenericAlias(origin, args)."""
    if ptr_is_null(origin) or ptr_is_null(args):
        PyErr_BadInternalCall()
        return null()
    return py_generic_alias_new(pcc_capi_type_to_value(origin), pcc_capi_type_to_value(args))


@c_abi_typed_export("PyTuple_GetSlice", "ptr", ("ptr", "i64", "i64"))
def PyTuple_GetSlice(tuple_obj, lo: int, hi: int) -> c_ptr:
    if ptr_is_null(tuple_obj):
        return null()
    items = py_tuple_payload(tuple_obj)
    if ptr_is_null(items):
        PyErr_BadInternalCall()
        return null()
    n = py_tuple_len(items)
    if lo < 0:
        lo = 0
    if hi > n:
        hi = n
    if hi < lo:
        hi = lo
    result = PyTuple_New(hi - lo)
    if ptr_is_null(result):
        return null()
    i: int = lo
    while i < hi:
        item = py_tuple_get(items, i)
        py_tuple_set_item(result, i - lo, item)
        py_decref(item)
        i += 1
    return result


# --- Source compilation and evaluation --------------------------------

pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_obj_call_slots = extern("py_obj_call_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)

# The first three owners are either the decoded source, filename and mode,
# or the code, globals and locals copied from the C caller's borrowed frame.
_EVAL_INPUTS = 3
_EVAL_MODULE = 3
_EVAL_FUNCTION = 4
_EVAL_ARGS = 5
_EVAL_RESULT = 6
_EVAL_ERROR = 7
_EVAL_COUNT = 8
define_global_i32("pcc_capi_eval_borrowed_map", -3)
define_global_i32("pcc_capi_eval_owned_map", _EVAL_COUNT)


def _eval_lookup(slots, name) -> int:
    mod = ptr_add(slots, _EVAL_MODULE * C_POINTER_SIZE)
    store_ptr(mod, 0, py_linked_module_import(cstr("_pcc_eval")))
    if ptr_is_null(load_ptr(mod, 0)):
        if ptr_is_null(py_current_exception()):
            py_raise_owned(py_exc_new(20, cstr("no compiled _pcc_eval module")))
        return -1
    store_ptr(slots, _EVAL_FUNCTION * C_POINTER_SIZE, py_obj_getattr(load_ptr(mod, 0), name))
    if ptr_is_null(load_ptr(slots, _EVAL_FUNCTION * C_POINTER_SIZE)):
        return -1
    return 0


def _eval_call(slots, name) -> int:
    if _eval_lookup(slots, name) != 0:
        return -1
    args = ptr_add(slots, _EVAL_ARGS * C_POINTER_SIZE)
    store_ptr(args, 0, py_tuple_new(_EVAL_INPUTS))
    if ptr_is_null(load_ptr(args, 0)):
        return -1
    index: int = 0
    while index < _EVAL_INPUTS:
        # The tuple retains its own reference. Reload after each barrier.
        py_tuple_set_item(load_ptr(args, 0), index, load_ptr(slots, index * C_POINTER_SIZE))
        index = index + 1
    return py_obj_call_slots(ptr_add(slots, _EVAL_FUNCTION * C_POINTER_SIZE), args, null(),
                             ptr_add(slots, _EVAL_RESULT * C_POINTER_SIZE))


def _eval_finish(slots, borrowed, status: int) -> c_ptr:
    if status != 0:
        py_runtime_error_if_unset(cstr("source evaluation"), cstr("call failed"))
    error = ptr_add(slots, _EVAL_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    index: int = _EVAL_RESULT
    while index >= 0:
        if index != _EVAL_RESULT or status != 0:
            pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    if not ptr_is_null(borrowed):
        pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(ptr_add(slots, _EVAL_RESULT * C_POINTER_SIZE))


@c_abi_typed_export("Py_CompileString", "ptr", ("ptr", "ptr", "i32"))
def Py_CompileString(source, filename, start: int) -> c_ptr:
    if ptr_is_null(source) or ptr_is_null(filename):
        _type_error(cstr("source and filename are required"))
        return null()
    slots = stack_alloc(_EVAL_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _EVAL_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_capi_eval_owned_map"), slots)
    store_ptr(slots, 0, PyUnicode_FromString(source))
    if ptr_is_null(load_ptr(slots, 0)):
        return _eval_finish(slots, null(), -1)
    store_ptr(slots, C_POINTER_SIZE, PyUnicode_FromString(filename))
    if ptr_is_null(load_ptr(slots, C_POINTER_SIZE)):
        return _eval_finish(slots, null(), -1)
    store_ptr(slots, 2 * C_POINTER_SIZE, py_int_from_i64(start))
    if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)):
        return _eval_finish(slots, null(), -1)
    return _eval_finish(slots, null(), _eval_call(slots, cstr("compile_string")))


@c_abi_typed_export("PyEval_EvalCode", "ptr", ("ptr", "ptr", "ptr"))
def PyEval_EvalCode(code, global_names, local_names) -> c_ptr:
    borrowed = stack_alloc(_EVAL_INPUTS * C_POINTER_SIZE)
    store_ptr(borrowed, 0, code)
    store_ptr(borrowed, C_POINTER_SIZE, global_names)
    if ptr_is_null(local_names):
        local_names = global_names
    store_ptr(borrowed, 2 * C_POINTER_SIZE, local_names)
    pcc_gc_frame_enter(global_addr("pcc_capi_eval_borrowed_map"), borrowed)
    slots = stack_alloc(_EVAL_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _EVAL_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_capi_eval_owned_map"), slots)
    index: int = 0
    while index < _EVAL_INPUTS:
        offset: int = index * C_POINTER_SIZE
        if ptr_is_null(load_ptr(borrowed, offset)):
            _type_error(cstr("code and globals are required"))
            return _eval_finish(slots, borrowed, -1)
        if pcc_gc_root_copy_borrowed(ptr_add(slots, offset), ptr_add(borrowed, offset)) < 0:
            return _eval_finish(slots, borrowed, -1)
        index = index + 1
    return _eval_finish(slots, borrowed, _eval_call(slots, cstr("eval_code")))


# --- PyUnicode_Format / PySys_GetObject -------------------------------

py_str_mod = extern("py_str_mod", (c_ptr, c_ptr), c_ptr)
py_class_new_builtin = extern("py_class_new_builtin", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_ptr)
PyLong_FromLong = extern("PyLong_FromLong", (c_int64,), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("PyUnicode_Format", "ptr", ("ptr", "ptr"))
def PyUnicode_Format(format_obj, args) -> c_ptr:
    if ptr_is_null(format_obj):
        py_raise_owned(py_exc_new(3, cstr("PyUnicode_Format requires a format")))
        return null()
    return py_str_mod(format_obj, args)


def _sys_flags_class() -> c_ptr:
    cls = py_class_new_builtin(cstr("sys.flags"), null(), 0, null(), 0)
    if ptr_is_null(cls):
        return null()
    zero = PyLong_FromLong(0)
    if not ptr_is_null(zero):
        # The class is one of the runtime's own, which py_obj_setattr refuses
        # to change.
        py_class_setattr_raw(cls, cstr("optimize"), zero)
        py_decref(zero)
    return cls


def _borrowed_module_value(module_name, name) -> c_ptr:
    """The BORROWED value of an attribute of a module of this program, or
    NULL without an exception. A pending exception stays."""
    slots = stack_alloc(_EVAL_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _EVAL_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_capi_eval_owned_map"), slots)
    error = ptr_add(slots, _EVAL_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    module = ptr_add(slots, _EVAL_MODULE * C_POINTER_SIZE)
    found = ptr_add(slots, _EVAL_FUNCTION * C_POINTER_SIZE)
    store_ptr(module, 0, py_linked_module_import(module_name))
    if not ptr_is_null(load_ptr(module, 0)):
        if load_i8(name, 0) == 95 and load_i8(name, 1) == 95:
            # A module object has __class__ and __doc__ of its own.
            store_ptr(found, 0, py_module_attr_get(module_name, name))
        else:
            store_ptr(found, 0, py_obj_getattr(load_ptr(module, 0), name))
    # The module's own cell keeps the value. Drop the reference from the
    # lookup while the module and the error are rooted.
    value = load_ptr(found, 0)
    pcc_gc_store_root(found, null())
    pcc_gc_store_root(module, null())
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    return value


@c_abi_typed_export("PySys_GetObject", "ptr", ("ptr",))
def PySys_GetObject(name) -> c_ptr:
    if ptr_is_null(name):
        return null()
    if _cstr_eq(name, cstr("_getframe")) != 0:
        return _borrowed_module_value(cstr("_pcc_eval"), cstr("getframe"))
    # The closure links sys.py for an extension that writes one of its names
    # (pipeline_dependency_closure.py).
    value = _borrowed_module_value(cstr("sys"), name)
    if not ptr_is_null(value):
        return value
    if _cstr_eq(name, cstr("flags")) != 0:
        flags = global_addr("pcc_capi_sys_flags")
        current = load_ptr(flags, 0)
        if ptr_is_null(current):
            cls = _sys_flags_class()
            if ptr_is_null(cls):
                return null()
            store_ptr(flags, 0, cls)
            current = cls
        return current
    return null()


def _cstr_eq(a, b) -> int:
    i: int = 0
    while True:
        ca: int = load_i8(a, i)
        cb: int = load_i8(b, i)
        if ca != cb:
            return 0
        if ca == 0:
            return 1
        i += 1


# --- PyErr_SetFromErrno / WithFilenameObject -------------------------

pcc_errno_get = extern("pcc_errno_get", (), c_int32)
pcc_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
pcc_errno_message_into = extern(
    "pcc_errno_message_into", (c_int32, c_ptr, c_int64), c_int32
)
PyOS_snprintf = extern(
    "PyOS_snprintf",
    (c_ptr, c_int64, c_ptr),
    c_int32,
    variadic=True,
)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)


def _concat_errno_path(buf, cap: int, err, path) -> None:
    i: int = 0
    while load_i8(err, i) != 0 and i < cap - 1:
        store_i8(buf, i, load_i8(err, i))
        i += 1
    if i < cap - 2:
        store_i8(buf, i, 58)  # ':'
        i += 1
        store_i8(buf, i, 32)  # ' '
        i += 1
    j: int = 0
    while load_i8(path, j) != 0 and i < cap - 1:
        store_i8(buf, i, load_i8(path, j))
        i += 1
        j += 1
    store_i8(buf, i, 0)


PyErr_SetString = extern("PyErr_SetString", (c_ptr, c_ptr), c_void)


def py_err_set_string_direct(type_obj, message) -> None:
    PyErr_SetString(type_obj, message)


@c_abi_typed_export("PyErr_SetFromErrno", "ptr", ("ptr",))
def PyErr_SetFromErrno(type_obj) -> c_ptr:
    # Snapshot thread errno before formatting or lazy libSystem lookup.
    saved_errno: int = pcc_errno_public(pcc_errno_get())
    message = stack_alloc(2048)
    pcc_errno_message_into(saved_errno, message, 2048)
    py_err_set_string_direct(type_obj, message)
    return null()


@c_abi_typed_export("PyErr_SetFromErrnoWithFilenameObject", "ptr", ("ptr", "ptr"))
def PyErr_SetFromErrnoWithFilenameObject(type_obj, filename_object) -> c_ptr:
    # Keep the operation's errno stable across path inspection and the first
    # possible libSystem symbol resolution.
    saved_errno: int = pcc_errno_public(pcc_errno_get())
    err = stack_alloc(2048)
    pcc_errno_message_into(saved_errno, err, 2048)
    path = null()
    if not ptr_is_null(filename_object):
        if not is_tagged_int(filename_object) and load_i32(filename_object, 8) == PY_TYPE_STR:
            path = py_str_utf8(filename_object)
    if not ptr_is_null(path) and load_i8(path, 0) != 0:
        buf = stack_alloc(2048)
        _concat_errno_path(buf, 2048, err, path)
        py_err_set_string_direct(type_obj, buf)
    else:
        py_err_set_string_direct(type_obj, err)
    return null()


# --- PyObject_Print --------------------------------------------------

fwrite_c = extern("fwrite", (c_ptr, c_int64, c_int64, c_ptr), c_int64)
fflush_c = extern("fflush", (c_ptr,), c_int32)
PyObject_Str = extern("PyObject_Str", (c_ptr,), c_ptr)
PyObject_Repr = extern("PyObject_Repr", (c_ptr,), c_ptr)
PyUnicode_AsUTF8AndSize = extern("PyUnicode_AsUTF8AndSize", (c_ptr, c_ptr), c_ptr)


def _is_pcc_owned_file(fp) -> int:
    if ptr_is_null(fp):
        return 0
    if load_i64(fp, abi_constant("stdio.file.magic_offset")) == abi_constant(
        "stdio.file.magic"
    ):
        return 1
    return 0


@c_abi_typed_export("pcc_capi_file_write", "i64", ("ptr", "i64", "ptr"))
def pcc_capi_file_write(data, n: int, fp) -> int:
    if ptr_is_null(fp) or (ptr_is_null(data) and n > 0):
        return 0
    if n <= 0:
        return 0
    if _is_pcc_owned_file(fp) != 0:
        return fwrite_c(data, 1, n, fp)

    # A Darwin host-compiled extension owns a libSystem FILE*.  Resolve the
    # named owner explicitly so the call cannot interpose to pcc's same-named
    # freestanding fwrite.  On Linux the compiler emits NULL here and no
    # dynamic-loader import, preserving the zero-libc boundary.
    host_fwrite = darwin_libsystem_symbol(cstr("fwrite"))
    if ptr_is_null(host_fwrite):
        return 0
    return call_i64_ptr_i64_i64_ptr(host_fwrite, data, 1, n, fp)


@c_abi_typed_export("pcc_capi_file_flush", "i32", ("ptr",))
def pcc_capi_file_flush(fp) -> int:
    if ptr_is_null(fp):
        return -1
    if _is_pcc_owned_file(fp) != 0:
        return fflush_c(fp)
    host_fflush = darwin_libsystem_symbol(cstr("fflush"))
    if ptr_is_null(host_fflush):
        return -1
    return call_i32_ptr1(host_fflush, fp)


@c_abi_typed_export("PyObject_Print", "i32", ("ptr", "ptr", "i32"))
def PyObject_Print(obj, fp, flags: int) -> int:
    if ptr_is_null(fp):
        py_raise_owned(py_exc_new(3, cstr("NULL FILE pointer")))  # PY_EXC_TYPEERROR
        return -1
    if (flags & (1)) != 0:
        text = PyObject_Str(obj)
    else:
        text = PyObject_Repr(obj)
    if ptr_is_null(text):
        return -1
    size_slot = stack_alloc(8)
    store_i64(size_slot, 0, 0)
    raw = PyUnicode_AsUTF8AndSize(text, size_slot)
    if ptr_is_null(raw):
        py_decref(text)
        return -1
    written = pcc_capi_file_write(raw, load_i64(size_slot, 0), fp)
    py_decref(text)
    if written != load_i64(size_slot, 0):
        py_raise_owned(py_exc_new(7, cstr("failed to write object")))  # PY_EXC_OSERROR
        return -1
    pcc_capi_file_flush(fp)
    return 0
