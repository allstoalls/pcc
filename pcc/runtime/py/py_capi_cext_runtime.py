"""pcc-Python owners for the C-extension object dispatch surface.

Replaces the pcc_capi_cext_object_* / pcc_capi_cext_* slot-dispatch block of
the removed py_capi_shim.c.  These drive the C-extension PyTypeObject slots (tp_iter,
tp_repr, tp_iternext, tp_getattro, tp_setattro, mp_subscript, sq_item,
tp_call, nb_bool, tp_richcompare, nb_absolute, binary nb_* slots) on behalf
of the migrated C-API object/number/attr surfaces.

_typeobject layout (52 x 8-byte words = 416 bytes, fake-libc _typeobject):
  tp_repr@96, tp_as_number@104, tp_as_sequence@112, tp_as_mapping@120,
  tp_hash@128, tp_call@136, tp_getattro@152, tp_setattro@160, tp_flags@176,
  tp_richcompare@208, tp_iter@224, tp_iternext@232, tp_base@264,
  tp_dictoffset@296, tp_init@304, tp_alloc@312, tp_new@320,
  tp_version_tag@392,
  tp_vectorcall@408
PccCapiNumberMethods (mirror of CPython PyNumberMethods, offsets in words):
  nb_add@0, nb_subtract@8, nb_multiply@16, nb_remainder@24, nb_divmod@32,
  nb_power@40, nb_negative@48, nb_positive@56, nb_absolute@64, nb_bool@72,
  nb_invert@80, nb_lshift@88, nb_rshift@96, nb_and@104, nb_xor@112, nb_or@120,
  nb_int@128, nb_reserved@136, nb_float@144, nb_inplace_add@152,
  nb_inplace_subtract@160, nb_inplace_multiply@168, nb_inplace_remainder@176,
  nb_inplace_power@184, nb_inplace_lshift@192, nb_inplace_rshift@200,
  nb_inplace_and@208, nb_inplace_xor@216, nb_inplace_or@224,
  nb_floor_divide@232, nb_true_divide@240, nb_inplace_floor_divide@248,
  nb_inplace_true_divide@256, nb_index@264, nb_matrix_multiply@272,
  nb_inplace_matrix_multiply@280
PccCapiMappingMethods: mp_length@0, mp_subscript@8, mp_ass_subscript@16
PccCapiSequenceMethods: sq_length@0, sq_concat@8, sq_repeat@16, sq_item@24,
  sq_ass_item@40, sq_contains@56, sq_inplace_concat@64, sq_inplace_repeat@72
The registry uses the generated PY_TYPE_CEXT_TAG_BASE boundary.

Owned surface (stable C ABI names):

  pcc_capi_cext_object_iter, pcc_capi_cext_object_repr,
  pcc_capi_cext_object_next, pcc_capi_cext_object_is_iterator,
  pcc_capi_cext_object_getitem, pcc_capi_cext_object_setitem,
  pcc_capi_cext_object_contains, pcc_capi_cext_object_hash,
  pcc_capi_cext_object_getattr,
  pcc_capi_cext_object_setattr, pcc_capi_cext_object_is_callable,
  pcc_capi_call_cext_object, pcc_capi_cext_truthy,
  pcc_capi_cext_object_str,
  pcc_capi_cext_richcompare_bool, pcc_capi_cext_richcompare_object,
  pcc_capi_cext_unary_number, pcc_capi_cext_binary_number,
  pcc_capi_cext_number_operands,
  pcc_capi_cext_inplace_number, pcc_capi_cext_ternary_power,
  pcc_capi_type_object_is_callable
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_GC_DEALLOCATING,
    PY_FLAG_GC_TRACKED,
    PY_TYPE_BOOL,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_NONE,
    PY_TYPE_STR,
    PY_TYPE_USER_CLASS_START,
)

from pcc import i64
from pcc.extern import c_abi_typed_export, c_double, c_int32, c_int64, c_long, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i64,
    cstr,
    define_thread_local_ptr_null,
    f32_narrow,
    f64_bits,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    i64_to_float,
    is_tagged_int,
    load_f64,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_f32,
    store_f64,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
    target_sys_platform,
)

pcc_extension_call_i32_ptr1 = extern("pcc_extension_call_i32_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr1 = extern("pcc_extension_call_i64_ptr1", (c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr2 = extern("pcc_extension_call_i64_ptr2", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr3 = extern("pcc_extension_call_i64_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_extension_call_i64_ptr_i64_ptr = extern("pcc_extension_call_i64_ptr_i64_ptr", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_extension_call_ptr1 = extern("pcc_extension_call_ptr1", (c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr2 = extern("pcc_extension_call_ptr2", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr3 = extern("pcc_extension_call_ptr3", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_extension_call_ptr_ptr_i64 = extern("pcc_extension_call_ptr_ptr_i64", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_extension_call_ptr_ptr_ptr_i32 = extern("pcc_extension_call_ptr_ptr_ptr_i32", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
pcc_extension_call_void_ptr1 = extern("pcc_extension_call_void_ptr1", (c_ptr, c_ptr), c_void)


pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)


pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_class_to_type_new = extern("pcc_capi_class_to_type_new", (c_ptr,), c_ptr)
pcc_capi_type_to_value = extern("pcc_capi_type_to_value", (c_ptr,), c_ptr)
pcc_capi_type_to_value_new = extern("pcc_capi_type_to_value_new", (c_ptr,), c_ptr)
py_type_of = extern("pcc_py_type_of", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
PyErr_SetNone = extern("PyErr_SetNone", (c_ptr,), c_void)
PyIndex_Check = extern("PyIndex_Check", (c_ptr,), c_int32)
PyNumber_AsSsize_t = extern("PyNumber_AsSsize_t", (c_ptr, c_ptr), c_int64)
PyUnicode_Check = extern("PyUnicode_Check", (c_ptr,), c_int32)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_binary_type_error = extern("py_raise_binary_type_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_order_type_error = extern("py_raise_order_type_error", (c_ptr, c_ptr, c_int64), c_void)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr),
    c_ptr,
)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_cext_tag_for = extern("pcc_capi_cext_tag_for", (c_ptr,), c_int32)
pcc_capi_is_type_object = extern("pcc_capi_is_type_object", (c_ptr,), c_int64)
pcc_capi_type_has_class = extern("pcc_capi_type_has_class", (c_ptr,), c_int64)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_is_seqiter = extern("pcc_capi_is_seqiter", (c_ptr,), c_int64)
pcc_capi_seqiter_next = extern("pcc_capi_seqiter_next", (c_ptr,), c_ptr)
PySeqIter_New = extern("PySeqIter_New", (c_ptr,), c_ptr)
pcc_capi_type = extern("pcc_capi_type", (c_ptr,), c_ptr)
pcc_capi_exception_type = extern("pcc_capi_exception_type", (c_ptr,), c_ptr)
py_exc_state_attr = extern("py_exc_state_attr", (c_ptr, c_ptr), c_ptr)
py_exc_state_setattr = extern("py_exc_state_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_builtin_exception_member = extern("py_builtin_exception_member", (c_ptr, c_ptr), c_ptr)
PyObject_GenericSetAttr = extern("PyObject_GenericSetAttr", (c_ptr, c_ptr, c_ptr), c_int32)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_obj_richcompare = extern("py_obj_richcompare", (c_ptr, c_ptr, c_int64), c_ptr)
py_obj_add = extern("py_obj_add", (c_ptr, c_ptr), c_ptr)
py_obj_sub = extern("py_obj_sub", (c_ptr, c_ptr), c_ptr)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_pow = extern("py_obj_pow", (c_ptr, c_ptr), c_ptr)
py_obj_truediv = extern("py_obj_truediv", (c_ptr, c_ptr), c_ptr)
pcc_capi_builtin_kind = extern("pcc_capi_builtin_kind", (c_ptr,), c_int64)
pcc_capi_builtin_value = extern("pcc_capi_builtin_value", (c_ptr,), c_ptr)
PyType_IsSubtype = extern("PyType_IsSubtype", (c_ptr, c_ptr), c_int32)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
PyBool_FromLong = extern("PyBool_FromLong", (c_int64,), c_ptr)
PyFloat_FromDouble = extern("PyFloat_FromDouble", (c_double,), c_ptr)
PyLong_FromLong = extern("PyLong_FromLong", (c_int64,), c_ptr)
PyLong_FromLongLong = extern("PyLong_FromLongLong", (c_int64,), c_ptr)
PyLong_FromUnsignedLong = extern("PyLong_FromUnsignedLong", (c_int64,), c_ptr)
PyLong_FromUnsignedLongLong = extern("PyLong_FromUnsignedLongLong", (c_int64,), c_ptr)
PyUnicode_FromString = extern("PyUnicode_FromString", (c_ptr,), c_ptr)
PyUnicode_FromStringAndSize = extern("PyUnicode_FromStringAndSize", (c_ptr, c_int64), c_ptr)
PyObject_HashNotImplemented = extern("PyObject_HashNotImplemented", (c_ptr,), c_int64)

# ABI slot offsets and tag values stay literal at their use sites. Library
# modules do not execute module initialization, so top-level numeric constants
# would otherwise become zero-initialized ``.modvar.`` globals.


def _type_error(message) -> None:
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR


def _runtime_error(message) -> None:
    py_raise_owned(py_exc_new(7, message))  # PY_EXC_RUNTIMEERROR


def _value_error(message) -> None:
    py_raise_owned(py_exc_new(2, message))  # PY_EXC_VALUEERROR


def _signed_i32_result(value: int) -> int:
    # The available indirect-call primitive returns i64, while CPython's
    # objobjargproc/ssizeobjargproc slots return C int.  AArch64 zero-extends
    # w0, so normalize the low word before testing the conventional -1 error.
    low: int = value & 4294967295
    if low >= 2147483648:
        return low - 4294967296
    return low


def _cext_offset(o) -> int:
    if ptr_is_null(o) or is_tagged_int(o):
        return -1
    tag: int = load_i32(o, 8)
    return tag - (PY_TYPE_CEXT_TAG_BASE)


def _cext_require_result(result, helper, message) -> c_ptr:
    """Preserve a slot exception or synthesize one for an invalid NULL."""
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper, message)
    return pcc_capi_type_to_value_new(result)


@c_abi_typed_export("pcc_capi_cext_object_iter", "ptr", ("ptr",))
def pcc_capi_cext_object_iter(o) -> c_ptr:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return null()
    iter_slot = load_ptr(type_obj, (224))
    if ptr_is_null(iter_slot):
        # CPython's PyObject_GetIter: a type without tp_iter whose
        # tp_as_sequence has sq_item iterates o[0], o[1], ... until
        # IndexError (protobuf's descriptor containers have no tp_iter).
        sequence = load_ptr(type_obj, (112))
        if ptr_is_null(sequence) or ptr_is_null(load_ptr(sequence, (24))):
            return null()
        return PySeqIter_New(o)
    result = pcc_extension_call_ptr1(iter_slot, o)
    return _cext_require_result(
        result,
        cstr("C extension tp_iter"),
        cstr("tp_iter returned NULL without setting an exception"),
    )


@c_abi_typed_export("pcc_capi_cext_object_repr", "ptr", ("ptr",))
def pcc_capi_cext_object_repr(o) -> c_ptr:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return null()
    repr_slot = load_ptr(type_obj, (96))
    if ptr_is_null(repr_slot):
        return null()
    result = pcc_extension_call_ptr1(repr_slot, o)
    return _cext_require_result(
        result,
        cstr("C extension tp_repr"),
        cstr("tp_repr returned NULL without setting an exception"),
    )


@c_abi_typed_export("pcc_capi_cext_object_str", "ptr", ("ptr",))
def pcc_capi_cext_object_str(o) -> c_ptr:
    """str(o) for a C-extension object: its type's tp_str, which object's
    token gives every type that has none.  NULL without an exception when the
    type was never readied."""
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return null()
    str_slot = load_ptr(type_obj, 144)
    if ptr_is_null(str_slot):
        return pcc_capi_cext_object_repr(o)
    result = pcc_extension_call_ptr1(str_slot, o)
    if not ptr_is_null(result) and PyUnicode_Check(result) == 0:
        py_raise_type_named_error(cstr("__str__ returned non-string (type "), result, cstr(")"))
        py_decref(result)
        return null()
    return _cext_require_result(
        result,
        cstr("C extension tp_str"),
        cstr("tp_str returned NULL without setting an exception"),
    )


@c_abi_typed_export("pcc_capi_cext_object_next", "ptr", ("ptr",))
def pcc_capi_cext_object_next(o) -> c_ptr:
    if pcc_capi_is_seqiter(o) != 0:
        result = pcc_capi_seqiter_next(o)
    else:
        type_obj = pcc_capi_cext_type_for_object(o)
        if ptr_is_null(type_obj):
            return null()
        next_slot = load_ptr(type_obj, (232))
        if ptr_is_null(next_slot):
            return null()
        result = pcc_extension_call_ptr1(next_slot, o)
    if ptr_is_null(result) and py_err_occurred() == 0:
        PyErr_SetNone(global_load_ptr("PyExc_StopIteration"))
    return pcc_capi_type_to_value_new(result)


@c_abi_typed_export("pcc_capi_cext_object_is_iterator", "i64", ("ptr",))
def pcc_capi_cext_object_is_iterator(o) -> int:
    if pcc_capi_is_seqiter(o) != 0:
        return 1
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return 0
    if ptr_is_null(load_ptr(type_obj, (232))):
        return 0
    return 1


def _slot_type(o) -> c_ptr:
    """The C type whose slots answer for ``o``, NULL when it has none. A
    static type object has no C type in its tag: ob_type is its metatype."""
    type_obj = pcc_capi_cext_type_for_object(o)
    if (ptr_is_null(type_obj) and not ptr_is_null(o) and not is_tagged_int(o)
            and load_i32(o, 8) == PY_TYPE_NONE and not ptr_eq(o, global_load_ptr("py_None"))
            and pcc_capi_is_type_object(o) != 0):
        return load_ptr(o, 16)
    return type_obj


@c_abi_typed_export("pcc_capi_cext_object_getitem", "ptr", ("ptr", "ptr"))
def pcc_capi_cext_object_getitem(o, key) -> c_ptr:
    type_obj = _slot_type(o)
    if ptr_is_null(type_obj):
        return null()
    mapping = load_ptr(type_obj, (120))
    if not ptr_is_null(mapping):
        subscript = load_ptr(mapping, (8))
        if not ptr_is_null(subscript):
            result = pcc_extension_call_ptr2(subscript, o, pcc_capi_class_to_type(key))
            return _cext_require_result(
                result,
                cstr("C extension mp_subscript"),
                cstr("mp_subscript returned NULL without setting an exception"),
            )
    sequence = load_ptr(type_obj, (112))
    if not ptr_is_null(sequence):
        item = load_ptr(sequence, (24))
        if not ptr_is_null(item):
            index: int = _sequence_index(o, sequence, key)
            if py_err_occurred() != 0:
                return null()
            result = pcc_extension_call_ptr_ptr_i64(item, o, index)
            return _cext_require_result(
                result,
                cstr("C extension sq_item"),
                cstr("sq_item returned NULL without setting an exception"),
            )
    return null()


def _sequence_index(o, sequence, key) -> int:
    """The index sq_item or sq_ass_item gets for ``o[key]``: an integer by
    the index protocol, counted from the end when it is negative and the type
    has sq_length.  -1 with an exception for a key that is no integer."""
    if PyIndex_Check(key) == 0:
        py_raise_type_named_error(cstr("sequence index must be integer, not '"), key, cstr("'"))
        return -1
    index: int = PyNumber_AsSsize_t(key, global_load_ptr("PyExc_IndexError"))
    if py_err_occurred() != 0 or index >= 0:
        return index
    length_slot = load_ptr(sequence, 0)
    if ptr_is_null(length_slot):
        return index
    length: int = pcc_extension_call_i64_ptr1(length_slot, o)
    if length < 0:
        return -1
    return index + length


@c_abi_typed_export(
    "pcc_capi_cext_object_setitem", "i64", ("ptr", "ptr", "ptr")
)
def pcc_capi_cext_object_setitem(o, key, value) -> int:
    """``o[key] = value``, or ``del o[key]`` when value is NULL."""
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        _type_error(cstr("object does not support item assignment"))
        return -1
    mapping = load_ptr(type_obj, 120)  # tp_as_mapping
    if not ptr_is_null(mapping):
        assign = load_ptr(mapping, 16)  # mp_ass_subscript
        if not ptr_is_null(assign):
            result: int = _signed_i32_result(
                pcc_extension_call_i64_ptr3(assign, o, pcc_capi_class_to_type(key), pcc_capi_class_to_type(value))
            )
            if result < 0 and py_err_occurred() == 0:
                _runtime_error(
                    cstr(
                        "mp_ass_subscript returned failure without setting an exception"
                    )
                )
            return result
    sequence = load_ptr(type_obj, 112)  # tp_as_sequence
    if not ptr_is_null(sequence):
        assign = load_ptr(sequence, 40)  # sq_ass_item
        if not ptr_is_null(assign):
            index: int = _sequence_index(o, sequence, key)
            if py_err_occurred() != 0:
                return -1
            result = _signed_i32_result(
                pcc_extension_call_i64_ptr_i64_ptr(assign, o, index, pcc_capi_class_to_type(value))
            )
            if result < 0 and py_err_occurred() == 0:
                _runtime_error(
                    cstr(
                        "sq_ass_item returned failure without setting an exception"
                    )
                )
            return result
    if ptr_is_null(value):
        if not ptr_is_null(sequence) and PyIndex_Check(key) != 0:
            py_raise_type_named_error(cstr("'"), o, cstr("' object doesn't support item deletion"))
        else:
            py_raise_type_named_error(cstr("'"), o, cstr("' object does not support item deletion"))
        return -1
    py_raise_type_named_error(cstr("'"), o, cstr("' object does not support item assignment"))
    return -1


@c_abi_typed_export("pcc_capi_cext_object_length", "i64", ("ptr",))
def pcc_capi_cext_object_length(o) -> int:
    # len() for a cext object: mp_length@0 of tp_as_mapping@120, else
    # sq_length@0 of tp_as_sequence@112. Returns -1 when neither slot
    # exists so py_obj_len can fall through instead of reporting 0.
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return -1
    mapping = load_ptr(type_obj, (120))
    if not ptr_is_null(mapping):
        mlen = load_ptr(mapping, (0))
        if not ptr_is_null(mlen):
            result: int = pcc_extension_call_i64_ptr1(mlen, o)
            if result < 0:
                py_runtime_error_if_unset(
                    cstr("C extension mp_length"),
                    cstr(
                        "mp_length returned a negative result without setting an exception"
                    ),
                )
            return result
    sequence = load_ptr(type_obj, (112))
    if not ptr_is_null(sequence):
        slen = load_ptr(sequence, (0))
        if not ptr_is_null(slen):
            result = pcc_extension_call_i64_ptr1(slen, o)
            if result < 0:
                py_runtime_error_if_unset(
                    cstr("C extension sq_length"),
                    cstr(
                        "sq_length returned a negative result without setting an exception"
                    ),
                )
            return result
    return -1


@c_abi_typed_export("pcc_capi_cext_object_contains", "i64", ("ptr", "ptr"))
def pcc_capi_cext_object_contains(o, item) -> int:
    # ``item in o`` for a cext object: sq_contains@56 of tp_as_sequence@112.
    # Returns 1 or 0, -1 with an exception set, or -2 when the type has no
    # sq_contains so py_obj_contains can fall through to __contains__.
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return -2
    sequence = load_ptr(type_obj, 112)  # tp_as_sequence
    if ptr_is_null(sequence):
        return -2
    contains = load_ptr(sequence, 56)  # sq_contains
    if ptr_is_null(contains):
        return -2
    result: int = _signed_i32_result(pcc_extension_call_i64_ptr2(contains, o, pcc_capi_class_to_type(item)))
    if result < 0:
        py_runtime_error_if_unset(
            cstr("C extension sq_contains"),
            cstr("sq_contains returned failure without setting an exception"),
        )
        return -1
    if result > 0:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_cext_object_hash", "i64", ("ptr", "ptr"))
def pcc_capi_cext_object_hash(o, handled) -> int:
    # hash() for a cext object.  pcc's PyType_Ready copies no slots, so walk
    # tp_base the way CPython's inherit_slots copies tp_hash: together with
    # tp_richcompare, from the nearest type defining either.  A type whose
    # nearest definition is tp_richcompare alone is unhashable (CPython sets
    # its tp_hash to PyObject_HashNotImplemented).  Stores 0 in *handled when
    # no type up to the chain's end defines either, so py_obj_hash keeps its
    # own answer.
    store_i64(handled, 0, 0)
    type_obj = pcc_capi_cext_type_for_object(o)
    guard: int = 0
    while not ptr_is_null(type_obj) and guard < 64:
        hash_slot = load_ptr(type_obj, 128)  # tp_hash
        if not ptr_is_null(hash_slot):
            store_i64(handled, 0, 1)
            return pcc_extension_call_i64_ptr1(hash_slot, o)
        if not ptr_is_null(load_ptr(type_obj, 208)):  # tp_richcompare
            store_i64(handled, 0, 1)
            return PyObject_HashNotImplemented(o)
        type_obj = load_ptr(type_obj, 264)  # tp_base
        guard += 1
    return 0


@c_abi_typed_export("pcc_capi_cext_object_getattr", "ptr", ("ptr", "ptr"))
def pcc_capi_cext_object_getattr(o, name) -> c_ptr:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj) or ptr_is_null(name):
        return null()
    name_obj = py_str_new(name, strlen(name))
    if ptr_is_null(name_obj):
        return null()
    getattro = load_ptr(type_obj, (152))
    if not ptr_is_null(getattro):
        result = pcc_extension_call_ptr2(getattro, o, name_obj)
    else:
        result = pcc_capi_cext_object_attribute(o, name_obj)
    result = _cext_require_result(
        result,
        cstr("C extension tp_getattro"),
        cstr("tp_getattro returned NULL without setting an exception"),
    )
    py_decref(name_obj)
    return result


@c_abi_typed_export("pcc_capi_cext_object_setattr", "i64", ("ptr", "ptr", "ptr"))
def pcc_capi_cext_object_setattr(o, name, value) -> int:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj) or ptr_is_null(name):
        return -1
    name_obj = py_str_new(name, strlen(name))
    if ptr_is_null(name_obj):
        return -1
    setattro = load_ptr(type_obj, (160))
    if not ptr_is_null(setattro):
        result = _signed_i32_result(pcc_extension_call_i64_ptr3(setattro, o, name_obj, pcc_capi_class_to_type(value)))
    else:
        result = PyObject_GenericSetAttr(o, name_obj, value)
    if result != 0:
        py_runtime_error_if_unset(
            cstr("C extension tp_setattro"),
            cstr("tp_setattro returned failure without setting an exception"),
        )
    py_decref(name_obj)
    return result


@c_abi_typed_export("pcc_capi_cext_object_is_callable", "i64", ("ptr",))
def pcc_capi_cext_object_is_callable(callable) -> int:
    offset = _cext_offset(callable)
    if offset < 0:
        return 0
    type_obj = pcc_capi_cext_type_at(offset)
    if ptr_is_null(type_obj):
        return 0
    if ptr_is_null(load_ptr(type_obj, (136))):
        return 0
    return 1


@c_abi_typed_export("pcc_capi_call_cext_object", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_call_cext_object(callable, args, kwargs) -> c_ptr:
    if pcc_capi_cext_object_is_callable(callable) == 0:
        pcc_capi_raise_joined(
            3, cstr("'"), load_ptr(pcc_capi_type(callable), 32), cstr("' object is not callable"), null(), null(),
        )
        return null()
    type_obj = pcc_capi_cext_type_at(_cext_offset(callable))
    tp_call = load_ptr(type_obj, (136))
    # tp_call's kwargs contract is NULL-or-dict; the runtime passes py_None
    # for "no kwargs", normalize it (mirrors the C shim).
    call_kwargs = kwargs
    if not ptr_is_null(kwargs) and ptr_eq(kwargs, global_load_ptr("py_None")):
        call_kwargs = null()
    result = pcc_extension_call_ptr3(tp_call, callable, args, call_kwargs)
    if ptr_is_null(result) and py_err_occurred() == 0:
        py_runtime_error_if_unset(
            cstr("C extension tp_call"),
            cstr("C extension tp_call returned NULL without setting an exception"),
        )
    return pcc_capi_type_to_value_new(result)


@c_abi_typed_export("pcc_capi_cext_truthy", "i64", ("ptr",))
def pcc_capi_cext_truthy(value) -> int:
    type_obj = pcc_capi_cext_type_for_object(value)
    if ptr_is_null(type_obj):
        return 1
    methods = load_ptr(type_obj, (104))
    slot = null()
    if not ptr_is_null(methods):
        slot = load_ptr(methods, (72))
    if ptr_is_null(slot):
        # Without nb_bool a type's length decides, and without a length the
        # object is true.
        length: int = pcc_capi_cext_object_length(value)
        if length > 0:
            return 1
        if length == 0:
            return 0
        if py_err_occurred() != 0:
            return -1
        return 1
    # nb_bool is an inquiry: int (*)(PyObject *). Read the C int, not a
    # pointer the comparisons below would treat as a Python object.
    result: int = pcc_extension_call_i32_ptr1(slot, value)
    if result < 0:
        if py_err_occurred() == 0:
            _runtime_error(
                cstr("nb_bool returned a negative result without an exception")
            )
        return -1
    if result != 0:
        return 1
    return 0


def _swapped_richcompare_op(op: int) -> int:
    # op codes: 0=LT 1=LE 2=EQ 3=NE 4=GT 5=GE; swapped = GT GE EQ NE LT LE.
    # if-chain, not a module-level tuple: library builds zero module consts.
    if op == 0:
        return 4
    if op == 1:
        return 5
    if op == 2:
        return 2
    if op == 3:
        return 3
    if op == 4:
        return 0
    if op == 5:
        return 1
    return -1


@c_abi_typed_export("pcc_capi_cext_richcompare_bool", "i64", ("ptr", "ptr", "i32"))
def pcc_capi_cext_richcompare_bool(left, right, op: int) -> int:
    """The truth of ``left <op> right``: 1 or 0, -1 with an exception."""
    result = pcc_capi_cext_richcompare_object(left, right, op)
    if ptr_is_null(result):
        return -1
    truth: int = py_obj_truthy(result)
    py_decref(result)
    if py_err_occurred() != 0:
        return -1
    if truth != 0:
        return 1
    return 0


def _comparison_name(op: int) -> c_ptr:
    if op == 0:
        return cstr("__lt__")
    if op == 1:
        return cstr("__le__")
    if op == 2:
        return cstr("__eq__")
    if op == 3:
        return cstr("__ne__")
    if op == 4:
        return cstr("__gt__")
    return cstr("__ge__")


def _declined() -> c_ptr:
    value = global_load_ptr("py_NotImplemented")
    py_incref(value)
    return value


def _is_declined(value) -> int:
    """1 for NotImplemented, whose reference is dropped here."""
    if ptr_is_null(value) or not ptr_eq(value, global_load_ptr("py_NotImplemented")):
        return 0
    py_decref(value)
    return 1


def _is_class_instance(o) -> int:
    """Whether a class statement without a C base made o's class."""
    if is_tagged_int(o):
        return 0
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        return 1
    return 0


