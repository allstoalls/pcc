"""pcc-Python owners of the C API of context variables.

  PyContextVar_New, PyContextVar_Get, PyContextVar_Set, PyContextVar_Reset
  PyContext_New, PyContext_Copy, PyContext_CopyCurrent, PyContext_Enter, PyContext_Exit

A variable is the ``contextvars.ContextVar`` that Python code uses, so an
extension and Python code read one value, which belongs to the current context.
A program with an extension that names one of these functions contains
``_contextvars`` (_expand_native_extension_module_object_ports).

NumPy reads two variables in every ufunc call. PyContextVar_Get therefore keeps
the last values that a thread read in the thread's cache (py_context_cache),
which each change of the thread's context empties (py_context_changed).
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import PY_TYPE_INSTANCE, PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET
from pcc.unsafe import (
    cstr,
    define_global_ptr_null,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    memmove,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i64,
    store_ptr,
)

py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_context_cache = extern("py_context_cache", (), c_ptr)
PyDict_New = extern("PyDict_New", (), c_ptr)
PyDict_SetItemString = extern("PyDict_SetItemString", (c_ptr, c_ptr, c_ptr), c_int32)
PyErr_ExceptionMatches = extern("PyErr_ExceptionMatches", (c_ptr,), c_int32)
PyObject_Call = extern("PyObject_Call", (c_ptr, c_ptr, c_ptr), c_ptr)
PyObject_CallNoArgs = extern("PyObject_CallNoArgs", (c_ptr,), c_ptr)
PyObject_CallOneArg = extern("PyObject_CallOneArg", (c_ptr, c_ptr), c_ptr)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)
PyObject_IsInstance = extern("PyObject_IsInstance", (c_ptr, c_ptr), c_int32)
PyTuple_New = extern("PyTuple_New", (c_int64,), c_ptr)
PyTuple_SetItem = extern("PyTuple_SetItem", (c_ptr, c_int64, c_ptr), c_int32)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)

# contextvars.ContextVar; this reference is never released.
define_global_ptr_null("pcc_capi_contextvar_class")

# The thread's cache: a word that is 0 after a change, then four entries, the
# last one read first. An entry borrows a variable, its class and its value.
# The class tells a dead variable from another object at its address; a new
# ContextVar there empties the cache.
_CACHE_VALID = 0
_CACHE_ENTRIES = 8
_CACHE_END = 104
_ENTRY_CLASS = 8
_ENTRY_VALUE = 16
_ENTRY_SIZE = 24


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _module_value(name) -> c_ptr:
    """A NEW reference to a value of _contextvars, or NULL with an exception."""
    module = py_linked_module_import(cstr("_contextvars"))
    if ptr_is_null(module):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(64, cstr(  # PY_EXC_SYSTEMERROR
                "PyContextVar functions need _contextvars, which this program does not contain")))
        return null()
    value = PyObject_GetAttrString(module, name)
    py_decref(module)
    return value


def _contextvar_class() -> c_ptr:
    """contextvars.ContextVar, BORROWED, or NULL with an exception."""
    cls = global_load_ptr("pcc_capi_contextvar_class")
    if not ptr_is_null(cls):
        return cls
    cls = _module_value(cstr("ContextVar"))
    if not ptr_is_null(cls):
        global_store_ptr("pcc_capi_contextvar_class", cls)
    return cls


def _method(var, name) -> c_ptr:
    """A new reference to the method ``name`` of the variable ``var``, or NULL
    with an exception."""
    cls = _contextvar_class()
    if ptr_is_null(cls):
        return null()
    if ptr_is_null(var) or PyObject_IsInstance(var, cls) != 1:
        if py_err_occurred() == 0:
            _type_error(cstr("an instance of ContextVar was expected"))
        return null()
    return PyObject_GetAttrString(var, name)


@c_abi_typed_export("PyContextVar_New", "ptr", ("ptr", "ptr"))
def PyContextVar_New(name, default_value) -> c_ptr:
    cls = _contextvar_class()
    if ptr_is_null(cls):
        return null()
    text = PyUnicode_FromString(name)
    args = PyTuple_New(1)
    if ptr_is_null(text) or ptr_is_null(args):
        py_decref(text)
        py_decref(args)
        return null()
    PyTuple_SetItem(args, 0, text)
    kwargs = null()
    if not ptr_is_null(default_value):
        kwargs = PyDict_New()
        if ptr_is_null(kwargs) or PyDict_SetItemString(kwargs, cstr("default"), default_value) != 0:
            py_decref(args)
            py_decref(kwargs)
            return null()
    var = PyObject_Call(cls, args, kwargs)
    py_decref(args)
    py_decref(kwargs)
    return var


def _cached_value(cache, var) -> c_ptr:
    """The value of ``var`` in a valid cache, BORROWED, or NULL."""
    if ptr_is_null(var) or is_tagged_int(var) or load_i32(var, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_INSTANCE:
        return null()
    cls = load_ptr(var, PYINSTANCEOBJECT_CLS_OFFSET)
    offset: int = _CACHE_ENTRIES
    while offset < _CACHE_END:
        entry = ptr_add(cache, offset)
        if ptr_eq(load_ptr(entry, 0), var) and ptr_eq(load_ptr(entry, _ENTRY_CLASS), cls):
            return load_ptr(entry, _ENTRY_VALUE)
        offset += _ENTRY_SIZE
    return null()


def _remember(cache, var, value) -> None:
    entries = ptr_add(cache, _CACHE_ENTRIES)
    memmove(ptr_add(entries, _ENTRY_SIZE), entries, _CACHE_END - _CACHE_ENTRIES - _ENTRY_SIZE)
    store_ptr(entries, 0, var)
    store_ptr(entries, _ENTRY_CLASS, load_ptr(var, PYINSTANCEOBJECT_CLS_OFFSET))
    store_ptr(entries, _ENTRY_VALUE, value)


@c_abi_typed_export("PyContextVar_Get", "i32", ("ptr", "ptr", "ptr"))
def PyContextVar_Get(var, default_value, value_ptr) -> int:
    """Store a new reference to the variable's value, else to
    ``default_value``, else to the variable's own default, else NULL. 0, or -1
    with an exception."""
    store_ptr(value_ptr, 0, null())
    # An explicit default comes before the variable's own, so the cache, which
    # does not tell the two origins of a value apart, only serves a call without.
    cache = null()
    if ptr_is_null(default_value):
        cache = py_context_cache()
    if not ptr_is_null(cache):
        if load_i64(cache, _CACHE_VALID) != 0:
            cached = _cached_value(cache, var)
            if not ptr_is_null(cached):
                py_incref(cached)
                store_ptr(value_ptr, 0, cached)
                return 0
        else:
            memset(cache, 0, _CACHE_END)
            store_i64(cache, _CACHE_VALID, 1)
    get = _method(var, cstr("get"))
    if ptr_is_null(get):
        return -1
    if ptr_is_null(default_value):
        value = PyObject_CallNoArgs(get)
    else:
        value = PyObject_CallOneArg(get, default_value)
    py_decref(get)
    if ptr_is_null(value):
        if not ptr_is_null(default_value) or PyErr_ExceptionMatches(global_load_ptr("PyExc_LookupError")) == 0:
            return -1
        py_clear_exception()
        return 0
    # A finalizer that ran during the call may have changed the context.
    if not ptr_is_null(cache) and load_i64(cache, _CACHE_VALID) != 0:
        _remember(cache, var, value)
    store_ptr(value_ptr, 0, value)
    return 0


@c_abi_typed_export("PyContextVar_Set", "ptr", ("ptr", "ptr"))
def PyContextVar_Set(var, value) -> c_ptr:
    """The token for PyContextVar_Reset, a new reference."""
    method = _method(var, cstr("set"))
    if ptr_is_null(method):
        return null()
    token = PyObject_CallOneArg(method, value)
    py_decref(method)
    return token


@c_abi_typed_export("PyContextVar_Reset", "i32", ("ptr", "ptr"))
def PyContextVar_Reset(var, token) -> int:
    method = _method(var, cstr("reset"))
    if ptr_is_null(method):
        return -1
    result = PyObject_CallOneArg(method, token)
    py_decref(method)
    if ptr_is_null(result):
        return -1
    py_decref(result)
    return 0


def _call_module_value(name) -> c_ptr:
    function = _module_value(name)
    if ptr_is_null(function):
        return null()
    result = PyObject_CallNoArgs(function)
    py_decref(function)
    return result


def _context_call(context, name) -> c_ptr:
    """context.name(), a NEW reference, or NULL with an exception."""
    cls = _module_value(cstr("Context"))
    if ptr_is_null(cls):
        return null()
    matches: int = 0
    if not ptr_is_null(context):
        matches = PyObject_IsInstance(context, cls)
    py_decref(cls)
    if matches != 1:
        if py_err_occurred() == 0:
            _type_error(cstr("an instance of Context was expected"))
        return null()
    method = PyObject_GetAttrString(context, name)
    if ptr_is_null(method):
        return null()
    result = PyObject_CallNoArgs(method)
    py_decref(method)
    return result


def _context_status(context, name) -> int:
    result = _context_call(context, name)
    if ptr_is_null(result):
        return -1
    py_decref(result)
    return 0


@c_abi_typed_export("PyContext_New", "ptr", ())
def PyContext_New() -> c_ptr:
    return _call_module_value(cstr("Context"))


@c_abi_typed_export("PyContext_CopyCurrent", "ptr", ())
def PyContext_CopyCurrent() -> c_ptr:
    return _call_module_value(cstr("copy_context"))


@c_abi_typed_export("PyContext_Copy", "ptr", ("ptr",))
def PyContext_Copy(context) -> c_ptr:
    return _context_call(context, cstr("copy"))


@c_abi_typed_export("PyContext_Enter", "i32", ("ptr",))
def PyContext_Enter(context) -> int:
    """Make ``context`` the thread's context until PyContext_Exit: 0, or -1
    with an exception."""
    return _context_status(context, cstr("_enter"))


@c_abi_typed_export("PyContext_Exit", "i32", ("ptr",))
def PyContext_Exit(context) -> int:
    return _context_status(context, cstr("_exit"))
