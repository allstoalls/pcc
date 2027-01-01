"""Functions of the stable ABI for what Python.h offers as macros, and other
small functions that only code without the header calls.

The stable ABI has a function for each macro that looks into an object. Code
in another language, such as pyo3's for Rust, calls those.

Owned surface (stable C ABI names):

  Py_TYPE, Py_IS_TYPE, Py_SIZE, Py_SET_SIZE, Py_REFCNT, Py_IncRef, Py_DecRef, _Py_IncRef, _Py_DecRef, Py_NewRef,
  Py_XNewRef, Py_Is, Py_IsNone, Py_IsTrue, Py_IsFalse, Py_GetConstant,
  Py_GetConstantBorrowed, Py_GetVersion, Py_IsFinalizing, Py_Initialize,
  Py_InitializeEx, PyErr_NewExceptionWithDoc, PyErr_DisplayException,
  PyErr_Display, PyTraceBack_Print, Py_EnterRecursiveCall, Py_LeaveRecursiveCall
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    cstr,
    define_global_null_ptr_array,
    global_addr,
    global_load_ptr,
    int_to_ptr,
    load_ptr,
    null,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
pcc_gc_immortalize = extern("pcc_gc_immortalize", (c_ptr,), c_void)
py_exc_traceback_format_exc = extern("py_exc_traceback_format_exc", (c_ptr,), c_ptr)
py_exc_is_traceback = extern("py_exc_is_traceback", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
Py_INCREF = extern("Py_INCREF", (c_ptr,), c_void)
Py_DECREF = extern("Py_DECREF", (c_ptr,), c_void)
pcc_capi_refcnt = extern("pcc_capi_refcnt", (c_ptr,), c_int64)
pcc_capi_size = extern("pcc_capi_size", (c_ptr,), c_int64)
pcc_capi_set_size = extern("pcc_capi_set_size", (c_ptr, c_int64), c_void)
pcc_capi_type_addr = extern("pcc_capi_type_addr", (c_ptr,), c_ptr)
PyDict_New = extern("PyDict_New", (), c_ptr)
PyDict_SetItemString = extern("PyDict_SetItemString", (c_ptr, c_ptr, c_ptr), c_int32)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)
PyErr_NewException = extern("PyErr_NewException", (c_ptr, c_ptr, c_ptr), c_ptr)
PyErr_Clear = extern("PyErr_Clear", (), c_void)
py_obj_call_method1 = extern("py_obj_call_method1", (c_ptr, c_ptr, c_ptr), c_ptr)
PySys_GetObject = extern("PySys_GetObject", (c_ptr,), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyException_GetTraceback = extern("PyException_GetTraceback", (c_ptr,), c_ptr)
PyException_SetTraceback = extern("PyException_SetTraceback", (c_ptr, c_ptr), c_int32)
py_stack_exhausted = extern("py_stack_exhausted", (c_ptr,), c_int64)


@c_abi_typed_export("Py_EnterRecursiveCall", "i32", ("ptr",))
def Py_EnterRecursiveCall(where) -> int:
    return py_stack_exhausted(where)


@c_abi_typed_export("Py_LeaveRecursiveCall", "void", ())
def Py_LeaveRecursiveCall() -> None:
    pass


@c_abi_typed_export("Py_TYPE", "ptr", ("ptr",))
def Py_TYPE(value) -> c_ptr:
    return load_ptr(pcc_capi_type_addr(value), 0)


@c_abi_typed_export("Py_IS_TYPE", "i32", ("ptr", "ptr"))
def Py_IS_TYPE(value, type_object) -> int:
    return 1 if ptr_eq(Py_TYPE(value), type_object) else 0


@c_abi_typed_export("Py_SIZE", "i64", ("ptr",))
def Py_SIZE(value) -> int:
    return pcc_capi_size(value)


@c_abi_typed_export("Py_SET_SIZE", "void", ("ptr", "i64"))
def Py_SET_SIZE(value, size: int) -> None:
    pcc_capi_set_size(value, size)


@c_abi_typed_export("Py_REFCNT", "i64", ("ptr",))
def Py_REFCNT(value) -> int:
    return pcc_capi_refcnt(value)


@c_abi_typed_export("Py_IncRef", "void", ("ptr",))
def Py_IncRef(value) -> None:
    if not ptr_is_null(value):
        Py_INCREF(value)


@c_abi_typed_export("Py_DecRef", "void", ("ptr",))
def Py_DecRef(value) -> None:
    if not ptr_is_null(value):
        Py_DECREF(value)


@c_abi_typed_export("_Py_IncRef", "void", ("ptr",))
def _Py_IncRef(value) -> None:
    Py_INCREF(value)


@c_abi_typed_export("_Py_DecRef", "void", ("ptr",))
def _Py_DecRef(value) -> None:
    Py_DECREF(value)


@c_abi_typed_export("Py_NewRef", "ptr", ("ptr",))
def Py_NewRef(value) -> c_ptr:
    Py_INCREF(value)
    return value


@c_abi_typed_export("Py_XNewRef", "ptr", ("ptr",))
def Py_XNewRef(value) -> c_ptr:
    if not ptr_is_null(value):
        Py_INCREF(value)
    return value


@c_abi_typed_export("Py_Is", "i32", ("ptr", "ptr"))
def Py_Is(left, right) -> int:
    return 1 if ptr_eq(left, right) else 0


@c_abi_typed_export("Py_IsNone", "i32", ("ptr",))
def Py_IsNone(value) -> int:
    return 1 if ptr_eq(value, global_load_ptr("py_None")) else 0


@c_abi_typed_export("Py_IsTrue", "i32", ("ptr",))
def Py_IsTrue(value) -> int:
    return 1 if ptr_eq(value, global_load_ptr("py_True")) else 0


@c_abi_typed_export("Py_IsFalse", "i32", ("ptr",))
def Py_IsFalse(value) -> int:
    return 1 if ptr_eq(value, global_load_ptr("py_False")) else 0


def _constant(which: int) -> c_ptr:
    """A NEW reference to a Py_CONSTANT_ value, or NULL."""
    found = null()
    if which == 0:
        found = global_load_ptr("py_None")
    elif which == 1:
        found = global_load_ptr("py_False")
    elif which == 2:
        found = global_load_ptr("py_True")
    elif which == 3:
        found = global_load_ptr("py_Ellipsis")
    elif which == 4:
        found = global_load_ptr("py_NotImplemented")
    elif which == 5 or which == 6:
        return pcc_capi_class_to_type(py_int_from_i64(which - 5))
    elif which == 7:
        return py_str_new(cstr(""), 0)
    elif which == 8:
        return py_bytes_new(cstr(""), 0)
    elif which == 9:
        return py_tuple_new(0)
    else:
        PyErr_BadInternalCall()
        return found
    py_incref(found)
    return found


# The values stay for good, since a borrower may keep one. The slots hold each
# from its first use on.
define_global_null_ptr_array("pcc_capi_constants", 10)


@c_abi_typed_export("Py_GetConstantBorrowed", "ptr", ("i32",))
def Py_GetConstantBorrowed(which: int) -> c_ptr:
    if which < 0 or which > 9:
        return _constant(which)
    slots = global_addr("pcc_capi_constants")
    known: int = atomic_load_i64(slots, which * 8, "acquire")
    if known != 0:
        return int_to_ptr(known)
    made = _constant(which)
    if ptr_is_null(made):
        return made
    pcc_gc_immortalize(made)
    known = atomic_cas_i64(slots, which * 8, 0, ptr_to_int(made), "acq_rel", "acquire")
    return made if known == 0 else int_to_ptr(known)


@c_abi_typed_export("Py_GetConstant", "ptr", ("i32",))
def Py_GetConstant(which: int) -> c_ptr:
    value = Py_GetConstantBorrowed(which)
    if not ptr_is_null(value):
        py_incref(value)
    return value


@c_abi_typed_export("Py_GetVersion", "ptr", ())
def Py_GetVersion() -> c_ptr:
    """sys.version, PYTHON_RUNTIME_VERSION of pcc/driver/python_target.py."""
    return cstr("3.15.3 (pcc self-host) [pcc]")


@c_abi_typed_export("Py_IsFinalizing", "i32", ())
def Py_IsFinalizing() -> int:
    """sys.is_finalizing(): no code of the program runs after its end."""
    return 0


@c_abi_typed_export("Py_InitializeEx", "void", ("i32",))
def Py_InitializeEx(install_handlers: int) -> None:
    """Nothing: a program is initialized before its code runs."""


@c_abi_typed_export("Py_Initialize", "void", ())
def Py_Initialize() -> None:
    """Nothing, like Py_InitializeEx."""


@c_abi_typed_export("PyErr_NewExceptionWithDoc", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def PyErr_NewExceptionWithDoc(name, doc, base, namespace) -> c_ptr:
    if ptr_is_null(doc):
        return PyErr_NewException(name, base, namespace)
    own = namespace
    if ptr_is_null(own):
        own = PyDict_New()
        if ptr_is_null(own):
            return null()
    made = null()
    text = PyUnicode_FromString(doc)
    if not ptr_is_null(text):
        if PyDict_SetItemString(own, cstr("__doc__"), text) == 0:
            made = PyErr_NewException(name, base, own)
        py_decref(text)
    if ptr_is_null(namespace):
        py_decref(own)
    return made


def _write(file, data, size: int) -> int:
    """file.write(text)"""
    text = py_str_new(data, size)
    if ptr_is_null(text):
        return -1
    written = py_obj_call_method1(file, cstr("write"), text)
    py_decref(text)
    if ptr_is_null(written):
        return -1
    py_decref(written)
    return 0


@c_abi_typed_export("PyTraceBack_Print", "i32", ("ptr", "ptr"))
def PyTraceBack_Print(traceback, file) -> int:
    """Write "Traceback (most recent call last):" and the entries."""
    if ptr_is_null(traceback):
        return 0
    if py_exc_is_traceback(traceback) == 0:
        PyErr_BadInternalCall()
        return -1
    # The text of an exception with this traceback, without its last line.
    carrier = py_exc_new(1, cstr(""))
    if ptr_is_null(carrier):
        return -1
    status: int = PyException_SetTraceback(carrier, traceback)
    if status == 0:
        text = py_exc_traceback_format_exc(carrier)
        status = -1
        if not ptr_is_null(text):
            status = _write(file, py_str_utf8(text), py_str_byte_len(text) - 10)  # "Exception\n"
            py_decref(text)
    py_decref(carrier)
    return status


@c_abi_typed_export("PyErr_DisplayException", "void", ("ptr",))
def PyErr_DisplayException(exception) -> None:
    """Write an exception and its traceback to sys.stderr."""
    file = PySys_GetObject(cstr("stderr"))
    if ptr_is_null(file) or ptr_eq(file, global_load_ptr("py_None")):
        return
    text = py_exc_traceback_format_exc(exception)
    if ptr_is_null(text) or _write(file, py_str_utf8(text), py_str_byte_len(text)) != 0:
        PyErr_Clear()
    py_decref(text)


@c_abi_typed_export("PyErr_Display", "void", ("ptr", "ptr", "ptr"))
def PyErr_Display(kind, value, traceback) -> None:
    if not ptr_is_null(value) and not ptr_is_null(traceback) and py_exc_is_traceback(traceback) != 0:
        held = PyException_GetTraceback(value)
        if ptr_is_null(held) and PyException_SetTraceback(value, traceback) != 0:
            PyErr_Clear()
        py_decref(held)
    PyErr_DisplayException(value)
