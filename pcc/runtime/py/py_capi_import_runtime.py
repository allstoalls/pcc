"""pcc-Python owners for the no-libpython C-API import surface.

Replaces the PyImport_* block of the removed py_capi_shim.c.  Delegates to the migrated
extension/compiled-module loaders (py_extension_loader_runtime /
py_compiled_module_runtime) and to PyUnicode_AsUTF8.

Owned surface (stable C ABI names):

  PyImport_ImportModule, PyImport_ReloadModule, PyImport_Import, PyImport_ImportModuleLevel,
  PyImport_ImportModuleLevelObject, PyImport_GetModuleDict, PyImport_GetModule,
  PyImport_AddModuleRef, PyImport_AddModule, py_builtin_import

and what an import statement needs beyond its linked module: a module that
only the import system finds, and a replaced ``builtins.__import__``.

Constants (inlined per the pcc-Python runtime-module contract):
  PY_EXC_RUNTIMEERROR = 7, PY_EXC_TYPEERROR = 3, PY_EXC_VALUEERROR = 2,
  PY_EXC_MODULENOTFOUNDERROR = 21
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_TYPE_DICT,
    PY_TYPE_STR,
)

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_long, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i64,
    atomic_store_i64,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    load_i8,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_i64,
    store_ptr,
    strlen,
)

py_native_extension_import_by_name = extern(
    "py_native_extension_import_by_name", (c_ptr,), c_ptr
)
py_compiled_module_import_by_name = extern(
    "py_compiled_module_import_by_name", (c_ptr,), c_ptr
)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
py_import_system_started = extern("py_import_system_started", (), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyUnicode_FromStringAndSize = extern("PyUnicode_FromStringAndSize", (c_ptr, c_int64), c_ptr)
pcc_runtime_module_class = extern("pcc_runtime_module_class", (), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)

# C ABI version advertised in Python.h. Cython compares the linked runtime
# with the headers it compiled against, independently of the host interpreter.
_CAPI_VERSION = 0x030E00F0
define_global_i64("Py_Version", _CAPI_VERSION)

# What a C extension gets for PyImport_ImportModule("sys").  pcc lowers a
# Python `import sys` to the attributes it reads, so there is no sys module
# object for C to import; this one carries the attributes C extensions read
# (protobuf's upb reads sys.hexversion).  Made once and kept.
define_global_ptr_null("pcc_capi_sys_module")


def _set_module_value(module, name, value) -> int:
    if ptr_is_null(value):
        return -1
    py_instance_setattr(module, name, value)
    py_decref(value)
    return 0


def _capi_sys_module() -> c_ptr:
    module = global_load_ptr("pcc_capi_sys_module")
    if not ptr_is_null(module):
        py_incref(module)
        return module
    cls = pcc_runtime_module_class()
    if ptr_is_null(cls):
        return null()
    module = py_instance_new(cls)
    if ptr_is_null(module):
        return null()
    if (
        _set_module_value(module, cstr("__name__"), PyUnicode_FromString(cstr("sys"))) != 0
        # PY_VERSION_HEX of the Python.h C extensions compile against.
        or _set_module_value(module, cstr("hexversion"), py_int_from_i64(_CAPI_VERSION)) != 0
        or _set_module_value(module, cstr("maxsize"), py_int_from_i64(9223372036854775807)) != 0
        or _set_module_value(module, cstr("byteorder"), PyUnicode_FromString(cstr("little"))) != 0
    ):
        py_decref(module)
        return null()
    py_incref(module)  # the reference pcc_capi_sys_module keeps
    global_store_ptr("pcc_capi_sys_module", module)
    return module


def _cstr_is(text, expected) -> int:
    i: int = 0
    while True:
        a: int = load_i8(text, i)
        b: int = load_i8(expected, i)
        if a != b:
            return 0
        if a == 0:
            return 1
        i += 1


py_sys_modules = extern("py_sys_modules", (), c_ptr)
py_sys_modules_find = extern("py_sys_modules_find", (c_ptr,), c_ptr)
py_sys_modules_publish = extern("py_sys_modules_publish", (c_ptr, c_ptr), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
PyModule_NewObject = extern("PyModule_NewObject", (c_ptr,), c_ptr)


@c_abi_typed_export("PyImport_GetModuleDict", "ptr", ())
def PyImport_GetModuleDict() -> c_ptr:
    # The interpreter owns the cache for its lifetime. Return a borrowed view.
    modules = py_sys_modules()
    if not ptr_is_null(modules):
        py_decref(modules)
    return modules


@c_abi_typed_export("PyImport_GetModule", "ptr", ("ptr",))
def PyImport_GetModule(name) -> c_ptr:
    modules = PyImport_GetModuleDict()
    if ptr_is_null(modules):
        return null()
    return py_dict_get(modules, name)


@c_abi_typed_export("PyImport_AddModuleRef", "ptr", ("ptr",))
def PyImport_AddModuleRef(name) -> c_ptr:
    if ptr_is_null(name):
        py_raise_owned(py_exc_new(64, cstr("NULL module name")))
        return null()
    module = py_sys_modules_find(name)
    if not ptr_is_null(module):
        if py_isinstance(module, pcc_runtime_module_class()):
            return module
        py_decref(module)
    if py_err_occurred():
        return null()
    if _cstr_is(name, cstr("builtins")) != 0:
        # CPython imports builtins before any other module: an empty module
        # of that name never stands for it.
        module = py_linked_module_import(name)
        if not ptr_is_null(module) or py_err_occurred():
            return module
    key = PyUnicode_FromString(name)
    if ptr_is_null(key):
        return null()
    module = PyModule_NewObject(key)
    py_decref(key)
    if not ptr_is_null(module) and py_sys_modules_publish(name, module) != 0:
        py_decref(module)
        return null()
    return module


@c_abi_typed_export("PyImport_AddModule", "ptr", ("ptr",))
def PyImport_AddModule(name) -> c_ptr:
    module = PyImport_AddModuleRef(name)
    if not ptr_is_null(module):
        py_decref(module)
    return module


@c_abi_typed_export("PyImport_ImportModule", "ptr", ("ptr",))
def PyImport_ImportModule(name) -> c_ptr:
    if ptr_is_null(name) or load_i8(name, 0) == 0:
        py_raise_owned(py_exc_new(2, cstr("empty module name")))  # PY_EXC_VALUEERROR
        return null()
    module = _import_by_name(name)
    if ptr_is_null(module) and py_err_occurred() == 0 and _cstr_is(name, cstr("sys")) != 0:
        module = _capi_sys_module()
    if ptr_is_null(module) and py_err_occurred() == 0:
        _raise_not_found(name)
    return module


def _import_by_name(name) -> c_ptr:
    """NEW module, or NULL: with an exception unless nothing has the name."""
    if py_import_system_started() != 0:
        return py_compiled_module_import_by_name(name)
    module = py_native_extension_import_by_name(name)
    if ptr_is_null(module) and py_err_occurred() == 0:
        module = py_compiled_module_import_by_name(name)
    return module


# --- py_builtin_import ------------------------------------------------

py_type_of = extern("pcc_py_type_of", (c_ptr,), c_int64)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
PyMem_Malloc = extern("PyMem_Malloc", (c_int64,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
PyObject_CallOneArg = extern("PyObject_CallOneArg", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("PyImport_ReloadModule", "ptr", ("ptr",))
def PyImport_ReloadModule(module) -> c_ptr:
    """Let importlib validate the module, find its loader and re-execute it.

    Return its result directly. A loader can replace the sys.modules entry.
    """
    library = PyImport_ImportModule(cstr("importlib"))
    if ptr_is_null(library):
        return null()
    reload_function = py_obj_getattr(library, cstr("reload"))
    py_decref(library)
    if ptr_is_null(reload_function):
        return null()
    result = PyObject_CallOneArg(reload_function, module)
    py_decref(reload_function)
    return result


py_raise_module_not_found = extern("py_raise_module_not_found", (c_ptr, c_ptr), c_void)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
PyLong_AsLong = extern("PyLong_AsLong", (c_ptr,), c_long)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)
py_module_attr_store = extern("py_module_attr_store", (c_ptr, c_ptr, c_ptr), c_int64)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)


# Borrowed inputs are registered before owner-copy operations may park. Each
# owned slot owns its value, including NEW import results.
_IMPORT_NAME = 0
_IMPORT_FROMLIST = 1
_IMPORT_MODULE = 2
_IMPORT_TOP = 3
_IMPORT_ERROR = 4
_IMPORT_COUNT = 5

define_global_i32("pcc_capi_import_borrowed_map", -2)
define_global_i32("pcc_capi_import_owned_map", _IMPORT_COUNT)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)


def _import_copy_inputs(slots, borrowed) -> int:
    index: int = 0
    while index < 2:
        offset: int = index * C_POINTER_SIZE
        if pcc_gc_root_copy_borrowed(ptr_add(slots, offset), ptr_add(borrowed, offset)) < 0:
            py_runtime_error_if_unset(cstr("import"), cstr("argument owner copy failed"))
            return -1
        index = index + 1
    return 0


def _import_finish(slots, borrowed, keep: int) -> c_ptr:
    py_tls_exc_swap_slot(ptr_add(slots, _IMPORT_ERROR * C_POINTER_SIZE))
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, C_POINTER_SIZE, null())
    index: int = 0
    while index < _IMPORT_ERROR:
        if index != keep:
            pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())
        index = index + 1
    py_clear_exception()
    py_tls_exc_swap_slot(ptr_add(slots, _IMPORT_ERROR * C_POINTER_SIZE))
    if keep < 0:
        pcc_gc_frame_leave(slots)
        pcc_gc_frame_leave(borrowed)
        return null()
    result_slot = ptr_add(slots, keep * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result_slot)


def _module_attr(module, name) -> c_ptr:
    """NEW attribute, or NULL: with an exception unless it is just missing."""
    value = py_obj_getattr(module, name)
    if ptr_is_null(value) and py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0:
        py_clear_exception()
    return value


def _join_text(left, middle, right) -> c_ptr:
    """malloc'd ``left + middle + right``; NULL with MemoryError."""
    left_len: int = strlen(left)
    middle_len: int = strlen(middle)
    right_len: int = strlen(right)
    text = malloc(left_len + middle_len + right_len + 1)
    if ptr_is_null(text):
        py_raise_owned(py_exc_new(19, cstr("out of memory importing module")))
        return null()
    memcpy(text, left, left_len)
    memcpy(ptr_add(text, left_len), middle, middle_len)
    memcpy(ptr_add(text, left_len + middle_len), right, right_len)
    store_i8(text, left_len + middle_len + right_len, 0)
    return text


