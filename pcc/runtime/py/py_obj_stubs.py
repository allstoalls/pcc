"""pcc-Python runtime ported from the removed C file py_obj_stubs.c.

Contains:
  py_float_*      : Phase 3 stubs (return NULL / 0.0)
  py_obj_repr     : Phase 3 stub (return NULL)
  py_obj_str      : real implementation — dispatches on type tag

Layout offsets (mirroring PyObjectHeader in py_internal.h):
    0  refcount (int64)
    8  type_tag (int32)
    12 flags    (int32)

Tagged ints use the generated ``PY_TYPE_INT`` semantic tag.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_FLAG_IMMORTAL, PY_TYPE_ELLIPSIS, PY_TYPE_NOTIMPLEMENTED
from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PY_FLAG_EXC_UNICODE_PAYLOAD,
    PY_TYPE_FILE,
    PY_TYPE_WEAKREF,
    PY_FLAG_EXC_OS_PAYLOAD,
    PY_FLAG_EXC_ARGS_TUPLE,
    PYOBJECTHEADER_REFCOUNT_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYMEMORYVIEWOBJECT_BASE_OFFSET,
    PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET,
    PYBYTEARRAYOBJECT_BLOCK_OFFSET,
    PYBYTEARRAYOBJECT_CAPACITY_OFFSET,
    PYBYTEARRAYOBJECT_EXPORTS_OFFSET,
    PYBYTEARRAYOBJECT_DATA_OFFSET,
    PYBYTESOBJECT_BYTE_LEN_OFFSET,
    PYBYTESOBJECT_DATA_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_COMPLEX,
    PY_TYPE_COROUTINE,
    PY_TYPE_DICT,
    PY_TYPE_EXC,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_COROUTINE,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_NONE,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
    PYCLASSMETHODOBJECT_FUNC_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYSTATICMETHODOBJECT_FUNC_OFFSET,
    PYSTROBJECT_CP_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
)

from pcc.extern import extern, c_abi_export, c_abi_typed_export, c_ptr, c_double, c_int32, c_int64, c_void
from pcc.unsafe import (
    int_to_ptr,
    atomic_load_i64,
    atomic_rmw_i64,
    define_global_i32,
    define_global_i32_array,
    define_global_i64_array,
    define_thread_local_ptr_null,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    cstr,
    float_to_i64,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_f64,
    load_ptr,
    memcpy,
    memmove,
    unsigned_div_i64,
    memset,
    null,
    ptr_add,
    ptr_diff,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i8,
    store_i64,
    store_f64,
    store_ptr,
    strlen,
    untag_int,
    target_sys_platform,
)

define_global_i64_array("pcc_guarded_loop_counters", 0, 0, 0, 0, 0, 0)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
_memchr = extern("memchr", (c_ptr, c_int32, c_int64), c_ptr)
pcc_ascii_run = extern("pcc_ascii_run", (c_ptr, c_int64), c_int64)
_reverse_items = extern("pcc_buffer_reverse", (c_ptr, c_int64, c_int64), c_void)
_swap_items = extern("pcc_buffer_byteswap", (c_ptr, c_int64, c_int64), c_void)
_buffer_capacity = extern("pcc_buffer_capacity", (c_int64, c_int64, c_int64, c_int64), c_int64)
_buffer_join = extern("pcc_buffer_join", (c_ptr, c_int64, c_ptr, c_int64, c_ptr, c_int64), c_int64)
_buffer_repeat = extern("pcc_buffer_repeat", (c_ptr, c_int64, c_ptr, c_int64, c_int64), c_int64)
_buffer_concat = extern("pcc_buffer_concat", (c_ptr, c_int64, c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_byte_find = extern("pcc_byte_find", (c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_byte_rfind = extern("pcc_byte_rfind", (c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_byte_count = extern("pcc_byte_count", (c_ptr, c_int64, c_int64), c_int64)
pcc_hex_digits = extern("pcc_hex_digits", (c_ptr, c_ptr, c_int64), c_void)
pcc_hex_run = extern("pcc_hex_run", (c_ptr, c_ptr, c_int64), c_int64)
pcc_byte_occurrences = extern("pcc_byte_occurrences", (c_ptr, c_int64, c_ptr, c_int64), c_int64)
pcc_list_lock = extern("pcc_list_lock", (c_ptr,), c_void)
pcc_list_unlock = extern("pcc_list_unlock", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
pcc_list_append_new = extern("pcc_list_append_new", (c_ptr, c_ptr), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_exc_get_message = extern("py_exc_get_message", (c_ptr,), c_ptr)
py_exc_member_value = extern("py_exc_member_value", (c_ptr, c_ptr, c_int64), c_ptr)
py_exc_repr_members = extern("py_exc_repr_members", (c_ptr, c_ptr), c_ptr)
py_exc_plain_repr = extern("py_exc_plain_repr", (c_ptr,), c_ptr)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
pcc_capi_exception_type = extern("pcc_capi_exception_type", (c_ptr,), c_ptr)
py_class_builtin_definer = extern("py_class_builtin_definer", (c_ptr, c_ptr), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_add = extern("py_int_add", (c_ptr, c_ptr), c_ptr)
py_int_mul = extern("py_int_mul", (c_ptr, c_ptr), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_slice_index_i64 = extern("py_slice_index_i64", (c_ptr, c_int64), c_int64)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_int_to_str_obj = extern("py_int_to_str_obj", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_gen_qualname = extern("py_gen_qualname", (c_ptr,), c_ptr)
py_frame_is = extern("py_frame_is", (c_ptr,), c_int64)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_exact_copy = extern("py_str_exact_copy", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_text_name = extern("py_text_name", (c_ptr,), c_ptr)
py_user_str_dispatch = extern("py_user_str_dispatch", (c_ptr,), c_ptr)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
pcc_capi_cext_object_repr = extern("pcc_capi_cext_object_repr", (c_ptr,), c_ptr)
pcc_capi_cext_object_str = extern("pcc_capi_cext_object_str", (c_ptr,), c_ptr)
pcc_capi_type_object_repr = extern("pcc_capi_type_object_repr", (c_ptr,), c_ptr)
pcc_capi_cext_object_type_name = extern("pcc_capi_cext_object_type_name", (c_ptr,), c_ptr)
py_user_repr_dispatch = extern("py_user_repr_dispatch", (c_ptr,), c_ptr)
pcc_class_kept_qualname = extern("pcc_class_kept_qualname", (c_ptr,), c_ptr)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_obj_id = extern("py_obj_id", (c_ptr,), c_int64)
py_func_display_name = extern("py_func_display_name", (c_ptr,), c_ptr)
py_func_kind = extern("py_func_kind", (c_ptr,), c_int64)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
py_func_type_tag = extern("py_func_type_tag", (c_ptr,), c_int64)
py_member_owner = extern("py_member_owner", (c_ptr,), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,), c_ptr)
py_bytes_join_members = extern("py_bytes_join_members", (c_ptr,), c_ptr)
pcc_capi_exporter_bytes = extern("pcc_capi_exporter_bytes", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_sequence_index_i64 = extern("py_sequence_index_i64", (c_ptr, c_ptr, c_ptr), c_int64)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_stack_exhausted = extern("py_stack_exhausted", (c_ptr,), c_int64)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_builtin_class_if_made = extern("py_exc_builtin_class_if_made", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_member_family = extern("py_exc_member_family", (c_ptr,), c_int64)
py_unicode_error_format = extern("py_unicode_error_format", (c_ptr, c_int64), c_ptr)
py_os_error_format = extern("py_os_error_format", (c_ptr, c_int64), c_ptr)
py_threading_class_of = extern("py_threading_class_of", (c_ptr,), c_ptr)
pcc_class_bind_member = extern("pcc_class_bind_member", (c_ptr, c_ptr, c_ptr), c_ptr)
py_file_repr = extern("py_file_repr", (c_ptr,), c_ptr)
py_weakref_repr = extern("py_weakref_repr", (c_ptr,), c_ptr)
py_exc_repr = extern("py_exc_repr", (c_ptr,), c_ptr)
py_exc_get_args = extern("py_exc_get_args", (c_ptr,), c_ptr)
py_complex_repr = extern("py_complex_repr", (c_ptr,), c_ptr)
py_instance_getattr = extern("py_instance_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_iterable_ask_length = extern("py_iterable_ask_length", (c_ptr,), c_int64)
py_list_extend_items = extern("py_list_extend_items", (c_ptr, c_ptr), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_raise_conversion_result_error = extern("py_raise_conversion_result_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_mem_alloc = extern("py_mem_alloc", (c_int64,), c_ptr)
py_mem_free = extern("py_mem_free", (c_ptr,), c_void)
pcc_errno_message_into = extern("pcc_errno_message_into", (c_int32, c_ptr, c_int64), c_int32)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_bigint_to_double = extern("py_bigint_to_double", (c_ptr,), c_double)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_float_repr_shortest = extern("py_float_repr_shortest", (c_ptr,), c_ptr)
pcc_float_round_fixed_f64 = extern(
    "pcc_float_round_fixed_f64", (c_double, c_int64), c_double
)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
hypot_c = extern("hypot", (c_double, c_double), c_double)
pow_c = extern("pow", (c_double, c_double), c_double)
atan2_c = extern("atan2", (c_double, c_double), c_double)
exp_c = extern("exp", (c_double,), c_double)
log_c = extern("log", (c_double,), c_double)
cos_c = extern("cos", (c_double,), c_double)
sin_c = extern("sin", (c_double,), c_double)
strtod_c = extern("strtod", (c_ptr, c_ptr), c_double)
scalbn_c = extern("scalbn", (c_double, c_int32), c_double)


def _type_of(obj) -> int:
    # Offsets and type-tag literals inlined to avoid module-level
    # runtime-initialized globals (which require a main() and conflict
    # with library linkage). See py_internal.h / PY_TYPE_* enum.
    if is_tagged_int(obj):
        return PY_TYPE_INT  # PY_TYPE_INT
    return load_i32(obj, 8)  # PyObjectHeader.type_tag


@c_abi_export("py_float_from_f64")
def py_float_from_f64(v: float):
    # PyFloatObject layout (24 bytes):
    #   0   refcount (i64)
    #   8   type_tag (i32) = PY_TYPE_FLOAT (3)
    #   12  flags    (i32)
    #   16  value    (f64)
    p = pcc_gc_alloc(24, PY_TYPE_FLOAT, 0)
    if ptr_is_null(p):
        return null()
    store_i64(p, 0, 1)
    store_i32(p, 8, PY_TYPE_FLOAT)
    store_f64(p, 16, v)
    return p


@c_abi_export("py_float_store_local")
def py_float_store_local(slot, owned: int, value: float) -> int:
    """``x = value`` for a local of the running function. ``owned`` says
    whether its slot holds a reference, which is then given up; after the
    store it holds one. -1 with an error, and nothing changed, for no memory.

    A float that has this one reference is freed by the assignment, so nobody
    can look at it afterwards: it takes the new value and stays. Another thread
    may have had one until now; it read the float before it gave that up.
    pcc/proof/float_slot.py.
    """
    held = load_ptr(slot, 0)
    if owned != 0 and ptr_is_null(held) == 0 and is_tagged_int(held) == 0:
        if load_i32(held, 8) == PY_TYPE_FLOAT and (load_i32(held, 12) & PY_FLAG_IMMORTAL) == 0:
            if atomic_load_i64(held, 0, "acquire") == 1:
                store_f64(held, 16, value)
                return 0
    made = py_float_from_f64(value)
    if ptr_is_null(made) != 0:
        return -1
    store_ptr(slot, 0, made)
    if owned != 0:
        py_decref(held)
    return 0


@c_abi_export("pcc_float_write_over")
def pcc_float_write_over(held, value: float) -> int:
    """Give the float ``held`` another value, when the place that holds it has
    its only reference and is about to hold a new float of this value: 1. 0 for
    any other object, and then nothing has happened. As py_float_store_local,
    for a caller that has asked pcc_gc_counts_alone. pcc/proof/float_slot.py."""
    if ptr_is_null(held) != 0 or is_tagged_int(held) != 0:
        return 0
    if load_i32(held, 8) != PY_TYPE_FLOAT or (load_i32(held, 12) & PY_FLAG_IMMORTAL) != 0:
        return 0
    if load_i64(held, 0) != 1:
        return 0
    store_f64(held, 16, value)
    return 1


@c_abi_export("py_float_update_local")
def py_float_update_local(slot, owned: int, right, op_code: int) -> int:
    """``x = x + right``, ``x - right`` or ``x * right`` (``op_code`` 0, 1, 2)
    as py_float_store_local, when one is a float and the other a float or a
    small int: 1, or -1 with an error. Anything else is 0, and not touched."""
    left = load_ptr(slot, 0)
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        return 0
    floats: int = 0
    first: float = 0.0
    second: float = 0.0
    if is_tagged_int(left) != 0:
        first = float(untag_int(left))
    elif load_i32(left, 8) == PY_TYPE_FLOAT:
        first = load_f64(left, 16)
        floats = 1
    else:
        return 0
    if is_tagged_int(right) != 0:
        second = float(untag_int(right))
    elif load_i32(right, 8) == PY_TYPE_FLOAT:
        second = load_f64(right, 16)
        floats = 1
    else:
        return 0
    if floats == 0:
        return 0
    if op_code == 0:
        first = first + second
    elif op_code == 1:
        first = first - second
    else:
        first = first * second
    if py_float_store_local(slot, owned, first) != 0:
        return -1
    return 1


pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
PyFloat_AsDouble = extern("PyFloat_AsDouble", (c_ptr,), c_double)


@c_abi_export("py_float_to_f64")
def py_float_to_f64(o) -> float:
    if ptr_is_null(o):
        return 0.0
    if is_tagged_int(o):
        i: int = untag_int(o)
        return float(i)
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_FLOAT:  # PY_TYPE_FLOAT
        return load_f64(o, 16)
    if tag == PY_TYPE_INT:  # PY_TYPE_INT (bignum)
        wide: float = py_bigint_to_double(o)
        if wide - wide != 0.0:
            # Too large for a float: infinity, with CPython's error pending.
            py_raise_owned(py_exc_new(15, cstr("int too large to convert to float")))
        return wide
    if tag == PY_TYPE_BOOL:  # Header-only immutable singletons have no value payload.
        return 1.0 if ptr_eq(o, global_load_ptr("py_True")) != 0 else 0.0
    # An int or float subclass instance converts by the value its payload
    # slot holds, as PyFloat_AsDouble reads a float subclass's ob_fval.
    payload = py_number_payload(o)
    if not ptr_is_null(payload):
        return py_float_to_f64(payload)
    if not ptr_is_null(pcc_capi_cext_type_for_object(o)):
        # An object of a C type: a subtype of float holds its double, another
        # number answers through nb_float or nb_index.
        return PyFloat_AsDouble(o)
    return 0.0


@c_abi_export("py_float_to_f64_checked")
def py_float_to_f64_checked(o) -> float:
    """py_float_to_f64 for a value whose type is not proven: an int, float or
    bool, or a subclass of int or float, converts as py_float_to_f64 reads
    it; any other object raises PyFloat_AsDouble's TypeError ("must be real
    number, not str"). NULL keeps the error its producer raised. With an error
    the answer is 0.0, whatever it was that went wrong, so a caller asks for
    the error only after a zero: pcc/proof/checked_float.py.
    """
    if ptr_is_null(o):
        return 0.0
    if is_tagged_int(o):
        return float(untag_int(o))
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_FLOAT:
        return load_f64(o, 16)
    if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
        if ptr_is_null(py_number_payload(o)) and ptr_is_null(pcc_capi_cext_type_for_object(o)):
            py_raise_type_named_error(cstr("must be real number, not "), o, cstr(""))
            return 0.0
    value: float = py_float_to_f64(o)
    if py_err_occurred() != 0:
        return 0.0
    return value


@c_abi_export("py_real_number")
def py_real_number(o):
    """NEW float with the value CPython's math functions read from ``o``: a
    float's or int's own, else its type's __float__, then its __index__. NULL
    with TypeError "must be real number, not T" for any other object, text
    included, which float() would parse."""
    value: float = PyFloat_AsDouble(o)
    if py_err_occurred() != 0:
        return null()
    return py_float_from_f64(value)


@c_abi_export("py_float_is_integer")
def py_float_is_integer(o) -> int:
    # float.is_integer(): finite and no fractional part
    # (avoids math.h: |v|>=2^53 is always
    # integral; otherwise fits int64 so the truncate round-trip is exact).
    v: float = py_float_to_f64(o)
    if v != v:  # nan
        return 0
    if v != 0.0 and v == v * 2.0:  # +/-inf
        return 0
    a: float = v
    if a < 0.0:
        a = 0.0 - a
    if a >= 9007199254740992.0:  # >= 2^53
        return 1
    iv: int = int(v)
    if v == float(iv):
        return 1
    return 0


@c_abi_export("py_float_add")
def py_float_add(a, b):
    # float + numeric -> float, matching CPython float.__add__/__radd__. This is
    # the generic-object add path used when either operand is a float (e.g. a
    # boxed result of true-division: ``obj.attr / n + m``). py_float_to_f64
    # coerces int / bool / float to a double; a non-numeric operand returns
    # null so the caller surfaces the error instead of a wrong number. Was an
    # unimplemented stub (TODO phase3) -> float arithmetic via py_obj_add
    # silently produced null in DEFAULT mode.
    at: int = _type_of(a)
    bt: int = _type_of(b)
    a_num: int = 0
    if at == PY_TYPE_BOOL or at == PY_TYPE_INT or at == PY_TYPE_FLOAT:
        a_num = 1
    b_num: int = 0
    if bt == PY_TYPE_BOOL or bt == PY_TYPE_INT or bt == PY_TYPE_FLOAT:
        b_num = 1
    if a_num == 1 and b_num == 1:
        return _float_result(py_float_to_f64(a) + py_float_to_f64(b))
    return null()


def _float_result(value: float):
    """NEW float, or NULL when an int operand was too large for a float."""
    if value - value != 0.0 and py_err_occurred() != 0:
        return null()
    return py_float_from_f64(value)


@c_abi_export("py_float_sub")
def py_float_sub(a, b):
    # float - numeric -> float (mirrors py_float_add). Non-numeric -> null.
    at: int = _type_of(a)
    bt: int = _type_of(b)
    a_num: int = 0
    if at == PY_TYPE_BOOL or at == PY_TYPE_INT or at == PY_TYPE_FLOAT:
        a_num = 1
    b_num: int = 0
    if bt == PY_TYPE_BOOL or bt == PY_TYPE_INT or bt == PY_TYPE_FLOAT:
        b_num = 1
    if a_num == 1 and b_num == 1:
        return _float_result(py_float_to_f64(a) - py_float_to_f64(b))
    return null()


@c_abi_export("py_float_mul")
def py_float_mul(a, b):
    # float * numeric -> float (mirrors py_float_add). Non-numeric -> null.
    at: int = _type_of(a)
    bt: int = _type_of(b)
    a_num: int = 0
    if at == PY_TYPE_BOOL or at == PY_TYPE_INT or at == PY_TYPE_FLOAT:
        a_num = 1
    b_num: int = 0
    if bt == PY_TYPE_BOOL or bt == PY_TYPE_INT or bt == PY_TYPE_FLOAT:
        b_num = 1
    if a_num == 1 and b_num == 1:
        return _float_result(py_float_to_f64(a) * py_float_to_f64(b))
    return null()


@c_abi_export("py_float_round_ndigits")
def py_float_round_ndigits(v: float, ndigits: int):
    """float.__round__(ndigits) as a NEW float; OverflowError, as CPython's
    double_round, when a finite value rounds past the double range."""
    rounded: float = pcc_float_round_fixed_f64(v, ndigits)
    if rounded != 0.0 and rounded == rounded * 2.0 and (v == 0.0 or v != v * 2.0):
        py_raise_owned(py_exc_new(15, cstr("rounded value too large to represent")))
        return null()
    return py_float_from_f64(rounded)


def _store_u64_decimal(buf, pos: int, value: int) -> int:
    if value == 0:
        store_i8(buf, pos, 48)
        return pos + 1
    tmp = py_mem_alloc(32)
    if ptr_is_null(tmp):
        return pos
    n: int = 0
    v: int = value
    while v > 0:
        digit: int = v % 10
        store_i8(tmp, n, 48 + digit)
        n = n + 1
        v = v // 10
    i: int = n - 1
    while i >= 0:
        store_i8(buf, pos, load_i8(tmp, i))
        pos = pos + 1
        i = i - 1
    py_mem_free(tmp)
    return pos


@c_abi_export("py_float_format_fixed")
def py_float_format_fixed(o, precision: int):
    if precision < 0:
        precision = 6
    if precision > 9:
        precision = 9
    v: float = py_float_to_f64(o)
    neg: int = 0
    if v < 0.0:
        neg = 1
        v = 0.0 - v
    scale: int = 1
    i: int = 0
    while i < precision:
        scale = scale * 10
        i = i + 1
    scaled: int = int(v * float(scale) + 0.5)
    whole: int = scaled // scale
    frac: int = scaled % scale
    buf = py_mem_alloc(96)
    if ptr_is_null(buf):
        return null()
    pos: int = 0
    if neg != 0:
        store_i8(buf, pos, 45)
        pos = pos + 1
    pos = _store_u64_decimal(buf, pos, whole)
    if precision > 0:
        store_i8(buf, pos, 46)
        pos = pos + 1
        div: int = scale // 10
        while div > 0:
            digit: int = (frac // div) % 10
            store_i8(buf, pos, 48 + digit)
            pos = pos + 1
            div = div // 10
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


@c_abi_export("py_complex_new")
def py_complex_new(real: float, imag: float):
    # PyComplexObject layout: header + real@16 + imag@24.
    p = pcc_gc_alloc(32, PY_TYPE_COMPLEX, 0)
    if ptr_is_null(p):
        return null()
    store_i64(p, 0, 1)
    store_i32(p, 8, PY_TYPE_COMPLEX)  # PY_TYPE_COMPLEX
    store_f64(p, 16, real)
    store_f64(p, 24, imag)
    return p


def _complex_real_part(o) -> float:
    if ptr_is_null(o):
        return 0.0
    if is_tagged_int(o):
        i: int = untag_int(o)
        return float(i)
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_COMPLEX:
        return load_f64(o, 16)
    if tag == PY_TYPE_FLOAT:
        return load_f64(o, 16)
    if tag == PY_TYPE_INT:
        return py_bigint_to_double(o)
    if tag == PY_TYPE_BOOL:
        return 1.0 if ptr_eq(o, global_load_ptr("py_True")) != 0 else 0.0
    return 0.0


def _complex_imag_part(o) -> float:
    if ptr_is_null(o):
        return 0.0
    if is_tagged_int(o):
        return 0.0
    if load_i32(o, 8) == PY_TYPE_COMPLEX:
        return load_f64(o, 24)
    return 0.0


@c_abi_export("py_complex_real")
def py_complex_real(o):
    return py_float_from_f64(_complex_real_part(o))


@c_abi_export("py_complex_imag")
def py_complex_imag(o):
    return py_float_from_f64(_complex_imag_part(o))


@c_abi_export("py_complex_add")
def py_complex_add(a, b):
    return py_complex_new(
        _complex_real_part(a) + _complex_real_part(b),
        _complex_imag_part(a) + _complex_imag_part(b),
    )


def _f64_is_nan(x: float) -> int:
    if x != x:
        return 1
    return 0


def _f64_is_inf(x: float) -> int:
    if x != x:
        return 0
    if x - x != 0.0:
        return 1
    return 0


def _f64_abs(x: float) -> float:
    if x < 0.0:
        return 0.0 - x
    return x


def _math_generic():
    """No user operation has run. Keep the original sequence for math.py."""
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


@c_abi_export("py_math_sumprod_tuple")
def py_math_sumprod_tuple(left, right):
    """Accumulate exact small integer products without a pair of iterators.

    The next term has magnitude at most 2**60 and the accepted prefix
    at most 2**61. The addition is safe before the next prefix check.
    """
    if _type_of(left) != PY_TYPE_TUPLE or _type_of(right) != PY_TYPE_TUPLE:
        return _math_generic()
    count: int = py_tuple_len(left)
    if count != py_tuple_len(right) or count > 4096:
        return _math_generic()
    total: int = 0
    index: int = 0
    while index < count:
        offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + index * 8
        a = load_ptr(left, offset)
        b = load_ptr(right, offset)
        if is_tagged_int(a) == 0 or is_tagged_int(b) == 0:
            return _math_generic()
        x: int = untag_int(a)
        y: int = untag_int(b)
        if x < -1073741824 or x > 1073741824 or y < -1073741824 or y > 1073741824:
            return _math_generic()
        total = total + x * y
        if total < -2305843009213693952 or total > 2305843009213693952:
            return _math_generic()
        index += 1
    return py_int_from_i64(total)


@c_abi_export("py_math_fsum_tuple")
def py_math_fsum_tuple(seq):
    """The finite, no-callback part of math.fsum on a short immutable tuple.

    At most one additional partial survives a step. The write position
    never runs ahead of the read position. An exceptional intermediate
    or an operand requiring conversion leaves the whole input untouched.
    """
    if _type_of(seq) != PY_TYPE_TUPLE:
        return _math_generic()
    count: int = py_tuple_len(seq)
    if count > 32:
        return _math_generic()
    partials = stack_alloc(32 * 8)
    n: int = 0
    index: int = 0
    x: float = 0.0
    y: float = 0.0
    hi: float = 0.0
    lo: float = 0.0
    while index < count:
        item = pcc_gc_load_ptr(seq, ptr_add(seq, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8))
        if is_tagged_int(item) != 0:
            small: int = untag_int(item)
            if small < -9007199254740992 or small > 9007199254740992:
                return _math_generic()
            x = float(small)
        elif load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FLOAT:
            x = load_f64(item, 16)
        else:
            return _math_generic()
        kept: int = 0
        j: int = 0
        while j < n:
            y = load_f64(partials, j * 8)
            if _f64_abs(x) < _f64_abs(y):
                tmp: float = y
                y = x
                x = tmp
            hi = x + y
            lo = y - (hi - x)
            if lo != 0.0:
                store_f64(partials, kept * 8, lo)
                kept += 1
            x = hi
            j += 1
        n = kept
        if x != 0.0:
            if _f64_is_nan(x) != 0 or _f64_is_inf(x) != 0:
                return _math_generic()
            store_f64(partials, n * 8, x)
            n += 1
        index += 1
    if n == 0:
        return py_float_from_f64(0.0)
    n -= 1
    hi = load_f64(partials, n * 8)
    while n > 0:
        x = hi
        n -= 1
        y = load_f64(partials, n * 8)
        hi = x + y
        lo = y - (hi - x)
        if lo != 0.0:
            break
    # The same half-even correction as the general iterable path.
    if n > 0:
        following: float = load_f64(partials, (n - 1) * 8)
        if (lo < 0.0 and following < 0.0) or (lo > 0.0 and following > 0.0):
            y = lo * 2.0
            x = hi + y
            if y == x - hi:
                hi = x
    return py_float_from_f64(hi)


def _f64_integer_kind(x: float) -> int:
    """For a finite ``x``: 0 when not an integer, 1 even integer, 2 odd."""
    if _f64_abs(x) >= 9007199254740992.0:
        # Every double at or above 2**53 is an even integer.
        return 1
    whole: int = float_to_i64(x)
    if float(whole) != x:
        return 0
    if (whole & 1) != 0:
        return 2
    return 1


def _float_pow_overflow():
    """CPython's ``PyErr_SetFromErrno(PyExc_OverflowError)`` for ERANGE."""
    message = stack_alloc(256)
    pcc_errno_message_into(34, message, 256)
    count: int = strlen(message)
    text = py_mem_alloc(count + 16)
    if ptr_is_null(text) != 0:
        py_raise_owned(py_exc_new(15, message))
        return null()
    memcpy(text, cstr("(34, '"), 6)
    memcpy(ptr_add(text, 6), message, count)
    store_i8(text, 6 + count, 39)
    store_i8(text, 7 + count, 41)
    store_i8(text, 8 + count, 0)
    error = py_exc_new(15, text)
    py_mem_free(text)
    if ptr_is_null(error) != 0:
        return null()
    args = py_tuple_new(2)
    if ptr_is_null(args) == 0:
        number = py_int_from_i64(34)
        py_tuple_set_item(args, 0, number)
        py_decref(number)
        words = py_str_new(message, count)
        py_tuple_set_item(args, 1, words)
        py_decref(words)
        py_obj_setattr(error, cstr("args"), args)
        py_decref(args)
    py_raise_owned(error)
    return null()


