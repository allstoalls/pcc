"""pcc-Python owners for the module-state registry and heap-type surface.

Replaces the PccCapiModuleStateNode registry + PyModule_Create2/GetState +
PyType_FromSpec/FromModuleAndSpec/GetModule/GetModuleByDef block of
the removed py_capi_shim.c.  The registry is a singly-linked list of 40-byte nodes
(module@0, def@8, state@16, next@24, attached@32) rooted at a global pointer.
Every PyModule_Create2 module has a node, so its def is known (CPython's
md_def); state is NULL when m_size <= 0.  attached marks the module the
loader finished single-phase init for, which PyState_FindModule returns.
Records stay allocated. A reader acquires one head and follows immutable
links. Loader attachment is published separately after initialization.

PyModuleDef layout (pcc fake_libc Python.h shape, NOT CPython's):
PyModuleDef_Base is 32 bytes {ob_base@0, m_init@8, m_index@16, m_copy@24},
then m_name@32, m_doc@40, m_size@48, m_methods@56, m_slots@64,
m_traverse@72, m_clear@80, m_free@88.
PyType_Spec: name@0, basicsize@8, itemsize@12, flags@16, slots@24.
PyType_Slot: slot@0, pfunc@8.

Py_tp_* slot constants (fake-libc Python.h values):
  Py_tp_base=0, Py_tp_dealloc=1, Py_tp_repr=2, Py_tp_hash=4, Py_tp_call=5,
  Py_tp_str=6, Py_tp_getattro=7, Py_tp_setattro=8, Py_tp_iter=17,
  Py_tp_iternext=18, Py_tp_descr_get=19, Py_tp_init=26, Py_tp_new=27,
  Py_tp_doc=32, Py_tp_clear=16, Py_tp_richcompare=14, Py_tp_traverse=15,
  Py_tp_members=33, Py_tp_getset=34

Owned surface (stable C ABI names):

  pcc_capi_register_module_state, pcc_capi_find_module_state,
  pcc_capi_state_attach_module,
  PyModule_Create2, PyModule_GetState, PyModule_GetDef, PyState_FindModule,
  pcc_capi_module_add_contents, PyType_FromModuleAndSpec, PyType_GetModule,
  PyType_GetModuleState, pcc_capi_type_attach_module, pcc_capi_type_module
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_CEXT_TAG_BASE,
)
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import PY_TYPE_MODULE
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i32,
    atomic_load_i64,
    atomic_store_i64,
    call_i64_ptr3,
    call_void_ptr2,
    cstr,
    define_global_ptr_null,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_ptr,
    strlen,
)

pcc_extension_call_i32_ptr1 = extern("pcc_extension_call_i32_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_ptr2 = extern("pcc_extension_call_ptr2", (c_ptr, c_ptr, c_ptr), c_ptr)

py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
pcc_runtime_module_class = extern("pcc_runtime_module_class", (), c_ptr)
PyMem_Calloc = extern("PyMem_Calloc", (c_int64, c_int64), c_ptr)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)
PyType_FromSpecWithBases = extern("PyType_FromSpecWithBases", (c_ptr, c_ptr), c_ptr)
pcc_capi_type_spec_meta = extern("pcc_capi_type_spec_meta", (c_ptr, c_ptr, c_ptr), c_ptr)
PyType_Ready = extern("PyType_Ready", (c_ptr,), c_int32)
PyType_GenericNew = extern("PyType_GenericNew", (c_ptr, c_ptr), c_ptr)
PyType_GenericAlloc = extern("PyType_GenericAlloc", (c_ptr, c_int64), c_ptr)
pcc_capi_cext_tag_for = extern("pcc_capi_cext_tag_for", (c_ptr,), c_int32)
pcc_capi_cext_type_module_slot = extern("pcc_capi_cext_type_module_slot", (c_int64,), c_ptr)
pcc_capi_method_func_new = extern("pcc_capi_method_func_new", (c_ptr, c_ptr), c_ptr)
PyModule_NewObject = extern("PyModule_NewObject", (c_ptr,), c_ptr)
pcc_capi_module_definition = extern("pcc_capi_module_definition", (c_ptr,), c_ptr)
pcc_capi_system_error_from = extern("pcc_capi_system_error_from", (c_ptr,), c_void)
pcc_capi_join_parts = extern("pcc_capi_join_parts", (c_ptr, c_ptr, c_int64), c_void)
PyErr_GetRaisedException = extern("PyErr_GetRaisedException", (), c_ptr)
PyErr_SetRaisedException = extern("PyErr_SetRaisedException", (c_ptr,), c_void)
PyObject_Repr = extern("PyObject_Repr", (c_ptr,), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr
)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)

define_global_ptr_null("pcc_capi_module_states")
# The module that said during its single-phase initialization that it needs no
# GIL.
define_global_ptr_null("pcc_capi_module_without_gil")

# ABI slot offsets and tag values stay literal at their use sites. Library
# modules do not execute module initialization, so top-level numeric constants
# would otherwise become zero-initialized ``.modvar.`` globals.


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _runtime_error(message) -> None:
    py_raise_owned(py_exc_new(7, message))  # PY_EXC_RUNTIMEERROR (6 is AttributeError)


def _system_error(message) -> None:
    py_raise_owned(py_exc_new(64, message))  # PY_EXC_SYSTEMERROR


@c_abi_typed_export("pcc_capi_find_module_state", "ptr", ("ptr",))
def pcc_capi_find_module_state(module) -> c_ptr:
    head = global_addr("pcc_capi_module_states")
    node = int_to_ptr(atomic_load_i64(head, 0, "acquire"))
    while not ptr_is_null(node):
        if ptr_eq(load_ptr(node, 0), module):
            return node
        node = load_ptr(node, 24)
    return null()


@c_abi_typed_export("pcc_capi_register_module_state", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_register_module_state(module, def_obj, state) -> int:
    node = PyMem_Calloc(1, 40)  # module, def, state, next, attached: five 8-byte words
    if ptr_is_null(node):
        return -1
    store_ptr(node, 0, module)
    store_ptr(node, 8, def_obj)
    store_ptr(node, 16, state)
    head = global_addr("pcc_capi_module_states")
    # A concurrent registration may have completed after we read the
    # head. Keep the same unpublished record and relink it on contention.
    previous: int = atomic_load_i64(head, 0, "acquire")
    while True:
        store_ptr(node, 24, int_to_ptr(previous))
        observed: int = atomic_cas_i64(head, 0, previous, ptr_to_int(node), "acq_rel", "acquire")
        if observed == previous:
            return 0
        previous = observed


@c_abi_typed_export("PyModule_GetState", "ptr", ("ptr",))
def PyModule_GetState(module) -> c_ptr:
    node = pcc_capi_find_module_state(module)
    if ptr_is_null(node):
        return null()
    return load_ptr(node, 16)


@c_abi_typed_export("PyModule_GetDef", "ptr", ("ptr",))
def PyModule_GetDef(module) -> c_ptr:
    # NULL, without an exception, for a module no PyModuleDef created.
    return pcc_capi_module_definition(module)


@c_abi_typed_export("pcc_capi_state_attach_module", "void", ("ptr",))
def pcc_capi_state_attach_module(module) -> None:
    # CPython's _PyState_AddModule after a single-phase PyInit returns.
    node = pcc_capi_find_module_state(module)
    if not ptr_is_null(node):
        atomic_store_i64(node, 32, 1, "release")  # attached


@c_abi_typed_export("PyState_FindModule", "ptr", ("ptr",))
def PyState_FindModule(def_obj) -> c_ptr:
    # Borrowed; NULL without an exception until the loader attaches the
    # module, and always for a multi-phase def (m_slots@64 set).
    if ptr_is_null(def_obj) or not ptr_is_null(load_ptr(def_obj, 64)):
        return null()
    head = global_addr("pcc_capi_module_states")
    node = int_to_ptr(atomic_load_i64(head, 0, "acquire"))
    while not ptr_is_null(node):
        if ptr_eq(load_ptr(node, 8), def_obj) and atomic_load_i64(node, 32, "acquire") != 0:
            return load_ptr(node, 0)
        node = load_ptr(node, 24)
    return null()


@c_abi_typed_export("PyModule_Create2", "ptr", ("ptr", "i32"))
def PyModule_Create2(def_obj, api_version: int) -> c_ptr:
    # PyModuleDef layout is pcc's fake_libc Python.h shape, NOT CPython's:
    # m_base = {ob_base@0, m_init@8, m_index@16, m_copy@24} (32 bytes), then
    # m_name@32, m_doc@40, m_size@48, m_methods@56, m_slots@64,
    # m_traverse@72, m_clear@80, m_free@88. Reading CPython offsets here
    # rejected numpy's _multiarray_umath def as "invalid module definition"
    # (offset 8 is m_init, NULL in static defs).
    if ptr_is_null(def_obj) or ptr_is_null(load_ptr(def_obj, 32)):  # m_name
        _runtime_error(cstr("invalid module definition"))
        return null()
    m_name = load_ptr(def_obj, 32)
    name = py_str_new(m_name, strlen(m_name))
    if ptr_is_null(name):
        return null()
    module = PyModule_NewObject(name)
    py_decref(name)
    if ptr_is_null(module):
        return null()
    return _attach_definition(module, def_obj)


def _attach_definition(module, def_obj) -> c_ptr:
    """Give ``module`` (consumed on failure) the state, functions and
    docstring of its definition."""
    m_size: int = load_i64(def_obj, 48)
    state = null()
    if m_size > 0:
        state = PyMem_Calloc(1, m_size)
        if ptr_is_null(state):
            py_decref(module)
            PyErr_NoMemory()
            return null()
    if pcc_capi_register_module_state(module, def_obj, state) != 0:
        if not ptr_is_null(state):
            PyMem_Free(state)
        py_decref(module)
        PyErr_NoMemory()
        return null()
    pcc_capi_module_add_contents(module, load_ptr(def_obj, 56), load_ptr(def_obj, 40))
    return module


@c_abi_typed_export("pcc_capi_module_add_contents", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_module_add_contents(module, method, doc) -> int:
    """Give a module the functions of a PyMethodDef array and a docstring,
    either of them possibly NULL. 0, or -1 with an exception."""
    while not ptr_is_null(method) and not ptr_is_null(load_ptr(method, 0)):
        fn = pcc_capi_method_func_new(module, method)
        if not ptr_is_null(fn):
            py_instance_setattr(module, load_ptr(method, 0), fn)
            py_decref(fn)
        method = ptr_add(method, 32)  # sizeof(PyMethodDef)
    if not ptr_is_null(doc):
        text = py_str_new(doc, strlen(doc))
        if not ptr_is_null(text):
            py_instance_setattr(module, cstr("__doc__"), text)
            py_decref(text)
    return -1 if py_err_occurred() != 0 else 0


@c_abi_typed_export("pcc_capi_generic_new_proxy", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_generic_new_proxy(type_obj, args, kwds) -> c_ptr:
    return PyType_GenericAlloc(type_obj, 0)


@c_abi_typed_export("PyType_FromModuleAndSpec", "ptr", ("ptr", "ptr", "ptr"))
def PyType_FromModuleAndSpec(module, spec, bases) -> c_ptr:
    if ptr_is_null(module):
        _type_error(cstr("NULL module for heap type"))
        return null()
    return _attach_type_module(PyType_FromSpecWithBases(spec, bases), module)


@c_abi_typed_export("PyType_FromMetaclass", "ptr", ("ptr", "ptr", "ptr", "ptr"))
def PyType_FromMetaclass(metaclass, module, spec, bases) -> c_ptr:
    type_obj = pcc_capi_type_spec_meta(spec, bases, metaclass)
    if ptr_is_null(module):
        return type_obj
    return _attach_type_module(type_obj, module)


@c_abi_typed_export("pcc_capi_type_attach_module", "ptr", ("ptr", "ptr"))
def _attach_type_module(type_obj, module) -> c_ptr:
    if ptr_is_null(type_obj):
        return null()
    # PyType_Ready keeps the cext tag in tp_version_tag, as PyType_GetModule
    # reads it; offset 8 of a type object holds PY_TYPE_NONE.
    tag: int = atomic_load_i32(type_obj, 392, "acquire")
    slot = pcc_capi_cext_type_module_slot(tag - (PY_TYPE_CEXT_TAG_BASE))
    if ptr_is_null(slot):
        _runtime_error(cstr("heap type registry exhausted"))
        return null()
    # Type registration precedes module association. The tag alone
    # cannot publish the owning reference taken here.
    py_incref(module)
    atomic_store_i64(slot, 0, ptr_to_int(module), "release")
    return type_obj


@c_abi_typed_export("pcc_capi_type_module", "ptr", ("ptr",))
def pcc_capi_type_module(type_obj) -> c_ptr:
    """BORROW the module that C code gave a type, or NULL."""
    if ptr_is_null(type_obj):
        return null()
    offset: int = atomic_load_i32(type_obj, 392, "acquire") - (PY_TYPE_CEXT_TAG_BASE)
    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    if offset < 0 or offset >= count:
        return null()
    slot = pcc_capi_cext_type_module_slot(offset)
    if ptr_is_null(slot):
        return null()
    return int_to_ptr(atomic_load_i64(slot, 0, "acquire"))


@c_abi_typed_export("PyType_GetModule", "ptr", ("ptr",))
def PyType_GetModule(type_obj) -> c_ptr:
    module = pcc_capi_type_module(type_obj)
    if ptr_is_null(module):
        _type_error(cstr("type has no associated module"))
    return module


@c_abi_typed_export("PyType_GetModuleState", "ptr", ("ptr",))
def PyType_GetModuleState(type_obj) -> c_ptr:
    module = PyType_GetModule(type_obj)
    if ptr_is_null(module):
        return null()
    return PyModule_GetState(module)


# --- module loader exec slots -----------------------------------------


def _set_spec_value(spec, name, value) -> int:
    """Store ``value``, consumed; -1 with an exception."""
    if ptr_is_null(value):
        return -1
    py_instance_setattr(spec, name, value)
    py_decref(value)
    return 0 if py_err_occurred() == 0 else -1


def _none_reference() -> c_ptr:
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _parent_length(name) -> int:
    """The length of the package part of a dotted module name."""
    index: int = strlen(name) - 1
    while index > 0:
        if load_i8(name, index) == 46:
            return index
        index -= 1
    return 0


define_global_ptr_null("pcc_capi_module_spec_class")


@c_abi_typed_export("pcc_capi_module_spec", "ptr", ("ptr", "ptr"))
def _module_spec(name, path) -> c_ptr:
    """NEW object with the attributes of importlib's ModuleSpec that a
    module's Py_mod_create function reads."""
    cls = global_load_ptr("pcc_capi_module_spec_class")
    if ptr_is_null(cls):
        cls = py_class_new_builtin(cstr("ModuleSpec"), null(), 0, null(), 0)
        if ptr_is_null(cls):
            return null()
        global_store_ptr("pcc_capi_module_spec_class", cls)
    spec = py_instance_new(cls)
    if ptr_is_null(spec):
        return null()
    origin = null()
    if ptr_is_null(path):
        origin = _none_reference()
    else:
        origin = py_str_new(path, strlen(path))
    if (
        _set_spec_value(spec, cstr("name"), py_str_new(name, strlen(name))) != 0
        or _set_spec_value(spec, cstr("parent"), py_str_new(name, _parent_length(name))) != 0
        or _set_spec_value(spec, cstr("loader"), _none_reference()) != 0
        or _set_spec_value(spec, cstr("submodule_search_locations"), _none_reference()) != 0
    ):
        py_decref(origin)
        py_decref(spec)
        return null()
    if _set_spec_value(spec, cstr("origin"), origin) != 0:
        py_decref(spec)
        return null()
    return spec