def _comparison_answer(o, type_obj, other, op: int) -> c_ptr:
    """One operand's rich comparison: a new reference, NotImplemented
    included, or NULL with an exception."""
    if not ptr_is_null(type_obj):
        slot = load_ptr(type_obj, 208)  # tp_richcompare
        if ptr_is_null(slot):
            return _declined()
        # The slot's own result (a NumPy array for an elementwise ``==``).
        return _cext_require_result(
            pcc_extension_call_ptr_ptr_ptr_i32(slot, o, pcc_capi_class_to_type(other), op),
            cstr("C extension tp_richcompare"),
            cstr("tp_richcompare returned NULL without setting an exception"),
        )
    if _is_class_instance(o) == 0:
        return _declined()
    selected = stack_alloc(8)
    store_i64(selected, 0, 0)
    result = py_user_special_dispatch(o, _comparison_name(op), other, null(), 1, 7, null(), selected)
    if load_i64(selected, 0) != 0:
        return result
    if op == 3:
        # object.__ne__ inverts the class's own __eq__.
        equal = py_user_special_dispatch(o, cstr("__eq__"), other, null(), 1, 7, null(), selected)
        if load_i64(selected, 0) != 0:
            if ptr_is_null(equal):
                return null()
            truth: int = py_obj_truthy(equal)
            py_decref(equal)
            if py_err_occurred() != 0:
                return null()
            return PyBool_FromLong(1 if truth == 0 else 0)
    return _declined()