@c_abi_export("py_float_pow")
def py_float_pow(a, b):
    """CPython's float_pow for numeric operands, one of them a float.

    An int raised to a negative int is computed here too, as CPython's
    int_pow does: special values, the sign of zero, negative bases with
    fractional exponents (a complex result) and overflow follow CPython.
    """
    iv: float = py_float_to_f64(a)
    iw: float = py_float_to_f64(b)
    if py_err_occurred() != 0:
        return null()
    if iw == 0.0:
        return py_float_from_f64(1.0)
    if _f64_is_nan(iv) != 0:
        return py_float_from_f64(iv)
    if _f64_is_nan(iw) != 0:
        if iv == 1.0:
            return py_float_from_f64(1.0)
        return py_float_from_f64(iw)
    if _f64_is_inf(iw) != 0:
        magnitude: float = _f64_abs(iv)
        if magnitude == 1.0:
            return py_float_from_f64(1.0)
        if (iw > 0.0) == (magnitude > 1.0):
            return py_float_from_f64(_f64_abs(iw))
        return py_float_from_f64(0.0)
    if _f64_is_inf(iv) != 0:
        odd: int = _f64_integer_kind(iw)
        if iw > 0.0:
            if odd == 2:
                return py_float_from_f64(iv)
            return py_float_from_f64(_f64_abs(iv))
        if odd == 2 and iv < 0.0:
            return py_float_from_f64(0.0 * -1.0)
        return py_float_from_f64(0.0)
    if iv == 0.0:
        if iw < 0.0:
            py_raise_owned(py_exc_new(9, cstr("zero to a negative power")))
            return null()
        if _f64_integer_kind(iw) == 2:
            return py_float_from_f64(iv)
        return py_float_from_f64(0.0)
    negate: int = 0
    if iv < 0.0:
        kind: int = _f64_integer_kind(iw)
        if kind == 0:
            # A negative number to a fractional power is complex.
            return py_complex_pow(a, b)
        iv = 0.0 - iv
        if kind == 2:
            negate = 1
    if iv == 1.0:
        if negate != 0:
            return py_float_from_f64(-1.0)
        return py_float_from_f64(1.0)
    result: float = pow_c(iv, iw)
    if _f64_is_inf(result) != 0:
        return _float_pow_overflow()
    if negate != 0:
        result = result * -1.0  # a result of 0 becomes -0
    return py_float_from_f64(result)


@c_abi_export("py_float_pow_double")
def py_float_pow_double(x: float, y: float) -> float:
    """``x ** y`` where the C function gave no finite value: the value Python
    defines, or its exception pending."""
    base = py_float_from_f64(x)
    exponent = py_float_from_f64(y)
    power = null()
    if ptr_is_null(base) == 0 and ptr_is_null(exponent) == 0:
        power = py_float_pow(base, exponent)
    if ptr_is_null(base) == 0:
        py_decref(base)
    if ptr_is_null(exponent) == 0:
        py_decref(exponent)
    if ptr_is_null(power) != 0:
        return 0.0
    if load_i32(power, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FLOAT:
        py_decref(power)
        py_raise_owned(py_exc_new(11, cstr(
            "a negative float to a fractional power is complex, which a value of type float cannot hold; "
            "write complex(x) ** y")))
        return 0.0
    value: float = py_float_to_f64(power)
    py_decref(power)
    return value


@c_abi_export("py_complex_pow")
def py_complex_pow(a, b):
    """Complex exponentiation matching CPython's small-int and polar paths."""
    base_real: float = _complex_real_part(a)
    base_imag: float = _complex_imag_part(a)
    exponent_real: float = _complex_real_part(b)
    exponent_imag: float = _complex_imag_part(b)

    if exponent_real == 0.0 and exponent_imag == 0.0:
        return py_complex_new(1.0, 0.0)

    if base_real == 0.0 and base_imag == 0.0:
        if exponent_imag != 0.0 or exponent_real < 0.0:
            error = py_exc_new(
                9, cstr("zero to a negative or complex power")
            )
            py_raise(error)
            if ptr_is_null(error) == 0:
                py_decref(error)
            return null()
        return py_complex_new(0.0, 0.0)

    exponent_abs: float = exponent_real
    if exponent_abs < 0.0:
        exponent_abs = 0.0 - exponent_abs
    if exponent_imag == 0.0 and exponent_abs <= 100.0:
        integer_exponent: int = float_to_i64(exponent_real)
        if float(integer_exponent) == exponent_real:
            positive_exponent: int = integer_exponent
            reciprocal: int = 0
            if positive_exponent < 0:
                positive_exponent = 0 - positive_exponent
                reciprocal = 1

            result_real: float = 1.0
            result_imag: float = 0.0
            power_real: float = base_real
            power_imag: float = base_imag
            mask: int = 1
            while mask > 0 and positive_exponent >= mask:
                if positive_exponent & mask:
                    next_real: float = (
                        result_real * power_real
                        - result_imag * power_imag
                    )
                    next_imag: float = (
                        result_real * power_imag
                        + result_imag * power_real
                    )
                    result_real = next_real
                    result_imag = next_imag
                mask = mask << 1
                square_real: float = (
                    power_real * power_real - power_imag * power_imag
                )
                square_imag: float = 2.0 * power_real * power_imag
                power_real = square_real
                power_imag = square_imag

            if reciprocal != 0:
                abs_real: float = result_real
                if abs_real < 0.0:
                    abs_real = 0.0 - abs_real
                abs_imag: float = result_imag
                if abs_imag < 0.0:
                    abs_imag = 0.0 - abs_imag
                quotient_real: float = 0.0
                quotient_imag: float = 0.0
                if abs_real >= abs_imag:
                    if abs_real != 0.0:
                        ratio: float = result_imag / result_real
                        denominator: float = (
                            result_real + result_imag * ratio
                        )
                        quotient_real = 1.0 / denominator
                        quotient_imag = (0.0 - ratio) / denominator
                else:
                    ratio2: float = result_real / result_imag
                    denominator2: float = (
                        result_real * ratio2 + result_imag
                    )
                    quotient_real = ratio2 / denominator2
                    quotient_imag = -1.0 / denominator2
                result_real = quotient_real
                result_imag = quotient_imag
            return py_complex_new(result_real, result_imag)

    magnitude: float = hypot_c(base_real, base_imag)
    length: float = pow_c(magnitude, exponent_real)
    angle: float = atan2_c(base_imag, base_real)
    phase: float = angle * exponent_real
    if exponent_imag != 0.0:
        length = length / exp_c(angle * exponent_imag)
        phase = phase + exponent_imag * log_c(magnitude)
    return py_complex_new(length * cos_c(phase), length * sin_c(phase))


def _fromhex_is_space(value: int) -> int:
    if value == 32 or value == 9 or value == 10:
        return 1
    if value == 13 or value == 11 or value == 12:
        return 1
    return 0


def _fromhex_digit(value: int) -> int:
    if value >= 48 and value <= 57:
        return value - 48
    if value >= 97 and value <= 102:
        return value - 97 + 10
    if value >= 65 and value <= 70:
        return value - 65 + 10
    return -1


def _fromhex_ascii_lower(value: int) -> int:
    if value >= 65 and value <= 90:
        return value - 65 + 97
    return value


def _fromhex_matches(data, pos: int, length: int, word, word_len: int) -> int:
    if pos + word_len > length:
        return 0
    i: int = 0
    while i < word_len:
        if _fromhex_ascii_lower(load_i8(data, pos + i)) != load_i8(word, i):
            return 0
        i = i + 1
    return 1


def _fromhex_raise(kind: int, message) -> None:
    error = py_exc_new(kind, message)
    py_raise(error)
    if ptr_is_null(error) == 0:
        py_decref(error)


@c_abi_export("py_float_fromhex")
def py_float_fromhex(text):
    """Parse CPython-compatible hexadecimal float syntax without libpython.

    A str subclass is read by its value; any other argument raises
    float_fromhex's PyUnicode_AsUTF8AndSize TypeError."""
    if ptr_is_null(text) == 0 and is_tagged_int(text) == 0 and _type_of(text) != PY_TYPE_STR:
        text = py_str_payload(text)
    if ptr_is_null(text) != 0 or is_tagged_int(text) or _type_of(text) != PY_TYPE_STR:
        _fromhex_raise(3, cstr("bad argument type for built-in operation"))
        return null()
    data = py_str_utf8(text)
    if ptr_is_null(data) != 0:
        _fromhex_raise(2, cstr("invalid hexadecimal floating-point string"))
        return null()
    length: int = py_str_byte_len(text)

    pos: int = 0
    while pos < length and _fromhex_is_space(load_i8(data, pos)) != 0:
        pos = pos + 1
    sign: float = 1.0
    if pos < length and load_i8(data, pos) == 43:
        pos = pos + 1
    elif pos < length and load_i8(data, pos) == 45:
        sign = -1.0
        pos = pos + 1

    special_len: int = 0
    special_kind: int = 0
    if _fromhex_matches(data, pos, length, cstr("infinity"), 8) != 0:
        special_len = 8
        special_kind = 1
    elif _fromhex_matches(data, pos, length, cstr("inf"), 3) != 0:
        special_len = 3
        special_kind = 1
    elif _fromhex_matches(data, pos, length, cstr("nan"), 3) != 0:
        special_len = 3
        special_kind = 2
    if special_len > 0:
        tail: int = pos + special_len
        while tail < length and _fromhex_is_space(load_i8(data, tail)) != 0:
            tail = tail + 1
        if tail != length:
            _fromhex_raise(2, cstr("invalid hexadecimal floating-point string"))
            return null()
        end_slot = stack_alloc(8)
        store_ptr(end_slot, 0, null())
        special_value: float = 0.0
        if special_kind == 1:
            special_value = strtod_c(cstr("inf"), end_slot)
            special_value = sign * special_value
        else:
            special_value = strtod_c(cstr("nan"), end_slot)
        return py_float_from_f64(special_value)

    if pos + 1 < length and load_i8(data, pos) == 48:
        marker: int = load_i8(data, pos + 1)
        if marker == 120 or marker == 88:
            pos = pos + 2
    coefficient_start: int = pos
    integer_digits: int = 0
    while pos < length and _fromhex_digit(load_i8(data, pos)) >= 0:
        integer_digits = integer_digits + 1
        pos = pos + 1
    coefficient_dot: int = pos
    fraction_digits: int = 0
    had_dot: int = 0
    if pos < length and load_i8(data, pos) == 46:
        had_dot = 1
        pos = pos + 1
        while pos < length and _fromhex_digit(load_i8(data, pos)) >= 0:
            fraction_digits = fraction_digits + 1
            pos = pos + 1
    coefficient_end: int = pos
    total_digits: int = integer_digits + fraction_digits
    if total_digits == 0:
        _fromhex_raise(2, cstr("invalid hexadecimal floating-point string"))
        return null()

    exponent: int = 0
    if pos < length:
        exponent_marker: int = load_i8(data, pos)
        if exponent_marker == 112 or exponent_marker == 80:
            pos = pos + 1
            exponent_sign: int = 1
            if pos < length and load_i8(data, pos) == 43:
                pos = pos + 1
            elif pos < length and load_i8(data, pos) == 45:
                exponent_sign = -1
                pos = pos + 1
            if pos >= length:
                _fromhex_raise(
                    2, cstr("invalid hexadecimal floating-point string")
                )
                return null()
            first_exponent_digit: int = load_i8(data, pos)
            if first_exponent_digit < 48 or first_exponent_digit > 57:
                _fromhex_raise(
                    2, cstr("invalid hexadecimal floating-point string")
                )
                return null()
            exponent_value: int = 0
            exponent_overflow: int = 0
            while pos < length:
                digit_byte: int = load_i8(data, pos)
                if digit_byte < 48 or digit_byte > 57:
                    break
                if exponent_value < 100000000:
                    exponent_value = exponent_value * 10 + digit_byte - 48
                else:
                    exponent_overflow = 1
                pos = pos + 1
            if exponent_overflow != 0:
                if exponent_sign < 0:
                    exponent = -1000000000
                else:
                    exponent = 1000000000
            else:
                exponent = exponent_sign * exponent_value

    while pos < length and _fromhex_is_space(load_i8(data, pos)) != 0:
        pos = pos + 1
    if pos != length:
        _fromhex_raise(2, cstr("invalid hexadecimal floating-point string"))
        return null()

    # Locate the first nonzero hexadecimal digit.  Only its leading-bit
    # width plus the number of remaining nibbles is needed to determine the
    # unbiased binary exponent; arbitrarily long tails are reduced to one
    # sticky bit below.
    first_digit_ordinal: int = -1
    first_digit_value: int = 0
    digit_ordinal: int = 0
    source: int = coefficient_start
    while source < coefficient_end:
        source_byte: int = load_i8(data, source)
        if source_byte != 46:
            source_digit: int = _fromhex_digit(source_byte)
            if first_digit_ordinal < 0 and source_digit != 0:
                first_digit_ordinal = digit_ordinal
                first_digit_value = source_digit
            digit_ordinal = digit_ordinal + 1
        source = source + 1
    if first_digit_ordinal < 0:
        return py_float_from_f64(sign * 0.0)

    first_digit_bits: int = 1
    if first_digit_value >= 8:
        first_digit_bits = 4
    elif first_digit_value >= 4:
        first_digit_bits = 3
    elif first_digit_value >= 2:
        first_digit_bits = 2
    significant_bits: int = (
        first_digit_bits
        + (total_digits - first_digit_ordinal - 1) * 4
    )
    top_exponent: int = (
        significant_bits - 1 + exponent - fraction_digits * 4
    )
    if top_exponent > 1023:
        _fromhex_raise(
            15, cstr("hexadecimal value too large to represent as a float")
        )
        return null()
    if top_exponent < -1075:
        return py_float_from_f64(sign * 0.0)

    precision: int = 53
    if top_exponent < -1022:
        precision = top_exponent + 1075
    keep_bits: int = precision + 1
    accumulated: int = 0
    collected: int = 0
    sticky: int = 0
    started: int = 0
    source = coefficient_start
    while source < coefficient_end:
        source_byte = load_i8(data, source)
        if source_byte != 46:
            source_digit = _fromhex_digit(source_byte)
            bit_index: int = 3
            while bit_index >= 0:
                bit: int = (source_digit >> bit_index) & 1
                if started == 0:
                    if bit != 0:
                        started = 1
                    else:
                        bit_index = bit_index - 1
                        continue
                if collected < keep_bits:
                    accumulated = (accumulated << 1) | bit
                    collected = collected + 1
                elif bit != 0:
                    sticky = 1
                bit_index = bit_index - 1
        source = source + 1

    significand: int = accumulated
    if significant_bits <= precision:
        significand = significand << (precision - significant_bits)
    else:
        guard: int = significand & 1
        significand = significand >> 1
        if guard != 0 and (sticky != 0 or (significand & 1) != 0):
            significand = significand + 1
        if precision > 0 and significand == (1 << precision):
            significand = significand >> 1
            top_exponent = top_exponent + 1
            if top_exponent > 1023:
                _fromhex_raise(
                    15,
                    cstr("hexadecimal value too large to represent as a float"),
                )
                return null()
    if significand == 0:
        return py_float_from_f64(sign * 0.0)
    scale_exponent: int = top_exponent - (precision - 1)
    parsed: float = scalbn_c(float(significand), scale_exponent)
    return py_float_from_f64(sign * parsed)


# Conversion owns input, unwrapped payload base, element/index temporaries,
# output and suspended error independently, including aliases among them.
_BUFFER_SOURCE = 0
_BUFFER_LEAF = 1
_BUFFER_ITEM = 2
_BUFFER_INDEX = 3
_BUFFER_RESULT = 4
_BUFFER_ERROR = 5
_BUFFER_COUNT = 6
_BUFFER_BYTES = 8

define_global_i32("pcc_buffer_borrowed_map", -1)
define_global_i32("pcc_bytearray_append_borrowed_map", -2)
define_global_i32("pcc_bytearray_slice_borrowed_map", -2)
pcc_gc_frame_enter_local = extern(
    "pcc_gc_frame_enter_local", (c_ptr, c_ptr), c_void
)
pcc_gc_frame_leave_local = extern("pcc_gc_frame_leave_local", (c_ptr,), c_void)
pcc_gc_resolve_borrowed_root_slot_unlocked = extern(
    "pcc_gc_resolve_borrowed_root_slot_unlocked", (c_ptr, c_int64), c_ptr
)
pcc_container_lock = extern("pcc_container_lock", (c_ptr,), c_void)
pcc_container_unlock = extern("pcc_container_unlock", (c_ptr,), c_void)
pcc_container_lock_pair = extern("pcc_container_lock_pair", (c_ptr, c_ptr), c_void)
pcc_container_unlock_pair = extern("pcc_container_unlock_pair", (c_ptr, c_ptr), c_void)
define_global_i32("pcc_buffer_owned_map", 6)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_borrowed = extern("pcc_gc_root_copy_borrowed", (c_ptr, c_ptr), c_int64)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
py_memoryview_bytes_data = extern("py_memoryview_bytes_data", (c_ptr,), c_ptr)
py_memoryview_bytes_len = extern("py_memoryview_bytes_len", (c_ptr,), c_int64)
py_memoryview_copy_out = extern("py_memoryview_copy_out", (c_ptr, c_ptr), c_int64)
py_memoryview_getitem = extern("py_memoryview_getitem", (c_ptr, c_ptr), c_ptr)
py_memoryview_released = extern("py_memoryview_released", (c_ptr,), c_int64)
py_memoryview_slice = extern("py_memoryview_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_memoryview_tobytes = extern("py_memoryview_tobytes", (c_ptr,), c_ptr)
py_memoryview_whole_base = extern("py_memoryview_whole_base", (c_ptr,), c_int64)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_obj_index_slots = extern("py_obj_index_slots", (c_ptr, c_ptr), c_int64)


def _buffer_error(kind: int, message) -> int:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(kind, message))
    return -1


def _buffer_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * _BUFFER_BYTES), null())


def _buffer_adopt(slots, index: int) -> int:
    slot = ptr_add(slots, index * _BUFFER_BYTES)
    if ptr_is_null(load_ptr(slot, 0)) != 0:
        return _buffer_error(19, cstr("buffer conversion: out of memory"))
    if py_err_occurred() != 0:
        return -1
    return 0


def _buffer_copy(slots, index: int, source, borrowed: int) -> int:
    destination = ptr_add(slots, index * _BUFFER_BYTES)
    status: int = -1
    if borrowed != 0:
        status = pcc_gc_root_copy_borrowed(destination, source)
    else:
        status = pcc_gc_root_copy(destination, source)
    if status < 0:
        return _buffer_error(19, cstr("buffer conversion: cannot retain owner"))
    return 0


def _buffer_new_raw(slots, data, count: int, mutable: int) -> int:
    result = ptr_add(slots, _BUFFER_RESULT * _BUFFER_BYTES)
    if mutable != 0:
        store_ptr(result, 0, _bytearray_new_raw(data, count))
    else:
        store_ptr(result, 0, py_bytes_new(data, count))
    return _buffer_adopt(slots, _BUFFER_RESULT)


def _buffer_count_fill(slots, mutable: int) -> int:
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    index = ptr_add(slots, _BUFFER_INDEX * _BUFFER_BYTES)
    if py_obj_index_slots(source, index) != 0:
        return -1
    if _buffer_adopt(slots, _BUFFER_INDEX) != 0:
        return -1
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    count: int = py_int_to_i64(load_ptr(index, 0), overflow)
    if py_err_occurred() != 0:
        return -1
    if load_i32(overflow, 0) != 0:
        return _buffer_error(15, cstr("byte count does not fit in an index-sized integer"))
    if count < 0:
        return _buffer_error(2, cstr("negative count"))
    if mutable == 0 and count > 9223372036854775807 - (PYBYTESOBJECT_DATA_OFFSET + 1):
        return _buffer_error(15, cstr("byte count is too large"))
    status: int = _buffer_new_raw(slots, null(), count, mutable)
    if status == 0 and count > 0:
        result = load_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES)
        memset(_bytes_data(result), 0, count)
    return status


def _leading_small_ints(sequence, tag: int, count: int, data) -> int:
    """Store the first items of a list or tuple as bytes, up to one that is
    not a small int from 0 to 255; how many those were. Reading such an item
    runs no code, so they are read in one transaction on the list."""
    at: int = 0
    if tag == PY_TYPE_LIST:
        pcc_list_lock(sequence)
        items = load_ptr(sequence, PYLISTOBJECT_ITEMS_OFFSET)
        length: int = load_i64(sequence, PYLISTOBJECT_LENGTH_OFFSET)
        if length < count:
            count = length
    else:
        items = ptr_add(sequence, PYTUPLEOBJECT_ITEMS_OFFSET)
    while at < count:
        item = load_ptr(items, at * 8)
        if is_tagged_int(item) == 0:
            break
        value: int = untag_int(item)
        if value < 0 or value > 255:
            break
        store_i8(data, at, value)
        at = at + 1
    if tag == PY_TYPE_LIST:
        pcc_list_unlock(sequence)
    return at


def _buffer_sequence_fill(slots, mutable: int) -> int:
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    item = ptr_add(slots, _BUFFER_ITEM * _BUFFER_BYTES)
    index = ptr_add(slots, _BUFFER_INDEX * _BUFFER_BYTES)
    tag: int = _type_of(load_ptr(source, 0))
    count: int = 0
    if tag == PY_TYPE_LIST:
        count = py_list_len(load_ptr(source, 0))
    else:
        count = py_tuple_len(load_ptr(source, 0))
    if py_err_occurred() != 0:
        return -1
    if count <= 0:
        return _buffer_new_raw(slots, null(), 0, mutable)
    data = py_mem_alloc(count)
    if ptr_is_null(data) != 0:
        return _buffer_error(19, cstr("byte sequence: out of memory"))
    status: int = 0
    current: int = _leading_small_ints(load_ptr(source, 0), tag, count, data)
    overflow = stack_alloc(4)
    while current < count and status == 0:
        if tag == PY_TYPE_LIST:
            store_ptr(item, 0, py_list_get(load_ptr(source, 0), current))
        else:
            store_ptr(item, 0, py_tuple_get(load_ptr(source, 0), current))
        status = _buffer_adopt(slots, _BUFFER_ITEM)
        if status == 0:
            status = py_obj_index_slots(item, index)
        if status == 0:
            status = _buffer_adopt(slots, _BUFFER_INDEX)
        if status == 0:
            store_i32(overflow, 0, 0)
            byte: int = py_int_to_i64(load_ptr(index, 0), overflow)
            if py_err_occurred() != 0:
                status = -1
            elif load_i32(overflow, 0) != 0 or byte < 0 or byte > 255:
                if mutable != 0:
                    status = _buffer_error(2, cstr("byte must be in range(0, 256)"))
                else:
                    status = _buffer_error(2, cstr("bytes must be in range(0, 256)"))
            else:
                store_i8(data, current, byte)
        if status == 0:
            _buffer_drop(slots, _BUFFER_INDEX)
            _buffer_drop(slots, _BUFFER_ITEM)
        current = current + 1
    if status == 0:
        status = _buffer_new_raw(slots, data, count, mutable)
    # Result/error remains in an owning root when freeing the unmanaged copy
    # buffer parks or runs diagnostics; a raw result never crosses this call.
    error = ptr_add(slots, _BUFFER_ERROR * _BUFFER_BYTES)
    py_tls_exc_swap_slot(error)
    py_mem_free(data)
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    return status


def _buffer_unwrap_leaf(slots) -> int:
    """Own in the LEAF slot an exact bytes or bytearray with the source's
    bytes: the source itself, the base a view shows whole, or a bytes copy of
    any other view's elements."""
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    view = load_ptr(source, 0)
    if _type_of(view) != PY_TYPE_MEMORYVIEW:
        return _buffer_copy(slots, _BUFFER_LEAF, source, 0)
    if py_memoryview_whole_base(view) != 0:
        return _buffer_copy(slots, _BUFFER_LEAF, ptr_add(view, PYMEMORYVIEWOBJECT_BASE_OFFSET), 1)
    store_ptr(slots, _BUFFER_LEAF * _BUFFER_BYTES, py_memoryview_tobytes(view))
    return _buffer_adopt(slots, _BUFFER_LEAF)


def _buffer_payload_fill(slots, mutable: int) -> int:
    source = load_ptr(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    if _type_of(source) == PY_TYPE_MEMORYVIEW:
        # A view's export fixes the length and storage it reads.
        viewed: int = py_memoryview_bytes_len(source)
        if py_err_occurred() != 0 or _buffer_new_raw(slots, null(), viewed, mutable) != 0:
            return -1
        return py_memoryview_copy_out(source, _bytes_data(load_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES)))
    if _buffer_unwrap_leaf(slots) != 0:
        return -1
    leaf = ptr_add(slots, _BUFFER_LEAF * _BUFFER_BYTES)
    # The actual leaf, not just an outer view, has its own owning slot.
    current = load_ptr(leaf, 0)
    if _type_of(current) == PY_TYPE_BYTEARRAY:
        # Owning the leaf does not freeze its logical payload.
        # Size the private destination, then take the pointer and length
        # together *after* its allocation/adoption. No raw source pointer
        # crosses the allocation and only one payload copy is needed. The
        # leaf's owning slot is this function's own: it never changes.
        _bytearray_lock(current)
        reserved: int = load_i64(current, 16)
        _bytearray_unlock(current)
        while True:
            if _buffer_new_raw(slots, null(), reserved, mutable) != 0:
                return -1
            current = load_ptr(leaf, 0)
            _bytearray_lock(current)
            live: int = load_i64(current, 16)
            if live == reserved:
                if live > 0:
                    dst = load_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES)
                    memcpy(_bytes_data(dst), _bytes_data(current), live)
                _bytearray_unlock(current)
                return 0
            _bytearray_unlock(current)
            # Preserve exact destination size without publishing a partial
            # value. Releasing an owner may park; do it outside the lock.
            _buffer_drop(slots, _BUFFER_RESULT)
            if py_err_occurred() != 0:
                return -1
            reserved = live
    # Immutable bytes retain the direct allocating-copy path.
    data = _bytes_data(current)
    count: int = py_bytes_len(load_ptr(leaf, 0))
    if py_err_occurred() != 0:
        return -1
    return _buffer_new_raw(slots, data, count, mutable)


def _type_error_pending() -> int:
    """Whether the pending exception is a TypeError (PY_EXC_TYPEERROR)."""
    current = py_current_exception()
    if ptr_is_null(current) != 0:
        return 0
    return py_exc_matches(current, py_exc_builtin_class(3))


def _buffer_dunder_bytes(slots) -> int:
    """bytes(x) of an object whose ``__bytes__`` the ITEM slot holds."""
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    leaf = ptr_add(slots, _BUFFER_LEAF * _BUFFER_BYTES)
    item = ptr_add(slots, _BUFFER_ITEM * _BUFFER_BYTES)
    result = ptr_add(slots, _BUFFER_RESULT * _BUFFER_BYTES)
    store_ptr(leaf, 0, py_tuple_new(0))
    if _buffer_adopt(slots, _BUFFER_LEAF) != 0:
        return -1
    store_ptr(result, 0, py_obj_call(load_ptr(item, 0), load_ptr(leaf, 0), global_load_ptr("py_None")))
    _buffer_drop(slots, _BUFFER_LEAF)
    _buffer_drop(slots, _BUFFER_ITEM)
    if ptr_is_null(load_ptr(result, 0)) != 0:
        if py_err_occurred() != 0:
            return -1
        return _buffer_error(19, cstr("__bytes__ returned NULL without an exception"))
    if _type_of(load_ptr(result, 0)) != PY_TYPE_BYTES:
        py_raise_conversion_result_error(
            load_ptr(source, 0), cstr(".__bytes__() must return a bytes, not "), load_ptr(result, 0))
        return -1
    return 0


def _buffer_object_fill(slots, mutable: int) -> int:
    """bytes(x) or bytearray(x) of an object that has no buffer, as CPython's
    bytes_new_impl and bytearray___init___impl take it: ``__bytes__`` for
    bytes, then ``__index__`` as a count, then the items of any iterable."""
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    leaf = ptr_add(slots, _BUFFER_LEAF * _BUFFER_BYTES)
    item = ptr_add(slots, _BUFFER_ITEM * _BUFFER_BYTES)
    tag: int = _type_of(load_ptr(source, 0))
    if ptr_is_null(py_str_payload(load_ptr(source, 0))) == 0:
        return _buffer_error(3, cstr("string argument without an encoding"))
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        if mutable == 0:
            store_ptr(item, 0, py_obj_getattr(load_ptr(source, 0), cstr("__bytes__")))
            if ptr_is_null(load_ptr(item, 0)) == 0:
                return _buffer_dunder_bytes(slots)
            py_clear_exception()
        store_ptr(item, 0, py_obj_getattr(load_ptr(source, 0), cstr("__index__")))
        if ptr_is_null(load_ptr(item, 0)) == 0:
            _buffer_drop(slots, _BUFFER_ITEM)
            if _buffer_count_fill(slots, mutable) == 0:
                return 0
            # An object that is no count after all may still export a buffer
            # or hold items.
            if _type_error_pending() == 0:
                return -1
        py_clear_exception()
        exported = pcc_capi_exporter_bytes(load_ptr(source, 0))
        if ptr_is_null(exported) == 0:
            if mutable == 0:
                store_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES, exported)
                return _buffer_adopt(slots, _BUFFER_RESULT)
            store_ptr(leaf, 0, exported)
            if _buffer_adopt(slots, _BUFFER_LEAF) != 0:
                return -1
            return _buffer_new_raw(slots, _bytes_data(load_ptr(leaf, 0)), py_bytes_len(load_ptr(leaf, 0)), 1)
        if py_err_occurred() != 0:
            return -1
    elif tag == PY_TYPE_CLASS and py_obj_has_index(load_ptr(source, 0)) != 0:
        return _buffer_count_fill(slots, mutable)
    store_ptr(item, 0, py_obj_iter(load_ptr(source, 0)))
    if ptr_is_null(load_ptr(item, 0)) != 0:
        if py_err_occurred() != 0 and _type_error_pending() == 0:
            return -1
        py_clear_exception()
        if mutable != 0:
            py_raise_type_named_error(cstr("cannot convert '"), load_ptr(source, 0), cstr("' object to bytearray"))
        else:
            py_raise_type_named_error(cstr("cannot convert '"), load_ptr(source, 0), cstr("' object to bytes"))
        return -1
    if mutable == 0 and py_iterable_ask_length(source) != 0:
        return -1
    # The items go into a list, which the sequence path converts.
    store_ptr(leaf, 0, py_list_new(0))
    if _buffer_adopt(slots, _BUFFER_LEAF) != 0:
        return -1
    py_list_extend_items(load_ptr(leaf, 0), load_ptr(item, 0))
    if py_err_occurred() != 0:
        return -1
    _buffer_drop(slots, _BUFFER_ITEM)
    _buffer_drop(slots, _BUFFER_SOURCE)
    if pcc_gc_root_move(source, leaf) != 0:
        return _buffer_error(7, cstr("cannot transfer the item list"))
    return _buffer_sequence_fill(slots, mutable)


