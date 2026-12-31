"""Special methods: their lookup and calls, and what str and tuple
subclasses, dir() and super().__new__ need of them.

Split off py_class.py; see py_class_members.py for the shared helpers.
"""

__pcc_runtime_port__ = True

from pcc import i64
from pcc.extern import extern, c_abi_export, c_ptr, c_int32, c_int64, c_void, c_bool
from pcc.runtime.py.py_abi_constants import (
    PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PYSTROBJECT_BYTE_LEN_OFFSET,
    PYSTROBJECT_DATA_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    C_POINTER_SIZE,
    DICTENTRY_KEY_OFFSET,
    DICTENTRY_SIZE,
    DICTENTRY_VALUE_OFFSET,
    PYCLASSMETHOD_FUNC_OFFSET,
    PYCLASSMETHOD_NAME_OFFSET,
    PYCLASSMETHOD_SIZE,
    PYCLASSMETHODOBJECT_FUNC_OFFSET,
    PYCLASSOBJECT_ATTRS_OFFSET,
    PYCLASSOBJECT_METACLASS_OFFSET,
    PYCLASSOBJECT_METHODS_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_NAME_OFFSET,
    PYCLASSOBJECT_N_METHODS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYDICTOBJECT_ENTRIES_OFFSET,
    PYDICTOBJECT_ENTRIES_USED_OFFSET,
    PYDICTOBJECT_ITEM_COUNT_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_FUNC_ASYNC,
    PY_FLAG_IMMORTAL,
    PYPROPERTYOBJECT_FGET_OFFSET,
    PYSTATICMETHODOBJECT_FUNC_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_DICT,
    PY_TYPE_COMPLEX,
    PY_TYPE_FLOAT,
    PY_TYPE_FUNC,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.unsafe import (
    atomic_load_i64,
    atomic_store_i64,
    cstr,
    define_global_i32,
    define_global_i64,
    define_thread_local_ptr_null,
    call_ptr1,
    call_ptr2,
    call_ptr3,
    call_ptr4,
    free,
    function_addr,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    is_tagged_int,
    untag_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
)

py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_instance_value = extern("py_str_instance_value", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_of_values = extern("py_tuple_of_values", (c_ptr, c_int64, c_int64), c_ptr)
py_exc_layout_count = extern("py_exc_layout_count", (c_ptr,), c_int64)
py_class_exception_override = extern("py_class_exception_override", (c_ptr, c_ptr), c_int64)
pcc_exception_new_kept = extern("pcc_exception_new_kept", (c_ptr, c_ptr, c_int64), c_ptr)
py_namedtuple_values = extern("py_namedtuple_values", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_bound_method_function = extern("py_bound_method_function", (c_ptr,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_default = extern("py_obj_call_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call_context_is_deferred = extern("py_obj_call_context_is_deferred", (), c_int64)
py_obj_call_slots_sync = extern("py_obj_call_slots_sync", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_root_copy_lease = extern("pcc_gc_root_copy_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_copy_borrowed_lease = extern("pcc_gc_root_copy_borrowed_lease", (c_ptr, c_ptr), c_int64)
pcc_gc_root_move = extern("pcc_gc_root_move", (c_ptr, c_ptr), c_int64)
pcc_gc_foreign_lease_acquire = extern("pcc_gc_foreign_lease_acquire", (c_ptr,), c_int64)
pcc_gc_foreign_lease_release = extern("pcc_gc_foreign_lease_release", (c_ptr, c_int64), c_int64)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
pcc_gc_root_copy_lease_prepare_locked = extern("pcc_gc_root_copy_lease_prepare_locked", (c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_root_copy_lease_finish = extern("pcc_gc_root_copy_lease_finish", (c_ptr,), c_void)
pcc_gc_store_root_plan_finish = extern("pcc_gc_store_root_plan_finish", (c_ptr,), c_void)
pcc_gc_resolve_root_slot_unlocked = extern("pcc_gc_resolve_root_slot_unlocked", (c_ptr, c_int64), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_with_default = extern("py_obj_getattr_with_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_call = extern("py_func_call", (c_ptr, c_ptr), c_ptr)
py_func_call_kwargs = extern("py_func_call_kwargs", (c_ptr, c_ptr, c_ptr), c_ptr)
py_func_try_vector_call_method = extern(
    "py_func_try_vector_call_method", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_call_validate_kwargs = extern("py_call_validate_kwargs", (c_ptr,), c_int64)
py_func_new_bound = extern(
    "py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_mark_class_namespace = extern("py_dict_mark_class_namespace", (c_ptr,), c_void)
pcc_builtin_attributes = extern("pcc_builtin_attributes", (c_ptr,), c_ptr)
pcc_class_slot_members_fill = extern("pcc_class_slot_members_fill", (c_ptr,), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_get_default_slots = extern("py_dict_get_default_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int32)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)

# py_raise increfs; a caller that created the exception must release it.
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_not_a_str = extern("py_raise_not_a_str", (c_ptr, c_ptr, c_ptr), c_ptr)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_stack_exhausted = extern("py_stack_exhausted", (c_ptr,), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_builtin_type_for_tag = extern("py_builtin_type_for_tag", (c_int64,), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_iter_adapter_class_kind = extern("py_iter_adapter_class_kind", (c_ptr,), c_int64)
py_obj_call_keywords_borrowed_roots = extern(
    "py_obj_call_keywords_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_int64
)
py_obj_call_vector_borrowed_roots = extern(
    "py_obj_call_vector_borrowed_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_int64), c_int64
)
py_func_try_vector_call_keywords = extern(
    "py_func_try_vector_call_keywords", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr
)
py_obj_call_method_kwargs = extern("py_obj_call_method_kwargs", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_is_instance_bound_method = extern("pcc_is_instance_bound_method", (c_ptr,), c_int64)
py_func_try_vector_call_named_roots = extern(
    "py_func_try_vector_call_named_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_ptr
)
py_func_try_vector_call_method_roots = extern(
    "py_func_try_vector_call_method_roots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_ptr
)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)

# Slot-based call boundary. Every managed scratch slot is registered EMPTY
# before reading any incoming operand. Native code pointers live exclusively
# in the untraced lookup record, never in this managed root array.
pcc_platform_abort = extern("pcc_platform_abort", (), c_void)
pcc_gc_unregister_continuation_root_node = extern(
    "pcc_gc_unregister_continuation_root_node", (c_ptr,), c_void
)
pcc_capi_special_bound = extern("pcc_capi_special_bound", (c_ptr, c_ptr), c_ptr)
pcc_capi_special_state = extern("pcc_capi_special_state", (c_ptr, c_ptr), c_int64)
pcc_class_namespace_acquire_slots = extern(
    "pcc_class_namespace_acquire_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_class_namespace_install_slots = extern(
    "pcc_class_namespace_install_slots", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
pcc_gc_store_ptr_plan_init = extern(
    "pcc_gc_store_ptr_plan_init", (c_ptr, c_ptr, c_int64), c_void
)
pcc_gc_store_ptr_plan_finish = extern("pcc_gc_store_ptr_plan_finish", (c_ptr,), c_void)
py_dict_namespace_set_slots = extern(
    "py_dict_namespace_set_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64
)
py_dict_namespace_del_slots = extern(
    "py_dict_namespace_del_slots", (c_ptr, c_ptr, c_ptr), c_int64
)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_bytes_decode_with_encoding = extern("py_bytes_decode_with_encoding", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_sorted_slots = extern(
    "py_obj_sorted_slots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64
)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_iter_next = extern("py_obj_iter_next", (c_ptr,), c_ptr)
py_tuple_from_list = extern("py_tuple_from_list", (c_ptr,), c_ptr)
py_obj_issubclass = extern("py_obj_issubclass", (c_ptr, c_ptr), c_int64)
py_tuple_iter_new = extern("py_tuple_iter_new", (c_ptr,), c_ptr)
py_sequence_index_i64 = extern("py_sequence_index_i64", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_is_slice = extern("py_obj_is_slice", (c_ptr,), c_int64)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_plain_hash = extern("py_obj_plain_hash", (c_ptr, c_ptr), c_int64)
py_obj_identity_hash = extern("py_obj_identity_hash", (c_ptr,), c_int64)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_tuple_getitem = extern("py_tuple_getitem", (c_ptr, c_int64), c_ptr)
py_tuple_slice = extern("py_tuple_slice", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_tuple_count = extern("py_tuple_count", (c_ptr, c_ptr), c_int64)
py_tuple_index_range = extern("py_tuple_index_range", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_tuple_concat = extern("py_tuple_concat", (c_ptr, c_ptr), c_ptr)
py_sequence_times = extern("py_sequence_times", (c_ptr, c_ptr), c_ptr)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)

# Helpers of the other py_class modules.
_class_require_result = extern("pcc_class_require_result", (c_ptr, c_ptr, c_ptr), c_ptr)
_ptr_can_have_header = extern("pcc_class_ptr_can_have_header", (c_ptr,), c_bool)
_ptr_is_class = extern("pcc_class_ptr_is_class", (c_ptr,), c_bool)
_note_class_defines_del = extern("pcc_class_note_class_defines_del", (), c_void)
_note_class_store_hook = extern("pcc_class_note_class_store_hook", (c_ptr, c_ptr, c_int64), c_void)
_ptr_is_instance = extern("pcc_class_ptr_is_instance", (c_ptr,), c_bool)
_strs_eq = extern("pcc_class_strs_eq", (c_ptr, c_ptr), c_int64)
_class_dict_base = extern("pcc_class_dict_base", (c_ptr,), c_ptr)
_class_attr_cache_epoch = extern("pcc_class_attr_cache_epoch", (), c_int64)
py_staticmethod_new = extern("py_staticmethod_new", (c_ptr,), c_ptr)
py_instance_bind_method = extern("py_instance_bind_method", (c_ptr, c_ptr, c_ptr), c_ptr)
_function_binds_instance = extern("pcc_class_function_binds_instance", (c_ptr,), c_int64)
_attr_res_hold = extern("pcc_class_attr_res_hold", (c_ptr,), c_ptr)
_class_is_structseq = extern("pcc_class_is_structseq", (c_ptr,), c_bool)
py_class_is_str_subclass = extern("py_class_is_str_subclass", (c_ptr,), c_int64)
py_class_is_tuple_subclass = extern("py_class_is_tuple_subclass", (c_ptr,), c_int64)
_instance_builtin_payload_slot = extern("pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
_descriptor_is_data = extern("pcc_class_descriptor_is_data", (c_ptr,), c_bool)
_metaclass = extern("pcc_class_metaclass", (c_ptr,), c_ptr)
_object_new_cache_mutex = extern("pcc_class_object_new_cache_mutex", (), c_ptr)
_object_new_captures = extern("pcc_class_object_new_captures", (), c_ptr)
pcc_inherited_init_call = extern(
    "pcc_inherited_init_call", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_inherited_member_note = extern("pcc_inherited_member_note", (c_ptr, c_int64, c_int64), c_void)
_allocator_describe = extern("pcc_class_allocator_describe", (c_ptr, c_ptr), c_int64)
_has_cached_new = extern("pcc_class_has_cached_new", (c_ptr,), c_int64)
_object_new_cached = extern("pcc_class_object_new_cached", (c_ptr,), c_ptr)
_class_method_alias_sync = extern("pcc_class_method_alias_sync", (c_ptr, c_ptr, c_ptr), c_void)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
py_class_init_is_assigned = extern("py_class_init_is_assigned", (c_ptr,), c_int64)
_number_constructor = extern("pcc_class_number_constructor", (c_ptr,), c_ptr)
_constructed_class = extern("pcc_constructed_class", (c_ptr, c_ptr), c_ptr)
_inherits_container_method = extern("pcc_class_inherits_container_method", (c_ptr, c_ptr), c_int64)
_container_subclass_new = extern(
    "pcc_container_subclass_new", (c_int64, c_ptr, c_ptr, c_int64, c_ptr, c_ptr), c_int64)
_container_subclass_fill = extern(
    "pcc_container_subclass_fill", (c_int64, c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64)
_container_subclass_init = extern(
    "pcc_container_subclass_init", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64)
_object_overrides = extern("pcc_class_object_overrides", (c_ptr, c_ptr), c_int64)
py_class_new_override = extern("py_class_new_override", (c_ptr,), c_ptr)
py_container_subclass_storage = extern("py_container_subclass_storage", (c_ptr, c_int64), c_ptr)
py_dict_payload = extern("py_dict_payload", (c_ptr,), c_ptr)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_builtin_type_init = extern("py_builtin_type_init", (c_ptr,), c_int64)
py_obj_set_declared_field = extern("py_obj_set_declared_field", (c_ptr, c_ptr, c_ptr), c_int64)
py_frame_module_name_at = extern("py_frame_module_name_at", (c_int64,), c_ptr)
_class_apply_adopt = extern("pcc_class_apply_adopt", (c_ptr, c_ptr, c_int64), c_int64)
_super_raise_message = extern("pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)
_property_raise_missing = extern("pcc_class_property_raise_missing", (c_ptr, c_ptr, c_ptr), c_void)
_object_typed_error = extern("pcc_class_object_typed_error", (c_ptr, c_ptr, c_ptr), c_ptr)
_is_c_object = extern("pcc_class_is_c_object", (c_ptr,), c_int64)
_object_namespace = extern("pcc_class_object_namespace", (), c_ptr)
_names_contain = extern("pcc_class_names_contain", (c_ptr, c_ptr), c_int64)
_builtin_base_names = extern("pcc_class_builtin_base_names", (c_ptr,), c_ptr)
_is_builtin_exception_class = extern("pcc_class_is_builtin_exception", (c_ptr,), c_int64)
_builtin_namespace = extern("pcc_class_builtin_namespace", (c_int64,), c_ptr)
_builtin_namespace_slot = extern("pcc_class_builtin_namespace_slot", (c_int64,), c_ptr)
_container_namespace_index = extern("pcc_class_container_namespace_index", (c_ptr,), c_int64)
_member_decimal = extern("pcc_class_member_decimal", (c_ptr, c_int64), c_ptr)
py_tuple_from_object = extern("py_tuple_from_object", (c_ptr,), c_ptr)
_member_receiver_error = extern("pcc_class_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_ptr)
_super_c_start = extern("pcc_class_super_c_start", (c_ptr, c_ptr), c_ptr)
_super_c_getattr = extern("pcc_class_super_c_getattr", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_class_new_builtin = extern("py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_obj_call_method = extern("py_obj_call_method", (c_ptr, c_ptr, c_ptr), c_ptr)
_special_made = extern("pcc_class_special_made", (c_ptr,), c_ptr)
_special_open = extern("pcc_class_special_open", (c_ptr, c_ptr, c_ptr), c_int64)
_builtin_member_code = extern("pcc_class_builtin_member_code", (c_ptr, c_ptr), c_int64)

# As in the other py_class modules (tests/python/test_py_class_modules.py).
_STRUCTSEQ_CLASS_FLAG = 8388608
_EXCEPTION_SUBCLASS_CLASS_FLAG = 16777216


@c_abi_export("pcc_class_special_error")
def _special_error(message) -> int:
    py_runtime_error_if_unset(cstr("slot-based special call"), message)
    return -1


@c_abi_export("pcc_class_special_copy")
def _special_copy(slots, tokens, index: int, source, borrowed: int) -> int:
    destination = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = 0
    if ptr_is_null(source) == 0:
        if borrowed != 0:
            token = pcc_gc_root_copy_borrowed_lease(destination, source)
        else:
            token = pcc_gc_root_copy_lease(destination, source)
    if token < 0:
        # Lookup can hold an outer graph transaction. Allocate the diagnostic
        # only in the public caller after that transaction has been released.
        return -1
    store_i64(tokens, index * C_POINTER_SIZE, token)
    return 0


@c_abi_export("pcc_class_special_adopt")
def _special_adopt(slots, tokens, index: int) -> int:
    # The producer must have stored its owned result directly into this
    # already registered empty slot, with no intervening call or poll.
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    if (
        load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_gc_refcount_provenance_probe'), 0) == 0 and (load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0)
    ):
        # GC0's already published owner needs neither an address lease nor
        # a root barrier. Other collectors keep the durable lease below.
        if pcc_gc_publish_owned_root(slot) < 0:
            return _special_error(cstr("special-call result lease acquisition failed"))
        store_i64(tokens, index * C_POINTER_SIZE, 0)
        return 0
    token: int = pcc_gc_foreign_lease_acquire(slot)
    if token < 0:
        return _special_error(cstr("special-call result lease acquisition failed"))
    store_i64(tokens, index * C_POINTER_SIZE, token)
    return 0


@c_abi_export("pcc_class_special_drop")
def _special_drop(slots, tokens, index: int) -> None:
    slot = ptr_add(slots, index * C_POINTER_SIZE)
    token: int = load_i64(tokens, index * C_POINTER_SIZE)
    if pcc_gc_foreign_lease_release(slot, token) != 0:
        # Returning would leave a counted lease referring to dead stack
        # storage. This is an internal token invariant, not a Python error.
        pcc_platform_abort()
        return
    store_i64(tokens, index * C_POINTER_SIZE, 0)
    pcc_gc_store_root(slot, null())


@c_abi_export("pcc_class_special_close")
def _special_close(slots, tokens, handles, count: int, suspended: int) -> None:
    if suspended != 0:
        # Keep callback failure independent of the exception that was pending
        # on entry, and protect it from operand finalizers during cleanup.
        py_tls_exc_swap_slot(ptr_add(slots, 13 * C_POINTER_SIZE))
    index: int = 12
    while index > 0:
        _special_drop(slots, tokens, index)
        index = index - 1
    if suspended != 0:
        py_clear_exception()
        if ptr_is_null(load_ptr(slots, 13 * C_POINTER_SIZE)) == 0:
            pcc_gc_store_root(slots, null())
            py_clear_exception()
            py_tls_exc_swap_slot(ptr_add(slots, 13 * C_POINTER_SIZE))
        else:
            py_tls_exc_swap_slot(slots)
    if count != 0:
        node = load_ptr(handles, C_POINTER_SIZE)
        store_ptr(handles, C_POINTER_SIZE, null())
        pcc_gc_unregister_continuation_root_node(node)


def _special_name_private(key) -> int:
    """1 for the str ``__pcc_...``."""
    if ptr_is_null(key) != 0 or is_tagged_int(key) != 0:
        return 0
    if load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return 0
    if load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET) <= 6:
        return 0
    if load_i32(key, PYSTROBJECT_DATA_OFFSET) != 0x63705F5F:  # "__pc"
        return 0
    return 1 if (load_i8(key, PYSTROBJECT_DATA_OFFSET + 4) == 99
                 and load_i8(key, PYSTROBJECT_DATA_OFFSET + 5) == 95) else 0


@c_abi_export("pcc_class_special_name_equal")
def _special_name_equal(key, name, length: int) -> int:
    if ptr_is_null(key) != 0 or is_tagged_int(key) != 0:
        return 0
    if load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return 0
    if load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET) != length:
        return 0
    index: int = 0
    while index < length:
        if load_i8(key, PYSTROBJECT_DATA_OFFSET + index) != load_i8(name, index):
            return 0
        index = index + 1
    return 1


@c_abi_export("pcc_class_special_native_instance")
def _special_native_instance(value) -> bool:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return False
    # Extension tags occupy the same high range, but extension instances do
    # not have PyInstanceObject.cls. Their call protocol belongs to the C-API
    # kernel, not this native class/descriptor lookup.
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return False
    return _ptr_is_instance(value)


@c_abi_export("pcc_class_special_lookup_locked")
def _special_lookup_locked(cls, name, record, start_index: int = 0):
    """One C3 pass: namespace then native table at each individual owner.

    record.kind: 0 absent, 1 owning namespace slot, 2 borrowed managed native
    metadata, 3 raw native address. Only record.raw may contain a code pointer.
    No key allocation, descriptor callback or foreign invocation occurs here.
    """
    store_i64(record, 0, 0)
    store_ptr(record, C_POINTER_SIZE, null())
    length: int = strlen(name)
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    # The native namespaces of dict, list and set answer at their positions in
    # the MROs of their subclasses.
    dict_base = _class_dict_base(cls)
    # Exact dict participates in reflected binary/rich-comparison dispatch
    # too; its namespace is published before entering the locked lookup.
    if ptr_eq(cls, global_load_ptr("pcc_type_cls_dict")) != 0:
        dict_base = cls
    container: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS
    index: int = start_index
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(dict_base) == 0 and ptr_eq(owner, dict_base) != 0:
            dict_slot = _namespace_slot_locked(2, name, length)
            if ptr_is_null(dict_slot) == 0:
                store_i64(record, 0, 1)
                return dict_slot
        if container != 0 and _container_namespace_index(owner) >= 0:
            container_slot = _namespace_slot_locked(_container_namespace_index(owner), name, length)
            if ptr_is_null(container_slot) == 0:
                store_i64(record, 0, 1)
                return container_slot
        # The builtin's own attributes hold the __new__ that
        # _super_new_prepare cached.
        if ptr_is_null(owner) == 0:
            attrs = pcc_gc_resolve_root_slot_unlocked(ptr_add(owner, PYCLASSOBJECT_ATTRS_OFFSET), 0)
            if ptr_is_null(attrs) == 0:
                entries = load_ptr(attrs, PYDICTOBJECT_ENTRIES_OFFSET)
                used: int = load_i64(attrs, PYDICTOBJECT_ENTRIES_USED_OFFSET)
                entry: int = 0
                while entry < used:
                    offset: int = entry * DICTENTRY_SIZE
                    # Dictionary entries own their keys.
                    key = pcc_gc_resolve_root_slot_unlocked(ptr_add(entries, offset + DICTENTRY_KEY_OFFSET), 0)
                    if _special_name_equal(key, name, length) != 0:
                        slot = ptr_add(entries, offset + DICTENTRY_VALUE_OFFSET)
                        if ptr_is_null(load_ptr(slot, 0)) == 0:
                            store_i64(record, 0, 1)
                            return slot
                    entry = entry + 1
            methods = load_ptr(owner, PYCLASSOBJECT_METHODS_OFFSET)
            method_count: int = load_i32(owner, PYCLASSOBJECT_N_METHODS_OFFSET)
            entry = 0
            while entry < method_count:
                offset = entry * PYCLASSMETHOD_SIZE
                method_name = load_ptr(methods, offset + PYCLASSMETHOD_NAME_OFFSET)
                if _strs_eq(method_name, name) != 0:
                    slot = ptr_add(methods, offset + PYCLASSMETHOD_FUNC_OFFSET)
                    value = load_ptr(slot, 0)
                    if ptr_is_null(value) == 0:
                        if is_tagged_int(value) != 0 or _ptr_can_have_header(value):
                            store_i64(record, 0, 2)
                            return slot
                        store_i64(record, 0, 3)
                        store_ptr(record, C_POINTER_SIZE, value)
                        return null()
                entry = entry + 1
        index = index + 1
    return null()


def _namespace_slot_locked(index: int, name, length: int):
    """The entry slot of native namespace ``index``'s member ``name``, or NULL.

    Reads only the published namespace (py_class_mark_dict_subclass and
    py_class_mark_builtin_container_subclass build theirs before any instance
    exists) and allocates nothing, so it may run under the graph lock. A
    namespace is never mutated once published.
    """
    namespace = pcc_gc_load_ptr(null(), _builtin_namespace_slot(index))
    if ptr_is_null(namespace) != 0:
        return null()
    entries = load_ptr(namespace, PYDICTOBJECT_ENTRIES_OFFSET)
    used: int = load_i64(namespace, PYDICTOBJECT_ENTRIES_USED_OFFSET)
    entry: int = 0
    while entry < used:
        offset: int = entry * DICTENTRY_SIZE
        key = pcc_gc_resolve_root_slot_unlocked(ptr_add(entries, offset + DICTENTRY_KEY_OFFSET), 0)
        if _special_name_equal(key, name, length) != 0:
            slot = ptr_add(entries, offset + DICTENTRY_VALUE_OFFSET)
            if ptr_is_null(load_ptr(slot, 0)) == 0:
                return slot
        entry = entry + 1
    return null()


@c_abi_export("pcc_class_special_tuple_item")
def _special_tuple_item(slots, tokens, index: int, tuple_index: int, item: int) -> int:
    # The tuple has a counted address lease; its inline slot address remains
    # valid while copy_lease acquires its own graph transaction.
    owner = load_ptr(slots, tuple_index * C_POINTER_SIZE)
    source = ptr_add(owner, PYTUPLEOBJECT_ITEMS_OFFSET + item * C_POINTER_SIZE)
    return _special_copy(slots, tokens, index, source, 0)


@c_abi_export("pcc_class_special_tuple_new")
def _special_tuple_new(slots, tokens, index: int, length: int) -> int:
    store_ptr(slots, index * C_POINTER_SIZE, py_tuple_new(length))
    if _special_adopt(slots, tokens, index) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, index * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("special-call argument tuple allocation failed"))
    return 0


def _special_prepend(slots, tokens) -> int:
    # slots6 binding receiver, 2 original args, 7 full args, 8 current item.
    count: int = 0
    if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) == 0:
        count = py_tuple_len(load_ptr(slots, 2 * C_POINTER_SIZE))
    if _special_tuple_new(slots, tokens, 7, count + 1) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, 7 * C_POINTER_SIZE), 0, load_ptr(slots, 6 * C_POINTER_SIZE))
    index: int = 0
    while index < count:
        if _special_tuple_item(slots, tokens, 8, 2, index) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, 7 * C_POINTER_SIZE), index + 1, load_ptr(slots, 8 * C_POINTER_SIZE))
        _special_drop(slots, tokens, 8)
        if py_err_occurred() != 0:
            return -1
        index = index + 1
    return 0


def _special_validate_arguments(slots) -> int:
    args = load_ptr(slots, 2 * C_POINTER_SIZE)
    if ptr_is_null(args) == 0:
        if is_tagged_int(args) != 0 or load_i32(args, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
            py_raise_owned(py_exc_new(3, cstr("call positional arguments must be a tuple")))
            return -1
    kwargs = load_ptr(slots, 3 * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if is_tagged_int(kwargs) != 0 or load_i32(kwargs, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
            py_raise_owned(py_exc_new(3, cstr("call keyword arguments must be a dict")))
            return -1
    return py_call_validate_kwargs(kwargs)


def _special_call_native(slots, tokens, native) -> int:
    count: int = 0
    if ptr_is_null(load_ptr(slots, 2 * C_POINTER_SIZE)) == 0:
        count = py_tuple_len(load_ptr(slots, 2 * C_POINTER_SIZE))
    kwargs = load_ptr(slots, 3 * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if py_dict_len(kwargs) != 0:
            py_raise_owned(py_exc_new(3, cstr("native special method does not accept keyword arguments")))
            return -1
    if count > 3:
        py_raise_owned(py_exc_new(3, cstr("native special method accepts at most three arguments")))
        return -1
    index: int = 0
    while index < count:
        if _special_tuple_item(slots, tokens, 6 + index, 2, index) != 0:
            return -1
        index = index + 1
    if count == 0:
        store_ptr(slots, 12 * C_POINTER_SIZE, call_ptr1(native, load_ptr(slots, C_POINTER_SIZE)))
    elif count == 1:
        store_ptr(slots, 12 * C_POINTER_SIZE, call_ptr2(native, load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 6 * C_POINTER_SIZE)))
    elif count == 2:
        store_ptr(slots, 12 * C_POINTER_SIZE, call_ptr3(native, load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 6 * C_POINTER_SIZE), load_ptr(slots, 7 * C_POINTER_SIZE)))
    else:
        store_ptr(slots, 12 * C_POINTER_SIZE, call_ptr4(native, load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 6 * C_POINTER_SIZE), load_ptr(slots, 7 * C_POINTER_SIZE), load_ptr(slots, 8 * C_POINTER_SIZE)))
    return _special_adopt(slots, tokens, 12)


def _special_bind_and_call(slots, tokens, record) -> int:
    if load_i64(record, 0) == 3:
        return _special_call_native(slots, tokens, load_ptr(record, C_POINTER_SIZE))
    descriptor = load_ptr(slots, 5 * C_POINTER_SIZE)
    tag: int = -1
    if is_tagged_int(descriptor) == 0:
        tag = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    prepend: int = 0
    if tag == PY_TYPE_FUNC:
        prepend = _function_binds_instance(descriptor)
        if _special_copy(slots, tokens, 9, ptr_add(slots, 5 * C_POINTER_SIZE), 0) != 0:
            return -1
        if prepend != 0:
            if _special_copy(slots, tokens, 6, ptr_add(slots, C_POINTER_SIZE), 0) != 0:
                return -1
    elif tag == PY_TYPE_STATICMETHOD or tag == PY_TYPE_CLASSMETHOD:
        offset: int = PYSTATICMETHODOBJECT_FUNC_OFFSET
        if tag == PY_TYPE_CLASSMETHOD:
            offset = PYCLASSMETHODOBJECT_FUNC_OFFSET
        source = ptr_add(load_ptr(slots, 5 * C_POINTER_SIZE), offset)
        result: int = _special_copy(slots, tokens, 9, source, 0)
        if result != 0:
            return -1
        if tag == PY_TYPE_CLASSMETHOD:
            if _special_copy(slots, tokens, 6, ptr_add(slots, 4 * C_POINTER_SIZE), 0) != 0:
                return -1
            prepend = 1
    elif tag == PY_TYPE_PROPERTY:
        source = ptr_add(load_ptr(slots, 5 * C_POINTER_SIZE), PYPROPERTYOBJECT_FGET_OFFSET)
        result = _special_copy(slots, tokens, 11, source, 0)
        if result != 0:
            return -1
        if ptr_is_null(load_ptr(slots, 11 * C_POINTER_SIZE)) != 0:
            _property_raise_missing(
                load_ptr(slots, 5 * C_POINTER_SIZE), load_ptr(slots, C_POINTER_SIZE), cstr(" object has no getter"))
            return -1
        if _special_tuple_new(slots, tokens, 10, 1) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, 10 * C_POINTER_SIZE), 0, load_ptr(slots, C_POINTER_SIZE))
        if py_obj_call_slots(ptr_add(slots, 11 * C_POINTER_SIZE), ptr_add(slots, 10 * C_POINTER_SIZE), null(), ptr_add(slots, 9 * C_POINTER_SIZE)) != 0:
            return -1
        if _special_adopt(slots, tokens, 9) != 0:
            return -1
    else:
        if _special_tuple_new(slots, tokens, 10, 2) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, 10 * C_POINTER_SIZE), 0, load_ptr(slots, C_POINTER_SIZE))
        py_tuple_set_item(load_ptr(slots, 10 * C_POINTER_SIZE), 1, load_ptr(slots, 4 * C_POINTER_SIZE))
        get_handled = stack_alloc(8)
        store_i64(get_handled, 0, 0)
        if py_obj_special_call_slots(ptr_add(slots, 5 * C_POINTER_SIZE), cstr("__get__"), ptr_add(slots, 10 * C_POINTER_SIZE), null(), ptr_add(slots, 9 * C_POINTER_SIZE), get_handled) != 0:
            return -1
        if load_i64(get_handled, 0) == 0:
            if _special_copy(slots, tokens, 9, ptr_add(slots, 5 * C_POINTER_SIZE), 0) != 0:
                return -1
        elif _special_adopt(slots, tokens, 9) != 0:
            return -1
    args_slot = ptr_add(slots, 2 * C_POINTER_SIZE)
    if prepend != 0:
        if _special_prepend(slots, tokens) != 0:
            return -1
        args_slot = ptr_add(slots, 7 * C_POINTER_SIZE)
    if py_obj_call_slots(ptr_add(slots, 9 * C_POINTER_SIZE), args_slot, ptr_add(slots, 3 * C_POINTER_SIZE), ptr_add(slots, 12 * C_POINTER_SIZE)) != 0:
        return -1
    return _special_adopt(slots, tokens, 12)


@c_abi_export("pcc_class_special_publish")
def _special_publish(slots, tokens, result_slot) -> int:
    source = ptr_add(slots, 12 * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(source, 0)) != 0:
        return _special_error(cstr("special-call callback returned NULL without an exception"))
    if py_err_occurred() != 0:
        return -1
    if pcc_gc_root_move(result_slot, source) != 0:
        return _special_error(cstr("special-call result destination must be empty"))
    token: int = load_i64(tokens, 12 * C_POINTER_SIZE)
    store_i64(tokens, 12 * C_POINTER_SIZE, 0)
    if pcc_gc_foreign_lease_release(result_slot, token) != 0:
        pcc_platform_abort()
        return -1
    return 0


def _special_call_c(receiver, name, args_slot, kwargs_slot, result_slot, handled) -> int:
    """py_obj_special_call_slots for an instance of a C type. C code holds the
    object's address, so it stays where it is throughout the call."""
    bound = pcc_capi_special_bound(receiver, name)
    if ptr_is_null(bound) != 0:
        if py_err_occurred() != 0:
            if ptr_is_null(handled) == 0:
                store_i64(handled, 0, 3)
            return -1
        if ptr_is_null(handled) == 0:
            store_i64(handled, 0, 0)
        return 0
    args = null()
    kwargs = null()
    if ptr_is_null(args_slot) == 0:
        args = pcc_gc_load_ptr(null(), args_slot)
    if ptr_is_null(kwargs_slot) == 0:
        kwargs = pcc_gc_load_ptr(null(), kwargs_slot)
    made = null()
    if ptr_is_null(args) != 0:
        made = py_tuple_new(0)
        args = made
    result = py_obj_call(bound, args, kwargs)
    py_decref(bound)
    if ptr_is_null(made) == 0:
        py_decref(made)
    if ptr_is_null(result) != 0:
        return _special_error(cstr("a C type's special method returned NULL without an exception"))
    store_ptr(result_slot, 0, result)
    return 0


@c_abi_export("py_obj_special_call_slots")
def py_obj_special_call_slots(receiver_slot, name, args_slot, kwargs_slot, result_slot, handled) -> int:
    """Call a named type-level special method from authoritative owning roots.

    Status 0 means absent or success; handled distinguishes them. It is zero
    only on absence, three when the selected descriptor's own lookup failed,
    one on selection or any other failure. result_slot receives one
    owned result on success. NULL args/kwargs slot pointers denote emptiness.
    """
    if ptr_is_null(handled) == 0:
        store_i64(handled, 0, 1)
    if ptr_is_null(receiver_slot) != 0 or ptr_is_null(result_slot) != 0 or ptr_is_null(name) != 0:
        return _special_error(cstr("special call requires source and output root slots"))
    receiver = pcc_gc_load_ptr(null(), receiver_slot)
    if _is_c_object(receiver) != 0:
        return _special_call_c(receiver, name, args_slot, kwargs_slot, result_slot, handled)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, 1, receiver_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 2, args_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 3, kwargs_slot, 0)
        if status == 0:
            status = _special_validate_arguments(slots)
        if status == 0:
            record = stack_alloc(2 * C_POINTER_SIZE)
            memset(record, 0, 2 * C_POINTER_SIZE)
            status = _special_resolve_type(slots, tokens, 1, 4)
            if status == 0:
                status = _special_select_owned(slots, tokens, 4, name, 5, record)
            if status == 0:
                if load_i64(record, 0) == 0:
                    if ptr_is_null(handled) == 0:
                        store_i64(handled, 0, 0)
                else:
                    status = _special_bind_and_call(slots, tokens, record)
                    if status == 0:
                        status = _special_publish(slots, tokens, result_slot)
                    elif load_i64(record, 0) != 3 and ptr_is_null(load_ptr(slots, 9 * C_POINTER_SIZE)) != 0:
                        # Nothing was bound, so the error is not the method's.
                        if ptr_is_null(handled) == 0:
                            store_i64(handled, 0, 3)
    else:
        _special_error(cstr("special-call root registration failed"))
    if status < 0:
        _special_error(cstr("special-call binding failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


# How a call of a class makes its instance, before a compiled ``__init__`` of
# the program, which is NULL where there is none. 0 there records a class that
# needs the general call. The class epoch retires an entry, and _attr_res_hold
# reads this layout:
#   +0 class  +8 epoch  +12 _class_making_lookup's answer  +16 __init__, borrowed from the class namespace
define_thread_local_ptr_null("py_class_making_table")
_CLASS_MAKING_ENTRIES = 1024
_CLASS_MAKING_ENTRY_SIZE = 32


_FUNC_VECTOR_DESCRIPTOR_OFFSET = 48


def _class_has_plain_bases(cls) -> int:
    """Whether ``cls`` is a program's class whose bases are program classes
    or object."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_IMMORTAL | _EXCEPTION_SUBCLASS_CLASS_FLAG | PY_FLAG_CLASS_DICT_SUBCLASS
               | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return 0
    if ptr_eq(cls, global_load_ptr("pcc_slice_cls")) != 0 or py_iter_adapter_class_kind(cls) >= 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(owner, global_load_ptr("py_object_root_cache")) == 0:
            if ptr_is_null(owner) != 0 or py_builtin_type_class_tag(owner) != -2:
                return 0
            if (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                return 0
        index = index + 1
    return 1


def _class_shows_its_truth(cls) -> int:
    """Whether the lookups of ``__bool__`` and ``__len__`` find all that an
    instance of ``cls`` has: the bases are program classes, object, builtin
    exceptions, and builtin containers, which have no ``__bool__``. 2 with
    such a container, which always has a ``__len__``, else 1."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_IMMORTAL | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return 0
    if ptr_eq(cls, global_load_ptr("pcc_slice_cls")) != 0 or py_iter_adapter_class_kind(cls) >= 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    shows: int = 1
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) != 0:
            return 0
        if ptr_eq(owner, global_load_ptr("py_object_root_cache")) == 0:
            tag: int = py_builtin_type_class_tag(owner)
            if (tag == PY_TYPE_STR or tag == PY_TYPE_BYTES or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT
                    or tag == PY_TYPE_LIST or tag == PY_TYPE_SET or tag == _FROZENSET_CLASS_TAG):
                shows = 2
            elif tag != -2:
                return 0
            elif (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
                if _is_builtin_exception_class(owner) == 0:
                    return 0
        index = index + 1
    return shows


# Beside the container's tag in ``made``: the program has the __new__ of the
# class, and its __init__.
_PROGRAM_ALLOCATES = 256
_PROGRAM_INITIALIZES = 512


def _container_class_constructor(cls, made) -> int:
    """How ``cls`` is made when its bases are program classes, object and one
    of list, tuple, dict and set: 1 when neither ``__new__`` nor ``__init__``
    is the program's, with the container's tag in ``made``; 2 when only
    ``__init__`` is and the container's ``__new__`` ignores the arguments; 3
    when ``__new__`` is, with the tag and _PROGRAM_ALLOCATES in ``made``, and
    _PROGRAM_INITIALIZES where ``__init__`` is too; else 0."""
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
            & (PY_FLAG_IMMORTAL | _EXCEPTION_SUBCLASS_CLASS_FLAG | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    container: int = 0
    allocates: int = 0
    initializes: int = 0
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        index = index + 1
        if ptr_is_null(owner) != 0:
            return 0
        if ptr_eq(owner, global_load_ptr("py_object_root_cache")) != 0:
            continue
        tag: int = py_builtin_type_class_tag(owner)
        if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or tag == PY_TYPE_SET:
            if container != 0:
                return 0
            container = tag
        elif tag != -2 or (load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0:
            return 0
        elif container == 0 or container == PY_TYPE_TUPLE:
            # A class after a container cannot replace the container's own
            # __new__ and __init__, and tuple alone has no __init__.
            if container == 0 and _inherits_container_method(owner, cstr("__new__")) == 0:
                allocates = _PROGRAM_ALLOCATES
            if _inherits_container_method(owner, cstr("__init__")) == 0:
                initializes = _PROGRAM_INITIALIZES
    if container == 0:
        return 0
    if allocates != 0:
        store_i32(made, 0, container | allocates | initializes)
        return 3
    if initializes == 0:
        store_i32(made, 0, container)
        return 1
    return 0 if container == PY_TYPE_TUPLE else 2


def _program_allocator_is_plain(cls) -> int:
    """Whether the ``__new__`` of ``cls`` is a function of a class body that
    takes its arguments from a frame."""
    assigned = py_class_new_override(cls)
    if ptr_is_null(assigned) == 0:
        py_decref(assigned)
        return 0
    method = py_class_lookup(cls, cstr("__new__"))
    if ptr_is_null(method) != 0 or is_tagged_int(method) != 0:
        return 0
    if load_i32(method, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return 0
    return 1 if ptr_is_null(load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)) == 0 else 0


# Beside the answers of _container_class_constructor.
_MAKES_OTHER = 0         # the general call decides
_MAKES_PLAIN = 1024      # an instance of the class, which has all that a new one needs
_MAKES_EXCEPTION = 2048  # BaseException.__new__, which keeps the positional arguments
_MAKES_TEXT = 4096       # str.__new__


def _class_making_of_bases(cls) -> int:
    """_MAKES_TEXT or _MAKES_EXCEPTION when the bases of ``cls`` are program
    classes, object, and str or exceptions without members of their own."""
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & (PY_FLAG_IMMORTAL | PY_FLAG_CLASS_DICT_SUBCLASS
                 | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS | _STRUCTSEQ_CLASS_FLAG)) != 0:
        return _MAKES_OTHER
    raised: int = flags & _EXCEPTION_SUBCLASS_CLASS_FLAG
    if raised != 0 and (py_exc_layout_count(cls) != 0
                        or py_class_exception_override(cls, cstr("__new__")) != 0):
        return _MAKES_OTHER
    making: int = _MAKES_EXCEPTION if raised != 0 else _MAKES_OTHER
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) != 0:
            return _MAKES_OTHER
        if ptr_eq(owner, global_load_ptr("py_object_root_cache")) == 0:
            tag: int = py_builtin_type_class_tag(owner)
            if tag == PY_TYPE_STR and raised == 0:
                making = _MAKES_TEXT
            elif tag != -2:
                return _MAKES_OTHER
            elif ((load_i32(owner, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) != 0
                    and (raised == 0 or _is_builtin_exception_class(owner) == 0)):
                return _MAKES_OTHER
        index = index + 1
    return making


def _class_making_lookup(cls, init_out) -> int:
    """How a call of ``cls`` makes its instance: _MAKES_ and one of the above,
    or what _container_class_constructor puts into ``made``. ``init_out`` gets
    the borrowed compiled ``__init__`` that then runs, or NULL.

    A metaclass with a ``__call__`` and a ``__new__`` of the program have
    their own say. A container whose ``__new__`` only makes an empty one is
    made like a plain class.
    """
    store_ptr(init_out, 0, null())
    metaclass = _metaclass(cls)
    if ptr_is_null(metaclass) == 0 and py_builtin_type_class_tag(metaclass) != PY_TYPE_CLASS:
        if not _ptr_is_class(metaclass):
            return _MAKES_OTHER
        entry = _class_special_selection(metaclass, _SPECIAL_CALL)
        if ptr_is_null(entry) != 0 or load_i32(entry, 12) != _SELECTS_NOTHING:
            return _MAKES_OTHER
    making: int = _MAKES_PLAIN
    kind: int = 0
    if _class_has_plain_bases(cls) == 0:
        made = stack_alloc(8)
        store_i32(made, 0, 0)
        kind = _container_class_constructor(cls, made)
        if kind == 1 or kind == 3:
            return load_i32(made, 0) if kind == 1 or _program_allocator_is_plain(cls) != 0 else _MAKES_OTHER
        if kind == 0:
            making = _class_making_of_bases(cls)
            if making == _MAKES_OTHER:
                return _MAKES_OTHER
    if kind == 0 and (ptr_is_null(py_class_lookup(cls, cstr("__new__"))) == 0
                      or _object_overrides(cls, cstr("__new__")) != 0):
        return _MAKES_OTHER
    if py_class_init_is_assigned(cls) != 0:
        return _MAKES_OTHER
    init = py_class_lookup(cls, cstr("__init__"))
    if ptr_is_null(init) != 0:
        # object.__new__ checks the arguments of a class without an __init__.
        return making if making != _MAKES_PLAIN else _MAKES_OTHER
    if is_tagged_int(init) != 0 or load_i32(init, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
        return _MAKES_OTHER
    if (ptr_is_null(load_ptr(init, _FUNC_VECTOR_DESCRIPTOR_OFFSET)) != 0
            and _object_overrides(cls, cstr("__init__")) == 0):
        # ``C.__init__ = object.__init__``: object.__new__ checks the arguments.
        return _MAKES_OTHER
    store_ptr(init_out, 0, init)
    return making


def _class_making(cls):
    """The record of `_class_making_lookup` for ``cls``: what it returns at 12
    and the ``__init__`` at 16; NULL without memory for it.

    The epoch is read before the lookup, so a change of a class during it
    retires the record.
    """
    epoch: int = _class_attr_cache_epoch()
    table = global_load_ptr("py_class_making_table")
    if ptr_is_null(table) != 0:
        table = malloc(_CLASS_MAKING_ENTRIES * _CLASS_MAKING_ENTRY_SIZE)
        if ptr_is_null(table) != 0:
            return null()
        memset(table, 0, _CLASS_MAKING_ENTRIES * _CLASS_MAKING_ENTRY_SIZE)
        global_store_ptr("py_class_making_table", table)
    entry = ptr_add(
        table,
        ((ptr_to_int(cls) >> 4) & (_CLASS_MAKING_ENTRIES - 1)) * _CLASS_MAKING_ENTRY_SIZE,
    )
    if ptr_eq(load_ptr(entry, 0), cls) == 0 or load_i32(entry, 8) != epoch:
        init_out = stack_alloc(C_POINTER_SIZE)
        making: int = _class_making_lookup(cls, init_out)
        store_ptr(entry, 0, null())
        store_i32(entry, 8, epoch)
        store_i32(entry, 12, making)
        store_ptr(entry, 16, load_ptr(init_out, 0))
        store_ptr(entry, 0, cls)
    return entry


def _plain_class_init(cls):
    """A new reference to the ``__init__`` of a plain class, or NULL."""
    entry = _class_making(cls)
    if ptr_is_null(entry) != 0 or load_i32(entry, 12) != _MAKES_PLAIN:
        return null()
    return _attr_res_hold(entry)


def _plain_class_call(slots, tokens, selected) -> int:
    """Call the class in slot 1 with slots 2 and 3 when it is a plain one.

    ``selected`` stays 0 when it is not. The new instance goes to slot 12,
    owned. Slot 9 holds __init__, slot 6 the instance while it runs and slot
    10 its result.
    """
    cls = load_ptr(slots, C_POINTER_SIZE)
    store_ptr(slots, 9 * C_POINTER_SIZE, _plain_class_init(cls))
    if ptr_is_null(load_ptr(slots, 9 * C_POINTER_SIZE)) != 0:
        return 0
    store_i64(selected, 0, 1)
    if _special_adopt(slots, tokens, 9) != 0:
        return -1
    store_ptr(slots, 6 * C_POINTER_SIZE, py_instance_new(load_ptr(slots, C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, 6) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, 6 * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("py_instance_new returned NULL without setting an exception"))
    handled = stack_alloc(8)
    store_ptr(slots, 10 * C_POINTER_SIZE, py_func_try_vector_call_keywords(
        load_ptr(slots, 9 * C_POINTER_SIZE), load_ptr(slots, 6 * C_POINTER_SIZE),
        load_ptr(slots, 2 * C_POINTER_SIZE), load_ptr(slots, 3 * C_POINTER_SIZE), null(), handled))
    if load_i64(handled, 0) == 0:
        if _special_prepend(slots, tokens) != 0:
            return -1
        store_ptr(slots, 10 * C_POINTER_SIZE, py_func_call_kwargs(
            load_ptr(slots, 9 * C_POINTER_SIZE), load_ptr(slots, 7 * C_POINTER_SIZE),
            load_ptr(slots, 3 * C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, 10) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, 10 * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("class __init__ returned NULL without setting an exception"))
    if ptr_eq(load_ptr(slots, 10 * C_POINTER_SIZE), global_load_ptr("py_None")) == 0:
        _object_typed_error(cstr("__init__() should return None, not '"),
                            load_ptr(slots, 10 * C_POINTER_SIZE), cstr("'"))
        return -1
    result = ptr_add(slots, 12 * C_POINTER_SIZE)
    if pcc_gc_root_move(result, ptr_add(slots, 6 * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("class call result slot must be empty"))
    token: int = load_i64(tokens, 6 * C_POINTER_SIZE)
    store_i64(tokens, 6 * C_POINTER_SIZE, 0)
    if pcc_gc_foreign_lease_release(result, token) != 0:
        pcc_platform_abort()
        return -1
    return 0


_DIRECT_CALL_CALLABLE = 0
_DIRECT_CALL_ARGS = 1
_DIRECT_CALL_KEYWORDS = 2
_DIRECT_CALL_RESULT = 3
_DIRECT_CALL_INIT = 4
_DIRECT_CALL_INIT_RESULT = 5
_DIRECT_CALL_ERROR = 6
_DIRECT_CALL_COUNT = 7
_DIRECT_VALUES = 8
define_global_i32("pcc_direct_call_frame_map", 7)
define_global_i64("pcc_sentinel_type_bits", 0)


@c_abi_export("py_sentinel_type_init")
def py_sentinel_type_init(cls) -> int:
    """Publish only the immortal type from _pcc_sentinel, never a class by name."""
    if py_builtin_type_init(cls) != 0:
        return -1
    atomic_store_i64(global_addr("pcc_sentinel_type_bits"), 0, ptr_to_int(cls), "release")
    return 0


def _direct_sentinel(roots, sources, counts: i64) -> int:
    """sentinel(name) with an exact str. The type owns the three slot names.

    The caller keeps name live. This path has no Python __new__ frame, so the
    current activation defines the sentinel. The call frame owns the instance
    and the module name until publication or error cleanup.
    """
    cls = load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)
    if ptr_to_int(cls) != atomic_load_i64(global_addr("pcc_sentinel_type_bits"), 0, "acquire"):
        return 1
    if counts == 1:
        name_slot = load_ptr(sources, 0)
    elif counts == 0:
        args = load_ptr(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE)
        if (ptr_is_null(args) != 0 or py_tuple_len(args) != 1
                or ptr_is_null(load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)) == 0):
            return 1
        name_slot = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)
    else:
        return 1
    name = load_ptr(name_slot, 0)
    if ptr_is_null(name) != 0 or is_tagged_int(name) != 0 or load_i32(name, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
        return 1
    made = py_instance_new(cls)
    if ptr_is_null(made) != 0:
        return _special_error(cstr("sentinel allocation failed"))
    store_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE, made)
    if (py_obj_set_declared_field(made, cstr("_sentinel__name"), name) != 0
            or py_obj_set_declared_field(made, cstr("_sentinel__shown"), name) != 0):
        return _special_error(cstr("cannot set sentinel name"))
    module = py_frame_module_name_at(0)
    if ptr_is_null(module) != 0:
        return _special_error(cstr("cannot resolve sentinel module"))
    store_ptr(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE, module)
    if py_obj_set_declared_field(made, cstr("_sentinel__defined_in"), module) != 0:
        return _special_error(cstr("cannot set sentinel module"))
    return 0


def _direct_number_call(roots, sources, method) -> int:
    """Try a selected numeric __new__ once, then initialize its actual result.

    The vector binder can decline only before entry. The initializer slot
    keeps the allocator live while it can replace itself. Reload both class
    and result after the call, including when it returns a subclass instance.
    """
    method_slot = ptr_add(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)
    instance_slot = ptr_add(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)
    pcc_gc_store_root(method_slot, method)
    handled = stack_alloc(8)
    store_ptr(instance_slot, 0, py_func_try_vector_call_method_roots(
        load_ptr(method_slot, 0), load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE), sources, 1, handled))
    if load_i64(handled, 0) == 0:
        return 1
    if ptr_is_null(load_ptr(instance_slot, 0)) != 0:
        return _special_error(cstr("class __new__ returned NULL without setting an exception"))
    if pcc_gc_publish_owned_root(instance_slot) != 0 or py_err_occurred() != 0:
        return -1
    pcc_gc_store_root(method_slot, null())
    owner = _constructed_class(load_ptr(instance_slot, 0),
                               load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE))
    if ptr_is_null(owner) != 0:
        return 0
    # Neither numeric layout can have the dict or exception base initializer.
    return _direct_class_init(roots, sources, 1, owner)


def _too_many_arguments(name, given: int) -> int:
    """Raise the TypeError for ``given`` arguments where one is the most."""
    parts = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(parts, 0, name)
    store_ptr(parts, C_POINTER_SIZE, cstr(" expected at most 1 argument, got "))
    store_ptr(parts, 2 * C_POINTER_SIZE, _member_decimal(stack_alloc(24), given))
    _super_raise_message(3, parts, 3)
    return -1


def _direct_container_error(cls, container: int, found) -> int:
    """The TypeError for arguments that a container's constructor refuses."""
    given: int = load_i64(found, _CONTAINER_COUNT * C_POINTER_SIZE)
    named: int = load_i64(found, _CONTAINER_GIVEN * C_POINTER_SIZE)
    name = cstr("dict")
    if container == PY_TYPE_LIST:
        name = cstr("list")
    elif container == PY_TYPE_TUPLE:
        name = cstr("tuple")
    elif container == PY_TYPE_SET:
        name = cstr("set")
    if named != 0 and container != PY_TYPE_DICT:
        parts = stack_alloc(2 * C_POINTER_SIZE)
        store_ptr(parts, 0, name)
        store_ptr(parts, C_POINTER_SIZE, cstr("() takes no keyword arguments"))
        _super_raise_message(3, parts, 2)
        return -1
    if container == PY_TYPE_SET:
        name = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
    return _too_many_arguments(name, given)


def _program_initializes(cls, container: int) -> int:
    """Whether the first ``__init__`` of a class over ``container`` is not the
    container's. A tuple has none, so any class of the program can have it."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        owner = pcc_gc_load_ptr(cls, ptr_add(load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET), index * C_POINTER_SIZE))
        tag: int = py_builtin_type_class_tag(owner)
        if tag == container and container != PY_TYPE_TUPLE:
            return 0
        if tag == -2 and _inherits_container_method(owner, cstr("__init__")) == 0:
            return 1
        index = index + 1
    return 0


# What _direct_container_arguments finds: the slot of the only positional
# argument or NULL, a dict of keywords or NULL, the numbers of positional
# arguments and of keywords in the sources, and whether there is any keyword.
_CONTAINER_ARGUMENT = 0
_CONTAINER_KEYWORDS = 1
_CONTAINER_COUNT = 2
_CONTAINER_NAMED = 3
_CONTAINER_GIVEN = 4
_CONTAINER_ARGUMENT_WORDS = 5


def _direct_container_arguments(roots, sources, counts: i64, container: int, found) -> int:
    """Read the arguments of a call for list, tuple, dict or set: 1 or 0 for
    some or none, or -1 when it refuses them."""
    count: int = int(counts) & 255
    named: int = int(counts) >> 8
    argument = null()
    keywords = null()
    if ptr_is_null(sources) == 0:
        if count != 0:
            argument = load_ptr(sources, 0)
    else:
        keywords = load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)
        if ptr_eq(keywords, global_load_ptr("py_None")) != 0:
            keywords = null()
        args = load_ptr(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE)
        if ptr_is_null(args) == 0:
            count = py_tuple_len(args)
            if count != 0:
                argument = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)
    given: int = 1 if named != 0 or ptr_is_null(keywords) == 0 else 0
    store_ptr(found, _CONTAINER_ARGUMENT * C_POINTER_SIZE, argument)
    store_ptr(found, _CONTAINER_KEYWORDS * C_POINTER_SIZE, keywords)
    store_i64(found, _CONTAINER_COUNT * C_POINTER_SIZE, count)
    store_i64(found, _CONTAINER_NAMED * C_POINTER_SIZE, named)
    store_i64(found, _CONTAINER_GIVEN * C_POINTER_SIZE, given)
    if count > 1 or (given != 0 and container != PY_TYPE_DICT):
        return -1
    return 1 if count != 0 or given != 0 else 0


def _direct_container_fill(sources, container: int, receiver, value, found) -> int:
    """``receiver`` is NULL for a new instance, whose value is empty."""
    named: int = load_i64(found, _CONTAINER_NAMED * C_POINTER_SIZE)
    argument = load_ptr(found, _CONTAINER_ARGUMENT * C_POINTER_SIZE)
    keywords = load_ptr(found, _CONTAINER_KEYWORDS * C_POINTER_SIZE)
    named_sources = null()
    if named != 0:
        named_sources = ptr_add(sources, load_i64(found, _CONTAINER_COUNT * C_POINTER_SIZE) * C_POINTER_SIZE)
    if ptr_is_null(receiver) != 0:
        return _container_subclass_fill(container, value, argument, named_sources, named, keywords)
    return _container_subclass_init(container, receiver, value, argument, named_sources, named, keywords)


def _direct_container_call(roots, sources, counts: i64, container: int) -> int:
    """Make an instance of a class over ``container`` with the methods of that.

    The value waits in the initializer's result slot until the instance in
    the result slot has it."""
    cls_slot = ptr_add(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)
    value_slot = ptr_add(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE)
    found = stack_alloc(_CONTAINER_ARGUMENT_WORDS * C_POINTER_SIZE)
    status: int = _direct_container_arguments(roots, sources, counts, container, found)
    if status < 0 and container == PY_TYPE_TUPLE:
        # Only tuple refuses arguments before there is an instance.
        return _direct_container_error(load_ptr(cls_slot, 0), container, found)
    epoch: int = _class_attr_cache_epoch()
    if _container_subclass_new(container, cls_slot, load_ptr(found, _CONTAINER_ARGUMENT * C_POINTER_SIZE),
                               1 if status > 0 else 0, value_slot,
                               ptr_add(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)) != 0:
        return -1
    if _class_attr_cache_epoch() != epoch and _program_initializes(load_ptr(cls_slot, 0), container) != 0:
        # The source of a tuple, or a finalizer, gave the class an __init__.
        pcc_gc_store_root(value_slot, null())
        return _direct_class_init(roots, sources, counts, load_ptr(cls_slot, 0))
    if status < 0:
        return _direct_container_error(load_ptr(cls_slot, 0), container, found)
    if status == 0 or container == PY_TYPE_TUPLE:
        return 0
    return _direct_container_fill(sources, container, null(), load_ptr(value_slot, 0), found)


def _direct_container_init(roots, sources, counts: i64, container: int, owner) -> int:
    """The ``__init__`` of list, dict or set for the instance of ``owner`` in
    the result slot, which a ``__new__`` of the program returned."""
    found = stack_alloc(_CONTAINER_ARGUMENT_WORDS * C_POINTER_SIZE)
    status: int = _direct_container_arguments(roots, sources, counts, container, found)
    if container == PY_TYPE_LIST:
        # list leaves the keywords to the __new__ of the program.
        count: int = load_i64(found, _CONTAINER_COUNT * C_POINTER_SIZE)
        store_ptr(found, _CONTAINER_KEYWORDS * C_POINTER_SIZE, null())
        store_i64(found, _CONTAINER_NAMED * C_POINTER_SIZE, 0)
        store_i64(found, _CONTAINER_GIVEN * C_POINTER_SIZE, 0)
        status = -1 if count > 1 else count
    if status < 0:
        return _direct_container_error(owner, container, found)
    instance = load_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)
    value = py_dict_payload(instance) if container == PY_TYPE_DICT else py_container_subclass_storage(instance, container)
    if ptr_is_null(value) != 0:
        return _special_error(cstr("builtin subclass instance has no value"))
    return _direct_container_fill(sources, container, instance, value, found)


def _direct_allocator_call(roots, sources, counts: i64, container: int, initializes: int) -> int:
    """Call the ``__new__`` of a class with _PROGRAM_ALLOCATES once, then
    initialize its actual result. The binder can decline only before entry."""
    cls_slot = ptr_add(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)
    method_slot = ptr_add(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)
    instance_slot = ptr_add(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)
    epoch: int = _class_attr_cache_epoch()
    if _hold_class_function(method_slot, load_ptr(cls_slot, 0), cstr("__new__")) == 0:
        return 1
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    if counts > 255:
        store_ptr(instance_slot, 0, py_func_try_vector_call_named_roots(
            load_ptr(method_slot, 0), load_ptr(cls_slot, 0), sources, counts, null(), handled))
    elif counts > 0:
        store_ptr(instance_slot, 0, py_func_try_vector_call_method_roots(
            load_ptr(method_slot, 0), load_ptr(cls_slot, 0), sources, counts, handled))
    else:
        store_ptr(instance_slot, 0, py_func_try_vector_call_keywords(
            load_ptr(method_slot, 0), load_ptr(cls_slot, 0),
            load_ptr(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE),
            load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE), null(), handled))
    if load_i64(handled, 0) == 0:
        return 1
    if ptr_is_null(load_ptr(instance_slot, 0)) != 0:
        return _special_error(cstr("class __new__ returned NULL without setting an exception"))
    if pcc_gc_publish_owned_root(instance_slot) != 0 or py_err_occurred() != 0:
        return -1
    pcc_gc_store_root(method_slot, null())
    owner = _constructed_class(load_ptr(instance_slot, 0), load_ptr(cls_slot, 0))
    if ptr_is_null(owner) != 0:
        return 0
    if ptr_eq(owner, load_ptr(cls_slot, 0)) == 0 or _class_attr_cache_epoch() != epoch:
        initializes = _program_initializes(owner, container)
    if initializes != 0:
        return _direct_class_init(roots, sources, counts, owner)
    return 0 if container == PY_TYPE_TUPLE else _direct_container_init(roots, sources, counts, container, owner)


def _direct_class_call(roots, sources, counts: i64) -> int:
    """Construct and initialize once over the owning roots of `_direct_call`."""
    cls = load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)
    entry = _class_making(cls)
    making: int = _MAKES_OTHER if ptr_is_null(entry) != 0 else load_i32(entry, 12)
    if making != _MAKES_OTHER and ptr_is_null(load_ptr(entry, 16)) == 0:
        init = _attr_res_hold(entry)
        if ptr_is_null(init) != 0:
            # Another thread changed a class since: the general call looks again.
            return 1
        store_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE, init)
    if making > _MAKES_PLAIN:
        status: int = _direct_builtin_new(roots, sources, counts, making)
        if status != 0 or ptr_is_null(load_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)) != 0:
            return status
        return _direct_class_init(roots, sources, counts, null())
    if making == _MAKES_OTHER:
        if counts == 1:
            if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
                    & (PY_FLAG_IMMORTAL | PY_FLAG_CLASS_DICT_SUBCLASS | PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS
                       | _EXCEPTION_SUBCLASS_CLASS_FLAG | _STRUCTSEQ_CLASS_FLAG)) == 0:
                method = _number_constructor(cls)
                if (ptr_is_null(method) == 0
                        and ptr_is_null(load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)) == 0):
                    return _direct_number_call(roots, sources, method)
        return _direct_sentinel(roots, sources, counts)
    if making < _MAKES_PLAIN:
        if making >= _PROGRAM_ALLOCATES:
            return _direct_allocator_call(roots, sources, counts, making & (_PROGRAM_ALLOCATES - 1),
                                          making & _PROGRAM_INITIALIZES)
        return _direct_container_call(roots, sources, counts, making)
    store_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE,
              py_instance_new(load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)))
    if ptr_is_null(load_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("py_instance_new returned NULL without setting an exception"))
    return _direct_class_init(roots, sources, counts, null())


def _direct_builtin_new(roots, sources, counts: i64, making: int) -> int:
    """The instance that BaseException.__new__ or str.__new__ makes of the
    call's arguments, which the caller keeps. 1 with nothing done when no
    ``__init__`` of the program takes its keywords, which the builtin one then
    refuses or reads."""
    named: int = 0
    if counts > 255 or ptr_is_null(load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)) == 0:
        named = 1
    if named != 0 and (making == _MAKES_TEXT or ptr_is_null(load_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)) != 0):
        return 1
    given: int = int(counts) & 255
    if given > _DIRECT_VALUES:
        return 1
    args_slot = ptr_add(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE)
    if given > 1 or given == 1 and making == _MAKES_TEXT:
        words = stack_alloc(_DIRECT_VALUES * C_POINTER_SIZE)
        index: int = 0
        while index < given:
            store_ptr(words, index * C_POINTER_SIZE, load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0))
            index = index + 1
        store_ptr(args_slot, 0, py_tuple_of_values(words, given, 0))
        if ptr_is_null(load_ptr(args_slot, 0)) != 0:
            return -1
    args = load_ptr(args_slot, 0)
    cls = load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)
    if making == _MAKES_TEXT:
        made = py_str_subclass_new(cls, args, null())
    else:
        # The state keeps one argument as it is and more in their tuple.
        count: int = 0 if ptr_is_null(args) != 0 else py_tuple_len(args)
        if count > 1:
            made = pcc_exception_new_kept(cls, args, 1)
        elif count == 1:
            made = pcc_exception_new_kept(cls, load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET), 0)
        elif given == 1:
            made = pcc_exception_new_kept(cls, load_ptr(load_ptr(sources, 0), 0), 0)
        else:
            made = pcc_exception_new_kept(cls, null(), 0)
    store_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE, made)
    if ptr_is_null(made) != 0:
        return _special_error(cstr("class __new__ returned NULL without setting an exception"))
    return 0


def _hold_class_function(slot, cls, name) -> int:
    """Put the function that ``cls`` has for ``name`` in its method table into
    an empty root: 1, or 0 when it has none.

    A __new__ was admitted on the sole-carrier path, but arbitrary allocator
    code may have since started another mutator. The method-table lookup
    borrows its value. Re-admit the fast path now, or retain that value under
    the same graph lease as the table's namespace writers. The slot is empty,
    so this store does not release a displaced callable. No Python call under
    lease.
    """
    guarded: int = 0
    if pcc_gc_counts_alone() == 0:
        pcc_py_gc_minor_graph_lock()
        guarded = 1
    function = py_class_lookup(cls, name)
    usable: int = 0
    if (ptr_is_null(function) == 0 and is_tagged_int(function) == 0
            and load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC):
        pcc_gc_store_root(slot, function)
        usable = 1
    if guarded != 0:
        pcc_py_gc_minor_graph_unlock()
    return usable


def _direct_class_init(roots, sources, counts: i64, owner) -> int:
    """Use the chosen plain initializer, or look it up on the class just constructed."""
    init_slot = ptr_add(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE)
    instance_slot = ptr_add(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)
    returned_slot = ptr_add(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE)
    if ptr_is_null(owner) == 0:
        if py_class_init_is_assigned(owner) != 0:
            return _direct_assigned_init(roots, sources, counts, owner)
        if _hold_class_function(init_slot, owner, cstr("__init__")) == 0:
            return -1 if py_err_occurred() != 0 else 0
    if counts > 255:
        py_obj_call_keywords_borrowed_roots(init_slot, instance_slot, sources, counts, returned_slot, null())
    elif counts > 0:
        py_obj_call_vector_borrowed_roots(init_slot, instance_slot, sources, counts, returned_slot, 1)
    else:
        store_ptr(returned_slot, 0, py_obj_call_method_kwargs(
            load_ptr(init_slot, 0), load_ptr(instance_slot, 0),
            load_ptr(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE),
            load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)))
    returned = load_ptr(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE)
    if ptr_is_null(returned) != 0:
        return _special_error(cstr("class __init__ returned NULL without setting an exception"))
    if ptr_eq(returned, global_load_ptr("py_None")) == 0:
        _object_typed_error(cstr("__init__() should return None, not '"), returned, cstr("'"))
        return -1
    return 0


def _direct_assigned_init(roots, sources, counts: i64, owner) -> int:
    """`_direct_class_init` for an ``__init__`` that py_class_init_is_assigned
    names, which takes a tuple and a dict."""
    args_slot = ptr_add(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE)
    keywords_slot = ptr_add(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE)
    if ptr_is_null(sources) == 0:
        count: int = int(counts) & 255
        named: int = int(counts) >> 8
        args = py_tuple_new(count)
        if ptr_is_null(args) != 0:
            return -1
        pcc_gc_store_root(args_slot, args)
        py_decref(args)
        index: int = 0
        while index < count:
            py_tuple_set_item(load_ptr(args_slot, 0), index, load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0))
            index = index + 1
        if named != 0:
            keywords = py_dict_new()
            if ptr_is_null(keywords) != 0:
                return -1
            pcc_gc_store_root(keywords_slot, keywords)
            py_decref(keywords)
            index = 0
            while index < named and py_err_occurred() == 0:
                py_dict_set(load_ptr(keywords_slot, 0), load_ptr(sources, (count + named + index) * C_POINTER_SIZE),
                            load_ptr(load_ptr(sources, (count + index) * C_POINTER_SIZE), 0))
                index = index + 1
            if py_err_occurred() != 0:
                return -1
    return py_class_assigned_init(load_ptr(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE), owner,
                                  load_ptr(args_slot, 0), load_ptr(keywords_slot, 0))


def _instance_call_function(value):
    """A new reference to the plain function that the class of the native
    instance ``value`` selects for ``__call__``, or NULL."""
    if not _special_native_instance(value):
        return null()
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, _SPECIAL_CALL)
    if ptr_is_null(entry) != 0:
        return null()
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return null()
    return _attr_res_hold(entry)


@c_abi_export("py_instance_call_borrowed_roots")
def py_instance_call_borrowed_roots(instance, sources, counts: i64, result_slot) -> i64:
    """Call a native instance with the values of a call's borrowed slots.

    They are `py_obj_call_vector_borrowed_roots`'s, or with keywords
    `py_obj_call_keywords_borrowed_roots`'s, and the caller's root holds the
    instance too. Returns 1 with nothing observable done when the class's
    ``__call__`` needs the general call. No exception is pending.
    """
    function = _instance_call_function(instance)
    if ptr_is_null(function) != 0:
        return i64(1)
    handled = stack_alloc(8)
    if counts > 255:
        result = py_func_try_vector_call_named_roots(function, instance, sources, counts, null(), handled)
    else:
        result = py_func_try_vector_call_method_roots(function, instance, sources, counts, handled)
    status: int = 1
    if load_i64(handled, 0) != 0:
        store_ptr(result_slot, 0, result)
        status = -1
        if ptr_is_null(result) == 0 and pcc_gc_publish_owned_root(result_slot) == 0:
            status = 0
    py_decref(function)
    return i64(status)


def _direct_call(callable_obj, args, kwargs, result_slot, is_class: int, sources, counts: i64) -> int:
    """Call a compiled function or a plain class without the call transaction.

    With ``is_class`` 2 it calls an instance through the plain function that
    its class selects for ``__call__``.

    Returns 1 with nothing observable done when the call is of another shape.
    One frame owns the callable and its arguments, and what the call makes,
    until ``result_slot`` has the result. The caller has no pending exception.
    A class may get its values from ``sources`` instead, as
    `py_class_call_borrowed_roots` does.
    """
    roots = stack_alloc(_DIRECT_CALL_COUNT * C_POINTER_SIZE)
    memset(roots, 0, _DIRECT_CALL_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_direct_call_frame_map"), roots)
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE), callable_obj)
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE), args)
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE), kwargs)
    result = ptr_add(roots, _DIRECT_CALL_RESULT * C_POINTER_SIZE)
    status: int = 0
    if is_class == 1:
        status = _direct_class_call(roots, sources, counts)
    else:
        handled = stack_alloc(8)
        store_i64(handled, 0, 0)
        function = load_ptr(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE)
        receiver = null()
        if is_class != 0:
            receiver = function
            function = _instance_call_function(receiver)
            store_ptr(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE, function)
        store_ptr(result, 0, py_func_try_vector_call_keywords(
            function, receiver,
            load_ptr(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE),
            load_ptr(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE), null(), handled))
        if load_i64(handled, 0) == 0:
            status = 1
        elif ptr_is_null(load_ptr(result, 0)) != 0:
            status = _special_error(cstr("call failed without an exception"))
    if status == 0:
        if py_err_occurred() != 0:
            status = -1
        elif pcc_gc_root_move(result_slot, result) != 0:
            status = _special_error(cstr("special-call result destination must be empty"))
    if status < 0:
        py_tls_exc_swap_slot(ptr_add(roots, _DIRECT_CALL_ERROR * C_POINTER_SIZE))
        pcc_gc_store_root(result, null())
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_INIT_RESULT * C_POINTER_SIZE), null())
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_INIT * C_POINTER_SIZE), null())
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_KEYWORDS * C_POINTER_SIZE), null())
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_ARGS * C_POINTER_SIZE), null())
    pcc_gc_store_root(ptr_add(roots, _DIRECT_CALL_CALLABLE * C_POINTER_SIZE), null())
    if status < 0:
        py_clear_exception()
        py_tls_exc_swap_slot(ptr_add(roots, _DIRECT_CALL_ERROR * C_POINTER_SIZE))
    pcc_gc_frame_leave(roots)
    return status


def _direct_call_shape(callable_obj, args, kwargs) -> int:
    """1 for a function `_direct_call` may enter, 2 for a class, 3 for an
    instance, else 0."""
    if ptr_is_null(callable_obj) != 0 or is_tagged_int(callable_obj) != 0:
        return 0
    if ptr_is_null(args) == 0:
        if is_tagged_int(args) != 0 or load_i32(args, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
            return 0
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if is_tagged_int(kwargs) != 0 or load_i32(kwargs, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
            return 0
    tag: int = load_i32(callable_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FUNC:
        if ptr_is_null(load_ptr(callable_obj, _FUNC_VECTOR_DESCRIPTOR_OFFSET)) == 0:
            return 1
        if pcc_is_instance_bound_method(callable_obj) != 0:
            return 1
        return 0
    if tag == PY_TYPE_CLASS and _ptr_is_class(callable_obj) and py_obj_call_context_is_deferred() == 0:
        return 2
    if _special_native_instance(callable_obj):
        return 3
    return 0


@c_abi_export("py_class_call_borrowed_roots")
def py_class_call_borrowed_roots(cls, sources, counts: i64, result_slot) -> i64:
    """Call a plain class with the values of a call's borrowed slots.

    They are `py_obj_call_vector_borrowed_roots`'s, or with keywords
    `py_obj_call_keywords_borrowed_roots`'s. Returns 1 with nothing
    observable done when the class needs the general call.
    """
    if _direct_call_shape(cls, null(), null()) != 2:
        return i64(1)
    return i64(_direct_call(cls, null(), null(), result_slot, 1, sources, counts))


@c_abi_export("py_obj_call_slots")
def py_obj_call_slots(callable_slot, args_slot, kwargs_slot, result_slot) -> int:
    """Slot entry for generic calls; raw py_obj_call remains compatibility ABI."""
    if ptr_is_null(callable_slot) != 0 or ptr_is_null(result_slot) != 0:
        return _special_error(cstr("call requires source and output root slots"))
    if py_err_occurred() == 0:
        args = null()
        kwargs = null()
        if ptr_is_null(args_slot) == 0:
            args = load_ptr(args_slot, 0)
        if ptr_is_null(kwargs_slot) == 0:
            kwargs = load_ptr(kwargs_slot, 0)
            if (ptr_is_null(kwargs) == 0 and is_tagged_int(kwargs) == 0
                    and load_i32(kwargs, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_DICT
                    and load_i64(kwargs, PYDICTOBJECT_ITEM_COUNT_OFFSET) == 0):
                # ``f(*args, **{})`` passes no keyword.
                kwargs = null()
                kwargs_slot = null()
        shape: int = _direct_call_shape(load_ptr(callable_slot, 0), args, kwargs)
        if shape != 0:
            direct: int = _direct_call(load_ptr(callable_slot, 0), args, kwargs, result_slot, shape - 1, null(), 0)
            if direct <= 0:
                return direct
        if shape == 1:
            # ``dict.__init__(self, items, **more)``.
            direct = int(pcc_inherited_init_call(load_ptr(callable_slot, 0), null(), args, kwargs, result_slot))
            if direct <= 0:
                return direct
    if py_stack_exhausted(cstr(" while calling a Python object")) != 0:
        return -1
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, 1, callable_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 2, args_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 3, kwargs_slot, 0)
        if status == 0:
            status = _special_validate_arguments(slots)
        if status == 0:
            selected = stack_alloc(8)
            store_i64(selected, 0, 0)
            callable_obj = load_ptr(slots, C_POINTER_SIZE)
            tag: int = -1
            if ptr_is_null(callable_obj) == 0 and is_tagged_int(callable_obj) == 0:
                tag = load_i32(callable_obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
            if tag == PY_TYPE_FUNC:
                # Dispatch the actual value, never a guessed global or an
                # annotated receiver. The slot transaction owns both inputs
                # and still handles publication and exception cleanup. A
                # handled NULL is an exception, not permission to retry.
                keywords = load_ptr(slots, 3 * C_POINTER_SIZE)
                if ptr_is_null(keywords) != 0 or ptr_eq(keywords, global_load_ptr("py_None")) != 0:
                    result = py_func_try_vector_call_method(
                        callable_obj, null(), load_ptr(slots, 2 * C_POINTER_SIZE), selected)
                    store_ptr(slots, 12 * C_POINTER_SIZE, result)
            elif tag == PY_TYPE_STATICMETHOD:
                source = ptr_add(callable_obj, PYSTATICMETHODOBJECT_FUNC_OFFSET)
                status = _special_copy(slots, tokens, 9, source, 0)
                if status == 0:
                    status = py_obj_call_slots(ptr_add(slots, 9 * C_POINTER_SIZE), ptr_add(slots, 2 * C_POINTER_SIZE), ptr_add(slots, 3 * C_POINTER_SIZE), ptr_add(slots, 12 * C_POINTER_SIZE))
                store_i64(selected, 0, 1)
            elif _ptr_is_class(callable_obj) and py_obj_call_context_is_deferred() != 0:
                status = py_obj_call_slots_sync(ptr_add(slots, C_POINTER_SIZE), ptr_add(slots, 2 * C_POINTER_SIZE), ptr_add(slots, 3 * C_POINTER_SIZE), ptr_add(slots, 12 * C_POINTER_SIZE))
                store_i64(selected, 0, 1)
            elif _ptr_is_class(callable_obj) or _special_native_instance(callable_obj):
                if tag == PY_TYPE_CLASS:
                    status = _plain_class_call(slots, tokens, selected)
                if status == 0 and load_i64(selected, 0) == 0:
                    status = py_obj_special_call_slots(ptr_add(slots, C_POINTER_SIZE), cstr("__call__"), ptr_add(slots, 2 * C_POINTER_SIZE), ptr_add(slots, 3 * C_POINTER_SIZE), ptr_add(slots, 12 * C_POINTER_SIZE), selected)
            if status == 0 and load_i64(selected, 0) == 0:
                store_ptr(slots, 12 * C_POINTER_SIZE, py_obj_call_default(load_ptr(slots, C_POINTER_SIZE), load_ptr(slots, 2 * C_POINTER_SIZE), load_ptr(slots, 3 * C_POINTER_SIZE)))
            if status == 0:
                status = _special_adopt(slots, tokens, 12)
            if status == 0:
                status = _special_publish(slots, tokens, result_slot)
    else:
        _special_error(cstr("call root registration failed"))
    if status < 0:
        _special_error(cstr("call failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


@c_abi_export("py_obj_special_present")
def py_obj_special_present(value, name) -> int:
    """Type-level presence only, for an independently address-leased value.

    The caller retains an owning source slot and its counted address lease.
    This graph transaction reads namespace/method slots without binding a
    descriptor or invoking user code. A present None descriptor still counts
    as present; raw native method addresses are never traced as objects.
    """
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0 or ptr_is_null(name) != 0:
        return 0
    if pcc_capi_is_cext_type_tag(load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)) != 0:
        return 1 if pcc_capi_special_state(value, name) != 0 else 0
    if _special_native_instance(value):
        cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
        member: int = _builtin_member_code(cls, name)
        if member == 2 or member == 3:
            # A lazy builtin iterator's __next__ and __iter__ live in no
            # method table (_builtin_member_code).
            return 1
    found: int = 0
    record = stack_alloc(2 * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    owner_source = null()
    if _ptr_is_class(value):
        owner_source = ptr_add(value, PYCLASSOBJECT_METACLASS_OFFSET)
    elif _special_native_instance(value):
        owner_source = ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET)
    if ptr_is_null(owner_source) == 0:
        owner = pcc_gc_resolve_root_slot_unlocked(owner_source, 0)
        if ptr_is_null(owner) == 0:
            _special_lookup_locked(owner, name, record)
            if load_i64(record, 0) != 0:
                found = 1
    pcc_py_gc_minor_graph_unlock()
    return found


@c_abi_export("py_obj_special_state")
def py_obj_special_state(value, name) -> int:
    """py_obj_special_present that tells a None member apart: 0 absent,
    1 present, 2 present and None (``__reversed__ = None`` makes an object
    not reversible). Type-level only, for an address-leased value."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0 or ptr_is_null(name) != 0:
        return 0
    if pcc_capi_is_cext_type_tag(load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)) != 0:
        return pcc_capi_special_state(value, name)
    if _special_native_instance(value):
        cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
        member: int = _builtin_member_code(cls, name)
        if member == 2 or member == 3:
            return 1
    state: int = 0
    record = stack_alloc(2 * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    owner_source = null()
    if _ptr_is_class(value):
        owner_source = ptr_add(value, PYCLASSOBJECT_METACLASS_OFFSET)
    elif _special_native_instance(value):
        owner_source = ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET)
    if ptr_is_null(owner_source) == 0:
        owner = pcc_gc_resolve_root_slot_unlocked(owner_source, 0)
        if ptr_is_null(owner) == 0:
            slot = _special_lookup_locked(owner, name, record)
            kind: int = load_i64(record, 0)
            if kind != 0:
                state = 1
                if kind == 1 and ptr_is_null(slot) == 0:
                    if ptr_eq(load_ptr(slot, 0), global_load_ptr("py_None")) != 0:
                        state = 2
    pcc_py_gc_minor_graph_unlock()
    return state


# The method a class selects for one of the names in _special_method_name,
# keyed by the class and the name, as `__getattribute__` absence is keyed by
# the class: every comparison of two instances asks for its method before the
# named binary protocol (an ``x in list`` scan once per element), and every
# str(), repr() or len() of an instance, loop step and ``with`` statement
# for its own. The selection is the protocol's own
# (_special_lookup_locked over the MRO and the builtin namespaces it
# consults): no method, a plain function (a namespace or method-table entry
# holding a non-builtin PY_TYPE_FUNC), or anything else, which only the
# protocol calls. The function is borrowed from that entry; the class epoch
# retires the record on every namespace write, alias retirement or class
# deallocation. The named protocol asks for a method by a constant string:
# the string's address is then the key in place of a number below.
# Entry: +0 class  +8 epoch  +12 selection  +16 borrowed function  +24 key
# +32 whether every base is a program's class or object (for such a string).
define_thread_local_ptr_null("py_attr_special_method_table")
_SPECIAL_METHOD_ENTRIES = 4096
_SPECIAL_METHOD_ENTRY_SIZE = 40
_SPECIAL_EQ = 0
_SPECIAL_STR = 1
_SPECIAL_REPR = 2
_SPECIAL_LEN = 3

# The other comparisons: this plus the operator, 0..5 being < <= == != > >=.
_SPECIAL_COMPARE = 4
_SPECIAL_NEXT = 10
_SPECIAL_ENTER = 11
_SPECIAL_EXIT = 12
_SPECIAL_SETATTR = 13
_SPECIAL_DELATTR = 14
_SPECIAL_CALL = 15
_SPECIAL_DEL = 16
_SPECIAL_HASH = 17
_SPECIAL_GET = 18
_SPECIAL_SET = 19
_SPECIAL_DELETE = 20
# What decides the truth of an instance: __bool__, or __len__ where there is none.
_SPECIAL_TRUTH = 21
# What decides the hash of an instance: __hash__, or the place of an object
# whose class has neither __hash__ nor __eq__.
_SPECIAL_HASHING = 22
_SPECIAL_NUMBERS = 4096  # less than any address
_SELECTS_NOTHING = 1
_SELECTS_FUNCTION = 2
_SELECTS_OTHER = 3
_SELECTS_NONE = 4  # for _SPECIAL_TRUTH alone: __bool__ is None
# In the last word of a record of __len__, the truth, the hash or a name: the
# member is the one of the builtin base, so the value that the instance keeps
# has the answer. A str has no entry for its hash.
_BUILTIN_PART = 5
_FROZENSET_CLASS_TAG = -6  # py_builtin_type_class_tag of frozenset


@c_abi_export("py_class_special_thread_exit")
def py_class_special_thread_exit() -> None:
    """Free the method tables of a thread that ends."""
    free(global_load_ptr("py_class_making_table"))
    global_store_ptr("py_class_making_table", null())
    free(global_load_ptr("py_attr_special_method_table"))
    global_store_ptr("py_attr_special_method_table", null())


@c_abi_export("pcc_class_special_method_name")
def _special_method_name(which: int):
    if which == _SPECIAL_STR:
        return cstr("__str__")
    if which == _SPECIAL_REPR:
        return cstr("__repr__")
    if which == _SPECIAL_LEN:
        return cstr("__len__")
    if which == _SPECIAL_COMPARE:
        return cstr("__lt__")
    if which == _SPECIAL_COMPARE + 1:
        return cstr("__le__")
    if which == _SPECIAL_COMPARE + 3:
        return cstr("__ne__")
    if which == _SPECIAL_COMPARE + 4:
        return cstr("__gt__")
    if which == _SPECIAL_COMPARE + 5:
        return cstr("__ge__")
    if which == _SPECIAL_NEXT:
        return cstr("__next__")
    if which == _SPECIAL_ENTER:
        return cstr("__enter__")
    if which == _SPECIAL_EXIT:
        return cstr("__exit__")
    if which == _SPECIAL_SETATTR:
        return cstr("__setattr__")
    if which == _SPECIAL_DELATTR:
        return cstr("__delattr__")
    if which == _SPECIAL_CALL:
        return cstr("__call__")
    if which == _SPECIAL_DEL:
        return cstr("__del__")
    if which == _SPECIAL_HASH or which == _SPECIAL_HASHING:
        return cstr("__hash__")
    if which == _SPECIAL_GET:
        return cstr("__get__")
    if which == _SPECIAL_SET:
        return cstr("__set__")
    if which == _SPECIAL_DELETE:
        return cstr("__delete__")
    if which == _SPECIAL_TRUTH:
        return cstr("__bool__")
    if which >= _SPECIAL_NUMBERS:
        return int_to_ptr(which)
    return cstr("__eq__")


def _special_method_entry(table, cls, which: int):
    # Four names of one class occupy neighbouring entries; each further group
    # of four is an eighth of the table away, so no two of these names share an
    # entry of a class. The odd factor keeps the strings of one module, which
    # are a few bytes apart, in entries of their own.
    index: int = 0
    if which >= _SPECIAL_NUMBERS:
        index = (ptr_to_int(cls) >> 4) + which * 5
    else:
        index = ((ptr_to_int(cls) >> 2) | (which & 3)) + (which >> 2) * (
            _SPECIAL_METHOD_ENTRIES // 8
        )
    index = index & (_SPECIAL_METHOD_ENTRIES - 1)
    return ptr_add(table, index * _SPECIAL_METHOD_ENTRY_SIZE)


def _builtin_part_answers_locked(cls, name, slot) -> int:
    """Whether ``slot``, which the lookup of ``name`` found for ``cls``, is
    the member of the builtin base whose value or items an instance keeps.
    A class before that base replaces the member, and one after it can only
    add a member that the base does not have."""
    if ptr_is_null(slot) != 0:
        return 0
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    record = stack_alloc(2 * C_POINTER_SIZE)
    index: int = 0
    while index < count:
        tag: int = py_builtin_type_class_tag(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)))
        if (tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX
                or tag == PY_TYPE_STR or tag == PY_TYPE_BYTES
                or tag == PY_TYPE_TUPLE or tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_SET
                or tag == _FROZENSET_CLASS_TAG or tag == PY_TYPE_BYTEARRAY):
            if ptr_eq(_special_lookup_locked(cls, name, record, index), slot) == 0:
                return 0
            return 0 if ptr_eq(_special_lookup_locked(cls, name, record, index + 1), slot) != 0 else 1
        index = index + 1
    return 0


def _instance_stored_part(o, cls):
    """What _instance_builtin_part answers with, but NULL for a list, dict or
    set that has not been used yet."""
    slot = _instance_builtin_payload_slot(o, cls)
    if ptr_is_null(slot) != 0:
        return null()
    return pcc_gc_load_ptr(o, slot)


def _instance_builtin_part(o, cls):
    """The int, str, dict, ... (borrowed) that an instance of a builtin's
    subclass keeps; NULL for another instance. An empty list, dict or set is
    made on its first use, which can be this one."""
    part = _instance_stored_part(o, cls)
    if ptr_is_null(part) == 0:
        return part
    flags: int = load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        return py_dict_payload(o)
    if (flags & PY_FLAG_CLASS_BUILTIN_CONTAINER_SUBCLASS) != 0:
        part = py_container_subclass_storage(o, PY_TYPE_LIST)
        if ptr_is_null(part) != 0 and py_err_occurred() == 0:
            part = py_container_subclass_storage(o, PY_TYPE_SET)
    return part


@c_abi_export("pcc_class_special_selection")
def _class_special_selection(cls, which: int):
    """The live record of the method ``cls`` selects for one special name,
    probing and storing it on a miss; NULL only when the table cannot be
    allocated.

    The epoch is read before the probe, so a namespace write during it
    retires the stored record."""
    table = global_load_ptr("py_attr_special_method_table")
    if ptr_is_null(table) == 0:
        entry = _special_method_entry(table, cls, which)
        if ptr_eq(load_ptr(entry, 0), cls) != 0 and load_i64(entry, 24) == which:
            if load_i32(entry, 8) == _class_attr_cache_epoch():
                return entry
    epoch: int = _class_attr_cache_epoch()
    record = stack_alloc(2 * C_POINTER_SIZE)
    selection: int = _SELECTS_OTHER
    function = null()
    plain: int = 0
    if which >= _SPECIAL_NUMBERS and _class_has_plain_bases(cls) != 0:
        plain = 1
    pcc_py_gc_minor_graph_lock()
    slot = _special_lookup_locked(cls, _special_method_name(which), record)
    kind: int = load_i64(record, 0)
    counts: int = 0
    if which == _SPECIAL_TRUTH and kind == 0:
        counts = 1
        slot = _special_lookup_locked(cls, cstr("__len__"), record)
        kind = load_i64(record, 0)
    if which == _SPECIAL_HASHING and kind == 0:
        _special_lookup_locked(cls, cstr("__eq__"), record)
        if load_i64(record, 0) != 0:
            # An __eq__ without a __hash__, which only an assignment to the
            # class makes: no method, and not the place of the object either.
            kind = 1
            slot = null()
    builtin: int = 0
    if (which == _SPECIAL_TRUTH or which == _SPECIAL_LEN or which == _SPECIAL_HASHING
            or (which >= _SPECIAL_NUMBERS and plain == 0)):
        name = _special_method_name(which) if counts == 0 else cstr("__len__")
        builtin = _builtin_part_answers_locked(cls, name, slot)
    if kind == 0:
        selection = _SELECTS_NOTHING
    elif (kind == 1 or kind == 2) and ptr_is_null(slot) == 0:
        candidate = load_ptr(slot, 0)
        if ptr_is_null(candidate) == 0 and is_tagged_int(candidate) == 0:
            if _ptr_can_have_header(candidate):
                if load_i32(candidate, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
                    if _function_binds_instance(candidate) != 0:
                        selection = _SELECTS_FUNCTION
                        function = candidate
                elif which == _SPECIAL_TRUTH and counts == 0 and ptr_eq(candidate, global_load_ptr("py_None")) != 0:
                    selection = _SELECTS_NONE
    pcc_py_gc_minor_graph_unlock()
    if builtin != 0:
        # The callers of a name can still ask for the function itself.
        if which < _SPECIAL_NUMBERS:
            selection = _SELECTS_OTHER
        plain = _BUILTIN_PART
    elif which == _SPECIAL_TRUTH:
        shows: int = _class_shows_its_truth(cls) if counts != 0 else 0
        if counts == 0:
            plain = 1
        elif shows == 1 or (shows == 2 and selection == _SELECTS_FUNCTION):
            plain = 2
    elif which == _SPECIAL_HASHING:
        if kind == 0:
            shown: int = _class_shows_its_truth(cls)
            plain = _BUILTIN_PART if shown == 2 else shown
    if ptr_is_null(table) != 0:
        table = malloc(_SPECIAL_METHOD_ENTRIES * _SPECIAL_METHOD_ENTRY_SIZE)
        if ptr_is_null(table) != 0:
            return null()
        memset(table, 0, _SPECIAL_METHOD_ENTRIES * _SPECIAL_METHOD_ENTRY_SIZE)
        global_store_ptr("py_attr_special_method_table", table)
    entry = _special_method_entry(table, cls, which)
    store_ptr(entry, 0, null())
    store_i32(entry, 8, epoch)
    store_i32(entry, 12, selection)
    store_ptr(entry, 16, function)
    store_i64(entry, 24, which)
    store_i64(entry, 32, plain)
    store_ptr(entry, 0, cls)
    return entry


@c_abi_export("pcc_class_lacks_special")
def _class_lacks_special(cls, which: int) -> int:
    """1 when no class in the MRO of ``cls`` has the special method; 0 when
    one does or the record cannot be kept."""
    entry = _class_special_selection(cls, which)
    if ptr_is_null(entry) != 0:
        return 0
    return 1 if load_i32(entry, 12) == _SELECTS_NOTHING else 0


def _instance_class_lacks_eq(inst) -> int:
    """1 when a native instance's class selects no ``__eq__``."""
    cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return 0
    entry = _class_special_selection(cls, _SPECIAL_EQ)
    if ptr_is_null(entry) != 0:
        return 0
    if load_i32(entry, 12) == _SELECTS_NOTHING:
        return 1
    return 0


@c_abi_export("py_instances_lack_eq")
def py_instances_lack_eq(a, b) -> int:
    """1 when ``a`` and ``b`` are native instances whose classes both select
    no ``__eq__``.

    The binary protocol then finds no method on either side (handled 0), and
    the comparison falls to its caller's rule, as object.__eq__ returning
    NotImplemented both ways leaves CPython's ``==`` to identity. Callers
    skip the protocol's frames, leases and lookups for that answer."""
    if not _special_native_instance(a) or not _special_native_instance(b):
        return 0
    if _instance_class_lacks_eq(a) == 0:
        return 0
    return _instance_class_lacks_eq(b)


def _comparison_class(o):
    """The class whose methods written in Python compare ``o``, borrowed: that
    of an instance, or the metaclass of a class. NULL for any other object."""
    if _special_native_instance(o):
        return pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if _ptr_is_class(o):
        return load_ptr(o, PYCLASSOBJECT_METACLASS_OFFSET)
    return null()


@c_abi_export("pcc_object_ne_comes_first")
def _object_ne_comes_first(a, b) -> int:
    """1 when ``a != b`` asks ``object.__ne__`` of ``a`` before the method of
    ``b``: the class of ``a`` selects no ``__ne__``, that of ``b`` does and
    does not derive from the other. -1 with an exception."""
    left = _comparison_class(a)
    right = _comparison_class(b)
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0 or ptr_eq(left, right) != 0:
        return 0
    entry = _class_special_selection(left, _comparison_special(3))
    if ptr_is_null(entry) != 0 or load_i32(entry, 12) != _SELECTS_NOTHING:
        return 0
    entry = _class_special_selection(right, _comparison_special(3))
    if ptr_is_null(entry) != 0 or load_i32(entry, 12) == _SELECTS_NOTHING:
        return 0
    derived: int = py_obj_issubclass(right, left)
    if derived < 0 or py_err_occurred() != 0:
        return -1
    return 1 if derived == 0 else 0


def _eq_vector_call(function, self_obj, other, handled):
    # One positional argument, read from a slot the vector frame copies.
    other_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(other_slot, 0, other)
    sources = stack_alloc(C_POINTER_SIZE)
    store_ptr(sources, 0, other_slot)
    return py_func_try_vector_call_method_roots(function, self_obj, sources, 1, handled)


@c_abi_export("py_instances_eq_function")
def py_instances_eq_function(a, b) -> int:
    """``a == b`` for two native instances of one class whose ``__eq__`` is a
    plain function with a vector entry (Language Reference 3.3.1, rich
    comparison): ``a.__eq__(b)``, then on NotImplemented the reflected
    ``b.__eq__(a)``; with one class neither operand has priority. Returns the
    result's truth (1 or 0, 0 with an exception set on failure), -2 when
    both calls returned NotImplemented (identity decides), or -3, with
    nothing called, when the named binary protocol must decide.

    As the protocol does, the method is selected once and held across both
    calls, and the callee runs with no pending exception."""
    if py_err_occurred() != 0:
        return -3
    if not _special_native_instance(a) or not _special_native_instance(b):
        return -3
    cls = pcc_gc_load_ptr(a, ptr_add(a, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return -3
    if ptr_eq(cls, pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))) == 0:
        return -3
    entry = _class_special_selection(cls, _SPECIAL_EQ)
    if ptr_is_null(entry) != 0:
        return -3
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return -3
    function = _attr_res_hold(entry)
    if ptr_is_null(function) != 0:
        return -3
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    result = _eq_vector_call(function, a, b, handled)
    if load_i64(handled, 0) == 0:
        py_decref(function)
        return -3
    if ptr_is_null(result) == 0:
        if ptr_eq(result, global_load_ptr("py_NotImplemented")) != 0:
            py_decref(result)
            result = _eq_vector_call(function, b, a, handled)
            if ptr_is_null(result) == 0:
                if ptr_eq(result, global_load_ptr("py_NotImplemented")) != 0:
                    py_decref(result)
                    py_decref(function)
                    return -2
    py_decref(function)
    if ptr_is_null(result) != 0:
        return 0
    truth: int = py_obj_truthy(result)
    py_decref(result)
    if py_err_occurred() != 0:
        return 0
    if truth != 0:
        return 1
    return 0


def _comparison_special(op: int) -> int:
    if op == 2:
        return _SPECIAL_EQ
    return _SPECIAL_COMPARE + op


def _compare_reflected_call(method, self_obj, other):
    called = stack_alloc(8)
    store_i64(called, 0, 0)
    result = _eq_vector_call(method, self_obj, other, called)
    if load_i64(called, 0) != 0:
        return result
    # No vector entry or another signature: the ordinary call binds it.
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        return _class_require_result(
            null(), cstr("py_tuple_new"), cstr("comparison argument tuple allocation failed"),
        )
    py_tuple_set_item(args, 0, other)
    result = py_obj_call_method(method, self_obj, args)
    py_decref(args)
    return result


@c_abi_export("py_instances_compare_function")
def py_instances_compare_function(a, b, op: int, handled):
    """``a <op> b`` (op 0..5 being < <= == != > >=) for two native instances
    of one class whose method for it is a plain function with a vector entry
    (Language Reference 3.3.1, rich comparison): ``a.method(b)``, then on
    NotImplemented the reflected method of ``b``; with one class neither
    operand has priority. Returns the method's own result with ``handled``
    1, or NULL with an exception. NULL without one means that no method
    decided: ``handled`` is 2 when both returned NotImplemented and 3 when
    the class selects no reflected method, which leaves the comparison to a
    builtin base; it is 0, with nothing called, when the named binary
    protocol must decide.

    As the protocol does, both methods are selected once, before the first
    call, and the callee runs with no pending exception."""
    store_i64(handled, 0, 0)
    if py_err_occurred() != 0:
        return null()
    if not _special_native_instance(a) or not _special_native_instance(b):
        return null()
    cls = pcc_gc_load_ptr(a, ptr_add(a, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    if ptr_eq(cls, pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))) == 0:
        return null()
    entry = _class_special_selection(cls, _comparison_special(op))
    if ptr_is_null(entry) != 0:
        return null()
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return null()
    function = load_ptr(entry, 16)
    # < and > reflect each other, as <= and >= do; == and != themselves.
    reflected_op: int = op
    if op < 2:
        reflected_op = op + 4
    elif op > 3:
        reflected_op = op - 4
    entry = _class_special_selection(cls, _comparison_special(reflected_op))
    if ptr_is_null(entry) != 0:
        return null()
    if load_i32(entry, 12) == _SELECTS_OTHER:
        return null()
    reflected = load_ptr(entry, 16)
    py_incref(function)
    if ptr_is_null(reflected) == 0:
        py_incref(reflected)
    result = _eq_vector_call(function, a, b, handled)
    if ptr_is_null(result) == 0:
        if ptr_eq(result, global_load_ptr("py_NotImplemented")) != 0:
            py_decref(result)
            result = null()
            store_i64(handled, 0, 3)
            if ptr_is_null(reflected) == 0:
                store_i64(handled, 0, 1)
                result = _compare_reflected_call(reflected, b, a)
                if ptr_is_null(result) == 0:
                    if ptr_eq(result, global_load_ptr("py_NotImplemented")) != 0:
                        py_decref(result)
                        result = null()
                        store_i64(handled, 0, 2)
    if ptr_is_null(reflected) == 0:
        py_decref(reflected)
    py_decref(function)
    return result


def _call_selected_function(entry, o, values, count: int, handled):
    """``function(o, *values)`` for the function that ``entry`` selects: by
    its vector entry, or by a tuple where its signature needs one, as
    ``*args`` does. Neither makes a method object for ``o``."""
    function = _attr_res_hold(entry)
    if ptr_is_null(function) != 0:
        return null()
    sources = stack_alloc(3 * C_POINTER_SIZE)
    index: int = 0
    while index < count:
        store_ptr(sources, index * C_POINTER_SIZE, ptr_add(values, index * C_POINTER_SIZE))
        index = index + 1
    result = py_func_try_vector_call_method_roots(function, o, sources, count, handled)
    if load_i64(handled, 0) == 0:
        store_i64(handled, 0, 1)
        args = py_tuple_new(count + 1)
        if ptr_is_null(args) == 0:
            py_tuple_set_item(args, 0, o)
            index = 0
            while index < count:
                py_tuple_set_item(args, index + 1, load_ptr(values, index * C_POINTER_SIZE))
                index = index + 1
            result = py_func_call(function, args)
            if ptr_is_null(result) != 0:
                # Before a release below can run a finalizer.
                py_runtime_error_if_unset(cstr("py_func_call"), cstr("a special method returned NULL without setting an exception"))
            py_decref(args)
    py_decref(function)
    return result


@c_abi_export("py_instance_special_function")
def py_instance_special_function(o, which: int, handled):
    """``type(o).__len__(o)`` (``which`` 3), ``__next__`` (10) or
    ``__enter__`` (11) for a native instance whose class's method is a plain
    function: the method's own result, unchecked, or NULL with an exception.
    Stores 1 in ``handled`` for those answers; 0, with nothing called, when
    the named protocol must decide."""
    store_i64(handled, 0, 0)
    if py_err_occurred() != 0:
        return null()
    if not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, which)
    if ptr_is_null(entry) != 0:
        return null()
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return null()
    return _call_selected_function(entry, o, null(), 0, handled)


@c_abi_export("py_instance_len_part")
def py_instance_len_part(o):
    """The str, list, dict, ... (borrowed) with the length of ``o``, when its
    class leaves ``__len__`` to that builtin base. NULL when the named
    protocol must decide. An immediate view, as py_tuple_payload."""
    if py_err_occurred() != 0 or not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, _SPECIAL_LEN)
    if ptr_is_null(entry) != 0 or load_i64(entry, 32) != _BUILTIN_PART:
        return null()
    return _instance_builtin_part(o, cls)


@c_abi_export("py_instance_truth_function")
def py_instance_truth_function(o, answer):
    """The method that decides ``bool(o)`` for a native instance, called: its
    own result, or NULL with an exception. ``answer`` is 1 for ``__bool__``
    and 2 for ``__len__`` of a class without ``__bool__``. With nothing
    called it is 3 for a class with neither, whose objects are true, 3 or 5
    for a true or false value of the builtin base that decides, 4 when
    ``__bool__`` is None, and 0 when the named protocol must decide."""
    store_i64(answer, 0, 0)
    if py_err_occurred() != 0 or not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, _SPECIAL_TRUTH)
    if ptr_is_null(entry) != 0:
        return null()
    decides: int = load_i64(entry, 32)
    selection: int = load_i32(entry, 12)
    if decides == _BUILTIN_PART:
        part = _instance_builtin_part(o, cls)
        if ptr_is_null(part) == 0:
            store_i64(answer, 0, 3 if py_obj_truthy(part) != 0 else 5)
        return null()
    if decides == 0 or selection == _SELECTS_OTHER:
        return null()
    if selection != _SELECTS_FUNCTION:
        store_i64(answer, 0, 3 if selection == _SELECTS_NOTHING else 4)
        return null()
    result = _call_selected_function(entry, o, null(), 0, answer)
    if load_i64(answer, 0) != 0:
        store_i64(answer, 0, decides)
    return result


@c_abi_export("py_instance_hash_function")
def py_instance_hash_function(o, answer, value):
    """The ``__hash__`` that decides ``hash(o)`` for a native instance,
    called: its own result, or NULL with an exception, and 1 in ``answer``.
    With nothing called ``answer`` is 3 when ``value`` has the hash, of the
    object's place or of the value of its builtin base, and 0 when the named
    protocol must decide."""
    store_i64(answer, 0, 0)
    if py_err_occurred() != 0 or not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, _SPECIAL_HASHING)
    if ptr_is_null(entry) != 0:
        return null()
    selection: int = load_i32(entry, 12)
    if selection == _SELECTS_FUNCTION:
        return _call_selected_function(entry, o, null(), 0, answer)
    if load_i64(entry, 32) == 1:
        store_i64(value, 0, py_obj_identity_hash(o))
        store_i64(answer, 0, 3)
        return null()
    part = _instance_hashed_part(o, cls, entry)
    if ptr_is_null(part) == 0:
        store_i64(value, 0, py_obj_hash(part))
        store_i64(answer, 0, 3)
    return null()


def _instance_hashed_part(o, cls, entry):
    """The value of the builtin base (borrowed) that has the hash of ``o``;
    NULL where there is none. A list or dict has no hash, and the error
    names the subclass."""
    if load_i64(entry, 32) != _BUILTIN_PART:
        return null()
    part = _instance_builtin_part(o, cls)
    if ptr_is_null(part) != 0 or is_tagged_int(part) != 0:
        return part
    tag: int = load_i32(part, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if (tag == PY_TYPE_STR or tag == PY_TYPE_TUPLE or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT
            or tag == PY_TYPE_COMPLEX
            or tag == PY_TYPE_BYTES):
        return part
    return null()


@c_abi_export("py_instance_plain_hash")
def py_instance_plain_hash(o, value) -> int:
    """1 with ``hash(o)`` in ``value`` when no code of the program computes
    it, else 0 with nothing done."""
    if not _special_native_instance(o):
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return 0
    entry = _class_special_selection(cls, _SPECIAL_HASHING)
    if ptr_is_null(entry) != 0 or load_i32(entry, 12) == _SELECTS_FUNCTION:
        return 0
    if load_i64(entry, 32) == 1:
        store_i64(value, 0, py_obj_identity_hash(o))
        return 1
    part = _instance_hashed_part(o, cls, entry)
    return 0 if ptr_is_null(part) != 0 else py_obj_plain_hash(part, value)


def _protocol_vector_call(function, receiver, arg0, arg1, nargs: int, handled):
    # The callee can drop every other reference to its operands, so the call
    # holds them (pcc/proof/operand_owner.py, held_operand).
    values = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(values, 0, arg0)
    store_ptr(values, C_POINTER_SIZE, arg1)
    sources = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(sources, 0, values)
    store_ptr(sources, C_POINTER_SIZE, ptr_add(values, C_POINTER_SIZE))
    py_incref(receiver)
    py_incref(arg0)
    py_incref(arg1)
    result = py_func_try_vector_call_method_roots(function, receiver, sources, nargs, handled)
    py_decref(arg1)
    py_decref(arg0)
    py_decref(receiver)
    return result


@c_abi_export("py_instance_protocol_call")
def py_instance_protocol_call(o, name, arg0, arg1, nargs: int, handled, parts: int):
    """``type(o).name(o, arg0, arg1)``, of which the first ``nargs`` arguments
    count, for a native instance whose class's method is a plain function with
    a vector entry or a plain async binder: its result, or NULL with an exception, and 1
    in ``handled``. 2 says that the class selects no such method; 0, with
    nothing called, that the named protocol must decide.

    With ``parts``, 3 says that the class leaves the method to its builtin
    base. Nothing is called, and the result is the str, list, dict, ...
    (borrowed) that the instance keeps, on which that method acts.

    ``name`` is a constant string: its address keys the record."""
    store_i64(handled, 0, 0)
    if py_err_occurred() != 0:
        return null()
    if not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, ptr_to_int(name))
    if ptr_is_null(entry) != 0:
        return null()
    selection: int = load_i32(entry, 12)
    if selection == _SELECTS_NOTHING and load_i64(entry, 32) != 0:
        # A builtin base can have a member that no namespace shows.
        store_i64(handled, 0, 2)
        return null()
    if parts != 0 and load_i64(entry, 32) == _BUILTIN_PART:
        part = _instance_builtin_part(o, cls)
        if ptr_is_null(part) == 0:
            store_i64(handled, 0, 3)
            return part
    if selection != _SELECTS_FUNCTION:
        return null()
    function = _attr_res_hold(entry)
    if ptr_is_null(function) != 0:
        return null()
    result = _protocol_vector_call(function, o, arg0, arg1, nargs, handled)
    if (nargs == 0 and load_i64(handled, 0) == 0
            and (load_i32(function, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_FUNC_ASYNC) != 0
            and pcc_gc_counts_alone() != 0 and py_err_occurred() == 0
            and py_obj_call_context_is_deferred() == 0):
        # The vector binder declined without calling. Keep the selected
        # function and own the receiver through the coroutine's tuple call.
        store_i64(handled, 0, 1)
        py_incref(o)
        result = py_obj_call_method(function, o, null())
        py_decref(o)
    py_decref(function)
    return result


@c_abi_export("py_inherited_operand")
def py_inherited_operand(value, name, may_lack: int):
    """The builtin value (borrowed) on which the method ``name`` of ``value``
    acts: the one that an instance keeps, when its class leaves the method to
    the builtin base or, with ``may_lack``, when no class has such a method.
    Another object is its own value. NULL when a class of the program decides,
    and for an instance without a builtin value.

    ``name`` is a constant string, as in py_instance_protocol_call."""
    if not _special_native_instance(value):
        return value
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0 or ptr_is_null(_instance_builtin_payload_slot(value, cls)) != 0:
        return null()
    entry = _class_special_selection(cls, ptr_to_int(name))
    if ptr_is_null(entry) != 0:
        return null()
    if load_i64(entry, 32) != _BUILTIN_PART and (may_lack == 0 or load_i32(entry, 12) != _SELECTS_NOTHING):
        return null()
    return _instance_builtin_part(value, cls)


@c_abi_export("py_inherited_operands")
def py_inherited_operands(a, b, name, rname, may_lack: int, parts) -> int:
    """1 with the builtin values (borrowed) of two operands in ``parts`` when
    no class of the program takes part in ``a name b``: neither the one of
    ``a`` by ``name`` nor the one of ``b`` by the reflected ``rname``, which
    with ``may_lack`` it need not have. 0 when the protocol must decide."""
    if py_err_occurred() != 0:
        return 0
    left = py_inherited_operand(a, name, 0)
    if ptr_is_null(left) != 0:
        return 0
    right = py_inherited_operand(b, rname, may_lack)
    if ptr_is_null(right) != 0:
        return 0
    store_ptr(parts, 0, left)
    store_ptr(parts, C_POINTER_SIZE, right)
    return 1


@c_abi_export("py_instance_kept_value")
def py_instance_kept_value(value):
    """The int, str, list, ... (borrowed) that an instance of a builtin's
    subclass keeps, whatever its class defines, or an object that is no
    instance itself; NULL for any other instance."""
    if not _special_native_instance(value):
        return value
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    return null() if ptr_is_null(cls) != 0 else _instance_builtin_part(value, cls)


_OPERAND_OTHER = 0
_OPERAND_NUMBER = 1
_OPERAND_INSTANCE = 2


def _binary_operand_kind(value) -> int:
    if ptr_is_null(value) != 0:
        return _OPERAND_OTHER
    if is_tagged_int(value) != 0:
        return _OPERAND_NUMBER
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_COMPLEX or tag == PY_TYPE_BOOL:
        return _OPERAND_NUMBER
    if _special_native_instance(value):
        return _OPERAND_INSTANCE
    return _OPERAND_OTHER


def _binary_operand_method(value, name, state):
    """A new reference to the method the class of the instance ``value``
    selects. ``state`` is 1 when it is a plain function, 2 when there is none
    and 0 when only the named protocol calls it or knows the class's bases."""
    store_i64(state, 0, 0)
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, ptr_to_int(name))
    if ptr_is_null(entry) != 0 or load_i64(entry, 32) != 1:
        return null()
    selection: int = load_i32(entry, 12)
    if selection == _SELECTS_NOTHING:
        store_i64(state, 0, 2)
        return null()
    if selection != _SELECTS_FUNCTION:
        return null()
    function = _attr_res_hold(entry)
    if ptr_is_null(function) == 0:
        store_i64(state, 0, 1)
    return function


def _instance_class_derives(a, b) -> int:
    """Whether the class of ``a`` is the class of ``b`` or derives from it."""
    cls = pcc_gc_load_ptr(a, ptr_add(a, PYINSTANCEOBJECT_CLS_OFFSET))
    base = pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET))
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), base) != 0:
            return 1
        index = index + 1
    return 0


def _binary_function_calls(first, second, a, b, handled):
    # Either method may be NULL. The caller owns all four objects.
    result = null()
    if ptr_is_null(first) == 0:
        result = _eq_vector_call(first, a, b, handled)
        if load_i64(handled, 0) == 0 or ptr_is_null(result) != 0:
            return result
        if ptr_eq(result, global_load_ptr("py_NotImplemented")) == 0:
            return result
        py_decref(result)
    if ptr_is_null(second) == 0:
        store_i64(handled, 0, 1)
        result = _compare_reflected_call(second, b, a)
        if ptr_is_null(result) != 0:
            return result
        if ptr_eq(result, global_load_ptr("py_NotImplemented")) == 0:
            return result
        py_decref(result)
    store_i64(handled, 0, 2)
    return null()


@c_abi_export("py_instances_binary_function")
def py_instances_binary_function(a, b, name, rname, handled):
    """``a <op> b`` where at least one operand is a native instance, the other
    one too or a number, and the methods are plain functions with a vector
    entry (Language Reference 3.3.8, emulating numeric types):
    ``type(a).name(a, b)``, then on NotImplemented ``type(b).rname(b, a)``
    unless both have one class. A number's own method declines an instance
    without a builtin base. The result, or NULL with an exception, and 1 in
    ``handled``; 2 when no method decided; 0, with nothing called, when the
    named protocol must decide, as it does for the priority of a derived
    class. Both methods are selected before the first call."""
    store_i64(handled, 0, 0)
    if py_err_occurred() != 0:
        return null()
    left: int = _binary_operand_kind(a)
    right: int = _binary_operand_kind(b)
    if left == _OPERAND_OTHER or right == _OPERAND_OTHER or left + right == 2 * _OPERAND_NUMBER:
        return null()
    one_class: int = 0
    if left == right:
        one_class = ptr_eq(pcc_gc_load_ptr(a, ptr_add(a, PYINSTANCEOBJECT_CLS_OFFSET)),
                           pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET)))
        if one_class == 0 and _instance_class_derives(b, a) != 0:
            return null()
    state = stack_alloc(8)
    first = null()
    second = null()
    if left == _OPERAND_INSTANCE:
        first = _binary_operand_method(a, name, state)
        if load_i64(state, 0) == 0:
            return null()
    if right == _OPERAND_INSTANCE and one_class == 0:
        second = _binary_operand_method(b, rname, state)
        if load_i64(state, 0) == 0:
            if ptr_is_null(first) == 0:
                py_decref(first)
            return null()
    # The methods can drop every other reference to their operands.
    py_incref(a)
    py_incref(b)
    result = _binary_function_calls(first, second, a, b, handled)
    py_decref(b)
    py_decref(a)
    if ptr_is_null(second) == 0:
        py_decref(second)
    if ptr_is_null(first) == 0:
        py_decref(first)
    return result


@c_abi_export("py_instance_is_plain_context")
def py_instance_is_plain_context(o) -> int:
    """1 when ``o`` is a native instance whose class selects plain functions
    for ``__exit__`` and ``__enter__``: no lookup of either can fail or run
    code. 0 when the general lookups must decide."""
    if not _special_native_instance(o):
        return 0
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return 0
    entry = _class_special_selection(cls, _SPECIAL_EXIT)
    if ptr_is_null(entry) != 0:
        return 0
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return 0
    entry = _class_special_selection(cls, _SPECIAL_ENTER)
    if ptr_is_null(entry) != 0:
        return 0
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return 0
    return 1


@c_abi_export("py_instance_exit_function")
def py_instance_exit_function(o, exc_type, exc, traceback, handled):
    """``type(o).__exit__(o, exc_type, exc, traceback)`` under the contract
    of py_instance_special_function."""
    store_i64(handled, 0, 0)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(exc_type) != 0 or ptr_is_null(exc) != 0 or ptr_is_null(traceback) != 0:
        return null()  # the general call replaces a missing value by None
    if not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, _SPECIAL_EXIT)
    if ptr_is_null(entry) != 0:
        return null()
    if load_i32(entry, 12) != _SELECTS_FUNCTION:
        return null()
    values = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(values, 0, exc_type)
    store_ptr(values, C_POINTER_SIZE, exc)
    store_ptr(values, 2 * C_POINTER_SIZE, traceback)
    return _call_selected_function(entry, o, values, 3, handled)


@c_abi_export("py_instance_text_function")
def py_instance_text_function(o, which: int, handled):
    """``str(o)`` (``which`` 1) or ``repr(o)`` (2) for a native instance
    whose class's ``__str__``/``__repr__`` is a plain function with a vector
    entry: the method's result, which must be a str (a TypeError otherwise,
    as the named protocol raises), or NULL with an exception. A class that
    selects no such method answers NULL with no exception, as the protocol's
    absence does (its selection is this one: the instance's class, then
    _special_lookup_locked). Stores 1 in ``handled`` for those answers; 0,
    with nothing called, when the named protocol must decide."""
    store_i64(handled, 0, 0)
    if py_err_occurred() != 0:
        return null()
    if not _special_native_instance(o):
        return null()
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    entry = _class_special_selection(cls, which)
    if ptr_is_null(entry) != 0:
        return null()
    selection: int = load_i32(entry, 12)
    if selection == _SELECTS_NOTHING:
        store_i64(handled, 0, 1)
        return null()
    if selection != _SELECTS_FUNCTION:
        return null()
    result = _call_selected_function(entry, o, null(), 0, handled)
    if load_i64(handled, 0) == 0 or ptr_is_null(result) != 0:
        return null()
    if ptr_is_null(py_str_payload(result)) != 0:
        py_raise_not_a_str(o, _special_method_name(which), result)
        py_decref(result)
        return null()
    return result


# Owning namespace writer. No graph lock spans a
# semantic function call or local integer assignment in this module.
_CLASS_WRITE_CLASS = 1
_CLASS_WRITE_VALUE = 2
_CLASS_WRITE_DICT = 3
_CLASS_WRITE_KEY = 4
_CLASS_WRITE_CREATED = 5
_CLASS_WRITE_SLOT_COUNT = 14
_CLASS_WRITE_CONTEXT_OWNER_SLOT = 0
_CLASS_WRITE_CONTEXT_NAME = 1
_CLASS_WRITE_CONTEXT_COUNT = 2


def _class_write_acquire_namespace(slots: c_ptr, tokens: c_ptr, create: int) -> int:
    output = ptr_add(slots, _CLASS_WRITE_DICT * C_POINTER_SIZE)
    class_slot = ptr_add(slots, _CLASS_WRITE_CLASS * C_POINTER_SIZE)
    plan = stack_alloc(128)
    prepared = stack_alloc(C_POINTER_SIZE)
    status: int = pcc_class_namespace_acquire_slots(class_slot, output, plan, prepared)
    if load_i64(prepared, 0) != 0:
        pcc_gc_store_root_plan_finish(plan)
    if status != 0:
        return status
    if create == 0:
        return 0
    created_slot = ptr_add(slots, _CLASS_WRITE_CREATED * C_POINTER_SIZE)
    store_ptr(created_slot, 0, py_dict_new())
    if _special_adopt(slots, tokens, _CLASS_WRITE_CREATED) != 0:
        return -1
    if ptr_is_null(load_ptr(created_slot, 0)) != 0:
        return _special_error(cstr("class namespace allocation failed"))
    # Marked before pcc_class_namespace_install_slots can publish it.
    py_dict_mark_class_namespace(load_ptr(created_slot, 0))
    write_plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(write_plan, load_ptr(class_slot, 0), pcc_gc_backend())
    status = pcc_class_namespace_install_slots(class_slot, created_slot, output, write_plan, plan, prepared)
    pcc_gc_store_ptr_plan_finish(write_plan)
    if load_i64(prepared, 0) != 0:
        pcc_gc_store_root_plan_finish(plan)
    _special_drop(slots, tokens, _CLASS_WRITE_CREATED)
    return status


def _class_write_namespace_body(slots: c_ptr, tokens: c_ptr, name: c_ptr, value_slot: c_ptr, remove: int) -> int:
    class_slot = ptr_add(slots, _CLASS_WRITE_CLASS * C_POINTER_SIZE)
    if remove == 0:
        if _special_copy(slots, tokens, _CLASS_WRITE_VALUE, value_slot, 0) != 0:
            return -1
    key_slot = ptr_add(slots, _CLASS_WRITE_KEY * C_POINTER_SIZE)
    store_ptr(key_slot, 0, py_str_new(name, strlen(name)))
    if _special_adopt(slots, tokens, _CLASS_WRITE_KEY) != 0:
        return -1
    if ptr_is_null(load_ptr(key_slot, 0)) != 0:
        return _special_error(cstr("class namespace key allocation failed"))
    return _class_write_namespace_commit(slots, tokens, name, remove)


def _class_write_namespace_commit(slots: c_ptr, tokens: c_ptr, name: c_ptr, remove: int) -> int:
    class_slot = ptr_add(slots, _CLASS_WRITE_CLASS * C_POINTER_SIZE)
    key_slot = ptr_add(slots, _CLASS_WRITE_KEY * C_POINTER_SIZE)
    # Discovery is conservative: a failed installation may leave this hint
    # positive, but no successful __del__ installation may leave it zero.
    if ptr_is_null(name) == 0 and _strs_eq(name, cstr("__del__")) != 0 and remove == 0:
        _note_class_defines_del()
    context = stack_alloc(_CLASS_WRITE_CONTEXT_COUNT * C_POINTER_SIZE)
    store_ptr(context, _CLASS_WRITE_CONTEXT_OWNER_SLOT * C_POINTER_SIZE, class_slot)
    store_ptr(context, _CLASS_WRITE_CONTEXT_NAME * C_POINTER_SIZE, name)
    describes: int = 0
    if remove == 0 and _descriptor_is_data(load_ptr(slots, _CLASS_WRITE_VALUE * C_POINTER_SIZE)):
        describes = 1
    while True:
        acquired: int = _class_write_acquire_namespace(slots, tokens, 0 if remove != 0 else 1)
        if acquired < 0:
            return _special_error(cstr("class namespace owner acquisition failed"))
        if acquired == 0:
            return 1
        if remove == 0:
            # The receiver is a class from here on.
            _note_class_store_hook(load_ptr(class_slot, 0), name, describes)
        if remove != 0:
            status: int = py_dict_namespace_del_slots(
                ptr_add(slots, _CLASS_WRITE_DICT * C_POINTER_SIZE), key_slot, context,
            )
        else:
            status = py_dict_namespace_set_slots(
                ptr_add(slots, _CLASS_WRITE_DICT * C_POINTER_SIZE), key_slot,
                ptr_add(slots, _CLASS_WRITE_VALUE * C_POINTER_SIZE), context,
            )
        if status != -2:
            return status
        # A validated receiver's namespace identity changed before commit.
        # Reacquire its current owner; neither a stale dictionary nor an
        # invalid receiver is silently treated as a successful mutation.
        _special_drop(slots, tokens, _CLASS_WRITE_DICT)


@c_abi_export("py_class_write_namespace_slots")
def py_class_write_namespace_slots(class_slot: c_ptr, name: c_ptr, value_slot: c_ptr, remove: int) -> int:
    """Internal owning-slot writer; 0 success, 1 absent delete, -1 error.

    Inputs are registered owning roots. name is an immutable C string whose
    caller-owned storage remains valid throughout the call. Raw callbacks are
    never supplied as values; their publication has a separate native ABI.
    """
    if ptr_is_null(class_slot) != 0 or ptr_is_null(name) != 0:
        return _special_error(cstr("class namespace write requires owner and name"))
    if remove == 0 and ptr_is_null(value_slot) != 0:
        return _special_error(cstr("class namespace write requires a value owner"))
    slots = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == _CLASS_WRITE_SLOT_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _CLASS_WRITE_CLASS, class_slot, 0)
        if status == 0:
            status = _class_write_namespace_body(slots, tokens, name, value_slot, remove)
    if status < 0:
        _special_error(cstr("class namespace write failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


@c_abi_export("py_class_write_namespace_key_slots")
def py_class_write_namespace_key_slots(class_slot: c_ptr, key_slot: c_ptr, value_slot: c_ptr) -> int:
    """Install an actual dictionary key while retaining each owning source.

    Class construction copies the dictionary, including arbitrary non-string
    keys and embedded NULs. Such keys have no native C-string method alias.
    """
    if ptr_is_null(class_slot) != 0 or ptr_is_null(key_slot) != 0 or ptr_is_null(value_slot) != 0:
        return _special_error(cstr("class namespace item requires owner, key and value slots"))
    slots = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == _CLASS_WRITE_SLOT_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _CLASS_WRITE_CLASS, class_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, _CLASS_WRITE_KEY, key_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, _CLASS_WRITE_VALUE, value_slot, 0)
        if status == 0:
            name = null()
            key = load_ptr(slots, _CLASS_WRITE_KEY * C_POINTER_SIZE)
            if _ptr_can_have_header(key) and load_i32(key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
                candidate = py_str_utf8(key)
                if strlen(candidate) == load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET):
                    name = candidate
            status = _class_write_namespace_commit(slots, tokens, name, 0)
            if status == 0 and ptr_is_null(name) == 0:
                _class_method_alias_sync(load_ptr(slots, _CLASS_WRITE_CLASS * C_POINTER_SIZE),
                    name, load_ptr(slots, _CLASS_WRITE_VALUE * C_POINTER_SIZE))
    if status < 0:
        _special_error(cstr("class namespace item write failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


# Read-only metadata selection shares the namespace writer's class/dict/key
# slots. The original class is separate from the current immutable MRO entry.
_CLASS_READ_CURRENT = 1
_CLASS_READ_ORIGINAL = 2
_CLASS_READ_DICT = 3
_CLASS_READ_KEY = 4
_CLASS_READ_ABSENT = 5
_CLASS_READ_RESULT = 12


def _class_read_namespace_body(slots: c_ptr, tokens: c_ptr, name: c_ptr, result_slot: c_ptr) -> int:
    original = load_ptr(slots, _CLASS_READ_ORIGINAL * C_POINTER_SIZE)
    if not _ptr_is_class(original):
        return _special_error(cstr("class namespace read requires a class"))
    store_ptr(slots, _CLASS_READ_KEY * C_POINTER_SIZE, py_str_new(name, strlen(name)))
    if _class_apply_adopt(slots, tokens, _CLASS_READ_KEY) != 0:
        return -1
    count: int = load_i32(load_ptr(slots, _CLASS_READ_ORIGINAL * C_POINTER_SIZE), PYCLASSOBJECT_N_MRO_OFFSET)
    index: int = 0
    while index < count:
        # The leased class owns immutable MRO storage. Acquire the current
        # class independently before selecting its owning dictionary slot.
        mro = load_ptr(load_ptr(slots, _CLASS_READ_ORIGINAL * C_POINTER_SIZE), PYCLASSOBJECT_MRO_OFFSET)
        if _special_copy(slots, tokens, _CLASS_READ_CURRENT, ptr_add(mro, index * C_POINTER_SIZE), 1) != 0:
            return -1
        acquired: int = _class_write_acquire_namespace(slots, tokens, 0)
        if acquired < 0:
            return -1
        if acquired != 0:
            if py_dict_get_default_slots(ptr_add(slots, _CLASS_READ_DICT * C_POINTER_SIZE),
                    ptr_add(slots, _CLASS_READ_KEY * C_POINTER_SIZE),
                    ptr_add(slots, _CLASS_READ_ABSENT * C_POINTER_SIZE),
                    ptr_add(slots, _CLASS_READ_RESULT * C_POINTER_SIZE)) != 0:
                return -1
            if ptr_is_null(load_ptr(slots, _CLASS_READ_RESULT * C_POINTER_SIZE)) == 0:
                if _special_adopt(slots, tokens, _CLASS_READ_RESULT) != 0:
                    return -1
                return _special_publish(slots, tokens, result_slot)
        _special_drop(slots, tokens, _CLASS_READ_DICT)
        _special_drop(slots, tokens, _CLASS_READ_CURRENT)
        index = index + 1
    return 0


@c_abi_export("py_class_read_namespace_slots")
def py_class_read_namespace_slots(class_slot: c_ptr, name: c_ptr, result_slot: c_ptr) -> int:
    """Own raw class metadata selected through the MRO, without descriptors.

    The caller owns class_slot and the empty registered result_slot. An absent
    entry returns success with NULL; a Python None value remains a real owner.
    This is an internal namespace API, not Python attribute lookup.
    """
    if ptr_is_null(class_slot) != 0 or ptr_is_null(name) != 0 or ptr_is_null(result_slot) != 0:
        return _special_error(cstr("class namespace read requires owner, name and result slots"))
    slots = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_CLASS_WRITE_SLOT_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == _CLASS_WRITE_SLOT_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _CLASS_READ_ORIGINAL, class_slot, 0)
        if status == 0:
            status = _class_read_namespace_body(slots, tokens, name, result_slot)
    if status < 0:
        _special_error(cstr("class namespace read failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


# The constructor reuses the fourteen-slot special-call frame. Slot zero and
# thirteen retain its existing exception protocol; names make semantic owners
# explicit while preserving the shared _special_publish result position.
_STR_NEW_CLASS = 1
_STR_NEW_ARGS = 2
_STR_NEW_KWARGS = 3
_STR_NEW_OBJECT = 4
_STR_NEW_ENCODING = 5
_STR_NEW_ERRORS = 6
_STR_NEW_TEXT = 7
_STR_NEW_KEY = 8
_STR_NEW_KEY_VALUE = 9
_STR_NEW_PAYLOAD_CLASS = 10
_STR_NEW_RESULT = 12
define_global_i32("pcc_str_new_borrowed_map", -3)
define_global_i32("pcc_str_new_result_map", 1)


def _str_new_exact_argument(slots, tokens, index: int) -> int:
    value = load_ptr(slots, index * C_POINTER_SIZE)
    if ptr_is_null(value) != 0:
        return 0
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        return 0
    # Codec helpers use the exact-string raw view ABI. Snapshot a subtype
    # under its backing-owner lease instead of passing the wrapper through.
    store_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE, py_str_exact_copy(value))
    if _special_adopt(slots, tokens, _STR_NEW_KEY_VALUE) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE)) != 0:
        return -1
    _special_drop(slots, tokens, index)
    status: int = _special_copy(slots, tokens, index, ptr_add(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE), 0)
    _special_drop(slots, tokens, _STR_NEW_KEY_VALUE)
    return status


def _str_new_body(slots, tokens) -> int:
    cls = load_ptr(slots, _STR_NEW_CLASS * C_POINTER_SIZE)
    if py_class_is_str_subclass(cls) == 0:
        py_raise_owned(py_exc_new(3, cstr("str.__new__ requires a str subtype")))
        return -1
    if _special_validate_arguments(slots) != 0:
        return -1
    nargs: int = 0
    args = load_ptr(slots, _STR_NEW_ARGS * C_POINTER_SIZE)
    if ptr_is_null(args) == 0:
        nargs = py_tuple_len(args)
    if nargs > 3:
        py_raise_owned(py_exc_new(3, cstr("str() takes at most 3 arguments")))
        return -1
    index: int = 0
    while index < nargs:
        if _special_tuple_item(slots, tokens, _STR_NEW_OBJECT + index, _STR_NEW_ARGS, index) != 0:
            return -1
        index = index + 1
    kwargs = load_ptr(slots, _STR_NEW_KWARGS * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        matched: int = 0
        index = 0
        while index < 3:
            name = cstr("object")
            if index == 1:
                name = cstr("encoding")
            elif index == 2:
                name = cstr("errors")
            store_ptr(slots, _STR_NEW_KEY * C_POINTER_SIZE, py_str_new(name, strlen(name)))
            if _special_adopt(slots, tokens, _STR_NEW_KEY) != 0:
                return -1
            store_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE, py_dict_get(kwargs, load_ptr(slots, _STR_NEW_KEY * C_POINTER_SIZE)))
            if _special_adopt(slots, tokens, _STR_NEW_KEY_VALUE) != 0:
                return -1
            if ptr_is_null(load_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE)) == 0:
                matched = matched + 1
                if index < nargs:
                    py_raise_owned(py_exc_new(3, cstr("str() argument supplied by name and position")))
                    return -1
                if _special_copy(slots, tokens, _STR_NEW_OBJECT + index, ptr_add(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE), 0) != 0:
                    return -1
            _special_drop(slots, tokens, _STR_NEW_KEY_VALUE)
            _special_drop(slots, tokens, _STR_NEW_KEY)
            index = index + 1
        if matched != py_dict_len(kwargs):
            py_raise_owned(py_exc_new(3, cstr("invalid keyword argument for str()")))
            return -1
    value = load_ptr(slots, _STR_NEW_OBJECT * C_POINTER_SIZE)
    encoding = load_ptr(slots, _STR_NEW_ENCODING * C_POINTER_SIZE)
    errors = load_ptr(slots, _STR_NEW_ERRORS * C_POINTER_SIZE)
    if ptr_is_null(encoding) == 0 or ptr_is_null(errors) == 0:
        if ptr_is_null(encoding) == 0:
            if ptr_is_null(py_str_payload(encoding)) != 0:
                py_raise_owned(py_exc_new(3, cstr("str() encoding must be str")))
                return -1
        if ptr_is_null(errors) == 0:
            if ptr_is_null(py_str_payload(errors)) != 0:
                py_raise_owned(py_exc_new(3, cstr("str() errors must be str")))
                return -1
        if _str_new_exact_argument(slots, tokens, _STR_NEW_ENCODING) != 0:
            return -1
        if _str_new_exact_argument(slots, tokens, _STR_NEW_ERRORS) != 0:
            return -1
        encoding = load_ptr(slots, _STR_NEW_ENCODING * C_POINTER_SIZE)
        errors = load_ptr(slots, _STR_NEW_ERRORS * C_POINTER_SIZE)
        if ptr_is_null(value) != 0:
            store_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE, py_str_new(cstr(""), 0))
        else:
            store_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE, py_bytes_decode_with_encoding(value, encoding, errors))
    elif ptr_is_null(value) != 0:
        store_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE, py_str_new(cstr(""), 0))
    else:
        store_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE, py_obj_str(value))
    if _special_adopt(slots, tokens, _STR_NEW_TEXT) != 0:
        return -1
    if py_err_occurred() != 0:
        return -1
    text = load_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE)
    payload = py_str_payload(text)
    if ptr_is_null(payload) != 0:
        py_raise_owned(py_exc_new(3, cstr("__str__ returned non-string")))
        return -1
    # A __str__ override can itself return a subclass. The immutable storage
    # owner must be an exact native string, not a hidden second user object.
    if ptr_eq(payload, text) == 0:
        store_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE, py_str_exact_copy(text))
        if _special_adopt(slots, tokens, _STR_NEW_KEY_VALUE) != 0:
            return -1
        _special_drop(slots, tokens, _STR_NEW_TEXT)
        if _special_copy(slots, tokens, _STR_NEW_TEXT, ptr_add(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE), 0) != 0:
            return -1
        _special_drop(slots, tokens, _STR_NEW_KEY_VALUE)
    if py_builtin_type_class_tag(cls) == PY_TYPE_STR:
        return _special_copy(slots, tokens, _STR_NEW_RESULT, ptr_add(slots, _STR_NEW_TEXT * C_POINTER_SIZE), 0)
    store_ptr(slots, _STR_NEW_RESULT * C_POINTER_SIZE, py_instance_new(cls))
    if _special_adopt(slots, tokens, _STR_NEW_RESULT) != 0:
        return -1
    result = load_ptr(slots, _STR_NEW_RESULT * C_POINTER_SIZE)
    if ptr_is_null(result) != 0:
        return _special_error(cstr("str subtype allocation failed"))
    store_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE,
              py_str_instance_value(load_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE)))
    if _special_adopt(slots, tokens, _STR_NEW_KEY_VALUE) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("str subtype allocation failed"))
    pcc_gc_store_field_ptr(result, _instance_builtin_payload_slot(result, cls),
                     load_ptr(slots, _STR_NEW_KEY_VALUE * C_POINTER_SIZE))
    return -1 if py_err_occurred() != 0 else 0