@c_abi_typed_export("pcc_capi_cext_richcompare_object", "ptr", ("ptr", "ptr", "i32"))
def pcc_capi_cext_richcompare_object(left, right, op: int) -> c_ptr:
    """``left <op> right`` as a value when an operand is a C-extension
    object: do_richcompare's order, the reflected comparison first when the
    right type derives from the left one.  A new reference, or NULL with an
    exception."""
    swapped_op = _swapped_richcompare_op(op)
    if swapped_op < 0:
        _value_error(cstr("invalid rich-compare operation"))
        return null()
    left_type = pcc_capi_cext_type_for_object(left)
    right_type = pcc_capi_cext_type_for_object(right)
    reflected: int = 0
    if not ptr_is_null(right_type) and not ptr_eq(left_type, right_type):
        if PyType_IsSubtype(right_type, pcc_capi_type(left)) != 0:
            result = _comparison_answer(right, right_type, left, swapped_op)
            if _is_declined(result) == 0:
                return result
            reflected = 1
    number = _complex_operand(left, right_type, right)
    if ptr_is_null(number):
        result = _comparison_answer(left, left_type, right, op)
    elif op == 2 or op == 3:
        result = py_obj_richcompare(left, number, op)
        py_decref(number)
    else:
        result = _declined()
        py_decref(number)
    if _is_declined(result) == 0:
        return result
    if reflected == 0:
        result = _comparison_answer(right, right_type, left, swapped_op)
        if _is_declined(result) == 0:
            return result
    if op == 2 or op == 3:
        same: int = 0
        if ptr_eq(left, right):
            same = 1
        return PyBool_FromLong(same if op == 2 else 1 - same)
    py_raise_order_type_error(left, right, op)
    return null()