def _module_create_function(def_obj) -> c_ptr:
    slot = load_ptr(def_obj, 64)  # m_slots
    while not ptr_is_null(slot) and load_i32(slot, 0) != 0:
        if load_i32(slot, 0) == 1 or load_i32(slot, 0) == 84:  # Py_mod_create
            return load_ptr(slot, 8)
        slot = ptr_add(slot, 16)
    return null()


@c_abi_typed_export("pcc_capi_module_from_def", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_module_from_def(def_as_obj, name, spec) -> c_ptr:
    """Borrow the importer's spec for Py_mod_create. Direct callers without
    a spec use the definition's own name and have no file origin."""
    if ptr_is_null(def_as_obj):
        return null()
    if ptr_is_null(name):
        name = load_ptr(def_as_obj, 32)
        if ptr_is_null(name):
            _runtime_error(cstr("invalid module definition"))
            return null()
    create = _module_create_function(def_as_obj)
    if ptr_is_null(create):
        text = py_str_new(name, strlen(name))
        if ptr_is_null(text):
            return null()
        module = PyModule_NewObject(text)
        py_decref(text)
    else:
        if ptr_is_null(spec):
            local_spec = _module_spec(name, null())
            if ptr_is_null(local_spec):
                return null()
            module = pcc_extension_call_ptr2(create, local_spec, def_as_obj)
            py_decref(local_spec)
        else:
            module = pcc_extension_call_ptr2(create, spec, def_as_obj)
        if ptr_is_null(module) and py_err_occurred() == 0:
            _system_error(cstr("creation of the module failed without setting an exception"))
        elif not ptr_is_null(module) and py_isinstance(module, pcc_runtime_module_class()) == 0:
            # Any object may stand for a module; it has no module state.
            return module
    if ptr_is_null(module):
        return null()
    return _attach_definition(module, def_as_obj)


def _exec_error(module, before, after) -> None:
    """SystemError about a Py_mod_exec function, caused by the exception that
    is set, if any. The text names the module as its repr does."""
    pending = PyErr_GetRaisedException()
    shown = PyObject_Repr(module)
    parts = stack_alloc(24)
    store_ptr(parts, 0, before)
    store_ptr(parts, 8, cstr("the module"))
    store_ptr(parts, 16, after)
    if not ptr_is_null(shown):
        store_ptr(parts, 8, PyUnicode_AsUTF8(shown))
    PyErr_SetRaisedException(pending)
    message = stack_alloc(1024)
    pcc_capi_join_parts(message, parts, 3)
    pcc_capi_system_error_from(message)
    if not ptr_is_null(shown):
        py_decref(shown)


pcc_extension_lock_need = extern("pcc_extension_lock_need", (), c_void)
PyErr_BadInternalCall = extern("PyErr_BadInternalCall", (), c_void)


def _needs_lock(slot) -> int:
    """Whether the module leaves out Py_mod_gil = Py_MOD_GIL_NOT_USED."""
    while not ptr_is_null(slot) and load_i32(slot, 0) != 0:
        if (load_i32(slot, 0) == 4 or load_i32(slot, 0) == 87) and ptr_to_int(load_ptr(slot, 8)) == 1:
            return 0
        slot = ptr_add(slot, 16)
    return 1


@c_abi_typed_export("PyUnstable_Module_SetGIL", "i32", ("ptr", "ptr"))
def PyUnstable_Module_SetGIL(module, gil) -> int:
    """For single-phase initialization, which has no slots."""
    if ptr_is_null(module) or is_tagged_int(module) or load_i32(module, 8) != PY_TYPE_MODULE:
        PyErr_BadInternalCall()
        return -1
    global_store_ptr("pcc_capi_module_without_gil", module if ptr_to_int(gil) == 1 else null())
    return 0


@c_abi_typed_export("pcc_capi_module_single_phase_done", "void", ("ptr",))
def pcc_capi_module_single_phase_done(module) -> None:
    if ptr_eq(global_load_ptr("pcc_capi_module_without_gil"), module) == 0:
        pcc_extension_lock_need()
    global_store_ptr("pcc_capi_module_without_gil", null())


@c_abi_typed_export("pcc_capi_module_run_exec_slots", "i32", ("ptr", "ptr"))
def pcc_capi_module_run_exec_slots(def_as_obj, module) -> int:
    if ptr_is_null(def_as_obj) or ptr_is_null(module):
        return -1
    slots = load_ptr(def_as_obj, 64)  # m_slots (m_doc is @40; see layout above)
    if _needs_lock(slots) != 0:
        pcc_extension_lock_need()
    slot = slots
    while not ptr_is_null(slot) and load_i32(slot, 0) != 0:
        slot_id: int = load_i32(slot, 0)
        value = load_ptr(slot, 8)
        if (slot_id == 2 or slot_id == 85) and not ptr_is_null(value):  # Py_mod_exec
            result: int = pcc_extension_call_i32_ptr1(value, module)
            if result != 0 and py_err_occurred() != 0:
                return -1
            if result != 0:
                _exec_error(module, cstr("execution of "), cstr(" failed without setting an exception"))
                return -1
            if py_err_occurred() != 0:
                _exec_error(module, cstr("execution of module "), cstr(" raised unreported exception"))
                return -1
        slot = ptr_add(slot, 16)  # sizeof(PyModuleDef_Slot)
    return 0


@c_abi_typed_export("pcc_capi_module_exec", "ptr", ("ptr",))
def pcc_capi_module_exec(def_as_obj) -> c_ptr:
    module = pcc_capi_module_from_def(def_as_obj, null(), null())
    if ptr_is_null(module):
        return null()
    if pcc_capi_module_run_exec_slots(def_as_obj, module) != 0:
        py_decref(module)
        return null()
    return module


@c_abi_typed_export("pcc_capi_visit_module_state_ref", "i32", ("ptr", "ptr"))
def pcc_capi_visit_module_state_ref(obj, arg) -> int:
    if ptr_is_null(obj):
        return 0
    if not ptr_is_null(arg):
        visit = load_ptr(arg, 0)
        ctx = load_ptr(arg, 8)
        if not ptr_is_null(visit):
            call_void_ptr2(visit, obj, ctx)
    return 0


# --- pcc_capi_visit_extension_module_state_roots ---------------------

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_visit_extension_module_state_roots", "void", ("ptr", "ptr"))
def pcc_capi_visit_extension_module_state_roots(visit, ctx) -> None:
    if ptr_is_null(visit):
        return
    head = global_addr("pcc_capi_module_states")
    node = int_to_ptr(atomic_load_i64(head, 0, "acquire"))
    while not ptr_is_null(node):
        module = load_ptr(node, 0)
        if not ptr_is_null(module):
            call_void_ptr2(visit, module, ctx)
        def_obj = load_ptr(node, 8)
        if not ptr_is_null(def_obj):
            m_traverse = load_ptr(def_obj, 72)  # PyModuleDef.m_traverse
            if load_i64(def_obj, 48) > 0 and ptr_is_null(load_ptr(node, 16)):
                m_traverse = null()  # The state of a module from slots is there once PyModule_Exec made it.
            if not ptr_is_null(m_traverse):
                # traverse(module, pcc_capi_visit_module_state_ref, &visit_ctx)
                visit_ctx = stack_alloc(16)
                store_ptr(visit_ctx, 0, visit)
                store_ptr(visit_ctx, 8, ctx)
                call_i64_ptr3(
                    m_traverse,
                    module,
                    function_addr("pcc_capi_visit_module_state_ref"),
                    visit_ctx,
                )
        node = load_ptr(node, 24)