def _buffer_fill(slots, mode: int) -> int:
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    if ptr_is_null(load_ptr(source, 0)) != 0:
        return _buffer_new_raw(slots, null(), 0, mode)
    tag: int = _type_of(load_ptr(source, 0))
    if tag == PY_TYPE_BYTES and mode == 0:
        # Exact immutable bytes retain identity with a separate result owner.
        return _buffer_copy(slots, _BUFFER_RESULT, source, 0)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return _buffer_count_fill(slots, mode)
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
        return _buffer_sequence_fill(slots, mode)
    if tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_MEMORYVIEW:
        return _buffer_object_fill(slots, mode)
    return _buffer_payload_fill(slots, mode)


def _buffer_open_owned(slots) -> None:
    memset(slots, 0, _BUFFER_COUNT * _BUFFER_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_buffer_owned_map"), slots)


def _buffer_finish_owned(borrowed, borrowed_count: int, slots, status: int):
    result = ptr_add(slots, _BUFFER_RESULT * _BUFFER_BYTES)
    error = ptr_add(slots, _BUFFER_ERROR * _BUFFER_BYTES)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, borrowed_count * _BUFFER_BYTES)
    if status != 0:
        _buffer_drop(slots, _BUFFER_RESULT)
    index: int = _BUFFER_INDEX
    while index >= 0:
        _buffer_drop(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


def _buffer_convert_owned(obj, mode: int):
    borrowed = stack_alloc(_BUFFER_BYTES)
    store_ptr(borrowed, 0, obj)
    pcc_gc_frame_enter(global_addr("pcc_buffer_borrowed_map"), borrowed)
    slots = stack_alloc(_BUFFER_COUNT * _BUFFER_BYTES)
    _buffer_open_owned(slots)
    status: int = _buffer_copy(slots, _BUFFER_SOURCE, borrowed, 1)
    if status == 0:
        status = _buffer_fill(slots, mode)
    return _buffer_finish_owned(borrowed, 1, slots, status)


@c_abi_export("py_bytes_new")
def py_bytes_new(data, byte_len: int):
    if byte_len < 0:
        byte_len = 0
    if byte_len > 9223372036854775807 - PYBYTESOBJECT_DATA_OFFSET - 1:
        _buffer_error(15, cstr("byte count is too large"))
        return null()
    p = pcc_gc_alloc(PYBYTESOBJECT_DATA_OFFSET + byte_len + 1, PY_TYPE_BYTES, 0)
    if ptr_is_null(p):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("bytes: out of memory")))
        return null()
    store_i64(p, 0, 1)
    store_i32(p, 8, PY_TYPE_BYTES)  # PY_TYPE_BYTES
    store_i64(p, 16, byte_len)
    if not ptr_is_null(data) and byte_len > 0:
        memcpy(ptr_add(p, 24), data, byte_len)
    store_i8(p, 24 + byte_len, 0)
    return p


def _bytearray_new_raw(data, byte_len: int):
    if byte_len < 0:
        byte_len = 0
    overhead: int = PYBYTEARRAYOBJECT_DATA_OFFSET + 1  # Include the trailing NUL.
    if byte_len > 9223372036854775807 - overhead:
        _buffer_error(19, cstr("byte count is too large"))
        return null()
    p = pcc_gc_alloc(byte_len + overhead, PY_TYPE_BYTEARRAY, 0)
    if ptr_is_null(p):
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(19, cstr("bytearray: out of memory")))
        return null()
    store_i64(p, 0, 1)
    store_i32(p, 8, PY_TYPE_BYTEARRAY)  # PY_TYPE_BYTEARRAY
    store_i64(p, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, byte_len)
    store_i64(p, PYBYTEARRAYOBJECT_CAPACITY_OFFSET, byte_len)
    payload = _bytes_data(p)
    if not ptr_is_null(data) and byte_len > 0:
        memcpy(payload, data, byte_len)
    store_i8(payload, byte_len, 0)
    return p


def _bytes_data(obj):
    # Borrow only: exact leaves need no view walk. Mutable writers resolve
    # their receiver and consume this pointer within the same graph lock.
    tag: int = _type_of(obj)
    if tag == PY_TYPE_BYTES:
        return ptr_add(obj, PYBYTESOBJECT_DATA_OFFSET)
    if tag == PY_TYPE_BYTEARRAY:
        block = load_ptr(obj, PYBYTEARRAYOBJECT_BLOCK_OFFSET)
        if not ptr_is_null(block):
            return ptr_add(block, _BUFFER_BYTES)
        return ptr_add(obj, PYBYTEARRAYOBJECT_DATA_OFFSET)
    if tag == PY_TYPE_MEMORYVIEW:
        # NULL with BufferError when the elements are not adjacent.
        return py_memoryview_bytes_data(obj)
    # A bytes subclass instance exports the buffer of the bytes it holds.
    payload = py_bytes_payload(obj)
    if ptr_is_null(payload) == 0:
        return ptr_add(payload, PYBYTESOBJECT_DATA_OFFSET)
    storage = py_bytearray_payload(obj)
    if ptr_is_null(storage) == 0:
        return _bytes_data(storage)
    return null()


@c_abi_export("py_bytes_data_ptr")
def py_bytes_data_ptr(o):
    """Payload pointer of a bytes/bytearray/memoryview, or NULL.

    Exported so other runtime modules do not have to restate the object
    layout offset; `py_hash_runtime`'s SHA-256 entry points need it.
    """
    return _bytes_data(o)


@c_abi_export("py_bytes_hex")
def py_bytes_hex(o):
    # bytes.hex(): lowercase two-hex-digits-per-byte string. The frontend
    # routes only bytes/bytearray here.
    if ptr_is_null(o) != 0:
        return null()
    n: int = load_i64(o, 16)
    if n < 0 or n > 4611686018427387000:
        return null()
    out = py_str_new(null(), n * 2)
    if ptr_is_null(out) != 0:
        return null()
    pcc_hex_digits(ptr_add(out, PYSTROBJECT_DATA_OFFSET), _bytes_data(o), n)
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, n * 2)
    return out


@c_abi_export("py_bytes_upper")
def py_bytes_upper(o):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    out = _bytes_new_same_family(o, null(), n)
    if ptr_is_null(out):
        return null()
    dst = _bytes_data(out)
    if ptr_is_null(dst):
        return null()
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 255
        if c >= 97 and c <= 122:
            c = c - 32
        store_i8(dst, i, c)
        i = i + 1
    store_i8(dst, n, 0)
    return out


# bytes lower/strip helpers.
def _is_ascii_space(c: int) -> int:
    if c == 32 or c == 9 or c == 10:
        return 1
    if c == 13 or c == 11 or c == 12:
        return 1
    return 0


@c_abi_export("py_bytes_lower")
def py_bytes_lower(o):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    out = _bytes_new_same_family(o, null(), n)
    if ptr_is_null(out):
        return null()
    dst = _bytes_data(out)
    if ptr_is_null(dst):
        return null()
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 255
        if c >= 65 and c <= 90:  # A-Z -> a-z
            c = c + 32
        store_i8(dst, i, c)
        i = i + 1
    store_i8(dst, n, 0)
    return out


@c_abi_export("py_bytes_strip")
def py_bytes_strip(o):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    lo: int = 0
    hi: int = n
    while lo < hi and _is_ascii_space(load_i8(data, lo) & 255) != 0:
        lo = lo + 1
    while hi > lo and _is_ascii_space(load_i8(data, hi - 1) & 255) != 0:
        hi = hi - 1
    return _bytes_new_same_family(o, ptr_add(data, lo), hi - lo)


def _byte_in_set(set_data, set_len: int, c: int) -> int:
    i: int = 0
    while i < set_len:
        if (load_i8(set_data, i) & 255) == c:
            return 1
        i = i + 1
    return 0


@c_abi_export("py_bytes_strip_chars")
def py_bytes_strip_chars(o, chars):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    cdata = _bytes_data(chars)
    if ptr_is_null(cdata):
        return null()
    n: int = py_bytes_len(o)
    cn: int = py_bytes_len(chars)
    lo: int = 0
    hi: int = n
    while lo < hi and _byte_in_set(cdata, cn, load_i8(data, lo) & 255) != 0:
        lo = lo + 1
    while hi > lo and _byte_in_set(cdata, cn, load_i8(data, hi - 1) & 255) != 0:
        hi = hi - 1
    return _bytes_new_same_family(o, ptr_add(data, lo), hi - lo)


@c_abi_export("py_bytes_lstrip_chars")
def py_bytes_lstrip_chars(o, chars):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    cdata = _bytes_data(chars)
    if ptr_is_null(cdata):
        return null()
    n: int = py_bytes_len(o)
    cn: int = py_bytes_len(chars)
    lo: int = 0
    while lo < n and _byte_in_set(cdata, cn, load_i8(data, lo) & 255) != 0:
        lo = lo + 1
    return _bytes_new_same_family(o, ptr_add(data, lo), n - lo)


@c_abi_export("py_bytes_rstrip_chars")
def py_bytes_rstrip_chars(o, chars):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    cdata = _bytes_data(chars)
    if ptr_is_null(cdata):
        return null()
    n: int = py_bytes_len(o)
    cn: int = py_bytes_len(chars)
    hi: int = n
    while hi > 0 and _byte_in_set(cdata, cn, load_i8(data, hi - 1) & 255) != 0:
        hi = hi - 1
    return _bytes_new_same_family(o, data, hi)


def _bytes_fill_byte(fill) -> int:
    # `ljust`/`rjust` pad with a single byte; the default is ASCII space.
    if ptr_is_null(fill):
        return 32
    data = _bytes_data(fill)
    if ptr_is_null(data):
        return 32
    if py_bytes_len(fill) != 1:
        return -1
    return load_i8(data, 0) & 255


@c_abi_export("py_bytes_ljust")
def py_bytes_ljust(o, width: int, fill):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    target: int = width
    pad: int = _bytes_fill_byte(fill)
    if pad < 0:
        py_raise_owned(py_exc_new(3, cstr("ljust fill must be a single byte")))
        return null()
    if target <= n:
        return _bytes_new_same_family(o, data, n)
    out = _bytes_new_same_family(o, null(), target)
    if ptr_is_null(out):
        return null()
    dst = _bytes_data(out)
    if ptr_is_null(dst):
        return null()
    i: int = 0
    while i < n:
        store_i8(dst, i, load_i8(data, i))
        i = i + 1
    while i < target:
        store_i8(dst, i, pad)
        i = i + 1
    store_i8(dst, target, 0)
    return out


@c_abi_export("py_bytes_rjust")
def py_bytes_rjust(o, width: int, fill):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    target: int = width
    pad: int = _bytes_fill_byte(fill)
    if pad < 0:
        py_raise_owned(py_exc_new(3, cstr("rjust fill must be a single byte")))
        return null()
    if target <= n:
        return _bytes_new_same_family(o, data, n)
    out = _bytes_new_same_family(o, null(), target)
    if ptr_is_null(out):
        return null()
    dst = _bytes_data(out)
    if ptr_is_null(dst):
        return null()
    lead: int = target - n
    i: int = 0
    while i < lead:
        store_i8(dst, i, pad)
        i = i + 1
    j: int = 0
    while j < n:
        store_i8(dst, lead + j, load_i8(data, j))
        j = j + 1
    store_i8(dst, target, 0)
    return out


@c_abi_export("py_bytes_lstrip")
def py_bytes_lstrip(o):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    lo: int = 0
    while lo < n and _is_ascii_space(load_i8(data, lo) & 255) != 0:
        lo = lo + 1
    return _bytes_new_same_family(o, ptr_add(data, lo), n - lo)


@c_abi_export("py_bytes_rstrip")
def py_bytes_rstrip(o):
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(o)
    hi: int = n
    while hi > 0 and _is_ascii_space(load_i8(data, hi - 1) & 255) != 0:
        hi = hi - 1
    return _bytes_new_same_family(o, data, hi)


def _byte_from_obj(obj) -> int:
    if ptr_is_null(obj):
        return -1
    if is_tagged_int(obj):
        return untag_int(obj)
    tag: int = _type_of(obj)
    if tag == PY_TYPE_BOOL:
        if ptr_eq(obj, global_load_ptr("py_True")) != 0:
            return 1
        if ptr_eq(obj, global_load_ptr("py_False")) != 0:
            return 0
        return -1
    if tag == PY_TYPE_INT:
        return py_int_value_i64(obj)
    return -1


def _bytes_from_int_sequence(seq, as_bytearray: int):
    mode: int = 0
    if as_bytearray != 0:
        mode = 1
    return _buffer_convert_owned(seq, mode)


def _bytes_is_none_or_null(obj) -> int:
    if ptr_is_null(obj):
        return 1
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return 1
    return 0


def _bytes_slice_count(lo: int, hi: int, step: int) -> int:
    if step > 0:
        return 0 if hi <= lo else (hi - lo - 1) // step + 1
    return 0 if lo <= hi else (lo - hi - 1) // -step + 1


def _bytes_slice_lo(obj, length: int, step: int) -> int:
    if _bytes_is_none_or_null(obj) != 0:
        if step > 0:
            return 0
        return length - 1
    return py_method_bound_i64(obj, 0)


def _bytes_slice_hi(obj, length: int, step: int) -> int:
    if _bytes_is_none_or_null(obj) != 0:
        if step > 0:
            return length
        return -1
    return py_method_bound_i64(obj, 0)


def _bytes_normalize_lo(lo: int, length: int, step: int) -> int:
    result: int = lo
    if step > 0:
        if result < 0:
            result = result + length
            if result < 0:
                result = 0
        if result > length:
            result = length
    else:
        if result < 0:
            result = result + length
            if result < 0:
                result = -1
        if result >= length:
            result = length - 1
    return result


def _bytes_normalize_hi(hi_obj, hi: int, length: int, step: int) -> int:
    result: int = hi
    if step > 0:
        if result < 0:
            result = result + length
            if result < 0:
                result = 0
        if result > length:
            result = length
    else:
        if result < 0:
            if _bytes_is_none_or_null(hi_obj) != 0:
                result = -1
            else:
                result = result + length
                if result < 0:
                    result = -1
        if result >= length:
            result = length - 1
    return result


def _bytes_new_same_family(src, data, byte_len: int):
    if _type_of(src) == PY_TYPE_BYTEARRAY:
        return _bytearray_new_raw(data, byte_len)
    return py_bytes_new(data, byte_len)


@c_abi_export("py_bytes_family_new")
def py_bytes_family_new(src, data, byte_len: int):
    """A new bytearray when ``src`` is one, else bytes; ``data`` NULL zero-fills."""
    return _bytes_new_same_family(src, data, byte_len)


def _bytearray_length_exact(o) -> int:
    # The caller supplies a live, exact bytearray and any required exclusion.
    # Only a scalar leaves this accessor, never a payload address.
    return load_i64(o, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET)


def _bytearray_lock(o) -> None:
    """Lock bytearray length, active storage and exports for a transaction.

    In container mode (GC0 without the provenance probe) every transaction that
    writes the payload in place or reads a (length, bytes) pair holds ``o``'s
    container lock, item reads and writes alone; a graph-lock holder takes it
    through py_bytearray_payload_lock. Otherwise this is the graph lock. The
    holder takes no other lock, runs no user code and allocates nothing.
    """
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(o)
        return
    pcc_py_gc_minor_graph_lock()


def _bytearray_unlock(o) -> None:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_unlock(o)
        return
    pcc_py_gc_minor_graph_unlock()


@c_abi_export("py_bytearray_view_export")
def py_bytearray_view_export(base, delta: int) -> None:
    """Count one more (1) or one fewer (-1) view of a bytearray. While any is
    counted, its length and storage do not change."""
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, base)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    _bytearray_lock(base)
    current = load_ptr(slot, 0)
    count: int = load_i64(current, PYBYTEARRAYOBJECT_EXPORTS_OFFSET)
    store_i64(current, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, count + delta)
    _bytearray_unlock(current)
    pcc_gc_frame_leave_local(slot)


@c_abi_export("py_bytearray_payload_lock")
def py_bytearray_payload_lock(o) -> None:
    """For a graph-lock holder about to read a bytes-like leaf's payload: in
    container mode also lock an exact bytearray (_bytearray_lock). Bytes
    never change, and without container mode the graph lock is the lock."""
    if (load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0
            and _type_of(o) == PY_TYPE_BYTEARRAY):
        pcc_container_lock(o)


@c_abi_export("py_bytearray_payload_unlock")
def py_bytearray_payload_unlock(o) -> None:
    if (load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0
            and _type_of(o) == PY_TYPE_BYTEARRAY):
        pcc_container_unlock(o)


