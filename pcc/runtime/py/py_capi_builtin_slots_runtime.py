"""The slots of the builtin types' tokens (``PyUnicode_Type.tp_str``, ...).

C code reads them straight from the type object, and a C type inherits them
through its MRO.  A struct word cannot name a function, so
``pcc_capi_builtin_slots_ready`` fills the tokens before the first extension
module runs.

A C type may derive from float, complex, str or bytes.  Its instance keeps the
value where the public struct has it: a double at 24 (``PyFloatObject``), two at
24 and 32 (``PyComplexObject``), and for str and bytes one owned reference to an
exact pcc value at 32 (``PyUnicodeObject.data``, ``PyBytesObject.ob_shash``).
``pcc_capi_builtin_value`` reads it back; every slot here works on that value.

Owned surface (stable C ABI names):

  pcc_capi_builtin_slots_ready, pcc_capi_builtin_value, pcc_capi_builtin_kind,
  pcc_capi_held_value
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_BOOL,
    PY_TYPE_BYTES,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_STR,
)

from pcc.extern import c_abi_typed_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    call_ptr_ptr_i64,
    cstr,
    define_global_i32,
    define_global_null_ptr_array,
    function_addr,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_f64,
    load_i32,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_f64,
    store_i32,
    store_i64,
    store_ptr,
)

pcc_extension_call_ptr_ptr_ptr_i32 = extern("pcc_extension_call_ptr_ptr_ptr_i32", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_len = extern("py_bytes_len", (c_ptr,), c_int64)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_complex_payload = extern("py_complex_payload", (c_ptr,), c_ptr)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_identity_hash = extern("py_obj_identity_hash", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_default_repr = extern("py_obj_default_repr", (c_ptr,), c_ptr)
py_obj_richcompare = extern("py_obj_richcompare", (c_ptr, c_ptr, c_int64), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
pcc_capi_type_derives = extern("pcc_capi_type_derives", (c_ptr, c_ptr), c_int64)
pcc_capi_raise_joined = extern(
    "pcc_capi_raise_joined", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_void
)
PyComplex_FromDoubles = extern("PyComplex_FromDoubles", (c_double, c_double), c_ptr)
PyNumber_Add = extern("PyNumber_Add", (c_ptr, c_ptr), c_ptr)
PyNumber_Subtract = extern("PyNumber_Subtract", (c_ptr, c_ptr), c_ptr)
PyNumber_Multiply = extern("PyNumber_Multiply", (c_ptr, c_ptr), c_ptr)
PyNumber_Remainder = extern("PyNumber_Remainder", (c_ptr, c_ptr), c_ptr)
PyNumber_Divmod = extern("PyNumber_Divmod", (c_ptr, c_ptr), c_ptr)
PyNumber_Power = extern("PyNumber_Power", (c_ptr, c_ptr, c_ptr), c_ptr)
PyNumber_Lshift = extern("PyNumber_Lshift", (c_ptr, c_ptr), c_ptr)
PyNumber_Rshift = extern("PyNumber_Rshift", (c_ptr, c_ptr), c_ptr)
PyNumber_And = extern("PyNumber_And", (c_ptr, c_ptr), c_ptr)
PyNumber_Or = extern("PyNumber_Or", (c_ptr, c_ptr), c_ptr)
PyNumber_Xor = extern("PyNumber_Xor", (c_ptr, c_ptr), c_ptr)
PyNumber_FloorDivide = extern("PyNumber_FloorDivide", (c_ptr, c_ptr), c_ptr)
PyNumber_TrueDivide = extern("PyNumber_TrueDivide", (c_ptr, c_ptr), c_ptr)
PyNumber_Negative = extern("PyNumber_Negative", (c_ptr,), c_ptr)
PyNumber_Positive = extern("PyNumber_Positive", (c_ptr,), c_ptr)
PyNumber_Absolute = extern("PyNumber_Absolute", (c_ptr,), c_ptr)
PyNumber_Invert = extern("PyNumber_Invert", (c_ptr,), c_ptr)
PyNumber_Long = extern("PyNumber_Long", (c_ptr,), c_ptr)
PyNumber_Float = extern("PyNumber_Float", (c_ptr,), c_ptr)
PyNumber_Index = extern("PyNumber_Index", (c_ptr,), c_ptr)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
PySequence_GetItem = extern("PySequence_GetItem", (c_ptr, c_int64), c_ptr)
PySequence_SetItem = extern("PySequence_SetItem", (c_ptr, c_int64, c_ptr), c_int32)
PySequence_DelItem = extern("PySequence_DelItem", (c_ptr, c_int64), c_int32)
PySequence_Contains = extern("PySequence_Contains", (c_ptr, c_ptr), c_int32)
PyObject_Size = extern("PyObject_Size", (c_ptr,), c_int64)
PyObject_GetItem = extern("PyObject_GetItem", (c_ptr, c_ptr), c_ptr)
PyObject_SetItem = extern("PyObject_SetItem", (c_ptr, c_ptr, c_ptr), c_int32)
PyObject_DelItem = extern("PyObject_DelItem", (c_ptr, c_ptr), c_int32)
PyObject_RichCompare = extern("PyObject_RichCompare", (c_ptr, c_ptr, c_int32), c_ptr)
PyObject_Call = extern("PyObject_Call", (c_ptr, c_ptr, c_ptr), c_ptr)
PyDict_Check = extern("PyDict_Check", (c_ptr,), c_int32)
PyAnySet_Check = extern("PyAnySet_Check", (c_ptr,), c_int32)
pcc_capi_call_type_object = extern("pcc_capi_call_type_object", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
PyObject_GetIter = extern("PyObject_GetIter", (c_ptr,), c_ptr)
PyObject_GetBuffer = extern("PyObject_GetBuffer", (c_ptr, c_ptr, c_int32), c_int32)

define_global_i32("pcc_capi_builtin_slots_filled", 0)
define_global_null_ptr_array("pcc_capi_int_number_slots", 36)
define_global_null_ptr_array("pcc_capi_float_number_slots", 36)
define_global_null_ptr_array("pcc_capi_complex_number_slots", 36)
define_global_null_ptr_array("pcc_capi_text_number_slots", 36)
define_global_null_ptr_array("pcc_capi_truth_number_slots", 36)
define_global_null_ptr_array("pcc_capi_dict_number_slots", 36)
define_global_null_ptr_array("pcc_capi_set_number_slots", 36)
define_global_null_ptr_array("pcc_capi_text_sequence_slots", 10)
define_global_null_ptr_array("pcc_capi_view_sequence_slots", 10)
define_global_null_ptr_array("pcc_capi_range_sequence_slots", 10)
define_global_null_ptr_array("pcc_capi_list_sequence_slots", 10)
define_global_null_ptr_array("pcc_capi_contains_sequence_slots", 10)
define_global_null_ptr_array("pcc_capi_text_mapping_slots", 3)
define_global_null_ptr_array("pcc_capi_list_mapping_slots", 3)
define_global_null_ptr_array("pcc_capi_bytes_buffer_slots", 2)


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _not_implemented() -> c_ptr:
    value = global_load_ptr("py_NotImplemented")
    py_incref(value)
    return value


# --- the value of an instance ------------------------------------------


@c_abi_typed_export("pcc_capi_builtin_kind", "i64", ("ptr",))
def pcc_capi_builtin_kind(type_obj) -> int:
    """The value a C type's instances hold: PY_TYPE_STR, PY_TYPE_BYTES,
    PY_TYPE_FLOAT or PY_TYPE_COMPLEX, 0 for none of them."""
    if ptr_is_null(type_obj):
        return 0
    flags: int = load_i64(type_obj, 176)
    if (flags & 0x10000000) != 0:  # Py_TPFLAGS_UNICODE_SUBCLASS
        return PY_TYPE_STR
    if (flags & 0x8000000) != 0:  # Py_TPFLAGS_BYTES_SUBCLASS
        return PY_TYPE_BYTES
    if pcc_capi_type_derives(type_obj, global_addr("PyFloat_Type")) != 0:
        return PY_TYPE_FLOAT
    if pcc_capi_type_derives(type_obj, global_addr("PyComplex_Type")) != 0:
        return PY_TYPE_COMPLEX
    return 0


@c_abi_typed_export("pcc_capi_builtin_value", "ptr", ("ptr",))
def pcc_capi_builtin_value(o) -> c_ptr:
    """NEW reference: the exact builtin value an instance of a builtin type's
    subtype stands for, ``o`` itself for anything else."""
    if ptr_is_null(o) or is_tagged_int(o):
        return o
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        payload = py_number_payload(o)
        if ptr_is_null(payload):
            payload = py_complex_payload(o)
        if ptr_is_null(payload):
            payload = py_str_payload(o)
        if ptr_is_null(payload):
            payload = py_bytes_payload(o)
        if ptr_is_null(payload):
            payload = o
        if not is_tagged_int(payload):
            py_incref(payload)
        return payload
    kind: int = pcc_capi_builtin_kind(type_obj)
    if kind == PY_TYPE_FLOAT:
        return py_float_from_f64(load_f64(o, 24))
    if kind == PY_TYPE_COMPLEX:
        return PyComplex_FromDoubles(load_f64(o, 24), load_f64(o, 32))
    if kind == PY_TYPE_STR or kind == PY_TYPE_BYTES:
        held = pcc_gc_load_ptr(o, ptr_add(o, 32))
        if ptr_is_null(held):
            if kind == PY_TYPE_STR:
                return py_str_new(cstr(""), 0)
            return py_bytes_new(cstr(""), 0)
        py_incref(held)
        return held
    py_incref(o)
    return o


@c_abi_typed_export("pcc_capi_held_value", "ptr", ("ptr", "i64"))
def pcc_capi_held_value(o, kind: int) -> c_ptr:
    """BORROW the exact str (PY_TYPE_STR) or bytes (PY_TYPE_BYTES) an instance
    of a C type below str or bytes holds; NULL for any other object."""
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return null()
    mask: int = 0x8000000  # Py_TPFLAGS_BYTES_SUBCLASS
    if kind == PY_TYPE_STR:
        mask = 0x10000000  # Py_TPFLAGS_UNICODE_SUBCLASS
    if (load_i64(type_obj, 176) & mask) == 0:
        return null()
    return pcc_gc_load_ptr(o, ptr_add(o, 32))


@c_abi_typed_export("pcc_capi_held_slot", "ptr", ("ptr",))
def pcc_capi_held_slot(o) -> c_ptr:
    """The slot in which pcc_capi_held_value finds the text of ``o``."""
    return ptr_add(o, 32)


def _rank(value) -> int:
    """1 int or bool, 2 float, 3 complex, 0 for anything else."""
    if ptr_is_null(value):
        return 0
    if is_tagged_int(value):
        return 1
    tag: int = load_i32(value, 8)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return 1
    if tag == PY_TYPE_FLOAT:
        return 2
    if tag == PY_TYPE_COMPLEX:
        return 3
    return 0


def _drop(value) -> None:
    if not ptr_is_null(value) and not is_tagged_int(value):
        py_decref(value)


# --- constructors ------------------------------------------------------


def _made(token, args, kwds) -> c_ptr:
    cls = pcc_capi_type_to_class(token)
    if ptr_is_null(cls):
        _type_error(cstr("builtin type is not ready"))
        return null()
    call_kwds = kwds
    if ptr_is_null(kwds):
        call_kwds = global_load_ptr("py_None")
    value = py_obj_call(cls, args, call_kwds)
    py_decref(cls)
    return value


def _generic_alloc(type_obj, count: int) -> c_ptr:
    # The token holds this function's address, and a module names a symbol
    # either as an external function or as an address.
    return call_ptr_ptr_i64(global_addr("PyType_GenericAlloc"), type_obj, count)


def _allocated(type_obj, count: int) -> c_ptr:
    alloc = load_ptr(type_obj, 312)  # tp_alloc
    if ptr_is_null(alloc):
        return _generic_alloc(type_obj, count)
    return call_ptr_ptr_i64(alloc, type_obj, count)


@c_abi_typed_export("pcc_capi_int_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_int_new(type_obj, args, kwds) -> c_ptr:
    if ptr_eq(type_obj, global_addr("PyBool_Type")):
        return _made(global_addr("PyBool_Type"), args, kwds)
    if ptr_eq(type_obj, global_addr("PyLong_Type")):
        return _made(global_addr("PyLong_Type"), args, kwds)
    _type_error(cstr("a C type cannot derive from int here"))
    return null()


@c_abi_typed_export("pcc_capi_float_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_float_new(type_obj, args, kwds) -> c_ptr:
    token = global_addr("PyFloat_Type")
    value = _made(token, args, kwds)
    if ptr_is_null(value) or ptr_eq(type_obj, token):
        return value
    obj = _allocated(type_obj, 0)
    if not ptr_is_null(obj):
        store_f64(obj, 24, py_float_to_f64(value))
    py_decref(value)
    return obj


@c_abi_typed_export("pcc_capi_complex_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_complex_new(type_obj, args, kwds) -> c_ptr:
    token = global_addr("PyComplex_Type")
    value = _made(token, args, kwds)
    if ptr_is_null(value) or ptr_eq(type_obj, token):
        return value
    obj = _allocated(type_obj, 0)
    if not ptr_is_null(obj):
        store_f64(obj, 24, load_f64(value, 16))
        store_f64(obj, 32, load_f64(value, 24))
    py_decref(value)
    return obj


@c_abi_typed_export("pcc_capi_str_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_str_new(type_obj, args, kwds) -> c_ptr:
    token = global_addr("PyUnicode_Type")
    value = _made(token, args, kwds)
    if ptr_is_null(value) or ptr_eq(type_obj, token):
        return value
    obj = _allocated(type_obj, 0)
    if not ptr_is_null(obj):
        # str(x) may be an instance of a str subclass; keep its exact text.
        exact = pcc_capi_builtin_value(value)
        pcc_gc_store_ptr(obj, ptr_add(obj, 32), exact)
        py_decref(exact)
    py_decref(value)
    return obj


@c_abi_typed_export("pcc_capi_bytes_alloc", "ptr", ("ptr", "i64"))
def pcc_capi_bytes_alloc(type_obj, count: int) -> c_ptr:
    """An instance with ``count`` zero bytes, which C code fills through
    PyBytes_AS_STRING before anybody else sees them."""
    obj = _generic_alloc(type_obj, count)
    if ptr_is_null(obj):
        return null()
    held = py_bytes_new(null(), count)
    if ptr_is_null(held):
        py_decref(obj)
        return null()
    store_i64(obj, 24, count)  # ob_size
    pcc_gc_store_ptr(obj, ptr_add(obj, 32), held)
    py_decref(held)
    return obj


@c_abi_typed_export("pcc_capi_bytes_type_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_bytes_type_new(type_obj, args, kwds) -> c_ptr:
    token = global_addr("PyBytes_Type")
    value = _made(token, args, kwds)
    if ptr_is_null(value) or ptr_eq(type_obj, token):
        return value
    exact = pcc_capi_builtin_value(value)
    py_decref(value)
    count: int = py_bytes_len(exact)
    obj = _allocated(type_obj, count)
    if not ptr_is_null(obj):
        store_i64(obj, 24, count)
        pcc_gc_store_ptr(obj, ptr_add(obj, 32), exact)
    py_decref(exact)
    return obj


@c_abi_typed_export("pcc_capi_held_value_dealloc", "void", ("ptr",))
def pcc_capi_held_value_dealloc(o) -> None:
    """tp_dealloc of str and bytes: the runtime frees the body itself."""
    if not ptr_is_null(o) and not is_tagged_int(o):
        if not ptr_is_null(pcc_capi_cext_type_for_object(o)):
            pcc_gc_store_ptr(o, ptr_add(o, 32), null())


def _has_arguments(args, kwds) -> int:
    if not ptr_is_null(args) and py_tuple_len(args) > 0:
        return 1
    if ptr_is_null(kwds) or ptr_eq(kwds, global_load_ptr("py_None")):
        return 0
    if py_dict_len(kwds) > 0:
        return 1
    return 0


def _takes_no_arguments(type_obj) -> None:
    name = load_ptr(type_obj, 32)  # tp_name
    pcc_capi_raise_joined(3, name, cstr("() takes no arguments"), cstr(""), cstr(""), cstr(""))


@c_abi_typed_export("pcc_capi_object_slot_new", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_object_slot_new(type_obj, args, kwds) -> c_ptr:
    if _has_arguments(args, kwds) != 0:
        if not ptr_eq(load_ptr(type_obj, 320), function_addr("pcc_capi_object_slot_new")):
            _type_error(cstr("object.__new__() takes exactly one argument (the type to instantiate)"))
            return null()
        if ptr_eq(load_ptr(type_obj, 304), function_addr("pcc_capi_object_slot_init")):
            _takes_no_arguments(type_obj)
            return null()
    return _allocated(type_obj, 0)


@c_abi_typed_export("pcc_capi_object_slot_init", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_object_slot_init(o, args, kwds) -> int:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj) or _has_arguments(args, kwds) == 0:
        return 0
    if not ptr_eq(load_ptr(type_obj, 304), function_addr("pcc_capi_object_slot_init")):
        _type_error(cstr("object.__init__() takes exactly one argument (the instance to initialize)"))
        return -1
    if ptr_eq(load_ptr(type_obj, 320), function_addr("pcc_capi_object_slot_new")):
        _takes_no_arguments(type_obj)
        return -1
    return 0


# --- text, hash, comparison --------------------------------------------


@c_abi_typed_export("pcc_capi_object_slot_repr", "ptr", ("ptr",))
def pcc_capi_object_slot_repr(o) -> c_ptr:
    return py_obj_default_repr(o)


@c_abi_typed_export("pcc_capi_object_slot_str", "ptr", ("ptr",))
def pcc_capi_object_slot_str(o) -> c_ptr:
    return py_obj_repr(o)


@c_abi_typed_export("pcc_capi_object_slot_hash", "i64", ("ptr",))
def pcc_capi_object_slot_hash(o) -> int:
    return py_obj_identity_hash(o)


@c_abi_typed_export("pcc_capi_object_slot_richcompare", "ptr", ("ptr", "ptr", "i32"))
def pcc_capi_object_slot_richcompare(left, right, op: int) -> c_ptr:
    # == answers True for the same object; != inverts the type's own ==.
    if op == 2:  # Py_EQ
        if ptr_eq(left, right):
            answer = global_load_ptr("py_True")
            py_incref(answer)
            return answer
        return _not_implemented()
    if op == 3:  # Py_NE
        type_obj = pcc_capi_cext_type_for_object(left)
        if ptr_is_null(type_obj):
            return _not_implemented()
        slot = load_ptr(type_obj, 208)
        if ptr_is_null(slot) or ptr_eq(slot, function_addr("pcc_capi_object_slot_richcompare")):
            if ptr_eq(left, right):
                answer = global_load_ptr("py_False")
                py_incref(answer)
                return answer
            return _not_implemented()
        equal = pcc_extension_call_ptr_ptr_ptr_i32(slot, left, right, 2)
        if ptr_is_null(equal) or ptr_eq(equal, global_load_ptr("py_NotImplemented")):
            return equal
        truth: int = py_obj_truthy(equal)
        _drop(equal)
        if py_err_occurred() != 0:
            return null()
        answer = global_load_ptr("py_True")
        if truth != 0:
            answer = global_load_ptr("py_False")
        py_incref(answer)
        return answer
    return _not_implemented()


@c_abi_typed_export("pcc_capi_value_repr", "ptr", ("ptr",))
def pcc_capi_value_repr(o) -> c_ptr:
    value = pcc_capi_builtin_value(o)
    result = py_obj_repr(value)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_str", "ptr", ("ptr",))
def pcc_capi_value_str(o) -> c_ptr:
    """str's tp_str: the exact text."""
    return pcc_capi_builtin_value(o)