def _raise_not_found(name) -> None:
    """The error of a failed import of ``name``. CPython imports the packages
    of a dotted name first, so the error names the first one that is missing."""
    part = _join_text(name, cstr(""), cstr(""))
    if ptr_is_null(part):
        return
    index: int = 0
    while load_i8(name, index) != 0:
        if load_i8(name, index) == 46:
            store_i8(part, index, 0)
            package = _import_by_name(part)
            if ptr_is_null(package):
                if py_err_occurred() == 0:
                    py_raise_module_not_found(part, null())
                free(part)
                return
            search = _module_attr(package, cstr("__path__"))
            py_decref(package)
            if ptr_is_null(search):
                if py_err_occurred() == 0:
                    # A module that is no package fails at its first submodule.
                    child = _join_text(name, cstr(""), cstr(""))
                    if not ptr_is_null(child):
                        end: int = index + 1
                        while load_i8(name, end) != 0 and load_i8(name, end) != 46:
                            end += 1
                        store_i8(child, end, 0)
                        py_raise_module_not_found(child, part)
                        free(child)
                free(part)
                return
            py_decref(search)
            store_i8(part, index, 46)
        index += 1
    free(part)
    py_raise_module_not_found(name, null())


def _import_submodule(module, module_name, item) -> int:
    """Import ``module_name.item`` when ``module`` has no such attribute."""
    if is_tagged_int(item) or py_type_of(item) != PY_TYPE_STR:
        shown = py_obj_type_name(item)
        message = _join_text(cstr("Item in ``from list'' must be str, not "), py_str_utf8(shown), cstr(""))
        py_decref(shown)
        if not ptr_is_null(message):
            py_raise_owned(py_exc_new(3, message))
            free(message)
        return -1
    found = _module_attr(module, py_str_utf8(item))
    if not ptr_is_null(found):
        py_decref(found)
        return 0
    if py_err_occurred() != 0:
        return -1
    full = _join_text(module_name, cstr("."), py_str_utf8(item))
    if ptr_is_null(full):
        return -1
    child = _import_by_name(full)
    if ptr_is_null(child) and _names_missing_module(full) != 0:
        py_clear_exception()
    free(full)
    if ptr_is_null(child):
        # A name that is no submodule is the importing statement's error.
        return -1 if py_err_occurred() != 0 else 0
    py_decref(child)
    return 0