@c_abi_export("py_bytes_len")
def py_bytes_len(o) -> int:
    tag: int = _type_of(o)
    if tag == PY_TYPE_BYTES:
        return load_i64(o, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    if tag == PY_TYPE_BYTEARRAY:
        return _bytearray_length_exact(o)
    if tag == PY_TYPE_MEMORYVIEW:
        return py_memoryview_bytes_len(o)
    payload = py_bytes_payload(o)
    if ptr_is_null(payload) == 0:
        return load_i64(payload, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    storage = py_bytearray_payload(o)
    if ptr_is_null(storage) == 0:
        return _bytearray_length_exact(storage)
    return 0


@c_abi_export("py_guarded_loop_counter_add")
def py_guarded_loop_counter_add(counter: int, delta: int) -> int:
    if counter < 0 or counter >= 6:
        return -1
    slot = ptr_add(global_addr("pcc_guarded_loop_counters"), counter * 8)
    return atomic_rmw_i64("add", slot, 0, delta, "relaxed") + delta


@c_abi_export("py_guarded_loop_counter_get")
def py_guarded_loop_counter_get(counter: int) -> int:
    if counter < 0 or counter >= 6:
        return -1
    slot = ptr_add(global_addr("pcc_guarded_loop_counters"), counter * 8)
    return atomic_load_i64(slot, 0, "relaxed")


def _raise_int_bytes(kind: int, message) -> None:
    py_raise_owned(py_exc_new(kind, message))


@c_abi_export("py_i64_buffer_new")
def py_i64_buffer_new(element_count: int):
    if element_count < 1 or element_count > 1048576:
        _raise_int_bytes(
            2,
            cstr("pcc.i64_buffer length must be between 1 and 1048576"),
        )
        return null()
    byte_len: int = element_count * 8
    out = py_bytes_new(null(), byte_len)
    if ptr_is_null(out):
        _raise_int_bytes(19, cstr("unable to allocate pcc.i64_buffer"))
        return null()
    data = _bytes_data(out)
    i: int = 0
    while i < byte_len:
        store_i8(data, i, 0)
        i = i + 1
    return out


@c_abi_export("py_i64_buffer_set_item")
def py_i64_buffer_set_item(buffer, index: int, value) -> int:
    if _type_of(buffer) != PY_TYPE_BYTES:
        _raise_int_bytes(3, cstr("signed-i64 buffer must be exact bytes"))
        return -1
    byte_len: int = py_bytes_len(buffer)
    if (byte_len & 7) != 0:
        _raise_int_bytes(
            2,
            cstr("signed-i64 buffer byte length must be divisible by 8"),
        )
        return -1
    count: int = byte_len // 8
    if index < 0 or index >= count:
        _raise_int_bytes(
            5,
            cstr("pcc.i64_buffer assignment index out of range"),
        )
        return -1
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    integer: int = py_int_to_i64(value, overflow)
    if load_i32(overflow, 0) != 0:
        _raise_int_bytes(
            15,
            cstr("pcc.i64_buffer element does not fit signed i64"),
        )
        return -1
    data = _bytes_data(buffer)
    shift: int = 0
    while shift < 8:
        store_i8(data, index * 8 + shift, (integer >> (shift * 8)) & 255)
        shift = shift + 1
    return 0


@c_abi_export("py_i64_buffer_get_item")
def py_i64_buffer_get_item(buffer, index: int):
    tag: int = _type_of(buffer)
    if tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_MEMORYVIEW:
        _raise_int_bytes(3, cstr("signed-i64 buffer must be bytes-like"))
        return null()
    byte_len: int = py_bytes_len(buffer)
    if (byte_len & 7) != 0:
        _raise_int_bytes(
            2,
            cstr("signed-i64 buffer byte length must be divisible by 8"),
        )
        return null()
    count: int = byte_len // 8
    if index < 0 or index >= count:
        _raise_int_bytes(5, cstr("pcc.i64_buffer index out of range"))
        return null()
    data = _bytes_data(buffer)
    value: int = load_i8(data, index * 8 + 7) & 255
    if value >= 128:
        value = value - 256
    part: int = 6
    while part >= 0:
        value = value * 256 + (load_i8(data, index * 8 + part) & 255)
        part = part - 1
    return py_int_from_i64(value)


@c_abi_export("py_i64_buffer_data")
def py_i64_buffer_data(buffer):
    if _type_of(buffer) != PY_TYPE_BYTES or (py_bytes_len(buffer) & 7) != 0:
        return null()
    return _bytes_data(buffer)


@c_abi_export("py_i64_buffer_layout_version")
def py_i64_buffer_layout_version(buffer) -> int:
    if ptr_is_null(py_i64_buffer_data(buffer)):
        return 0
    return 1


@c_abi_export("py_i64_buffer_version")
def py_i64_buffer_version(buffer) -> int:
    if ptr_is_null(py_i64_buffer_data(buffer)):
        return 0
    return 1


@c_abi_export("py_i64_buffer_dot_scalar")
def py_i64_buffer_dot_scalar(left, right, expected_count: int):
    left_tag: int = _type_of(left)
    right_tag: int = _type_of(right)
    if (
        (left_tag != PY_TYPE_BYTES and left_tag != PY_TYPE_BYTEARRAY and left_tag != PY_TYPE_MEMORYVIEW)
        or (right_tag != PY_TYPE_BYTES and right_tag != PY_TYPE_BYTEARRAY and right_tag != PY_TYPE_MEMORYVIEW)
    ):
        _raise_int_bytes(3, cstr("signed-i64 buffer must be bytes-like"))
        return null()
    left_bytes: int = py_bytes_len(left)
    right_bytes: int = py_bytes_len(right)
    if (left_bytes & 7) != 0 or (right_bytes & 7) != 0:
        _raise_int_bytes(
            2,
            cstr("signed-i64 buffer byte length must be divisible by 8"),
        )
        return null()
    if left_bytes // 8 != expected_count or right_bytes // 8 != expected_count:
        _raise_int_bytes(
            2,
            cstr("guarded_i64_dot buffers must match the declared length"),
        )
        return null()
    accumulator = py_int_from_i64(0)
    if ptr_is_null(accumulator):
        return null()
    index: int = 0
    while index < expected_count:
        left_value = py_i64_buffer_get_item(left, index)
        if ptr_is_null(left_value):
            py_decref(accumulator)
            return null()
        right_value = py_i64_buffer_get_item(right, index)
        if ptr_is_null(right_value):
            py_decref(left_value)
            py_decref(accumulator)
            return null()
        product = py_int_mul(left_value, right_value)
        py_decref(left_value)
        py_decref(right_value)
        if ptr_is_null(product):
            py_decref(accumulator)
            return null()
        updated = py_int_add(accumulator, product)
        py_decref(product)
        py_decref(accumulator)
        if ptr_is_null(updated):
            return null()
        accumulator = updated
        index = index + 1
    return accumulator


@c_abi_export("py_bytes_find_from")
def py_bytes_find_from(src, needle, start) -> int:
    begin: int = py_int_value_i64(start)
    return _bytes_find_from_offset(src, needle, begin)


@c_abi_export("py_bytes_find")
def py_bytes_find(src, needle) -> int:
    return _bytes_find_from_offset(src, needle, 0)


def _bytes_find_from_offset(src, needle, begin: int) -> int:
    return py_bytes_find_range(src, needle, begin, py_bytes_len(src))


@c_abi_export("py_bytes_find_range")
def py_bytes_find_range(src, needle, begin: int, end: int) -> int:
    # Search the borrowed payload directly. Copying a suffix per search makes
    # repeated searches quadratic in copied bytes and requires a separate owner.
    needle_data = _bytes_data(needle)
    byte: int = -1
    tag: int = _type_of(needle)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        byte = py_slice_index_i64(needle, 0)
        if byte < 0 or byte > 255:
            py_raise_owned(py_exc_new(2, cstr("byte must be in range(0, 256)")))
            return -1
    elif ptr_is_null(needle_data):
        # A released view, or one whose elements are not adjacent, has set
        # its own error.
        if py_err_occurred() == 0:
            py_raise_type_named_error(
                cstr("argument should be integer or bytes-like object, not '"), needle, cstr("'"))
        return -1
    data = _bytes_data(src)
    if ptr_is_null(data):
        return -1
    n: int = py_bytes_len(src)
    if begin < 0:
        begin = n + begin
        if begin < 0:
            begin = 0
    if end < 0:
        end = n + end
        if end < 0:
            end = 0
    if end > n:
        end = n
    if begin > n or begin > end:
        return -1

    at: int = -1
    if byte >= 0:
        found = _memchr(ptr_add(data, begin), byte, end - begin)
        if ptr_is_null(found) == 0:
            at = ptr_diff(found, data) - begin
    else:
        at = pcc_byte_find(ptr_add(data, begin), end - begin, needle_data, py_bytes_len(needle))
    return -1 if at < 0 else begin + at


@c_abi_export("py_bytes_rfind")
def py_bytes_rfind(src, needle) -> int:
    # Highest match index, scanning backward.
    data = _bytes_data(src)
    if ptr_is_null(data):
        return -1
    n: int = py_bytes_len(src)

    byte: int = _byte_from_obj(needle)
    if byte >= 0:
        if byte > 255:
            return -1
        single = stack_alloc(8)
        store_i8(single, 0, byte)
        return pcc_byte_rfind(data, n, single, 1)

    needle_data = _bytes_data(needle)
    if ptr_is_null(needle_data):
        return -1
    return pcc_byte_rfind(data, n, needle_data, py_bytes_len(needle))


@c_abi_export("py_bytes_count")
def py_bytes_count(src, needle) -> int:
    # Number of non-overlapping
    # occurrences of the sub-bytes (or single byte value). Empty sub-bytes
    # counts len+1 positions; a match advances past the whole needle. Returns
    # 0 on a bad receiver / out-of-range byte, matching find/rfind's
    # non-raising style so the frontend needs no py_err_occurred() check.
    data = _bytes_data(src)
    if ptr_is_null(data):
        return 0
    n: int = py_bytes_len(src)

    byte: int = _byte_from_obj(needle)
    if byte >= 0:
        if byte > 255:
            return 0
        return pcc_byte_count(data, n, byte)

    needle_data = _bytes_data(needle)
    if ptr_is_null(needle_data):
        return 0
    needle_n: int = py_bytes_len(needle)
    if needle_n == 0:
        return n + 1
    return pcc_byte_occurrences(data, n, needle_data, needle_n)


@c_abi_export("py_bytes_split")
def py_bytes_split(src, sep):
    return _bytes_split_at(src, sep, -1)


def _bytes_split_at(src, sep, limit: int):
    """Pieces of the source's type between the first ``limit`` separators, or
    between all of them when it is negative."""
    data = _bytes_data(src)
    if ptr_is_null(data):
        return null()
    sep_data = _bytes_data(sep)
    if ptr_is_null(sep_data):
        return null()
    sep_n: int = py_bytes_len(sep)
    if sep_n == 0:
        py_raise_owned(py_exc_new(2, cstr("empty separator")))  # PY_EXC_VALUEERROR
        return null()
    out = py_list_new(4)
    if ptr_is_null(out):
        return null()
    if limit < 0:
        limit = 9223372036854775807
    if _bytes_split_sep(out, src, data, py_bytes_len(src), sep_data, sep_n, limit) != 0:
        py_decref(out)
        return null()
    return out


@c_abi_export("py_bytes_split_max")
def py_bytes_split_max(src, sep, maxsplit):
    # `bytes.split(sep, maxsplit)`: stop after `maxsplit` cuts and keep the
    # rest as the final piece.  A negative `maxsplit` means unbounded, as in
    # CPython.  pcc1 needs it for `raw.split(b"\0", 1)[0]` in macho_spec.
    return _bytes_split_at(src, sep, py_int_value_i64(maxsplit))


def _bytes_is_space(byte: int) -> int:
    # bytes.split()'s whitespace: ASCII space, \t, \n, \v, \f and \r.
    if byte == 32 or (byte >= 9 and byte <= 13):
        return 1
    return 0


def _bytes_split_piece(out, src, data, start: int, end: int, reuse: int) -> int:
    if reuse and start == 0 and _type_of(src) == PY_TYPE_BYTES and end == py_bytes_len(src):
        py_incref(src)
        pcc_list_append_new(out, src)
        return 0
    part = _bytes_new_same_family(src, ptr_add(data, start), end - start)
    if ptr_is_null(part):
        return -1
    pcc_list_append_new(out, part)
    return 0


def _bytes_find_at(data, n: int, start: int, sep_data, sep_n: int) -> int:
    # The first occurrence at or after ``start``, or -1.
    found: int = pcc_byte_find(ptr_add(data, start), n - start, sep_data, sep_n)
    return -1 if found < 0 else start + found


def _bytes_rfind_before(data, end: int, sep_data, sep_n: int) -> int:
    # The last occurrence that ends at or before ``end``, or -1.
    return pcc_byte_rfind(data, end, sep_data, sep_n)


def _bytes_split_whitespace(out, src, data, n: int, count: int) -> int:
    # CPython's stringlib split_whitespace.
    i: int = 0
    done: int = 0
    while count > 0 and done == 0:
        count = count - 1
        while i < n and _bytes_is_space(load_i8(data, i)) != 0:
            i = i + 1
        if i == n:
            done = 1
        else:
            start: int = i
            i = i + 1
            while i < n and _bytes_is_space(load_i8(data, i)) == 0:
                i = i + 1
            if _bytes_split_piece(out, src, data, start, i, 1) != 0:
                return -1
    if i < n:
        # Only when the count ran out: the rest, without its leading space.
        while i < n and _bytes_is_space(load_i8(data, i)) != 0:
            i = i + 1
        if i != n and _bytes_split_piece(out, src, data, i, n, 0) != 0:
            return -1
    return 0


def _bytes_rsplit_whitespace(out, src, data, n: int, count: int) -> int:
    # CPython's stringlib rsplit_whitespace; pieces come out last first.
    i: int = n - 1
    done: int = 0
    while count > 0 and done == 0:
        count = count - 1
        while i >= 0 and _bytes_is_space(load_i8(data, i)) != 0:
            i = i - 1
        if i < 0:
            done = 1
        else:
            end: int = i
            i = i - 1
            while i >= 0 and _bytes_is_space(load_i8(data, i)) == 0:
                i = i - 1
            if _bytes_split_piece(out, src, data, i + 1, end + 1, 1) != 0:
                return -1
    if i >= 0:
        while i >= 0 and _bytes_is_space(load_i8(data, i)) != 0:
            i = i - 1
        if i >= 0 and _bytes_split_piece(out, src, data, 0, i + 1, 0) != 0:
            return -1
    return 0


def _bytes_split_sep(out, src, data, n: int, sep_data, sep_n: int, count: int) -> int:
    # CPython's stringlib split.
    i: int = 0
    done: int = 0
    while count > 0 and done == 0:
        count = count - 1
        found: int = _bytes_find_at(data, n, i, sep_data, sep_n)
        if found < 0:
            done = 1
        else:
            if _bytes_split_piece(out, src, data, i, found, 1) != 0:
                return -1
            i = found + sep_n
    return _bytes_split_piece(out, src, data, i, n, 1)


def _bytes_rsplit_sep(out, src, data, n: int, sep_data, sep_n: int, count: int) -> int:
    # CPython's stringlib rsplit; pieces come out last first.
    i: int = n
    done: int = 0
    while count > 0 and done == 0:
        count = count - 1
        found: int = _bytes_rfind_before(data, i, sep_data, sep_n)
        if found < 0:
            done = 1
        else:
            if _bytes_split_piece(out, src, data, found + sep_n, i, 1) != 0:
                return -1
            i = found
    return _bytes_split_piece(out, src, data, 0, i, 1)


def _bytes_like_required(o) -> None:
    # CPython: "a bytes-like object is required, not 'str'".
    message = stack_alloc(256)
    prefix = cstr("a bytes-like object is required, not '")
    size: int = strlen(prefix)
    memcpy(message, prefix, size)
    name = py_obj_type_name(o)
    text = py_str_utf8(name)
    length: int = strlen(text)
    if length > 200:
        length = 200
    memcpy(ptr_add(message, size), text, length)
    size = size + length
    store_i8(message, size, 39)
    store_i8(message, size + 1, 0)
    py_decref(name)
    py_raise_owned(py_exc_new(3, message))


@c_abi_export("py_bytes_split_full")
def py_bytes_split_full(src, sep, maxsplit, from_right: int):
    """bytes/bytearray ``split(sep=None, maxsplit=-1)`` and ``rsplit``.

    ``sep`` NULL or None splits on runs of ASCII whitespace; the unsplit
    remainder left by ``maxsplit`` loses only its leading (rsplit: trailing)
    whitespace. ``maxsplit`` NULL or negative is unlimited. Pieces have the
    receiver's type. Callers keep ``src`` and ``sep`` leased: allocating a
    piece may reach a safepoint while their payloads are read.
    """
    count: int = 9223372036854775807
    if ptr_is_null(maxsplit) == 0:
        limit: int = py_obj_index_i64(maxsplit)
        if py_err_occurred() != 0:
            return null()
        if limit >= 0:
            count = limit
    # __index__ can resize the receiver or its separator.
    data = _bytes_data(src)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(src)
    whitespace: int = 1
    sep_data = data
    sep_n: int = 0
    if ptr_is_null(sep) == 0 and ptr_eq(sep, global_load_ptr("py_None")) == 0:
        whitespace = 0
        sep_data = _bytes_data(sep)
        if ptr_is_null(sep_data):
            _bytes_like_required(sep)
            return null()
        sep_n = py_bytes_len(sep)
        if sep_n == 0:
            py_raise_owned(py_exc_new(2, cstr("empty separator")))  # PY_EXC_VALUEERROR
            return null()
    out = py_list_new(0)
    if ptr_is_null(out):
        return null()
    status: int = 0
    if whitespace != 0 and from_right == 0:
        status = _bytes_split_whitespace(out, src, data, n, count)
    elif whitespace != 0:
        status = _bytes_rsplit_whitespace(out, src, data, n, count)
    elif from_right == 0:
        status = _bytes_split_sep(out, src, data, n, sep_data, sep_n, count)
    else:
        status = _bytes_rsplit_sep(out, src, data, n, sep_data, sep_n, count)
    if status != 0:
        py_decref(out)
        return null()
    if from_right != 0:
        py_list_reverse(out)
    return out


@c_abi_export("py_bytes_partition")
def py_bytes_partition(src, sep):
    # (before, sep, after) on the
    # first occurrence, else (copy-of-whole, b'', b''). set_item increfs -> decref.
    data = _bytes_data(src)
    if ptr_is_null(data):
        return null()
    n: int = py_bytes_len(src)
    sep_data = _bytes_data(sep)
    if ptr_is_null(sep_data):
        return null()
    sep_n: int = py_bytes_len(sep)
    found: int = -1
    if sep_n > 0:
        i: int = 0
        while i + sep_n <= n:
            match: int = 0
            if load_i8(data, i) == load_i8(sep_data, 0):
                match = 1
                j: int = 0
                while j < sep_n:
                    if load_i8(data, i + j) != load_i8(sep_data, j):
                        match = 0
                        break
                    j = j + 1
            if match != 0:
                found = i
                break
            i = i + 1
    t = py_tuple_new(3)
    if ptr_is_null(t):
        return null()
    if found < 0:
        whole = _bytes_new_same_family(src, data, n)
        e1 = _bytes_new_same_family(src, null(), 0)
        e2 = _bytes_new_same_family(src, null(), 0)
        py_tuple_set_item(t, 0, whole)
        py_decref(whole)
        py_tuple_set_item(t, 1, e1)
        py_decref(e1)
        py_tuple_set_item(t, 2, e2)
        py_decref(e2)
    else:
        before = _bytes_new_same_family(src, data, found)
        mid = _bytes_new_same_family(src, ptr_add(data, found), sep_n)
        after = _bytes_new_same_family(
            src, ptr_add(data, found + sep_n), n - found - sep_n
        )
        py_tuple_set_item(t, 0, before)
        py_decref(before)
        py_tuple_set_item(t, 1, mid)
        py_decref(mid)
        py_tuple_set_item(t, 2, after)
        py_decref(after)
    return t


def _bytes_from_integer_count(o, mutable: int):
    mode: int = 0
    if mutable != 0:
        mode = 1
    return _buffer_convert_owned(o, mode)


@c_abi_export("py_bytearray_from_obj")
def py_bytearray_from_obj(o):
    return _buffer_convert_owned(o, 1)


@c_abi_export("py_bytes_from_obj")
def py_bytes_from_obj(o):
    return _buffer_convert_owned(o, 0)


def _view_has_no_buffer(value) -> int:
    """1, with no exception set, for a memoryview that refuses a plain
    buffer request: released, or with elements that are not adjacent."""
    if _type_of(value) != PY_TYPE_MEMORYVIEW or ptr_is_null(py_memoryview_bytes_data(value)) == 0:
        return 0
    py_clear_exception()
    return 1


def _bytearray_from_iterable(iterable):
    """The bytearray of an iterable's items for bytearray.extend, or NULL
    with CPython's "can't extend bytearray with int"."""
    iterator = py_obj_iter(iterable)
    if ptr_is_null(iterator) != 0:
        if py_err_occurred() != 0 and _type_error_pending() == 0:
            return null()
        py_clear_exception()
        return py_raise_type_named_error(cstr("can't extend bytearray with "), iterable, cstr(""))
    result = py_bytearray_from_obj(iterator)
    py_decref(iterator)
    return result


@c_abi_export("py_bytearray_extend")
def py_bytearray_extend(o, iterable):
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("bytearray.extend target must be bytearray")))
        return null()
    if ptr_is_null(iterable) != 0:
        py_raise_owned(py_exc_new(3, cstr("bytearray.extend argument must be iterable")))
        return null()

    # Root the receiver before iterating. A callback can mutate it, so
    # sample its length and live storage only after RHS conversion.
    borrowed = stack_alloc(2 * _BUFFER_BYTES)
    store_ptr(borrowed, 0, o)
    store_ptr(borrowed, _BUFFER_BYTES, iterable)
    pcc_gc_frame_enter(global_addr("pcc_bytearray_append_borrowed_map"), borrowed)
    slots = stack_alloc(_BUFFER_COUNT * _BUFFER_BYTES)
    _buffer_open_owned(slots)
    status: int = _buffer_copy(slots, _BUFFER_SOURCE, ptr_add(borrowed, _BUFFER_BYTES), 1)
    source = ptr_add(slots, _BUFFER_LEAF * _BUFFER_BYTES)
    if status == 0:
        arg = load_ptr(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
        tag: int = _type_of(arg)
        if tag == PY_TYPE_STR:
            status = _buffer_error(3, cstr("expected iterable of integers; got: 'str'"))
        elif _view_has_no_buffer(arg) != 0:
            py_raise_type_named_error(cstr("can't set bytearray slice from "), arg, cstr(""))
            status = -1
        elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
            status = _buffer_unwrap_leaf(slots)
        else:
            if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
                store_ptr(source, 0, _bytes_from_int_sequence(arg, 1))
            else:
                store_ptr(source, 0, _bytearray_from_iterable(arg))
            status = _buffer_adopt(slots, _BUFFER_LEAF)
    if status == 0:
        status = _bytearray_contiguous_commit(
            borrowed, source, 9223372036854775807, 9223372036854775807)
    if status == 0:
        store_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES, _bytearray_mutation_result())
        status = _buffer_adopt(slots, _BUFFER_RESULT)
    return _buffer_finish_owned(borrowed, 2, slots, status)


# A positive commit result requests a new capacity. A negative result
# reports either a failed check or ownership transfer of the reservation.
_BYTEARRAY_ADOPTED = -1
_BYTEARRAY_EXPORTED = -4
_BYTEARRAY_OVERFLOW = -3
_BYTEARRAY_MAX_CAPACITY = 9223372036854775798  # link word and trailing NUL


def _bytearray_replace_locked(target, leaf, raw_lo: int, raw_hi: int,
                              byte: int, block, reserved: int) -> int:
    length: int = _bytearray_length_exact(target)
    start: int = _bytes_normalize_lo(raw_lo, length, 1)
    stop: int = _bytes_normalize_lo(raw_hi, length, 1)
    if stop < start:
        stop = start
    span: int = stop - start
    count: int = 1
    if byte < 0:
        count = load_i64(leaf, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    if count != span and load_i64(target, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
        return _BYTEARRAY_EXPORTED
    if count < 0 or length - span > _BYTEARRAY_MAX_CAPACITY - count:
        return _BYTEARRAY_OVERFLOW
    total: int = length - span + count
    capacity: int = load_i64(target, PYBYTEARRAYOBJECT_CAPACITY_OFFSET)
    if total > length and total > capacity and reserved < total:
        # Geometric growth bounds the entire chain of borrowed blocks by
        # twice the final capacity. No allocator or callback under a lock.
        return _buffer_capacity(capacity, 16 if total < 16 else total, 0, _BYTEARRAY_MAX_CAPACITY)

    data = _bytes_data(target)
    result: int = 0
    if total > length and total > capacity:
        destination = ptr_add(block, _BUFFER_BYTES)
        if length > 0:
            memcpy(destination, data, length)
        store_ptr(block, 0, load_ptr(target, PYBYTEARRAYOBJECT_BLOCK_OFFSET))
        data = destination
        result = _BYTEARRAY_ADOPTED
    if count != span and stop < length:
        memmove(ptr_add(data, start + count), ptr_add(data, stop), length - stop)
    if byte >= 0:
        store_i8(data, start, byte)
    elif count > 0:
        # If leaf is target, count == length. The tail starts at or past
        # the original prefix after the shift. Copy that prefix with memmove
        # before publishing a new block or length.
        if ptr_eq(target, leaf) != 0:
            if start != 0:
                memmove(ptr_add(data, start), data, count)
        else:
            memcpy(ptr_add(data, start), _bytes_data(leaf), count)
    store_i8(data, total, 0)
    if result == _BYTEARRAY_ADOPTED:
        store_ptr(target, PYBYTEARRAYOBJECT_BLOCK_OFFSET, block)
        store_i64(target, PYBYTEARRAYOBJECT_CAPACITY_OFFSET, reserved)
    store_i64(target, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, total)
    return result


def _bytearray_replace(receiver, source, raw_lo: int, raw_hi: int, byte: int) -> int:
    # Both arguments are registered slots. The single-byte case aliases
    # them. In container mode neither lock acquisition can park.
    block = null()
    reserved: int = 0
    status: int = 1
    while status > 0:
        if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
            target = load_ptr(receiver, 0)
            leaf = load_ptr(source, 0)
            pcc_container_lock_pair(target, leaf)
            status = _bytearray_replace_locked(target, leaf, raw_lo, raw_hi, byte, block, reserved)
            pcc_container_unlock_pair(target, leaf)
        else:
            pcc_py_gc_minor_graph_lock()
            target = pcc_gc_resolve_borrowed_root_slot_unlocked(receiver, 0)
            leaf = target
            if byte < 0:
                leaf = load_ptr(source, 0)
            status = _bytearray_replace_locked(target, leaf, raw_lo, raw_hi, byte, block, reserved)
            pcc_py_gc_minor_graph_unlock()
        if status != _BYTEARRAY_ADOPTED and ptr_is_null(block) == 0:
            py_mem_free(block)
        if status > 0:
            reserved = status
            block = py_mem_alloc(_BUFFER_BYTES + reserved + 1)
            if ptr_is_null(block) != 0:
                return _buffer_error(19, cstr("bytearray: out of memory"))
    if status == _BYTEARRAY_EXPORTED:
        return _bytearray_export_error()
    if status == _BYTEARRAY_OVERFLOW:
        return _buffer_error(15, cstr("bytearray too large"))
    return 0


def _bytearray_export_error() -> int:
    return _buffer_error(62, cstr("Existing exports of data: object cannot be re-sized"))


def _bytearray_mutation_result():
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


def _bytearray_insert_byte(o, at: int, byte: int):
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    status: int = _bytearray_replace(slot, slot, at, at, byte)
    pcc_gc_frame_leave_local(slot)
    if status != 0:
        return null()
    return _bytearray_mutation_result()


@c_abi_export("py_bytearray_append")
def py_bytearray_append(o, item):
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("bytearray.append target must be bytearray")))
        return null()
    # The normal compact-int path has no Python callback or narrowing.
    if is_tagged_int(item) != 0:
        return _bytearray_append_byte(o, py_int_value_i64(item))

    # __index__ can run arbitrary Python, including a collection. Retain
    # both inputs before conversion; read the receiver's size only after it.
    borrowed = stack_alloc(2 * _BUFFER_BYTES)
    store_ptr(borrowed, 0, o)
    store_ptr(borrowed, _BUFFER_BYTES, item)
    pcc_gc_frame_enter(global_addr("pcc_bytearray_append_borrowed_map"), borrowed)
    slots = stack_alloc(_BUFFER_COUNT * _BUFFER_BYTES)
    _buffer_open_owned(slots)
    status: int = _buffer_copy(slots, _BUFFER_SOURCE, borrowed, 1)
    if status == 0:
        status = _buffer_copy(slots, _BUFFER_ITEM, ptr_add(borrowed, _BUFFER_BYTES), 1)
    if status == 0:
        status = py_obj_index_slots(
            ptr_add(slots, _BUFFER_ITEM * _BUFFER_BYTES),
            ptr_add(slots, _BUFFER_INDEX * _BUFFER_BYTES),
        )
    if status == 0:
        status = _buffer_adopt(slots, _BUFFER_INDEX)
    if status == 0:
        overflow = stack_alloc(4)
        store_i32(overflow, 0, 0)
        byte: int = py_int_to_i64(load_ptr(slots, _BUFFER_INDEX * _BUFFER_BYTES), overflow)
        if py_err_occurred() != 0:
            status = -1
        elif load_i32(overflow, 0) != 0:
            # A narrowing overflow is ValueError; OverflowError raised by
            # __index__ itself above must be left untouched.
            status = _buffer_error(2, cstr("byte must be in range(0, 256)"))
        else:
            store_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES,
                      _bytearray_append_byte(load_ptr(slots, _BUFFER_SOURCE * _BUFFER_BYTES), byte))
            status = _buffer_adopt(slots, _BUFFER_RESULT)
    return _buffer_finish_owned(borrowed, 2, slots, status)


def _bytearray_append_byte(o, byte: int):
    if byte < 0 or byte > 255:
        py_raise_owned(py_exc_new(2, cstr("byte must be in range(0, 256)")))
        return null()

    return _bytearray_insert_byte(o, 9223372036854775807, byte)


@c_abi_export("py_bytearray_insert")
def py_bytearray_insert(o, index, item):
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("bytearray.insert target must be bytearray")))
        return null()
    # Both conversions can run __index__; the byte's size matters second.
    position: int = _bytearray_index_argument(index, 0)
    if py_err_occurred() != 0:
        return null()
    byte: int = _bytearray_index_argument(item, 1)
    if py_err_occurred() != 0:
        return null()
    return _bytearray_insert_byte(o, position, byte)


def _bytearray_index_argument(value, byte: int) -> int:
    """The integer ``value`` stands for by __index__: a position, or a byte
    (ValueError outside 0-255). The caller checks py_err_occurred."""
    if ptr_is_null(value) != 0:
        py_raise_owned(py_exc_new(3, cstr("object cannot be interpreted as an integer")))
        return 0
    number: int = 0
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    if is_tagged_int(value) != 0:
        number = py_int_value_i64(value)
    else:
        converted = py_obj_index(value)
        if ptr_is_null(converted) != 0:
            return 0
        number = py_int_to_i64(converted, overflow)
        py_decref(converted)
    if byte != 0:
        if load_i32(overflow, 0) != 0 or number < 0 or number > 255:
            py_raise_owned(py_exc_new(2, cstr("byte must be in range(0, 256)")))
    elif load_i32(overflow, 0) != 0:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C ssize_t")))
    return number


_BYTEARRAY_EMPTY = -1
_BYTEARRAY_INDEX_OUT_OF_RANGE = -2
_BYTEARRAY_BYTE_OUT_OF_RANGE = -3


def _bytearray_shrink(o, at: int, clear: int) -> int:
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        # The container lock never parks and container mode never relocates,
        # so the caller's borrowed receiver needs no root slot.
        pcc_container_lock(o)
        shrunk: int = _bytearray_shrink_locked(o, at, clear)
        pcc_container_unlock(o)
        return shrunk
    # A contended graph acquisition may park. Publish the caller-borrowed
    # receiver first and resolve that slot after acquisition; the returned
    # byte or error code is all that survives the release.
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    pcc_py_gc_minor_graph_lock()
    result: int = _bytearray_shrink_locked(
        pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), at, clear)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave_local(slot)
    return result


def _bytearray_shrink_locked(current, at: int, clear: int) -> int:
    # pop(at) or clear() inside a transaction on ``current``'s payload.
    data = _bytes_data(current)
    result: int = 0
    new_length: int = 0
    length: int = load_i64(current, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET)
    if clear == 0:
        if length <= 0:
            result = _BYTEARRAY_EMPTY
        else:
            if at < 0:
                at = at + length
            if at < 0 or at >= length:
                result = _BYTEARRAY_INDEX_OUT_OF_RANGE
            elif load_i64(current, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
                return _BYTEARRAY_EXPORTED
            else:
                result = load_i8(data, at) & 255
                new_length = length - 1
                if at < new_length:
                    memmove(ptr_add(data, at), ptr_add(data, at + 1), new_length - at)
    elif length > 0 and load_i64(current, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
        return _BYTEARRAY_EXPORTED
    if result >= 0:
        store_i64(current, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, new_length)
        store_i8(data, new_length, 0)
    return result


def _bytearray_take_locked(current, taken, length: int, count: int) -> int:
    if load_i64(current, PYBYTESOBJECT_BYTE_LEN_OFFSET) != length:
        return 1
    if load_i64(current, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
        return _BYTEARRAY_EXPORTED
    data = _bytes_data(current)
    rest: int = length - count
    if count > 0:
        memcpy(_bytes_data(taken), data, count)
        if rest > 0:
            memmove(data, ptr_add(data, count), rest)
        store_i64(current, PYBYTESOBJECT_BYTE_LEN_OFFSET, rest)
        store_i8(data, rest, 0)
    return 0


@c_abi_export("py_bytearray_take")
def py_bytearray_take(o, taken, length: int, count: int) -> int:
    """Move the first ``count`` bytes of bytearray ``o`` into the fresh bytes
    ``taken``. 1, and nothing moved, when ``o`` no longer has ``length``
    bytes: the caller measured it before it made ``taken``."""
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(o)
        moved: int = _bytearray_take_locked(o, taken, length, count)
        pcc_container_unlock(o)
        if moved == _BYTEARRAY_EXPORTED:
            return _bytearray_export_error()
        return moved
    # As in _bytearray_shrink: publish the receiver before a wait that may park.
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    pcc_py_gc_minor_graph_lock()
    result: int = _bytearray_take_locked(
        pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), taken, length, count)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave_local(slot)
    if result == _BYTEARRAY_EXPORTED:
        return _bytearray_export_error()
    return result


@c_abi_export("py_bytearray_clear")
def py_bytearray_clear(o) -> None:
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("clear() requires a bytearray")))
        return
    if _bytearray_shrink(o, 0, 1) == _BYTEARRAY_EXPORTED:
        _bytearray_export_error()


@c_abi_export("pcc_bytearray_exports")
def pcc_bytearray_exports(o) -> int:
    """Return the number of outstanding views under the storage owner's lock."""
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("expected a bytearray")))
        return -1
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    _bytearray_lock(o)
    current = load_ptr(slot, 0)
    count: int = load_i64(current, PYBYTEARRAYOBJECT_EXPORTS_OFFSET)
    _bytearray_unlock(current)
    pcc_gc_frame_leave_local(slot)
    return count


@c_abi_export("py_bytearray_reverse")
def py_bytearray_reverse(o) -> None:
    pcc_bytearray_reorder(o, 1, 0)


@c_abi_export("pcc_bytearray_reorder")
def pcc_bytearray_reorder(o, width: int, swap: int) -> None:
    """Array and bytearray operations keep the same backing and every live view."""
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("reverse() requires a bytearray")))
        return
    if width <= 0:
        py_raise_owned(py_exc_new(2, cstr("item width must be positive")))
        return
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        pcc_container_lock(o)
        _bytearray_reorder_locked(o, width, swap)
        pcc_container_unlock(o)
        return
    # A graph-lock wait may park before we inspect the current storage.
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    pcc_py_gc_minor_graph_lock()
    _bytearray_reorder_locked(pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), width, swap)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave_local(slot)


def _bytearray_reorder_locked(current, width: int, swap: int) -> None:
    count: int = _bytearray_length_exact(current) // width
    if swap != 0:
        _swap_items(_bytes_data(current), count, width)
    else:
        _reverse_items(_bytes_data(current), count, width)


@c_abi_export("py_bytearray_pop")
def py_bytearray_pop(o, index):
    if ptr_is_null(o) != 0 or _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(py_exc_new(3, cstr("pop() requires a bytearray")))
        return null()
    # Preserve this ABI's existing omitted-index convention. Only native
    # scalars enter the transaction alongside the receiver's borrowed slot.
    at: int = -1
    if ptr_is_null(index) == 0 and _type_of(index) == PY_TYPE_INT:
        at = py_int_value_i64(index)
    result: int = _bytearray_shrink(o, at, 0)
    if result == _BYTEARRAY_EXPORTED:
        _bytearray_export_error()
        return null()
    if result == _BYTEARRAY_EMPTY:
        py_raise_owned(py_exc_new(5, cstr("pop from empty bytearray")))
        return null()
    if result == _BYTEARRAY_INDEX_OUT_OF_RANGE:
        py_raise_owned(py_exc_new(5, cstr("pop index out of range")))
        return null()
    return py_int_from_i64(result)


# Text codecs share one incremental byte decoder. All input/output buffers in
# this primitive are native allocations, or views covered by a caller lease.
# Result record: native allocation at +0, byte length at +8, consumed input at
# +16. Ownership of the allocation transfers only after a zero status.
# An optional span list records every error-handler output unit so a caller
# can map decoded text back to input offsets; ignore emits no text and
# backslashreplace several characters per byte, so widths cannot be inferred.
_TEXT_SPANS_RECORDS = 0
_TEXT_SPANS_COUNT = 8
_TEXT_SPANS_CAPACITY = 16
_TEXT_SPAN_BYTES = 24
_TEXT_SPAN_OUT_START = 0
_TEXT_SPAN_OUT_LENGTH = 8
_TEXT_SPAN_RAW_END = 16
py_unicode_decode_error_from_buffer = extern(
    "py_unicode_decode_error_from_buffer",
    (c_ptr, c_int64, c_ptr, c_int64, c_int64, c_ptr), c_void,
)
py_text_decode_codec_id = extern("py_text_decode_codec_id", (c_ptr,), c_int64)
py_text_decode_error_id = extern("py_text_decode_error_id", (c_ptr,), c_int64)
pcc_text_decode_linked = extern("pcc_text_decode_linked", (c_ptr, c_ptr, c_ptr), c_ptr)
py_text_encode_ids = extern("py_text_encode_ids", (c_ptr, c_int64, c_int64), c_ptr)


def _text_utf8_expected(first: int) -> int:
    if first < 128:
        return 1
    if first >= 194 and first <= 223:
        return 2
    if first >= 224 and first <= 239:
        return 3
    if first >= 240 and first <= 244:
        return 4
    return 0


def _utf8_run(data, count: int) -> int:
    """How many of the first bytes are whole characters in well-formed UTF-8."""
    at: int = 0
    while at < count:
        first: int = load_i8(data, at) & 255
        if first < 128:
            at = at + pcc_ascii_run(ptr_add(data, at), count - at)
            continue
        width: int = _text_utf8_expected(first)
        if width == 0 or at + width > count:
            return at
        second: int = load_i8(data, at + 1) & 255
        if (second & 192) != 128:
            return at
        if width > 2:
            if (load_i8(data, at + 2) & 192) != 128:
                return at
            # No longer form than needed, no surrogate, nothing past U+10FFFF.
            if (first == 224 and second < 160) or (first == 237 and second >= 160):
                return at
            if width == 4:
                if (load_i8(data, at + 3) & 192) != 128:
                    return at
                if (first == 240 and second < 144) or (first == 244 and second >= 144):
                    return at
        at = at + width
    return at


def _text_utf16_word(data, start: int, codec: int) -> int:
    first: int = load_i8(data, start) & 255
    second: int = load_i8(data, start + 1) & 255
    return first | (second << 8) if codec == 3 else (first << 8) | second