@c_abi_typed_export("pcc_capi_value_hash", "i64", ("ptr",))
def pcc_capi_value_hash(o) -> int:
    value = pcc_capi_builtin_value(o)
    result: int = py_obj_hash(value)
    _drop(value)
    return result


def _comparable(left, right) -> int:
    if _rank(left) != 0 and _rank(right) != 0:
        return 1
    if is_tagged_int(left) or is_tagged_int(right):
        return 0
    tag: int = load_i32(left, 8)
    if (tag == PY_TYPE_STR or tag == PY_TYPE_BYTES) and load_i32(right, 8) == tag:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_value_richcompare", "ptr", ("ptr", "ptr", "i32"))
def pcc_capi_value_richcompare(a, b, op: int) -> c_ptr:
    left = pcc_capi_builtin_value(a)
    right = pcc_capi_builtin_value(b)
    ordered: int = 1
    if op != 2 and op != 3 and (_rank(left) == 3 or _rank(right) == 3):
        ordered = 0  # complex numbers have no order
    if ordered != 0 and _comparable(left, right) != 0:
        result = py_obj_richcompare(left, right, op)
    else:
        result = _not_implemented()
    _drop(left)
    _drop(right)
    return result


# --- numbers -----------------------------------------------------------


def _number_result(a, b, op: int) -> c_ptr:
    left = pcc_capi_builtin_value(a)
    right = pcc_capi_builtin_value(b)
    result = null()
    if _rank(left) == 0 or _rank(right) == 0:
        result = _not_implemented()
    elif op == 0:
        result = PyNumber_Add(left, right)
    elif op == 1:
        result = PyNumber_Subtract(left, right)
    elif op == 2:
        result = PyNumber_Multiply(left, right)
    elif op == 3:
        result = PyNumber_Remainder(left, right)
    elif op == 4:
        result = PyNumber_Divmod(left, right)
    elif op == 5:
        result = PyNumber_Lshift(left, right)
    elif op == 6:
        result = PyNumber_Rshift(left, right)
    elif op == 7:
        result = PyNumber_And(left, right)
    elif op == 8:
        result = PyNumber_Xor(left, right)
    elif op == 9:
        result = PyNumber_Or(left, right)
    elif op == 10:
        result = PyNumber_FloorDivide(left, right)
    else:
        result = PyNumber_TrueDivide(left, right)
    _drop(left)
    _drop(right)
    return result