def _names_missing_module(name) -> int:
    """Whether the pending exception is that no finder has the module ``name``."""
    error = py_current_exception()
    if ptr_is_null(error) or py_exc_matches(error, py_exc_builtin_class(21)) == 0:
        return 0
    # An attribute is read with no exception pending.
    saved = stack_alloc(C_POINTER_SIZE)
    store_ptr(saved, 0, null())
    py_tls_exc_swap_slot(saved)
    missing = py_obj_getattr_maybe(load_ptr(saved, 0), cstr("name"))
    same: int = 0
    if not ptr_is_null(missing):
        if not is_tagged_int(missing) and py_type_of(missing) == PY_TYPE_STR:
            same = _cstr_is(py_str_utf8(missing), name)
        py_decref(missing)
    py_clear_exception()
    py_tls_exc_swap_slot(saved)
    return same


def _import_submodules(module, module_name, fromlist, star: int) -> int:
    """A package's submodules named by ``fromlist`` (_handle_fromlist)."""
    search = _module_attr(module, cstr("__path__"))
    if ptr_is_null(search):
        return -1 if py_err_occurred() != 0 else 0
    py_decref(search)
    names = py_list_new(0)
    if ptr_is_null(names):
        return -1
    py_list_extend(names, fromlist)
    status: int = 0
    if py_err_occurred() != 0:
        status = -1
    index: int = 0
    while status == 0 and index < py_list_len(names):
        item = py_list_get(names, index)
        if not is_tagged_int(item) and py_type_of(item) == PY_TYPE_STR and strcmp(py_str_utf8(item), cstr("*")) == 0:
            if star != 0:
                exported = _module_attr(module, cstr("__all__"))
                if not ptr_is_null(exported):
                    status = _import_submodules(module, module_name, exported, 0)
                    py_decref(exported)
                elif py_err_occurred() != 0:
                    status = -1
        else:
            status = _import_submodule(module, module_name, item)
        py_decref(item)
        index += 1
    py_decref(names)
    return status


