"""The members of str, bytes, the numbers, memoryview, slice and range as
their types show them, and structseq classes.

Split off py_class.py; see py_class_members.py for the shared helpers.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void, c_bool, c_double
from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_MEMORYVIEW,
    PY_FLAG_CLASS_SLOTS_ONLY,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PYTUPLEOBJECT_LEN_OFFSET,
    C_POINTER_SIZE,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_METHODS_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_IMMORTAL,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_DICT,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    atomic_load_i64,
    atomic_rmw_i32,
    atomic_store_i64,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_i64_array,
    function_addr,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    untag_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_to_int,
    ptr_is_null,
    stack_alloc,
    store_i8,
    store_i64,
    store_ptr,
    strlen,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_immortalize = extern("pcc_gc_immortalize", (c_ptr,), c_void)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_lease_prepare_locked = extern("pcc_gc_root_copy_lease_prepare_locked", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_root_copy_lease_finish = extern("pcc_gc_root_copy_lease_finish", (c_ptr,), c_void)
pcc_gc_resolve_root_slot_unlocked = extern("pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
pcc_capi_cext_type_for_object = extern("pcc_capi_cext_type_for_object", (c_ptr,), c_ptr)
pcc_capi_builtin_kind = extern("pcc_capi_builtin_kind", (c_ptr,), c_int64)
pcc_capi_builtin_value = extern("pcc_capi_builtin_value", (c_ptr,), c_ptr)
py_func_new_bound = extern(
    "py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_storage_slots = extern("py_dict_storage_slots", (c_ptr, c_ptr), c_int64)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int32)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_method_bound_i64 = extern("py_method_bound_i64", (c_ptr, c_int64), c_int64)
py_raise_argument_error = extern("py_raise_argument_error", (c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_str_tailmatch_range = extern(
    "py_str_tailmatch_range", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64
)
py_str_count_range = extern("py_str_count_range", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_str_find_range = extern("py_str_find_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)

# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_class_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_ptr, c_int64), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_update_slots = extern("py_dict_update_slots", (c_ptr, c_ptr), c_int64)
py_obj_set_declared_field = extern("py_obj_set_declared_field", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_capi_held_value = extern("pcc_capi_held_value", (c_ptr, c_int64), c_ptr)
pcc_capi_held_slot = extern("pcc_capi_held_slot", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_list_sort_plain = extern("pcc_list_sort_plain", (c_ptr, c_int64), c_int64)
py_obj_sorted_slots = extern(
    "py_obj_sorted_slots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64
)
py_obj_next = extern("py_obj_next", (c_ptr,), c_ptr)
py_range_is = extern("py_range_is", (c_ptr,), c_int64)
py_range_len = extern("py_range_len", (c_ptr,), c_int64)
py_range_bool = extern("py_range_bool", (c_ptr,), c_int64)
py_range_iter = extern("py_range_iter", (c_ptr,), c_ptr)
py_range_reversed = extern("py_range_reversed", (c_ptr,), c_ptr)
py_range_repr = extern("py_range_repr", (c_ptr,), c_ptr)
py_range_hash = extern("py_range_hash", (c_ptr,), c_int64)
py_range_equal = extern("py_range_equal", (c_ptr, c_ptr), c_int64)
py_range_getitem = extern("py_range_getitem", (c_ptr, c_ptr), c_ptr)
py_range_contains = extern("py_range_contains", (c_ptr, c_ptr), c_int64)
py_range_count = extern("py_range_count", (c_ptr, c_ptr), c_ptr)
py_range_index = extern("py_range_index", (c_ptr, c_ptr), c_ptr)
py_obj_index_i64 = extern("py_obj_index_i64", (c_ptr,), c_int64)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_str_member_call = extern("py_str_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
pcc_str_member_direct = extern("pcc_str_member_direct", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_str_member_receiver_call = extern("py_str_member_receiver_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_str_member_takes_receiver = extern("py_str_member_takes_receiver", (c_int64,), c_int64)
py_func_set_vector_entry = extern("py_func_set_vector_entry", (c_ptr, c_ptr), c_void)
pcc_inherited_member_note = extern("pcc_inherited_member_note", (c_ptr, c_int64, c_int64), c_void)
py_str_member_name = extern("py_str_member_name", (c_int64,), c_ptr)
py_str_member_signature = extern("py_str_member_signature", (c_int64,), c_ptr)
py_str_member_is_slot = extern("py_str_member_is_slot", (c_int64,), c_int64)
py_bytes_member_call = extern("py_bytes_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_bytes_member_name = extern("py_bytes_member_name", (c_int64,), c_ptr)
py_bytes_member_signature = extern("py_bytes_member_signature", (c_int64,), c_ptr)
py_bytes_member_is_slot = extern("py_bytes_member_is_slot", (c_int64,), c_int64)
py_bytes_member_owned = extern("py_bytes_member_owned", (c_int64, c_int64), c_int64)
py_bytes_member_binding = extern("py_bytes_member_binding", (c_int64,), c_int64)
py_str_maketrans_member = extern("py_str_maketrans_member", (c_ptr,), c_ptr)
py_bytes_maketrans_member = extern("py_bytes_maketrans_member", (c_ptr,), c_ptr)
py_bytes_fromhex_member = extern("py_bytes_fromhex_member", (c_ptr, c_int64, c_ptr), c_ptr)
py_number_member_call = extern("py_number_member_call", (c_int64, c_int64, c_ptr, c_ptr), c_ptr)
py_number_member_name = extern("py_number_member_name", (c_int64,), c_ptr)
py_number_member_signature = extern("py_number_member_signature", (c_int64,), c_ptr)
py_number_member_is_data = extern("py_number_member_is_data", (c_int64,), c_int64)
py_number_member_owned = extern("py_number_member_owned", (c_int64, c_int64), c_int64)
py_number_member_is_slot = extern("py_number_member_is_slot", (c_int64,), c_int64)
py_number_member_is_class = extern("py_number_member_is_class", (c_int64,), c_int64)
py_number_class_member_call = extern("py_number_class_member_call", (c_int64, c_int64, c_ptr, c_ptr), c_ptr)
py_builtin_type_construct = extern("py_builtin_type_construct", (c_int64, c_ptr, c_ptr), c_ptr)
py_memoryview_member_call = extern("py_memoryview_member_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_memoryview_member_name = extern("py_memoryview_member_name", (c_int64,), c_ptr)
py_memoryview_member_operation = extern("py_memoryview_member_operation", (c_ptr,), c_int64)
py_memoryview_member_signature = extern("py_memoryview_member_signature", (c_int64,), c_ptr)
py_memoryview_member_is_data = extern("py_memoryview_member_is_data", (c_int64,), c_int64)
py_memoryview_member_is_slot = extern("py_memoryview_member_is_slot", (c_int64,), c_int64)
py_memoryview_member_is_class = extern("py_memoryview_member_is_class", (c_int64,), c_int64)
py_memoryview_class_member_call = extern("py_memoryview_class_member_call", (c_ptr, c_ptr), c_ptr)
py_member_arity_error = extern("py_member_arity_error", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_ptr)
py_slot_wrapper_arity_error = extern("py_slot_wrapper_arity_error", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_ptr)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_set_new = extern("py_set_new", (), c_ptr)
py_set_clear = extern("py_set_clear", (c_ptr,), c_void)
py_set_len = extern("py_set_len", (c_ptr,), c_int64)
py_set_update = extern("py_set_update", (c_ptr, c_ptr), c_void)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_update_object = extern("py_dict_update_object", (c_ptr, c_ptr), c_int64)
py_tuple_from_object = extern("py_tuple_from_object", (c_ptr,), c_ptr)
py_inherited_operand = extern("py_inherited_operand", (c_ptr, c_ptr, c_int64), c_ptr)
py_call_validate_kwargs = extern("py_call_validate_kwargs", (c_ptr,), c_int64)

# ---- slice.indices -----------------------------------------------------------
py_slice_index_i64 = extern("py_slice_index_i64", (c_ptr, c_int64), c_int64)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)

# Helpers of the other py_class modules.
_ptr_is_class = extern("pcc_class_ptr_is_class", (c_ptr,), c_bool)
_ptr_is_instance = extern("pcc_class_ptr_is_instance", (c_ptr,), c_bool)
_strs_eq = extern("pcc_class_strs_eq", (c_ptr, c_ptr), c_int64)
_new_unsafe_error = extern("pcc_class_new_unsafe_error", (c_ptr, c_ptr, c_ptr), c_ptr)
_class_lookup_in_mro = extern("pcc_class_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
_attr_res_find = extern("pcc_class_attr_res_find", (c_ptr, c_ptr, c_int64), c_ptr)
_attr_res_hold = extern("pcc_class_attr_res_hold", (c_ptr,), c_ptr)
_attr_res_store = extern("pcc_class_attr_res_store", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_void)
_class_attr_cache_epoch = extern("pcc_class_attr_cache_epoch", (), c_int64)
# As in py_class: a function that its class passes the instance to.
_ATTR_RES_METHOD = 2
_ATTR_RES_BYTEARRAY_CONSTRUCTION = 13
py_classmethod_new = extern("py_classmethod_new", (c_ptr,), c_ptr)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
_class_is_structseq = extern("pcc_class_is_structseq", (c_ptr,), c_bool)
_instance_reserved_owner_slot = extern("pcc_class_instance_reserved_owner_slot", (c_ptr, c_ptr), c_ptr)
py_class_is_str_subclass = extern("py_class_is_str_subclass", (c_ptr,), c_int64)
py_class_is_tuple_subclass = extern("py_class_is_tuple_subclass", (c_ptr,), c_int64)
py_class_is_bytes_subclass = extern("py_class_is_bytes_subclass", (c_ptr,), c_int64)
_class_mro_holds = extern("pcc_class_mro_holds", (c_ptr, c_ptr), c_int64)
py_bytearray_payload = extern("py_bytearray_payload", (c_ptr,), c_ptr)
py_bytearray_from_obj = extern("py_bytearray_from_obj", (c_ptr,), c_ptr)
py_class_number_base = extern("py_class_number_base", (c_ptr,), c_int64)
py_obj_call_context_is_deferred = extern("py_obj_call_context_is_deferred", (), c_int64)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
_instance_builtin_payload_slot = extern("pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_complex_payload = extern("py_complex_payload", (c_ptr,), c_ptr)
py_number_payload = extern("py_number_payload", (c_ptr,), c_ptr)
py_bytes_payload = extern("py_bytes_payload", (c_ptr,), c_ptr)
_object_new_cache_mutex = extern("pcc_class_object_new_cache_mutex", (), c_ptr)
_object_new_captures = extern("pcc_class_object_new_captures", (), c_ptr)
_allocator_describe = extern("pcc_class_allocator_describe", (c_ptr, c_ptr), c_int64)
_object_member_captures = extern("pcc_class_object_member_captures", (c_ptr,), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
_super_append = extern("pcc_class_super_append", (c_ptr, c_int64, c_ptr), c_int64)
_member_decimal = extern("pcc_class_member_decimal", (c_ptr, c_int64), c_ptr)
_super_raise_message = extern("pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
_object_decimal_append = extern("pcc_class_object_decimal_append", (c_ptr, c_int64, c_int64), c_int64)
_object_call_args = extern("pcc_class_object_call_args", (c_ptr, c_ptr), c_void)
_object_call_release = extern("pcc_class_object_call_release", (c_ptr,), c_void)
_object_call_arg = extern("pcc_class_object_call_arg", (c_ptr, c_int64), c_ptr)
_object_new_ref = extern("pcc_class_object_new_ref", (c_ptr,), c_ptr)
_object_receiver_class = extern("pcc_class_object_receiver_class", (c_ptr,), c_ptr)
_is_c_object = extern("pcc_class_is_c_object", (c_ptr,), c_int64)
_names_contain = extern("pcc_class_names_contain", (c_ptr, c_ptr), c_int64)
_member_call_check = extern("pcc_class_member_call_check", (c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
_member_receiver_error = extern("pcc_class_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_ptr)
_member_tag = extern("pcc_class_member_tag", (c_ptr,), c_int64)
py_class_new_builtin = extern("py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
_special_made = extern("pcc_class_special_made", (c_ptr,), c_ptr)
_special_open = extern("pcc_class_special_open", (c_ptr, c_ptr, c_ptr), c_int64)
_special_error = extern("pcc_class_special_error", (c_ptr,), c_int64)
_special_copy = extern("pcc_class_special_copy", (c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64)
_special_adopt = extern("pcc_class_special_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_special_drop = extern("pcc_class_special_drop", (c_ptr, c_ptr, c_int64), c_void)
_special_close = extern("pcc_class_special_close", (c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_void)
_special_native_instance = extern("pcc_class_special_native_instance", (c_ptr,), c_bool)
_special_lookup_locked = extern("pcc_class_special_lookup_locked", (c_ptr, c_ptr, c_ptr, c_int64), c_ptr)
_special_tuple_item = extern("pcc_class_special_tuple_item", (c_ptr, c_ptr, c_int64, c_int64, c_int64), c_int64)
_special_tuple_new = extern("pcc_class_special_tuple_new", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
_special_publish = extern("pcc_class_special_publish", (c_ptr, c_ptr, c_ptr), c_int64)
py_class_write_namespace_slots = extern("py_class_write_namespace_slots", (c_ptr, c_ptr, c_ptr, c_int64), c_int64)
_special_resolve_type = extern("pcc_class_special_resolve_type", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
_special_bind_attribute = extern("pcc_class_special_bind_attribute", (c_ptr, c_ptr, c_ptr, c_int64), c_int64)

# As in the other py_class modules (tests/python/test_py_class_modules.py).
_STRUCTSEQ_CLASS_FLAG = 8388608
_TUPLE_METHOD_ENTRY_OFFSET = 56
_TUPLE_METHOD_CAPTURES_OFFSET = 64
# First-class string descriptors. These are the supported family, not
# a claim that the complete str namespace has been implemented.
_STR_METHOD_RECEIVER = 1
_STR_METHOD_ARGS = 2
_STR_METHOD_ARGUMENT = 3
_STR_METHOD_TEXT = 4
_STR_METHOD_NEEDLE = 5
_STR_METHOD_START = 6
_STR_METHOD_END = 7
_STR_METHOD_ITEM = 8
_STR_METHOD_CLASS = 10
_STR_METHOD_RESULT = 12
_STR_METHOD_COUNT = 0
_STR_METHOD_STARTSWITH = 1
_STR_METHOD_ENDSWITH = 2
_STR_METHOD_FIND = 3
_STR_METHOD_LEN = 4
# Which operand a payload is read for, naming CPython's TypeError.
_STR_OPERAND_RECEIVER = 0
_STR_OPERAND_SEARCH = 1
_STR_OPERAND_PREFIX = 2
_STR_OPERAND_PREFIX_ITEM = 3


def _str_method_operand_error(operation: int, operand: int, value) -> int:
    """CPython's TypeError for a non-str ``value`` in ``operand``; returns -1."""
    if operand == _STR_OPERAND_RECEIVER:
        if ptr_is_null(value) != 0:
            py_raise_owned(py_exc_new(3, cstr("string method requires a str argument")))
            return -1
        # str.__len__ is a slot wrapper; count, find, startswith and
        # endswith are method descriptors.
        kind: int = 0 if operation == _STR_METHOD_LEN else 1
        _member_receiver_error(kind, cstr("str"), _str_method_name(operation), value)
        return -1
    if operand == _STR_OPERAND_SEARCH:
        searched = cstr("count() argument 1 must be str, not ")
        if operation == _STR_METHOD_FIND:
            searched = cstr("find() argument 1 must be str, not ")
        py_raise_argument_error(searched, value)
        return -1
    if operand == _STR_OPERAND_PREFIX:
        prefix = cstr("startswith first arg must be str or a tuple of str, not ")
        if operation == _STR_METHOD_ENDSWITH:
            prefix = cstr("endswith first arg must be str or a tuple of str, not ")
    else:
        prefix = cstr("tuple for startswith must only contain str, not ")
        if operation == _STR_METHOD_ENDSWITH:
            prefix = cstr("tuple for endswith must only contain str, not ")
    py_raise_type_named_error(prefix, value, cstr(""))
    return -1