@c_abi_typed_export("pcc_capi_cext_unary_number", "ptr", ("ptr", "i64"))
def pcc_capi_cext_unary_number(o, offset: int) -> c_ptr:
    """The nb_negative (48), nb_positive (56), nb_absolute (64) or nb_invert
    (80) slot's result, NULL without an exception when o's type has none."""
    slot = _number_slot_of(pcc_capi_cext_type_for_object(o), offset)
    if ptr_is_null(slot):
        return null()
    return _cext_require_result(
        pcc_extension_call_ptr1(slot, o),
        cstr("C extension unary operator"),
        cstr("unary number slot returned NULL without setting an exception"),
    )


# Operator codes: 0 +, 1 -, 2 *, 3 %, 4 divmod, 5 **, 6 <<, 7 >>, 8 &, 9 ^,
# 10 |, 11 //, 12 /, 13 @.


def _number_offset(op: int) -> int:
    if op <= 5:
        return op * 8
    if op <= 10:
        return 88 + (op - 6) * 8
    if op == 11:
        return 232
    if op == 12:
        return 240
    return 272


def _operator_method(op: int, reflected: int) -> c_ptr:
    if op == 0:
        return cstr("__add__") if reflected == 0 else cstr("__radd__")
    if op == 1:
        return cstr("__sub__") if reflected == 0 else cstr("__rsub__")
    if op == 2:
        return cstr("__mul__") if reflected == 0 else cstr("__rmul__")
    if op == 3:
        return cstr("__mod__") if reflected == 0 else cstr("__rmod__")
    if op == 4:
        return cstr("__divmod__") if reflected == 0 else cstr("__rdivmod__")
    if op == 5:
        return cstr("__pow__") if reflected == 0 else cstr("__rpow__")
    if op == 6:
        return cstr("__lshift__") if reflected == 0 else cstr("__rlshift__")
    if op == 7:
        return cstr("__rshift__") if reflected == 0 else cstr("__rrshift__")
    if op == 8:
        return cstr("__and__") if reflected == 0 else cstr("__rand__")
    if op == 9:
        return cstr("__xor__") if reflected == 0 else cstr("__rxor__")
    if op == 10:
        return cstr("__or__") if reflected == 0 else cstr("__ror__")
    if op == 11:
        return cstr("__floordiv__") if reflected == 0 else cstr("__rfloordiv__")
    if op == 12:
        return cstr("__truediv__") if reflected == 0 else cstr("__rtruediv__")
    return cstr("__matmul__") if reflected == 0 else cstr("__rmatmul__")


def _operator_error_text(op: int) -> c_ptr:
    if op == 0:
        return cstr("unsupported operand type(s) for +")
    if op == 1:
        return cstr("unsupported operand type(s) for -")
    if op == 2:
        return cstr("unsupported operand type(s) for *")
    if op == 3:
        return cstr("unsupported operand type(s) for %")
    if op == 4:
        return cstr("unsupported operand type(s) for divmod()")
    if op == 5:
        return cstr("unsupported operand type(s) for ** or pow()")
    if op == 6:
        return cstr("unsupported operand type(s) for <<")
    if op == 7:
        return cstr("unsupported operand type(s) for >>")
    if op == 8:
        return cstr("unsupported operand type(s) for &")
    if op == 9:
        return cstr("unsupported operand type(s) for ^")
    if op == 10:
        return cstr("unsupported operand type(s) for |")
    if op == 11:
        return cstr("unsupported operand type(s) for //")
    if op == 12:
        return cstr("unsupported operand type(s) for /")
    return cstr("unsupported operand type(s) for @")


def _number_slot_of(type_obj, offset: int) -> c_ptr:
    if ptr_is_null(type_obj):
        return null()
    methods = load_ptr(type_obj, (104))  # tp_as_number
    if ptr_is_null(methods):
        return null()
    return load_ptr(methods, offset)


def _complex_operand(left, right_type, right) -> c_ptr:
    """complex's operators take an instance of a float subtype by its value:
    that value (NEW) when ``left`` is a complex and ``right`` such an
    instance of a C type, else NULL."""
    if is_tagged_int(left) or load_i32(left, 8) != PY_TYPE_COMPLEX:
        return null()
    if pcc_capi_builtin_kind(right_type) != PY_TYPE_FLOAT:
        return null()
    return pcc_capi_builtin_value(right)


def _complex_answer(left, number, op: int) -> c_ptr:
    if op == 0:
        return py_obj_add(left, number)
    if op == 1:
        return py_obj_sub(left, number)
    if op == 2:
        return py_obj_mul(left, number)
    if op == 5:
        return py_obj_pow(left, number)
    if op == 12:
        return py_obj_truediv(left, number)
    return _declined()


def _operand_answer(o, type_obj, left, right, op: int, reflected: int) -> c_ptr:
    """One operand's answer to ``left <op> right``: a new reference,
    NotImplemented included, or NULL with an exception.  A C type answers with
    its number slot, which gets the operands in source order; an instance of a
    Python class with its method or its reflected method."""
    if not ptr_is_null(type_obj):
        slot = _number_slot_of(type_obj, _number_offset(op))
        if ptr_is_null(slot):
            return _declined()
        left = pcc_capi_class_to_type(left)
        right = pcc_capi_class_to_type(right)
        if op == 5:  # nb_power is ternary
            result = pcc_extension_call_ptr3(slot, left, right, global_load_ptr("py_None"))
        else:
            result = pcc_extension_call_ptr2(slot, left, right)
        return _cext_require_result(
            result,
            cstr("C extension binary operator"),
            cstr("binary number slot returned NULL without setting an exception"),
        )
    if _is_class_instance(o) != 0:
        other = right
        if reflected != 0:
            other = left
        selected = stack_alloc(8)
        store_i64(selected, 0, 0)
        result = py_user_special_dispatch(
            o, _operator_method(op, reflected), other, null(), 1, 7, null(), selected)
        if load_i64(selected, 0) != 0:
            return result
    return _declined()


def _number_operands(left, right, op: int) -> c_ptr:
    """binary_op1: the left operand, then the right one; the right one first
    when its type derives from the left one's and has a slot of its own."""
    left_type = _slot_type(left)
    right_type = _slot_type(right)
    right_slot = _number_slot_of(right_type, _number_offset(op))
    ask_right: int = 1
    if not ptr_is_null(right_type):
        if ptr_eq(left_type, right_type) or ptr_eq(right_slot, _number_slot_of(left_type, _number_offset(op))):
            ask_right = 0
        elif PyType_IsSubtype(right_type, pcc_capi_type(left)) != 0:
            result = _operand_answer(right, right_type, left, right, op, 1)
            if _is_declined(result) == 0:
                return result
            ask_right = 0
    number = _complex_operand(left, right_type, right)
    if ptr_is_null(number):
        result = _operand_answer(left, left_type, left, right, op, 0)
    else:
        result = _complex_answer(left, number, op)
        py_decref(number)
    if ask_right == 0 or _is_declined(result) == 0:
        return result
    return _operand_answer(right, right_type, left, right, op, 1)


def _sequence_slot_of(o, offset: int) -> c_ptr:
    type_obj = pcc_capi_type(o)
    if ptr_is_null(type_obj):
        return null()
    methods = load_ptr(type_obj, 112)  # tp_as_sequence
    if ptr_is_null(methods):
        return null()
    return load_ptr(methods, offset)


def _repeated(slot, sequence, count_obj) -> c_ptr:
    """sequence_repeat: sq_repeat with an integer count."""
    if PyIndex_Check(count_obj) == 0:
        return py_raise_type_named_error(
            cstr("can't multiply sequence by non-int of type '"), count_obj, cstr("'"))
    count: int = PyNumber_AsSsize_t(count_obj, global_load_ptr("PyExc_OverflowError"))
    if py_err_occurred() != 0:
        return null()
    return pcc_extension_call_ptr_ptr_i64(slot, sequence, count)


def _sequence_operands(left, right, op: int) -> c_ptr:
    """PyNumber_Add and PyNumber_Multiply after both number slots declined:
    sq_concat of the left operand, sq_repeat of either."""
    if op == 0:
        concat = _sequence_slot_of(left, 8)
        if ptr_is_null(concat):
            return _declined()
        return pcc_capi_type_to_value_new(pcc_extension_call_ptr2(concat, left, pcc_capi_class_to_type(right)))
    repeat = _sequence_slot_of(left, 16)
    if not ptr_is_null(repeat):
        return _repeated(repeat, left, right)
    repeat = _sequence_slot_of(right, 16)
    if not ptr_is_null(repeat):
        return _repeated(repeat, right, left)
    return _declined()


@c_abi_typed_export("pcc_capi_cext_number_operands", "ptr", ("ptr", "ptr", "i64"))
def pcc_capi_cext_number_operands(left, right, op: int) -> c_ptr:
    """The number slots' answer alone to ``left <op> right``, op in the order
    above: a new reference, NotImplemented when each declined, or NULL with an
    exception."""
    return _number_operands(left, right, op)


@c_abi_typed_export("pcc_capi_cext_binary_number", "ptr", ("ptr", "ptr", "i64"))
def pcc_capi_cext_binary_number(left, right, op: int) -> c_ptr:
    """``left <op> right`` when an operand is a C-extension object, op in the
    order above: a new reference, or NULL with an exception."""
    result = _number_operands(left, right, op)
    if _is_declined(result) == 0:
        return result
    if op == 0 or op == 2:
        result = _sequence_operands(left, right, op)
        if _is_declined(result) == 0:
            return result
    return py_raise_binary_type_error(_operator_error_text(op), left, right)


