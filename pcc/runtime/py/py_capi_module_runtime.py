"""pcc-Python owners for the no-libpython PyModule attribute surface.

Replaces the PyModule_GetDict / PyModule_Add* block of the removed py_capi_shim.c.
PyModule_Create2 and PyModule_GetState share the module-state registry in
py_capi_module_state_runtime. A module built from a name has no extension
definition or extension state.

Owned surface (stable C ABI names):

  PyModule_NewObject, PyModule_GetName, PyModule_GetNameObject, PyModule_GetFilename, PyModule_GetFilenameObject,
  PyModule_GetDict, PyModule_AddObject, PyModule_AddObjectRef, PyModule_Add, PyModule_AddType,
  PyModule_AddIntConstant, PyModule_AddStringConstant

Constants (inlined per the pcc-Python runtime-module contract):
  PY_EXC_TYPEERROR = 3, PY_EXC_RUNTIMEERROR = 7, PY_EXC_SYSTEMERROR = 64
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    define_global_i32,
    global_addr,
    global_load_ptr,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_ptr,
)

pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
PyType_Ready = extern("PyType_Ready", (c_ptr,), c_int32)
PyLong_FromLong = extern("PyLong_FromLong", (c_int64,), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
pcc_runtime_module_class = extern("pcc_runtime_module_class", (), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _runtime_error(message) -> None:
    py_raise_owned(py_exc_new(7, message))  # PY_EXC_RUNTIMEERROR (6 is AttributeError)


def _system_error(message) -> None:
    py_raise_owned(py_exc_new(64, message))  # PY_EXC_SYSTEMERROR


@c_abi_typed_export("PyModule_NewObject", "ptr", ("ptr",))
def PyModule_NewObject(name) -> c_ptr:
    if ptr_is_null(name):
        _system_error(cstr("NULL module name"))
        return null()
    cls = pcc_runtime_module_class()
    if ptr_is_null(cls):
        return null()
    module = py_instance_new(cls)
    if ptr_is_null(module):
        return null()
    none = global_load_ptr("py_None")
    if (
        py_obj_setattr(module, cstr("__name__"), name) != 0
        or py_obj_setattr(module, cstr("__doc__"), none) != 0
        or py_obj_setattr(module, cstr("__package__"), none) != 0
        or py_obj_setattr(module, cstr("__loader__"), none) != 0
        or py_obj_setattr(module, cstr("__spec__"), none) != 0
    ):
        py_decref(module)
        return null()
    return module


def _module_text(module, name, missing) -> c_ptr:
    """The string attribute ``name`` of a module, a new reference."""
    if ptr_is_null(module) or not py_isinstance(module, pcc_runtime_module_class()):
        _type_error(cstr("bad argument type for built-in operation"))
        return null()
    text = py_obj_getattr(module, name)
    if ptr_is_null(text) or not py_str_check(text):
        if not ptr_is_null(text):
            py_decref(text)
        py_clear_exception()
        _system_error(missing)
        return null()
    return text


def _module_text_utf8(text) -> c_ptr:
    if ptr_is_null(text):
        return null()
    # The module retains the text. The UTF-8 view lasts until it changes.
    data = PyUnicode_AsUTF8(text)
    py_decref(text)
    return data


@c_abi_typed_export("PyModule_GetNameObject", "ptr", ("ptr",))
def PyModule_GetNameObject(module) -> c_ptr:
    return _module_text(module, cstr("__name__"), cstr("nameless module"))


@c_abi_typed_export("PyModule_GetName", "ptr", ("ptr",))
def PyModule_GetName(module) -> c_ptr:
    return _module_text_utf8(PyModule_GetNameObject(module))


@c_abi_typed_export("PyModule_GetFilenameObject", "ptr", ("ptr",))
def PyModule_GetFilenameObject(module) -> c_ptr:
    return _module_text(module, cstr("__file__"), cstr("module filename missing"))


@c_abi_typed_export("PyModule_GetFilename", "ptr", ("ptr",))
def PyModule_GetFilename(module) -> c_ptr:
    return _module_text_utf8(PyModule_GetFilenameObject(module))


@c_abi_typed_export("PyModule_GetDict", "ptr", ("ptr",))
def PyModule_GetDict(module) -> c_ptr:
    if ptr_is_null(module):
        _type_error(cstr("NULL module"))
        return null()
    dict_obj = py_obj_getattr(module, cstr("__dict__"))
    if ptr_is_null(dict_obj):
        _type_error(cstr("expected module object"))
        return null()
    # py_obj_getattr returns owned; CPython PyModule_GetDict returns borrowed.
    py_decref(dict_obj)
    return dict_obj


@c_abi_typed_export("PyModule_AddObject", "i32", ("ptr", "ptr", "ptr"))
def PyModule_AddObject(module, name, value) -> int:
    if ptr_is_null(module) or ptr_is_null(name) or ptr_is_null(value):
        _runtime_error(cstr("invalid PyModule_AddObject call"))
        return -1
    rc = py_obj_setattr(module, name, pcc_capi_type_to_value(value))
    if rc != 0:
        return -1
    py_decref(value)
    return 0


@c_abi_typed_export("PyModule_AddObjectRef", "i32", ("ptr", "ptr", "ptr"))
def PyModule_AddObjectRef(module, name, value) -> int:
    if ptr_is_null(value):
        if py_err_occurred() == 0:
            _system_error(
                cstr("PyModule_AddObjectRef must be called with an exception raised if value is NULL")
            )
        return -1
    py_incref(value)
    rc = PyModule_AddObject(module, name, value)
    if rc != 0:
        py_decref(value)
    return rc


@c_abi_typed_export("PyModule_Add", "i32", ("ptr", "ptr", "ptr"))
def PyModule_Add(module, name, value) -> int:
    rc = PyModule_AddObjectRef(module, name, value)
    if not ptr_is_null(value):
        py_decref(value)
    return rc


@c_abi_typed_export("PyModule_AddType", "i32", ("ptr", "ptr"))
def PyModule_AddType(module, type_obj) -> int:
    if PyType_Ready(type_obj) < 0:
        return -1
    # The last dotted part of tp_name.
    name = load_ptr(type_obj, 32)
    at: int = 0
    while load_i8(load_ptr(type_obj, 32), at) != 0:
        at += 1
        if load_i8(load_ptr(type_obj, 32), at - 1) == 46:  # '.'
            name = ptr_add(load_ptr(type_obj, 32), at)
    return PyModule_AddObjectRef(module, name, type_obj)


@c_abi_typed_export("PyModule_AddIntConstant", "i32", ("ptr", "ptr", "long"))
def PyModule_AddIntConstant(module, name, value: int) -> int:
    obj = PyLong_FromLong(value)
    if ptr_is_null(obj):
        return -1
    return PyModule_AddObject(module, name, obj)


@c_abi_typed_export("PyModule_AddStringConstant", "i32", ("ptr", "ptr", "ptr"))
def PyModule_AddStringConstant(module, name, value) -> int:
    if ptr_is_null(value):
        value = cstr("")
    obj = PyUnicode_FromString(value)
    if ptr_is_null(obj):
        return -1
    return PyModule_AddObject(module, name, obj)


# --- PyModuleDef_Init / pcc_capi_is_moduledef ------------------------

define_global_i32("pcc_capi_moduledef_marker", 0)


@c_abi_typed_export("PyModuleDef_Init", "ptr", ("ptr",))
def PyModuleDef_Init(def_obj) -> c_ptr:
    if ptr_is_null(def_obj):
        return null()
    store_ptr(def_obj, 0, global_addr("pcc_capi_moduledef_marker"))
    return def_obj


@c_abi_typed_export("pcc_capi_is_moduledef", "i32", ("ptr",))
def pcc_capi_is_moduledef(o) -> int:
    if ptr_is_null(o):
        return 0
    if ptr_eq(load_ptr(o, 0), global_addr("pcc_capi_moduledef_marker")):
        return 1
    return 0