def _str_exact_copy_body(slots, tokens) -> int:
    value = load_ptr(slots, _STR_NEW_CLASS * C_POINTER_SIZE)
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        py_raise_owned(py_exc_new(3, cstr("string copy requires str")))
        return -1
    if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        source = ptr_add(slots, _STR_NEW_CLASS * C_POINTER_SIZE)
    else:
        if not _ptr_is_instance(value):
            py_raise_owned(py_exc_new(3, cstr("string copy requires str")))
            return -1
        if _special_copy(slots, tokens, _STR_NEW_PAYLOAD_CLASS,
                ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET), 1) != 0:
            return -1
        cls = load_ptr(slots, _STR_NEW_PAYLOAD_CLASS * C_POINTER_SIZE)
        if py_class_is_str_subclass(cls) == 0:
            py_raise_owned(py_exc_new(3, cstr("string copy requires str")))
            return -1
        source = _instance_builtin_payload_slot(value, cls)
    # The receiver is leased, so its payload slot remains addressable while
    # the child acquires its own counted address lease. This child lease, not
    # a receiver root, protects UTF-8 bytes across allocation and polls.
    if _special_copy(slots, tokens, _STR_NEW_TEXT, source, 0) != 0:
        return -1
    payload = load_ptr(slots, _STR_NEW_TEXT * C_POINTER_SIZE)
    if ptr_is_null(payload) != 0:
        return _special_error(cstr("str subtype has no initialized payload"))
    store_ptr(slots, _STR_NEW_RESULT * C_POINTER_SIZE,
              py_str_new(py_str_utf8(payload), py_str_byte_len(payload)))
    return _special_adopt(slots, tokens, _STR_NEW_RESULT)