@c_abi_typed_export("pcc_capi_cext_ternary_power", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_cext_ternary_power(base, exponent, modulus) -> c_ptr:
    """``pow(base, exponent, modulus)`` through the nb_power slots of the
    C-extension operands, in ternary_op's order: a new reference,
    NotImplemented when each declined, or NULL with an exception."""
    first = _number_slot_of(pcc_capi_cext_type_for_object(base), 40)
    second = _number_slot_of(pcc_capi_cext_type_for_object(exponent), 40)
    third = _number_slot_of(pcc_capi_cext_type_for_object(modulus), 40)
    if ptr_eq(second, first):
        second = null()
    if ptr_eq(third, first) or ptr_eq(third, second):
        third = null()
    result = _declined()
    index: int = 0
    while index < 3:
        slot = first
        if index == 1:
            slot = second
        elif index == 2:
            slot = third
        if not ptr_is_null(slot):
            if _is_declined(result) == 0:
                return result
            result = _cext_require_result(
                pcc_extension_call_ptr3(slot, pcc_capi_class_to_type(base), pcc_capi_class_to_type(exponent), pcc_capi_class_to_type(modulus)),
                cstr("C extension nb_power"),
                cstr("nb_power returned NULL without setting an exception"),
            )
        index += 1
    return result


def _inplace_offset(op: int) -> int:
    if op <= 2:
        return 152 + op * 8  # nb_inplace_add, subtract, multiply
    if op == 3:
        return 256  # nb_inplace_true_divide
    if op == 4:
        return 248  # nb_inplace_floor_divide
    if op == 5:
        return 176  # nb_inplace_remainder
    if op == 6:
        return 224  # nb_inplace_or
    if op == 7:
        return 208  # nb_inplace_and
    if op == 8:
        return 216  # nb_inplace_xor
    if op == 9:
        return 192  # nb_inplace_lshift
    if op == 10:
        return 200  # nb_inplace_rshift
    if op == 11:
        return 184  # nb_inplace_power
    return 280  # nb_inplace_matrix_multiply


@c_abi_typed_export(
    "pcc_capi_cext_inplace_number", "ptr", ("ptr", "ptr", "i64")
)
def pcc_capi_cext_inplace_number(left, right, op: int) -> c_ptr:
    """The in-place slot of ``left <op>= right``, op in py_obj_inplace_op's
    order: a new reference, NotImplemented when the binary operator is to
    answer, or NULL with an exception."""
    slot = _number_slot_of(pcc_capi_cext_type_for_object(left), _inplace_offset(op))
    if not ptr_is_null(slot):
        if op == 11:  # nb_inplace_power is ternary
            result = pcc_extension_call_ptr3(slot, left, pcc_capi_class_to_type(right), global_load_ptr("py_None"))
        else:
            result = pcc_extension_call_ptr2(slot, left, pcc_capi_class_to_type(right))
        result = _cext_require_result(
            result,
            cstr("C extension in-place operator"),
            cstr("in-place number slot returned NULL without setting an exception"),
        )
        if _is_declined(result) == 0:
            return result
    if op == 0 or op == 2:
        # sq_inplace_concat and sq_inplace_repeat come after the number slots.
        slot = _sequence_slot_of(left, 64 if op == 0 else 72)
        if not ptr_is_null(slot):
            result = _number_operands(left, right, op)
            if _is_declined(result) == 0:
                return result
            if op == 0:
                return pcc_capi_type_to_value_new(pcc_extension_call_ptr2(slot, left, pcc_capi_class_to_type(right)))
            return _repeated(slot, left, right)
    return _declined()


@c_abi_typed_export("pcc_capi_type_object_is_callable", "i64", ("ptr",))
def pcc_capi_type_object_is_callable(callable) -> int:
    if pcc_capi_is_type_object(callable) == 0:
        return 0
    if pcc_capi_type_has_class(callable) != 0:
        # Calling it calls its class (pcc_capi_call_type_object).
        return 1
    type_obj = callable
    version_tag: int = atomic_load_i32(type_obj, 392, "acquire")
    if version_tag < (PY_TYPE_CEXT_TAG_BASE):
        return 0
    return 1


@c_abi_typed_export("pcc_capi_call_type_object", "ptr", ("ptr", "ptr", "ptr"))
def pcc_capi_call_type_object(callable, args, kwargs) -> c_ptr:
    cls = pcc_capi_type_to_class(callable)
    if not ptr_is_null(cls):
        # A builtin token or a pcc class's type object calls its class.
        made = py_obj_call(cls, args, kwargs)
        py_decref(cls)
        return made
    if pcc_capi_type_object_is_callable(callable) == 0:
        _type_error(cstr("C extension type is not callable"))
        return null()
    call_kwargs = kwargs
    if not ptr_is_null(kwargs) and ptr_eq(kwargs, global_load_ptr("py_None")):
        call_kwargs = null()
    # Runtime-library module globals are zero-initialized and module-top
    # assignments do not execute, so ABI offsets must remain literal here.
    tp_new = load_ptr(callable, 320)
    if ptr_is_null(tp_new):
        pcc_capi_raise_joined(
            3, cstr("cannot create '"), load_ptr(callable, 32), cstr("' instances"), null(), null(),
        )
        return null()
    result = pcc_extension_call_ptr3(tp_new, callable, args, call_kwargs)
    if ptr_is_null(result):
        py_runtime_error_if_unset(
            cstr("C extension tp_new"),
            cstr("tp_new returned NULL without setting an exception"),
        )
        return null()
    # CPython's type.__call__: a result that is not an instance of the
    # type is returned as is (upb's MessageMeta.__new__ returns a class of
    # its own metatype for a Python subclass of it), and an instance is
    # initialized by its own type's tp_init.
    result_type = pcc_capi_type(result)
    if ptr_is_null(result_type) or PyType_IsSubtype(result_type, callable) == 0:
        return pcc_capi_type_to_value_new(result)
    tp_init = load_ptr(result_type, 304)
    if not ptr_is_null(tp_init):
        init_result = _signed_i32_result(
            pcc_extension_call_i64_ptr3(tp_init, result, args, call_kwargs)
        )
        if init_result != 0:
            py_runtime_error_if_unset(
                cstr("C extension tp_init"),
                cstr("tp_init returned failure without setting an exception"),
            )
            py_decref(result)
            return null()
    return pcc_capi_type_to_value_new(result)


# --- PyCallable_Check -------------------------------------------------


@c_abi_typed_export("PyCallable_Check", "i32", ("ptr",))
def PyCallable_Check(obj) -> int:
    if ptr_is_null(obj) or is_tagged_int(obj):
        return 0
    tag: int = load_i32(obj, 8)
    if tag == (PY_TYPE_CLASS) or tag == (PY_TYPE_FUNC) or tag == (PY_TYPE_GEN):
        return 1
    if pcc_capi_cext_object_is_callable(obj) != 0:
        return 1
    if pcc_capi_type_object_is_callable(obj) != 0:
        return 1
    if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        return 0 if ptr_is_null(load_ptr(pcc_capi_type(obj), 136)) else 1  # tp_call
    return 0


# --- pcc_capi_dealloc_cext_object / set_type -------------------------

pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)


pcc_capi_cext_dealloc_enter = extern("pcc_capi_cext_dealloc_enter", (c_ptr, c_ptr), c_ptr)
pcc_capi_cext_dealloc_leave = extern("pcc_capi_cext_dealloc_leave", (c_ptr,), c_void)
py_gc_untrack = extern("py_gc_untrack", (c_ptr,), c_void)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_capi_type_is_gc = extern("pcc_capi_type_is_gc", (c_ptr,), c_int64)
py_weakref_invalidate = extern("py_weakref_invalidate", (c_ptr,), c_void)
pcc_capi_subtype_release = extern("pcc_capi_subtype_release", (c_ptr, c_ptr), c_void)
PyObject_CallFinalizerFromDealloc = extern(
    "PyObject_CallFinalizerFromDealloc", (c_ptr,), c_int32
)


define_thread_local_ptr_null("pcc_capi_cext_release_watch")


def _cext_terminal_result(o, result: int) -> int:
    # Record only a deallocation of the exact outstanding collection hold.
    # Other nested extension deaths do not change this record.
    watch = global_load_ptr("pcc_capi_cext_release_watch")
    if not ptr_is_null(watch) and ptr_eq(load_ptr(watch, 0), o) != 0:
        store_i64(watch, 8, result)
    return result


@c_abi_typed_export("pcc_capi_cext_release_hold", "i64", ("ptr",))
def pcc_capi_cext_release_hold(o) -> int:
    # The collector holds a real positive reference, not a raw dying pointer.
    # The ordinary drop may deallocate, resurrect, or leave another owner.
    # Do not dereference o afterwards: its address may have been reused.
    record = stack_alloc(16)
    store_ptr(record, 0, o)
    store_i64(record, 8, 0)
    previous = global_load_ptr("pcc_capi_cext_release_watch")
    global_store_ptr("pcc_capi_cext_release_watch", record)
    py_decref(o)
    global_store_ptr("pcc_capi_cext_release_watch", previous)
    return load_i64(record, 8)