def _globals_text(globals, name, message) -> c_ptr:
    """NEW str ``globals[name]``, or NULL: with TypeError when the value is
    neither None nor a str."""
    key = PyUnicode_FromString(name)
    if ptr_is_null(key):
        return null()
    value = py_dict_get(globals, key)
    py_decref(key)
    if ptr_is_null(value) or ptr_eq(value, global_load_ptr("py_None")):
        return null()
    if is_tagged_int(value) or py_type_of(value) != PY_TYPE_STR:
        if not is_tagged_int(value):
            py_decref(value)
        py_raise_owned(py_exc_new(3, message))
        return null()
    return value


def _last_dot(text, length: int) -> int:
    index: int = length - 1
    while index >= 0:
        if load_i8(text, index) == 46:
            return index
        index -= 1
    return -1


def _relative_import_name(name, globals, level: int) -> c_ptr:
    """malloc'd absolute name of a relative import (resolve_name)."""
    if ptr_is_null(globals) or is_tagged_int(globals) or py_type_of(globals) != PY_TYPE_DICT:
        if ptr_is_null(globals) or ptr_eq(globals, global_load_ptr("py_None")):
            py_raise_owned(py_exc_new(4, cstr("'__name__' not in globals")))
        else:
            py_raise_owned(py_exc_new(3, cstr("globals must be a dict or a frozendict")))
        return null()
    package = _globals_text(globals, cstr("__package__"), cstr("package must be a string"))
    if py_err_occurred() != 0:
        return null()
    length: int = 0
    if ptr_is_null(package):
        package = _globals_text(globals, cstr("__name__"), cstr("__name__ must be a string"))
        if ptr_is_null(package):
            if py_err_occurred() == 0:
                py_raise_owned(py_exc_new(4, cstr("'__name__' not in globals")))
            return null()
        length = py_str_byte_len(package)
        key = PyUnicode_FromString(cstr("__path__"))
        search = py_dict_get(globals, key)
        py_decref(key)
        if ptr_is_null(search):
            length = _last_dot(py_str_utf8(package), length)
        else:
            py_decref(search)
    else:
        length = py_str_byte_len(package)
    if length <= 0:
        py_decref(package)
        py_raise_owned(py_exc_new(20, cstr("attempted relative import with no known parent package")))
        return null()
    text = py_str_utf8(package)
    while level > 1:
        length = _last_dot(text, length)
        if length < 0:
            py_decref(package)
            py_raise_owned(py_exc_new(20, cstr("attempted relative import beyond top-level package")))
            return null()
        level -= 1
    base = malloc(length + 1)
    if ptr_is_null(base):
        py_decref(package)
        py_raise_owned(py_exc_new(19, cstr("out of memory importing module")))
        return null()
    memcpy(base, text, length)
    store_i8(base, length, 0)
    py_decref(package)
    if load_i8(name, 0) == 0:
        return base
    full = _join_text(base, cstr("."), name)
    free(base)
    return full