def _text_utf32_word(data, start: int, codec: int) -> int:
    # Read unaligned buffers without sign-extending a byte or a high word.
    if codec == 6:
        return _text_utf16_word(data, start, 3) + 65536 * _text_utf16_word(data, start + 2, 3)
    return 65536 * _text_utf16_word(data, start, 4) + _text_utf16_word(data, start + 2, 4)


def _text_decode_step(data, count: int, start: int, codec: int, mode: int, final: int) -> int:
    """Positive width, negative invalid-prefix width, or incomplete zero."""
    if codec == 6 or codec == 7:
        if count - start < 4:
            return 0 if final == 0 else start - count
        scalar: int = _text_utf32_word(data, start, codec)
        if scalar > 0x10FFFF or (0xD800 <= scalar and scalar <= 0xDFFF and mode != 4):
            return -4
        return 4
    if codec == 3 or codec == 4:
        remaining: int = count - start
        if remaining < 2:
            return 0 if final == 0 else -remaining
        word: int = _text_utf16_word(data, start, codec)
        if word >= 55296 and word <= 56319:
            if remaining < 4:
                if final == 0:
                    return 0
                return 2 if mode == 4 else -remaining
            tail: int = _text_utf16_word(data, start + 2, codec)
            if tail >= 56320 and tail <= 57343:
                return 4
            return 2 if mode == 4 else -2
        if word >= 56320 and word <= 57343 and mode != 4:
            return -2
        return 2
    first: int = load_i8(data, start) & 255
    if first < 128 or codec == 2:
        return 1
    if codec == 1:
        return -1
    width: int = _text_utf8_expected(first)
    if width == 0:
        return -1
    offset: int = 1
    while offset < width:
        if start + offset >= count:
            if final == 0:
                return 0
            return -offset
        byte: int = load_i8(data, start + offset) & 255
        low: int = 128
        high: int = 191
        if offset == 1:
            if first == 224:
                low = 160
            elif first == 237:
                high = 159
                if mode == 4 and start + 2 < count:
                    last: int = load_i8(data, start + 2) & 255
                    if last >= 128 and last <= 191:
                        high = 191
            elif first == 240:
                low = 144
            elif first == 244:
                high = 143
        # CPython leaves a two-byte surrogate prefix undecided until the
        # third byte arrives, even for strict/ignore/replace error policies.
        if first == 237 and offset == 1 and byte >= 160 and byte <= 191:
            if final == 0 and start + 2 == count:
                return 0
        if byte < low or byte > high:
            return -offset
        offset = offset + 1
    return width


def _text_decode_failure(data, count: int, start: int, end: int, codec: int) -> None:
    encoding = cstr("utf-8")
    reason = cstr("invalid continuation byte")
    if codec == 3 or codec == 4:
        encoding = cstr("utf-16-le") if codec == 3 else cstr("utf-16-be")
        if count - start < 2:
            reason = cstr("truncated data")
        else:
            word: int = _text_utf16_word(data, start, codec)
            if word >= 55296 and word <= 56319:
                reason = cstr("unexpected end of data") if count - start < 4 else cstr("illegal UTF-16 surrogate")
            else:
                reason = cstr("illegal encoding")
    elif codec == 6 or codec == 7:
        encoding = cstr("utf-32-le") if codec == 6 else cstr("utf-32-be")
        if count - start < 4:
            reason = cstr("truncated data")
        elif _text_utf32_word(data, start, codec) > 0x10FFFF:
            reason = cstr("code point not in range(0x110000)")
        else:
            reason = cstr("code point in surrogate code point range(0xd800, 0xe000)")
    elif codec == 1:
        encoding = cstr("ascii")
        reason = cstr("ordinal not in range(128)")
    elif _text_utf8_expected(load_i8(data, start) & 255) == 0:
        reason = cstr("invalid start byte")
    elif end == count:
        reason = cstr("unexpected end of data")
    py_unicode_decode_error_from_buffer(data, count, encoding, start, end, reason)


def _text_decode_record(spans, out_start: int, out_length: int, raw_end: int) -> int:
    if ptr_is_null(spans):
        return 0
    count: int = load_i64(spans, _TEXT_SPANS_COUNT)
    records = load_ptr(spans, _TEXT_SPANS_RECORDS)
    if count == load_i64(spans, _TEXT_SPANS_CAPACITY):
        capacity: int = 16 if count == 0 else count * 2
        grown = py_mem_alloc(capacity * _TEXT_SPAN_BYTES)
        if ptr_is_null(grown):
            return -1
        if count != 0:
            memcpy(grown, records, count * _TEXT_SPAN_BYTES)
            py_mem_free(records)
        records = grown
        store_ptr(spans, _TEXT_SPANS_RECORDS, records)
        store_i64(spans, _TEXT_SPANS_CAPACITY, capacity)
    entry = ptr_add(records, count * _TEXT_SPAN_BYTES)
    store_i64(entry, _TEXT_SPAN_OUT_START, out_start)
    store_i64(entry, _TEXT_SPAN_OUT_LENGTH, out_length)
    store_i64(entry, _TEXT_SPAN_RAW_END, raw_end)
    store_i64(spans, _TEXT_SPANS_COUNT, count + 1)
    return 0


@c_abi_export("py_text_decode_buffer")
def py_text_decode_buffer(data, count: int, codec: int, mode: int, final: int, result) -> int:
    return py_text_decode_buffer_spans(data, count, codec, mode, final, result, null())


@c_abi_export("py_text_decode_buffer_spans")
def py_text_decode_buffer_spans(data, count: int, codec: int, mode: int, final: int, result, spans) -> int:
    """Decode like py_text_decode_buffer; a non-null span list receives the
    error-handler units. The caller owns its records on every status."""
    store_ptr(result, 0, null())
    store_i64(result, 8, 0)
    store_i64(result, 16, 0)
    if codec < 0 or codec == 5 or codec > 7:
        py_raise_owned(py_exc_new(13, cstr("unknown or unsupported native encoding")))
        return -1
    if count < 0 or count > 2305843009213693951:
        py_raise_owned(py_exc_new(15, cstr("decoded string is too long")))
        return -1
    output = py_mem_alloc(count * 4 + 1)
    if ptr_is_null(output):
        py_raise_owned(py_exc_new(19, cstr("cannot allocate decoded string")))
        return -1
    position: int = 0
    used: int = 0
    while position < count:
        if codec < 3:
            # The bytes that every one of these codecs keeps as they are.
            run: int = _utf8_run(ptr_add(data, position), count - position) if codec == 0 else (
                pcc_ascii_run(ptr_add(data, position), count - position))
            if run > 0:
                memcpy(ptr_add(output, used), ptr_add(data, position), run)
                used = used + run
                position = position + run
                continue
        width: int = _text_decode_step(data, count, position, codec, mode, final)
        if width == 0:
            break
        if width > 0:
            first: int = load_i8(data, position) & 255
            if codec == 3 or codec == 4 or codec == 6 or codec == 7:
                point: int = _text_utf32_word(data, position, codec) if codec >= 6 else (
                    _text_utf16_word(data, position, codec))
                if width == 4 and codec < 6:
                    # The high half is at most 0x3FF. A left shift would make
                    # point an arbitrary-precision object (boxed, rooted and
                    # cleaned up on every decode of every codec); the product
                    # is the same machine value.
                    point = 65536 + (point - 55296) * 1024 + (_text_utf16_word(data, position + 2, codec) - 56320)
                before: int = used
                if point < 128:
                    store_i8(output, used, point)
                    used = used + 1
                elif point < 2048:
                    store_i8(output, used, 192 | (point >> 6))
                    store_i8(output, used + 1, 128 | (point & 63))
                    used = used + 2
                elif point < 65536:
                    store_i8(output, used, 224 | (point >> 12))
                    store_i8(output, used + 1, 128 | ((point >> 6) & 63))
                    store_i8(output, used + 2, 128 | (point & 63))
                    used = used + 3
                else:
                    store_i8(output, used, 240 | (point >> 18))
                    store_i8(output, used + 1, 128 | ((point >> 12) & 63))
                    store_i8(output, used + 2, 128 | ((point >> 6) & 63))
                    store_i8(output, used + 3, 128 | (point & 63))
                    used = used + 4
                if _text_decode_record(spans, before, used - before, position + width) != 0:
                    py_mem_free(output)
                    py_raise_owned(py_exc_new(19, cstr("cannot allocate decoder spans")))
                    return -1
            elif codec == 2 and first >= 128:
                store_i8(output, used, 192 | (first >> 6))
                store_i8(output, used + 1, 128 | (first & 63))
                used = used + 2
            else:
                offset: int = 0
                while offset < width:
                    store_i8(output, used, load_i8(data, position + offset))
                    used = used + 1
                    offset = offset + 1
            position = position + width
        else:
            end: int = position - width
            recorded: int = 0
            if mode == 1:
                recorded = _text_decode_record(spans, used, 0, end)
            elif mode == 2:
                recorded = _text_decode_record(spans, used, 3, end)
                store_i8(output, used, 239)
                store_i8(output, used + 1, 191)
                store_i8(output, used + 2, 189)
                used = used + 3
            elif mode == 3:
                offset = position
                while offset < end and recorded == 0:
                    byte: int = load_i8(data, offset) & 255
                    if byte < 128:
                        break
                    recorded = _text_decode_record(spans, used, 3, offset + 1)
                    store_i8(output, used, 237)
                    store_i8(output, used + 1, 176 | (byte >> 6))
                    store_i8(output, used + 2, 128 | (byte & 63))
                    used = used + 3
                    offset = offset + 1
                if offset == position:
                    py_mem_free(output)
                    _text_decode_failure(data, count, position, end, codec)
                    return -1
                end = offset
            elif mode == 5:
                offset = position
                while offset < end and recorded == 0:
                    byte = load_i8(data, offset) & 255
                    recorded = _text_decode_record(spans, used, 4, offset + 1)
                    store_i8(output, used, 92)
                    store_i8(output, used + 1, 120)
                    digit: int = byte >> 4
                    store_i8(output, used + 2, 48 + digit if digit < 10 else 87 + digit)
                    digit = byte & 15
                    store_i8(output, used + 3, 48 + digit if digit < 10 else 87 + digit)
                    used = used + 4
                    offset = offset + 1
            else:
                py_mem_free(output)
                if mode < 0:
                    py_raise_owned(py_exc_new(13, cstr("unknown error handler name")))
                elif mode == 6 or mode == 7:
                    # Encode-only handlers, as CPython's callback check reports.
                    py_raise_owned(py_exc_new(3, cstr("don't know how to handle UnicodeDecodeError in error callback")))
                else:
                    _text_decode_failure(data, count, position, end, codec)
                return -1
            if recorded != 0:
                py_mem_free(output)
                py_raise_owned(py_exc_new(19, cstr("cannot allocate decoder spans")))
                return -1
            position = end
    store_i8(output, used, 0)
    store_ptr(result, 0, output)
    store_i64(result, 8, used)
    store_i64(result, 16, position)
    return 0


@c_abi_export("py_text_decode")
def py_text_decode(data, count: int, codec: int, mode: int):
    if codec == 5:
        # utf-8-sig: the signature is optional, and errors count from the
        # byte after it.
        codec = 0
        if (count >= 3 and (load_i8(data, 0) & 255) == 239
                and (load_i8(data, 1) & 255) == 187 and (load_i8(data, 2) & 255) == 191):
            data = ptr_add(data, 3)
            count = count - 3
    if codec >= 0 and codec < 3 and count > 0:
        plain: int = pcc_ascii_run(data, count)
        if plain == count or (codec == 0 and plain + _utf8_run(ptr_add(data, plain), count - plain) == count):
            # The text is these bytes.
            text = py_str_new(data, count)
            if plain == count and ptr_is_null(text) == 0:
                store_i64(text, PYSTROBJECT_CP_LEN_OFFSET, count)
            return text
    decoded = stack_alloc(24)
    if py_text_decode_buffer(data, count, codec, mode, 1, decoded) != 0:
        return null()
    result = py_str_new(load_ptr(decoded, 0), load_i64(decoded, 8))
    py_mem_free(load_ptr(decoded, 0))
    return result


def _decode_operand_type_error(value) -> int:
    """CPython's "decoding to str: need a bytes-like object, list found"."""
    message = stack_alloc(160)
    prefix = cstr("decoding to str: need a bytes-like object, ")
    at: int = 0
    while load_i8(prefix, at) != 0:
        store_i8(message, at, load_i8(prefix, at))
        at = at + 1
    index: int = 0
    name = py_obj_type_name(value)
    if ptr_is_null(name) == 0:
        text = py_str_utf8(name)
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        while index < count:
            store_i8(message, at, load_i8(text, index))
            at = at + 1
            index = index + 1
        py_decref(name)
    suffix = cstr(" found")
    index = 0
    while load_i8(suffix, index) != 0:
        store_i8(message, at, load_i8(suffix, index))
        at = at + 1
        index = index + 1
    store_i8(message, at, 0)
    return _buffer_error(3, message)


def _bytes_decode_body(slots, codec: int, mode: int) -> int:
    source = ptr_add(slots, _BUFFER_SOURCE * _BUFFER_BYTES)
    value = load_ptr(source, 0)
    if ptr_is_null(value):
        return _buffer_error(3, cstr("decoding to str: need a bytes-like object"))
    if is_tagged_int(value):
        return _buffer_error(3, cstr("decoding to str: need a bytes-like object, int found"))
    tag: int = _type_of(value)
    if ptr_is_null(py_str_payload(value)) == 0:
        return _buffer_error(3, cstr("decoding str is not supported"))
    exported = null()
    if tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_MEMORYVIEW:
        exported = pcc_capi_exporter_bytes(value)
        if ptr_is_null(exported) != 0:
            if py_err_occurred() != 0:
                return -1
            return _decode_operand_type_error(value)
        store_ptr(slots, _BUFFER_INDEX * _BUFFER_BYTES, exported)
        if _buffer_adopt(slots, _BUFFER_INDEX) != 0:
            return -1
    elif _view_has_no_buffer(value) != 0:
        return _decode_operand_type_error(value)
    if codec < 0:
        store_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES, pcc_text_decode_linked(
            load_ptr(source, 0), load_ptr(slots, _BUFFER_LEAF * _BUFFER_BYTES),
            load_ptr(slots, _BUFFER_ITEM * _BUFFER_BYTES)))
        if ptr_is_null(load_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES)) == 0:
            return _buffer_adopt(slots, _BUFFER_RESULT)
        if py_err_occurred() != 0:
            return -1
        codec = py_text_decode_codec_id(load_ptr(slots, _BUFFER_LEAF * _BUFFER_BYTES))
        if py_err_occurred() != 0:
            return -1
        mode = py_text_decode_error_id(load_ptr(slots, _BUFFER_ITEM * _BUFFER_BYTES))
        if py_err_occurred() != 0:
            return -1
    # Snapshot a mutable or indirect buffer using its established leaf-owner
    # protocol. A memoryview's outer lease alone cannot protect its base.
    if ptr_is_null(exported) != 0:
        store_ptr(slots, _BUFFER_INDEX * _BUFFER_BYTES, _buffer_convert_owned(load_ptr(source, 0), 0))
        if _buffer_adopt(slots, _BUFFER_INDEX) != 0:
            return -1
    payload = load_ptr(slots, _BUFFER_INDEX * _BUFFER_BYTES)
    store_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES, py_text_decode(_bytes_data(payload), py_bytes_len(payload), codec, mode))
    if ptr_is_null(load_ptr(slots, _BUFFER_RESULT * _BUFFER_BYTES)):
        return -1
    return _buffer_adopt(slots, _BUFFER_RESULT)


def _bytes_decode_exact(value, encoding, errors, codec: int, mode: int):
    """bytes.decode of an exact bytes object, read in place.

    The caller keeps its three operands alive for the call and no collector
    moves an object while a mutator runs (as _str_encode_guarded relies
    on). A bytes object is immutable, so the general path's snapshot,
    operand roots, leases and pinned result handoff guard nothing here.
    The codec and handler names resolve in the general path's order, and
    the decoded str is the call's new reference.
    """
    if codec < 0:
        decoded = pcc_text_decode_linked(value, encoding, errors)
        if ptr_is_null(decoded) == 0 or py_err_occurred() != 0:
            return decoded
        codec = py_text_decode_codec_id(encoding)
        if py_err_occurred() != 0:
            return null()
        mode = py_text_decode_error_id(errors)
        if py_err_occurred() != 0:
            return null()
    return py_text_decode(
        ptr_add(value, PYBYTESOBJECT_DATA_OFFSET),
        load_i64(value, PYBYTESOBJECT_BYTE_LEN_OFFSET), codec, mode,
    )


def _bytes_decode_guarded(value, encoding, errors, codec: int, mode: int):
    encoding = py_text_name(encoding)
    errors = py_text_name(errors)
    held = py_bytes_payload(value)
    if ptr_is_null(held) == 0:
        # The bytes a subclass instance holds, whatever its methods say.
        return _bytes_decode_exact(held, encoding, errors, codec, mode)
    if (ptr_is_null(value) == 0 and is_tagged_int(value) == 0
            and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_BYTES):
        return _bytes_decode_exact(value, encoding, errors, codec, mode)
    borrowed = stack_alloc(3 * _BUFFER_BYTES)
    store_ptr(borrowed, 0, value)
    store_ptr(borrowed, 8, encoding)
    store_ptr(borrowed, 16, errors)
    pcc_gc_frame_enter(global_addr("pcc_text_decode_borrowed_map"), borrowed)
    slots = stack_alloc(_BUFFER_COUNT * _BUFFER_BYTES)
    memset(slots, 0, _BUFFER_COUNT * _BUFFER_BYTES)
    pcc_gc_frame_enter(global_addr("pcc_buffer_owned_map"), slots)
    status: int = 0
    index: int = 0
    while index < 3 and status == 0:
        status = _buffer_copy(slots, index, ptr_add(borrowed, index * _BUFFER_BYTES), 1)
        index = index + 1
    if status == 0:
        status = _bytes_decode_body(slots, codec, mode)
    result = ptr_add(slots, _BUFFER_RESULT * _BUFFER_BYTES)
    error = ptr_add(slots, _BUFFER_ERROR * _BUFFER_BYTES)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, 3 * _BUFFER_BYTES)
    if status != 0:
        _buffer_drop(slots, _BUFFER_RESULT)
    index = _BUFFER_INDEX
    while index >= 0:
        _buffer_drop(slots, index)
        index = index - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(result)


define_global_i32("pcc_text_decode_borrowed_map", -3)


@c_abi_export("py_bytes_decode")
def py_bytes_decode(o):
    return _bytes_decode_guarded(o, null(), null(), 0, 0)


@c_abi_export("py_bytes_decode_utf8_ignore")
def py_bytes_decode_utf8_ignore(o):
    return _bytes_decode_guarded(o, null(), null(), 0, 1)


@c_abi_export("py_bytes_decode_utf8_surrogateescape")
def py_bytes_decode_utf8_surrogateescape(o):
    return _bytes_decode_guarded(o, null(), null(), 0, 3)


@c_abi_export("py_bytes_decode_with_encoding")
def py_bytes_decode_with_encoding(o, encoding, errors):
    return _bytes_decode_guarded(o, encoding, errors, -1, 0)


def _bytearray_read_item(o, i: int) -> int:
    # A pop can change both the length and the byte at a normalized index.
    # Only a native byte or the miss sentinel leaves the transaction.
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        # The container lock never parks and container mode never relocates,
        # so the caller's borrowed receiver needs no root slot.
        pcc_container_lock(o)
        byte: int = _bytearray_item_locked(o, i)
        pcc_container_unlock(o)
        return byte
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    pcc_py_gc_minor_graph_lock()
    value: int = _bytearray_item_locked(pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), i)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave_local(slot)
    return value


def _bytearray_item_locked(current, i: int) -> int:
    n: int = _bytearray_length_exact(current)
    if i < 0:
        i = i + n
    value: int = _BYTEARRAY_INDEX_OUT_OF_RANGE
    if i >= 0 and i < n:
        data = _bytes_data(current)
        if ptr_is_null(data) == 0:
            value = load_i8(data, i) & 255
    return value