@c_abi_typed_export("pcc_capi_value_add", "ptr", ("ptr", "ptr"))
def pcc_capi_value_add(a, b) -> c_ptr:
    return _number_result(a, b, 0)


@c_abi_typed_export("pcc_capi_value_subtract", "ptr", ("ptr", "ptr"))
def pcc_capi_value_subtract(a, b) -> c_ptr:
    return _number_result(a, b, 1)


@c_abi_typed_export("pcc_capi_value_multiply", "ptr", ("ptr", "ptr"))
def pcc_capi_value_multiply(a, b) -> c_ptr:
    return _number_result(a, b, 2)


@c_abi_typed_export("pcc_capi_value_remainder", "ptr", ("ptr", "ptr"))
def pcc_capi_value_remainder(a, b) -> c_ptr:
    return _number_result(a, b, 3)


@c_abi_typed_export("pcc_capi_value_divmod", "ptr", ("ptr", "ptr"))
def pcc_capi_value_divmod(a, b) -> c_ptr:
    return _number_result(a, b, 4)


@c_abi_typed_export("pcc_capi_value_lshift", "ptr", ("ptr", "ptr"))
def pcc_capi_value_lshift(a, b) -> c_ptr:
    return _number_result(a, b, 5)


@c_abi_typed_export("pcc_capi_value_rshift", "ptr", ("ptr", "ptr"))
def pcc_capi_value_rshift(a, b) -> c_ptr:
    return _number_result(a, b, 6)