def _import_relative(name, globals, fromlist, level: int) -> c_ptr:
    if is_tagged_int(name) or py_type_of(name) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("module name must be a string")))
        return null()
    text = py_str_utf8(name)
    if ptr_is_null(text):
        return null()
    full = _relative_import_name(text, globals, level)
    if ptr_is_null(full):
        return null()
    wanted: int = 0
    if not ptr_is_null(fromlist) and not ptr_eq(fromlist, global_load_ptr("py_None")):
        wanted = py_obj_truthy(fromlist)
        if py_err_occurred() != 0:
            free(full)
            return null()
    names = fromlist
    if wanted == 0:
        # A list that names nothing yields the module instead of its top.
        names = py_tuple_new(1)
        star = PyUnicode_FromString(cstr("*"))
        py_tuple_set_item(names, 0, star)
        py_decref(star)
    full_name = PyUnicode_FromString(full)
    module = py_builtin_import(full_name, names)
    py_decref(full_name)
    if wanted == 0:
        py_decref(names)
        dot: int = _cstr_find_char(text, 46)
        if not ptr_is_null(module) and dot >= 0:
            # ``import``-style: the package that ``name`` starts with.
            py_decref(module)
            store_i8(full, strlen(full) - (strlen(text) - dot), 0)
            module = PyImport_ImportModule(full)
    free(full)
    return module


def _builtin_import_body(slots) -> int:
    name = load_ptr(slots, _IMPORT_NAME * C_POINTER_SIZE)
    if ptr_is_null(name) or is_tagged_int(name) or py_type_of(name) != PY_TYPE_STR:
        py_raise_owned(py_exc_new(3, cstr("module name must be a string")))
        return -1
    cname = py_str_utf8(name)
    if ptr_is_null(cname):
        return -1
    if py_str_byte_len(name) == 0:
        py_raise_owned(py_exc_new(2, cstr("Empty module name")))
        return -1
    if strlen(cname) != py_str_byte_len(name):
        py_raise_owned(py_exc_new(2, cstr("module name contains a null character")))
        return -1
    # The name's owning slot also keeps its borrowed UTF-8 buffer alive.
    store_ptr(slots, _IMPORT_MODULE * C_POINTER_SIZE, _import_by_name(cname))
    if ptr_is_null(load_ptr(slots, _IMPORT_MODULE * C_POINTER_SIZE)):
        if py_err_occurred() == 0:
            _raise_not_found(cname)
        return -1
    fromlist = load_ptr(slots, _IMPORT_FROMLIST * C_POINTER_SIZE)
    fromlist_count: int = 0
    if not ptr_is_null(fromlist) and not ptr_eq(fromlist, global_load_ptr("py_None")):
        fromlist_count = py_obj_len(fromlist)
        if fromlist_count < 0:
            return -1
    if fromlist_count > 0:
        if _import_submodules(load_ptr(slots, _IMPORT_MODULE * C_POINTER_SIZE), cname, fromlist, 1) != 0:
            return -1
        return _IMPORT_MODULE
    dot = _cstr_find_char(cname, 46)  # '.'
    if dot < 0:
        return _IMPORT_MODULE
    top_len: int = dot
    top_name = PyMem_Malloc(top_len + 1)
    if ptr_is_null(top_name):
        py_raise_owned(py_exc_new(19, cstr("out of memory importing module")))
        return -1
    memcpy(top_name, cname, top_len)
    store_i8(top_name, top_len, 0)
    store_ptr(slots, _IMPORT_TOP * C_POINTER_SIZE, PyImport_ImportModule(top_name))
    PyMem_Free(top_name)
    if ptr_is_null(load_ptr(slots, _IMPORT_TOP * C_POINTER_SIZE)):
        return -1
    return _IMPORT_TOP


