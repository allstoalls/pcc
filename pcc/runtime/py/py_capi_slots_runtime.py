"""Slot arrays of the C API, and what types and modules made from them offer.

A PySlot (PEP 820) is 16 bytes: sl_id@0 (u16), sl_flags@2 (u16), a reserved
word@4 and an 8-byte value@8. The flags are PySlot_OPTIONAL 1, PySlot_STATIC 2
and PySlot_INTPTR 4. The older PyType_Slot and PyModuleDef_Slot hold an int@0
and a pointer@8. All three number their slots alike; the older numbers 1 to 4
mean 84 to 87 (Py_mod_create ...) for a module and 88 to 91 (Py_bf_getbuffer
...) for a type.

pcc_capi_slots_gather checks an array and the arrays nested in it and collects
the values in a table of 1016 bytes: what is defined@0 (0 for
PyType_FromSlots, 1 for PyType_FromSpec, 2 for a module), its name@8, one
8-byte value@16 for each of the 111 slots, and one byte@904 for each slot that
occurred. The rules and messages are those of CPython 3.15's slots.

A module made from slots has a PyModuleDef that pcc allocates, 136 bytes: the
96 bytes of the struct, which begin with the address of
pcc_capi_slots_module_marker, the token@96, and two PyModuleDef_Slot@104 for
its Py_mod_exec. Its state is allocated by PyModule_Exec.

Owned surface (stable C ABI names):

  pcc_capi_slots_gather, pcc_capi_system_error_from,
  pcc_capi_type_size_error, pcc_capi_type_frozen_base,
  pcc_capi_module_definition, pcc_capi_module_run_slots, PyType_FromSlots, PyType_GetBaseByToken,
  PyType_GetModuleByToken, PyType_GetTypeDataSize, PyObject_GetTypeData,
  PyType_Freeze, PyABIInfo_Check, PyModule_FromSlotsAndSpec, PyModule_Exec,
  PyModule_ExecDef, PyModule_GetToken, PyModule_GetStateSize, and the
  functions with the suffix _DuringGC, which give borrowed references
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_store_i64,
    cstr,
    define_global_i64,
    global_addr,
    global_load_ptr,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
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

pcc_extension_call_ptr2 = extern("pcc_extension_call_ptr2", (c_ptr, c_ptr, c_ptr), c_ptr)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
pcc_runtime_module_class = extern("pcc_runtime_module_class", (), c_ptr)
pcc_capi_raise_type_named = extern("pcc_capi_raise_type_named", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
pcc_capi_is_type_object = extern("pcc_capi_is_type_object", (c_ptr,), c_int32)
pcc_capi_type_mro_at = extern("pcc_capi_type_mro_at", (c_ptr, c_int64), c_ptr)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_class_is_immutable = extern("pcc_class_is_immutable", (c_ptr,), c_int64)
PyType_GetFullyQualifiedName = extern("PyType_GetFullyQualifiedName", (c_ptr,), c_ptr)
pcc_capi_type_build = extern("pcc_capi_type_build", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_attach_module = extern("pcc_capi_type_attach_module", (c_ptr, c_ptr), c_ptr)
pcc_capi_type_module = extern("pcc_capi_type_module", (c_ptr,), c_ptr)
pcc_capi_find_module_state = extern("pcc_capi_find_module_state", (c_ptr,), c_ptr)
pcc_capi_register_module_state = extern("pcc_capi_register_module_state", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_module_run_exec_slots = extern("pcc_capi_module_run_exec_slots", (c_ptr, c_ptr), c_int32)
pcc_capi_module_add_contents = extern("pcc_capi_module_add_contents", (c_ptr, c_ptr, c_ptr), c_int32)
PyModule_NewObject = extern("PyModule_NewObject", (c_ptr,), c_ptr)
PyModule_GetState = extern("PyModule_GetState", (c_ptr,), c_ptr)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
PyErr_GetRaisedException = extern("PyErr_GetRaisedException", (), c_ptr)
PyErr_SetRaisedException = extern("PyErr_SetRaisedException", (c_ptr,), c_void)
PyException_SetCause = extern("PyException_SetCause", (c_ptr, c_ptr), c_void)
PyException_SetContext = extern("PyException_SetContext", (c_ptr, c_ptr), c_void)
PyMem_Calloc = extern("PyMem_Calloc", (c_int64, c_int64), c_ptr)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)
PyErr_WarnEx = extern("PyErr_WarnEx", (c_ptr, c_ptr, c_int64), c_int32)

# Its address marks the PyModuleDef of a module made from slots.
define_global_i64("pcc_capi_slots_module_marker", 0)

# Library modules run no module initialization, so exception numbers (3
# TypeError, 7 RuntimeError, 20 ImportError, 64 SystemError) and offsets stay literal.


# --- messages of at most 511 characters --------------------------------


def _put(message, at: int, text) -> int:
    index: int = 0
    while not ptr_is_null(text) and at < 511 and load_i8(text, index) != 0:
        store_i8(message, at, load_i8(text, index))
        at += 1
        index += 1
    store_i8(message, at, 0)
    return at


def _put_number(message, at: int, value: int, base: int) -> int:
    scale: int = 1
    while value // scale >= base:
        scale = scale * base
    while scale > 0 and at < 511:
        digit: int = (value // scale) % base
        store_i8(message, at, 48 + digit if digit < 10 else 87 + digit)
        at += 1
        scale = scale // base
    store_i8(message, at, 0)
    return at


def _put_slot(message, at: int, slot: int) -> int:
    """The name of a slot, the word of this list with its number."""
    names = cstr(
        "Py_slot_end - - - - Py_mp_subscript Py_nb_absolute Py_nb_add Py_nb_and Py_nb_bool "
        "Py_nb_divmod Py_nb_float Py_nb_floor_divide Py_nb_index Py_nb_inplace_add "
        "Py_nb_inplace_and Py_nb_inplace_floor_divide Py_nb_inplace_lshift "
        "Py_nb_inplace_multiply Py_nb_inplace_or Py_nb_inplace_power Py_nb_inplace_remainder "
        "Py_nb_inplace_rshift Py_nb_inplace_subtract Py_nb_inplace_true_divide Py_nb_inplace_xor "
        "Py_nb_int Py_nb_invert Py_nb_lshift Py_nb_multiply Py_nb_negative Py_nb_or "
        "Py_nb_positive Py_nb_power Py_nb_remainder Py_nb_rshift Py_nb_subtract "
        "Py_nb_true_divide Py_nb_xor Py_sq_ass_item Py_sq_concat Py_sq_contains "
        "Py_sq_inplace_concat Py_sq_inplace_repeat Py_sq_item Py_sq_length Py_sq_repeat "
        "Py_tp_alloc Py_tp_base Py_tp_bases Py_tp_call Py_tp_clear Py_tp_dealloc Py_tp_del "
        "Py_tp_descr_get Py_tp_descr_set Py_tp_doc Py_tp_getattr Py_tp_getattro Py_tp_hash "
        "Py_tp_init Py_tp_is_gc Py_tp_iter Py_tp_iternext Py_tp_methods Py_tp_new Py_tp_repr "
        "Py_tp_richcompare Py_tp_setattr Py_tp_setattro Py_tp_str Py_tp_traverse Py_tp_members "
        "Py_tp_getset Py_tp_free Py_nb_matrix_multiply Py_nb_inplace_matrix_multiply Py_am_await "
        "Py_am_aiter Py_am_anext Py_tp_finalize Py_am_send Py_tp_vectorcall Py_tp_token "
        "Py_mod_create Py_mod_exec Py_mod_multiple_interpreters Py_mod_gil Py_bf_getbuffer "
        "Py_bf_releasebuffer Py_mp_ass_subscript Py_mp_length Py_slot_subslots Py_tp_slots "
        "Py_mod_slots Py_tp_name Py_tp_basicsize Py_tp_extra_basicsize Py_tp_itemsize "
        "Py_tp_flags Py_mod_name Py_mod_doc Py_mod_state_size Py_mod_methods "
        "Py_mod_state_traverse Py_mod_state_clear Py_mod_state_free Py_tp_metaclass Py_tp_module "
        "Py_mod_abi Py_mod_token "
    )
    index: int = 0
    while slot > 0:
        if load_i8(names, index) == 32:
            slot -= 1
        index += 1
    while load_i8(names, index) != 32 and at < 511:
        store_i8(message, at, load_i8(names, index))
        at += 1
        index += 1
    store_i8(message, at, 0)
    return at


def _system_error(message) -> int:
    py_raise_owned(py_exc_new(64, message))
    return -1


@c_abi_typed_export("pcc_capi_system_error_from", "void", ("ptr",))
def pcc_capi_system_error_from(message) -> None:
    """SystemError, with the exception that is set, if any, as its cause."""
    cause = PyErr_GetRaisedException()
    py_raise_owned(py_exc_new(64, message))
    if ptr_is_null(cause):
        return
    raised = PyErr_GetRaisedException()
    py_incref(cause)
    PyException_SetCause(raised, cause)
    PyException_SetContext(raised, cause)
    PyErr_SetRaisedException(raised)


def _slot_error(before, slot: int, after) -> int:
    message = stack_alloc(512)
    at: int = _put(message, 0, before)
    at = _put_slot(message, at, slot)
    _put(message, at, after)
    return _system_error(message)


def _deprecated(message) -> int:
    return PyErr_WarnEx(global_load_ptr("PyExc_DeprecationWarning"), message, 1)


# --- arrays of slots ---------------------------------------------------


def _half(address, offset: int) -> int:
    """A 16-bit field."""
    return load_i8(address, offset) & 0xFF | (load_i8(address, offset + 1) & 0xFF) << 8


def _slot_family(slot: int) -> int:
    """1 for a slot of types, 2 for one of modules, 3 for both, 0 for none."""
    if slot == 92:  # Py_slot_subslots
        return 3
    if slot >= 5 and slot <= 83 or slot >= 88 and slot <= 91 or slot == 93:
        return 1
    if slot >= 95 and slot <= 99 or slot == 107 or slot == 108:
        return 1
    if slot >= 84 and slot <= 110:
        return 2
    return 0


def _unusable_slot(kind: int, slot: int, family: int) -> int:
    message = stack_alloc(512)
    at: int = 0
    if slot == 65535:
        return _system_error(cstr("invalid slot (Py_slot_invalid, 65535)"))
    if family == 0:
        at = _put(message, 0, cstr("unknown "))
    else:
        at = _put(message, 0, cstr("invalid "))
    if kind == 2:
        at = _put(message, at, cstr("module slot "))
    else:
        at = _put(message, at, cstr("type slot "))
    if family == 0:
        at = _put(message, at, cstr("ID "))
        _put_number(message, at, slot, 10)
        return _system_error(message)
    at = _put_number(message, at, slot, 10)
    at = _put(message, at, cstr(" ("))
    at = _put_slot(message, at, slot)
    _put(message, at, cstr(")"))
    return _system_error(message)


def _too_deep(slot: int) -> int:
    message = stack_alloc(512)
    at: int = _put_slot(message, 0, slot)
    at = _put(message, at, cstr(" (slot "))
    at = _put_number(message, at, slot, 10)
    _put(message, at, cstr("): too many levels of nested slots"))
    return _system_error(message)


def _marked_end(flags: int) -> int:
    message = stack_alloc(512)
    at: int = _put(message, 0, cstr("invalid flags for Py_slot_end: 0x"))
    _put_number(message, at, flags, 16)
    return _system_error(message)


def _repeated(table, kind: int, slot: int) -> int:
    """A slot that occurs again: an error for a module and for what a type
    copies, a warning for another slot of PyType_FromSlots."""
    if slot == 109:  # Py_mod_abi
        return 0
    fatal: int = 0
    if kind == 2 or slot >= 95 and slot <= 99 or slot == 107 or slot == 108 or slot == 56 or slot == 72:
        fatal = 1
    if fatal == 0 and kind == 1:
        return 0
    message = stack_alloc(512)
    name = load_ptr(table, 8)
    if kind == 0:
        name = load_ptr(table, 776)  # Py_tp_name
    at: int = _put(message, 0, cstr("module ") if kind == 2 else cstr("type "))
    if not ptr_is_null(name):
        at = _put(message, at, name)
        at = _put(message, at, cstr(" "))
    at = _put(message, at, cstr("has multiple "))
    at = _put_slot(message, at, slot)
    if slot != 85:  # Py_mod_exec
        at = _put(message, at, cstr(" ("))
        at = _put_number(message, at, slot, 10)
        at = _put(message, at, cstr(")"))
    at = _put(message, at, cstr(" slots"))
    if fatal != 0:
        return _system_error(message)
    _put(message, at, cstr(". This is deprecated."))
    return _deprecated(message)


def _needs_value(slot: int) -> int:
    """Whether NULL is an error: members, exec, and from the name on all but
    the numbers."""
    if slot == 72 or slot == 85 or slot == 95:
        return 1
    return 1 if slot >= 100 and slot != 102 else 0


def _check_value(table, kind: int, slot: int, value) -> int:
    if ptr_is_null(value) and _needs_value(slot) != 0:
        return _slot_error(cstr("NULL not allowed for slot "), slot, null())
    if kind == 1 and (slot >= 95 and slot <= 99 or slot == 107 or slot == 108):
        return _slot_error(null(), slot, cstr(" must not be used with PyType_Spec"))
    if kind == 0 and slot >= 96 and slot <= 98 and ptr_to_int(value) <= 0:
        return _slot_error(null(), slot, cstr(" must be positive"))
    if ptr_is_null(value) and kind != 1 and slot <= 91:
        if slot == 83:
            return _system_error(cstr("Py_tp_token: Py_TP_USE_SPEC (NULL) can only be used with PyType_Spec"))
        if slot != 56 and slot != 86 and slot != 87:  # The doc string, and two whose NULL is a value.
            message = stack_alloc(512)
            at: int = _put(message, 0, cstr("NULL value in slot "))
            at = _put_slot(message, at, slot)
            _put(message, at, cstr(" is deprecated"))
            if _deprecated(message) != 0:
                return -1
    if slot == 109:
        return PyABIInfo_Check(value, load_ptr(table, 8))
    if load_i8(table, 904 + slot) != 0:
        return _repeated(table, kind, slot)
    return 0


@c_abi_typed_export("pcc_capi_slots_gather", "i32", ("ptr", "ptr", "i32", "i32"))
def pcc_capi_slots_gather(table, slots, old: int, depth: int) -> int:
    """Collect the PySlot array ``slots``, or with ``old`` one of the older
    structs. 0, or -1 with an exception."""
    kind: int = load_i64(table, 0)
    while not ptr_is_null(slots):
        slot: int = load_i32(slots, 0) & 0xFFFF
        flags: int = 0
        if old == 0:
            flags = _half(slots, 2)
        value = load_ptr(slots, 8)
        slots = ptr_add(slots, 16)
        if slot == 0:
            return 0 if flags == 0 else _marked_end(flags)
        if slot < 5:
            slot += 83 if kind == 2 else 87
        family: int = _slot_family(slot)
        if family == 0 or family != 3 and (family == 2) != (kind == 2):
            if (flags & 1) != 0:  # PySlot_OPTIONAL
                continue
            return _unusable_slot(kind, slot, family)
        if slot >= 92 and slot <= 94:
            if depth == 4:
                return _too_deep(slot)
            nested: int = 0 if slot == 92 else 1
            if pcc_capi_slots_gather(table, value, nested, depth + 1) != 0:
                return -1
            continue
        if old == 0 and (flags & 2) == 0:  # PySlot_STATIC
            if slot == 64 or slot == 72 or slot == 73 or slot == 103:  # methods, members and getset
                return _slot_error(null(), slot, cstr(" requires PySlot_STATIC"))
        if _check_value(table, kind, slot, value) != 0:
            return -1
        store_ptr(table, 16 + slot * 8, value)
        store_i8(table, 904 + slot, 1)
    return 0


@c_abi_typed_export("PyABIInfo_Check", "i32", ("ptr", "ptr"))
def PyABIInfo_Check(info, module_name) -> int:
    """Whether an extension with this PyABIInfo fits: 0, or -1 with an
    ImportError. The struct has abiinfo_major_version@0 and a minor one@1
    (u8), flags@2 (u16), build_version@4 and abi_version@8 (u32). The stable
    ABI is that of Python 3.15. Older PCC headers advertised 3.14, so keep
    accepting existing PCC images. PCC has no GIL and compiled the extension
    itself, so the flags for one or none do not matter."""
    if ptr_is_null(info):
        return _system_error(cstr("NULL PyABIInfo"))
    major: int = load_i8(info, 0) & 0xFF
    if major == 0:
        return 0
    message = stack_alloc(512)
    at: int = _put(message, 0, module_name)
    if at > 0:
        at = _put(message, at, cstr(": "))
    flags: int = _half(info, 2)
    version: int = (load_i32(info, 8) & 0xFFFFFFFF) >> 16
    if major > 1:
        _put(message, at, cstr("PyABIInfo version too high"))
    elif (flags & 1) != 0 and version > 0x030F:  # PyABIInfo_STABLE
        at = _put(message, at, cstr("incompatible future stable ABI version ("))
        _put_version(message, at, version)
    elif (flags & 1) == 0 and version != 0 and version != 0x030E and version != 0x030F:
        at = _put(message, at, cstr("incompatible ABI version ("))
        _put_version(message, at, version)
    else:
        return 0
    py_raise_owned(py_exc_new(20, message))
    return -1


def _put_version(message, at: int, version: int) -> None:
    at = _put_number(message, at, version >> 8, 10)
    at = _put(message, at, cstr("."))
    at = _put_number(message, at, version & 0xFF, 10)
    _put(message, at, cstr(")"))


# --- types -------------------------------------------------------------


@c_abi_typed_export("PyType_FromSlots", "ptr", ("ptr",))
def PyType_FromSlots(slots) -> c_ptr:
    table = stack_alloc(1016)
    memset(table, 0, 1016)
    if pcc_capi_slots_gather(table, slots, 0, 0) != 0:
        return null()
    name = load_ptr(table, 776)
    if ptr_is_null(name):
        _system_error(cstr("Py_tp_name slot is required."))
        return null()
    store_ptr(table, 8, name)
    if load_i64(table, 784) != 0 and load_i64(table, 792) != 0:
        message = stack_alloc(512)
        at: int = _put(message, 0, cstr("type "))
        at = _put(message, at, name)
        _put(message, at, cstr(": Py_tp_basicsize and Py_tp_extra_basicsize are mutually exclusive"))
        _system_error(message)
        return null()
    type_obj = pcc_capi_type_build(table, null(), load_ptr(table, 872))  # Py_tp_metaclass
    module = load_ptr(table, 880)  # Py_tp_module
    if ptr_is_null(type_obj) or ptr_is_null(module):
        return type_obj
    return pcc_capi_type_attach_module(type_obj, module)


@c_abi_typed_export("pcc_capi_type_size_error", "i32", ("ptr", "i64", "ptr", "i64"))
def pcc_capi_type_size_error(name, size: int, base_name, base_size: int) -> int:
    """-1, with the TypeError for a type that is smaller than its base."""
    message = stack_alloc(512)
    at: int = _put(message, 0, cstr("tp_basicsize for type '"))
    at = _put(message, at, name)
    at = _put(message, at, cstr("' ("))
    at = _put_number(message, at, size, 10)
    at = _put(message, at, cstr(") is too small for base '"))
    at = _put(message, at, base_name)
    at = _put(message, at, cstr("' ("))
    at = _put_number(message, at, base_size, 10)
    _put(message, at, cstr(")"))
    py_raise_owned(py_exc_new(3, message))
    return -1


@c_abi_typed_export("pcc_capi_type_frozen_base", "i32", ("ptr", "ptr"))
def pcc_capi_type_frozen_base(type_obj, base) -> int:
    """0 when ``base`` is immutable, as an immutable type needs it, else -1
    with a TypeError. Every type that is not a heap type is."""
    cls = pcc_capi_class_type_owner(base)
    if not ptr_is_null(cls):
        if pcc_class_is_immutable(cls) != 0:
            return 0
    elif (load_i64(base, 176) & 0x300) != 0x200:  # Py_TPFLAGS_HEAPTYPE without Py_TPFLAGS_IMMUTABLETYPE
        return 0
    base_name = PyType_GetFullyQualifiedName(base)
    if ptr_is_null(base_name):
        return -1
    message = stack_alloc(512)
    at: int = _put(message, 0, cstr("Creating immutable type "))
    at = _put(message, at, load_ptr(type_obj, 32))
    at = _put(message, at, cstr(" from mutable base "))
    _put(message, at, PyUnicode_AsUTF8(base_name))
    py_decref(base_name)
    py_raise_owned(py_exc_new(3, message))
    return -1


def _type_with_token(type_obj, token) -> c_ptr:
    """BORROW the first type of the MRO that was made with this token."""
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return null()
        # The struct of a type made from slots ends at 912. A static type is
        # shorter, and the one of a Python class keeps 0 there.
        if (load_i64(entry, 176) & 0x200) != 0 and ptr_eq(load_ptr(entry, 880), token):
            return entry
        index += 1
    return null()


@c_abi_typed_export("PyType_GetBaseByToken_DuringGC", "i32", ("ptr", "ptr", "ptr"))
def PyType_GetBaseByToken_DuringGC(type_obj, token, result) -> int:
    if not ptr_is_null(result):
        store_ptr(result, 0, null())
    if ptr_is_null(token):
        return _system_error(cstr("PyType_GetBaseByToken called with token=NULL"))
    if pcc_capi_is_type_object(type_obj) == 0:
        pcc_capi_raise_type_named(3, cstr("expected a type, got a '"), type_obj, cstr("' object"))
        return -1
    found = _type_with_token(type_obj, token)
    if ptr_is_null(found):
        return 0
    if not ptr_is_null(result):
        store_ptr(result, 0, found)
    return 1


@c_abi_typed_export("PyType_GetBaseByToken", "i32", ("ptr", "ptr", "ptr"))
def PyType_GetBaseByToken(type_obj, token, result) -> int:
    status: int = PyType_GetBaseByToken_DuringGC(type_obj, token, result)
    if status == 1 and not ptr_is_null(result):
        py_incref(load_ptr(result, 0))
    return status


@c_abi_typed_export("PyType_GetModuleByToken_DuringGC", "ptr", ("ptr", "ptr"))
def PyType_GetModuleByToken_DuringGC(type_obj, token) -> c_ptr:
    if pcc_capi_is_type_object(type_obj) == 0:
        pcc_capi_raise_type_named(3, cstr("expected a type, got a '"), type_obj, cstr("' object"))
        return null()
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            break
        module = pcc_capi_type_module(entry)
        if not ptr_is_null(module) and ptr_eq(_module_token(module), token):
            return module
        index += 1
    message = stack_alloc(512)
    at: int = _put(message, 0, cstr("PyType_GetModuleByDef: No superclass of '"))
    at = _put(message, at, load_ptr(type_obj, 32))
    _put(message, at, cstr("' has the given module"))
    py_raise_owned(py_exc_new(3, message))
    return null()


@c_abi_typed_export("PyType_GetModuleByToken", "ptr", ("ptr", "ptr"))
def PyType_GetModuleByToken(type_obj, token) -> c_ptr:
    module = PyType_GetModuleByToken_DuringGC(type_obj, token)
    if not ptr_is_null(module):
        py_incref(module)
    return module


@c_abi_typed_export("PyType_GetModuleByDef", "ptr", ("ptr", "ptr"))
def PyType_GetModuleByDef(type_obj, def_obj) -> c_ptr:
    """BORROW: the token of a module made from a PyModuleDef is that struct."""
    return PyType_GetModuleByToken_DuringGC(type_obj, def_obj)


def _data_offset(type_obj) -> int:
    """Where the storage that a type adds to its base begins, aligned for any
    C type. An object is at least its 24-byte header."""
    base = load_ptr(type_obj, 264)  # tp_base
    size: int = 24
    if not ptr_is_null(base) and load_i64(base, 40) > 24:
        size = load_i64(base, 40)
    return (size + 15) & -16


@c_abi_typed_export("PyObject_GetTypeData", "ptr", ("ptr", "ptr"))
def PyObject_GetTypeData(obj, type_obj) -> c_ptr:
    return ptr_add(obj, _data_offset(type_obj))


@c_abi_typed_export("PyObject_GetTypeData_DuringGC", "ptr", ("ptr", "ptr"))
def PyObject_GetTypeData_DuringGC(obj, type_obj) -> c_ptr:
    return ptr_add(obj, _data_offset(type_obj))


@c_abi_typed_export("PyType_GetTypeDataSize", "i64", ("ptr",))
def PyType_GetTypeDataSize(type_obj) -> int:
    size: int = load_i64(type_obj, 40) - _data_offset(type_obj)
    return size if size > 0 else 0


@c_abi_typed_export("PyType_Freeze", "i32", ("ptr",))
def PyType_Freeze(type_obj) -> int:
    """Make a type immutable. All its bases have to be so already."""
    if not ptr_is_null(pcc_capi_class_type_owner(type_obj)):
        # Assignments to a class of Python code do not ask its type object.
        py_raise_owned(py_exc_new(7, cstr("pcc: PyType_Freeze is not implemented for a class of Python code")))
        return -1
    index: int = 1
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            break
        if pcc_capi_type_frozen_base(type_obj, entry) != 0:
            return -1
        index += 1
    store_i64(type_obj, 176, load_i64(type_obj, 176) | 0x100)  # Py_TPFLAGS_IMMUTABLETYPE
    return 0


# --- modules -----------------------------------------------------------


def _module_error(name, after) -> c_ptr:
    message = stack_alloc(512)
    at: int = _put(message, 0, cstr("module "))
    at = _put(message, at, name)
    _put(message, at, after)
    _system_error(message)
    return null()


def _creation_error(name, after) -> c_ptr:
    message = stack_alloc(512)
    at: int = _put(message, 0, cstr("creation of module "))
    at = _put(message, at, name)
    _put(message, at, after)
    pcc_capi_system_error_from(message)
    return null()


def _new_module(table, spec, name_obj) -> c_ptr:
    create = load_ptr(table, 688)  # Py_mod_create
    if ptr_is_null(create):
        return PyModule_NewObject(name_obj)
    module = pcc_extension_call_ptr2(create, spec, null())
    if ptr_is_null(module):
        if py_err_occurred() == 0:
            return _creation_error(load_ptr(table, 8), cstr(" failed without setting an exception"))
        return null()
    if py_err_occurred() != 0:
        py_decref(module)
        return _creation_error(load_ptr(table, 8), cstr(" raised unreported exception"))
    return module


def _register(table, module) -> int:
    """Make the PyModuleDef that stands for the slots of a module."""
    definition = PyMem_Calloc(1, 136)
    if ptr_is_null(definition):
        PyErr_NoMemory()
        return -1
    store_ptr(definition, 0, global_addr("pcc_capi_slots_module_marker"))
    store_ptr(definition, 48, load_ptr(table, 832))  # m_size from Py_mod_state_size
    store_ptr(definition, 64, ptr_add(definition, 104))  # m_slots
    store_ptr(definition, 72, load_ptr(table, 848))  # m_traverse
    store_ptr(definition, 80, load_ptr(table, 856))  # m_clear
    store_ptr(definition, 88, load_ptr(table, 864))  # m_free
    store_ptr(definition, 96, load_ptr(table, 896))  # Py_mod_token
    exec_function = load_ptr(table, 696)
    if not ptr_is_null(exec_function):
        store_i32(definition, 104, 85)  # Py_mod_exec
        store_ptr(definition, 112, exec_function)
    if pcc_capi_register_module_state(module, definition, null()) != 0:
        PyMem_Free(definition)
        PyErr_NoMemory()
        return -1
    return 0


def _module_from_table(table, spec, name_obj) -> c_ptr:
    name = load_ptr(table, 8)
    if load_i8(table, 1013) == 0:
        return _module_error(name, cstr(
            " does not define Py_mod_abi, which is mandatory for modules defined from slots only."))
    size: int = load_i64(table, 832)
    if size < 0:
        return _module_error(name, cstr(": m_size may not be negative for multi-phase initialization"))
    module = _new_module(table, spec, name_obj)
    if ptr_is_null(module):
        return null()
    if py_isinstance(module, pcc_runtime_module_class()) != 0:
        if _register(table, module) != 0:
            py_decref(module)
            return null()
    else:
        # Any object may stand for a module that needs neither.
        if size > 0 or load_i64(table, 848) != 0 or load_i64(table, 856) != 0 or load_i64(table, 864) != 0:
            py_decref(module)
            return _module_error(name, cstr(" is not a module object, but requests module state"))
        if load_i64(table, 696) != 0:
            py_decref(module)
            return _module_error(name, cstr(" specifies execution slots, but did not create a ModuleType instance"))
    if pcc_capi_module_add_contents(module, load_ptr(table, 840), load_ptr(table, 824)) != 0:  # methods and doc
        py_decref(module)
        return null()
    return module


@c_abi_typed_export("PyModule_FromSlotsAndSpec", "ptr", ("ptr", "ptr"))
def PyModule_FromSlotsAndSpec(slots, spec) -> c_ptr:
    if ptr_is_null(slots):
        _system_error(cstr("PyModule_FromSlotsAndSpec called with NULL slots"))
        return null()
    name_obj = PyObject_GetAttrString(spec, cstr("name"))
    if ptr_is_null(name_obj):
        return null()
    table = stack_alloc(1016)
    memset(table, 0, 1016)
    store_i64(table, 0, 2)
    name = PyUnicode_AsUTF8(name_obj)
    store_ptr(table, 8, name)
    module = null()
    if not ptr_is_null(name) and pcc_capi_slots_gather(table, slots, 0, 0) == 0:
        module = _module_from_table(table, spec, name_obj)
    py_decref(name_obj)
    return module


def _expected_module(module) -> int:
    if not ptr_is_null(module) and py_isinstance(module, pcc_runtime_module_class()) != 0:
        return 0
    pcc_capi_raise_type_named(3, cstr("expected module, got "), module, cstr(""))
    return -1


@c_abi_typed_export("PyModule_ExecDef", "i32", ("ptr", "ptr"))
def PyModule_ExecDef(module, def_obj) -> int:
    if ptr_is_null(def_obj):
        return _system_error(cstr("PyModule_ExecDef called with a NULL definition"))
    size: int = load_i64(def_obj, 48)
    node = pcc_capi_find_module_state(module)
    if size > 0 and not ptr_is_null(node) and ptr_is_null(load_ptr(node, 16)):
        state = PyMem_Calloc(1, size)
        if ptr_is_null(state):
            PyErr_NoMemory()
            return -1
        # Only the thread that runs the module knows it yet.
        atomic_store_i64(node, 16, ptr_to_int(state), "release")
    return pcc_capi_module_run_exec_slots(def_obj, module)


@c_abi_typed_export("PyModule_Exec", "i32", ("ptr",))
def PyModule_Exec(module) -> int:
    if _expected_module(module) != 0:
        return -1
    return pcc_capi_module_run_slots(module)


@c_abi_typed_export("pcc_capi_module_run_slots", "i32", ("ptr",))
def pcc_capi_module_run_slots(module) -> int:
    """PyModule_Exec for any object that Py_mod_create may have given."""
    node = pcc_capi_find_module_state(module)
    if ptr_is_null(node):
        return 0
    return PyModule_ExecDef(module, load_ptr(node, 8))


@c_abi_typed_export("pcc_capi_module_definition", "ptr", ("ptr",))
def pcc_capi_module_definition(module) -> c_ptr:
    """BORROW the PyModuleDef that C code gave a module, or NULL."""
    node = pcc_capi_find_module_state(module)
    if ptr_is_null(node):
        return null()
    definition = load_ptr(node, 8)
    if ptr_is_null(definition) or ptr_eq(load_ptr(definition, 0), global_addr("pcc_capi_slots_module_marker")):
        return null()
    return definition


def _module_token(module) -> c_ptr:
    node = pcc_capi_find_module_state(module)
    if ptr_is_null(node):
        return null()
    definition = load_ptr(node, 8)
    if ptr_is_null(definition) or not ptr_eq(load_ptr(definition, 0), global_addr("pcc_capi_slots_module_marker")):
        return definition
    return load_ptr(definition, 96)


@c_abi_typed_export("PyModule_GetToken_DuringGC", "i32", ("ptr", "ptr"))
def PyModule_GetToken_DuringGC(module, result) -> int:
    store_ptr(result, 0, null())
    if _expected_module(module) != 0:
        return -1
    store_ptr(result, 0, _module_token(module))
    return 0


@c_abi_typed_export("PyModule_GetToken", "i32", ("ptr", "ptr"))
def PyModule_GetToken(module, result) -> int:
    return PyModule_GetToken_DuringGC(module, result)


@c_abi_typed_export("PyModule_GetStateSize", "i32", ("ptr", "ptr"))
def PyModule_GetStateSize(module, result) -> int:
    store_i64(result, 0, -1)
    if _expected_module(module) != 0:
        return -1
    node = pcc_capi_find_module_state(module)
    size: int = 0
    if not ptr_is_null(node) and not ptr_is_null(load_ptr(node, 8)):
        size = load_i64(load_ptr(node, 8), 48)
    store_i64(result, 0, size if size > 0 else 0)
    return 0


@c_abi_typed_export("PyModule_GetState_DuringGC", "ptr", ("ptr",))
def PyModule_GetState_DuringGC(module) -> c_ptr:
    return PyModule_GetState(module)


@c_abi_typed_export("PyType_GetModule_DuringGC", "ptr", ("ptr",))
def PyType_GetModule_DuringGC(type_obj) -> c_ptr:
    return pcc_capi_type_module(type_obj)


@c_abi_typed_export("PyType_GetModuleState_DuringGC", "ptr", ("ptr",))
def PyType_GetModuleState_DuringGC(type_obj) -> c_ptr:
    return PyModule_GetState(pcc_capi_type_module(type_obj))