def _str_method_payload(slots, tokens, source_index: int, output_index: int,
                        operation: int, operand: int) -> int:
    value = load_ptr(slots, source_index * C_POINTER_SIZE)
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return _str_method_operand_error(operation, operand, value)
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return _special_copy(slots, tokens, output_index,
            ptr_add(slots, source_index * C_POINTER_SIZE), 0)
    if _is_c_object(value) != 0:
        # An instance of a C type below str holds its text in one slot.
        if ptr_is_null(pcc_capi_held_value(value, PY_TYPE_STR)) != 0:
            return _str_method_operand_error(operation, operand, value)
        return _special_copy(slots, tokens, output_index, pcc_capi_held_slot(value), 0)
    if not _ptr_is_instance(value):
        return _str_method_operand_error(operation, operand, value)
    if _special_copy(slots, tokens, _STR_METHOD_CLASS,
            ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET), 1) != 0:
        return -1
    cls = load_ptr(slots, _STR_METHOD_CLASS * C_POINTER_SIZE)
    if py_class_is_str_subclass(cls) == 0:
        return _str_method_operand_error(operation, operand, value)
    value = load_ptr(slots, source_index * C_POINTER_SIZE)
    source = _instance_builtin_payload_slot(value, cls)
    if _special_copy(slots, tokens, output_index, source, 0) != 0:
        return -1
    _special_drop(slots, tokens, _STR_METHOD_CLASS)
    if ptr_is_null(load_ptr(slots, output_index * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("str subtype has no initialized payload"))
    return 0


def _str_method_match_one(slots, tokens, source_index: int, start: int, end: int,
                          operation: int, operand: int) -> int:
    suffix: int = 1 if operation == _STR_METHOD_ENDSWITH else 0
    if _str_method_payload(slots, tokens, source_index, _STR_METHOD_NEEDLE, operation, operand) != 0:
        return -1
    result: int = py_str_tailmatch_range(
        load_ptr(slots, _STR_METHOD_TEXT * C_POINTER_SIZE),
        load_ptr(slots, _STR_METHOD_NEEDLE * C_POINTER_SIZE), start, end, suffix)
    _special_drop(slots, tokens, _STR_METHOD_NEEDLE)
    return result


def _str_method_body(slots, tokens, operation: int) -> int:
    args = load_ptr(slots, _STR_METHOD_ARGS * C_POINTER_SIZE)
    nargs: int = 0
    if ptr_is_null(args) == 0 and is_tagged_int(args) == 0:
        if load_i32(args, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
            nargs = py_tuple_len(args)
    # The namespace function is unbound; ordinary descriptor binding prepends
    # exactly one receiver. Its signature is entirely positional-only.
    if operation == _STR_METHOD_LEN:
        if nargs != 1:
            # A slot wrapper: "expected 0 arguments, got 1", or with no
            # receiver "descriptor '__len__' of 'str' object needs an argument".
            py_slot_wrapper_arity_error(cstr("str"), cstr("__len__"), nargs - 1, 0, 0)
            return -1
    elif nargs < 2 or nargs > 4:
        # sub[, start[, end]], positional-only (_PyArg_CheckPositional).
        py_member_arity_error(cstr("str"), _str_method_name(operation), nargs - 1, 1, 3)
        return -1
    if _special_tuple_item(slots, tokens, _STR_METHOD_RECEIVER, _STR_METHOD_ARGS, 0) != 0:
        return -1
    if _str_method_payload(slots, tokens, _STR_METHOD_RECEIVER, _STR_METHOD_TEXT,
                           operation, _STR_OPERAND_RECEIVER) != 0:
        return -1
    if operation == _STR_METHOD_LEN:
        # The canonical descriptor is inherited through ordinary C3 special
        # lookup, so user __len__ overrides and their errors remain selected.
        # Read codepoints from the separately owned payload, never __str__ or
        # the byte length. Keep that payload leased through result adoption.
        length: int = py_str_len(load_ptr(slots, _STR_METHOD_TEXT * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        store_ptr(slots, _STR_METHOD_RESULT * C_POINTER_SIZE, py_int_from_i64(length))
        return _special_adopt(slots, tokens, _STR_METHOD_RESULT)
    if _special_tuple_item(slots, tokens, _STR_METHOD_ARGUMENT, _STR_METHOD_ARGS, 1) != 0:
        return -1
    # count/find validate their string argument before invoking either __index__;
    # startswith/endswith validate their prefix only after both bounds.
    if operation == _STR_METHOD_COUNT or operation == _STR_METHOD_FIND:
        if _str_method_payload(slots, tokens, _STR_METHOD_ARGUMENT, _STR_METHOD_NEEDLE,
                               operation, _STR_OPERAND_SEARCH) != 0:
            return -1
    start: int = 0
    end: int = 9223372036854775807
    if nargs >= 3:
        if _special_tuple_item(slots, tokens, _STR_METHOD_START, _STR_METHOD_ARGS, 2) != 0:
            return -1
        start = py_method_bound_i64(load_ptr(slots, _STR_METHOD_START * C_POINTER_SIZE), 0)
        if py_err_occurred() != 0:
            return -1
    if nargs == 4:
        if _special_tuple_item(slots, tokens, _STR_METHOD_END, _STR_METHOD_ARGS, 3) != 0:
            return -1
        end = py_method_bound_i64(load_ptr(slots, _STR_METHOD_END * C_POINTER_SIZE), end)
        if py_err_occurred() != 0:
            return -1
    result: int = 0
    if operation == _STR_METHOD_FIND:
        result = py_str_find_range(load_ptr(slots, _STR_METHOD_TEXT * C_POINTER_SIZE),
            load_ptr(slots, _STR_METHOD_NEEDLE * C_POINTER_SIZE), start, end)
        if py_err_occurred() != 0:
            return -1
        store_ptr(slots, _STR_METHOD_RESULT * C_POINTER_SIZE, py_int_from_i64(result))
    elif operation == _STR_METHOD_COUNT:
        # The older counting primitive takes boxed machine bounds. Normalize
        # through the shared slice protocol first, while every source is leased.
        _special_drop(slots, tokens, _STR_METHOD_START)
        _special_drop(slots, tokens, _STR_METHOD_END)
        store_ptr(slots, _STR_METHOD_START * C_POINTER_SIZE, py_int_from_i64(start))
        if _special_adopt(slots, tokens, _STR_METHOD_START) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _STR_METHOD_START * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("string count start allocation failed"))
        store_ptr(slots, _STR_METHOD_END * C_POINTER_SIZE, py_int_from_i64(end))
        if _special_adopt(slots, tokens, _STR_METHOD_END) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _STR_METHOD_END * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("string count end allocation failed"))
        result = py_str_count_range(load_ptr(slots, _STR_METHOD_TEXT * C_POINTER_SIZE),
            load_ptr(slots, _STR_METHOD_NEEDLE * C_POINTER_SIZE),
            load_ptr(slots, _STR_METHOD_START * C_POINTER_SIZE),
            load_ptr(slots, _STR_METHOD_END * C_POINTER_SIZE))
        store_ptr(slots, _STR_METHOD_RESULT * C_POINTER_SIZE, py_int_from_i64(result))
    else:
        argument = load_ptr(slots, _STR_METHOD_ARGUMENT * C_POINTER_SIZE)
        is_tuple: int = 0
        if ptr_is_null(argument) == 0 and is_tagged_int(argument) == 0:
            is_tuple = 1 if load_i32(argument, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE else 0
        if is_tuple != 0:
            length: int = py_tuple_len(argument)
            index: int = 0
            while index < length:
                if _special_tuple_item(slots, tokens, _STR_METHOD_ITEM, _STR_METHOD_ARGUMENT, index) != 0:
                    return -1
                result = _str_method_match_one(slots, tokens, _STR_METHOD_ITEM, start, end,
                                               operation, _STR_OPERAND_PREFIX_ITEM)
                _special_drop(slots, tokens, _STR_METHOD_ITEM)
                if result != 0:
                    break
                index = index + 1
        else:
            result = _str_method_match_one(slots, tokens, _STR_METHOD_ARGUMENT, start, end,
                                           operation, _STR_OPERAND_PREFIX)
        if result < 0 or py_err_occurred() != 0:
            return -1
        store_ptr(slots, _STR_METHOD_RESULT * C_POINTER_SIZE, py_bool_from_bit(result))
    return _special_adopt(slots, tokens, _STR_METHOD_RESULT)


@c_abi_export("pcc_str_method_entry")
def _str_method_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # Operation is an immediate tagged integer; read it before any safepoint.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, args)
    pcc_gc_frame_enter(global_addr("pcc_str_method_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_method_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _STR_METHOD_ARGS, borrowed, 1)
        if status == 0:
            status = _str_method_body(slots, tokens, operation)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("string descriptor failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


_STR_TYPE_CLASS = 1
_STR_TYPE_CAPTURES = 2
_STR_TYPE_FUNCTION = 3
_STR_TYPE_RESULT = 12


def _str_method_name(operation: int) -> c_ptr:
    """The name of str descriptor ``operation`` (a static C string)."""
    if operation == _STR_METHOD_STARTSWITH:
        return cstr("startswith")
    if operation == _STR_METHOD_ENDSWITH:
        return cstr("endswith")
    if operation == _STR_METHOD_FIND:
        return cstr("find")
    if operation == _STR_METHOD_LEN:
        return cstr("__len__")
    return cstr("count")


def _str_type_install_method(slots, tokens, operation: int) -> int:
    name = _str_method_name(operation)
    if _special_tuple_new(slots, tokens, _STR_TYPE_CAPTURES, 1) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), 0, py_int_from_i64(operation))
    store_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE,
        py_func_new_bound(function_addr("pcc_str_method_entry"), load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), name, null()))
    if _special_adopt(slots, tokens, _STR_TYPE_FUNCTION) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("string descriptor allocation failed"))
    pcc_inherited_member_note(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE), PY_TYPE_STR, operation)
    if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), name,
            ptr_add(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE), 0) != 0:
        return -1
    # The owning namespace is canonical. The native table is only a borrowed
    # compatibility alias, matching the existing instance/class lookup paths.
    cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
    before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    py_class_add_method(cls, name, load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE))
    cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
    if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
        return _special_error(cstr("string descriptor table publication failed"))
    _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    _special_drop(slots, tokens, _STR_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


# The remaining str methods and the str special methods (py_str_accessors,
# operations 5-66) share one entry. Each function carries its CPython
# signature, so the native binder applies defaults and keywords before the
# entry runs. A str subclass keeps the str type object in its MRO and its
# value in the payload owner (py_str_payload), so the members reach its
# instances as well.
_STR_MEMBER_FIRST = 5
_STR_MEMBER_LAST = 66
_STR_MEMBER_MAKETRANS = 66
_STR_TYPE_SIGNATURE = 4
_STR_TYPE_WRAPPER = 5


def _str_type_member_names():
    """Every str method the str type answers for an exact str receiver."""
    return cstr(' count startswith endswith find __len__ upper lower capitalize swapcase title casefold strip lstrip rstrip split rsplit partition rpartition translate removeprefix removesuffix rjust ljust center zfill expandtabs join replace rfind index rindex encode splitlines isdigit isalpha isspace isalnum isupper islower isascii isidentifier isprintable isnumeric isdecimal istitle format format_map __add__ __mul__ __rmul__ __mod__ __rmod__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __contains__ __getitem__ __hash__ __repr__ __str__ __iter__ __format__ __getnewargs__ maketrans ')


# The vector descriptors {entry(frame), formals} of the members of str, bytes
# and bytearray, the numbers and memoryview that take one to four positional
# arguments, receiver first, and of those whose fourth is keyword-only, as
# int.to_bytes' signed is (256 more, as native_vector_shape counts).
define_global_i64_array("pcc_str_member_descriptors", 0, 1, 0, 2, 0, 3, 0, 4, 0, 260)
define_global_i64_array("pcc_bytes_member_descriptors", 0, 1, 0, 2, 0, 3, 0, 4, 0, 260)
define_global_i64_array("pcc_number_member_descriptors", 0, 1, 0, 2, 0, 3, 0, 4, 0, 260)
define_global_i64_array("pcc_view_member_descriptors", 0, 1, 0, 2, 0, 3, 0, 4, 0, 260)


# The kinds of a signature's formals, as in py_func.
_FORMAL_POSITIONAL_ONLY = 1
_FORMAL_KEYWORD_ONLY = 2


def _member_takes_slots(function, signature, descriptors, entry) -> None:
    """Let a call give the member ``function`` its arguments in the slots of
    a vector frame, which ``entry`` reads, if ``descriptors`` has one for its
    ``signature``. Any other member keeps the tuple of its arguments."""
    kinds = load_ptr(signature, PYTUPLEOBJECT_ITEMS_OFFSET + 2 * C_POINTER_SIZE)
    count: int = load_i64(kinds, PYTUPLEOBJECT_LEN_OFFSET)
    if count < 1 or count > 4:
        return
    index: int = 0
    while index < count:
        kind: int = py_int_value_i64(load_ptr(kinds, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
        if kind > _FORMAL_POSITIONAL_ONLY and (kind != _FORMAL_KEYWORD_ONLY or index != 3):
            return
        if kind == _FORMAL_KEYWORD_ONLY:
            count = 5
            break
        index = index + 1
    descriptor = ptr_add(descriptors, (count - 1) * 2 * C_POINTER_SIZE)
    store_ptr(descriptor, 0, entry)
    py_func_set_vector_entry(function, descriptor)


@c_abi_export("pcc_str_member_entry")
def _str_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _str_member_answer(captures, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))


@c_abi_export("pcc_str_member_frame_entry")
def _str_member_frame_entry(frame: c_ptr) -> c_ptr:
    """The same from a vector frame: the captures tuple, then the arguments."""
    return _str_member_answer(load_ptr(frame, 0), ptr_add(frame, C_POINTER_SIZE))


def _str_member_answer(captures: c_ptr, args: c_ptr) -> c_ptr:
    """Call a str member with the words of its arguments at ``args``."""
    # Operation is an immediate tagged integer; read it before any safepoint.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    if operation == _STR_MEMBER_MAKETRANS:
        return py_str_maketrans_member(args)
    receiver = load_ptr(args, 0)
    result = null()
    text = py_str_payload(receiver)
    if ptr_is_null(text) != 0:
        # A slot wrapper (str.__add__) "requires" a str; a method descriptor
        # (str.upper) "doesn't apply to" another type.
        kind: int = 0 if py_str_member_is_slot(operation) != 0 else 1
        _member_receiver_error(kind, cstr("str"), py_str_member_name(operation), receiver)
    else:
        # The receiver keeps its payload; hold it across allocating helpers.
        py_incref(text)
        result = py_str_member_call(operation, text, args)
        py_decref(text)
    return result


# The vector descriptor {entry(frame), arity} of the members that the str
# alone can call: map(str.strip, lines) makes no tuple and binds no defaults.
define_global_i64_array("pcc_str_member_receiver_descriptor", 0, 1)


@c_abi_export("pcc_str_member_receiver_entry")
def _str_member_receiver_entry(frame: c_ptr) -> c_ptr:
    """pcc_str_member_entry for one argument, from the caller's vector frame:
    word 0 is the captures tuple and word 1 the receiver."""
    operation: int = py_int_value_i64(load_ptr(load_ptr(frame, 0), PYTUPLEOBJECT_ITEMS_OFFSET))
    receiver = load_ptr(frame, C_POINTER_SIZE)
    text = py_str_payload(receiver)
    if ptr_is_null(text) != 0:
        _member_receiver_error(1, cstr("str"), py_str_member_name(operation), receiver)
        return null()
    # The receiver keeps its payload; hold it across allocating helpers.
    py_incref(text)
    result = py_str_member_receiver_call(operation, text, receiver)
    py_decref(text)
    return result


# As in py_func.
_FUNC_ENTRY_OFFSET = 56
_FUNC_CAPTURES_OFFSET = 64


@c_abi_export("pcc_str_member_call_direct")
def _str_member_call_direct(method: c_ptr, receiver: c_ptr, sources: c_ptr, count: int, answered: c_ptr) -> c_ptr:
    """The loaded ``method`` of the exact str ``receiver`` called with the
    ``count`` operands that ``sources`` points at, NEW, when it is a str
    member and the operands have the types it reads (pcc_str_member_direct).
    ``answered`` stays 0 for any other method or operand.
    """
    store_i64(answered, 0, 0)
    if count < 1 or count > 2 or is_tagged_int(method) != 0:
        return null()
    if load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    entry = load_ptr(method, _FUNC_ENTRY_OFFSET)
    captures = load_ptr(method, _FUNC_CAPTURES_OFFSET)
    if ptr_eq(entry, function_addr("pcc_str_member_entry")) != 0:
        # The member's captures and its signature.
        captures = load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET)
    elif ptr_eq(entry, function_addr("pcc_str_method_entry")) == 0:
        return null()
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    second = null()
    if count == 2:
        second = load_ptr(load_ptr(sources, C_POINTER_SIZE), 0)
        if ptr_is_null(second) != 0:
            return null()
    first = load_ptr(load_ptr(sources, 0), 0)
    if ptr_is_null(first) != 0:
        return null()
    return pcc_str_member_direct(operation, receiver, first, second, answered)


def _str_type_install_member(slots, tokens, operation: int) -> int:
    name = py_str_member_name(operation)
    if _special_tuple_new(slots, tokens, _STR_TYPE_CAPTURES, 1) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), 0, py_int_from_i64(operation))
    store_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE, py_str_member_signature(operation))
    if _special_adopt(slots, tokens, _STR_TYPE_SIGNATURE) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("string member signature allocation failed"))
    if _special_tuple_new(slots, tokens, _STR_TYPE_WRAPPER, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), 0,
        load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), 1,
        load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE))
    store_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE,
        py_func_new_bound(function_addr("pcc_str_member_entry"), load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), name, null()))
    if _special_adopt(slots, tokens, _STR_TYPE_FUNCTION) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("string member allocation failed"))
    _member_takes_slots(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE),
        load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE),
        global_addr("pcc_str_member_descriptors"), function_addr("pcc_str_member_frame_entry"))
    if py_str_member_takes_receiver(operation) != 0:
        descriptor = global_addr("pcc_str_member_receiver_descriptor")
        store_ptr(descriptor, 0, function_addr("pcc_str_member_receiver_entry"))
        py_func_set_vector_entry(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE), descriptor)
    if operation == _STR_MEMBER_MAKETRANS:
        # A staticmethod is a namespace entry only.
        store_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE,
            py_staticmethod_new(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)))
        if _special_adopt(slots, tokens, _NUMBER_TYPE_DESCRIPTOR) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("string member descriptor allocation failed"))
        if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), name,
                ptr_add(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE), 0) != 0:
            return -1
        _special_drop(slots, tokens, _NUMBER_TYPE_DESCRIPTOR)
    else:
        if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), name,
                ptr_add(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE), 0) != 0:
            return -1
        cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
        before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
        py_class_add_method(cls, name, load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE))
        cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
        if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
            return _special_error(cstr("string member table publication failed"))
    _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    _special_drop(slots, tokens, _STR_TYPE_WRAPPER)
    _special_drop(slots, tokens, _STR_TYPE_SIGNATURE)
    _special_drop(slots, tokens, _STR_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


# bytes and bytearray members (py_bytes_members, operations 1-83, of which
# py_bytes_member_owned names each type's) follow the same pattern: one signature-bearing native
# function per method in each type's namespace. The captures carry the owning type's tag, so a bytes
# method rejects a bytearray receiver and the reverse, as CPython does.
_BYTES_MEMBER_FIRST = 1
_BYTES_MEMBER_LAST = 83


def _bytes_type_member_names():
    """Every member of both types that an instance reaches through its type's
    namespace: ``find`` and five bytearray mutators bind in
    py_obj_ops_dispatch, without a type object."""
    return cstr(' __add__ __buffer__ __contains__ __eq__ __ge__ __getitem__ __gt__ __iter__ __le__ __len__ __lt__ __mod__ __mul__ __ne__ __new__ __repr__ __rmod__ __rmul__ __str__ fromhex maketrans capitalize center count decode endswith expandtabs hex index isalnum isalpha isascii isdigit islower isspace istitle isupper join ljust lower lstrip partition removeprefix removesuffix replace rfind rindex rjust rpartition rsplit rstrip split splitlines startswith strip swapcase title translate upper zfill ')


def _bytearray_type_member_names():
    """The members that only bytearray's namespace answers for."""
    return cstr(' take_bytes __alloc__ __delitem__ __hash__ __iadd__ __imul__ __init__ __reduce__ __reduce_ex__ __release_buffer__ __setitem__ __sizeof__ clear copy remove resize ')


def _bytes_direct_names(tag: int):
    """The members that bind without the type object (py_obj_ops_dispatch),
    and that a call loads from the type like any other."""
    if tag == PY_TYPE_BYTEARRAY:
        return cstr(' find append extend insert pop reverse ')
    return cstr(' find ')


def _bytes_type_special_names():
    """The special methods only the bytes type's namespace answers for."""
    return cstr(' __hash__ __getnewargs__ __bytes__ ')


def _bytes_type_has_member(tag: int, name) -> int:
    if _names_contain(_bytes_type_member_names(), name) != 0:
        return 1
    if tag == PY_TYPE_BYTES and _names_contain(_bytes_type_special_names(), name) != 0:
        return 1
    return 1 if tag == PY_TYPE_BYTEARRAY and _names_contain(_bytearray_type_member_names(), name) != 0 else 0


def _bytes_type_name(tag: int):
    return cstr("bytearray") if tag == PY_TYPE_BYTEARRAY else cstr("bytes")


@c_abi_export("pcc_bytes_member_entry")
def _bytes_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _bytes_member_answer(captures, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))