def _str_rooted_entry(cls, args, kwargs, copy_only: int):
    borrowed = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, cls)
    store_ptr(borrowed, C_POINTER_SIZE, args)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_str_new_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_str_new_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _STR_NEW_CLASS, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, _STR_NEW_ARGS, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, _STR_NEW_KWARGS, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0:
            if copy_only != 0:
                status = _str_exact_copy_body(slots, tokens)
            else:
                status = _str_new_body(slots, tokens)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("str subtype construction failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("py_str_subclass_new")
def py_str_subclass_new(cls, args, kwargs):
    return _str_rooted_entry(cls, args, kwargs, 0)


@c_abi_export("py_str_exact_copy")
def py_str_exact_copy(value):
    return _str_rooted_entry(value, null(), null(), 1)


# Reflection uses the existing special-call root frame and result transfer.
# Slots 0 and 13 remain the entry/cleanup exception owners; 12 is the output.
_DIR_SOURCE = 1
_DIR_NAMESPACE = 2
_DIR_CALLABLE = 3
_DIR_NAMES = 4
_DIR_KEY = 5
_DIR_CLASS = 6
_DIR_BASE = 7
_DIR_ATTRIBUTES = 8
_DIR_KEYS = 9
_DIR_SLOTS = 10
_DIR_RESULT = 12
_DIR_FRAME_COUNT = 14


@c_abi_export("pcc_class_dir_adopt")
def _dir_adopt(slots, tokens, index: int) -> int:
    status: int = _special_adopt(slots, tokens, index)
    if status == 0 and py_err_occurred() != 0:
        return -1
    if status == 0 and ptr_is_null(load_ptr(slots, index * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("dir producer returned NULL without an exception"))
    return status


@c_abi_export("pcc_class_is_module_locked")
def _class_is_module_locked(cls) -> int:
    # A runtime module is identified by its canonical class, never by its
    # name, package, or attribute spelling. Module subclasses share this path.
    # Lock acquisition can park, so the caller loads both classes afterward
    # and through their authoritative roots.
    module_cls = int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))
    if ptr_is_null(module_cls) != 0:
        return 0
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        base = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(base, module_cls) != 0:
            return 1
        index = index + 1
    return 0