def _import_with_roots(name, fromlist, builtin: int) -> c_ptr:
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, name)
    store_ptr(borrowed, C_POINTER_SIZE, fromlist)
    pcc_gc_frame_enter(global_addr("pcc_capi_import_borrowed_map"), borrowed)
    slots = stack_alloc(_IMPORT_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _IMPORT_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_capi_import_owned_map"), slots)
    keep: int = -1
    if _import_copy_inputs(slots, borrowed) == 0:
        if builtin != 0:
            keep = _builtin_import_body(slots)
        else:
            name = load_ptr(slots, _IMPORT_NAME * C_POINTER_SIZE)
            if ptr_is_null(name):
                py_raise_owned(py_exc_new(3, cstr("import name required")))
            else:
                cname = PyUnicode_AsUTF8(name)
                if not ptr_is_null(cname):
                    store_ptr(slots, _IMPORT_MODULE * C_POINTER_SIZE, PyImport_ImportModule(cname))
                    keep = _IMPORT_MODULE
    return _import_finish(slots, borrowed, keep)


@c_abi_typed_export("PyImport_Import", "ptr", ("ptr",))
def PyImport_Import(name) -> c_ptr:
    return _import_with_roots(name, null(), 0)


@c_abi_typed_export(
    "PyImport_ImportModuleLevel", "ptr", ("ptr", "ptr", "ptr", "ptr", "i32")
)
def PyImport_ImportModuleLevel(name, globals, locals, fromlist, level: int) -> c_ptr:
    if ptr_is_null(name):
        py_raise_owned(py_exc_new(2, cstr("Empty module name")))
        return null()
    name_obj = PyUnicode_FromString(name)
    if ptr_is_null(name_obj):
        return null()
    module = PyImport_ImportModuleLevelObject(name_obj, globals, locals, fromlist, level)
    py_decref(name_obj)
    return module


@c_abi_typed_export(
    "PyImport_ImportModuleLevelObject", "ptr", ("ptr", "ptr", "ptr", "ptr", "i32")
)
def PyImport_ImportModuleLevelObject(name, globals, locals, fromlist, level: int) -> c_ptr:
    # __import__(name, globals, locals, fromlist, level): with no fromlist a
    # dotted name returns its top-level package, as py_builtin_import does.
    if level < 0:
        py_raise_owned(py_exc_new(2, cstr("level must be >= 0")))  # ValueError
        return null()
    if level > 0:
        if ptr_is_null(name):
            py_raise_owned(py_exc_new(3, cstr("module name must be a string")))
            return null()
        return _import_relative(name, globals, fromlist, level)
    if ptr_is_null(name):
        py_raise_owned(py_exc_new(2, cstr("Empty module name")))  # ValueError
        return null()
    return py_builtin_import(name, fromlist)


@c_abi_typed_export("py_builtin_import", "ptr", ("ptr", "ptr"))
def py_builtin_import(name, fromlist) -> c_ptr:
    return _import_with_roots(name, fromlist, 1)


# --- import statements ---------------------------------------------------------
#
# The compiler binds the names of a linked module itself. It asks here for a
# module that the program does not have, which the import system may find, and,
# in a program that has the module builtins, for a replaced __import__.

define_global_i64("pcc_import_replaceable", 0)

_AT_MODULE_SCOPE = 256


def _import_state():
    """The namespace of the import system's own values; no module has the name."""
    return cstr("<import system>")


@c_abi_typed_export("py_import_set_original", "i32", ("ptr",))
def py_import_set_original(function) -> int:
    """The module builtins calls this with the ``__import__`` it starts with."""
    if py_module_attr_store(_import_state(), cstr("original_import"), function) != 0 or py_err_occurred() != 0:
        return -1
    atomic_store_i64(global_addr("pcc_import_replaceable"), 0, 1, "release")
    return 0


def _replacement() -> c_ptr:
    """NEW ``builtins.__import__`` when the program replaced it. NULL when it
    did not, or with an exception."""
    if atomic_load_i64(global_addr("pcc_import_replaceable"), 0, "acquire") == 0:
        return null()
    current = py_module_attr_get(cstr("builtins"), cstr("__import__"))
    if ptr_is_null(current):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(20, cstr("__import__ not found")))
        return null()
    original = py_module_attr_get(_import_state(), cstr("original_import"))
    if ptr_is_null(original):
        py_decref(current)
        return null()
    same: int = ptr_eq(original, current)
    py_decref(original)
    if same != 0:
        py_decref(current)
        return null()
    return current