@c_abi_export("pcc_bytes_member_frame_entry")
def _bytes_member_frame_entry(frame: c_ptr) -> c_ptr:
    """The same from a vector frame: the captures tuple, then the arguments."""
    return _bytes_member_answer(load_ptr(frame, 0), ptr_add(frame, C_POINTER_SIZE))


def _bytes_member_answer(captures: c_ptr, args: c_ptr) -> c_ptr:
    """Call a bytes or bytearray member with the words of its arguments."""
    # Operation and owning tag are immediate tagged integers.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    owner: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
    binding: int = py_bytes_member_binding(operation)
    if binding == 2:
        return py_bytes_maketrans_member(args)
    receiver = load_ptr(args, 0)
    result = null()
    payload = null()
    if binding == 1:
        # A classmethod: the receiver is the class the descriptor bound.
        return py_bytes_fromhex_member(receiver, owner, args)
    if is_tagged_int(receiver) == 0 and load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) == owner:
        payload = receiver
    elif owner == PY_TYPE_BYTES:
        # A bytes subclass instance: the members compute on the exact
        # bytes it holds, as CPython's work on the bytes part of its layout.
        payload = py_bytes_payload(receiver)
    elif owner == PY_TYPE_BYTEARRAY:
        payload = py_bytearray_payload(receiver)
    if ptr_is_null(payload) != 0:
        # A slot wrapper (bytes.__add__) "requires" its type; a method
        # descriptor (bytes.upper) "doesn't apply to" another.
        kind: int = 0 if py_bytes_member_is_slot(operation) != 0 else 1
        _member_receiver_error(kind, _bytes_type_name(owner), py_bytes_member_name(operation), receiver)
    else:
        # The receiver keeps its payload; hold it across allocating helpers.
        py_incref(payload)
        result = py_bytes_member_call(operation, payload, args)
        if owner == PY_TYPE_BYTEARRAY and ptr_eq(payload, receiver) == 0 and ptr_eq(result, payload) != 0:
            # In-place methods return the original instance, not its private storage.
            py_decref(result)
            result = _object_new_ref(receiver)
        py_decref(payload)
    return result


def _bytes_type_install_member(slots, tokens, operation: int, tag: int) -> int:
    name = py_bytes_member_name(operation)
    if _special_tuple_new(slots, tokens, _STR_TYPE_CAPTURES, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), 0, py_int_from_i64(operation))
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), 1, py_int_from_i64(tag))
    store_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE, py_bytes_member_signature(operation))
    if _special_adopt(slots, tokens, _STR_TYPE_SIGNATURE) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("bytes member signature allocation failed"))
    if _special_tuple_new(slots, tokens, _STR_TYPE_WRAPPER, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), 0,
        load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), 1,
        load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE))
    store_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE,
        py_func_new_bound(function_addr("pcc_bytes_member_entry"), load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), name, null()))
    if _special_adopt(slots, tokens, _STR_TYPE_FUNCTION) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("bytes member allocation failed"))
    _member_takes_slots(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE),
        load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE),
        global_addr("pcc_bytes_member_descriptors"), function_addr("pcc_bytes_member_frame_entry"))
    value_slot = ptr_add(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)
    binding: int = py_bytes_member_binding(operation)
    if binding != 0:
        descriptor = null()
        if binding == 1:
            descriptor = py_classmethod_new(load_ptr(value_slot, 0))
        else:
            descriptor = py_staticmethod_new(load_ptr(value_slot, 0))
        store_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE, descriptor)
        if _special_adopt(slots, tokens, _NUMBER_TYPE_DESCRIPTOR) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("bytes member descriptor allocation failed"))
        value_slot = ptr_add(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE)
    if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), name,
            value_slot, 0) != 0:
        return -1
    if binding == 0:
        # A classmethod or staticmethod is a namespace entry only.
        if _bytes_type_publish_method(slots, name) != 0:
            return -1
    _special_drop(slots, tokens, _NUMBER_TYPE_DESCRIPTOR)
    _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    _special_drop(slots, tokens, _STR_TYPE_WRAPPER)
    _special_drop(slots, tokens, _STR_TYPE_SIGNATURE)
    _special_drop(slots, tokens, _STR_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


def _bytes_type_publish_method(slots, name) -> int:
    """Keep the method lookup alias in sync with the builtin namespace."""
    cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
    before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    py_class_add_method(cls, name, load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE))
    cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
    if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
        return _special_error(cstr("bytes member table publication failed"))
    return 0


def _bytes_type_root(tag: int):
    if tag == PY_TYPE_BYTEARRAY:
        return global_addr("pcc_type_cls_bytearray")
    return global_addr("pcc_type_cls_bytes")


def _bytes_type_fill(slots, tokens, tag: int) -> int:
    root = _bytes_type_root(tag)
    if ptr_is_null(load_ptr(root, 0)) == 0:
        return _special_copy(slots, tokens, _STR_TYPE_RESULT, root, 0)
    store_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE,
        py_class_new_builtin(_bytes_type_name(tag), null(), 0, null(), 0))
    if _special_adopt(slots, tokens, _STR_TYPE_CLASS) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("bytes type allocation failed"))
    if _number_type_install_new(slots, tokens, tag) != 0:
        return -1
    operation: int = _BYTES_MEMBER_FIRST
    while operation <= _BYTES_MEMBER_LAST:
        if py_bytes_member_owned(operation, tag) != 0:
            if _bytes_type_install_member(slots, tokens, operation, tag) != 0:
                return -1
        operation = operation + 1
    if tag == PY_TYPE_BYTEARRAY:
        # A mutable type has no hash: the name is None in its namespace.
        store_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE, _object_new_ref(global_load_ptr("py_None")))
        if _special_adopt(slots, tokens, _STR_TYPE_FUNCTION) != 0:
            return -1
        if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), cstr("__hash__"),
                ptr_add(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE), 0) != 0:
            return -1
        # Inherited __hash__ = None is a slot marker. Publish its alias as
        # for a user class defining __eq__ without a hash method.
        if _bytes_type_publish_method(slots, cstr("__hash__")) != 0:
            return -1
        _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    # Failed construction never publishes a half-populated type.
    pcc_gc_store_root(root, load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE))
    return _special_copy(slots, tokens, _STR_TYPE_RESULT,
        ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), 0)


@c_abi_export("py_bytes_type_new")
def py_bytes_type_new(tag: int) -> c_ptr:
    """The bytes (or, for PY_TYPE_BYTEARRAY, bytearray) type object, NEW."""
    made = _special_made(_bytes_type_root(tag))
    if ptr_is_null(made) == 0:
        return made
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_method_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        mutex = _object_new_cache_mutex()
        if ptr_is_null(mutex) == 0 and pcc_mutex_lock(mutex) == 0:
            status = _bytes_type_fill(slots, tokens, tag)
            pcc_mutex_unlock(mutex)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("bytes type initialization failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    return pcc_gc_take_slot(output)


# int and float attributes, methods and special methods (py_number_members,
# operations 1-64) follow the same pattern, with __new__ as tuple's. The data
# attributes (real, imag, numerator, denominator) are properties whose getter
# is the member function, as CPython's getset descriptors bind on attribute
# access; int.from_bytes and float.fromhex are classmethods. bool has no namespace of its own: its type object's base is int, so
# int's members reach True and False. A class deriving from int or float keeps
# that type object in its MRO and its value in the appended payload owner
# (py_number_payload), so the members reach its instances as well.
_NUMBER_MEMBER_FIRST = 1
_NUMBER_MEMBER_LAST = 64
_NUMBER_TYPE_DESCRIPTOR = 6


def _number_type_member_names(tag: int):
    """Every attribute the numeric type answers for an exact receiver."""
    if tag == PY_TYPE_COMPLEX:
        return cstr(' real imag conjugate __add__ __sub__ __mul__ __truediv__ __pow__ __radd__ __rsub__ __rmul__ __rtruediv__ __rpow__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __neg__ __pos__ __abs__ __bool__ __hash__ __repr__ __getnewargs__ __format__ __complex__ from_number __new__ ')
    if tag == PY_TYPE_FLOAT:
        return cstr(' real imag conjugate as_integer_ratio is_integer hex fromhex from_number __add__ __sub__ __mul__ __truediv__ __floordiv__ __mod__ __divmod__ __pow__ __radd__ __rsub__ __rmul__ __rtruediv__ __rfloordiv__ __rmod__ __rdivmod__ __rpow__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __neg__ __pos__ __abs__ __bool__ __int__ __float__ __trunc__ __floor__ __ceil__ __hash__ __repr__ __getnewargs__ __round__ __format__ __new__ ')
    return cstr(' real imag numerator denominator conjugate bit_length bit_count to_bytes from_bytes as_integer_ratio is_integer __add__ __sub__ __mul__ __truediv__ __floordiv__ __mod__ __divmod__ __pow__ __radd__ __rsub__ __rmul__ __rtruediv__ __rfloordiv__ __rmod__ __rdivmod__ __rpow__ __and__ __or__ __xor__ __lshift__ __rshift__ __rand__ __ror__ __rxor__ __rlshift__ __rrshift__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__ __neg__ __pos__ __abs__ __bool__ __int__ __float__ __trunc__ __floor__ __ceil__ __hash__ __repr__ __getnewargs__ __invert__ __index__ __round__ __format__ __sizeof__ __new__ ')


def _number_type_name(tag: int):
    """The name of int, float, complex, memoryview or (for __new__) bytes,
    bytearray, dict, list or set."""
    if tag == PY_TYPE_DICT:
        return cstr("dict")
    if tag == PY_TYPE_LIST:
        return cstr("list")
    if tag == PY_TYPE_SET:
        return cstr("set")
    if tag == PY_TYPE_BYTEARRAY:
        return cstr("bytearray")
    if tag == PY_TYPE_BYTES:
        return cstr("bytes")
    if tag == PY_TYPE_MEMORYVIEW:
        return cstr("memoryview")
    if tag == PY_TYPE_COMPLEX:
        return cstr("complex")
    return cstr("float") if tag == PY_TYPE_FLOAT else cstr("int")


def _number_member_receiver(receiver, owner: int) -> int:
    """Whether ``receiver`` belongs to the type ``owner`` (int: an int, a
    tagged int, a bool or an int subclass instance; float: a float or a
    float subclass instance; complex: a complex or a subclass instance). An instance of a C type
    below float or complex belongs to it too."""
    if is_tagged_int(receiver) != 0:
        return 1 if owner == PY_TYPE_INT else 0
    tag: int = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if _is_c_object(receiver) != 0:
        return 1 if pcc_capi_builtin_kind(pcc_capi_cext_type_for_object(receiver)) == owner else 0
    if _ptr_is_instance(receiver):
        cls = pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
        if py_class_number_base(cls) != owner:
            return 0
        # An instance made without int.__new__ (object.__new__(cls)) has no value.
        if owner == PY_TYPE_COMPLEX:
            return 0 if ptr_is_null(py_complex_payload(receiver)) != 0 else 1
        return 0 if ptr_is_null(py_number_payload(receiver)) != 0 else 1
    if owner != PY_TYPE_INT:
        return 1 if tag == owner else 0
    return 1 if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL else 0


@c_abi_export("pcc_number_member_entry")
def _number_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _number_member_answer(captures, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))