def _dir_is_module(receiver) -> int:
    if not _special_native_instance(receiver):
        return 0
    # The receiver is already leased.
    pcc_py_gc_minor_graph_lock()
    found: int = _class_is_module_locked(
        pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET)))
    pcc_py_gc_minor_graph_unlock()
    return found


define_global_i32("pcc_module_getattr_borrowed_map", -1)
define_global_i32("pcc_module_getattr_result_map", 1)


def _dir_module_names(slots, tokens) -> int:
    source = ptr_add(slots, _DIR_SOURCE * C_POINTER_SIZE)
    namespace = ptr_add(slots, _DIR_NAMESPACE * C_POINTER_SIZE)
    method = ptr_add(slots, _DIR_CALLABLE * C_POINTER_SIZE)
    names = ptr_add(slots, _DIR_NAMES * C_POINTER_SIZE)
    key = ptr_add(slots, _DIR_KEY * C_POINTER_SIZE)
    store_ptr(namespace, 0, py_obj_getattr(load_ptr(source, 0), cstr("__dict__")))
    if _dir_adopt(slots, tokens, _DIR_NAMESPACE) != 0:
        return -1
    dictionary = load_ptr(namespace, 0)
    if is_tagged_int(dictionary) != 0 or load_i32(dictionary, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
        py_raise_owned(py_exc_new(3, cstr("module.__dict__ is not a dictionary")))
        return -1
    store_ptr(key, 0, py_str_new(cstr("__dir__"), 7))
    if _dir_adopt(slots, tokens, _DIR_KEY) != 0:
        return -1
    store_ptr(method, 0, py_dict_get(load_ptr(namespace, 0), load_ptr(key, 0)))
    if _special_adopt(slots, tokens, _DIR_CALLABLE) != 0:
        return -1
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(load_ptr(method, 0)) == 0:
        # A present None is a non-callable error, not absence. The module
        # dictionary callback takes no implicit receiver, matching PEP 562.
        if py_obj_call_slots(method, null(), null(), names) != 0:
            return -1
    else:
        store_ptr(names, 0, py_dict_keys(load_ptr(namespace, 0)))
    return _dir_adopt(slots, tokens, _DIR_NAMES)


def _dir_add_name(slots, tokens, name, length: int) -> int:
    key = ptr_add(slots, _DIR_KEY * C_POINTER_SIZE)
    store_ptr(key, 0, py_str_new(name, length))
    if _dir_adopt(slots, tokens, _DIR_KEY) != 0:
        return -1
    py_dict_set(load_ptr(slots, _DIR_NAMESPACE * C_POINTER_SIZE), load_ptr(key, 0),
                global_load_ptr("py_None"))
    _special_drop(slots, tokens, _DIR_KEY)
    return -1 if py_err_occurred() != 0 else 0


def _dir_add_keys(slots, tokens, class_body: int) -> int:
    """Copy a key snapshot. Never bind a descriptor or hold an iterator over user code."""
    keys = ptr_add(slots, _DIR_KEYS * C_POINTER_SIZE)
    key = ptr_add(slots, _DIR_KEY * C_POINTER_SIZE)
    store_ptr(keys, 0, py_dict_keys(load_ptr(slots, _DIR_ATTRIBUTES * C_POINTER_SIZE)))
    if _dir_adopt(slots, tokens, _DIR_KEYS) != 0:
        return -1
    index: int = 0
    while index < py_list_len(load_ptr(keys, 0)):
        store_ptr(key, 0, py_list_get(load_ptr(keys, 0), index))
        if _dir_adopt(slots, tokens, _DIR_KEY) != 0:
            return -1
        # The compiler keeps the type's qualified name in its own dictionary.
        # CPython consumes that class-body entry into the type descriptor.
        # Its private entries (__pcc_dataclass_fields__) are not members either.
        if class_body == 0 or (_special_name_equal(load_ptr(key, 0), cstr("__qualname__"), 12) == 0
                               and _special_name_private(load_ptr(key, 0)) == 0):
            py_dict_set(load_ptr(slots, _DIR_NAMESPACE * C_POINTER_SIZE),
                        load_ptr(key, 0), global_load_ptr("py_None"))
        _special_drop(slots, tokens, _DIR_KEY)
        if py_err_occurred() != 0:
            return -1
        index = index + 1
    _special_drop(slots, tokens, _DIR_KEYS)
    return 0


def _dir_type_names(type_name):
    """CPython 3.15 vars(T) for a builtin type outside _builtin_type_names, by
    name, or NULL."""
    if _names_contain(cstr(' int '), type_name) != 0:
        return cstr(' __abs__ __add__ __and__ __bool__ __ceil__ __divmod__ __doc__ __eq__ __float__ __floor__ __floordiv__ __format__ __ge__ __getnewargs__ __gt__ __hash__ __index__ __int__ __invert__ __le__ __lshift__ __lt__ __mod__ __mul__ __ne__ __neg__ __new__ __or__ __pos__ __pow__ __radd__ __rand__ __rdivmod__ __repr__ __rfloordiv__ __rlshift__ __rmod__ __rmul__ __ror__ __round__ __rpow__ __rrshift__ __rshift__ __rsub__ __rtruediv__ __rxor__ __sizeof__ __sub__ __truediv__ __trunc__ __xor__ as_integer_ratio bit_count bit_length conjugate denominator from_bytes imag is_integer numerator real to_bytes ')
    if _names_contain(cstr(' float '), type_name) != 0:
        return cstr(' __abs__ __add__ __bool__ __ceil__ __divmod__ __doc__ __eq__ __float__ __floor__ __floordiv__ __format__ __ge__ __getformat__ __getnewargs__ __gt__ __hash__ __int__ __le__ __lt__ __mod__ __mul__ __ne__ __neg__ __new__ __pos__ __pow__ __radd__ __rdivmod__ __repr__ __rfloordiv__ __rmod__ __rmul__ __round__ __rpow__ __rsub__ __rtruediv__ __sub__ __truediv__ __trunc__ as_integer_ratio conjugate from_number fromhex hex imag is_integer real ')
    if _names_contain(cstr(' complex '), type_name) != 0:
        return cstr(' __abs__ __add__ __bool__ __complex__ __doc__ __eq__ __format__ __ge__ __getnewargs__ __gt__ __hash__ __le__ __lt__ __mul__ __ne__ __neg__ __new__ __pos__ __pow__ __radd__ __repr__ __rmul__ __rpow__ __rsub__ __rtruediv__ __sub__ __truediv__ conjugate from_number imag real ')
    if _names_contain(cstr(' bool '), type_name) != 0:
        return cstr(' __and__ __doc__ __invert__ __new__ __or__ __rand__ __repr__ __ror__ __rxor__ __xor__ ')
    if _names_contain(cstr(' range '), type_name) != 0:
        return cstr(' __bool__ __contains__ __doc__ __eq__ __ge__ __getitem__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __reduce__ __repr__ __reversed__ count index start step stop ')
    if _names_contain(cstr(' slice '), type_name) != 0:
        return cstr(' __class_getitem__ __doc__ __eq__ __ge__ __gt__ __hash__ __le__ __lt__ __ne__ __new__ __reduce__ __repr__ indices start step stop ')
    if _names_contain(cstr(' NoneType '), type_name) != 0:
        return cstr(' __bool__ __doc__ __eq__ __ge__ __gt__ __hash__ __le__ __lt__ __ne__ __new__ __repr__ ')
    if _names_contain(cstr(' ellipsis '), type_name) != 0:
        return cstr(' __doc__ __new__ __reduce__ __repr__ ')
    if _names_contain(cstr(' NotImplementedType '), type_name) != 0:
        return cstr(' __bool__ __doc__ __new__ __reduce__ __repr__ ')
    if _names_contain(cstr(' function '), type_name) != 0:
        return cstr(' __annotate__ __annotations__ __builtins__ __call__ __closure__ __code__ __defaults__ __dict__ __doc__ __get__ __globals__ __kwdefaults__ __module__ __name__ __new__ __qualname__ __repr__ __type_params__ ')
    if _names_contain(cstr(' builtin_function_or_method '), type_name) != 0:
        return cstr(' __call__ __doc__ __eq__ __ge__ __gt__ __hash__ __le__ __lt__ __module__ __name__ __ne__ __qualname__ __reduce__ __repr__ __self__ __text_signature__ ')
    if _names_contain(cstr(' method '), type_name) != 0:
        return cstr(' __call__ __doc__ __eq__ __func__ __ge__ __get__ __getattribute__ __gt__ __hash__ __le__ __lt__ __ne__ __new__ __reduce__ __repr__ __self__ ')
    if _names_contain(cstr(' generator '), type_name) != 0:
        return cstr(' __class_getitem__ __del__ __doc__ __iter__ __name__ __next__ __qualname__ __repr__ __sizeof__ close gi_code gi_frame gi_running gi_state gi_suspended gi_yieldfrom send throw ')
    if _names_contain(cstr(' coroutine '), type_name) != 0:
        return cstr(' __await__ __class_getitem__ __del__ __doc__ __name__ __qualname__ __repr__ __sizeof__ close cr_await cr_code cr_frame cr_origin cr_running cr_state cr_suspended send throw ')
    if _names_contain(cstr(' property '), type_name) != 0:
        return cstr(' __delete__ __doc__ __get__ __init__ __isabstractmethod__ __name__ __new__ __set__ __set_name__ deleter fdel fget fset getter setter ')
    if _names_contain(cstr(' staticmethod '), type_name) != 0:
        return cstr(' __annotate__ __annotations__ __call__ __class_getitem__ __dict__ __doc__ __func__ __get__ __init__ __isabstractmethod__ __new__ __repr__ __wrapped__ ')
    if _names_contain(cstr(' classmethod '), type_name) != 0:
        return cstr(' __annotate__ __annotations__ __class_getitem__ __dict__ __doc__ __func__ __get__ __init__ __isabstractmethod__ __new__ __repr__ __wrapped__ ')
    if _names_contain(cstr(' ReferenceType '), type_name) != 0:
        return cstr(' __call__ __callback__ __class_getitem__ __doc__ __eq__ __ge__ __gt__ __hash__ __init__ __le__ __lt__ __ne__ __new__ __repr__ ')
    if _names_contain(cstr(' super '), type_name) != 0:
        return cstr(' __doc__ __get__ __getattribute__ __init__ __new__ __repr__ __self__ __self_class__ __thisclass__ ')
    if _names_contain(cstr(' type '), type_name) != 0:
        return cstr(' __abstractmethods__ __annotate__ __annotations__ __base__ __bases__ __basicsize__ __call__ __delattr__ __dict__ __dictoffset__ __dir__ __doc__ __flags__ __getattribute__ __init__ __instancecheck__ __itemsize__ __module__ __mro__ __name__ __new__ __or__ __prepare__ __qualname__ __repr__ __ror__ __setattr__ __sizeof__ __subclasscheck__ __subclasses__ __text_signature__ __type_params__ __weakrefoffset__ mro ')
    if _names_contain(cstr(' map zip '), type_name) != 0:
        return cstr(' __doc__ __iter__ __new__ __next__ __reduce__ __setstate__ ')
    if _names_contain(cstr(' filter '), type_name) != 0:
        return cstr(' __doc__ __iter__ __new__ __next__ __reduce__ ')
    if _names_contain(cstr(' enumerate '), type_name) != 0:
        return cstr(' __class_getitem__ __doc__ __iter__ __new__ __next__ __reduce__ ')
    if _names_contain(cstr(' reversed '), type_name) != 0:
        return cstr(' __doc__ __iter__ __length_hint__ __new__ __next__ __reduce__ __setstate__ ')
    if _names_contain(cstr(' list_iterator tuple_iterator str_ascii_iterator str_iterator bytes_iterator bytearray_iterator list_reverseiterator range_iterator longrange_iterator '), type_name) != 0:
        return cstr(' __doc__ __iter__ __length_hint__ __next__ __reduce__ __setstate__ ')
    if _names_contain(cstr(' memory_iterator '), type_name) != 0:
        return cstr(' __doc__ __iter__ __next__ ')
    if _names_contain(cstr(' dict_keyiterator dict_valueiterator dict_itemiterator dict_reversekeyiterator dict_reversevalueiterator dict_reverseitemiterator set_iterator '), type_name) != 0:
        return cstr(' __doc__ __iter__ __length_hint__ __next__ __reduce__ ')
    if _names_contain(cstr(' callable_iterator '), type_name) != 0:
        return cstr(' __doc__ __iter__ __next__ __reduce__ ')
    if _names_contain(cstr(' dict_keys dict_items '), type_name) != 0:
        return cstr(' __and__ __contains__ __doc__ __eq__ __ge__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __ne__ __or__ __rand__ __repr__ __reversed__ __ror__ __rsub__ __rxor__ __sub__ __xor__ isdisjoint mapping ')
    if _names_contain(cstr(' dict_values '), type_name) != 0:
        return cstr(' __doc__ __iter__ __len__ __repr__ __reversed__ mapping ')
    if _names_contain(cstr(' frozendict '), type_name) != 0:
        return cstr(' __class_getitem__ __contains__ __doc__ __eq__ __ge__ __getitem__ __getnewargs__ __gt__ __hash__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __or__ __repr__ __reversed__ __ror__ __sizeof__ copy fromkeys get items keys values ')
    if _names_contain(cstr(' mappingproxy '), type_name) != 0:
        return cstr(' __class_getitem__ __contains__ __doc__ __eq__ __ge__ __getitem__ __gt__ __hash__ __ior__ __iter__ __le__ __len__ __lt__ __ne__ __new__ __or__ __repr__ __reversed__ __ror__ __str__ copy get items keys values ')
    if _names_contain(cstr(' TextIOWrapper '), type_name) != 0:
        return cstr(' _CHUNK_SIZE __del__ __dict__ __doc__ __enter__ __exit__ __getstate__ __init__ __iter__ __module__ __next__ __repr__ _checkClosed _checkReadable _checkSeekable _checkWritable _finalizing buffer close closed detach encoding errors fileno flush isatty line_buffering mode name newlines read readable readline readlines reconfigure seek seekable tell truncate writable write write_through writelines ')
    if _names_contain(cstr(' BufferedReader '), type_name) != 0:
        return cstr(' __del__ __dict__ __doc__ __enter__ __exit__ __getstate__ __init__ __iter__ __module__ __next__ __repr__ __sizeof__ _checkClosed _checkReadable _checkSeekable _checkWritable _dealloc_warn _finalizing close closed detach fileno flush isatty mode name peek raw read read1 readable readinto readinto1 readline readlines seek seekable tell truncate writable write writelines ')
    if _names_contain(cstr(' BufferedWriter '), type_name) != 0:
        return cstr(' __del__ __dict__ __doc__ __enter__ __exit__ __getstate__ __init__ __iter__ __module__ __next__ __repr__ __sizeof__ _checkClosed _checkReadable _checkSeekable _checkWritable _dealloc_warn _finalizing close closed detach fileno flush isatty mode name raw read read1 readable readinto readinto1 readline readlines seek seekable tell truncate writable write writelines ')
    if _names_contain(cstr(' BufferedRandom '), type_name) != 0:
        return cstr(' __del__ __dict__ __doc__ __enter__ __exit__ __getstate__ __init__ __iter__ __module__ __next__ __repr__ __sizeof__ _checkClosed _checkReadable _checkSeekable _checkWritable _dealloc_warn _finalizing close closed detach fileno flush isatty mode name peek raw read read1 readable readinto readinto1 readline readlines seek seekable tell truncate writable write writelines ')
    if _names_contain(cstr(' FileIO '), type_name) != 0:
        return cstr(' __del__ __dict__ __doc__ __enter__ __exit__ __getstate__ __init__ __iter__ __module__ __new__ __next__ __repr__ _blksize _checkClosed _checkReadable _checkSeekable _checkWritable _dealloc_warn _finalizing _isatty_open_only close closed closefd fileno flush isatty mode read readable readall readinto readline readlines seek seekable tell truncate writable write writelines ')
    if _names_contain(cstr(' cell '), type_name) != 0:
        return cstr(' __doc__ __eq__ __ge__ __gt__ __hash__ __le__ __lt__ __ne__ __new__ __repr__ cell_contents ')
    return null()


def _dir_add_table(slots, tokens, table) -> int:
    """Add the names of a space-delimited table."""
    start: int = 1
    while load_i8(table, start) != 0:
        length: int = 0
        while load_i8(table, start + length) != 32:
            length = length + 1
        if _dir_add_name(slots, tokens, ptr_add(table, start), length) != 0:
            return -1
        start = start + length + 1
    return 0


def _dir_has_weakref(cls) -> int:
    """Whether a class statement adds ``__weakref__`` for its instances: not
    below a type of variable size or one with a weak-reference list."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        tag: int = py_builtin_type_class_tag(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)))
        if (tag == PY_TYPE_INT or tag == PY_TYPE_TUPLE or tag == PY_TYPE_BYTES or tag == PY_TYPE_SET
                or tag == -6 or tag == PY_TYPE_CLASS):
            return 0
        index = index + 1
    return 1


def _dir_add_layout_names(slots, tokens) -> int:
    """Add the descriptors a class statement without ``__slots__`` makes."""
    if _dir_add_name(slots, tokens, cstr("__dict__"), 8) != 0:
        return -1
    if _dir_has_weakref(load_ptr(slots, _DIR_BASE * C_POINTER_SIZE)) == 0:
        return 0
    return _dir_add_name(slots, tokens, cstr("__weakref__"), 11)


def _dir_add_declared(slots, tokens, name) -> int:
    """Add ``name``, ``__dict__`` or ``__weakref__``, when ``__slots__`` asks
    for it: the class then has the descriptor of a class without slots."""
    declared = ptr_add(slots, _DIR_SLOTS * C_POINTER_SIZE)
    size: int = strlen(name)
    key = ptr_add(slots, _DIR_KEY * C_POINTER_SIZE)
    store_ptr(key, 0, py_str_new(name, size))
    if _dir_adopt(slots, tokens, _DIR_KEY) != 0:
        return -1
    found: int = py_obj_contains(load_ptr(declared, 0), load_ptr(key, 0))
    _special_drop(slots, tokens, _DIR_KEY)
    if found < 0 or py_err_occurred() != 0:
        return -1
    if found == 0:
        return 0
    return _dir_add_name(slots, tokens, name, size)


def _dir_builtin_attributes(slots, tokens) -> int:
    """Add the attributes of a builtin class that its namespace does not
    hold: co_flags of code, tb_next of traceback."""
    table = pcc_builtin_attributes(load_ptr(slots, _DIR_BASE * C_POINTER_SIZE))
    if ptr_is_null(table) != 0:
        return -1 if py_err_occurred() != 0 else 0
    py_incref(table)
    store_ptr(slots, _DIR_ATTRIBUTES * C_POINTER_SIZE, table)
    if _dir_adopt(slots, tokens, _DIR_ATTRIBUTES) != 0 or _dir_add_keys(slots, tokens, 1) != 0:
        return -1
    _special_drop(slots, tokens, _DIR_ATTRIBUTES)
    return 0


def _dir_class_body(slots, tokens) -> int:
    base = load_ptr(slots, _DIR_BASE * C_POINTER_SIZE)
    if ptr_eq(base, global_load_ptr("py_object_root_cache")) != 0:
        return 0
    builtin: int = load_i32(base, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL
    if builtin != 0:
        # bytes, bytearray and memoryview keep all their members in their
        # namespaces; the other builtin types keep part of theirs elsewhere.
        table = _builtin_base_names(base)
        if ptr_is_null(table) != 0:
            table = _dir_type_names(load_ptr(base, PYCLASSOBJECT_NAME_OFFSET))
        if ptr_is_null(table) == 0:
            return _dir_add_table(slots, tokens, table)
    # A slot is a descriptor even when it has never held a value. An ordinary
    # inferred field only appears after an instance assignment.
    if pcc_class_slot_members_fill(base) != 0:
        return -1
    if _special_copy(slots, tokens, _DIR_ATTRIBUTES,
                     ptr_add(base, PYCLASSOBJECT_ATTRS_OFFSET), 0) != 0:
        return -1
    attrs = ptr_add(slots, _DIR_ATTRIBUTES * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(attrs, 0)) != 0:
        if builtin != 0:
            return _dir_builtin_attributes(slots, tokens)
        return _dir_add_layout_names(slots, tokens)
    if _dir_add_keys(slots, tokens, 1) != 0:
        return -1
    if builtin != 0:
        _special_drop(slots, tokens, _DIR_ATTRIBUTES)
        return _dir_builtin_attributes(slots, tokens)
    key = ptr_add(slots, _DIR_KEY * C_POINTER_SIZE)
    store_ptr(key, 0, py_str_new(cstr("__slots__"), 9))
    if _dir_adopt(slots, tokens, _DIR_KEY) != 0:
        return -1
    declared = ptr_add(slots, _DIR_SLOTS * C_POINTER_SIZE)
    store_ptr(declared, 0, py_dict_get(load_ptr(attrs, 0), load_ptr(key, 0)))
    if _special_adopt(slots, tokens, _DIR_SLOTS) != 0 or py_err_occurred() != 0:
        return -1
    _special_drop(slots, tokens, _DIR_KEY)
    if ptr_is_null(load_ptr(declared, 0)) != 0:
        if _dir_add_layout_names(slots, tokens) != 0:
            return -1
    elif (_dir_add_declared(slots, tokens, cstr("__dict__")) != 0
            or _dir_add_declared(slots, tokens, cstr("__weakref__")) != 0):
        return -1
    _special_drop(slots, tokens, _DIR_SLOTS)
    _special_drop(slots, tokens, _DIR_ATTRIBUTES)
    return 0


@c_abi_export("pcc_class_dir_default_names")
def _dir_default_names(slots, tokens) -> int:
    """Combine an ordinary instance's live dictionary and its classes' own keys."""
    source = ptr_add(slots, _DIR_SOURCE * C_POINTER_SIZE)
    receiver = load_ptr(source, 0)
    instance = _special_native_instance(receiver)
    if instance:
        if _special_copy(slots, tokens, _DIR_CLASS,
                         ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET), 0) != 0:
            return -1
    elif _ptr_is_class(receiver):
        if _special_copy(slots, tokens, _DIR_CLASS, source, 0) != 0:
            return -1
    else:
        store_ptr(slots, _DIR_CLASS * C_POINTER_SIZE, py_type_builtin(receiver))
        if _dir_adopt(slots, tokens, _DIR_CLASS) != 0:
            return -1
    cls_slot = ptr_add(slots, _DIR_CLASS * C_POINTER_SIZE)
    if not _ptr_is_class(load_ptr(cls_slot, 0)):
        return _special_error(cstr("dir() does not support objects of C extension types"))
    namespace = ptr_add(slots, _DIR_NAMESPACE * C_POINTER_SIZE)
    store_ptr(namespace, 0, py_dict_new())
    if _dir_adopt(slots, tokens, _DIR_NAMESPACE) != 0:
        return -1
    # The canonical object methods live outside of a user class's MRO
    # tables. __class__ is a data descriptor implemented by the type query.
    root = _object_namespace()
    if ptr_is_null(root) != 0:
        return -1
    py_dict_update(load_ptr(namespace, 0), root)
    if py_err_occurred() != 0 or _dir_add_name(slots, tokens, cstr("__class__"), 9) != 0:
        return -1
    index: int = 0
    while index < load_i32(load_ptr(cls_slot, 0), PYCLASSOBJECT_N_MRO_OFFSET):
        mro = load_ptr(load_ptr(cls_slot, 0), PYCLASSOBJECT_MRO_OFFSET)
        if _special_copy(slots, tokens, _DIR_BASE, ptr_add(mro, index * C_POINTER_SIZE), 0) != 0:
            return -1
        if _dir_class_body(slots, tokens) != 0:
            return -1
        _special_drop(slots, tokens, _DIR_BASE)
        index = index + 1
    if not _ptr_is_class(load_ptr(source, 0)):
        attrs = ptr_add(slots, _DIR_ATTRIBUTES * C_POINTER_SIZE)
        store_ptr(attrs, 0, py_obj_getattr_with_default(
            load_ptr(source, 0), global_load_ptr("py_None"), cstr("__dict__")))
        if _dir_adopt(slots, tokens, _DIR_ATTRIBUTES) != 0:
            return -1
        mapping = load_ptr(attrs, 0)
        if (is_tagged_int(mapping) == 0 and load_i32(mapping, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_DICT
                and _dir_add_keys(slots, tokens, 0) != 0):
            return -1
    store_ptr(slots, _DIR_NAMES * C_POINTER_SIZE, py_dict_keys(load_ptr(namespace, 0)))
    return _dir_adopt(slots, tokens, _DIR_NAMES)


@c_abi_export("py_obj_dir_slots")
def py_obj_dir_slots(source_slot, result_slot) -> int:
    """Publish sorted native directory names into an empty root.

    Custom special methods retain priority. No-argument frame reflection
    belongs to the compiler.
    """
    if ptr_is_null(source_slot) != 0 or ptr_is_null(result_slot) != 0:
        return _special_error(cstr("dir requires source and output root slots"))
    if ptr_is_null(load_ptr(result_slot, 0)) == 0:
        return _special_error(cstr("dir output root must be empty"))
    slots = stack_alloc(_DIR_FRAME_COUNT * C_POINTER_SIZE)
    tokens = stack_alloc(_DIR_FRAME_COUNT * C_POINTER_SIZE)
    handles = stack_alloc(_DIR_FRAME_COUNT * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == _DIR_FRAME_COUNT:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _DIR_SOURCE, source_slot, 0)
        source = ptr_add(slots, _DIR_SOURCE * C_POINTER_SIZE)
        names = ptr_add(slots, _DIR_NAMES * C_POINTER_SIZE)
        result = ptr_add(slots, _DIR_RESULT * C_POINTER_SIZE)
        handled = stack_alloc(C_POINTER_SIZE)
        store_i64(handled, 0, 0)
        if status == 0:
            status = py_obj_special_call_slots(
                source, cstr("__dir__"), null(), null(), names, handled
            )
        if status == 0:
            if load_i64(handled, 0) != 0:
                status = _dir_adopt(slots, tokens, _DIR_NAMES)
            elif _dir_is_module(load_ptr(source, 0)) != 0:
                status = _dir_module_names(slots, tokens)
            else:
                status = _dir_default_names(slots, tokens)
        if status == 0:
            status = py_obj_sorted_slots(names, null(), null(), 0, result)
        if status == 0:
            status = _dir_adopt(slots, tokens, _DIR_RESULT)
        if status == 0:
            status = _special_publish(slots, tokens, result_slot)
    else:
        _special_error(cstr("dir root registration failed"))
    if status < 0:
        _special_error(cstr("dir failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


# Tuple construction owns its class, arguments and every iterable temporary
# through the same counted-lease frame used by other class constructors.
_TUPLE_NEW_CLASS = 1
_TUPLE_NEW_ARGS = 2
_TUPLE_NEW_KWARGS = 3
_TUPLE_NEW_PAYLOAD = 4
_TUPLE_NEW_SOURCE = 5
_TUPLE_NEW_INITIALIZER = 10
_TUPLE_NEW_RESULT = 12
define_global_i32("pcc_tuple_new_borrowed_map", -3)
define_global_i32("pcc_tuple_new_result_map", 1)
define_global_i32("pcc_tuple_new_made_map", 2)


def _tuple_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    # The standard binder supplies positional-only cls, *args and **kwargs.
    return py_tuple_subclass_new(
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET),
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE),
        load_ptr(args, PYTUPLEOBJECT_ITEMS_OFFSET + 2 * C_POINTER_SIZE),
    )


def _tuple_new_collect(slots, tokens) -> int:
    source = load_ptr(slots, _TUPLE_NEW_SOURCE * C_POINTER_SIZE)
    if is_tagged_int(source) == 0:
        if load_i32(source, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
            # Exact tuple input has no iterable override and is already an
            # immutable owner. Subclass inputs take the ordinary iterator path.
            return _special_copy(slots, tokens, _TUPLE_NEW_PAYLOAD,
                ptr_add(slots, _TUPLE_NEW_SOURCE * C_POINTER_SIZE), 0)
    store_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE, py_tuple_from_object(source))
    if _special_adopt(slots, tokens, _TUPLE_NEW_PAYLOAD) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("tuple payload allocation failed"))
    return 0


def _tuple_new_class_error(cls) -> None:
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("tuple.__new__("))
    if _ptr_is_class(cls):
        shown = load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)
        store_ptr(parts, C_POINTER_SIZE, shown)
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("): "))
        store_ptr(parts, 3 * C_POINTER_SIZE, shown)
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr(" is not a subtype of tuple"))
        _super_raise_message(3, parts, 5)
        return
    shown = py_obj_type_name(cls)
    if ptr_is_null(shown) != 0:
        return
    store_ptr(parts, C_POINTER_SIZE, cstr("X): X is not a type object ("))
    store_ptr(parts, 2 * C_POINTER_SIZE, py_str_utf8(shown))
    store_ptr(parts, 3 * C_POINTER_SIZE, cstr(")"))
    _super_raise_message(3, parts, 4)
    py_decref(shown)


def _tuple_new_body(slots, tokens) -> int:
    cls = load_ptr(slots, _TUPLE_NEW_CLASS * C_POINTER_SIZE)
    if py_class_is_tuple_subclass(cls) == 0:
        _tuple_new_class_error(cls)
        return -1
    if _class_is_structseq(cls):
        py_raise_owned(py_exc_new(3, cstr("tuple.__new__ is not safe for a struct sequence type")))
        return -1
    if _special_validate_arguments(slots) != 0:
        return -1
    args = load_ptr(slots, _TUPLE_NEW_ARGS * C_POINTER_SIZE)
    nargs: int = 0 if ptr_is_null(args) != 0 else py_tuple_len(args)
    kwargs = load_ptr(slots, _TUPLE_NEW_KWARGS * C_POINTER_SIZE)
    if ptr_is_null(kwargs) == 0 and ptr_eq(kwargs, global_load_ptr("py_None")) == 0:
        if py_dict_len(kwargs) != 0:
            # tuple's default initializer rejects keywords. A subtype with
            # its own initializer owns those keyword arguments instead.
            record = stack_alloc(2 * C_POINTER_SIZE)
            if _special_select_owned(slots, tokens, _TUPLE_NEW_CLASS, cstr("__init__"),
                    _TUPLE_NEW_INITIALIZER, record) != 0:
                return -1
            if load_i64(record, 0) == 0:
                py_raise_owned(py_exc_new(3, cstr("tuple() takes no keyword arguments")))
                return -1
            _special_drop(slots, tokens, _TUPLE_NEW_INITIALIZER)
    if nargs > 1:
        return _too_many_arguments(cstr("tuple"), nargs)
    if nargs == 0:
        store_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE, py_tuple_new(0))
        if _special_adopt(slots, tokens, _TUPLE_NEW_PAYLOAD) != 0:
            return -1
    else:
        if _special_tuple_item(slots, tokens, _TUPLE_NEW_SOURCE, _TUPLE_NEW_ARGS, 0) != 0:
            return -1
        if _tuple_new_collect(slots, tokens) != 0:
            return -1
    if py_err_occurred() != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("tuple payload construction failed"))
    cls = load_ptr(slots, _TUPLE_NEW_CLASS * C_POINTER_SIZE)
    if py_builtin_type_class_tag(cls) == PY_TYPE_TUPLE:
        return _special_copy(slots, tokens, _TUPLE_NEW_RESULT,
            ptr_add(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE), 0)
    store_ptr(slots, _TUPLE_NEW_RESULT * C_POINTER_SIZE, py_instance_new(cls))
    if _special_adopt(slots, tokens, _TUPLE_NEW_RESULT) != 0:
        return -1
    result = load_ptr(slots, _TUPLE_NEW_RESULT * C_POINTER_SIZE)
    if ptr_is_null(result) != 0:
        return _special_error(cstr("tuple subtype allocation failed"))
    slot = _instance_builtin_payload_slot(result,
        load_ptr(slots, _TUPLE_NEW_CLASS * C_POINTER_SIZE))
    if ptr_is_null(slot) != 0:
        return _special_error(cstr("tuple subtype has no payload owner slot"))
    pcc_gc_store_field_ptr(result, slot, load_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE))
    return -1 if py_err_occurred() != 0 else 0


def _tuple_new_is_plain(cls, args, kwargs) -> int:
    """Whether ``tuple.__new__(cls, *args, **kwargs)`` has nothing to refuse
    and makes an instance of a subclass."""
    if py_err_occurred() != 0 or not _ptr_is_class(cls) or py_class_is_tuple_subclass(cls) == 0:
        return 0
    if _class_is_structseq(cls) or py_builtin_type_class_tag(cls) == PY_TYPE_TUPLE:
        return 0
    if ptr_is_null(args) == 0:
        if is_tagged_int(args) != 0 or load_i32(args, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
            return 0
        if py_tuple_len(args) > 1:
            return 0
    if ptr_is_null(kwargs) != 0 or ptr_eq(kwargs, global_load_ptr("py_None")) != 0:
        return 1
    if is_tagged_int(kwargs) != 0 or load_i32(kwargs, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
        return 0
    return 1 if py_dict_len(kwargs) == 0 else 0


def _tuple_new_plain(borrowed):
    """`py_tuple_subclass_new` where _tuple_new_is_plain: the slots of the
    caller hold the class and the arguments."""
    made = stack_alloc(2 * C_POINTER_SIZE)
    memset(made, 0, 2 * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_tuple_new_made_map"), made)
    args = load_ptr(borrowed, C_POINTER_SIZE)
    argument = null()
    if ptr_is_null(args) == 0 and py_tuple_len(args) != 0:
        argument = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)
    _container_subclass_new(PY_TYPE_TUPLE, borrowed, argument, 1, made, ptr_add(made, C_POINTER_SIZE))
    # The instance shares its value, and without one there is an exception
    # that no finalizer of a value may see.
    error = stack_alloc(C_POINTER_SIZE)
    store_ptr(error, 0, null())
    if ptr_is_null(load_ptr(made, C_POINTER_SIZE)) != 0:
        py_tls_exc_swap_slot(error)
    pcc_gc_store_root(made, null())
    if ptr_is_null(load_ptr(error, 0)) == 0:
        py_clear_exception()
        py_tls_exc_swap_slot(error)
    pcc_gc_frame_leave(made)
    return pcc_gc_take_slot(ptr_add(made, C_POINTER_SIZE))


@c_abi_export("py_tuple_subclass_new")
def py_tuple_subclass_new(cls, args, kwargs):
    borrowed = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, cls)
    store_ptr(borrowed, C_POINTER_SIZE, args)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_tuple_new_borrowed_map"), borrowed)
    if _tuple_new_is_plain(cls, args, kwargs) != 0:
        made = _tuple_new_plain(borrowed)
        pcc_gc_frame_leave(borrowed)
        return made
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_tuple_new_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _TUPLE_NEW_CLASS, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, _TUPLE_NEW_ARGS, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, _TUPLE_NEW_KWARGS, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _tuple_new_body(slots, tokens)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("tuple subtype construction failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("pcc_class_special_resolve_type")
def _special_resolve_type(slots, tokens, receiver_index: int, class_index: int) -> int:
    receiver = load_ptr(slots, receiver_index * C_POINTER_SIZE)
    owner_source = null()
    if _ptr_is_class(receiver):
        owner_source = ptr_add(receiver, PYCLASSOBJECT_METACLASS_OFFSET)
    elif _special_native_instance(receiver):
        owner_source = ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET)
    elif ptr_is_null(receiver) == 0:
        # Exact tuple, int, bool, float and dict answer from their canonical
        # namespaces. In particular a dict must get its own method's chance
        # after a dict subclass returns NotImplemented.
        builtin_tag: int = PY_TYPE_INT
        if is_tagged_int(receiver) == 0:
            builtin_tag = load_i32(receiver, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if (builtin_tag == PY_TYPE_TUPLE or builtin_tag == PY_TYPE_INT
                or builtin_tag == PY_TYPE_BOOL or builtin_tag == PY_TYPE_FLOAT
                or builtin_tag == PY_TYPE_COMPLEX or builtin_tag == PY_TYPE_DICT):
            # Canonical builtin initialization can allocate. The receiver has
            # its own counted lease before this class owner is requested.
            store_ptr(slots, class_index * C_POINTER_SIZE,
                py_builtin_type_for_tag(builtin_tag))
            if _special_adopt(slots, tokens, class_index) != 0:
                return -1
            if ptr_is_null(load_ptr(slots, class_index * C_POINTER_SIZE)) != 0:
                return _special_error(cstr("canonical builtin type is unavailable"))
            # Dict methods live in its native namespace, not cls.attrs.
            # Publish it with the existing namespace owner while both the
            # receiver and class slots are held, before any locked lookup.
            if builtin_tag == PY_TYPE_DICT and ptr_is_null(_builtin_namespace(2)) != 0:
                return _special_error(cstr("canonical dict namespace is unavailable"))
            return 0
    if ptr_is_null(owner_source) == 0:
        return _special_copy(slots, tokens, class_index, owner_source, 1)
    return 0


def _special_select_owned(slots, tokens, class_index: int, name,
                          descriptor_index: int, record, start_index: int = 0) -> int:
    memset(record, 0, 2 * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(slots, class_index * C_POINTER_SIZE)) != 0:
        return 0
    plan = stack_alloc(256)
    prepared: int = 0
    status: int = 0
    pcc_py_gc_minor_graph_lock()
    source = _special_lookup_locked(load_ptr(slots, class_index * C_POINTER_SIZE),
        name, record, start_index)
    kind: int = load_i64(record, 0)
    if kind == 1 or kind == 2:
        token: int = pcc_gc_root_copy_lease_prepare_locked(
            ptr_add(slots, descriptor_index * C_POINTER_SIZE), source,
            1 if kind == 2 else 0, plan)
        prepared = 1
        if token < 0:
            status = -1
        else:
            store_i64(tokens, descriptor_index * C_POINTER_SIZE, token)
    pcc_py_gc_minor_graph_unlock()
    if prepared != 0:
        pcc_gc_root_copy_lease_finish(plan)
    return status


def _special_invoke_selected(receiver_slot, class_slot, descriptor_slot,
                             record, args_slot, result_slot, kwargs_slot) -> int:
    # Selection owns descriptor/class independently of a mutable namespace.
    # Code addresses remain solely in the separate, untraced record.
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, 1, receiver_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 2, args_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 3, kwargs_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 4, class_slot, 0)
        if status == 0 and load_i64(record, 0) != 3:
            status = _special_copy(slots, tokens, 5, descriptor_slot, 0)
        if status == 0:
            status = _special_bind_and_call(slots, tokens, record)
        if status == 0:
            status = _special_publish(slots, tokens, result_slot)
    if status < 0:
        _special_error(cstr("selected special call failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


_BINARY_LEFT = 1
_BINARY_RIGHT = 2
_BINARY_LEFT_CLASS = 3
_BINARY_RIGHT_CLASS = 4
_BINARY_LEFT_METHOD = 5
_BINARY_RIGHT_METHOD = 6
_BINARY_LEFT_REFLECTED = 7
_BINARY_ARGS = 8
_BINARY_LEFT_BOUND = 9
_BINARY_RIGHT_BOUND = 11
_BINARY_CANDIDATE = 10
_BINARY_RESULT = 12


def _binary_function_slots(slots, receiver_index: int, method_index: int, argument_index: int,
                           kind: int, extra_slot) -> int:
    """Use the two already selected roots. A positive result declines before calling.

    The outer binary frame owns both operands, the semantic classes and
    the method chosen before either callback. A function descriptor that
    binds its receiver would prepend it to the private one-argument tuple.
    Give the same two occurrences to the non-consuming positional binder.
    """
    if (kind != 1 and kind != 2) or ptr_is_null(extra_slot) == 0:
        return 1
    method = ptr_add(slots, method_index * C_POINTER_SIZE)
    descriptor = load_ptr(method, 0)
    if (ptr_is_null(descriptor) != 0 or is_tagged_int(descriptor) != 0
            or load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC
            or _function_binds_instance(descriptor) == 0
            or py_obj_call_context_is_deferred() != 0 or py_err_occurred() != 0):
        return 1
    sources = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(sources, 0, ptr_add(slots, receiver_index * C_POINTER_SIZE))
    store_ptr(sources, C_POINTER_SIZE, ptr_add(slots, argument_index * C_POINTER_SIZE))
    candidate = ptr_add(slots, _BINARY_CANDIDATE * C_POINTER_SIZE)
    if py_obj_call_vector_borrowed_roots(method, null(), sources, 2, candidate, 0) != 0:
        return -1
    if ptr_is_null(load_ptr(candidate, 0)) != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _binary_selected_attempt(slots, tokens, receiver_index: int, class_index: int,
                             method_index: int, record, argument_index: int, extra_slot) -> int:
    # extra_slot: the caller's authoritative slot of a trailing argument
    # (pow()'s modulus), or NULL for an ordinary binary operation.
    kind: int = load_i64(record, 0)
    if kind == 0:
        return 0
    status: int = _binary_function_slots(slots, receiver_index, method_index, argument_index, kind, extra_slot)
    packed: int = 1 if status > 0 else 0
    if packed != 0:
        count: int = 1
        if ptr_is_null(extra_slot) == 0:
            count = 2
        if _special_tuple_new(slots, tokens, _BINARY_ARGS, count) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, _BINARY_ARGS * C_POINTER_SIZE), 0,
            load_ptr(slots, argument_index * C_POINTER_SIZE))
        if count == 2 and py_err_occurred() == 0:
            py_tuple_set_item(load_ptr(slots, _BINARY_ARGS * C_POINTER_SIZE), 1,
                load_ptr(extra_slot, 0))
        if py_err_occurred() != 0:
            return -1
        status = _special_invoke_selected(
            ptr_add(slots, receiver_index * C_POINTER_SIZE),
            ptr_add(slots, class_index * C_POINTER_SIZE),
            ptr_add(slots, method_index * C_POINTER_SIZE), record,
            ptr_add(slots, _BINARY_ARGS * C_POINTER_SIZE),
            ptr_add(slots, _BINARY_CANDIDATE * C_POINTER_SIZE), null())
    if status != 0:
        return -1
    if _special_adopt(slots, tokens, _BINARY_CANDIDATE) != 0:
        return -1
    if packed != 0:
        _special_drop(slots, tokens, _BINARY_ARGS)
    value = load_ptr(slots, _BINARY_CANDIDATE * C_POINTER_SIZE)
    if ptr_eq(value, global_load_ptr("py_NotImplemented")) != 0:
        _special_drop(slots, tokens, _BINARY_CANDIDATE)
        return 0
    if _special_copy(slots, tokens, _BINARY_RESULT,
            ptr_add(slots, _BINARY_CANDIDATE * C_POINTER_SIZE), 0) != 0:
        return -1
    return 1


def _binary_selected_same(slots, tokens, left_record, right_record) -> int:
    left_kind: int = load_i64(left_record, 0)
    right_kind: int = load_i64(right_record, 0)
    if left_kind == 0 or right_kind == 0:
        return 1 if left_kind == right_kind else 0
    if left_kind == 3 or right_kind == 3:
        if left_kind != right_kind:
            return 0
        return ptr_eq(load_ptr(left_record, C_POINTER_SIZE), load_ptr(right_record, C_POINTER_SIZE))
    # Compare the attributes as obtained from each semantic class. Distinct
    # staticmethod wrappers can expose one function, while an inherited
    # classmethod binds two different classes. Custom descriptors may execute.
    if _binary_priority_value(slots, tokens, _BINARY_LEFT_REFLECTED,
            _BINARY_LEFT_CLASS, _BINARY_LEFT_BOUND) != 0:
        return -1
    if _binary_priority_value(slots, tokens, _BINARY_RIGHT_METHOD,
            _BINARY_RIGHT_CLASS, _BINARY_RIGHT_BOUND) != 0:
        return -1
    compared = stack_alloc(C_POINTER_SIZE)
    store_i64(compared, 0, 0)
    if py_obj_binary_special_call_slots(ptr_add(slots, _BINARY_LEFT_BOUND * C_POINTER_SIZE),
            ptr_add(slots, _BINARY_RIGHT_BOUND * C_POINTER_SIZE), cstr("__ne__"), cstr("__ne__"),
            1, ptr_add(slots, _BINARY_CANDIDATE * C_POINTER_SIZE), compared) != 0:
        return -1
    same: int = 0
    if load_i64(compared, 0) != 0:
        if _special_adopt(slots, tokens, _BINARY_CANDIDATE) != 0:
            return -1
        different: int = py_obj_truthy(load_ptr(slots, _BINARY_CANDIDATE * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
        same = 1 if different == 0 else 0
        _special_drop(slots, tokens, _BINARY_CANDIDATE)
    else:
        same = ptr_eq(load_ptr(slots, _BINARY_LEFT_BOUND * C_POINTER_SIZE),
            load_ptr(slots, _BINARY_RIGHT_BOUND * C_POINTER_SIZE))
    _special_drop(slots, tokens, _BINARY_RIGHT_BOUND)
    _special_drop(slots, tokens, _BINARY_LEFT_BOUND)
    return same


def _binary_special_body(slots, tokens, name, rname, mode: int, handled, extra_slot) -> int:
    if _special_resolve_type(slots, tokens, _BINARY_LEFT, _BINARY_LEFT_CLASS) != 0:
        return -1
    if _special_resolve_type(slots, tokens, _BINARY_RIGHT, _BINARY_RIGHT_CLASS) != 0:
        return -1
    left_record = stack_alloc(2 * C_POINTER_SIZE)
    right_record = stack_alloc(2 * C_POINTER_SIZE)
    inherited_record = stack_alloc(2 * C_POINTER_SIZE)
    if _special_select_owned(slots, tokens, _BINARY_LEFT_CLASS, name, _BINARY_LEFT_METHOD, left_record) != 0:
        return -1
    if _special_select_owned(slots, tokens, _BINARY_RIGHT_CLASS, rname, _BINARY_RIGHT_METHOD, right_record) != 0:
        return -1
    left_cls = load_ptr(slots, _BINARY_LEFT_CLASS * C_POINTER_SIZE)
    right_cls = load_ptr(slots, _BINARY_RIGHT_CLASS * C_POINTER_SIZE)
    same_type: int = ptr_eq(left_cls, right_cls)
    right_first: int = 0
    if ptr_is_null(left_cls) == 0 and ptr_is_null(right_cls) == 0 and same_type == 0:
        subtype: int = py_obj_issubclass(right_cls, left_cls)
        if subtype < 0 or py_err_occurred() != 0:
            return -1
        if subtype != 0 and load_i64(right_record, 0) != 0:
            if mode != 0:
                right_first = 1
            else:
                if _special_select_owned(slots, tokens, _BINARY_LEFT_CLASS, rname,
                        _BINARY_LEFT_REFLECTED, inherited_record) != 0:
                    return -1
                same: int = _binary_selected_same(slots, tokens, inherited_record, right_record)
                if same < 0:
                    return -1
                right_first = 1 if same == 0 else 0
    result: int = 0
    if right_first != 0:
        result = _binary_selected_attempt(slots, tokens, _BINARY_RIGHT, _BINARY_RIGHT_CLASS,
            _BINARY_RIGHT_METHOD, right_record, _BINARY_LEFT, extra_slot)
        if result != 0:
            return -1 if result < 0 else 0
    result = _binary_selected_attempt(slots, tokens, _BINARY_LEFT, _BINARY_LEFT_CLASS,
        _BINARY_LEFT_METHOD, left_record, _BINARY_RIGHT, extra_slot)
    if result != 0:
        return -1 if result < 0 else 0
    if right_first == 0 and (mode != 0 or same_type == 0):
        result = _binary_selected_attempt(slots, tokens, _BINARY_RIGHT, _BINARY_RIGHT_CLASS,
            _BINARY_RIGHT_METHOD, right_record, _BINARY_LEFT, extra_slot)
        if result != 0:
            return -1 if result < 0 else 0
    if ptr_is_null(handled) == 0:
        # Ordering mode tells two selected methods that declined (2) from the
        # left one alone (3) and the right one alone (4): the other operand's
        # builtin comparison still applies. Use the original owned selection,
        # not a new namespace lookup after either callback may have mutated it.
        exhausted: int = 0
        if mode == 2 and load_i64(left_record, 0) != 0:
            exhausted = 2 if load_i64(right_record, 0) != 0 else 3
        elif mode == 2 and load_i64(right_record, 0) != 0:
            exhausted = 4
        store_i64(handled, 0, exhausted)
    return 0


@c_abi_export("py_obj_binary_special_call_slots")
def py_obj_binary_special_call_slots(left_slot, right_slot, name, rname,
                                     mode: int, result_slot, handled) -> int:
    if ptr_is_null(handled) == 0:
        store_i64(handled, 0, 1)
    if (ptr_is_null(left_slot) != 0 or ptr_is_null(right_slot) != 0
            or ptr_is_null(result_slot) != 0 or ptr_is_null(name) != 0 or ptr_is_null(rname) != 0):
        return _special_error(cstr("binary special call requires authoritative slots and names"))
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _BINARY_LEFT, left_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, _BINARY_RIGHT, right_slot, 0)
        if status == 0:
            status = _binary_special_body(slots, tokens, name, rname, mode, handled, null())
        if status == 0 and ptr_is_null(load_ptr(slots, _BINARY_RESULT * C_POINTER_SIZE)) == 0:
            status = _special_publish(slots, tokens, result_slot)
    if status < 0:
        _special_error(cstr("binary special call failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


@c_abi_export("py_obj_ternary_special_call_slots")
def py_obj_ternary_special_call_slots(left_slot, right_slot, extra_slot, name, rname,
                                      result_slot, handled) -> int:
    """CPython's slot_nb_power with a modulus: the binary protocol whose
    calls pass one more argument, ``left.name(right, extra)`` and the
    reflected ``right.rname(left, extra)``. The caller keeps extra_slot
    authoritative for the whole call."""
    if ptr_is_null(handled) == 0:
        store_i64(handled, 0, 1)
    if (ptr_is_null(left_slot) != 0 or ptr_is_null(right_slot) != 0
            or ptr_is_null(extra_slot) != 0 or ptr_is_null(result_slot) != 0
            or ptr_is_null(name) != 0 or ptr_is_null(rname) != 0):
        return _special_error(cstr("ternary special call requires authoritative slots and names"))
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _BINARY_LEFT, left_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, _BINARY_RIGHT, right_slot, 0)
        if status == 0:
            status = _binary_special_body(slots, tokens, name, rname, 0, handled, extra_slot)
        if status == 0 and ptr_is_null(load_ptr(slots, _BINARY_RESULT * C_POINTER_SIZE)) == 0:
            status = _special_publish(slots, tokens, result_slot)
    if status < 0:
        _special_error(cstr("ternary special call failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


_TUPLE_VIEW_RECEIVER = 1
_TUPLE_VIEW_ARGS = 2
_TUPLE_VIEW_PAYLOAD = 4
_TUPLE_VIEW_ARGUMENT = 5
_TUPLE_VIEW_OTHER_PAYLOAD = 6
_TUPLE_VIEW_START = 7
_TUPLE_VIEW_STOP = 8
_TUPLE_VIEW_STEP = 9
_TUPLE_VIEW_CLASS = 11
_TUPLE_VIEW_RESULT = 12
_TUPLE_VIEW_ITER_NEXT = 99
define_global_i32("pcc_tuple_view_borrowed_map", -2)
define_global_i32("pcc_tuple_view_result_map", 1)


def _tuple_copy_payload(slots, tokens, owner_index: int, output_index: int) -> int:
    owner = load_ptr(slots, owner_index * C_POINTER_SIZE)
    if ptr_is_null(owner) != 0 or is_tagged_int(owner) != 0:
        return 1
    if load_i32(owner, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE:
        return _special_copy(slots, tokens, output_index,
            ptr_add(slots, owner_index * C_POINTER_SIZE), 0)
    if not _special_native_instance(owner):
        return 1
    if _special_copy(slots, tokens, _TUPLE_VIEW_CLASS,
            ptr_add(owner, PYINSTANCEOBJECT_CLS_OFFSET), 1) != 0:
        return -1
    cls = load_ptr(slots, _TUPLE_VIEW_CLASS * C_POINTER_SIZE)
    if py_class_is_tuple_subclass(cls) == 0:
        _special_drop(slots, tokens, _TUPLE_VIEW_CLASS)
        return 1
    source = _instance_builtin_payload_slot(
        load_ptr(slots, owner_index * C_POINTER_SIZE), cls)
    if ptr_is_null(source) != 0:
        return _special_error(cstr("tuple subtype has no payload owner"))
    status: int = _special_copy(slots, tokens, output_index, source, 0)
    _special_drop(slots, tokens, _TUPLE_VIEW_CLASS)
    if status != 0:
        return -1
    payload = load_ptr(slots, output_index * C_POINTER_SIZE)
    if ptr_is_null(payload) != 0 or is_tagged_int(payload) != 0:
        return _special_error(cstr("tuple subtype has no initialized payload"))
    if load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return _special_error(cstr("tuple subtype payload has invalid storage"))
    return 0


def _tuple_view_not_implemented(slots, tokens) -> int:
    return _special_copy(slots, tokens, _TUPLE_VIEW_RESULT,
        global_addr("py_NotImplemented"), 0)


def _tuple_view_arity_error(operation: int, nargs: int, expected: int) -> None:
    """CPython's TypeError for a tuple method given the wrong operands."""
    name = _tuple_method_name(operation)
    parts = stack_alloc(8 * C_POINTER_SIZE)
    given_text = stack_alloc(24)
    _member_decimal(given_text, nargs - 1)
    if nargs == 0:
        if operation < 16:
            store_ptr(parts, 0, cstr("descriptor '"))
            store_ptr(parts, C_POINTER_SIZE, name)
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' of 'tuple' object needs an argument"))
        else:
            store_ptr(parts, 0, cstr("unbound method tuple."))
            store_ptr(parts, C_POINTER_SIZE, name)
            store_ptr(parts, 2 * C_POINTER_SIZE, cstr("() needs an argument"))
        _super_raise_message(3, parts, 3)
    elif operation < 16:
        store_ptr(parts, 0, cstr("expected 1 argument, got ") if expected == 2 else cstr("expected 0 arguments, got "))
        store_ptr(parts, C_POINTER_SIZE, given_text)
        _super_raise_message(3, parts, 2)
    elif operation == 17:
        store_ptr(parts, 0, cstr("index expected at least 1 argument, got ") if nargs < 2
            else cstr("index expected at most 3 arguments, got "))
        store_ptr(parts, C_POINTER_SIZE, given_text)
        _super_raise_message(3, parts, 2)
    else:
        store_ptr(parts, 0, cstr("tuple."))
        store_ptr(parts, C_POINTER_SIZE, name)
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("() takes exactly one argument (") if expected == 2
            else cstr("() takes no arguments ("))
        store_ptr(parts, 3 * C_POINTER_SIZE, given_text)
        store_ptr(parts, 4 * C_POINTER_SIZE, cstr(" given)"))
        _super_raise_message(3, parts, 5)