def _names_of(fromlist) -> c_ptr:
    """NEW tuple of the lines of the C string ``fromlist``."""
    count: int = 1
    index: int = 0
    while load_i8(fromlist, index) != 0:
        if load_i8(fromlist, index) == 10:
            count += 1
        index += 1
    names = py_tuple_new(count)
    if ptr_is_null(names):
        return null()
    start: int = 0
    at: int = 0
    while at < count:
        end: int = start
        while load_i8(fromlist, end) != 0 and load_i8(fromlist, end) != 10:
            end += 1
        text = PyUnicode_FromStringAndSize(ptr_add(fromlist, start), end - start)
        if ptr_is_null(text):
            py_decref(names)
            return null()
        py_tuple_set_item(names, at, text)
        py_decref(text)
        start = end + 1
        at += 1
    return names


def _none() -> c_ptr:
    value = global_load_ptr("py_None")
    py_incref(value)
    return value


def _call_replacement(function, importer, name, fromlist, level: int) -> c_ptr:
    """``function(name, globals, locals, fromlist, level)`` as the statement in
    the module ``importer`` calls it. locals is None within a function."""
    arguments = py_tuple_new(5)
    if ptr_is_null(arguments):
        return null()
    scope = py_module_attrs_dict(importer, 1)
    position: int = 0
    while position < 5:
        if position == 0:
            value = PyUnicode_FromString(name)
        elif position == 1 or (position == 2 and level >= _AT_MODULE_SCOPE):
            value = scope
            py_incref(value)
        elif position == 3 and not ptr_is_null(fromlist):
            value = _names_of(fromlist)
        elif position == 4:
            value = py_int_from_i64(level & 255)
        else:
            value = _none()
        if ptr_is_null(value):
            py_decref(arguments)
            return null()
        py_tuple_set_item(arguments, position, value)
        py_decref(value)
        position += 1
    result = py_obj_call(function, arguments, null())
    py_decref(arguments)
    return result


@c_abi_typed_export("py_import_replaced", "ptr", ("ptr", "ptr", "ptr", "i64"))
def py_import_replaced(importer, name, fromlist, level: int) -> c_ptr:
    """NEW result of a replaced ``builtins.__import__`` for an import
    statement; NULL without an exception when it is the original one."""
    function = _replacement()
    if ptr_is_null(function):
        return null()
    result = _call_replacement(function, importer, name, fromlist, level)
    py_decref(function)
    return result


def _leaf_of(module, name) -> c_ptr:
    """NEW module that ``import name as other`` binds; takes ``module``, the
    package at the start of ``name``."""
    start: int = _cstr_find_char(name, 46)
    while start >= 0 and not ptr_is_null(module):
        part = _join_text(ptr_add(name, start + 1), cstr(""), cstr(""))
        if ptr_is_null(part):
            py_decref(module)
            return null()
        end: int = _cstr_find_char(part, 46)
        if end >= 0:
            store_i8(part, end, 0)
            start = start + 1 + end
        else:
            start = -1
        child = py_obj_getattr(module, part)
        py_decref(module)
        free(part)
        module = child
    return module