@c_abi_export("pcc_number_member_frame_entry")
def _number_member_frame_entry(frame: c_ptr) -> c_ptr:
    """The same from a vector frame: the captures tuple, then the arguments."""
    return _number_member_answer(load_ptr(frame, 0), ptr_add(frame, C_POINTER_SIZE))


def _number_member_answer(captures: c_ptr, args: c_ptr) -> c_ptr:
    """Call a member of a number type with the words of its arguments."""
    # Operation and owning tag are immediate tagged integers.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    owner: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))
    receiver = load_ptr(args, 0)
    result = null()
    if py_number_member_is_class(operation) != 0:
        # A classmethod: the receiver is the class the descriptor bound.
        result = py_number_class_member_call(operation, owner, receiver, args)
    elif _number_member_receiver(receiver, owner) == 0:
        # A slot wrapper (int.__add__) "requires" its type; a method
        # descriptor (int.bit_length) "doesn't apply to" another.
        kind: int = 0 if py_number_member_is_slot(operation) != 0 else 1
        _member_receiver_error(kind, _number_type_name(owner), py_number_member_name(operation), receiver)
    else:
        # The members compute on the exact value the receiver stands for.
        exact = pcc_capi_builtin_value(receiver)
        if ptr_is_null(exact) == 0:
            result = py_number_member_call(operation, owner, exact, args)
            py_decref(exact)
    return result


# memoryview's members (py_memoryview_runtime, operations 1-38) are installed
# the same way, with their own entry function. Its type has no subclasses.
_VIEW_MEMBER_LAST = 38


@c_abi_export("pcc_memoryview_member_entry")
def _memoryview_member_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _memoryview_member_answer(captures, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))


@c_abi_export("pcc_memoryview_member_frame_entry")
def _memoryview_member_frame_entry(frame: c_ptr) -> c_ptr:
    """The same from a vector frame: the captures tuple, then the arguments."""
    return _memoryview_member_answer(load_ptr(frame, 0), ptr_add(frame, C_POINTER_SIZE))


def _memoryview_member_answer(captures: c_ptr, args: c_ptr) -> c_ptr:
    """Call a member of memoryview with the words of its arguments."""
    # Operation and owning tag are immediate tagged integers.
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    receiver = load_ptr(args, 0)
    result = null()
    if py_memoryview_member_is_class(operation) != 0:
        result = py_memoryview_class_member_call(receiver, args)
    elif (is_tagged_int(receiver) != 0
            or load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_MEMORYVIEW):
        kind: int = 0 if py_memoryview_member_is_slot(operation) != 0 else 1
        _member_receiver_error(kind, cstr("memoryview"), py_memoryview_member_name(operation), receiver)
    else:
        result = py_memoryview_member_call(operation, receiver, args)
    return result


@c_abi_export("pcc_memoryview_new_entry")
def _memoryview_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _number_new(PY_TYPE_MEMORYVIEW, args)


@c_abi_export("pcc_int_new_entry")
def _int_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # The standard binder supplies positional-only cls, *args and **kwargs.
    return _number_new(PY_TYPE_INT, args)


@c_abi_export("pcc_float_new_entry")
def _float_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _number_new(PY_TYPE_FLOAT, args)


@c_abi_export("pcc_complex_new_entry")
def _complex_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _number_new(PY_TYPE_COMPLEX, args)


@c_abi_export("pcc_bytes_new_entry")
def _bytes_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _number_new(PY_TYPE_BYTES, args)


def _instance_with_payload(cls, value):
    """A new instance holding a reference to the value that the caller owns."""
    instance = py_instance_new(cls)
    if ptr_is_null(instance) == 0:
        slot = _instance_builtin_payload_slot(instance, cls)
        if ptr_is_null(slot) != 0:
            _special_error(cstr("builtin subtype has no payload owner slot"))
            py_decref(instance)
            return null()
        pcc_gc_store_field_ptr(instance, slot, value)
    return instance


@c_abi_export("pcc_container_subclass_new")
def _container_subclass_new(container: int, cls_slot, argument, given: int, value_slot, instance_slot) -> int:
    """What the ``__new__`` of list, tuple, dict or set does for a subclass
    that inherits it: 0, or -1 with an exception.

    ``argument`` is the slot of the only positional argument, or NULL, and
    ``given`` whether there is any argument. The caller owns them and the two
    registered empty roots that get the value and the instance. A tuple is
    complete here. A list, dict or set is still empty, and it gets its value
    now only when there is something to put into it.
    """
    if container != PY_TYPE_TUPLE and given == 0:
        # An empty list, dict or set is made on its first use.
        store_ptr(instance_slot, 0, py_instance_new(load_ptr(cls_slot, 0)))
    else:
        if container == PY_TYPE_TUPLE:
            if ptr_is_null(argument) != 0:
                store_ptr(value_slot, 0, py_tuple_new(0))
            else:
                # The tuple that an instance keeps can serve another one.
                source = load_ptr(argument, 0)
                kept = py_inherited_operand(source, cstr("__iter__"), 0)
                store_ptr(value_slot, 0, py_tuple_from_object(source if ptr_is_null(kept) != 0 else kept))
        elif container == PY_TYPE_LIST:
            store_ptr(value_slot, 0, py_list_new(0))
        elif container == PY_TYPE_DICT:
            store_ptr(value_slot, 0, py_dict_new())
        else:
            store_ptr(value_slot, 0, py_set_new())
        if ptr_is_null(load_ptr(value_slot, 0)) != 0:
            return _special_error(cstr("builtin subclass value failed without an exception"))
        store_ptr(instance_slot, 0, _instance_with_payload(load_ptr(cls_slot, 0), load_ptr(value_slot, 0)))
    if ptr_is_null(load_ptr(instance_slot, 0)) != 0:
        return _special_error(cstr("builtin subclass allocation failed without an exception"))
    return 0


@c_abi_export("pcc_container_subclass_fill")
def _container_subclass_fill(container: int, value, argument, named_sources, named: int, keywords) -> int:
    """What the ``__init__`` of list, dict or set does with the empty value
    of a new instance: 0, or -1 with an exception. The finalizer of the class
    sees what is in it until then.

    ``named_sources`` has the slots of ``named`` keyword values and then their
    names, and ``keywords`` is NULL or a dict of them: only dict takes any.
    The caller owns all of them.
    """
    if ptr_is_null(argument) == 0:
        if container == PY_TYPE_LIST:
            py_list_extend(value, load_ptr(argument, 0))
        elif container == PY_TYPE_SET:
            py_set_update(value, load_ptr(argument, 0))
        else:
            py_dict_update_object(value, load_ptr(argument, 0))
    index: int = 0
    while index < named and py_err_occurred() == 0:
        py_dict_set(value, load_ptr(named_sources, (named + index) * C_POINTER_SIZE),
                    load_ptr(load_ptr(named_sources, index * C_POINTER_SIZE), 0))
        index = index + 1
    if ptr_is_null(keywords) == 0 and py_err_occurred() == 0:
        if py_call_validate_kwargs(keywords) != 0:
            return -1
        py_dict_update_object(value, keywords)
    return -1 if py_err_occurred() != 0 else 0


@c_abi_export("pcc_container_subclass_init")
def _container_subclass_init(container: int, receiver, value, argument, named_sources, named: int, keywords) -> int:
    """The ``__init__`` of list, dict or set for ``receiver``, which is or
    keeps ``value``: 0, or -1 with an exception. The other arguments are
    those of _container_subclass_fill."""
    # A dict only adds to what it has.
    if container == PY_TYPE_LIST:
        if py_list_len(value) != 0:
            py_list_clear(value)
    elif container == PY_TYPE_SET:
        if py_set_len(value) != 0:
            py_set_clear(value)
    if py_err_occurred() != 0:
        return -1
    if container == PY_TYPE_LIST and ptr_is_null(argument) == 0 and ptr_eq(load_ptr(argument, 0), receiver) != 0:
        # The list itself twice: its __iter__ is not asked.
        py_list_extend(value, value)
        return -1 if py_err_occurred() != 0 else 0
    return _container_subclass_fill(container, value, argument, named_sources, named, keywords)