@c_abi_typed_export("pcc_capi_dealloc_cext_object", "i64", ("ptr", "i64"))
def pcc_capi_dealloc_cext_object(o, type_tag: int) -> int:
    """Free an extension object whose last reference went away
    (py_obj_dealloc) or that the cycle collector found unreachable: run its
    tp_dealloc, as CPython does, then free the body.

    C code keeps raw pointers to its live wrappers and drops them in
    tp_dealloc (upb's object cache maps a message to its Python object), so
    skipping tp_dealloc left the extension holding a freed object. A
    CPython tp_dealloc ends by freeing the body through tp_free; pcc owns
    that memory, so PyObject_Free leaves this one object alone while its
    tp_dealloc runs and pcc frees returned storage once, afterwards. An
    extension may keep the untracked body on a private free list instead.
    A tracked object is
    untracked first, as tp_dealloc's PyObject_GC_UnTrack would: no
    collection may traverse it while it is torn down. The collector has
    already untracked its garbage and cleared the references tp_traverse
    reported, so tp_dealloc finds them NULL, as after CPython's tp_clear.

    A type without tp_dealloc and a class statement's type run their
    tp_finalize here, as CPython's subtype_dealloc does; another type with a
    tp_dealloc calls PyObject_CallFinalizerFromDealloc itself. A finalizer
    that resurrected the object leaves its count above zero: pcc then keeps
    the object. The internal result distinguishes terminal completion (1)
    from resurrection (2); 0 still means this is not an extension type.
    """
    offset = type_tag - (PY_TYPE_CEXT_TAG_BASE)
    count: int = atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
    if offset < 0 or offset >= count:
        return 0
    type_obj = pcc_capi_cext_type_at(offset)
    dealloc = null()
    custom_dealloc: int = 0
    release_body: int = 1
    if not ptr_is_null(type_obj):
        dealloc = load_ptr(type_obj, 56)  # tp_dealloc
        if not ptr_is_null(dealloc):
            custom_dealloc = 1
        if not ptr_is_null(load_ptr(type_obj, 400)):  # tp_finalize
            if ptr_is_null(dealloc) or pcc_capi_type_is_python_class(type_obj) != 0:
                if PyObject_CallFinalizerFromDealloc(o) != 0:
                    return _cext_terminal_result(o, 2)
        if ptr_is_null(dealloc):
            # The default subtype deallocator owns the legacy tp_del slot.
            # A custom tp_dealloc decides when to invoke it (e.g. Cython).
            # Use the same resurrection check as for custom deallocators.
            dealloc = load_ptr(type_obj, 384)  # tp_del
    if (load_i32(o, 12) & 2) != 0:  # PY_FLAG_GC_TRACKED
        py_gc_untrack(o)
    if not ptr_is_null(dealloc):
        frame = stack_alloc(16)
        previous = pcc_capi_cext_dealloc_enter(frame, o)
        pcc_extension_call_void_ptr1(dealloc, o)
        pcc_capi_cext_dealloc_leave(previous)
        if custom_dealloc != 0:
            release_body = load_i64(frame, 8)
            if release_body == 2:
                # The queue owns the object. Only its resumed deallocator
                # can report terminal completion to the collector.
                return 1
        if load_i64(o, 0) > 0:  # resurrected by its finalizer or legacy tp_del
            atomic_rmw_i32("and", o, 12, ~PY_FLAG_GC_DEALLOCATING, "acq_rel")
            if (load_i32(o, 12) & PY_FLAG_GC_TRACKED) == 0 and pcc_capi_type_is_gc(type_obj) != 0:
                py_gc_track(o)
            return _cext_terminal_result(o, 2)
        if (load_i32(o, 12) & 2) != 0:  # tracked again and never untracked
            py_gc_untrack(o)
    if not ptr_is_null(type_obj):
        pcc_capi_subtype_release(o, type_obj)
        # A default deallocator has no extension tp_clear. A custom one
        # may already have cleared the slot. Wait until after resurrection.
        if (load_i64(type_obj, 176) & 16) != 0:
            PyObject_ClearManagedDict(o)
    # Resurrection is ruled out: the weakrefs die with the object now, as
    # CPython's subtype_dealloc and a C tp_dealloc's PyObject_ClearWeakRefs
    # clear them only after tp_finalize. Clearing them before tp_dealloc lost
    # them on an object its finalizer resurrected.
    py_weakref_invalidate(o)
    if release_body != 0:
        pcc_gc_free_object_memory(o)
    return _cext_terminal_result(o, 1)


@c_abi_typed_export("pcc_capi_set_type", "void", ("ptr", "ptr"))
def pcc_capi_set_type(o, t) -> None:
    if ptr_is_null(o):
        return
    tag: int = pcc_capi_cext_tag_for(t)
    # Registry preparation can allocate. Publish the header and invalidate
    # cached type predicates together without a parking/callback boundary.
    pcc_py_gc_minor_graph_lock()
    store_i32(o, 8, tag)
    store_ptr(o, 16, t)
    epoch_slot = global_addr("pcc_object_type_epoch")
    epoch: i64 = i64(atomic_load_i64(epoch_slot, 0, "relaxed"))
    if epoch >= 0:
        if epoch == 9223372036854775807:
            atomic_store_i64(epoch_slot, 0, -1, "release")
        else:
            atomic_store_i64(epoch_slot, 0, epoch + 1, "release")
    # Negative is permanent saturation: generated guards no longer reuse a
    # predicate, rather than accepting a wrapped version as an old cache hit.
    pcc_py_gc_minor_graph_unlock()


# --- py_cext_number_to_i64 -------------------------------------------