@c_abi_typed_export("py_import_unlinked", "ptr", ("ptr", "ptr", "ptr", "ptr", "i64", "i64"))
def py_import_unlinked(importer, name, absolute, fromlist, level: int, form: int) -> c_ptr:
    """NEW module that an import statement binds or reads, for a module that
    the program does not have. ``form`` is 0 for ``import a.b``, 1 for
    ``import a.b as c`` and 2 for ``from a.b import c``; ``name`` is the name
    as written and ``absolute`` the module's."""
    function = _replacement()
    if not ptr_is_null(function):
        module = _call_replacement(function, importer, name, fromlist, level)
        py_decref(function)
        if form == 1:
            module = _leaf_of(module, name)
        return module
    if py_err_occurred() != 0:
        return null()
    module = PyImport_ImportModule(absolute)
    if ptr_is_null(module):
        return null()
    dot: int = _cstr_find_char(absolute, 46)
    if form == 0 and dot >= 0:
        py_decref(module)
        top = _join_text(absolute, cstr(""), cstr(""))
        if ptr_is_null(top):
            return null()
        store_i8(top, dot, 0)
        module = PyImport_ImportModule(top)
        free(top)
    elif form == 2 and load_i8(fromlist, 0) == 42:
        # The submodules that __all__ names.
        names = _names_of(fromlist)
        status: int = -1
        if not ptr_is_null(names):
            status = _import_submodules(module, absolute, names, 1)
            py_decref(names)
        if status != 0:
            py_decref(module)
            return null()
    return module


@c_abi_typed_export("py_import_member", "ptr", ("ptr", "ptr"))
def py_import_member(module, name) -> c_ptr:
    """NEW value that ``from module import name`` binds: an attribute, or a
    submodule that the import system finds."""
    value = py_obj_getattr(module, name)
    if not ptr_is_null(value) or py_import_system_started() == 0:
        return value
    if py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) == 0:
        return null()
    py_clear_exception()
    package = _module_attr(module, cstr("__name__"))
    names = _names_of(name)
    if not ptr_is_null(package) and not ptr_is_null(names) and py_type_of(package) == PY_TYPE_STR:
        _import_submodules(module, py_str_utf8(package), names, 0)
    if not ptr_is_null(package):
        py_decref(package)
    if not ptr_is_null(names):
        py_decref(names)
    if py_err_occurred() != 0:
        return null()
    return py_obj_getattr(module, name)


@c_abi_typed_export("py_builtin_import_call", "ptr", ("ptr", "ptr", "ptr", "ptr", "ptr"))
def py_builtin_import_call(name, globals, locals, fromlist, level) -> c_ptr:
    """The call ``__import__(name, globals, locals, fromlist, level)``; the
    last arguments are NULL when the call does not pass them."""
    function = _replacement()
    if not ptr_is_null(function):
        given = stack_alloc(5 * C_POINTER_SIZE)
        store_ptr(given, 0, name)
        store_ptr(given, C_POINTER_SIZE, globals)
        store_ptr(given, 2 * C_POINTER_SIZE, locals)
        store_ptr(given, 3 * C_POINTER_SIZE, fromlist)
        store_ptr(given, 4 * C_POINTER_SIZE, level)
        count: int = 0
        while count < 5 and not ptr_is_null(load_ptr(given, count * C_POINTER_SIZE)):
            count += 1
        result = null()
        arguments = py_tuple_new(count)
        if not ptr_is_null(arguments):
            index: int = 0
            while index < count:
                py_tuple_set_item(arguments, index, load_ptr(given, index * C_POINTER_SIZE))
                index += 1
            result = py_obj_call(function, arguments, null())
            py_decref(arguments)
        py_decref(function)
        return result
    if py_err_occurred() != 0:
        return null()
    number: int = 0
    if not ptr_is_null(level):
        number = PyLong_AsLong(level)
        if number == -1 and py_err_occurred() != 0:
            return null()
    return PyImport_ImportModuleLevelObject(name, globals, locals, fromlist, number)


def _cstr_find_char(s, ch: int) -> int:
    i: int = 0
    while True:
        c: int = load_i8(s, i)
        if c == 0:
            return -1
        if c == ch:
            return i
        i += 1