@c_abi_export("py_namedtuple_wrap")
def py_namedtuple_wrap(cls, values):
    """The exact-tuple branch of tuple.__new__ for the record factory.

    Both arguments are owned by the caller. Never skip iteration of a
    subtype, the struct sequence check, or the ordinary constructor errors.
    """
    if (pcc_gc_counts_alone() != 0 and _member_tag(values) == PY_TYPE_TUPLE
            and _ptr_is_class(cls)
            and (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0
            and py_class_is_tuple_subclass(cls) != 0 and not _class_is_structseq(cls)):
        return _instance_with_payload(cls, values)
    sentinel = global_load_ptr("py_None")
    py_incref(sentinel)
    return sentinel


def _inherits_bytearray_slot(cls, base, name, record) -> bool:
    """Compare the selected slots, including writes after the class body.
    The graph lock covers both searches. No descriptor is bound here.
    """
    slot = _special_lookup_locked(cls, name, record, 0)
    if ptr_is_null(slot) != 0:
        return False
    return ptr_eq(slot, _special_lookup_locked(base, name, record, 0)) != 0


define_global_i32("pcc_bytearray_construction_map", 2)


@c_abi_export("py_bytearray_subclass_from_bytes")
def py_bytearray_subclass_from_bytes(cls, source):
    """Construct the private bytearray once for inherited new and init.

    The caller selected the metaclass call, one exact bytes operand and
    no keywords. A custom allocator or initializer can observe the empty
    payload and must still get both calls. A finalizer could observe an
    instance whose initialization failed, so decline that case too.
    """
    base = global_load_ptr("pcc_type_cls_bytearray")
    if (ptr_is_null(base) != 0 or ptr_eq(cls, base) != 0 or pcc_gc_counts_alone() == 0
            or _class_mro_holds(cls, base) == 0):
        return null()
    # A positive record belongs to this exact class and mutation epoch.
    # Its payload holds no receiver, data buffer, method or class owner.
    key = ptr_add(cls, PYCLASSOBJECT_MRO_OFFSET)
    if ptr_is_null(_attr_res_find(key, cstr("__init__"), _ATTR_RES_BYTEARRAY_CONSTRUCTION)) != 0:
        epoch: int = _class_attr_cache_epoch()
        record = stack_alloc(2 * C_POINTER_SIZE)
        pcc_py_gc_minor_graph_lock()
        inherited: bool = (_inherits_bytearray_slot(cls, base, cstr("__new__"), record)
                           and _inherits_bytearray_slot(cls, base, cstr("__init__"), record))
        if inherited:
            _special_lookup_locked(cls, cstr("__del__"), record, 0)
            inherited = load_i64(record, 0) == 0
        pcc_py_gc_minor_graph_unlock()
        if not inherited:
            return null()
        _attr_res_store(key, cstr("__init__"), _ATTR_RES_BYTEARRAY_CONSTRUCTION, 1, epoch)
    payload = stack_alloc(2 * C_POINTER_SIZE)
    output = ptr_add(payload, C_POINTER_SIZE)
    store_ptr(payload, 0, null())
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_bytearray_construction_map"), payload)
    store_ptr(payload, 0, py_bytearray_from_obj(source))
    if ptr_is_null(load_ptr(payload, 0)) == 0:
        store_ptr(output, 0, _instance_with_payload(cls, load_ptr(payload, 0)))
        pcc_gc_store_root(payload, null())
    if ptr_is_null(load_ptr(output, 0)) != 0:
        _special_error(cstr("bytearray construction failed without an exception"))
    pcc_gc_frame_leave(payload)
    return pcc_gc_take_slot(output)


@c_abi_export("pcc_bytearray_new_entry")
def _bytearray_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """``bytearray.__new__(cls, ...)``: an empty bytearray; only __init__
    reads the other arguments."""
    cls = py_tuple_get(args, 0)
    if ptr_is_null(cls) != 0:
        return null()
    result = null()
    if not _ptr_is_class(cls):
        _number_new_type_error(PY_TYPE_BYTEARRAY, cls, 0)
    elif _class_mro_holds(cls, global_load_ptr("pcc_type_cls_bytearray")) == 0:
        _number_new_type_error(PY_TYPE_BYTEARRAY, cls, 1)
    else:
        empty = py_tuple_new(0)
        if ptr_is_null(empty) == 0:
            storage = py_builtin_type_construct(PY_TYPE_BYTEARRAY, empty, null())
            py_decref(empty)
            if ptr_is_null(storage) == 0:
                if ptr_eq(cls, global_load_ptr("pcc_type_cls_bytearray")) != 0:
                    result = storage
                else:
                    result = _instance_with_payload(cls, storage)
                    py_decref(storage)
    py_decref(cls)
    return result


@c_abi_export("pcc_class_number_new_type_error")
def _number_new_type_error(tag: int, cls: c_ptr, subtype: int) -> c_ptr:
    return _new_receiver_error(_number_type_name(tag), cls, subtype)


@c_abi_export("pcc_class_new_receiver_error")
def _new_receiver_error(owner, cls: c_ptr, subtype: int) -> c_ptr:
    """CPython's errors for the first argument of ``owner.__new__``: 0 is
    not a type, 1 no subtype of ``owner``."""
    parts = stack_alloc(7 * C_POINTER_SIZE)
    store_ptr(parts, 0, owner)
    if subtype == 0:
        shown = py_obj_type_name(cls)
        if ptr_is_null(shown) != 0:
            return null()
        store_ptr(parts, C_POINTER_SIZE, cstr(".__new__(X): X is not a type object ("))
        store_ptr(parts, 2 * C_POINTER_SIZE, py_str_utf8(shown))
        store_ptr(parts, 3 * C_POINTER_SIZE, cstr(")"))
        _super_raise_message(3, parts, 4)
        py_decref(shown)
        return null()
    name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    store_ptr(parts, C_POINTER_SIZE, cstr(".__new__("))
    store_ptr(parts, 2 * C_POINTER_SIZE, name)
    store_ptr(parts, 3 * C_POINTER_SIZE, cstr("): "))
    store_ptr(parts, 4 * C_POINTER_SIZE, name)
    store_ptr(parts, 5 * C_POINTER_SIZE, cstr(" is not a subtype of "))
    store_ptr(parts, 6 * C_POINTER_SIZE, owner)
    return _super_raise_message(3, parts, 7)


def _immutable_new_input(tag: int, value, exact: int):
    # A subclass of float gets its own float payload. Integers of every
    # size and bytes can retain the original exact immutable value.
    if tag == PY_TYPE_FLOAT and exact == 0:
        return py_float_from_f64(py_float_to_f64(value))
    py_incref(value)
    return value


define_global_i32("pcc_number_new_value_map", 1)


@c_abi_export("pcc_number_new_roots")
def _number_new_roots(method, sources, result_slot) -> int:
    """Try the already selected native allocator with exactly (cls, value).

    The caller guarantees two authoritative roots and no keywords. A
    decline has not called anything observable. After an allocation the
    result or error is final. The source class must have a real numeric
    payload slot. Builtins, conversions and other allocators keep the binder.
    """
    entry = load_ptr(method, _TUPLE_METHOD_ENTRY_OFFSET)
    tag: int = PY_TYPE_INT
    if ptr_eq(entry, function_addr("pcc_float_new_entry")) != 0:
        tag = PY_TYPE_FLOAT
    elif ptr_eq(entry, function_addr("pcc_int_new_entry")) == 0:
        return 1
    cls_slot = load_ptr(sources, 0)
    value_slot = load_ptr(sources, C_POINTER_SIZE)
    cls = load_ptr(cls_slot, 0)
    if (not _ptr_is_class(cls) or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0
            or _member_tag(load_ptr(value_slot, 0)) != tag or py_class_number_base(cls) != tag
            or py_obj_call_context_is_deferred() != 0):
        return 1
    payload = stack_alloc(C_POINTER_SIZE)
    store_ptr(payload, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_number_new_value_map"), payload)
    store_ptr(payload, 0, _immutable_new_input(tag, load_ptr(value_slot, 0), 0))
    status: int = -1
    if ptr_is_null(load_ptr(payload, 0)) == 0:
        store_ptr(result_slot, 0, _instance_with_payload(load_ptr(cls_slot, 0), load_ptr(payload, 0)))
        if ptr_is_null(load_ptr(result_slot, 0)) == 0:
            status = pcc_gc_publish_owned_root(result_slot)
        pcc_gc_store_root(payload, null())
    pcc_gc_frame_leave(payload)
    if status != 0:
        return _special_error(cstr("number construction failed without an exception"))
    return 0


def _number_new_value(tag: int, positional, keywords, exact: int):
    """NEW immutable value for a validated int, float or bytes allocator.

    With one argument of the exact builtin type there is no conversion
    protocol to invoke. The positional tuple owns the value during the
    check. A float subclass needs a distinct backing float, as in the
    general constructor. Keep arbitrary precision ints intact.
    """
    if ((tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_BYTES)
            and py_tuple_len(positional) == 1
            and (ptr_eq(keywords, global_load_ptr("py_None")) != 0
                 or (_member_tag(keywords) == PY_TYPE_DICT and py_dict_len(keywords) == 0))):
        value = pcc_gc_load_ptr(positional, ptr_add(positional, PYTUPLEOBJECT_ITEMS_OFFSET))
        if _member_tag(value) == tag:
            return _immutable_new_input(tag, value, exact)
    return py_builtin_type_construct(tag, positional, keywords)


def _number_new(tag: int, args: c_ptr) -> c_ptr:
    """``int.__new__(cls, *args, **kwargs)`` (also float, complex and bytes): the
    value ``int(*args, **kwargs)`` computes, held by a new ``cls`` instance
    when ``cls`` is a subclass. NEW, or NULL with the exception set."""
    cls = py_tuple_get(args, 0)
    positional = py_tuple_get(args, 1)
    keywords = py_tuple_get(args, 2)
    result = null()
    if ptr_is_null(cls) == 0 and ptr_is_null(positional) == 0 and ptr_is_null(keywords) == 0:
        root = _bytes_type_root(tag) if tag == PY_TYPE_BYTES else _number_type_root(tag)
        exact: int = ptr_eq(cls, pcc_gc_load_ptr(null(), root))
        if not _ptr_is_class(cls):
            _number_new_type_error(tag, cls, 0)
        elif exact == 0 and tag == PY_TYPE_BYTES and py_class_is_bytes_subclass(cls) == 0:
            _number_new_type_error(tag, cls, 1)
        elif exact == 0 and tag == PY_TYPE_MEMORYVIEW:
            _number_new_type_error(tag, cls, 1)
        elif exact == 0 and tag != PY_TYPE_BYTES and py_class_number_base(cls) != tag:
            _number_new_type_error(tag, cls, 1)
        elif ptr_eq(cls, global_load_ptr("pcc_type_cls_bool")) != 0:
            _new_unsafe_error(pcc_gc_load_ptr(null(), root), cls, cls)
        elif tag == PY_TYPE_INT and py_tuple_len(positional) > 2:
            # A subtype reaches long_new's clinic, not int()'s vectorcall
            # check: "int() takes at most 2 arguments (3 given)".
            given: int = py_tuple_len(positional)
            if ptr_eq(keywords, global_load_ptr("py_None")) == 0 and _member_tag(keywords) == PY_TYPE_DICT:
                given = given + py_dict_len(keywords)
            message = stack_alloc(64)
            at: int = _super_append(message, 0, cstr("int() takes at most 2 arguments ("))
            at = _object_decimal_append(message, at, given)
            at = _super_append(message, at, cstr(" given)"))
            store_i8(message, at, 0)
            py_raise_owned(py_exc_new(3, message))
        else:
            value = _number_new_value(tag, positional, keywords, exact)
            if ptr_is_null(value) == 0:
                if exact != 0:
                    result = value
                else:
                    result = _instance_with_payload(cls, value)
                    py_decref(value)
    py_decref(keywords)
    py_decref(positional)
    py_decref(cls)
    if ptr_is_null(result) != 0 and py_err_occurred() == 0:
        _special_error(cstr("number construction failed without an exception"))
    return result


@c_abi_export("py_native_member_is_slot")
def py_native_member_is_slot(fn: c_ptr) -> int:
    """Whether ``fn`` is a native str, bytes, int, float or memoryview member that CPython
    makes a slot wrapper (str.__add__, int.__neg__): its argument errors
    read "expected 1 argument, got 0" rather than a method's wording."""
    if ptr_is_null(fn) != 0 or is_tagged_int(fn) != 0:
        return 0
    if load_i32(fn, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return 0
    entry = load_ptr(fn, _TUPLE_METHOD_ENTRY_OFFSET)
    text: int = ptr_eq(entry, function_addr("pcc_str_member_entry"))
    viewed: int = ptr_eq(entry, function_addr("pcc_memoryview_member_entry"))
    byte_member: int = ptr_eq(entry, function_addr("pcc_bytes_member_entry"))
    if (text == 0 and viewed == 0 and byte_member == 0
            and ptr_eq(entry, function_addr("pcc_number_member_entry")) == 0):
        return 0
    operation: int = -1
    pcc_py_gc_minor_graph_lock()
    captures = pcc_gc_resolve_root_slot_unlocked(ptr_add(fn, _TUPLE_METHOD_CAPTURES_OFFSET), 0)
    if ptr_is_null(captures) == 0 and is_tagged_int(captures) == 0 and py_tuple_len(captures) == 2:
        # ((operation, ...), signature).
        inner = pcc_gc_resolve_root_slot_unlocked(ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET), 0)
        operation = _member_capture_int(inner, 0)
    pcc_py_gc_minor_graph_unlock()
    if operation < 0:
        return 0
    if text != 0:
        return py_str_member_is_slot(operation)
    if viewed != 0:
        return py_memoryview_member_is_slot(operation)
    if byte_member != 0:
        return py_bytes_member_is_slot(operation)
    return py_number_member_is_slot(operation)


@c_abi_export("py_member_owner_name")
def py_member_owner_name(receiver: c_ptr) -> c_ptr:
    """NEW str naming what a bound native method's errors show for its
    receiver: a class's own name for a classmethod's class (F.fromhex()),
    else the receiver's type name (bool.bit_length())."""
    if _ptr_is_class(receiver):
        name = load_ptr(receiver, PYCLASSOBJECT_NAME_OFFSET)
        if ptr_is_null(name) == 0:
            return py_str_new(name, strlen(name))
    return py_obj_type_name(receiver)


def _member_capture_int(captures, index: int) -> int:
    """Tagged-int item ``index`` of a member's captures tuple, or -1."""
    if ptr_is_null(captures) != 0 or is_tagged_int(captures) != 0:
        return -1
    if load_i32(captures, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return -1
    if py_tuple_len(captures) <= index:
        return -1
    item = pcc_gc_resolve_root_slot_unlocked(
        ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE), 0)
    if is_tagged_int(item) == 0:
        return -1
    return untag_int(item)


@c_abi_export("py_native_member_is_static")
def py_native_member_is_static(fn: c_ptr) -> int:
    """Whether the native member ``fn`` (py_native_member_owner) is the
    function of a staticmethod, the maketrans of str, bytes or bytearray."""
    entry = load_ptr(fn, _TUPLE_METHOD_ENTRY_OFFSET)
    text: int = ptr_eq(entry, function_addr("pcc_str_member_entry"))
    if text == 0 and ptr_eq(entry, function_addr("pcc_bytes_member_entry")) == 0:
        return 0
    operation: int = 0
    pcc_py_gc_minor_graph_lock()
    captures = pcc_gc_resolve_root_slot_unlocked(ptr_add(fn, _TUPLE_METHOD_CAPTURES_OFFSET), 0)
    if ptr_is_null(captures) == 0 and is_tagged_int(captures) == 0:
        inner = pcc_gc_resolve_root_slot_unlocked(ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET), 0)
        operation = _member_capture_int(inner, 0)
    pcc_py_gc_minor_graph_unlock()
    if text != 0:
        return 1 if operation == _STR_MEMBER_MAKETRANS else 0
    return 1 if operation > 0 and py_bytes_member_binding(operation) == 2 else 0


@c_abi_export("py_native_member_owner")
def py_native_member_owner(fn: c_ptr) -> c_ptr:
    """The defining type's name, a static C string, when ``fn`` is a native
    method of str, bytes, bytearray, memoryview, int or float (bool reaches int's);
    NULL for any other object.

    The function binder words such a method's argument errors as CPython
    words a method descriptor's (``str.upper() takes no arguments``).
    str.__len__ is a slot wrapper in CPython and is not included.
    """
    if ptr_is_null(fn) != 0 or is_tagged_int(fn) != 0:
        return null()
    if load_i32(fn, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    # The installed entries are compared by exported address; a bare
    # function name here would be a function object, never equal.
    entry = load_ptr(fn, _TUPLE_METHOD_ENTRY_OFFSET)
    if ptr_eq(entry, function_addr("pcc_str_member_entry")) != 0:
        return cstr("str")
    if ptr_eq(entry, function_addr("pcc_memoryview_member_entry")) != 0:
        return cstr("memoryview")
    search: int = ptr_eq(entry, function_addr("pcc_str_method_entry"))
    bytes_member: int = ptr_eq(entry, function_addr("pcc_bytes_member_entry"))
    if search == 0 and bytes_member == 0 and ptr_eq(entry, function_addr("pcc_number_member_entry")) == 0:
        return null()
    owner: int = -1
    pcc_py_gc_minor_graph_lock()
    captures = pcc_gc_resolve_root_slot_unlocked(ptr_add(fn, _TUPLE_METHOD_CAPTURES_OFFSET), 0)
    if search != 0:
        # (operation,): every descriptor but __len__.
        if _member_capture_int(captures, 0) != _STR_METHOD_LEN:
            owner = PY_TYPE_STR
    elif ptr_is_null(captures) == 0 and is_tagged_int(captures) == 0 and py_tuple_len(captures) == 2:
        # ((operation, owning tag), signature).
        inner = pcc_gc_resolve_root_slot_unlocked(ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET), 0)
        owner = _member_capture_int(inner, 1)
    pcc_py_gc_minor_graph_unlock()
    if owner == PY_TYPE_STR:
        return cstr("str")
    if bytes_member != 0 and (owner == PY_TYPE_BYTES or owner == PY_TYPE_BYTEARRAY):
        return _bytes_type_name(owner)
    if bytes_member == 0 and (owner == PY_TYPE_INT or owner == PY_TYPE_FLOAT or owner == PY_TYPE_COMPLEX):
        return _number_type_name(owner)
    return null()


def _number_type_install_member(slots, tokens, operation: int, tag: int) -> int:
    viewed: int = 1 if tag == PY_TYPE_MEMORYVIEW else 0
    # Raw pointers are selected with statements: a conditional expression
    # would retain them as objects.
    name = py_number_member_name(operation)
    data: int = py_number_member_is_data(operation)
    classmethod: int = py_number_member_is_class(operation)
    if viewed != 0:
        name = py_memoryview_member_name(operation)
        data = py_memoryview_member_is_data(operation)
        classmethod = py_memoryview_member_is_class(operation)
    if _special_tuple_new(slots, tokens, _STR_TYPE_CAPTURES, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), 0, py_int_from_i64(operation))
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), 1, py_int_from_i64(tag))
    if viewed != 0:
        store_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE, py_memoryview_member_signature(operation))
    else:
        store_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE, py_number_member_signature(operation))
    if _special_adopt(slots, tokens, _STR_TYPE_SIGNATURE) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("number member signature allocation failed"))
    if _special_tuple_new(slots, tokens, _STR_TYPE_WRAPPER, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), 0,
        load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), 1,
        load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE))
    entry = function_addr("pcc_number_member_entry")
    if viewed != 0:
        entry = function_addr("pcc_memoryview_member_entry")
    store_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE,
        py_func_new_bound(entry, load_ptr(slots, _STR_TYPE_WRAPPER * C_POINTER_SIZE), name, null()))
    if _special_adopt(slots, tokens, _STR_TYPE_FUNCTION) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("number member allocation failed"))
    descriptors = global_addr("pcc_number_member_descriptors")
    frame_entry = function_addr("pcc_number_member_frame_entry")
    if viewed != 0:
        descriptors = global_addr("pcc_view_member_descriptors")
        frame_entry = function_addr("pcc_memoryview_member_frame_entry")
    _member_takes_slots(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE),
        load_ptr(slots, _STR_TYPE_SIGNATURE * C_POINTER_SIZE), descriptors, frame_entry)
    value_slot = ptr_add(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)
    if data != 0 or classmethod != 0:
        if data != 0:
            store_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE,
                py_property_new(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE), null(), null()))
        else:
            store_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE,
                py_classmethod_new(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)))
        if _special_adopt(slots, tokens, _NUMBER_TYPE_DESCRIPTOR) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("number attribute descriptor allocation failed"))
        value_slot = ptr_add(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE)
    if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), name, value_slot, 0) != 0:
        return -1
    if data == 0 and classmethod == 0:
        # Methods keep the borrowed native-table alias the other builtin
        # types publish; a property or classmethod is a namespace entry
        # only, as a user class's is.
        cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
        before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
        py_class_add_method(cls, name, load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE))
        cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
        if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
            return _special_error(cstr("number member table publication failed"))
    _special_drop(slots, tokens, _NUMBER_TYPE_DESCRIPTOR)
    _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    _special_drop(slots, tokens, _STR_TYPE_WRAPPER)
    _special_drop(slots, tokens, _STR_TYPE_SIGNATURE)
    _special_drop(slots, tokens, _STR_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


def _number_type_install_new(slots, tokens, tag: int) -> int:
    """``__new__``: a staticmethod in the namespace, as tuple's, and the
    plain function in the native table, where a subclass's class call
    (py_class_lookup) finds it."""
    store_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE, _object_new_captures())
    if _special_adopt(slots, tokens, _STR_TYPE_CAPTURES) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("number allocator signature allocation failed"))
    entry = function_addr("pcc_int_new_entry")
    if tag == PY_TYPE_FLOAT:
        entry = function_addr("pcc_float_new_entry")
    elif tag == PY_TYPE_COMPLEX:
        entry = function_addr("pcc_complex_new_entry")
    elif tag == PY_TYPE_BYTES:
        entry = function_addr("pcc_bytes_new_entry")
    elif tag == PY_TYPE_BYTEARRAY:
        entry = function_addr("pcc_bytearray_new_entry")
    elif tag == PY_TYPE_MEMORYVIEW:
        entry = function_addr("pcc_memoryview_new_entry")
    store_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE,
        py_func_new_bound(entry, load_ptr(slots, _STR_TYPE_CAPTURES * C_POINTER_SIZE), cstr("__new__"), null()))
    if _special_adopt(slots, tokens, _STR_TYPE_FUNCTION) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("number allocator allocation failed"))
    if _allocator_describe(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE),
            load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)) != 0:
        return -1
    store_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE,
        py_staticmethod_new(load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, _NUMBER_TYPE_DESCRIPTOR) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("number static allocator descriptor allocation failed"))
    if py_class_write_namespace_slots(ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), cstr("__new__"),
            ptr_add(slots, _NUMBER_TYPE_DESCRIPTOR * C_POINTER_SIZE), 0) != 0:
        return -1
    cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
    before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    py_class_add_method(cls, cstr("__new__"), load_ptr(slots, _STR_TYPE_FUNCTION * C_POINTER_SIZE))
    cls = load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)
    if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
        return _special_error(cstr("number allocator table publication failed"))
    _special_drop(slots, tokens, _NUMBER_TYPE_DESCRIPTOR)
    _special_drop(slots, tokens, _STR_TYPE_FUNCTION)
    _special_drop(slots, tokens, _STR_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


def _number_type_root(tag: int):
    if tag == PY_TYPE_COMPLEX:
        return global_addr("pcc_type_cls_complex")
    if tag == PY_TYPE_FLOAT:
        return global_addr("pcc_type_cls_float")
    if tag == PY_TYPE_MEMORYVIEW:
        return global_addr("pcc_type_cls_memoryview")
    return global_addr("pcc_type_cls_int")


def _number_type_fill(slots, tokens, tag: int) -> int:
    root = _number_type_root(tag)
    if ptr_is_null(load_ptr(root, 0)) == 0:
        return _special_copy(slots, tokens, _STR_TYPE_RESULT, root, 0)
    store_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE,
        py_class_new_builtin(_number_type_name(tag), null(), 0, null(), 0))
    if _special_adopt(slots, tokens, _STR_TYPE_CLASS) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("number type allocation failed"))
    if _number_type_install_new(slots, tokens, tag) != 0:
        return -1
    operation: int = _NUMBER_MEMBER_FIRST
    last: int = _VIEW_MEMBER_LAST if tag == PY_TYPE_MEMORYVIEW else _NUMBER_MEMBER_LAST
    while operation <= last:
        if tag == PY_TYPE_MEMORYVIEW or py_number_member_owned(operation, tag) != 0:
            if _number_type_install_member(slots, tokens, operation, tag) != 0:
                return -1
        operation = operation + 1
    # Failed construction never publishes a half-populated type.
    pcc_gc_store_root(root, load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE))
    return _special_copy(slots, tokens, _STR_TYPE_RESULT,
        ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), 0)