def _tuple_view_body(slots, tokens, operation: int, iteration_index: int) -> int:
    nargs: int = 0
    if operation != _TUPLE_VIEW_ITER_NEXT:
        args = load_ptr(slots, _TUPLE_VIEW_ARGS * C_POINTER_SIZE)
        if ptr_is_null(args) == 0:
            nargs = py_tuple_len(args)
        expected: int = 2
        if operation == 1 or operation == 2 or operation == 5 or operation == 6 or operation == 18:
            expected = 1
        if (operation != 17 and nargs != expected) or (operation == 17 and (nargs < 2 or nargs > 4)):
            _tuple_view_arity_error(operation, nargs, expected)
            return -1
        if _special_tuple_item(slots, tokens, _TUPLE_VIEW_RECEIVER, _TUPLE_VIEW_ARGS, 0) != 0:
            return -1
        if nargs >= 2:
            if _special_tuple_item(slots, tokens, _TUPLE_VIEW_ARGUMENT, _TUPLE_VIEW_ARGS, 1) != 0:
                return -1
    compatible: int = _tuple_copy_payload(slots, tokens, _TUPLE_VIEW_RECEIVER, _TUPLE_VIEW_PAYLOAD)
    if compatible < 0:
        return -1
    if compatible != 0:
        _member_receiver_error(0 if operation < 16 else 1, cstr("tuple"), _tuple_method_name(operation),
            load_ptr(slots, _TUPLE_VIEW_RECEIVER * C_POINTER_SIZE))
        return -1
    scalar: int = 0
    is_scalar: int = 0
    is_boolean: int = 0
    if operation == 1:
        scalar = py_tuple_len(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE))
        is_scalar = 1
    elif operation == 2:
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
            py_tuple_iter_new(load_ptr(slots, _TUPLE_VIEW_RECEIVER * C_POINTER_SIZE)))
    elif operation == _TUPLE_VIEW_ITER_NEXT:
        length: int = py_tuple_len(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE))
        if iteration_index < 0 or iteration_index >= length:
            py_raise_owned(py_exc_new(8, cstr("")))
            return -1
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
            py_tuple_getitem(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE), iteration_index))
    elif operation == 3:
        key = load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE)
        if py_obj_is_slice(key) != 0:
            store_ptr(slots, _TUPLE_VIEW_START * C_POINTER_SIZE, py_obj_getattr(key, cstr("start")))
            if _special_adopt(slots, tokens, _TUPLE_VIEW_START) != 0:
                return -1
            store_ptr(slots, _TUPLE_VIEW_STOP * C_POINTER_SIZE,
                py_obj_getattr(load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE), cstr("stop")))
            if _special_adopt(slots, tokens, _TUPLE_VIEW_STOP) != 0:
                return -1
            store_ptr(slots, _TUPLE_VIEW_STEP * C_POINTER_SIZE,
                py_obj_getattr(load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE), cstr("step")))
            if _special_adopt(slots, tokens, _TUPLE_VIEW_STEP) != 0:
                return -1
            if py_err_occurred() != 0:
                return -1
            store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
                py_tuple_slice(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE),
                    load_ptr(slots, _TUPLE_VIEW_START * C_POINTER_SIZE),
                    load_ptr(slots, _TUPLE_VIEW_STOP * C_POINTER_SIZE),
                    load_ptr(slots, _TUPLE_VIEW_STEP * C_POINTER_SIZE)))
        else:
            scalar = py_sequence_index_i64(key, cstr("tuple indices must be integers or slices, not "), cstr(""))
            if py_err_occurred() != 0:
                return -1
            store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
                py_tuple_getitem(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE), scalar))
    elif operation == 4:
        scalar = py_obj_contains(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE),
            load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE))
        is_boolean = 1
    elif operation == 5:
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
            py_obj_repr(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE)))
    elif operation == 6:
        scalar = py_obj_hash(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE))
        is_scalar = 1
    elif operation >= 7 and operation <= 13:
        compatible = _tuple_copy_payload(slots, tokens, _TUPLE_VIEW_ARGUMENT, _TUPLE_VIEW_OTHER_PAYLOAD)
        if compatible < 0:
            return -1
        if compatible != 0:
            if operation == 13:
                py_raise_type_named_error(cstr("can only concatenate tuple (not \""),
                    load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE), cstr("\") to tuple"))
                return -1
            return _tuple_view_not_implemented(slots, tokens)
        left = load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE)
        right = load_ptr(slots, _TUPLE_VIEW_OTHER_PAYLOAD * C_POINTER_SIZE)
        if operation == 13:
            store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE, py_tuple_concat(left, right))
        else:
            is_boolean = 1
            if operation == 7 or operation == 8:
                scalar = py_obj_eq(left, right)
                if operation == 8:
                    scalar = 1 if scalar == 0 else 0
            elif operation == 9:
                scalar = py_obj_lt(left, right)
            elif operation == 10:
                scalar = py_obj_le(left, right)
            elif operation == 11:
                scalar = py_obj_gt(left, right)
            else:
                scalar = py_obj_ge(left, right)
    elif operation == 14 or operation == 15:
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE,
            py_sequence_times(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE),
                load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE)))
    elif operation == 16:
        scalar = py_tuple_count(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE),
            load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE))
        is_scalar = 1
    elif operation == 17:
        if nargs >= 3:
            if _special_tuple_item(slots, tokens, _TUPLE_VIEW_START, _TUPLE_VIEW_ARGS, 2) != 0:
                return -1
        if nargs == 4:
            if _special_tuple_item(slots, tokens, _TUPLE_VIEW_STOP, _TUPLE_VIEW_ARGS, 3) != 0:
                return -1
        scalar = py_tuple_index_range(load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE),
            load_ptr(slots, _TUPLE_VIEW_ARGUMENT * C_POINTER_SIZE),
            load_ptr(slots, _TUPLE_VIEW_START * C_POINTER_SIZE),
            load_ptr(slots, _TUPLE_VIEW_STOP * C_POINTER_SIZE))
        is_scalar = 1
    elif operation == 18:
        if _special_tuple_new(slots, tokens, _TUPLE_VIEW_RESULT, 1) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE), 0,
            load_ptr(slots, _TUPLE_VIEW_PAYLOAD * C_POINTER_SIZE))
        return -1 if py_err_occurred() != 0 else 0
    else:
        return _special_error(cstr("unknown tuple descriptor operation"))
    if py_err_occurred() != 0:
        return -1
    if is_boolean != 0:
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE, py_bool_from_bit(scalar))
    elif is_scalar != 0:
        store_ptr(slots, _TUPLE_VIEW_RESULT * C_POINTER_SIZE, py_int_from_i64(scalar))
    return _special_adopt(slots, tokens, _TUPLE_VIEW_RESULT)