PyNumber_Long = extern("PyNumber_Long", (c_ptr,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)


@c_abi_typed_export("py_cext_number_to_i64", "i64", ("ptr", "ptr"))
def py_cext_number_to_i64(o, overflow_ptr) -> int:
    if not ptr_is_null(overflow_ptr):
        store_i32(overflow_ptr, 0, 1)
    if ptr_is_null(o) or is_tagged_int(o):
        return 0
    tag: int = load_i32(o, 8)
    if pcc_capi_is_cext_type_tag(tag) == 0:
        return 0
    boxed = PyNumber_Long(o)
    if ptr_is_null(boxed):
        if py_err_occurred() != 0:
            py_clear_exception()
        return 0
    ov_slot = stack_alloc(4)
    store_i32(ov_slot, 0, 0)
    value = py_int_to_i64(boxed, ov_slot)
    py_decref(boxed)
    if not ptr_is_null(overflow_ptr):
        store_i32(overflow_ptr, 0, load_i32(ov_slot, 0))
    return value


# --- PyObject_GenericGetAttr / SetAttr / GetDict ---------------------

py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
pcc_capi_cext_type_at = extern("pcc_capi_cext_type_at", (c_int64,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
pcc_capi_member_get = extern("pcc_capi_member_get", (c_ptr, c_ptr), c_ptr)
pcc_capi_object_dict_slot = extern("pcc_capi_object_dict_slot", (c_ptr, c_ptr), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
PyLong_AsLong = extern("PyLong_AsLong", (c_ptr,), c_long)
PyLong_AsLongLong = extern("PyLong_AsLongLong", (c_ptr,), c_int64)
PyFloat_AsDouble = extern("PyFloat_AsDouble", (c_ptr,), c_double)
pcc_capi_raise_joined = extern(
    "pcc_capi_raise_joined", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_void
)
py_obj_generic_setattr = extern("py_obj_generic_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_generic_delattr = extern("py_obj_generic_delattr", (c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_default = extern("py_obj_getattr_default", (c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_dict_check = extern("py_dict_check", (c_ptr,), c_int64)

# PccCapiGetSetDef: name@0, get@8, set@16, doc@24, closure@32
# PccCapiMemberDef: name@0, type@8, offset@16, flags@24, doc@32


pcc_capi_type_lookup = extern("pcc_capi_type_lookup", (c_ptr, c_ptr, c_int64, c_ptr), c_ptr)
pcc_capi_value_is_data_descriptor = extern("pcc_capi_value_is_data_descriptor", (c_ptr,), c_int64)
pcc_capi_value_descr_get = extern("pcc_capi_value_descr_get", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_value_descr_set = extern("pcc_capi_value_descr_set", (c_ptr, c_ptr, c_ptr), c_int32)
pcc_capi_value_type_getattr = extern("pcc_capi_value_type_getattr", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_is_python_class = extern("pcc_capi_type_is_python_class", (c_ptr,), c_int64)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)


def _release(value) -> None:
    if not ptr_is_null(value) and not is_tagged_int(value):
        py_decref(value)


def _attribute_name(name) -> c_ptr:
    """The C text of a str attribute name, or NULL with TypeError."""
    if not ptr_is_null(name) and not is_tagged_int(name) and load_i32(name, 8) == PY_TYPE_STR:
        return py_str_utf8(name)
    shown = py_obj_type_name(name)
    pcc_capi_raise_joined(
        3, cstr("attribute name must be string, not '"), py_str_utf8(shown), cstr("'"), null(), null(),
    )
    py_decref(shown)
    return null()


def _object_attribute_error(type_obj, middle, attr, tail) -> None:
    """AttributeError ``'T' object<middle>'attr'<tail>``."""
    pcc_capi_raise_joined(6, cstr("'"), load_ptr(type_obj, 32), middle, attr, tail)


def _is_instance_dict_name(attr, type_obj) -> int:
    """Whether ``attr`` is the ``__dict__`` a class statement gives its
    instances, or BaseException its own; a C type names its own with a getset."""
    if strcmp(attr, cstr("__dict__")) != 0:
        return 0
    if (load_i64(type_obj, 176) & 0x40000000) != 0:  # Py_TPFLAGS_BASE_EXC_SUBCLASS
        return 1
    return pcc_capi_type_is_python_class(type_obj)


@c_abi_typed_export("PyObject_GenericGetAttr", "ptr", ("ptr", "ptr"))
def PyObject_GenericGetAttr(o, name) -> c_ptr:
    return pcc_capi_class_to_type_new(pcc_capi_cext_object_attribute(o, name))


@c_abi_typed_export("pcc_capi_cext_object_attribute", "ptr", ("ptr", "ptr"))
def pcc_capi_cext_object_attribute(o, name) -> c_ptr:
    """PyObject_GenericGetAttr's value as Python code sees it: a data
    descriptor of the type, the instance's dictionary, then any other value of
    the type."""
    type_obj = pcc_capi_cext_type_for_object(o)
    attr = _attribute_name(name)
    if ptr_is_null(attr):
        return null()
    if ptr_is_null(type_obj):
        return py_obj_getattr_default(o, attr)
    value_type = stack_alloc(8)
    found = pcc_capi_type_lookup(type_obj, name, 0, value_type)
    if ptr_is_null(found) and py_err_occurred() != 0:
        return null()
    if ptr_is_null(found) and not ptr_is_null(pcc_capi_exception_type(o)):
        # BaseException's getsets and the members of its subclasses.
        member = py_exc_state_attr(o, attr)
        if not ptr_is_null(member) or py_err_occurred() != 0:
            return member
    if pcc_capi_value_is_data_descriptor(found) == 0:
        dict_slot = pcc_capi_object_dict_slot(o, type_obj)
        if not ptr_is_null(dict_slot):
            dict_obj = pcc_gc_load_ptr(o, dict_slot)
            if not ptr_is_null(dict_obj):
                value = py_dict_get(dict_obj, name)
                if not ptr_is_null(value) or py_err_occurred() != 0:
                    _release(found)
                    return value
    if not ptr_is_null(found):
        result = pcc_capi_value_descr_get(found, o, type_obj)
        _release(found)
        return result
    if not ptr_is_null(load_ptr(value_type, 0)):
        return pcc_capi_value_type_getattr(load_ptr(value_type, 0), o, attr)
    if (_is_instance_dict_name(attr, type_obj) != 0
            and not ptr_is_null(pcc_capi_object_dict_slot(o, type_obj))):
        return PyObject_GenericGetDict(o, null())
    if not ptr_is_null(pcc_capi_exception_type(o)):
        # with_traceback, add_note and the other methods of BaseException.
        method = py_builtin_exception_member(o, attr)
        if not ptr_is_null(method) or py_err_occurred() != 0:
            return method
    if strcmp(attr, cstr("__class__")) == 0:
        return py_type_builtin(o)
    _object_attribute_error(type_obj, cstr("' object has no attribute '"), attr, cstr("'"))
    return null()


@c_abi_typed_export("PyObject_GenericSetAttr", "i32", ("ptr", "ptr", "ptr"))
def PyObject_GenericSetAttr(o, name, value) -> int:
    """Store through a data descriptor of the type, else in the instance's
    dictionary; ``value`` NULL deletes."""
    type_obj = pcc_capi_cext_type_for_object(o)
    attr = _attribute_name(name)
    if ptr_is_null(attr):
        return -1
    if ptr_is_null(type_obj):
        # A class that defines __setattr__ calls this to store at last.
        if ptr_is_null(value):
            return py_obj_generic_delattr(o, attr)
        return py_obj_generic_setattr(o, attr, pcc_capi_type_to_value(value))
    value_type = stack_alloc(8)
    found = pcc_capi_type_lookup(type_obj, name, 0, value_type)
    if ptr_is_null(found) and py_err_occurred() != 0:
        return -1
    if ptr_is_null(found) and not ptr_is_null(pcc_capi_exception_type(o)):
        stored: int = py_exc_state_setattr(o, attr, pcc_capi_type_to_value(value))
        if stored != -2:
            return stored
    if pcc_capi_value_is_data_descriptor(found) != 0:
        status: int = pcc_capi_value_descr_set(found, o, value)
        _release(found)
        return status
    known: int = 0
    if not ptr_is_null(found) or not ptr_is_null(load_ptr(value_type, 0)):
        known = 1
    _release(found)
    dict_slot = pcc_capi_object_dict_slot(o, type_obj)
    if not ptr_is_null(dict_slot):
        if _is_instance_dict_name(attr, type_obj) != 0:
            return PyObject_GenericSetDict(o, value, null())
        return _instance_dict_store(o, type_obj, dict_slot, name, attr, value)
    if known != 0:
        _object_attribute_error(type_obj, cstr("' object attribute '"), attr, cstr("' is read-only"))
    elif ptr_eq(load_ptr(type_obj, 160), function_addr("PyObject_GenericSetAttr")):
        _object_attribute_error(
            type_obj, cstr("' object has no attribute '"), attr,
            cstr("' and no __dict__ for setting new attributes"),
        )
    else:
        _object_attribute_error(type_obj, cstr("' object has no attribute '"), attr, cstr("'"))
    return -1


def _instance_dict_store(o, type_obj, dict_slot, name, attr, value) -> int:
    dict_obj = pcc_gc_load_ptr(o, dict_slot)
    if ptr_is_null(value):
        if ptr_is_null(dict_obj) or py_dict_del(dict_obj, name) != 0:
            py_clear_exception()
            _object_attribute_error(type_obj, cstr("' object has no attribute '"), attr, cstr("'"))
            return -1
        return 0
    if ptr_is_null(dict_obj):
        dict_obj = py_dict_new()
        if ptr_is_null(dict_obj):
            return -1
        pcc_gc_store_ptr(o, dict_slot, dict_obj)
        py_decref(dict_obj)
        dict_obj = pcc_gc_load_ptr(o, dict_slot)
    py_dict_set(dict_obj, name, pcc_capi_type_to_value(value))
    if py_err_occurred() != 0:
        return -1
    return 0


@c_abi_typed_export("PyObject_GenericGetDict", "ptr", ("ptr", "ptr"))
def PyObject_GenericGetDict(o, context) -> c_ptr:
    if ptr_is_null(o):
        _type_error(cstr("NULL object has no __dict__"))
        return null()
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return py_obj_getattr(o, cstr("__dict__"))
    dict_slot = pcc_capi_object_dict_slot(o, type_obj)
    if ptr_is_null(dict_slot):
        py_raise_owned(py_exc_new(6, cstr("object has no __dict__")))  # PY_EXC_ATTRIBUTEERROR
        return null()
    dict_obj = pcc_gc_load_ptr(o, dict_slot)
    if not ptr_is_null(dict_obj):
        py_incref(dict_obj)
        return dict_obj
    dict_obj = py_dict_new()
    if ptr_is_null(dict_obj):
        return null()
    pcc_gc_store_ptr(o, dict_slot, dict_obj)  # retains it; the caller owns the other
    return dict_obj


@c_abi_typed_export("PyObject_GenericSetDict", "i32", ("ptr", "ptr", "ptr"))
def PyObject_GenericSetDict(o, value, context) -> int:
    """Replace the object's dictionary with a borrowed dict, retaining it."""
    if ptr_is_null(value):
        _type_error(cstr("cannot delete __dict__"))
        return -1
    if py_dict_check(value) == 0:
        _type_error(cstr("__dict__ must be set to a dictionary"))
        return -1
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj):
        return py_obj_setattr(o, cstr("__dict__"), value)
    slot = pcc_capi_object_dict_slot(o, type_obj)
    if ptr_is_null(slot):
        py_raise_owned(py_exc_new(6, cstr("object has no __dict__")))
        return -1
    pcc_gc_store_ptr(o, slot, value)
    return 0


# --- pcc_capi_object_dict_slot / pcc_capi_member_get ----------------


@c_abi_typed_export("pcc_capi_object_dict_slot", "ptr", ("ptr", "ptr"))
def pcc_capi_object_dict_slot(o, type_obj) -> c_ptr:
    if ptr_is_null(o) or ptr_is_null(type_obj):
        return null()
    dictoffset: int = load_i64(type_obj, (296))
    if dictoffset <= 0:
        return null()
    if dictoffset + 8 > load_i64(type_obj, (40)):  # tp_basicsize
        return null()
    return ptr_add(o, dictoffset)


pcc_class_materialized_dict_slot = extern("pcc_class_materialized_dict_slot", (c_ptr,), c_ptr)
pcc_capi_visit_slot = extern("pcc_capi_visit_slot", (c_ptr, c_ptr, c_ptr), c_int32)


@c_abi_typed_export("_PyObject_GetDictPtr", "ptr", ("ptr",))
def _PyObject_GetDictPtr(o) -> c_ptr:
    """Borrow a writable dictionary slot for as long as the object is alive."""
    if ptr_is_null(o) or is_tagged_int(o):
        return null()
    type_obj = pcc_capi_cext_type_for_object(o)
    if not ptr_is_null(type_obj):
        return pcc_capi_object_dict_slot(o, type_obj)
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        return pcc_class_materialized_dict_slot(o)
    return null()


def _managed_dict_slot(o) -> c_ptr:
    type_obj = pcc_capi_cext_type_for_object(o)
    if ptr_is_null(type_obj) or (load_i64(type_obj, 176) & 16) == 0:
        return null()
    return pcc_capi_object_dict_slot(o, type_obj)


@c_abi_typed_export("PyObject_VisitManagedDict", "i32", ("ptr", "ptr", "ptr"))
def PyObject_VisitManagedDict(o, visit, arg) -> int:
    """Visit the actual owning slot, without materializing an empty dict."""
    slot = _managed_dict_slot(o)
    if ptr_is_null(slot) or ptr_is_null(pcc_gc_load_ptr(o, slot)):
        return 0
    return pcc_capi_visit_slot(slot, visit, arg)


@c_abi_typed_export("PyObject_ClearManagedDict", "void", ("ptr",))
def PyObject_ClearManagedDict(o) -> None:
    slot = _managed_dict_slot(o)
    if not ptr_is_null(slot) and not ptr_is_null(pcc_gc_load_ptr(o, slot)):
        pcc_gc_store_ptr(o, slot, null())


# PccCapiMemberDef: name@0, type@8(i32), offset@16, flags@24, doc@32
# T_* codes are CPython structmember.h values (see fake structmember.h):
# SHORT=0 INT=1 LONG=2 FLOAT=3 DOUBLE=4 STRING=5 OBJECT=6 CHAR=7 BYTE=8
# UBYTE=9 USHORT=10 UINT=11 ULONG=12 STRING_INPLACE=13 BOOL=14 OBJECT_EX=16
# LONGLONG=17 ULONGLONG=18 PYSSIZET=19 NONE=20


def _long_is_narrow() -> int:
    """1 where a C long has 32 bits: Windows."""
    if load_i8(target_sys_platform(), 0) == 119:
        return 1
    return 0


@c_abi_typed_export("pcc_capi_member_get", "ptr", ("ptr", "ptr"))
def pcc_capi_member_get(o, member) -> c_ptr:
    member_type: int = load_i32(member, 8)
    offset: int = load_i64(member, 16)
    address = ptr_add(o, offset)
    if member_type == 0:  # T_SHORT
        return PyLong_FromLong(_load_i16(address))
    if member_type == 1:  # T_INT
        return PyLong_FromLong(load_i32(address, 0))
    if member_type == 2:  # T_LONG
        if _long_is_narrow() != 0:
            return PyLong_FromLong(load_i32(address, 0))
        return PyLong_FromLong(load_i64(address, 0))
    if member_type == 3:  # T_FLOAT
        return PyFloat_FromDouble(_f32_bits_to_f64(load_i32(address, 0)))
    if member_type == 4:  # T_DOUBLE
        return PyFloat_FromDouble(load_f64(address, 0))
    if member_type == 5:  # T_STRING
        value = load_ptr(address, 0)
        if ptr_is_null(value):
            return _none()
        return PyUnicode_FromString(value)
    if member_type == 6 or member_type == 16:  # T_OBJECT / T_OBJECT_EX
        value = pcc_gc_load_ptr(o, address)
        if ptr_is_null(value) and member_type == 16:
            _object_attribute_error(
                pcc_capi_type(o), cstr("' object has no attribute '"), load_ptr(member, 0), cstr("'"),
            )
            return null()
        if ptr_is_null(value):
            value = global_load_ptr("py_None")
        py_incref(value)
        return value
    if member_type == 7:  # T_CHAR
        return PyUnicode_FromStringAndSize(address, 1)
    if member_type == 8:  # T_BYTE
        return PyLong_FromLong(_load_i8_signed(address))
    if member_type == 9:  # T_UBYTE
        return PyLong_FromLong(load_i8(address, 0))
    if member_type == 10:  # T_USHORT
        return PyLong_FromLong(_load_u16(address))
    if member_type == 11:  # T_UINT (u32 zero-extends into i64)
        return PyLong_FromUnsignedLong(load_i32(address, 0) & 0xFFFFFFFF)
    if member_type == 12:  # T_ULONG
        if _long_is_narrow() != 0:
            return PyLong_FromUnsignedLong(load_i32(address, 0))
        return PyLong_FromUnsignedLong(load_i64(address, 0))
    if member_type == 13:  # T_STRING_INPLACE
        return PyUnicode_FromString(address)
    if member_type == 14:  # T_BOOL (char-sized)
        v: int = load_i8(address, 0)
        return PyBool_FromLong(1 if v != 0 else 0)
    if member_type == 17:  # T_LONGLONG
        return PyLong_FromLongLong(load_i64(address, 0))
    if member_type == 18:  # T_ULONGLONG
        return PyLong_FromUnsignedLongLong(load_i64(address, 0))
    if member_type == 19:  # T_PYSSIZET
        return PyLong_FromLongLong(load_i64(address, 0))
    if member_type == 20:  # T_NONE
        return _none()
    _unknown_member(member)
    return null()


def _none() -> c_ptr:
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


def _unknown_member(member) -> None:
    pcc_capi_raise_joined(64, cstr("bad memberdescr type for "), load_ptr(member, 0), null(), null(), null())


def _member_warning(text) -> int:
    """CPython warns about a truncated store, which has happened by then."""
    if PyErr_WarnEx(global_load_ptr("PyExc_RuntimeWarning"), text, 1) < 0:
        return -1
    return 0


@c_abi_typed_export("pcc_capi_member_set", "i32", ("ptr", "ptr", "ptr"))
def pcc_capi_member_set(o, member, value) -> int:
    """PyMember_SetOne: store in a tp_members field; ``value`` NULL deletes."""
    member_type: int = load_i32(member, 8)
    address = ptr_add(o, load_i64(member, 16))
    if (load_i32(member, 24) & 1) != 0:  # Py_READONLY
        py_raise_owned(py_exc_new(6, cstr("readonly attribute")))  # PY_EXC_ATTRIBUTEERROR
        return -1
    if member_type == 6 or member_type == 16:  # T_OBJECT / T_OBJECT_EX
        if ptr_is_null(value) and member_type == 16 and ptr_is_null(pcc_gc_load_ptr(o, address)):
            py_raise_owned(py_exc_new(6, load_ptr(member, 0)))
            return -1
        pcc_gc_store_ptr(o, address, value)
        return 0
    if ptr_is_null(value):
        _type_error(cstr("can't delete numeric/char attribute"))
        return -1
    if member_type == 5 or member_type == 13:  # T_STRING / T_STRING_INPLACE
        _type_error(cstr("readonly attribute"))
        return -1
    if member_type == 14:  # T_BOOL
        if is_tagged_int(value) or load_i32(value, 8) != PY_TYPE_BOOL:
            _type_error(cstr("attribute value type must be bool"))
            return -1
        store_i8(address, 0, py_obj_truthy(value))
        return 0
    if member_type == 7:  # T_CHAR
        size = stack_alloc(8)
        text = PyUnicode_AsUTF8AndSize(value, size)
        if ptr_is_null(text):
            return -1
        if load_i64(size, 0) != 1:
            _type_error(cstr("bad argument type for built-in operation"))
            return -1
        store_i8(address, 0, load_i8(text, 0))
        return 0
    if member_type == 3 or member_type == 4:  # T_FLOAT / T_DOUBLE
        real: float = PyFloat_AsDouble(value)
        if real == -1.0 and py_err_occurred() != 0:
            return -1
        if member_type == 4:
            store_f64(address, 0, real)
        else:
            store_f32(address, f32_narrow(real))
        return 0
    if member_type == 11 or member_type == 12 or member_type == 18:
        return _member_set_unsigned(address, member_type, value)
    number: int = 0
    if member_type == 17 or member_type == 19:
        number = PyLong_AsLongLong(value)
    else:
        number = PyLong_AsLong(value)
    if number == -1 and py_err_occurred() != 0:
        return -1
    if member_type == 2 and _long_is_narrow() != 0:
        store_i32(address, 0, number)
        return 0
    if member_type == 2 or member_type == 17 or member_type == 19:  # LONG, LONGLONG, PYSSIZET
        store_i64(address, 0, number)
        return 0
    if member_type == 8:  # T_BYTE
        store_i8(address, 0, number & 255)
        if number > 127 or number < -128:
            return _member_warning(cstr("Truncation of value to char"))
        return 0
    if member_type == 9:  # T_UBYTE
        store_i8(address, 0, number & 255)
        if number > 255 or number < 0:
            return _member_warning(cstr("Truncation of value to unsigned char"))
        return 0
    if member_type == 0 or member_type == 10:  # T_SHORT / T_USHORT
        store_i8(address, 0, number & 255)
        store_i8(address, 1, (number >> 8) & 255)
        if member_type == 0 and (number > 32767 or number < -32768):
            return _member_warning(cstr("Truncation of value to short"))
        if member_type == 10 and (number > 65535 or number < 0):
            return _member_warning(cstr("Truncation of value to unsigned short"))
        return 0
    if member_type == 1:  # T_INT
        store_i32(address, 0, number & 4294967295)
        if number > 2147483647 or number < -2147483648:
            return _member_warning(cstr("Truncation of value to int"))
        return 0
    _unknown_member(member)
    return -1


def _member_set_unsigned(address, member_type: int, value) -> int:
    """T_UINT, T_ULONG and T_ULONGLONG also take a negative int, with a
    warning."""
    overflow = stack_alloc(8)
    store_i32(overflow, 0, 0)
    number: int = PyLong_AsLongLongAndOverflow(value, overflow)
    if number == -1 and py_err_occurred() != 0:
        return -1
    beyond: int = load_i32(overflow, 0)
    if beyond != 0 and beyond != 1:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C long")))  # OverflowError
        return -1
    if beyond == 1:
        number = PyLong_AsUnsignedLongLong(value)
        if py_err_occurred() != 0:
            return -1
    if member_type == 11:
        store_i32(address, 0, number & 4294967295)
        if beyond == 1 or number > 4294967295:
            return _member_warning(cstr("Truncation of value to unsigned int"))
    elif member_type == 12 and _long_is_narrow() != 0:
        if beyond == 1 or number > 4294967295 or number < -2147483648:
            py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C long")))
            return -1
        store_i32(address, 0, number & 4294967295)
    else:
        store_i64(address, 0, number)
    if beyond == 0 and number < 0:
        return _member_warning(cstr("Writing negative value into unsigned field"))
    return 0


PyErr_WarnEx = extern("PyErr_WarnEx", (c_ptr, c_ptr, c_int64), c_int32)
PyUnicode_AsUTF8AndSize = extern("PyUnicode_AsUTF8AndSize", (c_ptr, c_ptr), c_ptr)
PyLong_AsLongLongAndOverflow = extern("PyLong_AsLongLongAndOverflow", (c_ptr, c_ptr), c_int64)
PyLong_AsUnsignedLongLong = extern("PyLong_AsUnsignedLongLong", (c_ptr,), c_int64)


def _f32_bits_to_f64(bits: int) -> float:
    """The value of a binary32 read as an integer."""
    exponent: int = (bits >> 23) & 0xFF
    fraction: int = bits & 0x7FFFFF
    result: float = 0.0
    if exponent == 255:
        # Infinity and NaN keep their class; a NaN also keeps its payload.
        wide = stack_alloc(8)
        store_i64(wide, 0, 0x7FF0000000000000 | (fraction << 29))
        result = load_f64(wide, 0)
    elif exponent == 0:
        result = i64_to_float(fraction) / 8388608.0 * 2.0**-126
    else:
        result = (1.0 + i64_to_float(fraction) / 8388608.0) * 2.0**(exponent - 127)
    if (bits & 0x80000000) != 0:
        result = 0.0 - result
    return result


def _load_i16(p) -> int:
    lo: int = load_i8(p, 0) & 0xFF
    hi: int = load_i8(p, 1) & 0xFF
    v: int = lo | (hi << 8)
    if v >= 32768:
        v = v - 65536
    return v


def _load_u16(p) -> int:
    lo: int = load_i8(p, 0) & 0xFF
    hi: int = load_i8(p, 1) & 0xFF
    return lo | (hi << 8)


def _load_i8_signed(p) -> int:
    v: int = load_i8(p, 0)
    if v >= 128:
        v = v - 256
    return v


# --- _Py_HashDouble --------------------------------------------------

pcc_hash_f64_bits = extern("pcc_hash_f64_bits", (c_int64, c_ptr), c_int64)


@c_abi_typed_export("_Py_HashDouble", "i64", ("ptr", "f64"))
def _Py_HashDouble(inst, v: float) -> int:
    # Python/pyhash.c: the value modulo 2**61 - 1, +-314159 for infinities and
    # the identity hash of ``inst`` for NaN.  The numeric hash lives beside
    # ``py_obj_hash``; the old local loop hashed ``|v|`` instead of frexp's
    # mantissa, so ``_Py_HashDouble(NULL, 2.0)`` was 8 rather than hash(2).
    return pcc_hash_f64_bits(f64_bits(v), inst)