@c_abi_export("py_number_type_new")
def py_number_type_new(tag: int) -> c_ptr:
    """The int type object, or float, complex or memoryview by its ``tag``,
    NEW."""
    made = _special_made(_number_type_root(tag))
    if ptr_is_null(made) == 0:
        return made
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_method_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        mutex = _object_new_cache_mutex()
        if ptr_is_null(mutex) == 0 and pcc_mutex_lock(mutex) == 0:
            status = _number_type_fill(slots, tokens, tag)
            pcc_mutex_unlock(mutex)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("number type initialization failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    return pcc_gc_take_slot(output)


def _str_type_fill(slots, tokens) -> int:
    if ptr_is_null(global_load_ptr("pcc_type_cls_str")) == 0:
        return _special_copy(slots, tokens, _STR_TYPE_RESULT, global_addr("pcc_type_cls_str"), 0)
    store_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE,
        py_class_new_builtin(cstr("str"), null(), 0, null(), 0))
    if _special_adopt(slots, tokens, _STR_TYPE_CLASS) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("str type allocation failed"))
    operation: int = _STR_METHOD_COUNT
    while operation <= _STR_METHOD_LEN:
        if _str_type_install_method(slots, tokens, operation) != 0:
            return -1
        operation = operation + 1
    operation = _STR_MEMBER_FIRST
    while operation <= _STR_MEMBER_LAST:
        if _str_type_install_member(slots, tokens, operation) != 0:
            return -1
        operation = operation + 1
    # Failed construction never publishes a half-populated type.
    pcc_gc_store_root(global_addr("pcc_type_cls_str"), load_ptr(slots, _STR_TYPE_CLASS * C_POINTER_SIZE))
    return _special_copy(slots, tokens, _STR_TYPE_RESULT,
        ptr_add(slots, _STR_TYPE_CLASS * C_POINTER_SIZE), 0)