def _tuple_view_rooted(receiver, args, operation: int, iteration_index: int):
    borrowed = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    store_ptr(borrowed, C_POINTER_SIZE, args)
    pcc_gc_frame_enter(global_addr("pcc_tuple_view_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_tuple_view_result_map"), output)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, _TUPLE_VIEW_RECEIVER, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, _TUPLE_VIEW_ARGS, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _tuple_view_body(slots, tokens, operation, iteration_index)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("tuple descriptor failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("pcc_tuple_method_entry")
def _tuple_method_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
    return _tuple_view_rooted(null(), args, operation, 0)


@c_abi_export("py_tuple_iter_next")
def py_tuple_iter_next(receiver, index: int):
    return _tuple_view_rooted(receiver, null(), _TUPLE_VIEW_ITER_NEXT, index)


def _tuple_method_name(operation: int) -> c_ptr:
    if operation == 1:
        return cstr("__len__")
    if operation == 2:
        return cstr("__iter__")
    if operation == 3:
        return cstr("__getitem__")
    if operation == 4:
        return cstr("__contains__")
    if operation == 5:
        return cstr("__repr__")
    if operation == 6:
        return cstr("__hash__")
    if operation == 7:
        return cstr("__eq__")
    if operation == 8:
        return cstr("__ne__")
    if operation == 9:
        return cstr("__lt__")
    if operation == 10:
        return cstr("__le__")
    if operation == 11:
        return cstr("__gt__")
    if operation == 12:
        return cstr("__ge__")
    if operation == 13:
        return cstr("__add__")
    if operation == 14:
        return cstr("__mul__")
    if operation == 15:
        return cstr("__rmul__")
    if operation == 16:
        return cstr("count")
    if operation == 17:
        return cstr("index")
    return cstr("__getnewargs__")


_TUPLE_TYPE_CLASS = 1
_TUPLE_TYPE_CAPTURES = 2
_TUPLE_TYPE_FUNCTION = 3
_TUPLE_TYPE_DESCRIPTOR = 4
_TUPLE_TYPE_RESULT = 12


def _tuple_type_install_method(slots, tokens, operation: int) -> int:
    name = cstr("__new__") if operation == 0 else _tuple_method_name(operation)
    if operation == 0:
        store_ptr(slots, _TUPLE_TYPE_CAPTURES * C_POINTER_SIZE, _object_new_captures())
        if _special_adopt(slots, tokens, _TUPLE_TYPE_CAPTURES) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _TUPLE_TYPE_CAPTURES * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("tuple allocator signature allocation failed"))
        store_ptr(slots, _TUPLE_TYPE_FUNCTION * C_POINTER_SIZE,
            py_func_new_bound(_tuple_new_entry, load_ptr(slots, _TUPLE_TYPE_CAPTURES * C_POINTER_SIZE), name, null()))
    else:
        if _special_tuple_new(slots, tokens, _TUPLE_TYPE_CAPTURES, 1) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, _TUPLE_TYPE_CAPTURES * C_POINTER_SIZE), 0, py_int_from_i64(operation))
        store_ptr(slots, _TUPLE_TYPE_FUNCTION * C_POINTER_SIZE,
            py_func_new_bound(_tuple_method_entry, load_ptr(slots, _TUPLE_TYPE_CAPTURES * C_POINTER_SIZE), name, null()))
    if _special_adopt(slots, tokens, _TUPLE_TYPE_FUNCTION) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _TUPLE_TYPE_FUNCTION * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("tuple descriptor allocation failed"))
    value_slot = ptr_add(slots, _TUPLE_TYPE_FUNCTION * C_POINTER_SIZE)
    if operation != 0:
        pcc_inherited_member_note(load_ptr(value_slot, 0), PY_TYPE_TUPLE, operation)
    else:
        if _allocator_describe(load_ptr(value_slot, 0), load_ptr(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE)) != 0:
            return -1
        store_ptr(slots, _TUPLE_TYPE_DESCRIPTOR * C_POINTER_SIZE,
            py_staticmethod_new(load_ptr(value_slot, 0)))
        if _special_adopt(slots, tokens, _TUPLE_TYPE_DESCRIPTOR) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, _TUPLE_TYPE_DESCRIPTOR * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("tuple static allocator descriptor allocation failed"))
        value_slot = ptr_add(slots, _TUPLE_TYPE_DESCRIPTOR * C_POINTER_SIZE)
    if py_class_write_namespace_slots(ptr_add(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE), name, value_slot, 0) != 0:
        return -1
    cls = load_ptr(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE)
    before: int = load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET)
    # The namespace now owns the function (through a staticmethod for __new__).
    # The table is only a borrowed compatibility alias, never another owner.
    py_class_add_method(cls, name, load_ptr(slots, _TUPLE_TYPE_FUNCTION * C_POINTER_SIZE))
    cls = load_ptr(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE)
    if load_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET) != before + 1:
        return _special_error(cstr("tuple descriptor table publication failed"))
    _special_drop(slots, tokens, _TUPLE_TYPE_DESCRIPTOR)
    _special_drop(slots, tokens, _TUPLE_TYPE_FUNCTION)
    _special_drop(slots, tokens, _TUPLE_TYPE_CAPTURES)
    return -1 if py_err_occurred() != 0 else 0