@c_abi_export("py_bytes_getitem")
def py_bytes_getitem(o, k):
    if _type_of(o) == PY_TYPE_MEMORYVIEW:
        return py_memoryview_getitem(o, k)
    i: int = 0
    if is_tagged_int(k) != 0:
        i = py_int_value_i64(k)
    else:
        if _type_of(o) == PY_TYPE_BYTEARRAY:
            i = py_sequence_index_i64(k, cstr("bytearray indices must be integers or slices, not "), cstr(""))
        else:
            i = py_sequence_index_i64(k, cstr("byte indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return null()
    if _type_of(o) == PY_TYPE_BYTEARRAY:
        value: int = _bytearray_read_item(o, i)
        if value >= 0:
            return py_int_from_i64(value)
        py_raise_owned(py_exc_new(5, cstr("bytearray index out of range")))
        return null()
    n: int = py_bytes_len(o)
    data = _bytes_data(o)
    if i < 0:
        i = i + n
    if i < 0 or i >= n or ptr_is_null(data):
        py_raise_owned(py_exc_new(5, cstr("index out of range")))  # PY_EXC_INDEXERROR
        return null()
    return py_int_from_i64(load_i8(data, i) & 255)


@c_abi_export("py_bytes_slice")
def py_bytes_slice(o, lo, hi, step):
    if _type_of(o) == PY_TYPE_MEMORYVIEW:
        return py_memoryview_slice(o, lo, hi, step)
    data = _bytes_data(o)
    if ptr_is_null(data):
        return null()
    length: int = py_bytes_len(o)
    step_v: int = 1
    if _bytes_is_none_or_null(step) == 0:
        step_v = py_method_bound_i64(step, 0)
        if py_err_occurred() != 0:
            return null()
        if step_v == 0:
            py_raise_owned(py_exc_new(2, cstr("slice step cannot be zero")))  # PY_EXC_VALUEERROR
            return null()

    lo_v: int = _bytes_slice_lo(lo, length, step_v)
    if py_err_occurred() != 0:
        return null()
    hi_v: int = _bytes_slice_hi(hi, length, step_v)
    if py_err_occurred() != 0:
        return null()
    lo_v = _bytes_normalize_lo(lo_v, length, step_v)
    hi_v = _bytes_normalize_hi(hi, hi_v, length, step_v)
    # A step past either end takes the first byte only, however long it is.
    if step_v > length:
        step_v = length + 1
    elif step_v < -length:
        step_v = -length - 1

    count: int = _bytes_slice_count(lo_v, hi_v, step_v)
    if count <= 0:
        return _bytes_new_same_family(o, null(), 0)
    if step_v == 1:
        return _bytes_new_same_family(o, ptr_add(data, lo_v), count)

    tmp = py_mem_alloc(count)
    if ptr_is_null(tmp):
        return null()
    j: int = 0
    if step_v > 0:
        i: int = lo_v
        while i < hi_v:
            store_i8(tmp, j, load_i8(data, i))
            j = j + 1
            i = i + step_v
    else:
        i2: int = lo_v
        while i2 > hi_v:
            if i2 < 0 or i2 >= length:
                break
            store_i8(tmp, j, load_i8(data, i2))
            j = j + 1
            i2 = i2 + step_v
    out = _bytes_new_same_family(o, tmp, j)
    py_mem_free(tmp)
    return out


@c_abi_export("py_bytes_concat")
def py_bytes_concat(a, b):
    if ptr_is_null(a) or ptr_is_null(b):
        return null()
    at: int = _type_of(a)
    bt: int = _type_of(b)
    if not (at == PY_TYPE_BYTES or at == PY_TYPE_BYTEARRAY):
        return null()
    if not (bt == PY_TYPE_BYTES or bt == PY_TYPE_BYTEARRAY):
        return null()
    if at == PY_TYPE_BYTES and bt == PY_TYPE_BYTES:
        if py_bytes_len(b) == 0:
            py_incref(a)
            return a
        if py_bytes_len(a) == 0:
            py_incref(b)
            return b
        return _concat_frozen(a, a, b)
    left = py_bytes_from_obj(a)
    if ptr_is_null(left):
        return null()
    right = py_bytes_from_obj(b)
    out = null()
    if not ptr_is_null(right):
        out = _concat_frozen(a, left, right)
        py_decref(right)
    py_decref(left)
    return out


def _concat_frozen(receiver, a, b):
    la: int = py_bytes_len(a)
    lb: int = py_bytes_len(b)
    if la > 9223372036854775807 - lb:
        _buffer_error(15, cstr("concatenation is too long"))
        return null()
    total: int = la + lb
    out = _bytes_new_same_family(receiver, null(), total)
    if ptr_is_null(out):
        return null()
    _buffer_concat(_bytes_data(out), total, _bytes_data(a), la, _bytes_data(b), lb)
    return out


# One span is (byte pointer, length). Bound the scratch space independently
# of the sequence size. Later batches start with an empty span so the shared
# join inserts exactly one separator between consecutive batches.
_JOIN_SPANS = 32
_JOIN_STRIDE = 16


def _join_pass(seq, separator, dst, room: int, single) -> int:
    """Measure or fill the current sequence under the caller's list lock.

    Return -2 to normalize a mutable item outside the lock, -1 on overflow.
    No borrowed element address survives the lock or a result allocation.
    """
    if _type_of(seq) == PY_TYPE_LIST:
        items = load_ptr(seq, PYLISTOBJECT_ITEMS_OFFSET)
        length: int = load_i64(seq, PYLISTOBJECT_LENGTH_OFFSET)
    else:
        items = ptr_add(seq, PYTUPLEOBJECT_ITEMS_OFFSET)
        length = load_i64(seq, PYTUPLEOBJECT_LEN_OFFSET)
    spans = stack_alloc(_JOIN_STRIDE * _JOIN_SPANS)
    used: int = 0
    index: int = 0
    while index < length:
        count: int = 0
        if index > 0:
            store_ptr(spans, 0, null())
            store_i64(spans, 8, 0)
            count = 1
        while count < _JOIN_SPANS and index < length:
            item = pcc_gc_load_ptr(seq, ptr_add(items, index * C_POINTER_SIZE))
            if ptr_is_null(item) or _type_of(item) != PY_TYPE_BYTES:
                return -2
            if length == 1 and not ptr_is_null(single):
                py_incref(item)
                store_ptr(single, 0, item)
                return 0
            store_ptr(spans, count * _JOIN_STRIDE, ptr_add(item, PYBYTESOBJECT_DATA_OFFSET))
            store_i64(spans, count * _JOIN_STRIDE + 8, load_i64(item, PYBYTESOBJECT_BYTE_LEN_OFFSET))
            count += 1
            index += 1
        target = null() if ptr_is_null(dst) else ptr_add(dst, used)
        size: int = _buffer_join(target, room - used, spans, count,
                                 ptr_add(separator, PYBYTESOBJECT_DATA_OFFSET),
                                 load_i64(separator, PYBYTESOBJECT_BYTE_LEN_OFFSET))
        if size < 0:
            return -1
        used += size
    return used


def _join_sequence(seq, separator, dst, room: int, single) -> int:
    if _type_of(seq) == PY_TYPE_TUPLE:
        return _join_pass(seq, separator, dst, room, single)
    pcc_list_lock(seq)
    size: int = _join_pass(seq, separator, dst, room, single)
    pcc_list_unlock(seq)
    return size


def _join_frozen(receiver, separator, seq):
    # Allocate outside the list lock. Recheck all extents under the lock on
    # the write pass. If the list changed size, discard and measure again.
    single = stack_alloc(C_POINTER_SIZE)
    store_ptr(single, 0, null())
    while True:
        only = single if _type_of(receiver) == PY_TYPE_BYTES else null()
        size: int = _join_sequence(seq, separator, null(), 9223372036854775807, only)
        if not ptr_is_null(load_ptr(single, 0)):
            return load_ptr(single, 0)
        if size == -2:
            members = py_bytes_join_members(seq)
            if ptr_is_null(members):
                return null()
            out = _join_frozen(receiver, separator, members)
            py_decref(members)
            return out
        if size < 0:
            _buffer_error(15, cstr("join() result is too long"))
            return null()
        out = _bytes_new_same_family(receiver, null(), size)
        if ptr_is_null(out):
            return null()
        if _join_sequence(seq, separator, _bytes_data(out), size, null()) == size:
            return out
        py_decref(out)


@c_abi_export("py_bytes_join")
def py_bytes_join(sep, lst):
    """Join a list or tuple. Keep the separator's family and stabilize its bytes."""
    if ptr_is_null(sep) or ptr_is_null(lst):
        return null()
    tag: int = _type_of(sep)
    if tag != PY_TYPE_BYTES and tag != PY_TYPE_BYTEARRAY:
        _buffer_error(3, cstr("bytes.join receiver must be bytes-like"))
        return null()
    if _type_of(lst) != PY_TYPE_LIST and _type_of(lst) != PY_TYPE_TUPLE:
        _buffer_error(3, cstr("bytes.join argument must be a list or tuple"))
        return null()
    if tag == PY_TYPE_BYTES:
        return _join_frozen(sep, sep, lst)
    separator = py_bytes_from_obj(sep)
    if ptr_is_null(separator):
        return null()
    out = _join_frozen(sep, separator, lst)
    py_decref(separator)
    return out


@c_abi_export("py_bytes_repeat")
def py_bytes_repeat(src, count: int):
    if ptr_is_null(src):
        return null()
    tag: int = _type_of(src)
    if not (tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY):
        return null()
    if tag == PY_TYPE_BYTES and count == 1:
        py_incref(src)
        return src
    if count <= 0:
        return _bytes_new_same_family(src, null(), 0)
    frozen = py_bytes_from_obj(src)
    if ptr_is_null(frozen):
        return null()
    n: int = py_bytes_len(frozen)
    total: int = _buffer_repeat(null(), 9223372036854775807, _bytes_data(frozen), n, count)
    if total < 0:
        py_decref(frozen)
        _buffer_error(15, cstr("repeated bytes are too long"))
        return null()
    out = _bytes_new_same_family(src, null(), total)
    if not ptr_is_null(out):
        _buffer_repeat(_bytes_data(out), total, _bytes_data(frozen), n, count)
    py_decref(frozen)
    return out


def _maketrans_operand(value):
    """The bytes of a buffer, or NULL with CPython's TypeError."""
    data = _bytes_data(value)
    if ptr_is_null(data) and py_err_occurred() == 0:
        py_raise_type_named_error(cstr("a bytes-like object is required, not '"), value, cstr("'"))
    return data


@c_abi_export("py_bytes_maketrans")
def py_bytes_maketrans(x, y):
    xd = _maketrans_operand(x)
    if ptr_is_null(xd):
        return null()
    yd = _maketrans_operand(y)
    if ptr_is_null(yd):
        return null()
    xn: int = py_bytes_len(x)
    yn: int = py_bytes_len(y)
    if xn != yn:
        py_raise_owned(py_exc_new(2, cstr("maketrans arguments must have same length")))
        return null()
    table = py_mem_alloc(256)
    if ptr_is_null(table):
        return null()
    i: int = 0
    while i < 256:
        store_i8(table, i, i)
        i = i + 1
    j: int = 0
    while j < xn:
        src_byte: int = load_i8(xd, j) & 255
        dst_byte: int = load_i8(yd, j) & 255
        store_i8(table, src_byte, dst_byte)
        j = j + 1
    out = py_bytes_new(table, 256)
    py_mem_free(table)
    return out


@c_abi_export("py_bytes_translate")
def py_bytes_translate(src, table):
    data = _bytes_data(src)
    mapping = _bytes_data(table)
    if ptr_is_null(data) or ptr_is_null(mapping):
        py_raise_owned(py_exc_new(3, cstr("translate arguments must be bytes-like")))
        return null()
    n: int = py_bytes_len(src)
    table_n: int = py_bytes_len(table)
    if table_n != 256:
        py_raise_owned(py_exc_new(2, cstr("translation table must be 256 characters long")))
        return null()
    out = _bytes_new_same_family(src, null(), n)
    if ptr_is_null(out):
        return null()
    dst = _bytes_data(out)
    if ptr_is_null(dst):
        return null()
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 255
        store_i8(dst, i, load_i8(mapping, c) & 255)
        i = i + 1
    store_i8(dst, n, 0)
    return out


def _hex_value(c: int) -> int:
    if c >= 48 and c <= 57:
        return c - 48
    if c >= 97 and c <= 102:
        return c - 87
    if c >= 65 and c <= 70:
        return c - 55
    return -1


def _hex_space(c: int) -> int:
    if c == 32 or c == 9 or c == 10 or c == 13 or c == 11 or c == 12:
        return 1
    return 0


def _bytes_fromhex_error(position: int):
    """ValueError for the character at ``position``, or for an odd number of
    digits when it is negative."""
    if position < 0:
        py_raise_owned(py_exc_new(2, cstr("fromhex() arg must contain an even number of hexadecimal digits")))
        return null()
    message = stack_alloc(96)
    text = cstr("non-hexadecimal number found in fromhex() arg at position ")
    memcpy(message, text, strlen(text))
    _append_decimal(message, strlen(text), position)
    py_raise_owned(py_exc_new(2, message))
    return null()


@c_abi_export("py_bytes_fromhex")
def py_bytes_fromhex(text):
    data = null()
    n: int = 0
    tag: int = _type_of(text)
    if tag == PY_TYPE_STR:
        data = py_str_utf8(text)
        n = py_str_byte_len(text)
    elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
        data = _bytes_data(text)
        n = py_bytes_len(text)
    else:
        py_raise_type_named_error(cstr("fromhex() argument must be str or bytes-like, not "), text, cstr(""))
        return null()
    if ptr_is_null(data):
        return null()
    first: int = pcc_ascii_run(data, n)
    if first < n and tag == PY_TYPE_STR:
        # CPython looks for non-ASCII text before it reads a digit.
        return _bytes_fromhex_error(first)
    tmp = py_mem_alloc(n // 2 + 1)
    if ptr_is_null(tmp):
        return null()
    out_n: int = 0
    i: int = 0
    runs: int = 1
    while i < n:
        if runs != 0:
            run: int = pcc_hex_run(ptr_add(tmp, out_n), ptr_add(data, i), n - i)
            out_n = out_n + (run >> 1)
            i = i + run
            runs = 0
            continue
        c: int = load_i8(data, i) & 255
        if _hex_space(c) != 0:
            i = i + 1
            runs = 1
            continue
        # The two digits of a byte are adjacent.
        high: int = _hex_value(c)
        low: int = -1
        if high >= 0:
            i = i + 1
            if i < n:
                low = _hex_value(load_i8(data, i) & 255)
        if low < 0:
            py_mem_free(tmp)
            return _bytes_fromhex_error(i if i < n else -1)
        store_i8(tmp, out_n, (high << 4) | low)
        out_n = out_n + 1
        i = i + 1
    out = py_bytes_new(tmp, out_n)
    py_mem_free(tmp)
    return out


@c_abi_export("py_bytearray_setitem")
def py_bytearray_setitem(o, k, v) -> int:
    if _type_of(o) != PY_TYPE_BYTEARRAY:
        return -1
    i: int = 0
    if is_tagged_int(k) != 0:
        i = py_int_value_i64(k)
    else:
        i = py_sequence_index_i64(k, cstr("bytearray indices must be integers or slices, not "), cstr(""))
        if py_err_occurred() != 0:
            return -1
    # __index__ can run here, so the conversion precedes the bounds check.
    byte: int = _bytearray_index_argument(v, 1)
    if py_err_occurred() != 0:
        return -1
    # The writer must validate against the size of the same payload it
    # updates: clear/pop can shrink it between an unlocked check and store.
    status: int = 0
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        # The container lock never parks and container mode never relocates,
        # so the caller's borrowed receiver needs no root slot.
        pcc_container_lock(o)
        status = _bytearray_store_item_locked(o, i, byte)
        pcc_container_unlock(o)
    else:
        slot = stack_alloc(_BUFFER_BYTES)
        store_ptr(slot, 0, o)
        pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
        pcc_py_gc_minor_graph_lock()
        status = _bytearray_store_item_locked(
            pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), i, byte)
        pcc_py_gc_minor_graph_unlock()
        pcc_gc_frame_leave_local(slot)
    if status == _BYTEARRAY_INDEX_OUT_OF_RANGE:
        py_raise_owned(py_exc_new(5, cstr("bytearray index out of range")))
        return -1
    if status == _BYTEARRAY_BYTE_OUT_OF_RANGE:
        py_raise_owned(py_exc_new(2, cstr("byte must be in range(0, 256)")))
        return -1
    return 0


def _bytearray_store_item_locked(current, i: int, byte: int) -> int:
    n: int = _bytearray_length_exact(current)
    if i < 0:
        i = i + n
    if i < 0 or i >= n:
        return _BYTEARRAY_INDEX_OUT_OF_RANGE
    if byte < 0 or byte > 255:
        return _BYTEARRAY_BYTE_OUT_OF_RANGE
    store_i8(_bytes_data(current), i, byte)
    return 0


def _bytearray_delete_selected(o, lo: int, hi: int, step: int, length: int) -> int:
    data = _bytes_data(o)
    write: int = 0
    read: int = 0
    while read < length:
        selected: int = 0
        if step > 0:
            if read >= lo and read < hi and ((read - lo) % step) == 0:
                selected = 1
        else:
            neg_step: int = -step
            if read <= lo and read > hi and ((lo - read) % neg_step) == 0:
                selected = 1
        if selected == 0:
            store_i8(data, write, load_i8(data, read))
            write = write + 1
        read = read + 1
    store_i64(o, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, write)
    store_i8(data, write, 0)
    return 0


def _bytearray_delete_contiguous(o, lo, hi) -> int:
    # Freeze the existing integer/None convention before acquiring the lock.
    # For a positive step these defaults clip to zero and the live length.
    raw_lo: int = 0
    raw_hi: int = 9223372036854775807
    if _bytes_is_none_or_null(lo) == 0:
        raw_lo = py_int_value_i64(lo)
    if _bytes_is_none_or_null(hi) == 0:
        raw_hi = py_int_value_i64(hi)

    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        # The container lock never parks and container mode never relocates,
        # so the caller's borrowed receiver needs no root slot.
        pcc_container_lock(o)
        status: int = _bytearray_delete_contiguous_locked(o, raw_lo, raw_hi)
        pcc_container_unlock(o)
        return status
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    pcc_py_gc_minor_graph_lock()
    result: int = _bytearray_delete_contiguous_locked(
        pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), raw_lo, raw_hi)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave_local(slot)
    return result


def _bytearray_delete_contiguous_locked(target, raw_lo: int, raw_hi: int) -> int:
    length: int = load_i64(target, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET)
    start: int = _bytes_normalize_lo(raw_lo, length, 1)
    stop: int = _bytes_normalize_lo(raw_hi, length, 1)
    if stop > start:
        if load_i64(target, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
            return _BYTEARRAY_EXPORTED
        data = _bytes_data(target)
        if stop < length:
            memmove(ptr_add(data, start), ptr_add(data, stop), length - stop)
        new_length: int = length - (stop - start)
        store_i64(target, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET, new_length)
        store_i8(data, new_length, 0)
    return 0


def _bytearray_delete_extended(o, lo, hi, step: int) -> int:
    # The bounds are normalized against the length the deletion compacts.
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) != 0:
        # The container lock never parks and container mode never relocates,
        # so the caller's borrowed receiver needs no root slot.
        pcc_container_lock(o)
        status: int = _bytearray_delete_extended_locked(o, lo, hi, step)
        pcc_container_unlock(o)
        return status
    slot = stack_alloc(_BUFFER_BYTES)
    store_ptr(slot, 0, o)
    pcc_gc_frame_enter_local(global_addr("pcc_buffer_borrowed_map"), slot)
    pcc_py_gc_minor_graph_lock()
    result: int = _bytearray_delete_extended_locked(
        pcc_gc_resolve_borrowed_root_slot_unlocked(slot, 0), lo, hi, step)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave_local(slot)
    return result


def _bytearray_delete_extended_locked(o, lo, hi, step: int) -> int:
    # The bounds are ints or None (no callback reads them).
    length: int = load_i64(o, PYBYTEARRAYOBJECT_BYTE_LEN_OFFSET)
    lo_v: int = _bytes_slice_lo(lo, length, step)
    hi_v: int = _bytes_slice_hi(hi, length, step)
    lo_v = _bytes_normalize_lo(lo_v, length, step)
    hi_v = _bytes_normalize_hi(hi, hi_v, length, step)
    if (step > 0 and lo_v < hi_v) or (step < 0 and lo_v > hi_v):
        if load_i64(o, PYBYTEARRAYOBJECT_EXPORTS_OFFSET) != 0:
            return _BYTEARRAY_EXPORTED
    return _bytearray_delete_selected(o, lo_v, hi_v, step, length)


@c_abi_export("py_bytearray_del_slice")
def py_bytearray_del_slice(o, lo, hi, step) -> int:
    if _type_of(o) != PY_TYPE_BYTEARRAY:
        return -1
    step_v: int = 1
    if _bytes_is_none_or_null(step) == 0:
        step_v = py_int_value_i64(step)
        if step_v == 0:
            return _buffer_error(2, cstr("slice step cannot be zero"))
    status: int = 0
    if step_v == 1:
        status = _bytearray_delete_contiguous(o, lo, hi)
    else:
        status = _bytearray_delete_extended(o, lo, hi, step_v)
    if status == _BYTEARRAY_EXPORTED:
        return _bytearray_export_error()
    return status


def _bytearray_extended_commit(receiver, source, scratch, raw_lo: int, raw_hi: int,
                               step: int, reserved: int) -> int:
    # These are registered slots, not object or data addresses. The actual
    # source leaf (or the independent converted bytes) and scratch are owned.
    # A positive return requests capacity only: no bytes have been changed.
    # In container mode the receiver's and the leaf's locks (one when they
    # alias) exclude their item writers and shrinkers.
    container: int = load_i32(global_addr("pcc_gc_list_container_mode"), 0)
    target = load_ptr(receiver, 0)
    leaf = load_ptr(source, 0)
    if container != 0:
        pcc_container_lock_pair(target, leaf)
    else:
        pcc_py_gc_minor_graph_lock()
        target = pcc_gc_resolve_borrowed_root_slot_unlocked(receiver, 0)
    length: int = load_i64(target, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    count: int = load_i64(leaf, PYBYTESOBJECT_BYTE_LEN_OFFSET)
    start: int = _bytes_normalize_lo(raw_lo, length, step)
    stop: int = _bytes_normalize_lo(raw_hi, length, step)
    selected: int = 0
    # Both quotients have a nonnegative numerator and a proven positive
    # divisor. Use native scalar division; Python // emits raising paths.
    if step > 0 and start < stop:
        selected = 1 + unsigned_div_i64(stop - start - 1, step)
    elif step < 0 and start > stop:
        selected = 1
        if step != -9223372036854775807 - 1:
            selected = selected + unsigned_div_i64(start - stop - 1, 0 - step)
    result: int = 0
    if count != selected:
        result = -1
    elif count > 0:
        alias: int = ptr_eq(target, leaf)
        if alias != 0 and count > reserved:
            result = count
        else:
            data = _bytes_data(leaf)
            if alias != 0:
                tmp = _bytes_data(load_ptr(scratch, 0))
                memcpy(tmp, data, count)
                data = tmp
            dst = _bytes_data(target)
            pos: int = start
            i: int = 0
            while i < count:
                store_i8(dst, pos, load_i8(data, i))
                i = i + 1
                if i < count:
                    pos = pos + step  # Only compute a position in the validated slice.
    if container != 0:
        pcc_container_unlock_pair(target, leaf)
    else:
        pcc_py_gc_minor_graph_unlock()
    return result


def _bytearray_contiguous_commit(receiver, source, raw_lo: int, raw_hi: int) -> int:
    return _bytearray_replace(receiver, source, raw_lo, raw_hi, -1)


def _append_decimal(message, position: int, value: int) -> int:
    """Append the digits of ``value``, not negative; the new length."""
    digits: int = 1
    rest: int = value
    while rest >= 10:
        rest = rest // 10
        digits = digits + 1
    index: int = digits
    while index > 0:
        index = index - 1
        store_i8(message, position + index, 48 + value % 10)
        value = value // 10
    store_i8(message, position + digits, 0)
    return position + digits


def _extended_size_error(receiver, source, raw_lo: int, raw_hi: int, step: int) -> int:
    """ValueError naming both sizes, for the slots _bytearray_extended_commit
    refused; the sizes are read again for the text only."""
    length: int = py_bytes_len(load_ptr(receiver, 0))
    start: int = _bytes_normalize_lo(raw_lo, length, step)
    stop: int = _bytes_normalize_lo(raw_hi, length, step)
    selected: int = 0
    if step > 0 and start < stop:
        selected = 1 + (stop - start - 1) // step
    elif step < 0 and start > stop:
        selected = 1 + (start - stop - 1) // (0 - step)
    message = stack_alloc(128)
    text = cstr("attempt to assign bytes of size ")
    position: int = strlen(text)
    memcpy(message, text, position)
    position = _append_decimal(message, position, py_bytes_len(load_ptr(source, 0)))
    text = cstr(" to extended slice of size ")
    memcpy(ptr_add(message, position), text, strlen(text))
    _append_decimal(message, position + strlen(text), selected)
    return _buffer_error(2, message)


def _bytearray_set_slice_owned(o, lo, hi, step: int, replacement) -> int:
    # Freeze the existing integer/omitted bound convention to scalars. The
    # endpoints below clip exactly like omitted bounds for the step direction.
    raw_lo: int = -9223372036854775807 - 1
    raw_hi: int = 9223372036854775807
    if step < 0:
        raw_lo = 9223372036854775807
        raw_hi = -9223372036854775807 - 1
    if _bytes_is_none_or_null(lo) == 0:
        raw_lo = py_int_value_i64(lo)
    if _bytes_is_none_or_null(hi) == 0:
        raw_hi = py_int_value_i64(hi)

    borrowed = stack_alloc(2 * _BUFFER_BYTES)
    store_ptr(borrowed, 0, o)
    store_ptr(borrowed, _BUFFER_BYTES, replacement)
    pcc_gc_frame_enter_local(global_addr("pcc_bytearray_slice_borrowed_map"), borrowed)
    slots = stack_alloc(_BUFFER_COUNT * _BUFFER_BYTES)
    _buffer_open_owned(slots)
    status: int = _buffer_copy(slots, _BUFFER_SOURCE, ptr_add(borrowed, _BUFFER_BYTES), 1)
    source = ptr_add(slots, _BUFFER_LEAF * _BUFFER_BYTES)
    scratch = ptr_add(slots, _BUFFER_RESULT * _BUFFER_BYTES)
    if status == 0:
        tag: int = _type_of(load_ptr(slots, _BUFFER_SOURCE * _BUFFER_BYTES))
        if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
            # __index__ can mutate the receiver. Convert once, outside the
            # writer transaction; the fresh bytes cannot alias it.
            status = _buffer_sequence_fill(slots, 1)
            source = scratch
        elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW:
            status = _buffer_unwrap_leaf(slots)
        else:
            status = 1
        if status > 0:
            status = _buffer_error(3, cstr("can assign only bytes, buffers, or iterables of ints in range(0, 256)"))
    reserved: int = 0
    pending: int = 1
    if status == 0 and step != 1 and py_bytes_len(load_ptr(source, 0)) == 0:
        # Nothing to store: CPython removes the selected items, as ``del`` does.
        pending = 0
        status = _bytearray_delete_extended(load_ptr(borrowed, 0), lo, hi, step)
        if status == _BYTEARRAY_EXPORTED:
            status = _bytearray_export_error()
    while status == 0 and pending != 0:
        if step == 1:
            status = _bytearray_contiguous_commit(borrowed, source, raw_lo, raw_hi)
            break
        need: int = _bytearray_extended_commit(borrowed, source, scratch, raw_lo, raw_hi, step, reserved)
        if need <= 0:
            if need < 0:
                status = _extended_size_error(borrowed, source, raw_lo, raw_hi, step)
            break
        # Only an aliased source requests a private snapshot. Reserve outside
        # graph exclusion, then re-read both live lengths before copying or writing.
        if need > 9223372036854775782:
            status = _buffer_error(19, cstr("bytearray slice snapshot too large"))
            break
        if reserved != 0:
            _buffer_drop(slots, _BUFFER_RESULT)
            if py_err_occurred() != 0:
                status = -1
                break
        status = _buffer_new_raw(slots, null(), need, 1)
        reserved = need
    # This operation returns a status, not an owned snapshot. Keep the
    # original exception across all releases, as in _buffer_finish_owned.
    error = ptr_add(slots, _BUFFER_ERROR * _BUFFER_BYTES)
    py_tls_exc_swap_slot(error)
    memset(borrowed, 0, 2 * _BUFFER_BYTES)
    idx: int = _BUFFER_RESULT
    while idx >= 0:
        _buffer_drop(slots, idx)
        idx = idx - 1
    py_clear_exception()
    py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(slots)
    pcc_gc_frame_leave_local(borrowed)
    return status


@c_abi_export("py_bytearray_set_slice")
def py_bytearray_set_slice(o, lo, hi, step, replacement) -> int:
    """``ba[lo:hi:step] = replacement``, in place.

    Contiguous stores share the append/extend transaction. Conversion
    precedes locking. A reservation retries with both live lengths and
    recomputes the bounds before publishing the length and storage.
    """
    if _type_of(o) != PY_TYPE_BYTEARRAY:
        py_raise_owned(
            py_exc_new(
                3, cstr("bytearray slice assignment target must be bytearray")
            )
        )  # PY_EXC_TYPEERROR
        return -1
    step_v: int = 1
    if _bytes_is_none_or_null(step) == 0:
        step_v = py_int_value_i64(step)
        if step_v == 0:
            py_raise_owned(
                py_exc_new(2, cstr("slice step cannot be zero"))
            )  # PY_EXC_VALUEERROR
            return -1

    tag: int = _type_of(replacement)
    if (tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY or tag == PY_TYPE_MEMORYVIEW
            or tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE):
        return _bytearray_set_slice_owned(o, lo, hi, step_v, replacement)
    # Any other iterable of ints, but no number and no text.
    numeric: int = 1
    if (tag != PY_TYPE_INT and tag != PY_TYPE_BOOL and tag != PY_TYPE_FLOAT
            and tag != PY_TYPE_COMPLEX and tag != PY_TYPE_STR):
        numeric = py_obj_has_index(replacement)
        if py_err_occurred() != 0:
            return -1
    if numeric != 0:
        return _buffer_error(3, cstr("can assign only bytes, buffers, or iterables of ints in range(0, 256)"))
    converted = py_bytearray_from_obj(replacement)
    if ptr_is_null(converted) != 0:
        return -1
    status: int = _bytearray_set_slice_owned(o, lo, hi, step_v, converted)
    py_decref(converted)
    return status


def _hex_digit(v: int) -> int:
    if v < 10:
        return 48 + v
    return 97 + (v - 10)


def _load_u8(p, offset: int) -> int:
    return load_i8(p, offset) & 255


def _append_hex_escape(buf, pos: int, prefix: int, value: int, digits: int) -> int:
    store_i8(buf, pos, 92)
    pos = pos + 1
    store_i8(buf, pos, prefix)
    pos = pos + 1
    shift: int = (digits - 1) * 4
    while shift >= 0:
        store_i8(buf, pos, _hex_digit((value >> shift) & 15))
        pos = pos + 1
        shift = shift - 4
    return pos


# Code points CPython's str.isprintable() rejects, as sorted [start, end)
# pairs: CPython 3.15.3, Unicode 17.0.0. Regenerate with that interpreter by
# scanning chr(c).isprintable() over 0..0x10FFFF; tests/python/
# test_str_repr_nonprintable.py checks every code point and the pair count.
define_global_i32_array(
    "pcc_unicode_nonprintable_ranges",
    0, 32, 127, 161, 173, 174, 888, 890, 896, 900, 907, 908, 909, 910,
    930, 931, 1328, 1329, 1367, 1369, 1419, 1421, 1424, 1425, 1480, 1488,
    1515, 1519, 1525, 1542, 1564, 1565, 1757, 1758, 1806, 1808, 1867,
    1869, 1970, 1984, 2043, 2045, 2094, 2096, 2111, 2112, 2140, 2142,
    2143, 2144, 2155, 2160, 2192, 2199, 2274, 2275, 2436, 2437, 2445,
    2447, 2449, 2451, 2473, 2474, 2481, 2482, 2483, 2486, 2490, 2492,
    2501, 2503, 2505, 2507, 2511, 2519, 2520, 2524, 2526, 2527, 2532,
    2534, 2559, 2561, 2564, 2565, 2571, 2575, 2577, 2579, 2601, 2602,
    2609, 2610, 2612, 2613, 2615, 2616, 2618, 2620, 2621, 2622, 2627,
    2631, 2633, 2635, 2638, 2641, 2642, 2649, 2653, 2654, 2655, 2662,
    2679, 2689, 2692, 2693, 2702, 2703, 2706, 2707, 2729, 2730, 2737,
    2738, 2740, 2741, 2746, 2748, 2758, 2759, 2762, 2763, 2766, 2768,
    2769, 2784, 2788, 2790, 2802, 2809, 2816, 2817, 2820, 2821, 2829,
    2831, 2833, 2835, 2857, 2858, 2865, 2866, 2868, 2869, 2874, 2876,
    2885, 2887, 2889, 2891, 2894, 2901, 2904, 2908, 2910, 2911, 2916,
    2918, 2936, 2946, 2948, 2949, 2955, 2958, 2961, 2962, 2966, 2969,
    2971, 2972, 2973, 2974, 2976, 2979, 2981, 2984, 2987, 2990, 3002,
    3006, 3011, 3014, 3017, 3018, 3022, 3024, 3025, 3031, 3032, 3046,
    3067, 3072, 3085, 3086, 3089, 3090, 3113, 3114, 3130, 3132, 3141,
    3142, 3145, 3146, 3150, 3157, 3159, 3160, 3163, 3164, 3166, 3168,
    3172, 3174, 3184, 3191, 3213, 3214, 3217, 3218, 3241, 3242, 3252,
    3253, 3258, 3260, 3269, 3270, 3273, 3274, 3278, 3285, 3287, 3292,
    3295, 3296, 3300, 3302, 3312, 3313, 3316, 3328, 3341, 3342, 3345,
    3346, 3397, 3398, 3401, 3402, 3408, 3412, 3428, 3430, 3456, 3457,
    3460, 3461, 3479, 3482, 3506, 3507, 3516, 3517, 3518, 3520, 3527,
    3530, 3531, 3535, 3541, 3542, 3543, 3544, 3552, 3558, 3568, 3570,
    3573, 3585, 3643, 3647, 3676, 3713, 3715, 3716, 3717, 3718, 3723,
    3724, 3748, 3749, 3750, 3751, 3774, 3776, 3781, 3782, 3783, 3784,
    3791, 3792, 3802, 3804, 3808, 3840, 3912, 3913, 3949, 3953, 3992,
    3993, 4029, 4030, 4045, 4046, 4059, 4096, 4294, 4295, 4296, 4301,
    4302, 4304, 4681, 4682, 4686, 4688, 4695, 4696, 4697, 4698, 4702,
    4704, 4745, 4746, 4750, 4752, 4785, 4786, 4790, 4792, 4799, 4800,
    4801, 4802, 4806, 4808, 4823, 4824, 4881, 4882, 4886, 4888, 4955,
    4957, 4989, 4992, 5018, 5024, 5110, 5112, 5118, 5120, 5760, 5761,
    5789, 5792, 5881, 5888, 5910, 5919, 5943, 5952, 5972, 5984, 5997,
    5998, 6001, 6002, 6004, 6016, 6110, 6112, 6122, 6128, 6138, 6144,
    6158, 6159, 6170, 6176, 6265, 6272, 6315, 6320, 6390, 6400, 6431,
    6432, 6444, 6448, 6460, 6464, 6465, 6468, 6510, 6512, 6517, 6528,
    6572, 6576, 6602, 6608, 6619, 6622, 6684, 6686, 6751, 6752, 6781,
    6783, 6794, 6800, 6810, 6816, 6830, 6832, 6878, 6880, 6892, 6912,
    6989, 6990, 7156, 7164, 7224, 7227, 7242, 7245, 7307, 7312, 7355,
    7357, 7368, 7376, 7419, 7424, 7958, 7960, 7966, 7968, 8006, 8008,
    8014, 8016, 8024, 8025, 8026, 8027, 8028, 8029, 8030, 8031, 8062,
    8064, 8117, 8118, 8133, 8134, 8148, 8150, 8156, 8157, 8176, 8178,
    8181, 8182, 8191, 8208, 8232, 8240, 8287, 8304, 8306, 8308, 8335,
    8336, 8349, 8352, 8386, 8400, 8433, 8448, 8588, 8592, 9258, 9280,
    9291, 9312, 11124, 11126, 11508, 11513, 11558, 11559, 11560, 11565,
    11566, 11568, 11624, 11631, 11633, 11647, 11671, 11680, 11687, 11688,
    11695, 11696, 11703, 11704, 11711, 11712, 11719, 11720, 11727, 11728,
    11735, 11736, 11743, 11744, 11870, 11904, 11930, 11931, 12020, 12032,
    12246, 12272, 12288, 12289, 12352, 12353, 12439, 12441, 12544, 12549,
    12592, 12593, 12687, 12688, 12774, 12783, 12831, 12832, 42125, 42128,
    42183, 42192, 42540, 42560, 42744, 42752, 42973, 42993, 43053, 43056,
    43066, 43072, 43128, 43136, 43206, 43214, 43226, 43232, 43348, 43359,
    43389, 43392, 43470, 43471, 43482, 43486, 43519, 43520, 43575, 43584,
    43598, 43600, 43610, 43612, 43715, 43739, 43767, 43777, 43783, 43785,
    43791, 43793, 43799, 43808, 43815, 43816, 43823, 43824, 43884, 43888,
    44014, 44016, 44026, 44032, 55204, 55216, 55239, 55243, 55292, 63744,
    64110, 64112, 64218, 64256, 64263, 64275, 64280, 64285, 64311, 64312,
    64317, 64318, 64319, 64320, 64322, 64323, 64325, 64326, 64976, 65008,
    65050, 65056, 65107, 65108, 65127, 65128, 65132, 65136, 65141, 65142,
    65277, 65281, 65471, 65474, 65480, 65482, 65488, 65490, 65496, 65498,
    65501, 65504, 65511, 65512, 65519, 65532, 65534, 65536, 65548, 65549,
    65575, 65576, 65595, 65596, 65598, 65599, 65614, 65616, 65630, 65664,
    65787, 65792, 65795, 65799, 65844, 65847, 65935, 65936, 65949, 65952,
    65953, 66000, 66046, 66176, 66205, 66208, 66257, 66272, 66300, 66304,
    66340, 66349, 66379, 66384, 66427, 66432, 66462, 66463, 66500, 66504,
    66518, 66560, 66718, 66720, 66730, 66736, 66772, 66776, 66812, 66816,
    66856, 66864, 66916, 66927, 66939, 66940, 66955, 66956, 66963, 66964,
    66966, 66967, 66978, 66979, 66994, 66995, 67002, 67003, 67005, 67008,
    67060, 67072, 67383, 67392, 67414, 67424, 67432, 67456, 67462, 67463,
    67505, 67506, 67515, 67584, 67590, 67592, 67593, 67594, 67638, 67639,
    67641, 67644, 67645, 67647, 67670, 67671, 67743, 67751, 67760, 67808,
    67827, 67828, 67830, 67835, 67868, 67871, 67898, 67903, 67930, 67968,
    68024, 68028, 68048, 68050, 68100, 68101, 68103, 68108, 68116, 68117,
    68120, 68121, 68150, 68152, 68155, 68159, 68169, 68176, 68185, 68192,
    68256, 68288, 68327, 68331, 68343, 68352, 68406, 68409, 68438, 68440,
    68467, 68472, 68498, 68505, 68509, 68521, 68528, 68608, 68681, 68736,
    68787, 68800, 68851, 68858, 68904, 68912, 68922, 68928, 68966, 68969,
    68998, 69006, 69008, 69216, 69247, 69248, 69290, 69291, 69294, 69296,
    69298, 69314, 69320, 69328, 69337, 69370, 69416, 69424, 69466, 69488,
    69514, 69552, 69580, 69600, 69623, 69632, 69710, 69714, 69750, 69759,
    69821, 69822, 69827, 69840, 69865, 69872, 69882, 69888, 69941, 69942,
    69960, 69968, 70007, 70016, 70112, 70113, 70133, 70144, 70162, 70163,
    70210, 70272, 70279, 70280, 70281, 70282, 70286, 70287, 70302, 70303,
    70314, 70320, 70379, 70384, 70394, 70400, 70404, 70405, 70413, 70415,
    70417, 70419, 70441, 70442, 70449, 70450, 70452, 70453, 70458, 70459,
    70469, 70471, 70473, 70475, 70478, 70480, 70481, 70487, 70488, 70493,
    70500, 70502, 70509, 70512, 70517, 70528, 70538, 70539, 70540, 70542,
    70543, 70544, 70582, 70583, 70593, 70594, 70595, 70597, 70598, 70599,
    70603, 70604, 70614, 70615, 70617, 70625, 70627, 70656, 70748, 70749,
    70754, 70784, 70856, 70864, 70874, 71040, 71094, 71096, 71134, 71168,
    71237, 71248, 71258, 71264, 71277, 71296, 71354, 71360, 71370, 71376,
    71396, 71424, 71451, 71453, 71468, 71472, 71495, 71680, 71740, 71840,
    71923, 71935, 71943, 71945, 71946, 71948, 71956, 71957, 71959, 71960,
    71990, 71991, 71993, 71995, 72007, 72016, 72026, 72096, 72104, 72106,
    72152, 72154, 72165, 72192, 72264, 72272, 72355, 72368, 72441, 72448,
    72458, 72544, 72552, 72640, 72674, 72688, 72698, 72704, 72713, 72714,
    72759, 72760, 72774, 72784, 72813, 72816, 72848, 72850, 72872, 72873,
    72887, 72960, 72967, 72968, 72970, 72971, 73015, 73018, 73019, 73020,
    73022, 73023, 73032, 73040, 73050, 73056, 73062, 73063, 73065, 73066,
    73103, 73104, 73106, 73107, 73113, 73120, 73130, 73136, 73180, 73184,
    73194, 73440, 73465, 73472, 73489, 73490, 73531, 73534, 73563, 73648,
    73649, 73664, 73714, 73727, 74650, 74752, 74863, 74864, 74869, 74880,
    75076, 77712, 77811, 77824, 78896, 78912, 78934, 78944, 82939, 82944,
    83527, 90368, 90426, 92160, 92729, 92736, 92767, 92768, 92778, 92782,
    92863, 92864, 92874, 92880, 92910, 92912, 92918, 92928, 92998, 93008,
    93018, 93019, 93026, 93027, 93048, 93053, 93072, 93504, 93562, 93760,
    93851, 93856, 93881, 93883, 93908, 93952, 94027, 94031, 94088, 94095,
    94112, 94176, 94181, 94192, 94199, 94208, 101590, 101631, 101663,
    101760, 101875, 110576, 110580, 110581, 110588, 110589, 110591,
    110592, 110883, 110898, 110899, 110928, 110931, 110933, 110934,
    110948, 110952, 110960, 111356, 113664, 113771, 113776, 113789,
    113792, 113801, 113808, 113818, 113820, 113824, 117760, 118013,
    118016, 118452, 118458, 118481, 118496, 118513, 118528, 118574,
    118576, 118599, 118608, 118724, 118784, 119030, 119040, 119079,
    119081, 119155, 119163, 119275, 119296, 119366, 119488, 119508,
    119520, 119540, 119552, 119639, 119648, 119673, 119808, 119893,
    119894, 119965, 119966, 119968, 119970, 119971, 119973, 119975,
    119977, 119981, 119982, 119994, 119995, 119996, 119997, 120004,
    120005, 120070, 120071, 120075, 120077, 120085, 120086, 120093,
    120094, 120122, 120123, 120127, 120128, 120133, 120134, 120135,
    120138, 120145, 120146, 120486, 120488, 120780, 120782, 121484,
    121499, 121504, 121505, 121520, 122624, 122655, 122661, 122667,
    122880, 122887, 122888, 122905, 122907, 122914, 122915, 122917,
    122918, 122923, 122928, 122990, 123023, 123024, 123136, 123181,
    123184, 123198, 123200, 123210, 123214, 123216, 123536, 123567,
    123584, 123642, 123647, 123648, 124112, 124154, 124368, 124411,
    124415, 124416, 124608, 124639, 124640, 124662, 124670, 124672,
    124896, 124903, 124904, 124908, 124909, 124911, 124912, 124927,
    124928, 125125, 125127, 125143, 125184, 125260, 125264, 125274,
    125278, 125280, 126065, 126133, 126209, 126270, 126464, 126468,
    126469, 126496, 126497, 126499, 126500, 126501, 126503, 126504,
    126505, 126515, 126516, 126520, 126521, 126522, 126523, 126524,
    126530, 126531, 126535, 126536, 126537, 126538, 126539, 126540,
    126541, 126544, 126545, 126547, 126548, 126549, 126551, 126552,
    126553, 126554, 126555, 126556, 126557, 126558, 126559, 126560,
    126561, 126563, 126564, 126565, 126567, 126571, 126572, 126579,
    126580, 126584, 126585, 126589, 126590, 126591, 126592, 126602,
    126603, 126620, 126625, 126628, 126629, 126634, 126635, 126652,
    126704, 126706, 126976, 127020, 127024, 127124, 127136, 127151,
    127153, 127168, 127169, 127184, 127185, 127222, 127232, 127406,
    127462, 127491, 127504, 127548, 127552, 127561, 127568, 127570,
    127584, 127590, 127744, 128729, 128732, 128749, 128752, 128765,
    128768, 128986, 128992, 129004, 129008, 129009, 129024, 129036,
    129040, 129096, 129104, 129114, 129120, 129160, 129168, 129198,
    129200, 129212, 129216, 129218, 129232, 129241, 129280, 129624,
    129632, 129646, 129648, 129661, 129664, 129675, 129678, 129735,
    129736, 129737, 129741, 129757, 129759, 129771, 129775, 129785,
    129792, 129939, 129940, 130043, 131072, 173792, 173824, 178206,
    178208, 183982, 183984, 191457, 191472, 192094, 194560, 195102,
    196608, 201547, 201552, 210042, 917760, 918000, 1114112,
)


@c_abi_export("pcc_codepoint_printable")
def _repr_codepoint_printable(cp: int) -> int:
    """CPython's str.isprintable() for one code point (see the table above)."""
    table = global_addr("pcc_unicode_nonprintable_ranges")
    lo: int = 0
    hi: int = 742
    found: int = 0
    while lo < hi and found == 0:
        mid: int = (lo + hi) // 2
        if cp < load_i32(table, mid * 8):
            hi = mid
        elif cp >= load_i32(table, mid * 8 + 4):
            lo = mid + 1
        else:
            found = 1
    return 1 - found


def _repr_quote(src, byte_len: int) -> int:
    # CPython's unicode_repr / bytes_repr: single quotes unless the text has
    # a single quote and no double quote.  ("{'a': 1}" used to print as
    # '{\'a\': 1}'.)
    squote: int = 0
    dquote: int = 0
    i: int = 0
    while i < byte_len:
        c: int = _load_u8(src, i)
        if c == 39:
            squote = 1
        elif c == 34:
            dquote = 1
        i = i + 1
    if squote != 0 and dquote == 0:
        return 34
    return 39


def _obj_repr_str(o, escape_non_ascii: int):
    byte_len: int = load_i64(o, 16)
    src = ptr_add(o, 40)
    quote: int = _repr_quote(src, byte_len)
    # Worst case: every byte a 4-byte \xHH escape, or a 10-byte \UHHHHHHHH
    # escape per 4-byte character under ascii().
    out_len: int = 2 + byte_len * 4
    if escape_non_ascii != 0:
        out_len = 2 + byte_len * 10
    buf = py_mem_alloc(out_len + 1)
    if ptr_is_null(buf):
        return null()
    pos: int = 0
    store_i8(buf, pos, quote)
    pos = pos + 1
    i: int = 0
    while i < byte_len:
        c2: int = _load_u8(src, i)
        if c2 == 92:
            store_i8(buf, pos, 92)
            pos = pos + 1
            store_i8(buf, pos, 92)
            pos = pos + 1
            i = i + 1
        elif c2 == quote:
            store_i8(buf, pos, 92)
            pos = pos + 1
            store_i8(buf, pos, quote)
            pos = pos + 1
            i = i + 1
        elif c2 == 10:
            store_i8(buf, pos, 92)
            pos = pos + 1
            store_i8(buf, pos, 110)
            pos = pos + 1
            i = i + 1
        elif c2 == 13:
            store_i8(buf, pos, 92)
            pos = pos + 1
            store_i8(buf, pos, 114)
            pos = pos + 1
            i = i + 1
        elif c2 == 9:
            store_i8(buf, pos, 92)
            pos = pos + 1
            store_i8(buf, pos, 116)
            pos = pos + 1
            i = i + 1
        elif c2 < 32 or c2 == 127:
            # Control characters escape in repr() too, not only in ascii().
            pos = _append_hex_escape(buf, pos, 120, c2, 2)
            i = i + 1
        elif c2 >= 128:
            # repr() escapes the code points str.isprintable() rejects
            # (lone surrogates, C1 controls, format characters, separators,
            # unassigned); ascii() escapes every non-ASCII code point.
            cp: int = c2
            next_i: int = i + 1
            if (
                (c2 & 224) == 192
                and i + 1 < byte_len
                and (_load_u8(src, i + 1) & 192) == 128
            ):
                cp = ((c2 & 31) << 6) | (_load_u8(src, i + 1) & 63)
                next_i = i + 2
            elif (
                (c2 & 240) == 224
                and i + 2 < byte_len
                and (_load_u8(src, i + 1) & 192) == 128
                and (_load_u8(src, i + 2) & 192) == 128
            ):
                cp = (
                    ((c2 & 15) << 12)
                    | ((_load_u8(src, i + 1) & 63) << 6)
                    | (_load_u8(src, i + 2) & 63)
                )
                next_i = i + 3
            elif (
                (c2 & 248) == 240
                and i + 3 < byte_len
                and (_load_u8(src, i + 1) & 192) == 128
                and (_load_u8(src, i + 2) & 192) == 128
                and (_load_u8(src, i + 3) & 192) == 128
            ):
                cp = (
                    ((c2 & 7) << 18)
                    | ((_load_u8(src, i + 1) & 63) << 12)
                    | ((_load_u8(src, i + 2) & 63) << 6)
                    | (_load_u8(src, i + 3) & 63)
                )
                next_i = i + 4
            if escape_non_ascii == 0 and _repr_codepoint_printable(cp) != 0:
                while i < next_i:
                    store_i8(buf, pos, _load_u8(src, i))
                    pos = pos + 1
                    i = i + 1
            elif cp <= 255:
                pos = _append_hex_escape(buf, pos, 120, cp, 2)
            elif cp <= 65535:
                pos = _append_hex_escape(buf, pos, 117, cp, 4)
            else:
                pos = _append_hex_escape(buf, pos, 85, cp, 8)
            i = next_i
        else:
            store_i8(buf, pos, c2)
            pos = pos + 1
            i = i + 1
    store_i8(buf, pos, quote)
    pos = pos + 1
    store_i8(buf, pos, 0)
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


def _str_lit1(b0: int):
    buf = py_mem_alloc(2)
    store_i8(buf, 0, b0)
    store_i8(buf, 1, 0)
    out = py_str_new(buf, 1)
    py_mem_free(buf)
    return out


def _bool_text(value):
    # Both spellings are immortal Python literals. A NEW reference to one
    # of them needs neither an allocation nor a refcount update.
    if ptr_eq(value, global_load_ptr("py_True")):
        return "True"
    return "False"


def _cat_take(acc, piece):
    # acc and piece are both owned; concat, release both, return new owned str.
    out = py_str_concat(acc, piece)
    py_decref(acc)
    py_decref(piece)
    return out


def _is_container_tag(tag: int) -> int:
    """Whether _format_container makes the repr, which is NULL after an
    exception in one of the elements."""
    return 1 if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or tag == PY_TYPE_SET else 0


def _elem_repr(item):
    """The repr of an item that the container and the caller hold: NEW, or
    NULL with an exception. An unsupported type renders as '?'."""
    tag: int = 0 if ptr_is_null(item) else _type_of(item)
    if _is_container_tag(tag) != 0:
        if py_stack_exhausted(cstr(" while getting the repr of an object")) != 0:
            return null()
        # Its repr is not in progress if these two are all the references.
        fresh: int = 1 if load_i64(item, PYOBJECTHEADER_REFCOUNT_OFFSET) == 2 else 0
        return _format_container(item, tag, fresh)
    r = py_obj_repr(item)
    if ptr_is_null(r) and py_err_occurred() == 0:
        return _str_lit1(63)  # '?'
    return r


# A container repr builds its text in one growing byte buffer on its stack:
#   [0] data   [8] used bytes   [16] capacity
# Joining each element's repr onto a fresh str copied the text so far for
# every element, which made a long container's repr quadratic.


def _repr_buffer_open(buf) -> None:
    store_ptr(buf, 0, py_mem_alloc(256))
    store_i64(buf, 8, 0)
    store_i64(buf, 16, 256)


def _repr_buffer_add(buf, data, n: int) -> None:
    if n <= 0 or ptr_is_null(load_ptr(buf, 0)) != 0:
        return
    used: int = load_i64(buf, 8)
    capacity: int = load_i64(buf, 16)
    if used + n > capacity:
        while capacity < used + n:
            capacity = capacity * 2
        grown = py_mem_alloc(capacity)
        if ptr_is_null(grown) != 0:
            py_mem_free(load_ptr(buf, 0))
            store_ptr(buf, 0, null())
            return
        memcpy(grown, load_ptr(buf, 0), used)
        py_mem_free(load_ptr(buf, 0))
        store_ptr(buf, 0, grown)
        store_i64(buf, 16, capacity)
    memcpy(ptr_add(load_ptr(buf, 0), used), data, n)
    store_i64(buf, 8, used + n)


def _repr_buffer_take(buf, piece) -> None:
    """Append the text of an owned str, or instance of a subclass, and release it."""
    if ptr_is_null(piece) == 0:
        _repr_buffer_add(buf, py_str_utf8(piece), py_str_byte_len(piece))
        py_decref(piece)


def _repr_buffer_item(buf, item) -> int:
    """Append the repr of an item; 1 with an exception, which ends the repr."""
    piece = _elem_repr(item)
    if ptr_is_null(piece):
        return 1
    _repr_buffer_take(buf, piece)
    return 0


def _repr_buffer_close(buf, failed: int):
    data = load_ptr(buf, 0)
    if ptr_is_null(data) != 0:
        return null()
    out = null()
    if failed == 0:
        out = py_str_new(data, load_i64(buf, 8))
    py_mem_free(data)
    return out


# Py_ReprEnter: the containers whose repr is in progress on this thread, as a
# chain of records on their reprs' stacks:  [0] container   [8] next
# A container met again inside its own repr renders as "[...]", "(...)",
# "{...}" or "set(...)", as in CPython, instead of recursing until the stack
# overflows.
define_thread_local_ptr_null("pcc_tls_repr_in_progress")


def _repr_enter(record, o, fresh: int) -> int:
    """Push ``record`` for ``o`` and return 1, or return 0 when ``o`` is
    already being formatted on this thread. ``fresh`` tells that it is not:
    the chain of a deep value is long."""
    node = null()
    if fresh == 0:
        node = global_load_ptr("pcc_tls_repr_in_progress")
    while ptr_is_null(node) == 0:
        if ptr_eq(load_ptr(node, 0), o) != 0:
            return 0
        node = load_ptr(node, 8)
    store_ptr(record, 0, o)
    store_ptr(record, 8, global_load_ptr("pcc_tls_repr_in_progress"))
    global_store_ptr("pcc_tls_repr_in_progress", record)
    return 1


def _repr_leave(record) -> None:
    global_store_ptr("pcc_tls_repr_in_progress", load_ptr(record, 8))


@c_abi_export("py_repr_enter")
def py_repr_enter(record: c_ptr, o: c_ptr) -> int:
    """_repr_enter for a repr made in another module; ``record`` is 16 bytes."""
    return _repr_enter(record, o, 0)


@c_abi_export("py_repr_leave")
def py_repr_leave(record: c_ptr) -> None:
    _repr_leave(record)


# Py_ReprEnter outlives the call. Its heap records also make up a separate
# list so Py_ReprLeave never frees a caller's stack record.
define_thread_local_ptr_null("pcc_tls_capi_repr")
PyMem_Malloc = extern("PyMem_Malloc", (c_int64,), c_ptr)
PyMem_Free = extern("PyMem_Free", (c_ptr,), c_void)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)


@c_abi_typed_export("Py_ReprEnter", "i32", ("ptr",))
def Py_ReprEnter(o) -> int:
    record = PyMem_Malloc(24)
    if ptr_is_null(record):
        PyErr_NoMemory()
        return -1
    if _repr_enter(record, o, 0) == 0:
        PyMem_Free(record)
        return 1
    py_incref(o)
    store_ptr(record, 16, global_load_ptr("pcc_tls_capi_repr"))
    global_store_ptr("pcc_tls_capi_repr", record)
    return 0


@c_abi_typed_export("Py_ReprLeave", "void", ("ptr",))
def Py_ReprLeave(o) -> None:
    link = global_addr("pcc_tls_capi_repr")
    record = load_ptr(link, 0)
    while not ptr_is_null(record):
        if ptr_eq(load_ptr(record, 0), o):
            active = global_addr("pcc_tls_repr_in_progress")
            while not ptr_eq(load_ptr(active, 0), record):
                if ptr_is_null(load_ptr(active, 0)):
                    return
                active = ptr_add(load_ptr(active, 0), 8)
            store_ptr(active, 0, load_ptr(record, 8))
            store_ptr(link, 0, load_ptr(record, 16))
            PyMem_Free(record)
            py_decref(o)
            return
        link = ptr_add(record, 16)
        record = load_ptr(link, 0)


def _format_list_str(o, fresh: int):
    # An element's __repr__ may change the list: its length and items are
    # read again for every element, and the element is held while formatted.
    record = stack_alloc(16)
    if _repr_enter(record, o, fresh) == 0:
        return py_str_new(cstr("[...]"), 5)
    buf = stack_alloc(24)
    _repr_buffer_open(buf)
    failed: int = 0
    _repr_buffer_add(buf, cstr("["), 1)
    i: int = 0
    while failed == 0 and i < py_list_len(o):
        item = py_list_get(o, i)
        if ptr_is_null(item) == 0:
            if i > 0:
                _repr_buffer_add(buf, cstr(", "), 2)
            failed = _repr_buffer_item(buf, item)
            py_decref(item)
        i = i + 1
    _repr_buffer_add(buf, cstr("]"), 1)
    _repr_leave(record)
    return _repr_buffer_close(buf, failed)


def _format_tuple_str(o, fresh: int):
    n: int = py_tuple_len(o)
    record = stack_alloc(16)
    if _repr_enter(record, o, fresh) == 0:
        return py_str_new(cstr("(...)"), 5)
    buf = stack_alloc(24)
    _repr_buffer_open(buf)
    failed: int = 0
    _repr_buffer_add(buf, cstr("("), 1)
    i: int = 0
    while failed == 0 and i < n:
        if i > 0:
            _repr_buffer_add(buf, cstr(", "), 2)
        item = py_tuple_get(o, i)
        failed = _repr_buffer_item(buf, item)
        if ptr_is_null(item) == 0:
            py_decref(item)
        i = i + 1
    if n == 1:
        _repr_buffer_add(buf, cstr(","), 1)  # trailing ','
    _repr_buffer_add(buf, cstr(")"), 1)
    _repr_leave(record)
    return _repr_buffer_close(buf, failed)


def _format_dict_str(o, fresh: int):
    # PyDictObject: entries ptr @40, entries_used @48.  DictEntry (24 bytes):
    # key @8 (NULL = dead), value @16.  A key's or value's __repr__ may change
    # the dict: the entries are read again for every slot, and the key and
    # value are held while formatted, as CPython's dict repr holds them.
    record = stack_alloc(16)
    if _repr_enter(record, o, fresh) == 0:
        return py_str_new(cstr("{...}"), 5)
    buf = stack_alloc(24)
    _repr_buffer_open(buf)
    failed: int = 0
    _repr_buffer_add(buf, cstr("{"), 1)
    emitted: int = 0
    i: int = 0
    while failed == 0 and i < load_i64(o, 48):
        entry = ptr_add(load_ptr(o, 40), i * 24)
        if ptr_is_null(load_ptr(entry, 8)) == 0:
            key = pcc_gc_load_ptr(o, ptr_add(entry, 8))
            value = pcc_gc_load_ptr(o, ptr_add(entry, 16))
            py_incref(key)
            py_incref(value)
            if emitted > 0:
                _repr_buffer_add(buf, cstr(", "), 2)
            failed = _repr_buffer_item(buf, key)
            if failed == 0:
                _repr_buffer_add(buf, cstr(": "), 2)
                failed = _repr_buffer_item(buf, value)
            py_decref(value)
            py_decref(key)
            emitted = emitted + 1
        i = i + 1
    _repr_buffer_add(buf, cstr("}"), 1)
    _repr_leave(record)
    return _repr_buffer_close(buf, failed)


def _format_set_str(o, fresh: int):
    # PySetObject: size @16, capacity @24, entries ptr @40.
    # SetEntry (16 bytes): key @8 (NULL empty, py_set_dummy tombstone).
    # A frozenset reads frozenset() or frozenset({...}).
    frozen: int = py_set_is_frozen(o)
    if load_i64(o, 16) == 0:
        if frozen != 0:
            return py_str_new(cstr("frozenset()"), 11)
        return py_str_new(cstr("set()"), 5)
    record = stack_alloc(16)
    if _repr_enter(record, o, fresh) == 0:
        if frozen != 0:
            return py_str_new(cstr("frozenset(...)"), 14)
        return py_str_new(cstr("set(...)"), 8)
    buf = stack_alloc(24)
    _repr_buffer_open(buf)
    failed: int = 0
    if frozen != 0:
        _repr_buffer_add(buf, cstr("frozenset({"), 11)
    else:
        _repr_buffer_add(buf, cstr("{"), 1)
    dummy = global_load_ptr("py_set_dummy")
    emitted: int = 0
    i: int = 0
    while failed == 0 and i < load_i64(o, 24):
        slot = ptr_add(load_ptr(o, 40), i * 16 + 8)
        raw = load_ptr(slot, 0)
        if ptr_is_null(raw) == 0 and ptr_eq(raw, dummy) == 0:
            key = pcc_gc_load_ptr(o, slot)
            py_incref(key)
            if emitted > 0:
                _repr_buffer_add(buf, cstr(", "), 2)
            failed = _repr_buffer_item(buf, key)
            py_decref(key)
            emitted = emitted + 1
        i = i + 1
    if frozen != 0:
        _repr_buffer_add(buf, cstr("})"), 2)
    else:
        _repr_buffer_add(buf, cstr("}"), 1)
    _repr_leave(record)
    return _repr_buffer_close(buf, failed)


def _format_container(o, tag: int, fresh: int):
    if tag == PY_TYPE_LIST:
        return _format_list_str(o, fresh)
    if tag == PY_TYPE_TUPLE:
        return _format_tuple_str(o, fresh)
    if tag == PY_TYPE_DICT:
        return _format_dict_str(o, fresh)
    return _format_set_str(o, fresh)


def _format_bytes_str(o):
    # Mirrors py_print_fmt.py::_format_bytes but builds a PyStr.
    n: int = load_i64(o, 16)
    data = _bytes_data(o)
    buf = py_mem_alloc(n * 4 + 8)
    if ptr_is_null(buf):
        return null()
    quote: int = _repr_quote(data, n)
    pos: int = 0
    store_i8(buf, pos, 98)  # 'b'
    pos = pos + 1
    store_i8(buf, pos, quote)
    pos = pos + 1
    i: int = 0
    while i < n:
        c: int = load_i8(data, i) & 255
        if c == 92:  # '\'
            store_i8(buf, pos, 92)
            store_i8(buf, pos + 1, 92)
            pos = pos + 2
        elif c == quote:
            store_i8(buf, pos, 92)
            store_i8(buf, pos + 1, quote)
            pos = pos + 2
        elif c == 10:
            store_i8(buf, pos, 92)
            store_i8(buf, pos + 1, 110)  # \n
            pos = pos + 2
        elif c == 13:
            store_i8(buf, pos, 92)
            store_i8(buf, pos + 1, 114)  # \r
            pos = pos + 2
        elif c == 9:
            store_i8(buf, pos, 92)
            store_i8(buf, pos + 1, 116)  # \t
            pos = pos + 2
        elif c < 32 or c >= 127:
            # bytes repr: only printable ASCII (32..126) raw; control, DEL and
            # all high bytes (>=128) escape as \xNN. (c == 127 missed 128..255,
            # so b'\xcf\x80' printed the raw UTF-8 char.)
            pos = _append_hex_escape(buf, pos, 120, c, 2)  # \xNN
        else:
            store_i8(buf, pos, c)
            pos = pos + 1
        i = i + 1
    store_i8(buf, pos, quote)
    pos = pos + 1
    store_i8(buf, pos, 0)
    out = py_str_new(buf, pos)
    py_mem_free(buf)
    return out


def _format_bytearray_str(o):
    # bytearray repr: bytearray(b'...'). Reuse the bytes inner repr and wrap it
    # in "bytearray(" + ... + ")". py_str_concat builds a new string and leaves
    # its operands borrowed, so each intermediate is decref'd here.
    inner = _format_bytes_str(o)
    if ptr_is_null(inner):
        return null()
    pre = py_str_new(cstr("bytearray("), 10)
    mid = py_str_concat(pre, inner)
    suf = py_str_new(cstr(")"), 1)
    out = py_str_concat(mid, suf)
    py_decref(inner)
    py_decref(pre)
    py_decref(mid)
    py_decref(suf)
    return out


def _float_str(o):
    # str/repr of a float: CPython shortest-round-trip repr via the shared C
    # helper py_float_repr_shortest (handles inf/nan and the trailing ".0"
    # internally). Replaces the old fixed-6-decimal path (py_float_format_fixed
    # + manual trailing-zero strip), which produced "3.333333" for 10/3 rather
    # than CPython's "3.3333333333333335".
    return py_float_repr_shortest(o)


def _format_builtin_str(o, tag: int):
    # Shared str/repr for the builtin non-scalar tags the inline dispatch in
    # py_obj_str / py_obj_repr does not handle directly.  Returns null when the
    # tag is not one of these (caller falls back to user dispatch).
    if tag == PY_TYPE_FLOAT:  # PY_TYPE_FLOAT
        return _float_str(o)
    if tag == PY_TYPE_ELLIPSIS:
        return py_str_new(cstr("Ellipsis"), 8)
    if tag == PY_TYPE_NOTIMPLEMENTED:
        return py_str_new(cstr("NotImplemented"), 14)
    if tag == PY_TYPE_NONE:  # PY_TYPE_NONE
        return py_str_new(cstr("None"), 4)
    if _is_container_tag(tag) != 0:
        return _format_container(o, tag, 0)
    if tag == PY_TYPE_BYTES:  # PY_TYPE_BYTES
        return _format_bytes_str(o)
    if tag == PY_TYPE_BYTEARRAY:  # PY_TYPE_BYTEARRAY
        return _format_bytearray_str(o)
    return null()


def _class_own_str_attr(cls, name):
    """NEW str ``name`` from the class's own namespace, or NULL."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs):
        return null()
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key):
        return null()
    value = py_dict_get(attrs, key)
    py_decref(key)
    if ptr_is_null(value):
        if py_err_occurred() != 0:
            py_clear_exception()
        return null()
    if _type_of(value) != PY_TYPE_STR:
        py_decref(value)
        return null()
    return value


def _str_is(s, text) -> int:
    n: int = strlen(text)
    if py_str_byte_len(s) != n:
        return 0
    data = py_str_utf8(s)
    i: int = 0
    while i < n:
        if load_i8(data, i) != load_i8(text, i):
            return 0
        i = i + 1
    return 1


def _class_display_name(cls):
    """NEW str ``module.qualname`` as type.__repr__ shows it; builtins bare."""
    qual = pcc_class_kept_qualname(cls)
    if ptr_is_null(qual):
        name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        if ptr_is_null(name):
            name = cstr("?")
        qual = py_str_new(name, strlen(name))
        if ptr_is_null(qual):
            return null()
    module = _class_own_str_attr(cls, cstr("__module__"))
    if ptr_is_null(module):
        return qual
    if _str_is(module, cstr("builtins")) != 0:
        py_decref(module)
        return qual
    return _cat_take(_cat_take(module, _str_lit1(46)), qual)  # '.'


@c_abi_export("py_identity_hex")
def _identity_hex(o):
    """NEW str of ``hex(id(o))``."""
    value: int = py_obj_id(o)
    buf = stack_alloc(24)
    pos: int = 23
    store_i8(buf, pos, 0)
    if value == 0:
        pos = pos - 1
        store_i8(buf, pos, 48)
    while value != 0:
        digit: int = value & 15
        value = (value >> 4) & 0x0FFFFFFFFFFFFFFF
        pos = pos - 1
        if digit < 10:
            store_i8(buf, pos, 48 + digit)
        else:
            store_i8(buf, pos, 87 + digit)
    pos = pos - 1
    store_i8(buf, pos, 120)  # 'x'
    pos = pos - 1
    store_i8(buf, pos, 48)  # '0'
    return py_str_new(ptr_add(buf, pos), 23 - pos)


def _module_attr_or_null(o, name):
    """A NEW reference to the module attribute ``name``, or NULL (with no
    exception pending) when it has none."""
    value = py_instance_getattr(o, name)
    if ptr_is_null(value) and py_err_occurred() != 0:
        py_clear_exception()
    return value


def _is_module(o) -> int:
    if is_tagged_int(o):
        return 0
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    return 1 if ptr_eq(
        pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)),
        int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire")),
    ) else 0


def _module_repr(o):
    """CPython's module repr when there is no __spec__ or __loader__
    (importlib's _module_repr): ``<module 'name' from 'file'>``, or
    ``<module 'name'>`` without __file__, the name '?' without __name__."""
    name = _module_attr_or_null(o, cstr("__name__"))
    if ptr_is_null(name):
        name = py_str_new(cstr("?"), 1)
        if ptr_is_null(name):
            return null()
    shown = py_obj_repr(name)
    py_decref(name)
    if ptr_is_null(shown):
        return null()
    out = _cat_take(py_str_new(cstr("<module "), 8), shown)
    filename = _module_attr_or_null(o, cstr("__file__"))
    if not ptr_is_null(filename):
        shown_file = py_obj_repr(filename)
        py_decref(filename)
        if ptr_is_null(shown_file):
            py_decref(out)
            return null()
        out = _cat_take(_cat_take(out, py_str_new(cstr(" from "), 6)), shown_file)
    return _cat_take(out, _str_lit1(62))  # '>'


def _default_object_repr(o, tag: int):
    """CPython's default reprs for objects with no ``__repr__``: classes
    (``<class 'm.C'>``), functions (``<function f at 0x..>``) and
    ``object.__repr__`` (``<m.C object at 0x..>``).  NULL when ``o`` has no
    class to name."""
    if tag == PY_TYPE_CLASS:
        shown = _class_display_name(o)
        if ptr_is_null(shown):
            return null()
        head = py_str_new(cstr("<class '"), 8)
        return _cat_take(_cat_take(head, shown), py_str_new(cstr("'>"), 2))
    if tag == PY_TYPE_FUNC:
        kind: int = py_func_kind(o)
        if kind == 1:
            receiver = pcc_gc_load_ptr(o, ptr_add(o, 80))
            if ptr_is_null(load_ptr(o, 16)) == 0:  # made from a PyMethodDef
                receiver = pcc_gc_load_ptr(o, ptr_add(o, 24))
            if ptr_is_null(receiver) != 0 or _is_module(receiver) != 0:
                head = py_str_new(cstr("<built-in function "), 19)
                head = _cat_take(head, py_func_display_name(o))
                return _cat_take(head, _str_lit1(62))  # '>'
            # <built-in method append of list object at 0x...>
            where = _identity_hex(receiver)
            owner = py_obj_type_name(receiver)
            head = py_str_new(cstr("<built-in method "), 17)
            head = _cat_take(head, py_func_display_name(o))
            head = _cat_take(head, py_str_new(cstr(" of "), 4))
            head = _cat_take(head, owner)
            head = _cat_take(head, py_str_new(cstr(" object at "), 11))
            return _cat_take(_cat_take(head, where), _str_lit1(62))  # '>'
        type_tag: int = py_func_type_tag(o)
        if type_tag == -7 or type_tag == -9:
            # <method 'append' of 'list' objects>
            head = null()
            if type_tag == -7:
                head = py_str_new(cstr("<slot wrapper '"), 15)
            else:
                head = py_str_new(cstr("<method '"), 9)
            head = _cat_take(head, py_func_display_name(o))
            owner_class = py_member_owner(o)
            if ptr_eq(owner_class, global_load_ptr("py_object_root_cache")) != 0:
                # descr_repr and wrapperdescr_repr leave object out.
                owner_class = null()
            if ptr_is_null(owner_class) == 0:
                head = _cat_take(head, py_str_new(cstr("' of '"), 6))
                head = _cat_take(head, py_obj_getattr(owner_class, cstr("__name__")))
                return _cat_take(head, py_str_new(cstr("' objects>"), 10))
            return _cat_take(head, py_str_new(cstr("'>"), 2))
        if type_tag == -4 or type_tag == -8:
            # <built-in method upper of str object at 0x...>
            receiver = pcc_gc_load_ptr(o, ptr_add(o, 80))
            if ptr_is_null(receiver) != 0:
                head = py_str_new(cstr("<built-in method "), 17)
                head = _cat_take(head, py_func_display_name(o))
                return _cat_take(head, _str_lit1(62))  # '>'
            where = _identity_hex(receiver)
            head = null()
            function = py_bound_method_function(o)
            name = py_func_display_name(function)
            py_decref(function)
            if type_tag == -8:
                head = py_str_new(cstr("<method-wrapper '"), 17)
                name = _cat_take(name, py_str_new(cstr("'"), 1))
            else:
                head = py_str_new(cstr("<built-in method "), 17)
            head = _cat_take(head, name)
            head = _cat_take(head, py_str_new(cstr(" of "), 4))
            head = _cat_take(head, py_obj_type_name(receiver))
            head = _cat_take(head, py_str_new(cstr(" object at "), 11))
            return _cat_take(_cat_take(head, where), _str_lit1(62))  # '>'
        if kind == 2:
            # <bound method Cls.method of repr(self)>
            function = py_bound_method_function(o)
            name = null()
            if ptr_is_null(function) != 0:
                name = py_func_display_name(o)
            else:
                name = py_func_display_name(function)
                py_decref(function)
            shown = py_obj_repr(pcc_gc_load_ptr(o, ptr_add(o, 80)))
            if ptr_is_null(shown) != 0:
                py_decref(name)
                return null()
            head = py_str_new(cstr("<bound method "), 14)
            head = _cat_take(head, name)
            head = _cat_take(head, py_str_new(cstr(" of "), 4))
            head = _cat_take(head, shown)
            return _cat_take(head, _str_lit1(62))  # '>'
        head = py_str_new(cstr("<function "), 10)
        head = _cat_take(head, py_func_display_name(o))
        head = _cat_take(head, py_str_new(cstr(" at "), 4))
        return _cat_take(_cat_take(head, _identity_hex(o)), _str_lit1(62))  # '>'
    if tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD:
        # <staticmethod(<function f at 0x...>)>, <classmethod(...)>
        offset: int = PYSTATICMETHODOBJECT_FUNC_OFFSET
        head = null()
        if tag == PY_TYPE_CLASSMETHOD:
            offset = PYCLASSMETHODOBJECT_FUNC_OFFSET
            head = py_str_new(cstr("<classmethod("), 13)
        else:
            head = py_str_new(cstr("<staticmethod("), 14)
        shown = py_obj_repr(pcc_gc_load_ptr(o, ptr_add(o, offset)))
        if ptr_is_null(shown) != 0:
            py_decref(head)
            return null()
        return _cat_take(_cat_take(head, shown), py_str_new(cstr(")>"), 2))
    if tag == PY_TYPE_MEMORYVIEW:
        head = py_str_new(cstr("<memory at "), 11)
        if py_memoryview_released(o) != 0:
            py_decref(head)
            head = py_str_new(cstr("<released memory at "), 20)
        return _cat_take(_cat_take(head, _identity_hex(o)), _str_lit1(62))  # '>'
    if tag == PY_TYPE_GEN or tag == PY_TYPE_COROUTINE:
        # A coroutine has the C string of its __qualname__ in word 16.
        qualname = py_gen_qualname(o) if tag == PY_TYPE_GEN else load_ptr(o, 16)
        if ptr_is_null(qualname) == 0:
            # <generator object outer.<locals>.gen at 0x...>
            head = py_str_new(cstr("<generator object "), 18)
            if tag == PY_TYPE_COROUTINE:
                py_decref(head)
                head = py_str_new(cstr("<coroutine object "), 18)
            head = _cat_take(head, py_str_new(qualname, strlen(qualname)))
            head = _cat_take(head, py_str_new(cstr(" at "), 4))
            return _cat_take(_cat_take(head, _identity_hex(o)), _str_lit1(62))  # '>'
    if tag == PY_TYPE_COROUTINE and ptr_is_null(load_ptr(o, 16)) == 0:
        qualname = load_ptr(o, 16)
        head = _cat_take(py_str_new(cstr("<coroutine object "), 18), py_str_new(qualname, strlen(qualname)))
        head = _cat_take(head, py_str_new(cstr(" at "), 4))
        return _cat_take(_cat_take(head, _identity_hex(o)), _str_lit1(62))  # '>'
    shown = null()
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # A C-extension object's type is a PyTypeObject, not a pcc class:
        # name it by its __module__ and __qualname__, as CPython does.
        shown = pcc_capi_cext_object_type_name(o)
    else:
        cls = null()
        if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
            cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls):
            # A builtin value (``object.__repr__(3)``): its type's name,
            # with no module, since a builtin type's module is builtins.
            shown = py_obj_type_name(o)
        else:
            shown = _class_display_name(cls)
    if ptr_is_null(shown):
        return null()
    out = _cat_take(_str_lit1(60), shown)  # '<'
    out = _cat_take(out, py_str_new(cstr(" object at "), 11))
    return _cat_take(_cat_take(out, _identity_hex(o)), _str_lit1(62))  # '>'


def _attribute_text(o, name, quoted: int):
    """NEW text of the attribute ``name``, or NULL with an error."""
    value = py_obj_getattr(o, name)
    if ptr_is_null(value) != 0:
        return null()
    text = py_obj_repr(value) if quoted != 0 else py_obj_str(value)
    py_decref(value)
    return text


def _frame_repr(o):
    """``<frame at 0x..., file 'a.py', line 3, code f>``"""
    code = py_obj_getattr(o, cstr("f_code"))
    if ptr_is_null(code) != 0:
        return null()
    file = _attribute_text(code, cstr("co_filename"), 1)
    name = _attribute_text(code, cstr("co_name"), 0)
    py_decref(code)
    line = _attribute_text(o, cstr("f_lineno"), 1)
    if ptr_is_null(file) != 0 or ptr_is_null(name) != 0 or ptr_is_null(line) != 0:
        py_decref(file)
        py_decref(name)
        py_decref(line)
        return null()
    out = _cat_take(py_str_new(cstr("<frame at "), 10), _identity_hex(o))
    out = _cat_take(_cat_take(out, py_str_new(cstr(", file "), 7)), file)
    out = _cat_take(_cat_take(out, py_str_new(cstr(", line "), 7)), line)
    out = _cat_take(_cat_take(out, py_str_new(cstr(", code "), 7)), name)
    return _cat_take(out, _str_lit1(62))  # '>'


@c_abi_export("py_obj_default_repr")
def py_obj_default_repr(o):
    """``object.__repr__(o)``: the default repr, never a user ``__repr__``."""
    if ptr_is_null(o):
        return null()
    return _default_object_repr(o, _type_of(o))


def _joined_text(text, piece):
    """``text`` + ``piece``, both str references it takes over; NULL ones
    (an error is set) give NULL."""
    out = null()
    if not ptr_is_null(text) and not ptr_is_null(piece):
        out = py_str_concat(text, piece)
    py_decref(text)
    py_decref(piece)
    return out


def _is_syntax_error(o) -> int:
    cls = py_exc_builtin_class_if_made(49)  # PY_EXC_SYNTAXERROR
    if ptr_is_null(cls):
        return 0
    return py_exc_matches(o, cls)


def _syntax_error_str(o):
    """SyntaxError.__str__: its msg, with the file's base name and the line
    when it has them."""
    msg = py_obj_getattr(o, cstr("msg"))
    text = py_obj_str(msg)
    py_decref(msg)
    filename = py_obj_getattr(o, cstr("filename"))
    lineno = py_obj_getattr(o, cstr("lineno"))
    has_file: int = 0
    has_line: int = 0
    if not ptr_is_null(filename) and _type_of(filename) == PY_TYPE_STR:
        has_file = 1
    if not ptr_is_null(lineno) and _type_of(lineno) == PY_TYPE_INT:
        has_line = 1
    if has_file != 0:
        data = py_str_utf8(filename)
        count: int = py_str_byte_len(filename)
        start: int = count
        separator: int = 92 if load_i8(target_sys_platform(), 0) == 119 else 47
        while start > 0 and load_i8(data, start - 1) != separator:
            start = start - 1
        text = _joined_text(text, py_str_new(cstr(" ("), 2))
        text = _joined_text(text, py_str_new(ptr_add(data, start), count - start))
    if has_line != 0:
        text = _joined_text(text, py_str_new(cstr(", line "), 7) if has_file != 0 else py_str_new(cstr(" (line "), 7))
        text = _joined_text(text, py_obj_str(lineno))
    if has_file != 0 or has_line != 0:
        text = _joined_text(text, py_str_new(cstr(")"), 1))
    py_decref(filename)
    py_decref(lineno)
    return text


@c_abi_export("py_exc_base_str")
def py_exc_base_str(o, key_error: int):
    """BaseException.__str__ (``key_error`` 0) or KeyError.__str__ (1).

    From ``args``: "" for none, the item's str (KeyError: its repr) for one,
    the tuple's str otherwise. No user __str__ is consulted.
    """
    if ptr_is_null(o):
        return null()
    o = o
    if _type_of(o) == PY_TYPE_EXC:
        args = py_exc_get_args(o)
    else:
        args = _exception_instance_args(o)
    if ptr_is_null(args):
        if py_err_occurred() != 0:
            py_clear_exception()
        return py_str_new(cstr(""), 0)
    text = null()
    if _type_of(args) == PY_TYPE_TUPLE:  # PY_TYPE_TUPLE
        n: int = py_tuple_len(args)
        if n == 0:
            text = py_str_new(cstr(""), 0)
        elif n == 1:
            item = py_tuple_get(args, 0)
            if key_error != 0:
                text = py_obj_repr(item)
            else:
                text = py_obj_str(item)
            py_decref(item)
        else:
            text = py_obj_repr(args)
    else:
        text = py_obj_str(args)
    py_decref(args)
    return text


@c_abi_export("py_exc_family_str")
def py_exc_family_str(o, exception_family: int):
    """``E.__str__(o)`` of the builtin exception class with tag ``exception_family`` that
    defines one: 0 BaseException, 4 KeyError, 14 OSError, 20 ImportError,
    49 SyntaxError or 58 to 60 the unicode errors. No __str__ of the program is consulted."""
    if exception_family == 14:
        state = py_exc_state(o)
        if ptr_is_null(state) == 0 and (load_i32(state, 12) & PY_FLAG_EXC_OS_PAYLOAD) != 0:
            return py_os_error_format(state, 0)
    elif exception_family == 20:
        message = py_exc_member_value(o, cstr("msg"), 20)
        if ptr_is_null(message) == 0:
            if _type_of(message) == PY_TYPE_STR:
                return message
            py_decref(message)
    elif exception_family == 49:
        return _syntax_error_str(o)
    elif exception_family >= 58:
        state = py_exc_state(o)
        if ptr_is_null(state) != 0 or (load_i32(state, 12) & PY_FLAG_EXC_UNICODE_PAYLOAD) == 0:
            return py_str_new(cstr(""), 0)
        return py_unicode_error_format(state, 0)
    return py_exc_base_str(o, 1 if exception_family == 4 else 0)


def _is_unicode_error_with_fields(o) -> int:
    """Whether builtin exception object ``o`` is a unicode error whose
    __init__ sets fields."""
    base = py_exc_builtin_class_if_made(57)  # PY_EXC_UNICODEERROR
    if ptr_is_null(base) != 0 or py_exc_matches(o, base) == 0:
        return 0
    return 1 if py_exc_member_family(o) >= 58 else 0


@c_abi_export("py_exc_family_repr")
def py_exc_family_repr(o, exception_family: int):
    """``E.__repr__(o)`` of the builtin exception class with tag ``exception_family``:
    ImportError's (20) shows its name and path, BaseException's (0) does
    not. No __repr__ of the program is consulted."""
    if ptr_is_null(o):
        return null()
    if _type_of(o) == PY_TYPE_EXC:
        return py_exc_repr(o) if exception_family == 20 else py_exc_plain_repr(o)
    if exception_family == 20:
        return _exception_instance_repr(o)
    return _exception_instance_base_repr(o)


def _exception_instance_repr(o):
    """BaseException.__repr__ (ImportError's, for one) for a user exception
    subclass instance with no __repr__."""
    return py_exc_repr_members(o, _exception_instance_base_repr(o))


def _exception_instance_args(o):
    """``o.args`` of an exception that is no builtin exception object, NEW."""
    if ptr_is_null(pcc_capi_exception_type(o)) == 0:
        return py_obj_getattr(o, cstr("args"))
    return py_instance_getattr(o, cstr("args"))


def _after_last_dot(name):
    start = name
    index: int = 0
    while ptr_is_null(name) == 0 and load_i8(name, index) != 0:
        if load_i8(name, index) == 46:
            start = ptr_add(name, index + 1)
        index = index + 1
    return start


def _exception_instance_base_repr(o):
    """BaseException.__repr__ for a user exception subclass instance: the
    class name, then repr(args[0]) in parentheses for one argument, else
    repr(args)."""
    type_obj = pcc_capi_exception_type(o)
    if ptr_is_null(type_obj) == 0:
        name = _after_last_dot(load_ptr(type_obj, 32))  # tp_name
    else:
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls):
            return null()
        name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    if ptr_is_null(name):
        name = cstr("?")
    head = py_str_new(name, strlen(name))
    args = _exception_instance_args(o)
    if ptr_is_null(args):
        if py_err_occurred() != 0:
            py_clear_exception()
        return _cat_take(head, py_str_new(cstr("()"), 2))
    if _type_of(args) == PY_TYPE_TUPLE and py_tuple_len(args) != 1:
        body = py_obj_repr(args)
        py_decref(args)
        return _cat_take(head, body)
    shown = args
    if _type_of(args) == PY_TYPE_TUPLE:
        shown = py_tuple_get(args, 0)
        py_decref(args)
    body = py_obj_repr(shown)
    py_decref(shown)
    out = _cat_take(head, _str_lit1(40))  # '('
    return _cat_take(_cat_take(out, body), _str_lit1(41))  # ')'


def _slice_repr(o):
    """``slice(start, stop, step)`` with each part's repr, as in CPython."""
    out = py_str_new(cstr("slice("), 6)
    index: int = 0
    while index < 3 and ptr_is_null(out) == 0:
        name = cstr("start")
        if index == 1:
            name = cstr("stop")
        elif index == 2:
            name = cstr("step")
        part = py_instance_getattr(o, name)
        if ptr_is_null(part):
            py_decref(out)
            return null()
        text = py_obj_repr(part)
        py_decref(part)
        if ptr_is_null(text):
            py_decref(out)
            return null()
        if index > 0:
            out = _cat_take(out, py_str_new(cstr(", "), 2))
        if ptr_is_null(out):
            py_decref(text)
            return null()
        out = _cat_take(out, text)
        index = index + 1
    if ptr_is_null(out):
        return null()
    return _cat_take(out, py_str_new(cstr(")"), 1))


@c_abi_export("py_obj_repr")
def py_obj_repr(o):
    if ptr_is_null(o):
        return null()
    tag: int = _type_of(o)
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        return _obj_repr_str(o, 0)
    if tag == PY_TYPE_BOOL:
        return _bool_text(o)
    if tag == PY_TYPE_NONE or tag == PY_TYPE_INT:
        return py_obj_str(o)
    if py_stack_exhausted(cstr(" while getting the repr of an object")) != 0:
        return null()
    if pcc_capi_is_cext_type_tag(tag) != 0:
        cext = pcc_capi_cext_object_repr(o)
        if ptr_is_null(cext) == 0 or py_err_occurred() != 0:
            return cext
        return _default_object_repr(o, tag)
    built = _format_builtin_str(o, tag)
    if not ptr_is_null(built) or _is_container_tag(tag) != 0:
        return built
    if tag == PY_TYPE_EXC:  # PY_TYPE_EXC
        # repr(exc) == ClassName(repr(arg)); see py_format_runtime.py.
        return py_exc_repr(o)
    if tag == PY_TYPE_COMPLEX:  # PY_TYPE_COMPLEX
        return py_complex_repr(o)
    if py_obj_is_slice(o) != 0:
        return _slice_repr(o)
    dunder = py_user_repr_dispatch(o)
    if not ptr_is_null(dunder):
        return dunder
    if py_err_occurred() != 0:
        return null()
    payload = py_str_payload(o)
    if ptr_is_null(payload) == 0:
        exact = py_str_exact_copy(o)
        if ptr_is_null(exact) != 0:
            return null()
        result = _obj_repr_str(exact, 0)
        py_decref(exact)
        return result
    exc_base = py_exc_builtin_class(0)  # PY_EXC_BASE
    if not ptr_is_null(exc_base):
        if py_isinstance(o, exc_base) != 0:
            return _exception_instance_repr(o)
    if _is_module(o) != 0:
        # The module type's own tp_repr; object.__repr__(module) still
        # gives the default <module object at 0x..>.
        return _module_repr(o)
    if tag == PY_TYPE_WEAKREF:
        return py_weakref_repr(o)
    if tag == PY_TYPE_FILE:
        return py_file_repr(o)
    if py_frame_is(o) != 0:
        return _frame_repr(o)
    sync_class = py_threading_class_of(o)
    if ptr_is_null(sync_class) == 0:
        # A lock, event, condition or semaphore: its class writes it.
        result = null()
        method = pcc_class_bind_member(sync_class, o, cstr("__repr__"))
        py_decref(sync_class)
        if ptr_is_null(method) == 0:
            arguments = py_tuple_new(0)
            if ptr_is_null(arguments) == 0:
                result = py_obj_call(method, arguments, null())
                py_decref(arguments)
            py_decref(method)
        if ptr_is_null(result) == 0 or py_err_occurred() != 0:
            return result
    return _default_object_repr(o, tag)


@c_abi_export("py_obj_ascii")
def py_obj_ascii(o):
    if ptr_is_null(o):
        return null()
    tag: int = _type_of(o)
    if tag == PY_TYPE_STR:
        return _obj_repr_str(o, 1)
    if tag == PY_TYPE_BOOL:
        return _bool_text(o)
    # Any other object: repr() with each non-ASCII character escaped, as by
    # the ascii codec's backslashreplace handler (containers included).
    text = py_obj_repr(o)
    if ptr_is_null(text):
        return null()
    # An ASCII-only repr keeps its original identity. The owned result
    # holds the immutable backing string for the entire byte scan.
    payload = text
    if _type_of(text) != PY_TYPE_STR:
        payload = py_str_payload(text)
        if ptr_is_null(payload) != 0:
            py_decref(text)
            py_raise_owned(py_exc_new(3, cstr("__repr__ returned non-string")))
            return null()
    data = py_str_utf8(payload)
    count: int = py_str_byte_len(payload)
    index: int = 0
    while index < count and (load_i8(data, index) & 255) < 128:
        index = index + 1
    if index == count:
        return text
    encoded = py_text_encode_ids(payload, 1, 5)
    py_decref(text)
    if ptr_is_null(encoded):
        return null()
    result = py_str_new(_bytes_data(encoded), py_bytes_len(encoded))
    py_decref(encoded)
    return result


@c_abi_export("py_obj_str")
def py_obj_str(o):
    if ptr_is_null(o):
        return null()
    o = o
    tag: int = _type_of(o)
    if tag == PY_TYPE_STR:  # PY_TYPE_STR
        py_incref(o)
        return o
    if tag == PY_TYPE_INT:  # PY_TYPE_INT
        return py_int_to_str_obj(o)
    if tag == PY_TYPE_BOOL:
        return _bool_text(o)
    if tag == PY_TYPE_EXC:  # PY_TYPE_EXC
        if py_stack_exhausted(cstr(" while getting the str of an object")) != 0:
            return null()
        if (load_i32(o, 12) & PY_FLAG_EXC_UNICODE_PAYLOAD) != 0:
            return py_unicode_error_format(o, 0)
        if _is_unicode_error_with_fields(o) != 0:
            return py_str_new(cstr(""), 0)  # its __init__ has not run
        # ImportError.__str__: its msg member when that is a str (it is the
        # one argument until set, which reads the same below).
        import_msg = py_exc_member_value(o, cstr("msg"), 20)
        if ptr_is_null(import_msg) == 0:
            if _type_of(import_msg) == PY_TYPE_STR:
                return import_msg
            py_decref(import_msg)
        if _is_syntax_error(o) != 0:
            return _syntax_error_str(o)
        if (load_i32(o, 12) & PY_FLAG_EXC_OS_PAYLOAD) != 0:
            return py_os_error_format(o, 0)
        if (load_i32(o, 12) & PY_FLAG_EXC_ARGS_TUPLE) != 0:
            # Two or more arguments read as str(args), KeyError's too.
            return py_exc_base_str(o, 0)
        msg = py_exc_get_message(o)
        if not ptr_is_null(msg):
            # KeyError.__str__ is repr(key), not the bare key (CPython):
            # str(KeyError('x')) == "'x'".
            key_error: int = py_exc_matches(o, py_exc_builtin_class(4))  # PY_EXC_KEYERROR
            o = o
            msg = py_exc_get_message(o)
            if key_error != 0:
                return py_obj_repr(msg)
            if _type_of(msg) != PY_TYPE_STR:
                # ``str(ValueError(3))`` is ``'3'``: the argument's str.
                return py_obj_str(msg)
            py_incref(msg)
            return msg
        return py_str_new(cstr(""), 0)
    if tag == PY_TYPE_NONE and ptr_eq(o, global_load_ptr("py_None")) == 0:
        # A C extension type object carries None's tag; it reads as
        # <class '...'>, as type.__repr__ gives (type has no __str__).
        type_text = pcc_capi_type_object_repr(o)
        if not ptr_is_null(type_text) or py_err_occurred() != 0:
            return type_text
    built = _format_builtin_str(o, tag)
    if not ptr_is_null(built) or _is_container_tag(tag) != 0:
        return built
    if pcc_capi_is_cext_type_tag(tag) != 0:
        cext = pcc_capi_cext_object_str(o)
        if ptr_is_null(cext) == 0 or py_err_occurred() != 0:
            return cext
        return py_obj_repr(o)
    dunder = py_user_str_dispatch(o)
    if not ptr_is_null(dunder):
        return dunder
    if py_err_occurred() != 0:
        return null()
    payload = py_str_payload(o)
    if ptr_is_null(payload) == 0:
        # __str__ overrides stay authoritative. The exact result has its
        # own owner; never expose an unleased view of the private backing.
        return py_str_exact_copy(o)
    # A user exception subclass instance with no __str__ uses BaseException
    # __str__: the message from ``args`` (args[0] if one, "" if none, the
    # tuple repr otherwise). super().__init__(*args) stores ``args``.
    exc_base = py_exc_builtin_class(0)  # PY_EXC_BASE
    if not ptr_is_null(exc_base):
        if py_isinstance(o, exc_base) != 0:
            cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
            return py_exc_family_str(o, py_class_builtin_definer(cls, cstr("__str__")))
    # No user __str__: object.__str__ falls back to __repr__.
    return py_obj_repr(o)