@c_abi_export("py_str_type_new")
def py_str_type_new() -> c_ptr:
    made = _special_made(global_addr("pcc_type_cls_str"))
    if ptr_is_null(made) == 0:
        return made
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_method_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        mutex = _object_new_cache_mutex()
        if ptr_is_null(mutex) == 0 and pcc_mutex_lock(mutex) == 0:
            status = _str_type_fill(slots, tokens)
            pcc_mutex_unlock(mutex)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("str type initialization failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    return pcc_gc_take_slot(output)


# list.sort reached as a method object (getattr, or a call with unpacked
# arguments): CPython's list_sort_impl over this counted-lease frame.
_LIST_SORT_RECEIVER = 1
_LIST_SORT_ARGS = 2
_LIST_SORT_KWARGS = 3
_LIST_SORT_KEY = 4
_LIST_SORT_WORKING = 5
_LIST_SORT_SORTED = 6
_LIST_SORT_NAMES = 7
_LIST_SORT_NAME = 8
_LIST_SORT_VALUE = 9
_LIST_SORT_RESULT = 12
define_global_i32("pcc_list_sort_borrowed_map", -3)


def _list_sort_keywords(slots, tokens) -> int:
    """Bind ``key=`` and ``reverse=``, the only, keyword-only, parameters.

    The reverse flag (0/1), or -1 with CPython's TypeError raised.
    """
    reverse: int = 0
    truth: int = 0
    at: int = 0
    offset: int = 0
    message = stack_alloc(160)
    kwargs = load_ptr(slots, _LIST_SORT_KWARGS * C_POINTER_SIZE)
    if ptr_is_null(kwargs) != 0 or is_tagged_int(kwargs) != 0:
        return 0
    if load_i32(kwargs, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT or py_dict_len(kwargs) == 0:
        return 0
    store_ptr(slots, _LIST_SORT_NAMES * C_POINTER_SIZE, py_dict_keys(kwargs))
    if _special_adopt(slots, tokens, _LIST_SORT_NAMES) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _LIST_SORT_NAMES * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("list.sort keyword names allocation failed"))
    count: int = py_list_len(load_ptr(slots, _LIST_SORT_NAMES * C_POINTER_SIZE))
    index: int = 0
    while index < count and reverse >= 0:
        store_ptr(slots, _LIST_SORT_NAME * C_POINTER_SIZE,
            py_list_get(load_ptr(slots, _LIST_SORT_NAMES * C_POINTER_SIZE), index))
        if _special_adopt(slots, tokens, _LIST_SORT_NAME) != 0:
            return -1
        name = load_ptr(slots, _LIST_SORT_NAME * C_POINTER_SIZE)
        if ptr_is_null(py_str_payload(name)) != 0:
            py_raise_owned(py_exc_new(3, cstr("keywords must be strings")))
            return -1
        store_ptr(slots, _LIST_SORT_VALUE * C_POINTER_SIZE,
            py_dict_get(load_ptr(slots, _LIST_SORT_KWARGS * C_POINTER_SIZE), name))
        if _special_adopt(slots, tokens, _LIST_SORT_VALUE) != 0:
            return -1
        text = py_str_utf8(py_str_payload(load_ptr(slots, _LIST_SORT_NAME * C_POINTER_SIZE)))
        if _strs_eq(text, cstr("key")) != 0:
            value = load_ptr(slots, _LIST_SORT_VALUE * C_POINTER_SIZE)
            if ptr_is_null(value) == 0 and ptr_eq(value, global_load_ptr("py_None")) == 0:
                if _special_copy(slots, tokens, _LIST_SORT_KEY,
                        ptr_add(slots, _LIST_SORT_VALUE * C_POINTER_SIZE), 0) != 0:
                    return -1
        elif _strs_eq(text, cstr("reverse")) != 0:
            truth = py_obj_truthy(load_ptr(slots, _LIST_SORT_VALUE * C_POINTER_SIZE))
            if py_err_occurred() != 0:
                return -1
            reverse = 1 if truth != 0 else 0
        else:
            at = 0
            prefix = cstr("sort() got an unexpected keyword argument '")
            while load_i8(prefix, at) != 0:
                store_i8(message, at, load_i8(prefix, at))
                at = at + 1
            offset = 0
            while offset < 100 and load_i8(text, offset) != 0:
                store_i8(message, at, load_i8(text, offset))
                at = at + 1
                offset = offset + 1
            store_i8(message, at, 39)
            store_i8(message, at + 1, 0)
            py_raise_owned(py_exc_new(3, message))
            return -1
        _special_drop(slots, tokens, _LIST_SORT_VALUE)
        _special_drop(slots, tokens, _LIST_SORT_NAME)
        index = index + 1
    return reverse


def _list_sort_body(slots, tokens) -> int:
    args = load_ptr(slots, _LIST_SORT_ARGS * C_POINTER_SIZE)
    if ptr_is_null(args) == 0 and is_tagged_int(args) == 0:
        given: int = 0
        if load_i32(args, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
            given = py_tuple_len(args)
        if given > 2:
            parts = stack_alloc(3 * C_POINTER_SIZE)
            number = stack_alloc(24)
            store_ptr(parts, 0, cstr("sort() takes at most 2 arguments ("))
            store_ptr(parts, C_POINTER_SIZE, _member_decimal(number, given))
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr(" given)"))
            _super_raise_message(3, parts, 3)
            return -1
        if given != 0:
            py_raise_owned(py_exc_new(3, cstr("sort() takes no positional arguments")))
            return -1
    reverse: int = _list_sort_keywords(slots, tokens)
    if reverse < 0:
        return -1
    if _list_sort_apply(slots, tokens, reverse) != 0:
        return -1
    none = global_load_ptr("py_None")
    py_incref(none)
    store_ptr(slots, _LIST_SORT_RESULT * C_POINTER_SIZE, none)
    return _special_adopt(slots, tokens, _LIST_SORT_RESULT)


def _list_sort_apply(slots, tokens, reverse: int) -> int:
    """Sort the receiver slot in place by the optional key slot: 0, or -1
    with the exception set. Every operand stays in this frame's leased slots
    while keys and comparisons run arbitrary code."""
    if (ptr_is_null(load_ptr(slots, _LIST_SORT_KEY * C_POINTER_SIZE)) != 0
            and pcc_list_sort_plain(load_ptr(slots, _LIST_SORT_RECEIVER * C_POINTER_SIZE), reverse) != 0):
        return 0
    # CPython exposes an empty receiver while keys and comparisons run; the
    # working copy owns every original item meanwhile.
    store_ptr(slots, _LIST_SORT_WORKING * C_POINTER_SIZE,
        py_list_copy(load_ptr(slots, _LIST_SORT_RECEIVER * C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, _LIST_SORT_WORKING) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _LIST_SORT_WORKING * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("list.sort working copy allocation failed"))
    py_list_clear(load_ptr(slots, _LIST_SORT_RECEIVER * C_POINTER_SIZE))
    key_slot = null()
    if ptr_is_null(load_ptr(slots, _LIST_SORT_KEY * C_POINTER_SIZE)) == 0:
        key_slot = ptr_add(slots, _LIST_SORT_KEY * C_POINTER_SIZE)
    # The merge sort keeps ties stable for reverse=True as well.
    status: int = py_obj_sorted_slots(ptr_add(slots, _LIST_SORT_WORKING * C_POINTER_SIZE),
        key_slot, null(), reverse, ptr_add(slots, _LIST_SORT_SORTED * C_POINTER_SIZE))
    if status == 0:
        status = _special_adopt(slots, tokens, _LIST_SORT_SORTED)
    receiver = load_ptr(slots, _LIST_SORT_RECEIVER * C_POINTER_SIZE)
    modified: int = 1 if py_list_len(receiver) != 0 else 0
    py_list_clear(receiver)
    if status != 0:
        # A key or comparison failed: the receiver keeps every original item.
        py_list_extend(load_ptr(slots, _LIST_SORT_RECEIVER * C_POINTER_SIZE),
            load_ptr(slots, _LIST_SORT_WORKING * C_POINTER_SIZE))
        return -1
    py_list_extend(load_ptr(slots, _LIST_SORT_RECEIVER * C_POINTER_SIZE),
        load_ptr(slots, _LIST_SORT_SORTED * C_POINTER_SIZE))
    if py_err_occurred() != 0:
        return -1
    if modified != 0:
        py_raise_owned(py_exc_new(2, cstr("list modified during sort")))
        return -1
    return 0


@c_abi_export("py_list_sort_keyed")
def py_list_sort_keyed(receiver, key, reverse: int) -> int:
    """``lst.sort(key=key, reverse=reverse)`` for compiled code, over this
    frame's leased slots like sorted(): 0, or -1 with the exception set. A
    NULL key sorts by the items themselves."""
    if ptr_is_null(key) != 0 and pcc_list_sort_plain(receiver, 1 if reverse != 0 else 0) != 0:
        return 0
    borrowed = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    store_ptr(borrowed, C_POINTER_SIZE, key)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_list_sort_borrowed_map"), borrowed)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _LIST_SORT_RECEIVER, borrowed, 1)
        if status == 0 and ptr_is_null(key) == 0:
            status = _special_copy(slots, tokens, _LIST_SORT_KEY, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _list_sort_apply(slots, tokens, 1 if reverse != 0 else 0)
    if status != 0:
        _special_error(cstr("list.sort failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(borrowed)
    return status


@c_abi_export("py_list_sort_call")
def py_list_sort_call(receiver, args, kwargs) -> c_ptr:
    """``list.sort(*, key=None, reverse=False)`` called through a method
    object: None, or NULL with the exception set."""
    borrowed = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    store_ptr(borrowed, C_POINTER_SIZE, args)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_list_sort_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_method_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _LIST_SORT_RECEIVER, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, _LIST_SORT_ARGS, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, _LIST_SORT_KWARGS, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _list_sort_body(slots, tokens)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("list.sort failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("py_str_getattr")
def py_str_getattr(receiver: c_ptr, name: c_ptr) -> c_ptr:
    # Do not expose a base-object fallback as an unimplemented str descriptor.
    if _names_contain(_str_type_member_names(), name) == 0:
        return null()
    # Exact str only. Subclasses retain ordinary hooks, instance attributes,
    # overrides, and C3 lookup through their namespace-owned base descriptors.
    return _builtin_text_getattr(receiver, name, PY_TYPE_STR)


@c_abi_export("py_number_getattr")
def py_number_getattr(receiver: c_ptr, name: c_ptr, tag: int) -> c_ptr:
    """An attribute of an exact int, bool, float or complex receiver (``tag``) from
    its type's namespace: a bound method or a data attribute's value; NULL
    without an error when the type has no such member."""
    owner: int = tag
    if tag == PY_TYPE_BOOL:
        owner = PY_TYPE_INT
    if _names_contain(_number_type_member_names(owner), name) == 0:
        return null()
    return _builtin_text_getattr(receiver, name, owner)


@c_abi_export("py_memoryview_getattr")
def py_memoryview_getattr(receiver: c_ptr, name: c_ptr) -> c_ptr:
    """A data attribute's value or a bound method of a memoryview, NEW; NULL
    without an error when the type has no such member."""
    operation: int = py_memoryview_member_operation(name)
    if operation == 0:
        return null()
    if py_memoryview_member_is_data(operation) != 0:
        return py_memoryview_member_call(operation, receiver, null())
    return _builtin_text_getattr(receiver, name, PY_TYPE_MEMORYVIEW)


@c_abi_export("py_builtin_method_for_call")
def py_builtin_method_for_call(receiver: c_ptr, name: c_ptr) -> c_ptr:
    """The native method ``name`` of an exact str, bytes, bytearray, int,
    bool, float or memoryview receiver's type, unbound and NEW, for a call that passes
    the receiver first, as CPython's LOAD_METHOD calls a method descriptor:
    ``True.bit_length(1)`` then names int, the defining type, where the
    bound ``getattr(True, "bit_length")`` names bool. NULL without an error
    for a data attribute, a classmethod, ``__new__``, a name the type lacks
    or a type object not built yet; the caller then binds as before. NULL with
    an error when the type cannot be built."""
    tag: int = PY_TYPE_INT
    if is_tagged_int(receiver) == 0:
        tag = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    root = null()
    if tag == PY_TYPE_STR:
        root = global_addr("pcc_type_cls_str")
    elif tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        root = _number_type_root(PY_TYPE_INT)
    elif tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX or tag == PY_TYPE_MEMORYVIEW:
        root = _number_type_root(tag)
    elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        root = _bytes_type_root(tag)
    else:
        return null()
    cls = load_ptr(root, 0)
    if ptr_is_null(cls) != 0:
        # The other members' first use makes the type.
        if tag != PY_TYPE_BYTEARRAY and tag != PY_TYPE_BYTES:
            return null()
        if _names_contain(_bytes_direct_names(tag), name) == 0:
            return null()
        made = py_bytes_type_new(tag)
        if ptr_is_null(made) != 0:
            return null()
        py_decref(made)
        cls = load_ptr(root, 0)
    # A method found here before. A write to any class retires the record.
    known = _attr_res_find(cls, name, _ATTR_RES_METHOD)
    if ptr_is_null(known) == 0:
        held = _attr_res_hold(known)
        if ptr_is_null(held) == 0:
            return held
    epoch: int = _class_attr_cache_epoch()
    table = null()
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        table = _number_type_member_names(PY_TYPE_INT)
    elif tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX:
        table = _number_type_member_names(tag)
    elif tag == PY_TYPE_STR:
        table = _str_type_member_names()
    elif tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        table = _bytes_type_member_names()
        if _names_contain(_bytes_direct_names(tag), name) != 0:
            table = _bytes_direct_names(tag)
        elif tag == PY_TYPE_BYTEARRAY and _names_contain(_bytearray_type_member_names(), name) != 0:
            table = _bytearray_type_member_names()
        elif tag == PY_TYPE_BYTES and _names_contain(_bytes_type_special_names(), name) != 0:
            table = _bytes_type_special_names()
    elif py_memoryview_member_operation(name) == 0:
        return null()
    if (ptr_is_null(table) == 0 and _names_contain(table, name) == 0) or _strs_eq(name, cstr("__new__")) != 0:
        return null()
    # The published type's method table holds its methods only: properties
    # and classmethods live in the namespace alone.
    func = _class_lookup_in_mro(cls, name)
    if ptr_is_null(func) != 0 or is_tagged_int(func) != 0:
        return null()
    if load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return null()
    _attr_res_store(cls, name, _ATTR_RES_METHOD, ptr_to_int(func), epoch)
    py_incref(func)
    return func


@c_abi_export("py_bytes_getattr")
def py_bytes_getattr(receiver: c_ptr, name: c_ptr) -> c_ptr:
    """A method of an exact bytes or bytearray receiver, bound; NULL otherwise."""
    tag: int = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if _bytes_type_has_member(tag, name) == 0:
        return null()
    return _builtin_text_getattr(receiver, name, tag)


def _special_bool_classmethod(slots) -> int:
    """1 when slot 5 holds a classmethod looked up for a bool receiver
    (slot 1) in the int namespace, whose owner differs from its type."""
    receiver = load_ptr(slots, C_POINTER_SIZE)
    descriptor = load_ptr(slots, 5 * C_POINTER_SIZE)
    if ptr_is_null(receiver) != 0 or is_tagged_int(receiver) != 0:
        return 0
    if load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_BOOL:
        return 0
    if ptr_is_null(descriptor) != 0 or is_tagged_int(descriptor) != 0:
        return 0
    return 1 if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASSMETHOD else 0


def _builtin_text_getattr(receiver: c_ptr, name: c_ptr, tag: int) -> c_ptr:
    """Bind ``name`` from the str/bytes/bytearray (or int/float) type
    namespace to ``receiver``."""
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    pcc_gc_frame_enter(global_addr("pcc_str_method_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_method_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, 1, borrowed, 1)
        if status == 0:
            if tag == PY_TYPE_STR:
                store_ptr(slots, 4 * C_POINTER_SIZE, py_str_type_new())
            elif (tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX
                    or tag == PY_TYPE_MEMORYVIEW):
                store_ptr(slots, 4 * C_POINTER_SIZE, py_number_type_new(tag))
            else:
                store_ptr(slots, 4 * C_POINTER_SIZE, py_bytes_type_new(tag))
            status = _special_adopt(slots, tokens, 4)
        record = stack_alloc(2 * C_POINTER_SIZE)
        memset(record, 0, 2 * C_POINTER_SIZE)
        if status == 0 and ptr_is_null(load_ptr(slots, 4 * C_POINTER_SIZE)) == 0:
            plan = stack_alloc(256)
            prepared: int = 0
            pcc_py_gc_minor_graph_lock()
            source = _special_lookup_locked(load_ptr(slots, 4 * C_POINTER_SIZE), name, record, 0)
            kind: int = load_i64(record, 0)
            if kind == 1 or kind == 2:
                token: int = pcc_gc_root_copy_lease_prepare_locked(ptr_add(slots, 5 * C_POINTER_SIZE),
                    source, 1 if kind == 2 else 0, plan)
                prepared = 1
                if token < 0:
                    status = -1
                else:
                    store_i64(tokens, 5 * C_POINTER_SIZE, token)
            pcc_py_gc_minor_graph_unlock()
            if prepared != 0:
                pcc_gc_root_copy_lease_finish(plan)
            if status == 0:
                if kind == 0:
                    status = 1
                elif kind == 3:
                    status = _special_error(cstr("builtin attribute requires a managed descriptor"))
                else:
                    if _special_bool_classmethod(slots) != 0:
                        # A classmethod binds to type(receiver): True.from_bytes
                        # constructs bool, not the int type that owns it.
                        _special_drop(slots, tokens, 4)
                        status = _special_resolve_type(slots, tokens, 1, 4)
                    if status == 0:
                        status = _special_bind_attribute(slots, tokens, name, 0)
                    if status == 0:
                        status = _special_publish(slots, tokens, output)
        elif status == 0:
            status = -1
    if status < 0:
        _special_error(cstr("builtin attribute lookup failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


# Struct sequences retain an ordinary immutable tuple payload and keep their
# non-sequence fields in the existing, separately traced reserved owner. They
# are slots-only classes: no dynamic dictionary is exposed or synthesized.
_STRUCTSEQ_RECEIVER = 1
_STRUCTSEQ_HIDDEN = 2
_STRUCTSEQ_VISIBLE = 3
_STRUCTSEQ_RESULT = 12
_STRUCTSEQ_SCRATCH_COUNT = 14
_STRUCTSEQ_RETURN_COUNT = 2
_STRUCTSEQ_RETURN_ENTRY_EXCEPTION = 1
define_global_i32("pcc_structseq_borrowed_map", -3)
define_global_i32("pcc_structseq_result_map", _STRUCTSEQ_RETURN_COUNT)


def _structseq_exact_tuple(value) -> bool:
    return (ptr_is_null(value) == 0 and is_tagged_int(value) == 0
            and load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE)


def _structseq_body(slots, tokens, create: int) -> int:
    value = load_ptr(slots, _STRUCTSEQ_RECEIVER * C_POINTER_SIZE)
    if create == 2:
        status: int = py_dict_storage_slots(
            ptr_add(slots, _STRUCTSEQ_RECEIVER * C_POINTER_SIZE),
            ptr_add(slots, _STRUCTSEQ_RESULT * C_POINTER_SIZE))
        if status != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _STRUCTSEQ_RESULT * C_POINTER_SIZE)):
            py_raise_owned(py_exc_new(3, cstr("struct sequence metadata requires dictionary storage")))
            return -1
        return _special_adopt(slots, tokens, _STRUCTSEQ_RESULT)
    if create == 1:
        if not _class_is_structseq(value):
            py_raise_owned(py_exc_new(3, cstr("struct sequence type required")))
            return -1
        if not _structseq_exact_tuple(load_ptr(slots, _STRUCTSEQ_VISIBLE * C_POINTER_SIZE)) or not _structseq_exact_tuple(load_ptr(slots, _STRUCTSEQ_HIDDEN * C_POINTER_SIZE)):
            py_raise_owned(py_exc_new(3, cstr("struct sequence fields require exact tuple owners")))
            return -1
        store_ptr(slots, _STRUCTSEQ_RESULT * C_POINTER_SIZE, py_instance_new(value))
        if _special_adopt(slots, tokens, _STRUCTSEQ_RESULT) != 0:
            return -1
        instance = load_ptr(slots, _STRUCTSEQ_RESULT * C_POINTER_SIZE)
        if ptr_is_null(instance) != 0:
            return _special_error(cstr("struct sequence allocation failed"))
        cls = load_ptr(slots, _STRUCTSEQ_RECEIVER * C_POINTER_SIZE)
        payload_slot = _instance_builtin_payload_slot(instance, cls)
        hidden_slot = _instance_reserved_owner_slot(instance, cls)
        if ptr_is_null(payload_slot) != 0:
            return _special_error(cstr("struct sequence tuple payload owner is missing"))
        # All three source owners and the fresh instance have counted leases.
        # The tracked instance is already visible to the incremental scanner.
        # Publish both owners with its field transaction, not raw stores.
        pcc_gc_store_field_ptr(instance, payload_slot,
            load_ptr(slots, _STRUCTSEQ_VISIBLE * C_POINTER_SIZE))
        pcc_gc_store_field_ptr(instance, hidden_slot,
            load_ptr(slots, _STRUCTSEQ_HIDDEN * C_POINTER_SIZE))
        return -1 if py_err_occurred() else 0
    if not _special_native_instance(value):
        py_raise_owned(py_exc_new(3, cstr("struct sequence receiver required")))
        return -1
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    if not _class_is_structseq(cls):
        py_raise_owned(py_exc_new(3, cstr("struct sequence receiver required")))
        return -1
    owner_slot = _instance_reserved_owner_slot(value, cls)
    if ptr_is_null(load_ptr(owner_slot, 0)) != 0:
        return _special_error(cstr("struct sequence hidden fields are not initialized"))
    return _special_copy(slots, tokens, _STRUCTSEQ_RESULT, owner_slot, 1)


def _structseq_c_object(receiver, visible, hidden, create: int):
    borrowed = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    store_ptr(borrowed, C_POINTER_SIZE, hidden)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, visible)
    pcc_gc_frame_enter(global_addr("pcc_structseq_borrowed_map"), borrowed)
    output = stack_alloc(_STRUCTSEQ_RETURN_COUNT * C_POINTER_SIZE)
    memset(output, 0, _STRUCTSEQ_RETURN_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_structseq_result_map"), output)
    entry_exception = ptr_add(output, _STRUCTSEQ_RETURN_ENTRY_EXCEPTION * C_POINTER_SIZE)
    # Snapshot the incoming exception before any fallible handle registration.
    # It has a distinct owner even if the first scratch root cannot register.
    py_tls_exc_swap_slot(entry_exception)
    slots = stack_alloc(_STRUCTSEQ_SCRATCH_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_STRUCTSEQ_SCRATCH_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_STRUCTSEQ_SCRATCH_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == _STRUCTSEQ_SCRATCH_COUNT:
        status = pcc_gc_root_move(slots, entry_exception)
        if status == 0:
            suspended = 1
            status = _special_copy(slots, tokens, _STRUCTSEQ_RECEIVER, borrowed, 1)
        if status == 0 and create == 1:
            status = _special_copy(slots, tokens, _STRUCTSEQ_HIDDEN, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0 and create == 1:
            status = _special_copy(slots, tokens, _STRUCTSEQ_VISIBLE, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _structseq_body(slots, tokens, create)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        # Application c_obj externs return one owned exception object on error;
        # the semantic wrapper raises it under its ordinary Python handlers.
        _special_error(cstr("struct sequence operation failed without an exception"))
        py_tls_exc_swap_slot(output)
    _special_close(slots, tokens, handles, count, suspended)
    if suspended == 0:
        py_clear_exception()
        py_tls_exc_swap_slot(entry_exception)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("py_structseq_new")
def py_structseq_new(cls, visible, hidden):
    return _structseq_c_object(cls, visible, hidden, 1)


@c_abi_export("py_structseq_hidden")
def py_structseq_hidden(receiver):
    return _structseq_c_object(receiver, null(), null(), 0)


@c_abi_export("py_class_mark_structseq")
def py_class_mark_structseq(cls) -> None:
    # Class publication still has an authoritative root. Validation performs
    # no allocation on success and no managed pointer survives its error.
    if not _ptr_is_class(cls) or py_class_is_tuple_subclass(cls) == 0:
        py_raise_owned(py_exc_new(3, cstr("struct sequence requires a tuple subtype")))
        return
    if load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) != 0 or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_SLOTS_ONLY) == 0:
        py_raise_owned(py_exc_new(3, cstr("struct sequence requires an empty slots-only layout")))
        return
    atomic_rmw_i32("or", cls, PYOBJECTHEADER_FLAGS_OFFSET, _STRUCTSEQ_CLASS_FLAG, "relaxed")


define_global_i64("pcc_frozendict_type_bits", 0)
define_global_i32("pcc_frozendict_snapshot_map", 3)


@c_abi_export("py_frozendict_type_init")
def py_frozendict_type_init(cls) -> int:
    """Make the class the owned frozendict module defines a builtin type: it
    takes no attributes, a class pattern matches its instances themselves and
    a mapping pattern accepts them. Returns 0."""
    if not _ptr_is_class(cls):
        return -1
    py_class_mark_pattern_kind(cls, 2)
    py_class_mark_pattern_kind(cls, 4)
    if py_builtin_type_init(cls) != 0:
        return -1
    atomic_store_i64(global_addr("pcc_frozendict_type_bits"), 0, ptr_to_int(cls), "release")
    return 0


@c_abi_export("py_frozendict_snapshot")
def py_frozendict_snapshot(cls, args):
    """One positional argument and no keywords. Only the actual immutable
    builtin and an exact dict can skip the class and mapping protocols.
    The input dict stays owned independently of the fresh snapshot.
    """
    if ptr_to_int(cls) != atomic_load_i64(global_addr("pcc_frozendict_type_bits"), 0, "acquire"):
        return null()
    source = pcc_gc_load_ptr(args, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))
    if _member_tag(source) != PY_TYPE_DICT:
        return null()
    slots = stack_alloc(3 * C_POINTER_SIZE)
    memset(slots, 0, 3 * C_POINTER_SIZE)
    items = ptr_add(slots, C_POINTER_SIZE)
    result = ptr_add(slots, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_frozendict_snapshot_map"), slots)
    pcc_gc_store_root(slots, source)
    store_ptr(items, 0, py_dict_new())
    ready: int = 0
    if ptr_is_null(load_ptr(items, 0)) == 0 and py_dict_update_slots(items, slots) == 0:
        store_ptr(result, 0, py_instance_new(cls))
        if (ptr_is_null(load_ptr(result, 0)) == 0
                and py_obj_set_declared_field(load_ptr(result, 0), cstr("_frozendict__items"), load_ptr(items, 0)) == 0
                and py_obj_set_declared_field(load_ptr(result, 0), cstr("_frozendict__hash"), global_load_ptr("py_None")) == 0):
            ready = 1
    if ready == 0:
        _special_error(cstr("frozendict snapshot failed without an exception"))
        pcc_gc_store_root(result, null())
    pcc_gc_store_root(items, null())
    pcc_gc_store_root(slots, null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(result)


@c_abi_export("py_builtin_type_init")
def py_builtin_type_init(cls) -> int:
    """Make a class that an owned module defines a builtin type, which takes
    no attributes. Returns 0."""
    if not _ptr_is_class(cls):
        return -1
    pcc_gc_immortalize(cls)
    return 0


@c_abi_export("py_value_is_frozendict")
def py_value_is_frozendict(value) -> int:
    """Whether ``value`` is a frozendict and not an instance of a subclass."""
    if not _ptr_is_instance(value):
        return 0
    cls = _object_receiver_class(value)
    if ptr_is_null(cls) != 0 or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return 0
    return _names_contain(cstr(" frozendict "), load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET))


@c_abi_export("py_structseq_dict_storage")
def py_structseq_dict_storage(mapping):
    return _structseq_c_object(mapping, null(), null(), 2)


def _slice_indices_index(value, default: int) -> int:
    """evaluate_slice_index: its TypeError names None, unlike the one a
    subscript raises."""
    if ptr_eq(value, global_load_ptr("py_None")) == 0 and py_obj_has_index(value) == 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(3, cstr("slice indices must be integers or None or have an __index__ method")))
        return default
    return py_slice_index_i64(value, default)


def _slice_indices_bound(sl, name, length: int, lower: int, upper: int, negative: int) -> int:
    """One bound of slice.indices: None takes the end the step walks from
    (start) or to (stop); a value counts from the end when negative and is
    clamped to [lower, upper]. 0 with an exception on a bad index."""
    value = py_obj_getattr(sl, name)
    if ptr_is_null(value) != 0:
        return 0
    if ptr_eq(value, global_load_ptr("py_None")) != 0:
        py_decref(value)
        is_start: int = 0
        if _strs_eq(name, cstr("start")) != 0:
            is_start = 1
        # start walks from the far end under a negative step, stop to the
        # near one: CPython's upper/lower choice for an omitted bound.
        if is_start == negative:
            return upper
        return lower
    index: int = _slice_indices_index(value, 0)
    py_decref(value)
    if py_err_occurred() != 0:
        return 0
    if index < 0:
        index = index + length
        if index < lower:
            index = lower
    elif index > upper:
        index = upper
    return index


def _slice_indices(sl, length_obj):
    """CPython's slice.indices(length): (start, stop, step) normalized for a
    sequence of that length, a NEW tuple or NULL with an exception."""
    length: int = py_obj_index_i64(length_obj)
    if py_err_occurred() != 0:
        return null()
    if length < 0:
        py_raise_owned(py_exc_new(2, cstr("length should not be negative")))
        return null()
    step_obj = py_obj_getattr(sl, cstr("step"))
    if ptr_is_null(step_obj) != 0:
        return null()
    step: int = _slice_indices_index(step_obj, 1)
    py_decref(step_obj)
    if py_err_occurred() != 0:
        return null()
    if step == 0:
        py_raise_owned(py_exc_new(2, cstr("slice step cannot be zero")))
        return null()
    negative: int = 0
    lower: int = 0
    upper: int = length
    if step < 0:
        negative = 1
        lower = -1
        upper = length - 1
    start: int = _slice_indices_bound(sl, cstr("start"), length, lower, upper, negative)
    if py_err_occurred() != 0:
        return null()
    stop: int = _slice_indices_bound(sl, cstr("stop"), length, lower, upper, negative)
    if py_err_occurred() != 0:
        return null()
    result = py_tuple_new(3)
    if ptr_is_null(result) != 0:
        return null()
    index: int = 0
    while index < 3:
        number: int = start
        if index == 1:
            number = stop
        elif index == 2:
            number = step
        item = py_int_from_i64(number)
        if ptr_is_null(item) != 0:
            py_decref(result)
            return null()
        py_tuple_set_item(result, index, item)
        py_decref(item)
        index = index + 1
    return result


def _slice_indices_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # slice.indices(length), bound to its slice.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _member_call_check(slots, cstr("slice"), cstr("indices"), 1, 1) == 0:
        length = _object_call_arg(slots, 0)
        if ptr_is_null(length) == 0:
            result = _slice_indices(load_ptr(slots, 0), length)
            py_decref(length)
    _object_call_release(slots)
    return result


def _slice_indices_method(sl):
    """``sl.indices``: a bound method made for the read, a NEW reference.
    The slice class keeps no method table; its one method is made here."""
    captures = _object_member_captures(cstr("self"))
    if ptr_is_null(captures) != 0:
        return null()
    function = py_func_new_bound(_slice_indices_entry, captures, cstr("indices"), null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return null()
    bound = py_instance_bind_method(function, sl, cstr("indices"))
    py_decref(function)
    return bound


# ---- members of builtin types that keep no method table ---------------------

# py_iter's class slot of range (_RANGE_CLASS there).
_RANGE_CLASS_KIND = 8


@c_abi_export("pcc_class_builtin_member_code")
def _builtin_member_code(cls, name) -> int:
    """Which member of a builtin type with no method table ``name`` reads
    on an instance of ``cls``: 1 slice.indices; 2 __next__ and 3 __iter__
    of a lazy builtin iterator; 4 the __dict__ none of these types (nor
    range) has; 0 for any other.
    Only an immortal class can be one of these, so ordinary classes pay
    one flag test."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return 0
    if ptr_eq(cls, global_load_ptr("pcc_slice_cls")) != 0:
        if _strs_eq(name, cstr("indices")) != 0:
            return 1
        if _strs_eq(name, cstr("__dict__")) != 0:
            return 4
        return 0
    kind: int = py_iter_adapter_class_kind(cls)
    if kind < 0:
        return 0
    if kind != _RANGE_CLASS_KIND:
        # range's __iter__ is in its namespace; it has no __next__.
        if _strs_eq(name, cstr("__next__")) != 0:
            return 2
        if _strs_eq(name, cstr("__iter__")) != 0:
            return 3
    if _strs_eq(name, cstr("__dict__")) != 0:
        return 4
    return 0


def _adapter_next_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # A lazy builtin iterator's __next__, bound to it.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _member_call_check(slots, cstr("iterator"), cstr("__next__"), 0, 0) == 0:
        result = py_obj_next(load_ptr(slots, 0))
    _object_call_release(slots)
    return result


def _adapter_iter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # A lazy builtin iterator's __iter__: the iterator itself.
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _member_call_check(slots, cstr("iterator"), cstr("__iter__"), 0, 0) == 0:
        result = load_ptr(slots, 0)
        py_incref(result)
    _object_call_release(slots)
    return result


@c_abi_export("pcc_class_builtin_member")
def _builtin_member(inst, cls, code: int):
    """The member _builtin_member_code chose, a NEW reference, or NULL
    without an exception for the __dict__ that is not there."""
    if code == 1:
        return _slice_indices_method(inst)
    if code == 4:
        # An ordinary miss: getattr() may have a default for it.
        return null()
    captures = _object_member_captures(cstr("self"))
    if ptr_is_null(captures) != 0:
        return null()
    function = null()
    member_name = cstr("__next__")
    if code == 2:
        function = py_func_new_bound(_adapter_next_entry, captures, member_name, null())
    else:
        member_name = cstr("__iter__")
        function = py_func_new_bound(_adapter_iter_entry, captures, member_name, null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return null()
    bound = py_instance_bind_method(function, inst, member_name)
    py_decref(function)
    return bound


# ---- the range class's members -------------------------------------------------
#
# range keeps its special methods and count/index in its namespace, as a
# CPython static type's slot wrappers and method descriptors appear in its
# __dict__: len(), in, [], repr(), ==, hash(), bool(), iter() and reversed()
# reach them through the ordinary special-method lookup.
_RANGE_LEN = 0
_RANGE_BOOL = 1
_RANGE_ITER = 2
_RANGE_REVERSED = 3
_RANGE_REPR = 4
_RANGE_HASH = 5
_RANGE_EQ = 6
_RANGE_NE = 7
_RANGE_GETITEM = 8
_RANGE_CONTAINS = 9
_RANGE_COUNT = 10
_RANGE_INDEX = 11
_RANGE_MEMBERS = 12


def _range_member_name(member: int):
    if member == _RANGE_LEN:
        return cstr("__len__")
    if member == _RANGE_BOOL:
        return cstr("__bool__")
    if member == _RANGE_ITER:
        return cstr("__iter__")
    if member == _RANGE_REVERSED:
        return cstr("__reversed__")
    if member == _RANGE_REPR:
        return cstr("__repr__")
    if member == _RANGE_HASH:
        return cstr("__hash__")
    if member == _RANGE_EQ:
        return cstr("__eq__")
    if member == _RANGE_NE:
        return cstr("__ne__")
    if member == _RANGE_GETITEM:
        return cstr("__getitem__")
    if member == _RANGE_CONTAINS:
        return cstr("__contains__")
    if member == _RANGE_COUNT:
        return cstr("count")
    return cstr("index")


def _range_member_call(args, member: int):
    """One call of a range member: CPython's arity and receiver checks,
    then the member's NEW result, or NULL with an error."""
    name = _range_member_name(member)
    kind: int = 0
    expected: int = 0
    if member == _RANGE_REVERSED or member == _RANGE_COUNT or member == _RANGE_INDEX:
        kind = 1
    if member >= _RANGE_EQ:
        expected = 1
    if member == _RANGE_REVERSED:
        expected = 0
    slots = stack_alloc(3 * C_POINTER_SIZE)
    _object_call_args(args, slots)
    result = null()
    if _member_call_check(slots, cstr("range"), name, kind, expected) == 0:
        receiver = load_ptr(slots, 0)
        if py_range_is(receiver) == 0:
            _member_receiver_error(kind, cstr("range"), name, receiver)
        else:
            result = _range_member_result(receiver, slots, member)
    _object_call_release(slots)
    return result


def _range_member_result(r, slots, member: int):
    if member == _RANGE_LEN:
        length: int = py_range_len(r)
        if py_err_occurred() != 0:
            return null()
        return py_int_from_i64(length)
    if member == _RANGE_BOOL:
        truth: int = py_range_bool(r)
        if truth < 0:
            return null()
        return _object_new_ref(global_load_ptr("py_True") if truth != 0 else global_load_ptr("py_False"))
    if member == _RANGE_ITER:
        return py_range_iter(r)
    if member == _RANGE_REVERSED:
        return py_range_reversed(r)
    if member == _RANGE_REPR:
        return py_range_repr(r)
    if member == _RANGE_HASH:
        hashed: int = py_range_hash(r)
        if hashed == -1 and py_err_occurred() != 0:
            return null()
        return py_int_from_i64(hashed)
    other = _object_call_arg(slots, 0)
    if ptr_is_null(other) != 0:
        return null()
    result = null()
    if member == _RANGE_EQ or member == _RANGE_NE:
        if py_range_is(other) == 0:
            result = _object_new_ref(global_load_ptr("py_NotImplemented"))
        else:
            equal: int = py_range_equal(r, other)
            if equal >= 0:
                if member == _RANGE_NE:
                    equal = 1 - equal
                result = _object_new_ref(global_load_ptr("py_True") if equal != 0 else global_load_ptr("py_False"))
    elif member == _RANGE_GETITEM:
        result = py_range_getitem(r, other)
    elif member == _RANGE_CONTAINS:
        found: int = py_range_contains(r, other)
        if found >= 0:
            result = _object_new_ref(global_load_ptr("py_True") if found != 0 else global_load_ptr("py_False"))
    elif member == _RANGE_COUNT:
        result = py_range_count(r, other)
    else:
        result = py_range_index(r, other)
    py_decref(other)
    return result


def _range_len_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_LEN)


def _range_bool_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_BOOL)


def _range_iter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_ITER)


def _range_reversed_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_REVERSED)


def _range_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_REPR)


def _range_hash_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_HASH)


def _range_eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_EQ)


def _range_ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_NE)


def _range_getitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_GETITEM)