def _tuple_type_fill(slots, tokens) -> int:
    # Caller holds the owned cache mutex. Read the canonical source only now;
    # lock acquisition can park and relocate a previously loaded class pointer.
    if ptr_is_null(global_load_ptr("pcc_type_cls_tuple")) == 0:
        return _special_copy(slots, tokens, _TUPLE_TYPE_RESULT, global_addr("pcc_type_cls_tuple"), 0)
    store_ptr(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE,
        py_class_new_builtin(cstr("tuple"), null(), 0, null(), 0))
    if _special_adopt(slots, tokens, _TUPLE_TYPE_CLASS) != 0:
        return -1
    if ptr_is_null(load_ptr(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE)) != 0:
        return _special_error(cstr("tuple type allocation failed"))
    operation: int = 0
    while operation <= 18:
        if _tuple_type_install_method(slots, tokens, operation) != 0:
            return -1
        operation = operation + 1
    # Publish only the completed class. Failed construction remains private
    # and the ordinary class/namespace owners retire its partial descriptors.
    pcc_gc_store_root(global_addr("pcc_type_cls_tuple"),
        load_ptr(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE))
    return _special_copy(slots, tokens, _TUPLE_TYPE_RESULT,
        ptr_add(slots, _TUPLE_TYPE_CLASS * C_POINTER_SIZE), 0)