@c_abi_typed_export("pcc_capi_value_and", "ptr", ("ptr", "ptr"))
def pcc_capi_value_and(a, b) -> c_ptr:
    return _number_result(a, b, 7)


@c_abi_typed_export("pcc_capi_value_xor", "ptr", ("ptr", "ptr"))
def pcc_capi_value_xor(a, b) -> c_ptr:
    return _number_result(a, b, 8)


@c_abi_typed_export("pcc_capi_value_or", "ptr", ("ptr", "ptr"))
def pcc_capi_value_or(a, b) -> c_ptr:
    return _number_result(a, b, 9)


@c_abi_typed_export("pcc_capi_value_floor_divide", "ptr", ("ptr", "ptr"))
def pcc_capi_value_floor_divide(a, b) -> c_ptr:
    return _number_result(a, b, 10)


@c_abi_typed_export("pcc_capi_value_true_divide", "ptr", ("ptr", "ptr"))
def pcc_capi_value_true_divide(a, b) -> c_ptr:
    return _number_result(a, b, 11)


@c_abi_typed_export("pcc_capi_value_power", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_value_power(a, b, modulo) -> c_ptr:
    left = pcc_capi_builtin_value(a)
    right = pcc_capi_builtin_value(b)
    if _rank(left) == 0 or _rank(right) == 0:
        result = _not_implemented()
    else:
        result = PyNumber_Power(left, right, modulo)
    _drop(left)
    _drop(right)
    return result


def _unary_result(o, op: int) -> c_ptr:
    value = pcc_capi_builtin_value(o)
    if op == 0:
        result = PyNumber_Negative(value)
    elif op == 1:
        result = PyNumber_Positive(value)
    elif op == 2:
        result = PyNumber_Absolute(value)
    elif op == 3:
        result = PyNumber_Invert(value)
    elif op == 4:
        result = PyNumber_Long(value)
    elif op == 5:
        result = PyNumber_Float(value)
    else:
        result = PyNumber_Index(value)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_negative", "ptr", ("ptr",))
def pcc_capi_value_negative(o) -> c_ptr:
    return _unary_result(o, 0)


@c_abi_typed_export("pcc_capi_value_positive", "ptr", ("ptr",))
def pcc_capi_value_positive(o) -> c_ptr:
    return _unary_result(o, 1)


@c_abi_typed_export("pcc_capi_value_absolute", "ptr", ("ptr",))
def pcc_capi_value_absolute(o) -> c_ptr:
    return _unary_result(o, 2)


@c_abi_typed_export("pcc_capi_value_invert", "ptr", ("ptr",))
def pcc_capi_value_invert(o) -> c_ptr:
    return _unary_result(o, 3)


@c_abi_typed_export("pcc_capi_value_int", "ptr", ("ptr",))
def pcc_capi_value_int(o) -> c_ptr:
    return _unary_result(o, 4)


@c_abi_typed_export("pcc_capi_value_float", "ptr", ("ptr",))
def pcc_capi_value_float(o) -> c_ptr:
    return _unary_result(o, 5)


@c_abi_typed_export("pcc_capi_value_index", "ptr", ("ptr",))
def pcc_capi_value_index(o) -> c_ptr:
    return _unary_result(o, 6)


@c_abi_typed_export("pcc_capi_value_bool", "i32", ("ptr",))
def pcc_capi_value_bool(o) -> int:
    value = pcc_capi_builtin_value(o)
    truth: int = py_obj_truthy(value)
    _drop(value)
    if truth != 0:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_text_remainder", "ptr", ("ptr", "ptr"))
def pcc_capi_text_remainder(a, b) -> c_ptr:
    """str and bytes ``%``: the left operand is the format."""
    left = pcc_capi_builtin_value(a)
    result = null()
    if is_tagged_int(left):
        return _not_implemented()
    tag: int = load_i32(left, 8)
    if tag == PY_TYPE_STR or tag == PY_TYPE_BYTES:
        result = PyNumber_Remainder(left, b)
    else:
        result = _not_implemented()
    py_decref(left)
    return result


# --- containers --------------------------------------------------------


@c_abi_typed_export("pcc_capi_value_length", "i64", ("ptr",))
def pcc_capi_value_length(o) -> int:
    value = pcc_capi_builtin_value(o)
    result: int = PyObject_Size(value)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_concat", "ptr", ("ptr", "ptr"))
def pcc_capi_value_concat(a, b) -> c_ptr:
    # The operators themselves: PySequence_Concat calls this slot.
    left = pcc_capi_builtin_value(a)
    right = pcc_capi_builtin_value(b)
    result = py_obj_add(left, right)
    _drop(left)
    _drop(right)
    return result


@c_abi_typed_export("pcc_capi_value_repeat", "ptr", ("ptr", "i64"))
def pcc_capi_value_repeat(o, count: int) -> c_ptr:
    times = py_int_from_i64(count)
    if ptr_is_null(times):
        return null()
    value = pcc_capi_builtin_value(o)
    result = py_obj_mul(value, times)
    _drop(value)
    _drop(times)
    return result


@c_abi_typed_export("pcc_capi_value_item", "ptr", ("ptr", "i64"))
def pcc_capi_value_item(o, index: int) -> c_ptr:
    value = pcc_capi_builtin_value(o)
    result = PySequence_GetItem(value, index)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_set_item", "i32", ("ptr", "i64", "ptr"))
def pcc_capi_value_set_item(o, index: int, item) -> int:
    if ptr_is_null(item):
        return PySequence_DelItem(o, index)
    return PySequence_SetItem(o, index, item)


@c_abi_typed_export("pcc_capi_value_contains", "i32", ("ptr", "ptr"))
def pcc_capi_value_contains(o, item) -> int:
    value = pcc_capi_builtin_value(o)
    wanted = pcc_capi_builtin_value(item)
    result: int = PySequence_Contains(value, wanted)
    _drop(wanted)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_subscript", "ptr", ("ptr", "ptr"))
def pcc_capi_value_subscript(o, key) -> c_ptr:
    value = pcc_capi_builtin_value(o)
    result = PyObject_GetItem(value, key)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_set_subscript", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_value_set_subscript(o, key, item) -> int:
    if ptr_is_null(item):
        return PyObject_DelItem(o, key)
    return PyObject_SetItem(o, key, item)


@c_abi_typed_export("pcc_capi_value_iter", "ptr", ("ptr",))
def pcc_capi_value_iter(o) -> c_ptr:
    value = pcc_capi_builtin_value(o)
    result = PyObject_GetIter(value)
    _drop(value)
    return result


@c_abi_typed_export("pcc_capi_value_getbuffer", "i32", ("ptr", "ptr", "i32"))
def pcc_capi_value_getbuffer(o, view, flags: int) -> int:
    """bytes' bf_getbuffer: the view owns the exact bytes it exports."""
    value = pcc_capi_builtin_value(o)
    result: int = PyObject_GetBuffer(value, view, flags)
    _drop(value)
    return result


# --- any other builtin object ------------------------------------------


@c_abi_typed_export("pcc_capi_any_repr", "ptr", ("ptr",))
def pcc_capi_any_repr(o) -> c_ptr:
    """repr() of a value the runtime made. An instance of a C type over the
    builtin one has no such value and prints as an object."""
    if is_tagged_int(o) or ptr_is_null(pcc_capi_cext_type_for_object(o)):
        return py_obj_repr(o)
    return py_obj_default_repr(o)


@c_abi_typed_export("pcc_capi_any_hash", "i64", ("ptr",))
def pcc_capi_any_hash(o) -> int:
    if is_tagged_int(o) or ptr_is_null(pcc_capi_cext_type_for_object(o)):
        return py_obj_hash(o)
    return py_obj_identity_hash(o)


@c_abi_typed_export("pcc_capi_any_richcompare", "ptr", ("ptr", "ptr", "i32"))
def pcc_capi_any_richcompare(left, right, op: int) -> c_ptr:
    if is_tagged_int(left) or ptr_is_null(pcc_capi_cext_type_for_object(left)):
        return PyObject_RichCompare(left, right, op)
    return pcc_capi_object_slot_richcompare(left, right, op)


@c_abi_typed_export("pcc_capi_any_call", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_any_call(o, args, kwds) -> c_ptr:
    return PyObject_Call(o, args, kwds)


@c_abi_typed_export("pcc_capi_type_slot_call", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_type_slot_call(type_obj, args, kwds) -> c_ptr:
    """type's tp_call, which a C metatype's own tp_call goes on to."""
    if ptr_is_null(kwds):
        kwds = global_load_ptr("py_None")
    return pcc_capi_class_to_type_new(pcc_capi_call_type_object(type_obj, args, kwds))


@c_abi_typed_export("pcc_capi_set_subtract", "ptr", ("ptr", "ptr"))
def pcc_capi_set_subtract(a, b) -> c_ptr:
    return _set_result(a, b, 0)


@c_abi_typed_export("pcc_capi_set_and", "ptr", ("ptr", "ptr"))
def pcc_capi_set_and(a, b) -> c_ptr:
    return _set_result(a, b, 1)


@c_abi_typed_export("pcc_capi_set_xor", "ptr", ("ptr", "ptr"))
def pcc_capi_set_xor(a, b) -> c_ptr:
    return _set_result(a, b, 2)


@c_abi_typed_export("pcc_capi_set_or", "ptr", ("ptr", "ptr"))
def pcc_capi_set_or(a, b) -> c_ptr:
    return _set_result(a, b, 3)


@c_abi_typed_export("pcc_capi_dict_or", "ptr", ("ptr", "ptr"))
def pcc_capi_dict_or(a, b) -> c_ptr:
    if PyDict_Check(a) == 0 or PyDict_Check(b) == 0:
        return _not_implemented()
    return PyNumber_Or(a, b)


def _set_result(a, b, op: int) -> c_ptr:
    if PyAnySet_Check(a) == 0 or PyAnySet_Check(b) == 0:
        return _not_implemented()
    if op == 0:
        return PyNumber_Subtract(a, b)
    if op == 1:
        return PyNumber_And(a, b)
    if op == 2:
        return PyNumber_Xor(a, b)
    return PyNumber_Or(a, b)


# --- filling the tokens ------------------------------------------------


def _numbers(table, integral: int, real: int) -> None:
    store_ptr(table, 0, function_addr("pcc_capi_value_add"))
    store_ptr(table, 8, function_addr("pcc_capi_value_subtract"))
    store_ptr(table, 16, function_addr("pcc_capi_value_multiply"))
    store_ptr(table, 40, function_addr("pcc_capi_value_power"))
    store_ptr(table, 48, function_addr("pcc_capi_value_negative"))
    store_ptr(table, 56, function_addr("pcc_capi_value_positive"))
    store_ptr(table, 64, function_addr("pcc_capi_value_absolute"))
    store_ptr(table, 72, function_addr("pcc_capi_value_bool"))
    store_ptr(table, 240, function_addr("pcc_capi_value_true_divide"))
    if real == 0:
        return
    store_ptr(table, 24, function_addr("pcc_capi_value_remainder"))
    store_ptr(table, 32, function_addr("pcc_capi_value_divmod"))
    store_ptr(table, 128, function_addr("pcc_capi_value_int"))
    store_ptr(table, 144, function_addr("pcc_capi_value_float"))
    store_ptr(table, 232, function_addr("pcc_capi_value_floor_divide"))
    if integral == 0:
        return
    store_ptr(table, 80, function_addr("pcc_capi_value_invert"))
    store_ptr(table, 88, function_addr("pcc_capi_value_lshift"))
    store_ptr(table, 96, function_addr("pcc_capi_value_rshift"))
    store_ptr(table, 104, function_addr("pcc_capi_value_and"))
    store_ptr(table, 112, function_addr("pcc_capi_value_xor"))
    store_ptr(table, 120, function_addr("pcc_capi_value_or"))
    store_ptr(table, 264, function_addr("pcc_capi_value_index"))


def _sequences(table) -> None:
    store_ptr(table, 0, function_addr("pcc_capi_value_length"))
    store_ptr(table, 8, function_addr("pcc_capi_value_concat"))
    store_ptr(table, 16, function_addr("pcc_capi_value_repeat"))
    store_ptr(table, 24, function_addr("pcc_capi_value_item"))
    store_ptr(table, 56, function_addr("pcc_capi_value_contains"))


def _value_type(token, make) -> None:
    store_ptr(token, 96, function_addr("pcc_capi_value_repr"))
    store_ptr(token, 128, function_addr("pcc_capi_value_hash"))
    store_ptr(token, 208, function_addr("pcc_capi_value_richcompare"))
    store_ptr(token, 320, make)  # tp_new


def _container(token, sequence, mapping) -> None:
    store_ptr(token, 112, sequence)
    if not ptr_is_null(mapping):
        store_ptr(token, 120, mapping)
    store_ptr(token, 224, function_addr("pcc_capi_value_iter"))


def _collected(token) -> None:
    """Its instances hold objects, so CPython's collector tracks them."""
    store_i64(token, 176, load_i64(token, 176) | 0x4000)  # Py_TPFLAGS_HAVE_GC


def _general(token, hashable: int) -> None:
    """The slots every object has; one filled before stays."""
    _store_missing(token, 96, function_addr("pcc_capi_any_repr"))
    if hashable != 0:
        _store_missing(token, 128, function_addr("pcc_capi_any_hash"))
    else:
        _store_missing(token, 128, global_addr("PyObject_HashNotImplemented"))
    _store_missing(token, 144, function_addr("pcc_capi_object_slot_str"))
    _store_missing(token, 152, global_addr("PyObject_GenericGetAttr"))
    _store_missing(token, 160, global_addr("PyObject_GenericSetAttr"))
    _store_missing(token, 208, function_addr("pcc_capi_any_richcompare"))


def _store_missing(token, offset: int, value) -> None:
    if ptr_is_null(load_ptr(token, offset)):
        store_ptr(token, offset, value)


def _view(token, sequence, mapping) -> None:
    store_ptr(token, 112, sequence)
    store_ptr(token, 120, mapping)
    store_ptr(token, 224, function_addr("pcc_capi_value_iter"))


@c_abi_typed_export("pcc_capi_builtin_slots_ready", "void", ())
def pcc_capi_builtin_slots_ready() -> None:
    filled = global_addr("pcc_capi_builtin_slots_filled")
    if load_i32(filled, 0) != 0:
        return
    root = global_addr("PyBaseObject_Type")
    store_ptr(root, 96, function_addr("pcc_capi_object_slot_repr"))
    store_ptr(root, 128, function_addr("pcc_capi_object_slot_hash"))
    store_ptr(root, 144, function_addr("pcc_capi_object_slot_str"))
    store_ptr(root, 152, global_addr("PyObject_GenericGetAttr"))
    store_ptr(root, 160, global_addr("PyObject_GenericSetAttr"))
    store_ptr(root, 208, function_addr("pcc_capi_object_slot_richcompare"))
    store_ptr(root, 304, function_addr("pcc_capi_object_slot_init"))
    store_ptr(root, 312, global_addr("PyType_GenericAlloc"))
    store_ptr(root, 320, function_addr("pcc_capi_object_slot_new"))
    store_ptr(root, 328, global_addr("pcc_capi_type_default_free"))
    integers = global_addr("pcc_capi_int_number_slots")
    floats = global_addr("pcc_capi_float_number_slots")
    complexes = global_addr("pcc_capi_complex_number_slots")
    formats = global_addr("pcc_capi_text_number_slots")
    _numbers(integers, 1, 1)
    _numbers(floats, 0, 1)
    _numbers(complexes, 0, 0)
    store_ptr(formats, 24, function_addr("pcc_capi_text_remainder"))
    texts = global_addr("pcc_capi_text_sequence_slots")
    lists = global_addr("pcc_capi_list_sequence_slots")
    members = global_addr("pcc_capi_contains_sequence_slots")
    _sequences(texts)
    _sequences(lists)
    store_ptr(lists, 40, function_addr("pcc_capi_value_set_item"))
    store_ptr(members, 0, function_addr("pcc_capi_value_length"))
    store_ptr(members, 56, function_addr("pcc_capi_value_contains"))
    keyed = global_addr("pcc_capi_text_mapping_slots")
    editable = global_addr("pcc_capi_list_mapping_slots")
    store_ptr(keyed, 0, function_addr("pcc_capi_value_length"))
    store_ptr(keyed, 8, function_addr("pcc_capi_value_subscript"))
    store_ptr(editable, 0, function_addr("pcc_capi_value_length"))
    store_ptr(editable, 8, function_addr("pcc_capi_value_subscript"))
    store_ptr(editable, 16, function_addr("pcc_capi_value_set_subscript"))
    buffers = global_addr("pcc_capi_bytes_buffer_slots")
    store_ptr(buffers, 0, function_addr("pcc_capi_value_getbuffer"))
    _value_type(global_addr("PyLong_Type"), function_addr("pcc_capi_int_new"))
    store_ptr(global_addr("PyLong_Type"), 104, integers)
    _value_type(global_addr("PyBool_Type"), function_addr("pcc_capi_int_new"))
    store_ptr(global_addr("PyBool_Type"), 104, integers)
    _value_type(global_addr("PyFloat_Type"), function_addr("pcc_capi_float_new"))
    store_ptr(global_addr("PyFloat_Type"), 104, floats)
    _value_type(global_addr("PyComplex_Type"), function_addr("pcc_capi_complex_new"))
    store_ptr(global_addr("PyComplex_Type"), 104, complexes)
    text = global_addr("PyUnicode_Type")
    _value_type(text, function_addr("pcc_capi_str_new"))
    store_ptr(text, 144, function_addr("pcc_capi_value_str"))
    store_ptr(text, 56, function_addr("pcc_capi_held_value_dealloc"))
    store_ptr(text, 104, formats)
    _container(text, texts, keyed)
    data = global_addr("PyBytes_Type")
    _value_type(data, function_addr("pcc_capi_bytes_type_new"))
    store_ptr(data, 144, function_addr("pcc_capi_value_repr"))  # str(b"") is its repr
    store_ptr(data, 56, function_addr("pcc_capi_held_value_dealloc"))
    store_ptr(data, 104, formats)
    store_ptr(data, 168, buffers)
    store_ptr(data, 312, function_addr("pcc_capi_bytes_alloc"))
    _container(data, texts, keyed)
    _container(global_addr("PyTuple_Type"), texts, keyed)
    _container(global_addr("PyList_Type"), lists, editable)
    _container(global_addr("PyByteArray_Type"), lists, editable)
    store_ptr(global_addr("PyByteArray_Type"), 168, buffers)
    store_ptr(global_addr("PyMemoryView_Type"), 168, buffers)
    _container(global_addr("PyDict_Type"), members, editable)
    _container(global_addr("PySet_Type"), members, null())
    _container(global_addr("PyFrozenSet_Type"), members, null())
    views = global_addr("pcc_capi_view_sequence_slots")
    store_ptr(views, 0, function_addr("pcc_capi_value_length"))
    store_ptr(views, 24, function_addr("pcc_capi_value_item"))
    ranges = global_addr("pcc_capi_range_sequence_slots")
    store_ptr(ranges, 0, function_addr("pcc_capi_value_length"))
    store_ptr(ranges, 24, function_addr("pcc_capi_value_item"))
    store_ptr(ranges, 56, function_addr("pcc_capi_value_contains"))
    _view(global_addr("PyMemoryView_Type"), views, editable)
    _view(global_addr("PyRange_Type"), ranges, keyed)
    truths = global_addr("pcc_capi_truth_number_slots")
    store_ptr(truths, 72, function_addr("pcc_capi_value_bool"))
    store_ptr(global_addr("_PyNone_Type"), 104, truths)
    store_ptr(global_addr("_PyNotImplemented_Type"), 104, truths)
    store_ptr(global_addr("PyRange_Type"), 104, truths)
    unions = global_addr("pcc_capi_dict_number_slots")
    store_ptr(unions, 120, function_addr("pcc_capi_dict_or"))
    store_ptr(global_addr("PyDict_Type"), 104, unions)
    sets = global_addr("pcc_capi_set_number_slots")
    store_ptr(sets, 8, function_addr("pcc_capi_set_subtract"))
    store_ptr(sets, 104, function_addr("pcc_capi_set_and"))
    store_ptr(sets, 112, function_addr("pcc_capi_set_xor"))
    store_ptr(sets, 120, function_addr("pcc_capi_set_or"))
    store_ptr(global_addr("PySet_Type"), 104, sets)
    store_ptr(global_addr("PyFrozenSet_Type"), 104, sets)
    store_ptr(global_addr("PyFunction_Type"), 136, function_addr("pcc_capi_any_call"))
    store_ptr(global_addr("PyCFunction_Type"), 136, function_addr("pcc_capi_any_call"))
    store_ptr(global_addr("PyType_Type"), 136, function_addr("pcc_capi_type_slot_call"))
    _general(global_addr("PyList_Type"), 0)
    _general(global_addr("PyDict_Type"), 0)
    _general(global_addr("PySet_Type"), 0)
    _general(global_addr("PyByteArray_Type"), 0)
    _general(global_addr("PyTuple_Type"), 1)
    _general(global_addr("PyFrozenSet_Type"), 1)
    _general(global_addr("PyRange_Type"), 1)
    _general(global_addr("PySlice_Type"), 1)
    _general(global_addr("PyMemoryView_Type"), 1)
    _general(global_addr("PyModule_Type"), 1)
    _general(global_addr("PyFunction_Type"), 1)
    _general(global_addr("PyCFunction_Type"), 1)
    _general(global_addr("_PyNone_Type"), 1)
    _general(global_addr("_PyNotImplemented_Type"), 1)
    _general(global_addr("PyEllipsis_Type"), 1)
    _collected(global_addr("PyList_Type"))
    _collected(global_addr("PyDict_Type"))
    _collected(global_addr("PySet_Type"))
    _collected(global_addr("PyFrozenSet_Type"))
    _collected(global_addr("PyTuple_Type"))
    _collected(global_addr("PySlice_Type"))
    _collected(global_addr("PyMemoryView_Type"))
    _collected(global_addr("PyModule_Type"))
    _collected(global_addr("PyFunction_Type"))
    _collected(global_addr("PyCFunction_Type"))
    # The size a C type inherits when it names none of its own.
    store_i64(global_addr("PyFloat_Type"), 40, 32)
    store_i64(global_addr("PyComplex_Type"), 40, 40)
    store_i64(text, 40, 40)
    store_i64(data, 40, 48)
    store_i32(filled, 0, 1)