def _range_contains_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_CONTAINS)


def _range_count_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_COUNT)


def _range_index_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _range_member_call(args, _RANGE_INDEX)


def _range_install(cls, member: int) -> int:
    """Put one member in the range class's namespace."""
    captures = _object_member_captures(cstr("self"))
    if ptr_is_null(captures) != 0:
        return -1
    name = _range_member_name(member)
    function = null()
    if member == _RANGE_LEN:
        function = py_func_new_bound(_range_len_entry, captures, name, null())
    elif member == _RANGE_BOOL:
        function = py_func_new_bound(_range_bool_entry, captures, name, null())
    elif member == _RANGE_ITER:
        function = py_func_new_bound(_range_iter_entry, captures, name, null())
    elif member == _RANGE_REVERSED:
        function = py_func_new_bound(_range_reversed_entry, captures, name, null())
    elif member == _RANGE_REPR:
        function = py_func_new_bound(_range_repr_entry, captures, name, null())
    elif member == _RANGE_HASH:
        function = py_func_new_bound(_range_hash_entry, captures, name, null())
    elif member == _RANGE_EQ:
        function = py_func_new_bound(_range_eq_entry, captures, name, null())
    elif member == _RANGE_NE:
        function = py_func_new_bound(_range_ne_entry, captures, name, null())
    elif member == _RANGE_GETITEM:
        function = py_func_new_bound(_range_getitem_entry, captures, name, null())
    elif member == _RANGE_CONTAINS:
        function = py_func_new_bound(_range_contains_entry, captures, name, null())
    elif member == _RANGE_COUNT:
        function = py_func_new_bound(_range_count_entry, captures, name, null())
    else:
        function = py_func_new_bound(_range_index_entry, captures, name, null())
    py_decref(captures)
    if ptr_is_null(function) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, name, function)
    py_decref(function)
    return status


@c_abi_export("py_range_class_new")
def py_range_class_new():
    """A new builtin class ``range`` with its members, or NULL."""
    # The fields of _range_make, in its order.
    fields = stack_alloc(4 * C_POINTER_SIZE)
    store_ptr(fields, 0, cstr("start"))
    store_ptr(fields, C_POINTER_SIZE, cstr("stop"))
    store_ptr(fields, 2 * C_POINTER_SIZE, cstr("step"))
    store_ptr(fields, 3 * C_POINTER_SIZE, cstr("__pcc_len__"))
    cls = py_class_new_builtin(cstr("range"), null(), 0, fields, 4)
    if ptr_is_null(cls) != 0:
        return null()
    member: int = 0
    while member < _RANGE_MEMBERS:
        if _range_install(cls, member) != 0:
            py_runtime_error_if_unset(cstr("range"), cstr("member installation failed"))
            return null()
        member = member + 1
    return cls