@c_abi_export("py_tuple_type_new")
def py_tuple_type_new():
    made = _special_made(global_addr("pcc_type_cls_tuple"))
    if ptr_is_null(made) == 0:
        return made
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_tuple_view_result_map"), output)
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
            status = _tuple_type_fill(slots, tokens)
            pcc_mutex_unlock(mutex)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("tuple type initialization failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    return pcc_gc_take_slot(output)


def _tuple_class_call_body(slots, tokens) -> int:
    # 1 class, 2 original args, 3 kwargs, 4 constructed result,
    # 5 selected descriptor, 6 binding receiver, 7 full args, 9 actual type.
    if py_class_is_tuple_subclass(load_ptr(slots, C_POINTER_SIZE)) == 0:
        py_raise_owned(py_exc_new(3, cstr("tuple class call requires a tuple subtype")))
        return -1
    if _special_validate_arguments(slots) != 0:
        return -1
    record = stack_alloc(2 * C_POINTER_SIZE)
    if _special_select_owned(slots, tokens, 1, cstr("__new__"), 5, record) != 0:
        return -1
    if load_i64(record, 0) == 0 or load_i64(record, 0) == 3:
        return _special_error(cstr("tuple allocator requires a managed callable descriptor"))
    if _special_copy(slots, tokens, 6, ptr_add(slots, C_POINTER_SIZE), 0) != 0:
        return -1
    if _special_prepend(slots, tokens) != 0:
        return -1
    if py_obj_call_slots(ptr_add(slots, 5 * C_POINTER_SIZE),
            ptr_add(slots, 7 * C_POINTER_SIZE), ptr_add(slots, 3 * C_POINTER_SIZE),
            ptr_add(slots, 12 * C_POINTER_SIZE)) != 0:
        return -1
    if _special_adopt(slots, tokens, 12) != 0:
        return -1
    if _special_copy(slots, tokens, 4, ptr_add(slots, 12 * C_POINTER_SIZE), 0) != 0:
        return -1
    _special_drop(slots, tokens, 12)
    _special_drop(slots, tokens, 7)
    _special_drop(slots, tokens, 6)
    _special_drop(slots, tokens, 5)
    if _special_resolve_type(slots, tokens, 4, 9) != 0:
        return -1
    actual = load_ptr(slots, 9 * C_POINTER_SIZE)
    matches: int = 0
    if ptr_is_null(actual) == 0:
        matches = py_obj_issubclass(actual, load_ptr(slots, C_POINTER_SIZE))
    if matches < 0 or py_err_occurred() != 0:
        return -1
    if matches != 0 and _selected_init(slots, tokens) != 0:
        return -1
    if py_err_occurred() != 0:
        return -1
    return _special_copy(slots, tokens, 12, ptr_add(slots, 4 * C_POINTER_SIZE), 0)


def _selected_init(slots, tokens) -> int:
    """Call the ``__init__`` of the class in slot 9, if it has one, through
    its descriptor, for the instance in slot 4 with the arguments in slots 2
    and 3. Uses slots 5 and 12."""
    record = stack_alloc(2 * C_POINTER_SIZE)
    if _special_select_owned(slots, tokens, 9, cstr("__init__"), 5, record) != 0:
        return -1
    if load_i64(record, 0) == 0:
        return 0
    if _special_invoke_selected(ptr_add(slots, 4 * C_POINTER_SIZE),
            ptr_add(slots, 9 * C_POINTER_SIZE), ptr_add(slots, 5 * C_POINTER_SIZE),
            record, ptr_add(slots, 2 * C_POINTER_SIZE),
            ptr_add(slots, 12 * C_POINTER_SIZE), ptr_add(slots, 3 * C_POINTER_SIZE)) != 0:
        return -1
    if _special_adopt(slots, tokens, 12) != 0:
        return -1
    returned = load_ptr(slots, 12 * C_POINTER_SIZE)
    if ptr_eq(returned, global_load_ptr("py_None")) == 0:
        _object_typed_error(cstr("__init__() should return None, not '"), returned, cstr("'"))
        return -1
    _special_drop(slots, tokens, 12)
    return 0


define_global_i32("pcc_assigned_init_borrowed_map", -4)


@c_abi_export("py_class_assigned_init")
def py_class_assigned_init(instance, cls, args, kwargs) -> int:
    """``type(instance).__init__(instance, *args, **kwargs)`` for a class with
    an ``__init__`` that py_class_init_is_assigned names: 0, or -1 with an
    exception. ``args`` and ``kwargs`` may be NULL."""
    borrowed = stack_alloc(4 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, instance)
    store_ptr(borrowed, C_POINTER_SIZE, cls)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, args)
    store_ptr(borrowed, 3 * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_assigned_init_borrowed_map"), borrowed)
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, 4, borrowed, 1)
        if status == 0:
            status = _special_copy(slots, tokens, 9, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, 2, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, 3, ptr_add(borrowed, 3 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _selected_init(slots, tokens)
    if status != 0:
        _special_error(cstr("class __init__ returned NULL without setting an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(borrowed)
    return status


@c_abi_export("py_tuple_class_call")
def py_tuple_class_call(cls, args, kwargs):
    borrowed = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(borrowed, 0, cls)
    store_ptr(borrowed, C_POINTER_SIZE, args)
    store_ptr(borrowed, 2 * C_POINTER_SIZE, kwargs)
    pcc_gc_frame_enter(global_addr("pcc_tuple_new_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_tuple_new_result_map"), output)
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
            status = _special_copy(slots, tokens, 2, ptr_add(borrowed, C_POINTER_SIZE), 1)
        if status == 0:
            status = _special_copy(slots, tokens, 3, ptr_add(borrowed, 2 * C_POINTER_SIZE), 1)
        if status == 0:
            status = _tuple_class_call_body(slots, tokens)
        if status == 0:
            status = _special_publish(slots, tokens, output)
    if status != 0:
        _special_error(cstr("tuple class call failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


@c_abi_export("pcc_class_super_new_prepare")
def _super_new_prepare(actual) -> None:
    """Put ``__new__`` in the namespaces that _has_cached_new names.

    They hold it only once something has asked for it, and the lookup that
    follows runs under the graph lock, where it cannot allocate.
    """
    count: int = load_i32(actual, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(actual, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count and py_err_occurred() == 0:
        owner = pcc_gc_load_ptr(actual, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            if _has_cached_new(owner) != 0:
                py_decref(_object_new_cached(owner))
        index = index + 1


_BASES_OPEN = 4096  # py_class_create and py_class_bases


def _super_new_eager_parent(actual, origin) -> int:
    """Whether the first owner after origin already publishes __new__.

    int, float, complex and bytes install both the descriptor and native allocator
    before publishing their class. Their immediate subclasses cannot need
    a later allocator such as object.__new__. The locked lookup below still
    selects and retains the actual descriptor before evaluating arguments.
    """
    if ptr_eq(actual, origin) == 0:
        return 0
    if (load_i32(actual, PYCLASSOBJECT_STORE_HOOKS_OFFSET) & _BASES_OPEN) != 0:
        return 0
    if load_i32(actual, PYCLASSOBJECT_N_MRO_OFFSET) < 2:
        return 0
    mro = load_ptr(actual, PYCLASSOBJECT_MRO_OFFSET)
    if ptr_eq(pcc_gc_load_ptr(actual, mro), origin) == 0:
        return 0
    parent = pcc_gc_load_ptr(actual, ptr_add(mro, C_POINTER_SIZE))
    if ptr_is_null(parent) != 0:
        return 0
    if ptr_eq(parent, global_load_ptr("pcc_type_cls_int")) != 0:
        return 1
    if ptr_eq(parent, global_load_ptr("pcc_type_cls_float")) != 0:
        return 1
    if ptr_eq(parent, global_load_ptr("pcc_type_cls_complex")) != 0:
        return 1
    return ptr_eq(parent, global_load_ptr("pcc_type_cls_bytes"))


def _super_new_select(slots, tokens, record) -> int:
    # 1 bound receiver, 4 actual MRO class, 6 starting class, 5 descriptor.
    receiver = load_ptr(slots, C_POINTER_SIZE)
    origin = load_ptr(slots, 6 * C_POINTER_SIZE)
    c_start = _super_c_start(receiver, origin)
    if ptr_is_null(c_start) == 0:
        # The C type's lookup has bound the allocator already.
        store_ptr(slots, 5 * C_POINTER_SIZE,
            _super_c_getattr(c_start, origin, receiver, cstr("__new__")))
        if _special_adopt(slots, tokens, 5) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, 5 * C_POINTER_SIZE)) != 0:
            return -1
        store_i64(record, 0, 1)
        return 0
    if not _ptr_is_class(origin):
        py_raise_owned(py_exc_new(3, cstr("super() argument 1 must be a type")))
        return -1
    if _ptr_is_class(receiver):
        if _special_copy(slots, tokens, 4, ptr_add(slots, C_POINTER_SIZE), 0) != 0:
            return -1
    elif _special_native_instance(receiver):
        if _special_copy(slots, tokens, 4, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET), 1) != 0:
            return -1
    else:
        py_raise_owned(py_exc_new(3, cstr("super(type, obj): obj must be an instance or subtype of type")))
        return -1
    if _super_new_eager_parent(load_ptr(slots, 4 * C_POINTER_SIZE), load_ptr(slots, 6 * C_POINTER_SIZE)) == 0:
        _super_new_prepare(load_ptr(slots, 4 * C_POINTER_SIZE))
        if py_err_occurred() != 0:
            return -1
    plan = stack_alloc(256)
    prepared: int = 0
    status: int = 0
    found: int = 0
    memset(record, 0, 2 * C_POINTER_SIZE)
    pcc_py_gc_minor_graph_lock()
    actual = load_ptr(slots, 4 * C_POINTER_SIZE)
    origin = load_ptr(slots, 6 * C_POINTER_SIZE)
    mro = load_ptr(actual, PYCLASSOBJECT_MRO_OFFSET)
    count: int = load_i32(actual, PYCLASSOBJECT_N_MRO_OFFSET)
    index: int = 0
    start: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(actual, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_eq(owner, origin) != 0:
            found = 1
            start = index + 1
            break
        index = index + 1
    if found != 0:
        source = _special_lookup_locked(actual, cstr("__new__"), record, start)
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
    if found == 0:
        py_raise_owned(py_exc_new(3, cstr("super(type, obj): obj must be an instance or subtype of type")))
        return -1
    if status != 0:
        return -1
    if load_i64(record, 0) == 0:
        py_raise_owned(py_exc_new(6, cstr("super object has no attribute '__new__'")))
        return -1
    if load_i64(record, 0) == 3:
        return _special_error(cstr("super allocator requires a managed callable descriptor"))
    return 0


@c_abi_export("pcc_class_special_bind_attribute")
def _special_bind_attribute(slots, tokens, name, implicitly_static: int) -> int:
    descriptor = load_ptr(slots, 5 * C_POINTER_SIZE)
    tag: int = -1
    if ptr_is_null(descriptor) == 0 and is_tagged_int(descriptor) == 0:
        tag = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_STATICMETHOD:
        return _special_copy(slots, tokens, 12,
            ptr_add(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET), 0)
    if tag == PY_TYPE_FUNC:
        if implicitly_static != 0 or _function_binds_instance(descriptor) == 0:
            return _special_copy(slots, tokens, 12, ptr_add(slots, 5 * C_POINTER_SIZE), 0)
        store_ptr(slots, 12 * C_POINTER_SIZE,
            py_instance_bind_method(descriptor, load_ptr(slots, C_POINTER_SIZE), name))
        return _special_adopt(slots, tokens, 12)
    if tag == PY_TYPE_CLASSMETHOD:
        if _special_copy(slots, tokens, 9,
                ptr_add(descriptor, PYCLASSMETHODOBJECT_FUNC_OFFSET), 0) != 0:
            return -1
        store_ptr(slots, 12 * C_POINTER_SIZE,
            py_instance_bind_method(load_ptr(slots, 9 * C_POINTER_SIZE),
                load_ptr(slots, 4 * C_POINTER_SIZE), name))
        return _special_adopt(slots, tokens, 12)
    if tag == PY_TYPE_PROPERTY:
        if _special_copy(slots, tokens, 9,
                ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET), 0) != 0:
            return -1
        if _special_tuple_new(slots, tokens, 7, 1) != 0:
            return -1
        py_tuple_set_item(load_ptr(slots, 7 * C_POINTER_SIZE), 0, load_ptr(slots, C_POINTER_SIZE))
        if py_obj_call_slots(ptr_add(slots, 9 * C_POINTER_SIZE),
                ptr_add(slots, 7 * C_POINTER_SIZE), null(), ptr_add(slots, 12 * C_POINTER_SIZE)) != 0:
            return -1
        return _special_adopt(slots, tokens, 12)
    if _special_tuple_new(slots, tokens, 7, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, 7 * C_POINTER_SIZE), 0, load_ptr(slots, C_POINTER_SIZE))
    py_tuple_set_item(load_ptr(slots, 7 * C_POINTER_SIZE), 1, load_ptr(slots, 4 * C_POINTER_SIZE))
    handled = stack_alloc(C_POINTER_SIZE)
    store_i64(handled, 0, 0)
    if py_obj_special_call_slots(ptr_add(slots, 5 * C_POINTER_SIZE), cstr("__get__"),
            ptr_add(slots, 7 * C_POINTER_SIZE), null(), ptr_add(slots, 12 * C_POINTER_SIZE), handled) != 0:
        return -1
    if load_i64(handled, 0) != 0:
        return _special_adopt(slots, tokens, 12)
    return _special_copy(slots, tokens, 12, ptr_add(slots, 5 * C_POINTER_SIZE), 0)


def _super_new_bind(slots, tokens) -> int:
    # __new__ is implicitly static: explicit cls remains in call args.
    return _special_bind_attribute(slots, tokens, cstr("__new__"), 1)


@c_abi_export("py_super_new_lookup_slots")
def py_super_new_lookup_slots(receiver_slot, from_class_slot, result_slot) -> int:
    # Bind super and fetch its descriptor BEFORE the caller evaluates call
    # operands. The returned callable is one owned result, not a borrowed MRO
    # pointer; later class mutation cannot free the selected value.
    if ptr_is_null(receiver_slot) != 0 or ptr_is_null(from_class_slot) != 0 or ptr_is_null(result_slot) != 0:
        return _special_error(cstr("super allocator lookup requires authoritative root slots"))
    slots = stack_alloc(14 * C_POINTER_SIZE)
    tokens = stack_alloc(14 * C_POINTER_SIZE)
    handles = stack_alloc(14 * C_POINTER_SIZE)
    count: int = _special_open(slots, tokens, handles)
    status: int = -1
    suspended: int = 0
    if count == 14:
        py_tls_exc_swap_slot(slots)
        suspended = 1
        status = _special_copy(slots, tokens, 1, receiver_slot, 0)
        if status == 0:
            status = _special_copy(slots, tokens, 6, from_class_slot, 0)
        record = stack_alloc(2 * C_POINTER_SIZE)
        if status == 0:
            status = _super_new_select(slots, tokens, record)
        if status == 0:
            status = _super_new_bind(slots, tokens)
        if status == 0:
            status = _special_publish(slots, tokens, result_slot)
    if status < 0:
        _special_error(cstr("super allocator lookup failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    return status


# PyFunc's entry/captures fields, shared with py_func_new_bound.
_TUPLE_METHOD_ENTRY_OFFSET = 56
_TUPLE_METHOD_CAPTURES_OFFSET = 64


def _tuple_method_operation_locked(function) -> int:
    operation: int = 0
    if ptr_is_null(function) == 0 and is_tagged_int(function) == 0:
        if load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
            # Match the code address installed by py_func_new_bound. A bare
            # function reference as an operand would allocate a PyFunc here.
            if ptr_eq(load_ptr(function, _TUPLE_METHOD_ENTRY_OFFSET), function_addr("pcc_tuple_method_entry")) != 0:
                captures = pcc_gc_load_ptr(function, ptr_add(function, _TUPLE_METHOD_CAPTURES_OFFSET))
                if ptr_is_null(captures) == 0:
                    code = pcc_gc_load_ptr(captures, ptr_add(captures, PYTUPLEOBJECT_ITEMS_OFFSET))
                    if is_tagged_int(code) != 0:
                        operation = untag_int(code)
    return operation


def _namedtuple_source(source, make, expected, fields):
    """Hold the original defaults only while iteration has no Python hook."""
    if (pcc_gc_counts_alone() == 0 or not _special_native_instance(source)
            or not _ptr_can_have_header(expected)
            or load_i32(expected, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASSMETHOD
            or not _ptr_can_have_header(fields)
            or load_i32(fields, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE):
        return null()
    actual = py_bound_method_function(make)
    if ptr_is_null(actual) != 0:
        return null()
    matches: int = ptr_eq(actual, pcc_gc_load_ptr(expected, ptr_add(expected, PYCLASSMETHODOBJECT_FUNC_OFFSET)))
    py_decref(actual)
    if matches == 0:
        return null()
    cls = pcc_gc_load_ptr(source, ptr_add(source, PYINSTANCEOBJECT_CLS_OFFSET))
    if py_class_is_tuple_subclass(cls) == 0 or _class_is_structseq(cls):
        return null()
    entry = _class_special_selection(cls, ptr_to_int(cstr("__iter__")))
    if ptr_is_null(entry) != 0 or load_i32(entry, 12) != _SELECTS_FUNCTION:
        return null()
    result = null()
    pcc_py_gc_minor_graph_lock()
    if _tuple_method_operation_locked(load_ptr(entry, 16)) == 2:
        payload = _instance_stored_part(source, cls)
        if (_ptr_can_have_header(payload) and load_i32(payload, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_TUPLE
                and py_tuple_len(payload) == py_tuple_len(fields)):
            py_incref(payload)
            result = payload
    pcc_py_gc_minor_graph_unlock()
    return result


@c_abi_export("py_namedtuple_changes")
def py_namedtuple_changes(source, make, expected, fields, keywords):
    """Use the existing binder with one default per field. On a decline
    the caller still has every keyword and the original selected maker.
    """
    defaults = _namedtuple_source(source, make, expected, fields)
    if ptr_is_null(defaults) != 0:
        if py_err_occurred() != 0:
            return null()
        sentinel = global_load_ptr("py_None")
        py_incref(sentinel)
        return sentinel
    empty = py_tuple_new(0)
    values = null()
    if ptr_is_null(empty) == 0:
        values = py_namedtuple_values(fields, defaults, empty, keywords)
        py_decref(empty)
    py_decref(defaults)
    return values


def _binary_priority_value(slots, tokens, descriptor_index: int,
                           class_index: int, output_index: int) -> int:
    descriptor = load_ptr(slots, descriptor_index * C_POINTER_SIZE)
    tag: int = -1
    if ptr_is_null(descriptor) == 0 and is_tagged_int(descriptor) == 0:
        tag = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_FUNC or tag == PY_TYPE_PROPERTY:
        return _special_copy(slots, tokens, output_index,
            ptr_add(slots, descriptor_index * C_POINTER_SIZE), 0)
    if tag == PY_TYPE_STATICMETHOD:
        return _special_copy(slots, tokens, output_index,
            ptr_add(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET), 0)
    if tag == PY_TYPE_CLASSMETHOD:
        if _special_copy(slots, tokens, _BINARY_CANDIDATE,
                ptr_add(descriptor, PYCLASSMETHODOBJECT_FUNC_OFFSET), 0) != 0:
            return -1
        store_ptr(slots, output_index * C_POINTER_SIZE,
            py_instance_bind_method(load_ptr(slots, _BINARY_CANDIDATE * C_POINTER_SIZE),
                load_ptr(slots, class_index * C_POINTER_SIZE), cstr("reflected method")))
        if _special_adopt(slots, tokens, output_index) != 0:
            return -1
        if ptr_is_null(load_ptr(slots, output_index * C_POINTER_SIZE)) != 0:
            return _special_error(cstr("reflected classmethod binding failed"))
        _special_drop(slots, tokens, _BINARY_CANDIDATE)
        return 0
    if _special_tuple_new(slots, tokens, _BINARY_ARGS, 2) != 0:
        return -1
    py_tuple_set_item(load_ptr(slots, _BINARY_ARGS * C_POINTER_SIZE), 0, global_load_ptr("py_None"))
    py_tuple_set_item(load_ptr(slots, _BINARY_ARGS * C_POINTER_SIZE), 1,
        load_ptr(slots, class_index * C_POINTER_SIZE))
    handled = stack_alloc(C_POINTER_SIZE)
    store_i64(handled, 0, 0)
    status: int = py_obj_special_call_slots(ptr_add(slots, descriptor_index * C_POINTER_SIZE),
        cstr("__get__"), ptr_add(slots, _BINARY_ARGS * C_POINTER_SIZE), null(),
        ptr_add(slots, output_index * C_POINTER_SIZE), handled)
    if status != 0:
        return -1
    if load_i64(handled, 0) != 0:
        if _special_adopt(slots, tokens, output_index) != 0:
            return -1
    else:
        if _special_copy(slots, tokens, output_index,
                ptr_add(slots, descriptor_index * C_POINTER_SIZE), 0) != 0:
            return -1
    _special_drop(slots, tokens, _BINARY_ARGS)
    return 0


define_global_i32("pcc_tuple_attribute_borrowed_map", -1)


@c_abi_export("py_tuple_getattr")
def py_tuple_getattr(receiver, name):
    # Used for exact tuples after the ordinary public attribute preflight.
    # Tuple subtype instances keep their existing __getattribute__ path.
    borrowed = stack_alloc(C_POINTER_SIZE)
    store_ptr(borrowed, 0, receiver)
    pcc_gc_frame_enter(global_addr("pcc_tuple_attribute_borrowed_map"), borrowed)
    output = stack_alloc(C_POINTER_SIZE)
    store_ptr(output, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_tuple_view_result_map"), output)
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
            status = _special_resolve_type(slots, tokens, 1, 4)
        record = stack_alloc(2 * C_POINTER_SIZE)
        if status == 0:
            status = _special_select_owned(slots, tokens, 4, name, 5, record)
        if status == 0:
            if load_i64(record, 0) == 0:
                status = 1
            elif load_i64(record, 0) == 3:
                status = _special_error(cstr("tuple attribute requires a managed descriptor"))
            else:
                status = _special_bind_attribute(slots, tokens, name, 0)
                if status == 0:
                    status = _special_publish(slots, tokens, output)
    if status < 0:
        _special_error(cstr("tuple attribute lookup failed without an exception"))
    _special_close(slots, tokens, handles, count, suspended)
    pcc_gc_frame_leave(output)
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(output)


define_global_i32("pcc_str_method_borrowed_map", -1)
define_global_i32("pcc_str_method_result_map", 1)
